package notifier

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"
)

const (
	colabOneDefaultQueueCap       = 64
	colabOneDefaultWorkerCount    = 4
	colabOneMaxDedupeEntries      = 1024
	colabOneDefaultDedupeWindow   = 60 * time.Second
	colabOneDefaultChannelTimeout = 20 * time.Second
	colabOneCloseGraceTimeout     = 2 * time.Second
	colabOneCloseHardTimeout      = 1 * time.Second
)

func colabOneNoRedirect(_ *http.Request, _ []*http.Request) error {
	return http.ErrUseLastResponse
}

// ColabOneNotifierConfig configures ColabOneNotifier's callbacks, timeouts, and dependencies.
type ColabOneNotifierConfig struct {
	ConfigProvider  func() ColabOneNotificationConfig
	IsWindowFocused func() bool
	SystemSender    ColabOneSystemSender
	SystemSupported func() bool
	HTTPClient      *http.Client
	OnLog           func(msg, source, level string)
	DedupeWindow    time.Duration
	ChannelTimeout  time.Duration
	NowFn           func() time.Time
}

// ColabOneDispatchOptions customizes delivery for isolated per-share configs.
type ColabOneDispatchOptions struct {
	// RemoteOnly excludes host desktop system notifications and ignores host desktop window focus.
	RemoteOnly bool
	// ForbidPrivateEndpoints blocks loopback, LAN, and non-global targets for guest configs.
	ForbidPrivateEndpoints bool
}

type colabOneQueuedNotification struct {
	event       ColabOneNotificationEvent
	overrideCfg *ColabOneNotificationConfig
	opts        ColabOneDispatchOptions
}

// ColabOneNotifier coordinates asynchronous and synchronous fan-out across
// System, Telegram, Bark, and Email channels with category filters, deduplication,
// foreground focus suppression, and strict secret redaction.
type ColabOneNotifier struct {
	cfg            ColabOneNotifierConfig
	channels       map[string]ColabOneNotificationChannel
	channelOrder   []string
	systemCh       *colabOneSystemChannel
	dedupeWindow   time.Duration
	channelTimeout time.Duration
	nowFn          func() time.Time

	queue        chan colabOneQueuedNotification
	stopCh       chan struct{}
	doneCh       chan struct{}
	workerCtx    context.Context
	workerCancel context.CancelFunc
	closeOnce    sync.Once

	mu     sync.Mutex
	dedupe map[string]time.Time
}

// NewColabOneNotifier constructs a ColabOneNotifier with all four built-in channels
// registered and starts its background dispatch worker.
func NewColabOneNotifier(cfg ColabOneNotifierConfig) *ColabOneNotifier {
	dedupeWindow := cfg.DedupeWindow
	if dedupeWindow <= 0 {
		dedupeWindow = colabOneDefaultDedupeWindow
	}
	channelTimeout := cfg.ChannelTimeout
	if channelTimeout <= 0 {
		channelTimeout = colabOneDefaultChannelTimeout
	}
	nowFn := cfg.NowFn
	if nowFn == nil {
		nowFn = time.Now
	}
	var httpClient *http.Client
	if cfg.HTTPClient != nil {
		copied := *cfg.HTTPClient
		copied.CheckRedirect = colabOneNoRedirect
		httpClient = &copied
	} else {
		httpClient = &http.Client{
			Timeout:       channelTimeout,
			CheckRedirect: colabOneNoRedirect,
		}
	}

	sysCh := newColabOneSystemChannel(cfg.SystemSender, cfg.SystemSupported)
	tgCh := newColabOneTelegramChannel(httpClient)
	barkCh := newColabOneBarkChannel(httpClient)
	emailCh := newColabOneEmailChannel()

	workerCtx, workerCancel := context.WithCancel(context.Background())

	n := &ColabOneNotifier{
		cfg: cfg,
		channels: map[string]ColabOneNotificationChannel{
			ChannelSystem:   sysCh,
			ChannelTelegram: tgCh,
			ChannelBark:     barkCh,
			ChannelEmail:    emailCh,
		},
		channelOrder:   []string{ChannelSystem, ChannelBark, ChannelTelegram, ChannelEmail},
		systemCh:       sysCh,
		dedupeWindow:   dedupeWindow,
		channelTimeout: channelTimeout,
		nowFn:          nowFn,
		queue:          make(chan colabOneQueuedNotification, colabOneDefaultQueueCap),
		stopCh:         make(chan struct{}),
		doneCh:         make(chan struct{}),
		workerCtx:      workerCtx,
		workerCancel:   workerCancel,
		dedupe:         make(map[string]time.Time),
	}

	var workerWG sync.WaitGroup
	for i := 0; i < colabOneDefaultWorkerCount; i++ {
		workerWG.Add(1)
		go func() {
			defer workerWG.Done()
			n.runWorker()
		}()
	}
	go func() {
		workerWG.Wait()
		close(n.doneCh)
	}()
	return n
}

func (n *ColabOneNotifier) runWorker() {
	for {
		select {
		case <-n.stopCh:
			return
		case item := <-n.queue:
			select {
			case <-n.stopCh:
				return
			default:
			}
			n.processQueuedItem(item)
		}
	}
}

func (n *ColabOneNotifier) processQueuedItem(item colabOneQueuedNotification) {
	defer func() {
		if r := recover(); r != nil {
			var redactCfg ColabOneNotificationConfig
			if item.overrideCfg != nil {
				redactCfg = *item.overrideCfg
			}
			msg := RedactSecrets(fmt.Sprintf("%v", r), redactCfg)
			n.logf("error", "通知后台分发工作协程发生内部异常：%s", msg)
		}
	}()
	if item.overrideCfg != nil {
		n.DispatchSyncWithConfig(n.workerCtx, *item.overrideCfg, item.event, item.opts)
	} else {
		n.DispatchSync(n.workerCtx, item.event)
	}
}

func colabOneNeedsPreviewImage(cfg ColabOneNotificationConfig, eligible []ColabOneNotificationChannel) bool {
	for _, ch := range eligible {
		switch ch.ID() {
		case ChannelSystem:
			return true
		case ChannelTelegram:
			if cfg.Telegram.SendPreviewImage {
				return true
			}
		case ChannelEmail:
			if cfg.Email.EmbedPreviewImage {
				return true
			}
		}
	}
	return false
}

// HasEligibleChannelNow reports whether at least one notification channel can
// deliver a non-test event in category right now (accounting for category toggles,
// channel configuration, system support, and foreground focus suppression).
func (n *ColabOneNotifier) HasEligibleChannelNow(category ColabOneNotificationCategory) bool {
	if n == nil {
		return false
	}
	select {
	case <-n.stopCh:
		return false
	default:
	}
	cfg := n.currentConfig()
	if !colabOneCategoryEnabled(cfg, category) {
		return false
	}
	focused := n.isWindowFocused()
	eligible := n.selectEligibleChannels(cfg, ColabOneNotificationEvent{Category: category}, focused)
	return len(eligible) > 0
}

// Notify enqueues event for asynchronous delivery without blocking the caller.
// Events are dropped gracefully if the notifier is closed or the queue is full.
func (n *ColabOneNotifier) Notify(event ColabOneNotificationEvent) {
	n.enqueue(colabOneQueuedNotification{event: event})
}

// NotifyWithConfig enqueues event for asynchronous delivery using an isolated
// notification configuration (such as a workflow share's independent guest config).
func (n *ColabOneNotifier) NotifyWithConfig(
	cfg ColabOneNotificationConfig,
	event ColabOneNotificationEvent,
	opts ColabOneDispatchOptions,
) {
	cfgCopy := cfg
	n.enqueue(colabOneQueuedNotification{
		event:       event,
		overrideCfg: &cfgCopy,
		opts:        opts,
	})
}

func (n *ColabOneNotifier) enqueue(item colabOneQueuedNotification) {
	if n == nil {
		return
	}
	select {
	case <-n.stopCh:
		return
	default:
	}
	if len(item.event.ImageBytes) > 0 {
		imgCopy := make([]byte, len(item.event.ImageBytes))
		copy(imgCopy, item.event.ImageBytes)
		item.event.ImageBytes = imgCopy
	}
	if len(item.event.Fields) > 0 {
		fieldsCopy := make([]ColabOneNotificationField, len(item.event.Fields))
		copy(fieldsCopy, item.event.Fields)
		item.event.Fields = fieldsCopy
	}
	select {
	case n.queue <- item:
	case <-n.stopCh:
	default:
		n.logf("warning", "通知队列已满，已跳过事件：%s", strings.TrimSpace(item.event.Title))
	}
}

// DispatchSync synchronously evaluates filtering rules and fans out event across
// all eligible enabled channels in parallel, returning a per-channel error map.
func (n *ColabOneNotifier) DispatchSync(
	ctx context.Context,
	event ColabOneNotificationEvent,
) map[string]error {
	if n == nil {
		return make(map[string]error)
	}
	return n.dispatchSyncInternal(ctx, n.currentConfig(), event, ColabOneDispatchOptions{})
}

// DispatchSyncWithConfig synchronously delivers event using an explicit isolated
// notification config without reading the host ConfigProvider or desktop focus state.
func (n *ColabOneNotifier) DispatchSyncWithConfig(
	ctx context.Context,
	cfg ColabOneNotificationConfig,
	event ColabOneNotificationEvent,
	opts ColabOneDispatchOptions,
) map[string]error {
	return n.dispatchSyncInternal(ctx, cfg, event, opts)
}

func (n *ColabOneNotifier) dispatchSyncInternal(
	ctx context.Context,
	cfg ColabOneNotificationConfig,
	event ColabOneNotificationEvent,
	opts ColabOneDispatchOptions,
) map[string]error {
	results := make(map[string]error)
	if n == nil {
		return results
	}
	if ctx == nil {
		ctx = context.Background()
	}
	if opts.ForbidPrivateEndpoints {
		ctx = colabOneWithForbidPrivateEndpoints(ctx)
	}

	now := n.nowFn()
	if event.OccurredAt.IsZero() {
		event.OccurredAt = now
	}
	event.Locale = NormalizeLocale(event.Locale)
	if event.Severity == "" {
		event.Severity = SeverityInfo
	}
	if event.Category == "" {
		event.Category = colabOneInferCategory(event.Kind)
	}

	if !event.IsTest && !colabOneCategoryEnabled(cfg, event.Category) {
		return results
	}

	focused := false
	if !opts.RemoteOnly {
		focused = n.isWindowFocused()
	}
	eligible := n.selectEligibleChannelsWithOptions(cfg, event, focused, opts)
	if len(eligible) == 0 {
		return results
	}

	if !event.IsTest && strings.TrimSpace(event.DedupeKey) != "" {
		if !n.checkAndRecordDedupeNow(strings.TrimSpace(event.DedupeKey)) {
			return results
		}
	}

	if len(event.ImageBytes) > 0 && colabOneNeedsPreviewImage(cfg, eligible) {
		if prepared, mimeType, prepErr := colabOneNormalizeEventPreviewImage(event.ImageBytes); prepErr == nil && len(prepared) > 0 {
			event.ImageBytes = prepared
			event.ImageMime = mimeType
		} else {
			if prepErr != nil {
				n.logf("warning", "预览图像预处理失败，将降级为纯文本通知：%s", RedactSecrets(prepErr.Error(), cfg))
			}
			event.ImageBytes = nil
			event.ImageMime = ""
		}
	}

	var (
		wg sync.WaitGroup
		mu sync.Mutex
	)
	for _, ch := range eligible {
		ch := ch
		wg.Add(1)
		go func() {
			defer wg.Done()
			defer func() {
				if r := recover(); r != nil {
					panicErr := colabOneRedactError(fmt.Errorf("通知渠道 %s 发生内部异常: %v", ch.ID(), r), cfg)
					n.logf("error", "通知渠道 %s 执行异常：%s", ch.ID(), panicErr.Error())
					mu.Lock()
					results[ch.ID()] = panicErr
					mu.Unlock()
				}
			}()
			sendCtx, cancel := context.WithTimeout(ctx, n.channelTimeout)
			defer cancel()

			err := ch.Send(sendCtx, cfg, event)
			if err != nil {
				redacted := colabOneRedactError(err, cfg)
				n.logf("warning", "通知渠道 %s 发送失败：%s", ch.ID(), redacted.Error())
				mu.Lock()
				results[ch.ID()] = redacted
				mu.Unlock()
				return
			}
			mu.Lock()
			results[ch.ID()] = nil
			mu.Unlock()
		}()
	}
	wg.Wait()
	return results
}

func colabOneSafeChannelSend(
	ctx context.Context,
	ch ColabOneNotificationChannel,
	cfg ColabOneNotificationConfig,
	event ColabOneNotificationEvent,
) (err error) {
	defer func() {
		if r := recover(); r != nil {
			err = fmt.Errorf("通知渠道 %s 发生内部异常: %v", ch.ID(), r)
		}
	}()
	return ch.Send(ctx, cfg, event)
}

// TestChannel synchronously delivers a rich localized test notification to the
// specified channel, bypassing category toggles, deduplication, and focus suppression.
func (n *ColabOneNotifier) TestChannel(ctx context.Context, channelID, locale string) error {
	if n == nil {
		return ErrUnknownChannel
	}
	return n.TestChannelWithConfig(ctx, n.currentConfig(), channelID, locale, ColabOneDispatchOptions{})
}

// TestChannelWithConfig synchronously delivers a test notification using an
// isolated configuration (such as a workflow share's independent guest config).
func (n *ColabOneNotifier) TestChannelWithConfig(
	ctx context.Context,
	cfg ColabOneNotificationConfig,
	channelID string,
	locale string,
	opts ColabOneDispatchOptions,
) error {
	if n == nil {
		return ErrUnknownChannel
	}
	if ctx == nil {
		ctx = context.Background()
	}
	if opts.ForbidPrivateEndpoints {
		ctx = colabOneWithForbidPrivateEndpoints(ctx)
	}

	id := strings.ToLower(strings.TrimSpace(channelID))
	if opts.RemoteOnly && id == ChannelSystem {
		return ErrUnknownChannel
	}
	ch, ok := n.channels[id]
	if !ok {
		return ErrUnknownChannel
	}

	switch id {
	case ChannelSystem:
		if !n.SystemSupported() {
			return ErrSystemUnsupported
		}
	case ChannelTelegram:
		if !cfg.TelegramConfigured() {
			return errors.New("请先填写 Telegram Bot Token 和 Chat ID")
		}
	case ChannelBark:
		if !cfg.BarkConfigured() {
			return errors.New("请先填写 Bark 推送地址或 Device Key")
		}
	case ChannelEmail:
		if !cfg.EmailConfigured() {
			return errors.New("请先完善邮件 SMTP 服务器、发件人账号与收件人邮箱")
		}
	}

	event := BuildTestNotificationEvent(id, locale, n.nowFn())
	sendCtx, cancel := context.WithTimeout(ctx, n.channelTimeout)
	defer cancel()

	if err := colabOneSafeChannelSend(sendCtx, ch, cfg, event); err != nil {
		redacted := colabOneRedactError(err, cfg)
		n.logf("warning", "测试通知渠道 %s 失败：%s", id, redacted.Error())
		return redacted
	}
	return nil
}

// SystemSupported reports whether native desktop notifications are available.
func (n *ColabOneNotifier) SystemSupported() bool {
	if n == nil || n.systemCh == nil {
		return false
	}
	return n.systemCh.isSupported()
}

// Close stops the background dispatch worker and waits for in-flight dispatches
// with a bounded timeout so shutdown never hangs.
func (n *ColabOneNotifier) Close() {
	if n == nil {
		return
	}
	n.closeOnce.Do(func() {
		close(n.stopCh)
		select {
		case <-n.doneCh:
			n.workerCancel()
			return
		case <-time.After(colabOneCloseGraceTimeout):
			n.workerCancel()
		}
		select {
		case <-n.doneCh:
		case <-time.After(colabOneCloseHardTimeout):
		}
	})
}

func (n *ColabOneNotifier) currentConfig() ColabOneNotificationConfig {
	if n.cfg.ConfigProvider != nil {
		return n.cfg.ConfigProvider()
	}
	return DefaultConfig()
}

func (n *ColabOneNotifier) isWindowFocused() bool {
	if n.cfg.IsWindowFocused != nil {
		return n.cfg.IsWindowFocused()
	}
	return false
}

func (n *ColabOneNotifier) selectEligibleChannels(
	cfg ColabOneNotificationConfig,
	event ColabOneNotificationEvent,
	focused bool,
) []ColabOneNotificationChannel {
	return n.selectEligibleChannelsWithOptions(cfg, event, focused, ColabOneDispatchOptions{})
}

func (n *ColabOneNotifier) selectEligibleChannelsWithOptions(
	cfg ColabOneNotificationConfig,
	event ColabOneNotificationEvent,
	focused bool,
	opts ColabOneDispatchOptions,
) []ColabOneNotificationChannel {
	out := make([]ColabOneNotificationChannel, 0, len(n.channelOrder))
	for _, id := range n.channelOrder {
		ch, ok := n.channels[id]
		if !ok {
			continue
		}
		switch id {
		case ChannelSystem:
			if opts.RemoteOnly || !cfg.System.Enabled || !n.SystemSupported() {
				continue
			}
			if !event.IsTest && cfg.SystemOnlyWhenUnfocused && focused {
				continue
			}
		case ChannelTelegram:
			if !cfg.Telegram.Enabled || !cfg.TelegramConfigured() {
				continue
			}
			if !opts.RemoteOnly && !event.IsTest && cfg.RemoteOnlyWhenUnfocused && focused {
				continue
			}
		case ChannelBark:
			if !cfg.Bark.Enabled || !cfg.BarkConfigured() {
				continue
			}
			if !opts.RemoteOnly && !event.IsTest && cfg.RemoteOnlyWhenUnfocused && focused {
				continue
			}
		case ChannelEmail:
			if !cfg.Email.Enabled || !cfg.EmailConfigured() {
				continue
			}
			if !opts.RemoteOnly && !event.IsTest && cfg.RemoteOnlyWhenUnfocused && focused {
				continue
			}
		default:
			continue
		}
		out = append(out, ch)
	}
	return out
}

func (n *ColabOneNotifier) checkAndRecordDedupeNow(key string) bool {
	n.mu.Lock()
	defer n.mu.Unlock()
	return n.checkAndRecordDedupeLocked(key, n.nowFn())
}

func (n *ColabOneNotifier) checkAndRecordDedupe(key string, now time.Time) bool {
	n.mu.Lock()
	defer n.mu.Unlock()
	return n.checkAndRecordDedupeLocked(key, now)
}

func (n *ColabOneNotifier) checkAndRecordDedupeLocked(key string, now time.Time) bool {
	for k, ts := range n.dedupe {
		age := now.Sub(ts)
		if age < 0 || age >= n.dedupeWindow {
			delete(n.dedupe, k)
		}
	}
	if prev, exists := n.dedupe[key]; exists {
		age := now.Sub(prev)
		if age >= 0 && age < n.dedupeWindow {
			return false
		}
	}
	for len(n.dedupe) >= colabOneMaxDedupeEntries {
		var (
			oldestKey string
			oldestTS  time.Time
			first     = true
		)
		for k, ts := range n.dedupe {
			if first || ts.Before(oldestTS) {
				oldestKey = k
				oldestTS = ts
				first = false
			}
		}
		if first {
			break
		}
		delete(n.dedupe, oldestKey)
	}
	n.dedupe[key] = now
	return true
}

func (n *ColabOneNotifier) logf(level, format string, args ...any) {
	if n == nil || n.cfg.OnLog == nil {
		return
	}
	msg := fmt.Sprintf(format, args...)
	n.cfg.OnLog(msg, "通知", level)
}

func colabOneCategoryEnabled(cfg ColabOneNotificationConfig, cat ColabOneNotificationCategory) bool {
	switch cat {
	case CategoryGPU:
		return cfg.NotifyGPU
	case CategoryTask:
		return cfg.NotifyTask
	case CategoryAlert:
		return cfg.NotifyAlert
	default:
		return true
	}
}

func colabOneInferCategory(kind ColabOneNotificationEventKind) ColabOneNotificationCategory {
	switch kind {
	case EventGPUAllocated, EventGPUAllocateFailed, EventGPUDisconnected, EventGPUAutoReleased:
		return CategoryGPU
	case EventOutputReady, EventOutputFailed,
		EventModelDownloadCompleted, EventModelDownloadFailed,
		EventModelLoadCompleted, EventModelLoadFailed:
		return CategoryTask
	default:
		return CategoryAlert
	}
}

func colabOneRedactError(err error, cfg ColabOneNotificationConfig) error {
	if err == nil {
		return nil
	}
	if errors.Is(err, ErrSystemUnsupported) ||
		errors.Is(err, ErrSystemPermissionDenied) ||
		errors.Is(err, ErrUnknownChannel) ||
		errors.Is(err, ErrChannelNotConfigured) {
		return err
	}
	return errors.New(RedactSecrets(err.Error(), cfg))
}
