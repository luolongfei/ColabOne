package controller

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"image"
	"image/color"
	"image/png"
	"io"
	"mime"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

func makeTestPNGBytes(t *testing.T, r, g, b uint8) []byte {
	t.Helper()
	img := image.NewRGBA(image.Rect(0, 0, 16, 16))
	for y := 0; y < 16; y++ {
		for x := 0; x < 16; x++ {
			img.Set(x, y, color.RGBA{R: r, G: g, B: b, A: 255})
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, img); err != nil {
		t.Fatalf("encode png: %v", err)
	}
	return buf.Bytes()
}

func makeTestPNGDataURL(t *testing.T, r, g, b uint8) string {
	return "data:image/png;base64," + base64.StdEncoding.EncodeToString(makeTestPNGBytes(t, r, g, b))
}

func TestAIProvidersVaultLifecycleAndDynamicPrompts(t *testing.T) {
	ctx := context.Background()
	var seenAuth string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seenAuth = r.Header.Get("Authorization")
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/v1/models" && r.Method == http.MethodGet {
			_, _ = w.Write([]byte(`{"data":[{"id":"gpt-5-nano"},{"id":"gpt-image-2"}]}`))
			return
		}
		if r.URL.Path == "/v1/chat/completions" && r.Method == http.MethodPost {
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			msgs := asAnySlice(body["messages"])
			userMsg := ""
			if len(msgs) >= 2 {
				userMsg = asString(asMap(msgs[1])["content"])
			}
			if strings.Contains(userMsg, "扩写") {
				_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"{\"summary_zh\":\"5岁江南甜系小女童双丸子头纯灰打底棚拍\",\"prompt_en\":\"5-year-old East Asian girl model, double space buns, gentle smile, plain light gray cotton basewear\",\"view_prompts\":{\"front\":\"front view\",\"side\":\"45-degree side view\",\"back\":\"back view\",\"closeup\":\"closeup portrait\"},\"safety_note\":\"\"}"}}]}`))
				return
			}
			_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"{\"chips\":[\"5岁软萌圆脸小女童双丸子头甜笑穿纯灰纯棉打底\",\"8岁阳光帅气男童清爽短发自然站姿极简棚拍\"]}"}}]}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	ctrl, _, vault := newLiveStudioTestController(t, nil)

	// Save OpenAI provider config into encrypted vault.
	secret := "sk-openai-test-secret-9988"
	saveRes, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    srv.URL + "/v1",
		"api_key":     secret,
		"text_model":  "gpt-5-nano",
		"image_model": "gpt-image-2",
	})
	if err != nil {
		t.Fatalf("ai.providers.save failed: %v", err)
	}
	providers := asMap(asMap(saveRes)["providers"])
	oa := asMap(providers["openai"])
	if !asBool(oa["configured"]) || !asBool(oa["has_api_key"]) || !asBool(oa["prompt_ready"]) {
		t.Fatalf("unexpected openai summary: %#v", oa)
	}
	if _, leaked := oa["api_key"]; leaked {
		t.Fatalf("raw api_key leaked: %#v", oa)
	}
	if _, ok := vault.Get(colabOneVaultAIProvidersKey); !ok {
		t.Fatal("expected ai_providers key in vault")
	}

	// Verify Snapshot exposes ai_providers without leaking secret.
	snap := ctrl.Snapshot()
	snapBytes, _ := json.Marshal(snap)
	if strings.Contains(string(snapBytes), secret) {
		t.Fatal("snapshot leaked raw AI provider secret!")
	}

	// Test connection using saved key (empty api_key in payload should hydrate from vault).
	testRes, err := ctrl.Command(ctx, "ai.providers.test", map[string]any{
		"provider_id": "openai",
	})
	if err != nil {
		t.Fatalf("ai.providers.test failed: %v", err)
	}
	if !asBool(asMap(testRes)["ok"]) {
		t.Fatalf("expected ok=true, got %#v", testRes)
	}
	if seenAuth != "Bearer "+secret {
		t.Fatalf("Authorization header = %q, want Bearer %s", seenAuth, secret)
	}

	// Generate inspiration chips dynamically.
	chipsRes, err := ctrl.Command(ctx, "ai.prompts.generate", map[string]any{
		"mode":     "chips",
		"domain":   "model",
		"audience": "kids_young",
		"count":    2,
	})
	if err != nil {
		t.Fatalf("ai.prompts.generate chips failed: %v", err)
	}
	chips := asAnySlice(asMap(chipsRes)["chips"])
	if len(chips) != 2 {
		t.Fatalf("expected 2 chips, got %#v", chips)
	}

	// Expand idea into structured multi-view JSON.
	expRes, err := ctrl.Command(ctx, "ai.prompts.generate", map[string]any{
		"mode":       "expand",
		"domain":     "model",
		"audience":   "kids_young",
		"user_input": "5岁小女童双丸子头",
	})
	if err != nil {
		t.Fatalf("ai.prompts.generate expand failed: %v", err)
	}
	expMap := asMap(expRes)
	if asString(expMap["prompt_en"]) == "" || asString(asMap(expMap["view_prompts"])["side"]) == "" {
		t.Fatalf("unexpected expand output: %#v", expMap)
	}

	// Clear OpenAI config.
	clearRes, err := ctrl.Command(ctx, "ai.providers.clear", map[string]any{
		"provider_id": "openai",
	})
	if err != nil {
		t.Fatalf("ai.providers.clear failed: %v", err)
	}
	oaCleared := asMap(asMap(asMap(clearRes)["providers"])["openai"])
	if asBool(oaCleared["has_api_key"]) {
		t.Fatalf("expected cleared api key, got %#v", oaCleared)
	}
}

func TestFashionModelLibraryCRUDAndDriveSync(t *testing.T) {
	ctx := context.Background()

	// Build a minimal in-memory Google Drive v3 API mock supporting folder creation,
	// multipart upload, file listing, and file download.
	var mu sync.Mutex
	nextID := 100
	type mockDriveObj struct {
		ID       string
		Name     string
		MimeType string
		Parent   string
		Data     []byte
	}
	objs := map[string]*mockDriveObj{}
	addObj := func(name, mime, parent string, data []byte) *mockDriveObj {
		nextID++
		id := "drv_" + strings.TrimSpace(string(rune('a'+(nextID%26)))) + "_" + time.Now().Format("150405") + "_" + newRandomHex32ID()[:6]
		o := &mockDriveObj{ID: id, Name: name, MimeType: mime, Parent: parent, Data: data}
		objs[id] = o
		return o
	}

	driveSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		defer mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/files") {
			q := r.URL.Query().Get("q")
			var matches []map[string]any
			for _, o := range objs {
				if strings.Contains(q, "'"+o.Parent+"' in parents") {
					if strings.Contains(q, "mimeType = 'application/vnd.google-apps.folder'") && o.MimeType != "application/vnd.google-apps.folder" {
						continue
					}
					if strings.Contains(q, "mimeType != 'application/vnd.google-apps.folder'") && o.MimeType == "application/vnd.google-apps.folder" {
						continue
					}
					if strings.Contains(q, "name = '") && !strings.Contains(q, "name = '"+o.Name+"'") {
						continue
					}
					matches = append(matches, map[string]any{
						"id":       o.ID,
						"name":     o.Name,
						"mimeType": o.MimeType,
						"size":     "128",
					})
				}
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"files": matches})
			return
		}
		if r.Method == http.MethodPost && strings.Contains(r.URL.Path, "/upload/") {
			_, params, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
			if err != nil || params["boundary"] == "" {
				http.Error(w, "bad multipart header", 400)
				return
			}
			mr := multipart.NewReader(r.Body, params["boundary"])
			var meta struct {
				Name     string   `json:"name"`
				MimeType string   `json:"mimeType"`
				Parents  []string `json:"parents"`
			}
			var content []byte
			partIdx := 0
			for {
				part, err := mr.NextPart()
				if err == io.EOF {
					break
				}
				if err != nil {
					http.Error(w, err.Error(), 400)
					return
				}
				b, _ := io.ReadAll(part)
				if partIdx == 0 {
					_ = json.Unmarshal(b, &meta)
				} else {
					content = b
				}
				partIdx++
			}
			parent := "root"
			if len(meta.Parents) > 0 {
				parent = meta.Parents[0]
			}
			o := addObj(meta.Name, meta.MimeType, parent, content)
			_ = json.NewEncoder(w).Encode(map[string]any{
				"id":          o.ID,
				"name":        o.Name,
				"mimeType":    o.MimeType,
				"webViewLink": "https://drive.google.com/file/d/" + o.ID + "/view",
			})
			return
		}
		if r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/files") {
			var meta struct {
				Name     string   `json:"name"`
				MimeType string   `json:"mimeType"`
				Parents  []string `json:"parents"`
			}
			_ = json.NewDecoder(r.Body).Decode(&meta)
			parent := "root"
			if len(meta.Parents) > 0 {
				parent = meta.Parents[0]
			}
			o := addObj(meta.Name, meta.MimeType, parent, nil)
			_ = json.NewEncoder(w).Encode(map[string]any{"id": o.ID, "name": o.Name})
			return
		}
		if r.Method == http.MethodGet && strings.Contains(r.URL.Path, "/files/") && r.URL.Query().Get("alt") == "media" {
			parts := strings.Split(strings.TrimSuffix(r.URL.Path, "/"), "/")
			fid := parts[len(parts)-1]
			if o, ok := objs[fid]; ok {
				w.Header().Set("Content-Type", o.MimeType)
				_, _ = w.Write(o.Data)
				return
			}
		}
		http.NotFound(w, r)
	}))
	defer driveSrv.Close()

	cfgDir := t.TempDir()
	vault := NewColabOneMemoryVault()
	auth := newMockAuth()
	auth.driveScope = true

	ctrl := NewColabOneController(ColabOneControllerConfig{
		Root:            cfgDir,
		ConfigDir:       cfgDir,
		Background:      false,
		Vault:           vault,
		Auth:            auth,
		Provider:        newMockProvider(vault),
		Models:          &mockModels{},
		Hub:             &mockHub{},
		Comfy:           realComfyTestAdapter{},
		PublicAPI:       mockPublicAPI{},
		AssignProxy:     &mockAssignProxy{},
		Shortcuts:       &mockShortcuts{},
		ServiceBundler:  defaultMockBundler(),
		Location:        mockLocation{},
		DriveAPIBaseURL: driveSrv.URL + "/drive/v3",
		DriveHTTPClient: driveSrv.Client(),
	})
	defer ctrl.Close()

	// Save a 2-view kidswear AI model to local library.
	saveRes, err := ctrl.Command(ctx, "fashion.models.save", map[string]any{
		"name":     "小糯米 · 5岁江南甜系童模",
		"audience": "kids_young",
		"style":    "江南清甜",
		"engine":   "api_volcengine",
		"views": []any{
			map[string]any{"role": "front", "data_url": makeTestPNGDataURL(t, 200, 120, 100)},
			map[string]any{"role": "side", "data_url": makeTestPNGDataURL(t, 120, 200, 100)},
		},
	})
	if err != nil {
		t.Fatalf("fashion.models.save failed: %v", err)
	}
	modelID := asString(asMap(asMap(saveRes)["model"])["id"])
	if modelID == "" {
		t.Fatalf("expected non-empty model id: %#v", saveRes)
	}

	// Read asset back cleanly.
	assetRes, err := ctrl.Command(ctx, "fashion.models.asset", map[string]any{
		"id":   modelID,
		"role": "side",
	})
	if err != nil {
		t.Fatalf("fashion.models.asset failed: %v", err)
	}
	if !strings.HasPrefix(asString(asMap(assetRes)["data_url"]), "data:image/png;base64,") {
		t.Fatalf("unexpected asset data_url: %#v", assetRes)
	}

	// Sync up to mock Google Drive!
	syncRes, err := ctrl.Command(ctx, "fashion.models.drive.sync", nil)
	if err != nil {
		t.Fatalf("fashion.models.drive.sync upload failed: %v", err)
	}
	if v, _ := asInt(asMap(syncRes)["uploaded"]); v != 1 {
		t.Fatalf("expected uploaded=1, got %#v", syncRes)
	}

	// Now create a fresh controller pointing to an empty directory and sync DOWN from Drive!
	cfgDir2 := t.TempDir()
	ctrl2 := NewColabOneController(ColabOneControllerConfig{
		Root:            cfgDir2,
		ConfigDir:       cfgDir2,
		Background:      false,
		Vault:           vault,
		Auth:            auth,
		Provider:        newMockProvider(vault),
		Models:          &mockModels{},
		Hub:             &mockHub{},
		Comfy:           realComfyTestAdapter{},
		PublicAPI:       mockPublicAPI{},
		AssignProxy:     &mockAssignProxy{},
		Shortcuts:       &mockShortcuts{},
		ServiceBundler:  defaultMockBundler(),
		Location:        mockLocation{},
		DriveAPIBaseURL: driveSrv.URL + "/drive/v3",
		DriveHTTPClient: driveSrv.Client(),
	})
	defer ctrl2.Close()

	restoreRes, err := ctrl2.Command(ctx, "fashion.models.drive.sync", nil)
	if err != nil {
		t.Fatalf("fashion.models.drive.sync restore failed: %v", err)
	}
	if v, _ := asInt(asMap(restoreRes)["downloaded"]); v != 1 {
		t.Fatalf("expected downloaded=1, got %#v", restoreRes)
	}
	models := asAnySlice(asMap(restoreRes)["models"])
	if len(models) != 1 || asString(asMap(models[0])["id"]) != modelID {
		t.Fatalf("expected restored model %s, got %#v", modelID, models)
	}
}

func TestFashionModelStudioAndDirectTryOnAPIZeroGPU(t *testing.T) {
	ctx := context.Background()
	pngB64 := base64.StdEncoding.EncodeToString(makeTestPNGBytes(t, 40, 140, 220))
	var imageCallCount int
	var mu sync.Mutex
	var lastRefCount int

	apiSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		imageCallCount++
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		if imgs, ok := body["image"].([]any); ok {
			lastRefCount = len(imgs)
		} else if s, ok := body["image"].(string); ok && s != "" {
			lastRefCount = 1
		} else {
			lastRefCount = 0
		}
		mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"data":[{"b64_json":"` + pngB64 + `"}]}`))
	}))
	defer apiSrv.Close()

	// Note: capabilities=nil => GPU is completely STOPPED! Zero Colab GPU needed!
	ctrl, _, _ := newLiveStudioTestController(t, nil)

	// Save Volcengine Seedream provider pointing to local mock server.
	_, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "volcengine",
		"base_url":    apiSrv.URL + "/api/v3",
		"api_key":     "ark-test-key-0001",
		"image_model": "doubao-seedream-5-5",
	})
	if err != nil {
		t.Fatalf("save volcengine failed: %v", err)
	}

	// Step 1: Generate 2 hero candidates.
	heroRes, err := ctrl.Command(ctx, "fashion.model.generate_hero", map[string]any{
		"engine":    "api_volcengine",
		"audience":  "kids_young",
		"prompt_zh": "5岁可爱小女童双丸子头，自然微笑，纯灰打底棚拍",
		"count":     2,
	})
	if err != nil {
		t.Fatalf("fashion.model.generate_hero failed: %v", err)
	}
	cands := asAnySlice(asMap(heroRes)["candidates"])
	if len(cands) != 2 {
		t.Fatalf("expected 2 candidates, got %d", len(cands))
	}
	chosenHeroURL := asString(asMap(cands[0])["data_url"])

	// Step 2: Generate side + back anchored to chosen hero.
	viewsRes, err := ctrl.Command(ctx, "fashion.model.generate_views", map[string]any{
		"engine":        "api_volcengine",
		"hero_data_url": chosenHeroURL,
		"views":         []any{"side", "back"},
	})
	if err != nil {
		t.Fatalf("fashion.model.generate_views failed: %v", err)
	}
	views := asAnySlice(asMap(viewsRes)["views"])
	if len(views) != 2 {
		t.Fatalf("expected 2 views, got %d", len(views))
	}

	// Step 3: Run direct Official API virtual try-on with 2 pose shots (Hero Master + anchored shot 2)!
	runRes, err := ctrl.Command(ctx, "fashion.tryon.run_api", map[string]any{
		"provider_id": "volcengine",
		"model_images": []any{
			map[string]any{"role": "front", "data_url": chosenHeroURL},
			map[string]any{"role": "side", "data_url": asString(asMap(views[0])["data_url"])},
		},
		"garment_images": []any{
			map[string]any{"data_url": makeTestPNGDataURL(t, 230, 80, 90), "filename": "dress.png"},
		},
		"pose_shots": []any{
			map[string]any{"id": "s1", "label": "正面主图", "kind": "text", "prompt": "front standing smile"},
			map[string]any{"id": "s2", "label": "3D 侧身", "kind": "pose3d", "prompt": "side look", "ref_data_url": makeTestPNGDataURL(t, 128, 128, 128)},
		},
		"scene_preset":  "studio_clean",
		"aspect_preset": "3:4",
	})
	if err != nil {
		t.Fatalf("fashion.tryon.run_api failed: %v", err)
	}
	taskID := asString(asMap(runRes)["task_id"])
	if taskID == "" {
		t.Fatalf("missing task_id: %#v", runRes)
	}

	// Wait up to 3s for async local API task to finish cleanly.
	deadline := time.Now().Add(3 * time.Second)
	var outputs []any
	for time.Now().Before(deadline) {
		snap := ctrl.Snapshot()
		outputs = asAnySlice(snap["comfy_outputs"])
		rt := asMap(snap["runtime"])
		done := false
		for _, rtTask := range asMapSlice(rt["tasks"]) {
			if asString(rtTask["id"]) == taskID && asString(rtTask["state"]) == "completed" {
				done = true
				break
			}
		}
		if done && len(outputs) == 2 {
			break
		}
		time.Sleep(25 * time.Millisecond)
	}
	if len(outputs) != 2 {
		t.Fatalf("expected 2 saved local_api outputs in Snapshot, got %d", len(outputs))
	}
	out0 := asMap(outputs[0])
	if asString(out0["storage"]) != "local_api" {
		t.Fatalf("expected storage=local_api, got %#v", out0)
	}
	mu.Lock()
	if lastRefCount < 3 {
		t.Fatalf("expected shot 2 to include Hero Master + model + garment + pose ref (>=3 refs), got %d", lastRefCount)
	}
	mu.Unlock()

	// Verify ServeOutputMediaHTTP (200 & 206 Range), StreamOutputMediaToWriter, AND RuntimeOnly isolation on local_api!
	outID := asString(out0["id"])
	rec200 := httptest.NewRecorder()
	req200 := httptest.NewRequest(http.MethodGet, "/_colabone_media/"+outID, nil)
	ctrl.ServeOutputMediaHTTP(ctx, rec200, req200, outID)
	if rec200.Code != http.StatusOK || rec200.Body.Len() == 0 {
		t.Fatalf("ServeOutputMediaHTTP 200 on local_api failed: code=%d len=%d", rec200.Code, rec200.Body.Len())
	}

	rec206 := httptest.NewRecorder()
	req206 := httptest.NewRequest(http.MethodGet, "/_colabone_media/"+outID, nil)
	req206.Header.Set("Range", "bytes=0-15")
	ctrl.ServeOutputMediaHTTP(ctx, rec206, req206, outID)
	if rec206.Code != http.StatusPartialContent || rec206.Body.Len() != 16 {
		t.Fatalf("ServeOutputMediaHTTP 206 Range on local_api failed: code=%d len=%d", rec206.Code, rec206.Body.Len())
	}

	var streamed bytes.Buffer
	streamMeta, err := ctrl.StreamOutputMediaToWriter(ctx, outID, &streamed, ColabOneOutputMediaOptions{})
	if err != nil || streamMeta == nil || streamMeta.Source != "local_api" || streamed.Len() != rec200.Body.Len() {
		t.Fatalf("StreamOutputMediaToWriter on local_api failed: meta=%#v len=%d err=%v", streamMeta, streamed.Len(), err)
	}

	// Guest RuntimeOnly shares must NEVER serve host local_api outputs without AllowLocalAPI.
	if _, err := ctrl.ResolveOutputMediaMetaWithOptions(ctx, outID, ColabOneOutputMediaOptions{RuntimeOnly: true}); err == nil {
		t.Fatal("expected RuntimeOnly=true to reject local_api output")
	}

	// Guest RuntimeOnly shares WITH AllowLocalAPI=true (after share ownership check) MUST serve
	// HEAD, GET 200, Range 206, and StreamOutputMediaToWriter both when GPU is stopped AND ready,
	// without issuing any remote RPC fallback!
	guestLocalOpts := ColabOneOutputMediaOptions{RuntimeOnly: true, AllowLocalAPI: true}
	for _, tc := range []struct {
		name    string
		rtState string
	}{
		{name: "gpu_stopped", rtState: "stopped"},
		{name: "gpu_ready", rtState: "ready"},
	} {
		t.Run("AllowLocalAPI_"+tc.name, func(t *testing.T) {
			ctrl.Update(map[string]any{"runtime": map[string]any{"state": tc.rtState}})
			if tc.rtState == "ready" {
				ctrl.provider.(*mockProvider).rpcFn = func(ctx context.Context, method, path string, body any, opts ColabOneRPCOptions) (any, error) {
					return nil, errors.New("unexpected remote RPC on local_api output")
				}
				defer func() { ctrl.provider.(*mockProvider).rpcFn = nil }()
			}

			recHead := httptest.NewRecorder()
			reqHead := httptest.NewRequest(http.MethodHead, "/_colabone_media/"+outID, nil)
			ctrl.ServeOutputMediaHTTPWithOptions(ctx, recHead, reqHead, outID, guestLocalOpts)
			if recHead.Code != http.StatusOK || recHead.Header().Get("Content-Length") != strconv.Itoa(rec200.Body.Len()) {
				t.Fatalf("HEAD 200 failed: code=%d cl=%q", recHead.Code, recHead.Header().Get("Content-Length"))
			}

			recHeadRange := httptest.NewRecorder()
			reqHeadRange := httptest.NewRequest(http.MethodHead, "/_colabone_media/"+outID, nil)
			reqHeadRange.Header.Set("Range", "bytes=0-15")
			ctrl.ServeOutputMediaHTTPWithOptions(ctx, recHeadRange, reqHeadRange, outID, guestLocalOpts)
			if recHeadRange.Code != http.StatusPartialContent || recHeadRange.Header().Get("Content-Length") != "16" {
				t.Fatalf("HEAD 206 failed: code=%d cl=%q", recHeadRange.Code, recHeadRange.Header().Get("Content-Length"))
			}

			recG200 := httptest.NewRecorder()
			reqG200 := httptest.NewRequest(http.MethodGet, "/_colabone_media/"+outID, nil)
			ctrl.ServeOutputMediaHTTPWithOptions(ctx, recG200, reqG200, outID, guestLocalOpts)
			if recG200.Code != http.StatusOK || !bytes.Equal(recG200.Body.Bytes(), rec200.Body.Bytes()) {
				t.Fatalf("GET 200 failed: code=%d len=%d", recG200.Code, recG200.Body.Len())
			}

			recG206 := httptest.NewRecorder()
			reqG206 := httptest.NewRequest(http.MethodGet, "/_colabone_media/"+outID, nil)
			reqG206.Header.Set("Range", "bytes=0-15")
			ctrl.ServeOutputMediaHTTPWithOptions(ctx, recG206, reqG206, outID, guestLocalOpts)
			if recG206.Code != http.StatusPartialContent || !bytes.Equal(recG206.Body.Bytes(), rec200.Body.Bytes()[:16]) {
				t.Fatalf("GET 206 failed: code=%d len=%d", recG206.Code, recG206.Body.Len())
			}

			var gBuf bytes.Buffer
			gMeta, gErr := ctrl.StreamOutputMediaToWriter(ctx, outID, &gBuf, guestLocalOpts)
			if gErr != nil || gMeta == nil || gMeta.Source != "local_api" || !bytes.Equal(gBuf.Bytes(), rec200.Body.Bytes()) {
				t.Fatalf("StreamOutputMediaToWriter failed: meta=%#v len=%d err=%v", gMeta, gBuf.Len(), gErr)
			}
		})
	}
	ctrl.Update(map[string]any{"runtime": map[string]any{"state": "stopped"}})

	// Verify comfyui.output.asset & comfyui.output.delete work seamlessly on local_api outputs!
	chunkRes, err := ctrl.Command(ctx, "comfyui.output.asset", map[string]any{
		"id":     outID,
		"offset": 0,
	})
	if err != nil {
		t.Fatalf("comfyui.output.asset on local_api failed: %v", err)
	}
	if asString(asMap(chunkRes)["source"]) != "local_api" {
		t.Fatalf("unexpected chunk source: %#v", chunkRes)
	}

	delRes, err := ctrl.Command(ctx, "comfyui.output.delete", map[string]any{"id": outID})
	if err != nil {
		t.Fatalf("comfyui.output.delete on local_api failed: %v", err)
	}
	if !asBool(asMap(delRes)["deleted"]) {
		t.Fatalf("expected deleted=true, got %#v", delRes)
	}
}

func TestFashionModelSaveCleansOrphanFilesAndScenePromptParity(t *testing.T) {
	ctx := context.Background()
	ctrl, _, _ := newLiveStudioTestController(t, nil)

	// Save model with initial view
	res1, err := ctrl.Command(ctx, "fashion.models.save", map[string]any{
		"id":   "m_orphan_check",
		"name": "测试模特",
		"views": []any{
			map[string]any{"role": "front", "data_url": makeTestPNGDataURL(t, 10, 20, 30)},
			map[string]any{"role": "side", "data_url": makeTestPNGDataURL(t, 40, 50, 60)},
		},
	})
	if err != nil {
		t.Fatalf("initial save failed: %v", err)
	}
	_ = res1

	// Re-save same model ID with a completely different single view -> old 2 files must be cleaned up.
	_, err = ctrl.Command(ctx, "fashion.models.save", map[string]any{
		"id":   "m_orphan_check",
		"name": "测试模特 V2",
		"views": []any{
			map[string]any{"role": "front", "data_url": makeTestPNGDataURL(t, 200, 210, 220)},
		},
	})
	if err != nil {
		t.Fatalf("update save failed: %v", err)
	}
	entries, err := os.ReadDir(filepath.Join(ctrl.fashionModelsDir(), "m_orphan_check"))
	if err != nil {
		t.Fatalf("readdir failed: %v", err)
	}
	if len(entries) != 1 {
		t.Fatalf("expected exactly 1 non-orphan image file after update, got %d", len(entries))
	}

	// Verify all 4 official catalog scene presets produce distinct studio descriptions.
	seen := map[string]bool{}
	for _, preset := range []string{"studio_light_gray", "warm_window_studio", "pure_white_ecom", "soft_editorial_outdoor"} {
		desc := fashionTryonScenePrompt(preset)
		if desc == "" || seen[desc] {
			t.Fatalf("expected distinct non-empty prompt for scene preset %q, got %q", preset, desc)
		}
		seen[desc] = true
	}
}

func TestFashionTryonAndModelAgeAwareHandPrompts(t *testing.T) {
	pose3dShot := colabOneTryonPoseShot{
		ID:       "s1",
		Label:    "托腮特写",
		Kind:     "pose3d",
		View:     "detail",
		BodyType: "female",
		Prompt:   "medium close-up chin rest pose",
		RefImage: &aiprovider.ColabOneReferenceImage{
			Filename: "pose3d.png",
			MIME:     "image/png",
			Data:     []byte{1, 2, 3},
			Role:     "pose",
		},
	}
	prompt := buildFashionTryonShotPrompt(pose3dShot, colabOneTryonStyleOptions{
		ModelAudience: "kids_young",
		ScenePreset:   "studio_light_gray",
		ColorFidelity: "strict",
	}, 1, 1, false, true)
	for _, want := range []string{
		"petite, softly rounded child hands",
		"3-6 year old child",
		"Discard any adult mannequin hand, wrist, or finger proportions",
		"CRITICAL HAND & BODY SCALE OVERRIDE",
		"Strict camera framing override",
		"crisp garment fabric micro-texture, soft natural age-appropriate skin finish",
	} {
		if !strings.Contains(prompt, want) {
			t.Fatalf("expected tryon prompt to contain %q, got %q", want, prompt)
		}
	}
	if strings.Contains(prompt, "authentic skin texture") {
		t.Fatalf("expected decoupled skin/fabric prompt wording without generic authentic skin texture, got %q", prompt)
	}

	// Verify upper-body hero anchor crop trims full-body hero to top ~62% while preserving aspect ratio.
	heroImg := image.NewRGBA(image.Rect(0, 0, 300, 400))
	var heroBuf bytes.Buffer
	if err := png.Encode(&heroBuf, heroImg); err != nil {
		t.Fatalf("encode test hero png: %v", err)
	}
	upperRef := cropFashionUpperBodyHeroPNG(&aiprovider.ColabOneReferenceImage{
		Filename: "hero_master.png",
		MIME:     "image/png",
		Data:     heroBuf.Bytes(),
		Role:     "hero",
	})
	if upperRef == nil || len(upperRef.Data) == 0 {
		t.Fatal("expected non-empty cropped upper hero anchor PNG")
	}
	decoded, err := png.Decode(bytes.NewReader(upperRef.Data))
	if err != nil {
		t.Fatalf("decode upper hero anchor png: %v", err)
	}
	if decoded.Bounds().Dy() != 248 || decoded.Bounds().Dx() != 186 {
		t.Fatalf("expected upper crop 186x248, got %dx%d", decoded.Bounds().Dx(), decoded.Bounds().Dy())
	}

	zhHero := buildFashionHeroModelPrompt("4岁江南甜美双丸子头女童", "kids_young", "")
	if !strings.Contains(zhHero, "小巧圆润童手") {
		t.Fatalf("expected Chinese kids hero prompt to enforce pediatric hand guidance, got %q", zhHero)
	}
	enHero := buildFashionHeroModelPrompt("4 year old sweet girl with twin buns", "kids_toddler", "")
	if !strings.Contains(enHero, "tiny softly rounded toddler hands") {
		t.Fatalf("expected English toddler hero prompt to enforce toddler hand guidance, got %q", enHero)
	}
	enSide := buildFashionMultiViewPrompt("side", "4 year old girl", "")
	if !strings.Contains(enSide, "age-accurate hand size") {
		t.Fatalf("expected multi-view prompt to lock age-accurate hand size, got %q", enSide)
	}

	// AI-expanded child model prompts must also receive pediatric hand lock without injecting gray basewear.
	zhExpanded := buildFashionExpandedHeroModelPrompt("4岁甜美中国女童，穿着浅蓝连衣裙，温柔棚拍自然光。", "清新甜美", "kids_young")
	if !strings.Contains(zhExpanded, "小巧圆润童手") {
		t.Fatalf("expected expanded Chinese kids prompt to include pediatric hand lock, got %q", zhExpanded)
	}
	if strings.Contains(zhExpanded, "浅灰无标") {
		t.Fatalf("expanded prompt must not inject conflicting gray basewear, got %q", zhExpanded)
	}
	enExpanded := buildFashionExpandedHeroModelPrompt("A 3-year-old toddler girl wearing a pastel blue dress in soft studio light.", "", "kids_toddler")
	if !strings.Contains(enExpanded, "tiny softly rounded toddler hands") {
		t.Fatalf("expected expanded English toddler prompt to include toddler hand lock, got %q", enExpanded)
	}
	// Auto audience with explicit toddler 3D mannequin must infer young-child hand guidance cleanly.
	autoToddler := fashionTryonHandAgeGuidance("auto", true, "toddler")
	if !strings.Contains(autoToddler, "3-6 year old child") {
		t.Fatalf("expected auto audience + toddler pose3d to infer young-child hand guidance, got %q", autoToddler)
	}
}
