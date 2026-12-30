<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  watch,
} from "vue";
import {
  PhAlignBottom,
  PhArrowCounterClockwise,
  PhArrowsClockwise,
  PhArrowUUpLeft,
  PhArrowUUpRight,
  PhCamera,
  PhCaretDown,
  PhCaretUp,
  PhCheck,
  PhCube,
  PhCursorClick,
  PhFlipHorizontal,
  PhHandPalm,
  PhPerson,
  PhSlidersHorizontal,
  PhSparkle,
  PhSpinnerGap,
  PhWarning,
  PhX,
} from "@phosphor-icons/vue";
import {
  ColabOnePose3DEngine,
  type ColabOnePose3DControlMode,
} from "./colabOnePose3DEngine";
import {
  COLABONE_POSE_3D_BODY_PRESETS,
  COLABONE_POSE_3D_CAMERA_PRESETS,
  COLABONE_POSE_3D_HAND_PRESETS,
  convertColabOnePose3DStateBodyType,
} from "./colabOnePose3DPresets";
import {
  applyColabOneHandGestureJoints,
  clampColabOneJointRotation,
  cloneColabOnePose3DState,
  COLABONE_POSE_3D_JOINT_IDS,
  COLABONE_POSE_3D_JOINT_META,
  compactColabOnePose3DState,
  createDefaultColabOnePose3DState,
  defaultColabOnePose3DCamera,
  describeColabOnePose3DState,
  getColabOneFingerJointIds,
  getColabOneHandFingerCurl,
  getColabOneHandSpread,
  getColabOneMirrorJointId,
  inferColabOnePose3DView,
  isColabOnePediatricAudience,
  isColabOnePediatricPose3DBodyType,
  mirrorColabOnePose3DState,
  normalizeColabOnePose3DExportCamera,
  normalizeColabOnePose3DState,
  resolveColabOnePose3DAspect,
  resolveColabOnePose3DBodyTypeForAudience,
  roundRad,
  setColabOneHandFingerCurl,
  setColabOneHandSpread,
  type ColabOnePose3DBodyType,
  type ColabOnePose3DCameraState,
  type ColabOnePose3DFingerName,
  type ColabOnePose3DHandSide,
  type ColabOnePose3DJointGroup,
  type ColabOnePose3DJointId,
  type ColabOnePose3DState,
} from "./colabOnePose3DTypes";
import type { ColabOneFashionPoseShotView } from "./colabOneFashionPoseCatalog";
import { registerColabOneOverlayBack } from "./colabOneMobileHistory";
import { t, type ColabOneMessageKey } from "./i18n";

export interface ColabOnePose3DConfirmPayload {
  blob: Blob;
  filename: string;
  poseData: ColabOnePose3DState;
  poseSummary: string;
  view: ColabOneFashionPoseShotView;
  note: string;
  label: string;
  editingIndex: number | null;
  editingTargetSignature?: string | null;
  editingTargetSlotKey?: string | null;
}

const props = withDefaults(
  defineProps<{
    open: boolean;
    initialState?: ColabOnePose3DState | null;
    initialView?: ColabOneFashionPoseShotView;
    initialNote?: string;
    initialLabel?: string;
    editingIndex?: number | null;
    aspectPreset?: string;
    saving?: boolean;
    recommendedBodyType?: ColabOnePose3DBodyType | null;
    modelAudience?: string;
  }>(),
  {
    initialState: null,
    initialView: "auto",
    initialNote: "",
    initialLabel: "",
    editingIndex: null,
    aspectPreset: "3x4_2k",
    saving: false,
    recommendedBodyType: null,
    modelAudience: "auto",
  },
);

const emit = defineEmits<{
  close: [];
  confirm: [payload: ColabOnePose3DConfirmPayload];
}>();

type InspectorTab = "presets" | "hands" | "joints" | "output";
type BodyRegionTab = "torso" | "leftArm" | "rightArm" | "leftLeg" | "rightLeg";

const RAD_TO_DEG = 180 / Math.PI;
const DEG_TO_RAD = Math.PI / 180;
const MAX_HISTORY = 40;

const FINGER_NAMES: readonly ColabOnePose3DFingerName[] = [
  "thumb",
  "index",
  "middle",
  "ring",
  "pinky",
];

const BODY_TYPES: readonly ColabOnePose3DBodyType[] = ["female", "male", "child", "toddler"];

const BODY_REGIONS: readonly BodyRegionTab[] = [
  "torso",
  "leftArm",
  "rightArm",
  "leftLeg",
  "rightLeg",
];

const VIEW_OPTIONS: readonly ColabOneFashionPoseShotView[] = [
  "auto",
  "front",
  "side",
  "back",
  "detail",
];

const dialogRef = ref<HTMLElement | null>(null);
const stageWrapRef = ref<HTMLElement | null>(null);
const canvasHostRef = ref<HTMLElement | null>(null);

const poseState = ref<ColabOnePose3DState>(createDefaultColabOnePose3DState("female"));
const controlMode = ref<ColabOnePose3DControlMode>("ik");
const fkSpace = ref<"local" | "world">("local");
const showPoleHandles = ref(false);
const selectedJoint = ref<ColabOnePose3DJointId>("hips");
const activeTab = ref<InspectorTab>("presets");
const activeBodyRegion = ref<BodyRegionTab>("torso");
const handSideTarget = ref<ColabOnePose3DHandSide | "both">("left");
const showPhalanxDetail = ref(false);
const activeDetailFinger = ref<ColabOnePose3DFingerName>("index");
const mobileSheetCollapsed = ref(false);

const shotView = ref<ColabOneFashionPoseShotView>("auto");
const shotNote = ref("");
const shotLabel = ref("");
let lastAutoLabel = "";
const capturing = ref(false);
const captureError = ref("");
const webglFallbackReason = ref("");

// Saved main camera before focusing close-up on a hand
const handFocusSide = ref<ColabOnePose3DHandSide | null>(null);
const preHandFocusCamera = ref<ColabOnePose3DCameraState | null>(null);

interface PoseHistoryEntry {
  state: ColabOnePose3DState;
  syncCamera: boolean;
  handFocusSide: ColabOnePose3DHandSide | null;
  preHandFocusCamera: ColabOnePose3DCameraState | null;
}

function cloneCam(cam: ColabOnePose3DCameraState): ColabOnePose3DCameraState {
  return { ...cam, target: [...cam.target] };
}

// Undo / Redo history
const history = ref<PoseHistoryEntry[]>([]);
const historyIndex = ref(-1);

// Live measured stage size for exact aspect-ratio composition crop overlay
const stageWidth = ref(640);
const stageHeight = ref(480);

let engine: ColabOnePose3DEngine | null = null;
let stageResizeObserver: ResizeObserver | null = null;
let themeObserver: MutationObserver | null = null;
let previouslyFocusedEl: HTMLElement | null = null;
let openMountGen = 0;
let releasePose3dBack: (() => void) | null = null;
let dialogPointerDown = false;
let dialogPointerResetTimer: ReturnType<typeof setTimeout> | null = null;

const aspectInfo = computed(() => resolveColabOnePose3DAspect(props.aspectPreset));

const inferredView = computed(() => {
  const effectiveCam = normalizeColabOnePose3DExportCamera(
    poseState.value.camera,
    stageWidth.value / Math.max(1, stageHeight.value),
    aspectInfo.value.ratio,
  );
  return inferColabOnePose3DView({
    ...poseState.value,
    camera: effectiveCam,
  });
});

const targetRecommendedBodyType = computed<ColabOnePose3DBodyType | null>(() => {
  if (props.recommendedBodyType) return props.recommendedBodyType;
  if (props.modelAudience && props.modelAudience !== "auto") {
    return resolveColabOnePose3DBodyTypeForAudience(props.modelAudience);
  }
  return null;
});

const hasPediatricBodyMismatch = computed(
  () =>
    isColabOnePediatricAudience(props.modelAudience) &&
    !isColabOnePediatricPose3DBodyType(poseState.value.bodyType),
);

const isBusy = computed(() => capturing.value || props.saving);

const canUndo = computed(() => historyIndex.value > 0);
const canRedo = computed(() => historyIndex.value >= 0 && historyIndex.value < history.value.length - 1);

const cropBoxStyle = computed(() => {
  const sw = Math.max(1, stageWidth.value);
  const sh = Math.max(1, stageHeight.value);
  const targetRatio = aspectInfo.value.ratio;
  const viewRatio = sw / sh;
  let cw: number;
  let ch: number;
  if (viewRatio >= targetRatio) {
    ch = sh;
    cw = sh * targetRatio;
  } else {
    cw = sw;
    ch = sw / targetRatio;
  }
  return {
    width: `${Math.round(cw)}px`,
    height: `${Math.round(ch)}px`,
  };
});

const regionJoints = computed<ColabOnePose3DJointId[]>(() =>
  COLABONE_POSE_3D_JOINT_IDS.filter(
    (id) => COLABONE_POSE_3D_JOINT_META[id].group === (activeBodyRegion.value as ColabOnePose3DJointGroup),
  ),
);

const activeHandReadSide = computed<ColabOnePose3DHandSide>(() =>
  handSideTarget.value === "right" ? "right" : "left",
);

const activeFingerJointIds = computed(() =>
  getColabOneFingerJointIds(activeHandReadSide.value, activeDetailFinger.value),
);

const selectedJointMeta = computed(() => COLABONE_POSE_3D_JOINT_META[selectedJoint.value]);

const selectedJointDeg = computed<[number, number, number]>(() => {
  const r = poseState.value.joints[selectedJoint.value] ?? [0, 0, 0];
  return [
    Math.round(r[0] * RAD_TO_DEG),
    Math.round(r[1] * RAD_TO_DEG),
    Math.round(r[2] * RAD_TO_DEG),
  ];
});

const selectedJointLimitsDeg = computed(() => {
  const lim = selectedJointMeta.value.limits;
  return {
    x: [Math.round(lim.x[0] * RAD_TO_DEG), Math.round(lim.x[1] * RAD_TO_DEG)] as [number, number],
    y: [Math.round(lim.y[0] * RAD_TO_DEG), Math.round(lim.y[1] * RAD_TO_DEG)] as [number, number],
    z: [Math.round(lim.z[0] * RAD_TO_DEG), Math.round(lim.z[1] * RAD_TO_DEG)] as [number, number],
  };
});

const framingPresets = computed(() =>
  COLABONE_POSE_3D_CAMERA_PRESETS.filter((c) => c.kind === "framing"),
);
const anglePresets = computed(() =>
  COLABONE_POSE_3D_CAMERA_PRESETS.filter((c) => c.kind === "angle"),
);

function isDarkTheme(): boolean {
  return document.documentElement.getAttribute("data-theme") === "dark";
}

function phalanxLabel(seg: number): string {
  if (seg === 2) return t("comfy.pose3dPhalanx_2");
  if (seg === 3) return t("comfy.pose3dPhalanx_3");
  return t("comfy.pose3dPhalanx_1");
}

function jointLabel(id: ColabOnePose3DJointId): string {
  const meta = COLABONE_POSE_3D_JOINT_META[id];
  if (meta.isFinger) {
    const sideLabel = meta.side === "left" ? t("comfy.pose3dLeftHand") : t("comfy.pose3dRightHand");
    const matched = FINGER_NAMES.find((f) => id.toLowerCase().includes(f)) ?? "index";
    const seg = id.endsWith("3") ? 3 : id.endsWith("2") ? 2 : 1;
    return `${sideLabel} · ${fingerLabel(matched)} · ${phalanxLabel(seg)}`;
  }
  const key = `comfy.pose3dJoint_${id}` as ColabOneMessageKey;
  return t(key);
}

function fingerLabel(name: ColabOnePose3DFingerName): string {
  return t(`comfy.pose3dFinger_${name}`);
}

function bodyTypeLabel(bt: ColabOnePose3DBodyType): string {
  return t(`comfy.pose3dBody_${bt}`);
}

function regionLabel(reg: BodyRegionTab): string {
  return t(`comfy.pose3dRegion_${reg}`);
}

function viewLabel(view: ColabOneFashionPoseShotView): string {
  switch (view) {
    case "front":
      return t("comfy.fashionPoseViewFront");
    case "side":
      return t("comfy.fashionPoseViewSide");
    case "back":
      return t("comfy.fashionPoseViewBack");
    case "detail":
      return t("comfy.fashionPoseViewDetail");
    default:
      return t("comfy.fashionPoseViewAuto");
  }
}

function pushHistory(snapshot: ColabOnePose3DState, syncCamera = false): void {
  const cloned = cloneColabOnePose3DState(snapshot);
  const focusSide = handFocusSide.value;
  const savedPreCam = focusSide && preHandFocusCamera.value ? cloneCam(preHandFocusCamera.value) : null;
  if (savedPreCam) {
    // Always preserve the main composition camera on stored pose states (never a temporary hand-zoom coordinate)
    cloned.camera = cloneCam(savedPreCam);
  }
  const sliced = history.value.slice(0, historyIndex.value + 1);
  sliced.push({
    state: cloned,
    syncCamera,
    handFocusSide: focusSide,
    preHandFocusCamera: savedPreCam,
  });
  if (sliced.length > MAX_HISTORY) {
    sliced.shift();
  }
  history.value = sliced;
  historyIndex.value = sliced.length - 1;
}

function applyNewState(
  next: ColabOnePose3DState,
  options?: { commitHistory?: boolean; syncCamera?: boolean; animateCamera?: boolean; clearPoles?: boolean },
): void {
  const synced = cloneColabOnePose3DState(next);
  if (!options?.syncCamera && engine) {
    synced.camera = engine.getCurrentCameraState();
  }
  poseState.value = synced;
  engine?.setState(synced, {
    syncCamera: options?.syncCamera,
    animateCamera: options?.animateCamera,
    clearPoles: options?.clearPoles,
  });
  if (options?.commitHistory) {
    pushHistory(synced, Boolean(options?.syncCamera));
  }
}

function applyHistoryEntry(targetEntry: PoseHistoryEntry, transitionSyncedCamera: boolean): void {
  const target = cloneColabOnePose3DState(targetEntry.state);
  const bodyChanged = target.bodyType !== poseState.value.bodyType;
  const presetChanged = target.presetId !== poseState.value.presetId;
  const handSideChanged = targetEntry.handFocusSide !== handFocusSide.value;
  const shouldSyncCamera = bodyChanged || presetChanged || transitionSyncedCamera || handSideChanged;

  if (!shouldSyncCamera) {
    if (engine) {
      target.camera = engine.getCurrentCameraState();
    }
    poseState.value = target;
    engine?.setState(target, { syncCamera: false, clearPoles: true });
    return;
  }

  handFocusSide.value = targetEntry.handFocusSide;
  preHandFocusCamera.value = targetEntry.preHandFocusCamera
    ? cloneCam(targetEntry.preHandFocusCamera)
    : null;

  if (targetEntry.handFocusSide) {
    if (handSideTarget.value !== "both") {
      handSideTarget.value = targetEntry.handFocusSide;
    }
    poseState.value = target;
    engine?.setState(target, { syncCamera: false, clearPoles: true });
    engine?.focusHandCloseUp(targetEntry.handFocusSide);
    return;
  }

  poseState.value = target;
  engine?.setState(target, {
    syncCamera: true,
    animateCamera: true,
    clearPoles: true,
  });
}

function handleUndo(): void {
  if (!canUndo.value) return;
  const departing = history.value[historyIndex.value];
  historyIndex.value -= 1;
  const target = history.value[historyIndex.value]!;
  applyHistoryEntry(target, Boolean(departing?.syncCamera));
}

function handleRedo(): void {
  if (!canRedo.value) return;
  historyIndex.value += 1;
  const target = history.value[historyIndex.value]!;
  applyHistoryEntry(target, Boolean(target.syncCamera));
}

function handleSelectBodyType(bt: ColabOnePose3DBodyType): void {
  if (poseState.value.bodyType === bt) return;
  // Convert from the main composition camera (not temporary hand-focus zoom) so switching bodyType
  // preserves custom joint edits, close-up framing, and airborne jump clearance while re-grounding
  // grounded poses cleanly onto y = 0.
  const sourceState = cloneColabOnePose3DState(poseState.value);
  if (handFocusSide.value && preHandFocusCamera.value) {
    sourceState.camera = cloneCam(preHandFocusCamera.value);
  } else if (engine) {
    sourceState.camera = engine.getCurrentCameraState();
  }
  const next = convertColabOnePose3DStateBodyType(sourceState, bt);
  if (handFocusSide.value) {
    preHandFocusCamera.value = cloneCam(next.camera);
    applyNewState(next, { commitHistory: false, syncCamera: false, clearPoles: true });
    engine?.focusHandCloseUp(handFocusSide.value);
    pushHistory(poseState.value, true);
  } else {
    applyNewState(next, { commitHistory: false, syncCamera: true, animateCamera: true, clearPoles: true });
    pushHistory(poseState.value, true);
  }
}

function handleApplyBodyPreset(presetId: string): void {
  const preset = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === presetId);
  if (!preset) return;
  const next = preset.build(poseState.value.bodyType);
  handFocusSide.value = null;
  preHandFocusCamera.value = null;
  const curLabel = shotLabel.value.trim();
  if (!curLabel || (lastAutoLabel && curLabel === lastAutoLabel)) {
    const nextAuto = t(preset.labelKey);
    shotLabel.value = nextAuto;
    lastAutoLabel = nextAuto;
  }
  applyNewState(next, { commitHistory: true, syncCamera: true, animateCamera: true, clearPoles: true });
}

function handleMirrorPose(): void {
  const mirrored = mirrorColabOnePose3DState(poseState.value);
  delete mirrored.presetId;
  const mirroredSelected = getColabOneMirrorJointId(selectedJoint.value);
  selectedJoint.value = mirroredSelected;
  if (activeBodyRegion.value === "leftArm") {
    activeBodyRegion.value = "rightArm";
  } else if (activeBodyRegion.value === "rightArm") {
    activeBodyRegion.value = "leftArm";
  } else if (activeBodyRegion.value === "leftLeg") {
    activeBodyRegion.value = "rightLeg";
  } else if (activeBodyRegion.value === "rightLeg") {
    activeBodyRegion.value = "leftLeg";
  }
  if (handFocusSide.value) {
    const nextSide: ColabOnePose3DHandSide = handFocusSide.value === "left" ? "right" : "left";
    handFocusSide.value = nextSide;
    if (handSideTarget.value !== "both") {
      handSideTarget.value = nextSide;
    }
    if (preHandFocusCamera.value) {
      preHandFocusCamera.value = {
        ...preHandFocusCamera.value,
        azimuth: roundRad(-preHandFocusCamera.value.azimuth),
        target: [
          roundRad(-preHandFocusCamera.value.target[0]),
          preHandFocusCamera.value.target[1],
          preHandFocusCamera.value.target[2],
        ],
      };
    }
    applyNewState(mirrored, { commitHistory: false, syncCamera: false, clearPoles: true });
    engine?.setSelectedJoint(mirroredSelected);
    engine?.focusHandCloseUp(nextSide);
    pushHistory(poseState.value, true);
    return;
  }
  applyNewState(mirrored, { commitHistory: true, syncCamera: true, animateCamera: true, clearPoles: true });
  engine?.setSelectedJoint(mirroredSelected);
}

function handleSnapGround(): void {
  if (engine) {
    engine.snapToGround();
  }
}

function handleResetPose(): void {
  const fresh = createDefaultColabOnePose3DState(poseState.value.bodyType);
  handFocusSide.value = null;
  preHandFocusCamera.value = null;
  applyNewState(fresh, { commitHistory: true, syncCamera: true, animateCamera: true, clearPoles: true });
}

function handleSwitchMode(mode: ColabOnePose3DControlMode): void {
  controlMode.value = mode;
  engine?.setControlMode(mode);
  if (mode === "fk") {
    engine?.setSelectedJoint(selectedJoint.value);
  }
}

function handleTogglePoleHandles(): void {
  showPoleHandles.value = !showPoleHandles.value;
  engine?.setShowPoleHandles(showPoleHandles.value);
}

function handleToggleFKSpace(): void {
  fkSpace.value = fkSpace.value === "local" ? "world" : "local";
  engine?.setFKSpace(fkSpace.value);
}

function handleSelectJointFromPanel(jointId: ColabOnePose3DJointId): void {
  selectedJoint.value = jointId;
  engine?.setSelectedJoint(jointId);
  const meta = COLABONE_POSE_3D_JOINT_META[jointId];
  if (!meta.isFinger && meta.group !== "leftHand" && meta.group !== "rightHand") {
    activeBodyRegion.value = meta.group as BodyRegionTab;
  }
}

function handleJointAxisInput(axis: 0 | 1 | 2, degValue: number, commit: boolean): void {
  const jId = selectedJoint.value;
  const next = cloneColabOnePose3DState(poseState.value);
  const cur: [number, number, number] = next.joints[jId] ? [...next.joints[jId]!] : [0, 0, 0];
  cur[axis] = degValue * DEG_TO_RAD;
  next.joints[jId] = clampColabOneJointRotation(jId, cur);
  delete next.presetId;
  applyNewState(next, { commitHistory: commit });
}

function handleResetSelectedJoint(): void {
  const next = cloneColabOnePose3DState(poseState.value);
  delete next.joints[selectedJoint.value];
  delete next.presetId;
  applyNewState(next, { commitHistory: true });
}

function handleCopyJointToOppositeSide(): void {
  const srcId = selectedJoint.value;
  const dstId = getColabOneMirrorJointId(srcId);
  if (dstId === srcId) return;
  const next = cloneColabOnePose3DState(poseState.value);
  const srcRot = next.joints[srcId] ?? [0, 0, 0];
  next.joints[dstId] = clampColabOneJointRotation(dstId, [srcRot[0], -srcRot[1], -srcRot[2]]);
  delete next.presetId;
  applyNewState(next, { commitHistory: true });
}

function handleRootPositionInput(axis: 0 | 1 | 2, val: number, commit: boolean): void {
  const next = cloneColabOnePose3DState(poseState.value);
  next.rootPosition[axis] = roundRad(val);
  delete next.presetId;
  applyNewState(next, { commitHistory: commit });
}

function handleApplyHandPreset(presetId: string): void {
  const preset = COLABONE_POSE_3D_HAND_PRESETS.find((p) => p.id === presetId);
  if (!preset) return;
  const next = applyColabOneHandGestureJoints(
    poseState.value,
    handSideTarget.value,
    preset.leftJoints,
  );
  delete next.presetId;
  applyNewState(next, { commitHistory: true });
}

function getFingerCurlPct(finger: ColabOnePose3DFingerName): number {
  return Math.round(getColabOneHandFingerCurl(poseState.value, activeHandReadSide.value, finger) * 100);
}

function handleFingerCurlInput(finger: ColabOnePose3DFingerName, pct: number, commit: boolean): void {
  const c = pct / 100;
  let next = poseState.value;
  if (handSideTarget.value === "left" || handSideTarget.value === "both") {
    next = setColabOneHandFingerCurl(next, "left", finger, c);
  }
  if (handSideTarget.value === "right" || handSideTarget.value === "both") {
    next = setColabOneHandFingerCurl(next, "right", finger, c);
  }
  delete next.presetId;
  applyNewState(next, { commitHistory: commit });
}

const handSpreadPct = computed(() =>
  Math.round(getColabOneHandSpread(poseState.value, activeHandReadSide.value) * 100),
);

function handleHandSpreadInput(pct: number, commit: boolean): void {
  const s = pct / 100;
  let next = poseState.value;
  if (handSideTarget.value === "left" || handSideTarget.value === "both") {
    next = setColabOneHandSpread(next, "left", s);
  }
  if (handSideTarget.value === "right" || handSideTarget.value === "both") {
    next = setColabOneHandSpread(next, "right", s);
  }
  delete next.presetId;
  applyNewState(next, { commitHistory: commit });
}

function phalanxCurlBoundsDeg(jointId: ColabOnePose3DJointId): [number, number] {
  const lim = COLABONE_POSE_3D_JOINT_META[jointId].limits.z;
  const sign = activeHandReadSide.value === "left" ? -1 : 1;
  const a = Math.round(lim[0] * sign * RAD_TO_DEG);
  const b = Math.round(lim[1] * sign * RAD_TO_DEG);
  return a <= b ? [a, b] : [b, a];
}

function handlePhalanxCurlDeg(jointId: ColabOnePose3DJointId): number {
  const side = activeHandReadSide.value;
  const sign = side === "left" ? -1 : 1;
  return Math.round(((poseState.value.joints[jointId]?.[2] ?? 0) * sign) * RAD_TO_DEG);
}

function handlePhalanxCurlInput(jointId: ColabOnePose3DJointId, degVal: number, commit: boolean): void {
  const side = activeHandReadSide.value;
  const sign = side === "left" ? -1 : 1;
  const next = cloneColabOnePose3DState(poseState.value);
  const applyOne = (id: ColabOnePose3DJointId, s: number) => {
    const cur: [number, number, number] = next.joints[id] ? [...next.joints[id]!] : [0, 0, 0];
    cur[2] = s * degVal * DEG_TO_RAD;
    next.joints[id] = clampColabOneJointRotation(id, cur);
  };
  applyOne(jointId, sign);
  if (handSideTarget.value === "both") {
    const mirrorId = getColabOneMirrorJointId(jointId);
    if (mirrorId !== jointId) {
      applyOne(mirrorId, -sign);
    }
  }
  delete next.presetId;
  applyNewState(next, { commitHistory: commit });
}

function handleFocusHand(side: ColabOnePose3DHandSide): void {
  if (!preHandFocusCamera.value) {
    const liveCam = engine ? engine.getCurrentCameraState() : poseState.value.camera;
    preHandFocusCamera.value = {
      ...liveCam,
      target: [...liveCam.target],
    };
  }
  handFocusSide.value = side;
  handSideTarget.value = side;
  activeTab.value = "hands";
  const handJoint: ColabOnePose3DJointId = side === "left" ? "leftHand" : "rightHand";
  selectedJoint.value = handJoint;
  engine?.setSelectedJoint(handJoint);
  engine?.focusHandCloseUp(side);
}

function handleExitHandFocus(): void {
  const restore = preHandFocusCamera.value ?? defaultColabOnePose3DCamera(poseState.value.bodyType);
  handFocusSide.value = null;
  preHandFocusCamera.value = null;
  const next = cloneColabOnePose3DState(poseState.value);
  next.camera = { ...restore, target: [...restore.target] };
  applyNewState(next, { commitHistory: false, syncCamera: true, animateCamera: true });
}

function handleCameraPreset(presetId: string): void {
  const preset = COLABONE_POSE_3D_CAMERA_PRESETS.find((c) => c.id === presetId);
  if (!preset) return;
  // Angle presets orbit around the active target (preserving hand-focus mode when inspecting fingers);
  // framing presets jump back to full/half/closeup framing, restoring the saved main composition angle.
  const savedPreCam =
    preset.kind === "framing" && handFocusSide.value && preHandFocusCamera.value
      ? cloneCam(preHandFocusCamera.value)
      : null;
  if (preset.kind === "framing") {
    handFocusSide.value = null;
    preHandFocusCamera.value = null;
  }
  if (preset.id === "full" && engine) {
    // Fit the currently posed mannequin bounding box (even wide horizontal splits) inside target crop.
    engine.fitBodyInFrame(aspectInfo.value.ratio, true, savedPreCam ?? undefined);
    return;
  }
  const next = cloneColabOnePose3DState(poseState.value);
  const currentCam = savedPreCam ?? (engine ? engine.getCurrentCameraState() : next.camera);
  next.camera = preset.apply(currentCam, next.bodyType);
  applyNewState(next, { commitHistory: false, syncCamera: true, animateCamera: true });
}

async function handleConfirm(): Promise<void> {
  if (isBusy.value || !engine) return;
  const confirmGen = openMountGen;
  const activeEngine = engine;
  capturing.value = true;
  captureError.value = "";
  try {
    // If the user zoomed in purely to adjust fingers (and didn't request a detail shot),
    // restore their main composition camera before rendering the lookbook guide PNG!
    if (handFocusSide.value && preHandFocusCamera.value && shotView.value !== "detail") {
      const restore = preHandFocusCamera.value;
      handFocusSide.value = null;
      preHandFocusCamera.value = null;
      const next = cloneColabOnePose3DState(poseState.value);
      next.camera = { ...restore, target: [...restore.target] };
      poseState.value = next;
      activeEngine.setState(next, { syncCamera: true, animateCamera: false });
    }
    // Atomically snapshot export aspect & flushed rig/camera state BEFORE async PNG encoding so
    // rendered pixels, saved poseData.camera, and poseSummary match 100% even if pointer orbits mid-encode.
    const { exportWidth, exportHeight, ratio: exportRatio } = aspectInfo.value;
    const snappedState = activeEngine.prepareForSnapshot(exportWidth, exportHeight);
    const blob = await activeEngine.captureSnapshotBlob(exportWidth, exportHeight);
    if (!props.open || confirmGen !== openMountGen || engine !== activeEngine) {
      return;
    }
    if (!blob || blob.size <= 0) {
      throw new Error("Empty 3D pose snapshot");
    }
    const compactPose = compactColabOnePose3DState(snappedState);
    const poseSummary = describeColabOnePose3DState(compactPose, exportRatio);
    const effectiveView: ColabOneFashionPoseShotView =
      shotView.value === "auto" ? inferColabOnePose3DView(compactPose) : shotView.value;
    const cleanLabel = shotLabel.value.trim().slice(0, 20);
    const filename = `colabone_pose3d_${Date.now()}.png`;
    emit("confirm", {
      blob,
      filename,
      poseData: compactPose,
      poseSummary,
      view: effectiveView,
      note: shotNote.value.trim(),
      label: cleanLabel,
      editingIndex: props.editingIndex ?? null,
    });
  } catch (err) {
    if (props.open && confirmGen === openMountGen) {
      captureError.value = err instanceof Error && err.message ? err.message : t("comfy.errEmptyFile");
    }
  } finally {
    if (confirmGen === openMountGen) {
      capturing.value = false;
    }
  }
}

function handleRequestClose(): void {
  if (isBusy.value) return;
  emit("close");
}

function clearDialogPointerResetTimer(): void {
  if (dialogPointerResetTimer !== null) {
    clearTimeout(dialogPointerResetTimer);
    dialogPointerResetTimer = null;
  }
}

function onDialogPointerDown(): void {
  clearDialogPointerResetTimer();
  dialogPointerDown = true;
}

function onDialogPointerUp(): void {
  clearDialogPointerResetTimer();
  dialogPointerResetTimer = setTimeout(() => {
    dialogPointerResetTimer = null;
    dialogPointerDown = false;
  }, 0);
}

function onBackdropClick(ev: MouseEvent): void {
  if (dialogPointerDown) {
    dialogPointerDown = false;
    clearDialogPointerResetTimer();
    return;
  }
  if (ev.target === ev.currentTarget) {
    handleRequestClose();
  }
}

function isTextEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target.tagName === "TEXTAREA") return true;
  if (target instanceof HTMLInputElement) {
    return !["range", "checkbox", "radio", "button", "submit", "reset"].includes(target.type);
  }
  return false;
}

function trapDialogFocus(ev: KeyboardEvent): void {
  const root = dialogRef.value;
  if (!root) return;
  const focusables = Array.from(
    root.querySelectorAll<HTMLElement>(
      'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  ).filter((el) => el.offsetParent !== null);
  if (focusables.length === 0) {
    ev.preventDefault();
    root.focus();
    return;
  }
  const first = focusables[0]!;
  const last = focusables[focusables.length - 1]!;
  const active = document.activeElement as HTMLElement | null;
  if (ev.shiftKey) {
    if (!active || active === root || active === first || !root.contains(active)) {
      ev.preventDefault();
      last.focus();
    }
  } else if (!active || active === last || !root.contains(active)) {
    ev.preventDefault();
    first.focus();
  }
}

function handleKeydown(ev: KeyboardEvent): void {
  if (!props.open) return;
  if (ev.isComposing || ev.keyCode === 229) return;
  if (ev.key === "Tab") {
    trapDialogFocus(ev);
    return;
  }
  if (ev.key === "Escape") {
    // Capture-phase: always swallow Escape while modal is open (even when busy) so App.vue never reacts underneath
    ev.preventDefault();
    ev.stopImmediatePropagation();
    if (!isBusy.value) {
      emit("close");
    }
    return;
  }
  if (isTextEditableTarget(ev.target)) return;
  if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "z") {
    ev.preventDefault();
    if (ev.shiftKey) {
      handleRedo();
    } else {
      handleUndo();
    }
  } else if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === "y") {
    ev.preventDefault();
    handleRedo();
  }
}

function mountEngine(): void {
  disposeEngine();
  const host = canvasHostRef.value;
  if (!host) return;
  webglFallbackReason.value = "";
  captureError.value = "";
  engine = new ColabOnePose3DEngine(
    host,
    poseState.value,
    {
      onStateChange: (next, commitHistory) => {
        poseState.value = next;
        if (commitHistory) {
          pushHistory(next);
        }
      },
      onSelectJoint: (jId) => {
        if (!jId) return;
        selectedJoint.value = jId;
        const meta = COLABONE_POSE_3D_JOINT_META[jId];
        if (meta.isFinger || jId === "leftHand" || jId === "rightHand") {
          if (meta.side === "left" || meta.side === "right") {
            handSideTarget.value = meta.side;
          }
          if (meta.isFinger) {
            const matchedFinger = FINGER_NAMES.find((f) =>
              jId.toLowerCase().includes(f),
            );
            if (matchedFinger) {
              activeDetailFinger.value = matchedFinger;
              showPhalanxDetail.value = true;
            }
          }
        } else {
          activeBodyRegion.value = meta.group as BodyRegionTab;
        }
      },
      onCameraUserOrbit: () => {
        if (handFocusSide.value && engine) {
          const cam = engine.getCurrentCameraState();
          // If the user zoomed well back out from the hand, exit hand-focus mode automatically
          if (cam.distance > 0.95) {
            handFocusSide.value = null;
            preHandFocusCamera.value = null;
          }
        }
      },
      onWebGLFallback: (reason) => {
        webglFallbackReason.value = reason;
      },
    },
    { darkTheme: isDarkTheme() },
  );
  engine.setControlMode(controlMode.value);
  engine.setShowPoleHandles(showPoleHandles.value);
  engine.setFKSpace(fkSpace.value);

  if (stageWrapRef.value && typeof ResizeObserver !== "undefined") {
    const updateStageSize = () => {
      if (!stageWrapRef.value) return;
      stageWidth.value = stageWrapRef.value.clientWidth || 640;
      stageHeight.value = stageWrapRef.value.clientHeight || 480;
    };
    updateStageSize();
    stageResizeObserver = new ResizeObserver(updateStageSize);
    stageResizeObserver.observe(stageWrapRef.value);
  }

  if (typeof MutationObserver !== "undefined") {
    themeObserver = new MutationObserver(() => {
      engine?.setTheme(isDarkTheme());
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
  }
}

function disposeEngine(): void {
  stageResizeObserver?.disconnect();
  stageResizeObserver = null;
  themeObserver?.disconnect();
  themeObserver = null;
  engine?.dispose();
  engine = null;
}

function restorePreviousFocus(): void {
  const toRestore = previouslyFocusedEl;
  previouslyFocusedEl = null;
  if (toRestore && toRestore.isConnected && toRestore.offsetParent !== null) {
    toRestore.focus();
  }
}

watch(
  () => props.open,
  async (opened) => {
    const gen = ++openMountGen;
    if (opened) {
      previouslyFocusedEl =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;
      const initial = props.initialState
        ? normalizeColabOnePose3DState(props.initialState)
        : createDefaultColabOnePose3DState(targetRecommendedBodyType.value ?? "female");
      poseState.value = initial;
      shotView.value = props.initialView || "auto";
      shotNote.value = props.initialNote || "";
      shotLabel.value = props.initialLabel || "";
      lastAutoLabel = "";
      capturing.value = false;
      captureError.value = "";
      webglFallbackReason.value = "";
      controlMode.value = "ik";
      fkSpace.value = "local";
      showPoleHandles.value = false;
      selectedJoint.value = "hips";
      activeTab.value = "presets";
      activeBodyRegion.value = "torso";
      handSideTarget.value = "left";
      showPhalanxDetail.value = false;
      activeDetailFinger.value = "index";
      handFocusSide.value = null;
      preHandFocusCamera.value = null;
      mobileSheetCollapsed.value = false;
      history.value = [
        {
          state: cloneColabOnePose3DState(initial),
          syncCamera: true,
          handFocusSide: null,
          preHandFocusCamera: null,
        },
      ];
      historyIndex.value = 0;
      window.addEventListener("keydown", handleKeydown, true);
      releasePose3dBack?.();
      releasePose3dBack = registerColabOneOverlayBack(() => {
        if (isBusy.value) return false;
        emit("close");
      });
      await nextTick();
      if (!props.open || gen !== openMountGen) return;
      mountEngine();
      dialogRef.value?.focus();
    } else {
      clearDialogPointerResetTimer();
      dialogPointerDown = false;
      window.removeEventListener("keydown", handleKeydown, true);
      releasePose3dBack?.();
      releasePose3dBack = null;
      capturing.value = false;
      disposeEngine();
      history.value = [];
      historyIndex.value = -1;
      restorePreviousFocus();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  openMountGen += 1;
  clearDialogPointerResetTimer();
  dialogPointerDown = false;
  window.removeEventListener("keydown", handleKeydown, true);
  releasePose3dBack?.();
  releasePose3dBack = null;
  disposeEngine();
  restorePreviousFocus();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="co-pose3d-backdrop"
      role="dialog"
      aria-modal="true"
      :aria-label="t('comfy.pose3dModalTitle')"
      @click="onBackdropClick"
    >
      <div
        ref="dialogRef"
        tabindex="-1"
        class="co-pose3d-dialog"
        @pointerdown="onDialogPointerDown"
        @pointerup="onDialogPointerUp"
      >
        <!-- Top Toolbar -->
        <header class="co-pose3d-header">
          <div class="co-pose3d-header-left">
            <PhCube :size="18" weight="duotone" class="co-pose3d-title-icon co-pose3d-desktop-only" />
            <h3 class="co-pose3d-title">{{ t("comfy.pose3dModalTitle") }}</h3>
            <div class="co-pose3d-body-switch" role="group" :aria-label="t('comfy.pose3dBodyTypeLabel')">
              <button
                v-for="bt in BODY_TYPES"
                :key="bt"
                type="button"
                class="co-pose3d-seg-btn"
                :class="{
                  'is-active': poseState.bodyType === bt,
                  'is-recommended': targetRecommendedBodyType === bt && poseState.bodyType !== bt,
                }"
                :aria-pressed="poseState.bodyType === bt"
                :data-testid="`pose3d-body-${bt}`"
                @click="handleSelectBodyType(bt)"
              >
                {{ bodyTypeLabel(bt) }}
              </button>
            </div>
          </div>

          <div class="co-pose3d-header-actions">
            <button
              type="button"
              class="co-pose3d-icon-btn"
              :disabled="!canUndo"
              :title="t('comfy.pose3dUndo')"
              :aria-label="t('comfy.pose3dUndo')"
              @click="handleUndo"
            >
              <PhArrowUUpLeft :size="16" />
            </button>
            <button
              type="button"
              class="co-pose3d-icon-btn co-pose3d-hide-xs"
              :disabled="!canRedo"
              :title="t('comfy.pose3dRedo')"
              :aria-label="t('comfy.pose3dRedo')"
              @click="handleRedo"
            >
              <PhArrowUUpRight :size="16" />
            </button>
            <button
              type="button"
              class="co-pose3d-icon-btn"
              :title="t('comfy.pose3dMirror')"
              :aria-label="t('comfy.pose3dMirror')"
              data-testid="pose3d-mirror-btn"
              @click="handleMirrorPose"
            >
              <PhFlipHorizontal :size="16" />
            </button>
            <button
              type="button"
              class="co-pose3d-icon-btn co-pose3d-desktop-only"
              :title="t('comfy.pose3dSnapGround')"
              :aria-label="t('comfy.pose3dSnapGround')"
              @click="handleSnapGround"
            >
              <PhAlignBottom :size="16" />
            </button>
            <button
              type="button"
              class="co-pose3d-icon-btn co-pose3d-hide-xs"
              :title="t('comfy.pose3dReset')"
              :aria-label="t('comfy.pose3dReset')"
              data-testid="pose3d-reset-btn"
              @click="handleResetPose"
            >
              <PhArrowCounterClockwise :size="16" />
            </button>
            <button
              type="button"
              class="co-pose3d-mobile-confirm"
              :disabled="isBusy"
              data-testid="pose3d-confirm-mobile-btn"
              @click="handleConfirm"
            >
              <PhSpinnerGap v-if="isBusy" :size="14" class="co-spin" />
              <PhCheck v-else :size="14" weight="bold" />
              <span>{{ editingIndex !== null ? t("comfy.pose3dSaveBtnShort") : t("comfy.pose3dAddBtnShort") }}</span>
            </button>
            <button
              type="button"
              class="co-pose3d-icon-btn co-pose3d-close-btn"
              :disabled="isBusy"
              :title="t('common.close')"
              :aria-label="t('common.close')"
              data-testid="pose3d-close-btn"
              @click="handleRequestClose"
            >
              <PhX :size="17" />
            </button>
          </div>
        </header>

        <!-- Pediatric Body-Type Mismatch Guard Banner -->
        <div
          v-if="hasPediatricBodyMismatch && targetRecommendedBodyType"
          class="co-pose3d-mismatch-banner"
          role="alert"
          data-testid="pose3d-body-mismatch-banner"
        >
          <div class="co-pose3d-mismatch-text">
            <PhWarning :size="15" weight="fill" />
            <span>{{ t("comfy.pose3dBodyMismatchWarn", { target: bodyTypeLabel(targetRecommendedBodyType) }) }}</span>
          </div>
          <button
            type="button"
            class="co-pose3d-mismatch-btn"
            data-testid="pose3d-body-mismatch-fix-btn"
            @click="handleSelectBodyType(targetRecommendedBodyType)"
          >
            {{ t("comfy.pose3dBodyMismatchFixBtn", { target: bodyTypeLabel(targetRecommendedBodyType) }) }}
          </button>
        </div>

        <!-- Main Split Workspace -->
        <div class="co-pose3d-main" :class="{ 'is-sheet-collapsed': mobileSheetCollapsed }">
          <!-- Left / Top 3D Stage -->
          <div ref="stageWrapRef" class="co-pose3d-stage-wrap">
            <div ref="canvasHostRef" class="co-pose3d-canvas-host" data-testid="pose3d-canvas-host" />

            <!-- WebGL unavailable or capture error hint -->
            <div v-if="captureError" class="co-pose3d-fallback-banner is-error" role="alert">
              {{ captureError }}
            </div>
            <div v-else-if="webglFallbackReason" class="co-pose3d-fallback-banner" role="status">
              {{ t("comfy.pose3dWebglFallback") }}
            </div>

            <!-- Live Target Aspect-Ratio Composition Frame -->
            <div class="co-pose3d-crop-overlay" aria-hidden="true">
              <div class="co-pose3d-crop-frame" :style="cropBoxStyle">
                <span class="co-pose3d-crop-badge">
                  {{ t("comfy.pose3dAspectBadge", { ratio: aspectInfo.label }) }}
                </span>
                <span class="co-pose3d-view-badge">
                  {{
                    shotView === "auto"
                      ? t("comfy.pose3dAutoViewBadge", { view: viewLabel(inferredView) })
                      : viewLabel(shotView)
                  }}
                </span>
              </div>
            </div>

            <!-- Top Floating Mode & Hand Close-Up Bar -->
            <div class="co-pose3d-stage-top-bar">
              <div class="co-pose3d-pill-group">
                <button
                  type="button"
                  class="co-pose3d-pill"
                  :class="{ 'is-active': controlMode === 'ik' }"
                  data-testid="pose3d-mode-ik"
                  @click="handleSwitchMode('ik')"
                >
                  <PhCursorClick :size="14" />
                  <span>{{ t("comfy.pose3dModeIK") }}</span>
                </button>
                <button
                  type="button"
                  class="co-pose3d-pill"
                  :class="{ 'is-active': controlMode === 'fk' }"
                  data-testid="pose3d-mode-fk"
                  @click="handleSwitchMode('fk')"
                >
                  <PhArrowsClockwise :size="14" />
                  <span>{{ t("comfy.pose3dModeFK") }}</span>
                </button>
                <button
                  v-if="controlMode === 'ik'"
                  type="button"
                  class="co-pose3d-pill co-pose3d-pill-subtle"
                  :class="{ 'is-active': showPoleHandles }"
                  @click="handleTogglePoleHandles"
                >
                  <span>{{ t("comfy.pose3dPoleToggle") }}</span>
                </button>
                <button
                  v-else
                  type="button"
                  class="co-pose3d-pill co-pose3d-pill-subtle"
                  @click="handleToggleFKSpace"
                >
                  <span>{{ fkSpace === "local" ? t("comfy.pose3dSpaceLocal") : t("comfy.pose3dSpaceWorld") }}</span>
                </button>
              </div>

              <div class="co-pose3d-pill-group">
                <button
                  type="button"
                  class="co-pose3d-pill"
                  :class="{ 'is-active': handFocusSide === 'left' }"
                  data-testid="pose3d-focus-left-hand"
                  @click="handleFocusHand('left')"
                >
                  <PhHandPalm :size="14" />
                  <span>{{ t("comfy.pose3dFocusLeftHand") }}</span>
                </button>
                <button
                  type="button"
                  class="co-pose3d-pill"
                  :class="{ 'is-active': handFocusSide === 'right' }"
                  data-testid="pose3d-focus-right-hand"
                  @click="handleFocusHand('right')"
                >
                  <PhHandPalm :size="14" />
                  <span>{{ t("comfy.pose3dFocusRightHand") }}</span>
                </button>
                <button
                  v-if="handFocusSide"
                  type="button"
                  class="co-pose3d-pill is-highlight"
                  @click="handleExitHandFocus"
                >
                  <PhCamera :size="14" />
                  <span>{{ t("comfy.pose3dReturnFullView") }}</span>
                </button>
              </div>
            </div>

            <!-- Bottom Floating Camera Quick Strip -->
            <div class="co-pose3d-stage-bottom-bar">
              <div class="co-pose3d-cam-strip">
                <button
                  v-for="cam in framingPresets"
                  :key="cam.id"
                  type="button"
                  class="co-pose3d-cam-chip"
                  @click="handleCameraPreset(cam.id)"
                >
                  {{ t(cam.labelKey) }}
                </button>
                <span class="co-pose3d-cam-sep" aria-hidden="true" />
                <button
                  v-for="cam in anglePresets"
                  :key="cam.id"
                  type="button"
                  class="co-pose3d-cam-chip"
                  @click="handleCameraPreset(cam.id)"
                >
                  {{ t(cam.labelKey) }}
                </button>
              </div>
            </div>
          </div>

          <!-- Right / Bottom Inspector Panel -->
          <aside class="co-pose3d-inspector">
            <!-- Inspector Tabs (with mobile collapse toggle) -->
            <div class="co-pose3d-inspector-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                class="co-pose3d-tab-btn"
                :class="{ 'is-active': activeTab === 'presets' }"
                :aria-selected="activeTab === 'presets'"
                data-testid="pose3d-tab-presets"
                @click="activeTab = 'presets'; mobileSheetCollapsed = false"
              >
                <PhSparkle :size="14" />
                <span>{{ t("comfy.pose3dTabPresets") }}</span>
              </button>
              <button
                type="button"
                role="tab"
                class="co-pose3d-tab-btn"
                :class="{ 'is-active': activeTab === 'hands' }"
                :aria-selected="activeTab === 'hands'"
                data-testid="pose3d-tab-hands"
                @click="activeTab = 'hands'; mobileSheetCollapsed = false"
              >
                <PhHandPalm :size="14" />
                <span>{{ t("comfy.pose3dTabHands") }}</span>
              </button>
              <button
                type="button"
                role="tab"
                class="co-pose3d-tab-btn"
                :class="{ 'is-active': activeTab === 'joints' }"
                :aria-selected="activeTab === 'joints'"
                data-testid="pose3d-tab-joints"
                @click="activeTab = 'joints'; mobileSheetCollapsed = false"
              >
                <PhSlidersHorizontal :size="14" />
                <span>{{ t("comfy.pose3dTabJoints") }}</span>
              </button>
              <button
                type="button"
                role="tab"
                class="co-pose3d-tab-btn"
                :class="{ 'is-active': activeTab === 'output' }"
                :aria-selected="activeTab === 'output'"
                data-testid="pose3d-tab-output"
                @click="activeTab = 'output'; mobileSheetCollapsed = false"
              >
                <PhPerson :size="14" />
                <span>{{ t("comfy.pose3dTabOutput") }}</span>
              </button>
              <button
                type="button"
                class="co-pose3d-sheet-toggle"
                :aria-label="mobileSheetCollapsed ? t('comfy.pose3dExpandPanel') : t('comfy.pose3dCollapsePanel')"
                @click="mobileSheetCollapsed = !mobileSheetCollapsed"
              >
                <PhCaretUp v-if="mobileSheetCollapsed" :size="16" />
                <PhCaretDown v-else :size="16" />
              </button>
            </div>

            <div class="co-pose3d-inspector-body">
              <!-- Compact mobile-only fallback bar for actions hidden in <=440px top toolbar -->
              <div class="co-pose3d-xs-actions" role="group" :aria-label="t('comfy.pose3dModalTitle')">
                <button
                  type="button"
                  class="co-pose3d-xs-action-btn"
                  :disabled="!canRedo"
                  data-testid="pose3d-redo-xs-btn"
                  @click="handleRedo"
                >
                  <PhArrowUUpRight :size="14" />
                  <span>{{ t("comfy.pose3dRedo") }}</span>
                </button>
                <button
                  type="button"
                  class="co-pose3d-xs-action-btn"
                  data-testid="pose3d-snap-xs-btn"
                  @click="handleSnapGround"
                >
                  <PhAlignBottom :size="14" />
                  <span>{{ t("comfy.pose3dSnapGround") }}</span>
                </button>
                <button
                  type="button"
                  class="co-pose3d-xs-action-btn"
                  data-testid="pose3d-reset-xs-btn"
                  @click="handleResetPose"
                >
                  <PhArrowCounterClockwise :size="14" />
                  <span>{{ t("comfy.pose3dReset") }}</span>
                </button>
              </div>

              <!-- TAB 1: Body Starter Presets -->
              <div v-if="activeTab === 'presets'" class="co-pose3d-section">
                <p class="co-pose3d-helper-text">{{ t("comfy.pose3dPresetsHint") }}</p>
                <div class="co-pose3d-preset-grid">
                  <button
                    v-for="preset in COLABONE_POSE_3D_BODY_PRESETS"
                    :key="preset.id"
                    type="button"
                    class="co-pose3d-preset-card"
                    :class="{ 'is-active': poseState.presetId === preset.id }"
                    :data-testid="`pose3d-preset-${preset.id}`"
                    @click="handleApplyBodyPreset(preset.id)"
                  >
                    <span class="co-pose3d-preset-name">{{ t(preset.labelKey) }}</span>
                  </button>
                </div>
              </div>

              <!-- TAB 2: Hands & Individual Fingers -->
              <div v-else-if="activeTab === 'hands'" class="co-pose3d-section">
                <div class="co-pose3d-row-between">
                  <div class="co-pose3d-seg-group">
                    <button
                      type="button"
                      class="co-pose3d-seg-btn"
                      :class="{ 'is-active': handSideTarget === 'left' }"
                      @click="handSideTarget = 'left'"
                    >
                      {{ t("comfy.pose3dLeftHand") }}
                    </button>
                    <button
                      type="button"
                      class="co-pose3d-seg-btn"
                      :class="{ 'is-active': handSideTarget === 'right' }"
                      @click="handSideTarget = 'right'"
                    >
                      {{ t("comfy.pose3dRightHand") }}
                    </button>
                    <button
                      type="button"
                      class="co-pose3d-seg-btn"
                      :class="{ 'is-active': handSideTarget === 'both' }"
                      @click="handSideTarget = 'both'"
                    >
                      {{ t("comfy.pose3dBothHands") }}
                    </button>
                  </div>
                  <button
                    type="button"
                    class="co-pose3d-mini-btn"
                    @click="handFocusSide ? handleExitHandFocus() : handleFocusHand(activeHandReadSide)"
                  >
                    {{ handFocusSide ? t("comfy.pose3dReturnFullView") : t("comfy.pose3dZoomToHand") }}
                  </button>
                </div>

                <div class="co-pose3d-subhead">{{ t("comfy.pose3dHandPresetsTitle") }}</div>
                <div class="co-pose3d-chip-grid">
                  <button
                    v-for="hp in COLABONE_POSE_3D_HAND_PRESETS"
                    :key="hp.id"
                    type="button"
                    class="co-pose3d-chip-btn"
                    :data-testid="`pose3d-hand-preset-${hp.id}`"
                    @click="handleApplyHandPreset(hp.id)"
                  >
                    {{ t(hp.labelKey) }}
                  </button>
                </div>

                <div class="co-pose3d-subhead">{{ t("comfy.pose3dFingerCurlTitle") }}</div>
                <div class="co-pose3d-slider-list">
                  <label
                    v-for="finger in FINGER_NAMES"
                    :key="finger"
                    class="co-pose3d-slider-row"
                  >
                    <span class="co-pose3d-slider-label">{{ fingerLabel(finger) }}</span>
                    <input
                      type="range"
                      min="0"
                      max="100"
                      step="1"
                      class="co-pose3d-range"
                      :value="getFingerCurlPct(finger)"
                      @input="handleFingerCurlInput(finger, Number(($event.target as HTMLInputElement).value), false)"
                      @change="handleFingerCurlInput(finger, Number(($event.target as HTMLInputElement).value), true)"
                    />
                    <span class="co-pose3d-slider-val">{{ getFingerCurlPct(finger) }}%</span>
                  </label>
                  <label class="co-pose3d-slider-row">
                    <span class="co-pose3d-slider-label">{{ t("comfy.pose3dFingerSpread") }}</span>
                    <input
                      type="range"
                      min="-35"
                      max="100"
                      step="1"
                      class="co-pose3d-range"
                      :value="handSpreadPct"
                      @input="handleHandSpreadInput(Number(($event.target as HTMLInputElement).value), false)"
                      @change="handleHandSpreadInput(Number(($event.target as HTMLInputElement).value), true)"
                    />
                    <span class="co-pose3d-slider-val">{{ handSpreadPct }}%</span>
                  </label>
                </div>

                <!-- Individual Phalanx Fine-Tuning Accordion -->
                <div class="co-pose3d-accordion">
                  <button
                    type="button"
                    class="co-pose3d-accordion-trigger"
                    @click="showPhalanxDetail = !showPhalanxDetail"
                  >
                    <span>{{ t("comfy.pose3dPhalanxDetailTitle") }}</span>
                    <PhCaretUp v-if="showPhalanxDetail" :size="14" />
                    <PhCaretDown v-else :size="14" />
                  </button>
                  <div v-if="showPhalanxDetail" class="co-pose3d-accordion-body">
                    <div class="co-pose3d-chip-row">
                      <button
                        v-for="finger in FINGER_NAMES"
                        :key="finger"
                        type="button"
                        class="co-pose3d-chip-btn"
                        :class="{ 'is-active': activeDetailFinger === finger }"
                        @click="activeDetailFinger = finger"
                      >
                        {{ fingerLabel(finger) }}
                      </button>
                    </div>
                    <div class="co-pose3d-slider-list">
                      <label
                        v-for="(jId, idx) in activeFingerJointIds"
                        :key="jId"
                        class="co-pose3d-slider-row"
                      >
                        <span class="co-pose3d-slider-label">
                          {{ phalanxLabel(idx + 1) }}
                        </span>
                        <input
                          type="range"
                          :min="phalanxCurlBoundsDeg(jId)[0]"
                          :max="phalanxCurlBoundsDeg(jId)[1]"
                          step="1"
                          class="co-pose3d-range"
                          :value="handlePhalanxCurlDeg(jId)"
                          @input="handlePhalanxCurlInput(jId, Number(($event.target as HTMLInputElement).value), false)"
                          @change="handlePhalanxCurlInput(jId, Number(($event.target as HTMLInputElement).value), true)"
                        />
                        <span class="co-pose3d-slider-val">{{ handlePhalanxCurlDeg(jId) }}°</span>
                      </label>
                    </div>
                  </div>
                </div>
              </div>

              <!-- TAB 3: Full-Body Joint Fine-Tuning -->
              <div v-else-if="activeTab === 'joints'" class="co-pose3d-section">
                <div class="co-pose3d-chip-row">
                  <button
                    v-for="reg in BODY_REGIONS"
                    :key="reg"
                    type="button"
                    class="co-pose3d-chip-btn"
                    :class="{ 'is-active': activeBodyRegion === reg }"
                    @click="activeBodyRegion = reg"
                  >
                    {{ regionLabel(reg) }}
                  </button>
                </div>

                <div class="co-pose3d-chip-grid">
                  <button
                    v-for="jId in regionJoints"
                    :key="jId"
                    type="button"
                    class="co-pose3d-chip-btn"
                    :class="{ 'is-active': selectedJoint === jId }"
                    @click="handleSelectJointFromPanel(jId)"
                  >
                    {{ jointLabel(jId) }}
                  </button>
                </div>

                <div class="co-pose3d-joint-card">
                  <div class="co-pose3d-row-between">
                    <strong class="co-pose3d-joint-title">{{ jointLabel(selectedJoint) }}</strong>
                    <div class="co-pose3d-row-actions">
                      <button
                        v-if="selectedJointMeta.side !== 'center'"
                        type="button"
                        class="co-pose3d-mini-btn"
                        @click="handleCopyJointToOppositeSide"
                      >
                        {{ t("comfy.pose3dCopySymmetric") }}
                      </button>
                      <button
                        type="button"
                        class="co-pose3d-mini-btn"
                        @click="handleResetSelectedJoint"
                      >
                        {{ t("comfy.pose3dResetJoint") }}
                      </button>
                    </div>
                  </div>

                  <div class="co-pose3d-slider-list">
                    <label class="co-pose3d-slider-row">
                      <span class="co-pose3d-slider-label">{{ t("comfy.pose3dAxisPitch") }}</span>
                      <input
                        type="range"
                        :min="selectedJointLimitsDeg.x[0]"
                        :max="selectedJointLimitsDeg.x[1]"
                        step="1"
                        class="co-pose3d-range"
                        :value="selectedJointDeg[0]"
                        @input="handleJointAxisInput(0, Number(($event.target as HTMLInputElement).value), false)"
                        @change="handleJointAxisInput(0, Number(($event.target as HTMLInputElement).value), true)"
                      />
                      <span class="co-pose3d-slider-val">{{ selectedJointDeg[0] }}°</span>
                    </label>
                    <label class="co-pose3d-slider-row">
                      <span class="co-pose3d-slider-label">{{ t("comfy.pose3dAxisYaw") }}</span>
                      <input
                        type="range"
                        :min="selectedJointLimitsDeg.y[0]"
                        :max="selectedJointLimitsDeg.y[1]"
                        step="1"
                        class="co-pose3d-range"
                        :value="selectedJointDeg[1]"
                        @input="handleJointAxisInput(1, Number(($event.target as HTMLInputElement).value), false)"
                        @change="handleJointAxisInput(1, Number(($event.target as HTMLInputElement).value), true)"
                      />
                      <span class="co-pose3d-slider-val">{{ selectedJointDeg[1] }}°</span>
                    </label>
                    <label class="co-pose3d-slider-row">
                      <span class="co-pose3d-slider-label">{{ t("comfy.pose3dAxisRoll") }}</span>
                      <input
                        type="range"
                        :min="selectedJointLimitsDeg.z[0]"
                        :max="selectedJointLimitsDeg.z[1]"
                        step="1"
                        class="co-pose3d-range"
                        :value="selectedJointDeg[2]"
                        @input="handleJointAxisInput(2, Number(($event.target as HTMLInputElement).value), false)"
                        @change="handleJointAxisInput(2, Number(($event.target as HTMLInputElement).value), true)"
                      />
                      <span class="co-pose3d-slider-val">{{ selectedJointDeg[2] }}°</span>
                    </label>
                  </div>
                </div>

                <!-- Root Hip Height / Ground Position -->
                <div class="co-pose3d-joint-card">
                  <div class="co-pose3d-row-between">
                    <strong class="co-pose3d-joint-title">{{ t("comfy.pose3dRootPositionTitle") }}</strong>
                    <button type="button" class="co-pose3d-mini-btn" @click="handleSnapGround">
                      {{ t("comfy.pose3dSnapGround") }}
                    </button>
                  </div>
                  <div class="co-pose3d-slider-list">
                    <label class="co-pose3d-slider-row">
                      <span class="co-pose3d-slider-label">{{ t("comfy.pose3dRootHeight") }}</span>
                      <input
                        type="range"
                        min="-0.85"
                        max="0.7"
                        step="0.01"
                        class="co-pose3d-range"
                        :value="poseState.rootPosition[1]"
                        @input="handleRootPositionInput(1, Number(($event.target as HTMLInputElement).value), false)"
                        @change="handleRootPositionInput(1, Number(($event.target as HTMLInputElement).value), true)"
                      />
                      <span class="co-pose3d-slider-val">{{ Math.round(poseState.rootPosition[1] * 100) }}cm</span>
                    </label>
                  </div>
                </div>
              </div>

              <!-- TAB 4: Output View, Label & Optional Refinement Note -->
              <div v-else class="co-pose3d-section">
                <div class="co-pose3d-field">
                  <label class="co-pose3d-field-label" for="co-pose3d-label-input">
                    {{ t("comfy.pose3dShotNameLabel") }}
                  </label>
                  <input
                    id="co-pose3d-label-input"
                    v-model="shotLabel"
                    type="text"
                    maxlength="20"
                    class="co-pose3d-input"
                    :placeholder="t('comfy.pose3dShotNamePlaceholder')"
                  />
                </div>

                <div class="co-pose3d-field">
                  <span class="co-pose3d-field-label">{{ t("comfy.pose3dShotViewLabel") }}</span>
                  <div class="co-pose3d-chip-row">
                    <button
                      v-for="v in VIEW_OPTIONS"
                      :key="v"
                      type="button"
                      class="co-pose3d-chip-btn"
                      :class="{ 'is-active': shotView === v }"
                      @click="shotView = v"
                    >
                      {{
                        v === "auto"
                          ? t("comfy.pose3dAutoViewOption", { view: viewLabel(inferredView) })
                          : viewLabel(v)
                      }}
                    </button>
                  </div>
                </div>

                <div class="co-pose3d-field">
                  <label class="co-pose3d-field-label" for="co-pose3d-note-input">
                    {{ t("comfy.pose3dShotNoteLabel") }}
                  </label>
                  <textarea
                    id="co-pose3d-note-input"
                    v-model="shotNote"
                    rows="3"
                    maxlength="500"
                    class="co-pose3d-textarea"
                    :placeholder="t('comfy.pose3dShotNotePlaceholder')"
                  />
                </div>

                <div class="co-pose3d-tips-box">
                  <div class="co-pose3d-tips-title">{{ t("comfy.pose3dTipsTitle") }}</div>
                  <ul class="co-pose3d-tips-list">
                    <li>{{ t("comfy.pose3dTip1") }}</li>
                    <li>{{ t("comfy.pose3dTip2") }}</li>
                    <li>{{ t("comfy.pose3dTip3") }}</li>
                  </ul>
                </div>
              </div>
            </div>
          </aside>
        </div>

        <!-- Desktop Footer -->
        <footer class="co-pose3d-footer">
          <div class="co-pose3d-footer-hint">
            {{ controlMode === "ik" ? t("comfy.pose3dFooterHintIK") : t("comfy.pose3dFooterHintFK") }}
          </div>
          <div class="co-pose3d-footer-actions">
            <button
              type="button"
              class="co-pose3d-btn-secondary"
              :disabled="isBusy"
              @click="handleRequestClose"
            >
              {{ t("common.cancel") }}
            </button>
            <button
              type="button"
              class="co-pose3d-btn-primary"
              :disabled="isBusy"
              data-testid="pose3d-confirm-btn"
              @click="handleConfirm"
            >
              <PhSpinnerGap v-if="isBusy" :size="15" class="co-spin" />
              <PhCheck v-else :size="15" weight="bold" />
              <span>
                {{
                  editingIndex !== null
                    ? t("comfy.pose3dUpdateShotBtn")
                    : t("comfy.pose3dAddShotBtn")
                }}
              </span>
            </button>
          </div>
        </footer>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.co-pose3d-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1080;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: rgba(15, 23, 42, 0.56);
  backdrop-filter: blur(4px);
  -webkit-backdrop-filter: blur(4px);
}

.co-pose3d-dialog {
  display: flex;
  flex-direction: column;
  width: min(1240px, 95vw);
  height: min(860px, 92dvh);
  background: var(--co-surface);
  color: var(--co-text);
  border: 1px solid var(--co-border);
  border-radius: 16px;
  overflow: hidden;
  outline: none;
  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.34);
}

.co-pose3d-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  border-bottom: 1px solid var(--co-border);
  background: var(--co-surface);
  flex-shrink: 0;
}

.co-pose3d-header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  flex-wrap: wrap;
}

.co-pose3d-title-icon {
  color: var(--co-accent);
  flex-shrink: 0;
}

.co-pose3d-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
}

.co-pose3d-body-switch,
.co-pose3d-seg-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: 9px;
  background: var(--co-subtle);
  border: 1px solid var(--co-border);
}

.co-pose3d-seg-btn {
  border: 0;
  background: transparent;
  color: var(--co-muted);
  font-size: 12px;
  font-weight: 500;
  padding: 4px 10px;
  border-radius: 7px;
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease;
  white-space: nowrap;
}

.co-pose3d-seg-btn.is-active {
  background: var(--co-surface);
  color: var(--co-text);
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
}

.co-pose3d-seg-btn.is-recommended {
  color: var(--co-accent);
  font-weight: 600;
}

.co-pose3d-mismatch-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 16px;
  background: rgba(217, 119, 6, 0.12);
  border-bottom: 1px solid rgba(217, 119, 6, 0.32);
  color: var(--co-text);
  font-size: 12px;
  flex-shrink: 0;
  flex-wrap: wrap;
}

.co-pose3d-mismatch-text {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #b45309;
  font-weight: 500;
}

:root[data-theme="dark"] .co-pose3d-mismatch-text {
  color: #fbbf24;
}

.co-pose3d-mismatch-btn {
  border: 1px solid rgba(217, 119, 6, 0.48);
  background: rgba(217, 119, 6, 0.16);
  color: #92400e;
  font-size: 12px;
  font-weight: 600;
  padding: 3px 10px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s ease, border-color 0.15s ease;
}

:root[data-theme="dark"] .co-pose3d-mismatch-btn {
  color: #fde68a;
}

.co-pose3d-mismatch-btn:hover {
  background: rgba(217, 119, 6, 0.26);
  border-color: rgba(217, 119, 6, 0.72);
}

.co-pose3d-header-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.co-pose3d-icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  cursor: pointer;
  transition: background-color 0.15s ease, border-color 0.15s ease, opacity 0.15s ease;
}

.co-pose3d-icon-btn:hover:not(:disabled) {
  background: var(--co-canvas);
  border-color: var(--co-accent);
}

.co-pose3d-icon-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.co-pose3d-mobile-confirm {
  display: none;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 10px;
  border-radius: 8px;
  border: 0;
  background: var(--co-accent);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.co-pose3d-main {
  flex: 1;
  min-height: 0;
  display: flex;
  overflow: hidden;
}

.co-pose3d-stage-wrap {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
  min-height: 0;
  background: var(--co-canvas);
  overflow: hidden;
  user-select: none;
  touch-action: none;
}

.co-pose3d-canvas-host {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.co-pose3d-fallback-banner {
  position: absolute;
  top: 56px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 6;
  max-width: calc(100% - 24px);
  padding: 6px 12px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.82);
  color: #fff;
  font-size: 12px;
  text-align: center;
  pointer-events: none;
}

.co-pose3d-fallback-banner.is-error {
  background: rgba(220, 38, 38, 0.92);
}

.co-pose3d-crop-overlay {
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 2;
}

.co-pose3d-crop-frame {
  position: relative;
  border: 1.5px dashed rgba(20, 184, 166, 0.85);
  box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.28);
  border-radius: 4px;
}

.co-pose3d-crop-badge,
.co-pose3d-view-badge {
  position: absolute;
  left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(15, 23, 42, 0.62);
  color: #f8fafc;
  font-size: 11px;
  font-weight: 500;
  letter-spacing: 0.01em;
}

.co-pose3d-crop-badge {
  top: 52px;
}

.co-pose3d-view-badge {
  bottom: 48px;
}

.co-pose3d-stage-top-bar {
  position: absolute;
  top: 10px;
  left: 10px;
  right: 10px;
  z-index: 4;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  pointer-events: none;
  flex-wrap: wrap;
}

.co-pose3d-pill-group {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.86);
  border: 1px solid rgba(15, 23, 42, 0.12);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  pointer-events: auto;
  box-shadow: 0 4px 14px rgba(15, 23, 42, 0.1);
}

:root[data-theme="dark"] .co-pose3d-pill-group {
  background: rgba(24, 30, 40, 0.84);
  border-color: rgba(255, 255, 255, 0.14);
}

.co-pose3d-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  border: 0;
  background: transparent;
  color: var(--co-text);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.co-pose3d-pill.is-active {
  background: var(--co-accent);
  color: #fff;
}

.co-pose3d-pill.is-highlight {
  background: #f59e0b;
  color: #111827;
  font-weight: 600;
}

.co-pose3d-pill-subtle {
  color: var(--co-muted);
}

.co-pose3d-stage-bottom-bar {
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: 10px;
  z-index: 4;
  display: flex;
  justify-content: center;
  pointer-events: none;
}

.co-pose3d-cam-strip {
  display: flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  overflow-x: auto;
  padding: 4px 6px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.86);
  border: 1px solid rgba(15, 23, 42, 0.12);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  pointer-events: auto;
  scrollbar-width: none;
}

.co-pose3d-cam-strip::-webkit-scrollbar {
  display: none;
}

:root[data-theme="dark"] .co-pose3d-cam-strip {
  background: rgba(24, 30, 40, 0.84);
  border-color: rgba(255, 255, 255, 0.14);
}

.co-pose3d-cam-chip {
  border: 0;
  background: transparent;
  color: var(--co-text);
  font-size: 11.5px;
  font-weight: 500;
  padding: 4px 8px;
  border-radius: 999px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s ease;
}

.co-pose3d-cam-chip:hover {
  background: rgba(148, 163, 184, 0.24);
}

.co-pose3d-cam-sep {
  width: 1px;
  height: 14px;
  background: var(--co-border);
  flex-shrink: 0;
  margin: 0 2px;
}

.co-pose3d-inspector {
  width: 358px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  border-left: 1px solid var(--co-border);
  background: var(--co-surface);
  min-height: 0;
}

.co-pose3d-inspector-tabs {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 8px 10px;
  border-bottom: 1px solid var(--co-border);
  flex-shrink: 0;
}

.co-pose3d-tab-btn {
  flex: 1 1 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 32px;
  padding: 0 6px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--co-muted);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}

.co-pose3d-tab-btn.is-active {
  background: var(--co-canvas);
  border-color: var(--co-border);
  color: var(--co-accent);
  font-weight: 600;
}

.co-pose3d-sheet-toggle {
  display: none;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  border: 1px solid var(--co-border);
  background: var(--co-canvas);
  color: var(--co-text);
  cursor: pointer;
  flex-shrink: 0;
}

.co-pose3d-inspector-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 12px 14px 16px;
}

.co-pose3d-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.co-pose3d-helper-text {
  margin: 0;
  font-size: 12px;
  color: var(--co-muted);
  line-height: 1.5;
}

.co-pose3d-preset-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.co-pose3d-preset-card {
  display: flex;
  align-items: center;
  justify-content: center;
  text-align: center;
  min-height: 44px;
  padding: 8px 10px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-canvas);
  color: var(--co-text);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}

.co-pose3d-preset-card:hover {
  border-color: var(--co-accent);
}

.co-pose3d-preset-card.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-pose3d-row-between {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.co-pose3d-row-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.co-pose3d-subhead {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-muted);
}

.co-pose3d-chip-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-pose3d-chip-row {
  display: flex;
  align-items: center;
  gap: 6px;
  overflow-x: auto;
  padding-bottom: 2px;
  scrollbar-width: none;
}

.co-pose3d-chip-row::-webkit-scrollbar {
  display: none;
}

.co-pose3d-chip-btn {
  border: 1px solid var(--co-border);
  background: var(--co-canvas);
  color: var(--co-text);
  font-size: 12px;
  font-weight: 500;
  padding: 5px 10px;
  border-radius: 8px;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}

.co-pose3d-chip-btn:hover {
  border-color: var(--co-accent);
}

.co-pose3d-chip-btn.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
  color: var(--co-accent-strong);
  font-weight: 600;
}

.co-pose3d-mini-btn {
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 11.5px;
  font-weight: 500;
  padding: 4px 8px;
  border-radius: 7px;
  cursor: pointer;
  white-space: nowrap;
}

.co-pose3d-mini-btn:hover {
  border-color: var(--co-accent);
  color: var(--co-accent);
}

.co-pose3d-slider-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-pose3d-slider-row {
  display: grid;
  grid-template-columns: 64px 1fr 44px;
  align-items: center;
  gap: 8px;
  min-height: 28px;
}

.co-pose3d-slider-label {
  font-size: 12px;
  color: var(--co-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.co-pose3d-range {
  width: 100%;
  accent-color: var(--co-accent);
  cursor: pointer;
}

.co-pose3d-slider-val {
  font-size: 11.5px;
  font-variant-numeric: tabular-nums;
  color: var(--co-text);
  text-align: right;
}

.co-pose3d-joint-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-canvas);
}

.co-pose3d-joint-title {
  font-size: 13px;
  font-weight: 600;
}

.co-pose3d-accordion {
  border: 1px solid var(--co-border);
  border-radius: 10px;
  overflow: hidden;
}

.co-pose3d-accordion-trigger {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 12px;
  border: 0;
  background: var(--co-canvas);
  color: var(--co-text);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}

.co-pose3d-accordion-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 10px 12px;
  border-top: 1px solid var(--co-border);
}

.co-pose3d-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.co-pose3d-field-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--co-text);
}

.co-pose3d-input,
.co-pose3d-textarea {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--co-border);
  border-radius: 8px;
  background: var(--co-canvas);
  color: var(--co-text);
  font-family: inherit;
  font-size: 13px;
  padding: 7px 10px;
  outline: none;
}

.co-pose3d-input:focus,
.co-pose3d-textarea:focus {
  border-color: var(--co-accent);
}

.co-pose3d-tips-box {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-canvas);
}

.co-pose3d-tips-title {
  font-size: 12px;
  font-weight: 600;
  margin-bottom: 6px;
}

.co-pose3d-tips-list {
  margin: 0;
  padding-left: 16px;
  font-size: 12px;
  color: var(--co-muted);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-pose3d-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 16px;
  border-top: 1px solid var(--co-border);
  background: var(--co-surface);
  flex-shrink: 0;
}

.co-pose3d-footer-hint {
  font-size: 12px;
  color: var(--co-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-pose3d-footer-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.co-pose3d-btn-secondary,
.co-pose3d-btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 36px;
  padding: 0 16px;
  border-radius: 9px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.co-pose3d-btn-secondary {
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
}

.co-pose3d-btn-secondary:hover:not(:disabled) {
  background: var(--co-canvas);
}

.co-pose3d-btn-primary {
  border: 0;
  background: var(--co-accent);
  color: #fff;
}

.co-pose3d-btn-primary:hover:not(:disabled) {
  filter: brightness(1.06);
}

.co-pose3d-btn-primary:disabled,
.co-pose3d-btn-secondary:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.co-spin {
  animation: co-pose3d-spin var(--co-spin-duration, 4s) linear infinite;
}

@keyframes co-pose3d-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

/* Mobile & narrow tablet fullscreen workbench layout */
@media (max-width: 899px) {
  .co-pose3d-backdrop {
    padding: 0;
  }

  .co-pose3d-dialog {
    width: 100vw;
    height: 100dvh;
    border-radius: 0;
    border: 0;
  }

  .co-pose3d-header {
    padding: calc(6px + var(--co-safe-top, 0px))
      calc(8px + var(--co-safe-right, 0px)) 6px
      calc(8px + var(--co-safe-left, 0px));
    gap: 6px;
  }

  .co-pose3d-header-left {
    gap: 6px;
    flex-wrap: nowrap;
  }

  .co-pose3d-header-actions {
    gap: 4px;
  }

  .co-pose3d-seg-btn {
    padding: 4px 8px;
    font-size: 11.5px;
  }

  .co-pose3d-icon-btn {
    width: 28px;
    height: 28px;
  }

  .co-pose3d-title {
    display: none;
  }

  .co-pose3d-desktop-only {
    display: none;
  }

  .co-pose3d-mobile-confirm {
    display: inline-flex;
    height: 28px;
    padding: 0 9px;
  }

  .co-pose3d-crop-badge {
    top: 84px;
  }

  .co-pose3d-fallback-banner {
    top: 88px;
  }

  .co-pose3d-view-badge {
    bottom: 46px;
  }

  .co-pose3d-pill-group {
    max-width: 100%;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .co-pose3d-pill-group::-webkit-scrollbar {
    display: none;
  }

  .co-pose3d-pill {
    font-size: 11.5px;
    padding: 4px 8px;
  }

  .co-pose3d-inspector-tabs {
    overflow-x: auto;
    scrollbar-width: none;
    padding: 6px 8px;
  }

  .co-pose3d-inspector-tabs::-webkit-scrollbar {
    display: none;
  }

  .co-pose3d-tab-btn {
    flex: 1 0 auto;
    padding: 0 7px;
    font-size: 11.5px;
  }

  .co-pose3d-main {
    flex-direction: column;
  }

  .co-pose3d-stage-wrap {
    flex: 1 1 56%;
    min-height: 200px;
  }

  .co-pose3d-main.is-sheet-collapsed .co-pose3d-stage-wrap {
    flex: 1 1 auto;
  }

  .co-pose3d-inspector {
    width: 100%;
    flex: 0 0 42dvh;
    border-left: 0;
    border-top: 1px solid var(--co-border);
    padding-bottom: var(--co-safe-bottom, 0px);
  }

  .co-pose3d-main.is-sheet-collapsed .co-pose3d-inspector {
    flex: 0 0 auto;
  }

  .co-pose3d-main.is-sheet-collapsed .co-pose3d-inspector-body {
    display: none;
  }

  .co-pose3d-sheet-toggle {
    display: inline-flex;
    flex-shrink: 0;
  }

  .co-pose3d-slider-row {
    min-height: 36px;
  }

  .co-pose3d-footer {
    display: none;
  }
}

.co-pose3d-xs-actions {
  display: none;
  align-items: center;
  gap: 6px;
  margin-bottom: 10px;
}

.co-pose3d-xs-action-btn {
  flex: 1 1 0;
  min-width: 0;
  height: 30px;
  padding: 0 8px;
  border-radius: 7px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: var(--co-text);
  font-size: 11.5px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
}

.co-pose3d-xs-action-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

@media (max-width: 440px) {
  .co-pose3d-hide-xs {
    display: none;
  }

  .co-pose3d-xs-actions {
    display: flex;
  }

  .co-pose3d-tab-btn svg {
    display: none;
  }
}

@media (max-width: 899px) and (max-height: 520px) {
  .co-pose3d-main {
    flex-direction: row;
  }

  .co-pose3d-stage-wrap {
    flex: 1 1 auto;
    min-height: 0;
  }

  .co-pose3d-inspector,
  .co-pose3d-main.is-sheet-collapsed .co-pose3d-inspector {
    width: 290px;
    flex: 0 0 290px;
    border-top: 0;
    border-left: 1px solid var(--co-border);
  }

  .co-pose3d-main.is-sheet-collapsed .co-pose3d-inspector-body {
    display: block;
  }

  .co-pose3d-sheet-toggle {
    display: none;
  }

  .co-pose3d-tab-btn svg {
    display: none;
  }

  .co-pose3d-crop-badge {
    top: 84px;
  }

  .co-pose3d-fallback-banner {
    top: 88px;
  }
}
</style>
