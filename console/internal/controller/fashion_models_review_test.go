package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func colabOneFashionReviewPayload(id, name, dataURL string) map[string]any {
	return map[string]any{
		"id": id, "name": name,
		"views": []any{map[string]any{"role": "front", "data_url": dataURL}},
	}
}

func TestFashionModelSaveAndDeleteRollbackOnIndexFailure(t *testing.T) {
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	ctx := context.Background()
	oldData := makeTestPNGDataURL(t, 10, 20, 30)
	old := colabOneFashionReviewPayload("m_atomic", "original", oldData)
	if _, err := ctrl.handleFashionModelsSave(ctx, old); err != nil {
		t.Fatal(err)
	}
	indexPath := ctrl.fashionModelsIndexPath()
	backupPath := indexPath + ".saved"
	if err := os.Rename(indexPath, backupPath); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(indexPath, 0700); err != nil {
		t.Fatal(err)
	}
	updated := colabOneFashionReviewPayload("m_atomic", "replacement", makeTestPNGDataURL(t, 100, 110, 120))
	if _, err := ctrl.handleFashionModelsSave(ctx, updated); err == nil {
		t.Fatal("save should fail when the index cannot be replaced")
	}
	if _, err := ctrl.handleFashionModelsDelete(ctx, map[string]any{"id": "m_atomic"}); err == nil {
		t.Fatal("delete should fail when the index cannot be replaced")
	}
	if got := ctrl.fashionModelsIndex.Models["m_atomic"]; got == nil || got.Name != "original" {
		t.Fatalf("failed mutation changed the in-memory record: %#v", got)
	}
	if _, ok := ctrl.fashionModelsIndex.Deleted["m_atomic"]; ok {
		t.Fatal("failed deletion left a tombstone")
	}
	actual, _, err := ctrl.readFashionModelViewBytes("m_atomic", "front")
	expected, _, _ := decodeBase64ImageInput(oldData)
	if err != nil || !bytes.Equal(actual, expected) {
		t.Fatalf("failed save lost original image: %v", err)
	}
	entries, err := os.ReadDir(filepath.Join(ctrl.fashionModelsDir(), "m_atomic"))
	if err != nil || len(entries) != 1 {
		t.Fatalf("failed save leaked image files: %v, %d entries", err, len(entries))
	}
	if err := os.Remove(indexPath); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(backupPath, indexPath); err != nil {
		t.Fatal(err)
	}
	ctrl.loadFashionModels()
	if got := ctrl.fashionModelsIndex.Models["m_atomic"]; got == nil || got.Name != "original" {
		t.Fatalf("restart did not recover the original committed model: %#v", got)
	}
}

func TestFashionModelValidationBeforeDiskMutation(t *testing.T) {
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	good := makeTestPNGDataURL(t, 10, 20, 30)
	payload := colabOneFashionReviewPayload("m_validate", "model", good)
	payload["views"] = append(asAnySlice(payload["views"]), map[string]any{
		"role": "back", "data_url": "data:image/png;base64," + base64.StdEncoding.EncodeToString([]byte("<html>not an image</html>")),
	})
	if _, err := ctrl.handleFashionModelsSave(context.Background(), payload); err == nil {
		t.Fatal("invalid second image should fail the entire save")
	}
	if _, err := os.Stat(filepath.Join(ctrl.fashionModelsDir(), "m_validate")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("invalid save left files behind: %v", err)
	}
	for _, name := range []string{"../outside.png", `..\outside.png`, "C:outside.png", ".", "..", ""} {
		if validFashionViewFilename(name) {
			t.Fatalf("accepted unsafe filename %q", name)
		}
	}
	if _, err := ctrl.handleFashionModelsSave(context.Background(), colabOneFashionReviewPayload("m_validate", "model", good)); err != nil {
		t.Fatal(err)
	}
	if _, _, err := ctrl.readFashionModelViewBytes("m_validate", "back"); err == nil {
		t.Fatal("a missing explicit view must not silently use the front image")
	}
}

func TestFashionModelRejectsSymlinkedLibraryAndModelDirectories(t *testing.T) {
	for _, atLibrary := range []bool{true, false} {
		t.Run(map[bool]string{true: "library", false: "model"}[atLibrary], func(t *testing.T) {
			ctrl, _, _ := newLiveStudioTestController(t, nil)
			outside := t.TempDir()
			target := ctrl.fashionModelsDir()
			if !atLibrary {
				if err := os.MkdirAll(target, 0700); err != nil {
					t.Fatal(err)
				}
				target = filepath.Join(target, "m_symlink")
			}
			if err := os.Symlink(outside, target); err != nil {
				t.Skipf("symlinks are unavailable: %v", err)
			}
			payload := colabOneFashionReviewPayload("m_symlink", "model", makeTestPNGDataURL(t, 10, 20, 30))
			if _, err := ctrl.handleFashionModelsSave(context.Background(), payload); err == nil {
				t.Fatal("save followed a symlink outside the library")
			}
			entries, err := os.ReadDir(outside)
			if err != nil || len(entries) != 0 {
				t.Fatalf("save wrote outside the library: %v, %d entries", err, len(entries))
			}
		})
	}
}

func TestFashionModelMutationWaitRespectsCancellation(t *testing.T) {
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	unlock, err := ctrl.lockFashionModelsMutation(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	defer unlock()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	done := make(chan error, 1)
	payload := colabOneFashionReviewPayload("m_cancelled", "model", makeTestPNGDataURL(t, 30, 20, 10))
	go func() {
		_, err := ctrl.handleFashionModelsSave(ctx, payload)
		done <- err
	}()
	cancel()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatalf("expected cancellation, got %v", err)
		}
	case <-time.After(time.Second):
		t.Fatal("cancelled save remained blocked behind a slow sync")
	}
	if _, exists := ctrl.fashionModelsIndex.Models["m_cancelled"]; exists {
		t.Fatal("cancelled save changed the library")
	}
}

func colabOneFashionReviewDriveController(t *testing.T, server *httptest.Server) *ColabOneController {
	t.Helper()
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	auth := newMockAuth()
	auth.driveScope = true
	ctrl.auth = auth
	ctrl.driveAPIBaseURL = server.URL + "/drive/v3"
	ctrl.driveHTTPClient = server.Client()
	ctrl.driveHTTPClientOwned = false
	return ctrl
}

func TestFashionModelDriveRestoreIsCompleteAndDeletionDoesNotResurrect(t *testing.T) {
	for _, corrupt := range []bool{true, false} {
		t.Run(map[bool]string{true: "corrupt_second_image", false: "complete_restore_and_delete"}[corrupt], func(t *testing.T) {
			front := makeTestPNGBytes(t, 10, 20, 30)
			back := makeTestPNGBytes(t, 30, 20, 10)
			digest := func(data []byte) string { sum := sha256.Sum256(data); return hex.EncodeToString(sum[:]) }
			rec := ColabOneFashionModelRecord{
				ID: "m_remote", Name: "remote model", CreatedAt: 1, UpdatedAt: 2,
				Views: []ColabOneFashionModelView{
					{Role: "front", Filename: "front.png", MIME: "image/png", SHA256: digest(front)},
					{Role: "back", Filename: "back.png", MIME: "image/png", SHA256: digest(back)},
				},
			}
			meta, err := json.Marshal(rec)
			if err != nil {
				t.Fatal(err)
			}
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.Header().Set("Content-Type", "application/json")
				if r.Method == http.MethodGet && r.URL.Path == "/drive/v3/files" {
					q := r.URL.Query().Get("q")
					var files []map[string]any
					switch {
					case strings.Contains(q, "'root' in parents"):
						files = []map[string]any{{"id": "root_folder", "name": colabOneDriveFolderName}}
					case strings.Contains(q, "'root_folder' in parents"):
						files = []map[string]any{{"id": "lib_folder", "name": colabOneFashionModelsDriveFolder}}
					case strings.Contains(q, "'lib_folder' in parents"):
						files = []map[string]any{{"id": "model_folder", "name": "m_remote"}}
					case strings.Contains(q, "'model_folder' in parents"):
						files = []map[string]any{
							{"id": "meta_file", "name": "meta.json"},
							{"id": "front_file", "name": "front.png"},
							{"id": "back_file", "name": "back.png"},
						}
					}
					_ = json.NewEncoder(w).Encode(map[string]any{"files": files})
					return
				}
				if r.Method == http.MethodGet && r.URL.Query().Get("alt") == "media" {
					switch filepath.Base(r.URL.Path) {
					case "meta_file":
						_, _ = w.Write(meta)
						return
					case "front_file":
						_, _ = w.Write(front)
						return
					case "back_file":
						if corrupt {
							_, _ = w.Write(front) // Valid image, incorrect digest for the back view.
						} else {
							_, _ = w.Write(back)
						}
						return
					}
				}
				http.NotFound(w, r)
			}))
			defer server.Close()
			ctrl := colabOneFashionReviewDriveController(t, server)
			res, err := ctrl.handleFashionModelsDriveSync(context.Background())
			if corrupt {
				if err == nil {
					t.Fatal("corrupt cloud asset must fail the restore")
				}
				if len(ctrl.fashionModelsIndex.Models) != 0 {
					t.Fatal("partial restore was committed as a complete model")
				}
				if _, err := os.Stat(filepath.Join(ctrl.fashionModelsDir(), "m_remote")); !errors.Is(err, os.ErrNotExist) {
					t.Fatalf("failed restore left assets on disk: %v", err)
				}
				return
			}
			if err != nil || asMap(res)["downloaded"] != 1 {
				t.Fatalf("complete restore failed: %#v, %v", res, err)
			}
			if _, err := ctrl.handleFashionModelsDelete(context.Background(), map[string]any{"id": "m_remote"}); err != nil {
				t.Fatal(err)
			}
			ctrl.loadFashionModels()
			res, err = ctrl.handleFashionModelsDriveSync(context.Background())
			if err != nil || asMap(res)["downloaded"] != 0 || len(ctrl.fashionModelsIndex.Models) != 0 {
				t.Fatalf("sync resurrected locally deleted model: %#v, %v", res, err)
			}
			if _, err := ctrl.handleFashionModelsSave(context.Background(),
				colabOneFashionReviewPayload("m_remote", "restored manually", makeTestPNGDataURL(t, 5, 6, 7))); err != nil {
				t.Fatal(err)
			}
			if _, exists := ctrl.fashionModelsIndex.Deleted["m_remote"]; exists {
				t.Fatal("explicit save failed to clear the deletion tombstone")
			}
		})
	}
}

func TestFashionModelDriveMetadataFailurePreservesPreviousManifest(t *testing.T) {
	var mu sync.Mutex
	var methods []string
	manifest := []byte(`{"name":"previous complete backup"}`)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		methods = append(methods, r.Method+" "+r.URL.Path)
		if r.Method == http.MethodPatch && strings.Contains(r.URL.Path, "/upload/") {
			http.Error(w, "injected storage failure", http.StatusServiceUnavailable)
			return
		}
		if r.Method == http.MethodPatch || r.Method == http.MethodDelete {
			manifest = nil // A premature trash/delete would destroy the backup.
			w.WriteHeader(http.StatusNoContent)
			return
		}
		http.NotFound(w, r)
	}))
	defer server.Close()
	ctrl := colabOneFashionReviewDriveController(t, server)
	if err := ctrl.writeFashionDriveMetadata(context.Background(), "mock-token", "", "folder_id", "manifest_id", []byte("{}")); err == nil {
		t.Fatal("metadata upload failure should be reported")
	}
	mu.Lock()
	defer mu.Unlock()
	if len(manifest) == 0 || len(methods) != 1 || methods[0] != "PATCH /upload/drive/v3/files/manifest_id" {
		t.Fatalf("failed update removed the old backup: %v", methods)
	}
}

func TestFashionModelMetadataBoundsAndExactAspectRatios(t *testing.T) {
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	payload := colabOneFashionReviewPayload("m_metadata", "model", makeTestPNGDataURL(t, 1, 2, 3))
	payload["prompt_en"] = strings.Repeat("a", 8001)
	if _, err := ctrl.handleFashionModelsSave(context.Background(), payload); err == nil {
		t.Fatal("oversized metadata would make the persistent index unreadable")
	}
	if _, err := os.Stat(filepath.Join(ctrl.fashionModelsDir(), "m_metadata")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("oversized metadata created files before validation: %v", err)
	}
	for _, ratio := range []struct {
		aspect        string
		width, height int
	}{
		{"1:1", 1, 1}, {"4:5", 4, 5}, {"2:3", 2, 3}, {"9:16", 9, 16}, {"3:4", 3, 4},
	} {
		width, height := fashionAspectDimensions(ratio.aspect)
		if width*ratio.height != height*ratio.width || width%16 != 0 || height%16 != 0 {
			t.Fatalf("%s resolved to incompatible dimensions %dx%d", ratio.aspect, width, height)
		}
		for _, eng := range []string{"colab_qwen21", "colab_flux2", "api_openai", "api_volcengine"} {
			ew, eh := fashionDimensionsForEngine(eng, ratio.aspect)
			div := 16
			if strings.HasPrefix(eng, "colab_") {
				div = 32
			}
			if ew*ratio.height != eh*ratio.width || ew%div != 0 || eh%div != 0 {
				t.Fatalf("%s/%s resolved to incompatible dimensions %dx%d", eng, ratio.aspect, ew, eh)
			}
		}
	}
	zhHero := buildFashionHeroModelPrompt("4岁江南甜美双麻花辫女童", "kids_young", "")
	if strings.Contains(zhHero, "Full-body front-facing") || !strings.Contains(zhHero, "全身正面站立定妆照") {
		t.Fatalf("Chinese hero prompt must stay in Chinese, got %q", zhHero)
	}
	zhExpanded := buildFashionExpandedHeroModelPrompt("四岁江南女童，身穿纯白无标纯棉套装，浅灰无缝棚景，无文字无水印。", "")
	if strings.Contains(zhExpanded, "纯浅灰无标修身纯棉圆领打底衫") {
		t.Fatalf("expanded prompt must not be contradicted with forced gray basewear, got %q", zhExpanded)
	}
	zhSide := buildFashionMultiViewPrompt("side", "4岁江南甜美双麻花辫女童，身穿纯白无标纯棉套装", "")
	if strings.Contains(zhSide, "Strictly preserve") || !strings.Contains(zhSide, "严格保持与参考正面定妆照完全一致") {
		t.Fatalf("Chinese multi-view prompt must stay in Chinese, got %q", zhSide)
	}
	if strings.Contains(zhSide, "极简纯浅灰无标修身纯棉打底服") {
		t.Fatalf("multi-view prompt must not contradict hero wardrobe color with hardcoded gray, got %q", zhSide)
	}
}

func TestFashionModelLocalAPIGenerationRespectsTaskCancel(t *testing.T) {
	started := make(chan struct{})
	aborted := make(chan struct{})
	releaseServer := make(chan struct{})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// Drain request body so net/http starts background read and propagates client disconnect to r.Context().
		_, _ = io.Copy(io.Discard, r.Body)
		close(started)
		select {
		case <-r.Context().Done():
			close(aborted)
		case <-releaseServer:
		}
	}))
	defer func() {
		close(releaseServer)
		srv.Close()
	}()

	ctrl, _, _ := newLiveStudioTestController(t, nil)
	if _, err := ctrl.Command(context.Background(), "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    srv.URL + "/v1",
		"api_key":     "sk-cancel-test",
		"text_model":  "gpt-6-luna",
		"image_model": "gpt-image-2.6-sunburst",
	}); err != nil {
		t.Fatalf("save provider failed: %v", err)
	}

	errCh := make(chan error, 1)
	go func() {
		_, err := ctrl.Command(context.Background(), "fashion.model.generate_hero", map[string]any{
			"engine":    "api_openai",
			"prompt_zh": "4岁江南甜美双麻花辫女童",
			"count":     1,
		})
		errCh <- err
	}()

	<-started
	// Locate the registered local task and cancel it via task.cancel.
	var taskID string
	for i := 0; i < 40 && taskID == ""; i++ {
		snap := ctrl.Snapshot()
		for _, raw := range asMapSlice(asMap(snap["runtime"])["tasks"]) {
			if asString(raw["kind"]) == colabOneFashionModelGenCapability && asString(raw["state"]) == "running" {
				taskID = asString(raw["id"])
				break
			}
		}
		if taskID == "" {
			time.Sleep(10 * time.Millisecond)
		}
	}
	if taskID == "" {
		t.Fatal("expected running local fashion model generation task in snapshot")
	}
	if _, err := ctrl.Command(context.Background(), "task.cancel", map[string]any{"id": taskID}); err != nil {
		t.Fatalf("task.cancel failed: %v", err)
	}

	select {
	case <-aborted:
	case <-time.After(3 * time.Second):
		t.Fatal("task.cancel did not abort in-flight official API image request")
	}
	if err := <-errCh; err == nil {
		t.Fatal("expected cancelled generation call to return error")
	} else if !strings.Contains(err.Error(), "已取消") {
		t.Fatalf("expected clean Chinese cancellation message, got %q", err.Error())
	}
}
