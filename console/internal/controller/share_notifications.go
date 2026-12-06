package controller

import (
	"context"
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

var (
	reColabOneGuestRedactEmail     = regexp.MustCompile(`(?i)\b[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}\b`)
	reColabOneGuestRedactPrivateIP = regexp.MustCompile(`\b(?:127\.\d{1,3}\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?::\d+)?\b`)
)

const (
	colabOneVaultShareNotificationsKeyPrefix = "share_notifications:"
	colabOneShareNotifyTestRateWindow        = 60 * time.Second
	colabOneShareNotifyTestRateLimit         = 6
)

func shareNotificationsVaultKey(shareID string) string {
	return colabOneVaultShareNotificationsKeyPrefix + shareID
}

func defaultShareNotificationConfig() notifier.ColabOneNotificationConfig {
	cfg := notifier.DefaultConfig()
	cfg.System.Enabled = false
	cfg.SystemOnlyWhenUnfocused = false
	cfg.RemoteOnlyWhenUnfocused = false
	return cfg
}

func (c *ColabOneController) shareForbidPrivateNotificationEndpoints() bool {
	return !c.shareNotifyAllowLoopbackForTest.Load()
}

func (c *ColabOneController) loadShareNotificationStateLocked(shareID string) (notifier.ColabOneNotificationConfig, string, bool) {
	def := defaultShareNotificationConfig()
	if !reColabOneShareScopeID.MatchString(shareID) || c.vault == nil {
		return def, c.effectiveNotificationLocale(), false
	}
	raw, ok := c.vault.Get(shareNotificationsVaultKey(shareID))
	if !ok {
		return def, c.effectiveNotificationLocale(), false
	}
	root := asMap(raw)
	if root == nil {
		return def, c.effectiveNotificationLocale(), false
	}
	pubMap := deepCopyMap(asMap(root["public"]))
	secMap := deepCopyMap(asMap(root["secrets"]))
	cfg := notifier.LoadConfigFromMaps(pubMap, secMap)
	cfg.System.Enabled = false
	cfg.SystemOnlyWhenUnfocused = false
	cfg.RemoteOnlyWhenUnfocused = false
	loc := strings.TrimSpace(asString(root["locale"]))
	if loc == "" {
		loc = c.effectiveNotificationLocale()
	} else {
		loc = notifier.NormalizeLocale(loc)
	}
	return cfg, loc, true
}

func (c *ColabOneController) loadShareNotificationState(shareID string) (notifier.ColabOneNotificationConfig, string, bool) {
	sid := strings.TrimSpace(shareID)
	if !reColabOneShareScopeID.MatchString(sid) {
		return defaultShareNotificationConfig(), c.effectiveNotificationLocale(), false
	}
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	return c.loadShareNotificationStateLocked(sid)
}

func shareHasAnyEnabledRemoteChannel(cfg notifier.ColabOneNotificationConfig) bool {
	return (cfg.Bark.Enabled && cfg.BarkConfigured()) ||
		(cfg.Telegram.Enabled && cfg.TelegramConfigured()) ||
		(cfg.Email.Enabled && cfg.EmailConfigured())
}

func (c *ColabOneController) shareNotificationsPublicView(shareID string) map[string]any {
	cfg, loc, _ := c.loadShareNotificationState(shareID)
	view := cfg.PublicView(false)
	view["locale"] = loc
	return view
}

func (c *ColabOneController) cleanupShareNotifications(shareID string) error {
	sid := strings.TrimSpace(shareID)
	if !reColabOneShareScopeID.MatchString(sid) {
		return nil
	}
	c.shareNotifyTestMu.Lock()
	if c.shareNotifyTestTimes != nil {
		delete(c.shareNotifyTestTimes, sid)
	}
	c.shareNotifyTestMu.Unlock()

	if c.vault == nil {
		return nil
	}
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	if err := c.vault.Delete(shareNotificationsVaultKey(sid)); err != nil {
		return fmt.Errorf("清除分享通知配置失败：%w", err)
	}
	return nil
}

func (c *ColabOneController) handleShareNotificationsGet(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil || shareID == "" {
		return nil, errors.New("分享编号无效")
	}
	return c.shareNotificationsPublicView(shareID), nil
}

func (c *ColabOneController) handleShareNotificationsSave(_ context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil || shareID == "" {
		return nil, errors.New("分享编号无效")
	}
	if c.vault == nil {
		return nil, errors.New("凭据保险库未初始化")
	}
	forbidPrivate := c.shareForbidPrivateNotificationEndpoints()
	if rawForbid, hasForbid := payload["_forbid_loopback"]; hasForbid {
		forbidPrivate = asBool(rawForbid)
	}

	patch := make(map[string]any, len(payload))
	for k, v := range payload {
		if strings.HasPrefix(k, "_") || k == "locale" {
			continue
		}
		patch[k] = v
	}
	reqLocale := strings.TrimSpace(asString(payload["locale"]))

	c.vaultConfigMu.Lock()
	curCfg, curLocale, _ := c.loadShareNotificationStateLocked(shareID)
	nextCfg, patchErr := notifier.ApplyPatchWithOptions(curCfg, patch, notifier.ColabOnePatchOptions{
		ForbidPrivateEndpoints: forbidPrivate,
		RemoteOnly:             true,
	})
	if patchErr != nil {
		c.vaultConfigMu.Unlock()
		return nil, patchErr
	}
	nextCfg.System.Enabled = false
	nextCfg.SystemOnlyWhenUnfocused = false
	nextCfg.RemoteOnlyWhenUnfocused = false

	nextLocale := curLocale
	if reqLocale != "" {
		nextLocale = notifier.NormalizeLocale(reqLocale)
	}
	record := map[string]any{
		"public":  nextCfg.PublicSettingsMap(),
		"secrets": nextCfg.SecretsMap(),
		"locale":  nextLocale,
	}
	saveErr := c.vault.Set(shareNotificationsVaultKey(shareID), record)
	c.vaultConfigMu.Unlock()
	if saveErr != nil {
		return nil, fmt.Errorf("保存分享通知配置失败：%w", saveErr)
	}

	view := nextCfg.PublicView(false)
	view["locale"] = nextLocale
	return view, nil
}

func (c *ColabOneController) checkShareNotifyTestRateLimit(shareID string) error {
	now := time.Now()
	cutoff := now.Add(-colabOneShareNotifyTestRateWindow)
	c.shareNotifyTestMu.Lock()
	defer c.shareNotifyTestMu.Unlock()
	if c.shareNotifyTestTimes == nil {
		c.shareNotifyTestTimes = make(map[string][]time.Time)
	}
	existing := c.shareNotifyTestTimes[shareID]
	kept := make([]time.Time, 0, len(existing)+1)
	for _, ts := range existing {
		if ts.After(cutoff) {
			kept = append(kept, ts)
		}
	}
	if len(kept) >= colabOneShareNotifyTestRateLimit {
		c.shareNotifyTestTimes[shareID] = kept
		return errors.New("通知测试请求过于频繁，请稍后再试")
	}
	kept = append(kept, now)
	c.shareNotifyTestTimes[shareID] = kept
	return nil
}

func (c *ColabOneController) handleShareNotificationsTest(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil || shareID == "" {
		return nil, errors.New("分享编号无效")
	}
	if c.notifier == nil {
		return nil, errors.New("通知引擎未初始化")
	}
	ch := strings.ToLower(strings.TrimSpace(asString(payload["channel"])))
	switch ch {
	case notifier.ChannelBark, notifier.ChannelTelegram, notifier.ChannelEmail:
	default:
		return nil, notifier.ErrUnknownChannel
	}
	if err := c.checkShareNotifyTestRateLimit(shareID); err != nil {
		return nil, err
	}
	forbidPrivate := c.shareForbidPrivateNotificationEndpoints()
	if rawForbid, hasForbid := payload["_forbid_loopback"]; hasForbid {
		forbidPrivate = asBool(rawForbid)
	}
	cfg, storedLocale, _ := c.loadShareNotificationState(shareID)
	effLocale := storedLocale
	if reqLocale := strings.TrimSpace(asString(payload["locale"])); reqLocale != "" {
		effLocale = notifier.NormalizeLocale(reqLocale)
	}
	if err := c.notifier.TestChannelWithConfig(ctx, cfg, ch, effLocale, notifier.ColabOneDispatchOptions{
		RemoteOnly:             true,
		ForbidPrivateEndpoints: forbidPrivate,
	}); err != nil {
		return nil, err
	}
	return map[string]any{
		"ok":      true,
		"channel": ch,
	}, nil
}

func (c *ColabOneController) shareIDForEndpoint(endpoint string) string {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return ""
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.shareReleaseOverrides == nil {
		return ""
	}
	return strings.TrimSpace(c.shareReleaseOverrides[ep].ShareID)
}

func (c *ColabOneController) pendingShareIDForStart() string {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.pendingShareReleaseOverride == nil {
		return ""
	}
	return strings.TrimSpace(c.pendingShareReleaseOverride.ShareID)
}

func (c *ColabOneController) shareNeedsNotificationPreview(shareID string) bool {
	if strings.TrimSpace(shareID) == "" {
		return false
	}
	cfg, _, exists := c.loadShareNotificationState(shareID)
	if !exists || !cfg.NotifyTask {
		return false
	}
	if cfg.Telegram.Enabled && cfg.TelegramConfigured() && cfg.Telegram.SendPreviewImage {
		return true
	}
	if cfg.Email.Enabled && cfg.EmailConfigured() && cfg.Email.EmbedPreviewImage {
		return true
	}
	return false
}

func (c *ColabOneController) emitShareNotificationEvent(
	shareID string,
	cfg notifier.ColabOneNotificationConfig,
	ev notifier.ColabOneNotificationEvent,
) {
	if c.notifier == nil || c.stop.IsSet() || !reColabOneShareScopeID.MatchString(shareID) {
		return
	}
	if !shareHasAnyEnabledRemoteChannel(cfg) {
		return
	}
	if strings.TrimSpace(ev.DedupeKey) != "" {
		ev.DedupeKey = "share:" + shareID + ":" + strings.TrimSpace(ev.DedupeKey)
	}
	c.notifier.NotifyWithConfig(cfg, ev, notifier.ColabOneDispatchOptions{
		RemoteOnly:             true,
		ForbidPrivateEndpoints: c.shareForbidPrivateNotificationEndpoints(),
	})
}

func (c *ColabOneController) notifyShareGPUAllocated(shareID, gpu, endpoint string, attempts int, elapsed time.Duration) {
	sid := strings.TrimSpace(shareID)
	if sid == "" || c.notifier == nil || c.stop.IsSet() {
		return
	}
	cfg, loc, exists := c.loadShareNotificationState(sid)
	if !exists || !cfg.NotifyGPU || !shareHasAnyEnabledRemoteChannel(cfg) {
		return
	}
	gpuLabel := strings.ToUpper(strings.TrimSpace(gpu))
	if gpuLabel == "" {
		gpuLabel = "GPU"
	}
	elapsedStr := formatDurationForNotification(loc, elapsed.Seconds())
	title := fmt.Sprintf(
		notifyLocalePick(loc, "%s GPU 已就绪", "%s GPU 已就緒", "%s GPU 已就緒", "%s GPU Ready", "%s GPU の準備が完了しました", "%s GPU 준비 완료"),
		gpuLabel,
	)
	subtitle := notifyLocalePick(loc, "云端算力已分配完成，可开始运行工作流", "雲端算力已分配完成，可開始執行工作流", "雲端算力已分配完成，可開始執行工作流", "Cloud GPU allocated and ready for workflows", "クラウド GPU の割り当てが完了しました", "클라우드 GPU 할당이 완료되어 워크플로를 실행할 수 있습니다")
	body := fmt.Sprintf(
		notifyLocalePick(loc,
			"云端 %s 实例已完成分配与服务启动（耗时 %s），现在可以返回工作流页面运行任务。",
			"雲端 %s 實例已完成分配與服務啟動（耗時 %s），現在可以返回工作流頁面執行任務。",
			"雲端 %s 實例已完成分配與服務啟動（耗時 %s），現在可以返回工作流頁面執行任務。",
			"Your cloud %s runtime is allocated and ready (%s). Return to the workflow page to run tasks.",
			"クラウド %s インスタンスの割り当てと起動が完了しました（%s）。ワークフローページへ戻って実行できます。",
			"클라우드 %s 인스턴스 할당 및 시작이 완료되었습니다(%s). 워크플로 페이지로 돌아가 작업을 실행할 수 있습니다.",
		),
		gpuLabel, elapsedStr,
	)
	fields := []notifier.ColabOneNotificationField{
		{
			Label: notifyLocalePick(loc, "GPU 型号", "GPU 型號", "GPU 型號", "GPU Model", "GPU モデル", "GPU 모델"),
			Value: gpuLabel,
		},
		{
			Label: notifyLocalePick(loc, "分配耗时", "分配耗時", "分配耗時", "Elapsed", "所要時間", "소요 시간"),
			Value: elapsedStr,
		},
	}
	if attempts > 1 {
		fields = append(fields, notifier.ColabOneNotificationField{
			Label: notifyLocalePick(loc, "尝试次数", "嘗試次數", "嘗試次數", "Attempts", "試行回数", "시도 횟수"),
			Value: fmt.Sprintf(notifyLocalePick(loc, "第 %d 次成功", "第 %d 次成功", "第 %d 次成功", "Succeeded on attempt %d", "%d 回目で成功", "%d회차 성공"), attempts),
		})
	}
	c.emitShareNotificationEvent(sid, cfg, notifier.ColabOneNotificationEvent{
		ID:        "share-gpu-allocated-" + strings.TrimSpace(endpoint),
		Kind:      notifier.EventGPUAllocated,
		Category:  notifier.CategoryGPU,
		Severity:  notifier.SeveritySuccess,
		DedupeKey: "gpu.allocated:" + strings.TrimSpace(endpoint),
		Title:     title,
		Subtitle:  subtitle,
		Body:      body,
		Fields:    fields,
		Locale:    loc,
	})
}

func sanitizeGuestGPUError(err error, loc string) string {
	if err == nil {
		return ""
	}
	reason := truncateRunes(SafeMessage(err.Error()), 200)
	lower := strings.ToLower(reason)
	if isAuthLikeErrorMessage(reason) ||
		strings.Contains(reason, "代理") ||
		strings.Contains(lower, "proxy") ||
		strings.Contains(lower, "socks5") ||
		strings.Contains(lower, "localhost") ||
		strings.Contains(lower, "dial tcp") ||
		reColabOneGuestRedactPrivateIP.MatchString(reason) ||
		reColabOneGuestRedactEmail.MatchString(reason) {
		return notifyLocalePick(loc,
			"云端算力服务当前不可用，请联系分享管理员检查算力状态后重试。",
			"雲端算力服務目前無法使用，請聯絡分享管理員檢查算力狀態後重試。",
			"雲端算力服務目前無法使用，請聯絡分享管理員檢查算力狀態後重試。",
			"Cloud compute is temporarily unavailable. Contact the share administrator and retry.",
			"クラウド計算サービスは現在利用できません。共有管理者にご確認のうえ再試行してください。",
			"클라우드 컴퓨팅 서비스를 현재 사용할 수 없습니다. 공유 관리자에게 확인 후 다시 시도해 주세요.",
		)
	}
	if strings.Contains(lower, "412") || strings.Contains(reason, "上限") || strings.Contains(lower, "too many") {
		return notifyLocalePick(loc,
			"当前云端算力并发已达上限，请稍后再试或联系分享管理员。",
			"目前雲端算力並行已達上限，請稍後再試或聯絡分享管理員。",
			"目前雲端算力並行已達上限，請稍後再試或聯絡分享管理員。",
			"Cloud compute capacity is currently at its concurrent limit. Retry later or contact the share administrator.",
			"現在クラウド計算の同時実行上限に達しています。しばらくしてから再試行するか共有管理者へご連絡ください。",
			"현재 클라우드 컴퓨팅 동시 실행 한도에 도달했습니다. 잠시 후 다시 시도하거나 공유 관리자에게 문의해 주세요.",
		)
	}
	return reason
}

func (c *ColabOneController) notifyShareGPUAllocateFailed(shareID, gpu string, err error, attempts int) {
	sid := strings.TrimSpace(shareID)
	if sid == "" || err == nil || c.notifier == nil || c.stop.IsSet() {
		return
	}
	cfg, loc, exists := c.loadShareNotificationState(sid)
	if !exists || (!cfg.NotifyGPU && !cfg.NotifyAlert) || !shareHasAnyEnabledRemoteChannel(cfg) {
		return
	}
	gpuLabel := strings.ToUpper(strings.TrimSpace(gpu))
	if gpuLabel == "" {
		gpuLabel = "GPU"
	}
	guestReason := sanitizeGuestGPUError(err, loc)
	title := fmt.Sprintf(
		notifyLocalePick(loc, "%s GPU 分配失败", "%s GPU 分配失敗", "%s GPU 分配失敗", "%s GPU Allocation Failed", "%s GPU の割り当てに失敗しました", "%s GPU 할당 실패"),
		gpuLabel,
	)
	fields := []notifier.ColabOneNotificationField{
		{
			Label: notifyLocalePick(loc, "GPU 型号", "GPU 型號", "GPU 型號", "GPU Model", "GPU モデル", "GPU 모델"),
			Value: gpuLabel,
		},
		{
			Label: notifyLocalePick(loc, "失败原因", "失敗原因", "失敗原因", "Reason", "原因", "원인"),
			Value: guestReason,
		},
	}
	if attempts > 0 {
		fields = append(fields, notifier.ColabOneNotificationField{
			Label: notifyLocalePick(loc, "已尝试次数", "已嘗試次數", "已嘗試次數", "Attempts", "試行回数", "시도 횟수"),
			Value: fmt.Sprintf("%d", attempts),
		})
	}
	cat := notifier.CategoryGPU
	if !cfg.NotifyGPU && cfg.NotifyAlert {
		cat = notifier.CategoryAlert
	}
	c.emitShareNotificationEvent(sid, cfg, notifier.ColabOneNotificationEvent{
		ID:         fmt.Sprintf("share-gpu-alloc-failed-%d", time.Now().UnixNano()),
		Kind:       notifier.EventGPUAllocateFailed,
		Category:   cat,
		Severity:   notifier.SeverityError,
		DedupeKey:  "gpu.allocate_failed:" + gpuLabel + ":" + truncateRunes(guestReason, 80),
		Title:      title,
		Subtitle:   notifyLocalePick(loc, "云端算力分配未能完成", "雲端算力分配未能完成", "雲端算力分配未能完成", "Cloud GPU allocation could not be completed", "GPU の割り当てを完了できませんでした", "GPU 할당을 완료하지 못했습니다"),
		Body:       guestReason,
		Fields:     fields,
		ActionHint: notifyLocalePick(loc, "请返回工作流页面尝试切换其他 GPU 型号后重试，或联系分享管理员。", "請返回工作流頁面嘗試切換其他 GPU 型號後重試，或聯絡分享管理員。", "請返回工作流頁面嘗試切換其他 GPU 型號後重試，或聯絡分享管理員。", "Return to the workflow page to try another GPU tier or contact the share administrator.", "ワークフローページで別の GPU モデルを試すか、共有管理者へお問い合わせください。", "워크플로 페이지에서 다른 GPU 모델로 다시 시도하거나 공유 관리자에게 문의하세요."),
		Locale:     loc,
	})
}

func (c *ColabOneController) notifyShareGPUDisconnected(shareID, endpoint, gpu string) {
	sid := strings.TrimSpace(shareID)
	if sid == "" || c.notifier == nil || c.stop.IsSet() {
		return
	}
	cfg, loc, exists := c.loadShareNotificationState(sid)
	if !exists || !cfg.NotifyAlert || !shareHasAnyEnabledRemoteChannel(cfg) {
		return
	}
	gpuLabel := strings.ToUpper(strings.TrimSpace(gpu))
	if gpuLabel == "" {
		gpuLabel = "GPU"
	}
	title := fmt.Sprintf(
		notifyLocalePick(loc, "%s 云端 GPU 连接已断开", "%s 雲端 GPU 連線已中斷", "%s 雲端 GPU 連線已中斷", "%s Cloud GPU Disconnected", "%s クラウド GPU 接続が切断されました", "%s 클라우드 GPU 연결 끊김"),
		gpuLabel,
	)
	c.emitShareNotificationEvent(sid, cfg, notifier.ColabOneNotificationEvent{
		ID:         "share-gpu-disconnected-" + strings.TrimSpace(endpoint),
		Kind:       notifier.EventGPUDisconnected,
		Category:   notifier.CategoryAlert,
		Severity:   notifier.SeverityWarning,
		DedupeKey:  "gpu.disconnected:" + strings.TrimSpace(endpoint),
		Title:      title,
		Subtitle:   notifyLocalePick(loc, "当前工作流算力会话意外中断", "目前工作流算力工作階段意外中斷", "目前工作流算力工作階段意外中斷", "Workflow compute session interrupted", "ワークフローの計算セッションが中断されました", "워크플로 컴퓨팅 세션이 중단되었습니다"),
		Body:       notifyLocalePick(loc, "当前工作流关联的云端 GPU 实例连接已断开，请返回工作流页面查看最新状态。", "目前工作流關聯的雲端 GPU 實例連線已中斷，請返回工作流頁面查看最新狀態。", "目前工作流關聯的雲端 GPU 實例連線已中斷，請返回工作流頁面查看最新狀態。", "Connection to your workflow's cloud GPU runtime was lost. Return to the workflow page to check status.", "ワークフローに紐づくクラウド GPU インスタンスとの接続が切断されました。ページに戻って状態をご確認ください。", "워크플로에 연결된 클라우드 GPU 인스턴스와의 연결이 끊어졌습니다. 페이지로 돌아가 상태를 확인하세요."),
		Fields:     []notifier.ColabOneNotificationField{{Label: notifyLocalePick(loc, "GPU 型号", "GPU 型號", "GPU 型號", "GPU Model", "GPU モデル", "GPU 모델"), Value: gpuLabel}},
		ActionHint: notifyLocalePick(loc, "如需继续运行任务，请在工作流页面重新启动 GPU。", "如需繼續執行任務，請在工作流頁面重新啟動 GPU。", "如需繼續執行任務，請在工作流頁面重新啟動 GPU。", "Start a new GPU runtime from the workflow page if you want to continue running tasks.", "作業を続ける場合はワークフローページから GPU を再起動してください。", "계속 실행하려면 워크플로 페이지에서 GPU를 다시 시작하세요."),
		Locale:     loc,
	})
}

func (c *ColabOneController) notifyShareGPUAutoReleased(shareID, endpoint, gpu, reasonKind string) {
	sid := strings.TrimSpace(shareID)
	if sid == "" || c.notifier == nil || c.stop.IsSet() {
		return
	}
	cfg, loc, exists := c.loadShareNotificationState(sid)
	if !exists || !cfg.NotifyGPU || !shareHasAnyEnabledRemoteChannel(cfg) {
		return
	}
	cleanEP := strings.TrimSpace(endpoint)
	gpuLabel := strings.ToUpper(strings.TrimSpace(gpu))
	var title, subtitle, body string
	switch reasonKind {
	case "unknown":
		title = notifyLocalePick(loc, "GPU 实例已停止，原因未确认", "GPU 實例已停止，原因未確認", "GPU 實例已停止，原因未確認", "GPU Runtime Stopped; Cause Unconfirmed", "GPU が停止しました。原因は未確認です", "GPU 인스턴스 중지, 원인 미확인")
		subtitle = notifyLocalePick(loc, "云端算力会话已结束", "雲端算力工作階段已結束", "雲端算力工作階段已結束", "Cloud compute session ended", "クラウド計算セッションが終了しました", "클라우드 컴퓨팅 세션이 종료되었습니다")
		body = notifyLocalePick(loc, "实例已从活跃列表消失，尚未确认是远端释放还是 Colab 侧回收。", "實例已從活躍清單消失，尚未確認是遠端釋放還是 Colab 側回收。", "實例已從活躍清單消失，尚未確認是遠端釋放還是 Colab 側回收。", "The runtime disappeared from active assignments. Remote release or Colab reclamation has not been confirmed.", "アクティブ一覧からインスタンスが消えました。リモートでの解放か Colab 側の回収かは未確認です。", "활성 목록에서 인스턴스가 사라졌습니다. 원격 해제인지 Colab 회수인지 확인되지 않았습니다.")
	case "cu_limit":
		title = notifyLocalePick(loc, "算力配额已达上限，GPU 已自动释放", "算力配額已達上限，GPU 已自動釋放", "算力配額已達上限，GPU 已自動釋放", "Share Quota Reached — GPU Auto-Released", "配額上限により GPU を自動解放しました", "할당량 도달로 GPU 자동 해제됨")
		subtitle = notifyLocalePick(loc, "本次云端算力会话已安全结束", "本次雲端算力工作階段已安全結束", "本次雲端算力工作階段已安全結束", "Cloud compute session ended safely", "計算セッションが安全に終了しました", "클라우드 컴퓨팅 세션이 안전하게 종료되었습니다")
		body = notifyLocalePick(loc, "当前分享的算力配额已达到上限，云端 GPU 实例已自动释放。", "目前分享的算力配額已達到上限，雲端 GPU 實例已自動釋放。", "目前分享的算力配額已達到上限，雲端 GPU 實例已自動釋放。", "This share reached its compute quota limit and the cloud GPU runtime was automatically released.", "この共有の計算枠上限に達したため、クラウド GPU インスタンスを自動解放しました。", "이 공유의 컴퓨팅 할당량 한도에 도달하여 클라우드 GPU 인스턴스가 자동 해제되었습니다.")
	case "workflow_sync":
		title = notifyLocalePick(loc, "作品已完成，GPU 已自动释放", "作品已完成，GPU 已自動釋放", "作品已完成，GPU 已自動釋放", "Workflow Done — GPU Auto-Released", "作品完了に伴い GPU を自動解放しました", "작품 완료 후 GPU 자동 해제됨")
		subtitle = notifyLocalePick(loc, "本次云端算力会话已安全结束", "本次雲端算力工作階段已安全結束", "本次雲端算力工作階段已安全結束", "Workflow finished and runtime released safely", "ワークフロー完了後に安全に解放しました", "워크플로 완료 후 안전하게 해제되었습니다")
		body = notifyLocalePick(loc, "工作流已完成并自动释放云端 GPU 实例，请返回工作流页面查看作品。", "工作流已完成並自動釋放雲端 GPU 實例，請返回工作流頁面查看作品。", "工作流已完成並自動釋放雲端 GPU 實例，請返回工作流頁面查看作品。", "Your workflow finished and the cloud GPU runtime was automatically released. Return to the workflow page to view your outputs.", "ワークフローが完了し、クラウド GPU インスタンスを自動解放しました。ページに戻って作品をご確認ください。", "워크플로가 완료되어 클라우드 GPU 인스턴스가 자동 해제되었습니다. 페이지에서 결과물을 확인하세요.")
	default:
		title = notifyLocalePick(loc, "云端 GPU 已自动释放", "雲端 GPU 已自動釋放", "雲端 GPU 已自動釋放", "Cloud GPU Auto-Released", "クラウド GPU が自動解放されました", "클라우드 GPU 자동 해제됨")
		subtitle = notifyLocalePick(loc, "云端算力会话已结束", "雲端算力工作階段已結束", "雲端算力工作階段已結束", "Cloud compute session ended", "クラウド計算セッションが終了しました", "클라우드 컴퓨팅 세션이 종료되었습니다")
		body = notifyLocalePick(loc, "云端 GPU 实例因空闲或超时已自动释放，需要继续运行时请重新启动 GPU。", "雲端 GPU 實例因閒置或逾時已自動釋放，需要繼續執行時請重新啟動 GPU。", "雲端 GPU 實例因閒置或逾時已自動釋放，需要繼續執行時請重新啟動 GPU。", "The cloud GPU runtime was automatically released due to inactivity or timeout. Start GPU again when needed.", "アイドルまたはタイムアウトによりクラウド GPU インスタンスが自動解放されました。必要に応じて再起動してください。", "유휴 상태 또는 시간 초과로 클라우드 GPU 인스턴스가 자동 해제되었습니다. 필요 시 GPU를 다시 시작하세요.")
	}
	var fields []notifier.ColabOneNotificationField
	if gpuLabel != "" {
		fields = append(fields, notifier.ColabOneNotificationField{
			Label: notifyLocalePick(loc, "GPU 型号", "GPU 型號", "GPU 型號", "GPU Model", "GPU モデル", "GPU 모델"),
			Value: gpuLabel,
		})
	}
	dedupeKey := "gpu.auto_released:" + reasonKind
	if cleanEP != "" {
		dedupeKey += ":" + cleanEP
	}
	c.emitShareNotificationEvent(sid, cfg, notifier.ColabOneNotificationEvent{
		ID:        "share-gpu-autoreleased-" + reasonKind + "-" + cleanEP,
		Kind:      notifier.EventGPUAutoReleased,
		Category:  notifier.CategoryGPU,
		Severity:  notifier.SeverityInfo,
		DedupeKey: dedupeKey,
		Title:     title,
		Subtitle:  subtitle,
		Body:      body,
		Fields:    fields,
		Locale:    loc,
	})
}

func (c *ColabOneController) notifyShareTaskEvent(
	shareID string,
	item pendingControllerNotification,
	imgBytes []byte,
	imgMime string,
	imgFilename string,
) {
	sid := strings.TrimSpace(shareID)
	if sid == "" || c.notifier == nil || c.stop.IsSet() {
		return
	}
	cfg, loc, exists := c.loadShareNotificationState(sid)
	if !exists || !shareHasAnyEnabledRemoteChannel(cfg) {
		return
	}

	switch item.event.Kind {
	case notifier.EventOutputReady:
		if !cfg.NotifyTask {
			return
		}
		wfName := strings.TrimSpace(item.workflowName)
		title := notifyLocalePick(loc, "作品已生成", "作品已生成", "作品已生成", "Output Ready", "作品が完成しました", "작품 생성 완료")
		if wfName != "" {
			title = fmt.Sprintf(
				notifyLocalePick(loc, "作品已生成：%s", "作品已生成：%s", "作品已生成：%s", "Output Ready: %s", "作品が完成しました：%s", "작품 생성 완료: %s"),
				truncateRunes(wfName, 48),
			)
		}
		count := item.outputCount
		if count <= 0 {
			count = len(item.outputIDs)
		}
		if count <= 0 {
			count = 1
		}
		body := fmt.Sprintf(
			notifyLocalePick(loc,
				"工作流已运行完成，共生成 %d 件成果物，可返回工作流页面查看与下载。",
				"工作流已執行完成，共生成 %d 件成果物，可返回工作流頁面查看與下載。",
				"工作流已執行完成，共生成 %d 件成果物，可返回工作流頁面查看與下載。",
				"Workflow finished with %d output(s). Return to the workflow page to view or download.",
				"ワークフローが完了し、%d 件の成果物が生成されました。ページに戻って確認・ダウンロードできます。",
				"워크플로가 완료되어 결과물 %d개가 생성되었습니다. 워크플로 페이지에서 확인 및 다운로드할 수 있습니다.",
			),
			count,
		)
		fields := make([]notifier.ColabOneNotificationField, 0, 4)
		if wfName != "" {
			fields = append(fields, notifier.ColabOneNotificationField{
				Label: notifyLocalePick(loc, "工作流", "工作流", "工作流", "Workflow", "ワークフロー", "워크플로"),
				Value: wfName,
			})
		}
		fields = append(fields, notifier.ColabOneNotificationField{
			Label: notifyLocalePick(loc, "生成数量", "生成數量", "生成數量", "Outputs", "生成数", "생성 수량"),
			Value: fmt.Sprintf(notifyLocalePick(loc, "%d 件", "%d 件", "%d 件", "%d item(s)", "%d 件", "%d개"), count),
		})
		if fn := strings.TrimSpace(item.previewFilename); fn != "" {
			fields = append(fields, notifier.ColabOneNotificationField{
				Label: notifyLocalePick(loc, "代表文件", "代表檔案", "代表檔案", "File", "ファイル", "파일"),
				Value: fn,
			})
		}
		if el := strings.TrimSpace(item.elapsedText); el != "" {
			fields = append(fields, notifier.ColabOneNotificationField{
				Label: notifyLocalePick(loc, "生成耗时", "生成耗時", "生成耗時", "Duration", "所要時間", "소요 시간"),
				Value: el,
			})
		}
		ev := notifier.ColabOneNotificationEvent{
			ID:        "share-output-ready-" + strings.TrimSpace(item.taskID),
			Kind:      notifier.EventOutputReady,
			Category:  notifier.CategoryTask,
			Severity:  notifier.SeveritySuccess,
			DedupeKey: firstNonEmpty(item.event.DedupeKey, "output.ready:"+strings.TrimSpace(item.taskID)),
			Title:     title,
			Subtitle:  notifyLocalePick(loc, "成果物已生成，请返回工作流页面查看", "成果物已生成，請返回工作流頁面查看", "成果物已生成，請返回工作流頁面查看", "Ready to view in your workflow outputs", "ワークフローページで作品をご確認ください", "워크플로 페이지에서 결과물을 확인하세요"),
			Body:      body,
			Fields:    fields,
			Locale:    loc,
		}
		if len(imgBytes) > 0 {
			ev.ImageBytes = imgBytes
			ev.ImageMime = imgMime
			ev.ImageFilename = imgFilename
		}
		c.emitShareNotificationEvent(sid, cfg, ev)

	case notifier.EventOutputFailed:
		if !cfg.NotifyAlert && !cfg.NotifyTask {
			return
		}
		wfName := strings.TrimSpace(item.workflowName)
		title := notifyLocalePick(loc, "作品生成失败", "作品生成失敗", "作品生成失敗", "Workflow Generation Failed", "作品の生成に失敗しました", "작품 생성 실패")
		if wfName != "" {
			title = fmt.Sprintf(
				notifyLocalePick(loc, "作品生成失败：%s", "作品生成失敗：%s", "作品生成失敗：%s", "Workflow Failed: %s", "作品の生成に失敗しました：%s", "작품 생성 실패: %s"),
				truncateRunes(wfName, 48),
			)
		}
		errSummary := strings.TrimSpace(item.errorSummary)
		if errSummary == "" {
			errSummary = truncateRunes(SafeMessage(item.event.Body), 220)
		}
		if errSummary == "" {
			errSummary = notifyLocalePick(loc, "工作流执行失败", "工作流執行失敗", "工作流執行失敗", "Workflow execution failed", "ワークフローの実行に失敗しました", "워크플로 실행에 실패했습니다")
		}
		fields := make([]notifier.ColabOneNotificationField, 0, 3)
		if wfName != "" {
			fields = append(fields, notifier.ColabOneNotificationField{
				Label: notifyLocalePick(loc, "工作流", "工作流", "工作流", "Workflow", "ワークフロー", "워크플로"),
				Value: wfName,
			})
		}
		fields = append(fields, notifier.ColabOneNotificationField{
			Label: notifyLocalePick(loc, "错误信息", "錯誤訊息", "錯誤訊息", "Error", "エラー", "오류"),
			Value: errSummary,
		})
		if el := strings.TrimSpace(item.elapsedText); el != "" {
			fields = append(fields, notifier.ColabOneNotificationField{
				Label: notifyLocalePick(loc, "已耗时", "已耗時", "已耗時", "Elapsed", "経過時間", "경과 시간"),
				Value: el,
			})
		}
		cat := notifier.CategoryAlert
		if !cfg.NotifyAlert && cfg.NotifyTask {
			cat = notifier.CategoryTask
		}
		c.emitShareNotificationEvent(sid, cfg, notifier.ColabOneNotificationEvent{
			ID:         "share-output-failed-" + strings.TrimSpace(item.taskID),
			Kind:       notifier.EventOutputFailed,
			Category:   cat,
			Severity:   notifier.SeverityError,
			DedupeKey:  firstNonEmpty(item.event.DedupeKey, "output.failed:"+strings.TrimSpace(item.taskID)),
			Title:      title,
			Subtitle:   notifyLocalePick(loc, "工作流执行异常，请检查参数或重试", "工作流執行異常，請檢查參數或重試", "工作流執行異常，請檢查參數或重試", "Workflow encountered an error", "ワークフローでエラーが発生しました", "워크플로 실행 중 오류가 발생했습니다"),
			Body:       errSummary,
			Fields:     fields,
			ActionHint: notifyLocalePick(loc, "请返回工作流页面检查输入素材或参数设置后重新运行。", "請返回工作流頁面檢查輸入素材或參數設定後重新執行。", "請返回工作流頁面檢查輸入素材或參數設定後重新執行。", "Return to the workflow page to check inputs or parameters and retry.", "ワークフローページで入力素材やパラメータを確認して再試行してください。", "워크플로 페이지에서 입력 파일과 매개변수를 확인한 뒤 다시 시도해 주세요."),
			Locale:     loc,
		})
	}
}
