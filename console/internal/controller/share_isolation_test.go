package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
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
