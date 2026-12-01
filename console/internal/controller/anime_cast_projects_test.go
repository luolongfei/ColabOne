package controller

import (
	"context"
	"encoding/base64"
	"encoding/binary"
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
