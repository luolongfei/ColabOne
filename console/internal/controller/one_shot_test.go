package controller

import (
	"context"
	"encoding/base64"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func waitOneShotCondition(t *testing.T, timeout time.Duration, desc string, pred func() bool) {
	t.Helper()
	deadline := time.Now().Add(timeout)
	for time.Now().Before(deadline) {
		if pred() {
			return
		}
		time.Sleep(15 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for %s", desc)
}

func TestOneShotStartFromStoppedStartsDefaultGpuTemporarilyMountsDriveAndSubmitsAutoRelease(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok", "refresh_token": "rtok"})
	_ = h.vault.Set("cloud_project", "colabone-proj-oneshot")
	h.auth.driveScope = true
	h.auth.requiresQuota = true
	h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
		return "colabone-proj-oneshot", "reused_existing_project", nil
	}
	h.auth.buildRcloneFn = func(ctx context.Context, quotaProject string) (string, error) {
		return "[colabone_gdrive]\ntype = drive\nscope = drive\n", nil
	}

	// Explicitly turn OFF auto_drive and set default GPU to G4; one-shot must mount Drive
	// for this run ONLY without mutating settings.auto_drive!
	h.ctrl.mu.Lock()
	h.ctrl.settings["gpu"] = "G4"
	h.ctrl.settings["auto_drive"] = false
	h.ctrl.mu.Unlock()

	// Persist a draft media image (1x1 valid PNG) to verify draft snapshotting + upload.
	pngBytes := []byte{
		0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
		0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
		0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
		0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
		0xde, 0x00, 0x00, 0x00, 0x0c, 0x49, 0x44, 0x41,
		0x54, 0x08, 0xd7, 0x63, 0xf8, 0xcf, 0xc0, 0x00,
		0x00, 0x03, 0x01, 0x01, 0x00, 0x18, 0xdd, 0x8d,
		0xb0, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4e,
		0x44, 0xae, 0x42, 0x60, 0x82,
	}
	pngB64 := base64.StdEncoding.EncodeToString(pngBytes)
	if _, err := h.ctrl.Command(context.Background(), "comfyui.draft.media.save", map[string]any{
		"workflow_id": "wf-oneshot",
		"field_key":   "pipeline.model_image",
		"filename":    "model.png",
		"kind":        "image",
		"data":        pngB64,
	}); err != nil {
		t.Fatalf("draft.media.save failed: %v", err)
	}

	var (
		mu             sync.Mutex
		startGate      = make(chan struct{})
		startEntered   = make(chan struct{}, 2)
		driveConnected bool
		uploadedNames  []string
		runReqBody     map[string]any
		runSubmitted   = make(chan struct{}, 1)
		startCallCount int
	)

	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		mu.Lock()
		startCallCount++
		callNo := startCallCount
		mu.Unlock()
		if callNo == 1 {
			startEntered <- struct{}{}
			<-startGate
			h.provider.addManagedSession("ep-oneshot-1", gpu, "STANDARD", true)
			return map[string]any{"endpoint": "ep-oneshot-1"}, nil
		}
		h.provider.addManagedSession("ep-normal-2", gpu, "STANDARD", true)
		return map[string]any{"endpoint": "ep-normal-2"}, nil
	}

	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "drive/connect":
			driveConnected = true
			return map[string]any{"connected": true, "mode": "mount"}, nil
		case method == "POST" && path == "comfyui/inputs":
			bm := asMap(body)
			fn := asString(bm["filename"])
			uploadedNames = append(uploadedNames, fn)
			return map[string]any{
				"id":       "asset-" + fn,
				"filename": fn,
			}, nil
		case method == "POST" && path == "comfyui/run":
			runReqBody = deepCopyMap(asMap(body))
			select {
			case runSubmitted <- struct{}{}:
			default:
			}
			return map[string]any{
				"id":       "11111111111111111111111111111111",
				"kind":     "comfyui_run",
				"model_id": "wf-oneshot",
				"state":    "running",
			}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-oneshot-1",
					"protocol":     7,
					"idle_minutes": 30,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release", "comfyui_hf_token"},
					"drive":        map[string]any{"connected": driveConnected, "mode": "mount"},
				},
				"models":    []any{},
				"workflows": []map[string]any{{"id": "wf-oneshot", "name": "AI 模特换装棚拍"}},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	res, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-oneshot",
		"workflow_name": "AI 模特换装棚拍",
		"overrides":     map[string]any{"prompt": "studio portrait"},
		"inputs":        map[string]any{},
		"draft_media_refs": []any{
			map[string]any{"field_key": "pipeline.model_image", "workflow_id": "wf-oneshot"},
		},
		"inline_media": []any{
			map[string]any{"field_key": "pipeline.garment_image", "filename": "coat.png", "data": pngB64},
		},
	})
	if err != nil {
		t.Fatalf("comfyui.one_shot.start failed: %v", err)
	}
	if !asBool(asMap(res)["started"]) {
		t.Fatalf("expected started=true, got %#v", res)
	}

	// Wait until GPU Start enters provider.Start, then clear the draft to prove isolation!
	select {
	case <-startEntered:
	case <-time.After(3 * time.Second):
		t.Fatalf("timed out waiting for provider.Start")
	}
	if _, err := h.ctrl.Command(context.Background(), "comfyui.draft.clear", map[string]any{"workflow_id": "wf-oneshot"}); err != nil {
		t.Fatalf("comfyui.draft.clear failed: %v", err)
	}
	snapWaiting := h.ctrl.Snapshot()
	osSnap := asMap(snapWaiting["one_shot_workflow"])
	if osSnap == nil || asString(osSnap["state"]) != "waiting_gpu" || !asBool(osSnap["auto_release"]) || asString(osSnap["target_gpu"]) != "G4" {
		t.Fatalf("unexpected waiting one_shot_workflow snapshot: %#v", osSnap)
	}

	// Unblock GPU boot and wait for automatic workflow submission.
	close(startGate)
	select {
	case <-runSubmitted:
	case <-time.After(5 * time.Second):
		t.Fatalf("timed out waiting for automatic comfyui/run submission; snapshot=%#v", h.ctrl.Snapshot()["one_shot_workflow"])
	}

	// Wait for one_shot_workflow to clear cleanly after submission.
	waitOneShotCondition(t, 3*time.Second, "one_shot_workflow cleared", func() bool {
		return h.ctrl.Snapshot()["one_shot_workflow"] == nil
	})

	mu.Lock()
	defer mu.Unlock()
	if len(h.provider.startOpts) < 1 || !strings.Contains(h.provider.startOpts[0].RcloneConf, "[colabone_gdrive]") {
		t.Fatalf("expected temporary headless RcloneConf passed to provider.Start, got %#v", h.provider.startOpts)
	}
	if asBool(asMap(h.ctrl.Snapshot()["settings"])["auto_drive"]) {
		t.Fatalf("settings.auto_drive must remain false after one-shot run")
	}
	if len(uploadedNames) != 2 {
		t.Fatalf("expected 2 uploaded media inputs, got %v", uploadedNames)
	}
	if !asBool(runReqBody["auto_release_after_sync"]) {
		t.Fatalf("expected auto_release_after_sync=true in comfyui/run body, got %#v", runReqBody)
	}
	inputsMap := asMap(runReqBody["inputs"])
	if asString(inputsMap["pipeline.model_image"]) != "asset-model.png" || asString(inputsMap["pipeline.garment_image"]) != "asset-coat.png" {
		t.Fatalf("unexpected uploaded input IDs in comfyui/run: %#v", inputsMap)
	}

	// Verify next normal Start does NOT remember temporary Drive forcing!
	mu.Unlock()
	_ = h.vault.Delete("runtime_session:ep-oneshot-1")
	_ = h.vault.Delete("active_endpoint")
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "stopped"}})
	if err := h.ctrl.Start(context.Background(), false, "G4"); err != nil {
		mu.Lock()
		t.Fatalf("subsequent normal Start failed: %v", err)
	}
	mu.Lock()
	if len(h.provider.startOpts) != 2 {
		t.Fatalf("expected 2 provider.Start calls total, got %d", len(h.provider.startOpts))
	}
	if h.provider.startOpts[1].RcloneConf != "" {
		t.Fatalf("subsequent normal Start must respect settings.auto_drive=false and NOT pass RcloneConf, got %q", h.provider.startOpts[1].RcloneConf)
	}
}

func TestOneShotAttachToStartingGpuMountsDriveSilentlyAndRuns(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok", "refresh_token": "rtok"})
	_ = h.vault.Set("cloud_project", "colabone-proj-attach")
	h.auth.driveScope = true
	h.auth.requiresQuota = true
	h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
		return "colabone-proj-attach", "reused_existing_project", nil
	}
	h.auth.buildRcloneFn = func(ctx context.Context, quotaProject string) (string, error) {
		return "[colabone_gdrive]\ntype = drive\nscope = drive\n", nil
	}
	h.ctrl.mu.Lock()
	h.ctrl.settings["gpu"] = "G4"
	h.ctrl.settings["auto_drive"] = false
	h.ctrl.mu.Unlock()

	var (
		mu              sync.Mutex
		startGate       = make(chan struct{})
		startEntered    = make(chan struct{}, 1)
		uploadDriveConf int
		driveConnected  bool
		runReqBody      map[string]any
		runSubmitted    = make(chan struct{}, 1)
	)
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		startEntered <- struct{}{}
		<-startGate
		h.provider.addManagedSession("ep-attach", gpu, "STANDARD", true)
		return map[string]any{"endpoint": "ep-attach"}, nil
	}
	h.provider.uploadDriveFn = func(ctx context.Context, rcloneConf, endpoint string) error {
		mu.Lock()
		uploadDriveConf++
		mu.Unlock()
		return nil
	}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "drive/connect":
			driveConnected = true
			return map[string]any{"connected": true, "mode": "mount"}, nil
		case method == "POST" && path == "comfyui/run":
			runReqBody = deepCopyMap(asMap(body))
			select {
			case runSubmitted <- struct{}{}:
			default:
			}
			return map[string]any{
				"id":       "22222222222222222222222222222222",
				"kind":     "comfyui_run",
				"model_id": "wf-attach",
				"state":    "running",
			}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-attach",
					"protocol":     7,
					"idle_minutes": 30,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
					"drive":        map[string]any{"connected": driveConnected, "mode": "mount"},
				},
				"models":    []any{},
				"workflows": []map[string]any{{"id": "wf-attach", "name": "Attach WF"}},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	// 1. User manually starts GPU first (with auto_drive=false) — simulates queueing like screenshot!
	if _, err := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{"gpu": "G4"}); err != nil {
		t.Fatalf("runtime.start failed: %v", err)
	}
	select {
	case <-startEntered:
	case <-time.After(3 * time.Second):
		t.Fatalf("timed out waiting for runtime.start")
	}

	// 2. While GPU is queueing, user clicks 即跑即释 — must attach cleanly without starting a 2nd GPU!
	res, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-attach",
		"workflow_name": "Attach WF",
		"overrides":     map[string]any{},
		"inputs":        map[string]any{},
	})
	if err != nil {
		t.Fatalf("attach comfyui.one_shot.start failed: %v", err)
	}
	if !asBool(asMap(res)["attached"]) {
		t.Fatalf("expected attached=true when GPU is already starting, got %#v", res)
	}

	// 3. Unblock GPU start -> one-shot coordinator must silently mount Drive and run with auto_release!
	close(startGate)
	select {
	case <-runSubmitted:
	case <-time.After(5 * time.Second):
		t.Fatalf("timed out waiting for attached one-shot run; snapshot=%#v", h.ctrl.Snapshot()["one_shot_workflow"])
	}
	waitOneShotCondition(t, 3*time.Second, "one_shot_workflow cleared", func() bool {
		return h.ctrl.Snapshot()["one_shot_workflow"] == nil
	})

	mu.Lock()
	defer mu.Unlock()
	if len(h.provider.startOpts) != 1 {
		t.Fatalf("expected only 1 provider.Start call when attaching, got %d", len(h.provider.startOpts))
	}
	if uploadDriveConf != 1 {
		t.Fatalf("expected silent Drive upload during post-boot fallback, got %d", uploadDriveConf)
	}
	if !asBool(runReqBody["auto_release_after_sync"]) {
		t.Fatalf("expected auto_release_after_sync=true, got %#v", runReqBody)
	}
	if asBool(asMap(h.ctrl.Snapshot()["settings"])["auto_drive"]) {
		t.Fatalf("settings.auto_drive must stay false")
	}
}

func TestOneShotDisableAutoReleaseWhileWaitingKeepsGpu(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	h.auth.driveScope = true
	h.ctrl.mu.Lock()
	h.ctrl.settings["gpu"] = "T4"
	h.ctrl.settings["auto_drive"] = false
	h.ctrl.mu.Unlock()

	var (
		mu           sync.Mutex
		startGate    = make(chan struct{})
		startEntered = make(chan struct{}, 1)
		runReqBody   map[string]any
		runSubmitted = make(chan struct{}, 1)
	)
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		startEntered <- struct{}{}
		<-startGate
		h.provider.addManagedSession("ep-keep", gpu, "STANDARD", true)
		return map[string]any{"endpoint": "ep-keep"}, nil
	}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "comfyui/run":
			runReqBody = deepCopyMap(asMap(body))
			select {
			case runSubmitted <- struct{}{}:
			default:
			}
			return map[string]any{
				"id":       "33333333333333333333333333333333",
				"kind":     "comfyui_run",
				"model_id": "wf-keep",
				"state":    "running",
			}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-keep",
					"protocol":     7,
					"idle_minutes": 30,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
					"drive":        map[string]any{"connected": false, "mode": "disabled"},
				},
				"models":    []any{},
				"workflows": []map[string]any{{"id": "wf-keep", "name": "Keep WF"}},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-keep",
		"workflow_name": "Keep WF",
		"overrides":     map[string]any{},
		"inputs":        map[string]any{},
	}); err != nil {
		t.Fatalf("one_shot.start failed: %v", err)
	}
	select {
	case <-startEntered:
	case <-time.After(3 * time.Second):
		t.Fatalf("timed out waiting for start")
	}

	// User returns while waiting and turns OFF auto-release to keep the GPU!
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.set_auto_release", map[string]any{
		"enabled": false,
	}); err != nil {
		t.Fatalf("set_auto_release(false) failed: %v", err)
	}
	osSnap := asMap(h.ctrl.Snapshot()["one_shot_workflow"])
	if asBool(osSnap["auto_release"]) {
		t.Fatalf("expected auto_release=false in snapshot, got %#v", osSnap)
	}

	close(startGate)
	select {
	case <-runSubmitted:
	case <-time.After(5 * time.Second):
		t.Fatalf("timed out waiting for workflow submission")
	}

	mu.Lock()
	defer mu.Unlock()
	if _, hasAR := runReqBody["auto_release_after_sync"]; hasAR {
		t.Fatalf("expected auto_release_after_sync omitted when user turned off auto_release, got %#v", runReqBody)
	}
}

func TestOneShotCancelWorkflowOnlyAndRuntimeStartCancel(t *testing.T) {
	// (a) Cancel one-shot workflow ONLY -> GPU still starts, workflow does NOT run.
	t.Run("cancel_workflow_only", func(t *testing.T) {
		h := newTestHarness(t, false)
		_ = h.vault.Set("colab", map[string]any{"token": "tok"})
		h.auth.driveScope = true
		h.ctrl.mu.Lock()
		h.ctrl.settings["gpu"] = "T4"
		h.ctrl.settings["auto_drive"] = false
		h.ctrl.mu.Unlock()

		var (
			mu           sync.Mutex
			startGate    = make(chan struct{})
			startEntered = make(chan struct{}, 1)
			runCalls     int
		)
		h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
			startEntered <- struct{}{}
			<-startGate
			h.provider.addManagedSession("ep-cancel-wf", gpu, "STANDARD", true)
			return map[string]any{"endpoint": "ep-cancel-wf"}, nil
		}
		h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
			mu.Lock()
			defer mu.Unlock()
			if method == "POST" && path == "comfyui/run" {
				runCalls++
			}
			if method == "GET" && path == "snapshot" {
				return map[string]any{
					"runtime": map[string]any{"state": "ready", "id": "ep-cancel-wf", "protocol": 7, "idle_minutes": 30},
					"models":  []any{},
				}, nil
			}
			return map[string]any{"ok": true}, nil
		}

		if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
			"workflow_id": "wf-cancel",
			"overrides":   map[string]any{},
			"inputs":      map[string]any{},
		}); err != nil {
			t.Fatalf("one_shot.start failed: %v", err)
		}
		<-startEntered

		cancelRes, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.cancel", map[string]any{
			"cancel_gpu_start": false,
		})
		if err != nil || !asBool(asMap(cancelRes)["cancelled"]) || asBool(asMap(cancelRes)["gpu_cancelled"]) {
			t.Fatalf("unexpected cancel result: err=%v res=%#v", err, cancelRes)
		}
		if h.ctrl.Snapshot()["one_shot_workflow"] != nil {
			t.Fatalf("expected one_shot_workflow nil after cancel")
		}
		close(startGate)
		waitOneShotCondition(t, 3*time.Second, "GPU ready after workflow-only cancel", func() bool {
			return asString(asMap(h.ctrl.Snapshot()["runtime"])["state"]) == "ready" && h.ctrl.Snapshot()["operation"] == nil
		})
		time.Sleep(80 * time.Millisecond)
		mu.Lock()
		defer mu.Unlock()
		if runCalls != 0 {
			t.Fatalf("expected 0 comfyui/run calls after cancelling one-shot, got %d", runCalls)
		}
	})

	// (b) runtime.start.cancel automatically cancels waiting one-shot workflow too!
	t.Run("runtime_start_cancel_clears_one_shot", func(t *testing.T) {
		h := newTestHarness(t, false)
		_ = h.vault.Set("colab", map[string]any{"token": "tok"})
		h.auth.driveScope = true
		h.ctrl.mu.Lock()
		h.ctrl.settings["gpu"] = "G4"
		h.ctrl.settings["auto_drive"] = false
		h.ctrl.mu.Unlock()

		startEntered := make(chan struct{}, 1)
		h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
			startEntered <- struct{}{}
			<-opts.CancelEvent.Chan()
			return nil, &ColabOneOperationCancelled{Message: "已取消 GPU 分配", Source: "GPU"}
		}

		if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
			"workflow_id": "wf-cancel-gpu",
			"overrides":   map[string]any{},
			"inputs":      map[string]any{},
		}); err != nil {
			t.Fatalf("one_shot.start failed: %v", err)
		}
		<-startEntered

		res, err := h.ctrl.Command(context.Background(), "runtime.start.cancel", nil)
		if err != nil || !asBool(asMap(res)["cancelled"]) {
			t.Fatalf("runtime.start.cancel failed: err=%v res=%#v", err, res)
		}
		waitOneShotCondition(t, 3*time.Second, "operation and one_shot cleared", func() bool {
			snap := h.ctrl.Snapshot()
			return snap["operation"] == nil && snap["one_shot_workflow"] == nil
		})
	})
}

func TestOneShotValidationGuardsAndDriveUnavailableKeepsGpu(t *testing.T) {
	h := newTestHarness(t, false)

	// 1. Guest share forbidden.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"_share_id":   "share-abc",
		"workflow_id": "wf-1",
	}); err == nil || !strings.Contains(err.Error(), "分享模式不支持") {
		t.Fatalf("expected share rejection, got %v", err)
	}

	// 2. Requires Google login.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id": "wf-1",
	}); err == nil || !strings.Contains(err.Error(), "请先登录 Google") {
		t.Fatalf("expected login rejection, got %v", err)
	}

	// 3. Requires Google Drive authorization.
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	h.auth.driveScope = false
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id": "wf-1",
	}); err == nil || !strings.Contains(err.Error(), "Google 云盘授权") {
		t.Fatalf("expected Drive auth rejection, got %v", err)
	}

	// 4. Drive fails to mount silently after GPU boots -> keeps GPU alive & transitions one_shot_workflow to failed!
	h.auth.driveScope = true
	h.auth.requiresQuota = true
	h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
		return "", "gcp_tos_required", errors.New("tos required")
	}
	h.ctrl.mu.Lock()
	h.ctrl.settings["gpu"] = "T4"
	h.ctrl.settings["auto_drive"] = false
	h.ctrl.mu.Unlock()

	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		h.provider.addManagedSession("ep-nodrive", gpu, "STANDARD", true)
		return map[string]any{"endpoint": "ep-nodrive"}, nil
	}
	h.provider.checkDriveFSFn = func(ctx context.Context, endpoint string) (bool, string, error) {
		return false, "", nil
	}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if method == "GET" && path == "snapshot" {
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-nodrive",
					"protocol":     7,
					"idle_minutes": 30,
					"drive":        map[string]any{"connected": false, "mode": "disabled"},
				},
				"models": []any{},
			}, nil
		}
		return map[string]any{"ok": true}, nil
	}

	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-nodrive",
		"workflow_name": "No Drive WF",
		"overrides":     map[string]any{},
		"inputs":        map[string]any{},
	}); err != nil {
		t.Fatalf("one_shot.start failed: %v", err)
	}

	waitOneShotCondition(t, 4*time.Second, "one_shot_workflow failed when Drive cannot mount silently", func() bool {
		osSnap := asMap(h.ctrl.Snapshot()["one_shot_workflow"])
		return osSnap != nil && asString(osSnap["state"]) == "failed"
	})
	snap := h.ctrl.Snapshot()
	if asString(asMap(snap["runtime"])["state"]) != "ready" {
		t.Fatalf("GPU must remain ready when silent Drive mount fails, got %#v", snap["runtime"])
	}
	if !strings.Contains(asString(asMap(snap["one_shot_workflow"])["error"]), "未能自动挂载 Google 云盘") {
		t.Fatalf("unexpected error message: %#v", snap["one_shot_workflow"])
	}

	// Dismissing failed alert clears one_shot_workflow.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.cancel", nil); err != nil {
		t.Fatalf("dismiss failed: %v", err)
	}
	if h.ctrl.Snapshot()["one_shot_workflow"] != nil {
		t.Fatalf("expected one_shot_workflow cleared after dismiss")
	}
}

func TestOneShotAudioExtractChunkedStagingAndUpload(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	_ = h.vault.Set("cloud_project", "colabone-proj-ae")
	h.auth.driveScope = true
	h.auth.requiresQuota = true
	h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
		return "colabone-proj-ae", "reused_existing_project", nil
	}
	h.auth.buildRcloneFn = func(ctx context.Context, quotaProject string) (string, error) {
		return "[colabone_gdrive]\ntype = drive\nscope = drive\n", nil
	}
	h.ctrl.mu.Lock()
	h.ctrl.settings["gpu"] = "G4"
	h.ctrl.settings["auto_drive"] = true
	h.ctrl.mu.Unlock()

	rawMedia := []byte("RIFF0000WAVEfmt mock-audio-payload-for-oneshot-chunked-staging")
	stageID := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	mid := len(rawMedia) / 2
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   stageID,
		"filename":   "demo.wav",
		"total_size": len(rawMedia),
		"offset":     0,
		"data":       base64.StdEncoding.EncodeToString(rawMedia[:mid]),
	}); err != nil {
		t.Fatalf("stage chunk 1 failed: %v", err)
	}
	res2, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   stageID,
		"filename":   "demo.wav",
		"total_size": len(rawMedia),
		"offset":     mid,
		"data":       base64.StdEncoding.EncodeToString(rawMedia[mid:]),
	})
	if err != nil || !asBool(asMap(res2)["complete"]) {
		t.Fatalf("stage chunk 2 failed: err=%v res=%#v", err, res2)
	}

	var (
		mu              sync.Mutex
		driveConnected  bool
		aeChunksCount   int
		aeFinished      bool
		runReqBody      map[string]any
		runSubmitted    = make(chan struct{}, 1)
	)
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		h.provider.addManagedSession("ep-ae", gpu, "STANDARD", true)
		return map[string]any{"endpoint": "ep-ae"}, nil
	}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "drive/connect":
			driveConnected = true
			return map[string]any{"connected": true, "mode": "mount"}, nil
		case method == "POST" && path == "comfyui/audio_extract/upload/init":
			return map[string]any{"ok": true, "upload_id": "up-ae-1", "chunk_size": 1024 * 1024}, nil
		case method == "POST" && path == "comfyui/audio_extract/upload/chunk":
			aeChunksCount++
			return map[string]any{"ok": true}, nil
		case method == "POST" && path == "comfyui/audio_extract/upload/finish":
			aeFinished = true
			return map[string]any{"ok": true, "media_input_id": "ae-media-123", "filename": "demo.wav"}, nil
		case method == "POST" && path == "comfyui/run":
			runReqBody = deepCopyMap(asMap(body))
			select {
			case runSubmitted <- struct{}{}:
			default:
			}
			return map[string]any{"id": "44444444444444444444444444444444", "state": "running"}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-ae",
					"protocol":     7,
					"idle_minutes": 30,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release", "comfyui_audio_extract"},
					"drive":        map[string]any{"connected": driveConnected, "mode": "mount"},
				},
				"models":    []any{},
				"workflows": []map[string]any{{"id": "wf-ae", "name": "万能声音提取"}},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-ae",
		"workflow_name": "万能声音提取",
		"overrides":     map[string]any{"pipeline.mode": "vocals"},
		"inputs":        map[string]any{},
		"audio_extract_stage": map[string]any{
			"stage_id": stageID,
			"filename": "demo.wav",
		},
	}); err != nil {
		t.Fatalf("one_shot.start audio_extract failed: %v", err)
	}

	select {
	case <-runSubmitted:
	case <-time.After(5 * time.Second):
		t.Fatalf("timed out waiting for audio_extract one-shot run; snapshot=%#v", h.ctrl.Snapshot()["one_shot_workflow"])
	}
	waitOneShotCondition(t, 3*time.Second, "one_shot_workflow cleared", func() bool {
		return h.ctrl.Snapshot()["one_shot_workflow"] == nil
	})

	mu.Lock()
	defer mu.Unlock()
	if aeChunksCount < 1 || !aeFinished {
		t.Fatalf("expected chunked audio upload to complete, chunks=%d finished=%v", aeChunksCount, aeFinished)
	}
	ov := asMap(runReqBody["overrides"])
	if asString(ov["pipeline.media_input_id"]) != "ae-media-123" || asString(ov["pipeline.media_filename"]) != "demo.wav" {
		t.Fatalf("unexpected audio_extract overrides: %#v", ov)
	}
	if !asBool(runReqBody["auto_release_after_sync"]) {
		t.Fatalf("expected auto_release_after_sync=true, got %#v", runReqBody)
	}
}

func TestOneShotReEnableAutoReleaseDuringUploadMountsDriveBeforeSubmit(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	_ = h.vault.Set("cloud_project", "colabone-proj-reenable")
	h.auth.driveScope = true
	h.auth.requiresQuota = true
	h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
		return "colabone-proj-reenable", "reused_existing_project", nil
	}
	h.auth.buildRcloneFn = func(ctx context.Context, quotaProject string) (string, error) {
		return "[colabone_gdrive]\ntype = drive\nscope = drive\n", nil
	}
	h.ctrl.mu.Lock()
	h.ctrl.settings["gpu"] = "G4"
	h.ctrl.settings["auto_drive"] = false
	h.ctrl.mu.Unlock()

	var (
		mu              sync.Mutex
		startGate       = make(chan struct{})
		startEntered    = make(chan struct{}, 1)
		uploadEntered   = make(chan struct{}, 1)
		uploadGate      = make(chan struct{})
		driveConnected  bool
		driveUploadConf int
		runReqBody      map[string]any
		runSubmitted    = make(chan struct{}, 1)
	)
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		startEntered <- struct{}{}
		<-startGate
		h.provider.addManagedSession("ep-reenable", gpu, "STANDARD", true)
		return map[string]any{"endpoint": "ep-reenable"}, nil
	}
	h.provider.uploadDriveFn = func(ctx context.Context, rcloneConf, endpoint string) error {
		mu.Lock()
		driveUploadConf++
		mu.Unlock()
		return nil
	}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if method == "POST" && path == "comfyui/inputs" {
			uploadEntered <- struct{}{}
			<-uploadGate
			return map[string]any{"id": "asset-re-1", "filename": "x.png"}, nil
		}
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "drive/connect":
			driveConnected = true
			return map[string]any{"connected": true, "mode": "mount"}, nil
		case method == "POST" && path == "comfyui/run":
			runReqBody = deepCopyMap(asMap(body))
			select {
			case runSubmitted <- struct{}{}:
			default:
			}
			return map[string]any{"id": "55555555555555555555555555555555", "state": "running"}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-reenable",
					"protocol":     7,
					"idle_minutes": 30,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
					"drive":        map[string]any{"connected": driveConnected, "mode": "mount"},
				},
				"models":    []any{},
				"workflows": []map[string]any{{"id": "wf-re", "name": "ReEnable WF"}},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	// Start GPU manually with auto_drive=false so Start() boots WITHOUT mounting Drive,
	// then attach one-shot, disable auto_release before boot completes, and re-enable mid-upload!
	if _, err := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{"gpu": "G4"}); err != nil {
		t.Fatalf("runtime.start failed: %v", err)
	}
	<-startEntered
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-re",
		"workflow_name": "ReEnable WF",
		"overrides":     map[string]any{},
		"inputs":        map[string]any{},
		"inline_media": []any{
			map[string]any{"field_key": "pipeline.image", "filename": "x.png", "data": base64.StdEncoding.EncodeToString([]byte("pngdata"))},
		},
	}); err != nil {
		t.Fatalf("one_shot.start attach failed: %v", err)
	}

	// User disables auto_release while waiting -> Drive mount skipped initially after GPU boots.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.set_auto_release", map[string]any{"enabled": false}); err != nil {
		t.Fatalf("set_auto_release(false) failed: %v", err)
	}
	close(startGate)

	// Wait until media upload begins, then user toggles auto_release BACK ON mid-upload!
	select {
	case <-uploadEntered:
	case <-time.After(4 * time.Second):
		t.Fatalf("timed out waiting for media upload")
	}
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.set_auto_release", map[string]any{"enabled": true}); err != nil {
		t.Fatalf("set_auto_release(true) failed: %v", err)
	}
	close(uploadGate)

	select {
	case <-runSubmitted:
	case <-time.After(5 * time.Second):
		t.Fatalf("timed out waiting for workflow submit after re-enabling auto_release; snapshot=%#v", h.ctrl.Snapshot()["one_shot_workflow"])
	}
	mu.Lock()
	defer mu.Unlock()
	if driveUploadConf != 1 || !driveConnected {
		t.Fatalf("expected silent Drive mount before submit after mid-upload re-enable, uploadConf=%d connected=%v", driveUploadConf, driveConnected)
	}
	if !asBool(runReqBody["auto_release_after_sync"]) {
		t.Fatalf("expected auto_release_after_sync=true, got %#v", runReqBody)
	}
}

func TestOneShotSilentDriveFSNeverSticksOperationAndAbortsIfAuthURLRequested(t *testing.T) {
	t.Run("silent_drivefs_succeeds_without_touching_operation", func(t *testing.T) {
		h := newTestHarness(t, false)
		_ = h.vault.Set("colab", map[string]any{"token": "tok"})
		h.auth.driveScope = true
		h.auth.requiresQuota = true
		h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
			return "", "gcp_tos_required", errors.New("tos required")
		}
		h.ctrl.mu.Lock()
		h.ctrl.settings["gpu"] = "G4"
		h.ctrl.settings["auto_drive"] = false
		h.ctrl.mu.Unlock()

		var (
			mu             sync.Mutex
			startGate      = make(chan struct{})
			startEntered   = make(chan struct{}, 1)
			driveConnected bool
			runSubmitted   = make(chan struct{}, 1)
		)
		h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
			startEntered <- struct{}{}
			<-startGate
			h.provider.addManagedSession("ep-dfs-ok", gpu, "STANDARD", true)
			return map[string]any{"endpoint": "ep-dfs-ok"}, nil
		}
		h.provider.checkDriveFSFn = func(ctx context.Context, endpoint string) (bool, string, error) {
			return true, "", nil
		}
		h.provider.mountDriveFSFn = func(ctx context.Context, opts ColabOneDriveMountOptions) (map[string]any, error) {
			return map[string]any{"ok": true}, nil
		}
		h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
			mu.Lock()
			defer mu.Unlock()
			switch {
			case method == "POST" && path == "drive/connect":
				driveConnected = true
				return map[string]any{"connected": true, "mode": "colab_drivefs"}, nil
			case method == "POST" && path == "comfyui/run":
				select {
				case runSubmitted <- struct{}{}:
				default:
				}
				return map[string]any{"id": "66666666666666666666666666666666", "state": "running"}, nil
			case method == "GET" && path == "snapshot":
				return map[string]any{
					"runtime": map[string]any{
						"state":        "ready",
						"id":           "ep-dfs-ok",
						"protocol":     7,
						"idle_minutes": 30,
						"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
						"drive":        map[string]any{"connected": driveConnected, "mode": "colab_drivefs"},
					},
					"models":    []any{},
					"workflows": []map[string]any{{"id": "wf-dfs", "name": "DFS WF"}},
				}, nil
			default:
				return map[string]any{"ok": true}, nil
			}
		}

		// Attach while GPU is already starting with auto_drive=false so post-boot mountDriveSilentlyForOneShot runs!
		if _, err := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{"gpu": "G4"}); err != nil {
			t.Fatalf("runtime.start failed: %v", err)
		}
		<-startEntered
		if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
			"workflow_id":   "wf-dfs",
			"workflow_name": "DFS WF",
			"overrides":     map[string]any{},
			"inputs":        map[string]any{},
		}); err != nil {
			t.Fatalf("one_shot.start attach failed: %v", err)
		}
		close(startGate)

		select {
		case <-runSubmitted:
		case <-time.After(5 * time.Second):
			t.Fatalf("timed out waiting for DriveFS one-shot submit; snap=%#v", h.ctrl.Snapshot()["one_shot_workflow"])
		}
		waitOneShotCondition(t, 3*time.Second, "one_shot cleared and operation nil", func() bool {
			snap := h.ctrl.Snapshot()
			return snap["one_shot_workflow"] == nil && snap["operation"] == nil
		})
		if asString(h.ctrl.Snapshot()["auth_url"]) != "" {
			t.Fatalf("silent DriveFS must never set auth_url, got %q", asString(h.ctrl.Snapshot()["auth_url"]))
		}
	})

	t.Run("silent_drivefs_aborts_immediately_if_interactive_auth_url_fired", func(t *testing.T) {
		h := newTestHarness(t, false)
		_ = h.vault.Set("colab", map[string]any{"token": "tok"})
		h.auth.driveScope = true
		h.auth.requiresQuota = true
		h.auth.ensureQuotaFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
			return "", "gcp_tos_required", errors.New("tos required")
		}
		h.provider.addManagedSession("ep-dfs-auth", "G4", "STANDARD", true)
		h.ctrl.Update(map[string]any{
			"runtime": map[string]any{
				"state":        "ready",
				"id":           "ep-dfs-auth",
				"protocol":     7,
				"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
				"drive":        map[string]any{"connected": false, "mode": "disabled"},
			},
		})
		h.provider.checkDriveFSFn = func(ctx context.Context, endpoint string) (bool, string, error) {
			return true, "", nil
		}
		h.provider.mountDriveFSFn = func(ctx context.Context, opts ColabOneDriveMountOptions) (map[string]any, error) {
			if opts.OnAuthURL != nil {
				opts.OnAuthURL("https://accounts.google.com/o/oauth2/auth")
			}
			<-opts.CancelEvent.Chan()
			return nil, errors.New("cancelled interactive prompt")
		}

		if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
			"workflow_id":   "wf-dfs-auth",
			"workflow_name": "DFS Auth WF",
			"overrides":     map[string]any{},
			"inputs":        map[string]any{},
		}); err != nil {
			t.Fatalf("one_shot.start failed: %v", err)
		}
		waitOneShotCondition(t, 4*time.Second, "one_shot failed gracefully on interactive DriveFS prompt", func() bool {
			osSnap := asMap(h.ctrl.Snapshot()["one_shot_workflow"])
			return osSnap != nil && asString(osSnap["state"]) == "failed"
		})
		snap := h.ctrl.Snapshot()
		if snap["operation"] != nil || asString(snap["auth_url"]) != "" {
			t.Fatalf("aborted silent DriveFS must leave operation=nil and auth_url empty, got op=%#v auth_url=%q", snap["operation"], asString(snap["auth_url"]))
		}
	})
}

func TestOneShotChunkedStagingRejectsSparseHolesAndBadSHA256(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	h.auth.driveScope = true

	// 1. Non-zero initial offset must be rejected.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
		"filename":   "bad.wav",
		"total_size": 20,
		"offset":     10,
		"data":       base64.StdEncoding.EncodeToString([]byte("0123456789")),
	}); err == nil || !strings.Contains(err.Error(), "偏移量 0") {
		t.Fatalf("expected offset-0 rejection, got %v", err)
	}

	// 2. Sparse hole (gap between chunks) must be rejected.
	sid := "cccccccccccccccccccccccccccccccc"
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   sid,
		"filename":   "gap.wav",
		"total_size": 20,
		"offset":     0,
		"data":       base64.StdEncoding.EncodeToString([]byte("01234")),
	}); err != nil {
		t.Fatalf("chunk 0 failed: %v", err)
	}
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   sid,
		"filename":   "gap.wav",
		"total_size": 20,
		"offset":     10,
		"data":       base64.StdEncoding.EncodeToString([]byte("0123456789")),
	}); err == nil || !strings.Contains(err.Error(), "不连续") {
		t.Fatalf("expected sparse gap rejection, got %v", err)
	}

	// 3. Mismatched SHA-256 on claim must be rejected.
	sid2 := "dddddddddddddddddddddddddddddddd"
	payloadBytes := []byte("0123456789")
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   sid2,
		"filename":   "hash.wav",
		"total_size": len(payloadBytes),
		"offset":     0,
		"data":       base64.StdEncoding.EncodeToString(payloadBytes),
	}); err != nil {
		t.Fatalf("stage valid chunk failed: %v", err)
	}
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id": "wf-hash",
		"overrides":   map[string]any{},
		"inputs":      map[string]any{},
		"audio_extract_stage": map[string]any{
			"stage_id": sid2,
			"filename": "hash.wav",
			"sha256":   "0000000000000000000000000000000000000000000000000000000000000000",
		},
	}); err == nil || !strings.Contains(err.Error(), "哈希校验失败") {
		t.Fatalf("expected SHA-256 mismatch rejection, got %v", err)
	}
}

func TestOneShotCancelDuringSubmitCancelsRemoteTask(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	h.auth.driveScope = true
	h.provider.addManagedSession("ep-race-cancel", "G4", "STANDARD", true)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-race-cancel",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
			"drive":        map[string]any{"connected": true, "mode": "mount"},
		},
		"workflows": []map[string]any{{"id": "wf-race", "name": "Race WF"}},
	})

	var (
		mu              sync.Mutex
		runEntered      = make(chan struct{}, 1)
		runGate         = make(chan struct{})
		cancelledTaskID string
		disarmedAR      bool
		cancelDone      = make(chan struct{}, 1)
	)
	taskID := "77777777777777777777777777777777"
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if method == "POST" && path == "comfyui/run" {
			runEntered <- struct{}{}
			<-runGate
			// Simulate remote having accepted POST just before local cancel propagated.
			return map[string]any{"id": taskID, "state": "running"}, nil
		}
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "DELETE" && path == "tasks/"+taskID:
			cancelledTaskID = taskID
			select {
			case cancelDone <- struct{}{}:
			default:
			}
			return map[string]any{"ok": true}, nil
		case method == "POST" && path == "comfyui/auto-release":
			if !asBool(asMap(body)["enabled"]) {
				disarmedAR = true
			}
			return map[string]any{"enabled": asBool(asMap(body)["enabled"]), "state": "idle"}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-race-cancel",
					"protocol":     7,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
					"drive":        map[string]any{"connected": true, "mode": "mount"},
				},
				"models": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-race",
		"workflow_name": "Race WF",
		"overrides":     map[string]any{},
		"inputs":        map[string]any{},
	}); err != nil {
		t.Fatalf("one_shot.start failed: %v", err)
	}
	<-runEntered

	// User cancels one-shot while POST comfyui/run is mid-flight!
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.cancel", nil); err != nil {
		t.Fatalf("one_shot.cancel failed: %v", err)
	}
	close(runGate)

	select {
	case <-cancelDone:
	case <-time.After(4 * time.Second):
		t.Fatalf("expected remote task cancel DELETE tasks/%s when cancelled mid-submit", taskID)
	}
	waitOneShotCondition(t, 3*time.Second, "auto-release disarmed after mid-submit cancel", func() bool {
		mu.Lock()
		defer mu.Unlock()
		return cancelledTaskID == taskID && disarmedAR
	})
}

func TestOneShotCancelDuringSubmitErrorDisarmsAutoReleaseAndStageCancelRejectsChunks(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	h.auth.driveScope = true
	h.provider.addManagedSession("ep-err-cancel", "G4", "STANDARD", true)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-err-cancel",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
			"drive":        map[string]any{"connected": true, "mode": "mount"},
		},
	})

	var (
		mu         sync.Mutex
		runEntered = make(chan struct{}, 1)
		runGate    = make(chan struct{})
		disarmedAR bool
	)
	h.provider.mu.Lock()
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		switch {
		case method == "POST" && path == "comfyui/run":
			select {
			case runEntered <- struct{}{}:
			default:
			}
			<-runGate
			return nil, context.Canceled
		case method == "POST" && path == "comfyui/auto-release":
			mu.Lock()
			if !asBool(asMap(body)["enabled"]) {
				disarmedAR = true
			}
			mu.Unlock()
			return map[string]any{"enabled": asBool(asMap(body)["enabled"]), "state": "idle"}, nil
		case method == "GET" && path == "snapshot":
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-err-cancel",
					"protocol":     7,
					"capabilities": []any{"comfyui", "comfyui_workflow_auto_release"},
					"drive":        map[string]any{"connected": true, "mode": "mount"},
				},
				"models": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}
	h.provider.mu.Unlock()

	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-err-cancel",
		"workflow_name": "Err Cancel WF",
		"overrides":     map[string]any{},
		"inputs":        map[string]any{},
	}); err != nil {
		t.Fatalf("one_shot.start failed: %v", err)
	}
	<-runEntered

	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.cancel", nil); err != nil {
		t.Fatalf("one_shot.cancel failed: %v", err)
	}
	close(runGate)

	waitOneShotCondition(t, 3*time.Second, "auto-release disarmed after cancelled comfyui.run error", func() bool {
		mu.Lock()
		defer mu.Unlock()
		return disarmedAR
	})

	// Stage cancel marks cancelled under st.mu and removes staging dir cleanly.
	stageID := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	if _, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.stage_media_chunk", map[string]any{
		"stage_id":   stageID,
		"filename":   "voice.wav",
		"total_size": 10,
		"offset":     0,
		"data":       base64.StdEncoding.EncodeToString([]byte("hello")),
	}); err != nil {
		t.Fatalf("initial stage_media_chunk failed: %v", err)
	}
	h.ctrl.mu.Lock()
	st := h.ctrl.oneShotMediaStages[stageID]
	h.ctrl.mu.Unlock()
	if st == nil {
		t.Fatal("expected stage created")
	}
	h.ctrl.cancelOneShotForAccountSwitchOrClose()
	st.mu.Lock()
	wasCancelled := st.cancelled
	stageDir := filepath.Dir(st.FilePath)
	st.mu.Unlock()
	if !wasCancelled {
		t.Fatal("expected stage marked cancelled on cancelOneShotForAccountSwitchOrClose")
	}
	if _, statErr := os.Stat(stageDir); !os.IsNotExist(statErr) {
		t.Fatalf("expected stage directory removed, statErr=%v", statErr)
	}
}
