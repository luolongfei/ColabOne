package webconsole

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"strings"
)

type ColabOneShareFashionRequest struct {
	ShareID  string
	LocalAPI bool
	Cancel   context.CancelFunc
	Context  context.Context
}

// Register synchronous generation before its remote request starts so monitor
// ticks can attribute and cancel the task while the HTTP response is pending.
func (w *ColabOneWebConsole) beginShareFashionModelTask(ctx context.Context, shareID, workflowID, runtimeID string, localAPI bool) (context.Context, string, error) {
	var token [16]byte
	if _, err := rand.Read(token[:]); err != nil {
		return nil, "", err
	}
	taskID := hex.EncodeToString(token[:])
	wfID := strings.TrimSpace(workflowID)
	if wfID == "" {
		wfID = "fashion-tryon-h3"
	}
	now := w.now()
	requestCtx, cancel := context.WithCancel(ctx)
	w.mu.Lock()
	rec, exists := w.workflowShares[shareID]
	if w.closed || !exists || rec.RevokedAt > 0 || rec.DeleteRequested {
		w.mu.Unlock()
		cancel()
		return nil, "", errors.New("分享会话已失效")
	}
	var policyErr string
	if localAPI {
		if rec.Paused || !rec.AllowExternalAPI {
			policyErr = "当前分享暂未开放外部官方 API 功能"
		}
		runtimeID = ""
	} else {
		_, policyErr = checkShareGPUAllowed(rec, false, false)
	}
	if policyErr != "" {
		w.mu.Unlock()
		cancel()
		return nil, "", errors.New(policyErr)
	}
	w.pruneShareTasksCapLocked(now)
	w.shareTasks[taskID] = colabOneShareTrackedTask{
		TaskID: taskID, ShareID: shareID, WorkflowID: wfID,
		HostRuntimeID: runtimeID, StartedAt: now.Unix(), FallbackClosed: true,
		LocalAPI: localAPI,
	}
	if w.shareFashionModelRequests == nil {
		w.shareFashionModelRequests = make(map[string]ColabOneShareFashionRequest)
	}
	w.shareFashionModelRequests[taskID] = ColabOneShareFashionRequest{ShareID: shareID, LocalAPI: localAPI, Cancel: cancel, Context: requestCtx}
	w.mu.Unlock()
	if err := w.persistWorkflowShares(); err != nil {
		w.mu.Lock()
		delete(w.shareTasks, taskID)
		delete(w.shareFashionModelRequests, taskID)
		w.mu.Unlock()
		cancel()
		return nil, "", errors.New("保存分享任务失败，请稍后重试")
	}
	return requestCtx, taskID, nil
}

func (w *ColabOneWebConsole) bindShareFashionModelTaskRuntime(taskID, runtimeID string) error {
	if runtimeID == "" {
		return errors.New("无法确认当前算力实例，请稍后重试")
	}
	w.mu.Lock()
	request, pending := w.shareFashionModelRequests[taskID]
	task, exists := w.shareTasks[taskID]
	if !pending || !exists || request.LocalAPI || w.closed {
		w.mu.Unlock()
		return errors.New("分享任务已失效")
	}
	if err := request.Context.Err(); err != nil {
		w.mu.Unlock()
		return err
	}
	task.HostRuntimeID = runtimeID
	w.shareTasks[taskID] = task
	w.mu.Unlock()
	if err := w.persistWorkflowShares(); err != nil {
		return errors.New("保存分享任务失败，请稍后重试")
	}
	return request.Context.Err()
}

func (w *ColabOneWebConsole) finishShareFashionModelTask(taskID string) {
	w.mu.Lock()
	request, pending := w.shareFashionModelRequests[taskID]
	delete(w.shareFashionModelRequests, taskID)
	task, exists := w.shareTasks[taskID]
	if exists && task.FinishedAt == 0 {
		task.FinishedAt = w.now().Unix()
		w.shareTasks[taskID] = task
	}
	w.mu.Unlock()
	if pending {
		request.Cancel()
	}
	if exists {
		// Keep ownership even after an interrupted response: a remote task may
		// still appear in the next monitor tick and must remain cancellable.
		_ = w.persistWorkflowShares()
	}
}

func (w *ColabOneWebConsole) cancelShareFashionModelRequests(shareID string, includeLocalAPI bool) {
	w.mu.RLock()
	var cancels []context.CancelFunc
	for _, request := range w.shareFashionModelRequests {
		if request.ShareID == shareID && (includeLocalAPI || !request.LocalAPI) {
			cancels = append(cancels, request.Cancel)
		}
	}
	w.mu.RUnlock()
	for _, cancel := range cancels {
		cancel()
	}
}

func (w *ColabOneWebConsole) cancelShareFashionModelRequest(shareID, taskID string) bool {
	w.mu.RLock()
	request, exists := w.shareFashionModelRequests[taskID]
	w.mu.RUnlock()
	if !exists || request.ShareID != shareID {
		return false
	}
	request.Cancel()
	return true
}
