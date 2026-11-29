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
	"testing"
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
	if def := DefaultColabOneAIProviderProfile(ColabOneProviderOpenAI); def.TextModel != "gpt-6-luna" || def.ImageModel != "gpt-image-2.6-sunburst" {
		t.Fatalf("expected default OpenAI models gpt-6-luna / gpt-image-2.6-sunburst, got %q / %q", def.TextModel, def.ImageModel)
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
