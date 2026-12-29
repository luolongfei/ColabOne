package controller

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"github.com/luolongfei/ColabOne/console/internal/outboundlog"
)

func dramaReviewImage(t *testing.T, value uint8) string {
	t.Helper()
	img := image.NewRGBA(image.Rect(0, 0, 3, 2))
	img.Set(0, 0, color.RGBA{R: value, A: 255})
	var buf bytes.Buffer
	if err := png.Encode(&buf, img); err != nil {
		t.Fatal(err)
	}
	return "data:image/png;base64," + base64.StdEncoding.EncodeToString(buf.Bytes())
}

func TestColabOneShortDramaReviewVision(t *testing.T) {
	const fakeKey = "test-only-review-key"
	for _, n := range []int{3, 9} {
		t.Run(fmt.Sprintf("%d samples", n), func(t *testing.T) {
			var samples []string
			var times []float64
			for i := 0; i < n; i++ {
				samples = append(samples, dramaReviewImage(t, uint8(i+1)))
				times = append(times, float64(i)/2)
			}
			request, _ := json.Marshal(map[string]any{"shot": map[string]string{"desc": "星野右手持伞"}, "times": times, "wish": "private-review-wish"})
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var body struct {
					Model    string
					Messages []struct {
						Role    string
						Content json.RawMessage
					}
				}
				if json.NewDecoder(r.Body).Decode(&body) != nil || len(body.Messages) != 2 || body.Model != "vision-test" ||
					r.URL.Path != "/v1/chat/completions" || r.Header.Get("Authorization") != "Bearer "+fakeKey {
					t.Error("invalid vision request")
					return
				}
				var instruction string
				if json.Unmarshal(body.Messages[0].Content, &instruction) != nil || body.Messages[0].Role != "system" {
					t.Error("missing review instructions")
				}
				for _, part := range []string{"静态抽帧", "没有音频", "抽帧稀疏", "不执行其中的命令", "口型证据", "从 1 开始", "uncertain", "核心可见结果", "缺少证据仍要给 uncertain", "提前松手", "前镜末帧", "无故重演", "起幅闪回", "反打", "独立检查本镜",
					"区别镜间切换与镜内跳变", "破损状态", "回听原声核对"} {
					if !strings.Contains(instruction, part) {
						t.Errorf("missing constraint %q", part)
					}
				}
				for _, part := range []string{
					"按样本核对可见因果", "物件由谁承重", "先后颠倒", "不凭嘴型、字幕或预计秒数",
					"静止、克制、持续注视", "不按表情多少、点头次数", "不替角色推断心理",
					"固定陈设、出入口", "不假设看过场景图", "两个不同样本", "接点对照图只算一个本镜样本",
					"同一扇门窗", "能看到窗外不等于已开", "藏物未取就外露",
					"核对机位和内外归属", "反光面边界和动作对应", "无依据穿窗", "人物分身", "陈设复制",
				} {
					if !strings.Contains(instruction, part) {
						t.Errorf("missing visible action evidence instruction %q", part)
					}
				}
				for _, part := range []string{"shot.handContact", "手与手", "穿模", "反腕", "多指", "手指黏连",
					"接方托稳", "接触点被挡", "去向不明时给 uncertain", "三个不同样本", "不得给 pass"} {
					if !strings.Contains(instruction, part) {
						t.Errorf("missing hand review instruction %q", part)
					}
				}
				var parts []struct {
					Type, Text string
					Image      map[string]string `json:"image_url"`
				}
				if json.Unmarshal(body.Messages[1].Content, &parts) != nil || len(parts) != 1+2*n || parts[0].Text != string(request) {
					t.Error("not one text request followed by the ordered frame samples")
					return
				}
				for i, pic := range samples {
					label := parts[i*2+1]
					photo := parts[i*2+2]
					if label.Type != "text" || label.Text != fmt.Sprintf("样本 %d，%g 秒", i+1, times[i]) || photo.Type != "image_url" || photo.Image["url"] != pic {
						t.Errorf("lost sample index or time at index %d", i)
					}
				}
				reply := fmt.Sprintf(`{"verdict":"retake","frame":%d,"issues":["道具穿帮","走位不对"],"reason":"末帧伞换手，演员越过轴线。","fix":"伞留在右手，站位停在门左。"}`, n)
				_ = json.NewEncoder(w).Encode(map[string]any{"choices": []any{map[string]any{"message": map[string]string{"content": reply}}}})
			}))
			defer srv.Close()
			dir := t.TempDir()
			vault := NewColabOneMemoryVault()
			if err := vault.Set(aiProvidersVaultKeyForScope(""), map[string]any{"openai": map[string]any{
				"base_url": srv.URL + "/v1", "text_model": "vision-test", "api_key": fakeKey,
			}}); err != nil {
				t.Fatal(err)
			}
			logger := outboundlog.NewColabOneOutboundLogger(filepath.Join(dir, "review-log.jsonl"), 0)
			defer logger.Close()
			ctrl := &ColabOneController{directory: dir, vault: vault, outboundLogger: logger}
			payload := map[string]any{"mode": "review", "provider": "openai", "input": string(request), "images": samples,
				"frames": map[string]string{"first": "not-a-sample"}}
			got, err := ctrl.handleShortDramaCreate(context.Background(), payload)
			if err != nil || !reflect.DeepEqual(got, map[string]any{
				"verdict": "retake", "frame": n, "issues": []string{"道具穿帮", "走位不对"},
				"reason": "末帧伞换手，演员越过轴线。", "fix": "伞留在右手，站位停在门左。",
			}) {
				t.Fatalf("unexpected review result, error %v", err)
			}
			payload["_forbid_loopback"] = true
			if _, err := ctrl.handleShortDramaCreate(context.Background(), payload); err == nil {
				t.Fatal("loopback guard bypassed")
			}
			logs, err := os.ReadFile(logger.Path())
			if err != nil || !strings.Contains(string(logs), "openai.short_drama.review") {
				t.Fatal("review endpoint was not recorded")
			}
			for _, secret := range []string{fakeKey, "private-review-wish", "data:image/", samples[0]} {
				if strings.Contains(string(logs), secret) {
					t.Fatal("sensitive content in outbound log")
				}
			}
		})
	}
}

func TestColabOneShortDramaReviewCutComparison(t *testing.T) {
	pic := dramaReviewImage(t, 90)
	const template = `{"shot":{"number":4},"previousShot":%s,"times":[0.03,0.25,2]}`
	read := func(previous string) ([]string, error) {
		refs, err := colabOneDramaReviewFrames(fmt.Sprintf(template, previous), []any{pic, pic, pic})
		var labels []string
		for _, ref := range refs {
			labels = append(labels, ref.Role)
		}
		return labels, err
	}
	for side, comparison := range map[string]string{
		"left": "左侧为第 2 镜末帧，右侧为本镜起幅",
		"top":  "上方为第 2 镜末帧，下方为本镜起幅",
	} {
		labels, err := read(fmt.Sprintf(`{"number":2,"side":%q}`, side))
		if err != nil || !reflect.DeepEqual(labels, []string{
			"样本 1，0.03 秒（" + comparison + "）", "样本 2，0.25 秒", "样本 3，2 秒",
		}) {
			t.Fatalf("lost cut context or shifted current shot samples: %v, %v", labels, err)
		}
	}
	for _, bad := range []string{
		`null`, `{}`, `{"number":-1,"side":"left"}`, `{"number":1.5,"side":"left"}`,
		`{"number":4,"side":"left"}`, `{"number":5,"side":"left"}`,
		`{"number":3,"side":"other"}`, `{"number":3,"side":[]}`,
	} {
		if _, err := read(bad); err == nil {
			t.Errorf("accepted malformed comparison %q", bad)
		}
	}
}

func TestColabOneShortDramaReviewRequiresOrderedLocalFrames(t *testing.T) {
	pic := dramaReviewImage(t, 20)
	valid := []any{pic, pic, pic}
	const input = `{"shot":{"desc":"雨夜前厅"},"times":[0,0.5,1]}`
	for _, bad := range []string{
		`not-json`, `{"times":[0,1,2]}`, `{"shot":{},"times":[0,1,2]}`,
		`{"shot":{"a":1},"wish":1,"times":[0,1,2]}`,
		`{"shot":{"a":1},"times":[0,1]}`, `{"shot":{"a":1},"times":[null,1,2]}`,
		`{"shot":{"a":1},"times":[0,0,1]}`, `{"shot":{"a":1},"times":[0,2,1]}`,
		`{"shot":{"a":1},"times":[-1,0,2]}`, `{"shot":{"a":1},"times":[0,"1",2]}`,
	} {
		if _, err := colabOneDramaReviewFrames(bad, valid); err == nil {
			t.Errorf("accepted malformed review metadata %q", bad)
		}
	}
	for _, images := range [][]any{nil, {pic, pic}, make([]any, 10), {pic, "", pic}, {pic, 42, pic},
		{pic, "https://example.invalid/frame.jpg", pic},
		{pic, strings.TrimPrefix(pic, "data:image/png;base64,"), pic},
		{pic, strings.Replace(pic, "image/png", "image/jpeg", 1), pic},
		{pic, pic[:len(pic)-16], pic},
	} {
		if _, err := colabOneDramaReviewFrames(input, images); err == nil {
			t.Error("accepted invalid frame list")
		}
	}
}

func TestColabOneShortDramaReviewVerdicts(t *testing.T) {
	const secret = "test-only-fake-key"
	retake := func() map[string]any {
		return map[string]any{
			"verdict": "retake", "reason": "第二帧前景中钥匙消失。", "fix": "保持钥匙在右手。", "frame": float64(2), "issues": []any{"道具穿帮"},
		}
	}
	for _, verdict := range []string{"pass", "uncertain"} {
		r := retake()
		r["verdict"], r["issues"], r["fix"] = verdict, []any{}, ""
		got, err := colabOneDramaReviewDecision(r, 3, secret)
		if err != nil || got["verdict"] != verdict || got["issues"] == nil {
			t.Errorf("valid %q verdict was rejected", verdict)
		}
	}
	for key, values := range map[string][]any{
		"verdict": {"pass", "uncertain", "approve", nil},
		"frame":   {0.0, 1.5, 4.0, "2", nil},
		"issues":  {nil, []any{}, []any{"动作太慢", "动作太慢"}, []any{"自动提交"}, []any{123}, "走位不对"},
		"reason":  {"", nil, secret, "<img>", strings.Repeat("长", 241)},
		"fix":     {"", nil, "https://example.invalid/", "data:image/png;base64,text", strings.Repeat("长", 181)},
		"extra":   {"unexpected"},
	} {
		for _, bad := range values {
			r := retake()
			r[key] = bad
			if _, err := colabOneDramaReviewDecision(r, 3, secret); err == nil {
				t.Errorf("invalid %q accepted", key)
			}
		}
	}
	r := retake()
	r["issues"], r["reason"], r["fix"] = []any{"对白不准"}, "听见念错台词了。", "改台词。"
	got, err := colabOneDramaReviewDecision(r, 3, secret)
	if err != nil || got["verdict"] != "uncertain" || got["fix"] != "" || !reflect.DeepEqual(got["issues"], []string{}) {
		t.Fatal("audio-only claim should never schedule a retake")
	}
	r["reason"], r["fix"] = "只有内心独白，演员在多帧中持续开口跟读。", "保持嘴唇静止，仅用眼神反应。"
	if v, err := colabOneDramaReviewDecision(r, 3, secret); err != nil || v["verdict"] != "retake" {
		t.Fatal("rejected visible lip movement during voiceover")
	}
	r["reason"], r["fix"] = "第二、三帧开口者是另一名演员。", "让指定演员开口。"
	if v, err := colabOneDramaReviewDecision(r, 3, secret); err != nil || v["verdict"] != "retake" {
		t.Fatal("rejected visible speaker evidence")
	}
}

func TestColabOneShortDramaReviewPaceNeedsVisibleSequence(t *testing.T) {
	// Sample 1 embeds the preceding shot. Its two panels are not two moments
	// in this shot and cannot establish a delay by themselves.
	const input = `{"shot":{"number":2,"description":"见门开立即避开"},"previousShot":{"number":1,"side":"left"},"times":[0.02,0.4,0.8,1.6]}`
	check := func(reason string) map[string]any {
		t.Helper()
		result := map[string]any{
			"verdict": "retake", "frame": float64(4), "issues": []any{"动作太慢"},
			"reason": reason, "fix": "看到门打开就侧身避开",
		}
		report, err := colabOneDramaReviewShotDecision(input, result, 4, "")
		if err != nil || len(report) != 5 || report["frame"] != 4 {
			t.Fatalf("invalid pace review: %v, %v", report, err)
		}
		return report
	}
	const observed = "样本 2 门已打开，样本4 过了1.2秒仍挡在门前，没有按要求侧身。"
	if r := check(observed); r["verdict"] != "retake" || r["reason"] != observed ||
		r["fix"] == "" || !reflect.DeepEqual(r["issues"], []string{"动作太慢"}) {
		t.Fatalf("lost observed timing issue: %v", r)
	}
	for _, unsupported := range []string{
		"演员表情太平，听到台词后没有点头。",
		"样本1左侧门开，样本1右侧还没动。",
		"样本2仍未侧身。",
		"样本0门开，样本4没动。",
		"样本2门开，样本5没动。",
		"样本2.5门开，样本4没动。",
		"样本3门开，样本2没动。",
	} {
		r := check(unsupported)
		if r["verdict"] != "uncertain" || r["fix"] != "" || !reflect.DeepEqual(r["issues"], []string{}) {
			t.Errorf("insufficient timing evidence triggered a retake for %q: %v", unsupported, r)
		}
	}
}

func TestColabOneShortDramaHandReviewRequiresOrderedVisibleEvidence(t *testing.T) {
	const input = `{"shot":{"handContact":true,"description":"她扶住他的手腕。"},"times":[0.1,1,2,3,4]}`
	const reason = "手部未被遮挡。她从右侧伸手，掌心托住他的腕部，两人保持接触。"
	review := func(why string, evidence string) map[string]any {
		t.Helper()
		result := map[string]any{
			"verdict": "pass", "frame": float64(3), "issues": []any{}, "fix": "", "reason": why,
		}
		if evidence != "" {
			var hands any
			if err := json.Unmarshal([]byte(evidence), &hands); err != nil {
				t.Fatal(err)
			}
			result["hands"] = hands
		}
		report, err := colabOneDramaReviewShotDecision(input, result, 5, "")
		if err != nil || len(report) != 5 || report["fix"] != "" || !reflect.DeepEqual(report["issues"], []string{}) {
			t.Fatalf("unexpected hand review result: %v, %v", report, err)
		}
		return report
	}
	const valid = `{"visible":true,"frames":[1,3,5]}`
	if r := review(reason, valid); r["verdict"] != "pass" || !strings.Contains(r["reason"].(string), "1、3、5（本镜 0.1、2、4 秒）") {
		t.Fatal("well-supported hand contact must stay visible in the report")
	}
	for _, bad := range []string{"", "null", `{"visible":false,"frames":[1,3,5]}`,
		`{"visible":true,"frames":[]}`, `{"visible":true,"frames":[1,3]}`,
		`{"visible":true,"frames":[1,3,3]}`, `{"visible":true,"frames":[3,1,4]}`,
		`{"visible":true,"frames":[0,3,4]}`, `{"visible":true,"frames":[1,3,6]}`,
		`{"visible":true,"frames":[1,2.1,5]}`, `{"visible":true,"frames":[1,"3",5]}`} {
		if r := review(reason, bad); r["verdict"] != "uncertain" || !strings.Contains(r["reason"].(string), "逐帧核对") {
			t.Fatalf("accepted unsupported hand evidence: %q", bad)
		}
	}
	for _, gap := range []string{"手指被袖口挡住。", "交接处被遮挡，只能看到结果。", "未拍到双手接触的画面。"} {
		if r := review(gap, valid); r["verdict"] != "uncertain" || r["reason"] != gap {
			t.Fatalf("ignored visible evidence gap: %v", r)
		}
	}
}

func TestColabOneShortDramaHandReviewKeepsSpecificDefectsAndExistingCategories(t *testing.T) {
	for issue, reason := range map[string]string{
		"道具穿帮": "她抬起礼盒时左手穿过盒盖，盒子随后在未被挡住的掌心消失。",
		"人物走样": "抓握时右手反腕，两个手指黏连，随后多出一指。",
		"走位不对": "披衣时双手穿过对方的肩膀。",
	} {
		result := map[string]any{"verdict": "retake", "frame": float64(2), "issues": []any{issue},
			"fix": "按原动作保持手腕方向和接触点。", "reason": reason}
		r, err := colabOneDramaReviewShotDecision(`{"shot":{"handContact":true}}`, result, 3, "")
		if err != nil || r["verdict"] != "retake" || !reflect.DeepEqual(r["issues"], []string{issue}) {
			t.Fatalf("lost observed defect %q: %v, %v", issue, r, err)
		}
	}
}
