package aiprovider

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"io"
	"mime/multipart"
	"net/http"
	"net/textproto"
	"net/url"
	"strings"
	"time"
	"unicode/utf8"

	_ "golang.org/x/image/webp"

	"github.com/luolongfei/ColabOne/console/internal/live"
	"github.com/luolongfei/ColabOne/console/internal/outboundlog"
)

// ColabOneAIProviderClient executes official third-party AI API requests directly from
// the desktop controller with outbound audit logging and strict credential hygiene.
type ColabOneAIProviderClient struct {
	httpClient         *http.Client
	downloadHTTPClient *http.Client
	outboundLogger     *outboundlog.ColabOneOutboundLogger
}

func refuseAIProviderRedirects(_ *http.Request, _ []*http.Request) error {
	return errors.New("官方 AI API 不允许重定向跳转，请检查 API Base URL 配置")
}

func validateImageDownloadRedirectForProvider(providerBaseURL string) func(*http.Request, []*http.Request) error {
	return func(req *http.Request, via []*http.Request) error {
		if len(via) >= 5 {
			return errors.New("下载生成图像的重定向次数超过上限")
		}
		if req == nil || req.URL == nil {
			return errors.New("重定向目标地址无效")
		}
		if _, err := validateColabOneImageDownloadURLForProvider(req.URL.String(), providerBaseURL); err != nil {
			return err
		}
		req.Header.Del("Authorization")
		req.Header.Del("Referer")
		return nil
	}
}

// NewColabOneAIProviderClient creates a client with sensible timeouts and strict redirect guards.
func NewColabOneAIProviderClient(httpClient *http.Client, logger *outboundlog.ColabOneOutboundLogger) *ColabOneAIProviderClient {
	var baseTransport http.RoundTripper
	timeout := 180 * time.Second
	if httpClient != nil {
		baseTransport = httpClient.Transport
		if httpClient.Timeout > 0 {
			timeout = httpClient.Timeout
		}
	}
	guardedTransport := colabOneAIProviderTransport(baseTransport)
	apiClient := &http.Client{
		Transport:     guardedTransport,
		Timeout:       timeout,
		CheckRedirect: refuseAIProviderRedirects,
	}
	dlClient := &http.Client{
		Transport:     guardedTransport,
		Timeout:       timeout,
		CheckRedirect: validateImageDownloadRedirectForProvider(""),
	}
	return &ColabOneAIProviderClient{
		httpClient:         apiClient,
		downloadHTTPClient: dlClient,
		outboundLogger:     logger,
	}
}

func (c *ColabOneAIProviderClient) doLoggedRequest(ctx context.Context, req *http.Request, endpointLabel string) (*http.Response, error) {
	started := time.Now()
	resp, err := c.httpClient.Do(req.WithContext(ctx))
	err = sanitizeAIProviderRequestError(err, strings.TrimPrefix(req.Header.Get("Authorization"), "Bearer "))
	if c.outboundLogger != nil {
		status := 0
		if resp != nil {
			status = resp.StatusCode
		}
		errStr := ""
		if err != nil {
			errStr = err.Error()
		}
		c.outboundLogger.RecordURL(outboundlog.ColabOneOutboundRecord{
			Component:  "aiprovider",
			Protocol:   "http",
			Method:     req.Method,
			StatusCode: status,
			OK:         err == nil && status >= 200 && status < 300,
			DurationMs: time.Since(started).Milliseconds(),
			Endpoint:   endpointLabel,
			Error:      errStr,
		}, req.URL.String())
	}
	return resp, err
}

// TestConnection verifies credentials and reachability against the configured provider API.
func (c *ColabOneAIProviderClient) TestConnection(ctx context.Context, profile ColabOneAIProviderProfile) (map[string]any, error) {
	valid, err := ValidateColabOneProviderProfile(profile)
	if err != nil {
		return nil, err
	}
	if valid.APIKey == "" && !live.IsColabOneLoopbackURL(valid.BaseURL) {
		return nil, errors.New("请先填写 API Key")
	}

	probeCtx, cancel := context.WithTimeout(ctx, 25*time.Second)
	defer cancel()

	// Try lightweight GET /models first (standard on OpenAI and Volcengine Ark).
	modelsURL := valid.BaseURL + "/models"
	req, err := http.NewRequestWithContext(probeCtx, http.MethodGet, modelsURL, nil)
	if err != nil {
		return nil, err
	}
	if valid.APIKey != "" {
		req.Header.Set("Authorization", "Bearer "+valid.APIKey)
	}
	req.Header.Set("Accept", "application/json")

	started := time.Now()
	resp, err := c.doLoggedRequest(probeCtx, req, valid.ProviderID+".test")
	if err != nil {
		return nil, fmt.Errorf("连接 %s 官方 API 失败：%w", providerDisplayName(valid.ProviderID), err)
	}
	defer resp.Body.Close()
	body, err := readAIProviderResponse(resp.Body, 1<<20)
	if err != nil {
		return nil, fmt.Errorf("读取服务商连接测试响应失败：%w", err)
	}

	if resp.StatusCode >= 200 && resp.StatusCode < 300 {
		return map[string]any{
			"ok":          true,
			"provider_id": valid.ProviderID,
			"latency_ms":  time.Since(started).Milliseconds(),
			"status_code": resp.StatusCode,
		}, nil
	}
	if resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden {
		return nil, fmt.Errorf("%s API Key 无效或无访问权限（HTTP %d）", providerDisplayName(valid.ProviderID), resp.StatusCode)
	}

	// Some compatible endpoints disable /models (404/405); fall back to a tiny chat probe if a text model is configured.
	if (resp.StatusCode == http.StatusNotFound || resp.StatusCode == http.StatusMethodNotAllowed) && valid.TextModel != "" {
		chatBody, _ := json.Marshal(map[string]any{
			"model":                 valid.TextModel,
			"max_completion_tokens": 8,
			"messages": []map[string]string{
				{"role": "user", "content": "ping"},
			},
		})
		chatReq, reqErr := http.NewRequestWithContext(probeCtx, http.MethodPost, valid.BaseURL+"/chat/completions", bytes.NewReader(chatBody))
		if reqErr == nil {
			chatReq.Header.Set("Content-Type", "application/json")
			if valid.APIKey != "" {
				chatReq.Header.Set("Authorization", "Bearer "+valid.APIKey)
			}
			cResp, cErr := c.doLoggedRequest(probeCtx, chatReq, valid.ProviderID+".test_chat")
			if cErr == nil {
				defer cResp.Body.Close()
				cBody, readErr := readAIProviderResponse(cResp.Body, 1<<20)
				if readErr != nil {
					return nil, fmt.Errorf("读取服务商连接测试响应失败：%w", readErr)
				}
				if cResp.StatusCode >= 200 && cResp.StatusCode < 300 {
					return map[string]any{
						"ok":          true,
						"provider_id": valid.ProviderID,
						"latency_ms":  time.Since(started).Milliseconds(),
						"status_code": cResp.StatusCode,
					}, nil
				}
				return nil, formatAPIError(valid.ProviderID, cResp.StatusCode, cBody, valid.APIKey)
			}
			return nil, fmt.Errorf("连接提示词模型测试失败：%w", cErr)
		}
		return nil, reqErr
	}
	return nil, formatAPIError(valid.ProviderID, resp.StatusCode, body, valid.APIKey)
}

// GeneratePrompts calls an OpenAI-compatible Chat Completions endpoint to dynamically
// generate fresh inspiration chips or expand a user idea into structured model/view prompts.
func (c *ColabOneAIProviderClient) GeneratePrompts(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOnePromptGenRequest) (*ColabOnePromptGenResult, error) {
	valid, err := ValidateColabOneProviderProfile(profile)
	if err != nil {
		return nil, err
	}
	if valid.APIKey == "" && !live.IsColabOneLoopbackURL(valid.BaseURL) {
		return nil, errors.New("请先在外部 AI 服务商设置中填写 OpenAI API Key")
	}
	modelName := strings.TrimSpace(valid.TextModel)
	if modelName == "" {
		return nil, errors.New("请先配置该服务商的文本提示词模型")
	}

	mode := strings.ToLower(strings.TrimSpace(req.Mode))
	if mode != "expand" {
		mode = "chips"
	}
	domain := strings.ToLower(strings.TrimSpace(req.Domain))
	if domain != "pose" {
		domain = "model"
	}
	count := req.Count
	if count <= 0 || count > 10 {
		count = 6
	}

	sysPrompt, userPrompt := buildPromptGenMessages(mode, domain, req, count)
	payload := map[string]any{
		"model": modelName,
		"messages": []map[string]string{
			{"role": "system", "content": sysPrompt},
			{"role": "user", "content": userPrompt},
		},
		"response_format": map[string]string{"type": "json_object"},
	}

	rawBody, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	callCtx, cancel := context.WithTimeout(ctx, 45*time.Second)
	defer cancel()

	httpReq, err := http.NewRequestWithContext(callCtx, http.MethodPost, valid.BaseURL+"/chat/completions", bytes.NewReader(rawBody))
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if valid.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+valid.APIKey)
	}

	resp, err := c.doLoggedRequest(callCtx, httpReq, valid.ProviderID+".prompt_gen")
	if err != nil {
		return nil, fmt.Errorf("调用提示词大模型失败：%w", err)
	}
	defer resp.Body.Close()
	respBytes, err := readAIProviderResponse(resp.Body, 4<<20)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, formatAPIError(valid.ProviderID, resp.StatusCode, respBytes, valid.APIKey)
	}

	var chatResp struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.Unmarshal(respBytes, &chatResp); err != nil {
		return nil, fmt.Errorf("解析提示词 API 返回失败：%w", err)
	}
	if len(chatResp.Choices) == 0 {
		return nil, errors.New("提示词 API 未返回有效内容")
	}
	content := extractJSONObject(chatResp.Choices[0].Message.Content)
	if content == "" {
		return nil, errors.New("提示词 API 返回格式不是有效的 JSON")
	}

	if mode == "chips" {
		var parsed struct {
			Chips []string `json:"chips"`
		}
		if err := json.Unmarshal([]byte(content), &parsed); err != nil {
			return nil, fmt.Errorf("解析灵感词 JSON 失败：%w", err)
		}
		cleaned := make([]string, 0, len(parsed.Chips))
		seen := make(map[string]bool)
		for _, previous := range req.Exclude {
			seen[strings.TrimSpace(previous)] = true
		}
		for _, item := range parsed.Chips {
			s := strings.TrimSpace(item)
			if s == "" || seen[s] {
				continue
			}
			seen[s] = true
			cleaned = append(cleaned, s)
			if len(cleaned) >= count {
				break
			}
		}
		if len(cleaned) == 0 {
			return nil, errors.New("大模型未生成可用灵感词，请重试")
		}
		return &ColabOnePromptGenResult{
			Mode:  "chips",
			Chips: cleaned,
			Model: modelName,
		}, nil
	}

	var parsed struct {
		SummaryZh   string            `json:"summary_zh"`
		PromptEn    string            `json:"prompt_en"`
		ViewPrompts map[string]string `json:"view_prompts"`
		SafetyNote  string            `json:"safety_note"`
	}
	if err := json.Unmarshal([]byte(content), &parsed); err != nil {
		return nil, fmt.Errorf("解析扩写提示词 JSON 失败：%w", err)
	}
	promptEn := strings.TrimSpace(parsed.PromptEn)
	if promptEn == "" {
		return nil, errors.New("大模型未返回英文摄影提示词，请重试")
	}
	views := make(map[string]string)
	for _, k := range []string{"front", "side", "back", "closeup", "full_body"} {
		if v := strings.TrimSpace(parsed.ViewPrompts[k]); v != "" {
			views[k] = v
		}
	}
	return &ColabOnePromptGenResult{
		Mode:        "expand",
		SummaryZh:   strings.TrimSpace(parsed.SummaryZh),
		PromptEn:    promptEn,
		ViewPrompts: views,
		SafetyNote:  strings.TrimSpace(parsed.SafetyNote),
		Model:       modelName,
	}, nil
}

// GenerateOrEditImages dispatches text-to-image or multi-reference image editing to
// either OpenAI Official API or Volcengine Ark (Seedream) Official API.
func (c *ColabOneAIProviderClient) GenerateOrEditImages(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest) ([]ColabOneGeneratedImage, error) {
	valid, err := ValidateColabOneProviderProfile(profile)
	if err != nil {
		return nil, err
	}
	if valid.APIKey == "" && !live.IsColabOneLoopbackURL(valid.BaseURL) {
		return nil, fmt.Errorf("请先配置 %s API Key", providerDisplayName(valid.ProviderID))
	}
	prompt := strings.TrimSpace(req.Prompt)
	if prompt == "" {
		return nil, errors.New("图像生成提示词不能为空")
	}
	if utf8.RuneCountInString(prompt) > colabOneAIMaxPromptRunes {
		runes := []rune(prompt)
		prompt = string(runes[:colabOneAIMaxPromptRunes])
	}
	req.Prompt = prompt
	if req.Count <= 0 {
		req.Count = 1
	}
	if req.Count > 4 {
		req.Count = 4
	}
	if strings.TrimSpace(req.Model) == "" {
		req.Model = valid.ImageModel
	}
	for _, ref := range req.References {
		if err := validateGeneratedImage(ref.Data); err != nil {
			return nil, fmt.Errorf("参考图无效：%w", err)
		}
	}

	switch valid.ProviderID {
	case ColabOneProviderVolcengine:
		return c.callVolcengineSeedream(ctx, valid, req)
	case ColabOneProviderOpenAI:
		if len(req.References) > 0 {
			return c.callOpenAIImageEdits(ctx, valid, req)
		}
		return c.callOpenAIImageGenerations(ctx, valid, req)
	default:
		return nil, fmt.Errorf("不支持的图像服务商：%s", valid.ProviderID)
	}
}

func resolveOpenAIImageSize(width, height int) string {
	if width <= 0 || height <= 0 {
		return "1024x1536"
	}
	if width == height {
		return "1024x1024"
	}
	if width > height {
		return "1536x1024"
	}
	return "1024x1536"
}

func resolveOpenAIImageSizeForModel(model string, width, height int) string {
	if strings.HasPrefix(strings.ToLower(strings.TrimSpace(model)), "gpt-image-2") &&
		width > 0 && height > 0 && width <= 3840 && height <= 3840 &&
		width%16 == 0 && height%16 == 0 &&
		width <= height*3 && height <= width*3 &&
		width*height >= 655360 && width*height <= 8294400 {
		return fmt.Sprintf("%dx%d", width, height)
	}
	return resolveOpenAIImageSize(width, height)
}

func resolveVolcengineImageSize(width, height int) string {
	if width >= 512 && height >= 512 && width <= 4096 && height <= 4096 {
		return fmt.Sprintf("%dx%d", width, height)
	}
	return "1728x2304"
}

func isOpenAIModelWithInputFidelity(model string) bool {
	low := strings.ToLower(strings.TrimSpace(model))
	// Official OpenAI contract: gpt-image-1.5 supports input_fidelity="high";
	// gpt-image-2* runs high fidelity natively and rejects input_fidelity with HTTP 400.
	return low == "gpt-image-1" || strings.HasPrefix(low, "gpt-image-1-20") || low == "gpt-image-1.5" || strings.HasPrefix(low, "gpt-image-1.5-")
}

func (c *ColabOneAIProviderClient) callOpenAIImageGenerations(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest) ([]ColabOneGeneratedImage, error) {
	quality := strings.ToLower(strings.TrimSpace(req.Quality))
	if quality != "low" && quality != "medium" && quality != "high" && quality != "auto" {
		quality = "high"
	}
	payload := map[string]any{
		"model":   req.Model,
		"prompt":  req.Prompt,
		"n":       req.Count,
		"size":    resolveOpenAIImageSizeForModel(req.Model, req.Width, req.Height),
		"quality": quality,
	}
	rawBody, err := json.Marshal(payload)
	if err != nil {
		return nil, err
	}
	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, profile.BaseURL+"/images/generations", bytes.NewReader(rawBody))
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if profile.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+profile.APIKey)
	}
	resp, err := c.doLoggedRequest(ctx, httpReq, "openai.images_generations")
	if err != nil {
		return nil, fmt.Errorf("调用 OpenAI 生图接口失败：%w", err)
	}
	defer resp.Body.Close()
	respBytes, err := readAIProviderResponse(resp.Body, colabOneAIMaxJSONBytes)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, formatAPIError(ColabOneProviderOpenAI, resp.StatusCode, respBytes, profile.APIKey)
	}
	return c.decodeImageResponsePayload(ctx, ColabOneProviderOpenAI, profile.BaseURL, respBytes)
}

func (c *ColabOneAIProviderClient) callOpenAIImageEdits(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest) ([]ColabOneGeneratedImage, error) {
	var bodyBuf bytes.Buffer
	writer := multipart.NewWriter(&bodyBuf)

	_ = writer.WriteField("model", req.Model)
	_ = writer.WriteField("prompt", req.Prompt)
	_ = writer.WriteField("n", fmt.Sprintf("%d", req.Count))
	_ = writer.WriteField("size", resolveOpenAIImageSizeForModel(req.Model, req.Width, req.Height))
	quality := strings.ToLower(strings.TrimSpace(req.Quality))
	if quality != "low" && quality != "medium" && quality != "high" && quality != "auto" {
		quality = "high"
	}
	_ = writer.WriteField("quality", quality)
	if isOpenAIModelWithInputFidelity(req.Model) {
		_ = writer.WriteField("input_fidelity", "high")
	}

	refs := req.References
	if len(refs) > 16 {
		return nil, errors.New("OpenAI 每次请求最多支持 16 张参考图")
	}
	fieldName := "image[]"
	if len(refs) == 1 {
		fieldName = "image"
	}
	for i, ref := range refs {
		if len(ref.Data) == 0 {
			continue
		}
		fname := strings.TrimSpace(ref.Filename)
		if fname == "" {
			fname = fmt.Sprintf("ref_%d.png", i+1)
		}
		mimeType := strings.TrimSpace(ref.MIME)
		mimeType = detectImageMIME(ref.Data)
		h := make(textproto.MIMEHeader)
		h.Set("Content-Disposition", fmt.Sprintf(`form-data; name="%s"; filename="%s"`, fieldName, sanitizeMultipartFilename(fname)))
		h.Set("Content-Type", mimeType)
		part, err := writer.CreatePart(h)
		if err != nil {
			return nil, err
		}
		if _, err := part.Write(ref.Data); err != nil {
			return nil, err
		}
	}
	if err := writer.Close(); err != nil {
		return nil, err
	}

	httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, profile.BaseURL+"/images/edits", &bodyBuf)
	if err != nil {
		return nil, err
	}
	httpReq.Header.Set("Content-Type", writer.FormDataContentType())
	if profile.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+profile.APIKey)
	}
	resp, err := c.doLoggedRequest(ctx, httpReq, "openai.images_edits")
	if err != nil {
		return nil, fmt.Errorf("调用 OpenAI 多图编辑接口失败：%w", err)
	}
	defer resp.Body.Close()
	respBytes, err := readAIProviderResponse(resp.Body, colabOneAIMaxJSONBytes)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, formatAPIError(ColabOneProviderOpenAI, resp.StatusCode, respBytes, profile.APIKey)
	}
	return c.decodeImageResponsePayload(ctx, ColabOneProviderOpenAI, profile.BaseURL, respBytes)
}

func (c *ColabOneAIProviderClient) callVolcengineSeedream(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest) ([]ColabOneGeneratedImage, error) {
	results := make([]ColabOneGeneratedImage, 0, req.Count)
	refs := req.References
	if len(refs) > 10 {
		return nil, errors.New("Seedream 每次请求最多支持 10 张参考图，请减少模特、服装或场景参考图")
	}
	var imageDataURLs []string
	for _, ref := range refs {
		if len(ref.Data) == 0 {
			continue
		}
		mimeType := strings.TrimSpace(ref.MIME)
		mimeType = detectImageMIME(ref.Data)
		imageDataURLs = append(imageDataURLs, "data:"+mimeType+";base64,"+base64.StdEncoding.EncodeToString(ref.Data))
	}

	// Volcengine Ark /images/generations outputs 1 image per call cleanly (or sequential batch);
	// issuing Count calls guarantees distinct seeds & predictable per-image results.
	for idx := 0; idx < req.Count; idx++ {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		payload := map[string]any{
			"model":           req.Model,
			"prompt":          req.Prompt,
			"size":            resolveVolcengineImageSize(req.Width, req.Height),
			"response_format": "b64_json",
			"watermark":       false,
		}
		if len(imageDataURLs) == 1 {
			payload["image"] = imageDataURLs[0]
		} else if len(imageDataURLs) > 1 {
			payload["image"] = imageDataURLs
		}

		rawBody, err := json.Marshal(payload)
		if err != nil {
			return nil, err
		}
		httpReq, err := http.NewRequestWithContext(ctx, http.MethodPost, profile.BaseURL+"/images/generations", bytes.NewReader(rawBody))
		if err != nil {
			return nil, err
		}
		httpReq.Header.Set("Content-Type", "application/json")
		if profile.APIKey != "" {
			httpReq.Header.Set("Authorization", "Bearer "+profile.APIKey)
		}
		resp, err := c.doLoggedRequest(ctx, httpReq, "volcengine.images_generations")
		if err != nil {
			return nil, fmt.Errorf("调用字节火山方舟 Seedream 接口失败：%w", err)
		}
		respBytes, readErr := readAIProviderResponse(resp.Body, colabOneAIMaxJSONBytes)
		_ = resp.Body.Close()
		if readErr != nil {
			return nil, readErr
		}
		if resp.StatusCode < 200 || resp.StatusCode >= 300 {
			return nil, formatAPIError(ColabOneProviderVolcengine, resp.StatusCode, respBytes, profile.APIKey)
		}
		imgs, err := c.decodeImageResponsePayload(ctx, ColabOneProviderVolcengine, profile.BaseURL, respBytes)
		if err != nil {
			return nil, err
		}
		results = append(results, imgs...)
	}
	return results, nil
}

func (c *ColabOneAIProviderClient) decodeImageResponsePayload(ctx context.Context, providerID, providerBaseURL string, raw []byte) ([]ColabOneGeneratedImage, error) {
	var parsed struct {
		Data []struct {
			B64JSON       string `json:"b64_json"`
			URL           string `json:"url"`
			RevisedPrompt string `json:"revised_prompt"`
		} `json:"data"`
	}
	if err := json.Unmarshal(raw, &parsed); err != nil {
		return nil, fmt.Errorf("解析 %s 生图返回失败：%w", providerDisplayName(providerID), err)
	}
	if len(parsed.Data) == 0 {
		return nil, fmt.Errorf("%s 未返回任何图像数据", providerDisplayName(providerID))
	}
	out := make([]ColabOneGeneratedImage, 0, len(parsed.Data))
	for _, item := range parsed.Data {
		var imgBytes []byte
		if b64 := strings.TrimSpace(item.B64JSON); b64 != "" {
			if len(b64) > base64.StdEncoding.EncodedLen(colabOneAIMaxImageBytes) {
				return nil, errors.New("生成的图像文件超过 32 MB 上限")
			}
			decoded, err := base64.StdEncoding.DecodeString(b64)
			if err != nil {
				return nil, fmt.Errorf("解码图像 Base64 失败：%w", err)
			}
			imgBytes = decoded
		} else if imgURL := strings.TrimSpace(item.URL); imgURL != "" {
			downloaded, err := c.downloadGeneratedImageURL(ctx, imgURL, providerBaseURL)
			if err != nil {
				return nil, err
			}
			imgBytes = downloaded
		}
		if len(imgBytes) == 0 {
			continue
		}
		if err := validateGeneratedImage(imgBytes); err != nil {
			return nil, err
		}
		mimeType := detectImageMIME(imgBytes)
		ext := extensionForImageMIME(mimeType)
		out = append(out, ColabOneGeneratedImage{
			Data:    imgBytes,
			MIME:    mimeType,
			Ext:     ext,
			Revised: strings.TrimSpace(item.RevisedPrompt),
		})
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("%s 返回的图像数据为空", providerDisplayName(providerID))
	}
	return out, nil
}

func (c *ColabOneAIProviderClient) downloadGeneratedImageURL(ctx context.Context, rawURL, providerBaseURL string) ([]byte, error) {
	cleanURL, err := validateColabOneImageDownloadURLForProvider(rawURL, providerBaseURL)
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, cleanURL, nil)
	if err != nil {
		return nil, err
	}
	started := time.Now()
	baseClient := c.downloadHTTPClient
	if baseClient == nil {
		baseClient = c.httpClient
	}
	client := &http.Client{
		Transport:     baseClient.Transport,
		Timeout:       baseClient.Timeout,
		CheckRedirect: validateImageDownloadRedirectForProvider(providerBaseURL),
	}
	resp, err := client.Do(req.WithContext(ctx))
	err = sanitizeAIProviderRequestError(err)
	if c.outboundLogger != nil {
		status := 0
		if resp != nil {
			status = resp.StatusCode
		}
		errStr := ""
		if err != nil {
			errStr = err.Error()
		}
		c.outboundLogger.RecordURL(outboundlog.ColabOneOutboundRecord{
			Component:  "aiprovider",
			Protocol:   "http",
			Method:     req.Method,
			StatusCode: status,
			OK:         err == nil && status >= 200 && status < 300,
			DurationMs: time.Since(started).Milliseconds(),
			Endpoint:   "aiprovider.image_download",
			Error:      errStr,
		}, req.URL.String())
	}
	if err != nil {
		return nil, fmt.Errorf("下载生成图像失败：%w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("下载生成图像返回异常状态（HTTP %d）", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, colabOneAIMaxImageBytes+1))
	if err != nil {
		return nil, err
	}
	if len(data) > colabOneAIMaxImageBytes {
		return nil, errors.New("生成的图像文件超过 32 MB 上限")
	}
	return data, nil
}

func detectImageMIME(data []byte) string {
	if len(data) >= 8 && bytes.Equal(data[:8], []byte{0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'}) {
		return "image/png"
	}
	if len(data) >= 3 && data[0] == 0xff && data[1] == 0xd8 && data[2] == 0xff {
		return "image/jpeg"
	}
	if len(data) >= 12 && string(data[:4]) == "RIFF" && string(data[8:12]) == "WEBP" {
		return "image/webp"
	}
	return ""
}

func extensionForImageMIME(mimeType string) string {
	switch strings.ToLower(strings.TrimSpace(mimeType)) {
	case "image/jpeg", "image/jpg":
		return "jpg"
	case "image/webp":
		return "webp"
	default:
		return "png"
	}
}

func sanitizeMultipartFilename(name string) string {
	replacer := strings.NewReplacer("\"", "_", "\\", "_", "/", "_", "\r", "_", "\n", "_")
	cleaned := strings.TrimSpace(replacer.Replace(name))
	if cleaned == "" {
		return "reference.png"
	}
	return cleaned
}

func providerDisplayName(providerID string) string {
	switch providerID {
	case ColabOneProviderVolcengine:
		return "字节火山方舟（Seedream）"
	case ColabOneProviderOpenAI:
		return "OpenAI"
	default:
		return providerID
	}
}

func formatAPIError(providerID string, statusCode int, body []byte, secrets ...string) error {
	name := providerDisplayName(providerID)
	var apiErr struct {
		Error struct {
			Message string `json:"message"`
			Type    string `json:"type"`
			Code    any    `json:"code"`
		} `json:"error"`
	}
	msg := ""
	codeStr := ""
	if json.Unmarshal(body, &apiErr) == nil {
		msg = strings.TrimSpace(apiErr.Error.Message)
		if apiErr.Error.Code != nil {
			codeStr = strings.TrimSpace(fmt.Sprintf("%v", apiErr.Error.Code))
		}
	}
	for _, secret := range secrets {
		if secret != "" {
			msg = strings.ReplaceAll(msg, secret, "[REDACTED]")
		}
	}
	low := strings.ToLower(msg + " " + codeStr + " " + apiErr.Error.Type)
	if strings.Contains(low, "safety") ||
		strings.Contains(low, "moderation") ||
		strings.Contains(low, "content_policy") ||
		strings.Contains(low, "sensitive") {
		if providerID == ColabOneProviderOpenAI {
			return fmt.Errorf("OpenAI 安全审核拦截了本次请求（常见于童装/儿童模特或服饰词误杀）。建议切换为「字节火山方舟 Seedream」或「Colab 开源引擎（Qwen-Image-2.1）」重试。原始提示：%s", truncateErr(msg, 180))
		}
		return fmt.Errorf("%s 安全审核拦截了本次请求：%s", name, truncateErr(msg, 180))
	}
	if statusCode == http.StatusUnauthorized || statusCode == http.StatusForbidden {
		return fmt.Errorf("%s API Key 无效或权限不足（HTTP %d）", name, statusCode)
	}
	if statusCode == http.StatusTooManyRequests {
		return fmt.Errorf("%s API 触发频率限制或余额不足（HTTP 429）：%s", name, truncateErr(msg, 180))
	}
	if msg != "" {
		return fmt.Errorf("%s API 请求失败（HTTP %d）：%s", name, statusCode, truncateErr(msg, 220))
	}
	return fmt.Errorf("%s API 请求失败（HTTP %d）", name, statusCode)
}

func truncateErr(s string, maxRunes int) string {
	s = strings.TrimSpace(s)
	runes := []rune(s)
	if len(runes) <= maxRunes {
		return s
	}
	return string(runes[:maxRunes]) + "..."
}

func extractJSONObject(raw string) string {
	trimmed := strings.TrimSpace(raw)
	if strings.HasPrefix(trimmed, "```") {
		if idx := strings.Index(trimmed, "\n"); idx >= 0 {
			trimmed = trimmed[idx+1:]
		}
		trimmed = strings.TrimSuffix(strings.TrimSpace(trimmed), "```")
		trimmed = strings.TrimSpace(trimmed)
	}
	start := strings.IndexByte(trimmed, '{')
	end := strings.LastIndexByte(trimmed, '}')
	if start >= 0 && end > start {
		return trimmed[start : end+1]
	}
	return ""
}

func buildPromptGenMessages(mode, domain string, req ColabOnePromptGenRequest, count int) (string, string) {
	audienceMap := map[string]string{
		"kids_toddler": "2-3岁婴幼童装模特（身高约90-100cm，天真自然）",
		"kids_young":   "4-6岁小童装模特（身高约110-120cm，灵动乖巧）",
		"kids_older":   "7-10岁中大童装模特（身高约130-145cm，清甜阳光）",
		"kids_teen":    "11-14岁少年大童模特（身高约150-162cm，青春时尚）",
		"adult_female": "成年时尚女装模特（20-28岁）",
		"adult_male":   "成年时尚男装模特（22-30岁）",
		"kids_all":     "童装与儿童模特（涵盖幼童/小童/中大童男女童）",
	}
	audDesc := audienceMap[strings.ToLower(strings.TrimSpace(req.Audience))]
	if audDesc == "" {
		audDesc = "覆盖童装儿童模特与成人男女时尚模特"
	}
	styleHint := strings.TrimSpace(req.Style)
	if styleHint == "" {
		styleHint = "不限，多样化商业电商棚拍风格（如江南清甜、韩系买手风、日系森系、新中式国风、欧美杂志画报等）"
	}
	excludeClause := ""
	if len(req.Exclude) > 0 {
		capList := req.Exclude
		if len(capList) > 12 {
			capList = capList[:12]
		}
		excludeClause = "\n避免与以下最近已展示的灵感重复：" + strings.Join(capList, "；")
	}

	if mode == "chips" {
		if domain == "pose" {
			sys := "你是顶级商业服装与童装电商棚拍摄影指导。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出任何额外说明。所有姿势必须适合合法、得体、健康的商业服装与童装棚拍。"
			user := fmt.Sprintf(
				"请随机创作 %d 条彼此风格明显不同的中文棚拍动作与景别灵感短句（每条 14 到 32 个汉字），用于服装换装工作台的文字姿势描述。\n目标人群：%s\n风格方向：%s%s\n要求：每条包含清晰动作、神态与景别（如全身正面、微侧回眸、半身特写等），生动自然可直接用于电商主图或详情页。",
				count, audDesc, styleHint, excludeClause,
			)
			return sys, user
		}
		sys := "你是顶级商业服装与童装选角导演及棚拍摄影师。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出任何额外说明。所有模特描述必须健康得体、完全符合商业童装/成衣电商目录规范，且穿着极简纯色修身打底衣以便后续虚拟换装。"
		user := fmt.Sprintf(
			"请随机创作 %d 条彼此差异化显著、充满新鲜感的中文「AI 模特人设灵感」短句（每条 18 到 38 个汉字）。\n目标人群：%s\n风格方向：%s%s\n要求：每条精准点出年龄感、气质/地域风格、发型、自然表情与纯色极简打底服特征，让人一看就能直接拿来生成专属多视角模特。",
			count, audDesc, styleHint, excludeClause,
		)
		return sys, user
	}

	// Pose expansion is a shot direction, not a replacement model description.
	if domain == "pose" {
		sys := "You are a commercial apparel photography director. Output only JSON with summary_zh (a concise Chinese shot description), prompt_en (an English pose and camera direction), view_prompts (an empty object), and safety_note (an empty string). Preserve the existing subject, age, identity, outfit, and background. Describe only the requested pose, expression, framing, and camera angle; do not invent a new model or change clothing. Keep poses natural and appropriate for the audience."
		user := fmt.Sprintf("请将用户的动作想法专业扩写为摄影姿势 JSON。用户想法：%s\\n目标人群：%s\\n风格：%s", strings.TrimSpace(req.UserInput), audDesc, styleHint)
		return sys, user
	}

	// mode == "expand"
	targetNote := ""
	if strings.Contains(strings.ToLower(req.TargetEngine), "openai") {
		targetNote = "\n特别注意：目标引擎为 OpenAI，请在 prompt_en 中使用明确、专业、得体的商业目录措辞（例如 modest full-coverage everyday cotton basewear, commercial e-commerce apparel catalog lookbook），避免可能引发安全审核误杀的敏感词，并在 safety_note 中给出简短中文提示（如非儿童则留空）。"
	}
	sys := `You are a senior commercial fashion & kidswear casting director and studio photography prompt architect.
Output ONLY a strict JSON object with keys:
{
  "summary_zh": "一段清晰易读的中文模特人设与棚拍定妆描述（30-70字）",
  "prompt_en": "Master photorealistic full-body studio portrait English prompt for Step 1 front hero model anchor",
  "view_prompts": {
    "front": "Front full-body view prompt",
    "side": "Three-quarter 45-degree side full-body view prompt preserving exact identity & height",
    "back": "Complete rear full-body view prompt showing back hairstyle & posture",
    "closeup": "Waist-up / shoulder-up high-detail facial & hairstyle close-up portrait prompt"
  },
  "safety_note": ""
}
Hard rules:
1. Always dress the generated base model in clean, modest, full-coverage minimalist plain solid-color fitted cotton basewear (e.g., plain light-gray crew-neck cotton t-shirt, simple matching straight-leg cotton trousers, clean plain white sneakers) with zero logos, zero busy prints, and zero bulky coats so downstream virtual try-on cleanly replaces garments.
2. Always place the model in a clean minimalist seamless light-gray photography studio cyclorama with soft diffused 45-degree natural window light, accurate natural skin texture, authentic anatomical proportions, five natural fingers, sharp focus, zero text or watermarks.
3. For kidswear models, keep depictions strictly wholesome, natural, joyful, and suitable for legitimate children's apparel e-commerce catalogs.`

	user := fmt.Sprintf(
		"用户想法：%s\n目标人群：%s\n风格倾向：%s%s\n请将其专业扩写为可直接生成高写实多视角定妆模特的 JSON。",
		strings.TrimSpace(req.UserInput), audDesc, styleHint, targetNote,
	)
	return sys, user
}

// BuildColabOneModelViewPrompt builds a reliable English prompt for generating a specific
// turnaround view of a fashion model anchored to an existing front hero photo.
func BuildColabOneModelViewPrompt(basePromptEn, viewRole string, isOpenAI, isQwen21 bool) string {
	refTag := "the reference model photo"
	if isQwen21 {
		refTag = "<image1>"
	}
	base := strings.TrimSpace(basePromptEn)
	if base != "" {
		base = "Subject context: " + base + "\n"
	}
	commonLock := fmt.Sprintf(
		"IDENTITY & STUDIO LOCK (HARD CONSTRAINT): Depict the EXACT same person from %s with 100%% identical face, age appearance, skin tone, hairstyle, head-to-body ratio, height, and minimalist plain solid basewear. "+
			"Keep the exact same seamless light-gray indoor studio cyclorama background and soft diffused 45-degree natural window light. "+
			"Photorealistic commercial e-commerce lookbook photography, sharp focus, natural five-finger anatomy, no text or watermarks.",
		refTag,
	)
	if isOpenAI {
		commonLock += " Wholesome, modest full-coverage commercial apparel catalog studio photography."
	}

	switch strings.ToLower(strings.TrimSpace(viewRole)) {
	case "side":
		return base + "Full-body three-quarter side profile photograph turned 45 degrees to the left, glancing naturally toward the camera with a gentle expression, head-to-toe framing occupying roughly 78% of the frame height so side body silhouette, posture, and hairstyle profile are clearly shown.\n" + commonLock
	case "back":
		return base + "Full-body clean rear-view studio photograph facing completely away from the camera from head to toe, showing the complete back of the hairstyle, neck, shoulders, upright natural posture, and plain solid basewear.\n" + commonLock
	case "closeup":
		return base + "Medium close-up portrait framed from upper chest to top of head, facing the camera directly with soft natural studio lighting, razor-sharp focus on eyes, facial features, natural skin texture, and hairstyle details.\n" + commonLock
	case "full_body":
		return base + "Full-body front three-quarter natural stance shifted slightly to the right with relaxed arms and a warm gentle smile, head-to-toe framing occupying roughly 78% of the frame height showing authentic natural standing proportions.\n" + commonLock
	default:
		if strings.TrimSpace(basePromptEn) != "" {
			return strings.TrimSpace(basePromptEn) + "\nFull-body front-facing commercial studio casting portrait standing naturally centered facing the camera, head-to-toe framing occupying roughly 78% of the frame height, minimalist plain solid fitted cotton basewear, seamless light-gray studio cyclorama with soft diffused natural window light, photorealistic natural skin texture, no text or watermark."
		}
		return "Full-body front-facing commercial studio casting portrait of a natural model wearing modest minimalist plain light-gray cotton crew-neck t-shirt, simple cotton trousers, and clean white sneakers, seamless light-gray photography studio cyclorama with soft diffused 45-degree natural window light, head-to-toe framing occupying 78% of frame height, sharp natural skin texture, no text or watermark."
	}
}

// Validate before persisting or passing provider bytes back to the UI. A CDN error
// document must never be accepted as a generated PNG just because it is non-empty.
func validateGeneratedImage(data []byte) error {
	if len(data) == 0 || len(data) > colabOneAIMaxImageBytes {
		return errors.New("图像数据为空或超过 32 MB 上限")
	}
	if detectImageMIME(data) == "" {
		return errors.New("图像格式无效，仅支持 PNG、JPEG 或 WebP")
	}
	cfg, _, err := image.DecodeConfig(bytes.NewReader(data))
	if err != nil || cfg.Width <= 0 || cfg.Height <= 0 || int64(cfg.Width)*int64(cfg.Height) > 100_000_000 {
		return errors.New("图像内容无效或分辨率超过限制")
	}
	return nil
}

// URL errors include signed CDN query strings. Keep the underlying cause while
// excluding URL credentials and any exact provider key echoed by a transport.
func sanitizeAIProviderRequestError(err error, secrets ...string) error {
	if err == nil {
		return nil
	}
	var urlErr *url.Error
	if errors.As(err, &urlErr) {
		err = urlErr.Err
	}
	message := err.Error()
	for _, secret := range secrets {
		if secret != "" {
			message = strings.ReplaceAll(message, secret, "[REDACTED]")
		}
	}
	return &colabOneAIRequestError{message: message, cause: err}
}

type colabOneAIRequestError struct {
	message string
	cause   error
}

func (e *colabOneAIRequestError) Error() string { return e.message }
func (e *colabOneAIRequestError) Unwrap() error { return e.cause }

func readAIProviderResponse(reader io.Reader, limit int64) ([]byte, error) {
	data, err := io.ReadAll(io.LimitReader(reader, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > limit {
		return nil, errors.New("服务商响应超过大小限制")
	}
	return data, nil
}
