package controller

import (
	"bytes"
	"context"
	"image/png"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

func TestLocalAPITaskNotificationsWithoutRuntime(t *testing.T) {
	h := newTestHarness(t, false)
	requests := make(chan notifier.ColabOneSystemNotificationRequest, 8)
	h.ctrl.SetSystemNotificationHooks(ColabOneSystemNotificationHooks{
		Supported:       func() bool { return true },
		IsWindowFocused: func() bool { return false },
		Send: func(_ context.Context, req notifier.ColabOneSystemNotificationRequest) error {
			requests <- req
			return nil
		},
	})
	if state := asString(asMap(h.ctrl.Snapshot()["runtime"])["state"]); state != "stopped" {
		t.Fatalf("expected no GPU runtime, got %q", state)
	}

	completed, taskCtx := h.ctrl.startLocalTask("comfyui_run", "fashion-tryon-h3", "API fashion studio", "One image")
	pngBytes := makeTinyTestPNGBytes(t)
	if _, err := h.ctrl.saveLocalTaskOutput(taskCtx, completed.ID, ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "API fashion studio",
		Filename:     "lookbook.png",
		Extension:    "png",
		ProviderName: "OpenAI",
		TaskID:       completed.ID,
	}, pngBytes); err != nil {
		t.Fatalf("save local output: %v", err)
	}

	// Concurrent completion callbacks must publish only one terminal transition.
	var winners atomic.Int32
	var workers sync.WaitGroup
	for i := 0; i < 8; i++ {
		workers.Add(1)
		go func() {
			defer workers.Done()
			if h.ctrl.finishLocalTask(completed.ID, "completed", "Image ready", "") {
				winners.Add(1)
			}
		}()
	}
	workers.Wait()
	if got := winners.Load(); got != 1 {
		t.Fatalf("completion transition count = %d, want 1", got)
	}

	failed, _ := h.ctrl.startLocalTask("comfyui_run", "fashion-tryon-h3", "API fashion studio", "One image")
	if !h.ctrl.finishLocalTask(failed.ID, "failed", "Generation failed", "Provider rejected reference image") {
		t.Fatal("failure transition was not recorded")
	}
	if h.ctrl.finishLocalTask(failed.ID, "completed", "Late result", "") {
		t.Fatal("failed task accepted a late completion")
	}

	cancelled, _ := h.ctrl.startLocalTask("comfyui_run", "fashion-tryon-h3", "API fashion studio", "One image")
	if res, ok := h.ctrl.cancelLocalTask(cancelled.ID); !ok || asString(res["state"]) != "cancelled" {
		t.Fatalf("cancel task: result=%v, found=%v", res, ok)
	}
	if h.ctrl.finishLocalTask(cancelled.ID, "failed", "Late provider error", "cancelled") {
		t.Fatal("cancelled task accepted a late failure")
	}
	directlyCancelled, _ := h.ctrl.startLocalTask("comfyui_run", "fashion-tryon-h3", "API fashion studio", "One image")
	if !h.ctrl.finishLocalTask(directlyCancelled.ID, "cancelled", "Client closed", "") {
		t.Fatal("direct cancellation transition was not recorded")
	}

	received := make(map[string]notifier.ColabOneSystemNotificationRequest)
	deadline := time.NewTimer(3 * time.Second)
	defer deadline.Stop()
	for len(received) < 2 {
		select {
		case req := <-requests:
			if _, exists := received[req.ID]; exists {
				t.Fatalf("duplicate notification %q", req.ID)
			}
			received[req.ID] = req
		case <-deadline.C:
			t.Fatalf("expected success and failure notifications, received %v", received)
		}
	}
	ready, ok := received["output-ready-"+completed.ID]
	if !ok || ready.NavigateTab != "comfy" || !ready.OpenOutputs || ready.Severity != notifier.SeveritySuccess {
		t.Fatalf("invalid success notification: %+v", ready)
	}
	preview, previewErr := png.Decode(bytes.NewReader(ready.ImageBytes))
	if previewErr != nil || ready.ImageMime != "image/png" {
		t.Fatalf("success notification did not attach local preview: mime=%q size=%d", ready.ImageMime, len(ready.ImageBytes))
	}
	if preview.Bounds().Dx() != 24 || preview.Bounds().Dy() != 24 {
		t.Fatalf("unexpected local preview dimensions: %v", preview.Bounds())
	}
	failure, ok := received["output-failed-"+failed.ID]
	if !ok || failure.NavigateTab != "comfy" || failure.Severity != notifier.SeverityError || !strings.Contains(failure.Body, "Provider rejected reference image") {
		t.Fatalf("invalid failure notification: %+v", failure)
	}
	if strings.Contains(failure.Subtitle, "ComfyUI") {
		t.Fatalf("API failure incorrectly describes ComfyUI: %q", failure.Subtitle)
	}
	select {
	case req := <-requests:
		t.Fatalf("unexpected duplicate or cancellation notification: %+v", req)
	case <-time.After(100 * time.Millisecond):
	}
}
