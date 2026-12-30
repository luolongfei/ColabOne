package webconsole

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"math"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func colabOneLifecycleShare(t *testing.T, wc *ColabOneWebConsole, ttl string) ColabOneWorkflowShareSummary {
	t.Helper()
	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		Label: "Lifecycle", WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: ttl,
		GPUMode: WorkflowShareGPUModeDedicated,
		CULimit: float64Ptr(100),
	})
	if err != nil {
		t.Fatalf("create share: %v", err)
	}
	return share
}

func colabOneLifecycleCommand(wc *ColabOneWebConsole, shareID, action string, payload map[string]any) *httptest.ResponseRecorder {
	body, _ := json.Marshal(map[string]any{"action": action, "payload": payload})
	req := httptest.NewRequest(http.MethodPost, "http://localhost/api/share/command", bytes.NewReader(body))
	rec := httptest.NewRecorder()
	wc.handleShareCommand(rec, req, shareID)
	return rec
}

func TestWorkflowShareLifecycleMeterIgnoresOlderSamples(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	wc.gpuOwnerShareID, wc.gpuOwnerRuntimeID = share.ID, "gpu-meter"
	t0 := float64(clock.Now().Unix())
	for _, seconds := range []float64{0, 100, 50, 150} {
		wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
			Now: t0 + seconds, LoggedIn: true, Balance: 100, HasBalance: true, Rate: 3.6,
			RuntimeState: "ready", RuntimeID: "gpu-meter",
		})
	}
	wc.mu.RLock()
	used := wc.workflowShares[share.ID].CUUsed
	wc.mu.RUnlock()
	if math.Abs(used-0.15) > 1e-8 {
		t.Fatalf("150 seconds at 3.6 CU/hour must cost 0.15 CU despite an older sample, got %.8f", used)
	}
}

func TestWorkflowShareLifecycleIdleRangeMatchesRemote(t *testing.T) {
	var mu sync.Mutex
	var started []map[string]any
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			if action == "snapshot" {
				return `{"account":{"logged_in":true},"runtime":{"state":"stopped"}}`, nil
			}
			if action == "runtime.start" {
				mu.Lock()
				started = append(started, payload)
				mu.Unlock()
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	for _, action := range []string{"share.gpu.settings", "runtime.start"} {
		for _, minutes := range []int{241, 1440} {
			response := colabOneLifecycleCommand(wc, share.ID, action, map[string]any{"idle_minutes": minutes})
			if response.Code != http.StatusBadRequest {
				t.Errorf("%s must reject unsupported idle_minutes=%d, got %d: %s", action, minutes, response.Code, response.Body.String())
			}
		}
	}
	mu.Lock()
	defer mu.Unlock()
	if len(started) != 0 {
		t.Fatalf("invalid idle settings must not allocate a runtime, got %d starts", len(started))
	}
}

func TestWorkflowShareLifecycleReleaseCancelsTopLevelStartOperation(t *testing.T) {
	var calls []string
	snapshot := `{"runtime":{"state":"stopped"},"operation":{"running":true,"kind":"runtime_start","cancellable":true}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			calls = append(calls, action)
			switch action {
			case "snapshot":
				return snapshot, nil
			case "runtime.start.cancel":
				return `{"ok":true,"cancelled":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	wc.gpuStartShareID = share.ID
	result, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{Action: "release_gpu"})
	if err != nil {
		t.Fatalf("cancel share start: %v", err)
	}
	for _, action := range calls {
		if action == "runtime.start.cancel" {
			return
		}
	}
	t.Fatalf("release must cancel the top-level runtime_start operation; result=%+v calls=%v", result, calls)
}

func TestWorkflowShareLifecycleRejectedReleaseIsNotSuccess(t *testing.T) {
	snapshot := `{"runtime":{"state":"ready","id":"gpu-busy"}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			switch action {
			case "snapshot":
				return snapshot, nil
			case "runtime.share_force_release":
				return `{"ok":true,"started":false}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	wc.gpuOwnerShareID, wc.gpuOwnerRuntimeID = share.ID, "gpu-busy"
	result, err := wc.RunWorkflowShareAction(context.Background(), share.ID, ColabOneWorkflowShareActionRequest{Action: "release_gpu"})
	if err == nil && result.GPUReleased {
		t.Fatalf("started:false must not be presented as a successful GPU release: %+v", result)
	}
}

func TestWorkflowShareLifecyclePausePreservesSingleUseSession(t *testing.T) {
	snapshot := `{"runtime":{"state":"stopped"},"workflows":[],"comfy_outputs":[]}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			if action == "snapshot" {
				return snapshot, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	if _, err := wc.Update(ColabOneWebConsoleUpdateRequest{Enabled: boolPtr(true), BindMode: strPtr("loopback"), Port: intPtr(reserveFreePort(t))}); err != nil {
		t.Fatalf("enable console: %v", err)
	}
	host := strings.TrimPrefix(wc.State().LocalURL, "http://")
	share := colabOneLifecycleShare(t, wc, "once")
	cookie := activateShareCookie(t, wc.Handler(), host, extractShareKeyFromURL(t, share.URL))
	for _, paused := range []bool{true, false} {
		if _, err := wc.UpdateWorkflowShare(context.Background(), share.ID, ColabOneWorkflowShareUpdateRequest{Paused: &paused}); err != nil {
			t.Fatalf("set paused=%t: %v", paused, err)
		}
		req := httptest.NewRequest(http.MethodGet, "http://"+host+"/api/share/snapshot", nil)
		req.AddCookie(cookie)
		recorder := httptest.NewRecorder()
		wc.Handler().ServeHTTP(recorder, req)
		if recorder.Code != http.StatusOK {
			t.Fatalf("the existing single-use session must survive paused=%t, got %d: %s", paused, recorder.Code, recorder.Body.String())
		}
		for _, nextCookie := range recorder.Result().Cookies() {
			if nextCookie.Name == WorkflowShareCookieName && nextCookie.MaxAge < 0 {
				t.Fatalf("pause must not delete the consumed single-use session cookie")
			}
		}
	}
}

func TestWorkflowShareLifecycleMetersInactiveOwnedInstancesSeparately(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var released []string
	snapshot := `{"runtime":{"state":"ready","id":"gpu-host"},"account":{"logged_in":true}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			if action == "snapshot" {
				return snapshot, nil
			}
			if action == "runtime.share_force_release" {
				released = append(released, shareAsString(payload["endpoint"]))
				return `{"ok":true,"started":true}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	a, b := colabOneLifecycleShare(t, wc, "24h"), colabOneLifecycleShare(t, wc, "24h")
	t0 := float64(clock.Now().Unix())
	for _, seconds := range []float64{0, 100} {
		wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
			Now: t0 + seconds, LoggedIn: true, Balance: 100, HasBalance: true, Rate: 110.8,
			RuntimeState: "ready", RuntimeID: "gpu-host", InventoryReady: true,
			KnownRuntimeIDs: []string{"gpu-host", "gpu-a", "gpu-b"},
			Instances: []ColabOneShareMonitorInstance{
				{RuntimeID: "gpu-host", RuntimeState: "ready", Rate: 100},
				{RuntimeID: "gpu-a", RuntimeState: "ready", Rate: 3.6, ShareID: a.ID, ShareStartToken: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
				{RuntimeID: "gpu-b", RuntimeState: "ready", Rate: 7.2, ShareID: b.ID, ShareStartToken: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"},
			},
		})
	}
	wc.mu.RLock()
	aUsed, bUsed := wc.workflowShares[a.ID].CUUsed, wc.workflowShares[b.ID].CUUsed
	wc.mu.RUnlock()
	if math.Abs(aUsed-0.1) > 1e-8 || math.Abs(bUsed-0.2) > 1e-8 {
		t.Fatalf("inactive share instances must use their own rates, not the host/account rate: a=%.8f b=%.8f", aUsed, bUsed)
	}
	if _, err := wc.RunWorkflowShareAction(context.Background(), a.ID, ColabOneWorkflowShareActionRequest{Action: "release_gpu"}); err != nil {
		t.Fatalf("release inactive share instance: %v", err)
	}
	if len(released) != 1 || released[0] != "gpu-a" {
		t.Fatalf("releasing share A must target only its inactive instance, got %v", released)
	}
}

func TestWorkflowShareLifecycleDeleteRetainsGovernanceUntilRuntimeDisappears(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var releaseAttempts int
	snapshot := `{"runtime":{"state":"ready","id":"gpu-deleting"}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			if action == "snapshot" {
				return snapshot, nil
			}
			if action == "runtime.share_force_release" {
				releaseAttempts++
				return `{"ok":true,"started":false}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	t0 := float64(clock.Now().Unix())
	tick := ColabOneShareMonitorTick{
		Now: t0, LoggedIn: true, RuntimeState: "ready", RuntimeID: "gpu-deleting", InventoryReady: true,
		KnownRuntimeIDs: []string{"gpu-deleting"},
		Instances:       []ColabOneShareMonitorInstance{{RuntimeID: "gpu-deleting", RuntimeState: "ready", Rate: 3.6, ShareID: share.ID, ShareStartToken: "dddddddddddddddddddddddddddddddd"}},
	}
	wc.OnShareMonitorTick(context.Background(), tick)
	_, _ = wc.DeleteWorkflowShare(share.ID)
	wc.mu.RLock()
	retained, exists := wc.workflowShares[share.ID]
	wc.mu.RUnlock()
	if !exists || !retained.DeleteRequested {
		t.Fatalf("delete must preserve a tombstone while its billed runtime exists: exists=%t record=%+v", exists, retained)
	}
	if retained.RevokedAt <= 0 {
		t.Fatal("pending deletion must revoke new guest access immediately")
	}
	if response := colabOneLifecycleCommand(wc, share.ID, "ai.providers.get", nil); response.Code == http.StatusOK {
		t.Fatal("a deleted share must not accept guest commands while cleanup is pending")
	}
	beforeRetry := releaseAttempts
	clock.Advance(time.Minute)
	tick.Now += 60
	wc.OnShareMonitorTick(context.Background(), tick)
	if releaseAttempts <= beforeRetry {
		t.Fatalf("failed release must be retried after deletion, attempts before=%d after=%d", beforeRetry, releaseAttempts)
	}
	clock.Advance(time.Minute)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 120, LoggedIn: true, RuntimeState: "stopped", InventoryReady: true, KnownRuntimeIDs: []string{},
	})
	wc.mu.RLock()
	_, exists = wc.workflowShares[share.ID]
	wc.mu.RUnlock()
	if exists {
		t.Fatal("confirmed runtime removal must allow final tombstone cleanup")
	}
}

func TestWorkflowShareLifecycleConcurrentStartPreservesAcceptedToken(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	entered := make(chan struct{}, 1)
	proceed := make(chan struct{})
	var releaseOnce sync.Once
	unblock := func() { releaseOnce.Do(func() { close(proceed) }) }
	defer unblock()
	var mu sync.Mutex
	var startCount int
	var acceptedToken string
	var released []string
	snapshot := `{"account":{"logged_in":true},"runtime":{"state":"stopped"}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		FetchSnapshot: func(context.Context) (string, error) {
			mu.Lock()
			defer mu.Unlock()
			return snapshot, nil
		},
		CallBridge: func(ctx context.Context, action string, payload map[string]any) (string, error) {
			switch action {
			case "snapshot":
				mu.Lock()
				defer mu.Unlock()
				return snapshot, nil
			case "runtime.start":
				mu.Lock()
				startCount++
				acceptedToken = shareAsString(payload["_share_start_token"])
				mu.Unlock()
				select {
				case entered <- struct{}{}:
				default:
				}
				select {
				case <-proceed:
					return `{"ok":true,"started":true}`, nil
				case <-ctx.Done():
					return "", ctx.Err()
				}
			case "runtime.share_force_release":
				mu.Lock()
				released = append(released, shareAsString(payload["endpoint"]))
				mu.Unlock()
				return `{"ok":true,"started":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()
	a, b := colabOneLifecycleShare(t, wc, "24h"), colabOneLifecycleShare(t, wc, "24h")
	first := make(chan *httptest.ResponseRecorder, 1)
	go func() { first <- colabOneLifecycleCommand(wc, a.ID, "runtime.start", nil) }()
	select {
	case <-entered:
	case <-time.After(5 * time.Second):
		t.Fatal("first start never reached the bridge")
	}
	// A monitor sample taken before the controller accepts the command must not
	// discard the reservation for the in-flight request.
	t0 := float64(clock.Now().Unix())
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{Now: t0, RuntimeState: "stopped", InventoryReady: true})
	second := make(chan *httptest.ResponseRecorder, 1)
	go func() { second <- colabOneLifecycleCommand(wc, b.ID, "runtime.start", nil) }()
	select {
	case response := <-second:
		if response.Code != http.StatusConflict {
			t.Fatalf("second start must be rejected while the first reservation is pending, got %d: %s", response.Code, response.Body.String())
		}
	case <-time.After(5 * time.Second):
		t.Fatal("second start blocked instead of observing the pending reservation")
	}
	unblock()
	select {
	case response := <-first:
		if response.Code != http.StatusOK {
			t.Fatalf("accepted first start failed: %d: %s", response.Code, response.Body.String())
		}
	case <-time.After(5 * time.Second):
		t.Fatal("first start did not complete after bridge acceptance")
	}
	mu.Lock()
	count, token := startCount, acceptedToken
	snapshot = `{"runtime":{"state":"ready","id":"gpu-first"}}`
	mu.Unlock()
	if count != 1 || token == "" {
		t.Fatalf("exactly one scoped start token must reach the controller, calls=%d token=%q", count, token)
	}
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 1, RuntimeState: "ready", RuntimeID: "gpu-first", InventoryReady: true,
		KnownRuntimeIDs: []string{"gpu-first"},
		Instances:       []ColabOneShareMonitorInstance{{RuntimeID: "gpu-first", RuntimeState: "ready", ShareID: a.ID, ShareStartToken: token}},
	})
	if _, err := wc.RunWorkflowShareAction(context.Background(), a.ID, ColabOneWorkflowShareActionRequest{Action: "release_gpu"}); err != nil {
		t.Fatalf("release accepted share's runtime: %v", err)
	}
	mu.Lock()
	defer mu.Unlock()
	if len(released) != 1 || released[0] != "gpu-first" {
		t.Fatalf("the accepted start must remain governed by the original share, releases=%v", released)
	}
}

func TestWorkflowShareLifecycleRestartReconcilesUnacknowledgedReservation(t *testing.T) {
	dir, vault := t.TempDir(), newMemoryVault()
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{ConfigDir: dir, Vault: vault})
	share := colabOneLifecycleShare(t, wc, "24h")
	// A crash may happen after the reservation reaches disk but before the
	// controller response can acknowledge whether the launch was accepted.
	token := "cccccccccccccccccccccccccccccccc"
	wc.mu.Lock()
	wc.shareGPUStarts[token] = colabOneShareGPUStart{ShareID: share.ID, Accepted: false}
	wc.mu.Unlock()
	if err := wc.persistWorkflowShares(); err != nil {
		t.Fatalf("persist interrupted reservation: %v", err)
	}
	wc.Close()
	var starts int
	restarted := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir, Vault: vault,
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			if action == "snapshot" {
				return `{"account":{"logged_in":true},"runtime":{"state":"stopped"}}`, nil
			}
			if action == "runtime.start" {
				starts++
				return `{"ok":true,"started":true}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer restarted.Close()
	restarted.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: float64(time.Now().Unix()), RuntimeState: "stopped", InventoryReady: true, KnownRuntimeIDs: []string{},
	})
	response := colabOneLifecycleCommand(restarted, share.ID, "runtime.start", nil)
	if response.Code != http.StatusOK || starts != 1 {
		t.Fatalf("an empty authoritative inventory after restart must clear orphaned reservations, got %d starts=%d: %s", response.Code, starts, response.Body.String())
	}
}

func TestWorkflowShareLifecycleDeleteWaitsForInFlightTaskRegistration(t *testing.T) {
	for _, action := range []string{"fashion.model.generate_hero", "comfyui.run"} {
		t.Run(action, func(t *testing.T) {
			clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
			entered, proceed := make(chan struct{}), make(chan struct{})
			var once sync.Once
			unblock := func() { once.Do(func() { close(proceed) }) }
			defer unblock()
			var mu sync.Mutex
			published := false
			taskID := "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
			var cancelled []string
			buildSnapshot := func() string {
				mu.Lock()
				defer mu.Unlock()
				tasks := []map[string]any{}
				if published {
					tasks = append(tasks, map[string]any{"id": taskID, "state": "running", "kind": "comfyui_run"})
				}
				raw, _ := json.Marshal(map[string]any{
					"runtime": map[string]any{"state": "ready", "id": "gpu-host", "tasks": tasks,
						"capabilities": []string{"comfyui_fashion_model_gen_task_id"}},
					"workflows": []map[string]any{{"id": "fashion-tryon-h3", "inputs": []any{}}},
				})
				return string(raw)
			}
			wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
				ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
				FetchSnapshot: func(context.Context) (string, error) { return buildSnapshot(), nil },
				CallBridge: func(_ context.Context, method string, payload map[string]any) (string, error) {
					if method == "snapshot" {
						return buildSnapshot(), nil
					}
					if method == action {
						mu.Lock()
						if assigned := shareAsString(payload["_share_task_id"]); assigned != "" {
							taskID = assigned
						}
						mu.Unlock()
						close(entered)
						// The remote accepted the request already. Cancelling the local
						// HTTP context cannot undo that acceptance or its eventual task.
						<-proceed
						mu.Lock()
						published = true
						raw, _ := json.Marshal(map[string]any{"id": taskID, "state": "running", "ok": true})
						mu.Unlock()
						return string(raw), nil
					}
					if method == "task.cancel" {
						mu.Lock()
						cancelled = append(cancelled, shareAsString(payload["id"]))
						mu.Unlock()
					}
					return `{"ok":true}`, nil
				},
			})
			defer wc.Close()
			share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
				Label: "Lifecycle Shared", WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: "24h",
				GPUMode: WorkflowShareGPUModeShared,
				CULimit: float64Ptr(100),
			})
			if err != nil {
				t.Fatalf("create share: %v", err)
			}
			response := make(chan *httptest.ResponseRecorder, 1)
			go func() {
				response <- colabOneLifecycleCommand(wc, share.ID, action, map[string]any{"workflow_id": "fashion-tryon-h3"})
			}()
			select {
			case <-entered:
			case result := <-response:
				t.Fatalf("task command returned before reaching bridge: %d: %s", result.Code, result.Body.String())
			case <-time.After(5 * time.Second):
				t.Fatal("task command never reached bridge")
			}
			_, _ = wc.DeleteWorkflowShare(share.ID)
			t0 := float64(clock.Now().Unix())
			wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
				Now: t0, RuntimeState: "ready", RuntimeID: "gpu-host", InventoryReady: true,
				KnownRuntimeIDs: []string{"gpu-host"},
				Instances:       []ColabOneShareMonitorInstance{{RuntimeID: "gpu-host", RuntimeState: "ready"}},
			})
			wc.mu.RLock()
			_, retained := wc.workflowShares[share.ID]
			wc.mu.RUnlock()
			if !retained {
				t.Fatal("deletion must retain governance until the in-flight task response is registered")
			}
			unblock()
			select {
			case <-response:
			case <-time.After(5 * time.Second):
				t.Fatal("task response did not finish")
			}
			mu.Lock()
			id := taskID
			mu.Unlock()
			clock.Advance(time.Minute)
			wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
				Now: t0 + 60, RuntimeState: "ready", RuntimeID: "gpu-host", InventoryReady: true,
				KnownRuntimeIDs: []string{"gpu-host"},
				Instances: []ColabOneShareMonitorInstance{{RuntimeID: "gpu-host", RuntimeState: "ready",
					RunningTasks: []ColabOneShareMonitorTask{{ID: id, Kind: "comfyui_run", State: "running"}}}},
			})
			mu.Lock()
			defer mu.Unlock()
			for _, cancelledID := range cancelled {
				if cancelledID == id {
					return
				}
			}
			t.Fatalf("a task published after deletion must retain ownership and be cancelled, calls=%v", cancelled)
		})
	}
}

func TestWorkflowShareLifecycleRestartWaitsForUnattributedRemoteTask(t *testing.T) {
	dir, vault := t.TempDir(), newMemoryVault()
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir, Vault: vault,
		CallBridge: func(context.Context, string, map[string]any) (string, error) { return `{"ok":true}`, nil },
	})
	share := colabOneLifecycleShare(t, wc, "24h")
	if err := wc.beginShareCommand(share.ID); err != nil {
		t.Fatalf("reserve interrupted command: %v", err)
	}
	_, _ = wc.DeleteWorkflowShare(share.ID)
	wc.Close()

	const unknownTaskID = "ffffffffffffffffffffffffffffffff"
	finished := false
	buildSnapshot := func() string {
		tasks := []map[string]any{}
		if !finished {
			tasks = append(tasks, map[string]any{"id": unknownTaskID, "state": "running", "kind": "comfyui_run"})
		}
		raw, _ := json.Marshal(map[string]any{"runtime": map[string]any{"id": "gpu-host", "state": "ready", "tasks": tasks}})
		return string(raw)
	}
	var incorrectlyCancelled bool
	restarted := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir, Vault: vault,
		FetchSnapshot: func(context.Context) (string, error) { return buildSnapshot(), nil },
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return buildSnapshot(), nil
			}
			if method == "task.cancel" {
				incorrectlyCancelled = true
			}
			return `{"ok":true}`, nil
		},
	})
	defer restarted.Close()
	t0 := float64(time.Now().Unix())
	tick := ColabOneShareMonitorTick{
		Now: t0, RuntimeID: "gpu-host", RuntimeState: "ready", InventoryReady: true, KnownRuntimeIDs: []string{"gpu-host"},
		Instances: []ColabOneShareMonitorInstance{{RuntimeID: "gpu-host", RuntimeState: "ready",
			RunningTasks: []ColabOneShareMonitorTask{{ID: unknownTaskID, State: "running", Kind: "comfyui_run"}}}},
	}
	restarted.OnShareMonitorTick(context.Background(), tick)
	restarted.mu.RLock()
	_, retained := restarted.workflowShares[share.ID]
	restarted.mu.RUnlock()
	if !retained {
		t.Fatal("an unknown running task may be the interrupted launch; retain the recovered deletion tombstone")
	}
	if incorrectlyCancelled {
		t.Fatal("unknown task ownership must not be guessed or used to cancel a host task")
	}
	finished = true
	tick.Now++
	tick.Instances[0].RunningTasks = nil
	restarted.OnShareMonitorTick(context.Background(), tick)
	restarted.mu.RLock()
	_, retained = restarted.workflowShares[share.ID]
	restarted.mu.RUnlock()
	if retained {
		t.Fatal("authoritative idle runtime state must allow recovered deletion to finish")
	}
}

func TestWorkflowShareLifecycleReleasedBorrowedRuntimeDoesNotKeepStaleTasks(t *testing.T) {
	const taskID = "abababababababababababababababab"
	snapshot := `{"runtime":{"state":"ready","id":"gpu-host","tasks":[{"id":"abababababababababababababababab","state":"running","kind":"comfyui_run"}]}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return snapshot, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	t0 := float64(time.Now().Unix())
	wc.recordShareTask(share.ID, taskID, "fashion-tryon-h3", "gpu-host", nil, t0, true)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0, RuntimeID: "gpu-host", RuntimeState: "ready", InventoryReady: true, KnownRuntimeIDs: []string{"gpu-host"},
		Instances: []ColabOneShareMonitorInstance{{RuntimeID: "gpu-host", RuntimeState: "ready",
			RunningTasks: []ColabOneShareMonitorTask{{ID: taskID, State: "running", Kind: "comfyui_run"}}}},
	})
	_, _ = wc.DeleteWorkflowShare(share.ID)
	snapshot = `{"runtime":{"state":"stopped"}}`
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 1, RuntimeState: "stopped", InventoryReady: true, KnownRuntimeIDs: []string{},
	})
	wc.mu.RLock()
	_, retained := wc.workflowShares[share.ID]
	wc.mu.RUnlock()
	if retained {
		t.Fatal("tasks cached from a released host-owned runtime must not block final deletion forever")
	}
}

func TestWorkflowShareLifecycleDeleteWaitsForTaskInventoryAfterRestart(t *testing.T) {
	dir, vault := t.TempDir(), newMemoryVault()
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{ConfigDir: dir, Vault: vault})
	share := colabOneLifecycleShare(t, wc, "24h")
	t0 := float64(time.Now().Unix())
	wc.recordShareTask(share.ID, "cdcdcdcdcdcdcdcdcdcdcdcdcdcdcdcd", "fashion-tryon-h3", "gpu-host", nil, t0, true)
	wc.Close()
	restarted := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: dir, Vault: vault,
		FetchSnapshot: func(context.Context) (string, error) { return "", errors.New("snapshot unavailable") },
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return "", errors.New("snapshot unavailable")
			}
			return `{"ok":true}`, nil
		},
	})
	defer restarted.Close()
	_, _ = restarted.DeleteWorkflowShare(share.ID)
	restarted.mu.RLock()
	_, retained := restarted.workflowShares[share.ID]
	restarted.mu.RUnlock()
	if !retained {
		t.Fatal("unavailable task inventory after restart cannot prove a persisted task has stopped")
	}
	restarted.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 1, RuntimeState: "stopped", InventoryReady: true, KnownRuntimeIDs: []string{},
	})
	restarted.mu.RLock()
	_, retained = restarted.workflowShares[share.ID]
	restarted.mu.RUnlock()
	if retained {
		t.Fatal("confirmed absence of all runtimes must allow deletion to finish")
	}
}

func TestWorkflowShareLifecycleDelayedIdleTickCannotForgetAcceptedStart(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var starts int
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			if action == "snapshot" {
				return `{"account":{"logged_in":true},"runtime":{"state":"stopped"}}`, nil
			}
			if action == "runtime.start" {
				starts++
				return `{"ok":true,"started":true}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	a, b := colabOneLifecycleShare(t, wc, "24h"), colabOneLifecycleShare(t, wc, "24h")
	oldTick := ColabOneShareMonitorTick{
		Now: float64(clock.Now().UnixNano()) / 1e9, RuntimeState: "stopped", InventoryReady: true,
	}
	clock.Advance(time.Second)
	first := colabOneLifecycleCommand(wc, a.ID, "runtime.start", nil)
	if first.Code != http.StatusOK {
		t.Fatalf("first start failed: %d: %s", first.Code, first.Body.String())
	}
	// The monitor obtained this empty inventory before acceptance, then waited
	// for scheduling/locks while the new launch was accepted by the controller.
	wc.OnShareMonitorTick(context.Background(), oldTick)
	second := colabOneLifecycleCommand(wc, b.ID, "runtime.start", nil)
	if second.Code != http.StatusConflict || starts != 1 {
		t.Fatalf("an older idle sample must not discard a newly accepted launch, status=%d starts=%d: %s", second.Code, starts, second.Body.String())
	}
}

func TestWorkflowShareLifecycleInactiveBorrowedRuntimeConfirmsTaskCompletion(t *testing.T) {
	const taskID = "12121212121212121212121212121212"
	snapshot := `{"runtime":{"state":"ready","id":"gpu-host-a","tasks":[{"id":"12121212121212121212121212121212","state":"running","kind":"comfyui_run"}]}}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return snapshot, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	t0 := float64(time.Now().Unix())
	wc.recordShareTask(share.ID, taskID, "fashion-tryon-h3", "gpu-host-a", nil, t0, true)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0, RuntimeID: "gpu-host-a", RuntimeState: "ready", InventoryReady: true,
		KnownRuntimeIDs: []string{"gpu-host-a", "gpu-host-b"},
		Instances: []ColabOneShareMonitorInstance{
			{RuntimeID: "gpu-host-a", RuntimeState: "ready", RunningTasks: []ColabOneShareMonitorTask{{ID: taskID, State: "running", Kind: "comfyui_run"}}},
			{RuntimeID: "gpu-host-b", RuntimeState: "ready"},
		},
	})
	_, _ = wc.DeleteWorkflowShare(share.ID)
	snapshot = `{"runtime":{"state":"ready","id":"gpu-host-b","tasks":[]}}`
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: t0 + 1, RuntimeID: "gpu-host-b", RuntimeState: "ready", InventoryReady: true,
		KnownRuntimeIDs: []string{"gpu-host-a", "gpu-host-b"},
		Instances: []ColabOneShareMonitorInstance{
			{RuntimeID: "gpu-host-a", RuntimeState: "ready"},
			{RuntimeID: "gpu-host-b", RuntimeState: "ready"},
		},
	})
	wc.mu.RLock()
	_, retained := wc.workflowShares[share.ID]
	wc.mu.RUnlock()
	if retained {
		t.Fatal("a fresh inactive-runtime observation confirming task completion must allow share deletion")
	}
}

func TestWorkflowShareLifecycleDeleteCancelsBeforeTaskDispatch(t *testing.T) {
	entered := make(chan struct{})
	var runs int
	snapshot := `{"runtime":{"state":"ready","id":"gpu-host","tasks":[]},"workflows":[{"id":"fashion-tryon-h3","inputs":[]}]}`
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		FetchSnapshot: func(context.Context) (string, error) { return snapshot, nil },
		CallBridge: func(ctx context.Context, action string, _ map[string]any) (string, error) {
			if action == "snapshot" {
				close(entered)
				<-ctx.Done()
				return "", ctx.Err()
			}
			if action == "comfyui.run" {
				runs++
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	done := make(chan *httptest.ResponseRecorder, 1)
	go func() {
		done <- colabOneLifecycleCommand(wc, share.ID, "comfyui.run", map[string]any{"workflow_id": "fashion-tryon-h3"})
	}()
	select {
	case <-entered:
	case <-time.After(5 * time.Second):
		t.Fatal("command did not reach pre-dispatch snapshot")
	}
	_, _ = wc.DeleteWorkflowShare(share.ID)
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("deletion did not cancel the command before task dispatch")
	}
	if runs != 0 {
		t.Fatalf("cancelled pre-dispatch command must not create a task, got %d runs", runs)
	}
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: float64(time.Now().Unix()), RuntimeID: "gpu-host", RuntimeState: "ready", InventoryReady: true,
		KnownRuntimeIDs: []string{"gpu-host"}, Instances: []ColabOneShareMonitorInstance{{RuntimeID: "gpu-host", RuntimeState: "ready"}},
	})
	wc.mu.RLock()
	_, retained := wc.workflowShares[share.ID]
	wc.mu.RUnlock()
	if retained {
		t.Fatal("a cancelled request that never dispatched a task must not prevent final deletion")
	}
}

func TestWorkflowShareLifecycleUnknownAllocatedRuntimeStillConsumesQuota(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var released []string
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			if action == "runtime.share_force_release" {
				released = append(released, shareAsString(payload["endpoint"]))
				return `{"ok":true,"started":true}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	share, err := wc.CreateWorkflowShare(ColabOneWorkflowShareCreateRequest{
		WorkflowIDs: []string{"fashion-tryon-h3"}, TTLMode: "24h", CULimit: float64Ptr(0.1),
	})
	if err != nil {
		t.Fatal(err)
	}
	t0 := float64(clock.Now().Unix())
	tick := ColabOneShareMonitorTick{
		Now: t0, RuntimeID: "gpu-unreachable", RuntimeState: "unknown", InventoryReady: true,
		KnownRuntimeIDs: []string{"gpu-unreachable"},
		Instances: []ColabOneShareMonitorInstance{{RuntimeID: "gpu-unreachable", RuntimeState: "unknown", Rate: 3.6,
			ShareID: share.ID, ShareStartToken: "34343434343434343434343434343434"}},
	}
	wc.OnShareMonitorTick(context.Background(), tick)
	clock.Advance(120 * time.Second)
	tick.Now += 120
	wc.OnShareMonitorTick(context.Background(), tick)
	wc.mu.RLock()
	used := wc.workflowShares[share.ID].CUUsed
	wc.mu.RUnlock()
	if math.Abs(used-0.12) > 1e-8 {
		t.Fatalf("an allocated but unreachable instance continues billing, got %.8f CU", used)
	}
	if len(released) != 1 || released[0] != "gpu-unreachable" {
		t.Fatalf("quota must release an allocated unreachable instance, got %v", released)
	}
}

func TestWorkflowShareLifecycleAllocatedBootRemainsCancellable(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var token, cancelledToken string
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		CallBridge: func(_ context.Context, action string, payload map[string]any) (string, error) {
			switch action {
			case "snapshot":
				return `{"account":{"logged_in":true},"runtime":{"state":"stopped"}}`, nil
			case "runtime.start":
				token = shareAsString(payload["_share_start_token"])
				return `{"ok":true,"started":true}`, nil
			case "runtime.start.cancel":
				cancelledToken = shareAsString(payload["_share_start_token"])
				return `{"ok":true,"cancelled":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()
	share := colabOneLifecycleShare(t, wc, "24h")
	started := colabOneLifecycleCommand(wc, share.ID, "runtime.start", nil)
	if started.Code != http.StatusOK || token == "" {
		t.Fatalf("start failed: %d: %s", started.Code, started.Body.String())
	}
	clock.Advance(time.Second)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now: float64(clock.Now().Unix()), RuntimeID: "gpu-booting", RuntimeState: "unknown", OpBusy: true,
		OperationKind: "runtime_start", OperationShareID: share.ID, OperationShareStartToken: token,
		KnownRuntimeIDs: []string{"gpu-booting"},
		Instances:       []ColabOneShareMonitorInstance{{RuntimeID: "gpu-booting", RuntimeState: "unknown", ShareID: share.ID, ShareStartToken: token}},
	})
	response := colabOneLifecycleCommand(wc, share.ID, "runtime.start.cancel", nil)
	if response.Code != http.StatusOK || cancelledToken != token {
		t.Fatalf("published allocation ownership must preserve cancellation until boot finishes, status=%d token=%q: %s", response.Code, cancelledToken, response.Body.String())
	}
}

func TestWorkflowShareRuntimeStartRejectsSecondConcurrentGPU(t *testing.T) {
	var startCalls int
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(_ context.Context, action string, _ map[string]any) (string, error) {
			switch action {
			case "snapshot", "share.runtime.snapshot":
				// Simulate an owned GPU that is not yet "ready" (e.g. unknown/booting) so pre-lock reuse does not short-circuit.
				return `{"account":{"logged_in":true},"runtime":{"state":"unknown","id":"ep-existing"}}`, nil
			case "runtime.start":
				startCalls++
				return `{"ok":true,"started":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	share := colabOneLifecycleShare(t, wc, "24h")
	wc.mu.Lock()
	wc.shareGPUOwners["ep-existing"] = colabOneShareGPUOwner{ShareID: share.ID, StartToken: "tok-existing"}
	wc.mu.Unlock()

	res := colabOneLifecycleCommand(wc, share.ID, "runtime.start", map[string]any{"gpu": "T4"})
	if res.Code != http.StatusConflict {
		t.Fatalf("expected 409 Conflict when share already owns a GPU, got %d body=%s", res.Code, res.Body.String())
	}
	if startCalls != 0 {
		t.Fatalf("runtime.start bridge must not be called when share already owns a GPU, got %d", startCalls)
	}
}

func TestWorkflowShareRevokeStopsGPUAndCancelsTasks(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var mu sync.Mutex
	var releasedEndpoints []string
	var cancelledTasks []string
	cmdStarted := make(chan struct{})
	cmdDone := make(chan int, 1)

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		FetchSnapshot: func(context.Context) (string, error) {
			return `{"runtime":{"state":"ready","id":"ep-revoked","tasks":[{"id":"task-rev-1","state":"running","kind":"comfyui_run"}]}}`, nil
		},
		CallBridge: func(ctx context.Context, action string, payload map[string]any) (string, error) {
			switch action {
			case "snapshot", "share.runtime.snapshot":
				select {
				case <-cmdStarted:
				default:
					close(cmdStarted)
				}
				<-ctx.Done()
				return "", ctx.Err()
			case "runtime.share_force_release":
				mu.Lock()
				releasedEndpoints = append(releasedEndpoints, shareAsString(payload["endpoint"]))
				mu.Unlock()
				return `{"ok":true,"started":true}`, nil
			case "task.cancel":
				mu.Lock()
				cancelledTasks = append(cancelledTasks, shareAsString(payload["id"]))
				mu.Unlock()
				return `{"ok":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	share := colabOneLifecycleShare(t, wc, "24h")
	wc.mu.Lock()
	wc.shareGPUOwners["ep-revoked"] = colabOneShareGPUOwner{ShareID: share.ID, StartToken: "tok-rev"}
	wc.shareTasks["task-rev-1"] = colabOneShareTrackedTask{
		TaskID: "task-rev-1", ShareID: share.ID, WorkflowID: "fashion-tryon-h3", HostRuntimeID: "ep-revoked",
	}
	wc.mu.Unlock()

	go func() {
		res := colabOneLifecycleCommand(wc, share.ID, "comfyui.run", map[string]any{"workflow_id": "fashion-tryon-h3"})
		cmdDone <- res.Code
	}()
	select {
	case <-cmdStarted:
	case <-time.After(5 * time.Second):
		t.Fatal("in-flight command did not start")
	}

	if _, err := wc.RevokeWorkflowShare(share.ID); err != nil {
		t.Fatalf("RevokeWorkflowShare failed: %v", err)
	}
	select {
	case code := <-cmdDone:
		if code == http.StatusOK {
			t.Fatalf("revocation must cancel in-flight command, got 200")
		}
	case <-time.After(5 * time.Second):
		t.Fatal("revocation did not cancel in-flight command")
	}

	wc.mu.RLock()
	rec := wc.workflowShares[share.ID]
	wc.mu.RUnlock()
	if rec.RevokedAt == 0 || !rec.StopGPURequested {
		t.Fatalf("revoked share with active GPU/tasks must set RevokedAt and StopGPURequested, got %+v", rec)
	}

	mu.Lock()
	gotReleased := append([]string(nil), releasedEndpoints...)
	gotCancelled := append([]string(nil), cancelledTasks...)
	mu.Unlock()
	if len(gotReleased) == 0 || gotReleased[0] != "ep-revoked" {
		t.Fatalf("revoke must release owned GPU ep-revoked, got %v", gotReleased)
	}
	if len(gotCancelled) == 0 || gotCancelled[0] != "task-rev-1" {
		t.Fatalf("revoke must cancel tracked task-rev-1, got %v", gotCancelled)
	}

	// Subsequent monitor tick must continue enforcing release on revoked shares with bound GPUs.
	wc.mu.Lock()
	rec.StopGPURequested = false
	wc.workflowShares[share.ID] = rec
	wc.mu.Unlock()
	clock.Advance(shareForceReleaseCooldown + time.Second)
	wc.OnShareMonitorTick(context.Background(), ColabOneShareMonitorTick{
		Now:             float64(clock.Now().Unix()),
		RuntimeID:       "ep-revoked",
		RuntimeState:    "ready",
		InventoryReady:  true,
		KnownRuntimeIDs: []string{"ep-revoked"},
		Instances: []ColabOneShareMonitorInstance{{
			RuntimeID: "ep-revoked", RuntimeState: "ready",
			ShareID: share.ID, ShareStartToken: "tok-rev",
		}},
	})
	mu.Lock()
	totalReleases := len(releasedEndpoints)
	mu.Unlock()
	if totalReleases < 2 {
		t.Fatalf("OnShareMonitorTick must enforce cleanup for revoked share with bound GPU, releases=%v", releasedEndpoints)
	}
}

func TestWorkflowShareComfyUIInputUploadChecksGPUAllowed(t *testing.T) {
	var bridgeCalls int
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(_ context.Context, _ string, _ map[string]any) (string, error) {
			bridgeCalls++
			return `{"id":"11111111111111111111111111111111"}`, nil
		},
	})
	defer wc.Close()

	for _, tc := range []struct {
		name string
		rec  colabOneWorkflowShareRecord
	}{
		{"gpu_disabled", colabOneWorkflowShareRecord{ID: "upguard00001", WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: false}},
		{"paused", colabOneWorkflowShareRecord{ID: "upguard00002", WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: true, Paused: true}},
		{"cu_exhausted", colabOneWorkflowShareRecord{ID: "upguard00003", WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: true, CULimit: 1, CUUsed: 1}},
	} {
		wc.mu.Lock()
		wc.workflowShares[tc.rec.ID] = tc.rec
		wc.mu.Unlock()
		res := colabOneLifecycleCommand(wc, tc.rec.ID, "comfyui.input.upload", map[string]any{"filename": "a.png", "data": "AA=="})
		if res.Code != http.StatusForbidden {
			t.Fatalf("%s: comfyui.input.upload expected 403, got %d body=%s", tc.name, res.Code, res.Body.String())
		}
	}
	if bridgeCalls != 0 {
		t.Fatalf("blocked comfyui.input.upload must not hit bridge, got %d calls", bridgeCalls)
	}
}

func TestWorkflowSharePolicySyncTimeoutUsesFreshReleaseContext(t *testing.T) {
	clock := newFakeClock(time.Date(2026, 7, 3, 12, 0, 0, 0, time.UTC))
	var releaseCtxErr error
	var releaseCalled bool

	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
		CallBridge: func(ctx context.Context, action string, _ map[string]any) (string, error) {
			switch action {
			case "runtime.share_policy":
				return "", context.DeadlineExceeded
			case "runtime.share_force_release":
				releaseCalled = true
				releaseCtxErr = ctx.Err()
				return `{"ok":true,"started":true}`, nil
			default:
				return `{"ok":true}`, nil
			}
		},
	})
	defer wc.Close()

	share := colabOneLifecycleShare(t, wc, "24h")
	// Even when the parent monitor context is already cancelled/expired on policy sync failure,
	// fail-closed releaseShareEndpoint must receive a fresh non-expired context.
	expiredParent, cancel := context.WithDeadline(context.Background(), time.Now().Add(-time.Second))
	defer cancel()
	wc.OnShareMonitorTick(expiredParent, ColabOneShareMonitorTick{
		Now:             float64(clock.Now().Unix()),
		RuntimeID:       "ep-timeout",
		RuntimeState:    "ready",
		InventoryReady:  true,
		KnownRuntimeIDs: []string{"ep-timeout"},
		Instances: []ColabOneShareMonitorInstance{{
			RuntimeID: "ep-timeout", RuntimeState: "ready",
			ShareID: share.ID, ShareStartToken: "tok-timeout",
		}},
	})
	if !releaseCalled {
		t.Fatal("expected fail-closed releaseShareEndpoint call after policy sync timeout")
	}
	if releaseCtxErr != nil {
		t.Fatalf("fail-closed releaseShareEndpoint received expired/cancelled context: %v", releaseCtxErr)
	}
}
