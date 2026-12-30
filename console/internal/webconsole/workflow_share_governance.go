package webconsole

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"sort"
	"strings"
	"time"
)

const (
	// WorkflowShareGPUModeShared reuses the host's active GPU without exposing start/release controls to guests.
	WorkflowShareGPUModeShared = "shared"
	// WorkflowShareGPUModeDedicated isolates this share onto its own dedicated GPU instance managed independently.
	WorkflowShareGPUModeDedicated = "dedicated"

	workflowSharePolicyVersionCurrent = 2
	defaultWorkflowShareCULimit       = 100.0
	defaultWorkflowShareIdleMinutes   = 30
	defaultWorkflowShareReleaseMode   = "idle"
	defaultWorkflowShareGPUMode       = WorkflowShareGPUModeShared
	maxWorkflowShareCULimit           = 100000.0
	shareForceReleaseCooldown         = 15 * time.Second
	shareCUPersistMinDelta            = 0.05
	shareCUPersistMaxInterval         = 15 * time.Second
	shareCUExhaustedEpsilon           = 1e-6
)

var (
	canonicalWorkflowShareGPUOrder = []string{"T4", "L4", "A100", "H100", "G4"}
	validWorkflowShareGPUSet       = map[string]bool{
		"T4":   true,
		"L4":   true,
		"A100": true,
		"H100": true,
		"G4":   true,
	}
	shareMediaUploadCommands = map[string]bool{
		"comfyui.input.upload":         true,
		"fashion.models.save":          true,
		"fashion.model.generate_views": true,
		"fashion.tryon.run_api":        true,
		"anime.cast.save":              true,
		"anime.cast.generate_views":    true,
		"anime.projects.save":          true,
		"anime.keyframe.generate":      true,
		"anime.keyframe.edit":          true,
		"audio.library.save":           true,
		"audio.library.import_output":  true,
		"audio.extract.upload.chunk":   true,
	}
)

const maxWorkflowShareDramaCreateBodyBytes int64 = 32 << 20

// shareCommandBodyLimit returns the maximum request body size for a guest share command
// and whether the action unconditionally requires an upload concurrency slot.
// short_drama.create allows up to 32 MiB for multi-frame review/scene image payloads
// while keeping lightweight text-only LLM modes out of shareUploadSem contention.
func shareCommandBodyLimit(action string, normalLimit, mediaLimit int64) (int64, bool) {
	if isShareMediaUploadCommand(action) {
		return mediaLimit, true
	}
	if action == "short_drama.create" {
		limit := maxWorkflowShareDramaCreateBodyBytes
		if mediaLimit > 0 && mediaLimit < limit {
			limit = mediaLimit
		}
		if normalLimit > limit {
			limit = normalLimit
		}
		return limit, false
	}
	return normalLimit, false
}

// ColabOneShareMonitorTask summarizes a live running or queued task passed from
// the controller monitor loop into workflow share CU metering.
type ColabOneShareMonitorTask struct {
	ID       string
	Kind     string
	State    string
	LocalAPI bool
}

// ColabOneShareMonitorInstance describes one known runtime, including inactive instances.
type ColabOneShareMonitorInstance struct {
	RuntimeID       string
	RuntimeState    string
	Rate            float64
	RateEstimated   bool
	RunningTasks    []ColabOneShareMonitorTask
	ShareID         string
	ShareStartToken string
}

// ColabOneShareMonitorTick delivers real-time billing and runtime state for
// per-share CU metering and immediate quota enforcement.
type ColabOneShareMonitorTick struct {
	Now                      float64
	LoggedIn                 bool
	Balance                  float64
	HasBalance               bool
	Rate                     float64
	Assignments              int
	RuntimeState             string
	RuntimeID                string
	OpBusy                   bool
	RunningTasks             []ColabOneShareMonitorTask
	Instances                []ColabOneShareMonitorInstance
	KnownRuntimeIDs          []string
	InventoryReady           bool
	OperationKind            string
	OperationShareID         string
	OperationShareStartToken string
}

type colabOneShareMeterAnchor struct {
	initialized   bool
	timestamp     float64
	balance       float64
	hasBalance    bool
	runtimeID     string
	unsettledDebt float64
}

// ColabOneWorkflowShareUpdateRequest carries hot-editable governance settings
// for an existing workflow share link.
type ColabOneWorkflowShareUpdateRequest struct {
	Label               *string   `json:"label,omitempty"`
	Title               *string   `json:"title,omitempty"`
	WorkflowIDs         *[]string `json:"workflow_ids,omitempty"`
	Paused              *bool     `json:"paused,omitempty"`
	AllowGPUUse         *bool     `json:"allow_gpu_use,omitempty"`
	GPUMode             *string   `json:"gpu_mode,omitempty"`
	AllowGPUStart       *bool     `json:"allow_gpu_start,omitempty"`
	CULimit             *float64  `json:"cu_limit,omitempty"`
	AllowedGPUs         *[]string `json:"allowed_gpus,omitempty"`
	AllowExternalAPI    *bool     `json:"allow_external_api,omitempty"`
	AllowHostAPIKeys    *bool     `json:"allow_host_api_keys,omitempty"`
	AllowDownloadOutput *bool     `json:"allow_download_output,omitempty"`
	AllowDeleteOutput   *bool     `json:"allow_delete_output,omitempty"`
	AllowDriveExport    *bool     `json:"allow_drive_export,omitempty"`
	StopActiveGPU       bool      `json:"stop_active_gpu,omitempty"`
}

// ColabOneWorkflowShareActionRequest requests an immediate host governance action
// on a workflow share (pause, resume, cancel tasks, release GPU, kick sessions, block/unblock IP, reset CU, delete output).
type ColabOneWorkflowShareActionRequest struct {
	Action    string   `json:"action"`
	TaskID    string   `json:"task_id,omitempty"`
	OutputID  string   `json:"output_id,omitempty"`
	OutputIDs []string `json:"output_ids,omitempty"`
	SessionID string   `json:"session_id,omitempty"`
	IP        string   `json:"ip,omitempty"`
	Reason    string   `json:"reason,omitempty"`
}

// ColabOneWorkflowShareActiveTask describes a running or queued task belonging to a share.
type ColabOneWorkflowShareActiveTask struct {
	ID             string  `json:"id"`
	Kind           string  `json:"kind"`
	WorkflowID     string  `json:"workflow_id,omitempty"`
	WorkflowName   string  `json:"workflow_name,omitempty"`
	State          string  `json:"state"`
	Progress       float64 `json:"progress"`
	Message        string  `json:"message,omitempty"`
	Summary        string  `json:"summary,omitempty"`
	LocalAPI       bool    `json:"local_api"`
	SessionID      string  `json:"session_id,omitempty"`
	ClientIP       string  `json:"client_ip,omitempty"`
	CreatedAt      float64 `json:"created_at,omitempty"`
	ElapsedSeconds float64 `json:"elapsed_seconds,omitempty"`
	QueuePosition  int     `json:"queue_position,omitempty"`
}

// ColabOneWorkflowShareWorkItem describes a generated work belonging to a workflow share.
type ColabOneWorkflowShareWorkItem struct {
	ID               string         `json:"id"`
	WorkflowID       string         `json:"workflow_id,omitempty"`
	WorkflowName     string         `json:"workflow_name,omitempty"`
	Kind             string         `json:"kind"`
	Filename         string         `json:"filename"`
	Extension        string         `json:"extension,omitempty"`
	Mime             string         `json:"mime,omitempty"`
	Size             int64          `json:"size"`
	CreatedAt        float64        `json:"created_at"`
	Elapsed          float64        `json:"elapsed,omitempty"`
	TaskID           string         `json:"task_id,omitempty"`
	PromptID         string         `json:"prompt_id,omitempty"`
	IsInspect        bool           `json:"is_inspect,omitempty"`
	Storage          string         `json:"storage,omitempty"`
	GPUName          string         `json:"gpu_name,omitempty"`
	ProviderName     string         `json:"provider_name,omitempty"`
	DriveExported    bool           `json:"drive_exported,omitempty"`
	Available        bool           `json:"available"`
	Availability     string         `json:"availability"`
	SharedByAdmin    bool           `json:"shared_by_admin,omitempty"`
	AdminShareCount  int            `json:"admin_share_count,omitempty"`
	AdminShareIDs    []string       `json:"admin_share_ids,omitempty"`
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

// ColabOneWorkflowShareGuestConfig provides a read-only, secret-redacted overview
// of guest-configured external AI providers and isolated AI models for one share.
type ColabOneWorkflowShareGuestConfig struct {
	OpenAIConfigured         bool   `json:"openai_configured"`
	OpenAIMaskedKey          string `json:"openai_masked_key,omitempty"`
	OpenAIUsingHostKey       bool   `json:"openai_using_host_key,omitempty"`
	VolcengineConfigured     bool   `json:"volcengine_configured"`
	VolcengineMaskedKey      string `json:"volcengine_masked_key,omitempty"`
	VolcengineUsingHostKey   bool   `json:"volcengine_using_host_key,omitempty"`
	HostGlobalAllowed        bool   `json:"host_global_allowed,omitempty"`
	HostOpenAIConfigured     bool   `json:"host_openai_configured,omitempty"`
	HostVolcengineConfigured bool   `json:"host_volcengine_configured,omitempty"`
	FashionModelCount        int    `json:"fashion_model_count"`
}

// ColabOneWorkflowShareDetail aggregates live tasks, visitors, blocked IPs, operation logs,
// governance policy, guest config overview, and generated works history for the host Share Detail View.
type ColabOneWorkflowShareDetail struct {
	Share          ColabOneWorkflowShareSummary       `json:"share"`
	RuntimeState   string                             `json:"runtime_state"`
	RuntimeGPUName string                             `json:"runtime_gpu_name,omitempty"`
	RuntimeRate    float64                            `json:"runtime_rate,omitempty"`
	ActiveTasks    []ColabOneWorkflowShareActiveTask  `json:"active_tasks"`
	Works          []ColabOneWorkflowShareWorkItem    `json:"works"`
	GuestConfig    ColabOneWorkflowShareGuestConfig   `json:"guest_config"`
	Sessions       []ColabOneWorkflowShareSessionView `json:"sessions"`
	BlockedIPs     []ColabOneWorkflowShareBlockedIP   `json:"blocked_ips"`
	Logs           []ColabOneWorkflowShareAuditEntry  `json:"logs"`
}

// ColabOneWorkflowShareActionResult reports the outcome of a host governance action.
type ColabOneWorkflowShareActionResult struct {
	OK           bool                        `json:"ok"`
	Action       string                      `json:"action"`
	Message      string                      `json:"message,omitempty"`
	CancelledIDs []string                    `json:"cancelled_ids,omitempty"`
	GPUReleased  bool                        `json:"gpu_released,omitempty"`
	KickedCount  int                         `json:"kicked_count,omitempty"`
	BlockedIP    string                      `json:"blocked_ip,omitempty"`
	Detail       ColabOneWorkflowShareDetail `json:"detail"`
}

// --- Normalization & Policy Helpers ---

func stripShareInternalPayloadKeys(payload map[string]any) {
	if payload == nil {
		return
	}
	for k := range payload {
		if strings.HasPrefix(k, "_share_") || k == "_forbid_loopback" || k == "_allow_host_api_keys" {
			delete(payload, k)
		}
	}
}

func isShareMediaUploadCommand(action string) bool {
	return shareMediaUploadCommands[action]
}

func canonicalWorkflowShareGPU(raw string) (string, bool) {
	norm := strings.ToUpper(strings.TrimSpace(raw))
	if validWorkflowShareGPUSet[norm] {
		return norm, true
	}
	return "", false
}

func normalizeWorkflowShareAllowedGPUs(raw []string) ([]string, error) {
	if len(raw) == 0 {
		return []string{}, nil
	}
	seen := make(map[string]bool, len(raw))
	for _, item := range raw {
		g, ok := canonicalWorkflowShareGPU(item)
		if !ok {
			return nil, fmt.Errorf("不支持的 GPU 型号：%s", strings.TrimSpace(item))
		}
		seen[g] = true
	}
	if len(seen) == len(canonicalWorkflowShareGPUOrder) {
		// All tiers selected is equivalent to unrestricted ([]).
		return []string{}, nil
	}
	out := make([]string, 0, len(seen))
	for _, tier := range canonicalWorkflowShareGPUOrder {
		if seen[tier] {
			out = append(out, tier)
		}
	}
	return out, nil
}

func effectiveWorkflowShareAllowedGPUs(allowed []string) []string {
	if len(allowed) == 0 {
		return append([]string(nil), canonicalWorkflowShareGPUOrder...)
	}
	out := make([]string, 0, len(allowed))
	for _, tier := range canonicalWorkflowShareGPUOrder {
		if stringSliceContains(allowed, tier) {
			out = append(out, tier)
		}
	}
	if len(out) == 0 {
		return append([]string(nil), canonicalWorkflowShareGPUOrder...)
	}
	return out
}

func normalizeWorkflowShareCULimit(v float64) (float64, error) {
	if math.IsNaN(v) || math.IsInf(v, 0) || v < 0 || v > maxWorkflowShareCULimit {
		return 0, fmt.Errorf("CU 上限需为 0（不限）至 %.0f 之间的有效数值", maxWorkflowShareCULimit)
	}
	return math.Round(v*100) / 100, nil
}

func normalizeWorkflowShareIdleMinutes(v int) int {
	if v < 1 {
		return defaultWorkflowShareIdleMinutes
	}
	if v > 240 {
		return 240
	}
	return v
}

func normalizeWorkflowShareReleaseMode(raw string, cuLimit float64) string {
	mode := strings.ToLower(strings.TrimSpace(raw))
	if mode == "never" && cuLimit > 0 {
		return "never"
	}
	return defaultWorkflowShareReleaseMode
}

func isShareCUExhausted(rec colabOneWorkflowShareRecord) bool {
	return rec.CULimit > 0 && rec.CUUsed >= rec.CULimit-shareCUExhaustedEpsilon
}

func roundShareCUDisplay(v float64) float64 {
	if v <= 0 || math.IsNaN(v) || math.IsInf(v, 0) {
		return 0
	}
	return math.Round(v*100) / 100
}

func normalizeWorkflowShareGPUMode(raw string) (string, bool) {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case WorkflowShareGPUModeShared:
		return WorkflowShareGPUModeShared, true
	case WorkflowShareGPUModeDedicated:
		return WorkflowShareGPUModeDedicated, true
	default:
		return "", false
	}
}

func effectiveWorkflowShareGPUMode(rec colabOneWorkflowShareRecord) string {
	if norm, ok := normalizeWorkflowShareGPUMode(rec.GPUMode); ok {
		return norm
	}
	if rec.AllowGPUStart {
		return WorkflowShareGPUModeDedicated
	}
	return defaultWorkflowShareGPUMode
}

func applyLegacyWorkflowShareMigration(rec *colabOneWorkflowShareRecord) {
	if rec == nil {
		return
	}
	if rec.QuotaVersion < 1 {
		rec.QuotaVersion = 1
	}
	if rec.PolicyVersion == 0 {
		// Backward-compatible defaults for shares created before v2 governance.
		rec.PolicyVersion = workflowSharePolicyVersionCurrent
		rec.AllowGPUUse = true
		rec.GPUMode = WorkflowShareGPUModeShared
		rec.AllowGPUStart = false
		rec.CULimit = 0
		rec.AllowExternalAPI = true
		rec.AllowDownloadOutput = true
		rec.AllowDeleteOutput = true
		rec.AllowDriveExport = true
	}
	if normMode, ok := normalizeWorkflowShareGPUMode(rec.GPUMode); ok {
		rec.GPUMode = normMode
	} else if rec.AllowGPUStart {
		rec.GPUMode = WorkflowShareGPUModeDedicated
	} else {
		rec.GPUMode = WorkflowShareGPUModeShared
	}
	rec.AllowGPUStart = rec.AllowGPUUse && rec.GPUMode == WorkflowShareGPUModeDedicated
	if rec.CULimit < 0 || math.IsNaN(rec.CULimit) || math.IsInf(rec.CULimit, 0) {
		rec.CULimit = 0
	}
	if rec.CUUsed < 0 || math.IsNaN(rec.CUUsed) || math.IsInf(rec.CUUsed, 0) {
		rec.CUUsed = 0
	}
	if normGPUs, err := normalizeWorkflowShareAllowedGPUs(rec.AllowedGPUs); err == nil {
		rec.AllowedGPUs = normGPUs
	} else {
		rec.AllowedGPUs = []string{}
	}
	if rec.PreferredGPU != "" {
		if g, ok := canonicalWorkflowShareGPU(rec.PreferredGPU); ok {
			if len(rec.AllowedGPUs) == 0 || stringSliceContains(rec.AllowedGPUs, g) {
				rec.PreferredGPU = g
			} else {
				rec.PreferredGPU = rec.AllowedGPUs[0]
			}
		} else {
			rec.PreferredGPU = ""
		}
	}
	rec.IdleMinutes = normalizeWorkflowShareIdleMinutes(rec.IdleMinutes)
	rec.ReleaseMode = normalizeWorkflowShareReleaseMode(rec.ReleaseMode, rec.CULimit)
}

func checkShareGPUAllowed(rec colabOneWorkflowShareRecord, needStart bool, allowWhenExhausted bool) (int, string) {
	if rec.StopGPURequested && !allowWhenExhausted {
		return http.StatusConflict, "该分享算力正在停止，请稍后再试"
	}
	if rec.Paused {
		return http.StatusForbidden, "当前分享已被分享者临时暂停，暂不可执行该操作"
	}
	if !rec.AllowGPUUse {
		return http.StatusForbidden, "当前分享未开放云端 GPU 使用权限"
	}
	if needStart && effectiveWorkflowShareGPUMode(rec) != WorkflowShareGPUModeDedicated {
		return http.StatusForbidden, "当前分享使用复用宿主算力模式，未开放自主启动或停止 GPU 权限"
	}
	if !allowWhenExhausted && isShareCUExhausted(rec) {
		return http.StatusForbidden, "本分享的计算单元（CU）配额已用尽，暂不可继续使用云端 GPU"
	}
	return 0, ""
}

func populateShareOutputOwnerMeta(owner *colabOneShareOutputOwner, outMap map[string]any) bool {
	if owner == nil || outMap == nil {
		return false
	}
	changed := false
	setStr := func(dst *string, key string) {
		if val := strings.TrimSpace(shareAsString(outMap[key])); val != "" && *dst != val {
			*dst = val
			changed = true
		}
	}
	setStr(&owner.WorkflowID, "workflow_id")
	setStr(&owner.WorkflowName, "workflow_name")
	setStr(&owner.Kind, "kind")
	setStr(&owner.Filename, "filename")
	setStr(&owner.Extension, "extension")
	setStr(&owner.Mime, "mime")
	setStr(&owner.TaskID, "task_id")
	setStr(&owner.PromptID, "prompt_id")
	setStr(&owner.Storage, "storage")
	setStr(&owner.GPUName, "gpu_name")
	setStr(&owner.ProviderName, "provider_name")
	setStr(&owner.Engine, "engine")
	setStr(&owner.EngineLabel, "engine_label")
	setStr(&owner.ModelName, "model_name")
	setStr(&owner.FashionModelID, "fashion_model_id")
	setStr(&owner.FashionModelName, "fashion_model_name")
	setStr(&owner.HandRefiner, "hand_refiner")
	setStr(&owner.HandRefinerLabel, "hand_refiner_label")
	setStr(&owner.HandGuard, "hand_guard")
	if seq := int(shareAsFloat64(outMap["output_seq"])); seq > 0 && owner.OutputSeq != seq {
		owner.OutputSeq = seq
		changed = true
	}
	if rc := shareAsMap(outMap["run_config"]); len(rc) > 0 && len(owner.RunConfig) == 0 {
		if raw, err := json.Marshal(rc); err == nil {
			var cloned map[string]any
			if json.Unmarshal(raw, &cloned) == nil && len(cloned) > 0 {
				owner.RunConfig = cloned
				changed = true
			}
		}
	}
	if shareAsBool(outMap["is_inspect"]) && !owner.IsInspect {
		owner.IsInspect = true
		changed = true
	}
	if sz := int64(shareAsFloat64(outMap["size"])); sz > 0 && owner.Size != sz {
		owner.Size = sz
		changed = true
	}
	if el := shareAsFloat64(outMap["elapsed"]); el > 0 && owner.Elapsed != el {
		owner.Elapsed = el
		changed = true
	}
	if shareAsBool(outMap["drive_exported"]) && !owner.DriveExported {
		owner.DriveExported = true
		changed = true
	}
	return changed
}

// --- Real-Time CU Metering & Immediate Quota Enforcement ---

// OnShareMonitorTick processes controller billing and runtime state ticks,
// reconciling GPU ownership, metering per-share CU consumption without double-counting,
// and immediately releasing share-owned GPUs or cancelling share GPU tasks upon quota exhaustion.
// --- Host Governance APIs: Update, Detail, Actions ---

// UpdateWorkflowShare hot-edits permissions, CU limit, workflows, and labels for an existing share.
func (w *ColabOneWebConsole) UpdateWorkflowShare(
	ctx context.Context,
	shareID string,
	req ColabOneWorkflowShareUpdateRequest,
) (ColabOneWorkflowShareDetail, error) {
	return w.updateWorkflowShareForRequest(ctx, shareID, req, nil)
}

func (w *ColabOneWebConsole) updateWorkflowShareForRequest(
	ctx context.Context,
	shareID string,
	req ColabOneWorkflowShareUpdateRequest,
	r *http.Request,
) (ColabOneWorkflowShareDetail, error) {
	if ctx == nil {
		ctx = context.Background()
	}
	shareID = strings.TrimSpace(shareID)
	if !workflowShareIDRe.MatchString(shareID) {
		return ColabOneWorkflowShareDetail{}, errors.New("分享编号无效")
	}

	var (
		normLabel   string
		normTitle   string
		normWfIDs   []string
		normGPUMode string
		normCULimit float64
		normGPUs    []string
		err         error
	)
	if req.Label != nil {
		normLabel, err = normalizeWorkflowShareText(*req.Label, maxWorkflowShareLabelRunes, "分享备注")
		if err != nil {
			return ColabOneWorkflowShareDetail{}, err
		}
	}
	if req.Title != nil {
		normTitle, err = normalizeWorkflowShareText(*req.Title, maxWorkflowShareTitleRunes, "页面标题")
		if err != nil {
			return ColabOneWorkflowShareDetail{}, err
		}
	}
	if req.WorkflowIDs != nil {
		var ok bool
		normWfIDs, ok = validateWorkflowShareIDs(*req.WorkflowIDs)
		if !ok {
			return ColabOneWorkflowShareDetail{}, errors.New("请至少选择一个有效的工作流（最多 64 项）")
		}
	}
	if req.GPUMode != nil {
		var ok bool
		normGPUMode, ok = normalizeWorkflowShareGPUMode(*req.GPUMode)
		if !ok {
			return ColabOneWorkflowShareDetail{}, errors.New("不支持的 GPU 算力模式")
		}
	}
	if req.CULimit != nil {
		normCULimit, err = normalizeWorkflowShareCULimit(*req.CULimit)
		if err != nil {
			return ColabOneWorkflowShareDetail{}, err
		}
	}
	if req.AllowedGPUs != nil {
		normGPUs, err = normalizeWorkflowShareAllowedGPUs(*req.AllowedGPUs)
		if err != nil {
			return ColabOneWorkflowShareDetail{}, err
		}
	}

	w.workflowShareOpMu.Lock()
	w.mu.Lock()
	if w.closed {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareDetail{}, errWebConsoleClosed
	}
	rec, exists := w.workflowShares[shareID]
	if !exists {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareDetail{}, errors.New("未找到对应的工作流分享链接")
	}
	if rec.RevokedAt > 0 {
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareDetail{}, errors.New("已撤销的分享链接不可修改")
	}
	prevRec := rec
	prevRec.WorkflowIDs = append([]string(nil), rec.WorkflowIDs...)
	prevRec.AllowedGPUs = append([]string(nil), rec.AllowedGPUs...)

	if req.Label != nil {
		rec.Label = normLabel
	}
	if req.Title != nil {
		rec.Title = normTitle
	}
	if req.WorkflowIDs != nil {
		rec.WorkflowIDs = normWfIDs
	}
	if req.Paused != nil {
		rec.Paused = *req.Paused
	}
	if req.AllowGPUUse != nil {
		rec.AllowGPUUse = *req.AllowGPUUse
	}
	if req.GPUMode != nil {
		rec.GPUMode = normGPUMode
	} else if req.AllowGPUStart != nil {
		if *req.AllowGPUStart {
			rec.GPUMode = WorkflowShareGPUModeDedicated
		} else {
			rec.GPUMode = WorkflowShareGPUModeShared
		}
	} else {
		rec.GPUMode = effectiveWorkflowShareGPUMode(rec)
	}
	rec.AllowGPUStart = rec.AllowGPUUse && rec.GPUMode == WorkflowShareGPUModeDedicated
	if req.CULimit != nil {
		if normCULimit > rec.CULimit {
			rec.QuotaVersion++
		}
		rec.CULimit = normCULimit
		rec.ReleaseMode = normalizeWorkflowShareReleaseMode(rec.ReleaseMode, rec.CULimit)
	}
	if req.AllowedGPUs != nil {
		rec.AllowedGPUs = normGPUs
		if rec.PreferredGPU != "" && len(rec.AllowedGPUs) > 0 && !stringSliceContains(rec.AllowedGPUs, rec.PreferredGPU) {
			rec.PreferredGPU = rec.AllowedGPUs[0]
		}
	}
	if req.AllowExternalAPI != nil {
		rec.AllowExternalAPI = *req.AllowExternalAPI
	}
	if req.AllowHostAPIKeys != nil {
		rec.AllowHostAPIKeys = *req.AllowHostAPIKeys
	}
	if !rec.AllowExternalAPI {
		rec.AllowHostAPIKeys = false
	}
	if req.AllowDownloadOutput != nil {
		rec.AllowDownloadOutput = *req.AllowDownloadOutput
	}
	if req.AllowDeleteOutput != nil {
		rec.AllowDeleteOutput = *req.AllowDeleteOutput
	}
	if req.AllowDriveExport != nil {
		rec.AllowDriveExport = *req.AllowDriveExport
	}
	rec.PolicyVersion = workflowSharePolicyVersionCurrent
	if req.StopActiveGPU {
		rec.StopGPURequested = true
	}
	w.workflowShares[shareID] = rec
	exhaustedNow := isShareCUExhausted(rec)
	w.ensureShareGPULifecycleLocked()
	ownedEndpoints := w.shareOwnedEndpointsLocked(shareID)
	for _, endpoint := range ownedEndpoints {
		delete(w.sharePolicySynced, endpoint)
	}
	w.mu.Unlock()

	if err := w.persistWorkflowShares(); err != nil {
		w.mu.Lock()
		if !w.closed {
			w.workflowShares[shareID] = prevRec
		}
		w.mu.Unlock()
		w.workflowShareOpMu.Unlock()
		return ColabOneWorkflowShareDetail{}, err
	}
	w.workflowShareOpMu.Unlock()

	if req.StopActiveGPU || (req.CULimit != nil && exhaustedNow) {
		reason := "管理端已停用该分享 GPU 权限，正在立即释放远端 GPU 实例"
		if exhaustedNow {
			reason = fmt.Sprintf("分享 CU 上限已调整且已用尽（%.2f / %.2f CU），正在立即释放该分享启动的 GPU 实例", roundShareCUDisplay(rec.CUUsed), rec.CULimit)
		}
		if _, _, err := w.stopShareActiveResources(ctx, shareID, true, true, true, reason); err != nil {
			return ColabOneWorkflowShareDetail{}, err
		}
	} else {
		if err := w.syncSharePendingPolicy(ctx, shareID); err != nil {
			return ColabOneWorkflowShareDetail{}, err
		}
		for _, endpoint := range ownedEndpoints {
			if err := w.syncSharePolicy(ctx, endpoint); err != nil {
				return ColabOneWorkflowShareDetail{}, err
			}
		}
	}

	w.logActivity(fmt.Sprintf("已更新工作流分享 %s 的权限与配额配置", shareID), "info")
	auditAct := "admin.update"
	auditSum := "管理员更新分享权限与配额配置"
	if req.Paused != nil && req.Label == nil && req.Title == nil && req.WorkflowIDs == nil &&
		req.AllowGPUUse == nil && req.GPUMode == nil && req.AllowGPUStart == nil && req.CULimit == nil &&
		req.AllowedGPUs == nil && req.AllowExternalAPI == nil && req.AllowHostAPIKeys == nil &&
		req.AllowDownloadOutput == nil && req.AllowDeleteOutput == nil && req.AllowDriveExport == nil {
		if *req.Paused {
			auditAct = "admin.pause"
			auditSum = "管理员临时暂停此工作流分享"
		} else {
			auditAct = "admin.resume"
			auditSum = "管理员恢复此工作流分享"
		}
	}
	w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
		Actor:    "admin",
		Category: "governance",
		Action:   auditAct,
		Outcome:  "ok",
		Summary:  auditSum,
	})
	w.emitWorkflowSharesChange(w.WorkflowSharesState())
	return w.getWorkflowShareDetailForRequest(ctx, shareID, r)
}

// GetWorkflowShareDetail returns live tasks, governance state, guest config overview,
// and persisted/live works history for one workflow share.
func (w *ColabOneWebConsole) GetWorkflowShareDetail(
	ctx context.Context,
	shareID string,
) (ColabOneWorkflowShareDetail, error) {
	return w.getWorkflowShareDetailForRequest(ctx, shareID, nil)
}

func (w *ColabOneWebConsole) getWorkflowShareDetailForRequest(
	ctx context.Context,
	shareID string,
	r *http.Request,
) (ColabOneWorkflowShareDetail, error) {
	if ctx == nil {
		ctx = context.Background()
	}
	shareID = strings.TrimSpace(shareID)
	if !workflowShareIDRe.MatchString(shareID) {
		return ColabOneWorkflowShareDetail{}, errors.New("分享编号无效")
	}

	// Read current share record first so dedicated-mode details inspect the share's own GPU.
	w.mu.RLock()
	recPre, recPreExists := w.workflowShares[shareID]
	recAllowHostKeys := recPreExists && recPre.AllowExternalAPI && recPre.AllowHostAPIKeys
	w.mu.RUnlock()

	// Fetch share-scoped runtime snapshot (dedicated endpoint or host active runtime)
	// and host snapshot (for persisted Drive works availability).
	var snap map[string]any
	distinctHostSnap := false
	if recPreExists {
		if scopedSnap, _, snapErr := w.fetchShareRuntimeSnapshot(ctx, shareID, recPre); snapErr == nil && scopedSnap != nil {
			snap = scopedSnap
		}
	}
	hostSnap := w.fetchSnapshotMap(ctx)
	if snap == nil {
		snap = hostSnap
	} else if hostSnap != nil {
		distinctHostSnap = true
	}
	if snap != nil {
		w.reconcileShareOutputsMap(snap, false)
	}
	if distinctHostSnap {
		w.reconcileShareOutputsMap(hostSnap, false)
	}

	var guestCfg ColabOneWorkflowShareGuestConfig
	if w.opts.CallBridge != nil {
		if rawCfg, err := w.opts.CallBridge(ctx, "share.guest_config.summary", map[string]any{
			"_share_id":            shareID,
			"_allow_host_api_keys": recAllowHostKeys,
		}); err == nil && strings.TrimSpace(rawCfg) != "" {
			var parsed map[string]any
			if json.Unmarshal([]byte(rawCfg), &parsed) == nil && parsed != nil {
				guestCfg.HostGlobalAllowed = shareAsBool(parsed["host_global_allowed"])
				guestCfg.HostOpenAIConfigured = shareAsBool(parsed["host_openai_configured"])
				guestCfg.HostVolcengineConfigured = shareAsBool(parsed["host_volcengine_configured"])
				if providers := shareAsMap(parsed["ai_providers"]); providers != nil {
					if oai := shareAsMap(providers["openai"]); oai != nil {
						guestCfg.OpenAIConfigured = shareAsBool(oai["configured"])
						guestCfg.OpenAIMaskedKey = strings.TrimSpace(shareAsString(oai["masked_api_key"]))
					}
					if volc := shareAsMap(providers["volcengine"]); volc != nil {
						guestCfg.VolcengineConfigured = shareAsBool(volc["configured"])
						guestCfg.VolcengineMaskedKey = strings.TrimSpace(shareAsString(volc["masked_api_key"]))
					}
				}
				if effProviders := shareAsMap(parsed["effective_ai_providers"]); effProviders != nil {
					if oai := shareAsMap(effProviders["openai"]); oai != nil {
						guestCfg.OpenAIUsingHostKey = shareAsBool(oai["using_host_key"])
					}
					if volc := shareAsMap(effProviders["volcengine"]); volc != nil {
						guestCfg.VolcengineUsingHostKey = shareAsBool(volc["using_host_key"])
					}
				}
				if mc := int(shareAsFloat64(parsed["model_count"])); mc > 0 {
					guestCfg.FashionModelCount = mc
				} else {
					guestCfg.FashionModelCount = int(shareAsFloat64(parsed["fashion_model_count"]))
				}
			}
		}
	}

	w.mu.RLock()
	cfgSnapshot := w.cfg
	w.mu.RUnlock()
	lanBase := w.resolveWorkflowShareLANBase(r, cfgSnapshot)

	now := w.now()
	w.mu.RLock()
	rec, exists := w.workflowShares[shareID]
	if !exists {
		w.mu.RUnlock()
		return ColabOneWorkflowShareDetail{}, errors.New("未找到对应的工作流分享链接")
	}
	effectiveLANBase := ""
	if w.cfg.PublicOrigin == "" && w.cfg.BindMode == BindModeLAN && w.cfg.Port == cfgSnapshot.Port {
		effectiveLANBase = lanBase
	}
	sessionCounts := make(map[string]int)
	for _, s := range w.shareSessions {
		if now.Before(s.expiresAt) && s.shareID == shareID {
			sessionCounts[shareID]++
		}
	}
	outputOwnersCopy := make(map[string]colabOneShareOutputOwner)
	outputCounts := make(map[string]int)
	for oid, owner := range w.shareOutputOwners {
		if owner.ShareID == shareID {
			outputOwnersCopy[oid] = owner
			outputCounts[shareID]++
		}
	}
	trackedTasksCopy := make(map[string]colabOneShareTrackedTask)
	for tid, tt := range w.shareTasks {
		if tt.ShareID == shareID {
			trackedTasksCopy[tid] = tt
		}
	}
	blockedIPsCopy := append([]ColabOneWorkflowShareBlockedIP{}, rec.BlockedIPs...)
	if blockedIPsCopy == nil {
		blockedIPsCopy = []ColabOneWorkflowShareBlockedIP{}
	}
	logsCopy := w.buildWorkflowShareAuditLogsCopyLocked(shareID)
	adminShareIDsByOutput := make(map[string][]string, len(outputOwnersCopy))
	for oid := range outputOwnersCopy {
		if ids := w.adminOutputShareIDsForOutputLocked(oid, now); len(ids) > 0 {
			adminShareIDsByOutput[oid] = ids
		}
	}
	summary := w.buildWorkflowShareSummaryLocked(rec, now, sessionCounts, outputCounts, effectiveLANBase)
	w.mu.RUnlock()

	rt := shareAsMap(snap["runtime"])
	rtState := strings.TrimSpace(shareAsString(rt["state"]))
	if rtState == "" {
		rtState = "stopped"
	}
	rtReady := rtState == "ready"
	rtGPUName := strings.TrimSpace(shareAsString(shareAsMap(rt["gpu"])["name"]))
	rtRate := shareAsFloat64(shareAsMap(snap["account"])["rate"])

	// Build active tasks belonging to this share.
	activeTasks := make([]ColabOneWorkflowShareActiveTask, 0)
	activeTasksBySession := make(map[string]int)
	if rt != nil {
		for _, rawTask := range shareAsSlice(rt["tasks"]) {
			tm := shareAsMap(rawTask)
			if tm == nil {
				continue
			}
			tid := strings.TrimSpace(shareAsString(tm["id"]))
			tt, owned := trackedTasksCopy[tid]
			if !owned {
				continue
			}
			st := strings.ToLower(strings.TrimSpace(shareAsString(tm["state"])))
			if st != "running" && st != "queued" {
				continue
			}
			wfID := strings.TrimSpace(shareAsString(tm["model_id"]))
			if wfID == "" {
				wfID = tt.WorkflowID
			}
			if tt.SessionID != "" {
				activeTasksBySession[tt.SessionID]++
			}
			activeTasks = append(activeTasks, ColabOneWorkflowShareActiveTask{
				ID:             tid,
				Kind:           strings.TrimSpace(shareAsString(tm["kind"])),
				WorkflowID:     wfID,
				WorkflowName:   strings.TrimSpace(shareAsString(tm["workflow_name"])),
				State:          st,
				Progress:       shareAsFloat64(tm["progress"]),
				Message:        strings.TrimSpace(shareAsString(tm["message"])),
				Summary:        strings.TrimSpace(shareAsString(tm["summary"])),
				LocalAPI:       shareAsBool(tm["local_api"]) || tt.LocalAPI,
				SessionID:      tt.SessionID,
				ClientIP:       tt.ClientIP,
				CreatedAt:      shareAsFloat64(tm["created_at"]),
				ElapsedSeconds: shareAsFloat64(tm["elapsed_seconds"]),
				QueuePosition:  int(shareAsFloat64(tm["queue_position"])),
			})
		}
	}
	w.mu.RLock()
	sessionsView := w.buildWorkflowShareSessionViewsLocked(shareID, now, activeTasksBySession)
	w.mu.RUnlock()
	sort.Slice(activeTasks, func(i, j int) bool {
		if activeTasks[i].State != activeTasks[j].State {
			return activeTasks[i].State == "running"
		}
		if activeTasks[i].CreatedAt != activeTasks[j].CreatedAt {
			return activeTasks[i].CreatedAt < activeTasks[j].CreatedAt
		}
		return activeTasks[i].ID < activeTasks[j].ID
	})
	summary.ActiveTaskCount = len(activeTasks)

	// Index live outputs from share runtime snapshot and host Drive/local outputs for overlay.
	liveOutputsByID := make(map[string]map[string]any)
	if distinctHostSnap {
		for _, rawOut := range shareAsSlice(hostSnap["comfy_outputs"]) {
			if om := shareAsMap(rawOut); om != nil {
				if oid := strings.ToLower(strings.TrimSpace(shareAsString(om["id"]))); outputIDRe.MatchString(oid) {
					storage := strings.ToLower(strings.TrimSpace(shareAsString(om["storage"])))
					if storage == "drive" || storage == "local_api" {
						liveOutputsByID[oid] = om
					}
				}
			}
		}
	}
	for _, rawOut := range shareAsSlice(snap["comfy_outputs"]) {
		if om := shareAsMap(rawOut); om != nil {
			if oid := strings.ToLower(strings.TrimSpace(shareAsString(om["id"]))); outputIDRe.MatchString(oid) {
				liveOutputsByID[oid] = om
			}
		}
	}

	works := make([]ColabOneWorkflowShareWorkItem, 0, len(outputOwnersCopy))
	for oid, owner := range outputOwnersCopy {
		adminIDs := adminShareIDsByOutput[oid]
		item := ColabOneWorkflowShareWorkItem{
			ID:               oid,
			WorkflowID:       owner.WorkflowID,
			WorkflowName:     owner.WorkflowName,
			Kind:             owner.Kind,
			Filename:         owner.Filename,
			Extension:        owner.Extension,
			Mime:             owner.Mime,
			Size:             owner.Size,
			CreatedAt:        float64(owner.CreatedAt),
			Elapsed:          owner.Elapsed,
			TaskID:           owner.TaskID,
			PromptID:         owner.PromptID,
			IsInspect:        owner.IsInspect,
			Storage:          owner.Storage,
			GPUName:          owner.GPUName,
			ProviderName:     owner.ProviderName,
			DriveExported:    owner.DriveExported,
			Available:        false,
			Availability:     "offline",
			SharedByAdmin:    len(adminIDs) > 0,
			AdminShareCount:  len(adminIDs),
			AdminShareIDs:    adminIDs,
			OutputSeq:        owner.OutputSeq,
			Engine:           owner.Engine,
			EngineLabel:      owner.EngineLabel,
			ModelName:        owner.ModelName,
			FashionModelID:   owner.FashionModelID,
			FashionModelName: owner.FashionModelName,
			HandRefiner:      owner.HandRefiner,
			HandRefinerLabel: owner.HandRefinerLabel,
			HandGuard:        owner.HandGuard,
			RunConfig:        owner.RunConfig,
		}
		if live, ok := liveOutputsByID[oid]; ok {
			if v := strings.TrimSpace(shareAsString(live["workflow_id"])); v != "" {
				item.WorkflowID = v
			}
			if v := strings.TrimSpace(shareAsString(live["workflow_name"])); v != "" {
				item.WorkflowName = v
			}
			if v := strings.TrimSpace(shareAsString(live["kind"])); v != "" {
				item.Kind = v
			}
			if v := strings.TrimSpace(shareAsString(live["filename"])); v != "" {
				item.Filename = v
			}
			if v := strings.TrimSpace(shareAsString(live["extension"])); v != "" {
				item.Extension = v
			}
			if v := strings.TrimSpace(shareAsString(live["mime"])); v != "" {
				item.Mime = v
			}
			if sz := int64(shareAsFloat64(live["size"])); sz > 0 {
				item.Size = sz
			}
			if ts := shareAsFloat64(live["created_at"]); ts > 0 {
				item.CreatedAt = ts
			}
			if el := shareAsFloat64(live["elapsed"]); el > 0 {
				item.Elapsed = el
			}
			if v := strings.TrimSpace(shareAsString(live["task_id"])); v != "" {
				item.TaskID = v
			}
			if v := strings.TrimSpace(shareAsString(live["prompt_id"])); v != "" {
				item.PromptID = v
			}
			if shareAsBool(live["is_inspect"]) {
				item.IsInspect = true
			}
			if v := strings.TrimSpace(shareAsString(live["storage"])); v != "" {
				item.Storage = v
			}
			if v := strings.TrimSpace(shareAsString(live["gpu_name"])); v != "" {
				item.GPUName = v
			}
			if v := strings.TrimSpace(shareAsString(live["provider_name"])); v != "" {
				item.ProviderName = v
			}
			if seq := int(shareAsFloat64(live["output_seq"])); seq > 0 {
				item.OutputSeq = seq
			}
			if v := strings.TrimSpace(shareAsString(live["engine"])); v != "" {
				item.Engine = v
			}
			if v := strings.TrimSpace(shareAsString(live["engine_label"])); v != "" {
				item.EngineLabel = v
			}
			if v := strings.TrimSpace(shareAsString(live["model_name"])); v != "" {
				item.ModelName = v
			}
			if v := strings.TrimSpace(shareAsString(live["fashion_model_id"])); v != "" {
				item.FashionModelID = v
			}
			if v := strings.TrimSpace(shareAsString(live["fashion_model_name"])); v != "" {
				item.FashionModelName = v
			}
			if v := strings.TrimSpace(shareAsString(live["hand_refiner"])); v != "" {
				item.HandRefiner = v
			}
			if v := strings.TrimSpace(shareAsString(live["hand_refiner_label"])); v != "" {
				item.HandRefinerLabel = v
			}
			if v := strings.TrimSpace(shareAsString(live["hand_guard"])); v != "" {
				item.HandGuard = v
			}
			if rc := shareAsMap(live["run_config"]); len(rc) > 0 {
				item.RunConfig = rc
			}
			if shareAsBool(live["drive_exported"]) {
				item.DriveExported = true
			}
			storageLower := strings.ToLower(strings.TrimSpace(item.Storage))
			switch storageLower {
			case "local_api":
				item.Available = true
				item.Availability = "local_api"
			case "drive":
				item.Available = shareAsBool(live["drive_previewable"])
				item.Availability = "drive"
			default:
				if rtReady {
					item.Available = true
					item.Availability = "live"
				} else {
					item.Available = false
					item.Availability = "offline"
				}
			}
		}
		if item.Kind == "" {
			item.Kind = "image"
		}
		if item.Filename == "" {
			ext := item.Extension
			if ext == "" {
				ext = "png"
			}
			item.Filename = fmt.Sprintf("ColabOne-%s.%s", oid[:8], ext)
		}
		works = append(works, item)
	}
	sort.Slice(works, func(i, j int) bool {
		if works[i].CreatedAt != works[j].CreatedAt {
			return works[i].CreatedAt > works[j].CreatedAt
		}
		return works[i].ID < works[j].ID
	})

	return ColabOneWorkflowShareDetail{
		Share:          summary,
		RuntimeState:   rtState,
		RuntimeGPUName: rtGPUName,
		RuntimeRate:    rtRate,
		ActiveTasks:    activeTasks,
		Works:          works,
		GuestConfig:    guestCfg,
		Sessions:       sessionsView,
		BlockedIPs:     blockedIPsCopy,
		Logs:           logsCopy,
	}, nil
}

// RunWorkflowShareAction executes an immediate governance intervention on a share.
func (w *ColabOneWebConsole) RunWorkflowShareAction(
	ctx context.Context,
	shareID string,
	req ColabOneWorkflowShareActionRequest,
) (ColabOneWorkflowShareActionResult, error) {
	return w.runWorkflowShareActionForRequest(ctx, shareID, req, nil)
}

func (w *ColabOneWebConsole) runWorkflowShareActionForRequest(
	ctx context.Context,
	shareID string,
	req ColabOneWorkflowShareActionRequest,
	r *http.Request,
) (ColabOneWorkflowShareActionResult, error) {
	if ctx == nil {
		ctx = context.Background()
	}
	shareID = strings.TrimSpace(shareID)
	if !workflowShareIDRe.MatchString(shareID) {
		return ColabOneWorkflowShareActionResult{}, errors.New("分享编号无效")
	}
	action := strings.ToLower(strings.TrimSpace(req.Action))
	if action == "" {
		return ColabOneWorkflowShareActionResult{}, errors.New("缺少操作类型")
	}

	w.mu.RLock()
	if w.closed {
		w.mu.RUnlock()
		return ColabOneWorkflowShareActionResult{}, errWebConsoleClosed
	}
	rec, exists := w.workflowShares[shareID]
	w.mu.RUnlock()
	if !exists {
		return ColabOneWorkflowShareActionResult{}, errors.New("未找到对应的工作流分享链接")
	}

	result := ColabOneWorkflowShareActionResult{
		OK:     true,
		Action: action,
	}

	switch action {
	case "pause", "resume":
		if rec.RevokedAt > 0 {
			return ColabOneWorkflowShareActionResult{}, errors.New("已撤销的分享链接不可操作")
		}
		paused := action == "pause"
		detail, err := w.updateWorkflowShareForRequest(ctx, shareID, ColabOneWorkflowShareUpdateRequest{
			Paused: &paused,
		}, r)
		if err != nil {
			return ColabOneWorkflowShareActionResult{}, err
		}
		result.Detail = detail
		if paused {
			result.Message = "已临时暂停该分享"
		} else {
			result.Message = "已恢复该分享"
		}
		return result, nil

	case "stop_task":
		tid := strings.TrimSpace(req.TaskID)
		if !outputIDRe.MatchString(tid) {
			return ColabOneWorkflowShareActionResult{}, errors.New("任务编号无效")
		}
		if !w.ownsTaskForShare(shareID, tid) {
			return ColabOneWorkflowShareActionResult{}, errors.New("该任务不属于此工作流分享")
		}
		requestCancelled := w.cancelShareFashionModelRequest(shareID, tid)
		if w.opts.CallBridge == nil {
			return ColabOneWorkflowShareActionResult{}, errors.New("控制器桥接未初始化")
		}
		if _, err := w.opts.CallBridge(ctx, "task.cancel", w.shareTaskCancelPayload(shareID, tid)); err != nil && !requestCancelled {
			return ColabOneWorkflowShareActionResult{}, err
		}
		result.CancelledIDs = []string{tid}
		result.Message = "已中止该访客任务"
		w.logActivity(fmt.Sprintf("管理端已中止分享 %s 的任务 %s", shareID, tid), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.stop_task",
			Outcome:  "ok",
			TaskID:   tid,
			Summary:  fmt.Sprintf("管理员中止访客任务 %s", shortShareObjectID(tid)),
		})

	case "stop_all_tasks":
		cancelled, _, err := w.stopShareActiveResources(ctx, shareID, true, false, false, "")
		if err != nil {
			return ColabOneWorkflowShareActionResult{}, err
		}
		result.CancelledIDs = cancelled
		result.Message = fmt.Sprintf("已中止 %d 项访客任务", len(cancelled))
		w.logActivity(fmt.Sprintf("管理端已一键中止分享 %s 的全部活跃任务（共 %d 项）", shareID, len(cancelled)), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.stop_all_tasks",
			Outcome:  "ok",
			Summary:  fmt.Sprintf("管理员一键中止 %d 项访客活跃任务", len(cancelled)),
		})

	case "release_gpu":
		w.mu.Lock()
		if current, ok := w.workflowShares[shareID]; ok {
			current.StopGPURequested = true
			w.workflowShares[shareID] = current
		}
		w.mu.Unlock()
		if err := w.persistWorkflowShares(); err != nil {
			return ColabOneWorkflowShareActionResult{}, err
		}
		cancelled, released, err := w.stopShareActiveResources(ctx, shareID, true, true, true, "管理端已强制停止并释放该分享启动的 GPU 实例")
		if err != nil {
			return ColabOneWorkflowShareActionResult{}, err
		}
		result.CancelledIDs = cancelled
		result.GPUReleased = released
		if released {
			result.Message = "已触发强制释放该分享启动的 GPU 实例"
		} else {
			result.Message = "当前没有由该分享启动的运行中 GPU 实例"
		}
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.release_gpu",
			Outcome:  "ok",
			Summary:  result.Message,
		})

	case "kick_session":
		targetSID := strings.TrimSpace(req.SessionID)
		if targetSID == "" {
			return ColabOneWorkflowShareActionResult{}, errors.New("缺少要下线的访客会话编号")
		}
		var kickedSession colabOneWorkflowShareSession
		found := false
		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		for digest, s := range w.shareSessions {
			sid := s.sessionID
			if sid == "" {
				sid = deriveFallbackShareSessionID(digest)
			}
			if s.shareID == shareID && sid == targetSID {
				kickedSession = s
				kickedSession.sessionID = sid
				delete(w.shareSessions, digest)
				found = true
				break
			}
		}
		w.mu.Unlock()
		if found {
			w.persistWorkflowShareSessions()
		}
		w.workflowShareOpMu.Unlock()
		if !found {
			return ColabOneWorkflowShareActionResult{}, errors.New("未找到对应的访客会话（可能已下线）")
		}
		result.KickedCount = 1
		if kickedSession.clientIP != "" {
			result.Message = fmt.Sprintf("已强制下线访客会话（%s）", kickedSession.clientIP)
		} else {
			result.Message = "已强制下线该访客会话"
		}
		w.logActivity(fmt.Sprintf("管理端已强制下线分享 %s 的单个访客会话（IP: %s）", shareID, kickedSession.clientIP), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:     "admin",
			Category:  "governance",
			Action:    "admin.kick_session",
			Outcome:   "ok",
			SessionID: kickedSession.sessionID,
			ClientIP:  kickedSession.clientIP,
			IPSource:  kickedSession.ipSource,
			Country:   kickedSession.country,
			Device:    kickedSession.deviceLabel,
			Summary:   result.Message,
		})
		w.emitWorkflowSharesChange(w.WorkflowSharesState())

	case "block_ip":
		canonIP, ok := canonicalizeShareIP(req.IP)
		if !ok {
			return ColabOneWorkflowShareActionResult{}, errors.New("IP 地址格式无效")
		}
		reason := sanitizeBoundedText(req.Reason, maxWorkflowShareBlockReasonRunes)
		nowUnix := w.now().Unix()
		kicked := 0
		country := ""
		alreadyBlocked := false

		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		cur, exists := w.workflowShares[shareID]
		if !exists {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			return ColabOneWorkflowShareActionResult{}, errors.New("未找到对应的工作流分享链接")
		}
		prevRec := cur
		prevRec.BlockedIPs = append([]ColabOneWorkflowShareBlockedIP(nil), cur.BlockedIPs...)
		for _, entry := range cur.BlockedIPs {
			if entry.IP == canonIP {
				alreadyBlocked = true
				break
			}
		}
		if !alreadyBlocked && len(cur.BlockedIPs) >= maxWorkflowShareBlockedIPs {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			return ColabOneWorkflowShareActionResult{}, fmt.Errorf("单个分享最多拉黑 %d 个 IP 地址", maxWorkflowShareBlockedIPs)
		}
		kickedSessions := make(map[[32]byte]colabOneWorkflowShareSession)
		for digest, s := range w.shareSessions {
			if s.shareID != shareID {
				continue
			}
			if sIP, ok := canonicalizeShareIP(s.clientIP); ok && sIP == canonIP {
				if country == "" && s.country != "" {
					country = s.country
				}
				kickedSessions[digest] = s
				delete(w.shareSessions, digest)
				kicked++
			}
		}
		if !alreadyBlocked {
			cur.BlockedIPs = normalizeBlockedIPsList(append(cur.BlockedIPs, ColabOneWorkflowShareBlockedIP{
				IP:        canonIP,
				BlockedAt: nowUnix,
				Reason:    reason,
				Country:   country,
			}))
			w.workflowShares[shareID] = cur
		}
		w.mu.Unlock()
		if !alreadyBlocked {
			if err := w.persistWorkflowShares(); err != nil {
				w.mu.Lock()
				w.workflowShares[shareID] = prevRec
				for digest, s := range kickedSessions {
					w.shareSessions[digest] = s
				}
				w.mu.Unlock()
				w.workflowShareOpMu.Unlock()
				return ColabOneWorkflowShareActionResult{}, err
			}
		}
		if kicked > 0 {
			w.persistWorkflowShareSessions()
		}
		w.workflowShareOpMu.Unlock()

		result.BlockedIP = canonIP
		result.KickedCount = kicked
		if kicked > 0 {
			result.Message = fmt.Sprintf("已拉黑 IP %s，并强制下线 %d 个会话", canonIP, kicked)
		} else {
			result.Message = fmt.Sprintf("已将 IP %s 加入该分享黑名单", canonIP)
		}
		w.logActivity(fmt.Sprintf("管理端已将 IP %s 加入分享 %s 黑名单（下线 %d 个会话）", canonIP, shareID, kicked), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.block_ip",
			Outcome:  "ok",
			ClientIP: canonIP,
			Country:  country,
			Summary:  result.Message,
			Detail:   reason,
		})
		w.emitWorkflowSharesChange(w.WorkflowSharesState())

	case "unblock_ip":
		canonIP, ok := canonicalizeShareIP(req.IP)
		if !ok {
			return ColabOneWorkflowShareActionResult{}, errors.New("IP 地址格式无效")
		}
		removed := false
		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		cur, exists := w.workflowShares[shareID]
		if !exists {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			return ColabOneWorkflowShareActionResult{}, errors.New("未找到对应的工作流分享链接")
		}
		prevRec := cur
		prevRec.BlockedIPs = append([]ColabOneWorkflowShareBlockedIP(nil), cur.BlockedIPs...)
		filtered := make([]ColabOneWorkflowShareBlockedIP, 0, len(cur.BlockedIPs))
		for _, entry := range cur.BlockedIPs {
			if entry.IP == canonIP {
				removed = true
				continue
			}
			filtered = append(filtered, entry)
		}
		if removed {
			cur.BlockedIPs = filtered
			w.workflowShares[shareID] = cur
		}
		w.mu.Unlock()
		if removed {
			if err := w.persistWorkflowShares(); err != nil {
				w.mu.Lock()
				w.workflowShares[shareID] = prevRec
				w.mu.Unlock()
				w.workflowShareOpMu.Unlock()
				return ColabOneWorkflowShareActionResult{}, err
			}
		}
		w.workflowShareOpMu.Unlock()

		result.BlockedIP = canonIP
		result.Message = fmt.Sprintf("已解除对 IP %s 的访问限制", canonIP)
		w.logActivity(fmt.Sprintf("管理端已将 IP %s 移出分享 %s 黑名单", canonIP, shareID), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.unblock_ip",
			Outcome:  "ok",
			ClientIP: canonIP,
			Summary:  result.Message,
		})
		w.emitWorkflowSharesChange(w.WorkflowSharesState())

	case "kick_sessions":
		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		kicked := 0
		for digest, s := range w.shareSessions {
			if s.shareID == shareID {
				delete(w.shareSessions, digest)
				kicked++
			}
		}
		w.mu.Unlock()
		if kicked > 0 {
			w.persistWorkflowShareSessions()
		}
		w.workflowShareOpMu.Unlock()
		result.KickedCount = kicked
		result.Message = fmt.Sprintf("已强制下线 %d 个活跃访客会话", kicked)
		w.logActivity(fmt.Sprintf("管理端已强制下线分享 %s 的 %d 个访客会话", shareID, kicked), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.kick_sessions",
			Outcome:  "ok",
			Summary:  result.Message,
		})
		w.emitWorkflowSharesChange(w.WorkflowSharesState())

	case "reset_cu":
		w.workflowShareOpMu.Lock()
		w.mu.Lock()
		cur, ok := w.workflowShares[shareID]
		if !ok {
			w.mu.Unlock()
			w.workflowShareOpMu.Unlock()
			return ColabOneWorkflowShareActionResult{}, errors.New("未找到对应的工作流分享链接")
		}
		cur.CUUsed = 0
		cur.QuotaVersion++
		for endpoint, owner := range w.shareGPUOwners {
			if owner.ShareID == shareID {
				delete(w.sharePolicySynced, endpoint)
			}
		}
		w.workflowShares[shareID] = cur
		w.clearShareForceReleaseCooldownForShareLocked(shareID)
		w.mu.Unlock()
		if err := w.persistWorkflowShares(); err != nil {
			w.workflowShareOpMu.Unlock()
			return ColabOneWorkflowShareActionResult{}, err
		}
		w.workflowShareOpMu.Unlock()
		result.Message = "已重置该分享的已用计算单元（CU）"
		if err := w.syncSharePendingPolicy(ctx, shareID); err != nil {
			return ColabOneWorkflowShareActionResult{}, err
		}
		w.mu.RLock()
		endpoints := w.shareOwnedEndpointsLocked(shareID)
		w.mu.RUnlock()
		for _, endpoint := range endpoints {
			if err := w.syncSharePolicy(ctx, endpoint); err != nil {
				return ColabOneWorkflowShareActionResult{}, err
			}
		}
		w.logActivity(fmt.Sprintf("管理端已重置分享 %s 的已用 CU 计数", shareID), "info")
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "governance",
			Action:   "admin.reset_cu",
			Outcome:  "ok",
			Summary:  result.Message,
		})
		w.emitWorkflowSharesChange(w.WorkflowSharesState())

	case "delete_output":
		rawTargets := make([]string, 0, 1+len(req.OutputIDs))
		if strings.TrimSpace(req.OutputID) != "" {
			rawTargets = append(rawTargets, req.OutputID)
		}
		rawTargets = append(rawTargets, req.OutputIDs...)
		seenTargets := make(map[string]bool, len(rawTargets))
		targetIDs := make([]string, 0, len(rawTargets))
		for _, rawID := range rawTargets {
			oid := strings.ToLower(strings.TrimSpace(rawID))
			if oid == "" {
				continue
			}
			if !outputIDRe.MatchString(oid) {
				return ColabOneWorkflowShareActionResult{}, errors.New("输出文件 ID 无效")
			}
			if seenTargets[oid] {
				continue
			}
			if !w.ownsOutputForShare(shareID, oid) {
				return ColabOneWorkflowShareActionResult{}, errors.New("该作品不属于此工作流分享")
			}
			seenTargets[oid] = true
			targetIDs = append(targetIDs, oid)
		}
		if len(targetIDs) == 0 {
			return ColabOneWorkflowShareActionResult{}, errors.New("输出文件 ID 无效")
		}
		for _, oid := range targetIDs {
			if w.opts.CallBridge != nil {
				if _, err := w.opts.CallBridge(ctx, "comfyui.output.delete", map[string]any{"id": oid}); err != nil {
					// If the underlying file is already gone/offline, still allow pruning the history entry.
					errLower := strings.ToLower(err.Error())
					if !strings.Contains(errLower, "不存在") &&
						!strings.Contains(errLower, "not found") &&
						!strings.Contains(errLower, "暂未就绪") &&
						!strings.Contains(errLower, "请先启动") {
						return ColabOneWorkflowShareActionResult{}, err
					}
				}
			}
			w.ForgetOutputOwnership(oid)
		}
		if len(targetIDs) > 1 {
			result.Message = fmt.Sprintf("已删除该图集的 %d 项作品记录", len(targetIDs))
		} else {
			result.Message = "已删除该作品记录"
		}
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:    "admin",
			Category: "output",
			Action:   "admin.delete_output",
			Outcome:  "ok",
			OutputID: targetIDs[0],
			Summary:  fmt.Sprintf("管理员%s", result.Message),
		})

	default:
		return ColabOneWorkflowShareActionResult{}, fmt.Errorf("不支持的操作类型：%s", action)
	}

	detail, err := w.getWorkflowShareDetailForRequest(ctx, shareID, r)
	if err != nil {
		return ColabOneWorkflowShareActionResult{}, err
	}
	result.Detail = detail
	return result, nil
}

// --- Guest ZIP Download Handler ---

func (w *ColabOneWebConsole) handleShareOutputsZip(rw http.ResponseWriter, r *http.Request, shareID string) {
	w.handleShareOutputsZipWithSession(rw, r, shareID, "")
}

func (w *ColabOneWebConsole) handleShareOutputsZipWithSession(rw http.ResponseWriter, r *http.Request, shareID, sessionID string) {
	ipInfo := w.resolveClientIPInfo(r)
	device := parseUserAgentDeviceLabel(r.UserAgent())
	if !isSameOriginDownloadRequest(r) {
		writeHeadAwareJSONError(rw, r, http.StatusForbidden, "跨源请求已被拒绝")
		return
	}

	w.mu.RLock()
	rec, exists := w.workflowShares[shareID]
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
				Action:    "output.download_zip",
				Outcome:   "blocked",
				SessionID: sessionID,
				ClientIP:  ipInfo.IP,
				IPSource:  ipInfo.Source,
				Country:   ipInfo.Country,
				Device:    device,
				Summary:   "尝试打包下载作品 ZIP 被拒绝",
				Detail:    "当前分享未开放作品下载权限",
			})
		}
		writeHeadAwareJSONError(rw, r, http.StatusForbidden, "当前分享未开放作品下载权限")
		return
	}

	rawIDs := strings.TrimSpace(r.URL.Query().Get("ids"))
	if rawIDs == "" {
		writeHeadAwareJSONError(rw, r, http.StatusBadRequest, "请至少选择一项有效作品")
		return
	}
	parts := strings.Split(rawIDs, ",")
	seen := make(map[string]bool, len(parts))
	ids := make([]string, 0, len(parts))
	for _, p := range parts {
		cleanID := strings.ToLower(strings.TrimSpace(p))
		if cleanID == "" {
			continue
		}
		if !outputIDRe.MatchString(cleanID) {
			writeHeadAwareJSONError(rw, r, http.StatusBadRequest, "输出文件 ID 无效")
			return
		}
		if seen[cleanID] {
			continue
		}
		if !w.ownsOutputForShare(shareID, cleanID) {
			writeHeadAwareJSONError(rw, r, http.StatusForbidden, "无权打包下载该作品文件")
			return
		}
		seen[cleanID] = true
		ids = append(ids, cleanID)
		if len(ids) > maxOutputZipItems {
			writeHeadAwareJSONError(rw, r, http.StatusBadRequest, fmt.Sprintf("单次打包下载作品数量不能超过 %d 项", maxOutputZipItems))
			return
		}
	}
	if len(ids) == 0 {
		writeHeadAwareJSONError(rw, r, http.StatusBadRequest, "请至少选择一项有效作品")
		return
	}

	if w.shareZipSem != nil {
		if r.Method == http.MethodHead {
			if len(w.shareZipSem) >= cap(w.shareZipSem) {
				rw.Header().Set("Retry-After", "2")
				writeHeadAwareJSONError(rw, r, http.StatusTooManyRequests, "当前打包下载任务过多，请稍后再试")
				return
			}
		} else {
			select {
			case w.shareZipSem <- struct{}{}:
				defer func() { <-w.shareZipSem }()
			default:
				w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
					Actor:     "guest",
					Category:  "output",
					Action:    "output.download_zip",
					Outcome:   "blocked",
					SessionID: sessionID,
					ClientIP:  ipInfo.IP,
					IPSource:  ipInfo.Source,
					Country:   ipInfo.Country,
					Device:    device,
					Summary:   "打包下载作品 ZIP 触发并发限流",
					Detail:    "当前打包下载任务过多，请稍后再试",
					OutputID:  ids[0],
				})
				rw.Header().Set("Retry-After", "2")
				writeJSON(rw, http.StatusTooManyRequests, map[string]any{
					"error":       "当前打包下载任务过多，请稍后再试",
					"retry_after": 2,
				})
				return
			}
		}
	}

	snap, _, snapErr := w.fetchShareRuntimeSnapshot(r.Context(), shareID, rec)
	if snapErr != nil || snap == nil {
		writeHeadAwareJSONError(rw, r, http.StatusServiceUnavailable, "当前无法访问作品文件，请稍后再试")
		return
	}
	runtimeReady := strings.TrimSpace(shareAsString(shareAsMap(snap["runtime"])["state"])) == "ready"
	liveRawByID := make(map[string]map[string]any)
	for _, rawOut := range shareAsSlice(snap["comfy_outputs"]) {
		outMap := shareAsMap(rawOut)
		if outMap == nil {
			continue
		}
		oid := strings.ToLower(strings.TrimSpace(shareAsString(outMap["id"])))
		if seen[oid] {
			liveRawByID[oid] = outMap
		}
	}

	items := make([]colabOneZipItemSpec, 0, len(ids))
	availCount := 0
	offlineCount := 0
	for _, id := range ids {
		outMap, found := liveRawByID[id]
		if !found {
			if !runtimeReady {
				offlineCount++
			}
			continue
		}
		storage := strings.ToLower(strings.TrimSpace(shareAsString(outMap["storage"])))
		if storage == "drive" {
			writeHeadAwareJSONError(rw, r, http.StatusForbidden, "该作品已归档至宿主云盘，分享模式下不可访问")
			return
		}
		if storage != "local_api" && !runtimeReady {
			offlineCount++
			continue
		}
		snapItem := extractSanitizedItemSnapshot(id, outMap)
		availCount++
		items = append(items, colabOneZipItemSpec{
			OutputID:  id,
			Filename:  snapItem.Filename,
			Extension: snapItem.Extension,
			Size:      snapItem.Size,
		})
	}
	if len(items) == 0 {
		if offlineCount > 0 {
			writeHeadAwareJSONError(rw, r, http.StatusServiceUnavailable, "当前算力服务暂未就绪，暂不可打包下载该作品文件")
		} else {
			writeHeadAwareJSONError(rw, r, http.StatusNotFound, "作品文件不存在或已清理")
		}
		return
	}

	headStatus := http.StatusOK
	headMsg := ""
	if r.Method == http.MethodHead && availCount == 0 {
		headStatus = http.StatusNotFound
		headMsg = ErrOutputMediaNotFound.Error()
	}

	zipName := strings.TrimSpace(r.URL.Query().Get("name"))
	if zipName == "" {
		if rec.Title != "" {
			zipName = rec.Title
		} else {
			zipName = "ColabOne-Share-Outputs"
		}
	}

	streamer := w.opts.StreamShareOutputMedia
	if streamer == nil {
		streamer = w.opts.StreamOutputMedia
	}

	shouldContinue := func() bool {
		w.mu.RLock()
		cur, ok := w.workflowShares[shareID]
		w.mu.RUnlock()
		return ok && cur.RevokedAt == 0 && cur.AllowDownloadOutput
	}

	if r.Method != http.MethodHead && len(items) > 0 {
		w.appendWorkflowShareAuditLog(shareID, ColabOneWorkflowShareAuditEntry{
			Actor:     "guest",
			Category:  "output",
			Action:    "output.download_zip",
			Outcome:   "ok",
			SessionID: sessionID,
			ClientIP:  ipInfo.IP,
			IPSource:  ipInfo.Source,
			Country:   ipInfo.Country,
			Device:    device,
			Summary:   fmt.Sprintf("打包下载 %d 项作品（ZIP）", len(items)),
			OutputID:  items[0].OutputID,
		})
	}

	w.streamOutputsZipHTTPWithStreamer(rw, r, items, zipName, streamer, true, shouldContinue, headStatus, headMsg)
}

// --- Host Authenticated Web Console HTTP Handlers for Detail / Update / Action ---

func (w *ColabOneWebConsole) handleHostWorkflowShareDetail(rw http.ResponseWriter, r *http.Request, shareID string) {
	detail, err := w.getWorkflowShareDetailForRequest(r.Context(), shareID, r)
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
	writeJSON(rw, http.StatusOK, detail)
}

func (w *ColabOneWebConsole) handleHostWorkflowShareUpdate(rw http.ResponseWriter, r *http.Request, shareID string) {
	r.Body = http.MaxBytesReader(rw, r.Body, maxWorkflowShareCreateBodyBytes)
	dec := json.NewDecoder(r.Body)
	var req ColabOneWorkflowShareUpdateRequest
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
	detail, err := w.updateWorkflowShareForRequest(r.Context(), shareID, req, r)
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
	writeJSON(rw, http.StatusOK, detail)
}

func (w *ColabOneWebConsole) handleHostWorkflowShareAction(rw http.ResponseWriter, r *http.Request, shareID string) {
	r.Body = http.MaxBytesReader(rw, r.Body, maxWorkflowShareCreateBodyBytes)
	dec := json.NewDecoder(r.Body)
	var req ColabOneWorkflowShareActionRequest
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
	res, err := w.runWorkflowShareActionForRequest(r.Context(), shareID, req, r)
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
	writeJSON(rw, http.StatusOK, res)
}
