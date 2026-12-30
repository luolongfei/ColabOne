package webconsole

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

func colabOneFashionShareCommand(w *ColabOneWebConsole, shareID, action string, payload map[string]any) *httptest.ResponseRecorder {
	body, _ := json.Marshal(map[string]any{"action": action, "payload": payload})
	req := httptest.NewRequest(http.MethodPost, "/api/share/command", strings.NewReader(string(body)))
	rec := httptest.NewRecorder()
	w.handleShareCommand(rec, req, shareID)
	return rec
}

func TestWorkflowShareFashionGenerationTrackedAndMeteredBeforeResponse(t *testing.T) {
	for _, action := range []string{"fashion.model.generate_hero", "fashion.model.generate_views"} {
		t.Run(action, func(t *testing.T) {
			const shareID = "0123456789ab"
			const runtimeID = "runtime-fashion"
			started := make(chan string, 1)
			cancelled := make(chan string, 1)
			release := make(chan struct{}, 1)
			defer close(release)
			clock := newFakeClock(time.Date(2026, 7, 1, 12, 0, 0, 0, time.UTC))
			wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
				ConfigDir: t.TempDir(), Vault: newMemoryVault(), Now: clock.Now,
				CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
					switch method {
					case "snapshot":
						return `{"runtime":{"state":"ready","id":"runtime-fashion","capabilities":["comfyui_fashion_model_gen_task_id"]}}`, nil
					case "fashion.model.generate_hero", "fashion.model.generate_views":
						if shareAsString(payload["_share_runtime_id"]) != runtimeID {
							return "", errors.New("generation runtime was not pinned")
						}
						taskID := shareAsString(payload["_share_task_id"])
						started <- taskID
						select {
						case <-release:
						case <-ctx.Done():
							return "", ctx.Err()
						}
						return fmt.Sprintf(`{"ok":true,"task_id":%q}`, taskID), nil
					case "task.cancel":
						cancelled <- shareAsString(payload["id"])
						return `{"ok":true}`, nil
					default:
						return "", fmt.Errorf("unexpected bridge method %s", method)
					}
				},
			})
			defer wc.Close()
			wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
				ID: shareID, WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: true, CULimit: 0.1,
			}
			done := make(chan *httptest.ResponseRecorder, 1)
			go func() {
				done <- colabOneFashionShareCommand(wc, shareID, action, map[string]any{
					"engine": "colab_qwen21", "_share_task_id": strings.Repeat("f", 32),
				})
			}()
			var taskID string
			select {
			case taskID = <-started:
			case <-time.After(5 * time.Second):
				t.Fatal("generation did not start")
			}
			if !outputIDRe.MatchString(taskID) || taskID == strings.Repeat("f", 32) {
				t.Fatalf("task ID must be allocated by the host: %q", taskID)
			}
			wc.mu.RLock()
			tracked, found := wc.shareTasks[taskID]
			wc.mu.RUnlock()
			if !found || tracked.ShareID != shareID || tracked.HostRuntimeID != runtimeID || !tracked.FallbackClosed || tracked.FinishedAt != 0 {
				t.Fatalf("generation was not tracked before its response: %+v", tracked)
			}
			tick := ColabOneShareMonitorTick{
				Now: float64(clock.Now().Unix()), LoggedIn: true, Rate: 12,
				RuntimeID: runtimeID, RuntimeState: "ready",
				RunningTasks: []ColabOneShareMonitorTask{{ID: taskID, Kind: "comfyui_fashion_model_gen", State: "running"}},
			}
			wc.OnShareMonitorTick(context.Background(), tick)
			tick.Now += 60
			wc.OnShareMonitorTick(context.Background(), tick)
			select {
			case got := <-cancelled:
				if got != taskID {
					t.Fatalf("quota cancelled the wrong task: %q", got)
				}
			case <-time.After(5 * time.Second):
				t.Fatal("quota did not cancel the running model generation")
			}
			wc.mu.RLock()
			used := wc.workflowShares[shareID].CUUsed
			wfID := wc.shareTasks[taskID].WorkflowID
			wc.mu.RUnlock()
			if used < 0.1 {
				t.Fatalf("host GPU model generation was not billed: %f", used)
			}
			if wfID != "fashion-tryon-h3" {
				t.Fatalf("expected fashion task WorkflowID=%q, got %q", "fashion-tryon-h3", wfID)
			}
			// CU exhaustion must actively cancel the in-flight GPU generation request.
			select {
			case rec := <-done:
				if rec.Code == http.StatusOK {
					t.Fatalf("expected CU-exhausted generation to be cancelled, got 200 body=%s", rec.Body.String())
				}
			case <-time.After(5 * time.Second):
				t.Fatal("CU exhaustion did not cancel the in-flight generation request")
			}
		})
	}
}

func TestWorkflowShareFashionGenerationRejectsLegacyRuntime(t *testing.T) {
	const shareID = "0123456789ab"
	called := false
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			if method == "snapshot" {
				return `{"runtime":{"state":"ready","id":"old-runtime","capabilities":["comfyui_fashion_model_gen"]}}`, nil
			}
			called = true
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID: shareID, WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: true,
	}
	for _, action := range []string{"fashion.model.generate_hero", "fashion.model.generate_views"} {
		res := colabOneFashionShareCommand(wc, shareID, action, map[string]any{"engine": "colab_qwen21"})
		if res.Code != http.StatusBadRequest || !strings.Contains(res.Body.String(), "升级") {
			t.Fatalf("legacy runtime must be rejected: %d %s", res.Code, res.Body.String())
		}
	}
	if called {
		t.Fatal("legacy runtime started an untracked generation")
	}
	for _, task := range wc.shareTasks {
		if task.FinishedAt == 0 {
			t.Fatal("rejected legacy request retained an unfinished task")
		}
	}
}

func TestWorkflowShareFashionGenerationKeepsOwnershipAfterBridgeFailure(t *testing.T) {
	const shareID = "0123456789ab"
	taskID := ""
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(_ context.Context, method string, payload map[string]any) (string, error) {
			if method == "snapshot" {
				return `{"runtime":{"state":"ready","id":"runtime-fashion","capabilities":["comfyui_fashion_model_gen_task_id"]}}`, nil
			}
			taskID = shareAsString(payload["_share_task_id"])
			return "", errors.New("response interrupted")
		},
	})
	defer wc.Close()
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID: shareID, WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: true,
	}
	res := colabOneFashionShareCommand(wc, shareID, "fashion.model.generate_hero", map[string]any{"engine": "colab_qwen21"})
	if res.Code != http.StatusBadRequest {
		t.Fatalf("unexpected interrupted response: %d", res.Code)
	}
	if task := wc.shareTasks[taskID]; task.ShareID != shareID || task.FinishedAt == 0 || !task.FallbackClosed {
		t.Fatalf("remote task ownership was lost after a response failure: %+v", task)
	}
}

func TestWorkflowShareFashionAPIGenerationDoesNotRequireGPUCapability(t *testing.T) {
	const shareID = "0123456789ab"
	called := false
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(_ context.Context, method string, payload map[string]any) (string, error) {
			if method != "fashion.model.generate_hero" || !outputIDRe.MatchString(shareAsString(payload["_share_task_id"])) || payload["_share_runtime_id"] != nil {
				return "", errors.New("API generation unexpectedly requested GPU tracking")
			}
			called = true
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID: shareID, WorkflowIDs: []string{"fashion-tryon-h3"}, AllowExternalAPI: true, CULimit: 1, CUUsed: 1,
	}
	res := colabOneFashionShareCommand(wc, shareID, "fashion.model.generate_hero", map[string]any{"engine": "api_openai"})
	if res.Code != http.StatusOK || !called || len(wc.shareTasks) != 1 {
		t.Fatalf("API generation must remain independent of GPU tracking: %d %s", res.Code, res.Body.String())
	}
	for _, task := range wc.shareTasks {
		if !task.LocalAPI || task.HostRuntimeID != "" || task.FinishedAt == 0 {
			t.Fatalf("API generation has incorrect attribution: %+v", task)
		}
	}
}

func TestWorkflowShareFashionAPIGenerationVisibleAndCancellable(t *testing.T) {
	for _, action := range []string{"fashion.model.generate_hero", "fashion.model.generate_views"} {
		for _, stop := range []string{"task.cancel", "stop_all_pending"} {
			t.Run(action+"/"+stop, func(t *testing.T) {
				const shareID = "0123456789ab"
				var mu sync.Mutex
				taskID, taskState := "", "running"
				started := make(chan struct {
					id  string
					ctx context.Context
				}, 1)
				wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
					ConfigDir: t.TempDir(), Vault: newMemoryVault(),
					CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
						switch method {
						case "snapshot":
							mu.Lock()
							id, state := taskID, taskState
							mu.Unlock()
							var tasks []any
							if id != "" && stop != "stop_all_pending" {
								tasks = append(tasks, map[string]any{
									"id": id, "state": state, "kind": "comfyui_fashion_model_gen", "local_api": true,
								})
							}
							encoded, err := encodeJSONNoEscape(map[string]any{"runtime": map[string]any{"state": "stopped", "tasks": tasks}})
							return string(encoded), err
						case "fashion.model.generate_hero", "fashion.model.generate_views":
							id := shareAsString(payload["_share_task_id"])
							mu.Lock()
							taskID = id
							mu.Unlock()
							started <- struct {
								id  string
								ctx context.Context
							}{id: id, ctx: ctx}
							<-ctx.Done()
							mu.Lock()
							taskState = "cancelled"
							mu.Unlock()
							return "", ctx.Err()
						case "task.cancel":
							mu.Lock()
							defer mu.Unlock()
							if shareAsString(payload["id"]) != taskID {
								return "", errors.New("wrong task was cancelled")
							}
							taskState = "cancelled"
							return `{"ok":true}`, nil
						case "ai.providers.get", "share.guest_config.summary":
							return `{}`, nil
						default:
							return "", fmt.Errorf("unexpected bridge method %s", method)
						}
					},
				})
				defer wc.Close()
				wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
					ID: shareID, WorkflowIDs: []string{"fashion-tryon-h3"}, AllowExternalAPI: true, CULimit: 1, CUUsed: 1,
				}
				done := make(chan *httptest.ResponseRecorder, 1)
				go func() {
					done <- colabOneFashionShareCommand(wc, shareID, action, map[string]any{"engine": "api_openai"})
				}()
				defer wc.cancelShareFashionModelRequests(shareID, true)
				select {
				case request := <-started:
					if !outputIDRe.MatchString(request.id) {
						t.Fatalf("missing API task identity: %q", request.id)
					}
					wc.mu.RLock()
					tracked := wc.shareTasks[request.id]
					wc.mu.RUnlock()
					if tracked.ShareID != shareID || !tracked.LocalAPI || tracked.HostRuntimeID != "" {
						t.Fatalf("API task must be attributed before execution: %+v", tracked)
					}
					wc.cancelShareFashionModelRequests(shareID, false)
					if request.ctx.Err() != nil {
						t.Fatal("GPU-only stop cancelled official API generation")
					}
					if stop == "task.cancel" {
						snapshotResponse := httptest.NewRecorder()
						wc.handleShareSnapshot(snapshotResponse, httptest.NewRequest(http.MethodGet, "/api/share/snapshot", nil), shareID)
						var snapshot map[string]any
						if json.Unmarshal(snapshotResponse.Body.Bytes(), &snapshot) != nil {
							t.Fatalf("invalid guest snapshot: %s", snapshotResponse.Body.String())
						}
						tasks := shareAsSlice(shareAsMap(snapshot["runtime"])["tasks"])
						if len(tasks) != 1 || shareAsString(shareAsMap(tasks[0])["id"]) != request.id || !shareAsBool(shareAsMap(tasks[0])["local_api"]) {
							t.Fatalf("API task missing from guest snapshot: %v", tasks)
						}
						res := colabOneFashionShareCommand(wc, shareID, "task.cancel", map[string]any{"id": request.id})
						if res.Code != http.StatusOK {
							t.Fatalf("guest cancellation failed: %d %s", res.Code, res.Body.String())
						}
					} else {
						if _, err := wc.RunWorkflowShareAction(context.Background(), shareID, ColabOneWorkflowShareActionRequest{Action: "stop_all_tasks"}); err != nil {
							t.Fatalf("pending API generation stop failed: %v", err)
						}
					}
				case <-time.After(5 * time.Second):
					t.Fatal("API generation did not start")
				}
				select {
				case response := <-done:
					if response.Code != http.StatusBadRequest {
						t.Fatalf("cancelled API generation returned success: %d", response.Code)
					}
				case <-time.After(5 * time.Second):
					t.Fatal("API generation was not cancelled")
				}
			})
		}
	}
}

func TestWorkflowShareFashionGenerationStoppedDuringPreflight(t *testing.T) {
	const shareID = "0123456789ab"
	var mu sync.Mutex
	snapshotCalls := 0
	generationCalled := false
	started := make(chan struct{}, 1)
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(), Vault: newMemoryVault(),
		CallBridge: func(ctx context.Context, method string, _ map[string]any) (string, error) {
			switch method {
			case "snapshot":
				mu.Lock()
				snapshotCalls++
				first := snapshotCalls == 1
				mu.Unlock()
				if first {
					started <- struct{}{}
					<-ctx.Done()
					return "", ctx.Err()
				}
				return `{"runtime":{"state":"stopped"}}`, nil
			case "share.guest_config.summary":
				return `{}`, nil
			case "fashion.model.generate_hero":
				mu.Lock()
				generationCalled = true
				mu.Unlock()
				return `{"ok":true}`, nil
			default:
				return "", fmt.Errorf("unexpected bridge method %s", method)
			}
		},
	})
	defer wc.Close()
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID: shareID, WorkflowIDs: []string{"fashion-tryon-h3"}, AllowGPUUse: true,
	}
	done := make(chan *httptest.ResponseRecorder, 1)
	go func() {
		done <- colabOneFashionShareCommand(wc, shareID, "fashion.model.generate_hero", map[string]any{"engine": "colab_qwen21"})
	}()
	defer wc.cancelShareFashionModelRequests(shareID, true)
	select {
	case <-started:
	case <-time.After(5 * time.Second):
		t.Fatal("generation did not enter preflight")
	}
	if _, err := wc.RunWorkflowShareAction(context.Background(), shareID, ColabOneWorkflowShareActionRequest{Action: "stop_all_tasks"}); err != nil {
		t.Fatalf("preflight stop failed: %v", err)
	}
	select {
	case response := <-done:
		if response.Code != http.StatusBadRequest {
			t.Fatalf("stopped preflight returned success: %d", response.Code)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("stop-all did not interrupt generation preflight")
	}
	mu.Lock()
	defer mu.Unlock()
	if generationCalled {
		t.Fatal("generation started after the stop-all request")
	}
}

func TestIsShareGPUTouchingCommandClassification(t *testing.T) {
	gpuCases := []struct {
		action  string
		payload map[string]any
	}{
		{"comfyui.input.upload", nil},
		{"comfyui.run", nil},
		{"runtime.start", nil},
		{"fashion.model.generate_hero", map[string]any{"engine": "colab_qwen21"}},
		{"fashion.model.generate_views", map[string]any{"engine": ""}},
		{"anime.cast.generate_views", map[string]any{"engine": "colab_qwen21"}},
		{"anime.keyframe.generate", map[string]any{"engine": "colab_flux"}},
		{"anime.keyframe.edit", nil},
		{"audio.extract.upload.init", nil},
		{"audio.extract.probe", nil},
		{"audio.extract.sam3_preview", nil},
		{"audio.library.import_output", map[string]any{"output_id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}},
	}
	for _, tc := range gpuCases {
		if !isShareGPUTouchingCommand(tc.action, tc.payload) {
			t.Errorf("expected %s (%v) to be classified as GPU-touching", tc.action, tc.payload)
		}
	}

	nonGPUCases := []struct {
		action  string
		payload map[string]any
	}{
		{"fashion.model.generate_hero", map[string]any{"engine": "API_OPENAI"}},
		{"fashion.model.generate_views", map[string]any{"engine": " api_volcengine "}},
		{"anime.cast.generate_views", map[string]any{"engine": "API_VOLCENGINE"}},
		{"anime.keyframe.generate", map[string]any{"engine": "api_openai"}},
		{"audio.library.import_output", map[string]any{"data": "data:audio/wav;base64,AA=="}},
		{"short_drama.create", map[string]any{"mode": "director"}},
		{"audio.library.list", nil},
	}
	for _, tc := range nonGPUCases {
		if isShareGPUTouchingCommand(tc.action, tc.payload) {
			t.Errorf("expected %s (%v) to be classified as non-GPU", tc.action, tc.payload)
		}
	}
}
