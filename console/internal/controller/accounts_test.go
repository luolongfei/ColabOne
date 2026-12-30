package controller

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/auth"
	"github.com/luolongfei/ColabOne/console/internal/migration"
)

func seedSavedGoogleAccountInVault(t *testing.T, v VaultStore, sub, email, name, token, cloudProject string) string {
	t.Helper()
	_ = v.Set("colab", map[string]any{
		"token":         token,
		"refresh_token": "ref-" + sub,
		"client_id":     auth.COLABONE_OAUTH_CLIENT_ID,
		"scopes":        auth.PUBLIC_SCOPES,
		"expiry":        "2099-01-01T00:00:00Z",
	})
	prof := map[string]string{
		"sub":   sub,
		"email": email,
	}
	if name != "" {
		prof["name"] = name
	}
	_ = v.Set("google_profile", prof)
	if cloudProject != "" {
		_ = v.Set("cloud_project", cloudProject)
	} else {
		_ = v.Delete("cloud_project")
	}
	mgr := auth.NewColabOneAuth(&controllerAuthVaultAdapter{v: v})
	_, activeID := mgr.SavedAccounts()
	if activeID == "" {
		t.Fatalf("failed to register seeded account %s", email)
	}
	return activeID
}

func TestColabOneControllerMultiAccountSwitchLogoutRemoveAndNotes(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	// Seed Account A and Account B into vault.
	aliceID := seedSavedGoogleAccountInVault(t, h.vault, "sub-alice", "alice@example.com", "Alice", "tok-alice", "colabone-drive-alice01")
	bobID := seedSavedGoogleAccountInVault(t, h.vault, "sub-bob", "bob@example.com", "Bob", "tok-bob", "")
	h.ctrl.resetAccountStateForSwitch(nil, false)

	// Set per-account types independently.
	if _, err := h.ctrl.Command(ctx, "account.type.save", map[string]any{
		"email":        "bob@example.com",
		"account_type": "pro",
	}); err != nil {
		t.Fatalf("save bob account type failed: %v", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.note.save", map[string]any{
		"account_id": aliceID,
		"note":       "个人号",
	}); err != nil {
		t.Fatalf("save alice note failed: %v", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.note.save", map[string]any{
		"account_id": bobID,
		"note":       "公司号",
	}); err != nil {
		t.Fatalf("save bob note failed: %v", err)
	}

	snap := h.ctrl.Snapshot()
	if gotMax, _ := asInt(snap["saved_accounts_max"]); gotMax != auth.COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS {
		t.Fatalf("saved_accounts_max = %d, want %d", gotMax, auth.COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS)
	}
	saved := asMapSlice(snap["saved_accounts"])
	if len(saved) != 2 {
		t.Fatalf("expected 2 saved accounts in snapshot, got %d", len(saved))
	}
	if asString(asMap(snap["account"])["email"]) != "bob@example.com" || asString(asMap(snap["account"])["note"]) != "公司号" {
		t.Fatalf("expected bob active with note in snapshot, got %+v", snap["account"])
	}

	// Runtime active blocks switch, logout, and active removal, but allows note editing & inactive removal.
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "starting"}})
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": aliceID}); !errors.Is(err, auth.ErrActiveSessionsExist) {
		t.Fatalf("account.switch while starting = %v, want ErrActiveSessionsExist", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.logout", nil); !errors.Is(err, auth.ErrLogoutActiveSessionsExist) {
		t.Fatalf("account.logout while starting = %v, want ErrLogoutActiveSessionsExist", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.remove", map[string]any{"account_id": bobID}); !errors.Is(err, auth.ErrRemoveActiveSessionsExist) {
		t.Fatalf("account.remove(active) while starting = %v, want ErrRemoveActiveSessionsExist", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.note.save", map[string]any{
		"account_id": bobID,
		"note":       "公司主力",
	}); err != nil {
		t.Fatalf("editing note while running should succeed, got %v", err)
	}
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "stopped"}})

	// Switch to Alice.
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": aliceID}); err != nil {
		t.Fatalf("account.switch(alice) failed: %v", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.type.save", map[string]any{
		"email":        "alice@example.com",
		"account_type": "free",
	}); err != nil {
		t.Fatalf("save alice account type failed: %v", err)
	}
	snap = h.ctrl.Snapshot()
	acct := asMap(snap["account"])
	if asString(acct["email"]) != "alice@example.com" || asString(acct["account_type"]) != "free" || asString(acct["note"]) != "个人号" || asString(acct["account_id"]) != aliceID {
		t.Fatalf("unexpected active account snapshot after switch: %+v", acct)
	}
	saved = asMapSlice(snap["saved_accounts"])
	if !asBool(saved[0]["active"]) || asString(saved[0]["account_type"]) != "free" || asBool(saved[1]["active"]) || asString(saved[1]["account_type"]) != "pro" || asString(saved[1]["note"]) != "公司主力" {
		t.Fatalf("unexpected saved_accounts metadata: %+v", saved)
	}

	// Logout keeps both saved accounts intact and returns to signed-out state.
	if _, err := h.ctrl.Command(ctx, "account.logout", nil); err != nil {
		t.Fatalf("account.logout failed: %v", err)
	}
	snap = h.ctrl.Snapshot()
	if asBool(asMap(snap["setup"])["colab"]) || asBool(asMap(snap["account"])["logged_in"]) {
		t.Fatalf("expected signed out state after logout, setup=%+v account=%+v", snap["setup"], snap["account"])
	}
	saved = asMapSlice(snap["saved_accounts"])
	if len(saved) != 2 || asBool(saved[0]["active"]) || asBool(saved[1]["active"]) {
		t.Fatalf("expected 2 inactive saved accounts after logout, got %+v", saved)
	}

	// Switch back to Bob, then remove Bob -> must return to signed-out state without auto-switching to Alice.
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": bobID}); err != nil {
		t.Fatalf("account.switch(bob) failed: %v", err)
	}
	res, err := h.ctrl.Command(ctx, "account.remove", map[string]any{"account_id": bobID})
	if err != nil || !asBool(asMap(res)["was_active"]) {
		t.Fatalf("account.remove(bob) = (%+v, %v), want was_active=true", res, err)
	}
	snap = h.ctrl.Snapshot()
	if asBool(asMap(snap["setup"])["colab"]) || asBool(asMap(snap["account"])["logged_in"]) {
		t.Fatalf("removing active account must not auto-switch, setup=%+v account=%+v", snap["setup"], snap["account"])
	}
	saved = asMapSlice(snap["saved_accounts"])
	if len(saved) != 1 || asString(saved[0]["id"]) != aliceID || asBool(saved[0]["active"]) {
		t.Fatalf("expected only alice remaining inactive, got %+v", saved)
	}
}

func TestColabOneControllerAddAccountGuardAtMaxCap(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	for i := 1; i <= auth.COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS; i++ {
		idx := string(rune('0' + i))
		seedSavedGoogleAccountInVault(t, h.vault, "sub-"+idx, "user"+idx+"@example.com", "User "+idx, "tok-"+idx, "")
	}
	h.ctrl.resetAccountStateForSwitch(nil, false)

	// mode=add must fail fast before opening browser.
	if _, err := h.ctrl.Command(ctx, "auth.colab.begin", map[string]any{"mode": "add"}); !errors.Is(err, auth.ErrMaxSavedAccountsReached) {
		t.Fatalf("auth.colab.begin(mode=add) at 5/5 = %v, want ErrMaxSavedAccountsReached", err)
	}
	if _, err := h.ctrl.Command(ctx, "auth.colab.auto", map[string]any{"mode": "add"}); !errors.Is(err, auth.ErrMaxSavedAccountsReached) {
		t.Fatalf("auth.colab.auto(mode=add) at 5/5 = %v, want ErrMaxSavedAccountsReached", err)
	}
	// Regular re-auth (no mode=add) must still be allowed at 5/5.
	if _, err := h.ctrl.Command(ctx, "auth.colab.begin", nil); err != nil {
		t.Fatalf("regular auth.colab.begin at 5/5 should succeed, got %v", err)
	}
}

func TestColabOneMigrationExportsActiveOnlyAndMergesOnImport(t *testing.T) {
	src := newTestHarness(t, false)
	dst := newTestHarness(t, false)
	ctx := context.Background()

	// Source machine has 2 saved accounts; Bob is active.
	seedSavedGoogleAccountInVault(t, src.vault, "sub-src-alice", "src-alice@example.com", "Src Alice", "tok-src-alice", "colabone-drive-srca01")
	seedSavedGoogleAccountInVault(t, src.vault, "sub-src-bob", "src-bob@example.com", "Src Bob", "tok-src-bob", "colabone-drive-srcb02")
	src.ctrl.resetAccountStateForSwitch(nil, false)

	// Export account module: must contain ONLY active account (Src Bob), never Src Alice.
	exported, err := src.ctrl.ExportMigrationPayload([]string{migration.ModuleAccount}, "v0.1.45", "linux", nil)
	if err != nil {
		t.Fatalf("ExportMigrationPayload failed: %v", err)
	}
	sealed, err := migration.SealPayloadWithParams(exported, "test-passphrase-1234", migration.ColabOneMigrationKDFParams{
		Time: 1, MemoryKiB: 8 * 1024, Threads: 1,
	})
	if err != nil {
		t.Fatalf("SealPayloadWithParams failed: %v", err)
	}
	opened, err := migration.OpenPayload(sealed, "test-passphrase-1234")
	if err != nil {
		t.Fatalf("OpenPayload failed: %v", err)
	}
	if opened.Account == nil || opened.Account.GoogleProfile["email"] != "src-bob@example.com" || opened.Account.GoogleProfile["name"] != "Src Bob" {
		t.Fatalf("expected active account src-bob exported, got %+v", opened.Account)
	}
	exportedBytes, _ := json.Marshal(opened)
	if strings.Contains(string(exportedBytes), "tok-src-alice") || strings.Contains(string(exportedBytes), "src-alice@example.com") {
		t.Fatal("export must never include inactive saved account credentials or metadata")
	}

	// Destination machine already has local account Carol (legacy single-account or saved).
	carolID := seedSavedGoogleAccountInVault(t, dst.vault, "sub-dst-carol", "carol@example.com", "Carol", "tok-dst-carol", "colabone-drive-carol1")
	dst.ctrl.resetAccountStateForSwitch(nil, false)

	// Import into destination: Src Bob becomes active AND Carol is preserved in saved_accounts!
	res, err := dst.ctrl.ApplyMigrationPayload(ctx, opened, []string{migration.ModuleAccount})
	if err != nil {
		t.Fatalf("ApplyMigrationPayload failed: %v", err)
	}
	if !res.AccountImported || res.AccountEmail != "src-bob@example.com" {
		t.Fatalf("unexpected import result: %+v", res)
	}

	snap := dst.ctrl.Snapshot()
	if asString(asMap(snap["account"])["email"]) != "src-bob@example.com" {
		t.Fatalf("expected imported src-bob active, got %+v", snap["account"])
	}
	saved := asMapSlice(snap["saved_accounts"])
	if len(saved) != 2 {
		t.Fatalf("expected 2 merged saved accounts (carol + src-bob), got %d (%+v)", len(saved), saved)
	}

	// User can switch right back to Carol with Carol's credentials & cloud_project intact.
	if _, err := dst.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": carolID}); err != nil {
		t.Fatalf("switching back to preserved local carol failed: %v", err)
	}
	if gotProj, _ := dst.vault.Get("cloud_project"); asString(gotProj) != "colabone-drive-carol1" {
		t.Fatalf("expected carol cloud_project preserved after import merge, got %v", gotProj)
	}

	// Importing a 6th distinct account when destination already has 5 saved accounts must fail cleanly.
	fullDst := newTestHarness(t, false)
	for i := 1; i <= auth.COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS; i++ {
		idx := string(rune('0' + i))
		seedSavedGoogleAccountInVault(t, fullDst.vault, "sub-full-"+idx, "full"+idx+"@example.com", "Full "+idx, "tok-full-"+idx, "")
	}
	fullDst.ctrl.resetAccountStateForSwitch(nil, false)
	if _, err := fullDst.ctrl.ApplyMigrationPayload(ctx, opened, []string{migration.ModuleAccount}); !errors.Is(err, auth.ErrMaxSavedAccountsReached) {
		t.Fatalf("importing 6th distinct account = %v, want ErrMaxSavedAccountsReached", err)
	}
	if asString(asMap(fullDst.ctrl.Snapshot()["account"])["email"]) != "full5@example.com" {
		t.Fatalf("full5 must remain active after rejected import, got %+v", fullDst.ctrl.Snapshot()["account"])
	}
}

func TestColabOneControllerAccountHardening(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	aliceID := seedSavedGoogleAccountInVault(t, h.vault, "sub-alice", "alice@example.com", "Alice Chen", "tok-alice", "colabone-drive-alice01")
	bobID := seedSavedGoogleAccountInVault(t, h.vault, "sub-bob", "bob@example.com", "Bob Lin", "tok-bob", "")
	h.ctrl.resetAccountStateForSwitch(nil, false)
	h.ctrl.Update(map[string]any{
		"account": map[string]any{
			"logged_in": true,
			"email":     "bob@example.com",
			"balance":   420.5,
			"rate":      0.0,
		},
	})

	// 1. Switching to the already-active account is idempotent and preserves live balance.
	res, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": bobID})
	if err != nil || !asBool(asMap(res)["unchanged"]) {
		t.Fatalf("idempotent switch = (%+v, %v), want unchanged=true", res, err)
	}
	if bal, _ := asFloat(asMap(h.ctrl.Snapshot()["account"])["balance"]); bal != 420.5 {
		t.Fatalf("idempotent switch wiped live balance: got %v, want 420.5", bal)
	}

	// 2. Concurrent opBusy blocks switch, logout, and remove atomically.
	h.ctrl.opBusy.Store(true)
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": aliceID}); err == nil {
		t.Fatal("expected opBusy error on account.switch")
	}
	if _, err := h.ctrl.Command(ctx, "account.logout", nil); err == nil {
		t.Fatal("expected opBusy error on account.logout")
	}
	if _, err := h.ctrl.Command(ctx, "account.remove", map[string]any{"account_id": aliceID}); err == nil {
		t.Fatal("expected opBusy error on account.remove")
	}
	h.ctrl.opBusy.Store(false)

	// 3. Expired token error returned by provider.Account after switch surfaces immediately in snapshot.
	h.provider.mu.Lock()
	h.provider.accountFn = func(context.Context) (map[string]any, error) {
		return nil, mockMonitorPermanentAuthErr{msg: auth.ErrAuthExpired.Error()}
	}
	h.provider.mu.Unlock()
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": aliceID}); err != nil {
		t.Fatalf("switch to alice failed: %v", err)
	}
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		if strings.Contains(asString(h.ctrl.Snapshot()["error"]), "Google 授权已失效") {
			break
		}
		time.Sleep(15 * time.Millisecond)
	}
	if gotErr := asString(h.ctrl.Snapshot()["error"]); !strings.Contains(gotErr, "Google 授权已失效") {
		t.Fatalf("expected immediate auth expired error in snapshot after switch, got %q", gotErr)
	}
	h.provider.mu.Lock()
	h.provider.accountFn = nil
	h.provider.mu.Unlock()

	// 4. Clearing an active account's note clears Snapshot()["account"]["note"] immediately.
	if _, err := h.ctrl.Command(ctx, "account.note.save", map[string]any{
		"account_id": aliceID,
		"note":       "主力 Pro",
	}); err != nil {
		t.Fatalf("save alice note failed: %v", err)
	}
	// Switch away and back so c.data["account"]["note"] is populated from switch patch.
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": bobID}); err != nil {
		t.Fatalf("switch to bob failed: %v", err)
	}
	if _, err := h.ctrl.Command(ctx, "account.switch", map[string]any{"account_id": aliceID}); err != nil {
		t.Fatalf("switch back to alice failed: %v", err)
	}
	if gotNote := asString(asMap(h.ctrl.Snapshot()["account"])["note"]); gotNote != "主力 Pro" {
		t.Fatalf("expected active note '主力 Pro' after switch, got %q", gotNote)
	}
	if _, err := h.ctrl.Command(ctx, "account.note.save", map[string]any{
		"account_id": aliceID,
		"note":       "",
	}); err != nil {
		t.Fatalf("clear alice note failed: %v", err)
	}
	if gotNote := asString(asMap(h.ctrl.Snapshot()["account"])["note"]); gotNote != "" {
		t.Fatalf("expected cleared note removed from snapshot account, got %q", gotNote)
	}

	// 5. Migration import of sub-only minimal profile for an existing local account preserves email, name & cloud_project
	// both in vault AND in ApplyMigrationPayload result + immediate Snapshot.
	minimalPayload := &migration.ColabOneMigrationPayload{
		SchemaVersion:   1,
		IncludedModules: []string{migration.ModuleAccount},
		Account: &migration.ColabOneMigrationAccountData{
			Colab: map[string]any{
				"token":         "tok-alice-imported",
				"refresh_token": "ref-alice-imported",
				"client_id":     auth.COLABONE_OAUTH_CLIENT_ID,
				"scopes":        auth.PUBLIC_SCOPES,
			},
			GoogleProfile: map[string]string{
				"sub": "sub-alice",
			},
			CloudProject: "",
		},
	}
	migRes, err := h.ctrl.ApplyMigrationPayload(ctx, minimalPayload, []string{migration.ModuleAccount})
	if err != nil {
		t.Fatalf("ApplyMigrationPayload minimal profile failed: %v", err)
	}
	if migRes.AccountEmail != "alice@example.com" {
		t.Fatalf("expected merged AccountEmail=alice@example.com in migration result, got %q", migRes.AccountEmail)
	}
	if profVal, _ := h.vault.Get("google_profile"); asString(asMap(profVal)["name"]) != "Alice Chen" {
		t.Fatalf("expected local name preserved in active google_profile, got %+v", profVal)
	}
	if projVal, _ := h.vault.Get("cloud_project"); asString(projVal) != "colabone-drive-alice01" {
		t.Fatalf("expected local cloud_project preserved on same-account import, got %v", projVal)
	}
	snapAcct := asMap(h.ctrl.Snapshot()["account"])
	if asString(snapAcct["name"]) != "Alice Chen" || asString(snapAcct["email"]) != "alice@example.com" || asString(snapAcct["account_id"]) != aliceID {
		t.Fatalf("expected merged name/email/account_id immediately in Snapshot, got %+v", snapAcct)
	}

	// 6. auth.colab.begin / auth.colab.auto with mode="add" are rejected while runtime is running.
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "ready"}})
	if _, err := h.ctrl.Command(ctx, "auth.colab.begin", map[string]any{"mode": "add"}); !errors.Is(err, auth.ErrActiveSessionsExist) {
		t.Fatalf("auth.colab.begin(mode=add) while running = %v, want ErrActiveSessionsExist", err)
	}
	if _, err := h.ctrl.Command(ctx, "auth.colab.auto", map[string]any{"mode": "add"}); !errors.Is(err, auth.ErrActiveSessionsExist) {
		t.Fatalf("auth.colab.auto(mode=add) while running = %v, want ErrActiveSessionsExist", err)
	}
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "stopped"}})

	// 7. Overly long profile name in migration archive is rejected cleanly.
	longNamePayload := &migration.ColabOneMigrationPayload{
		SchemaVersion:   1,
		IncludedModules: []string{migration.ModuleAccount},
		Account: &migration.ColabOneMigrationAccountData{
			Colab: map[string]any{
				"token":         "tok-long",
				"refresh_token": "ref-long",
			},
			GoogleProfile: map[string]string{
				"email": "long@example.com",
				"sub":   "sub-long",
				"name":  strings.Repeat("名", 121),
			},
		},
	}
	if _, err := h.ctrl.ApplyMigrationPayload(ctx, longNamePayload, []string{migration.ModuleAccount}); err == nil || !strings.Contains(err.Error(), "超出长度限制") {
		t.Fatalf("expected profile name length error, got %v", err)
	}
}

func TestColabOneControllerCancelGoogleLogin(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	// Seed an existing active account so we can also confirm cancelling an
	// "add another account" login never disturbs the signed-in account.
	seedSavedGoogleAccountInVault(t, h.vault, "sub-alice", "alice@example.com", "Alice Chen", "tok-alice", "colabone-drive-alice01")
	h.ctrl.resetAccountStateForSwitch(nil, false)

	// 1. Cancelling while idle is an idempotent no-op.
	idleRes, err := h.ctrl.Command(ctx, "auth.colab.cancel", nil)
	if err != nil || asBool(asMap(idleRes)["cancelled"]) {
		t.Fatalf("idle auth.colab.cancel = (%+v, %v), want cancelled=false", idleRes, err)
	}

	// 2. Start a blocking Google login and verify the operation banner exposes
	// kind=google_login + cancellable=true, then cancel cleanly via auth.colab.cancel.
	entered := make(chan struct{})
	h.auth.mu.Lock()
	h.auth.loginFn = func(loginCtx context.Context, onAuthURL func(string)) error {
		if onAuthURL != nil {
			onAuthURL("https://accounts.google.com/o/oauth2/auth?state=cancel-test")
		}
		close(entered)
		<-loginCtx.Done()
		return loginCtx.Err()
	}
	h.auth.mu.Unlock()

	if _, err := h.ctrl.Command(ctx, "auth.colab.auto", map[string]any{"mode": "add"}); err != nil {
		t.Fatalf("auth.colab.auto(mode=add) failed: %v", err)
	}
	select {
	case <-entered:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for ColabLogin to start")
	}

	snap := h.ctrl.Snapshot()
	op := asMap(snap["operation"])
	if asString(op["kind"]) != "google_login" || !asBool(op["cancellable"]) || asBool(op["cancelling"]) {
		t.Fatalf("expected cancellable google_login operation, got %+v", op)
	}

	cancelRes, err := h.ctrl.Command(ctx, "auth.colab.cancel", nil)
	if err != nil || !asBool(asMap(cancelRes)["cancelled"]) {
		t.Fatalf("auth.colab.cancel = (%+v, %v), want cancelled=true", cancelRes, err)
	}

	// Wait for the background operation goroutine to clear operation + opBusy.
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		cur := h.ctrl.Snapshot()
		if cur["operation"] == nil && !h.ctrl.opBusy.Load() {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}

	after := h.ctrl.Snapshot()
	if after["operation"] != nil {
		t.Fatalf("expected operation cleared after cancel, got %+v", after["operation"])
	}
	if gotErr := asString(after["error"]); gotErr != "" {
		t.Fatalf("expected zero error banner after voluntary login cancel, got %q", gotErr)
	}
	if gotURL := asString(after["auth_url"]); gotURL != "" {
		t.Fatalf("expected auth_url cleared after cancel, got %q", gotURL)
	}
	if email := asString(asMap(after["account"])["email"]); email != "alice@example.com" {
		t.Fatalf("expected existing signed-in account preserved after cancel, got %+v", after["account"])
	}

	// 3. Re-invoking auth.colab.cancel after cancellation is a clean no-op, and
	// starting a fresh login immediately afterwards succeeds without getting stuck.
	againRes, err := h.ctrl.Command(ctx, "auth.colab.cancel", nil)
	if err != nil || asBool(asMap(againRes)["cancelled"]) {
		t.Fatalf("second auth.colab.cancel = (%+v, %v), want cancelled=false", againRes, err)
	}

	doneSecond := make(chan struct{})
	h.auth.mu.Lock()
	h.auth.loginFn = func(loginCtx context.Context, onAuthURL func(string)) error {
		close(doneSecond)
		return nil
	}
	h.auth.mu.Unlock()

	if _, err := h.ctrl.Command(ctx, "auth.colab.auto", map[string]any{"mode": "add"}); err != nil {
		t.Fatalf("subsequent auth.colab.auto after cancel failed: %v", err)
	}
	select {
	case <-doneSecond:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for subsequent auth.colab.auto")
	}
}

func TestColabOneControllerRunningGPUInfoAndReleaseManagedForClose(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	// Seed a running managed session + billing telemetry + never release mode.
	h.provider.addManagedSession("ep-close-1", "G4", "STANDARD", true)
	h.ctrl.mu.Lock()
	h.ctrl.data["runtime"] = map[string]any{"state": "ready", "id": "ep-close-1"}
	h.ctrl.data["account"] = map[string]any{"logged_in": true, "rate": 12.35}
	h.ctrl.data["settings"] = map[string]any{"release_mode": "never"}
	h.ctrl.mu.Unlock()

	info := h.ctrl.RunningGPUInfoForClose()
	if !info.HasActive || info.ManagedCount != 1 || info.Rate != 12.35 || info.ReleaseMode != "never" {
		t.Fatalf("unexpected RunningGPUInfoForClose: %+v", info)
	}

	if err := h.ctrl.ReleaseManagedForClose(ctx); err != nil {
		t.Fatalf("ReleaseManagedForClose failed: %v", err)
	}

	after := h.ctrl.RunningGPUInfoForClose()
	if after.HasActive || after.ManagedCount != 0 {
		t.Fatalf("expected no active GPU after ReleaseManagedForClose, got %+v", after)
	}
}

func TestReleaseManagedForCloseReleasesAllAndJoinsErrors(t *testing.T) {
	h := newTestHarness(t, false)
	ctx := context.Background()

	h.provider.addManagedSession("ep-close-a", "L4", "STANDARD", false)
	h.provider.addManagedSession("ep-close-b", "L4", "STANDARD", true)

	var attempted []string
	var mu sync.Mutex
	h.provider.mu.Lock()
	h.provider.releaseFn = func(ctx context.Context, endpoint string, onLog LogFunc) (map[string]any, error) {
		mu.Lock()
		attempted = append(attempted, endpoint)
		mu.Unlock()
		if endpoint == "ep-close-a" {
			return nil, errors.New("simulated release failure on ep-close-a")
		}
		h.provider.Clear(endpoint)
		return map[string]any{"ok": true}, nil
	}
	h.provider.mu.Unlock()

	startGen := h.ctrl.opGen.Load()
	err := h.ctrl.ReleaseManagedForClose(ctx)
	if err == nil || !strings.Contains(err.Error(), "simulated release failure on ep-close-a") {
		t.Fatalf("expected joined error from ep-close-a, got %v", err)
	}
	if h.ctrl.opBusy.Load() {
		t.Fatal("expected opBusy cleared after ReleaseManagedForClose")
	}
	if h.ctrl.opGen.Load() <= startGen {
		t.Fatalf("expected opGen advanced during ReleaseManagedForClose: before=%d after=%d", startGen, h.ctrl.opGen.Load())
	}
	mu.Lock()
	defer mu.Unlock()
	if len(attempted) != 2 {
		t.Fatalf("expected ReleaseManagedForClose to attempt all managed endpoints despite first error, attempted=%v", attempted)
	}
}
