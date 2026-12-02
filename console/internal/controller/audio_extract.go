package controller

import (
	"context"
	"encoding/hex"
	"errors"
	"strings"
	"time"
)

const (
	colabOneAudioExtractRemoteUpgradeHint = "当前远端服务版本暂不支持万能声音提取接口，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneAudioExtractCapability        = "comfyui_audio_extract"
	colabOneAudioExtractTaskCapability    = "comfyui_audio_extract_task_id"
)

func (c *ColabOneController) shareAudioExtractTaskTarget(shareID string, payload map[string]any) (string, string, error) {
	if shareID == "" {
		return "", "", nil
	}
	taskID := asString(payload["_share_task_id"])
	decoded, err := hex.DecodeString(taskID)
	if err != nil || len(decoded) != 16 || hex.EncodeToString(decoded) != taskID {
		return "", "", errors.New("分享声音提取任务编号无效")
	}
	endpoint := asTrimmedString(payload["_share_runtime_id"])
	if endpoint == "" {
		endpoint = asTrimmedString(payload["_share_endpoint"])
	}
	if endpoint == "" {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	if _, exists := c.vaultSessions()[endpoint]; !exists {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	c.mu.Lock()
	rt := c.runtimeForEndpointLocked(endpoint)
	ready := asString(rt["state"]) == "ready"
	supported := runtimeSupportsCapability(rt, colabOneAudioExtractTaskCapability)
	c.mu.Unlock()
	if !ready {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	if !supported {
		return "", "", errors.New("当前远端服务暂不支持分享声音提取任务管理，请联系分享者升级算力服务后再试")
	}
	return taskID, endpoint, nil
}

func (c *ColabOneController) forwardAudioExtractRemotePost(
	ctx context.Context,
	remotePath string,
	payload map[string]any,
	timeout time.Duration,
	bindShareTask bool,
	needHFToken bool,
) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	endpoint := asTrimmedString(payload["_share_endpoint"])
	if endpoint == "" {
		endpoint = strings.TrimSpace(c.activeEndpoint())
	} else if _, exists := c.vaultSessions()[endpoint]; !exists {
		return nil, errors.New("目标实例已释放")
	}
	taskID := ""
	if shareID != "" && bindShareTask {
		var pinnedEP string
		taskID, pinnedEP, err = c.shareAudioExtractTaskTarget(shareID, payload)
		if err != nil {
			return nil, err
		}
		endpoint = pinnedEP
	}
	if endpoint == "" {
		return nil, errors.New("当前没有运行中的远端 Colab GPU 实例，请先启动 GPU")
	}
	reqBody := make(map[string]any, len(payload)+2)
	for k, v := range payload {
		if strings.HasPrefix(k, "_") {
			continue
		}
		reqBody[k] = v
	}
	if taskID != "" {
		reqBody["task_id"] = taskID
	}
	if needHFToken {
		if err := c.hydrateVaultHFToken(reqBody); err != nil {
			return nil, err
		}
	}
	res, err := c.remote(ctx, "POST", remotePath, reqBody, endpoint, timeout)
	if err != nil {
		if isMissingRemoteRoute404(err) {
			return nil, errors.New(colabOneAudioExtractRemoteUpgradeHint)
		}
		return nil, err
	}
	return res, nil
}

func (c *ColabOneController) handleAudioExtractUploadInit(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	scopedPayload := make(map[string]any, len(payload)+1)
	for k, v := range payload {
		scopedPayload[k] = v
	}
	if shareID != "" {
		scopedPayload["owner_scope"] = "share:" + shareID
	} else {
		scopedPayload["owner_scope"] = "host"
	}
	return c.forwardAudioExtractRemotePost(ctx, "comfyui/audio_extract/upload/init", scopedPayload, 60*time.Second, false, false)
}

func (c *ColabOneController) handleAudioExtractUploadChunk(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAudioExtractRemotePost(ctx, "comfyui/audio_extract/upload/chunk", payload, 120*time.Second, false, false)
}

func (c *ColabOneController) handleAudioExtractUploadFinish(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAudioExtractRemotePost(ctx, "comfyui/audio_extract/upload/finish", payload, 120*time.Second, false, false)
}

func (c *ColabOneController) handleAudioExtractProbe(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAudioExtractRemotePost(ctx, "comfyui/audio_extract/probe", payload, 5*time.Minute, true, false)
}

func (c *ColabOneController) handleAudioExtractSam3Preview(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAudioExtractRemotePost(ctx, "comfyui/audio_extract/sam3_preview", payload, 6*time.Minute, true, true)
}

func (c *ColabOneController) handleAudioExtractCacheStatus(ctx context.Context, _ map[string]any) (any, error) {
	endpoint := strings.TrimSpace(c.activeEndpoint())
	if endpoint == "" {
		return nil, errors.New("当前没有运行中的远端 Colab GPU 实例，请先启动 GPU")
	}
	res, err := c.remote(ctx, "GET", "comfyui/audio_extract/cache", nil, endpoint, 30*time.Second)
	if err != nil {
		if isMissingRemoteRoute404(err) {
			return nil, errors.New(colabOneAudioExtractRemoteUpgradeHint)
		}
		return nil, err
	}
	return res, nil
}

func (c *ColabOneController) handleAudioExtractCacheClear(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAudioExtractRemotePost(ctx, "comfyui/audio_extract/cache/clear", payload, 60*time.Second, false, false)
}

func (c *ColabOneController) handleAudioExtractCapabilities(payload map[string]any) (any, error) {
	if _, err := parseColabOneShareScopeID(payload); err != nil {
		return nil, err
	}
	hasHFToken := false
	probe := map[string]any{}
	if err := c.hydrateVaultHFToken(probe); err == nil {
		hasHFToken = strings.TrimSpace(asString(probe["hf_token"])) != ""
	}
	ep := asTrimmedString(payload["_share_endpoint"])
	c.mu.Lock()
	rt := c.runtimeForEndpointLocked(ep)
	ready := asString(rt["state"]) == "ready"
	remoteSupported := runtimeSupportsCapability(rt, colabOneAudioExtractCapability)
	c.mu.Unlock()
	return map[string]any{
		"ok":               true,
		"gpu_ready":        ready,
		"remote_supported": remoteSupported,
		"hf_token_ready":   hasHFToken,
		"gated_models": []map[string]any{
			{
				"id":      "sam_audio_large",
				"name":    "Meta SAM Audio Large",
				"repo":    "facebook/sam-audio-large",
				"url":     "https://huggingface.co/facebook/sam-audio-large",
				"gated":   "manual",
				"purpose": "旗舰文本/时间锚点万能声音分离",
			},
			{
				"id":      "sam_audio_large_tv",
				"name":    "Meta SAM Audio Large TV",
				"repo":    "facebook/sam-audio-large-tv",
				"url":     "https://huggingface.co/facebook/sam-audio-large-tv",
				"gated":   "manual",
				"purpose": "旗舰视频视觉提示抠音（配合 SAM 3）",
			},
			{
				"id":      "sam3",
				"name":    "Meta SAM 3",
				"repo":    "facebook/sam3",
				"url":     "https://huggingface.co/facebook/sam3",
				"gated":   "manual",
				"purpose": "交互式视频帧点选/框选与全片目标掩码追踪",
			},
			{
				"id":      "pyannote_community_1",
				"name":    "pyannote Community-1",
				"repo":    "pyannote/speaker-diarization-community-1",
				"url":     "https://huggingface.co/pyannote/speaker-diarization-community-1",
				"gated":   "auto",
				"purpose": "旗舰重叠多说话人日志化（未授权时自动使用无门控 WeSpeaker + VAD 兜底）",
			},
		},
	}, nil
}
