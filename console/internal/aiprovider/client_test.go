package aiprovider

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

func makeTinyTestPNG(t *testing.T, c color.RGBA) []byte {
	t.Helper()
	img := image.NewRGBA(image.Rect(0, 0, 8, 8))
	for y := 0; y < 8; y++ {
		for x := 0; x < 8; x++ {
			img.Set(x, y, c)
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, img); err != nil {
		t.Fatalf("encode png: %v", err)
	}
	return buf.Bytes()
}

func TestValidateColabOneProviderBaseURL(t *testing.T) {
	okCases := []string{
		"https://api.openai.com/v1",
		"https://ark.cn-beijing.volces.com/api/v3/",
		"http://127.0.0.1:18080/v1",
		"http://localhost:8080",
	}
	for _, tc := range okCases {
		got, err := ValidateColabOneProviderBaseURL(tc)
		if err != nil {
			t.Fatalf("expected valid URL %q, got error: %v", tc, err)
		}
		if strings.HasSuffix(got, "/") {
			t.Fatalf("expected trailing slash trimmed, got %q", got)
		}
	}

	badCases := []string{
		"",
		"http://api.openai.com/v1",
		"https://169.254.169.254/latest",
		"https://10.0.0.1/v1",
		"https://metadata.google.internal/v1",
		"https://user:pass@api.openai.com/v1",
		"https://api.openai.com/v1?foo=bar",
		"ftp://api.openai.com/v1",
	}
	for _, tc := range badCases {
		if _, err := ValidateColabOneProviderBaseURL(tc); err == nil {
			t.Fatalf("expected error for invalid URL %q", tc)
		}
	}
}

func TestOpenAIPromptsAndImageEditsContract(t *testing.T) {
	pngBytes := makeTinyTestPNG(t, color.RGBA{R: 200, G: 210, B: 220, A: 255})
	b64PNG := base64.StdEncoding.EncodeToString(pngBytes)

	var seenEditFields []map[string]string
	var seenEditFileCounts []int

	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer sk-test-openai-1234567890" {
			http.Error(w, `{"error":{"message":"invalid api key"}}`, http.StatusUnauthorized)
			return
		}
		switch r.URL.Path {
		case "/v1/models":
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"data":[{"id":"gpt-5-nano"},{"id":"gpt-image-2"}]}`))
		case "/v1/chat/completions":
			var body map[string]any
			_ = json.NewDecoder(r.Body).Decode(&body)
			msgs, _ := body["messages"].([]any)
			userMsg := ""
			if len(msgs) >= 2 {
				if m, ok := msgs[1].(map[string]any); ok {
					userMsg, _ = m["content"].(string)
				}
			}
			w.Header().Set("Content-Type", "application/json")
			if strings.Contains(userMsg, "专业扩写") {
				resp := map[string]any{
					"choices": []map[string]any{{
						"message": map[string]any{
							"content": "```json\n{\"summary_zh\":\"6岁江南清甜女童\",\"prompt_en\":\"Full-body studio portrait of a 6-year-old Chinese girl\",\"view_prompts\":{\"front\":\"front view\",\"side\":\"side view\",\"back\":\"back view\",\"closeup\":\"closeup view\"}}\n```",
						},
					}},
				}
				_ = json.NewEncoder(w).Encode(resp)
			} else {
				resp := map[string]any{
					"choices": []map[string]any{{
						"message": map[string]any{
							"content": `{"chips":["6岁江南清甜小女孩，双丸子头微笑，浅灰打底全身棚拍","8岁韩系阳光小男孩，清爽碎盖，浅灰棚拍自然光"]}`,
						},
					}},
				}
				_ = json.NewEncoder(w).Encode(resp)
			}
		case "/v1/images/generations":
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64PNG}},
			})
		case "/v1/images/edits":
			if err := r.ParseMultipartForm(16 << 20); err != nil {
				http.Error(w, err.Error(), http.StatusBadRequest)
				return
			}
			fields := map[string]string{}
			for k, vals := range r.MultipartForm.Value {
				if len(vals) > 0 {
					fields[k] = vals[0]
				}
			}
			seenEditFields = append(seenEditFields, fields)
			fileCount := 0
			for _, fhList := range r.MultipartForm.File {
				fileCount += len(fhList)
			}
			seenEditFileCounts = append(seenEditFileCounts, fileCount)
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{
				"data": []map[string]any{{"b64_json": b64PNG}},
			})
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()

	client := NewColabOneAIProviderClient(srv.Client(), nil)
	profile := ColabOneAIProviderProfile{
		ProviderID: ColabOneProviderOpenAI,
		BaseURL:    srv.URL + "/v1",
		APIKey:     "sk-test-openai-1234567890",
		TextModel:  "gpt-5-nano",
		ImageModel: "gpt-image-2",
	}

	if res, err := client.TestConnection(context.Background(), profile); err != nil || res["ok"] != true {
		t.Fatalf("TestConnection failed: res=%v err=%v", res, err)
	}

	chipsRes, err := client.GeneratePrompts(context.Background(), profile, ColabOnePromptGenRequest{
		Mode:     "chips",
		Domain:   "model",
		Audience: "kids_young",
		Count:    2,
	})
	if err != nil {
		t.Fatalf("GeneratePrompts chips failed: %v", err)
	}
	if len(chipsRes.Chips) != 2 {
		t.Fatalf("expected 2 chips, got %d", len(chipsRes.Chips))
	}

	expandRes, err := client.GeneratePrompts(context.Background(), profile, ColabOnePromptGenRequest{
		Mode:      "expand",
		Domain:    "model",
		UserInput: "6岁江南清甜女童",
	})
	if err != nil {
		t.Fatalf("GeneratePrompts expand failed: %v", err)
	}
	if expandRes.SummaryZh == "" || expandRes.PromptEn == "" || expandRes.ViewPrompts["back"] != "back view" {
		t.Fatalf("unexpected expand result: %+v", expandRes)
	}

	// gpt-image-2 MUST omit input_fidelity.
	imgs, err := client.GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
		Prompt: "Dress model in garment",
		Width:  1728,
		Height: 2304,
		References: []ColabOneReferenceImage{
			{Filename: "model.png", Data: pngBytes},
			{Filename: "garment.png", Data: pngBytes},
		},
	})
	if err != nil || len(imgs) != 1 {
		t.Fatalf("gpt-image-2 edit failed: len=%d err=%v", len(imgs), err)
	}
	if _, hasFidelity := seenEditFields[0]["input_fidelity"]; hasFidelity {
		t.Fatalf("gpt-image-2 must omit input_fidelity, got %v", seenEditFields[0])
	}
	if seenEditFileCounts[0] != 2 {
		t.Fatalf("expected 2 uploaded reference files, got %d", seenEditFileCounts[0])
	}

	// gpt-image-1.5 MUST include input_fidelity=high.
	profile15 := profile
	profile15.ImageModel = "gpt-image-1.5"
	if _, err := client.GenerateOrEditImages(context.Background(), profile15, ColabOneImageGenRequest{
		Prompt: "Dress model in garment",
		References: []ColabOneReferenceImage{
			{Filename: "model.png", Data: pngBytes},
		},
	}); err != nil {
		t.Fatalf("gpt-image-1.5 edit failed: %v", err)
	}
	if seenEditFields[1]["input_fidelity"] != "high" {
		t.Fatalf("expected input_fidelity=high for gpt-image-1.5, got %v", seenEditFields[1])
	}
}

func TestVolcengineSeedreamMultiReferenceAndSafetyError(t *testing.T) {
	pngBytes := makeTinyTestPNG(t, color.RGBA{R: 120, G: 180, B: 230, A: 255})
	b64PNG := base64.StdEncoding.EncodeToString(pngBytes)

	var lastPayload map[string]any
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		raw, _ := io.ReadAll(r.Body)
		_ = json.Unmarshal(raw, &lastPayload)
		if strings.Contains(r.URL.Path, "reject") {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"error":{"message":"Your request was rejected by the safety system","code":"moderation_blocked"}}`))
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"data": []map[string]any{{"b64_json": b64PNG}},
		})
	}))
	defer srv.Close()

	client := NewColabOneAIProviderClient(srv.Client(), nil)
	profile := ColabOneAIProviderProfile{
		ProviderID: ColabOneProviderVolcengine,
		BaseURL:    srv.URL + "/api/v3",
		APIKey:     "ark-secret-1234567890",
		ImageModel: "doubao-seedream-5-5",
	}

	imgs, err := client.GenerateOrEditImages(context.Background(), profile, ColabOneImageGenRequest{
		Prompt: "Multi-reference studio try-on",
		Width:  1728,
		Height: 2304,
		Count:  2,
		References: []ColabOneReferenceImage{
			{Filename: "model.png", Data: pngBytes},
			{Filename: "garment.png", Data: pngBytes},
		},
	})
	if err != nil {
		t.Fatalf("volcengine call failed: %v", err)
	}
	if len(imgs) != 2 {
		t.Fatalf("expected 2 images, got %d", len(imgs))
	}
	if lastPayload["size"] != "1728x2304" || lastPayload["watermark"] != false {
		t.Fatalf("unexpected volcengine payload: %v", lastPayload)
	}
	if _, hasOutputFmt := lastPayload["output_format"]; hasOutputFmt {
		t.Fatalf("Seedream payload must omit output_format for 4.5/5.0 compatibility, got %v", lastPayload)
	}
	refList, ok := lastPayload["image"].([]any)
	if !ok || len(refList) != 2 {
		t.Fatalf("expected 2 data-URL references in volcengine payload, got %T %v", lastPayload["image"], lastPayload["image"])
	}

	// Verify OpenAI safety moderation returns actionable Chinese hint.
	rejectProfile := ColabOneAIProviderProfile{
		ProviderID: ColabOneProviderOpenAI,
		BaseURL:    srv.URL + "/reject",
		APIKey:     "sk-test-1234567890",
		ImageModel: "gpt-image-2",
	}
	_, err = client.GenerateOrEditImages(context.Background(), rejectProfile, ColabOneImageGenRequest{
		Prompt: "kidswear lookbook",
	})
	if err == nil || !strings.Contains(err.Error(), "字节火山方舟") {
		t.Fatalf("expected friendly fallback hint on OpenAI safety block, got: %v", err)
	}
}

func TestAIProviderRefusesAPIRedirectsAndImageURLSSRF(t *testing.T) {
	// API endpoints MUST refuse HTTP redirects to prevent credential leak / SSRF.
	redirSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "http://169.254.169.254/latest/meta-data/", http.StatusFound)
	}))
	defer redirSrv.Close()

	client := NewColabOneAIProviderClient(redirSrv.Client(), nil)
	_, err := client.TestConnection(context.Background(), ColabOneAIProviderProfile{
		ProviderID: ColabOneProviderOpenAI,
		BaseURL:    redirSrv.URL + "/v1",
		APIKey:     "sk-secret-redirect-test",
	})
	if err == nil || !strings.Contains(err.Error(), "不允许重定向") {
		t.Fatalf("expected redirect refusal error, got: %v", err)
	}

	// Image download URL validator allows signed HTTPS CDN URLs, allows loopback ONLY when matching provider origin, and rejects private/metadata/http.
	if _, err := ValidateColabOneImageDownloadURL("https://cdn.example.com/img/out.png?X-Sig=abc123&expires=999"); err != nil {
		t.Fatalf("expected valid signed HTTPS CDN image URL, got err: %v", err)
	}
	if _, err := validateColabOneImageDownloadURLForProvider("http://127.0.0.1:8080/mock/img.png?token=1", "http://127.0.0.1:8080/v1"); err != nil {
		t.Fatalf("expected same-origin loopback image URL to succeed, got err: %v", err)
	}
	if _, err := validateColabOneImageDownloadURLForProvider("http://127.0.0.1:9999/secret.png", "http://127.0.0.1:8080/v1"); err == nil {
		t.Fatal("expected cross-port loopback image URL to be rejected")
	}
	invalidURLs := []string{
		"http://127.0.0.1:8080/mock/img.png?token=1",
		"http://cdn.example.com/out.png",
		"https://169.254.169.254/latest/meta-data",
		"https://10.0.0.5/secret.png",
		"https://metadata.google.internal/computeMetadata/v1/",
		"https://user:pass@cdn.example.com/out.png",
	}
	for _, u := range invalidURLs {
		if _, err := ValidateColabOneImageDownloadURL(u); err == nil {
			t.Fatalf("expected SSRF/invalid image URL %q to be rejected", u)
		}
	}
}

func TestAIProviderProfileRedactsAPIKeyAndSanitizesRequestErrors(t *testing.T) {
	secret := "sk-live-very-secret-token-987654321"
	profile := ColabOneAIProviderProfile{
		ProviderID: ColabOneProviderVolcengine,
		BaseURL:    "https://ark.cn-beijing.volces.com/api/v3",
		APIKey:     secret,
		TextModel:  "doubao-seed-2-0",
		ImageModel: "doubao-seedream-5-5",
	}

	for _, formatted := range []string{
		fmt.Sprint(profile),
		fmt.Sprintf("%v", profile),
		fmt.Sprintf("%+v", profile),
		fmt.Sprintf("%#v", profile),
	} {
		if strings.Contains(formatted, secret) {
			t.Fatalf("formatted profile leaked APIKey: %s", formatted)
		}
		if !strings.Contains(formatted, "[REDACTED]") {
			t.Fatalf("expected [REDACTED] in formatted profile, got: %s", formatted)
		}
	}

	// Nil urlErr.Err must not panic and must not leak URL query secrets.
	nilInner := &url.Error{Op: "Post", URL: "https://api.example.com/v1?api_key=" + secret, Err: nil}
	sanitizedNil := sanitizeAIProviderRequestError(nilInner)
	if sanitizedNil == nil || strings.Contains(sanitizedNil.Error(), secret) {
		t.Fatalf("expected nil-inner url.Error sanitized without secret, got: %v", sanitizedNil)
	}
	if errors.Unwrap(sanitizedNil) != nil {
		t.Fatalf("expected nil Unwrap for non-context error, got: %v", errors.Unwrap(sanitizedNil))
	}

	// Nested *url.Error carrying secret must not expose raw URL or secret via Error() or Unwrap().
	nested := &url.Error{
		Op:  "Post",
		URL: "https://api.example.com/outer?key=" + secret,
		Err: &url.Error{
			Op:  "Get",
			URL: "https://api.example.com/inner?token=" + secret,
			Err: errors.New("connection refused for Bearer " + secret),
		},
	}
	sanitizedNested := sanitizeAIProviderRequestError(nested, secret)
	if strings.Contains(sanitizedNested.Error(), secret) {
		t.Fatalf("nested url.Error leaked secret in Error(): %v", sanitizedNested)
	}
	if unwrapped := errors.Unwrap(sanitizedNested); unwrapped != nil {
		t.Fatalf("nested non-context url.Error must not leak raw cause via Unwrap(), got: %v", unwrapped)
	}

	// Context cancellation & deadline sentinels must still be preserved via errors.Is.
	canceledErr := sanitizeAIProviderRequestError(&url.Error{
		Op:  "Post",
		URL: "https://api.example.com/v1?key=" + secret,
		Err: context.Canceled,
	}, secret)
	if !errors.Is(canceledErr, context.Canceled) {
		t.Fatalf("expected errors.Is(context.Canceled), got: %v", canceledErr)
	}
	if strings.Contains(canceledErr.Error(), secret) {
		t.Fatalf("canceled url.Error leaked secret: %v", canceledErr)
	}

	deadlineErr := sanitizeAIProviderRequestError(&url.Error{
		Op:  "Post",
		URL: "https://api.example.com/v1?key=" + secret,
		Err: context.DeadlineExceeded,
	}, secret)
	if !errors.Is(deadlineErr, context.DeadlineExceeded) {
		t.Fatalf("expected errors.Is(context.DeadlineExceeded), got: %v", deadlineErr)
	}

	// GeneratePrompts with Volcengine and empty APIKey must mention Volcengine display name, not OpenAI.
	client := NewColabOneAIProviderClient(nil, nil)
	_, err := client.GeneratePrompts(context.Background(), ColabOneAIProviderProfile{
		ProviderID: ColabOneProviderVolcengine,
		BaseURL:    "https://ark.cn-beijing.volces.com/api/v3",
		APIKey:     "",
	}, ColabOnePromptGenRequest{Mode: "expand", UserInput: "test"})
	if err == nil || !strings.Contains(err.Error(), "字节火山方舟") || strings.Contains(err.Error(), "OpenAI") {
		t.Fatalf("expected Volcengine provider display name in missing-key error, got: %v", err)
	}
}
