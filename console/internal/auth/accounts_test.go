package auth

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func newMultiAccountOAuthServer(t *testing.T, accounts map[string]struct {
	Token        string
	RefreshToken string
	Sub          string
	Email        string
	Name         string
	Picture      string
}) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/token":
			if err := r.ParseForm(); err != nil {
				w.WriteHeader(http.StatusBadRequest)
				return
			}
			if r.FormValue("grant_type") == "refresh_token" {
				ref := r.FormValue("refresh_token")
				for _, acct := range accounts {
					if acct.RefreshToken == ref {
						_ = json.NewEncoder(w).Encode(map[string]any{
							"access_token":  acct.Token + "-refreshed",
							"refresh_token": acct.RefreshToken,
							"expires_in":    3600,
						})
						return
					}
				}
				w.WriteHeader(http.StatusBadRequest)
				return
			}
			code := r.FormValue("code")
			acct, ok := accounts[code]
			if !ok {
				w.WriteHeader(http.StatusBadRequest)
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"access_token":  acct.Token,
				"refresh_token": acct.RefreshToken,
				"expires_in":    3600,
			})
		case "/userinfo":
			authHdr := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
			for _, acct := range accounts {
				if acct.Token == authHdr || acct.Token+"-refreshed" == authHdr {
					resp := map[string]any{
						"sub":   acct.Sub,
						"email": acct.Email,
					}
					if acct.Name != "" {
						resp["name"] = acct.Name
					}
					if acct.Picture != "" {
						resp["picture"] = acct.Picture
					}
					_ = json.NewEncoder(w).Encode(resp)
					return
				}
			}
			w.WriteHeader(http.StatusUnauthorized)
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
}

func loginAccountViaManualFlow(t *testing.T, a *ColabOneAuth, code string) error {
	t.Helper()
	if _, err := a.ColabBegin(); err != nil {
		return err
	}
	_, err := a.ColabFinish(context.Background(), code)
	return err
}

func TestColabOneSavedAccountsLifecycleAndSwitch(t *testing.T) {
	srv := newMultiAccountOAuthServer(t, map[string]struct {
		Token        string
		RefreshToken string
		Sub          string
		Email        string
		Name         string
		Picture      string
	}{
		"4/0AAAA111111111111111111111": {
			Token:        "ya29.token-alice",
			RefreshToken: "1//refresh-alice",
			Sub:          "sub-alice",
			Email:        "alice@example.com",
			Name:         "Alice Chen",
			Picture:      "https://lh3.googleusercontent.com/a/alice",
		},
		"4/0BBBB222222222222222222222": {
			Token:        "ya29.token-bob",
			RefreshToken: "1//refresh-bob",
			Sub:          "sub-bob",
			Email:        "bob@work.example.com",
			Name:         "Bob Lin",
			Picture:      "http://insecure.example.com/ignored.png",
		},
	})
	defer srv.Close()

	now := time.Date(2026, 12, 8, 12, 0, 0, 0, time.UTC)
	v := newMemoryVault()
	a := NewColabOneAuth(
		v,
		WithTokenURI(srv.URL+"/token"),
		WithUserInfoURL(srv.URL+"/userinfo"),
		WithNowFn(func() time.Time { return now }),
	)

	// 1. Login Account A and assign a Drive quota project.
	if err := loginAccountViaManualFlow(t, a, "4/0AAAA111111111111111111111"); err != nil {
		t.Fatalf("login alice failed: %v", err)
	}
	if err := v.Set("cloud_project", "colabone-drive-alice01"); err != nil {
		t.Fatal(err)
	}
	// Sync captures alice's cloud_project.
	list, activeID := a.SavedAccounts()
	if len(list) != 1 || activeID == "" || !list[0].Active || list[0].Email != "alice@example.com" || list[0].Name != "Alice Chen" {
		t.Fatalf("unexpected saved accounts after alice login: list=%+v activeID=%q", list, activeID)
	}
	if !list[0].DriveHeadless || !list[0].PersistentLogin {
		t.Fatalf("expected alice DriveHeadless & PersistentLogin true, got %+v", list[0])
	}
	aliceID := list[0].ID

	// Save a custom note on Alice.
	updatedAlice, err := a.SaveAccountNote(aliceID, "  个人 Pro  ")
	if err != nil {
		t.Fatalf("SaveAccountNote alice failed: %v", err)
	}
	if updatedAlice.Note != "个人 Pro" {
		t.Fatalf("expected trimmed note, got %q", updatedAlice.Note)
	}

	// 2. Login Account B; Alice must remain saved with her own cloud_project & note.
	now = now.Add(time.Minute)
	if err := loginAccountViaManualFlow(t, a, "4/0BBBB222222222222222222222"); err != nil {
		t.Fatalf("login bob failed: %v", err)
	}
	// Bob starts without a cloud_project (Alice's must NOT leak to Bob).
	if gotProj := a.getVaultString("cloud_project"); gotProj != "" {
		t.Fatalf("expected bob cloud_project empty, got %q", gotProj)
	}
	// Non-HTTPS picture URL must have been rejected.
	if prof := a.getProfileMap(); prof["picture"] != "" {
		t.Fatalf("expected insecure picture URL omitted, got %q", prof["picture"])
	}

	list, activeID = a.SavedAccounts()
	if len(list) != 2 {
		t.Fatalf("expected 2 saved accounts, got %d (%+v)", len(list), list)
	}
	if list[0].Active || list[0].ID != aliceID || list[0].Note != "个人 Pro" || !list[0].DriveHeadless {
		t.Fatalf("expected alice preserved inactive with note & headless drive, got %+v", list[0])
	}
	if !list[1].Active || list[1].Email != "bob@work.example.com" || list[1].Name != "Bob Lin" || list[1].DriveHeadless {
		t.Fatalf("expected bob active without headless drive yet, got %+v", list[1])
	}
	bobID := list[1].ID
	if activeID != bobID {
		t.Fatalf("activeID = %q, want %q", activeID, bobID)
	}

	// Assign Bob his own cloud_project and verify mirroring.
	if err := v.Set("cloud_project", "colabone-drive-bob0002"); err != nil {
		t.Fatal(err)
	}
	a.quotaMu.Lock()
	a.mirrorActiveCloudProjectToRegistryLocked("colabone-drive-bob0002")
	a.quotaMu.Unlock()

	// 3. Switching back to Alice restores Alice's exact creds, profile, and cloud_project.
	switched, err := a.SwitchAccount(aliceID)
	if err != nil {
		t.Fatalf("SwitchAccount(alice) failed: %v", err)
	}
	if !switched.Active || switched.Email != "alice@example.com" || switched.Note != "个人 Pro" {
		t.Fatalf("unexpected switched summary: %+v", switched)
	}
	if gotProj := a.getVaultString("cloud_project"); gotProj != "colabone-drive-alice01" {
		t.Fatalf("expected alice cloud_project restored, got %q", gotProj)
	}
	creds, err := a.Credentials(context.Background(), "colab")
	if err != nil || creds.Token != "ya29.token-alice" {
		t.Fatalf("expected alice token restored, creds=%v err=%v", creds, err)
	}

	// 4. Token refresh on Alice mirrors back to Alice's slot across switches.
	now = now.Add(2 * time.Hour)
	refCreds, err := a.Credentials(context.Background(), "colab")
	if err != nil || refCreds.Token != "ya29.token-alice-refreshed" {
		t.Fatalf("expected refreshed alice token, got %v err=%v", refCreds, err)
	}
	if _, err := a.SwitchAccount(bobID); err != nil {
		t.Fatalf("SwitchAccount(bob) failed: %v", err)
	}
	if gotProj := a.getVaultString("cloud_project"); gotProj != "colabone-drive-bob0002" {
		t.Fatalf("expected bob cloud_project restored, got %q", gotProj)
	}
	if _, err := a.SwitchAccount(aliceID); err != nil {
		t.Fatalf("SwitchAccount(alice again) failed: %v", err)
	}
	credsAfterRoundTrip, err := a.Credentials(context.Background(), "colab")
	if err != nil || credsAfterRoundTrip.Token != "ya29.token-alice-refreshed" {
		t.Fatalf("expected mirrored refreshed alice token, got %v err=%v", credsAfterRoundTrip, err)
	}
}

func TestColabOneSavedAccountsLogoutRemoveAndGuards(t *testing.T) {
	v := newMemoryVault()
	a := NewColabOneAuth(v)

	// Seed legacy single-account vault (no google_accounts_index yet).
	_ = v.Set("colab", &ColabOneCredentials{
		Token:        "tok-legacy",
		RefreshToken: "ref-legacy",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Scopes:       PUBLIC_SCOPES,
		Expiry:       "2099-01-01T00:00:00Z",
	})
	_ = v.Set("google_profile", map[string]string{
		"sub":   "sub-legacy",
		"email": "legacy@example.com",
		"name":  "Legacy User",
	})
	_ = v.Set("cloud_project", "colabone-drive-legacy1")

	// Active session blocks switch, logout, and removing active account.
	_ = v.Set("runtime_session_ids", []string{"m-s-abc"})

	list, activeID := a.SavedAccounts()
	if len(list) != 1 || activeID == "" {
		t.Fatalf("expected lazy migration of legacy account, list=%+v activeID=%q", list, activeID)
	}
	if _, err := a.Logout(); !errors.Is(err, ErrLogoutActiveSessionsExist) {
		t.Fatalf("Logout with active session = %v, want ErrLogoutActiveSessionsExist", err)
	}
	if _, _, err := a.RemoveAccount(activeID); !errors.Is(err, ErrRemoveActiveSessionsExist) {
		t.Fatalf("RemoveAccount(active) with session = %v, want ErrRemoveActiveSessionsExist", err)
	}
	if _, err := a.SwitchAccount(activeID); !errors.Is(err, ErrActiveSessionsExist) {
		t.Fatalf("SwitchAccount with session = %v, want ErrActiveSessionsExist", err)
	}

	// Release active session.
	_ = v.Delete("runtime_session_ids")

	// Logout preserves credentials in saved accounts list while clearing active keys.
	loggedOutEmail, err := a.Logout()
	if err != nil {
		t.Fatalf("Logout failed: %v", err)
	}
	if loggedOutEmail != "legacy@example.com" {
		t.Fatalf("loggedOutEmail = %q, want legacy@example.com", loggedOutEmail)
	}
	if _, err := a.Credentials(context.Background(), "colab"); !errors.Is(err, ErrNotSignedIn) {
		t.Fatalf("expected ErrNotSignedIn after logout, got %v", err)
	}
	list, activeID = a.SavedAccounts()
	if len(list) != 1 || activeID != "" || list[0].Active {
		t.Fatalf("expected 1 inactive saved account after logout, list=%+v activeID=%q", list, activeID)
	}

	// Switch back in without browser login.
	switched, err := a.SwitchAccount(list[0].ID)
	if err != nil || !switched.Active || switched.Email != "legacy@example.com" {
		t.Fatalf("SwitchAccount after logout failed: switched=%+v err=%v", switched, err)
	}
	if gotProj := a.getVaultString("cloud_project"); gotProj != "colabone-drive-legacy1" {
		t.Fatalf("expected cloud_project restored after re-activating logged-out account, got %q", gotProj)
	}

	// Add a second saved account directly into index + creds, keep first active, then remove active.
	secondID := ColabOneAccountID("sub-second", "second@example.com")
	_ = v.Set(colabOneAccountCredsKey(secondID), &ColabOneCredentials{
		Token:        "tok-second",
		RefreshToken: "ref-second",
		Expiry:       "2099-01-01T00:00:00Z",
	})
	a.quotaMu.Lock()
	recs := a.loadSavedAccountIndexLocked()
	recs = append(recs, ColabOneSavedAccountRecord{
		ID:    secondID,
		Sub:   "sub-second",
		Email: "second@example.com",
	})
	_ = a.saveSavedAccountIndexLocked(recs)
	a.quotaMu.Unlock()

	// Removing inactive account works even with an active runtime session.
	_ = v.Set("runtime_session_ids", []string{"m-s-xyz"})
	removedEmail, wasActive, err := a.RemoveAccount(secondID)
	if err != nil || wasActive || removedEmail != "second@example.com" {
		t.Fatalf("RemoveAccount(inactive) = (%q, %v, %v), want (second@example.com, false, nil)", removedEmail, wasActive, err)
	}
	_ = v.Delete("runtime_session_ids")

	// Re-add second account, then remove the active first account -> must sign out without auto-switching!
	_ = v.Set(colabOneAccountCredsKey(secondID), &ColabOneCredentials{
		Token:        "tok-second",
		RefreshToken: "ref-second",
		Expiry:       "2099-01-01T00:00:00Z",
	})
	a.quotaMu.Lock()
	recs = a.loadSavedAccountIndexLocked()
	recs = append(recs, ColabOneSavedAccountRecord{
		ID:    secondID,
		Sub:   "sub-second",
		Email: "second@example.com",
	})
	_ = a.saveSavedAccountIndexLocked(recs)
	a.quotaMu.Unlock()

	removedEmail, wasActive, err = a.RemoveAccount(switched.ID)
	if err != nil || !wasActive || removedEmail != "legacy@example.com" {
		t.Fatalf("RemoveAccount(active) = (%q, %v, %v), want (legacy@example.com, true, nil)", removedEmail, wasActive, err)
	}
	if _, err := a.Credentials(context.Background(), "colab"); !errors.Is(err, ErrNotSignedIn) {
		t.Fatalf("expected signed out (no auto-switch) after removing active account, got %v", err)
	}
	list, activeID = a.SavedAccounts()
	if len(list) != 1 || activeID != "" || list[0].ID != secondID || list[0].Active {
		t.Fatalf("expected second account remaining inactive, list=%+v activeID=%q", list, activeID)
	}
}

func TestColabOneSavedAccountsMaxCapAndNoteValidation(t *testing.T) {
	accts := map[string]struct {
		Token        string
		RefreshToken string
		Sub          string
		Email        string
		Name         string
		Picture      string
	}{
		"4/0CODE111111111111111111111": {Token: "tok-1", RefreshToken: "ref-1", Sub: "sub-1", Email: "u1@example.com", Name: "User 1"},
		"4/0CODE222222222222222222222": {Token: "tok-2", RefreshToken: "ref-2", Sub: "sub-2", Email: "u2@example.com", Name: "User 2"},
		"4/0CODE333333333333333333333": {Token: "tok-3", RefreshToken: "ref-3", Sub: "sub-3", Email: "u3@example.com", Name: "User 3"},
		"4/0CODE444444444444444444444": {Token: "tok-4", RefreshToken: "ref-4", Sub: "sub-4", Email: "u4@example.com", Name: "User 4"},
		"4/0CODE555555555555555555555": {Token: "tok-5", RefreshToken: "ref-5", Sub: "sub-5", Email: "u5@example.com", Name: "User 5"},
		"4/0CODE666666666666666666666": {Token: "tok-6", RefreshToken: "ref-6", Sub: "sub-6", Email: "u6@example.com", Name: "User 6"},
		"4/0REAUTH1111111111111111111": {Token: "tok-1-new", RefreshToken: "ref-1-new", Sub: "sub-1", Email: "u1@example.com"},
	}
	srv := newMultiAccountOAuthServer(t, accts)
	defer srv.Close()

	v := newMemoryVault()
	a := NewColabOneAuth(v, WithTokenURI(srv.URL+"/token"), WithUserInfoURL(srv.URL+"/userinfo"))

	for _, code := range []string{
		"4/0CODE111111111111111111111",
		"4/0CODE222222222222222222222",
		"4/0CODE333333333333333333333",
		"4/0CODE444444444444444444444",
		"4/0CODE555555555555555555555",
	} {
		if err := loginAccountViaManualFlow(t, a, code); err != nil {
			t.Fatalf("login %s failed: %v", code, err)
		}
	}

	// Set a note on User 1 and validate note errors.
	list, _ := a.SavedAccounts()
	if len(list) != COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS {
		t.Fatalf("saved count = %d, want %d", len(list), COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS)
	}
	u1ID := list[0].ID
	if _, err := a.SaveAccountNote(u1ID, "工作主力"); err != nil {
		t.Fatalf("SaveAccountNote failed: %v", err)
	}
	if _, err := a.SaveAccountNote(u1ID, strings.Repeat("字", COLABONE_ACCOUNT_NOTE_MAX_RUNES+1)); !errors.Is(err, ErrAccountNoteTooLong) {
		t.Fatalf("expected ErrAccountNoteTooLong, got %v", err)
	}
	if _, err := a.SaveAccountNote(u1ID, "bad\nline"); !errors.Is(err, ErrAccountNoteInvalid) {
		t.Fatalf("expected ErrAccountNoteInvalid, got %v", err)
	}

	// 6th distinct account must be rejected WITHOUT overwriting the 5th active account.
	if err := loginAccountViaManualFlow(t, a, "4/0CODE666666666666666666666"); !errors.Is(err, ErrMaxSavedAccountsReached) {
		t.Fatalf("6th account login = %v, want ErrMaxSavedAccountsReached", err)
	}
	if prof := a.getProfileMap(); prof["email"] != "u5@example.com" {
		t.Fatalf("expected u5 to remain active after rejected 6th account, got %+v", prof)
	}

	// Re-authenticating an existing saved account (User 1) MUST still succeed at 5/5,
	// updating its token while preserving its Name and Note!
	if err := loginAccountViaManualFlow(t, a, "4/0REAUTH1111111111111111111"); err != nil {
		t.Fatalf("re-auth existing account at max cap failed: %v", err)
	}
	creds, err := a.Credentials(context.Background(), "colab")
	if err != nil || creds.Token != "tok-1-new" {
		t.Fatalf("expected updated token tok-1-new, got %v err=%v", creds, err)
	}
	list, activeID := a.SavedAccounts()
	if len(list) != 5 || activeID != u1ID || list[0].Note != "工作主力" || list[0].Name != "User 1" {
		t.Fatalf("expected u1 active with preserved note & name, list=%+v activeID=%q", list, activeID)
	}
}

type failOnceVault struct {
	*memoryVault
	failSetKey    string
	failDeleteKey string
}

func (f *failOnceVault) Set(name string, value any) error {
	if f.failSetKey != "" && name == f.failSetKey {
		f.failSetKey = ""
		return errors.New("injected vault write failure")
	}
	return f.memoryVault.Set(name, value)
}

func (f *failOnceVault) Delete(name string) error {
	if f.failDeleteKey != "" && name == f.failDeleteKey {
		f.failDeleteKey = ""
		return errors.New("injected vault delete failure")
	}
	return f.memoryVault.Delete(name)
}

func TestColabOneSavedAccountsRollbackOnVaultWriteError(t *testing.T) {
	base := newMemoryVault()
	fv := &failOnceVault{memoryVault: base}
	a := NewColabOneAuth(fv)

	// Seed Alice (active) and Bob (saved inactive).
	_ = base.Set("colab", &ColabOneCredentials{
		Token:        "tok-alice",
		RefreshToken: "ref-alice",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Scopes:       PUBLIC_SCOPES,
		Expiry:       "2099-01-01T00:00:00Z",
	})
	_ = base.Set("google_profile", map[string]string{
		"sub":   "sub-alice",
		"email": "alice@example.com",
		"name":  "Alice",
	})
	_ = base.Set("cloud_project", "colabone-drive-alice01")
	list, aliceID := a.SavedAccounts()
	if len(list) != 1 || aliceID == "" {
		t.Fatalf("seed alice failed: %+v", list)
	}

	bobID := ColabOneAccountID("sub-bob", "bob@example.com")
	_ = base.Set(colabOneAccountCredsKey(bobID), &ColabOneCredentials{
		Token:        "tok-bob",
		RefreshToken: "ref-bob",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Scopes:       PUBLIC_SCOPES,
		Expiry:       "2099-01-01T00:00:00Z",
	})
	a.quotaMu.Lock()
	recs := a.loadSavedAccountIndexLocked()
	recs = append(recs, ColabOneSavedAccountRecord{
		ID:           bobID,
		Sub:          "sub-bob",
		Email:        "bob@example.com",
		Name:         "Bob",
		CloudProject: "colabone-drive-bob0002",
	})
	_ = a.saveSavedAccountIndexLocked(recs)
	a.quotaMu.Unlock()

	// 1. Fail writing "colab" mid-SwitchAccount -> must roll back cloud_project & google_profile to Alice!
	fv.failSetKey = "colab"
	if _, err := a.SwitchAccount(bobID); err == nil {
		t.Fatal("expected SwitchAccount error on injected colab write failure")
	}
	if gotProj := a.getVaultString("cloud_project"); gotProj != "colabone-drive-alice01" {
		t.Fatalf("cloud_project leaked after failed switch: got %q, want colabone-drive-alice01", gotProj)
	}
	if prof := a.getProfileMap(); prof["email"] != "alice@example.com" {
		t.Fatalf("google_profile split-brain after failed switch: got %+v", prof)
	}
	creds, err := a.Credentials(context.Background(), "colab")
	if err != nil || creds.Token != "tok-alice" {
		t.Fatalf("colab creds corrupted after failed switch: %v, %v", creds, err)
	}

	// 2. Fail deleting "colab" mid-Logout -> must roll back cloud_project & google_profile to Alice!
	fv.failDeleteKey = "colab"
	if _, err := a.Logout(); err == nil {
		t.Fatal("expected Logout error on injected colab delete failure")
	}
	if gotProj := a.getVaultString("cloud_project"); gotProj != "colabone-drive-alice01" {
		t.Fatalf("cloud_project lost after failed logout: got %q", gotProj)
	}
	if prof := a.getProfileMap(); prof["email"] != "alice@example.com" {
		t.Fatalf("google_profile lost after failed logout: got %+v", prof)
	}

	// 3. Fail deleting "colab" mid-RemoveAccount(active) -> must restore index, creds, and active keys!
	fv.failDeleteKey = "colab"
	if _, _, err := a.RemoveAccount(aliceID); err == nil {
		t.Fatal("expected RemoveAccount error on injected colab delete failure")
	}
	listAfter, activeAfter := a.SavedAccounts()
	if len(listAfter) != 2 || activeAfter != aliceID {
		t.Fatalf("RemoveAccount failed rollback: list=%+v active=%q", listAfter, activeAfter)
	}
	if gotProj := a.getVaultString("cloud_project"); gotProj != "colabone-drive-alice01" {
		t.Fatalf("cloud_project lost after failed RemoveAccount: got %q", gotProj)
	}
}

func TestColabOneSavedAccountsDurabilityAndLegacyFallback(t *testing.T) {
	// 1. Logout on an unsynced legacy account MUST abort without deleting "colab"
	// if persisting google_account_creds:<id> fails.
	base := newMemoryVault()
	fv := &failOnceVault{memoryVault: base}
	a := NewColabOneAuth(fv)

	legacyID := ColabOneAccountID("sub-unsynced", "unsynced@example.com")
	_ = base.Set("colab", &ColabOneCredentials{
		Token:        "tok-unsynced",
		RefreshToken: "ref-unsynced",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Scopes:       PUBLIC_SCOPES,
		Expiry:       "2099-01-01T00:00:00Z",
	})
	_ = base.Set("google_profile", map[string]string{
		"sub":   "sub-unsynced",
		"email": "unsynced@example.com",
	})
	fv.failSetKey = colabOneAccountCredsKey(legacyID)
	if _, err := a.Logout(); err == nil {
		t.Fatal("expected Logout to fail when backing up outgoing legacy account fails")
	}
	if creds, err := a.Credentials(context.Background(), "colab"); err != nil || creds.Token != "tok-unsynced" {
		t.Fatalf("expected active legacy creds preserved after failed backup on Logout, got %v err=%v", creds, err)
	}

	// 2. Legacy credentials with creds.Account email but no google_profile yet
	// MUST still be preserved on Logout and recoverable via SwitchAccount.
	v2 := newMemoryVault()
	a2 := NewColabOneAuth(v2)
	_ = v2.Set("colab", &ColabOneCredentials{
		Token:        "tok-acct-only",
		RefreshToken: "ref-acct-only",
		Account:      "acct-only@example.com",
		ClientID:     COLABONE_OAUTH_CLIENT_ID,
		Scopes:       PUBLIC_SCOPES,
		Expiry:       "2099-01-01T00:00:00Z",
	})
	loggedOutEmail, err := a2.Logout()
	if err != nil || loggedOutEmail != "acct-only@example.com" {
		t.Fatalf("Logout(creds.Account fallback) = (%q, %v), want (acct-only@example.com, nil)", loggedOutEmail, err)
	}
	list2, active2 := a2.SavedAccounts()
	if len(list2) != 1 || active2 != "" || list2[0].Email != "acct-only@example.com" {
		t.Fatalf("expected creds.Account fallback account preserved in registry, list=%+v active=%q", list2, active2)
	}
	if switched, err := a2.SwitchAccount(list2[0].ID); err != nil || !switched.Active {
		t.Fatalf("SwitchAccount back to creds.Account fallback failed: %+v err=%v", switched, err)
	}

	// 3. colabFinishWithFlow rolls back active keys AND saved slot if writing
	// google_account_creds:<id> or google_accounts_index fails.
	accts := map[string]struct {
		Token        string
		RefreshToken string
		Sub          string
		Email        string
		Name         string
		Picture      string
	}{
		"4/0CODEALICE11111111111111111": {Token: "tok-a", RefreshToken: "ref-a", Sub: "sub-a", Email: "a@example.com", Name: "Alice"},
		"4/0CODEBOB2222222222222222222": {Token: "tok-b", RefreshToken: "ref-b", Sub: "sub-b", Email: "b@example.com", Name: "Bob"},
	}
	srv := newMultiAccountOAuthServer(t, accts)
	defer srv.Close()

	base3 := newMemoryVault()
	fv3 := &failOnceVault{memoryVault: base3}
	a3 := NewColabOneAuth(fv3, WithTokenURI(srv.URL+"/token"), WithUserInfoURL(srv.URL+"/userinfo"))
	if err := loginAccountViaManualFlow(t, a3, "4/0CODEALICE11111111111111111"); err != nil {
		t.Fatalf("login Alice failed: %v", err)
	}
	_ = base3.Set("cloud_project", "colabone-drive-alice99")
	a3.quotaMu.Lock()
	a3.mirrorActiveCloudProjectToRegistryLocked("colabone-drive-alice99")
	a3.quotaMu.Unlock()

	// Fail writing Bob's per-account creds key during login -> Alice must remain active intact.
	bobID := ColabOneAccountID("sub-b", "b@example.com")
	fv3.failSetKey = colabOneAccountCredsKey(bobID)
	if err := loginAccountViaManualFlow(t, a3, "4/0CODEBOB2222222222222222222"); err == nil {
		t.Fatal("expected login Bob to fail on injected per-account creds write failure")
	}
	if prof := a3.getProfileMap(); prof["email"] != "a@example.com" {
		t.Fatalf("expected Alice profile rolled back after creds write failure, got %+v", prof)
	}
	if proj := a3.getVaultString("cloud_project"); proj != "colabone-drive-alice99" {
		t.Fatalf("expected Alice cloud_project rolled back, got %q", proj)
	}

	// Fail writing google_accounts_index during login -> Alice remains active AND Bob's creds key is cleaned up.
	fv3.failSetKey = colabOneVaultAccountsIndexKey
	if err := loginAccountViaManualFlow(t, a3, "4/0CODEBOB2222222222222222222"); err == nil {
		t.Fatal("expected login Bob to fail on injected index write failure")
	}
	if prof := a3.getProfileMap(); prof["email"] != "a@example.com" {
		t.Fatalf("expected Alice profile rolled back after index write failure, got %+v", prof)
	}
	var orphanCreds ColabOneCredentials
	if hasOrphan, _ := base3.GetJSON(colabOneAccountCredsKey(bobID), &orphanCreds); hasOrphan {
		t.Fatalf("expected Bob orphan creds key deleted on index write rollback, got %+v", orphanCreds)
	}

	// 4. Externally populated 5-entry index + 6th unsynced active account:
	// Logout and PlanAccountImportMerge return ErrMaxSavedAccountsReached (never drop active or exceed 5),
	// while RemoveAccount still allows freeing a slot without deadlock.
	v4 := newMemoryVault()
	a4 := NewColabOneAuth(v4)
	fullRecs := make([]ColabOneSavedAccountRecord, 0, COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS)
	for i := 1; i <= COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS; i++ {
		sub := "sub-slot-" + string(rune('0'+i))
		email := "slot" + string(rune('0'+i)) + "@example.com"
		id := ColabOneAccountID(sub, email)
		_ = v4.Set(colabOneAccountCredsKey(id), &ColabOneCredentials{
			Token: "tok-" + sub, RefreshToken: "ref-" + sub, Expiry: "2099-01-01T00:00:00Z",
		})
		fullRecs = append(fullRecs, ColabOneSavedAccountRecord{ID: id, Sub: sub, Email: email})
	}
	_ = v4.Set(colabOneVaultAccountsIndexKey, fullRecs)
	_ = v4.Set("colab", &ColabOneCredentials{
		Token: "tok-sixth", RefreshToken: "ref-sixth", Expiry: "2099-01-01T00:00:00Z",
	})
	_ = v4.Set("google_profile", map[string]string{"sub": "sub-sixth", "email": "sixth@example.com"})

	if _, err := a4.Logout(); !errors.Is(err, ErrMaxSavedAccountsReached) {
		t.Fatalf("Logout with 5-full index + 6th unsynced active = %v, want ErrMaxSavedAccountsReached", err)
	}
	if _, err := a4.PlanAccountImportMerge(map[string]string{"sub": "sub-slot-1", "email": "slot1@example.com"}, ""); !errors.Is(err, ErrMaxSavedAccountsReached) {
		t.Fatalf("PlanAccountImportMerge with 5-full index + 6th unsynced active = %v, want ErrMaxSavedAccountsReached", err)
	}
	if _, wasActive, err := a4.RemoveAccount(fullRecs[0].ID); err != nil || wasActive {
		t.Fatalf("RemoveAccount to free a slot must not deadlock: wasActive=%v err=%v", wasActive, err)
	}
	// Now there is room (4/5), so the 6th active account registers cleanly!
	list4, active4 := a4.SavedAccounts()
	if len(list4) != COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS || active4 == "" {
		t.Fatalf("expected 6th active account to register after freeing a slot, list=%+v active=%q", list4, active4)
	}
}
