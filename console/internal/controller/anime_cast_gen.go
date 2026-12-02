package controller

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"image"
	"image/draw"
	_ "image/jpeg"
	"image/png"
	"math"
	"strings"
	"time"
	"unicode/utf8"

	_ "golang.org/x/image/webp"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

const (
	colabOneAnimeGenTaskKind = "comfyui_anime_gen"
)

// normalizeAnimeImageEngine canonicalizes 2D anime image engine identifiers across
// Colab open-weight SOTA engines (Qwen-Image-2.1, MiniMax-H3, FLUX.2 [dev]) and
// zero-GPU official third-party APIs (Volcengine Seedream, OpenAI).
// External API engines strictly match canonical "api_volcengine" / "api_openai"
// so share-mode gating and controller dispatch can never diverge.
func normalizeAnimeImageEngine(raw string) string {
	switch strings.ToLower(strings.TrimSpace(raw)) {
	case "minimax_h3", "colab_minimax_h3", "minimax":
		return "colab_minimax_h3"
	case "flux2", "colab_flux2", "flux.2":
		return "colab_flux2"
	case "api_volcengine":
		return "api_volcengine"
	case "api_openai":
		return "api_openai"
	case "colab_qwen_edit", "qwen_edit":
		return "colab_qwen_edit"
	default:
		return "colab_qwen21"
	}
}

func isAnimeExternalAPIEngine(engine string) bool {
	return engine == "api_volcengine" || engine == "api_openai"
}

func animeRemoteEngineParam(canonical string) string {
	switch canonical {
	case "colab_minimax_h3":
		return "minimax_h3"
	case "colab_flux2":
		return "flux2"
	default:
		return "qwen21"
	}
}

func animeDimensionsForEngine(engine, aspect string) (int, int) {
	ar := strings.TrimSpace(aspect)
	switch engine {
	case "api_volcengine":
		// Volcengine Seedream 4.5/5.x requires >= 3,686,400 total pixels (2K floor).
		switch ar {
		case "16:9":
			return 2560, 1440
		case "9:16":
			return 1440, 2560
		case "1:1":
			return 2048, 2048
		default: // "3:4"
			return 1728, 2304
		}
	case "api_openai":
		switch ar {
		case "16:9":
			return 1792, 1024
		case "9:16":
			return 1152, 2048
		case "1:1":
			return 1536, 1536
		default: // "3:4"
			return 1344, 1792
		}
	default:
		switch ar {
		case "16:9":
			return 1536, 896
		case "9:16":
			return 896, 1536
		case "1:1":
			return 1024, 1024
		default: // "3:4"
			return 1024, 1344
		}
	}
}

func animeRoleLabelZh(role string) string {
	switch strings.ToLower(strings.TrimSpace(role)) {
	case "front":
		return "正面立绘"
	case "side":
		return "45° 侧面"
	case "back":
		return "背面视图"
	case "closeup":
		return "面部特写"
	case "expression_happy":
		return "开心表情"
	case "expression_angry":
		return "战斗/愤怒表情"
	case "expression_sad":
		return "悲伤/特写表情"
	case "scene_wide":
		return "场景全景"
	case "prop_main":
		return "道具主视图"
	case "prop_detail":
		return "道具细节特写"
	default:
		return role
	}
}

func animeStyleGuardrailClause(animeStyle string) string {
	if strings.EqualFold(strings.TrimSpace(animeStyle), "cn_cinematic") {
		return "2D Chinese cinematic donghua anime film illustration style, luminous atmospheric lighting, refined hand-painted 2D anime brushwork, crisp facial lineart, rich harmonious color palette. Strictly 2D drawn anime art (NEVER 3D CGI render, NEVER photorealistic photography, NEVER plastic 3D skin, zero text, zero watermark)."
	}
	return "2D Japanese TV anime cel-shaded illustration style, clean razor-sharp ink lineart, vibrant flat cel shading with crisp shadow boundaries, expressive hand-drawn anime eyes, studio-grade anime key visual aesthetic. Strictly 2D hand-drawn cel anime (NEVER 3D CGI render, NEVER photorealistic photography, NEVER muddy oil paint, zero text, zero watermark)."
}

func buildAnimeRoleDirective(role, category string, hasAnchor bool) string {
	identityLock := ""
	if hasAnchor {
		identityLock = "IDENTITY & DESIGN LOCK: Depict the EXACT same 2D anime subject from the reference image(s) with 100% identical face, eyes, hairstyle, hair color, body proportions, outfit details, colors, accessories, and exact same 2D lineart/shading style. "
	}
	switch strings.ToLower(strings.TrimSpace(role)) {
	case "side":
		return identityLock + "Full-body 45-degree three-quarter side profile standing turnaround sheet view, cleanly showing side silhouette, hairstyle profile, and costume side details on a clean neutral studio backdrop."
	case "back":
		return identityLock + "Complete head-to-toe rear back view facing away from the camera, cleanly showing back hairstyle, collar, cape/coat back, and complete rear silhouette on a clean neutral studio backdrop."
	case "closeup":
		return identityLock + "High-detail bust-up close-up 2D anime portrait facing the camera, crisp focus on expressive anime eyes, facial structure, and hair strands on a clean neutral backdrop."
	case "expression_happy":
		return identityLock + "Bust-up close-up 2D anime expression portrait with a radiant joyful warm smile and sparkling anime eyes on a clean neutral backdrop."
	case "expression_angry":
		return identityLock + "Bust-up close-up 2D anime expression portrait with fierce determined battle gaze, furrowed brows, and intense anime energy on a clean neutral backdrop."
	case "expression_sad":
		return identityLock + "Bust-up close-up 2D anime expression portrait with gentle melancholic teary eyes and soft emotional shading on a clean neutral backdrop."
	case "scene_wide":
		return identityLock + "Wide establishing 2D anime background art painting with atmospheric depth, rich architectural or environmental detail, zero characters, cinematic anime background quality."
	case "prop_main":
		return identityLock + "Clean centered 2D anime prop/weapon design reference sheet showing full silhouette, materials, motifs, and color accents on a clean neutral studio background."
	case "prop_detail":
		return identityLock + "Close-up 2D anime prop detail sheet highlighting engravings, glowing core, materials, and texture accents on a clean neutral studio background."
	default:
		if strings.EqualFold(category, "scene") {
			return identityLock + "Wide establishing 2D anime background art painting with atmospheric depth and lighting, no characters."
		}
		if strings.EqualFold(category, "prop") {
			return identityLock + "Centered full-view 2D anime prop design reference sheet on a clean neutral studio background."
		}
		return identityLock + "Full-body front-facing standing 2D anime character design reference sheet (standing portrait, head to toe cleanly framed in center, clean solid light-neutral studio background, clear readable costume silhouette and accessories)."
	}
}

func buildAnimeAPIGenPrompt(basePrompt, animeStyle, role, category, customViewPrompt string, hasAnchor bool) string {
	styleClause := animeStyleGuardrailClause(animeStyle)
	roleClause := strings.TrimSpace(customViewPrompt)
	if roleClause == "" {
		roleClause = buildAnimeRoleDirective(role, category, hasAnchor)
	} else if hasAnchor {
		roleClause = "IDENTITY & DESIGN LOCK: Keep the EXACT same 2D anime subject, face, hair, outfit, and 2D art style from the reference image(s). " + roleClause
	}
	base := strings.TrimSpace(basePrompt)
	parts := []string{styleClause, roleClause}
	if base != "" {
		parts = append(parts, "Subject specification: "+base)
	}
	return strings.TrimSpace(strings.Join(parts, " "))
}

func buildAnimeAPIEditPrompt(instruction, animeStyle string, hasMask bool) string {
	styleClause := animeStyleGuardrailClause(animeStyle)
	lockClause := "SURGICAL 2D ANIME EDIT: Strictly preserve the original 2D anime character identity, facial structure, pose, framing, composition, lighting, background, and exact 2D art style from the source image."
	if hasMask {
		lockClause += " ONLY modify pixels inside the highlighted/transparent masked edit region according to the user's instruction; keep every area outside the mask 100% identical and seamlessly blended."
	} else {
		lockClause += " Only change the exact attributes requested in the instruction below while keeping everything else unchanged."
	}
	return strings.TrimSpace(styleClause + " " + lockClause + " Edit instruction: " + strings.TrimSpace(instruction))
}

func decodeDataURLImages(rawItems []any, maxCount int) ([]aiprovider.ColabOneReferenceImage, error) {
	out := make([]aiprovider.ColabOneReferenceImage, 0, len(rawItems))
	for i, item := range rawItems {
		if len(out) >= maxCount {
			break
		}
		raw := strings.TrimSpace(asString(item))
		if raw == "" {
			continue
		}
		data, mimeType, err := decodeBase64ImageInput(raw)
		if err != nil {
			return nil, fmt.Errorf("第 %d 张参考图无效：%w", i+1, err)
		}
		out = append(out, aiprovider.ColabOneReferenceImage{
			Filename: fmt.Sprintf("anime_ref_%d.%s", i+1, extFromImageMIME(mimeType)),
			MIME:     mimeType,
			Data:     data,
		})
	}
	return out, nil
}

// prepareAnimeOpenAISourceAndMask ensures both source and mask are valid RGBA PNGs
// of identical pixel dimensions for OpenAI /images/edits native mask inpainting.
func prepareAnimeOpenAISourceAndMask(srcBytes, maskBytes []byte) ([]byte, []byte, bool, error) {
	srcImg, _, err := image.Decode(bytes.NewReader(srcBytes))
	if err != nil {
		return nil, nil, false, fmt.Errorf("解析待编辑原图失败：%w", err)
	}
	srcRGBA := cloneImageToRGBA(srcImg)
	w, h := srcRGBA.Bounds().Dx(), srcRGBA.Bounds().Dy()

	var srcBuf bytes.Buffer
	if err := png.Encode(&srcBuf, srcRGBA); err != nil {
		return nil, nil, false, fmt.Errorf("编码原图 PNG 失败：%w", err)
	}
	if len(maskBytes) == 0 {
		return srcBuf.Bytes(), nil, false, nil
	}

	maskImg, _, err := image.Decode(bytes.NewReader(maskBytes))
	if err != nil {
		return nil, nil, false, fmt.Errorf("解析局部涂抹蒙版失败：%w", err)
	}
	maskRGBA := cloneImageToRGBA(maskImg)
	if maskRGBA.Bounds().Dx() != w || maskRGBA.Bounds().Dy() != h {
		maskRGBA = resizeRGBABilinear(maskRGBA, w, h)
	}

	// Verify whether any pixel is painted as editable (alpha < 240 in OpenAI convention).
	hasEditable := false
	for y := 0; y < h && !hasEditable; y++ {
		row := maskRGBA.Pix[y*maskRGBA.Stride:]
		for x := 0; x < w; x++ {
			if row[x*4+3] < 240 {
				hasEditable = true
				break
			}
		}
	}
	if !hasEditable {
		return srcBuf.Bytes(), nil, false, nil
	}

	var maskBuf bytes.Buffer
	if err := png.Encode(&maskBuf, maskRGBA); err != nil {
		return nil, nil, false, fmt.Errorf("编码蒙版 PNG 失败：%w", err)
	}
	return srcBuf.Bytes(), maskBuf.Bytes(), true, nil
}

// boxBlurFloatGrid runs a fast O(W*H) separable box blur on a [0..1] alpha weight map
// to produce silky feathered transitions around user-brushed local edit regions.
func boxBlurFloatGrid(grid []float32, w, h, radius int) []float32 {
	if radius <= 0 || w <= 0 || h <= 0 {
		return grid
	}
	tmp := make([]float32, w*h)
	out := make([]float32, w*h)
	win := float32(2*radius + 1)

	// Horizontal pass
	for y := 0; y < h; y++ {
		rowOff := y * w
		var acc float32
		for k := -radius; k <= radius; k++ {
			sx := k
			if sx < 0 {
				sx = 0
			} else if sx >= w {
				sx = w - 1
			}
			acc += grid[rowOff+sx]
		}
		for x := 0; x < w; x++ {
			tmp[rowOff+x] = acc / win
			outX := x - radius
			if outX < 0 {
				outX = 0
			}
			inX := x + radius + 1
			if inX >= w {
				inX = w - 1
			}
			acc += grid[rowOff+inX] - grid[rowOff+outX]
		}
	}

	// Vertical pass
	for x := 0; x < w; x++ {
		var acc float32
		for k := -radius; k <= radius; k++ {
			sy := k
			if sy < 0 {
				sy = 0
			} else if sy >= h {
				sy = h - 1
			}
			acc += tmp[sy*w+x]
		}
		for y := 0; y < h; y++ {
			out[y*w+x] = acc / win
			outY := y - radius
			if outY < 0 {
				outY = 0
			}
			inY := y + radius + 1
			if inY >= h {
				inY = h - 1
			}
			acc += tmp[inY*w+x] - tmp[outY*w+x]
		}
	}
	return out
}

// compositeAnimeMaskedEdit blends editedBytes back onto srcBytes strictly inside the
// user-brushed edit region (alpha == 0 in maskBytes) with a smooth feathered boundary,
// locking 100% of unbrushed pixels verbatim for Seedream and Qwen-Image-Edit.
func compositeAnimeMaskedEdit(srcBytes, editedBytes, maskBytes []byte) ([]byte, error) {
	srcImg, _, err := image.Decode(bytes.NewReader(srcBytes))
	if err != nil {
		return nil, fmt.Errorf("解码原图失败：%w", err)
	}
	editImg, _, err := image.Decode(bytes.NewReader(editedBytes))
	if err != nil {
		return nil, fmt.Errorf("解码精修结果失败：%w", err)
	}
	maskImg, _, err := image.Decode(bytes.NewReader(maskBytes))
	if err != nil {
		return nil, fmt.Errorf("解码蒙版失败：%w", err)
	}

	srcRGBA := cloneImageToRGBA(srcImg)
	w, h := srcRGBA.Bounds().Dx(), srcRGBA.Bounds().Dy()
	editRGBA := cloneImageToRGBA(editImg)
	if editRGBA.Bounds().Dx() != w || editRGBA.Bounds().Dy() != h {
		editRGBA = resizeRGBABilinear(editRGBA, w, h)
	}
	maskRGBA := cloneImageToRGBA(maskImg)
	if maskRGBA.Bounds().Dx() != w || maskRGBA.Bounds().Dy() != h {
		maskRGBA = resizeRGBABilinear(maskRGBA, w, h)
	}

	weights := make([]float32, w*h)
	hasPainted := false
	for y := 0; y < h; y++ {
		mRow := maskRGBA.Pix[y*maskRGBA.Stride:]
		rowOff := y * w
		for x := 0; x < w; x++ {
			alpha := mRow[x*4+3]
			if alpha < 250 {
				hasPainted = true
				weights[rowOff+x] = float32(255-alpha) / 255.0
			}
		}
	}
	if !hasPainted {
		return editedBytes, nil
	}

	// Feather radius proportional to image scale (capped to [4..16] px), two box passes approximate Gaussian.
	minSide := w
	if h < minSide {
		minSide = h
	}
	radius := int(math.Round(float64(minSide) * 0.01))
	if radius < 4 {
		radius = 4
	} else if radius > 16 {
		radius = 16
	}
	feathered := boxBlurFloatGrid(boxBlurFloatGrid(weights, w, h, radius), w, h, radius)

	out := image.NewRGBA(image.Rect(0, 0, w, h))
	draw.Draw(out, out.Bounds(), srcRGBA, image.Point{}, draw.Src)
	for y := 0; y < h; y++ {
		sRow := srcRGBA.Pix[y*srcRGBA.Stride:]
		eRow := editRGBA.Pix[y*editRGBA.Stride:]
		oRow := out.Pix[y*out.Stride:]
		rowOff := y * w
		for x := 0; x < w; x++ {
			t := feathered[rowOff+x]
			if t <= 0.001 {
				continue
			}
			if t >= 0.999 {
				o := x * 4
				oRow[o+0] = eRow[o+0]
				oRow[o+1] = eRow[o+1]
				oRow[o+2] = eRow[o+2]
				oRow[o+3] = 255
				continue
			}
			inv := 1.0 - t
			o := x * 4
			oRow[o+0] = uint8(float32(sRow[o+0])*inv + float32(eRow[o+0])*t + 0.5)
			oRow[o+1] = uint8(float32(sRow[o+1])*inv + float32(eRow[o+1])*t + 0.5)
			oRow[o+2] = uint8(float32(sRow[o+2])*inv + float32(eRow[o+2])*t + 0.5)
			oRow[o+3] = 255
		}
	}

	var buf bytes.Buffer
	if err := png.Encode(&buf, out); err != nil {
		return nil, fmt.Errorf("编码局部合成结果失败：%w", err)
	}
	return buf.Bytes(), nil
}

func (c *ColabOneController) resolveAnimeExternalProvider(
	shareID, engine string,
	payload map[string]any,
) (string, colabOneResolvedAIProvider, string, error) {
	pid := aiprovider.ColabOneProviderVolcengine
	if engine == "api_openai" {
		pid = aiprovider.ColabOneProviderOpenAI
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	allowHostKeys := parseColabOneAllowHostAPIKeys(shareID, payload)
	resolved := c.resolveAIProviderForScope(shareID, pid, allowHostKeys)
	prof := resolved.Profile
	if !allowLoopback && !resolved.UsingHostKey {
		if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(prof.BaseURL, false); urlErr != nil {
			return "", colabOneResolvedAIProvider{}, "", urlErr
		}
	}
	modelName := strings.TrimSpace(prof.ImageModel)
	if modelName == "" {
		modelName = aiprovider.DefaultColabOneAIProviderProfile(pid).ImageModel
	}
	return pid, resolved, modelName, nil
}

func (c *ColabOneController) handleAnimeCastGenerateViews(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	engine := normalizeAnimeImageEngine(asString(payload["engine"]))
	if !isAnimeExternalAPIEngine(engine) {
		fwd := make(map[string]any, len(payload)+1)
		for k, v := range payload {
			fwd[k] = v
		}
		fwd["engine"] = animeRemoteEngineParam(engine)
		return c.forwardAnimeRemotePost(ctx, "comfyui/anime/cast-generate", fwd, 30*time.Minute, true)
	}

	shareTaskID, err := colabOneFashionShareTaskID(shareID, payload)
	if err != nil {
		return nil, err
	}
	pid, resolved, modelName, err := c.resolveAnimeExternalProvider(shareID, engine, payload)
	if err != nil {
		return nil, err
	}
	prof := resolved.Profile

	animeStyle := strings.ToLower(strings.TrimSpace(asString(payload["anime_style"])))
	if animeStyle != "cn_cinematic" {
		animeStyle = "jp_cel"
	}
	category := strings.ToLower(strings.TrimSpace(asString(payload["category"])))
	if category != "scene" && category != "prop" {
		category = "character"
	}
	aspect := strings.TrimSpace(asString(payload["aspect_ratio"]))
	if aspect == "" {
		if category == "scene" {
			aspect = "16:9"
		} else {
			aspect = "3:4"
		}
	}
	basePrompt := strings.TrimSpace(asString(payload["prompt"]))
	if utf8.RuneCountInString(basePrompt) > 4000 {
		return nil, errors.New("定妆设定提示词过长，请控制在 4000 字以内")
	}
	step := strings.ToLower(strings.TrimSpace(asString(payload["step"])))
	if step != "hero" {
		step = "views"
	}
	refs, err := decodeDataURLImages(asAnySlice(payload["reference_images"]), 4)
	if err != nil {
		return nil, err
	}
	if basePrompt == "" && len(refs) == 0 {
		return nil, errors.New("请先填写角色/场景外貌描述，或上传一张参考定妆照")
	}

	viewPromptMap := make(map[string]string)
	if rawVP := asMap(payload["view_prompts"]); rawVP != nil {
		for k, v := range rawVP {
			if s := strings.TrimSpace(asString(v)); s != "" {
				viewPromptMap[strings.ToLower(strings.TrimSpace(k))] = s
			}
		}
	}

	w, h := animeDimensionsForEngine(engine, aspect)
	providerLabel := fashionTryonProviderLabel(pid)

	if step == "hero" {
		count := 2
		if v, ok := asInt(payload["count"]); ok && v >= 1 && v <= 4 {
			count = v
		}
		primaryRole := "front"
		if category == "scene" {
			primaryRole = "scene_wide"
		} else if category == "prop" {
			primaryRole = "prop_main"
		}
		fullPrompt := buildAnimeAPIGenPrompt(basePrompt, animeStyle, primaryRole, category, viewPromptMap[primaryRole], len(refs) > 0)
		task, taskCtx, err := c.startLocalTaskWithID(
			shareTaskID,
			colabOneAnimeGenTaskKind,
			engine,
			"2D 动漫捏角色定妆 · "+providerLabel,
			fmt.Sprintf("%s 候选 ×%d · %s · %dx%d", animeRoleLabelZh(primaryRole), count, modelName, w, h),
		)
		if err != nil {
			return nil, err
		}
		callCtx, cancelCall := colabOneMergeCancelContext(ctx, taskCtx)
		defer cancelCall()
		finished := false
		defer func() {
			if !finished {
				c.finishLocalTask(task.ID, "failed", "2D 定妆候选图生成中断", "")
			}
		}()
		if resolved.UsingHostKey && !c.isShareHostAPIKeyStillAuthorized(shareID) {
			const deniedMsg = "管理员已关闭分享工作流使用管理员 API 密钥的权限"
			c.finishLocalTask(task.ID, "failed", "2D 定妆生成已中止", deniedMsg)
			finished = true
			return nil, errors.New(deniedMsg)
		}
		startMsg := fmt.Sprintf("正在调用 %s（%s · %dx%d）生成 %d 张 2D 动漫主定妆候选...", providerLabel, modelName, w, h, count)
		c.updateLocalTask(task.ID, 0.2, startMsg, startMsg, "info")

		imgs, genErr := c.aiProviderClient().GenerateOrEditImages(callCtx, prof, aiprovider.ColabOneImageGenRequest{
			Prompt:     fullPrompt,
			Width:      w,
			Height:     h,
			Count:      count,
			Quality:    "high",
			References: refs,
		})
		if genErr != nil {
			if errors.Is(genErr, context.Canceled) || callCtx.Err() != nil {
				c.finishLocalTask(task.ID, "cancelled", "2D 定妆生成已取消", "")
				finished = true
				return nil, errors.New("2D 定妆生成已取消")
			}
			if resolved.UsingHostKey {
				genErr = sanitizeShareHostProviderError(genErr, prof)
			}
			c.finishLocalTask(task.ID, "failed", "2D 定妆生成失败", genErr.Error())
			finished = true
			return nil, genErr
		}
		viewsOut := make([]map[string]any, 0, len(imgs))
		for i, img := range imgs {
			sum := sha256.Sum256(img.Data)
			b64 := base64.StdEncoding.EncodeToString(img.Data)
			viewsOut = append(viewsOut, map[string]any{
				"id":       newRandomHex32ID()[:12],
				"role":     primaryRole,
				"filename": fmt.Sprintf("anime_%s_%d.%s", primaryRole, i+1, img.Ext),
				"mime":     img.MIME,
				"sha256":   hex.EncodeToString(sum[:]),
				"data_url": "data:" + img.MIME + ";base64," + b64,
			})
		}
		doneMsg := fmt.Sprintf("已通过 %s 生成 %d 张 2D 动漫主定妆候选", modelName, len(viewsOut))
		if !c.finishLocalTaskWithContext(callCtx, task.ID, "completed", doneMsg, "") {
			c.finishLocalTask(task.ID, "cancelled", "2D 定妆生成已取消", "")
			finished = true
			return nil, errors.New("2D 定妆生成已取消")
		}
		finished = true
		return map[string]any{
			"ok":      true,
			"task_id": task.ID,
			"engine":  engine,
			"model":   modelName,
			"views":   viewsOut,
		}, nil
	}

	// Step 2 (or direct multi-view turnaround): lock anchor reference & generate each selected role.
	rawRoles := asAnySlice(payload["roles"])
	roles := make([]string, 0, len(rawRoles))
	for _, r := range rawRoles {
		rk := strings.ToLower(strings.TrimSpace(asString(r)))
		if rk != "" && validAnimeRoles[rk] {
			roles = append(roles, rk)
		}
		if len(roles) >= 6 {
			break
		}
	}
	if len(roles) == 0 {
		switch category {
		case "scene":
			roles = []string{"scene_wide"}
		case "prop":
			roles = []string{"prop_main", "prop_detail"}
		default:
			roles = []string{"front", "side", "back", "expression_happy"}
		}
	}

	task, taskCtx, err := c.startLocalTaskWithID(
		shareTaskID,
		colabOneAnimeGenTaskKind,
		engine,
		"2D 动漫多视角定妆 · "+providerLabel,
		fmt.Sprintf("多视角 ×%d · %s · %dx%d", len(roles), modelName, w, h),
	)
	if err != nil {
		return nil, err
	}
	callCtx, cancelCall := colabOneMergeCancelContext(ctx, taskCtx)
	defer cancelCall()
	finished := false
	defer func() {
		if !finished {
			c.finishLocalTask(task.ID, "failed", "2D 多视角定妆生成中断", "")
		}
	}()

	anchorRefs := append([]aiprovider.ColabOneReferenceImage(nil), refs...)
	viewsOut := make([]map[string]any, 0, len(roles))
	for idx, role := range roles {
		if callCtx.Err() != nil {
			c.finishLocalTask(task.ID, "cancelled", "2D 多视角定妆已取消", "")
			finished = true
			return nil, errors.New("2D 多视角定妆已取消")
		}
		if resolved.UsingHostKey && !c.isShareHostAPIKeyStillAuthorized(shareID) {
			const deniedMsg = "管理员已关闭分享工作流使用管理员 API 密钥的权限"
			c.finishLocalTask(task.ID, "failed", "2D 多视角定妆已中止", deniedMsg)
			finished = true
			return nil, errors.New(deniedMsg)
		}
		rLabel := animeRoleLabelZh(role)
		stepMsg := fmt.Sprintf("正在调用 %s 生成第 %d/%d 视角：%s...", modelName, idx+1, len(roles), rLabel)
		c.updateLocalTask(task.ID, 0.1+0.85*(float64(idx)/float64(len(roles))), stepMsg, stepMsg, "info")

		fullPrompt := buildAnimeAPIGenPrompt(basePrompt, animeStyle, role, category, viewPromptMap[role], len(anchorRefs) > 0)
		imgs, genErr := c.aiProviderClient().GenerateOrEditImages(callCtx, prof, aiprovider.ColabOneImageGenRequest{
			Prompt:     fullPrompt,
			Width:      w,
			Height:     h,
			Count:      1,
			Quality:    "high",
			References: anchorRefs,
		})
		if genErr != nil {
			if errors.Is(genErr, context.Canceled) || callCtx.Err() != nil {
				c.finishLocalTask(task.ID, "cancelled", "2D 多视角定妆已取消", "")
				finished = true
				return nil, errors.New("2D 多视角定妆已取消")
			}
			if resolved.UsingHostKey {
				genErr = sanitizeShareHostProviderError(genErr, prof)
			}
			c.finishLocalTask(task.ID, "failed", fmt.Sprintf("生成「%s」失败", rLabel), genErr.Error())
			finished = true
			return nil, fmt.Errorf("生成「%s」失败：%w", rLabel, genErr)
		}
		if len(imgs) == 0 {
			emptyErr := fmt.Errorf("图像服务未返回「%s」视图", rLabel)
			c.finishLocalTask(task.ID, "failed", fmt.Sprintf("生成「%s」失败", rLabel), emptyErr.Error())
			finished = true
			return nil, emptyErr
		}
		img := imgs[0]
		sum := sha256.Sum256(img.Data)
		b64 := base64.StdEncoding.EncodeToString(img.Data)
		viewsOut = append(viewsOut, map[string]any{
			"id":       newRandomHex32ID()[:12],
			"role":     role,
			"filename": fmt.Sprintf("anime_%s.%s", role, img.Ext),
			"mime":     img.MIME,
			"sha256":   hex.EncodeToString(sum[:]),
			"data_url": "data:" + img.MIME + ";base64," + b64,
		})
		// If no anchor was supplied initially, lock the first generated image for subsequent angles.
		if idx == 0 && len(anchorRefs) == 0 {
			anchorRefs = append(anchorRefs, aiprovider.ColabOneReferenceImage{
				Filename: fmt.Sprintf("anime_anchor.%s", img.Ext),
				MIME:     img.MIME,
				Data:     img.Data,
				Role:     role,
			})
		}
	}

	doneMsg := fmt.Sprintf("已完成 %d 张 2D 动漫定妆照生成", len(viewsOut))
	if !c.finishLocalTaskWithContext(callCtx, task.ID, "completed", doneMsg, "") {
		c.finishLocalTask(task.ID, "cancelled", "2D 多视角定妆已取消", "")
		finished = true
		return nil, errors.New("2D 多视角定妆已取消")
	}
	finished = true
	return map[string]any{
		"ok":      true,
		"task_id": task.ID,
		"engine":  engine,
		"model":   modelName,
		"views":   viewsOut,
	}, nil
}

func (c *ColabOneController) handleAnimeKeyframeGenerate(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	engine := normalizeAnimeImageEngine(asString(payload["engine"]))
	if !isAnimeExternalAPIEngine(engine) {
		fwd := make(map[string]any, len(payload)+1)
		for k, v := range payload {
			fwd[k] = v
		}
		fwd["engine"] = animeRemoteEngineParam(engine)
		return c.forwardAnimeRemotePost(ctx, "comfyui/anime/keyframe-generate", fwd, 30*time.Minute, true)
	}

	shareTaskID, err := colabOneFashionShareTaskID(shareID, payload)
	if err != nil {
		return nil, err
	}
	pid, resolved, modelName, err := c.resolveAnimeExternalProvider(shareID, engine, payload)
	if err != nil {
		return nil, err
	}
	prof := resolved.Profile

	prompt := strings.TrimSpace(asString(payload["prompt"]))
	if prompt == "" {
		return nil, errors.New("请先填写该镜头的画面描述")
	}
	animeStyle := strings.ToLower(strings.TrimSpace(asString(payload["anime_style"])))
	if animeStyle != "cn_cinematic" {
		animeStyle = "jp_cel"
	}
	aspect := strings.TrimSpace(asString(payload["aspect_ratio"]))
	if aspect == "" {
		aspect = "16:9"
	}
	refs, err := decodeDataURLImages(asAnySlice(payload["reference_images"]), 8)
	if err != nil {
		return nil, err
	}
	w, h := animeDimensionsForEngine(engine, aspect)
	providerLabel := fashionTryonProviderLabel(pid)
	shotID := strings.TrimSpace(asString(payload["shot_id"]))

	task, taskCtx, err := c.startLocalTaskWithID(
		shareTaskID,
		colabOneAnimeGenTaskKind,
		engine,
		"2D 动漫关键帧生成 · "+providerLabel,
		fmt.Sprintf("%s · %s · %dx%d", shotID, modelName, w, h),
	)
	if err != nil {
		return nil, err
	}
	callCtx, cancelCall := colabOneMergeCancelContext(ctx, taskCtx)
	defer cancelCall()
	finished := false
	defer func() {
		if !finished {
			c.finishLocalTask(task.ID, "failed", "分镜关键帧生成中断", "")
		}
	}()

	fullPrompt := animeStyleGuardrailClause(animeStyle)
	if len(refs) > 0 {
		fullPrompt += " Maintain strict character and background visual consistency with the provided reference images."
	}
	fullPrompt += " Anime storyboard keyframe composition: " + prompt

	if resolved.UsingHostKey && !c.isShareHostAPIKeyStillAuthorized(shareID) {
		const deniedMsg = "管理员已关闭分享工作流使用管理员 API 密钥的权限"
		c.finishLocalTask(task.ID, "failed", "分镜关键帧生成已中止", deniedMsg)
		finished = true
		return nil, errors.New(deniedMsg)
	}
	c.updateLocalTask(task.ID, 0.25, fmt.Sprintf("正在调用 %s 生成 2D 关键帧...", modelName), "", "info")
	imgs, genErr := c.aiProviderClient().GenerateOrEditImages(callCtx, prof, aiprovider.ColabOneImageGenRequest{
		Prompt:     fullPrompt,
		Width:      w,
		Height:     h,
		Count:      1,
		Quality:    "high",
		References: refs,
	})
	if genErr != nil {
		if errors.Is(genErr, context.Canceled) || callCtx.Err() != nil {
			c.finishLocalTask(task.ID, "cancelled", "关键帧生成已取消", "")
			finished = true
			return nil, errors.New("关键帧生成已取消")
		}
		if resolved.UsingHostKey {
			genErr = sanitizeShareHostProviderError(genErr, prof)
		}
		c.finishLocalTask(task.ID, "failed", "分镜关键帧生成失败", genErr.Error())
		finished = true
		return nil, genErr
	}
	if len(imgs) == 0 {
		c.finishLocalTask(task.ID, "failed", "分镜关键帧生成失败", "图像服务未返回图像")
		finished = true
		return nil, errors.New("图像服务未返回关键帧图像")
	}
	img := imgs[0]
	sum := sha256.Sum256(img.Data)
	b64 := base64.StdEncoding.EncodeToString(img.Data)
	if !c.finishLocalTaskWithContext(callCtx, task.ID, "completed", "2D 分镜关键帧已生成", "") {
		c.finishLocalTask(task.ID, "cancelled", "关键帧生成已取消", "")
		finished = true
		return nil, errors.New("关键帧生成已取消")
	}
	finished = true
	return map[string]any{
		"ok":       true,
		"task_id":  task.ID,
		"shot_id":  shotID,
		"engine":   engine,
		"model":    modelName,
		"filename": fmt.Sprintf("anime_kf_%s.%s", sanitizeAnimeIdentifier(shotID, "shot"), img.Ext),
		"mime":     img.MIME,
		"sha256":   hex.EncodeToString(sum[:]),
		"data_url": "data:" + img.MIME + ";base64," + b64,
	}, nil
}

func (c *ColabOneController) handleAnimeKeyframeEdit(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	srcRaw := strings.TrimSpace(asString(payload["source_image"]))
	if srcRaw == "" {
		return nil, errors.New("请先提供需要微调的原始定妆照或关键帧")
	}
	srcBytes, srcMIME, err := decodeBase64ImageInput(srcRaw)
	if err != nil {
		return nil, fmt.Errorf("待编辑原图无效：%w", err)
	}
	instruction := strings.TrimSpace(asString(payload["instruction"]))
	if instruction == "" {
		return nil, errors.New("请输入微调或局部修改指令")
	}
	if utf8.RuneCountInString(instruction) > 2000 {
		return nil, errors.New("微调指令不能超过 2000 字")
	}

	var maskBytes []byte
	if maskRaw := strings.TrimSpace(asString(payload["mask_image"])); maskRaw != "" {
		mb, _, mErr := decodeBase64ImageInput(maskRaw)
		if mErr != nil {
			return nil, fmt.Errorf("局部涂抹蒙版无效：%w", mErr)
		}
		maskBytes = mb
	}

	rawEngine := strings.ToLower(strings.TrimSpace(asString(payload["engine"])))
	engine := "colab_qwen_edit"
	if rawEngine != "" {
		engine = normalizeAnimeImageEngine(rawEngine)
	}

	// Always derive the canonical aspect ratio from the actual source image dimensions
	// first so editing/masking an uploaded image of any orientation never stretches pixels.
	aspect := strings.TrimSpace(asString(payload["aspect_ratio"]))
	if cfg, _, cfgErr := image.DecodeConfig(bytes.NewReader(srcBytes)); cfgErr == nil && cfg.Width > 0 && cfg.Height > 0 {
		ratio := float64(cfg.Width) / float64(cfg.Height)
		switch {
		case ratio >= 1.35:
			aspect = "16:9"
		case ratio <= 0.65:
			aspect = "9:16"
		case math.Abs(ratio-1.0) <= 0.12:
			aspect = "1:1"
		default:
			aspect = "3:4"
		}
	} else if aspect == "" {
		aspect = "3:4"
	}

	// Remote Colab Qwen-Image-Edit 2511 track (with optional Go-side feathered mask lock!)
	if !isAnimeExternalAPIEngine(engine) {
		fwd := make(map[string]any, len(payload)+1)
		for k, v := range payload {
			if k == "mask_image" || k == "engine" {
				continue
			}
			fwd[k] = v
		}
		fwd["aspect_ratio"] = aspect
		if len(maskBytes) > 0 {
			fwd["instruction"] = instruction + " (strictly keep unedited surrounding regions identical)"
		}
		res, fwdErr := c.forwardAnimeRemotePost(ctx, "comfyui/anime/keyframe-edit", fwd, 20*time.Minute, true)
		if fwdErr != nil {
			return nil, fwdErr
		}
		resMap := asMap(res)
		if len(maskBytes) > 0 && resMap != nil {
			if editedURL := strings.TrimSpace(asString(resMap["data_url"])); editedURL != "" {
				if editedBytes, _, decErr := decodeBase64ImageInput(editedURL); decErr == nil {
					if blended, compErr := compositeAnimeMaskedEdit(srcBytes, editedBytes, maskBytes); compErr == nil {
						sum := sha256.Sum256(blended)
						resMap["mime"] = "image/png"
						resMap["sha256"] = hex.EncodeToString(sum[:])
						resMap["data_url"] = "data:image/png;base64," + base64.StdEncoding.EncodeToString(blended)
						resMap["masked_composite"] = true
					}
				}
			}
		}
		return res, nil
	}

	// Official Third-Party API edit track (zero GPU! Native OpenAI mask or Seedream + feathered mask lock).
	shareTaskID, err := colabOneFashionShareTaskID(shareID, payload)
	if err != nil {
		return nil, err
	}
	pid, resolved, modelName, err := c.resolveAnimeExternalProvider(shareID, engine, payload)
	if err != nil {
		return nil, err
	}
	prof := resolved.Profile

	animeStyle := strings.ToLower(strings.TrimSpace(asString(payload["anime_style"])))
	if animeStyle != "cn_cinematic" {
		animeStyle = "jp_cel"
	}
	w, h := animeDimensionsForEngine(engine, aspect)
	extraRefs, err := decodeDataURLImages(asAnySlice(payload["reference_images"]), 3)
	if err != nil {
		return nil, err
	}

	srcPNG, alignedMaskPNG, hasValidMask, err := prepareAnimeOpenAISourceAndMask(srcBytes, maskBytes)
	if err != nil {
		return nil, err
	}
	refs := make([]aiprovider.ColabOneReferenceImage, 0, 1+len(extraRefs))
	if engine == "api_openai" && hasValidMask {
		// Send single RGBA PNG source + matching mask for maximum compatibility across OpenAI & compatible relays.
		refs = append(refs, aiprovider.ColabOneReferenceImage{
			Filename: "source.png",
			MIME:     "image/png",
			Data:     srcPNG,
			Role:     "source",
		})
	} else {
		refs = append(refs, aiprovider.ColabOneReferenceImage{
			Filename: "source." + extFromImageMIME(srcMIME),
			MIME:     srcMIME,
			Data:     srcBytes,
			Role:     "source",
		})
		refs = append(refs, extraRefs...)
	}

	providerLabel := fashionTryonProviderLabel(pid)
	shotID := strings.TrimSpace(asString(payload["shot_id"]))
	task, taskCtx, err := c.startLocalTaskWithID(
		shareTaskID,
		colabOneAnimeGenTaskKind,
		engine,
		"2D 动漫定妆局部精修 · "+providerLabel,
		fmt.Sprintf("%s · %dx%d", modelName, w, h),
	)
	if err != nil {
		return nil, err
	}
	callCtx, cancelCall := colabOneMergeCancelContext(ctx, taskCtx)
	defer cancelCall()
	finished := false
	defer func() {
		if !finished {
			c.finishLocalTask(task.ID, "failed", "局部微调中断", "")
		}
	}()
	if resolved.UsingHostKey && !c.isShareHostAPIKeyStillAuthorized(shareID) {
		const deniedMsg = "管理员已关闭分享工作流使用管理员 API 密钥的权限"
		c.finishLocalTask(task.ID, "failed", "2D 局部微调已中止", deniedMsg)
		finished = true
		return nil, errors.New(deniedMsg)
	}

	editReq := aiprovider.ColabOneImageGenRequest{
		Prompt:     buildAnimeAPIEditPrompt(instruction, animeStyle, hasValidMask),
		Width:      w,
		Height:     h,
		Count:      1,
		Quality:    "high",
		References: refs,
	}
	if engine == "api_openai" && hasValidMask {
		editReq.Mask = alignedMaskPNG
		editReq.MaskFilename = "mask.png"
	}

	c.updateLocalTask(task.ID, 0.25, fmt.Sprintf("正在调用 %s 执行 2D 局部微调...", modelName), "", "info")
	imgs, genErr := c.aiProviderClient().GenerateOrEditImages(callCtx, prof, editReq)
	if genErr != nil {
		if errors.Is(genErr, context.Canceled) || callCtx.Err() != nil {
			c.finishLocalTask(task.ID, "cancelled", "局部微调已取消", "")
			finished = true
			return nil, errors.New("局部微调已取消")
		}
		if resolved.UsingHostKey {
			genErr = sanitizeShareHostProviderError(genErr, prof)
		}
		c.finishLocalTask(task.ID, "failed", "2D 局部微调失败", genErr.Error())
		finished = true
		return nil, genErr
	}
	if len(imgs) == 0 {
		c.finishLocalTask(task.ID, "failed", "2D 局部微调失败", "图像服务未返回图像")
		finished = true
		return nil, errors.New("图像服务未返回微调结果")
	}

	outBytes := imgs[0].Data
	outMIME := imgs[0].MIME
	outExt := imgs[0].Ext
	maskedComposite := false
	// When the user painted a brush mask, feather-composite back onto the source image
	// so every pixel outside the painted region stays 100% crisp and unchanged.
	if hasValidMask {
		if blended, compErr := compositeAnimeMaskedEdit(srcBytes, outBytes, alignedMaskPNG); compErr == nil {
			outBytes = blended
			outMIME = "image/png"
			outExt = "png"
			maskedComposite = true
		}
	}

	sum := sha256.Sum256(outBytes)
	b64 := base64.StdEncoding.EncodeToString(outBytes)
	if !c.finishLocalTaskWithContext(callCtx, task.ID, "completed", "2D 定妆局部微调完成", "") {
		c.finishLocalTask(task.ID, "cancelled", "局部微调已取消", "")
		finished = true
		return nil, errors.New("局部微调已取消")
	}
	finished = true
	return map[string]any{
		"ok":               true,
		"task_id":          task.ID,
		"shot_id":          shotID,
		"engine":           engine,
		"model":            modelName,
		"masked_composite": maskedComposite,
		"filename":         fmt.Sprintf("anime_edit_%s.%s", sanitizeAnimeIdentifier(shotID, "view"), outExt),
		"mime":             outMIME,
		"sha256":           hex.EncodeToString(sum[:]),
		"data_url":         "data:" + outMIME + ";base64," + b64,
	}, nil
}
