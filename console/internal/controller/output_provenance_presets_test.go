package controller

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/notifier"
)

func TestOutputProvenanceGlobalNumberingSanitizationAndPersistence(t *testing.T) {
	dir := t.TempDir()
	c := &ColabOneController{
		directory: dir,
		data: map[string]any{
			"runtime": map[string]any{
				"gpu": map[string]any{"name": "NVIDIA RTX PRO 6000 Blackwell Server Edition"},
			},
			"workflows": []any{
				map[string]any{"id": "fashion-tryon-h3", "name": "AI 模特换装棚拍"},
			},
		},
	}
	c.loadOutputProvenance()

	// 1. Record submit-time run config containing secrets, inline base64, and valid 3D pose shots.
	poseShots := `[{"id":"shot-1","pose_id":"front","yaw":12,"preview":"data:image/png;base64,AAAA"},{"id":"shot-2","pose_id":"side","yaw":-30}]`
	cfg := c.buildRunConfigFromComfyRun("fashion-tryon-h3", map[string]any{
		"overrides": map[string]any{
			"pipeline.tryon_engine":        "minimax_h3",
			"pipeline.hand_refiner_engine": "colab_flux_fill",
			"pipeline.aspect_preset":       "3:4",
			"pipeline.scene_preset":        "studio_clean",
			"pipeline.steps":               8,
			"pipeline.seed":                int64(777888),
			"pipeline.precision_mode":      "bf16",
			"pipeline.model_photo_roles":   `{"order":["1.image"],"roles":{"1.image":"front"}}`,
			"pipeline.garment_photo_roles": `{"order":["2.image"],"roles":{"2.image":"front"}}`,
			"pipeline.pose_shots":          poseShots,
			"pipeline.api_key":             "sk-secret-do-not-store",
			"pipeline.raw_photo":           "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
			"pipeline.pose_ref_1":          "temp_upload_1.png",
		},
	}, map[string]any{
		"fashion_model_id":   "model-kid-1",
		"fashion_model_name": "小模特莉莉",
	})

	if cfg.Engine != "minimax_h3" || cfg.EngineLabel != "MiniMax-H3" {
		t.Fatalf("unexpected engine config: %+v", cfg)
	}
	if cfg.GPUName != "NVIDIA RTX PRO 6000 Blackwell Server Edition" {
		t.Fatalf("expected GPU name captured from runtime, got %q", cfg.GPUName)
	}
	if cfg.FashionModelID != "model-kid-1" || cfg.FashionModelName != "小模特莉莉" {
		t.Fatalf("expected fashion model metadata preserved, got %+v", cfg)
	}
	if _, leaked := cfg.Params["pipeline.api_key"]; leaked {
		t.Fatalf("secret api_key was not stripped: %+v", cfg.Params)
	}
	if _, leaked := cfg.Params["pipeline.raw_photo"]; leaked {
		t.Fatalf("inline base64 image was not stripped: %+v", cfg.Params)
	}
	if _, leaked := cfg.Params["pipeline.pose_ref_1"]; leaked {
		t.Fatalf("transient upload ref was not stripped: %+v", cfg.Params)
	}
	if _, leaked := cfg.Params["pipeline.model_photo_roles"]; leaked {
		t.Fatalf("transient model_photo_roles was not stripped: %+v", cfg.Params)
	}
	if _, leaked := cfg.Params["pipeline.garment_photo_roles"]; leaked {
		t.Fatalf("transient garment_photo_roles was not stripped: %+v", cfg.Params)
	}
	if cfg.QualityTier != "bf16" {
		t.Fatalf("expected QualityTier=bf16 from pipeline.precision_mode, got %q", cfg.QualityTier)
	}
	dhCfg := c.buildRunConfigFromComfyRun("digital-human-longcat", map[string]any{
		"overrides": map[string]any{
			"pipeline.upscale_mode":        "flashvsr_plus",
			"pipeline.num_inference_steps": 12,
			"pipeline.seed":                int64(99),
		},
	}, nil)
	if dhCfg.VSREngine != "flashvsr_plus" || dhCfg.Steps != 12 || dhCfg.Seed == nil || *dhCfg.Seed != 99 {
		t.Fatalf("unexpected digital-human-longcat provenance extraction: %+v", dhCfg)
	}
	cleanPoseJSON := asString(cfg.Params["pipeline.pose_shots"])
	if !strings.Contains(cleanPoseJSON, `"pose_id":"front"`) || strings.Contains(cleanPoseJSON, "data:image/png") {
		t.Fatalf("pose_shots sanitization failed: %s", cleanPoseJSON)
	}

	c.recordTaskRunProvenance("task-album-1", cfg)

	// 2. Enrich outputs: legacy output (earlier timestamp) gets #1; two shots in task-album-1 share #2!
	outputs := []any{
		map[string]any{
			"id":            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
			"task_id":       "task-album-1",
			"workflow_id":   "fashion-tryon-h3",
			"workflow_name": "AI 模特换装棚拍",
			"created_at":    float64(2000),
		},
		map[string]any{
			"id":            "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
			"task_id":       "task-album-1",
			"workflow_id":   "fashion-tryon-h3",
			"workflow_name": "AI 模特换装棚拍",
			"created_at":    float64(2005),
		},
		map[string]any{
			"id":            "cccccccccccccccccccccccccccccccc",
			"workflow_id":   "custom-legacy",
			"workflow_name": "Legacy Flow",
			"created_at":    float64(1000),
		},
	}

	enriched := c.enrichOutputsWithProvenance(outputs)
	byID := make(map[string]map[string]any)
	for _, raw := range enriched {
		m := asMap(raw)
		byID[asString(m["id"])] = m
	}

	if byID["cccccccccccccccccccccccccccccccc"]["output_seq"] != 1 {
		t.Fatalf("expected chronological legacy output to receive #1, got %#v", byID["cccccccccccccccccccccccccccccccc"]["output_seq"])
	}
	if byID["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["output_seq"] != 2 || byID["bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"]["output_seq"] != 2 {
		t.Fatalf("expected multi-shot album to share #2, got a=%#v b=%#v",
			byID["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["output_seq"],
			byID["bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"]["output_seq"],
		)
	}
	if byID["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["engine"] != "minimax_h3" ||
		byID["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["hand_refiner"] != "colab_flux_fill" ||
		byID["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"]["fashion_model_name"] != "小模特莉莉" {
		t.Fatalf("expected enriched provenance fields on album shot, got %#v", byID["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"])
	}

	// 3. Hand refiner update propagates cleanly.
	c.updateTaskHandRefinerProvenance("task-album-1", "", "api_openai")
	enrichedAfterRefine := c.enrichOutputsWithProvenance([]any{
		map[string]any{"id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "task_id": "task-album-1", "created_at": float64(2000)},
	})
	if asMap(enrichedAfterRefine[0])["hand_refiner"] != "api_openai" {
		t.Fatalf("expected updated hand_refiner api_openai, got %#v", enrichedAfterRefine[0])
	}

	// 4. Reload from disk: existing outputs retain exact seq numbers, and new output gets #3!
	c2 := &ColabOneController{directory: dir}
	c2.loadOutputProvenance()
	reloaded := c2.enrichOutputsWithProvenance([]any{
		map[string]any{"id": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "task_id": "task-album-1", "created_at": float64(2000)},
		map[string]any{"id": "dddddddddddddddddddddddddddddddd", "task_id": "task-new-2", "created_at": float64(3000)},
	})
	if asMap(reloaded[0])["output_seq"] != 2 {
		t.Fatalf("expected persisted album seq #2 after reload, got %#v", asMap(reloaded[0])["output_seq"])
	}
	if asMap(reloaded[1])["output_seq"] != 3 {
		t.Fatalf("expected next monotonic seq #3 after reload, got %#v", asMap(reloaded[1])["output_seq"])
	}
}

func TestWorkflowPresetsHostAndShareIsolationAndCleanup(t *testing.T) {
	ctx := context.Background()
	ctrl, _, _ := newLiveStudioTestController(t, nil)

	// 1. Host saves a preset containing a sensitive key (must be stripped).
	hostSave, err := ctrl.Command(ctx, "workflow.presets.save", map[string]any{
		"name":          "棚拍常用配置",
		"note":          "MiniMax + FLUX修手",
		"workflow_id":   "fashion-tryon-h3",
		"workflow_name": "AI 模特换装棚拍",
		"config": map[string]any{
			"workflow_id":        "fashion-tryon-h3",
			"engine":             "minimax_h3",
			"hand_refiner":       "colab_flux_fill",
			"fashion_model_id":   "mdl-host-1",
			"fashion_model_name": "宿主模特",
			"params": map[string]any{
				"pipeline.tryon_engine": "minimax_h3",
				"pipeline.api_key":      "sk-host-secret-must-strip",
			},
		},
	})
	if err != nil {
		t.Fatalf("host workflow.presets.save failed: %v", err)
	}
	hostPreset, ok := asMap(hostSave)["preset"].(ColabOneWorkflowPreset)
	if !ok || hostPreset.ID == "" {
		t.Fatalf("missing saved host preset ID: %#v", hostSave)
	}
	hostPresetID := hostPreset.ID
	rawHostBytes, _ := json.Marshal(hostSave)
	if strings.Contains(string(rawHostBytes), "sk-host-secret-must-strip") {
		t.Fatalf("preset leaked secret api_key: %s", string(rawHostBytes))
	}

	// 2. Guest shareA MUST NOT see host presets.
	listA, err := ctrl.Command(ctx, "workflow.presets.list", map[string]any{
		"_share_id":   testShareIDA,
		"workflow_id": "fashion-tryon-h3",
	})
	if err != nil {
		t.Fatalf("shareA list failed: %v", err)
	}
	if len(asAnySlice(asMap(listA)["presets"])) != 0 {
		t.Fatalf("shareA leaked host presets: %#v", listA)
	}

	// 3. Reject invalid _share_id (path traversal guard).
	if _, err := ctrl.Command(ctx, "workflow.presets.list", map[string]any{"_share_id": "../bad"}); err == nil {
		t.Fatal("expected invalid _share_id rejected")
	}

	// 4. Save distinct presets in shareA and shareB.
	saveA, err := ctrl.Command(ctx, "workflow.presets.save", map[string]any{
		"_share_id":   testShareIDA,
		"name":        "Guest A Template",
		"workflow_id": "fashion-tryon-h3",
		"config": map[string]any{
			"workflow_id": "fashion-tryon-h3",
			"engine":      "flux2_dev",
		},
	})
	if err != nil {
		t.Fatalf("shareA save failed: %v", err)
	}
	presetA, ok := asMap(saveA)["preset"].(ColabOneWorkflowPreset)
	if !ok || presetA.ID == "" {
		t.Fatalf("missing saved shareA preset: %#v", saveA)
	}
	presetAID := presetA.ID

	if _, err := ctrl.Command(ctx, "workflow.presets.save", map[string]any{
		"_share_id":   testShareIDB,
		"name":        "Guest B Template",
		"workflow_id": "fashion-tryon-h3",
		"config": map[string]any{
			"workflow_id": "fashion-tryon-h3",
			"engine":      "qwen_edit_2511",
		},
	}); err != nil {
		t.Fatalf("shareB save failed: %v", err)
	}

	// ShareB MUST NOT see ShareA's preset and cannot delete ShareA's preset.
	listB, err := ctrl.Command(ctx, "workflow.presets.list", map[string]any{"_share_id": testShareIDB})
	if err != nil {
		t.Fatalf("shareB list failed: %v", err)
	}
	bPresets := asAnySlice(asMap(listB)["presets"])
	if len(bPresets) != 1 {
		t.Fatalf("unexpected shareB presets count: %#v", listB)
	}
	bFirst, ok := bPresets[0].(ColabOneWorkflowPreset)
	if !ok || bFirst.Name != "Guest B Template" {
		t.Fatalf("unexpected shareB first preset: %#v", bPresets[0])
	}
	if _, err := ctrl.Command(ctx, "workflow.presets.delete", map[string]any{
		"_share_id": testShareIDB,
		"id":        presetAID,
	}); err == nil {
		t.Fatal("shareB must not delete shareA preset")
	}

	// 5. share.cleanup removes shareA presets file without touching host or shareB presets.
	if _, err := ctrl.Command(ctx, "share.cleanup", map[string]any{"_share_id": testShareIDA}); err != nil {
		t.Fatalf("share.cleanup failed: %v", err)
	}
	pathA := filepath.Join(ctrl.directory, colabOneShareWorkflowPresetsDirName, testShareIDA+".json")
	if _, err := os.Stat(pathA); !os.IsNotExist(err) {
		t.Fatalf("share.cleanup did not delete shareA presets file: %v", err)
	}
	hostListAfter, err := ctrl.Command(ctx, "workflow.presets.list", map[string]any{})
	if err != nil || len(asAnySlice(asMap(hostListAfter)["presets"])) != 1 {
		t.Fatalf("share.cleanup affected host presets: %#v err=%v", hostListAfter, err)
	}

	// 6. Host can delete its own preset cleanly.
	if _, err := ctrl.Command(ctx, "workflow.presets.delete", map[string]any{"id": hostPresetID}); err != nil {
		t.Fatalf("host delete preset failed: %v", err)
	}
	hostListEmpty, err := ctrl.Command(ctx, "workflow.presets.list", map[string]any{})
	if err != nil || len(asAnySlice(asMap(hostListEmpty)["presets"])) != 0 {
		t.Fatalf("expected 0 host presets after delete, got %#v err=%v", hostListEmpty, err)
	}
}

func TestOutputProvenancePruneKeepsInFlightAndDriveCloneDeepCopiesRunConfig(t *testing.T) {
	c := &ColabOneController{
		directory: t.TempDir(),
	}
	c.loadOutputProvenance()

	c.provenanceMu.Lock()
	// Populate more than colabOneOutputProvenanceMaxGroups completed (seq > 0) entries PLUS a brand-new in-flight (seq == 0) task.
	for i := 1; i <= colabOneOutputProvenanceMaxGroups+25; i++ {
		key := fmt.Sprintf("task:old-%04d", i)
		c.provenanceStore.ByGroup[key] = &colabOneProvenanceRecord{
			Seq:       i,
			CreatedAt: float64(1000 + i),
		}
	}
	c.provenanceStore.ByGroup["task:inflight-now"] = &colabOneProvenanceRecord{
		Seq:       0,
		CreatedAt: 999999,
		Config: ColabOneOutputRunConfig{
			SchemaVersion: 1,
			WorkflowID:    "fashion-tryon-h3",
			Engine:        "minimax_h3",
		},
	}
	c.pruneOutputProvenanceLocked()
	_, keptInFlight := c.provenanceStore.ByGroup["task:inflight-now"]
	_, droppedOldest := c.provenanceStore.ByGroup["task:old-0001"]
	_, keptNewest := c.provenanceStore.ByGroup[fmt.Sprintf("task:old-%04d", colabOneOutputProvenanceMaxGroups+25)]
	c.provenanceMu.Unlock()

	if !keptInFlight {
		t.Fatal("pruneOutputProvenanceLocked evicted an in-flight seq==0 task record")
	}
	if droppedOldest {
		t.Fatal("expected oldest completed seq=1 record to be evicted during prune")
	}
	if !keptNewest {
		t.Fatal("expected newest completed record to be preserved during prune")
	}

	// Verify ColabOneDriveOutputRecord.clone deep-copies RunConfig (no shared map/pointer aliasing).
	orig := &ColabOneDriveOutputRecord{
		ID: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
		RunConfig: map[string]any{
			"engine": "minimax_h3",
			"params": map[string]any{"pipeline.steps": 8},
		},
	}
	cloned := orig.clone()
	cloned.RunConfig["engine"] = "mutated"
	asMap(cloned.RunConfig["params"])["pipeline.steps"] = 99
	if orig.RunConfig["engine"] != "minimax_h3" || asMap(orig.RunConfig["params"])["pipeline.steps"] != 8 {
		t.Fatalf("ColabOneDriveOutputRecord.clone() shared mutable RunConfig with original: %#v", orig.RunConfig)
	}
}

func TestExternalShareOutputNotificationPrefix(t *testing.T) {
	// 1. Direct helper test for zh-CN & en-US locales and idempotency.
	evZH := notifier.ColabOneNotificationEvent{
		Kind:   notifier.EventOutputReady,
		Title:  "AI 模特换装棚拍 已生成完成",
		Locale: "zh-CN",
	}
	applyExternalShareOutputPrefix(&evZH, "客户联调 A")
	if evZH.Title != "【外部】AI 模特换装棚拍 已生成完成" {
		t.Fatalf("zh-CN external prefix mismatch: %q", evZH.Title)
	}
	// Calling twice must NOT double-prefix or duplicate the field.
	applyExternalShareOutputPrefix(&evZH, "客户联调 A")
	if evZH.Title != "【外部】AI 模特换装棚拍 已生成完成" || len(evZH.Fields) != 1 || evZH.Fields[0].Value != "客户联调 A" {
		t.Fatalf("expected idempotent zh-CN prefix & single share field, got title=%q fields=%+v", evZH.Title, evZH.Fields)
	}

	evEN := notifier.ColabOneNotificationEvent{
		Kind:   notifier.EventOutputReady,
		Title:  "Fashion Try-On Output Ready",
		Locale: "en-US",
	}
	applyExternalShareOutputPrefix(&evEN, "Partner Demo")
	if evEN.Title != "[External] Fashion Try-On Output Ready" {
		t.Fatalf("en-US external prefix mismatch: %q", evEN.Title)
	}

	// 2. End-to-end controller emitPendingNotifications test:
	//    - Host task: NO 【外部】 prefix
	//    - Shared task recorded via recordShareTaskOrigin: gets 【外部】 prefix
	//    - Shared output resolved via SetShareTaskLookupHook fallback: gets 【外部】 prefix
	ctrl, _, _ := newLiveStudioTestController(t, nil)
	var mu sync.Mutex
	var captured []notifier.ColabOneSystemNotificationRequest
	ctrl.SetSystemNotificationHooks(ColabOneSystemNotificationHooks{
		Supported:       func() bool { return true },
		IsWindowFocused: func() bool { return false },
		Send: func(ctx context.Context, req notifier.ColabOneSystemNotificationRequest) error {
			mu.Lock()
			captured = append(captured, req)
			mu.Unlock()
			return nil
		},
	})
	ctrl.mu.Lock()
	ctrl.settings["locale"] = "zh-CN"
	ctrl.settings["notifications"] = map[string]any{
		"desktop_enabled":   true,
		"notify_tasks":      true,
		"focus_suppression": false,
		"cooldown_seconds":  0,
	}
	ctrl.mu.Unlock()

	ctrl.recordShareTaskOrigin("task-ext-1", "wfshare_1", "华南外拍组")
	ctrl.SetShareTaskLookupHook(func(taskID string, outputIDs []string) (string, string, bool) {
		for _, oid := range outputIDs {
			if oid == "out-ext-hook-2" {
				return "wfshare_2", "海外代工厂", true
			}
		}
		return "", "", false
	})

	ctrl.emitPendingNotifications([]pendingControllerNotification{
		{
			taskID: "task-host-0",
			event: notifier.ColabOneNotificationEvent{
				ID:        "n-host",
				Kind:      notifier.EventOutputReady,
				Category:  notifier.CategoryTask,
				Severity:  notifier.SeveritySuccess,
				DedupeKey: "output:host-0",
				Title:     "本地任务生成完成",
				Locale:    "zh-CN",
			},
		},
		{
			taskID:          "task-ext-1",
			isExternalShare: true,
			shareLabel:      "华南外拍组",
			event: notifier.ColabOneNotificationEvent{
				ID:        "n-ext-1",
				Kind:      notifier.EventOutputReady,
				Category:  notifier.CategoryTask,
				Severity:  notifier.SeveritySuccess,
				DedupeKey: "output:ext-1",
				Title:     "AI 模特换装棚拍 已生成完成",
				Locale:    "zh-CN",
			},
		},
		{
			taskID:    "task-ext-2",
			outputIDs: []string{"out-ext-hook-2"},
			event: notifier.ColabOneNotificationEvent{
				ID:        "n-ext-2",
				Kind:      notifier.EventOutputReady,
				Category:  notifier.CategoryTask,
				Severity:  notifier.SeveritySuccess,
				DedupeKey: "output:ext-2",
				Title:     "口播数字人 已生成完成",
				Locale:    "zh-CN",
			},
		},
	})

	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		mu.Lock()
		n := len(captured)
		mu.Unlock()
		if n >= 3 {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	mu.Lock()
	got := append([]notifier.ColabOneSystemNotificationRequest(nil), captured...)
	mu.Unlock()
	if len(got) != 3 {
		t.Fatalf("expected 3 desktop notifications emitted, got %d: %+v", len(got), got)
	}
	titles := make(map[string]bool)
	for _, r := range got {
		titles[r.Title] = true
	}
	if !titles["本地任务生成完成"] {
		t.Fatalf("host task notification should not have external prefix: %+v", got)
	}
	if !titles["【外部】AI 模特换装棚拍 已生成完成"] {
		t.Fatalf("expected 【外部】 prefix on recorded shared workflow notification: %+v", got)
	}
	if !titles["【外部】口播数字人 已生成完成"] {
		t.Fatalf("expected 【外部】 prefix via lookup hook fallback on shared workflow notification: %+v", got)
	}
}

func TestOutputProvenanceRuneSafeTruncationEpisodeJSONAndLinkCap(t *testing.T) {
	// 1) Multibyte UTF-8 strings exceeding colabOneRunConfigMaxParamStrRunes must stay valid UTF-8.
	longZh := strings.Repeat("画", colabOneRunConfigMaxParamStrRunes+50)
	sanitized := sanitizeRunConfigValue(longZh, 0)
	sanStr, ok := sanitized.(string)
	if !ok || !utf8.ValidString(sanStr) || utf8.RuneCountInString(sanStr) != colabOneRunConfigMaxParamStrRunes {
		t.Fatalf("expected valid UTF-8 truncated to %d runes, valid=%v runes=%d",
			colabOneRunConfigMaxParamStrRunes, utf8.ValidString(sanStr), utf8.RuneCountInString(sanStr))
	}

	// 2) pipeline.episode_json > 64k chars but <= 200k runes preserves valid JSON (not sliced mid-doc),
	//    strips h3_confirmed, and skips oversized > 200k rune documents instead of truncating invalid JSON.
	bigText := strings.Repeat("镜", 70000)
	epJSON := `{"title":"第一集","h3_confirmed":true,"script":"` + bigText + `"}`
	params := sanitizeRunConfigParams(map[string]any{"pipeline.episode_json": epJSON})
	gotEp, hasEp := params["pipeline.episode_json"].(string)
	if !hasEp || !json.Valid([]byte(gotEp)) || strings.Contains(gotEp, "h3_confirmed") {
		t.Fatalf("expected valid cleaned episode_json without h3_confirmed, has=%v valid=%v", hasEp, json.Valid([]byte(gotEp)))
	}
	hugeEp := `{"title":"超大","script":"` + strings.Repeat("镜", colabOneRunConfigMaxEpisodeJSONRunes+10) + `"}`
	paramsHuge := sanitizeRunConfigParams(map[string]any{"pipeline.episode_json": hugeEp})
	if _, exists := paramsHuge["pipeline.episode_json"]; exists {
		t.Fatal("expected oversized episode_json (>200k runes) to be skipped instead of stored as broken JSON")
	}

	// 3) pruneOutputProvenanceLocked strictly enforces colabOneOutputProvenanceMaxLinks even when
	//    len(ByGroup) <= colabOneOutputProvenanceMaxGroups.
	c := &ColabOneController{directory: t.TempDir()}
	c.loadOutputProvenance()
	c.provenanceMu.Lock()
	for g := 1; g <= 900; g++ {
		gkey := fmt.Sprintf("task:g-%04d", g)
		c.provenanceStore.ByGroup[gkey] = &colabOneProvenanceRecord{Seq: g, CreatedAt: float64(g)}
		for k := 0; k < 10; k++ {
			oid := fmt.Sprintf("%024x%08x", g, k)
			c.provenanceStore.ByOutput[oid] = gkey
		}
	}
	// 900 groups <= 2000, but 9000 links > 8000!
	c.pruneOutputProvenanceLocked()
	gotLinks := len(c.provenanceStore.ByOutput)
	_, oldestStillExists := c.provenanceStore.ByGroup["task:g-0001"]
	_, newestStillExists := c.provenanceStore.ByGroup["task:g-0900"]
	c.provenanceMu.Unlock()
	if gotLinks > colabOneOutputProvenanceMaxLinks {
		t.Fatalf("expected ByOutput pruned to <= %d, got %d", colabOneOutputProvenanceMaxLinks, gotLinks)
	}
	if oldestStillExists || !newestStillExists {
		t.Fatalf("expected oldest group evicted and newest kept, oldest=%v newest=%v", oldestStillExists, newestStillExists)
	}
}
