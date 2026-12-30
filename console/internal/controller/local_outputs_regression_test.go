package controller

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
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

func TestLocalTaskOutputAutoExportsToDriveWhenConnected(t *testing.T) {
	var uploads atomic.Int32
	var trashed []string
	var trashMu sync.Mutex
	uploadStarted := make(chan struct{}, 4)
	releaseUpload := make(chan struct{})
	var gateSecondUpload atomic.Bool

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/files") {
			_, _ = w.Write([]byte(`{"files":[{"id":"folder-outputs"}]}`))
			return
		}
		if r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/upload/") {
			n := uploads.Add(1)
			if gateSecondUpload.Load() && n == 2 {
				uploadStarted <- struct{}{}
				<-releaseUpload
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"id":          fmt.Sprintf("auto-drive-fid-%d", n),
				"webViewLink": fmt.Sprintf("https://drive.google.com/file/d/auto-drive-fid-%d/view", n),
			})
			return
		}
		if r.Method == http.MethodPatch && strings.Contains(r.URL.Path, "/files/") {
			fid := strings.TrimPrefix(r.URL.Path, "/drive/v3/files/")
			trashMu.Lock()
			trashed = append(trashed, fid)
			trashMu.Unlock()
			_, _ = w.Write([]byte(`{"id":"` + fid + `","trashed":true}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	c, _, vault := newLiveStudioTestController(t, nil)
	c.driveAPIBaseURL, c.driveHTTPClient = srv.URL+"/drive/v3", srv.Client()
	c.auth.(*mockAuth).driveScope = true
	_ = vault.Set("colab", map[string]any{"token": "test"})
	_ = vault.Set("google_profile", map[string]any{"sub": "auto-acct"})

	task, taskCtx := c.startLocalTask("comfyui_run", "fashion-tryon-h3", "AI 模特换装棚拍", "test")
	saved, err := c.saveLocalTaskOutput(taskCtx, task.ID, ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		Filename:     "ColabOne-TryOn-Auto.png",
		Extension:    "png",
		ProviderName: "Seedream",
		TaskID:       task.ID,
	}, makeTestPNGBytes(t, 20, 80, 140))
	if err != nil {
		t.Fatalf("saveLocalTaskOutput failed: %v", err)
	}

	// Wait for background auto-export without calling comfyui.output.export_drive manually.
	deadline := make(chan struct{})
	go func() {
		for i := 0; i < 150; i++ {
			snap := c.Snapshot()
			for _, raw := range asMapSlice(snap["comfy_outputs"]) {
				if asString(raw["id"]) == saved.ID && asBool(raw["drive_exported"]) {
					close(deadline)
					return
				}
			}
			<-time.After(20 * time.Millisecond)
		}
	}()
	select {
	case <-deadline:
	case <-time.After(3 * time.Second):
		t.Fatalf("timed out waiting for local API output auto-export to Google Drive (uploads=%d)", uploads.Load())
	}

	var matched map[string]any
	for _, raw := range asMapSlice(c.Snapshot()["comfy_outputs"]) {
		if asString(raw["id"]) == saved.ID {
			matched = raw
			break
		}
	}
	if !asBool(matched["drive_exported"]) || asString(matched["drive_file_id"]) != "auto-drive-fid-1" {
		t.Fatalf("unexpected auto-exported snapshot output: %#v", matched)
	}
	if uploads.Load() != 1 {
		t.Fatalf("expected 1 automatic upload, got %d", uploads.Load())
	}

	// Verify deleting a local output mid-upload does not resurrect the local record
	// and best-effort trashes the orphaned cloud file.
	gateSecondUpload.Store(true)
	saved2, err := c.saveLocalTaskOutput(taskCtx, task.ID, ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		Filename:     "ColabOne-TryOn-DeleteRace.png",
		Extension:    "png",
		ProviderName: "Seedream",
		TaskID:       task.ID,
	}, makeTestPNGBytes(t, 90, 40, 120))
	if err != nil {
		t.Fatalf("second saveLocalTaskOutput failed: %v", err)
	}
	select {
	case <-uploadStarted:
	case <-time.After(3 * time.Second):
		t.Fatal("second auto-export did not start")
	}
	if deleted, delErr := c.deleteLocalAPIOutput(saved2.ID); delErr != nil || !deleted {
		t.Fatalf("deleteLocalAPIOutput failed: deleted=%v err=%v", deleted, delErr)
	}
	close(releaseUpload)

	waitTrash := make(chan struct{})
	go func() {
		for i := 0; i < 150; i++ {
			trashMu.Lock()
			n := len(trashed)
			trashMu.Unlock()
			if n > 0 {
				close(waitTrash)
				return
			}
			<-time.After(20 * time.Millisecond)
		}
	}()
	select {
	case <-waitTrash:
	case <-time.After(3 * time.Second):
		t.Fatal("expected orphaned Drive file to be trashed when deleted mid-upload")
	}
	if c.hasLocalAPIOutput(saved2.ID) {
		t.Fatal("deleted output was resurrected after mid-upload completion")
	}
	trashMu.Lock()
	gotTrashed := append([]string(nil), trashed...)
	trashMu.Unlock()
	if len(gotTrashed) != 1 || gotTrashed[0] != "auto-drive-fid-2" {
		t.Fatalf("expected orphaned auto-drive-fid-2 trashed, got %#v", gotTrashed)
	}
}

func TestLocalTaskOutputAutoExportRespectsAccountSwitchAndDiscardsStaleQueue(t *testing.T) {
	var uploadAccountTags []string
	var uploadMu sync.Mutex
	firstUploadStarted := make(chan struct{}, 2)
	releaseFirstUpload := make(chan struct{})
	var uploadCount atomic.Int32

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/files") {
			_, _ = w.Write([]byte(`{"files":[{"id":"folder-outputs"}]}`))
			return
		}
		if r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/upload/") {
			n := uploadCount.Add(1)
			authHdr := r.Header.Get("Authorization")
			uploadMu.Lock()
			uploadAccountTags = append(uploadAccountTags, authHdr)
			uploadMu.Unlock()
			if n == 1 {
				firstUploadStarted <- struct{}{}
				<-releaseFirstUpload
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"id": fmt.Sprintf("acct-fid-%d", n),
			})
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	c, _, vault := newLiveStudioTestController(t, nil)
	c.driveAPIBaseURL, c.driveHTTPClient = srv.URL+"/drive/v3", srv.Client()
	c.auth.(*mockAuth).driveScope = true
	_ = vault.Set("colab", map[string]any{"token": "token-account-a"})
	_ = vault.Set("google_profile", map[string]any{"sub": "account-a"})

	task, taskCtx := c.startLocalTask("comfyui_run", "fashion-tryon-h3", "AI 模特换装棚拍", "test")
	saved1, err := c.saveLocalTaskOutput(taskCtx, task.ID, ColabOneLocalAPIOutputRecord{
		WorkflowID: "fashion-tryon-h3", WorkflowName: "AI 模特换装棚拍",
		Filename: "acct-a-shot1.png", Extension: "png", ProviderName: "Seedream", TaskID: task.ID,
	}, makeTestPNGBytes(t, 10, 20, 30))
	if err != nil {
		t.Fatalf("save 1 failed: %v", err)
	}
	select {
	case <-firstUploadStarted:
	case <-time.After(3 * time.Second):
		t.Fatal("first auto-export did not start")
	}

	// Enqueue a second output while upload #1 is still in flight under Account A.
	saved2, err := c.saveLocalTaskOutput(taskCtx, task.ID, ColabOneLocalAPIOutputRecord{
		WorkflowID: "fashion-tryon-h3", WorkflowName: "AI 模特换装棚拍",
		Filename: "acct-a-shot2.png", Extension: "png", ProviderName: "Seedream", TaskID: task.ID,
	}, makeTestPNGBytes(t, 40, 50, 60))
	if err != nil {
		t.Fatalf("save 2 failed: %v", err)
	}

	// Switch to Account B via resetAccountStateForSwitch while shot2 is still queued.
	_ = vault.Set("colab", map[string]any{"token": "token-account-b"})
	_ = vault.Set("google_profile", map[string]any{"sub": "account-b"})
	c.resetAccountStateForSwitch(nil, false)
	close(releaseFirstUpload)

	// Wait until worker becomes idle.
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		c.localAutoExportMu.Lock()
		active := c.localAutoExportActive
		qlen := len(c.localAutoExportQueue)
		c.localAutoExportMu.Unlock()
		if !active && qlen == 0 {
			break
		}
		time.Sleep(15 * time.Millisecond)
	}

	// shot2 queued under Account A MUST NOT have been uploaded to Account B!
	if uploadCount.Load() != 1 {
		t.Fatalf("expected only Account A's in-flight upload (1), got %d uploads", uploadCount.Load())
	}
	c.localOutputsMu.Lock()
	rec2 := c.localOutputsIndex.Items[saved2.ID]
	rec1 := c.localOutputsIndex.Items[saved1.ID]
	c.localOutputsMu.Unlock()
	if rec2 == nil || rec2.DriveExported || rec2.DriveAccountKey != "" {
		t.Fatalf("Account A queued output leaked into Account B: %#v", rec2)
	}
	if rec1 != nil && rec1.DriveAccountKey == "sub:account-b" {
		t.Fatalf("Account A in-flight output was attributed to Account B: %#v", rec1)
	}

	// Also verify direct vault switch (even without resetAccountStateForSwitch) is blocked by AccountKey check.
	c.localAutoExportMu.Lock()
	c.localAutoExportQueue = append(c.localAutoExportQueue, colabOneLocalAutoExportItem{
		ID:         saved2.ID,
		AccountKey: "sub:account-a",
		AccountGen: c.accountGen.Load(),
	})
	c.localAutoExportActive = true
	c.localAutoExportMu.Unlock()
	c.runLocalAPIOutputDriveAutoExportWorker()
	if uploadCount.Load() != 1 {
		t.Fatalf("stale AccountKey entry uploaded under current Account B: uploads=%d", uploadCount.Load())
	}
}

func TestLocalAPIOutputVideoLimitAndDramaMetadataRoundTrip(t *testing.T) {
	if got := colabOneLocalOutputMaxFileSizeForExt("png"); got != colabOneLocalOutputsMaxFileSize {
		t.Fatalf("expected 64 MiB limit for images, got %d", got)
	}
	if got := colabOneLocalOutputMaxFileSizeForExt("mp4"); got != colabOneLocalOutputsMaxVideoFileSize {
		t.Fatalf("expected 2 GiB limit for mp4 videos, got %d", got)
	}

	dir := t.TempDir()
	c := &ColabOneController{directory: dir}
	if err := os.MkdirAll(c.localOutputsDir(), 0o700); err != nil {
		t.Fatal(err)
	}
	id := strings.Repeat("d", 32)
	videoBytes := []byte("ftypmp42-test-video-payload")
	if err := os.WriteFile(filepath.Join(c.localOutputsDir(), id+".mp4"), videoBytes, 0o600); err != nil {
		t.Fatal(err)
	}
	idx := colabOneLocalOutputsIndex{
		Version: 1,
		Items: map[string]*ColabOneLocalAPIOutputRecord{
			id: {
				ID:                id,
				WorkflowID:        "short-drama-h3",
				WorkflowName:      "短剧片场 · MiniMax H3",
				Kind:              "video",
				Filename:          "04-她嫁进顾家.mp4",
				Extension:         "mp4",
				Mime:              "video/mp4",
				Size:              int64(len(videoBytes)),
				CreatedAt:         1798400000,
				ProviderName:      "本机成片",
				DramaSeries:       "海棠藏锋",
				DramaEpisode:      4,
				DramaEpisodeTitle: "她嫁进顾家",
				DramaArtifactRole: "episode",
				DramaCutLabel:     "480P 初剪",
				DramaStageLabel:   "单集初剪",
			},
		},
	}
	if err := AtomicJSON(c.localOutputsIndexPath(), idx); err != nil {
		t.Fatal(err)
	}

	c.loadLocalAPIOutputs()
	if !c.hasLocalAPIOutput(id) {
		t.Fatal("expected local mp4 deliverable to load from index")
	}
	f, size, ok := c.openLocalAPIOutputFile(id)
	if !ok || size != int64(len(videoBytes)) {
		t.Fatalf("openLocalAPIOutputFile failed: ok=%v size=%d", ok, size)
	}
	_ = f.Close()

	merged := c.mergeLocalAPIOutputsForSnapshot(nil)
	if len(merged) != 1 {
		t.Fatalf("expected 1 merged output, got %d", len(merged))
	}
	m := asMap(merged[0])
	if asString(m["drama_series"]) != "海棠藏锋" || asString(m["drama_episode_title"]) != "她嫁进顾家" || asString(m["drama_artifact_role"]) != "episode" || asString(m["drama_cut_label"]) != "480P 初剪" {
		t.Fatalf("drama metadata did not survive toOutputMap: %#v", m)
	}
	if ep, ok := asInt(m["drama_episode"]); !ok || ep != 4 {
		t.Fatalf("expected drama_episode=4, got %#v", m["drama_episode"])
	}
}

func TestLocalAPIOutputLargeVideoExportsViaResumableUpload(t *testing.T) {
	// 8 MiB + 128 KiB MP4 video (> 8 MiB resumable threshold) must stream in chunks via
	// uploadType=resumable without failing the 64 MiB image cap or buffering via multipart.
	const videoSize = 8*1024*1024 + 128*1024
	videoPayload := make([]byte, videoSize)
	copy(videoPayload[:8], []byte{0x00, 0x00, 0x00, 0x18, 'f', 't', 'y', 'p'})
	for i := 8; i < videoSize; i++ {
		videoPayload[i] = byte((i*17 + 3) & 0xff)
	}

	var mu sync.Mutex
	var initCalled bool
	var putChunks int
	var assembled bytes.Buffer
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/files") {
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"files":[{"id":"folder-outputs"}]}`))
			return
		}
		if r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/upload/") && r.URL.Query().Get("uploadType") == "resumable" {
			initCalled = true
			w.Header().Set("Location", "/upload/drive/v3/files?uploadType=resumable&upload_id=sess-123")
			w.WriteHeader(http.StatusOK)
			return
		}
		if r.Method == http.MethodPut && r.URL.Query().Get("upload_id") == "sess-123" {
			putChunks++
			body, _ := io.ReadAll(r.Body)
			assembled.Write(body)
			if assembled.Len() < videoSize {
				w.WriteHeader(http.StatusPermanentRedirect) // 308 Resume Incomplete
				return
			}
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(http.StatusOK)
			_, _ = w.Write([]byte(`{"id":"drive-resumable-fid-1","webViewLink":"https://drive.google.com/file/d/drive-resumable-fid-1/view"}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	c, _, vault := newLiveStudioTestController(t, nil)
	c.driveAPIBaseURL = srv.URL + "/drive/v3"
	c.driveHTTPClient = srv.Client()
	c.auth.(*mockAuth).driveScope = true
	_ = vault.Set("colab", map[string]any{"token": "tok-resumable"})
	_ = vault.Set("google_profile", map[string]any{"sub": "sub-resumable"})

	rec, err := c.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{
		WorkflowID: "short-drama-h3",
		Kind:       "video",
		Filename:   "episode_01.mp4",
		Extension:  "mp4",
		Mime:       "video/mp4",
	}, videoPayload)
	if err != nil {
		t.Fatalf("saveLocalAPIOutput mp4 failed: %v", err)
	}

	res, err := c.exportLocalAPIOutputToDrive(context.Background(), rec.ID)
	if err != nil {
		t.Fatalf("resumable exportLocalAPIOutputToDrive failed: %v", err)
	}
	if asString(res["drive_file_id"]) != "drive-resumable-fid-1" {
		t.Fatalf("unexpected drive_file_id: %#v", res)
	}
	mu.Lock()
	gotInit := initCalled
	gotChunks := putChunks
	gotBytes := assembled.Bytes()
	mu.Unlock()
	if !gotInit || gotChunks != 2 {
		t.Fatalf("expected resumable init + 2 PUT chunks, got init=%v chunks=%d", gotInit, gotChunks)
	}
	if !bytes.Equal(gotBytes, videoPayload) {
		t.Fatalf("resumable uploaded payload mismatch: len=%d want=%d", len(gotBytes), len(videoPayload))
	}
}
