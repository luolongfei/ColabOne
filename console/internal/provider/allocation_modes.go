package provider

import (
	"context"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/colabclient"
)

const defaultWebTakeoverPollInterval = 2500 * time.Millisecond

var errPublicAPIIncompleteAssignment = errors.New("Google Colab Public API 返回了缺少代理连接信息的实例分配结果")

func (p *ColabOneProvider) publicAPIClient(assignProxy string) (ColabClient, error) {
	trimmed := strings.TrimSpace(assignProxy)
	if trimmed != "" && p.publicAPIClientFactory != nil {
		return p.publicAPIClientFactory(trimmed)
	}
	if p.publicAPIClientFactory != nil && trimmed == "" {
		return p.publicAPIClientFactory("")
	}
	if p.clientFactory == nil {
		return nil, errors.New("未配置 Google Colab 客户端工厂")
	}
	return p.clientFactory(trimmed)
}

func isGPUListedAssignment(a ListedAssignment) bool {
	variant := strings.ToUpper(strings.TrimSpace(a.Variant))
	accel := strings.ToUpper(strings.TrimSpace(a.Accelerator))
	if strings.Contains(variant, "TPU") || variant == "2" {
		return false
	}
	if strings.Contains(variant, "GPU") || variant == "1" {
		return true
	}
	if accel != "" && accel != "NONE" && accel != "CPU" && !strings.HasPrefix(accel, "V5") && !strings.HasPrefix(accel, "V6") && !strings.Contains(accel, "TPU") {
		return true
	}
	return false
}

func normalizedProxyURL(raw string) string {
	return strings.TrimRight(strings.ToLower(strings.TrimSpace(raw)), "/")
}

func normalizedAssignmentShape(raw string) string {
	upper := strings.ToUpper(strings.TrimSpace(raw))
	if strings.Contains(upper, "HIGH") || upper == "1" || upper == "HM" {
		return "HIGH_RAM"
	}
	return "STANDARD"
}

func normalizedAssignmentAccel(a ListedAssignment) string {
	accel := strings.ToUpper(strings.TrimSpace(a.Accelerator))
	if accel == "" || accel == "NONE" {
		return "GPU"
	}
	return accel
}

func formatPublicAPIQuotaError(reason string) string {
	switch strings.TrimSpace(reason) {
	case "gcp_tos_required":
		return "Colab Public API 直连需要先在 Google Cloud 控制台同意一次服务条款，完成一次确认后重试，或切换为其他分配方式"
	case "no_cloud_scope":
		return "当前 Google 登录缺少 Cloud 权限，请在设置中重新登录后再使用 Public API 直连"
	case "network_error":
		return "自动准备 Colab Public API 配额项目时网络异常，请检查网络连接后重试"
	case "account_changed":
		return "账号状态已变更，请重新发起 GPU 启动"
	default:
		return "无法自动初始化 Colab Public API 所需的免费 Google Cloud 配额项目，请检查账号权限或切换为其他分配方式"
	}
}

func formatPublicAPIAssignError(p *ColabOneProvider, gpuLabel string, err error, retryCount int, usingAssignProxy bool) string {
	reason := colabclient.PublicAPIErrorReason(err)
	switch reason {
	case "TOO_MANY_ACTIVE_RUNTIMES":
		return fmt.Sprintf("Google Colab 拒绝分配 %s GPU（HTTP 412）：当前账号活跃实例已达上限或受配额限制，请先释放已有实例或切换其他 GPU 型号", gpuLabel)
	case "DENYLISTED":
		return "Google Colab Public API 拒绝分配：当前账号受限，请检查账号状态"
	case "QUOTA_EXCEEDED_USAGE_TIME":
		return "Google Colab 计算配额或使用时长已达上限，请检查计算单元余额或稍后重试"
	case "SERVICE_DISABLED":
		return "当前配额项目尚未启用 Colab Public API（colaboratory.googleapis.com），请稍后重试或重新登录刷新项目权限"
	case "USER_PROJECT_DENIED", "USER_PROJECT_INVALID", "CONSUMER_INVALID":
		return "当前 Colab Public API 配额项目不可用或已被删除，请稍后重试或重新登录刷新项目权限"
	}
	return p.formatAssignError(gpuLabel, err, retryCount, usingAssignProxy)
}

func (p *ColabOneProvider) ensurePublicAPIQuotaProject(ctx context.Context, onLog LogFn, forceRefresh bool) (string, error) {
	qa, ok := p.auth.(PublicAPIQuotaAuthProvider)
	if !ok || qa == nil {
		return "", nil
	}
	pid, reason := qa.EnsureColabPublicAPIQuotaProject(ctx, onLog, forceRefresh)
	if reason == "not_required" {
		return "", nil
	}
	if pid == "" {
		return "", errors.New(formatPublicAPIQuotaError(reason))
	}
	return pid, nil
}

func (p *ColabOneProvider) reconcileAndDeleteAbortedPublicAPI(runtimeID, accel, quotaProject string, opts AllocateOptions) {
	cleanID := strings.TrimSpace(runtimeID)
	if cleanID == "" {
		return
	}
	directClient, err := p.regularClient()
	if err != nil || directClient == nil {
		return
	}
	pubClient, ok := directClient.(PublicAPIColabClient)
	if !ok {
		return
	}
	timeout := 15 * time.Second
	if p.closed.Load() {
		timeout = 5 * time.Second
	}
	cleanCtx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()

	runtimeName := "runtimes/" + cleanID
	existing, getErr := pubClient.GetPublicRuntime(cleanCtx, runtimeName, quotaProject)
	if (getErr != nil || existing == nil || (strings.TrimSpace(existing.Endpoint) == "" && strings.TrimSpace(existing.RuntimeName) == "")) &&
		!p.closed.Load() && httpStatusCode(getErr) == 404 {
		// If the user cancelled mid-LRO, Google may finish creating the runtime
		// right after the client disconnected; re-check once after a brief wait.
		if sleepErr := p.sleep(cleanCtx, 1500*time.Millisecond); sleepErr == nil {
			existing, getErr = pubClient.GetPublicRuntime(cleanCtx, runtimeName, quotaProject)
		}
	}
	if getErr != nil || existing == nil || (strings.TrimSpace(existing.Endpoint) == "" && strings.TrimSpace(existing.RuntimeName) == "") {
		return
	}
	if delErr := pubClient.DeletePublicRuntime(cleanCtx, runtimeName, quotaProject); delErr != nil {
		emitLog(
			opts.OnLog,
			fmt.Sprintf("中断分配期间检测到已创建的 GPU 实例 %s，自动释放失败，请前往远端设备页手动停止", firstNonEmptyString(existing.Endpoint, cleanID)),
			"GPU",
			"warning",
		)
		return
	}
	emitLog(
		opts.OnLog,
		fmt.Sprintf("已自动释放中断分配期间遗留的临时 %s GPU 实例：%s", accel, firstNonEmptyString(existing.Endpoint, cleanID)),
		"GPU",
		"info",
	)
}

func (p *ColabOneProvider) assignRuntimePublicAPI(
	ctx context.Context,
	pubClient PublicAPIColabClient,
	accel string,
	shape string,
	quotaProject *string,
	opts AllocateOptions,
	retriesUsed *int,
	attemptOffset int,
	usingAssignProxy bool,
) (*Assignment, error) {
	runtimeID := "r-" + newUUIDv4()
	requestID := newUUIDv4()
	unlimited := opts.UnlimitedAttempts || opts.MaxAttempts < 0
	fixedRetryInterval := time.Duration(0)
	if opts.RetryIntervalSeconds > 0 {
		fixedRetryInterval = time.Duration(opts.RetryIntervalSeconds) * time.Second
	}
	delays := p.assignRetryDelays
	if !unlimited {
		if opts.MaxAttempts > 0 {
			delays = AssignRetryDelaysWithInterval(opts.MaxAttempts, opts.RetryIntervalSeconds)
		} else if fixedRetryInterval > 0 {
			delays = AssignRetryDelaysWithInterval(1+len(p.assignRetryDelays), opts.RetryIntervalSeconds)
		}
	}
	phaseAttempts := 0
	totalAttempts := 0
	if !unlimited {
		phaseAttempts = 1 + len(delays)
		totalAttempts = attemptOffset + phaseAttempts
	}
	formatAttemptProgress := func(current int) string {
		if unlimited {
			return fmt.Sprintf("第 %d 次", current)
		}
		return fmt.Sprintf("第 %d/%d 次", current, totalAttempts)
	}

	apiShape := colabclient.ResolvePublicAPIShape(accel, strings.EqualFold(shape, "HIGH_RAM"))
	serviceDisabledRefreshed := false
	quotaPropagationRetries := 0
	quotaPropagationDelays := []time.Duration{
		5 * time.Second,
		10 * time.Second,
		15 * time.Second,
		20 * time.Second,
	}
	consecutivePoolBusy := 0
	consecutiveRateLimits := 0
	lastRetryKind := ""
	postUncertain := false
	succeeded := false

	defer func() {
		if succeeded || !postUncertain {
			return
		}
		qp := ""
		if quotaProject != nil {
			qp = *quotaProject
		}
		p.reconcileAndDeleteAbortedPublicAPI(runtimeID, accel, qp, opts)
	}()

	if ctx == nil {
		ctx = context.Background()
	}
	assignCtx, cancelAssign := context.WithCancel(ctx)
	defer cancelAssign()
	if opts.CancelCh != nil || p.closedCh != nil {
		go func() {
			select {
			case <-opts.CancelCh:
				cancelAssign()
			case <-p.closedCh:
				cancelAssign()
			case <-assignCtx.Done():
			}
		}()
	}

	for attempt := 0; unlimited || attempt < phaseAttempts; attempt++ {
		if p.closed.Load() {
			return nil, ErrProviderClosed
		}
		if isCancelled(ctx, opts.CancelCh) {
			return nil, ErrAllocationCancelled
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}

		curAttempt := attemptOffset + attempt + 1
		if opts.OnRetryState != nil {
			opts.OnRetryState(map[string]any{
				"waiting_retry":      false,
				"retry_at":           0.0,
				"attempt":            curAttempt,
				"next_attempt":       curAttempt,
				"total_attempts":     totalAttempts,
				"unlimited_attempts": unlimited,
				"retry_kind":         lastRetryKind,
				"gpu":                accel,
			})
		}
		if attempt > 0 && opts.OnStage != nil {
			progressLabel := formatAttemptProgress(curAttempt)
			switch lastRetryKind {
			case "capacity":
				emitStage(opts.OnStage, fmt.Sprintf("Google 算力紧张，正在通过 Public API 排队分配 %s（%s）", accel, progressLabel))
			case "rate_limit":
				emitStage(opts.OnStage, fmt.Sprintf("Google Public API 请求受限，正在退避后继续排队分配 %s（%s）", accel, progressLabel))
			case "server_busy":
				emitStage(opts.OnStage, fmt.Sprintf("Google Public API 分配服务繁忙，正在重试分配 %s（%s）", accel, progressLabel))
			default:
				emitStage(opts.OnStage, fmt.Sprintf("正在通过 Public API 分配 %s（%s）", accel, progressLabel))
			}
		}

		qp := ""
		if quotaProject != nil {
			qp = *quotaProject
		}

		attemptStarted := p.now()
		prevUncertain := postUncertain
		postUncertain = true
		assigned, err := pubClient.CreatePublicRuntime(assignCtx, runtimeID, requestID, "GPU", accel, apiShape, qp)
		if err == nil {
			if assigned == nil || assigned.RuntimeProxyInfo == nil ||
				strings.TrimSpace(assigned.RuntimeProxyInfo.URL) == "" ||
				strings.TrimSpace(assigned.RuntimeProxyInfo.Token) == "" {
				// Keep postUncertain = true so deferred reconcileAndDeleteAbortedPublicAPI
				// deletes the unusable runtime instead of leaking a billing VM.
				return nil, errPublicAPIIncompleteAssignment
			}
			postUncertain = false
			succeeded = true
			return assigned, nil
		}

		elapsed := p.now().Sub(attemptStarted).Seconds()
		if elapsed < 0 {
			elapsed = 0
		}
		if p.closed.Load() {
			return nil, ErrProviderClosed
		}
		if isCancelled(ctx, opts.CancelCh) {
			return nil, ErrAllocationCancelled
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}

		status := httpStatusCode(err)
		reason := colabclient.PublicAPIErrorReason(err)
		terminalOpFailure := colabclient.IsTerminalPublicOperationFailure(err)
		netErr := status == 0 && isNetworkOrTransportError(err)
		if (terminalOpFailure || (!prevUncertain && !netErr && status < 500)) &&
			!p.closed.Load() && !isCancelled(ctx, opts.CancelCh) && ctx.Err() == nil {
			postUncertain = false
		}

		if status == 412 || reason == "TOO_MANY_ACTIVE_RUNTIMES" || errors.Is(err, ErrTooManyAssignments) {
			return nil, &TooManyAssignmentsError{Err: err}
		}
		if reason == "DENYLISTED" || reason == "QUOTA_EXCEEDED_USAGE_TIME" {
			return nil, err
		}
		if colabclient.IsStalePublicAPIQuotaProjectReason(reason) {
			if !serviceDisabledRefreshed {
				if qa, ok := p.auth.(PublicAPIQuotaAuthProvider); ok && qa != nil {
					serviceDisabledRefreshed = true
					if reason == "SERVICE_DISABLED" {
						emitLog(opts.OnLog, "检测到配额项目尚未启用 Colab Public API，正在自动刷新配额项目后重试", "GPU", "warning")
					} else {
						emitLog(opts.OnLog, "检测到已缓存的 Colab Public API 配额项目不可用，正在自动刷新配额项目后重试", "GPU", "warning")
					}
					qa.InvalidateColabPublicAPIQuotaProject()
					newQP, qErr := p.ensurePublicAPIQuotaProject(assignCtx, opts.OnLog, true)
					if qErr != nil {
						return nil, qErr
					}
					if quotaProject != nil {
						*quotaProject = newQP
					}
					runtimeID = "r-" + newUUIDv4()
					requestID = newUUIDv4()
					postUncertain = false
					if !p.customRetryDelays {
						outcome := p.waitForRetry(assignCtx, 3*time.Second, opts.CancelCh)
						if p.closed.Load() {
							return nil, ErrProviderClosed
						}
						if outcome == "cancel" {
							return nil, ErrAllocationCancelled
						}
						if ctx.Err() != nil {
							return nil, ctx.Err()
						}
					}
					attempt--
					continue
				}
			} else if quotaPropagationRetries < len(quotaPropagationDelays) {
				// Brand-new or freshly enabled GCP projects typically need 10-45s
				// for colaboratory.googleapis.com ServiceUsage propagation globally.
				propDelay := quotaPropagationDelays[quotaPropagationRetries]
				quotaPropagationRetries++
				propSec := int(math.Round(propDelay.Seconds()))
				emitStage(opts.OnStage, fmt.Sprintf("免费配额项目的 Colab Public API 权限正在 Google 侧生效，%d 秒后自动重试", propSec))
				emitLog(opts.OnLog, fmt.Sprintf("免费配额项目的 Colab Public API 权限正在 Google 侧生效，%d 秒后自动重试", propSec), "GPU", "warning")
				runtimeID = "r-" + newUUIDv4()
				requestID = newUUIDv4()
				postUncertain = false
				outcome := p.waitForRetry(assignCtx, propDelay, opts.CancelCh)
				if p.closed.Load() {
					return nil, ErrProviderClosed
				}
				if outcome == "cancel" {
					return nil, ErrAllocationCancelled
				}
				if ctx.Err() != nil {
					return nil, ctx.Err()
				}
				attempt--
				continue
			}
		}
		if usingAssignProxy && isAssignProxyFastFailError(err) {
			return nil, err
		}

		retryable := netErr || status == http.StatusTooManyRequests ||
			status == 502 || status == 503 || status == 504 ||
			(status == http.StatusConflict && prevUncertain) ||
			reason == "ACCELERATOR_UNAVAILABLE" || reason == "OPERATION_TIMEOUT"
		if !retryable {
			return nil, err
		}

		if !unlimited && attempt >= len(delays) {
			if existing, recErr := pubClient.GetPublicRuntime(assignCtx, "runtimes/"+runtimeID, qp); recErr == nil && existing != nil && existing.RuntimeProxyInfo != nil &&
				strings.TrimSpace(existing.RuntimeProxyInfo.URL) != "" &&
				strings.TrimSpace(existing.RuntimeProxyInfo.Token) != "" {
				postUncertain = false
				succeeded = true
				emitLog(opts.OnLog, fmt.Sprintf("已通过状态核验确认 %s GPU 实例分配成功", accel), "GPU", "info")
				return existing, nil
			}
			return nil, err
		}

		switch {
		case status == http.StatusTooManyRequests:
			consecutiveRateLimits++
			consecutivePoolBusy = 0
			lastRetryKind = "rate_limit"
		case status == 503 || reason == "ACCELERATOR_UNAVAILABLE":
			consecutiveRateLimits = 0
			consecutivePoolBusy++
			lastRetryKind = "capacity"
		case status == 502 || status == 504 || status == http.StatusConflict || reason == "OPERATION_TIMEOUT":
			consecutiveRateLimits = 0
			consecutivePoolBusy++
			lastRetryKind = "server_busy"
		default:
			consecutiveRateLimits = 0
			consecutivePoolBusy = 0
			lastRetryKind = "network"
			if isTimeoutError(err) {
				lastRetryKind = "timeout"
			}
		}

		var delay time.Duration
		if unlimited {
			if fixedRetryInterval > 0 {
				delay = fixedRetryInterval
			} else if p.customRetryDelays && len(delays) > 0 {
				idx := attempt
				if idx >= len(delays) {
					idx = len(delays) - 1
				}
				delay = delays[idx]
			} else {
				delay = AssignRetryDelayForAttempt(attempt)
			}
		} else {
			delay = delays[attempt]
		}
		if status == http.StatusTooManyRequests && !p.customRetryDelays {
			minSecs := 15 * consecutiveRateLimits
			if minSecs > 60 {
				minSecs = 60
			}
			minDelay := time.Duration(minSecs) * time.Second
			if ra := colabclient.PublicAPIRetryAfter(err); ra > minDelay {
				minDelay = ra
			}
			if delay < minDelay {
				delay = minDelay
			}
		}
		delaySec := int(math.Round(delay.Seconds()))
		nextAttempt := curAttempt + 1
		nextProgressLabel := formatAttemptProgress(nextAttempt)

		if status == http.StatusTooManyRequests {
			emitLog(opts.OnLog, fmt.Sprintf("Google Colab Public API 分配请求触发限流（HTTP 429），%d 秒后自动重试（%s）", delaySec, nextProgressLabel), "GPU", "warning")
		} else if status == 503 || reason == "ACCELERATOR_UNAVAILABLE" {
			emitLog(opts.OnLog, fmt.Sprintf("Google Colab Public API 当前 %s 算力紧张，暂未分配出 GPU（耗时 %.1f 秒），%d 秒后自动重试（%s）", accel, elapsed, delaySec, nextProgressLabel), "GPU", "warning")
		} else {
			emitLog(opts.OnLog, fmt.Sprintf("Google Colab Public API 分配 %s GPU 暂时繁忙或超时（耗时 %.1f 秒），%d 秒后自动重试（%s）", accel, elapsed, delaySec, nextProgressLabel), "GPU", "warning")
		}
		if consecutivePoolBusy == 2 {
			emitLog(opts.OnLog, fmt.Sprintf("Google Colab 侧 %s 算力持续紧张，暂未放出空闲 GPU，客户端会继续自动排队；也可稍后改选 %s", accel, alternativeGPUHint(accel)), "GPU", "warning")
		}

		// Rotate runtimeID + requestID whenever Google definitively completed the
		// LRO with an error (done=true, e.g. gRPC UNAVAILABLE / FAILED_PRECONDITION)
		// or rejected the request at the front door with HTTP 429; otherwise Google
		// AIP-155 idempotency immediately replays the failed LRO in ~200ms and causes
		// rapid 429 rate-limiting. Preserve both across ambiguous 502/503/504 HTTP
		// gateway errors, 409, network, and OPERATION_TIMEOUT errors so retries can
		// rejoin an already-provisioning VM instead of orphaning it.
		if terminalOpFailure || (status == http.StatusTooManyRequests && !prevUncertain) {
			runtimeID = "r-" + newUUIDv4()
			requestID = newUUIDv4()
			postUncertain = false
		}

		if delay > 0 {
			if opts.OnRetryState != nil && !isCancelled(ctx, opts.CancelCh) {
				opts.OnRetryState(map[string]any{
					"waiting_retry":      true,
					"retry_at":           unixFloat(p.now().Add(delay)),
					"attempt":            curAttempt,
					"next_attempt":       nextAttempt,
					"total_attempts":     totalAttempts,
					"unlimited_attempts": unlimited,
					"retry_kind":         lastRetryKind,
					"gpu":                accel,
				})
			}
			outcome := p.waitForRetry(assignCtx, delay, opts.CancelCh)
			if p.closed.Load() {
				return nil, ErrProviderClosed
			}
			if outcome == "cancel" {
				return nil, ErrAllocationCancelled
			}
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
		}
		if retriesUsed != nil {
			*retriesUsed++
		}
	}
	return nil, errors.New("Google Colab Public API 分配 GPU 失败")
}

// allocateViaPublicAPI allocates a GPU strictly via colaboratory.googleapis.com/v1beta/runtimes
// without ever falling back to /tun/m/assign.
func (p *ColabOneProvider) allocateViaPublicAPI(ctx context.Context, gpu string, opts AllocateOptions) (*ColabOneSessionState, error) {
	accel := strings.ToUpper(strings.TrimSpace(gpu))
	if !supportedGPUs[accel] {
		return nil, ErrUnsupportedGPU
	}

	emitStage(opts.OnStage, "正在准备 Colab Public API 配额项目")
	quotaProject, qErr := p.ensurePublicAPIQuotaProject(ctx, opts.OnLog, false)
	if qErr != nil {
		return nil, qErr
	}
	if isCancelled(ctx, opts.CancelCh) {
		return nil, ErrAllocationCancelled
	}

	shape := ""
	if accel != "G4" && accel != "H100" && accel != "L4" {
		shape = "HIGH_RAM"
	}
	shapeLabel := "默认规格"
	if shape == "HIGH_RAM" {
		shapeLabel = "高内存规格"
	}
	emitStage(opts.OnStage, "正在通过 Public API 分配 "+accel)
	emitLog(opts.OnLog, fmt.Sprintf("向 Google Colab Public API 请求分配 %s GPU（%s）", accel, shapeLabel), "GPU", "info")

	rawProxy := strings.TrimSpace(opts.AssignProxy)
	var proxySpec *ColabOneAssignProxySpec
	var client ColabClient
	var err error
	if rawProxy != "" {
		proxySpec, err = p.parseAssignProxyFn(rawProxy)
		if err != nil {
			return nil, err
		}
	}
	usingAssignProxy := proxySpec != nil
	if usingAssignProxy {
		client, err = p.publicAPIClient(proxySpec.NormalizedURL)
		if err != nil {
			return nil, err
		}
		if closer, ok := client.(io.Closer); ok {
			defer func() { _ = closer.Close() }()
		}
		emitLog(
			opts.OnLog,
			fmt.Sprintf("本次 Public API 分配请求将经由代理（%s），后续连接与推理均不走代理", proxySpec.LogLabel),
			"GPU",
			"info",
		)
	} else {
		client, err = p.publicAPIClient("")
		if err != nil {
			return nil, err
		}
	}
	pubClient, ok := client.(PublicAPIColabClient)
	if !ok {
		return nil, errors.New("当前 Colab 客户端未启用 Public API 协议支持")
	}

	retriesUsed := 0
	result, assignErr := p.assignRuntimePublicAPI(ctx, pubClient, accel, shape, &quotaProject, opts, &retriesUsed, 0, usingAssignProxy)
	if assignErr != nil && shape != "" && httpStatusCode(assignErr) == 400 {
		if p.closed.Load() {
			return nil, ErrProviderClosed
		}
		if isCancelled(ctx, opts.CancelCh) {
			return nil, ErrAllocationCancelled
		}
		emitLog(opts.OnLog, "高内存规格暂不可用，自动切换为默认规格重试分配", "GPU", "warning")
		attemptOffset := retriesUsed + 1
		shape = ""
		result, assignErr = p.assignRuntimePublicAPI(ctx, pubClient, accel, "", &quotaProject, opts, &retriesUsed, attemptOffset, usingAssignProxy)
	}
	if assignErr != nil {
		if errors.Is(assignErr, ErrProviderClosed) || p.closed.Load() {
			return nil, ErrProviderClosed
		}
		if errors.Is(assignErr, ErrAllocationCancelled) {
			return nil, ErrAllocationCancelled
		}
		if errors.Is(assignErr, errPublicAPIIncompleteAssignment) {
			return nil, assignErr
		}
		return nil, errors.New(formatPublicAPIAssignError(p, accel, assignErr, retriesUsed, usingAssignProxy))
	}
	if result == nil || result.RuntimeProxyInfo == nil ||
		strings.TrimSpace(result.RuntimeProxyInfo.URL) == "" ||
		strings.TrimSpace(result.RuntimeProxyInfo.Token) == "" {
		if result != nil && (strings.TrimSpace(result.Endpoint) != "" || strings.TrimSpace(result.RuntimeName) != "") {
			p.bestEffortUnassignOrDelete(result.Endpoint, result.RuntimeName, quotaProject)
		}
		return nil, errPublicAPIIncompleteAssignment
	}

	// Best-effort backfill of canonical Colab tunnel endpoint (e.g. m-s-* or
	// gpu-g4-s-*) via GET /tun/m/assignments matched by proxy URL when Public API
	// omits the COLAB_INTERNAL endpoint field and falls back to client-generated r-*.
	// Retry once briefly to absorb eventual-consistency registration delay.
	resolvedEndpoint := strings.TrimSpace(result.Endpoint)
	if !isCanonicalTunnelEndpoint(resolvedEndpoint) {
		if regClient, rErr := p.regularClient(); rErr == nil && regClient != nil {
			targetURL := normalizedProxyURL(result.RuntimeProxyInfo.URL)
			for probe := 0; probe < 2 && !isCanonicalTunnelEndpoint(resolvedEndpoint); probe++ {
				if probe > 0 {
					if sleepErr := p.sleep(ctx, 300*time.Millisecond); sleepErr != nil {
						break
					}
				}
				if listed, lErr := regClient.ListAssignments(ctx); lErr == nil {
					for _, item := range listed {
						if item.RuntimeProxyInfo != nil && normalizedProxyURL(item.RuntimeProxyInfo.URL) == targetURL && strings.TrimSpace(item.Endpoint) != "" {
							resolvedEndpoint = strings.TrimSpace(item.Endpoint)
							break
						}
					}
				}
			}
		}
	}
	if resolvedEndpoint == "" {
		resolvedEndpoint = strings.TrimPrefix(strings.TrimSpace(result.RuntimeName), "runtimes/")
	}

	info := result.RuntimeProxyInfo
	exp := info.ResolveExpiresAt(p.now())
	var expPtr *time.Time
	if !exp.IsZero() {
		expPtr = &exp
	}
	actualAccel := strings.ToUpper(strings.TrimSpace(result.Accelerator))
	if actualAccel == "" || actualAccel == "NONE" {
		actualAccel = accel
	}
	machineShape := normalizedAssignmentShape(result.MachineShape)
	if result.MachineShape == "" && shape == "HIGH_RAM" {
		machineShape = "HIGH_RAM"
	}

	session := &ColabOneSessionState{
		Name:           "colabone",
		Endpoint:       resolvedEndpoint,
		RuntimeName:    strings.TrimSpace(result.RuntimeName),
		Token:          info.Token,
		URL:            info.URL,
		TokenExpiresAt: expPtr,
		Variant:        "GPU",
		Accelerator:    actualAccel,
		MachineShape:   machineShape,
	}

	if saveErr := p.SaveSession(session, !opts.KeepActive); saveErr != nil {
		p.bestEffortUnassignOrDelete(session.Endpoint, session.RuntimeName, quotaProject)
		return nil, fmt.Errorf("保存实例会话失败，已尝试释放刚分配的实例：%s", truncateRunes(p.safeMessage(saveErr.Error()), 200))
	}
	emitLog(opts.OnLog, fmt.Sprintf("已通过 Public API 保存实例会话与控制令牌：%s", session.Endpoint), "客户端", "info")
	return session, nil
}

// allocateViaWebTakeover snapshots existing assignments, guides the user to
// start a GPU runtime in Colab Web UI, polls GET /tun/m/assignments, and
// natively adopts the newly appeared unmanaged GPU runtime.
func (p *ColabOneProvider) allocateViaWebTakeover(ctx context.Context, opts AllocateOptions) (*ColabOneSessionState, error) {
	if ctx == nil {
		ctx = context.Background()
	}
	client, err := p.regularClient()
	if err != nil {
		return nil, err
	}

	baselineList, err := client.ListAssignments(ctx)
	if err != nil {
		return nil, fmt.Errorf("查询当前 Colab 实例列表失败：%s", truncateRunes(p.safeMessage(err.Error()), 200))
	}
	baseline := make(map[string]bool, len(baselineList))
	baselineURLs := make(map[string]bool, len(baselineList))
	for _, item := range baselineList {
		if ep := strings.TrimSpace(item.Endpoint); ep != "" {
			baseline[ep] = true
		}
		if item.RuntimeProxyInfo != nil {
			if u := normalizedProxyURL(item.RuntimeProxyInfo.URL); u != "" {
				baselineURLs[u] = true
			}
		}
	}
	for ep, sess := range p.SessionsMap() {
		if ep != "" {
			baseline[ep] = true
		}
		if u := normalizedProxyURL(sess.URL); u != "" {
			baselineURLs[u] = true
		}
	}

	email := strings.TrimSpace(opts.AccountEmail)
	if email == "" && p.auth != nil {
		if prof, pErr := p.auth.Profile(ctx); pErr == nil && prof != nil {
			email = strings.TrimSpace(prof["email"])
		}
	}

	emitStage(opts.OnStage, "等待在 Colab 网页版启动 GPU")
	emitLog(opts.OnLog, "已进入网页版开机接管模式，请在浏览器打开 Colab 网页连接任意 GPU，连接成功后客户端会自动接管", "GPU", "info")
	if opts.OnRetryState != nil {
		opts.OnRetryState(map[string]any{
			"waiting_retry":        false,
			"retry_at":             0.0,
			"web_takeover_waiting": true,
			"web_takeover_url":     BuildWebTakeoverURL(opts.WebTakeoverAuthUser),
			"web_takeover_email":   email,
			"allocated":            false,
		})
	}
	defer func() {
		if opts.OnRetryState != nil {
			opts.OnRetryState(map[string]any{
				"web_takeover_waiting": false,
			})
		}
	}()

	pollInterval := p.webTakeoverPollInterval
	if pollInterval <= 0 {
		pollInterval = defaultWebTakeoverPollInterval
	}

	warnedNonGPU := make(map[string]bool)
	for {
		if p.closed.Load() {
			return nil, ErrProviderClosed
		}
		if isCancelled(ctx, opts.CancelCh) {
			return nil, ErrAllocationCancelled
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}

		outcome := p.waitForRetry(ctx, pollInterval, opts.CancelCh)
		if p.closed.Load() {
			return nil, ErrProviderClosed
		}
		if outcome == "cancel" {
			return nil, ErrAllocationCancelled
		}
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}

		currentList, listErr := client.ListAssignments(ctx)
		if listErr != nil {
			if p.closed.Load() {
				return nil, ErrProviderClosed
			}
			if isCancelled(ctx, opts.CancelCh) {
				return nil, ErrAllocationCancelled
			}
			if httpStatusCode(listErr) == 401 || httpStatusCode(listErr) == 403 {
				return nil, fmt.Errorf("Google Colab 授权校验失败（HTTP %d），请在设置中重新登录后重试", httpStatusCode(listErr))
			}
			continue
		}

		sessionsMap := p.SessionsMap()
		managedSet := make(map[string]bool, len(sessionsMap))
		managedByURL := make(map[string]string, len(sessionsMap))
		for ep, sess := range sessionsMap {
			if ep != "" {
				managedSet[ep] = true
			}
			if u := normalizedProxyURL(sess.URL); u != "" {
				managedByURL[u] = ep
			}
		}

		for _, item := range currentList {
			ep := strings.TrimSpace(item.Endpoint)
			if ep == "" || baseline[ep] || managedSet[ep] {
				continue
			}
			if item.RuntimeProxyInfo != nil {
				if u := normalizedProxyURL(item.RuntimeProxyInfo.URL); u != "" && (baselineURLs[u] || managedByURL[u] != "") {
					continue
				}
			}
			if !isGPUListedAssignment(item) {
				if !warnedNonGPU[ep] {
					warnedNonGPU[ep] = true
					emitLog(opts.OnLog, fmt.Sprintf("检测到网页版新启动了非 GPU 运行时（%s），请在 Colab 网页将运行时类型切换为 GPU 后连接", ep), "GPU", "warning")
				}
				continue
			}
			if item.RuntimeProxyInfo == nil || strings.TrimSpace(item.RuntimeProxyInfo.URL) == "" || strings.TrimSpace(item.RuntimeProxyInfo.Token) == "" {
				continue
			}
			accel := normalizedAssignmentAccel(item)
			emitLog(opts.OnLog, fmt.Sprintf("检测到网页版新启动的 %s GPU 实例（%s），开始原生接管", accel, ep), "GPU", "info")
			return p.adoptListedAssignment(item, opts.KeepActive, opts.OnLog)
		}
	}
}

// adoptExternalEndpoint validates and adopts an existing unmanaged external GPU
// runtime on the user's Colab account.
func (p *ColabOneProvider) adoptExternalEndpoint(ctx context.Context, endpoint string, keepActive bool, onLog LogFn) (*ColabOneSessionState, error) {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return nil, ErrMissingEndpoint
	}
	sessionsMap := p.SessionsMap()
	managedByURL := make(map[string]string, len(sessionsMap))
	for owned, sess := range sessionsMap {
		if owned == ep {
			return nil, errors.New("该实例已由本机 ColabOne 接管")
		}
		if u := normalizedProxyURL(sess.URL); u != "" {
			managedByURL[u] = owned
		}
	}
	client, err := p.regularClient()
	if err != nil {
		return nil, err
	}
	listed, err := client.ListAssignments(ctx)
	if err != nil {
		return nil, err
	}
	var target *ListedAssignment
	for i := range listed {
		if strings.TrimSpace(listed[i].Endpoint) == ep {
			target = &listed[i]
			break
		}
	}
	if target == nil {
		return nil, ErrExternalEndpointGone
	}
	if !isGPUListedAssignment(*target) {
		return nil, errors.New("仅支持接管 GPU 实例，当前实例为非 GPU 运行时")
	}
	if target.RuntimeProxyInfo == nil || strings.TrimSpace(target.RuntimeProxyInfo.URL) == "" || strings.TrimSpace(target.RuntimeProxyInfo.Token) == "" {
		return nil, errors.New("该远端实例尚未就绪或缺少连接凭据，请稍后重试")
	}
	if targetURL := normalizedProxyURL(target.RuntimeProxyInfo.URL); targetURL != "" {
		if _, alreadyManaged := managedByURL[targetURL]; alreadyManaged {
			return nil, errors.New("该实例已由本机 ColabOne 接管")
		}
		for owned, sess := range p.SessionsMap() {
			if owned == ep || (strings.TrimSpace(sess.URL) != "" && normalizedProxyURL(sess.URL) == targetURL) {
				return nil, errors.New("该实例已由本机 ColabOne 接管")
			}
		}
	}
	emitLog(onLog, fmt.Sprintf("正在接管已有远端 GPU 实例 %s（%s）", ep, normalizedAssignmentAccel(*target)), "GPU", "info")
	return p.adoptListedAssignment(*target, keepActive, onLog)
}

func (p *ColabOneProvider) adoptListedAssignment(item ListedAssignment, keepActive bool, onLog LogFn) (*ColabOneSessionState, error) {
	ep := strings.TrimSpace(item.Endpoint)
	p.CloseObserver(ep, true)

	info := item.RuntimeProxyInfo
	exp := info.ResolveExpiresAt(p.now())
	var expPtr *time.Time
	if !exp.IsZero() {
		expPtr = &exp
	}
	session := &ColabOneSessionState{
		Name:           "colabone",
		Endpoint:       ep,
		RuntimeName:    strings.TrimSpace(item.RuntimeName),
		Token:          info.Token,
		URL:            info.URL,
		TokenExpiresAt: expPtr,
		Variant:        "GPU",
		Accelerator:    normalizedAssignmentAccel(item),
		MachineShape:   normalizedAssignmentShape(item.MachineShape),
	}
	if err := p.SaveSession(session, !keepActive); err != nil {
		return nil, fmt.Errorf("保存接管实例会话失败：%s", truncateRunes(p.safeMessage(err.Error()), 200))
	}
	emitLog(onLog, fmt.Sprintf("已接管并保存实例会话：%s", session.Endpoint), "客户端", "info")
	return session, nil
}

func (p *ColabOneProvider) bestEffortUnassignOrDelete(endpoint, runtimeName, quotaProject string) {
	client, err := p.regularClient()
	if err != nil || client == nil {
		return
	}
	relCtx, relCancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer relCancel()
	_ = p.unassignOrDeleteRuntime(relCtx, client, endpoint, runtimeName, quotaProject)
}

func (p *ColabOneProvider) unassignOrDeleteRuntime(
	ctx context.Context,
	client ColabClient,
	endpoint string,
	runtimeName string,
	quotaProject string,
) error {
	ep := strings.TrimSpace(endpoint)
	rtName := strings.TrimSpace(runtimeName)
	var tunnelErr error
	if isCanonicalTunnelEndpoint(ep) {
		tunnelErr = client.Unassign(ctx, ep)
		if tunnelErr == nil {
			return nil
		}
	}
	if rtName != "" {
		if pubClient, ok := client.(PublicAPIColabClient); ok {
			qp := strings.TrimSpace(quotaProject)
			if qp == "" {
				qp, _ = p.ensurePublicAPIQuotaProject(ctx, nil, false)
			}
			if delErr := pubClient.DeletePublicRuntime(ctx, rtName, qp); delErr == nil {
				return nil
			} else if tunnelErr == nil {
				return delErr
			}
		}
	}
	if tunnelErr != nil {
		return tunnelErr
	}
	if ep != "" {
		return client.Unassign(ctx, ep)
	}
	return ErrMissingEndpoint
}

func matchListedAssignmentForSession(assignments []ListedAssignment, session *ColabOneSessionState) *ListedAssignment {
	if session == nil {
		return nil
	}
	for i := range assignments {
		if assignments[i].Endpoint == session.Endpoint {
			return &assignments[i]
		}
	}
	if session.URL != "" {
		wantURL := normalizedProxyURL(session.URL)
		for i := range assignments {
			if assignments[i].RuntimeProxyInfo != nil && normalizedProxyURL(assignments[i].RuntimeProxyInfo.URL) == wantURL {
				return &assignments[i]
			}
		}
	}
	return nil
}

func isPublicRuntimeNotFoundError(err error) bool {
	if err == nil {
		return false
	}
	if errors.Is(err, ErrExternalEndpointGone) {
		return true
	}
	if httpStatusCode(err) == http.StatusNotFound {
		return true
	}
	var opErr *colabclient.ColabOnePublicOperationError
	if errors.As(err, &opErr) && opErr != nil {
		// gRPC NOT_FOUND = 5
		if opErr.Code == 5 || strings.EqualFold(strings.TrimSpace(opErr.Reason), "NOT_FOUND") {
			return true
		}
	}
	return false
}

// publicRuntimeExists checks whether a Public API runtime still exists via
// GET /v1beta/runtimes/{id}. It returns (nil, false, nil) ONLY on confirmed
// absence (HTTP 404 / gRPC NOT_FOUND, or when Public API is not applicable).
// All other failures (quota project, 401/403/429/5xx, transport/cancel) return
// a non-nil error so callers never mistake a transient outage for a stopped VM.
func (p *ColabOneProvider) publicRuntimeExists(ctx context.Context, client ColabClient, runtimeName string) (*Assignment, bool, error) {
	rtName := strings.TrimSpace(runtimeName)
	if rtName == "" || client == nil {
		return nil, false, nil
	}
	pubClient, ok := client.(PublicAPIColabClient)
	if !ok {
		return nil, false, nil
	}
	qp, qErr := p.ensurePublicAPIQuotaProject(ctx, nil, false)
	if qErr != nil {
		return nil, false, qErr
	}
	rt, gErr := pubClient.GetPublicRuntime(ctx, rtName, qp)
	if gErr != nil {
		if isPublicRuntimeNotFoundError(gErr) {
			return nil, false, nil
		}
		return nil, false, gErr
	}
	if rt == nil {
		return nil, false, nil
	}
	return rt, true, nil
}

// ProbeExternalRemoteColabOne performs a lightweight zero-kernel Jupyter
// Contents metadata probe (GET content/colabone-boot.json?content=0) to detect
// whether an unobserved external runtime already has ColabOne boot metadata.
func (p *ColabOneProvider) ProbeExternalRemoteColabOne(ctx context.Context, endpoint string) (bool, error) {
	ep := strings.TrimSpace(endpoint)
	if ep == "" {
		return false, ErrMissingEndpoint
	}
	exister, ok := p.contents.(ContentsFileExister)
	if !ok || exister == nil {
		return false, nil
	}
	if ctx == nil {
		ctx = context.Background()
	}
	proxyInfo, err := p.externalProxyInfo(ctx, ep, false)
	if err != nil {
		return false, err
	}
	if proxyInfo == nil || strings.TrimSpace(proxyInfo.url) == "" || strings.TrimSpace(proxyInfo.token) == "" {
		return false, nil
	}
	exists, err := exister.FileExists(ctx, proxyInfo.url, proxyInfo.token, "content/colabone-boot.json")
	if err != nil && (httpStatusCode(err) == 401 || httpStatusCode(err) == 403) {
		if refreshed, rErr := p.externalProxyInfo(ctx, ep, true); rErr == nil && refreshed != nil &&
			strings.TrimSpace(refreshed.url) != "" && strings.TrimSpace(refreshed.token) != "" {
			return exister.FileExists(ctx, refreshed.url, refreshed.token, "content/colabone-boot.json")
		}
	}
	return exists, err
}

func isCanonicalTunnelEndpoint(endpoint string) bool {
	ep := strings.TrimSpace(endpoint)
	return ep != "" && !strings.HasPrefix(ep, "r-")
}

func (p *ColabOneProvider) resolveTunnelEndpoint(ctx context.Context, client ColabClient, session *ColabOneSessionState) string {
	if session == nil {
		return ""
	}
	ep := strings.TrimSpace(session.Endpoint)
	if isCanonicalTunnelEndpoint(ep) || client == nil {
		return ep
	}
	if listed, err := client.ListAssignments(ctx); err == nil {
		if matched := matchListedAssignmentForSession(listed, session); matched != nil {
			if canonical := strings.TrimSpace(matched.Endpoint); canonical != "" {
				return canonical
			}
		}
	}
	return ep
}

func firstNonEmptyString(vals ...string) string {
	for _, v := range vals {
		if trimmed := strings.TrimSpace(v); trimmed != "" {
			return trimmed
		}
	}
	return ""
}
