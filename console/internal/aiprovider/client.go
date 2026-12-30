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
	"sync"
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
		return nil, fmt.Errorf("请先在外部 AI 服务商设置中填写 %s API Key", providerDisplayName(valid.ProviderID))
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
	switch domain {
	case "pose", "anime_character", "anime_scene", "anime_prop", "anime_story":
	default:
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
	callCtx, cancel := context.WithTimeout(ctx, 90*time.Second)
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
		PromptZh    string            `json:"prompt_zh"`
		PromptEn    string            `json:"prompt_en"`
		ViewPrompts map[string]string `json:"view_prompts"`
		SafetyNote  string            `json:"safety_note"`
	}
	if err := json.Unmarshal([]byte(content), &parsed); err != nil {
		return nil, fmt.Errorf("解析扩写提示词 JSON 失败：%w", err)
	}
	expandedPrompt := strings.TrimSpace(parsed.PromptZh)
	if expandedPrompt == "" {
		expandedPrompt = strings.TrimSpace(parsed.PromptEn)
	}
	if expandedPrompt == "" {
		expandedPrompt = strings.TrimSpace(parsed.SummaryZh)
	}
	if expandedPrompt == "" {
		return nil, errors.New("大模型未返回扩写提示词，请重试")
	}
	isAnimeDomain := strings.HasPrefix(domain, "anime_")
	views := make(map[string]string)
	allowedViewKeys := []string{"front", "side", "back", "closeup", "full_body"}
	if isAnimeDomain {
		allowedViewKeys = []string{
			"front", "side", "back", "closeup",
			"expression_happy", "expression_angry", "expression_sad",
			"scene_wide", "prop_main", "prop_detail",
		}
	}
	for _, k := range allowedViewKeys {
		if v := strings.TrimSpace(parsed.ViewPrompts[k]); v != "" {
			views[k] = v
		}
	}
	outPromptEn := expandedPrompt
	if isAnimeDomain && strings.TrimSpace(parsed.PromptEn) != "" {
		outPromptEn = strings.TrimSpace(parsed.PromptEn)
	}
	return &ColabOnePromptGenResult{
		Mode:        "expand",
		SummaryZh:   strings.TrimSpace(parsed.SummaryZh),
		PromptZh:    expandedPrompt,
		PromptEn:    outPromptEn,
		ViewPrompts: views,
		SafetyNote:  strings.TrimSpace(parsed.SafetyNote),
		Model:       modelName,
	}, nil
}

// ChatCompleteJSON calls the configured OpenAI-compatible chat completions endpoint
// and returns the extracted JSON object string along with the model identifier.
func (c *ColabOneAIProviderClient) ChatCompleteJSON(ctx context.Context, profile ColabOneAIProviderProfile, systemPrompt, userPrompt string, endpointLabel string) (string, string, error) {
	return c.chatCompleteJSON(ctx, profile, systemPrompt, strings.TrimSpace(userPrompt), endpointLabel)
}

// ChatCompleteVisionJSON labels each inline image with its role. Never send external URLs.
func (c *ColabOneAIProviderClient) ChatCompleteVisionJSON(ctx context.Context, profile ColabOneAIProviderProfile, systemPrompt, userPrompt string, refs []ColabOneReferenceImage, endpointLabel string) (string, string, error) {
	if len(refs) == 0 {
		return "", "", errors.New("请先上传要分析的画面")
	}
	content := []map[string]any{{"type": "text", "text": strings.TrimSpace(userPrompt)}}
	for _, ref := range refs {
		if len(ref.Data) == 0 || (ref.MIME != "image/jpeg" && ref.MIME != "image/png" && ref.MIME != "image/webp") {
			return "", "", errors.New("不支持的画面格式")
		}
		if ref.Role != "" {
			content = append(content, map[string]any{"type": "text", "text": ref.Role})
		}
		content = append(content, map[string]any{"type": "image_url", "image_url": map[string]string{
			"url": "data:" + ref.MIME + ";base64," + base64.StdEncoding.EncodeToString(ref.Data),
		}})
	}
	return c.chatCompleteJSON(ctx, profile, systemPrompt, content, endpointLabel)
}

func (c *ColabOneAIProviderClient) chatCompleteJSON(ctx context.Context, profile ColabOneAIProviderProfile, systemPrompt string, content any, endpointLabel string) (string, string, error) {
	valid, err := ValidateColabOneProviderProfile(profile)
	if err != nil {
		return "", "", err
	}
	if valid.APIKey == "" && !live.IsColabOneLoopbackURL(valid.BaseURL) {
		return "", "", errors.New("请先在外部 AI 服务商设置中填写 API Key")
	}
	modelName := strings.TrimSpace(valid.TextModel)
	if modelName == "" {
		return "", "", errors.New("请先配置该服务商的文本模型")
	}
	payload := map[string]any{
		"model": modelName,
		"messages": []map[string]any{
			{"role": "system", "content": strings.TrimSpace(systemPrompt)},
			{"role": "user", "content": content},
		},
		"response_format": map[string]string{"type": "json_object"},
	}
	rawBody, err := json.Marshal(payload)
	if err != nil {
		return "", "", err
	}
	callCtx, cancel := context.WithTimeout(ctx, 120*time.Second)
	defer cancel()

	httpReq, err := http.NewRequestWithContext(callCtx, http.MethodPost, valid.BaseURL+"/chat/completions", bytes.NewReader(rawBody))
	if err != nil {
		return "", "", err
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if valid.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+valid.APIKey)
	}
	label := strings.TrimSpace(endpointLabel)
	if label == "" {
		label = valid.ProviderID + ".chat_json"
	}
	resp, err := c.doLoggedRequest(callCtx, httpReq, label)
	if err != nil {
		return "", "", fmt.Errorf("调用 AI 导演大模型失败：%w", err)
	}
	defer resp.Body.Close()
	respBytes, err := readAIProviderResponse(resp.Body, 4<<20)
	if err != nil {
		return "", "", err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return "", "", formatAPIError(valid.ProviderID, resp.StatusCode, respBytes, valid.APIKey)
	}
	var chatResp struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
	}
	if err := json.Unmarshal(respBytes, &chatResp); err != nil {
		return "", "", fmt.Errorf("解析 AI 导演返回失败：%w", err)
	}
	if len(chatResp.Choices) == 0 {
		return "", "", errors.New("AI 导演未返回有效内容")
	}
	extracted := extractJSONObject(chatResp.Choices[0].Message.Content)
	if extracted == "" {
		return "", "", errors.New("AI 导演返回内容不包含有效 JSON")
	}
	return extracted, modelName, nil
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

func normalizeOpenAIImageQuality(model, raw string) string {
	lowModel := strings.ToLower(strings.TrimSpace(model))
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "low", "medium", "high", "auto":
		return strings.ToLower(strings.TrimSpace(raw))
	case "xhigh", "max":
		if strings.HasPrefix(lowModel, "gpt-image-2") {
			return strings.ToLower(strings.TrimSpace(raw))
		}
		return "high"
	default:
		return "high"
	}
}

type openAIImageCallError struct {
	statusCode int
	rawBody    []byte
	err        error
}

func (e *openAIImageCallError) Error() string { return e.err.Error() }
func (e *openAIImageCallError) Unwrap() error { return e.err }

func isOpenAISingleImageOnlyModel(model string) bool {
	return strings.Contains(strings.ToLower(strings.TrimSpace(model)), "dall-e-3")
}

func isOpenAIUnsupportedBatchError(model string, statusCode int, body []byte) bool {
	if statusCode != http.StatusBadRequest && statusCode != http.StatusUnprocessableEntity {
		return false
	}
	lowBody := strings.ToLower(string(body))
	if strings.Contains(lowBody, "safety") ||
		strings.Contains(lowBody, "moderation") ||
		strings.Contains(lowBody, "content_policy") ||
		strings.Contains(lowBody, "sensitive") ||
		strings.Contains(lowBody, "api key") ||
		strings.Contains(lowBody, "credential") {
		return false
	}
	if isOpenAISingleImageOnlyModel(model) {
		return true
	}
	return strings.Contains(lowBody, "n=1") ||
		strings.Contains(lowBody, "n must be") ||
		strings.Contains(lowBody, "must be <= 1") ||
		strings.Contains(lowBody, "only 1 image") ||
		strings.Contains(lowBody, "one image") ||
		strings.Contains(lowBody, "single image") ||
		strings.Contains(lowBody, `"param":"n"`) ||
		strings.Contains(lowBody, `"param": "n"`) ||
		strings.Contains(lowBody, "parameter n") ||
		strings.Contains(lowBody, `"n"`) ||
		strings.Contains(lowBody, "`n`") ||
		strings.Contains(lowBody, "'n'")
}

// executeOpenAIImageBatch sends a native batched n=Count request first so standard
// OpenAI endpoints return all candidates in a single round-trip, and automatically
// tops up remaining images with bounded-concurrency n=1 calls when an OpenAI-compatible
// gateway or model silently caps responses to fewer than Count images or rejects n>1.
func executeOpenAIImageBatch(
	ctx context.Context,
	model string,
	count int,
	singleCall func(callCtx context.Context, n int) ([]ColabOneGeneratedImage, error),
) ([]ColabOneGeneratedImage, error) {
	unwrapErr := func(err error) error {
		var callErr *openAIImageCallError
		if errors.As(err, &callErr) && callErr.err != nil {
			return callErr.err
		}
		return err
	}
	if count <= 1 {
		imgs, err := singleCall(ctx, 1)
		return imgs, unwrapErr(err)
	}

	results := make([]ColabOneGeneratedImage, 0, count)
	if !isOpenAISingleImageOnlyModel(model) {
		firstImgs, err := singleCall(ctx, count)
		if err != nil {
			var callErr *openAIImageCallError
			if !errors.As(err, &callErr) || !isOpenAIUnsupportedBatchError(model, callErr.statusCode, callErr.rawBody) {
				return nil, unwrapErr(err)
			}
		} else {
			if len(firstImgs) >= count {
				return firstImgs[:count], nil
			}
			results = append(results, firstImgs...)
		}
	}

	remaining := count - len(results)
	if remaining <= 0 {
		return results[:count], nil
	}

	type slotResult struct {
		imgs []ColabOneGeneratedImage
		err  error
	}
	slots := make([]slotResult, remaining)
	maxWorkers := 2
	if remaining < maxWorkers {
		maxWorkers = remaining
	}
	sem := make(chan struct{}, maxWorkers)
	var wg sync.WaitGroup
	for i := 0; i < remaining; i++ {
		if ctx.Err() != nil {
			break
		}
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			select {
			case sem <- struct{}{}:
				defer func() { <-sem }()
			case <-ctx.Done():
				slots[idx] = slotResult{err: ctx.Err()}
				return
			}
			if ctx.Err() != nil {
				slots[idx] = slotResult{err: ctx.Err()}
				return
			}
			imgs, callErr := singleCall(ctx, 1)
			slots[idx] = slotResult{imgs: imgs, err: unwrapErr(callErr)}
		}(i)
	}
	wg.Wait()
	if errors.Is(ctx.Err(), context.Canceled) {
		return nil, ctx.Err()
	}

	var firstErr error
	for _, slot := range slots {
		if slot.err != nil && firstErr == nil {
			firstErr = slot.err
		}
		for _, img := range slot.imgs {
			if len(results) >= count {
				break
			}
			results = append(results, img)
		}
	}
	if len(results) == 0 {
		if ctx.Err() != nil {
			return nil, ctx.Err()
		}
		if firstErr != nil {
			return nil, firstErr
		}
		return nil, errors.New("OpenAI 未返回任何图像数据")
	}
	return results, nil
}

func (c *ColabOneAIProviderClient) callOpenAIImageGenerations(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest) ([]ColabOneGeneratedImage, error) {
	return executeOpenAIImageBatch(ctx, req.Model, req.Count, func(callCtx context.Context, n int) ([]ColabOneGeneratedImage, error) {
		return c.callOpenAIImageGenerationsOnce(callCtx, profile, req, n)
	})
}

func (c *ColabOneAIProviderClient) callOpenAIImageGenerationsOnce(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest, n int) ([]ColabOneGeneratedImage, error) {
	quality := normalizeOpenAIImageQuality(req.Model, req.Quality)
	payload := map[string]any{
		"model":   req.Model,
		"prompt":  req.Prompt,
		"n":       n,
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
		return nil, &openAIImageCallError{
			statusCode: resp.StatusCode,
			rawBody:    respBytes,
			err:        formatAPIError(ColabOneProviderOpenAI, resp.StatusCode, respBytes, profile.APIKey),
		}
	}
	return c.decodeImageResponsePayload(ctx, ColabOneProviderOpenAI, profile.BaseURL, respBytes)
}

func (c *ColabOneAIProviderClient) callOpenAIImageEdits(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest) ([]ColabOneGeneratedImage, error) {
	if len(req.References) > 16 {
		return nil, errors.New("OpenAI 每次请求最多支持 16 张参考图")
	}
	if len(req.Mask) > 0 {
		if err := validateGeneratedImage(req.Mask); err != nil {
			return nil, fmt.Errorf("编辑蒙版图像无效：%w", err)
		}
		if detectImageMIME(req.Mask) != "image/png" {
			return nil, errors.New("OpenAI 局部编辑蒙版必须为带透明通道的 PNG 图片")
		}
	}
	return executeOpenAIImageBatch(ctx, req.Model, req.Count, func(callCtx context.Context, n int) ([]ColabOneGeneratedImage, error) {
		return c.callOpenAIImageEditsOnce(callCtx, profile, req, n)
	})
}

func (c *ColabOneAIProviderClient) callOpenAIImageEditsOnce(ctx context.Context, profile ColabOneAIProviderProfile, req ColabOneImageGenRequest, n int) ([]ColabOneGeneratedImage, error) {
	var bodyBuf bytes.Buffer
	writer := multipart.NewWriter(&bodyBuf)

	_ = writer.WriteField("model", req.Model)
	_ = writer.WriteField("prompt", req.Prompt)
	_ = writer.WriteField("n", fmt.Sprintf("%d", n))
	_ = writer.WriteField("size", resolveOpenAIImageSizeForModel(req.Model, req.Width, req.Height))
	quality := normalizeOpenAIImageQuality(req.Model, req.Quality)
	_ = writer.WriteField("quality", quality)
	if isOpenAIModelWithInputFidelity(req.Model) {
		_ = writer.WriteField("input_fidelity", "high")
	}

	refs := req.References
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
	if len(req.Mask) > 0 {
		maskName := strings.TrimSpace(req.MaskFilename)
		if maskName == "" {
			maskName = "mask.png"
		}
		mh := make(textproto.MIMEHeader)
		mh.Set("Content-Disposition", fmt.Sprintf(`form-data; name="mask"; filename="%s"`, sanitizeMultipartFilename(maskName)))
		mh.Set("Content-Type", "image/png")
		mpart, err := writer.CreatePart(mh)
		if err != nil {
			return nil, err
		}
		if _, err := mpart.Write(req.Mask); err != nil {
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
		return nil, &openAIImageCallError{
			statusCode: resp.StatusCode,
			rawBody:    respBytes,
			err:        formatAPIError(ColabOneProviderOpenAI, resp.StatusCode, respBytes, profile.APIKey),
		}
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

func buildAnimePromptGenMessages(mode, domain string, req ColabOnePromptGenRequest, count int, excludeClause string) (string, string) {
	animeStyleDesc := "日系 2D 赛璐璐番剧画风（锐利干净的二次元线稿、明快平涂色块、清晰阴影层次）"
	if strings.EqualFold(strings.TrimSpace(req.Style), "cn_cinematic") {
		animeStyleDesc = "国漫电影 2D 厚涂光影画风（精致插画级笔触、电影氛围打光、丰富色彩层次）"
	}
	archetypeMap := map[string]string{
		"shonen":  "热血少年主角",
		"heroine": "高颜值二次元少女",
		"guofeng": "国风古装仙侠角色",
		"cyber":   "赛博都市/科幻角色",
		"mystery": "高冷御姐/气场反派",
		"cute":    "元气萌系/治愈角色",
	}
	archetypeDesc := archetypeMap[strings.ToLower(strings.TrimSpace(req.Audience))]
	if archetypeDesc == "" {
		archetypeDesc = "不限题材（覆盖热血少年、高颜少女、古风仙侠、赛博都市、学院治愈等多样二次元人设）"
	}

	if mode == "chips" {
		directionClause := ""
		if dir := strings.TrimSpace(req.UserInput); dir != "" {
			directionClause = "\n用户指定方向与关键词（必须严格遵循并围绕其发散创作）：" + dir
		}
		switch domain {
		case "anime_scene":
			sys := "你是顶级 2D 动漫美术指导与场景概念设计师。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出额外解释。"
			user := fmt.Sprintf(
				"请创作 %d 条画面感极强、风格各异的中文「2D 动漫场景背景」灵感短句（每条 18 到 40 个汉字）。\n目标画风：%s%s%s\n要求：点出时间光影、建筑/自然环境、天气氛围与色彩基调，适合直接拿来画 2D 动漫空镜或背景图（不要描写人物）。",
				count, animeStyleDesc, directionClause, excludeClause,
			)
			return sys, user
		case "anime_prop":
			sys := "你是顶级 2D 动漫道具与武器概念设计师。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出额外解释。"
			user := fmt.Sprintf(
				"请创作 %d 条辨识度极高的中文「2D 动漫关键道具/武器」设定灵感短句（每条 16 到 36 个汉字）。\n目标画风：%s%s%s\n要求：写清材质、造型轮廓、核心配色与发光/符文细节，适合直接生成干净背景的道具定妆图。",
				count, animeStyleDesc, directionClause, excludeClause,
			)
			return sys, user
		case "anime_story":
			sys := "你是顶级 2D 动漫编剧与分镜导演。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出额外解释。"
			user := fmt.Sprintf(
				"请创作 %d 条精彩有画面感的中文「2D 动漫/漫剧短剧情大纲」灵感（每条 38 到 75 个汉字）。\n目标画风：%s%s%s\n要求：包含具体场景、出场人物冲突/情绪转折和一个燃点或治愈高潮，适合直接交给 AI 导演拆成 4 到 6 个分镜。",
				count, animeStyleDesc, directionClause, excludeClause,
			)
			return sys, user
		default: // anime_character
			sys := "你是顶级 2D 动漫人设原画师与角色总设计。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出额外解释。所有角色设定必须健康积极、辨识度极强，适合绘制多视角 2D 动漫角色定妆照。"
			user := fmt.Sprintf(
				"请随机创作 %d 条彼此差异显著、视觉记忆点强的中文「2D 动漫角色外貌与服装人设」灵感短句（每条 20 到 42 个汉字）。\n角色类型偏好：%s\n目标画风：%s%s%s\n要求：每条包含「发型发色、瞳色神态、标志性服装配色与小配饰/武器」，让人一眼爱上并可直接用于生成 2D 动漫定妆照。",
				count, archetypeDesc, animeStyleDesc, directionClause, excludeClause,
			)
			return sys, user
		}
	}

	// mode == "expand"
	switch domain {
	case "anime_scene":
		sys := `你是顶级 2D 动漫背景美术总监。请仅输出严格合法的 JSON 对象，包含：
{
  "summary_zh": "简短易记的中文场景名（6-16字）",
  "prompt_zh": "完整精致的简体中文 2D 动漫场景背景描述（70-150字，不含人物）",
  "prompt_en": "Concise high-precision English 2D anime background art prompt (no characters, clean 2D anime painting)",
  "view_prompts": {
    "scene_wide": "全景 2D 动漫背景主视图英文提示词"
  },
  "safety_note": ""
}`
		user := fmt.Sprintf("用户场景想法：%s\n目标画风：%s\n请忠实保留核心意象，扩写为可直接生成 2D 动漫背景定妆图的中英双语 JSON。", strings.TrimSpace(req.UserInput), animeStyleDesc)
		return sys, user
	case "anime_prop":
		sys := `你是顶级 2D 动漫道具原画师。请仅输出严格合法的 JSON 对象，包含：
{
  "summary_zh": "简短易记的中文道具名（6-14字）",
  "prompt_zh": "完整精致的简体中文 2D 动漫道具设定描述（60-130字，纯色简洁背景）",
  "prompt_en": "Concise high-precision English 2D anime prop design sheet prompt on clean neutral studio background",
  "view_prompts": {
    "prop_main": "道具主视图英文提示词",
    "prop_detail": "道具局部纹饰与材质特写英文提示词"
  },
  "safety_note": ""
}`
		user := fmt.Sprintf("用户道具想法：%s\n目标画风：%s\n请忠实保留核心意象，扩写为可直接生成 2D 动漫道具定妆图的中英双语 JSON。", strings.TrimSpace(req.UserInput), animeStyleDesc)
		return sys, user
	default: // anime_character
		sys := `你是顶级 2D 动漫角色原画总监，擅长设计极具辨识度的二次元角色定妆三视图与表情表。
请仅输出严格合法的 JSON 对象，包含以下键：
{
  "summary_zh": "简短有记忆点的中文角色名与称号（6-16字，如：林渊 · 银发剑士）",
  "prompt_zh": "完整精致的简体中文 2D 动漫角色外貌与服装全身定妆设定（80-160字），清晰涵盖发型发色、五官瞳色、体型气质、服装层次配色与标志配饰，强调纯色干净背景、纯 2D 手绘动漫质感（绝非 3D 渲染）",
  "prompt_en": "Clean, vivid English 2D anime character design sheet prompt matching the exact Chinese design (strictly 2D hand-drawn anime style, clean neutral studio background, full-body front standing pose, no 3D render)",
  "view_prompts": {
    "front": "Full-body front standing character sheet prompt in English",
    "side": "45-degree three-quarter side profile full-body view keeping exact same character hair and outfit",
    "back": "Complete rear back full-body view showing back hairstyle and outfit details",
    "expression_happy": "Bust close-up portrait of the exact same character with a warm bright joyful smile",
    "expression_angry": "Bust close-up portrait of the exact same character with fierce determined battle gaze",
    "expression_sad": "Bust close-up portrait of the exact same character with gentle melancholic expression"
  },
  "safety_note": ""
}`
		user := fmt.Sprintf("用户角色想法：%s\n角色类型：%s\n目标画风：%s\n请保留用户全部设定亮点，扩写为稳定出图的 2D 动漫角色多视角定妆 JSON。", strings.TrimSpace(req.UserInput), archetypeDesc, animeStyleDesc)
		return sys, user
	}
}

func buildPromptGenMessages(mode, domain string, req ColabOnePromptGenRequest, count int) (string, string) {
	excludeClause := ""
	if len(req.Exclude) > 0 {
		capList := req.Exclude
		if len(capList) > 12 {
			capList = capList[:12]
		}
		excludeClause = "\n避免与以下最近已展示的灵感重复：" + strings.Join(capList, "；")
	}
	if strings.HasPrefix(domain, "anime_") {
		return buildAnimePromptGenMessages(mode, domain, req, count, excludeClause)
	}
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

	if mode == "chips" {
		directionClause := ""
		if dir := strings.TrimSpace(req.UserInput); dir != "" {
			directionClause = "\n用户指定方向与关键词（必须严格遵循并围绕其发散创作）：" + dir
		}
		if domain == "pose" {
			sys := "你是顶级商业服装与童装电商棚拍摄影指导。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出任何额外说明。所有姿势必须适合合法、得体、健康的商业服装与童装棚拍。"
			user := fmt.Sprintf(
				"请随机创作 %d 条彼此风格明显不同的中文棚拍动作与景别灵感短句（每条 14 到 32 个汉字），用于服装换装工作台的文字姿势描述。\n目标人群：%s\n风格方向：%s%s%s\n要求：每条包含清晰动作、神态与景别（如全身正面、微侧回眸、半身特写等），生动自然可直接用于电商主图或详情页。",
				count, audDesc, styleHint, directionClause, excludeClause,
			)
			return sys, user
		}
		sys := "你是顶级商业服装与童装选角导演及棚拍摄影师。请严格输出合法 JSON 对象，格式为 {\"chips\": [\"...\", ...]}，不要输出任何额外说明。所有模特描述必须健康得体、完全符合商业童装/成衣电商目录规范，且穿着极简纯色修身打底衣以便后续虚拟换装。"
		user := fmt.Sprintf(
			"请随机创作 %d 条彼此差异化显著、充满新鲜感的中文「AI 模特人设灵感」短句（每条 18 到 38 个汉字）。\n目标人群：%s\n风格方向：%s%s%s\n要求：每条精准点出年龄感、气质/地域风格、发型、自然表情与纯色极简打底服特征，让人一看就能直接拿来生成专属多视角模特。",
			count, audDesc, styleHint, directionClause, excludeClause,
		)
		return sys, user
	}

	// Pose expansion is a shot direction, not a replacement model description.
	if domain == "pose" {
		sys := `你是资深商业服装与童装棚拍摄影导演。请仅输出严格合法的 JSON 对象，包含以下键：
{
  "summary_zh": "简短中文姿势与景别标题（12-24字）",
  "prompt_zh": "完整专业的简体中文棚拍动作、神态、景别与机位调度描述（60-140字）",
  "view_prompts": {},
  "safety_note": ""
}
硬性规则：
1. 必须保持原有模特人物、年龄、身份、当前服装与棚拍背景完全不变，只扩写姿势动作、表情神态、构图景别和相机机位，不要捏造新模特或更换衣服。
2. 所有字段必须全部使用自然流畅的简体中文，严禁输出英文段落或中英混杂。
3. 动作必须健康得体，完全适合商业服装与童装电商棚拍。`
		user := fmt.Sprintf("请将用户的动作想法专业扩写为纯中文摄影姿势 JSON。用户想法：%s\n目标人群：%s\n风格：%s", strings.TrimSpace(req.UserInput), audDesc, styleHint)
		return sys, user
	}

	// mode == "expand"
	targetNote := ""
	if strings.Contains(strings.ToLower(req.TargetEngine), "openai") {
		targetNote = "\n特别注意：目标引擎为 OpenAI，请在 prompt_zh 中使用明确、专业、得体的商业服装电商目录中文措辞（强调日常得体全覆盖纯棉圆领打底服、商业电商棚拍画册），避免容易触发安全审核误杀的敏感表述，并在 safety_note 中按需给出简短中文提示（如无需提示则留空）。"
	}
	sys := `你是资深商业服装与童装选角导演及棚拍摄影提示词专家。
请仅输出严格合法的 JSON 对象，包含以下键：
{
  "summary_zh": "简短易读的中文模特简称（12-26字，适合作为模特库名称）",
  "prompt_zh": "完整专业的简体中文正面全身棚拍定妆主提示词（120-240字），可直接用于第1步生成正面定妆锚点图",
  "view_prompts": {
    "front": "正面全身棚拍定妆中文提示词",
    "side": "45度微侧全身棚拍中文提示词，严格保持同一人物面容、年龄与身高比例",
    "back": "完整背面全身棚拍中文提示词，清晰展示背部发型、肩颈与自然站姿",
    "closeup": "肩部以上中近景面部与发型高清特写中文提示词"
  },
  "safety_note": ""
}
硬性规则：
1. 所有提示词（summary_zh、prompt_zh、view_prompts 的全部视角）必须全部使用纯简体中文专业摄影描述，严禁输出英文句子或中英混杂。
2. 必须为模特安排干净得体、极简纯色无标、修身合体的日常纯棉打底套装（例如纯浅灰或纯白圆领纯棉长袖/短袖打底衫、同色系简约直筒纯棉长裤、干净纯白运动鞋），无Logo、无花哨印花、无厚重外套，便于后续虚拟换装精准替换服装。
3. 必须置于极简无接缝浅灰摄影棚弧形背景，45度柔和自然窗光，真实自然肌肤纹理、真实人体比例与清晰自然的五根手指，85mm全画幅人像镜头的商业电商画册超清质感，无文字、无水印。
4. 如涉及童装模特，神态与着装必须严格健康自然、天真阳光，完全符合正规童装电商目录规范。`

	user := fmt.Sprintf(
		"用户原版描述：%s\n目标人群：%s\n风格倾向：%s%s\n请在忠实保留用户原版人物设定的基础上，专业扩写为纯中文的多视角高写实商业棚拍定妆 JSON。",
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

// URL errors include signed CDN query strings. Keep safe sentinel classification
// (context.Canceled, context.DeadlineExceeded) while excluding URL credentials
// and any exact provider key echoed by a transport.
func sanitizeAIProviderRequestError(err error, secrets ...string) error {
	if err == nil {
		return nil
	}
	isCanceled := errors.Is(err, context.Canceled)
	isDeadline := errors.Is(err, context.DeadlineExceeded)

	cur := err
	for depth := 0; depth < 16 && cur != nil; depth++ {
		var urlErr *url.Error
		if !errors.As(cur, &urlErr) || urlErr == nil {
			break
		}
		if urlErr.Err == nil {
			if op := strings.TrimSpace(urlErr.Op); op != "" {
				cur = errors.New(op + " failed")
			} else {
				cur = errors.New("request failed")
			}
			break
		}
		cur = urlErr.Err
	}
	message := "request failed"
	if cur != nil {
		message = cur.Error()
	}
	for _, secret := range secrets {
		if secret != "" {
			message = strings.ReplaceAll(message, secret, "[REDACTED]")
		}
	}
	var safeCause error
	switch {
	case isCanceled:
		safeCause = context.Canceled
	case isDeadline:
		safeCause = context.DeadlineExceeded
	}
	return &colabOneAIRequestError{message: message, cause: safeCause}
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
