package controller

import (
	"context"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

type workflowQueueMock404Err struct {
	msg string
}

func (e workflowQueueMock404Err) Error() string       { return e.msg }
func (e workflowQueueMock404Err) HTTPStatusCode() int { return 404 }

func TestWorkflowQueueRunSeedsQueuedTaskActivityAndLogs(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-wfq", "L4", "STANDARD", true)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-wfq",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
		},
		"workflows": []map[string]any{
			{"id": "wf-demo", "name": "Demo Workflow"},
		},
	})

	queuedTaskID := "11111111111111111111111111111111"
	runningTaskID := "22222222222222222222222222222222"

	var (
		mu             sync.Mutex
		nextState      = "queued"
		nextTaskID     = queuedTaskID
		failSnapshot   = true
		remoteSnapshot map[string]any
	)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "comfyui/run":
			res := map[string]any{
				"id":            nextTaskID,
				"kind":          "comfyui_run",
				"model_id":      "wf-demo",
				"state":         nextState,
				"message":       "等待前方任务完成",
				"workflow_name": "Demo Workflow",
				"summary":       "hello world",
			}
			if nextState == "queued" {
				res["queue_position"] = 1
			}
			return res, nil
		case method == "GET" && path == "snapshot":
			if failSnapshot {
				return nil, errors.New("temporary snapshot failure")
			}
			return remoteSnapshot, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	// 1) Queued run with refresh failure still seeds taskActivity with State="queued" and logs queue message.
	res, err := h.ctrl.Command(context.Background(), "comfyui.run", map[string]any{"workflow_id": "wf-demo"})
	if err != nil {
		t.Fatalf("queued comfyui.run failed: %v", err)
	}
	if asString(asMap(res)["state"]) != "queued" {
		t.Fatalf("expected queued response state, got %#v", res)
	}
	h.ctrl.mu.Lock()
	sig, ok := h.ctrl.taskActivity[queuedTaskID]
	h.ctrl.mu.Unlock()
	if !ok || sig.State != "queued" || sig.Kind != "comfyui_run" {
		t.Fatalf("expected seeded taskActivity with state=queued, got ok=%v sig=%+v", ok, sig)
	}
	snap1 := h.ctrl.Snapshot()
	if !snapshotHasLogContaining(snap1, "远端已将 ComfyUI 工作流加入等待队列") {
		t.Fatalf("expected queued log message in activity logs, got %#v", snap1["logs"])
	}

	// 2) Queued run with successful refresh logs the clean queued confirmation message.
	queuedTaskID2 := "33333333333333333333333333333333"
	mu.Lock()
	nextTaskID = queuedTaskID2
	nextState = "queued"
	failSnapshot = false
	remoteSnapshot = map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-wfq",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
			"idle":         map[string]any{"server_time": 1000.0},
			"tasks": []map[string]any{
				{
					"id":             queuedTaskID2,
					"kind":           "comfyui_run",
					"model_id":       "wf-demo",
					"state":          "queued",
					"progress":       0.0,
					"message":        "排队中（第 1 位）",
					"queue_position": 1,
					"created_at":     995.0,
				},
			},
		},
		"models":        []any{},
		"workflows":     []map[string]any{{"id": "wf-demo", "name": "Demo Workflow"}},
		"comfy_outputs": []any{},
	}
	mu.Unlock()

	if _, err := h.ctrl.Command(context.Background(), "comfyui.run", map[string]any{"workflow_id": "wf-demo"}); err != nil {
		t.Fatalf("second queued comfyui.run failed: %v", err)
	}
	snap2 := h.ctrl.Snapshot()
	if !snapshotHasLogContaining(snap2, "远端已将 ComfyUI 工作流加入等待队列") {
		t.Fatalf("expected queued acceptance log message")
	}
	if !snapshotHasLogContaining(snap2, "ComfyUI 工作流：排队中") {
		t.Fatalf("expected taskStatusLabels queued status log, got %#v", snap2["logs"])
	}

	// 3) Transition queued -> running -> completed logs cleanly and emits task notification.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-wfq",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
			"idle":         map[string]any{"server_time": 1010.0},
			"tasks": []map[string]any{
				{
					"id":         queuedTaskID2,
					"kind":       "comfyui_run",
					"model_id":   "wf-demo",
					"state":      "running",
					"progress":   0.2,
					"message":    "正在执行",
					"created_at": 995.0,
					"started_at": 1005.0,
				},
			},
		},
	})
	if !snapshotHasLogContaining(h.ctrl.Snapshot(), "ComfyUI 工作流：进行中") {
		t.Fatalf("expected running transition log")
	}
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-wfq",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
			"idle":         map[string]any{"server_time": 1035.0},
			"tasks": []map[string]any{
				{
					"id":          queuedTaskID2,
					"kind":        "comfyui_run",
					"model_id":    "wf-demo",
					"state":       "completed",
					"progress":    1.0,
					"message":     "生成完成",
					"created_at":  995.0,
					"started_at":  1005.0,
					"finished_at": 1035.0,
				},
			},
		},
	})
	snapDone := h.ctrl.Snapshot()
	if !snapshotHasLogContaining(snapDone, "ComfyUI 工作流：已完成") {
		t.Fatalf("expected completed transition log")
	}

	// 4) Running run (empty state defaults to "running") seeds State="running" and logs accepted message.
	mu.Lock()
	nextTaskID = runningTaskID
	nextState = ""
	failSnapshot = true
	mu.Unlock()
	if _, err := h.ctrl.Command(context.Background(), "comfyui.run", map[string]any{"workflow_id": "wf-demo"}); err != nil {
		t.Fatalf("running comfyui.run failed: %v", err)
	}
	h.ctrl.mu.Lock()
	sigRun, okRun := h.ctrl.taskActivity[runningTaskID]
	h.ctrl.mu.Unlock()
	if !okRun || sigRun.State != "running" {
		t.Fatalf("expected empty state to default to running in taskActivity, got ok=%v sig=%+v", okRun, sigRun)
	}
	if !snapshotHasLogContaining(h.ctrl.Snapshot(), "远端已受理 ComfyUI 工作流任务") {
		t.Fatalf("expected standard accepted log message for running run")
	}
}

func TestWorkflowQueueClearCommandGuardsAndRPC(t *testing.T) {
	h := newTestHarness(t, false)

	// 1) No GPU session -> rejected.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", nil); err == nil || !strings.Contains(err.Error(), "请先启动远端 GPU 实例") {
		t.Fatalf("expected GPU required error without session, got %v", err)
	}

	// 2) Session exists but runtime not ready -> rejected.
	h.provider.addManagedSession("ep-qc", "L4", "STANDARD", true)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state": "starting",
			"id":    "ep-qc",
		},
	})
	if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", nil); err == nil || !strings.Contains(err.Error(), "请先启动远端 GPU 实例") {
		t.Fatalf("expected GPU required error when not ready, got %v", err)
	}

	// 3) Ready remote explicitly lacking comfyui_workflow_queue capability -> upgrade hint.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-qc",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_drive_export"},
		},
	})
	if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", nil); err == nil || !strings.Contains(err.Error(), "热更新") {
		t.Fatalf("expected hot-upgrade hint when capability missing, got %v", err)
	}

	// 4) Legacy remote with empty capabilities returning HTTP 404 -> upgrade hint.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-qc",
			"protocol":     7,
			"capabilities": []any{},
		},
	})
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if method == "POST" && path == "comfyui/queue/clear" {
			return nil, workflowQueueMock404Err{msg: "Not Found"}
		}
		return map[string]any{"ok": true}, nil
	}
	if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", nil); err == nil || !strings.Contains(err.Error(), "热更新") {
		t.Fatalf("expected hot-upgrade hint on 404 route, got %v", err)
	}

	// 5) Ready remote with comfyui_workflow_queue -> invokes POST comfyui/queue/clear with 30s timeout and refreshes.
	var (
		mu              sync.Mutex
		clearCalled     bool
		clearTimeout    time.Duration
		snapshotRefrCnt int
	)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-qc",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
		},
	})
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "comfyui/queue/clear":
			clearCalled = true
			clearTimeout = opts.Timeout
			return map[string]any{
				"ok":            true,
				"cancelled_ids": []any{"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"},
			}, nil
		case method == "GET" && path == "snapshot":
			snapshotRefrCnt++
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-qc",
					"protocol":     7,
					"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
					"comfyui": map[string]any{
						"running":                true,
						"workflow_queue_limit":   10,
						"workflow_queue_pending": 0,
					},
					"tasks": []any{},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	res, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", nil)
	if err != nil {
		t.Fatalf("comfyui.queue.clear failed: %v", err)
	}
	resMap := asMap(res)
	if !asBool(resMap["ok"]) || len(asAnySlice(resMap["cancelled_ids"])) != 2 {
		t.Fatalf("unexpected comfyui.queue.clear result: %#v", res)
	}
	mu.Lock()
	gotCalled := clearCalled
	gotTimeout := clearTimeout
	gotRefr := snapshotRefrCnt
	mu.Unlock()
	if !gotCalled {
		t.Fatalf("expected POST comfyui/queue/clear to be called")
	}
	if gotTimeout != 30*time.Second {
		t.Fatalf("expected 30s timeout for comfyui/queue/clear, got %v", gotTimeout)
	}
	if gotRefr < 1 {
		t.Fatalf("expected RefreshRemote to be triggered after queue clear")
	}
	if !snapshotHasLogContaining(h.ctrl.Snapshot(), "已清空 ComfyUI 工作流等待队列") {
		t.Fatalf("expected queue cleared log message")
	}
}

func TestFilterRunningTasksOrdersQueuedBeforeRunning(t *testing.T) {
	tasks := []map[string]any{
		{"id": "run-1", "state": "running", "kind": "comfyui_run"},
		{"id": "done-1", "state": "completed", "kind": "comfyui_run"},
		{"id": "q-1", "state": "queued", "kind": "comfyui_run", "queue_position": 1},
		nil,
		{"id": "fail-1", "state": "failed", "kind": "comfyui_run"},
		{"id": "q-2", "state": "queued", "kind": "comfyui_run", "queue_position": 2},
		{"id": "cancel-1", "state": "cancelled", "kind": "comfyui_run"},
		{"id": "run-2", "state": "running", "kind": "download"},
	}

	got := filterRunningTasks(tasks)
	wantIDs := []string{"q-1", "q-2", "run-1", "run-2"}
	if len(got) != len(wantIDs) {
		t.Fatalf("filterRunningTasks len = %d, want %d (%#v)", len(got), len(wantIDs), got)
	}
	for i, want := range wantIDs {
		if asString(got[i]["id"]) != want {
			t.Fatalf("filterRunningTasks[%d] id = %q, want %q", i, asString(got[i]["id"]), want)
		}
	}
}

func TestEnrichInstancesActiveTaskPrioritizesRunningOverQueued(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-at", "L4", "STANDARD", true)

	// Only queued task present -> active_task shows queued task kind.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state": "ready",
			"id":    "ep-at",
			"tasks": []map[string]any{
				{"id": "q1", "kind": "comfyui_run", "state": "queued"},
			},
		},
	})
	insts := h.ctrl.enrichInstances(map[string]any{})
	if len(insts) != 1 || asString(insts[0]["active_task"]) != "comfyui_run" {
		t.Fatalf("expected active_task=comfyui_run when only queued task exists, got %#v", insts)
	}

	// Both queued (first) and running (second) present -> running task kind wins.
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state": "ready",
			"id":    "ep-at",
			"tasks": []map[string]any{
				{"id": "q1", "kind": "comfyui_run", "state": "queued"},
				{"id": "r1", "kind": "download", "state": "running"},
			},
		},
	})
	insts2 := h.ctrl.enrichInstances(map[string]any{})
	if len(insts2) != 1 || asString(insts2[0]["active_task"]) != "download" {
		t.Fatalf("expected active_task=download (running) to beat queued, got %#v", insts2)
	}
}

func TestRestoreComfyCanvasWhenReadyStaysAliveWhileTaskQueued(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-cv", "L4", "STANDARD", true)

	var (
		mu             sync.Mutex
		pollCount      int
		canvasRestored bool
	)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "GET" && path == "status":
			pollCount++
			if pollCount < 3 {
				return map[string]any{
					"comfyui": map[string]any{"state": "stopped", "running": false},
					"tasks": []map[string]any{
						{"id": "q-task", "kind": "comfyui_run", "state": "queued"},
					},
				}, nil
			}
			return map[string]any{
				"comfyui": map[string]any{
					"state":   "ready",
					"running": true,
					"canvas":  map[string]any{"enabled": false, "state": "stopped"},
				},
				"tasks": []map[string]any{},
			}, nil
		case method == "POST" && path == "comfyui/canvas/start":
			canvasRestored = true
			return map[string]any{"ok": true}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	h.ctrl.RestoreComfyCanvasWhenReady(context.Background(), map[string]any{"mode": "quick"}, "ep-cv", "q-task", 2*time.Second)

	mu.Lock()
	restored := canvasRestored
	polls := pollCount
	mu.Unlock()
	if !restored || polls < 3 {
		t.Fatalf("expected canvas restore after queued wait, restored=%v polls=%d", restored, polls)
	}
}

func TestResolveTaskElapsedSecondsPrefersStartedAt(t *testing.T) {
	got, ok := resolveTaskElapsedSeconds(map[string]any{
		"created_at":  1000.0,
		"started_at":  1120.0,
		"finished_at": 1155.5,
	}, 1200.0)
	if !ok || got < 35.4 || got > 35.6 {
		t.Fatalf("expected finished_at - started_at = 35.5, got (%v, %v)", got, ok)
	}

	gotExplicit, okExplicit := resolveTaskElapsedSeconds(map[string]any{
		"elapsed_seconds": 12.25,
		"created_at":      1000.0,
		"started_at":      1120.0,
		"finished_at":     1155.5,
	}, 1200.0)
	if !okExplicit || gotExplicit != 12.25 {
		t.Fatalf("expected explicit elapsed_seconds 12.25, got (%v, %v)", gotExplicit, okExplicit)
	}
}

func TestWorkflowQueueClearScopedTaskIDsValidationAndRPC(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-qcs", "L4", "STANDARD", true)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state":        "ready",
			"id":           "ep-qcs",
			"protocol":     7,
			"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
		},
	})

	id1 := "11111111111111111111111111111111"
	id2 := "22222222222222222222222222222222"

	var (
		mu         sync.Mutex
		lastBody   any
		clearCalls int
		refrCalls  int
	)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "POST" && path == "comfyui/queue/clear":
			clearCalls++
			lastBody = body
			return map[string]any{"ok": true, "cancelled_ids": []any{id1, id2}}, nil
		case method == "GET" && path == "snapshot":
			refrCalls++
			return map[string]any{
				"runtime": map[string]any{
					"state":        "ready",
					"id":           "ep-qcs",
					"protocol":     7,
					"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
					"tasks":        []any{},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	// 1) Invalid task_ids payloads are rejected before hitting remote RPC.
	tooMany := make([]string, 33)
	for i := range tooMany {
		tooMany[i] = id1
	}
	for _, badPayload := range []map[string]any{
		{"task_ids": "not-a-slice"},
		{"task_ids": []any{123}},
		{"task_ids": []any{"not-hex-32"}},
		{"task_ids": []string{"ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ"}},
		{"task_ids": tooMany},
	} {
		if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", badPayload); err == nil {
			t.Fatalf("expected validation error for payload %#v", badPayload)
		}
	}
	mu.Lock()
	if clearCalls != 0 {
		t.Fatalf("invalid task_ids should never invoke remote RPC, got %d calls", clearCalls)
	}
	mu.Unlock()

	// 2) Scoped []any with duplicate IDs deduplicates, preserves order, forwards body, and refreshes.
	res, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", map[string]any{
		"task_ids": []any{id1, id2, id1},
	})
	if err != nil {
		t.Fatalf("scoped comfyui.queue.clear ([]any) failed: %v", err)
	}
	if !asBool(asMap(res)["ok"]) {
		t.Fatalf("unexpected scoped clear response: %#v", res)
	}
	mu.Lock()
	bodyMap := asMap(lastBody)
	gotRefr := refrCalls
	mu.Unlock()
	if bodyMap == nil {
		t.Fatalf("expected non-nil request body for scoped clear, got %#v", lastBody)
	}
	gotIDs, ok := bodyMap["task_ids"].([]string)
	if !ok || len(gotIDs) != 2 || gotIDs[0] != id1 || gotIDs[1] != id2 {
		t.Fatalf("expected deduplicated task_ids [%s %s], got %#v", id1, id2, bodyMap["task_ids"])
	}
	if gotRefr < 1 {
		t.Fatalf("expected RefreshRemote after scoped clear")
	}

	// 3) Scoped []string works identically.
	if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", map[string]any{
		"task_ids": []string{id2},
	}); err != nil {
		t.Fatalf("scoped comfyui.queue.clear ([]string) failed: %v", err)
	}
	mu.Lock()
	bodyMap2 := asMap(lastBody)
	mu.Unlock()
	if ids2, ok2 := bodyMap2["task_ids"].([]string); !ok2 || len(ids2) != 1 || ids2[0] != id2 {
		t.Fatalf("expected task_ids [%s], got %#v", id2, bodyMap2)
	}

	// 4) Explicit empty slice sends {"task_ids": []} (scoped no-op, NEVER wipes all queued tasks).
	for _, rawEmpty := range []any{[]string{}, []any{}} {
		if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", map[string]any{
			"task_ids": rawEmpty,
		}); err != nil {
			t.Fatalf("empty task_ids (%T) comfyui.queue.clear failed: %v", rawEmpty, err)
		}
		mu.Lock()
		emptyBody := asMap(lastBody)
		mu.Unlock()
		if emptyBody == nil {
			t.Fatalf("expected non-nil {\"task_ids\": []} body for explicit empty %T, got nil", rawEmpty)
		}
		emptyIDs, okEmpty := emptyBody["task_ids"].([]string)
		if !okEmpty || emptyIDs == nil || len(emptyIDs) != 0 {
			t.Fatalf("expected non-nil empty []string task_ids for %T, got %#v", rawEmpty, emptyBody["task_ids"])
		}
	}

	// 5) Omitted or nil task_ids sends nil body (clears all queued tasks).
	for _, args := range []map[string]any{{}, {"task_ids": nil}} {
		if _, err := h.ctrl.Command(context.Background(), "comfyui.queue.clear", args); err != nil {
			t.Fatalf("unscoped comfyui.queue.clear (%#v) failed: %v", args, err)
		}
		mu.Lock()
		unscopedBody := lastBody
		mu.Unlock()
		if unscopedBody != nil {
			t.Fatalf("expected nil body when task_ids is omitted/nil (%#v), got %#v", args, unscopedBody)
		}
	}
}

func TestTaskCancelRefreshesRemoteSnapshot(t *testing.T) {
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-tc", "L4", "STANDARD", true)
	tid := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state": "ready",
			"id":    "ep-tc",
			"tasks": []map[string]any{
				{"id": tid, "kind": "comfyui_run", "state": "queued", "queue_position": 1},
			},
		},
	})

	var (
		mu          sync.Mutex
		deletePaths []string
		refrCount   int
	)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "DELETE" && path == "tasks/"+tid:
			deletePaths = append(deletePaths, path)
			return map[string]any{
				"ok":   true,
				"task": map[string]any{"id": tid, "state": "cancelled"},
			}, nil
		case method == "GET" && path == "snapshot":
			refrCount++
			return map[string]any{
				"runtime": map[string]any{
					"state": "ready",
					"id":    "ep-tc",
					"tasks": []map[string]any{
						{"id": tid, "kind": "comfyui_run", "state": "cancelled"},
					},
				},
				"models":        []any{},
				"workflows":     []any{},
				"comfy_outputs": []any{},
			}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	res, err := h.ctrl.Command(context.Background(), "task.cancel", map[string]any{"id": tid})
	if err != nil {
		t.Fatalf("task.cancel failed: %v", err)
	}
	if !asBool(asMap(res)["ok"]) {
		t.Fatalf("expected ok=true from task.cancel, got %#v", res)
	}
	mu.Lock()
	gotDeletes := len(deletePaths)
	gotRefr := refrCount
	mu.Unlock()
	if gotDeletes != 1 || gotRefr != 1 {
		t.Fatalf("expected 1 DELETE and 1 snapshot refresh, got deletes=%d refresh=%d", gotDeletes, gotRefr)
	}
	rtTasks := asMapSlice(asMap(h.ctrl.Snapshot()["runtime"])["tasks"])
	if len(rtTasks) != 1 || asString(rtTasks[0]["state"]) != "cancelled" {
		t.Fatalf("expected cached runtime snapshot refreshed to cancelled state, got %#v", rtTasks)
	}
}

func TestCanAutoUpgradeRuntimeBlocksQueuedTasks(t *testing.T) {
	h := newTestHarness(t, false)
	oldRT := func(tasks []map[string]any) map[string]any {
		return map[string]any{
			"id":            "ep-up",
			"state":         "ready",
			"protocol":      1,
			"loaded_model":  "",
			"active_engine": "",
			"public_api":    map[string]any{"enabled": false, "state": "stopped"},
			"comfyui":       map[string]any{"running": false, "state": "stopped"},
			"live_studio":   map[string]any{"running": false, "state": "stopped"},
			"tasks":         tasks,
		}
	}

	if !h.ctrl.canAutoUpgradeRuntime(oldRT(nil), "ep-up") {
		t.Fatalf("expected idle outdated runtime to allow auto-upgrade")
	}
	if h.ctrl.canAutoUpgradeRuntime(oldRT([]map[string]any{
		{"id": "q1", "kind": "comfyui_run", "state": "queued"},
	}), "ep-up") {
		t.Fatalf("expected canAutoUpgradeRuntime=false when a task is queued")
	}
	if h.ctrl.canAutoUpgradeRuntime(oldRT([]map[string]any{
		{"id": "r1", "kind": "comfyui_run", "state": "running"},
	}), "ep-up") {
		t.Fatalf("expected canAutoUpgradeRuntime=false when a task is running")
	}
	if !h.ctrl.canAutoUpgradeRuntime(oldRT([]map[string]any{
		{"id": "c1", "kind": "comfyui_run", "state": "completed"},
		{"id": "x1", "kind": "comfyui_run", "state": "cancelled"},
	}), "ep-up") {
		t.Fatalf("expected canAutoUpgradeRuntime=true when only terminal tasks remain")
	}
}

func TestPrepareRemoteForUpgradeAtomicQueueClearAndRetryDelete(t *testing.T) {
	h := newTestHarness(t, false)
	h.ctrl.upgradePollDelay = 5 * time.Millisecond
	h.provider.addManagedSession("ep-upg", "L4", "STANDARD", true)

	runID := "11111111111111111111111111111111"
	qID := "22222222222222222222222222222222"

	var (
		mu             sync.Mutex
		events         []string
		queueCleared   bool
		deleteAttempts int
		runStopped     bool
	)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		mu.Lock()
		defer mu.Unlock()
		switch {
		case method == "GET" && path == "status":
			tasks := []map[string]any{}
			if !runStopped {
				tasks = append(tasks, map[string]any{"id": runID, "kind": "comfyui_run", "state": "running"})
			}
			if !queueCleared {
				tasks = append(tasks, map[string]any{"id": qID, "kind": "comfyui_run", "state": "queued"})
			}
			return map[string]any{
				"state":        "ready",
				"capabilities": []any{"comfyui", "comfyui_workflow_queue"},
				"tasks":        tasks,
			}, nil
		case method == "POST" && path == "comfyui/queue/clear":
			events = append(events, "POST:"+path)
			queueCleared = true
			return map[string]any{"ok": true, "cancelled_ids": []any{qID}}, nil
		case method == "DELETE" && path == "tasks/"+runID:
			events = append(events, "DELETE:"+path)
			deleteAttempts++
			if deleteAttempts == 1 {
				return nil, errors.New("transient RPC timeout")
			}
			runStopped = true
			return map[string]any{"ok": true}, nil
		case method == "DELETE" && path == "tasks/"+qID:
			events = append(events, "DELETE:"+path)
			return map[string]any{"ok": true}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}

	if _, err := h.ctrl.prepareRemoteForUpgrade(context.Background(), "ep-upg"); err != nil {
		t.Fatalf("prepareRemoteForUpgrade failed: %v", err)
	}

	mu.Lock()
	gotEvents := append([]string(nil), events...)
	gotAttempts := deleteAttempts
	mu.Unlock()

	if len(gotEvents) != 3 ||
		gotEvents[0] != "POST:comfyui/queue/clear" ||
		gotEvents[1] != "DELETE:tasks/"+runID ||
		gotEvents[2] != "DELETE:tasks/"+runID {
		t.Fatalf("expected atomic queue clear followed by retried DELETE of running task only, got %v", gotEvents)
	}
	if gotAttempts != 2 {
		t.Fatalf("expected failed DELETE to be retried cleanly (2 attempts), got %d", gotAttempts)
	}

	// Legacy remote returning 404 on POST comfyui/queue/clear still falls back to DELETE loop cleanly.
	var (
		legacyMu      sync.Mutex
		legacyEvents  []string
		legacyCleared bool
	)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		legacyMu.Lock()
		defer legacyMu.Unlock()
		switch {
		case method == "GET" && path == "status":
			tasks := []map[string]any{}
			if !legacyCleared {
				tasks = append(tasks, map[string]any{"id": qID, "kind": "comfyui_run", "state": "queued"})
			}
			return map[string]any{
				"state": "ready",
				"tasks": tasks,
			}, nil
		case method == "POST" && path == "comfyui/queue/clear":
			legacyEvents = append(legacyEvents, "POST:"+path)
			return nil, workflowQueueMock404Err{msg: "Not Found"}
		case method == "DELETE" && path == "tasks/"+qID:
			legacyEvents = append(legacyEvents, "DELETE:"+path)
			legacyCleared = true
			return map[string]any{"ok": true}, nil
		default:
			return map[string]any{"ok": true}, nil
		}
	}
	if _, err := h.ctrl.prepareRemoteForUpgrade(context.Background(), "ep-upg"); err != nil {
		t.Fatalf("legacy prepareRemoteForUpgrade failed: %v", err)
	}
	legacyMu.Lock()
	gotLegacy := append([]string(nil), legacyEvents...)
	legacyMu.Unlock()
	if len(gotLegacy) != 2 || gotLegacy[0] != "POST:comfyui/queue/clear" || gotLegacy[1] != "DELETE:tasks/"+qID {
		t.Fatalf("expected legacy 404 queue clear fallback to DELETE, got %v", gotLegacy)
	}
}

func TestAutoReleaseNotificationNeverFabricatesSuccessOnFailedOrCancelledTask(t *testing.T) {
	h := newTestHarness(t, false)
	ep := "ep-ar"
	task1ID := "11111111111111111111111111111111"
	task2ID := "22222222222222222222222222222222"
	out1ID := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	out2ID := "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

	workflows := []map[string]any{
		{"id": "wf-batch", "name": "Batch WF"},
	}

	// 1) Already notified as :failed -> must NOT emit duplicate or false EventOutputReady.
	h.ctrl.mu.Lock()
	h.ctrl.notifiedTasks[ep+":"+task2ID+":failed"] = true
	prevRTAlreadyFailed := map[string]any{
		"id":    ep,
		"state": "ready",
		"idle":  map[string]any{"server_time": 2000.0},
		"comfyui": map[string]any{
			"auto_release": map[string]any{
				"state":   "releasing",
				"task_id": task2ID,
				"exported": []any{
					map[string]any{"id": out1ID, "filename": "t1.png", "mime": "image/png", "task_id": task1ID},
				},
			},
		},
		"tasks": []map[string]any{
			{"id": task2ID, "kind": "comfyui_run", "model_id": "wf-batch", "state": "failed", "error": "CUDA OOM"},
		},
	}
	if pn, ok := h.ctrl.buildWorkflowAutoReleaseOutputNotificationLocked(ep, prevRTAlreadyFailed, nil, workflows, "zh-CN"); ok {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected no notification when final batch task was already notified as failed, got %+v", pn)
	}
	delete(h.ctrl.notifiedTasks, ep+":"+task2ID+":failed")

	// 2) Failed final batch task NOT yet notified -> emits EventOutputFailed (NEVER EventOutputReady).
	pnFail, okFail := h.ctrl.buildWorkflowAutoReleaseOutputNotificationLocked(ep, prevRTAlreadyFailed, nil, workflows, "zh-CN")
	if !okFail {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected failed notification for un-notified failed final task")
	}
	if pnFail.event.Kind != notifier.EventOutputFailed {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected EventOutputFailed, got %v (title=%q)", pnFail.event.Kind, pnFail.event.Title)
	}
	if !strings.Contains(pnFail.event.Body, "CUDA OOM") {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected error detail in failed notification body, got %q", pnFail.event.Body)
	}
	if !h.ctrl.notifiedTasks[ep+":"+task2ID+":failed"] || h.ctrl.notifiedTasks[ep+":"+task2ID+":completed"] {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected notifiedTasks recorded under :failed only, got %#v", h.ctrl.notifiedTasks)
	}
	// Calling again is deduped.
	if _, dup := h.ctrl.buildWorkflowAutoReleaseOutputNotificationLocked(ep, prevRTAlreadyFailed, nil, workflows, "zh-CN"); dup {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected second auto-release notification call for failed task to be deduped")
	}
	delete(h.ctrl.notifiedTasks, ep+":"+task2ID+":failed")

	// 3) Cancelled final batch task -> returns false (never emits EventOutputReady).
	prevRTCancelled := map[string]any{
		"id":    ep,
		"state": "ready",
		"comfyui": map[string]any{
			"auto_release": map[string]any{
				"state":   "releasing",
				"task_id": task2ID,
			},
		},
		"tasks": []map[string]any{
			{"id": task2ID, "kind": "comfyui_run", "model_id": "wf-batch", "state": "cancelled"},
		},
	}
	if pn, ok := h.ctrl.buildWorkflowAutoReleaseOutputNotificationLocked(ep, prevRTCancelled, nil, workflows, "zh-CN"); ok {
		h.ctrl.mu.Unlock()
		t.Fatalf("expected no notification for cancelled auto-release task, got %+v", pn)
	}

	// 4) Completed final batch task preserves earlier task's output task_id from prevOutputs and exported entries.
	prevOutputs := []any{
		map[string]any{
			"id":            out1ID,
			"task_id":       task1ID,
			"filename":      "01_earlier.png",
			"mime":          "image/png",
			"workflow_name": "Batch WF",
		},
	}
	prevRTCompleted := map[string]any{
		"id":    ep,
		"state": "ready",
		"idle":  map[string]any{"server_time": 2100.0},
		"comfyui": map[string]any{
			"auto_release": map[string]any{
				"state":   "releasing",
				"task_id": task2ID,
				"exported": []any{
					// Exported entry matching prevOutputs (no task_id) must NOT be stamped with task2ID.
					map[string]any{"id": out1ID, "filename": "01_earlier.png", "mime": "image/png"},
					// Exported entry with explicit task1ID must NOT be overwritten with task2ID.
					map[string]any{"id": "cccccccccccccccccccccccccccccccc", "task_id": task1ID, "filename": "02_earlier.png", "mime": "image/png"},
					// Exported entry belonging to task2ID.
					map[string]any{"id": out2ID, "task_id": task2ID, "filename": "03_final.png", "mime": "image/png"},
				},
			},
		},
		"tasks": []map[string]any{
			{"id": task2ID, "kind": "comfyui_run", "model_id": "wf-batch", "state": "completed", "started_at": 2050.0, "finished_at": 2095.0},
		},
	}
	pnOK, okDone := h.ctrl.buildWorkflowAutoReleaseOutputNotificationLocked(ep, prevRTCompleted, prevOutputs, workflows, "zh-CN")
	h.ctrl.mu.Unlock()
	if !okDone || pnOK.event.Kind != notifier.EventOutputReady {
		t.Fatalf("expected EventOutputReady for completed final task, got ok=%v pn=%+v", okDone, pnOK)
	}
	if pnOK.previewOutputID != out2ID || pnOK.previewFilename != "03_final.png" {
		t.Fatalf("expected preview to reference only task2 output %s, got id=%q file=%q", out2ID, pnOK.previewOutputID, pnOK.previewFilename)
	}
	if !strings.Contains(pnOK.event.Body, "1 件作品") {
		t.Fatalf("expected only task2's 1 output counted (not earlier batch outputs), got body=%q", pnOK.event.Body)
	}
}

func TestCancelledNeverStartedQueuedTaskSuppressesZeroDurationLog(t *testing.T) {
	h := newTestHarness(t, false)
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{
			"state": "ready",
			"id":    "ep-log",
			"idle":  map[string]any{"server_time": 3020.0},
			"tasks": []map[string]any{
				{
					"id":              "11111111111111111111111111111111",
					"kind":            "comfyui_run",
					"state":           "cancelled",
					"message":         "已取消排队",
					"created_at":      3000.0,
					"started_at":      nil,
					"finished_at":     3010.0,
					"elapsed_seconds": 0.0,
				},
				{
					"id":          "22222222222222222222222222222222",
					"kind":        "comfyui_run",
					"state":       "cancelled",
					"message":     "移出等待队列",
					"created_at":  3000.0,
					"finished_at": 3012.0,
				},
				{
					"id":              "33333333333333333333333333333333",
					"kind":            "comfyui_run",
					"state":           "cancelled",
					"message":         "用户中断执行",
					"created_at":      3000.0,
					"started_at":      3005.0,
					"finished_at":     3020.0,
					"elapsed_seconds": 15.0,
				},
				{
					"id":              "44444444444444444444444444444444",
					"kind":            "comfyui_run",
					"state":           "cancelled",
					"message":         "旧版运行中取消",
					"created_at":      3000.0,
					"finished_at":     3012.0,
					"elapsed_seconds": 12.0,
				},
			},
		},
	})

	logs := h.ctrl.activity.Snapshot()
	foundZero := false
	foundUnstarted := false
	foundStarted := false
	foundLegacyRunning := false
	for _, entry := range logs {
		msg := entry.Message
		if strings.Contains(msg, "已取消排队") {
			foundZero = true
			if strings.Contains(msg, "耗时") {
				t.Fatalf("cancelled never-started queued task with elapsed=0 must not log duration: %q", msg)
			}
		}
		if strings.Contains(msg, "移出等待队列") {
			foundUnstarted = true
			if strings.Contains(msg, "耗时") {
				t.Fatalf("cancelled never-started queued task with started_at=nil must not log duration: %q", msg)
			}
		}
		if strings.Contains(msg, "用户中断执行") {
			foundStarted = true
			if !strings.Contains(msg, "耗时 15.0 秒") {
				t.Fatalf("cancelled task that actually ran should still log duration: %q", msg)
			}
		}
		if strings.Contains(msg, "旧版运行中取消") {
			foundLegacyRunning = true
			if !strings.Contains(msg, "耗时 12.0 秒") {
				t.Fatalf("legacy-remote cancelled running task without started_at but with positive elapsed_seconds should still log duration: %q", msg)
			}
		}
	}
	if !foundZero || !foundUnstarted || !foundStarted || !foundLegacyRunning {
		t.Fatalf("expected all 4 cancelled task logs, got zero=%v unstarted=%v started=%v legacy=%v logs=%+v", foundZero, foundUnstarted, foundStarted, foundLegacyRunning, logs)
	}
}

func snapshotHasLogContaining(snap map[string]any, substr string) bool {
	switch logs := snap["logs"].(type) {
	case []ColabOneActivityEntry:
		for _, entry := range logs {
			if strings.Contains(entry.Message, substr) {
				return true
			}
		}
	default:
		for _, entry := range asMapSlice(snap["logs"]) {
			if strings.Contains(asString(entry["message"]), substr) {
				return true
			}
		}
	}
	return false
}
