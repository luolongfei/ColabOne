package controller

import (
	"context"
	"errors"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestMonitorOnceBackgroundConfigureFailureDoesNotDisconnectAndAppliesBackoff(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-1", "G4", "STANDARD", true)
	h.provider.addManagedSession("ep-2", "L4", "STANDARD", false)

	now := nowUnixFloat()
	h.ctrl.mu.Lock()
	h.ctrl.lastAuth = now
	h.ctrl.lastHeartbeat = now
	h.ctrl.lastConfig = 0
	expectedRev := h.ctrl.expectedServiceRev
	h.ctrl.data["runtime"] = map[string]any{
		"state":            "ready",
		"id":               "ep-1",
		"protocol":         7,
		"service_revision": expectedRev,
		"capabilities":     []any{"idle_release_modes"},
		"release_mode":     "never",
	}
	h.ctrl.instanceStates["ep-2"] = &instanceCache{
		Runtime: map[string]any{
			"state":            "ready",
			"id":               "ep-2",
			"protocol":         7,
			"service_revision": expectedRev,
			"capabilities":     []any{"idle_release_modes"},
			"release_mode":     "never",
		},
		LastHeartbeat: now,
		LastConfig:    0,
	}
	h.ctrl.mu.Unlock()

	var cfgCallsMu sync.Mutex
	cfgCalls := map[string]int{}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		ep := opts.Endpoint
		if ep == "" {
			ep = "ep-1"
		}
		if path == "configure" {
			cfgCallsMu.Lock()
			cfgCalls[ep]++
			cfgCallsMu.Unlock()
			return nil, errors.New("configure timed out under disk load")
		}
		if path == "snapshot" {
			return map[string]any{
				"runtime": map[string]any{
					"state":            "ready",
					"id":               ep,
					"protocol":         7,
					"service_revision": expectedRev,
					"capabilities":     []any{"idle_release_modes"},
					"release_mode":     "never",
					"tasks":            []any{},
				},
				"models": []any{},
			}, nil
		}
		return map[string]any{"ok": true}, nil
	}

	// Run 5 monitor cycles while background configure keeps failing and snapshot keeps succeeding.
	for i := 0; i < 5; i++ {
		h.ctrl.MonitorOnce(context.Background())
	}

	snap := h.ctrl.Snapshot()
	if got := asString(asMap(snap["runtime"])["state"]); got != "ready" {
		t.Fatalf("background configure failure must not mark active GPU disconnected, got %q", got)
	}
	h.ctrl.mu.Lock()
	ep2State := asString(h.ctrl.instanceStates["ep-2"].Runtime["state"])
	h.ctrl.mu.Unlock()
	if ep2State != "ready" {
		t.Fatalf("background configure failure must not mark secondary GPU disconnected, got %q", ep2State)
	}

	// Backoff must prevent hammering configure on every single monitor tick.
	cfgCallsMu.Lock()
	ep1Cfg := cfgCalls["ep-1"]
	ep2Cfg := cfgCalls["ep-2"]
	cfgCallsMu.Unlock()
	if ep1Cfg != 1 || ep2Cfg != 1 {
		t.Fatalf("expected background configure backoff (1 call each across 5 immediate ticks), got ep-1=%d ep-2=%d", ep1Cfg, ep2Cfg)
	}

	// Explicit user settings save clears config backoff so next tick retries immediately.
	h.ctrl.mu.Lock()
	h.ctrl.clearAllConfigBackoffsLocked()
	h.ctrl.mu.Unlock()
	h.ctrl.MonitorOnce(context.Background())

	cfgCallsMu.Lock()
	ep1CfgAfter := cfgCalls["ep-1"]
	ep2CfgAfter := cfgCalls["ep-2"]
	cfgCallsMu.Unlock()
	if ep1CfgAfter != 2 || ep2CfgAfter != 2 {
		t.Fatalf("expected cleared config backoff to allow immediate retry, got ep-1=%d ep-2=%d", ep1CfgAfter, ep2CfgAfter)
	}
}

func TestMonitorOnceLivenessHysteresisImmediateRecoveryAndReconnectCommand(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-resilient", "G4", "STANDARD", true)

	now := nowUnixFloat()
	expectedRev := h.ctrl.expectedServiceRev
	h.ctrl.mu.Lock()
	h.ctrl.lastAuth = now
	h.ctrl.lastHeartbeat = now
	h.ctrl.lastConfig = now
	h.ctrl.data["runtime"] = map[string]any{
		"state":            "ready",
		"id":               "ep-resilient",
		"protocol":         7,
		"service_revision": expectedRev,
		"gpu":              map[string]any{"name": "NVIDIA RTX PRO 6000"},
		"location":         map[string]any{"country": "US", "region": "Ohio"},
		"release_mode":     "never",
		"tasks":            []any{},
	}
	h.ctrl.mu.Unlock()

	var failHB atomic.Bool
	var failSnap atomic.Bool
	var snapAttempts atomic.Int32
	var hbAttempts atomic.Int32

	h.provider.heartbeatFn = func(ctx context.Context, endpoint string) error {
		hbAttempts.Add(1)
		if failHB.Load() {
			return errors.New("transient transport blip")
		}
		return nil
	}
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if path == "snapshot" {
			n := snapAttempts.Add(1)
			if failSnap.Load() && (failHB.Load() || n == 1) {
				return nil, errors.New("snapshot dropped")
			}
			return map[string]any{
				"runtime": map[string]any{
					"state":            "ready",
					"id":               "ep-resilient",
					"protocol":         7,
					"service_revision": expectedRev,
					"gpu":              map[string]any{"name": "NVIDIA RTX PRO 6000"},
					"location":         map[string]any{"country": "US", "region": "Ohio"},
					"release_mode":     "never",
					"tasks":            []any{},
				},
				"models": []any{},
			}, nil
		}
		return map[string]any{"ok": true}, nil
	}

	// 1) Snapshot fails once between heartbeats, Heartbeat reconciles & succeeds -> immediate snapshot retry recovers in-place!
	failSnap.Store(true)
	failHB.Store(false)
	h.ctrl.MonitorOnce(context.Background())
	if st := asString(asMap(h.ctrl.Snapshot()["runtime"])["state"]); st != "ready" {
		t.Fatalf("expected immediate recovery after Heartbeat healed channel, got state=%q", st)
	}
	if hbAttempts.Load() != 1 || snapAttempts.Load() != 2 {
		t.Fatalf("expected 1 reconcile heartbeat + 2 snapshot attempts (fail then retry), got hb=%d snap=%d", hbAttempts.Load(), snapAttempts.Load())
	}

	// 2) Two transient failures stay "ready" (no false disconnect), and effectiveMonitorWait speeds up to 1s.
	failHB.Store(true)
	failSnap.Store(true)
	h.ctrl.mu.Lock()
	h.ctrl.monitorInterval = 2 * time.Second
	h.ctrl.mu.Unlock()
	for i := 1; i < colabOneMonitorDisconnectThreshold; i++ {
		h.ctrl.mu.Lock()
		h.ctrl.lastHeartbeat = 0
		h.ctrl.mu.Unlock()
		h.ctrl.MonitorOnce(context.Background())
		if st := asString(asMap(h.ctrl.Snapshot()["runtime"])["state"]); st != "ready" {
			t.Fatalf("transient failure #%d prematurely marked disconnected: state=%q", i, st)
		}
		if wait := h.ctrl.effectiveMonitorWait(); wait != 1*time.Second {
			t.Fatalf("expected fast 1s recovery probe during grace period, got %v", wait)
		}
	}

	// 3) Third consecutive failure transitions to disconnected with reconnecting=true, preserved metadata, and no tasks key.
	h.ctrl.mu.Lock()
	h.ctrl.lastHeartbeat = 0
	h.ctrl.mu.Unlock()
	h.ctrl.MonitorOnce(context.Background())
	rt := asMap(h.ctrl.Snapshot()["runtime"])
	if asString(rt["state"]) != "disconnected" {
		t.Fatalf("expected disconnected after %d consecutive failures, got %q", colabOneMonitorDisconnectThreshold, asString(rt["state"]))
	}
	if !asBool(rt["reconnecting"]) {
		t.Fatalf("expected reconnecting=true on synthetic disconnected runtime, got %#v", rt)
	}
	if asString(asMap(rt["location"])["country"]) != "US" {
		t.Fatalf("expected location preserved on synthetic disconnected runtime, got %#v", rt["location"])
	}
	if _, hasTasks := rt["tasks"]; hasTasks {
		t.Fatalf("synthetic disconnected runtime must omit tasks key so task notifications stay intact")
	}

	// 3b) A 4th consecutive failure while already disconnected advances ConsecutiveFailures cleanly without losing state.
	h.ctrl.mu.Lock()
	h.ctrl.lastHeartbeat = 0
	h.ctrl.mu.Unlock()
	h.ctrl.MonitorOnce(context.Background())
	h.ctrl.mu.Lock()
	failsAfter4 := h.ctrl.monitorHealth["ep-resilient"].ConsecutiveFailures
	h.ctrl.mu.Unlock()
	if failsAfter4 != colabOneMonitorDisconnectThreshold+1 {
		t.Fatalf("expected ConsecutiveFailures=%d after 4th failure, got %d", colabOneMonitorDisconnectThreshold+1, failsAfter4)
	}

	// 4) runtime.reconnect clears backoff, resets lastHeartbeat, wakes monitorWake, and logs reconnect attempt.
	h.ctrl.mu.Lock()
	h.ctrl.lastHeartbeat = nowUnixFloat()
	h.ctrl.monitorHealth["ep-resilient"].ConsecutiveFailures = 12
	h.ctrl.monitorWake.Clear()
	h.ctrl.mu.Unlock()

	res, err := h.ctrl.Command(context.Background(), "runtime.reconnect", nil)
	if err != nil || !asBool(asMap(res)["ok"]) {
		t.Fatalf("runtime.reconnect failed: err=%v res=%#v", err, res)
	}
	h.ctrl.mu.Lock()
	hbAfter := h.ctrl.lastHeartbeat
	failsAfter := h.ctrl.monitorHealth["ep-resilient"].ConsecutiveFailures
	h.ctrl.mu.Unlock()
	if hbAfter != 0 || failsAfter != colabOneMonitorDisconnectThreshold {
		t.Fatalf("runtime.reconnect did not reset heartbeat/backoff: lastHB=%v fails=%d", hbAfter, failsAfter)
	}
	if !h.ctrl.monitorWake.IsSet() {
		t.Fatal("runtime.reconnect did not wake monitorWake")
	}

	// 5) Once connectivity returns, MonitorOnce recovers cleanly back to ready and resets failure counters.
	failHB.Store(false)
	failSnap.Store(false)
	h.ctrl.MonitorOnce(context.Background())
	if st := asString(asMap(h.ctrl.Snapshot()["runtime"])["state"]); st != "ready" {
		t.Fatalf("expected recovery back to ready, got %q", st)
	}
	h.ctrl.mu.Lock()
	remainingFails := h.ctrl.monitorHealth["ep-resilient"].ConsecutiveFailures
	h.ctrl.mu.Unlock()
	if remainingFails != 0 {
		t.Fatalf("expected failure counter reset to 0 after recovery, got %d", remainingFails)
	}
}

func TestSendActivitySkipsDisabledIdleModesAndBackoffsFailures(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-act", "G4", "STANDARD", true)

	var actCalls atomic.Int32
	var seenTimeout time.Duration
	var failAct atomic.Bool
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if path == "activity" {
			actCalls.Add(1)
			seenTimeout = opts.Timeout
			if failAct.Load() {
				return nil, errors.New("temporary activity error")
			}
		}
		return map[string]any{"ok": true}, nil
	}

	// 1) local release_mode="never" while remote still reports "idle" -> MUST still send activity
	//    so remote idle countdown cannot fire before configureRemote applies the new policy.
	h.ctrl.mu.Lock()
	h.ctrl.settings["release_mode"] = COLABONE_RELEASE_MODE_NEVER
	h.ctrl.data["runtime"] = map[string]any{
		"state":        "ready",
		"id":           "ep-act",
		"protocol":     7,
		"release_mode": COLABONE_RELEASE_MODE_IDLE,
		"capabilities": []any{"idle_release_modes"},
	}
	h.ctrl.pendingTouch = true
	h.ctrl.mu.Unlock()

	h.ctrl.SendActivity(context.Background())
	if actCalls.Load() != 1 {
		t.Fatalf("expected 1 activity call while remote release_mode is still idle, got %d", actCalls.Load())
	}

	// 2) local release_mode="never" AND remote confirmed "never" + idle_release_modes -> skips activity RPC completely.
	h.ctrl.mu.Lock()
	h.ctrl.data["runtime"] = map[string]any{
		"state":        "ready",
		"id":           "ep-act",
		"protocol":     7,
		"release_mode": COLABONE_RELEASE_MODE_NEVER,
		"capabilities": []any{"idle_release_modes"},
	}
	h.ctrl.pendingTouch = true
	h.ctrl.lastTouch = 0
	h.ctrl.lastTouchAttempt = 0
	h.ctrl.mu.Unlock()

	h.ctrl.SendActivity(context.Background())
	if actCalls.Load() != 1 {
		t.Fatalf("expected activity RPC skipped once remote confirmed release_mode=never, got %d total calls", actCalls.Load())
	}

	// 3) release_mode="idle" -> sends bounded 10s activity RPC, and backs off on failure.
	failAct.Store(true)
	h.ctrl.mu.Lock()
	h.ctrl.settings["release_mode"] = COLABONE_RELEASE_MODE_IDLE
	h.ctrl.data["runtime"] = map[string]any{
		"state":        "ready",
		"id":           "ep-act",
		"protocol":     7,
		"release_mode": COLABONE_RELEASE_MODE_IDLE,
		"capabilities": []any{"idle_release_modes"},
	}
	h.ctrl.pendingTouch = true
	h.ctrl.lastTouch = 0
	h.ctrl.lastTouchAttempt = 0
	h.ctrl.mu.Unlock()

	h.ctrl.SendActivity(context.Background())
	h.ctrl.SendActivity(context.Background()) // must be throttled by error backoff!
	if actCalls.Load() != 2 {
		t.Fatalf("expected 2 total activity calls (2nd failing call throttled by error backoff), got %d", actCalls.Load())
	}
	if seenTimeout != colabOneActivityTimeout {
		t.Fatalf("expected bounded activity timeout %v, got %v", colabOneActivityTimeout, seenTimeout)
	}

	// Verify log entry from runtime.reconnect helper stays clean (no forbidden right-arrow glyphs).
	logs := h.ctrl.activity.Snapshot()
	for _, entry := range logs {
		if strings.ContainsRune(entry.Message, '\u2192') {
			t.Fatalf("unexpected arrow glyph in activity log: %q", entry.Message)
		}
	}
}

func TestMonitorEffectiveWaitBackoffAndSecondaryFastTaskPreservation(t *testing.T) {
	h := newTestHarness(t, false)

	// 1) Even when monitorInterval == 0 (defaults to 2s), sustained disconnect backs off to 5s / 10s.
	h.ctrl.mu.Lock()
	h.ctrl.monitorInterval = 0
	h.ctrl.data["runtime"] = map[string]any{
		"state":        "disconnected",
		"id":           "ep-down",
		"reconnecting": true,
	}
	h.ctrl.monitorHealth["ep-down"] = &colabOneEndpointHealth{ConsecutiveFailures: 6}
	h.ctrl.mu.Unlock()
	if got := h.ctrl.effectiveMonitorWait(); got != 5*time.Second {
		t.Fatalf("expected 5s backoff for >5 failures with default 2s interval, got %v", got)
	}

	h.ctrl.mu.Lock()
	h.ctrl.monitorHealth["ep-down"].ConsecutiveFailures = 11
	h.ctrl.mu.Unlock()
	if got := h.ctrl.effectiveMonitorWait(); got != 10*time.Second {
		t.Fatalf("expected 10s backoff for >10 failures with default 2s interval, got %v", got)
	}

	// 2) Stale/stopped monitorHealth entries must NOT pin wait to 1s.
	h.ctrl.mu.Lock()
	h.ctrl.monitorHealth["ep-ghost"] = &colabOneEndpointHealth{ConsecutiveFailures: 1}
	h.ctrl.mu.Unlock()
	if got := h.ctrl.effectiveMonitorWait(); got != 10*time.Second {
		t.Fatalf("stale monitorHealth entry must not force 1s transient retry, got %v", got)
	}

	// 3) Healthy secondary instance running a fast download must NOT be starved by active disconnect backoff.
	h.ctrl.mu.Lock()
	delete(h.ctrl.monitorHealth, "ep-ghost")
	h.ctrl.instanceStates["ep-sec"] = &instanceCache{
		Runtime: map[string]any{
			"state": "ready",
			"id":    "ep-sec",
			"tasks": []any{
				map[string]any{"id": "dl-1", "kind": "download", "state": "running"},
			},
		},
	}
	h.ctrl.mu.Unlock()
	if got := h.ctrl.effectiveMonitorWait(); got != 800*time.Millisecond {
		t.Fatalf("active disconnect backoff must not starve secondary fast download polling, got %v", got)
	}

	// 4) runtime.reconnect resets disconnected secondary instances' LastHeartbeat as well.
	h.ctrl.mu.Lock()
	h.ctrl.instanceStates["ep-sec-down"] = &instanceCache{
		Runtime:       map[string]any{"state": "disconnected", "id": "ep-sec-down"},
		LastHeartbeat: nowUnixFloat(),
	}
	h.ctrl.mu.Unlock()
	if _, err := h.ctrl.Command(context.Background(), "runtime.reconnect", nil); err != nil {
		t.Fatalf("runtime.reconnect failed: %v", err)
	}
	h.ctrl.mu.Lock()
	secHB := h.ctrl.instanceStates["ep-sec-down"].LastHeartbeat
	h.ctrl.mu.Unlock()
	if secHB != 0 {
		t.Fatalf("expected runtime.reconnect to reset disconnected secondary LastHeartbeat, got %v", secHB)
	}
}

func TestMonitorWakeDuringMonitorOnceIsNotSwallowed(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-wake", "G4", "STANDARD", true)
	now := nowUnixFloat()
	h.ctrl.mu.Lock()
	h.ctrl.monitorInterval = 10 * time.Second
	h.ctrl.lastAuth = now
	h.ctrl.lastHeartbeat = now
	h.ctrl.lastConfig = now
	expectedRev := h.ctrl.expectedServiceRev
	h.ctrl.mu.Unlock()

	var calls atomic.Int32
	secondStarted := make(chan struct{})
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if path == "snapshot" {
			n := calls.Add(1)
			if n == 1 {
				// Signal wake WHILE the first MonitorOnce is still executing!
				h.ctrl.monitorWake.Set()
			} else if n == 2 {
				select {
				case <-secondStarted:
				default:
					close(secondStarted)
				}
			}
			return map[string]any{
				"runtime": map[string]any{
					"state":            "ready",
					"id":               "ep-wake",
					"protocol":         7,
					"service_revision": expectedRev,
					"tasks":            []any{},
				},
				"models": []any{},
			}, nil
		}
		return map[string]any{"ok": true}, nil
	}

	done := make(chan struct{})
	go func() {
		defer close(done)
		h.ctrl.runMonitorLoop()
	}()
	defer func() {
		h.ctrl.stop.Set()
		<-done
	}()

	select {
	case <-secondStarted:
		// Second MonitorOnce ran immediately without waiting the 10s monitorInterval!
	case <-time.After(2 * time.Second):
		t.Fatalf("monitorWake set during MonitorOnce was swallowed (only %d calls)", calls.Load())
	}

	// Verify Release cleans up monitorHealth for the released endpoint.
	h.ctrl.stop.Set()
	<-done
	h.ctrl.mu.Lock()
	h.ctrl.monitorHealth["ep-wake"] = &colabOneEndpointHealth{ConsecutiveFailures: 2}
	h.ctrl.mu.Unlock()
	if err := h.ctrl.Release(context.Background(), true, "ep-wake"); err != nil {
		t.Fatalf("force Release failed: %v", err)
	}
	h.ctrl.mu.Lock()
	_, stillTracked := h.ctrl.monitorHealth["ep-wake"]
	h.ctrl.mu.Unlock()
	if stillTracked {
		t.Fatal("expected Release to delete monitorHealth entry for released endpoint")
	}
}
