package controller

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"image"
	"image/color"
	"image/png"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

func makeTinyTestWAVBytes() []byte {
	// Valid 44-byte RIFF/WAVE header + 160 samples of silence (8kHz 16-bit mono).
	const numSamples = 160
	dataLen := numSamples * 2
	buf := make([]byte, 44+dataLen)
	copy(buf[0:4], "RIFF")
	binary.LittleEndian.PutUint32(buf[4:8], uint32(36+dataLen))
	copy(buf[8:12], "WAVE")
	copy(buf[12:16], "fmt ")
	binary.LittleEndian.PutUint32(buf[16:20], 16)
	binary.LittleEndian.PutUint16(buf[20:22], 1)
	binary.LittleEndian.PutUint16(buf[22:24], 1)
	binary.LittleEndian.PutUint32(buf[24:28], 8000)
	binary.LittleEndian.PutUint32(buf[28:32], 16000)
	binary.LittleEndian.PutUint16(buf[32:34], 2)
	binary.LittleEndian.PutUint16(buf[34:36], 16)
	copy(buf[36:40], "data")
	binary.LittleEndian.PutUint32(buf[40:44], uint32(dataLen))
	return buf
}

func makeTinyTestPNGDataURL() string {
	// Minimal 1x1 transparent PNG.
	const tinyPNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
	return "data:image/png;base64," + tinyPNG
}

func TestAnimeCastCRUDVoiceAudioAndShareIsolation(t *testing.T) {
	dir := t.TempDir()
	ctrl := &ColabOneController{directory: dir}
	ctx := context.Background()

	wavDataURL := "data:audio/wav;base64," + base64.StdEncoding.EncodeToString(makeTinyTestWAVBytes())
	saveRes, err := ctrl.handleAnimeCastSave(ctx, map[string]any{
		"id":                   "hero_lingyan",
		"kind":                 "character",
		"name":                 "凌炎（主角）",
		"style_preset":         "jp_cel",
		"appearance_prompt_zh": "黑发红瞳少年，白色立领战衣，锐利二次元赛璐珞线稿",
		"views": []any{
			map[string]any{"role": "front", "data_url": makeTinyTestPNGDataURL()},
		},
		"voice_profile": map[string]any{
			"language":           "zh",
			"tts_engine":         "indextts2",
			"voice_mode":         "clone",
			"voice_preset_id":    "anime_zh_shonen",
			"emotion_prompt":     "坚定热血",
			"ref_audio_data_url": wavDataURL,
			"ref_audio_text":     "绝不后退。",
		},
	})
	if err != nil {
		t.Fatalf("handleAnimeCastSave failed: %v", err)
	}
	rec := saveRes.(map[string]any)["item"].(*ColabOneAnimeCastRecord)
	if len(rec.Views) != 1 || rec.Views[0].Role != "front" {
		t.Fatalf("expected 1 saved front view, got %+v", rec.Views)
	}
	if rec.VoiceProfile.RefAudioFilename == "" || rec.VoiceProfile.RefAudioMIME != "audio/wav" {
		t.Fatalf("expected saved wav ref audio, got %+v", rec.VoiceProfile)
	}

	// Verify asset read for both view image and voice reference audio.
	imgAsset, err := ctrl.handleAnimeCastAsset(ctx, map[string]any{
		"id":       "hero_lingyan",
		"filename": rec.Views[0].Filename,
	})
	if err != nil || !strings.HasPrefix(asString(imgAsset.(map[string]any)["data_url"]), "data:image/png;base64,") {
		t.Fatalf("expected PNG data_url, err=%v res=%#v", err, imgAsset)
	}
	audAsset, err := ctrl.handleAnimeCastAsset(ctx, map[string]any{
		"id":       "hero_lingyan",
		"filename": rec.VoiceProfile.RefAudioFilename,
	})
	if err != nil || !strings.HasPrefix(asString(audAsset.(map[string]any)["data_url"]), "data:audio/wav;base64,") {
		t.Fatalf("expected WAV data_url, err=%v res=%#v", err, audAsset)
	}

	// Path traversal must be rejected.
	if _, err := ctrl.handleAnimeCastAsset(ctx, map[string]any{
		"id":       "hero_lingyan",
		"filename": "../index.json",
	}); err == nil {
		t.Fatalf("expected traversal rejection")
	}

	// Share scope isolation: guest share must NOT see host cast items.
	shareList, err := ctrl.handleAnimeCastList(ctx, map[string]any{"_share_id": "abcdefgh1234"})
	if err != nil {
		t.Fatalf("share list failed: %v", err)
	}
	if items := shareList.(map[string]any)["items"].([]*ColabOneAnimeCastRecord); len(items) != 0 {
		t.Fatalf("expected empty share cast list, got %d items", len(items))
	}

	// Delete removes item cleanly.
	if _, err := ctrl.handleAnimeCastDelete(ctx, map[string]any{"id": "hero_lingyan"}); err != nil {
		t.Fatalf("delete failed: %v", err)
	}
	hostList, err := ctrl.handleAnimeCastList(ctx, map[string]any{})
	if err != nil {
		t.Fatalf("host list failed: %v", err)
	}
	if items := hostList.(map[string]any)["items"].([]*ColabOneAnimeCastRecord); len(items) != 0 {
		t.Fatalf("expected empty host cast list after delete, got %d", len(items))
	}
}

func TestAnimeProjectsAndOfflineDirectorBreakdown(t *testing.T) {
	dir := t.TempDir()
	ctrl := &ColabOneController{directory: dir}
	ctx := context.Background()

	// Offline AI Director fallback splits story cleanly into scenes & shots.
	dirRes, err := ctrl.handleAnimeDirectorBreakdown(ctx, map[string]any{
		"story_text":   "夕阳下的屋顶，主角握紧长剑。\n突然黑影袭来，主角挥剑迎击。\n光芒散去，两人对峙。",
		"anime_style":  "jp_cel",
		"aspect_ratio": "16:9",
		"language":     "bilingual_zh_ja",
		"shot_count":   4,
		"provider":     "offline",
		"cast": []any{
			map[string]any{"id": "hero_lingyan", "name": "凌炎"},
		},
	})
	if err != nil {
		t.Fatalf("offline director breakdown failed: %v", err)
	}
	dr := dirRes.(*colabOneAnimeDirectorResult)
	if dr.Provider != "offline_fallback" || len(dr.Shots) != 3 || len(dr.Scenes) != 1 {
		t.Fatalf("unexpected director result: %+v", dr)
	}

	// Save episode project + shot keyframe attachment.
	saveRes, err := ctrl.handleAnimeProjectsSave(ctx, map[string]any{
		"project": map[string]any{
			"id":            "ep_01_rooftop",
			"title":         "第一话：夕阳天台",
			"anime_style":   "jp_cel",
			"aspect_ratio":  "16:9",
			"subtitle_mode": "bilingual_zh_ja",
			"scenes":        dr.Scenes,
			"shots":         dr.Shots,
		},
		"assets": []any{
			map[string]any{"filename": "shot_01_start.png", "data_url": makeTinyTestPNGDataURL()},
		},
	})
	if err != nil {
		t.Fatalf("handleAnimeProjectsSave failed: %v", err)
	}
	if saved := saveRes.(map[string]any)["saved_assets"].(map[string]string); saved["shot_01_start.png"] == "" {
		t.Fatalf("expected saved keyframe asset hash")
	}

	// Reload project & asset.
	getRes, err := ctrl.handleAnimeProjectsGet(ctx, map[string]any{"id": "ep_01_rooftop"})
	if err != nil {
		t.Fatalf("handleAnimeProjectsGet failed: %v", err)
	}
	if asString(getRes.(map[string]any)["project"].(map[string]any)["title"]) != "第一话：夕阳天台" {
		t.Fatalf("unexpected reloaded project: %#v", getRes)
	}
	kfRes, err := ctrl.handleAnimeProjectsAsset(ctx, map[string]any{
		"id":       "ep_01_rooftop",
		"filename": "shot_01_start.png",
	})
	if err != nil || !strings.HasPrefix(asString(kfRes.(map[string]any)["data_url"]), "data:image/png;base64,") {
		t.Fatalf("expected shot keyframe asset, err=%v", err)
	}

	if _, err := ctrl.handleAnimeProjectsDelete(ctx, map[string]any{"id": "ep_01_rooftop"}); err != nil {
		t.Fatalf("delete project failed: %v", err)
	}
}

func TestAnimeCastEightViewsPropRoleAndGuestLoopbackSSRFGuard(t *testing.T) {
	dir := t.TempDir()
	ctrl := &ColabOneController{directory: dir}
	ctx := context.Background()

	// 8 views including prop_main must be accepted and preserve prop_main role.
	views8 := make([]any, 0, 8)
	roles := []string{"front", "side", "back", "expression_happy", "expression_angry", "expression_sad", "scene_wide", "prop_main"}
	for _, role := range roles {
		views8 = append(views8, map[string]any{"role": role, "data_url": makeTinyTestPNGDataURL()})
	}
	res, err := ctrl.handleAnimeCastSave(ctx, map[string]any{
		"id":    "sacred_blade",
		"kind":  "prop",
		"name":  "星陨之剑",
		"views": views8,
	})
	if err != nil {
		t.Fatalf("expected 8 views with prop_main to succeed, got err=%v", err)
	}
	rec := res.(map[string]any)["item"].(*ColabOneAnimeCastRecord)
	if len(rec.Views) != 8 || rec.Views[7].Role != "prop_main" {
		t.Fatalf("expected 8 views ending with prop_main, got len=%d last=%+v", len(rec.Views), rec.Views[len(rec.Views)-1])
	}

	// Simulate app restart with fresh controller instance: 8-view asset MUST reload cleanly from disk!
	reloadedCtrl := &ColabOneController{directory: dir}
	reloadedList, err := reloadedCtrl.handleAnimeCastList(ctx, map[string]any{})
	if err != nil {
		t.Fatalf("reloaded handleAnimeCastList failed: %v", err)
	}
	reloadedItems := reloadedList.(map[string]any)["items"].([]*ColabOneAnimeCastRecord)
	if len(reloadedItems) != 1 || len(reloadedItems[0].Views) != 8 {
		t.Fatalf("expected 8-view asset to survive restart, got %+v", reloadedItems)
	}

	// Director breakdown must accept "story" alias (not only "story_text") and sanitize dirty LLM fields.
	storyRes, err := ctrl.handleAnimeDirectorBreakdown(ctx, map[string]any{
		"story":    "少年站在屋顶迎风拔剑。\n强敌现身。",
		"provider": "offline",
	})
	if err != nil || len(storyRes.(*colabOneAnimeDirectorResult).Shots) != 2 {
		t.Fatalf("expected director breakdown via story key, err=%v res=%#v", err, storyRes)
	}
	cleanSc, cleanSh := sanitizeAnimeDirectorBreakdown(
		[]map[string]any{{"scene_id": "场景一", "bgm_bpm": 999, "bgm_mode": "invalid"}},
		[]map[string]any{
			{
				"shot_id":          "镜头1",
				"shot_type":        "unknown_type",
				"duration_seconds": 0.2,
				"dialogues": []any{
					map[string]any{"text_primary": "L1", "language": "bad"},
					map[string]any{"text_primary": "L2", "language": "ja"},
					map[string]any{"text_primary": "L3"},
					map[string]any{"text_primary": "L4"},
					map[string]any{"text_primary": "L5_overflow"},
				},
			},
			{"shot_id": "镜头1", "shot_type": "action_i2v", "duration_seconds": 99.0},
		},
		"hero_1",
		"林渊",
	)
	if len(cleanSc) != 1 || cleanSc[0]["bgm_bpm"].(int) != 220 || cleanSc[0]["bgm_mode"] != "ace_step_1_5" {
		t.Fatalf("scene sanitization failed: %+v", cleanSc)
	}
	if len(cleanSh) != 2 || cleanSh[0]["shot_id"] == cleanSh[1]["shot_id"] ||
		cleanSh[0]["shot_type"] != "talking_single" || cleanSh[0]["duration_seconds"].(float64) != 1.5 ||
		cleanSh[1]["duration_seconds"].(float64) != 20.0 || len(cleanSh[0]["dialogues"].([]map[string]any)) != 4 {
		t.Fatalf("shot sanitization failed: %+v", cleanSh)
	}

	// 9 views must be rejected.
	views9 := append(views8, map[string]any{"role": "front", "data_url": makeTinyTestPNGDataURL()})
	if _, err := ctrl.handleAnimeCastSave(ctx, map[string]any{
		"id":    "too_many_views",
		"kind":  "character",
		"name":  "越界角色",
		"views": views9,
	}); err == nil {
		t.Fatalf("expected 9 views to be rejected")
	}

	// Guest SSRF guard: _forbid_loopback=true must block loopback provider BaseURL.
	shareID := "guestshare01"
	vault := NewColabOneMemoryVault()
	ctrl.vault = vault
	if err := vault.Set(aiProvidersVaultKeyForScope(shareID), map[string]any{
		aiprovider.ColabOneProviderOpenAI: map[string]any{
			"api_key":    "sk-test-loopback",
			"base_url":   "http://127.0.0.1:9999/v1",
			"text_model": "gpt-4o-mini",
		},
	}); err != nil {
		t.Fatalf("vault.Set failed: %v", err)
	}

	if _, err := ctrl.handleAnimeDirectorBreakdown(ctx, map[string]any{
		"_share_id":        shareID,
		"_forbid_loopback": true,
		"story_text":       "少年站在雨夜天台，准备发起决战。",
		"provider":         "openai",
	}); err == nil {
		t.Fatalf("expected loopback BaseURL to be rejected when _forbid_loopback=true")
	}
}

func makeSolidRGBAEncodedPNG(w, h int, c color.NRGBA) []byte {
	img := image.NewNRGBA(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			img.SetNRGBA(x, y, c)
		}
	}
	var buf bytes.Buffer
	_ = png.Encode(&buf, img)
	return buf.Bytes()
}

func makeCenterHoleMaskPNG(w, h int) []byte {
	img := image.NewNRGBA(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			if x >= w/4 && x < 3*w/4 && y >= h/4 && y < 3*h/4 {
				// Transparent hole = user-brushed region to edit
				img.SetNRGBA(x, y, color.NRGBA{0, 0, 0, 0})
			} else {
				// Opaque = locked region to keep identical
				img.SetNRGBA(x, y, color.NRGBA{255, 255, 255, 255})
			}
		}
	}
	var buf bytes.Buffer
	_ = png.Encode(&buf, img)
	return buf.Bytes()
}

func TestAnimeCastDualTrackExternalAPIHeroViewsAndMaskedEdit(t *testing.T) {
	redPNG := makeSolidRGBAEncodedPNG(64, 64, color.NRGBA{220, 40, 40, 255})
	bluePNG := makeSolidRGBAEncodedPNG(64, 64, color.NRGBA{30, 120, 240, 255})
	maskPNG := makeCenterHoleMaskPNG(64, 64)

	redB64 := base64.StdEncoding.EncodeToString(redPNG)
	blueB64 := base64.StdEncoding.EncodeToString(bluePNG)
	redDataURL := "data:image/png;base64," + redB64
	maskDataURL := "data:image/png;base64," + base64.StdEncoding.EncodeToString(maskPNG)

	var sawOpenAIMask bool
	var sawVolcChatFallback bool
	var sawOpenAIGenCount int

	mockSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch {
		case strings.HasSuffix(r.URL.Path, "/chat/completions"):
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			if asString(body["model"]) == "doubao-seed-test" {
				sawVolcChatFallback = true
			}
			msgs := asAnySlice(body["messages"])
			userMsg := ""
			if len(msgs) > 1 {
				userMsg = asString(asMap(msgs[1])["content"])
			}
			if strings.Contains(userMsg, "扩写") {
				_ = json.NewEncoder(w).Encode(map[string]any{
					"choices": []map[string]any{{
						"message": map[string]any{
							"content": `{"summary_zh":"林渊 · 银发剑士","prompt_zh":"银发琥珀瞳少女剑士","prompt_en":"silver-haired anime swordswoman, amber eyes","view_prompts":{"front":"front full body","side":"side profile"},"safety_note":""}`,
						},
					}},
				})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"choices": []map[string]any{{
					"message": map[string]any{
						"content": `{"chips":["银发高马尾剑士少女，琥珀金瞳，黑金学院风战衣","墨黑长发玉冠古风剑修，青白广袖仙袍"]}`,
					},
				}},
			})
		case strings.HasSuffix(r.URL.Path, "/images/generations"):
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			n := 1
			if nv, ok := asInt(body["n"]); ok && nv > 0 {
				n = nv
				sawOpenAIGenCount = nv
			}
			data := make([]map[string]any, 0, n)
			for i := 0; i < n; i++ {
				data = append(data, map[string]any{"b64_json": blueB64})
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"data": data})
		case strings.HasSuffix(r.URL.Path, "/images/edits"):
			if err := r.ParseMultipartForm(16 << 20); err == nil {
				if _, _, err := r.FormFile("mask"); err == nil {
					sawOpenAIMask = true
				}
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": blueB64}},
			})
		default:
			http.NotFound(w, r)
		}
	}))
	defer mockSrv.Close()

	vault := NewColabOneMemoryVault()
	// Configure ONLY Volcengine first to verify auto-fallback for ai.prompts.generate!
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		aiprovider.ColabOneProviderVolcengine: map[string]any{
			"api_key":     "ark-test-key",
			"base_url":    mockSrv.URL + "/v1",
			"text_model":  "doubao-seed-test",
			"image_model": "doubao-seedream-test",
		},
	}); err != nil {
		t.Fatalf("vault.Set failed: %v", err)
	}
	ctrl := &ColabOneController{
		directory: t.TempDir(),
		vault:     vault,
		data:      map[string]any{"runtime": map[string]any{}},
	}
	ctx := context.Background()

	// 1. Auto-fallback ai.prompts.generate to Volcengine Ark when OpenAI is unconfigured.
	chipsRes, err := ctrl.handleAIPromptsGenerate(ctx, map[string]any{
		"provider_id": "auto",
		"mode":        "chips",
		"domain":      "anime_character",
		"style":       "jp_cel",
		"count":       2,
	})
	if err != nil {
		t.Fatalf("ai.prompts.generate chips via Volcengine fallback failed: %v", err)
	}
	if !sawVolcChatFallback || len(chipsRes.(map[string]any)["chips"].([]string)) != 2 {
		t.Fatalf("expected Volcengine fallback with 2 anime chips, saw=%v res=%#v", sawVolcChatFallback, chipsRes)
	}

	expRes, err := ctrl.handleAIPromptsGenerate(ctx, map[string]any{
		"provider_id": "auto",
		"mode":        "expand",
		"domain":      "anime_character",
		"style":       "jp_cel",
		"user_input":  "银发少女剑士",
	})
	if err != nil {
		t.Fatalf("ai.prompts.generate expand failed: %v", err)
	}
	expMap := expRes.(map[string]any)
	if asString(expMap["prompt_zh"]) != "银发琥珀瞳少女剑士" || asString(expMap["prompt_en"]) != "silver-haired anime swordswoman, amber eyes" {
		t.Fatalf("expected distinct anime prompt_zh & prompt_en, got %#v", expMap)
	}

	// 2. Step 1 Hero candidates via Volcengine Seedream (zero GPU!).
	volcHero, err := ctrl.handleAnimeCastGenerateViews(ctx, map[string]any{
		"step":         "hero",
		"engine":       "api_volcengine",
		"category":     "character",
		"anime_style":  "cn_cinematic",
		"aspect_ratio": "3:4",
		"prompt":       "白衣剑修",
		"count":        2,
	})
	if err != nil {
		t.Fatalf("Volcengine anime hero generation failed: %v", err)
	}
	if len(volcHero.(map[string]any)["views"].([]map[string]any)) != 2 {
		t.Fatalf("expected 2 Volcengine hero views, got %#v", volcHero)
	}

	// 3. Seedream masked local edit MUST keep unbrushed corner pixel exact red and turn center blue!
	volcEdit, err := ctrl.handleAnimeKeyframeEdit(ctx, map[string]any{
		"engine":       "api_volcengine",
		"source_image": redDataURL,
		"mask_image":   maskDataURL,
		"instruction":  "把中间区域改成蓝色发光徽章",
		"anime_style":  "jp_cel",
	})
	if err != nil {
		t.Fatalf("Volcengine masked edit failed: %v", err)
	}
	editMap := volcEdit.(map[string]any)
	if !asBool(editMap["masked_composite"]) {
		t.Fatalf("expected masked_composite=true for Seedream brush edit")
	}
	blendedBytes, _, err := decodeBase64ImageInput(asString(editMap["data_url"]))
	if err != nil {
		t.Fatalf("decode blended edit output failed: %v", err)
	}
	blendedImg, _, err := image.Decode(bytes.NewReader(blendedBytes))
	if err != nil {
		t.Fatalf("image.Decode blended failed: %v", err)
	}
	cr, _, cb, _ := blendedImg.At(2, 2).RGBA()
	mr, _, mb, _ := blendedImg.At(32, 32).RGBA()
	if (cr >> 8) < 200 || (cb >> 8) > 60 {
		t.Fatalf("unmasked corner must stay red (source), got r=%d b=%d", cr>>8, cb>>8)
	}
	if (mb >> 8) < 200 || (mr >> 8) > 60 {
		t.Fatalf("brushed center must turn blue (edited), got r=%d b=%d", mr>>8, mb>>8)
	}

	// 4. Add OpenAI provider & verify Hero + Multi-View + Native Mask Edit.
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		aiprovider.ColabOneProviderOpenAI: map[string]any{
			"api_key":     "sk-test-openai",
			"base_url":    mockSrv.URL + "/v1",
			"text_model":  "gpt-4o-mini",
			"image_model": "gpt-image-2",
		},
	}); err != nil {
		t.Fatalf("vault.Set openai failed: %v", err)
	}

	oaiHero, err := ctrl.handleAnimeCastGenerateViews(ctx, map[string]any{
		"step":        "hero",
		"engine":      "api_openai",
		"category":    "character",
		"anime_style": "jp_cel",
		"prompt":      "银发少女",
		"count":       3,
	})
	if err != nil || sawOpenAIGenCount != 3 || len(oaiHero.(map[string]any)["views"].([]map[string]any)) != 3 {
		t.Fatalf("OpenAI hero generation failed: err=%v count=%d res=%#v", err, sawOpenAIGenCount, oaiHero)
	}

	oaiViews, err := ctrl.handleAnimeCastGenerateViews(ctx, map[string]any{
		"step":             "views",
		"engine":           "api_openai",
		"category":         "character",
		"anime_style":      "jp_cel",
		"prompt":           "银发少女",
		"roles":            []any{"side", "back"},
		"reference_images": []any{redDataURL},
	})
	if err != nil || len(oaiViews.(map[string]any)["views"].([]map[string]any)) != 2 {
		t.Fatalf("OpenAI multi-view generation failed: err=%v res=%#v", err, oaiViews)
	}

	oaiEdit, err := ctrl.handleAnimeKeyframeEdit(ctx, map[string]any{
		"engine":       "api_openai",
		"source_image": redDataURL,
		"mask_image":   maskDataURL,
		"instruction":  "给中间加上星光特效",
		"anime_style":  "jp_cel",
	})
	if err != nil || !sawOpenAIMask || asString(oaiEdit.(map[string]any)["data_url"]) == "" {
		t.Fatalf("OpenAI native mask edit failed: err=%v sawMask=%v res=%#v", err, sawOpenAIMask, oaiEdit)
	}
}

func TestAnimeReviewRegressionsSizingEngineNormalizationAndEditAspectRatio(t *testing.T) {
	// 1. Seedream 4.5/5.x requires >= 3,686,400 pixels (2K floor) across all aspect ratios.
	for _, ar := range []string{"16:9", "9:16", "1:1", "3:4"} {
		w, h := animeDimensionsForEngine("api_volcengine", ar)
		if w*h < 3_686_400 {
			t.Fatalf("api_volcengine %s returned %dx%d (%d px), below 3,686,400 Seedream 2K floor", ar, w, h, w*h)
		}
	}
	if w, h := animeDimensionsForEngine("api_volcengine", "16:9"); w != 2560 || h != 1440 {
		t.Fatalf("expected api_volcengine 16:9 to be 2560x1440, got %dx%d", w, h)
	}

	// 2. Non-canonical external API aliases MUST NOT resolve to external API engines
	// (prevents share-gate vs controller parser-differential bypass).
	for _, raw := range []string{"seedream", "volcengine", "gpt_image", "openai"} {
		if eng := normalizeAnimeImageEngine(raw); isAnimeExternalAPIEngine(eng) {
			t.Fatalf("non-canonical engine %q must not resolve to external API engine (got %q)", raw, eng)
		}
	}
	if !isAnimeExternalAPIEngine(normalizeAnimeImageEngine("api_volcengine")) ||
		!isAnimeExternalAPIEngine(normalizeAnimeImageEngine("api_openai")) {
		t.Fatal("canonical api_volcengine and api_openai must resolve as external API engines")
	}

	// 3. handleAnimeKeyframeEdit derives canonical aspect ratio from actual decoded source image
	// dimensions (128x64 -> 16:9 -> 2560x1440) even if caller passes a mismatched aspect_ratio.
	wideImg := image.NewRGBA(image.Rect(0, 0, 128, 64))
	for y := 0; y < 64; y++ {
		for x := 0; x < 128; x++ {
			wideImg.SetRGBA(x, y, color.RGBA{R: 200, G: 80, B: 80, A: 255})
		}
	}
	var wideBuf bytes.Buffer
	if err := png.Encode(&wideBuf, wideImg); err != nil {
		t.Fatalf("encode wide test png failed: %v", err)
	}
	wideB64 := base64.StdEncoding.EncodeToString(wideBuf.Bytes())
	wideDataURL := "data:image/png;base64," + wideB64

	var capturedSize string
	mockSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		capturedSize = asString(body["size"])
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"data": []map[string]any{{"b64_json": wideB64}},
		})
	}))
	defer mockSrv.Close()

	vault := NewColabOneMemoryVault()
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		aiprovider.ColabOneProviderVolcengine: map[string]any{
			"api_key":     "ark-test-aspect",
			"base_url":    mockSrv.URL + "/api/v3",
			"image_model": "doubao-seedream-5-0-260128",
		},
	}); err != nil {
		t.Fatalf("vault.Set failed: %v", err)
	}
	ctrl := &ColabOneController{
		directory: t.TempDir(),
		vault:     vault,
		data:      map[string]any{"runtime": map[string]any{}},
	}
	if _, err := ctrl.handleAnimeKeyframeEdit(context.Background(), map[string]any{
		"engine":       "api_volcengine",
		"source_image": wideDataURL,
		"aspect_ratio": "3:4", // deliberately mismatched against 128x64 source
		"instruction":  "微调天空云彩光效",
		"anime_style":  "jp_cel",
	}); err != nil {
		t.Fatalf("handleAnimeKeyframeEdit failed: %v", err)
	}
	if capturedSize != "2560x1440" {
		t.Fatalf("expected 16:9 size 2560x1440 derived from 128x64 source image, got %q", capturedSize)
	}
}

func TestAnimeAudioMagicOrphanPruningAndDirectorLoopbackHostKey(t *testing.T) {
	ctx := context.Background()
	dir := t.TempDir()
	ctrl := &ColabOneController{directory: dir}

	// 1) Spoofed data:audio/wav carrying non-audio bytes must be rejected (no declaredMIME fallback).
	spoofedAudio := "data:audio/wav;base64," + base64.StdEncoding.EncodeToString([]byte("<html>not real audio</html>"))
	if _, _, _, err := decodeBase64AudioInput(spoofedAudio); err == nil {
		t.Fatal("expected spoofed audio data URL without valid audio magic header to be rejected")
	}

	// 2) Project save enforces <= 64 assets per save and prunes unreferenced orphan files.
	tooManyAssets := make([]any, 65)
	for i := range tooManyAssets {
		tooManyAssets[i] = map[string]any{"filename": "shot.png", "data_url": makeTinyTestPNGDataURL()}
	}
	if _, err := ctrl.handleAnimeProjectsSave(ctx, map[string]any{
		"project": map[string]any{"id": "ep_cap_test", "title": "上限测试"},
		"assets":  tooManyAssets,
	}); err == nil {
		t.Fatal("expected >64 project assets to be rejected")
	}

	if _, err := ctrl.handleAnimeProjectsSave(ctx, map[string]any{
		"project": map[string]any{
			"id":    "ep_prune_test",
			"title": "清理测试",
			"shots": []any{map[string]any{"shot_id": "s1", "start_keyframe": "project_asset:keep_kf.png"}},
		},
		"assets": []any{
			map[string]any{"filename": "keep_kf.png", "data_url": makeTinyTestPNGDataURL()},
			map[string]any{"filename": "drop_kf.png", "data_url": makeTinyTestPNGDataURL()},
		},
	}); err != nil {
		t.Fatalf("initial project save failed: %v", err)
	}
	// Second save references only keep_kf.png; drop_kf.png should be pruned after persist.
	if _, err := ctrl.handleAnimeProjectsSave(ctx, map[string]any{
		"project": map[string]any{
			"id":    "ep_prune_test",
			"title": "清理测试 v2",
			"shots": []any{map[string]any{"shot_id": "s1", "start_keyframe": "project_asset:keep_kf.png"}},
		},
	}); err != nil {
		t.Fatalf("second project save failed: %v", err)
	}
	if _, err := ctrl.handleAnimeProjectsAsset(ctx, map[string]any{"id": "ep_prune_test", "filename": "keep_kf.png"}); err != nil {
		t.Fatalf("referenced keep_kf.png must remain: %v", err)
	}
	if _, err := ctrl.handleAnimeProjectsAsset(ctx, map[string]any{"id": "ep_prune_test", "filename": "drop_kf.png"}); err == nil {
		t.Fatal("expected unreferenced drop_kf.png to be pruned on save")
	}

	// 3) AI Director accepts host loopback provider without API key (PromptReady) AND allows
	//    authorized share to use host loopback provider when _forbid_loopback=true.
	directorSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"choices": []map[string]any{{
				"message": map[string]any{
					"content": `{"title":"回环导演测试","scenes":[{"scene_id":"sc1"}],"shots":[{"shot_id":"sh1","shot_type":"action_i2v","duration_seconds":3.0}]}`,
				},
			}},
		})
	}))
	defer directorSrv.Close()

	vault := NewColabOneMemoryVault()
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		aiprovider.ColabOneProviderOpenAI: map[string]any{
			"api_key":    "",
			"base_url":   directorSrv.URL + "/v1",
			"text_model": "gpt-4o-mini",
		},
	}); err != nil {
		t.Fatal(err)
	}
	ctrl.vault = vault
	ctrl.settings = map[string]any{"allow_share_host_ai_keys": true}

	hostRes, err := ctrl.handleAnimeDirectorBreakdown(ctx, map[string]any{
		"story_text": "主角在屋顶拔剑迎击。",
		"provider":   "openai",
	})
	if err != nil || hostRes.(*colabOneAnimeDirectorResult).Provider != aiprovider.ColabOneProviderOpenAI {
		t.Fatalf("expected host loopback provider without API key to succeed, err=%v res=%#v", err, hostRes)
	}

	shareRes, err := ctrl.handleAnimeDirectorBreakdown(ctx, map[string]any{
		"_share_id":            "abcdef012345",
		"_allow_host_api_keys": true,
		"_forbid_loopback":     true,
		"story_text":           "主角在屋顶拔剑迎击。",
		"provider":             "openai",
	})
	if err != nil || shareRes.(*colabOneAnimeDirectorResult).Provider != aiprovider.ColabOneProviderOpenAI {
		t.Fatalf("expected authorized share using host loopback key to succeed, err=%v res=%#v", err, shareRes)
	}
}
