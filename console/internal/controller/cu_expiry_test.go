package controller

import (
	"context"
	"math"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

func floatPtr(v float64) *float64 { return &v }

func TestColabOneCUExpiryUserUltraScenarioFIFO(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })

	// User opened Ultra 20x on 2026-10-08; today is 2026-11-29; current balance is 1612.05 CU.
	summary, err := store.SaveCUPlan(
		"ultra@example.com",
		ColabOneCUPlanPresetUltra20x,
		0, // preset fills 2000
		"2026-10-08",
		true,
		90,
		floatPtr(1612.05),
		"UTC",
		nil,
	)
	if err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}
	if !summary.Configured || summary.Plan == nil || summary.Plan.MonthlyCU != 2000 {
		t.Fatalf("unexpected plan config: %+v", summary.Plan)
	}
	if summary.ActiveBatchCount != 1 {
		t.Fatalf("expected 1 active batch with remaining CU, got %d (lots=%+v)", summary.ActiveBatchCount, summary.Lots)
	}
	if summary.NextExpiring == nil {
		t.Fatal("expected NextExpiring to be populated")
	}
	// Oct 8 batch (2000) is fully exhausted under FIFO; remaining 1612.05 lives in Nov 8 batch (expires 2027-02-06).
	if summary.NextExpiring.GrantDate != "2026-11-08" || summary.NextExpiring.ExpiresDate != "2027-02-06" {
		t.Fatalf("unexpected NextExpiring: %+v", summary.NextExpiring)
	}
	if math.Abs(summary.NextExpiring.RemainingCU-1612.05) > 0.01 {
		t.Fatalf("expected remaining 1612.05, got %.2f", summary.NextExpiring.RemainingCU)
	}
	if summary.NextExpiring.DaysLeft != 69 {
		t.Fatalf("expected 69 days left from 2026-11-29 to 2027-02-06, got %d", summary.NextExpiring.DaysLeft)
	}
	if summary.Urgency != "healthy" {
		t.Fatalf("expected healthy urgency, got %q", summary.Urgency)
	}
	if summary.NextGrant == nil || summary.NextGrant.Date != "2026-12-08" || summary.NextGrant.Amount != 2000 || summary.NextGrant.DaysUntil != 9 {
		t.Fatalf("unexpected NextGrant: %+v", summary.NextGrant)
	}
	if summary.UnattributedCU != 0 {
		t.Fatalf("expected 0 unattributed CU, got %.2f", summary.UnattributedCU)
	}
	// Should still show the exhausted Oct 8 lot for FIFO clarity.
	if len(summary.Lots) != 2 || !summary.Lots[1].Exhausted || summary.Lots[1].GrantDate != "2026-10-08" {
		t.Fatalf("expected 2 lots with Oct 8 exhausted, got %+v", summary.Lots)
	}

	// Now check multi-batch rollover when balance is 3200 CU:
	// Nov 8 holds 2000 CU (2027-02-06), Oct 8 still holds 1200 CU (2027-01-06) -> soonest is Oct 8!
	multi := store.ExpirySummary("ultra@example.com", floatPtr(3200.0), "UTC", nil)
	if multi.ActiveBatchCount != 2 || multi.NextExpiring == nil {
		t.Fatalf("expected 2 active batches, got %+v", multi)
	}
	if multi.NextExpiring.GrantDate != "2026-10-08" || multi.NextExpiring.ExpiresDate != "2027-01-06" || math.Abs(multi.NextExpiring.RemainingCU-1200) > 0.01 {
		t.Fatalf("unexpected soonest rollover lot: %+v", multi.NextExpiring)
	}

	// Surplus above known lots is explicitly surfaced as UnattributedCU.
	surplus := store.ExpirySummary("ultra@example.com", floatPtr(4500.0), "UTC", nil)
	if math.Abs(surplus.UnattributedCU-500.0) > 0.01 {
		t.Fatalf("expected 500 unattributed CU, got %.2f", surplus.UnattributedCU)
	}

	// Reload from disk verifies persistence of plan & lots.
	reloaded := NewColabOneCUUsageStore(dir, func() float64 { return now })
	reSummary := reloaded.ExpirySummary("ultra@example.com", floatPtr(1612.05), "UTC", nil)
	if !reSummary.Configured || reSummary.NextExpiring == nil || reSummary.NextExpiring.ExpiresDate != "2027-02-06" {
		t.Fatalf("reloaded summary mismatch: %+v", reSummary)
	}
}

func TestColabOneCUExpiryMonthEndClamping(t *testing.T) {
	start, ok := parseColabOneCUDate("2026-01-31")
	if !ok {
		t.Fatal("failed to parse start date")
	}
	want := []string{
		"2026-01-31",
		"2026-02-28",
		"2026-03-31",
		"2026-04-30",
	}
	for k, expected := range want {
		if got := addMonthsClampedColabOneCUDate(start, k); got != expected {
			t.Fatalf("month +%d: got %q, want %q", k, got, expected)
		}
	}
	leapStart, _ := parseColabOneCUDate("2028-01-31")
	if got := addMonthsClampedColabOneCUDate(leapStart, 1); got != "2028-02-29" {
		t.Fatalf("leap year Feb clamp: got %q, want 2028-02-29", got)
	}
}

func TestColabOneCUExpiryMonthlyCalibrationAndPendingVerify(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)

	email := "calib@example.com"
	// Record pre-renewal baseline samples.
	store.RecordSample(email, now, 1600.0, true, 0, 0)
	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(1600.0), "UTC", nil); err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}

	// Advance to 2026-12-07 and poll online.
	now = float64(time.Date(2026, 12, 7, 18, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 1500.0, true, 0, 0)

	// Advance to 2026-12-08 09:00 BEFORE Google deposits +2000 CU.
	now = float64(time.Date(2026, 12, 8, 9, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 1490.0, true, 0, 0)

	beforeDeposit := store.ExpirySummary(email, floatPtr(1490.0), "UTC", nil)
	// Must NOT falsely push expiry to March 8 before deposit lands; Dec 8 should be pending verification!
	if len(beforeDeposit.PendingLots) != 1 || beforeDeposit.PendingLots[0].CycleDate != "2026-12-08" {
		t.Fatalf("expected 1 pending lot for 2026-12-08 before deposit, got %+v", beforeDeposit.PendingLots)
	}
	if beforeDeposit.NextExpiring == nil || beforeDeposit.NextExpiring.ExpiresDate != "2027-02-06" {
		t.Fatalf("expected existing balance to stay on 2027-02-06 before deposit, got %+v", beforeDeposit.NextExpiring)
	}

	// At 2026-12-08 15:00 Google deposits +2000 CU (say 1.5 CU burned in the poll window -> net balance 3488.5).
	now = float64(time.Date(2026, 12, 8, 15, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 3488.5, true, 0, 0)

	afterDeposit := store.ExpirySummary(email, floatPtr(3488.5), "UTC", nil)
	if len(afterDeposit.PendingLots) != 0 {
		t.Fatalf("expected 0 pending lots after real topup calibration, got %+v", afterDeposit.PendingLots)
	}
	if afterDeposit.ActiveBatchCount != 2 {
		t.Fatalf("expected 2 active batches after deposit, got %d (%+v)", afterDeposit.ActiveBatchCount, afterDeposit.Lots)
	}
	// Soonest expiring is Nov 8 (1488.5 CU -> 2027-02-06), newest is calibrated Dec 8 (2000 CU -> 2027-03-08).
	if afterDeposit.NextExpiring == nil || afterDeposit.NextExpiring.GrantDate != "2026-11-08" {
		t.Fatalf("expected soonest batch to be Nov 8, got %+v", afterDeposit.NextExpiring)
	}
	decLot := afterDeposit.Lots[1]
	if decLot.GrantDate != "2026-12-08" || !decLot.Calibrated || !decLot.Confirmed || decLot.Amount != 2000 {
		t.Fatalf("expected calibrated Dec 8 lot with nominal 2000 CU, got %+v", decLot)
	}
}

func TestColabOneCUExpiryCanceledPlanStaysPendingWhileOnline(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)

	email := "canceled@example.com"
	store.RecordSample(email, now, 1000.0, true, 0, 0)
	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(1000.0), "UTC", nil); err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}

	// Simulate continuous daily online polls across Dec 7..Dec 13 with ZERO topup (user canceled subscription).
	for day := 7; day <= 13; day++ {
		now = float64(time.Date(2026, 12, day, 12, 0, 0, 0, time.UTC).Unix())
		store.RecordSample(email, now, 950.0, true, 0, 0)
	}

	summary := store.ExpirySummary(email, floatPtr(950.0), "UTC", nil)
	if len(summary.PendingLots) != 1 || summary.PendingLots[0].CycleDate != "2026-12-08" {
		t.Fatalf("expected Dec 8 lot to stay pending after continuous online monitoring with no topup, got %+v", summary.PendingLots)
	}
	if summary.NextExpiring == nil || summary.NextExpiring.ExpiresDate != "2027-02-06" {
		t.Fatalf("expected Nov 8 expiry to remain intact, got %+v", summary.NextExpiring)
	}

	// User can either confirm or dismiss the pending cycle.
	dismissed, err := store.DeleteGrantLot(email, summary.PendingLots[0].ID, floatPtr(950.0), "UTC", nil)
	if err != nil {
		t.Fatalf("DeleteGrantLot failed: %v", err)
	}
	if len(dismissed.PendingLots) != 0 {
		t.Fatalf("expected 0 pending lots after dismiss, got %+v", dismissed.PendingLots)
	}
}

func TestColabOneCUExpiryOfflineReopenAutoSchedulesAndTopupDetection(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)

	email := "offline@example.com"
	store.RecordSample(email, now, 1200.0, true, 0, 0)
	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(1200.0), "UTC", nil); err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}

	// User closes ColabOne and reopens on Dec 15 with balance 2800 (jumped by +1600 over offline span covering Dec 8).
	now = float64(time.Date(2026, 12, 15, 12, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 2800.0, true, 0, 0)

	afterReopen := store.ExpirySummary(email, floatPtr(2800.0), "UTC", nil)
	if len(afterReopen.PendingLots) != 0 {
		t.Fatalf("expected Dec 8 lot auto-calibrated across >24h offline jump, got pending=%+v", afterReopen.PendingLots)
	}
	if afterReopen.ActiveBatchCount != 2 {
		t.Fatalf("expected 2 active batches (Nov 8 + Dec 8), got %d", afterReopen.ActiveBatchCount)
	}

	// Now user buys an unexpected 500 CU Pay-As-You-Go pack on Dec 20 -> auto-captured as detected_topup!
	now = float64(time.Date(2026, 12, 20, 10, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 2750.0, true, 0, 0)
	now = float64(time.Date(2026, 12, 20, 10, 2, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 3250.0, true, 0, 0)

	withPack := store.ExpirySummary(email, floatPtr(3250.0), "UTC", nil)
	foundDetected := false
	for _, lot := range withPack.Lots {
		if lot.Source == ColabOneCUGrantSourceDetectedTopup && lot.GrantDate == "2026-12-20" && lot.Amount == 500 {
			foundDetected = true
		}
	}
	if !foundDetected {
		t.Fatalf("expected auto-detected 500 CU topup lot on 2026-12-20, got %+v", withPack.Lots)
	}
}

func TestColabOneCUExpiryManualLotAndNotificationsDedup(t *testing.T) {
	dir := t.TempDir()
	// Start at 2027-01-30 (7 days before 2027-02-06 expiry of Nov 8 lot).
	now := float64(time.Date(2027, 1, 30, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)

	email := "alert@example.com"
	if _, err := store.AddManualGrantLot(email, "2026-11-08", 500.0, 90, "PayG 500", floatPtr(320.0), "UTC", nil); err != nil {
		t.Fatalf("AddManualGrantLot failed: %v", err)
	}

	// Day -7 -> triggers 7d alert once.
	alerts7 := store.CollectDueExpiryAlerts(email, floatPtr(320.0))
	if len(alerts7) != 1 || alerts7[0].Threshold != 7 || alerts7[0].DaysLeft != 7 {
		t.Fatalf("expected single 7d alert, got %+v", alerts7)
	}
	// Repeating immediately -> deduplicated (0 alerts).
	if dup := store.CollectDueExpiryAlerts(email, floatPtr(320.0)); len(dup) != 0 {
		t.Fatalf("expected 7d alert deduplicated, got %+v", dup)
	}

	// Advance to Day -3 (2027-02-03) -> triggers 3d alert once.
	now = float64(time.Date(2027, 2, 3, 12, 0, 0, 0, time.UTC).Unix())
	alerts3 := store.CollectDueExpiryAlerts(email, floatPtr(320.0))
	if len(alerts3) != 1 || alerts3[0].Threshold != 3 || alerts3[0].DaysLeft != 3 {
		t.Fatalf("expected single 3d alert, got %+v", alerts3)
	}
	// Reload from disk -> deduplication persists across restart!
	reloaded := NewColabOneCUUsageStore(dir, func() float64 { return now })
	reloaded.SetPreferredLocation("UTC", nil)
	if dupAfterReload := reloaded.CollectDueExpiryAlerts(email, floatPtr(320.0)); len(dupAfterReload) != 0 {
		t.Fatalf("expected 3d dedup persisted across reload, got %+v", dupAfterReload)
	}
}

func TestColabOneCUExpiryControllerCommandsAndNotificationEmit(t *testing.T) {
	h := newTestHarness(t, false)
	h.ctrl.Update(map[string]any{
		"account": map[string]any{
			"logged_in":   true,
			"email":       "ultra-user@example.com",
			"balance":     420.0,
			"rate":        0.0,
			"assignments": 0,
			"checked_at":  float64(time.Now().Unix()),
		},
	})

	var (
		sentMu sync.Mutex
		sent   []notifier.ColabOneNotificationEvent
	)
	h.ctrl.SetSystemNotificationHooks(ColabOneSystemNotificationHooks{
		Supported: func() bool { return true },
		Send: func(_ context.Context, req notifier.ColabOneSystemNotificationRequest) error {
			sentMu.Lock()
			sent = append(sent, notifier.ColabOneNotificationEvent{
				Title: req.Title,
				Body:  req.Body,
			})
			sentMu.Unlock()
			return nil
		},
	})
	if _, err := h.ctrl.Command(context.Background(), "notifications.save", map[string]any{
		"notify_gpu":                 true,
		"notify_task":                true,
		"notify_alert":               true,
		"system_only_when_unfocused": false,
		"system":                     map[string]any{"enabled": true},
	}); err != nil {
		t.Fatalf("notifications.save failed: %v", err)
	}

	// Add a manual lot expiring in 2 days to verify RPC + notification pipeline end-to-end.
	grantDate := time.Now().UTC().AddDate(0, 0, -88).Format("2006-01-02")
	res, err := h.ctrl.Command(context.Background(), "billing.expiry.lot.add", map[string]any{
		"grant_date": grantDate,
		"amount":     500.0,
		"note":       "PayG pack",
		"timezone":   "UTC",
	})
	if err != nil {
		t.Fatalf("billing.expiry.lot.add failed: %v", err)
	}
	resMap := asMap(res)
	if !asBool(resMap["ok"]) {
		t.Fatalf("expected ok=true, got %+v", resMap)
	}
	expMap := asMap(resMap["cu_expiry"])
	if asString(expMap["urgency"]) != "critical" {
		t.Fatalf("expected critical urgency for 2 days left, got %+v", expMap)
	}

	// Snapshot should include account.cu_expiry.
	snap := h.ctrl.Snapshot()
	acctSnap := asMap(snap["account"])
	snapExp := asMap(acctSnap["cu_expiry"])
	if !asBool(snapExp["configured"]) || asString(snapExp["urgency"]) != "critical" {
		t.Fatalf("expected snapshot account.cu_expiry populated, got %+v", snapExp)
	}

	// Plan save + clear roundtrip.
	planStart := time.Now().UTC().AddDate(0, -1, 0).Format("2006-01-02")
	saveRes, err := h.ctrl.Command(context.Background(), "billing.expiry.plan.save", map[string]any{
		"preset":     "ultra_20x",
		"start_date": planStart,
		"auto_renew": true,
		"timezone":   "UTC",
	})
	if err != nil {
		t.Fatalf("billing.expiry.plan.save failed: %v", err)
	}
	saveExp := asMap(asMap(saveRes)["cu_expiry"])
	if !asBool(saveExp["configured"]) || asMap(saveExp["plan"]) == nil {
		t.Fatalf("expected configured plan after save, got %+v", saveExp)
	}

	if _, err := h.ctrl.Command(context.Background(), "billing.expiry.plan.clear", map[string]any{
		"clear_lots": true,
		"timezone":   "UTC",
	}); err != nil {
		t.Fatalf("billing.expiry.plan.clear failed: %v", err)
	}

	// Wait briefly for async notification worker flush.
	waitForCondition(t, 2*time.Second, func() bool {
		sentMu.Lock()
		defer sentMu.Unlock()
		return len(sent) > 0
	}, "system notification for critical CU expiry lot")
}

func TestColabOneCUExpiryNilStoreSafety(t *testing.T) {
	var nilStore *ColabOneCUUsageStore
	summary := nilStore.ExpirySummary("nil@example.com", floatPtr(100), "UTC", nil)
	if summary.Configured || summary.TodayDate == "" || summary.Urgency != "none" {
		t.Fatalf("unexpected nil store summary: %+v", summary)
	}
	if alerts := nilStore.CollectDueExpiryAlerts("nil@example.com", floatPtr(100)); len(alerts) != 0 {
		t.Fatalf("expected no alerts from nil store, got %+v", alerts)
	}
	if _, err := nilStore.SaveCUPlan("nil@example.com", ColabOneCUPlanPresetUltra20x, 2000, "2026-10-08", true, 90, floatPtr(100), "UTC", nil); err == nil {
		t.Fatal("expected error from nil store SaveCUPlan")
	}
	if _, err := nilStore.ClearCUPlan("nil@example.com", false, floatPtr(100), "UTC", nil); err == nil {
		t.Fatal("expected error from nil store ClearCUPlan")
	}
	if _, err := nilStore.AddManualGrantLot("nil@example.com", "2026-10-08", 100, 90, "", floatPtr(100), "UTC", nil); err == nil {
		t.Fatal("expected error from nil store AddManualGrantLot")
	}
	if _, err := nilStore.ConfirmGrantLot("nil@example.com", "plan:2026-10-08", "", 0, floatPtr(100), "UTC", nil); err == nil {
		t.Fatal("expected error from nil store ConfirmGrantLot")
	}
	if _, err := nilStore.DeleteGrantLot("nil@example.com", "plan:2026-10-08", floatPtr(100), "UTC", nil); err == nil {
		t.Fatal("expected error from nil store DeleteGrantLot")
	}
}

func TestColabOneCUExpiryDetectedTopupPromotionNoDoubleCount(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 11, 5, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)
	email := "promote@example.com"

	// Baseline before plan is configured.
	store.RecordSample(email, now, 300.0, true, 0, 0)
	// App offline >24h across Nov 8 renewal -> creates detected_topup (and 0 bucket Topup).
	now = float64(time.Date(2026, 11, 9, 12, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 2300.0, true, 0, 0)

	prePlan := store.ExpirySummary(email, floatPtr(2300.0), "UTC", nil)
	if len(prePlan.Lots) != 1 || prePlan.Lots[0].Source != ColabOneCUGrantSourceDetectedTopup {
		t.Fatalf("expected 1 detected_topup lot before plan save, got %+v", prePlan.Lots)
	}

	// User configures Ultra 20x starting Oct 8 -> Nov 9 detected_topup must be promoted
	// into plan:2026-11-08 instead of double-counting!
	afterPlan, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(2300.0), "UTC", nil)
	if err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}
	if len(afterPlan.Lots) != 2 {
		t.Fatalf("expected exactly 2 lots (Oct 8 + promoted Nov 8), got %d: %+v", len(afterPlan.Lots), afterPlan.Lots)
	}
	foundPromoted := false
	for _, lot := range afterPlan.Lots {
		if lot.Source == ColabOneCUGrantSourceDetectedTopup {
			t.Fatalf("detected_topup should have been promoted without double-counting: %+v", afterPlan.Lots)
		}
		if lot.ID == "plan:2026-11-08" && lot.Calibrated && lot.Confirmed && lot.GrantDate == "2026-11-09" {
			foundPromoted = true
		}
	}
	if !foundPromoted {
		t.Fatalf("expected promoted calibrated plan:2026-11-08 lot, got %+v", afterPlan.Lots)
	}

	// Editing the plan (e.g. switching preset to Custom 2000) should still avoid double-counting.
	edited, err := store.SaveCUPlan(email, ColabOneCUPlanPresetCustom, 2000, "2026-10-08", true, 90, floatPtr(2300.0), "UTC", nil)
	if err != nil {
		t.Fatalf("SaveCUPlan edit failed: %v", err)
	}
	if len(edited.Lots) != 2 {
		t.Fatalf("expected 2 lots after plan edit without double-counting, got %d: %+v", len(edited.Lots), edited.Lots)
	}
}

func TestColabOneCUExpiryMultiMonthOfflineGapCalibration(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 10, 15, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)
	email := "multioffline@example.com"

	store.RecordSample(email, now, 1000.0, true, 0, 0)
	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(1000.0), "UTC", nil); err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}

	// App stays closed across BOTH Nov 8 and Dec 8 renewals, reopens Dec 20 with 4500 CU (+3500 net).
	now = float64(time.Date(2026, 12, 20, 12, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 4500.0, true, 0, 0)

	summary := store.ExpirySummary(email, floatPtr(4500.0), "UTC", nil)
	if len(summary.PendingLots) != 0 {
		t.Fatalf("expected 0 pending lots after multi-month offline jump, got %+v", summary.PendingLots)
	}
	if summary.ActiveBatchCount != 3 || len(summary.Lots) != 3 {
		t.Fatalf("expected 3 active batches (Oct 8, Nov 8, Dec 8), got active=%d lots=%+v", summary.ActiveBatchCount, summary.Lots)
	}
	// FIFO reverse-fill from 4500 CU: Dec 8 = 2000, Nov 8 = 2000, Oct 8 = 500 (soonest expiring).
	if summary.NextExpiring == nil || summary.NextExpiring.GrantDate != "2026-10-08" || math.Abs(summary.NextExpiring.RemainingCU-500.0) > 0.01 {
		t.Fatalf("expected Oct 8 lot with 500 CU remaining, got %+v", summary.NextExpiring)
	}
	for _, lot := range summary.Lots {
		if lot.Amount != 2000 {
			t.Fatalf("expected each monthly cycle calibrated at nominal 2000 CU, got %+v", lot)
		}
	}
}

func TestColabOneCUExpiryAutoRenewToggleAndPresetNone(t *testing.T) {
	dir := t.TempDir()
	now := float64(time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	store.SetPreferredLocation("UTC", nil)
	email := "toggle@example.com"

	store.RecordSample(email, now, 1500.0, true, 0, 0)
	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(1500.0), "UTC", nil); err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}
	// Poll across Dec 7..Dec 8 with no top-up -> Dec 8 becomes PendingVerify.
	now = float64(time.Date(2026, 12, 7, 12, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 1450.0, true, 0, 0)
	now = float64(time.Date(2026, 12, 8, 12, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 1400.0, true, 0, 0)

	pending := store.ExpirySummary(email, floatPtr(1400.0), "UTC", nil)
	if len(pending.PendingLots) != 1 {
		t.Fatalf("expected 1 pending lot before disabling auto_renew, got %+v", pending.PendingLots)
	}

	// Turning auto_renew OFF preserves past Oct 8 + Nov 8 lots, clears pending Dec 8, and hides NextGrant.
	offSummary, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", false, 90, floatPtr(1400.0), "UTC", nil)
	if err != nil {
		t.Fatalf("SaveCUPlan auto_renew=false failed: %v", err)
	}
	if len(offSummary.PendingLots) != 0 {
		t.Fatalf("expected pending lot cleared when auto_renew turned off, got %+v", offSummary.PendingLots)
	}
	if offSummary.NextGrant != nil {
		t.Fatalf("expected nil NextGrant when auto_renew=false, got %+v", offSummary.NextGrant)
	}
	if offSummary.NextExpiring == nil || offSummary.NextExpiring.GrantDate != "2026-11-08" {
		t.Fatalf("expected existing Nov 8 lot preserved when turning auto_renew off, got %+v", offSummary.NextExpiring)
	}

	// Turning auto_renew back ON refreshes configuredAt so Dec 8 backfills cleanly and NextGrant returns.
	onSummary, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-10-08", true, 90, floatPtr(1400.0), "UTC", nil)
	if err != nil {
		t.Fatalf("SaveCUPlan auto_renew=true failed: %v", err)
	}
	if onSummary.NextGrant == nil || onSummary.NextGrant.Date != "2027-01-08" {
		t.Fatalf("expected NextGrant 2027-01-08 after re-enabling auto_renew, got %+v", onSummary.NextGrant)
	}

	// Switching preset to "none" after a calibrated plan lot converts it to detected_topup (no stale plan: ID).
	now = float64(time.Date(2027, 1, 8, 12, 0, 0, 0, time.UTC).Unix())
	store.RecordSample(email, now, 3400.0, true, 0, 0)
	noneSummary, err := store.SaveCUPlan(email, ColabOneCUPlanPresetNone, 0, "", false, 90, floatPtr(3400.0), "UTC", nil)
	if err != nil {
		t.Fatalf("SaveCUPlan preset=none failed: %v", err)
	}
	if len(noneSummary.Lots) != 1 || noneSummary.Lots[0].Source != ColabOneCUGrantSourceDetectedTopup {
		t.Fatalf("expected calibrated lot converted to detected_topup under preset=none, got %+v", noneSummary.Lots)
	}
}

func TestColabOneCUExpiryPreferredTimezonePersistenceAndValidation(t *testing.T) {
	dir := t.TempDir()
	// 2026-11-29 20:00 UTC is already 2026-11-30 04:00 in Asia/Shanghai!
	now := float64(time.Date(2026, 11, 29, 20, 0, 0, 0, time.UTC).Unix())
	store := NewColabOneCUUsageStore(dir, func() float64 { return now })
	email := "tz@example.com"

	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-11-30", false, 90, floatPtr(2000.0), "Asia/Shanghai", nil); err != nil {
		t.Fatalf("expected 2026-11-30 accepted in Asia/Shanghai, got error: %v", err)
	}
	// Reload from disk without passing timezone -> must remember Asia/Shanghai!
	reloaded := NewColabOneCUUsageStore(dir, func() float64 { return now })
	reSummary := reloaded.ExpirySummary(email, floatPtr(2000.0), "", nil)
	if reSummary.TodayDate != "2026-11-30" {
		t.Fatalf("expected persisted preferred_timezone Asia/Shanghai (2026-11-30), got %q", reSummary.TodayDate)
	}

	// Future start date (> today+1d) must be rejected.
	if _, err := reloaded.SaveCUPlan(email, ColabOneCUPlanPresetUltra20x, 0, "2026-12-15", true, 90, floatPtr(2000.0), "UTC", nil); err == nil {
		t.Fatal("expected future StartDate to be rejected")
	}

	// ConfirmGrantLot validation + ExpiresDate-scoped notification dedup key.
	now = float64(time.Date(2027, 2, 24, 12, 0, 0, 0, time.UTC).Unix()) // 4 days before 2027-02-28 expiry of 2026-11-30
	alerts1 := reloaded.CollectDueExpiryAlerts(email, floatPtr(2000.0))
	if len(alerts1) != 1 || alerts1[0].Threshold != 7 {
		t.Fatalf("expected 7d alert for 2027-02-28 expiry, got %+v", alerts1)
	}
	if _, err := reloaded.ConfirmGrantLot(email, "plan:2026-11-30", "2027-03-10", 0, floatPtr(2000.0), "UTC", nil); err == nil {
		t.Fatal("expected future grant_date in ConfirmGrantLot to be rejected")
	}
	if _, err := reloaded.ConfirmGrantLot(email, "plan:2026-11-30", "", -50, floatPtr(2000.0), "UTC", nil); err == nil {
		t.Fatal("expected negative amount in ConfirmGrantLot to be rejected")
	}
	// Shifting grant date to 2026-11-29 moves expiry to 2027-02-27 (3 days left) -> new ExpiresDate key alerts cleanly!
	if _, err := reloaded.ConfirmGrantLot(email, "plan:2026-11-30", "2026-11-29", 0, floatPtr(2000.0), "UTC", nil); err != nil {
		t.Fatalf("ConfirmGrantLot shift failed: %v", err)
	}
	alerts2 := reloaded.CollectDueExpiryAlerts(email, floatPtr(2000.0))
	if len(alerts2) != 1 || alerts2[0].Threshold != 3 || alerts2[0].ExpiresDate != "2027-02-27" {
		t.Fatalf("expected 3d alert for updated expiry date 2027-02-27, got %+v", alerts2)
	}
}

func TestColabOneCUExpiryNotificationsNotBurnedWhenDisabledOrFocused(t *testing.T) {
	h := newTestHarness(t, false)
	h.ctrl.Update(map[string]any{
		"account": map[string]any{
			"logged_in":   true,
			"email":       "defer-alert@example.com",
			"balance":     300.0,
			"rate":        0.0,
			"assignments": 0,
			"checked_at":  float64(time.Now().Unix()),
		},
	})

	var (
		sentMu  sync.Mutex
		sent    []notifier.ColabOneSystemNotificationRequest
		focused = true
	)
	h.ctrl.SetSystemNotificationHooks(ColabOneSystemNotificationHooks{
		Supported: func() bool { return true },
		IsWindowFocused: func() bool {
			sentMu.Lock()
			defer sentMu.Unlock()
			return focused
		},
		Send: func(_ context.Context, req notifier.ColabOneSystemNotificationRequest) error {
			sentMu.Lock()
			sent = append(sent, req)
			sentMu.Unlock()
			return nil
		},
	})

	// 1) All channels disabled: adding a lot expiring in 2 days must NOT burn ExpiryNotified.
	grantDate := time.Now().UTC().AddDate(0, 0, -88).Format("2006-01-02")
	if _, err := h.ctrl.Command(context.Background(), "billing.expiry.lot.add", map[string]any{
		"grant_date": grantDate,
		"amount":     500.0,
		"timezone":   "UTC",
	}); err != nil {
		t.Fatalf("billing.expiry.lot.add failed: %v", err)
	}
	time.Sleep(80 * time.Millisecond)
	sentMu.Lock()
	if len(sent) != 0 {
		sentMu.Unlock()
		t.Fatalf("expected 0 notifications while channels disabled, got %d", len(sent))
	}
	sentMu.Unlock()

	// 2) Enable System notifications with system_only_when_unfocused=true while window IS focused:
	// must STILL NOT burn ExpiryNotified!
	if _, err := h.ctrl.Command(context.Background(), "notifications.save", map[string]any{
		"notify_alert":               true,
		"system_only_when_unfocused": true,
		"system":                     map[string]any{"enabled": true},
	}); err != nil {
		t.Fatalf("notifications.save (focused) failed: %v", err)
	}
	time.Sleep(80 * time.Millisecond)
	sentMu.Lock()
	if len(sent) != 0 {
		sentMu.Unlock()
		t.Fatalf("expected 0 notifications while window is focused, got %d", len(sent))
	}
	sentMu.Unlock()

	// 3) Window unfocuses and next account poll arrives -> deferred 2-day alert delivers immediately!
	sentMu.Lock()
	focused = false
	sentMu.Unlock()
	h.ctrl.Update(map[string]any{
		"account": map[string]any{
			"logged_in":   true,
			"email":       "defer-alert@example.com",
			"balance":     300.0,
			"rate":        0.0,
			"assignments": 0,
			"checked_at":  float64(time.Now().Unix()) + 1,
		},
	})
	waitForCondition(t, 2*time.Second, func() bool {
		sentMu.Lock()
		defer sentMu.Unlock()
		return len(sent) == 1
	}, "deferred CU expiry notification once unfocused")
}

func TestClearCUPlanWithoutClearLotsDemotesCalibratedPlanLots(t *testing.T) {
	dir := t.TempDir()
	nowSec := int64(1763856000)
	store := NewColabOneCUUsageStore(dir, func() float64 { return float64(nowSec) })
	email := "demote@example.com"
	bal := 180.0

	if _, err := store.SaveCUPlan(email, ColabOneCUPlanPresetColabPro, 100.0, "2025-11-01", true, 90, &bal, "UTC", nil); err != nil {
		t.Fatalf("SaveCUPlan failed: %v", err)
	}
	store.mu.Lock()
	acct := store.accounts[colabOneCUAccountKey(email)]
	acct.GrantLots = []ColabOneCUGrantLot{
		{
			ID:          "plan:2025-11-01",
			Source:      ColabOneCUGrantSourcePlanConfirmed,
			GrantDate:   "2025-11-01",
			ExpiresDate: "2026-01-30",
			GrantTS:     nowSec - 10*86400,
			Amount:      100.0,
			CycleDate:   "2025-11-01",
			Confirmed:   true,
			Calibrated:  true,
		},
		{
			ID:          "plan:2025-10-01",
			Source:      ColabOneCUGrantSourcePlanBackfill,
			GrantDate:   "2025-10-01",
			ExpiresDate: "2025-12-30",
			GrantTS:     nowSec - 40*86400,
			Amount:      100.0,
			CycleDate:   "2025-10-01",
			Confirmed:   false,
			Calibrated:  false,
		},
		{
			ID:          "plan:2025-09-01",
			Source:      ColabOneCUGrantSourcePlanConfirmed,
			GrantDate:   "2025-09-01",
			ExpiresDate: "2025-11-30",
			GrantTS:     nowSec - 70*86400,
			Amount:      100.0,
			CycleDate:   "2025-09-01",
			Calibrated:  true,
			Dismissed:   true,
		},
	}
	store.mu.Unlock()

	if _, err := store.ClearCUPlan(email, false, &bal, "UTC", nil); err != nil {
		t.Fatalf("ClearCUPlan(clearLots=false) failed: %v", err)
	}
	store.mu.Lock()
	lots := append([]ColabOneCUGrantLot(nil), store.accounts[colabOneCUAccountKey(email)].GrantLots...)
	store.mu.Unlock()
	if len(lots) != 1 {
		t.Fatalf("expected exactly 1 demoted calibrated lot preserved, got %#v", lots)
	}
	if !strings.HasPrefix(lots[0].ID, "topup:") || lots[0].Source != ColabOneCUGrantSourceDetectedTopup || lots[0].Calibrated || lots[0].CycleDate != "" {
		t.Fatalf("unexpected demoted lot metadata: %#v", lots[0])
	}
}
