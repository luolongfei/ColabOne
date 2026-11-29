package webconsole

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestFashionAIWebProviderCredentialsStayOnHost(t *testing.T) {
	var calls []string
	var forwarded map[string]any
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, method string, payload map[string]any) (string, error) {
			calls = append(calls, method)
			forwarded = payload
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	passcode, err := wc.Passcode()
	if err != nil {
		t.Fatal(err)
	}
	cookie := loginForCookie(t, wc.Handler(), "127.0.0.1:3232", passcode, nil)
	post := func(action string, payload map[string]any) *httptest.ResponseRecorder {
		body, err := json.Marshal(map[string]any{"action": action, "payload": payload})
		if err != nil {
			t.Fatal(err)
		}
		r := httptest.NewRequest(http.MethodPost, "http://127.0.0.1:3232/api/command", strings.NewReader(string(body)))
		r.RemoteAddr = "127.0.0.1:54321"
		r.AddCookie(cookie)
		r.Header.Set(ClientHeaderName, ClientHeaderValue)
		w := httptest.NewRecorder()
		wc.Handler().ServeHTTP(w, r)
		return w
	}
	for _, action := range []string{"ai.providers.save", "ai.providers.clear"} {
		if w := post(action, map[string]any{"provider_id": "openai"}); w.Code != http.StatusForbidden {
			t.Fatalf("%s: got %d, want 403", action, w.Code)
		}
	}
	for _, payload := range []map[string]any{
		nil,
		{"provider_id": "unknown"},
		{"provider_id": 123},
		{"Provider_ID": "openai"},
		{"provider_id": "openai", "base_url": "http://127.0.0.1:8080"},
		{"provider_id": "volcengine", "api_key": "inline-secret"},
		{"provider_id": "openai", "profile": map[string]any{"base_url": "http://127.0.0.1"}},
	} {
		if w := post("ai.providers.test", payload); w.Code != http.StatusForbidden {
			t.Fatalf("unsafe provider test payload %v: got %d, want 403", payload, w.Code)
		}
	}
	if len(calls) != 0 {
		t.Fatalf("blocked operations reached bridge: %v", calls)
	}
	for _, provider := range []string{"openai", "volcengine"} {
		w := post("ai.providers.test", map[string]any{
			"provider_id": "  " + strings.ToUpper(provider) + "  ",
			"base_url":    " ", "api_key": nil,
		})
		if w.Code != http.StatusOK {
			t.Fatalf("saved provider test: %d: %s", w.Code, w.Body.String())
		}
		if len(forwarded) != 1 || forwarded["provider_id"] != provider {
			t.Fatalf("expected only normalized saved provider ID, got %v", forwarded)
		}
	}
}

func TestLocalAPIOutputGalleryAvailabilityWithoutRuntime(t *testing.T) {
	if !isLiveOutputAvailableForGallery(map[string]any{"storage": "local_api"}, false) {
		t.Fatal("local API output must remain available without a GPU runtime")
	}
	if isLiveOutputAvailableForGallery(map[string]any{"storage": "runtime"}, false) {
		t.Fatal("runtime-only output must remain unavailable after the runtime stops")
	}
}
