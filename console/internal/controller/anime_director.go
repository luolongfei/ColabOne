package controller

import (
	"context"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

const (
	colabOneAnimeRemoteUpgradeHint = "当前远端服务版本暂不支持 2D 动漫 / 漫剧工坊接口，请先点击顶部「立即热更新」升级远端服务后再试"
	colabOneAnimeGenTaskCapability = "comfyui_anime_gen_task_id"
)

var (
	reAnimeSafeSlug       = regexp.MustCompile(`[^a-zA-Z0-9_-]+`)
	validAnimeShotTypes   = map[string]bool{
		"talking_single": true, "talking_dual": true, "action_i2v": true,
		"action_flf2v": true, "parallax_25d": true, "establishing": true,
	}
	validAnimeSfxTagSet   = map[string]bool{
		"whoosh": true, "sparkle": true, "impact_heavy": true,
		"heartbeat": true, "suspense_boom": true,
	}
)

func sanitizeAnimeIdentifier(raw, fallback string) string {
	cleaned := strings.Trim(reAnimeSafeSlug.ReplaceAllString(strings.TrimSpace(raw), "_"), "_-")
	if cleaned == "" {
		return fallback
	}
	if len(cleaned) > 64 {
		cleaned = cleaned[:64]
	}
	return cleaned
}

func sanitizeAnimeDirectorBreakdown(
	rawScenes []map[string]any,
	rawShots []map[string]any,
	defaultCastID string,
	defaultCastName string,
) ([]map[string]any, []map[string]any) {
	scenes := make([]map[string]any, 0, len(rawScenes))
	seenScenes := map[string]bool{}
	for i, sc := range rawScenes {
		if i >= 32 || sc == nil {
			continue
		}
		sid := sanitizeAnimeIdentifier(asString(sc["scene_id"]), fmt.Sprintf("scene_%d", i+1))
		if seenScenes[sid] {
			sid = fmt.Sprintf("scene_%d", i+1)
		}
		seenScenes[sid] = true
		mode := strings.ToLower(strings.TrimSpace(asString(sc["bgm_mode"])))
		if mode != "ace_step_1_5" && mode != "custom_audio" && mode != "none" {
			mode = "ace_step_1_5"
		}
		bpm, ok := asInt(sc["bgm_bpm"])
		if !ok || bpm < 40 {
			bpm = 96
		}
		if bpm > 220 {
			bpm = 220
		}
		seed, okSeed := asInt(sc["bgm_seed"])
		if !okSeed || seed < 0 {
			seed = 1024 + i*17
		}
		scenes = append(scenes, map[string]any{
			"scene_id":   sid,
			"title":      strings.TrimSpace(asString(sc["title"])),
			"bgm_mode":   mode,
			"bgm_prompt": strings.TrimSpace(asString(sc["bgm_prompt"])),
			"bgm_bpm":    bpm,
			"bgm_seed":   seed,
		})
	}
	if len(scenes) == 0 {
		scenes = []map[string]any{
			{
				"scene_id":   "scene_1",
				"title":      "主场景",
				"bgm_mode":   "ace_step_1_5",
				"bgm_prompt": "emotional anime soundtrack, piano and strings, instrumental, no vocals",
				"bgm_bpm":    96,
				"bgm_seed":   1024,
			},
		}
		seenScenes["scene_1"] = true
	}
	defaultSceneID := asString(scenes[0]["scene_id"])

	shots := make([]map[string]any, 0, len(rawShots))
	seenShots := map[string]bool{}
	for i, sh := range rawShots {
		if i >= 64 || sh == nil {
			continue
		}
		shotID := sanitizeAnimeIdentifier(asString(sh["shot_id"]), fmt.Sprintf("shot_%02d", i+1))
		if seenShots[shotID] {
			shotID = fmt.Sprintf("shot_%02d", i+1)
			for seenShots[shotID] {
				shotID = fmt.Sprintf("shot_%02d_%d", i+1, len(seenShots)+1)
			}
		}
		seenShots[shotID] = true
		scID := sanitizeAnimeIdentifier(asString(sh["scene_id"]), defaultSceneID)
		if !seenScenes[scID] {
			scID = defaultSceneID
		}
		shotType := strings.ToLower(strings.TrimSpace(asString(sh["shot_type"])))
		if !validAnimeShotTypes[shotType] {
			shotType = "talking_single"
		}
		dur := 4.0
		if rawDur, exists := sh["duration_seconds"]; exists {
			switch v := rawDur.(type) {
			case float64:
				dur = v
			case int:
				dur = float64(v)
			}
		}
		if dur < 1.5 {
			dur = 1.5
		}
		if dur > 20.0 {
			dur = 20.0
		}
		castIDs := make([]string, 0, 4)
		for _, rawCID := range asAnySlice(sh["cast_ids"]) {
			if cid := strings.TrimSpace(asString(rawCID)); cid != "" && len(castIDs) < 8 {
				castIDs = append(castIDs, cid)
			}
		}
		if len(castIDs) == 0 && defaultCastID != "" {
			castIDs = []string{defaultCastID}
		}
		dialogues := make([]map[string]any, 0, 4)
		for _, rawD := range asAnySlice(sh["dialogues"]) {
			if len(dialogues) >= 4 {
				break
			}
			dm := asMap(rawD)
			if dm == nil {
				continue
			}
			tp := strings.TrimSpace(asString(dm["text_primary"]))
			if tp == "" {
				continue
			}
			lang := strings.ToLower(strings.TrimSpace(asString(dm["language"])))
			if lang != "zh" && lang != "ja" && lang != "en" {
				lang = "zh"
			}
			spkID := strings.TrimSpace(asString(dm["speaker_id"]))
			if spkID == "" {
				spkID = defaultCastID
			}
			spkName := strings.TrimSpace(asString(dm["speaker_name"]))
			if spkName == "" {
				spkName = defaultCastName
			}
			dialogues = append(dialogues, map[string]any{
				"speaker_id":     spkID,
				"speaker_name":   spkName,
				"text_primary":   tp,
				"text_secondary": strings.TrimSpace(asString(dm["text_secondary"])),
				"language":       lang,
				"tts_engine":     strings.TrimSpace(asString(dm["tts_engine"])),
				"voice_preset":   strings.TrimSpace(asString(dm["voice_preset"])),
				"voice_prompt":   strings.TrimSpace(asString(dm["voice_prompt"])),
				"emotion_prompt": strings.TrimSpace(asString(dm["emotion_prompt"])),
			})
		}
		tags := make([]string, 0, 4)
		for _, rawT := range asAnySlice(sh["anime_sfx_tags"]) {
			tk := strings.ToLower(strings.TrimSpace(asString(rawT)))
			if validAnimeSfxTagSet[tk] && len(tags) < 8 {
				tags = append(tags, tk)
			}
		}
		seed, okSeed := asInt(sh["seed"])
		if !okSeed || seed < 0 {
			seed = 202601 + i*37
		}
		shots = append(shots, map[string]any{
			"shot_id":          shotID,
			"scene_id":         scID,
			"title":            strings.TrimSpace(asString(sh["title"])),
			"shot_type":        shotType,
			"cast_ids":         castIDs,
			"visual_prompt":    strings.TrimSpace(asString(sh["visual_prompt"])),
			"camera_motion":    strings.TrimSpace(asString(sh["camera_motion"])),
			"duration_seconds": dur,
			"dialogues":        dialogues,
			"sfx_prompt":       strings.TrimSpace(asString(sh["sfx_prompt"])),
			"anime_sfx_tags":   tags,
			"seed":             seed,
		})
	}
	return scenes, shots
}

type colabOneAnimeDirectorResult struct {
	Title    string           `json:"title"`
	Scenes   []map[string]any `json:"scenes"`
	Shots    []map[string]any `json:"shots"`
	Provider string           `json:"provider"`
	Model    string           `json:"model,omitempty"`
}

func buildAnimeDirectorPrompts(storyText, animeStyle, aspectRatio, language string, shotCount int, castLines []string) (string, string) {
	styleDesc := "Japanese 2D cel-shaded anime television style, crisp clean lineart, vibrant flat shading"
	if animeStyle == "cn_cinematic" {
		styleDesc = "High-end Chinese 2D cinematic donghua painted anime style, rich lighting, atmospheric composition"
	}
	langGuide := "中文为主台词（text_primary），日语自然翻译作为双语副字幕（text_secondary）"
	if language == "ja" {
		langGuide = "自然地道的日语番剧台词作为主台词（text_primary），中文翻译作为双语副字幕（text_secondary）"
	} else if language == "zh" {
		langGuide = "中文国漫台词作为主台词（text_primary），text_secondary 留空"
	}

	sysPrompt := strings.Join([]string{
		"你是顶级 2D 动漫与 AI 漫剧分镜导演，擅长把故事大纲拆解为电影级结构化分镜脚本。",
		"必须严格输出单个 JSON 对象，不得包含任何 Markdown 代码块或多余解释。",
		"JSON 结构必须包含：",
		`- "title": 简短剧集标题`,
		`- "scenes": 数组，每项含 {"scene_id":"scene_1","title":"场景名","bgm_mode":"ace_step_1_5","bgm_prompt":"英文纯音乐配乐描述含 instrumental, no vocals","bgm_bpm":96}`,
		`- "shots": 长度为 ` + fmt.Sprintf("%d", shotCount) + ` 左右的数组，每项含：`,
		`  {"shot_id":"shot_01","scene_id":"scene_1","title":"镜头名","shot_type":"talking_single|talking_dual|action_i2v|action_flf2v|parallax_25d|establishing",`,
		`   "cast_ids":["角色ID"],"visual_prompt":"详细的 2D 画面构图/景别/动作/表情/光影描述（强调 2D 动漫风格）",`,
		`   "camera_motion":"slow push in|pan left|orbit|static medium|dynamic tracking","duration_seconds":4.0,`,
		`   "dialogues":[{"speaker_id":"角色ID","speaker_name":"角色名","text_primary":"主台词","text_secondary":"副字幕","language":"zh|ja","emotion_prompt":"情绪语气"}],`,
		`   "sfx_prompt":"英文环境与动作拟音描述","anime_sfx_tags":["whoosh"|"sparkle"|"impact_heavy"|"heartbeat"|"suspense_boom"],"transition_out":"cut|crossfade|flash_white|fade_black"}`,
		"镜头搭配建议：对话近景用 talking_single 或 talking_dual；打斗与爆发用 action_i2v 或 action_flf2v；旁白与情绪过渡用 parallax_25d 或 establishing。",
	}, "\n")

	var userParts []string
	userParts = append(userParts, fmt.Sprintf("目标画风：%s", styleDesc))
	userParts = append(userParts, fmt.Sprintf("目标画幅：%s，期望镜头数：%d", aspectRatio, shotCount))
	userParts = append(userParts, fmt.Sprintf("台词与字幕语言策略：%s", langGuide))
	if len(castLines) > 0 {
		userParts = append(userParts, "可用角色定妆库：\n"+strings.Join(castLines, "\n"))
	}
	userParts = append(userParts, "请将以下故事/剧本拆解为可直接渲染的分镜 JSON：\n"+storyText)
	return sysPrompt, strings.Join(userParts, "\n\n")
}

func buildOfflineAnimeStoryboardFallback(storyText, animeStyle, language string, shotCount int, defaultCastID, defaultCastName string) *colabOneAnimeDirectorResult {
	rawLines := strings.Split(strings.ReplaceAll(storyText, "\r\n", "\n"), "\n")
	chunks := make([]string, 0, shotCount)
	for _, ln := range rawLines {
		s := strings.TrimSpace(ln)
		if s != "" {
			chunks = append(chunks, s)
		}
	}
	if len(chunks) == 0 {
		chunks = []string{"夕阳天台上的命运重逢。"}
	}
	if len(chunks) > shotCount {
		chunks = chunks[:shotCount]
	}

	stylePrompt := "2D Japanese anime cel-shaded style, clean crisp lineart, cinematic lighting"
	if animeStyle == "cn_cinematic" {
		stylePrompt = "2D Chinese cinematic donghua anime illustration, luminous atmospheric lighting"
	}
	bgmPrompt := "emotional Japanese anime soundtrack, solo piano and strings, instrumental, no vocals"
	if animeStyle == "cn_cinematic" {
		bgmPrompt = "epic Chinese cinematic anime soundtrack, guzheng and orchestral strings, instrumental, no vocals"
	}

	lang := "zh"
	if language == "ja" {
		lang = "ja"
	}

	shots := make([]map[string]any, 0, len(chunks))
	for i, text := range chunks {
		shotType := "talking_single"
		if i == 0 && len(chunks) >= 3 {
			shotType = "parallax_25d"
		} else if i == len(chunks)-1 && len(chunks) >= 3 {
			shotType = "action_i2v"
		}
		castIDs := []string{}
		if defaultCastID != "" {
			castIDs = append(castIDs, defaultCastID)
		}
		dialogues := []map[string]any{}
		if shotType == "talking_single" || shotType == "parallax_25d" {
			dialogues = append(dialogues, map[string]any{
				"speaker_id":     defaultCastID,
				"speaker_name":   defaultCastName,
				"text_primary":   text,
				"text_secondary": "",
				"language":       lang,
				"emotion_prompt": "自然投入的动漫戏剧表演",
			})
		}
		shots = append(shots, map[string]any{
			"shot_id":          fmt.Sprintf("shot_%02d", i+1),
			"scene_id":         "scene_1",
			"title":            fmt.Sprintf("分镜 %d", i+1),
			"shot_type":        shotType,
			"cast_ids":         castIDs,
			"visual_prompt":    fmt.Sprintf("%s，%s", text, stylePrompt),
			"camera_motion":    "slow push in",
			"duration_seconds": 4.0,
			"dialogues":        dialogues,
			"sfx_prompt":       "gentle wind breeze and subtle anime ambience",
			"anime_sfx_tags":   []string{},
			"transition_out":   "cut",
			"seed":             202601 + i*17,
		})
	}
	return &colabOneAnimeDirectorResult{
		Title: "AI 2D 漫剧分镜草案",
		Scenes: []map[string]any{
			{
				"scene_id":   "scene_1",
				"title":      "主场景",
				"bgm_mode":   "ace_step_1_5",
				"bgm_prompt": bgmPrompt,
				"bgm_bpm":    96,
				"bgm_seed":   1024,
			},
		},
		Shots:    shots,
		Provider: "offline_fallback",
	}
}

func (c *ColabOneController) handleAnimeDirectorBreakdown(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	storyText := strings.TrimSpace(asString(payload["story_text"]))
	if storyText == "" {
		storyText = strings.TrimSpace(asString(payload["story"]))
	}
	if storyText == "" {
		return nil, errors.New("请先输入故事大纲或剧本内容")
	}
	if utf8.RuneCountInString(storyText) > 8000 {
		return nil, errors.New("故事文本不能超过 8000 字")
	}
	animeStyle := strings.ToLower(strings.TrimSpace(asString(payload["anime_style"])))
	if animeStyle != "cn_cinematic" {
		animeStyle = "jp_cel"
	}
	aspectRatio := strings.TrimSpace(asString(payload["aspect_ratio"]))
	if aspectRatio != "9:16" {
		aspectRatio = "16:9"
	}
	language := strings.ToLower(strings.TrimSpace(asString(payload["language"])))
	if language != "ja" && language != "zh" {
		language = "bilingual_zh_ja"
	}
	shotCount, ok := asInt(payload["shot_count"])
	if !ok || shotCount < 2 {
		shotCount = 6
	}
	if shotCount > 16 {
		shotCount = 16
	}

	castLines := []string{}
	defaultCastID := ""
	defaultCastName := "主角"
	for _, rawC := range asAnySlice(payload["cast"]) {
		cm := asMap(rawC)
		if cm == nil {
			continue
		}
		cid := strings.TrimSpace(asString(cm["id"]))
		cname := strings.TrimSpace(asString(cm["name"]))
		cdesc := strings.TrimSpace(asString(cm["appearance_prompt_zh"]))
		if cid == "" && cname == "" {
			continue
		}
		if defaultCastID == "" && cid != "" {
			defaultCastID = cid
			if cname != "" {
				defaultCastName = cname
			}
		}
		castLines = append(castLines, fmt.Sprintf("- ID=%s 名称=%s 外貌=%s", cid, cname, cdesc))
	}

	providerPref := strings.ToLower(strings.TrimSpace(asString(payload["provider"])))
	sysPrompt, userPrompt := buildAnimeDirectorPrompts(storyText, animeStyle, aspectRatio, language, shotCount, castLines)

	// Select configured external AI provider (OpenAI or Volcengine) if available.
	allowHostKeys := asBool(payload["_allow_host_api_keys"])
	var chosenProfile *aiprovider.ColabOneAIProviderProfile
	usingHostKey := false
	order := []string{aiprovider.ColabOneProviderOpenAI, aiprovider.ColabOneProviderVolcengine}
	if providerPref == aiprovider.ColabOneProviderVolcengine {
		order = []string{aiprovider.ColabOneProviderVolcengine, aiprovider.ColabOneProviderOpenAI}
	}
	if providerPref != "offline" {
		for _, pid := range order {
			resolved := c.resolveAIProviderForScope(shareID, pid, allowHostKeys)
			prof := resolved.Profile
			if strings.TrimSpace(prof.APIKey) != "" && strings.TrimSpace(prof.TextModel) != "" {
				p := prof
				chosenProfile = &p
				usingHostKey = resolved.UsingHostKey
				break
			}
		}
	}

	if chosenProfile == nil {
		return buildOfflineAnimeStoryboardFallback(storyText, animeStyle, language, shotCount, defaultCastID, defaultCastName), nil
	}

	allowLoopback := !asBool(payload["_forbid_loopback"])
	if !allowLoopback {
		if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(chosenProfile.BaseURL, false); urlErr != nil {
			return nil, urlErr
		}
	}

	jsonStr, modelName, err := c.aiProviderClient().ChatCompleteJSON(ctx, *chosenProfile, sysPrompt, userPrompt, chosenProfile.ProviderID+".anime_director")
	if err != nil {
		if usingHostKey {
			return nil, sanitizeShareHostProviderError(err, *chosenProfile)
		}
		return nil, err
	}
	var parsed struct {
		Title  string           `json:"title"`
		Scenes []map[string]any `json:"scenes"`
		Shots  []map[string]any `json:"shots"`
	}
	if err := json.Unmarshal([]byte(jsonStr), &parsed); err != nil || len(parsed.Shots) == 0 {
		return nil, errors.New("AI 导演返回的分镜 JSON 缺少有效分镜，请重试")
	}
	cleanScenes, cleanShots := sanitizeAnimeDirectorBreakdown(parsed.Scenes, parsed.Shots, defaultCastID, defaultCastName)
	return &colabOneAnimeDirectorResult{
		Title:    strings.TrimSpace(parsed.Title),
		Scenes:   cleanScenes,
		Shots:    cleanShots,
		Provider: chosenProfile.ProviderID,
		Model:    modelName,
	}, nil
}

func (c *ColabOneController) shareAnimeTaskTarget(shareID string, payload map[string]any) (string, string, error) {
	if shareID == "" {
		return "", "", nil
	}
	taskID := asString(payload["_share_task_id"])
	decoded, err := hex.DecodeString(taskID)
	if err != nil || len(decoded) != 16 || hex.EncodeToString(decoded) != taskID {
		return "", "", errors.New("分享动漫生成任务编号无效")
	}
	endpoint := asTrimmedString(payload["_share_runtime_id"])
	c.mu.Lock()
	rt := asMap(c.data["runtime"])
	ready := asString(rt["state"]) == "ready"
	currentEP := asTrimmedString(rt["id"])
	supported := runtimeSupportsCapability(rt, colabOneAnimeGenTaskCapability)
	c.mu.Unlock()
	if endpoint == "" || !ready || endpoint != currentEP {
		return "", "", errors.New("分享使用的算力实例已切换或暂未就绪，请刷新后重试")
	}
	if !supported {
		return "", "", errors.New("当前远端服务暂不支持分享动漫任务管理，请联系分享者升级算力服务后再试")
	}
	return taskID, endpoint, nil
}

func (c *ColabOneController) forwardAnimeRemotePost(ctx context.Context, remotePath string, payload map[string]any, timeout time.Duration, needHFToken bool) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	endpoint := strings.TrimSpace(c.activeEndpoint())
	taskID := ""
	if shareID != "" && needHFToken {
		var pinnedEP string
		taskID, pinnedEP, err = c.shareAnimeTaskTarget(shareID, payload)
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
			return nil, errors.New(colabOneAnimeRemoteUpgradeHint)
		}
		return nil, err
	}
	return res, nil
}

func (c *ColabOneController) handleAnimeCastGenerateViews(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAnimeRemotePost(ctx, "comfyui/anime/cast-generate", payload, 30*time.Minute, true)
}

func (c *ColabOneController) handleAnimeKeyframeGenerate(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAnimeRemotePost(ctx, "comfyui/anime/keyframe-generate", payload, 30*time.Minute, true)
}

func (c *ColabOneController) handleAnimeKeyframeEdit(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAnimeRemotePost(ctx, "comfyui/anime/keyframe-edit", payload, 20*time.Minute, true)
}

func (c *ColabOneController) handleAnimeCacheStatus(ctx context.Context, _ map[string]any) (any, error) {
	endpoint := strings.TrimSpace(c.activeEndpoint())
	if endpoint == "" {
		return nil, errors.New("当前没有运行中的远端 Colab GPU 实例，请先启动 GPU")
	}
	res, err := c.remote(ctx, "GET", "comfyui/anime/cache", nil, endpoint, 30*time.Second)
	if err != nil {
		if isMissingRemoteRoute404(err) {
			return nil, errors.New(colabOneAnimeRemoteUpgradeHint)
		}
		return nil, err
	}
	return res, nil
}

func (c *ColabOneController) handleAnimeCacheClear(ctx context.Context, payload map[string]any) (any, error) {
	return c.forwardAnimeRemotePost(ctx, "comfyui/anime/cache/clear", payload, 60*time.Second, false)
}
