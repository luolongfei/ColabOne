import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { TransformControls } from "three/examples/jsm/controls/TransformControls.js";
import { ColabOnePose3DRig, type ColabOnePose3DLimbId } from "./colabOnePose3DRig";
import {
  clampNum,
  cloneColabOnePose3DState,
  describeColabOnePose3DState,
  inferColabOnePose3DView,
  normalizeColabOnePose3DExportCamera,
  roundRad,
  unwrapAndClampColabOneJointRotation,
  type ColabOnePose3DCameraState,
  type ColabOnePose3DHandSide,
  type ColabOnePose3DIKHandleId,
  type ColabOnePose3DJointId,
  type ColabOnePose3DState,
  type ColabOnePose3DView,
} from "./colabOnePose3DTypes";

export type ColabOnePose3DControlMode = "ik" | "fk";

export interface ColabOnePose3DEngineCallbacks {
  onStateChange: (state: ColabOnePose3DState, commitHistory: boolean) => void;
  onSelectJoint: (jointId: ColabOnePose3DJointId | null) => void;
  onCameraUserOrbit?: () => void;
  onWebGLFallback?: (reason: string) => void;
}

interface IKHandleVisual {
  id: ColabOnePose3DIKHandleId;
  visual: THREE.Mesh;
  hitMesh: THREE.Mesh;
  baseColor: number;
  secondary?: boolean;
}

const IK_HANDLE_TO_JOINT: Record<ColabOnePose3DIKHandleId, ColabOnePose3DJointId> = {
  hips: "hips",
  head: "head",
  leftHand: "leftHand",
  rightHand: "rightHand",
  leftFoot: "leftFoot",
  rightFoot: "rightFoot",
  leftElbow: "leftForearm",
  rightElbow: "rightForearm",
  leftKnee: "leftShin",
  rightKnee: "rightShin",
};

const POLE_TO_LIMB: Partial<Record<ColabOnePose3DIKHandleId, ColabOnePose3DLimbId>> = {
  leftElbow: "leftArm",
  rightElbow: "rightArm",
  leftKnee: "leftLeg",
  rightKnee: "rightLeg",
};

const END_TO_LIMB: Partial<Record<ColabOnePose3DIKHandleId, ColabOnePose3DLimbId>> = {
  leftHand: "leftArm",
  rightHand: "rightArm",
  leftFoot: "leftLeg",
  rightFoot: "rightLeg",
};

export class ColabOnePose3DEngine {
  private container: HTMLElement;
  private callbacks: ColabOnePose3DEngineCallbacks;
  private renderer: THREE.WebGLRenderer | null = null;
  private scene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private keyLight: THREE.DirectionalLight;
  private orbit: OrbitControls | null = null;
  private transform: TransformControls | null = null;
  private transformHelper: THREE.Object3D | null = null;
  private rig: ColabOnePose3DRig;

  private editorHelpersGroup = new THREE.Group();
  private ikHandlesGroup = new THREE.Group();
  private ikHandles: IKHandleVisual[] = [];
  private floorDisc: THREE.Mesh;
  private studioGrid: THREE.GridHelper;
  private floorRingMat: THREE.MeshBasicMaterial;
  private helperGeoms: THREE.BufferGeometry[] = [];
  private helperMats: THREE.Material[] = [];

  private state: ColabOnePose3DState;
  private mode: ColabOnePose3DControlMode = "ik";
  private fkSpace: "local" | "world" = "local";
  private selectedJoint: ColabOnePose3DJointId | null = null;
  private showPoleHandles = false;
  private darkTheme = false;
  private disposed = false;
  private webglReady = false;
  private isCapturing = false;
  private rafId = 0;
  private resizeObserver: ResizeObserver | null = null;

  // Pointer, multi-touch & IK/FK drag state
  private raycaster = new THREE.Raycaster();
  private pointerNDC = new THREE.Vector2();
  private activeTouchPointerIds = new Set<number>();
  private activeIKDrag: {
    handleId: ColabOnePose3DIKHandleId;
    pointerId: number;
    plane: THREE.Plane;
    offset: THREE.Vector3;
    startRootPos: THREE.Vector3;
    startHit: THREE.Vector3;
    pinnedEndWorld: THREE.Vector3;
    moved: boolean;
  } | null = null;
  private pointerDownPos: { x: number; y: number; pointerId: number } | null = null;
  private activeTransformPointerId: number | null = null;
  private multiTouchActive = false;
  private isTransformDragging = false;
  private didMutateDuringFKDrag = false;
  private syncingCameraFromState = false;

  // Smooth camera transition
  private cameraAnim: {
    from: ColabOnePose3DCameraState;
    to: ColabOnePose3DCameraState;
    startMs: number;
    durationMs: number;
  } | null = null;

  constructor(
    container: HTMLElement,
    initialState: ColabOnePose3DState,
    callbacks: ColabOnePose3DEngineCallbacks,
    options?: { darkTheme?: boolean },
  ) {
    this.container = container;
    this.callbacks = callbacks;
    this.state = cloneColabOnePose3DState(initialState);
    this.darkTheme = Boolean(options?.darkTheme);

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(this.darkTheme ? "#1a1f29" : "#ebeef2");

    const width = Math.max(container.clientWidth || 640, 120);
    const height = Math.max(container.clientHeight || 480, 120);
    this.camera = new THREE.PerspectiveCamera(this.state.camera.fov, width / height, 0.05, 40);

    // 3-point studio lighting + hemisphere fill for clean depth readability
    const hemi = new THREE.HemisphereLight(0xfffdf9, 0x8d95a3, 0.95);
    this.scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xfff8f0, 1.55);
    keyLight.position.set(2.4, 3.8, 3.1);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.set(1024, 1024);
    keyLight.shadow.camera.near = 0.5;
    keyLight.shadow.camera.far = 12;
    keyLight.shadow.camera.left = -2;
    keyLight.shadow.camera.right = 2;
    keyLight.shadow.camera.top = 2.6;
    keyLight.shadow.camera.bottom = -0.5;
    keyLight.shadow.bias = -0.0004;
    this.scene.add(keyLight);
    this.keyLight = keyLight;

    const fillLight = new THREE.DirectionalLight(0xdce8ff, 0.72);
    fillLight.position.set(-2.6, 2.2, 1.9);
    this.scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xffffff, 0.65);
    rimLight.position.set(0.3, 2.8, -3.2);
    this.scene.add(rimLight);

    // Shadow-receiving studio floor disc (stays visible in clean render as subtle contact shadow!)
    const floorGeom = new THREE.CircleGeometry(2.2, 48);
    const floorMat = new THREE.ShadowMaterial({ opacity: 0.16 });
    this.helperGeoms.push(floorGeom);
    this.helperMats.push(floorMat);
    this.floorDisc = new THREE.Mesh(floorGeom, floorMat);
    this.floorDisc.rotation.x = -Math.PI / 2;
    this.floorDisc.position.y = 0.0005;
    this.floorDisc.receiveShadow = true;
    this.scene.add(this.floorDisc);

    // Editor-only floor grid & rings (hidden during clean AI snapshot export)
    this.studioGrid = this.createStudioGrid(this.darkTheme);
    this.editorHelpersGroup.add(this.studioGrid);

    const ringGeom = new THREE.RingGeometry(0.46, 0.475, 48);
    this.floorRingMat = new THREE.MeshBasicMaterial({
      color: this.darkTheme ? 0x4b5c78 : 0xb3bccb,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.55,
    });
    this.helperGeoms.push(ringGeom);
    this.helperMats.push(this.floorRingMat);
    const floorRing = new THREE.Mesh(ringGeom, this.floorRingMat);
    floorRing.rotation.x = -Math.PI / 2;
    floorRing.position.y = 0.002;
    this.editorHelpersGroup.add(floorRing);

    this.scene.add(this.editorHelpersGroup);

    // Build procedural articulated mannequin rig
    this.rig = new ColabOnePose3DRig(this.state.bodyType);
    this.rig.applyState(this.state);
    this.scene.add(this.rig.root);

    // Build IK drag handle spheres
    this.buildIKHandles();
    this.editorHelpersGroup.add(this.ikHandlesGroup);
    this.syncIKHandlePositions();

    // Always position camera before WebGL init so software fallback also renders from exact viewpoint
    this.applyCameraState(this.state.camera);

    // Initialize WebGL renderer safely
    try {
      const renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: false,
        powerPreference: "high-performance",
      });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.setSize(width, height, false);
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFShadowMap;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.06;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      renderer.domElement.style.display = "block";
      renderer.domElement.style.touchAction = "none";
      container.appendChild(renderer.domElement);
      this.renderer = renderer;
      this.webglReady = true;

      // Capture-phase listener BEFORE OrbitControls & TransformControls so IK drags & multi-touch work cleanly
      renderer.domElement.addEventListener("pointerdown", this.handlePointerDownCapture, {
        capture: true,
      });
      renderer.domElement.addEventListener("webglcontextlost", this.handleContextLost);
      renderer.domElement.addEventListener("webglcontextrestored", this.handleContextRestored);

      // TransformControls registered BEFORE OrbitControls so FK gizmo drags disable orbit
      // before OrbitControls._onPointerDown runs (preventing spurious orbit end/jump).
      const transform = new TransformControls(this.camera, renderer.domElement);
      transform.setMode("rotate");
      transform.setSpace(this.fkSpace);
      transform.setSize(width < 640 ? 1.15 : 0.85);
      transform.enabled = false;
      transform.addEventListener("dragging-changed", (event) => {
        const dragging = Boolean((event as unknown as { value?: boolean }).value);
        this.isTransformDragging = dragging;
        if (dragging) {
          this.didMutateDuringFKDrag = false;
          // Clear tap-select state so short FK ring drags never raycast through to meshes behind
          this.pointerDownPos = null;
        }
        if (this.orbit) this.orbit.enabled = !dragging;
        if (!dragging && this.selectedJoint && this.didMutateDuringFKDrag) {
          this.didMutateDuringFKDrag = false;
          this.syncSelectedBoneToState(true);
        }
      });
      transform.addEventListener("objectChange", () => {
        if (this.isTransformDragging && this.selectedJoint) {
          this.didMutateDuringFKDrag = true;
          this.syncSelectedBoneToState(false);
        }
      });
      this.transform = transform;
      const helper = transform.getHelper();
      helper.visible = false;
      this.transformHelper = helper;
      this.scene.add(helper);

      // OrbitControls
      const orbit = new OrbitControls(this.camera, renderer.domElement);
      orbit.enableDamping = true;
      orbit.dampingFactor = 0.1;
      orbit.minDistance = 0.28;
      orbit.maxDistance = 9.0;
      orbit.minPolarAngle = 0.16;
      orbit.maxPolarAngle = Math.PI - 0.16;
      orbit.touches = {
        ONE: THREE.TOUCH.ROTATE,
        TWO: THREE.TOUCH.DOLLY_PAN,
      };
      orbit.addEventListener("change", this.handleOrbitChange);
      orbit.addEventListener("end", this.handleOrbitEnd);
      this.orbit = orbit;

      // Sync OrbitControls target cleanly with initial camera
      this.applyCameraState(this.state.camera);

      // Window pointer move/up/cancel + blur for smooth off-canvas dragging and pinch/focus recovery
      window.addEventListener("pointermove", this.handlePointerMove);
      window.addEventListener("pointerup", this.handlePointerUp);
      window.addEventListener("pointercancel", this.handlePointerCancel);
      window.addEventListener("blur", this.handleWindowBlur);

      // Resize observer
      if (typeof ResizeObserver !== "undefined") {
        this.resizeObserver = new ResizeObserver(() => this.resize());
        this.resizeObserver.observe(container);
      }
      this.animate();
    } catch (err) {
      this.webglReady = false;
      this.cleanupWebGLBindings();
      this.callbacks.onWebGLFallback?.(err instanceof Error ? err.message : String(err));
    }
  }

  private createStudioGrid(dark: boolean): THREE.GridHelper {
    const grid = new THREE.GridHelper(
      3.2,
      16,
      dark ? 0x3b475c : 0xc2c9d4,
      dark ? 0x28303f : 0xd8dde6,
    );
    grid.position.y = 0.001;
    return grid;
  }

  private disposeGrid(grid: THREE.GridHelper): void {
    grid.geometry.dispose();
    if (Array.isArray(grid.material)) {
      grid.material.forEach((m) => m.dispose());
    } else {
      grid.material.dispose();
    }
  }

  isWebGLReady(): boolean {
    return this.webglReady;
  }

  getCurrentCameraState(): ColabOnePose3DCameraState {
    if (this.cameraAnim) {
      const to = this.cameraAnim.to;
      return { ...to, target: [to.target[0], to.target[1], to.target[2]] };
    }
    return this.webglReady
      ? this.readCurrentCameraState()
      : {
          ...this.state.camera,
          target: [
            this.state.camera.target[0],
            this.state.camera.target[1],
            this.state.camera.target[2],
          ],
        };
  }

  clearCustomPoles(): void {
    this.rig.clearCustomPoles();
  }

  private handleContextLost = (ev: Event): void => {
    ev.preventDefault();
    this.webglReady = false;
    if (this.rafId) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = 0;
    }
    this.callbacks.onWebGLFallback?.("WebGL context lost");
  };

  private handleContextRestored = (): void => {
    if (this.disposed) return;
    this.webglReady = true;
    this.callbacks.onWebGLFallback?.("");
    this.resize();
    if (!this.rafId) {
      this.animate();
    }
  };

  private buildIKHandles(): void {
    const specs: Array<{ id: ColabOnePose3DIKHandleId; color: number; radius: number; secondary?: boolean }> = [
      { id: "leftHand", color: 0x16a34a, radius: 0.036 },
      { id: "rightHand", color: 0x0284c7, radius: 0.036 },
      { id: "leftFoot", color: 0x16a34a, radius: 0.038 },
      { id: "rightFoot", color: 0x0284c7, radius: 0.038 },
      { id: "hips", color: 0xf59e0b, radius: 0.044 },
      { id: "head", color: 0xec4899, radius: 0.032 },
      { id: "leftElbow", color: 0x22c55e, radius: 0.025, secondary: true },
      { id: "rightElbow", color: 0x38bdf8, radius: 0.025, secondary: true },
      { id: "leftKnee", color: 0x22c55e, radius: 0.026, secondary: true },
      { id: "rightKnee", color: 0x38bdf8, radius: 0.026, secondary: true },
    ];
    for (const s of specs) {
      const geom = new THREE.SphereGeometry(s.radius, 18, 14);
      const mat = new THREE.MeshStandardMaterial({
        color: s.color,
        emissive: s.color,
        emissiveIntensity: 0.25,
        roughness: 0.3,
        metalness: 0.1,
        transparent: true,
        opacity: s.secondary ? 0.72 : 0.88,
        depthTest: false,
      });
      const visual = new THREE.Mesh(geom, mat);
      visual.renderOrder = 20;
      visual.visible = this.mode === "ik" && (!s.secondary || this.showPoleHandles);

      // Oversized invisible hit target for easy touch & mouse grabbing
      const hitGeom = new THREE.SphereGeometry(s.radius * 2.55, 10, 8);
      const hitMat = new THREE.MeshBasicMaterial({ visible: false });
      const hitMesh = new THREE.Mesh(hitGeom, hitMat);
      hitMesh.userData.ikHandleId = s.id;
      visual.add(hitMesh);

      this.helperGeoms.push(geom, hitGeom);
      this.helperMats.push(mat, hitMat);
      this.ikHandlesGroup.add(visual);
      this.ikHandles.push({ id: s.id, visual, hitMesh, baseColor: s.color, secondary: s.secondary });
    }
  }

  private syncIKHandlePositions(): void {
    this.rig.root.updateMatrixWorld(true);
    const pos = new THREE.Vector3();
    for (const h of this.ikHandles) {
      h.visual.visible = this.mode === "ik" && (!h.secondary || this.showPoleHandles);
      if (h.id === "head") {
        h.visual.position.copy(this.rig.getHeadGazeHandleWorldPosition(pos));
      } else {
        const jId = IK_HANDLE_TO_JOINT[h.id];
        h.visual.position.copy(this.rig.getJointWorldPosition(jId, pos));
      }
    }
  }

  setTheme(dark: boolean): void {
    if (this.darkTheme === dark) return;
    this.darkTheme = dark;
    this.scene.background = new THREE.Color(dark ? "#1a1f29" : "#ebeef2");
    this.floorRingMat.color.setHex(dark ? 0x4b5c78 : 0xb3bccb);
    this.editorHelpersGroup.remove(this.studioGrid);
    this.disposeGrid(this.studioGrid);
    this.studioGrid = this.createStudioGrid(dark);
    this.editorHelpersGroup.add(this.studioGrid);
  }

  setControlMode(mode: ColabOnePose3DControlMode): void {
    this.mode = mode;
    this.syncIKHandlePositions();
    this.updateTransformAttachment();
  }

  setShowPoleHandles(show: boolean): void {
    this.showPoleHandles = show;
    this.syncIKHandlePositions();
  }

  setFKSpace(space: "local" | "world"): void {
    this.fkSpace = space;
    this.transform?.setSpace(space);
  }

  setSelectedJoint(jointId: ColabOnePose3DJointId | null): void {
    this.selectedJoint = jointId;
    this.rig.setSelectedJoint(jointId);
    this.updateTransformAttachment();
  }

  private updateTransformAttachment(): void {
    if (!this.transform || !this.transformHelper) return;
    const isCurrentlyDragging =
      this.isTransformDragging || Boolean((this.transform as unknown as { dragging?: boolean }).dragging);
    if (this.mode === "fk" && this.selectedJoint) {
      const node = this.rig.joints.get(this.selectedJoint);
      if (node) {
        if (isCurrentlyDragging && this.transform.object !== node) {
          this.cancelTransformDrag(true);
        }
        this.transform.enabled = !this.multiTouchActive;
        this.transform.attach(node);
        const isFinger =
          this.selectedJoint.includes("Thumb") ||
          this.selectedJoint.includes("Index") ||
          this.selectedJoint.includes("Middle") ||
          this.selectedJoint.includes("Ring") ||
          this.selectedJoint.includes("Pinky");
        const isMobile = (this.container.clientWidth || 800) < 640;
        this.transform.setSize(isFinger ? (isMobile ? 0.68 : 0.48) : isMobile ? 1.1 : 0.85);
        this.transformHelper.visible = true;
        return;
      }
    }
    if (isCurrentlyDragging) {
      this.cancelTransformDrag(true);
    }
    this.transform.enabled = false;
    this.transform.detach();
    this.transformHelper.visible = false;
  }

  setState(
    nextState: ColabOnePose3DState,
    options?: { syncCamera?: boolean; animateCamera?: boolean; clearPoles?: boolean },
  ): void {
    const prevBodyType = this.state.bodyType;
    if (prevBodyType !== nextState.bodyType || options?.clearPoles) {
      this.cancelIKDrag(false);
      this.cancelTransformDrag(false);
    }
    this.state = cloneColabOnePose3DState(nextState);
    if (options?.clearPoles) {
      this.rig.clearCustomPoles();
    }
    this.rig.applyState(this.state);
    if (prevBodyType !== this.state.bodyType) {
      this.rig.setSelectedJoint(this.selectedJoint);
      this.updateTransformAttachment();
    }
    this.syncIKHandlePositions();
    if (options?.syncCamera) {
      if (options.animateCamera) {
        this.animateCameraTo(this.state.camera);
      } else {
        this.cameraAnim = null;
        this.applyCameraState(this.state.camera);
      }
    }
  }

  animateCameraTo(targetCam: ColabOnePose3DCameraState, durationMs = 320): void {
    const dest: ColabOnePose3DCameraState = {
      azimuth: targetCam.azimuth,
      polar: targetCam.polar,
      distance: targetCam.distance,
      target: [targetCam.target[0], targetCam.target[1], targetCam.target[2]],
      fov: targetCam.fov,
    };
    this.state.camera = { ...dest, target: [...dest.target] };
    // Apply immediately in software fallback mode (no RAF loop running)
    if (!this.webglReady) {
      this.cameraAnim = null;
      this.applyCameraState(dest);
      return;
    }
    const current = this.readCurrentCameraState();
    this.cameraAnim = {
      from: current,
      to: dest,
      startMs: performance.now(),
      durationMs,
    };
  }

  focusHandCloseUp(side: ColabOnePose3DHandSide): ColabOnePose3DCameraState {
    const focus = this.rig.getHandCloseUpCamera(side);
    const nextCam: ColabOnePose3DCameraState = {
      azimuth: focus.azimuth,
      polar: focus.polar,
      distance: focus.distance,
      target: focus.target,
      fov: this.state.camera.fov,
    };
    this.animateCameraTo(nextCam, 340);
    this.callbacks.onStateChange(cloneColabOnePose3DState(this.state), false);
    return nextCam;
  }

  fitBodyInFrame(
    targetAspect: number,
    animate = true,
    baseCamera?: ColabOnePose3DCameraState,
  ): ColabOnePose3DCameraState {
    this.rig.root.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(this.rig.root);
    const cur: ColabOnePose3DCameraState = baseCamera
      ? {
          ...baseCamera,
          target: [baseCamera.target[0], baseCamera.target[1], baseCamera.target[2]],
        }
      : this.getCurrentCameraState();
    if (box.isEmpty() || !Number.isFinite(box.min.x) || !Number.isFinite(box.max.x)) {
      return cur;
    }

    const rawCenter = box.getCenter(new THREE.Vector3());
    // Clamp target to normalizeColabOnePose3DState bounds BEFORE measuring 8-corner distance so
    // the rendered PNG, saved poseData.camera, and poseSummary match with zero post-clamp jump.
    const clampedTarget = new THREE.Vector3(
      roundRad(clampNum(rawCenter.x, -2, 2, 0)),
      roundRad(clampNum(rawCenter.y, 0.05, 2.4, 0.85)),
      roundRad(clampNum(rawCenter.z, -2, 2, 0)),
    );
    const aspect = Number.isFinite(targetAspect) && targetAspect > 0.1 ? targetAspect : 0.75;
    const fov = clampNum(cur.fov || 34, 20, 60, 34);
    const liveW = Math.max(this.container.clientWidth || 640, 120);
    const liveH = Math.max(this.container.clientHeight || 480, 120);
    const viewAspect = liveW / liveH;
    const heightFraction = Math.min(1, viewAspect / aspect);
    const tanHalfV = Math.tan(THREE.MathUtils.degToRad(fov * 0.5)) * heightFraction;
    const tanHalfH = tanHalfV * aspect;

    const sinP = Math.sin(cur.polar);
    const viewDir = new THREE.Vector3(
      sinP * Math.sin(cur.azimuth),
      Math.cos(cur.polar),
      sinP * Math.cos(cur.azimuth),
    ).normalize();
    const right = new THREE.Vector3(0, 1, 0).cross(viewDir);
    if (right.lengthSq() < 1e-6) {
      right.set(1, 0, 0);
    } else {
      right.normalize();
    }
    const up = new THREE.Vector3().crossVectors(viewDir, right).normalize();

    const fill = 0.84;
    const xs = [box.min.x, box.max.x];
    const ys = [box.min.y, box.max.y];
    const zs = [box.min.z, box.max.z];
    let neededDist = 1.25;
    const corner = new THREE.Vector3();
    for (const x of xs) {
      for (const y of ys) {
        for (const z of zs) {
          corner.set(x - clampedTarget.x, y - clampedTarget.y, z - clampedTarget.z);
          const rx = Math.abs(corner.dot(right));
          const ry = Math.abs(corner.dot(up));
          const rz = corner.dot(viewDir);
          const dH = rz + rx / Math.max(fill * tanHalfH, 1e-4);
          const dV = rz + ry / Math.max(fill * tanHalfV, 1e-4);
          if (dH > neededDist) neededDist = dH;
          if (dV > neededDist) neededDist = dV;
        }
      }
    }

    const nextCam: ColabOnePose3DCameraState = {
      azimuth: roundRad(cur.azimuth),
      polar: roundRad(cur.polar),
      distance: roundRad(clampNum(neededDist, 1.25, 8.8, 3.2)),
      target: [clampedTarget.x, clampedTarget.y, clampedTarget.z],
      fov: roundRad(fov),
    };
    if (animate) {
      this.animateCameraTo(nextCam, 300);
    } else {
      this.cameraAnim = null;
      this.state.camera = { ...nextCam, target: [...nextCam.target] };
      this.applyCameraState(nextCam);
    }
    this.callbacks.onStateChange(cloneColabOnePose3DState(this.state), false);
    return nextCam;
  }

  /**
   * Synchronously finish any active IK/FK drag and flush in-flight camera animation so the caller
   * can read an atomic snapshot state matching the exact pixels captured by captureSnapshotBlob().
   * When export dimensions are provided, normalizes `camera` for narrow-viewport crops so saved
   * `poseData.camera`, `poseSummary`, and offscreen re-renders stay viewport-independent.
   */
  prepareForSnapshot(exportWidth?: number, exportHeight?: number): ColabOnePose3DState {
    this.cancelIKDrag(true);
    this.cancelTransformDrag(true);
    if (this.cameraAnim) {
      const dest = this.cameraAnim.to;
      this.cameraAnim = null;
      this.applyCameraState(dest);
      this.state.camera = { ...dest, target: [...dest.target] };
    }
    const snap = cloneColabOnePose3DState(this.state);
    const liveCam = this.getCurrentCameraState();
    if (
      typeof exportWidth === "number" &&
      typeof exportHeight === "number" &&
      exportWidth > 0 &&
      exportHeight > 0
    ) {
      const liveW = Math.max(this.container.clientWidth || 320, 120);
      const liveH = Math.max(this.container.clientHeight || 240, 120);
      const viewAspect =
        this.webglReady && Number.isFinite(this.camera.aspect) && this.camera.aspect > 0
          ? this.camera.aspect
          : liveW / liveH;
      snap.camera = normalizeColabOnePose3DExportCamera(
        liveCam,
        viewAspect,
        exportWidth / exportHeight,
      );
    } else {
      snap.camera = liveCam;
    }
    return snap;
  }

  snapToGround(commitHistory = true): ColabOnePose3DState {
    this.state = this.rig.snapStateToGround(this.state);
    this.rig.applyState(this.state);
    this.syncIKHandlePositions();
    const out = cloneColabOnePose3DState(this.state);
    this.callbacks.onStateChange(out, commitHistory);
    return out;
  }

  private applyCameraState(cam: ColabOnePose3DCameraState): void {
    this.syncingCameraFromState = true;
    try {
      // Flush any residual OrbitControls damping inertia before jumping directly to target framing
      if (this.orbit) {
        const prevDamping = this.orbit.enableDamping;
        this.orbit.enableDamping = false;
        this.orbit.update();
        this.camera.fov = cam.fov;
        this.camera.updateProjectionMatrix();
        const sinP = Math.sin(cam.polar);
        const x = cam.target[0] + cam.distance * sinP * Math.sin(cam.azimuth);
        const y = cam.target[1] + cam.distance * Math.cos(cam.polar);
        const z = cam.target[2] + cam.distance * sinP * Math.cos(cam.azimuth);
        this.camera.position.set(x, y, z);
        this.orbit.target.set(cam.target[0], cam.target[1], cam.target[2]);
        this.orbit.update();
        this.orbit.enableDamping = prevDamping;
      } else {
        this.camera.fov = cam.fov;
        this.camera.updateProjectionMatrix();
        const sinP = Math.sin(cam.polar);
        const x = cam.target[0] + cam.distance * sinP * Math.sin(cam.azimuth);
        const y = cam.target[1] + cam.distance * Math.cos(cam.polar);
        const z = cam.target[2] + cam.distance * sinP * Math.cos(cam.azimuth);
        this.camera.position.set(x, y, z);
        this.camera.lookAt(cam.target[0], cam.target[1], cam.target[2]);
      }
      this.camera.updateMatrixWorld(true);
    } finally {
      this.syncingCameraFromState = false;
    }
  }

  private readCurrentCameraState(): ColabOnePose3DCameraState {
    const target = this.orbit ? this.orbit.target : new THREE.Vector3(...this.state.camera.target);
    const offset = this.camera.position.clone().sub(target);
    const dist = Math.max(0.28, offset.length());
    const polar = clampNum(Math.acos(clampNum(offset.y / dist, -1, 1)), 0.16, Math.PI - 0.16, 1.48);
    const azimuth = Math.atan2(offset.x, offset.z);
    return {
      azimuth: roundRad(azimuth),
      polar: roundRad(polar),
      distance: roundRad(dist),
      target: [roundRad(target.x), roundRad(target.y), roundRad(target.z)],
      fov: roundRad(this.camera.fov),
    };
  }

  private handleOrbitChange = (): void => {
    if (this.syncingCameraFromState || this.cameraAnim || this.isCapturing) return;
    this.state.camera = this.readCurrentCameraState();
  };

  private handleOrbitEnd = (): void => {
    if (this.syncingCameraFromState || this.isCapturing) return;
    this.cameraAnim = null;
    this.state.camera = this.readCurrentCameraState();
    this.callbacks.onCameraUserOrbit?.();
    this.callbacks.onStateChange(cloneColabOnePose3DState(this.state), false);
  };

  private syncSelectedBoneToState(commitHistory: boolean): void {
    if (!this.selectedJoint) return;
    const node = this.rig.joints.get(this.selectedJoint);
    if (!node) return;
    // Unwrap dual Euler XYZ branches so rotating hips/arms past |Y| > 90 deg never explodes
    const unwrapped = unwrapAndClampColabOneJointRotation(
      this.selectedJoint,
      [node.rotation.x, node.rotation.y, node.rotation.z],
      this.state.joints[this.selectedJoint],
    );
    node.rotation.set(unwrapped[0], unwrapped[1], unwrapped[2], "XYZ");
    this.state.joints[this.selectedJoint] = unwrapped;
    delete this.state.presetId;
    this.syncIKHandlePositions();
    this.callbacks.onStateChange(cloneColabOnePose3DState(this.state), commitHistory);
  }

  private updatePointerNDC(ev: PointerEvent): void {
    if (!this.renderer) return;
    const rect = this.renderer.domElement.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    this.pointerNDC.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointerNDC.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
  }

  private releaseIKPointerCapture(pointerId: number): void {
    const el = this.renderer?.domElement;
    if (!el) return;
    try {
      if (el.hasPointerCapture?.(pointerId)) {
        el.releasePointerCapture(pointerId);
      }
    } catch {
      // Ignore if pointer is no longer active
    }
  }

  private cancelIKDrag(commitIfMoved: boolean): void {
    if (!this.activeIKDrag) return;
    const { pointerId, moved } = this.activeIKDrag;
    this.activeIKDrag = null;
    this.releaseIKPointerCapture(pointerId);
    if (this.orbit) this.orbit.enabled = true;
    if (commitIfMoved && moved) {
      this.callbacks.onStateChange(cloneColabOnePose3DState(this.state), true);
    }
  }

  private cancelTransformDrag(commitIfMutated: boolean): void {
    const hadMutation = this.didMutateDuringFKDrag;
    if (!commitIfMutated) {
      this.didMutateDuringFKDrag = false;
    }
    if (this.activeTransformPointerId !== null) {
      this.releaseIKPointerCapture(this.activeTransformPointerId);
      this.activeTransformPointerId = null;
    }
    if (this.transform) {
      const internalMove = (this.transform as unknown as { _onPointerMove?: EventListener })._onPointerMove;
      if (internalMove && this.renderer) {
        this.renderer.domElement.removeEventListener("pointermove", internalMove);
      }
      if (this.isTransformDragging || (this.transform as unknown as { dragging?: boolean }).dragging) {
        try {
          (this.transform as unknown as { pointerUp?: (p: null) => void }).pointerUp?.(null);
        } catch {
          // Ignore if already released
        }
      }
    }
    if (this.isTransformDragging) {
      this.isTransformDragging = false;
      if (this.orbit) this.orbit.enabled = true;
      if (commitIfMutated && hadMutation && this.selectedJoint) {
        this.didMutateDuringFKDrag = false;
        this.syncSelectedBoneToState(true);
      }
    }
    this.didMutateDuringFKDrag = false;
    if (this.orbit && !this.activeIKDrag) {
      this.orbit.enabled = true;
    }
  }

  private handleWindowBlur = (): void => {
    const wasMultiTouch = this.multiTouchActive;
    this.activeTouchPointerIds.clear();
    this.multiTouchActive = false;
    this.pointerDownPos = null;
    this.cancelIKDrag(true);
    this.cancelTransformDrag(true);
    if (wasMultiTouch) {
      this.updateTransformAttachment();
    }
  };

  private handlePointerDownCapture = (ev: PointerEvent): void => {
    if (this.isCapturing) return;

    // Track touch pointers for multi-touch pinch/pan detection without polluting from non-primary mouse buttons
    if (ev.pointerType === "touch") {
      this.activeTouchPointerIds.add(ev.pointerId);
      // Multi-touch (2+ fingers on mobile): abort active IK/FK drag, temporarily disable TransformControls
      // so Finger 2 cannot re-capture an FK ring mid-pinch, and hand full control to OrbitControls.
      if (this.activeTouchPointerIds.size > 1) {
        this.multiTouchActive = true;
        this.cancelIKDrag(true);
        this.cancelTransformDrag(true);
        if (this.transform) {
          this.transform.enabled = false;
        }
        for (const pid of this.activeTouchPointerIds) {
          this.releaseIKPointerCapture(pid);
        }
        this.pointerDownPos = null;
        return;
      }
    }

    if (ev.button !== 0 && ev.pointerType === "mouse") return;
    if (this.mode === "fk" && this.transform?.enabled) {
      this.activeTransformPointerId = ev.pointerId;
    }
    if (this.isTransformDragging || (this.mode === "fk" && this.transform?.axis)) return;

    this.cameraAnim = null;
    this.pointerDownPos = { x: ev.clientX, y: ev.clientY, pointerId: ev.pointerId };
    this.updatePointerNDC(ev);
    this.raycaster.setFromCamera(this.pointerNDC, this.camera);

    // In IK mode, claim IK handles BEFORE OrbitControls receives pointerdown
    if (this.mode === "ik") {
      const visibleHitMeshes = this.ikHandles
        .filter((h) => h.visual.visible)
        .map((h) => h.hitMesh);
      const hits = this.raycaster.intersectObjects(visibleHitMeshes, false);
      if (hits.length > 0) {
        const hitObj = hits[0]!.object;
        const handleId = hitObj.userData.ikHandleId as ColabOnePose3DIKHandleId | undefined;
        if (handleId) {
          const handleVis = this.ikHandles.find((h) => h.id === handleId)!;
          const handleWorldPos = handleVis.visual.position.clone();
          const camDir = new THREE.Vector3();
          this.camera.getWorldDirection(camDir);
          const plane = new THREE.Plane().setFromNormalAndCoplanarPoint(camDir.negate(), handleWorldPos);
          const hitPoint = new THREE.Vector3();
          if (!this.raycaster.ray.intersectPlane(plane, hitPoint)) {
            return;
          }
          // Stop OrbitControls from receiving this pointerdown!
          ev.stopImmediatePropagation();
          ev.preventDefault();
          try {
            this.renderer?.domElement.setPointerCapture?.(ev.pointerId);
          } catch {
            // Ignore synthetic test events without active pointer capture
          }

          const poleLimb = POLE_TO_LIMB[handleId];
          const pinnedEndWorld = new THREE.Vector3();
          if (poleLimb) {
            const endJoint: ColabOnePose3DJointId =
              poleLimb === "leftArm"
                ? "leftHand"
                : poleLimb === "rightArm"
                  ? "rightHand"
                  : poleLimb === "leftLeg"
                    ? "leftFoot"
                    : "rightFoot";
            this.rig.getJointWorldPosition(endJoint, pinnedEndWorld);
          }

          this.activeIKDrag = {
            handleId,
            pointerId: ev.pointerId,
            plane,
            offset: handleWorldPos.clone().sub(hitPoint),
            startRootPos: new THREE.Vector3(...this.state.rootPosition),
            startHit: hitPoint.clone(),
            pinnedEndWorld,
            moved: false,
          };
          if (this.orbit) this.orbit.enabled = false;
          const jointId = IK_HANDLE_TO_JOINT[handleId];
          this.setSelectedJoint(jointId);
          this.callbacks.onSelectJoint(jointId);
        }
      }
    }
  };

  private handlePointerMove = (ev: PointerEvent): void => {
    if (this.isCapturing || !this.activeIKDrag || ev.pointerId !== this.activeIKDrag.pointerId) {
      return;
    }
    // If primary mouse button was released off-window without firing pointerup, finish drag cleanly
    if (ev.pointerType === "mouse" && (ev.buttons & 1) === 0) {
      this.cancelIKDrag(true);
      this.pointerDownPos = null;
      return;
    }
    this.updatePointerNDC(ev);
    this.raycaster.setFromCamera(this.pointerNDC, this.camera);
    const hitPoint = new THREE.Vector3();
    if (!this.raycaster.ray.intersectPlane(this.activeIKDrag.plane, hitPoint)) return;
    if (!this.activeIKDrag.moved && hitPoint.distanceTo(this.activeIKDrag.startHit) < 0.002) {
      return;
    }
    this.activeIKDrag.moved = true;
    const desiredWorld = hitPoint.clone().add(this.activeIKDrag.offset);
    const { handleId } = this.activeIKDrag;

    if (handleId === "hips") {
      const delta = hitPoint.clone().sub(this.activeIKDrag.startHit);
      this.state.rootPosition = [
        roundRad(clampNum(this.activeIKDrag.startRootPos.x + delta.x, -0.9, 0.9)),
        roundRad(clampNum(this.activeIKDrag.startRootPos.y + delta.y, -0.85, 0.9)),
        roundRad(clampNum(this.activeIKDrag.startRootPos.z + delta.z, -0.9, 0.9)),
      ];
      delete this.state.presetId;
      this.rig.applyState(this.state);
    } else if (handleId === "head") {
      this.state = this.rig.solveHeadLookAt(this.state, desiredWorld);
      delete this.state.presetId;
      this.rig.applyState(this.state);
    } else if (END_TO_LIMB[handleId]) {
      this.state = this.rig.solveLimbIK(this.state, END_TO_LIMB[handleId]!, desiredWorld);
      delete this.state.presetId;
      this.rig.applyState(this.state);
    } else if (POLE_TO_LIMB[handleId]) {
      this.state = this.rig.solveLimbIK(
        this.state,
        POLE_TO_LIMB[handleId]!,
        this.activeIKDrag.pinnedEndWorld,
        desiredWorld,
      );
      delete this.state.presetId;
      this.rig.applyState(this.state);
    }
    this.syncIKHandlePositions();
    this.callbacks.onStateChange(cloneColabOnePose3DState(this.state), false);
  };

  private handlePointerUp = (ev: PointerEvent): void => {
    if (ev.pointerId === this.activeTransformPointerId) {
      this.activeTransformPointerId = null;
    }
    if (ev.pointerType === "touch") {
      this.activeTouchPointerIds.delete(ev.pointerId);
      if (this.multiTouchActive && this.activeTouchPointerIds.size === 0) {
        this.multiTouchActive = false;
        this.updateTransformAttachment();
      }
    }

    if (this.activeIKDrag && ev.pointerId === this.activeIKDrag.pointerId) {
      this.cancelIKDrag(true);
      this.pointerDownPos = null;
      return;
    }

    // Short single-finger tap/click on body or finger mesh selects that bone cleanly
    if (
      this.pointerDownPos &&
      this.pointerDownPos.pointerId === ev.pointerId &&
      !this.isTransformDragging
    ) {
      const dist = Math.hypot(ev.clientX - this.pointerDownPos.x, ev.clientY - this.pointerDownPos.y);
      this.pointerDownPos = null;
      if (dist < 6 && this.renderer && ev.target === this.renderer.domElement) {
        this.updatePointerNDC(ev);
        this.raycaster.setFromCamera(this.pointerNDC, this.camera);
        const hits = this.raycaster.intersectObjects(this.rig.selectableMeshes, false);
        if (hits.length > 0) {
          const jId = hits[0]!.object.userData.jointId as ColabOnePose3DJointId | undefined;
          if (jId) {
            this.setSelectedJoint(jId);
            this.callbacks.onSelectJoint(jId);
          }
        }
      }
    } else if (this.pointerDownPos?.pointerId === ev.pointerId) {
      this.pointerDownPos = null;
    }
  };

  private handlePointerCancel = (ev: PointerEvent): void => {
    if (ev.pointerId === this.activeTransformPointerId) {
      this.activeTransformPointerId = null;
    }
    if (ev.pointerType === "touch") {
      this.activeTouchPointerIds.delete(ev.pointerId);
    }
    if (this.activeIKDrag && ev.pointerId === this.activeIKDrag.pointerId) {
      this.cancelIKDrag(true);
    }
    if (this.isTransformDragging || (this.transform as unknown as { dragging?: boolean } | null)?.dragging) {
      this.cancelTransformDrag(true);
    }
    if (this.multiTouchActive && this.activeTouchPointerIds.size === 0) {
      this.multiTouchActive = false;
      this.updateTransformAttachment();
    }
    this.pointerDownPos = null;
  };

  resize(): void {
    if (!this.renderer || this.disposed || this.isCapturing) return;
    const width = Math.max(this.container.clientWidth || 320, 120);
    const height = Math.max(this.container.clientHeight || 240, 120);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(width, height, false);
    this.transform?.setSize(width < 640 ? 1.15 : 0.85);
  }

  private animate = (): void => {
    if (this.disposed) return;
    this.rafId = window.requestAnimationFrame(this.animate);
    if (this.isCapturing || !this.webglReady) return;
    if (this.cameraAnim) {
      const elapsed = performance.now() - this.cameraAnim.startMs;
      const t = clampNum(elapsed / Math.max(1, this.cameraAnim.durationMs), 0, 1);
      const ease = 1 - Math.pow(1 - t, 3);
      const { from, to } = this.cameraAnim;
      let dAz = to.azimuth - from.azimuth;
      while (dAz > Math.PI) dAz -= Math.PI * 2;
      while (dAz < -Math.PI) dAz += Math.PI * 2;
      const interp: ColabOnePose3DCameraState = {
        azimuth: from.azimuth + dAz * ease,
        polar: from.polar + (to.polar - from.polar) * ease,
        distance: from.distance + (to.distance - from.distance) * ease,
        target: [
          from.target[0] + (to.target[0] - from.target[0]) * ease,
          from.target[1] + (to.target[1] - from.target[1]) * ease,
          from.target[2] + (to.target[2] - from.target[2]) * ease,
        ],
        fov: from.fov + (to.fov - from.fov) * ease,
      };
      this.applyCameraState(interp);
      if (t >= 1) {
        this.cameraAnim = null;
        this.state.camera = this.readCurrentCameraState();
      }
    } else {
      this.orbit?.update();
    }
    this.renderer?.render(this.scene, this.camera);
  };

  /**
   * Render a clean, neutral studio-lit PNG snapshot of the 3D mannequin at the exact target
   * aspect ratio with all UI gizmos, grids, IK handles, and bone highlights temporarily hidden.
   */
  async captureSnapshotBlob(exportWidth: number, exportHeight: number): Promise<Blob> {
    this.cancelIKDrag(true);
    this.cancelTransformDrag(true);
    const w = Math.max(256, Math.min(1600, Math.round(exportWidth)));
    const h = Math.max(256, Math.min(1600, Math.round(exportHeight)));

    // Flush any in-flight camera animation so exported frame matches saved poseData.camera 100%
    if (this.cameraAnim) {
      const dest = this.cameraAnim.to;
      this.cameraAnim = null;
      this.applyCameraState(dest);
      this.state.camera = { ...dest, target: [...dest.target] };
    }

    if (!this.renderer || !this.webglReady || this.renderer.getContext()?.isContextLost?.()) {
      return this.renderFallbackCanvasBlob(w, h);
    }

    const prevSize = new THREE.Vector2();
    this.renderer.getSize(prevSize);
    const prevPixelRatio = this.renderer.getPixelRatio();
    const prevAspect = this.camera.aspect;
    const prevFov = this.camera.fov;

    let restored = false;
    const restoreOnce = () => {
      if (restored) return;
      restored = true;
      this.restoreAfterCapture(prevFov, prevAspect, prevPixelRatio, prevSize);
      this.isCapturing = false;
      if (!this.disposed && this.renderer) {
        this.resize();
      }
    };

    this.isCapturing = true;
    try {
      this.editorHelpersGroup.visible = false;
      this.floorDisc.visible = false;
      if (this.transformHelper) this.transformHelper.visible = false;
      this.rig.setSelectedJoint(null);
      this.scene.background = new THREE.Color("#e6e6e6");

      const targetAspect = w / h;
      const heightFraction = prevAspect > 0 ? Math.min(1, prevAspect / targetAspect) : 1;
      const halfRad = THREE.MathUtils.degToRad(prevFov * 0.5);
      const exportFov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(halfRad) * heightFraction));
      this.camera.fov = exportFov;
      this.camera.aspect = targetAspect;
      this.camera.updateProjectionMatrix();
      this.renderer.setPixelRatio(1);
      this.renderer.setSize(w, h, false);
      this.renderer.render(this.scene, this.camera);

      if (this.renderer.getContext()?.isContextLost?.()) {
        restoreOnce();
        return this.renderFallbackCanvasBlob(w, h);
      }

      // Copy pixels synchronously into an offscreen 2D canvas so live WebGL restores IMMEDIATELY with zero flash!
      const copyCanvas = document.createElement("canvas");
      copyCanvas.width = w;
      copyCanvas.height = h;
      const copyCtx = copyCanvas.getContext("2d");
      if (copyCtx) {
        copyCtx.drawImage(this.renderer.domElement, 0, 0, w, h);
      }
      const sourceCanvas = copyCtx ? copyCanvas : this.renderer.domElement;

      // Restore live viewport + release isCapturing BEFORE async PNG encoding if we copied offscreen
      if (copyCtx) {
        restoreOnce();
      }

      const blob = await new Promise<Blob>((resolve, reject) => {
        const timer = window.setTimeout(
          () => reject(new Error("PNG snapshot encoding timed out")),
          5000,
        );
        sourceCanvas.toBlob((b) => {
          window.clearTimeout(timer);
          if (b && b.size > 0) resolve(b);
          else reject(new Error("WebGL PNG export returned empty blob"));
        }, "image/png");
      });
      return blob;
    } finally {
      restoreOnce();
    }
  }

  private restoreAfterCapture(
    prevFov: number,
    prevAspect: number,
    prevPixelRatio: number,
    prevSize: THREE.Vector2,
  ): void {
    if (this.disposed || !this.renderer) return;
    // Always derive live theme, selection, and gizmo state rather than re-applying pre-capture snapshots
    this.scene.background = new THREE.Color(this.darkTheme ? "#1a1f29" : "#ebeef2");
    this.editorHelpersGroup.visible = true;
    this.floorDisc.visible = true;
    this.rig.setSelectedJoint(this.selectedJoint);
    this.updateTransformAttachment();
    this.camera.fov = prevFov;
    this.camera.aspect = prevAspect;
    this.camera.updateProjectionMatrix();
    this.renderer.setPixelRatio(prevPixelRatio);
    this.renderer.setSize(prevSize.x, prevSize.y, false);
    if (this.webglReady && !this.renderer.getContext()?.isContextLost?.()) {
      this.renderer.render(this.scene, this.camera);
    }
  }

  /**
   * Software 2D silhouette fallback only used when WebGL context creation fails or is lost.
   */
  private async renderFallbackCanvasBlob(w: number, h: number): Promise<Blob> {
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    const prevAspect = this.camera.aspect;
    const prevFov = this.camera.fov;
    try {
      this.rig.applyState(this.state);
      this.applyCameraState(this.state.camera);
      const targetAspect = w / h;
      const liveW = Math.max(this.container.clientWidth || w, 1);
      const liveH = Math.max(this.container.clientHeight || h, 1);
      const heightFraction = Math.min(1, (liveW / liveH) / targetAspect);
      const halfRad = THREE.MathUtils.degToRad(this.state.camera.fov * 0.5);
      this.camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(halfRad) * heightFraction));
      this.camera.aspect = targetAspect;
      this.camera.updateProjectionMatrix();
      this.camera.updateMatrixWorld(true);

      if (ctx) {
        ctx.fillStyle = "#dedede";
        ctx.fillRect(0, 0, w, h);
        const proj = (pt: THREE.Vector3): [number, number] => {
          const p = pt.clone().project(this.camera);
          return [(p.x * 0.5 + 0.5) * w, (-p.y * 0.5 + 0.5) * h];
        };
        const projJoint = (jId: ColabOnePose3DJointId): [number, number] =>
          proj(this.rig.getJointWorldPosition(jId));
        const links: Array<[ColabOnePose3DJointId, ColabOnePose3DJointId, number]> = [
          ["hips", "spine", 24],
          ["spine", "chest", 28],
          ["chest", "neck", 16],
          ["neck", "head", 20],
          ["chest", "leftUpperArm", 16],
          ["leftUpperArm", "leftForearm", 14],
          ["leftForearm", "leftHand", 11],
          ["chest", "rightUpperArm", 16],
          ["rightUpperArm", "rightForearm", 14],
          ["rightForearm", "rightHand", 11],
          ["hips", "leftThigh", 20],
          ["leftThigh", "leftShin", 18],
          ["leftShin", "leftFoot", 14],
          ["hips", "rightThigh", 20],
          ["rightThigh", "rightShin", 18],
          ["rightShin", "rightFoot", 14],
        ];
        ctx.lineCap = "round";
        ctx.strokeStyle = "#b8ada2";
        for (const [a, b, lw] of links) {
          const [ax, ay] = projJoint(a);
          const [bx, by] = projJoint(b);
          ctx.lineWidth = lw * (w / 768);
          ctx.beginPath();
          ctx.moveTo(ax, ay);
          ctx.lineTo(bx, by);
          ctx.stroke();
        }
        // Project head center & crown in world space so head size scales accurately with camera distance
        const props = this.rig.getProportions();
        const headNode = this.rig.joints.get("head");
        const headCenter = headNode
          ? headNode.localToWorld(new THREE.Vector3(0, props.headRadiusY * 0.95, 0))
          : this.rig.getJointWorldPosition("head");
        const headTop = headNode
          ? headNode.localToWorld(new THREE.Vector3(0, props.headRadiusY * 1.9, 0))
          : headCenter.clone().add(new THREE.Vector3(0, props.headRadiusY, 0));
        const [hx, hy] = proj(headCenter);
        const [tx, ty] = proj(headTop);
        const headPxR = clampNum(Math.hypot(tx - hx, ty - hy), 8, w * 0.35, 28);
        ctx.fillStyle = "#c9beb3";
        ctx.beginPath();
        ctx.arc(hx, hy, headPxR, 0, Math.PI * 2);
        ctx.fill();
      }
    } finally {
      this.camera.fov = prevFov;
      this.camera.aspect = prevAspect;
      this.camera.updateProjectionMatrix();
    }
    return new Promise<Blob>((resolve, reject) => {
      canvas.toBlob((b) => (b && b.size > 0 ? resolve(b) : reject(new Error("Canvas export failed"))), "image/png");
    });
  }

  private cleanupWebGLBindings(): void {
    if (this.rafId) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = 0;
    }
    this.resizeObserver?.disconnect();
    this.resizeObserver = null;
    this.activeTouchPointerIds.clear();
    window.removeEventListener("pointermove", this.handlePointerMove);
    window.removeEventListener("pointerup", this.handlePointerUp);
    window.removeEventListener("pointercancel", this.handlePointerCancel);
    window.removeEventListener("blur", this.handleWindowBlur);
    if (this.renderer) {
      this.renderer.domElement.removeEventListener("pointerdown", this.handlePointerDownCapture, {
        capture: true,
      });
      this.renderer.domElement.removeEventListener("webglcontextlost", this.handleContextLost);
      this.renderer.domElement.removeEventListener("webglcontextrestored", this.handleContextRestored);
    }
    if (this.orbit) {
      this.orbit.removeEventListener("change", this.handleOrbitChange);
      this.orbit.removeEventListener("end", this.handleOrbitEnd);
      this.orbit.dispose();
      this.orbit = null;
    }
    if (this.transformHelper) {
      this.scene.remove(this.transformHelper);
      this.transformHelper = null;
    }
    if (this.transform) {
      this.transform.enabled = false;
      this.transform.detach();
      this.transform.dispose();
      this.transform = null;
    }
    if (this.renderer) {
      this.renderer.dispose();
      try {
        this.renderer.forceContextLoss();
      } catch {
        // Ignore if context is already lost
      }
      this.renderer.domElement.remove();
      this.renderer = null;
    }
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.cleanupWebGLBindings();
    this.keyLight.dispose();
    this.rig.dispose();
    for (const g of this.helperGeoms) g.dispose();
    for (const m of this.helperMats) m.dispose();
    this.disposeGrid(this.studioGrid);
  }
}

export interface ColabOnePose3DBatchRenderItem {
  id: string;
  state: ColabOnePose3DState;
}

export interface ColabOnePose3DBatchRenderResult {
  id: string;
  blob: Blob;
  poseData: ColabOnePose3DState;
  poseSummary: string;
  inferredView: ColabOnePose3DView;
}

/**
 * Headlessly render one or more converted 3D pose states into studio PNG blobs using a single
 * temporary offscreen ColabOnePose3DEngine instance, disposing all WebGL resources immediately.
 */
export async function renderColabOnePose3DBatchSnapshots(
  items: readonly ColabOnePose3DBatchRenderItem[],
  exportWidth: number,
  exportHeight: number,
): Promise<ColabOnePose3DBatchRenderResult[]> {
  if (!items.length) return [];
  if (typeof document === "undefined" || !document.body) {
    throw new Error("Offscreen 3D rendering requires a browser document");
  }
  const w = Math.max(256, Math.min(1600, Math.round(exportWidth)));
  const h = Math.max(256, Math.min(1600, Math.round(exportHeight)));
  const container = document.createElement("div");
  container.style.position = "fixed";
  container.style.left = "-10000px";
  container.style.top = "-10000px";
  container.style.width = `${w}px`;
  container.style.height = `${h}px`;
  container.style.pointerEvents = "none";
  container.style.visibility = "hidden";
  container.style.overflow = "hidden";
  document.body.appendChild(container);

  let engine: ColabOnePose3DEngine | null = null;
  const results: ColabOnePose3DBatchRenderResult[] = [];
  const targetAspect = w / h;
  try {
    engine = new ColabOnePose3DEngine(
      container,
      items[0]!.state,
      {
        onStateChange: () => {},
        onSelectJoint: () => {},
      },
      { darkTheme: false },
    );
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i]!;
      if (i > 0) {
        engine.setState(item.state, {
          syncCamera: true,
          animateCamera: false,
          clearPoles: true,
        });
      }
      const snapState = engine.prepareForSnapshot(w, h);
      const blob = await engine.captureSnapshotBlob(w, h);
      results.push({
        id: item.id,
        blob,
        poseData: snapState,
        poseSummary: describeColabOnePose3DState(snapState, targetAspect),
        inferredView: inferColabOnePose3DView(snapState),
      });
    }
    return results;
  } finally {
    engine?.dispose();
    container.remove();
  }
}
