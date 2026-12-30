package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func makeDeterministicVideoPayload(size int, seed byte) []byte {
	data := make([]byte, size)
	for i := range data {
		data[i] = byte((i*37 + int(seed)*13 + (i >> 11)) & 0xff)
	}
	return data
}

type flushCountingRecorder struct {
	*httptest.ResponseRecorder
	flushes int
}

func (r *flushCountingRecorder) Flush() {
	r.flushes++
	r.ResponseRecorder.Flush()
}

func waitForRangeCondition(t *testing.T, timeout time.Duration, desc string, fn func() bool) {
	t.Helper()
	deadline := time.Now().Add(timeout)
	for time.Now().Before(deadline) {
		if fn() {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for %s", desc)
}

func TestLocalSSDFastPathRangeWindowAndFlushBehavior(t *testing.T) {
	// 18 MiB local video (> 16 MiB local open window, > 8 MiB remote max range)
	const fileSize = 18 << 20
	payload := makeDeterministicVideoPayload(fileSize, 3)
	sum := sha256.Sum256(payload)
	shaHex := hex.EncodeToString(sum[:])

	localID := "1010101010101010101010101010101a"
	cachedID := "2020202020202020202020202020202b"

	h := newTestHarness(t, false)

	// Seed a local_api 18 MiB MP4 file on disk.
	localDir := h.ctrl.localOutputsDir()
	if err := os.MkdirAll(localDir, 0o700); err != nil {
		t.Fatal(err)
	}
	localPath := filepath.Join(localDir, localID+".mp4")
	if err := os.WriteFile(localPath, payload, 0o600); err != nil {
		t.Fatal(err)
	}
	h.ctrl.localOutputsMu.Lock()
	if h.ctrl.localOutputsIndex == nil {
		h.ctrl.localOutputsIndex = &colabOneLocalOutputsIndex{
			Version: 1,
			Items:   make(map[string]*ColabOneLocalAPIOutputRecord),
		}
	}
	h.ctrl.localOutputsIndex.Items[localID] = &ColabOneLocalAPIOutputRecord{
		ID:        localID,
		Kind:      "video",
		Filename:  "h3_drama_compilation.mp4",
		Extension: "mp4",
		Mime:      "video/mp4",
		Size:      int64(fileSize),
		SHA256:    shaHex,
	}
	h.ctrl.localOutputsMu.Unlock()

	// 1) local_api open-ended Range: bytes=0- returns full 16 MiB slice (not capped at 2 MiB) and flushes once.
	reqLocal := httptest.NewRequest(http.MethodGet, "/media/outputs/"+localID, nil)
	reqLocal.Header.Set("Range", "bytes=0-")
	recLocal := &flushCountingRecorder{ResponseRecorder: httptest.NewRecorder()}
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recLocal, reqLocal, localID)
	if recLocal.Code != http.StatusPartialContent {
		t.Fatalf("local_api open Range expected 206, got %d body=%s", recLocal.Code, recLocal.Body.String())
	}
	if recLocal.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("expected Cache-Control: no-store, got %q", recLocal.Header().Get("Cache-Control"))
	}
	wantCR := fmt.Sprintf("bytes 0-%d/%d", colabOneMediaLocalOpenRangeWindowBytes-1, fileSize)
	if recLocal.Header().Get("Content-Range") != wantCR {
		t.Fatalf("local_api Content-Range=%q, want %q", recLocal.Header().Get("Content-Range"), wantCR)
	}
	if recLocal.Body.Len() != int(colabOneMediaLocalOpenRangeWindowBytes) {
		t.Fatalf("local_api body len=%d, want %d", recLocal.Body.Len(), colabOneMediaLocalOpenRangeWindowBytes)
	}
	if !bytes.Equal(recLocal.Body.Bytes(), payload[:colabOneMediaLocalOpenRangeWindowBytes]) {
		t.Fatal("local_api open Range payload mismatch")
	}
	if recLocal.flushes != 1 {
		t.Fatalf("expected single first-chunk flush for 16 MiB SSD stream, got %d flushes", recLocal.flushes)
	}

	// 2) local_api explicit 18 MiB range (> 8 MiB remote cap, <= 32 MiB local cap) returns all 18 MiB.
	reqExplicit := httptest.NewRequest(http.MethodGet, "/media/outputs/"+localID, nil)
	reqExplicit.Header.Set("Range", fmt.Sprintf("bytes=0-%d", fileSize-1))
	recExplicit := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recExplicit, reqExplicit, localID)
	if recExplicit.Code != http.StatusPartialContent || !bytes.Equal(recExplicit.Body.Bytes(), payload) {
		t.Fatalf("local_api explicit 18 MiB Range failed: code=%d len=%d", recExplicit.Code, recExplicit.Body.Len())
	}

	// 3) HEAD consistency for local_api (non-range returns full size 200; open range returns 16 MiB 206).
	headFullReq := httptest.NewRequest(http.MethodHead, "/media/outputs/"+localID, nil)
	headFullRec := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), headFullRec, headFullReq, localID)
	if headFullRec.Code != http.StatusOK ||
		headFullRec.Header().Get("Accept-Ranges") != "bytes" ||
		headFullRec.Header().Get("Content-Length") != strconv.Itoa(fileSize) {
		t.Fatalf("unexpected local HEAD headers: code=%d hdr=%v", headFullRec.Code, headFullRec.Header())
	}
	headRangeReq := httptest.NewRequest(http.MethodHead, "/media/outputs/"+localID, nil)
	headRangeReq.Header.Set("Range", "bytes=0-")
	headRangeRec := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), headRangeRec, headRangeReq, localID)
	if headRangeRec.Code != http.StatusPartialContent || headRangeRec.Header().Get("Content-Range") != wantCR {
		t.Fatalf("unexpected local HEAD range headers: code=%d cr=%q", headRangeRec.Code, headRangeRec.Header().Get("Content-Range"))
	}

	// 4) Full SSD cache hit (output-cache/<id>.bin) also uses 16 MiB local open window!
	cacheDir := h.ctrl.outputCacheDir()
	if err := os.MkdirAll(cacheDir, 0o700); err != nil {
		t.Fatal(err)
	}
	tmp, err := os.CreateTemp(cacheDir, ".outcache-test-*.tmp")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := tmp.Write(payload); err != nil {
		t.Fatal(err)
	}
	if err := tmp.Close(); err != nil {
		t.Fatal(err)
	}
	if ok, err := h.ctrl.commitTempToOutputCache(cachedID, tmp.Name(), int64(fileSize), shaHex, "mp4", "cached_clip.mp4", "video/mp4", 0); err != nil || !ok {
		t.Fatalf("commitTempToOutputCache failed: ok=%v err=%v", ok, err)
	}
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{"state": "ready", "id": "ep-local-ssd"},
		"comfy_outputs": []any{
			map[string]any{
				"id":        cachedID,
				"kind":      "video",
				"filename":  "cached_clip.mp4",
				"extension": "mp4",
				"mime":      "video/mp4",
				"size":      fileSize,
				"sha256":    shaHex,
			},
		},
	})
	reqCache := httptest.NewRequest(http.MethodGet, "/media/outputs/"+cachedID, nil)
	reqCache.Header.Set("Range", "bytes=0-")
	recCache := &flushCountingRecorder{ResponseRecorder: httptest.NewRecorder()}
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recCache, reqCache, cachedID)
	if recCache.Code != http.StatusPartialContent ||
		recCache.Header().Get("Content-Range") != wantCR ||
		!bytes.Equal(recCache.Body.Bytes(), payload[:colabOneMediaLocalOpenRangeWindowBytes]) {
		t.Fatalf("full SSD cache fast-path failed: code=%d cr=%q len=%d", recCache.Code, recCache.Header().Get("Content-Range"), recCache.Body.Len())
	}
	if recCache.flushes != 1 {
		t.Fatalf("expected 1 flush for full SSD cache fast-path, got %d", recCache.flushes)
	}
}

func TestOutputRangeCacheDriveHitPrefetchAndReloadPersistence(t *testing.T) {
	// 5 MiB (> 4 MiB default threshold) so block cache activates without any override!
	const fileSize = 5 << 20
	payload := makeDeterministicVideoPayload(fileSize, 7)
	sum := sha256.Sum256(payload)
	shaHex := hex.EncodeToString(sum[:])
	driveID := "3030303030303030303030303030303a"

	var (
		mu             sync.Mutex
		driveRequests  []string
		block1DoneChan = make(chan struct{}, 1)
	)
	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/files/file-drive-5m" || r.URL.Query().Get("alt") != "media" {
			http.NotFound(w, r)
			return
		}
		rng := r.Header.Get("Range")
		mu.Lock()
		driveRequests = append(driveRequests, rng)
		mu.Unlock()

		var start, end int
		if _, err := fmt.Sscanf(rng, "bytes=%d-%d", &start, &end); err != nil {
			http.Error(w, "bad range", http.StatusBadRequest)
			return
		}
		if end >= len(payload) {
			end = len(payload) - 1
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payload)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(payload[start : end+1])
		if start == int(colabOneMediaRangeBlockBytes) {
			select {
			case block1DoneChan <- struct{}{}:
			default:
			}
		}
	}))
	defer mockDrive.Close()

	cfgDir := t.TempDir()
	h := newTestHarnessWithDir(t, cfgDir, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.auth.driveScope = true
	h.auth.requiresQuota = false
	_ = h.vault.Set("colab", map[string]any{"token": "tok-range-drive"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-range-drive"})

	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-range-drive"] = map[string]*ColabOneDriveOutputRecord{
		driveID: {
			ID:          driveID,
			Kind:        "video",
			Filename:    "drama_ep1.mp4",
			Extension:   "mp4",
			Mime:        "video/mp4",
			Size:        int64(fileSize),
			SHA256:      shaHex,
			DriveSynced: true,
			DriveMode:   "drive_api",
			DriveFileID: "file-drive-5m",
		},
	}
	h.ctrl.mu.Unlock()

	// 1) First Range: bytes=0- fetches block 0, serves exact 2 MiB 206, and prefetches block 1.
	req0 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	req0.Header.Set("Range", "bytes=0-")
	rec0 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), rec0, req0, driveID)
	if rec0.Code != http.StatusPartialContent {
		t.Fatalf("first Range expected 206, got %d body=%s", rec0.Code, rec0.Body.String())
	}
	if rec0.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("expected Cache-Control: no-store, got %q", rec0.Header().Get("Cache-Control"))
	}
	wantCR0 := fmt.Sprintf("bytes 0-%d/%d", colabOneMediaRangeBlockBytes-1, fileSize)
	if rec0.Header().Get("Content-Range") != wantCR0 {
		t.Fatalf("Content-Range=%q, want %q", rec0.Header().Get("Content-Range"), wantCR0)
	}
	if !bytes.Equal(rec0.Body.Bytes(), payload[:colabOneMediaRangeBlockBytes]) {
		t.Fatal("block 0 body mismatch")
	}

	// Wait for background prefetch of block 1 to finish committing to disk.
	select {
	case <-block1DoneChan:
	case <-time.After(3 * time.Second):
		t.Fatal("timed out waiting for background prefetch of block 1")
	}
	waitForRangeCondition(t, 3*time.Second, "block 1 committed to range cache", func() bool {
		f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(driveID, 1, int64(fileSize), shaHex)
		if hit {
			_ = f.Close()
		}
		return hit
	})

	mu.Lock()
	reqsAfterWarm := len(driveRequests)
	mu.Unlock()
	if reqsAfterWarm != 2 {
		t.Fatalf("expected exactly 2 Drive requests (block 0 + prefetched block 1), got %d: %v", reqsAfterWarm, driveRequests)
	}

	// 2) Repeat Range: bytes=0- hits block 0 cache with ZERO extra Drive requests (block 1 already cached so no extra prefetch!).
	reqRepeat := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	reqRepeat.Header.Set("Range", "bytes=0-")
	recRepeat := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recRepeat, reqRepeat, driveID)
	if recRepeat.Code != http.StatusPartialContent || !bytes.Equal(recRepeat.Body.Bytes(), payload[:colabOneMediaRangeBlockBytes]) {
		t.Fatalf("repeat bytes=0- mismatch: code=%d len=%d", recRepeat.Code, recRepeat.Body.Len())
	}

	// 3) Sub-range backward seek bytes=1024-4095 hits block 0 with ZERO extra Drive requests.
	reqSub := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	reqSub.Header.Set("Range", "bytes=1024-4095")
	recSub := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recSub, reqSub, driveID)
	if recSub.Code != http.StatusPartialContent || !bytes.Equal(recSub.Body.Bytes(), payload[1024:4096]) {
		t.Fatalf("sub-range seek mismatch: code=%d len=%d", recSub.Code, recSub.Body.Len())
	}

	mu.Lock()
	reqsBeforeBlock1 := len(driveRequests)
	mu.Unlock()
	if reqsBeforeBlock1 != 2 {
		t.Fatalf("expected 0 extra Drive requests for repeat & sub-range seeks, got %d: %v", reqsBeforeBlock1, driveRequests)
	}

	// 4) Subsequent Range: bytes=2097152- hits prefetched block 1 with ZERO extra Drive requests for block 1
	//    (it will trigger background prefetch of block 2 [4194304..5242879]).
	reqBlock1 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	reqBlock1.Header.Set("Range", "bytes=2097152-")
	recBlock1 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recBlock1, reqBlock1, driveID)
	if recBlock1.Code != http.StatusPartialContent ||
		!bytes.Equal(recBlock1.Body.Bytes(), payload[colabOneMediaRangeBlockBytes:colabOneMediaRangeBlockBytes*2]) {
		t.Fatalf("prefetched block 1 serve mismatch: code=%d len=%d", recBlock1.Code, recBlock1.Body.Len())
	}

	// Wait for block 2 prefetch to complete, then verify total Drive requests is 3 (blocks 0, 1, 2 — NEVER re-fetched block 1!).
	waitForRangeCondition(t, 3*time.Second, "block 2 committed to range cache", func() bool {
		f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(driveID, 2, int64(fileSize), shaHex)
		if hit {
			_ = f.Close()
		}
		return hit
	})
	mu.Lock()
	allReqs := append([]string(nil), driveRequests...)
	mu.Unlock()
	if len(allReqs) != 3 {
		t.Fatalf("expected exactly 3 total Drive requests (blocks 0, 1, 2), got %d: %v", len(allReqs), allReqs)
	}
	if allReqs[0] != "bytes=0-2097151" || allReqs[1] != "bytes=2097152-4194303" || allReqs[2] != "bytes=4194304-5242879" {
		t.Fatalf("unexpected Drive request ranges: %v", allReqs)
	}

	// 5) Reload controller with same ConfigDir: persisted blocks-index.json serves all blocks with 0 Drive calls!
	h.ctrl.Close()
	h2 := newTestHarnessWithDir(t, cfgDir, false)
	h2.ctrl.driveAPIBaseURL = mockDrive.URL
	h2.ctrl.driveHTTPClient = mockDrive.Client()
	h2.auth.driveScope = true
	h2.auth.requiresQuota = false
	_ = h2.vault.Set("colab", map[string]any{"token": "tok-range-drive"})
	_ = h2.vault.Set("google_profile", map[string]any{"sub": "sub-range-drive"})
	h2.ctrl.mu.Lock()
	h2.ctrl.driveOutputs["sub:sub-range-drive"] = map[string]*ColabOneDriveOutputRecord{
		driveID: {
			ID:          driveID,
			Kind:        "video",
			Filename:    "drama_ep1.mp4",
			Extension:   "mp4",
			Mime:        "video/mp4",
			Size:        int64(fileSize),
			SHA256:      shaHex,
			DriveSynced: true,
			DriveMode:   "drive_api",
			DriveFileID: "file-drive-5m",
		},
	}
	h2.ctrl.mu.Unlock()

	reqReload := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	reqReload.Header.Set("Range", "bytes=4194304-")
	recReload := httptest.NewRecorder()
	h2.ctrl.ServeOutputMediaHTTP(context.Background(), recReload, reqReload, driveID)
	if recReload.Code != http.StatusPartialContent || !bytes.Equal(recReload.Body.Bytes(), payload[4<<20:]) {
		t.Fatalf("reloaded block 2 serve failed: code=%d len=%d", recReload.Code, recReload.Body.Len())
	}
	mu.Lock()
	afterReloadReqs := len(driveRequests)
	mu.Unlock()
	if afterReloadReqs != 3 {
		t.Fatalf("expected 0 extra Drive requests after controller reload, got %d total", afterReloadReqs)
	}
}

func TestOutputRangeCacheRuntimeMultiBlockBoundaryAndRepeatHits(t *testing.T) {
	// 5 MiB runtime video (> 4 MiB threshold)
	const fileSize = 5 << 20
	payload := makeDeterministicVideoPayload(fileSize, 11)
	sum := sha256.Sum256(payload)
	shaHex := hex.EncodeToString(sum[:])
	rtID := "4040404040404040404040404040404b"

	var rpcCalls atomic.Int32
	h := newTestHarness(t, false)
	h.provider.addManagedSession("ep-range-rt", "A100", "STANDARD", true)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		rpcCalls.Add(1)
		parts := strings.Split(path, "offset=")
		off, _ := strconv.Atoi(parts[1])
		end := off + int(colabOneMediaRuntimeChunkBytes)
		if end > len(payload) {
			end = len(payload)
		}
		return map[string]any{
			"data":      base64.StdEncoding.EncodeToString(payload[off:end]),
			"offset":    off,
			"size":      len(payload),
			"sha256":    shaHex,
			"mime":      "video/mp4",
			"extension": "mp4",
			"filename":  "rt_long.mp4",
		}, nil
	}
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{"state": "ready", "id": "ep-range-rt"},
		"comfy_outputs": []any{
			map[string]any{
				"id":        rtID,
				"kind":      "video",
				"filename":  "rt_long.mp4",
				"extension": "mp4",
				"mime":      "video/mp4",
				"size":      fileSize,
				"sha256":    shaHex,
			},
		},
	})

	// Multi-block range spanning block 0 / block 1 boundary (2,097,152): bytes=2000000-2200000
	// Window is 200,001 bytes (< 512 KiB, explicit end) so it populates blocks 0 and 1 without prefetching block 2!
	reqSpan := httptest.NewRequest(http.MethodGet, "/media/outputs/"+rtID, nil)
	reqSpan.Header.Set("Range", "bytes=2000000-2200000")
	recSpan := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recSpan, reqSpan, rtID)
	if recSpan.Code != http.StatusPartialContent {
		t.Fatalf("runtime multi-block Range expected 206, got %d body=%s", recSpan.Code, recSpan.Body.String())
	}
	wantCR := fmt.Sprintf("bytes 2000000-2200000/%d", fileSize)
	if recSpan.Header().Get("Content-Range") != wantCR {
		t.Fatalf("Content-Range=%q, want %q", recSpan.Header().Get("Content-Range"), wantCR)
	}
	if !bytes.Equal(recSpan.Body.Bytes(), payload[2000000:2200001]) {
		t.Fatalf("runtime multi-block body mismatch (len=%d)", recSpan.Body.Len())
	}
	rpcsAfterSpan := rpcCalls.Load()
	if rpcsAfterSpan == 0 {
		t.Fatal("expected initial RPCs to populate blocks 0 and 1")
	}

	// Repeat the exact same multi-block range AND a sub-range in block 0 + block 1 -> ZERO extra RPCs!
	for _, rng := range []string{"bytes=2000000-2200000", "bytes=0-4095", "bytes=3000000-3004095"} {
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+rtID, nil)
		req.Header.Set("Range", rng)
		rec := httptest.NewRecorder()
		h.ctrl.ServeOutputMediaHTTP(context.Background(), rec, req, rtID)
		var s, e int
		_, _ = fmt.Sscanf(rng, "bytes=%d-%d", &s, &e)
		if rec.Code != http.StatusPartialContent || !bytes.Equal(rec.Body.Bytes(), payload[s:e+1]) {
			t.Fatalf("repeat runtime Range %s failed: code=%d len=%d", rng, rec.Code, rec.Body.Len())
		}
	}
	if got := rpcCalls.Load(); got != rpcsAfterSpan {
		t.Fatalf("expected 0 extra runtime RPCs on cached repeat seeks, got %d -> %d", rpcsAfterSpan, got)
	}
}

func TestOutputRangeCacheDriveFallbackToRuntime(t *testing.T) {
	const fileSize = 5 << 20
	payload := makeDeterministicVideoPayload(fileSize, 19)
	sum := sha256.Sum256(payload)
	shaHex := hex.EncodeToString(sum[:])
	outID := "5050505050505050505050505050505c"

	var driveHits atomic.Int32
	var rtHits atomic.Int32
	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		driveHits.Add(1)
		http.NotFound(w, r)
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.auth.driveScope = true
	h.auth.requiresQuota = false
	_ = h.vault.Set("colab", map[string]any{"token": "tok-fb"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-fb"})

	h.provider.addManagedSession("ep-fb", "A100", "STANDARD", true)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		rtHits.Add(1)
		parts := strings.Split(path, "offset=")
		off, _ := strconv.Atoi(parts[1])
		end := off + int(colabOneMediaRuntimeChunkBytes)
		if end > len(payload) {
			end = len(payload)
		}
		return map[string]any{
			"data":      base64.StdEncoding.EncodeToString(payload[off:end]),
			"offset":    off,
			"size":      len(payload),
			"sha256":    shaHex,
			"mime":      "video/mp4",
			"extension": "mp4",
			"filename":  "fallback.mp4",
		}, nil
	}

	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-fb"] = map[string]*ColabOneDriveOutputRecord{
		outID: {
			ID:          outID,
			Kind:        "video",
			Filename:    "fallback.mp4",
			Extension:   "mp4",
			Mime:        "video/mp4",
			Size:        int64(fileSize),
			SHA256:      shaHex,
			DriveSynced: true,
			DriveMode:   "drive_api",
			DriveFileID: "fid-missing",
		},
	}
	h.ctrl.mu.Unlock()
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{"state": "ready", "id": "ep-fb"},
		"comfy_outputs": []any{
			map[string]any{
				"id":        outID,
				"kind":      "video",
				"filename":  "fallback.mp4",
				"extension": "mp4",
				"mime":      "video/mp4",
				"size":      fileSize,
				"sha256":    shaHex,
			},
		},
	})

	// Explicit small range (16 KiB) in block 0: Drive 404 triggers runtime fallback and populates block 0 cache!
	req1 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
	req1.Header.Set("Range", "bytes=0-16383")
	rec1 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), rec1, req1, outID)
	if rec1.Code != http.StatusPartialContent || !bytes.Equal(rec1.Body.Bytes(), payload[:16384]) {
		t.Fatalf("Drive fallback block miss failed: code=%d len=%d body=%s", rec1.Code, rec1.Body.Len(), rec1.Body.String())
	}
	if driveHits.Load() != 1 || rtHits.Load() == 0 {
		t.Fatalf("expected 1 Drive attempt + runtime fallback RPCs, got drive=%d rt=%d", driveHits.Load(), rtHits.Load())
	}
	rtAfterFirst := rtHits.Load()

	// Repeat seek within block 0 hits local block cache with 0 Drive and 0 Runtime calls!
	req2 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
	req2.Header.Set("Range", "bytes=4096-8191")
	rec2 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), rec2, req2, outID)
	if rec2.Code != http.StatusPartialContent || !bytes.Equal(rec2.Body.Bytes(), payload[4096:8192]) {
		t.Fatalf("cached post-fallback seek failed: code=%d len=%d", rec2.Code, rec2.Body.Len())
	}
	if driveHits.Load() != 1 || rtHits.Load() != rtAfterFirst {
		t.Fatalf("expected 0 extra upstream requests after fallback cached block 0, got drive=%d rt=%d", driveHits.Load(), rtHits.Load())
	}

	// Without runtime, Drive 404 returns HTTP 404 (not 502).
	h.ctrl.evictLocalOutputCache(outID)
	h.ctrl.mu.Lock()
	delete(h.ctrl.instanceStates, "ep-fb")
	h.ctrl.mu.Unlock()
	h.ctrl.Update(map[string]any{"runtime": map[string]any{"state": "stopped"}, "comfy_outputs": []any{}})
	req404 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
	req404.Header.Set("Range", "bytes=0-16383")
	rec404 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTPWithOptions(context.Background(), rec404, req404, outID, ColabOneOutputMediaOptions{SanitizeErrors: true})
	if rec404.Code != http.StatusNotFound || !strings.Contains(rec404.Body.String(), "作品不存在") {
		t.Fatalf("expected sanitized 404 when Drive fails without runtime, got %d body=%s", rec404.Code, rec404.Body.String())
	}
}

func TestOutputRangeCacheSingleFlightCoalescingAndPartialCancel(t *testing.T) {
	const fileSize = 5 << 20
	payload := makeDeterministicVideoPayload(fileSize, 23)
	outID := "6060606060606060606060606060606d"

	var driveCalls atomic.Int32
	started := make(chan struct{}, 1)
	gate := make(chan struct{})

	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		driveCalls.Add(1)
		select {
		case started <- struct{}{}:
		default:
		}
		select {
		case <-gate:
		case <-r.Context().Done():
			return
		}
		var start, end int
		_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
		if end >= len(payload) {
			end = len(payload) - 1
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payload)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(payload[start : end+1])
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-sf"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-sf"})
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-sf"] = map[string]*ColabOneDriveOutputRecord{
		outID: {
			ID: outID, Kind: "video", Filename: "sf.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-sf-blk",
		},
	}
	h.ctrl.mu.Unlock()

	const parallel = 6
	ctxCancel, cancelFirst := context.WithCancel(context.Background())
	var wg sync.WaitGroup
	codes := make([]int, parallel)
	bodies := make([][]byte, parallel)

	for i := 0; i < parallel; i++ {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			reqCtx := context.Background()
			if idx == 0 {
				reqCtx = ctxCancel
			}
			// Explicit sub-range (< 512 KiB) so no block 1 prefetch interferes with driveCalls count.
			req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil).WithContext(reqCtx)
			req.Header.Set("Range", "bytes=0-4095")
			rec := httptest.NewRecorder()
			h.ctrl.ServeOutputMediaHTTP(reqCtx, rec, req, outID)
			codes[idx] = rec.Code
			bodies[idx] = rec.Body.Bytes()
		}(i)
	}

	select {
	case <-started:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for single-flight Drive request")
	}
	fk := outputRangeBlockFlightKey("drive", outID, 0)
	waitForRangeCondition(t, 2*time.Second, "all 6 waiters attached to single-flight", func() bool {
		h.ctrl.outputCacheMu.Lock()
		fl := h.ctrl.outputRangeCacheInflight[fk]
		w := 0
		if fl != nil {
			w = fl.waiters
		}
		h.ctrl.outputCacheMu.Unlock()
		return w == parallel
	})

	// Cancel waiter 0 ONLY, wait for waiter count to decrement, then release gate.
	cancelFirst()
	waitForRangeCondition(t, 2*time.Second, "waiter 0 detached from single-flight", func() bool {
		h.ctrl.outputCacheMu.Lock()
		fl := h.ctrl.outputRangeCacheInflight[fk]
		w := 0
		if fl != nil {
			w = fl.waiters
		}
		h.ctrl.outputCacheMu.Unlock()
		return w == parallel-1
	})
	close(gate)
	wg.Wait()

	for i := 1; i < parallel; i++ {
		if codes[i] != http.StatusPartialContent || !bytes.Equal(bodies[i], payload[:4096]) {
			t.Fatalf("waiter %d expected 206 with exact 4096 bytes, got code=%d len=%d", i, codes[i], len(bodies[i]))
		}
	}
	if got := driveCalls.Load(); got != 1 {
		t.Fatalf("expected exactly 1 Drive fetch for %d concurrent block requests, got %d", parallel, got)
	}

	// Verify cancelling ALL waiters cancels the upstream Drive flight cleanly.
	outID2 := "6161616161616161616161616161616e"
	started2 := make(chan struct{}, 1)
	upstreamCancelled := make(chan struct{}, 1)
	mockBlock := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case started2 <- struct{}{}:
		default:
		}
		<-r.Context().Done()
		select {
		case upstreamCancelled <- struct{}{}:
		default:
		}
	}))
	defer mockBlock.Close()

	h.ctrl.driveAPIBaseURL = mockBlock.URL
	h.ctrl.driveHTTPClient = mockBlock.Client()
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-sf"][outID2] = &ColabOneDriveOutputRecord{
		ID: outID2, Kind: "video", Filename: "sf2.mp4", Extension: "mp4", Mime: "video/mp4",
		Size: int64(fileSize), DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-sf-blk2",
	}
	h.ctrl.mu.Unlock()

	ctxA, cancelA := context.WithCancel(context.Background())
	ctxB, cancelB := context.WithCancel(context.Background())
	var wg2 sync.WaitGroup
	wg2.Add(2)
	for _, rc := range []context.Context{ctxA, ctxB} {
		go func(c context.Context) {
			defer wg2.Done()
			req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID2, nil).WithContext(c)
			req.Header.Set("Range", "bytes=0-4095")
			h.ctrl.ServeOutputMediaHTTP(c, httptest.NewRecorder(), req, outID2)
		}(rc)
	}
	select {
	case <-started2:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for second single-flight")
	}
	fk2 := outputRangeBlockFlightKey("drive", outID2, 0)
	waitForRangeCondition(t, 2*time.Second, "both waiters attached to second single-flight", func() bool {
		h.ctrl.outputCacheMu.Lock()
		fl := h.ctrl.outputRangeCacheInflight[fk2]
		w := 0
		if fl != nil {
			w = fl.waiters
		}
		h.ctrl.outputCacheMu.Unlock()
		return w == 2
	})
	cancelA()
	cancelB()
	wg2.Wait()

	select {
	case <-upstreamCancelled:
	case <-time.After(2 * time.Second):
		t.Fatal("expected upstream Drive block request to cancel when all waiters cancelled")
	}
}

func TestOutputRangeCacheLRUEvictionByBytesAndEntries(t *testing.T) {
	// 6 MiB = 3 full 2 MiB blocks
	const fileSize = 6 << 20
	payload := makeDeterministicVideoPayload(fileSize, 29)
	outID := "7070707070707070707070707070707e"

	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var start, end int
		_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
		if end >= len(payload) {
			end = len(payload) - 1
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payload)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(payload[start : end+1])
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	// Allow only 2 blocks (4 MiB) in the range cache!
	h.ctrl.outputRangeCacheMaxBytes = 4 << 20
	h.ctrl.outputRangeCacheMaxEntries = 10
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-lru"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-lru"})
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-lru"] = map[string]*ColabOneDriveOutputRecord{
		outID: {
			ID: outID, Kind: "video", Filename: "lru.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-lru",
		},
	}
	h.ctrl.mu.Unlock()

	fetchBlock := func(blockIdx int64) {
		t.Helper()
		start := blockIdx * colabOneMediaRangeBlockBytes
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", start, start+1023))
		rec := httptest.NewRecorder()
		h.ctrl.ServeOutputMediaHTTP(context.Background(), rec, req, outID)
		if rec.Code != http.StatusPartialContent || !bytes.Equal(rec.Body.Bytes(), payload[start:start+1024]) {
			t.Fatalf("fetchBlock(%d) failed: code=%d len=%d", blockIdx, rec.Code, rec.Body.Len())
		}
	}

	// Populate block 0 and block 1 (total 4 MiB == cap) with deterministic timestamps.
	fetchBlock(0)
	fetchBlock(1)
	h.ctrl.outputCacheMu.Lock()
	h.ctrl.outputRangeCacheIndex.Entries[outputRangeBlockKey(outID, 0)].LastAccess = 1000
	h.ctrl.outputRangeCacheIndex.Entries[outputRangeBlockKey(outID, 0)].CreatedAt = 1000
	h.ctrl.outputRangeCacheIndex.Entries[outputRangeBlockKey(outID, 1)].LastAccess = 2000
	h.ctrl.outputRangeCacheIndex.Entries[outputRangeBlockKey(outID, 1)].CreatedAt = 2000
	h.ctrl.outputCacheMu.Unlock()

	// Touch block 0 so its LastAccess updates to nowUnixFloat() (> 2000), making block 1 LRU.
	fetchBlock(0)

	// Populate block 2 -> total 6 MiB > 4 MiB cap -> must evict block 1, keeping block 0 and block 2!
	fetchBlock(2)

	if f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(outID, 1, int64(fileSize), ""); hit {
		_ = f.Close()
		t.Fatal("expected block 1 to be evicted by LRU byte cap")
	}
	if _, err := os.Stat(filepath.Join(h.ctrl.outputRangeCacheDir(), outputRangeBlockFilename(outID, 1))); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected evicted block 1 .blk removed from disk, stat err=%v", err)
	}
	for _, kept := range []int64{0, 2} {
		if f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(outID, kept, int64(fileSize), ""); !hit {
			t.Fatalf("expected block %d to remain cached after LRU eviction", kept)
		} else {
			_ = f.Close()
		}
	}

	// Entry-count cap: shrink maxEntries to 1 and fetch block 1 -> only 1 block remains.
	h.ctrl.outputRangeCacheMaxEntries = 1
	fetchBlock(1)
	h.ctrl.outputCacheMu.Lock()
	entryCount := len(h.ctrl.outputRangeCacheIndex.Entries)
	h.ctrl.outputCacheMu.Unlock()
	if entryCount != 1 {
		t.Fatalf("expected 1 cached block after maxEntries=1, got %d", entryCount)
	}
}

func TestOutputRangeCacheEvictionAndAccountSwitchWipeAndCancel(t *testing.T) {
	const fileSize = 5 << 20
	payload := makeDeterministicVideoPayload(fileSize, 31)
	idA := "8080808080808080808080808080808a"
	idB := "8181818181818181818181818181818b"

	blockStarted := make(chan struct{}, 2)
	blockCancelled := make(chan struct{}, 2)
	var blockHold atomic.Bool

	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if blockHold.Load() {
			select {
			case blockStarted <- struct{}{}:
			default:
			}
			<-r.Context().Done()
			select {
			case blockCancelled <- struct{}{}:
			default:
			}
			return
		}
		var start, end int
		_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
		if end >= len(payload) {
			end = len(payload) - 1
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payload)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(payload[start : end+1])
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-ev"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-ev"})
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-ev"] = map[string]*ColabOneDriveOutputRecord{
		idA: {
			ID: idA, Kind: "video", Filename: "a.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-a",
		},
		idB: {
			ID: idB, Kind: "video", Filename: "b.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-b",
		},
	}
	h.ctrl.mu.Unlock()

	// Warm block 0 for idA and idB.
	for _, id := range []string{idA, idB} {
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+id, nil)
		req.Header.Set("Range", "bytes=0-1023")
		rec := httptest.NewRecorder()
		h.ctrl.ServeOutputMediaHTTP(context.Background(), rec, req, id)
		if rec.Code != http.StatusPartialContent {
			t.Fatalf("warm %s failed: code=%d", id, rec.Code)
		}
	}

	// Start in-flight fetch for idA block 1, then call evictLocalOutputCache(idA).
	blockHold.Store(true)
	metaA := &ColabOneOutputMediaMeta{
		ID: idA, Size: int64(fileSize), Mime: "video/mp4", Extension: "mp4",
		Filename: "a.mp4", Source: "drive", DriveFileID: "fid-a",
	}
	waitErrCh := make(chan error, 1)
	go func() {
		f, _, _, err := h.ctrl.ensureRangeBlockCached(context.Background(), metaA, "drive", 1)
		if f != nil {
			_ = f.Close()
		}
		waitErrCh <- err
	}()
	select {
	case <-blockStarted:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for idA block 1 flight start")
	}

	h.ctrl.evictLocalOutputCache(idA)
	select {
	case <-blockCancelled:
	case <-time.After(2 * time.Second):
		t.Fatal("expected evictLocalOutputCache to cancel in-flight block fetch")
	}
	if err := <-waitErrCh; !errors.Is(err, errOutputCacheSkipped) {
		t.Fatalf("expected evicted block waiter to get errOutputCacheSkipped, got %v", err)
	}
	if _, err := os.Stat(filepath.Join(h.ctrl.outputRangeCacheDir(), outputRangeBlockFilename(idA, 0))); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected idA block 0 deleted on evictLocalOutputCache, stat err=%v", err)
	}
	// idB block 0 must still exist!
	if _, err := os.Stat(filepath.Join(h.ctrl.outputRangeCacheDir(), outputRangeBlockFilename(idB, 0))); err != nil {
		t.Fatalf("expected idB block 0 unaffected by idA eviction, stat err=%v", err)
	}

	// Start in-flight fetch for idB block 1, then call resetOutputCacheForAccountSwitch().
	metaB := &ColabOneOutputMediaMeta{
		ID: idB, Size: int64(fileSize), Mime: "video/mp4", Extension: "mp4",
		Filename: "b.mp4", Source: "drive", DriveFileID: "fid-b",
	}
	waitErrBCh := make(chan error, 1)
	go func() {
		f, _, _, err := h.ctrl.ensureRangeBlockCached(context.Background(), metaB, "drive", 1)
		if f != nil {
			_ = f.Close()
		}
		waitErrBCh <- err
	}()
	select {
	case <-blockStarted:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for idB block 1 flight start")
	}

	h.ctrl.resetOutputCacheForAccountSwitch()
	select {
	case <-blockCancelled:
	case <-time.After(2 * time.Second):
		t.Fatal("expected resetOutputCacheForAccountSwitch to cancel in-flight block fetch")
	}
	if err := <-waitErrBCh; !errors.Is(err, errOutputCacheSkipped) {
		t.Fatalf("expected account-switch evicted block waiter to get errOutputCacheSkipped, got %v", err)
	}
	if _, err := os.Stat(filepath.Join(h.ctrl.outputRangeCacheDir(), outputRangeBlockFilename(idB, 0))); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected idB block 0 deleted on account switch, stat err=%v", err)
	}
	if _, err := os.Stat(h.ctrl.outputRangeCacheIndexPath()); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected blocks-index.json deleted on account switch, stat err=%v", err)
	}
}

func TestOutputRangeCacheRuntimeOnlyIsolation(t *testing.T) {
	const fileSize = 5 << 20
	drivePayload := makeDeterministicVideoPayload(fileSize, 41)
	rtPayload := makeDeterministicVideoPayload(fileSize, 43)
	driveID := "9090909090909090909090909090909a"
	rtID := "9191919191919191919191919191919b"

	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var start, end int
		_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
		if end >= len(drivePayload) {
			end = len(drivePayload) - 1
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(drivePayload)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(drivePayload[start : end+1])
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-iso"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-iso"})
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-iso"] = map[string]*ColabOneDriveOutputRecord{
		driveID: {
			ID: driveID, Kind: "video", Filename: "host_drive.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-host",
		},
	}
	h.ctrl.mu.Unlock()

	// 1) Host warms Drive block 0 in output-cache/blocks/.
	reqHost := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	reqHost.Header.Set("Range", "bytes=0-4095")
	recHost := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recHost, reqHost, driveID)
	if recHost.Code != http.StatusPartialContent || !bytes.Equal(recHost.Body.Bytes(), drivePayload[:4096]) {
		t.Fatalf("host Drive warm failed: code=%d", recHost.Code)
	}
	if _, err := os.Stat(filepath.Join(h.ctrl.outputRangeCacheDir(), outputRangeBlockFilename(driveID, 0))); err != nil {
		t.Fatalf("expected host block 0 cached on disk: %v", err)
	}

	// 2) Guest RuntimeOnly MUST NOT read host Drive block cache even when GPU is ready.
	var rtRPCs atomic.Int32
	h.provider.addManagedSession("ep-guest", "L4", "STANDARD", true)
	h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
		if strings.Contains(path, driveID) {
			return nil, ErrNotFound
		}
		rtRPCs.Add(1)
		parts := strings.Split(path, "offset=")
		off, _ := strconv.Atoi(parts[1])
		end := off + int(colabOneMediaRuntimeChunkBytes)
		if end > len(rtPayload) {
			end = len(rtPayload)
		}
		return map[string]any{
			"data":      base64.StdEncoding.EncodeToString(rtPayload[off:end]),
			"offset":    off,
			"size":      len(rtPayload),
			"mime":      "video/mp4",
			"extension": "mp4",
			"filename":  "guest_rt.mp4",
		}, nil
	}
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{"state": "ready", "id": "ep-guest"},
		"comfy_outputs": []any{
			map[string]any{
				"id": rtID, "kind": "video", "filename": "guest_rt.mp4",
				"extension": "mp4", "mime": "video/mp4", "size": fileSize, "storage": "runtime",
			},
		},
	})

	reqGuestDrive := httptest.NewRequest(http.MethodGet, "/media/outputs/"+driveID, nil)
	reqGuestDrive.Header.Set("Range", "bytes=0-4095")
	recGuestDrive := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTPWithOptions(context.Background(), recGuestDrive, reqGuestDrive, driveID, ColabOneOutputMediaOptions{RuntimeOnly: true})
	if recGuestDrive.Code != http.StatusNotFound {
		t.Fatalf("RuntimeOnly guest MUST NOT read host Drive block cache, got code=%d", recGuestDrive.Code)
	}

	// 3) Guest RuntimeOnly streaming a large Runtime video MUST NOT populate host block cache!
	reqGuestRT := httptest.NewRequest(http.MethodGet, "/media/outputs/"+rtID, nil)
	reqGuestRT.Header.Set("Range", "bytes=0-4095")
	recGuestRT := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTPWithOptions(context.Background(), recGuestRT, reqGuestRT, rtID, ColabOneOutputMediaOptions{RuntimeOnly: true})
	if recGuestRT.Code != http.StatusPartialContent || !bytes.Equal(recGuestRT.Body.Bytes(), rtPayload[:4096]) {
		t.Fatalf("RuntimeOnly guest runtime stream failed: code=%d len=%d", recGuestRT.Code, recGuestRT.Body.Len())
	}
	if _, err := os.Stat(filepath.Join(h.ctrl.outputRangeCacheDir(), outputRangeBlockFilename(rtID, 0))); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("RuntimeOnly guest MUST NOT write host range block cache, stat err=%v", err)
	}
}

func TestOutputRangeCacheSymlinkSafetyAndSHA256SizeInvalidation(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("symlink creation requires elevated privileges on Windows")
	}
	const fileSize = 5 << 20
	payloadV1 := makeDeterministicVideoPayload(fileSize, 51)
	payloadV2 := makeDeterministicVideoPayload(fileSize, 53)
	sum1 := sha256.Sum256(payloadV1)
	sum2 := sha256.Sum256(payloadV2)
	sha1Hex := hex.EncodeToString(sum1[:])
	sha2Hex := hex.EncodeToString(sum2[:])

	symID := "a0a0a0a0a0a0a0a0a0a0a0a0a0a0a0aa"
	shaID := "b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0bb"

	var (
		mu             sync.Mutex
		activePayload  = payloadV1
		driveCallCount int
	)
	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		src := activePayload
		driveCallCount++
		mu.Unlock()
		var start, end int
		_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
		if end >= len(src) {
			end = len(src) - 1
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(src)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(src[start : end+1])
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-sec"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-sec"})

	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-sec"] = map[string]*ColabOneDriveOutputRecord{
		symID: {
			ID: symID, Kind: "video", Filename: "sym.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), SHA256: sha1Hex, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-sym",
		},
		shaID: {
			ID: shaID, Kind: "video", Filename: "sha.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), SHA256: sha1Hex, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-sha",
		},
	}
	h.ctrl.mu.Unlock()

	// 1) Symlinked .blk file is rejected on open AND commit, outside target is untouched,
	//    and HTTP streaming falls back seamlessly to direct Drive streaming!
	blocksDir := h.ctrl.outputRangeCacheDir()
	if err := os.MkdirAll(blocksDir, 0o700); err != nil {
		t.Fatal(err)
	}
	outside := filepath.Join(t.TempDir(), "secret-target.bin")
	if err := os.WriteFile(outside, []byte("DO-NOT-OVERWRITE"), 0o600); err != nil {
		t.Fatal(err)
	}
	symBlkPath := filepath.Join(blocksDir, outputRangeBlockFilename(symID, 0))
	if err := os.Symlink(outside, symBlkPath); err != nil {
		t.Fatal(err)
	}
	h.ctrl.outputCacheMu.Lock()
	idx := h.ctrl.loadOutputRangeCacheIndexLocked()
	idx.Entries[outputRangeBlockKey(symID, 0)] = &colabOneOutputRangeBlockEntry{
		ID: symID, BlockIdx: 0, FileSize: int64(fileSize), BlockLen: colabOneMediaRangeBlockBytes,
		SHA256: sha1Hex, LastAccess: nowUnixFloat(),
	}
	h.ctrl.outputCacheMu.Unlock()

	if f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(symID, 0, int64(fileSize), sha1Hex); hit {
		_ = f.Close()
		t.Fatal("expected symlink .blk rejected on open")
	}

	reqSym := httptest.NewRequest(http.MethodGet, "/media/outputs/"+symID, nil)
	reqSym.Header.Set("Range", "bytes=0-1023")
	recSym := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recSym, reqSym, symID)
	if recSym.Code != http.StatusPartialContent || !bytes.Equal(recSym.Body.Bytes(), payloadV1[:1024]) {
		t.Fatalf("symlink block fallback to direct streaming failed: code=%d len=%d", recSym.Code, recSym.Body.Len())
	}
	gotOutside, err := os.ReadFile(outside)
	if err != nil || string(gotOutside) != "DO-NOT-OVERWRITE" {
		t.Fatalf("outside symlink target was modified: %q err=%v", string(gotOutside), err)
	}

	// 2) SHA256 mismatch invalidates cached block and fetches updated V2 bytes!
	reqV1 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+shaID, nil)
	reqV1.Header.Set("Range", "bytes=0-1023")
	recV1 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recV1, reqV1, shaID)
	if recV1.Code != http.StatusPartialContent || !bytes.Equal(recV1.Body.Bytes(), payloadV1[:1024]) {
		t.Fatalf("v1 Range failed: code=%d", recV1.Code)
	}

	// Rotate upstream content and SHA256 to V2!
	mu.Lock()
	activePayload = payloadV2
	callsBeforeV2 := driveCallCount
	mu.Unlock()
	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-sec"][shaID].SHA256 = sha2Hex
	h.ctrl.mu.Unlock()

	reqV2 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+shaID, nil)
	reqV2.Header.Set("Range", "bytes=0-1023")
	recV2 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recV2, reqV2, shaID)
	if recV2.Code != http.StatusPartialContent || !bytes.Equal(recV2.Body.Bytes(), payloadV2[:1024]) {
		t.Fatalf("v2 SHA256 invalidation failed: code=%d len=%d", recV2.Code, recV2.Body.Len())
	}
	mu.Lock()
	callsAfterV2 := driveCallCount
	mu.Unlock()
	if callsAfterV2 <= callsBeforeV2 {
		t.Fatal("expected SHA256 mismatch to force fresh Drive fetch")
	}

	// 3) Truncated .blk on disk is detected, evicted, and re-fetched cleanly.
	blk0Path := filepath.Join(blocksDir, outputRangeBlockFilename(shaID, 0))
	if err := os.WriteFile(blk0Path, []byte("truncated"), 0o600); err != nil {
		t.Fatal(err)
	}
	if f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(shaID, 0, int64(fileSize), sha2Hex); hit {
		_ = f.Close()
		t.Fatal("expected truncated .blk to be rejected")
	}
	if _, err := os.Stat(blk0Path); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected truncated .blk evicted from disk, stat err=%v", err)
	}

	// 4) Symlinked blocks directory safely falls back to direct streaming without erroring.
	cfgDir2 := t.TempDir()
	h2 := newTestHarnessWithDir(t, cfgDir2, false)
	h2.ctrl.driveAPIBaseURL = mockDrive.URL
	h2.ctrl.driveHTTPClient = mockDrive.Client()
	h2.auth.driveScope = true
	_ = h2.vault.Set("colab", map[string]any{"token": "tok-sec2"})
	_ = h2.vault.Set("google_profile", map[string]any{"sub": "sub-sec2"})
	h2.ctrl.mu.Lock()
	h2.ctrl.driveOutputs["sub:sub-sec2"] = map[string]*ColabOneDriveOutputRecord{
		shaID: {
			ID: shaID, Kind: "video", Filename: "sha.mp4", Extension: "mp4", Mime: "video/mp4",
			Size: int64(fileSize), SHA256: sha2Hex, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-sha",
		},
	}
	h2.ctrl.mu.Unlock()
	if err := os.MkdirAll(h2.ctrl.outputCacheDir(), 0o700); err != nil {
		t.Fatal(err)
	}
	realTargetDir := t.TempDir()
	if err := os.Symlink(realTargetDir, h2.ctrl.outputRangeCacheDir()); err != nil {
		t.Fatal(err)
	}

	reqDirSym := httptest.NewRequest(http.MethodGet, "/media/outputs/"+shaID, nil)
	reqDirSym.Header.Set("Range", "bytes=0-1023")
	recDirSym := httptest.NewRecorder()
	h2.ctrl.ServeOutputMediaHTTP(context.Background(), recDirSym, reqDirSym, shaID)
	if recDirSym.Code != http.StatusPartialContent || !bytes.Equal(recDirSym.Body.Bytes(), payloadV2[:1024]) {
		t.Fatalf("symlink blocks dir direct fallback failed: code=%d len=%d", recDirSym.Code, recDirSym.Body.Len())
	}
	entries, err := os.ReadDir(realTargetDir)
	if err != nil || len(entries) != 0 {
		t.Fatalf("expected 0 files written through symlinked blocks dir, got %d err=%v", len(entries), err)
	}

	// 5) FileSize mismatch invalidates previously cached blocks.
	blk0Rewarm := httptest.NewRequest(http.MethodGet, "/media/outputs/"+shaID, nil)
	blk0Rewarm.Header.Set("Range", "bytes=0-1023")
	recRewarm := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recRewarm, blk0Rewarm, shaID)
	if recRewarm.Code != http.StatusPartialContent {
		t.Fatalf("rewarm block 0 failed: code=%d", recRewarm.Code)
	}
	if f, _, hit := h.ctrl.openRangeCacheBlockFileChecked(shaID, 0, int64(fileSize)+4096, sha2Hex); hit {
		_ = f.Close()
		t.Fatal("expected FileSize mismatch to reject and evict cached block")
	}
	if _, err := os.Stat(filepath.Join(blocksDir, outputRangeBlockFilename(shaID, 0))); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected size-mismatched block 0 deleted from disk, stat err=%v", err)
	}
}

func TestOutputRangeCachePrefetchCapProbeBehaviorAndMinFileOverride(t *testing.T) {
	// Test outputRangeCacheMinFileBytes override with 3 MiB files (below default 4 MiB threshold)
	// and verify Safari 2-byte probe does not trigger prefetch while open-ended range respects concurrency cap = 2.
	const fileSize = 3 << 20
	payload := makeDeterministicVideoPayload(fileSize, 67)
	probeID := "c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0c0"
	id1 := "c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1c1"
	id2 := "c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2c2"
	id3 := "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3"

	var (
		activePrefetches atomic.Int32
		maxPrefetches    atomic.Int32
		totalBlock1Reqs  atomic.Int32
		prefetchGate     = make(chan struct{})
		twoBlocked       = make(chan struct{}, 1)
	)
	mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var start, end int
		_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
		if end >= len(payload) {
			end = len(payload) - 1
		}
		if start == int(colabOneMediaRangeBlockBytes) {
			totalBlock1Reqs.Add(1)
			cur := activePrefetches.Add(1)
			for {
				prev := maxPrefetches.Load()
				if cur <= prev || maxPrefetches.CompareAndSwap(prev, cur) {
					break
				}
			}
			if cur == int32(colabOneRangeCachePrefetchConcurrency) {
				select {
				case twoBlocked <- struct{}{}:
				default:
				}
			}
			defer activePrefetches.Add(-1)
			select {
			case <-prefetchGate:
			case <-r.Context().Done():
				return
			}
		}
		w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payload)))
		w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
		w.WriteHeader(http.StatusPartialContent)
		_, _ = w.Write(payload[start : end+1])
	}))
	defer mockDrive.Close()

	h := newTestHarness(t, false)
	h.ctrl.driveAPIBaseURL = mockDrive.URL
	h.ctrl.driveHTTPClient = mockDrive.Client()
	h.ctrl.outputRangeCacheMinFileBytes = 1 << 20 // 1 MiB override for 3 MiB test payload
	h.auth.driveScope = true
	_ = h.vault.Set("colab", map[string]any{"token": "tok-cap"})
	_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-cap"})

	h.ctrl.mu.Lock()
	h.ctrl.driveOutputs["sub:sub-cap"] = map[string]*ColabOneDriveOutputRecord{
		probeID: {ID: probeID, Kind: "video", Filename: "p.mp4", Extension: "mp4", Mime: "video/mp4", Size: fileSize, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-p"},
		id1:     {ID: id1, Kind: "video", Filename: "1.mp4", Extension: "mp4", Mime: "video/mp4", Size: fileSize, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-1"},
		id2:     {ID: id2, Kind: "video", Filename: "2.mp4", Extension: "mp4", Mime: "video/mp4", Size: fileSize, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-2"},
		id3:     {ID: id3, Kind: "video", Filename: "3.mp4", Extension: "mp4", Mime: "video/mp4", Size: fileSize, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-3"},
	}
	h.ctrl.mu.Unlock()

	// 1) Safari 2-byte probe (bytes=0-1) caches block 0 without triggering block 1 prefetch!
	reqProbe := httptest.NewRequest(http.MethodGet, "/media/outputs/"+probeID, nil)
	reqProbe.Header.Set("Range", "bytes=0-1")
	recProbe := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), recProbe, reqProbe, probeID)
	if recProbe.Code != http.StatusPartialContent || !bytes.Equal(recProbe.Body.Bytes(), payload[:2]) {
		t.Fatalf("2-byte probe failed: code=%d len=%d", recProbe.Code, recProbe.Body.Len())
	}
	time.Sleep(40 * time.Millisecond)
	if totalBlock1Reqs.Load() != 0 {
		t.Fatalf("expected 2-byte probe NOT to trigger block 1 prefetch, got %d", totalBlock1Reqs.Load())
	}

	// 2) Rapidly open 3 different videos (bytes=0-): global prefetch cap = 2 skips the 3rd prefetch!
	for _, id := range []string{id1, id2} {
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+id, nil)
		req.Header.Set("Range", "bytes=0-")
		rec := httptest.NewRecorder()
		h.ctrl.ServeOutputMediaHTTP(context.Background(), rec, req, id)
		if rec.Code != http.StatusPartialContent {
			t.Fatalf("open range %s failed: code=%d", id, rec.Code)
		}
	}
	select {
	case <-twoBlocked:
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for 2 concurrent prefetches")
	}

	// Third video arrives while both prefetch slots are full -> its prefetch must be skipped non-blockingly!
	req3 := httptest.NewRequest(http.MethodGet, "/media/outputs/"+id3, nil)
	req3.Header.Set("Range", "bytes=0-")
	rec3 := httptest.NewRecorder()
	h.ctrl.ServeOutputMediaHTTP(context.Background(), rec3, req3, id3)
	if rec3.Code != http.StatusPartialContent {
		t.Fatalf("open range %s failed: code=%d", id3, rec3.Code)
	}
	time.Sleep(40 * time.Millisecond)
	if peak := maxPrefetches.Load(); peak > int32(colabOneRangeCachePrefetchConcurrency) {
		t.Fatalf("prefetch concurrency exceeded cap %d: peak=%d", colabOneRangeCachePrefetchConcurrency, peak)
	}
	if got := totalBlock1Reqs.Load(); got != int32(colabOneRangeCachePrefetchConcurrency) {
		t.Fatalf("expected 3rd prefetch skipped while cap full (want %d total block1 reqs, got %d)", colabOneRangeCachePrefetchConcurrency, got)
	}
	close(prefetchGate)
}

func TestOutputRangeCacheStaleSizeRefetchAndCommittedSizeAbort(t *testing.T) {
	// 1) A03-2: Drive stale smaller positive Size (5 MiB vs authoritative 6 MiB) on block 2
	// must re-fetch authoritative block 2, backfill Drive index size, and return HTTP 206.
	t.Run("DriveStaleSmallerSizeRefetchesAndBackfills", func(t *testing.T) {
		const staleSize = 5 << 20
		const actualSize = 6 << 20
		payload := makeDeterministicVideoPayload(actualSize, 41)
		outID := "a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a1"

		var reqCount atomic.Int32
		mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			reqCount.Add(1)
			var start, end int
			_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
			if end >= len(payload) {
				end = len(payload) - 1
			}
			w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payload)))
			w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
			w.WriteHeader(http.StatusPartialContent)
			_, _ = w.Write(payload[start : end+1])
		}))
		defer mockDrive.Close()

		h := newTestHarness(t, false)
		h.ctrl.driveAPIBaseURL = mockDrive.URL
		h.ctrl.driveHTTPClient = mockDrive.Client()
		h.auth.driveScope = true
		_ = h.vault.Set("colab", map[string]any{"token": "tok-stale"})
		_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-stale"})
		h.ctrl.mu.Lock()
		h.ctrl.driveOutputs["sub:sub-stale"] = map[string]*ColabOneDriveOutputRecord{
			outID: {
				ID: outID, Kind: "video", Filename: "stale.mp4", Extension: "mp4", Mime: "video/mp4",
				Size: staleSize, DriveSynced: true, DriveMode: "drive_api", DriveFileID: "fid-stale",
			},
		}
		h.ctrl.mu.Unlock()

		// Request inside stale last block (block 2: offset 4 MiB .. 4 MiB + 4095).
		start := int64(4 << 20)
		end := start + 4095
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", start, end))
		rec := httptest.NewRecorder()
		h.ctrl.ServeOutputMediaHTTP(context.Background(), rec, req, outID)
		if rec.Code != http.StatusPartialContent {
			t.Fatalf("expected 206 after authoritative size refetch, got code=%d body=%q", rec.Code, rec.Body.String())
		}
		if !bytes.Equal(rec.Body.Bytes(), payload[start:end+1]) {
			t.Fatal("returned slice mismatch after authoritative size refetch")
		}
		wantCR := fmt.Sprintf("bytes %d-%d/%d", start, end, actualSize)
		if got := rec.Header().Get("Content-Range"); got != wantCR {
			t.Fatalf("expected Content-Range %q, got %q", wantCR, got)
		}
		if reqCount.Load() != 2 {
			t.Fatalf("expected 2 Drive requests (initial stale + authoritative retry), got %d", reqCount.Load())
		}
		h.ctrl.mu.Lock()
		updatedSize := h.ctrl.driveOutputs["sub:sub-stale"][outID].Size
		h.ctrl.mu.Unlock()
		if updatedSize != actualSize {
			t.Fatalf("expected backfillDriveOutputSize to update positive stale size to %d, got %d", actualSize, updatedSize)
		}
	})

	// 2) A03-2: Runtime stale smaller Size (5 MiB vs authoritative 6 MiB) on block 2
	// must re-fetch authoritative block 2 and return HTTP 206.
	t.Run("RuntimeStaleSmallerSizeRefetches", func(t *testing.T) {
		const staleSize = 5 << 20
		const actualSize = 6 << 20
		payload := makeDeterministicVideoPayload(actualSize, 43)
		outID := "a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2a2"

		h := newTestHarness(t, false)
		h.provider.addManagedSession("ep-rt-stale", "L4", "STANDARD", true)
		h.provider.rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
			if method == "GET" && strings.Contains(path, outID+"/asset") {
				u, _ := url.Parse("http://local/" + path)
				off, _ := strconv.Atoi(u.Query().Get("offset"))
				end := off + int(colabOneMediaRuntimeChunkBytes)
				if end > len(payload) {
					end = len(payload)
				}
				return map[string]any{
					"data":      base64.StdEncoding.EncodeToString(payload[off:end]),
					"offset":    off,
					"size":      len(payload),
					"extension": "mp4",
				}, nil
			}
			return map[string]any{"ok": true}, nil
		}
		h.ctrl.Update(map[string]any{
			"runtime": map[string]any{"state": "ready", "id": "ep-rt-stale"},
			"comfy_outputs": []any{
				map[string]any{"id": outID, "extension": "mp4", "mime": "video/mp4", "size": staleSize, "storage": "runtime"},
			},
		})

		start := int64(4 << 20)
		end := start + 4095
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
		req.Header.Set("Range", fmt.Sprintf("bytes=%d-%d", start, end))
		rec := httptest.NewRecorder()
		h.ctrl.ServeOutputMediaHTTP(context.Background(), rec, req, outID)
		if rec.Code != http.StatusPartialContent {
			t.Fatalf("expected 206 after runtime authoritative refetch, got code=%d body=%q", rec.Code, rec.Body.String())
		}
		if !bytes.Equal(rec.Body.Bytes(), payload[start:end+1]) {
			t.Fatal("runtime slice mismatch after authoritative refetch")
		}
		wantCR := fmt.Sprintf("bytes %d-%d/%d", start, end, actualSize)
		if got := rec.Header().Get("Content-Range"); got != wantCR {
			t.Fatalf("expected Content-Range %q, got %q", wantCR, got)
		}
	})

	// 3) A03-3: If file size mutates mid-stream between block 0 (headers committed) and block 1,
	// serveOutputMediaFromRangeCache MUST abort instead of splicing mixed-version bytes.
	t.Run("MidStreamSizeMutationAbortsCleanly", func(t *testing.T) {
		const sizeV1 = 5 << 20
		const sizeV2 = 6 << 20
		payloadV1 := makeDeterministicVideoPayload(sizeV1, 51)
		payloadV2 := makeDeterministicVideoPayload(sizeV2, 52)
		outID := "a3a3a3a3a3a3a3a3a3a3a3a3a3a3a3a3"

		mockDrive := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			var start, end int
			_, _ = fmt.Sscanf(r.Header.Get("Range"), "bytes=%d-%d", &start, &end)
			if start == 0 {
				// Block 0 served as version 1 (5 MiB).
				w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payloadV1)))
				w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
				w.WriteHeader(http.StatusPartialContent)
				_, _ = w.Write(payloadV1[start : end+1])
				return
			}
			// Block 1 served as version 2 (6 MiB) simulating upstream file overwrite.
			w.Header().Set("Content-Range", fmt.Sprintf("bytes %d-%d/%d", start, end, len(payloadV2)))
			w.Header().Set("Content-Length", strconv.Itoa(end-start+1))
			w.WriteHeader(http.StatusPartialContent)
			_, _ = w.Write(payloadV2[start : end+1])
		}))
		defer mockDrive.Close()

		h := newTestHarness(t, false)
		h.ctrl.driveAPIBaseURL = mockDrive.URL
		h.ctrl.driveHTTPClient = mockDrive.Client()
		h.auth.driveScope = true
		_ = h.vault.Set("colab", map[string]any{"token": "tok-mut"})
		_ = h.vault.Set("google_profile", map[string]any{"sub": "sub-mut"})

		meta := &ColabOneOutputMediaMeta{
			ID:          outID,
			Size:        sizeV1,
			Mime:        "video/mp4",
			Extension:   "mp4",
			Filename:    "mut.mp4",
			Source:      "drive",
			DriveFileID: "fid-mut",
		}
		// Span block 0 end through block 1 start (4096 bytes across 2 MiB boundary).
		start := colabOneMediaRangeBlockBytes - 2048
		end := colabOneMediaRangeBlockBytes + 2047
		req := httptest.NewRequest(http.MethodGet, "/media/outputs/"+outID, nil)
		rec := httptest.NewRecorder()
		wroteHeaders, err := h.ctrl.serveOutputMediaFromRangeCache(context.Background(), rec, req, meta, fmt.Sprintf("bytes=%d-%d", start, end), start, end)
		if !wroteHeaders || err == nil {
			t.Fatalf("expected wroteHeaders=true and abort error on mid-stream size change, got wroteHeaders=%v err=%v", wroteHeaders, err)
		}
		if rec.Body.Len() != 2048 {
			t.Fatalf("expected stream to abort immediately after block 0 without writing block 1 v2 bytes, got len=%d", rec.Body.Len())
		}
	})
}
