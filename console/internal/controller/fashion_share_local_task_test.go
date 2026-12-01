package controller

import (
	"context"
	"encoding/base64"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestShareFashionOfficialAPIUsesRegisteredTaskWithoutGPU(t *testing.T) {
	for _, action := range []string{"fashion.model.generate_hero", "fashion.model.generate_views"} {
		t.Run(action, func(t *testing.T) {
			ctrl, _, _ := newLiveStudioTestController(t, nil)
			taskID := strings.Repeat("c3", 16)
			png := base64.StdEncoding.EncodeToString(makeTestPNGBytes(t, 1, 2, 3))
			var calls atomic.Int32
			var registered atomic.Bool
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				calls.Add(1)
				_, _ = io.Copy(io.Discard, r.Body)
				for _, tm := range asMapSlice(asMap(ctrl.Snapshot()["runtime"])["tasks"]) {
					if asString(tm["id"]) == taskID && asString(tm["state"]) == "running" && asBool(tm["local_api"]) {
						registered.Store(true)
					}
				}
				w.Header().Set("Content-Type", "application/json")
				_, _ = io.WriteString(w, `{"data":[{"b64_json":"`+png+`"}]}`)
			}))
			defer srv.Close()
			_, err := ctrl.Command(context.Background(), "ai.providers.save", map[string]any{
				"_share_id": testShareIDA, "provider_id": "volcengine", "base_url": srv.URL + "/api/v3",
				"api_key": "test-share-local-provider", "image_model": "doubao-seedream-5-5",
			})
			if err != nil {
				t.Fatal(err)
			}
			payload := map[string]any{
				"_share_id": testShareIDA, "_share_task_id": taskID, "engine": "api_volcengine",
				"prompt_expanded": "A studio fashion model", "count": 1,
				"hero_data_url": "data:image/png;base64," + png, "views": []any{"side"},
			}
			res, err := ctrl.Command(context.Background(), action, payload)
			if err != nil || asString(asMap(res)["task_id"]) != taskID {
				t.Fatalf("registered local generation failed: result=%#v err=%v", res, err)
			}
			if !registered.Load() || calls.Load() != 1 {
				t.Fatalf("task was not visible before provider execution: registered=%v calls=%d", registered.Load(), calls.Load())
			}
			if _, err := ctrl.Command(context.Background(), action, payload); err == nil {
				t.Fatal("reused task identity must fail without replacing the original task")
			}
			if calls.Load() != 1 {
				t.Fatal("duplicate task contacted the image provider")
			}
			ctrl.localTasksMu.Lock()
			state := ctrl.localTasks[taskID].State
			ctrl.localTasksMu.Unlock()
			if state != "completed" {
				t.Fatalf("duplicate request changed terminal task state: %q", state)
			}
		})
	}
}

func TestShareFashionOfficialAPICancellationDiscardsLateProviderResponse(t *testing.T) {
	for _, action := range []string{"fashion.model.generate_hero", "fashion.model.generate_views"} {
		t.Run(action, func(t *testing.T) {
			ctrl, _, _ := newLiveStudioTestController(t, nil)
			taskID := strings.Repeat("d4", 16)
			png := base64.StdEncoding.EncodeToString(makeTestPNGBytes(t, 4, 5, 6))
			entered, release := make(chan struct{}), make(chan struct{})
			var releaseOnce sync.Once
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				_, _ = io.Copy(io.Discard, r.Body)
				close(entered)
				<-release
				w.Header().Set("Content-Type", "application/json")
				_, _ = io.WriteString(w, `{"data":[{"b64_json":"`+png+`"}]}`)
			}))
			defer func() {
				releaseOnce.Do(func() { close(release) })
				srv.Close()
			}()
			_, err := ctrl.Command(context.Background(), "ai.providers.save", map[string]any{
				"_share_id": testShareIDA, "provider_id": "volcengine", "base_url": srv.URL + "/api/v3",
				"api_key": "test-share-cancel-provider", "image_model": "doubao-seedream-5-5",
			})
			if err != nil {
				t.Fatal(err)
			}
			type result struct {
				value any
				err   error
			}
			done := make(chan result, 1)
			go func() {
				res, callErr := ctrl.Command(context.Background(), action, map[string]any{
					"_share_id": testShareIDA, "_share_task_id": taskID, "engine": "api_volcengine",
					"prompt_expanded": "A studio fashion model", "count": 1,
					"hero_data_url": "data:image/png;base64," + png, "views": []any{"side"},
				})
				done <- result{res, callErr}
			}()
			select {
			case <-entered:
			case <-time.After(5 * time.Second):
				t.Fatal("provider request did not start")
			}
			if _, err := ctrl.Command(context.Background(), "task.cancel", map[string]any{"id": taskID}); err != nil {
				t.Fatalf("registered task could not be cancelled: %v", err)
			}
			releaseOnce.Do(func() { close(release) })
			select {
			case res := <-done:
				if res.err == nil || res.value != nil {
					t.Fatalf("cancelled generation published a late result: %#v, %v", res.value, res.err)
				}
			case <-time.After(5 * time.Second):
				t.Fatal("cancelled generation did not finish")
			}
			ctrl.localTasksMu.Lock()
			state := ctrl.localTasks[taskID].State
			ctrl.localTasksMu.Unlock()
			if state != "cancelled" {
				t.Fatalf("cancelled task revived as %q", state)
			}
		})
	}
}
