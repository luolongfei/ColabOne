package controller

import (
	"bytes"
	"context"
	"encoding/base64"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"io"
	"mime"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

func makeLargeTestPNG(t *testing.T, w, h int, bg color.RGBA, faceRect image.Rectangle, faceCol color.RGBA) []byte {
	t.Helper()
	img := image.NewRGBA(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			if image.Pt(x, y).In(faceRect) {
				img.SetRGBA(x, y, faceCol)
			} else {
				img.SetRGBA(x, y, bg)
			}
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, img); err != nil {
		t.Fatalf("encode png: %v", err)
	}
	return buf.Bytes()
}

func TestColabOneGoHandCropMaskAndFaceLockedStitch(t *testing.T) {
	faceBox := [4]float64{360, 100, 520, 280}
	handBox := [4]float64{560, 320, 720, 480}
	cropBox, includesFace := computeColabOneGoHandCropBox(1024, 1360, handBox, &faceBox)
	if !includesFace {
		t.Fatalf("expected face-contextual crop to include nearby face; got cropBox=%v", cropBox)
	}
	if float64(cropBox.Min.X) > faceBox[0] || float64(cropBox.Max.X) < faceBox[2] {
		t.Fatalf("face X range not inside cropBox=%v", cropBox)
	}

	alpha := buildColabOneGoHandMaskAlpha(1024, 1360, cropBox, handBox, &faceBox, 256, 256)
	maskPNG, err := encodeOpenAIAlphaMaskPNG(alpha, 256, 256)
	if err != nil {
		t.Fatalf("encodeOpenAIAlphaMaskPNG failed: %v", err)
	}
	maskImg, err := png.Decode(bytes.NewReader(maskPNG))
	if err != nil {
		t.Fatalf("decode mask png failed: %v", err)
	}
	// Hand center must be transparent (A=0 = editable) in OpenAI mask.
	hx := int(((handBox[0]+handBox[2])*0.5 - float64(cropBox.Min.X)) * 256.0 / float64(cropBox.Dx()))
	hy := int(((handBox[1]+handBox[3])*0.5 - float64(cropBox.Min.Y)) * 256.0 / float64(cropBox.Dy()))
	_, _, _, ha := maskImg.At(hx, hy).RGBA()
	if ha != 0 {
		t.Fatalf("expected hand center to be transparent A=0 in OpenAI mask, got A=%d", ha>>8)
	}
	// Face center must be opaque (A=255 = preserved) in OpenAI mask.
	fx := int(((faceBox[0]+faceBox[2])*0.5 - float64(cropBox.Min.X)) * 256.0 / float64(cropBox.Dx()))
	fy := int(((faceBox[1]+faceBox[3])*0.5 - float64(cropBox.Min.Y)) * 256.0 / float64(cropBox.Dy()))
	_, _, _, fa := maskImg.At(fx, fy).RGBA()
	if fa>>8 != 255 {
		t.Fatalf("expected face center to be opaque A=255 in OpenAI mask, got A=%d", fa>>8)
	}

	// Stitching a bright green refined patch must update hand center while leaving face pixels byte-identical.
	faceRect := image.Rect(360, 100, 520, 280)
	faceCol := color.RGBA{R: 240, G: 210, B: 195, A: 255}
	baseBytes := makeLargeTestPNG(t, 1024, 1360, color.RGBA{R: 120, G: 150, B: 200, A: 255}, faceRect, faceCol)
	baseDecoded, _ := png.Decode(bytes.NewReader(baseBytes))
	baseRGBA := cloneImageToRGBA(baseDecoded)

	greenPatch := image.NewRGBA(image.Rect(0, 0, 256, 256))
	for y := 0; y < 256; y++ {
		for x := 0; x < 256; x++ {
			greenPatch.SetRGBA(x, y, color.RGBA{R: 20, G: 230, B: 40, A: 255})
		}
	}
	stitched := stitchColabOneGoHandPatch(baseRGBA, greenPatch, cropBox, handBox, &faceBox)
	gotHand := stitched.RGBAAt(640, 400)
	if gotHand.G < 200 {
		t.Fatalf("expected hand center to adopt refined patch, got %+v", gotHand)
	}
	gotFace := stitched.RGBAAt(440, 190)
	if gotFace != faceCol {
		t.Fatalf("expected face pixel to remain strictly locked %+v, got %+v", faceCol, gotFace)
	}
}

func TestFashionOutputRefineHandsOpenAIMaskAndRelayAccountIsolation(t *testing.T) {
	ctx := context.Background()
	var mu sync.Mutex
	var sawOpenAIMask bool
	var openAIAuth string
	var openAICalls int
	var volcCalls int
	var volcLastBody string

	refinedPNGBytes := makeLargeTestPNG(
		t, 256, 256,
		color.RGBA{R: 235, G: 205, B: 190, A: 255},
		image.Rect(0, 0, 1, 1),
		color.RGBA{R: 235, G: 205, B: 190, A: 255},
	)
	refinedB64 := base64.StdEncoding.EncodeToString(refinedPNGBytes)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/v1/images/edits" && r.Method == http.MethodPost {
			mediaType, params, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
			if err != nil || !strings.HasPrefix(mediaType, "multipart/") {
				http.Error(w, "expected multipart", http.StatusBadRequest)
				return
			}
			mr := multipart.NewReader(r.Body, params["boundary"])
			hasMask := false
			for {
				p, perr := mr.NextPart()
				if perr == io.EOF {
					break
				}
				if perr != nil {
					http.Error(w, perr.Error(), http.StatusBadRequest)
					return
				}
				data, _ := io.ReadAll(p)
				if p.FormName() == "mask" && len(data) > 8 && bytes.Equal(data[:8], []byte{0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'}) {
					hasMask = true
				}
			}
			mu.Lock()
			openAICalls++
			openAIAuth = r.Header.Get("Authorization")
			if hasMask {
				sawOpenAIMask = true
			}
			mu.Unlock()
			_, _ = w.Write([]byte(`{"data":[{"b64_json":"` + refinedB64 + `"}]}`))
			return
		}
		if r.URL.Path == "/api/v3/images/generations" && r.Method == http.MethodPost {
			bodyBytes, _ := io.ReadAll(r.Body)
			mu.Lock()
			volcCalls++
			volcLastBody = string(bodyBytes)
			mu.Unlock()
			_, _ = w.Write([]byte(`{"data":[{"b64_json":"` + refinedB64 + `"}]}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	ctrl, _, _ := newLiveStudioTestController(t, nil)
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    srv.URL + "/v1",
		"api_key":     "sk-local-hand-secret-111",
		"image_model": "gpt-image-2",
	}); err != nil {
		t.Fatalf("save openai provider: %v", err)
	}
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "volcengine",
		"base_url":    srv.URL + "/api/v3",
		"api_key":     "ark-local-hand-secret-222",
		"image_model": "doubao-seedream-5-5-261028",
	}); err != nil {
		t.Fatalf("save volcengine provider: %v", err)
	}

	origPNG := makeLargeTestPNG(
		t, 640, 800,
		color.RGBA{R: 150, G: 180, B: 220, A: 255},
		image.Rect(240, 80, 380, 220),
		color.RGBA{R: 244, G: 215, B: 200, A: 255},
	)
	savedOrig, err := ctrl.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		Filename:     "01_正面站姿.png",
		Extension:    "png",
		TaskID:       "album-task-001",
	}, origPNG)
	if err != nil {
		t.Fatalf("saveLocalAPIOutput orig: %v", err)
	}

	// Inject hand_audit metadata onto controller snapshot record (as emitted by Colab MediaPipe).
	ctrl.mu.Lock()
	ctrl.data["comfy_outputs"] = []any{
		map[string]any{
			"id":            savedOrig.ID,
			"workflow_id":   savedOrig.WorkflowID,
			"workflow_name": savedOrig.WorkflowName,
			"kind":          "image",
			"filename":      savedOrig.Filename,
			"extension":     "png",
			"mime":          "image/png",
			"size":          savedOrig.Size,
			"task_id":       "album-task-001",
			"storage":       "local_api",
			"hand_audit": map[string]any{
				"width":           640,
				"height":          800,
				"audience":        "kids_toddler",
				"refiner_engine":  "api_openai",
				"refiner_pending": true,
				"face_bbox":       []any{240.0, 80.0, 380.0, 220.0},
				"hands": []any{
					map[string]any{
						"bbox":    []any{400.0, 260.0, 520.0, 380.0},
						"flagged": true,
					},
				},
			},
		},
	}
	ctrl.mu.Unlock()

	// 1. On-demand Gallery RPC with OpenAI API uses native PNG alpha mask and preserves same album task_id!
	rawRes, err := ctrl.Command(ctx, "fashion.output.refine_hands", map[string]any{
		"output_id":   savedOrig.ID,
		"provider_id": "openai",
		"audience":    "auto",
	})
	if err != nil {
		t.Fatalf("fashion.output.refine_hands (openai) failed: %v", err)
	}
	resMap := asMap(rawRes)
	if !asBool(resMap["ok"]) {
		t.Fatalf("expected ok=true, got %#v", resMap)
	}
	outMap := asMap(resMap["output"])
	if got := asString(outMap["filename"]); got != "01_正面站姿_手部精修.png" {
		t.Fatalf("refined filename = %q, want 01_正面站姿_手部精修.png", got)
	}
	if got := asString(outMap["task_id"]); got != "album-task-001" {
		t.Fatalf("expected refined output to stay in same album task_id=album-task-001, got %q", got)
	}

	mu.Lock()
	if !sawOpenAIMask || openAIAuth != "Bearer sk-local-hand-secret-111" || openAICalls != 1 {
		mu.Unlock()
		t.Fatalf("expected 1 OpenAI masked call with local vault key; sawMask=%v auth=%q calls=%d", sawOpenAIMask, openAIAuth, openAICalls)
	}
	mu.Unlock()

	// 1b. Share-scoped calls must fail closed (host-only RPC).
	if _, err := ctrl.Command(ctx, "fashion.output.refine_hands", map[string]any{
		"_share_id":   "share-guest-123",
		"output_id":   savedOrig.ID,
		"provider_id": "openai",
	}); err == nil {
		t.Fatalf("expected share-scoped fashion.output.refine_hands to fail closed")
	}

	// 2. On-demand Gallery RPC on a Local API output NOT in comfy_outputs still preserves
	// original album task_id via localOutputsIndex lookup AND sets refined_from_output_id!
	localOnlyOrig, err := ctrl.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		Filename:     "02_侧面展示.png",
		Extension:    "png",
		TaskID:       "local-album-777",
	}, origPNG)
	if err != nil {
		t.Fatalf("saveLocalAPIOutput localOnlyOrig: %v", err)
	}
	rawVolcRes, err := ctrl.Command(ctx, "fashion.output.refine_hands", map[string]any{
		"output_id":   localOnlyOrig.ID,
		"provider_id": "volcengine",
		"audience":    "kids_young",
	})
	if err != nil {
		t.Fatalf("fashion.output.refine_hands (volcengine) failed: %v", err)
	}
	volcOutMap := asMap(asMap(rawVolcRes)["output"])
	if got := asString(volcOutMap["task_id"]); got != "local-album-777" {
		t.Fatalf("expected local-only refined output to stay in album task_id=local-album-777, got %q", got)
	}
	if got := asString(volcOutMap["refined_from_output_id"]); got != localOnlyOrig.ID {
		t.Fatalf("expected refined_from_output_id=%q, got %q", localOnlyOrig.ID, got)
	}
	mu.Lock()
	if volcCalls != 1 {
		mu.Unlock()
		t.Fatalf("expected 1 Volcengine call, got %d", volcCalls)
	}
	if !strings.Contains(volcLastBody, `"size":"1664x2496"`) {
		mu.Unlock()
		t.Fatalf("expected Volcengine portrait fallback to promote 640x800 to Seedream-safe 1664x2496, got body=%s", volcLastBody)
	}
	mu.Unlock()

	// 3a. Background Scheme B auto-relay must SKIP savedOrig because it was ALREADY refined on disk
	// (prevents accidental duplicate OpenAI billing across desktop restarts!).
	ctrl.mu.Lock()
	ctrl.pendingHandRefineRelay = nil
	ctrl.collectPendingAPIHandRefinementsLocked(asAnySlice(ctrl.data["comfy_outputs"]))
	alreadyRefinedPending := ctrl.pendingHandRefineRelay
	ctrl.pendingHandRefineRelay = nil
	ctrl.mu.Unlock()
	if len(alreadyRefinedPending) != 1 {
		t.Fatalf("expected 1 pending item collected for savedOrig, got %d", len(alreadyRefinedPending))
	}
	ctrl.triggerBackgroundAPIHandRefineRelay(alreadyRefinedPending)
	time.Sleep(100 * time.Millisecond)
	mu.Lock()
	afterSkipCalls := openAICalls
	mu.Unlock()
	if afterSkipCalls != 1 {
		t.Fatalf("expected already-refined output to be skipped by background relay (0 extra calls), got %d total", afterSkipCalls)
	}

	// 3b. A fresh unrefined Scheme B output DOES trigger automatic background relay, deduplicates,
	// REPLACES the unrefined original (keeping ONLY the refined output with inherited provenance/CU/GPU/seq),
	// drops stale accountGen items, and clears cleanly on account switch.
	savedFresh, err := ctrl.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		Filename:     "03_背面露手.png",
		Extension:    "png",
		TaskID:       "album-task-002",
		Engine:       "minimax_h3",
		EngineLabel:  "MiniMax-H3",
		GPUName:      "NVIDIA RTX PRO 6000 Blackwell Server Edition",
		CUConsumed:   0.42,
		CURate:       14.2,
		CreatedAt:    1765001234,
	}, origPNG)
	if err != nil {
		t.Fatalf("saveLocalAPIOutput fresh: %v", err)
	}
	ctrl.recordTaskRunProvenance("album-task-002", ColabOneOutputRunConfig{
		SchemaVersion: 1,
		WorkflowID:    "fashion-tryon-h3",
		WorkflowName:  "AI 模特换装棚拍",
		Engine:        "minimax_h3",
		EngineLabel:   "MiniMax-H3",
		GPUName:       "NVIDIA RTX PRO 6000 Blackwell Server Edition",
	})
	freshOrigMap := map[string]any{
		"id":            savedFresh.ID,
		"workflow_id":   savedFresh.WorkflowID,
		"workflow_name": savedFresh.WorkflowName,
		"kind":          "image",
		"filename":      savedFresh.Filename,
		"extension":     "png",
		"mime":          "image/png",
		"size":          savedFresh.Size,
		"task_id":       "album-task-002",
		"storage":       "local_api",
		"engine":        "minimax_h3",
		"engine_label":  "MiniMax-H3",
		"gpu_name":      "NVIDIA RTX PRO 6000 Blackwell Server Edition",
		"cu_consumed":   0.42,
		"cu_rate":       14.2,
		"created_at":    float64(1765001234),
		"hand_audit": map[string]any{
			"width":           320,
			"height":          400,
			"audience":        "kids_toddler",
			"refiner_engine":  "api_openai",
			"refiner_pending": true,
			"face_bbox":       []any{120.0, 40.0, 190.0, 110.0},
			"hands": []any{
				map[string]any{
					"bbox":    []any{200.0, 130.0, 260.0, 190.0},
					"flagged": true,
				},
			},
		},
	}
	enrichedPreRelay := ctrl.enrichOutputsWithProvenance([]any{freshOrigMap})
	origSeq, _ := asInt(asMap(enrichedPreRelay[0])["output_seq"])
	if origSeq <= 0 {
		t.Fatalf("expected positive output_seq on savedFresh before relay, got %v", origSeq)
	}
	ctrl.mu.Lock()
	ctrl.data["comfy_outputs"] = enrichedPreRelay
	ctrl.pendingHandRefineRelay = nil
	ctrl.collectPendingAPIHandRefinementsLocked(asAnySlice(ctrl.data["comfy_outputs"]))
	queuedCount := len(ctrl.pendingHandRefineRelay)
	pendingItems := ctrl.pendingHandRefineRelay
	ctrl.pendingHandRefineRelay = nil
	ctrl.mu.Unlock()
	if queuedCount != 1 {
		t.Fatalf("expected 1 pending Scheme B relay item for fresh output, got %d", queuedCount)
	}

	ctrl.triggerBackgroundAPIHandRefineRelay(pendingItems)
	// Wait briefly for background relay worker to complete (generous under -race load).
	deadline := time.Now().Add(20 * time.Second)
	for time.Now().Before(deadline) {
		if ctrl.hasLocalRefinedOutputForSource(savedFresh.ID) {
			ctrl.handRefineRelayMu.Lock()
			busy := ctrl.handRefineRelayActive
			ctrl.handRefineRelayMu.Unlock()
			if !busy {
				break
			}
		}
		time.Sleep(25 * time.Millisecond)
	}
	mu.Lock()
	afterRelayCalls := openAICalls
	mu.Unlock()
	if afterRelayCalls != 2 {
		t.Fatalf("expected Scheme B background relay to run 1 extra OpenAI call (total 2), got %d", afterRelayCalls)
	}

	// Verify ONLY the refined output remains for album-task-002 (unrefined savedFresh is deleted & suppressed).
	if !ctrl.hasLocalRefinedOutputForSource(savedFresh.ID) {
		t.Fatalf("expected hasLocalRefinedOutputForSource(%q) to remain true after replacing source", savedFresh.ID)
	}
	ctrl.localOutputsMu.Lock()
	stillLocal := ctrl.localOutputsIndex != nil && ctrl.localOutputsIndex.Items[savedFresh.ID] != nil
	ctrl.localOutputsMu.Unlock()
	if stillLocal {
		t.Fatalf("expected unrefined source %q removed from localOutputsIndex after relay replacement", savedFresh.ID)
	}
	// Even if a stale remote/Drive snapshot still reports savedFresh.ID, mergeLocalAPIOutputsForSnapshot must suppress it!
	mergedAfterRelay := ctrl.enrichOutputsWithProvenance(ctrl.mergeLocalAPIOutputsForSnapshot([]any{freshOrigMap}))
	var album2Outputs []map[string]any
	for _, raw := range mergedAfterRelay {
		m := asMap(raw)
		if asString(m["id"]) == savedFresh.ID {
			t.Fatalf("unrefined source %q must NOT appear after third-party relay replacement: %#v", savedFresh.ID, m)
		}
		if asString(m["task_id"]) == "album-task-002" {
			album2Outputs = append(album2Outputs, m)
		}
	}
	if len(album2Outputs) != 1 {
		t.Fatalf("expected ONLY 1 refined output for album-task-002, got %d: %#v", len(album2Outputs), album2Outputs)
	}
	refinedOnly := album2Outputs[0]
	if asString(refinedOnly["refined_from_output_id"]) != savedFresh.ID || !asBool(refinedOnly["replaces_source_output"]) {
		t.Fatalf("expected replacement provenance markers on refined output, got %#v", refinedOnly)
	}
	refinedSeq, _ := asInt(refinedOnly["output_seq"])
	if asString(refinedOnly["gpu_name"]) != "NVIDIA RTX PRO 6000 Blackwell Server Edition" ||
		asString(refinedOnly["engine"]) != "minimax_h3" ||
		refinedSeq != origSeq {
		t.Fatalf("expected refined output to inherit gpu_name/engine/output_seq=%d, got %#v", origSeq, refinedOnly)
	}

	// Re-triggering the exact same output under the same accountGen must deduplicate (zero extra calls).
	ctrl.triggerBackgroundAPIHandRefineRelay(pendingItems)
	time.Sleep(80 * time.Millisecond)
	mu.Lock()
	dedupCalls := openAICalls
	mu.Unlock()
	if dedupCalls != 2 {
		t.Fatalf("expected deduplication to prevent repeat relay, got %d calls", dedupCalls)
	}

	// Stale accountGen items must be ignored after account switch, and helper edge cases hold.
	ctrl.accountGen.Add(1)
	staleItem := pendingItems[0]
	staleItem.OutputID = newRandomHex32ID()
	ctrl.triggerBackgroundAPIHandRefineRelay([]colabOneHandRefineRelayItem{staleItem})
	ctrl.handRefineRelayMu.Lock()
	if len(ctrl.handRefineRelayQueue) != 0 {
		ctrl.handRefineRelayMu.Unlock()
		t.Fatalf("expected stale accountGen item to be dropped before enqueue")
	}
	ctrl.handRefineRelayMu.Unlock()

	if got := buildRefinedHandFilename("01_look.png", "jpg"); got != "01_look_手部精修.jpg" {
		t.Fatalf("buildRefinedHandFilename jpg = %q", got)
	}
	if got := buildRefinedHandFilename("01_look_手部精修.png", "png"); got != "01_look_手部精修_2.png" {
		t.Fatalf("buildRefinedHandFilename repeat #2 = %q", got)
	}
	if got := buildRefinedHandFilename("01_look_手部精修_2.png", "png"); got != "01_look_手部精修_3.png" {
		t.Fatalf("buildRefinedHandFilename repeat #3 = %q", got)
	}

	// Account switch clears queue & dedup state cleanly.
	ctrl.resetAPIHandRefineRelayForAccountSwitch()
	ctrl.handRefineRelayMu.Lock()
	if len(ctrl.handRefineRelayQueue) != 0 || len(ctrl.handRefineRelayQueued) != 0 {
		ctrl.handRefineRelayMu.Unlock()
		t.Fatalf("expected resetAPIHandRefineRelayForAccountSwitch to clear queue & dedup map")
	}
	ctrl.handRefineRelayMu.Unlock()
}

func TestColabOneGoJointTwoHandSinglePassOpenAIRefine(t *testing.T) {
	ctx := context.Background()
	var mu sync.Mutex
	var openAICalls int
	var lastPrompt string
	var lastMaskPNG []byte

	refinedPNGBytes := makeLargeTestPNG(
		t, 256, 256,
		color.RGBA{R: 30, G: 225, B: 60, A: 255},
		image.Rect(0, 0, 1, 1),
		color.RGBA{R: 30, G: 225, B: 60, A: 255},
	)
	refinedB64 := base64.StdEncoding.EncodeToString(refinedPNGBytes)

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/v1/images/edits" && r.Method == http.MethodPost {
			_, params, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
			if err != nil {
				http.Error(w, "bad multipart", http.StatusBadRequest)
				return
			}
			mr := multipart.NewReader(r.Body, params["boundary"])
			var gotPrompt string
			var gotMask []byte
			for {
				p, perr := mr.NextPart()
				if perr == io.EOF {
					break
				}
				if perr != nil {
					http.Error(w, perr.Error(), http.StatusBadRequest)
					return
				}
				data, _ := io.ReadAll(p)
				switch p.FormName() {
				case "prompt":
					gotPrompt = string(data)
				case "mask":
					gotMask = data
				}
			}
			mu.Lock()
			openAICalls++
			lastPrompt = gotPrompt
			lastMaskPNG = gotMask
			mu.Unlock()
			_, _ = w.Write([]byte(`{"data":[{"b64_json":"` + refinedB64 + `"}]}`))
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()

	ctrl, _, _ := newLiveStudioTestController(t, nil)
	if _, err := ctrl.Command(ctx, "ai.providers.save", map[string]any{
		"provider_id": "openai",
		"base_url":    srv.URL + "/v1",
		"api_key":     "sk-joint-hand-secret",
		"image_model": "gpt-image-2",
	}); err != nil {
		t.Fatalf("save openai provider: %v", err)
	}

	origPNG := makeLargeTestPNG(
		t, 1024, 1360,
		color.RGBA{R: 150, G: 180, B: 220, A: 255},
		image.Rect(420, 120, 600, 320),
		color.RGBA{R: 244, G: 215, B: 200, A: 255},
	)
	savedOrig, err := ctrl.saveLocalAPIOutput(ColabOneLocalAPIOutputRecord{
		WorkflowID:   "fashion-tryon-h3",
		WorkflowName: "AI 模特换装棚拍",
		Filename:     "05_双手轻叠.png",
		Extension:    "png",
		TaskID:       "joint-album-001",
	}, origPNG)
	if err != nil {
		t.Fatalf("saveLocalAPIOutput: %v", err)
	}

	// Two adjacent touching hands + face (Shot 5 geometry) must execute in ONE single OpenAI call!
	ctrl.mu.Lock()
	ctrl.data["comfy_outputs"] = []any{
		map[string]any{
			"id":            savedOrig.ID,
			"workflow_id":   savedOrig.WorkflowID,
			"workflow_name": savedOrig.WorkflowName,
			"kind":          "image",
			"filename":      savedOrig.Filename,
			"extension":     "png",
			"mime":          "image/png",
			"size":          savedOrig.Size,
			"task_id":       "joint-album-001",
			"storage":       "local_api",
			"hand_audit": map[string]any{
				"width":     1024,
				"height":    1360,
				"audience":  "kids_young",
				"face_bbox": []any{420.0, 120.0, 600.0, 320.0},
				"hands": []any{
					map[string]any{"bbox": []any{320.0, 740.0, 510.0, 930.0}, "flagged": true},
					map[string]any{"bbox": []any{515.0, 740.0, 705.0, 930.0}, "flagged": true},
				},
			},
		},
	}
	ctrl.mu.Unlock()

	rawRes, err := ctrl.Command(ctx, "fashion.output.refine_hands", map[string]any{
		"output_id":   savedOrig.ID,
		"provider_id": "openai",
		"audience":    "kids_young",
	})
	if err != nil {
		t.Fatalf("joint two-hand refine failed: %v", err)
	}
	resMap := asMap(rawRes)
	if gotHands, _ := asInt(resMap["refined_hands"]); gotHands != 2 {
		t.Fatalf("expected refined_hands=2, got %v", resMap["refined_hands"])
	}

	mu.Lock()
	calls := openAICalls
	prompt := lastPrompt
	maskBytes := lastMaskPNG
	mu.Unlock()

	if calls != 1 {
		t.Fatalf("expected 1 joint OpenAI call for two adjacent hands (not 2 sequential calls), got %d", calls)
	}
	if !strings.Contains(prompt, "BILATERAL SYMMETRY LOCK") {
		t.Fatalf("expected bilateral symmetry lock in joint prompt, got %q", prompt)
	}
	if !strings.Contains(prompt, "SLEEVE CUFF & NATURAL POSE LOCK") {
		t.Fatalf("expected sleeve cuff & natural pose lock in joint prompt, got %q", prompt)
	}
	maskImg, err := png.Decode(bytes.NewReader(maskBytes))
	if err != nil {
		t.Fatalf("decode joint mask png: %v", err)
	}
	maskW := float64(maskImg.Bounds().Dx())
	maskH := float64(maskImg.Bounds().Dy())
	if maskW != 1024 || maskH != 1536 {
		t.Fatalf("expected portrait aspect-adaptive OpenAI mask 1024x1536, got %vx%v", maskW, maskH)
	}
	// Verify bridge midpoint between both touching hands is transparent (A=0 = editable)
	// while face center remains opaque (A=255 = preserved)!
	faceBox := [4]float64{420, 120, 600, 320}
	cropBox, incFace := computeColabOneGoJointHandsCropBox(
		1024, 1360,
		[][4]float64{{320, 740, 510, 930}, {515, 740, 705, 930}},
		&faceBox,
	)
	if !incFace {
		t.Fatalf("expected joint crop to include face")
	}
	midX := int((512.0 - float64(cropBox.Min.X)) * maskW / float64(cropBox.Dx()))
	midY := int((835.0 - float64(cropBox.Min.Y)) * maskH / float64(cropBox.Dy()))
	_, _, _, midA := maskImg.At(midX, midY).RGBA()
	if midA != 0 {
		t.Fatalf("expected bridge midpoint between touching hands to be transparent A=0, got A=%d", midA>>8)
	}
	fx := int((510.0 - float64(cropBox.Min.X)) * maskW / float64(cropBox.Dx()))
	fy := int((220.0 - float64(cropBox.Min.Y)) * maskH / float64(cropBox.Dy()))
	_, _, _, faceA := maskImg.At(fx, fy).RGBA()
	if faceA>>8 != 255 {
		t.Fatalf("expected face center to stay strictly opaque A=255, got A=%d", faceA>>8)
	}

	// Verify Shot 5 3:4 half-body portrait (1728x2304) includes BOTH hands + face and maps to 1024x1536,
	// AND wrist sleeve-cuff half-plane hard lock keeps sleeve cuff pixels strictly untouched!
	s5Face := [4]float64{648, 240, 1080, 660}
	s5Hands := [][4]float64{{580, 1660, 880, 2080}, {890, 1660, 1180, 2100}}
	s5Crop, s5Inc := computeColabOneGoJointHandsCropBox(1728, 2304, s5Hands, &s5Face)
	if !s5Inc {
		t.Fatalf("expected Shot 5 3:4 portrait crop to include face, got crop=%v", s5Crop)
	}
	s5W, s5H := computeColabOneGoAPIRenderSize(s5Crop)
	if s5W != 1024 || s5H != 1536 {
		t.Fatalf("expected Shot 5 API render size 1024x1536, got %dx%d", s5W, s5H)
	}
	// Volcengine Seedream 4.5/5.0/5.5 requires >= 3,686,400 pixels for all aspect ratios!
	vPortW, vPortH := computeColabOneGoAPIRenderSizeForProvider("volcengine", s5Crop)
	if vPortW != 1664 || vPortH != 2496 || vPortW*vPortH < 3686400 {
		t.Fatalf("expected Volcengine portrait render size 1664x2496 (>=3.68MP), got %dx%d", vPortW, vPortH)
	}
	vSqW, vSqH := computeColabOneGoAPIRenderSizeForProvider("volcengine", image.Rect(0, 0, 800, 800))
	if vSqW != 2048 || vSqH != 2048 || vSqW*vSqH < 3686400 {
		t.Fatalf("expected Volcengine square render size 2048x2048 (>=3.68MP), got %dx%d", vSqW, vSqH)
	}
	vLandW, vLandH := computeColabOneGoAPIRenderSizeForProvider("volcengine", image.Rect(0, 0, 1200, 800))
	if vLandW != 2496 || vLandH != 1664 || vLandW*vLandH < 3686400 {
		t.Fatalf("expected Volcengine landscape render size 2496x1664 (>=3.68MP), got %dx%d", vLandW, vLandH)
	}

	cuffHands := []colabOneHandAuditHand{
		{
			BBox:          [4]float64{580, 1660, 880, 2080},
			HasWrist:      true,
			Wrist:         [2]float64{730, 1670},
			HasPalmCenter: true,
			PalmCenter:    [2]float64{730, 1810}, // Hanging down -> pixels at y < 1665 are sleeve cuff!
			Flagged:       true,
		},
	}
	cuffAlpha := buildColabOneGoJointHandsMaskAlphaWithHands(1728, 2304, s5Crop, cuffHands, &s5Face, 256, 384)
	cuffX := int((730.0 - float64(s5Crop.Min.X)) * 256.0 / float64(s5Crop.Dx()))
	cuffY := int((1645.0 - float64(s5Crop.Min.Y)) * 384.0 / float64(s5Crop.Dy()))
	if got := cuffAlpha[cuffY*256+cuffX]; got != 0.0 {
		t.Fatalf("expected velvet sleeve cuff behind wrist to stay strictly 0.0, got %v", got)
	}
	palmY := int((1870.0 - float64(s5Crop.Min.Y)) * 384.0 / float64(s5Crop.Dy()))
	if got := cuffAlpha[palmY*256+cuffX]; got < 0.95 {
		t.Fatalf("expected palm center below wrist to remain fully editable (>=0.95), got %v", got)
	}
}

func TestHandRefineSecondaryEndpointBoundedValidationAndRelayRollbackCap(t *testing.T) {
	ctx := context.Background()

	// 1) findOutputRecordAndAuditMeta searches c.instanceStates & returns owning endpoint;
	//    refineOutputHandsWithAPI rejects non-image outputs BEFORE streaming/decoding.
	h := newTestHarness(t, false)
	secOutID := "e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1e1"
	vidOutID := "e2e2e2e2e2e2e2e2e2e2e2e2e2e2e2e2"
	h.provider.addManagedSession("ep-primary", "L4", "STANDARD", true)
	h.provider.addManagedSession("ep-secondary", "A100", "STANDARD", false)
	h.ctrl.mu.Lock()
	h.ctrl.instanceStates["ep-secondary"] = &instanceCache{
		Runtime: map[string]any{"state": "ready", "id": "ep-secondary"},
		ComfyOutputs: []any{
			map[string]any{
				"id":        secOutID,
				"filename":  "sec_look.png",
				"extension": "png",
				"mime":      "image/png",
				"size":      1024,
				"storage":   "runtime",
				"hand_audit": map[string]any{
					"width":  256,
					"height": 256,
					"hands": []any{
						map[string]any{"bbox": []any{20, 20, 100, 100}, "flagged": true},
					},
				},
			},
		},
	}
	h.ctrl.mu.Unlock()
	h.ctrl.Update(map[string]any{
		"runtime": map[string]any{"state": "ready", "id": "ep-primary"},
		"comfy_outputs": []any{
			map[string]any{"id": vidOutID, "filename": "clip.mp4", "extension": "mp4", "mime": "video/mp4", "size": 2048, "storage": "runtime"},
		},
	})

	rec, audit, ownerEP := h.ctrl.findOutputRecordAndAuditMeta(secOutID)
	if rec == nil || audit == nil || len(audit.Hands) != 1 || ownerEP != "ep-secondary" {
		t.Fatalf("expected secondary endpoint discovery ep-secondary with hand_audit, got ep=%q rec=%v audit=%+v", ownerEP, rec != nil, audit)
	}

	// Non-image video output must be rejected before streaming.
	_ = h.vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		aiprovider.ColabOneProviderOpenAI: map[string]any{
			"api_key":     "sk-test-guard",
			"base_url":    "http://127.0.0.1:1/v1",
			"image_model": "gpt-image-1.5",
		},
	})
	if _, _, err := h.ctrl.refineOutputHandsWithAPI(ctx, vidOutID, "openai", "auto", "", false, true, "t-vid", false, nil); err == nil || !strings.Contains(err.Error(), "图像") {
		t.Fatalf("expected non-image video output rejected before streaming, got %v", err)
	}

	// 2) cleanupSupersededHandRefineSource targets secondary owning endpoint (not active primary).
	var deletedEP, deletedPath string
	h.provider.rpcFn = func(_ context.Context, method, path string, _ any, opts ColabOneRPCOptions) (any, error) {
		if method == "DELETE" {
			deletedEP = opts.Endpoint
			deletedPath = path
		}
		return map[string]any{"ok": true}, nil
	}
	h.ctrl.cleanupSupersededHandRefineSource(ctx, secOutID, ownerEP)
	if deletedEP != "ep-secondary" || deletedPath != "comfyui/outputs/"+secOutID {
		t.Fatalf("expected DELETE pinned to ep-secondary, got ep=%q path=%q", deletedEP, deletedPath)
	}

	// 3) handRefineRelayQueued cap (<= 2048) AND spawn-failure rollback when controller is closed.
	h.ctrl.handRefineRelayMu.Lock()
	h.ctrl.handRefineRelayQueued = make(map[string]bool, colabOneHandRefineRelayMaxQueued+10)
	for i := 0; i < colabOneHandRefineRelayMaxQueued+5; i++ {
		h.ctrl.handRefineRelayQueued[fmt.Sprintf("0|acct|openai|%032x", i)] = true
	}
	h.ctrl.handRefineRelayMu.Unlock()

	// Simulate spawn returning false (controller closing right before spawn) while rootCtx is still active.
	h.ctrl.spawnMu.Lock()
	h.ctrl.closed = true
	h.ctrl.spawnMu.Unlock()
	defer func() {
		h.ctrl.spawnMu.Lock()
		h.ctrl.closed = false
		h.ctrl.spawnMu.Unlock()
	}()
	newItem := colabOneHandRefineRelayItem{
		OutputID:      "f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1f1",
		ProviderID:    "openai",
		Audience:      "female",
		AccountGen:    h.ctrl.accountGen.Load(),
		HasAccountGen: true,
	}
	h.ctrl.triggerBackgroundAPIHandRefineRelay([]colabOneHandRefineRelayItem{newItem})
	h.ctrl.handRefineRelayMu.Lock()
	qLen := len(h.ctrl.handRefineRelayQueue)
	active := h.ctrl.handRefineRelayActive
	queuedLen := len(h.ctrl.handRefineRelayQueued)
	newKey := fmt.Sprintf("%d|%s|openai|%s", newItem.AccountGen, h.ctrl.currentDriveAccountKey(), newItem.OutputID)
	stillQueued := h.ctrl.handRefineRelayQueued[newKey]
	h.ctrl.handRefineRelayMu.Unlock()
	if qLen != 0 || active || stillQueued {
		t.Fatalf("expected spawn-failure rollback to clear queue/active/new key, got qLen=%d active=%v stillQueued=%v", qLen, active, stillQueued)
	}
	if queuedLen > colabOneHandRefineRelayMaxQueued {
		t.Fatalf("expected handRefineRelayQueued capped at <= %d, got %d", colabOneHandRefineRelayMaxQueued, queuedLen)
	}
}
