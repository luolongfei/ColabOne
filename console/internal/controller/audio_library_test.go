package controller

import (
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
)

func makeTestWavDataURL() (string, []byte) {
	// Minimal valid RIFF/WAVE 44-byte header + 32 bytes PCM silence
	hdr := make([]byte, 76)
	copy(hdr[0:4], "RIFF")
	copy(hdr[8:12], "WAVE")
	copy(hdr[12:16], "fmt ")
	copy(hdr[36:40], "data")
	return "data:audio/wav;base64," + base64.StdEncoding.EncodeToString(hdr), hdr
}

func TestAudioLibraryCRUDScopeIsolationAndAnimeCastApply(t *testing.T) {
	c, _, _ := newLiveStudioTestController(t, nil)
	dir := c.directory
	ctx := context.Background()

	wavDataURL, wavBytes := makeTestWavDataURL()
	sum := sha256.Sum256(wavBytes)
	wantSHA := hex.EncodeToString(sum[:])

	// 1. Save host voice clone asset
	saveRes, err := c.handleAudioLibrarySave(ctx, map[string]any{
		"name":         "少年主角 · 凌炎黄金切片",
		"category":     "voice_clone",
		"gender":       "male",
		"language":     "zh",
		"emotion":      "angry",
		"ref_text":     "退后！这一剑我练了整整三年！",
		"tags":         "国漫, 热血, 男主",
		"duration_sec": 6.4,
		"snr_db":       31.5,
		"is_golden_clip": true,
		"filename":     "lingyan_golden.wav",
		"data":         wavDataURL,
	})
	if err != nil {
		t.Fatalf("handleAudioLibrarySave failed: %v", err)
	}
	item := asMap(asMap(saveRes)["item"])
	assetID := asString(item["id"])
	if assetID == "" || asString(item["sha256"]) != wantSHA {
		t.Fatalf("unexpected saved item: %#v", item)
	}

	// 2. Filter list by category, gender, and transcript search
	listRes, err := c.handleAudioLibraryList(map[string]any{
		"category": "voice_clone",
		"gender":   "male",
		"query":    "三年",
	})
	if err != nil {
		t.Fatalf("handleAudioLibraryList failed: %v", err)
	}
	items := asAnySlice(asMap(listRes)["items"])
	if len(items) != 1 {
		t.Fatalf("expected 1 filtered item, got %d", len(items))
	}

	// 3. Guest share scope MUST NOT see host audio assets
	shareListRes, err := c.handleAudioLibraryList(map[string]any{
		"_share_id": "23456789abcd",
	})
	if err != nil {
		t.Fatalf("share list failed: %v", err)
	}
	if len(asAnySlice(asMap(shareListRes)["items"])) != 0 {
		t.Fatalf("guest share leaked host audio library items")
	}

	// 4. Save an isolated asset in share scope and verify cleanup removes it
	guestSave, err := c.handleAudioLibrarySave(ctx, map[string]any{
		"_share_id": "23456789abcd",
		"name":      "访客背景乐",
		"category":  "bgm",
		"filename":  "guest_bgm.wav",
		"data":      wavDataURL,
	})
	if err != nil {
		t.Fatalf("guest save failed: %v", err)
	}
	guestID := asString(asMap(asMap(guestSave)["item"])["id"])
	if _, err := c.handleAudioLibraryAsset(map[string]any{"_share_id": "23456789abce", "id": guestID}); err == nil {
		t.Fatalf("cross-share asset read should have failed")
	}
	if err := c.cleanupShareAudioLibrary("23456789abcd"); err != nil {
		t.Fatalf("cleanupShareAudioLibrary failed: %v", err)
	}
	if _, err := os.Stat(filepath.Join(dir, colabOneShareAudioLibraryDirName, "23456789abcd")); !os.IsNotExist(err) {
		t.Fatalf("expected share audio library dir removed")
	}

	// 5. Update metadata & read asset bytes
	if _, err := c.handleAudioLibraryUpdate(ctx, map[string]any{
		"id":       assetID,
		"ref_text": "更新后的参考台词文本",
		"emotion":  "happy",
	}); err != nil {
		t.Fatalf("handleAudioLibraryUpdate failed: %v", err)
	}
	assetRes, err := c.handleAudioLibraryAsset(map[string]any{"id": assetID})
	if err != nil {
		t.Fatalf("handleAudioLibraryAsset failed: %v", err)
	}
	if asString(asMap(asMap(assetRes)["item"])["ref_text"]) != "更新后的参考台词文本" {
		t.Fatalf("updated ref_text not returned in asset payload")
	}

	// 6. Apply voice asset directly to a 2D anime cast character
	castSave, err := c.handleAnimeCastSave(ctx, map[string]any{
		"kind":         "character",
		"name":         "凌炎",
		"style_preset": "cn_cinematic",
	})
	if err != nil {
		t.Fatalf("handleAnimeCastSave failed: %v", err)
	}
	castID := castSave.(map[string]any)["item"].(*ColabOneAnimeCastRecord).ID
	if _, err := c.handleAudioLibraryApplyToAnimeCast(ctx, map[string]any{
		"asset_id": assetID,
		"cast_id":  castID,
	}); err != nil {
		t.Fatalf("handleAudioLibraryApplyToAnimeCast failed: %v", err)
	}
	c.animeCastMu.Lock()
	castRec := c.animeCastIndex.Items[castID]
	c.animeCastMu.Unlock()
	if castRec == nil || castRec.VoiceProfile.VoiceMode != "clone" || castRec.VoiceProfile.RefAudioText != "更新后的参考台词文本" {
		t.Fatalf("anime cast voice profile not updated: %#v", castRec)
	}

	// 7. Reject path traversal IDs & delete cleanly
	if _, err := c.handleAudioLibraryAsset(map[string]any{"id": "../etc/passwd"}); err == nil {
		t.Fatalf("path traversal ID must be rejected")
	}
	if _, err := c.handleAudioLibraryDelete(ctx, map[string]any{"id": assetID}); err != nil {
		t.Fatalf("handleAudioLibraryDelete failed: %v", err)
	}
	afterDel, _ := c.handleAudioLibraryList(nil)
	if len(asAnySlice(asMap(afterDel)["items"])) != 0 {
		t.Fatalf("expected 0 items after delete")
	}
}

func TestAudioLibraryDriveBidirectionalSync(t *testing.T) {
	wavDataURL, wavBytes := makeTestWavDataURL()
	sum := sha256.Sum256(wavBytes)
	wavSHA := hex.EncodeToString(sum[:])

	var mu sync.Mutex
	folders := map[string]map[string]string{} // parentID -> name -> folderID
	files := map[string]map[string]struct {
		id   string
		data []byte
	}{}
	nextID := 100
	newID := func(prefix string) string {
		nextID++
		return prefix + "_" + hex.EncodeToString([]byte{byte(nextID >> 8), byte(nextID & 0xff)})
	}

	// Seed one cloud-only audio asset to test restore/download path
	rootFolderID := "fld_colabone_root"
	libFolderID := "fld_audio_lib"
	cloudItemID := "aud_cloud00001"
	cloudFolderID := "fld_cloud_item"
	folders["root"] = map[string]string{colabOneDriveFolderName: rootFolderID}
	folders[rootFolderID] = map[string]string{colabOneAudioLibraryDriveFolder: libFolderID}
	folders[libFolderID] = map[string]string{cloudItemID: cloudFolderID}
	cloudMeta, _ := json.Marshal(ColabOneAudioAssetRecord{
		ID:        cloudItemID,
		Name:      "云端恢复的古筝 BGM",
		Category:  "bgm",
		Filename:  "audio_cloud000000000001.wav",
		MIME:      "audio/wav",
		Size:      int64(len(wavBytes)),
		SHA256:    wavSHA,
		CreatedAt: 1700000000,
		UpdatedAt: 1700000000,
	})
	files[cloudFolderID] = map[string]struct {
		id   string
		data []byte
	}{
		"meta.json":                   {id: "file_meta_cloud", data: cloudMeta},
		"audio_cloud000000000001.wav": {id: "file_wav_cloud", data: wavBytes},
	}

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		p := r.URL.Path
		if r.Method == http.MethodGet && strings.HasSuffix(p, "/files") {
			q := r.URL.Query().Get("q")
			// Extract parent ID from "'<pid>' in parents"
			parentID := ""
			if idx := strings.Index(q, "' in parents"); idx > 1 {
				if open := strings.LastIndex(q[:idx], "'"); open >= 0 {
					parentID = q[open+1 : idx]
				}
			}
			var out []map[string]any
			if strings.Contains(q, "mimeType = 'application/vnd.google-apps.folder'") {
				for name, fid := range folders[parentID] {
					if !strings.Contains(q, "name = '") || strings.Contains(q, "name = '"+name+"'") {
						out = append(out, map[string]any{"id": fid, "name": name})
					}
				}
			} else {
				for name, f := range files[parentID] {
					out = append(out, map[string]any{"id": f.id, "name": name})
				}
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"files": out})
			return
		}
		if r.Method == http.MethodGet && r.URL.Query().Get("alt") == "media" {
			fileID := filepath.Base(p)
			for _, fset := range files {
				for _, f := range fset {
					if f.id == fileID {
						_, _ = w.Write(f.data)
						return
					}
				}
			}
			http.NotFound(w, r)
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(p, "/files") && !strings.Contains(p, "/upload/") {
			var req map[string]any
			_ = json.NewDecoder(r.Body).Decode(&req)
			name := asString(req["name"])
			parents := asAnySlice(req["parents"])
			parentID := ""
			if len(parents) > 0 {
				parentID = asString(parents[0])
			}
			fid := newID("fld")
			if folders[parentID] == nil {
				folders[parentID] = map[string]string{}
			}
			folders[parentID][name] = fid
			_ = json.NewEncoder(w).Encode(map[string]any{"id": fid, "name": name})
			return
		}
		if r.Method == http.MethodPost && strings.Contains(p, "/upload/") {
			raw, _ := io.ReadAll(r.Body)
			// Minimal multipart parse to capture filename & parent folder
			text := string(raw)
			fid := newID("fil")
			var meta map[string]any
			if start := strings.Index(text, "{"); start >= 0 {
				if end := strings.Index(text[start:], "}"); end > 0 {
					_ = json.Unmarshal([]byte(text[start:start+end+1]), &meta)
				}
			}
			name := asString(meta["name"])
			parents := asAnySlice(meta["parents"])
			parentID := ""
			if len(parents) > 0 {
				parentID = asString(parents[0])
			}
			if parentID != "" && name != "" {
				if files[parentID] == nil {
					files[parentID] = map[string]struct {
						id   string
						data []byte
					}{}
				}
				files[parentID][name] = struct {
					id   string
					data []byte
				}{id: fid, data: wavBytes}
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"id": fid, "name": name})
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	c := colabOneFashionReviewDriveController(t, srv)
	ctx := context.Background()

	// Save one local asset so sync BOTH uploads local -> Drive AND restores cloud -> local!
	if _, err := c.handleAudioLibrarySave(ctx, map[string]any{
		"name":     "本地独白干声",
		"category": "voice_clone",
		"filename": "local_voice.wav",
		"data":     wavDataURL,
	}); err != nil {
		t.Fatalf("local save failed: %v", err)
	}

	syncRes, err := c.handleAudioLibraryDriveSync(ctx)
	if err != nil {
		t.Fatalf("handleAudioLibraryDriveSync failed: %v", err)
	}
	sm := asMap(syncRes)
	if asIntDefault(sm["uploaded"], 0) != 1 || asIntDefault(sm["downloaded"], 0) != 1 {
		t.Fatalf("expected uploaded=1 downloaded=1, got %#v", sm)
	}
	if len(asAnySlice(sm["items"])) != 2 {
		t.Fatalf("expected 2 merged items after Drive sync, got %d", len(asAnySlice(sm["items"])))
	}

	// Delete restored cloud item locally and re-sync: tombstone must prevent resurrection
	if _, err := c.handleAudioLibraryDelete(ctx, map[string]any{"id": cloudItemID}); err != nil {
		t.Fatalf("delete restored item failed: %v", err)
	}
	syncAgain, err := c.handleAudioLibraryDriveSync(ctx)
	if err != nil {
		t.Fatalf("second Drive sync failed: %v", err)
	}
	if asIntDefault(asMap(syncAgain)["downloaded"], -1) != 0 {
		t.Fatalf("tombstoned item must not resurrect on re-sync: %#v", syncAgain)
	}
}

func TestFetchOutputAudioBytesMultiChunkNoTruncation(t *testing.T) {
	// Build a 1.35 MiB fake WAV (> 2 chunks of 512 KiB) served WITHOUT eof/next_offset fields,
	// matching real remote comfyui/outputs/{id}/asset & local output cache chunk responses.
	totalSize := 1350 * 1024
	payload := make([]byte, totalSize)
	copy(payload[0:4], "RIFF")
	copy(payload[8:12], "WAVE")
	for i := 16; i < totalSize; i++ {
		payload[i] = byte((i * 31) & 0xff)
	}
	wantSHA := sha256.Sum256(payload)
	const outID = "0123456789abcdef0123456789abcdef"

	c, prov, vault := newLiveStudioTestController(t, []string{"comfyui", "comfyui_audio_extract"})
	_ = vault.Set("runtime_sessions", map[string]any{
		"ep-live-1": map[string]any{"endpoint": "ep-live-1"},
	})
	_ = vault.Set("active_endpoint", "ep-live-1")
	prov.rpcFn = func(_ context.Context, method, path string, _ any, _ ColabOneRPCOptions) (any, error) {
		if method != "GET" || !strings.HasPrefix(path, "comfyui/outputs/"+outID+"/asset") {
			return nil, errors.New("unexpected rpc: " + path)
		}
		off := 0
		if qIdx := strings.Index(path, "offset="); qIdx >= 0 {
			for _, ch := range path[qIdx+len("offset="):] {
				if ch < '0' || ch > '9' {
					break
				}
				off = off*10 + int(ch-'0')
			}
		}
		if off >= len(payload) {
			return map[string]any{
				"data":     "",
				"offset":   off,
				"size":     len(payload),
				"filename": "long_vocal_stem.wav",
			}, nil
		}
		end := off + 512*1024
		if end > len(payload) {
			end = len(payload)
		}
		return map[string]any{
			"data":     base64.StdEncoding.EncodeToString(payload[off:end]),
			"offset":   off,
			"size":     len(payload),
			"filename": "long_vocal_stem.wav",
		}, nil
	}

	ctx := context.Background()
	res, err := c.handleAudioLibraryImportOutput(ctx, map[string]any{
		"output_id": outID,
		"name":      "多片完整干声",
		"category":  "voice_clone",
	})
	if err != nil {
		t.Fatalf("multi-chunk import_output failed: %v", err)
	}
	item := asMap(asMap(res)["item"])
	if gotSize, _ := asInt64(item["size"]); gotSize != int64(totalSize) {
		t.Fatalf("multi-chunk audio was truncated: got %d bytes, want %d bytes", gotSize, totalSize)
	}
	if gotSHA := asString(item["sha256"]); gotSHA != hex.EncodeToString(wantSHA[:]) {
		t.Fatalf("multi-chunk SHA mismatch: got %s, want %s", gotSHA, hex.EncodeToString(wantSHA[:]))
	}
}

func TestAudioLibraryImportOfflineDriveGuestIsolationAndMagicGuard(t *testing.T) {
	ctx := context.Background()
	_, wavBytes := makeTestWavDataURL()
	sum := sha256.Sum256(wavBytes)
	wavSHA := hex.EncodeToString(sum[:])

	// 1) Spoofed non-audio bytes uploaded directly to audio.library.save must be rejected.
	c0, _, _ := newLiveStudioTestController(t, nil)
	spoofed := "data:audio/wav;base64," + base64.StdEncoding.EncodeToString([]byte("<html>not audio</html>"))
	if _, err := c0.handleAudioLibrarySave(ctx, map[string]any{
		"name":     "伪装音频",
		"filename": "fake.wav",
		"data":     spoofed,
	}); err == nil {
		t.Fatal("expected spoofed non-audio upload to be rejected by magic header validation")
	}

	// 2) Host offline Drive-only audio output import succeeds even when GPU is stopped (A03-11),
	//    while guest (_share_id != "") MUST be rejected from importing host Drive-only output (A05-7).
	driveSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodGet && r.URL.Query().Get("alt") == "media" {
			w.Header().Set("Content-Type", "audio/wav")
			_, _ = w.Write(wavBytes)
			return
		}
		http.NotFound(w, r)
	}))
	defer driveSrv.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = driveSrv.URL
	h.ctrl.driveHTTPClient = driveSrv.Client()
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-audio-drive"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-audio-drive"})

	const driveOutID = "aaaa1111bbbb2222cccc3333dddd4444"
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-audio-drive"] = map[string]*ColabOneDriveOutputRecord{
		driveOutID: {
			ID:          driveOutID,
			Kind:        "audio",
			Filename:    "offline_drive_stem.wav",
			Extension:   "wav",
			Mime:        "audio/wav",
			Size:        int64(len(wavBytes)),
			SHA256:      wavSHA,
			DriveSynced: true,
			DriveMode:   "drive_api",
			DriveFileID: "fid-audio-offline",
		},
	}
	h.ctrl.mu.Unlock()
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "stopped"}, "comfy_outputs": []any{}})

	// Guest share MUST NOT import host Drive-only output!
	if _, err := h.ctrl.handleAudioLibraryImportOutput(ctx, map[string]any{
		"_share_id": "23456789abcd",
		"output_id": driveOutID,
		"name":      "访客越权导入云盘音频",
	}); err == nil {
		t.Fatal("expected guest import_output to reject host Drive-only output")
	}

	// Host offline import succeeds from Google Drive API!
	hostImportRes, err := h.ctrl.handleAudioLibraryImportOutput(ctx, map[string]any{
		"output_id": driveOutID,
		"name":      "离线云盘音频入库",
		"category":  "voice_clone",
	})
	if err != nil {
		t.Fatalf("host offline Drive import_output failed: %v", err)
	}
	if asString(asMap(asMap(hostImportRes)["item"])["sha256"]) != wavSHA {
		t.Fatalf("unexpected imported audio SHA: %#v", hostImportRes)
	}

	// 3) Guest with _share_endpoint pinned to dedicated GPU only accesses that endpoint (A05-7).
	const epHostOutID = "11112222333344445555666677778888"
	const epDedOutID = "88887777666655554444333322221111"
	h.provider.addManagedSession("ep-host-main", "L4", "STANDARD", true)
	h.provider.addManagedSession("ep-share-ded", "T4", "STANDARD", false)
	h.ctrl.mu.Lock()
	h.ctrl.instanceStates["ep-share-ded"] = &instanceCache{
		Runtime: map[string]any{"state": "ready", "id": "ep-share-ded"},
		ComfyOutputs: []any{
			map[string]any{"id": epDedOutID, "filename": "ded_stem.wav", "extension": "wav", "mime": "audio/wav", "size": len(wavBytes), "storage": "runtime"},
		},
	}
	h.ctrl.mu.Unlock()
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{"state": "ready", "id": "ep-host-main"},
		"comfy_outputs": []any{
			map[string]any{"id": epHostOutID, "filename": "host_stem.wav", "extension": "wav", "mime": "audio/wav", "size": len(wavBytes), "storage": "runtime"},
		},
	})
	var seenEndpoints []string
	h.provider.rpcFn = func(_ context.Context, method, path string, _ any, opts ColabOneRPCOptions) (any, error) {
		seenEndpoints = append(seenEndpoints, opts.Endpoint)
		if opts.Endpoint == "ep-share-ded" && strings.Contains(path, epDedOutID+"/asset") {
			return map[string]any{
				"data":      base64.StdEncoding.EncodeToString(wavBytes),
				"offset":    0,
				"size":      len(wavBytes),
				"filename":  "ded_stem.wav",
				"extension": "wav",
			}, nil
		}
		return nil, ErrNotFound
	}

	// Pinned to ep-share-ded: trying to import host's epHostOutID fails (stays on ep-share-ded).
	if _, err := h.ctrl.handleAudioLibraryImportOutput(ctx, map[string]any{
		"_share_id":       "23456789abcd",
		"_share_endpoint": "ep-share-ded",
		"output_id":       epHostOutID,
		"name":            "越权跨实例导入",
	}); err == nil {
		t.Fatal("expected dedicated-endpoint guest import to reject output on host endpoint")
	}
	// Importing epDedOutID pinned to ep-share-ded succeeds!
	dedRes, err := h.ctrl.handleAudioLibraryImportOutput(ctx, map[string]any{
		"_share_id":       "23456789abcd",
		"_share_endpoint": "ep-share-ded",
		"output_id":       epDedOutID,
		"name":            "专属实例干声",
	})
	if err != nil {
		t.Fatalf("dedicated-endpoint guest import failed: %v", err)
	}
	if asString(asMap(asMap(dedRes)["item"])["sha256"]) != wavSHA {
		t.Fatalf("unexpected dedicated import SHA: %#v", dedRes)
	}
	for _, ep := range seenEndpoints {
		if ep != "ep-share-ded" {
			t.Fatalf("expected all RPCs pinned to ep-share-ded, saw %q", ep)
		}
	}
}
