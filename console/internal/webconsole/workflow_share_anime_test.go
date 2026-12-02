package webconsole

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func colabOneAnimeShareCommand(w *ColabOneWebConsole, shareID, action string, payload map[string]any) *httptest.ResponseRecorder {
	body, _ := json.Marshal(map[string]any{"action": action, "payload": payload})
	req := httptest.NewRequest(http.MethodPost, "/api/share/command", strings.NewReader(string(body)))
	rec := httptest.NewRecorder()
	w.handleShareCommand(rec, req, shareID)
	return rec
}

func TestWorkflowShareAnimeSecurityGuards(t *testing.T) {
	const shareID = "anime0123456"
	bridgeCalls := 0
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, method string, _ map[string]any) (string, error) {
			bridgeCalls++
			if method == "snapshot" {
				return `{"runtime":{"state":"ready","id":"rt-anime","tasks":[]}}`, nil
			}
			return `{"ok":true}`, nil
		},
	})
	defer wc.Close()

	// Share authorizes anime-drama-2d, WITH AllowGPUUse=false initially.
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID:          shareID,
		WorkflowIDs: []string{"anime-drama-2d"},
		AllowGPUUse: false,
	}

	// 1. Host-only remote disk cache inspection/deletion MUST return 403 for guests even on authorized shares.
	for _, action := range []string{"anime.cache.status", "anime.cache.clear"} {
		rec := colabOneAnimeShareCommand(wc, shareID, action, map[string]any{"groups": []string{"ltx23"}})
		if rec.Code != http.StatusForbidden {
			t.Fatalf("guest %s expected 403, got %d body=%s", action, rec.Code, rec.Body.String())
		}
	}

	// 2. Guest GPU commands MUST be denied when AllowGPUUse=false.
	for _, action := range []string{"anime.cast.generate_views", "anime.keyframe.generate", "anime.keyframe.edit"} {
		rec := colabOneAnimeShareCommand(wc, shareID, action, map[string]any{"prompt": "test"})
		if rec.Code != http.StatusForbidden {
			t.Fatalf("guest %s with AllowGPUUse=false expected 403, got %d body=%s", action, rec.Code, rec.Body.String())
		}
	}
	if bridgeCalls != 0 {
		t.Fatalf("expected 0 bridge calls for blocked guest requests, got %d", bridgeCalls)
	}

	// 3. Even when AllowGPUUse=true, anime.cache.clear remains 403 host-only.
	wc.mu.Lock()
	r := wc.workflowShares[shareID]
	r.AllowGPUUse = true
	wc.workflowShares[shareID] = r
	wc.mu.Unlock()
	if rec := colabOneAnimeShareCommand(wc, shareID, "anime.cache.clear", map[string]any{"groups": []string{"ltx23"}}); rec.Code != http.StatusForbidden {
		t.Fatalf("guest anime.cache.clear with AllowGPUUse=true expected 403, got %d", rec.Code)
	}

	// 4. Old runtime lacking comfyui_anime_gen_task_id capability MUST be rejected for guest anime GPU actions.
	if rec := colabOneAnimeShareCommand(wc, shareID, "anime.keyframe.generate", map[string]any{"prompt": "test"}); rec.Code != http.StatusBadRequest {
		t.Fatalf("expected 400 when runtime lacks comfyui_anime_gen_task_id, got %d body=%s", rec.Code, rec.Body.String())
	}
}

func TestWorkflowShareAnimeGenerationTrackedAndMetered(t *testing.T) {
	const shareID = "anime9876543"
	const runtimeID = "runtime-anime"
	started := make(chan string, 1)
	cancelled := make(chan string, 1)
	release := make(chan struct{}, 1)
	defer close(release)

	clock := newFakeClock(time.Date(2026, 7, 1, 12, 0, 0, 0, time.UTC))
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		Now:       clock.Now,
		CallBridge: func(ctx context.Context, method string, payload map[string]any) (string, error) {
			switch method {
			case "snapshot":
				return `{"runtime":{"state":"ready","id":"runtime-anime","capabilities":["comfyui_anime_gen_task_id"]}}`, nil
			case "anime.keyframe.generate":
				if shareAsString(payload["_share_runtime_id"]) != runtimeID {
					return "", errors.New("anime runtime not pinned")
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
		ID:          shareID,
		WorkflowIDs: []string{"anime-drama-2d"},
		AllowGPUUse: true,
		CULimit:     0.1,
	}

	done := make(chan *httptest.ResponseRecorder, 1)
	go func() {
		done <- colabOneAnimeShareCommand(wc, shareID, "anime.keyframe.generate", map[string]any{
			"prompt": "silver hair anime heroine",
		})
	}()

	var taskID string
	select {
	case taskID = <-started:
	case <-time.After(5 * time.Second):
		t.Fatal("anime keyframe generation did not start")
	}
	if !outputIDRe.MatchString(taskID) {
		t.Fatalf("expected valid host-allocated task ID, got %q", taskID)
	}

	tick := ColabOneShareMonitorTick{
		Now:          float64(clock.Now().Unix()),
		LoggedIn:     true,
		Rate:         12,
		RuntimeID:    runtimeID,
		RuntimeState: "ready",
		RunningTasks: []ColabOneShareMonitorTask{{ID: taskID, Kind: "comfyui_anime_gen", State: "running"}},
	}
	wc.OnShareMonitorTick(context.Background(), tick)
	tick.Now += 60
	wc.OnShareMonitorTick(context.Background(), tick)

	select {
	case got := <-cancelled:
		if got != taskID {
			t.Fatalf("expected quota cancel for %q, got %q", taskID, got)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("quota did not cancel running anime GPU generation")
	}

	wc.mu.RLock()
	used := wc.workflowShares[shareID].CUUsed
	wc.mu.RUnlock()
	if used < 0.1 {
		t.Fatalf("expected guest anime GPU generation CU metering >= 0.1, got %f", used)
	}

	release <- struct{}{}
	select {
	case rec := <-done:
		if rec.Code != http.StatusOK {
			t.Fatalf("expected 200 response after release, got %d body=%s", rec.Code, rec.Body.String())
		}
	case <-time.After(5 * time.Second):
		t.Fatal("anime generation response blocked")
	}
}

func TestWorkflowShareAnimeExternalAPIWithoutGPU(t *testing.T) {
	const shareID = "animeapi0123"
	var sawBridgeCall bool
	wc := NewColabOneWebConsole(ColabOneWebConsoleOptions{
		ConfigDir: t.TempDir(),
		Vault:     newMemoryVault(),
		CallBridge: func(_ context.Context, method string, payload map[string]any) (string, error) {
			if method == "snapshot" {
				t.Fatalf("external API anime action must not probe GPU runtime snapshot")
			}
			sawBridgeCall = true
			if payload["_share_runtime_id"] != nil {
				t.Fatalf("external API anime action must not pin a Colab runtime")
			}
			return `{"ok":true,"views":[]}`, nil
		},
	})
	defer wc.Close()

	// AllowExternalAPI=false -> 403 even for api_volcengine.
	wc.workflowShares[shareID] = colabOneWorkflowShareRecord{
		ID:               shareID,
		WorkflowIDs:      []string{"anime-drama-2d"},
		AllowGPUUse:      false,
		AllowExternalAPI: false,
	}
	if rec := colabOneAnimeShareCommand(wc, shareID, "anime.cast.generate_views", map[string]any{
		"engine": "api_volcengine",
		"prompt": "silver hair anime girl",
	}); rec.Code != http.StatusForbidden {
		t.Fatalf("expected 403 when AllowExternalAPI=false, got %d body=%s", rec.Code, rec.Body.String())
	}

	// AllowExternalAPI=true & AllowGPUUse=false -> 200 zero-GPU API allowed!
	wc.mu.Lock()
	r := wc.workflowShares[shareID]
	r.AllowExternalAPI = true
	wc.workflowShares[shareID] = r
	wc.mu.Unlock()
	if rec := colabOneAnimeShareCommand(wc, shareID, "anime.cast.generate_views", map[string]any{
		"engine": "api_volcengine",
		"prompt": "silver hair anime girl",
	}); rec.Code != http.StatusOK || !sawBridgeCall {
		t.Fatalf("expected 200 for guest anime external API without GPU, got %d body=%s saw=%v", rec.Code, rec.Body.String(), sawBridgeCall)
	}

	// Non-canonical alias ("seedream") must NOT be routed as external API when AllowGPUUse=false.
	sawBridgeCall = false
	if rec := colabOneAnimeShareCommand(wc, shareID, "anime.cast.generate_views", map[string]any{
		"engine": "seedream",
		"prompt": "silver hair anime girl",
	}); rec.Code != http.StatusForbidden || sawBridgeCall {
		t.Fatalf("expected 403 for non-canonical engine alias without GPU, got %d saw=%v body=%s", rec.Code, sawBridgeCall, rec.Body.String())
	}
}
