package controller

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"image"
	"image/draw"
	_ "image/jpeg"
	"image/png"
	"math"
	"strings"
	"time"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
	"github.com/luolongfei/ColabOne/console/internal/live"
)

type colabOneTryonPoseShot struct {
	ID       string
	Label    string
	Kind     string // "text" | "preset" | "reference" | "pose3d"
	View     string // "auto" | "front" | "side" | "back" | "detail"
	BodyType string // "female" | "male" | "child" | "toddler"
	Prompt   string
	RefImage *aiprovider.ColabOneReferenceImage
}

func isFashionCloseupShot(shot colabOneTryonPoseShot) bool {
	if strings.EqualFold(strings.TrimSpace(shot.View), "detail") {
		return true
	}
	low := strings.ToLower(strings.TrimSpace(shot.Prompt))
	return strings.HasPrefix(low, "close-up ") || strings.HasPrefix(low, "medium close-up ")
}

func cropFashionUpperBodyHeroPNG(heroRef *aiprovider.ColabOneReferenceImage) *aiprovider.ColabOneReferenceImage {
	if heroRef == nil || len(heroRef.Data) == 0 {
		return nil
	}
	src, _, err := image.Decode(bytes.NewReader(heroRef.Data))
	if err != nil {
		return nil
	}
	b := src.Bounds()
	w, h := b.Dx(), b.Dy()
	if w < 128 || h < 128 {
		return nil
	}
	cropH := int(math.Round(float64(h) * 0.62))
	if cropH < 128 {
		cropH = 128
	}
	if cropH > h {
		cropH = h
	}
	cropW := int(math.Round(float64(cropH) * (float64(w) / float64(h))))
	if cropW < 128 {
		cropW = 128
	}
	if cropW > w {
		cropW = w
	}
	left := (w - cropW) / 2
	dst := image.NewRGBA(image.Rect(0, 0, cropW, cropH))
	draw.Draw(dst, dst.Bounds(), src, image.Pt(b.Min.X+left, b.Min.Y), draw.Src)
	var buf bytes.Buffer
	if err := png.Encode(&buf, dst); err != nil {
		return nil
	}
	return &aiprovider.ColabOneReferenceImage{
		Filename: "hero_upper_anchor.png",
		MIME:     "image/png",
		Data:     buf.Bytes(),
		Role:     "hero",
	}
}

func fashionTryonScenePrompt(scenePreset string) string {
	switch strings.ToLower(strings.TrimSpace(scenePreset)) {
	case "warm_window_studio", "studio_warm":
		return "Bright airy indoor studio with clean warm off-white plaster walls, subtle natural sunlight streaming softly through a side window, warm natural skin tones, gentle editorial shadows, uncluttered minimalist background"
	case "pure_white_ecom":
		return "Clean seamless pure-white e-commerce photography cyclorama studio, bright even shadowless softbox lighting, crisp true-to-life garment color reproduction, subtle grounding shadow beneath shoes, completely uncluttered background"
	case "soft_editorial_outdoor", "outdoor_park":
		return "Softly blurred bright outdoor garden terrace in gentle overcast diffused daylight, creamy shallow depth-of-field bokeh, fresh natural tones, keeping the subject and garment sharply focused with accurate fabric colors"
	case "studio_light_gray", "studio_clean", "":
		return "Minimalist indoor fashion photography studio with a clean seamless light-gray matte cyclorama backdrop and matching light-gray floor, soft diffused natural window light coming gently from the left at 45 degrees, accurate neutral studio color temperature, subtle realistic floor contact shadow, zero distracting props"
	default:
		return "Minimalist indoor fashion photography studio with a clean seamless light-gray matte cyclorama backdrop, soft diffused commercial studio daylight, subtle floor contact shadow, zero distracting props"
	}
}

func fashionTryonProviderLabel(providerID string) string {
	switch providerID {
	case aiprovider.ColabOneProviderVolcengine:
		return "火山 Seedream API"
	case aiprovider.ColabOneProviderOpenAI:
		return "OpenAI GPT Image API"
	default:
		return "外部官方 API"
	}
}

type colabOneTryonStyleOptions struct {
	ModelAudience   string
	ScenePreset     string
	GarmentNotes    string
	KeepAccessories bool
	StylingMatch    string
	ColorFidelity   string
	CustomStyle     string
	HasSceneRef     bool
}

func fashionTryonHandAgeGuidance(audience string, isPose3D bool, poseBodyType ...string) string {
	aud := strings.ToLower(strings.TrimSpace(audience))
	bt := ""
	if len(poseBodyType) > 0 {
		bt = strings.ToLower(strings.TrimSpace(poseBodyType[0]))
	}
	if aud == "" || aud == "auto" {
		switch bt {
		case "toddler":
			aud = "kids_young"
		case "child":
			aud = "kids_older"
		}
	}
	isPediatric := aud == "kids_toddler" || aud == "kids_young" || aud == "kids_older"
	pediatricSkin := " Match the exact luminous, fair, creamy baby-soft diffused skin tone and silky smoothness of the child's face across wrists, palms, and all five fingers, with tiny smooth pale fingernails, a natural visible thumb, ZERO dark 1-2px contour outline halos around fingers, and ZERO harsh knuckle or palmar creases."
	adultOnChildOverride := ""
	if isPose3D && isPediatric && (bt == "female" || bt == "male") {
		adultOnChildOverride = " CRITICAL HAND & BODY SCALE OVERRIDE: Although the 3D pose guide mannequin uses adult proportions, completely discard its adult palm width, long fingers, wide wrists, dark joint rings, and limb scale; re-scale hands and fingers strictly to roughly 55-60% of the mannequin's hand span to match authentic petite child proportions."
	}
	switch aud {
	case "kids_toddler":
		base := "Render small, softly rounded toddler hands strictly proportional to a 1-3 year old child's tiny wrists and frame (each hand noticeably smaller than the child's face height, roughly 0.62x-0.72x), with short chubby tapered fingers and smooth baby-soft skin free of bony knuckles, tendons, veins, or rough adult hand texture." + pediatricSkin
		if isPose3D {
			return base + " Discard any adult mannequin hand, wrist, or finger proportions and scale strictly to a toddler." + adultOnChildOverride
		}
		return base
	case "kids_young":
		base := "Render petite, softly rounded child hands strictly proportional to a 3-6 year old child's delicate wrists and stature (each hand noticeably smaller than the child's face height, roughly 0.65x-0.76x), with short naturally tapered child fingers and smooth soft young skin free of prominent knuckles, veins, tendons, or mature adult texture." + pediatricSkin
		if isPose3D {
			return base + " Discard any adult mannequin hand, wrist, or finger proportions and scale strictly to a young child." + adultOnChildOverride
		}
		return base
	case "kids_older":
		base := "Render petite, youthful school-age child hands strictly proportional to a 7-12 year old child's slender wrists and stature (each hand noticeably smaller than the child's face height, roughly 0.72x-0.84x), with short-to-medium child fingers and smooth young skin free of prominent adult veins or bony knuckles." + pediatricSkin
		if isPose3D {
			return base + " Discard any adult mannequin hand, wrist, or finger proportions and scale strictly to a child." + adultOnChildOverride
		}
		return base
	case "kids_teen":
		return "Render slender, youthful teenage hands proportional to a 13-17 year old's wrists and stature, with smooth youthful skin and five natural fingers."
	case "adult_female":
		return "Render graceful, slender adult female hands proportional to the model's wrists and stature, with smooth natural skin matching the face and five anatomically accurate fingers."
	case "adult_male":
		return "Render naturally proportioned adult male hands matching the model's wrists, frame, and facial skin tone, with five anatomically accurate fingers."
	default:
		base := "Render hands, palms, wrists, and five fingers strictly proportional to the model's exact biological age, stature, and facial skin smoothness: if the model is a child, render small softly rounded child hands with short fingers and smooth delicate skin, never oversized or rough adult hands."
		if isPose3D {
			return base + " Discard the 3D mannequin's own body build, palm width, and finger length proportions."
		}
		return base
	}
}

func buildFashionTryonShotPrompt(
	shot colabOneTryonPoseShot,
	opts colabOneTryonStyleOptions,
	modelCount, garmentCount int,
	isHeroMaster bool,
	hasHeroAnchor bool,
) string {
	var b strings.Builder
	b.WriteString("High-resolution commercial fashion e-commerce virtual try-on lookbook photograph. ")
	if hasHeroAnchor {
		b.WriteString("Reference image 1 is the locked Hero Master lookbook photo of the exact same model already wearing the complete target outfit. ")
		b.WriteString("Strictly preserve the exact same model face, age, skin tone, hairstyle, body proportions, and every garment detail, fabric drape, color, stitching, collar, buttons, print, and proportions from the reference images. ")
	} else {
		b.WriteString(fmt.Sprintf("Use the first %d reference photo(s) strictly for the model's exact face, identity, age, skin tone, hair, and body proportions. ", modelCount))
		b.WriteString(fmt.Sprintf("Dress this exact model completely in the clothing item(s) shown in the next %d garment reference photo(s), faithfully reproducing every fabric texture, print, color, neckline, sleeve cut, hemline, and logo. Completely replace the model's original basewear. ", garmentCount))
	}

	if notes := strings.TrimSpace(opts.GarmentNotes); notes != "" {
		b.WriteString("Garment & styling details to preserve faithfully: ")
		b.WriteString(notes)
		b.WriteString(". ")
	}
	if opts.KeepAccessories {
		b.WriteString("Preserve the model's subtle original hairstyle accessories/jewelry naturally when compatible with the target garment. ")
	}
	switch strings.ToLower(strings.TrimSpace(opts.StylingMatch)) {
	case "keep_model_shoes":
		b.WriteString("Keep the model's original footwear and lower styling where not covered by the garment. ")
	case "minimal_clean":
		b.WriteString("Pair with clean minimalist solid neutral footwear and zero distracting props. ")
	default:
		b.WriteString("Coordinate tasteful matching commercial studio footwear and clean styling harmonious with the garment. ")
	}
	if strings.EqualFold(strings.TrimSpace(opts.ColorFidelity), "strict") || strings.TrimSpace(opts.ColorFidelity) == "" {
		b.WriteString("Maintain strict true-to-life garment color fidelity with neutral white balance and zero artificial color cast. ")
	}

	if shot.RefImage != nil {
		if strings.EqualFold(shot.Kind, "pose3d") {
			b.WriteString("Match the EXACT body pose, limb angles, head tilt, torso twist, and camera framing shown in the 3D mannequin pose guide reference image, rendered as a real photographic human model while strictly discarding the mannequin's clay texture, joints, and its own body, wrist, palm, and finger proportions (never draw any mannequin or skeleton). ")
		} else {
			b.WriteString("Match the body posture, stance, hand placement, and framing of the pose reference photo while strictly keeping our model's face, age proportions, and target garment. ")
		}
		if hasHeroAnchor && isFashionCloseupShot(shot) {
			b.WriteString("Strict camera framing override: keep the tighter close-up upper-body framing of the pose guide rather than widening back to a full-body shot. ")
		}
	}

	if p := strings.TrimSpace(shot.Prompt); p != "" {
		b.WriteString("Target pose and framing: ")
		b.WriteString(p)
		b.WriteString(". ")
	} else if isHeroMaster {
		b.WriteString("Target pose and framing: crisp full-body front-facing standing lookbook pose, natural confident posture, complete outfit clearly visible from head to toe. ")
	}

	if opts.HasSceneRef {
		b.WriteString("Environment: match the architectural backdrop, studio atmosphere, and lighting direction of the provided scene reference image cleanly without introducing unrelated people. ")
	} else {
		b.WriteString("Environment: ")
		b.WriteString(fashionTryonScenePrompt(opts.ScenePreset))
		b.WriteString(". ")
	}
	if note := strings.TrimSpace(opts.CustomStyle); note != "" {
		b.WriteString("Additional styling direction: ")
		b.WriteString(note)
		b.WriteString(". ")
	}
	b.WriteString("Hand & skin age proportion lock: ")
	b.WriteString(fashionTryonHandAgeGuidance(opts.ModelAudience, strings.EqualFold(shot.Kind, "pose3d"), shot.BodyType))
	b.WriteString(" Photorealistic commercial studio photography, crisp garment fabric micro-texture, soft natural age-appropriate skin finish, natural garment creases and folds, sharp focus, zero artifacts, zero watermarks, zero text.")
	return b.String()
}

// handleFashionTryonRunAPI executes virtual try-on directly from the local Go desktop
// controller via an official third-party API (Volcengine Ark Seedream or OpenAI GPT Image),
// requiring zero Colab GPU instances and saving results seamlessly into local comfy_outputs.
func (c *ColabOneController) handleFashionTryonRunAPI(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	allowLoopback := !asBool(payload["_forbid_loopback"])
	providerID := strings.ToLower(strings.TrimSpace(asString(payload["provider_id"])))
	if providerID == "api_volcengine" {
		providerID = aiprovider.ColabOneProviderVolcengine
	} else if providerID == "api_openai" {
		providerID = aiprovider.ColabOneProviderOpenAI
	}
	if providerID != aiprovider.ColabOneProviderVolcengine && providerID != aiprovider.ColabOneProviderOpenAI {
		return nil, errors.New("请选择有效的官方 API 服务商（字节火山方舟 Seedream 或 OpenAI）")
	}

	allowHostKeys := parseColabOneAllowHostAPIKeys(shareID, payload)
	resolved := c.resolveAIProviderForScope(shareID, providerID, allowHostKeys)
	prof := resolved.Profile
	if !allowLoopback && !resolved.UsingHostKey {
		if _, urlErr := aiprovider.ValidateColabOneProviderBaseURLWithOptions(prof.BaseURL, false); urlErr != nil {
			return nil, urlErr
		}
	}
	if prof.APIKey == "" && ((!allowLoopback && !resolved.UsingHostKey) || !live.IsColabOneLoopbackURL(prof.BaseURL)) {
		return nil, fmt.Errorf("请先配置 %s 官方 API Key 后再直接运行换装", fashionTryonProviderLabel(providerID))
	}

	rawModels := asAnySlice(payload["model_images"])
	if len(rawModels) == 0 {
		return nil, errors.New("请至少上传或生成 1 张模特参考照片")
	}
	if len(rawModels) > 6 {
		return nil, errors.New("最多支持 6 张模特参考照片")
	}
	modelRefs := make([]aiprovider.ColabOneReferenceImage, 0, len(rawModels))
	for i, rm := range rawModels {
		data, fname, mimeType, err := c.resolveFashionImagePayloadForScope(shareID, asMap(rm))
		if err != nil {
			return nil, fmt.Errorf("第 %d 张模特参考图读取失败：%w", i+1, err)
		}
		role := normalizeFashionRole(asString(asMap(rm)["role"]))
		modelRefs = append(modelRefs, aiprovider.ColabOneReferenceImage{
			Filename: fname,
			MIME:     mimeType,
			Data:     data,
			Role:     role,
		})
	}

	rawGarments := asAnySlice(payload["garment_images"])
	if len(rawGarments) == 0 {
		return nil, errors.New("请至少上传 1 张服装商品图")
	}
	if len(rawGarments) > 6 {
		return nil, errors.New("最多支持 6 张服装商品图")
	}
	garmentRefs := make([]aiprovider.ColabOneReferenceImage, 0, len(rawGarments))
	for i, rg := range rawGarments {
		data, fname, mimeType, err := c.resolveFashionImagePayloadForScope(shareID, asMap(rg))
		if err != nil {
			return nil, fmt.Errorf("第 %d 张服装参考图读取失败：%w", i+1, err)
		}
		garmentRefs = append(garmentRefs, aiprovider.ColabOneReferenceImage{
			Filename: fname,
			MIME:     mimeType,
			Data:     data,
			Role:     "garment",
		})
	}

	rawShots := asAnySlice(payload["pose_shots"])
	if len(rawShots) > 12 {
		return nil, errors.New("最多支持 12 个换装镜头")
	}
	shots := make([]colabOneTryonPoseShot, 0, len(rawShots))
	for i, rs := range rawShots {
		sm := asMap(rs)
		if sm == nil {
			return nil, fmt.Errorf("第 %d 个换装镜头格式不合法", i+1)
		}
		shot := colabOneTryonPoseShot{
			ID:       asTrimmedString(sm["id"]),
			Label:    asTrimmedString(sm["label"]),
			Kind:     strings.ToLower(strings.TrimSpace(asString(sm["kind"]))),
			View:     strings.ToLower(strings.TrimSpace(asString(sm["view"]))),
			BodyType: strings.ToLower(strings.TrimSpace(asString(sm["body_type"]))),
			Prompt:   asTrimmedString(sm["prompt"]),
		}
		if shot.Label == "" {
			shot.Label = fmt.Sprintf("镜头 %d", i+1)
		}
		if refURL := asTrimmedString(sm["ref_data_url"]); refURL != "" {
			data, mimeType, err := decodeBase64ImageInput(refURL)
			if err != nil {
				return nil, fmt.Errorf("镜头 %d 的姿势参考图读取失败：%w", i+1, err)
			}
			shot.RefImage = &aiprovider.ColabOneReferenceImage{
				Filename: fmt.Sprintf("pose_ref_%d.%s", i+1, extFromImageMIME(mimeType)),
				MIME:     mimeType,
				Data:     data,
				Role:     "pose",
			}
		}
		shots = append(shots, shot)
		if len(shots) >= 12 {
			break
		}
	}
	if len(shots) == 0 {
		shots = []colabOneTryonPoseShot{
			{
				ID:     "front_hero",
				Label:  "正面全身主图",
				Kind:   "text",
				Prompt: "full-body front standing catalog pose, natural confident expression, full outfit clearly visible",
			},
		}
	}

	var sceneRefImage *aiprovider.ColabOneReferenceImage
	if rawSceneRef := asMap(payload["scene_ref_image"]); rawSceneRef != nil {
		sData, sFname, sMime, sErr := c.resolveFashionImagePayloadForScope(shareID, rawSceneRef)
		if sErr != nil {
			return nil, fmt.Errorf("场景参考图读取失败：%w", sErr)
		}
		if len(sData) > 0 {
			sceneRefImage = &aiprovider.ColabOneReferenceImage{
				Filename: sFname,
				MIME:     sMime,
				Data:     sData,
				Role:     "scene",
			}
		}
	}

	maxRefs := 10
	if providerID == aiprovider.ColabOneProviderOpenAI {
		maxRefs = 16
	}
	for idx, shot := range shots {
		count := len(modelRefs) + len(garmentRefs)
		if idx > 0 {
			count = 2 + len(garmentRefs) // Hero Master plus the primary model.
		}
		if sceneRefImage != nil {
			count++
		}
		if shot.RefImage != nil {
			count++
		}
		if count > maxRefs {
			return nil, fmt.Errorf("第 %d 镜共有 %d 张参考图，%s 最多支持 %d 张，请减少参考图", idx+1, count, fashionTryonProviderLabel(providerID), maxRefs)
		}
	}
	if err := ctx.Err(); err != nil {
		return nil, err
	}

	styleOpts := colabOneTryonStyleOptions{
		ModelAudience:   asTrimmedString(payload["model_audience"]),
		ScenePreset:     asTrimmedString(payload["scene_preset"]),
		GarmentNotes:    asTrimmedString(payload["garment_notes"]),
		KeepAccessories: asBool(payload["keep_accessories"]),
		StylingMatch:    asTrimmedString(payload["styling_match"]),
		ColorFidelity:   asTrimmedString(payload["color_fidelity"]),
		CustomStyle:     asTrimmedString(payload["style_note"]),
		HasSceneRef:     sceneRefImage != nil,
	}
	aspectPreset := asTrimmedString(payload["aspect_preset"])
	quality := asTrimmedString(payload["quality"])
	if quality == "" {
		quality = "high"
	}
	w, h := fashionDimensionsForEngine("api_"+providerID, aspectPreset)

	providerLabel := fashionTryonProviderLabel(providerID)
	wfName := "AI 模特换装棚拍 · " + providerLabel
	summary := fmt.Sprintf("%d 张镜头 · %s（零 Colab GPU 消耗）", len(shots), providerLabel)

	task, taskCtx := c.startLocalTask("comfyui_run", "fashion-tryon-h3", wfName, summary)
	if shareID != "" {
		c.recordShareTaskOrigin(task.ID, shareID, asTrimmedString(payload["_share_label"]))
	}
	apiEngine := "api_" + providerID
	apiModelName := strings.TrimSpace(prof.ImageModel)
	if apiModelName == "" {
		apiModelName = providerLabel
	}
	apiParams := map[string]any{
		"pipeline.tryon_engine":     apiEngine,
		"pipeline.model_audience":   styleOpts.ModelAudience,
		"pipeline.scene_preset":     styleOpts.ScenePreset,
		"pipeline.aspect_preset":    aspectPreset,
		"pipeline.garment_notes":    styleOpts.GarmentNotes,
		"pipeline.keep_accessories": styleOpts.KeepAccessories,
		"pipeline.styling_match":    styleOpts.StylingMatch,
		"pipeline.color_fidelity":   styleOpts.ColorFidelity,
		"pipeline.custom_style_prompt": styleOpts.CustomStyle,
	}
	if rawPoseShots := asTrimmedString(payload["pose_shots_json"]); rawPoseShots != "" {
		apiParams["pipeline.pose_shots"] = rawPoseShots
	}
	c.recordTaskRunProvenance(task.ID, ColabOneOutputRunConfig{
		SchemaVersion:    1,
		WorkflowID:       "fashion-tryon-h3",
		WorkflowName:     wfName,
		Engine:           apiEngine,
		EngineLabel:      providerLabel,
		ModelName:        apiModelName,
		FashionModelID:   asTrimmedString(payload["fashion_model_id"]),
		FashionModelName: asTrimmedString(payload["fashion_model_name"]),
		GPUName:          providerLabel,
		ProviderName:     providerLabel,
		QualityTier:      quality,
		ScenePreset:      styleOpts.ScenePreset,
		AspectPreset:     aspectPreset,
		Params:           apiParams,
	})
	c.log(fmt.Sprintf("已启动本地官方 API 换装棚拍：%s（共 %d 镜）", providerLabel, len(shots)), "AI 换装", "info")

	if !c.spawn(func() {
		startedAll := time.Now()
		client := c.aiProviderClient()
		var heroOutputRef *aiprovider.ColabOneReferenceImage
		var heroUpperAnchorRef *aiprovider.ColabOneReferenceImage
		heroUpperCropped := false
		savedCount := 0

		for idx, shot := range shots {
			if err := taskCtx.Err(); err != nil {
				c.finishLocalTask(task.ID, "cancelled", "任务已取消", "")
				return
			}
			if resolved.UsingHostKey && !c.isShareHostAPIKeyStillAuthorized(shareID) {
				const deniedMsg = "管理员已关闭分享工作流使用管理员 API 密钥的权限"
				c.finishLocalTask(task.ID, "failed", "换装生成已中止", deniedMsg)
				c.log(fmt.Sprintf("官方 API 换装棚拍第 %d 镜中止：%s", idx+1, deniedMsg), "AI 换装", "warning")
				return
			}
			stepProgress := 0.1 + 0.85*(float64(idx)/float64(len(shots)))
			msg := fmt.Sprintf("正在生成第 %d/%d 镜（%s）...", idx+1, len(shots), shot.Label)
			c.updateLocalTask(task.ID, stepProgress, msg, msg, "info")

			// Limits were validated before starting the task. Preserve every selected
			// reference, in the same order described by the prompt.
			refs := make([]aiprovider.ColabOneReferenceImage, 0, maxRefs)
			modelCount, garmentCount := len(modelRefs), len(garmentRefs)
			hasHero := idx > 0 && heroOutputRef != nil
			if hasHero {
				// Anchor subsequent poses to Hero Master (or upper-body crop on close-up pose guides) and primary model.
				activeHero := heroOutputRef
				if shot.RefImage != nil && isFashionCloseupShot(shot) {
					if !heroUpperCropped {
						heroUpperCropped = true
						heroUpperAnchorRef = cropFashionUpperBodyHeroPNG(heroOutputRef)
					}
					if heroUpperAnchorRef != nil {
						activeHero = heroUpperAnchorRef
					}
				}
				refs = append(refs, *activeHero)
				refs = append(refs, modelRefs[0])
				modelCount = 1
			} else {
				refs = append(refs, modelRefs...)
			}
			refs = append(refs, garmentRefs...)
			if sceneRefImage != nil {
				refs = append(refs, *sceneRefImage)
			}
			if shot.RefImage != nil {
				refs = append(refs, *shot.RefImage)
			}

			shotPrompt := buildFashionTryonShotPrompt(
				shot,
				styleOpts,
				modelCount,
				garmentCount,
				idx == 0,
				hasHero,
			)
			shotStart := time.Now()
			imgs, err := client.GenerateOrEditImages(taskCtx, prof, aiprovider.ColabOneImageGenRequest{
				Prompt:     shotPrompt,
				Width:      w,
				Height:     h,
				Count:      1,
				Quality:    quality,
				References: refs,
			})
			if err != nil {
				if errors.Is(err, context.Canceled) || taskCtx.Err() != nil {
					c.finishLocalTask(task.ID, "cancelled", "任务已取消", "")
					return
				}
				if resolved.UsingHostKey {
					err = sanitizeShareHostProviderError(err, prof)
				}
				errText := SafeMessage(err.Error())
				c.finishLocalTask(task.ID, "failed", "换装生成失败", errText)
				c.log(fmt.Sprintf("官方 API 换装棚拍第 %d 镜失败：%s", idx+1, errText), "AI 换装", "error")
				return
			}
			if len(imgs) == 0 {
				c.finishLocalTask(task.ID, "failed", "换装生成失败", "图像服务未返回生成结果")
				return
			}
			img := imgs[0]
			if idx == 0 {
				heroOutputRef = &aiprovider.ColabOneReferenceImage{
					Filename: "hero_master." + img.Ext,
					MIME:     img.MIME,
					Data:     img.Data,
					Role:     "hero",
				}
			}

			tsTag := time.Now().Format("20060102-150405")
			fname := fmt.Sprintf("ColabOne-TryOn-%s-shot%02d.%s", tsTag, idx+1, img.Ext)
			saved, saveErr := c.saveLocalTaskOutputWithOptions(taskCtx, task.ID, ColabOneLocalAPIOutputRecord{
				WorkflowID:   "fashion-tryon-h3",
				WorkflowName: wfName,
				Filename:     fname,
				Extension:    img.Ext,
				Elapsed:      time.Since(shotStart).Seconds(),
				ProviderName: providerLabel,
				Engine:       apiEngine,
				EngineLabel:  providerLabel,
				ModelName:    apiModelName,
				TaskID:       task.ID,
			}, img.Data, shareID != "")
			if saveErr != nil {
				if taskCtx.Err() != nil || errors.Is(saveErr, context.Canceled) {
					c.finishLocalTask(task.ID, "cancelled", "任务已取消", "")
					return
				}
				c.finishLocalTask(task.ID, "failed", "保存生成结果失败", saveErr.Error())
				return
			}
			savedCount++
			c.updateLocalTask(
				task.ID,
				0.1+0.85*(float64(idx+1)/float64(len(shots))),
				fmt.Sprintf("已完成第 %d/%d 镜（%s）", idx+1, len(shots), shot.Label),
				fmt.Sprintf("第 %d 镜已保存至作品库：%s", idx+1, saved.Filename),
				"info",
			)
		}

		doneMsg := fmt.Sprintf("已完成全部 %d 张商业换装棚拍成片（耗时 %.1f 秒，零 GPU 消耗）", savedCount, time.Since(startedAll).Seconds())
		if c.finishLocalTask(task.ID, "completed", doneMsg, "") {
			c.log(doneMsg, "AI 换装", "info")
		}
	}) {
		c.finishLocalTask(task.ID, "cancelled", "客户端已关闭", "")
		return nil, errors.New("客户端已关闭，无法启动换装任务")
	}

	return map[string]any{
		"ok":        true,
		"task_id":   task.ID,
		"task":      task.toMap(),
		"local_api": true,
	}, nil
}
