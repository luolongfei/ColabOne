package controller

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"
)

const colabOneRuntimeResetUpgradeHint = "当前远端服务版本暂不支持原地重置实例，请先点击顶部「立即热更新」升级远端服务后再试"

func (c *ColabOneController) resolveResetTarget(endpoint string) (targetEP string, rpcEP string, active bool, err error) {
	sessions := c.vaultSessions()
	activeEP := c.activeEndpointFrom(sessions)
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		ep = activeEP
		if ep == "" {
			c.mu.Lock()
			rt := asMap(c.data["runtime"])
			if rt != nil && asString(rt["state"]) == "ready" {
				ep = asTrimmedString(rt["id"])
			}
			c.mu.Unlock()
		}
		if ep == "" {
			return "", "", false, errors.New("请先启动远端 GPU 实例")
		}
	}
	if len(sessions) > 0 {
		if _, managed := sessions[ep]; !managed {
			return "", "", false, errors.New("目标实例未由当前客户端托管或已释放")
		}
	} else {
		c.mu.Lock()
		rt := asMap(c.data["runtime"])
		readyID := ""
		if rt != nil && asString(rt["state"]) == "ready" {
			readyID = asTrimmedString(rt["id"])
		}
		c.mu.Unlock()
		if readyID == "" || ep != readyID {
			return "", "", false, errors.New("目标实例未由当前客户端托管或已释放")
		}
	}
	useExplicit := activeEP != "" && ep != activeEP
	if useExplicit {
		rpcEP = ep
	}
	return ep, rpcEP, !useExplicit, nil
}

func (c *ColabOneController) remoteExplicitlyLacksResetCapability(targetEP string, useExplicit bool) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	var rt map[string]any
	if !useExplicit {
		rt = asMap(c.data["runtime"])
	} else if st := c.instanceStates[targetEP]; st != nil {
		rt = st.Runtime
	}
	if rt == nil || asString(rt["state"]) != "ready" {
		return false
	}
	caps := asAnySlice(rt["capabilities"])
	if len(caps) == 0 {
		return false
	}
	for _, item := range caps {
		if asString(item) == "runtime_reset" {
			return false
		}
	}
	return true
}

func (c *ColabOneController) clearAutoStartPublicAPIForEndpoint(endpoint string) {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return
	}
	prefix := ep + ":"
	c.mu.Lock()
	c.autoStartAPISuppressGen[ep]++
	delete(c.deferredAutoStartAPI, ep)
	for key := range c.autoStartAPIHandled {
		if strings.HasPrefix(key, prefix) {
			delete(c.autoStartAPIHandled, key)
		}
	}
	c.mu.Unlock()
}

func formatColabOneResetMiB(mib int) string {
	if mib <= 0 {
		return "0.0 GiB"
	}
	return fmt.Sprintf("%.1f GiB", float64(mib)/1024.0)
}

func formatColabOneResetBytes(size int64) string {
	if size <= 0 {
		return "0 B"
	}
	const (
		kib = 1024.0
		mib = 1024.0 * 1024.0
		gib = 1024.0 * 1024.0 * 1024.0
	)
	f := float64(size)
	switch {
	case f >= gib:
		return fmt.Sprintf("%.1f GiB", f/gib)
	case f >= mib:
		return fmt.Sprintf("%.1f MiB", f/mib)
	case f >= kib:
		return fmt.Sprintf("%.1f KiB", f/kib)
	default:
		return fmt.Sprintf("%d B", size)
	}
}

// PreviewResetInstance queries a managed remote runtime for pre-reset GPU, disk,
// active task, and unsaved output metrics, enriched with host share metadata.
func (c *ColabOneController) PreviewResetInstance(ctx context.Context, endpoint string) (map[string]any, error) {
	if ctx == nil {
		ctx = c.rootCtx
		if ctx == nil {
			ctx = context.Background()
		}
	}
	targetEP, rpcEP, active, err := c.resolveResetTarget(endpoint)
	if err != nil {
		return nil, err
	}
	if c.remoteExplicitlyLacksResetCapability(targetEP, !active) {
		return nil, errors.New(colabOneRuntimeResetUpgradeHint)
	}
	raw, err := c.remote(ctx, "GET", "reset/preview", nil, rpcEP, 25*time.Second)
	if err != nil {
		if isMissingRemoteRoute404(err) {
			return nil, errors.New(colabOneRuntimeResetUpgradeHint)
		}
		return nil, err
	}
	preview := deepCopyMap(asMap(raw))
	if preview == nil {
		preview = map[string]any{}
	}
	preview["endpoint"] = targetEP
	preview["active"] = active

	sessions := c.vaultSessions()
	remotes := c.vaultRemotes()
	accel := ""
	if rem := remotes[targetEP]; rem != nil {
		accel = strings.ToUpper(asTrimmedString(rem["gpu"]))
	}
	if accel == "" {
		if sess := sessions[targetEP]; sess != nil {
			accel = strings.ToUpper(asTrimmedString(sess["accelerator"]))
		}
	}
	if accel != "" {
		preview["accelerator"] = accel
	}

	c.mu.Lock()
	policy, hasShare := c.shareReleaseOverrides[targetEP]
	c.mu.Unlock()
	if hasShare && strings.TrimSpace(policy.ShareID) != "" {
		shareID := strings.TrimSpace(policy.ShareID)
		preview["share_id"] = shareID
		if lbl := c.lookupShareLabel(shareID); lbl != "" {
			preview["share_label"] = lbl
		}
	}

	return preview, nil
}

// ResetInstance resets a managed remote GPU runtime in place without releasing its
// Colab GPU allocation, freeing VRAM/RAM and deep-cleaning models, engines, and caches.
func (c *ColabOneController) ResetInstance(ctx context.Context, endpoint string, keepOutputs bool) (map[string]any, error) {
	if ctx == nil {
		ctx = c.rootCtx
		if ctx == nil {
			ctx = context.Background()
		}
	}
	targetEP, rpcEP, active, err := c.resolveResetTarget(endpoint)
	if err != nil {
		return nil, err
	}
	if c.remoteExplicitlyLacksResetCapability(targetEP, !active) {
		return nil, errors.New(colabOneRuntimeResetUpgradeHint)
	}
	title := "重置远端 GPU 实例"
	if !active && targetEP != "" {
		title = "重置远端实例 " + targetEP
	}
	meta := map[string]any{
		"kind":         "runtime_reset",
		"endpoint":     targetEP,
		"keep_outputs": keepOutputs,
	}
	onStart := func() error {
		reTargetEP, reRPCEP, reActive, reErr := c.resolveResetTarget(endpoint)
		if reErr != nil {
			return reErr
		}
		if c.remoteExplicitlyLacksResetCapability(reTargetEP, !reActive) {
			return errors.New(colabOneRuntimeResetUpgradeHint)
		}
		targetEP = reTargetEP
		rpcEP = reRPCEP
		active = reActive
		meta["endpoint"] = targetEP
		if !active && targetEP != "" {
			meta["title"] = "重置远端实例 " + targetEP
		} else {
			meta["title"] = "重置远端 GPU 实例"
		}
		return nil
	}
	return c.asyncOperation(title, func() error {
		c.mu.Lock()
		if active {
			c.cancelOneShotLocked(false)
		}
		c.pruneNotifiedTasksForEndpointLocked(targetEP, nil)
		c.mu.Unlock()
		c.clearAutoStartPublicAPIForEndpoint(targetEP)
		c.log(
			fmt.Sprintf("正在重置远端实例 %s（保留 GPU 租约，卸载显存并清理模型与环境缓存）", targetEP),
			"GPU",
			"info",
		)
		rawRes, resetErr := c.remote(
			c.rootCtx,
			"POST",
			"reset",
			map[string]any{"keep_outputs": keepOutputs},
			rpcEP,
			180*time.Second,
		)
		if resetErr != nil {
			if isMissingRemoteRoute404(resetErr) {
				return errors.New(colabOneRuntimeResetUpgradeHint)
			}
			return resetErr
		}
		resMap := asMap(rawRes)
		if resMap == nil {
			resMap = map[string]any{}
		}
		vramBefore, _ := asInt(resMap["vram_before_mib"])
		vramAfter, _ := asInt(resMap["vram_after_mib"])
		vramFreed, _ := asInt(resMap["vram_freed_mib"])
		diskFreed, _ := asInt64(resMap["disk_freed_bytes"])
		clearedOutputs, _ := asInt(resMap["cleared_outputs_count"])
		warnings := make([]string, 0)
		for _, item := range asAnySlice(resMap["warnings"]) {
			if msg := asTrimmedString(item); msg != "" {
				warnings = append(warnings, msg)
			}
		}
		cleanedCategories := make([]string, 0)
		for _, item := range asAnySlice(resMap["cleaned_categories"]) {
			if cat := asTrimmedString(item); cat != "" {
				cleanedCategories = append(cleanedCategories, cat)
			}
		}

		c.log(
			fmt.Sprintf(
				"远端实例重置完成：显存由 %s 降至 %s，释放磁盘 %s，GPU 实例保持在线",
				formatColabOneResetMiB(vramBefore),
				formatColabOneResetMiB(vramAfter),
				formatColabOneResetBytes(diskFreed),
			),
			"GPU",
			"info",
		)
		for _, warn := range warnings {
			c.log("重置提示："+warn, "GPU", "warning")
		}

		if refErr := c.RefreshRemote(c.rootCtx, rpcEP); refErr != nil {
			c.log("重置已完成，但刷新远端状态失败："+SafeMessage(refErr.Error()), "GPU", "warning")
		}

		lastReset := map[string]any{
			"id":                    generateTokenHex(8),
			"endpoint":              targetEP,
			"completed_at":          nowUnixFloat(),
			"keep_outputs":          keepOutputs,
			"vram_before_mib":       vramBefore,
			"vram_after_mib":        vramAfter,
			"vram_freed_mib":        vramFreed,
			"disk_freed_bytes":      diskFreed,
			"cleared_outputs_count": clearedOutputs,
			"cleaned_categories":    cleanedCategories,
			"warnings":              warnings,
		}
		c.Update(map[string]any{"last_reset": lastReset})
		return nil
	}, meta, onStart)
}
