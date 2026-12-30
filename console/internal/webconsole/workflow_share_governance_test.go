package webconsole

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func float64Ptr(v float64) *float64 { return &v }

func mustJSONString(t *testing.T, v any) string {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatalf("marshal json: %v", err)
	}
	return string(b)
}

func TestWorkflowShareLegacyMigrationAndNewDefaults(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 7, 1, 12, 0, 0, 0, time.UTC))

	// Write a legacy v0 workflow_shares file (no policy_version, no governance fields).
	legacyNonce := base64.RawURLEncoding.EncodeToString([]byte("0123456789abcdef"))
	legacyPayload := map[string]any{
		"version": 1,
		"shares": []map[string]any{
			{
				"id":           "0123456789ab",
				"label":        "Legacy Link",
				"title":        "Legacy Space",
				"workflow_ids": []string{"fashion-tryon-h3"},
				"ttl_mode":     "forever",
				"nonce":        legacyNonce,
				"created_at":   clock.Now().Unix(),
			},
		},
	}
	raw, _ := json.Marshal(legacyPayload)
	if err := os.WriteFile(filepath.Join(dir, WorkflowSharesFilename), raw, 0o600); err != nil {
		t.Fatalf("write legacy store: %v", err)
	}

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		Now:       clock.Now,
	})
	defer wc.Close()

	// Legacy share must load with safe conservative defaults:
	// allow_gpu_use=true, allow_gpu_start=false, cu_limit=0, other entitlements=true.
	state := wc.WorkflowSharesState()
	if len(state.Shares) != 1 {
		t.Fatalf("expected 1 legacy share, got %d", len(state.Shares))
	}
	leg := state.Shares[0]
	if !leg.AllowGPUUse || leg.GPUMode != WorkflowShareGPUModeShared || leg.AllowGPUStart || leg.CULimit != 0 ||
		!leg.AllowExternalAPI || !leg.AllowDownloadOutput || !leg.AllowDeleteOutput || !leg.AllowDriveExport {
		t.Fatalf("unexpected legacy migrated defaults: %+v", leg)
	}

	// Newly created share (omitting optional fields) defaults to shared host GPU mode:
	// allow_gpu_use=true, gpu_mode=shared, allow_gpu_start=false, cu_limit=100, entitlements=true.
	created, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Modern Link",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
	})
	if err != nil {
		t.Fatalf("CreateWorkflowShare failed: %v", err)
	}
	if !created.AllowGPUUse || created.GPUMode != WorkflowShareGPUModeShared || created.AllowGPUStart || created.CULimit != 100 ||
		!created.AllowExternalAPI || !created.AllowDownloadOutput || !created.AllowDeleteOutput || !created.AllowDriveExport {
		t.Fatalf("unexpected new share defaults: %+v", created)
	}
}

func TestWorkflowShareRealTimeCUMeteringAndEnforcement(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 7, 1, 14, 0, 0, 0, time.UTC))

	var mu sync.Mutex
	var cancelledIDs []string
	var forceReleased []string

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		Now:       clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			defer mu.Unlock()
			switch action {
			case "task.cancel":
				cancelledIDs = append(cancelledIDs, shareAsString(payload["id"]))
				return `{"ok":true}`, nil
			case "runtime.share_force_release":
				forceReleased = append(forceReleased, shareAsString(payload["endpoint"]))
				return `{"ok":true,"started":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	// --- Scenario 1: Share-owned GPU bills full runtime, no double-count on balance settlement, immediate force-release on exhaustion ---
	share1, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Owned GPU Quota",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
		CULimit:     float64Ptr(1.0),
	})
	if err != nil {
		t.Fatalf("create share1: %v", err)
	}
	wc.mu.Lock()
	wc.gpuOwnerShareID = share1.ID
	wc.gpuOwnerRuntimeID = "gpu-t4-001"
	wc.mu.Unlock()
	t0 := float64(clock.Now().Unix())
	wc.recordShareTask(share1.ID, "task-gpu-1", "fashion-tryon-h3", "comfyui_workflow", nil, t0, false)

	// Initial anchor tick: balance 100.0, rate 3.6 CU/hr (0.001 CU/sec).
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0, LoggedIn: true, Balance: 100.0, HasBalance: true, Rate: 3.6,
		RuntimeState: "ready", RuntimeID: "gpu-t4-001",
		RunningTasks: []ColabOneShareMonitorTask{{ID: "task-gpu-1", State: "running", LocalAPI: false}},
	})

	// 100 seconds pass, balance hasn't settled yet -> rate estimates +0.10 CU.
	clock.Advance(100 * time.Second)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 100, LoggedIn: true, Balance: 100.0, HasBalance: true, Rate: 3.6,
		RuntimeState: "ready", RuntimeID: "gpu-t4-001",
		RunningTasks: []ColabOneShareMonitorTask{{ID: "task-gpu-1", State: "running", LocalAPI: false}},
	})

	// Another 100 seconds pass, Colab balance settles -0.25 CU total (0.10 already estimated + 0.15 net delta -> total 0.25, NOT 0.35!).
	clock.Advance(100 * time.Second)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 200, LoggedIn: true, Balance: 99.75, HasBalance: true, Rate: 3.6,
		RuntimeState: "ready", RuntimeID: "gpu-t4-001",
		RunningTasks: []ColabOneShareMonitorTask{{ID: "task-gpu-1", State: "running", LocalAPI: false}},
	})

	wc.mu.Lock()
	usedMid := wc.workflowShares[share1.ID].CUUsed
	wc.mu.Unlock()
	if usedMid < 0.24 || usedMid > 0.26 {
		t.Fatalf("expected ~0.25 CU (no double-count), got %.4f", usedMid)
	}

	// Balance drops another 0.80 CU -> total 1.05 >= 1.0 limit -> MUST cancel share task AND force-release share-owned GPU!
	clock.Advance(100 * time.Second)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 300, LoggedIn: true, Balance: 98.95, HasBalance: true, Rate: 3.6,
		RuntimeState: "ready", RuntimeID: "gpu-t4-001",
		RunningTasks: []ColabOneShareMonitorTask{{ID: "task-gpu-1", State: "running", LocalAPI: false}},
	})

	mu.Lock()
	gotCancelled := append([]string(nil), cancelledIDs...)
	gotReleased := append([]string(nil), forceReleased...)
	cancelledIDs = nil
	forceReleased = nil
	mu.Unlock()

	if len(gotCancelled) != 1 || gotCancelled[0] != "task-gpu-1" {
		t.Fatalf("expected share task-gpu-1 cancelled on exhaustion, got %v", gotCancelled)
	}
	if len(gotReleased) != 1 || gotReleased[0] != "gpu-t4-001" {
		t.Fatalf("expected share-owned GPU gpu-t4-001 force-released on exhaustion, got %v", gotReleased)
	}

	// --- Scenario 2: Host-owned GPU -> hitting CU limit cancels ONLY share's task and NEVER releases host GPU! ---
	share2, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Host GPU Borrow Quota",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
		CULimit:     float64Ptr(0.5),
	})
	if err != nil {
		t.Fatalf("create share2: %v", err)
	}
	wc.mu.Lock()
	wc.gpuOwnerShareID = ""
	wc.gpuOwnerRuntimeID = ""
	wc.mu.Unlock()

	clock.Advance(30 * time.Second)
	tBase2 := float64(clock.Now().Unix())
	wc.recordShareTask(share2.ID, "task-borrow-1", "fashion-tryon-h3", "comfyui_workflow", nil, tBase2, false)

	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: tBase2, LoggedIn: true, Balance: 98.95, HasBalance: true, Rate: 7.2,
		RuntimeState: "ready", RuntimeID: "gpu-host-a100",
		RunningTasks: []ColabOneShareMonitorTask{
			{ID: "task-borrow-1", State: "running", LocalAPI: false},
			{ID: "task-host-unrelated", State: "running", LocalAPI: false},
		},
	})
	clock.Advance(300 * time.Second)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: tBase2 + 300, LoggedIn: true, Balance: 98.35, HasBalance: true, Rate: 7.2,
		RuntimeState: "ready", RuntimeID: "gpu-host-a100",
		RunningTasks: []ColabOneShareMonitorTask{
			{ID: "task-borrow-1", State: "running", LocalAPI: false},
			{ID: "task-host-unrelated", State: "running", LocalAPI: false},
		},
	})

	mu.Lock()
	gotCancelled = append([]string(nil), cancelledIDs...)
	gotReleased = append([]string(nil), forceReleased...)
	mu.Unlock()

	if len(gotCancelled) != 1 || gotCancelled[0] != "task-borrow-1" {
		t.Fatalf("expected only share2 task-borrow-1 cancelled, got %v", gotCancelled)
	}
	if len(gotReleased) != 0 {
		t.Fatalf("host-owned GPU MUST NOT be force-released when guest hits CU limit, got %v", gotReleased)
	}
}

func TestWorkflowShareHostGovernanceAndGuestParityEndToEnd(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 7, 2, 10, 0, 0, 0, time.UTC))

	const localOutID = "11112222333344445555666677778888"
	localOutBytes := []byte("fake-png-local-api-output")

	var mu sync.Mutex
	runtimeState := "stopped"
	runtimeID := ""
	bridgeLog := []struct {
		action  string
		payload map[string]any
	}{}
	activeTasks := []map[string]any{}
	liveOutputs := []map[string]any{}

	buildSnap := func() string {
		snap := map[string]any{
			"account": map[string]any{"logged_in": true, "balance": 500.0, "rate": 2.4},
			"runtime": map[string]any{
				"state": runtimeState,
				"id":    runtimeID,
				"gpu":   map[string]any{"name": "NVIDIA L4"},
				"tasks": activeTasks,
				"idle":  map[string]any{"timeout_seconds": 1800},
			},
			"workflows": []map[string]any{
				{
					"id":     "fashion-tryon-h3",
					"name":   "AI Try-On",
					"source": "builtin",
					"inputs": []map[string]any{},
				},
			},
			"comfy_outputs": liveOutputs,
			"ai_providers": map[string]any{
				"openai":     map[string]any{"configured": true, "masked_key": "sk-host***"},
				"volcengine": map[string]any{"configured": false},
			},
		}
		b, _ := json.Marshal(snap)
		return string(b)
	}

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		Now:       clock.Now,
		FetchSnapshot: func(_ context.Context) (string, error) {
			mu.Lock()
			defer mu.Unlock()
			return buildSnap(), nil
		},
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			defer mu.Unlock()
			cp := map[string]any{}
			for k, v := range payload {
				cp[k] = v
			}
			bridgeLog = append(bridgeLog, struct {
				action  string
				payload map[string]any
			}{action: action, payload: cp})

			switch action {
			case "snapshot":
				return buildSnap(), nil
			case "ai.providers.get":
				return mustJSONString(t, map[string]any{
					"ok": true,
					"providers": map[string]any{
						"openai": map[string]any{"configured": true, "masked_key": "sk-guest***"},
					},
				}), nil
			case "ai.providers.save", "ai.providers.clear", "ai.providers.test":
				return `{"ok":true,"providers":{}}`, nil
			case "share.guest_config.summary":
				return mustJSONString(t, map[string]any{
					"ok": true,
					"ai_providers": map[string]any{
						"openai": map[string]any{"configured": true, "masked_api_key": "sk-guest***"},
					},
					"model_count": 3,
				}), nil
			case "fashion.tryon.run_api":
				// Produce a local_api output even while runtimeState == "stopped"!
				liveOutputs = append(liveOutputs, map[string]any{
					"id":            localOutID,
					"task_id":       "api-task-1",
					"workflow_id":   "fashion-tryon-h3",
					"workflow_name": "AI Try-On",
					"kind":          "image",
					"filename":      "tryon_api.png",
					"extension":     "png",
					"mime":          "image/png",
					"size":          len(localOutBytes),
					"created_at":    float64(clock.Now().Unix()),
					"storage":       "local_api",
					"provider_name": "Seedream",
				})
				return `{"ok":true,"task_id":"api-task-1"}`, nil
			case "runtime.start":
				runtimeState = "ready"
				runtimeID = "gpu-guest-l4"
				return `{"ok":true,"started":true}`, nil
			case "runtime.release", "runtime.share_force_release":
				runtimeState = "stopped"
				runtimeID = ""
				return `{"ok":true,"started":true}`, nil
			case "task.cancel":
				return `{"ok":true}`, nil
			case "comfyui.output.delete":
				liveOutputs = nil
				return `{"ok":true}`, nil
			case "share.cleanup":
				return `{"ok":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
		ServeShareOutputMedia: func(_ context.Context, rw http.ResponseWriter, r *http.Request, outputID string) {
			if outputID != localOutID {
				http.NotFound(rw, r)
				return
			}
			rw.Header().Set("Content-Type", "image/png")
			if r.Method == http.MethodHead {
				rw.WriteHeader(http.StatusOK)
				return
			}
			_, _ = rw.Write(localOutBytes)
		},
		StreamShareOutputMedia: func(_ context.Context, outputID string, dst io.Writer, _ bool) (ColabOneOutputStreamMeta, error) {
			if outputID != localOutID {
				return ColabOneOutputStreamMeta{}, os.ErrNotExist
			}
			n, err := dst.Write(localOutBytes)
			return ColabOneOutputStreamMeta{
				ID:       localOutID,
				Filename: "tryon_api.png",
				Size:     int64(n),
			}, err
		},
	})
	defer wc.Close()

	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:  boolPtr(true),
		BindMode: strPtr("loopback"),
		Port:     intPtr(reserveFreePort(t)),
	}); err != nil {
		t.Fatalf("enable webconsole: %v", err)
	}
	host := strings.TrimPrefix(wc.State().LocalURL, "http://")
	passcode, _ := wc.Passcode()
	hostCookie := loginForCookie(t, wc.Handler(), host, passcode, nil)

	// 1. Host creates dedicated-GPU share with allowed_gpus=["L4","T4"], cu_limit=50.
	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "VIP Designer",
		Title:       "Try-On Space",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
		GPUMode:     WorkflowShareGPUModeDedicated,
		CULimit:     float64Ptr(50),
		AllowedGPUs: []string{"L4", "T4"},
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	guestCookie := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, share.LocalURL))

	// 2. Host /api/command MUST block internal share commands.
	for _, internal := range []string{"runtime.share_policy", "runtime.share_force_release", "share.cleanup", "share.guest_config.summary", "share.runtime.snapshot"} {
		req := httptest.NewRequest(http.MethodPost, "http://"+host+"/api/command", strings.NewReader(`{"action":"`+internal+`","payload":{}}`))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set(ClientHeaderName, ClientHeaderValue)
		req.AddCookie(hostCookie)
		rec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rec, req)
		if rec.Code != http.StatusForbidden {
			t.Fatalf("host /api/command %s expected 403, got %d", internal, rec.Code)
		}
	}
	// Guest /api/share/command also blocks internal commands.
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "share.cleanup", map[string]any{"_share_id": share.ID}, nil); rec.Code != http.StatusForbidden {
		t.Fatalf("guest share.cleanup expected 403, got %d", rec.Code)
	}

	// 3. Guest saves isolated AI provider -> bridge receives injected _share_id + _forbid_loopback=true.
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    "https://api.openai.com/v1",
		"api_key":     "sk-guest-1234",
	}, nil); rec.Code != http.StatusOK {
		t.Fatalf("guest ai.providers.save expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	mu.Lock()
	lastCall := bridgeLog[len(bridgeLog)-1]
	mu.Unlock()
	if lastCall.action != "ai.providers.save" || lastCall.payload["_share_id"] != share.ID || lastCall.payload["_forbid_loopback"] != true {
		t.Fatalf("expected _share_id=%s and _forbid_loopback=true injected, got %+v", share.ID, lastCall)
	}

	// 4. Guest runs external API try-on while GPU is STOPPED, then downloads output + ZIP offline!
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "fashion.tryon.run_api", map[string]any{
		"provider": "volcengine",
	}, nil); rec.Code != http.StatusOK {
		t.Fatalf("guest fashion.tryon.run_api offline expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	// Reconcile via snapshot so local_api output is attributed to the share.
	snapReq := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
	snapReq.AddCookie(guestCookie)
	snapRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(snapRec, snapReq)
	if snapRec.Code != http.StatusOK {
		t.Fatalf("guest snapshot expected 200, got %d", snapRec.Code)
	}
	// Download local_api output ZIP while GPU is STILL STOPPED!
	zipReq := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/outputs/zip?ids="+localOutID+"&name=works.zip", nil)
	zipReq.AddCookie(guestCookie)
	zipRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(zipRec, zipReq)
	if zipRec.Code != http.StatusOK {
		t.Fatalf("guest offline local_api ZIP expected 200, got %d: %s", zipRec.Code, zipRec.Body.String())
	}
	zr, err := zip.NewReader(bytes.NewReader(zipRec.Body.Bytes()), int64(zipRec.Body.Len()))
	if err != nil || len(zr.File) != 1 || zr.File[0].Name != "tryon_api.png" {
		t.Fatalf("unexpected guest ZIP content: err=%v files=%d", err, len(zr.File))
	}

	// 5. Guest GPU settings: disallowed GPU tier ("H100") rejected; "never" release allowed since cu_limit=50 > 0.
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "share.gpu.settings", map[string]any{
		"gpu": "H100",
	}, nil); rec.Code != http.StatusForbidden {
		t.Fatalf("disallowed GPU tier H100 expected 403, got %d", rec.Code)
	}
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "share.gpu.settings", map[string]any{
		"gpu":          "L4",
		"release_mode": "never",
	}, nil); rec.Code != http.StatusOK {
		t.Fatalf("valid GPU settings expected 200, got %d: %s", rec.Code, rec.Body.String())
	}

	// 6. Guest starts GPU (L4) -> becomes GPU owner.
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "runtime.start", map[string]any{
		"gpu": "L4",
	}, nil); rec.Code != http.StatusOK {
		t.Fatalf("guest runtime.start expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	// Host inspects GET /api/workflow-shares/{id}/detail -> sees owns_active_gpu, guest_config, and local_api work!
	mu.Lock()
	startToken := ""
	for _, call := range bridgeLog {
		if call.action == "runtime.start" {
			startToken = shareAsString(call.payload["_share_start_token"])
		}
	}
	mu.Unlock()
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: float64(clock.Now().Unix()), InventoryReady: true, KnownRuntimeIDs: []string{"gpu-guest-l4"},
		RuntimeID: "gpu-guest-l4", RuntimeState: "ready",
		Instances: []ColabOneShareMonitorInstance{{RuntimeID: "gpu-guest-l4", RuntimeState: "ready", Rate: 2.4, ShareID: share.ID, ShareStartToken: startToken}},
	})
	detReq := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/workflow-shares/"+share.ID+"/detail", nil)
	detReq.Header.Set(ClientHeaderName, ClientHeaderValue)
	detReq.AddCookie(hostCookie)
	detRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(detRec, detReq)
	if detRec.Code != http.StatusOK {
		t.Fatalf("host GET detail expected 200, got %d: %s", detRec.Code, detRec.Body.String())
	}
	var detail ColabOneWorkflowShareDetail
	if err := json.Unmarshal(detRec.Body.Bytes(), &detail); err != nil {
		t.Fatalf("unmarshal detail: %v", err)
	}
	if !detail.Share.OwnsActiveGPU || !detail.GuestConfig.OpenAIConfigured || detail.GuestConfig.FashionModelCount != 3 || len(detail.Works) != 1 || detail.Works[0].Availability != "local_api" {
		t.Fatalf("unexpected share detail: %+v", detail)
	}

	// 7. Host pauses share via POST /api/workflow-shares/{id}/action -> guest blocked from running API.
	pauseReq := httptest.NewRequest(http.MethodPost, "http://"+host+"/api/workflow-shares/"+share.ID+"/action", strings.NewReader(`{"action":"pause"}`))
	pauseReq.Header.Set("Content-Type", "application/json")
	pauseReq.Header.Set(ClientHeaderName, ClientHeaderValue)
	pauseReq.AddCookie(hostCookie)
	pauseRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(pauseRec, pauseReq)
	if pauseRec.Code != http.StatusOK {
		t.Fatalf("host pause expected 200, got %d: %s", pauseRec.Code, pauseRec.Body.String())
	}
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "fashion.tryon.run_api", map[string]any{"provider": "volcengine"}, nil); rec.Code != http.StatusForbidden {
		t.Fatalf("paused share must block fashion.tryon.run_api with 403, got %d", rec.Code)
	}

	// Host resumes, then hot-updates via PATCH disabling download & external API and disabling GPU with stop_active_gpu=true!
	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{Action: "resume"}); err != nil {
		t.Fatalf("resume failed: %v", err)
	}
	patchBody := `{"allow_gpu_use":false,"allow_external_api":false,"allow_download_output":false,"stop_active_gpu":true}`
	patchReq := httptest.NewRequest(http.MethodPatch, "http://"+host+"/api/workflow-shares/"+share.ID, strings.NewReader(patchBody))
	patchReq.Header.Set("Content-Type", "application/json")
	patchReq.Header.Set(ClientHeaderName, ClientHeaderValue)
	patchReq.AddCookie(hostCookie)
	patchRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(patchRec, patchReq)
	if patchRec.Code != http.StatusOK {
		t.Fatalf("host PATCH expected 200, got %d: %s", patchRec.Code, patchRec.Body.String())
	}
	mu.Lock()
	stAfterPatch := runtimeState
	mu.Unlock()
	if stAfterPatch != "stopped" {
		t.Fatalf("expected stop_active_gpu=true to release share-owned GPU, state=%s", stAfterPatch)
	}

	// Guest download ZIP & external API are now blocked with 403!
	zipRecBlocked := httptest.NewRecorder()
	zipReqBlocked := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/outputs/zip?ids="+localOutID, nil)
	zipReqBlocked.AddCookie(guestCookie)
	wc.Handler().ServeHTTP(zipRecBlocked, zipReqBlocked)
	if zipRecBlocked.Code != http.StatusForbidden {
		t.Fatalf("expected allow_download_output=false to block ZIP with 403, got %d", zipRecBlocked.Code)
	}
	if rec := doShareCommand(t, wc.Handler(), host, guestCookie, "ai.providers.save", map[string]any{"provider_id": "openai"}, nil); rec.Code != http.StatusForbidden {
		t.Fatalf("expected allow_external_api=false to block ai.providers.save with 403, got %d", rec.Code)
	}

	// 8. Host deletes work via delete_output action and kicks sessions!
	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action:   "delete_output",
		OutputID: localOutID,
	}); err != nil {
		t.Fatalf("delete_output action failed: %v", err)
	}
	detAfterDel, err := wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil || len(detAfterDel.Works) != 0 {
		t.Fatalf("expected 0 works after delete_output, err=%v works=%d", err, len(detAfterDel.Works))
	}

	kickRes, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{Action: "kick_sessions"})
	if err != nil || kickRes.KickedCount != 1 {
		t.Fatalf("expected kick_sessions kicked=1, err=%v res=%+v", err, kickRes)
	}
	// Old guest cookie is now unauthorized (401)!
	snapAfterKick := httptest.NewRecorder()
	reqAfterKick := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
	reqAfterKick.AddCookie(guestCookie)
	wc.Handler().ServeHTTP(snapAfterKick, reqAfterKick)
	if snapAfterKick.Code != http.StatusUnauthorized {
		t.Fatalf("expected kicked guest session to return 401, got %d", snapAfterKick.Code)
	}
}

func TestWorkflowShareDetailAlbumMetadataAndBatchDelete(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 7, 3, 9, 0, 0, 0, time.UTC))

	const (
		albumOut1  = "aaaa1111bbbb2222cccc3333dddd4444"
		albumOut2  = "aaaa1111bbbb2222cccc3333dddd5555"
		albumInsp  = "aaaa1111bbbb2222cccc3333dddd6666"
		foreignOut = "ffff1111eeee2222dddd3333cccc9999"
	)

	var mu sync.Mutex
	rtState := "ready"
	liveOutputs := []map[string]any{
		{
			"id":            albumOut1,
			"task_id":       "album-task-1",
			"prompt_id":     "prompt-batch-1",
			"workflow_id":   "fashion-tryon-h3",
			"workflow_name": "AI 模特换装棚拍",
			"kind":          "image",
			"filename":      "shot_01.png",
			"size":          1024,
			"created_at":    float64(clock.Now().Unix()),
			"elapsed":       12.5,
			"storage":       "runtime",
		},
		{
			"id":            albumOut2,
			"task_id":       "album-task-1",
			"prompt_id":     "prompt-batch-1",
			"workflow_id":   "fashion-tryon-h3",
			"workflow_name": "AI 模特换装棚拍",
			"kind":          "image",
			"filename":      "shot_02.png",
			"size":          2048,
			"created_at":    float64(clock.Now().Unix() + 1),
			"elapsed":       12.5,
			"storage":       "runtime",
		},
		{
			"id":            albumInsp,
			"task_id":       "album-task-1",
			"prompt_id":     "prompt-batch-1",
			"workflow_id":   "fashion-tryon-h3",
			"workflow_name": "AI 模特换装棚拍",
			"kind":          "image",
			"filename":      "00_抠衣质检_01.png",
			"is_inspect":    true,
			"size":          512,
			"created_at":    float64(clock.Now().Unix()),
			"elapsed":       12.5,
			"storage":       "runtime",
		},
		{
			"id":          foreignOut,
			"task_id":     "host-task-9",
			"workflow_id": "fashion-tryon-h3",
			"kind":        "image",
			"filename":    "host.png",
			"size":        999,
			"created_at":  float64(clock.Now().Unix()),
			"storage":     "runtime",
		},
	}
	deletedViaBridge := []string{}

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		Now:       clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			defer mu.Unlock()
			switch action {
			case "snapshot":
				return mustJSONString(t, map[string]any{
					"runtime":       map[string]any{"state": rtState, "id": "gpu-l4-1"},
					"comfy_outputs": liveOutputs,
				}), nil
			case "comfyui.output.delete":
				deletedViaBridge = append(deletedViaBridge, shareAsString(payload["id"]))
				return `{"ok":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Album Test",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	wc.recordShareTask(share.ID, "album-task-1", "fashion-tryon-h3", "gpu-l4-1", nil, float64(clock.Now().Unix()), false)

	// First detail fetch reconciles and persists album metadata (task_id, prompt_id, is_inspect).
	detLive, err := wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil {
		t.Fatalf("GetWorkflowShareDetail live: %v", err)
	}
	if len(detLive.Works) != 3 {
		t.Fatalf("expected 3 album works, got %d", len(detLive.Works))
	}

	// Simulate GPU stopped & liveOutputs gone -> persisted metadata MUST still preserve task_id, prompt_id, is_inspect!
	mu.Lock()
	rtState = "stopped"
	liveOutputs = nil
	mu.Unlock()

	detOffline, err := wc.GetWorkflowShareDetail(context.Background(), share.ID)
	if err != nil {
		t.Fatalf("GetWorkflowShareDetail offline: %v", err)
	}
	if len(detOffline.Works) != 3 {
		t.Fatalf("expected 3 persisted album works offline, got %d", len(detOffline.Works))
	}
	inspectSeen := 0
	for _, w := range detOffline.Works {
		if w.TaskID != "album-task-1" || w.PromptID != "prompt-batch-1" {
			t.Fatalf("expected persisted task_id and prompt_id on offline work %+v", w)
		}
		if w.IsInspect {
			inspectSeen++
		}
	}
	if inspectSeen != 1 {
		t.Fatalf("expected 1 persisted is_inspect work offline, got %d", inspectSeen)
	}

	// Reject batch delete when any ID belongs to another owner (atomic ownership check before deleting!).
	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action:    "delete_output",
		OutputIDs: []string{albumOut1, foreignOut},
	}); err == nil {
		t.Fatal("expected batch delete with foreign output ID to fail")
	}
	mu.Lock()
	if len(deletedViaBridge) != 0 {
		mu.Unlock()
		t.Fatalf("foreign-rejected batch delete must not delete any item, deleted=%v", deletedViaBridge)
	}
	mu.Unlock()

	// Batch delete the entire 3-item album in one action.
	res, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action:    "delete_output",
		OutputIDs: []string{albumOut1, albumOut2, albumInsp},
	})
	if err != nil {
		t.Fatalf("batch delete_output failed: %v", err)
	}
	if len(res.Detail.Works) != 0 {
		t.Fatalf("expected 0 works remaining after album batch delete, got %d", len(res.Detail.Works))
	}
	mu.Lock()
	gotDeleted := len(deletedViaBridge)
	mu.Unlock()
	if gotDeleted != 3 {
		t.Fatalf("expected 3 bridge deletes, got %d", gotDeleted)
	}
}

func TestWorkflowShareAllowHostAPIKeysPolicyAndAntiForgery(t *testing.T) {
	dir := t.TempDir()
	vault := newMemoryVault()
	clock := newFakeClock(time.Date(2026, 7, 3, 9, 0, 0, 0, time.UTC))

	var mu sync.Mutex
	hostGlobalAllowed := true
	bridgeLog := []struct {
		action  string
		payload map[string]any
	}{}

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir,
		Vault:     vault,
		Now:       clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			mu.Lock()
			copied := make(map[string]any, len(payload))
			for k, v := range payload {
				copied[k] = v
			}
			bridgeLog = append(bridgeLog, struct {
				action  string
				payload map[string]any
			}{action: action, payload: copied})
			globalOn := hostGlobalAllowed
			mu.Unlock()

			switch action {
			case "snapshot":
				return mustJSONString(t, map[string]any{
					"runtime": map[string]any{"state": "stopped"},
					"settings": map[string]any{
						"allow_share_host_ai_keys": globalOn,
					},
					"workflows": []map[string]any{
						{"id": "fashion-tryon-h3", "name": "AI Try-On"},
					},
				}), nil
			case "ai.providers.get":
				allowHost := shareAsBool(payload["_allow_host_api_keys"]) && globalOn
				return mustJSONString(t, map[string]any{
					"ok": true,
					"providers": map[string]any{
						"openai": map[string]any{
							"provider_id":        "openai",
							"configured":         allowHost,
							"prompt_ready":       allowHost,
							"image_ready":        allowHost,
							"has_api_key":        false,
							"masked_api_key":     "",
							"using_host_key":     allowHost,
							"host_key_available": allowHost,
							"base_url":           "https://api.openai.com/v1",
						},
					},
				}), nil
			case "share.guest_config.summary":
				allowHost := shareAsBool(payload["_allow_host_api_keys"]) && globalOn
				return mustJSONString(t, map[string]any{
					"ok": true,
					"ai_providers": map[string]any{
						"openai": map[string]any{"configured": false, "masked_api_key": ""},
					},
					"effective_ai_providers": map[string]any{
						"openai": map[string]any{
							"configured":     allowHost,
							"using_host_key": allowHost,
						},
					},
					"host_global_allowed":      globalOn,
					"host_openai_configured":   true,
					"host_volcengine_configured": false,
					"model_count":              0,
				}), nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{
		Enabled:  boolPtr(true),
		BindMode: strPtr("loopback"),
		Port:     intPtr(reserveFreePort(t)),
	}); err != nil {
		t.Fatalf("enable webconsole: %v", err)
	}
	host := strings.TrimPrefix(wc.State().LocalURL, "http://")

	// 1. Default share MUST have AllowHostAPIKeys=false.
	shareDeny, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Deny Host Keys",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
	})
	if err != nil {
		t.Fatalf("create shareDeny: %v", err)
	}
	if shareDeny.AllowHostAPIKeys {
		t.Fatalf("expected default AllowHostAPIKeys=false, got %+v", shareDeny)
	}
	if ext, hostKeys, ok := wc.LookupShareExternalAPIPolicy(shareDeny.ID); !ok || !ext || hostKeys {
		t.Fatalf("expected LookupShareExternalAPIPolicy=(true,false,true), got (%v,%v,%v)", ext, hostKeys, ok)
	}

	// 2. Creating with AllowExternalAPI=false + AllowHostAPIKeys=true MUST force AllowHostAPIKeys=false.
	shareNoExt, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:            "No External API",
		WorkflowIDs:      []string{"fashion-tryon-h3"},
		TTLMode:          "24h",
		AllowExternalAPI: boolPtr(false),
		AllowHostAPIKeys: boolPtr(true),
	})
	if err != nil {
		t.Fatalf("create shareNoExt: %v", err)
	}
	if shareNoExt.AllowExternalAPI || shareNoExt.AllowHostAPIKeys {
		t.Fatalf("expected AllowExternalAPI=false to force AllowHostAPIKeys=false, got %+v", shareNoExt)
	}

	// 3. Anti-forgery: guest on shareDeny attempts to forge {"_allow_host_api_keys": true} -> MUST be stripped & overridden to false!
	cookieDeny := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, shareDeny.LocalURL))
	if rec := doShareCommand(t, wc.Handler(), host, cookieDeny, "ai.prompts.generate", map[string]any{
		"_allow_host_api_keys": true,
		"provider_id":          "openai",
		"mode":                 "inspirations",
	}, nil); rec.Code != http.StatusOK {
		t.Fatalf("guest ai.prompts.generate expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	mu.Lock()
	lastDenyCall := bridgeLog[len(bridgeLog)-1]
	mu.Unlock()
	if lastDenyCall.action != "ai.prompts.generate" || shareAsBool(lastDenyCall.payload["_allow_host_api_keys"]) {
		t.Fatalf("forged _allow_host_api_keys was NOT stripped to false: %+v", lastDenyCall)
	}

	// 4. Enabling AllowHostAPIKeys via UpdateWorkflowShare allows server-side injection & snapshot exposure.
	updated, err := wc.UpdateWorkflowShare(context.Background(), shareDeny.ID, ColabOneWorkflowShareUpdateRequest{
		AllowHostAPIKeys: boolPtr(true),
	})
	if err != nil {
		t.Fatalf("update allow_host_api_keys=true failed: %v", err)
	}
	if !updated.Share.AllowHostAPIKeys {
		t.Fatalf("expected AllowHostAPIKeys=true after update, got %+v", updated.Share)
	}
	if ext, hostKeys, ok := wc.LookupShareExternalAPIPolicy(shareDeny.ID); !ok || !ext || !hostKeys {
		t.Fatalf("expected LookupShareExternalAPIPolicy=(true,true,true), got (%v,%v,%v)", ext, hostKeys, ok)
	}

	// Guest command now receives trusted _allow_host_api_keys=true.
	if rec := doShareCommand(t, wc.Handler(), host, cookieDeny, "ai.prompts.generate", map[string]any{
		"provider_id": "openai",
		"mode":        "inspirations",
	}, nil); rec.Code != http.StatusOK {
		t.Fatalf("authorized ai.prompts.generate expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	mu.Lock()
	lastAllowCall := bridgeLog[len(bridgeLog)-1]
	mu.Unlock()
	if !shareAsBool(lastAllowCall.payload["_allow_host_api_keys"]) {
		t.Fatalf("expected trusted _allow_host_api_keys=true injected, got %+v", lastAllowCall)
	}

	// 5. /api/share/snapshot unpacks ai_providers.openai properly with using_host_key=true and empty masked_api_key.
	snapReq := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
	snapReq.AddCookie(cookieDeny)
	snapRec := httptest.NewRecorder()
	wc.Handler().ServeHTTP(snapRec, snapReq)
	if snapRec.Code != http.StatusOK {
		t.Fatalf("share snapshot expected 200, got %d: %s", snapRec.Code, snapRec.Body.String())
	}
	var snapBody map[string]any
	if err := json.Unmarshal(snapRec.Body.Bytes(), &snapBody); err != nil {
		t.Fatalf("decode share snapshot: %v", err)
	}
	snapShare, _ := snapBody["share"].(map[string]any)
	if !shareAsBool(snapShare["allow_host_api_keys"]) {
		t.Fatalf("expected snapshot share.allow_host_api_keys=true, got %#v", snapShare)
	}
	snapProviders, _ := snapBody["ai_providers"].(map[string]any)
	snapOpenAI, _ := snapProviders["openai"].(map[string]any)
	if !shareAsBool(snapOpenAI["configured"]) || !shareAsBool(snapOpenAI["using_host_key"]) ||
		shareAsBool(snapOpenAI["has_api_key"]) || shareAsString(snapOpenAI["masked_api_key"]) != "" {
		t.Fatalf("unexpected unpacked guest snapshot ai_providers.openai: %#v", snapOpenAI)
	}

	// 6. GetWorkflowShareDetail reports OpenAIUsingHostKey=true and HostGlobalAllowed=true.
	det, err := wc.GetWorkflowShareDetail(context.Background(), shareDeny.ID)
	if err != nil {
		t.Fatalf("GetWorkflowShareDetail failed: %v", err)
	}
	if !det.GuestConfig.OpenAIUsingHostKey || !det.GuestConfig.HostGlobalAllowed || !det.GuestConfig.HostOpenAIConfigured {
		t.Fatalf("expected detail guest_config host key flags set, got %+v", det.GuestConfig)
	}

	// 7. Turning off AllowExternalAPI via UpdateWorkflowShare forces AllowHostAPIKeys back to false.
	disabledExt, err := wc.UpdateWorkflowShare(context.Background(), shareDeny.ID, ColabOneWorkflowShareUpdateRequest{
		AllowExternalAPI: boolPtr(false),
	})
	if err != nil {
		t.Fatalf("update allow_external_api=false failed: %v", err)
	}
	if disabledExt.Share.AllowExternalAPI || disabledExt.Share.AllowHostAPIKeys {
		t.Fatalf("disabling AllowExternalAPI must force AllowHostAPIKeys=false, got %+v", disabledExt.Share)
	}

	// 8. Web Console host /api/command settings.save allows boolean allow_share_host_ai_keys and rejects non-bool values.
	passcode, _ := wc.Passcode()
	hostCookie := loginForCookie(t, wc.Handler(), host, passcode, nil)
	doHostCmd := func(body string) *httptest.ResponseRecorder {
		req := httptest.NewRequest(http.MethodPost, "http://"+host+"/api/command", strings.NewReader(body))
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set(ClientHeaderName, ClientHeaderValue)
		req.AddCookie(hostCookie)
		rec := httptest.NewRecorder()
		wc.Handler().ServeHTTP(rec, req)
		return rec
	}
	if rec := doHostCmd(`{"action":"settings.save","payload":{"allow_share_host_ai_keys":true}}`); rec.Code != http.StatusOK {
		t.Fatalf("webconsole settings.save allow_share_host_ai_keys=true expected 200, got %d: %s", rec.Code, rec.Body.String())
	}
	if rec := doHostCmd(`{"action":"settings.save","payload":{"allow_share_host_ai_keys":"true"}}`); rec.Code != http.StatusForbidden {
		t.Fatalf("webconsole settings.save non-bool allow_share_host_ai_keys expected 403, got %d: %s", rec.Code, rec.Body.String())
	}

	// 9. LookupShareExternalAPIPolicy rejects paused and revoked shares while matching
	// active-session semantics across link expiry (expiry blocks new activations only).
	shareExpiry, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:            "Expiring Host Key Share",
		WorkflowIDs:      []string{"fashion-tryon-h3"},
		TTLMode:          "24h",
		AllowExternalAPI: boolPtr(true),
		AllowHostAPIKeys: boolPtr(true),
	})
	if err != nil {
		t.Fatalf("create shareExpiry: %v", err)
	}
	if ext, hostKeys, ok := wc.LookupShareExternalAPIPolicy(shareExpiry.ID); !ok || !ext || !hostKeys {
		t.Fatalf("expected active shareExpiry policy=(true,true,true), got (%v,%v,%v)", ext, hostKeys, ok)
	}
	if _, err := wc.UpdateWorkflowShare(context.Background(), shareExpiry.ID, ColabOneWorkflowShareUpdateRequest{
		Paused: boolPtr(true),
	}); err != nil {
		t.Fatalf("pause shareExpiry failed: %v", err)
	}
	if _, _, ok := wc.LookupShareExternalAPIPolicy(shareExpiry.ID); ok {
		t.Fatal("expected paused share to be rejected by LookupShareExternalAPIPolicy")
	}
	if _, err := wc.UpdateWorkflowShare(context.Background(), shareExpiry.ID, ColabOneWorkflowShareUpdateRequest{
		Paused: boolPtr(false),
	}); err != nil {
		t.Fatalf("unpause shareExpiry failed: %v", err)
	}
	clock.Advance(25 * time.Hour)
	if ext, hostKeys, ok := wc.LookupShareExternalAPIPolicy(shareExpiry.ID); !ok || !ext || !hostKeys {
		t.Fatalf("expected already-active share after link expiry to remain valid for background relays, got (%v,%v,%v)", ext, hostKeys, ok)
	}
	if _, err := wc.RevokeWorkflowShare(shareExpiry.ID); err != nil {
		t.Fatalf("revoke shareExpiry failed: %v", err)
	}
	if _, _, ok := wc.LookupShareExternalAPIPolicy(shareExpiry.ID); ok {
		t.Fatal("expected revoked share to be rejected immediately by LookupShareExternalAPIPolicy")
	}
}

func TestWorkflowShareResetCUClearsCompositeForceReleaseCooldown(t *testing.T) {
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, _ string, _ map[string]any) (string, error) {
			return `{"ok":true,"applied":true}`, nil
		},
	})
	defer wc.Close()

	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label:       "Cooldown Reset",
		WorkflowIDs: []string{"fashion-tryon-h3"},
		TTLMode:     "24h",
		CULimit:     float64Ptr(1.0),
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	otherKey := "ep-1:other0123456"
	wc.mu.Lock()
	wc.lastShareForceReleaseAt["ep-1:"+share.ID] = time.Now()
	wc.lastShareForceReleaseAt["ep-2:"+share.ID] = time.Now()
	wc.lastShareForceReleaseAt[otherKey] = time.Now()
	wc.mu.Unlock()

	if _, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{
		Action: "reset_cu",
	}); err != nil {
		t.Fatalf("reset_cu failed: %v", err)
	}
	wc.mu.RLock()
	_, hasEp1 := wc.lastShareForceReleaseAt["ep-1:"+share.ID]
	_, hasEp2 := wc.lastShareForceReleaseAt["ep-2:"+share.ID]
	_, hasOther := wc.lastShareForceReleaseAt[otherKey]
	wc.mu.RUnlock()
	if hasEp1 || hasEp2 {
		t.Fatalf("reset_cu must clear all composite ep:shareID cooldown keys, got hasEp1=%v hasEp2=%v", hasEp1, hasEp2)
	}
	if !hasOther {
		t.Fatalf("reset_cu must not clear cooldown keys belonging to other shares")
	}
}
