package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"path/filepath"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/auth"
	"github.com/luolongfei/ColabOne/console/internal/comfyui"
)

const (
	colabOneTtsPreviewUpgradeHint        = "当前远端服务版本暂不支持 TTS 音色试听，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneLongCatNativeUpgradeHint     = "当前远端实例服务版本较旧，暂不支持原生 LongCat-Video-Avatar 1.6 管线，请先点击「热更新服务」或重新启动 GPU 实例"
	colabOneFashionTryonUpgradeHint      = "当前远端服务版本暂不支持 AI 模特换装棚拍工作流，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneFashionPoseStudioUpgradeHint = "当前远端服务版本暂不支持姿势工作台与姿势参考图功能，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneFashionPose3dUpgradeHint     = "当前远端服务版本暂不支持 3D 人偶摆姿功能，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneWorkflowQueueUpgradeHint     = "当前远端服务版本暂不支持工作流排队，请点击顶部提示热更新远端服务"
	colabOneCompactionV2UpgradeHint      = "当前远端服务版本暂不支持查看压缩详情，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneTtsPreviewChunkBytes         = 512 * 1024
	colabOneMaxTtsPreviewBytes           = 16 * 1024 * 1024
	colabOneMaxTtsPreviewChunks          = 256
)

func requestUsesFashionPoseStudio(req map[string]any) bool {
	if overrides := asMap(req["overrides"]); overrides != nil {
		if strings.TrimSpace(asString(overrides["pipeline.pose_shots"])) != "" {
			return true
		}
		if strings.EqualFold(strings.TrimSpace(asString(overrides["pipeline.shot_pack"])), "kids_4") {
			return true
		}
	}
	if inputs := asMap(req["inputs"]); inputs != nil {
		for k, v := range inputs {
			if (strings.HasPrefix(k, "pipeline.pose_ref_") || strings.HasPrefix(k, "pipeline.pose_3d_")) && strings.TrimSpace(asString(v)) != "" {
				return true
			}
		}
	}
	return false
}

func requestUsesFashionPose3d(req map[string]any) bool {
	if inputs := asMap(req["inputs"]); inputs != nil {
		for k, v := range inputs {
			if strings.HasPrefix(k, "pipeline.pose_3d_") && strings.TrimSpace(asString(v)) != "" {
				return true
			}
		}
	}
	if overrides := asMap(req["overrides"]); overrides != nil {
		raw := strings.TrimSpace(asString(overrides["pipeline.pose_shots"]))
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

func (c *ColabOneController) hasExportedDriveOutput(identity string) bool {
	cleanID := strings.ToLower(strings.TrimSpace(identity))
	if !reHex32ID.MatchString(cleanID) {
		return false
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	acctKey := c.currentDriveAccountKeyLocked()
	if acctKey == "" || c.driveOutputs == nil {
		return false
	}
	bucket := c.driveOutputs[acctKey]
	if bucket == nil {
		return false
	}
	rec := bucket[cleanID]
	return rec != nil && (sanitizeDriveFileID(rec.DriveFileID) != "" || rec.DriveExported)
}

func (c *ColabOneController) builtinTemplateVideoBackend(workflowID string) string {
	if workflowID == "" {
		return ""
	}
	for _, wf := range c.builtinWorkflows() {
		if asString(wf["id"]) != workflowID {
			continue
		}
		if pipe := asMap(wf["pipeline"]); pipe != nil {
			return asString(pipe["video_backend"])
		}
		return ""
	}
	return ""
}

func (c *ColabOneController) readyRemoteLacksCapability(capability string) bool {
	if capability == "" {
		return false
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	rt := asMap(c.data["runtime"])
	if rt == nil || asString(rt["state"]) != "ready" {
		return false
	}
	for _, item := range asAnySlice(rt["capabilities"]) {
		if asString(item) == capability {
			return false
		}
	}
	return true
}

func (c *ColabOneController) remoteExplicitlyLacksCapability(capability string) bool {
	if capability == "" {
		return false
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	rt := asMap(c.data["runtime"])
	if rt == nil || asString(rt["state"]) != "ready" {
		return false
	}
	caps := asAnySlice(rt["capabilities"])
	if len(caps) == 0 {
		return false
	}
	for _, item := range caps {
		if asString(item) == capability {
			return false
		}
	}
	return true
}

func isMissingRemoteRoute404(err error) bool {
	if err == nil {
		return false
	}
	msg := strings.TrimSpace(err.Error())
	lower := strings.ToLower(msg)
	if strings.Contains(msg, "不存在") ||
		strings.Contains(msg, "Colab request failed") ||
		strings.Contains(lower, "kernel") ||
		strings.Contains(lower, "proxy") {
		return false
	}
	return strings.EqualFold(msg, "not found") ||
		msg == "远端服务返回 HTTP 404" ||
		(httpStatusCode(err) == 404 && !strings.Contains(msg, "Colab request failed"))
}

func (c *ColabOneController) resolveBillingAccountContext() (
	loggedIn bool,
	accountEmail string,
	curBalPtr *float64,
	curRatePtr *float64,
	checkedAt float64,
) {
	c.mu.Lock()
	acct := deepCopyMap(asMap(c.data["account"]))
	c.mu.Unlock()
	var colabCreds any
	if c.vault != nil {
		colabCreds, _ = c.vault.Get("colab")
	}
	loggedIn = asBool(acct["logged_in"]) || asBool(colabCreds)

	accountEmail = asTrimmedString(acct["email"])
	if accountEmail == "" && loggedIn && c.vault != nil {
		if profVal, ok := c.vault.Get("google_profile"); ok {
			accountEmail = asTrimmedString(asMap(profVal)["email"])
		}
	}
	if bal, ok := asFloat(acct["balance"]); ok {
		curBalPtr = &bal
	}
	if rate, ok := asFloat(acct["rate"]); ok {
		curRatePtr = &rate
	}
	checkedAt, _ = asFloat(acct["checked_at"])
	return loggedIn, accountEmail, curBalPtr, curRatePtr, checkedAt
}

func parseBillingTimezonePayload(payload map[string]any) (string, *int) {
	timezone := asTrimmedString(payload["timezone"])
	var utcOffsetPtr *int
	if rawOff, exists := payload["utc_offset_seconds"]; exists && rawOff != nil {
		if off, ok := asInt(rawOff); ok {
			utcOffsetPtr = &off
		}
	}
	return timezone, utcOffsetPtr
}

// ComfyTtsPreviewValidator is an optional interface that ComfyValidator implementations
// may satisfy to validate TTS voice preview requests before making a remote RPC.
type ComfyTtsPreviewValidator interface {
	ValidateTtsPreviewRequest(raw map[string]any) (map[string]any, error)
}

// Command dispatches a desktop RPC action and sanitizes the result for JSON transport.
func (c *ColabOneController) Command(ctx context.Context, action string, payload map[string]any) (any, error) {
	if ctx == nil {
		ctx = c.rootCtx
	}
	if payload == nil {
		payload = map[string]any{}
	}
	res, err := c.dispatchCommand(ctx, action, payload)
	if err != nil {
		return nil, err
	}
	return SanitizeJSONValue(res), nil
}

func (c *ColabOneController) dispatchCommand(ctx context.Context, action string, payload map[string]any) (any, error) {
	switch action {
	case "snapshot":
		return c.Snapshot(), nil

	case "locale.set":
		rawLocale := asTrimmedString(payload["locale"])
		persist := asBool(payload["persist"])
		if !validColabOneLocales[rawLocale] {
			return nil, errors.New("不支持的语言选项")
		}
		if persist {
			c.persistMu.Lock()
			c.mu.Lock()
			prevLocale, hadPrevLocale := c.settings["locale"]
			c.settings["locale"] = rawLocale
			snapshotSettings := deepCopyMap(c.settings)
			c.mu.Unlock()
			saveErr := AtomicJSON(filepath.Join(c.directory, "settings.json"), snapshotSettings)
			if saveErr != nil {
				c.mu.Lock()
				if hadPrevLocale {
					c.settings["locale"] = prevLocale
				} else {
					delete(c.settings, "locale")
				}
				c.mu.Unlock()
				c.persistMu.Unlock()
				return nil, saveErr
			}
			c.persistMu.Unlock()
		}
		if c.auth != nil {
			c.auth.SetLocale(rawLocale)
		}
		return map[string]any{"ok": true, "locale": rawLocale, "persisted": persist}, nil

	case "billing.usage":
		loggedIn, accountEmail, curBalPtr, curRatePtr, checkedAt := c.resolveBillingAccountContext()

		var startSec, endSec int64
		if v, ok := asInt64(payload["start"]); ok {
			startSec = v
		}
		if v, ok := asInt64(payload["end"]); ok {
			endSec = v
		}
		timezone, utcOffsetPtr := parseBillingTimezonePayload(payload)

		return c.cuUsage.Query(ColabOneCUUsageQuery{
			AccountEmail:   accountEmail,
			LoggedIn:       loggedIn,
			CurrentBalance: curBalPtr,
			CurrentRate:    curRatePtr,
			CheckedAt:      checkedAt,
			Start:          startSec,
			End:            endSec,
			Timezone:       timezone,
			UTCOffsetSec:   utcOffsetPtr,
		}), nil

	case "billing.expiry.plan.save":
		loggedIn, accountEmail, curBalPtr, _, _ := c.resolveBillingAccountContext()
		if !loggedIn {
			return nil, errors.New("请先登录 Google 账号后再配置 CU 套餐")
		}
		preset := asTrimmedString(payload["preset"])
		monthlyCU, _ := asFloat(payload["monthly_cu"])
		startDate := asTrimmedString(payload["start_date"])
		autoRenew := true
		if rawAuto, exists := payload["auto_renew"]; exists && rawAuto != nil {
			autoRenew = asBool(rawAuto)
		}
		validityDays := colabOneCUDefaultValidityDays
		if rawVal, exists := payload["validity_days"]; exists && rawVal != nil {
			if v, ok := asInt(rawVal); ok && v > 0 {
				validityDays = v
			}
		}
		timezone, utcOffsetPtr := parseBillingTimezonePayload(payload)
		summary, err := c.cuUsage.SaveCUPlan(accountEmail, preset, monthlyCU, startDate, autoRenew, validityDays, curBalPtr, timezone, utcOffsetPtr)
		if err != nil {
			return nil, err
		}
		c.checkAndEmitCUExpiryNotifications(accountEmail, curBalPtr)
		return map[string]any{"ok": true, "cu_expiry": summary.ToMap()}, nil

	case "billing.expiry.plan.clear":
		loggedIn, accountEmail, curBalPtr, _, _ := c.resolveBillingAccountContext()
		if !loggedIn {
			return nil, errors.New("请先登录 Google 账号后再配置 CU 套餐")
		}
		clearLots := asBool(payload["clear_lots"])
		timezone, utcOffsetPtr := parseBillingTimezonePayload(payload)
		summary, err := c.cuUsage.ClearCUPlan(accountEmail, clearLots, curBalPtr, timezone, utcOffsetPtr)
		if err != nil {
			return nil, err
		}
		return map[string]any{"ok": true, "cu_expiry": summary.ToMap()}, nil

	case "billing.expiry.lot.add":
		loggedIn, accountEmail, curBalPtr, _, _ := c.resolveBillingAccountContext()
		if !loggedIn {
			return nil, errors.New("请先登录 Google 账号后再管理 CU 批次")
		}
		grantDate := asTrimmedString(payload["grant_date"])
		amount, _ := asFloat(payload["amount"])
		validityDays := colabOneCUDefaultValidityDays
		if rawVal, exists := payload["validity_days"]; exists && rawVal != nil {
			if v, ok := asInt(rawVal); ok && v > 0 {
				validityDays = v
			}
		}
		note := asTrimmedString(payload["note"])
		timezone, utcOffsetPtr := parseBillingTimezonePayload(payload)
		summary, err := c.cuUsage.AddManualGrantLot(accountEmail, grantDate, amount, validityDays, note, curBalPtr, timezone, utcOffsetPtr)
		if err != nil {
			return nil, err
		}
		c.checkAndEmitCUExpiryNotifications(accountEmail, curBalPtr)
		return map[string]any{"ok": true, "cu_expiry": summary.ToMap()}, nil

	case "billing.expiry.lot.confirm":
		loggedIn, accountEmail, curBalPtr, _, _ := c.resolveBillingAccountContext()
		if !loggedIn {
			return nil, errors.New("请先登录 Google 账号后再管理 CU 批次")
		}
		lotID := asTrimmedString(payload["lot_id"])
		grantDate := asTrimmedString(payload["grant_date"])
		var amount float64
		if rawAmt, exists := payload["amount"]; exists && rawAmt != nil {
			if s, okStr := rawAmt.(string); !okStr || strings.TrimSpace(s) != "" {
				parsedAmt, okAmt := asFloat(rawAmt)
				if !okAmt || parsedAmt <= 0 {
					return nil, errors.New("确认的 CU 数量无效")
				}
				amount = parsedAmt
			}
		}
		timezone, utcOffsetPtr := parseBillingTimezonePayload(payload)
		summary, err := c.cuUsage.ConfirmGrantLot(accountEmail, lotID, grantDate, amount, curBalPtr, timezone, utcOffsetPtr)
		if err != nil {
			return nil, err
		}
		c.checkAndEmitCUExpiryNotifications(accountEmail, curBalPtr)
		return map[string]any{"ok": true, "cu_expiry": summary.ToMap()}, nil

	case "billing.expiry.lot.delete":
		loggedIn, accountEmail, curBalPtr, _, _ := c.resolveBillingAccountContext()
		if !loggedIn {
			return nil, errors.New("请先登录 Google 账号后再管理 CU 批次")
		}
		lotID := asTrimmedString(payload["lot_id"])
		timezone, utcOffsetPtr := parseBillingTimezonePayload(payload)
		summary, err := c.cuUsage.DeleteGrantLot(accountEmail, lotID, curBalPtr, timezone, utcOffsetPtr)
		if err != nil {
			return nil, err
		}
		return map[string]any{"ok": true, "cu_expiry": summary.ToMap()}, nil

	case "account.type.save":
		return c.saveAccountType(payload)

	case "account.switch":
		return c.switchGoogleAccount(ctx, payload)

	case "account.logout":
		return c.logoutGoogleAccount(ctx)

	case "account.remove":
		return c.removeSavedGoogleAccount(ctx, payload)

	case "account.note.save":
		return c.saveGoogleAccountNote(payload)

	case "account.refresh":
		if c.provider == nil {
			return nil, errors.New("Provider 未配置")
		}
		c.log("正在刷新 Google 账号余额与运行实例状态", "计费", "info")
		acctGen, acctCreds := c.snapshotAccountGuard()
		account, err := c.provider.Account(ctx)
		if err != nil {
			return nil, err
		}
		if account == nil {
			account = map[string]any{"logged_in": false}
		}
		if !c.applyAccountRefreshIfCurrent(acctGen, acctCreds, account, nowUnixFloat()) {
			return map[string]any{"ok": true, "stale": true, "assignments": 0}, nil
		}
		c.observerWake.Set()
		c.mu.Lock()
		hasDisconnected := asString(asMap(c.data["runtime"])["state"]) == "disconnected"
		if hasDisconnected {
			c.lastHeartbeat = 0
		}
		for _, st := range c.instanceStates {
			if st != nil && asString(st.Runtime["state"]) == "disconnected" {
				st.LastHeartbeat = 0
				hasDisconnected = true
			}
		}
		if hasDisconnected {
			for _, h := range c.monitorHealth {
				if h != nil {
					h.ConfigRetryAfter = 0
					if h.ConsecutiveFailures > colabOneMonitorDisconnectThreshold {
						h.ConsecutiveFailures = colabOneMonitorDisconnectThreshold
					}
				}
			}
		}
		c.mu.Unlock()
		if c.monitorWake != nil {
			c.monitorWake.Set()
		}
		assignments, _ := asInt(account["assignments"])
		if asBool(account["logged_in"]) {
			balance, _ := asFloat(account["balance"])
			rate, _ := asFloat(account["rate"])
			c.log(
				fmt.Sprintf("账号状态已刷新 · 余额 %.2f CU · 费率 %.2f CU/小时 · 活跃 %d 台", balance, rate, assignments),
				"计费",
				"info",
			)
		} else {
			c.log("账号状态已刷新（当前未登录）", "计费", "info")
		}
		return map[string]any{"ok": true, "assignments": assignments}, nil

	case "runtime.select":
		return c.SelectInstance(ctx, asString(payload["endpoint"]))

	case "monitor.select":
		return c.SelectMonitor(asString(payload["endpoint"]))

	case "monitor.pause":
		var paused *bool
		if v, exists := payload["paused"]; exists && v != nil {
			b := asBool(v)
			paused = &b
		}
		return c.SetMonitorPaused(paused), nil

	case "monitor.retry":
		return c.RetryMonitor(), nil

	case "api.key":
		c.vaultConfigMu.Lock()
		api := map[string]any{}
		if v, ok := c.vault.Get("public_api"); ok {
			if m := asMap(v); m != nil {
				api = deepCopyMap(m)
			}
		}
		if asString(api["api_key"]) == "" {
			api["api_key"] = generateAPIKey()
			if err := c.vault.Set("public_api", api); err != nil {
				c.vaultConfigMu.Unlock()
				return nil, err
			}
		}
		key := asString(api["api_key"])
		c.vaultConfigMu.Unlock()
		return map[string]any{"key": key}, nil

	case "api.tunnel_token":
		c.vaultConfigMu.Lock()
		api := map[string]any{}
		if v, ok := c.vault.Get("public_api"); ok {
			if m := asMap(v); m != nil {
				api = m
			}
		}
		tok := asString(api["tunnel_token"])
		c.vaultConfigMu.Unlock()
		return map[string]any{"token": tok}, nil

	case "api.rotate":
		// Revoke the running gateway first. Never report a local-only rotation as successful.
		c.suppressAutoStartPublicAPIForCurrentRuntime()
		if len(c.vaultSessions()) > 0 {
			c.log("正在停止运行中的对外 API 以吊销旧密钥", "API", "info")
			if _, err := c.remote(ctx, "POST", "public-api/stop", nil, "", 0); err != nil {
				return nil, err
			}
			if err := c.RefreshRemote(ctx, ""); err != nil {
				return nil, err
			}
		}
		c.vaultConfigMu.Lock()
		api := map[string]any{}
		if v, ok := c.vault.Get("public_api"); ok {
			if m := asMap(v); m != nil {
				api = deepCopyMap(m)
			}
		}
		api["api_key"] = generateAPIKey()
		if err := c.vault.Set("public_api", api); err != nil {
			c.vaultConfigMu.Unlock()
			return nil, err
		}
		c.vaultConfigMu.Unlock()
		c.log("API Key 已更换；重新开启服务后使用新密钥", "API", "info")
		return map[string]any{"ok": true}, nil

	case "api.start", "api.save":
		if rawMode, exists := payload["mode"]; exists && rawMode != nil {
			modeStr := asString(rawMode)
			if modeStr != "" && modeStr != "named" {
				return nil, errors.New("已不再支持临时域名，请配置固定域名和 Cloudflare Tunnel Token")
			}
		}
		c.vaultConfigMu.Lock()
		saved := map[string]any{}
		if v, ok := c.vault.Get("public_api"); ok {
			if m := asMap(v); m != nil {
				saved = deepCopyMap(m)
			}
		}
		domain := asString(saved["domain"])
		if _, exists := payload["domain"]; exists {
			domain = asString(payload["domain"])
		}
		tunnelTok := asString(payload["tunnel_token"])
		if tunnelTok == "" {
			tunnelTok = asString(saved["tunnel_token"])
		}
		apiKey := asString(saved["api_key"])
		if apiKey == "" {
			apiKey = generateAPIKey()
		}
		config, err := c.validatePublicAPIConfig(map[string]any{
			"mode":         "named",
			"domain":       domain,
			"tunnel_token": tunnelTok,
			"api_key":      apiKey,
		})
		if err != nil {
			c.vaultConfigMu.Unlock()
			return nil, errors.New("API 配置无效：请填写公网 HTTPS 固定域名，并粘贴有效的 Cloudflare Tunnel 安装命令或 Token")
		}
		stored := deepCopyMap(saved)
		stored["mode"] = "named"
		stored["api_key"] = asString(config["api_key"])
		stored["domain"] = asString(config["domain"])
		stored["tunnel_token"] = asString(config["tunnel_token"])
		if err := c.vault.Set("public_api", stored); err != nil {
			c.vaultConfigMu.Unlock()
			return nil, err
		}
		c.vaultConfigMu.Unlock()
		if action == "api.save" {
			c.log("已保存对外 API 固定域名与隧道配置", "API", "info")
			return map[string]any{"ok": true}, nil
		}
		cfgCopy := deepCopyMap(config)
		return c.asyncOperation("开启远端对外 API", func() error {
			c.log("正在向远端下发对外 API 配置并启动网关", "API", "info")
			if _, err := c.remote(c.rootCtx, "POST", "public-api/start", cfgCopy, "", 0); err != nil {
				return err
			}
			c.syncRemoteAPICompactionPolicy(c.rootCtx, "", false, false)
			c.syncRemoteAPIReasoningPolicy(c.rootCtx, "", false, false)
			c.log("远端已受理对外 API 启动请求，正在刷新状态", "API", "info")
			return c.RefreshRemote(c.rootCtx, "")
		}, nil, nil)

	case "api.compaction.save":
		return c.SaveAPICompactionPolicy(ctx, payload)

	case "api.reasoning.save":
		return c.SaveAPIReasoningPolicy(ctx, payload)

	case "api.compaction.detail":
		reqID := asTrimmedString(payload["request_id"])
		if reqID == "" || len(reqID) > 128 {
			return nil, errors.New("缺少有效的请求 ID")
		}
		for _, ch := range reqID {
			if !((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch == '-' || ch == '_') {
				return nil, errors.New("请求 ID 格式无效")
			}
		}
		c.mu.Lock()
		rt := asMap(c.data["runtime"])
		rtReady := rt != nil && asString(rt["state"]) == "ready"
		hasV2 := rtReady && runtimeSupportsCapability(rt, "public_api_compaction_v2")
		c.mu.Unlock()
		if !rtReady {
			return nil, errors.New("请先启动远端 GPU 实例")
		}
		if !hasV2 {
			return nil, errors.New(colabOneCompactionV2UpgradeHint)
		}
		return c.remote(ctx, "GET", "public-api/compaction-detail/"+url.PathEscape(reqID), nil, "", 20*time.Second)

	case "api.stop":
		c.suppressAutoStartPublicAPIForCurrentRuntime()
		return c.asyncOperation("关闭对外 API", func() error {
			c.log("正在关闭远端对外 API 与 Cloudflare 隧道", "API", "info")
			if _, err := c.remote(c.rootCtx, "POST", "public-api/stop", nil, "", 0); err != nil {
				return err
			}
			c.suppressAutoStartPublicAPIForCurrentRuntime()
			if err := c.RefreshRemote(c.rootCtx, ""); err != nil {
				return err
			}
			c.log("远端对外 API 已关闭", "API", "info")
			return nil
		}, nil, nil)

	case "comfyui.start":
		ep := asTrimmedString(payload["_share_endpoint"])
		if ep != "" {
			if _, exists := c.vaultSessions()[ep]; !exists {
				return nil, errors.New("目标实例已释放")
			}
		}
		c.log("请求启动远端 ComfyUI 引擎", "ComfyUI", "info")
		res, err := c.remote(ctx, "POST", "comfyui/start", nil, ep, 0)
		if err != nil {
			return nil, err
		}
		if err := c.RefreshRemote(ctx, ep); err != nil {
			return nil, err
		}
		c.log("远端已受理 ComfyUI 启动任务", "ComfyUI", "info")
		return res, nil

	case "comfyui.stop":
		return c.asyncOperation("停止远端 ComfyUI", func() error {
			c.log("正在停止远端 ComfyUI 引擎与画布隧道", "ComfyUI", "info")
			if _, err := c.remote(c.rootCtx, "POST", "comfyui/stop", nil, "", 0); err != nil {
				return err
			}
			if err := c.RefreshRemote(c.rootCtx, ""); err != nil {
				return err
			}
			c.log("远端 ComfyUI 引擎已停止", "ComfyUI", "info")
			return nil
		}, nil, nil)

	case "comfyui.free":
		c.log("请求释放 ComfyUI 远端显存", "ComfyUI", "info")
		res, err := c.remote(ctx, "POST", "comfyui/free", nil, "", 0)
		if err != nil {
			return nil, err
		}
		if err := c.RefreshRemote(ctx, ""); err != nil {
			return nil, err
		}
		c.log("已释放 ComfyUI 远端显存", "ComfyUI", "info")
		return res, nil

	case "comfyui.canvas.save", "comfyui.canvas.start":
		if rawMode, exists := payload["mode"]; exists && rawMode != nil {
			modeStr := asString(rawMode)
			if modeStr != "" && modeStr != "named" {
				return nil, errors.New("已不再支持临时域名，请配置固定域名和 Cloudflare Tunnel Token")
			}
		}
		c.vaultConfigMu.Lock()
		saved := map[string]any{}
		if v, ok := c.vault.Get("comfyui_canvas"); ok {
			if m := asMap(v); m != nil {
				saved = deepCopyMap(m)
			}
		}
		domain := asString(saved["domain"])
		if _, exists := payload["domain"]; exists {
			domain = asString(payload["domain"])
		}
		tunnelTok := asString(payload["tunnel_token"])
		if tunnelTok == "" {
			tunnelTok = asString(saved["tunnel_token"])
		}
		config, err := c.validateComfyCanvasConfig(map[string]any{
			"mode":         "named",
			"domain":       domain,
			"tunnel_token": tunnelTok,
		})
		if err != nil {
			c.vaultConfigMu.Unlock()
			return nil, errors.New("ComfyUI 画布配置无效：请填写公网 HTTPS 固定域名，并粘贴有效的 Cloudflare Tunnel 安装命令或 Token")
		}
		stored := deepCopyMap(saved)
		stored["mode"] = "named"
		stored["domain"] = asString(config["domain"])
		stored["tunnel_token"] = asString(config["tunnel_token"])
		if err := c.vault.Set("comfyui_canvas", stored); err != nil {
			c.vaultConfigMu.Unlock()
			return nil, err
		}
		c.vaultConfigMu.Unlock()
		if action == "comfyui.canvas.save" {
			c.log("已保存 ComfyUI 原生画布固定域名与隧道配置", "ComfyUI", "info")
			return map[string]any{"ok": true}, nil
		}
		cfgCopy := deepCopyMap(config)
		return c.asyncOperation("开启 ComfyUI 原生画布", func() error {
			c.log("正在启动 ComfyUI 原生画布代理与隧道", "ComfyUI", "info")
			if _, err := c.remote(c.rootCtx, "POST", "comfyui/canvas/start", cfgCopy, "", 0); err != nil {
				return err
			}
			c.log("远端已受理画布启动请求，等待公网连通检查", "ComfyUI", "info")
			return c.RefreshRemote(c.rootCtx, "")
		}, nil, nil)

	case "comfyui.canvas.stop":
		return c.asyncOperation("关闭 ComfyUI 原生画布", func() error {
			c.log("正在关闭 ComfyUI 原生画布隧道", "ComfyUI", "info")
			if _, err := c.remote(c.rootCtx, "POST", "comfyui/canvas/stop", nil, "", 0); err != nil {
				return err
			}
			if err := c.RefreshRemote(c.rootCtx, ""); err != nil {
				return err
			}
			c.log("ComfyUI 原生画布已关闭", "ComfyUI", "info")
			return nil
		}, nil, nil)

	case "comfyui.canvas.url":
		return c.remote(ctx, "GET", "comfyui/canvas/url", nil, "", 0)

	case "comfyui.canvas.tunnel_token":
		c.vaultConfigMu.Lock()
		canvas := map[string]any{}
		if v, ok := c.vault.Get("comfyui_canvas"); ok {
			if m := asMap(v); m != nil {
				canvas = m
			}
		}
		tok := asString(canvas["tunnel_token"])
		c.vaultConfigMu.Unlock()
		return map[string]any{"token": tok}, nil

	case "comfyui.workflow.import":
		if c.comfy == nil {
			return nil, errors.New("ComfyValidator 未配置")
		}
		req, err := c.comfy.ValidateWorkflowImport(payload)
		if err != nil {
			return nil, err
		}
		builtinIDs := c.builtinWorkflowIDSet()
		if reqID := asString(req["id"]); reqID != "" && builtinIDs[reqID] {
			return nil, errors.New("不能覆盖内置工作流模板")
		}
		c.mu.Lock()
		rtState := asString(asMap(c.data["runtime"])["state"])
		c.mu.Unlock()
		if rtState == "ready" {
			rawItem, err := c.remote(ctx, "POST", "comfyui/workflows", req, "", 0)
			if err != nil {
				return nil, err
			}
			itemMap := asMap(rawItem)
			storedItem := deepCopyMap(itemMap)
			if validated, err := c.validateWorkflowTemplate(itemMap); err == nil && validated != nil {
				storedItem = validated
			}
			if id := asString(storedItem["id"]); id != "" && !builtinIDs[id] {
				ver, _ := asFloat(storedItem["updated_at"])
				c.mu.Lock()
				prevWF, hadPrevWF := c.customWorkflows[id]
				prevVer, hadPrevVer := c.remoteWorkflowVersions[id]
				c.customWorkflows[id] = deepCopyMap(storedItem)
				c.remoteWorkflowVersions[id] = ver
				c.mu.Unlock()
				if err := c.saveWorkflows(); err != nil {
					c.mu.Lock()
					if hadPrevWF {
						c.customWorkflows[id] = prevWF
					} else {
						delete(c.customWorkflows, id)
					}
					if hadPrevVer {
						c.remoteWorkflowVersions[id] = prevVer
					} else {
						delete(c.remoteWorkflowVersions, id)
					}
					c.mu.Unlock()
					return nil, err
				}
			}
			if err := c.RefreshRemote(ctx, ""); err != nil {
				return nil, err
			}
			label := asString(storedItem["name"])
			if label == "" {
				label = asString(storedItem["id"])
			}
			c.log("已导入 ComfyUI 工作流："+label, "ComfyUI", "info")
			return storedItem, nil
		}
		now := nowUnixFloat()
		wfID := asString(req["id"])
		if wfID == "" {
			wfID = "wf-" + generateTokenHex(6)
		}
		if builtinIDs[wfID] {
			return nil, errors.New("不能覆盖内置工作流模板")
		}
		item, err := c.validateWorkflowTemplate(map[string]any{
			"id":          wfID,
			"name":        asString(req["name"]),
			"description": asString(req["description"]),
			"source":      "custom",
			"created_at":  now,
			"updated_at":  now,
			"workflow":    req["workflow"],
		})
		if err != nil {
			return nil, err
		}
		c.mu.Lock()
		itemID := asString(item["id"])
		prevWF, hadPrevWF := c.customWorkflows[itemID]
		prevVer, hadPrevVer := c.remoteWorkflowVersions[itemID]
		c.customWorkflows[itemID] = deepCopyMap(item)
		delete(c.remoteWorkflowVersions, itemID)
		c.mu.Unlock()
		if err := c.saveWorkflows(); err != nil {
			c.mu.Lock()
			if hadPrevWF {
				c.customWorkflows[itemID] = prevWF
			} else {
				delete(c.customWorkflows, itemID)
			}
			if hadPrevVer {
				c.remoteWorkflowVersions[itemID] = prevVer
			} else {
				delete(c.remoteWorkflowVersions, itemID)
			}
			c.mu.Unlock()
			return nil, err
		}
		c.mu.Lock()
		var baseWorkflows []map[string]any
		if asString(asMap(c.data["runtime"])["state"]) != "stopped" {
			baseWorkflows = asMapSlice(c.data["workflows"])
		}
		merged := c.mergeWorkflowsLocked(baseWorkflows)
		c.mu.Unlock()
		c.Update(map[string]any{"workflows": merged})
		c.log("已离线保存 ComfyUI 工作流："+asString(item["name"]), "ComfyUI", "info")
		return item, nil

	case "comfyui.workflow.delete":
		wid := asString(payload["id"])
		if !reModelID.MatchString(wid) {
			return nil, errors.New("工作流 ID 不合法")
		}
		if c.builtinWorkflowIDSet()[wid] {
			return nil, errors.New("内置工作流模板不可删除")
		}
		c.mu.Lock()
		removedLocal, hadLocal := c.customWorkflows[wid]
		delete(c.customWorkflows, wid)
		prevVer, hadVer := c.remoteWorkflowVersions[wid]
		delete(c.remoteWorkflowVersions, wid)
		rtState := asString(asMap(c.data["runtime"])["state"])
		c.mu.Unlock()
		if err := c.saveWorkflows(); err != nil {
			c.mu.Lock()
			if hadLocal {
				c.customWorkflows[wid] = removedLocal
			}
			if hadVer {
				c.remoteWorkflowVersions[wid] = prevVer
			}
			c.mu.Unlock()
			return nil, err
		}
		if rtState == "ready" {
			if _, err := c.remote(ctx, "DELETE", "comfyui/workflows/"+wid, nil, "", 0); err != nil {
				if !(hadLocal && isNotFoundError(err)) {
					if hadLocal {
						c.mu.Lock()
						c.customWorkflows[wid] = removedLocal
						if hadVer {
							c.remoteWorkflowVersions[wid] = prevVer
						}
						c.mu.Unlock()
						_ = c.saveWorkflows()
					}
					return nil, err
				}
			}
			if err := c.RefreshRemote(ctx, ""); err != nil {
				return nil, err
			}
		}
		c.mu.Lock()
		var remaining []map[string]any
		if asString(asMap(c.data["runtime"])["state"]) != "stopped" {
			remaining = make([]map[string]any, 0)
			for _, w := range asMapSlice(c.data["workflows"]) {
				if asString(w["id"]) != wid {
					remaining = append(remaining, w)
				}
			}
		}
		merged := c.mergeWorkflowsLocked(remaining)
		c.mu.Unlock()
		c.Update(map[string]any{"workflows": merged})
		_ = c.clearWorkflowDraft(wid)
		c.log("已删除 ComfyUI 工作流："+wid, "ComfyUI", "info")
		return map[string]any{"ok": true}, nil

	case "comfyui.draft.get":
		return c.getWorkflowDraft(payload)

	case "comfyui.draft.save":
		return c.saveWorkflowDraft(payload)

	case "comfyui.draft.media.save":
		return c.saveWorkflowDraftMedia(payload)

	case "comfyui.draft.media.read":
		return c.readWorkflowDraftMedia(payload)

	case "comfyui.draft.media.delete":
		return c.deleteWorkflowDraftMedia(payload)

	case "comfyui.draft.clear":
		wfID, err := validateWorkflowDraftID(payload["workflow_id"])
		if err != nil {
			return nil, err
		}
		if err := c.clearWorkflowDraft(wfID); err != nil {
			return nil, err
		}
		return map[string]any{"ok": true}, nil

	case "comfyui.input.upload":
		ep := asTrimmedString(payload["_share_endpoint"])
		if ep != "" {
			if _, exists := c.vaultSessions()[ep]; !exists {
				return nil, errors.New("目标实例已释放")
			}
		}
		rawFname := asString(payload["filename"])
		rawData := asString(payload["data"])
		if uploadValidator, ok := c.comfy.(ComfyInputUploadValidator); ok {
			if err := uploadValidator.ValidateInputUpload(rawFname, rawData); err != nil {
				return nil, err
			}
		}
		fname := strings.TrimSpace(rawFname)
		display := fname
		if display == "" {
			display = "文件"
		}
		c.log("正在上传 ComfyUI 输入素材："+display, "ComfyUI", "info")
		res, err := c.remote(ctx, "POST", "comfyui/inputs", map[string]any{
			"filename": fname,
			"data":     rawData,
		}, ep, 300*time.Second)
		if err != nil {
			return nil, err
		}
		c.log("ComfyUI 输入素材上传完成："+display, "ComfyUI", "info")
		return res, nil

	case "comfyui.run":
		if c.comfy == nil {
			return nil, errors.New("ComfyValidator 未配置")
		}
		reqCopy := deepCopyMap(payload)
		if reqCopy == nil {
			reqCopy = map[string]any{}
		}
		authorization, hasAuthorization := reqCopy["_h3_authorization"]
		delete(reqCopy, "_h3_authorization")
		ep := asTrimmedString(reqCopy["_share_endpoint"])
		delete(reqCopy, "_share_endpoint")
		if ep != "" {
			if _, exists := c.vaultSessions()[ep]; !exists {
				return nil, errors.New("目标实例已释放")
			}
		}
		runMeta := asMap(reqCopy["_run_meta"])
		if colabOneDramaReservedFields(runMeta) {
			return nil, errors.New(colabOneDramaOwnerOnly)
		}
		delete(reqCopy, "_run_meta")
		explicitTok := ""
		if rawTok, hasTok := reqCopy["hf_token"]; hasTok {
			if rawTok == nil {
				return nil, errors.New("字段 hf_token 不能为空值")
			}
			tokStr, ok := rawTok.(string)
			if !ok {
				return nil, errors.New("hf_token 格式不合法")
			}
			cleaned, err := validateCleanHFToken(tokStr)
			if err != nil {
				return nil, err
			}
			if cleaned == "" {
				delete(reqCopy, "hf_token")
			} else {
				explicitTok = cleaned
				reqCopy["hf_token"] = cleaned
			}
		}
		if explicitTok == "" {
			if _, hasTok := reqCopy["hf_token"]; !hasTok && c.runtimeHasCapability(ep, "comfyui_hf_token") {
				if v, ok := c.vault.Get("hf"); ok {
					if s, ok := v.(string); ok {
						cleaned, err := validateCleanHFToken(s)
						if err != nil {
							return nil, err
						}
						if cleaned != "" {
							reqCopy["hf_token"] = cleaned
						}
					}
				}
			}
		}
		req, err := c.comfy.ValidateWorkflowRun(reqCopy)
		if err != nil {
			return nil, err
		}
		delivery, err := colabOneDramaRunDelivery(req)
		if err != nil {
			return nil, err
		}
		if (hasAuthorization && delivery != "h3_1080") || (delivery == "h3_1080" && colabOneDramaShared(payload)) {
			return nil, errors.New(colabOneDramaOwnerOnly)
		}
		if delivery != "" && !c.runtimeHasCapability(ep, colabOneDramaHDCapability) {
			return nil, errors.New(colabOneDramaHDUpgrade)
		}
		if asBool(req["auto_release_after_sync"]) {
			sessions := c.vaultSessions()
			if len(sessions) == 0 || (ep == "" && c.activeEndpointFrom(sessions) == "") {
				return nil, errors.New("请先启动远端 GPU 实例")
			}
			c.mu.Lock()
			rt := deepCopyMap(c.runtimeForEndpointLocked(ep))
			c.mu.Unlock()
			if asString(rt["state"]) != "ready" {
				return nil, errors.New("请先启动远端 GPU 实例")
			}
			if !asBool(asMap(rt["drive"])["connected"]) {
				return nil, errors.New("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载")
			}
			if caps := asAnySlice(rt["capabilities"]); len(caps) > 0 && !runtimeSupportsCapability(rt, "comfyui_workflow_auto_release") {
				return nil, errors.New(colabOneWorkflowAutoRelUpgrHint)
			}
		} else {
			delete(req, "auto_release_after_sync")
		}
		if asBool(req["skip_auto_release"]) {
			if !c.runtimeHasCapability(ep, "comfyui_share_guard") {
				delete(req, "skip_auto_release")
			}
		} else {
			delete(req, "skip_auto_release")
		}
		wfID := asString(req["workflow_id"])
		if c.builtinTemplateVideoBackend(wfID) == "longcat_avatar_native" && c.readyRuntimeLacksCapability(ep, "comfyui_longcat_native") {
			return nil, errors.New(colabOneLongCatNativeUpgradeHint)
		}
		if c.builtinTemplatePipelineKind(wfID) == "fashion_tryon" && c.readyRuntimeLacksCapability(ep, "comfyui_fashion_tryon") {
			return nil, errors.New(colabOneFashionTryonUpgradeHint)
		}
		if c.builtinTemplatePipelineKind(wfID) == "fashion_tryon" && requestUsesFashionPose3d(req) && c.readyRuntimeLacksCapability(ep, "comfyui_fashion_pose_3d") {
			return nil, errors.New(colabOneFashionPose3dUpgradeHint)
		}
		if c.builtinTemplatePipelineKind(wfID) == "fashion_tryon" && requestUsesFashionPoseStudio(req) && c.readyRuntimeLacksCapability(ep, "comfyui_fashion_pose_studio") {
			return nil, errors.New(colabOneFashionPoseStudioUpgradeHint)
		}
		if c.builtinTemplatePipelineKind(wfID) == "short_drama" && c.readyRuntimeLacksCapability(ep, "comfyui_short_drama_h3") {
			return nil, errors.New("当前远端尚不支持短剧片场，请先热更新远端服务")
		}
		if c.builtinTemplatePipelineKind(wfID) == "audio_extract" && c.readyRuntimeLacksCapability(ep, colabOneAudioExtractCapability) {
			return nil, errors.New(colabOneAudioExtractRemoteUpgradeHint)
		}
		if err := c.ensureRemoteWorkflow(ctx, wfID, ep); err != nil {
			return nil, err
		}
		wireReq := req
		if delivery == "h3_1080" {
			token, _ := authorization.(string)
			wireReq, ep, err = c.consumeDramaH3Grant(req, token)
			if err != nil {
				return nil, err
			}
		}
		c.log("请求运行 ComfyUI 工作流："+wfID, "ComfyUI", "info")
		runEP := ep
		if runEP == "" {
			runEP = c.activeEndpoint()
		}
		var res any
		if delivery == "h3_1080" {
			res, err = c.runDramaH3(ctx, wireReq, ep)
		} else {
			res, err = c.remote(ctx, "POST", "comfyui/run", req, ep, 0)
		}
		if err != nil {
			return nil, err
		}
		taskState := "running"
		if resMap := asMap(res); resMap != nil {
			if st := strings.TrimSpace(asString(resMap["state"])); st != "" {
				taskState = st
			}
			tid := strings.TrimSpace(asString(resMap["id"]))
			if tid == "" {
				if tm := asMap(resMap["task"]); tm != nil {
					tid = strings.TrimSpace(asString(tm["id"]))
				}
			}
			if tid != "" {
				c.recordTaskRunProvenance(tid, c.buildRunConfigFromComfyRun(wfID, req, runMeta))
				if runMeta != nil {
					if sid := strings.TrimSpace(asString(runMeta["_share_id"])); sid != "" {
						c.recordShareTaskOrigin(tid, sid, strings.TrimSpace(asString(runMeta["_share_label"])))
					}
				}
				kind := strings.TrimSpace(asString(resMap["kind"]))
				if kind == "" {
					kind = "comfyui_run"
				}
				seededSig := taskActivitySig{
					Kind:    kind,
					State:   taskState,
					Bucket:  -1,
					Message: asString(resMap["message"]),
				}
				curActiveEP := c.activeEndpoint()
				c.mu.Lock()
				if runEP == "" || curActiveEP == runEP {
					if _, exists := c.taskActivity[tid]; !exists {
						c.taskActivity[tid] = seededSig
					}
				} else if st, ok := c.instanceStates[runEP]; ok && st != nil {
					if st.TaskActivity == nil {
						st.TaskActivity = make(map[string]taskActivitySig)
					}
					if _, exists := st.TaskActivity[tid]; !exists {
						st.TaskActivity[tid] = seededSig
					}
					st.TaskActivitySeeded = true
				}
				c.mu.Unlock()
			}
		}
		if err := c.RefreshRemote(ctx, ep); err != nil {
			if taskState == "queued" {
				c.log("远端已将 ComfyUI 工作流加入等待队列，但刷新状态失败（将自动重试）："+errTypeName(err), "ComfyUI", "warning")
			} else {
				c.log("远端已受理 ComfyUI 工作流任务，但刷新状态失败（将自动重试）："+errTypeName(err), "ComfyUI", "warning")
			}
			return res, nil
		}
		if taskState == "queued" {
			c.log("远端已将 ComfyUI 工作流加入等待队列", "ComfyUI", "info")
		} else {
			c.log("远端已受理 ComfyUI 工作流任务", "ComfyUI", "info")
		}
		return res, nil

	case "comfyui.queue.clear":
		ep, rt, targetErr := c.shareCommandRuntime(payload)
		if targetErr != nil {
			return nil, targetErr
		}
		if asString(rt["state"]) != "ready" {
			return nil, errors.New("请先启动远端 GPU 实例")
		}
		if caps := asAnySlice(rt["capabilities"]); len(caps) > 0 && !runtimeSupportsCapability(rt, "comfyui_workflow_queue") {
			return nil, errors.New(colabOneWorkflowQueueUpgradeHint)
		}
		var reqBody any
		hasScopedIDs := false
		scopedCount := 0
		if rawIDs, hasIDs := payload["task_ids"]; hasIDs && rawIDs != nil {
			var strIDs []string
			switch v := rawIDs.(type) {
			case []string:
				strIDs = v
			case []any:
				strIDs = make([]string, 0, len(v))
				for _, item := range v {
					s, ok := item.(string)
					if !ok {
						return nil, errors.New("任务 ID 不合法")
					}
					strIDs = append(strIDs, s)
				}
			default:
				return nil, errors.New("任务 ID 列表格式不合法")
			}
			if len(strIDs) > 32 {
				return nil, errors.New("单次最多指定 32 个排队任务 ID")
			}
			seen := make(map[string]struct{}, len(strIDs))
			validatedIDs := make([]string, 0, len(strIDs))
			for _, raw := range strIDs {
				tid := strings.TrimSpace(raw)
				if !reHex32ID.MatchString(tid) {
					return nil, errors.New("任务 ID 不合法")
				}
				if _, dup := seen[tid]; dup {
					continue
				}
				seen[tid] = struct{}{}
				validatedIDs = append(validatedIDs, tid)
			}
			hasScopedIDs = true
			scopedCount = len(validatedIDs)
			// Always forward an explicit task_ids array (including empty []) so an
			// explicit empty whitelist is a safe remote no-op instead of clearing all.
			reqBody = map[string]any{"task_ids": validatedIDs}
		}
		res, err := c.remote(ctx, "POST", "comfyui/queue/clear", reqBody, ep, 30*time.Second)
		if err != nil {
			if isMissingRemoteRoute404(err) {
				return nil, errors.New(colabOneWorkflowQueueUpgradeHint)
			}
			return nil, err
		}
		if hasScopedIDs {
			if scopedCount > 0 {
				c.log("已清空指定 ComfyUI 排队任务", "ComfyUI", "info")
			}
		} else {
			c.log("已清空 ComfyUI 工作流等待队列", "ComfyUI", "info")
		}
		_ = c.RefreshRemote(ctx, ep)
		return res, nil

	case "comfyui.auto_release":
		enabled, ok := isStrictBool(payload["enabled"])
		if !ok {
			return nil, errors.New("自动释放开关参数不合法")
		}
		ep, rt, targetErr := c.shareCommandRuntime(payload)
		if targetErr != nil {
			return nil, targetErr
		}
		if asString(rt["state"]) != "ready" {
			return nil, errors.New("请先启动远端 GPU 实例")
		}
		if enabled && !asBool(asMap(rt["drive"])["connected"]) {
			return nil, errors.New("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载")
		}
		if caps := asAnySlice(rt["capabilities"]); len(caps) > 0 && !runtimeSupportsCapability(rt, "comfyui_workflow_auto_release") {
			return nil, errors.New(colabOneWorkflowAutoRelUpgrHint)
		}
		res, err := c.remote(ctx, "POST", "comfyui/auto-release", map[string]any{"enabled": enabled}, ep, 30*time.Second)
		if err != nil {
			if isMissingRemoteRoute404(err) {
				return nil, errors.New(colabOneWorkflowAutoRelUpgrHint)
			}
			errMsg := err.Error()
			if strings.Contains(errMsg, "Google 云盘连接已断开") ||
				strings.Contains(errMsg, "未检测到云盘凭据") ||
				strings.Contains(errMsg, "尚未连接 Google 云盘") {
				activeEP := c.activeEndpoint()
				c.mu.Lock()
				nextRT := deepCopyMap(c.runtimeForEndpointLocked(ep))
				if nextRT != nil {
					driveMap := deepCopyMap(asMap(nextRT["drive"]))
					if driveMap == nil {
						driveMap = map[string]any{}
					}
					driveMap["connected"] = false
					driveMap["mode"] = "disabled"
					nextRT["drive"] = driveMap
					if ep == "" || ep == activeEP {
						pendingLogs := c.updateLocked(map[string]any{"runtime": nextRT})
						c.mu.Unlock()
						c.flushActivityLogs(pendingLogs)
					} else if st := c.instanceStates[ep]; st != nil {
						st.Runtime = nextRT
						c.mu.Unlock()
					} else {
						c.mu.Unlock()
					}
				} else {
					c.mu.Unlock()
				}
			}
			return nil, err
		}
		if arMap := asMap(res); arMap != nil {
			sessions := c.vaultSessions()
			activeEP := c.activeEndpointFrom(sessions)
			c.mu.Lock()
			if ep == "" || ep == activeEP {
				if nextRT := deepCopyMap(asMap(c.data["runtime"])); nextRT != nil {
					comfyMap := deepCopyMap(asMap(nextRT["comfyui"]))
					if comfyMap == nil {
						comfyMap = map[string]any{}
					}
					comfyMap["auto_release"] = deepCopyMap(arMap)
					nextRT["comfyui"] = comfyMap
					pendingLogs := c.updateWithSessionsLocked(map[string]any{"runtime": nextRT}, sessions, activeEP)
					c.mu.Unlock()
					c.flushActivityLogs(pendingLogs)
				} else {
					c.mu.Unlock()
				}
			} else if st := c.instanceStates[ep]; st != nil && st.Runtime != nil {
				nextRT := deepCopyMap(st.Runtime)
				comfyMap := deepCopyMap(asMap(nextRT["comfyui"]))
				if comfyMap == nil {
					comfyMap = map[string]any{}
				}
				comfyMap["auto_release"] = deepCopyMap(arMap)
				nextRT["comfyui"] = comfyMap
				st.Runtime = nextRT
				c.mu.Unlock()
			} else {
				c.mu.Unlock()
			}
		}
		if enabled {
			c.log("已开启工作流完成后自动同步云盘并释放实例", "云盘", "info")
		} else {
			c.log("已关闭工作流完成后自动同步释放", "云盘", "info")
		}
		_ = c.RefreshRemote(ctx, ep)
		return res, nil

	case "comfyui.one_shot.stage_media_chunk":
		return c.handleOneShotStageMediaChunk(payload)

	case "comfyui.one_shot.start":
		return c.handleOneShotStart(ctx, payload)

	case "comfyui.one_shot.set_auto_release":
		return c.handleOneShotSetAutoRelease(ctx, payload)

	case "comfyui.one_shot.cancel":
		return c.handleOneShotCancel(payload)

	case "comfyui.outputs.drive.sync":
		return c.SyncDriveOutputs(ctx)

	case "comfyui.tts.preview":
		ep := asTrimmedString(payload["_share_endpoint"])
		if ep != "" {
			if _, exists := c.vaultSessions()[ep]; !exists {
				return nil, errors.New("目标实例已释放")
			}
		}
		if c.runtimeExplicitlyLacksCapability(ep, "comfyui_tts_preview") {
			return nil, errors.New(colabOneTtsPreviewUpgradeHint)
		}
		reqCopy := deepCopyMap(payload)
		if reqCopy == nil {
			reqCopy = map[string]any{}
		}
		delete(reqCopy, "_share_endpoint")
		skipLocalCache := asBool(reqCopy["skip_local_cache"])
		delete(reqCopy, "skip_local_cache")
		explicitTok := ""
		if rawTok, hasTok := reqCopy["hf_token"]; hasTok {
			if rawTok == nil {
				return nil, errors.New("字段 hf_token 不能为空值")
			}
			tokStr, ok := rawTok.(string)
			if !ok {
				return nil, errors.New("hf_token 格式不合法")
			}
			cleaned, err := validateCleanHFToken(tokStr)
			if err != nil {
				return nil, err
			}
			if cleaned == "" {
				delete(reqCopy, "hf_token")
			} else {
				explicitTok = cleaned
				reqCopy["hf_token"] = cleaned
			}
		}
		if explicitTok == "" {
			if _, hasTok := reqCopy["hf_token"]; !hasTok && (c.runtimeHasCapability(ep, "comfyui_hf_token") || c.runtimeHasCapability(ep, "comfyui_tts_preview")) {
				if v, ok := c.vault.Get("hf"); ok {
					if s, ok := v.(string); ok {
						cleaned, err := validateCleanHFToken(s)
						if err != nil {
							return nil, err
						}
						if cleaned != "" {
							reqCopy["hf_token"] = cleaned
						}
					}
				}
			}
		}
		var req map[string]any
		var err error
		if previewValidator, ok := c.comfy.(ComfyTtsPreviewValidator); ok {
			req, err = previewValidator.ValidateTtsPreviewRequest(reqCopy)
		} else {
			req, err = comfyui.ValidateTtsPreviewRequest(reqCopy)
		}
		if err != nil {
			return nil, err
		}
		engineID := asString(req["engine_id"])
		c.log("请求合成 TTS 音色试听："+engineID, "ComfyUI", "info")
		res, err := c.remote(ctx, "POST", "comfyui/tts-preview", req, ep, 120*time.Second)
		if err != nil {
			if !c.runtimeHasCapability(ep, "comfyui_tts_preview") && isMissingRemoteRoute404(err) {
				return nil, errors.New(colabOneTtsPreviewUpgradeHint)
			}
			return nil, err
		}
		resMap := asMap(res)
		if asBool(resMap["cached"]) {
			if !skipLocalCache {
				if rawB64 := asString(resMap["data"]); rawB64 != "" {
					if decoded, decErr := base64.StdEncoding.DecodeString(rawB64); decErr == nil && len(decoded) > 0 {
						c.saveLocalTtsPreview(req, resMap, decoded)
					}
				} else {
					// Metadata-only cached hit (>512 KiB): remember req context so the subsequent
					// comfyui.tts.preview.asset fetch knows whether ref_audio/emotion_ref was used.
					c.rememberPendingTtsPreviewReq(asString(resMap["preview_id"]), req)
				}
			}
		} else {
			if !skipLocalCache {
				c.rememberPendingTtsPreviewReq(asString(resMap["preview_id"]), req)
			}
			if err := c.RefreshRemote(ctx, ep); err != nil {
				c.log("远端已受理 TTS 音色试听任务，但刷新状态失败（将自动重试）："+errTypeName(err), "ComfyUI", "warning")
				return res, nil
			}
			c.log("远端已受理 TTS 音色试听任务", "ComfyUI", "info")
		}
		return res, nil

	case "comfyui.tts.preview.cache.lookup":
		engineID := strings.TrimSpace(asString(payload["engine_id"]))
		if engineID == "" {
			return map[string]any{"items": []map[string]any{}}, nil
		}
		rawItems := asAnySlice(payload["items"])
		cleanItems := make([]map[string]any, 0, len(rawItems))
		for _, raw := range rawItems {
			if len(cleanItems) >= 24 {
				break
			}
			if m := asMap(raw); m != nil {
				cleanItems = append(cleanItems, m)
			}
		}
		return map[string]any{
			"engine_id": engineID,
			"items":     c.lookupLocalTtsPreviewBatch(engineID, cleanItems),
		}, nil

	case "comfyui.tts.preview.cache.read":
		return c.readLocalTtsPreview(payload)

	case "comfyui.tts.preview.prefetch":
		engineID := strings.TrimSpace(asString(payload["engine_id"]))
		if engineID == "" {
			return nil, errors.New("TTS 引擎 ID 不合法")
		}
		rawItems := asAnySlice(payload["items"])
		if len(rawItems) == 0 {
			return map[string]any{
				"active":      false,
				"state":       "idle",
				"engine_id":   engineID,
				"total":       0,
				"completed":   0,
				"failed":      0,
				"ready_items": []map[string]any{},
			}, nil
		}
		cleanItems := make([]map[string]any, 0, len(rawItems))
		for _, raw := range rawItems {
			if len(cleanItems) >= 24 {
				break
			}
			m := asMap(raw)
			if m == nil {
				continue
			}
			vp := strings.TrimSpace(asString(m["voice_preset"]))
			if vp == "" || strings.EqualFold(vp, "custom") {
				continue
			}
			cleanItems = append(cleanItems, map[string]any{
				"voice_preset":   vp,
				"preview_text":   strings.TrimSpace(asString(m["preview_text"])),
				"voice_prompt":   strings.TrimSpace(asString(m["voice_prompt"])),
				"emotion_prompt": strings.TrimSpace(asString(m["emotion_prompt"])),
			})
		}
		if len(cleanItems) == 0 {
			return map[string]any{
				"active":      false,
				"state":       "idle",
				"engine_id":   engineID,
				"total":       0,
				"completed":   0,
				"failed":      0,
				"ready_items": []map[string]any{},
			}, nil
		}

		localStatuses := c.lookupLocalTtsPreviewBatch(engineID, cleanItems)
		localReady := make([]map[string]any, 0)
		remotePending := make([]map[string]any, 0, len(cleanItems))
		for idx, st := range localStatuses {
			if asBool(st["cached"]) {
				localReady = append(localReady, map[string]any{
					"voice_preset": asString(st["voice_preset"]),
					"preview_id":   asString(st["preview_id"]),
					"local_cached": true,
				})
			} else if idx < len(cleanItems) {
				remotePending = append(remotePending, cleanItems[idx])
			}
		}
		if len(remotePending) == 0 {
			return map[string]any{
				"active":      false,
				"state":       "completed",
				"engine_id":   engineID,
				"total":       len(cleanItems),
				"completed":   len(localReady),
				"failed":      0,
				"ready_items": localReady,
			}, nil
		}
		if c.remoteExplicitlyLacksCapability("comfyui_tts_preview") {
			return map[string]any{
				"active":      false,
				"state":       "unsupported",
				"engine_id":   engineID,
				"total":       len(cleanItems),
				"completed":   len(localReady),
				"failed":      0,
				"ready_items": localReady,
			}, nil
		}

		reqBody := map[string]any{
			"engine_id": engineID,
			"items":     remotePending,
		}
		if c.hasRemoteCapability("comfyui_hf_token") || c.hasRemoteCapability("comfyui_tts_preview") {
			if v, ok := c.vault.Get("hf"); ok {
				if s, ok := v.(string); ok {
					if cleaned, tokErr := validateCleanHFToken(s); tokErr == nil && cleaned != "" {
						reqBody["hf_token"] = cleaned
					}
				}
			}
		}
		c.rememberPendingTtsPrefetchContext(engineID, remotePending)
		res, err := c.remote(ctx, "POST", "comfyui/tts-preview/prefetch", reqBody, "", 30*time.Second)
		if err != nil {
			if isMissingRemoteRoute404(err) {
				return map[string]any{
					"active":      false,
					"state":       "unsupported",
					"engine_id":   engineID,
					"total":       len(cleanItems),
					"completed":   len(localReady),
					"failed":      0,
					"ready_items": localReady,
				}, nil
			}
			return nil, err
		}
		_ = c.RefreshRemote(ctx, "")
		return res, nil

	case "comfyui.tts.preview.prefetch.cancel":
		res, err := c.remote(ctx, "POST", "comfyui/tts-preview/prefetch/cancel", nil, "", 15*time.Second)
		if err != nil {
			if isMissingRemoteRoute404(err) {
				return map[string]any{"active": false, "state": "cancelled"}, nil
			}
			return map[string]any{"active": false, "state": "cancelled"}, nil
		}
		_ = c.RefreshRemote(ctx, "")
		return res, nil

	case "comfyui.tts.preview.asset":
		ep := asTrimmedString(payload["_share_endpoint"])
		if ep != "" {
			if _, exists := c.vaultSessions()[ep]; !exists {
				return nil, errors.New("目标实例已释放")
			}
		}
		previewID := asString(payload["preview_id"])
		if previewID == "" {
			previewID = asString(payload["id"])
		}
		if !reHex32ID.MatchString(previewID) {
			return nil, errors.New("试听音频编号不合法")
		}
		if c.runtimeExplicitlyLacksCapability(ep, "comfyui_tts_preview") {
			return nil, errors.New(colabOneTtsPreviewUpgradeHint)
		}
		var buf bytes.Buffer
		var resultMeta map[string]any
		expectedSize := 0
		expectedSHA := ""
		offset := 0
		completed := false
		for iter := 0; iter < colabOneMaxTtsPreviewChunks; iter++ {
			reqOffset := offset
			chunkPath := fmt.Sprintf("comfyui/tts-previews/%s?offset=%d&length=%d", previewID, reqOffset, colabOneTtsPreviewChunkBytes)
			rawChunk, err := c.remote(ctx, "GET", chunkPath, nil, ep, 60*time.Second)
			if err != nil {
				if iter == 0 && !c.runtimeHasCapability(ep, "comfyui_tts_preview") && isMissingRemoteRoute404(err) {
					return nil, errors.New(colabOneTtsPreviewUpgradeHint)
				}
				return nil, err
			}
			chunkMap := asMap(rawChunk)
			if chunkMap == nil {
				return nil, errors.New("试听音频响应格式不合法")
			}
			if resultMeta == nil {
				resultMeta = deepCopyMap(chunkMap)
				if rawSize, hasSize := chunkMap["size"]; hasSize {
					if totalSize, ok := asInt(rawSize); ok {
						if totalSize < 0 {
							return nil, errors.New("试听音频传输不完整，请重试")
						}
						if totalSize > colabOneMaxTtsPreviewBytes {
							return nil, errors.New("试听音频体积超过 16 MiB 上限")
						}
						expectedSize = totalSize
					}
				}
				if rawSHA, hasSHA := chunkMap["sha256"]; hasSHA {
					expectedSHA = strings.ToLower(strings.TrimSpace(asString(rawSHA)))
				}
			} else {
				if rawSize, hasSize := chunkMap["size"]; hasSize && expectedSize > 0 {
					if sz, ok := asInt(rawSize); !ok || sz != expectedSize {
						return nil, errors.New("试听音频缓存已变更，请重试")
					}
				}
				if rawSHA, hasSHA := chunkMap["sha256"]; hasSHA && expectedSHA != "" {
					if strings.ToLower(strings.TrimSpace(asString(rawSHA))) != expectedSHA {
						return nil, errors.New("试听音频缓存已变更，请重试")
					}
				}
			}
			if rawOff, hasOff := chunkMap["offset"]; hasOff {
				if gotOff, ok := asInt(rawOff); !ok || gotOff != reqOffset {
					return nil, errors.New("试听音频传输不完整，请重试")
				}
			}
			rawB64 := asString(chunkMap["data"])
			var decoded []byte
			if rawB64 != "" {
				var decErr error
				decoded, decErr = base64.StdEncoding.DecodeString(rawB64)
				if decErr != nil {
					return nil, errors.New("试听音频数据解码失败")
				}
			}
			chunkSize := len(decoded)
			if rawCS, hasCS := chunkMap["chunk_size"]; hasCS {
				cs, ok := asInt(rawCS)
				if !ok || cs != len(decoded) {
					return nil, errors.New("试听音频传输不完整，请重试")
				}
				chunkSize = cs
			}
			if buf.Len()+len(decoded) > colabOneMaxTtsPreviewBytes {
				return nil, errors.New("试听音频体积超过 16 MiB 上限")
			}
			if len(decoded) > 0 {
				buf.Write(decoded)
				offset += len(decoded)
			}
			hasMore := asBool(chunkMap["has_more"])
			if !hasMore || (expectedSize > 0 && buf.Len() >= expectedSize) {
				completed = true
				break
			}
			if chunkSize <= 0 || len(decoded) == 0 {
				if buf.Len() == 0 {
					return nil, errors.New("试听音频数据为空")
				}
				return nil, errors.New("试听音频传输不完整，请重试")
			}
		}
		if !completed {
			return nil, errors.New("试听音频分片读取次数超出上限")
		}
		if buf.Len() == 0 {
			return nil, errors.New("试听音频数据为空")
		}
		if expectedSize > 0 && buf.Len() != expectedSize {
			return nil, errors.New("试听音频传输不完整，请重试")
		}
		if expectedSHA != "" {
			sum := sha256.Sum256(buf.Bytes())
			actualSHA := hex.EncodeToString(sum[:])
			if actualSHA != expectedSHA {
				return nil, errors.New("试听音频数据校验失败，请重试")
			}
		}
		out := make(map[string]any, len(resultMeta)+1)
		for _, k := range []string{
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
		} {
			if val, ok := resultMeta[k]; ok {
				out[k] = val
			}
		}
		for k, val := range resultMeta {
			if k == "data" || k == "offset" || k == "chunk_size" || k == "has_more" {
				continue
			}
			if _, exists := out[k]; !exists {
				out[k] = val
			}
		}
		if !asBool(payload["skip_local_cache"]) {
			pendingReq := c.consumePendingTtsPreviewReq(previewID)
			c.saveLocalTtsPreview(pendingReq, out, buf.Bytes())
		}
		out["data"] = base64.StdEncoding.EncodeToString(buf.Bytes())
		out["size"] = buf.Len()
		return out, nil

	case "comfyui.output.asset", "comfyui.output.delete", "comfyui.output.export_drive":
		identity := asString(payload["id"])
		if !reHex32ID.MatchString(identity) {
			return nil, errors.New("产物编号不合法")
		}
		if c.hasLocalAPIOutput(identity) {
			return c.handleLocalAPIOutputCommand(ctx, action, identity, payload)
		}
		reqEP := asTrimmedString(payload["_share_endpoint"])
		if reqEP != "" {
			if _, exists := c.vaultSessions()[reqEP]; !exists {
				reqEP = ""
			}
		}
		if action == "comfyui.output.export_drive" {
			sessions := c.vaultSessions()
			if len(sessions) == 0 {
				return nil, errors.New("请先启动远端 GPU 实例")
			}
			targetEP := reqEP
			c.mu.Lock()
			var rt map[string]any
			if targetEP != "" {
				rt = deepCopyMap(c.runtimeForEndpointLocked(targetEP))
			} else {
				rt = deepCopyMap(asMap(c.data["runtime"]))
				if asString(rt["state"]) != "ready" {
					if foundEP, foundRT, _ := c.findLiveOutputEndpointLocked(sessions, identity, false); foundEP != "" {
						targetEP = foundEP
						rt = deepCopyMap(foundRT)
					}
				} else {
					foundOnActive := false
					for _, rawItem := range asAnySlice(c.data["comfy_outputs"]) {
						if strings.EqualFold(asString(asMap(rawItem)["id"]), identity) {
							foundOnActive = true
							break
						}
					}
					if !foundOnActive {
						if foundEP, foundRT, _ := c.findLiveOutputEndpointLocked(sessions, identity, false); foundEP != "" {
							targetEP = foundEP
							rt = deepCopyMap(foundRT)
						}
					}
				}
			}
			c.mu.Unlock()
			if asString(rt["state"]) != "ready" {
				return nil, errors.New("请先启动远端 GPU 实例")
			}
			driveMap := asMap(rt["drive"])
			if !asBool(driveMap["connected"]) {
				return nil, errors.New("当前实例尚未连接 Google 云盘，请先完成云盘授权与挂载")
			}
			if caps := asAnySlice(rt["capabilities"]); len(caps) > 0 && !runtimeSupportsCapability(rt, "comfyui_drive_export") {
				return nil, errors.New("当前远端服务版本暂不支持作品直传 Google 云盘，请先点击顶部「立即热更新」升级远端服务后再试")
			}
			baseDriveFolder := strings.TrimSpace(asString(driveMap["remote_folder"]))
			if baseDriveFolder == "" {
				if strings.TrimSpace(asString(driveMap["mode"])) == "colab_drivefs" {
					baseDriveFolder = colabOneDriveFSFolderName
				} else {
					baseDriveFolder = colabOneDriveFolderName
				}
			}
			c.log(fmt.Sprintf("正在将 ComfyUI 作品直传导出至 Google 云盘 (%s/outputs)", baseDriveFolder), "云盘", "info")
			res, err := c.remote(ctx, "POST", "comfyui/outputs/"+identity+"/export-drive", nil, targetEP, 240*time.Second)
			if err != nil {
				if isNotFoundError(err) && !strings.Contains(err.Error(), "资源不存在") {
					return nil, errors.New("当前远端服务版本暂不支持作品直传 Google 云盘，请先点击顶部「立即热更新」升级远端服务后再试")
				}
				errMsg := err.Error()
				if strings.Contains(errMsg, "Google 云盘连接已断开") ||
					strings.Contains(errMsg, "未检测到云盘凭据") ||
					strings.Contains(errMsg, "尚未连接 Google 云盘") {
					activeEP := c.activeEndpoint()
					c.mu.Lock()
					nextRT := deepCopyMap(c.runtimeForEndpointLocked(targetEP))
					if nextRT != nil {
						driveMap := deepCopyMap(asMap(nextRT["drive"]))
						if driveMap == nil {
							driveMap = map[string]any{}
						}
						driveMap["connected"] = false
						driveMap["mode"] = "disabled"
						nextRT["drive"] = driveMap
						if targetEP == "" || targetEP == activeEP {
							pendingLogs := c.updateLocked(map[string]any{"runtime": nextRT})
							c.mu.Unlock()
							c.flushActivityLogs(pendingLogs)
						} else if st := c.instanceStates[targetEP]; st != nil {
							st.Runtime = nextRT
							c.mu.Unlock()
						} else {
							c.mu.Unlock()
						}
					} else {
						c.mu.Unlock()
					}
				}
				return nil, err
			}
			resMap := asMap(res)
			c.recordExportedDriveOutput(identity, resMap)
			if sanitizeDriveFileID(asString(resMap["drive_file_id"])) == "" {
				c.triggerBackgroundDriveOutputsSync()
			}
			remoteFolder := asString(resMap["remote_folder"])
			if remoteFolder == "" {
				remoteFolder = baseDriveFolder + "/outputs"
			}
			exportedName := asString(resMap["filename"])
			if exportedName != "" {
				c.log(fmt.Sprintf("已将作品导出至 Google 云盘：My Drive / %s / %s", remoteFolder, exportedName), "云盘", "info")
			} else {
				c.log("已将作品导出至 Google 云盘 ("+remoteFolder+")", "云盘", "info")
			}
			return res, nil
		}
		cleanID := strings.ToLower(strings.TrimSpace(identity))
		runtimeOnly := asBool(payload["runtime_only"])
		resolveOutputEndpoint := func() (targetEP string, gpuReady bool, liveRec *ColabOneDriveOutputRecord, rtDrive map[string]any) {
			sessions := c.vaultSessions()
			c.mu.Lock()
			defer c.mu.Unlock()
			if reqEP != "" {
				rt, outs := c.runtimeAndOutputsForEndpointLocked(reqEP)
				targetEP = reqEP
				gpuReady = asString(rt["state"]) == "ready"
				rtDrive = deepCopyMap(asMap(rt["drive"]))
				if gpuReady {
					for _, rawItem := range outs {
						m := asMap(rawItem)
						if runtimeOnly && strings.EqualFold(strings.TrimSpace(asString(m["storage"])), "drive") {
							continue
						}
						if strings.EqualFold(asString(m["id"]), cleanID) {
							liveRec = driveOutputRecordFromMap(m)
							break
						}
					}
				}
				return
			}
			activeRT := asMap(c.data["runtime"])
			if asString(activeRT["state"]) == "ready" {
				gpuReady = true
				rtDrive = deepCopyMap(asMap(activeRT["drive"]))
				for _, rawItem := range asAnySlice(c.data["comfy_outputs"]) {
					m := asMap(rawItem)
					if runtimeOnly && strings.EqualFold(strings.TrimSpace(asString(m["storage"])), "drive") {
						continue
					}
					if strings.EqualFold(asString(m["id"]), cleanID) {
						liveRec = driveOutputRecordFromMap(m)
						break
					}
				}
			}
			if liveRec == nil {
				if foundEP, foundRT, foundRec := c.findLiveOutputEndpointLocked(sessions, cleanID, runtimeOnly); foundEP != "" {
					targetEP = foundEP
					gpuReady = true
					liveRec = foundRec
					rtDrive = deepCopyMap(asMap(foundRT["drive"]))
				}
			}
			return
		}
		targetEP, gpuReady, liveRec, rtDrive := resolveOutputEndpoint()
		if action == "comfyui.output.delete" {
			if runtimeOnly {
				if !gpuReady {
					return nil, errors.New("当前算力服务暂未就绪，暂不可访问该作品文件")
				}
				c.log("正在删除远端 ComfyUI 作品文件", "ComfyUI", "info")
				res, err := c.remote(ctx, "DELETE", "comfyui/outputs/"+identity+"?runtime_only=1", nil, targetEP, 0)
				if err != nil {
					return nil, err
				}
				c.evictLocalOutputCache(identity)
				c.pruneOutputFromSnapshot(identity)
				if !c.hasExportedDriveOutput(identity) {
					c.removeDriveOutputRecord(identity)
				}
				if err := c.RefreshRemote(ctx, targetEP); err != nil {
					return nil, err
				}
				c.log("已删除远端 ComfyUI 作品文件", "ComfyUI", "info")
				return res, nil
			}
			if gpuReady && (liveRec != nil || !c.hasDriveOutputRecord(identity)) {
				c.log("正在删除远端 ComfyUI 作品文件", "ComfyUI", "info")
				res, err := c.remote(ctx, "DELETE", "comfyui/outputs/"+identity, nil, targetEP, 0)
				if err != nil {
					if isNotFoundError(err) && c.hasDriveOutputRecord(identity) {
						offRes, offErr := c.deleteDriveOutputOffline(ctx, identity)
						if offErr != nil {
							return nil, offErr
						}
						c.evictLocalOutputCache(identity)
						if !asBool(offRes["manual_cloud_cleanup"]) {
							c.log("已删除 Google 云盘作品记录", "云盘", "info")
						}
						return offRes, nil
					}
					return nil, err
				}
				c.evictLocalOutputCache(identity)
				c.pruneOutputFromSnapshot(identity)
				keepExportedRecord := false
				manualCloudCleanupReason := ""
				if rec := c.driveOutputRecordCopy(identity); rec != nil {
					exportFileID := sanitizeDriveFileID(rec.DriveFileID)
					wsFileID := sanitizeDriveFileID(rec.DriveWorkspaceFileID)
					wsMetaID := sanitizeDriveFileID(rec.DriveWorkspaceMetaID)
					remoteDriveDisconnected := rtDrive != nil && !asBool(rtDrive["connected"])
					needsSyncForExport := exportFileID == "" && rec.DriveExported && rec.DriveMode != "colab_drivefs"
					needsSyncForWorkspace := remoteDriveDisconnected && rec.DriveSynced && rec.DriveMode != "colab_drivefs" && (wsFileID == "" || wsMetaID == "")
					if needsSyncForExport || needsSyncForWorkspace {
						if canDirectRead, _ := c.driveDirectReadReady(); canDirectRead {
							if syncRes, syncErr := c.SyncDriveOutputs(ctx); syncErr == nil && asBool(syncRes["synced"]) {
								if refreshed := c.driveOutputRecordCopy(identity); refreshed != nil {
									if exportFileID == "" {
										exportFileID = sanitizeDriveFileID(refreshed.DriveFileID)
									}
									if wsFileID == "" {
										wsFileID = sanitizeDriveFileID(refreshed.DriveWorkspaceFileID)
									}
									if wsMetaID == "" {
										wsMetaID = sanitizeDriveFileID(refreshed.DriveWorkspaceMetaID)
									}
								}
							}
						}
					}
					// If the remote VM is explicitly not attached to Drive, also trash any
					// workspace mirror file + meta JSON directly via Drive API so the deleted
					// output does not resurrect on the next Drive sync.
					wsCleanupFailed := false
					if remoteDriveDisconnected {
						var wsIDs []string
						if wsFileID != "" && wsFileID != exportFileID {
							wsIDs = append(wsIDs, wsFileID)
						}
						if wsMetaID != "" && wsMetaID != exportFileID && wsMetaID != wsFileID {
							wsIDs = append(wsIDs, wsMetaID)
						}
						if len(wsIDs) > 0 {
							wsTrashed, wsErr := c.trashDriveFileIDs(ctx, wsIDs...)
							if wsErr != nil {
								if isPermanentDrivePermissionErr(wsErr) {
									if manualCloudCleanupReason == "" {
										manualCloudCleanupReason = "drive_api_unavailable"
										if rec.DriveMode == "colab_drivefs" {
											manualCloudCleanupReason = "colab_drivefs"
										}
									}
								} else {
									wsCleanupFailed = true
									keepExportedRecord = true
									c.log("已删除远端作品，但清理 Google 云盘工作区副本失败（已保留云盘记录）："+SafeMessage(wsErr.Error()), "云盘", "warning")
								}
							} else if !wsTrashed {
								if manualCloudCleanupReason == "" {
									manualCloudCleanupReason = "drive_api_unavailable"
									if rec.DriveMode == "colab_drivefs" {
										manualCloudCleanupReason = "colab_drivefs"
									}
								}
							}
						} else if rec.DriveSynced && !rec.DriveExported {
							if rec.DriveMode == "colab_drivefs" {
								manualCloudCleanupReason = "colab_drivefs"
							} else if canDirectRead, _ := c.driveDirectReadReady(); !canDirectRead {
								manualCloudCleanupReason = "drive_api_unavailable"
							} else {
								manualCloudCleanupReason = "remote_file_unconfirmed"
							}
						}
					}
					if exportFileID != "" {
						trashed, trashErr := c.trashDriveFileIDs(ctx, exportFileID)
						if trashErr != nil {
							if isPermanentDrivePermissionErr(trashErr) {
								manualCloudCleanupReason = "drive_api_unavailable"
								if rec.DriveMode == "colab_drivefs" {
									manualCloudCleanupReason = "colab_drivefs"
								}
							} else {
								keepExportedRecord = true
								c.log("已删除远端作品，但清理 Google 云盘导出副本失败（已保留云盘记录）："+SafeMessage(trashErr.Error()), "云盘", "warning")
							}
						} else if !trashed {
							manualCloudCleanupReason = "drive_api_unavailable"
							if rec.DriveMode == "colab_drivefs" {
								manualCloudCleanupReason = "colab_drivefs"
							}
						}
					} else if rec.DriveExported {
						if rec.DriveMode == "colab_drivefs" {
							manualCloudCleanupReason = "colab_drivefs"
						} else if canDirectRead, _ := c.driveDirectReadReady(); !canDirectRead {
							manualCloudCleanupReason = "drive_api_unavailable"
						} else {
							manualCloudCleanupReason = "remote_file_unconfirmed"
						}
					}
					if !keepExportedRecord {
						c.deleteDriveOutputRecordPersistently(identity, liveRec)
					} else if !wsCleanupFailed {
						c.clearDriveOutputWorkspaceLinks(identity)
					}
				} else {
					c.deleteDriveOutputRecordPersistently(identity, liveRec)
				}
				if err := c.RefreshRemote(ctx, targetEP); err != nil {
					return nil, err
				}
				if manualCloudCleanupReason != "" {
					msg := colabOneManualCloudDeleteWarning(manualCloudCleanupReason)
					c.log(msg, "云盘", "warning")
					outRes := deepCopyMap(asMap(res))
					if outRes == nil {
						outRes = map[string]any{"ok": true}
					}
					outRes["manual_cloud_cleanup"] = true
					outRes["warning_reason"] = manualCloudCleanupReason
					outRes["warning"] = msg
					return outRes, nil
				}
				c.log("已删除远端 ComfyUI 作品文件", "ComfyUI", "info")
				return res, nil
			}
			c.log("正在删除 Google 云盘作品记录", "云盘", "info")
			res, err := c.deleteDriveOutputOffline(ctx, identity)
			if err != nil {
				return nil, err
			}
			c.evictLocalOutputCache(identity)
			if !asBool(res["manual_cloud_cleanup"]) {
				c.log("已删除 Google 云盘作品记录", "云盘", "info")
			}
			return res, nil
		}
		offset := 0
		if rawOffset, exists := payload["offset"]; exists {
			if _, isBool := isStrictBool(rawOffset); isBool {
				return nil, errors.New("读取范围不合法")
			}
			parsed, ok := asInt(rawOffset)
			if !ok {
				return nil, errors.New("读取范围不合法")
			}
			offset = parsed
		}
		if offset < 0 || offset > colabOneMaxOutputAssetOffset {
			return nil, errors.New("读取范围不合法")
		}
		var driveRec *ColabOneDriveOutputRecord
		if !runtimeOnly {
			c.mu.Lock()
			if acctKey := c.currentDriveAccountKeyLocked(); acctKey != "" && c.driveOutputs != nil {
				if bucket := c.driveOutputs[acctKey]; bucket != nil {
					driveRec = bucket[cleanID].clone()
				}
			}
			c.mu.Unlock()
		}
		if runtimeOnly {
			if !gpuReady {
				return nil, errors.New("当前算力服务暂未就绪，暂不可访问该作品文件")
			}
			if liveRec != nil {
				if cached, ok := c.readLocalOutputCacheChunk(cleanID, offset, liveRec, "runtime"); ok {
					return cached, nil
				}
			}
			return c.remote(ctx, "GET", fmt.Sprintf("comfyui/outputs/%s/asset?offset=%d", identity, offset), nil, targetEP, 0)
		}
		if gpuReady && (liveRec != nil || driveRec == nil) {
			if liveRec != nil {
				if cached, ok := c.readLocalOutputCacheChunk(cleanID, offset, liveRec, "runtime"); ok {
					return cached, nil
				}
			}
			res, err := c.remote(ctx, "GET", fmt.Sprintf("comfyui/outputs/%s/asset?offset=%d", identity, offset), nil, targetEP, 0)
			if err != nil && isNotFoundError(err) && c.hasDriveOutputRecord(identity) {
				return c.readDriveOutputAssetChunk(ctx, identity, offset)
			}
			return res, err
		}
		if driveRec != nil {
			canDirectRead, _ := c.driveDirectReadReady()
			if canDirectRead && driveRec.preferredDriveFileID() != "" {
				if cached, ok := c.readLocalOutputCacheChunk(cleanID, offset, driveRec, "drive"); ok {
					return cached, nil
				}
			}
		}
		return c.readDriveOutputAssetChunk(ctx, identity, offset)

	case "comfyui.live.status":
		return c.handleLiveStatus(ctx)

	case "comfyui.live.vram_check":
		return c.handleLiveVRAMCheck(ctx, payload)

	case "comfyui.live.start":
		return c.handleLiveStart(ctx, payload)

	case "comfyui.live.stop":
		return c.handleLiveStop(ctx)

	case "comfyui.live.session_token":
		return c.handleLiveSessionToken(ctx)

	case "comfyui.live.companion.ticket":
		return c.handleLiveCompanionTicket(ctx)

	case "comfyui.live.companion.disconnect":
		return c.handleLiveCompanionDisconnect(ctx)

	case "comfyui.live.llm.get":
		return c.handleLiveLLMGet()

	case "comfyui.live.llm.save":
		return c.handleLiveLLMSave(payload)

	case "comfyui.live.llm.clear":
		return c.handleLiveLLMClear()

	case "comfyui.live.llm.test":
		return c.handleLiveLLMTest(ctx, payload)

	case "comfyui.live.avatars.list":
		return c.handleLiveAvatarsList(ctx)

	case "comfyui.live.avatars.save":
		return c.handleLiveAvatarsSave(ctx, payload)

	case "comfyui.live.avatars.delete":
		return c.handleLiveAvatarsDelete(ctx, payload)

	case "comfyui.live.avatars.clip.upload":
		return c.handleLiveAvatarClipUpload(ctx, payload)

	case "comfyui.live.avatars.build_pack":
		return c.handleLiveAvatarBuildPack(ctx, payload)

	case "comfyui.live.driving.list":
		return c.handleLiveDrivingList(ctx)

	case "comfyui.live.driving.upload":
		return c.handleLiveDrivingUpload(ctx, payload)

	case "comfyui.live.driving.delete":
		return c.handleLiveDrivingDelete(ctx, payload)

	case "ai.providers.get":
		return c.handleAIProvidersGet(payload)

	case "ai.providers.save":
		return c.handleAIProvidersSave(payload)

	case "ai.providers.clear":
		return c.handleAIProvidersClear(payload)

	case "ai.providers.test":
		return c.handleAIProvidersTest(ctx, payload)

	case "ai.prompts.generate":
		return c.handleAIPromptsGenerate(ctx, payload)

	case "fashion.models.list":
		return c.handleFashionModelsList(payload)

	case "fashion.models.save":
		return c.handleFashionModelsSave(ctx, payload)

	case "fashion.models.delete":
		return c.handleFashionModelsDelete(ctx, payload)

	case "fashion.models.asset":
		return c.handleFashionModelsAsset(payload)

	case "fashion.models.drive.sync":
		return c.handleFashionModelsDriveSync(ctx)

	case "fashion.model.generate_hero":
		return c.handleFashionModelGenerateHero(ctx, payload)

	case "fashion.model.generate_views":
		return c.handleFashionModelGenerateViews(ctx, payload)

	case "fashion.tryon.run_api":
		return c.handleFashionTryonRunAPI(ctx, payload)

	case "fashion.output.refine_hands":
		return c.handleFashionOutputRefineHands(ctx, payload)

	case "anime.cast.list":
		return c.handleAnimeCastList(ctx, payload)

	case "anime.cast.save":
		return c.handleAnimeCastSave(ctx, payload)

	case "anime.cast.delete":
		return c.handleAnimeCastDelete(ctx, payload)

	case "anime.cast.asset":
		return c.handleAnimeCastAsset(ctx, payload)

	case "anime.cast.generate_views":
		return c.handleAnimeCastGenerateViews(ctx, payload)

	case "anime.projects.list":
		return c.handleAnimeProjectsList(ctx, payload)

	case "anime.projects.get":
		return c.handleAnimeProjectsGet(ctx, payload)

	case "anime.projects.save":
		return c.handleAnimeProjectsSave(ctx, payload)

	case "anime.projects.delete":
		return c.handleAnimeProjectsDelete(ctx, payload)

	case "anime.projects.asset":
		return c.handleAnimeProjectsAsset(ctx, payload)

	case "short_drama.h3_status", "short_drama.h3_configure", "short_drama.h3_authorize":
		return c.dramaH3Command(action, payload)

	case "short_drama.create":
		return c.handleShortDramaCreate(ctx, payload)

	case "anime.director.breakdown":
		return c.handleAnimeDirectorBreakdown(ctx, payload)

	case "anime.keyframe.generate":
		return c.handleAnimeKeyframeGenerate(ctx, payload)

	case "anime.keyframe.edit":
		return c.handleAnimeKeyframeEdit(ctx, payload)

	case "anime.cache.status":
		return c.handleAnimeCacheStatus(ctx, payload)

	case "anime.cache.clear":
		return c.handleAnimeCacheClear(ctx, payload)

	case "audio.library.list":
		return c.handleAudioLibraryList(payload)

	case "audio.library.save":
		return c.handleAudioLibrarySave(ctx, payload)

	case "audio.library.update":
		return c.handleAudioLibraryUpdate(ctx, payload)

	case "audio.library.delete":
		return c.handleAudioLibraryDelete(ctx, payload)

	case "audio.library.asset":
		return c.handleAudioLibraryAsset(payload)

	case "audio.library.import_output":
		return c.handleAudioLibraryImportOutput(ctx, payload)

	case "audio.library.apply_to_anime_cast":
		return c.handleAudioLibraryApplyToAnimeCast(ctx, payload)

	case "audio.library.drive.sync":
		return c.handleAudioLibraryDriveSync(ctx)

	case "audio.extract.upload.init":
		return c.handleAudioExtractUploadInit(ctx, payload)

	case "audio.extract.upload.chunk":
		return c.handleAudioExtractUploadChunk(ctx, payload)

	case "audio.extract.upload.finish":
		return c.handleAudioExtractUploadFinish(ctx, payload)

	case "audio.extract.probe":
		return c.handleAudioExtractProbe(ctx, payload)

	case "audio.extract.sam3_preview":
		return c.handleAudioExtractSam3Preview(ctx, payload)

	case "audio.extract.cache.status":
		return c.handleAudioExtractCacheStatus(ctx, payload)

	case "audio.extract.cache.clear":
		return c.handleAudioExtractCacheClear(ctx, payload)

	case "audio.extract.capabilities":
		return c.handleAudioExtractCapabilities(payload)

	case "runtime.share_policy":
		return c.handleRuntimeSharePolicy(ctx, payload)

	case "runtime.share_force_release":
		return c.handleRuntimeShareForceRelease(payload)

	case "share.cleanup":
		return c.handleShareCleanup(payload)

	case "share.guest_config.summary":
		return c.handleShareGuestConfigSummary(payload)

	case "share.runtime.snapshot":
		return c.handleShareRuntimeSnapshot(payload)

	case "workflow.presets.list":
		return c.handleWorkflowPresetsList(payload)

	case "workflow.presets.save":
		return c.handleWorkflowPresetsSave(payload)

	case "workflow.presets.delete":
		return c.handleWorkflowPresetsDelete(payload)

	case "runtime.upgrade":
		forceUpgrade := asBool(payload["force"])
		restoreAfter := asBoolDefault(payload, "restore", true)
		return c.asyncOperation("更新远端管理服务", func() error {
			return c.UpgradeService(c.rootCtx, forceUpgrade, restoreAfter)
		}, nil, nil)

	case "runtime.reconnect":
		c.mu.Lock()
		c.lastHeartbeat = 0
		c.lastTouchAttempt = 0
		for _, st := range c.instanceStates {
			if st != nil && asString(st.Runtime["state"]) == "disconnected" {
				st.LastHeartbeat = 0
			}
		}
		for _, h := range c.monitorHealth {
			if h != nil {
				h.ConfigRetryAfter = 0
				if h.ConsecutiveFailures > colabOneMonitorDisconnectThreshold {
					h.ConsecutiveFailures = colabOneMonitorDisconnectThreshold
				}
			}
		}
		c.mu.Unlock()
		c.observerWake.Set()
		if c.monitorWake != nil {
			c.monitorWake.Set()
		}
		c.log("正在重新连接远端 GPU 控制通道", "GPU", "info")
		return map[string]any{"ok": true}, nil

	case "runtime.activity":
		// Queue rather than blocking the UI behind a kernel RPC.
		c.mu.Lock()
		isReady := asString(asMap(c.data["runtime"])["state"]) == "ready"
		if isReady {
			c.pendingTouch = true
		}
		c.mu.Unlock()
		if isReady {
			c.spawn(func() {
				c.SendActivity(c.rootCtx)
			})
		}
		return map[string]any{"ok": true}, nil

	case "hub.search":
		if c.hub == nil {
			return nil, errors.New("HubClient 未配置")
		}
		query := asString(payload["query"])
		sortBy := asString(payload["sort"])
		if sortBy == "" {
			sortBy = "downloads"
		}
		cursor := asString(payload["cursor"])
		modality := asString(payload["modality"])
		if modality == "" {
			modality = "all"
		}
		family := asString(payload["family"])
		format := asString(payload["format"])
		hfTok := ""
		if v, ok := c.vault.Get("hf"); ok {
			if s, ok := v.(string); ok {
				hfTok = s
			}
		}
		res, err := c.hub.SearchModels(ctx, query, sortBy, cursor, hfTok, modality, family, format)
		if err == nil && res != nil {
			c.cacheHubSearchResults(res)
		}
		return res, err

	case "hub.repos_meta":
		return c.FetchHubReposMeta(ctx, payload)

	case "hub.files":
		if c.hub == nil {
			return nil, errors.New("HubClient 未配置")
		}
		repo, _, _ := c.parseHFInput(asString(payload["repo"]), "", "main")
		hfTok := ""
		if v, ok := c.vault.Get("hf"); ok {
			if s, ok := v.(string); ok {
				hfTok = s
			}
		}
		return c.hub.ModelFiles(ctx, repo, hfTok)

	case "hub.install":
		wantDownload := asBoolDefault(payload, "download", true)
		wantLoad := asBool(payload["load"])
		payloadCopy := deepCopyMap(payload)
		if !wantDownload {
			spec, err := c.importModel(ctx, payloadCopy, false)
			if err != nil {
				return nil, err
			}
			c.log("加入我的模型：完成", "客户端", "info")
			return map[string]any{"ok": true, "id": asString(spec["id"])}, nil
		}
		opTitle := "添加社区模型并下载到远端"
		if wantLoad {
			opTitle = "添加模型并下载装载到远端显存"
		}
		return c.asyncOperation(opTitle, func() error {
			spec, err := c.ImportModel(c.rootCtx, payloadCopy)
			if err != nil {
				return err
			}
			specID := asString(spec["id"])
			specName := asString(spec["name"])
			if err := c.ensureRemoteModel(c.rootCtx, specID, ""); err != nil {
				return err
			}
			c.mu.Lock()
			threads, _ := asInt(c.settings["download_threads"])
			c.mu.Unlock()
			hfTok := ""
			if v, ok := c.vault.Get("hf"); ok {
				if s, ok := v.(string); ok {
					hfTok = s
				}
			}
			dlBody := map[string]any{
				"hf_token": hfTok,
				"threads":  threads,
			}
			if wantLoad {
				dlBody["load"] = true
				loadKeys := []string{"context_length", "temperature"}
				if c.runtimeSupportsMultiEngine("") {
					loadKeys = append(loadKeys, "engine", "speculative_mode", "kv_cache_mode", "parallel_slots")
				}
				for _, k := range loadKeys {
					if val, exists := payloadCopy[k]; exists {
						dlBody[k] = val
					}
				}
				if c.runtimeSupportsMultiEngine("") {
					c.sanitizeRemoteMultiEngineOptions(dlBody, "", true)
				}
			}
			autoLoadSuffix := ""
			if wantLoad {
				autoLoadSuffix = "，完成后自动装载"
			}
			c.log(fmt.Sprintf("正在提交远端下载任务：%s（%d 线程%s）", specName, threads, autoLoadSuffix), "模型", "info")
			if _, err := c.remote(c.rootCtx, "POST", "models/"+specID+"/download", dlBody, "", 0); err != nil {
				return err
			}
			if wantLoad {
				c.recordModelDeploy(specID, payloadCopy)
			}
			if err := c.RefreshRemote(c.rootCtx, ""); err != nil {
				return err
			}
			c.log("远端已启动模型下载："+specName, "模型", "info")
			return nil
		}, nil, nil)

	case "model.common":
		var common *bool
		if v, exists := payload["common"]; exists && v != nil {
			b := asBool(v)
			common = &b
		}
		return c.SetCommonModel(asString(payload["id"]), common)

	case "model.remove_local":
		return c.RemoveLocalModel(asString(payload["id"]))

	case "model.options.save":
		return c.SaveModelDeployOptions(payload)

	case "common_repo.save":
		return c.SaveCommonRepo(payload)

	case "common_repo.remove":
		return c.RemoveCommonRepo(asString(payload["repo"]))

	case "desktop.shortcuts":
		if c.shortcuts == nil {
			return nil, errors.New("ShortcutManager 未配置")
		}
		target := asString(payload["target"])
		if target == "" {
			target = "start_menu"
		}
		remove := asBool(payload["remove"])
		locale := "zh-CN"
		if c.auth != nil && c.auth.Locale() != "" {
			locale = c.auth.Locale()
		}
		status, err := c.shortcuts.Manage(c.root, target, remove, c.shortcutSandbox, locale)
		if err != nil {
			return nil, err
		}
		label := "开始菜单"
		if target == "both" {
			label = "开始菜单与桌面"
		} else if target == "desktop" {
			label = "桌面"
		}
		if remove {
			c.log("已移除"+label+"快捷方式", "客户端", "info")
		} else {
			c.log("已更新"+label+"快捷方式", "客户端", "info")
		}
		out := map[string]any{"ok": true}
		for k, v := range status {
			out[k] = v
		}
		return out, nil

	case "logs.clear":
		c.activity.Clear()
		return map[string]any{"ok": true}, nil

	case "runtime.release.preview":
		return c.PreviewReleaseAll(ctx)

	case "runtime.release.dismiss_force_prompt":
		c.DismissReleaseForcePrompt()
		return map[string]any{"ok": true}, nil

	case "runtime.release.all":
		planID := asString(payload["plan_id"])
		force := asBool(payload["force"])
		rawEndpoints, exists := payload["endpoints"]
		hasEndpoints := exists && rawEndpoints != nil
		var endpoints []string
		if hasEndpoints {
			slice := asAnySlice(rawEndpoints)
			if slice == nil {
				endpoints = []string{}
			} else {
				endpoints = make([]string, 0, len(slice))
				for _, item := range slice {
					endpoints = append(endpoints, asString(item))
				}
			}
		}
		title := "停止账号下全部已确认实例"
		if hasEndpoints {
			title = "停止所选远端实例"
		}
		stage := "preparing"
		if force || len(c.vaultSessions()) == 0 {
			stage = "releasing"
		}
		meta := map[string]any{
			"kind":            "runtime_release",
			"stage":           stage,
			"timeout_seconds": c.gracefulReleaseTimeoutSeconds(),
		}
		return c.asyncOperation(title, func() error {
			return c.ReleaseAll(c.rootCtx, planID, force, endpoints, hasEndpoints)
		}, meta, nil)

	case "settings.save":
		return c.SaveSettings(ctx, payload)

	case "settings.hf_token":
		raw := ""
		if v, ok := c.vault.Get("hf"); ok {
			if s, ok := v.(string); ok {
				raw = s
			}
		}
		return map[string]any{"token": raw}, nil

	case "settings.assign_proxy":
		raw := ""
		if v, ok := c.vault.Get("assign_proxy"); ok {
			if s, ok := v.(string); ok {
				raw = s
			}
		}
		return map[string]any{"url": raw}, nil

	case "settings.assign_proxy.test":
		if c.assignProxy == nil {
			return nil, errors.New("分配代理组件未配置")
		}
		raw := asTrimmedString(payload["assign_proxy"])
		if raw == "" {
			if savedVal, ok := c.vault.Get("assign_proxy"); ok {
				if s, ok := savedVal.(string); ok {
					raw = s
				}
			}
		}
		if strings.TrimSpace(raw) == "" {
			return nil, errors.New("请先填写或保存分配代理地址")
		}
		res, err := c.assignProxy.TestAssignProxy(ctx, raw)
		if err != nil {
			return nil, err
		}
		c.log(
			fmt.Sprintf("分配代理连通性测试通过（%s · %v ms）", asString(res["proxy"]), res["latency_ms"]),
			"设置",
			"info",
		)
		return res, nil

	case "notifications.save":
		return c.SaveNotificationSettings(ctx, payload)

	case "notifications.test":
		return c.TestNotificationChannel(ctx, asString(payload["channel"]))

	case "notifications.secret":
		return c.NotificationSecret(asString(payload["field"]))

	case "share.notifications.get":
		return c.handleShareNotificationsGet(payload)

	case "share.notifications.save":
		return c.handleShareNotificationsSave(ctx, payload)

	case "share.notifications.test":
		return c.handleShareNotificationsTest(ctx, payload)

	case "auth.colab.begin":
		if c.auth == nil {
			return nil, errors.New("AuthClient 未配置")
		}
		if c.opBusy.Load() && !c.auth.LoopbackActive() {
			return nil, errors.New("请等待当前操作完成")
		}
		if asTrimmedString(payload["mode"]) == "add" {
			if c.hasRunningRuntimeOrSessions() {
				return nil, auth.ErrActiveSessionsExist
			}
			if err := c.checkCanAddSavedAccount(); err != nil {
				return nil, err
			}
		}
		result, err := c.auth.ColabBegin(ctx)
		if err != nil {
			return nil, err
		}
		c.Update(map[string]any{"auth_url": asString(result["url"])})
		c.log("已生成 Google 授权链接，等待完成登录", "登录", "info")
		return result, nil

	case "auth.colab.auto":
		if c.auth == nil {
			return nil, errors.New("AuthClient 未配置")
		}
		if asTrimmedString(payload["mode"]) == "add" {
			if c.hasRunningRuntimeOrSessions() {
				return nil, auth.ErrActiveSessionsExist
			}
			if err := c.checkCanAddSavedAccount(); err != nil {
				return nil, err
			}
		}
		var (
			loginCtx    context.Context
			cancelLogin context.CancelFunc
			loginSeq    uint64
		)
		return c.asyncOperationWithDone(
			"等待 Google 登录",
			func() error {
				c.log("已启动本地回调服务，等待浏览器完成 Google 授权", "登录", "info")
				err := c.auth.ColabLogin(loginCtx, func(u string) {
					c.mu.Lock()
					if loginCtx.Err() != nil {
						c.mu.Unlock()
						return
					}
					pendingLogs := c.updateLocked(map[string]any{"auth_url": u})
					c.mu.Unlock()
					c.flushActivityLogs(pendingLogs)
				})
				c.Update(map[string]any{"auth_url": ""})
				if err != nil {
					if errors.Is(err, context.Canceled) && c.rootCtx.Err() == nil {
						return &ColabOneOperationCancelled{
							Message: "已取消 Google 登录",
							Source:  "登录",
						}
					}
					return err
				}
				c.resetAccountStateForSwitch(nil, false)
				c.log("Google 登录已保存到本机，后续自动续期", "登录", "info")
				c.triggerBackgroundDriveOutputsSync()
				return nil
			},
			map[string]any{
				"kind":        "google_login",
				"cancellable": true,
				"cancelling":  false,
			},
			func() error {
				loginCtx, cancelLogin = context.WithCancel(c.rootCtx)
				c.mu.Lock()
				c.authLoginSeq++
				loginSeq = c.authLoginSeq
				c.authLoginCancel = cancelLogin
				c.mu.Unlock()
				return nil
			},
			func(error) {
				if cancelLogin != nil {
					cancelLogin()
				}
				c.mu.Lock()
				if c.authLoginSeq == loginSeq {
					c.authLoginCancel = nil
				}
				c.mu.Unlock()
			},
		)

	case "auth.colab.cancel":
		c.mu.Lock()
		op := asMap(c.data["operation"])
		if op == nil || asString(op["kind"]) != "google_login" || !asBool(op["cancellable"]) {
			c.mu.Unlock()
			return map[string]any{"ok": true, "cancelled": false}, nil
		}
		nextOp := deepCopyMap(op)
		nextOp["title"] = "正在取消 Google 登录"
		nextOp["cancellable"] = false
		nextOp["cancelling"] = true
		if c.authLoginCancel != nil {
			c.authLoginCancel()
		}
		pendingLogs := c.updateLocked(map[string]any{
			"operation": nextOp,
			"auth_url":  "",
		})
		c.mu.Unlock()
		c.flushActivityLogs(pendingLogs)
		c.log("已请求取消 Google 登录", "登录", "info")
		return map[string]any{"ok": true, "cancelled": true}, nil

	case "auth.colab.finish":
		if c.auth == nil {
			return nil, errors.New("AuthClient 未配置")
		}
		code := asString(payload["code"])
		if c.auth.LoopbackActive() {
			// A paste can finish a pending loopback login; its operation then completes
			// the login once the callback wait exits.
			c.log("收到手动粘贴的 Google 授权内容，正在校验", "登录", "info")
			if err := c.auth.ColabFinish(ctx, code); err != nil {
				return nil, err
			}
			c.resetAccountStateForSwitch(nil, false)
			c.triggerBackgroundDriveOutputsSync()
			return map[string]any{"ok": true}, nil
		}
		return c.asyncOperation("完成 Google 登录", func() error {
			c.log("正在校验 Google 授权码并换取访问凭据", "登录", "info")
			if err := c.auth.ColabFinish(c.rootCtx, code); err != nil {
				return err
			}
			c.resetAccountStateForSwitch(nil, false)
			c.log("Google 登录已保存到本机，后续自动续期", "登录", "info")
			c.triggerBackgroundDriveOutputsSync()
			return nil
		}, nil, nil)

	case "drive.connect":
		return c.asyncOperation("挂载 Google 云盘 (ColabOne_Drive)", func() error {
			_, err := c.ConnectDrive(c.rootCtx)
			return err
		}, map[string]any{"kind": "drive_connect", "stage": "checking"}, nil)

	case "drive.setup_headless":
		return c.asyncOperation("检测并开启云盘免弹窗模式", func() error {
			_, err := c.SetupHeadlessDrive(c.rootCtx)
			return err
		}, nil, nil)

	case "public_api.setup_quota":
		return c.asyncOperation("检测并准备 Colab Public API 配额项目", func() error {
			_, err := c.SetupPublicAPIQuota(c.rootCtx)
			return err
		}, map[string]any{"kind": "public_api_setup"}, nil)

	case "drive.confirm":
		c.driveConfirm.Set()
		c.log("已收到完成确认，正在立即核验 Google 云盘授权状态", "云盘", "info")
		return map[string]any{"ok": true}, nil

	case "drive.probe":
		c.driveProbe.Set()
		return map[string]any{"ok": true}, nil

	case "drive.cancel":
		c.driveCancel.Set()
		c.mu.Lock()
		patch := map[string]any{"auth_url": "", "drive_auth_hint": ""}
		if op := asMap(c.data["operation"]); op != nil && asString(op["kind"]) == "drive_connect" {
			nextOp := deepCopyMap(op)
			nextOp["cancelling"] = true
			patch["operation"] = nextOp
		}
		pendingLogs := c.updateLocked(patch)
		c.mu.Unlock()
		c.flushActivityLogs(pendingLogs)
		c.log("已请求取消 Google 云盘挂载", "云盘", "info")
		return map[string]any{"ok": true}, nil

	case "drive.sync", "sync":
		c.mu.Lock()
		syncDriveMap := asMap(asMap(c.data["runtime"])["drive"])
		syncFolder := strings.TrimSpace(asString(syncDriveMap["remote_folder"]))
		if syncFolder == "" {
			if strings.TrimSpace(asString(syncDriveMap["mode"])) == "colab_drivefs" {
				syncFolder = colabOneDriveFSFolderName
			} else {
				syncFolder = colabOneDriveFolderName
			}
		}
		c.mu.Unlock()
		return c.asyncOperation(fmt.Sprintf("同步 Google 云盘 (%s)", syncFolder), func() error {
			_, err := c.SyncDrive(c.rootCtx)
			return err
		}, nil, nil)

	case "runtime.start":
		shareID, err := parseColabOneShareScopeID(payload)
		if err != nil {
			return nil, err
		}
		shareStartToken := asTrimmedString(payload["_share_start_token"])
		if shareID != "" && !reHex32ID.MatchString(shareStartToken) {
			return nil, errors.New("分享启动请求编号无效")
		}
		createNew := asBool(payload["new"])
		if shareID != "" {
			createNew = true
		}
		gpu := asString(payload["gpu"])
		targetGPU := gpu
		if targetGPU == "" {
			c.mu.Lock()
			targetGPU = asString(c.settings["gpu"])
			c.mu.Unlock()
		}
		shareRelMode := strings.TrimSpace(asString(payload["_share_release_mode"]))
		shareIdleMin, hasShareIdle := asInt(payload["_share_idle_minutes"])
		if hasShareIdle && (shareIdleMin < 1 || shareIdleMin > 240) {
			return nil, errors.New("空闲时间必须在 1 至 240 分钟之间")
		}
		if !validColabOneGPUs[targetGPU] {
			return nil, errors.New("GPU 型号不合法")
		}
		hasSharePolicy := shareRelMode != "" || (hasShareIdle && shareIdleMin >= 1)
		title := "启动远端 GPU"
		if createNew {
			title = "新增启动远端 GPU"
		}
		c.mu.Lock()
		curAssignMode := normalizeColabOneAssignMode(c.settings["assign_mode"])
		c.mu.Unlock()
		if !hasSharePolicy && shareID == "" && curAssignMode == COLABONE_ASSIGN_MODE_WEB_TAKEOVER && (createNew || len(c.vaultSessions()) == 0) {
			title = "等待在 Colab 网页版启动 GPU"
		}
		if shareID != "" && curAssignMode == COLABONE_ASSIGN_MODE_WEB_TAKEOVER {
			return nil, errors.New("当前 GPU 分配方式为「网页版开机接管」，暂不支持工作流分享自动启动独立 GPU；请先在设置中切换为「Public API 直连」或「旧隧道直连」")
		}
		var result map[string]any
		if !hasSharePolicy && shareID == "" {
			result, err = c.startHostRuntimeOp(title, createNew, gpu, targetGPU, nil)
		} else {
			result, err = c.asyncOperation(
				title,
				func() error {
					return c.Start(c.rootCtx, createNew, gpu)
				},
				map[string]any{
					"kind":              "runtime_start",
					"cancellable":       true,
					"cancelling":        false,
					"waiting_retry":     false,
					"retry_at":          0.0,
					"allocated":         false,
					"gpu":               targetGPU,
					"share_id":          shareID,
					"share_start_token": shareStartToken,
				},
				func() error {
					if err := c.acceptPendingShareStart(shareID, shareStartToken, shareRelMode, shareIdleMin, payload); err != nil {
						return err
					}
					c.startCancel.Clear()
					return nil
				},
			)
		}
		if err != nil {
			return nil, err
		}
		result["started"] = true
		if shareStartToken != "" {
			result["start_token"] = shareStartToken
		}
		return result, nil

	case "runtime.start.cancel":
		c.mu.Lock()
		op := asMap(c.data["operation"])
		if token := asTrimmedString(payload["_share_start_token"]); token != "" && token != asTrimmedString(op["share_start_token"]) {
			c.mu.Unlock()
			return nil, errors.New("该分享启动请求已结束或已被其他操作替代")
		}
		if op == nil || asString(op["kind"]) != "runtime_start" || !asBool(op["cancellable"]) {
			c.mu.Unlock()
			return map[string]any{"ok": true, "cancelled": false}, nil
		}
		nextOp := deepCopyMap(op)
		cancelTitle := "正在取消 GPU 分配"
		if asBool(op["allocated"]) {
			cancelTitle = "正在取消启动并释放实例"
		} else if asBool(op["web_takeover_waiting"]) {
			cancelTitle = "正在取消网页版等待接管"
		}
		nextOp["title"] = cancelTitle
		nextOp["cancellable"] = false
		nextOp["cancelling"] = true
		nextOp["waiting_retry"] = false
		nextOp["web_takeover_waiting"] = false
		nextOp["retry_at"] = 0.0
		c.startCancel.Set()
		var oneShotCancelled bool
		if asTrimmedString(payload["_share_start_token"]) == "" && asTrimmedString(op["share_id"]) == "" {
			oneShotCancelled = c.cancelOneShotLocked(true)
		}
		pendingLogs := c.updateLocked(map[string]any{"operation": nextOp})
		c.mu.Unlock()
		c.flushActivityLogs(pendingLogs)
		c.log("已请求取消 GPU 分配", "GPU", "info")
		if oneShotCancelled {
			c.log("已同步取消待执行的即跑即释任务", "ComfyUI", "info")
		}
		return map[string]any{"ok": true, "cancelled": true}, nil

	case "runtime.adopt":
		targetEP := asTrimmedString(payload["endpoint"])
		if targetEP == "" {
			return nil, errors.New("缺少远端实例标识")
		}
		force := asBool(payload["force"])
		if sessions := c.vaultSessions(); sessions != nil {
			if _, owned := sessions[targetEP]; owned {
				return nil, errors.New("该实例已由本机 ColabOne 接管")
			}
		}
		c.monitorMu.Lock()
		obs := c.externalObservations[targetEP]
		obsSource := ""
		if obs != nil {
			obsSource = asString(obs["source"])
		}
		isRemoteColabOne := obsSource == "remote_colabone"
		c.monitorMu.Unlock()
		if !isRemoteColabOne && !force && obsSource == "" && c.provider != nil {
			if prober, ok := c.provider.(ExternalRemoteColabOneProber); ok {
				probeCtx, probeCancel := context.WithTimeout(ctx, 4*time.Second)
				hasBoot, probeErr := prober.ProbeExternalRemoteColabOne(probeCtx, targetEP)
				probeCancel()
				if probeErr == nil && hasBoot {
					isRemoteColabOne = true
					c.monitorMu.Lock()
					slot := c.externalObservations[targetEP]
					if slot == nil {
						slot = map[string]any{}
						c.externalObservations[targetEP] = slot
					}
					slot["source"] = "remote_colabone"
					c.monitorMu.Unlock()
				}
			}
		}
		if isRemoteColabOne && !force {
			return nil, errors.New("该远端实例正在运行另一台 ColabOne 远端管理服务，确认接管将替换旧服务并断开原客户端控制")
		}
		extGPU := ""
		c.mu.Lock()
		if acct := asMap(c.data["account"]); acct != nil {
			for _, inst := range asMapSlice(acct["instances"]) {
				if asTrimmedString(inst["id"]) == targetEP {
					extGPU = strings.ToUpper(asTrimmedString(inst["accelerator"]))
					break
				}
			}
		}
		c.mu.Unlock()
		result, err := c.asyncOperation(
			"接管远端实例 "+targetEP,
			func() error {
				return c.Adopt(c.rootCtx, targetEP)
			},
			map[string]any{
				"kind":              "runtime_start",
				"adopting":          true,
				"endpoint":          targetEP,
				"cancellable":       true,
				"cancelling":        false,
				"waiting_retry":     false,
				"retry_at":          0.0,
				"allocated":         false,
				"gpu":               extGPU,
				"share_id":          "",
				"share_start_token": "",
			},
			func() error {
				c.clearPendingShareReleaseOverride()
				c.startCancel.Clear()
				return nil
			},
		)
		if err != nil {
			return nil, err
		}
		result["started"] = true
		return result, nil

	case "runtime.reset.preview":
		return c.PreviewResetInstance(ctx, asString(payload["endpoint"]))

	case "runtime.reset":
		return c.ResetInstance(ctx, asString(payload["endpoint"]), asBool(payload["keep_outputs"]))

	case "runtime.release":
		targetEP := asString(payload["endpoint"])
		force := asBool(payload["force"])
		skipForcePrompt := asBool(payload["_share_skip_force_prompt"])
		title := "释放远端 GPU"
		if targetEP != "" {
			title = "释放远端实例 " + targetEP
		}
		stage := "preparing"
		if force || len(c.vaultSessions()) == 0 {
			stage = "releasing"
		}
		meta := map[string]any{
			"kind":            "runtime_release",
			"endpoint":        targetEP,
			"stage":           stage,
			"timeout_seconds": c.gracefulReleaseTimeoutSeconds(),
		}
		return c.asyncOperation(title, func() error {
			return c.releaseEndpointWithOptions(c.rootCtx, force, false, skipForcePrompt, targetEP)
		}, meta, nil)

	case "model.import":
		payloadCopy := deepCopyMap(payload)
		spec, err := c.importModel(ctx, payloadCopy, false)
		if err != nil {
			return nil, err
		}
		c.log("读取 Hugging Face 模型清单：完成", "客户端", "info")
		return map[string]any{"ok": true, "id": asString(spec["id"])}, nil

	case "model.set_api_id":
		return c.SetModelAPIID(ctx, asString(payload["id"]), asString(payload["api_id"]))

	case "model.download":
		mid, err := ValidateModelID(payload)
		if err != nil {
			return nil, err
		}
		label := c.modelLabel(mid)
		c.mu.Lock()
		threads, _ := asInt(c.settings["download_threads"])
		c.mu.Unlock()
		wantLoad := asBool(payload["load"])
		suffix := ""
		if wantLoad {
			suffix = "，完成后自动装载"
		}
		c.log(fmt.Sprintf("请求下载模型 %s 到远端 GPU（%d 线程%s）", label, threads, suffix), "模型", "info")
		if err := c.ensureRemoteModel(ctx, mid, ""); err != nil {
			return nil, err
		}
		hfTok := ""
		if v, ok := c.vault.Get("hf"); ok {
			if s, ok := v.(string); ok {
				hfTok = s
			}
		}
		dlBody := map[string]any{
			"hf_token": hfTok,
			"threads":  threads,
		}
		if wantLoad {
			dlBody["load"] = true
			loadKeys := []string{"context_length", "temperature"}
			if c.runtimeSupportsMultiEngine("") {
				loadKeys = append(loadKeys, "engine", "speculative_mode", "kv_cache_mode", "parallel_slots")
			}
			for _, k := range loadKeys {
				if val, exists := payload[k]; exists {
					dlBody[k] = val
				}
			}
			if c.runtimeSupportsMultiEngine("") {
				c.sanitizeRemoteMultiEngineOptions(dlBody, "", true)
			}
		}
		res, err := c.remote(ctx, "POST", "models/"+mid+"/download", dlBody, "", 0)
		if err != nil {
			return nil, err
		}
		if wantLoad {
			c.recordModelDeploy(mid, payload)
			c.clearAutoStartPublicAPIHandledModel(mid)
		}
		c.log("远端下载任务已启动："+label, "模型", "info")
		return res, nil

	case "model.load":
		mid, err := ValidateModelID(payload)
		if err != nil {
			return nil, err
		}
		label := c.modelLabel(mid)
		c.log("请求装载模型 "+label+" 到远端显存", "模型", "info")
		if err := c.ensureRemoteModel(ctx, mid, ""); err != nil {
			return nil, err
		}
		options := make(map[string]any)
		loadKeys := []string{"context_length", "temperature"}
		if c.runtimeSupportsMultiEngine("") {
			loadKeys = append(loadKeys, "engine", "speculative_mode", "kv_cache_mode", "parallel_slots")
		}
		for _, k := range loadKeys {
			if val, exists := payload[k]; exists {
				options[k] = val
			}
		}
		if c.runtimeSupportsMultiEngine("") {
			c.sanitizeRemoteMultiEngineOptions(options, "", true)
		}
		res, err := c.remote(ctx, "POST", "models/"+mid+"/load", options, "", 0)
		if err != nil {
			return nil, err
		}
		c.recordModelDeploy(mid, payload)
		c.clearAutoStartPublicAPIHandledModel(mid)
		c.log("远端模型装载任务已启动："+label, "模型", "info")
		return res, nil

	case "model.unload":
		c.log("请求卸载当前远端模型并释放显存", "模型", "info")
		res, err := c.remote(ctx, "POST", "unload", nil, "", 0)
		if err != nil {
			return nil, err
		}
		c.log("已卸载远端模型并释放显存", "模型", "info")
		return res, nil

	case "model.delete":
		mid, err := ValidateModelID(payload)
		if err != nil {
			return nil, err
		}
		label := c.modelLabel(mid)
		c.log("请求删除远端模型文件："+label, "模型", "info")
		res, err := c.remote(ctx, "DELETE", "models/"+mid, nil, "", 0)
		if err != nil {
			return nil, err
		}
		c.log("已删除远端模型文件："+label, "模型", "info")
		return res, nil

	case "task.cancel":
		tid := asString(payload["id"])
		if !reHex32ID.MatchString(tid) {
			return nil, errors.New("任务 ID 不合法")
		}
		if res, ok := c.cancelLocalTask(tid); ok {
			c.log("已取消本地官方 API 任务", "AI 换装", "info")
			return res, nil
		}
		ep := asTrimmedString(payload["_share_endpoint"])
		if ep != "" {
			if _, exists := c.vaultSessions()[ep]; !exists {
				return nil, errors.New("目标实例已释放")
			}
		}
		c.log("请求取消当前远端任务", "远端", "info")
		res, err := c.remote(ctx, "DELETE", "tasks/"+tid, nil, ep, 0)
		if err != nil {
			return nil, err
		}
		c.log("已向远端发送任务取消指令", "远端", "info")
		_ = c.RefreshRemote(ctx, ep)
		return res, nil

	case "error.clear":
		expected := asTrimmedString(payload["expected"])
		c.mu.Lock()
		current := asTrimmedString(c.data["error"])
		if expected == "" || current == expected {
			c.data["error"] = ""
		}
		c.mu.Unlock()
		return map[string]any{"ok": true}, nil

	default:
		return nil, errors.New("不支持的操作")
	}
}
