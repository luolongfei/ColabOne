<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Alert as AAlert,
  Button as AButton,
  Input as AInput,
  InputNumber as AInputNumber,
  Popover as APopover,
  Progress as AProgress,
  Select as ASelect,
  SelectOption as ASelectOption,
  Switch as ASwitch,
  Tag as ATag,
  Textarea as ATextarea,
} from "ant-design-vue";
import {
  PhCaretLeft,
  PhCaretRight,
  PhCheck,
  PhCrosshair,
  PhFilmStrip,
  PhFolderSimplePlus,
  PhHardDrives,
  PhMagicWand,
  PhMusicNotes,
  PhPlay,
  PhScissors,
  PhShieldCheck,
  PhSparkle,
  PhSquare,
  PhTrash,
  PhUploadSimple,
  PhUserCircle,
  PhWaveform,
} from "@phosphor-icons/vue";
import ColabOneWizardStepper, {
  type ColabOneWizardStepItem,
} from "./ColabOneWizardStepper.vue";
import {
  colabOneApplyAudioToAnimeCast,
  colabOneAudioExtractCapabilities,
  colabOneAudioExtractProbe,
  colabOneAudioExtractSam3Preview,
  colabOneClearAudioExtractCache,
  colabOneGetAudioExtractCacheStatus,
  colabOneImportOutputToAudioLibrary,
  colabOneListAnimeCast,
  colabOneUpdateAudioLibrary,
  colabOneUploadAudioExtractMedia,
} from "./api";
import {
  COLABONE_AUDIO_EXTRACT_PROMPT_PRESETS,
  extractColabOneAudioStemsFromOutputs,
  formatColabOneMediaTime,
  normalizeColabOneCanvasBox,
  normalizeColabOneCanvasPoint,
  serializeColabOneVisualPrompt,
  validateColabOneClipRange,
} from "./colabOneAudioExtract";
import { t } from "./i18n";
import type {
  ColabOneAnimeCastRecord,
  ColabOneAudioExtractCacheGroup,
  ColabOneAudioExtractCapabilities,
  ColabOneAudioExtractFaceCard,
  ColabOneAudioExtractPoint,
  ColabOneAudioExtractProbeResult,
  ColabOneAudioExtractSam3PreviewResult,
  ColabOneAudioExtractStemMeta,
  WorkflowOutput,
} from "./types";
import type { ColabOneMessageKey } from "./i18n/locales/zh-CN";

const SCENE_MODE_OPTIONS: ReadonlyArray<{
  id: string;
  labelKey: ColabOneMessageKey;
  descKey: ColabOneMessageKey;
}> = [
  { id: "cinema_drama", labelKey: "audioExtract.modeCinema", descKey: "audioExtract.modeCinemaDesc" },
  { id: "anime_voice", labelKey: "audioExtract.modeAnime", descKey: "audioExtract.modeAnimeDesc" },
  { id: "music_mv", labelKey: "audioExtract.modeMusic", descKey: "audioExtract.modeMusicDesc" },
  { id: "universal_prompt", labelKey: "audioExtract.modeUniversal", descKey: "audioExtract.modeUniversalDesc" },
];

const props = defineProps<{
  fieldValues: Record<string, string | number | boolean | undefined>;
  outputs: WorkflowOutput[];
  getOutputPreviewSrc: (item: WorkflowOutput) => string;
  loadOutputPreview?: (item: WorkflowOutput) => Promise<void>;
  isOutputPreviewLoading?: (id: string) => boolean;
  runtimeId?: string;
  gpuReady: boolean;
  running: boolean;
  shareMode?: boolean;
  canApplyAnimeCast?: boolean;
  resetSeq?: number;
}>();

const emit = defineEmits<{
  "update-field": [key: string, value: string | number | boolean];
  "open-audio-library": [opts: { mode: "manage" | "picker"; category?: string; targetField?: string }];
  "uploading-change": [uploading: boolean];
  notify: [message: string, kind?: "info" | "success" | "warning" | "error"];
}>();

// Local media & chunked upload state
const studioRootRef = ref<HTMLElement | null>(null);
const fileInputRef = ref<HTMLInputElement | null>(null);
const videoElRef = ref<HTMLVideoElement | null>(null);
const audioElRef = ref<HTMLAudioElement | null>(null);
const localFile = ref<File | null>(null);
const localObjectUrl = ref<string>("");
const localIsVideo = ref(false);
const localDurationSec = ref(0);
const currentPlayTimeSec = ref(0);
const uploading = ref(false);
const uploadProgress = ref(0);
const uploadedSignature = ref("");
const isMediaDragging = ref(false);
let activeUploadPromise: Promise<string> | null = null;
let activeUploadSig = "";
let mediaSelectionGen = 0;
let disposed = false;
let activeCanvasPointerId: number | null = null;
let sam3HintDebounceTimer: ReturnType<typeof setTimeout> | null = null;

// Probe & visual interaction state
const probing = ref(false);
const probeResult = ref<ColabOneAudioExtractProbeResult | null>(null);
const visualTab = ref<"face_cards" | "sam3_canvas">("face_cards");
const selectedFaceIds = ref<string[]>([]);

// SAM 3 interactive canvas state
const canvasWrapRef = ref<HTMLElement | null>(null);
const activeFrameSec = ref(0);
const activeFrameDataUrl = ref("");
const canvasTool = ref<"pos" | "neg" | "box">("pos");
const canvasPoints = ref<ColabOneAudioExtractPoint[]>([]);
const canvasBox = ref<[number, number, number, number] | null>(null);
const boxDragStart = ref<{ x: number; y: number } | null>(null);
const sam3TextHint = ref("");
const sam3Previewing = ref(false);
const sam3Preview = ref<ColabOneAudioExtractSam3PreviewResult | null>(null);

// Capabilities & cache management
const capabilities = ref<ColabOneAudioExtractCapabilities | null>(null);
const cacheOpen = ref(false);
const cacheLoading = ref(false);
const cacheGroups = ref<ColabOneAudioExtractCacheGroup[]>([]);
const cacheTotalMib = ref(0);

// Stem results archive state
const editedRefTexts = ref<Record<string, string>>({});
const savedStemIds = ref<Record<string, string>>({});
const savingStemId = ref("");
const animeCastList = ref<ColabOneAnimeCastRecord[]>([]);
const applyingCastStemId = ref("");

const sceneMode = computed({
  get: () => String(props.fieldValues["pipeline.scene_mode"] || "cinema_drama"),
  set: (v: string) => emit("update-field", "pipeline.scene_mode", v),
});
const qualityTier = computed({
  get: () => String(props.fieldValues["pipeline.quality_tier"] || "ceiling_ensemble"),
  set: (v: string) => emit("update-field", "pipeline.quality_tier", v),
});
const extractionTargets = computed({
  get: () => String(props.fieldValues["pipeline.extraction_targets"] || "all_stems_and_speakers"),
  set: (v: string) => emit("update-field", "pipeline.extraction_targets", v),
});
const genderFilter = computed({
  get: () => String(props.fieldValues["pipeline.gender_filter"] || "all"),
  set: (v: string) => emit("update-field", "pipeline.gender_filter", v),
});
const textPrompt = computed({
  get: () => String(props.fieldValues["pipeline.text_prompt"] || ""),
  set: (v: string) => emit("update-field", "pipeline.text_prompt", v),
});
const startSec = computed({
  get: () => Number(props.fieldValues["pipeline.start_sec"] || 0),
  set: (v: number) => emit("update-field", "pipeline.start_sec", Math.max(0, Number(v) || 0)),
});
const endSec = computed({
  get: () => Number(props.fieldValues["pipeline.end_sec"] || 0),
  set: (v: number) => emit("update-field", "pipeline.end_sec", Math.max(0, Number(v) || 0)),
});
const mediaInputId = computed(() =>
  String(props.fieldValues["pipeline.media_input_id"] || ""),
);
const mediaFilename = computed(() =>
  String(props.fieldValues["pipeline.media_filename"] || localFile.value?.name || ""),
);

const clipValidation = computed(() =>
  validateColabOneClipRange(
    startSec.value,
    endSec.value,
    localDurationSec.value || probeResult.value?.duration_sec || 0,
  ),
);

const extractedStems = computed(() =>
  extractColabOneAudioStemsFromOutputs(props.outputs || []),
);

const speakerStems = computed(() =>
  extractedStems.value.filter(
    (s) => s.stem.category === "voice_clone" || s.stem.is_golden_clip,
  ),
);

const otherStems = computed(() =>
  extractedStems.value.filter(
    (s) => s.stem.category !== "voice_clone" && !s.stem.is_golden_clip,
  ),
);

// Guided top stepper state
type AudioExtractWizardStepId = "media" | "scene" | "visual" | "results";
const currentStep = ref<AudioExtractWizardStepId>("media");
const showVisualStep = computed(() =>
  Boolean(localIsVideo.value || probeResult.value?.has_video || activeFrameDataUrl.value),
);
const hasVisualTarget = computed(
  () =>
    selectedFaceIds.value.length > 0 ||
    canvasPoints.value.length > 0 ||
    Boolean(canvasBox.value) ||
    Boolean(sam3TextHint.value.trim()),
);
const currentSceneModeLabel = computed(() => {
  const found = SCENE_MODE_OPTIONS.find((m) => m.id === sceneMode.value);
  return found ? t(found.labelKey) : sceneMode.value;
});

const wizardSteps = computed<ColabOneWizardStepItem[]>(() => {
  const steps: ColabOneWizardStepItem[] = [
    {
      id: "media",
      title: t("audioExtract.stepMediaShort"),
      subtitle: mediaFilename.value || t("audioExtract.stepMediaPendingSub"),
      done: Boolean(mediaFilename.value || mediaInputId.value),
      busy: uploading.value,
    },
    {
      id: "scene",
      title: t("audioExtract.stepSceneShort"),
      subtitle: `${currentSceneModeLabel.value} · ${
        qualityTier.value === "ceiling_ensemble"
          ? t("audioExtract.tierCeilingShort")
          : t("audioExtract.tierStandardShort")
      }`,
      done: Boolean(sceneMode.value),
      busy: false,
    },
  ];
  if (showVisualStep.value) {
    steps.push({
      id: "visual",
      title: t("audioExtract.stepVisualShort"),
      subtitle: hasVisualTarget.value
        ? t("audioExtract.stepVisualReadySub")
        : t("audioExtract.stepVisualOptionalSub"),
      optional: true,
      optionalLabel: t("audioExtract.stepOptionalTag"),
      done: hasVisualTarget.value,
      busy: probing.value || sam3Previewing.value,
    });
  }
  steps.push({
    id: "results",
    title: t("audioExtract.stepResultsShort"),
    subtitle:
      extractedStems.value.length > 0
        ? t("audioExtract.stepResultsCountSub", {
            count: String(extractedStems.value.length),
          })
        : t("audioExtract.stepResultsPendingSub"),
    done: extractedStems.value.length > 0,
    busy: Boolean(props.running),
  });
  return steps;
});

const activeStepId = computed<AudioExtractWizardStepId>(() => {
  if (wizardSteps.value.some((s) => s.id === currentStep.value)) {
    return currentStep.value;
  }
  return "scene";
});
const activeStepIndex = computed(() => {
  const idx = wizardSteps.value.findIndex((s) => s.id === activeStepId.value);
  return idx >= 0 ? idx : 0;
});
const nextStepMeta = computed(
  () => wizardSteps.value[activeStepIndex.value + 1] || null,
);

function goToStep(stepId: string) {
  if (wizardSteps.value.some((s) => s.id === stepId)) {
    currentStep.value = stepId as AudioExtractWizardStepId;
  }
}

function goPrevStep() {
  if (activeStepIndex.value > 0) {
    goToStep(wizardSteps.value[activeStepIndex.value - 1].id);
  }
}

function goNextStep() {
  if (activeStepIndex.value < wizardSteps.value.length - 1) {
    goToStep(wizardSteps.value[activeStepIndex.value + 1].id);
  }
}

const seenStemOutputIds = new Set<string>(
  extractedStems.value.map((s) => s.output.id),
);

watch(
  () => extractedStems.value.map((s) => s.output.id),
  (nextIds) => {
    let hasNewStem = false;
    for (const id of nextIds) {
      if (!seenStemOutputIds.has(id)) {
        hasNewStem = true;
        seenStemOutputIds.add(id);
      }
    }
    if (hasNewStem && nextIds.length > 0) {
      currentStep.value = "results";
    }
  },
);

watch(uploading, (val) => {
  emit("uploading-change", val);
});

watch(activeStepId, (step, prevStep) => {
  if (prevStep === "media" && step !== "media") {
    pauseLocalMedia();
  }
});

watch(visualTab, () => {
  syncVisualPromptField();
});

watch(sam3TextHint, () => {
  if (sam3HintDebounceTimer) clearTimeout(sam3HintDebounceTimer);
  sam3HintDebounceTimer = setTimeout(() => {
    sam3HintDebounceTimer = null;
    if (!disposed) {
      syncVisualPromptField();
    }
  }, 200);
});

watch(
  () => props.resetSeq,
  (nextSeq, prevSeq) => {
    if (nextSeq !== undefined && prevSeq !== undefined && nextSeq !== prevSeq) {
      reset();
    }
  },
);

async function refreshCapabilities() {
  try {
    capabilities.value = await colabOneAudioExtractCapabilities();
  } catch {
    // Non-fatal offline check
  }
}

async function loadAnimeCastCharacters() {
  if (props.canApplyAnimeCast === false) {
    animeCastList.value = [];
    return;
  }
  try {
    const res = await colabOneListAnimeCast();
    animeCastList.value = (Array.isArray(res) ? res : []).filter(
      (c: ColabOneAnimeCastRecord) => (c.category || "character") === "character",
    );
  } catch {
    animeCastList.value = [];
  }
}

onMounted(() => {
  void refreshCapabilities();
  void loadAnimeCastCharacters();
});

watch(
  () => props.gpuReady,
  () => {
    void refreshCapabilities();
  },
);

watch(
  () => props.runtimeId,
  (nextId, prevId) => {
    if (nextId !== prevId && prevId !== undefined) {
      mediaSelectionGen += 1;
      activeUploadPromise = null;
      activeUploadSig = "";
      uploading.value = false;
      uploadedSignature.value = "";
      if (mediaInputId.value) {
        emit("update-field", "pipeline.media_input_id", "");
      }
    }
  },
);

watch(
  [extractedStems, () => props.gpuReady],
  ([stems]) => {
    if (!props.loadOutputPreview || !stems.length) return;
    // Prefetch playable stream/blob URLs for the newest extraction batch (up to 12 stems)
    const latestTaskId = stems[0]?.output.task_id || "";
    const batch = latestTaskId
      ? stems.filter((s) => s.output.task_id === latestTaskId).slice(0, 12)
      : stems.slice(0, 8);
    for (const entry of batch) {
      if (!props.getOutputPreviewSrc(entry.output)) {
        void props.loadOutputPreview(entry.output);
      }
    }
  },
  { immediate: true },
);

function pauseLocalMedia() {
  try {
    videoElRef.value?.pause();
  } catch {
    // ignore
  }
  try {
    audioElRef.value?.pause();
  } catch {
    // ignore
  }
}

function onStudioMediaPlay(evt: Event) {
  const current = evt.target as HTMLMediaElement | null;
  const root = studioRootRef.value;
  if (!current || !root) return;
  const mediaEls = root.querySelectorAll<HTMLMediaElement>("audio, video");
  for (const el of mediaEls) {
    if (el !== current && !el.paused) {
      try {
        el.pause();
      } catch {
        // ignore
      }
    }
  }
}

function reset() {
  mediaSelectionGen += 1;
  activeUploadPromise = null;
  activeUploadSig = "";
  uploading.value = false;
  uploadProgress.value = 0;
  probing.value = false;
  sam3Previewing.value = false;
  pauseLocalMedia();
  if (localObjectUrl.value) {
    URL.revokeObjectURL(localObjectUrl.value);
    localObjectUrl.value = "";
  }
  localFile.value = null;
  localIsVideo.value = false;
  localDurationSec.value = 0;
  currentPlayTimeSec.value = 0;
  uploadedSignature.value = "";
  probeResult.value = null;
  selectedFaceIds.value = [];
  canvasPoints.value = [];
  canvasBox.value = null;
  boxDragStart.value = null;
  activeCanvasPointerId = null;
  sam3TextHint.value = "";
  sam3Preview.value = null;
  activeFrameDataUrl.value = "";
  activeFrameSec.value = 0;
  isMediaDragging.value = false;
  currentStep.value = "media";
}

onBeforeUnmount(() => {
  disposed = true;
  pauseLocalMedia();
  if (sam3HintDebounceTimer) {
    clearTimeout(sam3HintDebounceTimer);
    sam3HintDebounceTimer = null;
  }
  if (uploading.value) {
    emit("uploading-change", false);
  }
  if (localObjectUrl.value) {
    URL.revokeObjectURL(localObjectUrl.value);
  }
});

function currentFileSignature(): string {
  const f = localFile.value;
  if (!f) return "";
  return `${props.runtimeId || ""}:${f.name}:${f.size}:${f.lastModified}`;
}

function gatedModelPurpose(model: { id: string; purpose: string }): string {
  switch (model.id) {
    case "sam_audio_large":
      return t("audioExtract.gatedPurposeSamAudioLarge");
    case "sam_audio_large_tv":
      return t("audioExtract.gatedPurposeSamAudioLargeTv");
    case "sam3":
      return t("audioExtract.gatedPurposeSam3");
    case "pyannote_community_1":
      return t("audioExtract.gatedPurposePyannote");
    default:
      return model.purpose;
  }
}

function syncVisualPromptField() {
  if (visualTab.value === "face_cards" && selectedFaceIds.value.length > 0) {
    const faceMap = new Map(
      (probeResult.value?.faces || []).map((f) => [f.face_id, f]),
    );
    const faceBboxes: Array<[number, number, number, number]> = [];
    let repTime = activeFrameSec.value;
    for (const fid of selectedFaceIds.value) {
      const card = faceMap.get(fid);
      if (card?.bbox && card.bbox.length === 4) {
        faceBboxes.push(card.bbox);
        if (repTime <= 0 && card.representative_time_sec > 0) {
          repTime = card.representative_time_sec;
        }
      }
    }
    const serialized = serializeColabOneVisualPrompt({
      mode: "face_cards",
      frame_sec: repTime,
      points: [],
      box: null,
      face_track_ids: selectedFaceIds.value,
      face_bboxes: faceBboxes,
    });
    emit("update-field", "pipeline.visual_prompt_json", serialized);
  } else if (
    visualTab.value === "sam3_canvas" &&
    (canvasPoints.value.length > 0 || canvasBox.value || sam3TextHint.value.trim())
  ) {
    const serialized = serializeColabOneVisualPrompt({
      mode: "sam3_canvas",
      frame_sec: activeFrameSec.value,
      points: canvasPoints.value,
      box: canvasBox.value,
      text_hint: sam3TextHint.value.trim(),
      face_track_ids: [],
    });
    emit("update-field", "pipeline.visual_prompt_json", serialized);
  } else {
    emit("update-field", "pipeline.visual_prompt_json", "");
  }
}

function selectSceneMode(mode: string) {
  sceneMode.value = mode;
  if (mode === "music_mv" && extractionTargets.value === "dialogue_bgm_sfx") {
    extractionTargets.value = "instruments_6stem";
  } else if (mode === "universal_prompt") {
    extractionTargets.value =
      localIsVideo.value && (canvasPoints.value.length > 0 || canvasBox.value)
        ? "visual_sam3_audio"
        : "text_prompt_sound";
  }
}

function onChooseFileClick() {
  fileInputRef.value?.click();
}

const ALLOWED_AUDIO_EXTRACT_MEDIA_EXT_RE =
  /\.(mp4|mov|mkv|webm|m4v|wav|flac|mp3|ogg|m4a)$/i;

async function handleSelectedFile(file: File) {
  if (file.size <= 0) {
    emit("notify", t("audioLib.uploadReadFailed"), "warning");
    return;
  }
  const isAllowedMedia =
    ALLOWED_AUDIO_EXTRACT_MEDIA_EXT_RE.test(file.name) ||
    file.type.startsWith("video/") ||
    file.type.startsWith("audio/");
  if (!isAllowedMedia) {
    emit("notify", t("audioExtract.dropMediaHint"), "warning");
    return;
  }
  if (file.size > 512 * 1024 * 1024) {
    emit("notify", t("audioExtract.fileTooLarge"), "warning");
    return;
  }
  mediaSelectionGen += 1;
  activeUploadPromise = null;
  activeUploadSig = "";
  uploading.value = false;
  uploadProgress.value = 0;
  probing.value = false;
  sam3Previewing.value = false;
  pauseLocalMedia();
  if (localObjectUrl.value) {
    URL.revokeObjectURL(localObjectUrl.value);
  }
  localFile.value = file;
  localObjectUrl.value = URL.createObjectURL(file);
  const ext = file.name.split(".").pop()?.toLowerCase() || "";
  localIsVideo.value = ["mp4", "mov", "mkv", "webm", "m4v"].includes(ext) || file.type.startsWith("video/");
  localDurationSec.value = 0;
  currentPlayTimeSec.value = 0;
  probeResult.value = null;
  selectedFaceIds.value = [];
  canvasPoints.value = [];
  canvasBox.value = null;
  boxDragStart.value = null;
  activeCanvasPointerId = null;
  sam3Preview.value = null;
  activeFrameDataUrl.value = "";
  startSec.value = 0;
  endSec.value = 0;
  emit("update-field", "pipeline.media_filename", file.name);
  emit("update-field", "pipeline.media_input_id", "");
  uploadedSignature.value = "";
  if (props.gpuReady) {
    await ensureUploadedToRemote();
  }
}

function onFileInputChange(evt: Event) {
  const inp = evt.target as HTMLInputElement;
  const f = inp.files?.[0];
  inp.value = "";
  if (f) void handleSelectedFile(f);
}

function onDropzoneDragLeave(evt: DragEvent) {
  const current = evt.currentTarget as HTMLElement | null;
  const related = evt.relatedTarget as Node | null;
  if (current && related && current.contains(related)) return;
  isMediaDragging.value = false;
}

function onDropMedia(evt: DragEvent) {
  isMediaDragging.value = false;
  const f = evt.dataTransfer?.files?.[0];
  if (f) void handleSelectedFile(f);
}

function onLocalMediaMetadata(evt: Event) {
  const el = evt.target as HTMLMediaElement;
  if (el && Number.isFinite(el.duration) && el.duration > 0) {
    localDurationSec.value = Math.round(el.duration * 100) / 100;
  }
}

function onLocalMediaTimeUpdate(evt: Event) {
  const el = evt.target as HTMLMediaElement;
  if (el && Number.isFinite(el.currentTime)) {
    currentPlayTimeSec.value = Math.round(el.currentTime * 100) / 100;
  }
}

function captureCurrentVideoFrame() {
  const vid = videoElRef.value;
  if (!vid || vid.videoWidth <= 0 || vid.videoHeight <= 0) return;
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 960 / vid.videoWidth);
  canvas.width = Math.round(vid.videoWidth * scale);
  canvas.height = Math.round(vid.videoHeight * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
  activeFrameDataUrl.value = canvas.toDataURL("image/jpeg", 0.9);
  activeFrameSec.value = Math.round((vid.currentTime || 0) * 100) / 100;
  canvasPoints.value = [];
  canvasBox.value = null;
  sam3Preview.value = null;
  visualTab.value = "sam3_canvas";
  currentStep.value = "visual";
  syncVisualPromptField();
}

async function ensureUploadedToRemote(): Promise<string> {
  if (!props.gpuReady) {
    emit("notify", t("audioExtract.needGpuReady"), "warning");
    return "";
  }
  const f = localFile.value;
  if (!f) {
    return mediaInputId.value;
  }
  const sig = currentFileSignature();
  if (mediaInputId.value && uploadedSignature.value === sig) {
    return mediaInputId.value;
  }
  if (activeUploadPromise && activeUploadSig === sig) {
    return activeUploadPromise;
  }
  const gen = mediaSelectionGen;
  uploading.value = true;
  uploadProgress.value = 1;
  activeUploadSig = sig;
  let runPromise!: Promise<string>;
  runPromise = (async () => {
    try {
      const res = await colabOneUploadAudioExtractMedia(f, (pct) => {
        if (!disposed && gen === mediaSelectionGen) {
          uploadProgress.value = pct;
        }
      });
      if (disposed || gen !== mediaSelectionGen) {
        return "";
      }
      uploadedSignature.value = sig;
      emit("update-field", "pipeline.media_input_id", res.media_input_id);
      emit("update-field", "pipeline.media_filename", res.filename || f.name);
      emit("notify", t("audioExtract.uploadDoneToast", { name: f.name }), "success");
      return res.media_input_id;
    } catch (err) {
      if (disposed || gen !== mediaSelectionGen) {
        return "";
      }
      emit(
        "notify",
        err instanceof Error ? err.message : t("audioExtract.uploadFailed"),
        "error",
      );
      return "";
    } finally {
      if (activeUploadPromise === runPromise) {
        activeUploadPromise = null;
        activeUploadSig = "";
      }
      if (gen === mediaSelectionGen) {
        uploading.value = false;
      }
    }
  })();
  activeUploadPromise = runPromise;
  return runPromise;
}

async function runProbeVideo() {
  if (probing.value) return;
  const gen = mediaSelectionGen;
  const mid = await ensureUploadedToRemote();
  if (!mid || disposed || gen !== mediaSelectionGen) return;
  probing.value = true;
  try {
    const res = await colabOneAudioExtractProbe({
      media_input_id: mid,
      start_sec: startSec.value,
      end_sec: endSec.value,
      detect_faces: true,
      max_keyframes: 8,
    });
    if (disposed || gen !== mediaSelectionGen) return;
    probeResult.value = res;
    if (res.duration_sec > 0 && localDurationSec.value <= 0) {
      localDurationSec.value = res.duration_sec;
    }
    if (res.keyframes?.length && !activeFrameDataUrl.value) {
      activeFrameDataUrl.value = res.keyframes[0].data_url;
      activeFrameSec.value = res.keyframes[0].time_sec;
    }
    if (res.faces?.length) {
      visualTab.value = "face_cards";
      emit(
        "notify",
        t("audioExtract.probeFacesDone", { count: res.faces.length }),
        "success",
      );
    } else {
      visualTab.value = "sam3_canvas";
      emit("notify", t("audioExtract.probeNoFaces"), "info");
    }
    if (res.has_video || res.faces?.length || res.keyframes?.length) {
      currentStep.value = "visual";
    }
  } catch (err) {
    if (disposed || gen !== mediaSelectionGen) return;
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioExtract.probeFailed"),
      "error",
    );
  } finally {
    if (gen === mediaSelectionGen) {
      probing.value = false;
    }
  }
}

function toggleFaceCard(face: ColabOneAudioExtractFaceCard) {
  const cur = new Set(selectedFaceIds.value);
  if (cur.has(face.face_id)) {
    cur.delete(face.face_id);
  } else {
    cur.add(face.face_id);
  }
  selectedFaceIds.value = Array.from(cur);
  if (selectedFaceIds.value.length > 0) {
    visualTab.value = "face_cards";
    extractionTargets.value = "visual_face_av_tse";
  }
  syncVisualPromptField();
}

function selectKeyframe(kf: { time_sec: number; data_url: string }) {
  activeFrameSec.value = kf.time_sec;
  activeFrameDataUrl.value = kf.data_url;
  canvasPoints.value = [];
  canvasBox.value = null;
  sam3Preview.value = null;
  visualTab.value = "sam3_canvas";
  currentStep.value = "visual";
  syncVisualPromptField();
}

function onCanvasPointerDown(evt: PointerEvent) {
  const el = canvasWrapRef.value;
  if (!el) return;
  if (evt.button !== 0 && evt.button !== 2) return;
  const rect = el.getBoundingClientRect();
  if (canvasTool.value === "box") {
    if (evt.button !== 0) return;
    const pt = normalizeColabOneCanvasPoint(evt.clientX, evt.clientY, rect, 1);
    boxDragStart.value = { x: pt.x, y: pt.y };
    canvasBox.value = null;
    activeCanvasPointerId = evt.pointerId;
    try {
      el.setPointerCapture(evt.pointerId);
    } catch {
      // Ignore if pointer capture is unsupported in synthetic environments.
    }
    return;
  }
  const label: 0 | 1 = evt.button === 2 || canvasTool.value === "neg" ? 0 : 1;
  const pt = normalizeColabOneCanvasPoint(evt.clientX, evt.clientY, rect, label);
  canvasPoints.value = [...canvasPoints.value, pt].slice(-24);
  extractionTargets.value = "visual_sam3_audio";
  sceneMode.value = "universal_prompt";
  syncVisualPromptField();
}

function onCanvasPointerMove(evt: PointerEvent) {
  if (!boxDragStart.value || !canvasWrapRef.value) return;
  if (activeCanvasPointerId !== null && evt.pointerId !== activeCanvasPointerId) return;
  const rect = canvasWrapRef.value.getBoundingClientRect();
  const pt = normalizeColabOneCanvasPoint(evt.clientX, evt.clientY, rect, 1);
  canvasBox.value = normalizeColabOneCanvasBox(boxDragStart.value, pt);
}

function finishCanvasBoxDrag(evt: PointerEvent, commitPoint: boolean) {
  if (!boxDragStart.value || !canvasWrapRef.value) return;
  if (activeCanvasPointerId !== null && evt.pointerId !== activeCanvasPointerId) return;
  const el = canvasWrapRef.value;
  if (commitPoint) {
    const rect = el.getBoundingClientRect();
    const pt = normalizeColabOneCanvasPoint(evt.clientX, evt.clientY, rect, 1);
    canvasBox.value = normalizeColabOneCanvasBox(boxDragStart.value, pt);
  }
  try {
    if (el.hasPointerCapture?.(evt.pointerId)) {
      el.releasePointerCapture(evt.pointerId);
    }
  } catch {
    // ignore
  }
  activeCanvasPointerId = null;
  boxDragStart.value = null;
  if (canvasBox.value) {
    extractionTargets.value = "visual_sam3_audio";
    sceneMode.value = "universal_prompt";
    syncVisualPromptField();
  }
}

function onCanvasPointerUp(evt: PointerEvent) {
  finishCanvasBoxDrag(evt, true);
}

function onCanvasPointerCancel(evt: PointerEvent) {
  finishCanvasBoxDrag(evt, false);
}

function clearCanvasSelection() {
  canvasPoints.value = [];
  canvasBox.value = null;
  sam3Preview.value = null;
  syncVisualPromptField();
}

async function runSam3Preview() {
  if (sam3Previewing.value) return;
  const gen = mediaSelectionGen;
  const mid = await ensureUploadedToRemote();
  if (!mid || disposed || gen !== mediaSelectionGen) return;
  if (!canvasPoints.value.length && !canvasBox.value && !sam3TextHint.value.trim()) {
    emit("notify", t("audioExtract.sam3NeedPrompt"), "warning");
    return;
  }
  sam3Previewing.value = true;
  try {
    const res = await colabOneAudioExtractSam3Preview({
      media_input_id: mid,
      frame_sec: activeFrameSec.value,
      points: canvasPoints.value,
      box: canvasBox.value,
      text_hint: sam3TextHint.value.trim(),
    });
    if (disposed || gen !== mediaSelectionGen) return;
    sam3Preview.value = res;
    if (!res.ok) {
      emit("notify", res.error || t("audioExtract.sam3Failed"), "warning");
      return;
    }
    if (res.frame_data_url) {
      activeFrameDataUrl.value = res.frame_data_url;
    }
    extractionTargets.value = "visual_sam3_audio";
    sceneMode.value = "universal_prompt";
    syncVisualPromptField();
    emit("notify", t("audioExtract.sam3PreviewReady"), "success");
  } catch (err) {
    if (disposed || gen !== mediaSelectionGen) return;
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioExtract.sam3Failed"),
      "error",
    );
  } finally {
    if (gen === mediaSelectionGen) {
      sam3Previewing.value = false;
    }
  }
}

async function saveStemToAudioLibrary(
  output: WorkflowOutput,
  stem: ColabOneAudioExtractStemMeta,
) {
  if (savingStemId.value) return;
  savingStemId.value = output.id;
  try {
    const refText =
      editedRefTexts.value[output.id] !== undefined
        ? editedRefTexts.value[output.id]
        : stem.ref_text || "";
    const existingAssetId = savedStemIds.value[output.id];
    if (existingAssetId) {
      const updated = await colabOneUpdateAudioLibrary({
        id: existingAssetId,
        ref_text: refText,
      });
      emit(
        "notify",
        t("audioExtract.savedToLibraryToast", {
          name: updated.item?.name || stem.label || output.filename,
        }),
        "success",
      );
      return;
    }
    const res = await colabOneImportOutputToAudioLibrary({
      output_id: output.id,
      filename: output.filename,
      mime: output.mime,
      name: stem.label || output.filename,
      category: stem.category || "dialogue",
      language: stem.language || "zh",
      gender: stem.gender || "unknown",
      emotion: stem.emotion || "",
      ref_text: refText,
      duration_sec: stem.duration_sec || 0,
      sample_rate: stem.sample_rate || 48000,
      channels: stem.channels || 1,
      snr_db: stem.snr_db || 0,
      f0_median_hz: stem.f0_median_hz || 0,
      is_golden_clip: Boolean(stem.is_golden_clip),
      source_workflow_id: output.workflow_id || "audio-extract-studio",
      source_task_id: output.task_id || "",
      source_label: stem.label,
    });
    savedStemIds.value = {
      ...savedStemIds.value,
      [output.id]: res.item.id,
    };
    emit(
      "notify",
      t("audioExtract.savedToLibraryToast", { name: res.item.name }),
      "success",
    );
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioLib.saveFailed"),
      "error",
    );
  } finally {
    savingStemId.value = "";
  }
}

async function applyStemToAnimeCast(
  output: WorkflowOutput,
  stem: ColabOneAudioExtractStemMeta,
  castId: string,
) {
  if (applyingCastStemId.value) return;
  applyingCastStemId.value = output.id;
  try {
    let assetId = savedStemIds.value[output.id];
    if (!assetId) {
      await saveStemToAudioLibrary(output, stem);
      assetId = savedStemIds.value[output.id];
    }
    if (!assetId) return;
    await colabOneApplyAudioToAnimeCast(assetId, castId);
    const castName =
      animeCastList.value.find((c) => c.id === castId)?.name || castId;
    emit(
      "notify",
      t("audioExtract.appliedToAnimeCastToast", { name: castName }),
      "success",
    );
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioExtract.applyCastFailed"),
      "error",
    );
  } finally {
    applyingCastStemId.value = "";
  }
}

async function loadCacheStatus() {
  if (props.shareMode || !props.gpuReady) return;
  cacheLoading.value = true;
  try {
    const res = await colabOneGetAudioExtractCacheStatus();
    cacheGroups.value = res.groups || [];
    cacheTotalMib.value = res.total_mib || 0;
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioExtract.cacheLoadFailed"),
      "error",
    );
  } finally {
    cacheLoading.value = false;
  }
}

async function clearCacheGroup(groupId: string) {
  if (props.shareMode || !props.gpuReady) return;
  cacheLoading.value = true;
  try {
    const res = await colabOneClearAudioExtractCache([groupId]);
    if (groupId === "all" || groupId === "audio_extract_uploads") {
      uploadedSignature.value = "";
      if (mediaInputId.value) {
        emit("update-field", "pipeline.media_input_id", "");
      }
    }
    emit(
      "notify",
      t("audioExtract.cacheClearedToast", { mib: res.freed_mib || 0 }),
      "success",
    );
    await loadCacheStatus();
  } catch (err) {
    emit(
      "notify",
      err instanceof Error ? err.message : t("audioExtract.cacheClearFailed"),
      "error",
    );
  } finally {
    cacheLoading.value = false;
  }
}

defineExpose({
  ensureUploadedToRemote,
  reset,
  getLocalFile: () => localFile.value,
  hasPendingLocalMedia: () =>
    Boolean(
      localFile.value &&
        (!mediaInputId.value || uploadedSignature.value !== currentFileSignature()),
    ),
  validateClipRange: () => clipValidation.value,
});
</script>

<template>
  <div ref="studioRootRef" class="co-audio-extract-studio">
    <!-- Top Capability & Audio Library Strip -->
    <div class="co-ae-banner">
      <div class="co-ae-banner-title">
        <PhWaveform :size="18" />
        <strong>{{ t("audioExtract.studioTitle") }}</strong>
        <ATag
          :color="qualityTier === 'ceiling_ensemble' ? 'purple' : 'blue'"
        >
          {{
            qualityTier === "ceiling_ensemble"
              ? t("audioExtract.tierCeilingShort")
              : t("audioExtract.tierStandardShort")
          }}
        </ATag>
        <ATag v-if="capabilities?.hf_token_ready" color="success">
          <PhShieldCheck :size="12" /> {{ t("audioExtract.hfReadyTag") }}
        </ATag>
        <APopover v-else trigger="click" placement="bottomLeft">
          <template #content>
            <div class="co-ae-gated-pop">
              <p>{{ t("audioExtract.hfGatedDesc") }}</p>
              <ul class="co-ae-gated-list">
                <li v-for="m in capabilities?.gated_models || []" :key="m.id">
                  <a :href="m.url" target="_blank" rel="noopener noreferrer">
                    {{ m.name }} ({{ m.repo }})
                  </a>
                  <span> · {{ gatedModelPurpose(m) }}</span>
                </li>
              </ul>
            </div>
          </template>
          <ATag color="warning" class="co-ae-clickable-tag">
            {{ t("audioExtract.hfOptionalTag") }}
          </ATag>
        </APopover>
      </div>

      <div class="co-ae-banner-actions">
        <AButton
          size="small"
          @click="emit('open-audio-library', { mode: 'manage' })"
        >
          <template #icon><PhMusicNotes :size="14" /></template>
          {{ t("audioLib.openBtn") }}
        </AButton>
        <AButton
          v-if="!shareMode && gpuReady"
          size="small"
          @click="
            cacheOpen = !cacheOpen;
            if (cacheOpen) loadCacheStatus();
          "
        >
          <template #icon><PhHardDrives :size="14" /></template>
          {{ t("audioExtract.cacheBtn") }}
        </AButton>
      </div>
    </div>

    <!-- Optional Remote Cache Drawer -->
    <div v-if="cacheOpen && !shareMode" class="co-ae-cache-box">
      <div class="co-ae-cache-head">
        <span>{{
          t("audioExtract.cacheSummary", { mib: cacheTotalMib.toFixed(1) })
        }}</span>
        <AButton
          size="small"
          danger
          :loading="cacheLoading"
          @click="clearCacheGroup('all')"
        >
          {{ t("audioExtract.cacheClearAll") }}
        </AButton>
      </div>
      <div class="co-ae-cache-list">
        <div v-for="g in cacheGroups" :key="g.id" class="co-ae-cache-row">
          <span>{{ g.label }}</span>
          <span class="co-ae-cache-size">{{ g.size_mib.toFixed(1) }} MiB</span>
          <AButton
            size="small"
            type="link"
            danger
            :disabled="!g.exists || cacheLoading"
            @click="clearCacheGroup(g.id)"
          >
            {{ t("common.clear") }}
          </AButton>
        </div>
      </div>
    </div>

    <!-- Top Compact Guided Wizard Stepper -->
    <ColabOneWizardStepper
      :steps="wizardSteps"
      :active-id="activeStepId"
      :aria-label="t('audioExtract.wizardAria')"
      test-id="audio-extract-stepper"
      step-test-id-prefix="audio-extract-step"
      compact
      @select="goToStep"
    />

    <input
      ref="fileInputRef"
      type="file"
      accept=".mp4,.mov,.mkv,.webm,.m4v,.wav,.flac,.mp3,.ogg,.m4a,video/*,audio/*"
      class="co-visually-hidden"
      @change="onFileInputChange"
    />

    <!-- Step 1: Media Import, Local Player & Clip Trim -->
    <div
      v-show="activeStepId === 'media'"
      class="co-ae-card"
      data-testid="audio-extract-panel-media"
    >
      <div class="co-ae-section-head">
        <span><PhFilmStrip :size="15" /> {{ t("audioExtract.stepMedia") }}</span>
        <div class="co-ae-section-ops">
          <AButton
            v-if="localFile && gpuReady"
            size="small"
            type="primary"
            ghost
            :loading="uploading"
            @click="ensureUploadedToRemote"
          >
            {{
              mediaInputId
                ? t("audioExtract.uploadedReadyBtn")
                : t("audioExtract.uploadNowBtn")
            }}
          </AButton>
          <AButton
            v-if="(localIsVideo || mediaInputId) && gpuReady"
            size="small"
            :loading="probing || uploading"
            @click="runProbeVideo"
          >
            <template #icon><PhUserCircle :size="14" /></template>
            {{ t("audioExtract.probeVideoBtn") }}
          </AButton>
        </div>
      </div>

      <div
        class="co-ae-dropzone"
        :class="{ 'is-dragging': isMediaDragging }"
        role="button"
        tabindex="0"
        :aria-label="mediaFilename || t('audioExtract.dropMediaTitle')"
        @click="onChooseFileClick"
        @keydown.enter.prevent="onChooseFileClick"
        @keydown.space.prevent="onChooseFileClick"
        @dragenter.prevent="isMediaDragging = true"
        @dragover.prevent="isMediaDragging = true"
        @dragleave.prevent="onDropzoneDragLeave"
        @drop.prevent="onDropMedia"
      >
        <PhUploadSimple :size="22" />
        <div class="co-ae-dropzone-text">
          <strong>{{
            mediaFilename || t("audioExtract.dropMediaTitle")
          }}</strong>
          <small>{{ t("audioExtract.dropMediaHint") }}</small>
        </div>
        <ATag v-if="mediaInputId" color="success">
          {{ t("audioExtract.remoteUploadedTag") }}
        </ATag>
      </div>

      <AProgress
        v-if="uploading"
        :percent="uploadProgress"
        size="small"
        status="active"
      />

      <!-- Local Preview Player + Trim Controls -->
      <div v-if="localObjectUrl" class="co-ae-player-wrap">
        <video
          v-if="localIsVideo"
          ref="videoElRef"
          :src="localObjectUrl"
          controls
          class="co-ae-video-player"
          @play="onStudioMediaPlay"
          @loadedmetadata="onLocalMediaMetadata"
          @timeupdate="onLocalMediaTimeUpdate"
        />
        <audio
          v-else
          ref="audioElRef"
          :src="localObjectUrl"
          controls
          class="co-ae-audio-player"
          @play="onStudioMediaPlay"
          @loadedmetadata="onLocalMediaMetadata"
          @timeupdate="onLocalMediaTimeUpdate"
        />

        <div class="co-ae-trim-bar">
          <span class="co-ae-trim-label">
            <PhScissors :size="14" /> {{ t("audioExtract.clipTrimLabel") }}
          </span>
          <AInputNumber
            v-model:value="startSec"
            :min="0"
            :max="localDurationSec || 86400"
            :step="0.5"
            size="small"
            :addon-before="t('audioExtract.trimStartAddon')"
          />
          <AInputNumber
            v-model:value="endSec"
            :min="0"
            :max="localDurationSec || 86400"
            :step="0.5"
            size="small"
            :addon-before="t('audioExtract.trimEndAddon')"
          />
          <AButton size="small" @click="startSec = currentPlayTimeSec">
            {{ t("audioExtract.setStartHere") }}
          </AButton>
          <AButton size="small" @click="endSec = currentPlayTimeSec">
            {{ t("audioExtract.setEndHere") }}
          </AButton>
          <AButton
            size="small"
            @click="
              startSec = 0;
              endSec = 0;
            "
          >
            {{ t("audioExtract.fullLengthBtn") }}
          </AButton>
          <AButton
            v-if="localIsVideo"
            size="small"
            type="primary"
            ghost
            @click="captureCurrentVideoFrame"
          >
            <template #icon><PhCrosshair :size="14" /></template>
            {{ t("audioExtract.captureFrameForSam3") }}
          </AButton>
        </div>
        <AAlert
          v-if="!clipValidation.valid"
          type="error"
          show-icon
          :message="clipValidation.error"
        />
      </div>
    </div>

    <!-- Step 2: Scene Mode & Quality Tier Selector -->
    <div
      v-if="activeStepId === 'scene'"
      class="co-ae-card"
      data-testid="audio-extract-panel-scene"
    >
      <div class="co-ae-section-head">
        <span><PhSparkle :size="15" /> {{ t("audioExtract.stepScene") }}</span>
        <div class="co-ae-tier-switch">
          <span>{{ t("audioExtract.tierStandardShort") }}</span>
          <ASwitch
            :checked="qualityTier === 'ceiling_ensemble'"
            @change="
              (checked) =>
                (qualityTier = Boolean(checked) ? 'ceiling_ensemble' : 'high_fidelity')
            "
          />
          <strong>{{ t("audioExtract.tierCeilingShort") }}</strong>
        </div>
      </div>

      <div class="co-ae-scene-grid">
        <button
          v-for="m in SCENE_MODE_OPTIONS"
          :key="m.id"
          type="button"
          class="co-ae-scene-btn"
          :class="{ 'is-active': sceneMode === m.id }"
          @click="selectSceneMode(m.id)"
        >
          <strong>{{ t(m.labelKey) }}</strong>
          <small>{{ t(m.descKey) }}</small>
        </button>
      </div>

      <!-- Quick Text Prompt Chips when Universal / Text mode -->
      <div
        v-if="
          sceneMode === 'universal_prompt' ||
          extractionTargets === 'text_prompt_sound'
        "
        class="co-ae-prompt-box"
      >
        <ATextarea
          v-model:value="textPrompt"
          :rows="2"
          :placeholder="t('audioExtract.textPromptPlaceholder')"
        />
        <div class="co-ae-preset-chips">
          <ATag
            v-for="p in COLABONE_AUDIO_EXTRACT_PROMPT_PRESETS"
            :key="p.prompt"
            class="co-ae-clickable-tag"
            @click="
              textPrompt = p.prompt;
              extractionTargets = 'text_prompt_sound';
            "
          >
            {{ t(p.labelKey) }}
          </ATag>
        </div>
      </div>
    </div>

    <!-- Step 3: Dual Visual Interactive Extraction (Face Cards + SAM 3 Canvas) -->
    <div
      v-else-if="activeStepId === 'visual' && showVisualStep"
      class="co-ae-card"
      data-testid="audio-extract-panel-visual"
    >
      <div class="co-ae-section-head">
        <span>
          <PhMagicWand :size="15" /> {{ t("audioExtract.stepVisual") }}
        </span>
        <div class="co-ae-visual-tabs">
          <AButton
            size="small"
            :type="visualTab === 'face_cards' ? 'primary' : 'default'"
            @click="visualTab = 'face_cards'"
          >
            {{ t("audioExtract.tabFaceCards") }}
            ({{ probeResult?.faces?.length || 0 }})
          </AButton>
          <AButton
            size="small"
            :type="visualTab === 'sam3_canvas' ? 'primary' : 'default'"
            @click="visualTab = 'sam3_canvas'"
          >
            {{ t("audioExtract.tabSam3Canvas") }}
          </AButton>
        </div>
      </div>

      <!-- Tab A: Auto-detected Face Portrait Cards (AV_MossFormer2_TSE_16K) -->
      <div v-if="visualTab === 'face_cards'" class="co-ae-faces-panel">
        <div v-if="probeResult?.faces?.length" class="co-ae-face-grid">
          <button
            v-for="face in probeResult.faces"
            :key="face.face_id"
            type="button"
            class="co-ae-face-card"
            :class="{ 'is-selected': selectedFaceIds.includes(face.face_id) }"
            @click="toggleFaceCard(face)"
          >
            <img
              :src="face.thumbnail_data_url"
              :alt="face.label"
              class="co-ae-face-img"
            />
            <strong>{{ face.label }}</strong>
            <small>
              {{ formatColabOneMediaTime(face.representative_time_sec) }} ·
              {{ face.count }}x
            </small>
            <ATag
              v-if="selectedFaceIds.includes(face.face_id)"
              color="success"
            >
              <PhCheck :size="11" /> {{ t("audioExtract.faceLockedTag") }}
            </ATag>
          </button>
        </div>
        <div v-else class="co-ae-empty-visual">
          <p>{{ t("audioExtract.faceCardsEmptyHint") }}</p>
          <AButton
            size="small"
            type="primary"
            ghost
            :loading="probing || uploading"
            :disabled="!gpuReady"
            @click="runProbeVideo"
          >
            {{ t("audioExtract.probeVideoBtn") }}
          </AButton>
        </div>
      </div>

      <!-- Tab B: Interactive Video Frame Canvas (SAM 3 + Meta SAM Audio Visual) -->
      <div v-else class="co-ae-sam3-panel">
        <div v-if="probeResult?.keyframes?.length" class="co-ae-kf-strip">
          <button
            v-for="kf in probeResult.keyframes"
            :key="kf.index"
            type="button"
            class="co-ae-kf-thumb"
            :class="{ 'is-active': activeFrameSec === kf.time_sec }"
            @click="selectKeyframe(kf)"
          >
            <img :src="kf.data_url" :alt="String(kf.time_sec)" />
            <span>{{ formatColabOneMediaTime(kf.time_sec) }}</span>
          </button>
        </div>

        <div class="co-ae-sam3-toolbar">
          <AButton
            size="small"
            :type="canvasTool === 'pos' ? 'primary' : 'default'"
            @click="canvasTool = 'pos'"
          >
            <template #icon><PhCrosshair :size="13" /></template>
            {{ t("audioExtract.toolPositivePoint") }}
          </AButton>
          <AButton
            size="small"
            :type="canvasTool === 'neg' ? 'primary' : 'default'"
            danger
            @click="canvasTool = 'neg'"
          >
            {{ t("audioExtract.toolNegativePoint") }}
          </AButton>
          <AButton
            size="small"
            :type="canvasTool === 'box' ? 'primary' : 'default'"
            @click="canvasTool = 'box'"
          >
            <template #icon><PhSquare :size="13" /></template>
            {{ t("audioExtract.toolDrawBox") }}
          </AButton>
          <AInput
            v-model:value="sam3TextHint"
            size="small"
            :placeholder="t('audioExtract.sam3HintPlaceholder')"
            class="co-ae-sam3-hint-input"
            @blur="syncVisualPromptField"
          />
          <AButton size="small" @click="clearCanvasSelection">
            <template #icon><PhTrash :size="13" /></template>
            {{ t("common.clear") }}
          </AButton>
          <AButton
            size="small"
            type="primary"
            :loading="sam3Previewing || uploading"
            :disabled="!gpuReady || !activeFrameDataUrl"
            @click="runSam3Preview"
          >
            {{ t("audioExtract.sam3PreviewBtn") }}
          </AButton>
        </div>

        <div
          v-if="activeFrameDataUrl"
          ref="canvasWrapRef"
          class="co-ae-canvas-stage"
          @pointerdown.prevent="onCanvasPointerDown"
          @pointermove="onCanvasPointerMove"
          @pointerup="onCanvasPointerUp"
          @pointercancel="onCanvasPointerCancel"
          @contextmenu.prevent
        >
          <img
            :src="activeFrameDataUrl"
            alt="SAM 3 Frame"
            class="co-ae-canvas-img"
            draggable="false"
          />
          <img
            v-if="sam3Preview?.ok && sam3Preview.mask_data_url"
            :src="sam3Preview.mask_data_url"
            alt="SAM 3 Mask Overlay"
            class="co-ae-canvas-mask"
            draggable="false"
          />
          <div
            v-if="canvasBox"
            class="co-ae-canvas-box"
            :style="{
              left: `${canvasBox[0] * 100}%`,
              top: `${canvasBox[1] * 100}%`,
              width: `${(canvasBox[2] - canvasBox[0]) * 100}%`,
              height: `${(canvasBox[3] - canvasBox[1]) * 100}%`,
            }"
          />
          <span
            v-for="(pt, idx) in canvasPoints"
            :key="idx"
            class="co-ae-canvas-dot"
            :class="pt.label === 1 ? 'is-pos' : 'is-neg'"
            :style="{ left: `${pt.x * 100}%`, top: `${pt.y * 100}%` }"
          />
        </div>
        <div v-else class="co-ae-empty-visual">
          <p>{{ t("audioExtract.sam3FrameEmptyHint") }}</p>
          <div class="co-ae-section-ops">
            <AButton
              size="small"
              type="primary"
              ghost
              :loading="probing || uploading"
              :disabled="!gpuReady"
              @click="runProbeVideo"
            >
              {{ t("audioExtract.probeVideoBtn") }}
            </AButton>
            <AButton size="small" @click="goToStep('media')">
              {{ t("audioExtract.stepMediaShort") }}
            </AButton>
          </div>
        </div>
        <div v-if="sam3Preview?.ok" class="co-ae-sam3-stats">
          <ATag color="cyan">
            SAM 3 {{ t("audioExtract.sam3Confidence") }}:
            {{ ((sam3Preview.score || 0) * 100).toFixed(1) }}%
          </ATag>
          <ATag color="blue">
            {{ t("audioExtract.sam3Coverage") }}:
            {{ ((sam3Preview.coverage || 0) * 100).toFixed(1) }}%
          </ATag>
        </div>
      </div>
    </div>

    <!-- Step 4: Extracted Multi-Stem Result Board with 1-Click Archive to Audio Library -->
    <div
      v-else-if="activeStepId === 'results'"
      class="co-ae-card"
      data-testid="audio-extract-panel-results"
    >
      <div class="co-ae-section-head">
        <span>
          <PhPlay :size="15" />
          {{
            t("audioExtract.resultsTitle", { count: extractedStems.length })
          }}
        </span>
        <AButton
          size="small"
          type="link"
          @click="emit('open-audio-library', { mode: 'manage' })"
        >
          {{ t("audioLib.openBtn") }}
        </AButton>
      </div>

      <div v-if="extractedStems.length === 0" class="co-ae-empty-visual">
        <p>{{ t("audioExtract.stepResultsEmptyHint") }}</p>
      </div>

      <div
        v-for="group in [
          { title: t('audioExtract.groupSpeakers'), list: speakerStems },
          { title: t('audioExtract.groupOtherStems'), list: otherStems },
        ].filter((g) => g.list.length > 0)"
        :key="group.title"
        class="co-ae-stem-group"
      >
        <div class="co-ae-stem-group-title">{{ group.title }}</div>
        <div class="co-ae-stem-list">
          <div
            v-for="{ output, stem } in group.list"
            :key="output.id"
            class="co-ae-stem-card"
          >
            <div class="co-ae-stem-head">
              <div class="co-ae-stem-meta">
                <strong>{{ stem.label }}</strong>
                <div class="co-ae-stem-tags">
                  <ATag v-if="stem.is_golden_clip" color="magenta">
                    <PhSparkle :size="11" /> {{ t("audioLib.goldenTag") }}
                  </ATag>
                  <ATag v-if="stem.gender && stem.gender !== 'unknown'">
                    {{
                      stem.gender === "male"
                        ? t("audioLib.genderMale")
                        : t("audioLib.genderFemale")
                    }}
                  </ATag>
                  <ATag v-if="stem.language">{{
                    stem.language.toUpperCase()
                  }}</ATag>
                  <ATag v-if="stem.emotion && stem.emotion !== 'neutral'">
                    {{ stem.emotion }}
                  </ATag>
                  <ATag v-if="stem.snr_db">
                    SNR {{ stem.snr_db.toFixed(1) }} dB
                  </ATag>
                  <ATag v-if="stem.similarity !== undefined" color="green">
                    {{ t("audioExtract.voiceprintMatch") }}
                    {{ (stem.similarity * 100).toFixed(0) }}%
                  </ATag>
                </div>
              </div>

              <div class="co-ae-stem-actions">
                <AButton
                  size="small"
                  :type="savedStemIds[output.id] ? 'default' : 'primary'"
                  :loading="savingStemId === output.id"
                  @click="saveStemToAudioLibrary(output, stem)"
                >
                  <template #icon>
                    <PhCheck v-if="savedStemIds[output.id]" :size="14" />
                    <PhFolderSimplePlus v-else :size="14" />
                  </template>
                  {{
                    savedStemIds[output.id]
                      ? t("audioExtract.savedToLibraryBtn")
                      : t("audioExtract.saveToLibraryBtn")
                  }}
                </AButton>

                <APopover
                  v-if="
                    stem.category === 'voice_clone' && animeCastList.length > 0
                  "
                  trigger="click"
                  placement="bottomRight"
                >
                  <template #content>
                    <div class="co-ae-cast-picker">
                      <p>{{ t("audioExtract.pickAnimeCastHint") }}</p>
                      <AButton
                        v-for="cast in animeCastList"
                        :key="cast.id"
                        size="small"
                        block
                        :loading="applyingCastStemId === output.id"
                        @click="applyStemToAnimeCast(output, stem, cast.id)"
                      >
                        {{ cast.name }}
                      </AButton>
                    </div>
                  </template>
                  <AButton size="small">
                    {{ t("audioExtract.applyAnimeCastBtn") }}
                  </AButton>
                </APopover>
              </div>
            </div>

            <audio
              v-if="getOutputPreviewSrc(output)"
              :src="getOutputPreviewSrc(output)"
              controls
              class="co-ae-stem-player"
              @play="onStudioMediaPlay"
            />
            <div v-else-if="loadOutputPreview" class="co-ae-stem-preview-load">
              <AButton
                size="small"
                :loading="Boolean(isOutputPreviewLoading?.(output.id))"
                @click="loadOutputPreview(output)"
              >
                <template #icon><PhPlay :size="13" /></template>
                {{ t("audioExtract.loadPreviewBtn") }}
              </AButton>
            </div>

            <div
              v-if="stem.ref_text || stem.is_golden_clip || stem.category === 'voice_clone'"
              class="co-ae-stem-reftext"
            >
              <AInput
                :value="
                  editedRefTexts[output.id] !== undefined
                    ? editedRefTexts[output.id]
                    : stem.ref_text || ''
                "
                size="small"
                :placeholder="t('audioLib.refTextPlaceholder')"
                @update:value="
                  (v: string) => {
                    editedRefTexts = { ...editedRefTexts, [output.id]: v };
                  }
                "
              />
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Compact Step Navigation Footer -->
    <div class="co-ae-step-nav">
      <AButton
        v-if="activeStepIndex > 0"
        size="small"
        data-testid="audio-extract-prev-step-btn"
        @click="goPrevStep"
      >
        <template #icon><PhCaretLeft :size="13" /></template>
        {{ t("audioExtract.stepPrevBtn") }}
      </AButton>
      <span v-else />
      <AButton
        v-if="nextStepMeta"
        size="small"
        type="primary"
        ghost
        data-testid="audio-extract-next-step-btn"
        @click="goNextStep"
      >
        {{
          t("audioExtract.stepNextBtn", { step: nextStepMeta.title })
        }}
        <PhCaretRight :size="13" style="margin-left: 3px" />
      </AButton>
    </div>
  </div>
</template>

<style scoped>
.co-audio-extract-studio {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 14px;
}

.co-ae-step-nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-ae-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
}

.co-ae-banner-title,
.co-ae-banner-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.co-ae-clickable-tag {
  cursor: pointer;
}

.co-ae-gated-pop {
  max-width: 360px;
  font-size: 12px;
}

.co-ae-gated-list {
  padding-left: 16px;
  margin: 6px 0 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-ae-cache-box,
.co-ae-card {
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--co-border);
  background: var(--co-subtle);
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-ae-cache-head,
.co-ae-section-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
}

.co-ae-section-head > span,
.co-ae-section-ops,
.co-ae-tier-switch,
.co-ae-visual-tabs {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.co-ae-cache-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
}

.co-ae-cache-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.co-ae-cache-size {
  margin-left: auto;
  opacity: 0.75;
}

.co-ae-dropzone {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 10px;
  border: 1.5px dashed var(--co-input-border);
  background: var(--co-surface);
  cursor: pointer;
  transition: border-color 0.16s ease;
}

.co-ae-dropzone:hover,
.co-ae-dropzone:focus-visible,
.co-ae-dropzone.is-dragging {
  border-color: var(--co-accent, #0ea5e9);
  background: var(--co-selected);
  outline: none;
}

.co-ae-dropzone-text {
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  min-width: 0;
}

.co-ae-dropzone-text strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.co-ae-dropzone-text small {
  opacity: 0.72;
  font-size: 12px;
}

.co-ae-player-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.co-ae-video-player {
  width: 100%;
  max-height: 280px;
  border-radius: 10px;
  background: #000;
}

.co-ae-audio-player,
.co-ae-stem-player {
  width: 100%;
  height: 36px;
}

.co-ae-trim-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.co-ae-trim-label {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  font-weight: 600;
}

.co-ae-scene-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 8px;
}

.co-ae-scene-btn {
  display: flex;
  flex-direction: column;
  gap: 4px;
  text-align: left;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  color: inherit;
  cursor: pointer;
  transition: all 0.16s ease;
}

.co-ae-scene-btn.is-active {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-ae-scene-btn small {
  font-size: 11px;
  opacity: 0.76;
  line-height: 1.4;
}

.co-ae-prompt-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ae-preset-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.co-ae-face-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(112px, 1fr));
  gap: 10px;
}

.co-ae-face-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 8px;
  border-radius: 10px;
  border: 1.5px solid var(--co-border);
  background: var(--co-surface);
  color: inherit;
  cursor: pointer;
}

.co-ae-face-card.is-selected {
  border-color: var(--co-accent);
  background: var(--co-selected);
}

.co-ae-face-img {
  width: 72px;
  height: 72px;
  border-radius: 50%;
  object-fit: cover;
}

.co-ae-kf-strip {
  display: flex;
  gap: 8px;
  overflow-x: auto;
  padding-bottom: 4px;
}

.co-ae-kf-thumb {
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: 8px;
  border: 1.5px solid transparent;
  background: var(--co-track);
  color: inherit;
  cursor: pointer;
  font-size: 11px;
}

.co-ae-kf-thumb.is-active {
  border-color: var(--co-accent);
}

.co-ae-kf-thumb img {
  width: 92px;
  height: 54px;
  object-fit: cover;
  border-radius: 6px;
}

.co-ae-sam3-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.co-ae-sam3-hint-input {
  flex: 1 1 160px;
  min-width: 130px;
}

.co-ae-canvas-stage {
  position: relative;
  width: 100%;
  max-width: 720px;
  margin: 0 auto;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--co-border);
  cursor: crosshair;
  user-select: none;
  touch-action: none;
}

.co-ae-canvas-img {
  display: block;
  width: 100%;
  height: auto;
}

.co-ae-canvas-mask {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.co-ae-canvas-box {
  position: absolute;
  border: 2px solid #0ea5e9;
  background: rgba(14, 165, 233, 0.14);
  pointer-events: none;
}

.co-ae-canvas-dot {
  position: absolute;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 2px solid #fff;
  transform: translate(-50%, -50%);
  pointer-events: none;
}

.co-ae-canvas-dot.is-pos {
  background: #22c55e;
}

.co-ae-canvas-dot.is-neg {
  background: #ef4444;
}

.co-ae-sam3-stats {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.co-ae-empty-visual {
  padding: 16px;
  text-align: center;
  font-size: 12px;
  opacity: 0.78;
}

.co-ae-stem-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ae-stem-group-title {
  font-size: 12px;
  font-weight: 600;
  opacity: 0.82;
}

.co-ae-stem-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ae-stem-card {
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--co-border);
  background: var(--co-surface);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.co-ae-stem-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 8px;
}

.co-ae-stem-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.co-ae-stem-tags,
.co-ae-stem-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.co-ae-cast-picker {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 180px;
  font-size: 12px;
}
</style>
