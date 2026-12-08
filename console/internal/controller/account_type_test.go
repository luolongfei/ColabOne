package controller

import (
	"context"
	"errors"
	"testing"
)

func TestColabOneAccountTypePersistsPerAccount(t *testing.T) {
	h := newTestHarness(t, false)
	selectAccount := func(email string) {
		t.Helper()
		_ = h.vault.Set("colab", map[string]any{"access_token": "offline-test"})
		_ = h.vault.Set("google_profile", map[string]any{"email": email})
		h.ctrl.resetAccountStateForSwitch(nil, false)
	}
	assertType := func(c *ColabOneController, want string) {
		t.Helper()
		if got := asString(asMap(c.Snapshot()["account"])["account_type"]); got != want {
			t.Fatalf("account type = %q, want %q", got, want)
		}
	}
	save := func(email, kind string) {
		t.Helper()
		if _, err := h.ctrl.Command(context.Background(), "account.type.save", map[string]any{"email": email, "account_type": kind}); err != nil {
			t.Fatal(err)
		}
	}

	selectAccount("alice@example.com")
	assertType(h.ctrl, "")
	// Neither a paid CU estimate nor a Google balance implies membership.
	_, err := h.ctrl.cuUsage.SaveCUPlan("alice@example.com", ColabOneCUPlanPresetUltra20x, 0, "2026-12-01", true, 90, floatPtr(2000), "UTC", nil)
	if err != nil {
		t.Fatal(err)
	}
	assertType(h.ctrl, "")
	save("ALICE@example.com", "free")
	assertType(h.ctrl, "free")
	selectAccount("bob@example.com")
	assertType(h.ctrl, "")
	save("bob@example.com", "pro")
	assertType(h.ctrl, "pro")
	selectAccount("ALICE@example.com")
	assertType(h.ctrl, "free")
	save("alice@example.com", "ultra")
	assertType(h.ctrl, "ultra")

	reloaded := NewColabOneController(ColabOneControllerConfig{
		Root: h.configDir, ConfigDir: h.configDir, Vault: h.vault,
		Auth: newMockAuth(), Provider: newMockProvider(h.vault), ServiceBundler: h.bundler,
	})
	defer reloaded.Close()
	assertType(reloaded, "ultra")
	selectAccount("bob@example.com")
	assertType(h.ctrl, "pro")
	_ = h.vault.Delete("colab")
	h.ctrl.resetAccountStateForSwitch(nil, false)
	assertType(h.ctrl, "")
}

func TestColabOneAccountTypeRejectsInvalidAndStaleSaves(t *testing.T) {
	h := newTestHarness(t, false)
	for _, kind := range []any{"", "pro_plus", "Ultra", true, nil} {
		if _, err := h.ctrl.saveAccountType(map[string]any{"email": "alice@example.com", "account_type": kind}); err == nil {
			t.Fatalf("accepted invalid type %v", kind)
		}
	}
	payload := map[string]any{"email": "alice@example.com", "account_type": "free"}
	if _, err := h.ctrl.saveAccountType(payload); err == nil {
		t.Fatal("accepted selection without a logged-in identity")
	}
	_ = h.vault.Set("colab", map[string]any{"access_token": "offline-test"})
	_ = h.vault.Set("google_profile", map[string]any{"email": "bob@example.com"})
	h.ctrl.resetAccountStateForSwitch(nil, false)
	if _, err := h.ctrl.saveAccountType(payload); err == nil {
		t.Fatal("accepted stale account selection")
	}
	h.ctrl.mu.Lock()
	h.ctrl.data["account"] = map[string]any{"logged_in": true, "email": "alice@example.com", "account_type": "pro"}
	h.ctrl.mu.Unlock()
	if _, err := h.ctrl.saveAccountType(payload); err == nil {
		t.Fatal("accepted stale snapshot during an account switch")
	}
	if got := asString(asMap(h.ctrl.Snapshot()["account"])["account_type"]); got != "" {
		t.Fatalf("trusted provider account type: %q", got)
	}
}

func TestColabOneAccountTypeStorageFailureAndConcurrentSwitch(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"access_token": "offline-test"})
	_ = h.vault.Set("google_profile", map[string]any{"email": "alice@example.com"})
	h.ctrl.resetAccountStateForSwitch(nil, false)
	hv := newHookVault(h.vault)
	h.ctrl.vault = hv
	writeErr := errors.New("offline storage failure")
	hv.setFn = func(key string, value any) (error, bool) { return writeErr, true }
	payload := map[string]any{"email": "alice@example.com", "account_type": "free"}
	if _, err := h.ctrl.saveAccountType(payload); !errors.Is(err, writeErr) {
		t.Fatalf("expected storage error, got %v", err)
	}
	if got := h.ctrl.declaredAccountType(map[string]any{"email": "alice@example.com"}); got != "" {
		t.Fatalf("failed save changed preference: %q", got)
	}
	hv.setFn = func(key string, value any) (error, bool) {
		_ = h.vault.Set("google_profile", map[string]any{"email": "bob@example.com"})
		h.ctrl.resetAccountStateForSwitch(nil, false)
		return nil, false
	}
	if _, err := h.ctrl.saveAccountType(payload); err != nil {
		t.Fatal(err)
	}
	if got := asString(asMap(h.ctrl.Snapshot()["account"])["account_type"]); got != "" {
		t.Fatalf("late save leaked into new account: %q", got)
	}
	if got, _ := h.vault.Get(colabOneAccountTypeKey("alice@example.com")); got != "free" {
		t.Fatalf("original selection not saved on its own account: %v", got)
	}
}
