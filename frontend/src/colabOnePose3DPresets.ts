import type { ColabOneMessageKey } from "./i18n/locales/zh-CN";
import {
  applyColabOneHandGestureJoints,
  buildColabOneHandRelaxedJoints,
  COLABONE_POSE_3D_BODY_PROPORTIONS,
  defaultColabOnePose3DCamera,
  mirrorColabOnePose3DState,
  roundRad,
  type ColabOnePose3DBodyType,
  type ColabOnePose3DCameraState,
  type ColabOnePose3DJointId,
  type ColabOnePose3DState,
  type ColabOnePose3DVec3,
} from "./colabOnePose3DTypes";

export interface ColabOnePose3DHandPreset {
  id: string;
  labelKey: ColabOneMessageKey;
  fallbackLabel: string;
  /** Authored for Left Hand; auto-mirrored when applied to Right Hand. */
  leftJoints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>>;
}

export interface ColabOnePose3DBodyPreset {
  id: string;
  labelKey: ColabOneMessageKey;
  fallbackLabel: string;
  recommendedBodyType?: ColabOnePose3DBodyType;
  build: (bodyType: ColabOnePose3DBodyType) => ColabOnePose3DState;
}

export interface ColabOnePose3DCameraPreset {
  id: string;
  labelKey: ColabOneMessageKey;
  fallbackLabel: string;
  kind: "angle" | "framing";
  apply: (
    current: ColabOnePose3DCameraState,
    bodyType: ColabOnePose3DBodyType,
  ) => ColabOnePose3DCameraState;
}

const DEG = Math.PI / 180;
const d = (x: number, y: number, z: number): ColabOnePose3DVec3 => [
  roundRad(x * DEG),
  roundRad(y * DEG),
  roundRad(z * DEG),
];

function rotXYZ(v: ColabOnePose3DVec3, e?: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  if (!e) return [v[0], v[1], v[2]];
  let [x, y, z] = v;
  const cz = Math.cos(e[2]);
  const sz = Math.sin(e[2]);
  const x1 = x * cz - y * sz;
  const y1 = x * sz + y * cz;
  x = x1;
  y = y1;
  const cy = Math.cos(e[1]);
  const sy = Math.sin(e[1]);
  const x2 = x * cy + z * sy;
  const z2 = -x * sy + z * cy;
  x = x2;
  z = z2;
  const cx = Math.cos(e[0]);
  const sx = Math.sin(e[0]);
  const y3 = y * cx - z * sx;
  const z3 = y * sx + z * cx;
  return [x, y3, z3];
}

function add3(a: ColabOnePose3DVec3, b: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

/**
 * Compute exact rootPosition.y so the lowest foot sole/toe rests flush on y = 0.
 */
function computeGroundedRootY(
  bodyType: ColabOnePose3DBodyType,
  joints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>>,
): number {
  const p = COLABONE_POSE_3D_BODY_PROPORTIONS[bodyType];
  let minY = Infinity;
  for (const side of ["left", "right"] as const) {
    const sx = side === "left" ? 1 : -1;
    const thId: ColabOnePose3DJointId = side === "left" ? "leftThigh" : "rightThigh";
    const shId: ColabOnePose3DJointId = side === "left" ? "leftShin" : "rightShin";
    const ftId: ColabOnePose3DJointId = side === "left" ? "leftFoot" : "rightFoot";
    const toId: ColabOnePose3DJointId = side === "left" ? "leftToe" : "rightToe";

    const rHips = joints.hips;
    const rThigh = joints[thId];
    const rShin = joints[shId];
    const rFoot = joints[ftId];
    const rToe = joints[toId];

    const hipAnchor: ColabOnePose3DVec3 = [0, p.hipHeight, 0];
    const thighBase = add3(hipAnchor, rotXYZ([sx * p.hipJointOffsetX, -p.pelvisHeight * 0.44, 0], rHips));
    const shinRel: ColabOnePose3DVec3 = rotXYZ(rotXYZ([0, -p.thighLength, 0], rThigh), rHips);
    const shinBase = add3(thighBase, shinRel);
    const footRel: ColabOnePose3DVec3 = rotXYZ(rotXYZ(rotXYZ([0, -p.shinLength, 0], rShin), rThigh), rHips);
    const footBase = add3(shinBase, footRel);

    const localFootSamples: ColabOnePose3DVec3[] = [
      [0, -p.footHeight * 0.9, -p.footLength * 0.16],
      [0, -p.footHeight * 0.9, p.footLength * 0.72],
    ];
    for (const sample of localFootSamples) {
      const worldPt = add3(
        footBase,
        rotXYZ(rotXYZ(rotXYZ(rotXYZ(sample, rFoot), rShin), rThigh), rHips),
      );
      if (worldPt[1] < minY) minY = worldPt[1];
    }

    const toeBaseLocal: ColabOnePose3DVec3 = [0, -p.footHeight * 0.66, p.footLength * 0.78];
    const toeTipInFoot = add3(
      toeBaseLocal,
      rotXYZ([0, -p.footHeight * 0.22, p.toeLength * 0.86], rToe),
    );
    const toeWorld = add3(
      footBase,
      rotXYZ(rotXYZ(rotXYZ(rotXYZ(toeTipInFoot, rFoot), rShin), rThigh), rHips),
    );
    if (toeWorld[1] < minY) minY = toeWorld[1];
  }
  return Number.isFinite(minY) ? roundRad(-minY) : 0;
}

// All hand presets are authored for Left Hand (palm faces -X, thumb on +Z).
// Curl toward palm = negative Z; thumb opposition across palm toward -Z = negative Y.
export const COLABONE_POSE_3D_HAND_PRESETS: readonly ColabOnePose3DHandPreset[] = [
  {
    id: "relaxed",
    labelKey: "comfy.pose3dHand_relaxed",
    fallbackLabel: "自然放松",
    leftJoints: buildColabOneHandRelaxedJoints("left"),
  },
  {
    id: "pinch_skirt",
    labelKey: "comfy.pose3dHand_pinch_skirt",
    fallbackLabel: "轻提裙摆捏姿",
    leftJoints: {
      leftThumb1: d(22, -6, -42),
      leftThumb2: d(0, 0, -28),
      leftThumb3: d(0, 0, -22),
      leftIndex1: d(-8, 0, -52),
      leftIndex2: d(0, 0, -58),
      leftIndex3: d(0, 0, -34),
      leftMiddle1: d(4, 0, -24),
      leftMiddle2: d(0, 0, -28),
      leftMiddle3: d(0, 0, -18),
      leftRing1: d(10, 0, -18),
      leftRing2: d(0, 0, -22),
      leftRing3: d(0, 0, -14),
      leftPinky1: d(18, 0, -12),
      leftPinky2: d(0, 0, -16),
      leftPinky3: d(0, 0, -12),
    },
  },
  {
    id: "open_palm",
    labelKey: "comfy.pose3dHand_open_palm",
    fallbackLabel: "五指舒展",
    leftJoints: {
      leftThumb1: d(-18, 12, 16),
      leftThumb2: d(0, 0, 4),
      leftThumb3: d(0, 0, 0),
      leftIndex1: d(-16, 0, 4),
      leftIndex2: d(0, 0, -4),
      leftIndex3: d(0, 0, -4),
      leftMiddle1: d(-3, 0, 2),
      leftMiddle2: d(0, 0, -4),
      leftMiddle3: d(0, 0, -4),
      leftRing1: d(9, 0, 0),
      leftRing2: d(0, 0, -5),
      leftRing3: d(0, 0, -4),
      leftPinky1: d(20, 0, -2),
      leftPinky2: d(0, 0, -6),
      leftPinky3: d(0, 0, -4),
    },
  },
  {
    id: "fist",
    labelKey: "comfy.pose3dHand_fist",
    fallbackLabel: "轻握拳",
    leftJoints: {
      leftThumb1: d(22, -22, -48),
      leftThumb2: d(0, 0, -42),
      leftThumb3: d(0, 0, -38),
      leftIndex1: d(0, 0, -82),
      leftIndex2: d(0, 0, -96),
      leftIndex3: d(0, 0, -68),
      leftMiddle1: d(0, 0, -86),
      leftMiddle2: d(0, 0, -100),
      leftMiddle3: d(0, 0, -70),
      leftRing1: d(0, 0, -88),
      leftRing2: d(0, 0, -102),
      leftRing3: d(0, 0, -72),
      leftPinky1: d(0, 0, -88),
      leftPinky2: d(0, 0, -100),
      leftPinky3: d(0, 0, -70),
    },
  },
  {
    id: "peace",
    labelKey: "comfy.pose3dHand_peace",
    fallbackLabel: "比耶 V 字",
    leftJoints: {
      leftThumb1: d(24, -56, -34),
      leftThumb2: d(0, 0, -38),
      leftThumb3: d(0, 0, -36),
      leftIndex1: d(-18, 0, 4),
      leftIndex2: d(0, 0, -4),
      leftIndex3: d(0, 0, -4),
      leftMiddle1: d(12, 0, 2),
      leftMiddle2: d(0, 0, -4),
      leftMiddle3: d(0, 0, -4),
      leftRing1: d(2, 0, -86),
      leftRing2: d(0, 0, -102),
      leftRing3: d(0, 0, -72),
      leftPinky1: d(4, 0, -88),
      leftPinky2: d(0, 0, -102),
      leftPinky3: d(0, 0, -72),
    },
  },
  {
    id: "point",
    labelKey: "comfy.pose3dHand_point",
    fallbackLabel: "食指轻指",
    leftJoints: {
      leftThumb1: d(22, -52, -32),
      leftThumb2: d(0, 0, -34),
      leftThumb3: d(0, 0, -32),
      leftIndex1: d(-4, 0, 4),
      leftIndex2: d(0, 0, -4),
      leftIndex3: d(0, 0, -2),
      leftMiddle1: d(0, 0, -84),
      leftMiddle2: d(0, 0, -98),
      leftMiddle3: d(0, 0, -68),
      leftRing1: d(0, 0, -86),
      leftRing2: d(0, 0, -100),
      leftRing3: d(0, 0, -70),
      leftPinky1: d(2, 0, -88),
      leftPinky2: d(0, 0, -100),
      leftPinky3: d(0, 0, -70),
    },
  },
  {
    id: "hip_rest",
    labelKey: "comfy.pose3dHand_hip_rest",
    fallbackLabel: "叉腰贴合",
    leftJoints: {
      leftThumb1: d(-12, -16, -14),
      leftThumb2: d(0, 0, -16),
      leftThumb3: d(0, 0, -12),
      leftIndex1: d(-4, 0, -22),
      leftIndex2: d(0, 0, -20),
      leftIndex3: d(0, 0, -14),
      leftMiddle1: d(0, 0, -26),
      leftMiddle2: d(0, 0, -24),
      leftMiddle3: d(0, 0, -16),
      leftRing1: d(4, 0, -30),
      leftRing2: d(0, 0, -28),
      leftRing3: d(0, 0, -18),
      leftPinky1: d(8, 0, -34),
      leftPinky2: d(0, 0, -32),
      leftPinky3: d(0, 0, -20),
    },
  },
  {
    id: "chin_touch",
    labelKey: "comfy.pose3dHand_chin_touch",
    fallbackLabel: "托腮轻抚",
    leftJoints: {
      leftThumb1: d(4, -24, -14),
      leftThumb2: d(0, 0, -12),
      leftThumb3: d(0, 0, -10),
      leftIndex1: d(-4, 0, -12),
      leftIndex2: d(0, 0, -16),
      leftIndex3: d(0, 0, -12),
      leftMiddle1: d(2, 0, -18),
      leftMiddle2: d(0, 0, -24),
      leftMiddle3: d(0, 0, -16),
      leftRing1: d(6, 0, -38),
      leftRing2: d(0, 0, -48),
      leftRing3: d(0, 0, -32),
      leftPinky1: d(12, 0, -46),
      leftPinky2: d(0, 0, -56),
      leftPinky3: d(0, 0, -36),
    },
  },
  {
    id: "heart_pinch",
    labelKey: "comfy.pose3dHand_heart_pinch",
    fallbackLabel: "指尖比心",
    leftJoints: {
      leftThumb1: d(20, -6, -44),
      leftThumb2: d(0, 0, -28),
      leftThumb3: d(0, 0, -22),
      leftIndex1: d(-8, 0, -54),
      leftIndex2: d(0, 0, -56),
      leftIndex3: d(0, 0, -28),
      leftMiddle1: d(0, 0, -86),
      leftMiddle2: d(0, 0, -98),
      leftMiddle3: d(0, 0, -70),
      leftRing1: d(0, 0, -88),
      leftRing2: d(0, 0, -102),
      leftRing3: d(0, 0, -72),
      leftPinky1: d(0, 0, -88),
      leftPinky2: d(0, 0, -100),
      leftPinky3: d(0, 0, -72),
    },
  },
  {
    id: "orchid",
    labelKey: "comfy.pose3dHand_orchid",
    fallbackLabel: "优雅兰花指",
    leftJoints: {
      leftThumb1: d(24, -18, -44),
      leftThumb2: d(0, 0, -30),
      leftThumb3: d(0, 0, -24),
      leftIndex1: d(-14, 0, -8),
      leftIndex2: d(0, 0, -14),
      leftIndex3: d(0, 0, -10),
      leftMiddle1: d(0, 0, -58),
      leftMiddle2: d(0, 0, -68),
      leftMiddle3: d(0, 0, -40),
      leftRing1: d(8, 0, -42),
      leftRing2: d(0, 0, -44),
      leftRing3: d(0, 0, -26),
      leftPinky1: d(20, 0, -6),
      leftPinky2: d(0, 0, -12),
      leftPinky3: d(0, 0, -8),
    },
  },
];

const handPresetById = (id: string): Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>> =>
  COLABONE_POSE_3D_HAND_PRESETS.find((p) => p.id === id)?.leftJoints ??
  buildColabOneHandRelaxedJoints("left");

function makePose(
  bodyType: ColabOnePose3DBodyType,
  presetId: string,
  joints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>>,
  options?: {
    leftHand?: string;
    rightHand?: string;
    rootPosition?: ColabOnePose3DVec3;
    camera?: Partial<ColabOnePose3DCameraState>;
  },
): ColabOnePose3DState {
  const baseCam = defaultColabOnePose3DCamera(bodyType);
  const groundedY = computeGroundedRootY(bodyType, joints);
  const rootPos: ColabOnePose3DVec3 = options?.rootPosition
    ? [options.rootPosition[0], options.rootPosition[1], options.rootPosition[2]]
    : [0, groundedY, 0];
  let state: ColabOnePose3DState = {
    version: 1,
    bodyType,
    rootPosition: rootPos,
    joints: { ...joints },
    camera: {
      ...baseCam,
      ...(options?.camera ?? {}),
      target: options?.camera?.target ?? baseCam.target,
    },
    presetId,
  };
  state = applyColabOneHandGestureJoints(state, "left", handPresetById(options?.leftHand ?? "relaxed"));
  state = applyColabOneHandGestureJoints(state, "right", handPresetById(options?.rightHand ?? "relaxed"));
  return state;
}

// Coordinate reminders (right-handed Y-up, facing +Z, Left = +X, Right = -X):
// - leftShoulder.y < 0 protracts forward (+Z); rightShoulder.y > 0 protracts forward.
// - leftUpperArm.y < 0 rotates forearm inward toward torso (-X); rightUpperArm.y > 0 inward (+X).
// - leftUpperArm.z > 0 abducts outward (+X); rightUpperArm.z < 0 abducts outward (-X).
// - upperArm.x < 0 raises forward (+Z); forearm.x < 0 flexes elbow forward (+Z).
export const COLABONE_POSE_3D_BODY_PRESETS: readonly ColabOnePose3DBodyPreset[] = [
  {
    id: "natural_stand",
    labelKey: "comfy.pose3dPreset_natural_stand",
    fallbackLabel: "自然正面站姿",
    build: (bt) =>
      makePose(bt, "natural_stand", {
        hips: d(0, -6, 3),
        spine: d(-2, 4, -3),
        chest: d(-2, 4, -2),
        neck: d(0, -2, 2),
        head: d(2, -4, 3),
        leftShoulder: d(0, 0, -2),
        leftUpperArm: d(4, -6, 10),
        leftForearm: d(-14, -10, 0),
        leftHand: d(0, 0, -6),
        rightShoulder: d(0, 0, 2),
        rightUpperArm: d(-6, 10, -12),
        rightForearm: d(-18, 12, 0),
        rightHand: d(0, 0, 8),
        leftThigh: d(-8, 12, 7),
        leftShin: d(12, 0, 0),
        leftFoot: d(-4, 0, -3),
        rightThigh: d(2, -6, -4),
        rightShin: d(2, 0, 0),
        rightFoot: d(-2, 0, 3),
      }),
  },
  {
    id: "lift_skirt",
    labelKey: "comfy.pose3dPreset_lift_skirt",
    fallbackLabel: "轻提裙摆优雅",
    recommendedBodyType: "female",
    build: (bt) =>
      makePose(
        bt,
        "lift_skirt",
        {
          hips: d(0, 8, -3),
          spine: d(-3, -6, 3),
          chest: d(-2, -6, 2),
          neck: d(2, 6, -2),
          head: d(3, 6, -5),
          leftShoulder: d(0, -2, 0),
          leftUpperArm: d(-6, -8, 22),
          leftForearm: d(-14, 14, 0),
          leftHand: d(-6, -8, -14),
          rightShoulder: d(0, 2, 0),
          rightUpperArm: d(-8, 8, -24),
          rightForearm: d(-16, -14, 0),
          rightHand: d(-6, 8, 14),
          leftThigh: d(-10, 14, 8),
          leftShin: d(14, 0, 0),
          leftFoot: d(-3, 0, -4),
          rightThigh: d(3, -8, -4),
          rightShin: d(3, 0, 0),
          rightFoot: d(-2, 0, 3),
        },
        { leftHand: "pinch_skirt", rightHand: "pinch_skirt" },
      ),
  },
  {
    id: "hands_on_hips",
    labelKey: "comfy.pose3dPreset_hands_on_hips",
    fallbackLabel: "叉腰自信气场",
    build: (bt) =>
      makePose(
        bt,
        "hands_on_hips",
        {
          hips: d(0, -8, 4),
          spine: d(-2, 6, -4),
          chest: d(-3, 6, -2),
          neck: d(-2, -4, 2),
          head: d(-2, -4, 4),
          leftShoulder: d(0, 4, 2),
          leftUpperArm: d(22, -62, 42),
          leftForearm: d(-74, -24, 0),
          leftHand: d(0, 12, 26),
          rightShoulder: d(0, -4, -2),
          rightUpperArm: d(20, 60, -40),
          rightForearm: d(-72, 22, 0),
          rightHand: d(0, -12, -24),
          leftThigh: d(-6, 10, 8),
          leftShin: d(10, 0, 0),
          leftFoot: d(-4, 0, -4),
          rightThigh: d(2, -8, -5),
          rightShin: d(2, 0, 0),
          rightFoot: d(-2, 0, 3),
        },
        { leftHand: "hip_rest", rightHand: "hip_rest" },
      ),
  },
  {
    id: "three_quarter_left",
    labelKey: "comfy.pose3dPreset_three_quarter_left",
    fallbackLabel: "左侧 45° 微侧",
    build: (bt) =>
      makePose(bt, "three_quarter_left", {
        hips: d(0, 34, -3),
        spine: d(-2, -8, 2),
        chest: d(-2, -10, 2),
        neck: d(0, -10, -2),
        head: d(2, -14, -4),
        leftShoulder: d(0, 4, 2),
        leftUpperArm: d(8, -12, 12),
        leftForearm: d(-22, -12, 0),
        leftHand: d(0, 0, -10),
        rightShoulder: d(0, 6, -2),
        rightUpperArm: d(-14, 18, -14),
        rightForearm: d(-42, 20, 0),
        rightHand: d(0, -10, 14),
        leftThigh: d(6, 4, 4),
        leftShin: d(4, 0, 0),
        leftFoot: d(-4, 0, -2),
        rightThigh: d(-14, -10, -4),
        rightShin: d(18, 0, 0),
        rightFoot: d(-4, 0, 2),
      }),
  },
  {
    id: "three_quarter_right",
    labelKey: "comfy.pose3dPreset_three_quarter_right",
    fallbackLabel: "右侧 45° 微侧",
    build: (bt) => {
      const leftPose = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "three_quarter_left")!.build(bt);
      const mirrored = mirrorColabOnePose3DState(leftPose);
      mirrored.presetId = "three_quarter_right";
      return mirrored;
    },
  },
  {
    id: "back_glance",
    labelKey: "comfy.pose3dPreset_back_glance",
    fallbackLabel: "背面回眸展示",
    build: (bt) =>
      makePose(
        bt,
        "back_glance",
        {
          hips: d(0, 162, 2),
          spine: d(-3, -10, -2),
          chest: d(-2, -16, -3),
          neck: d(0, -34, 3),
          head: d(2, -46, 5),
          leftShoulder: d(0, 0, 3),
          leftUpperArm: d(10, -10, 14),
          leftForearm: d(-18, -14, 0),
          rightShoulder: d(0, 4, -3),
          rightUpperArm: d(-8, 16, -18),
          rightForearm: d(-34, 18, 0),
          leftThigh: d(4, 6, 4),
          leftShin: d(4, 0, 0),
          rightThigh: d(-10, -8, -4),
          rightShin: d(16, 0, 0),
          rightFoot: d(10, 0, 0),
        },
        { leftHand: "relaxed", rightHand: "orchid" },
      ),
  },
  {
    id: "runway_walk",
    labelKey: "comfy.pose3dPreset_runway_walk",
    fallbackLabel: "T 台猫步动态",
    build: (bt) =>
      makePose(bt, "runway_walk", {
        hips: d(2, 10, -5),
        spine: d(-2, -8, 4),
        chest: d(-2, -10, 3),
        neck: d(0, 6, -2),
        head: d(0, 6, -2),
        leftShoulder: d(0, -6, 2),
        leftUpperArm: d(-24, -8, 12),
        leftForearm: d(-22, -10, 0),
        rightShoulder: d(0, 6, -2),
        rightUpperArm: d(22, 8, -10),
        rightForearm: d(-14, 10, 0),
        leftThigh: d(18, 2, 2),
        leftShin: d(24, 0, 0),
        leftFoot: d(18, 0, 0),
        rightThigh: d(-24, 4, 4),
        rightShin: d(8, 0, 0),
        rightFoot: d(-6, 0, 0),
      }),
  },
  {
    id: "seated_editorial",
    labelKey: "comfy.pose3dPreset_seated_editorial",
    fallbackLabel: "优雅棚拍坐姿",
    build: (bt) => {
      const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bt].height;
      return makePose(
        bt,
        "seated_editorial",
        {
          hips: d(-10, 14, 0),
          spine: d(8, -6, 2),
          chest: d(4, -6, 2),
          neck: d(-2, -4, -2),
          head: d(2, -8, -4),
          leftShoulder: d(0, -8, 2),
          leftUpperArm: d(-22, -24, 10),
          leftForearm: d(-58, -18, 0),
          leftHand: d(6, 0, -10),
          rightShoulder: d(0, 8, -2),
          rightUpperArm: d(-18, 24, -12),
          rightForearm: d(-52, 16, 0),
          rightHand: d(8, 0, 12),
          leftThigh: d(-86, 8, 6),
          leftShin: d(96, 0, 0),
          leftFoot: d(10, 0, 0),
          rightThigh: d(-78, -6, -4),
          rightShin: d(74, 0, 0),
          rightFoot: d(16, 0, 0),
        },
        {
          camera: {
            azimuth: 0.24,
            polar: 1.46,
            distance: roundRad(h * 1.72),
            target: [0, roundRad(h * 0.42), 0],
          },
        },
      );
    },
  },
  {
    id: "chin_rest_closeup",
    labelKey: "comfy.pose3dPreset_chin_rest_closeup",
    fallbackLabel: "托腮半身特写",
    build: (bt) => {
      const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bt].height;
      return makePose(
        bt,
        "chin_rest_closeup",
        {
          hips: d(0, 10, -2),
          spine: d(-2, -4, 2),
          chest: d(-2, -6, 3),
          neck: d(4, -4, -4),
          head: d(6, -6, -9),
          leftShoulder: d(0, -14, 6),
          leftUpperArm: d(-44, -28, 10),
          leftForearm: d(-138, -28, 0),
          leftHand: d(-8, -14, 18),
          rightShoulder: d(0, 8, -2),
          rightUpperArm: d(-16, 36, -12),
          rightForearm: d(-78, 34, 0),
          rightHand: d(0, -10, 14),
          leftThigh: d(-4, 6, 4),
          rightThigh: d(2, -4, -4),
        },
        {
          leftHand: "chin_touch",
          rightHand: "relaxed",
          camera: {
            azimuth: -0.14,
            polar: 1.48,
            distance: roundRad(h * 0.96),
            target: [0, roundRad(h * 0.72), 0],
          },
        },
      );
    },
  },
  {
    id: "crossed_arms",
    labelKey: "comfy.pose3dPreset_crossed_arms",
    fallbackLabel: "抱臂酷感站姿",
    build: (bt) =>
      makePose(bt, "crossed_arms", {
        hips: d(0, 14, -3),
        spine: d(-2, -6, 2),
        chest: d(-2, -8, 2),
        neck: d(0, -4, -2),
        head: d(-2, -6, -3),
        leftShoulder: d(0, -14, 4),
        leftUpperArm: d(-28, -56, 14),
        leftForearm: d(-102, -48, 0),
        leftHand: d(0, 0, -14),
        rightShoulder: d(0, 14, -4),
        rightUpperArm: d(-22, 54, -14),
        rightForearm: d(-98, 46, 0),
        rightHand: d(0, 0, 14),
        leftThigh: d(-6, 8, 6),
        leftShin: d(8, 0, 0),
        rightThigh: d(4, -6, -4),
        rightShin: d(2, 0, 0),
      }),
  },
  {
    id: "kids_wave",
    labelKey: "comfy.pose3dPreset_kids_wave",
    fallbackLabel: "童模欢快挥手",
    recommendedBodyType: "child",
    build: (bt) =>
      makePose(
        bt,
        "kids_wave",
        {
          hips: d(0, -6, 3),
          spine: d(-3, 4, -4),
          chest: d(-3, 6, -4),
          neck: d(-2, -4, 4),
          head: d(-2, -6, 8),
          leftShoulder: d(0, -8, 14),
          leftUpperArm: d(-34, -22, 112),
          leftForearm: d(-58, 36, 0),
          leftHand: d(-6, 0, 10),
          rightShoulder: d(0, -4, -2),
          rightUpperArm: d(20, 58, -38),
          rightForearm: d(-72, 22, 0),
          rightHand: d(0, -12, -24),
          leftThigh: d(-12, 12, 10),
          leftShin: d(18, 0, 0),
          leftFoot: d(12, 0, -4),
          rightThigh: d(2, -6, -5),
          rightShin: d(2, 0, 0),
        },
        { leftHand: "open_palm", rightHand: "hip_rest" },
      ),
  },
  {
    id: "kids_twirl",
    labelKey: "comfy.pose3dPreset_kids_twirl",
    fallbackLabel: "童模轻盈旋转",
    recommendedBodyType: "child",
    build: (bt) =>
      makePose(
        bt,
        "kids_twirl",
        {
          hips: d(2, 24, -4),
          spine: d(-4, -12, 5),
          chest: d(-4, -14, 4),
          neck: d(-2, -6, -4),
          head: d(-4, -8, -6),
          leftShoulder: d(0, -4, 10),
          leftUpperArm: d(-16, -12, 68),
          leftForearm: d(-32, 18, 0),
          leftHand: d(-10, 0, 18),
          rightShoulder: d(0, 4, -10),
          rightUpperArm: d(-14, 12, -64),
          rightForearm: d(-28, -18, 0),
          rightHand: d(-10, 0, -18),
          leftThigh: d(-22, 16, 14),
          leftShin: d(42, 0, 0),
          leftFoot: d(28, 0, 0),
          rightThigh: d(6, -8, -4),
          rightShin: d(4, 0, 0),
          rightFoot: d(14, 0, 0),
        },
        { leftHand: "orchid", rightHand: "orchid" },
      ),
  },
];

export const COLABONE_POSE_3D_CAMERA_PRESETS: readonly ColabOnePose3DCameraPreset[] = [
  {
    id: "front",
    labelKey: "comfy.pose3dCam_front",
    fallbackLabel: "正面",
    kind: "angle",
    apply: (cur) => ({ ...cur, azimuth: 0, polar: 1.48 }),
  },
  {
    id: "front_left",
    labelKey: "comfy.pose3dCam_front_left",
    fallbackLabel: "左 45°",
    kind: "angle",
    apply: (cur) => ({ ...cur, azimuth: roundRad(Math.PI / 4), polar: 1.46 }),
  },
  {
    id: "front_right",
    labelKey: "comfy.pose3dCam_front_right",
    fallbackLabel: "右 45°",
    kind: "angle",
    apply: (cur) => ({ ...cur, azimuth: roundRad(-Math.PI / 4), polar: 1.46 }),
  },
  {
    id: "side_left",
    labelKey: "comfy.pose3dCam_side_left",
    fallbackLabel: "左侧",
    kind: "angle",
    apply: (cur) => ({ ...cur, azimuth: roundRad(Math.PI / 2), polar: 1.48 }),
  },
  {
    id: "side_right",
    labelKey: "comfy.pose3dCam_side_right",
    fallbackLabel: "右侧",
    kind: "angle",
    apply: (cur) => ({ ...cur, azimuth: roundRad(-Math.PI / 2), polar: 1.48 }),
  },
  {
    id: "back",
    labelKey: "comfy.pose3dCam_back",
    fallbackLabel: "背面",
    kind: "angle",
    apply: (cur) => ({ ...cur, azimuth: roundRad(Math.PI), polar: 1.48 }),
  },
  {
    id: "low",
    labelKey: "comfy.pose3dCam_low",
    fallbackLabel: "微仰拍",
    kind: "angle",
    apply: (cur) => ({ ...cur, polar: 1.72 }),
  },
  {
    id: "high",
    labelKey: "comfy.pose3dCam_high",
    fallbackLabel: "微俯拍",
    kind: "angle",
    apply: (cur) => ({ ...cur, polar: 1.18 }),
  },
  {
    id: "full",
    labelKey: "comfy.pose3dCam_full",
    fallbackLabel: "全身",
    kind: "framing",
    apply: (cur, bt) => {
      const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bt].height;
      return { ...cur, distance: roundRad(h * 1.92), target: [0, roundRad(h * 0.51), 0] };
    },
  },
  {
    id: "three_quarter",
    labelKey: "comfy.pose3dCam_three_quarter",
    fallbackLabel: "七分身",
    kind: "framing",
    apply: (cur, bt) => {
      const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bt].height;
      return { ...cur, distance: roundRad(h * 1.42), target: [0, roundRad(h * 0.62), 0] };
    },
  },
  {
    id: "half",
    labelKey: "comfy.pose3dCam_half",
    fallbackLabel: "半身",
    kind: "framing",
    apply: (cur, bt) => {
      const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bt].height;
      return { ...cur, distance: roundRad(h * 1.04), target: [0, roundRad(h * 0.72), 0] };
    },
  },
  {
    id: "closeup",
    labelKey: "comfy.pose3dCam_closeup",
    fallbackLabel: "近景特写",
    kind: "framing",
    apply: (cur, bt) => {
      const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bt].height;
      return { ...cur, distance: roundRad(h * 0.72), target: [0, roundRad(h * 0.8), 0] };
    },
  },
];
