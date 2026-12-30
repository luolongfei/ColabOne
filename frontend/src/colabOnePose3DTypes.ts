export type ColabOnePose3DBodyType = "female" | "male" | "child" | "toddler";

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
  fingerWidthScale: number;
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
    palmLength: 0.086,
    palmWidth: 0.073,
    palmThickness: 0.023,
    fingerScale: 0.83,
    fingerWidthScale: 0.9,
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
    palmLength: 0.096,
    palmWidth: 0.084,
    palmThickness: 0.027,
    fingerScale: 0.92,
    fingerWidthScale: 1.04,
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
    height: 1.28,
    hipHeight: 0.701,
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
    headRadiusX: 0.076,
    headRadiusY: 0.102,
    headRadiusZ: 0.088,
    upperArmLength: 0.205,
    forearmLength: 0.185,
    upperArmRadiusTop: 0.036,
    upperArmRadiusBottom: 0.031,
    forearmRadiusTop: 0.03,
    forearmRadiusBottom: 0.023,
    palmLength: 0.063,
    palmWidth: 0.056,
    palmThickness: 0.02,
    fingerScale: 0.54,
    fingerWidthScale: 0.72,
    hipJointOffsetX: 0.072,
    thighLength: 0.308,
    shinLength: 0.296,
    thighRadiusTop: 0.058,
    thighRadiusBottom: 0.043,
    shinRadiusTop: 0.042,
    shinRadiusBottom: 0.031,
    footLength: 0.125,
    footWidth: 0.062,
    footHeight: 0.052,
    toeLength: 0.052,
  },
  toddler: {
    height: 1.08,
    hipHeight: 0.54,
    pelvisWidth: 0.215,
    pelvisHeight: 0.102,
    pelvisDepth: 0.158,
    spineLength: 0.115,
    chestLength: 0.172,
    chestWidth: 0.218,
    chestDepth: 0.162,
    waistWidth: 0.205,
    waistDepth: 0.154,
    shoulderOffsetX: 0.044,
    clavicleLength: 0.076,
    neckLength: 0.054,
    headRadiusX: 0.079,
    headRadiusY: 0.102,
    headRadiusZ: 0.09,
    upperArmLength: 0.168,
    forearmLength: 0.152,
    upperArmRadiusTop: 0.035,
    upperArmRadiusBottom: 0.03,
    forearmRadiusTop: 0.029,
    forearmRadiusBottom: 0.023,
    palmLength: 0.053,
    palmWidth: 0.048,
    palmThickness: 0.019,
    fingerScale: 0.43,
    fingerWidthScale: 0.62,
    hipJointOffsetX: 0.065,
    thighLength: 0.232,
    shinLength: 0.222,
    thighRadiusTop: 0.052,
    thighRadiusBottom: 0.04,
    shinRadiusTop: 0.039,
    shinRadiusBottom: 0.029,
    footLength: 0.108,
    footWidth: 0.056,
    footHeight: 0.046,
    toeLength: 0.044,
  },
};

export interface ColabOnePose3DFingerGeometrySpec {
  name: "Index" | "Middle" | "Ring" | "Pinky";
  zPosFactor: number;
  yPosFactor: number;
  lengths: readonly [number, number, number];
  radii: readonly [number, number, number, number];
}

export interface ColabOnePose3DThumbGeometrySpec {
  xPosFactor: number;
  yPosFactor: number;
  zPosFactor: number;
  mountRot: readonly [number, number, number];
  lengths: readonly [number, number, number];
  radii: readonly [number, number, number, number];
}

/**
 * Shared 5-finger geometry table consumed by both ColabOnePose3DRig and headless grounding math
 * so analytical ground contact matches the rendered Three.js skeleton across all 15 finger bones.
 */
export const COLABONE_POSE_3D_FINGER_SPECS: readonly ColabOnePose3DFingerGeometrySpec[] = [
  {
    name: "Index",
    zPosFactor: 0.36,
    yPosFactor: -0.98,
    lengths: [0.036, 0.023, 0.017],
    radii: [0.0086, 0.0074, 0.0064, 0.005],
  },
  {
    name: "Middle",
    zPosFactor: 0.12,
    yPosFactor: -1.02,
    lengths: [0.04, 0.026, 0.018],
    radii: [0.009, 0.0078, 0.0066, 0.0052],
  },
  {
    name: "Ring",
    zPosFactor: -0.12,
    yPosFactor: -0.99,
    lengths: [0.036, 0.024, 0.017],
    radii: [0.0084, 0.0072, 0.0062, 0.0049],
  },
  {
    name: "Pinky",
    zPosFactor: -0.35,
    yPosFactor: -0.92,
    lengths: [0.028, 0.019, 0.015],
    radii: [0.0074, 0.0063, 0.0054, 0.0043],
  },
];

export const COLABONE_POSE_3D_THUMB_SPEC: ColabOnePose3DThumbGeometrySpec = {
  xPosFactor: -0.26,
  yPosFactor: -0.34,
  zPosFactor: 0.44,
  mountRot: [-0.38, -0.46, -0.14],
  lengths: [0.032, 0.025, 0.02],
  radii: [0.0112, 0.0094, 0.008, 0.0064],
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
  if (s === "male" || s === "child" || s === "toddler") return s;
  return "female";
}

export function isColabOnePediatricAudience(audience?: string | null): boolean {
  const key = String(audience || "").trim().toLowerCase();
  return key === "kids_toddler" || key === "kids_young" || key === "kids_older";
}

export function isColabOnePediatricPose3DBodyType(bodyType?: string | null): boolean {
  const key = String(bodyType || "").trim().toLowerCase();
  return key === "child" || key === "toddler";
}

export function resolveColabOnePose3DBodyTypeForAudience(
  audience?: string | null,
): ColabOnePose3DBodyType {
  const key = String(audience || "").trim().toLowerCase();
  if (key === "kids_toddler" || key === "kids_young") return "toddler";
  if (key === "kids_older" || key === "kids_teen") return "child";
  if (key === "adult_male") return "male";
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
    distance: roundRad(clampNum(Number(rawCam.distance ?? defCam.distance), 0.28, 9.0, defCam.distance)),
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
 * Convert a live viewport camera into the viewport-independent effective camera captured
 * at `targetAspect`. When the live stage is narrower than the export frame (`viewAspect < targetAspect`),
 * the cropped export narrows vertical FOV by `heightFraction = viewAspect / targetAspect`; if that falls
 * below the canonical 20-degree minimum FOV clamp, fold the remaining magnification into `distance` so
 * saved `poseData.camera`, `poseSummary`, `inferColabOnePose3DView`, and offscreen re-renders match 1:1.
 */
export function normalizeColabOnePose3DExportCamera(
  camera: ColabOnePose3DCameraState,
  viewAspect: number,
  targetAspect: number,
): ColabOnePose3DCameraState {
  const baseFov = clampNum(camera.fov || 34, 20, 60, 34);
  const baseDistance = clampNum(camera.distance || 3.1, 0.28, 9.0, 3.1);
  const out: ColabOnePose3DCameraState = {
    azimuth: roundRad(camera.azimuth),
    polar: roundRad(camera.polar),
    distance: roundRad(baseDistance),
    target: [roundRad(camera.target[0]), roundRad(camera.target[1]), roundRad(camera.target[2])],
    fov: roundRad(baseFov),
  };
  if (
    !Number.isFinite(viewAspect) ||
    !Number.isFinite(targetAspect) ||
    viewAspect <= 0 ||
    targetAspect <= 0
  ) {
    return out;
  }
  const heightFraction = Math.min(1, viewAspect / targetAspect);
  if (heightFraction >= 0.9999) {
    return out;
  }
  const targetTanHalfV = Math.tan((baseFov * Math.PI) / 360) * heightFraction;
  const rawExportFov = (2 * Math.atan(targetTanHalfV) * 180) / Math.PI;
  const clampedFov = clampNum(rawExportFov, 20, 60, 20);
  const clampedTanHalfV = Math.tan((clampedFov * Math.PI) / 360);
  const residualScale =
    clampedTanHalfV > 1e-4 ? targetTanHalfV / clampedTanHalfV : 1;
  out.fov = roundRad(clampedFov);
  out.distance = roundRad(clampNum(baseDistance * residualScale, 0.28, 9.0, baseDistance));
  return out;
}

/**
 * Infer fashion lookbook view ("front" | "side" | "back" | "detail") from 3D mannequin torso orientation
 * relative to the active camera direction and FOV-normalized framing distance.
 */
export function inferColabOnePose3DView(state: ColabOnePose3DState): ColabOnePose3DView {
  const props = COLABONE_POSE_3D_BODY_PROPORTIONS[state.bodyType];
  // Normalize camera distance by vertical FOV so narrow-FOV telephoto/mobile-cropped shots
  // trigger close-up detail detection identically to describeColabOnePose3DState().
  const tanHalfV = Math.tan(((state.camera.fov || 34) * Math.PI) / 360);
  const defaultTanHalfV = Math.tan((34 * Math.PI) / 360);
  const effDist = state.camera.distance * (tanHalfV / Math.max(defaultTanHalfV, 1e-4));
  // Check close-up framing first: effective distance smaller than ~1.18x body height indicates upper/detail shot.
  if (effDist < props.height * 1.18) {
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

type Pose3DMat3 = [
  number, number, number,
  number, number, number,
  number, number, number,
];

function mat3FromEulerXYZ(e?: ColabOnePose3DVec3): Pose3DMat3 {
  if (!e || (e[0] === 0 && e[1] === 0 && e[2] === 0)) {
    return [1, 0, 0, 0, 1, 0, 0, 0, 1];
  }
  const c0 = rotateVecByEulerXYZ([1, 0, 0], e);
  const c1 = rotateVecByEulerXYZ([0, 1, 0], e);
  const c2 = rotateVecByEulerXYZ([0, 0, 1], e);
  return [
    c0[0], c1[0], c2[0],
    c0[1], c1[1], c2[1],
    c0[2], c1[2], c2[2],
  ];
}

function mat3Mul(a: Pose3DMat3, b: Pose3DMat3): Pose3DMat3 {
  return [
    a[0] * b[0] + a[1] * b[3] + a[2] * b[6],
    a[0] * b[1] + a[1] * b[4] + a[2] * b[7],
    a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
    a[3] * b[0] + a[4] * b[3] + a[5] * b[6],
    a[3] * b[1] + a[4] * b[4] + a[5] * b[7],
    a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
    a[6] * b[0] + a[7] * b[3] + a[8] * b[6],
    a[6] * b[1] + a[7] * b[4] + a[8] * b[7],
    a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
  ];
}

function mat3MulVec(m: Pose3DMat3, v: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  return [
    m[0] * v[0] + m[1] * v[1] + m[2] * v[2],
    m[3] * v[0] + m[4] * v[1] + m[5] * v[2],
    m[6] * v[0] + m[7] * v[1] + m[8] * v[2],
  ];
}

function vecAdd(a: ColabOnePose3DVec3, b: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  return [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
}

function vecSub(a: ColabOnePose3DVec3, b: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function vecDot(a: ColabOnePose3DVec3, b: ColabOnePose3DVec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function vecCross(a: ColabOnePose3DVec3, b: ColabOnePose3DVec3): ColabOnePose3DVec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function vecLen(v: ColabOnePose3DVec3): number {
  return Math.hypot(v[0], v[1], v[2]);
}

function vecNorm(v: ColabOnePose3DVec3, fallback: ColabOnePose3DVec3 = [0, 1, 0]): ColabOnePose3DVec3 {
  const l = vecLen(v);
  if (l < 1e-6) return fallback;
  return [v[0] / l, v[1] / l, v[2] / l];
}

function vecAngleDeg(a: ColabOnePose3DVec3, b: ColabOnePose3DVec3): number {
  const d = clampNum(vecDot(vecNorm(a), vecNorm(b)), -1, 1, 1);
  return (Math.acos(d) * 180) / Math.PI;
}

function roundTo5(deg: number): number {
  return Math.round(deg / 5) * 5;
}

function withIndefiniteArticle(phrase: string): string {
  const trimmed = phrase.trim();
  if (!trimmed) return "";
  const article = /^[aeiou]|^ok\b/i.test(trimmed) ? "an" : "a";
  return `${article} ${trimmed}`;
}

function describeHandGesture(
  state: ColabOnePose3DState,
  side: ColabOnePose3DHandSide,
  isHandLowered: boolean,
): string {
  const thumb = getColabOneHandFingerCurl(state, side, "thumb");
  const index = getColabOneHandFingerCurl(state, side, "index");
  const middle = getColabOneHandFingerCurl(state, side, "middle");
  const ring = getColabOneHandFingerCurl(state, side, "ring");
  const pinky = getColabOneHandFingerCurl(state, side, "pinky");
  const spread = getColabOneHandSpread(state, side);

  const ext = (c: number) => c < 0.34;
  const curled = (c: number) => c > 0.52;
  const allExt = ext(thumb) && ext(index) && ext(middle) && ext(ring) && ext(pinky);
  const allFourCurled = curled(index) && curled(middle) && curled(ring) && curled(pinky);

  // Finger-heart pinch: thumb & index moderately bent to meet while middle/ring/pinky are tightly curled.
  if (
    thumb >= 0.42 &&
    thumb <= 0.88 &&
    index >= 0.42 &&
    index <= 0.78 &&
    middle > 0.75 &&
    ring > 0.75 &&
    pinky > 0.75
  ) {
    return "finger-heart pinch gesture with thumb and index fingertip meeting and remaining fingers curled";
  }
  if (allFourCurled && !ext(thumb)) {
    return "closed fist";
  }
  if (allFourCurled && ext(thumb)) {
    return "thumbs-up gesture with thumb extended and four fingers curled";
  }
  if (ext(index) && ext(middle) && curled(ring) && curled(pinky)) {
    return "peace/V-sign gesture with index and middle fingers extended and remaining fingers curled";
  }
  if (ext(index) && curled(middle) && curled(ring) && curled(pinky)) {
    return "pointing gesture with index finger extended and other fingers curled";
  }
  if (ext(thumb) && ext(pinky) && curled(index) && curled(middle) && curled(ring)) {
    return "shaka/call-me gesture with thumb and pinky extended";
  }
  if (ext(index) && ext(pinky) && thumb > 0.45 && middle > 0.5 && ring < 0.72) {
    return "graceful orchid hand gesture with index and pinky extended and thumb curving toward middle finger";
  }
  if (ext(index) && ext(pinky) && curled(middle) && curled(ring)) {
    return "rock-on gesture with index and pinky fingers extended";
  }
  if (curled(index) && thumb > 0.34 && ext(middle) && ext(ring) && ext(pinky)) {
    return isHandLowered
      ? "delicate thumb-and-index pinch gesture with remaining three fingers softly extended"
      : "OK gesture with thumb and index finger touching and three fingers extended";
  }
  if (ext(thumb) && ext(index) && ext(middle) && ring >= 0.34 && ring <= 0.65 && pinky >= 0.4 && pinky <= 0.72) {
    return "delicate open hand with index and middle fingers softly extended and ring and pinky lightly tucked";
  }
  if (allExt && spread > 0.32) {
    return "open hand with five fingers spread wide apart";
  }
  if (allExt && Math.max(thumb, index, middle, ring, pinky) < 0.16) {
    return "flat open hand with fingers extended straight";
  }
  if (allExt) {
    return "relaxed open hand with fingers softly curved";
  }

  const fingerEntries: Array<[string, number]> = [
    ["thumb", thumb],
    ["index", index],
    ["middle", middle],
    ["ring", ring],
    ["pinky", pinky],
  ];
  const extNames = fingerEntries.filter(([, c]) => ext(c)).map(([n]) => n);
  const curledNames = fingerEntries.filter(([, c]) => curled(c)).map(([n]) => n);
  if (extNames.length > 0 && curledNames.length > 0) {
    return `custom finger pose (${extNames.join(", ")} extended; ${curledNames.join(", ")} curled)`;
  }
  if (curledNames.length >= 4) {
    return "closed fist";
  }
  return "relaxed open hand with softly curled fingers";
}

export const COLABONE_POSE_3D_SUMMARY_MAX_CHARS = 800;

/**
 * Deterministically compile a concise, anatomically grounded English visual description of a 3D
 * mannequin pose (framing, camera angle, torso facing, legs/split/stance/elevation, arm placement,
 * elbow bend, finger gestures, and head gaze) directly from the 51-joint state without WebGL.
 */
export function describeColabOnePose3DState(
  rawState: ColabOnePose3DState,
  targetAspect = 0.75,
): string {
  const state = normalizeColabOnePose3DState(rawState);
  const p = COLABONE_POSE_3D_BODY_PROPORTIONS[state.bodyType];
  const heightScale = p.height / 1.68;

  // Forward kinematics matching ColabOnePose3DRig's exact hierarchy and offsets.
  const hipsPos: ColabOnePose3DVec3 = [
    state.rootPosition[0],
    p.hipHeight + state.rootPosition[1],
    state.rootPosition[2],
  ];
  const hipsRot = mat3FromEulerXYZ(state.joints.hips);

  const spinePos = vecAdd(hipsPos, mat3MulVec(hipsRot, [0, p.pelvisHeight * 0.42, 0]));
  const spineRot = mat3Mul(hipsRot, mat3FromEulerXYZ(state.joints.spine));

  const chestPos = vecAdd(spinePos, mat3MulVec(spineRot, [0, p.spineLength, 0]));
  const chestRot = mat3Mul(spineRot, mat3FromEulerXYZ(state.joints.chest));
  const chestCenter = vecAdd(chestPos, mat3MulVec(chestRot, [0, p.chestLength * 0.5, 0]));

  const neckPos = vecAdd(chestPos, mat3MulVec(chestRot, [0, p.chestLength * 0.98, 0]));
  const neckRot = mat3Mul(chestRot, mat3FromEulerXYZ(state.joints.neck));

  const headPos = vecAdd(neckPos, mat3MulVec(neckRot, [0, p.neckLength, 0]));
  const headRot = mat3Mul(neckRot, mat3FromEulerXYZ(state.joints.head));
  const headCrown = vecAdd(headPos, mat3MulVec(headRot, [0, p.headRadiusY * 1.9, 0]));

  const solveArm = (side: ColabOnePose3DHandSide) => {
    const sx = side === "left" ? 1 : -1;
    const shId: ColabOnePose3DJointId = side === "left" ? "leftShoulder" : "rightShoulder";
    const uaId: ColabOnePose3DJointId = side === "left" ? "leftUpperArm" : "rightUpperArm";
    const faId: ColabOnePose3DJointId = side === "left" ? "leftForearm" : "rightForearm";
    const haId: ColabOnePose3DJointId = side === "left" ? "leftHand" : "rightHand";

    const shPos = vecAdd(chestPos, mat3MulVec(chestRot, [sx * p.shoulderOffsetX, p.chestLength * 0.87, 0]));
    const shRot = mat3Mul(chestRot, mat3FromEulerXYZ(state.joints[shId]));
    const uaPos = vecAdd(shPos, mat3MulVec(shRot, [sx * p.clavicleLength, -0.015, 0]));
    const uaRot = mat3Mul(shRot, mat3FromEulerXYZ(state.joints[uaId]));
    const faPos = vecAdd(uaPos, mat3MulVec(uaRot, [0, -p.upperArmLength, 0]));
    const faRot = mat3Mul(uaRot, mat3FromEulerXYZ(state.joints[faId]));
    const haPos = vecAdd(faPos, mat3MulVec(faRot, [0, -p.forearmLength, 0]));
    const haRot = mat3Mul(faRot, mat3FromEulerXYZ(state.joints[haId]));
    const palmTip = vecAdd(haPos, mat3MulVec(haRot, [0, -p.palmLength, 0]));
    return { uaPos, faPos, haPos, palmTip, haRot };
  };

  const solveLeg = (side: ColabOnePose3DHandSide) => {
    const sx = side === "left" ? 1 : -1;
    const thId: ColabOnePose3DJointId = side === "left" ? "leftThigh" : "rightThigh";
    const shId: ColabOnePose3DJointId = side === "left" ? "leftShin" : "rightShin";
    const ftId: ColabOnePose3DJointId = side === "left" ? "leftFoot" : "rightFoot";
    const toId: ColabOnePose3DJointId = side === "left" ? "leftToe" : "rightToe";

    const thPos = vecAdd(hipsPos, mat3MulVec(hipsRot, [sx * p.hipJointOffsetX, -p.pelvisHeight * 0.44, 0]));
    const thRot = mat3Mul(hipsRot, mat3FromEulerXYZ(state.joints[thId]));
    const knPos = vecAdd(thPos, mat3MulVec(thRot, [0, -p.thighLength, 0]));
    const knRot = mat3Mul(thRot, mat3FromEulerXYZ(state.joints[shId]));
    const ftPos = vecAdd(knPos, mat3MulVec(knRot, [0, -p.shinLength, 0]));
    const ftRot = mat3Mul(knRot, mat3FromEulerXYZ(state.joints[ftId]));
    const solePos = vecAdd(ftPos, mat3MulVec(ftRot, [0, -p.footHeight * 0.9, p.footLength * 0.3]));
    const toeBase = vecAdd(ftPos, mat3MulVec(ftRot, [0, -p.footHeight * 0.66, p.footLength * 0.78]));
    const toeRot = mat3Mul(ftRot, mat3FromEulerXYZ(state.joints[toId]));
    const toeTipPos = vecAdd(toeBase, mat3MulVec(toeRot, [0, -p.footHeight * 0.22, p.toeLength * 0.86]));
    return { thPos, knPos, ftPos, solePos, toeTipPos };
  };

  const leftArm = solveArm("left");
  const rightArm = solveArm("right");
  const leftLeg = solveLeg("left");
  const rightLeg = solveLeg("right");

  // Camera vectors & framing
  const cam = state.camera;
  const sinP = Math.sin(cam.polar);
  const toCam = vecNorm(
    [sinP * Math.sin(cam.azimuth), Math.cos(cam.polar), sinP * Math.cos(cam.azimuth)],
    [0, 0, 1],
  );
  const camPos = vecAdd(cam.target, [
    toCam[0] * cam.distance,
    toCam[1] * cam.distance,
    toCam[2] * cam.distance,
  ]);
  const camRight = vecNorm(vecCross([0, 1, 0], toCam), [1, 0, 0]);
  const camUp = vecNorm(vecCross(toCam, camRight), [0, 1, 0]);
  const camLook = vecNorm(vecSub(cam.target, camPos), [0, 0, -1]);

  let camElevation = "eye-level";
  if (cam.polar < 1.05) camElevation = "high-angle";
  else if (cam.polar < 1.32) camElevation = "slightly high-angle";
  else if (cam.polar > 1.82) camElevation = "low-angle";
  else if (cam.polar > 1.62) camElevation = "slightly low-angle";

  // Project head and lower limbs vertically (ny) independently from horizontal spread (nx)
  // so wide horizontal splits never get falsely demoted to knee-up framing, and normalize
  // distance by FOV so zoomed/narrow-FOV lenses still detect close-up / three-quarter crops.
  const tanHalfV = Math.tan(((cam.fov || 34) * Math.PI) / 360);
  const defaultTanHalfV = Math.tan((34 * Math.PI) / 360);
  const effDist = cam.distance * (tanHalfV / Math.max(defaultTanHalfV, 1e-4));
  const aspect = Number.isFinite(targetAspect) && targetAspect > 0.2 ? targetAspect : 0.75;
  const tanHalfH = tanHalfV * aspect;
  const isVerticallyInFrame = (pt: ColabOnePose3DVec3): boolean => {
    const rel = vecSub(pt, camPos);
    const depth = vecDot(rel, camLook);
    if (depth <= 0.1) return false;
    const ny = Math.abs(vecDot(rel, camUp)) / (depth * tanHalfV);
    return ny <= 1.18;
  };
  const isFullyInFrame = (pt: ColabOnePose3DVec3): boolean => {
    const rel = vecSub(pt, camPos);
    const depth = vecDot(rel, camLook);
    if (depth <= 0.1) return false;
    const ny = Math.abs(vecDot(rel, camUp)) / (depth * tanHalfV);
    const nx = Math.abs(vecDot(rel, camRight)) / (depth * tanHalfH);
    return ny <= 1.18 && nx <= 1.35;
  };

  let framing = "full-body";
  const feetInV =
    isVerticallyInFrame(leftLeg.solePos) ||
    isVerticallyInFrame(rightLeg.solePos) ||
    isVerticallyInFrame(leftLeg.toeTipPos) ||
    isVerticallyInFrame(rightLeg.toeTipPos);
  const kneesInV = isVerticallyInFrame(leftLeg.knPos) || isVerticallyInFrame(rightLeg.knPos);
  const headInV = isVerticallyInFrame(headCrown) || isVerticallyInFrame(headPos);
  const headInFull = isFullyInFrame(headCrown) || isFullyInFrame(headPos);
  if (effDist < p.height * 0.62) {
    framing = "close-up";
  } else if (!headInV && feetInV) {
    framing = "lower-body";
  } else if (effDist < p.height * 1.12 || (!kneesInV && headInFull)) {
    framing = "medium close-up upper-body";
  } else if ((effDist <= p.height * 1.48 || !feetInV) && kneesInV && headInV) {
    framing = "three-quarter knee-up";
  }

  // Torso facing & lean (robust even when bowing deeply forward past 90 degrees!)
  const torsoFwd = mat3MulVec(chestRot, [0, 0, 1]);
  const torsoRight = mat3MulVec(chestRot, [1, 0, 0]);
  const torsoAxis = vecNorm(vecSub(chestCenter, hipsPos), [0, 1, 0]);
  const rawFwdXZLen = Math.hypot(torsoFwd[0], torsoFwd[2]);
  const fallbackHorizFwd = vecCross(torsoRight, [0, 1, 0]);
  const torsoFwdXZ =
    rawFwdXZLen < 0.35 || torsoAxis[1] < 0.35
      ? vecNorm([fallbackHorizFwd[0], 0, fallbackHorizFwd[2]], [0, 0, 1])
      : vecNorm([torsoFwd[0], 0, torsoFwd[2]], [0, 0, 1]);
  const toCamXZ = vecNorm([toCam[0], 0, toCam[2]], [0, 0, 1]);
  const camRightXZ = vecNorm([camRight[0], 0, camRight[2]], [1, 0, 0]);
  const bodyCamDot = vecDot(torsoFwdXZ, toCamXZ);
  const bodySideSign = vecDot(torsoFwdXZ, camRightXZ);

  let facingDesc: string;
  if (bodyCamDot >= 0.88) {
    facingDesc = "facing directly forward toward the camera";
  } else if (bodyCamDot >= 0.48) {
    facingDesc = `angled three-quarters toward the viewer's ${bodySideSign >= 0 ? "right" : "left"}`;
  } else if (bodyCamDot > -0.42) {
    facingDesc = `in side profile facing the viewer's ${bodySideSign >= 0 ? "right" : "left"}`;
  } else if (bodyCamDot > -0.85) {
    facingDesc = "turned in a rear three-quarter back view away from the camera";
  } else {
    facingDesc = "facing completely away from the camera in a rear back view";
  }

  // Torso lean (using atan2 against torsoAxis[1] so >90deg forward bow stays positive, plus body-local lateral tilt)
  const torsoPitchFwd = (Math.atan2(vecDot(torsoAxis, torsoFwdXZ), torsoAxis[1]) * 180) / Math.PI;
  const torsoTiltScreen = (Math.asin(clampNum(vecDot(torsoAxis, camRightXZ), -1, 1, 0)) * 180) / Math.PI;
  const torsoRightHoriz = vecNorm([torsoRight[0], 0, torsoRight[2]], [1, 0, 0]);
  const torsoTiltBody = (Math.asin(clampNum(vecDot(torsoAxis, torsoRightHoriz), -1, 1, 0)) * 180) / Math.PI;
  let torsoLean = "upright torso";
  if (torsoPitchFwd > 55) torsoLean = "torso bending deeply forward";
  else if (torsoPitchFwd > 20) torsoLean = "torso leaning noticeably forward";
  else if (torsoPitchFwd < -18) torsoLean = "torso arching backward";
  else if (Math.abs(torsoTiltScreen) > 16) {
    torsoLean = `torso tilting toward the viewer's ${torsoTiltScreen > 0 ? "right" : "left"}`;
  } else if (Math.abs(torsoTiltBody) > 16) {
    torsoLean = `torso tilting sideways to the model's ${torsoTiltBody > 0 ? "left" : "right"}`;
  }

  // Legs, stance, split, kneeling & elevation
  const pelvisRight = mat3MulVec(hipsRot, [1, 0, 0]);
  const pelvisFwd = mat3MulVec(hipsRot, [0, 0, 1]);
  const lThighDir = vecNorm(vecSub(leftLeg.knPos, leftLeg.thPos), [0, -1, 0]);
  const rThighDir = vecNorm(vecSub(rightLeg.knPos, rightLeg.thPos), [0, -1, 0]);
  const lShinDir = vecNorm(vecSub(leftLeg.ftPos, leftLeg.knPos), [0, -1, 0]);
  const rShinDir = vecNorm(vecSub(rightLeg.ftPos, rightLeg.knPos), [0, -1, 0]);

  const legSpreadDeg = vecAngleDeg(lThighDir, rThighDir);
  const lKneeBend = vecAngleDeg(lThighDir, lShinDir);
  const rKneeBend = vecAngleDeg(rThighDir, rShinDir);
  const lLiftDeg = vecAngleDeg(lThighDir, [0, -1, 0]);
  const rLiftDeg = vecAngleDeg(rThighDir, [0, -1, 0]);
  const lSideOut = vecDot(lThighDir, pelvisRight);
  const rSideOut = vecDot(rThighDir, [-pelvisRight[0], -pelvisRight[1], -pelvisRight[2]]);
  const lFwd = vecDot(lThighDir, pelvisFwd);
  const rFwd = vecDot(rThighDir, pelvisFwd);

  const minBodyY = Math.min(
    hipsPos[1] - p.pelvisHeight * 0.5,
    leftLeg.knPos[1],
    rightLeg.knPos[1],
    leftLeg.ftPos[1],
    rightLeg.ftPos[1],
    leftLeg.solePos[1],
    rightLeg.solePos[1],
    leftLeg.toeTipPos[1],
    rightLeg.toeTipPos[1],
  );
  const airborne = minBodyY > 0.16 * heightScale;
  const lKneeOnGround =
    !airborne && leftLeg.knPos[1] < 0.28 * heightScale && lKneeBend > 70 && lShinDir[1] > -0.45;
  const rKneeOnGround =
    !airborne && rightLeg.knPos[1] < 0.28 * heightScale && rKneeBend > 70 && rShinDir[1] > -0.45;
  let isSeatedPose = false;

  let legDesc = "";
  if (legSpreadDeg >= 100 && lSideOut > 0.52 && rSideOut > 0.52) {
    const spreadRound = roundTo5(legSpreadDeg);
    const kneeState =
      lKneeBend < 32 && rKneeBend < 32
        ? "with both legs held straight"
        : "with knees slightly bent";
    if (airborne) {
      legDesc =
        `dynamic mid-air horizontal straddle split jump suspended off the ground with both legs splayed far apart to opposite sides in a wide ~${spreadRound}-degree split (${kneeState})`;
    } else {
      legDesc =
        `full wide horizontal straddle split resting on the ground with both legs stretched far apart to opposite sides in a ~${spreadRound}-degree split (${kneeState})`;
    }
  } else if (
    legSpreadDeg >= 100 &&
    ((lFwd > 0.5 && rFwd < -0.4) || (rFwd > 0.5 && lFwd < -0.4))
  ) {
    const spreadRound = roundTo5(legSpreadDeg);
    legDesc =
      `${airborne ? "mid-air " : ""}wide front-to-back split (~${spreadRound} degrees) with one leg stretched far forward and the other extended straight behind`;
  } else if (lKneeOnGround && rKneeOnGround) {
    legDesc = "kneeling posture on both knees";
  } else if (lKneeOnGround || rKneeOnGround) {
    legDesc = `kneeling posture on the ${lKneeOnGround ? "left" : "right"} knee with the other leg bent forward`;
  } else if (lFwd > 0.45 && rFwd > 0.45 && lKneeBend > 50 && rKneeBend > 50) {
    const avgKneeY = (leftLeg.knPos[1] + rightLeg.knPos[1]) * 0.5;
    const isDeepSquat =
      Math.max(lKneeBend, rKneeBend) > 118 && hipsPos[1] < avgKneeY + 0.06 * heightScale;
    if (isDeepSquat) {
      legDesc = "low crouching or squatting posture with knees deeply bent";
    } else {
      isSeatedPose = true;
      legDesc = "seated posture with thighs angled forward and knees bent";
    }
  } else if (Math.max(lLiftDeg, rLiftDeg) >= 50) {
    const describeOneLeg = (
      name: string,
      liftDeg: number,
      sideOut: number,
      fwd: number,
      kneeBend: number,
    ): string => {
      if (liftDeg < 22 && kneeBend < 24) return `${name} planted straight downward`;
      const dir =
        sideOut > 0.55
          ? "outward to the side"
          : fwd > 0.45
            ? "forward"
            : fwd < -0.4
              ? "backward"
              : "outward";
      const heightTxt = liftDeg >= 78 ? "horizontally" : liftDeg >= 48 ? "high" : "moderately";
      const bendTxt =
        kneeBend > 70 ? " with knee sharply bent" : kneeBend > 30 ? " with knee bent" : " straight";
      return `${name} lifted ${heightTxt} ${dir}${bendTxt}`;
    };
    const lTxt = describeOneLeg("left leg", lLiftDeg, lSideOut, lFwd, lKneeBend);
    const rTxt = describeOneLeg("right leg", rLiftDeg, rSideOut, rFwd, rKneeBend);
    legDesc = `${airborne ? "mid-air dynamic pose: " : ""}${lTxt}, ${rTxt}`;
  } else if (airborne) {
    legDesc =
      lKneeBend > 45 || rKneeBend > 45
        ? "playful mid-air jump with feet lifted off the ground and knees bent"
        : "energetic mid-air jump with both feet lifted clear off the ground";
  } else if (legSpreadDeg >= 36) {
    if (lSideOut > 0.3 && rSideOut > 0.3) {
      legDesc = `wide straddle standing stance with feet planted far apart (~${roundTo5(legSpreadDeg)}-degree leg spread)`;
    } else {
      legDesc = "dynamic mid-stride walking stance with one leg stepping forward and the other trailing behind";
    }
  } else if (lKneeBend > 40 || rKneeBend > 40) {
    const bentSide = lKneeBend >= rKneeBend ? "left" : "right";
    legDesc = `standing posture with ${bentSide} knee noticeably bent`;
  } else {
    legDesc = "natural upright standing stance with legs together";
  }

  // Arms placement
  const analyzeArm = (side: ColabOnePose3DHandSide, arm: ReturnType<typeof solveArm>) => {
    const sx = side === "left" ? 1 : -1;
    const uDir = vecNorm(vecSub(arm.faPos, arm.uaPos), [0, -1, 0]);
    const fDir = vecNorm(vecSub(arm.haPos, arm.faPos), [0, -1, 0]);
    const reachDir = vecNorm(vecSub(arm.haPos, arm.uaPos), [0, -1, 0]);
    const liftDeg = vecAngleDeg(reachDir, [0, -1, 0]);
    const uLiftDeg = vecAngleDeg(uDir, [0, -1, 0]);
    const elbowBend = vecAngleDeg(uDir, fDir);
    const sideOut = vecDot(reachDir, [sx * torsoRight[0], sx * torsoRight[1], sx * torsoRight[2]]);
    const fwdReach = vecDot(reachDir, torsoFwd);

    // Anchor on iliac crest / waist side (slightly forward & above pelvis center to handle contrapposto yaw)
    const hipAnchor = vecAdd(
      hipsPos,
      mat3MulVec(hipsRot, [sx * p.pelvisWidth * 0.48, 0.08 * heightScale, p.pelvisDepth * 0.55]),
    );
    const nearHip = vecLen(vecSub(arm.haPos, hipAnchor)) < 0.21 * heightScale && elbowBend > 45;
    const nearFace = vecLen(vecSub(arm.haPos, headPos)) < 0.26 * heightScale && liftDeg > 70;
    const behindBack = fwdReach < -0.32 && arm.haPos[1] < chestCenter[1];
    const lapTarget = vecAdd(
      hipsPos,
      mat3MulVec(hipsRot, [sx * p.hipJointOffsetX, 0.02 * heightScale, p.thighLength * 0.52]),
    );
    const onLap =
      isSeatedPose &&
      vecLen(vecSub(arm.haPos, lapTarget)) < 0.28 * heightScale &&
      arm.haPos[1] < chestCenter[1];
    let isRelaxed = false;

    let text: string;
    if (nearFace) {
      text = `${side} arm raised with hand poised near the face/head`;
    } else if (nearHip) {
      text = `${side} hand resting on the hip with elbow angled outward`;
    } else if (onLap) {
      text = `${side} hand resting gently on the lap`;
    } else if (behindBack) {
      text = `${side} arm tucked behind the back`;
    } else if (liftDeg >= 132) {
      text = `${side} arm raised high overhead${elbowBend > 35 ? " with elbow bent" : ""}`;
    } else if (liftDeg >= 52 && sideOut > 0.52) {
      const horiz = liftDeg >= 74 ? "horizontally outward to the side at shoulder height" : "wide outward to the side";
      const bend =
        elbowBend > 65
          ? " with forearm angled sharply"
          : elbowBend > 24
            ? " with elbow gently bent"
            : " straight";
      text = `${side} arm extended ${horiz}${bend}`;
    } else if (liftDeg >= 48 && fwdReach > 0.45) {
      text = `${side} arm extended forward${elbowBend > 35 ? " with elbow bent" : ""}`;
    } else if (liftDeg >= 45 || uLiftDeg >= 45) {
      text = `${side} arm lifted${elbowBend > 45 ? " with elbow bent" : " outward"}`;
    } else if (elbowBend > 55) {
      text = `${side} arm at side with forearm raised forward`;
    } else {
      isRelaxed = true;
      text = `${side} arm relaxed down at side`;
    }
    return {
      liftDeg,
      sideOut,
      elbowBend,
      nearHip,
      nearFace,
      behindBack,
      onLap,
      isRelaxed,
      haPos: arm.haPos,
      text,
    };
  };

  const lArm = analyzeArm("left", leftArm);
  const rArm = analyzeArm("right", rightArm);
  const armsCrossed =
    lArm.sideOut < -0.4 &&
    rArm.sideOut < -0.4 &&
    lArm.elbowBend > 65 &&
    rArm.elbowBend > 65 &&
    Math.abs(lArm.haPos[1] - chestCenter[1]) < 0.26 * heightScale &&
    Math.abs(rArm.haPos[1] - chestCenter[1]) < 0.26 * heightScale;

  let armsDesc: string;
  if (armsCrossed) {
    armsDesc = "both arms folded and crossed across the chest";
  } else if (
    lArm.liftDeg >= 52 &&
    rArm.liftDeg >= 52 &&
    lArm.sideOut > 0.52 &&
    rArm.sideOut > 0.52 &&
    !lArm.nearHip &&
    !rArm.nearHip &&
    !lArm.nearFace &&
    !rArm.nearFace
  ) {
    const straightness =
      lArm.elbowBend < 35 && rArm.elbowBend < 35
        ? "with arms stretched wide open"
        : `(${lArm.text}; ${rArm.text})`;
    armsDesc = `both arms outstretched wide horizontally to opposite sides near shoulder height ${straightness}`;
  } else if (lArm.liftDeg >= 132 && rArm.liftDeg >= 132) {
    armsDesc = "both arms raised high overhead";
  } else if (lArm.nearHip && rArm.nearHip) {
    armsDesc = "both hands resting on hips with elbows angled outward";
  } else if (lArm.onLap && rArm.onLap) {
    armsDesc = "both hands resting gently on the lap";
  } else if (lArm.behindBack && rArm.behindBack) {
    armsDesc = "both hands clasped behind the back";
  } else if (lArm.isRelaxed && rArm.isRelaxed) {
    armsDesc = "both arms resting naturally down at the sides";
  } else {
    armsDesc = `${lArm.text}; ${rArm.text}`;
  }

  // Hand & finger gestures (using vertical hand context to distinguish skirt pinch vs raised OK)
  const lHandDesc = describeHandGesture(state, "left", leftArm.haPos[1] < chestCenter[1]);
  const rHandDesc = describeHandGesture(state, "right", rightArm.haPos[1] < chestCenter[1]);
  const handsDesc =
    lHandDesc === rHandDesc
      ? `both hands in ${withIndefiniteArticle(lHandDesc)}`
      : `left hand in ${withIndefiniteArticle(lHandDesc)}, right hand in ${withIndefiniteArticle(rHandDesc)}`;

  // Head direction & gaze
  const headFwd = mat3MulVec(headRot, [0, 0, 1]);
  const headFwdXZ = vecNorm([headFwd[0], 0, headFwd[2]], [0, 0, 1]);
  const headCamDot = vecDot(headFwdXZ, toCamXZ);
  const headSideSign = vecDot(headFwdXZ, camRightXZ);
  const headPitchDeg = (Math.asin(clampNum(headFwd[1], -1, 1, 0)) * 180) / Math.PI;
  let headDesc: string;
  if (bodyCamDot <= -0.42 && headCamDot > 0.15) {
    headDesc = "head turned back over the shoulder looking toward the camera";
  } else if (headCamDot >= 0.85) {
    headDesc = "head facing directly toward the camera";
  } else if (headCamDot >= 0.35) {
    headDesc = `head turned slightly toward the viewer's ${headSideSign >= 0 ? "right" : "left"}`;
  } else if (headCamDot > -0.35) {
    headDesc = `head in side profile looking toward the viewer's ${headSideSign >= 0 ? "right" : "left"}`;
  } else {
    headDesc = "head facing away from the camera";
  }
  if (headPitchDeg > 16) headDesc += " and tilted upward";
  else if (headPitchDeg < -16) headDesc += " and tilted downward";

  const summary =
    `${framing.charAt(0).toUpperCase()}${framing.slice(1)} ${camElevation} view, ${torsoLean} ${facingDesc}, ` +
    `${legDesc}; ${armsDesc}; ${handsDesc}; ${headDesc}.`;
  return summary.replace(/\s+/g, " ").trim().slice(0, COLABONE_POSE_3D_SUMMARY_MAX_CHARS);
}
