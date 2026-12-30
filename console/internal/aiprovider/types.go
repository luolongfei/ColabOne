// Package aiprovider implements ColabOne's desktop-native official third-party AI
// provider adapters (OpenAI Official API and Volcengine Ark / Seedream Official API)
// for dynamic prompt generation, multi-view AI model synthesis, and direct virtual try-on
// without requiring a remote Colab GPU runtime.
package aiprovider

import (
	"errors"
	"fmt"
	"net/netip"
	"net/url"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/live"
)

const (
	// ColabOneProviderOpenAI identifies the OpenAI official API (and compatible endpoints).
	ColabOneProviderOpenAI = "openai"
	// ColabOneProviderVolcengine identifies ByteDance Volcengine Ark (Seedream) official API.
	ColabOneProviderVolcengine = "volcengine"

	// ColabOneDefaultOpenAIBaseURL is the canonical OpenAI API v1 base URL.
	ColabOneDefaultOpenAIBaseURL = "https://api.openai.com/v1"
	// ColabOneDefaultOpenAITextModel is the default flagship OpenAI reasoning/prompt model.
	ColabOneDefaultOpenAITextModel = "gpt-6.3-astra"
	// ColabOneDefaultOpenAIImageModel is the default OpenAI image generation/editing model.
	ColabOneDefaultOpenAIImageModel = "gpt-image-2"

	// ColabOneDefaultVolcengineBaseURL is the canonical Volcengine Ark v3 base URL.
	ColabOneDefaultVolcengineBaseURL = "https://ark.cn-beijing.volces.com/api/v3"
	// ColabOneDefaultVolcengineImageModel is the default Seedream model ID on Volcengine Ark.
	ColabOneDefaultVolcengineImageModel = "doubao-seedream-5-5-261028"

	colabOneAIMaxURLRunes    = 512
	colabOneAIMaxSecretRunes = 512
	colabOneAIMaxModelRunes  = 160
	colabOneAIMaxPromptRunes = 8000
	colabOneAIMaxImageBytes  = 32 * 1024 * 1024 // 32 MiB per generated/downloaded image
	colabOneAIMaxJSONBytes   = 64 * 1024 * 1024 // 64 MiB max JSON response (multi-image b64)
)

var colabOneAINonGlobalPrefixes = []netip.Prefix{
	netip.MustParsePrefix("0.0.0.0/8"),
	netip.MustParsePrefix("100.64.0.0/10"),
	netip.MustParsePrefix("192.0.0.0/24"),
	netip.MustParsePrefix("192.0.2.0/24"),
	netip.MustParsePrefix("198.18.0.0/15"),
	netip.MustParsePrefix("198.51.100.0/24"),
	netip.MustParsePrefix("203.0.113.0/24"),
	netip.MustParsePrefix("240.0.0.0/4"),
	netip.MustParsePrefix("64:ff9b::/96"),
	netip.MustParsePrefix("64:ff9b:1::/48"),
	netip.MustParsePrefix("100::/64"),
	netip.MustParsePrefix("2001::/32"),
	netip.MustParsePrefix("2001:2::/48"),
	netip.MustParsePrefix("2001:db8::/32"),
	netip.MustParsePrefix("2002::/16"),
	netip.MustParsePrefix("fec0::/10"),
}

var colabOneAIBlockedMetadataHosts = map[string]bool{
	"metadata.google.internal": true,
	"metadata.goog":            true,
	"instance-data":            true,
	"metadata":                 true,
}

// ColabOneAIProviderProfile stores validated credentials and defaults for a single
// external AI provider in ColabOne's encrypted vault.
type ColabOneAIProviderProfile struct {
	ProviderID string `json:"provider_id"`
	BaseURL    string `json:"base_url"`
	APIKey     string `json:"api_key,omitempty"`
	TextModel  string `json:"text_model,omitempty"`
	ImageModel string `json:"image_model,omitempty"`
}

var (
	_ fmt.Stringer   = ColabOneAIProviderProfile{}
	_ fmt.GoStringer = ColabOneAIProviderProfile{}
)

// String redacts APIKey so %s, %v, and %+v formatting never leaks provider secrets.
func (p ColabOneAIProviderProfile) String() string {
	apiKey := ""
	if p.APIKey != "" {
		apiKey = "[REDACTED]"
	}
	return fmt.Sprintf(
		"ColabOneAIProviderProfile{ProviderID:%q, BaseURL:%q, APIKey:%q, TextModel:%q, ImageModel:%q}",
		p.ProviderID,
		p.BaseURL,
		apiKey,
		p.TextModel,
		p.ImageModel,
	)
}

// GoString redacts APIKey when formatted with %#v.
func (p ColabOneAIProviderProfile) GoString() string {
	return p.String()
}

// ColabOneAIProviderSummary is the safe non-secret view exposed in snapshots and RPCs.
// It NEVER includes the raw API key.
type ColabOneAIProviderSummary struct {
	ProviderID   string `json:"provider_id"`
	BaseURL      string `json:"base_url"`
	TextModel    string `json:"text_model"`
	ImageModel   string `json:"image_model"`
	HasAPIKey    bool   `json:"has_api_key"`
	MaskedAPIKey string `json:"masked_api_key"`
	Configured   bool   `json:"configured"`
	PromptReady  bool   `json:"prompt_ready"`
	ImageReady   bool   `json:"image_ready"`
}

// ColabOneAIProvidersStore is persisted in vault under key "ai_providers".
type ColabOneAIProvidersStore struct {
	OpenAI     ColabOneAIProviderProfile `json:"openai"`
	Volcengine ColabOneAIProviderProfile `json:"volcengine"`
}

// DefaultColabOneAIProviderProfile returns the canonical default profile for a provider ID.
func DefaultColabOneAIProviderProfile(providerID string) ColabOneAIProviderProfile {
	switch NormalizeColabOneProviderID(providerID) {
	case ColabOneProviderVolcengine:
		return ColabOneAIProviderProfile{
			ProviderID: ColabOneProviderVolcengine,
			BaseURL:    ColabOneDefaultVolcengineBaseURL,
			ImageModel: ColabOneDefaultVolcengineImageModel,
		}
	default:
		return ColabOneAIProviderProfile{
			ProviderID: ColabOneProviderOpenAI,
			BaseURL:    ColabOneDefaultOpenAIBaseURL,
			TextModel:  ColabOneDefaultOpenAITextModel,
			ImageModel: ColabOneDefaultOpenAIImageModel,
		}
	}
}

// NormalizeColabOneProviderID normalizes a provider identifier.
func NormalizeColabOneProviderID(raw string) string {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case ColabOneProviderOpenAI:
		return ColabOneProviderOpenAI
	case ColabOneProviderVolcengine, "seedream", "ark", "doubao":
		return ColabOneProviderVolcengine
	default:
		return ""
	}
}

// Summarize returns a safe non-secret summary suitable for snapshots and UI display.
func (p ColabOneAIProviderProfile) Summarize() ColabOneAIProviderSummary {
	def := DefaultColabOneAIProviderProfile(p.ProviderID)
	pid := def.ProviderID
	baseURL := strings.TrimSpace(p.BaseURL)
	if baseURL == "" {
		baseURL = def.BaseURL
	}
	textModel := strings.TrimSpace(p.TextModel)
	if textModel == "" && pid == ColabOneProviderOpenAI {
		textModel = def.TextModel
	}
	imageModel := strings.TrimSpace(p.ImageModel)
	if imageModel == "" {
		imageModel = def.ImageModel
	}
	hasKey := strings.TrimSpace(p.APIKey) != ""
	authOK := hasKey || live.IsColabOneLoopbackURL(baseURL)
	configured := baseURL != "" && authOK
	return ColabOneAIProviderSummary{
		ProviderID:   pid,
		BaseURL:      baseURL,
		TextModel:    textModel,
		ImageModel:   imageModel,
		HasAPIKey:    hasKey,
		MaskedAPIKey: live.MaskColabOneSecret(p.APIKey),
		Configured:   configured,
		PromptReady:  configured && textModel != "",
		ImageReady:   configured && imageModel != "",
	}
}

// ValidateColabOneProviderBaseURL validates an external official API base URL.
// Allows public HTTPS URLs (including path prefixes like /v1 or /api/v3) and
// loopback http/https URLs (for local proxies and offline unit tests).
// Rejects private/link-local/metadata IPs, userinfo, query strings, and control chars.
func ValidateColabOneProviderBaseURL(raw string) (string, error) {
	return ValidateColabOneProviderBaseURLWithOptions(raw, true)
}

// ValidateColabOneProviderBaseURLWithOptions validates an external AI provider base URL,
// optionally rejecting loopback hosts (required for remote guest workflow shares to prevent SSRF).
func ValidateColabOneProviderBaseURLWithOptions(raw string, allowLoopback bool) (string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return "", errors.New("API 地址不能为空")
	}
	if utf8.RuneCountInString(trimmed) > colabOneAIMaxURLRunes {
		return "", errors.New("API 地址长度超过限制")
	}
	for _, ch := range trimmed {
		if ch == '\r' || ch == '\n' || ch == 0 || ch < 0x20 || ch == 0x7f || unicode.IsControl(ch) || unicode.IsSpace(ch) {
			return "", errors.New("API 地址包含非法空白或控制字符")
		}
	}
	u, err := url.Parse(trimmed)
	if err != nil || u.Opaque != "" || u.User != nil {
		return "", errors.New("API 地址格式无效")
	}
	if u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || u.RawFragment != "" {
		return "", errors.New("API 基础地址不能包含查询参数或锚点")
	}
	scheme := strings.ToLower(u.Scheme)
	if scheme != "https" && scheme != "http" {
		return "", errors.New("API 地址仅支持 https 或本地 http 协议")
	}
	rawHost := strings.ToLower(strings.TrimSuffix(u.Hostname(), "."))
	if rawHost == "" || strings.HasPrefix(rawHost, ".") || strings.HasSuffix(rawHost, ".") {
		return "", errors.New("API 地址缺少有效主机名")
	}
	isLoopback := rawHost == "127.0.0.1" || rawHost == "localhost" || rawHost == "::1"
	if isLoopback && !allowLoopback {
		return "", errors.New("分享模式下不允许访问宿主机本地地址，请填写公网 HTTPS API 地址")
	}
	if !isLoopback {
		if scheme != "https" {
			return "", errors.New("公网 API 地址必须使用 HTTPS 协议")
		}
		if colabOneAIBlockedMetadataHosts[rawHost] ||
			strings.HasSuffix(rawHost, ".internal") ||
			strings.HasSuffix(rawHost, ".local") ||
			strings.HasSuffix(rawHost, ".localhost") {
			return "", errors.New("不允许访问内网或云元数据地址")
		}
		if addr, addrErr := netip.ParseAddr(rawHost); addrErr == nil {
			ip := addr.Unmap()
			if !ip.IsGlobalUnicast() || ip.IsPrivate() || ip.IsLoopback() || ip.IsLinkLocalUnicast() || ip.IsLinkLocalMulticast() || ip.IsMulticast() || ip.IsUnspecified() {
				return "", errors.New("不允许访问内网或保留网段地址")
			}
			for _, prefix := range colabOneAINonGlobalPrefixes {
				if prefix.Contains(ip) {
					return "", errors.New("不允许访问保留网段地址")
				}
			}
		} else if !strings.Contains(rawHost, ".") {
			return "", errors.New("API 地址主机名必须是有效的公网域名")
		}
	}
	u.RawPath = strings.TrimRight(u.EscapedPath(), "/")
	u.Path, _ = url.PathUnescape(u.RawPath)
	return strings.TrimRight(u.String(), "/"), nil
}

func colabOneAISameLoopbackOrigin(target *url.URL, providerBaseURL string) bool {
	if target == nil || !colabOneAILoopbackHost(target.Hostname()) {
		return false
	}
	base, err := url.Parse(strings.TrimSpace(providerBaseURL))
	if err != nil || base.User != nil || !colabOneAILoopbackHost(base.Hostname()) {
		return false
	}
	port := func(u *url.URL) string {
		if value := u.Port(); value != "" {
			return value
		}
		if strings.EqualFold(u.Scheme, "https") {
			return "443"
		}
		return "80"
	}
	return strings.EqualFold(target.Scheme, base.Scheme) &&
		strings.EqualFold(strings.TrimSuffix(target.Hostname(), "."), strings.TrimSuffix(base.Hostname(), ".")) &&
		port(target) == port(base)
}

// ValidateColabOneImageDownloadURL validates a provider-returned image download URL
// (which may carry signed CDN query parameters) against SSRF, private/metadata IPs,
// embedded credentials, and non-HTTPS schemes. Loopback downloads require the
// explicit same-origin provider allowance in validateColabOneImageDownloadURLForProvider.
func ValidateColabOneImageDownloadURL(raw string) (string, error) {
	return validateColabOneImageDownloadURLForProvider(raw, "")
}

func validateColabOneImageDownloadURLForProvider(raw, providerBaseURL string) (string, error) {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return "", errors.New("图像下载地址不能为空")
	}
	if utf8.RuneCountInString(trimmed) > 4096 {
		return "", errors.New("图像下载地址长度超过限制")
	}
	for _, ch := range trimmed {
		if ch == '\r' || ch == '\n' || ch == 0 || ch < 0x20 || ch == 0x7f || unicode.IsControl(ch) || unicode.IsSpace(ch) {
			return "", errors.New("图像下载地址包含非法字符")
		}
	}
	u, err := url.Parse(trimmed)
	if err != nil || u.Opaque != "" || u.User != nil {
		return "", errors.New("图像下载地址格式无效")
	}
	scheme := strings.ToLower(u.Scheme)
	if scheme != "https" && scheme != "http" {
		return "", errors.New("图像下载地址仅支持 HTTPS 协议")
	}
	rawHost := strings.ToLower(strings.TrimSuffix(u.Hostname(), "."))
	if rawHost == "" || strings.HasPrefix(rawHost, ".") || strings.HasSuffix(rawHost, ".") {
		return "", errors.New("图像下载地址缺少有效主机名")
	}
	isLoopback := rawHost == "127.0.0.1" || rawHost == "localhost" || rawHost == "::1"
	if isLoopback && !colabOneAISameLoopbackOrigin(u, providerBaseURL) {
		return "", errors.New("图像下载地址不能访问未配置的本机服务")
	}
	if !isLoopback {
		if scheme != "https" {
			return "", errors.New("图像下载地址仅允许 HTTPS 协议")
		}
		if colabOneAIBlockedMetadataHosts[rawHost] ||
			strings.HasSuffix(rawHost, ".internal") ||
			strings.HasSuffix(rawHost, ".local") ||
			strings.HasSuffix(rawHost, ".localhost") {
			return "", errors.New("图像下载地址不允许指向内网或元数据主机")
		}
		if addr, addrErr := netip.ParseAddr(rawHost); addrErr == nil {
			ip := addr.Unmap()
			if !ip.IsGlobalUnicast() || ip.IsPrivate() || ip.IsLoopback() || ip.IsLinkLocalUnicast() || ip.IsLinkLocalMulticast() || ip.IsMulticast() || ip.IsUnspecified() {
				return "", errors.New("图像下载地址不允许指向内网或保留网段")
			}
			for _, prefix := range colabOneAINonGlobalPrefixes {
				if prefix.Contains(ip) {
					return "", errors.New("图像下载地址不允许指向保留网段")
				}
			}
		} else if !strings.Contains(rawHost, ".") {
			return "", errors.New("图像下载地址主机名无效")
		}
	}
	return u.String(), nil
}

// ValidateColabOneProviderProfile validates and normalizes a provider configuration.
func ValidateColabOneProviderProfile(p ColabOneAIProviderProfile) (ColabOneAIProviderProfile, error) {
	return ValidateColabOneProviderProfileWithOptions(p, true)
}

// ValidateColabOneProviderProfileWithOptions validates a provider configuration with explicit loopback policy.
func ValidateColabOneProviderProfileWithOptions(p ColabOneAIProviderProfile, allowLoopback bool) (ColabOneAIProviderProfile, error) {
	pid := NormalizeColabOneProviderID(p.ProviderID)
	if pid == "" {
		return ColabOneAIProviderProfile{}, fmt.Errorf("不支持的外部 AI 服务商：%q", p.ProviderID)
	}
	def := DefaultColabOneAIProviderProfile(pid)
	rawURL := strings.TrimSpace(p.BaseURL)
	if rawURL == "" {
		rawURL = def.BaseURL
	}
	cleanURL, err := ValidateColabOneProviderBaseURLWithOptions(rawURL, allowLoopback)
	if err != nil {
		return ColabOneAIProviderProfile{}, err
	}
	cleanKey, err := sanitizeProviderSecret(p.APIKey, "API Key")
	if err != nil {
		return ColabOneAIProviderProfile{}, err
	}
	cleanText, err := sanitizeProviderModel(p.TextModel, "文本提示词模型")
	if err != nil {
		return ColabOneAIProviderProfile{}, err
	}
	cleanImg, err := sanitizeProviderModel(p.ImageModel, "图像模型")
	if err != nil {
		return ColabOneAIProviderProfile{}, err
	}
	if cleanImg == "" {
		cleanImg = def.ImageModel
	}
	if cleanText == "" && pid == ColabOneProviderOpenAI {
		cleanText = def.TextModel
	}
	return ColabOneAIProviderProfile{
		ProviderID: pid,
		BaseURL:    cleanURL,
		APIKey:     cleanKey,
		TextModel:  cleanText,
		ImageModel: cleanImg,
	}, nil
}

func sanitizeProviderSecret(raw, label string) (string, error) {
	if utf8.RuneCountInString(raw) > colabOneAIMaxSecretRunes {
		return "", fmt.Errorf("%s 长度不能超过 %d", label, colabOneAIMaxSecretRunes)
	}
	for _, ch := range raw {
		if ch == '\r' || ch == '\n' || ch == 0 || ch < 0x20 || ch == 0x7f || unicode.IsControl(ch) {
			return "", fmt.Errorf("%s 包含非法控制字符", label)
		}
	}
	trimmed := strings.TrimSpace(raw)
	for _, ch := range trimmed {
		if unicode.IsSpace(ch) {
			return "", fmt.Errorf("%s 不能包含空白字符", label)
		}
	}
	return trimmed, nil
}

func sanitizeProviderModel(raw, label string) (string, error) {
	for _, ch := range raw {
		if ch == '\r' || ch == '\n' || ch == 0 || ch < 0x20 || ch == 0x7f || unicode.IsControl(ch) {
			return "", fmt.Errorf("%s 包含非法控制字符", label)
		}
	}
	trimmed := strings.TrimSpace(raw)
	if utf8.RuneCountInString(trimmed) > colabOneAIMaxModelRunes {
		return "", fmt.Errorf("%s 长度不能超过 %d", label, colabOneAIMaxModelRunes)
	}
	return trimmed, nil
}

// ColabOneReferenceImage represents an in-memory reference image passed to an official
// multi-reference image editing API.
type ColabOneReferenceImage struct {
	Filename string
	MIME     string
	Role     string
	Angle    string
	Data     []byte
}

// ColabOneImageGenRequest captures parameters for an official image generation or edit call.
type ColabOneImageGenRequest struct {
	Prompt       string
	Width        int
	Height       int
	Quality      string // "medium" | "high" (OpenAI) or "" for default
	Count        int    // 1..4
	Model        string // optional override
	References   []ColabOneReferenceImage
	Mask         []byte // optional PNG RGBA alpha mask for OpenAI /images/edits (alpha=0 marks editable area)
	MaskFilename string
}

// ColabOneGeneratedImage holds raw image bytes decoded from a provider API response.
type ColabOneGeneratedImage struct {
	Data    []byte
	MIME    string
	Ext     string
	Revised string
}

// ColabOnePromptGenRequest requests dynamic prompt chips or structured prompt expansion.
type ColabOnePromptGenRequest struct {
	Mode         string   `json:"mode"`          // "chips" | "expand"
	Domain       string   `json:"domain"`        // "model" | "pose"
	Audience     string   `json:"audience"`      // "kids_toddler" | "kids_young" | "kids_older" | "adult_female" | "adult_male" | "all"
	Style        string   `json:"style"`         // optional style hint (e.g. "中式清甜", "韩系买手", "国风")
	UserInput    string   `json:"user_input"`    // for expand mode
	TargetEngine string   `json:"target_engine"` // "colab_qwen21" | "colab_flux2" | "api_volcengine" | "api_openai"
	Count        int      `json:"count"`         // for chips mode (default 6)
	Exclude      []string `json:"exclude"`       // recently shown chips to avoid repetition
	Locale       string   `json:"locale"`        // UI locale hint
}

// ColabOnePromptGenResult is the structured output of GeneratePrompts.
type ColabOnePromptGenResult struct {
	Mode        string            `json:"mode"`
	Chips       []string          `json:"chips,omitempty"`
	SummaryZh   string            `json:"summary_zh,omitempty"`
	PromptZh    string            `json:"prompt_zh,omitempty"`
	PromptEn    string            `json:"prompt_en,omitempty"`
	ViewPrompts map[string]string `json:"view_prompts,omitempty"`
	SafetyNote  string            `json:"safety_note,omitempty"`
	Model       string            `json:"model,omitempty"`
}
