package controller

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func checkColabOneDramaPostProductionPrompt(t *testing.T, system string) {
	t.Helper()
	for _, cue := range []string{`"music"`, `"intensity"`, `"brief"`, "沉郁", "silence", "同一乐段跨镜", "自动压低音乐", "不写入 direction"} {
		if !strings.Contains(system, cue) {
			t.Errorf("missing score instruction %q", cue)
		}
	}
	for _, cue := range []string{"narration", "inner", "角色的内心独白", "不要求口型", "所有人声由 H3 随画面生成", "不让镜内演员跟读", "上屏字幕硬性约束", "时间字幕卡", "句中保留必要的逗号", "行首行尾不留标点", "不得出现句号", "保留剧本原文和 lines 中台词的原始标点", "不让视频模型在画面中生成字幕"} {
		if !strings.Contains(system, cue) {
			t.Errorf("missing subtitle instruction %q", cue)
		}
	}
	if strings.Contains(system, "不要添加配乐") || strings.Contains(system, "不要配乐") {
		t.Error("score direction contradicted by blanket music prohibition")
	}
}

func TestColabOneShortDramaDirector(t *testing.T) {
	input := `{"story":"雨后重逢","cast":[{"name":"林安","id":"a","personality":"冷静克制"}]}`
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Model    string
			Messages []struct{ Role, Content string }
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			t.Error(err)
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		if r.URL.Path != "/v1/chat/completions" || req.Model != "local-model" || len(req.Messages) != 2 ||
			!strings.Contains(req.Messages[0].Content, "场记") || !strings.Contains(req.Messages[0].Content, "每句只说一次") ||
			!strings.Contains(req.Messages[0].Content, `"direction"`) || !strings.Contains(req.Messages[0].Content, "对白原文或翻译") ||
			!strings.Contains(req.Messages[0].Content, "5 至 15 秒") || !strings.Contains(req.Messages[0].Content, "画面里没有台词的角色") ||
			!strings.Contains(req.Messages[0].Content, "全剧编号固定") || !strings.Contains(req.Messages[0].Content, "人物走位") ||
			!strings.Contains(req.Messages[0].Content, `"pace":"自动"`) || !strings.Contains(req.Messages[0].Content, "setup.propContinuity") ||
			!strings.Contains(req.Messages[0].Content, "施动者、受动者") || !strings.Contains(req.Messages[0].Content, "不等台词说完") ||
			!strings.Contains(req.Messages[0].Content, "setup.blockingBeat") || !strings.Contains(req.Messages[0].Content, "只有台词命令不代表已经执行动作") ||
			!strings.Contains(req.Messages[0].Content, "180 度轴线") || !strings.Contains(req.Messages[0].Content, "lens 写焦距") ||
			!strings.Contains(req.Messages[0].Content, "wish、history、current、locked") || !strings.Contains(req.Messages[0].Content, `"unchanged":true`) ||
			!strings.Contains(req.Messages[0].Content, `"unchanged":true,"music"`) || !strings.Contains(req.Messages[0].Content, "不触发重拍") ||
			!strings.Contains(req.Messages[0].Content, "不含 source_id") || !strings.Contains(req.Messages[0].Content, "criteria") ||
			!strings.Contains(req.Messages[0].Content, "受力前的抓握") || !strings.Contains(req.Messages[0].Content, "遮挡物相对高度") ||
			!strings.Contains(req.Messages[0].Content, "核心可见结果") ||
			!strings.Contains(req.Messages[0].Content, "continue_previous") || !strings.Contains(req.Messages[0].Content, "不要重演已完成的动作") ||
			req.Messages[1].Content != input {
			t.Errorf("unexpected director request: %+v", req)
		}
		if len(req.Messages) > 0 {
			checkColabOneDramaPostProductionPrompt(t, req.Messages[0].Content)
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{
			"message": map[string]string{"content": `{"title":"站台","shots":[{"title":"重逢","cast":["a"]}]}`},
		}}})
	}))
	defer srv.Close()
	vault := NewColabOneMemoryVault()
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "local-model"},
	}); err != nil {
		t.Fatal(err)
	}
	ctrl := &ColabOneController{directory: t.TempDir(), vault: vault}
	payload := map[string]any{"provider": "openai", "mode": "director", "input": input, "images": []any{"not-a-text-input"}}
	res, err := ctrl.handleShortDramaCreate(context.Background(), payload)
	if err != nil {
		t.Fatal(err)
	}
	obj, ok := res.(map[string]any)
	if !ok || obj["title"] != "站台" || len(asAnySlice(obj["shots"])) != 1 {
		t.Fatalf("unexpected director response: %v", res)
	}
	payload["_forbid_loopback"] = true
	if _, err = ctrl.handleShortDramaCreate(context.Background(), payload); err == nil {
		t.Fatal("loopback provider accepted from guest")
	}
	delete(payload, "_forbid_loopback")
	payload["mode"] = "video"
	if _, err = ctrl.handleShortDramaCreate(context.Background(), payload); err == nil {
		t.Fatal("unexpected external video mode")
	}
}

func TestColabOneShortDramaSingleDirection(t *testing.T) {
	input := `{"description":"前台亮起灯。","camera":"推轨","seconds":7,"cast":[],"dialogue":[]}`
	for _, variant := range []string{"legacy", "scored", "missing"} {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			var req struct {
				Messages []struct{ Role, Content string }
			}
			if err := json.NewDecoder(r.Body).Decode(&req); err != nil || len(req.Messages) != 2 ||
				req.Messages[1].Role != "user" || req.Messages[1].Content != input {
				t.Errorf("expected text-only single shot: %+v", req)
				return
			}
			checkColabOneDramaPostProductionPrompt(t, req.Messages[0].Content)
			for _, want := range []string{"禁止改写剧情", "350 至 500", "定妆只约束人物", "起幅", "对白原文或翻译", "offscreen",
				"setup.pace", "0.6 秒内", "action_hint", "previous_props", "setup.propContinuity", "setup.retakeIssues",
				"身体接触不添加道具", "容器与内容物分开跟踪", "允许自然遮挡或出画",
				"区分视线和身体动作", "问话结束前接方仍未碰到物品",
				"接触顺序", "画外施动者留在画外", "定妆照里无关物品不入戏"} {
				if !strings.Contains(req.Messages[0].Content, want) {
					t.Errorf("missing single shot direction constraint %q", want)
				}
			}
			content := `{"desc":"误改原文","lines":[{"text":"误加台词"}],"direction":{"source":"stale","action":"The desk lamp glows.","ambience":"An electric hum.","voices":[]}}`
			switch variant {
			case "missing":
				content = `{"desc":"无拍摄指令","music":{"mood":"tender","intensity":2}}`
			case "scored":
				content = strings.TrimSuffix(content, "}") + `,"music":{"mood":"suspense","intensity":3,"brief":"narrow string tremolo","desc":"误改原文"}}`
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{
				"message": map[string]string{"content": content},
			}}})
		}))
		vault := NewColabOneMemoryVault()
		if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
			"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "local-model"},
		}); err != nil {
			t.Fatal(err)
		}
		ctrl := &ColabOneController{directory: t.TempDir(), vault: vault}
		res, err := ctrl.handleShortDramaCreate(context.Background(), map[string]any{
			"provider": "openai", "mode": "direction", "input": input,
			"frames": map[string]any{"first": "ignore-this"}, "images": []any{"ignore-this"},
		})
		srv.Close()
		if variant == "missing" {
			if err == nil {
				t.Fatal("ignored missing shot direction")
			}
			continue
		}
		result := asMap(res)
		notes := asMap(result["direction"])
		if variant == "scored" {
			music := asMap(result["music"])
			if len(music) != 3 || music["mood"] != "suspense" || music["intensity"] != float64(3) || music["brief"] != "narrow string tremolo" {
				t.Fatalf("unexpected music fields: %v", music)
			}
			delete(result, "music")
		}
		if err != nil || len(result) != 1 || len(notes) != 3 || notes["action"] != "The desk lamp glows." ||
			notes["ambience"] != "An electric hum." || notes["voices"] == nil {
			t.Fatalf("unexpected direction: %v, %v", res, err)
		}
	}
}

func TestColabOneShortDramaFrameInference(t *testing.T) {
	pic := "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
	for _, sample := range []struct {
		frames map[string]any
		labels []string
	}{
		{map[string]any{"first": pic, "last": pic}, []string{"首帧", "尾帧"}},
		{map[string]any{"last": pic}, []string{"尾帧"}},
	} {
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			var req struct {
				Messages []struct{ Content json.RawMessage }
			}
			if err := json.NewDecoder(r.Body).Decode(&req); err != nil || len(req.Messages) != 2 {
				t.Errorf("invalid request: %v", err)
				return
			}
			var system string
			if json.Unmarshal(req.Messages[0].Content, &system) != nil || !strings.Contains(system, "每句只说一次") ||
				!strings.Contains(system, "连续可见的中间变化") || !strings.Contains(system, "保留中文 desc") ||
				!strings.Contains(system, "setup.pace") || !strings.Contains(system, "setup.propContinuity") || !strings.Contains(system, "施动者、受动者") {
				t.Error("missing timing, keyframe or direction instructions for frame inference")
			}
			checkColabOneDramaPostProductionPrompt(t, system)
			var parts []struct {
				Type, Text string
				Image      map[string]string `json:"image_url"`
			}
			if err := json.Unmarshal(req.Messages[1].Content, &parts); err != nil || len(parts) != 1+len(sample.labels)*2 || parts[0].Text != "车站" {
				t.Errorf("unexpected parts: %+v", parts)
				return
			}
			for i, label := range sample.labels {
				if parts[2*i+1].Text != label || parts[2*i+2].Type != "image_url" || parts[2*i+2].Image["url"] != pic {
					t.Errorf("frame order or inline data lost: %s", label)
				}
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{
				"message": map[string]string{"content": `{"desc":"车门缓缓合上。"}`},
			}}})
		}))
		defer srv.Close()
		vault := NewColabOneMemoryVault()
		if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
			"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "local-vision"},
		}); err != nil {
			t.Fatal(err)
		}
		ctrl := &ColabOneController{directory: t.TempDir(), vault: vault}
		payload := map[string]any{"provider": "openai", "mode": "frames", "input": "车站", "frames": sample.frames}
		res, err := ctrl.handleShortDramaCreate(context.Background(), payload)
		if err != nil || asMap(res)["desc"] != "车门缓缓合上。" {
			t.Fatalf("frame inference: %v, %v", res, err)
		}
		for _, invalid := range []map[string]any{{}, {"first": "https://example.invalid/picture.jpg"}, {"last": "data:image/png;base64,YWJj"}} {
			payload["frames"] = invalid
			if _, err := ctrl.handleShortDramaCreate(context.Background(), payload); err == nil {
				t.Fatal("invalid frame accepted")
			}
		}
	}
}

func TestColabOneShortDramaDialogueMusic(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Messages []struct{ Role, Content string }
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil || len(req.Messages) != 2 {
			t.Errorf("unexpected request: %v", err)
			return
		}
		checkColabOneDramaPostProductionPrompt(t, req.Messages[0].Content)
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{
			"message": map[string]string{"content": `{"lines":[{"who":"a","text":"回来了。","mood":"克制"}],"music":{"mood":"tender","intensity":2}}`},
		}}})
	}))
	defer srv.Close()
	vault := NewColabOneMemoryVault()
	if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{
		"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "local-model"},
	}); err != nil {
		t.Fatal(err)
	}
	ctrl := &ColabOneController{directory: t.TempDir(), vault: vault}
	reply, err := ctrl.handleShortDramaCreate(context.Background(), map[string]any{
		"provider": "openai", "mode": "dialogue", "input": `{"description":"雨后重逢"}`,
	})
	data := asMap(reply)
	lines := asAnySlice(data["lines"])
	if err != nil || len(lines) != 1 || asMap(lines[0])["mood"] != "克制" || asMap(data["music"])["mood"] != "tender" {
		t.Fatalf("dialogue delivery and scoring must remain independent: %v, %v", reply, err)
	}
}

func TestColabOneBlockingTextOnly(t *testing.T) {
	input := `{"seconds":4,"actors":[{"number":1,"name":"夏"}],"description":"迈步穿过大厅"}`
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Messages []struct{ Role, Content string }
		}
		if json.NewDecoder(r.Body).Decode(&req) != nil || len(req.Messages) != 2 || req.Messages[1].Content != input || req.Messages[0].Content != colabOneDramaBlocking {
			t.Error("blocking requires an isolated text-only prompt")
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]string{"content": `{"needed":true,"reason":"交错走位","layout":{"action":"cross"}}`}}}})
	}))
	defer srv.Close()
	v := NewColabOneMemoryVault()
	if err := v.Set(aiProvidersVaultKeyForScope(""), map[string]any{"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "test"}}); err != nil {
		t.Fatal(err)
	}
	ctrl := &ColabOneController{directory: t.TempDir(), vault: v}
	res, err := ctrl.handleShortDramaCreate(context.Background(), map[string]any{"mode": "blocking", "provider": "openai", "input": input, "images": []any{"ignored"}})
	if err != nil || asMap(res)["needed"] != true {
		t.Fatalf("unexpected plan %v %v", res, err)
	}
}
func TestColabOneChoreographyTextOnly(t *testing.T) {
	for _, cue := range []string{"容器与取出的物件", "沿开口进入", "上镜道具的轮廓"} {
		if !strings.Contains(colabOneDramaChoreography, cue) {
			t.Errorf("missing prop continuity direction %q", cue)
		}
	}
	input := `{"seconds":4,"actors":[{"number":1,"name":"夏"}],"description":"迈步穿过大厅"}`
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Messages []struct{ Role, Content string }
		}
		if json.NewDecoder(r.Body).Decode(&req) != nil || len(req.Messages) != 2 || req.Messages[1].Content != input || req.Messages[0].Content != colabOneDramaChoreography {
			t.Error("choreography requires an isolated text-only prompt")
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]string{"content": `{"needed":true,"reason":"交错走位","script":["x = 0.3 * sin(t)"]}`}}}})
	}))
	defer srv.Close()
	v := NewColabOneMemoryVault()
	if err := v.Set(aiProvidersVaultKeyForScope(""), map[string]any{"openai": map[string]any{"base_url": srv.URL + "/v1", "text_model": "test"}}); err != nil {
		t.Fatal(err)
	}
	ctrl := &ColabOneController{directory: t.TempDir(), vault: v}
	res, err := ctrl.handleShortDramaCreate(context.Background(), map[string]any{"mode": "choreography", "provider": "openai", "input": input, "images": []any{"ignored"}})
	if err != nil || asMap(res)["needed"] != true {
		t.Fatalf("unexpected plan %v %v", res, err)
	}
}
