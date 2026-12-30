package controller

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

const (
	colabOneOneShotRootDirName         = "tmp-one-shot"
	colabOneOneShotMediaStageDirName   = "tmp-one-shot-stage"
	colabOneOneShotMaxMediaItems       = 32
	colabOneOneShotMaxAudioExtractSize = 512 * 1024 * 1024 // 512 MiB
	colabOneOneShotAudioChunkBytes     = 4 * 1024 * 1024   // 4 MiB
	colabOneOneShotMaxStageEntries     = 8
	colabOneOneShotStageTTL            = 30 * time.Minute
)

type colabOneOneShotStagedMedia struct {
	FieldKey string
	Filename string
	FilePath string
}

type colabOneOneShotAudioStage struct {
	mu        sync.Mutex
	cancelled bool
	StageID   string
	Filename  string
	FilePath  string
	TotalSize int64
	Written   int64
	SHA256    string
	UpdatedAt time.Time
}

type colabOneOneShotRun struct {
	ID                string
	WorkflowID        string
	WorkflowName      string
	TargetGPU         string
	AutoRelease       bool
	State             string // waiting_gpu | mounting_drive | uploading | submitting | failed
	Message           string
	Error             string
	CreatedAt         float64
	UpdatedAt         float64
	StartedNewGPU     bool
	Overrides         map[string]any
	Inputs            map[string]string
	RunMeta           map[string]any
	StagedMedia       []colabOneOneShotStagedMedia
	AudioExtractStage *colabOneOneShotAudioStage
	// StagingDir is immutable after job creation; owned and cleaned up by waitAndExecuteOneShot's defer.
	StagingDir string

	cancelCh   chan struct{}
	cancelOnce sync.Once
}

func (r *colabOneOneShotRun) cancel() {
	if r == nil {
		return
	}
	r.cancelOnce.Do(func() {
		if r.cancelCh != nil {
			close(r.cancelCh)
		}
	})
}

func (r *colabOneOneShotRun) isCancelled() bool {
	if r == nil || r.cancelCh == nil {
		return true
	}
	select {
	case <-r.cancelCh:
		return true
	default:
		return false
	}
}

func (r *colabOneOneShotRun) isActive() bool {
	if r == nil {
		return false
	}
	switch r.State {
	case "waiting_gpu", "mounting_drive", "uploading", "submitting":
		return true
	default:
		return false
	}
}

func (r *colabOneOneShotRun) snapshot() map[string]any {
	if r == nil {
		return nil
	}
	return map[string]any{
		"id":              r.ID,
		"workflow_id":     r.WorkflowID,
		"workflow_name":   r.WorkflowName,
		"target_gpu":      r.TargetGPU,
		"auto_release":    r.AutoRelease,
		"state":           r.State,
		"message":         r.Message,
		"error":           r.Error,
		"created_at":      r.CreatedAt,
		"updated_at":      r.UpdatedAt,
		"started_new_gpu": r.StartedNewGPU,
	}
}

func newOneShotHexID() (string, error) {
	var raw [16]byte
	if _, err := rand.Read(raw[:]); err != nil {
		return "", err
	}
	return hex.EncodeToString(raw[:]), nil
}

func (c *ColabOneController) oneShotBaseDir(subdir string) string {
	base := strings.TrimSpace(c.directory)
	if base == "" {
		base = os.TempDir()
	}
	return filepath.Join(base, subdir)
}

func (c *ColabOneController) cleanupAllOneShotTempDirs() {
	base := strings.TrimSpace(c.directory)
	if base == "" {
		return
	}
	_ = os.RemoveAll(filepath.Join(base, colabOneOneShotRootDirName))
	_ = os.RemoveAll(filepath.Join(base, colabOneOneShotMediaStageDirName))
}

func cleanupOneShotDir(dir string) {
	if strings.TrimSpace(dir) == "" {
		return
	}
	_ = os.RemoveAll(dir)
}

func (c *ColabOneController) oneShotSnapshotLocked() map[string]any {
	if c.oneShotRun == nil {
		return nil
	}
	return c.oneShotRun.snapshot()
}

func (c *ColabOneController) hasActiveOneShotAutoReleaseLocked() bool {
	return c.oneShotRun != nil && c.oneShotRun.isActive() && c.oneShotRun.AutoRelease
}

func (c *ColabOneController) consumeOneShotForceDriveLocked() bool {
	forced := c.oneShotForceDrive
	c.oneShotForceDrive = false
	if !forced && c.hasActiveOneShotAutoReleaseLocked() {
		forced = true
	}
	return forced
}

type colabOneHostStartTracker struct {
	done chan struct{}
	err  error
}

func (c *ColabOneController) beginHostStartTrackingLocked() *colabOneHostStartTracker {
	tracker := &colabOneHostStartTracker{
		done: make(chan struct{}),
	}
	c.hostStartTracker = tracker
	return tracker
}

func (c *ColabOneController) finishHostStartTracking(tracker *colabOneHostStartTracker, err error) {
	if tracker == nil {
		return
	}
	tracker.err = err
	c.mu.Lock()
	if c.hostStartTracker == tracker {
		c.hostStartTracker = nil
	}
	c.mu.Unlock()
	close(tracker.done)
}

func (c *ColabOneController) startHostRuntimeOp(
	title string,
	createNew bool,
	gpu string,
	targetGPU string,
	beforeStart func(tracker *colabOneHostStartTracker) error,
) (map[string]any, error) {
	c.mu.Lock()
	assignMode := normalizeColabOneAssignMode(c.settings["assign_mode"])
	webTakeoverAuthUser, _ := normalizeColabOneWebTakeoverAuthUser(c.settings["web_takeover_authuser"])
	accountEmail := ""
	if acctMap := asMap(c.data["account"]); acctMap != nil {
		accountEmail = asTrimmedString(acctMap["email"])
	}
	c.mu.Unlock()
	takeoverURL := buildColabOneWebTakeoverURL(webTakeoverAuthUser)
	if accountEmail == "" && c.vault != nil {
		if profVal, ok := c.vault.Get("google_profile"); ok {
			accountEmail = asTrimmedString(asMap(profVal)["email"])
		}
	}
	meta := map[string]any{
		"kind":              "runtime_start",
		"assign_mode":       assignMode,
		"cancellable":       true,
		"cancelling":        false,
		"waiting_retry":     false,
		"retry_at":          0.0,
		"allocated":         false,
		"gpu":               targetGPU,
		"share_id":          "",
		"share_start_token": "",
	}
	webTakeoverWaiting := assignMode == COLABONE_ASSIGN_MODE_WEB_TAKEOVER && (createNew || len(c.vaultSessions()) == 0)
	if webTakeoverWaiting {
		meta["web_takeover_waiting"] = true
		meta["web_takeover_url"] = takeoverURL
		meta["web_takeover_email"] = accountEmail
	}
	var tracker *colabOneHostStartTracker
	res, err := c.asyncOperationWithDone(
		title,
		func() error {
			return c.Start(c.rootCtx, createNew, gpu)
		},
		meta,
		func() error {
			c.clearPendingShareReleaseOverride()
			c.startCancel.Clear()
			c.mu.Lock()
			if beforeStart == nil && c.oneShotRun != nil && !c.oneShotRun.isActive() {
				// Dismiss stale failed one-shot banner when user starts a fresh manual GPU boot.
				c.oneShotRun = nil
			}
			tracker = c.beginHostStartTrackingLocked()
			c.mu.Unlock()
			if beforeStart != nil {
				if err := beforeStart(tracker); err != nil {
					c.finishHostStartTracking(tracker, err)
					return err
				}
			}
			return nil
		},
		func(err error) {
			c.finishHostStartTracking(tracker, err)
		},
	)
	if err == nil && res != nil && webTakeoverWaiting {
		res["web_takeover_waiting"] = true
		res["web_takeover_url"] = takeoverURL
	}
	return res, err
}

// cancelOneShotLocked cancels any active (or failed) one-shot run and clears c.oneShotRun.
// StagingDir cleanup is NOT performed here because waitAndExecuteOneShot owns and cleans it via defer
// once it exits (preventing os.ReadFile vs os.RemoveAll races).
func (c *ColabOneController) cancelOneShotLocked(onlyWaitingGPU bool) bool {
	job := c.oneShotRun
	if job == nil {
		return false
	}
	if onlyWaitingGPU && job.State != "waiting_gpu" {
		return false
	}
	job.cancel()
	c.oneShotRun = nil
	c.oneShotForceDrive = false
	return true
}

func cancelAndCleanupOneShotStages(stages []*colabOneOneShotAudioStage) {
	for _, st := range stages {
		if st == nil {
			continue
		}
		st.mu.Lock()
		st.cancelled = true
		if st.FilePath != "" {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
		}
		st.mu.Unlock()
	}
}

func (c *ColabOneController) cancelOneShotForAccountSwitchOrClose() {
	var orphanStages []*colabOneOneShotAudioStage
	c.mu.Lock()
	if job := c.oneShotRun; job != nil {
		job.cancel()
		c.oneShotRun = nil
	}
	c.oneShotForceDrive = false
	for id, st := range c.oneShotMediaStages {
		if st != nil {
			orphanStages = append(orphanStages, st)
		}
		delete(c.oneShotMediaStages, id)
	}
	c.mu.Unlock()
	cancelAndCleanupOneShotStages(orphanStages)
}

func (c *ColabOneController) pruneExpiredOneShotMediaStagesLocked(now time.Time) []*colabOneOneShotAudioStage {
	var expired []*colabOneOneShotAudioStage
	for id, st := range c.oneShotMediaStages {
		if st == nil || now.Sub(st.UpdatedAt) > colabOneOneShotStageTTL {
			if st != nil {
				expired = append(expired, st)
			}
			delete(c.oneShotMediaStages, id)
		}
	}
	return expired
}

func (c *ColabOneController) handleOneShotStageMediaChunk(payload map[string]any) (map[string]any, error) {
	if asTrimmedString(payload["_share_id"]) != "" || asTrimmedString(payload["_share_endpoint"]) != "" {
		return nil, errors.New("分享模式不支持即跑即释")
	}
	stageID := strings.TrimSpace(asString(payload["stage_id"]))
	if !reHex32ID.MatchString(stageID) {
		return nil, errors.New("暂存编号不合法")
	}
	rawFname := strings.TrimSpace(asString(payload["filename"]))
	if rawFname == "" {
		rawFname = "media.bin"
	}
	cleanFname := filepath.Base(strings.ReplaceAll(rawFname, "\\", "/"))
	if cleanFname == "." || cleanFname == "/" || cleanFname == "" {
		cleanFname = "media.bin"
	}
	totalSize, okTotal := asExactInt(payload["total_size"])
	if !okTotal || totalSize <= 0 || int64(totalSize) > colabOneOneShotMaxAudioExtractSize {
		return nil, errors.New("单个音视频文件大小超出允许范围（最大 512 MiB）")
	}
	offset, okOffset := asExactInt(payload["offset"])
	if !okOffset || offset < 0 || offset >= totalSize {
		return nil, errors.New("分片偏移量不合法")
	}
	b64 := strings.TrimSpace(asString(payload["data"]))
	if b64 == "" {
		return nil, errors.New("分片内容不能为空")
	}
	chunkBytes, err := base64.StdEncoding.DecodeString(b64)
	if err != nil {
		return nil, errors.New("分片数据编码无效")
	}
	if len(chunkBytes) == 0 || int64(offset)+int64(len(chunkBytes)) > int64(totalSize) {
		return nil, errors.New("分片数据长度超出总大小")
	}

	now := time.Now()
	c.mu.Lock()
	if c.oneShotMediaStages == nil {
		c.oneShotMediaStages = make(map[string]*colabOneOneShotAudioStage)
	}
	expiredStages := c.pruneExpiredOneShotMediaStagesLocked(now)
	st, exists := c.oneShotMediaStages[stageID]
	if !exists {
		if offset != 0 {
			c.mu.Unlock()
			cancelAndCleanupOneShotStages(expiredStages)
			return nil, errors.New("分片写入必须从偏移量 0 开始")
		}
		if len(c.oneShotMediaStages) >= colabOneOneShotMaxStageEntries {
			c.mu.Unlock()
			cancelAndCleanupOneShotStages(expiredStages)
			return nil, errors.New("临时暂存素材数量已达上限，请稍后再试")
		}
		stageDir := filepath.Join(c.oneShotBaseDir(colabOneOneShotMediaStageDirName), stageID)
		filePath := filepath.Join(stageDir, "media.bin")
		st = &colabOneOneShotAudioStage{
			StageID:   stageID,
			Filename:  cleanFname,
			FilePath:  filePath,
			TotalSize: int64(totalSize),
			UpdatedAt: now,
		}
		c.oneShotMediaStages[stageID] = st
	} else {
		if st.TotalSize != int64(totalSize) {
			c.mu.Unlock()
			cancelAndCleanupOneShotStages(expiredStages)
			return nil, errors.New("分片总大小与初始化不一致")
		}
		st.UpdatedAt = now
	}
	c.mu.Unlock()
	cancelAndCleanupOneShotStages(expiredStages)

	// Serialize writes per stage to prevent sparse holes or concurrent partial writes.
	st.mu.Lock()
	defer st.mu.Unlock()

	if st.cancelled {
		return nil, errors.New("暂存素材已取消或过期，请重新选择文件后再试")
	}
	if int64(offset) > st.Written {
		return nil, errors.New("分片偏移量不连续，请重新上传")
	}
	if err := os.MkdirAll(filepath.Dir(st.FilePath), 0o700); err != nil {
		return nil, fmt.Errorf("创建暂存目录失败：%w", err)
	}
	flags := os.O_CREATE | os.O_WRONLY
	if offset == 0 && st.Written == 0 {
		flags |= os.O_TRUNC
	}
	f, err := os.OpenFile(st.FilePath, flags, 0o600)
	if err != nil {
		return nil, fmt.Errorf("写入暂存素材失败：%w", err)
	}
	_, writeErr := f.WriteAt(chunkBytes, int64(offset))
	closeErr := f.Close()
	if writeErr != nil {
		return nil, fmt.Errorf("写入暂存素材失败：%w", writeErr)
	}
	if closeErr != nil {
		return nil, fmt.Errorf("关闭暂存素材失败：%w", closeErr)
	}

	newWritten := int64(offset) + int64(len(chunkBytes))
	if newWritten > st.Written {
		st.Written = newWritten
	}
	c.mu.Lock()
	if cur, ok := c.oneShotMediaStages[stageID]; ok && cur == st {
		cur.UpdatedAt = time.Now()
	}
	c.mu.Unlock()

	return map[string]any{
		"ok":       true,
		"stage_id": stageID,
		"written":  st.Written,
		"complete": st.Written >= st.TotalSize,
	}, nil
}

func (c *ColabOneController) formatOneShotWaitingMessage(gpu string, autoRelease bool) string {
	gpuLabel := strings.ToUpper(strings.TrimSpace(gpu))
	if gpuLabel == "" {
		gpuLabel = "GPU"
	}
	if autoRelease {
		return fmt.Sprintf("等待 %s 就绪后将自动运行工作流，完成后同步云盘并释放", gpuLabel)
	}
	return fmt.Sprintf("等待 %s 就绪后将自动运行工作流（完成后保留 GPU）", gpuLabel)
}

func (c *ColabOneController) handleOneShotStart(ctx context.Context, payload map[string]any) (map[string]any, error) {
	if asTrimmedString(payload["_share_id"]) != "" || asTrimmedString(payload["_share_endpoint"]) != "" {
		return nil, errors.New("分享模式不支持即跑即释")
	}
	if c.comfy == nil {
		return nil, errors.New("ComfyValidator 未配置")
	}
	if delivery, err := colabOneDramaRunDelivery(payload); err != nil {
		return nil, err
	} else if delivery == "h3_1080" {
		return nil, errors.New(colabOneDramaOwnerOnly)
	}
	if colabCreds, ok := c.vault.Get("colab"); !ok || !asBool(colabCreds) {
		return nil, errors.New("请先登录 Google 账号后再使用即跑即释")
	}
	if c.auth == nil || !c.auth.HasDriveScope() {
		return nil, errors.New("即跑即释需要 Google 云盘权限以在释放前保存作品，请先完成 Google 云盘授权")
	}

	rawReq := map[string]any{
		"workflow_id": asString(payload["workflow_id"]),
		"overrides":   asMap(payload["overrides"]),
		"inputs":      asMap(payload["inputs"]),
	}
	if rawReq["overrides"] == nil {
		rawReq["overrides"] = map[string]any{}
	}
	if rawReq["inputs"] == nil {
		rawReq["inputs"] = map[string]any{}
	}
	validatedReq, err := c.comfy.ValidateWorkflowRun(rawReq)
	if err != nil {
		return nil, err
	}
	wfID := asString(validatedReq["workflow_id"])
	overrides := deepCopyMap(asMap(validatedReq["overrides"]))
	if overrides == nil {
		overrides = map[string]any{}
	}
	inputs := make(map[string]string)
	if rawInputs := asMap(validatedReq["inputs"]); rawInputs != nil {
		for k, v := range rawInputs {
			if s := strings.TrimSpace(asString(v)); s != "" {
				inputs[k] = s
			}
		}
	}
	runMeta := deepCopyMap(asMap(payload["_run_meta"]))
	wfName := strings.TrimSpace(asString(payload["workflow_name"]))
	if wfName == "" && runMeta != nil {
		wfName = strings.TrimSpace(asString(runMeta["workflow_name"]))
	}
	if wfName == "" {
		wfName = wfID
	}

	c.mu.Lock()
	if c.oneShotRun != nil && c.oneShotRun.isActive() {
		c.mu.Unlock()
		return nil, errors.New("当前已有等待执行的即跑即释任务，请先取消后再新建")
	}
	targetGPU := asString(c.settings["gpu"])
	c.mu.Unlock()
	if !validColabOneGPUs[targetGPU] {
		return nil, errors.New("默认 GPU 型号不合法，请先在设置中重新选择")
	}

	jobID, err := newOneShotHexID()
	if err != nil {
		return nil, fmt.Errorf("生成任务编号失败：%w", err)
	}
	stagingDir := filepath.Join(c.oneShotBaseDir(colabOneOneShotRootDirName), jobID)
	cleanupOnErr := func() {
		cleanupOneShotDir(stagingDir)
	}

	stagedMedia, err := c.stageOneShotStandardMedia(stagingDir, payload)
	if err != nil {
		cleanupOnErr()
		return nil, err
	}
	audioStage, err := c.claimOneShotAudioStage(stagingDir, asMap(payload["audio_extract_stage"]))
	if err != nil {
		cleanupOnErr()
		return nil, err
	}

	now := nowUnixFloat()
	job := &colabOneOneShotRun{
		ID:                jobID,
		WorkflowID:        wfID,
		WorkflowName:      wfName,
		TargetGPU:         targetGPU,
		AutoRelease:       true,
		State:             "waiting_gpu",
		Message:           c.formatOneShotWaitingMessage(targetGPU, true),
		CreatedAt:         now,
		UpdatedAt:         now,
		Overrides:         overrides,
		Inputs:            inputs,
		RunMeta:           runMeta,
		StagedMedia:       stagedMedia,
		AudioExtractStage: audioStage,
		StagingDir:        stagingDir,
		cancelCh:          make(chan struct{}),
	}

	// Atomically determine whether GPU is already ready, currently starting, or stopped.
	c.mu.Lock()
	if c.oneShotRun != nil && c.oneShotRun.isActive() {
		c.mu.Unlock()
		cleanupOnErr()
		return nil, errors.New("当前已有等待执行的即跑即释任务，请先取消后再新建")
	}
	rt := asMap(c.data["runtime"])
	rtState := asString(rt["state"])
	op := asMap(c.data["operation"])

	// Case 1: GPU became ready just as user clicked -> run directly without re-starting GPU.
	if rtState == "ready" {
		job.StartedNewGPU = false
		if gpuMap := asMap(rt["gpu"]); gpuMap != nil {
			if name := strings.TrimSpace(asString(gpuMap["name"])); name != "" {
				job.TargetGPU = name
			}
		}
		job.State = "submitting"
		job.Message = "GPU 已就绪，正在准备自动运行工作流…"
		initialSnap := job.snapshot()
		c.oneShotRun = job
		c.mu.Unlock()
		c.log("即跑即释已接管当前就绪 GPU，准备运行："+wfName, "ComfyUI", "info")
		if !c.spawn(func() {
			c.waitAndExecuteOneShot(job, nil)
		}) {
			c.mu.Lock()
			if c.oneShotRun == job {
				c.oneShotRun = nil
			}
			c.mu.Unlock()
			cleanupOnErr()
			return nil, errors.New("客户端正在关闭")
		}
		return map[string]any{"ok": true, "one_shot_workflow": initialSnap}, nil
	}

	// Case 2: Host GPU is already starting / queueing -> attach to the in-flight start.
	if op != nil && asString(op["kind"]) == "runtime_start" && !asBool(op["cancelling"]) && asTrimmedString(op["share_id"]) == "" && c.hostStartTracker != nil {
		attachGPU := firstNonEmpty(asString(op["gpu"]), targetGPU)
		job.TargetGPU = attachGPU
		job.StartedNewGPU = false
		job.Message = c.formatOneShotWaitingMessage(attachGPU, true)
		initialSnap := job.snapshot()
		tracker := c.hostStartTracker
		c.oneShotRun = job
		c.oneShotForceDrive = true
		c.mu.Unlock()
		c.log(fmt.Sprintf("已为排队中的 %s 挂载即跑即释工作流：%s", attachGPU, wfName), "ComfyUI", "info")
		if !c.spawn(func() {
			c.waitAndExecuteOneShot(job, tracker)
		}) {
			c.mu.Lock()
			if c.oneShotRun == job {
				c.oneShotRun = nil
				c.oneShotForceDrive = false
			}
			c.mu.Unlock()
			cleanupOnErr()
			return nil, errors.New("客户端正在关闭")
		}
		return map[string]any{"ok": true, "attached": true, "one_shot_workflow": initialSnap}, nil
	}

	// Case 3: Some other operation is running (release, drive connect, share GPU start, cancelling start).
	if op != nil {
		c.mu.Unlock()
		cleanupOnErr()
		return nil, errors.New("请等待当前操作完成后再使用即跑即释")
	}
	curAssignMode := normalizeColabOneAssignMode(c.settings["assign_mode"])
	c.mu.Unlock()

	if curAssignMode == COLABONE_ASSIGN_MODE_WEB_TAKEOVER {
		cleanupOnErr()
		return nil, errors.New("当前 GPU 分配方式为「网页版开机接管」，即跑即释无法自动启动新 GPU；请先在「远端设备」页完成网页开机接管，或在设置中切换为「Public API 直连」或「旧隧道直连」")
	}

	// Case 4: GPU is stopped -> start default GPU and attach the one-shot coordinator.
	job.StartedNewGPU = true
	var tracker *colabOneHostStartTracker
	var initialSnap map[string]any
	_, err = c.startHostRuntimeOp(
		"启动远端 GPU",
		false,
		targetGPU,
		targetGPU,
		func(t *colabOneHostStartTracker) error {
			c.mu.Lock()
			if c.oneShotRun != nil && c.oneShotRun.isActive() {
				c.mu.Unlock()
				return errors.New("当前已有等待执行的即跑即释任务，请先取消后再新建")
			}
			tracker = t
			initialSnap = job.snapshot()
			c.oneShotRun = job
			c.oneShotForceDrive = true
			c.mu.Unlock()
			return nil
		},
	)
	if err != nil {
		c.mu.Lock()
		if c.oneShotRun == job {
			c.oneShotRun = nil
			c.oneShotForceDrive = false
		}
		c.mu.Unlock()
		cleanupOnErr()
		return nil, err
	}

	c.log(fmt.Sprintf("已启动即跑即释：等待默认 GPU (%s) 就绪后运行「%s」，完成后同步云盘并释放", targetGPU, wfName), "ComfyUI", "info")
	if !c.spawn(func() {
		c.waitAndExecuteOneShot(job, tracker)
	}) {
		c.mu.Lock()
		if c.oneShotRun == job {
			c.oneShotRun = nil
			c.oneShotForceDrive = false
		}
		c.mu.Unlock()
		cleanupOnErr()
		return nil, errors.New("客户端正在关闭")
	}
	return map[string]any{"ok": true, "started": true, "one_shot_workflow": initialSnap}, nil
}

func (c *ColabOneController) stageOneShotStandardMedia(stagingDir string, payload map[string]any) ([]colabOneOneShotStagedMedia, error) {
	rawRefs := asAnySlice(payload["draft_media_refs"])
	rawInline := asAnySlice(payload["inline_media"])
	total := len(rawRefs) + len(rawInline)
	if total == 0 {
		return nil, nil
	}
	if total > colabOneOneShotMaxMediaItems {
		return nil, fmt.Errorf("单次即跑即释最多包含 %d 个本地素材文件", colabOneOneShotMaxMediaItems)
	}
	if err := os.MkdirAll(stagingDir, 0o700); err != nil {
		return nil, fmt.Errorf("创建临时素材目录失败：%w", err)
	}

	staged := make([]colabOneOneShotStagedMedia, 0, total)
	seenKeys := make(map[string]bool, total)

	// 1. Copy already-persisted draft media files into isolated staging dir so later draft edits cannot mutate this run.
	for idx, rawItem := range rawRefs {
		item := asMap(rawItem)
		if item == nil {
			return nil, errors.New("草稿素材引用格式不合法")
		}
		fieldKey, err := validateWorkflowDraftFieldKey(item["field_key"])
		if err != nil {
			return nil, err
		}
		sourceWfID, err := validateWorkflowDraftID(item["workflow_id"])
		if err != nil {
			return nil, err
		}
		if seenKeys[fieldKey] {
			continue
		}

		c.persistMu.Lock()
		c.mu.Lock()
		draft := c.workflowDrafts[sourceWfID]
		var meta ColabOneWorkflowDraftMedia
		found := false
		if draft != nil {
			meta, found = draft.Media[fieldKey]
		}
		c.mu.Unlock()
		if !found {
			c.persistMu.Unlock()
			return nil, fmt.Errorf("工作流素材 %s 已丢失，请重新选择后再试", fieldKey)
		}
		if err := ensureSafeDraftDir(c.workflowDraftsDir(), false); err != nil {
			c.persistMu.Unlock()
			return nil, fmt.Errorf("读取工作流草稿素材失败：%w", err)
		}
		if err := ensureSafeDraftDir(c.workflowDraftsMediaDir(), false); err != nil {
			c.persistMu.Unlock()
			return nil, fmt.Errorf("读取工作流草稿素材失败：%w", err)
		}
		mediaPath, _, limit, err := c.resolveDraftMediaPath(meta)
		if err != nil {
			c.persistMu.Unlock()
			return nil, err
		}
		info, err := os.Lstat(mediaPath)
		if err != nil {
			c.persistMu.Unlock()
			return nil, fmt.Errorf("工作流素材 %s 文件已丢失，请重新选择后再试", fieldKey)
		}
		if info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() || info.Size() > limit {
			c.persistMu.Unlock()
			return nil, fmt.Errorf("工作流素材 %s 路径或大小异常，请重新选择后再试", fieldKey)
		}
		f, err := os.Open(mediaPath)
		if err != nil {
			c.persistMu.Unlock()
			return nil, fmt.Errorf("读取工作流草稿素材失败：%w", err)
		}
		fInfo, fStatErr := f.Stat()
		if fStatErr != nil || !fInfo.Mode().IsRegular() || !os.SameFile(info, fInfo) {
			_ = f.Close()
			c.persistMu.Unlock()
			return nil, fmt.Errorf("工作流素材 %s 路径不安全", fieldKey)
		}
		data, readErr := io.ReadAll(io.LimitReader(f, limit+1))
		_ = f.Close()
		c.persistMu.Unlock()
		if readErr != nil {
			return nil, fmt.Errorf("读取工作流草稿素材失败：%w", readErr)
		}
		if int64(len(data)) > limit || (meta.Size > 0 && int64(len(data)) != meta.Size) {
			return nil, fmt.Errorf("工作流素材 %s 大小校验失败，请重新选择后再试", fieldKey)
		}
		if meta.SHA256 != "" {
			sum := sha256.Sum256(data)
			if hex.EncodeToString(sum[:]) != meta.SHA256 {
				return nil, fmt.Errorf("工作流素材 %s 哈希校验失败，请重新选择后再试", fieldKey)
			}
		}
		fname := strings.TrimSpace(meta.Filename)
		if fname == "" {
			fname = filepath.Base(mediaPath)
		}
		destPath := filepath.Join(stagingDir, fmt.Sprintf("draft_%02d.bin", idx))
		if err := os.WriteFile(destPath, data, 0o600); err != nil {
			return nil, fmt.Errorf("暂存草稿素材失败：%w", err)
		}
		seenKeys[fieldKey] = true
		staged = append(staged, colabOneOneShotStagedMedia{
			FieldKey: fieldKey,
			Filename: fname,
			FilePath: destPath,
		})
	}

	// 2. Stage inline base64 media (unsaved pendingUploads).
	for idx, rawItem := range rawInline {
		item := asMap(rawItem)
		if item == nil {
			return nil, errors.New("待上传素材格式不合法")
		}
		fieldKey, err := validateWorkflowDraftFieldKey(item["field_key"])
		if err != nil {
			return nil, err
		}
		if seenKeys[fieldKey] {
			continue
		}
		fname := strings.TrimSpace(asString(item["filename"]))
		b64 := strings.TrimSpace(asString(item["data"]))
		if uploadValidator, ok := c.comfy.(ComfyInputUploadValidator); ok {
			if err := uploadValidator.ValidateInputUpload(fname, b64); err != nil {
				return nil, err
			}
		} else if fname == "" || b64 == "" {
			return nil, errors.New("素材文件名或内容不能为空")
		}
		decoded, err := base64.StdEncoding.DecodeString(b64)
		if err != nil {
			return nil, errors.New("待上传素材编码无效")
		}
		destPath := filepath.Join(stagingDir, fmt.Sprintf("inline_%02d.bin", idx))
		if err := os.WriteFile(destPath, decoded, 0o600); err != nil {
			return nil, fmt.Errorf("暂存待上传素材失败：%w", err)
		}
		seenKeys[fieldKey] = true
		staged = append(staged, colabOneOneShotStagedMedia{
			FieldKey: fieldKey,
			Filename: fname,
			FilePath: destPath,
		})
	}

	return staged, nil
}

func (c *ColabOneController) claimOneShotAudioStage(stagingDir string, raw map[string]any) (*colabOneOneShotAudioStage, error) {
	if raw == nil {
		return nil, nil
	}
	stageID := strings.TrimSpace(asString(raw["stage_id"]))
	if !reHex32ID.MatchString(stageID) {
		return nil, errors.New("声音提取暂存素材编号不合法")
	}
	c.mu.Lock()
	st, ok := c.oneShotMediaStages[stageID]
	if ok {
		delete(c.oneShotMediaStages, stageID)
	}
	c.mu.Unlock()
	if !ok || st == nil {
		return nil, errors.New("声音提取暂存素材不存在或已过期，请重新选择文件后再试")
	}

	st.mu.Lock()
	defer st.mu.Unlock()

	if st.cancelled {
		return nil, errors.New("声音提取暂存素材已取消或过期，请重新选择文件后再试")
	}
	if st.Written < st.TotalSize {
		cleanupOneShotDir(filepath.Dir(st.FilePath))
		return nil, errors.New("声音提取暂存素材未完整写入，请重试")
	}
	fi, statErr := os.Lstat(st.FilePath)
	if statErr != nil || fi.Mode()&os.ModeSymlink != 0 || !fi.Mode().IsRegular() || fi.Size() != st.TotalSize {
		cleanupOneShotDir(filepath.Dir(st.FilePath))
		return nil, errors.New("声音提取暂存素材大小校验失败，请重新选择文件后再试")
	}
	expectedSHA := strings.TrimSpace(asString(raw["sha256"]))
	if expectedSHA != "" {
		if !reWorkflowDraftSHA256.MatchString(expectedSHA) {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, errors.New("声音提取暂存素材校验值格式无效")
		}
		f, openErr := os.Open(st.FilePath)
		if openErr != nil {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, fmt.Errorf("读取声音提取暂存素材失败：%w", openErr)
		}
		h := sha256.New()
		_, hashErr := io.Copy(h, f)
		_ = f.Close()
		if hashErr != nil {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, fmt.Errorf("校验声音提取暂存素材失败：%w", hashErr)
		}
		if hex.EncodeToString(h.Sum(nil)) != expectedSHA {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, errors.New("声音提取暂存素材哈希校验失败，请重新选择文件后再试")
		}
		st.SHA256 = expectedSHA
	}

	if err := os.MkdirAll(stagingDir, 0o700); err != nil {
		cleanupOneShotDir(filepath.Dir(st.FilePath))
		return nil, fmt.Errorf("创建临时素材目录失败：%w", err)
	}
	destPath := filepath.Join(stagingDir, "audio_extract_media.bin")
	if err := os.Rename(st.FilePath, destPath); err != nil {
		// Cross-device fallback: copy then remove.
		src, openErr := os.Open(st.FilePath)
		if openErr != nil {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, fmt.Errorf("读取声音提取暂存素材失败：%w", openErr)
		}
		dst, createErr := os.OpenFile(destPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o600)
		if createErr != nil {
			_ = src.Close()
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, fmt.Errorf("移动声音提取暂存素材失败：%w", createErr)
		}
		_, copyErr := io.Copy(dst, src)
		_ = src.Close()
		_ = dst.Close()
		if copyErr != nil {
			cleanupOneShotDir(filepath.Dir(st.FilePath))
			return nil, fmt.Errorf("复制声音提取暂存素材失败：%w", copyErr)
		}
	}
	cleanupOneShotDir(filepath.Dir(st.FilePath))
	st.FilePath = destPath
	if fname := strings.TrimSpace(asString(raw["filename"])); fname != "" {
		cleanFname := filepath.Base(strings.ReplaceAll(fname, "\\", "/"))
		if cleanFname != "" && cleanFname != "." && cleanFname != "/" {
			st.Filename = cleanFname
		}
	}
	return st, nil
}

func (c *ColabOneController) handleOneShotSetAutoRelease(ctx context.Context, payload map[string]any) (map[string]any, error) {
	if asTrimmedString(payload["_share_id"]) != "" || asTrimmedString(payload["_share_endpoint"]) != "" {
		return nil, errors.New("分享模式不支持即跑即释")
	}
	enabled, ok := isStrictBool(payload["enabled"])
	if !ok {
		return nil, errors.New("自动释放开关参数不合法")
	}
	c.mu.Lock()
	job := c.oneShotRun
	if job != nil && job.isActive() {
		job.AutoRelease = enabled
		job.UpdatedAt = nowUnixFloat()
		if job.State == "waiting_gpu" {
			job.Message = c.formatOneShotWaitingMessage(job.TargetGPU, enabled)
		}
		if !enabled {
			c.oneShotForceDrive = false
		}
		snap := job.snapshot()
		c.mu.Unlock()
		if enabled {
			c.log("已重新开启即跑即释的完成后自动同步并释放 GPU", "ComfyUI", "info")
		} else {
			c.log("已取消即跑即释的完成后自动释放，工作流跑完后将保留 GPU 实例", "ComfyUI", "info")
		}
		return map[string]any{"ok": true, "one_shot_workflow": snap}, nil
	}
	rtReady := asString(asMap(c.data["runtime"])["state"]) == "ready"
	c.mu.Unlock()

	// Seamless handoff: if the workflow was just submitted and transitioned to the active runtime,
	// forward the toggle directly to comfyui.auto_release so the user never hits a race window.
	if rtReady {
		res, err := c.Command(ctx, "comfyui.auto_release", map[string]any{"enabled": enabled})
		if err != nil {
			return nil, err
		}
		return map[string]any{"ok": true, "forwarded": true, "auto_release": res}, nil
	}
	return map[string]any{"ok": true, "one_shot_workflow": nil}, nil
}

func (c *ColabOneController) handleOneShotCancel(payload map[string]any) (map[string]any, error) {
	if asTrimmedString(payload["_share_id"]) != "" || asTrimmedString(payload["_share_endpoint"]) != "" {
		return nil, errors.New("分享模式不支持即跑即释")
	}
	cancelGPU := asBool(payload["cancel_gpu_start"])

	var pendingLogs []pendingActivityLog
	c.mu.Lock()
	hadJob := c.oneShotRun != nil
	wasActive := c.oneShotRun != nil && c.oneShotRun.isActive()
	wfName := ""
	if c.oneShotRun != nil {
		wfName = c.oneShotRun.WorkflowName
	}
	c.cancelOneShotLocked(false)

	gpuCancelled := false
	if cancelGPU {
		op := asMap(c.data["operation"])
		if op != nil && asString(op["kind"]) == "runtime_start" && asBool(op["cancellable"]) && asTrimmedString(op["share_id"]) == "" {
			nextOp := deepCopyMap(op)
			cancelTitle := "正在取消 GPU 分配"
			if asBool(op["allocated"]) {
				cancelTitle = "正在取消启动并释放实例"
			}
			nextOp["title"] = cancelTitle
			nextOp["cancellable"] = false
			nextOp["cancelling"] = true
			nextOp["waiting_retry"] = false
			nextOp["retry_at"] = 0.0
			c.startCancel.Set()
			pendingLogs = c.updateLocked(map[string]any{"operation": nextOp})
			gpuCancelled = true
		}
	}
	c.mu.Unlock()
	c.flushActivityLogs(pendingLogs)

	if wasActive {
		if gpuCancelled {
			c.log("已取消即跑即释任务「"+wfName+"」并停止 GPU 分配", "ComfyUI", "info")
		} else {
			c.log("已取消即跑即释任务「"+wfName+"」（GPU 分配保持继续）", "ComfyUI", "info")
		}
	}
	return map[string]any{
		"ok":            true,
		"cancelled":     hadJob,
		"gpu_cancelled": gpuCancelled,
	}, nil
}

func (c *ColabOneController) updateOneShotJobState(job *colabOneOneShotRun, state, message, errMsg string) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.oneShotRun != job || job.isCancelled() {
		return false
	}
	job.State = state
	job.Message = message
	job.Error = errMsg
	job.UpdatedAt = nowUnixFloat()
	return true
}

func (c *ColabOneController) failOneShotJob(job *colabOneOneShotRun, errMsg string, notifyUser bool) {
	safeErr := truncateRunes(SafeMessage(strings.TrimSpace(errMsg)), 500)
	if safeErr == "" {
		safeErr = "即跑即释自动执行失败"
	}
	var wfName string
	var gpuLabel string
	c.mu.Lock()
	if c.oneShotRun != job || job.isCancelled() {
		c.mu.Unlock()
		return
	}
	job.State = "failed"
	job.Error = safeErr
	job.Message = safeErr
	job.UpdatedAt = nowUnixFloat()
	wfName = job.WorkflowName
	gpuLabel = job.TargetGPU
	c.oneShotForceDrive = false
	c.mu.Unlock()

	c.log("即跑即释未能完成自动启动（"+wfName+"）："+safeErr, "ComfyUI", "error")
	if notifyUser {
		c.notifyOneShotWorkflowFailed(wfName, gpuLabel, safeErr)
	}
}

func (c *ColabOneController) notifyOneShotWorkflowFailed(workflowName, gpuLabel, reason string) {
	loc := c.effectiveNotificationLocale()
	wf := strings.TrimSpace(workflowName)
	if wf == "" {
		wf = notifyLocalePick(loc, "工作流", "工作流", "工作流", "Workflow", "ワークフロー", "워크플로")
	}
	gpu := strings.ToUpper(strings.TrimSpace(gpuLabel))
	if gpu == "" {
		gpu = "GPU"
	}
	title := notifyLocalePick(
		loc,
		fmt.Sprintf("即跑即释未能启动「%s」", wf),
		fmt.Sprintf("即跑即釋未能啟動「%s」", wf),
		fmt.Sprintf("即跑即釋未能啟動「%s」", wf),
		fmt.Sprintf("Run & Release could not start \"%s\"", wf),
		fmt.Sprintf("自動実行＆解放「%s」を開始できませんでした", wf),
		fmt.Sprintf("실행 후 자동 해제 \"%s\" 시작 실패", wf),
	)
	subtitle := notifyLocalePick(
		loc,
		"已保留当前 GPU 实例，请检查原因后手动处理",
		"已保留目前 GPU 執行個體，請檢查原因後手動處理",
		"已保留目前 GPU 實例，請檢查原因後手動處理",
		"GPU instance kept alive; review the error and retry manually",
		"GPU インスタンスは維持されています。原因を確認して手動で対応してください",
		"GPU 인스턴스가 유지되었습니다. 원인을 확인한 뒤 수동으로 진행해 주세요",
	)
	fields := []notifier.ColabOneNotificationField{
		{
			Label: notifyLocalePick(loc, "工作流", "工作流", "工作流", "Workflow", "ワークフロー", "워크플로"),
			Value: wf,
		},
		{
			Label: "GPU",
			Value: gpu,
		},
		{
			Label: notifyLocalePick(loc, "原因", "原因", "原因", "Reason", "原因", "원인"),
			Value: reason,
		},
	}
	c.emitNotificationEvent(notifier.ColabOneNotificationEvent{
		ID:          fmt.Sprintf("one-shot-failed-%d", time.Now().UnixNano()),
		Kind:        notifier.EventOutputFailed,
		Category:    notifier.CategoryAlert,
		Severity:    notifier.SeverityError,
		DedupeKey:   "one_shot.failed:" + wf + ":" + truncateRunes(reason, 80),
		Title:       title,
		Subtitle:    subtitle,
		Body:        reason,
		Fields:      fields,
		NavigateTab: "comfy",
		Locale:      loc,
	})
}

// mountColabDriveFSSilentlyForOneShot attempts an unattended Colab DriveFS mount without
// touching controller.data["operation"] or auth_url, and aborts immediately if interactive
// browser OAuth is unexpectedly requested.
func (c *ColabOneController) mountColabDriveFSSilentlyForOneShot(ctx context.Context, ep string) bool {
	if c.provider == nil {
		return false
	}
	authorized, _, err := c.provider.CheckColabDriveFSAuth(ctx, ep)
	if err != nil || !authorized {
		return false
	}
	accountEmail := ""
	if profVal, ok := c.vault.Get("google_profile"); ok {
		accountEmail = asTrimmedString(asMap(profVal)["email"])
	}
	if accountEmail == "" {
		c.mu.Lock()
		accountEmail = asTrimmedString(asMap(c.data["account"])["email"])
		c.mu.Unlock()
	}

	localCancel := NewColabOneEvent()
	mountCtx, cancelMount := context.WithCancel(ctx)
	defer cancelMount()

	mountRes, err := c.provider.MountColabDriveFS(mountCtx, ColabOneDriveMountOptions{
		Endpoint:     ep,
		AccountEmail: accountEmail,
		OnAuthURL: func(u string) {
			if strings.TrimSpace(u) != "" {
				// Never block unattended execution waiting for interactive browser consent.
				localCancel.Set()
				cancelMount()
			}
		},
		OnLog:       c.logFunc(),
		CancelEvent: localCancel,
	})
	if err != nil || localCancel.IsSet() || mountRes == nil {
		return false
	}
	rawInfo, connErr := c.remote(ctx, "POST", "drive/connect", nil, ep, 180*time.Second)
	if connErr != nil {
		return false
	}
	info := asMap(rawInfo)
	if info == nil || !asBool(info["connected"]) {
		return false
	}
	_ = c.RefreshRemote(ctx, ep)
	return c.isActiveDriveConnected(ep)
}

func (c *ColabOneController) mountDriveSilentlyForOneShot(ctx context.Context, ep string) bool {
	if c.provider == nil {
		return false
	}
	rcloneConf, driveReason := c.resolveHeadlessRcloneConf(ctx, false)
	if rcloneConf != "" {
		c.log("即跑即释：正在为本次任务自动挂载 Google 云盘 (ColabOne_Drive)", "云盘", "info")
		if err := c.provider.UploadDriveConfig(ctx, rcloneConf, ep); err != nil {
			c.log("即跑即释：上传云盘凭据失败："+SafeMessage(err.Error()), "云盘", "warning")
			return false
		}
		if _, err := c.remote(ctx, "POST", "drive/connect", nil, ep, 180*time.Second); err != nil {
			if isQuotaProjectError(err) && c.auth != nil {
				c.auth.InvalidateDriveQuotaProject()
			}
			c.log("即跑即释：自动挂载 Google 云盘失败："+SafeMessage(err.Error()), "云盘", "warning")
			return false
		}
		_ = c.RefreshRemote(ctx, ep)
		return c.isActiveDriveConnected(ep)
	}
	if driveReason == "gcp_tos_required" || driveReason == "gcp_project_unavailable" {
		return c.mountColabDriveFSSilentlyForOneShot(ctx, ep)
	}
	return false
}

func (c *ColabOneController) ensureDriveConnectedForOneShot(ctx context.Context, job *colabOneOneShotRun, ep string) (proceed bool) {
	if c.isActiveDriveConnected(ep) {
		return true
	}
	if !c.updateOneShotJobState(job, "mounting_drive", "GPU 已就绪，正在自动挂载 Google 云盘…", "") {
		return false
	}
	driveConnected := c.mountDriveSilentlyForOneShot(ctx, ep)
	if job.isCancelled() || c.stop.IsSet() {
		return false
	}
	c.mu.Lock()
	stillWantAutoRelease := job.AutoRelease
	c.mu.Unlock()
	if stillWantAutoRelease && !driveConnected {
		c.failOneShotJob(
			job,
			"GPU 已就绪，但未能自动挂载 Google 云盘（可能需要先完成云盘免弹窗配置或浏览器授权），已保留当前 GPU 实例并暂停自动运行",
			true,
		)
		return false
	}
	return true
}

func (c *ColabOneController) isActiveDriveConnected(ep string) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	rt := c.runtimeForEndpointLocked(ep)
	return asBool(asMap(rt["drive"])["connected"])
}

func (c *ColabOneController) uploadStagedAudioExtract(ctx context.Context, st *colabOneOneShotAudioStage) (string, string, error) {
	if st == nil || strings.TrimSpace(st.FilePath) == "" {
		return "", "", errors.New("声音提取暂存素材无效")
	}
	shaHex := st.SHA256
	if !reWorkflowDraftSHA256.MatchString(shaHex) {
		f, err := os.Open(st.FilePath)
		if err != nil {
			return "", "", fmt.Errorf("读取声音提取素材失败：%w", err)
		}
		h := sha256.New()
		if _, err := io.Copy(h, f); err != nil {
			_ = f.Close()
			return "", "", fmt.Errorf("校验声音提取素材失败：%w", err)
		}
		_ = f.Close()
		shaHex = hex.EncodeToString(h.Sum(nil))
	}
	initResRaw, err := c.handleAudioExtractUploadInit(ctx, map[string]any{
		"filename":   st.Filename,
		"total_size": st.TotalSize,
		"sha256":     shaHex,
	})
	if err != nil {
		return "", "", err
	}
	initRes := asMap(initResRaw)
	if asBool(initRes["already_exists"]) && strings.TrimSpace(asString(initRes["media_input_id"])) != "" {
		return strings.TrimSpace(asString(initRes["media_input_id"])), firstNonEmpty(strings.TrimSpace(asString(initRes["filename"])), st.Filename), nil
	}
	uploadID := strings.TrimSpace(asString(initRes["upload_id"]))
	if uploadID == "" {
		return "", "", errors.New("远端未返回上传编号")
	}
	chunkSize := colabOneOneShotAudioChunkBytes
	if remoteChunk, ok := asInt(initRes["chunk_size"]); ok && remoteChunk >= 512*1024 && remoteChunk <= colabOneOneShotAudioChunkBytes {
		chunkSize = remoteChunk
	}
	f, err := os.Open(st.FilePath)
	if err != nil {
		return "", "", fmt.Errorf("读取声音提取素材失败：%w", err)
	}
	defer func() { _ = f.Close() }()

	buf := make([]byte, chunkSize)
	var offset int64
	for {
		if err := ctx.Err(); err != nil {
			return "", "", err
		}
		n, readErr := f.Read(buf)
		if n > 0 {
			_, err := c.handleAudioExtractUploadChunk(ctx, map[string]any{
				"upload_id": uploadID,
				"offset":    offset,
				"data":      base64.StdEncoding.EncodeToString(buf[:n]),
			})
			if err != nil {
				return "", "", err
			}
			offset += int64(n)
		}
		if errors.Is(readErr, io.EOF) {
			break
		}
		if readErr != nil {
			return "", "", fmt.Errorf("读取声音提取素材失败：%w", readErr)
		}
	}
	finResRaw, err := c.handleAudioExtractUploadFinish(ctx, map[string]any{
		"upload_id": uploadID,
		"sha256":    shaHex,
	})
	if err != nil {
		return "", "", err
	}
	finRes := asMap(finResRaw)
	mid := strings.TrimSpace(asString(finRes["media_input_id"]))
	if mid == "" {
		return "", "", errors.New("声音提取素材上传未返回有效编号")
	}
	return mid, firstNonEmpty(strings.TrimSpace(asString(finRes["filename"])), st.Filename), nil
}

func (c *ColabOneController) waitAndExecuteOneShot(job *colabOneOneShotRun, startTracker *colabOneHostStartTracker) {
	// Sole owner of StagingDir cleanup once this goroutine finishes (zero ReadFile vs RemoveAll race).
	defer cleanupOneShotDir(job.StagingDir)

	runCtx, cancelRun := context.WithCancel(c.rootCtx)
	defer cancelRun()

	// Cancel runCtx immediately whenever the user cancels the one-shot job or app closes.
	watchStop := make(chan struct{})
	defer close(watchStop)
	go func() {
		select {
		case <-job.cancelCh:
			cancelRun()
		case <-c.stop.Chan():
			cancelRun()
		case <-watchStop:
		}
	}()

	// 1. Wait for GPU startup if needed.
	if startTracker != nil {
		select {
		case <-startTracker.done:
		case <-job.cancelCh:
			return
		case <-c.stop.Chan():
			return
		}
		startErr := startTracker.err
		c.mu.Lock()
		stillActive := c.oneShotRun == job && !job.isCancelled()
		c.mu.Unlock()
		if !stillActive {
			return
		}
		if startErr != nil {
			var cancelled *ColabOneOperationCancelled
			if errors.As(startErr, &cancelled) {
				c.mu.Lock()
				if c.oneShotRun == job {
					c.oneShotRun = nil
					c.oneShotForceDrive = false
				}
				c.mu.Unlock()
				c.log("GPU 分配已取消，已同步取消待执行的即跑即释任务："+job.WorkflowName, "ComfyUI", "info")
				return
			}
			// GPU allocation failure already triggers notifyGPUAllocateFailed in Start();
			// avoid sending a duplicate notification here.
			c.failOneShotJob(job, "GPU 启动失败，未能自动运行工作流："+SafeMessage(startErr.Error()), false)
			return
		}
	}

	if job.isCancelled() || c.stop.IsSet() {
		return
	}

	// 2. Verify active host runtime is ready.
	activeEP := c.activeEndpoint()
	c.mu.Lock()
	rt := deepCopyMap(c.runtimeForEndpointLocked(activeEP))
	wantAutoRelease := job.AutoRelease
	c.mu.Unlock()
	if activeEP == "" || asString(rt["state"]) != "ready" {
		c.failOneShotJob(job, "远端 GPU 未处于就绪状态，已取消即跑即释自动运行", true)
		return
	}

	// 3. Ensure Google Drive is connected if auto-release is currently armed.
	if wantAutoRelease {
		if !c.ensureDriveConnectedForOneShot(runCtx, job, activeEP) {
			return
		}
	}

	// 4. Upload staged local media to the newly ready GPU.
	mergedOverrides := deepCopyMap(job.Overrides)
	if mergedOverrides == nil {
		mergedOverrides = map[string]any{}
	}
	mergedInputs := make(map[string]any, len(job.Inputs)+len(job.StagedMedia))
	for k, v := range job.Inputs {
		mergedInputs[k] = v
	}

	if len(job.StagedMedia) > 0 || job.AudioExtractStage != nil {
		if !c.updateOneShotJobState(job, "uploading", "GPU 已就绪，正在上传本地素材到远端 GPU…", "") {
			return
		}
		for idx, item := range job.StagedMedia {
			if job.isCancelled() || c.stop.IsSet() {
				return
			}
			c.updateOneShotJobState(
				job,
				"uploading",
				fmt.Sprintf("正在上传本地素材 (%d/%d)：%s", idx+1, len(job.StagedMedia), item.Filename),
				"",
			)
			rawBytes, err := os.ReadFile(item.FilePath)
			if err != nil {
				c.failOneShotJob(job, fmt.Sprintf("读取暂存素材 %s 失败：%s", item.Filename, err.Error()), true)
				return
			}
			resRaw, err := c.Command(runCtx, "comfyui.input.upload", map[string]any{
				"filename": item.Filename,
				"data":     base64.StdEncoding.EncodeToString(rawBytes),
			})
			if err != nil {
				if job.isCancelled() || c.stop.IsSet() {
					return
				}
				c.failOneShotJob(job, fmt.Sprintf("上传素材 %s 失败：%s", item.Filename, err.Error()), true)
				return
			}
			assetID := strings.TrimSpace(asString(asMap(resRaw)["id"]))
			if assetID == "" {
				c.failOneShotJob(job, fmt.Sprintf("上传素材 %s 未返回有效编号", item.Filename), true)
				return
			}
			mergedInputs[item.FieldKey] = assetID
			delete(mergedOverrides, item.FieldKey)
		}
		if job.AudioExtractStage != nil {
			if job.isCancelled() || c.stop.IsSet() {
				return
			}
			c.updateOneShotJobState(
				job,
				"uploading",
				fmt.Sprintf("正在上传音视频素材：%s", job.AudioExtractStage.Filename),
				"",
			)
			mid, fname, err := c.uploadStagedAudioExtract(runCtx, job.AudioExtractStage)
			if err != nil {
				if job.isCancelled() || c.stop.IsSet() {
					return
				}
				c.failOneShotJob(job, "上传声音提取素材失败："+err.Error(), true)
				return
			}
			mergedOverrides["pipeline.media_input_id"] = mid
			mergedOverrides["pipeline.media_filename"] = fname
		}
	}

	if job.isCancelled() || c.stop.IsSet() {
		return
	}

	// 5. Re-check auto-release & Drive before submitting (covers user toggling auto_release
	//    OFF -> ON while local media was uploading).
	c.mu.Lock()
	wantAutoRelease = job.AutoRelease
	c.mu.Unlock()
	if wantAutoRelease {
		if !c.ensureDriveConnectedForOneShot(runCtx, job, activeEP) {
			return
		}
		c.mu.Lock()
		wantAutoRelease = job.AutoRelease
		c.mu.Unlock()
	}

	if !c.updateOneShotJobState(job, "submitting", "正在提交工作流到远端 GPU…", "") {
		return
	}

	runPayload := map[string]any{
		"workflow_id": job.WorkflowID,
		"overrides":   mergedOverrides,
		"inputs":      mergedInputs,
	}
	if len(job.RunMeta) > 0 {
		runPayload["_run_meta"] = deepCopyMap(job.RunMeta)
	}
	if wantAutoRelease {
		runPayload["auto_release_after_sync"] = true
	}

	runResRaw, err := c.Command(runCtx, "comfyui.run", runPayload)
	if err != nil {
		if job.isCancelled() || c.stop.IsSet() {
			if job.isCancelled() && !c.stop.IsSet() && wantAutoRelease {
				baseCtx := c.rootCtx
				if baseCtx == nil {
					baseCtx = context.Background()
				}
				disarmCtx, disarmCancel := context.WithTimeout(baseCtx, 10*time.Second)
				_, _ = c.Command(disarmCtx, "comfyui.auto_release", map[string]any{"enabled": false})
				disarmCancel()
			}
			return
		}
		c.failOneShotJob(job, "自动提交工作流失败："+err.Error(), true)
		return
	}

	// Reconcile sub-millisecond races during comfyui.run:
	//  (a) User cancelled one-shot while remote POST was already accepted -> cancel remote task & disarm auto-release.
	//  (b) User toggled auto_release OFF during submit -> disarm immediately.
	//  (c) User toggled auto_release ON during submit -> ensure Drive & arm immediately.
	c.mu.Lock()
	cancelledDuringSubmit := job.isCancelled()
	disarmedDuringSubmit := !cancelledDuringSubmit && wantAutoRelease && !job.AutoRelease
	armedDuringSubmit := !cancelledDuringSubmit && !wantAutoRelease && job.AutoRelease
	if c.oneShotRun == job {
		c.oneShotRun = nil
		c.oneShotForceDrive = false
	}
	c.mu.Unlock()

	if cancelledDuringSubmit && !c.stop.IsSet() {
		runRes := asMap(runResRaw)
		tid := strings.TrimSpace(asString(runRes["id"]))
		if tid == "" {
			if tm := asMap(runRes["task"]); tm != nil {
				tid = strings.TrimSpace(asString(tm["id"]))
			}
		}
		if tid != "" {
			_, _ = c.Command(c.rootCtx, "task.cancel", map[string]any{"id": tid})
		}
		if wantAutoRelease {
			_, _ = c.Command(c.rootCtx, "comfyui.auto_release", map[string]any{"enabled": false})
		}
		return
	}
	if disarmedDuringSubmit && !c.stop.IsSet() {
		_, _ = c.Command(c.rootCtx, "comfyui.auto_release", map[string]any{"enabled": false})
	} else if armedDuringSubmit && !c.stop.IsSet() {
		if c.isActiveDriveConnected(activeEP) || c.mountDriveSilentlyForOneShot(c.rootCtx, activeEP) {
			_, _ = c.Command(c.rootCtx, "comfyui.auto_release", map[string]any{"enabled": true})
		} else {
			c.log("即跑即释：任务已提交，但未能自动挂载 Google 云盘，已完成自动释放未生效并保留实例", "云盘", "warning")
		}
	}
	c.log("即跑即释工作流已自动启动执行："+job.WorkflowName, "ComfyUI", "info")
}
