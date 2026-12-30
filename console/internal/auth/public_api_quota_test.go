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

func TestColabPublicAPIQuotaStatusAndImmediateRetryAfterTosAcceptance(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-tos",
		RefreshToken: "refresh-tok-tos",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       []string{"https://www.googleapis.com/auth/userinfo.email"},
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-tos",
		"email": "tos@example.com",
	})

	a := NewColabOneAuth(vault, WithSleepFn(noSleep))
	// Offline scope detection catches missing cloud-platform before any RPC.
	st0 := a.ColabPublicAPIQuotaStatus()
	if st0["ready"] != false || st0["reason"] != "no_cloud_scope" {
		t.Fatalf("expected offline no_cloud_scope status, got %#v", st0)
	}

	// Upgrade scopes to full PUBLIC_SCOPES; simulate GCP ToS required on first attempt,
	// then accepted on the immediate next call (must NOT be trapped by 10-minute negative cache).
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-tos",
		RefreshToken: "refresh-tok-tos",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})

	var tosAccepted bool
	var mu sync.Mutex
	expectedPID := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:sub-tos", 10)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		accepted := tosAccepted
		mu.Unlock()
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects":
			_ = json.NewEncoder(w).Encode(map[string]any{"projects": []any{}})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects":
			if !accepted {
				w.WriteHeader(http.StatusPreconditionFailed)
				_, _ = w.Write([]byte(`{"error":{"code":412,"message":"Terms of Service not accepted"}}`))
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"name": "operations/create-tos", "done": true})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+expectedPID+"/services/colaboratory.googleapis.com:enable"):
			_ = json.NewEncoder(w).Encode(map[string]any{"done": true})
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	defer srv.Close()

	a = NewColabOneAuth(
		vault,
		WithHTTPClient(srv.Client()),
		WithCloudResourceManagerBaseURL(srv.URL),
		WithServiceUsageBaseURL(srv.URL),
		WithSleepFn(noSleep),
	)

	pid1, reason1 := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid1 != "" || reason1 != "gcp_tos_required" {
		t.Fatalf("expected gcp_tos_required, got (%q, %q)", pid1, reason1)
	}
	st1 := a.ColabPublicAPIQuotaStatus()
	if st1["ready"] != false || st1["reason"] != "gcp_tos_required" {
		t.Fatalf("expected gcp_tos_required status for UI guidance, got %#v", st1)
	}

	// User accepts GCP Terms of Service in browser and immediately retries with forceRefresh=false.
	mu.Lock()
	tosAccepted = true
	mu.Unlock()

	pid2, reason2 := a.EnsureColabPublicAPIQuotaProject(context.Background(), nil, false)
	if pid2 != expectedPID || reason2 != "created_colabone_project" {
		t.Fatalf("expected immediate re-probe success after ToS acceptance, got (%q, %q)", pid2, reason2)
	}
	st2 := a.ColabPublicAPIQuotaStatus()
	if st2["ready"] != true || st2["reason"] != "ready" || st2["project_id"] != expectedPID {
		t.Fatalf("expected ready status after project creation, got %#v", st2)
	}
}

func TestEnsureDriveQuotaProject_ReusesColabPublicAPIProjectWithoutDuplicateCreation(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-reuse",
		RefreshToken: "refresh-tok-reuse",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-reuse",
		"email": "reuse@example.com",
	})
	existingPID := COLABONE_QUOTA_PROJECT_PREFIX + "existing99"
	_ = vault.Set(colabOneVaultColabPublicAPIProjectKey, existingPID)

	createdProject := false
	enabledDrive := false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/projects/"+existingPID+"/services/drive.googleapis.com"):
			_ = json.NewEncoder(w).Encode(map[string]any{"state": "DISABLED"})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+existingPID+"/services/drive.googleapis.com:enable"):
			enabledDrive = true
			_ = json.NewEncoder(w).Encode(map[string]any{"done": true})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects":
			createdProject = true
			w.WriteHeader(http.StatusInternalServerError)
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

	pid, reason := a.EnsureDriveQuotaProject(context.Background(), nil, false)
	if pid != existingPID || reason != "reused_colabone_project" || !enabledDrive || createdProject {
		t.Fatalf("expected Drive to reuse %q without creating a second project, got pid=%q reason=%q enabledDrive=%v created=%v", existingPID, pid, reason, enabledDrive, createdProject)
	}
}

func TestEnsureDriveQuotaProject_DoesNotMutateUserOwnedPublicAPIProject(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-userproj",
		RefreshToken: "refresh-tok-userproj",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-userproj",
		"email": "userproj@example.com",
	})
	userOwnedPID := "my-company-existing-proj"
	_ = vault.Set(colabOneVaultColabPublicAPIProjectKey, userOwnedPID)
	expectedColabOnePID := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:sub-userproj", 10)

	mutatedUserProject := false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/projects/"+userOwnedPID+"/services/drive.googleapis.com"):
			_ = json.NewEncoder(w).Encode(map[string]any{"state": "DISABLED"})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+userOwnedPID+"/services/"):
			mutatedUserProject = true
			w.WriteHeader(http.StatusInternalServerError)
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects":
			_ = json.NewEncoder(w).Encode(map[string]any{"projects": []any{}})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects":
			_ = json.NewEncoder(w).Encode(map[string]any{"name": "operations/create-own", "done": true})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+expectedColabOnePID+"/services/drive.googleapis.com:enable"):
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

	pid, reason := a.EnsureDriveQuotaProject(context.Background(), nil, false)
	if mutatedUserProject {
		t.Fatal("EnsureDriveQuotaProject must never mutate a non-ColabOne user-owned GCP project")
	}
	if pid != expectedColabOnePID || reason != "created_colabone_project" {
		t.Fatalf("expected dedicated ColabOne project %q, got (%q, %q)", expectedColabOnePID, pid, reason)
	}
}

func TestEnsureDriveQuotaProject_PrunesDeletedCachedProjectAndRecoversV2(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-del",
		RefreshToken: "refresh-tok-del",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-deleted-v1",
		"email": "deleted@example.com",
	})
	v1PID := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:sub-deleted-v1", 10)
	v2PID := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:v2:sub-deleted-v1", 10)
	// Seed cached Colab Public API project as the deleted v1 project so EnsureDriveQuotaProject
	// probes it first and records it in failedColabOne before listing CRM ACTIVE projects.
	_ = vault.Set(colabOneVaultColabPublicAPIProjectKey, v1PID)

	createdPIDs := make([]string, 0, 2)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case strings.Contains(r.URL.Path, "/projects/"+v1PID+"/services/"):
			w.WriteHeader(http.StatusForbidden)
			_, _ = w.Write([]byte(`{"error":{"code":403,"message":"project deleted"}}`))
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects":
			// v1PID is absent from ACTIVE CRM projects!
			_ = json.NewEncoder(w).Encode(map[string]any{"projects": []any{}})
		case r.Method == http.MethodPost && r.URL.Path == "/v1/projects":
			var body struct {
				ProjectID string `json:"projectId"`
			}
			_ = json.NewDecoder(r.Body).Decode(&body)
			createdPIDs = append(createdPIDs, body.ProjectID)
			if body.ProjectID == v1PID {
				w.WriteHeader(http.StatusConflict)
				_, _ = w.Write([]byte(`{"error":{"code":409,"status":"ALREADY_EXISTS","message":"deleted project pending purge"}}`))
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"name": "operations/create-v2", "done": true})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+v2PID+"/services/drive.googleapis.com:enable"):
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

	pid, reason := a.EnsureDriveQuotaProject(context.Background(), nil, false)
	if pid != v2PID || reason != "created_colabone_project" {
		t.Fatalf("expected EnsureDriveQuotaProject to prune deleted v1 and recover via v2 %q, got (%q, %q) created=%v", v2PID, pid, reason, createdPIDs)
	}
}

func TestEnsureColabPublicAPIQuotaProject_LogsGPUSourceOnEnableFailure(t *testing.T) {
	vault := newMemoryVault()
	_ = vault.Set("colab", &ColabOneCredentials{
		Token:        "access-tok-log",
		RefreshToken: "refresh-tok-log",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Expiry:       time.Now().UTC().Add(1 * time.Hour).Format(time.RFC3339),
		Scopes:       PUBLIC_SCOPES,
	})
	_ = vault.Set("google_profile", map[string]string{
		"sub":   "sub-log-fail",
		"email": "logfail@example.com",
	})
	pidExpected := COLABONE_QUOTA_PROJECT_PREFIX + shortSHA256Hex("colabone-drive:sub-log-fail", 10)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v1/projects":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"projects": []map[string]any{
					{"projectId": pidExpected, "lifecycleState": "ACTIVE"},
				},
			})
		case r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/projects/"+pidExpected+"/services/colaboratory.googleapis.com"):
			_ = json.NewEncoder(w).Encode(map[string]any{"state": "DISABLED"})
		case r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/projects/"+pidExpected+"/services/colaboratory.googleapis.com:enable"):
			w.WriteHeader(http.StatusForbidden)
			_, _ = w.Write([]byte(`{"error":{"code":403,"message":"service usage permission denied"}}`))
		default:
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

	type logEntry struct {
		msg, source, level string
	}
	var logs []logEntry
	pid, reason := a.EnsureColabPublicAPIQuotaProject(context.Background(), func(msg, source, level string) {
		logs = append(logs, logEntry{msg: msg, source: source, level: level})
	}, false)
	if pid != "" || reason == "" {
		t.Fatalf("expected failure when enable_colab_public_api returns 403, got pid=%q reason=%q", pid, reason)
	}
	foundGPUWarning := false
	for _, entry := range logs {
		if entry.source == "云盘" {
			t.Fatalf("Colab Public API quota log must not use Drive source: %+v", entry)
		}
		if entry.source == "GPU" && entry.level == "warning" && strings.Contains(entry.msg, "Colab Public API") {
			foundGPUWarning = true
		}
	}
	if !foundGPUWarning {
		t.Fatalf("expected GPU warning log for enable_colab_public_api failure, got logs=%+v", logs)
	}
}
