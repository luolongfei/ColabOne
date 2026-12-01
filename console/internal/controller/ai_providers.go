package controller

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"regexp"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
	"github.com/luolongfei/ColabOne/console/internal/live"
)

const (
	colabOneVaultAIProvidersKey            = "ai_providers"
	colabOneVaultShareAIProvidersKeyPrefix = "share_ai_providers:"
)

var reColabOneShareScopeID = regexp.MustCompile(`^[0-9a-hjkmnp-tv-z]{12}$`)

func parseColabOneShareScopeID(payload map[string]any) (string, error) {
	if payload == nil {
		return "", nil
	}
	raw := strings.TrimSpace(asString(payload["_share_id"]))
	if raw == "" {
		return "", nil
	}
	if !reColabOneShareScopeID.MatchString(raw) {
		return "", errors.New("分享作用域编号无效")
	}
	return raw, nil
}

func aiProvidersVaultKeyForScope(shareID string) string {
	if shareID == "" {
		return colabOneVaultAIProvidersKey
	}
	return colabOneVaultShareAIProvidersKeyPrefix + shareID
}

func (c *ColabOneController) aiProviderClient() *aiprovider.ColabOneAIProviderClient {
	c.mu.Lock()
	httpClient := c.aiProviderHTTPClient
	if httpClient == nil {
		httpClient = &http.Client{
			Timeout: 180 * time.Second,
		}
		c.aiProviderHTTPClient = httpClient
	}
	logger := c.outboundLogger
	c.mu.Unlock()
	return aiprovider.NewColabOneAIProviderClient(httpClient, logger)
}

func (c *ColabOneController) vaultAIProvidersMapLocked() map[string]aiprovider.ColabOneAIProviderProfile {
	return c.vaultAIProvidersMapForScopeLocked("")
}

func (c *ColabOneController) vaultAIProvidersMapForScopeLocked(shareID string) map[string]aiprovider.ColabOneAIProviderProfile {
	out := make(map[string]aiprovider.ColabOneAIProviderProfile, 2)
	for _, pid := range []string{aiprovider.ColabOneProviderOpenAI, aiprovider.ColabOneProviderVolcengine} {
		out[pid] = aiprovider.DefaultColabOneAIProviderProfile(pid)
	}
	if c.vault == nil {
		return out
	}
	raw, ok := c.vault.Get(aiProvidersVaultKeyForScope(shareID))
	if !ok {
		return out
	}
	root := asMap(raw)
	if root == nil {
		return out
	}
	for _, pid := range []string{aiprovider.ColabOneProviderOpenAI, aiprovider.ColabOneProviderVolcengine} {
		entry := asMap(root[pid])
		if entry == nil {
			continue
		}
		def := aiprovider.DefaultColabOneAIProviderProfile(pid)
		prof := aiprovider.ColabOneAIProviderProfile{
			ProviderID: pid,
			BaseURL:    strings.TrimSpace(asString(entry["base_url"])),
			APIKey:     asString(entry["api_key"]),
			TextModel:  strings.TrimSpace(asString(entry["text_model"])),
			ImageModel: strings.TrimSpace(asString(entry["image_model"])),
		}
		if prof.BaseURL == "" {
			prof.BaseURL = def.BaseURL
		}
		if prof.TextModel == "" {
			prof.TextModel = def.TextModel
		}
		if prof.ImageModel == "" {
			prof.ImageModel = def.ImageModel
		}
		out[pid] = prof
	}
	return out
}

func (c *ColabOneController) vaultAIProviderProfile(providerID string) aiprovider.ColabOneAIProviderProfile {
	return c.vaultAIProviderProfileForScope("", providerID)
}

func (c *ColabOneController) vaultAIProviderProfileForScope(shareID, providerID string) aiprovider.ColabOneAIProviderProfile {
	pid := strings.ToLower(strings.TrimSpace(providerID))
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	all := c.vaultAIProvidersMapForScopeLocked(shareID)
	if prof, ok := all[pid]; ok {
		return prof
	}
	return aiprovider.DefaultColabOneAIProviderProfile(pid)
}

func summarizeAIProviderProfile(prof aiprovider.ColabOneAIProviderProfile) map[string]any {
	s := prof.Summarize()
	return map[string]any{
		"provider_id":    s.ProviderID,
		"configured":     s.Configured,
		"prompt_ready":   s.PromptReady,
		"image_ready":    s.ImageReady,
		"base_url":       s.BaseURL,
		"text_model":     s.TextModel,
		"image_model":    s.ImageModel,
		"has_api_key":    s.HasAPIKey,
		"masked_api_key": s.MaskedAPIKey,
	}
}

func (c *ColabOneController) aiProvidersSummaryLocked() map[string]any {
	return c.aiProvidersSummaryForScopeLocked("")
}

func (c *ColabOneController) aiProvidersSummaryForScopeLocked(shareID string) map[string]any {
	all := c.vaultAIProvidersMapForScopeLocked(shareID)
	return map[string]any{
		aiprovider.ColabOneProviderOpenAI:     summarizeAIProviderProfile(all[aiprovider.ColabOneProviderOpenAI]),
		aiprovider.ColabOneProviderVolcengine: summarizeAIProviderProfile(all[aiprovider.ColabOneProviderVolcengine]),
	}
}

func (c *ColabOneController) aiProvidersSummary() map[string]any {
	return c.aiProvidersSummaryForScope("")
}

func (c *ColabOneController) aiProvidersSummaryForScope(shareID string) map[string]any {
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	return c.aiProvidersSummaryForScopeLocked(shareID)
}

func (c *ColabOneController) cleanupShareAIProviders(shareID string) error {
	if !reColabOneShareScopeID.MatchString(shareID) {
		return errors.New("分享编号无效")
	}
	if c.vault == nil {
		return errors.New("本地加密凭证库尚未初始化")
	}
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	if err := c.vault.Delete(aiProvidersVaultKeyForScope(shareID)); err != nil {
		return fmt.Errorf("清理分享 AI 服务商凭证失败：%w", err)
	}
	return nil
}

func parseAIProviderProfilePayload(payload map[string]any) aiprovider.ColabOneAIProviderProfile {
	pid := strings.ToLower(strings.TrimSpace(asString(payload["provider_id"])))
	return aiprovider.ColabOneAIProviderProfile{
		ProviderID: pid,
		BaseURL:    strings.TrimSpace(asString(payload["base_url"])),
		APIKey:     strings.TrimSpace(asString(payload["api_key"])),
		TextModel:  strings.TrimSpace(asString(payload["text_model"])),
		ImageModel: strings.TrimSpace(asString(payload["image_model"])),
	}
}

func (c *ColabOneController) handleAIProvidersGet(payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	return map[string]any{
		"ok":        true,
		"providers": c.aiProvidersSummaryForScope(shareID),
	}, nil
}

func (c *ColabOneController) handleAIProvidersSave(payload map[string]any) (any, error) {
	if c.vault == nil {
		return nil, errors.New("本地加密凭证库尚未初始化")
	}
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	incoming := parseAIProviderProfilePayload(payload)
	if incoming.ProviderID != aiprovider.ColabOneProviderOpenAI && incoming.ProviderID != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("不支持的服务商类型，请选择 OpenAI 或字节火山方舟（Seedream）")
	}

	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()

	all := c.vaultAIProvidersMapForScopeLocked(shareID)
	prev := all[incoming.ProviderID]
	if incoming.BaseURL == "" {
		incoming.BaseURL = prev.BaseURL
	}
	// Preserve existing vaulted API key if left empty and targeting the same origin.
	if incoming.APIKey == "" && prev.APIKey != "" && sameExternalLLMOrigin(incoming.BaseURL, prev.BaseURL) {
		incoming.APIKey = prev.APIKey
	}

	validated, err := aiprovider.ValidateColabOneProviderProfileWithOptions(incoming, allowLoopback)
	if err != nil {
		return nil, err
	}
	if validated.APIKey == "" && (!allowLoopback || !live.IsColabOneLoopbackURL(validated.BaseURL)) {
		return nil, errors.New("请填写有效的官方 API Key")
	}

	all[validated.ProviderID] = validated
	toPersist := make(map[string]any, len(all))
	for pid, prof := range all {
		if strings.TrimSpace(prof.APIKey) == "" && (!allowLoopback || !live.IsColabOneLoopbackURL(prof.BaseURL)) {
			continue
		}
		toPersist[pid] = map[string]any{
			"provider_id": prof.ProviderID,
			"base_url":    prof.BaseURL,
			"api_key":     prof.APIKey,
			"text_model":  prof.TextModel,
			"image_model": prof.ImageModel,
		}
	}
	if err := c.vault.Set(aiProvidersVaultKeyForScope(shareID), toPersist); err != nil {
		return nil, fmt.Errorf("保存外部 AI 服务商配置失败：%w", err)
	}
	if shareID != "" {
		c.log(fmt.Sprintf("已为工作流分享 %s 加密保存独立外部 AI 服务商配置（%s）", shareID, validated.ProviderID), "AI 服务商", "info")
	} else {
		c.log(fmt.Sprintf("已加密保存外部 AI 服务商配置（%s）", validated.ProviderID), "AI 服务商", "info")
	}
	return map[string]any{
		"ok":        true,
		"providers": c.aiProvidersSummaryForScopeLocked(shareID),
	}, nil
}

func (c *ColabOneController) handleAIProvidersClear(payload map[string]any) (any, error) {
	if c.vault == nil {
		return nil, errors.New("本地加密凭证库尚未初始化")
	}
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	vaultKey := aiProvidersVaultKeyForScope(shareID)
	pid := strings.ToLower(strings.TrimSpace(asString(payload["provider_id"])))
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()

	if pid == "" {
		if err := c.vault.Delete(vaultKey); err != nil {
			return nil, err
		}
		if shareID != "" {
			c.log(fmt.Sprintf("已清除工作流分享 %s 的全部外部 AI 服务商凭证", shareID), "AI 服务商", "info")
		} else {
			c.log("已清除全部外部 AI 服务商凭证", "AI 服务商", "info")
		}
		return map[string]any{"ok": true, "providers": c.aiProvidersSummaryForScopeLocked(shareID)}, nil
	}
	if pid != aiprovider.ColabOneProviderOpenAI && pid != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("不支持的服务商类型")
	}

	all := c.vaultAIProvidersMapForScopeLocked(shareID)
	delete(all, pid)
	toPersist := make(map[string]any, len(all))
	for k, prof := range all {
		if strings.TrimSpace(prof.APIKey) == "" && !live.IsColabOneLoopbackURL(prof.BaseURL) {
			continue
		}
		toPersist[k] = map[string]any{
			"provider_id": prof.ProviderID,
			"base_url":    prof.BaseURL,
			"api_key":     prof.APIKey,
			"text_model":  prof.TextModel,
			"image_model": prof.ImageModel,
		}
	}
	if len(toPersist) == 0 {
		if err := c.vault.Delete(vaultKey); err != nil {
			return nil, err
		}
	} else if err := c.vault.Set(vaultKey, toPersist); err != nil {
		return nil, err
	}
	if shareID != "" {
		c.log(fmt.Sprintf("已清除工作流分享 %s 的外部 AI 服务商配置（%s）", shareID, pid), "AI 服务商", "info")
	} else {
		c.log(fmt.Sprintf("已清除外部 AI 服务商配置（%s）", pid), "AI 服务商", "info")
	}
	return map[string]any{
		"ok":        true,
		"providers": c.aiProvidersSummaryForScopeLocked(shareID),
	}, nil
}

func (c *ColabOneController) handleAIProvidersTest(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	incoming := parseAIProviderProfilePayload(payload)
	if incoming.ProviderID != aiprovider.ColabOneProviderOpenAI && incoming.ProviderID != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("不支持的服务商类型")
	}
	saved := c.vaultAIProviderProfileForScope(shareID, incoming.ProviderID)
	if incoming.BaseURL == "" {
		incoming.BaseURL = saved.BaseURL
	}
	if incoming.TextModel == "" {
		incoming.TextModel = saved.TextModel
	}
	if incoming.ImageModel == "" {
		incoming.ImageModel = saved.ImageModel
	}
	if incoming.APIKey == "" && saved.APIKey != "" && sameExternalLLMOrigin(incoming.BaseURL, saved.BaseURL) {
		incoming.APIKey = saved.APIKey
	}
	validated, err := aiprovider.ValidateColabOneProviderProfileWithOptions(incoming, allowLoopback)
	if err != nil {
		return nil, err
	}
	return c.aiProviderClient().TestConnection(ctx, validated)
}

func (c *ColabOneController) handleAIPromptsGenerate(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	providerID := strings.ToLower(strings.TrimSpace(asString(payload["provider_id"])))
	if providerID == "" {
		providerID = aiprovider.ColabOneProviderOpenAI
	}
	if providerID != aiprovider.ColabOneProviderOpenAI && providerID != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("提示词生成目前支持 OpenAI 兼容 API")
	}
	prof := c.vaultAIProviderProfileForScope(shareID, providerID)
	if !allowLoopback {
		if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(prof.BaseURL, false); urlErr != nil {
			return nil, urlErr
		}
	}
	if prof.APIKey == "" && (!allowLoopback || !live.IsColabOneLoopbackURL(prof.BaseURL)) {
		return nil, errors.New("请先在「外部 AI 服务商配置」中填写 OpenAI API Key 后再使用 AI 动态提示词生成")
	}

	var exclude []string
	for _, item := range asAnySlice(payload["exclude"]) {
		if s := strings.TrimSpace(asString(item)); s != "" {
			exclude = append(exclude, s)
		}
	}
	count := 6
	if v, ok := asInt(payload["count"]); ok && v > 0 {
		count = v
	}
	req := aiprovider.ColabOnePromptGenRequest{
		Mode:         asTrimmedString(payload["mode"]),
		Domain:       asTrimmedString(payload["domain"]),
		Audience:     asTrimmedString(payload["audience"]),
		Style:        asTrimmedString(payload["style"]),
		UserInput:    asTrimmedString(payload["user_input"]),
		TargetEngine: asTrimmedString(payload["target_engine"]),
		Count:        count,
		Exclude:      exclude,
		Locale:       asTrimmedString(payload["locale"]),
	}
	res, err := c.aiProviderClient().GeneratePrompts(ctx, prof, req)
	if err != nil {
		return nil, err
	}
	return map[string]any{
		"ok":           true,
		"mode":         res.Mode,
		"chips":        res.Chips,
		"summary_zh":   res.SummaryZh,
		"prompt_zh":    res.PromptZh,
		"prompt_en":    res.PromptEn,
		"view_prompts": res.ViewPrompts,
		"safety_note":  res.SafetyNote,
		"model":        res.Model,
	}, nil
}
