package aiprovider

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"image/color"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestPromptGenerationUsesReasoningModelParameters(t *testing.T) {
	var requests []map[string]any
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/models" {
			http.NotFound(w, r)
			return
		}
		var request map[string]any
		if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
			t.Error(err)
		}
		requests = append(requests, request)
		if _, ok := request["temperature"]; ok {
			http.Error(w, "unsupported temperature", 400)
			return
		}
		if _, ok := request["max_tokens"]; ok {
			http.Error(w, "unsupported max_tokens", 400)
			return
		}
		_, _ = w.Write([]byte(`{"choices":[{"message":{"content":"{\"chips\":[\"natural standing portrait\"]}"}}]}`))
	}))
	defer srv.Close()
	client := NewColabOneAIProviderClient(srv.Client(), nil)
	profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
	profile.BaseURL = srv.URL
	if _, err := client.TestConnection(context.Background(), profile); err != nil {
		t.Fatal(err)
	}
	if requests[0]["max_completion_tokens"] != float64(8) {
		t.Fatalf("probe lacks bounded completion limit: %#v", requests[0])
	}
	if _, err := client.GeneratePrompts(context.Background(), profile, ColabOnePromptGenRequest{}); err != nil {
		t.Fatal(err)
	}
	profile.ProviderID = ColabOneProviderVolcengine
	profile.TextModel = ""
	before := len(requests)
	if _, err := client.GeneratePrompts(context.Background(), profile, ColabOnePromptGenRequest{}); err == nil {
		t.Fatal("provider without a text model must fail before the network request")
	}
	if len(requests) != before {
		t.Fatal("unexpected remote call with a fallback OpenAI model on another provider")
	}
}

func TestImageErrorsRedactExactProviderSecret(t *testing.T) {
	secret := "provider-custom-secret-998877"
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusBadRequest)
		_ = json.NewEncoder(w).Encode(map[string]any{
			"error": map[string]string{"message": "Invalid credential " + secret},
		})
	}))
	defer srv.Close()
	client := NewColabOneAIProviderClient(srv.Client(), nil)
	for _, provider := range []string{ColabOneProviderOpenAI, ColabOneProviderVolcengine} {
		profile := DefaultColabOneAIProviderProfile(provider)
		profile.BaseURL, profile.APIKey = srv.URL, secret
		_, err := client.GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{Prompt: "catalog portrait"})
		if err == nil || strings.Contains(err.Error(), secret) || !strings.Contains(err.Error(), "[REDACTED]") {
			t.Fatalf("provider error leaked a secret: %v", err)
		}
	}
	signed := "https://cdn.example.com/image.png?X-Custom-Signature=private-access-signature"
	err := sanitizeAIProviderRequestError(&url.Error{Op: "Get", URL: signed, Err: context.DeadlineExceeded})
	if strings.Contains(err.Error(), "private-access-signature") || !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("request error must preserve cancellation without a signed URL: %v", err)
	}
}

func TestGeneratedImageRejectsNonImagesAndOversizedBase64(t *testing.T) {
	client := NewColabOneAIProviderClient(nil, nil)
	for _, data := range [][]byte{[]byte("<html>CDN access denied</html>"), []byte("\x89PNG\r\n\x1a\ntruncated")} {
		payload, _ := json.Marshal(map[string]any{"data": []map[string]string{{"b64_json": base64.StdEncoding.EncodeToString(data)}}})
		if _, err := client.decodeImageResponsePayload(context.Background(), ColabOneProviderOpenAI, "", payload); err == nil {
			t.Fatal("non-image response must not be accepted as a PNG")
		}
	}
	payload := []byte(`{"data":[{"b64_json":"` + strings.Repeat("A", base64.StdEncoding.EncodedLen(colabOneAIMaxImageBytes)+4) + `"}]}`)
	if _, err := client.decodeImageResponsePayload(context.Background(), ColabOneProviderOpenAI, "", payload); err == nil {
		t.Fatal("oversized base64 image must be rejected")
	}
}

func TestReferenceImagesAreNeverSilentlyDropped(t *testing.T) {
	png := makeTinyTestPNG(t, color.RGBA{R: 100, G: 100, B: 100, A: 255})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t.Error("over-limit requests must fail before a paid API call")
		w.WriteHeader(500)
	}))
	defer srv.Close()
	client := NewColabOneAIProviderClient(srv.Client(), nil)
	for _, tc := range []struct {
		provider string
		count    int
	}{
		{ColabOneProviderOpenAI, 17}, {ColabOneProviderVolcengine, 11},
	} {
		t.Run(tc.provider, func(t *testing.T) {
			profile := DefaultColabOneAIProviderProfile(tc.provider)
			profile.BaseURL = srv.URL
			refs := make([]ColabOneReferenceImage, tc.count)
			for i := range refs {
				refs[i] = ColabOneReferenceImage{Data: png, Filename: fmt.Sprintf("%d.png", i)}
			}
			if _, err := client.GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
				Prompt: "catalog portrait", References: refs,
			}); err == nil {
				t.Fatal("reference overflow must return an error")
			}
		})
	}
}

func TestOpenAIImageModelSpecificOptions(t *testing.T) {
	if def := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI); def.TextModel != "gpt-6.3-astra" || def.ImageModel != "gpt-image-2" {
		t.Fatalf("expected default OpenAI models gpt-6.3-astra / gpt-image-2, got %q / %q", def.TextModel, def.ImageModel)
	}
	if size := resolveOpenAIImageSizeForModel("gpt-image-2", 1728, 2304); size != "1728x2304" {
		t.Fatalf("requested 3:4 aspect ratio lost: %s", size)
	}
	for _, model := range []string{"gpt-image-2.6-sunburst", "gpt-image-2.6-flare", "gpt-image-2.5-sunburst"} {
		if size := resolveOpenAIImageSizeForModel(model, 1728, 2304); size != "1728x2304" {
			t.Fatalf("requested 3:4 aspect ratio lost for %s: %s", model, size)
		}
		if isOpenAIModelWithInputFidelity(model) {
			t.Fatalf("%s runs high fidelity natively and must omit input_fidelity", model)
		}
	}
	if size := resolveOpenAIImageSizeForModel("gpt-image-1.5", 1728, 2304); size != "1024x1536" {
		t.Fatalf("legacy model size must remain supported: %s", size)
	}
	if q := normalizeOpenAIImageQuality("gpt-image-2.6-sunburst", "xhigh"); q != "xhigh" {
		t.Fatalf("gpt-image-2.6-sunburst must accept xhigh quality, got %q", q)
	}
	if q := normalizeOpenAIImageQuality("gpt-image-1.5", "xhigh"); q != "high" {
		t.Fatalf("legacy gpt-image-1.5 must clamp xhigh down to high, got %q", q)
	}
	if isOpenAIModelWithInputFidelity("gpt-image-1-mini") {
		t.Fatal("mini only accepts low input fidelity, so high must be omitted")
	}
}

func TestPoseExpansionPreservesExistingSubjectAndClothing(t *testing.T) {
	system, user := buildPromptGenMessages("expand", "pose", ColabOnePromptGenRequest{
		UserInput: "回眸微笑", Audience: "adult_female",
	}, 1)
	if !strings.Contains(system, "保持原有模特人物") || !strings.Contains(system, "严禁输出英文") || !strings.Contains(user, "回眸微笑") {
		t.Fatalf("pose expansion must enforce Chinese output and preserve subject/pose: %s %s", system, user)
	}
	if strings.Contains(system, "打底套装") {
		t.Fatal("pose expansion must not overwrite the selected outfit with model-generation basewear")
	}

	modelSys, _ := buildPromptGenMessages("expand", "model", ColabOnePromptGenRequest{
		UserInput: "5岁江南甜美小女童", Audience: "kids_young",
	}, 1)
	if !strings.Contains(modelSys, "prompt_zh") || !strings.Contains(modelSys, "纯简体中文") {
		t.Fatalf("model expansion must request Chinese prompt_zh output: %s", modelSys)
	}
}

func TestGeneratedImageDownloadKeepsProviderOriginBoundary(t *testing.T) {
	png := makeTinyTestPNG(t, color.RGBA{R: 150, A: 255})
	requests := 0
	unrelated := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t.Error("download must not follow a redirect into another local service")
		_, _ = w.Write(png)
	}))
	defer unrelated.Close()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests++
		switch r.URL.Path {
		case "/start":
			http.Redirect(w, r, "/image", http.StatusFound)
		case "/escape":
			http.Redirect(w, r, unrelated.URL+"/private", http.StatusFound)
		default:
			if r.Header.Get("Authorization") != "" || r.Header.Get("Referer") != "" {
				t.Error("image downloads must not forward API authorization or signed referer URLs")
			}
			_, _ = w.Write(png)
		}
	}))
	defer srv.Close()
	client := NewColabOneAIProviderClient(srv.Client(), nil)
	if _, err := client.downloadGeneratedImageURL(context.Background(), srv.URL+"/image", "https://api.example.com/v1"); err == nil {
		t.Fatal("a public provider must never be able to download from the local machine")
	}
	if requests != 0 {
		t.Fatal("local request occurred before rejecting the returned image URL")
	}
	if _, err := client.downloadGeneratedImageURL(context.Background(), srv.URL+"/start?sig=private", srv.URL+"/v1"); err != nil {
		t.Fatal(err)
	}
	if _, err := client.downloadGeneratedImageURL(context.Background(), srv.URL+"/escape", srv.URL+"/v1"); err == nil {
		t.Fatal("redirect into another loopback origin must fail")
	}
}

func TestConnectionRejectsIncompleteResponses(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Length", "100")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("{}"))
	}))
	defer srv.Close()
	profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
	profile.BaseURL = srv.URL
	if _, err := NewColabOneAIProviderClient(srv.Client(), nil).TestConnection(context.Background(), profile); err == nil {
		t.Fatal("truncated or timed-out responses must not report a successful connection")
	}
}

func TestOpenAIImageBatchTopUpAndFallback(t *testing.T) {
	pngA := makeTinyTestPNG(t, color.RGBA{R: 220, G: 60, B: 60, A: 255})
	pngB := makeTinyTestPNG(t, color.RGBA{R: 60, G: 220, B: 60, A: 255})
	pngC := makeTinyTestPNG(t, color.RGBA{R: 60, G: 60, B: 220, A: 255})
	pngD := makeTinyTestPNG(t, color.RGBA{R: 220, G: 220, B: 60, A: 255})
	b64List := []string{
		base64.StdEncoding.EncodeToString(pngA),
		base64.StdEncoding.EncodeToString(pngB),
		base64.StdEncoding.EncodeToString(pngC),
		base64.StdEncoding.EncodeToString(pngD),
	}

	t.Run("tops up remaining candidates when OpenAI-compatible relay silently returns 1 image for n=4", func(t *testing.T) {
		var mu sync.Mutex
		var requestedNs []int
		callIdx := 0
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			n := int(body["n"].(float64))
			mu.Lock()
			requestedNs = append(requestedNs, n)
			idx := callIdx
			callIdx++
			mu.Unlock()
			w.Header().Set("Content-Type", "application/json")
			// Simulate an OpenAI-compatible gateway that ignores n>1 and returns 1 image per call.
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64List[idx%len(b64List)]}},
			})
		}))
		defer srv.Close()

		profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
		profile.BaseURL = srv.URL + "/v1"
		imgs, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt: "2D anime character standing sheet",
			Count:  4,
		})
		if err != nil {
			t.Fatalf("expected top-up to succeed, got err: %v", err)
		}
		if len(imgs) != 4 {
			t.Fatalf("expected 4 images after top-up, got %d", len(imgs))
		}
		if len(requestedNs) != 4 || requestedNs[0] != 4 || requestedNs[1] != 1 || requestedNs[2] != 1 || requestedNs[3] != 1 {
			t.Fatalf("expected first call n=4 followed by three n=1 top-ups, got %v", requestedNs)
		}
	})

	t.Run("uses single request fast-path when native OpenAI returns all 4 images", func(t *testing.T) {
		calls := 0
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			calls++
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{
					{"b64_json": b64List[0]},
					{"b64_json": b64List[1]},
					{"b64_json": b64List[2]},
					{"b64_json": b64List[3]},
				},
			})
		}))
		defer srv.Close()

		profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
		profile.BaseURL = srv.URL + "/v1"
		imgs, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt: "2D anime character standing sheet",
			Count:  4,
		})
		if err != nil {
			t.Fatalf("expected native batch to succeed, got err: %v", err)
		}
		if len(imgs) != 4 || calls != 1 {
			t.Fatalf("expected 4 images in 1 call, got len=%d calls=%d", len(imgs), calls)
		}
	})

	t.Run("falls back to n=1 calls when endpoint rejects n>1 with HTTP 400", func(t *testing.T) {
		var mu sync.Mutex
		calls := 0
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			n := int(body["n"].(float64))
			mu.Lock()
			calls++
			idx := calls
			mu.Unlock()
			if n > 1 {
				w.WriteHeader(http.StatusBadRequest)
				_, _ = w.Write([]byte(`{"error":{"message":"Invalid value for 'n': only n=1 is supported for this model","param":"n"}}`))
				return
			}
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64List[idx%len(b64List)]}},
			})
		}))
		defer srv.Close()

		profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
		profile.BaseURL = srv.URL + "/v1"
		imgs, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt: "2D anime character",
			Count:  3,
		})
		if err != nil {
			t.Fatalf("expected n=1 fallback to succeed, got err: %v", err)
		}
		if len(imgs) != 3 {
			t.Fatalf("expected 3 images from fallback, got %d", len(imgs))
		}
	})

	t.Run("preserves paid images if a top-up call hits HTTP 429 and never retries safety blocks", func(t *testing.T) {
		var mu sync.Mutex
		calls := 0
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			mu.Lock()
			calls++
			c := calls
			mu.Unlock()
			if r.URL.Path == "/safety/images/generations" {
				w.WriteHeader(http.StatusBadRequest)
				_, _ = w.Write([]byte(`{"error":{"message":"Request blocked by moderation for 'n'","code":"moderation_blocked"}}`))
				return
			}
			if c >= 3 {
				w.WriteHeader(http.StatusTooManyRequests)
				_, _ = w.Write([]byte(`{"error":{"message":"rate limit exceeded"}}`))
				return
			}
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64List[c%len(b64List)]}},
			})
		}))
		defer srv.Close()

		profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
		profile.BaseURL = srv.URL + "/v1"
		imgs, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt: "2D anime hero",
			Count:  4,
		})
		if err != nil {
			t.Fatalf("expected partial paid images to be preserved on 429 top-up, got err: %v", err)
		}
		if len(imgs) != 2 {
			t.Fatalf("expected 2 preserved images, got %d", len(imgs))
		}

		calls = 0
		profile.BaseURL = srv.URL + "/safety"
		if _, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt: "2D anime hero",
			Count:  4,
		}); err == nil {
			t.Fatal("expected safety error")
		}
		if calls != 1 {
			t.Fatalf("safety moderation block must never trigger fallback retries, got %d calls", calls)
		}
	})

	t.Run("tops up OpenAI /images/edits when Count>1 and relay returns 1 image per edit call", func(t *testing.T) {
		var mu sync.Mutex
		calls := 0
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			mu.Lock()
			calls++
			c := calls
			mu.Unlock()
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64List[c%len(b64List)]}},
			})
		}))
		defer srv.Close()

		profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
		profile.BaseURL = srv.URL + "/v1"
		imgs, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt:     "2D anime character variant",
			Count:      3,
			References: []ColabOneReferenceImage{{Filename: "ref.png", Data: pngA}},
		})
		if err != nil {
			t.Fatalf("expected edit top-up to succeed, got err: %v", err)
		}
		if len(imgs) != 3 || calls != 3 {
			t.Fatalf("expected 3 edited images across 3 calls, got len=%d calls=%d", len(imgs), calls)
		}
	})

	t.Run("falls back to n=1 on HTTP 422 batch rejection and preserves paid images on deadline expiry", func(t *testing.T) {
		var mu sync.Mutex
		calls := 0
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.URL.Path == "/deadline/images/generations" {
				mu.Lock()
				calls++
				c := calls
				mu.Unlock()
				if c == 1 {
					w.Header().Set("Content-Type", "application/json")
					_ = json.NewEncoder(w).Encode(map[string]any{
						"data": []map[string]any{{"b64_json": b64List[0]}},
					})
					return
				}
				select {
				case <-r.Context().Done():
					return
				case <-time.After(2 * time.Second):
					w.WriteHeader(http.StatusGatewayTimeout)
					return
				}
			}
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			n, _ := body["n"].(float64)
			if n > 1 {
				w.WriteHeader(http.StatusUnprocessableEntity)
				_, _ = w.Write([]byte(`{"detail":"parameter n must be <= 1"}`))
				return
			}
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64List[1]}},
			})
		}))
		defer srv.Close()

		profile := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI)
		profile.BaseURL = srv.URL + "/v1"
		imgs, err := NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
			Prompt: "2D anime hero",
			Count:  2,
		})
		if err != nil {
			t.Fatalf("expected HTTP 422 n=1 fallback to succeed, got err: %v", err)
		}
		if len(imgs) != 2 {
			t.Fatalf("expected 2 images from 422 fallback, got %d", len(imgs))
		}

		// Deadline expiry during top-up preserves the already-returned first image.
		calls = 0
		profile.BaseURL = srv.URL + "/deadline"
		ctx, cancel := context.WithTimeout(context.Background(), 120*time.Millisecond)
		defer cancel()
		imgs, err = NewColabOneAIProviderClient(srv.Client(), nil).GenerateOrEditImages(ctx, profile, ColabOneImageGenRequest{
			Prompt: "2D anime hero",
			Count:  3,
		})
		if err != nil {
			t.Fatalf("expected already-received image to be preserved on deadline exceeded, got err: %v", err)
		}
		if len(imgs) != 1 {
			t.Fatalf("expected 1 preserved image on deadline expiry, got %d", len(imgs))
		}
	})
}

func TestBuildPromptGenMessagesChipsIncludesUserDirection(t *testing.T) {
	t.Run("anime_character_direction", func(t *testing.T) {
		_, user := buildPromptGenMessages("chips", "anime_character", ColabOnePromptGenRequest{
			Mode:      "chips",
			Domain:    "anime_character",
			Audience:  "heroine",
			Style:     "jp_cel",
			UserInput: "性别/年龄：少女；世界观题材：赛博都市；气质：清冷高岭；关键词：银发、太刀、蓝白配",
		}, 6)
		if !strings.Contains(user, "用户指定方向与关键词") {
			t.Fatalf("expected direction clause in anime_character chips prompt, got:\n%s", user)
		}
		if !strings.Contains(user, "银发、太刀、蓝白配") {
			t.Fatalf("expected user keywords in anime_character chips prompt, got:\n%s", user)
		}
	})

	t.Run("anime_scene_and_prop_direction", func(t *testing.T) {
		_, sceneUser := buildPromptGenMessages("chips", "anime_scene", ColabOnePromptGenRequest{
			Mode:      "chips",
			Domain:    "anime_scene",
			UserInput: "时间光影：雨夜霓虹；关键词：浮空轨道",
		}, 6)
		if !strings.Contains(sceneUser, "浮空轨道") {
			t.Fatalf("expected user direction in anime_scene chips prompt, got:\n%s", sceneUser)
		}
		_, propUser := buildPromptGenMessages("chips", "anime_prop", ColabOnePromptGenRequest{
			Mode:      "chips",
			Domain:    "anime_prop",
			UserInput: "道具类别：冷兵器；关键词：星蓝结晶",
		}, 6)
		if !strings.Contains(propUser, "星蓝结晶") {
			t.Fatalf("expected user direction in anime_prop chips prompt, got:\n%s", propUser)
		}
	})

	t.Run("fashion_model_direction", func(t *testing.T) {
		_, user := buildPromptGenMessages("chips", "model", ColabOnePromptGenRequest{
			Mode:      "chips",
			Domain:    "model",
			Audience:  "adult_female",
			Style:     "韩系买手风",
			UserInput: "气质：清冷高级；关键词：黑长直、极简米白",
		}, 6)
		if !strings.Contains(user, "用户指定方向与关键词") || !strings.Contains(user, "黑长直、极简米白") {
			t.Fatalf("expected direction clause in fashion model chips prompt, got:\n%s", user)
		}
	})

	t.Run("empty_direction_omitted", func(t *testing.T) {
		_, user := buildPromptGenMessages("chips", "anime_character", ColabOnePromptGenRequest{
			Mode:   "chips",
			Domain: "anime_character",
		}, 6)
		if strings.Contains(user, "用户指定方向与关键词") {
			t.Fatalf("expected empty user_input to omit direction clause, got:\n%s", user)
		}
	})
}
