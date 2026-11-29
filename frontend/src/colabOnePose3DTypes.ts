export type ColabOnePose3DBodyType = "female" | "male" | "child";

export type ColabOnePose3DView = "front" | "side" | "back" | "detail";

export type ColabOnePose3DFingerName = "thumb" | "index" | "middle" | "ring" | "pinky";

export type ColabOnePose3DHandSide = "left" | "right";

export type ColabOnePose3DJointGroup =
  | "torso"
  | "leftArm"
  | "rightArm"
  | "leftLeg"
  | "rightLeg"
  | "leftHand"
  | "rightHand";

export type ColabOnePose3DIKHandleId =
  | "hips"
  | "head"
  | "leftHand"
  | "rightHand"
  | "leftFoot"
  | "rightFoot"
  | "leftElbow"
  | "rightElbow"
  | "leftKnee"
  | "rightKnee";

export const COLABONE_POSE_3D_JOINT_IDS = [
  "hips",
  "spine",
  "chest",
  "neck",
  "head",
  "leftShoulder",
  "leftUpperArm",
  "leftForearm",
  "leftHand",
  "rightShoulder",
  "rightUpperArm",
  "rightForearm",
  "rightHand",
  "leftThigh",
  "leftShin",
  "leftFoot",
  "leftToe",
  "rightThigh",
  "rightShin",
  "rightFoot",
  "rightToe",
  "leftThumb1",
  "leftThumb2",
  "leftThumb3",
  "leftIndex1",
  "leftIndex2",
  "leftIndex3",
  "leftMiddle1",
  "leftMiddle2",
  "leftMiddle3",
  "leftRing1",
  "leftRing2",
  "leftRing3",
  "leftPinky1",
  "leftPinky2",
  "leftPinky3",
  "rightThumb1",
  "rightThumb2",
  "rightThumb3",
  "rightIndex1",
  "rightIndex2",
  "rightIndex3",
  "rightMiddle1",
  "rightMiddle2",
  "rightMiddle3",
  "rightRing1",
  "rightRing2",
  "rightRing3",
  "rightPinky1",
  "rightPinky2",
  "rightPinky3",
] as const;

export type ColabOnePose3DJointId = (typeof COLABONE_POSE_3D_JOINT_IDS)[number];

export type ColabOnePose3DVec3 = [number, number, number];

export interface ColabOnePose3DCameraState {
  /** Horizontal orbit angle in radians; 0 faces model front (+Z). */
  azimuth: number;
  /** Polar angle from +Y axis in radians (0.15 .. PI - 0.15). */
  polar: number;
  /** Distance from camera to look target in meters. */
  distance: number;
  /** Look-at target in world meters [x, y, z]. */
  target: ColabOnePose3DVec3;
  /** Vertical field of view in degrees. */
  fov: number;
}

export interface ColabOnePose3DState {
  version: 1;
  bodyType: ColabOnePose3DBodyType;
  /** World-space root hip offset in meters [x, y, z]. y = 0 means default standing hip height. */
  rootPosition: ColabOnePose3DVec3;
  /** Local XYZ Euler rotations in radians keyed by canonical joint ID. Omitted joints are [0,0,0]. */
  joints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>>;
  camera: ColabOnePose3DCameraState;
  presetId?: string;
}

export interface ColabOnePose3DJointLimits {
  x: [number, number];
  y: [number, number];
  z: [number, number];
}

export interface ColabOnePose3DJointMeta {
  id: ColabOnePose3DJointId;
  parent: ColabOnePose3DJointId | null;
  group: ColabOnePose3DJointGroup;
  side: "center" | "left" | "right";
  limits: ColabOnePose3DJointLimits;
  isFinger: boolean;
}

export interface ColabOnePose3DBodyProportions {
  height: number;
  hipHeight: number;
  pelvisWidth: number;
  pelvisHeight: number;
  pelvisDepth: number;
  spineLength: number;
  chestLength: number;
  chestWidth: number;
  chestDepth: number;
  waistWidth: number;
  waistDepth: number;
  shoulderOffsetX: number;
  clavicleLength: number;
  neckLength: number;
  headRadiusX: number;
  headRadiusY: number;
  headRadiusZ: number;
  upperArmLength: number;
  forearmLength: number;
  upperArmRadiusTop: number;
  upperArmRadiusBottom: number;
  forearmRadiusTop: number;
  forearmRadiusBottom: number;
  palmLength: number;
  palmWidth: number;
  palmThickness: number;
  fingerScale: number;
  hipJointOffsetX: number;
  thighLength: number;
  shinLength: number;
  thighRadiusTop: number;
  thighRadiusBottom: number;
  shinRadiusTop: number;
  shinRadiusBottom: number;
  footLength: number;
  footWidth: number;
  footHeight: number;
  toeLength: number;
}

const DEG = Math.PI / 180;
const degRange = (minDeg: number, maxDeg: number): [number, number] => [minDeg * DEG, maxDeg * DEG];

const mirrorLimits = (l: ColabOnePose3DJointLimits): ColabOnePose3DJointLimits => ({
  x: [l.x[0], l.x[1]],
  y: [-l.y[1], -l.y[0]],
  z: [-l.z[1], -l.z[0]],
});

const LEFT_SHOULDER_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-25, 25),
  y: degRange(-30, 35),
  z: degRange(-15, 35),
};
const LEFT_UPPER_ARM_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-165, 85),
  y: degRange(-95, 95),
  z: degRange(-45, 165),
};
const LEFT_FOREARM_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-150, 5),
  y: degRange(-95, 95),
  z: degRange(-15, 15),
};
const LEFT_HAND_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-50, 50),
  y: degRange(-45, 45),
  z: degRange(-75, 75),
};
const LEFT_THIGH_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-135, 55),
  y: degRange(-55, 55),
  z: degRange(-30, 85),
};
const LEFT_SHIN_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(0, 148),
  y: degRange(-20, 20),
  z: degRange(-10, 10),
};
const LEFT_FOOT_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-45, 65),
  y: degRange(-30, 30),
  z: degRange(-30, 30),
};
const LEFT_TOE_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-55, 40),
  y: degRange(-8, 8),
  z: degRange(-8, 8),
};

// Left hand rests pointing along -Y with palm facing -X and thumb on +Z side.
// Flexion (curl toward palm -X) is negative Z; thumb opposition across palm toward -Z is negative Y.
const LEFT_THUMB1_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-55, 45),
  y: degRange(-75, 35),
  z: degRange(-80, 45),
};
const LEFT_THUMB2_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-25, 25),
  y: degRange(-20, 25),
  z: degRange(-85, 20),
};
const LEFT_THUMB3_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-12, 12),
  y: degRange(-10, 10),
  z: degRange(-85, 20),
};
const LEFT_FINGER1_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-30, 30),
  y: degRange(-15, 15),
  z: degRange(-95, 25),
};
const LEFT_FINGER2_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-10, 10),
  y: degRange(-8, 8),
  z: degRange(-112, 8),
};
const LEFT_FINGER3_LIMITS: ColabOnePose3DJointLimits = {
  x: degRange(-8, 8),
  y: degRange(-6, 6),
  z: degRange(-90, 10),
};

export const COLABONE_POSE_3D_JOINT_META: Record<ColabOnePose3DJointId, ColabOnePose3DJointMeta> = {
  hips: {
    id: "hips",
    parent: null,
    group: "torso",
    side: "center",
    limits: { x: degRange(-95, 95), y: degRange(-180, 180), z: degRange(-65, 65) },
    isFinger: false,
  },
  spine: {
    id: "spine",
    parent: "hips",
    group: "torso",
    side: "center",
    limits: { x: degRange(-35, 55), y: degRange(-45, 45), z: degRange(-35, 35) },
    isFinger: false,
  },
  chest: {
    id: "chest",
    parent: "spine",
    group: "torso",
    side: "center",
    limits: { x: degRange(-35, 45), y: degRange(-50, 50), z: degRange(-35, 35) },
    isFinger: false,
  },
  neck: {
    id: "neck",
    parent: "chest",
    group: "torso",
    side: "center",
    limits: { x: degRange(-40, 45), y: degRange(-55, 55), z: degRange(-35, 35) },
    isFinger: false,
  },
  head: {
    id: "head",
    parent: "neck",
    group: "torso",
    side: "center",
    limits: { x: degRange(-45, 45), y: degRange(-65, 65), z: degRange(-40, 40) },
    isFinger: false,
  },
  leftShoulder: {
    id: "leftShoulder",
    parent: "chest",
    group: "leftArm",
    side: "left",
    limits: LEFT_SHOULDER_LIMITS,
    isFinger: false,
  },
  leftUpperArm: {
    id: "leftUpperArm",
    parent: "leftShoulder",
    group: "leftArm",
    side: "left",
    limits: LEFT_UPPER_ARM_LIMITS,
    isFinger: false,
  },
  leftForearm: {
    id: "leftForearm",
    parent: "leftUpperArm",
    group: "leftArm",
    side: "left",
    limits: LEFT_FOREARM_LIMITS,
    isFinger: false,
  },
  leftHand: {
    id: "leftHand",
    parent: "leftForearm",
    group: "leftArm",
    side: "left",
    limits: LEFT_HAND_LIMITS,
    isFinger: false,
  },
  rightShoulder: {
    id: "rightShoulder",
    parent: "chest",
    group: "rightArm",
    side: "right",
    limits: mirrorLimits(LEFT_SHOULDER_LIMITS),
    isFinger: false,
  },
  rightUpperArm: {
    id: "rightUpperArm",
    parent: "rightShoulder",
    group: "rightArm",
    side: "right",
    limits: mirrorLimits(LEFT_UPPER_ARM_LIMITS),
    isFinger: false,
  },
  rightForearm: {
    id: "rightForearm",
    parent: "rightUpperArm",
    group: "rightArm",
    side: "right",
    limits: mirrorLimits(LEFT_FOREARM_LIMITS),
    isFinger: false,
  },
  rightHand: {
    id: "rightHand",
    parent: "rightForearm",
    group: "rightArm",
    side: "right",
    limits: mirrorLimits(LEFT_HAND_LIMITS),
    isFinger: false,
  },
  leftThigh: {
    id: "leftThigh",
    parent: "hips",
    group: "leftLeg",
    side: "left",
    limits: LEFT_THIGH_LIMITS,
    isFinger: false,
  },
  leftShin: {
    id: "leftShin",
    parent: "leftThigh",
    group: "leftLeg",
    side: "left",
    limits: LEFT_SHIN_LIMITS,
    isFinger: false,
  },
  leftFoot: {
    id: "leftFoot",
    parent: "leftShin",
    group: "leftLeg",
    side: "left",
    limits: LEFT_FOOT_LIMITS,
    isFinger: false,
  },
  leftToe: {
    id: "leftToe",
    parent: "leftFoot",
    group: "leftLeg",
    side: "left",
    limits: LEFT_TOE_LIMITS,
    isFinger: false,
  },
  rightThigh: {
    id: "rightThigh",
    parent: "hips",
    group: "rightLeg",
    side: "right",
    limits: mirrorLimits(LEFT_THIGH_LIMITS),
    isFinger: false,
  },
  rightShin: {
    id: "rightShin",
    parent: "rightThigh",
    group: "rightLeg",
    side: "right",
    limits: mirrorLimits(LEFT_SHIN_LIMITS),
    isFinger: false,
  },
  rightFoot: {
    id: "rightFoot",
    parent: "rightShin",
    group: "rightLeg",
    side: "right",
    limits: mirrorLimits(LEFT_FOOT_LIMITS),
    isFinger: false,
  },
  rightToe: {
    id: "rightToe",
    parent: "rightFoot",
    group: "rightLeg",
    side: "right",
    limits: mirrorLimits(LEFT_TOE_LIMITS),
    isFinger: false,
  },
  leftThumb1: { id: "leftThumb1", parent: "leftHand", group: "leftHand", side: "left", limits: LEFT_THUMB1_LIMITS, isFinger: true },
  leftThumb2: { id: "leftThumb2", parent: "leftThumb1", group: "leftHand", side: "left", limits: LEFT_THUMB2_LIMITS, isFinger: true },
  leftThumb3: { id: "leftThumb3", parent: "leftThumb2", group: "leftHand", side: "left", limits: LEFT_THUMB3_LIMITS, isFinger: true },
  leftIndex1: { id: "leftIndex1", parent: "leftHand", group: "leftHand", side: "left", limits: LEFT_FINGER1_LIMITS, isFinger: true },
  leftIndex2: { id: "leftIndex2", parent: "leftIndex1", group: "leftHand", side: "left", limits: LEFT_FINGER2_LIMITS, isFinger: true },
  leftIndex3: { id: "leftIndex3", parent: "leftIndex2", group: "leftHand", side: "left", limits: LEFT_FINGER3_LIMITS, isFinger: true },
  leftMiddle1: { id: "leftMiddle1", parent: "leftHand", group: "leftHand", side: "left", limits: LEFT_FINGER1_LIMITS, isFinger: true },
  leftMiddle2: { id: "leftMiddle2", parent: "leftMiddle1", group: "leftHand", side: "left", limits: LEFT_FINGER2_LIMITS, isFinger: true },
  leftMiddle3: { id: "leftMiddle3", parent: "leftMiddle2", group: "leftHand", side: "left", limits: LEFT_FINGER3_LIMITS, isFinger: true },
  leftRing1: { id: "leftRing1", parent: "leftHand", group: "leftHand", side: "left", limits: LEFT_FINGER1_LIMITS, isFinger: true },
  leftRing2: { id: "leftRing2", parent: "leftRing1", group: "leftHand", side: "left", limits: LEFT_FINGER2_LIMITS, isFinger: true },
  leftRing3: { id: "leftRing3", parent: "leftRing2", group: "leftHand", side: "left", limits: LEFT_FINGER3_LIMITS, isFinger: true },
  leftPinky1: { id: "leftPinky1", parent: "leftHand", group: "leftHand", side: "left", limits: LEFT_FINGER1_LIMITS, isFinger: true },
  leftPinky2: { id: "leftPinky2", parent: "leftPinky1", group: "leftHand", side: "left", limits: LEFT_FINGER2_LIMITS, isFinger: true },
  leftPinky3: { id: "leftPinky3", parent: "leftPinky2", group: "leftHand", side: "left", limits: LEFT_FINGER3_LIMITS, isFinger: true },
  rightThumb1: { id: "rightThumb1", parent: "rightHand", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_THUMB1_LIMITS), isFinger: true },
  rightThumb2: { id: "rightThumb2", parent: "rightThumb1", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_THUMB2_LIMITS), isFinger: true },
  rightThumb3: { id: "rightThumb3", parent: "rightThumb2", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_THUMB3_LIMITS), isFinger: true },
  rightIndex1: { id: "rightIndex1", parent: "rightHand", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER1_LIMITS), isFinger: true },
  rightIndex2: { id: "rightIndex2", parent: "rightIndex1", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER2_LIMITS), isFinger: true },
  rightIndex3: { id: "rightIndex3", parent: "rightIndex2", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER3_LIMITS), isFinger: true },
  rightMiddle1: { id: "rightMiddle1", parent: "rightHand", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER1_LIMITS), isFinger: true },
  rightMiddle2: { id: "rightMiddle2", parent: "rightMiddle1", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER2_LIMITS), isFinger: true },
  rightMiddle3: { id: "rightMiddle3", parent: "rightMiddle2", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER3_LIMITS), isFinger: true },
  rightRing1: { id: "rightRing1", parent: "rightHand", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER1_LIMITS), isFinger: true },
  rightRing2: { id: "rightRing2", parent: "rightRing1", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER2_LIMITS), isFinger: true },
  rightRing3: { id: "rightRing3", parent: "rightRing2", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER3_LIMITS), isFinger: true },
  rightPinky1: { id: "rightPinky1", parent: "rightHand", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER1_LIMITS), isFinger: true },
  rightPinky2: { id: "rightPinky2", parent: "rightPinky1", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER2_LIMITS), isFinger: true },
  rightPinky3: { id: "rightPinky3", parent: "rightPinky2", group: "rightHand", side: "right", limits: mirrorLimits(LEFT_FINGER3_LIMITS), isFinger: true },
};

export const COLABONE_POSE_3D_BODY_PROPORTIONS: Record<
  ColabOnePose3DBodyType,
  ColabOnePose3DBodyProportions
> = {
  female: {
    height: 1.72,
    hipHeight: 0.985,
    pelvisWidth: 0.31,
    pelvisHeight: 0.145,
    pelvisDepth: 0.2,
    spineLength: 0.175,
    chestLength: 0.255,
    chestWidth: 0.285,
    chestDepth: 0.21,
    waistWidth: 0.22,
    waistDepth: 0.165,
    shoulderOffsetX: 0.06,
    clavicleLength: 0.12,
    neckLength: 0.092,
    headRadiusX: 0.076,
    headRadiusY: 0.108,
    headRadiusZ: 0.09,
    upperArmLength: 0.285,
    forearmLength: 0.255,
    upperArmRadiusTop: 0.044,
    upperArmRadiusBottom: 0.036,
    forearmRadiusTop: 0.035,
    forearmRadiusBottom: 0.025,
    palmLength: 0.082,
    palmWidth: 0.072,
    palmThickness: 0.024,
    fingerScale: 0.96,
    hipJointOffsetX: 0.096,
    thighLength: 0.44,
    shinLength: 0.425,
    thighRadiusTop: 0.078,
    thighRadiusBottom: 0.052,
    shinRadiusTop: 0.051,
    shinRadiusBottom: 0.034,
    footLength: 0.16,
    footWidth: 0.074,
    footHeight: 0.062,
    toeLength: 0.068,
  },
  male: {
    height: 1.82,
    hipHeight: 1.032,
    pelvisWidth: 0.31,
    pelvisHeight: 0.15,
    pelvisDepth: 0.21,
    spineLength: 0.185,
    chestLength: 0.285,
    chestWidth: 0.36,
    chestDepth: 0.23,
    waistWidth: 0.275,
    waistDepth: 0.19,
    shoulderOffsetX: 0.075,
    clavicleLength: 0.145,
    neckLength: 0.098,
    headRadiusX: 0.082,
    headRadiusY: 0.114,
    headRadiusZ: 0.096,
    upperArmLength: 0.315,
    forearmLength: 0.28,
    upperArmRadiusTop: 0.053,
    upperArmRadiusBottom: 0.044,
    forearmRadiusTop: 0.043,
    forearmRadiusBottom: 0.031,
    palmLength: 0.092,
    palmWidth: 0.082,
    palmThickness: 0.028,
    fingerScale: 1.08,
    hipJointOffsetX: 0.098,
    thighLength: 0.46,
    shinLength: 0.445,
    thighRadiusTop: 0.084,
    thighRadiusBottom: 0.057,
    shinRadiusTop: 0.056,
    shinRadiusBottom: 0.039,
    footLength: 0.185,
    footWidth: 0.086,
    footHeight: 0.068,
    toeLength: 0.078,
  },
  child: {
    height: 1.24,
    hipHeight: 0.677,
    pelvisWidth: 0.235,
    pelvisHeight: 0.115,
    pelvisDepth: 0.165,
    spineLength: 0.13,
    chestLength: 0.19,
    chestWidth: 0.24,
    chestDepth: 0.17,
    waistWidth: 0.215,
    waistDepth: 0.155,
    shoulderOffsetX: 0.05,
    clavicleLength: 0.09,
    neckLength: 0.066,
    headRadiusX: 0.078,
    headRadiusY: 0.104,
    headRadiusZ: 0.09,
    upperArmLength: 0.205,
    forearmLength: 0.185,
    upperArmRadiusTop: 0.036,
    upperArmRadiusBottom: 0.031,
    forearmRadiusTop: 0.03,
    forearmRadiusBottom: 0.023,
    palmLength: 0.066,
    palmWidth: 0.06,
    palmThickness: 0.021,
    fingerScale: 0.8,
    hipJointOffsetX: 0.072,
    thighLength: 0.295,
    shinLength: 0.285,
    thighRadiusTop: 0.058,
    thighRadiusBottom: 0.043,
    shinRadiusTop: 0.042,
    shinRadiusBottom: 0.031,
    footLength: 0.125,
    footWidth: 0.062,
    footHeight: 0.052,
    toeLength: 0.052,
  },
};

export interface ColabOnePose3DAspectInfo {
  preset: string;
  ratio: number;
  exportWidth: number;
  exportHeight: number;
  label: string;
}

export function resolveColabOnePose3DAspect(aspectPreset?: string): ColabOnePose3DAspectInfo {
  const key = String(aspectPreset || "3x4_2k").trim().toLowerCase();
  if (key === "1x1_2k") {
    return { preset: "1x1_2k", ratio: 1, exportWidth: 1024, exportHeight: 1024, label: "1:1" };
  }
  if (key === "2x3_2k") {
    return { preset: "2x3_2k", ratio: 2 / 3, exportWidth: 864, exportHeight: 1296, label: "2:3" };
  }
  return {
    preset: key === "3x4_4k" ? "3x4_4k" : "3x4_2k",
    ratio: 3 / 4,
    exportWidth: 960,
    exportHeight: 1280,
    label: "3:4",
  };
}

export function clampNum(val: number, min: number, max: number, fallback = 0): number {
  const n = Number.isFinite(val) ? val : fallback;
  return Math.max(min, Math.min(max, n));
}

export function wrapRadPi(angle: number): number {
  if (!Number.isFinite(angle)) return 0;
  const twoPi = Math.PI * 2;
  const wrapped = ((((angle + Math.PI) % twoPi) + twoPi) % twoPi) - Math.PI;
  return wrapped === -Math.PI ? Math.PI : wrapped;
}

export function roundRad(val: number): number {
  if (!Number.isFinite(val)) return 0;
  const r = Math.round(val * 1000) / 1000;
  return Object.is(r, -0) ? 0 : r;
}

export function clampColabOneJointRotation(
  jointId: ColabOnePose3DJointId,
  rot: ColabOnePose3DVec3,
): ColabOnePose3DVec3 {
  const lim = COLABONE_POSE_3D_JOINT_META[jointId].limits;
  return [
    roundRad(clampNum(rot[0], lim.x[0], lim.x[1])),
    roundRad(clampNum(rot[1], lim.y[0], lim.y[1])),
    roundRad(clampNum(rot[2], lim.z[0], lim.z[1])),
  ];
}

/**
 * Evaluate both algebraically identical intrinsic XYZ Euler branches — (x, y, z) and
 * (x + pi, pi - y, z + pi) — and select the branch that best satisfies joint limits and
 * continuity with `prev`, preventing gimbal/branch clamp explosions (e.g. |Y| > 90 deg).
 */
export function unwrapAndClampColabOneJointRotation(
  jointId: ColabOnePose3DJointId,
  rot: ColabOnePose3DVec3,
  prev?: ColabOnePose3DVec3,
): ColabOnePose3DVec3 {
  const lim = COLABONE_POSE_3D_JOINT_META[jointId].limits;
  const candA: ColabOnePose3DVec3 = [wrapRadPi(rot[0]), wrapRadPi(rot[1]), wrapRadPi(rot[2])];
  const candB: ColabOnePose3DVec3 = [
    wrapRadPi(rot[0] + Math.PI),
    wrapRadPi(Math.PI - rot[1]),
    wrapRadPi(rot[2] + Math.PI),
  ];

  const score = (c: ColabOnePose3DVec3): number => {
    const vx = c[0] < lim.x[0] ? lim.x[0] - c[0] : c[0] > lim.x[1] ? c[0] - lim.x[1] : 0;
    const vy = c[1] < lim.y[0] ? lim.y[0] - c[1] : c[1] > lim.y[1] ? c[1] - lim.y[1] : 0;
    const vz = c[2] < lim.z[0] ? lim.z[0] - c[2] : c[2] > lim.z[1] ? c[2] - lim.z[1] : 0;
    const violation = (vx * vx + vy * vy + vz * vz) * 100;
    if (!prev) {
      return violation + (c[0] * c[0] + c[1] * c[1] + c[2] * c[2]) * 0.05;
    }
    const dx = wrapRadPi(c[0] - prev[0]);
    const dy = wrapRadPi(c[1] - prev[1]);
    const dz = wrapRadPi(c[2] - prev[2]);
    return violation + (dx * dx + dy * dy + dz * dz);
  };

  const chosen = score(candB) < score(candA) ? candB : candA;
  return clampColabOneJointRotation(jointId, chosen);
}

export function isColabOnePose3DJointId(value: string): value is ColabOnePose3DJointId {
  return Object.prototype.hasOwnProperty.call(COLABONE_POSE_3D_JOINT_META, value);
}

export function normalizeColabOnePose3DBodyType(value: unknown): ColabOnePose3DBodyType {
  const s = String(value || "").trim().toLowerCase();
  if (s === "male" || s === "child") return s;
  return "female";
}

export function defaultColabOnePose3DCamera(
  bodyType: ColabOnePose3DBodyType = "female",
): ColabOnePose3DCameraState {
  const h = COLABONE_POSE_3D_BODY_PROPORTIONS[bodyType].height;
  return {
    azimuth: 0,
    polar: 1.48,
    distance: roundRad(h * 1.92),
    target: [0, roundRad(h * 0.51), 0],
    fov: 34,
  };
}

export function createDefaultColabOnePose3DState(
  bodyType: ColabOnePose3DBodyType = "female",
): ColabOnePose3DState {
  return {
    version: 1,
    bodyType,
    rootPosition: [0, 0, 0],
    joints: {
      leftUpperArm: [0.02, 0, 0.14],
      rightUpperArm: [0.02, 0, -0.14],
      leftForearm: [-0.14, 0, 0],
      rightForearm: [-0.14, 0, 0],
      leftThigh: [0, 0, 0.05],
      rightThigh: [0, 0, -0.05],
      ...buildColabOneHandRelaxedJoints("left"),
      ...buildColabOneHandRelaxedJoints("right"),
    },
    camera: defaultColabOnePose3DCamera(bodyType),
  };
}

export function buildColabOneHandRelaxedJoints(
  side: ColabOnePose3DHandSide,
): Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>> {
  const sign = side === "left" ? -1 : 1;
  const p = side === "left" ? "left" : "right";
  const result: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>> = {
    [`${p}Thumb1`]: [0.1, sign * 0.22, sign * 0.18],
    [`${p}Thumb2`]: [0, 0, sign * 0.16],
    [`${p}Thumb3`]: [0, 0, sign * 0.14],
    [`${p}Index1`]: [-0.04, 0, sign * 0.18],
    [`${p}Index2`]: [0, 0, sign * 0.24],
    [`${p}Index3`]: [0, 0, sign * 0.16],
    [`${p}Middle1`]: [0, 0, sign * 0.24],
    [`${p}Middle2`]: [0, 0, sign * 0.3],
    [`${p}Middle3`]: [0, 0, sign * 0.2],
    [`${p}Ring1`]: [0.04, 0, sign * 0.3],
    [`${p}Ring2`]: [0, 0, sign * 0.36],
    [`${p}Ring3`]: [0, 0, sign * 0.24],
    [`${p}Pinky1`]: [0.09, 0, sign * 0.36],
    [`${p}Pinky2`]: [0, 0, sign * 0.42],
    [`${p}Pinky3`]: [0, 0, sign * 0.28],
  };
  return result;
}

export function cloneColabOnePose3DState(state: ColabOnePose3DState): ColabOnePose3DState {
  const joints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>> = {};
  for (const key of COLABONE_POSE_3D_JOINT_IDS) {
    const val = state.joints[key];
    if (val) {
      joints[key] = [val[0], val[1], val[2]];
    }
  }
  return {
    version: 1,
    bodyType: state.bodyType,
    rootPosition: [state.rootPosition[0], state.rootPosition[1], state.rootPosition[2]],
    joints,
    camera: {
      azimuth: state.camera.azimuth,
      polar: state.camera.polar,
      distance: state.camera.distance,
      target: [state.camera.target[0], state.camera.target[1], state.camera.target[2]],
      fov: state.camera.fov,
    },
    ...(state.presetId ? { presetId: state.presetId } : {}),
  };
}

export function normalizeColabOnePose3DState(raw: unknown): ColabOnePose3DState {
  if (!raw || typeof raw !== "object") {
    return createDefaultColabOnePose3DState("female");
  }
  const obj = raw as Record<string, unknown>;
  const bodyType = normalizeColabOnePose3DBodyType(obj.bodyType);
  const defCam = defaultColabOnePose3DCamera(bodyType);
  const rawPos = Array.isArray(obj.rootPosition) ? obj.rootPosition : [0, 0, 0];
  const rootPosition: ColabOnePose3DVec3 = [
    roundRad(clampNum(Number(rawPos[0] ?? 0), -1.2, 1.2)),
    roundRad(clampNum(Number(rawPos[1] ?? 0), -1.0, 1.2)),
    roundRad(clampNum(Number(rawPos[2] ?? 0), -1.2, 1.2)),
  ];
  const joints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>> = {};
  if (obj.joints && typeof obj.joints === "object") {
    for (const [k, v] of Object.entries(obj.joints as Record<string, unknown>)) {
      if (!isColabOnePose3DJointId(k) || !Array.isArray(v) || v.length < 3) continue;
      const clamped = clampColabOneJointRotation(k, [
        Number(v[0] ?? 0),
        Number(v[1] ?? 0),
        Number(v[2] ?? 0),
      ]);
      if (
        Math.abs(clamped[0]) >= 0.001 ||
        Math.abs(clamped[1]) >= 0.001 ||
        Math.abs(clamped[2]) >= 0.001
      ) {
        joints[k] = clamped;
      }
    }
  }
  const rawCam = obj.camera && typeof obj.camera === "object" ? (obj.camera as Record<string, unknown>) : {};
  const rawTarget = Array.isArray(rawCam.target) ? rawCam.target : defCam.target;
  const camera: ColabOnePose3DCameraState = {
    azimuth: roundRad(clampNum(Number(rawCam.azimuth ?? defCam.azimuth), -Math.PI * 2, Math.PI * 2, defCam.azimuth)),
    polar: roundRad(clampNum(Number(rawCam.polar ?? defCam.polar), 0.15, Math.PI - 0.15, defCam.polar)),
    distance: roundRad(clampNum(Number(rawCam.distance ?? defCam.distance), 0.28, 7.5, defCam.distance)),
    target: [
      roundRad(clampNum(Number(rawTarget[0] ?? defCam.target[0]), -2, 2, defCam.target[0])),
      roundRad(clampNum(Number(rawTarget[1] ?? defCam.target[1]), 0.05, 2.4, defCam.target[1])),
      roundRad(clampNum(Number(rawTarget[2] ?? defCam.target[2]), -2, 2, defCam.target[2])),
    ],
    fov: roundRad(clampNum(Number(rawCam.fov ?? defCam.fov), 20, 60, defCam.fov)),
  };
  const presetId = typeof obj.presetId === "string" && obj.presetId.trim() ? obj.presetId.trim().slice(0, 48) : undefined;
  return {
    version: 1,
    bodyType,
    rootPosition,
    joints,
    camera,
    ...(presetId ? { presetId } : {}),
  };
}

export function compactColabOnePose3DState(state: ColabOnePose3DState): ColabOnePose3DState {
  return normalizeColabOnePose3DState(state);
}

export function getColabOneMirrorJointId(jointId: ColabOnePose3DJointId): ColabOnePose3DJointId {
  if (jointId.startsWith("left")) {
    const candidate = `right${jointId.slice(4)}`;
    if (isColabOnePose3DJointId(candidate)) return candidate;
  } else if (jointId.startsWith("right")) {
    const candidate = `left${jointId.slice(5)}`;
    if (isColabOnePose3DJointId(candidate)) return candidate;
  }
  return jointId;
}

export function mirrorColabOnePose3DState(state: ColabOnePose3DState): ColabOnePose3DState {
  const nextJoints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>> = {};
  for (const key of COLABONE_POSE_3D_JOINT_IDS) {
    const src = state.joints[key];
    if (!src) continue;
    const mirrorId = getColabOneMirrorJointId(key);
    const mirrored = clampColabOneJointRotation(mirrorId, [src[0], -src[1], -src[2]]);
    if (
      Math.abs(mirrored[0]) >= 0.001 ||
      Math.abs(mirrored[1]) >= 0.001 ||
      Math.abs(mirrored[2]) >= 0.001
    ) {
      nextJoints[mirrorId] = mirrored;
    }
  }
  return {
    version: 1,
    bodyType: state.bodyType,
    rootPosition: [roundRad(-state.rootPosition[0]), roundRad(state.rootPosition[1]), roundRad(state.rootPosition[2])],
    joints: nextJoints,
    camera: {
      azimuth: roundRad(-state.camera.azimuth),
      polar: roundRad(state.camera.polar),
      distance: roundRad(state.camera.distance),
      target: [roundRad(-state.camera.target[0]), roundRad(state.camera.target[1]), roundRad(state.camera.target[2])],
      fov: roundRad(state.camera.fov),
    },
    ...(state.presetId ? { presetId: state.presetId } : {}),
  };
}

export function getColabOneFingerJointIds(
  side: ColabOnePose3DHandSide,
  finger: ColabOnePose3DFingerName,
): [ColabOnePose3DJointId, ColabOnePose3DJointId, ColabOnePose3DJointId] {
  const cap = finger.charAt(0).toUpperCase() + finger.slice(1);
  return [
    `${side}${cap}1` as ColabOnePose3DJointId,
    `${side}${cap}2` as ColabOnePose3DJointId,
    `${side}${cap}3` as ColabOnePose3DJointId,
  ];
}

/**
 * Set a natural physiological curl (0 = straight open, 1 = fully curled into palm)
 * for one finger on the specified hand.
 */
export function setColabOneHandFingerCurl(
  state: ColabOnePose3DState,
  side: ColabOnePose3DHandSide,
  finger: ColabOnePose3DFingerName,
  curl01: number,
): ColabOnePose3DState {
  const c = clampNum(curl01, 0, 1);
  const next = cloneColabOnePose3DState(state);
  const sign = side === "left" ? -1 : 1;
  const [j1, j2, j3] = getColabOneFingerJointIds(side, finger);
  const cur1 = next.joints[j1] ?? [0, 0, 0];
  if (finger === "thumb") {
    next.joints[j1] = clampColabOneJointRotation(j1, [
      cur1[0],
      sign * (0.12 + c * 0.65),
      sign * (c * 0.85),
    ]);
    next.joints[j2] = clampColabOneJointRotation(j2, [0, 0, sign * (c * 1.05)]);
    next.joints[j3] = clampColabOneJointRotation(j3, [0, 0, sign * (c * 1.1)]);
  } else {
    next.joints[j1] = clampColabOneJointRotation(j1, [cur1[0], cur1[1], sign * (c * 1.48)]);
    next.joints[j2] = clampColabOneJointRotation(j2, [0, 0, sign * (c * 1.75)]);
    next.joints[j3] = clampColabOneJointRotation(j3, [0, 0, sign * (c * 1.25)]);
  }
  return next;
}

export function getColabOneHandFingerCurl(
  state: ColabOnePose3DState,
  side: ColabOnePose3DHandSide,
  finger: ColabOnePose3DFingerName,
): number {
  const sign = side === "left" ? -1 : 1;
  const [j1, j2] = getColabOneFingerJointIds(side, finger);
  const r1 = state.joints[j1]?.[2] ?? 0;
  const r2 = state.joints[j2]?.[2] ?? 0;
  if (finger === "thumb") {
    return clampNum(((r1 * sign) / 0.85 + (r2 * sign) / 1.05) / 2, 0, 1);
  }
  return clampNum(((r1 * sign) / 1.48 + (r2 * sign) / 1.75) / 2, 0, 1);
}

/**
 * Set finger spread (-0.3 = pressed together, 0 = neutral, 1 = wide fan) for the 4 main fingers.
 */
export function setColabOneHandSpread(
  state: ColabOnePose3DState,
  side: ColabOnePose3DHandSide,
  spread: number,
): ColabOnePose3DState {
  const s = clampNum(spread, -0.35, 1);
  const next = cloneColabOnePose3DState(state);
  const factors: Array<[ColabOnePose3DFingerName, number]> = [
    ["index", -0.32],
    ["middle", -0.06],
    ["ring", 0.14],
    ["pinky", 0.36],
  ];
  for (const [finger, mult] of factors) {
    const [j1] = getColabOneFingerJointIds(side, finger);
    const cur = next.joints[j1] ?? [0, 0, 0];
    next.joints[j1] = clampColabOneJointRotation(j1, [s * mult, cur[1], cur[2]]);
  }
  return next;
}

export function getColabOneHandSpread(
  state: ColabOnePose3DState,
  side: ColabOnePose3DHandSide,
): number {
  const [idx1] = getColabOneFingerJointIds(side, "index");
  const [pnk1] = getColabOneFingerJointIds(side, "pinky");
  const ix = state.joints[idx1]?.[0] ?? 0;
  const px = state.joints[pnk1]?.[0] ?? 0;
  return clampNum((px - ix) / 0.68, -0.35, 1);
}

/**
 * Apply left-authored hand finger joints onto left, right (auto-mirrored), or both hands.
 */
export function applyColabOneHandGestureJoints(
  state: ColabOnePose3DState,
  targetSide: ColabOnePose3DHandSide | "both",
  leftJoints: Partial<Record<ColabOnePose3DJointId, ColabOnePose3DVec3>>,
): ColabOnePose3DState {
  const next = cloneColabOnePose3DState(state);
  const applySide = (side: ColabOnePose3DHandSide) => {
    for (const jointId of COLABONE_POSE_3D_JOINT_IDS) {
      const meta = COLABONE_POSE_3D_JOINT_META[jointId];
      if (!meta.isFinger || meta.side !== side) continue;
      delete next.joints[jointId];
    }
    for (const [leftKey, rawRot] of Object.entries(leftJoints)) {
      if (!rawRot || !isColabOnePose3DJointId(leftKey)) continue;
      if (side === "left") {
        next.joints[leftKey] = clampColabOneJointRotation(leftKey, rawRot);
      } else {
        const rightKey = getColabOneMirrorJointId(leftKey);
        next.joints[rightKey] = clampColabOneJointRotation(rightKey, [
          rawRot[0],
          -rawRot[1],
          -rawRot[2],
        ]);
      }
    }
  };
  if (targetSide === "left" || targetSide === "both") applySide("left");
  if (targetSide === "right" || targetSide === "both") applySide("right");
  return next;
}

function rotateVecByEulerXYZ(v: ColabOnePose3DVec3, e: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  let [x, y, z] = v;
  // Intrinsic XYZ = R_x * R_y * R_z applied to column vector: first R_z, then R_y, then R_x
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

/**
 * Infer fashion lookbook view ("front" | "side" | "back" | "detail") from 3D mannequin torso orientation
 * relative to the active camera direction and framing distance.
 */
export function inferColabOnePose3DView(state: ColabOnePose3DState): ColabOnePose3DView {
  const props = COLABONE_POSE_3D_BODY_PROPORTIONS[state.bodyType];
  // Check close-up framing first: camera distance smaller than ~1.18x body height indicates upper/detail shot.
  if (state.camera.distance < props.height * 1.18) {
    return "detail";
  }

  // Compute chest world forward vector starting from local +Z rotated through chest -> spine -> hips.
  let fwd: ColabOnePose3DVec3 = [0, 0, 1];
  const chain: ColabOnePose3DJointId[] = ["chest", "spine", "hips"];
  for (const id of chain) {
    const r = state.joints[id];
    if (r) fwd = rotateVecByEulerXYZ(fwd, r);
  }
  const fLen = Math.hypot(fwd[0], fwd[2]);
  const fx = fLen > 1e-4 ? fwd[0] / fLen : 0;
  const fz = fLen > 1e-4 ? fwd[2] / fLen : 1;

  // Camera position offset direction from target on XZ plane:
  // x = sin(azimuth), z = cos(azimuth)
  const cx = Math.sin(state.camera.azimuth);
  const cz = Math.cos(state.camera.azimuth);
  const dot = fx * cx + fz * cz;

  if (dot <= -0.42) return "back";
  if (dot >= 0.48) return "front";
  return "side";
}
