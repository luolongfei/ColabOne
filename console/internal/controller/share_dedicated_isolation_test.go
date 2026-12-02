package controller

import (
	"context"
	"strings"
	"sync"
	"testing"
	"time"
)

func newShareIsolationTestController(t *testing.T, prov *mockProvider, vault *ColabOneMemoryVault, auth *mockAuth) *ColabOneController {
	t.Helper()
	cfgDir := t.TempDir()
	c := NewColabOneController(ColabOneControllerConfig{
		Root:           cfgDir,
		ConfigDir:      cfgDir,
		Background:     false,
		Vault:          vault,
		Auth:           auth,
		Provider:       prov,
		Models:         &mockModels{},
		Hub:            &mockHub{},
		Comfy:          realComfyTestAdapter{},
		PublicAPI:      mockPublicAPI{},
		AssignProxy:    &mockAssignProxy{},
		Shortcuts:      &mockShortcuts{},
		ServiceBundler: defaultMockBundler(),
		Location:       mockLocation{},
	})
	t.Cleanup(func() { c.Close() })
	return c
}

func waitShareTestOpIdle(t *testing.T, c *ColabOneController) {
	t.Helper()
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		if !c.opBusy.Load() {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for controller async operation to finish")
}

func TestDedicatedShareGPUStartKeepsHostWorkspaceStoppedAndIsolated(t *testing.T) {
	vault := NewColabOneMemoryVault()
	auth := newMockAuth()
	prov := newMockProvider(vault)

	const shareID = "sharea123456"

	var mu sync.Mutex
	prov.accountFn = func(_ context.Context) (map[string]any, error) {
		sessions := vaultSessionsFrom(vault)
		instances := make([]map[string]any, 0, len(sessions))
		for ep, sess := range sessions {
			instances = append(instances, map[string]any{
				"id":          ep,
				"managed":     true,
				"accelerator": asString(sess["accelerator"]),
				"variant":     "GPU",
				"shape":       asString(sess["machine_shape"]),
			})
		}
		return map[string]any{
			"logged_in":   true,
			"balance":     120.0,
			"rate":        2.4,
			"assignments": len(instances),
			"instances":   instances,
		}, nil
	}
	prov.startFn = func(_ context.Context, gpu string, _ func(string), opts ColabOneStartOptions) (map[string]any, error) {
		mu.Lock()
		defer mu.Unlock()
		ep := "ep-share-a"
		prov.addManagedSession(ep, gpu, "STANDARD", !opts.KeepActive)
		if opts.OnShareAllocation != nil {
			if _, err := opts.OnShareAllocation(ep, 2.4); err != nil {
				return nil, err
			}
		}
		return map[string]any{
			"endpoint": ep,
			"gpu":      gpu,
			"deadline": 0,
		}, nil
	}
	prov.rpcFn = func(_ context.Context, method, path string, _ any, opts ColabOneRPCOptions) (any, error) {
		if path == "snapshot" {
			ep := opts.Endpoint
			return map[string]any{
				"runtime": map[string]any{
					"state":    "ready",
					"id":       ep,
					"protocol": 7,
					"gpu":      map[string]any{"name": "NVIDIA L4"},
					"tasks":    []any{},
					"comfyui":  map[string]any{"state": "ready", "auto_release": map[string]any{"enabled": false}},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		}
		return map[string]any{"ok": true}, nil
	}

	c := newShareIsolationTestController(t, prov, vault, auth)
	c.SetShareLabelLookupHook(func(id string) string {
		if id == shareID {
			return "VIP Demo"
		}
		return ""
	})

	ctx := context.Background()
	res, err := c.Command(ctx, "runtime.start", map[string]any{
		"gpu":                  "L4",
		"_share_id":            shareID,
		"_share_start_token":   "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
		"_share_release_mode":  "idle",
		"_share_idle_minutes":  30,
		"_share_cu_limit":      0.0,
		"_share_cu_remaining":  0.0,
		"_share_quota_version": 1,
	})
	if err != nil {
		t.Fatalf("dedicated share runtime.start failed: %v", err)
	}
	if !asBool(asMap(res)["started"]) {
		t.Fatalf("expected runtime.start started=true, got %#v", res)
	}
	waitShareTestOpIdle(t, c)

	prov.mu.Lock()
	if len(prov.startOpts) != 1 {
		prov.mu.Unlock()
		t.Fatalf("expected 1 provider Start call, got %d", len(prov.startOpts))
	}
	gotOpts := prov.startOpts[0]
	prov.mu.Unlock()
	if !gotOpts.CreateNew || !gotOpts.KeepActive {
		t.Fatalf("expected CreateNew=true and KeepActive=true for dedicated share start, got %+v", gotOpts)
	}

	// Host active endpoint and workspace state MUST stay completely untouched/stopped.
	if ep := c.activeEndpoint(); ep != "" {
		t.Fatalf("expected host activeEndpoint to stay empty, got %q", ep)
	}
	snap := c.Snapshot()
	if got := asString(asMap(snap["runtime"])["state"]); got != "stopped" {
		t.Fatalf("expected host runtime state stopped, got %q", got)
	}
	if got := asString(snap["active_endpoint"]); got != "" {
		t.Fatalf("expected host snapshot active_endpoint empty, got %q", got)
	}

	// Account instances MUST tag ep-share-a with share_id + share_label and active:false.
	if _, err := c.Command(ctx, "account.refresh", nil); err != nil {
		t.Fatalf("account.refresh failed: %v", err)
	}
	snap = c.Snapshot()
	instances := asMapSlice(asMap(snap["account"])["instances"])
	var foundShare map[string]any
	for _, inst := range instances {
		if asString(inst["id"]) == "ep-share-a" {
			foundShare = inst
			break
		}
	}
	if foundShare == nil {
		t.Fatalf("expected ep-share-a in account.instances, got %#v", instances)
	}
	if asString(foundShare["share_id"]) != shareID {
		t.Fatalf("expected share_id=%s, got %#v", shareID, foundShare["share_id"])
	}
	if asString(foundShare["share_label"]) != "VIP Demo" {
		t.Fatalf("expected share_label=VIP Demo, got %#v", foundShare["share_label"])
	}
	if asBool(foundShare["active"]) {
		t.Fatalf("share-owned instance must never be marked active in host workspace")
	}

	// Switching host workspace onto a share-owned instance MUST be rejected.
	if _, err := c.SelectInstance(ctx, "ep-share-a"); err == nil {
		t.Fatalf("expected SelectInstance on share-owned endpoint to fail")
	}
}

func TestHostStartWhileShareGPURunningAllocatesSeparateHostInstance(t *testing.T) {
	vault := NewColabOneMemoryVault()
	auth := newMockAuth()
	prov := newMockProvider(vault)

	const shareID = "sharea123456"

	startSeq := 0
	prov.startFn = func(_ context.Context, gpu string, _ func(string), opts ColabOneStartOptions) (map[string]any, error) {
		startSeq++
		ep := "ep-share-a"
		if startSeq > 1 {
			ep = "ep-host-1"
		}
		prov.addManagedSession(ep, gpu, "STANDARD", !opts.KeepActive)
		if opts.OnShareAllocation != nil {
			if _, err := opts.OnShareAllocation(ep, 2.4); err != nil {
				return nil, err
			}
		}
		return map[string]any{"endpoint": ep, "gpu": gpu, "deadline": 0}, nil
	}
	prov.rpcFn = func(_ context.Context, _, path string, _ any, opts ColabOneRPCOptions) (any, error) {
		if path == "snapshot" {
			ep := opts.Endpoint
			gpuName := "NVIDIA L4"
			if ep == "ep-host-1" {
				gpuName = "NVIDIA A100"
			}
			return map[string]any{
				"runtime": map[string]any{
					"state":    "ready",
					"id":       ep,
					"protocol": 7,
					"gpu":      map[string]any{"name": gpuName},
					"tasks":    []any{},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		}
		return map[string]any{"ok": true}, nil
	}

	c := newShareIsolationTestController(t, prov, vault, auth)

	ctx := context.Background()
	if _, err := c.Command(ctx, "runtime.start", map[string]any{
		"gpu":                  "L4",
		"_share_id":            shareID,
		"_share_start_token":   "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
		"_share_release_mode":  "idle",
		"_share_idle_minutes":  30,
		"_share_cu_limit":      0.0,
		"_share_cu_remaining":  0.0,
		"_share_quota_version": 1,
	}); err != nil {
		t.Fatalf("share start failed: %v", err)
	}
	waitShareTestOpIdle(t, c)

	// Host now starts its own GPU (createNew=false): controller MUST force CreateNew=true
	// so it never hijacks the running share-owned GPU.
	if err := c.Start(ctx, false, "A100"); err != nil {
		t.Fatalf("host Start failed: %v", err)
	}

	prov.mu.Lock()
	if len(prov.startOpts) != 2 {
		prov.mu.Unlock()
		t.Fatalf("expected 2 provider Start calls, got %d", len(prov.startOpts))
	}
	hostOpts := prov.startOpts[1]
	prov.mu.Unlock()
	if !hostOpts.CreateNew || hostOpts.KeepActive {
		t.Fatalf("expected host Start while only share sessions exist to pass CreateNew=true, KeepActive=false; got %+v", hostOpts)
	}
	if ep := c.activeEndpoint(); ep != "ep-host-1" {
		t.Fatalf("expected host activeEndpoint=ep-host-1, got %q", ep)
	}
	if !c.isShareOwnedEndpoint("ep-share-a") {
		t.Fatalf("expected ep-share-a to remain share-owned")
	}
	if c.isShareOwnedEndpoint("ep-host-1") {
		t.Fatalf("expected ep-host-1 NOT to be share-owned")
	}
}

func TestShareRuntimeSnapshotCommandRoutingAndIndependentRelease(t *testing.T) {
	vault := NewColabOneMemoryVault()
	auth := newMockAuth()
	prov := newMockProvider(vault)

	prov.addManagedSession("ep-host", "A100", "HIGH_RAM", true)
	prov.addManagedSession("ep-share-a", "L4", "STANDARD", false)

	var rpcMu sync.Mutex
	routed := map[string][]string{}
	prov.rpcFn = func(_ context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		rpcMu.Lock()
		routed[opts.Endpoint] = append(routed[opts.Endpoint], method+" "+path)
		rpcMu.Unlock()
		if path == "snapshot" {
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           opts.Endpoint,
					"gpu":          map[string]any{"name": "NVIDIA L4"},
					"drive":        map[string]any{"connected": true},
					"capabilities": []any{"comfyui_workflow_auto_release", "comfyui_share_guard"},
					"comfyui":      map[string]any{"state": "ready", "auto_release": map[string]any{"enabled": true}},
					"tasks":        []any{},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		}
		if strings.HasPrefix(path, "prepare-release") {
			return map[string]any{"ok": true, "ready": true}, nil
		}
		if path == "comfyui/auto-release" {
			return map[string]any{
				"auto_release": map[string]any{"enabled": true},
			}, nil
		}
		if strings.HasPrefix(path, "comfyui/outputs/") && method == "DELETE" {
			return map[string]any{"ok": true}, nil
		}
		return map[string]any{"ok": true, "task": map[string]any{"id": "task-share-1"}}, nil
	}

	c := newShareIsolationTestController(t, prov, vault, auth)

	c.mu.Lock()
	if c.shareReleaseOverrides == nil {
		c.shareReleaseOverrides = map[string]colabOneShareReleaseOverride{}
	}
	c.shareReleaseOverrides["ep-share-a"] = colabOneShareReleaseOverride{
		ShareID:     "sharea123456",
		ReleaseMode: "idle",
		IdleMinutes: 30,
	}
	c.data["runtime"] = map[string]any{
		"state":        "ready",
		"id":           "ep-host",
		"gpu":          map[string]any{"name": "NVIDIA A100"},
		"capabilities": []any{"comfyui_workflow_auto_release", "comfyui_share_guard"},
		"comfyui":      map[string]any{"state": "ready", "auto_release": map[string]any{"enabled": false}},
		"tasks":        []any{},
	}
	c.data["comfy_outputs"] = []any{
		map[string]any{"id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "workflow_id": "wf-1", "filename": "host.png"},
	}
	c.instanceStates["ep-share-a"] = &instanceCache{
		Runtime: map[string]any{
			"state":        "ready",
			"id":           "ep-share-a",
			"gpu":          map[string]any{"name": "NVIDIA L4"},
			"drive":        map[string]any{"connected": true},
			"capabilities": []any{"comfyui_workflow_auto_release", "comfyui_share_guard"},
			"comfyui":      map[string]any{"state": "ready", "auto_release": map[string]any{"enabled": false}},
			"tasks":        []any{},
		},
		ComfyOutputs: []any{
			map[string]any{"id": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "workflow_id": "wf-1", "filename": "share.png"},
		},
	}
	c.mu.Unlock()

	ctx := context.Background()

	// 1. share.runtime.snapshot returns ONLY ep-share-a's runtime & outputs.
	rawSnap, err := c.Command(ctx, "share.runtime.snapshot", map[string]any{"_share_endpoint": "ep-share-a"})
	if err != nil {
		t.Fatalf("share.runtime.snapshot failed: %v", err)
	}
	snapMap := asMap(rawSnap)
	if got := asString(asMap(snapMap["runtime"])["id"]); got != "ep-share-a" {
		t.Fatalf("expected share.runtime.snapshot runtime.id=ep-share-a, got %q", got)
	}
	if got := asString(asMap(asMap(snapMap["runtime"])["gpu"])["name"]); got != "NVIDIA L4" {
		t.Fatalf("expected share.runtime.snapshot GPU=NVIDIA L4, got %q", got)
	}
	outputs := asMapSlice(snapMap["comfy_outputs"])
	if len(outputs) != 1 || asString(outputs[0]["id"]) != "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" {
		t.Fatalf("expected isolated share output only, got %#v", outputs)
	}

	// 2. comfyui.auto_release with _share_endpoint routes to ep-share-a and does NOT mutate host auto_release.
	if _, err := c.Command(ctx, "comfyui.auto_release", map[string]any{
		"enabled":         true,
		"_share_endpoint": "ep-share-a",
	}); err != nil {
		t.Fatalf("share comfyui.auto_release failed: %v", err)
	}
	hostAutoRel := asBool(asMap(asMap(asMap(c.Snapshot()["runtime"])["comfyui"])["auto_release"])["enabled"])
	if hostAutoRel {
		t.Fatalf("share auto_release must not mutate host runtime auto_release")
	}

	// 3. comfyui.output.delete with _share_endpoint routes to ep-share-a.
	if _, err := c.Command(ctx, "comfyui.output.delete", map[string]any{
		"id":              "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
		"_share_endpoint": "ep-share-a",
	}); err != nil {
		t.Fatalf("share comfyui.output.delete failed: %v", err)
	}
	rpcMu.Lock()
	shareRPCs := append([]string(nil), routed["ep-share-a"]...)
	hostRPCs := append([]string(nil), routed["ep-host"]...)
	rpcMu.Unlock()
	if len(hostRPCs) != 0 {
		t.Fatalf("expected zero RPCs routed to ep-host, got %#v", hostRPCs)
	}
	if len(shareRPCs) < 2 {
		t.Fatalf("expected auto-release and delete RPCs routed to ep-share-a, got %#v", shareRPCs)
	}

	// 4. Guest releasing ep-share-a leaves ep-host completely alive and untouched.
	if _, err := c.Command(ctx, "runtime.release", map[string]any{
		"endpoint":                 "ep-share-a",
		"_share_skip_force_prompt": true,
	}); err != nil {
		t.Fatalf("share runtime.release failed: %v", err)
	}
	waitShareTestOpIdle(t, c)
	if ep := c.activeEndpoint(); ep != "ep-host" {
		t.Fatalf("expected ep-host to remain active after releasing ep-share-a, got %q", ep)
	}
	if got := asString(asMap(c.Snapshot()["runtime"])["state"]); got != "ready" {
		t.Fatalf("expected host runtime state to remain ready, got %q", got)
	}
	if c.isShareOwnedEndpoint("ep-share-a") {
		t.Fatalf("expected shareReleaseOverrides entry for ep-share-a to be cleared after release")
	}
}

func TestHostCUAutoReleaseSkipsShareOwnedEndpoints(t *testing.T) {
	vault := NewColabOneMemoryVault()
	auth := newMockAuth()
	prov := newMockProvider(vault)
	prov.addManagedSession("ep-share-a", "L4", "STANDARD", false)

	c := newShareIsolationTestController(t, prov, vault, auth)

	c.mu.Lock()
	if c.shareReleaseOverrides == nil {
		c.shareReleaseOverrides = map[string]colabOneShareReleaseOverride{}
	}
	c.shareReleaseOverrides["ep-share-a"] = colabOneShareReleaseOverride{
		ShareID:     "sharea123456",
		ReleaseMode: "idle",
		IdleMinutes: 30,
	}
	c.settings["release_mode"] = "cu_limit"
	c.settings["release_cu_limit"] = 1.0
	c.data["account"] = map[string]any{
		"logged_in": true,
		"balance":   95.0,
		"rate":      2.0,
	}
	c.mu.Unlock()

	// Even when host release_mode is cu_limit, checkCUAutoRelease MUST ignore share-owned endpoints.
	c.checkCUAutoRelease(context.Background(), nowUnixFloat(), c.vaultSessions())

	prov.mu.Lock()
	released := append([]string(nil), prov.releaseCalls...)
	releasedAll := append([][]string(nil), prov.releaseAllCalls...)
	prov.mu.Unlock()
	if len(released) != 0 || len(releasedAll) != 0 {
		t.Fatalf("host CU auto-release must NOT release share-owned endpoints; got release=%v releaseAll=%v", released, releasedAll)
	}
}

func vaultSessionsFrom(v VaultStore) map[string]map[string]any {
	out := map[string]map[string]any{}
	rawIDs, ok := v.Get("runtime_session_ids")
	if !ok {
		return out
	}
	for _, rawID := range asAnySlice(rawIDs) {
		ep := asString(rawID)
		if ep == "" {
			continue
		}
		if rawSess, ok := v.Get("runtime_session:" + ep); ok {
			if m := asMap(rawSess); m != nil {
				out[ep] = m
			}
		}
	}
	return out
}
