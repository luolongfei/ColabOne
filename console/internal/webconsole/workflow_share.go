package webconsole

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/fsutil"
)

const (
	// WorkflowShareCookieName is the HttpOnly session cookie issued to guest workflow share clients.
	WorkflowShareCookieName = "colabone_wf_session"
	// WorkflowShareClientHeaderValue is the expected X-ColabOne-Client header value on share API calls.
	WorkflowShareClientHeaderValue = "web-share"
	// WorkflowShareRoutePath is the HTTP route path for guest workflow sharing.
	WorkflowShareRoutePath = "/share"
	// VaultWorkflowShareHMACKey is the vault entry key storing the 32-byte HMAC master key for workflow share links.
	VaultWorkflowShareHMACKey = "web_workflow_share_hmac_key"
	// VaultWorkflowShareSessionsKey is the vault entry key storing persisted guest workflow share sessions.
	VaultWorkflowShareSessionsKey = "web_workflow_share_sessions"
	// WorkflowSharesFilename is the JSON file persisted in ConfigDir holding share records and ownership maps.
	WorkflowSharesFilename = "workflow-shares.json"

	// WorkflowShareTTLOneTime grants a single-use link that also expires after 24h if never activated.
	WorkflowShareTTLOneTime = "once"
	// WorkflowShareTTL24h grants a share link valid for 24 hours (default).
	WorkflowShareTTL24h = "24h"
	// WorkflowShareTTL7d grants a share link valid for 7 days.
	WorkflowShareTTL7d = "7d"
	// WorkflowShareTTLForever grants a share link valid until manually revoked.
	WorkflowShareTTLForever = "forever"

	// BuiltinDigitalHumanGroupKey expands to both built-in digital human video workflows.
	BuiltinDigitalHumanGroupKey = "colabone-digital-human-group"
)

const (
	workflowShareKeyPrefix            = "co_wf_"
	workflowShareHMACContext          = "colabone:wf_share:v1:"
	workflowShareSwitchRoutePath      = "/share/switch"
	workflowShareSwitchHMACContext    = "colabone:wf_share_switch:v1:"
	workflowShareSwitchTokenTTL       = 5 * time.Minute
	workflowShareCrockfordAlphabet    = "0123456789abcdefghjkmnpqrstvwxyz"
	workflowShareIDLen                = 12
	workflowShareNonceBytes           = 16
	workflowShareTagBytes             = 16
	workflowShareHMACKeyBytes         = 32
	workflowShareFileVersion          = 1
	workflowShareSessionsVersion      = 1
	maxWorkflowShareLabelRunes        = 80
	maxWorkflowShareTitleRunes        = 80
	maxWorkflowShareWorkflowIDs       = 64
	maxWorkflowShareRecords           = 256
	maxWorkflowShareSessions          = 256
	maxWorkflowShareSessionsPerShare  = 32
	maxWorkflowShareInputsTracked     = 2048
	maxWorkflowShareInputsPerShare    = 256
	maxWorkflowShareTasksTracked      = 256
	maxWorkflowSharePreviewsPerShare  = 128
	maxWorkflowShareOutputsTracked    = 4096
	maxWorkflowShareCreateBodyBytes   = int64(64 << 10)
	maxWorkflowShareUploadBodyBytes   = int64(96 << 20)
	maxWorkflowShareConcurrentUploads = 2
	maxGuestOverrideStringRunes       = 200000
	workflowShareTaskRetention        = 2 * time.Minute
	workflowShareRateLimitMaxPerIP    = 5
	workflowShareRateLimitMaxGlobal   = 25
	workflowShareRateLimitWindow      = 5 * time.Minute
)

var (
	workflowShareIDRe            = regexp.MustCompile(`^[0-9a-hjkmnp-tv-z]{12}$`)
	workflowShareWorkflowIDRe    = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,80}$`)
	workflowShareVoicePresetRe   = regexp.MustCompile(`^[a-zA-Z0-9_-]{1,64}$`)
	guestHostUnixPathRe          = regexp.MustCompile(`(?:^|[\s"'(\[:=])/(?:content|home|Users|tmp|var|etc|root|opt|mnt|proc|sys|Volumes)/`)
	guestHostWinPathRe           = regexp.MustCompile(`(?i)(?:^|[\s"'(\[:=])[a-z]:\\`)
	guestSensitiveTokenRe        = regexp.MustCompile(`(?i)\b(?:hf_[a-z0-9]{8,}|ya29\.[a-z0-9._-]{8,}|co_wf_[a-z0-9._-]{8,}|co_gal_[a-z0-9._-]{8,}|co_web_[a-z0-9._-]{8,}|sk-[a-z0-9_-]{12,}|bearer\s+[a-z0-9._~+/-]{8,})`)
	builtinDigitalHumanIDs       = []string{"digital-human-infinitetalk", "digital-human-longcat"}
	guestAllowedTtsPreviewFields = []string{
		"preview_id",
		"cached",
		"engine_id",
		"voice_preset",
		"text",
		"sample_rate",
		"duration_seconds",
		"mime",
		"size",
		"sha256",
		"data",
	}
	guestAllowedOutputFields = []string{
		"id",
		"workflow_id",
		"workflow_name",
		"kind",
		"filename",
		"extension",
		"mime",
		"size",
		"sha256",
		"created_at",
		"elapsed",
		"task_id",
		"prompt_id",
		"is_inspect",
		"drive_exported",
		"storage",
		"gpu_name",
		"provider_name",
		"output_seq",
		"engine",
		"engine_label",
		"model_name",
		"fashion_model_id",
		"fashion_model_name",
		"hand_refiner",
		"hand_refiner_label",
		"hand_guard",
		"run_config",
		"protected_by_admin_share",
	}
	guestAllowedComfyUIFields = []string{
		"installed",
		"running",
		"state",
		"tag",
		"cached_tts_engines",
		"queue_running",
		"queue_pending",
		"workflow_queue_limit",
		"workflow_queue_pending",
		"error",
	}
	guestAllowedTaskFields = []string{
		"id",
		"kind",
		"model_id",
		"state",
		"progress",
		"message",
		"error",
		"created_at",
		"started_at",
		"finished_at",
		"elapsed_seconds",
		"queue_position",
		"queue_ahead",
		"summary",
		"workflow_name",
		"download",
		"local_api",
	}
)

// ColabOneWorkflowShareCreateRequest configures a new guest workflow share link.
type ColabOneWorkflowShareCreateRequest struct {
	Label               string   `json:"label"`
	Title               string   `json:"title"`
	WorkflowIDs         []string `json:"workflow_ids"`
	TTLMode             string   `json:"ttl_mode"`
	AllowGPUUse         *bool    `json:"allow_gpu_use,omitempty"`
	GPUMode             string   `json:"gpu_mode,omitempty"`
	AllowGPUStart       *bool    `json:"allow_gpu_start,omitempty"`
	CULimit             *float64 `json:"cu_limit,omitempty"`
	AllowedGPUs         []string `json:"allowed_gpus,omitempty"`
	AllowExternalAPI    *bool    `json:"allow_external_api,omitempty"`
	AllowHostAPIKeys    *bool    `json:"allow_host_api_keys,omitempty"`
	AllowDownloadOutput *bool    `json:"allow_download_output,omitempty"`
	AllowDeleteOutput   *bool    `json:"allow_delete_output,omitempty"`
	AllowDriveExport    *bool    `json:"allow_drive_export,omitempty"`
}

// ColabOneWorkflowShareSummary describes a workflow share entry for the host desktop UI.
type ColabOneWorkflowShareSummary struct {
	ID                  string   `json:"id"`
	Label               string   `json:"label"`
	Title               string   `json:"title"`
	WorkflowIDs         []string `json:"workflow_ids"`
	TTLMode             string   `json:"ttl_mode"`
	SingleUse           bool     `json:"single_use"`
	Status              string   `json:"status"`
	CreatedAt           int64    `json:"created_at"`
	ExpiresAt           int64    `json:"expires_at"`
	RevokedAt           int64    `json:"revoked_at,omitempty"`
	DeleteRequested     bool     `json:"delete_requested,omitempty"`
	ConsumedAt          int64    `json:"consumed_at,omitempty"`
	ActiveSessions      int      `json:"active_sessions"`
	OnlineSessions      int      `json:"online_sessions"`
	OnlineUniqueIPs     int      `json:"online_unique_ips"`
	BackgroundSessions  int      `json:"background_sessions"`
	BlockedIPCount      int      `json:"blocked_ip_count"`
	OutputCount         int      `json:"output_count"`
	URL                 string   `json:"url,omitempty"`
	LocalURL            string   `json:"local_url,omitempty"`
	UsesPublicHost      bool     `json:"uses_public_host"`
	CanCopyLink         bool     `json:"can_copy_link"`
	Paused              bool     `json:"paused"`
	AllowGPUUse         bool     `json:"allow_gpu_use"`
	GPUMode             string   `json:"gpu_mode"`
	AllowGPUStart       bool     `json:"allow_gpu_start"`
	CULimit             float64  `json:"cu_limit"`
	CUUsed              float64  `json:"cu_used"`
	CUExhausted         bool     `json:"cu_exhausted"`
	AllowedGPUs         []string `json:"allowed_gpus"`
	PreferredGPU        string   `json:"preferred_gpu,omitempty"`
	IdleMinutes         int      `json:"idle_minutes"`
	ReleaseMode         string   `json:"release_mode"`
	AllowExternalAPI    bool     `json:"allow_external_api"`
	AllowHostAPIKeys    bool     `json:"allow_host_api_keys"`
	AllowDownloadOutput bool     `json:"allow_download_output"`
	AllowDeleteOutput   bool     `json:"allow_delete_output"`
	AllowDriveExport    bool     `json:"allow_drive_export"`
	ActiveTaskCount     int      `json:"active_task_count"`
	OwnsActiveGPU       bool     `json:"owns_active_gpu"`
}

// ColabOneWorkflowShareListState aggregates all workflow shares and active guest session metrics.
type ColabOneWorkflowShareListState struct {
	Shares                  []ColabOneWorkflowShareSummary `json:"shares"`
	ActiveCount             int                            `json:"active_count"`
	TotalActiveSessions     int                            `json:"total_active_sessions"`
	TotalOnlineSessions     int                            `json:"total_online_sessions"`
	TotalOnlineUniqueIPs    int                            `json:"total_online_unique_ips"`
	TotalBackgroundSessions int                            `json:"total_background_sessions"`
	PresenceVersion         int64                          `json:"presence_version,omitempty"`
}

// ColabOneWorkflowShareCapabilities advertises guest-mode capabilities on /api/share/capabilities.
type ColabOneWorkflowShareCapabilities struct {
	Runtime              string   `json:"runtime"`
	Version              string   `json:"version"`
	ShareID              string   `json:"share_id"`
	Title                string   `json:"title"`
	AllowedWorkflowIDs   []string `json:"allowed_workflow_ids"`
	Paused               bool     `json:"paused"`
	AllowGPUUse          bool     `json:"allow_gpu_use"`
	GPUMode              string   `json:"gpu_mode"`
	AllowGPUStart        bool     `json:"allow_gpu_start"`
	AllowExternalAPI     bool     `json:"allow_external_api"`
	AllowHostAPIKeys     bool     `json:"allow_host_api_keys"`
	CanDownloadOutput    bool     `json:"can_download_output"`
	CanDeleteOutput      bool     `json:"can_delete_output"`
	CanExportToHostDrive bool     `json:"can_export_to_host_drive"`
}

type colabOneWorkflowShareRecord struct {
	ID                  string                           `json:"id"`
	Label               string                           `json:"label"`
	Title               string                           `json:"title"`
	WorkflowIDs         []string                         `json:"workflow_ids"`
	TTLMode             string                           `json:"ttl_mode"`
	SingleUse           bool                             `json:"single_use"`
	NonceB64            string                           `json:"nonce"`
	CreatedAt           int64                            `json:"created_at"`
	ExpiresAt           int64                            `json:"expires_at"`
	RevokedAt           int64                            `json:"revoked_at,omitempty"`
	DeleteRequested     bool                             `json:"delete_requested,omitempty"`
	StopGPURequested    bool                             `json:"stop_gpu_requested,omitempty"`
	ConsumedAt          int64                            `json:"consumed_at,omitempty"`
	PolicyVersion       int                              `json:"policy_version,omitempty"`
	Paused              bool                             `json:"paused,omitempty"`
	AllowGPUUse         bool                             `json:"allow_gpu_use"`
	GPUMode             string                           `json:"gpu_mode,omitempty"`
	AllowGPUStart       bool                             `json:"allow_gpu_start"`
	CULimit             float64                          `json:"cu_limit"`
	CUUsed              float64                          `json:"cu_used"`
	QuotaVersion        uint64                           `json:"quota_version,omitempty"`
	AllowedGPUs         []string                         `json:"allowed_gpus,omitempty"`
	PreferredGPU        string                           `json:"preferred_gpu,omitempty"`
	IdleMinutes         int                              `json:"idle_minutes,omitempty"`
	ReleaseMode         string                           `json:"release_mode,omitempty"`
	AllowExternalAPI    bool                             `json:"allow_external_api"`
	AllowHostAPIKeys    bool                             `json:"allow_host_api_keys,omitempty"`
	AllowDownloadOutput bool                             `json:"allow_download_output"`
	AllowDeleteOutput   bool                             `json:"allow_delete_output"`
	AllowDriveExport    bool                             `json:"allow_drive_export"`
	BlockedIPs          []ColabOneWorkflowShareBlockedIP `json:"blocked_ips,omitempty"`
}

type colabOneShareOutputOwner struct {
	ShareID          string         `json:"share_id"`
	ShareLabel       string         `json:"share_label"`
	CreatedAt        int64          `json:"created_at"`
	WorkflowID       string         `json:"workflow_id,omitempty"`
	WorkflowName     string         `json:"workflow_name,omitempty"`
	Kind             string         `json:"kind,omitempty"`
	Filename         string         `json:"filename,omitempty"`
	Extension        string         `json:"extension,omitempty"`
	Mime             string         `json:"mime,omitempty"`
	Size             int64          `json:"size,omitempty"`
	TaskID           string         `json:"task_id,omitempty"`
	PromptID         string         `json:"prompt_id,omitempty"`
	IsInspect        bool           `json:"is_inspect,omitempty"`
	Storage          string         `json:"storage,omitempty"`
	GPUName          string         `json:"gpu_name,omitempty"`
	ProviderName     string         `json:"provider_name,omitempty"`
	Elapsed          float64        `json:"elapsed,omitempty"`
	DriveExported    bool           `json:"drive_exported,omitempty"`
	OutputSeq        int            `json:"output_seq,omitempty"`
	Engine           string         `json:"engine,omitempty"`
	EngineLabel      string         `json:"engine_label,omitempty"`
	ModelName        string         `json:"model_name,omitempty"`
	FashionModelID   string         `json:"fashion_model_id,omitempty"`
	FashionModelName string         `json:"fashion_model_name,omitempty"`
	HandRefiner      string         `json:"hand_refiner,omitempty"`
	HandRefinerLabel string         `json:"hand_refiner_label,omitempty"`
	HandGuard        string         `json:"hand_guard,omitempty"`
	RunConfig        map[string]any `json:"run_config,omitempty"`
}

type colabOneShareTrackedTask struct {
	TaskID               string   `json:"task_id"`
	ShareID              string   `json:"share_id"`
	WorkflowID           string   `json:"workflow_id,omitempty"`
	HostRuntimeID        string   `json:"host_runtime_id,omitempty"`
	LocalAPI             bool     `json:"local_api,omitempty"`
	SessionID            string   `json:"session_id,omitempty"`
	ClientIP             string   `json:"client_ip,omitempty"`
	StartedAt            int64    `json:"started_at"`
	FinishedAt           int64    `json:"finished_at,omitempty"`
	RemoteCreatedAt      float64  `json:"remote_created_at,omitempty"`
	RemoteFinishedAt     float64  `json:"remote_finished_at,omitempty"`
	FallbackClosed       bool     `json:"fallback_closed,omitempty"`
	PreExistingOutputIDs []string `json:"pre_existing_output_ids,omitempty"`
}

type colabOneShareInputOwner struct {
	shareID   string
	touchedAt time.Time
}

type colabOneWorkflowShareSession struct {
	sessionID           string
	shareID             string
	createdAt           time.Time
	lastSeen            time.Time
	expiresAt           time.Time
	cookieRefreshedAt   time.Time
	clientIP            string
	ipSource            string
	country             string
	userAgent           string
	deviceLabel         string
	lastAction          string
	lastActionAt        time.Time
	hasReportedPresence bool
	tabs                map[string]colabOneShareTabPresence
}

type colabOnePersistedShareSession struct {
	DigestHex    string `json:"d"`
	SessionID    string `json:"id,omitempty"`
	ShareID      string `json:"sid"`
	CreatedAt    int64  `json:"c"`
	LastSeen     int64  `json:"l"`
	ExpiresAt    int64  `json:"e"`
	ClientIP     string `json:"ip,omitempty"`
	IPSource     string `json:"ips,omitempty"`
	Country      string `json:"cc,omitempty"`
	UserAgent    string `json:"ua,omitempty"`
	LastAction   string `json:"la,omitempty"`
	LastActionAt int64  `json:"lat,omitempty"`
}

type colabOnePersistedShareSessionStore struct {
	Version  int                             `json:"v"`
	HMACFp   string                          `json:"h"`
	Sessions []colabOnePersistedShareSession `json:"s"`
}

type colabOneWorkflowSharesFile struct {
	Version           int                                 `json:"version"`
	Shares            []colabOneWorkflowShareRecord       `json:"shares"`
	OutputOwners      map[string]colabOneShareOutputOwner `json:"output_owners,omitempty"`
	TrackedTasks      map[string]colabOneShareTrackedTask `json:"tracked_tasks,omitempty"`
	GPUOwnerShareID   string                              `json:"gpu_owner_share_id,omitempty"`
	GPUOwnerRuntimeID string                              `json:"gpu_owner_runtime_id,omitempty"`
	GPUOwners         map[string]colabOneShareGPUOwner    `json:"gpu_owners,omitempty"`
	GPUStarts         map[string]colabOneShareGPUStart    `json:"gpu_starts,omitempty"`
	PendingCommands   []string                            `json:"pending_commands,omitempty"`
}

// --- Workflow Share Lifecycle & Persistence ---

func (w *ColabOneWebConsole) workflowSharesPath() string {
	dir := strings.TrimSpace(w.opts.ConfigDir)
	if dir == "" {
		return ""
	}
	return filepath.Join(dir, WorkflowSharesFilename)
}

func (w *ColabOneWebConsole) emitWorkflowSharesChange(state ColabOneWorkflowShareListState) {
	w.mu.RLock()
	closed := w.closed
	onChange := w.opts.OnWorkflowSharesChange
	w.mu.RUnlock()
	if closed || onChange == nil {
		return
	}
	onChange(state)
}

// LookupSharedTaskOrOutput reports whether taskID or any outputID belongs to a workflow share,
// returning the originating share ID and display label for host notifications.
func (w *ColabOneWebConsole) LookupSharedTaskOrOutput(taskID string, outputIDs []string) (string, string, bool) {
	if w == nil {
		return "", "", false
	}
	cleanTID := strings.TrimSpace(taskID)
	w.mu.RLock()
	defer w.mu.RUnlock()
	if w.closed {
		return "", "", false
	}
	resolveLabel := func(shareID, fallback string) string {
		if rec, ok := w.workflowShares[shareID]; ok {
			if lbl := strings.TrimSpace(rec.Label); lbl != "" {
				return lbl
			}
			if title := strings.TrimSpace(rec.Title); title != "" {
				return title
			}
		}
		return strings.TrimSpace(fallback)
	}
	if cleanTID != "" {
		if tt, ok := w.shareTasks[cleanTID]; ok && tt.ShareID != "" {
			return tt.ShareID, resolveLabel(tt.ShareID, ""), true
		}
	}
	for _, rawOID := range outputIDs {
		oid := strings.ToLower(strings.TrimSpace(rawOID))
		if oid == "" {
			continue
		}
		if owner, ok := w.shareOutputOwners[oid]; ok && owner.ShareID != "" {
			return owner.ShareID, resolveLabel(owner.ShareID, owner.ShareLabel), true
		}
	}
	if cleanTID != "" {
		for _, owner := range w.shareOutputOwners {
			if owner.ShareID != "" && strings.TrimSpace(owner.TaskID) == cleanTID {
				return owner.ShareID, resolveLabel(owner.ShareID, owner.ShareLabel), true
			}
		}
	}
	return "", "", false
}

// LookupShareLabel returns the human-readable label (or title) for a workflow share ID.
func (w *ColabOneWebConsole) LookupShareLabel(shareID string) string {
	if w == nil {
		return ""
	}
	sid := strings.TrimSpace(shareID)
	if sid == "" {
		return ""
	}
	w.mu.RLock()
	defer w.mu.RUnlock()
	if w.closed {
		return ""
	}
	rec, ok := w.workflowShares[sid]
	if !ok {
		return ""
	}
	if lbl := strings.TrimSpace(rec.Label); lbl != "" {
		return lbl
	}
	if title := strings.TrimSpace(rec.Title); title != "" {
		return title
	}
	return sid
}

func (w *ColabOneWebConsole) hasWorkflowShares() bool {
	w.mu.RLock()
	has := len(w.workflowShares) > 0
	w.mu.RUnlock()
	return has
}

func hashWorkflowShareHMACFingerprint(hmacKey []byte) string {
	if len(hmacKey) == 0 {
		return ""
	}
	h := sha256.New()
	h.Write([]byte("colabone:wf_share_session_bind:v1:"))
	h.Write(hmacKey)
	return hex.EncodeToString(h.Sum(nil))
}

func (w *ColabOneWebConsole) loadWorkflowShareHMACKey() {
	if w.opts.Vault == nil {
		return
	}
	var encoded string
	found, err := w.opts.Vault.GetJSON(VaultWorkflowShareHMACKey, &encoded)
	if err != nil || !found || strings.TrimSpace(encoded) == "" {
		return
	}
	raw, err := base64.RawURLEncoding.DecodeString(strings.TrimSpace(encoded))
	if err != nil || len(raw) != workflowShareHMACKeyBytes {
		return
	}
	w.mu.Lock()
	if !w.closed && len(w.shareHMACKey) == 0 {
		w.shareHMACKey = raw
	}
	w.mu.Unlock()
}

func (w *ColabOneWebConsole) ensureWorkflowShareHMACKeyOpLocked() ([]byte, error) {
	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return nil, errWebConsoleClosed
	}
	existing := append([]byte(nil), w.shareHMACKey...)
	w.mu.RUnlock()
	if len(existing) == workflowShareHMACKeyBytes {
		return existing, nil
	}

	w.sharePersistMu.Lock()
	defer w.sharePersistMu.Unlock()

	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return nil, errWebConsoleClosed
	}
	existing = append([]byte(nil), w.shareHMACKey...)
	w.mu.RUnlock()
	if len(existing) == workflowShareHMACKeyBytes {
		return existing, nil
	}

	if w.opts.Vault != nil {
		var encoded string
		found, err := w.opts.Vault.GetJSON(VaultWorkflowShareHMACKey, &encoded)
		if err != nil {
			return nil, fmt.Errorf("读取工作流分享签名密钥失败：%w", err)
		}
		if found && strings.TrimSpace(encoded) != "" {
			if raw, decErr := base64.RawURLEncoding.DecodeString(strings.TrimSpace(encoded)); decErr == nil && len(raw) == workflowShareHMACKeyBytes {
				w.mu.Lock()
				if w.closed {
					w.mu.Unlock()
					return nil, errWebConsoleClosed
				}
				w.shareHMACKey = append([]byte(nil), raw...)
				w.mu.Unlock()
				return raw, nil
			}
		}
	}

	key := make([]byte, workflowShareHMACKeyBytes)
	if _, err := rand.Read(key); err != nil {
		return nil, fmt.Errorf("生成工作流分享签名密钥失败：%w", err)
	}
	if w.opts.Vault != nil {
		encoded := base64.RawURLEncoding.EncodeToString(key)
		if err := w.opts.Vault.Set(VaultWorkflowShareHMACKey, encoded); err != nil {
			return nil, fmt.Errorf("保存工作流分享签名密钥失败：%w", err)
		}
	}
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return nil, errWebConsoleClosed
	}
	w.shareHMACKey = append([]byte(nil), key...)
	w.mu.Unlock()
	return key, nil
}

func (w *ColabOneWebConsole) loadWorkflowShares() {
	filePath := w.workflowSharesPath()
	if filePath == "" {
		return
	}
	raw, err := os.ReadFile(filePath)
	if err != nil {
		return
	}
	var loaded colabOneWorkflowSharesFile
	if err := json.Unmarshal(raw, &loaded); err != nil {
		return
	}
	if loaded.Version != 0 && loaded.Version != workflowShareFileVersion {
		return
	}

	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return
	}
	for _, rec := range loaded.Shares {
		nonceB64 := strings.TrimSpace(rec.NonceB64)
		nonceBytes, nonceErr := base64.RawURLEncoding.DecodeString(nonceB64)
		if !workflowShareIDRe.MatchString(rec.ID) || nonceErr != nil || len(nonceBytes) != workflowShareNonceBytes || base64.RawURLEncoding.EncodeToString(nonceBytes) != nonceB64 {
			continue
		}
		rec.NonceB64 = nonceB64
		if normIDs, ok := validateWorkflowShareIDs(rec.WorkflowIDs); ok {
			rec.WorkflowIDs = normIDs
		} else {
			continue
		}
		if normTTL, ok := normalizeWorkflowShareTTLMode(rec.TTLMode); ok {
			rec.TTLMode = normTTL
		} else {
			rec.TTLMode = WorkflowShareTTL24h
		}
		applyLegacyWorkflowShareMigration(&rec)
		rec.BlockedIPs = normalizeBlockedIPsList(rec.BlockedIPs)
		w.workflowShares[rec.ID] = rec
	}
	for outID, owner := range loaded.OutputOwners {
		if outputIDRe.MatchString(outID) && workflowShareIDRe.MatchString(owner.ShareID) {
			w.shareOutputOwners[outID] = owner
		}
	}
	for tid, tt := range loaded.TrackedTasks {
		if strings.TrimSpace(tid) != "" && workflowShareIDRe.MatchString(tt.ShareID) {
			if tt.TaskID == "" {
				tt.TaskID = tid
			}
			w.shareTasks[tid] = tt
		}
	}
	if workflowShareIDRe.MatchString(strings.TrimSpace(loaded.GPUOwnerShareID)) && strings.TrimSpace(loaded.GPUOwnerRuntimeID) != "" {
		if _, exists := w.workflowShares[strings.TrimSpace(loaded.GPUOwnerShareID)]; exists {
			w.gpuOwnerShareID = strings.TrimSpace(loaded.GPUOwnerShareID)
			w.gpuOwnerRuntimeID = strings.TrimSpace(loaded.GPUOwnerRuntimeID)
		}
	}
	w.ensureShareGPULifecycleLocked()
	for endpoint, owner := range loaded.GPUOwners {
		if _, exists := w.workflowShares[owner.ShareID]; exists && strings.TrimSpace(endpoint) != "" {
			w.shareGPUOwners[endpoint] = owner
		}
	}
	for token, start := range loaded.GPUStarts {
		if _, exists := w.workflowShares[start.ShareID]; exists && outputIDRe.MatchString(token) {
			// A previous process cannot still have an in-flight bridge request.
			start.Accepted = true
			start.AcceptedAt = 0
			w.shareGPUStarts[token] = start
			w.gpuStartToken, w.gpuStartShareID = token, start.ShareID
		}
	}
	for _, shareID := range loaded.PendingCommands {
		if _, exists := w.workflowShares[shareID]; exists {
			w.shareRecoveredCommands[shareID] = true
		}
	}
}

func (w *ColabOneWebConsole) persistWorkflowShares() error {
	w.sharePersistMu.Lock()
	defer w.sharePersistMu.Unlock()

	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return errWebConsoleClosed
	}
	filePath := w.workflowSharesPath()
	if filePath == "" {
		w.mu.RUnlock()
		return nil
	}
	shares := make([]colabOneWorkflowShareRecord, 0, len(w.workflowShares))
	for _, rec := range w.workflowShares {
		cp := rec
		cp.WorkflowIDs = append([]string(nil), rec.WorkflowIDs...)
		if len(rec.AllowedGPUs) > 0 {
			cp.AllowedGPUs = append([]string(nil), rec.AllowedGPUs...)
		}
		if len(rec.BlockedIPs) > 0 {
			cp.BlockedIPs = append([]ColabOneWorkflowShareBlockedIP(nil), rec.BlockedIPs...)
		}
		shares = append(shares, cp)
	}
	owners := make(map[string]colabOneShareOutputOwner, len(w.shareOutputOwners))
	for k, v := range w.shareOutputOwners {
		owners[k] = v
	}
	tasks := make(map[string]colabOneShareTrackedTask, len(w.shareTasks))
	for k, v := range w.shareTasks {
		cp := v
		if len(v.PreExistingOutputIDs) > 0 {
			cp.PreExistingOutputIDs = append([]string(nil), v.PreExistingOutputIDs...)
		}
		tasks[k] = cp
	}
	gpuOwnerShareID, gpuOwnerRuntimeID := w.gpuOwnerShareID, w.gpuOwnerRuntimeID
	gpuOwners := make(map[string]colabOneShareGPUOwner, len(w.shareGPUOwners))
	for endpoint, owner := range w.shareGPUOwners {
		gpuOwners[endpoint] = owner
	}
	gpuStarts := make(map[string]colabOneShareGPUStart, len(w.shareGPUStarts))
	for token, start := range w.shareGPUStarts {
		gpuStarts[token] = start
	}
	pendingCommands := make([]string, 0, len(w.shareCommandInflight)+len(w.shareRecoveredCommands))
	for shareID, count := range w.shareCommandInflight {
		if count > 0 {
			pendingCommands = append(pendingCommands, shareID)
		}
	}
	for shareID := range w.shareRecoveredCommands {
		if w.shareCommandInflight[shareID] == 0 {
			pendingCommands = append(pendingCommands, shareID)
		}
	}
	w.mu.RUnlock()

	sort.Slice(shares, func(i, j int) bool {
		if shares[i].CreatedAt != shares[j].CreatedAt {
			return shares[i].CreatedAt > shares[j].CreatedAt
		}
		return shares[i].ID < shares[j].ID
	})

	payload := colabOneWorkflowSharesFile{
		Version:           workflowShareFileVersion,
		Shares:            shares,
		OutputOwners:      owners,
		TrackedTasks:      tasks,
		GPUOwnerShareID:   gpuOwnerShareID,
		GPUOwnerRuntimeID: gpuOwnerRuntimeID,
		GPUOwners:         gpuOwners,
		GPUStarts:         gpuStarts,
		PendingCommands:   pendingCommands,
	}

	dir := filepath.Dir(filePath)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	data, err := json.MarshalIndent(payload, "", "  ")
	if err != nil {
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	data = append(data, '\n')

	tmpFile, err := os.CreateTemp(dir, ".workflow-shares-*.tmp")
	if err != nil {
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	tmpPath := tmpFile.Name()
	closed := false
	renamed := false
	defer func() {
		if !closed {
			_ = tmpFile.Close()
		}
		if !renamed {
			_ = os.Remove(tmpPath)
		}
	}()
	if _, err := tmpFile.Write(data); err != nil {
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	if err := tmpFile.Sync(); err != nil {
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	if err := tmpFile.Close(); err != nil {
		closed = true
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	closed = true
	if err := fsutil.RenameReplace(tmpPath, filePath); err != nil {
		return fmt.Errorf("保存工作流分享配置失败：%w", err)
	}
	renamed = true
	return nil
}

func (w *ColabOneWebConsole) loadPersistedWorkflowShareSessions() {
	if w.opts.Vault == nil {
		return
	}
	w.mu.RLock()
	hmacKey := append([]byte(nil), w.shareHMACKey...)
	closed := w.closed
	w.mu.RUnlock()
	if closed || len(hmacKey) != workflowShareHMACKeyBytes {
		return
	}

	var store colabOnePersistedShareSessionStore
	found, err := w.opts.Vault.GetJSON(VaultWorkflowShareSessionsKey, &store)
	if err != nil || !found {
		return
	}
	if store.Version != workflowShareSessionsVersion {
		return
	}
	expectedFp := hashWorkflowShareHMACFingerprint(hmacKey)
	if subtle.ConstantTimeCompare([]byte(store.HMACFp), []byte(expectedFp)) != 1 {
		return
	}

	now := w.now()
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return
	}
	for _, rec := range store.Sessions {
		if rec.ExpiresAt <= 0 {
			continue
		}
		expiresAt := time.Unix(rec.ExpiresAt, 0)
		if !now.Before(expiresAt) {
			continue
		}
		shareRec, exists := w.workflowShares[rec.ShareID]
		if !exists || shareRec.RevokedAt > 0 {
			continue
		}
		rawDigest, decErr := hex.DecodeString(strings.TrimSpace(rec.DigestHex))
		if decErr != nil || len(rawDigest) != 32 {
			continue
		}
		var digest [32]byte
		copy(digest[:], rawDigest)

		createdAt := now
		if rec.CreatedAt > 0 {
			createdAt = time.Unix(rec.CreatedAt, 0)
		}
		lastSeen := createdAt
		if rec.LastSeen > 0 {
			lastSeen = time.Unix(rec.LastSeen, 0)
		}
		if !w.ensureShareSessionCapacityLocked(rec.ShareID, now) {
			continue
		}
		sid := strings.TrimSpace(rec.SessionID)
		if sid == "" {
			sid = deriveFallbackShareSessionID(digest)
		}
		ua := sanitizeBoundedText(rec.UserAgent, maxWorkflowShareUserAgentRunes)
		var lastActAt time.Time
		if rec.LastActionAt > 0 {
			lastActAt = time.Unix(rec.LastActionAt, 0)
		}
		w.shareSessions[digest] = colabOneWorkflowShareSession{
			sessionID:         sid,
			shareID:           rec.ShareID,
			createdAt:         createdAt,
			lastSeen:          lastSeen,
			expiresAt:         expiresAt,
			cookieRefreshedAt: lastSeen,
			clientIP:          strings.TrimSpace(rec.ClientIP),
			ipSource:          strings.TrimSpace(rec.IPSource),
			country:           strings.ToUpper(strings.TrimSpace(rec.Country)),
			userAgent:         ua,
			deviceLabel:       parseUserAgentDeviceLabel(ua),
			lastAction:        sanitizeBoundedText(rec.LastAction, maxWorkflowShareAuditSummaryRunes),
			lastActionAt:      lastActAt,
		}
	}
}

func (w *ColabOneWebConsole) persistWorkflowShareSessions() {
	if w.opts.Vault == nil {
		return
	}
	w.sharePersistMu.Lock()
	defer w.sharePersistMu.Unlock()

	now := w.now()
	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return
	}
	hmacKey := append([]byte(nil), w.shareHMACKey...)
	entries := make([]colabOnePersistedShareSession, 0, len(w.shareSessions))
	for digest, s := range w.shareSessions {
		if !now.Before(s.expiresAt) {
			continue
		}
		shareRec, exists := w.workflowShares[s.shareID]
		if !exists || shareRec.RevokedAt > 0 {
			continue
		}
		lastActUnix := int64(0)
		if !s.lastActionAt.IsZero() {
			lastActUnix = s.lastActionAt.Unix()
		}
		entries = append(entries, colabOnePersistedShareSession{
			DigestHex:    hex.EncodeToString(digest[:]),
			SessionID:    s.sessionID,
			ShareID:      s.shareID,
			CreatedAt:    s.createdAt.Unix(),
			LastSeen:     s.lastSeen.Unix(),
			ExpiresAt:    s.expiresAt.Unix(),
			ClientIP:     s.clientIP,
			IPSource:     s.ipSource,
			Country:      s.country,
			UserAgent:    s.userAgent,
			LastAction:   s.lastAction,
			LastActionAt: lastActUnix,
		})
	}
	w.mu.RUnlock()

	if len(hmacKey) != workflowShareHMACKeyBytes || len(entries) == 0 {
		if err := w.opts.Vault.Delete(VaultWorkflowShareSessionsKey); err != nil {
			w.logActivity(fmt.Sprintf("清理工作流分享持久化会话失败：%s", err.Error()), "warn")
		}
		return
	}

	sort.Slice(entries, func(i, j int) bool {
		if entries[i].LastSeen != entries[j].LastSeen {
			return entries[i].LastSeen < entries[j].LastSeen
		}
		return entries[i].DigestHex < entries[j].DigestHex
	})

	store := colabOnePersistedShareSessionStore{
		Version:  workflowShareSessionsVersion,
		HMACFp:   hashWorkflowShareHMACFingerprint(hmacKey),
		Sessions: entries,
	}
	if err := w.opts.Vault.Set(VaultWorkflowShareSessionsKey, store); err != nil {
		w.logActivity(fmt.Sprintf("保存工作流分享持久化会话失败：%s", err.Error()), "warn")
	}
}

// --- Key Generation & Verification ---

func generateWorkflowShareID() (string, error) {
	buf := make([]byte, workflowShareIDLen)
	if _, err := rand.Read(buf); err != nil {
		return "", fmt.Errorf("生成分享链接编号失败：%w", err)
	}
	out := make([]byte, workflowShareIDLen)
	for i, b := range buf {
		out[i] = workflowShareCrockfordAlphabet[b&31]
	}
	return string(out), nil
}

func computeWorkflowShareKey(hmacKey []byte, shareID, nonceB64 string) string {
	mac := hmac.New(sha256.New, hmacKey)
	mac.Write([]byte(workflowShareHMACContext))
	mac.Write([]byte(shareID))
	mac.Write([]byte(":"))
	mac.Write([]byte(nonceB64))
	tag := mac.Sum(nil)[:workflowShareTagBytes]
	tagB64 := base64.RawURLEncoding.EncodeToString(tag)
	return workflowShareKeyPrefix + shareID + "." + nonceB64 + "." + tagB64
}

func extractWorkflowShareIDFromKey(rawKey string) (string, bool) {
	if !strings.HasPrefix(rawKey, workflowShareKeyPrefix) {
		return "", false
	}
	body := strings.TrimPrefix(rawKey, workflowShareKeyPrefix)
	dot := strings.IndexByte(body, '.')
	if dot <= 0 {
		return "", false
	}
	sid := body[:dot]
	if !workflowShareIDRe.MatchString(sid) {
		return "", false
	}
	return sid, true
}

func deriveGuestRuntimeID(hmacKey []byte, shareID, hostRuntimeID string) string {
	hostRuntimeID = strings.TrimSpace(hostRuntimeID)
	if hostRuntimeID == "" || len(hmacKey) == 0 {
		return ""
	}
	mac := hmac.New(sha256.New, hmacKey)
	mac.Write([]byte("colabone:wf_share_rt:v1:"))
	mac.Write([]byte(shareID))
	mac.Write([]byte(":"))
	mac.Write([]byte(hostRuntimeID))
	return hex.EncodeToString(mac.Sum(nil))[:16]
}

func computeWorkflowShareStatus(rec colabOneWorkflowShareRecord, now time.Time) string {
	if rec.RevokedAt > 0 {
		return "revoked"
	}
	if rec.SingleUse && rec.ConsumedAt > 0 {
		return "used"
	}
	if rec.ExpiresAt > 0 && !now.Before(time.Unix(rec.ExpiresAt, 0)) {
		return "expired"
	}
	if rec.Paused {
		return "paused"
	}
	return "active"
}

func (w *ColabOneWebConsole) verifyWorkflowShareKeyLocked(rawKey string, now time.Time) (string, string, bool) {
	if len(w.shareHMACKey) != workflowShareHMACKeyBytes {
		return "", workflowShareErrInvalid, false
	}
	if !strings.HasPrefix(rawKey, workflowShareKeyPrefix) {
		return "", workflowShareErrInvalid, false
	}
	body := strings.TrimPrefix(rawKey, workflowShareKeyPrefix)
	parts := strings.Split(body, ".")
	if len(parts) != 3 {
		return "", workflowShareErrInvalid, false
	}
	shareID, nonceB64, tagB64 := parts[0], parts[1], parts[2]
	if !workflowShareIDRe.MatchString(shareID) {
		return "", workflowShareErrInvalid, false
	}
	nonceBytes, err := base64.RawURLEncoding.DecodeString(nonceB64)
	if err != nil || len(nonceBytes) != workflowShareNonceBytes || base64.RawURLEncoding.EncodeToString(nonceBytes) != nonceB64 {
		return "", workflowShareErrInvalid, false
	}
	tagBytes, err := base64.RawURLEncoding.DecodeString(tagB64)
	if err != nil || len(tagBytes) != workflowShareTagBytes || base64.RawURLEncoding.EncodeToString(tagBytes) != tagB64 {
		return "", workflowShareErrInvalid, false
	}

	mac := hmac.New(sha256.New, w.shareHMACKey)
	mac.Write([]byte(workflowShareHMACContext))
	mac.Write([]byte(shareID))
	mac.Write([]byte(":"))
	mac.Write([]byte(nonceB64))
	expectedTag := mac.Sum(nil)[:workflowShareTagBytes]
	if subtle.ConstantTimeCompare(tagBytes, expectedTag) != 1 {
		return "", workflowShareErrInvalid, false
	}

	rec, exists := w.workflowShares[shareID]
	if !exists {
		return "", workflowShareErrInvalid, false
	}
	if subtle.ConstantTimeCompare([]byte(nonceB64), []byte(rec.NonceB64)) != 1 {
		return "", workflowShareErrInvalid, false
	}

	switch computeWorkflowShareStatus(rec, now) {
	case "revoked":
		return shareID, workflowShareErrRevoked, false
	case "used":
		return shareID, workflowShareErrUsed, false
	case "expired":
		return shareID, workflowShareErrExpired, false
	default:
		return shareID, "", true
	}
}

func normalizeWorkflowShareText(raw string, maxRunes int, fieldLabel string) (string, error) {
	if !utf8.ValidString(raw) {
		return "", fmt.Errorf("%s包含无效字符", fieldLabel)
	}
	trimmed := strings.TrimSpace(raw)
	if utf8.RuneCountInString(trimmed) > maxRunes {
		return "", fmt.Errorf("%s长度不能超过 %d 个字符", fieldLabel, maxRunes)
	}
	for _, r := range trimmed {
		if unicode.IsControl(r) {
			return "", fmt.Errorf("%s不能包含控制字符", fieldLabel)
		}
	}
	return trimmed, nil
}

func normalizeWorkflowShareTTLMode(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "", WorkflowShareTTL24h:
		return WorkflowShareTTL24h, true
	case WorkflowShareTTLOneTime:
		return WorkflowShareTTLOneTime, true
	case WorkflowShareTTL7d:
		return WorkflowShareTTL7d, true
	case WorkflowShareTTLForever:
		return WorkflowShareTTLForever, true
	default:
		return "", false
	}
}

func validateWorkflowShareIDs(ids []string) ([]string, bool) {
	if len(ids) == 0 {
		return nil, false
	}
	seen := make(map[string]struct{}, len(ids))
	out := make([]string, 0, len(ids))
	for _, raw := range ids {
		trimmed := strings.TrimSpace(raw)
		if !workflowShareWorkflowIDRe.MatchString(trimmed) {
			return nil, false
		}
		if _, dup := seen[trimmed]; dup {
			continue
		}
		seen[trimmed] = struct{}{}
		out = append(out, trimmed)
		if len(out) > maxWorkflowShareWorkflowIDs {
			return nil, false
		}
	}
	if len(out) == 0 {
		return nil, false
	}
	return out, true
}

func expandWorkflowShareIDs(entryIDs []string) []string {
	seen := make(map[string]struct{}, len(entryIDs)+2)
	out := make([]string, 0, len(entryIDs)+2)
	appendUnique := func(id string) {
		if _, dup := seen[id]; dup {
			return
		}
		seen[id] = struct{}{}
		out = append(out, id)
	}
	for _, id := range entryIDs {
		if id == BuiltinDigitalHumanGroupKey {
			for _, dhID := range builtinDigitalHumanIDs {
				appendUnique(dhID)
			}
			continue
		}
		appendUnique(id)
	}
	return out
}

func allowsDigitalHumanWorkflow(expandedIDs []string) bool {
	for _, id := range expandedIDs {
		for _, dhID := range builtinDigitalHumanIDs {
			if id == dhID {
				return true
			}
		}
	}
	return false
}

func (w *ColabOneWebConsole) preferredWorkflowShareLANBase(cfg ColabOneWebConsoleConfig) string {
	return w.preferredOutputShareLANBase(cfg)
}

func (w *ColabOneWebConsole) resolveWorkflowShareLANBase(r *http.Request, cfg ColabOneWebConsoleConfig) string {
	if cfg.PublicOrigin != "" || cfg.BindMode != BindModeLAN {
		return ""
	}
	if r != nil {
		if host, port, ok := parseRequestHost(r.Host); ok {
			if addr, err := netip.ParseAddr(host); err == nil {
				unmapped := addr.Unmap()
				if !unmapped.IsLoopback() && !unmapped.IsUnspecified() && w.isHostAllowed(unmapped.String()) {
					scheme := "http"
					isHTTPS := w.isHTTPSRequest(r)
					if isHTTPS {
						scheme = "https"
					}
					hasExplicitPort := port != ""
					normPort := normalizePortForScheme(scheme, port)
					hostPort := unmapped.String()
					if hasExplicitPort {
						if normPort != "" {
							hostPort = net.JoinHostPort(hostPort, normPort)
						} else if unmapped.Is6() {
							hostPort = "[" + hostPort + "]"
						}
					} else if !isHTTPS && cfg.Port > 0 && cfg.Port != 80 {
						hostPort = net.JoinHostPort(hostPort, strconv.Itoa(cfg.Port))
					} else if unmapped.Is6() {
						hostPort = "[" + hostPort + "]"
					}
					return scheme + "://" + hostPort
				}
			}
		}
	}
	return w.preferredWorkflowShareLANBase(cfg)
}

func (w *ColabOneWebConsole) buildWorkflowShareSummaryLocked(
	rec colabOneWorkflowShareRecord,
	now time.Time,
	sessionCounts map[string]int,
	outputCounts map[string]int,
	lanBase string,
) ColabOneWorkflowShareSummary {
	status := computeWorkflowShareStatus(rec, now)
	canCopy := (status == "active" || status == "paused") && len(w.shareHMACKey) == workflowShareHMACKeyBytes

	var shareURL, localURL string
	usesPublic := false
	if canCopy {
		key := computeWorkflowShareKey(w.shareHMACKey, rec.ID, rec.NonceB64)
		localURL = fmt.Sprintf("http://127.0.0.1:%d%s?k=%s", w.cfg.Port, WorkflowShareRoutePath, key)
		shareURL = localURL
		if w.cfg.PublicOrigin != "" {
			shareURL = fmt.Sprintf("%s%s?k=%s", w.cfg.PublicOrigin, WorkflowShareRoutePath, key)
			usesPublic = true
		} else if w.cfg.BindMode == BindModeLAN && lanBase != "" {
			shareURL = fmt.Sprintf("%s%s?k=%s", lanBase, WorkflowShareRoutePath, key)
		}
	}

	wfIDs := append([]string{}, rec.WorkflowIDs...)
	if wfIDs == nil {
		wfIDs = []string{}
	}
	allowedGPUs := append([]string{}, rec.AllowedGPUs...)
	if allowedGPUs == nil {
		allowedGPUs = []string{}
	}
	activeTaskCount := 0
	if w.shareActiveTaskCounts != nil {
		activeTaskCount = w.shareActiveTaskCounts[rec.ID]
	}
	ownsActiveGPU := w.shareHasGPULocked(rec.ID)

	onlineSessions := 0
	backgroundSessions := 0
	onlineIPSet := make(map[string]bool)
	if rec.RevokedAt == 0 {
		for _, s := range w.shareSessions {
			if s.shareID != rec.ID {
				continue
			}
			pres := resolveShareSessionPresence(s, now)
			if pres.Online {
				onlineSessions++
				if ip := strings.TrimSpace(s.clientIP); ip != "" {
					onlineIPSet[ip] = true
				}
			} else if pres.State == sharePresenceBackground {
				backgroundSessions++
			}
		}
	}

	return ColabOneWorkflowShareSummary{
		ID:                  rec.ID,
		Label:               rec.Label,
		Title:               rec.Title,
		WorkflowIDs:         wfIDs,
		TTLMode:             rec.TTLMode,
		SingleUse:           rec.SingleUse,
		Status:              status,
		CreatedAt:           rec.CreatedAt,
		ExpiresAt:           rec.ExpiresAt,
		RevokedAt:           rec.RevokedAt,
		DeleteRequested:     rec.DeleteRequested,
		ConsumedAt:          rec.ConsumedAt,
		ActiveSessions:      sessionCounts[rec.ID],
		OnlineSessions:      onlineSessions,
		OnlineUniqueIPs:     len(onlineIPSet),
		BackgroundSessions:  backgroundSessions,
		BlockedIPCount:      len(rec.BlockedIPs),
		OutputCount:         outputCounts[rec.ID],
		URL:                 shareURL,
		LocalURL:            localURL,
		UsesPublicHost:      usesPublic,
		CanCopyLink:         canCopy,
		Paused:              rec.Paused,
		AllowGPUUse:         rec.AllowGPUUse,
		GPUMode:             effectiveWorkflowShareGPUMode(rec),
		AllowGPUStart:       rec.AllowGPUUse && effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated,
		CULimit:             rec.CULimit,
		CUUsed:              roundShareCUDisplay(rec.CUUsed),
		CUExhausted:         isShareCUExhausted(rec),
		AllowedGPUs:         allowedGPUs,
		PreferredGPU:        rec.PreferredGPU,
		IdleMinutes:         normalizeWorkflowShareIdleMinutes(rec.IdleMinutes),
		ReleaseMode:         normalizeWorkflowShareReleaseMode(rec.ReleaseMode, rec.CULimit),
		AllowExternalAPI:    rec.AllowExternalAPI,
		AllowHostAPIKeys:    rec.AllowExternalAPI && rec.AllowHostAPIKeys,
		AllowDownloadOutput: rec.AllowDownloadOutput,
		AllowDeleteOutput:   rec.AllowDeleteOutput,
		AllowDriveExport:    rec.AllowDriveExport,
		ActiveTaskCount:     activeTaskCount,
		OwnsActiveGPU:       ownsActiveGPU,
	}
}

// --- Public Host Management API ---

// WorkflowSharesState returns the live summary list of all workflow shares and active guest sessions.
func (w *ColabOneWebConsole) WorkflowSharesState() ColabOneWorkflowShareListState {
	return w.workflowSharesStateForRequest(nil)
}

func (w *ColabOneWebConsole) workflowSharesStateForRequest(r *http.Request) ColabOneWorkflowShareListState {
	w.mu.RLock()
	cfgSnapshot := w.cfg
	w.mu.RUnlock()
	lanBase := w.resolveWorkflowShareLANBase(r, cfgSnapshot)

	now := w.now()
	w.mu.RLock()
	defer w.mu.RUnlock()
	effectiveLANBase := ""
	if w.cfg.PublicOrigin == "" && w.cfg.BindMode == BindModeLAN && w.cfg.Port == cfgSnapshot.Port {
		effectiveLANBase = lanBase
	}
	return w.buildWorkflowSharesStateLocked(effectiveLANBase, now)
}

func (w *ColabOneWebConsole) buildWorkflowSharesStateLocked(effectiveLANBase string, now time.Time) ColabOneWorkflowShareListState {
	sessionCounts := make(map[string]int)
	for _, s := range w.shareSessions {
		if !now.Before(s.expiresAt) {
			continue
		}
		if rec, ok := w.workflowShares[s.shareID]; ok && rec.RevokedAt == 0 {
			sessionCounts[s.shareID]++
		}
	}

	outputCounts := make(map[string]int)
	for _, owner := range w.shareOutputOwners {
		outputCounts[owner.ShareID]++
	}

	summaries := make([]ColabOneWorkflowShareSummary, 0, len(w.workflowShares))
	activeCount := 0
	totalActiveSessions := 0
	totalOnlineSessions := 0
	totalBackgroundSessions := 0
	globalOnlineIPs := make(map[string]bool)
	for _, s := range w.shareSessions {
		if !isShareSessionOnline(s, now) {
			continue
		}
		if rec, ok := w.workflowShares[s.shareID]; ok && rec.RevokedAt == 0 {
			if ip := strings.TrimSpace(s.clientIP); ip != "" {
				globalOnlineIPs[ip] = true
			}
		}
	}
	for _, rec := range w.workflowShares {
		summary := w.buildWorkflowShareSummaryLocked(rec, now, sessionCounts, outputCounts, effectiveLANBase)
		if summary.Status == "active" {
			activeCount++
		}
		totalActiveSessions += summary.ActiveSessions
		totalOnlineSessions += summary.OnlineSessions
		totalBackgroundSessions += summary.BackgroundSessions
		summaries = append(summaries, summary)
	}

	sort.Slice(summaries, func(i, j int) bool {
		if summaries[i].CreatedAt != summaries[j].CreatedAt {
			return summaries[i].CreatedAt > summaries[j].CreatedAt
		}
		return summaries[i].ID < summaries[j].ID
	})

	return ColabOneWorkflowShareListState{
		Shares:                  summaries,
		ActiveCount:             activeCount,
		TotalActiveSessions:     totalActiveSessions,
		TotalOnlineSessions:     totalOnlineSessions,
		TotalOnlineUniqueIPs:    len(globalOnlineIPs),
		TotalBackgroundSessions: totalBackgroundSessions,
		PresenceVersion:         w.sharePresenceVersion,
	}
}

// CreateWorkflowShare creates, signs, persists, and returns a new guest workflow share link.
func (w *ColabOneWebConsole) CreateWorkflowShare(
	req ColabOneWorkflowShareCreateRequest,
) (ColabOneWorkflowShareSummary, error) {
	return w.createWorkflowShareForRequest(req, nil)
}

func (w *ColabOneWebConsole) createWorkflowShareForRequest(
	req ColabOneWorkflowShareCreateRequest,
	r *http.Request,
) (ColabOneWorkflowShareSummary, error) {
	label, err := normalizeWorkflowShareText(req.Label, maxWorkflowShareLabelRunes, "分享备注")
	if err != nil {
		return ColabOneWorkflowShareSummary{}, err
	}
	title, err := normalizeWorkflowShareText(req.Title, maxWorkflowShareTitleRunes, "页面标题")
	if err != nil {
		return ColabOneWorkflowShareSummary{}, err
	}
	wfIDs, ok := validateWorkflowShareIDs(req.WorkflowIDs)
	if !ok {
		return ColabOneWorkflowShareSummary{}, errors.New("请至少选择一个有效的工作流（最多 64 项）")
	}
	ttlMode, ok := normalizeWorkflowShareTTLMode(req.TTLMode)
	if !ok {
		return ColabOneWorkflowShareSummary{}, errors.New("不支持的分享有效期设置")
	}

	allowGPUUse := true
	if req.AllowGPUUse != nil {
		allowGPUUse = *req.AllowGPUUse
	}
	gpuMode := defaultWorkflowShareGPUMode
	if strings.TrimSpace(req.GPUMode) != "" {
		var modeOK bool
		gpuMode, modeOK = normalizeWorkflowShareGPUMode(req.GPUMode)
		if !modeOK {
			return ColabOneWorkflowShareSummary{}, errors.New("不支持的 GPU 算力模式")
		}
	} else if req.AllowGPUStart != nil {
		if *req.AllowGPUStart {
			gpuMode = WorkflowShareGPUModeDedicated
		} else {
			gpuMode = WorkflowShareGPUModeShared
		}
	}
	allowGPUStart := allowGPUUse && gpuMode == WorkflowShareGPUModeDedicated
	cuLimit := defaultWorkflowShareCULimit
	if req.CULimit != nil {
		cuLimit, err = normalizeWorkflowShareCULimit(*req.CULimit)
		if err != nil {
			return ColabOneWorkflowShareSummary{}, err
		}
	}
	allowedGPUs, err := normalizeWorkflowShareAllowedGPUs(req.AllowedGPUs)
	if err != nil {
		return ColabOneWorkflowShareSummary{}, err
	}
	allowExternalAPI := true
	if req.AllowExternalAPI != nil {
		allowExternalAPI = *req.AllowExternalAPI
	}
	allowHostAPIKeys := false
	if req.AllowHostAPIKeys != nil {
		allowHostAPIKeys = allowExternalAPI && *req.AllowHostAPIKeys
	}
	allowDownloadOutput := true
	if req.AllowDownloadOutput != nil {
		allowDownloadOutput = *req.AllowDownloadOutput
	}
	allowDeleteOutput := true
	if req.AllowDeleteOutput != nil {
		allowDeleteOutput = *req.AllowDeleteOutput
	}
	allowDriveExport := true
	if req.AllowDriveExport != nil {
		allowDriveExport = *req.AllowDriveExport
	}

	w.workflowShareOpMu.Lock()
	w.mu.RLock()
	closed := w.closed
	existingCount := len(w.workflowShares)
	cfgSnapshot := w.cfg
	w.mu.RUnlock()
	if closed {
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, errWebConsoleClosed
	}
	if existingCount >= maxWorkflowShareRecords {
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, errors.New("工作流分享链接数量已达上限，请先删除旧记录")
	}

	if _, err := w.ensureWorkflowShareHMACKeyOpLocked(); err != nil {
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, err
	}

	lanBase := w.resolveWorkflowShareLANBase(r, cfgSnapshot)

	nonceRaw := make([]byte, workflowShareNonceBytes)
	if _, err := rand.Read(nonceRaw); err != nil {
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, fmt.Errorf("生成分享链接随机凭证失败：%w", err)
	}
	nonceB64 := base64.RawURLEncoding.EncodeToString(nonceRaw)

	var shareID string
	for attempts := 0; attempts < 8; attempts++ {
		cand, genErr := generateWorkflowShareID()
		if genErr != nil {
			w.workflowShareOpMu.Unlock()
			return ColabOneWorkflowShareSummary{}, genErr
		}
		w.mu.RLock()
		_, exists := w.workflowShares[cand]
		w.mu.RUnlock()
		if !exists {
			shareID = cand
			break
		}
	}
	if shareID == "" {
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, errors.New("无法分配唯一分享编号，请重试")
	}

	now := w.now()
	singleUse := ttlMode == WorkflowShareTTLOneTime
	var expiresAt int64
	switch ttlMode {
	case WorkflowShareTTLOneTime, WorkflowShareTTL24h:
		expiresAt = now.Add(24 * time.Hour).Unix()
	case WorkflowShareTTL7d:
		expiresAt = now.Add(7 * 24 * time.Hour).Unix()
	case WorkflowShareTTLForever:
		expiresAt = 0
	}

	rec := colabOneWorkflowShareRecord{
		ID:                  shareID,
		Label:               label,
		Title:               title,
		WorkflowIDs:         wfIDs,
		TTLMode:             ttlMode,
		SingleUse:           singleUse,
		NonceB64:            nonceB64,
		CreatedAt:           now.Unix(),
		ExpiresAt:           expiresAt,
		PolicyVersion:       workflowSharePolicyVersionCurrent,
		Paused:              false,
		AllowGPUUse:         allowGPUUse,
		GPUMode:             gpuMode,
		AllowGPUStart:       allowGPUStart,
		CULimit:             cuLimit,
		CUUsed:              0,
		QuotaVersion:        1,
		AllowedGPUs:         allowedGPUs,
		IdleMinutes:         defaultWorkflowShareIdleMinutes,
		ReleaseMode:         defaultWorkflowShareReleaseMode,
		AllowExternalAPI:    allowExternalAPI,
		AllowHostAPIKeys:    allowHostAPIKeys,
		AllowDownloadOutput: allowDownloadOutput,
		AllowDeleteOutput:   allowDeleteOutput,
		AllowDriveExport:    allowDriveExport,
	}

	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, errWebConsoleClosed
	}
	w.workflowShares[shareID] = rec
	effectiveLANBase := ""
	if w.cfg.PublicOrigin == "" && w.cfg.BindMode == BindModeLAN && w.cfg.Port == cfgSnapshot.Port {
		effectiveLANBase = lanBase
	}
	summary := w.buildWorkflowShareSummaryLocked(rec, now, map[string]int{}, map[string]int{}, effectiveLANBase)
	w.mu.Unlock()

	if err := w.persistWorkflowShares(); err != nil {
		w.mu.Lock()
		delete(w.workflowShares, shareID)
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareSummary{}, err
	}
	w.workflowShareOpMu.Unlock()

	w.logActivity(fmt.Sprintf("已创建工作流分享链接（%d 个工作流，有效期 %s）", len(wfIDs), ttlMode), "info")
	w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
		Actor:    "admin",
		Category: "governance",
		Action:   "admin.create",
		Outcome:  "ok",
		Summary:  fmt.Sprintf("管理员创建工作流分享（%d 个工作流，有效期 %s）", len(wfIDs), ttlMode),
	})
	w.emitWorkflowSharesChange(w.WorkflowSharesState())
	return summary, nil
}

// RevokeWorkflowShare manually revokes a share link and immediately invalidates all of its active guest sessions.
func (w *ColabOneWebConsole) RevokeWorkflowShare(shareID string) (ColabOneWorkflowShareListState, error) {
	return w.revokeWorkflowShareForRequest(shareID, nil)
}

func (w *ColabOneWebConsole) revokeWorkflowShareForRequest(shareID string, r *http.Request) (ColabOneWorkflowShareListState, error) {
	shareID = strings.TrimSpace(shareID)
	if !workflowShareIDRe.MatchString(shareID) {
		return w.workflowSharesStateForRequest(r), errors.New("分享编号无效")
	}

	w.workflowShareOpMu.Lock()
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return w.workflowSharesStateForRequest(r), errWebConsoleClosed
	}
	rec, exists := w.workflowShares[shareID]
	if !exists {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return w.workflowSharesStateForRequest(r), errors.New("未找到对应的工作流分享链接")
	}
	now := w.now()
	w.ensureShareGPULifecycleLocked()
	changed := false
	if rec.RevokedAt == 0 {
		rec.RevokedAt = now.Unix()
		changed = true
	}
	hasActiveResources := w.shareHasGPULocked(shareID)
	if !hasActiveResources {
		_, hasActiveResources = w.shareGPUStartLocked(shareID)
	}
	if !hasActiveResources && (w.shareActiveTaskCounts[shareID] > 0 || w.shareCommandInflight[shareID] > 0 || w.shareRecoveredCommands[shareID]) {
		hasActiveResources = true
	}
	if !hasActiveResources {
		for _, task := range w.shareTasks {
			if task.ShareID == shareID && task.FinishedAt == 0 {
				hasActiveResources = true
				break
			}
		}
	}
	if !hasActiveResources {
		for _, reqEntry := range w.shareFashionModelRequests {
			if reqEntry.ShareID == shareID {
				hasActiveResources = true
				break
			}
		}
	}
	if !hasActiveResources {
		for _, cmdEntry := range w.shareCommandContexts {
			if cmdEntry.shareID == shareID {
				hasActiveResources = true
				break
			}
		}
	}
	if hasActiveResources && !rec.StopGPURequested {
		rec.StopGPURequested = true
		changed = true
	}
	if changed {
		w.workflowShares[shareID] = rec
	}
	purgedSessions := w.purgeShareSessionsForShareLocked(shareID)
	w.mu.Unlock()

	if purgedSessions {
		w.persistWorkflowShareSessions()
	}
	if err := w.persistWorkflowShares(); err != nil {
		w.workflowShareOpMu.Unlock()
		desktopState := w.WorkflowSharesState()
		if changed || purgedSessions {
			w.emitWorkflowSharesChange(desktopState)
		}
		if r != nil {
			return w.workflowSharesStateForRequest(r), err
		}
		return desktopState, err
	}
	w.workflowShareOpMu.Unlock()

	w.cancelShareCommandRequests(shareID, true)
	w.cancelShareFashionModelRequests(shareID, true)
	if hasActiveResources && w.opts.CallBridge != nil {
		stopCtx, cancelStop := context.WithTimeout(context.Background(), 30*time.Second)
		_, _, _ = w.stopShareActiveResources(stopCtx, shareID, true, false, true, "分享已撤销，正在停止关联任务与释放 GPU 实例")
		cancelStop()
	}

	w.logActivity(fmt.Sprintf("已撤销工作流分享链接 %s 并注销关联访客会话", shareID), "info")
	w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
		Actor:    "admin",
		Category: "governance",
		Action:   "admin.revoke",
		Outcome:  "ok",
		Summary:  "管理员撤销分享链接并注销所有访客会话",
	})
	desktopState := w.WorkflowSharesState()
	w.emitWorkflowSharesChange(desktopState)
	if r != nil {
		return w.workflowSharesStateForRequest(r), nil
	}
	return desktopState, nil
}

// DeleteWorkflowShare permanently removes a workflow share entry and immediately invalidates all of its active guest sessions.
func (w *ColabOneWebConsole) DeleteWorkflowShare(shareID string) (ColabOneWorkflowShareListState, error) {
	return w.deleteWorkflowShareForRequest(shareID, nil)
}

func (w *ColabOneWebConsole) deleteWorkflowShareForRequest(shareID string, r *http.Request) (ColabOneWorkflowShareListState, error) {
	shareID = strings.TrimSpace(shareID)
	if !workflowShareIDRe.MatchString(shareID) {
		return w.workflowSharesStateForRequest(r), errors.New("分享编号无效")
	}
	w.workflowShareOpMu.Lock()
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return w.workflowSharesStateForRequest(r), errWebConsoleClosed
	}
	rec, exists := w.workflowShares[shareID]
	if !exists {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return w.workflowSharesStateForRequest(r), errors.New("未找到对应的工作流分享链接")
	}
	w.ensureShareGPULifecycleLocked()
	rec.DeleteRequested = true
	if rec.RevokedAt == 0 {
		rec.RevokedAt = w.now().Unix()
	}
	w.workflowShares[shareID] = rec
	purged := w.purgeShareSessionsForShareLocked(shareID)
	w.mu.Unlock()
	if purged {
		w.persistWorkflowShareSessions()
	}
	err := w.persistWorkflowShares()
	w.workflowShareOpMu.Unlock()
	if err != nil {
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
		return w.workflowSharesStateForRequest(r), err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	_, _, stopErr := w.stopShareActiveResources(ctx, shareID, true, false, true, "分享已删除，正在释放对应 GPU 实例")
	cancel()
	finished, finishErr := w.finalizeDeletedWorkflowShare(shareID)
	w.emitWorkflowSharesChange(w.WorkflowSharesState())
	if finishErr != nil {
		return w.workflowSharesStateForRequest(r), finishErr
	}
	if !finished {
		if stopErr != nil {
			return w.workflowSharesStateForRequest(r), stopErr
		}
		return w.workflowSharesStateForRequest(r), errors.New("分享已撤销，正在停止关联任务与 GPU；确认停止后将自动删除记录")
	}
	return w.workflowSharesStateForRequest(r), nil
}
func (w *ColabOneWebConsole) purgeShareSessionsForShareLocked(shareID string) bool {
	removed := false
	for digest, s := range w.shareSessions {
		if s.shareID == shareID {
			delete(w.shareSessions, digest)
			removed = true
		}
	}
	return removed
}

// --- Guest Session, Cookie, and Rate-Limiting Helpers ---

func (w *ColabOneWebConsole) setWorkflowShareCookie(rw http.ResponseWriter, r *http.Request, token string, now time.Time) {
	http.SetCookie(rw, &http.Cookie{
		Name:     WorkflowShareCookieName,
		Value:    token,
		Path:     "/",
		Expires:  now.Add(SessionTTL),
		MaxAge:   int(SessionTTL.Seconds()),
		HttpOnly: true,
		SameSite: http.SameSiteLaxMode,
		Secure:   w.isHTTPSRequest(r),
	})
}

func (w *ColabOneWebConsole) ensureShareSessionCapacityLocked(shareID string, now time.Time) bool {
	w.pruneExpiredShareSessionsLocked(now)
	for countShareSessionsForShareLocked(w.shareSessions, shareID) >= maxWorkflowShareSessionsPerShare {
		if !evictOldestShareSessionForShareLocked(w.shareSessions, shareID) {
			break
		}
	}
	if len(w.shareSessions) >= maxWorkflowShareSessions {
		// Never let one share evict another share's sessions; only rotate within the same share.
		if !evictOldestShareSessionForShareLocked(w.shareSessions, shareID) {
			return false
		}
	}
	return len(w.shareSessions) < maxWorkflowShareSessions
}

func (w *ColabOneWebConsole) storeWorkflowShareSessionLocked(rawToken, shareID string, now time.Time) bool {
	_, ok := w.storeWorkflowShareSessionForRequestLocked(rawToken, shareID, colabOneClientIPInfo{}, "", now)
	return ok
}

func (w *ColabOneWebConsole) storeWorkflowShareSessionForRequestLocked(
	rawToken, shareID string,
	ipInfo colabOneClientIPInfo,
	userAgent string,
	now time.Time,
) (string, bool) {
	if !w.ensureShareSessionCapacityLocked(shareID, now) {
		return "", false
	}
	digest := sha256.Sum256([]byte(rawToken))
	sid := generateShareSessionID(digest)
	cleanUA := sanitizeBoundedText(userAgent, maxWorkflowShareUserAgentRunes)
	w.shareSessions[digest] = colabOneWorkflowShareSession{
		sessionID:         sid,
		shareID:           shareID,
		createdAt:         now,
		lastSeen:          now,
		expiresAt:         now.Add(SessionTTL),
		cookieRefreshedAt: now,
		clientIP:          strings.TrimSpace(ipInfo.IP),
		ipSource:          strings.TrimSpace(ipInfo.Source),
		country:           strings.TrimSpace(ipInfo.Country),
		userAgent:         cleanUA,
		deviceLabel:       parseUserAgentDeviceLabel(cleanUA),
	}
	return sid, true
}

func (w *ColabOneWebConsole) pruneExpiredShareSessionsLocked(now time.Time) {
	for k, s := range w.shareSessions {
		if !now.Before(s.expiresAt) {
			delete(w.shareSessions, k)
		}
	}
}

func countShareSessionsForShareLocked(sessions map[[32]byte]colabOneWorkflowShareSession, shareID string) int {
	n := 0
	for _, s := range sessions {
		if s.shareID == shareID {
			n++
		}
	}
	return n
}

func evictOldestShareSessionForShareLocked(sessions map[[32]byte]colabOneWorkflowShareSession, shareID string) bool {
	var oldestKey [32]byte
	var oldest colabOneWorkflowShareSession
	first := true
	for k, s := range sessions {
		if s.shareID != shareID {
			continue
		}
		if first || s.lastSeen.Before(oldest.lastSeen) || (s.lastSeen.Equal(oldest.lastSeen) && s.createdAt.Before(oldest.createdAt)) {
			oldestKey = k
			oldest = s
			first = false
		}
	}
	if first {
		return false
	}
	delete(sessions, oldestKey)
	return true
}

func (w *ColabOneWebConsole) authenticateShareRequest(rw http.ResponseWriter, r *http.Request) (string, bool) {
	shareID, _, _, _, ok := w.authenticateShareRequestDetailed(rw, r)
	return shareID, ok
}

func (w *ColabOneWebConsole) authenticateShareRequestWithDigest(rw http.ResponseWriter, r *http.Request) (string, [32]byte, bool) {
	shareID, _, digest, _, ok := w.authenticateShareRequestDetailed(rw, r)
	return shareID, digest, ok
}

func (w *ColabOneWebConsole) authenticateShareRequestDetailed(
	rw http.ResponseWriter,
	r *http.Request,
) (string, string, [32]byte, bool, bool) {
	var zeroDigest [32]byte
	c, err := r.Cookie(WorkflowShareCookieName)
	if err != nil || c.Value == "" {
		return "", "", zeroDigest, false, false
	}
	digest := sha256.Sum256([]byte(c.Value))
	now := w.now()
	ipInfo := w.resolveClientIPInfo(r)
	cleanUA := sanitizeBoundedText(r.UserAgent(), maxWorkflowShareUserAgentRunes)
	device := parseUserAgentDeviceLabel(cleanUA)

	w.mu.Lock()
	s, ok := w.shareSessions[digest]
	if !ok {
		w.mu.Unlock()
		return "", "", zeroDigest, false, false
	}
	rec, exists := w.workflowShares[s.shareID]
	if !now.Before(s.expiresAt) || !exists || rec.RevokedAt > 0 {
		delete(w.shareSessions, digest)
		w.mu.Unlock()
		w.persistWorkflowShareSessions()
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
		return "", "", zeroDigest, false, false
	}
	if s.sessionID == "" {
		s.sessionID = deriveFallbackShareSessionID(digest)
	}
	if isShareIPBlockedLocked(rec, ipInfo.IP) {
		blockedShareID := s.shareID
		blockedSessionID := s.sessionID
		delete(w.shareSessions, digest)
		w.mu.Unlock()
		w.persistWorkflowShareSessions()
		w.appendThrottledBlockedIPAuditLog(
			blockedShareID,
			ipInfo,
			device,
			blockedSessionID,
			"share.denied",
			"已拉黑 IP 尝试访问被拒绝",
			"当前 IP 在该分享的黑名单中，会话已自动失效",
		)
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
		return "", "", zeroDigest, true, false
	}
	wasOnline := isShareSessionOnline(s, now)
	hasReportedPresence := s.hasReportedPresence
	prevIP := s.clientIP
	s.lastSeen = now
	s.expiresAt = now.Add(SessionTTL)
	if ipInfo.IP != "" && ipInfo.IP != "unknown" {
		s.clientIP = ipInfo.IP
		s.ipSource = ipInfo.Source
		if ipInfo.Country != "" {
			s.country = ipInfo.Country
		} else if prevIP != ipInfo.IP {
			s.country = ""
		}
	}
	if cleanUA != "" {
		s.userAgent = cleanUA
		s.deviceLabel = device
	}
	needsRefresh := rw != nil && now.Sub(s.cookieRefreshedAt) >= sessionRenewalInterval
	if needsRefresh {
		s.cookieRefreshedAt = now
	}
	w.shareSessions[digest] = s
	shareID := s.shareID
	sessionID := s.sessionID
	ipChanged := prevIP != "" && prevIP != s.clientIP
	w.mu.Unlock()

	if needsRefresh {
		w.setWorkflowShareCookie(rw, r, c.Value, now)
		w.persistWorkflowShareSessions()
	} else if ipChanged {
		w.persistWorkflowShareSessions()
	}
	if !wasOnline && !hasReportedPresence && (r == nil || r.URL == nil || r.URL.Path != "/api/share/presence") {
		w.maybeEmitSharePresenceChange()
	}
	return shareID, sessionID, digest, false, true
}

func (w *ColabOneWebConsole) checkShareRateLimitLocked(ip string, now time.Time) int {
	cutoff := now.Add(-workflowShareRateLimitWindow)
	maxSecs := 0

	w.globalShareKeyFailures = pruneTimestamps(w.globalShareKeyFailures, cutoff)
	if len(w.globalShareKeyFailures) >= workflowShareRateLimitMaxGlobal {
		wait := w.globalShareKeyFailures[0].Add(workflowShareRateLimitWindow).Sub(now)
		secs := int(math.Ceil(wait.Seconds()))
		if secs < 1 {
			secs = 1
		}
		if secs > maxSecs {
			maxSecs = secs
		}
	}

	times := pruneTimestamps(w.shareKeyFailures[ip], cutoff)
	if len(times) == 0 {
		delete(w.shareKeyFailures, ip)
	} else {
		w.shareKeyFailures[ip] = times
		if len(times) >= workflowShareRateLimitMaxPerIP {
			wait := times[0].Add(workflowShareRateLimitWindow).Sub(now)
			secs := int(math.Ceil(wait.Seconds()))
			if secs < 1 {
				secs = 1
			}
			if secs > maxSecs {
				maxSecs = secs
			}
		}
	}
	return maxSecs
}

func (w *ColabOneWebConsole) recordShareKeyFailureLocked(ip string, now time.Time) {
	cutoff := now.Add(-workflowShareRateLimitWindow)
	w.globalShareKeyFailures = append(pruneTimestamps(w.globalShareKeyFailures, cutoff), now)
	times := pruneTimestamps(w.shareKeyFailures[ip], cutoff)
	times = append(times, now)
	if len(w.shareKeyFailures) >= maxRateLimitIPs {
		for k, v := range w.shareKeyFailures {
			pruned := pruneTimestamps(v, cutoff)
			if len(pruned) == 0 {
				delete(w.shareKeyFailures, k)
			} else {
				w.shareKeyFailures[k] = pruned
			}
		}
		if len(w.shareKeyFailures) >= maxRateLimitIPs {
			var oldestIP string
			var oldestTime time.Time
			first := true
			for k, v := range w.shareKeyFailures {
				last := v[len(v)-1]
				if first || last.Before(oldestTime) {
					oldestIP = k
					oldestTime = last
					first = false
				}
			}
			if !first {
				delete(w.shareKeyFailures, oldestIP)
			}
		}
	}
	w.shareKeyFailures[ip] = times
}

func (w *ColabOneWebConsole) validateSameOriginShareRequest(r *http.Request) bool {
	return w.validateSameOriginWithClientHeader(r, WorkflowShareClientHeaderValue)
}

// --- Ownership Tracking Helpers ---

func (w *ColabOneWebConsole) recordShareInput(shareID, inputID string) {
	if !workflowShareIDRe.MatchString(shareID) || !outputIDRe.MatchString(inputID) {
		return
	}
	now := w.now()
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return
	}
	evictOldestInputLocked := func(filterShareID string) bool {
		var oldestID string
		var oldestTime time.Time
		first := true
		for k, v := range w.shareInputs {
			if filterShareID != "" && v.shareID != filterShareID {
				continue
			}
			if first || v.touchedAt.Before(oldestTime) || (v.touchedAt.Equal(oldestTime) && k < oldestID) {
				oldestID = k
				oldestTime = v.touchedAt
				first = false
			}
		}
		if first {
			return false
		}
		delete(w.shareInputs, oldestID)
		return true
	}

	existing, exists := w.shareInputs[inputID]
	if !exists || existing.shareID != shareID {
		perShareCount := 0
		for _, v := range w.shareInputs {
			if v.shareID == shareID {
				perShareCount++
			}
		}
		for perShareCount >= maxWorkflowShareInputsPerShare {
			if !evictOldestInputLocked(shareID) {
				break
			}
			perShareCount--
		}
		for !exists && len(w.shareInputs) >= maxWorkflowShareInputsTracked {
			if !evictOldestInputLocked(shareID) {
				if !evictOldestInputLocked("") {
					break
				}
			}
		}
	}
	w.shareInputs[inputID] = colabOneShareInputOwner{
		shareID:   shareID,
		touchedAt: now,
	}
}

func (w *ColabOneWebConsole) ownsInputForShare(shareID, inputID string) bool {
	if !outputIDRe.MatchString(inputID) {
		return false
	}
	now := w.now()
	w.mu.Lock()
	defer w.mu.Unlock()
	owner, ok := w.shareInputs[inputID]
	if !ok || owner.shareID != shareID {
		return false
	}
	owner.touchedAt = now
	w.shareInputs[inputID] = owner
	return true
}

func (w *ColabOneWebConsole) recordSharePreview(shareID, previewID string) {
	previewID = strings.TrimSpace(previewID)
	if !workflowShareIDRe.MatchString(shareID) || previewID == "" || len(previewID) > 128 {
		return
	}
	now := w.now()
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.closed {
		return
	}
	if w.sharePreviewOwners == nil {
		w.sharePreviewOwners = make(map[string]map[string]time.Time)
	}
	bucket := w.sharePreviewOwners[shareID]
	if bucket == nil {
		bucket = make(map[string]time.Time)
		w.sharePreviewOwners[shareID] = bucket
	}
	if _, exists := bucket[previewID]; !exists && len(bucket) >= maxWorkflowSharePreviewsPerShare {
		var oldestID string
		var oldestTime time.Time
		first := true
		for pid, ts := range bucket {
			if first || ts.Before(oldestTime) || (ts.Equal(oldestTime) && pid < oldestID) {
				oldestID = pid
				oldestTime = ts
				first = false
			}
		}
		if !first {
			delete(bucket, oldestID)
		}
	}
	bucket[previewID] = now
}

func (w *ColabOneWebConsole) ownsPreviewForShare(shareID, previewID string) bool {
	previewID = strings.TrimSpace(previewID)
	if !workflowShareIDRe.MatchString(shareID) || previewID == "" {
		return false
	}
	now := w.now()
	w.mu.Lock()
	defer w.mu.Unlock()
	bucket := w.sharePreviewOwners[shareID]
	if bucket == nil {
		return false
	}
	if _, ok := bucket[previewID]; !ok {
		return false
	}
	bucket[previewID] = now
	return true
}

func (w *ColabOneWebConsole) pruneShareTasksCapLocked(now time.Time) {
	for tid, tt := range w.shareTasks {
		if tt.FinishedAt > 0 && now.Sub(time.Unix(tt.FinishedAt, 0)) > workflowShareTaskRetention {
			delete(w.shareTasks, tid)
		}
	}
	for len(w.shareTasks) >= maxWorkflowShareTasksTracked {
		var evictID string
		var evictTask colabOneShareTrackedTask
		foundFinished := false
		for tid, tt := range w.shareTasks {
			if tt.FinishedAt <= 0 {
				continue
			}
			if !foundFinished || tt.FinishedAt < evictTask.FinishedAt ||
				(tt.FinishedAt == evictTask.FinishedAt && tt.StartedAt < evictTask.StartedAt) ||
				(tt.FinishedAt == evictTask.FinishedAt && tt.StartedAt == evictTask.StartedAt && tid < evictID) {
				evictID = tid
				evictTask = tt
				foundFinished = true
			}
		}
		if foundFinished {
			delete(w.shareTasks, evictID)
			continue
		}
		first := true
		for tid, tt := range w.shareTasks {
			if first || tt.StartedAt < evictTask.StartedAt || (tt.StartedAt == evictTask.StartedAt && tid < evictID) {
				evictID = tid
				evictTask = tt
				first = false
			}
		}
		if first {
			break
		}
		delete(w.shareTasks, evictID)
	}
}

func (w *ColabOneWebConsole) recordShareTask(
	shareID, taskID, workflowID, hostRuntimeID string,
	preExisting []string,
	remoteCreatedAt float64,
	fallbackClosed bool,
) {
	w.recordShareTaskWithOptions(shareID, taskID, workflowID, hostRuntimeID, preExisting, remoteCreatedAt, fallbackClosed, false)
}

func (w *ColabOneWebConsole) recordShareTaskWithOptions(
	shareID, taskID, workflowID, hostRuntimeID string,
	preExisting []string,
	remoteCreatedAt float64,
	fallbackClosed bool,
	localAPI bool,
) {
	taskID = strings.TrimSpace(taskID)
	if taskID == "" || !workflowShareIDRe.MatchString(shareID) {
		return
	}
	wfID := strings.TrimSpace(workflowID)
	now := w.now()
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	if wfID != "" && !localAPI {
		// Starting a newer workflow run closes fallback on any older finished guest workflow task.
		for tid, tt := range w.shareTasks {
			if tid != taskID && tt.WorkflowID != "" && tt.FinishedAt > 0 && !tt.FallbackClosed {
				tt.FallbackClosed = true
				w.shareTasks[tid] = tt
			}
		}
	}
	if _, exists := w.shareTasks[taskID]; !exists {
		w.pruneShareTasksCapLocked(now)
	}
	w.shareTasks[taskID] = colabOneShareTrackedTask{
		TaskID:               taskID,
		ShareID:              shareID,
		WorkflowID:           wfID,
		HostRuntimeID:        strings.TrimSpace(hostRuntimeID),
		LocalAPI:             localAPI,
		StartedAt:            now.Unix(),
		RemoteCreatedAt:      remoteCreatedAt,
		FallbackClosed:       fallbackClosed,
		PreExistingOutputIDs: append([]string(nil), preExisting...),
	}
	w.mu.Unlock()
	_ = w.persistWorkflowShares()
}

// NotifyHostWorkflowRunStarting closes legacy fallback attribution on already-finished guest
// workflow tasks before a host comfyui.run executes, closing the race window where a fast
// host run produces an output before NotifyHostWorkflowRunStarted is invoked.
func (w *ColabOneWebConsole) NotifyHostWorkflowRunStarting() {
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	changed := false
	for tid, tt := range w.shareTasks {
		if tt.WorkflowID != "" && tt.FinishedAt > 0 && !tt.FallbackClosed {
			tt.FallbackClosed = true
			w.shareTasks[tid] = tt
			changed = true
		}
	}
	w.mu.Unlock()
	if changed {
		_ = w.persistWorkflowShares()
	}
}

// NotifyHostWorkflowRunStarted closes legacy fallback output attribution on prior guest
// workflow tasks so a subsequent host workflow run on an un-upgraded remote server (without
// explicit output task_id) can never be mis-attributed to a guest share.
func (w *ColabOneWebConsole) NotifyHostWorkflowRunStarted() {
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	changed := false
	for tid, tt := range w.shareTasks {
		if tt.WorkflowID != "" && !tt.FallbackClosed {
			tt.FallbackClosed = true
			w.shareTasks[tid] = tt
			changed = true
		}
	}
	w.mu.Unlock()
	if changed {
		_ = w.persistWorkflowShares()
	}
}

func (w *ColabOneWebConsole) ownsTaskForShare(shareID, taskID string) bool {
	w.mu.RLock()
	tt, ok := w.shareTasks[taskID]
	w.mu.RUnlock()
	return ok && tt.ShareID == shareID
}

func (w *ColabOneWebConsole) ownsOutputForShare(shareID, outputID string) bool {
	w.mu.RLock()
	owner, ok := w.shareOutputOwners[outputID]
	w.mu.RUnlock()
	return ok && owner.ShareID == shareID
}

func synthesizeStoppedShareSnapshot(base map[string]any) map[string]any {
	out := map[string]any{}
	for _, key := range []string{"account", "settings", "workflows", "tts_engines", "operation", "setup", "drive_outputs_status"} {
		if base != nil {
			if val, exists := base[key]; exists {
				out[key] = val
			}
		}
	}
	localTasks := make([]any, 0)
	if base != nil {
		if baseRT := shareAsMap(base["runtime"]); baseRT != nil {
			for _, rawTask := range shareAsSlice(baseRT["tasks"]) {
				if tm := shareAsMap(rawTask); tm != nil && shareAsBool(tm["local_api"]) {
					localTasks = append(localTasks, tm)
				}
			}
		}
	}
	rt := map[string]any{"state": "stopped"}
	if len(localTasks) > 0 {
		rt["tasks"] = localTasks
	}
	out["runtime"] = rt

	localOutputs := make([]any, 0)
	if base != nil {
		for _, rawOut := range shareAsSlice(base["comfy_outputs"]) {
			if om := shareAsMap(rawOut); om != nil && strings.EqualFold(strings.TrimSpace(shareAsString(om["storage"])), "local_api") {
				localOutputs = append(localOutputs, om)
			}
		}
	}
	out["comfy_outputs"] = localOutputs
	return out
}

func (w *ColabOneWebConsole) shareDedicatedOwnedEndpoint(shareID string) string {
	w.mu.RLock()
	defer w.mu.RUnlock()
	if endpoints := w.shareOwnedEndpointsLocked(shareID); len(endpoints) > 0 {
		return endpoints[0]
	}
	if w.gpuOwnerShareID == shareID && strings.TrimSpace(w.gpuOwnerRuntimeID) != "" {
		return strings.TrimSpace(w.gpuOwnerRuntimeID)
	}
	return ""
}

func attachShareEndpoint(payload map[string]any, endpoint string) {
	if payload == nil || strings.TrimSpace(endpoint) == "" {
		return
	}
	payload["_share_endpoint"] = strings.TrimSpace(endpoint)
}

// fetchShareRuntimeSnapshot resolves the isolated runtime snapshot for one share:
//   - dedicated mode: queries ONLY this share's own dedicated GPU endpoint (or returns
//     a stopped runtime when this share owns no GPU), never leaking host or other-share GPUs.
//   - shared mode: queries the host's active runtime while defensively hiding any runtime
//     owned by a workflow share.
func (w *ColabOneWebConsole) fetchShareRuntimeSnapshot(
	ctx context.Context,
	shareID string,
	rec colabOneWorkflowShareRecord,
) (map[string]any, string, error) {
	if w.opts.CallBridge == nil {
		return nil, "", errors.New("控制器桥接未初始化")
	}
	gpuMode := effectiveWorkflowShareGPUMode(rec)
	if gpuMode == WorkflowShareGPUModeDedicated {
		ownedEP := w.shareDedicatedOwnedEndpoint(shareID)
		raw, err := w.opts.CallBridge(ctx, "share.runtime.snapshot", map[string]any{
			"_share_endpoint": ownedEP,
		})
		if err == nil {
			var parsed map[string]any
			if json.Unmarshal([]byte(raw), &parsed) == nil && parsed != nil {
				if rt := shareAsMap(parsed["runtime"]); rt != nil {
					rtID := strings.TrimSpace(shareAsString(rt["id"]))
					if ownedEP == "" || (rtID != "" && rtID != ownedEP) {
						return synthesizeStoppedShareSnapshot(parsed), ownedEP, nil
					}
					return parsed, ownedEP, nil
				}
			}
		} else if errors.Is(err, context.DeadlineExceeded) {
			return nil, ownedEP, err
		}
		// Fallback for lightweight test stubs that only implement "snapshot".
		fallbackRaw, fallbackErr := w.opts.CallBridge(ctx, "snapshot", nil)
		if fallbackErr != nil {
			return nil, ownedEP, fallbackErr
		}
		var fallbackSnap map[string]any
		if json.Unmarshal([]byte(fallbackRaw), &fallbackSnap) != nil || fallbackSnap == nil {
			return nil, ownedEP, errors.New("宿主机快照格式无效")
		}
		rt := shareAsMap(fallbackSnap["runtime"])
		rtID := strings.TrimSpace(shareAsString(rt["id"]))
		if ownedEP != "" && rtID == ownedEP {
			return fallbackSnap, ownedEP, nil
		}
		return synthesizeStoppedShareSnapshot(fallbackSnap), ownedEP, nil
	}

	raw, err := w.opts.CallBridge(ctx, "snapshot", nil)
	if err != nil {
		return nil, "", err
	}
	var snap map[string]any
	if json.Unmarshal([]byte(raw), &snap) != nil || snap == nil {
		return nil, "", errors.New("宿主机快照格式无效")
	}
	rt := shareAsMap(snap["runtime"])
	rtID := strings.TrimSpace(shareAsString(rt["id"]))
	if rtID != "" {
		w.mu.RLock()
		isShareOwned := w.isAnyShareOwnedGPULocked(rtID)
		w.mu.RUnlock()
		if isShareOwned {
			return synthesizeStoppedShareSnapshot(snap), "", nil
		}
	}
	return snap, "", nil
}

func (w *ColabOneWebConsole) requireShareLiveOutput(ctx context.Context, shareID, outID string) (int, string) {
	if !outputIDRe.MatchString(outID) {
		return http.StatusBadRequest, "输出文件 ID 无效"
	}
	if !w.ownsOutputForShare(shareID, outID) {
		return http.StatusForbidden, "无权访问该作品文件"
	}
	if w.opts.CallBridge == nil {
		return http.StatusServiceUnavailable, "控制器桥接未初始化"
	}
	w.mu.RLock()
	rec, exists := w.workflowShares[shareID]
	w.mu.RUnlock()
	if !exists || rec.RevokedAt > 0 {
		return http.StatusUnauthorized, "分享会话已失效"
	}
	snap, _, err := w.fetchShareRuntimeSnapshot(ctx, shareID, rec)
	if err != nil {
		if errors.Is(err, context.DeadlineExceeded) {
			return http.StatusGatewayTimeout, sanitizeGuestBridgeError(err.Error())
		}
		return http.StatusBadRequest, "当前算力服务暂未就绪，暂不可访问该作品文件"
	}
	if snap == nil {
		return http.StatusBadRequest, "当前算力服务暂未就绪，暂不可访问该作品文件"
	}
	runtimeReady := strings.TrimSpace(shareAsString(shareAsMap(snap["runtime"])["state"])) == "ready"
	for _, rawOut := range shareAsSlice(snap["comfy_outputs"]) {
		om := shareAsMap(rawOut)
		if om == nil || strings.TrimSpace(shareAsString(om["id"])) != outID {
			continue
		}
		storage := strings.ToLower(strings.TrimSpace(shareAsString(om["storage"])))
		if storage == "drive" {
			return http.StatusForbidden, "该作品已归档至宿主云盘，分享模式下不可访问"
		}
		if storage == "local_api" {
			return 0, ""
		}
		if !runtimeReady {
			return http.StatusBadRequest, "当前算力服务暂未就绪，暂不可访问该作品文件"
		}
		return 0, ""
	}
	if !runtimeReady {
		return http.StatusBadRequest, "当前算力服务暂未就绪，暂不可访问该作品文件"
	}
	return http.StatusNotFound, "作品文件不存在或已清理"
}

// ForgetOutputOwnership removes an output ownership record when the output is deleted.
func (w *ColabOneWebConsole) ForgetOutputOwnership(id string) {
	id = strings.TrimSpace(id)
	if id == "" {
		return
	}
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return
	}
	_, exists := w.shareOutputOwners[id]
	if exists {
		delete(w.shareOutputOwners, id)
	}
	w.mu.Unlock()

	if exists {
		_ = w.persistWorkflowShares()
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
	}
}

// EnrichHostSnapshotJSON reconciles guest output attribution and stamps share_id/share_label onto host outputs.
func (w *ColabOneWebConsole) EnrichHostSnapshotJSON(raw string) string {
	return w.ReconcileAndEnrichHostSnapshotJSON(raw)
}

// ReconcileAndEnrichHostSnapshotJSON reconciles guest-submitted tasks against host comfy_outputs
// (supporting both explicit task_id and fallback attribution for older remote servers) and stamps
// share_id and share_label onto attributed outputs in the host snapshot JSON.
func (w *ColabOneWebConsole) ReconcileAndEnrichHostSnapshotJSON(raw string) string {
	if strings.TrimSpace(raw) == "" {
		return raw
	}
	w.mu.RLock()
	hasWork := len(w.shareTasks) > 0 || len(w.shareOutputOwners) > 0
	w.mu.RUnlock()
	if !hasWork {
		return raw
	}

	var snap map[string]any
	if err := json.Unmarshal([]byte(raw), &snap); err != nil || snap == nil {
		return raw
	}

	if !w.reconcileShareOutputsMap(snap, true) {
		return raw
	}

	encoded, err := encodeJSONNoEscape(snap)
	if err != nil {
		return raw
	}
	return string(encoded)
}

func (w *ColabOneWebConsole) reconcileShareOutputsMap(snap map[string]any, stampHostFields bool) bool {
	if snap == nil {
		return false
	}
	w.mu.RLock()
	hasWork := len(w.shareTasks) > 0 || len(w.shareOutputOwners) > 0
	w.mu.RUnlock()
	if !hasWork {
		return false
	}

	now := w.now()
	nowUnix := now.Unix()

	hostRuntime := shareAsMap(snap["runtime"])
	hostState := strings.TrimSpace(shareAsString(hostRuntime["state"]))
	currentHostRuntimeID := strings.TrimSpace(shareAsString(hostRuntime["id"]))

	liveTasksByID := make(map[string]map[string]any)
	if hostRuntime != nil {
		for _, rawTask := range shareAsSlice(hostRuntime["tasks"]) {
			if tm := shareAsMap(rawTask); tm != nil {
				if tid := strings.TrimSpace(shareAsString(tm["id"])); tid != "" {
					liveTasksByID[tid] = tm
				}
			}
		}
	}

	rawOutputs := shareAsSlice(snap["comfy_outputs"])

	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		return false
	}

	ownersChanged := false
	tasksChanged := false
	snapshotModified := false

	// 1. Update tracked task remote timestamps & completion state from runtime.tasks.
	for tid, tt := range w.shareTasks {
		if tm, found := liveTasksByID[tid]; found {
			updated := false
			if tt.HostRuntimeID == "" && hostState == "ready" && currentHostRuntimeID != "" {
				tt.HostRuntimeID = currentHostRuntimeID
				updated = true
			}
			if tt.RemoteCreatedAt == 0 {
				if rc := shareAsFloat64(tm["created_at"]); rc > 0 {
					tt.RemoteCreatedAt = rc
					updated = true
				}
			}
			state := strings.ToLower(strings.TrimSpace(shareAsString(tm["state"])))
			if state == "running" || state == "queued" {
				if tt.FinishedAt != 0 || tt.RemoteFinishedAt != 0 {
					tt.FinishedAt = 0
					tt.RemoteFinishedAt = 0
					updated = true
				}
			} else if state != "" {
				if tt.FinishedAt == 0 {
					remoteFin := shareAsFloat64(tm["finished_at"])
					if remoteFin > 0 {
						tt.RemoteFinishedAt = remoteFin
					}
					tt.FinishedAt = nowUnix
					updated = true
				} else if tt.RemoteFinishedAt == 0 {
					if remoteFin := shareAsFloat64(tm["finished_at"]); remoteFin > 0 {
						tt.RemoteFinishedAt = remoteFin
						updated = true
					}
				}
				if state == "failed" || state == "error" || state == "cancelled" || state == "canceled" {
					if !tt.FallbackClosed {
						tt.FallbackClosed = true
						updated = true
					}
				}
			}
			if updated {
				w.shareTasks[tid] = tt
				tasksChanged = true
			}
		} else if tt.FinishedAt == 0 && (hostState == "ready" || tt.LocalAPI) {
			if !tt.LocalAPI && tt.HostRuntimeID != "" && currentHostRuntimeID != "" && tt.HostRuntimeID != currentHostRuntimeID {
				tt.FinishedAt = nowUnix
				tt.FallbackClosed = true
				w.shareTasks[tid] = tt
				tasksChanged = true
			} else if (tt.LocalAPI || tt.HostRuntimeID == "" || tt.HostRuntimeID == currentHostRuntimeID) && nowUnix-tt.StartedAt > 30 {
				tt.FinishedAt = nowUnix
				w.shareTasks[tid] = tt
				tasksChanged = true
			}
		}
	}

	// 1b. Close fallback attribution on older guest workflow tasks whenever ANY newer
	// comfyui_run task (host OR another guest share) starts so legacy remotes without
	// explicit output task_id cannot mis-attribute outputs across runs.
	for tid, tm := range liveTasksByID {
		if strings.TrimSpace(shareAsString(tm["kind"])) != "comfyui_run" {
			continue
		}
		ftState := strings.ToLower(strings.TrimSpace(shareAsString(tm["state"])))
		if ftState == "queued" {
			continue
		}
		otherTT, isShareTask := w.shareTasks[tid]
		ftCreated := shareAsFloat64(tm["created_at"])
		ftRunning := ftState == "running"
		for stid, tt := range w.shareTasks {
			if stid == tid || tt.WorkflowID == "" || tt.FallbackClosed {
				continue
			}
			shouldClose := false
			if !isShareTask {
				shouldClose = (tt.FinishedAt > 0 && ftRunning) ||
					(tt.RemoteCreatedAt > 0 && ftCreated > tt.RemoteCreatedAt) ||
					(tt.RemoteFinishedAt > 0 && ftCreated >= tt.RemoteFinishedAt-1)
			} else if tt.FinishedAt > 0 {
				shouldClose = ftRunning ||
					(tt.RemoteCreatedAt > 0 && ftCreated > tt.RemoteCreatedAt) ||
					(tt.RemoteFinishedAt > 0 && ftCreated >= tt.RemoteFinishedAt-1) ||
					otherTT.StartedAt >= tt.FinishedAt
			}
			if shouldClose {
				tt.FallbackClosed = true
				w.shareTasks[stid] = tt
				tasksChanged = true
			}
		}
	}

	resolveShareLabelLocked := func(shareID, fallback string) string {
		if rec, ok := w.workflowShares[shareID]; ok {
			if rec.Label != "" {
				return rec.Label
			}
		}
		return fallback
	}

	// 2. Attribute outputs and optionally stamp share_id / share_label onto host snapshot maps.
	for _, rawOut := range rawOutputs {
		outMap := shareAsMap(rawOut)
		if outMap == nil {
			continue
		}
		outID := strings.TrimSpace(shareAsString(outMap["id"]))
		if !outputIDRe.MatchString(outID) {
			continue
		}

		if owner, owned := w.shareOutputOwners[outID]; owned {
			if populateShareOutputOwnerMeta(&owner, outMap) {
				w.shareOutputOwners[outID] = owner
				ownersChanged = true
			}
			if stampHostFields {
				label := resolveShareLabelLocked(owner.ShareID, owner.ShareLabel)
				outMap["share_id"] = owner.ShareID
				outMap["share_label"] = label
				snapshotModified = true
			}
			if shareAsBool(outMap["replaces_source_output"]) {
				srcID := strings.ToLower(strings.TrimSpace(shareAsString(outMap["refined_from_output_id"])))
				if srcID != "" && srcID != outID {
					if _, srcOwned := w.shareOutputOwners[srcID]; srcOwned && len(w.adminOutputShareIDsForOutputLocked(srcID, now)) == 0 {
						delete(w.shareOutputOwners, srcID)
						ownersChanged = true
					}
				}
			}
			continue
		}
		if srcID := strings.ToLower(strings.TrimSpace(shareAsString(outMap["refined_from_output_id"]))); srcID != "" && srcID != outID {
			if srcOwner, srcOwned := w.shareOutputOwners[srcID]; srcOwned && srcOwner.ShareID != "" {
				outCreated := shareAsFloat64(outMap["created_at"])
				createdInt := int64(outCreated)
				if createdInt <= 0 {
					createdInt = srcOwner.CreatedAt
				}
				if createdInt <= 0 {
					createdInt = nowUnix
				}
				label := resolveShareLabelLocked(srcOwner.ShareID, srcOwner.ShareLabel)
				resolvedTID := strings.TrimSpace(shareAsString(outMap["task_id"]))
				if resolvedTID == "" {
					resolvedTID = srcOwner.TaskID
				}
				newOwner := colabOneShareOutputOwner{
					ShareID:    srcOwner.ShareID,
					ShareLabel: label,
					CreatedAt:  createdInt,
					TaskID:     resolvedTID,
				}
				populateShareOutputOwnerMeta(&newOwner, outMap)
				w.shareOutputOwners[outID] = newOwner
				if shareAsBool(outMap["replaces_source_output"]) && len(w.adminOutputShareIDsForOutputLocked(srcID, now)) == 0 {
					delete(w.shareOutputOwners, srcID)
				}
				ownersChanged = true
				if stampHostFields {
					outMap["share_id"] = srcOwner.ShareID
					outMap["share_label"] = label
					snapshotModified = true
				}
				continue
			}
		}
		if strings.EqualFold(strings.TrimSpace(shareAsString(outMap["storage"])), "drive") {
			continue
		}

		outTaskID := strings.TrimSpace(shareAsString(outMap["task_id"]))
		outCreated := shareAsFloat64(outMap["created_at"])
		createdInt := int64(outCreated)
		if createdInt <= 0 {
			createdInt = nowUnix
		}

		var matchedTask *colabOneShareTrackedTask
		if outTaskID != "" {
			if tt, ok := w.shareTasks[outTaskID]; ok {
				cp := tt
				matchedTask = &cp
			}
		} else if hostState == "ready" && !runtimeExplicitlySupportsCapability(hostRuntime, "comfyui_workflow_queue") {
			// Fallback attribution for un-upgraded remote instances that omit task_id on comfy_outputs.
			// Uses same-clock remote timestamps, requires matching HostRuntimeID, never matches
			// storage="drive", queued tasks, or tasks lacking RemoteCreatedAt, and prefers strict interval bracketing.
			outWfID := strings.TrimSpace(shareAsString(outMap["workflow_id"]))
			if outWfID != "" {
				var best *colabOneShareTrackedTask
				for tid, tt := range w.shareTasks {
					if tt.WorkflowID == "" || tt.WorkflowID != outWfID || tt.FallbackClosed {
						continue
					}
					if liveTM, hasLive := liveTasksByID[tid]; hasLive &&
						strings.EqualFold(strings.TrimSpace(shareAsString(liveTM["state"])), "queued") {
						continue
					}
					if tt.HostRuntimeID != "" && tt.HostRuntimeID != currentHostRuntimeID {
						continue
					}
					if tt.RemoteCreatedAt <= 0 {
						continue
					}
					if stringSliceContains(tt.PreExistingOutputIDs, outID) {
						continue
					}
					if outCreated > 0 && outCreated < tt.RemoteCreatedAt-5 {
						continue
					}
					if tt.RemoteFinishedAt > 0 && outCreated > 0 && outCreated > tt.RemoteFinishedAt+10 {
						continue
					}
					if best == nil || isBetterShareFallbackCandidate(tt, *best, outCreated) {
						cp := tt
						best = &cp
					}
				}
				matchedTask = best
			}
		}

		if matchedTask != nil {
			for len(w.shareOutputOwners) >= maxWorkflowShareOutputsTracked {
				var oldestID string
				var oldestCreated int64
				first := true
				for k, v := range w.shareOutputOwners {
					if first || v.CreatedAt < oldestCreated || (v.CreatedAt == oldestCreated && k < oldestID) {
						oldestID = k
						oldestCreated = v.CreatedAt
						first = false
					}
				}
				if first {
					break
				}
				delete(w.shareOutputOwners, oldestID)
			}
			label := resolveShareLabelLocked(matchedTask.ShareID, "")
			newOwner := colabOneShareOutputOwner{
				ShareID:    matchedTask.ShareID,
				ShareLabel: label,
				CreatedAt:  createdInt,
				TaskID:     strings.TrimSpace(matchedTask.TaskID),
			}
			populateShareOutputOwnerMeta(&newOwner, outMap)
			w.shareOutputOwners[outID] = newOwner
			ownersChanged = true
			if stampHostFields {
				outMap["share_id"] = matchedTask.ShareID
				outMap["share_label"] = label
				snapshotModified = true
			}
		}
	}

	// 3. Prune tracked tasks finished longer than workflowShareTaskRetention ago.
	for tid, tt := range w.shareTasks {
		if tt.FinishedAt > 0 && now.Sub(time.Unix(tt.FinishedAt, 0)) > workflowShareTaskRetention {
			delete(w.shareTasks, tid)
			tasksChanged = true
		}
	}
	w.mu.Unlock()

	if ownersChanged || tasksChanged {
		_ = w.persistWorkflowShares()
	}
	if ownersChanged {
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
	}

	return snapshotModified
}

func isBetterShareFallbackCandidate(cand, best colabOneShareTrackedTask, outCreated float64) bool {
	candBracketed := outCreated > 0 && cand.RemoteCreatedAt > 0 && cand.RemoteFinishedAt > 0 &&
		outCreated >= cand.RemoteCreatedAt-5 && outCreated <= cand.RemoteFinishedAt+10
	bestBracketed := outCreated > 0 && best.RemoteCreatedAt > 0 && best.RemoteFinishedAt > 0 &&
		outCreated >= best.RemoteCreatedAt-5 && outCreated <= best.RemoteFinishedAt+10
	if candBracketed != bestBracketed {
		return candBracketed
	}
	if candBracketed {
		candExact := outCreated >= cand.RemoteCreatedAt && outCreated <= cand.RemoteFinishedAt
		bestExact := outCreated >= best.RemoteCreatedAt && outCreated <= best.RemoteFinishedAt
		if candExact != bestExact {
			return candExact
		}
		candDist := math.Abs(outCreated - cand.RemoteFinishedAt)
		bestDist := math.Abs(outCreated - best.RemoteFinishedAt)
		if candDist != bestDist {
			return candDist < bestDist
		}
	}
	if cand.StartedAt != best.StartedAt {
		return cand.StartedAt > best.StartedAt
	}
	return cand.TaskID < best.TaskID
}

// --- HTTP Handlers for Workflow Share Routes ---

func isCrossSiteSubresourceRequest(r *http.Request) bool {
	if !strings.EqualFold(strings.TrimSpace(r.Header.Get("Sec-Fetch-Site")), "cross-site") {
		return false
	}
	dest := strings.ToLower(strings.TrimSpace(r.Header.Get("Sec-Fetch-Dest")))
	if dest != "" && dest != "document" {
		return true
	}
	mode := strings.ToLower(strings.TrimSpace(r.Header.Get("Sec-Fetch-Mode")))
	if mode != "" && mode != "navigate" {
		return true
	}
	return false
}

func computeWorkflowShareSwitchSignature(
	hmacKey []byte,
	sessionDigest [32]byte,
	currentShareID, targetShareID, targetNonceB64, tokenNonceB64 string,
	expUnix int64,
) []byte {
	mac := hmac.New(sha256.New, hmacKey)
	mac.Write([]byte(workflowShareSwitchHMACContext))
	mac.Write([]byte(hex.EncodeToString(sessionDigest[:])))
	mac.Write([]byte(":"))
	mac.Write([]byte(currentShareID))
	mac.Write([]byte(":"))
	mac.Write([]byte(targetShareID))
	mac.Write([]byte(":"))
	mac.Write([]byte(targetNonceB64))
	mac.Write([]byte(":"))
	mac.Write([]byte(tokenNonceB64))
	mac.Write([]byte(":"))
	mac.Write([]byte(strconv.FormatInt(expUnix, 10)))
	return mac.Sum(nil)
}

func generateWorkflowShareSwitchToken(
	hmacKey []byte,
	sessionDigest [32]byte,
	currentShareID, targetShareID, targetNonceB64 string,
	now time.Time,
) (string, error) {
	if len(hmacKey) != workflowShareHMACKeyBytes {
		return "", errors.New("missing share hmac key")
	}
	nonceRaw := make([]byte, 16)
	if _, err := rand.Read(nonceRaw); err != nil {
		return "", err
	}
	tokenNonceB64 := base64.RawURLEncoding.EncodeToString(nonceRaw)
	expUnix := now.Add(workflowShareSwitchTokenTTL).Unix()
	sig := computeWorkflowShareSwitchSignature(hmacKey, sessionDigest, currentShareID, targetShareID, targetNonceB64, tokenNonceB64, expUnix)
	sigB64 := base64.RawURLEncoding.EncodeToString(sig)
	return targetShareID + "." + tokenNonceB64 + "." + strconv.FormatInt(expUnix, 10) + "." + sigB64, nil
}

func (w *ColabOneWebConsole) verifyWorkflowShareSwitchTokenLocked(
	rawToken string,
	sessionDigest [32]byte,
	currentShareID string,
	now time.Time,
) (string, string, bool) {
	if len(w.shareHMACKey) != workflowShareHMACKeyBytes {
		return "", workflowShareErrInvalid, false
	}
	parts := strings.Split(strings.TrimSpace(rawToken), ".")
	if len(parts) != 4 {
		return "", workflowShareErrInvalid, false
	}
	targetShareID, tokenNonceB64, expStr, sigB64 := parts[0], parts[1], parts[2], parts[3]
	if !workflowShareIDRe.MatchString(targetShareID) {
		return "", workflowShareErrInvalid, false
	}
	nonceBytes, err := base64.RawURLEncoding.DecodeString(tokenNonceB64)
	if err != nil || len(nonceBytes) != 16 || base64.RawURLEncoding.EncodeToString(nonceBytes) != tokenNonceB64 {
		return "", workflowShareErrInvalid, false
	}
	expUnix, err := strconv.ParseInt(expStr, 10, 64)
	if err != nil || expUnix <= 0 {
		return "", workflowShareErrInvalid, false
	}
	sigBytes, err := base64.RawURLEncoding.DecodeString(sigB64)
	if err != nil || len(sigBytes) != sha256.Size || base64.RawURLEncoding.EncodeToString(sigBytes) != sigB64 {
		return "", workflowShareErrInvalid, false
	}
	rec, exists := w.workflowShares[targetShareID]
	if !exists {
		return "", workflowShareErrInvalid, false
	}
	expectedSig := computeWorkflowShareSwitchSignature(w.shareHMACKey, sessionDigest, currentShareID, targetShareID, rec.NonceB64, tokenNonceB64, expUnix)
	if subtle.ConstantTimeCompare(sigBytes, expectedSig) != 1 {
		return "", workflowShareErrInvalid, false
	}
	if now.Unix() > expUnix {
		return targetShareID, workflowShareErrExpired, false
	}
	switch computeWorkflowShareStatus(rec, now) {
	case "revoked":
		return targetShareID, workflowShareErrRevoked, false
	case "used":
		return targetShareID, workflowShareErrUsed, false
	case "expired":
		return targetShareID, workflowShareErrExpired, false
	default:
		return targetShareID, "", true
	}
}

func (w *ColabOneWebConsole) handleWorkflowShareErrorPage(rw http.ResponseWriter, r *http.Request, status int, reason string) {
	nonce, err := generateBase64Token(16)
	if err != nil {
		nonce = "colabone"
	}
	locale := w.resolveGuestLocale(r)
	htmlDoc := renderColabOneWorkflowShareErrorPage(locale, reason, nonce)

	csp := fmt.Sprintf(
		"default-src 'none'; style-src 'nonce-%s'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'",
		nonce,
	)
	rw.Header().Set("Content-Type", "text/html; charset=utf-8")
	rw.Header().Set("Cache-Control", "no-store")
	rw.Header().Set("X-Robots-Tag", "noindex, nofollow")
	rw.Header().Set("Content-Security-Policy", csp)
	rw.WriteHeader(status)
	if r.Method != http.MethodHead {
		_, _ = io.WriteString(rw, htmlDoc)
	}
}

func (w *ColabOneWebConsole) handleWorkflowShareSwitchPage(
	rw http.ResponseWriter,
	r *http.Request,
	currentTitle, targetTitle, switchToken string,
) {
	nonce, err := generateBase64Token(16)
	if err != nil {
		nonce = "colabone"
	}
	locale := w.resolveGuestLocale(r)
	htmlDoc := renderColabOneWorkflowShareSwitchPage(locale, currentTitle, targetTitle, switchToken, nonce)

	csp := fmt.Sprintf(
		"default-src 'none'; style-src 'nonce-%s'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
		nonce,
	)
	rw.Header().Set("Content-Type", "text/html; charset=utf-8")
	rw.Header().Set("Cache-Control", "no-store")
	rw.Header().Set("X-Robots-Tag", "noindex, nofollow")
	rw.Header().Set("Content-Security-Policy", csp)
	rw.WriteHeader(http.StatusOK)
	if r.Method != http.MethodHead {
		_, _ = io.WriteString(rw, htmlDoc)
	}
}

func (w *ColabOneWebConsole) handleWorkflowShareEntry(rw http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		writeMethodNotAllowed(rw, "GET, HEAD")
		return
	}

	rw.Header().Set("Referrer-Policy", "no-referrer")

	rawKey := strings.TrimSpace(r.URL.Query().Get("k"))

	// Block non-document / subresource cross-site share key activation (e.g. <img>, fetch, script).
	if rawKey != "" && isCrossSiteSubresourceRequest(r) {
		w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrInvalid)
		return
	}

	// Messaging link-preview crawlers, browser prefetchers, and HEAD probes with a key
	// must never consume single-use keys or mint sessions.
	if isLinkPreviewRequest(r) || (r.Method == http.MethodHead && rawKey != "") {
		rw.Header().Set("Content-Type", "text/html; charset=utf-8")
		rw.Header().Set("Cache-Control", "no-store")
		rw.Header().Set("X-Robots-Tag", "noindex, nofollow")
		rw.WriteHeader(http.StatusOK)
		if r.Method != http.MethodHead {
			_, _ = io.WriteString(rw, `<!doctype html><html><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow"><title>ColabOne</title></head><body>ColabOne Workflow Share</body></html>`)
		}
		return
	}

	// Check active share cookie without mutating response headers first so switching shares
	// or rendering the confirmation interstitial never emits duplicate Set-Cookie headers.
	currentShareID, _, currentDigest, currentBlocked, hasCurrentSession := w.authenticateShareRequestDetailed(nil, r)
	now := w.now()
	if currentBlocked && rawKey == "" {
		w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrBlocked)
		return
	}

	// Case 1 & Case 2: Browser already holds a valid guest workflow share session.
	if hasCurrentSession {
		if rawKey != "" {
			// If the URL key carries the same share ID the browser is already signed into,
			// skip verification and rate limiting completely (re-visiting an expired/used own link).
			if candidateID, ok := extractWorkflowShareIDFromKey(rawKey); ok && candidateID == currentShareID {
				_, _ = w.authenticateShareRequest(rw, r)
				rw.Header().Set("Cache-Control", "no-store")
				http.Redirect(rw, r, WorkflowShareRoutePath, http.StatusFound)
				return
			}

			// Otherwise check whether k is a currently-activatable key for a DIFFERENT share,
			// enforcing rate limiting so authenticated sessions cannot brute-force other share keys.
			// Never silently overwrite the active session or consume a single-use key on GET:
			// render an explicit same-origin POST confirmation interstitial instead (Login CSRF protection).
			ipInfo := w.resolveClientIPInfo(r)
			ip := ipInfo.IP
			var retryAfter int
			var showConfirm bool
			var targetBlocked bool
			var currentTitle, targetTitle, targetShareID, targetNonceB64 string
			var hmacKeyCopy []byte

			w.mu.Lock()
			if w.closed || w.stopping {
				w.mu.Unlock()
				w.handleWorkflowShareErrorPage(rw, r, http.StatusServiceUnavailable, workflowShareErrInvalid)
				return
			}
			retryAfter = w.checkShareRateLimitLocked(ip, now)
			if retryAfter == 0 {
				verifiedID, _, ok := w.verifyWorkflowShareKeyLocked(rawKey, now)
				if ok && verifiedID != currentShareID {
					curRec := w.workflowShares[currentShareID]
					targetRec := w.workflowShares[verifiedID]
					if isShareIPBlockedLocked(targetRec, ip) {
						targetShareID = verifiedID
						targetBlocked = true
					} else {
						currentTitle = curRec.Title
						targetTitle = targetRec.Title
						targetShareID = verifiedID
						targetNonceB64 = targetRec.NonceB64
						hmacKeyCopy = append([]byte(nil), w.shareHMACKey...)
						showConfirm = true
					}
				} else if !ok {
					w.recordShareKeyFailureLocked(ip, now)
				}
			}
			w.mu.Unlock()

			if retryAfter > 0 {
				rw.Header().Set("Retry-After", strconv.Itoa(retryAfter))
				w.handleWorkflowShareErrorPage(rw, r, http.StatusTooManyRequests, workflowShareErrRateLimited)
				return
			}
			if targetBlocked {
				w.appendThrottledBlockedIPAuditLog(
					targetShareID,
					ipInfo,
					parseUserAgentDeviceLabel(r.UserAgent()),
					"",
					"share.denied",
					"已拉黑 IP 尝试切换进入分享被拒绝",
					"当前 IP 在该分享的黑名单中",
				)
				w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrBlocked)
				return
			}

			if showConfirm {
				switchToken, tokErr := generateWorkflowShareSwitchToken(hmacKeyCopy, currentDigest, currentShareID, targetShareID, targetNonceB64, now)
				if tokErr != nil {
					http.Error(rw, "Internal Server Error", http.StatusInternalServerError)
					return
				}
				w.handleWorkflowShareSwitchPage(rw, r, currentTitle, targetTitle, switchToken)
				return
			}
		}

		// Case 2: Staying on current share; apply sliding cookie refresh if due, strip query/subpath, or serve SPA.
		if _, _, _, blockedNow, stillValid := w.authenticateShareRequestDetailed(rw, r); !stillValid {
			if blockedNow {
				w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrBlocked)
				return
			}
			w.handleWorkflowShareErrorPage(rw, r, http.StatusUnauthorized, workflowShareErrMissing)
			return
		}
		if r.URL.RawQuery != "" || r.URL.Path != WorkflowShareRoutePath {
			rw.Header().Set("Cache-Control", "no-store")
			http.Redirect(rw, r, WorkflowShareRoutePath, http.StatusFound)
			return
		}
		w.serveFrontendIndex(rw, r)
		return
	}

	// Case 4: No valid session and no share key query parameter.
	if rawKey == "" {
		w.handleWorkflowShareErrorPage(rw, r, http.StatusUnauthorized, workflowShareErrMissing)
		return
	}

	// Case 3: No valid session, attempting activation with ?k=...
	ipInfo := w.resolveClientIPInfo(r)
	ip := ipInfo.IP
	cleanUA := sanitizeBoundedText(r.UserAgent(), maxWorkflowShareUserAgentRunes)
	device := parseUserAgentDeviceLabel(cleanUA)
	token, tokenErr := generateBase64Token(32)

	w.mu.Lock()
	if w.closed || w.stopping {
		w.mu.Unlock()
		w.handleWorkflowShareErrorPage(rw, r, http.StatusServiceUnavailable, workflowShareErrInvalid)
		return
	}
	if retryAfter := w.checkShareRateLimitLocked(ip, now); retryAfter > 0 {
		w.mu.Unlock()
		rw.Header().Set("Retry-After", strconv.Itoa(retryAfter))
		w.handleWorkflowShareErrorPage(rw, r, http.StatusTooManyRequests, workflowShareErrRateLimited)
		return
	}
	targetShareID, reason, ok := w.verifyWorkflowShareKeyLocked(rawKey, now)
	if !ok {
		w.recordShareKeyFailureLocked(ip, now)
		w.mu.Unlock()
		if targetShareID != "" {
			w.appendThrottledBlockedIPAuditLog(
				targetShareID,
				ipInfo,
				device,
				"",
				"share.denied",
				"访客激活分享链接失败",
				fmt.Sprintf("原因：%s", reason),
			)
		}
		status := http.StatusUnauthorized
		if reason == workflowShareErrExpired || reason == workflowShareErrUsed || reason == workflowShareErrRevoked {
			status = http.StatusGone
		}
		w.handleWorkflowShareErrorPage(rw, r, status, reason)
		return
	}
	rec := w.workflowShares[targetShareID]
	if isShareIPBlockedLocked(rec, ip) {
		w.mu.Unlock()
		w.appendThrottledBlockedIPAuditLog(
			targetShareID,
			ipInfo,
			device,
			"",
			"share.denied",
			"已拉黑 IP 尝试激活分享链接被拒绝",
			"当前 IP 在该分享的黑名单中",
		)
		w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrBlocked)
		return
	}
	if tokenErr != nil {
		w.mu.Unlock()
		http.Error(rw, "Internal Server Error", http.StatusInternalServerError)
		return
	}

	// Allocate session BEFORE consuming a single-use link so hitting the global session
	// quota (429) never burns an unactivated single-use share.
	sessionID, stored := w.storeWorkflowShareSessionForRequestLocked(token, targetShareID, ipInfo, cleanUA, now)
	if !stored {
		w.mu.Unlock()
		w.handleWorkflowShareErrorPage(rw, r, http.StatusTooManyRequests, workflowShareErrSessionLimit)
		return
	}

	newDigest := sha256.Sum256([]byte(token))
	consumed := false
	consumedAt := now.Unix()
	if rec.SingleUse {
		rec.ConsumedAt = consumedAt
		w.workflowShares[targetShareID] = rec
		consumed = true
	}
	w.mu.Unlock()

	if consumed {
		if err := w.persistWorkflowShares(); err != nil {
			w.mu.Lock()
			if !w.closed {
				delete(w.shareSessions, newDigest)
				if curRec, ok := w.workflowShares[targetShareID]; ok && curRec.ConsumedAt == consumedAt {
					curRec.ConsumedAt = 0
					w.workflowShares[targetShareID] = curRec
				}
			}
			w.mu.Unlock()
			w.handleWorkflowShareErrorPage(rw, r, http.StatusServiceUnavailable, workflowShareErrInvalid)
			return
		}
	}
	w.persistWorkflowShareSessions()
	w.appendWorkflowShareAuditLog(targetShareID, ColabOneWorkflowShareAuditEntry{
		Actor:     "guest",
		Category:  "access",
		Action:    "share.enter",
		Outcome:   "ok",
		SessionID: sessionID,
		ClientIP:  ipInfo.IP,
		IPSource:  ipInfo.Source,
		Country:   ipInfo.Country,
		Device:    device,
		Summary:   "访客激活链接进入工作流分享",
	})
	w.setWorkflowShareCookie(rw, r, token, now)
	w.emitWorkflowSharesChange(w.WorkflowSharesState())

	rw.Header().Set("Cache-Control", "no-store")
	http.Redirect(rw, r, WorkflowShareRoutePath, http.StatusFound)
}

func (w *ColabOneWebConsole) handleWorkflowShareSwitch(rw http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeMethodNotAllowed(rw, "POST")
		return
	}
	rw.Header().Set("Referrer-Policy", "no-referrer")
	rw.Header().Set("Cache-Control", "no-store")

	if !w.validateSameOriginRequest(r, false) {
		w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrInvalid)
		return
	}

	currentShareID, _, currentDigest, currentBlocked, hasSession := w.authenticateShareRequestDetailed(nil, r)
	if !hasSession {
		if currentBlocked {
			w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrBlocked)
			return
		}
		w.handleWorkflowShareErrorPage(rw, r, http.StatusUnauthorized, workflowShareErrMissing)
		return
	}

	r.Body = http.MaxBytesReader(rw, r.Body, 8192)
	if err := r.ParseForm(); err != nil {
		w.handleWorkflowShareErrorPage(rw, r, http.StatusBadRequest, workflowShareErrInvalid)
		return
	}
	rawToken := strings.TrimSpace(r.PostFormValue("token"))
	if rawToken == "" {
		w.handleWorkflowShareErrorPage(rw, r, http.StatusBadRequest, workflowShareErrInvalid)
		return
	}

	ipInfo := w.resolveClientIPInfo(r)
	cleanUA := sanitizeBoundedText(r.UserAgent(), maxWorkflowShareUserAgentRunes)
	device := parseUserAgentDeviceLabel(cleanUA)
	newToken, tokenErr := generateBase64Token(32)
	now := w.now()

	w.mu.Lock()
	if w.closed || w.stopping {
		w.mu.Unlock()
		w.handleWorkflowShareErrorPage(rw, r, http.StatusServiceUnavailable, workflowShareErrInvalid)
		return
	}
	curSession, curExists := w.shareSessions[currentDigest]
	curRec, curRecExists := w.workflowShares[currentShareID]
	if !curExists || curSession.shareID != currentShareID || !now.Before(curSession.expiresAt) || !curRecExists || curRec.RevokedAt > 0 {
		w.mu.Unlock()
		w.handleWorkflowShareErrorPage(rw, r, http.StatusUnauthorized, workflowShareErrMissing)
		return
	}

	targetShareID, reason, ok := w.verifyWorkflowShareSwitchTokenLocked(rawToken, currentDigest, currentShareID, now)
	if !ok {
		w.mu.Unlock()
		status := http.StatusForbidden
		if reason == workflowShareErrExpired || reason == workflowShareErrUsed || reason == workflowShareErrRevoked {
			status = http.StatusGone
		}
		w.handleWorkflowShareErrorPage(rw, r, status, reason)
		return
	}
	if targetShareID == currentShareID {
		w.mu.Unlock()
		http.Redirect(rw, r, WorkflowShareRoutePath, http.StatusSeeOther)
		return
	}
	rec := w.workflowShares[targetShareID]
	if isShareIPBlockedLocked(rec, ipInfo.IP) {
		w.mu.Unlock()
		w.appendThrottledBlockedIPAuditLog(
			targetShareID,
			ipInfo,
			device,
			"",
			"share.denied",
			"已拉黑 IP 尝试切换进入分享被拒绝",
			"当前 IP 在该分享的黑名单中",
		)
		w.handleWorkflowShareErrorPage(rw, r, http.StatusForbidden, workflowShareErrBlocked)
		return
	}
	if tokenErr != nil {
		w.mu.Unlock()
		http.Error(rw, "Internal Server Error", http.StatusInternalServerError)
		return
	}

	delete(w.shareSessions, currentDigest)
	newSessionID, stored := w.storeWorkflowShareSessionForRequestLocked(newToken, targetShareID, ipInfo, cleanUA, now)
	if !stored {
		w.shareSessions[currentDigest] = curSession
		w.mu.Unlock()
		w.handleWorkflowShareErrorPage(rw, r, http.StatusTooManyRequests, workflowShareErrSessionLimit)
		return
	}

	newDigest := sha256.Sum256([]byte(newToken))
	consumed := false
	consumedAt := now.Unix()
	if rec.SingleUse {
		rec.ConsumedAt = consumedAt
		w.workflowShares[targetShareID] = rec
		consumed = true
	}
	w.mu.Unlock()

	if consumed {
		if err := w.persistWorkflowShares(); err != nil {
			w.mu.Lock()
			if !w.closed {
				delete(w.shareSessions, newDigest)
				if oldRec, oldOK := w.workflowShares[currentShareID]; oldOK && oldRec.RevokedAt == 0 && now.Before(curSession.expiresAt) {
					w.shareSessions[currentDigest] = curSession
				}
				if tgtRec, ok := w.workflowShares[targetShareID]; ok && tgtRec.ConsumedAt == consumedAt {
					tgtRec.ConsumedAt = 0
					w.workflowShares[targetShareID] = tgtRec
				}
			}
			w.mu.Unlock()
			w.handleWorkflowShareErrorPage(rw, r, http.StatusServiceUnavailable, workflowShareErrInvalid)
			return
		}
	}
	w.persistWorkflowShareSessions()
	w.appendWorkflowShareAuditLog(targetShareID, ColabOneWorkflowShareAuditEntry{
		Actor:     "guest",
		Category:  "access",
		Action:    "share.switch",
		Outcome:   "ok",
		SessionID: newSessionID,
		ClientIP:  ipInfo.IP,
		IPSource:  ipInfo.Source,
		Country:   ipInfo.Country,
		Device:    device,
		Summary:   "访客切换进入此工作流分享",
	})
	w.setWorkflowShareCookie(rw, r, newToken, now)
	w.emitWorkflowSharesChange(w.WorkflowSharesState())

	http.Redirect(rw, r, WorkflowShareRoutePath, http.StatusSeeOther)
}

// LookupShareExternalAPIPolicy reports whether an active (non-revoked, non-paused)
// share permits external API usage and host-configured API key fallback for background relay workers.
// Link expiry only blocks new guest activations (matching handleShareSnapshot and handleShareCommand),
// while revocation and pausing terminate access immediately.
func (w *ColabOneWebConsole) LookupShareExternalAPIPolicy(shareID string) (allowExternalAPI bool, allowHostAPIKeys bool, exists bool) {
	sid := strings.TrimSpace(shareID)
	if sid == "" {
		return false, false, false
	}
	w.mu.RLock()
	defer w.mu.RUnlock()
	rec, ok := w.workflowShares[sid]
	if !ok || rec.RevokedAt > 0 || rec.DeleteRequested || rec.Paused {
		return false, false, false
	}
	return rec.AllowExternalAPI, rec.AllowExternalAPI && rec.AllowHostAPIKeys, true
}

func (w *ColabOneWebConsole) handleShareCapabilities(rw http.ResponseWriter, shareID string) {
	w.mu.RLock()
	rec, exists := w.workflowShares[shareID]
	w.mu.RUnlock()
	if !exists || rec.RevokedAt > 0 {
		writeJSONError(rw, http.StatusUnauthorized, "分享会话已失效")
		return
	}
	expanded := expandWorkflowShareIDs(rec.WorkflowIDs)
	gpuMode := effectiveWorkflowShareGPUMode(rec)
	writeJSON(rw, http.StatusOK, ColabOneWorkflowShareCapabilities{
		Runtime:              WorkflowShareClientHeaderValue,
		Version:              w.opts.AppVersion,
		ShareID:              rec.ID,
		Title:                rec.Title,
		AllowedWorkflowIDs:   expanded,
		Paused:               rec.Paused,
		AllowGPUUse:          rec.AllowGPUUse,
		GPUMode:              gpuMode,
		AllowGPUStart:        rec.AllowGPUUse && gpuMode == WorkflowShareGPUModeDedicated,
		AllowExternalAPI:     rec.AllowExternalAPI,
		AllowHostAPIKeys:     rec.AllowExternalAPI && rec.AllowHostAPIKeys,
		CanDownloadOutput:    rec.AllowDownloadOutput,
		CanDeleteOutput:      rec.AllowDeleteOutput,
		CanExportToHostDrive: rec.AllowDriveExport,
	})
}

func (w *ColabOneWebConsole) handleShareSnapshot(rw http.ResponseWriter, r *http.Request, shareID string) {
	if w.opts.CallBridge == nil {
		writeJSONError(rw, http.StatusServiceUnavailable, "控制器桥接未初始化")
		return
	}
	w.mu.RLock()
	recPre, existsPre := w.workflowShares[shareID]
	w.mu.RUnlock()
	if !existsPre || recPre.RevokedAt > 0 {
		writeJSONError(rw, http.StatusUnauthorized, "分享会话已失效")
		return
	}
	hostSnap, _, err := w.fetchShareRuntimeSnapshot(r.Context(), shareID, recPre)
	if err != nil {
		if errors.Is(err, context.DeadlineExceeded) {
			writeJSONError(rw, http.StatusGatewayTimeout, sanitizeGuestBridgeError(err.Error()))
			return
		}
		writeJSONError(rw, http.StatusInternalServerError, sanitizeGuestBridgeError(err.Error()))
		return
	}
	if hostSnap == nil {
		writeJSONError(rw, http.StatusInternalServerError, "宿主机快照格式无效")
		return
	}

	// Reconcile output ownership in-place without re-encoding the full host snapshot.
	w.reconcileShareOutputsMap(hostSnap, false)

	hostRuntime := shareAsMap(hostSnap["runtime"])
	hostState := strings.TrimSpace(shareAsString(hostRuntime["state"]))
	if hostState == "" {
		hostState = "stopped"
	}
	hostRuntimeID := strings.TrimSpace(shareAsString(hostRuntime["id"]))
	hostOp, hostOpActive := shareSnapshotOperation(hostSnap)
	hostOpKind := strings.TrimSpace(shareAsString(hostOp["kind"]))
	hostOpShareID := strings.TrimSpace(shareAsString(hostOp["share_id"]))
	hostOpStartToken := strings.TrimSpace(shareAsString(hostOp["share_start_token"]))
	hostOpEndpoint := strings.TrimSpace(shareAsString(hostOp["endpoint"]))

	w.mu.Lock()
	rec, exists := w.workflowShares[shareID]
	if !exists || rec.RevokedAt > 0 {
		w.mu.Unlock()
		writeJSONError(rw, http.StatusUnauthorized, "分享会话已失效")
		return
	}
	gpuMode := effectiveWorkflowShareGPUMode(rec)
	hmacKeyCopy := append([]byte(nil), w.shareHMACKey...)
	entryIDs := append([]string{}, rec.WorkflowIDs...)
	shareTitle := rec.Title
	ownsActiveGPU := gpuMode == WorkflowShareGPUModeDedicated && hostState == "ready" && hostRuntimeID != "" && w.ownsShareGPULocked(shareID, hostRuntimeID)
	startToken, hasShareStart := w.shareGPUStartLocked(shareID)
	startingByThisShare := gpuMode == WorkflowShareGPUModeDedicated && hasShareStart && hostOpActive &&
		(hostOpShareID == "" || hostOpShareID == shareID) &&
		(hostOpStartToken == "" || startToken == "" || hostOpStartToken == startToken)
	ownedOutputs := make(map[string]bool)
	for outID, owner := range w.shareOutputOwners {
		if owner.ShareID == shareID {
			ownedOutputs[outID] = true
		}
	}
	ownedTasks := make(map[string]bool)
	for tid, tt := range w.shareTasks {
		if tt.ShareID == shareID {
			ownedTasks[tid] = true
		}
	}
	w.mu.Unlock()

	expandedIDs := expandWorkflowShareIDs(entryIDs)
	allowedSet := make(map[string]bool, len(expandedIDs))
	for _, id := range expandedIDs {
		allowedSet[id] = true
	}
	allowsDH := allowsDigitalHumanWorkflow(expandedIDs)

	hostDriveConnected := shareAsBool(shareAsMap(hostRuntime["drive"])["connected"])
	driveExportReady := rec.AllowDriveExport && hostState == "ready" && hostDriveConnected && runtimeSupportsCapability(hostRuntime, "comfyui_drive_export")
	localAPIDriveExportReady := rec.AllowDriveExport && workflowShareHostDirectDriveReady(hostSnap)

	guestRuntimeID := ""
	if hostState == "ready" {
		guestRuntimeID = deriveGuestRuntimeID(hmacKeyCopy, shareID, hostRuntimeID)
	}

	guestRuntime := map[string]any{
		"id":                 guestRuntimeID,
		"state":              hostState,
		"drive_export_ready": driveExportReady,
	}

	if hostGPU := shareAsMap(hostRuntime["gpu"]); hostGPU != nil {
		gpuOut := map[string]any{}
		if v, ok := hostGPU["name"]; ok {
			gpuOut["name"] = v
		}
		if v, ok := hostGPU["total_mib"]; ok {
			gpuOut["total_mib"] = v
		}
		if len(gpuOut) > 0 {
			guestRuntime["gpu"] = gpuOut
		}
	}

	showDedicatedOp := gpuMode == WorkflowShareGPUModeDedicated && rec.AllowGPUUse &&
		(startingByThisShare || (ownsActiveGPU && (hostOpKind == "runtime_release" || hostOpKind == "share_force_release") && (hostOpEndpoint == "" || hostOpEndpoint == hostRuntimeID)))
	showSharedHostStartOp := gpuMode == WorkflowShareGPUModeShared && rec.AllowGPUUse &&
		hostState != "ready" && hostOpKind == "runtime_start" && hostOpShareID == ""
	if hostOpActive && (showDedicatedOp || showSharedHostStartOp) {
		opOut := map[string]any{
			"active":      true,
			"progress":    shareAsFloat64(hostOp["progress"]),
			"cancellable": startingByThisShare && shareAsBool(hostOp["cancellable"]),
		}
		if titleStr := strings.TrimSpace(shareAsString(hostOp["title"])); titleStr != "" && !containsGuestSensitiveBridgeHint(titleStr) {
			opOut["title"] = titleStr
		} else {
			opOut["title"] = "正在调度云端 GPU 实例"
		}
		if detailStr := strings.TrimSpace(shareAsString(hostOp["detail"])); detailStr != "" && !containsGuestSensitiveBridgeHint(detailStr) {
			opOut["detail"] = detailStr
		}
		guestRuntime["operation"] = opOut
	}

	queueSupported := runtimeExplicitlySupportsCapability(hostRuntime, "comfyui_workflow_queue")
	hostComfy := shareAsMap(hostRuntime["comfyui"])
	hostAutoReleaseArmed := isHostAutoReleaseArmed(hostRuntime)

	rawHostTasks := shareAsSlice(hostRuntime["tasks"])
	activeComfyTasks := make([]colabOneActiveComfyTask, 0)
	queuedComfyRunCount := 0
	for _, rawTask := range rawHostTasks {
		tm := shareAsMap(rawTask)
		if tm == nil {
			continue
		}
		if shareAsBool(tm["local_api"]) {
			continue
		}
		if strings.TrimSpace(shareAsString(tm["kind"])) != "comfyui_run" {
			continue
		}
		state := strings.ToLower(strings.TrimSpace(shareAsString(tm["state"])))
		if state != "running" && state != "queued" {
			continue
		}
		if state == "queued" {
			queuedComfyRunCount++
		}
		tid := strings.TrimSpace(shareAsString(tm["id"]))
		activeComfyTasks = append(activeComfyTasks, colabOneActiveComfyTask{
			id:        tid,
			state:     state,
			queuePos:  int(shareAsFloat64(tm["queue_position"])),
			createdAt: shareAsFloat64(tm["created_at"]),
		})
	}
	sortActiveComfyTasks(activeComfyTasks)
	queueAheadByID := make(map[string]int, len(activeComfyTasks))
	for idx, entry := range activeComfyTasks {
		if entry.id != "" {
			queueAheadByID[entry.id] = idx
		}
	}

	guestTasks := make([]map[string]any, 0)
	busyOther := isHostBusyWithExclusiveWorkload(hostRuntime)
	hasGuestComfyRunTask := false
	hasAnyComfyRunTask := false
	queueRunningOther := false
	hasOtherActiveGPUTask := false
	for _, rawTask := range rawHostTasks {
		tm := shareAsMap(rawTask)
		if tm == nil {
			continue
		}
		tid := strings.TrimSpace(shareAsString(tm["id"]))
		kind := strings.TrimSpace(shareAsString(tm["kind"]))
		state := strings.ToLower(strings.TrimSpace(shareAsString(tm["state"])))
		isLocalAPI := shareAsBool(tm["local_api"])
		isRunning := state == "running"
		isQueued := state == "queued"
		if !isLocalAPI && kind == "comfyui_run" && (isRunning || isQueued) {
			hasAnyComfyRunTask = true
		}
		if ownedTasks[tid] {
			if !isLocalAPI && isRunning && kind == "comfyui_run" {
				hasGuestComfyRunTask = true
			}
			sanitized := sanitizeGuestTaskMap(tm)
			if !isLocalAPI && isQueued && kind == "comfyui_run" {
				if ahead, ok := queueAheadByID[tid]; ok {
					sanitized["queue_ahead"] = ahead
				}
			} else {
				delete(sanitized, "queue_ahead")
			}
			guestTasks = append(guestTasks, sanitized)
			continue
		}
		if isLocalAPI {
			continue
		}
		if isRunning || isQueued {
			hasOtherActiveGPUTask = true
		}
		if isRunning {
			if kind == "comfyui_run" {
				queueRunningOther = true
				if !queueSupported {
					busyOther = true
				}
			} else {
				busyOther = true
			}
		}
	}
	guestRuntime["tasks"] = guestTasks

	wfQueueLimit := 0
	wfQueuePending := queuedComfyRunCount
	if hostComfy != nil {
		wfQueueLimit = int(shareAsFloat64(hostComfy["workflow_queue_limit"]))
		if remotePending := int(shareAsFloat64(hostComfy["workflow_queue_pending"])); remotePending > wfQueuePending {
			wfQueuePending = remotePending
		}
	}
	if queueSupported && wfQueueLimit <= 0 {
		wfQueueLimit = 10
	}

	if hostComfy != nil {
		comfyOut := map[string]any{}
		for _, k := range guestAllowedComfyUIFields {
			if v, ok := hostComfy[k]; ok {
				if k == "error" {
					if s, okStr := v.(string); okStr && strings.TrimSpace(s) != "" {
						comfyOut[k] = sanitizeGuestBridgeError(s)
						continue
					}
				}
				comfyOut[k] = v
			}
		}
		if activePack := strings.TrimSpace(shareAsString(hostComfy["active_pack"])); activePack != "" && allowedSet[activePack] {
			comfyOut["active_pack"] = activePack
		}
		comfyQueueRunning := int(shareAsFloat64(hostComfy["queue_running"]))
		comfyQueuePending := int(shareAsFloat64(hostComfy["queue_pending"]))
		if !hasAnyComfyRunTask && (comfyQueueRunning > 0 || comfyQueuePending > 0) {
			busyOther = true
			hasOtherActiveGPUTask = true
		}
		if !hasGuestComfyRunTask && (comfyQueueRunning > 0 || comfyQueuePending > 0) {
			comfyOut["queue_running"] = 0
			comfyOut["queue_pending"] = 0
		}
		if ownsActiveGPU {
			if ar := shareAsMap(hostComfy["auto_release"]); ar != nil {
				arOut := map[string]any{
					"enabled": shareAsBool(ar["enabled"]),
					"state":   strings.TrimSpace(shareAsString(ar["state"])),
				}
				if msg := strings.TrimSpace(shareAsString(ar["message"])); msg != "" && !containsGuestSensitiveBridgeHint(msg) {
					arOut["message"] = msg
				}
				comfyOut["auto_release"] = arOut
			}
		}
		guestRuntime["comfyui"] = comfyOut
	}

	if hostIdle := shareAsMap(hostRuntime["idle"]); hostIdle != nil {
		idleOut := map[string]any{}
		if serverTime, ok := hostIdle["server_time"]; ok {
			idleOut["server_time"] = serverTime
		}
		if ownsActiveGPU {
			if rem, ok := hostIdle["remaining_seconds"]; ok {
				idleOut["remaining_seconds"] = rem
			}
			if timeoutSec, ok := hostIdle["timeout_seconds"]; ok {
				idleOut["timeout_seconds"] = timeoutSec
			}
			if rm, ok := hostIdle["release_mode"]; ok {
				idleOut["release_mode"] = rm
			}
		}
		if len(idleOut) > 0 {
			guestRuntime["idle"] = idleOut
		}
	}

	guestWorkflows := make([]any, 0)
	for _, rawWf := range shareAsSlice(hostSnap["workflows"]) {
		wfMap := shareAsMap(rawWf)
		if wfMap == nil {
			continue
		}
		if allowedSet[strings.TrimSpace(shareAsString(wfMap["id"]))] {
			guestWorkflows = append(guestWorkflows, wfMap)
		}
	}

	var guestTTSEngines any = []any{}
	if allowsDH {
		if rawTTS := shareAsSlice(hostSnap["tts_engines"]); rawTTS != nil {
			guestTTSEngines = rawTTS
		}
	}

	guestOutputs := make([]map[string]any, 0)
	for _, rawOut := range shareAsSlice(hostSnap["comfy_outputs"]) {
		outMap := shareAsMap(rawOut)
		if outMap == nil {
			continue
		}
		outID := strings.TrimSpace(shareAsString(outMap["id"]))
		if !ownedOutputs[outID] {
			continue
		}
		storage := strings.ToLower(strings.TrimSpace(shareAsString(outMap["storage"])))
		if storage == "drive" {
			continue
		}
		if storage != "local_api" && hostState != "ready" {
			continue
		}
		cleanOut := make(map[string]any, len(guestAllowedOutputFields))
		for _, k := range guestAllowedOutputFields {
			if v, ok := outMap[k]; ok {
				cleanOut[k] = v
			}
		}
		if shareAsBool(outMap["drive_exported"]) {
			cleanOut["drive_exported"] = true
		} else {
			delete(cleanOut, "drive_exported")
		}
		if w.isOutputProtectedByAdminShare(outID, w.now()) {
			cleanOut["protected_by_admin_share"] = true
		} else {
			delete(cleanOut, "protected_by_admin_share")
		}
		guestOutputs = append(guestOutputs, cleanOut)
	}

	hostAllowShareKeys := shareAsBool(shareAsMap(hostSnap["settings"])["allow_share_host_ai_keys"])
	shareAllowHostKeys := rec.AllowExternalAPI && rec.AllowHostAPIKeys
	var guestAIProviders map[string]any
	if rec.AllowExternalAPI && w.opts.CallBridge != nil {
		if rawProv, provErr := w.opts.CallBridge(r.Context(), "ai.providers.get", map[string]any{
			"_share_id":            shareID,
			"_allow_host_api_keys": shareAllowHostKeys,
		}); provErr == nil && strings.TrimSpace(rawProv) != "" {
			var provMap map[string]any
			if json.Unmarshal([]byte(rawProv), &provMap) == nil && provMap != nil {
				provSource := shareAsMap(provMap["providers"])
				if provSource == nil {
					provSource = provMap
				}
				filtered := map[string]any{}
				if oai := shareAsMap(provSource["openai"]); oai != nil {
					filtered["openai"] = oai
				}
				if volc := shareAsMap(provSource["volcengine"]); volc != nil {
					filtered["volcengine"] = volc
				}
				if len(filtered) > 0 {
					guestAIProviders = filtered
				}
			}
		}
	}

	var guestNotifications map[string]any
	if w.opts.CallBridge != nil {
		if rawNotif, notifErr := w.opts.CallBridge(r.Context(), "share.notifications.get", map[string]any{
			"_share_id": shareID,
		}); notifErr == nil && strings.TrimSpace(rawNotif) != "" {
			var notifMap map[string]any
			if json.Unmarshal([]byte(rawNotif), &notifMap) == nil && notifMap != nil {
				filteredNotif := map[string]any{}
				for _, k := range []string{"notify_gpu", "notify_task", "notify_alert", "locale", "system", "bark", "telegram", "email"} {
					if v, exists := notifMap[k]; exists {
						filteredNotif[k] = v
					}
				}
				if len(filteredNotif) > 0 {
					guestNotifications = filteredNotif
				}
			}
		}
	}

	effectiveGPUs := effectiveWorkflowShareAllowedGPUs(rec.AllowedGPUs)
	preferredGPU := rec.PreferredGPU
	if preferredGPU == "" || !stringSliceContains(effectiveGPUs, preferredGPU) {
		hostDefaultGPU := strings.ToUpper(strings.TrimSpace(shareAsString(shareAsMap(hostSnap["settings"])["gpu"])))
		if hostDefaultGPU != "" && stringSliceContains(effectiveGPUs, hostDefaultGPU) {
			preferredGPU = hostDefaultGPU
		} else if len(effectiveGPUs) > 0 {
			preferredGPU = effectiveGPUs[0]
		}
	}
	hourlyRate := 0.0
	if hostState == "ready" && rec.AllowGPUUse {
		if rVal := shareAsFloat64(shareAsMap(hostSnap["account"])["rate"]); rVal > 0 {
			hourlyRate = rVal
		}
	}
	allowDedicatedStart := rec.AllowGPUUse && gpuMode == WorkflowShareGPUModeDedicated
	canAutoRelease := allowDedicatedStart && !rec.Paused && ownsActiveGPU &&
		hostDriveConnected && runtimeSupportsCapability(hostRuntime, "comfyui_workflow_auto_release")
	canStopGPU := allowDedicatedStart && !rec.Paused && ownsActiveGPU &&
		!busyOther && !hasOtherActiveGPUTask

	guestSnap := map[string]any{
		"share": map[string]any{
			"id":                           shareID,
			"title":                        shareTitle,
			"allowed_workflow_ids":         expandedIDs,
			"workflow_entry_ids":           entryIDs,
			"busy_other":                   busyOther,
			"drive_export_ready":           driveExportReady,
			"local_api_drive_export_ready": localAPIDriveExportReady,
			"queue_supported":              queueSupported,
			"queue_limit":                  wfQueueLimit,
			"queue_pending":                wfQueuePending,
			"queue_running_other":          queueRunningOther,
			"host_auto_release_armed":      gpuMode == WorkflowShareGPUModeShared && hostAutoReleaseArmed && !ownsActiveGPU,
			"paused":                       rec.Paused,
			"allow_gpu_use":                rec.AllowGPUUse,
			"gpu_mode":                     gpuMode,
			"allow_gpu_start":              allowDedicatedStart,
			"cu_limit":                     rec.CULimit,
			"cu_used":                      roundShareCUDisplay(rec.CUUsed),
			"cu_exhausted":                 isShareCUExhausted(rec),
			"rate_per_hour":                hourlyRate,
			"allowed_gpus":                 effectiveGPUs,
			"preferred_gpu":                preferredGPU,
			"idle_minutes":                 normalizeWorkflowShareIdleMinutes(rec.IdleMinutes),
			"release_mode":                 normalizeWorkflowShareReleaseMode(rec.ReleaseMode, rec.CULimit),
			"can_never_release":            rec.CULimit > 0,
			"owns_active_gpu":              ownsActiveGPU,
			"starting_by_this_share":       startingByThisShare,
			"can_stop_gpu":                 canStopGPU,
			"can_auto_release":             canAutoRelease,
			"allow_external_api":           rec.AllowExternalAPI,
			"allow_host_api_keys":          shareAllowHostKeys && hostAllowShareKeys,
			"can_download_output":          rec.AllowDownloadOutput,
			"can_delete_output":            rec.AllowDeleteOutput,
			"can_export_to_host_drive":     rec.AllowDriveExport,
			"host_account_logged_in":       shareAsBool(shareAsMap(hostSnap["account"])["logged_in"]),
		},
		"runtime":       guestRuntime,
		"workflows":     guestWorkflows,
		"tts_engines":   guestTTSEngines,
		"comfy_outputs": guestOutputs,
		"models":        []any{},
		"logs":          []any{},
		"account":       map[string]any{"logged_in": false},
		"setup":         map[string]any{"colab": false, "drive": false, "hf": false},
		"settings":      map[string]any{},
	}
	if guestAIProviders != nil {
		guestSnap["ai_providers"] = guestAIProviders
	}
	if guestNotifications != nil {
		guestSnap["notifications"] = guestNotifications
	}

	rawBytes, err := encodeJSONNoEscape(guestSnap)
	if err != nil {
		writeJSONError(rw, http.StatusInternalServerError, "序列化分享快照失败")
		return
	}
	writeSnapshotBytes(rw, r, rawBytes)
}

func (w *ColabOneWebConsole) handleShareCommand(rw http.ResponseWriter, r *http.Request, shareID string, sessionIDs ...string) {
	sessionID := ""
	if len(sessionIDs) > 0 {
		sessionID = strings.TrimSpace(sessionIDs[0])
	}
	if w.opts.CallBridge == nil {
		writeJSONError(rw, http.StatusServiceUnavailable, "控制器桥接未初始化")
		return
	}

	const maxWorkflowShareCommandBodyBytes int64 = 2 << 20
	normalLimit, mediaLimit := w.commandBodyLimits()
	if normalLimit > maxWorkflowShareCommandBodyBytes {
		normalLimit = maxWorkflowShareCommandBodyBytes
	}
	if mediaLimit > maxWorkflowShareUploadBodyBytes {
		mediaLimit = maxWorkflowShareUploadBodyBytes
	}
	if r.ContentLength > mediaLimit {
		writeJSONError(rw, http.StatusRequestEntityTooLarge, "请求体超出限制")
		return
	}

	peekSize := int64(commandActionPeekBytes)
	if normalLimit+1 < peekSize {
		peekSize = normalLimit + 1
	}
	prefixBuf := make([]byte, peekSize)
	prefixN, prefixErr := io.ReadFull(r.Body, prefixBuf)
	if prefixErr != nil && !errors.Is(prefixErr, io.EOF) && !errors.Is(prefixErr, io.ErrUnexpectedEOF) {
		writeJSONError(rw, http.StatusBadRequest, "命令请求格式无效")
		return
	}
	prefix := prefixBuf[:prefixN]

	peekAction := peekCommandAction(prefix)
	bodyLimit, requiresUploadSlot := shareCommandBodyLimit(peekAction, normalLimit, mediaLimit)
	var releaseUploadSlot func()
	if requiresUploadSlot || (peekAction == "short_drama.create" && r.ContentLength > normalLimit) {
		var acquired bool
		releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
		if !acquired {
			rw.Header().Set("Retry-After", "2")
			writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
			return
		}
		defer releaseUploadSlot()
	}
	if r.ContentLength > bodyLimit {
		writeJSONError(rw, http.StatusRequestEntityTooLarge, "请求体超出限制")
		return
	}

	cr := &countingReadCloser{
		r: io.MultiReader(bytes.NewReader(prefix), r.Body),
		c: r.Body,
	}
	r.Body = http.MaxBytesReader(rw, cr, bodyLimit)
	var req struct {
		Action  string         `json:"action"`
		Payload map[string]any `json:"payload"`
	}
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		var maxErr *http.MaxBytesError
		if errors.As(err, &maxErr) {
			writeJSONError(rw, http.StatusRequestEntityTooLarge, "请求体超出限制")
			return
		}
		writeJSONError(rw, http.StatusBadRequest, "命令请求格式无效")
		return
	}

	action := strings.TrimSpace(req.Action)
	allowedLimit, _ := shareCommandBodyLimit(action, normalLimit, mediaLimit)
	if cr.n > allowedLimit {
		writeJSONError(rw, http.StatusRequestEntityTooLarge, "请求体超出限制")
		return
	}
	if action == "short_drama.create" && cr.n > normalLimit && releaseUploadSlot == nil {
		var acquired bool
		releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
		if !acquired {
			rw.Header().Set("Retry-After", "2")
			writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
			return
		}
		defer releaseUploadSlot()
	}
	if action == "" {
		writeJSONError(rw, http.StatusBadRequest, "缺少命令名称")
		return
	}

	w.mu.RLock()
	rec, exists := w.workflowShares[shareID]
	gpuStartToken, gpuStarting := w.shareGPUStartLocked(shareID)
	forbidLoopback := !w.shareAllowLoopbackForTest
	w.mu.RUnlock()
	if !exists || rec.RevokedAt > 0 {
		writeJSONError(rw, http.StatusUnauthorized, "分享会话已失效")
		return
	}
	expandedIDs := expandWorkflowShareIDs(rec.WorkflowIDs)
	allowedSet := make(map[string]bool, len(expandedIDs))
	for _, id := range expandedIDs {
		allowedSet[id] = true
	}
	allowsDH := allowsDigitalHumanWorkflow(expandedIDs)
	allowsFashion := allowedSet["fashion-tryon-h3"]
	allowsAnime := allowedSet["anime-drama-2d"]
	allowsAudioExtract := allowedSet["audio-extract-studio"]

	payload := req.Payload
	if payload == nil {
		payload = map[string]any{}
	}
	if colabOnePrivateDramaRequest(action, payload) {
		writeJSONError(rw, http.StatusForbidden, errWebDramaH3Private)
		return
	}
	stripShareInternalPayloadKeys(payload)

	ipInfo := w.resolveClientIPInfo(r)
	device := parseUserAgentDeviceLabel(r.UserAgent())
	auditCat, auditAct, auditSummary, auditWfID, auditOutID, shouldAudit := describeGuestShareCommand(action, payload)
	auditRW := &auditCaptureResponseWriter{ResponseWriter: rw}
	rw = auditRW
	if shouldAudit {
		defer func() {
			status := auditRW.status
			if status == 0 {
				status = http.StatusOK
			}
			outcome := "ok"
			detail := ""
			if status >= 400 {
				if status == http.StatusForbidden || status == http.StatusTooManyRequests || status == http.StatusConflict {
					outcome = "blocked"
				} else {
					outcome = "error"
				}
				detail = extractAuditJSONError(auditRW.body)
			}
			taskID := extractAuditJSONTaskID(auditRW.body)
			if taskID == "" {
				taskID = strings.TrimSpace(shareAsString(payload["task_id"]))
			}
			if status < 400 && taskID != "" && (sessionID != "" || ipInfo.IP != "") {
				w.mu.Lock()
				if tt, ok := w.shareTasks[taskID]; ok && tt.ShareID == shareID {
					tt.SessionID = sessionID
					tt.ClientIP = ipInfo.IP
					w.shareTasks[taskID] = tt
				}
				w.mu.Unlock()
			}
			w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
				Actor:      "guest",
				Category:   auditCat,
				Action:     auditAct,
				Outcome:    outcome,
				SessionID:  sessionID,
				ClientIP:   ipInfo.IP,
				IPSource:   ipInfo.Source,
				Country:    ipInfo.Country,
				Device:     device,
				Summary:    auditSummary,
				Detail:     detail,
				WorkflowID: auditWfID,
				TaskID:     taskID,
				OutputID:   auditOutID,
			})
		}()
	}

	commandCtx, commandID, commandErr := w.beginShareCommandContext(r.Context(), shareID, action, payload)
	if commandErr != nil {
		writeJSONError(rw, http.StatusUnauthorized, commandErr.Error())
		return
	}
	r = r.WithContext(commandCtx)
	defer w.endShareCommandContext(shareID, commandID)

	// Block all mutating commands while share is paused.
	if rec.Paused {
		switch action {
		case "ai.providers.get", "share.notifications.get", "fashion.models.list", "fashion.models.asset",
			"audio.library.list", "audio.library.asset", "audio.extract.capabilities",
			"comfyui.tts.preview.cache.lookup", "comfyui.tts.preview.cache.read",
			"comfyui.output.asset", "workflow.presets.list":
			// Read-only commands allowed while paused.
		default:
			writeJSONError(rw, http.StatusForbidden, "当前分享已被分享者临时暂停，暂不可执行该操作")
			return
		}
	}

	writeBridgeErr := func(err error) {
		if errors.Is(err, context.DeadlineExceeded) {
			writeJSONError(rw, http.StatusGatewayTimeout, sanitizeGuestBridgeError(err.Error()))
			return
		}
		writeJSONError(rw, http.StatusBadRequest, sanitizeGuestBridgeError(err.Error()))
	}

	writeRawJSON := func(res string) {
		rw.Header().Set("Content-Type", "application/json; charset=utf-8")
		rw.Header().Set("Cache-Control", "no-store")
		rw.WriteHeader(http.StatusOK)
		if strings.TrimSpace(res) == "" {
			_, _ = io.WriteString(rw, "{}")
			return
		}
		_, _ = io.WriteString(rw, res)
	}

	switch action {
	case "comfyui.start":
		if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		snap, targetEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			if errors.Is(snapErr, context.DeadlineExceeded) {
				writeJSONError(rw, http.StatusGatewayTimeout, sanitizeGuestBridgeError(snapErr.Error()))
				return
			}
			writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请联系分享者开启")
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请联系分享者开启")
			return
		}
		rt := shareAsMap(snap["runtime"])
		if strings.TrimSpace(shareAsString(rt["state"])) != "ready" {
			if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
				writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
			} else {
				writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请联系分享者开启")
			}
			return
		}
		if isHostBusyWithExclusiveWorkload(rt) {
			writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作，请稍后再试")
			return
		}
		hostRuntimeID := strings.TrimSpace(shareAsString(rt["id"]))
		startPayload := map[string]any{}
		attachShareEndpoint(startPayload, targetEP)
		res, err := w.opts.CallBridge(r.Context(), "comfyui.start", startPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var taskObj map[string]any
		if json.Unmarshal([]byte(res), &taskObj) == nil && taskObj != nil {
			if tid := strings.TrimSpace(shareAsString(taskObj["id"])); tid != "" {
				w.recordShareTask(shareID, tid, "", hostRuntimeID, nil, shareAsFloat64(taskObj["created_at"]), true)
			}
			if encoded, encErr := encodeJSONNoEscape(sanitizeGuestTaskMap(taskObj)); encErr == nil {
				writeRawJSON(string(encoded))
				return
			}
		}
		writeRawJSON(res)
		return

	case "comfyui.input.upload":
		if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		uploadEP := ""
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
			uploadEP = w.shareDedicatedOwnedEndpoint(shareID)
			if uploadEP == "" {
				writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
				return
			}
		}
		if releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		uploadPayload := cloneShallowMap(payload)
		attachShareEndpoint(uploadPayload, uploadEP)
		res, err := w.opts.CallBridge(r.Context(), "comfyui.input.upload", uploadPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var uploaded map[string]any
		if json.Unmarshal([]byte(res), &uploaded) == nil && uploaded != nil {
			if inputID := strings.TrimSpace(shareAsString(uploaded["id"])); outputIDRe.MatchString(inputID) {
				w.recordShareInput(shareID, inputID)
			}
		}
		writeRawJSON(res)
		return

	case "comfyui.run":
		if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		wfID := strings.TrimSpace(shareAsString(payload["workflow_id"]))
		if wfID == "" || !allowedSet[wfID] {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权运行该工作流")
			return
		}
		wantAutoRelease := shareAsBool(payload["auto_release_after_sync"])
		cleanPayload := cloneShallowMap(payload)
		delete(cleanPayload, "auto_release_after_sync")
		delete(cleanPayload, "hf_token")
		delete(cleanPayload, "skip_auto_release")
		safeMeta := map[string]any{
			"_share_id": shareID,
		}
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			safeMeta["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			safeMeta["_share_label"] = shareTitle
		}
		if rawMeta := shareAsMap(cleanPayload["_run_meta"]); rawMeta != nil {
			if v := sanitizeBoundedText(shareAsString(rawMeta["fashion_model_id"]), 80); v != "" {
				safeMeta["fashion_model_id"] = v
			}
			if v := sanitizeBoundedText(shareAsString(rawMeta["fashion_model_name"]), 100); v != "" {
				safeMeta["fashion_model_name"] = v
			}
			if v := sanitizeBoundedText(shareAsString(rawMeta["workflow_name"]), 120); v != "" {
				safeMeta["workflow_name"] = v
			}
		}
		cleanPayload["_run_meta"] = safeMeta
		if rawInputs, hasInputs := cleanPayload["inputs"]; hasInputs && rawInputs != nil {
			inputsMap, ok := rawInputs.(map[string]any)
			if !ok {
				writeJSONError(rw, http.StatusBadRequest, "工作流输入参数格式无效")
				return
			}
			for _, v := range inputsMap {
				inputID, ok := v.(string)
				if !ok {
					writeJSONError(rw, http.StatusBadRequest, "工作流输入素材编号格式无效")
					return
				}
				inputID = strings.TrimSpace(inputID)
				if inputID == "" {
					continue
				}
				if !w.ownsInputForShare(shareID, inputID) {
					writeJSONError(rw, http.StatusForbidden, "无权使用该输入素材")
					return
				}
			}
		}
		if rawOverrides, hasOv := cleanPayload["overrides"]; hasOv && rawOverrides != nil {
			if ovMap, ok := rawOverrides.(map[string]any); ok {
				rawEpisodeVal, hasEpisodeKey := ovMap["pipeline.episode_json"]
				rawEpisodeJSON := shareAsString(rawEpisodeVal)
				hasNonStringEpisode := hasEpisodeKey && rawEpisodeVal != nil && rawEpisodeJSON == ""
				if _, isStr := rawEpisodeVal.(string); isStr {
					hasNonStringEpisode = false
				}
				if wfID == "short-drama-h3" {
					if hasNonStringEpisode || !w.ownsDramaReferences(shareID, rawEpisodeJSON) {
						writeJSONError(rw, http.StatusForbidden, "短剧引用的素材已失效或未获授权")
						return
					}
				} else if wfID == "anime-drama-2d" &&
					(hasNonStringEpisode ||
						strings.TrimSpace(rawEpisodeJSON) != "" ||
						strings.EqualFold(strings.TrimSpace(shareAsString(ovMap["pipeline.work_mode"])), "storyboard")) {
					if hasNonStringEpisode || !w.ownsAnimeEpisodeReferences(shareID, rawEpisodeJSON) {
						writeJSONError(rw, http.StatusForbidden, "动漫分镜引用的素材已失效或未获授权")
						return
					}
				} else if hasNonStringEpisode || strings.TrimSpace(rawEpisodeJSON) != "" {
					if hasNonStringEpisode || !w.ownsEpisodeJSONInputIDTokens(shareID, rawEpisodeJSON) {
						writeJSONError(rw, http.StatusForbidden, "分镜引用的素材已失效或未获授权")
						return
					}
				}
				if mid := strings.TrimSpace(shareAsString(ovMap["pipeline.media_input_id"])); mid != "" {
					if !w.ownsInputForShare(shareID, mid) {
						writeJSONError(rw, http.StatusForbidden, "无权使用该音视频媒体输入素材")
						return
					}
				}
			}
		}

		// Inspect pre-run runtime state for exclusive workload / auto_release protection,
		// workflow override schema validation, and pre-existing outputs (fail closed).
		preSnapOK := false
		var hostRuntimeID string
		var targetWF map[string]any
		var preExistingIDs []string
		snap, targetEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		preSnapOK = true
		rt := shareAsMap(snap["runtime"])
		hostRuntimeID = strings.TrimSpace(shareAsString(rt["id"]))
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated && strings.TrimSpace(shareAsString(rt["state"])) != "ready" {
			writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
			return
		}
		if isHostBusyWithExclusiveWorkload(rt) {
			writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作，请稍后再试")
			return
		}
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeShared && isHostAutoReleaseArmed(rt) {
			writeJSONError(rw, http.StatusConflict, "宿主机已开启任务完成后自动释放算力，暂不可新入队")
			return
		}
		for _, rawWF := range shareAsSlice(snap["workflows"]) {
			if wm := shareAsMap(rawWF); wm != nil && strings.TrimSpace(shareAsString(wm["id"])) == wfID {
				targetWF = wm
				break
			}
		}
		for _, rawOut := range shareAsSlice(snap["comfy_outputs"]) {
			if om := shareAsMap(rawOut); om != nil {
				if oid := strings.TrimSpace(shareAsString(om["id"])); outputIDRe.MatchString(oid) {
					preExistingIDs = append(preExistingIDs, oid)
				}
			}
		}

		if err := validateGuestWorkflowOverrides(cleanPayload["overrides"], targetWF); err != nil {
			writeJSONError(rw, http.StatusBadRequest, err.Error())
			return
		}
		if strings.EqualFold(strings.TrimSpace(shareAsString(rt["state"])), "ready") &&
			strings.EqualFold(strings.TrimSpace(shareAsString(shareAsMap(targetWF["pipeline"])["kind"])), "fashion_tryon") {
			if !runtimeExplicitlySupportsCapability(rt, "comfyui_fashion_tryon") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持 AI 模特换装棚拍工作流，请联系分享者升级算力服务后再试")
				return
			}
			if guestRequestUsesFashionPose3d(cleanPayload) && !runtimeExplicitlySupportsCapability(rt, "comfyui_fashion_pose_3d") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持 3D 人偶摆姿功能，请联系分享者升级算力服务后再试")
				return
			}
			if guestRequestUsesFashionPoseStudio(cleanPayload) && !runtimeExplicitlySupportsCapability(rt, "comfyui_fashion_pose_studio") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持姿势工作台与姿势参考图功能，请联系分享者升级算力服务后再试")
				return
			}
		}
		if strings.EqualFold(strings.TrimSpace(shareAsString(rt["state"])), "ready") &&
			strings.EqualFold(strings.TrimSpace(shareAsString(shareAsMap(targetWF["pipeline"])["kind"])), "audio_extract") {
			if !runtimeExplicitlySupportsCapability(rt, "comfyui_audio_extract") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持万能声音提取工作流，请联系分享者升级算力服务后再试")
				return
			}
		}
		// Allow guest auto_release_after_sync ONLY in dedicated mode when this share owns
		// its GPU and Drive is connected; otherwise always set skip_auto_release so guests
		// never trigger or disarm host workflow_auto_release.
		ownsActiveGPU := effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated &&
			strings.TrimSpace(shareAsString(rt["state"])) == "ready" &&
			hostRuntimeID != "" &&
			w.ownsShareGPU(shareID, hostRuntimeID)
		if wantAutoRelease && ownsActiveGPU &&
			shareAsBool(shareAsMap(rt["drive"])["connected"]) &&
			runtimeSupportsCapability(rt, "comfyui_workflow_auto_release") {
			cleanPayload["auto_release_after_sync"] = true
		} else {
			cleanPayload["skip_auto_release"] = true
		}
		attachShareEndpoint(cleanPayload, targetEP)

		res, err := w.opts.CallBridge(r.Context(), "comfyui.run", cleanPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var taskObj map[string]any
		if json.Unmarshal([]byte(res), &taskObj) == nil && taskObj != nil {
			if tid := strings.TrimSpace(shareAsString(taskObj["id"])); tid != "" {
				fallbackClosed := !preSnapOK ||
					strings.EqualFold(strings.TrimSpace(shareAsString(taskObj["state"])), "queued") ||
					runtimeExplicitlySupportsCapability(rt, "comfyui_workflow_queue")
				w.recordShareTask(shareID, tid, wfID, hostRuntimeID, preExistingIDs, shareAsFloat64(taskObj["created_at"]), fallbackClosed)
			}
			if encoded, encErr := encodeJSONNoEscape(sanitizeGuestTaskMap(taskObj)); encErr == nil {
				writeRawJSON(string(encoded))
				return
			}
		}
		writeRawJSON(res)
		return

	case "task.cancel":
		tid := strings.TrimSpace(shareAsString(payload["id"]))
		if !outputIDRe.MatchString(tid) {
			writeJSONError(rw, http.StatusBadRequest, "任务编号无效")
			return
		}
		if !w.ownsTaskForShare(shareID, tid) {
			writeJSONError(rw, http.StatusForbidden, "无权取消该任务")
			return
		}
		requestCancelled := w.cancelShareFashionModelRequest(shareID, tid)
		res, err := w.opts.CallBridge(r.Context(), "task.cancel", w.shareTaskCancelPayload(shareID, tid))
		if err != nil && !requestCancelled {
			writeBridgeErr(err)
			return
		}
		out := map[string]any{"ok": true}
		var obj map[string]any
		if json.Unmarshal([]byte(res), &obj) == nil && obj != nil {
			if okVal, hasOK := obj["ok"].(bool); hasOK {
				out["ok"] = okVal
			}
			if taskMap := shareAsMap(obj["task"]); taskMap != nil {
				out["task"] = sanitizeGuestTaskMap(taskMap)
			}
		}
		if encoded, encErr := encodeJSONNoEscape(out); encErr == nil {
			writeRawJSON(string(encoded))
			return
		}
		writeJSON(rw, http.StatusOK, out)
		return

	case "comfyui.queue.clear":
		snap, targetEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		rt := shareAsMap(snap["runtime"])
		ownedQueued := make([]colabOneActiveComfyTask, 0)
		ownedQueuedSet := make(map[string]struct{})
		for _, rawTask := range shareAsSlice(rt["tasks"]) {
			tm := shareAsMap(rawTask)
			if tm == nil {
				continue
			}
			if strings.TrimSpace(shareAsString(tm["kind"])) != "comfyui_run" {
				continue
			}
			if !strings.EqualFold(strings.TrimSpace(shareAsString(tm["state"])), "queued") {
				continue
			}
			tid := strings.TrimSpace(shareAsString(tm["id"]))
			if !outputIDRe.MatchString(tid) || !w.ownsTaskForShare(shareID, tid) {
				continue
			}
			if _, dup := ownedQueuedSet[tid]; dup {
				continue
			}
			ownedQueuedSet[tid] = struct{}{}
			ownedQueued = append(ownedQueued, colabOneActiveComfyTask{
				id:        tid,
				state:     "queued",
				queuePos:  int(shareAsFloat64(tm["queue_position"])),
				createdAt: shareAsFloat64(tm["created_at"]),
			})
		}
		if len(ownedQueued) == 0 {
			writeJSON(rw, http.StatusOK, map[string]any{
				"ok":            true,
				"cancelled_ids": []string{},
			})
			return
		}
		sortActiveComfyTasks(ownedQueued)
		ownedQueuedIDs := make([]string, 0, len(ownedQueued))
		for _, item := range ownedQueued {
			ownedQueuedIDs = append(ownedQueuedIDs, item.id)
		}
		// Atomically remove only still-queued owned tasks under remote runtime.lock,
		// never risking cancelling a task that just transitioned to running.
		cancelledIDs := make([]string, 0, len(ownedQueuedIDs))
		cancelledSeen := make(map[string]struct{}, len(ownedQueuedIDs))
		for start := 0; start < len(ownedQueuedIDs); start += 32 {
			end := start + 32
			if end > len(ownedQueuedIDs) {
				end = len(ownedQueuedIDs)
			}
			clearPayload := map[string]any{
				"task_ids": ownedQueuedIDs[start:end],
			}
			attachShareEndpoint(clearPayload, targetEP)
			res, err := w.opts.CallBridge(r.Context(), "comfyui.queue.clear", clearPayload)
			if err != nil {
				writeBridgeErr(err)
				return
			}
			var obj map[string]any
			if json.Unmarshal([]byte(res), &obj) == nil && obj != nil {
				for _, rawID := range shareAsSlice(obj["cancelled_ids"]) {
					cid := strings.TrimSpace(shareAsString(rawID))
					if !outputIDRe.MatchString(cid) {
						continue
					}
					if _, owned := ownedQueuedSet[cid]; !owned {
						continue
					}
					if _, dup := cancelledSeen[cid]; dup {
						continue
					}
					cancelledSeen[cid] = struct{}{}
					cancelledIDs = append(cancelledIDs, cid)
				}
			}
		}
		writeJSON(rw, http.StatusOK, map[string]any{
			"ok":            true,
			"cancelled_ids": cancelledIDs,
		})
		return

	case "comfyui.tts.preview":
		if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		if !allowsDH {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未开放数字人语音试听功能")
			return
		}
		var hostRuntimeID string
		snap, targetEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		rt := shareAsMap(snap["runtime"])
		hostRuntimeID = strings.TrimSpace(shareAsString(rt["id"]))
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated && strings.TrimSpace(shareAsString(rt["state"])) != "ready" {
			writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
			return
		}
		if isHostBusyWithExclusiveWorkload(rt) {
			writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作，请稍后再试")
			return
		}
		cleanPayload := cloneShallowMap(payload)
		delete(cleanPayload, "hf_token")
		cleanPayload["skip_local_cache"] = true
		attachShareEndpoint(cleanPayload, targetEP)
		for _, field := range []string{"ref_audio_input_id", "emotion_ref_input_id"} {
			if rawVal, exists := cleanPayload[field]; exists && rawVal != nil {
				inputID, ok := rawVal.(string)
				if !ok {
					writeJSONError(rw, http.StatusBadRequest, "参考音频素材编号格式无效")
					return
				}
				inputID = strings.TrimSpace(inputID)
				if inputID != "" && !w.ownsInputForShare(shareID, inputID) {
					writeJSONError(rw, http.StatusForbidden, "无权使用该参考音频素材")
					return
				}
			}
		}
		res, err := w.opts.CallBridge(r.Context(), "comfyui.tts.preview", cleanPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var previewObj map[string]any
		if json.Unmarshal([]byte(res), &previewObj) == nil && previewObj != nil {
			if pid := strings.TrimSpace(shareAsString(previewObj["preview_id"])); pid != "" {
				w.recordSharePreview(shareID, pid)
			}
			cleanPreview := sanitizeGuestTtsPreviewMap(previewObj)
			if taskMap := shareAsMap(previewObj["task"]); taskMap != nil {
				if tid := strings.TrimSpace(shareAsString(taskMap["id"])); tid != "" {
					w.recordShareTask(shareID, tid, "", hostRuntimeID, nil, shareAsFloat64(taskMap["created_at"]), true)
				}
				cleanPreview["task"] = sanitizeGuestTaskMap(taskMap)
			}
			if encoded, encErr := encodeJSONNoEscape(cleanPreview); encErr == nil {
				writeRawJSON(string(encoded))
				return
			}
		}
		writeRawJSON(res)
		return

	case "comfyui.tts.preview.asset":
		if !allowsDH {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未开放数字人语音试听功能")
			return
		}
		previewID := strings.TrimSpace(shareAsString(payload["preview_id"]))
		if previewID == "" {
			writeJSONError(rw, http.StatusBadRequest, "试听音频编号无效")
			return
		}
		if !w.ownsPreviewForShare(shareID, previewID) {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权访问该试听音频")
			return
		}
		assetPayload := map[string]any{
			"preview_id":       previewID,
			"skip_local_cache": true,
		}
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
			attachShareEndpoint(assetPayload, w.shareDedicatedOwnedEndpoint(shareID))
		}
		if offVal, hasOff := payload["offset"]; hasOff {
			assetPayload["offset"] = offVal
		}
		res, err := w.opts.CallBridge(r.Context(), action, assetPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var assetObj map[string]any
		if json.Unmarshal([]byte(res), &assetObj) == nil && assetObj != nil {
			if encoded, encErr := encodeJSONNoEscape(sanitizeGuestTtsPreviewMap(assetObj)); encErr == nil {
				writeRawJSON(string(encoded))
				return
			}
		}
		writeRawJSON(res)
		return

	case "comfyui.tts.preview.cache.lookup":
		if !allowsDH {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未开放数字人语音试听功能")
			return
		}
		// Guest mode never probes host local disk cache; return an empty miss so UI falls through cleanly.
		engineID := strings.TrimSpace(shareAsString(payload["engine_id"]))
		writeJSON(rw, http.StatusOK, map[string]any{
			"found":     false,
			"engine_id": engineID,
			"items":     []any{},
		})
		return

	case "comfyui.tts.preview.cache.read":
		if !allowsDH {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未开放数字人语音试听功能")
			return
		}
		// Guest mode never reads host local disk cache; report a clean cache miss.
		writeJSON(rw, http.StatusOK, map[string]any{
			"found":        false,
			"cached":       false,
			"local_cached": false,
		})
		return

	case "comfyui.output.asset":
		outID := strings.TrimSpace(shareAsString(payload["id"]))
		if status, msg := w.requireShareLiveOutput(r.Context(), shareID, outID); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		assetPayload := map[string]any{
			"id":           outID,
			"runtime_only": true,
		}
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
			attachShareEndpoint(assetPayload, w.shareDedicatedOwnedEndpoint(shareID))
		}
		if offsetVal, hasOffset := payload["offset"]; hasOffset {
			assetPayload["offset"] = offsetVal
		}
		res, err := w.opts.CallBridge(r.Context(), "comfyui.output.asset", assetPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var chunkMap map[string]any
		if json.Unmarshal([]byte(res), &chunkMap) == nil && chunkMap != nil {
			if strings.EqualFold(strings.TrimSpace(shareAsString(chunkMap["source"])), "drive") {
				writeJSONError(rw, http.StatusForbidden, "该作品已归档至宿主云盘，分享模式下不可访问")
				return
			}
		}
		writeRawJSON(res)
		return

	case "comfyui.output.delete":
		if !rec.AllowDeleteOutput {
			writeJSONError(rw, http.StatusForbidden, "当前分享未开放删除作品权限")
			return
		}
		outID := strings.ToLower(strings.TrimSpace(shareAsString(payload["id"])))
		if status, msg := w.requireShareLiveOutput(r.Context(), shareID, outID); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		if w.isOutputProtectedByAdminShare(outID, w.now()) {
			writeJSONError(rw, http.StatusForbidden, "该作品已被管理员对外分享，暂不可删除")
			return
		}
		deletePayload := map[string]any{
			"id":           outID,
			"runtime_only": true,
		}
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
			attachShareEndpoint(deletePayload, w.shareDedicatedOwnedEndpoint(shareID))
		}
		res, err := w.opts.CallBridge(r.Context(), "comfyui.output.delete", deletePayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		w.ForgetOutputOwnership(outID)
		writeRawJSON(res)
		return

	case "comfyui.output.export_drive":
		if !rec.AllowDriveExport {
			writeJSONError(rw, http.StatusForbidden, "当前分享未开放导出至宿主云盘权限")
			return
		}
		outID := strings.TrimSpace(shareAsString(payload["id"]))
		if !outputIDRe.MatchString(outID) {
			writeJSONError(rw, http.StatusBadRequest, "输出文件 ID 无效")
			return
		}
		if !w.ownsOutputForShare(shareID, outID) {
			writeJSONError(rw, http.StatusForbidden, "无权导出该作品文件")
			return
		}
		snap, targetEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			if errors.Is(snapErr, context.DeadlineExceeded) {
				writeJSONError(rw, http.StatusGatewayTimeout, sanitizeGuestBridgeError(snapErr.Error()))
				return
			}
			writeJSONError(rw, http.StatusBadRequest, "宿主机尚未连接云盘，暂不可保存到宿主云盘")
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusBadRequest, "宿主机尚未连接云盘，暂不可保存到宿主云盘")
			return
		}
		rt := shareAsMap(snap["runtime"])
		rtReady := strings.TrimSpace(shareAsString(rt["state"])) == "ready"
		driveConnected := shareAsBool(shareAsMap(rt["drive"])["connected"])
		liveFound := false
		isLocalAPIOut := false
		for _, rawOut := range shareAsSlice(snap["comfy_outputs"]) {
			om := shareAsMap(rawOut)
			if om == nil || strings.TrimSpace(shareAsString(om["id"])) != outID {
				continue
			}
			storage := strings.ToLower(strings.TrimSpace(shareAsString(om["storage"])))
			if storage == "drive" {
				writeJSONError(rw, http.StatusForbidden, "该作品已归档至宿主云盘，分享模式下不可访问")
				return
			}
			if storage == "local_api" {
				isLocalAPIOut = true
			}
			liveFound = true
			break
		}
		if isLocalAPIOut {
			if !workflowShareHostDirectDriveReady(snap) {
				writeJSONError(rw, http.StatusBadRequest, "宿主机尚未连接云盘，暂不可保存到宿主云盘")
				return
			}
		} else {
			if !rtReady || !driveConnected {
				writeJSONError(rw, http.StatusBadRequest, "宿主机尚未连接云盘，暂不可保存到宿主云盘")
				return
			}
			if !runtimeSupportsCapability(rt, "comfyui_drive_export") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持保存到宿主云盘")
				return
			}
		}
		if !liveFound {
			writeJSONError(rw, http.StatusNotFound, "作品文件不存在或已清理")
			return
		}
		exportPayload := map[string]any{"id": outID}
		if !isLocalAPIOut {
			attachShareEndpoint(exportPayload, targetEP)
		}
		res, err := w.opts.CallBridge(r.Context(), "comfyui.output.export_drive", exportPayload)
		if err != nil {
			if errors.Is(err, context.DeadlineExceeded) {
				writeJSONError(rw, http.StatusGatewayTimeout, sanitizeGuestBridgeError(err.Error()))
				return
			}
			writeJSONError(rw, http.StatusBadRequest, sanitizeGuestDriveExportError(err.Error()))
			return
		}
		alreadyExists := false
		var resMap map[string]any
		if json.Unmarshal([]byte(res), &resMap) == nil && resMap != nil {
			alreadyExists = shareAsBool(resMap["already_exists"])
		}
		writeJSON(rw, http.StatusOK, map[string]any{
			"ok":             true,
			"already_exists": alreadyExists,
		})
		return

	case "share.notifications.get", "share.notifications.save", "share.notifications.test":
		if action == "share.notifications.test" {
			ch := strings.ToLower(strings.TrimSpace(shareAsString(payload["channel"])))
			if ch != "bark" && ch != "telegram" && ch != "email" {
				writeJSONError(rw, http.StatusBadRequest, "不支持测试该通知渠道")
				return
			}
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_forbid_loopback"] = forbidLoopback
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "ai.providers.get", "ai.providers.save", "ai.providers.clear", "ai.providers.test":
		if !rec.AllowExternalAPI {
			writeJSONError(rw, http.StatusForbidden, "当前分享未开放外部官方 API 配置权限")
			return
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowExternalAPI && rec.AllowHostAPIKeys
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			scoped["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			scoped["_share_label"] = shareTitle
		}
		scoped["_forbid_loopback"] = forbidLoopback
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "ai.prompts.generate":
		if !rec.AllowExternalAPI {
			writeJSONError(rw, http.StatusForbidden, "当前分享未开放外部官方 API 功能")
			return
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowExternalAPI && rec.AllowHostAPIKeys
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			scoped["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			scoped["_share_label"] = shareTitle
		}
		scoped["_forbid_loopback"] = forbidLoopback
		res, err := w.opts.CallBridge(r.Context(), "ai.prompts.generate", scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "anime.cast.list", "anime.cast.save", "anime.cast.delete", "anime.cast.asset",
		"anime.projects.list", "anime.projects.get", "anime.projects.save", "anime.projects.delete", "anime.projects.asset":
		if !allowsAnime {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 2D 动漫 / 漫剧工坊")
			return
		}
		if (action == "anime.cast.save" || action == "anime.projects.save") && releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_forbid_loopback"] = forbidLoopback
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "short_drama.create":
		if !allowedSet["short-drama-h3"] || !rec.AllowExternalAPI {
			writeJSONError(rw, http.StatusForbidden, "当前分享未授权短剧 AI 创作")
			return
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowHostAPIKeys
		scoped["_forbid_loopback"] = forbidLoopback
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "anime.director.breakdown":
		if !allowsAnime {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 2D 动漫 / 漫剧工坊")
			return
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowExternalAPI && rec.AllowHostAPIKeys
		scoped["_forbid_loopback"] = forbidLoopback
		if !rec.AllowExternalAPI {
			scoped["provider"] = "offline"
		}
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "anime.cast.generate_views", "anime.keyframe.generate", "anime.keyframe.edit":
		if !allowsAnime {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 2D 动漫 / 漫剧工坊")
			return
		}
		engine := strings.ToLower(strings.TrimSpace(shareAsString(payload["engine"])))
		isAPI := engine == "api_volcengine" || engine == "api_openai"
		hostRuntimeID := ""
		if isAPI {
			if !rec.AllowExternalAPI {
				writeJSONError(rw, http.StatusForbidden, "当前分享未开放外部官方 API 功能")
				return
			}
		} else if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		requestCtx, taskID, err := w.beginShareFashionModelTask(r.Context(), shareID, "anime-drama-2d", "", isAPI)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		defer w.finishShareFashionModelTask(taskID)
		var targetEP string
		if !isAPI {
			snap, resolvedEP, snapErr := w.fetchShareRuntimeSnapshot(requestCtx, shareID, rec)
			if snapErr != nil {
				writeBridgeErr(snapErr)
				return
			}
			if snap == nil {
				writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
				return
			}
			targetEP = resolvedEP
			rt := shareAsMap(snap["runtime"])
			if strings.TrimSpace(shareAsString(rt["state"])) != "ready" {
				writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
				return
			}
			if !runtimeExplicitlySupportsCapability(rt, "comfyui_anime_gen_task_id") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持分享动漫生成任务管理，请联系分享者升级算力服务后再试")
				return
			}
			hostRuntimeID = strings.TrimSpace(shareAsString(rt["id"]))
			if err := w.bindShareFashionModelTaskRuntime(taskID, hostRuntimeID); err != nil {
				writeBridgeErr(err)
				return
			}
			if isHostBusyWithExclusiveWorkload(rt) {
				writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作，请稍后再试")
				return
			}
		}
		if releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(requestCtx)
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowExternalAPI && rec.AllowHostAPIKeys
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			scoped["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			scoped["_share_label"] = shareTitle
		}
		scoped["_forbid_loopback"] = forbidLoopback
		scoped["_share_task_id"] = taskID
		if !isAPI {
			scoped["_share_runtime_id"] = hostRuntimeID
			attachShareEndpoint(scoped, targetEP)
		}
		if err := requestCtx.Err(); err != nil {
			writeBridgeErr(err)
			return
		}
		res, err := w.opts.CallBridge(requestCtx, action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "audio.library.list", "audio.library.save", "audio.library.update",
		"audio.library.delete", "audio.library.asset", "audio.library.import_output",
		"audio.library.apply_to_anime_cast":
		if !allowsAudioExtract && !allowsAnime && !allowsDH {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权音频素材库")
			return
		}
		if action == "audio.library.apply_to_anime_cast" && !allowsAnime {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 2D 动漫 / 漫剧工坊")
			return
		}
		importEP := ""
		if action == "audio.library.import_output" {
			outID := strings.TrimSpace(shareAsString(payload["output_id"]))
			rawInline := strings.TrimSpace(shareAsString(payload["data"]))
			if rawInline == "" {
				if status, msg := w.requireShareLiveOutput(r.Context(), shareID, outID); status != 0 {
					writeJSONError(rw, status, msg)
					return
				}
				if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
					importEP = w.shareDedicatedOwnedEndpoint(shareID)
				}
			}
		}
		if (action == "audio.library.save" || action == "audio.library.import_output") && releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		delete(scoped, "delete_drive")
		scoped["_share_id"] = shareID
		scoped["_forbid_loopback"] = forbidLoopback
		attachShareEndpoint(scoped, importEP)
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "audio.extract.capabilities":
		if !allowsAudioExtract {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权万能声音提取工作流")
			return
		}
		scoped := map[string]any{"_share_id": shareID}
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
			ownedEP := w.shareDedicatedOwnedEndpoint(shareID)
			if ownedEP == "" {
				// Dedicated share has no running GPU yet; report gpu_ready=false without probing host GPU.
				writeJSON(rw, http.StatusOK, map[string]any{
					"ok":               true,
					"gpu_ready":        false,
					"remote_supported": false,
					"hf_token_ready":   false,
					"gated_models":     []any{},
				})
				return
			}
			attachShareEndpoint(scoped, ownedEP)
		}
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "audio.extract.upload.init", "audio.extract.upload.chunk", "audio.extract.upload.finish":
		if !allowsAudioExtract {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权万能声音提取工作流")
			return
		}
		if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		uploadEP := ""
		if effectiveWorkflowShareGPUMode(rec) == WorkflowShareGPUModeDedicated {
			uploadEP = w.shareDedicatedOwnedEndpoint(shareID)
			if uploadEP == "" {
				writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
				return
			}
		}
		if action != "audio.extract.upload.init" {
			uid := strings.TrimSpace(shareAsString(payload["upload_id"]))
			if uid == "" || !w.ownsInputForShare(shareID, uid) {
				writeJSONError(rw, http.StatusForbidden, "无权操作该上传会话")
				return
			}
		}
		if releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		attachShareEndpoint(scoped, uploadEP)
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var parsed map[string]any
		if json.Unmarshal([]byte(res), &parsed) == nil && parsed != nil {
			if uid := strings.TrimSpace(shareAsString(parsed["upload_id"])); outputIDRe.MatchString(uid) {
				w.recordShareInput(shareID, uid)
			}
			if mid := strings.TrimSpace(shareAsString(parsed["media_input_id"])); outputIDRe.MatchString(mid) {
				w.recordShareInput(shareID, mid)
			}
		}
		writeRawJSON(res)
		return

	case "audio.extract.probe", "audio.extract.sam3_preview":
		if !allowsAudioExtract {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权万能声音提取工作流")
			return
		}
		mid := strings.TrimSpace(shareAsString(payload["media_input_id"]))
		if mid == "" || !w.ownsInputForShare(shareID, mid) {
			writeJSONError(rw, http.StatusForbidden, "无权解析该音视频素材")
			return
		}
		if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		requestCtx, taskID, err := w.beginShareFashionModelTask(r.Context(), shareID, "audio-extract-studio", "", false)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		defer w.finishShareFashionModelTask(taskID)
		snap, targetEP, snapErr := w.fetchShareRuntimeSnapshot(requestCtx, shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		rt := shareAsMap(snap["runtime"])
		if strings.TrimSpace(shareAsString(rt["state"])) != "ready" {
			writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
			return
		}
		if !runtimeExplicitlySupportsCapability(rt, "comfyui_audio_extract_task_id") {
			writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持分享声音提取任务管理，请联系分享者升级算力服务后再试")
			return
		}
		hostRuntimeID := strings.TrimSpace(shareAsString(rt["id"]))
		if err := w.bindShareFashionModelTaskRuntime(taskID, hostRuntimeID); err != nil {
			writeBridgeErr(err)
			return
		}
		if action == "audio.extract.sam3_preview" && isHostBusyWithExclusiveWorkload(rt) {
			writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作，请稍后再试")
			return
		}
		scoped := cloneShallowMap(payload)
		delete(scoped, "hf_token")
		scoped["_share_id"] = shareID
		scoped["_forbid_loopback"] = forbidLoopback
		scoped["_share_task_id"] = taskID
		scoped["_share_runtime_id"] = hostRuntimeID
		attachShareEndpoint(scoped, targetEP)
		if err := requestCtx.Err(); err != nil {
			writeBridgeErr(err)
			return
		}
		res, err := w.opts.CallBridge(requestCtx, action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "fashion.models.list", "fashion.models.save", "fashion.models.delete", "fashion.models.asset":
		if !allowsFashion {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 AI 模特换装工作流")
			return
		}
		if action == "fashion.models.save" && releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			scoped["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			scoped["_share_label"] = shareTitle
		}
		scoped["_forbid_loopback"] = forbidLoopback
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "fashion.model.generate_hero", "fashion.model.generate_views":
		if !allowsFashion {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 AI 模特换装工作流")
			return
		}
		engine := strings.ToLower(strings.TrimSpace(shareAsString(payload["engine"])))
		isAPI := engine == "api_volcengine" || engine == "api_openai"
		hostRuntimeID := ""
		if isAPI {
			if !rec.AllowExternalAPI {
				writeJSONError(rw, http.StatusForbidden, "当前分享未开放外部官方 API 功能")
				return
			}
		} else if status, msg := checkShareGPUAllowed(rec, false, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		requestCtx, taskID, err := w.beginShareFashionModelTask(r.Context(), shareID, "fashion-tryon-h3", "", isAPI)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		defer w.finishShareFashionModelTask(taskID)
		var fashionTargetEP string
		if !isAPI {
			snap, resolvedEP, snapErr := w.fetchShareRuntimeSnapshot(requestCtx, shareID, rec)
			if snapErr != nil {
				writeBridgeErr(snapErr)
				return
			}
			if snap == nil {
				writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
				return
			}
			fashionTargetEP = resolvedEP
			rt := shareAsMap(snap["runtime"])
			if strings.TrimSpace(shareAsString(rt["state"])) != "ready" {
				writeJSONError(rw, http.StatusBadRequest, "当前算力服务暂未就绪，请先启动云端 GPU")
				return
			}
			if !runtimeExplicitlySupportsCapability(rt, "comfyui_fashion_model_gen_task_id") {
				writeJSONError(rw, http.StatusBadRequest, "宿主机当前算力版本暂不支持分享模特生成任务管理，请联系分享者升级算力服务后再试")
				return
			}
			hostRuntimeID = strings.TrimSpace(shareAsString(rt["id"]))
			if err := w.bindShareFashionModelTaskRuntime(taskID, hostRuntimeID); err != nil {
				writeBridgeErr(err)
				return
			}
			if isHostBusyWithExclusiveWorkload(rt) {
				writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作，请稍后再试")
				return
			}
		}
		if action == "fashion.model.generate_views" && releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(requestCtx)
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowExternalAPI && rec.AllowHostAPIKeys
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			scoped["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			scoped["_share_label"] = shareTitle
		}
		scoped["_forbid_loopback"] = forbidLoopback
		scoped["_share_task_id"] = taskID
		if !isAPI {
			scoped["_share_runtime_id"] = hostRuntimeID
			attachShareEndpoint(scoped, fashionTargetEP)
		}
		if err := requestCtx.Err(); err != nil {
			writeBridgeErr(err)
			return
		}
		res, err := w.opts.CallBridge(requestCtx, action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		writeRawJSON(res)
		return

	case "fashion.tryon.run_api":
		if !allowsFashion {
			writeJSONError(rw, http.StatusForbidden, "当前分享链接未授权 AI 模特换装工作流")
			return
		}
		if !rec.AllowExternalAPI {
			writeJSONError(rw, http.StatusForbidden, "当前分享未开放外部官方 API 功能")
			return
		}
		if releaseUploadSlot == nil {
			var acquired bool
			releaseUploadSlot, acquired = w.acquireShareUploadSlot(r.Context())
			if !acquired {
				rw.Header().Set("Retry-After", "2")
				writeJSONError(rw, http.StatusTooManyRequests, "当前上传任务较多，请稍后再试")
				return
			}
			defer releaseUploadSlot()
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		scoped["_allow_host_api_keys"] = rec.AllowExternalAPI && rec.AllowHostAPIKeys
		if shareLabel := strings.TrimSpace(rec.Label); shareLabel != "" {
			scoped["_share_label"] = shareLabel
		} else if shareTitle := strings.TrimSpace(rec.Title); shareTitle != "" {
			scoped["_share_label"] = shareTitle
		}
		scoped["_forbid_loopback"] = forbidLoopback
		if v := sanitizeBoundedText(shareAsString(scoped["fashion_model_id"]), 80); v != "" {
			scoped["fashion_model_id"] = v
		} else {
			delete(scoped, "fashion_model_id")
		}
		if v := sanitizeBoundedText(shareAsString(scoped["fashion_model_name"]), 100); v != "" {
			scoped["fashion_model_name"] = v
		} else {
			delete(scoped, "fashion_model_name")
		}
		if rawPose, ok := scoped["pose_shots_json"].(string); ok {
			trimmedPose := strings.TrimSpace(rawPose)
			if trimmedPose == "" || len(trimmedPose) > 160000 {
				delete(scoped, "pose_shots_json")
			} else {
				scoped["pose_shots_json"] = trimmedPose
			}
		} else {
			delete(scoped, "pose_shots_json")
		}
		res, err := w.opts.CallBridge(r.Context(), "fashion.tryon.run_api", scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		var obj map[string]any
		if json.Unmarshal([]byte(res), &obj) == nil && obj != nil {
			tid := strings.TrimSpace(shareAsString(obj["task_id"]))
			var taskCreatedAt float64
			if tm := shareAsMap(obj["task"]); tm != nil {
				if tid == "" {
					tid = strings.TrimSpace(shareAsString(tm["id"]))
				}
				taskCreatedAt = shareAsFloat64(tm["created_at"])
				obj["task"] = sanitizeGuestTaskMap(tm)
			}
			if tid != "" {
				w.recordShareTaskWithOptions(shareID, tid, "fashion-tryon-h3", "", nil, taskCreatedAt, true, true)
			}
			if encoded, encErr := encodeJSONNoEscape(obj); encErr == nil {
				writeRawJSON(string(encoded))
				return
			}
		}
		writeRawJSON(res)
		return

	case "share.gpu.settings":
		if status, msg := checkShareGPUAllowed(rec, true, true); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		nextGPU := rec.PreferredGPU
		nextIdle := normalizeWorkflowShareIdleMinutes(rec.IdleMinutes)
		nextMode := normalizeWorkflowShareReleaseMode(rec.ReleaseMode, rec.CULimit)
		allowedGPUs := effectiveWorkflowShareAllowedGPUs(rec.AllowedGPUs)

		if rawGPU, has := payload["gpu"]; has && rawGPU != nil {
			gpuStr, ok := rawGPU.(string)
			if !ok {
				writeJSONError(rw, http.StatusBadRequest, "GPU 型号参数格式无效")
				return
			}
			if strings.TrimSpace(gpuStr) != "" {
				g, valid := canonicalWorkflowShareGPU(gpuStr)
				if !valid || !stringSliceContains(allowedGPUs, g) {
					writeJSONError(rw, http.StatusForbidden, "当前分享不允许选择该 GPU 型号")
					return
				}
				nextGPU = g
			}
		}
		if rawIdle, has := payload["idle_minutes"]; has && rawIdle != nil {
			if _, isBool := rawIdle.(bool); isBool {
				writeJSONError(rw, http.StatusBadRequest, "空闲释放时长格式无效")
				return
			}
			fVal, ok := shareAsFiniteFloat(rawIdle)
			if !ok || math.Trunc(fVal) != fVal || fVal < 1 || fVal > 240 {
				writeJSONError(rw, http.StatusBadRequest, "空闲释放时长需为 1 至 240 分钟之间的整数")
				return
			}
			nextIdle = int(fVal)
		}
		if rawMode, has := payload["release_mode"]; has && rawMode != nil {
			modeStr, ok := rawMode.(string)
			if !ok {
				writeJSONError(rw, http.StatusBadRequest, "释放模式参数格式无效")
				return
			}
			modeLower := strings.ToLower(strings.TrimSpace(modeStr))
			if modeLower != "idle" && modeLower != "never" {
				writeJSONError(rw, http.StatusBadRequest, "不支持的释放模式")
				return
			}
			if modeLower == "never" && rec.CULimit <= 0 {
				writeJSONError(rw, http.StatusBadRequest, "未设置 CU 配额上限时不允许开启长期不释放")
				return
			}
			nextMode = modeLower
		}

		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		cur, ok := w.workflowShares[shareID]
		if !ok || cur.RevokedAt > 0 {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, http.StatusUnauthorized, "分享会话已失效")
			return
		}
		cur.PreferredGPU = nextGPU
		cur.IdleMinutes = nextIdle
		cur.ReleaseMode = nextMode
		w.workflowShares[shareID] = cur
		w.ensureShareGPULifecycleLocked()
		ownedEndpoints := w.shareOwnedEndpointsLocked(shareID)
		for _, endpoint := range ownedEndpoints {
			delete(w.sharePolicySynced, endpoint)
		}
		w.mu.Unlock()
		if err := w.persistWorkflowShares(); err != nil {
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, http.StatusInternalServerError, "保存算力设置失败")
			return
		}
		w.workflowShareOpMu.Unlock()

		applied := len(ownedEndpoints) > 0
		if err := w.syncSharePendingPolicy(r.Context(), shareID); err != nil {
			writeBridgeErr(err)
			return
		}
		for _, endpoint := range ownedEndpoints {
			if err := w.syncSharePolicy(r.Context(), endpoint); err != nil {
				writeBridgeErr(err)
				return
			}
			w.mu.RLock()
			synced := w.sharePolicySynced[endpoint]
			w.mu.RUnlock()
			applied = applied && synced
		}
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
		writeJSON(rw, http.StatusOK, map[string]any{
			"ok":            true,
			"applied":       applied,
			"preferred_gpu": nextGPU,
			"idle_minutes":  nextIdle,
			"release_mode":  nextMode,
		})
		return

	case "runtime.start":
		if status, msg := checkShareGPUAllowed(rec, true, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		snap, ownedEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		rt := shareAsMap(snap["runtime"])
		if ownedEP != "" && strings.TrimSpace(shareAsString(rt["state"])) == "ready" {
			// Enforce max 1 dedicated GPU per share by reusing this share's own running instance.
			writeJSON(rw, http.StatusOK, map[string]any{
				"ok":     true,
				"reused": true,
			})
			return
		}
		if _, running := shareSnapshotOperation(snap); running {
			writeJSONError(rw, http.StatusConflict, "当前正有另一台云端算力正在启动或释放，请稍后再试")
			return
		}
		if !shareAsBool(shareAsMap(snap["account"])["logged_in"]) {
			writeJSONError(rw, http.StatusBadRequest, "宿主机尚未登录云端算力账号，请联系分享者登录")
			return
		}

		allowedGPUs := effectiveWorkflowShareAllowedGPUs(rec.AllowedGPUs)
		chosenGPU := strings.ToUpper(strings.TrimSpace(shareAsString(payload["gpu"])))
		if chosenGPU == "" {
			chosenGPU = rec.PreferredGPU
		}
		if chosenGPU == "" {
			hostDef := strings.ToUpper(strings.TrimSpace(shareAsString(shareAsMap(snap["settings"])["gpu"])))
			if hostDef != "" && stringSliceContains(allowedGPUs, hostDef) {
				chosenGPU = hostDef
			} else if len(allowedGPUs) > 0 {
				chosenGPU = allowedGPUs[0]
			} else {
				chosenGPU = "T4"
			}
		}
		if g, valid := canonicalWorkflowShareGPU(chosenGPU); !valid || !stringSliceContains(allowedGPUs, g) {
			writeJSONError(rw, http.StatusForbidden, "当前分享不允许选择该 GPU 型号")
			return
		} else {
			chosenGPU = g
		}

		releaseMode := normalizeWorkflowShareReleaseMode(rec.ReleaseMode, rec.CULimit)
		if rawMode := strings.ToLower(strings.TrimSpace(shareAsString(payload["release_mode"]))); rawMode != "" {
			if rawMode != "idle" && rawMode != "never" {
				writeJSONError(rw, http.StatusBadRequest, "不支持的释放模式")
				return
			}
			if rawMode == "never" && rec.CULimit <= 0 {
				writeJSONError(rw, http.StatusBadRequest, "未设置 CU 配额上限时不允许开启长期不释放")
				return
			}
			releaseMode = rawMode
		}
		idleMinutes := normalizeWorkflowShareIdleMinutes(rec.IdleMinutes)
		if rawIdle, hasIdle := payload["idle_minutes"]; hasIdle && rawIdle != nil {
			if fVal, ok := shareAsFiniteFloat(rawIdle); ok && math.Trunc(fVal) == fVal && fVal >= 1 && fVal <= 240 {
				idleMinutes = int(fVal)
			} else {
				writeJSONError(rw, http.StatusBadRequest, "空闲释放时长需为 1 至 240 分钟之间的整数")
				return
			}
		}

		tokenBytes := make([]byte, 16)
		if _, err := rand.Read(tokenBytes); err != nil {
			writeBridgeErr(err)
			return
		}
		startToken := hex.EncodeToString(tokenBytes)
		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		w.ensureShareGPULifecycleLocked()
		cur, ok := w.workflowShares[shareID]
		if !ok || cur.RevokedAt > 0 || cur.DeleteRequested || w.closed {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, http.StatusUnauthorized, "分享会话已失效")
			return
		}
		if status, msg := checkShareGPUAllowed(cur, true, false); status != 0 {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, status, msg)
			return
		}
		if len(w.shareGPUStarts) > 0 || w.gpuStartShareID != "" {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, http.StatusConflict, "已有云端算力启动请求正在确认，请稍候")
			return
		}
		if w.shareHasGPULocked(shareID) {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, http.StatusConflict, "当前分享已绑定运行中的云端算力实例")
			return
		}
		if !stringSliceContains(effectiveWorkflowShareAllowedGPUs(cur.AllowedGPUs), chosenGPU) || (releaseMode == "never" && cur.CULimit <= 0) {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			writeJSONError(rw, http.StatusForbidden, "分享算力权限已更新，请刷新后重试")
			return
		}
		cur.PreferredGPU, cur.IdleMinutes, cur.ReleaseMode = chosenGPU, idleMinutes, releaseMode
		w.workflowShares[shareID] = cur
		w.shareGPUStarts[startToken] = colabOneShareGPUStart{ShareID: shareID}
		w.gpuStartShareID, w.gpuStartToken = shareID, startToken
		w.mu.Unlock()
		persistErr := w.persistWorkflowShares()
		if persistErr != nil {
			w.mu.Lock()
			w.forgetShareGPUStartLocked(startToken)
			w.mu.Unlock()
		}
		w.workflowShareOpMu.Unlock()
		if persistErr != nil {
			writeBridgeErr(persistErr)
			return
		}

		rawStart, err := w.opts.CallBridge(r.Context(), "runtime.start", map[string]any{
			"gpu": chosenGPU, "_share_release_mode": releaseMode, "_share_idle_minutes": idleMinutes,
			"_share_id": shareID, "_share_start_token": startToken,
			"_share_cu_limit": cur.CULimit, "_share_cu_remaining": math.Max(0, cur.CULimit-cur.CUUsed), "_share_quota_version": cur.QuotaVersion,
		})
		var startResult map[string]any
		if err == nil && (json.Unmarshal([]byte(rawStart), &startResult) != nil || !shareAsBool(startResult["started"])) {
			err = errors.New("云端算力启动请求未受理")
		}
		w.mu.Lock()
		if err != nil {
			w.forgetShareGPUStartLocked(startToken)
		} else if pending, exists := w.shareGPUStarts[startToken]; exists {
			pending.Accepted = true
			pending.AcceptedAt = float64(w.now().UnixNano()) / 1e9
			w.shareGPUStarts[startToken] = pending
		}
		w.mu.Unlock()
		_ = w.persistWorkflowShares()
		if err != nil {
			writeBridgeErr(err)
			return
		}
		policyCtx, cancelPolicy := context.WithTimeout(context.Background(), 15*time.Second)
		policyErr := w.syncSharePendingPolicy(policyCtx, shareID)
		cancelPolicy()
		if policyErr != nil {
			w.mu.Lock()
			if current, exists := w.workflowShares[shareID]; exists {
				current.StopGPURequested = true
				w.workflowShares[shareID] = current
			}
			w.mu.Unlock()
			_ = w.persistWorkflowShares()
			stopCtx, cancelStop := context.WithTimeout(context.Background(), 15*time.Second)
			_, _, _ = w.stopShareActiveResources(stopCtx, shareID, true, true, true, "启动后的分享配额保护未确认，正在停止算力")
			cancelStop()
			writeBridgeErr(policyErr)
			return
		}
		w.logActivity(fmt.Sprintf("工作流分享 %s 发起启动云端 GPU（%s）", shareID, chosenGPU), "info")
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
		writeJSON(rw, http.StatusOK, map[string]any{
			"ok":      true,
			"started": true,
			"gpu":     chosenGPU,
		})
		return

	case "runtime.start.cancel":
		if status, msg := checkShareGPUAllowed(rec, true, true); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		if !gpuStarting || gpuStartToken == "" {
			writeJSONError(rw, http.StatusForbidden, "仅可取消当前分享发起的算力分配")
			return
		}
		if _, err := w.opts.CallBridge(r.Context(), "runtime.start.cancel", map[string]any{"_share_start_token": gpuStartToken}); err != nil {
			writeBridgeErr(err)
			return
		}
		writeJSON(rw, http.StatusOK, map[string]any{"ok": true})
		return

	case "runtime.release":
		if status, msg := checkShareGPUAllowed(rec, true, true); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		snap, ownedEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		rt := shareAsMap(snap["runtime"])
		rtState := strings.TrimSpace(shareAsString(rt["state"]))
		rtID := strings.TrimSpace(shareAsString(rt["id"]))
		if rtState != "ready" || rtID == "" || ownedEP == "" || rtID != ownedEP || !w.ownsShareGPU(shareID, rtID) {
			writeJSONError(rw, http.StatusForbidden, "当前 GPU 并非由本分享启动，访客无权停止宿主机算力")
			return
		}
		if isHostBusyWithExclusiveWorkload(rt) {
			writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可停止")
			return
		}
		for _, rawTask := range shareAsSlice(rt["tasks"]) {
			tm := shareAsMap(rawTask)
			if tm == nil || shareAsBool(tm["local_api"]) {
				continue
			}
			st := strings.ToLower(strings.TrimSpace(shareAsString(tm["state"])))
			if st != "running" && st != "queued" {
				continue
			}
			tid := strings.TrimSpace(shareAsString(tm["id"]))
			if !w.ownsTaskForShare(shareID, tid) {
				writeJSONError(rw, http.StatusConflict, "当前算力正有其他任务运行，暂不可停止")
				return
			}
		}
		if _, err := w.opts.CallBridge(r.Context(), "runtime.release", map[string]any{
			"endpoint":                 rtID,
			"_share_skip_force_prompt": true,
		}); err != nil {
			writeBridgeErr(err)
			return
		}
		w.logActivity(fmt.Sprintf("工作流分享 %s 主动停止了其启动的云端 GPU 实例", shareID), "info")
		writeJSON(rw, http.StatusOK, map[string]any{"ok": true})
		return

	case "comfyui.auto_release":
		if status, msg := checkShareGPUAllowed(rec, true, false); status != 0 {
			writeJSONError(rw, status, msg)
			return
		}
		if !w.shareHasGPU(shareID) {
			writeJSONError(rw, http.StatusForbidden, "仅本分享启动的 GPU 实例支持设置完成后自动释放")
			return
		}
		enabledVal, okBool := payload["enabled"].(bool)
		if !okBool {
			writeJSONError(rw, http.StatusBadRequest, "自动释放开关参数不合法")
			return
		}
		snap, ownedEP, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
		if snapErr != nil {
			writeBridgeErr(snapErr)
			return
		}
		if snap == nil {
			writeJSONError(rw, http.StatusServiceUnavailable, "无法确认宿主机当前运行状态，请稍后再试")
			return
		}
		rt := shareAsMap(snap["runtime"])
		rtState := strings.TrimSpace(shareAsString(rt["state"]))
		rtID := strings.TrimSpace(shareAsString(rt["id"]))
		if rtState != "ready" || rtID == "" || ownedEP == "" || rtID != ownedEP || !w.ownsShareGPU(shareID, rtID) {
			writeJSONError(rw, http.StatusForbidden, "仅本分享启动的 GPU 实例支持设置完成后自动释放")
			return
		}
		if isHostBusyWithExclusiveWorkload(rt) {
			writeJSONError(rw, http.StatusConflict, "云端算力当前正忙，暂不可执行该操作")
			return
		}
		if enabledVal && !shareAsBool(shareAsMap(rt["drive"])["connected"]) {
			writeJSONError(rw, http.StatusBadRequest, "宿主机尚未连接云盘，暂不可开启完成后自动释放")
			return
		}
		autoRelPayload := map[string]any{
			"enabled": enabledVal,
		}
		attachShareEndpoint(autoRelPayload, rtID)
		res, err := w.opts.CallBridge(r.Context(), "comfyui.auto_release", autoRelPayload)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		out := map[string]any{"enabled": enabledVal, "state": "idle"}
		var arMap map[string]any
		if json.Unmarshal([]byte(res), &arMap) == nil && arMap != nil {
			out["enabled"] = shareAsBool(arMap["enabled"])
			if st := strings.TrimSpace(shareAsString(arMap["state"])); st != "" {
				out["state"] = st
			}
			if msg := strings.TrimSpace(shareAsString(arMap["message"])); msg != "" && !containsGuestSensitiveBridgeHint(msg) {
				out["message"] = msg
			}
		}
		writeJSON(rw, http.StatusOK, out)
		return

	case "workflow.presets.list", "workflow.presets.save", "workflow.presets.delete":
		if action == "workflow.presets.save" {
			wfID := strings.TrimSpace(shareAsString(payload["workflow_id"]))
			if wfID == "" || !allowedSet[wfID] {
				writeJSONError(rw, http.StatusForbidden, "当前分享未授权保存该工作流的配置模板")
				return
			}
		} else if action == "workflow.presets.list" {
			if wfID := strings.TrimSpace(shareAsString(payload["workflow_id"])); wfID != "" && !allowedSet[wfID] {
				writeJSONError(rw, http.StatusForbidden, "当前分享未授权访问该工作流的配置模板")
				return
			}
		}
		scoped := cloneShallowMap(payload)
		scoped["_share_id"] = shareID
		res, err := w.opts.CallBridge(r.Context(), action, scoped)
		if err != nil {
			writeBridgeErr(err)
			return
		}
		if action == "workflow.presets.list" || action == "workflow.presets.save" || action == "workflow.presets.delete" {
			var parsed map[string]any
			if json.Unmarshal([]byte(res), &parsed) == nil && parsed != nil {
				if rawPresets, has := parsed["presets"]; has {
					filtered := make([]any, 0)
					for _, rawItem := range shareAsSlice(rawPresets) {
						pm := shareAsMap(rawItem)
						if pm == nil {
							continue
						}
						if wfID := strings.TrimSpace(shareAsString(pm["workflow_id"])); allowedSet[wfID] {
							filtered = append(filtered, pm)
						}
					}
					parsed["presets"] = filtered
					writeJSON(rw, http.StatusOK, parsed)
					return
				}
			}
		}
		writeRawJSON(res)
		return

	default:
		writeJSONError(rw, http.StatusForbidden, "该操作在工作流分享模式下不可用")
		return
	}
}

func (w *ColabOneWebConsole) handleShareOutputMedia(rw http.ResponseWriter, r *http.Request, shareID, id string) {
	rw.Header().Set("Cross-Origin-Resource-Policy", "same-origin")
	if !isSameOriginDownloadRequest(r) {
		writeHeadAwareJSONError(rw, r, http.StatusForbidden, "跨源请求已被拒绝")
		return
	}
	if status, msg := w.requireShareLiveOutput(r.Context(), shareID, id); status != 0 {
		writeHeadAwareJSONError(rw, r, status, msg)
		return
	}
	if w.opts.ServeShareOutputMedia != nil {
		if !outputIDRe.MatchString(id) {
			writeHeadAwareJSONError(rw, r, http.StatusBadRequest, "输出文件 ID 无效")
			return
		}
		w.opts.ServeShareOutputMedia(r.Context(), rw, r, id)
		return
	}
	w.handleOutputMedia(rw, r, id)
}

func (w *ColabOneWebConsole) handleShareOutputDownload(rw http.ResponseWriter, r *http.Request, shareID, id string) {
	w.handleShareOutputDownloadWithSession(rw, r, shareID, "", id)
}

func (w *ColabOneWebConsole) handleShareOutputDownloadWithSession(rw http.ResponseWriter, r *http.Request, shareID, sessionID, id string) {
	ipInfo := w.resolveClientIPInfo(r)
	device := parseUserAgentDeviceLabel(r.UserAgent())
	if !isSameOriginDownloadRequest(r) {
		writeHeadAwareJSONError(rw, r, http.StatusForbidden, "跨源请求已被拒绝")
		return
	}
	w.mu.RLock()
	rec, exists := w.workflowShares[shareID]
	owner := w.shareOutputOwners[strings.ToLower(strings.TrimSpace(id))]
	w.mu.RUnlock()
	if !exists || rec.RevokedAt > 0 {
		writeHeadAwareJSONError(rw, r, http.StatusUnauthorized, "分享会话已失效")
		return
	}
	if !rec.AllowDownloadOutput {
		if r.Method != http.MethodHead {
			w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
				Actor:     "guest",
				Category:  "output",
				Action:    "output.download",
				Outcome:   "blocked",
				SessionID: sessionID,
				ClientIP:  ipInfo.IP,
				IPSource:  ipInfo.Source,
				Country:   ipInfo.Country,
				Device:    device,
				Summary:   fmt.Sprintf("尝试下载作品 %s 被拒绝", shortShareObjectID(id)),
				Detail:    "当前分享未开放作品下载权限",
				OutputID:  id,
			})
		}
		writeHeadAwareJSONError(rw, r, http.StatusForbidden, "当前分享未开放作品下载权限")
		return
	}
	if status, msg := w.requireShareLiveOutput(r.Context(), shareID, id); status != 0 {
		writeHeadAwareJSONError(rw, r, status, msg)
		return
	}
	if r.Method != http.MethodHead {
		label := strings.TrimSpace(owner.Filename)
		if label == "" {
			label = shortShareObjectID(id)
		}
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:     "guest",
			Category:  "output",
			Action:    "output.download",
			Outcome:   "ok",
			SessionID: sessionID,
			ClientIP:  ipInfo.IP,
			IPSource:  ipInfo.Source,
			Country:   ipInfo.Country,
			Device:    device,
			Summary:   fmt.Sprintf("下载作品：%s", label),
			OutputID:  id,
		})
	}
	w.handleOutputDownloadWithOptions(rw, r, id, true)
}

// --- Small Internal Utilities ---

func runtimeSupportsCapability(rt map[string]any, capName string) bool {
	caps := shareAsSlice(rt["capabilities"])
	if len(caps) == 0 {
		return true
	}
	for _, raw := range caps {
		if strings.TrimSpace(shareAsString(raw)) == capName {
			return true
		}
	}
	return false
}

func runtimeExplicitlySupportsCapability(rt map[string]any, capName string) bool {
	caps := shareAsSlice(rt["capabilities"])
	if len(caps) == 0 {
		return false
	}
	for _, raw := range caps {
		if strings.TrimSpace(shareAsString(raw)) == capName {
			return true
		}
	}
	return false
}

func guestRequestUsesFashionPoseStudio(payload map[string]any) bool {
	if overrides := shareAsMap(payload["overrides"]); overrides != nil {
		if strings.TrimSpace(shareAsString(overrides["pipeline.pose_shots"])) != "" {
			return true
		}
		if strings.EqualFold(strings.TrimSpace(shareAsString(overrides["pipeline.shot_pack"])), "kids_4") {
			return true
		}
	}
	if inputs := shareAsMap(payload["inputs"]); inputs != nil {
		for k, v := range inputs {
			if (strings.HasPrefix(k, "pipeline.pose_ref_") || strings.HasPrefix(k, "pipeline.pose_3d_")) && strings.TrimSpace(shareAsString(v)) != "" {
				return true
			}
		}
	}
	return false
}

func guestRequestUsesFashionPose3d(payload map[string]any) bool {
	if inputs := shareAsMap(payload["inputs"]); inputs != nil {
		for k, v := range inputs {
			if strings.HasPrefix(k, "pipeline.pose_3d_") && strings.TrimSpace(shareAsString(v)) != "" {
				return true
			}
		}
	}
	if overrides := shareAsMap(payload["overrides"]); overrides != nil {
		raw := strings.TrimSpace(shareAsString(overrides["pipeline.pose_shots"]))
		if raw != "" {
			var items []json.RawMessage
			if err := json.Unmarshal([]byte(raw), &items); err == nil {
				for _, rawItem := range items {
					var shot struct {
						Kind string `json:"kind"`
					}
					if json.Unmarshal(rawItem, &shot) == nil && strings.EqualFold(strings.TrimSpace(shot.Kind), "pose3d") {
						return true
					}
				}
			}
		}
	}
	return false
}

func (w *ColabOneWebConsole) acquireShareUploadSlot(ctx context.Context) (func(), bool) {
	if ctx != nil && ctx.Err() != nil {
		return nil, false
	}
	sem := w.shareUploadSem
	if sem == nil {
		return func() {}, true
	}
	select {
	case sem <- struct{}{}:
		var once sync.Once
		return func() {
			once.Do(func() {
				<-sem
			})
		}, true
	default:
		return nil, false
	}
}

func isHostLiveStudioRunning(rt map[string]any) bool {
	return shareAsBool(shareAsMap(rt["live_studio"])["running"])
}

func isHostLLMLoaded(rt map[string]any) bool {
	return strings.TrimSpace(shareAsString(rt["loaded_model"])) != ""
}

func isHostBusyWithExclusiveWorkload(rt map[string]any) bool {
	return isHostLiveStudioRunning(rt) || isHostLLMLoaded(rt)
}

func isHostAutoReleaseArmed(rt map[string]any) bool {
	ar := shareAsMap(shareAsMap(rt["comfyui"])["auto_release"])
	if ar == nil {
		return false
	}
	if shareAsBool(ar["enabled"]) {
		return true
	}
	switch strings.ToLower(strings.TrimSpace(shareAsString(ar["state"]))) {
	case "armed", "syncing", "releasing", "released":
		return true
	default:
		return false
	}
}

type colabOneActiveComfyTask struct {
	id        string
	state     string
	queuePos  int
	createdAt float64
}

func sortActiveComfyTasks(items []colabOneActiveComfyTask) {
	sort.Slice(items, func(i, j int) bool {
		a, b := items[i], items[j]
		aRunning := a.state == "running"
		bRunning := b.state == "running"
		if aRunning != bRunning {
			return aRunning
		}
		if !aRunning && !bRunning {
			if a.queuePos > 0 && b.queuePos > 0 && a.queuePos != b.queuePos {
				return a.queuePos < b.queuePos
			}
			if (a.queuePos > 0) != (b.queuePos > 0) {
				return a.queuePos > 0
			}
		}
		if a.createdAt != b.createdAt {
			return a.createdAt < b.createdAt
		}
		return a.id < b.id
	})
}

func containsGuestSensitiveBridgeHint(msg string) bool {
	if guestHostUnixPathRe.MatchString(msg) || guestHostWinPathRe.MatchString(msg) || guestSensitiveTokenRe.MatchString(msg) {
		return true
	}
	lower := strings.ToLower(msg)
	for _, hostHint := range []string{
		"立即热更新",
		"热更新服务",
		"热更新",
		"google 云盘",
		"云盘凭据",
		"授权与挂载",
		"my drive",
		"colabone_drive",
		"google drive",
		"drive_file_id",
		"drive_path",
		"实时演播",
		"live_studio",
		"live studio",
		"loaded_model",
		"authorization:",
		"token=",
		"traceback (most recent",
		"http://127.0.0.1",
		"http://localhost",
	} {
		if strings.Contains(lower, hostHint) {
			return true
		}
	}
	return false
}

func sanitizeGuestBridgeError(raw string) string {
	msg := strings.TrimSpace(raw)
	if msg == "" || containsGuestSensitiveBridgeHint(msg) {
		return "操作暂时不可用，请联系分享者检查云端服务状态"
	}
	return msg
}

func sanitizeGuestDriveExportError(raw string) string {
	msg := strings.TrimSpace(raw)
	if msg == "" || containsGuestSensitiveBridgeHint(msg) {
		return "当前暂无法保存到宿主云盘，请联系分享者检查云盘状态"
	}
	return msg
}

func sanitizeGuestTtsPreviewMap(src map[string]any) map[string]any {
	out := make(map[string]any, len(guestAllowedTtsPreviewFields))
	for _, k := range guestAllowedTtsPreviewFields {
		if v, ok := src[k]; ok {
			out[k] = v
		}
	}
	return out
}

func shareAsFiniteFloat(v any) (float64, bool) {
	switch n := v.(type) {
	case float64:
		if math.IsNaN(n) || math.IsInf(n, 0) {
			return 0, false
		}
		return n, true
	case float32:
		f := float64(n)
		if math.IsNaN(f) || math.IsInf(f, 0) {
			return 0, false
		}
		return f, true
	case int64:
		return float64(n), true
	case int:
		return float64(n), true
	case json.Number:
		f, err := n.Float64()
		if err != nil || math.IsNaN(f) || math.IsInf(f, 0) {
			return 0, false
		}
		return f, true
	default:
		return 0, false
	}
}

func validateGuestWorkflowOverrides(rawOverrides any, targetWF map[string]any) error {
	if rawOverrides == nil {
		return nil
	}
	overridesMap, ok := rawOverrides.(map[string]any)
	if !ok {
		return errors.New("工作流参数格式无效")
	}
	if len(overridesMap) == 0 {
		return nil
	}
	if targetWF == nil {
		return errors.New("无法校验工作流参数，请稍后再试")
	}
	fieldsByKey := make(map[string]map[string]any)
	for _, rawField := range shareAsSlice(targetWF["fields"]) {
		fm := shareAsMap(rawField)
		if fm == nil {
			continue
		}
		if key := strings.TrimSpace(shareAsString(fm["key"])); key != "" {
			fieldsByKey[key] = fm
		}
	}
	for k, v := range overridesMap {
		fieldDef, declared := fieldsByKey[k]
		if !declared {
			return errors.New("包含未声明的工作流参数")
		}
		ft := strings.ToLower(strings.TrimSpace(shareAsString(fieldDef["field_type"])))
		switch ft {
		case "image", "audio":
			return errors.New("媒体素材参数必须通过已上传素材传入")
		case "boolean":
			if _, ok := v.(bool); !ok {
				return errors.New("布尔参数格式无效")
			}
		case "integer":
			if _, isBool := v.(bool); isBool {
				return errors.New("整数参数格式无效")
			}
			fVal, okNum := shareAsFiniteFloat(v)
			if !okNum || math.Trunc(fVal) != fVal {
				return errors.New("整数参数格式无效")
			}
			if minRaw, hasMin := fieldDef["min_value"]; hasMin && minRaw != nil {
				if minVal, okMin := shareAsFiniteFloat(minRaw); okMin && fVal < minVal {
					return errors.New("整数参数超出允许范围")
				}
			}
			if maxRaw, hasMax := fieldDef["max_value"]; hasMax && maxRaw != nil {
				if maxVal, okMax := shareAsFiniteFloat(maxRaw); okMax && fVal > maxVal {
					return errors.New("整数参数超出允许范围")
				}
			}
		case "number":
			if _, isBool := v.(bool); isBool {
				return errors.New("数值参数格式无效")
			}
			fVal, okNum := shareAsFiniteFloat(v)
			if !okNum {
				return errors.New("数值参数格式无效")
			}
			if minRaw, hasMin := fieldDef["min_value"]; hasMin && minRaw != nil {
				if minVal, okMin := shareAsFiniteFloat(minRaw); okMin && fVal < minVal {
					return errors.New("数值参数超出允许范围")
				}
			}
			if maxRaw, hasMax := fieldDef["max_value"]; hasMax && maxRaw != nil {
				if maxVal, okMax := shareAsFiniteFloat(maxRaw); okMax && fVal > maxVal {
					return errors.New("数值参数超出允许范围")
				}
			}
		case "select":
			sVal, okStr := v.(string)
			if !okStr || !utf8.ValidString(sVal) {
				return errors.New("选项参数格式无效")
			}
			opts := shareAsSlice(fieldDef["options"])
			matchedOpt := false
			for _, rawOpt := range opts {
				if shareAsString(rawOpt) == sVal {
					matchedOpt = true
					break
				}
			}
			if !matchedOpt {
				if k == "pipeline.voice_preset" {
					if !workflowShareVoicePresetRe.MatchString(sVal) {
						return errors.New("选项参数不在允许范围内")
					}
				} else if len(opts) > 0 {
					return errors.New("选项参数不在允许范围内")
				} else if utf8.RuneCountInString(sVal) > 160 {
					return errors.New("选项参数长度超出限制")
				}
			}
		case "text", "textarea":
			sVal, okStr := v.(string)
			if !okStr || !utf8.ValidString(sVal) {
				return errors.New("文本参数格式无效")
			}
			if utf8.RuneCountInString(sVal) > maxGuestOverrideStringRunes {
				return errors.New("文本参数长度超出限制")
			}
		default:
			return errors.New("不支持的工作流参数类型")
		}
	}
	return nil
}

func sanitizeGuestTaskMap(src map[string]any) map[string]any {
	out := make(map[string]any, len(guestAllowedTaskFields))
	for _, k := range guestAllowedTaskFields {
		if v, ok := src[k]; ok {
			if k == "error" {
				if s, okStr := v.(string); okStr && strings.TrimSpace(s) != "" {
					out[k] = sanitizeGuestBridgeError(s)
					continue
				}
			}
			out[k] = v
		}
	}
	return out
}

func cloneShallowMap(src map[string]any) map[string]any {
	out := make(map[string]any, len(src))
	for k, v := range src {
		out[k] = v
	}
	return out
}

func shareAsMap(v any) map[string]any {
	if m, ok := v.(map[string]any); ok {
		return m
	}
	return nil
}

func shareAsSlice(v any) []any {
	if s, ok := v.([]any); ok {
		return s
	}
	return nil
}

func shareAsString(v any) string {
	if s, ok := v.(string); ok {
		return s
	}
	return ""
}

func shareAsBool(v any) bool {
	if b, ok := v.(bool); ok {
		return b
	}
	return false
}

func shareAsFloat64(v any) float64 {
	switch n := v.(type) {
	case float64:
		return n
	case int64:
		return float64(n)
	case int:
		return float64(n)
	case json.Number:
		if f, err := n.Float64(); err == nil {
			return f
		}
	}
	return 0
}

func stringSliceContains(items []string, target string) bool {
	for _, item := range items {
		if item == target {
			return true
		}
	}
	return false
}

func encodeJSONNoEscape(v any) ([]byte, error) {
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(v); err != nil {
		return nil, err
	}
	return bytes.TrimSuffix(buf.Bytes(), []byte{'\n'}), nil
}

// --- Host Authenticated Web Console HTTP Handlers ---

func (w *ColabOneWebConsole) handleHostWorkflowSharesList(rw http.ResponseWriter, r *http.Request) {
	writeJSON(rw, http.StatusOK, w.workflowSharesStateForRequest(r))
}

func (w *ColabOneWebConsole) handleHostWorkflowShareCreate(rw http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(rw, r.Body, maxWorkflowShareCreateBodyBytes)
	dec := json.NewDecoder(r.Body)
	var req ColabOneWorkflowShareCreateRequest
	if err := dec.Decode(&req); err != nil {
		var maxErr *http.MaxBytesError
		if errors.As(err, &maxErr) {
			writeJSONError(rw, http.StatusRequestEntityTooLarge, "请求体超出限制")
			return
		}
		writeJSONError(rw, http.StatusBadRequest, "请求格式无效")
		return
	}
	if err := dec.Decode(&struct{}{}); !errors.Is(err, io.EOF) {
		writeJSONError(rw, http.StatusBadRequest, "请求格式无效")
		return
	}
	summary, err := w.createWorkflowShareForRequest(req, r)
	if err != nil {
		status := http.StatusBadRequest
		if errors.Is(err, errWebConsoleClosed) {
			status = http.StatusServiceUnavailable
		}
		writeJSONError(rw, status, err.Error())
		return
	}
	writeJSON(rw, http.StatusOK, summary)
}

func (w *ColabOneWebConsole) handleHostWorkflowShareRevoke(rw http.ResponseWriter, r *http.Request, shareID string) {
	state, err := w.revokeWorkflowShareForRequest(shareID, r)
	if err != nil {
		status := http.StatusBadRequest
		if errors.Is(err, errWebConsoleClosed) {
			status = http.StatusServiceUnavailable
		} else if strings.Contains(err.Error(), "未找到") {
			status = http.StatusNotFound
		}
		writeJSONError(rw, status, err.Error())
		return
	}
	writeJSON(rw, http.StatusOK, state)
}

func (w *ColabOneWebConsole) handleHostWorkflowShareDelete(rw http.ResponseWriter, r *http.Request, shareID string) {
	state, err := w.deleteWorkflowShareForRequest(shareID, r)
	if err != nil {
		status := http.StatusBadRequest
		if errors.Is(err, errWebConsoleClosed) {
			status = http.StatusServiceUnavailable
		} else if strings.Contains(err.Error(), "未找到") {
			status = http.StatusNotFound
		}
		writeJSONError(rw, status, err.Error())
		return
	}
	writeJSON(rw, http.StatusOK, state)
}

func (w *ColabOneWebConsole) ownsEpisodeMediaRef(shareID, ref string) bool {
	ref = strings.TrimSpace(ref)
	if ref == "" || strings.HasPrefix(ref, "input:") {
		return true
	}
	if !strings.HasPrefix(ref, "input_id:") {
		return false
	}
	id := strings.TrimSpace(strings.TrimPrefix(ref, "input_id:"))
	return id != "" && w.ownsInputForShare(shareID, id)
}

func (w *ColabOneWebConsole) ownsEpisodeJSONInputIDTokens(shareID, raw string) bool {
	if strings.TrimSpace(raw) == "" {
		return false
	}
	var tree any
	if json.Unmarshal([]byte(raw), &tree) != nil {
		return false
	}
	var walk func(node any) bool
	walk = func(node any) bool {
		switch v := node.(type) {
		case string:
			trimmed := strings.TrimSpace(v)
			if len(trimmed) >= len("input_id:") && strings.EqualFold(trimmed[:len("input_id:")], "input_id:") {
				id := strings.TrimSpace(trimmed[len("input_id:"):])
				return id != "" && w.ownsInputForShare(shareID, id)
			}
			return true
		case []any:
			for _, item := range v {
				if !walk(item) {
					return false
				}
			}
			return true
		case map[string]any:
			for _, val := range v {
				if !walk(val) {
					return false
				}
			}
			return true
		default:
			return true
		}
	}
	return walk(tree)
}

// Check direct media IDs beyond the ordinary 32 request slots as well.
func (w *ColabOneWebConsole) ownsDramaReferences(shareID, raw string) bool {
	var episode struct {
		Shots []struct {
			Frame        string   `json:"start_keyframe"`
			End          string   `json:"end_keyframe"`
			Scene        string   `json:"scene_image"`
			Cast         []string `json:"cast_images"`
			MotionSheets []string `json:"motion_sheets"`
		} `json:"shots"`
		Subtitles *struct {
			Style struct {
				CustomFont string `json:"custom_font"`
			} `json:"style"`
		} `json:"subtitles"`
	}
	if json.Unmarshal([]byte(raw), &episode) != nil || len(episode.Shots) == 0 {
		return false
	}
	for _, shot := range episode.Shots {
		refs := make([]string, 0, len(shot.Cast)+len(shot.MotionSheets)+3)
		refs = append(refs, shot.Cast...)
		refs = append(refs, shot.MotionSheets...)
		refs = append(refs, shot.Frame, shot.End, shot.Scene)
		for _, ref := range refs {
			if !w.ownsEpisodeMediaRef(shareID, ref) {
				return false
			}
		}
	}
	if episode.Subtitles != nil && !w.ownsEpisodeMediaRef(shareID, episode.Subtitles.Style.CustomFont) {
		return false
	}
	return w.ownsEpisodeJSONInputIDTokens(shareID, raw)
}

// Validate all storyboard media references in an anime-drama-2d episode JSON payload.
func (w *ColabOneWebConsole) ownsAnimeEpisodeReferences(shareID, raw string) bool {
	if strings.TrimSpace(raw) == "" {
		return false
	}
	var episode struct {
		Scenes []struct {
			LocationImage string `json:"location_image"`
			BGMAudio      string `json:"bgm_audio"`
		} `json:"scenes"`
		Shots []struct {
			StartKeyframe  string   `json:"start_keyframe"`
			EndKeyframe    string   `json:"end_keyframe"`
			SceneImage     string   `json:"scene_image"`
			CustomSFXAudio string   `json:"custom_sfx_audio"`
			CastImages     []string `json:"cast_images"`
			Dialogues      []struct {
				VoiceRefAudio   string `json:"voice_ref_audio"`
				EmotionRefAudio string `json:"emotion_ref_audio"`
			} `json:"dialogues"`
		} `json:"shots"`
	}
	if json.Unmarshal([]byte(raw), &episode) != nil {
		return false
	}
	for _, scene := range episode.Scenes {
		if !w.ownsEpisodeMediaRef(shareID, scene.LocationImage) ||
			!w.ownsEpisodeMediaRef(shareID, scene.BGMAudio) {
			return false
		}
	}
	for _, shot := range episode.Shots {
		refs := make([]string, 0, len(shot.CastImages)+4)
		refs = append(refs, shot.CastImages...)
		refs = append(refs, shot.StartKeyframe, shot.EndKeyframe, shot.SceneImage, shot.CustomSFXAudio)
		for _, ref := range refs {
			if !w.ownsEpisodeMediaRef(shareID, ref) {
				return false
			}
		}
		for _, dlg := range shot.Dialogues {
			if !w.ownsEpisodeMediaRef(shareID, dlg.VoiceRefAudio) ||
				!w.ownsEpisodeMediaRef(shareID, dlg.EmotionRefAudio) {
				return false
			}
		}
	}
	return w.ownsEpisodeJSONInputIDTokens(shareID, raw)
}
