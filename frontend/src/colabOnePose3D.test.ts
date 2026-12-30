import * as THREE from "three";
import { describe, expect, it } from "vitest";
import {
  COLABONE_FASHION_MAX_POSE_3D,
  COLABONE_FASHION_POSE_3D_SLOT_KEYS,
  COLABONE_FASHION_POSE_SHOTS_KEY,
  parseColabOneFashionPoseShots,
  pruneColabOneFashionPoseShotsForMedia,
  resolveColabOneFashionPoseShotsFromValues,
  serializeColabOneFashionPoseShots,
} from "./colabOneFashionPoseCatalog";
import {
  COLABONE_POSE_3D_BODY_PRESETS,
  COLABONE_POSE_3D_CAMERA_PRESETS,
  COLABONE_POSE_3D_HAND_PRESETS,
  convertColabOnePose3DStateBodyType,
} from "./colabOnePose3DPresets";
import { ColabOnePose3DRig } from "./colabOnePose3DRig";
import {
  applyColabOneHandGestureJoints,
  clampColabOneJointRotation,
  COLABONE_POSE_3D_BODY_PROPORTIONS,
  COLABONE_POSE_3D_JOINT_IDS,
  COLABONE_POSE_3D_JOINT_META,
  COLABONE_POSE_3D_SUMMARY_MAX_CHARS,
  compactColabOnePose3DState,
  createDefaultColabOnePose3DState,
  describeColabOnePose3DState,
  getColabOneFingerJointIds,
  getColabOneHandFingerCurl,
  getColabOneHandSpread,
  inferColabOnePose3DView,
  isColabOnePediatricAudience,
  isColabOnePediatricPose3DBodyType,
  mirrorColabOnePose3DState,
  normalizeColabOnePose3DBodyType,
  normalizeColabOnePose3DExportCamera,
  normalizeColabOnePose3DState,
  resolveColabOnePose3DAspect,
  resolveColabOnePose3DBodyTypeForAudience,
  setColabOneHandFingerCurl,
  setColabOneHandSpread,
  unwrapAndClampColabOneJointRotation,
} from "./colabOnePose3DTypes";
import {
  buildColabOneWorkflowOverrides,
  COLABONE_FASHION_MANAGED_FIELD_KEYS,
  pickColabOneNextFashionPose3dSlotKeys,
} from "./comfyui";

describe("ColabOne 3D Articulated Mannequin Pose Engine", () => {
  it("defines a complete 51-joint anatomical skeleton including 30 finger phalanges", () => {
    expect(COLABONE_POSE_3D_JOINT_IDS.length).toBe(51);
    const leftFingers = COLABONE_POSE_3D_JOINT_IDS.filter(
      (id) => COLABONE_POSE_3D_JOINT_META[id].isFinger && COLABONE_POSE_3D_JOINT_META[id].side === "left",
    );
    const rightFingers = COLABONE_POSE_3D_JOINT_IDS.filter(
      (id) => COLABONE_POSE_3D_JOINT_META[id].isFinger && COLABONE_POSE_3D_JOINT_META[id].side === "right",
    );
    expect(leftFingers.length).toBe(15);
    expect(rightFingers.length).toBe(15);

    for (const id of COLABONE_POSE_3D_JOINT_IDS) {
      const meta = COLABONE_POSE_3D_JOINT_META[id];
      expect(meta.limits.x[0]).toBeLessThanOrEqual(meta.limits.x[1]);
      expect(meta.limits.y[0]).toBeLessThanOrEqual(meta.limits.y[1]);
      expect(meta.limits.z[0]).toBeLessThanOrEqual(meta.limits.z[1]);
      if (meta.parent !== null) {
        expect(COLABONE_POSE_3D_JOINT_META[meta.parent]).toBeDefined();
      }
    }
  });

  it("clamps rotations to anatomical limits and round-trips compact state cleanly", () => {
    // Knees cannot hyperextend negatively
    const clampedKnee = clampColabOneJointRotation("leftShin", [-1.2, 5, -5]);
    expect(clampedKnee[0]).toBe(0);
    expect(clampedKnee[1]).toBeLessThanOrEqual(0.4);
    expect(clampedKnee[2]).toBeGreaterThanOrEqual(-0.2);

    const raw = createDefaultColabOnePose3DState("female");
    raw.joints.head = [0.234567, -0.456789, 0.123456];
    const compact = compactColabOnePose3DState(raw);
    const parsed = normalizeColabOnePose3DState(JSON.parse(JSON.stringify(compact)));
    expect(parsed.bodyType).toBe("female");
    expect(parsed.joints.head).toEqual([0.235, -0.457, 0.123]);
  });

  it("mirrors poses symmetrically across left/right as an involution", () => {
    const pose = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "three_quarter_left")!.build("female");
    const mirrored = mirrorColabOnePose3DState(pose);
    expect(mirrored.joints.hips?.[1]).toBeCloseTo(-(pose.joints.hips?.[1] ?? 0), 3);
    expect(mirrored.joints.rightUpperArm?.[2]).toBeCloseTo(-(pose.joints.leftUpperArm?.[2] ?? 0), 3);
    expect(mirrored.joints.rightIndex1?.[2]).toBeCloseTo(-(pose.joints.leftIndex1?.[2] ?? 0), 3);

    const twice = mirrorColabOnePose3DState(mirrored);
    expect(twice.joints.hips).toEqual(pose.joints.hips);
    expect(twice.joints.leftUpperArm).toEqual(pose.joints.leftUpperArm);
    expect(twice.joints.leftIndex2).toEqual(pose.joints.leftIndex2);
  });

  it("controls individual finger curl, spread, and all 10 hand gesture presets cleanly", () => {
    let state = createDefaultColabOnePose3DState("female");
    state = setColabOneHandFingerCurl(state, "left", "index", 0.85);
    expect(getColabOneHandFingerCurl(state, "left", "index")).toBeGreaterThan(0.75);

    state = setColabOneHandFingerCurl(state, "right", "thumb", 0.9);
    expect(getColabOneHandFingerCurl(state, "right", "thumb")).toBeGreaterThan(0.75);

    state = setColabOneHandSpread(state, "left", 0.8);
    expect(getColabOneHandSpread(state, "left")).toBeGreaterThan(0.65);

    for (const preset of COLABONE_POSE_3D_HAND_PRESETS) {
      const applied = applyColabOneHandGestureJoints(state, "both", preset.leftJoints);
      const [lIdx1] = getColabOneFingerJointIds("left", "index");
      const [rIdx1] = getColabOneFingerJointIds("right", "index");
      // Left and right Z flexion should be opposite sign when mirrored onto both hands
      expect((applied.joints[lIdx1]?.[2] ?? 0) + (applied.joints[rIdx1]?.[2] ?? 0)).toBeCloseTo(0, 2);
    }
  });

  it("infers front, side, back, and close-up detail views accurately from 3D orientation and camera", () => {
    const front = createDefaultColabOnePose3DState("female");
    expect(inferColabOnePose3DView(front)).toBe("front");

    const backCam = createDefaultColabOnePose3DState("female");
    backCam.camera.azimuth = Math.PI;
    expect(inferColabOnePose3DView(backCam)).toBe("back");

    const sideCam = createDefaultColabOnePose3DState("female");
    sideCam.camera.azimuth = Math.PI / 2;
    expect(inferColabOnePose3DView(sideCam)).toBe("side");

    const backTorso = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "back_glance")!.build("female");
    expect(inferColabOnePose3DView(backTorso)).toBe("back");

    const closeup = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "chin_rest_closeup")!.build("female");
    expect(inferColabOnePose3DView(closeup)).toBe("detail");
  });

  it("builds all 4 body types, solves 2-bone arm/leg IK accurately without inverting joints, and snaps to ground", () => {
    const rig = new ColabOnePose3DRig("female");
    try {
      const meshCounts: Record<string, number> = {};
      for (const bt of ["female", "male", "child", "toddler"] as const) {
        const s = createDefaultColabOnePose3DState(bt);
        rig.applyState(s);
        expect(rig.joints.size).toBe(51);
        expect(rig.selectableMeshes.length).toBeGreaterThan(70);
        meshCounts[bt] = rig.selectableMeshes.length;
      }
      // Pediatric rigs omit the adult dorsal hand ridge (2 meshes) and toddler also omits the clavicle bar
      expect(meshCounts.child).toBeLessThan(meshCounts.female);
      expect(meshCounts.toddler).toBeLessThan(meshCounts.child);

      // Test Left Arm 2-bone IK reaching a front-raised hand target
      const base = createDefaultColabOnePose3DState("female");
      const armTarget = new THREE.Vector3(0.24, 1.32, 0.28);
      const solvedArm = rig.solveLimbIK(base, "leftArm", armTarget);
      rig.applyState(solvedArm);
      const achievedHand = rig.getJointWorldPosition("leftHand");
      expect(achievedHand.distanceTo(armTarget)).toBeLessThan(0.03);
      // Elbow flexion must stay anatomically negative or near-zero
      expect(solvedArm.joints.leftForearm?.[0] ?? 0).toBeLessThanOrEqual(0.09);

      // Test Right Leg 2-bone IK lifting foot forward-up
      const legTarget = new THREE.Vector3(-0.14, 0.32, 0.34);
      const solvedLeg = rig.solveLimbIK(base, "rightLeg", legTarget);
      rig.applyState(solvedLeg);
      const achievedFoot = rig.getJointWorldPosition("rightFoot");
      expect(achievedFoot.distanceTo(legTarget)).toBeLessThan(0.035);
      // Knee flexion must never go negative (no backward hyperextension)
      expect(solvedLeg.joints.rightShin?.[0] ?? 0).toBeGreaterThanOrEqual(0);

      // Test ground snap places lowest foot cleanly near y = 0
      const floating = createDefaultColabOnePose3DState("female");
      floating.rootPosition = [0, 0.35, 0];
      const grounded = rig.snapStateToGround(floating);
      rig.applyState(grounded);
      const box = new THREE.Box3().setFromObject(rig.root);
      expect(Math.abs(box.min.y)).toBeLessThan(0.015);
    } finally {
      rig.dispose();
    }
  });

  it("validates all 12 body starter presets, camera presets, and aspect ratio helpers", () => {
    expect(COLABONE_POSE_3D_BODY_PRESETS.length).toBe(12);
    expect(COLABONE_POSE_3D_HAND_PRESETS.length).toBe(10);
    expect(COLABONE_POSE_3D_CAMERA_PRESETS.length).toBe(12);
    for (const preset of COLABONE_POSE_3D_BODY_PRESETS) {
      const built = preset.build("female");
      const norm = normalizeColabOnePose3DState(built);
      expect(norm.version).toBe(1);
      expect(norm.presetId).toBe(preset.id);
    }
    expect(resolveColabOnePose3DAspect("3x4_2k")).toMatchObject({ exportWidth: 960, exportHeight: 1280 });
    expect(resolveColabOnePose3DAspect("1x1_2k")).toMatchObject({ exportWidth: 1024, exportHeight: 1024 });
    expect(resolveColabOnePose3DAspect("2x3_2k")).toMatchObject({ exportWidth: 864, exportHeight: 1296 });
  });

  it("integrates pose3d shots with 12 independent slots, catalog hiding, and media pruning", () => {
    expect(COLABONE_FASHION_MAX_POSE_3D).toBe(12);
    expect(COLABONE_FASHION_POSE_3D_SLOT_KEYS.length).toBe(12);
    for (const key of COLABONE_FASHION_POSE_3D_SLOT_KEYS) {
      expect(COLABONE_FASHION_MANAGED_FIELD_KEYS.has(key)).toBe(true);
    }

    const picked = pickColabOneNextFashionPose3dSlotKeys(
      ["pipeline.pose_3d_1", "pipeline.pose_3d_2"],
      2,
    );
    expect(picked).toEqual(["pipeline.pose_3d_3", "pipeline.pose_3d_4"]);

    const poseData = createDefaultColabOnePose3DState("child");
    const serialized = serializeColabOneFashionPoseShots([
      {
        kind: "pose3d",
        slot_key: "pipeline.pose_3d_1",
        view: "front",
        note: "轻提裙摆",
        label: "童模挥手",
        pose_data: poseData,
      },
      { kind: "preset", preset_id: "pose_1" },
    ]);
    const parsed = parseColabOneFashionPoseShots(serialized);
    expect(parsed).toHaveLength(2);
    expect(parsed![0]).toMatchObject({
      kind: "pose3d",
      slot_key: "pipeline.pose_3d_1",
      view: "front",
      note: "轻提裙摆",
      label: "童模挥手",
    });
    expect(parsed![0].kind === "pose3d" && parsed![0].pose_data?.bodyType).toBe("child");

    // Active media includes pipeline.pose_3d_1 -> preserved
    const resolvedWithMedia = resolveColabOneFashionPoseShotsFromValues(
      { [COLABONE_FASHION_POSE_SHOTS_KEY]: serialized },
      ["pipeline.pose_3d_1"],
    );
    expect(resolvedWithMedia).toHaveLength(2);

    // Missing media -> pose3d shot pruned cleanly while preset remains
    const pruned = pruneColabOneFashionPoseShotsForMedia(serialized, []);
    const reparsed = parseColabOneFashionPoseShots(pruned);
    expect(reparsed).toEqual([{ kind: "preset", preset_id: "pose_1" }]);

    // If ONLY stale pose3d shots existed and all media vanished => resets to "" for default pack fallback
    const only3d = serializeColabOneFashionPoseShots([
      { kind: "pose3d", slot_key: "pipeline.pose_3d_1", view: "front", note: "" },
    ]);
    expect(pruneColabOneFashionPoseShotsForMedia(only3d, [])).toBe("");
  });

  it("grounds all 48 body preset x bodyType combinations on y=0 and verifies anatomical FK placement", () => {
    const rig = new ColabOnePose3DRig("female");
    try {
      for (const bt of ["female", "male", "child", "toddler"] as const) {
        // Neutral standing pose rests flush on the ground plane
        const neutral = createDefaultColabOnePose3DState(bt);
        expect(neutral.presetId).toBeUndefined();
        rig.applyState(neutral);
        const neutralBox = new THREE.Box3().setFromObject(rig.root);
        expect(Math.abs(neutralBox.min.y), `neutral ${bt} ground`).toBeLessThan(0.015);

        // Every body preset across all 4 body types rests flush on y=0
        for (const preset of COLABONE_POSE_3D_BODY_PRESETS) {
          const s = preset.build(bt);
          rig.applyState(s);
          const box = new THREE.Box3().setFromObject(rig.root);
          expect(Math.abs(box.min.y), `${preset.id} (${bt}) minY=${box.min.y}`).toBeLessThan(0.025);
        }
      }

      // Crossed arms places both hands in front of the torso (z > 0)
      const crossed = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "crossed_arms")!.build("female");
      rig.applyState(crossed);
      expect(rig.getJointWorldPosition("leftHand").z).toBeGreaterThan(0.05);
      expect(rig.getJointWorldPosition("rightHand").z).toBeGreaterThan(0.05);

      // Hands on hips places both hands near hip height and not behind back
      const hipsPose = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "hands_on_hips")!.build("female");
      rig.applyState(hipsPose);
      const lHandHips = rig.getJointWorldPosition("leftHand");
      const rHandHips = rig.getJointWorldPosition("rightHand");
      expect(lHandHips.z).toBeGreaterThan(-0.1);
      expect(rHandHips.z).toBeGreaterThan(-0.1);
      expect(lHandHips.y).toBeGreaterThan(0.75);
      expect(rHandHips.y).toBeGreaterThan(0.75);

      // Chin-rest close-up brings left hand close to the head/jaw
      const chinPose = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "chin_rest_closeup")!.build("female");
      rig.applyState(chinPose);
      const chinHead = rig.getJointWorldPosition("head");
      const chinHand = rig.getJointWorldPosition("leftHand");
      expect(chinHand.distanceTo(chinHead)).toBeLessThan(0.28);

      // Hand presets: pinch_skirt & heart_pinch bring thumb tip close to index tip; orchid brings thumb near middle
      const base = createDefaultColabOnePose3DState("female");
      for (const gestureId of ["pinch_skirt", "heart_pinch"] as const) {
        const preset = COLABONE_POSE_3D_HAND_PRESETS.find((h) => h.id === gestureId)!;
        rig.applyState(applyColabOneHandGestureJoints(base, "left", preset.leftJoints));
        const thumbPos = rig.getJointWorldPosition("leftThumb3");
        const indexPos = rig.getJointWorldPosition("leftIndex3");
        expect(thumbPos.distanceTo(indexPos), `${gestureId} thumb-index dist`).toBeLessThan(0.06);
      }
      const orchid = COLABONE_POSE_3D_HAND_PRESETS.find((h) => h.id === "orchid")!;
      rig.applyState(applyColabOneHandGestureJoints(base, "left", orchid.leftJoints));
      expect(
        rig.getJointWorldPosition("leftThumb3").distanceTo(rig.getJointWorldPosition("leftMiddle3")),
      ).toBeLessThan(0.06);
    } finally {
      rig.dispose();
    }
  });

  it("places head gaze handle in front of head, avoids look-at pitch jump, and preserves >90deg Euler branches", () => {
    const rig = new ColabOnePose3DRig("female");
    try {
      const base = createDefaultColabOnePose3DState("female");
      rig.applyState(base);
      const headPos = rig.getJointWorldPosition("head");
      const out = new THREE.Vector3();
      const returned = rig.getHeadGazeHandleWorldPosition(out);
      expect(returned).toBe(out);
      // Must be in front of the head (never buried at origin/hips)
      expect(out.y).toBeGreaterThan(1.3);
      expect(out.z).toBeGreaterThan(headPos.z + 0.15);

      // Dragging gaze directly on the resting handle produces zero pitch jump
      const lookResting = rig.solveHeadLookAt(base, out.clone());
      expect(Math.abs(lookResting.joints.head?.[0] ?? 0)).toBeLessThan(0.05);
      expect(Math.abs(lookResting.joints.neck?.[0] ?? 0)).toBeLessThan(0.05);

      // Dual-branch Euler unwrapping preserves back_glance (|hips.y| > 90 deg) without clamping to +-90 deg
      const back = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "back_glance")!.build("female");
      const hipsRot = back.joints.hips!;
      const eulerFromQuat = new THREE.Euler().setFromQuaternion(
        new THREE.Quaternion().setFromEuler(new THREE.Euler(hipsRot[0], hipsRot[1], hipsRot[2], "XYZ")),
        "XYZ",
      );
      const unwrapped = unwrapAndClampColabOneJointRotation(
        "hips",
        [eulerFromQuat.x, eulerFromQuat.y, eulerFromQuat.z],
        hipsRot,
      );
      expect(Math.abs(unwrapped[1])).toBeGreaterThan(2.2);
      expect(Math.abs(unwrapped[0])).toBeLessThan(0.5);

      // NaN/Infinity camera values normalize to safe default ranges instead of 0
      const broken = normalizeColabOnePose3DState({
        bodyType: "female",
        camera: {
          azimuth: Number.NaN,
          polar: Number.POSITIVE_INFINITY,
          distance: Number.NaN,
          target: [Number.NaN, Number.NaN, Number.NaN],
          fov: Number.NaN,
        },
      });
      expect(broken.camera.fov).toBeGreaterThanOrEqual(20);
      expect(broken.camera.distance).toBeGreaterThanOrEqual(0.4);
      expect(broken.camera.polar).toBeGreaterThanOrEqual(0.12);

      // Switching bodyType clears stale selectedJoint so re-selecting cleanly re-highlights
      rig.setSelectedJoint("head");
      rig.applyState(createDefaultColabOnePose3DState("male"));
      expect(() => rig.setSelectedJoint("head")).not.toThrow();
    } finally {
      rig.dispose();
    }
  });

  it("solves oblique head gaze without roll distortion, keeps hand close-up clear of torso, and handles collinear IK poles", () => {
    const rig = new ColabOnePose3DRig("female");
    try {
      // 1. Oblique head look-at (sideways + upward): strictly idempotent over 10 continuous drag frames (no roll runaway)
      //    and stable looking straight down (no left/right oscillation).
      const base = createDefaultColabOnePose3DState("female");
      rig.applyState(base);
      const eyeStart = rig.joints
        .get("head")!
        .localToWorld(new THREE.Vector3(0, 0.11 * 0.9, 0));
      const obliqueTarget = eyeStart.clone().add(new THREE.Vector3(0.7, 0.45, 0.25));
      let looked = base;
      for (let i = 0; i < 10; i += 1) {
        looked = rig.solveHeadLookAt(looked, obliqueTarget);
      }
      rig.applyState(looked);
      const headQuat = rig.joints.get("head")!.getWorldQuaternion(new THREE.Quaternion());
      const headForward = new THREE.Vector3(0, 0, 1).applyQuaternion(headQuat).normalize();
      const headUp = new THREE.Vector3(0, 1, 0).applyQuaternion(headQuat).normalize();
      const desiredDir = obliqueTarget.clone().sub(eyeStart).normalize();
      expect(headForward.dot(desiredDir)).toBeGreaterThan(0.95);
      expect(headUp.y).toBeGreaterThan(0.8);

      // Straight downward gaze must not oscillate left/right across repeated frames
      const downTarget = eyeStart.clone().add(new THREE.Vector3(0, -1.0, 0.001));
      let downState = base;
      for (let i = 0; i < 6; i += 1) {
        downState = rig.solveHeadLookAt(downState, downTarget);
        expect(Math.abs(downState.joints.head?.[1] ?? 0)).toBeLessThan(0.1);
      }

      // 2. Hand close-up camera stays unobstructed across all 12 presets x 3 body types x both hands,
      //    keeps a front-facing view on default standing pose (never flipping behind the mannequin),
      //    and remains clear even on behind-the-back poses.
      const ray = new THREE.Raycaster();
      const verifyHandCam = (pose: ReturnType<typeof createDefaultColabOnePose3DState>, label: string, expectFront = false) => {
        rig.applyState(pose);
        for (const side of ["left", "right"] as const) {
          const cam = rig.getHandCloseUpCamera(side);
          const target = new THREE.Vector3(...cam.target);
          const sinP = Math.sin(cam.polar);
          const camPos = new THREE.Vector3(
            target.x + cam.distance * sinP * Math.sin(cam.azimuth),
            target.y + cam.distance * Math.cos(cam.polar),
            target.z + cam.distance * sinP * Math.cos(cam.azimuth),
          );
          expect(camPos.y, `${label} ${side} above floor`).toBeGreaterThanOrEqual(0.11);
          if (expectFront) {
            expect(Math.abs(cam.azimuth), `${label} ${side} front hemisphere`).toBeLessThan(Math.PI * 0.55);
          }
          const prefix = side === "left" ? "left" : "right";
          const occluders = rig.selectableMeshes.filter((m) => {
            const j = String(m.userData.jointId || "");
            return (
              j !== `${prefix}Hand` &&
              !j.startsWith(`${prefix}Thumb`) &&
              !j.startsWith(`${prefix}Index`) &&
              !j.startsWith(`${prefix}Middle`) &&
              !j.startsWith(`${prefix}Ring`) &&
              !j.startsWith(`${prefix}Pinky`)
            );
          });
          ray.set(camPos, target.clone().sub(camPos).normalize());
          ray.near = 0.01;
          ray.far = Math.max(0.02, cam.distance - 0.025);
          expect(ray.intersectObjects(occluders, false).length, `${label} ${side} unobstructed`).toBe(0);
        }
      };

      for (const bt of ["female", "male", "child"] as const) {
        verifyHandCam(createDefaultColabOnePose3DState(bt), `default-${bt}`, true);
        for (const preset of COLABONE_POSE_3D_BODY_PRESETS) {
          verifyHandCam(preset.build(bt), `${preset.id}-${bt}`);
        }
      }
      const behindBack = createDefaultColabOnePose3DState("female");
      behindBack.joints.leftUpperArm = [0.6, -1.2, 0.3];
      behindBack.joints.leftForearm = [-1.4, -0.5, 0];
      verifyHandCam(behindBack, "behind-back-female");

      // 3. Collinear worldPoleHint never produces NaN or zero-basis snap
      rig.applyState(base);
      const shoulderPos = rig.getJointWorldPosition("leftUpperArm");
      const handTarget = shoulderPos.clone().add(new THREE.Vector3(0.18, -0.26, 0.22));
      const collinearHint = shoulderPos.clone().lerp(handTarget, 0.5);
      const solved = rig.solveLimbIK(base, "leftArm", handTarget, collinearHint);
      rig.applyState(solved);
      expect(rig.getJointWorldPosition("leftHand").distanceTo(handTarget)).toBeLessThan(0.03);
      for (const val of solved.joints.leftUpperArm ?? [0, 0, 0]) {
        expect(Number.isFinite(val)).toBe(true);
      }
    } finally {
      rig.dispose();
    }
  });

  it("strips frontend-only pose_data when serializing comfyui.run overrides while keeping shot metadata", () => {
    const poseData = COLABONE_POSE_3D_BODY_PRESETS[0]!.build("female");
    const serialized = serializeColabOneFashionPoseShots([
      {
        kind: "pose3d",
        slot_key: "pipeline.pose_3d_1",
        view: "front",
        note: "自然站姿",
        label: "正面站姿",
        pose_data: poseData,
      },
      { kind: "preset", preset_id: "pose_1" },
    ]);
    const wf = {
      id: "fashion-tryon-h3",
      name: "Fashion",
      description: "",
      source: "builtin" as const,
      min_vram_mib: 16384,
      node_count: 10,
      fields: [
        {
          key: COLABONE_FASHION_POSE_SHOTS_KEY,
          node_id: "pipeline",
          input_name: "pose_shots",
          label: "Pose Shots",
          field_type: "text" as const,
          default: "",
        },
        {
          key: "pipeline.pose_3d_1",
          node_id: "pipeline",
          input_name: "pose_3d_1",
          label: "3D Pose 1",
          field_type: "image" as const,
          default: "",
        },
      ],
    };
    const { overrides, inputs } = buildColabOneWorkflowOverrides(
      wf,
      {
        [COLABONE_FASHION_POSE_SHOTS_KEY]: serialized,
        "pipeline.pose_3d_1": "pose3d_1.png",
      },
      wf.fields,
      { uploadedInputIds: { "pipeline.pose_3d_1": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" } },
    );
    expect(inputs["pipeline.pose_3d_1"]).toBe("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa");
    const wireRaw = String(overrides[COLABONE_FASHION_POSE_SHOTS_KEY] || "");
    expect(wireRaw).not.toContain("pose_data");
    const wireParsed = JSON.parse(wireRaw);
    expect(wireParsed).toHaveLength(2);
    expect(wireParsed[0]).toMatchObject({
      kind: "pose3d",
      slot_key: "pipeline.pose_3d_1",
      view: "front",
      note: "自然站姿",
      label: "正面站姿",
    });
    expect(typeof wireParsed[0].pose_summary).toBe("string");
    expect(wireParsed[0].pose_summary.length).toBeGreaterThan(30);
    expect(wireParsed[1]).toEqual({ kind: "preset", preset_id: "pose_1" });
  });

  it("produces strictly outward-pointing normals and welded seam continuity on every tapered LatheGeometry mesh", () => {
    const rig = new ColabOnePose3DRig("female");
    try {
      let latheCount = 0;
      let checkedVertices = 0;
      let checkedSeams = 0;
      rig.root.traverse((obj) => {
        if (!(obj instanceof THREE.Mesh)) return;
        if (!(obj.geometry instanceof THREE.LatheGeometry)) return;
        latheCount += 1;
        const pos = obj.geometry.attributes.position;
        const norm = obj.geometry.attributes.normal;
        expect(pos).toBeDefined();
        expect(norm).toBeDefined();
        const params = obj.geometry.parameters;
        const ringStride = params.points.length;
        const segments = params.segments;
        for (let i = 0; i < pos!.count; i++) {
          const vx = pos!.getX(i);
          const vz = pos!.getZ(i);
          const r = Math.hypot(vx, vz);
          if (r < 0.002) continue; // skip pole caps
          const nx = norm!.getX(i);
          const nz = norm!.getZ(i);
          const radialDot = nx * vx + nz * vz;
          expect(radialDot).toBeGreaterThan(0);
          checkedVertices += 1;
        }
        // Welded LatheGeometry seam at phi = 0 and phi = 2*pi must share identical normals (0deg crease).
        for (let row = 0; row < ringStride; row++) {
          const i0 = row;
          const i1 = segments * ringStride + row;
          const vx = pos!.getX(i0);
          const vz = pos!.getZ(i0);
          if (Math.hypot(vx, vz) < 0.002) continue;
          const dot =
            norm!.getX(i0) * norm!.getX(i1) +
            norm!.getY(i0) * norm!.getY(i1) +
            norm!.getZ(i0) * norm!.getZ(i1);
          expect(dot).toBeGreaterThan(0.9999);
          checkedSeams += 1;
        }
      });
      // 4 upper/lower arms + 4 upper/lower legs + 30 finger phalanges = 38 LatheGeometry limbs
      expect(latheCount).toBe(38);
      expect(checkedVertices).toBeGreaterThan(2000);
      expect(checkedSeams).toBeGreaterThan(150);
    } finally {
      rig.dispose();
    }
  });

  it("deterministically compiles rich English pose semantics for mid-air split, grounded split, peace sign, and rear glance", () => {
    // 1. Wide mid-air horizontal split with outstretched arms (matching real user split pose).
    const midAirSplit = normalizeColabOnePose3DState({
      version: 1,
      bodyType: "female",
      rootPosition: [0, 0, 0],
      joints: {
        leftUpperArm: [0.177, 0.172, 1.094],
        leftForearm: [-0.273, 0, 0],
        rightUpperArm: [-0.036, -0.398, -1.416],
        rightForearm: [-0.637, 0, 0],
        leftThigh: [-0.075, -0.18, 1.402],
        leftShin: [0.215, 0, 0],
        rightThigh: [-0.389, 0.53, -1.271],
        rightShin: [0.215, 0, 0],
      },
      camera: { azimuth: 0.477, polar: 1.2, distance: 3.302, target: [0, 0.877, 0], fov: 34 },
    });
    const splitDesc = describeColabOnePose3DState(midAirSplit, 0.75);
    expect(splitDesc).toContain("Full-body");
    expect(splitDesc).toContain("mid-air horizontal straddle split jump");
    expect(splitDesc).toContain("both arms outstretched wide horizontally");
    expect(splitDesc).toContain("slightly high-angle");

    // Wide split at tight horizontal portrait aspect must remain full-body (vertical ny check, not nx).
    const tightSplit = normalizeColabOnePose3DState({
      ...midAirSplit,
      camera: { ...midAirSplit.camera, distance: 2.75 },
    });
    expect(describeColabOnePose3DState(tightSplit, 0.5625)).toMatch(/^Full-body /);

    // 2. Grounded horizontal split after snapStateToGround -> resting on the ground (NOT mid-air).
    const rig = new ColabOnePose3DRig("female");
    try {
      const groundedSplit = rig.snapStateToGround(midAirSplit);
      const groundedDesc = describeColabOnePose3DState(groundedSplit, 0.75);
      expect(groundedDesc).toContain("horizontal straddle split resting on the ground");
      expect(groundedDesc).not.toContain("mid-air");
    } finally {
      rig.dispose();
    }

    // 3. Peace / V-sign finger gesture on left hand.
    const peacePreset = COLABONE_POSE_3D_HAND_PRESETS.find((p) => p.id === "peace")!;
    const peaceState = applyColabOneHandGestureJoints(
      createDefaultColabOnePose3DState("female"),
      "left",
      peacePreset.leftJoints,
    );
    const peaceDesc = describeColabOnePose3DState(peaceState, 0.75);
    expect(peaceDesc).toContain("a peace/V-sign");

    // 4. Rear view with over-the-shoulder glance back (body already turned 162deg away from camera).
    const backGlance = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "back_glance")!.build("female");
    const rearDesc = describeColabOnePose3DState(backGlance, 0.75);
    expect(rearDesc).toContain("in a rear three-quarter back view");
    expect(rearDesc).toContain("over the shoulder");

    // 5. Seated editorial pose -> detects seated thighs + bent knees + hands on lap.
    const seated = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "seated_editorial")!.build("female");
    const seatedDesc = describeColabOnePose3DState(seated, 0.75);
    expect(seatedDesc).toContain("seated posture");
  });

  it("classifies all 10 hand presets, body presets across all 3 body types, deep bow, kneel, squat, and camera crops accurately", () => {
    // 1. All 10 hand gesture presets + proper indefinite articles + lowered pinch vs raised OK
    const handExpectations: Record<string, string> = {
      relaxed: "a relaxed open hand",
      pinch_skirt: "a delicate thumb-and-index pinch gesture",
      open_palm: "an open hand with five fingers spread wide apart",
      fist: "a closed fist",
      peace: "a peace/V-sign gesture",
      point: "a pointing gesture",
      hip_rest: "a relaxed open hand",
      chin_touch: "a delicate open hand",
      heart_pinch: "a finger-heart pinch gesture",
      orchid: "a graceful orchid hand gesture",
    };
    const baseFemale = createDefaultColabOnePose3DState("female");
    for (const preset of COLABONE_POSE_3D_HAND_PRESETS) {
      const applied = applyColabOneHandGestureJoints(baseFemale, "both", preset.leftJoints);
      const desc = describeColabOnePose3DState(applied, 0.75);
      expect(desc, `hand preset ${preset.id}`).toContain(handExpectations[preset.id]!);
      expect(desc).not.toMatch(/\ba (?:open|OK|orchid)\b/i);
    }

    // Raised pinch_skirt hand above chest -> OK gesture with "an OK gesture"
    const raisedOk = applyColabOneHandGestureJoints(
      {
        ...baseFemale,
        joints: {
          ...baseFemale.joints,
          leftUpperArm: [-2.1, 0, 0.2],
          leftForearm: [-0.3, 0, 0],
        },
      },
      "left",
      COLABONE_POSE_3D_HAND_PRESETS.find((p) => p.id === "pinch_skirt")!.leftJoints,
    );
    expect(describeColabOnePose3DState(raisedOk, 0.75)).toContain("an OK gesture");

    // 4-finger fist with half-curled thumb (0.4) -> closed fist (never relaxed open hand)
    let halfThumbFist = createDefaultColabOnePose3DState("female");
    for (const finger of ["index", "middle", "ring", "pinky"] as const) {
      halfThumbFist = setColabOneHandFingerCurl(halfThumbFist, "left", finger, 0.9);
    }
    halfThumbFist = setColabOneHandFingerCurl(halfThumbFist, "left", "thumb", 0.4);
    expect(describeColabOnePose3DState(halfThumbFist, 0.75)).toContain("left hand in a closed fist");

    // 2. Body presets across female, male, child: hands_on_hips, kids_wave, crossed_arms, seated_editorial, and no duplicate relaxed arms
    for (const bt of ["female", "male", "child"] as const) {
      const hipsDesc = describeColabOnePose3DState(
        COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "hands_on_hips")!.build(bt),
        0.75,
      );
      expect(hipsDesc, `hands_on_hips (${bt})`).toContain("both hands resting on hips");

      const kidsWaveDesc = describeColabOnePose3DState(
        COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "kids_wave")!.build(bt),
        0.75,
      );
      expect(kidsWaveDesc, `kids_wave (${bt})`).toContain("right hand resting on the hip");

      const crossedDesc = describeColabOnePose3DState(
        COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "crossed_arms")!.build(bt),
        0.75,
      );
      expect(crossedDesc, `crossed_arms (${bt})`).toContain("both arms folded and crossed across the chest");

      const seatedDesc = describeColabOnePose3DState(
        COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "seated_editorial")!.build(bt),
        0.75,
      );
      expect(seatedDesc, `seated_editorial (${bt})`).toContain("seated posture");
      expect(seatedDesc, `seated_editorial (${bt})`).toContain("on the lap");

      for (const preset of COLABONE_POSE_3D_BODY_PRESETS) {
        const desc = describeColabOnePose3DState(preset.build(bt), 0.75);
        expect(desc).not.toContain("left arm relaxed down at side; right arm relaxed down at side");
      }
    }

    // 3. Child three_quarter camera preset -> "Three-quarter knee-up" (no floating-point boundary miss)
    const threeQCam = COLABONE_POSE_3D_CAMERA_PRESETS.find((c) => c.id === "three_quarter")!;
    const childThreeQ = createDefaultColabOnePose3DState("child");
    childThreeQ.camera = threeQCam.apply(childThreeQ.camera, "child");
    expect(describeColabOnePose3DState(childThreeQ, 0.75)).toMatch(/^Three-quarter knee-up /);

    // 4. Telephoto narrow FOV -> detects close-up / three-quarter crop via FOV-normalized effDist
    const telephoto = createDefaultColabOnePose3DState("female");
    telephoto.camera.fov = 20;
    telephoto.camera.distance = 2.6;
    expect(describeColabOnePose3DState(telephoto, 0.75)).not.toMatch(/^Full-body /);

    // 5. Lower-body shoe/hem crop -> "Lower-body"
    const lowerCrop = createDefaultColabOnePose3DState("female");
    lowerCrop.camera.target = [0, 0.25, 0];
    lowerCrop.camera.distance = 1.65;
    expect(describeColabOnePose3DState(lowerCrop, 0.75)).toMatch(/^Lower-body /);

    // 6. Deep forward bow past 90 degrees stays forward-facing + "torso bending deeply forward"
    const deepBow = normalizeColabOnePose3DState({
      ...baseFemale,
      joints: {
        hips: [1.05, 0, 0],
        spine: [0.45, 0, 0],
        chest: [0.35, 0, 0],
      },
    });
    const bowDesc = describeColabOnePose3DState(deepBow, 0.75);
    expect(bowDesc).toContain("torso bending deeply forward");
    expect(bowDesc).toContain("facing directly forward");

    // 7. Side-profile lateral torso tilt (invisible in camRight screen projection) uses body-local tilt fallback
    const sideTilt = normalizeColabOnePose3DState({
      ...baseFemale,
      joints: { spine: [0, 0, 0.3], chest: [0, 0, 0.25] },
      camera: { ...baseFemale.camera, azimuth: Math.PI / 2 },
    });
    expect(describeColabOnePose3DState(sideTilt, 0.75)).toContain("torso tilting sideways");

    // 8. Kneeling on both knees & deep squat vs seated
    const rig = new ColabOnePose3DRig("female");
    try {
      const kneelingRaw = normalizeColabOnePose3DState({
        ...baseFemale,
        joints: {
          leftThigh: [0.05, 0, 0],
          rightThigh: [0.05, 0, 0],
          leftShin: [1.55, 0, 0],
          rightShin: [1.55, 0, 0],
        },
      });
      const kneeling = rig.snapStateToGround(kneelingRaw);
      expect(describeColabOnePose3DState(kneeling, 0.75)).toContain("kneeling posture on both knees");

      const deepSquatRaw = normalizeColabOnePose3DState({
        ...baseFemale,
        joints: {
          leftThigh: [-1.85, 0, 0.15],
          rightThigh: [-1.85, 0, -0.15],
          leftShin: [2.25, 0, 0],
          rightShin: [2.25, 0, 0],
        },
      });
      const deepSquat = rig.snapStateToGround(deepSquatRaw);
      expect(describeColabOnePose3DState(deepSquat, 0.75)).toContain("low crouching or squatting posture");
    } finally {
      rig.dispose();
    }

    // 9. Camera distance up to 9.0 survives normalization (wide splits on narrow portrait mobile)
    const farCam = normalizeColabOnePose3DState({
      ...baseFemale,
      camera: { ...baseFemale.camera, distance: 8.8 },
    });
    expect(farCam.camera.distance).toBe(8.8);
  });

  it("recomputes fresh pose_summary from pose_data against active aspect_preset and sanitizes control/bidi chars safely", () => {
    const poseData = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === "hands_on_hips")!.build("female");
    const staleSerialized = serializeColabOneFashionPoseShots([
      {
        kind: "pose3d",
        slot_key: "pipeline.pose_3d_1",
        view: "front",
        note: "",
        pose_summary: "STALE SUMMARY THAT MUST BE REPLACED",
        pose_data: poseData,
      },
      {
        kind: "pose3d",
        slot_key: "pipeline.pose_3d_2",
        view: "front",
        note: "",
        pose_summary: "Fallback summary when pose_data is absent.",
      },
    ]);
    const wf = {
      id: "fashion-tryon-h3",
      name: "Fashion",
      description: "",
      source: "builtin" as const,
      min_vram_mib: 16384,
      node_count: 10,
      fields: [
        {
          key: COLABONE_FASHION_POSE_SHOTS_KEY,
          node_id: "pipeline",
          input_name: "pose_shots",
          label: "Pose Shots",
          field_type: "text" as const,
          default: "",
        },
        {
          key: "pipeline.aspect_preset",
          node_id: "pipeline",
          input_name: "aspect_preset",
          label: "Aspect",
          field_type: "select" as const,
          default: "1x1_2k",
        },
        {
          key: "pipeline.pose_3d_1",
          node_id: "pipeline",
          input_name: "pose_3d_1",
          label: "3D Pose 1",
          field_type: "image" as const,
          default: "",
        },
        {
          key: "pipeline.pose_3d_2",
          node_id: "pipeline",
          input_name: "pose_3d_2",
          label: "3D Pose 2",
          field_type: "image" as const,
          default: "",
        },
      ],
    };

    const { overrides } = buildColabOneWorkflowOverrides(
      wf,
      {
        [COLABONE_FASHION_POSE_SHOTS_KEY]: staleSerialized,
        "pipeline.pose_3d_1": "p1.png",
        "pipeline.pose_3d_2": "p2.png",
      },
      wf.fields,
      {
        uploadedInputIds: {
          "pipeline.pose_3d_1": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
          "pipeline.pose_3d_2": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        },
      },
    );
    const wireParsed = JSON.parse(String(overrides[COLABONE_FASHION_POSE_SHOTS_KEY] || "[]"));
    expect(wireParsed[0].pose_summary).not.toContain("STALE SUMMARY");
    expect(wireParsed[0].pose_summary).toContain("both hands resting on hips");
    expect(wireParsed[0].body_type).toBe("female");
    expect(wireParsed[0].pose_data).toBeUndefined();
    expect(wireParsed[1].pose_summary).toBe("Fallback summary when pose_data is absent.");

    // Control / bidi / BOM stripping + surrogate-safe Unicode code-point truncation
    const dirtySummary = `\ufeffHello\u0007\u202eWorld\u2028Line2 ${"😀".repeat(COLABONE_POSE_3D_SUMMARY_MAX_CHARS + 20)}`;
    const parsedDirty = parseColabOneFashionPoseShots(
      JSON.stringify([
        {
          kind: "pose3d",
          slot_key: "pipeline.pose_3d_1",
          view: "front",
          note: "",
          pose_summary: dirtySummary,
        },
      ]),
    );
    expect(parsedDirty).toHaveLength(1);
    const cleanSum = parsedDirty![0].kind === "pose3d" ? (parsedDirty![0].pose_summary ?? "") : "";
    expect(cleanSum).toMatch(/^Hello World Line2 /);
    expect(cleanSum).not.toMatch(/[\u0000-\u001f\u007f-\u009f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]/);
    expect(Array.from(cleanSum).length).toBeLessThanOrEqual(COLABONE_POSE_3D_SUMMARY_MAX_CHARS);
    // Must never end with an unpaired UTF-16 surrogate
    const lastCode = cleanSum.charCodeAt(cleanSum.length - 1);
    expect(lastCode < 0xd800 || lastCode > 0xdbff).toBe(true);
  });

  it("enforces age-accurate pediatric and adult hand anthropometry and audience body-type resolution", () => {
    const metrics = (bt: "female" | "male" | "child" | "toddler") => {
      const p = COLABONE_POSE_3D_BODY_PROPORTIONS[bt];
      const middleLen = 0.084 * p.fingerScale + 0.0052 * p.fingerWidthScale;
      const handLen = p.palmLength + middleLen;
      const headHeight = p.headRadiusY * 1.9;
      return {
        middleToPalm: middleLen / p.palmLength,
        palmWidthToHand: p.palmWidth / handLen,
        handToHead: handLen / headHeight,
        fingerGap: p.palmWidth * 0.24 - 0.0176 * p.fingerWidthScale,
      };
    };

    const toddler = metrics("toddler");
    const child = metrics("child");
    const female = metrics("female");
    const male = metrics("male");

    // Toddler & child have shorter fingers relative to palm, wider softer palms, and smaller hand/head ratios
    expect(toddler.middleToPalm).toBeGreaterThan(0.7);
    expect(toddler.middleToPalm).toBeLessThan(0.79);
    expect(toddler.handToHead).toBeLessThan(0.6);
    expect(toddler.palmWidthToHand).toBeGreaterThan(0.49);

    expect(child.middleToPalm).toBeGreaterThan(0.74);
    expect(child.middleToPalm).toBeLessThan(0.83);
    expect(child.handToHead).toBeLessThan(0.7);
    expect(child.palmWidthToHand).toBeGreaterThan(0.47);

    expect(female.middleToPalm).toBeGreaterThan(0.82);
    expect(female.middleToPalm).toBeLessThan(0.9);
    expect(male.middleToPalm).toBeGreaterThan(0.82);
    expect(male.middleToPalm).toBeLessThan(0.9);

    // Monotonic hand-to-head progression from toddler to adult
    expect(toddler.handToHead).toBeLessThan(child.handToHead);
    expect(child.handToHead).toBeLessThan(female.handToHead);
    expect(female.handToHead).toBeLessThan(male.handToHead);

    // Zero finger interpenetration at MCP webbing on all 4 body types
    expect(toddler.fingerGap).toBeGreaterThan(0);
    expect(child.fingerGap).toBeGreaterThan(0);
    expect(female.fingerGap).toBeGreaterThan(0);
    expect(male.fingerGap).toBeGreaterThan(0);

    // Audience mapping & pediatric guard helpers
    expect(normalizeColabOnePose3DBodyType("toddler")).toBe("toddler");
    expect(resolveColabOnePose3DBodyTypeForAudience("kids_toddler")).toBe("toddler");
    expect(resolveColabOnePose3DBodyTypeForAudience("kids_young")).toBe("toddler");
    expect(resolveColabOnePose3DBodyTypeForAudience("kids_older")).toBe("child");
    expect(resolveColabOnePose3DBodyTypeForAudience("kids_teen")).toBe("child");
    expect(resolveColabOnePose3DBodyTypeForAudience("adult_male")).toBe("male");
    expect(resolveColabOnePose3DBodyTypeForAudience("adult_female")).toBe("female");
    expect(resolveColabOnePose3DBodyTypeForAudience("auto")).toBe("female");

    expect(isColabOnePediatricAudience("kids_toddler")).toBe(true);
    expect(isColabOnePediatricAudience("kids_young")).toBe(true);
    expect(isColabOnePediatricAudience("kids_older")).toBe(true);
    expect(isColabOnePediatricAudience("adult_female")).toBe(false);
    expect(isColabOnePediatricPose3DBodyType("toddler")).toBe(true);
    expect(isColabOnePediatricPose3DBodyType("child")).toBe(true);
    expect(isColabOnePediatricPose3DBodyType("female")).toBe(false);

    // pose_data.bodyType takes precedence over any stale top-level body_type string during sanitization
    const parsedPref = parseColabOneFashionPoseShots(
      JSON.stringify([
        {
          kind: "pose3d",
          slot_key: "pipeline.pose_3d_1",
          view: "detail",
          note: "",
          body_type: "female",
          pose_data: createDefaultColabOnePose3DState("toddler"),
        },
      ]),
    );
    expect(parsedPref).toHaveLength(1);
    expect(parsedPref![0].kind === "pose3d" && parsedPref![0].body_type).toBe("toddler");
    expect(parsedPref![0].kind === "pose3d" && parsedPref![0].pose_data?.bodyType).toBe("toddler");

    // Converting grounded adult presets (seated & chin-rest) to toddler re-grounds cleanly on y = 0
    const rig = new ColabOnePose3DRig("toddler");
    try {
      for (const presetId of ["seated_editorial", "chin_rest_closeup"] as const) {
        const adult = COLABONE_POSE_3D_BODY_PRESETS.find((p) => p.id === presetId)!.build("female");
        const converted = convertColabOnePose3DStateBodyType(adult, "toddler");
        expect(converted.bodyType).toBe("toddler");
        rig.applyState(converted);
        const box = new THREE.Box3().setFromObject(rig.root);
        expect(Math.abs(box.min.y), `converted ${presetId} minY=${box.min.y}`).toBeLessThan(0.025);
      }

      // Converting an airborne jump keeps positive ground clearance proportionally
      const jump = createDefaultColabOnePose3DState("female");
      jump.rootPosition = [0, 0.35, 0];
      const convertedJump = convertColabOnePose3DStateBodyType(jump, "toddler");
      rig.applyState(convertedJump);
      const jumpBox = new THREE.Box3().setFromObject(rig.root);
      expect(jumpBox.min.y).toBeGreaterThan(0.15);
      expect(jumpBox.min.y).toBeLessThan(0.30);

      // Converting a custom kneeling pose (knees grounded on y = 0, feet lifted behind!) keeps knees
      // flush on y = 0 across every target bodyType with zero sinking or floating.
      const femaleRig = new ColabOnePose3DRig("female");
      try {
        const kneelingBase = normalizeColabOnePose3DState({
          ...createDefaultColabOnePose3DState("female"),
          joints: {
            leftThigh: [0.05, 0, 0],
            rightThigh: [0.05, 0, 0],
            leftShin: [1.55, 0, 0],
            rightShin: [1.55, 0, 0],
          },
        });
        const groundedKneeling = femaleRig.snapStateToGround(kneelingBase);
        for (const targetBt of ["toddler", "child", "male"] as const) {
          const convertedKneel = convertColabOnePose3DStateBodyType(groundedKneeling, targetBt);
          rig.applyState(convertedKneel);
          const kneelBox = new THREE.Box3().setFromObject(rig.root);
          expect(
            Math.abs(kneelBox.min.y),
            `converted kneeling -> ${targetBt} minY=${kneelBox.min.y}`,
          ).toBeLessThan(0.025);
        }

        // Converting a pose where the outstretched INDEX finger touches y = 0 while middle/ring/pinky
        // fingers are curled (Colleague Round-2 Finding #4) must ground cleanly with zero penetration.
        const toddlerRig = new ColabOnePose3DRig("toddler");
        try {
          const indexTouchRaw = normalizeColabOnePose3DState({
            ...createDefaultColabOnePose3DState("toddler"),
            joints: {
              hips: [1.35, 0, 0],
              spine: [0.35, 0, 0],
              leftUpperArm: [-1.45, 0, 0],
              leftForearm: [0, 0, 0],
              leftHand: [0, 0, 0],
              // Keep index straight down while curling middle/ring/pinky tightly into palm
              leftIndex1: [0, 0, 0],
              leftIndex2: [0, 0, 0],
              leftIndex3: [0, 0, 0],
              leftMiddle1: [0, 0, -1.45],
              leftMiddle2: [0, 0, -1.55],
              leftMiddle3: [0, 0, -1.1],
              leftRing1: [0, 0, -1.45],
              leftRing2: [0, 0, -1.55],
              leftRing3: [0, 0, -1.1],
              leftPinky1: [0, 0, -1.45],
              leftPinky2: [0, 0, -1.55],
              leftPinky3: [0, 0, -1.1],
              leftThigh: [-1.1, 0, 0],
              leftShin: [1.5, 0, 0],
              rightThigh: [-1.1, 0, 0],
              rightShin: [1.5, 0, 0],
            },
          });
          const groundedIndexTouch = toddlerRig.snapStateToGround(indexTouchRaw);
          const convertedIndexTouch = convertColabOnePose3DStateBodyType(groundedIndexTouch, "female");
          femaleRig.applyState(convertedIndexTouch);
          const indexBox = new THREE.Box3().setFromObject(femaleRig.root);
          expect(
            Math.abs(indexBox.min.y),
            `converted index-touch toddler -> female minY=${indexBox.min.y}`,
          ).toBeLessThan(0.015);
        } finally {
          toddlerRig.dispose();
        }
      } finally {
        femaleRig.dispose();
      }
    } finally {
      rig.dispose();
    }
  });

  it("normalizes narrow-viewport export camera FOV/distance and infers detail view using FOV-normalized distance", () => {
    // Wide desktop stage (>= target aspect): camera remains unchanged.
    const base = createDefaultColabOnePose3DState("female");
    const wideCam = normalizeColabOnePose3DExportCamera(base.camera, 1.33, 0.75);
    expect(wideCam).toEqual(base.camera);

    // Narrow 9:16 mobile stage exporting 3:4 (heightFraction = 0.75): narrows FOV from 34 deg to ~25.81 deg.
    const mobile3x4 = normalizeColabOnePose3DExportCamera(base.camera, 9 / 16, 3 / 4);
    expect(mobile3x4.fov).toBeLessThan(26.5);
    expect(mobile3x4.fov).toBeGreaterThan(25.0);
    expect(mobile3x4.distance).toBe(base.camera.distance);

    // Narrow 9:16 mobile stage exporting 1:1 (heightFraction = 0.5625): raw export FOV (~19.5 deg) clamps to 20 deg
    // and folds the remaining zoom factor cleanly into distance so projected framing height stays exact.
    const mobile1x1 = normalizeColabOnePose3DExportCamera(base.camera, 9 / 16, 1.0);
    expect(mobile1x1.fov).toBe(20);
    expect(mobile1x1.distance).toBeLessThan(base.camera.distance);
    const expectedTan = Math.tan((base.camera.fov * Math.PI) / 360) * (9 / 16);
    const actualScale =
      mobile1x1.distance * Math.tan((mobile1x1.fov * Math.PI) / 360);
    expect(actualScale).toBeCloseTo(base.camera.distance * expectedTan, 2);

    // inferColabOnePose3DView must account for narrow FOV (not just raw distance).
    const narrowClose = createDefaultColabOnePose3DState("female");
    narrowClose.camera.distance = 2.6; // > 1.68 * 1.18 (1.98) at 34 deg, but < 1.98 when FOV = 20 deg!
    narrowClose.camera.fov = 20;
    expect(inferColabOnePose3DView(narrowClose)).toBe("detail");
    expect(describeColabOnePose3DState(narrowClose, 1.0)).not.toMatch(/^Full-body /);
  });
});
