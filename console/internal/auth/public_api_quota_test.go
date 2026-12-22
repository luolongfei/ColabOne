package auth

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestEnsureColabPublicAPIQuotaProject_ReusesExistingDriveProject(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-1",
		RefreshToken: "refresh-tok-1",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-alice",
		"email": "alice@example.com",
	})
	_ = vault.Set("cloud_project", "colabone-drive-abc1234567")

	var mu sync.Mutex
	var calls []string
	enabled := false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		calls = append(calls, r.Method+" "+r.URL.Path)
		isEnabled := enabled
		mu.Unlock()
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects/colabone-drive-abc1234567/services/colaboratory.googleapis.com":
			state := "DISABLED"
			if isEnabled {
				state = "ENABLED"
			}
			_ = json.NewEncoder(w).Encode(map[string]string{"state": state})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects/colabone-drive-abc1234567/services/colaboratory.googleapis.com:enable":
			mu.Lock()
			enabled = true
			mu.Unlock()
			_ = json.NewEncoder(w).Encode(map[string]any{"done": true})
		default:
			t.Errorf("unexpected HTTP call %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	a := NewColabOneAuth(
		vault,
		WithHTTPClient(srv.Client()),
		WithCloudResourceManagerBaseURL(srv.URL),
		WithServiceUsageBaseURL(srv.URL),
		WithSleepFn(noSleep),
	)

	pid, reason := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid != "colabone-drive-abc1234567" || reason != "reused_colabone_project" {
		t.Fatalf("got (%q, %q), want (colabone-drive-abc1234567, reused_colabone_project)", pid, reason)
	}
	// Second call hits vault cache with zero network requests.
	prevCalls := len(calls)
	pid2, reason2 := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid2 != pid || reason2 != "cached" || len(calls) != prevCalls {
		t.Fatalf("expected cached hit, got (%q, %q) calls=%d prev=%d", pid2, reason2, len(calls), prevCalls)
	}

	// Invalidate clears vault cache & probe cache.
	a.InvalidateColabPublicAPIQuotaProject()
	if got := a.getVaultString(colabOneVaultColabPublicAPIProjectKey); got != "" {
		t.Fatalf("expected colab_public_api_project cleared after invalidate, got %q", got)
	}
	pid3, reason3 := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid3 != "colabone-drive-abc1234567" || reason3 != "reused_cloud_project" {
		t.Fatalf("expected fast reuse after enable, got (%q, %q)", pid3, reason3)
	}
}

func TestEnsureColabPublicAPIQuotaProject_CreatesProjectAndIsolatesAccounts(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-2",
		RefreshToken: "refresh-tok-2",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-bob",
		"email": "bob@example.com",
	})

	createdPID := ""
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects":
			_ = json.NewEncoder(w).Encode(map[string]any{"projects": []any{}})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects":
			var body struct {
				ProjectID string `json:"projectId"`
			}
			_ = json.NewDecoder(r.Body).Decode(&body)
			createdPID = body.ProjectID
			_ = json.NewEncoder(w).Encode(map[string]any{"name": "operations/create-1", "done": true})
		case r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/services/colaboratory.googleapis.com:enable"):
			_ = json.NewEncoder(w).Encode(map[string]any{"done": true})
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	a := NewColabOneAuth(
		vault,
		WithHTTPClient(srv.Client()),
		WithCloudResourceManagerBaseURL(srv.URL),
		WithServiceUsageBaseURL(srv.URL),
		WithSleepFn(noSleep),
	)
	// Sync Bob into multi-account registry first.
	accounts, activeID := a.SavedAccounts()
	if len(accounts) != 1 || activeID == "" {
		t.Fatalf("expected 1 saved account, got %d (%q)", len(accounts), activeID)
	}

	pid, reason := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid == "" || pid != createdPID || reason != "created_colabone_project" {
		t.Fatalf("got (%q, %q), created=%q", pid, reason, createdPID)
	}

	// Logout must clear colab_public_api_project from active vault slot, then SwitchAccount restores it.
	if _, err := a.Logout(); err != nil {
		t.Fatalf("Logout failed: %v", err)
	}
	if got := a.getVaultString(colabOneVaultColabPublicAPIProjectKey); got != "" {
		t.Fatalf("expected colab_public_api_project cleared after logout, got %q", got)
	}
	if _, err := a.SwitchAccount(activeID); err != nil {
		t.Fatalf("SwitchAccount failed: %v", err)
	}
	if got := a.getVaultString(colabOneVaultColabPublicAPIProjectKey); got != createdPID {
		t.Fatalf("expected colab_public_api_project restored to %q, got %q", createdPID, got)
	}
}

func TestEnsureColabPublicAPIQuotaProject_RecoversWhenCachedDriveProjectWasDeleted(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-3",
		RefreshToken: "refresh-tok-3",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-charlie",
		"email": "charlie@example.com",
	})
	deletedV1 := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:sub-charlie", 10)
	expectedV2 := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:v2:sub-charlie", 10)
	_ = vault.Set("cloud_project", deletedV1)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/projects/"+deletedV1+"/services/"):
			w.WriteHeader(http.StatusNotFound)
			_, _ = w.Write([]byte(`{"error":{"code":404,"message":"project deleted"}}`))
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+deletedV1+"/services/"):
			w.WriteHeader(http.StatusNotFound)
			_, _ = w.Write([]byte(`{"error":{"code":404,"message":"project deleted"}}`))
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects":
			// deletedV1 is no longer ACTIVE.
			_ = json.NewEncoder(w).Encode(map[string]any{"projects": []any{}})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects":
			var body struct {
				ProjectID string `json:"projectId"`
			}
			_ = json.NewDecoder(r.Body).Decode(&body)
			if body.ProjectID == deletedV1 {
				w.WriteHeader(http.StatusConflict)
				_, _ = w.Write([]byte(`{"error":{"code":409,"message":"project ID already in use"}}`))
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"name": "operations/create-v2", "done": true})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+expectedV2+"/services/colaboratory.googleapis.com:enable"):
			_ = json.NewEncoder(w).Encode(map[string]any{"done": true})
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	a := NewColabOneAuth(
		vault,
		WithHTTPClient(srv.Client()),
		WithCloudResourceManagerBaseURL(srv.URL),
		WithServiceUsageBaseURL(srv.URL),
		WithSleepFn(noSleep),
	)

	pid, reason := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid != expectedV2 || reason != "created_colabone_project" {
		t.Fatalf("expected recovery to %q, got (%q, %q)", expectedV2, pid, reason)
	}
}
