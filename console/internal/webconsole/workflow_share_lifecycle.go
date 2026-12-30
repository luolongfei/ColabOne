package webconsole

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"
)

// Ownership survives active-instance changes and process restarts. A launch token
// binds the accepted controller operation to its eventual endpoint.
type colabOneShareGPUOwner struct {
	ShareID    string `json:"share_id"`
	StartToken string `json:"start_token,omitempty"`
}

type colabOneShareGPUStart struct {
	ShareID    string  `json:"share_id"`
	Accepted   bool    `json:"accepted"`
	AcceptedAt float64 `json:"accepted_at,omitempty"`
}

type colabOneShareCommandContext struct {
	shareID string
	gpu     bool
	cancel  context.CancelFunc
}

func (w *ColabOneWebConsole) ensureShareGPULifecycleLocked() {
	if w.shareCommandInflight == nil {
		w.shareCommandInflight = make(map[string]int)
	}
	if w.shareRecoveredCommands == nil {
		w.shareRecoveredCommands = make(map[string]bool)
	}
	if w.shareGPUOwners == nil {
		w.shareGPUOwners = make(map[string]colabOneShareGPUOwner)
	}
	if w.shareGPUStarts == nil {
		w.shareGPUStarts = make(map[string]colabOneShareGPUStart)
	}
	if w.shareGPUMeters == nil {
		w.shareGPUMeters = make(map[string]colabOneShareMeterAnchor)
	}
	if w.sharePolicySynced == nil {
		w.sharePolicySynced = make(map[string]bool)
	}
	if w.shareMonitorInstances == nil {
		w.shareMonitorInstances = make(map[string]ColabOneShareMonitorInstance)
	}
	// Import the previous on-disk format and old in-process integrations once.
	if w.gpuOwnerShareID != "" && w.gpuOwnerRuntimeID != "" {
		if _, exists := w.shareGPUOwners[w.gpuOwnerRuntimeID]; !exists {
			w.shareGPUOwners[w.gpuOwnerRuntimeID] = colabOneShareGPUOwner{ShareID: w.gpuOwnerShareID}
		}
	}
	for endpoint, owner := range w.shareGPUOwners {
		if owner.StartToken == "" {
			digest := sha256.Sum256([]byte("colabone:share-runtime:" + owner.ShareID + ":" + endpoint))
			owner.StartToken = hex.EncodeToString(digest[:16])
			w.shareGPUOwners[endpoint] = owner
		}
	}
}

func (w *ColabOneWebConsole) ownsShareGPULocked(shareID, endpoint string) bool {
	if owner, ok := w.shareGPUOwners[endpoint]; ok {
		return owner.ShareID == shareID
	}
	return endpoint != "" && w.gpuOwnerRuntimeID == endpoint && w.gpuOwnerShareID == shareID
}

func (w *ColabOneWebConsole) isAnyShareOwnedGPULocked(endpoint string) bool {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return false
	}
	if owner, ok := w.shareGPUOwners[ep]; ok && strings.TrimSpace(owner.ShareID) != "" {
		return true
	}
	return w.gpuOwnerRuntimeID == ep && strings.TrimSpace(w.gpuOwnerShareID) != ""
}

func (w *ColabOneWebConsole) shareHasGPULocked(shareID string) bool {
	for _, owner := range w.shareGPUOwners {
		if owner.ShareID == shareID {
			return true
		}
	}
	return w.gpuOwnerShareID == shareID && w.gpuOwnerRuntimeID != ""
}

func (w *ColabOneWebConsole) shareGPUStartLocked(shareID string) (string, bool) {
	for token, start := range w.shareGPUStarts {
		if start.ShareID == shareID {
			return token, true
		}
	}
	return "", w.gpuStartShareID == shareID
}

func (w *ColabOneWebConsole) forgetShareGPUStartLocked(token string) {
	delete(w.shareGPUStarts, token)
	if w.gpuStartToken == token {
		w.gpuStartToken, w.gpuStartShareID = "", ""
	}
}

func (w *ColabOneWebConsole) clearShareForceReleaseCooldownForShareLocked(shareID string) {
	if len(w.lastShareForceReleaseAt) == 0 || shareID == "" {
		return
	}
	suffix := ":" + shareID
	for k := range w.lastShareForceReleaseAt {
		if k == shareID || strings.HasSuffix(k, suffix) {
			delete(w.lastShareForceReleaseAt, k)
		}
	}
}

func (w *ColabOneWebConsole) clearShareForceReleaseCooldownForEndpointLocked(endpoint string) {
	if len(w.lastShareForceReleaseAt) == 0 || endpoint == "" {
		return
	}
	prefix := endpoint + ":"
	for k := range w.lastShareForceReleaseAt {
		if strings.HasPrefix(k, prefix) {
			delete(w.lastShareForceReleaseAt, k)
		}
	}
}

func isShareGPUTouchingCommand(action string, payload map[string]any) bool {
	if strings.HasPrefix(action, "comfyui.") || strings.HasPrefix(action, "runtime.") {
		return true
	}
	switch action {
	case "fashion.model.generate_hero", "fashion.model.generate_views",
		"anime.cast.generate_views", "anime.keyframe.generate", "anime.keyframe.edit":
		engine := strings.ToLower(strings.TrimSpace(shareAsString(payload["engine"])))
		return engine != "api_openai" && engine != "api_volcengine"
	case "audio.extract.upload.init", "audio.extract.upload.chunk", "audio.extract.upload.finish",
		"audio.extract.probe", "audio.extract.sam3_preview":
		return true
	case "audio.library.import_output":
		return strings.TrimSpace(shareAsString(payload["data"])) == ""
	}
	return false
}

func shareSnapshotOperation(snap map[string]any) (map[string]any, bool) {
	op := shareAsMap(snap["operation"])
	return op, shareAsBool(op["running"])
}

// OnShareMonitorTick processes a complete controller inventory. Unknown/stopped
// active snapshots never prove an inactive endpoint was released.
func (w *ColabOneWebConsole) OnShareMonitorTick(ctx context.Context, tick ColabOneShareMonitorTick) {
	if ctx == nil {
		ctx = context.Background()
	}
	now := w.now()
	ts := tick.Now
	if ts <= 0 || math.IsNaN(ts) || math.IsInf(ts, 0) {
		ts = float64(now.UnixNano()) / 1e9
	}
	instances := append([]ColabOneShareMonitorInstance(nil), tick.Instances...)
	knownRuntimeIDs := make(map[string]bool, len(tick.KnownRuntimeIDs))
	for _, endpoint := range tick.KnownRuntimeIDs {
		knownRuntimeIDs[endpoint] = true
	}
	if len(instances) == 0 && strings.TrimSpace(tick.RuntimeID) != "" {
		instances = append(instances, ColabOneShareMonitorInstance{RuntimeID: tick.RuntimeID, RuntimeState: tick.RuntimeState, Rate: tick.Rate, RunningTasks: tick.RunningTasks})
	}
	type quotaTarget struct {
		shareID, endpoint string
		taskIDs           []string
		release           bool
	}
	var targets []quotaTarget
	var policies []struct {
		endpoint string
		owner    colabOneShareGPUOwner
		rec      colabOneWorkflowShareRecord
	}
	var deleting []string
	var exhaustedShares []string
	changed, persist := false, false
	w.mu.Lock()
	if w.closed || (w.lastShareMonitorTime > 0 && ts <= w.lastShareMonitorTime) {
		w.mu.Unlock()
		return
	}
	w.lastShareMonitorTime = ts
	w.ensureShareGPULifecycleLocked()
	seenTokens := make(map[string]bool)
	for _, inst := range instances {
		ep := strings.TrimSpace(inst.RuntimeID)
		if ep == "" {
			continue
		}
		w.shareMonitorInstances[ep] = inst
		if inst.ShareID != "" {
			if _, exists := w.workflowShares[inst.ShareID]; exists {
				owner := colabOneShareGPUOwner{ShareID: inst.ShareID, StartToken: inst.ShareStartToken}
				if w.shareGPUOwners[ep] != owner {
					w.shareGPUOwners[ep] = owner
					changed, persist = true, true
				}
			}
		}
		if inst.ShareStartToken != "" {
			seenTokens[inst.ShareStartToken] = true
			stillStarting := tick.OpBusy && tick.OperationKind == "runtime_start" && tick.OperationShareStartToken == inst.ShareStartToken
			if start, exists := w.shareGPUStarts[inst.ShareStartToken]; exists && start.ShareID == inst.ShareID && !stillStarting {
				w.forgetShareGPUStartLocked(inst.ShareStartToken)
				changed, persist = true, true
			}
		}
	}
	if tick.InventoryReady {
		w.shareInventoryReady = true
		w.shareKnownRuntimeIDs = knownRuntimeIDs
		allObserved := true
		for _, inst := range instances {
			if inst.RuntimeState != "ready" && inst.RuntimeState != "stopped" {
				allObserved = false
			}
			for _, task := range inst.RunningTasks {
				if _, tracked := w.shareTasks[task.ID]; !tracked && (task.State == "running" || task.State == "queued") {
					allObserved = false
				}
			}
		}
		if allObserved {
			for sid := range w.shareRecoveredCommands {
				delete(w.shareRecoveredCommands, sid)
				persist = true
			}
		}
		known := make(map[string]bool, len(tick.KnownRuntimeIDs))
		for _, ep := range tick.KnownRuntimeIDs {
			known[strings.TrimSpace(ep)] = true
		}
		for ep := range w.shareGPUOwners {
			if !known[ep] {
				delete(w.shareGPUOwners, ep)
				delete(w.shareGPUMeters, ep)
				delete(w.sharePolicySynced, ep)
				delete(w.shareMonitorInstances, ep)
				w.clearShareForceReleaseCooldownForEndpointLocked(ep)
				changed, persist = true, true
			}
		}
		for ep := range w.shareMonitorInstances {
			if !known[ep] {
				delete(w.shareMonitorInstances, ep)
				delete(w.shareGPUMeters, ep)
			}
		}
		if !tick.OpBusy {
			for token, start := range w.shareGPUStarts {
				if start.Accepted && !seenTokens[token] && ts > start.AcceptedAt {
					w.forgetShareGPUStartLocked(token)
					changed, persist = true, true
				}
			}
		}
	}
	// Legacy fields are an active-view projection only; endpoint ownership is authoritative.
	w.gpuOwnerShareID, w.gpuOwnerRuntimeID = "", ""
	if owner, ok := w.shareGPUOwners[tick.RuntimeID]; ok {
		w.gpuOwnerShareID, w.gpuOwnerRuntimeID = owner.ShareID, tick.RuntimeID
	}
	counts := make(map[string]int)
	gpuCounts := make(map[string]int)
	countedTasks := make(map[string]bool)
	for _, inst := range instances {
		ep := strings.TrimSpace(inst.RuntimeID)
		if ep == "" {
			continue
		}
		runningShares := make(map[string]bool)
		tasksByShare := make(map[string][]string)
		for _, task := range inst.RunningTasks {
			tracked, ok := w.shareTasks[task.ID]
			if !ok || (task.State != "running" && task.State != "queued") {
				continue
			}
			counts[tracked.ShareID]++
			countedTasks[task.ID] = true
			if !task.LocalAPI && !tracked.LocalAPI {
				gpuCounts[tracked.ShareID]++
				tasksByShare[tracked.ShareID] = append(tasksByShare[tracked.ShareID], task.ID)
				if task.State == "running" {
					runningShares[tracked.ShareID] = true
				}
			}
		}
		owner, owned := w.shareGPUOwners[ep]
		// Billing continues while the controller still owns the allocation, even
		// when its remote control service is temporarily unreachable.
		if inst.RuntimeState == "ready" || (owned && knownRuntimeIDs[ep]) {
			anchor := w.shareGPUMeters[ep]
			delta := 0.0
			useBalance := len(instances) == 1 && tick.Assignments <= 1 && tick.HasBalance
			if anchor.initialized {
				dt := ts - anchor.timestamp
				rate := inst.Rate
				if rate <= 0 && len(instances) == 1 && tick.Assignments <= 1 {
					rate = tick.Rate
				}
				if dt > 0 && dt <= 600 && rate > 0 {
					delta = rate * dt / 3600
				}
				if useBalance && anchor.hasBalance && tick.Balance < anchor.balance && anchor.balance-tick.Balance <= 500 {
					drop := anchor.balance - tick.Balance
					delta = math.Max(0, drop-anchor.unsettledDebt)
					anchor.unsettledDebt = math.Max(0, anchor.unsettledDebt-drop)
				} else {
					if useBalance && tick.Balance > anchor.balance+0.01 {
						anchor.unsettledDebt = 0
					}
					anchor.unsettledDebt += delta
				}
			}
			anchor.initialized, anchor.timestamp, anchor.runtimeID = true, ts, ep
			anchor.hasBalance = useBalance
			if useBalance {
				anchor.balance = tick.Balance
			}
			w.shareGPUMeters[ep] = anchor
			if owned {
				runningShares = map[string]bool{owner.ShareID: true}
			}
			if delta > 0 && len(runningShares) > 0 {
				for sid := range runningShares {
					if rec, ok := w.workflowShares[sid]; ok {
						rec.CUUsed += delta / float64(len(runningShares))
						w.workflowShares[sid] = rec
						changed = true
					}
				}
				w.shareCUPendingPersist += delta
			}
			if owned && inst.RuntimeState == "ready" && (!w.sharePolicySynced[ep] || w.workflowShares[owner.ShareID].CULimit > 0) {
				if rec, ok := w.workflowShares[owner.ShareID]; ok && !rec.DeleteRequested && rec.RevokedAt == 0 {
					policies = append(policies, struct {
						endpoint string
						owner    colabOneShareGPUOwner
						rec      colabOneWorkflowShareRecord
					}{ep, owner, rec})
				}
			}
		}
		if owned {
			if _, exists := tasksByShare[owner.ShareID]; !exists {
				tasksByShare[owner.ShareID] = nil
			}
		}
		for sid, taskIDs := range tasksByShare {
			rec, ok := w.workflowShares[sid]
			if !ok || (!isShareCUExhausted(rec) && !rec.DeleteRequested && !rec.StopGPURequested && rec.RevokedAt == 0) {
				continue
			}
			key := ep + ":" + sid
			if last, ok := w.lastShareForceReleaseAt[key]; ok && now.Sub(last) < shareForceReleaseCooldown {
				continue
			}
			targets = append(targets, quotaTarget{sid, ep, append([]string(nil), taskIDs...), owned && owner.ShareID == sid})
		}
	}
	// Local API tasks are not tied to an endpoint, but remain relevant to deletion.
	for _, task := range tick.RunningTasks {
		if task.LocalAPI && !countedTasks[task.ID] {
			if tracked, ok := w.shareTasks[task.ID]; ok {
				counts[tracked.ShareID]++
			}
		}
	}
	w.shareActiveTaskCounts = counts
	for sid, rec := range w.workflowShares {
		_, starting := w.shareGPUStartLocked(sid)
		hasBoundResources := w.shareHasGPULocked(sid) || starting || gpuCounts[sid] > 0 || counts[sid] > 0 || w.shareCommandInflight[sid] > 0 || w.shareRecoveredCommands[sid]
		if isShareCUExhausted(rec) {
			exhaustedShares = append(exhaustedShares, sid)
		}
		if rec.StopGPURequested && tick.InventoryReady {
			if !w.shareHasGPULocked(sid) && !starting && gpuCounts[sid] == 0 && w.shareCommandInflight[sid] == 0 && !w.shareRecoveredCommands[sid] && (rec.RevokedAt == 0 || counts[sid] == 0) {
				rec.StopGPURequested = false
				w.workflowShares[sid] = rec
				persist = true
			}
		}
		if rec.DeleteRequested || rec.StopGPURequested || (rec.RevokedAt > 0 && hasBoundResources) {
			deleting = append(deleting, sid)
		}
	}
	if w.shareCUPendingPersist >= shareCUPersistMinDelta || (w.shareCUPendingPersist > 0 && now.Sub(w.lastShareCUPersistAt) >= shareCUPersistMaxInterval) {
		persist = true
		w.shareCUPendingPersist = 0
		w.lastShareCUPersistAt = now
	}
	w.mu.Unlock()
	if persist {
		_ = w.persistWorkflowShares()
	}
	for _, sid := range exhaustedShares {
		w.cancelShareCommandRequests(sid, false)
		w.cancelShareFashionModelRequests(sid, false)
	}
	for _, policy := range policies {
		if w.opts.CallBridge == nil {
			break
		}
		policyCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
		if err := w.syncSharePolicy(policyCtx, policy.endpoint); err != nil && policy.rec.CULimit > 0 {
			w.mu.Lock()
			if current, exists := w.workflowShares[policy.owner.ShareID]; exists {
				current.StopGPURequested = true
				w.workflowShares[policy.owner.ShareID] = current
			}
			w.mu.Unlock()
			_ = w.persistWorkflowShares()
			releaseCtx, cancelRelease := context.WithTimeout(context.WithoutCancel(ctx), 15*time.Second)
			_, _ = w.releaseShareEndpoint(releaseCtx, policy.endpoint, "无法确认远端 CU 配额保护，正在停止该分享算力")
			cancelRelease()
		}
		cancel()
	}
	for _, target := range targets {
		w.cancelShareCommandRequests(target.shareID, false)
		w.cancelShareFashionModelRequests(target.shareID, false)
		if w.opts.CallBridge == nil {
			break
		}
		enforceCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
		for _, tid := range target.taskIDs {
			_, _ = w.opts.CallBridge(enforceCtx, "task.cancel", map[string]any{"id": tid, "_share_endpoint": target.endpoint})
		}
		accepted := true
		if target.release {
			_, err := w.releaseShareEndpoint(enforceCtx, target.endpoint, "分享配额已用尽或分享已删除，正在释放对应 GPU 实例")
			accepted = err == nil
		}
		cancel()
		if accepted {
			w.mu.Lock()
			w.lastShareForceReleaseAt[target.endpoint+":"+target.shareID] = now
			w.mu.Unlock()
		}
	}
	for _, sid := range deleting {
		// Retain the tombstone until both the inventory and task state confirm cleanup.
		w.mu.RLock()
		rec := w.workflowShares[sid]
		w.mu.RUnlock()
		_, _, _ = w.stopShareActiveResources(ctx, sid, true, !rec.DeleteRequested && rec.RevokedAt == 0, true, "分享已停用或删除，正在释放对应 GPU 实例")
		if tick.InventoryReady && rec.DeleteRequested {
			_, _ = w.finalizeDeletedWorkflowShare(sid)
		}
	}
	if changed || len(targets) > 0 {
		w.emitWorkflowSharesChange(w.WorkflowSharesState())
	} else {
		w.maybeEmitSharePresenceChange()
	}
}

func (w *ColabOneWebConsole) releaseShareEndpoint(ctx context.Context, endpoint, reason string) (bool, error) {
	if w.opts.CallBridge == nil {
		return false, errors.New("控制器桥接未初始化")
	}
	raw, err := w.opts.CallBridge(ctx, "runtime.share_force_release", map[string]any{"endpoint": endpoint, "reason": reason})
	if err != nil {
		return false, err
	}
	var result map[string]any
	if json.Unmarshal([]byte(raw), &result) != nil {
		return false, errors.New("释放操作返回格式无效")
	}
	if shareAsBool(result["already_stopped"]) {
		w.mu.Lock()
		delete(w.shareGPUOwners, endpoint)
		delete(w.sharePolicySynced, endpoint)
		delete(w.shareGPUMeters, endpoint)
		w.clearShareForceReleaseCooldownForEndpointLocked(endpoint)
		if w.gpuOwnerRuntimeID == endpoint {
			w.gpuOwnerShareID, w.gpuOwnerRuntimeID = "", ""
		}
		w.mu.Unlock()
		_ = w.persistWorkflowShares()
		return true, nil
	}
	if !shareAsBool(result["started"]) {
		return false, errors.New("GPU 释放操作未受理，请等待当前操作完成后重试")
	}
	return true, nil
}

func (w *ColabOneWebConsole) stopShareActiveResources(ctx context.Context, shareID string, cancelAllTasks, gpuTasksOnly, releaseOwnedGPU bool, reason string) ([]string, bool, error) {
	if cancelAllTasks {
		w.cancelShareCommandRequests(shareID, !gpuTasksOnly)
	}
	if cancelAllTasks {
		w.cancelShareFashionModelRequests(shareID, !gpuTasksOnly)
	}
	if ctx == nil {
		ctx = context.Background()
	}
	if w.opts.CallBridge == nil {
		return nil, false, errors.New("控制器桥接未初始化")
	}
	snap := w.fetchSnapshotMap(ctx)
	rt := shareAsMap(snap["runtime"])
	op, operationRunning := shareSnapshotOperation(snap)
	w.mu.Lock()
	w.ensureShareGPULifecycleLocked()
	endpoints := w.shareOwnedEndpointsLocked(shareID)
	token, starting := w.shareGPUStartLocked(shareID)
	tasks := make(map[string]colabOneShareTrackedTask)
	for tid, task := range w.shareTasks {
		if task.ShareID == shareID {
			tasks[tid] = task
		}
	}
	liveTasks := make(map[string]ColabOneShareMonitorTask)
	for _, inst := range w.shareMonitorInstances {
		for _, task := range inst.RunningTasks {
			liveTasks[task.ID] = task
		}
	}
	for _, raw := range shareAsSlice(rt["tasks"]) {
		m := shareAsMap(raw)
		id := shareAsString(m["id"])
		liveTasks[id] = ColabOneShareMonitorTask{ID: id, Kind: shareAsString(m["kind"]), State: shareAsString(m["state"]), LocalAPI: shareAsBool(m["local_api"])}
	}
	activeCount := 0
	for id, tracked := range tasks {
		if task, ok := liveTasks[id]; ok && (task.State == "running" || task.State == "queued") {
			activeCount++
		} else if !ok && tracked.FinishedAt == 0 {
			endpoint := tracked.HostRuntimeID
			confirmedAbsent := !tracked.LocalAPI && w.shareInventoryReady && endpoint != "" && !w.shareKnownRuntimeIDs[endpoint]
			if observed, exists := w.shareMonitorInstances[endpoint]; exists && w.shareInventoryReady && observed.RuntimeState == "ready" && w.lastShareMonitorTime > float64(tracked.StartedAt) {
				confirmedAbsent = true
			}
			if snap != nil && (tracked.LocalAPI || (shareAsString(rt["id"]) == endpoint && shareAsString(rt["state"]) == "ready")) {
				confirmedAbsent = true
			}
			if !confirmedAbsent {
				activeCount++
			}
		}
	}
	w.shareActiveTaskCounts[shareID] = activeCount
	w.mu.Unlock()
	var cancelled []string
	var failures []error
	if cancelAllTasks {
		for tid, tracked := range tasks {
			task, exists := liveTasks[tid]
			if !exists || (task.State != "running" && task.State != "queued") || (gpuTasksOnly && (tracked.LocalAPI || task.LocalAPI)) {
				continue
			}
			payload := map[string]any{"id": tid}
			if !tracked.LocalAPI && !task.LocalAPI && tracked.HostRuntimeID != "" {
				payload["_share_endpoint"] = tracked.HostRuntimeID
			}
			if _, err := w.opts.CallBridge(ctx, "task.cancel", payload); err != nil {
				failures = append(failures, err)
			} else {
				cancelled = append(cancelled, tid)
			}
		}
	}
	released := false
	if releaseOwnedGPU {
		if starting {
			if operationRunning && shareAsString(op["kind"]) == "runtime_start" {
				payload := map[string]any{}
				if token != "" {
					payload["_share_start_token"] = token
				}
				if _, err := w.opts.CallBridge(ctx, "runtime.start.cancel", payload); err != nil {
					failures = append(failures, err)
				} else {
					released = true
				}
			} else {
				failures = append(failures, errors.New("分享算力启动请求仍在确认中，已保留停止请求并将重试"))
			}
		}
		for _, endpoint := range endpoints {
			if starting && operationRunning && shareAsString(op["kind"]) == "runtime_start" {
				w.mu.RLock()
				owner := w.shareGPUOwners[endpoint]
				w.mu.RUnlock()
				if owner.StartToken == token {
					continue
				}
			}
			accepted, err := w.releaseShareEndpoint(ctx, endpoint, reason)
			if err != nil {
				failures = append(failures, err)
			} else {
				released = released || accepted
			}
		}
	}
	return cancelled, released, errors.Join(failures...)
}

func (w *ColabOneWebConsole) finalizeDeletedWorkflowShare(shareID string) (bool, error) {
	w.workflowShareOpMu.Lock()
	defer w.workflowShareOpMu.Unlock()
	w.mu.Lock()
	rec, exists := w.workflowShares[shareID]
	_, starting := w.shareGPUStartLocked(shareID)
	if !exists || !rec.DeleteRequested || w.shareHasGPULocked(shareID) || starting || w.shareActiveTaskCounts[shareID] > 0 || w.shareCommandInflight[shareID] > 0 || w.shareRecoveredCommands[shareID] {
		w.mu.Unlock()
		return !exists, nil
	}
	w.mu.Unlock()
	// Retain the durable tombstone until credential/model cleanup succeeds too.
	if w.opts.CallBridge != nil {
		ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		_, err := w.opts.CallBridge(ctx, "share.cleanup", map[string]any{"_share_id": shareID})
		cancel()
		if err != nil {
			return false, err
		}
	}
	w.mu.Lock()
	delete(w.workflowShares, shareID)
	w.mu.Unlock()
	if err := w.persistWorkflowShares(); err != nil {
		w.mu.Lock()
		w.workflowShares[shareID] = rec
		w.mu.Unlock()
		return false, err
	}
	w.mu.Lock()
	for tid, task := range w.shareTasks {
		if task.ShareID == shareID {
			delete(w.shareTasks, tid)
		}
	}
	for id, owner := range w.shareInputs {
		if owner.shareID == shareID {
			delete(w.shareInputs, id)
		}
	}
	delete(w.sharePreviewOwners, shareID)
	delete(w.shareActiveTaskCounts, shareID)
	delete(w.shareAuditLogs, shareID)
	delete(w.shareLastOnlineCounts, shareID)
	w.clearShareForceReleaseCooldownForShareLocked(shareID)
	w.mu.Unlock()
	_ = w.persistWorkflowShares()
	w.persistWorkflowShareAuditLogs()
	w.logActivity(fmt.Sprintf("已删除工作流分享记录 %s", shareID), "info")
	return true, nil
}
func (w *ColabOneWebConsole) shareOwnedEndpointsLocked(shareID string) []string {
	var endpoints []string
	for endpoint, owner := range w.shareGPUOwners {
		if owner.ShareID == shareID {
			endpoints = append(endpoints, endpoint)
		}
	}
	sort.Strings(endpoints)
	return endpoints
}

func (w *ColabOneWebConsole) syncSharePolicy(ctx context.Context, endpoint string) error {
	if w.opts.CallBridge == nil {
		return errors.New("控制器桥接未初始化")
	}
	w.sharePolicyOpMu.Lock()
	defer w.sharePolicyOpMu.Unlock()
	w.mu.RLock()
	owner, owned := w.shareGPUOwners[endpoint]
	rec, exists := w.workflowShares[owner.ShareID]
	totalRate := 0.0
	for ep, candidate := range w.shareGPUOwners {
		if candidate.ShareID == owner.ShareID {
			totalRate += w.shareMonitorInstances[ep].Rate
		}
	}
	w.mu.RUnlock()
	if !owned || !exists || rec.DeleteRequested {
		return nil
	}
	raw, err := w.opts.CallBridge(ctx, "runtime.share_policy", map[string]any{"endpoint": endpoint, "release_mode": rec.ReleaseMode, "idle_minutes": rec.IdleMinutes, "_share_id": owner.ShareID, "_share_start_token": owner.StartToken, "cu_limit": rec.CULimit, "cu_remaining": math.Max(0, rec.CULimit-rec.CUUsed), "share_total_rate": totalRate, "quota_version": rec.QuotaVersion})
	if err != nil {
		return err
	}
	var result map[string]any
	if json.Unmarshal([]byte(raw), &result) == nil && shareAsBool(result["applied"]) {
		w.mu.Lock()
		current := w.workflowShares[owner.ShareID]
		if w.shareGPUOwners[endpoint] == owner && current.ReleaseMode == rec.ReleaseMode && current.IdleMinutes == rec.IdleMinutes {
			w.sharePolicySynced[endpoint] = true
		}
		w.mu.Unlock()
	}
	return nil
}

func (w *ColabOneWebConsole) syncSharePendingPolicy(ctx context.Context, shareID string) error {
	if w.opts.CallBridge == nil {
		return nil
	}
	w.sharePolicyOpMu.Lock()
	defer w.sharePolicyOpMu.Unlock()
	w.mu.RLock()
	token, starting := w.shareGPUStartLocked(shareID)
	rec, exists := w.workflowShares[shareID]
	w.mu.RUnlock()
	if !starting || token == "" || !exists || rec.DeleteRequested {
		return nil
	}
	_, err := w.opts.CallBridge(ctx, "runtime.share_policy", map[string]any{
		"endpoint": "", "_share_id": shareID, "_share_start_token": token,
		"release_mode": rec.ReleaseMode, "idle_minutes": rec.IdleMinutes,
		"cu_limit": rec.CULimit, "cu_remaining": math.Max(0, rec.CULimit-rec.CUUsed), "share_total_rate": 0,
		"quota_version": rec.QuotaVersion,
	})
	return err
}

func (w *ColabOneWebConsole) ownsShareGPU(shareID, endpoint string) bool {
	w.mu.RLock()
	defer w.mu.RUnlock()
	return w.ownsShareGPULocked(shareID, endpoint)
}

func (w *ColabOneWebConsole) shareHasGPU(shareID string) bool {
	w.mu.RLock()
	defer w.mu.RUnlock()
	return w.shareHasGPULocked(shareID)
}

func (w *ColabOneWebConsole) beginShareCommand(shareID string) error {
	_, _, err := w.beginShareCommandContext(context.Background(), shareID, "", nil)
	return err
}

func (w *ColabOneWebConsole) beginShareCommandContext(ctx context.Context, shareID, action string, payload map[string]any) (context.Context, uint64, error) {
	requestCtx, cancel := context.WithCancel(ctx)
	w.mu.Lock()
	w.ensureShareGPULifecycleLocked()
	rec, exists := w.workflowShares[shareID]
	if w.closed || !exists || rec.RevokedAt > 0 || rec.DeleteRequested {
		w.mu.Unlock()
		cancel()
		return nil, 0, errors.New("分享会话已失效")
	}
	w.shareCommandSequence++
	requestID := w.shareCommandSequence
	if w.shareCommandContexts == nil {
		w.shareCommandContexts = make(map[uint64]colabOneShareCommandContext)
	}
	gpu := isShareGPUTouchingCommand(action, payload)
	w.shareCommandContexts[requestID] = colabOneShareCommandContext{shareID: shareID, gpu: gpu, cancel: cancel}
	w.shareCommandInflight[shareID]++
	w.mu.Unlock()
	if err := w.persistWorkflowShares(); err != nil {
		w.mu.Lock()
		w.shareCommandInflight[shareID]--
		delete(w.shareCommandContexts, requestID)
		w.mu.Unlock()
		cancel()
		return nil, 0, err
	}
	return requestCtx, requestID, nil
}

func (w *ColabOneWebConsole) endShareCommandContext(shareID string, requestID uint64) {
	w.mu.Lock()
	entry := w.shareCommandContexts[requestID]
	delete(w.shareCommandContexts, requestID)
	w.mu.Unlock()
	if entry.cancel != nil {
		entry.cancel()
	}
	w.endShareCommand(shareID)
}

func (w *ColabOneWebConsole) cancelShareCommandRequests(shareID string, includeLocalAPI bool) {
	w.mu.RLock()
	var cancels []context.CancelFunc
	for _, entry := range w.shareCommandContexts {
		if entry.shareID == shareID && (includeLocalAPI || entry.gpu) {
			cancels = append(cancels, entry.cancel)
		}
	}
	w.mu.RUnlock()
	for _, cancel := range cancels {
		cancel()
	}
}

func (w *ColabOneWebConsole) shareTaskCancelPayload(shareID, taskID string) map[string]any {
	payload := map[string]any{"id": taskID}
	w.mu.RLock()
	task, exists := w.shareTasks[taskID]
	w.mu.RUnlock()
	if exists && task.ShareID == shareID && !task.LocalAPI && task.HostRuntimeID != "" {
		payload["_share_endpoint"] = task.HostRuntimeID
	}
	return payload
}

func (w *ColabOneWebConsole) endShareCommand(shareID string) {
	w.mu.Lock()
	if w.shareCommandInflight[shareID] > 0 {
		w.shareCommandInflight[shareID]--
	}
	if w.shareCommandInflight[shareID] == 0 {
		delete(w.shareCommandInflight, shareID)
	}
	w.mu.Unlock()
	_ = w.persistWorkflowShares()
}
