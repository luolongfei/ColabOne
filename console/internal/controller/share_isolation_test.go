package controller

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
	"github.com/luolongfei/ColabOne/console/internal/live"
)

const (
	testShareIDA = "0123456789ab"
	testShareIDB = "0123456789cd"
)

func TestShareAIProviderIsolationSSRFAndCleanup(t *testing.T) {
	ctx := context.Background()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/v1/models" && r.Method == http.MethodGet {
			_, _ = w.Write([]byte(`{"data":[{"id":"gpt-5-nano"},{"id":"gpt-image-2"}]}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	ctrl, _, vault := newLiveStudioTestController(t, nil)

	// 1. Save host provider config.
	hostSecret := "sk-host-only-secret-1111"
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    srv.URL + "/v1",
		"api_key":     hostSecret,
		"text_model":  "gpt-5-nano",
		"image_model": "gpt-image-2",
	}); err != nil {
		t.Fatalf("host save failed: %v", err)
	}

	// 2. Reject invalid share scope IDs (path traversal guard).
	if _, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{"_share_id": "../escape"}); err == nil {
		t.Fatal("expected invalid _share_id to be rejected")
	}

	// 3. Guest shareA MUST NOT see host credentials.
	getA, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{"_share_id": testShareIDA})
	if err != nil {
		t.Fatalf("shareA get failed: %v", err)
	}
	oaA := asMap(asMap(asMap(getA)["providers"])["openai"])
	if asBool(oaA["configured"]) || asBool(oaA["has_api_key"]) {
		t.Fatalf("shareA leaked host provider state: %#v", oaA)
	}

	// 4. Guest SSRF protection (_forbid_loopback=true) blocks loopback & private metadata URLs.
	for _, blockedURL := range []string{
		"http://127.0.0.1:8080/v1",
		"http://localhost:3232/v1",
		"http://169.254.169.254/latest/meta-data",
		"http://10.0.0.1/v1",
		"http://192.168.1.5/v1",
	} {
		if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
			"_share_id":        testShareIDA,
			"_forbid_loopback": true,
			"provider_id":      "openai",
			"base_url":         blockedURL,
			"api_key":          "sk-guest-ssrf-test",
			"text_model":       "gpt-5-nano",
			"image_model":      "gpt-image-2",
		}); err == nil {
			t.Fatalf("expected _forbid_loopback=true to reject %q", blockedURL)
		}
	}

	// 5. Save distinct secrets for shareA and shareB (using HTTPS public URLs, no live network call on save).
	secretA := "sk-shareA-isolated-aaaa"
	secretB := "sk-shareB-isolated-bbbb"
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"_share_id":        testShareIDA,
		"_forbid_loopback": true,
		"provider_id":      "openai",
		"base_url":         "https://api.openai.com/v1",
		"api_key":          secretA,
		"text_model":       "gpt-5-nano",
		"image_model":      "gpt-image-2",
	}); err != nil {
		t.Fatalf("shareA save failed: %v", err)
	}
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"_share_id":        testShareIDB,
		"_forbid_loopback": true,
		"provider_id":      "volcengine",
		"base_url":         "https://ark.cn-beijing.volces.com/api/v3",
		"api_key":          secretB,
		"image_model":      "doubao-seedream-5-0-260128",
	}); err != nil {
		t.Fatalf("shareB save failed: %v", err)
	}

	// Verify strict cross-share isolation & host snapshot isolation.
	getB, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{"_share_id": testShareIDB})
	if err != nil {
		t.Fatalf("shareB get failed: %v", err)
	}
	bProviders := asMap(asMap(getB)["providers"])
	if asBool(asMap(bProviders["openai"])["configured"]) {
		t.Fatalf("shareB leaked shareA openai config: %#v", bProviders)
	}
	if !asBool(asMap(bProviders["volcengine"])["configured"]) {
		t.Fatalf("shareB missing own volcengine config: %#v", bProviders)
	}

	snapRaw, _ := json.Marshal(ctrl.Snapshot())
	if strings.Contains(string(snapRaw), secretA) || strings.Contains(string(snapRaw), secretB) || strings.Contains(string(snapRaw), hostSecret) {
		t.Fatal("host snapshot leaked raw provider secret")
	}

	// 6. Verify share.guest_config.summary exposes only masked summary + model count.
	sumRes, err := ctrl.Command(ctx, "share.guest_config.summary", map[string]any{"_share_id": testShareIDA})
	if err != nil {
		t.Fatalf("share.guest_config.summary failed: %v", err)
	}
	sumBytes, _ := json.Marshal(sumRes)
	if strings.Contains(string(sumBytes), secretA) {
		t.Fatalf("guest_config.summary leaked raw secretA: %s", string(sumBytes))
	}
	sumMap := asMap(sumRes)
	if !asBool(asMap(asMap(sumMap["ai_providers"])["openai"])["configured"]) {
		t.Fatalf("expected shareA openai configured in guest_config.summary: %#v", sumMap)
	}

	// 7. Clearing host provider must NOT affect shareA.
	if _, err := ctrl.Command(ctx, "ai.providers.clear", map[string]any{"provider_id": "openai"}); err != nil {
		t.Fatalf("host clear failed: %v", err)
	}
	if _, ok := vault.Get(aiProvidersVaultKeyForScope(testShareIDA)); !ok {
		t.Fatal("clearing host provider unexpectedly deleted shareA vault entry")
	}

	// 8. share.cleanup purges shareA vault key without affecting shareB.
	if _, err := ctrl.Command(ctx, "share.cleanup", map[string]any{"_share_id": testShareIDA}); err != nil {
		t.Fatalf("share.cleanup failed: %v", err)
	}
	if _, ok := vault.Get(aiProvidersVaultKeyForScope(testShareIDA)); ok {
		t.Fatal("share.cleanup did not delete shareA vault entry")
	}
	if _, ok := vault.Get(aiProvidersVaultKeyForScope(testShareIDB)); !ok {
		t.Fatal("share.cleanup deleted unrelated shareB vault entry")
	}
}

func TestShareFashionModelLibraryIsolationAndCleanup(t *testing.T) {
	ctx := context.Background()
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	imgData := makeTestPNGDataURL(t, 64, 128, 220)

	// Save a host model first.
	hostSave, err := ctrl.Command(ctx, "fashion.models.save", map[string]any{
		"name":     "Host Model",
		"audience": "adult_female",
		"views": []any{
			map[string]any{"role": "front", "data_url": imgData},
		},
	})
	if err != nil {
		t.Fatalf("host fashion.models.save failed: %v", err)
	}
	hostID := asString(asMap(asMap(hostSave)["model"])["id"])
	if hostID == "" {
		t.Fatalf("missing host model id: %#v", hostSave)
	}

	// ShareA list MUST be empty (never inherits host models).
	listA, err := ctrl.Command(ctx, "fashion.models.list", map[string]any{"_share_id": testShareIDA})
	if err != nil {
		t.Fatalf("shareA fashion.models.list failed: %v", err)
	}
	if len(asAnySlice(asMap(listA)["models"])) != 0 {
		t.Fatalf("shareA leaked host models: %#v", listA)
	}

	// Save a model into shareA.
	saveA, err := ctrl.Command(ctx, "fashion.models.save", map[string]any{
		"_share_id": testShareIDA,
		"name":      "Guest Model A",
		"audience":  "adult_female",
		"views": []any{
			map[string]any{"role": "front", "data_url": imgData},
		},
	})
	if err != nil {
		t.Fatalf("shareA fashion.models.save failed: %v", err)
	}
	modelAID := asString(asMap(asMap(saveA)["model"])["id"])
	if modelAID == "" {
		t.Fatalf("missing shareA model id: %#v", saveA)
	}

	// Verify directory isolation on disk.
	shareDir := filepath.Join(ctrl.ConfigDir(), "share-fashion-models", testShareIDA)
	if _, err := os.Stat(shareDir); err != nil {
		t.Fatalf("expected isolated share model dir %s: %v", shareDir, err)
	}

	// Host list MUST NOT see shareA model; shareB list MUST NOT see shareA model.
	hostList, err := ctrl.Command(ctx, "fashion.models.list", map[string]any{})
	if err != nil {
		t.Fatalf("host fashion.models.list failed: %v", err)
	}
	if len(asAnySlice(asMap(hostList)["models"])) != 1 {
		t.Fatalf("expected only 1 host model, got %#v", hostList)
	}
	listB, err := ctrl.Command(ctx, "fashion.models.list", map[string]any{"_share_id": testShareIDB})
	if err != nil {
		t.Fatalf("shareB fashion.models.list failed: %v", err)
	}
	if len(asAnySlice(asMap(listB)["models"])) != 0 {
		t.Fatalf("shareB saw shareA models: %#v", listB)
	}

	// shareA cannot read host model asset, can read its own asset.
	if _, err := ctrl.Command(ctx, "fashion.models.asset", map[string]any{
		"_share_id": testShareIDA,
		"id":        hostID,
		"role":      "front",
	}); err == nil {
		t.Fatal("shareA unexpectedly accessed host model asset")
	}
	assetA, err := ctrl.Command(ctx, "fashion.models.asset", map[string]any{
		"_share_id": testShareIDA,
		"id":        modelAID,
		"role":      "front",
	})
	if err != nil || !strings.HasPrefix(asString(asMap(assetA)["data_url"]), "data:image/") {
		t.Fatalf("shareA own asset read failed: err=%v res=%#v", err, assetA)
	}

	// guest_config.summary reports model_count=1.
	sumRes, err := ctrl.Command(ctx, "share.guest_config.summary", map[string]any{"_share_id": testShareIDA})
	if err != nil {
		t.Fatalf("guest_config.summary failed: %v", err)
	}
	if got, _ := asInt(asMap(sumRes)["model_count"]); got != 1 {
		t.Fatalf("expected model_count=1, got %#v", sumRes)
	}

	// share.cleanup removes shareA directory while leaving host model untouched.
	if _, err := ctrl.Command(ctx, "share.cleanup", map[string]any{"_share_id": testShareIDA}); err != nil {
		t.Fatalf("share.cleanup failed: %v", err)
	}
	if _, err := os.Stat(shareDir); !os.IsNotExist(err) {
		t.Fatalf("expected shareA model dir removed after cleanup, err=%v", err)
	}
	hostListAfter, _ := ctrl.Command(ctx, "fashion.models.list", map[string]any{})
	if len(asAnySlice(asMap(hostListAfter)["models"])) != 1 {
		t.Fatalf("host models affected by share cleanup: %#v", hostListAfter)
	}
}

func TestShareHostAPIKeyAuthorizationZeroLeakAndOverride(t *testing.T) {
	ctx := context.Background()
	hostSecret := "sk-admin-super-secret-xyz987654"
	maskedHostSecret := live.MaskColabOneSecret(hostSecret)
	var adminHits atomic.Int32
	var attackerHits atomic.Int32
	var forceUpstreamError atomic.Bool

	adminSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		adminHits.Add(1)
		if r.Header.Get("Authorization") != "Bearer "+hostSecret {
			w.WriteHeader(http.StatusUnauthorized)
			_, _ = w.Write([]byte(`{"error":{"message":"bad auth"}}`))
			return
		}
		if forceUpstreamError.Load() {
			w.WriteHeader(http.StatusBadGateway)
			_, _ = w.Write([]byte(`{"error":{"message":"upstream failure for ` + hostSecret + ` via ` + r.Host + `"}}`))
			return
		}
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/v1/models" && r.Method == http.MethodGet {
			_, _ = w.Write([]byte(`{"data":[{"id":"gpt-5-nano"},{"id":"gpt-image-2"}]}`))
			return
		}
		if r.URL.Path == "/v1/chat/completions" && r.Method == http.MethodPost {
			_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"{\"chips\":[\"studio portrait, natural lighting\",\"minimalist editorial\"]}"}}]}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer adminSrv.Close()

	attackerSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		attackerHits.Add(1)
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"data":[]}`))
	}))
	defer attackerSrv.Close()

	ctrl, _, _ := newLiveStudioTestController(t, nil)

	// 1. Default global policy MUST be fail-closed (false).
	initSnap := ctrl.Snapshot()
	if asBool(asMap(initSnap["settings"])["allow_share_host_ai_keys"]) {
		t.Fatalf("expected allow_share_host_ai_keys default=false, got %#v", initSnap["settings"])
	}
	hostGetBefore, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{})
	if err != nil {
		t.Fatalf("host ai.providers.get failed: %v", err)
	}
	if asBool(asMap(hostGetBefore)["allow_share_host_ai_keys"]) {
		t.Fatalf("expected ai.providers.get allow_share_host_ai_keys=false by default: %#v", hostGetBefore)
	}

	// Reject non-boolean allow_share_host_ai_keys in settings.save.
	if _, err := ctrl.Command(ctx, "settings.save", map[string]any{"allow_share_host_ai_keys": "yes"}); err == nil {
		t.Fatal("expected non-boolean allow_share_host_ai_keys to be rejected")
	}

	// 2. Admin configures OpenAI with custom server URL + secret.
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    adminSrv.URL + "/v1",
		"api_key":     hostSecret,
		"text_model":  "gpt-5-nano",
		"image_model": "gpt-image-2",
	}); err != nil {
		t.Fatalf("host ai.providers.save failed: %v", err)
	}

	// 3. Global switch OFF + per-share allow ON -> MUST still be blocked.
	getBlockedByGlobal, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
	})
	if err != nil {
		t.Fatalf("shareA get blocked-by-global failed: %v", err)
	}
	oaBlocked := asMap(asMap(asMap(getBlockedByGlobal)["providers"])["openai"])
	if asBool(oaBlocked["configured"]) || asBool(oaBlocked["using_host_key"]) || asBool(oaBlocked["has_api_key"]) {
		t.Fatalf("global OFF must block host key fallback: %#v", oaBlocked)
	}
	if _, err := ctrl.Command(ctx, "ai.prompts.generate", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"mode":                 "inspirations",
	}); err == nil {
		t.Fatal("expected ai.prompts.generate to fail while global switch is OFF")
	}

	// 4. Enable admin global switch -> share WITHOUT per-share permission STILL blocked.
	if _, err := ctrl.Command(ctx, "settings.save", map[string]any{"allow_share_host_ai_keys": true}); err != nil {
		t.Fatalf("enable allow_share_host_ai_keys failed: %v", err)
	}
	if !asBool(asMap(ctrl.Snapshot()["settings"])["allow_share_host_ai_keys"]) {
		t.Fatal("expected snapshot settings.allow_share_host_ai_keys=true after save")
	}
	getShareNotAllowed, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{
		"_share_id":            testShareIDB,
		"_allow_host_api_keys": false,
	})
	if err != nil {
		t.Fatalf("shareB get failed: %v", err)
	}
	oaB := asMap(asMap(asMap(getShareNotAllowed)["providers"])["openai"])
	if asBool(oaB["configured"]) || asBool(oaB["using_host_key"]) {
		t.Fatalf("shareB without per-share permission must not use host key: %#v", oaB)
	}

	// 5. Authorized share (global ON + per-share ON) sees redacted readiness with ZERO key or custom URL leakage!
	getAllowed, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
	})
	if err != nil {
		t.Fatalf("shareA get allowed failed: %v", err)
	}
	rawAllowed, _ := json.Marshal(getAllowed)
	for _, forbidden := range []string{hostSecret, maskedHostSecret, hostSecret[:8], hostSecret[len(hostSecret)-6:], adminSrv.URL} {
		if forbidden != "" && strings.Contains(string(rawAllowed), forbidden) {
			t.Fatalf("ai.providers.get leaked forbidden value %q in payload: %s", forbidden, string(rawAllowed))
		}
	}
	oaAllowed := asMap(asMap(asMap(getAllowed)["providers"])["openai"])
	if !asBool(oaAllowed["configured"]) || !asBool(oaAllowed["prompt_ready"]) || !asBool(oaAllowed["image_ready"]) ||
		!asBool(oaAllowed["using_host_key"]) || !asBool(oaAllowed["host_key_available"]) {
		t.Fatalf("expected authorized share to be ready via host key: %#v", oaAllowed)
	}
	if asBool(oaAllowed["has_api_key"]) || asString(oaAllowed["masked_api_key"]) != "" {
		t.Fatalf("expected zero masked/has_api_key when using host key: %#v", oaAllowed)
	}
	if asString(oaAllowed["base_url"]) != "https://api.openai.com/v1" {
		t.Fatalf("expected default public base_url (never custom admin URL), got %q", asString(oaAllowed["base_url"]))
	}

	// Verify share.guest_config.summary exposes using_host_key status without leaking host secret or custom URL.
	sumAllowed, err := ctrl.Command(ctx, "share.guest_config.summary", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
	})
	if err != nil {
		t.Fatalf("share.guest_config.summary failed: %v", err)
	}
	rawSum, _ := json.Marshal(sumAllowed)
	for _, forbidden := range []string{hostSecret, maskedHostSecret, adminSrv.URL} {
		if forbidden != "" && strings.Contains(string(rawSum), forbidden) {
			t.Fatalf("guest_config.summary leaked forbidden value %q: %s", forbidden, string(rawSum))
		}
	}
	sumMap := asMap(sumAllowed)
	if !asBool(sumMap["host_global_allowed"]) || !asBool(sumMap["host_openai_configured"]) ||
		!asBool(asMap(asMap(sumMap["effective_ai_providers"])["openai"])["using_host_key"]) {
		t.Fatalf("unexpected guest_config.summary host key fields: %#v", sumMap)
	}

	// 6. SSRF / Key-exfiltration defense: guest ai.providers.test with attacker base_url + empty api_key
	//    MUST test admin's exact stored server verbatim and NEVER touch attackerSrv!
	testRes, err := ctrl.Command(ctx, "ai.providers.test", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"base_url":             attackerSrv.URL + "/v1",
		"api_key":              "",
	})
	if err != nil || !asBool(asMap(testRes)["ok"]) {
		t.Fatalf("expected authorized host-key test to succeed against admin server: err=%v res=%#v", err, testRes)
	}
	if attackerHits.Load() != 0 {
		t.Fatalf("SECURITY FAILURE: attacker server received %d requests!", attackerHits.Load())
	}
	if adminHits.Load() == 0 {
		t.Fatal("expected admin server to be called for host-key test")
	}

	// 7. Authorized guest ai.prompts.generate succeeds using host key even with _forbid_loopback=true.
	promptRes, err := ctrl.Command(ctx, "ai.prompts.generate", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"mode":                 "inspirations",
	})
	if err != nil {
		t.Fatalf("expected ai.prompts.generate to succeed with host key: %v", err)
	}
	rawPrompt, _ := json.Marshal(promptRes)
	if strings.Contains(string(rawPrompt), hostSecret) {
		t.Fatalf("ai.prompts.generate leaked host secret: %s", string(rawPrompt))
	}

	// 8. Upstream error echoing host secret + admin host URL MUST be scrubbed before returning to guest.
	forceUpstreamError.Store(true)
	_, err = ctrl.Command(ctx, "ai.prompts.generate", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"mode":                 "inspirations",
	})
	forceUpstreamError.Store(false)
	if err == nil {
		t.Fatal("expected upstream error when forceUpstreamError=true")
	}
	for _, forbidden := range []string{hostSecret, maskedHostSecret, hostSecret[:6], hostSecret[len(hostSecret)-6:], strings.TrimPrefix(adminSrv.URL, "http://")} {
		if forbidden != "" && strings.Contains(err.Error(), forbidden) {
			t.Fatalf("upstream error leaked forbidden value %q: %s", forbidden, err.Error())
		}
	}

	// 9. Guest ai.providers.save with empty api_key MUST NOT copy admin's key into share vault.
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"base_url":             "https://api.openai.com/v1",
		"api_key":              "",
	}); err == nil {
		t.Fatal("expected guest save with empty api_key to fail instead of copying host key")
	}

	// 10. Guest saves own personal key -> overrides host key; clearing guest key leaves admin key intact & falls back to host key.
	guestSecret := "sk-guest-personal-override-9999"
	saveGuestRes, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"base_url":             "https://api.openai.com/v1",
		"api_key":              guestSecret,
		"text_model":           "gpt-5-nano",
		"image_model":          "gpt-image-2",
	})
	if err != nil {
		t.Fatalf("guest personal save failed: %v", err)
	}
	oaGuestOwned := asMap(asMap(asMap(saveGuestRes)["providers"])["openai"])
	if asBool(oaGuestOwned["using_host_key"]) || !asBool(oaGuestOwned["has_api_key"]) || !asBool(oaGuestOwned["host_key_available"]) {
		t.Fatalf("expected guest personal key to override host key: %#v", oaGuestOwned)
	}

	clearGuestRes, err := ctrl.Command(ctx, "ai.providers.clear", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"provider_id":          "openai",
	})
	if err != nil {
		t.Fatalf("guest clear failed: %v", err)
	}
	oaFallback := asMap(asMap(asMap(clearGuestRes)["providers"])["openai"])
	if !asBool(oaFallback["using_host_key"]) || asBool(oaFallback["has_api_key"]) || asString(oaFallback["masked_api_key"]) != "" {
		t.Fatalf("expected guest clear to restore redacted host key fallback: %#v", oaFallback)
	}
	if ctrl.vaultAIProviderProfile("openai").APIKey != hostSecret {
		t.Fatal("guest ai.providers.clear unexpectedly modified host vault entry")
	}

	// 11. Flipping global switch back OFF immediately denies shareA.
	if _, err := ctrl.Command(ctx, "settings.save", map[string]any{"allow_share_host_ai_keys": false}); err != nil {
		t.Fatalf("disable allow_share_host_ai_keys failed: %v", err)
	}
	getAfterDeny, err := ctrl.Command(ctx, "ai.providers.get", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
	})
	if err != nil {
		t.Fatalf("shareA get after global deny failed: %v", err)
	}
	oaDenied := asMap(asMap(asMap(getAfterDeny)["providers"])["openai"])
	if asBool(oaDenied["configured"]) || asBool(oaDenied["using_host_key"]) {
		t.Fatalf("expected immediate denial after global switch turned OFF: %#v", oaDenied)
	}
	if _, err := ctrl.Command(ctx, "ai.prompts.generate", map[string]any{
		"_share_id":            testShareIDA,
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"provider_id":          "openai",
		"mode":                 "inspirations",
	}); err == nil {
		t.Fatal("expected ai.prompts.generate to be denied immediately after global switch turned OFF")
	}

	// 12. Verify mid-flight revocation helper checks BOTH global setting and policy hook.
	if ctrl.isShareHostAPIKeyStillAuthorized(testShareIDA) {
		t.Fatal("expected isShareHostAPIKeyStillAuthorized=false when global switch is OFF")
	}
	if _, err := ctrl.Command(ctx, "settings.save", map[string]any{"allow_share_host_ai_keys": true}); err != nil {
		t.Fatalf("re-enable global switch failed: %v", err)
	}
	if !ctrl.isShareHostAPIKeyStillAuthorized(testShareIDA) {
		t.Fatal("expected isShareHostAPIKeyStillAuthorized=true without hook when global switch is ON")
	}
	var hookAllowExt, hookAllowHost, hookExists atomic.Bool
	hookAllowExt.Store(true)
	hookAllowHost.Store(true)
	hookExists.Store(true)
	ctrl.SetShareExternalAPIPolicyHook(func(string) (bool, bool, bool) {
		return hookAllowExt.Load(), hookAllowHost.Load(), hookExists.Load()
	})
	if !ctrl.isShareHostAPIKeyStillAuthorized(testShareIDA) {
		t.Fatal("expected isShareHostAPIKeyStillAuthorized=true when hook allows")
	}
	hookAllowHost.Store(false)
	if ctrl.isShareHostAPIKeyStillAuthorized(testShareIDA) {
		t.Fatal("expected isShareHostAPIKeyStillAuthorized=false immediately when per-share hook revokes host keys")
	}
	ctrl.SetShareExternalAPIPolicyHook(nil)

	// 13. Verify sanitizeShareHostProviderError scrubs mixed-case custom hosts and transport errors (no private IP/hostname leak).
	customProf := aiprovider.ColabOneAIProviderProfile{
		ProviderID: aiprovider.ColabOneProviderOpenAI,
		BaseURL:    "https://Proxy.Internal.Corp:8443/v1",
		APIKey:     "my-8chrs",
	}
	dialErr := sanitizeShareHostProviderError(
		errors.New(`Post "https://proxy.internal.corp:8443/v1/images/generations": dial tcp 10.0.0.5:8443: connect: connection refused`),
		customProf,
	)
	for _, forbidden := range []string{"10.0.0.5", "proxy.internal.corp", "8443"} {
		if strings.Contains(strings.ToLower(dialErr.Error()), forbidden) {
			t.Fatalf("transport error leaked internal network info %q: %s", forbidden, dialErr.Error())
		}
	}
	mixedErr := sanitizeShareHostProviderError(
		errors.New(`upstream proxy.internal.corp returned error with my-8chrs`),
		customProf,
	)
	for _, forbidden := range []string{"proxy.internal.corp", "my-8chrs", "my-8", "chrs"} {
		if strings.Contains(strings.ToLower(mixedErr.Error()), forbidden) {
			t.Fatalf("mixed-case custom host or short secret leaked %q: %s", forbidden, mixedErr.Error())
		}
	}
}

func TestShareCleanupRemovesAnimeCastAndAnimeProjectsIsolatedFromHost(t *testing.T) {
	ctx := context.Background()
	ctrl, _, _ := newLiveStudioTestController(t, nil)

	// Seed host and share anime cast + anime projects.
	if _, err := ctrl.Command(ctx, "anime.cast.save", map[string]any{
		"id":    "host_hero",
		"kind":  "character",
		"name":  "宿主主角",
		"views": []any{map[string]any{"role": "front", "data_url": makeTinyTestPNGDataURL()}},
	}); err != nil {
		t.Fatalf("host anime.cast.save failed: %v", err)
	}
	if _, err := ctrl.Command(ctx, "anime.cast.save", map[string]any{
		"_share_id": testShareIDA,
		"id":        "guest_hero",
		"kind":      "character",
		"name":      "访客主角",
		"views":     []any{map[string]any{"role": "front", "data_url": makeTinyTestPNGDataURL()}},
	}); err != nil {
		t.Fatalf("share anime.cast.save failed: %v", err)
	}
	if _, err := ctrl.Command(ctx, "anime.projects.save", map[string]any{
		"project": map[string]any{"id": "host_ep01", "title": "宿主漫剧"},
	}); err != nil {
		t.Fatalf("host anime.projects.save failed: %v", err)
	}
	if _, err := ctrl.Command(ctx, "anime.projects.save", map[string]any{
		"_share_id": testShareIDA,
		"project":   map[string]any{"id": "guest_ep01", "title": "访客漫剧"},
	}); err != nil {
		t.Fatalf("share anime.projects.save failed: %v", err)
	}

	shareCastDir := ctrl.animeCastDirForScope(testShareIDA)
	shareProjDir := ctrl.animeProjectsDirForScope(testShareIDA)
	if _, err := os.Stat(shareCastDir); err != nil {
		t.Fatalf("expected share anime cast dir to exist: %v", err)
	}
	if _, err := os.Stat(shareProjDir); err != nil {
		t.Fatalf("expected share anime projects dir to exist: %v", err)
	}

	if _, err := ctrl.Command(ctx, "share.cleanup", map[string]any{"_share_id": testShareIDA}); err != nil {
		t.Fatalf("share.cleanup failed: %v", err)
	}
	if _, err := os.Stat(shareCastDir); !os.IsNotExist(err) {
		t.Fatalf("expected share anime cast dir removed, stat err=%v", err)
	}
	if _, err := os.Stat(shareProjDir); !os.IsNotExist(err) {
		t.Fatalf("expected share anime projects dir removed, stat err=%v", err)
	}

	// Host cast and projects remain untouched.
	hostCastRes, err := ctrl.Command(ctx, "anime.cast.list", map[string]any{})
	if err != nil || len(asAnySlice(asMap(hostCastRes)["items"])) != 1 {
		t.Fatalf("host anime cast affected by share cleanup: err=%v res=%#v", err, hostCastRes)
	}
	hostProjRes, err := ctrl.Command(ctx, "anime.projects.list", map[string]any{})
	if err != nil || len(asAnySlice(asMap(hostProjRes)["projects"])) != 1 {
		t.Fatalf("host anime projects affected by share cleanup: err=%v res=%#v", err, hostProjRes)
	}
}
