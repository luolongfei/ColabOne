package controller

import (
	"context"
	"errors"
	"math"
	"strings"
	"testing"
)

func TestShareRateAllocationUsesRealProviderAssignmentShape(t *testing.T) {
	// DescribeAssignment exposes identity/hardware, not per-instance billing.
	account := map[string]any{"rate": 12.0, "assignments": 4, "instances": []map[string]any{
		{"id": "ep-a", "managed": true, "active": true, "accelerator": "T4", "variant": "GPU", "shape": "STANDARD"},
		{"id": "ep-b", "managed": true, "active": false, "accelerator": "A100", "variant": "GPU", "shape": "STANDARD"},
		{"id": "ep-external", "managed": false, "active": false, "accelerator": "T4", "variant": "GPU", "shape": "STANDARD"},
	}}
	rates, estimated, count := colabOneShareRuntimeRates(account, map[string]map[string]any{"ep-a": {}, "ep-b": {}})
	if count != 4 || rates["ep-a"] != 3 || rates["ep-b"] != 3 || !estimated["ep-a"] || !estimated["ep-b"] {
		t.Fatalf("aggregate billing was lost or external cost attributed to shares: %#v %#v count=%d", rates, estimated, count)
	}
}

func colabOneShareBudgetRequest(limit, remaining, rate float64, version int64) map[string]any {
	return map[string]any{"_share_cu_limit": limit, "_share_cu_remaining": remaining, "_share_total_rate": rate, "_share_quota_version": version}
}

func TestShareAllocationDeadlineSurvivesColdBootAndControllerRateLag(t *testing.T) {
	c, provider, vault := newLiveStudioTestController(t, nil)
	if err := c.acceptPendingShareStart(testShareIDA, strings.Repeat("a", 32), "never", 30, colabOneShareBudgetRequest(10, 10, 0, 1)); err != nil {
		t.Fatal(err)
	}
	deadline, err := c.armShareAllocationDeadline("ep-share", 10)
	if err != nil {
		t.Fatal(err)
	}
	colabOneSetShareTestSessions(t, vault, "ep-share")
	c.mu.Lock()
	policy := c.shareReleaseOverrides["ep-share"]
	// A cold boot can outlast the legacy 60-second bootstrap. The freshly
	// observed provider rate remains authoritative despite controller lag.
	c.advanceShareDeadlineLocked(&policy, policy.AllocatedAt+180)
	if policy.Deadline != deadline {
		t.Fatalf("cold boot reset quota deadline: %f != %f", policy.Deadline, deadline)
	}
	c.data["runtime"] = map[string]any{"id": "ep-share", "state": "ready", "capabilities": []string{"idle_release_modes"}}
	c.lastAuth = 0
	c.mu.Unlock()
	if err := c.ConfigureRemote(context.Background(), "ep-share"); err != nil {
		t.Fatal(err)
	}
	provider.mu.Lock()
	defer provider.mu.Unlock()
	for _, call := range provider.rpcCalls {
		if call.Path == "configure" {
			got, _ := asFloat(asMap(call.Body)["deadline"])
			if got != deadline || got < nowUnixFloat()+3000 {
				t.Fatalf("initial configure discarded allocation deadline: %#v", call.Body)
			}
			return
		}
	}
	t.Fatal("missing configure request")
}

func TestShareNewAllocationRejectsUnknownRateAndInsufficientQuota(t *testing.T) {
	for _, tc := range []struct {
		name            string
		rate, remaining float64
	}{
		{"unknown-rate", 0, 10}, {"invalid-rate", math.NaN(), 10}, {"insufficient-budget", 10, 0.001},
	} {
		t.Run(tc.name, func(t *testing.T) {
			c, _, _ := newLiveStudioTestController(t, nil)
			if err := c.acceptPendingShareStart(testShareIDA, strings.Repeat("b", 32), "idle", 30, colabOneShareBudgetRequest(10, tc.remaining, 0, 1)); err != nil {
				t.Fatal(err)
			}
			if _, err := c.armShareAllocationDeadline("ep-share", tc.rate); err == nil {
				t.Fatal("unsafe allocation was allowed to boot")
			}
		})
	}
}

func TestShareQuotaDeadlineOnlyExtendsAfterExplicitBudgetVersion(t *testing.T) {
	c, _, _ := newLiveStudioTestController(t, nil)
	policy := colabOneShareReleaseOverride{ShareID: testShareIDA, QuotaKnown: true, CULimit: 10, CURemaining: 5, TotalRate: 10, QuotaVersion: 1, Deadline: 2000, DeadlineCalibrated: true}
	for _, now := range []float64{1000, 1500, 2100} {
		c.advanceShareDeadlineLocked(&policy, now)
		if policy.Deadline != 2000 {
			t.Fatalf("refresh extended/shrank an unchanged valid rate deadline: %#v", policy)
		}
	}
	if err := colabOneUpdateShareQuota(&policy, map[string]any{"cu_limit": 20, "cu_remaining": 15, "share_total_rate": 10, "quota_version": 2}, false); err != nil {
		t.Fatal(err)
	}
	c.advanceShareDeadlineLocked(&policy, 2100)
	if policy.Deadline != 7500 {
		t.Fatalf("explicit increase failed to arm a new budget: %#v", policy)
	}
	if err := colabOneUpdateShareQuota(&policy, map[string]any{"cu_limit": 10, "cu_remaining": 10, "quota_version": 1}, false); err == nil {
		t.Fatal("stale budget version was accepted")
	}
}

func TestShareDeadlineProtectsIdleAndNeverAndRejectsLegacyRuntime(t *testing.T) {
	for _, mode := range []string{"idle", "never"} {
		t.Run(mode, func(t *testing.T) {
			c, provider, vault := newLiveStudioTestController(t, nil)
			colabOneSetShareTestSessions(t, vault, "ep-share")
			c.mu.Lock()
			c.data["runtime"] = map[string]any{"id": "ep-share", "state": "ready", "capabilities": []string{"idle_release_modes"}}
			c.shareReleaseOverrides = map[string]colabOneShareReleaseOverride{"ep-share": {ShareID: testShareIDA, ShareStartToken: strings.Repeat("c", 32), ReleaseMode: mode, IdleMinutes: 30, QuotaKnown: true, CULimit: 10, CURemaining: 5, TotalRate: 10, QuotaVersion: 1}}
			c.mu.Unlock()
			if err := c.ConfigureRemote(context.Background(), "ep-share"); err != nil {
				t.Fatal(err)
			}
			provider.mu.Lock()
			for _, call := range provider.rpcCalls {
				if call.Path == "configure" {
					if deadline, _ := asFloat(asMap(call.Body)["deadline"]); deadline <= nowUnixFloat() {
						t.Fatalf("mode %s lacks deadline: %#v", mode, call.Body)
					}
				}
			}
			provider.mu.Unlock()
			if _, _, err := c.shareRemoteDeadline("ep-share", false); err == nil {
				t.Fatal("legacy runtime accepted an unenforceable quota")
			}
		})
	}
}

func TestSharePendingQuotaUpdateTargetsRequestBeforeAllocation(t *testing.T) {
	c, _, _ := newLiveStudioTestController(t, nil)
	token := strings.Repeat("d", 32)
	if err := c.acceptPendingShareStart(testShareIDA, token, "never", 30, colabOneShareBudgetRequest(20, 20, 0, 1)); err != nil {
		t.Fatal(err)
	}
	res, err := c.handleRuntimeSharePolicy(context.Background(), map[string]any{
		"_share_id": testShareIDA, "_share_start_token": token, "release_mode": "idle", "idle_minutes": 15, "cu_limit": 5.0, "cu_remaining": 5.0, "quota_version": 1,
	})
	if err != nil || !asBool(asMap(res)["pending"]) {
		t.Fatalf("pending policy not updated: %#v %v", res, err)
	}
	deadline, err := c.armShareAllocationDeadline("ep-share", 10)
	if err != nil {
		t.Fatal(err)
	}
	if deadline > nowUnixFloat()+1801 || c.shareReleaseOverrides["ep-share"].ReleaseMode != "idle" {
		t.Fatalf("allocation used stale budget: %#v", c.shareReleaseOverrides["ep-share"])
	}
}

func TestShareCleanupPropagatesVaultFailure(t *testing.T) {
	c, _, vault := newLiveStudioTestController(t, nil)
	failure := errors.New("keychain unavailable")
	c.vault = &hookVault{inner: vault, deleteFn: func(key string) (error, bool) {
		if key == aiProvidersVaultKeyForScope(testShareIDA) {
			return failure, true
		}
		return nil, false
	}}
	if _, err := c.handleShareCleanup(map[string]any{"_share_id": testShareIDA}); !errors.Is(err, failure) {
		t.Fatalf("cleanup hid credential deletion failure: %v", err)
	}
}

func TestShareConfigureCacheTracksEffectiveRemotePayload(t *testing.T) {
	c, provider, vault := newLiveStudioTestController(t, nil)
	colabOneSetShareTestSessions(t, vault, "ep-share")
	c.mu.Lock()
	c.data["runtime"] = map[string]any{"id": "ep-share", "state": "ready", "protocol": 1}
	c.shareReleaseOverrides = map[string]colabOneShareReleaseOverride{"ep-share": {
		ShareID: testShareIDA, ShareStartToken: strings.Repeat("e", 32), ReleaseMode: "idle", IdleMinutes: 30, QuotaKnown: true,
	}}
	c.settings["idle_countdown_seconds"] = 60
	c.mu.Unlock()
	check := func(wantPush bool, wantIdle, wantCountdown int, wantMode bool) {
		t.Helper()
		pushed, err := c.configureRemote(context.Background(), "ep-share", false)
		if err != nil || pushed != wantPush {
			t.Fatalf("configure pushed=%v err=%v, want pushed=%v", pushed, err, wantPush)
		}
		provider.mu.Lock()
		defer provider.mu.Unlock()
		for i := len(provider.rpcCalls) - 1; i >= 0; i-- {
			call := provider.rpcCalls[i]
			if call.Path != "configure" {
				continue
			}
			payload := asMap(call.Body)
			idle, _ := asInt(payload["idle_minutes"])
			countdown, _ := asInt(payload["idle_countdown_seconds"])
			_, mode := payload["release_mode"]
			if idle != wantIdle || countdown != wantCountdown || mode != wantMode {
				t.Fatalf("stale configure payload: %#v", payload)
			}
			return
		}
		t.Fatal("missing configure request")
	}
	check(true, 4, 60, false)
	c.mu.Lock()
	asMap(c.data["runtime"])["protocol"] = 2
	c.mu.Unlock()
	check(true, 30, 60, false)
	c.mu.Lock()
	asMap(c.data["runtime"])["capabilities"] = []string{"idle_release_modes"}
	c.mu.Unlock()
	check(true, 30, 60, true)
	c.mu.Lock()
	c.settings["idle_countdown_seconds"] = 120
	c.mu.Unlock()
	check(true, 30, 120, true)
	check(false, 30, 120, true)
}
