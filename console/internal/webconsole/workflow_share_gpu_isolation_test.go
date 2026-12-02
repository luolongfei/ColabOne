package webconsole

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"
	"time"
)

func TestWorkflowShareSharedModeReusesHostOnlyAndBlocksGuestControls(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 5, 10, 0, 0, 0, time.UTC))
	var mu sync.Mutex
	var hostReady = true

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		Now:       clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			isHostReady := hostReady
			mu.Unlock()
			switch action {
			case "share.runtime.snapshot":
				ep := shareAsString(payload["_share_endpoint"])
				if ep == "ep-other-share" {
					return `{"runtime":{"state":"ready","id":"ep-other-share","gpu":{"name":"NVIDIA L4"},"comfyui":{"state":"ready","auto_release":{"enabled":false}}},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":2.0}}`, nil
				}
				if ep == "" && isHostReady {
					return `{"runtime":{"state":"ready","id":"ep-host","gpu":{"name":"NVIDIA A100"},"comfyui":{"state":"ready","auto_release":{"enabled":false}}},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":5.0}}`, nil
				}
				return `{"runtime":{"state":"stopped","id":""},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":0}}`, nil
			case "snapshot":
				if isHostReady {
					return `{"runtime":{"state":"ready","id":"ep-host","gpu":{"name":"NVIDIA A100"}},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":5.0}}`, nil
				}
				return `{"runtime":{"state":"stopped","id":""},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":0}}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	// Default create MUST default to gpu_mode="shared" and allow_gpu_start=false.
	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Shared Host Demo",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
	})
	if err != nil {
		t.Fatalf("CreateWorkflowShare failed: %v", err)
	}
	if share.GPUMode != WorkflowShareGPUModeShared || share.AllowGPUStart {
		t.Fatalf("expected default gpu_mode=shared allow_gpu_start=false, got mode=%q allow_gpu_start=%v", share.GPUMode, share.AllowGPUStart)
	}

	// Snapshot in shared mode sees host GPU, but exposes NO stop/auto-release controls.
	req := httptest.NewRequest(http.MethodGet, "http://localhost/api/share/snapshot", nil)
	rec := httptest.NewRecorder()
	wc.handleShareSnapshot(rec, req, share.ID)
	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200 snapshot, got %d: %s", rec.Code, rec.Body.String())
	}
	var snap map[string]any
	if err := json.Unmarshal(rec.Body.Bytes(), &snap); err != nil {
		t.Fatalf("decode snapshot: %v", err)
	}
	rt := shareAsMap(snap["runtime"])
	meta := shareAsMap(snap["share"])
	if shareAsString(rt["state"]) != "ready" {
		t.Fatalf("expected shared guest to see host ready GPU, got %#v", rt["state"])
	}
	if shareAsString(meta["gpu_mode"]) != WorkflowShareGPUModeShared {
		t.Fatalf("expected share.gpu_mode=shared, got %#v", meta["gpu_mode"])
	}
	if shareAsBool(meta["can_stop_gpu"]) || shareAsBool(meta["can_auto_release"]) || shareAsBool(meta["owns_active_gpu"]) {
		t.Fatalf("shared-mode guest must never have stop/auto_release/owns flags, got %#v", meta)
	}

	// All GPU lifecycle mutations MUST be blocked with 403 in shared mode.
	for _, tc := range []struct {
		action  string
		payload map[string]any
	}{
		{"runtime.start", map[string]any{"gpu": "L4"}},
		{"runtime.release", map[string]any{}},
		{"comfyui.auto_release", map[string]any{"enabled": true}},
		{"share.gpu.settings", map[string]any{"gpu": "L4"}},
	} {
		resp := colabOneLifecycleCommand(wc, share.ID, tc.action, tc.payload)
		if resp.Code != http.StatusForbidden {
			t.Fatalf("shared-mode %s expected 403, got %d: %s", tc.action, resp.Code, resp.Body.String())
		}
	}

	// When host GPU is stopped while another share owns ep-other-share, shared-mode guest MUST see stopped.
	mu.Lock()
	hostReady = false
	mu.Unlock()
	wc.mu.Lock()
	wc.shareGPUOwners["ep-other-share"] = colabOneShareGPUOwner{ShareID: "other-share-id"}
	wc.mu.Unlock()

	rec2 := httptest.NewRecorder()
	wc.handleShareSnapshot(rec2, httptest.NewRequest(http.MethodGet, "http://localhost/api/share/snapshot", nil), share.ID)
	var snap2 map[string]any
	_ = json.Unmarshal(rec2.Body.Bytes(), &snap2)
	if got := shareAsString(shareAsMap(snap2["runtime"])["state"]); got != "stopped" {
		t.Fatalf("shared-mode guest must see stopped when host is stopped even if another share GPU runs, got %q", got)
	}
}

func TestWorkflowShareDedicatedModeIsolatesFromHostAndOtherShares(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 5, 11, 0, 0, 0, time.UTC))
	var mu sync.Mutex
	startCalls := []map[string]any{}
	routedActions := []struct {
		action   string
		endpoint string
		skip     bool
	}{}
	liveDedicated := map[string]bool{}

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		Now:       clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			defer mu.Unlock()
			switch action {
			case "share.runtime.snapshot":
				ep := shareAsString(payload["_share_endpoint"])
				if ep == "" {
					// Host GPU is always running!
					return `{"runtime":{"state":"stopped","id":""},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":0}}`, nil
				}
				if liveDedicated[ep] {
					return `{"runtime":{"state":"ready","id":"` + ep + `","gpu":{"name":"NVIDIA L4"},"comfyui":{"state":"ready","auto_release":{"enabled":false}}},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":2.0}}`, nil
				}
				return `{"runtime":{"state":"stopped","id":""},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":0}}`, nil
			case "snapshot":
				return `{"runtime":{"state":"ready","id":"ep-host","gpu":{"name":"NVIDIA A100"}},"workflows":[{"id":"fashion-tryon-h3","name":"TryOn"}],"comfy_outputs":[],"account":{"logged_in":true,"rate":5.0}}`, nil
			case "runtime.start":
				cp := map[string]any{}
				for k, v := range payload {
					cp[k] = v
				}
				startCalls = append(startCalls, cp)
				ep := "ep-share-" + shareAsString(payload["_share_id"])
				liveDedicated[ep] = true
				return `{"ok":true,"started":true,"endpoint":"` + ep + `","gpu":"L4"}`, nil
			case "runtime.release":
				ep := shareAsString(payload["endpoint"])
				routedActions = append(routedActions, struct {
					action   string
					endpoint string
					skip     bool
				}{action: action, endpoint: ep, skip: shareAsBool(payload["_share_skip_force_prompt"])})
				delete(liveDedicated, ep)
				return `{"ok":true}`, nil
			case "comfyui.run":
				routedActions = append(routedActions, struct {
					action   string
					endpoint string
					skip     bool
				}{action: action, endpoint: shareAsString(payload["_share_endpoint"])})
				return `{"ok":true,"task":{"id":"task-1"}}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	shareA, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label: "Share A", WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: "24h",
		GPUMode: WorkflowShareGPUModeDedicated, CULimit: float64Ptr(100),
	})
	if err != nil {
		t.Fatalf("create shareA: %v", err)
	}
	shareB, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label: "Share B", WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: "24h",
		GPUMode: WorkflowShareGPUModeDedicated, CULimit: float64Ptr(100),
	})
	if err != nil {
		t.Fatalf("create shareB: %v", err)
	}

	// 1. Even though host ep-host is ready, dedicated Share A sees "stopped" before starting its own GPU.
	rec := httptest.NewRecorder()
	wc.handleShareSnapshot(rec, httptest.NewRequest(http.MethodGet, "http://localhost/api/share/snapshot", nil), shareA.ID)
	var snapA0 map[string]any
	_ = json.Unmarshal(rec.Body.Bytes(), &snapA0)
	if got := shareAsString(shareAsMap(snapA0["runtime"])["state"]); got != "stopped" {
		t.Fatalf("dedicated Share A must see stopped before starting its own GPU (never host GPU), got %q", got)
	}

	// 2. Share A starts its own dedicated GPU: MUST allocate new GPU (NOT reuse host GPU).
	startRespA := colabOneLifecycleCommand(wc, shareA.ID, "runtime.start", map[string]any{"gpu": "L4"})
	if startRespA.Code != http.StatusOK {
		t.Fatalf("Share A runtime.start failed (%d): %s", startRespA.Code, startRespA.Body.String())
	}
	var startBodyA map[string]any
	_ = json.Unmarshal(startRespA.Body.Bytes(), &startBodyA)
	if shareAsBool(startBodyA["reused"]) {
		t.Fatalf("Share A must allocate a dedicated GPU, not reuse host GPU")
	}

	mu.Lock()
	if len(startCalls) != 1 {
		mu.Unlock()
		t.Fatalf("expected 1 start call, got %d", len(startCalls))
	}
	if shareAsString(startCalls[0]["_share_id"]) != shareA.ID || shareAsString(startCalls[0]["_share_start_token"]) == "" || shareAsString(startCalls[0]["gpu"]) != "L4" {
		mu.Unlock()
		t.Fatalf("expected dedicated isolation flags on runtime.start, got %#v", startCalls[0])
	}
	mu.Unlock()

	// Simulate monitor tick reporting the newly allocated dedicated endpoint for Share A.
	expectedEP := "ep-share-" + shareA.ID
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: float64(clock.Now().Unix()), LoggedIn: true, Balance: 100, HasBalance: true, Rate: 2.0,
		RuntimeState: "ready", RuntimeID: "ep-host",
		Instances: []ColabOneShareMonitorInstance{
			{RuntimeID: "ep-host", RuntimeState: "ready", Rate: 5.0},
			{RuntimeID: expectedEP, RuntimeState: "ready", Rate: 2.0, ShareID: shareA.ID},
		},
		KnownRuntimeIDs: []string{"ep-host", expectedEP},
		InventoryReady:  true,
	})

	// 3. Share A calling runtime.start again while owning its GPU returns reused=true (max 1 GPU per share).
	startRespA2 := colabOneLifecycleCommand(wc, shareA.ID, "runtime.start", map[string]any{"gpu": "L4"})
	if startRespA2.Code != http.StatusOK {
		t.Fatalf("Share A second runtime.start failed (%d): %s", startRespA2.Code, startRespA2.Body.String())
	}
	var startBodyA2 map[string]any
	_ = json.Unmarshal(startRespA2.Body.Bytes(), &startBodyA2)
	if !shareAsBool(startBodyA2["reused"]) {
		t.Fatalf("Share A second start should reuse its own dedicated GPU (max 1 per share), got %#v", startBodyA2)
	}

	// 4. Share B still sees "stopped" and CANNOT release Share A's GPU!
	recB := httptest.NewRecorder()
	wc.handleShareSnapshot(recB, httptest.NewRequest(http.MethodGet, "http://localhost/api/share/snapshot", nil), shareB.ID)
	var snapB map[string]any
	_ = json.Unmarshal(recB.Body.Bytes(), &snapB)
	if got := shareAsString(shareAsMap(snapB["runtime"])["state"]); got != "stopped" {
		t.Fatalf("Share B must see stopped while only host + Share A GPUs run, got %q", got)
	}
	relRespB := colabOneLifecycleCommand(wc, shareB.ID, "runtime.release", map[string]any{})
	if relRespB.Code != http.StatusForbidden {
		t.Fatalf("Share B must get 403 trying to release without owning a GPU, got %d: %s", relRespB.Code, relRespB.Body.String())
	}

	// 5. Share A comfyui.run and runtime.release route strictly to ep-share-<shareA.ID>.
	runRespA := colabOneLifecycleCommand(wc, shareA.ID, "comfyui.run", map[string]any{
		"workflow_id": "fashion-tryon-h3",
		"inputs":      map[string]any{},
	})
	if runRespA.Code != http.StatusOK {
		t.Fatalf("Share A comfyui.run failed (%d): %s", runRespA.Code, runRespA.Body.String())
	}
	relRespA := colabOneLifecycleCommand(wc, shareA.ID, "runtime.release", map[string]any{})
	if relRespA.Code != http.StatusOK {
		t.Fatalf("Share A runtime.release failed (%d): %s", relRespA.Code, relRespA.Body.String())
	}

	mu.Lock()
	defer mu.Unlock()
	if len(routedActions) != 2 {
		t.Fatalf("expected 2 routed actions (run + release), got %#v", routedActions)
	}
	if routedActions[0].action != "comfyui.run" || routedActions[0].endpoint != expectedEP {
		t.Fatalf("expected comfyui.run routed to %q, got %#v", expectedEP, routedActions[0])
	}
	if routedActions[1].action != "runtime.release" || routedActions[1].endpoint != expectedEP || !routedActions[1].skip {
		t.Fatalf("expected runtime.release routed to %q with skip_force_prompt=true, got %#v", expectedEP, routedActions[1])
	}
}

func TestWorkflowShareHotSwitchDedicatedToSharedAndLegacyMigration(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 5, 12, 0, 0, 0, time.UTC))
	vault := newMemoryVault()
	var releasedEP string

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     vault,
		Now:       clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			if action == "runtime.share_force_release" || action == "runtime.release" {
				releasedEP = shareAsString(payload["endpoint"])
				return `{"ok":true,"started":false,"already_stopped":true}`, nil
			}
			if action == "share.runtime.snapshot" || action == "snapshot" {
				return `{"runtime":{"state":"stopped","id":""},"workflows":[],"comfy_outputs":[],"account":{"logged_in":true}}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label: "Switch Test", WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: "24h",
		GPUMode: WorkflowShareGPUModeDedicated, CULimit: float64Ptr(100),
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	wc.mu.Lock()
	wc.shareGPUOwners["ep-ded-1"] = colabOneShareGPUOwner{ShareID: share.ID}
	wc.gpuOwnerShareID, wc.gpuOwnerRuntimeID = share.ID, "ep-ded-1"
	wc.mu.Unlock()

	// Hot-switch dedicated -> shared with stop_active_gpu=true MUST release ep-ded-1.
	sharedMode := WorkflowShareGPUModeShared
	detail, err := wc.UpdateWorkflowShare(context.Background(), share.ID, ColabOneWorkflowShareUpdateRequest{
		GPUMode:       &sharedMode,
		StopActiveGPU: true,
	})
	if err != nil {
		t.Fatalf("UpdateWorkflowShare dedicated->shared failed: %v", err)
	}
	if releasedEP != "ep-ded-1" {
		t.Fatalf("expected dedicated GPU ep-ded-1 to be released, got %q", releasedEP)
	}
	if detail.Share.GPUMode != WorkflowShareGPUModeShared || detail.Share.AllowGPUStart || detail.Share.OwnsActiveGPU {
		t.Fatalf("expected switched share to be shared with no active GPU ownership, got %+v", detail.Share)
	}

	// Legacy migration check: persisted v1 share -> shared; persisted v2 share with allow_gpu_start=true -> dedicated.
	v1 := &colabOneWorkflowShareRecord{
		ID:            "legacy-v1",
		PolicyVersion: 0,
		WorkflowIDs:   []string{"fashion-tryon-h3"},
	}
	v2LegacyDedicated := &colabOneWorkflowShareRecord{
		ID:            "legacy-v2-ded",
		PolicyVersion: 2,
		AllowGPUUse:   true,
		AllowGPUStart: true,
		WorkflowIDs:   []string{"fashion-tryon-h3"},
	}
	applyLegacyWorkflowShareMigration(v1)
	applyLegacyWorkflowShareMigration(v2LegacyDedicated)
	if v1.GPUMode != WorkflowShareGPUModeShared || v1.AllowGPUStart {
		t.Fatalf("v1 migration must default to shared/false, got mode=%q start=%v", v1.GPUMode, v1.AllowGPUStart)
	}
	if v2LegacyDedicated.GPUMode != WorkflowShareGPUModeDedicated || !v2LegacyDedicated.AllowGPUStart {
		t.Fatalf("v2 legacy allow_gpu_start=true must migrate to dedicated/true, got mode=%q start=%v", v2LegacyDedicated.GPUMode, v2LegacyDedicated.AllowGPUStart)
	}

	// Also verify invalid gpu_mode on PATCH is rejected with 400.
	badBody, _ := json.Marshal(map[string]any{"gpu_mode": "invalid_mode"})
	req := httptest.NewRequest(http.MethodPatch, "http://localhost/api/workflow-shares/"+share.ID, bytes.NewReader(badBody))
	rec := httptest.NewRecorder()
	wc.handleHostWorkflowShareUpdate(rec, req, share.ID)
	if rec.Code != http.StatusBadRequest {
		t.Fatalf("expected 400 on invalid gpu_mode, got %d: %s", rec.Code, rec.Body.String())
	}
}
