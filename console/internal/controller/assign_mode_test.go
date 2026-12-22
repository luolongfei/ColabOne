package controller

import (
	"context"
	"encoding/json"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/auth"
	"github.com/luolongfei/ColabOne/console/internal/migration"
)

func TestAssignModeSettingsPersistenceAndValidation(t *testing.T) {
	h := newTestHarness(t, false)

	// Default mode is tunnel.
	if got := asString(asMap(h.ctrl.Snapshot()["settings"])["assign_mode"]); got != COLABONE_ASSIGN_MODE_TUNNEL {
		t.Fatalf("default assign_mode = %q, want %q", got, COLABONE_ASSIGN_MODE_TUNNEL)
	}

	// Reject invalid assign_mode.
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"assign_mode": "auto_magic"}); err == nil || !strings.Contains(err.Error(), "分配方式不合法") {
		t.Fatalf("expected invalid assign_mode error, got %v", err)
	}

	// Switch to public_api and verify persistence across reload.
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"assign_mode": COLABONE_ASSIGN_MODE_PUBLIC_API}); err != nil {
		t.Fatalf("save public_api failed: %v", err)
	}
	if got := asString(asMap(h.ctrl.Snapshot()["settings"])["assign_mode"]); got != COLABONE_ASSIGN_MODE_PUBLIC_API {
		t.Fatalf("snapshot assign_mode = %q, want public_api", got)
	}

	reloaded := NewColabOneController(ColabOneControllerConfig{
		Root:           h.configDir,
		ConfigDir:      h.configDir,
		Background:     false,
		Vault:          h.vault,
		Auth:           h.auth,
		Provider:       h.provider,
		ServiceBundler: h.bundler,
	})
	defer reloaded.Close()
	if got := asString(asMap(reloaded.Snapshot()["settings"])["assign_mode"]); got != COLABONE_ASSIGN_MODE_PUBLIC_API {
		t.Fatalf("reloaded assign_mode = %q, want public_api", got)
	}

	// Validate & normalize web_takeover_authuser (accepts "authuser=3", "3", email, and "").
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"web_takeover_authuser": "authuser=3"}); err != nil {
		t.Fatalf("save authuser=3 failed: %v", err)
	}
	gotAuthUser := asString(asMap(h.ctrl.Snapshot()["settings"])["web_takeover_authuser"])
	if gotAuthUser != "3" {
		t.Fatalf("normalized web_takeover_authuser = %q, want 3", gotAuthUser)
	}
	if gotURL := buildColabOneWebTakeoverURL(gotAuthUser); gotURL != "https://colab.research.google.com/?authuser=3#create=true" {
		t.Fatalf("unexpected takeover URL: %q", gotURL)
	}
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"web_takeover_authuser": "authuser=bad&x=1"}); err == nil || !strings.Contains(err.Error(), "浏览器账号参数不合法") {
		t.Fatalf("expected invalid web_takeover_authuser error, got %v", err)
	}
}

func TestRuntimeStartForwardsAssignModeAndBlocksShareInWebTakeover(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	_ = h.vault.Set("google_profile", map[string]any{"email": "owner@example.com"})

	var mu sync.Mutex
	var seenOpts ColabOneStartOptions
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		mu.Lock()
		seenOpts = opts
		mu.Unlock()
		return map[string]any{"endpoint": "m-s-pub1", "gpu": gpu}, nil
	}

	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"assign_mode": COLABONE_ASSIGN_MODE_PUBLIC_API}); err != nil {
		t.Fatalf("save assign_mode failed: %v", err)
	}
	if _, err := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{"gpu": "L4"}); err != nil {
		t.Fatalf("runtime.start failed: %v", err)
	}
	waitIdle(t, h.ctrl)
	mu.Lock()
	gotMode := seenOpts.AssignMode
	mu.Unlock()
	if gotMode != COLABONE_ASSIGN_MODE_PUBLIC_API {
		t.Fatalf("provider.Start received AssignMode=%q, want public_api", gotMode)
	}

	// Switch to web_takeover -> dedicated share start MUST be rejected cleanly (no fallback).
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"assign_mode": COLABONE_ASSIGN_MODE_WEB_TAKEOVER}); err != nil {
		t.Fatalf("save web_takeover failed: %v", err)
	}
	_, shareErr := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{
		"gpu":                 "L4",
		"_share_id":           "0123456789ab",
		"_share_start_token":  strings.Repeat("a", 32),
		"_share_release_mode": "idle",
		"_share_idle_minutes": 15,
	})
	if shareErr == nil || !strings.Contains(shareErr.Error(), "网页版开机接管") {
		t.Fatalf("expected share start rejection under web_takeover, got %v", shareErr)
	}
}

func TestRuntimeStartWebTakeoverOperationStateAndCancel(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	_ = h.vault.Set("google_profile", map[string]any{"email": "takeover@example.com"})
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{
		"assign_mode":           COLABONE_ASSIGN_MODE_WEB_TAKEOVER,
		"web_takeover_authuser": "authuser=3",
	}); err != nil {
		t.Fatalf("save web_takeover failed: %v", err)
	}

	startedCh := make(chan struct{})
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		if opts.OnRetryState != nil {
			opts.OnRetryState(map[string]any{
				"web_takeover_waiting": true,
				"web_takeover_url":     buildColabOneWebTakeoverURL(opts.WebTakeoverAuthUser),
				"web_takeover_email":   opts.AccountEmail,
			})
		}
		close(startedCh)
		<-opts.CancelEvent.Chan()
		return nil, &ColabOneOperationCancelled{Message: "已取消 GPU 分配", Source: "GPU"}
	}

	startRes, err := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{"gpu": "G4"})
	if err != nil {
		t.Fatalf("runtime.start web_takeover failed: %v", err)
	}
	if !asBool(asMap(startRes)["web_takeover_waiting"]) {
		t.Fatalf("expected runtime.start result web_takeover_waiting=true when starting fresh, got %#v", startRes)
	}
	if gotURL := asString(asMap(startRes)["web_takeover_url"]); gotURL != "https://colab.research.google.com/?authuser=3#create=true" {
		t.Fatalf("expected runtime.start web_takeover_url with authuser=3, got %q", gotURL)
	}
	<-startedCh

	op := asMap(h.ctrl.Snapshot()["operation"])
	if !asBool(op["web_takeover_waiting"]) {
		t.Fatalf("expected web_takeover_waiting=true in operation, got %#v", op)
	}
	if asString(op["web_takeover_url"]) != "https://colab.research.google.com/?authuser=3#create=true" {
		t.Fatalf("expected operation web_takeover_url with authuser=3, got %#v", op["web_takeover_url"])
	}
	// Updating web_takeover_authuser while waiting MUST live-update operation.web_takeover_url.
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"web_takeover_authuser": "5"}); err != nil {
		t.Fatalf("live update web_takeover_authuser failed: %v", err)
	}
	if gotLiveURL := asString(asMap(h.ctrl.Snapshot()["operation"])["web_takeover_url"]); gotLiveURL != "https://colab.research.google.com/?authuser=5#create=true" {
		t.Fatalf("expected live updated operation web_takeover_url with authuser=5, got %q", gotLiveURL)
	}
	if asString(op["web_takeover_email"]) != "takeover@example.com" {
		t.Fatalf("expected web_takeover_email propagated, got %#v", op["web_takeover_email"])
	}

	res, err := h.ctrl.Command(context.Background(), "runtime.start.cancel", nil)
	if err != nil || !asBool(asMap(res)["cancelled"]) {
		t.Fatalf("runtime.start.cancel failed: err=%v res=%#v", err, res)
	}
	waitIdle(t, h.ctrl)

	// When a managed session is already saved in vault and new=false, runtime.start
	// reconnects rather than immediately launching Colab Web UI.
	_ = h.vault.Set("runtime_sessions", map[string]any{
		"m-s-existing1": map[string]any{"endpoint": "m-s-existing1", "accelerator": "L4"},
	})
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		return map[string]any{"endpoint": "m-s-existing1", "gpu": "L4"}, nil
	}
	reconnectRes, err := h.ctrl.Command(context.Background(), "runtime.start", map[string]any{"gpu": "G4"})
	if err != nil {
		t.Fatalf("runtime.start reconnect failed: %v", err)
	}
	if asBool(asMap(reconnectRes)["web_takeover_waiting"]) {
		t.Fatalf("expected runtime.start reconnect NOT to set web_takeover_waiting=true, got %#v", reconnectRes)
	}
	waitIdle(t, h.ctrl)
}

func TestRuntimeAdopt_RemoteColabOneGuardAndForceAdopt(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})

	// Seed an external observation marking m-s-other1 as remote_colabone.
	h.ctrl.monitorMu.Lock()
	h.ctrl.externalObservations["m-s-other1"] = map[string]any{
		"source": "remote_colabone",
	}
	h.ctrl.monitorMu.Unlock()

	h.ctrl.mu.Lock()
	h.ctrl.data["account"] = map[string]any{
		"logged_in": true,
		"instances": []map[string]any{
			{"id": "m-s-other1", "managed": false, "accelerator": "L4", "variant": "GPU", "shape": "STANDARD"},
		},
	}
	h.ctrl.mu.Unlock()

	// Snapshot must annotate remote_colabone: true on the external instance card.
	insts := asMapSlice(asMap(h.ctrl.Snapshot()["account"])["instances"])
	if len(insts) != 1 || !asBool(insts[0]["remote_colabone"]) {
		t.Fatalf("expected remote_colabone=true on external instance, got %#v", insts)
	}

	// Without force: true, runtime.adopt MUST require confirmation.
	if _, err := h.ctrl.Command(context.Background(), "runtime.adopt", map[string]any{"endpoint": "m-s-other1"}); err == nil || !strings.Contains(err.Error(), "另一台 ColabOne") {
		t.Fatalf("expected remote_colabone confirmation guard error, got %v", err)
	}

	// With force: true, runtime.adopt calls provider.Start with AdoptEndpoint="m-s-other1".
	var mu sync.Mutex
	var adoptedEP string
	h.provider.startFn = func(ctx context.Context, gpu string, notify func(string), opts ColabOneStartOptions) (map[string]any, error) {
		mu.Lock()
		adoptedEP = opts.AdoptEndpoint
		mu.Unlock()
		return map[string]any{"endpoint": opts.AdoptEndpoint, "gpu": "L4"}, nil
	}
	if _, err := h.ctrl.Command(context.Background(), "runtime.adopt", map[string]any{"endpoint": "m-s-other1", "force": true}); err != nil {
		t.Fatalf("runtime.adopt with force=true failed: %v", err)
	}
	waitIdle(t, h.ctrl)
	mu.Lock()
	gotEP := adoptedEP
	mu.Unlock()
	if gotEP != "m-s-other1" {
		t.Fatalf("expected provider.Start AdoptEndpoint=m-s-other1, got %q", gotEP)
	}
	_ = time.Millisecond
}

type probingMockProvider struct {
	*mockProvider
	probeFn func(ctx context.Context, endpoint string) (bool, error)
}

func (p *probingMockProvider) ProbeExternalRemoteColabOne(ctx context.Context, endpoint string) (bool, error) {
	if p.probeFn != nil {
		return p.probeFn(ctx, endpoint)
	}
	return false, nil
}

func TestRuntimeAdopt_ProbesUnobservedExternalRemoteColabOne(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})

	probed := false
	h.ctrl.provider = &probingMockProvider{
		mockProvider: h.provider,
		probeFn: func(ctx context.Context, endpoint string) (bool, error) {
			probed = true
			return endpoint == "m-s-unobserved", nil
		},
	}

	// externalObservations is intentionally empty (user never opened Resource Monitor).
	_, err := h.ctrl.Command(context.Background(), "runtime.adopt", map[string]any{"endpoint": "m-s-unobserved"})
	if err == nil || !strings.Contains(err.Error(), "另一台 ColabOne") {
		t.Fatalf("expected live probe confirmation guard error, got %v", err)
	}
	if !probed {
		t.Fatal("expected ExternalRemoteColabOneProber to be invoked for unobserved endpoint")
	}
}

func TestOneShotStart_RejectedUnderWebTakeoverWhenStopped(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	h.auth.driveScope = true
	if _, err := h.ctrl.Command(context.Background(), "settings.save", map[string]any{"assign_mode": COLABONE_ASSIGN_MODE_WEB_TAKEOVER}); err != nil {
		t.Fatalf("save web_takeover failed: %v", err)
	}

	_, err := h.ctrl.Command(context.Background(), "comfyui.one_shot.start", map[string]any{
		"workflow_id":   "wf-1",
		"workflow_name": "Test Workflow",
	})
	if err == nil || !strings.Contains(err.Error(), "网页版开机接管") {
		t.Fatalf("expected clean rejection for one-shot auto-start in web_takeover mode, got %v", err)
	}
}

func TestMigrationPreservesAssignModeAndIsolatesColabPublicAPIProject(t *testing.T) {
	srcDir := t.TempDir()
	srcVault := NewColabOneMemoryVault()
	src := NewColabOneController(ColabOneControllerConfig{
		ConfigDir: srcDir,
		Vault:     srcVault,
	})
	defer src.Close()

	_ = srcVault.Set("colab", map[string]any{
		"token":         "ya29.acct-b",
		"refresh_token": "1//refresh-b",
		"client_id":     auth.COLABONE_OAUTH_CLIENT_ID,
		"scopes":        auth.PUBLIC_SCOPES,
	})
	_ = srcVault.Set("google_profile", map[string]string{
		"email": "bob@example.com",
		"sub":   "sub-bob",
	})
	if _, err := src.SaveSettings(context.Background(), map[string]any{
		"assign_mode":           COLABONE_ASSIGN_MODE_PUBLIC_API,
		"web_takeover_authuser": "authuser=4",
	}); err != nil {
		t.Fatalf("SaveSettings: %v", err)
	}
	payload, err := src.ExportMigrationPayload([]string{migration.ModuleAccount, migration.ModuleSettings}, "v0.1.57", "linux", nil)
	if err != nil {
		t.Fatalf("ExportMigrationPayload: %v", err)
	}

	// Target machine currently has Account A active with its own colab_public_api_project.
	dstDir := t.TempDir()
	dstVault := NewColabOneMemoryVault()
	dstAuth := auth.NewColabOneAuth(&migrationAuthVaultAdapter{v: dstVault})
	_ = dstVault.Set("colab", &auth.ColabOneCredentials{
		Token:        "ya29.acct-a",
		RefreshToken: "1//refresh-a",
		ClientID:     auth.COLABONE_OAUTH_CLIENT_ID,
		Scopes:       auth.PUBLIC_SCOPES,
	})
	_ = dstVault.Set("google_profile", map[string]string{
		"email": "alice@example.com",
		"sub":   "sub-alice",
	})
	_ = dstVault.Set(auth.VaultColabPublicAPIProjectKey(), "colabone-drive-alice12345")

	dst := NewColabOneController(ColabOneControllerConfig{
		ConfigDir: dstDir,
		Vault:     dstVault,
		Auth:      &migrationAuthAdapter{mockAuth: newMockAuth(), a: dstAuth},
	})
	defer dst.Close()

	if _, err := dst.ApplyMigrationPayload(context.Background(), payload, []string{migration.ModuleAccount, migration.ModuleSettings}); err != nil {
		t.Fatalf("ApplyMigrationPayload: %v", err)
	}

	// 1) assign_mode and web_takeover_authuser MUST be preserved across migration import.
	if got := asString(asMap(dst.Snapshot()["settings"])["assign_mode"]); got != COLABONE_ASSIGN_MODE_PUBLIC_API {
		t.Fatalf("expected migrated assign_mode=%q, got %q", COLABONE_ASSIGN_MODE_PUBLIC_API, got)
	}
	if got := asString(asMap(dst.Snapshot()["settings"])["web_takeover_authuser"]); got != "4" {
		t.Fatalf("expected migrated web_takeover_authuser=4, got %q", got)
	}
	// 2) Active colab_public_api_project MUST NOT leak Account A's project onto imported Account B.
	if leaked, exists := dstVault.Get(auth.VaultColabPublicAPIProjectKey()); exists && asString(leaked) != "" {
		t.Fatalf("Account A colab_public_api_project leaked onto Account B: %v", leaked)
	}
	// 3) Switching back to preserved Account A MUST restore Alice's colab_public_api_project.
	aliceID := auth.ColabOneAccountID("sub-alice", "alice@example.com")
	if _, err := dstAuth.SwitchAccount(aliceID); err != nil {
		t.Fatalf("SwitchAccount back to Alice failed: %v", err)
	}
	if restored, ok := dstVault.Get(auth.VaultColabPublicAPIProjectKey()); !ok || asString(restored) != "colabone-drive-alice12345" {
		t.Fatalf("expected Alice's colab_public_api_project restored, got (%v, %v)", restored, ok)
	}
}

type migrationAuthVaultAdapter struct {
	v *ColabOneMemoryVault
}

func (a *migrationAuthVaultAdapter) GetJSON(name string, dest any) (bool, error) {
	val, ok := a.v.Get(name)
	if !ok {
		return false, nil
	}
	raw, err := json.Marshal(val)
	if err != nil {
		return false, err
	}
	if err := json.Unmarshal(raw, dest); err != nil {
		return false, err
	}
	return true, nil
}
func (a *migrationAuthVaultAdapter) Set(name string, value any) error { return a.v.Set(name, value) }
func (a *migrationAuthVaultAdapter) Delete(name string) error         { return a.v.Delete(name) }

type migrationAuthAdapter struct {
	*mockAuth
	a *auth.ColabOneAuth
}

func (m *migrationAuthAdapter) ResetAccountState() { m.a.ResetAccountState() }
func (m *migrationAuthAdapter) SavedAccounts() ([]auth.ColabOneSavedAccount, string) {
	return m.a.SavedAccounts()
}
func (m *migrationAuthAdapter) SwitchAccount(accountID string) (*auth.ColabOneSavedAccount, error) {
	return m.a.SwitchAccount(accountID)
}
func (m *migrationAuthAdapter) Logout() (string, error) { return m.a.Logout() }
func (m *migrationAuthAdapter) RemoveAccount(accountID string) (string, bool, error) {
	return m.a.RemoveAccount(accountID)
}
func (m *migrationAuthAdapter) SaveAccountNote(accountID, note string) (*auth.ColabOneSavedAccount, error) {
	return m.a.SaveAccountNote(accountID, note)
}
func (m *migrationAuthAdapter) PlanAccountImportMerge(profile map[string]string, cloudProject string) (*auth.ColabOneAccountImportPlan, error) {
	return m.a.PlanAccountImportMerge(profile, cloudProject)
}

type publicAPIQuotaMockAuth struct {
	*mockAuth
	status   map[string]any
	ensureFn func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error)
}

func (a *publicAPIQuotaMockAuth) ColabPublicAPIQuotaStatus() map[string]any {
	return a.status
}

func (a *publicAPIQuotaMockAuth) EnsureColabPublicAPIQuotaProject(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
	if a.ensureFn != nil {
		return a.ensureFn(ctx, forceRefresh, onLog)
	}
	return "", "gcp_tos_required", nil
}

func TestPublicAPISetupQuotaCommandAndSnapshotFlags(t *testing.T) {
	h := newTestHarness(t, false)
	_ = h.vault.Set("colab", map[string]any{"token": "tok"})
	pqAuth := &publicAPIQuotaMockAuth{
		mockAuth: h.auth,
		status:   map[string]any{"ready": false, "reason": "gcp_tos_required"},
	}
	var seenForce []bool
	pqAuth.ensureFn = func(ctx context.Context, forceRefresh bool, onLog LogFunc) (string, string, error) {
		seenForce = append(seenForce, forceRefresh)
		if len(seenForce) == 1 {
			return "", "gcp_tos_required", nil
		}
		pqAuth.status = map[string]any{"ready": true, "reason": "ready", "project_id": "colabone-drive-abc1234567"}
		return "colabone-drive-abc1234567", "created_colabone_project", nil
	}
	h.ctrl.auth = pqAuth

	// Initial snapshot exposes gcp_tos_required so UI renders inline setup guidance.
	snap0 := h.ctrl.Snapshot()
	setup0 := asMap(snap0["setup"])
	if setup0["public_api_quota_ready"] != false || setup0["public_api_quota_reason"] != "gcp_tos_required" {
		t.Fatalf("unexpected initial public API setup flags: %#v", setup0)
	}

	// First public_api.setup_quota surfaces ToS error and forces refresh.
	if _, err := h.ctrl.Command(context.Background(), "public_api.setup_quota", nil); err != nil {
		t.Fatalf("public_api.setup_quota command failed: %v", err)
	}
	waitIdle(t, h.ctrl)
	snap1 := h.ctrl.Snapshot()
	if !strings.Contains(asString(snap1["error"]), "服务条款") {
		t.Fatalf("expected ToS guidance error, got %q", snap1["error"])
	}

	// Second public_api.setup_quota after ToS acceptance succeeds and marks ready.
	if _, err := h.ctrl.Command(context.Background(), "public_api.setup_quota", nil); err != nil {
		t.Fatalf("second public_api.setup_quota command failed: %v", err)
	}
	waitIdle(t, h.ctrl)
	snap2 := h.ctrl.Snapshot()
	if asString(snap2["error"]) != "" {
		t.Fatalf("expected no error after ToS accepted, got %q", snap2["error"])
	}
	setup2 := asMap(snap2["setup"])
	if setup2["public_api_quota_ready"] != true || setup2["public_api_quota_reason"] != "ready" {
		t.Fatalf("expected public_api_quota_ready=true, got %#v", setup2)
	}
	if len(seenForce) != 2 || !seenForce[0] || !seenForce[1] {
		t.Fatalf("expected forceRefresh=true on both checks, got %v", seenForce)
	}
}
