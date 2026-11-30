import * as THREE from "three";
import {
  clampColabOneJointRotation,
  clampNum,
  cloneColabOnePose3DState,
  COLABONE_POSE_3D_BODY_PROPORTIONS,
  COLABONE_POSE_3D_FINGER_SPECS,
  COLABONE_POSE_3D_JOINT_IDS,
  COLABONE_POSE_3D_THUMB_SPEC,
  roundRad,
  unwrapAndClampColabOneJointRotation,
  type ColabOnePose3DBodyProportions,
  type ColabOnePose3DBodyType,
  type ColabOnePose3DHandSide,
  type ColabOnePose3DJointId,
  type ColabOnePose3DState,
  type ColabOnePose3DVec3,
} from "./colabOnePose3DTypes";

export type ColabOnePose3DLimbId = "leftArm" | "rightArm" | "leftLeg" | "rightLeg";

interface LimbChainSpec {
  upper: ColabOnePose3DJointId;
  lower: ColabOnePose3DJointId;
  end: ColabOnePose3DJointId;
  /** Knee bends +X; elbow bends -X. */
  bendSign: 1 | -1;
  /** Default pole direction in upper parent local space. */
  defaultPole: THREE.Vector3;
}

const LIMB_SPECS: Record<ColabOnePose3DLimbId, LimbChainSpec> = {
  leftArm: {
    upper: "leftUpperArm",
    lower: "leftForearm",
    end: "leftHand",
    bendSign: -1,
    defaultPole: new THREE.Vector3(0.45, -0.15, -0.88).normalize(),
  },
  rightArm: {
    upper: "rightUpperArm",
    lower: "rightForearm",
    end: "rightHand",
    bendSign: -1,
    defaultPole: new THREE.Vector3(-0.45, -0.15, -0.88).normalize(),
  },
  leftLeg: {
    upper: "leftThigh",
    lower: "leftShin",
    end: "leftFoot",
    bendSign: 1,
    defaultPole: new THREE.Vector3(0.08, 0, 1).normalize(),
  },
  rightLeg: {
    upper: "rightThigh",
    lower: "rightShin",
    end: "rightFoot",
    bendSign: 1,
    defaultPole: new THREE.Vector3(-0.08, 0, 1).normalize(),
  },
};

function createTaperedLimbGeometry(
  length: number,
  radiusTop: number,
  radiusBottom: number,
  bulge = 1.08,
  radialSegments = 20,
): THREE.LatheGeometry {
  const pts: THREE.Vector2[] = [];
  const capTop = Math.min(radiusTop * 0.48, length * 0.14);
  const capBot = Math.min(radiusBottom * 0.45, length * 0.14);
  const steps = 14;
  pts.push(new THREE.Vector2(0.0005, 0));
  for (let i = 0; i <= steps; i++) {
    const t = i / steps; // 0 = top, 1 = bottom
    const y = -t * length;
    let r = radiusTop + (radiusBottom - radiusTop) * t;
    // Organic sculpted muscle contour (slight fullness around upper-third)
    const contour = 1 + (bulge - 1) * Math.sin(Math.pow(t, 0.78) * Math.PI);
    r *= contour;
    // Soft rounded ends
    if (t * length < capTop) {
      const k = (t * length) / Math.max(capTop, 1e-4);
      r *= Math.sqrt(Math.max(0.08, 1 - (1 - k) * (1 - k)));
    } else if ((1 - t) * length < capBot) {
      const k = ((1 - t) * length) / Math.max(capBot, 1e-4);
      r *= Math.sqrt(Math.max(0.08, 1 - (1 - k) * (1 - k)));
    }
    pts.push(new THREE.Vector2(Math.max(0.001, r), y));
  }
  pts.push(new THREE.Vector2(0.0005, -length));
  // Three.js LatheGeometry requires profile points ordered bottom-to-top (+Y) so triangle
  // winding produces outward-pointing normals (top-to-bottom turns limbs inside-out!).
  // Keep LatheGeometry's native analytical normals welded across the phi = 0 / 2pi seam
  // (calling computeVertexNormals() afterwards would introduce an 18-30 deg front seam crease).
  pts.reverse();
  const geom = new THREE.LatheGeometry(pts, radialSegments);
  return geom;
}

function createRoundedBoxGeometry(
  w: number,
  h: number,
  d: number,
  subdivide = 2,
): THREE.BufferGeometry {
  // Smoothly beveled elliptical block using superellipsoid deformation on a subdivided sphere.
  const geom = new THREE.SphereGeometry(0.5, 16 * subdivide, 12 * subdivide);
  const pos = geom.attributes.position;
  const p = 0.68; // superellipsoid softness (between sphere=1 and box=0)
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i) * 2;
    const y = pos.getY(i) * 2;
    const z = pos.getZ(i) * 2;
    const sx = Math.sign(x) * Math.pow(Math.abs(x), p) * (w * 0.5);
    const sy = Math.sign(y) * Math.pow(Math.abs(y), p) * (h * 0.5);
    const sz = Math.sign(z) * Math.pow(Math.abs(z), p) * (d * 0.5);
    pos.setXYZ(i, sx, sy, sz);
  }
  geom.computeVertexNormals();
  return geom;
}

export class ColabOnePose3DRig {
  readonly root = new THREE.Group();
  readonly joints = new Map<ColabOnePose3DJointId, THREE.Object3D>();
  readonly selectableMeshes: THREE.Mesh[] = [];

  private bodyType: ColabOnePose3DBodyType = "female";
  private proportions: ColabOnePose3DBodyProportions = COLABONE_POSE_3D_BODY_PROPORTIONS.female;
  private ownedGeometries: THREE.BufferGeometry[] = [];
  private jointMeshes = new Map<ColabOnePose3DJointId, THREE.Mesh[]>();
  private selectedJoint: ColabOnePose3DJointId | null = null;
  private customPoles: Partial<Record<ColabOnePose3DLimbId, THREE.Vector3>> = {};
  private limbLengths: Record<ColabOnePose3DLimbId, [number, number]> = {
    leftArm: [0.285, 0.255],
    rightArm: [0.285, 0.255],
    leftLeg: [0.44, 0.425],
    rightLeg: [0.44, 0.425],
  };

  private readonly bodyMat: THREE.MeshStandardMaterial;
  private readonly jointMat: THREE.MeshStandardMaterial;
  private readonly featureMat: THREE.MeshStandardMaterial;
  private readonly selectedMat: THREE.MeshStandardMaterial;

  constructor(initialBodyType: ColabOnePose3DBodyType = "female") {
    this.root.name = "ColabOnePose3DMannequin";
    // Studio artist clay/porcelain mannequin palette — crisp shading, zero facial identity, clear depth cues for Qwen3-VL.
    this.bodyMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color("#dbd1c6"),
      roughness: 0.62,
      metalness: 0.03,
    });
    this.jointMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color("#9e8f81"),
      roughness: 0.48,
      metalness: 0.08,
    });
    this.featureMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color("#bfb2a4"),
      roughness: 0.56,
      metalness: 0.05,
    });
    this.selectedMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color("#57b8a8"),
      emissive: new THREE.Color("#145e53"),
      emissiveIntensity: 0.32,
      roughness: 0.42,
      metalness: 0.06,
    });
    this.rebuild(initialBodyType);
  }

  getBodyType(): ColabOnePose3DBodyType {
    return this.bodyType;
  }

  getProportions(): ColabOnePose3DBodyProportions {
    return this.proportions;
  }

  private trackGeom<T extends THREE.BufferGeometry>(geom: T): T {
    this.ownedGeometries.push(geom);
    return geom;
  }

  private addMesh(
    parent: THREE.Object3D,
    jointId: ColabOnePose3DJointId,
    geom: THREE.BufferGeometry,
    mat: THREE.MeshStandardMaterial,
    position?: [number, number, number],
    rotation?: [number, number, number],
    scale?: [number, number, number],
  ): THREE.Mesh {
    const mesh = new THREE.Mesh(this.trackGeom(geom), mat);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    mesh.userData.jointId = jointId;
    mesh.userData.baseMaterial = mat;
    if (position) mesh.position.set(position[0], position[1], position[2]);
    if (rotation) mesh.rotation.set(rotation[0], rotation[1], rotation[2]);
    if (scale) mesh.scale.set(scale[0], scale[1], scale[2]);
    parent.add(mesh);
    this.selectableMeshes.push(mesh);
    const list = this.jointMeshes.get(jointId) ?? [];
    list.push(mesh);
    this.jointMeshes.set(jointId, list);
    return mesh;
  }

  private createJointNode(
    id: ColabOnePose3DJointId,
    parent: THREE.Object3D,
    offset: [number, number, number],
  ): THREE.Object3D {
    const node = new THREE.Object3D();
    node.name = `joint_${id}`;
    node.rotation.order = "XYZ";
    node.position.set(offset[0], offset[1], offset[2]);
    node.userData.jointId = id;
    parent.add(node);
    this.joints.set(id, node);
    return node;
  }

  private clearRig(): void {
    while (this.root.children.length > 0) {
      this.root.remove(this.root.children[0]!);
    }
    for (const g of this.ownedGeometries) {
      g.dispose();
    }
    this.ownedGeometries = [];
    this.joints.clear();
    this.jointMeshes.clear();
    this.selectableMeshes.length = 0;
    this.selectedJoint = null;
    this.customPoles = {};
  }

  clearCustomPoles(): void {
    this.customPoles = {};
  }

  rebuild(bodyType: ColabOnePose3DBodyType): void {
    this.clearRig();
    this.bodyType = bodyType;
    const p = COLABONE_POSE_3D_BODY_PROPORTIONS[bodyType];
    this.proportions = p;

    this.limbLengths = {
      leftArm: [p.upperArmLength, p.forearmLength],
      rightArm: [p.upperArmLength, p.forearmLength],
      leftLeg: [p.thighLength, p.shinLength],
      rightLeg: [p.thighLength, p.shinLength],
    };

    // 1. Hips (root pivot at hipHeight)
    const hips = this.createJointNode("hips", this.root, [0, p.hipHeight, 0]);
    this.addMesh(
      hips,
      "hips",
      createRoundedBoxGeometry(p.pelvisWidth, p.pelvisHeight, p.pelvisDepth, 2),
      this.bodyMat,
      [0, -p.pelvisHeight * 0.08, 0],
    );
    // Subtle front pelvis belt landmark so waist facing is crystal clear
    this.addMesh(
      hips,
      "hips",
      createRoundedBoxGeometry(p.pelvisWidth * 0.72, p.pelvisHeight * 0.16, p.pelvisDepth * 0.22, 1),
      this.featureMat,
      [0, p.pelvisHeight * 0.22, p.pelvisDepth * 0.44],
    );

    // 2. Spine (waist / abdomen)
    const spine = this.createJointNode("spine", hips, [0, p.pelvisHeight * 0.42, 0]);
    this.addMesh(
      spine,
      "spine",
      new THREE.SphereGeometry(p.waistDepth * 0.44, 18, 14),
      this.jointMat,
      [0, 0, 0],
      undefined,
      [p.waistWidth / Math.max(p.waistDepth, 0.01), 0.72, 0.96],
    );
    this.addMesh(
      spine,
      "spine",
      createRoundedBoxGeometry(p.waistWidth, p.spineLength * 0.92, p.waistDepth, 2),
      this.bodyMat,
      [0, p.spineLength * 0.5, 0],
    );

    // 3. Chest (sculpted ribcage)
    const chest = this.createJointNode("chest", spine, [0, p.spineLength, 0]);
    this.addMesh(
      chest,
      "chest",
      new THREE.SphereGeometry(p.waistDepth * 0.46, 18, 14),
      this.jointMat,
      [0, 0, 0],
      undefined,
      [(p.waistWidth * 1.05) / Math.max(p.waistDepth, 0.01), 0.65, 0.95],
    );
    this.addMesh(
      chest,
      "chest",
      createRoundedBoxGeometry(p.chestWidth, p.chestLength, p.chestDepth, 2),
      this.bodyMat,
      [0, p.chestLength * 0.5, 0.005],
    );
    // Subtle anatomical upper chest/clavicle contour (clearly distinguishes front vs back!)
    if (bodyType === "female") {
      for (const sx of [-1, 1]) {
        this.addMesh(
          chest,
          "chest",
          new THREE.SphereGeometry(p.chestWidth * 0.225, 16, 14),
          this.bodyMat,
          [sx * p.chestWidth * 0.21, p.chestLength * 0.52, p.chestDepth * 0.36],
          undefined,
          [1.0, 0.92, 0.78],
        );
      }
    } else if (bodyType === "male") {
      this.addMesh(
        chest,
        "chest",
        createRoundedBoxGeometry(p.chestWidth * 0.84, p.chestLength * 0.42, p.chestDepth * 0.32, 1),
        this.bodyMat,
        [0, p.chestLength * 0.62, p.chestDepth * 0.38],
      );
    }
    // Clavicle ridge & subtle sternum notch on +Z front (omitted on toddler so upper chest stays softly rounded)
    if (bodyType !== "toddler") {
      this.addMesh(
        chest,
        "chest",
        new THREE.CapsuleGeometry(0.011, p.chestWidth * 0.64, 6, 12),
        this.featureMat,
        [0, p.chestLength * 0.92, p.chestDepth * 0.28],
        [0, 0, Math.PI / 2],
      );
    }

    // 4. Neck & Sculpted Anonymous Head (clear nose, brow, chin, ears for gaze accuracy)
    const neck = this.createJointNode("neck", chest, [0, p.chestLength * 0.98, 0]);
    this.addMesh(
      neck,
      "neck",
      new THREE.SphereGeometry(p.headRadiusX * 0.56, 14, 12),
      this.jointMat,
    );
    this.addMesh(
      neck,
      "neck",
      new THREE.CylinderGeometry(p.headRadiusX * 0.52, p.headRadiusX * 0.6, p.neckLength, 16),
      this.bodyMat,
      [0, p.neckLength * 0.5, 0],
    );

    const head = this.createJointNode("head", neck, [0, p.neckLength, 0]);
    this.addMesh(
      head,
      "head",
      new THREE.SphereGeometry(p.headRadiusX * 0.48, 14, 12),
      this.jointMat,
    );
    // Cranium dome
    this.addMesh(
      head,
      "head",
      new THREE.SphereGeometry(1, 24, 20),
      this.bodyMat,
      [0, p.headRadiusY * 0.98, -p.headRadiusZ * 0.04],
      undefined,
      [p.headRadiusX, p.headRadiusY * 0.92, p.headRadiusZ],
    );
    // Tapered jawline / chin on +Z front
    this.addMesh(
      head,
      "head",
      new THREE.SphereGeometry(1, 18, 14),
      this.bodyMat,
      [0, p.headRadiusY * 0.5, p.headRadiusZ * 0.28],
      [0.18, 0, 0],
      [p.headRadiusX * 0.72, p.headRadiusY * 0.55, p.headRadiusZ * 0.68],
    );
    // Sculpted nose bridge & subtle brow ridge (unmistakable gaze indicator without face identity)
    this.addMesh(
      head,
      "head",
      new THREE.ConeGeometry(p.headRadiusX * 0.16, p.headRadiusY * 0.36, 8),
      this.featureMat,
      [0, p.headRadiusY * 0.84, p.headRadiusZ * 0.94],
      [0.42, 0, 0],
    );
    this.addMesh(
      head,
      "head",
      createRoundedBoxGeometry(p.headRadiusX * 1.18, p.headRadiusY * 0.11, p.headRadiusZ * 0.24, 1),
      this.featureMat,
      [0, p.headRadiusY * 1.07, p.headRadiusZ * 0.78],
    );
    // Subtle centerline gaze guide groove & sculpted side ears
    for (const sx of [-1, 1]) {
      this.addMesh(
        head,
        "head",
        new THREE.SphereGeometry(1, 12, 10),
        this.featureMat,
        [sx * p.headRadiusX * 0.96, p.headRadiusY * 0.86, -p.headRadiusZ * 0.06],
        [0, 0, sx * -0.14],
        [p.headRadiusX * 0.16, p.headRadiusY * 0.27, p.headRadiusZ * 0.19],
      );
    }

    // 5. Left & Right Arms + Full 15-Bone Articulated Hands
    this.buildArm(chest, "left", p);
    this.buildArm(chest, "right", p);

    // 6. Left & Right Legs + Arched Foot + Articulated Toe
    this.buildLeg(hips, "left", p);
    this.buildLeg(hips, "right", p);

    this.root.updateMatrixWorld(true);
  }

  private buildArm(
    chest: THREE.Object3D,
    side: ColabOnePose3DHandSide,
    p: ColabOnePose3DBodyProportions,
  ): void {
    const sx = side === "left" ? 1 : -1;
    const shId: ColabOnePose3DJointId = side === "left" ? "leftShoulder" : "rightShoulder";
    const uaId: ColabOnePose3DJointId = side === "left" ? "leftUpperArm" : "rightUpperArm";
    const faId: ColabOnePose3DJointId = side === "left" ? "leftForearm" : "rightForearm";
    const haId: ColabOnePose3DJointId = side === "left" ? "leftHand" : "rightHand";

    const shoulder = this.createJointNode(shId, chest, [
      sx * p.shoulderOffsetX,
      p.chestLength * 0.87,
      0,
    ]);
    this.addMesh(
      shoulder,
      shId,
      new THREE.CapsuleGeometry(p.upperArmRadiusTop * 0.62, Math.max(0.02, p.clavicleLength * 0.65), 6, 12),
      this.bodyMat,
      [sx * p.clavicleLength * 0.45, 0.005, 0],
      [0, 0, Math.PI / 2],
    );

    const upperArm = this.createJointNode(uaId, shoulder, [sx * p.clavicleLength, -0.015, 0]);
    this.addMesh(
      upperArm,
      uaId,
      new THREE.SphereGeometry(p.upperArmRadiusTop * 1.12, 18, 14),
      this.jointMat,
    );
    this.addMesh(
      upperArm,
      uaId,
      createTaperedLimbGeometry(p.upperArmLength, p.upperArmRadiusTop, p.upperArmRadiusBottom, 1.12, 18),
      this.bodyMat,
    );

    const forearm = this.createJointNode(faId, upperArm, [0, -p.upperArmLength, 0]);
    this.addMesh(
      forearm,
      faId,
      new THREE.SphereGeometry(p.upperArmRadiusBottom * 1.02, 16, 12),
      this.jointMat,
    );
    this.addMesh(
      forearm,
      faId,
      createTaperedLimbGeometry(p.forearmLength, p.forearmRadiusTop, p.forearmRadiusBottom, 1.1, 18),
      this.bodyMat,
    );

    const isPediatric = this.bodyType === "child" || this.bodyType === "toddler";
    const hand = this.createJointNode(haId, forearm, [0, -p.forearmLength, 0]);
    this.addMesh(
      hand,
      haId,
      new THREE.SphereGeometry(p.forearmRadiusBottom * (isPediatric ? 0.92 : 0.96), 14, 12),
      isPediatric ? this.bodyMat : this.jointMat,
    );
    // Sculpted palm (lies in YZ plane, thickness along X, palm face faces -sx)
    this.addMesh(
      hand,
      haId,
      createRoundedBoxGeometry(p.palmThickness, p.palmLength, p.palmWidth, 2),
      this.bodyMat,
      [0, -p.palmLength * 0.52, 0],
    );
    // Adult dorsal back-of-hand ridge distinguishes palm vs back orientation; omitted on child/toddler
    // so pediatric hands keep soft rounded backs without bony tendon/knuckle cues.
    if (!isPediatric) {
      this.addMesh(
        hand,
        haId,
        createRoundedBoxGeometry(p.palmThickness * 0.35, p.palmLength * 0.65, p.palmWidth * 0.72, 1),
        this.featureMat,
        [sx * p.palmThickness * 0.42, -p.palmLength * 0.5, 0],
      );
    }

    // 5 articulated fingers (3 phalanges each = 15 joints per hand)
    // Length scales independently from width so child/toddler hands stay short and softly plump
    // instead of elongated spindly adult proportions.
    const fl = p.fingerScale;
    const fw = p.fingerWidthScale;
    const knuckleMat = isPediatric ? this.bodyMat : this.jointMat;
    const knuckleScale = isPediatric ? 0.95 : 1.03;

    for (const spec of COLABONE_POSE_3D_FINGER_SPECS) {
      const f = {
        name: spec.name,
        zPos: p.palmWidth * spec.zPosFactor,
        yPos: p.palmLength * spec.yPosFactor,
        lengths: [spec.lengths[0] * fl, spec.lengths[1] * fl, spec.lengths[2] * fl] as const,
        radii: [
          spec.radii[0] * fw,
          spec.radii[1] * fw,
          spec.radii[2] * fw,
          spec.radii[3] * fw,
        ] as const,
      };
      const id1 = `${side}${f.name}1` as ColabOnePose3DJointId;
      const id2 = `${side}${f.name}2` as ColabOnePose3DJointId;
      const id3 = `${side}${f.name}3` as ColabOnePose3DJointId;

      const j1 = this.createJointNode(id1, hand, [0, f.yPos, f.zPos]);
      this.addMesh(j1, id1, new THREE.SphereGeometry(f.radii[0] * knuckleScale, 10, 8), knuckleMat);
      this.addMesh(
        j1,
        id1,
        createTaperedLimbGeometry(f.lengths[0], f.radii[0], f.radii[1], 1.03, 12),
        this.bodyMat,
      );

      const j2 = this.createJointNode(id2, j1, [0, -f.lengths[0], 0]);
      this.addMesh(j2, id2, new THREE.SphereGeometry(f.radii[1] * knuckleScale, 10, 8), knuckleMat);
      this.addMesh(
        j2,
        id2,
        createTaperedLimbGeometry(f.lengths[1], f.radii[1], f.radii[2], 1.03, 12),
        this.bodyMat,
      );

      const j3 = this.createJointNode(id3, j2, [0, -f.lengths[1], 0]);
      this.addMesh(j3, id3, new THREE.SphereGeometry(f.radii[2] * knuckleScale, 10, 8), knuckleMat);
      this.addMesh(
        j3,
        id3,
        createTaperedLimbGeometry(f.lengths[2], f.radii[2], f.radii[3], 1.02, 12),
        this.bodyMat,
      );
      this.addMesh(
        j3,
        id3,
        new THREE.SphereGeometry(f.radii[3] * 1.04, 10, 8),
        this.bodyMat,
        [0, -f.lengths[2], 0],
      );
    }

    // Thumb (CMC seated on +Z palm edge, slightly forward & palmar)
    const tId1 = `${side}Thumb1` as ColabOnePose3DJointId;
    const tId2 = `${side}Thumb2` as ColabOnePose3DJointId;
    const tId3 = `${side}Thumb3` as ColabOnePose3DJointId;
    const ts = COLABONE_POSE_3D_THUMB_SPEC;
    const tLen: [number, number, number] = [ts.lengths[0] * fl, ts.lengths[1] * fl, ts.lengths[2] * fl];
    const tRad: [number, number, number, number] = [
      ts.radii[0] * fw,
      ts.radii[1] * fw,
      ts.radii[2] * fw,
      ts.radii[3] * fw,
    ];

    // Thumb rest mount gives natural forward abduction and palmar opposition (-sx*Y turns -X toward -Z)
    const thumbMount = new THREE.Object3D();
    thumbMount.position.set(
      sx * p.palmThickness * ts.xPosFactor,
      p.palmLength * ts.yPosFactor,
      p.palmWidth * ts.zPosFactor,
    );
    thumbMount.rotation.set(ts.mountRot[0], sx * ts.mountRot[1], sx * ts.mountRot[2]);
    hand.add(thumbMount);

    const t1 = this.createJointNode(tId1, thumbMount, [0, 0, 0]);
    this.addMesh(t1, tId1, new THREE.SphereGeometry(tRad[0] * knuckleScale, 10, 8), knuckleMat);
    this.addMesh(
      t1,
      tId1,
      createTaperedLimbGeometry(tLen[0], tRad[0], tRad[1], 1.06, 12),
      this.bodyMat,
    );

    const t2 = this.createJointNode(tId2, t1, [0, -tLen[0], 0]);
    this.addMesh(t2, tId2, new THREE.SphereGeometry(tRad[1] * knuckleScale, 10, 8), knuckleMat);
    this.addMesh(
      t2,
      tId2,
      createTaperedLimbGeometry(tLen[1], tRad[1], tRad[2], 1.04, 12),
      this.bodyMat,
    );

    const t3 = this.createJointNode(tId3, t2, [0, -tLen[1], 0]);
    this.addMesh(t3, tId3, new THREE.SphereGeometry(tRad[2] * knuckleScale, 10, 8), knuckleMat);
    this.addMesh(
      t3,
      tId3,
      createTaperedLimbGeometry(tLen[2], tRad[2], tRad[3], 1.02, 12),
      this.bodyMat,
    );
    this.addMesh(
      t3,
      tId3,
      new THREE.SphereGeometry(tRad[3] * 1.06, 10, 8),
      this.bodyMat,
      [0, -tLen[2], 0],
    );
  }

  private buildLeg(
    hips: THREE.Object3D,
    side: ColabOnePose3DHandSide,
    p: ColabOnePose3DBodyProportions,
  ): void {
    const sx = side === "left" ? 1 : -1;
    const thId: ColabOnePose3DJointId = side === "left" ? "leftThigh" : "rightThigh";
    const shId: ColabOnePose3DJointId = side === "left" ? "leftShin" : "rightShin";
    const ftId: ColabOnePose3DJointId = side === "left" ? "leftFoot" : "rightFoot";
    const toId: ColabOnePose3DJointId = side === "left" ? "leftToe" : "rightToe";

    const thigh = this.createJointNode(thId, hips, [
      sx * p.hipJointOffsetX,
      -p.pelvisHeight * 0.44,
      0,
    ]);
    this.addMesh(
      thigh,
      thId,
      new THREE.SphereGeometry(p.thighRadiusTop * 0.94, 18, 14),
      this.jointMat,
    );
    this.addMesh(
      thigh,
      thId,
      createTaperedLimbGeometry(p.thighLength, p.thighRadiusTop, p.thighRadiusBottom, 1.1, 20),
      this.bodyMat,
    );

    const shin = this.createJointNode(shId, thigh, [0, -p.thighLength, 0]);
    this.addMesh(
      shin,
      shId,
      new THREE.SphereGeometry(p.thighRadiusBottom * 1.04, 16, 12),
      this.jointMat,
    );
    this.addMesh(
      shin,
      shId,
      createTaperedLimbGeometry(p.shinLength, p.shinRadiusTop, p.shinRadiusBottom, 1.15, 20),
      this.bodyMat,
    );

    const foot = this.createJointNode(ftId, shin, [0, -p.shinLength, 0]);
    this.addMesh(
      foot,
      ftId,
      new THREE.SphereGeometry(p.shinRadiusBottom * 1.02, 14, 12),
      this.jointMat,
    );
    // Heel-to-ball foot body extending forward (+Z) and resting cleanly at -footHeight
    this.addMesh(
      foot,
      ftId,
      createRoundedBoxGeometry(p.footWidth, p.footHeight * 0.72, p.footLength, 2),
      this.bodyMat,
      [0, -p.footHeight * 0.54, p.footLength * 0.3],
    );

    const toe = this.createJointNode(toId, foot, [0, -p.footHeight * 0.66, p.footLength * 0.78]);
    this.addMesh(
      toe,
      toId,
      createRoundedBoxGeometry(p.footWidth * 0.92, p.footHeight * 0.44, p.toeLength, 1),
      this.bodyMat,
      [0, 0, p.toeLength * 0.44],
    );
  }

  applyState(state: ColabOnePose3DState): void {
    if (state.bodyType !== this.bodyType) {
      this.rebuild(state.bodyType);
    }
    const hips = this.joints.get("hips");
    if (hips) {
      hips.position.set(
        state.rootPosition[0],
        this.proportions.hipHeight + state.rootPosition[1],
        state.rootPosition[2],
      );
    }
    for (const id of COLABONE_POSE_3D_JOINT_IDS) {
      const node = this.joints.get(id);
      if (!node) continue;
      const rot = state.joints[id];
      if (rot) {
        node.rotation.set(rot[0], rot[1], rot[2], "XYZ");
      } else {
        node.rotation.set(0, 0, 0, "XYZ");
      }
    }
    this.root.updateMatrixWorld(true);
  }

  setSelectedJoint(jointId: ColabOnePose3DJointId | null): void {
    if (this.selectedJoint === jointId) return;
    if (this.selectedJoint) {
      const prev = this.jointMeshes.get(this.selectedJoint) ?? [];
      for (const m of prev) {
        m.material = m.userData.baseMaterial as THREE.MeshStandardMaterial;
      }
    }
    this.selectedJoint = jointId;
    if (jointId) {
      const next = this.jointMeshes.get(jointId) ?? [];
      for (const m of next) {
        m.material = this.selectedMat;
      }
    }
  }

  getJointWorldPosition(jointId: ColabOnePose3DJointId, out = new THREE.Vector3()): THREE.Vector3 {
    const node = this.joints.get(jointId);
    if (!node) return out.set(0, 0, 0);
    return node.getWorldPosition(out);
  }

  getHeadGazeHandleWorldPosition(out = new THREE.Vector3()): THREE.Vector3 {
    const head = this.joints.get("head");
    if (!head) return out.set(0, this.proportions.height, 0.35);
    out.set(0, this.proportions.headRadiusY * 0.9, 0.36);
    return head.localToWorld(out);
  }

  /**
   * Compute an ideal camera orbit target & offset to inspect a single hand up close for finger posing.
   */
  getHandCloseUpCamera(
    side: ColabOnePose3DHandSide,
  ): { target: ColabOnePose3DVec3; azimuth: number; polar: number; distance: number } {
    this.root.updateMatrixWorld(true);
    const hand = this.joints.get(side === "left" ? "leftHand" : "rightHand");
    const p = this.proportions;
    if (!hand) {
      return {
        target: [side === "left" ? 0.28 : -0.28, p.hipHeight, 0.1],
        azimuth: side === "left" ? 0.4 : -0.4,
        polar: 1.45,
        distance: 0.42,
      };
    }
    // Center of palm + fingers in world coordinates
    const center = hand.localToWorld(new THREE.Vector3(0, -p.palmLength * 0.95, 0));
    const handQuat = hand.getWorldQuaternion(new THREE.Quaternion());
    const distance = clampNum(p.palmLength * 4.8, 0.3, 0.56);

    // Closest point on the hips-to-chest spine segment so outward vectors work naturally
    // at standing hip height, raised chest height, and behind-the-back poses alike.
    const chest = this.joints.get("chest");
    const hips = this.joints.get("hips");
    const hipsPos = hips
      ? hips.getWorldPosition(new THREE.Vector3())
      : new THREE.Vector3(0, p.hipHeight, 0);
    const chestPos = chest
      ? chest.localToWorld(new THREE.Vector3(0, p.chestLength * 0.45, 0))
      : new THREE.Vector3(0, p.hipHeight + p.spineLength + p.chestLength * 0.45, 0);
    const spineSeg = chestPos.clone().sub(hipsPos);
    const spineLenSq = spineSeg.lengthSq();
    const segT =
      spineLenSq > 1e-6
        ? clampNum(center.clone().sub(hipsPos).dot(spineSeg) / spineLenSq, 0, 1)
        : 0.5;
    const closestSpine = hipsPos.clone().addScaledVector(spineSeg, segT);

    const torsoFront = new THREE.Vector3(0, 0.14, 1);
    if (chest) {
      torsoFront.applyQuaternion(chest.getWorldQuaternion(new THREE.Quaternion()));
    } else if (hips) {
      torsoFront.applyQuaternion(hips.getWorldQuaternion(new THREE.Quaternion()));
    }
    torsoFront.normalize();

    const outward = center.clone().sub(closestSpine);
    outward.y *= 0.25;
    if (outward.lengthSq() < 1e-4) {
      outward.copy(torsoFront);
    }
    outward.normalize();

    const sideSign = side === "left" ? 1 : -1;
    const handLocalPalmar = new THREE.Vector3(-sideSign * 0.34, 0.2, 0.92)
      .normalize()
      .applyQuaternion(handQuat);
    const handLocalOuter = new THREE.Vector3(sideSign * 0.38, 0.22, 0.9)
      .normalize()
      .applyQuaternion(handQuat);
    const torsoFrontBlend = torsoFront.clone().lerp(outward, 0.42).add(new THREE.Vector3(0, 0.12, 0)).normalize();
    const outwardElevated = outward.clone().add(new THREE.Vector3(0, 0.2, 0)).normalize();
    const handLocalDorsal = new THREE.Vector3(-sideSign * 0.28, 0.24, -0.92)
      .normalize()
      .applyQuaternion(handQuat);
    const frontPure = torsoFront.clone().add(new THREE.Vector3(0, 0.18, 0)).normalize();
    const backOutward = outward.clone().negate().add(new THREE.Vector3(0, 0.24, 0)).normalize();

    const candidates = [
      handLocalPalmar,
      handLocalOuter,
      torsoFrontBlend,
      outwardElevated,
      frontPure,
      handLocalDorsal,
      backOutward,
    ];

    // Exclude the target hand's own palm & finger meshes from occlusion raycasting
    const targetPrefix = side === "left" ? "left" : "right";
    const occluders = this.selectableMeshes.filter((mesh) => {
      const jId = mesh.userData.jointId as string | undefined;
      if (!jId) return true;
      if (jId === `${targetPrefix}Hand`) return false;
      if (
        jId.startsWith(`${targetPrefix}Thumb`) ||
        jId.startsWith(`${targetPrefix}Index`) ||
        jId.startsWith(`${targetPrefix}Middle`) ||
        jId.startsWith(`${targetPrefix}Ring`) ||
        jId.startsWith(`${targetPrefix}Pinky`)
      ) {
        return false;
      }
      return true;
    });

    const raycaster = new THREE.Raycaster();
    const minHandDist = center.distanceTo(closestSpine);
    let chosenDir: THREE.Vector3 | null = null;
    let bestFallbackDir = outwardElevated;
    let bestFallbackScore = -Infinity;

    for (const rawCand of candidates) {
      const dir = rawCand.clone().normalize();
      if (dir.y < -0.22) {
        dir.y = 0.2;
        dir.normalize();
      }
      const camPos = center.clone().addScaledVector(dir, distance);
      if (camPos.y < 0.12) {
        const neededY = clampNum((0.12 - center.y) / distance, -0.2, 0.85);
        dir.y = Math.max(dir.y, neededY);
        dir.normalize();
        camPos.copy(center).addScaledVector(dir, distance);
      }

      // Reject viewpoints tucked closer to the spine/chest than the hand itself
      const camSpineDist = camPos.distanceTo(closestSpine);
      const outsideTorso = camSpineDist > minHandDist + 0.04;

      // Forward + reverse raycast between camPos and palm center against all non-target-hand meshes
      const toCenter = center.clone().sub(camPos).normalize();
      raycaster.set(camPos, toCenter);
      raycaster.near = 0.01;
      raycaster.far = Math.max(0.02, distance - 0.025);
      const fwdHits = raycaster.intersectObjects(occluders, false);

      let occluded = fwdHits.length > 0;
      if (!occluded) {
        raycaster.set(center, dir);
        raycaster.near = 0.025;
        raycaster.far = distance;
        const revHits = raycaster.intersectObjects(occluders, false);
        occluded = revHits.length > 0;
      }

      if (!occluded && outsideTorso) {
        chosenDir = dir;
        break;
      }

      // Score fallback by clearance from spine + unobstructed preference
      const score = (occluded ? 0 : 10) + (camSpineDist - minHandDist);
      if (score > bestFallbackScore) {
        bestFallbackScore = score;
        bestFallbackDir = dir;
      }
    }

    const worldDir = chosenDir ?? bestFallbackDir;
    const azimuth = Math.atan2(worldDir.x, worldDir.z);
    const polar = clampNum(Math.acos(clampNum(worldDir.y, -0.95, 0.95)), 0.35, 2.35);
    return {
      target: [roundRad(center.x), roundRad(center.y), roundRad(center.z)],
      azimuth: roundRad(azimuth),
      polar: roundRad(polar),
      distance: roundRad(distance),
    };
  }

  /**
   * Analytic 2-bone law-of-cosines IK solver for arms & legs with optional pole-vector override.
   * Writes anatomically clamped XYZ Euler rotations cleanly into a cloned pose state.
   */
  solveLimbIK(
    state: ColabOnePose3DState,
    limb: ColabOnePose3DLimbId,
    worldTarget: THREE.Vector3,
    worldPoleHint?: THREE.Vector3,
  ): ColabOnePose3DState {
    this.applyState(state);
    const spec = LIMB_SPECS[limb];
    const upperNode = this.joints.get(spec.upper);
    const lowerNode = this.joints.get(spec.lower);
    const parentNode = upperNode?.parent;
    if (!upperNode || !lowerNode || !parentNode) return state;

    const [L1, L2] = this.limbLengths[limb];
    const parentInv = new THREE.Matrix4().copy(parentNode.matrixWorld).invert();
    const rootLocal = upperNode.position.clone();
    const targetLocal = worldTarget.clone().applyMatrix4(parentInv).sub(rootLocal);

    const maxBendRad = 2.52;
    const minDist = Math.sqrt(L1 * L1 + L2 * L2 + 2 * L1 * L2 * Math.cos(maxBendRad));
    const maxDist = L1 + L2 - 0.005;
    let dist = targetLocal.length();
    if (dist < 1e-5) {
      targetLocal.set(0, -minDist, 0);
      dist = minDist;
    }
    const u = targetLocal.clone().divideScalar(dist);
    const clampedDist = clampNum(dist, minDist, maxDist);

    // Law of cosines for shoulder/hip offset angle (alpha) and interior bend angle
    const cosAlpha = clampNum(
      (L1 * L1 + clampedDist * clampedDist - L2 * L2) / (2 * L1 * clampedDist),
      -1,
      1,
    );
    const alpha = Math.acos(cosAlpha);
    const cosBeta = clampNum(
      (L1 * L1 + L2 * L2 - clampedDist * clampedDist) / (2 * L1 * L2),
      -1,
      1,
    );
    const bendAngle = clampNum(Math.PI - Math.acos(cosBeta), 0, maxBendRad);

    // Determine stable pole direction in parent local space without anti-parallel singularities
    let poleDir: THREE.Vector3;
    if (worldPoleHint) {
      const rawHint = worldPoleHint.clone().applyMatrix4(parentInv).sub(rootLocal);
      const hintPerp = rawHint.clone().addScaledVector(u, -rawHint.dot(u));
      if (hintPerp.lengthSq() > 1e-5) {
        poleDir = hintPerp.normalize();
        this.customPoles[limb] = poleDir.clone();
      } else if (this.customPoles[limb]) {
        poleDir = this.customPoles[limb]!.clone();
      } else {
        poleDir = spec.defaultPole.clone();
      }
    } else if (this.customPoles[limb]) {
      poleDir = this.customPoles[limb]!.clone();
    } else if (spec.bendSign === 1) {
      // Human knees bow forward (+Z), smoothly tilting upward (+Y) when the foot lifts forward above hip height
      const sideSign = limb === "leftLeg" ? 1 : -1;
      const forwardLift = clampNum((u.y + 0.55) / 0.85, 0, 1) * clampNum(u.z, 0, 1);
      poleDir = spec.defaultPole
        .clone()
        .lerp(new THREE.Vector3(sideSign * 0.12, 0.92, 0.38).normalize(), forwardLift * 0.85)
        .normalize();
    } else {
      // Arms: avoid singularity when reaching hand forward/up toward chin/face (u near -defaultPole)
      const sideSign = limb === "leftArm" ? 1 : -1;
      const antiAlign = clampNum((-u.dot(spec.defaultPole) - 0.35) / 0.65, 0, 1);
      const lateralPole = new THREE.Vector3(sideSign * 0.82, -0.52, -0.22).normalize();
      poleDir = spec.defaultPole.clone().lerp(lateralPole, antiAlign).normalize();
    }

    // Project pole perpendicular to u with guaranteed non-zero orthogonal fallbacks
    const v = poleDir.clone().addScaledVector(u, -poleDir.dot(u));
    if (v.lengthSq() < 1e-5) {
      const sideSign = limb === "leftArm" || limb === "leftLeg" ? 1 : -1;
      const primaryFallback =
        spec.bendSign === 1
          ? new THREE.Vector3(sideSign * 0.15, 0.98, 0).normalize()
          : new THREE.Vector3(sideSign * 0.85, -0.52, 0).normalize();
      v.copy(primaryFallback).addScaledVector(u, -primaryFallback.dot(u));
      if (v.lengthSq() < 1e-5) {
        const orthoFallback =
          Math.abs(u.z) < 0.85
            ? new THREE.Vector3(0, 0, spec.bendSign === 1 ? 1 : -1)
            : new THREE.Vector3(sideSign, 0, 0);
        v.copy(orthoFallback).addScaledVector(u, -orthoFallback.dot(u));
      }
    }
    v.normalize();

    // Direction of upper limb (-Y local axis of upperNode)
    const dirUpper = u
      .clone()
      .multiplyScalar(Math.cos(alpha))
      .addScaledVector(v, Math.sin(alpha))
      .normalize();

    // Local +Y is opposite dirUpper
    const yAxis = dirUpper.clone().negate();
    // Vector perpendicular to upper limb pointing toward the bend apex (v)
    const perpApex = v.clone().addScaledVector(dirUpper, -v.dot(dirUpper));
    if (perpApex.lengthSq() < 1e-6) {
      perpApex.copy(v);
    }
    perpApex.normalize();

    // For knees (bendSign=+1): +X bends -Y toward -Z, so +Z aligns with +perpApex.
    // For elbows (bendSign=-1): -X bends -Y toward +Z, so +Z aligns with -perpApex.
    const zAxis = spec.bendSign === 1 ? perpApex.clone() : perpApex.clone().negate();
    const xAxis = new THREE.Vector3().crossVectors(yAxis, zAxis).normalize();
    zAxis.crossVectors(xAxis, yAxis).normalize();

    const rotMat = new THREE.Matrix4().makeBasis(xAxis, yAxis, zAxis);
    const upperEuler = new THREE.Euler().setFromRotationMatrix(rotMat, "XYZ");

    const next = cloneColabOnePose3DState(state);
    next.joints[spec.upper] = unwrapAndClampColabOneJointRotation(
      spec.upper,
      [upperEuler.x, upperEuler.y, upperEuler.z],
      state.joints[spec.upper],
    );
    const prevLower = next.joints[spec.lower] ?? [0, 0, 0];
    next.joints[spec.lower] = clampColabOneJointRotation(spec.lower, [
      spec.bendSign * bendAngle,
      prevLower[1],
      0,
    ]);
    return next;
  }

  /**
   * Solve natural head + neck gaze orientation toward a world target point.
   */
  solveHeadLookAt(state: ColabOnePose3DState, worldTarget: THREE.Vector3): ColabOnePose3DState {
    this.applyState(state);
    const chest = this.joints.get("chest");
    const head = this.joints.get("head");
    if (!chest || !head) return state;

    // Anchor eye origin in chest space at rest eye height (matching getHeadGazeHandleWorldPosition
    // at neutral pose with zero pitch jump) so neck/head pitch never moves the gaze origin and
    // causes frame-to-frame downward-gaze oscillation.
    const p = this.proportions;
    const eyeWorld = chest.localToWorld(
      new THREE.Vector3(0, p.chestLength * 0.98 + p.neckLength + p.headRadiusY * 0.9, 0),
    );
    const chestQuatInv = chest.getWorldQuaternion(new THREE.Quaternion()).invert();
    const dirLocal = worldTarget.clone().sub(eyeWorld).applyQuaternion(chestQuatInv);
    if (dirLocal.lengthSq() < 1e-5) return state;
    dirLocal.normalize();

    const yaw = clampNum(Math.atan2(dirLocal.x, dirLocal.z), -2.0, 2.0);
    const pitch = -Math.asin(clampNum(dirLocal.y, -0.85, 0.85));

    // Compose pure level-horizon yaw-then-pitch in YXZ (zero roll) before converting to native XYZ
    // so repeated pointermove frames stay strictly idempotent with zero roll accumulation.
    const toXYZ = (
      jointId: "neck" | "head",
      pAngle: number,
      yAngle: number,
      cur: ColabOnePose3DVec3,
    ): ColabOnePose3DVec3 => {
      const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(pAngle, yAngle, 0, "YXZ"));
      const e = new THREE.Euler().setFromQuaternion(q, "XYZ");
      return unwrapAndClampColabOneJointRotation(jointId, [e.x, e.y, e.z], cur);
    };

    const next = cloneColabOnePose3DState(state);
    const curNeck = next.joints.neck ?? [0, 0, 0];
    const curHead = next.joints.head ?? [0, 0, 0];
    next.joints.neck = toXYZ("neck", pitch * 0.38, yaw * 0.38, curNeck);
    next.joints.head = toXYZ("head", pitch * 0.62, yaw * 0.62, curHead);
    return next;
  }

  /**
   * Shift rootPosition.y so the lowest point of the mannequin rests cleanly on y = 0.
   */
  snapStateToGround(state: ColabOnePose3DState): ColabOnePose3DState {
    this.applyState(state);
    const box = new THREE.Box3().setFromObject(this.root);
    if (!Number.isFinite(box.min.y)) return state;
    const deltaY = -box.min.y;
    const next = cloneColabOnePose3DState(state);
    next.rootPosition = [
      next.rootPosition[0],
      roundRad(clampNum(next.rootPosition[1] + deltaY, -1.0, 1.2)),
      next.rootPosition[2],
    ];
    return next;
  }

  dispose(): void {
    this.clearRig();
    this.bodyMat.dispose();
    this.jointMat.dispose();
    this.featureMat.dispose();
    this.selectedMat.dispose();
  }
}
