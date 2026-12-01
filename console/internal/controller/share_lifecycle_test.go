package controller

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func colabOneSetShareTestSessions(t *testing.T, vault *ColabOneMemoryVault, endpoints ...string) {
	t.Helper()
	sessions := make(map[string]any, len(endpoints))
	for _, ep := range endpoints {
		sessions[ep] = map[string]any{"endpoint": ep}
	}
	if err := vault.Set("runtime_sessions", sessions); err != nil {
		t.Fatal(err)
	}
}

type colabOneShareSnapshotProvider struct {
	*mockProvider
	sessionsFn func() map[string]map[string]any
}

func (p *colabOneShareSnapshotProvider) SessionsMap() map[string]map[string]any {
	return p.sessionsFn()
}
func (p *colabOneShareSnapshotProvider) RemotesMap() map[string]map[string]any {
	return map[string]map[string]any{}
}

func TestShareMonitorNeverConfirmsInventoryAcrossOperationChange(t *testing.T) {
	c, provider, _ := newLiveStudioTestController(t, nil)
	c.mu.Lock()
	c.shareInventoryReady = true
	c.data["runtime"] = map[string]any{"id": "ep-new", "state": "ready"}
	c.mu.Unlock()
	c.provider = &colabOneShareSnapshotProvider{mockProvider: provider, sessionsFn: func() map[string]map[string]any {
		// Simulate reading sessions immediately before a start completes.
		c.opGen.Add(1)
		return map[string]map[string]any{}
	}}
	var tick ColabOneShareMonitorTick
	c.SetShareMonitorHook(func(_ context.Context, value ColabOneShareMonitorTick) { tick = value })
	c.emitShareMonitorTick(context.Background(), 0)
	if tick.InventoryReady {
		t.Fatal("mixed-generation empty inventory could discard the newly allocated runtime")
	}
}

func TestShareMonitorPreservesUnknownInventoryAndReportsEveryInstance(t *testing.T) {
	c, _, vault := newLiveStudioTestController(t, nil)
	colabOneSetShareTestSessions(t, vault, "ep-a", "ep-b")
	var ticks []ColabOneShareMonitorTick
	c.SetShareMonitorHook(func(_ context.Context, tick ColabOneShareMonitorTick) { ticks = append(ticks, tick) })
	c.emitShareMonitorTick(context.Background(), 1)
	if len(ticks) != 1 || ticks[0].InventoryReady || len(ticks[0].KnownRuntimeIDs) != 2 || ticks[0].Instances[0].RuntimeState != "unknown" {
		t.Fatalf("initial tick must retain both unknown instances without a confirmed inventory: %#v", ticks)
	}
	c.mu.Lock()
	c.data["runtime"] = map[string]any{"state": "ready", "id": "ep-a"}
	c.instanceStates["ep-b"] = &instanceCache{Runtime: map[string]any{
		"state": "ready", "id": "ep-b", "tasks": []any{map[string]any{"id": "task-b", "kind": "comfyui_run", "state": "running"}},
	}}
	c.mu.Unlock()
	if !c.applyAccountRefreshIfCurrent(c.accountGen.Load(), nil, map[string]any{
		"logged_in": true, "rate": 3.0, "instances": []map[string]any{{"id": "ep-a", "rate": 1.0}, {"id": "ep-b", "rate": 2.0}},
	}, nowUnixFloat()) {
		t.Fatal("account refresh rejected")
	}
	c.emitShareMonitorTick(context.Background(), 1)
	last := ticks[len(ticks)-1]
	if !last.InventoryReady || len(last.Instances) != 2 || len(last.Instances[1].RunningTasks) != 1 || last.Instances[1].Rate != 2 {
		t.Fatalf("secondary runtime was omitted: %#v", last)
	}
	for i := 1; i < len(ticks); i++ {
		if ticks[i].Now <= ticks[i-1].Now {
			t.Fatal("monitor timestamps did not advance monotonically")
		}
	}
	if last.Now < float64(time.Now().Unix()-2) {
		t.Fatal("tick reused its caller's stale timestamp")
	}
}

func TestShareRuntimePolicyRecoversAllocationAcrossRestart(t *testing.T) {
	c, _, vault := newLiveStudioTestController(t, nil)
	colabOneSetShareTestSessions(t, vault, "ep-host")
	token := strings.Repeat("a", 32)
	if err := c.acceptPendingShareStart(testShareIDA, token, "never", 45); err != nil {
		t.Fatal(err)
	}
	// Simulate a process exiting after the provider persisted the allocation but
	// before Start could promote and report the endpoint's owner.
	colabOneSetShareTestSessions(t, vault, "ep-host", "ep-share")
	provider := newMockProvider(vault)
	restored := NewColabOneController(ColabOneControllerConfig{
		ConfigDir: c.ConfigDir(), Vault: vault, Provider: provider, ServiceBundler: defaultMockBundler(),
	})
	t.Cleanup(restored.Close)
	if restored.shareReleaseOverrides["ep-share"].ShareID != testShareIDA || restored.shareReleaseOverrides["ep-share"].ShareStartToken != token {
		t.Fatalf("lost allocated share runtime after restart: %#v", restored.shareReleaseOverrides)
	}
	if _, exists := restored.shareReleaseOverrides["ep-host"]; exists {
		t.Fatal("pre-existing host instance was assigned to the share")
	}
	restored.mu.Lock()
	restored.data["runtime"] = map[string]any{"state": "ready", "id": "ep-share", "capabilities": []string{"idle_release_modes"}}
	restored.mu.Unlock()
	if err := restored.ConfigureRemote(context.Background(), "ep-share"); err != nil {
		t.Fatal(err)
	}
	provider.mu.Lock()
	defer provider.mu.Unlock()
	for _, call := range provider.rpcCalls {
		if call.Path == "configure" {
			body := asMap(call.Body)
			if asString(body["release_mode"]) != "never" || body["idle_minutes"] != 0 {
				t.Fatalf("restored policy was overwritten: %#v", body)
			}
			return
		}
	}
	t.Fatal("missing configure RPC")
}

func TestShareStartAcceptanceAndCancellationAreBoundToRequest(t *testing.T) {
	c, provider, _ := newLiveStudioTestController(t, nil)
	releaseStart := make(chan struct{})
	startEntered := make(chan struct{})
	defer close(releaseStart)
	provider.startFn = func(context.Context, string, func(string), ColabOneStartOptions) (map[string]any, error) {
		close(startEntered)
		<-releaseStart
		return nil, errors.New("cancelled test allocation")
	}
	token := strings.Repeat("b", 32)
	request := map[string]any{"gpu": "T4", "_share_id": testShareIDA, "_share_start_token": token, "_share_release_mode": "idle", "_share_idle_minutes": 30}
	res, err := c.Command(context.Background(), "runtime.start", request)
	if err != nil || !asBool(asMap(res)["started"]) || asString(asMap(res)["start_token"]) != token {
		t.Fatalf("start not acknowledged: %#v %v", res, err)
	}
	select {
	case <-startEntered:
	case <-time.After(2 * time.Second):
		t.Fatal("accepted allocation did not start")
	}
	c.mu.Lock()
	op := deepCopyMap(asMap(c.data["operation"]))
	c.mu.Unlock()
	if !asBool(op["running"]) || asString(op["share_start_token"]) != token {
		t.Fatalf("missing operation ownership: %#v", op)
	}
	otherToken := strings.Repeat("c", 32)
	if _, err := c.Command(context.Background(), "runtime.start", map[string]any{"gpu": "T4", "_share_id": testShareIDB, "_share_start_token": otherToken}); err == nil {
		t.Fatal("concurrent start should be rejected")
	}
	c.mu.Lock()
	owner := *c.pendingShareReleaseOverride
	c.mu.Unlock()
	if owner.ShareID != testShareIDA || owner.ShareStartToken != token {
		t.Fatalf("rejected request changed accepted owner: %#v", owner)
	}
	if _, err := c.Command(context.Background(), "runtime.start.cancel", map[string]any{"_share_start_token": otherToken}); err == nil {
		t.Fatal("unrelated request cancelled active start")
	}
	if c.startCancel.IsSet() {
		t.Fatal("mismatched cancellation affected accepted start")
	}
	if _, err := c.Command(context.Background(), "runtime.start.cancel", map[string]any{"_share_start_token": token}); err != nil {
		t.Fatal(err)
	}
	if !c.startCancel.IsSet() {
		t.Fatal("matching request failed to cancel")
	}
}

func TestShareStartRejectsInvalidOrUndurablePolicyBeforeAllocating(t *testing.T) {
	c, provider, _ := newLiveStudioTestController(t, nil)
	request := map[string]any{"gpu": "T4", "_share_id": testShareIDA, "_share_start_token": strings.Repeat("d", 32), "_share_idle_minutes": 300}
	if _, err := c.Command(context.Background(), "runtime.start", request); err == nil {
		t.Fatal("idle duration outside remote protocol was accepted")
	}
	request["_share_idle_minutes"] = 30
	if err := os.Mkdir(filepath.Join(c.ConfigDir(), "share-runtime-policies.json"), 0o700); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Command(context.Background(), "runtime.start", request); err == nil {
		t.Fatal("start accepted without durable request identity")
	}
	provider.mu.Lock()
	defer provider.mu.Unlock()
	if len(provider.startOpts) != 0 {
		t.Fatal("allocated GPU despite invalid or undurable policy")
	}
}

func TestShareForceReleaseReportsBusyAndAlreadyStopped(t *testing.T) {
	c, _, vault := newLiveStudioTestController(t, nil)
	colabOneSetShareTestSessions(t, vault, "ep-share")
	c.opBusy.Store(true)
	if _, err := c.Command(context.Background(), "runtime.share_force_release", map[string]any{"endpoint": "ep-share"}); err == nil {
		t.Fatal("busy release was reported as success")
	}
	c.opBusy.Store(false)
	res, err := c.Command(context.Background(), "runtime.share_force_release", map[string]any{"endpoint": "ep-missing"})
	if err != nil || !asBool(asMap(res)["already_stopped"]) || asBool(asMap(res)["started"]) {
		t.Fatalf("missing runtime result is ambiguous: %#v %v", res, err)
	}
}

func TestShareScopedCancellationTargetsSecondaryRuntime(t *testing.T) {
	c, provider, vault := newLiveStudioTestController(t, nil)
	colabOneSetShareTestSessions(t, vault, "ep-active", "ep-secondary")
	c.mu.Lock()
	c.data["runtime"] = map[string]any{"id": "ep-active", "state": "ready"}
	c.instanceStates["ep-secondary"] = &instanceCache{Runtime: map[string]any{"id": "ep-secondary", "state": "ready", "capabilities": []string{"comfyui_workflow_queue"}}}
	c.mu.Unlock()
	provider.rpcFn = func(_ context.Context, _, path string, _ any, opts ColabOneRPCOptions) (any, error) {
		if path == "snapshot" {
			return map[string]any{"runtime": map[string]any{"id": opts.Endpoint, "state": "ready", "capabilities": []string{"comfyui_workflow_queue"}}}, nil
		}
		return map[string]any{"ok": true}, nil
	}
	tid := strings.Repeat("e", 32)
	if _, err := c.Command(context.Background(), "comfyui.queue.clear", map[string]any{"_share_endpoint": "ep-secondary", "task_ids": []string{tid}}); err != nil {
		t.Fatal(err)
	}
	if _, err := c.Command(context.Background(), "task.cancel", map[string]any{"_share_endpoint": "ep-secondary", "id": tid}); err != nil {
		t.Fatal(err)
	}
	provider.mu.Lock()
	defer provider.mu.Unlock()
	for _, call := range provider.rpcCalls {
		if call.Path == "comfyui/queue/clear" || call.Path == "tasks/"+tid {
			if call.Endpoint != "ep-secondary" {
				t.Fatalf("cancel targeted unrelated active runtime: %#v", call)
			}
		}
	}
}
