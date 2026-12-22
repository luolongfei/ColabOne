package auth

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"net/url"
	"strings"
	"unicode"
	"unicode/utf8"
)

const (
	// COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS caps the number of locally saved Google
	// accounts to support personal/work account separation without turning the
	// client into a bulk account pool.
	COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS = 5

	// COLABONE_ACCOUNT_NOTE_MAX_RUNES limits local per-account display notes.
	COLABONE_ACCOUNT_NOTE_MAX_RUNES = 32

	colabOneVaultAccountsIndexKey   = "google_accounts_index"
	colabOneVaultAccountCredsPrefix = "google_account_creds:"

	colabOneMaxProfileNameRunes = 120
	colabOneMaxPictureURLBytes  = 1024
)

// Multi-account sentinel errors. Their exact Chinese text is matched by
// frontend/src/i18n/backendExactMessages.ts across all six locales.
var (
	ErrMaxSavedAccountsReached   = errors.New("最多可保存 5 个 Google 账号，请先移除不再使用的账号后再添加")
	ErrSavedAccountNotFound      = errors.New("未找到指定的已保存 Google 账号")
	ErrSavedAccountMissingCreds  = errors.New("该账号的本机登录凭据已失效，请重新登录")
	ErrLogoutActiveSessionsExist = errors.New("退出登录前请先释放当前实例")
	ErrRemoveActiveSessionsExist = errors.New("移除当前账号前请先释放当前实例")
	ErrAccountNoteTooLong        = errors.New("账号备注不能超过 32 个字符")
	ErrAccountNoteInvalid        = errors.New("账号备注包含不支持的控制字符")
)

// ColabOneSavedAccountRecord stores non-secret metadata for one locally saved
// Google account inside vault key "google_accounts_index".
type ColabOneSavedAccountRecord struct {
	ID           string `json:"id"`
	Sub          string `json:"sub,omitempty"`
	Email        string `json:"email"`
	Name         string `json:"name,omitempty"`
	Picture      string `json:"picture,omitempty"`
	Note         string `json:"note,omitempty"`
	CloudProject          string `json:"cloud_project,omitempty"`
	ColabPublicAPIProject string `json:"colab_public_api_project,omitempty"`
	AddedAt      int64  `json:"added_at,omitempty"`
	LastUsedAt   int64  `json:"last_used_at,omitempty"`
}

// ColabOneSavedAccount is the secret-free account summary exposed to the
// controller snapshot and settings UI.
type ColabOneSavedAccount struct {
	ID              string `json:"id"`
	Email           string `json:"email"`
	Name            string `json:"name,omitempty"`
	Note            string `json:"note,omitempty"`
	Active          bool   `json:"active"`
	PersistentLogin bool   `json:"persistent_login"`
	DriveAuthorized bool   `json:"drive_authorized"`
	DriveHeadless   bool   `json:"drive_headless"`
	AddedAt         int64  `json:"added_at,omitempty"`
	LastUsedAt      int64  `json:"last_used_at,omitempty"`
}

// ColabOneAccountImportPlan describes the pre-validated vault mutations needed
// to merge a single imported account into the saved accounts registry while
// preserving other locally saved accounts.
type ColabOneAccountImportPlan struct {
	AccountID                      string
	CredsKey                       string
	EffectiveProfile               map[string]string
	EffectiveCloudProject          string
	EffectiveColabPublicAPIProject string
	NextIndex                      []ColabOneSavedAccountRecord
	PrevBackupID                   string
	PrevCreds                      *ColabOneCredentials
	PrevCredsKey                   string
}

func colabOneAccountCredsKey(id string) string {
	return colabOneVaultAccountCredsPrefix + id
}

// ColabOneAccountID returns a deterministic opaque local identifier for a
// Google account, preferring the immutable OpenID subject ("sub") and falling
// back to normalized email for legacy entries.
func ColabOneAccountID(sub, email string) string {
	cleanSub := strings.TrimSpace(sub)
	if cleanSub != "" {
		sum := sha256.Sum256([]byte("sub:" + cleanSub))
		return "sub_" + hex.EncodeToString(sum[:12])
	}
	cleanEmail := strings.ToLower(strings.TrimSpace(email))
	if cleanEmail != "" {
		sum := sha256.Sum256([]byte("email:" + cleanEmail))
		return "email_" + hex.EncodeToString(sum[:12])
	}
	return ""
}

func colabOneSanitizeProfileName(raw string) string {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return ""
	}
	var b strings.Builder
	count := 0
	for _, r := range trimmed {
		if unicode.IsControl(r) {
			continue
		}
		if count >= colabOneMaxProfileNameRunes {
			break
		}
		b.WriteRune(r)
		count++
	}
	return strings.TrimSpace(b.String())
}

func colabOneSanitizePictureURL(raw string) string {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" || len(trimmed) > colabOneMaxPictureURLBytes {
		return ""
	}
	for _, r := range trimmed {
		if unicode.IsControl(r) {
			return ""
		}
	}
	parsed, err := url.Parse(trimmed)
	if err != nil || !strings.EqualFold(parsed.Scheme, "https") || parsed.Host == "" || parsed.User != nil {
		return ""
	}
	return trimmed
}

// NormalizeColabOneAccountNote trims and validates a local per-account note.
func NormalizeColabOneAccountNote(raw string) (string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return "", nil
	}
	for _, r := range trimmed {
		if unicode.IsControl(r) {
			return "", ErrAccountNoteInvalid
		}
	}
	if utf8.RuneCountInString(trimmed) > COLABONE_ACCOUNT_NOTE_MAX_RUNES {
		return "", ErrAccountNoteTooLong
	}
	return trimmed, nil
}

func credsHasLogin(creds *ColabOneCredentials) bool {
	return creds != nil && (creds.Token != "" || creds.RefreshToken != "" || creds.ClientID != "")
}

func credsEqual(a, b *ColabOneCredentials) bool {
	if a == nil || b == nil {
		return a == b
	}
	if a.Token != b.Token ||
		a.RefreshToken != b.RefreshToken ||
		a.IDToken != b.IDToken ||
		a.TokenURI != b.TokenURI ||
		a.ClientID != b.ClientID ||
		a.ClientSecret != b.ClientSecret ||
		a.QuotaProjectID != b.QuotaProjectID ||
		a.RaptToken != b.RaptToken ||
		a.UniverseDomain != b.UniverseDomain ||
		a.Account != b.Account ||
		a.Expiry != b.Expiry ||
		len(a.Scopes) != len(b.Scopes) {
		return false
	}
	for i := range a.Scopes {
		if a.Scopes[i] != b.Scopes[i] {
			return false
		}
	}
	return true
}

type activeAccountVaultSnapshot struct {
	hasColab                 bool
	colab                    *ColabOneCredentials
	hasProfile               bool
	profile                  map[string]string
	hasCloudProject          bool
	cloudProject             string
	hasColabPublicAPIProject bool
	colabPublicAPIProject    string
}

func (a *ColabOneAuth) captureActiveVaultSnapshotLocked() activeAccountVaultSnapshot {
	var snap activeAccountVaultSnapshot
	var creds ColabOneCredentials
	if ok, err := a.vaultGetJSON("colab", &creds); err == nil && ok && credsHasLogin(&creds) {
		snap.hasColab = true
		snap.colab = creds.Clone()
	}
	if prof := a.getProfileMap(); len(prof) > 0 {
		snap.hasProfile = true
		cp := make(map[string]string, len(prof))
		for k, v := range prof {
			cp[k] = v
		}
		snap.profile = cp
	}
	if proj := a.getVaultString("cloud_project"); proj != "" {
		snap.hasCloudProject = true
		snap.cloudProject = proj
	}
	if apiProj := a.getVaultString(colabOneVaultColabPublicAPIProjectKey); apiProj != "" {
		snap.hasColabPublicAPIProject = true
		snap.colabPublicAPIProject = apiProj
	}
	return snap
}

func (a *ColabOneAuth) restoreActiveVaultSnapshotLocked(snap activeAccountVaultSnapshot) {
	if snap.hasColabPublicAPIProject {
		_ = a.vaultSet(colabOneVaultColabPublicAPIProjectKey, snap.colabPublicAPIProject)
	} else if a.getVaultString(colabOneVaultColabPublicAPIProjectKey) != "" {
		_ = a.vaultDelete(colabOneVaultColabPublicAPIProjectKey)
	}
	if snap.hasCloudProject {
		_ = a.vaultSet("cloud_project", snap.cloudProject)
	} else {
		_ = a.vaultDelete("cloud_project")
	}
	if snap.hasProfile {
		_ = a.vaultSet("google_profile", snap.profile)
	} else {
		_ = a.vaultDelete("google_profile")
	}
	if snap.hasColab && snap.colab != nil {
		_ = a.vaultSet("colab", snap.colab)
	} else {
		_ = a.vaultDelete("colab")
	}
}

func (a *ColabOneAuth) syncActiveColabPublicAPIProjectKeyLocked(targetProject string) error {
	if targetProject != "" && isValidProjectID(targetProject) {
		return a.vaultSet(colabOneVaultColabPublicAPIProjectKey, targetProject)
	}
	if a.getVaultString(colabOneVaultColabPublicAPIProjectKey) != "" {
		return a.vaultDelete(colabOneVaultColabPublicAPIProjectKey)
	}
	return nil
}

func credsHasDriveScope(creds *ColabOneCredentials) bool {
	if creds == nil || creds.RefreshToken == "" {
		return false
	}
	for _, s := range creds.Scopes {
		if strings.Contains(strings.ToLower(s), "drive") {
			return true
		}
	}
	return false
}

func credsRequiresDriveQuota(creds *ColabOneCredentials) bool {
	if creds == nil {
		return false
	}
	return strings.HasPrefix(creds.ClientID, COLABONE_GCP_ADC_CLIENT_PREFIX)
}

func profileHasIdentity(prof map[string]string) bool {
	if len(prof) == 0 {
		return false
	}
	return strings.TrimSpace(prof["sub"]) != "" || strings.TrimSpace(prof["email"]) != ""
}

func findSavedAccountIndex(records []ColabOneSavedAccountRecord, sub, email string) int {
	cleanSub := strings.TrimSpace(sub)
	cleanEmail := strings.ToLower(strings.TrimSpace(email))
	if cleanSub != "" {
		for i := range records {
			if strings.TrimSpace(records[i].Sub) == cleanSub {
				return i
			}
		}
	}
	if cleanEmail != "" {
		for i := range records {
			recSub := strings.TrimSpace(records[i].Sub)
			// Only fall back to email match if either side lacks sub so two
			// distinct Google subject IDs are never collapsed together.
			if (cleanSub == "" || recSub == "") && strings.EqualFold(strings.TrimSpace(records[i].Email), cleanEmail) {
				return i
			}
		}
	}
	return -1
}

func findSavedAccountByID(records []ColabOneSavedAccountRecord, accountID string) int {
	cleanID := strings.TrimSpace(accountID)
	if cleanID == "" {
		return -1
	}
	for i := range records {
		if records[i].ID == cleanID {
			return i
		}
	}
	return -1
}

func (a *ColabOneAuth) loadSavedAccountIndexLocked() []ColabOneSavedAccountRecord {
	var raw []ColabOneSavedAccountRecord
	ok, err := a.vaultGetJSON(colabOneVaultAccountsIndexKey, &raw)
	if err != nil || !ok || len(raw) == 0 {
		return []ColabOneSavedAccountRecord{}
	}
	out := make([]ColabOneSavedAccountRecord, 0, len(raw))
	seen := make(map[string]bool, len(raw))
	for _, rec := range raw {
		rec.ID = strings.TrimSpace(rec.ID)
		rec.Sub = strings.TrimSpace(rec.Sub)
		rec.Email = strings.TrimSpace(rec.Email)
		rec.Name = colabOneSanitizeProfileName(rec.Name)
		rec.Picture = colabOneSanitizePictureURL(rec.Picture)
		if note, nerr := NormalizeColabOneAccountNote(rec.Note); nerr == nil {
			rec.Note = note
		} else {
			rec.Note = ""
		}
		if rec.CloudProject != "" && !isValidProjectID(rec.CloudProject) {
			rec.CloudProject = ""
		}
		if rec.ColabPublicAPIProject != "" && !isValidProjectID(rec.ColabPublicAPIProject) {
			rec.ColabPublicAPIProject = ""
		}
		if rec.ID == "" {
			rec.ID = ColabOneAccountID(rec.Sub, rec.Email)
		}
		if rec.ID == "" || seen[rec.ID] {
			continue
		}
		seen[rec.ID] = true
		out = append(out, rec)
	}
	return out
}

func (a *ColabOneAuth) saveSavedAccountIndexLocked(records []ColabOneSavedAccountRecord) error {
	if len(records) == 0 {
		return a.vaultDelete(colabOneVaultAccountsIndexKey)
	}
	return a.vaultSet(colabOneVaultAccountsIndexKey, records)
}

func (a *ColabOneAuth) activeCredsAndProfileLocked() (*ColabOneCredentials, map[string]string, string, bool) {
	var creds ColabOneCredentials
	ok, err := a.vaultGetJSON("colab", &creds)
	if err != nil || !ok || !credsHasLogin(&creds) {
		return nil, nil, "", false
	}
	prof := a.getProfileMap()
	if !profileHasIdentity(prof) {
		if accEmail := strings.TrimSpace(creds.Account); accEmail != "" {
			cp := make(map[string]string, len(prof)+1)
			for k, v := range prof {
				cp[k] = v
			}
			cp["email"] = accEmail
			prof = cp
		}
	}
	cloudProj := a.getVaultString("cloud_project")
	if cloudProj != "" && !isValidProjectID(cloudProj) {
		cloudProj = ""
	}
	return &creds, prof, cloudProj, true
}

// syncActiveToRegistryLocked lazily registers or updates the currently active
// "colab" + "google_profile" + "cloud_project" tuple into the multi-account
// registry. Credentials are persisted before the index is updated so the index
// never points to a missing credential slot. It must be called with a.quotaMu held.
func (a *ColabOneAuth) syncActiveToRegistryLocked(touchLastUsed bool) (string, []ColabOneSavedAccountRecord, error) {
	records := a.loadSavedAccountIndexLocked()
	creds, prof, cloudProj, hasActive := a.activeCredsAndProfileLocked()
	if !hasActive || !profileHasIdentity(prof) {
		return "", records, nil
	}

	sub := strings.TrimSpace(prof["sub"])
	email := strings.TrimSpace(prof["email"])
	name := colabOneSanitizeProfileName(prof["name"])
	picture := colabOneSanitizePictureURL(prof["picture"])
	nowTS := a.now().Unix()

	idx := findSavedAccountIndex(records, sub, email)
	if idx >= 0 {
		rec := records[idx]
		changed := false
		if sub != "" && rec.Sub != sub {
			rec.Sub = sub
			changed = true
		}
		if email != "" && rec.Email != email {
			rec.Email = email
			changed = true
		}
		if name != "" && rec.Name != name {
			rec.Name = name
			changed = true
		}
		if picture != "" && rec.Picture != picture {
			rec.Picture = picture
			changed = true
		}
		if cloudProj != "" && rec.CloudProject != cloudProj {
			rec.CloudProject = cloudProj
			changed = true
		}
		if apiProj := a.getVaultString(colabOneVaultColabPublicAPIProjectKey); isValidProjectID(apiProj) && rec.ColabPublicAPIProject != apiProj {
			rec.ColabPublicAPIProject = apiProj
			changed = true
		}
		if rec.AddedAt == 0 {
			rec.AddedAt = nowTS
			changed = true
		}
		if touchLastUsed || rec.LastUsedAt == 0 {
			if rec.LastUsedAt != nowTS {
				rec.LastUsedAt = nowTS
				changed = true
			}
		}
		var stored ColabOneCredentials
		hasStored, _ := a.vaultGetJSON(colabOneAccountCredsKey(rec.ID), &stored)
		if !hasStored || !credsEqual(&stored, creds) {
			if err := a.vaultSet(colabOneAccountCredsKey(rec.ID), creds); err != nil {
				return "", records, err
			}
		}
		if changed {
			nextRecords := append([]ColabOneSavedAccountRecord(nil), records...)
			nextRecords[idx] = rec
			if err := a.saveSavedAccountIndexLocked(nextRecords); err != nil {
				return "", records, err
			}
			records = nextRecords
		}
		return rec.ID, records, nil
	}

	// Respect the max cap so an externally populated full vault never grows
	// unboundedly or silently drops the unsynced active account on mutation.
	if len(records) >= COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS {
		return "", records, ErrMaxSavedAccountsReached
	}

	id := ColabOneAccountID(sub, email)
	if id == "" {
		return "", records, nil
	}
	apiProj := a.getVaultString(colabOneVaultColabPublicAPIProjectKey)
	if !isValidProjectID(apiProj) {
		apiProj = ""
	}
	rec := ColabOneSavedAccountRecord{
		ID:                    id,
		Sub:                   sub,
		Email:                 email,
		Name:                  name,
		Picture:               picture,
		CloudProject:          cloudProj,
		ColabPublicAPIProject: apiProj,
		AddedAt:               nowTS,
		LastUsedAt:            nowTS,
	}
	if err := a.vaultSet(colabOneAccountCredsKey(rec.ID), creds); err != nil {
		return "", records, err
	}
	nextRecords := append(append([]ColabOneSavedAccountRecord(nil), records...), rec)
	if err := a.saveSavedAccountIndexLocked(nextRecords); err != nil {
		_ = a.vaultDelete(colabOneAccountCredsKey(rec.ID))
		return "", records, err
	}
	return rec.ID, nextRecords, nil
}

// mirrorActiveCredsToRegistryLocked mirrors refreshed active "colab" credentials
// into the active account's saved slot so switching away and back retains the
// latest access/refresh tokens. Caller holds a.mu; this acquires a.quotaMu.
func (a *ColabOneAuth) mirrorActiveCredsToRegistryLocked(creds *ColabOneCredentials) {
	if !credsHasLogin(creds) {
		return
	}
	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()
	prof := a.getProfileMap()
	sub := strings.TrimSpace(prof["sub"])
	email := strings.TrimSpace(prof["email"])
	if sub == "" && email == "" {
		email = strings.TrimSpace(creds.Account)
	}
	if sub == "" && email == "" {
		return
	}
	records := a.loadSavedAccountIndexLocked()
	idx := findSavedAccountIndex(records, sub, email)
	if idx < 0 {
		return
	}
	_ = a.vaultSet(colabOneAccountCredsKey(records[idx].ID), creds)
}

// mirrorActiveCloudProjectToRegistryLocked keeps the active account's saved
// Drive quota project ID synchronized with "cloud_project". Caller holds a.quotaMu.
func (a *ColabOneAuth) mirrorActiveCloudProjectToRegistryLocked(projectID string) {
	if projectID != "" && !isValidProjectID(projectID) {
		return
	}
	_, prof, _, hasActive := a.activeCredsAndProfileLocked()
	if !hasActive || !profileHasIdentity(prof) {
		return
	}
	records := a.loadSavedAccountIndexLocked()
	idx := findSavedAccountIndex(records, prof["sub"], prof["email"])
	if idx < 0 {
		return
	}
	if records[idx].CloudProject == projectID {
		return
	}
	records[idx].CloudProject = projectID
	_ = a.saveSavedAccountIndexLocked(records)
}

// mirrorActiveColabPublicAPIProjectToRegistryLocked keeps the active account's
// saved Colab Public API quota project ID synchronized with "colab_public_api_project".
// Caller holds a.quotaMu.
func (a *ColabOneAuth) mirrorActiveColabPublicAPIProjectToRegistryLocked(projectID string) {
	if projectID != "" && !isValidProjectID(projectID) {
		return
	}
	_, prof, _, hasActive := a.activeCredsAndProfileLocked()
	if !hasActive || !profileHasIdentity(prof) {
		return
	}
	records := a.loadSavedAccountIndexLocked()
	idx := findSavedAccountIndex(records, prof["sub"], prof["email"])
	if idx < 0 {
		return
	}
	if records[idx].ColabPublicAPIProject == projectID {
		return
	}
	records[idx].ColabPublicAPIProject = projectID
	_ = a.saveSavedAccountIndexLocked(records)
}

// buildSavedAccountSummaryLocked converts one index record into its secret-free
// public representation without making any network requests.
func (a *ColabOneAuth) buildSavedAccountSummaryLocked(rec ColabOneSavedAccountRecord, activeID string, activeCreds *ColabOneCredentials, activeCloudProj string) ColabOneSavedAccount {
	isActive := activeID != "" && rec.ID == activeID
	var creds *ColabOneCredentials
	cloudProj := rec.CloudProject
	if isActive && activeCreds != nil {
		creds = activeCreds
		if activeCloudProj != "" {
			cloudProj = activeCloudProj
		}
	} else {
		var stored ColabOneCredentials
		if ok, err := a.vaultGetJSON(colabOneAccountCredsKey(rec.ID), &stored); err == nil && ok && credsHasLogin(&stored) {
			creds = &stored
		}
	}
	driveAuth := credsHasDriveScope(creds)
	needsQuota := credsRequiresDriveQuota(creds)
	driveHeadless := driveAuth && (!needsQuota || isValidProjectID(cloudProj))
	return ColabOneSavedAccount{
		ID:              rec.ID,
		Email:           rec.Email,
		Name:            rec.Name,
		Note:            rec.Note,
		Active:          isActive,
		PersistentLogin: creds != nil && creds.RefreshToken != "",
		DriveAuthorized: driveAuth,
		DriveHeadless:   driveHeadless,
		AddedAt:         rec.AddedAt,
		LastUsedAt:      rec.LastUsedAt,
	}
}

// SavedAccounts returns the ordered list of locally saved Google accounts
// (without any tokens or secrets) and the currently active account ID (empty
// when signed out). It lazily registers a legacy single-account login.
func (a *ColabOneAuth) SavedAccounts() ([]ColabOneSavedAccount, string) {
	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()

	activeID, records, _ := a.syncActiveToRegistryLocked(false)
	activeCreds, _, activeCloudProj, _ := a.activeCredsAndProfileLocked()
	out := make([]ColabOneSavedAccount, 0, len(records))
	for _, rec := range records {
		out = append(out, a.buildSavedAccountSummaryLocked(rec, activeID, activeCreds, activeCloudProj))
	}
	return out, activeID
}

// SwitchAccount activates a previously saved Google account by ID. It requires
// all managed runtime sessions to be released first, persists any updates from
// the outgoing active account back to its slot, atomically swaps the active
// vault keys, and cancels all in-flight token refreshes.
func (a *ColabOneAuth) SwitchAccount(accountID string) (*ColabOneSavedAccount, error) {
	cleanID := strings.TrimSpace(accountID)
	if cleanID == "" {
		return nil, ErrSavedAccountNotFound
	}

	a.finishMu.Lock()
	defer a.finishMu.Unlock()

	var staleRefreshCancels []context.CancelFunc
	a.mu.Lock()
	defer func() {
		a.mu.Unlock()
		for _, cancel := range staleRefreshCancels {
			cancel()
		}
	}()

	if a.hasActiveSessions() {
		return nil, ErrActiveSessionsExist
	}

	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()

	activeID, records, syncErr := a.syncActiveToRegistryLocked(false)
	if syncErr != nil {
		return nil, syncErr
	}
	idx := findSavedAccountByID(records, cleanID)
	if idx < 0 {
		return nil, ErrSavedAccountNotFound
	}
	target := records[idx]

	var targetCreds ColabOneCredentials
	hasCreds, err := a.vaultGetJSON(colabOneAccountCredsKey(target.ID), &targetCreds)
	if err != nil {
		return nil, err
	}
	if !hasCreds || !credsHasLogin(&targetCreds) {
		return nil, ErrSavedAccountMissingCreds
	}

	// Already active: keep state consistent without churning tokens.
	if activeID == target.ID {
		summary := a.buildSavedAccountSummaryLocked(target, target.ID, &targetCreds, target.CloudProject)
		return &summary, nil
	}

	prevSnap := a.captureActiveVaultSnapshotLocked()
	prevQuotaEpoch := a.quotaEpoch
	a.quotaEpoch++
	a.quotaProbeCache = nil
	a.colabPublicAPIProbeCache = nil

	if target.CloudProject != "" && isValidProjectID(target.CloudProject) {
		if err := a.vaultSet("cloud_project", target.CloudProject); err != nil {
			a.quotaEpoch = prevQuotaEpoch
			return nil, err
		}
	} else {
		if err := a.vaultDelete("cloud_project"); err != nil {
			a.quotaEpoch = prevQuotaEpoch
			return nil, err
		}
	}
	if err := a.syncActiveColabPublicAPIProjectKeyLocked(target.ColabPublicAPIProject); err != nil {
		a.restoreActiveVaultSnapshotLocked(prevSnap)
		a.quotaEpoch = prevQuotaEpoch
		return nil, err
	}

	nextProf := map[string]string{
		"email": target.Email,
		"sub":   target.Sub,
	}
	if target.Name != "" {
		nextProf["name"] = target.Name
	}
	if target.Picture != "" {
		nextProf["picture"] = target.Picture
	}
	if err := a.vaultSet("google_profile", nextProf); err != nil {
		a.restoreActiveVaultSnapshotLocked(prevSnap)
		a.quotaEpoch = prevQuotaEpoch
		return nil, err
	}
	if err := a.vaultSet("colab", &targetCreds); err != nil {
		a.restoreActiveVaultSnapshotLocked(prevSnap)
		a.quotaEpoch = prevQuotaEpoch
		return nil, err
	}

	target.LastUsedAt = a.now().Unix()
	records[idx] = target
	_ = a.saveSavedAccountIndexLocked(records)

	a.authResetGen++
	a.credGen++
	a.flow = nil
	a.loginEvt.Clear()
	staleRefreshCancels = a.detachRefreshFlightsLocked()

	summary := a.buildSavedAccountSummaryLocked(target, target.ID, &targetCreds, target.CloudProject)
	return &summary, nil
}

// Logout signs out the currently active Google account while preserving its
// credentials in the saved accounts list so the user can switch back later.
func (a *ColabOneAuth) Logout() (string, error) {
	a.finishMu.Lock()
	defer a.finishMu.Unlock()

	var staleRefreshCancels []context.CancelFunc
	a.mu.Lock()
	defer func() {
		a.mu.Unlock()
		for _, cancel := range staleRefreshCancels {
			cancel()
		}
	}()

	if a.hasActiveSessions() {
		return "", ErrLogoutActiveSessionsExist
	}

	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()

	_, prof, _, hasActive := a.activeCredsAndProfileLocked()
	email := ""
	if prof != nil {
		email = strings.TrimSpace(prof["email"])
	}
	if hasActive {
		if _, _, err := a.syncActiveToRegistryLocked(false); err != nil {
			return "", err
		}
	}

	prevSnap := a.captureActiveVaultSnapshotLocked()
	prevQuotaEpoch := a.quotaEpoch
	a.quotaEpoch++
	a.quotaProbeCache = nil
	a.colabPublicAPIProbeCache = nil
	if err := a.vaultDelete("cloud_project"); err != nil {
		a.quotaEpoch = prevQuotaEpoch
		return "", err
	}
	if err := a.syncActiveColabPublicAPIProjectKeyLocked(""); err != nil {
		a.restoreActiveVaultSnapshotLocked(prevSnap)
		a.quotaEpoch = prevQuotaEpoch
		return "", err
	}
	if err := a.vaultDelete("google_profile"); err != nil {
		a.restoreActiveVaultSnapshotLocked(prevSnap)
		a.quotaEpoch = prevQuotaEpoch
		return "", err
	}
	if err := a.vaultDelete("colab"); err != nil {
		a.restoreActiveVaultSnapshotLocked(prevSnap)
		a.quotaEpoch = prevQuotaEpoch
		return "", err
	}

	a.authResetGen++
	a.credGen++
	a.flow = nil
	a.loginEvt.Clear()
	staleRefreshCancels = a.detachRefreshFlightsLocked()
	return email, nil
}

// RemoveAccount permanently deletes a saved Google account's local credentials
// and removes it from the saved list. If the removed account is currently
// active, all runtime sessions must be stopped first and the client transitions
// to the signed-out state without auto-switching to another account.
func (a *ColabOneAuth) RemoveAccount(accountID string) (string, bool, error) {
	cleanID := strings.TrimSpace(accountID)
	if cleanID == "" {
		return "", false, ErrSavedAccountNotFound
	}

	a.finishMu.Lock()
	defer a.finishMu.Unlock()

	var staleRefreshCancels []context.CancelFunc
	a.mu.Lock()
	defer func() {
		a.mu.Unlock()
		for _, cancel := range staleRefreshCancels {
			cancel()
		}
	}()

	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()

	activeID, records, syncErr := a.syncActiveToRegistryLocked(false)
	if syncErr != nil && !errors.Is(syncErr, ErrMaxSavedAccountsReached) {
		return "", false, syncErr
	}
	idx := findSavedAccountByID(records, cleanID)
	if idx < 0 {
		return "", false, ErrSavedAccountNotFound
	}
	target := records[idx]
	wasActive := activeID != "" && activeID == target.ID

	if wasActive && a.hasActiveSessions() {
		return "", false, ErrRemoveActiveSessionsExist
	}

	next := make([]ColabOneSavedAccountRecord, 0, len(records)-1)
	next = append(next, records[:idx]...)
	next = append(next, records[idx+1:]...)

	var prevTargetCreds ColabOneCredentials
	hadTargetCreds, _ := a.vaultGetJSON(colabOneAccountCredsKey(target.ID), &prevTargetCreds)
	prevSnap := a.captureActiveVaultSnapshotLocked()
	prevQuotaEpoch := a.quotaEpoch

	restoreTargetSlot := func() {
		if hadTargetCreds {
			_ = a.vaultSet(colabOneAccountCredsKey(target.ID), &prevTargetCreds)
		}
		_ = a.saveSavedAccountIndexLocked(records)
	}

	if err := a.saveSavedAccountIndexLocked(next); err != nil {
		return "", false, err
	}

	if wasActive {
		a.quotaEpoch++
		a.quotaProbeCache = nil
		a.colabPublicAPIProbeCache = nil
		if err := a.vaultDelete("cloud_project"); err != nil {
			a.quotaEpoch = prevQuotaEpoch
			restoreTargetSlot()
			return "", false, err
		}
		if err := a.syncActiveColabPublicAPIProjectKeyLocked(""); err != nil {
			a.restoreActiveVaultSnapshotLocked(prevSnap)
			a.quotaEpoch = prevQuotaEpoch
			restoreTargetSlot()
			return "", false, err
		}
		if err := a.vaultDelete("google_profile"); err != nil {
			a.restoreActiveVaultSnapshotLocked(prevSnap)
			a.quotaEpoch = prevQuotaEpoch
			restoreTargetSlot()
			return "", false, err
		}
		if err := a.vaultDelete("colab"); err != nil {
			a.restoreActiveVaultSnapshotLocked(prevSnap)
			a.quotaEpoch = prevQuotaEpoch
			restoreTargetSlot()
			return "", false, err
		}
	}

	if err := a.vaultDelete(colabOneAccountCredsKey(target.ID)); err != nil {
		if wasActive {
			a.restoreActiveVaultSnapshotLocked(prevSnap)
			a.quotaEpoch = prevQuotaEpoch
		}
		restoreTargetSlot()
		return "", false, err
	}

	if wasActive {
		a.authResetGen++
		a.credGen++
		a.flow = nil
		a.loginEvt.Clear()
		staleRefreshCancels = a.detachRefreshFlightsLocked()
	}

	return target.Email, wasActive, nil
}

// SaveAccountNote updates the local display note for a saved Google account.
func (a *ColabOneAuth) SaveAccountNote(accountID, rawNote string) (*ColabOneSavedAccount, error) {
	cleanID := strings.TrimSpace(accountID)
	if cleanID == "" {
		return nil, ErrSavedAccountNotFound
	}
	cleanNote, err := NormalizeColabOneAccountNote(rawNote)
	if err != nil {
		return nil, err
	}

	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()

	activeID, records, syncErr := a.syncActiveToRegistryLocked(false)
	if syncErr != nil && !errors.Is(syncErr, ErrMaxSavedAccountsReached) {
		return nil, syncErr
	}
	idx := findSavedAccountByID(records, cleanID)
	if idx < 0 {
		return nil, ErrSavedAccountNotFound
	}
	records[idx].Note = cleanNote
	if err := a.saveSavedAccountIndexLocked(records); err != nil {
		return nil, err
	}
	activeCreds, _, activeCloudProj, _ := a.activeCredsAndProfileLocked()
	summary := a.buildSavedAccountSummaryLocked(records[idx], activeID, activeCreds, activeCloudProj)
	return &summary, nil
}

// PlanAccountImportMerge prepares an atomic migration merge for an imported
// Google account. It preserves the current active account (if any) and all
// other saved accounts in the registry, enforcing COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS
// before any vault mutation takes place.
func (a *ColabOneAuth) PlanAccountImportMerge(profile map[string]string, cloudProject string) (*ColabOneAccountImportPlan, error) {
	a.quotaMu.Lock()
	defer a.quotaMu.Unlock()

	records := a.loadSavedAccountIndexLocked()
	var prevBackupID string
	var prevCreds *ColabOneCredentials
	var prevCredsKey string
	nowTS := a.now().Unix()

	// Ensure a legacy single-account login currently in vault is preserved in
	// the planned index before the imported account overwrites "colab".
	if curCreds, curProf, curProj, hasCur := a.activeCredsAndProfileLocked(); hasCur && profileHasIdentity(curProf) {
		curSub := strings.TrimSpace(curProf["sub"])
		curEmail := strings.TrimSpace(curProf["email"])
		curAPIProj := a.getVaultString(colabOneVaultColabPublicAPIProjectKey)
		if !isValidProjectID(curAPIProj) {
			curAPIProj = ""
		}
		curIdx := findSavedAccountIndex(records, curSub, curEmail)
		if curIdx >= 0 {
			rec := records[curIdx]
			if curSub != "" {
				rec.Sub = curSub
			}
			if curEmail != "" {
				rec.Email = curEmail
			}
			if name := colabOneSanitizeProfileName(curProf["name"]); name != "" {
				rec.Name = name
			}
			if pic := colabOneSanitizePictureURL(curProf["picture"]); pic != "" {
				rec.Picture = pic
			}
			if curProj != "" {
				rec.CloudProject = curProj
			}
			if curAPIProj != "" {
				rec.ColabPublicAPIProject = curAPIProj
			}
			records[curIdx] = rec
			prevBackupID = rec.ID
			prevCreds = curCreds.Clone()
			prevCredsKey = colabOneAccountCredsKey(rec.ID)
		} else if id := ColabOneAccountID(curSub, curEmail); id != "" {
			if len(records) >= COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS {
				return nil, ErrMaxSavedAccountsReached
			}
			rec := ColabOneSavedAccountRecord{
				ID:                    id,
				Sub:                   curSub,
				Email:                 curEmail,
				Name:                  colabOneSanitizeProfileName(curProf["name"]),
				Picture:               colabOneSanitizePictureURL(curProf["picture"]),
				CloudProject:          curProj,
				ColabPublicAPIProject: curAPIProj,
				AddedAt:               nowTS,
				LastUsedAt:            nowTS,
			}
			records = append(records, rec)
			prevBackupID = rec.ID
			prevCreds = curCreds.Clone()
			prevCredsKey = colabOneAccountCredsKey(rec.ID)
		}
	}

	impSub := strings.TrimSpace(profile["sub"])
	impEmail := strings.TrimSpace(profile["email"])
	if impSub == "" && impEmail == "" {
		// Imported credentials without profile metadata cannot be indexed yet;
		// Profile() will register them once fetched. Still preserve any legacy active account.
		return &ColabOneAccountImportPlan{
			NextIndex:    records,
			PrevBackupID: prevBackupID,
			PrevCreds:    prevCreds,
			PrevCredsKey: prevCredsKey,
		}, nil
	}

	impName := colabOneSanitizeProfileName(profile["name"])
	impPic := colabOneSanitizePictureURL(profile["picture"])
	impProj := strings.TrimSpace(cloudProject)
	if impProj != "" && !isValidProjectID(impProj) {
		impProj = ""
	}

	idx := findSavedAccountIndex(records, impSub, impEmail)
	var targetID string
	effectiveCloudProj := impProj
	effectiveColabAPIProj := ""
	effectiveProfile := make(map[string]string, len(profile)+2)
	for k, v := range profile {
		if trimmed := strings.TrimSpace(v); trimmed != "" {
			effectiveProfile[k] = trimmed
		}
	}
	if idx >= 0 {
		rec := records[idx]
		if impSub != "" {
			rec.Sub = impSub
		} else if rec.Sub != "" {
			effectiveProfile["sub"] = rec.Sub
		}
		if impEmail != "" {
			rec.Email = impEmail
		} else if rec.Email != "" {
			effectiveProfile["email"] = rec.Email
		}
		if impName != "" {
			rec.Name = impName
		} else if rec.Name != "" {
			effectiveProfile["name"] = rec.Name
		}
		if impPic != "" {
			rec.Picture = impPic
		} else if rec.Picture != "" {
			effectiveProfile["picture"] = rec.Picture
		}
		if impProj != "" {
			rec.CloudProject = impProj
		} else if isValidProjectID(rec.CloudProject) {
			effectiveCloudProj = rec.CloudProject
		}
		if isValidProjectID(rec.ColabPublicAPIProject) {
			effectiveColabAPIProj = rec.ColabPublicAPIProject
		}
		if rec.AddedAt == 0 {
			rec.AddedAt = nowTS
		}
		rec.LastUsedAt = nowTS
		records[idx] = rec
		targetID = rec.ID
	} else {
		if len(records) >= COLABONE_MAX_SAVED_GOOGLE_ACCOUNTS {
			return nil, ErrMaxSavedAccountsReached
		}
		targetID = ColabOneAccountID(impSub, impEmail)
		if targetID != "" {
			records = append(records, ColabOneSavedAccountRecord{
				ID:           targetID,
				Sub:          impSub,
				Email:        impEmail,
				Name:         impName,
				Picture:      impPic,
				CloudProject: impProj,
				AddedAt:      nowTS,
				LastUsedAt:   nowTS,
			})
		}
	}

	// If the imported account is the same account as prevBackupID, avoid a redundant
	// previous-account credential write because CredsKey overwrites it with imported creds.
	if prevBackupID != "" && prevBackupID == targetID {
		prevBackupID = ""
		prevCreds = nil
		prevCredsKey = ""
	}

	credsKey := ""
	if targetID != "" {
		credsKey = colabOneAccountCredsKey(targetID)
	}
	return &ColabOneAccountImportPlan{
		AccountID:                      targetID,
		CredsKey:                       credsKey,
		EffectiveProfile:               effectiveProfile,
		EffectiveCloudProject:          effectiveCloudProj,
		EffectiveColabPublicAPIProject: effectiveColabAPIProj,
		NextIndex:                      records,
		PrevBackupID:                   prevBackupID,
		PrevCreds:                      prevCreds,
		PrevCredsKey:                   prevCredsKey,
	}, nil
}

// VaultAccountsIndexKey exposes the vault key storing saved account metadata
// for atomic rollback snapshots in controller migration imports.
func VaultAccountsIndexKey() string {
	return colabOneVaultAccountsIndexKey
}

// VaultColabPublicAPIProjectKey exposes the vault key storing the active
// account's Colab Public API quota project ID for atomic migration isolation.
func VaultColabPublicAPIProjectKey() string {
	return colabOneVaultColabPublicAPIProjectKey
}
