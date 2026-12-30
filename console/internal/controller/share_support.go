package controller

import (
	"context"
	"encoding/json"
	"errors"
	"math"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// ColabOneShareMonitorTask summarizes a running task for real-time share CU metering.
type ColabOneShareMonitorTask struct {
	ID       string
	Kind     string
	State    string
	LocalAPI bool
}

// ColabOneShareMonitorInstance identifies one managed runtime independently of the selected desktop instance.
type ColabOneShareMonitorInstance struct {
	RuntimeID       string
	RuntimeState    string
	Rate            float64
	RateEstimated   bool
	RunningTasks    []ColabOneShareMonitorTask
	ShareID         string
	ShareStartToken string
}

// ColabOneShareMonitorTick delivers real-time account billing and runtime state
// to the workflow share manager on every controller monitor cycle or billing update.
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

type colabOneShareReleaseOverride struct {
	ReleaseMode        string  `json:"release_mode"`
	IdleMinutes        int     `json:"idle_minutes"`
	ShareID            string  `json:"share_id,omitempty"`
	ShareStartToken    string  `json:"share_start_token,omitempty"`
	QuotaKnown         bool    `json:"quota_known,omitempty"`
	CULimit            float64 `json:"cu_limit,omitempty"`
	CURemaining        float64 `json:"cu_remaining,omitempty"`
	TotalRate          float64 `json:"total_rate,omitempty"`
	QuotaVersion       int64   `json:"quota_version,omitempty"`
	Deadline           float64 `json:"deadline,omitempty"`
	DeadlineCalibrated bool    `json:"deadline_calibrated,omitempty"`
	AllocatedAt        float64 `json:"allocated_at,omitempty"`
}

type colabOneShareRuntimePolicies struct {
	Endpoints         map[string]colabOneShareReleaseOverride `json:"endpoints"`
	Pending           *colabOneShareReleaseOverride           `json:"pending,omitempty"`
	PreviousEndpoints map[string]bool                         `json:"previous_endpoints,omitempty"`
}

type colabOneSharePolicyApplied struct {
	ReleaseMode          string
	IdleMinutes          int
	IdleCountdownSeconds int
	SupportsReleaseModes bool
	Deadline             float64
}

func (c *ColabOneController) loadShareRuntimePolicies() {
	raw, _, err := readRegularFileBounded(filepath.Join(c.directory, "share-runtime-policies.json"), 1024*1024)
	if err != nil {
		return
	}
	var saved colabOneShareRuntimePolicies
	if json.Unmarshal(raw, &saved) != nil {
		return
	}
	sessions := c.vaultSessions()
	c.shareReleaseOverrides = make(map[string]colabOneShareReleaseOverride)
	valid := func(policy colabOneShareReleaseOverride) bool {
		return reColabOneShareScopeID.MatchString(policy.ShareID) && policy.ShareStartToken != "" &&
			(policy.ReleaseMode == COLABONE_RELEASE_MODE_IDLE || policy.ReleaseMode == COLABONE_RELEASE_MODE_NEVER) &&
			policy.IdleMinutes >= 1 && policy.IdleMinutes <= 240
	}
	for ep, policy := range saved.Endpoints {
		if _, exists := sessions[ep]; exists && valid(policy) {
			c.shareReleaseOverrides[ep] = policy
		}
	}
	// A process can exit after allocation but before Start publishes its result.
	// The accepted request's durable baseline identifies the newly allocated session.
	if saved.Pending != nil && valid(*saved.Pending) {
		for ep := range sessions {
			if !saved.PreviousEndpoints[ep] {
				c.shareReleaseOverrides[ep] = *saved.Pending
			}
		}
	}
}

func (c *ColabOneController) persistShareRuntimePolicies() error {
	if c.directory == "" {
		return nil
	}
	c.sharePolicyPersistMu.Lock()
	defer c.sharePolicyPersistMu.Unlock()
	c.mu.Lock()
	saved := colabOneShareRuntimePolicies{Endpoints: make(map[string]colabOneShareReleaseOverride)}
	for ep, policy := range c.shareReleaseOverrides {
		saved.Endpoints[ep] = policy
	}
	if c.pendingShareReleaseOverride != nil {
		pending := *c.pendingShareReleaseOverride
		saved.Pending = &pending
		saved.PreviousEndpoints = make(map[string]bool)
		for ep, existed := range c.pendingShareStartEndpoints {
			saved.PreviousEndpoints[ep] = existed
		}
	}
	c.mu.Unlock()
	return AtomicJSON(filepath.Join(c.directory, "share-runtime-policies.json"), saved)
}

func (c *ColabOneController) acceptPendingShareStart(shareID, token, releaseMode string, idleMinutes int, requests ...map[string]any) error {
	sessions := c.vaultSessions()
	c.setPendingShareReleaseOverride(releaseMode, idleMinutes)
	c.mu.Lock()
	c.pendingShareReleaseOverride.ShareID = shareID
	c.pendingShareReleaseOverride.ShareStartToken = token
	if len(requests) > 0 {
		if err := colabOneUpdateShareQuota(c.pendingShareReleaseOverride, requests[0], true); err != nil {
			c.pendingShareReleaseOverride = nil
			c.mu.Unlock()
			return err
		}
	}
	c.pendingShareStartEndpoints = make(map[string]bool, len(sessions))
	for ep := range sessions {
		c.pendingShareStartEndpoints[ep] = true
	}
	c.mu.Unlock()
	if err := c.persistShareRuntimePolicies(); err != nil {
		c.clearPendingShareReleaseOverride()
		return err
	}
	return nil
}

func colabOneUpdateShareQuota(policy *colabOneShareReleaseOverride, payload map[string]any, start bool) error {
	limitKey, remainingKey, rateKey, versionKey := "cu_limit", "cu_remaining", "share_total_rate", "quota_version"
	if start {
		limitKey, remainingKey, rateKey, versionKey = "_share_cu_limit", "_share_cu_remaining", "_share_total_rate", "_share_quota_version"
	}
	if _, exists := payload[limitKey]; !exists {
		return nil
	}
	limit, ok := asFloat(payload[limitKey])
	remaining, remainingOK := asFloat(payload[remainingKey])
	if !ok || !remainingOK || math.IsNaN(limit) || math.IsInf(limit, 0) || math.IsNaN(remaining) || math.IsInf(remaining, 0) || limit < 0 || remaining < 0 || (limit > 0 && remaining > limit) {
		return errors.New("分享 CU 配额参数无效")
	}
	rate, _ := asFloat(payload[rateKey])
	if rate < 0 || math.IsNaN(rate) || math.IsInf(rate, 0) {
		return errors.New("分享 CU 费率参数无效")
	}
	version, _ := asInt64(payload[versionKey])
	if version < 1 {
		version = 1
	}
	if policy.QuotaKnown && version < policy.QuotaVersion {
		return errors.New("分享 CU 配额版本已更新，请重试")
	}
	if policy.QuotaKnown && version > policy.QuotaVersion {
		// Only an explicit host budget change may extend a previously armed deadline.
		policy.Deadline = 0
		policy.DeadlineCalibrated = false
	}
	policy.QuotaKnown, policy.CULimit, policy.CURemaining = true, limit, remaining
	policy.TotalRate, policy.QuotaVersion = rate, version
	return nil
}

// armShareAllocationDeadline runs after allocation's fresh Account request and
// before uploading the service, closing the crash window before ConfigureRemote.
func (c *ColabOneController) armShareAllocationDeadline(endpoint string, aggregateRate float64) (float64, error) {
	c.mu.Lock()
	if c.pendingShareReleaseOverride == nil || c.pendingShareReleaseOverride.ShareID == "" {
		c.mu.Unlock()
		return 0, errors.New("分享启动请求已失效")
	}
	policy := *c.pendingShareReleaseOverride
	if !policy.QuotaKnown {
		c.mu.Unlock()
		return 0, errors.New("无法确认分享 CU 配额，已取消 GPU 启动")
	}
	policy.AllocatedAt = nowUnixFloat()
	if policy.CULimit > 0 {
		if aggregateRate <= 0 || math.IsNaN(aggregateRate) || math.IsInf(aggregateRate, 0) {
			c.mu.Unlock()
			return 0, errors.New("无法确认新实例的 CU 费率，已取消分享 GPU 启动，请稍后重试")
		}
		rate := math.Max(policy.TotalRate, aggregateRate)
		seconds := math.Min(30*24*3600, policy.CURemaining/rate*3600)
		if seconds < 60 {
			c.mu.Unlock()
			return 0, errors.New("分享剩余 CU 配额不足以安全完成 GPU 启动，请增加配额后重试")
		}
		policy.TotalRate = rate
		policy.Deadline = math.Floor(policy.AllocatedAt + seconds)
		policy.DeadlineCalibrated = true
	}
	if c.shareReleaseOverrides == nil {
		c.shareReleaseOverrides = make(map[string]colabOneShareReleaseOverride)
	}
	c.shareReleaseOverrides[endpoint] = policy
	c.pendingShareReleaseOverride = nil
	c.pendingShareStartEndpoints = nil
	c.mu.Unlock()
	if err := c.persistShareRuntimePolicies(); err != nil {
		return 0, err
	}
	return policy.Deadline, nil
}

// advanceShareDeadlineLocked arms a durable absolute deadline. Ordinary refreshes
// can only shorten it, even if the client restarted or metering was interrupted.
func (c *ColabOneController) advanceShareDeadlineLocked(policy *colabOneShareReleaseOverride, now float64) {
	if policy.QuotaKnown && policy.CULimit == 0 {
		policy.Deadline = 0
		return
	}
	rate := policy.TotalRate
	accountRate, _ := asFloat(asMap(c.data["account"])["rate"])
	if accountRate > rate {
		rate = accountRate
	}
	// Account-wide rate is a conservative upper bound for every owned subset;
	// it also prevents allocating the full remaining budget to each of N GPUs.
	rateKnown := policy.QuotaKnown && rate > 0 && !math.IsNaN(rate) && !math.IsInf(rate, 0) && (policy.DeadlineCalibrated || c.lastAuth >= policy.AllocatedAt)
	candidate := math.Floor(now + 60)
	if rateKnown {
		seconds := math.Min(30*24*3600, (policy.CURemaining/rate)*3600)
		candidate = math.Floor(now + math.Max(1, seconds))
	}
	mayCalibrate := !policy.DeadlineCalibrated && rateKnown && policy.Deadline > now
	if policy.Deadline <= 0 || candidate < policy.Deadline || mayCalibrate {
		policy.Deadline = candidate
	}
	if rateKnown {
		policy.DeadlineCalibrated = true
	}
}

func (c *ColabOneController) shareRemoteDeadline(endpoint string, supportsDeadline bool) (float64, bool, error) {
	c.mu.Lock()
	policy, exists := c.shareReleaseOverrides[endpoint]
	if !exists || policy.ShareID == "" {
		c.mu.Unlock()
		return 0, false, nil
	}
	constrained := !policy.QuotaKnown || policy.CULimit > 0
	if constrained && !supportsDeadline {
		c.mu.Unlock()
		return 0, true, errors.New("当前远端服务不支持分享 CU 配额保护，已拒绝无期限运行，请先升级远端服务")
	}
	previous := policy
	c.advanceShareDeadlineLocked(&policy, nowUnixFloat())
	c.shareReleaseOverrides[endpoint] = policy
	c.mu.Unlock()
	if policy != previous {
		if err := c.persistShareRuntimePolicies(); err != nil {
			return 0, constrained, err
		}
	}
	return policy.Deadline, constrained, nil
}

func (c *ColabOneController) isShareOwnedEndpointLocked(endpoint string) bool {
	ep := strings.TrimSpace(endpoint)
	if ep == "" || c.shareReleaseOverrides == nil {
		return false
	}
	return strings.TrimSpace(c.shareReleaseOverrides[ep].ShareID) != ""
}

func (c *ColabOneController) isShareOwnedEndpoint(endpoint string) bool {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return false
	}
	c.mu.Lock()
	owned := c.isShareOwnedEndpointLocked(ep)
	c.mu.Unlock()
	return owned
}

func (c *ColabOneController) shareOwnerSnapshot() map[string]string {
	c.mu.Lock()
	defer c.mu.Unlock()
	if len(c.shareReleaseOverrides) == 0 {
		return nil
	}
	out := make(map[string]string, len(c.shareReleaseOverrides))
	for ep, policy := range c.shareReleaseOverrides {
		if sid := strings.TrimSpace(policy.ShareID); sid != "" {
			out[ep] = sid
		}
	}
	return out
}

func (c *ColabOneController) runtimeForEndpointLocked(endpoint string) map[string]any {
	ep := strings.TrimSpace(endpoint)
	activeRT := asMap(c.data["runtime"])
	if ep == "" || ep == strings.TrimSpace(asString(activeRT["id"])) {
		return activeRT
	}
	if st := c.instanceStates[ep]; st != nil {
		return st.Runtime
	}
	return nil
}

func (c *ColabOneController) runtimeAndOutputsForEndpointLocked(endpoint string) (map[string]any, []any) {
	ep := strings.TrimSpace(endpoint)
	activeRT := asMap(c.data["runtime"])
	if ep == "" || ep == strings.TrimSpace(asString(activeRT["id"])) {
		return activeRT, asAnySlice(c.data["comfy_outputs"])
	}
	if st := c.instanceStates[ep]; st != nil {
		return st.Runtime, st.ComfyOutputs
	}
	return nil, nil
}

func (c *ColabOneController) findLiveOutputEndpointLocked(sessions map[string]map[string]any, outputID string, runtimeOnly bool) (string, map[string]any, *ColabOneDriveOutputRecord) {
	cleanID := strings.ToLower(strings.TrimSpace(outputID))
	if cleanID == "" {
		return "", nil, nil
	}
	matchOutputs := func(outputs []any) *ColabOneDriveOutputRecord {
		for _, rawItem := range outputs {
			m := asMap(rawItem)
			if m == nil {
				continue
			}
			if runtimeOnly && strings.EqualFold(strings.TrimSpace(asString(m["storage"])), "drive") {
				continue
			}
			if strings.EqualFold(asString(m["id"]), cleanID) {
				return driveOutputRecordFromMap(m)
			}
		}
		return nil
	}
	if activeRT := asMap(c.data["runtime"]); asString(activeRT["state"]) == "ready" {
		if rec := matchOutputs(asAnySlice(c.data["comfy_outputs"])); rec != nil {
			return strings.TrimSpace(asString(activeRT["id"])), activeRT, rec
		}
	}
	eps := make([]string, 0, len(c.instanceStates))
	for ep := range c.instanceStates {
		if _, exists := sessions[ep]; !exists {
			continue
		}
		eps = append(eps, ep)
	}
	sort.Strings(eps)
	for _, ep := range eps {
		st := c.instanceStates[ep]
		if st == nil || asString(asMap(st.Runtime)["state"]) != "ready" {
			continue
		}
		if rec := matchOutputs(st.ComfyOutputs); rec != nil {
			return ep, st.Runtime, rec
		}
	}
	return "", nil, nil
}

func (c *ColabOneController) runtimeHasCapability(endpoint, capability string) bool {
	if strings.TrimSpace(endpoint) == "" {
		return c.hasRemoteCapability(capability)
	}
	c.mu.Lock()
	rt := c.runtimeForEndpointLocked(endpoint)
	ok := runtimeSupportsCapability(rt, capability)
	c.mu.Unlock()
	return ok
}

func (c *ColabOneController) runtimeExplicitlyLacksCapability(endpoint, capability string) bool {
	if strings.TrimSpace(endpoint) == "" {
		return c.remoteExplicitlyLacksCapability(capability)
	}
	c.mu.Lock()
	rt := c.runtimeForEndpointLocked(endpoint)
	if rt == nil {
		c.mu.Unlock()
		return false
	}
	caps := asAnySlice(rt["capabilities"])
	lacks := len(caps) > 0 && !runtimeSupportsCapability(rt, capability)
	c.mu.Unlock()
	return lacks
}

func (c *ColabOneController) readyRuntimeLacksCapability(endpoint, capability string) bool {
	if strings.TrimSpace(endpoint) == "" {
		return c.readyRemoteLacksCapability(capability)
	}
	c.mu.Lock()
	rt := c.runtimeForEndpointLocked(endpoint)
	if rt == nil || asString(rt["state"]) != "ready" {
		c.mu.Unlock()
		return false
	}
	lacks := !runtimeSupportsCapability(rt, capability)
	c.mu.Unlock()
	return lacks
}

func (c *ColabOneController) shareCommandRuntime(payload map[string]any) (string, map[string]any, error) {
	ep := asTrimmedString(payload["_share_endpoint"])
	sessions := c.vaultSessions()
	if len(sessions) == 0 {
		return "", nil, errors.New("请先启动远端 GPU 实例")
	}
	if ep != "" {
		if _, exists := sessions[ep]; !exists {
			return "", nil, errors.New("目标实例已释放")
		}
	} else if c.activeEndpointFrom(sessions) == "" {
		return "", nil, errors.New("请先启动远端 GPU 实例")
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	rt := c.runtimeForEndpointLocked(ep)
	return ep, deepCopyMap(rt), nil
}

func (c *ColabOneController) handleShareRuntimeSnapshot(payload map[string]any) (any, error) {
	ep := asTrimmedString(payload["_share_endpoint"])
	sessions := c.vaultSessions()
	activeEP := c.activeEndpointFrom(sessions)

	c.mu.Lock()
	acct := deepCopyMap(asMap(c.data["account"]))
	op := deepCopyMap(asMap(c.data["operation"]))
	settings := deepCopyMap(c.settings)
	var rt map[string]any
	var remoteWorkflows []map[string]any
	var remoteTtsEngines []map[string]any
	var rawOutputs []any
	endpointAlive := false
	if ep != "" {
		if _, exists := sessions[ep]; exists {
			endpointAlive = true
			if ep == activeEP {
				rt = deepCopyMap(asMap(c.data["runtime"]))
				remoteWorkflows = deepCopyMapSlice(asMapSlice(c.data["workflows"]))
				remoteTtsEngines = deepCopyMapSlice(asMapSlice(c.data["tts_engines"]))
				rawOutputs = deepCopySlice(asAnySlice(c.data["comfy_outputs"]))
			} else if st := c.instanceStates[ep]; st != nil {
				rt = deepCopyMap(st.Runtime)
				remoteWorkflows = deepCopyMapSlice(st.Workflows)
				remoteTtsEngines = deepCopyMapSlice(st.TtsEngines)
				rawOutputs = deepCopySlice(st.ComfyOutputs)
			}
			if rt == nil {
				rt = map[string]any{"state": "starting", "id": ep}
			} else if strings.TrimSpace(asString(rt["id"])) == "" {
				rt["id"] = ep
			}
		}
	}
	if rt == nil {
		rt = map[string]any{"state": "stopped"}
	}
	if asString(rt["state"]) == "stopped" {
		remoteWorkflows = nil
		remoteTtsEngines = nil
		rawOutputs = nil
	}
	c.mu.Unlock()

	if acct == nil {
		acct = map[string]any{"logged_in": false}
	}
	rates, _, _ := colabOneShareRuntimeRates(acct, sessions)
	endpointRate := 0.0
	if ep != "" && endpointAlive {
		endpointRate = rates[ep]
	}

	c.mergeLocalTasksIntoRuntime(rt)

	mergedOutputs := normalizeColabOneOutputsWorkflowNames(rawOutputs)
	if mergedOutputs == nil {
		mergedOutputs = []any{}
	}
	mergedOutputs = c.enrichOutputsWithProvenance(c.mergeLocalAPIOutputsForSnapshot(mergedOutputs))

	driveAuthorized := false
	needsQuota := false
	if c.auth != nil {
		driveAuthorized = c.auth.HasDriveScope()
		needsQuota = c.auth.RequiresDriveQuotaProject()
	}
	cloudProject, _ := c.vault.Get("cloud_project")
	driveHeadless := driveAuthorized && (!needsQuota || asBool(cloudProject))
	canDirectRead, _ := c.driveDirectReadReady()

	publicSettings := map[string]any{
		"gpu":                      asString(settings["gpu"]),
		"allow_share_host_ai_keys": asBool(settings["allow_share_host_ai_keys"]),
	}
	accountOut := map[string]any{
		"logged_in": asBool(acct["logged_in"]),
		"rate":      endpointRate,
	}

	out := map[string]any{
		"endpoint_alive": endpointAlive,
		"runtime":        rt,
		"workflows":      c.mergeWorkflows(remoteWorkflows),
		"tts_engines":    c.mergeTtsEngines(remoteTtsEngines),
		"comfy_outputs":  mergedOutputs,
		"account":        accountOut,
		"settings":       publicSettings,
		"setup": map[string]any{
			"drive_headless": driveHeadless,
		},
		"drive_outputs_status": map[string]any{
			"can_direct_read": canDirectRead,
		},
	}
	if op != nil {
		out["operation"] = op
	}
	return out, nil
}

type colabOneShareOrigin struct {
	ShareID    string
	ShareLabel string
	RecordedAt int64
}

// SetShareLabelLookupHook registers a read-only lookup callback into webconsole
// so host instance lists and release previews can label share-owned GPUs.
func (c *ColabOneController) SetShareLabelLookupHook(fn func(shareID string) string) {
	c.shareHookMu.Lock()
	c.shareLabelLookupHook = fn
	c.shareHookMu.Unlock()
}

func (c *ColabOneController) lookupShareLabel(shareID string) string {
	sid := strings.TrimSpace(shareID)
	if sid == "" {
		return ""
	}
	c.shareHookMu.RLock()
	hook := c.shareLabelLookupHook
	c.shareHookMu.RUnlock()
	if hook != nil {
		return strings.TrimSpace(hook(sid))
	}
	return ""
}

// SetShareTaskLookupHook registers a read-only lookup callback into webconsole
// so workflow completion notifications can reliably identify shared-workflow outputs
// even across desktop restarts.
func (c *ColabOneController) SetShareTaskLookupHook(fn func(taskID string, outputIDs []string) (string, string, bool)) {
	c.shareHookMu.Lock()
	c.shareTaskLookupHook = fn
	c.shareHookMu.Unlock()
}

// SetShareExternalAPIPolicyHook registers a read-only lookup callback into webconsole
// so background relay workers (such as automatic API hand refinement) can verify
// whether a share is authorized to use external APIs and host-configured API keys.
func (c *ColabOneController) SetShareExternalAPIPolicyHook(fn func(shareID string) (bool, bool, bool)) {
	c.shareHookMu.Lock()
	c.shareExternalAPIPolicyHook = fn
	c.shareHookMu.Unlock()
}

func (c *ColabOneController) hasShareExternalAPIPolicyHook() bool {
	c.shareHookMu.RLock()
	hook := c.shareExternalAPIPolicyHook
	c.shareHookMu.RUnlock()
	return hook != nil
}

func (c *ColabOneController) lookupShareExternalAPIPolicy(shareID string) (bool, bool, bool) {
	sid := strings.TrimSpace(shareID)
	if sid == "" {
		return false, false, false
	}
	c.shareHookMu.RLock()
	hook := c.shareExternalAPIPolicyHook
	c.shareHookMu.RUnlock()
	if hook != nil {
		return hook(sid)
	}
	return false, false, false
}

func (c *ColabOneController) recordShareTaskOrigin(taskID, shareID, shareLabel string) {
	tid := strings.TrimSpace(taskID)
	sid := strings.TrimSpace(shareID)
	if tid == "" || sid == "" {
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.shareTaskOrigins == nil {
		c.shareTaskOrigins = make(map[string]colabOneShareOrigin)
	}
	if len(c.shareTaskOrigins) >= 512 {
		var oldestKey string
		var oldestTS int64
		for k, v := range c.shareTaskOrigins {
			if oldestKey == "" || v.RecordedAt < oldestTS {
				oldestKey = k
				oldestTS = v.RecordedAt
			}
		}
		if oldestKey != "" {
			delete(c.shareTaskOrigins, oldestKey)
		}
	}
	c.shareTaskOrigins[tid] = colabOneShareOrigin{
		ShareID:    sid,
		ShareLabel: strings.TrimSpace(shareLabel),
		RecordedAt: time.Now().Unix(),
	}
}

func (c *ColabOneController) lookupShareOriginForNotification(taskID string, outputIDs []string) (string, string, bool) {
	tid := strings.TrimSpace(taskID)
	if tid != "" {
		c.mu.Lock()
		origin, ok := c.shareTaskOrigins[tid]
		c.mu.Unlock()
		if ok && origin.ShareID != "" {
			return origin.ShareID, origin.ShareLabel, true
		}
	}
	c.shareHookMu.RLock()
	hook := c.shareTaskLookupHook
	c.shareHookMu.RUnlock()
	if hook != nil {
		return hook(tid, outputIDs)
	}
	return "", "", false
}

// SetShareMonitorHook registers a callback invoked on billing updates and monitor ticks
// so the webconsole workflow share manager can meter per-share CU usage and enforce quotas.
func (c *ColabOneController) SetShareMonitorHook(fn func(context.Context, ColabOneShareMonitorTick)) {
	c.shareHookMu.Lock()
	c.shareMonitorHook = fn
	c.shareHookMu.Unlock()
}

func (c *ColabOneController) emitShareMonitorTick(ctx context.Context, _ float64) {
	c.shareHookMu.RLock()
	hook := c.shareMonitorHook
	c.shareHookMu.RUnlock()
	if hook == nil {
		return
	}
	startGeneration := c.opGen.Load()
	startBusy := c.opBusy.Load()
	sessions := c.vaultSessions()
	now := nowUnixFloat()
	c.mu.Lock()
	if now <= c.lastShareTickTime {
		now = math.Nextafter(c.lastShareTickTime, math.Inf(1))
	}
	c.lastShareTickTime = now
	acct := deepCopyMap(asMap(c.data["account"]))
	rt := deepCopyMap(asMap(c.data["runtime"]))
	op := deepCopyMap(asMap(c.data["operation"]))
	opBusy := c.opBusy.Load()
	inventoryReady := c.shareInventoryReady && !startBusy && !opBusy && c.opGen.Load() == startGeneration
	instances := make([]ColabOneShareMonitorInstance, 0, len(sessions))
	knownIDs := make([]string, 0, len(sessions))
	rates, estimatedRates, assignmentCount := colabOneShareRuntimeRates(acct, sessions)
	for ep := range sessions {
		knownIDs = append(knownIDs, ep)
		var instanceRT map[string]any
		if ep == asString(rt["id"]) {
			instanceRT = rt
		} else if st := c.instanceStates[ep]; st != nil {
			instanceRT = st.Runtime
		}
		state := asTrimmedString(instanceRT["state"])
		if state == "" || state == "stopped" {
			state = "unknown"
		}
		instance := ColabOneShareMonitorInstance{RuntimeID: ep, RuntimeState: state, RunningTasks: colabOneShareMonitorTasks(instanceRT)}
		if policy, ok := c.shareReleaseOverrides[ep]; ok {
			instance.ShareID, instance.ShareStartToken = policy.ShareID, policy.ShareStartToken
		}
		instance.Rate = rates[ep]
		instance.RateEstimated = estimatedRates[ep]
		instances = append(instances, instance)
	}
	c.mu.Unlock()
	sort.Strings(knownIDs)
	sort.Slice(instances, func(i, j int) bool { return instances[i].RuntimeID < instances[j].RuntimeID })

	c.mergeLocalTasksIntoRuntime(rt)

	tick := ColabOneShareMonitorTick{
		Now:                      now,
		LoggedIn:                 asBool(acct["logged_in"]),
		RuntimeState:             strings.TrimSpace(asString(rt["state"])),
		RuntimeID:                strings.TrimSpace(asString(rt["id"])),
		OpBusy:                   opBusy,
		Instances:                instances,
		KnownRuntimeIDs:          knownIDs,
		InventoryReady:           inventoryReady,
		OperationKind:            asTrimmedString(op["kind"]),
		OperationShareID:         asTrimmedString(op["share_id"]),
		OperationShareStartToken: asTrimmedString(op["share_start_token"]),
		Assignments:              assignmentCount,
	}
	if bal, ok := asFloat(acct["balance"]); ok {
		tick.Balance = bal
		tick.HasBalance = true
	}
	if rate, ok := asFloat(acct["rate"]); ok && rate > 0 {
		tick.Rate = rate
	}
	tick.RunningTasks = colabOneShareMonitorTasks(rt)
	if c.opBusy.Load() || c.opGen.Load() != startGeneration {
		// A start, release or selection can mutate sessions outside c.mu. Never
		// treat such a mixed snapshot as proof that an owned runtime disappeared.
		tick.InventoryReady = false
	}
	hook(ctx, tick)
}

// The provider currently exposes an account-wide CU rate. Allocate its unknown
// portion across all assignments, including instances outside this client, so
// managed shares neither receive a zero rate nor absorb external-instance costs.
func colabOneShareRuntimeRates(acct map[string]any, sessions map[string]map[string]any) (map[string]float64, map[string]bool, int) {
	ids := make(map[string]bool, len(sessions))
	for ep := range sessions {
		ids[ep] = true
	}
	rates := make(map[string]float64)
	estimated := make(map[string]bool)
	for _, instance := range asMapSlice(acct["instances"]) {
		ep := asTrimmedString(instance["id"])
		if ep == "" {
			continue
		}
		ids[ep] = true
		if rate, ok := asFloat(instance["rate"]); ok && rate > 0 && !math.IsInf(rate, 0) && !math.IsNaN(rate) {
			rates[ep] = rate
		}
	}
	count, _ := asInt(acct["assignments"])
	if count < len(ids) {
		count = len(ids)
	}
	totalRate, _ := asFloat(acct["rate"])
	if totalRate <= 0 || math.IsInf(totalRate, 0) || math.IsNaN(totalRate) {
		return rates, estimated, count
	}
	explicitTotal := 0.0
	for _, rate := range rates {
		explicitTotal += rate
	}
	if explicitTotal > totalRate {
		// Inconsistent rate samples must not over-attribute the account's total.
		clear(rates)
		explicitTotal = 0
	}
	unknownCount := count - len(rates)
	if unknownCount > 0 {
		share := math.Max(0, totalRate-explicitTotal) / float64(unknownCount)
		for ep := range ids {
			if _, known := rates[ep]; !known {
				rates[ep], estimated[ep] = share, true
			}
		}
	}
	return rates, estimated, count
}

func colabOneShareMonitorTasks(rt map[string]any) []ColabOneShareMonitorTask {
	var tasks []ColabOneShareMonitorTask
	for _, rawTask := range asAnySlice(rt["tasks"]) {
		tm := asMap(rawTask)
		if tm == nil {
			continue
		}
		state := strings.ToLower(strings.TrimSpace(asString(tm["state"])))
		if state != "running" && state != "queued" {
			continue
		}
		tid := strings.TrimSpace(asString(tm["id"]))
		if tid == "" {
			continue
		}
		tasks = append(tasks, ColabOneShareMonitorTask{
			ID:       tid,
			Kind:     strings.TrimSpace(asString(tm["kind"])),
			State:    state,
			LocalAPI: asBool(tm["local_api"]),
		})
	}

	return tasks
}

func (c *ColabOneController) releasePolicyForEndpointLocked(endpoint string) (mode string, idleMin int, cuLimit float64, countdownSec int) {
	mode, idleMin, cuLimit, countdownSec = c.currentReleasePolicyLocked()
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		if rt := asMap(c.data["runtime"]); rt != nil {
			ep = strings.TrimSpace(asString(rt["id"]))
		}
	}
	if ep != "" && c.shareReleaseOverrides != nil {
		if ov, ok := c.shareReleaseOverrides[ep]; ok {
			if ov.ReleaseMode == COLABONE_RELEASE_MODE_NEVER {
				return COLABONE_RELEASE_MODE_NEVER, ov.IdleMinutes, 0, countdownSec
			}
			if ov.IdleMinutes >= 1 {
				return COLABONE_RELEASE_MODE_IDLE, ov.IdleMinutes, 0, countdownSec
			}
		}
	}
	if c.pendingShareReleaseOverride != nil {
		ov := *c.pendingShareReleaseOverride
		if ov.ReleaseMode == COLABONE_RELEASE_MODE_NEVER {
			return COLABONE_RELEASE_MODE_NEVER, ov.IdleMinutes, 0, countdownSec
		}
		if ov.IdleMinutes >= 1 {
			return COLABONE_RELEASE_MODE_IDLE, ov.IdleMinutes, 0, countdownSec
		}
	}
	return mode, idleMin, cuLimit, countdownSec
}

func (c *ColabOneController) setPendingShareReleaseOverride(releaseMode string, idleMinutes int) {
	mode := normalizeColabOneReleaseMode(releaseMode)
	if mode != COLABONE_RELEASE_MODE_NEVER {
		mode = COLABONE_RELEASE_MODE_IDLE
	}
	if idleMinutes < 1 {
		idleMinutes = 30
	}
	if idleMinutes > 240 {
		idleMinutes = 240
	}
	c.mu.Lock()
	c.pendingShareReleaseOverride = &colabOneShareReleaseOverride{
		ReleaseMode: mode,
		IdleMinutes: idleMinutes,
	}
	c.mu.Unlock()
}

func (c *ColabOneController) clearPendingShareReleaseOverride() {
	c.mu.Lock()
	changed := c.pendingShareReleaseOverride != nil
	c.pendingShareReleaseOverride = nil
	c.pendingShareStartEndpoints = nil
	c.mu.Unlock()
	if changed {
		_ = c.persistShareRuntimePolicies()
	}
}

func (c *ColabOneController) retainPendingShareRuntimeOwnership(sessions map[string]map[string]any) {
	c.mu.Lock()
	changed := false
	if pending := c.pendingShareReleaseOverride; pending != nil && pending.ShareID != "" {
		if c.shareReleaseOverrides == nil {
			c.shareReleaseOverrides = make(map[string]colabOneShareReleaseOverride)
		}
		for ep := range sessions {
			if !c.pendingShareStartEndpoints[ep] {
				c.shareReleaseOverrides[ep] = *pending
				changed = true
			}
		}
	}
	c.mu.Unlock()
	if changed {
		_ = c.persistShareRuntimePolicies()
	}
}

func (c *ColabOneController) promotePendingShareReleaseOverride(endpoint string) error {
	ep := strings.TrimSpace(endpoint)
	c.mu.Lock()
	if c.pendingShareReleaseOverride == nil {
		c.mu.Unlock()
		return nil
	}
	if ep != "" && c.pendingShareReleaseOverride != nil {
		if c.shareReleaseOverrides == nil {
			c.shareReleaseOverrides = make(map[string]colabOneShareReleaseOverride)
		}
		policy := *c.pendingShareReleaseOverride
		policy.AllocatedAt = nowUnixFloat()
		c.advanceShareDeadlineLocked(&policy, policy.AllocatedAt)
		c.shareReleaseOverrides[ep] = policy
	}
	c.pendingShareReleaseOverride = nil
	c.pendingShareStartEndpoints = nil
	c.mu.Unlock()
	return c.persistShareRuntimePolicies()
}

func (c *ColabOneController) clearShareReleaseOverride(endpoint string) {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return
	}
	c.mu.Lock()
	_, changed := c.shareReleaseOverrides[ep]
	delete(c.shareReleaseOverrides, ep)
	c.mu.Unlock()
	if changed {
		_ = c.persistShareRuntimePolicies()
	}
}

func (c *ColabOneController) handleRuntimeSharePolicy(ctx context.Context, payload map[string]any) (any, error) {
	ep := strings.TrimSpace(asString(payload["endpoint"]))
	mode := normalizeColabOneReleaseMode(payload["release_mode"])
	if mode != COLABONE_RELEASE_MODE_NEVER {
		mode = COLABONE_RELEASE_MODE_IDLE
	}
	idleMin, ok := asInt(payload["idle_minutes"])
	if !ok || idleMin < 1 {
		idleMin = 30
	}
	if idleMin > 240 {
		return nil, errors.New("空闲时间必须在 1 至 240 分钟之间")
	}
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	startToken := asTrimmedString(payload["_share_start_token"])
	if ep == "" && shareID != "" {
		if startToken == "" {
			return nil, errors.New("分享启动请求编号无效")
		}
		c.mu.Lock()
		if pending := c.pendingShareReleaseOverride; pending != nil && pending.ShareID == shareID && pending.ShareStartToken == startToken {
			policy := *pending
			policy.ReleaseMode, policy.IdleMinutes = mode, idleMin
			if err := colabOneUpdateShareQuota(&policy, payload, false); err != nil {
				c.mu.Unlock()
				return nil, err
			}
			c.pendingShareReleaseOverride = &policy
			c.mu.Unlock()
			if err := c.persistShareRuntimePolicies(); err != nil {
				return nil, err
			}
			return map[string]any{"ok": true, "applied": true, "pending": true}, nil
		}
		var endpoints []string
		for endpoint, policy := range c.shareReleaseOverrides {
			if policy.ShareID == shareID && policy.ShareStartToken == startToken {
				endpoints = append(endpoints, endpoint)
			}
		}
		c.mu.Unlock()
		if len(endpoints) == 0 {
			return nil, errors.New("分享启动请求已结束")
		}
		allApplied := true
		for _, endpoint := range endpoints {
			request := deepCopyMap(payload)
			request["endpoint"] = endpoint
			result, err := c.handleRuntimeSharePolicy(ctx, request)
			if err != nil {
				return nil, err
			}
			allApplied = allApplied && asBool(asMap(result)["applied"])
		}
		return map[string]any{"ok": true, "applied": allApplied}, nil
	}
	if ep == "" {
		ep = c.activeEndpoint()
	}
	if ep == "" {
		return map[string]any{"ok": true, "applied": false}, nil
	}
	c.mu.Lock()
	if c.shareReleaseOverrides == nil {
		c.shareReleaseOverrides = make(map[string]colabOneShareReleaseOverride)
	}
	previous := c.shareReleaseOverrides[ep]
	if shareID == "" {
		shareID = previous.ShareID
	}
	if startToken == "" {
		startToken = previous.ShareStartToken
	}
	policy := previous
	policy.ReleaseMode, policy.IdleMinutes, policy.ShareID, policy.ShareStartToken = mode, idleMin, shareID, startToken
	if err := colabOneUpdateShareQuota(&policy, payload, false); err != nil {
		c.mu.Unlock()
		return nil, err
	}
	c.advanceShareDeadlineLocked(&policy, nowUnixFloat())
	c.shareReleaseOverrides[ep] = policy
	durableChanged := previous.ReleaseMode != policy.ReleaseMode || previous.IdleMinutes != policy.IdleMinutes || previous.Deadline != policy.Deadline || previous.QuotaKnown != policy.QuotaKnown || previous.CULimit != policy.CULimit || previous.QuotaVersion != policy.QuotaVersion || previous.DeadlineCalibrated != policy.DeadlineCalibrated || previous.ShareID != policy.ShareID || previous.ShareStartToken != policy.ShareStartToken
	c.mu.Unlock()
	if durableChanged {
		if err := c.persistShareRuntimePolicies(); err != nil {
			return nil, err
		}
	}

	if c.opBusy.Load() {
		return map[string]any{"ok": true, "applied": false}, nil
	}
	rpcEP := ep
	if rpcEP == c.activeEndpoint() {
		rpcEP = ""
	}
	pushed, err := c.configureRemote(ctx, rpcEP, false)
	if err != nil {
		return nil, err
	}
	if pushed {
		_ = c.RefreshRemote(ctx, rpcEP)
	}
	return map[string]any{
		"ok":           true,
		"applied":      true,
		"release_mode": mode,
		"idle_minutes": idleMin,
	}, nil
}

// ForceReleaseEndpointForShareQuota immediately stops and releases a share-owned
// GPU runtime (best-effort prepare-release followed by forced release), logging
// the quota or host-intervention reason without touching unrelated instances.
func (c *ColabOneController) ForceReleaseEndpointForShareQuota(
	endpoint string,
	reason string,
) bool {
	started, _ := c.forceReleaseEndpointForShareQuota(endpoint, reason)
	return started
}

func (c *ColabOneController) forceReleaseEndpointForShareQuota(endpoint, reason string) (bool, error) {
	targetEP := strings.TrimSpace(endpoint)
	if targetEP == "" {
		targetEP = c.activeEndpoint()
	}
	if targetEP == "" {
		return false, errors.New("未指定需要释放的实例")
	}
	if _, exists := c.vaultSessions()[targetEP]; !exists {
		return false, nil
	}
	title := strings.TrimSpace(reason)
	if title == "" {
		title = "分享配额已用尽，正在立即释放远端 GPU"
	}
	_, err := c.asyncOperation(
		title,
		func() error {
			c.log(title, "GPU", "warning")
			sessionsMap := c.vaultSessions()
			if _, exists := sessionsMap[targetEP]; !exists {
				return nil
			}
			shareID := c.shareIDForEndpoint(targetEP)
			activeEP := c.activeEndpoint()
			gpuName := ""
			c.mu.Lock()
			if st := c.instanceStates[targetEP]; st != nil {
				gpuName = asString(asMap(st.Runtime["gpu"])["name"])
			}
			if gpuName == "" && targetEP == activeEP {
				gpuName = asString(asMap(asMap(c.data["runtime"])["gpu"])["name"])
			}
			c.mu.Unlock()
			rpcEP := targetEP
			if targetEP == activeEP {
				rpcEP = ""
			}
			prepCtx, cancelPrep := context.WithTimeout(c.rootCtx, 15*time.Second)
			if _, err := c.remote(prepCtx, "POST", "prepare-release?auto=1", nil, rpcEP, 15*time.Second); err != nil {
				c.log("释放前远端收尾未完全成功，仍将继续强制释放实例以停止计费："+SafeMessage(err.Error()), "GPU", "warning")
			}
			cancelPrep()
			if err := c.releaseEndpoint(c.rootCtx, true, true, targetEP); err != nil {
				return err
			}
			c.log("已完成分享关联 GPU 实例释放", "GPU", "info")
			if shareID != "" && (strings.Contains(title, "配额") || strings.Contains(strings.ToLower(title), "quota") || strings.Contains(strings.ToLower(title), "cu")) {
				c.notifyShareGPUAutoReleased(shareID, targetEP, gpuName, "cu_limit")
			}
			return nil
		},
		map[string]any{
			"kind":     "share_force_release",
			"endpoint": targetEP,
		},
		func() error {
			if c.stop.IsSet() {
				return errors.New("客户端正在关闭")
			}
			if _, exists := c.vaultSessions()[targetEP]; !exists {
				return errors.New("目标实例已释放")
			}
			return nil
		},
	)
	return err == nil, err
}

func (c *ColabOneController) handleRuntimeShareForceRelease(payload map[string]any) (any, error) {
	ep := strings.TrimSpace(asString(payload["endpoint"]))
	if ep == "" {
		return nil, errors.New("未指定需要释放的实例")
	}
	reason := strings.TrimSpace(asString(payload["reason"]))
	started, err := c.forceReleaseEndpointForShareQuota(ep, reason)
	if err != nil {
		return nil, err
	}
	return map[string]any{
		"ok":              true,
		"started":         started,
		"already_stopped": !started,
	}, nil
}

func (c *ColabOneController) handleShareCleanup(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil || shareID == "" {
		return nil, errors.New("分享编号无效")
	}
	if err := errors.Join(
		c.cleanupShareAIProviders(shareID),
		c.cleanupShareFashionModels(shareID),
		c.cleanupShareWorkflowPresets(shareID),
		c.cleanupShareAudioLibrary(shareID),
		c.cleanupShareAnimeCast(shareID),
		c.cleanupShareAnimeProjects(shareID),
		c.cleanupShareNotifications(shareID),
	); err != nil {
		return nil, err
	}
	return map[string]any{"ok": true, "share_id": shareID}, nil
}

func (c *ColabOneController) handleShareGuestConfigSummary(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil || shareID == "" {
		return nil, errors.New("分享编号无效")
	}
	allowHost := asBool(payload["_allow_host_api_keys"])
	providers := c.aiProvidersSummaryForScope(shareID)
	effectiveProviders := c.aiProvidersSummaryForShare(shareID, allowHost)
	hostSummary := c.aiProvidersSummary()
	modelCount := c.countFashionModelsForScope(shareID)
	return map[string]any{
		"ok":                       true,
		"share_id":                 shareID,
		"ai_providers":             providers,
		"effective_ai_providers":   effectiveProviders,
		"host_global_allowed":      c.allowShareHostAIKeys(),
		"host_openai_configured":   asBool(asMap(hostSummary["openai"])["configured"]),
		"host_volcengine_configured": asBool(asMap(hostSummary["volcengine"])["configured"]),
		"model_count":              modelCount,
	}, nil
}
