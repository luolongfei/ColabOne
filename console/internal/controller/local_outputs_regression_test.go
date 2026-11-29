package controller

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
)

func TestLocalAPITaskTerminalStateAndDetachedReply(t *testing.T) {
	c := &ColabOneController{}
	task, ctx := c.startLocalTask("comfyui_run", "fashion-tryon-h3", "test", "test")
	var wg sync.WaitGroup
	wg.Add(1)
	go func() {
		defer wg.Done()
		for i := 0; i < 100; i++ {
			c.updateLocalTask(task.ID, 0.5, "working", "progress", "info")
		}
	}()
	for i := 0; i < 100; i++ {
		if got := task.toMap(); got["progress"] != 0.05 || len(asMapSlice(got["logs"])) != 1 {
			t.Fatalf("initial reply was mutated: %#v", got)
		}
	}
	wg.Wait()
	res, ok := c.cancelLocalTask(task.ID)
	if !ok || res["state"] != "cancelled" || !errors.Is(ctx.Err(), context.Canceled) {
		t.Fatalf("cancellation failed: %#v %v", res, ctx.Err())
	}
	if c.finishLocalTask(task.ID, "completed", "late response", "") {
		t.Fatal("cancelled task accepted a late completion")
	}
	c.updateLocalTask(task.ID, 1, "late update", "late log", "info")
	if c.localTasks[task.ID].Message != "已取消" {
		t.Fatal("late progress overwrote cancellation")
	}
	if _, err := c.saveLocalTaskOutput(ctx, task.ID, ColabOneLocalAPIOutputRecord{}, []byte("late image")); !errors.Is(err, context.Canceled) {
		t.Fatalf("late output was not rejected: %v", err)
	}
	completed, _ := c.startLocalTask("comfyui_run", "fashion-tryon-h3", "test", "test")
	if !c.finishLocalTask(completed.ID, "completed", "done", "") {
		t.Fatal("completion rejected")
	}
	res, _ = c.cancelLocalTask(completed.ID)
	if res["state"] != "completed" {
		t.Fatalf("cancelling finished task changed its outcome: %#v", res)
	}
}

func TestLocalAPIOutputPersistenceRollbackAndImmutableIDs(t *testing.T) {
	c := &ColabOneController{directory: t.TempDir()}
	c.loadLocalAPIOutputs()
	data := makeTestPNGBytes(t, 10, 20, 30)
	first, err := c.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{Extension: "png", CreatedAt: 1}, data)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := c.saveLocalAPIOutput(*first, []byte("replacement")); err == nil {
		t.Fatal("duplicate ID overwrote an immutable output")
	}
	firstPath := filepath.Join(c.localOutputsDir(), first.ID+".png")
	stored, err := os.ReadFile(firstPath)
	if err != nil || !bytes.Equal(stored, data) {
		t.Fatal("duplicate ID changed existing content")
	}
	for i := 1; i < colabOneLocalOutputsMaxItems; i++ {
		id := fmt.Sprintf("%032x", i)
		c.localOutputsIndex.Items[id] = &ColabOneLocalAPIOutputRecord{ID: id, Extension: "png", CreatedAt: float64(i + 1)}
	}
	// A directory at index.json deterministically forces persistence failure on
	// all platforms, including tests running with elevated filesystem privileges.
	if err := os.Remove(c.localOutputsIndexPath()); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(c.localOutputsIndexPath(), 0700); err != nil {
		t.Fatal(err)
	}
	newID := strings.Repeat("f", 32)
	if _, err := c.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{ID: newID, Extension: "png"}, data); err == nil {
		t.Fatal("save accepted an unwritable index")
	}
	if len(c.localOutputsIndex.Items) != colabOneLocalOutputsMaxItems || c.localOutputsIndex.Items[first.ID] == nil || c.localOutputsIndex.Items[newID] != nil {
		t.Fatal("failed save changed the in-memory index")
	}
	if stored, err := os.ReadFile(firstPath); err != nil || !bytes.Equal(stored, data) {
		t.Fatal("failed save evicted an existing image")
	}
	if _, err := os.Stat(filepath.Join(c.localOutputsDir(), newID+".png")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("failed save left an orphan image: %v", err)
	}
	if deleted, err := c.deleteLocalAPIOutput(first.ID); err == nil || deleted {
		t.Fatalf("delete accepted an unwritable index: deleted=%v err=%v", deleted, err)
	}
	if c.localOutputsIndex.Items[first.ID] == nil {
		t.Fatal("failed delete lost the record")
	}
	if _, err := os.Stat(firstPath); err != nil {
		t.Fatal("failed delete removed the image")
	}
}

func TestFashionTryonRejectsInvalidReferencesBeforeStartingTask(t *testing.T) {
	c, _, _ := newLiveStudioTestController(t, nil)
	_, err := c.Command(context.Background(), "ai.providers.save", map[string]any{
		"provider_id": "volcengine", "base_url": "http://127.0.0.1:1/api/v3", "image_model": "doubao-seedream-5-5",
	})
	if err != nil {
		t.Fatal(err)
	}
	image := map[string]any{"data_url": makeTestPNGDataURL(t, 30, 40, 50)}
	models, garments := make([]any, 6), make([]any, 6)
	for i := range models {
		models[i], garments[i] = image, image
	}
	payload := map[string]any{"provider_id": "volcengine", "model_images": models, "garment_images": garments}
	if _, err := c.handleFashionTryonRunAPI(context.Background(), payload); err == nil || !strings.Contains(err.Error(), "最多支持 10 张") {
		t.Fatalf("oversized reference set was not rejected: %v", err)
	}
	payload["model_images"], payload["garment_images"] = []any{image}, []any{image}
	payload["scene_ref_image"] = map[string]any{"data_url": "data:image/png;base64,invalid"}
	if _, err := c.handleFashionTryonRunAPI(context.Background(), payload); err == nil || !strings.Contains(err.Error(), "场景参考图") {
		t.Fatalf("invalid scene reference was silently ignored: %v", err)
	}
	if len(c.localTasks) != 0 {
		t.Fatal("invalid input started a billable task")
	}
	delete(payload, "scene_ref_image")
	c.Close()
	if _, err := c.handleFashionTryonRunAPI(context.Background(), payload); err == nil {
		t.Fatal("closed controller reported a task as started")
	}
	for _, task := range c.localTasks {
		if task.State == "running" {
			t.Fatal("closed controller left an unstartable task running")
		}
	}
}

func TestLocalAPIOutputSnapshotPrefersLocalAndScopesDriveAccount(t *testing.T) {
	vault := NewColabOneMemoryVault()
	_ = vault.Set("colab", map[string]any{"token": "test"})
	_ = vault.Set("google_profile", map[string]any{"sub": "account-a"})
	c := &ColabOneController{vault: vault, data: map[string]any{}}
	id := strings.Repeat("a", 32)
	c.localOutputsIndex = &colabOneLocalOutputsIndex{Items: map[string]*ColabOneLocalAPIOutputRecord{
		id: {ID: id, DriveExported: true, DriveFileID: "drive-file-a", DriveAccountKey: "sub:account-a", CreatedAt: 1},
	}}
	remote := []any{map[string]any{"id": "other-id", "storage": "drive", "drive_file_id": "drive-file-a"}}
	merged := c.mergeLocalAPIOutputsForSnapshot(remote)
	if len(merged) != 1 || asMap(merged[0])["storage"] != "local_api" || !asBool(asMap(merged[0])["drive_exported"]) {
		t.Fatalf("Drive export duplicated or hid the local image: %#v", merged)
	}
	_ = vault.Set("google_profile", map[string]any{"sub": "account-b"})
	merged = c.mergeLocalAPIOutputsForSnapshot(nil)
	if asBool(asMap(merged[0])["drive_exported"]) || asString(asMap(merged[0])["drive_file_id"]) != "" {
		t.Fatalf("another account's export leaked into the snapshot: %#v", merged)
	}
}

func TestLocalAPIOutputExportSerializesAndTracksAccounts(t *testing.T) {
	var uploads atomic.Int32
	var missingID atomic.Bool
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/files") {
			_, _ = w.Write([]byte(`{"files":[{"id":"folder-test"}]}`))
			return
		}
		if r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/upload/") {
			n := uploads.Add(1)
			if missingID.Load() {
				_, _ = w.Write([]byte(`{}`))
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"id": fmt.Sprintf("uploaded-%d", n)})
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()
	c, _, vault := newLiveStudioTestController(t, nil)
	c.driveAPIBaseURL, c.driveHTTPClient = srv.URL+"/drive/v3", srv.Client()
	c.auth.(*mockAuth).driveScope = true
	_ = vault.Set("colab", map[string]any{"token": "test"})
	_ = vault.Set("google_profile", map[string]any{"sub": "account-a"})
	rec, err := c.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{Extension: "png"}, makeTestPNGBytes(t, 1, 2, 3))
	if err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	errs := make(chan error, 2)
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := c.exportLocalAPIOutputToDrive(context.Background(), rec.ID)
			errs <- err
		}()
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		if err != nil {
			t.Fatal(err)
		}
	}
	if uploads.Load() != 1 {
		t.Fatalf("concurrent export uploaded %d copies", uploads.Load())
	}
	_ = vault.Set("google_profile", map[string]any{"sub": "account-b"})
	if _, err := c.exportLocalAPIOutputToDrive(context.Background(), rec.ID); err != nil {
		t.Fatal(err)
	}
	if uploads.Load() != 2 {
		t.Fatal("new account reused the old account's export")
	}
	missingID.Store(true)
	if _, err := c.driveUploadMultipartFile(context.Background(), "test", "", "folder-test", "test.png", "image/png", []byte("image")); err == nil {
		t.Fatal("upload without a Drive file ID reported success")
	}
}
