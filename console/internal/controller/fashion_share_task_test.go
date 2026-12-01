package controller

import (
	"context"
	"strings"
	"testing"
)

func TestShareFashionGenerationBindsTaskAndRuntime(t *testing.T) {
	for _, action := range []string{"fashion.model.generate_hero", "fashion.model.generate_views"} {
		t.Run(action, func(t *testing.T) {
			ctrl, provider, vault := newLiveStudioTestController(t, []string{colabOneFashionModelGenCapability, colabOneFashionModelTaskCapability})
			_ = vault.Set("runtime_session", map[string]any{"endpoint": "ep-live-1"})
			taskID := strings.Repeat("a1", 16)
			called := false
			provider.rpcFn = func(_ context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
				called = true
				if method != "POST" || path != "comfyui/fashion/model-generate" || opts.Endpoint != "ep-live-1" {
					t.Fatalf("generation was not pinned to its registered runtime: %s %s %#v", method, path, opts)
				}
				if got := asString(asMap(body)["task_id"]); got != taskID {
					t.Fatalf("remote task ID = %q, want %q", got, taskID)
				}
				if _, exists := asMap(body)["_share_id"]; exists {
					t.Fatal("desktop share scope must not leak into the remote request")
				}
				return map[string]any{"ok": true, "task_id": taskID}, nil
			}
			_, err := ctrl.Command(context.Background(), action, map[string]any{
				"_share_id":         testShareIDA,
				"_share_task_id":    taskID,
				"_share_runtime_id": "ep-live-1",
				"engine":            "colab_qwen21",
				"prompt_expanded":   "A studio fashion model",
				"hero_data_url":     makeTestPNGDataURL(t, 1, 2, 3),
			})
			if err != nil || !called {
				t.Fatalf("generation: called=%v err=%v", called, err)
			}
		})
	}
}

func TestShareFashionGenerationRejectsUntrackedRequests(t *testing.T) {
	for _, tc := range []struct {
		name     string
		taskID   string
		endpoint string
		capable  bool
	}{
		{name: "missing task", endpoint: "ep-live-1", capable: true},
		{name: "invalid task", taskID: strings.Repeat("A", 32), endpoint: "ep-live-1", capable: true},
		{name: "old runtime", taskID: strings.Repeat("a", 32), endpoint: "ep-live-1"},
		{name: "runtime changed", taskID: strings.Repeat("a", 32), endpoint: "ep-other", capable: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			caps := []string{colabOneFashionModelGenCapability}
			if tc.capable {
				caps = append(caps, colabOneFashionModelTaskCapability)
			}
			ctrl, provider, vault := newLiveStudioTestController(t, caps)
			_ = vault.Set("runtime_session", map[string]any{"endpoint": "ep-live-1"})
			_, err := ctrl.Command(context.Background(), "fashion.model.generate_hero", map[string]any{
				"_share_id":         testShareIDA,
				"_share_task_id":    tc.taskID,
				"_share_runtime_id": tc.endpoint,
				"prompt_expanded":   "A studio fashion model",
			})
			if err == nil {
				t.Fatal("expected untracked request to fail before contacting the GPU")
			}
			provider.mu.Lock()
			defer provider.mu.Unlock()
			if len(provider.rpcCalls) != 0 {
				t.Fatalf("untracked request reached the GPU: %#v", provider.rpcCalls)
			}
		})
	}
}
