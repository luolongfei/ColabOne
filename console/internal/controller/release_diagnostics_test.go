package controller

import (
	"context"
	"math"
	"strconv"
	"strings"
	"testing"
)

func TestColabOneReleaseLimit200WithIncidentConsumption(t *testing.T) {
	h := newTestHarness(t, false)
	defer h.ctrl.Close()
	now := nowUnixFloat()
	h.provider.addManagedSession("ep-diagnostic", "G4", "STANDARD", true)
	h.ctrl.cuUsage.RecordSample("dev@example.com", now-14400, 947.9869, true, 12.35, 1)
	h.ctrl.cuUsage.RecordSample("dev@example.com", now, 898.847, true, 12.35, 1)
	h.ctrl.Update(map[string]any{
		"account": map[string]any{"email": "dev@example.com", "rate": 12.35, "balance": 898.847},
		"runtime": map[string]any{"state": "ready", "id": "ep-diagnostic", "capabilities": []any{"idle_release_modes"}},
	})
	h.ctrl.mu.Lock()
	h.ctrl.settings["release_mode"] = COLABONE_RELEASE_MODE_CU_LIMIT
	h.ctrl.settings["release_cu_limit"] = 200.0
	h.ctrl.mu.Unlock()
	h.ctrl.checkCUAutoRelease(context.Background(), now, h.ctrl.vaultSessions())
	if h.ctrl.opBusy.Load() {
		t.Fatal("49.1399 CU must not trigger a 200 CU release")
	}
	if ok, err := h.ctrl.configureRemote(context.Background(), "ep-diagnostic", false); err != nil || !ok {
		t.Fatalf("configure failed: %v %v", ok, err)
	}
	h.provider.mu.Lock()
	defer h.provider.mu.Unlock()
	if len(h.provider.releaseCalls) != 0 {
		t.Fatal("released below budget")
	}
	body := asMap(h.provider.rpcCalls[len(h.provider.rpcCalls)-1].Body)
	if asFloatZero(body["deadline"])-now < 12*3600 || asFloatZero(body["idle_minutes"]) != 0 {
		t.Fatalf("deadline must remain over 12 hours away with idle disabled: %#v", body)
	}
	found := false
	for _, entry := range h.ctrl.activity.Snapshot() {
		if !strings.Contains(entry.Message, "释放策略诊断") || !strings.Contains(entry.Message, "limit=200.00") {
			continue
		}
		for _, token := range strings.Fields(entry.Message) {
			if raw, ok := strings.CutPrefix(token, "consumed="); ok {
				consumed, err := strconv.ParseFloat(raw, 64)
				if err == nil && math.Abs(consumed-49.1399) < 0.05 {
					found = true
				}
			}
		}
	}
	if !found {
		t.Fatal("missing policy calculation evidence")
	}
}
