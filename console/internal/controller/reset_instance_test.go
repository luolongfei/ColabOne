package controller

import (
	"context"
	"strings"
	"testing"
)

func TestResetInstancePreviewAndExecute(t *testing.T) {
	h := newTestHarness(t, false)
	epMain := "m-s-reset-main"
	epShare := "m-s-reset-share"

	_ = h.vault.Set("runtime_sessions", map[string]any{
		epMain: map[string]any{
			"endpoint":    epMain,
			"accelerator": "A100",
			"token":       "tok-main",
		},
		epShare: map[string]any{
			"endpoint":    epShare,
			"accelerator": "H100",
			"token":       "tok-share",
		},
	})
	_ = h.vault.Set("active_endpoint", epMain)
	_ = h.vault.Set("remotes", map[string]any{
		epMain:  map[string]any{"endpoint": epMain, "gpu": "A100"},
		epShare: map[string]any{"endpoint": epShare, "gpu": "H100"},
	})
	h.ctrl.mu.Lock()
	if h.ctrl.shareReleaseOverrides == nil {
		h.ctrl.shareReleaseOverrides = make(map[string]colabOneShareReleaseOverride)
	}
	h.ctrl.shareReleaseOverrides[epShare] = colabOneShareReleaseOverride{
		ShareID:         "share_demo_01",
		ShareStartToken: "tok-share-start",
		ReleaseMode:     COLABONE_RELEASE_MODE_IDLE,
		IdleMinutes:     30,
	}
	if h.ctrl.autoStartAPIHandled == nil {
		h.ctrl.autoStartAPIHandled = make(map[string]bool)
	}
	h.ctrl.autoStartAPIHandled[epMain+":loaded:qwen"] = true
	if h.ctrl.notifiedTasks == nil {
		h.ctrl.notifiedTasks = make(map[string]bool)
	}
	h.ctrl.notifiedTasks[epMain+":task123:completed"] = true
	h.ctrl.notifiedTasks[epShare+":task999:completed"] = true
	if h.ctrl.autoReleaseTasks == nil {
		h.ctrl.autoReleaseTasks = make(map[string]autoReleaseTaskSnapshot)
	}
	h.ctrl.autoReleaseTasks[epMain] = autoReleaseTaskSnapshot{
		task: map[string]any{"id": "task123"},
	}
	h.ctrl.mu.Unlock()

	var resetKeepOutputsSeen []bool
	var resetEndpointsSeen []string
	var snapshotRefreshes int

	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		switch {
		case method == "GET" && path == "reset/preview":
			return map[string]any{
				"runtime_id":             firstNonEmpty(opts.Endpoint, epMain),
				"gpu":                    map[string]any{"name": "NVIDIA A100", "total_mib": 81920, "used_mib": 40960},
				"loaded_model":           "qwen",
				"loaded_model_name":      "Qwen",
				"active_engine":          "llama",
				"reclaimable_disk_bytes": int64(50 * 1024 * 1024 * 1024),
				"outputs_count":          3,
				"outputs_bytes":          int64(15 * 1024 * 1024),
				"unsaved_outputs_count":  2,
				"unsaved_outputs_bytes":  int64(10 * 1024 * 1024),
				"drive_connected":        true,
			}, nil
		case method == "POST" && path == "reset":
			m := asMap(body)
			resetKeepOutputsSeen = append(resetKeepOutputsSeen, asBool(m["keep_outputs"]))
			resetEndpointsSeen = append(resetEndpointsSeen, opts.Endpoint)
			cleared := 3
			if asBool(m["keep_outputs"]) {
				cleared = 0
			}
			return map[string]any{
				"ok":                    true,
				"runtime_id":            firstNonEmpty(opts.Endpoint, epMain),
				"keep_outputs":          asBool(m["keep_outputs"]),
				"cleared_outputs_count": cleared,
				"vram_before_mib":       40960,
				"vram_after_mib":        0,
				"vram_freed_mib":        40960,
				"disk_freed_bytes":      int64(50 * 1024 * 1024 * 1024),
				"cleaned_categories":    []any{"llm_models", "llm_engines"},
				"warnings":              []any{},
			}, nil
		case method == "GET" && path == "snapshot":
			snapshotRefreshes++
			return map[string]any{
				"runtime": map[string]any{
					"id":           firstNonEmpty(opts.Endpoint, epMain),
					"state":        "ready",
					"capabilities": []any{"runtime_reset"},
					"loaded_model": nil,
					"gpu":          map[string]any{"name": "NVIDIA A100", "total_mib": 81920, "used_mib": 0},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	// 1. Active instance preview
	rawPrev, err := h.ctrl.Command(context.Background(), "runtime.reset.preview", map[string]any{})
	if err != nil {
		t.Fatalf("runtime.reset.preview failed: %v", err)
	}
	prev := asMap(rawPrev)
	if asString(prev["endpoint"]) != epMain || !asBool(prev["active"]) {
		t.Fatalf("unexpected active preview metadata: %#v", prev)
	}
	if asString(prev["accelerator"]) != "A100" {
		t.Fatalf("expected accelerator A100, got %#v", prev["accelerator"])
	}
	if asString(prev["share_id"]) != "" {
		t.Fatalf("active host instance must not report share_id, got %#v", prev["share_id"])
	}

	// 2. Non-active share-dedicated instance preview includes share_id
	rawSharePrev, err := h.ctrl.Command(context.Background(), "runtime.reset.preview", map[string]any{
		"endpoint": epShare,
	})
	if err != nil {
		t.Fatalf("share preview failed: %v", err)
	}
	sharePrev := asMap(rawSharePrev)
	if asString(sharePrev["endpoint"]) != epShare || asBool(sharePrev["active"]) {
		t.Fatalf("unexpected non-active share preview: %#v", sharePrev)
	}
	if asString(sharePrev["share_id"]) != "share_demo_01" {
		t.Fatalf("expected share_id share_demo_01, got %#v", sharePrev["share_id"])
	}

	// 3. Default reset clears outputs (keep_outputs=false), updates last_reset, clears autoStartAPIHandled, refreshes snapshot
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset", map[string]any{}); err != nil {
		t.Fatalf("runtime.reset failed: %v", err)
	}
	waitIdle(t, h.ctrl)

	if len(resetKeepOutputsSeen) != 1 || resetKeepOutputsSeen[0] != false {
		t.Fatalf("expected keep_outputs=false on default reset, got %#v", resetKeepOutputsSeen)
	}
	if snapshotRefreshes < 1 {
		t.Fatalf("expected remote snapshot refresh after reset")
	}
	snap := h.ctrl.Snapshot()
	lastReset := asMap(snap["last_reset"])
	if lastReset == nil || asString(lastReset["endpoint"]) != epMain {
		t.Fatalf("expected last_reset recorded for %s, got %#v", epMain, lastReset)
	}
	if got, _ := asInt(lastReset["vram_freed_mib"]); got != 40960 {
		t.Fatalf("expected vram_freed_mib=40960, got %#v", lastReset["vram_freed_mib"])
	}
	if got, _ := asInt(lastReset["cleared_outputs_count"]); got != 3 {
		t.Fatalf("expected cleared_outputs_count=3, got %#v", lastReset["cleared_outputs_count"])
	}

	h.ctrl.mu.Lock()
	_, stillHandled := h.ctrl.autoStartAPIHandled[epMain+":loaded:qwen"]
	_, mainNotified := h.ctrl.notifiedTasks[epMain+":task123:completed"]
	_, shareNotified := h.ctrl.notifiedTasks[epShare+":task999:completed"]
	_, mainAutoRelease := h.ctrl.autoReleaseTasks[epMain]
	h.ctrl.mu.Unlock()
	if stillHandled {
		t.Fatalf("expected autoStartAPIHandled cleared for %s after reset", epMain)
	}
	if mainNotified || mainAutoRelease {
		t.Fatalf("expected notifiedTasks and autoReleaseTasks pruned for %s after reset", epMain)
	}
	if !shareNotified {
		t.Fatalf("resetting %s must not prune notifiedTasks belonging to %s", epMain, epShare)
	}

	// 4. Explicit non-active reset with keep_outputs=true routes to explicit endpoint
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset", map[string]any{
		"endpoint":     epShare,
		"keep_outputs": true,
	}); err != nil {
		t.Fatalf("runtime.reset explicit share endpoint failed: %v", err)
	}
	waitIdle(t, h.ctrl)
	if len(resetKeepOutputsSeen) != 2 || resetKeepOutputsSeen[1] != true {
		t.Fatalf("expected keep_outputs=true on second reset, got %#v", resetKeepOutputsSeen)
	}
	if resetEndpointsSeen[1] != epShare {
		t.Fatalf("expected explicit rpc endpoint %s, got %q", epShare, resetEndpointsSeen[1])
	}
}

func TestResetInstanceLegacyRemoteAndUnmanagedGuards(t *testing.T) {
	h := newTestHarness(t, false)
	ep := "m-s-reset-legacy"
	_ = h.vault.Set("runtime_sessions", map[string]any{
		ep: map[string]any{"endpoint": ep, "token": "tok"},
	})
	_ = h.vault.Set("active_endpoint", ep)

	// Unmanaged endpoint rejected cleanly.
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset.preview", map[string]any{
		"endpoint": "m-s-unknown",
	}); err == nil || !strings.Contains(err.Error(), "未由当前客户端托管") {
		t.Fatalf("expected unmanaged endpoint error, got %v", err)
	}

	// Legacy remote advertising capabilities without runtime_reset returns hot-upgrade hint.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"id":           ep,
			"state":        "ready",
			"capabilities": []any{"comfyui", "public_api"},
		},
	})
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset.preview", map[string]any{}); err == nil || !strings.Contains(err.Error(), "立即热更新") {
		t.Fatalf("expected hot-upgrade hint for legacy remote preview, got %v", err)
	}
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset", map[string]any{}); err == nil || !strings.Contains(err.Error(), "立即热更新") {
		t.Fatalf("expected hot-upgrade hint for legacy remote reset, got %v", err)
	}

	// Legacy remote returning HTTP 404 when capabilities were unknown also maps to hot-upgrade hint.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"id":    ep,
			"state": "ready",
		},
	})
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		return nil, &ColabOneHTTPError{StatusCode: 404, Message: "Not Found"}
	}
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset.preview", map[string]any{}); err == nil || !strings.Contains(err.Error(), "立即热更新") {
		t.Fatalf("expected hot-upgrade hint on 404 preview, got %v", err)
	}
}

func TestResetInstanceEmptySessionsRejectsExplicitUnmanagedAndPreservesLastReset(t *testing.T) {
	h := newTestHarness(t, false)
	readyEP := "m-s-ready-only"
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"id":           readyEP,
			"state":        "ready",
			"capabilities": []any{"runtime_reset"},
		},
	})

	// When runtime_sessions is empty, an explicit non-matching endpoint must still be rejected.
	if _, err := h.ctrl.Command(context.Background(), "runtime.reset.preview", map[string]any{
		"endpoint": "m-s-rogue-endpoint",
	}); err == nil || !strings.Contains(err.Error(), "未由当前客户端托管") {
		t.Fatalf("expected unmanaged endpoint rejection when sessions empty, got %v", err)
	}

	var callOrder []string
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		callOrder = append(callOrder, method+" "+path)
		switch {
		case method == "POST" && path == "reset":
			return map[string]any{
				"ok":                    true,
				"runtime_id":            readyEP,
				"keep_outputs":          false,
				"cleared_outputs_count": 1,
				"vram_before_mib":       16384,
				"vram_after_mib":        0,
				"vram_freed_mib":        16384,
				"disk_freed_bytes":      int64(8 * 1024 * 1024 * 1024),
				"cleaned_categories":    []any{"llm_models"},
				"warnings":              []any{},
			}, nil
		case method == "GET" && path == "snapshot":
			// During RefreshRemote, last_reset must not be set prematurely yet.
			if got := asMap(h.ctrl.Snapshot()["last_reset"]); got != nil {
				t.Errorf("last_reset should only be published after RefreshRemote completes, got %#v", got)
			}
			return map[string]any{
				"runtime": map[string]any{
					"id":           readyEP,
					"state":        "ready",
					"capabilities": []any{"runtime_reset"},
					"loaded_model": nil,
					"gpu":          map[string]any{"name": "Tesla T4", "total_mib": 15360, "used_mib": 0},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	if _, err := h.ctrl.Command(context.Background(), "runtime.reset", map[string]any{
		"endpoint": readyEP,
	}); err != nil {
		t.Fatalf("runtime.reset for ready runtime failed: %v", err)
	}
	waitIdle(t, h.ctrl)

	snapAfterReset := h.ctrl.Snapshot()
	resetRec := asMap(snapAfterReset["last_reset"])
	if resetRec == nil || asString(resetRec["id"]) == "" {
		t.Fatalf("expected last_reset after reset, got %#v", resetRec)
	}
	resetID := asString(resetRec["id"])

	// Subsequent unrelated async operations must NOT wipe last_reset.
	if _, err := h.ctrl.asyncOperation("其他异步操作", func() error { return nil }, nil, nil); err != nil {
		t.Fatalf("unrelated asyncOperation failed: %v", err)
	}
	waitIdle(t, h.ctrl)

	snapLater := h.ctrl.Snapshot()
	if got := asMap(snapLater["last_reset"]); got == nil || asString(got["id"]) != resetID {
		t.Fatalf("expected last_reset %q to survive unrelated async operation, got %#v", resetID, got)
	}
	if len(callOrder) < 2 || callOrder[0] != "POST reset" || callOrder[1] != "GET snapshot" {
		t.Fatalf("expected POST reset followed by GET snapshot, got %#v", callOrder)
	}
}
