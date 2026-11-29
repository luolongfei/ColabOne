package controller

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
	"github.com/luolongfei/ColabOne/console/internal/live"
)

const (
	colabOneVaultAIProvidersKey = "ai_providers"
)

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
	out := make(map[string]aiprovider.ColabOneAIProviderProfile, 2)
	for _, pid := range []string{aiprovider.ColabOneProviderOpenAI, aiprovider.ColabOneProviderVolcengine} {
		out[pid] = aiprovider.DefaultColabOneAIProviderProfile(pid)
	}
	if c.vault == nil {
		return out
	}
	raw, ok := c.vault.Get(colabOneVaultAIProvidersKey)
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
	pid := strings.ToLower(strings.TrimSpace(providerID))
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	all := c.vaultAIProvidersMapLocked()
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
	all := c.vaultAIProvidersMapLocked()
	return map[string]any{
		aiprovider.ColabOneProviderOpenAI:     summarizeAIProviderProfile(all[aiprovider.ColabOneProviderOpenAI]),
		aiprovider.ColabOneProviderVolcengine: summarizeAIProviderProfile(all[aiprovider.ColabOneProviderVolcengine]),
	}
}

func (c *ColabOneController) aiProvidersSummary() map[string]any {
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()
	return c.aiProvidersSummaryLocked()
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

func (c *ColabOneController) handleAIProvidersGet() (any, error) {
	return map[string]any{
		"ok":        true,
		"providers": c.aiProvidersSummary(),
	}, nil
}

func (c *ColabOneController) handleAIProvidersSave(payload map[string]any) (any, error) {
	if c.vault == nil {
		return nil, errors.New("本地加密凭证库尚未初始化")
	}
	incoming := parseAIProviderProfilePayload(payload)
	if incoming.ProviderID != aiprovider.ColabOneProviderOpenAI && incoming.ProviderID != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("不支持的服务商类型，请选择 OpenAI 或字节火山方舟（Seedream）")
	}

	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()

	all := c.vaultAIProvidersMapLocked()
	prev := all[incoming.ProviderID]
	if incoming.BaseURL == "" {
		incoming.BaseURL = prev.BaseURL
	}
	// Preserve existing vaulted API key if left empty and targeting the same origin.
	if incoming.APIKey == "" && prev.APIKey != "" && sameExternalLLMOrigin(incoming.BaseURL, prev.BaseURL) {
		incoming.APIKey = prev.APIKey
	}

	validated, err := aiprovider.ValidateColabOneProviderProfile(incoming)
	if err != nil {
		return nil, err
	}
	if validated.APIKey == "" && !live.IsColabOneLoopbackURL(validated.BaseURL) {
		return nil, errors.New("请填写有效的官方 API Key")
	}

	all[validated.ProviderID] = validated
	toPersist := make(map[string]any, len(all))
	for pid, prof := range all {
		if strings.TrimSpace(prof.APIKey) == "" && !live.IsColabOneLoopbackURL(prof.BaseURL) {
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
	if err := c.vault.Set(colabOneVaultAIProvidersKey, toPersist); err != nil {
		return nil, fmt.Errorf("保存外部 AI 服务商配置失败：%w", err)
	}
	c.log(fmt.Sprintf("已加密保存外部 AI 服务商配置（%s）", validated.ProviderID), "AI 服务商", "info")
	return map[string]any{
		"ok":        true,
		"providers": c.aiProvidersSummaryLocked(),
	}, nil
}

func (c *ColabOneController) handleAIProvidersClear(payload map[string]any) (any, error) {
	if c.vault == nil {
		return nil, errors.New("本地加密凭证库尚未初始化")
	}
	pid := strings.ToLower(strings.TrimSpace(asString(payload["provider_id"])))
	c.vaultConfigMu.Lock()
	defer c.vaultConfigMu.Unlock()

	if pid == "" {
		if err := c.vault.Delete(colabOneVaultAIProvidersKey); err != nil {
			return nil, err
		}
		c.log("已清除全部外部 AI 服务商凭证", "AI 服务商", "info")
		return map[string]any{"ok": true, "providers": c.aiProvidersSummaryLocked()}, nil
	}
	if pid != aiprovider.ColabOneProviderOpenAI && pid != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("不支持的服务商类型")
	}

	all := c.vaultAIProvidersMapLocked()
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
		if err := c.vault.Delete(colabOneVaultAIProvidersKey); err != nil {
			return nil, err
		}
	} else if err := c.vault.Set(colabOneVaultAIProvidersKey, toPersist); err != nil {
		return nil, err
	}
	c.log(fmt.Sprintf("已清除外部 AI 服务商配置（%s）", pid), "AI 服务商", "info")
	return map[string]any{
		"ok":        true,
		"providers": c.aiProvidersSummaryLocked(),
	}, nil
}

func (c *ColabOneController) handleAIProvidersTest(ctx context.Context, payload map[string]any) (any, error) {
	incoming := parseAIProviderProfilePayload(payload)
	if incoming.ProviderID != aiprovider.ColabOneProviderOpenAI && incoming.ProviderID != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("不支持的服务商类型")
	}
	saved := c.vaultAIProviderProfile(incoming.ProviderID)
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
	return c.aiProviderClient().TestConnection(ctx, incoming)
}

func (c *ColabOneController) handleAIPromptsGenerate(ctx context.Context, payload map[string]any) (any, error) {
	providerID := strings.ToLower(strings.TrimSpace(asString(payload["provider_id"])))
	if providerID == "" {
		providerID = aiprovider.ColabOneProviderOpenAI
	}
	if providerID != aiprovider.ColabOneProviderOpenAI && providerID != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("提示词生成目前支持 OpenAI 兼容 API")
	}
	prof := c.vaultAIProviderProfile(providerID)
	if prof.APIKey == "" && !live.IsColabOneLoopbackURL(prof.BaseURL) {
		// If user configured OpenAI-compatible text model on the other provider, check cleanly.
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
