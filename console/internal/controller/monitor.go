package controller

import (
	"context"
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
	"time"
)

func isGPUInstance(inst map[string]any) bool {
	variant := strings.ToUpper(asString(inst["variant"]))
	accel := strings.ToUpper(asString(inst["accelerator"]))
	if variant == "GPU" {
		return true
	}
	return accel != "" && accel != "CPU" && accel != "NONE" && accel != "TPU"
}

func (c *ColabOneController) isShuttingDown(ctx context.Context) bool {
	return c.stop.IsSet() || (ctx != nil && ctx.Err() != nil)
}

func (c *ColabOneController) closeExternalObserver(endpoint string, shutdownKernel bool) {
	if c.provider == nil {
		return
	}
	c.provider.CloseObserver(endpoint, shutdownKernel)
}

func (c *ColabOneController) resetMonitorToAuto(closeObserver, clearObservations bool) {
	c.monitorMu.Lock()
	c.monitorMode = "auto"
	c.monitorEndpoint = ""
	c.monitorPaused = false
	c.monitorGen++
	if clearObservations {
		c.externalObservations = make(map[string]map[string]any)
	}
	c.monitorMu.Unlock()
	if closeObserver {
		c.closeExternalObserver("", true)
	}
	c.observerWake.Set()
}

func (c *ColabOneController) resolveMonitorInstances(
	enriched []map[string]any,
	activeRuntime map[string]any,
	activeEP string,
) ([]map[string]any, string, bool) {
	byID := make(map[string]map[string]any, len(enriched))
	managedItems := make([]map[string]any, 0)
	extGPUItems := make([]map[string]any, 0)
	extOtherItems := make([]map[string]any, 0)

	for _, item := range enriched {
		ep := asString(item["id"])
		if ep == "" {
			continue
		}
		if _, dup := byID[ep]; dup {
			continue
		}
		byID[ep] = item
		if asBool(item["managed"]) {
			managedItems = append(managedItems, item)
		} else if isGPUInstance(item) {
			extGPUItems = append(extGPUItems, item)
		} else {
			extOtherItems = append(extOtherItems, item)
		}
	}

	sort.SliceStable(managedItems, func(i, j int) bool {
		ai := asBool(managedItems[i]["active"]) || asString(managedItems[i]["id"]) == activeEP
		aj := asBool(managedItems[j]["active"]) || asString(managedItems[j]["id"]) == activeEP
		if ai != aj {
			return ai
		}
		return false
	})

	ordered := make([]map[string]any, 0, len(managedItems)+len(extGPUItems)+len(extOtherItems))
	ordered = append(ordered, managedItems...)
	ordered = append(ordered, extGPUItems...)
	ordered = append(ordered, extOtherItems...)

	rtState := asString(activeRuntime["state"])
	if rtState == "" {
		rtState = "stopped"
	}

	c.monitorMu.Lock()
	mode := c.monitorMode
	selected := c.monitorEndpoint
	if mode == "manual" {
		if _, exists := byID[selected]; exists {
			c.monitorMu.Unlock()
			return ordered, selected, false
		}
		if selected != "" {
			// Selected instance stopped or disappeared -> fall back cleanly to auto.
			c.monitorMode = "auto"
			c.monitorEndpoint = ""
			c.monitorPaused = false
			c.monitorGen++
		}
	}
	c.monitorMu.Unlock()

	// Auto selection priority:
	// 1. Current machine's active managed instance
	// 2. Any other managed instance on this machine
	// 3. Local starting/releasing/disconnected runtime before allocation lands
	// 4. First running remote GPU instance
	// 5. First running remote non-GPU instance
	if activeEP != "" {
		if _, exists := byID[activeEP]; exists {
			return ordered, activeEP, true
		}
	}
	if len(managedItems) > 0 {
		return ordered, asString(managedItems[0]["id"]), true
	}
	if rtState == "starting" || rtState == "releasing" || rtState == "disconnected" {
		return ordered, asString(activeRuntime["id"]), true
	}
	if len(extGPUItems) > 0 {
		return ordered, asString(extGPUItems[0]["id"]), true
	}
	if len(extOtherItems) > 0 {
		return ordered, asString(extOtherItems[0]["id"]), true
	}
	if rtState != "stopped" {
		return ordered, asString(activeRuntime["id"]), true
	}
	return ordered, "", true
}

func (c *ColabOneController) buildMonitorSnapshot(
	enriched []map[string]any,
	activeRuntime map[string]any,
	decoratedModels []map[string]any,
	activeEP string,
) map[string]any {
	ordered, targetEP, isAuto := c.resolveMonitorInstances(enriched, activeRuntime, activeEP)

	c.monitorMu.Lock()
	paused := c.monitorPaused
	obsMap := make(map[string]map[string]any, len(c.externalObservations))
	for k, v := range c.externalObservations {
		obsMap[k] = deepCopyMap(v)
	}
	c.monitorMu.Unlock()

	byID := make(map[string]map[string]any, len(ordered))
	options := make([]map[string]any, 0, len(ordered))
	for _, item := range ordered {
		ep := asString(item["id"])
		if ep != "" {
			byID[ep] = item
		}
		isManaged := asBool(item["managed"])
		var optSource, optState, gpuName, loadedModel string
		var loc map[string]any
		if isManaged {
			optSource = "local"
			optState = asString(item["state"])
			if optState == "" {
				optState = "ready"
			}
			gpuName = asString(item["gpu_name"])
			loadedModel = asString(item["loaded_model"])
			loc = asMap(item["location"])
		} else {
			obs := obsMap[ep]
			if asString(obs["source"]) == "remote_colabone" {
				optSource = "remote_colabone"
			} else {
				optSource = "remote_readonly"
			}
			if paused && ep == targetEP {
				optState = "paused"
			} else if obs != nil && asMap(obs["runtime"]) != nil {
				optState = asString(obs["state"])
				if optState == "" {
					optState = "ready"
				}
			} else if obs != nil && asString(obs["error"]) != "" {
				optState = "error"
			} else if ep == targetEP {
				optState = "connecting"
			} else {
				optState = "idle"
			}
			obsRT := asMap(obs["runtime"])
			obsGPU := asMap(obsRT["gpu"])
			gpuName = asString(obsGPU["name"])
			if gpuName == "" {
				gpuName = asString(item["gpu_name"])
			}
			loadedModel = asString(obs["loaded_model_name"])
			if loadedModel == "" {
				loadedModel = asString(item["loaded_model"])
			}
			loc = asMap(obsRT["location"])
			if len(loc) == 0 {
				loc = asMap(item["location"])
			}
		}
		opt := map[string]any{
			"id":           ep,
			"managed":      isManaged,
			"active":       asBool(item["active"]) && isManaged,
			"accelerator":  asString(item["accelerator"]),
			"variant":      asString(item["variant"]),
			"shape":        asString(item["shape"]),
			"gpu_name":     gpuName,
			"loaded_model": loadedModel,
			"source":       optSource,
			"state":        optState,
		}
		if sid := asTrimmedString(item["share_id"]); sid != "" {
			opt["share_id"] = sid
		}
		if slbl := asTrimmedString(item["share_label"]); slbl != "" {
			opt["share_label"] = slbl
		}
		if len(loc) > 0 {
			opt["location"] = deepCopyMap(loc)
		}
		options = append(options, opt)
	}

	mode := "manual"
	if isAuto {
		mode = "auto"
	}

	activeLoadedID := asString(activeRuntime["loaded_model"])
	activeLoadedName := activeLoadedID
	for _, m := range decoratedModels {
		if asString(m["id"]) == activeLoadedID {
			if n := asString(m["name"]); n != "" {
				activeLoadedName = n
			}
			break
		}
	}

	// Case 1: Active local runtime (or local starting/ready without vault entry)
	targetItem := byID[targetEP]
	if targetEP == "" {
		rtState := asString(activeRuntime["state"])
		if rtState == "" {
			rtState = "stopped"
		}
		if rtState != "stopped" {
			drive := asMap(activeRuntime["drive"])
			return map[string]any{
				"mode":              mode,
				"endpoint":          "",
				"managed":           true,
				"source":            "local",
				"paused":            false,
				"error":             "",
				"runtime":           deepCopyMap(activeRuntime),
				"loaded_model_name": activeLoadedName,
				"drive_connected":   asBool(drive["connected"]),
				"drive_free_bytes":  drive["free_bytes"],
				"options":           options,
			}
		}
		return map[string]any{
			"mode":              mode,
			"endpoint":          "",
			"managed":           false,
			"source":            "none",
			"paused":            false,
			"error":             "",
			"runtime":           map[string]any{"state": "stopped"},
			"loaded_model_name": "",
			"drive_connected":   false,
			"drive_free_bytes":  nil,
			"options":           options,
		}
	}

	if targetItem == nil || asBool(targetItem["managed"]) {
		if targetEP == activeEP || targetItem == nil {
			rt := deepCopyMap(activeRuntime)
			if rt == nil {
				rt = map[string]any{}
			}
			if targetEP != "" && asString(rt["id"]) == "" {
				rt["id"] = targetEP
			}
			drive := asMap(rt["drive"])
			return map[string]any{
				"mode":              mode,
				"endpoint":          targetEP,
				"managed":           true,
				"source":            "local",
				"paused":            false,
				"error":             "",
				"runtime":           rt,
				"loaded_model_name": activeLoadedName,
				"drive_connected":   asBool(drive["connected"]),
				"drive_free_bytes":  drive["free_bytes"],
				"options":           options,
			}
		}

		// Secondary managed instance on this client
		c.mu.Lock()
		cached := c.instanceStates[targetEP]
		var rt map[string]any
		var secModels []map[string]any
		if cached != nil {
			rt = deepCopyMap(cached.Runtime)
			secModels = deepCopyMapSlice(cached.Models)
		}
		c.mu.Unlock()
		if rt == nil {
			rt = map[string]any{"state": "ready", "id": targetEP}
		}
		if asString(rt["id"]) == "" {
			rt["id"] = targetEP
		}
		if loc := asMap(targetItem["location"]); len(loc) > 0 && len(asMap(rt["location"])) == 0 {
			rt["location"] = deepCopyMap(loc)
		}
		secLoadedID := asString(rt["loaded_model"])
		secLoadedName := secLoadedID
		for _, m := range secModels {
			if asString(m["id"]) == secLoadedID {
				if n := asString(m["name"]); n != "" {
					secLoadedName = n
				}
				break
			}
		}
		drive := asMap(rt["drive"])
		return map[string]any{
			"mode":              mode,
			"endpoint":          targetEP,
			"managed":           true,
			"source":            "local",
			"paused":            false,
			"error":             "",
			"runtime":           rt,
			"loaded_model_name": secLoadedName,
			"drive_connected":   asBool(drive["connected"]),
			"drive_free_bytes":  drive["free_bytes"],
			"options":           options,
		}
	}

	// Case 2: External (non-managed) remote instance (read-only observer)
	obs := obsMap[targetEP]
	source := "remote_readonly"
	if asString(obs["source"]) == "remote_colabone" {
		source = "remote_colabone"
	}
	obsRT := deepCopyMap(asMap(obs["runtime"]))
	errorMsg := ""
	if !paused {
		errorMsg = asString(obs["error"])
	}
	var rt map[string]any
	if obsRT != nil {
		if asString(obsRT["id"]) == "" {
			obsRT["id"] = targetEP
		}
		if loc := asMap(targetItem["location"]); len(loc) > 0 && len(asMap(obsRT["location"])) == 0 {
			obsRT["location"] = deepCopyMap(loc)
		}
		failures, _ := asInt(obs["consecutive_failures"])
		if !paused && errorMsg != "" && failures >= 3 {
			obsRT["state"] = "disconnected"
		} else {
			obsRT["state"] = "ready"
		}
		rt = obsRT
	} else {
		st := "connecting"
		if paused {
			st = "stopped"
		} else if errorMsg != "" {
			st = "disconnected"
		}
		rt = map[string]any{
			"id":    targetEP,
			"state": st,
		}
		if loc := asMap(targetItem["location"]); len(loc) > 0 {
			rt["location"] = deepCopyMap(loc)
		}
	}

	return map[string]any{
		"mode":              mode,
		"endpoint":          targetEP,
		"managed":           false,
		"source":            source,
		"paused":            paused,
		"error":             errorMsg,
		"runtime":           rt,
		"loaded_model_name": asString(obs["loaded_model_name"]),
		"drive_connected":   asBool(obs["drive_connected"]),
		"drive_free_bytes":  obs["drive_free_bytes"],
		"options":           options,
	}
}

// SelectMonitor selects an instance to observe in the telemetry monitor, or returns to auto mode when endpoint is empty.
func (c *ColabOneController) SelectMonitor(endpoint string) (map[string]any, error) {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		c.resetMonitorToAuto(true, false)
		return map[string]any{"ok": true, "mode": "auto", "endpoint": ""}, nil
	}
	sessions := c.vaultSessions()
	remotes := c.vaultRemotes()
	activeEP := c.activeEndpointFrom(sessions)
	c.mu.Lock()
	account := deepCopyMap(asMap(c.data["account"]))
	c.mu.Unlock()
	enriched := c.enrichInstancesWith(account, sessions, remotes, activeEP)
	var targetItem map[string]any
	for _, item := range enriched {
		if asString(item["id"]) == ep {
			targetItem = item
			break
		}
	}
	if targetItem == nil {
		return nil, errors.New("所选实例不存在或已停止")
	}
	isManaged := asBool(targetItem["managed"])
	c.monitorMu.Lock()
	if isManaged && ep == activeEP {
		c.monitorMode = "auto"
		c.monitorEndpoint = ""
	} else {
		c.monitorMode = "manual"
		c.monitorEndpoint = ep
	}
	c.monitorPaused = false
	c.monitorGen++
	if !isManaged {
		if obs, ok := c.externalObservations[ep]; ok && obs != nil {
			obs["consecutive_failures"] = 0
			obs["last_attempt"] = 0.0
			obs["error"] = ""
		}
	}
	mode := c.monitorMode
	c.monitorMu.Unlock()

	if isManaged {
		c.closeExternalObserver("", true)
	} else {
		c.observerWake.Set()
	}
	return map[string]any{"ok": true, "mode": mode, "endpoint": ep}, nil
}

// SetMonitorPaused toggles or explicitly sets pause state for external telemetry observation.
func (c *ColabOneController) SetMonitorPaused(paused *bool) map[string]any {
	c.monitorMu.Lock()
	nextPaused := !c.monitorPaused
	if paused != nil {
		nextPaused = *paused
	}
	c.monitorPaused = nextPaused
	c.monitorGen++
	if !nextPaused {
		for _, obs := range c.externalObservations {
			if obs != nil {
				obs["consecutive_failures"] = 0
				obs["last_attempt"] = 0.0
				obs["error"] = ""
			}
		}
	}
	c.monitorMu.Unlock()
	if nextPaused {
		c.closeExternalObserver("", true)
	} else {
		c.observerWake.Set()
	}
	return map[string]any{"ok": true, "paused": nextPaused}
}

// RetryMonitor clears pause/failure backoff states and triggers an immediate external observation attempt.
func (c *ColabOneController) RetryMonitor() map[string]any {
	c.monitorMu.Lock()
	c.monitorPaused = false
	c.monitorGen++
	for _, obs := range c.externalObservations {
		if obs != nil {
			obs["consecutive_failures"] = 0
			obs["last_attempt"] = 0.0
			obs["error"] = ""
		}
	}
	c.monitorMu.Unlock()
	c.observerWake.Set()
	return map[string]any{"ok": true}
}

// PollExternalMonitorOnce samples hardware telemetry once for the currently targeted external instance if active.
func (c *ColabOneController) PollExternalMonitorOnce(ctx context.Context, force bool) bool {
	if c.isShuttingDown(ctx) {
		return false
	}
	if !c.observerPollBusy.CompareAndSwap(false, true) {
		return false
	}
	defer c.observerPollBusy.Store(false)

	if c.isShuttingDown(ctx) {
		return false
	}

	c.mu.Lock()
	account := deepCopyMap(asMap(c.data["account"]))
	activeRuntime := deepCopyMap(asMap(c.data["runtime"]))
	c.mu.Unlock()

	if !asBool(account["logged_in"]) && len(asMapSlice(account["instances"])) == 0 {
		c.closeExternalObserver("", true)
		return false
	}
	sessions := c.vaultSessions()
	remotes := c.vaultRemotes()
	activeEP := c.activeEndpointFrom(sessions)
	enriched := c.enrichInstancesWith(account, sessions, remotes, activeEP)
	knownIDs := make(map[string]bool, len(enriched))
	for _, item := range enriched {
		if id := asString(item["id"]); id != "" {
			knownIDs[id] = true
		}
	}

	// Evict stale observations for instances that no longer exist.
	stale := make([]string, 0)
	c.monitorMu.Lock()
	for ep := range c.externalObservations {
		if !knownIDs[ep] {
			stale = append(stale, ep)
			delete(c.externalObservations, ep)
		}
	}
	c.monitorMu.Unlock()
	for _, ep := range stale {
		c.closeExternalObserver(ep, false)
	}

	ordered, targetEP, _ := c.resolveMonitorInstances(enriched, activeRuntime, activeEP)
	var targetItem map[string]any
	for _, item := range ordered {
		if asString(item["id"]) == targetEP {
			targetItem = item
			break
		}
	}

	c.monitorMu.Lock()
	paused := c.monitorPaused
	c.monitorMu.Unlock()

	if targetEP == "" || targetItem == nil || asBool(targetItem["managed"]) || paused || c.opBusy.Load() {
		if paused || targetEP == "" || (targetItem != nil && asBool(targetItem["managed"])) {
			c.closeExternalObserver("", true)
		}
		return false
	}

	now := nowUnixFloat()
	c.monitorMu.Lock()
	if c.monitorPaused || c.isShuttingDown(ctx) {
		c.monitorMu.Unlock()
		return false
	}
	prev := c.externalObservations[targetEP]
	failures, _ := asInt(prev["consecutive_failures"])
	lastAttempt, _ := asFloat(prev["last_attempt"])
	c.monitorMu.Unlock()

	minGap := 2.5
	if failures > 0 {
		exp := failures - 1
		if exp > 3 {
			exp = 3
		}
		minGap = math.Min(15.0, 3.0*math.Pow(2, float64(exp)))
	}
	if !force && lastAttempt > 0 && (now-lastAttempt) < minGap {
		return false
	}

	if c.provider == nil || c.isShuttingDown(ctx) {
		return false
	}

	c.monitorMu.Lock()
	if c.monitorPaused || c.isShuttingDown(ctx) {
		c.monitorMu.Unlock()
		return false
	}
	gen := c.monitorGen
	slot, ok := c.externalObservations[targetEP]
	if !ok || slot == nil {
		slot = map[string]any{}
		c.externalObservations[targetEP] = slot
	}
	slot["last_attempt"] = now
	c.monitorMu.Unlock()

	sample, err := c.provider.ObserveExternalTelemetry(ctx, targetEP)
	if err != nil {
		if c.isShuttingDown(ctx) {
			return false
		}
		if errors.Is(err, ErrLookup) {
			c.monitorMu.Lock()
			if c.stop.IsSet() || c.monitorPaused || c.monitorGen != gen {
				c.monitorMu.Unlock()
				return false
			}
			delete(c.externalObservations, targetEP)
			c.monitorMu.Unlock()
			c.closeExternalObserver(targetEP, false)
			c.mu.Lock()
			c.lastAuth = 0
			c.mu.Unlock()
			return false
		}
		c.monitorMu.Lock()
		if c.stop.IsSet() || c.monitorPaused || c.monitorGen != gen {
			c.monitorMu.Unlock()
			return false
		}
		slot, ok := c.externalObservations[targetEP]
		if !ok || slot == nil {
			slot = map[string]any{}
			c.externalObservations[targetEP] = slot
		}
		curFail, _ := asInt(slot["consecutive_failures"])
		slot["consecutive_failures"] = curFail + 1
		slot["last_attempt"] = nowUnixFloat()
		msg := truncateRunes(SafeMessage(err.Error()), 180)
		if msg == "" {
			msg = "暂无法读取该远端实例的硬件负载，将自动重试"
		}
		slot["error"] = msg
		c.monitorMu.Unlock()
		return false
	}

	if c.isShuttingDown(ctx) {
		return false
	}

	// Re-verify that the user did not pause, retry, or switch away while RPC was in flight.
	c.mu.Lock()
	curAccount := deepCopyMap(asMap(c.data["account"]))
	curRuntime := deepCopyMap(asMap(c.data["runtime"]))
	c.mu.Unlock()
	curSessions := c.vaultSessions()
	curRemotes := c.vaultRemotes()
	curActiveEP := c.activeEndpointFrom(curSessions)
	curEnriched := c.enrichInstancesWith(curAccount, curSessions, curRemotes, curActiveEP)
	_, curTarget, _ := c.resolveMonitorInstances(curEnriched, curRuntime, curActiveEP)

	c.monitorMu.Lock()
	stillActive := !c.stop.IsSet() && (ctx == nil || ctx.Err() == nil) && !c.monitorPaused && c.monitorGen == gen && curTarget == targetEP
	if stillActive {
		rtData := deepCopyMap(asMap(sample["runtime"]))
		if rtData == nil {
			rtData = map[string]any{"id": targetEP, "state": "ready"}
		}
		if loc := asMap(targetItem["location"]); len(loc) > 0 && len(asMap(rtData["location"])) == 0 {
			rtData["location"] = deepCopyMap(loc)
		}
		source := asString(sample["source"])
		if source == "" {
			source = "remote_readonly"
		}
		ts := nowUnixFloat()
		c.externalObservations[targetEP] = map[string]any{
			"state":                "ready",
			"source":               source,
			"runtime":              rtData,
			"loaded_model_name":    asString(sample["loaded_model_name"]),
			"drive_connected":      asBool(sample["drive_connected"]),
			"drive_free_bytes":     sample["drive_free_bytes"],
			"error":                "",
			"updated_at":           ts,
			"last_attempt":         ts,
			"consecutive_failures": 0,
		}
	}
	c.monitorMu.Unlock()

	if !stillActive {
		c.closeExternalObserver(targetEP, true)
		return false
	}
	return true
}

func (c *ColabOneController) runExternalMonitorLoop() {
	for !c.stop.IsSet() {
		c.PollExternalMonitorOnce(c.rootCtx, false)
		timer := time.NewTimer(c.observerInterval)
		select {
		case <-c.stop.Chan():
			timer.Stop()
			return
		case <-c.observerWake.Chan():
			timer.Stop()
			c.observerWake.Clear()
		case <-timer.C:
		}
	}
}

// ---------------------------------------------------------------------------
// Main background monitor loop (account refresh, heartbeats, auto-upgrade)
// ---------------------------------------------------------------------------

type orphanRemoteCleaner interface {
	ClearOrphanedRemotes()
}

func (c *ColabOneController) canAutoUpgradeRuntime(rt map[string]any, expectedEP string) bool {
	if !c.RuntimeNeedsUpgrade(rt) {
		return false
	}
	if expectedEP != "" {
		if rtID := asString(rt["id"]); rtID != "" && rtID != expectedEP {
			return false
		}
	}
	if asBool(rt["loaded_model"]) || asBool(rt["active_engine"]) {
		return false
	}
	pub := asMap(rt["public_api"])
	pubState := asString(pub["state"])
	if asBool(pub["enabled"]) || pubState == "starting" || pubState == "ready" || pubState == "reconnecting" {
		return false
	}
	comfy := asMap(rt["comfyui"])
	comfyState := asString(comfy["state"])
	comfyCanvas := asMap(comfy["canvas"])
	canvasState := asString(comfyCanvas["state"])
	if asBool(comfy["running"]) ||
		comfyState == "starting" || comfyState == "running" || comfyState == "ready" ||
		asBool(comfyCanvas["enabled"]) ||
		canvasState == "starting" || canvasState == "ready" || canvasState == "reconnecting" {
		return false
	}
	liveStudio := asMap(rt["live_studio"])
	liveState := asString(liveStudio["state"])
	if asBool(liveStudio["running"]) ||
		liveState == "starting" || liveState == "ready" || liveState == "stopping" {
		return false
	}
	for _, t := range asMapSlice(rt["tasks"]) {
		st := asString(t["state"])
		if st == "running" || st == "queued" {
			return false
		}
	}
	return true
}

// MonitorOnce runs one iteration of the main background monitor loop.
func (c *ColabOneController) MonitorOnce(ctx context.Context) {
	if c.provider == nil || c.isShuttingDown(ctx) {
		return
	}
	defer c.emitShareMonitorTick(ctx, 0)
	c.refreshDefaultNotificationLocale()
	now := nowUnixFloat()

	c.mu.Lock()
	lastAuth := c.lastAuth
	c.mu.Unlock()

	if now-lastAuth > 30 {
		runAccountRefresh := func(refreshCtx context.Context) {
			acctGen, acctCreds := c.snapshotAccountGuard()
			acctCtx, acctCancel := context.WithTimeout(refreshCtx, colabOneMonitorAccountTimeout)
			acct, err := c.provider.Account(acctCtx)
			acctCancel()
			if err != nil {
				if c.isShuttingDown(refreshCtx) {
					return
				}
				if c.accountGuardMatches(acctGen, acctCreds) {
					errMsg, backoffSec := formatMonitorAccountError(err)
					// Back off instead of hammering every 2s and starving heartbeats.
					// The next Account() check runs when now - lastAuth > 30, so
					// setting lastAuth = now + backoffSec - 30 waits backoffSec seconds.
					c.mu.Lock()
					if c.accountGen.Load() == acctGen {
						c.lastAuth = nowUnixFloat() + backoffSec - 30
					}
					c.mu.Unlock()
					if c.accountGen.Load() == acctGen {
						c.Update(map[string]any{
							"error": errMsg,
						})
						if isAuthLikeErrorMessage(errMsg) || isAuthLikeErrorMessage(err.Error()) {
							c.notifyAuthInterventionRequired("google_account", errMsg)
						}
					}
				}
			} else {
				if c.isShuttingDown(refreshCtx) {
					return
				}
				if c.applyAccountRefreshIfCurrent(acctGen, acctCreds, acct, nowUnixFloat()) {
					c.observerWake.Set()
				}
			}
		}
		if c.background && c.hasActiveFastDownloadTask() {
			if c.accountRefreshBusy.CompareAndSwap(false, true) {
				bgCtx := c.rootCtx
				if bgCtx == nil {
					bgCtx = ctx
				}
				if !c.spawn(func() {
					defer c.accountRefreshBusy.Store(false)
					runAccountRefresh(bgCtx)
				}) {
					c.accountRefreshBusy.Store(false)
				}
			}
		} else {
			runAccountRefresh(ctx)
		}
	}

	if c.isShuttingDown(ctx) {
		return
	}

	var sessions map[string]map[string]any
	if !c.opBusy.Load() {
		sessions = c.vaultSessions()
		if len(sessions) == 0 && !c.opBusy.Load() {
			remotes := c.vaultRemotes()
			_, hasLegacyRemote := c.vault.Get("remote")
			_, hasRemotes := c.vault.Get("remotes")
			if len(remotes) > 0 || hasLegacyRemote || hasRemotes {
				if cleaner, ok := c.provider.(orphanRemoteCleaner); ok {
					cleaner.ClearOrphanedRemotes()
				} else if !c.opBusy.Load() && len(c.vaultSessions()) == 0 {
					c.provider.Clear("")
				}
			}
		}
	}

	sessionsFresh := false
	var sessionsOpGen uint64
	if !c.opBusy.Load() {
		sessionsOpGen = c.opGen.Load()
		sessions = c.vaultSessions()
		sessionsFresh = true
		if !c.opBusy.Load() && c.opGen.Load() == sessionsOpGen {
			type droppedInstanceInfo struct {
				ep            string
				gpu           string
				wasReady      bool
				wasWorkflowAR bool
				outputNotif   *pendingControllerNotification
			}
			var droppedInstances []droppedInstanceInfo
			var pendingLogs []pendingActivityLog
			allManagedStopped := false
			c.mu.Lock()
			if !c.opBusy.Load() && c.opGen.Load() == sessionsOpGen {
				notifLocale := c.effectiveNotificationLocaleLocked()
				for ep, st := range c.instanceStates {
					if _, exists := sessions[ep]; !exists {
						if st != nil && st.Runtime != nil {
							stState := asString(st.Runtime["state"])
							wasReady := stState == "ready" || stState == "disconnected"
							wasWorkflowAR := isRuntimeWorkflowAutoReleasing(st.Runtime)
							var outNotif *pendingControllerNotification
							if wasWorkflowAR {
								if pn, ok := c.buildWorkflowAutoReleaseOutputNotificationLocked(ep, st.Runtime, st.ComfyOutputs, st.Workflows, notifLocale); ok {
									pnCopy := pn
									outNotif = &pnCopy
								}
							}
							if wasReady || wasWorkflowAR {
								droppedInstances = append(droppedInstances, droppedInstanceInfo{
									ep:            ep,
									gpu:           firstNonEmpty(asString(asMap(st.Runtime["gpu"])["name"]), asString(c.settings["gpu"])),
									wasReady:      wasReady,
									wasWorkflowAR: wasWorkflowAR,
									outputNotif:   outNotif,
								})
							}
						}
						delete(c.instanceStates, ep)
						c.pruneNotifiedTasksForEndpointLocked(ep, nil)
					}
				}
				for ep := range c.upgradeAttempted {
					if _, exists := sessions[ep]; !exists {
						delete(c.upgradeAttempted, ep)
					}
				}
				for ep := range c.monitorHealth {
					if _, exists := sessions[ep]; !exists {
						delete(c.monitorHealth, ep)
					}
				}
				if len(sessions) == 0 {
					rtState := asString(asMap(c.data["runtime"])["state"])
					if rtState == "ready" || rtState == "disconnected" || rtState == "releasing" {
						allManagedStopped = true
						c.lastHeartbeat = 0
						c.lastConfig = 0
						c.lastLegacyKeepalive = 0
						c.lastCUReleasePoll = 0
						c.lastCUAutoReleaseAttempt = 0
						c.hostCURunBaselineConsumed = 0
						c.lastAuth = 0
						c.remoteWorkflowVersions = make(map[string]float64)
						c.taskActivity = make(map[string]taskActivitySig)
						c.taskLogCursor = make(map[string]int64)
						clear(c.autoReleaseTasks)
						clear(c.notifiedTasks)
						pendingLogs = c.updateLocked(map[string]any{
							"runtime":              map[string]any{"state": "stopped"},
							"models":               c.Presets(),
							"workflows":            c.mergeWorkflowsLocked(nil),
							"tts_engines":          c.builtinTtsEngines(),
							"comfy_outputs":        []any{},
							"live_avatars":         []map[string]any{},
							"live_driving_motions": []map[string]any{},
							"live_catalog":         map[string]any{},
						})
					}
				} else {
					curRT := asMap(c.data["runtime"])
					curEP := strings.TrimSpace(asString(curRT["id"]))
					if curEP != "" {
						if _, stillOwned := sessions[curEP]; !stillOwned {
							if nextActive := c.activeEndpointFromLocked(sessions); nextActive != "" {
								c.activateCachedWithSessionsLocked(nextActive, sessions)
							} else if rtState := asString(curRT["state"]); rtState == "ready" || rtState == "disconnected" || rtState == "releasing" {
								c.lastHeartbeat = 0
								c.lastConfig = 0
								c.lastLegacyKeepalive = 0
								c.lastCUReleasePoll = 0
								c.lastCUAutoReleaseAttempt = 0
								c.hostCURunBaselineConsumed = 0
								c.remoteWorkflowVersions = make(map[string]float64)
								c.taskActivity = make(map[string]taskActivitySig)
								c.taskLogCursor = make(map[string]int64)
								pendingLogs = c.updateLocked(map[string]any{
									"runtime":              map[string]any{"state": "stopped"},
									"models":               c.Presets(),
									"workflows":            c.mergeWorkflowsLocked(nil),
									"tts_engines":          c.builtinTtsEngines(),
									"comfy_outputs":        []any{},
									"live_avatars":         []map[string]any{},
									"live_driving_motions": []map[string]any{},
									"live_catalog":         map[string]any{},
								})
							}
						}
					}
				}
			}
			c.mu.Unlock()
			c.flushActivityLogs(pendingLogs)
			sort.Slice(droppedInstances, func(i, j int) bool { return droppedInstances[i].ep < droppedInstances[j].ep })
			var droppedEndpoints []string
			for _, d := range droppedInstances {
				if d.ep != "" {
					droppedEndpoints = append(droppedEndpoints, d.ep)
				}
				if d.outputNotif != nil {
					c.emitPendingNotifications([]pendingControllerNotification{*d.outputNotif})
				}
				if d.wasWorkflowAR {
					c.log("远端实例已完成作品同步至 Google 云盘并自动释放", "云盘", "info")
					c.notifyGPUAutoReleasedForEndpoint(d.ep, d.gpu, "workflow_sync", "", nil)
				} else if d.wasReady {
					c.notifyGPUAutoReleasedForEndpoint(d.ep, d.gpu, "unknown", "", nil)
				}
			}
			if allManagedStopped {
				c.endCUUsageRunIfNoExternal(nil, droppedEndpoints...)
			}
			if len(droppedInstances) > 0 {
				c.triggerBackgroundDriveOutputsSync()
			}
		}
	}

	if c.isShuttingDown(ctx) {
		return
	}

	var remotes map[string]map[string]any
	var activeEP string
	var activeRemote map[string]any
	activeOpGen := c.opGen.Load()
	if !c.opBusy.Load() {
		if !sessionsFresh || activeOpGen != sessionsOpGen {
			sessions = c.vaultSessions()
		}
		if len(sessions) > 0 {
			remotes = c.vaultRemotes()
			activeEP = c.activeEndpointFrom(sessions)
			activeRemote = remotes[activeEP]
		}
	}

	if activeRemote != nil && !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
		ep := asString(activeRemote["endpoint"])
		// Renew the proxy before any RPC. A failed configuration request must not
		// starve the very heartbeat that repairs it.
		var activeErr error
		aborted := false
		didHeartbeat := false

		reconcileActiveHeartbeat := func() error {
			didHeartbeat = true
			hbCtx, hbCancel := context.WithTimeout(ctx, colabOneMonitorHeartbeatTimeout)
			hbErr := c.provider.Heartbeat(hbCtx, "")
			hbCancel()
			if hbErr != nil {
				if c.isShuttingDown(ctx) {
					aborted = true
					return hbErr
				}
				activeErr = hbErr
				return hbErr
			}
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				aborted = true
				return nil
			}
			remainingSessions := c.vaultSessions()
			if len(remainingSessions) == 0 {
				if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
					var pendingLogs []pendingActivityLog
					wasWorkflowAutoReleasing := false
					wasReadyBeforeDrop := false
					droppedGPU := ""
					var droppedOutNotif *pendingControllerNotification
					c.mu.Lock()
					if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
						notifLocale := c.effectiveNotificationLocaleLocked()
						if prevRT := asMap(c.data["runtime"]); prevRT != nil {
							prevState := asString(prevRT["state"])
							wasReadyBeforeDrop = prevState == "ready" || prevState == "disconnected"
							wasWorkflowAutoReleasing = isRuntimeWorkflowAutoReleasing(prevRT)
							droppedGPU = firstNonEmpty(asString(asMap(prevRT["gpu"])["name"]), asString(c.settings["gpu"]))
							if wasWorkflowAutoReleasing {
								if pn, ok := c.buildWorkflowAutoReleaseOutputNotificationLocked(
									activeEP,
									prevRT,
									asAnySlice(c.data["comfy_outputs"]),
									asMapSlice(c.data["workflows"]),
									notifLocale,
								); ok {
									pnCopy := pn
									droppedOutNotif = &pnCopy
								}
							}
						}
						c.lastHeartbeat = 0
						c.lastConfig = 0
						c.lastLegacyKeepalive = 0
						c.lastCUReleasePoll = 0
						c.lastCUAutoReleaseAttempt = 0
						c.hostCURunBaselineConsumed = 0
						c.lastAuth = 0
						clear(c.instanceStates)
						clear(c.monitorHealth)
						clear(c.upgradeAttempted)
						clear(c.autoReleaseTasks)
						clear(c.notifiedTasks)
						c.taskActivity = make(map[string]taskActivitySig)
						c.taskLogCursor = make(map[string]int64)
						c.remoteWorkflowVersions = make(map[string]float64)
						pendingLogs = c.updateLocked(map[string]any{
							"runtime":              map[string]any{"state": "stopped"},
							"models":               c.Presets(),
							"workflows":            c.mergeWorkflowsLocked(nil),
							"tts_engines":          c.builtinTtsEngines(),
							"comfy_outputs":        []any{},
							"live_avatars":         []map[string]any{},
							"live_driving_motions": []map[string]any{},
							"live_catalog":         map[string]any{},
						})
					}
					c.mu.Unlock()
					c.flushActivityLogs(pendingLogs)
					if droppedOutNotif != nil {
						c.emitPendingNotifications([]pendingControllerNotification{*droppedOutNotif})
					}
					if wasWorkflowAutoReleasing {
						c.log("远端实例已完成作品同步至 Google 云盘并自动释放", "云盘", "info")
						c.notifyGPUAutoReleasedForEndpoint(activeEP, droppedGPU, "workflow_sync", "", nil)
					} else if wasReadyBeforeDrop {
						c.notifyGPUAutoReleasedForEndpoint(activeEP, droppedGPU, "unknown", "", nil)
					}
					c.endCUUsageRunIfNoExternal(nil, activeEP)
					c.triggerBackgroundDriveOutputsSync()
				}
				aborted = true
				return nil
			}
			nextActive := c.activeEndpointFrom(remainingSessions)
			if nextActive != activeEP {
				if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
					wasWorkflowAutoReleasing := false
					wasReadyBeforeDrop := false
					droppedGPU := ""
					dropped := false
					var droppedOutNotif *pendingControllerNotification
					c.mu.Lock()
					if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
						c.lastHeartbeat = 0
						if activeEP != "" {
							if _, stillOwned := remainingSessions[activeEP]; !stillOwned {
								dropped = true
								notifLocale := c.effectiveNotificationLocaleLocked()
								prevRT := asMap(c.data["runtime"])
								prevOutputs := asAnySlice(c.data["comfy_outputs"])
								prevWorkflows := asMapSlice(c.data["workflows"])
								if prevRT == nil || (asString(prevRT["id"]) != "" && asString(prevRT["id"]) != activeEP) {
									if st, ok := c.instanceStates[activeEP]; ok && st != nil {
										prevRT = st.Runtime
										prevOutputs = st.ComfyOutputs
										prevWorkflows = st.Workflows
									}
								}
								if prevRT != nil {
									prevState := asString(prevRT["state"])
									wasReadyBeforeDrop = prevState == "ready" || prevState == "disconnected"
									wasWorkflowAutoReleasing = isRuntimeWorkflowAutoReleasing(prevRT)
									droppedGPU = firstNonEmpty(asString(asMap(prevRT["gpu"])["name"]), asString(c.settings["gpu"]))
									if wasWorkflowAutoReleasing {
										if pn, ok := c.buildWorkflowAutoReleaseOutputNotificationLocked(activeEP, prevRT, prevOutputs, prevWorkflows, notifLocale); ok {
											pnCopy := pn
											droppedOutNotif = &pnCopy
										}
									}
								}
								delete(c.instanceStates, activeEP)
								delete(c.monitorHealth, activeEP)
								delete(c.upgradeAttempted, activeEP)
								c.pruneNotifiedTasksForEndpointLocked(activeEP, nil)
								if nextActive != "" {
									c.activateCachedWithSessionsLocked(nextActive, remainingSessions)
								} else {
									c.lastConfig = 0
									c.lastLegacyKeepalive = 0
									c.lastCUReleasePoll = 0
									c.lastCUAutoReleaseAttempt = 0
									c.hostCURunBaselineConsumed = 0
									c.remoteWorkflowVersions = make(map[string]float64)
									c.taskActivity = make(map[string]taskActivitySig)
									c.taskLogCursor = make(map[string]int64)
									_ = c.updateLocked(map[string]any{
										"runtime":              map[string]any{"state": "stopped"},
										"models":               c.Presets(),
										"workflows":            c.mergeWorkflowsLocked(nil),
										"tts_engines":          c.builtinTtsEngines(),
										"comfy_outputs":        []any{},
										"live_avatars":         []map[string]any{},
										"live_driving_motions": []map[string]any{},
										"live_catalog":         map[string]any{},
									})
								}
							}
						}
					}
					c.mu.Unlock()
					if dropped {
						if droppedOutNotif != nil {
							c.emitPendingNotifications([]pendingControllerNotification{*droppedOutNotif})
						}
						if wasWorkflowAutoReleasing {
							c.log("远端实例已完成作品同步至 Google 云盘并自动释放", "云盘", "info")
							c.notifyGPUAutoReleasedForEndpoint(activeEP, droppedGPU, "workflow_sync", "", nil)
							c.triggerBackgroundDriveOutputsSync()
						} else if wasReadyBeforeDrop {
							c.notifyGPUAutoReleasedForEndpoint(activeEP, droppedGPU, "unknown", "", nil)
							c.triggerBackgroundDriveOutputsSync()
						}
					}
				}
				aborted = true
				return nil
			}
			stamped := false
			hbDoneAt := nowUnixFloat()
			if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
				c.mu.Lock()
				if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
					c.lastHeartbeat = hbDoneAt
					stamped = true
				}
				c.mu.Unlock()
			}
			if !stamped {
				aborted = true
			}
			return nil
		}

		c.mu.Lock()
		lastHB := c.lastHeartbeat
		c.mu.Unlock()
		if now-lastHB > 30 {
			_ = reconcileActiveHeartbeat()
		}

		if aborted || c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
			return
		}

		if activeErr == nil {
			// Refresh snapshot BEFORE SendActivity and configureRemote so live
			// telemetry/progress is never stalled behind best-effort writes and
			// `protocol` is populated before policy sync. During active downloads,
			// poll lightweight GET status?fast=1 between periodic full snapshots.
			fastHandled, fastErr := c.refreshRemoteFastStatus(ctx, "")
			if fastHandled {
				activeErr = fastErr
			} else {
				_, activeErr = c.refreshRemote(ctx, "", true)
			}
			if activeErr != nil && c.isShuttingDown(ctx) {
				return
			}
			// If refreshRemote failed between scheduled heartbeats (e.g. VM just
			// auto-released or the channel just dropped), immediately reconcile via
			// Heartbeat. If Heartbeat confirms the VM is alive and heals the channel,
			// retry snapshot once before counting a liveness failure.
			if activeErr != nil && !didHeartbeat && !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
				hbErr := reconcileActiveHeartbeat()
				if aborted || c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
					return
				}
				if hbErr == nil {
					_, activeErr = c.refreshRemote(ctx, "", true)
					if activeErr != nil && c.isShuttingDown(ctx) {
						return
					}
				}
			}
		}
		configFailed := false
		if activeErr == nil {
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				return
			}
			if !c.opBusy.Load() {
				c.SendActivity(ctx)
			}
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				return
			}
			c.mu.Lock()
			lastCfg := c.lastConfig
			lastKeepalive := c.lastLegacyKeepalive
			curReleaseMode, _, _, _ := c.releasePolicyForEndpointLocked(activeEP)
			activeRT := asMap(c.data["runtime"])
			supportsReleaseModes := runtimeSupportsCapability(activeRT, "idle_release_modes")
			cfgRefreshInterval := 600.0
			if curReleaseMode == COLABONE_RELEASE_MODE_CU_LIMIT {
				cfgRefreshInterval = 60.0
			}
			cfgNow := nowUnixFloat()
			shouldConfigure := c.shouldAttemptBackgroundConfigLocked(ep, cfgNow, lastCfg, cfgRefreshInterval)
			c.mu.Unlock()
			if shouldConfigure {
				cfgCtx, cfgCancel := context.WithTimeout(ctx, colabOneBackgroundConfigureTimeout)
				_, cfgErr := c.configureRemote(cfgCtx, "", true)
				cfgCancel()
				if cfgErr != nil {
					if c.isShuttingDown(ctx) {
						return
					}
					// Snapshot just proved control connectivity is healthy; back off
					// background config sync instead of marking the GPU disconnected.
					configFailed = true
					c.mu.Lock()
					if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
						c.recordEndpointConfigFailureLocked(ep, nowUnixFloat())
					}
					c.mu.Unlock()
				}
			}
			if !configFailed && curReleaseMode != COLABONE_RELEASE_MODE_IDLE && !supportsReleaseModes && nowUnixFloat()-lastKeepalive > 300 {
				kaCtx, kaCancel := context.WithTimeout(ctx, 15*time.Second)
				_, kaErr := c.remote(kaCtx, "POST", "activity", map[string]any{"hold_seconds": 330}, "", 15*time.Second)
				kaCancel()
				if kaErr == nil {
					kaDoneAt := nowUnixFloat()
					c.mu.Lock()
					c.lastLegacyKeepalive = kaDoneAt
					c.mu.Unlock()
				}
			}
		}
		if activeErr == nil {
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				return
			}
			if !configFailed {
				c.mu.Lock()
				rt := deepCopyMap(asMap(c.data["runtime"]))
				attempted := c.upgradeAttempted[ep]
				c.mu.Unlock()

				if !attempted && c.canAutoUpgradeRuntime(rt, ep) {
					upgradeEP := ep
					_, _ = c.asyncOperation("更新远端管理服务", func() error {
						return c.UpgradeService(c.rootCtx, false, true)
					}, nil, func() error {
						if c.isShuttingDown(ctx) {
							return errors.New("客户端正在关闭")
						}
						if c.activeEndpoint() != upgradeEP {
							return errors.New("当前活跃实例已切换")
						}
						c.mu.Lock()
						if c.upgradeAttempted[upgradeEP] {
							c.mu.Unlock()
							return errors.New("已尝试更新远端服务")
						}
						liveRT := asMap(c.data["runtime"])
						if !c.canAutoUpgradeRuntime(liveRT, upgradeEP) {
							c.mu.Unlock()
							return errors.New("远端实例状态已变化")
						}
						c.upgradeAttempted[upgradeEP] = true
						c.mu.Unlock()
						return nil
					})
				}
			}
		} else {
			if c.isShuttingDown(ctx) {
				return
			}
			if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
				curSessions := c.vaultSessions()
				if ep == c.activeEndpointFrom(curSessions) {
					if _, owned := curSessions[ep]; owned {
						var pendingLogs []pendingActivityLog
						c.mu.Lock()
						if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
							curRT := asMap(c.data["runtime"])
							prevState := asString(curRT["state"])
							alreadyCleanDisconnected := prevState == "disconnected" &&
								asString(curRT["id"]) == ep &&
								asBool(curRT["reconnecting"])
							if c.recordEndpointLivenessFailureLocked(ep, nowUnixFloat(), prevState == "disconnected") && !alreadyCleanDisconnected {
								discRT := buildSyntheticDisconnectedRuntime(ep, curRT)
								pendingLogs = c.updateWithSessionsLocked(map[string]any{
									"runtime": discRT,
								}, curSessions, ep)
							}
						}
						c.mu.Unlock()
						c.flushActivityLogs(pendingLogs)
					}
				}
			}
		}
	}

	if c.isShuttingDown(ctx) {
		return
	}

	if !c.opBusy.Load() && len(sessions) > 0 {
		c.checkCUAutoRelease(ctx, now, sessions)
	}

	if c.isShuttingDown(ctx) {
		return
	}

	// Keep any secondary managed instances alive and refreshed in parallel.
	if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
		remoteKeys := make([]string, 0, len(remotes))
		for ep := range remotes {
			remoteKeys = append(remoteKeys, ep)
		}
		sort.Strings(remoteKeys)
		for _, ep := range remoteKeys {
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				return
			}
			if ep == activeEP {
				continue
			}
			if _, owned := c.vaultSessions()[ep]; !owned {
				c.handleSecondarySessionDropped(ep, activeOpGen, false)
				continue
			}
			c.mu.Lock()
			if c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				c.mu.Unlock()
				return
			}
			entry := c.ensureInstanceStateLocked(ep)
			entryLastHB := entry.LastHeartbeat
			entryLastCfg := entry.LastConfig
			entryLastKeepalive := entry.LastLegacyKeepalive
			secReleaseMode, _, _, _ := c.releasePolicyForEndpointLocked(ep)
			c.mu.Unlock()

			secDidHB := false
			if now-entryLastHB > 30 {
				secDidHB = true
				secHBCtx, secHBCancel := context.WithTimeout(ctx, colabOneMonitorHeartbeatTimeout)
				secHBErr := c.provider.Heartbeat(secHBCtx, ep)
				secHBCancel()
				if secHBErr != nil {
					if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
						return
					}
					if _, owned := c.vaultSessions()[ep]; owned {
						c.markSecondaryDisconnected(ep, activeOpGen)
					} else {
						c.handleSecondarySessionDropped(ep, activeOpGen, true)
					}
					continue
				}
				if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
					return
				}
				if _, owned := c.vaultSessions()[ep]; !owned {
					c.handleSecondarySessionDropped(ep, activeOpGen, true)
					continue
				}
				secHBDoneAt := nowUnixFloat()
				c.mu.Lock()
				if c.opBusy.Load() || c.opGen.Load() != activeOpGen {
					c.mu.Unlock()
					return
				}
				if st, ok := c.instanceStates[ep]; ok {
					st.LastHeartbeat = secHBDoneAt
				}
				c.mu.Unlock()
			}
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				return
			}
			if _, err := c.refreshRemote(ctx, ep, true); err != nil {
				if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
					return
				}
				recovered := false
				if !secDidHB {
					secHBCtx, secHBCancel := context.WithTimeout(ctx, colabOneMonitorHeartbeatTimeout)
					hbErr := c.provider.Heartbeat(secHBCtx, ep)
					secHBCancel()
					if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
						return
					}
					if hbErr == nil {
						if _, stillOwned := c.vaultSessions()[ep]; stillOwned {
							secHBDoneAt := nowUnixFloat()
							c.mu.Lock()
							if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
								if st, ok := c.instanceStates[ep]; ok && st != nil {
									st.LastHeartbeat = secHBDoneAt
								}
							}
							c.mu.Unlock()
							if _, retryErr := c.refreshRemote(ctx, ep, true); retryErr == nil {
								recovered = true
							} else if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
								return
							}
						}
					}
				}
				if !recovered {
					if _, owned := c.vaultSessions()[ep]; owned {
						c.markSecondaryDisconnected(ep, activeOpGen)
					} else {
						c.handleSecondarySessionDropped(ep, activeOpGen, true)
					}
					continue
				}
			}
			if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
				return
			}
			secCfgInterval := 600.0
			if secReleaseMode == COLABONE_RELEASE_MODE_CU_LIMIT {
				secCfgInterval = 60.0
			}
			secCfgNow := nowUnixFloat()
			c.mu.Lock()
			secShouldConfigure := c.shouldAttemptBackgroundConfigLocked(ep, secCfgNow, entryLastCfg, secCfgInterval)
			c.mu.Unlock()
			if secShouldConfigure {
				cfgCtx, cfgCancel := context.WithTimeout(ctx, colabOneBackgroundConfigureTimeout)
				_, cfgErr := c.configureRemote(cfgCtx, ep, true)
				cfgCancel()
				if cfgErr != nil {
					if c.isShuttingDown(ctx) || c.opBusy.Load() || c.opGen.Load() != activeOpGen {
						return
					}
					if _, owned := c.vaultSessions()[ep]; owned {
						c.mu.Lock()
						if !c.opBusy.Load() && c.opGen.Load() == activeOpGen {
							c.recordEndpointConfigFailureLocked(ep, nowUnixFloat())
						}
						c.mu.Unlock()
					} else {
						c.handleSecondarySessionDropped(ep, activeOpGen, true)
					}
					continue
				}
			}
			if secReleaseMode != COLABONE_RELEASE_MODE_IDLE && nowUnixFloat()-entryLastKeepalive > 300 {
				c.mu.Lock()
				secSupportsReleaseModes := false
				if st, ok := c.instanceStates[ep]; ok && st != nil {
					secSupportsReleaseModes = runtimeSupportsCapability(st.Runtime, "idle_release_modes")
				}
				c.mu.Unlock()
				if !secSupportsReleaseModes {
					kaCtx, kaCancel := context.WithTimeout(ctx, 15*time.Second)
					_, kaErr := c.remote(kaCtx, "POST", "activity", map[string]any{"hold_seconds": 330}, ep, 15*time.Second)
					kaCancel()
					if kaErr == nil {
						kaDoneAt := nowUnixFloat()
						c.mu.Lock()
						if st, ok := c.instanceStates[ep]; ok && st != nil {
							st.LastLegacyKeepalive = kaDoneAt
						}
						c.mu.Unlock()
					}
				}
			}
		}
	}
}

func (c *ColabOneController) ensureEndpointHealthLocked(ep string) *colabOneEndpointHealth {
	if c.monitorHealth == nil {
		c.monitorHealth = make(map[string]*colabOneEndpointHealth)
	}
	h := c.monitorHealth[ep]
	if h == nil {
		h = &colabOneEndpointHealth{}
		c.monitorHealth[ep] = h
	}
	return h
}

func (c *ColabOneController) clearEndpointLivenessFailuresLocked(ep string) {
	if ep == "" || c.monitorHealth == nil {
		return
	}
	if h := c.monitorHealth[ep]; h != nil {
		h.ConsecutiveFailures = 0
		h.FirstFailureAt = 0
	}
}

func (c *ColabOneController) recordEndpointLivenessFailureLocked(ep string, now float64, alreadyDisconnected bool) bool {
	if ep == "" {
		return true
	}
	h := c.ensureEndpointHealthLocked(ep)
	h.ConsecutiveFailures++
	if h.FirstFailureAt <= 0 {
		h.FirstFailureAt = now
	}
	if alreadyDisconnected {
		return true
	}
	if h.ConsecutiveFailures >= colabOneMonitorDisconnectThreshold {
		return true
	}
	if h.ConsecutiveFailures >= colabOneMonitorSlowDisconnectThreshold &&
		now-h.FirstFailureAt >= colabOneMonitorSlowDisconnectSeconds {
		return true
	}
	return false
}

func (c *ColabOneController) clearEndpointConfigBackoffLocked(ep string) {
	if ep == "" || c.monitorHealth == nil {
		return
	}
	if h := c.monitorHealth[ep]; h != nil {
		h.ConfigFailCount = 0
		h.ConfigRetryAfter = 0
	}
}

func (c *ColabOneController) clearAllConfigBackoffsLocked() {
	for _, h := range c.monitorHealth {
		if h != nil {
			h.ConfigFailCount = 0
			h.ConfigRetryAfter = 0
		}
	}
}

func (c *ColabOneController) recordEndpointConfigFailureLocked(ep string, now float64) {
	if ep == "" {
		return
	}
	h := c.ensureEndpointHealthLocked(ep)
	h.ConfigFailCount++
	exp := h.ConfigFailCount - 1
	if exp > 3 {
		exp = 3
	}
	backoff := math.Min(60.0, 15.0*math.Pow(2, float64(exp)))
	h.ConfigRetryAfter = now + backoff
}

func (c *ColabOneController) shouldAttemptBackgroundConfigLocked(ep string, now, lastCfg, interval float64) bool {
	if now-lastCfg <= interval {
		return false
	}
	if ep != "" && c.monitorHealth != nil {
		if h := c.monitorHealth[ep]; h != nil && h.ConfigRetryAfter > 0 && now < h.ConfigRetryAfter {
			return false
		}
	}
	return true
}

func buildSyntheticDisconnectedRuntime(ep string, prevRT map[string]any) map[string]any {
	rt := map[string]any{
		"state":        "disconnected",
		"id":           ep,
		"reconnecting": true,
	}
	if prevRT == nil {
		return rt
	}
	if gpu := asMap(prevRT["gpu"]); len(gpu) > 0 {
		rt["gpu"] = deepCopyMap(gpu)
	}
	if loc := asMap(prevRT["location"]); len(loc) > 0 {
		rt["location"] = deepCopyMap(loc)
	}
	for _, key := range []string{"loaded_model", "release_mode", "idle_minutes", "deadline", "protocol"} {
		if val, exists := prevRT[key]; exists && val != nil {
			rt[key] = val
		}
	}
	if isRuntimeWorkflowAutoReleasing(prevRT) {
		if comfy := asMap(prevRT["comfyui"]); comfy != nil {
			if ar := asMap(comfy["auto_release"]); ar != nil {
				rt["comfyui"] = map[string]any{
					"auto_release": deepCopyMap(ar),
				}
			}
		}
	}
	return rt
}

func (c *ColabOneController) markSecondaryDisconnected(ep string, expectedOpGen uint64) {
	loc := c.effectiveNotificationLocale()
	var pending *pendingControllerNotification
	c.mu.Lock()
	if c.opBusy.Load() || c.opGen.Load() != expectedOpGen {
		c.mu.Unlock()
		return
	}
	if st, ok := c.instanceStates[ep]; ok && st != nil {
		prevRT := st.Runtime
		prevState := asString(prevRT["state"])
		alreadyCleanDisconnected := prevState == "disconnected" &&
			asString(prevRT["id"]) == ep &&
			asBool(prevRT["reconnecting"])
		if !c.recordEndpointLivenessFailureLocked(ep, nowUnixFloat(), prevState == "disconnected") {
			c.mu.Unlock()
			return
		}
		if !alreadyCleanDisconnected {
			gpuName := firstNonEmpty(
				asString(asMap(prevRT["gpu"])["name"]),
				asString(c.settings["gpu"]),
			)
			st.Runtime = buildSyntheticDisconnectedRuntime(ep, prevRT)
			if prevState == "ready" && !isRuntimeWorkflowAutoReleasing(prevRT) {
				pn := c.buildGPUDisconnectedNotification(ep, gpuName, loc)
				pending = &pn
			}
		}
	}
	c.mu.Unlock()
	if pending != nil {
		c.emitPendingNotifications([]pendingControllerNotification{*pending})
	}
}

func (c *ColabOneController) handleSecondarySessionDropped(ep string, expectedOpGen uint64, triggerDriveSync bool) {
	wasReady := false
	wasWorkflowAR := false
	droppedGPU := ""
	var droppedOutNotif *pendingControllerNotification
	c.mu.Lock()
	if c.opBusy.Load() || c.opGen.Load() != expectedOpGen {
		c.mu.Unlock()
		return
	}
	if st, ok := c.instanceStates[ep]; ok && st != nil && st.Runtime != nil {
		stState := asString(st.Runtime["state"])
		wasReady = stState == "ready" || stState == "disconnected"
		wasWorkflowAR = isRuntimeWorkflowAutoReleasing(st.Runtime)
		droppedGPU = firstNonEmpty(asString(asMap(st.Runtime["gpu"])["name"]), asString(c.settings["gpu"]))
		if wasWorkflowAR {
			if pn, ok := c.buildWorkflowAutoReleaseOutputNotificationLocked(
				ep,
				st.Runtime,
				st.ComfyOutputs,
				st.Workflows,
				c.effectiveNotificationLocaleLocked(),
			); ok {
				pnCopy := pn
				droppedOutNotif = &pnCopy
			}
		}
	}
	delete(c.instanceStates, ep)
	delete(c.monitorHealth, ep)
	delete(c.upgradeAttempted, ep)
	c.pruneNotifiedTasksForEndpointLocked(ep, nil)
	c.mu.Unlock()

	if droppedOutNotif != nil {
		c.emitPendingNotifications([]pendingControllerNotification{*droppedOutNotif})
	}
	if wasWorkflowAR {
		c.log("远端实例已完成作品同步至 Google 云盘并自动释放", "云盘", "info")
		c.notifyGPUAutoReleasedForEndpoint(ep, droppedGPU, "workflow_sync", "", nil)
		if triggerDriveSync {
			c.triggerBackgroundDriveOutputsSync()
		}
	} else if wasReady {
		c.notifyGPUAutoReleasedForEndpoint(ep, droppedGPU, "unknown", "", nil)
		if triggerDriveSync {
			c.triggerBackgroundDriveOutputsSync()
		}
	}
}

func (c *ColabOneController) checkCUAutoRelease(ctx context.Context, now float64, sessions map[string]map[string]any) {
	if c.isShuttingDown(ctx) || c.opBusy.Load() || len(sessions) == 0 {
		return
	}
	if c.activeEndpointFrom(sessions) == "" {
		// Only share-owned GPUs are running; each share enforces its own independent CU quota.
		return
	}
	now = nowUnixFloat()
	c.mu.Lock()
	releaseMode, _, cuLimit, _ := c.currentReleasePolicyLocked()
	lastAuth := c.lastAuth
	lastPoll := c.lastCUReleasePoll
	lastAttempt := c.lastCUAutoReleaseAttempt
	c.mu.Unlock()
	if releaseMode != COLABONE_RELEASE_MODE_CU_LIMIT || cuLimit < COLABONE_MIN_RELEASE_CU_LIMIT {
		return
	}
	if lastAttempt > 0 && now-lastAttempt < 20.0 {
		return
	}
	consumed, rate, _, _, active := c.hostRunCUConsumption(now)
	if !active {
		return
	}
	approaching := rate > colabOneCUEpsilon && (cuLimit-consumed) <= (rate*60.0/3600.0)
	if (consumed >= cuLimit-1e-6 || approaching) && c.provider != nil && now-lastAuth > 8 && now-lastPoll > 8 {
		c.mu.Lock()
		c.lastCUReleasePoll = now
		c.mu.Unlock()
		acctGen, acctCreds := c.snapshotAccountGuard()
		acctCtx, acctCancel := context.WithTimeout(ctx, colabOneMonitorAccountTimeout)
		acct, err := c.provider.Account(acctCtx)
		acctCancel()
		if err == nil && acct != nil {
			if c.applyAccountRefreshIfCurrent(acctGen, acctCreds, acct, nowUnixFloat()) {
				c.observerWake.Set()
			}
		}
		if c.isShuttingDown(ctx) || c.opBusy.Load() {
			return
		}
		now = nowUnixFloat()
		c.mu.Lock()
		releaseMode, _, cuLimit, _ = c.currentReleasePolicyLocked()
		c.mu.Unlock()
		if releaseMode != COLABONE_RELEASE_MODE_CU_LIMIT || cuLimit < COLABONE_MIN_RELEASE_CU_LIMIT {
			return
		}
		consumed, _, _, _, active = c.hostRunCUConsumption(now)
		if !active {
			return
		}
	}
	if consumed < cuLimit-1e-6 {
		return
	}
	c.mu.Lock()
	c.lastCUAutoReleaseAttempt = now
	c.mu.Unlock()
	if !c.triggerCUAutoRelease(consumed, cuLimit) {
		c.mu.Lock()
		if c.lastCUAutoReleaseAttempt == now {
			c.lastCUAutoReleaseAttempt = 0
		}
		c.mu.Unlock()
	}
}

func (c *ColabOneController) triggerCUAutoRelease(consumed, cuLimit float64) bool {
	limitStr := formatColabOneCUCompact(cuLimit)
	_, err := c.asyncOperation(
		fmt.Sprintf("已达到 CU 消耗上限（%s CU），正在自动释放实例", limitStr),
		func() error {
			c.log(
				fmt.Sprintf("本次运行已消耗 %.2f CU，达到设定的 %s CU 自动释放上限，正在保存云盘并释放实例", consumed, limitStr),
				"GPU",
				"warning",
			)
			sessionsMap := c.vaultSessions()
			shareOwned := c.shareOwnerSnapshot()
			eps := make([]string, 0, len(sessionsMap))
			for ep := range sessionsMap {
				if shareOwned != nil && shareOwned[ep] != "" {
					continue
				}
				eps = append(eps, ep)
			}
			sort.Strings(eps)
			if len(eps) == 0 {
				return nil
			}
			activeEP := c.activeEndpointFrom(sessionsMap)
			sort.SliceStable(eps, func(i, j int) bool {
				if eps[i] == activeEP {
					return false
				}
				if eps[j] == activeEP {
					return true
				}
				return eps[i] < eps[j]
			})
			var firstErr error
			for _, ep := range eps {
				if c.stop.IsSet() {
					return nil
				}
				prepCtx, cancelPrep := context.WithTimeout(c.rootCtx, 25*time.Second)
				rpcEP := ep
				if ep == c.activeEndpoint() {
					rpcEP = ""
				}
				if _, err := c.remote(prepCtx, "POST", "prepare-release?auto=1", nil, rpcEP, 25*time.Second); err != nil {
					c.log("自动释放前远端收尾未完全成功，仍将继续释放实例以停止计费："+SafeMessage(err.Error()), "GPU", "warning")
				}
				cancelPrep()
				if err := c.releaseEndpoint(c.rootCtx, true, true, ep); err != nil && firstErr == nil {
					firstErr = err
				}
			}
			if firstErr == nil {
				c.log(
					fmt.Sprintf("已按 CU 上限（%s CU）完成实例自动释放，本次累计消耗 %.2f CU", limitStr, consumed),
					"GPU",
					"info",
				)
				c.notifyGPUAutoReleasedCULimit(consumed, limitStr)
			}
			return firstErr
		},
		map[string]any{
			"kind":             "cu_auto_release",
			"release_cu_limit": roundColabOneCULimit(cuLimit),
			"consumed_cu":      colabOneRoundCU(consumed),
		},
		func() error {
			if c.stop.IsSet() {
				return errors.New("客户端正在关闭")
			}
			if len(c.vaultSessions()) == 0 {
				return errors.New("当前无活跃实例")
			}
			c.mu.Lock()
			mode, _, limit, _ := c.currentReleasePolicyLocked()
			c.mu.Unlock()
			if mode != COLABONE_RELEASE_MODE_CU_LIMIT || limit < COLABONE_MIN_RELEASE_CU_LIMIT {
				return errors.New("自动释放策略已变更")
			}
			return nil
		},
	)
	return err == nil
}

func (c *ColabOneController) effectiveMonitorWait() time.Duration {
	baseWait := c.monitorInterval
	if baseWait <= 0 {
		baseWait = 2 * time.Second
	}
	wait := baseWait
	c.mu.Lock()
	defer c.mu.Unlock()
	inspectRT := func(rt map[string]any) {
		if rt == nil {
			return
		}
		for _, rawTask := range asAnySlice(rt["tasks"]) {
			t := asMap(rawTask)
			if t == nil || asString(t["state"]) != "running" {
				continue
			}
			kind := asString(t["kind"])
			if kind == "comfyui_tts_preview" {
				if fast := 350 * time.Millisecond; fast < wait {
					wait = fast
				}
			} else if kind == "live_start" || kind == "live_build_pack" {
				if fast := 700 * time.Millisecond; fast < wait {
					wait = fast
				}
			} else if kind == "download" || kind == "comfyui_install" || asMap(t["download"]) != nil {
				if fast := 800 * time.Millisecond; fast < wait {
					wait = fast
				}
			}
		}
		if comfy := asMap(rt["comfyui"]); comfy != nil {
			if pf := asMap(comfy["tts_preview_prefetch"]); pf != nil && asBool(pf["active"]) {
				if fast := 700 * time.Millisecond; fast < wait {
					wait = fast
				}
			}
		}
	}
	inspectRT(asMap(c.data["runtime"]))
	for _, st := range c.instanceStates {
		if st != nil {
			inspectRT(st.Runtime)
		}
	}
	hasFastTask := wait < baseWait

	// Fast recovery probe during transient grace window; gentle bounded backoff
	// during sustained outages so prolonged disconnects do not hammer Colab APIs
	// (without starving any healthy secondary instance running a fast task).
	activeRT := asMap(c.data["runtime"])
	activeState := asString(activeRT["state"])
	activeEP := asString(activeRT["id"])
	hasTransientRetry := false
	for ep, h := range c.monitorHealth {
		if h == nil || h.ConsecutiveFailures <= 0 {
			continue
		}
		epState := ""
		if ep == activeEP {
			epState = activeState
		} else if st := c.instanceStates[ep]; st != nil {
			epState = asString(st.Runtime["state"])
		}
		if epState != "" && epState != "disconnected" && epState != "stopped" {
			hasTransientRetry = true
			break
		}
	}
	if hasTransientRetry {
		if fast := 1 * time.Second; fast < wait {
			wait = fast
		}
	} else if !hasFastTask && activeState == "disconnected" && baseWait >= 500*time.Millisecond {
		if h := c.monitorHealth[activeEP]; h != nil {
			if h.ConsecutiveFailures > 10 {
				if slow := 10 * time.Second; slow > wait {
					wait = slow
				}
			} else if h.ConsecutiveFailures > 5 {
				if slow := 5 * time.Second; slow > wait {
					wait = slow
				}
			}
		}
	}
	return wait
}

func (c *ColabOneController) runMonitorLoop() {
	for !c.stop.IsSet() {
		// Clear wake BEFORE running MonitorOnce so any wake signaled while
		// MonitorOnce is in flight is preserved and runs immediately afterward.
		if c.monitorWake != nil {
			c.monitorWake.Clear()
		}
		c.MonitorOnce(c.rootCtx)
		if c.stop.IsSet() {
			return
		}
		timer := time.NewTimer(c.effectiveMonitorWait())
		var wakeCh <-chan struct{}
		if c.monitorWake != nil {
			wakeCh = c.monitorWake.Chan()
		}
		select {
		case <-c.stop.Chan():
			timer.Stop()
			return
		case <-wakeCh:
			timer.Stop()
		case <-timer.C:
		}
	}
}
