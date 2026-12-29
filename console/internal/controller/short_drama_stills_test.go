package controller

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"unicode/utf8"
)

func colabOneDramaStillController(t *testing.T, provider, model string, handler http.HandlerFunc) *ColabOneController {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(server.Close)
	vault := NewColabOneMemoryVault()
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{provider: map[string]any{
		"base_url": server.URL + "/v1", "image_model": model, "api_key": "test-only-still-key",
	}}); err != nil {
		t.Fatal(err)
	}
	return &ColabOneController{directory: t.TempDir(), vault: vault}
}

func TestColabOneShortDramaStillGeneration(t *testing.T) {
	pic := dramaReviewImage(t, 91)
	for _, tc := range []struct {
		provider, model, mode, aspect, size, input string
		labels, cues                               []string
	}{
		{"openai", "gpt-image-2", "scene", "16:9", "1792x1024", "{\"scene\":\"雨夜的书房，窗在左侧\"}", nil, []string{"无人场景母版", "出入口", "主光方向", "不提前表现"}},
		{"openai", "gpt-image-2", "composition", "9:16", "1152x2048", "{\"shot\":\"准备递礼盒，尚未接触\",\"revision\":\"保留发型\"}",
			[]string{"场景母版", "甲正面", "甲侧面", "乙正面", "乙侧面", "礼盒", "丙", "丁", "戊", "己"},
			[]string{"动作开始前", "不要重演", "指定尾帧只核对终态", "手工构图", "发型", "接触点", "180 度轴线", "视线高度", "不穿模", "景别", "不照搬定妆姿势"}},
		{"volcengine", "seedream-test", "composition", "16:9", "2560x1440", "{\"shot\":\"近景，桌上的怀表\"}", []string{"场景母版"}, []string{"空镜无人", "道具特写"}},
		{"openai", "gpt-image-2", "landing", "9:16", "1152x2048", `{"shot":"甲右手将礼盒送到乙手中，乙接稳后甲松手","revision":"保持黑短寸"}`,
			[]string{"已审核的起幅", "甲定妆", "乙定妆", "场景母版"},
			[]string{"参考图 1 是已审核的起幅", "最后一个可见瞬间", "不要重演", "不提前表现下一镜", "运镜的终点", "180 度轴线", "头发不变", "道具归属", "左右手", "承托和受力", "接稳后再松手", "递者空手", "不穿模"}},
		{"volcengine", "seedream-test", "landing", "16:9", "2560x1440", `{"shot":"信递到一半被拒收"}`, []string{"用户指定的首帧"}, []string{"动作落幅图", "拒收时仍由原持有人持有", "不能擅自完成"}},
	} {
		t.Run(tc.provider+" "+tc.mode, func(t *testing.T) {
			refs := make([]string, len(tc.labels))
			for i := range refs {
				refs[i] = dramaReviewImage(t, uint8(i+1))
			}
			ctrl := colabOneDramaStillController(t, tc.provider, tc.model, func(w http.ResponseWriter, r *http.Request) {
				if r.Method != "POST" || r.Header.Get("Authorization") != "Bearer test-only-still-key" {
					t.Error("missing provider authentication")
				}
				var prompt string
				if tc.provider == "openai" && len(refs) > 0 {
					if r.URL.Path != "/v1/images/edits" || r.ParseMultipartForm(1<<20) != nil ||
						r.FormValue("size") != tc.size || r.FormValue("model") != tc.model || r.FormValue("quality") != "high" || r.FormValue("n") != "1" {
						t.Error("unexpected edit request")
						return
					}
					prompt = r.FormValue("prompt")
					files := r.MultipartForm.File["image[]"]
					if len(files) != len(refs) {
						t.Errorf("expected all %d references, got %d", len(refs), len(files))
						return
					}
					for i, file := range files {
						f, err := file.Open()
						if err != nil {
							t.Error(err)
							return
						}
						data, err := io.ReadAll(f)
						f.Close()
						if err != nil || "data:image/png;base64,"+base64.StdEncoding.EncodeToString(data) != refs[i] {
							t.Errorf("incorrect reference at index %d", i)
						}
					}
				} else {
					var body map[string]any
					if r.URL.Path != "/v1/images/generations" || json.NewDecoder(r.Body).Decode(&body) != nil ||
						body["model"] != tc.model || body["size"] != tc.size {
						t.Error("unexpected generation request")
						return
					}
					if tc.provider == "openai" && (body["n"] != float64(1) || body["quality"] != "high" || body["image"] != nil) {
						t.Error("expected a single high quality image without references")
					}
					if tc.provider == "volcengine" && (body["watermark"] != false || body["image"] != refs[0]) {
						t.Error("missing scene reference or watermark enabled")
					}
					prompt = asString(body["prompt"])
				}
				for i, label := range tc.labels {
					if !strings.Contains(prompt, fmt.Sprintf("参考图 %d 用于%s\n", i+1, label)) {
						t.Errorf("missing reference binding %d", i+1)
					}
				}
				for _, cue := range append(tc.cues, tc.input, tc.aspect, "禁止字幕", "重绘") {
					if !strings.Contains(prompt, cue) {
						t.Errorf("missing instruction %q", cue)
					}
				}
				if strings.HasPrefix(prompt, colabOneDramaLandingPrompt) != (tc.mode == "landing") ||
					strings.HasPrefix(prompt, colabOneDramaCompositionPrompt) != (tc.mode == "composition") {
					t.Error("opening or landing direction sent to the wrong mode")
				}
				if strings.Contains(prompt, "data:image/") {
					t.Error("embedded photo in text")
				}
				_ = json.NewEncoder(w).Encode(map[string]any{"data": []map[string]string{{"b64_json": strings.Split(pic, ",")[1]}}})
			})
			payload := map[string]any{"mode": tc.mode, "provider": tc.provider, "aspect_ratio": tc.aspect, "input": tc.input}
			if len(refs) > 0 {
				payload["images"], payload["image_roles"] = refs, tc.labels
			}
			got, err := ctrl.handleShortDramaCreate(context.Background(), payload)
			if err != nil || asMap(got)["image"] != pic {
				t.Fatalf("did not receive the generated image, error %v", err)
			}
			payload["_forbid_loopback"] = true
			if _, err := ctrl.handleShortDramaCreate(context.Background(), payload); err == nil {
				t.Fatal("loopback guard bypassed")
			}
		})
	}
}

func TestColabOneShortDramaStillValidation(t *testing.T) {
	pic := dramaReviewImage(t, 2)
	// PNG signature and IHDR are intact but no complete image.
	data, err := base64.StdEncoding.DecodeString(strings.Split(pic, ",")[1])
	if err != nil {
		t.Fatal(err)
	}
	truncated := "data:image/png;base64," + base64.StdEncoding.EncodeToString(data[:33])
	for _, tc := range []struct {
		name          string
		images, roles any
		hint          string
	}{
		{"missing roles", []string{pic}, nil, "用途"},
		{"extra labels", []string{pic}, []string{"场景", "甲"}, "用途"},
		{"wrong type", pic, "场景", "用途"},
		{"blank label", []string{pic}, []string{" "}, "第 1 张"},
		{"two lines", []string{pic}, []string{"场景\n甲"}, "第 1 张"},
		{"damaged middle", []any{pic, nil, pic}, []any{"场景", "甲", "乙"}, "第 2 张"},
		{"invalid first image", []string{"", pic}, []string{"指定首帧", "定妆"}, "第 1 张"},
		{"truncated pixels", []string{truncated}, []string{"甲"}, "损坏"},
		{"wrong mime", []string{strings.Replace(pic, "png", "jpeg", 1)}, []string{"甲"}, "第 1 张"},
		{"too many", make([]string, 11), make([]string, 11), "10 张"},
	} {
		for _, mode := range []string{"composition", "landing"} {
			t.Run(mode+"/"+tc.name, func(t *testing.T) {
				payload := map[string]any{"mode": mode, "aspect_ratio": "9:16", "input": "{\"shot\":\"两位演员\"}", "images": tc.images, "image_roles": tc.roles}
				if _, err := colabOneDramaStillRequest(payload, "openai"); err == nil || !strings.Contains(err.Error(), tc.hint) {
					t.Errorf("invalid request did not identify the problem, got %v", err)
				}
			})
		}
	}
	for _, bad := range []string{"{}", "[]", "not json", "{\"pic\":\"" + pic + "\"}"} {
		if _, err := colabOneDramaStillRequest(map[string]any{"mode": "scene", "aspect_ratio": "9:16", "input": bad}, "openai"); err == nil {
			t.Error("invalid scene brief accepted")
		}
	}
	if _, err := colabOneDramaStillRequest(map[string]any{"mode": "scene", "aspect_ratio": "1:1", "input": "{\"scene\":\"门厅\"}"}, "volcengine"); err == nil {
		t.Error("invalid project aspect ratio accepted")
	}
}

func TestColabOneShortDramaLandingRequiresOpening(t *testing.T) {
	ctrl := colabOneDramaStillController(t, "openai", "gpt-image-2", func(w http.ResponseWriter, r *http.Request) {
		t.Error("landing without an opening reached the image service")
	})
	payload := map[string]any{"mode": "landing", "provider": "openai", "aspect_ratio": "9:16", "input": `{"shot":"空镜，灯光渐暗"}`}
	if got, err := ctrl.handleShortDramaCreate(context.Background(), payload); got != nil || err == nil || !strings.Contains(err.Error(), "首帧") {
		t.Fatalf("missing first frame must fail before generation, got %v", err)
	}
	payload["mode"] = "composition"
	if _, err := colabOneDramaStillRequest(payload, "openai"); err != nil {
		t.Fatalf("opening must still allow a shot without references, got %v", err)
	}
}

func TestColabOneShortDramaStillPromptLimit(t *testing.T) {
	const input = "{\"shot\":\"灯\"}"
	payload := map[string]any{"mode": "composition", "aspect_ratio": "9:16", "input": input, "images": []string{dramaReviewImage(t, 2)}, "image_roles": []string{"场景母版"}}
	first, err := colabOneDramaStillRequest(payload, "volcengine")
	if err != nil {
		t.Fatal(err)
	}
	payload["input"] = strings.Replace(input, "灯", strings.Repeat("灯", 8001-utf8.RuneCountInString(first.Prompt)), 1)
	req, err := colabOneDramaStillRequest(payload, "volcengine")
	if err != nil || utf8.RuneCountInString(req.Prompt) != 8000 || req.Width != 1440 || req.Height != 2560 {
		t.Fatalf("full prompt or dimensions rejected, %v", err)
	}
	payload["image_roles"] = []string{"场景母版图"}
	if _, err := colabOneDramaStillRequest(payload, "volcengine"); err == nil || !strings.Contains(err.Error(), "1 个字符") {
		t.Fatalf("one extra rune in a label would cause silent truncation, got %v", err)
	}
}

func TestColabOneShortDramaStillEditError(t *testing.T) {
	pic := dramaReviewImage(t, 99)
	ctrl := colabOneDramaStillController(t, "openai", "gpt-image-2", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/images/edits" {
			t.Error("lost photo during scene revision")
		}
		w.WriteHeader(http.StatusBadRequest)
		_ = json.NewEncoder(w).Encode(map[string]any{"error": map[string]string{"message": "invalid input " + pic}})
	})
	payload := map[string]any{"mode": "scene", "provider": "openai", "aspect_ratio": "9:16", "input": "{\"revision\":\"只改窗户朝向\"}", "images": []string{pic}, "image_roles": []string{"原场景"}}
	got, err := ctrl.handleShortDramaCreate(context.Background(), payload)
	if got != nil || err == nil || strings.Contains(err.Error(), "data:image/") {
		t.Fatalf("failed edit leaked the reference or returned a result, %v", err)
	}
}

func TestColabOneShortDramaStillBrokenResult(t *testing.T) {
	ctrl := colabOneDramaStillController(t, "openai", "gpt-image-2", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{"data": []map[string]string{{"b64_json": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwC"}}})
	})
	payload := map[string]any{"mode": "composition", "provider": "openai", "aspect_ratio": "16:9", "input": "{\"shot\":\"无人街道\"}"}
	if got, err := ctrl.handleShortDramaCreate(context.Background(), payload); got != nil || err == nil {
		t.Fatal("truncated image accepted for subsequent use")
	}
}

func TestColabOneDramaLegibilityAndReadings(t *testing.T) {
	for _, tc := range []struct {
		prompt string
		terms  []string
	}{
		{colabOneDramaCompositionPrompt, []string{"实体字样", "道具正面", "在背面复制文字"}},
		{colabOneDramaContinuityDirection, []string{"看清原文", "反打时出现另一套字"}},
		{colabOneDramaReviewPrompt, []string{"同一物件字样无故变化", "须回听原声", "无法辨认时不判穿帮"}},
		{colabOneDramaSpeechTiming, []string{"最后一个音节", "不删原文"}},
		{colabOneDramaSpeechDirection, []string{"对应 voices", "不用同音字替换"}},
	} {
		for _, term := range tc.terms {
			if !strings.Contains(tc.prompt, term) {
				t.Errorf("missing direction %q", term)
			}
		}
	}
}

func TestColabOneDramaStageImages(t *testing.T) {
	first, last := dramaReviewImage(t, 42), dramaReviewImage(t, 81)
	cue := `{"opening":"keyframe","endKeyframe":true,"description":"递礼盒"}`
	called := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		called++
		var req struct{ Messages []struct{ Content any } }
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil || len(req.Messages) != 2 {
			t.Error("missing messages")
			return
		}
		system, _ := req.Messages[0].Content.(string)
		parts := asAnySlice(req.Messages[1].Content)
		if !strings.Contains(system, "支撑面") || !strings.Contains(system, "conflict") || len(parts) != 5 ||
			asMap(parts[0])["text"] != cue || asMap(parts[1])["text"] != "本镜指定首帧" ||
			asMap(asMap(parts[2])["image_url"])["url"] != first || asMap(parts[3])["text"] != "本镜指定尾帧" ||
			asMap(asMap(parts[4])["image_url"])["url"] != last {
			t.Error("unexpected stage image roles or order")
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]string{"content": `{"conflict":"物件数量不符"}`}}}})
	}))
	defer srv.Close()
	v := NewColabOneMemoryVault()
	if err := v.Set(aiProvidersVaultKeyForScope(""), map[string]any{"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "test"}}); err != nil {
		t.Fatal(err)
	}
	c := &ColabOneController{vault: v, directory: t.TempDir()}
	for _, slots := range []map[string]any{
		nil, {"last": last}, {"first": first, "composition": last}, {"first": "invalid", "last": last}, {"first": first, "last": last, "actor": first},
		{"first": first, "last": strings.Replace(last, "png", "webp", 1)},
	} {
		_, err := c.handleShortDramaCreate(context.Background(), map[string]any{"mode": "choreography_stills", "provider": "openai", "input": cue, "frames": slots})
		if err == nil || strings.Contains(err.Error(), "data:image/") {
			t.Fatal("unsafe image request")
		}
	}
	got, err := c.handleShortDramaCreate(context.Background(), map[string]any{"mode": "choreography_stills", "provider": "openai", "input": cue, "frames": map[string]any{"last": last, "first": first}})
	if err != nil || asMap(got)["conflict"] != "物件数量不符" || called != 1 {
		t.Fatalf("unexpected vision result %v %v %d", got, err, called)
	}
	refs, err := colabOneDramaStageImages(`{"opening":"previousFrame"}`, map[string]any{"composition": first})
	if err != nil || len(refs) != 1 || !strings.Contains(refs[0].Role, "仅供空间调度") {
		t.Errorf("expected composition only %v", err)
	}
}
