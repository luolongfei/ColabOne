package controller

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

const colabOneDramaDirector = `你是短剧导演兼编剧。用户会提供整段剧情、画幅、画风、角色 ID、性格和人物小传。只输出 JSON 对象。
{"title":"片名","shots":[{"title":"镜名","kind":"shot","desc":"可拍摄的主体、动作、环境和光线","cast":["角色ID"],"seconds":6,"frame":"中景","camera":"缓推","continuity":"场记，记录轴线、人物站位与道具衔接","sound":"环境声","lines":[{"who":"角色ID","text":"台词","mood":"克制"}]}]}
按剧情节拍切分，保留原来的剧情、台词原文、说话人、语言和顺序。没有对白的段落按各自性格写简短自然、有潜台词的对白。只用提供的角色 ID。按需安排出场，可以不选任何人。若角色列表为空，所有镜头的 cast 和 lines 均为空，以画面叙事。每镜一个连贯动作，1 至 15 秒，给对白留足时间，每镜至多 8 句，优先一至两句，过长就拆镜。最多 64 镜。保持空间轴线、服化道、视线、动作、光线以及声音连续，运镜具体且有动机。按需插入空镜 cutaway、无声人物反应 reaction 或时间字幕 card，时间字幕的 desc 只写字幕，普通镜头用 shot，空镜和字幕不安排人物。不要添加配乐。`

func (c *ColabOneController) handleShortDramaCreate(ctx context.Context, payload map[string]any) (any, error) {
	shareID, err := parseColabOneShareScopeID(payload)
	if err != nil {
		return nil, err
	}
	provider := asTrimmedString(payload["provider"])
	if provider != aiprovider.ColabOneProviderOpenAI && provider != aiprovider.ColabOneProviderVolcengine {
		return nil, errors.New("请选择已配置的创作服务")
	}
	input := asTrimmedString(payload["input"])
	if input == "" || utf8.RuneCountInString(input) > 48000 {
		return nil, errors.New("请填写创作内容，较长的剧情请分集制作")
	}
	resolved := c.resolveAIProviderForScope(shareID, provider, parseColabOneAllowHostAPIKeys(shareID, payload))
	profile := resolved.Profile
	if asBool(payload["_forbid_loopback"]) && !resolved.UsingHostKey {
		if _, err := aiprovider.ValidateColabOneProviderBaseURLWithOptions(profile.BaseURL, false); err != nil {
			return nil, err
		}
	}
	safeError := func(err error) error {
		if resolved.UsingHostKey {
			return sanitizeShareHostProviderError(err, profile)
		}
		return err
	}
	var system string
	var frames []aiprovider.ColabOneReferenceImage
	switch asTrimmedString(payload["mode"]) {
	case "director":
		system = colabOneDramaDirector
	case "frames":
		system = `根据标注为首帧或尾帧的图像推演单镜剧情。只输出 JSON {"desc":"可直接拍摄的中文画面描述"}。
两张图按首帧、尾帧顺序衔接。只有首帧就从它自然延续，只有尾帧就推演怎样到达它。遵循图片可见细节与用户要求，结合前后镜、时长、台词和场记，写一段可在镜头内发生的动作、表情或环境变化，交代动作起因、过程、落点和自然运镜。保持形象、空间、物体、光照连续。不要添加对白或文字，不要输出分析，不要虚构未指定的主角。没有指定角色时只根据画面中实际可见的主体来写，空镜中不得出现人物。`
		raw := asMap(payload["frames"])
		for _, slot := range []struct{ key, label string }{{"first", "首帧"}, {"last", "尾帧"}} {
			if raw[slot.key] == nil {
				continue
			}
			data, mime, err := decodeBase64ImageInput(asString(raw[slot.key]))
			if err != nil {
				return nil, errors.New(slot.label + "图片无效，请重新上传")
			}
			frames = append(frames, aiprovider.ColabOneReferenceImage{Role: slot.label, Data: data, MIME: mime})
		}
		if len(frames) == 0 {
			return nil, errors.New("请先添加首帧或尾帧")
		}
	case "dialogue":
		system = `为提供的单镜按人设改写台词，忠于情节和语言，只引用已给出的角色 ID。原文和手动标记为 keep 的台词必须保留。只输出 JSON {"lines":[{"who":"角色ID","text":"台词","mood":"语气"}]}，不超过 8 句，时长足够说完。`
	case "profile":
		system = `根据现有角色资料和画风补全人设。保留用户指定的特征。只输出 JSON {"intro":"简洁的小传和外貌妆造细节","personality":"鲜明的性格、说话方式和习惯"}。`
	case "portrait":
		refs, err := decodeDataURLImages(asAnySlice(payload["images"]), 3)
		if err != nil {
			return nil, err
		}
		w, h := animeDimensionsForEngine("api_"+provider, "9:16")
		images, err := c.aiProviderClient().GenerateOrEditImages(ctx, profile, aiprovider.ColabOneImageGenRequest{
			Prompt: "短剧单人定妆照，按给定画风和妆造拍摄。保留参考人物的五官，脸部清晰，干净背景，无拼图和文字。" + input,
			Width:  w, Height: h, Count: 1, Quality: "high", References: refs,
		})
		if err != nil {
			return nil, safeError(err)
		}
		if len(images) == 0 || len(images[0].Data) == 0 {
			return nil, errors.New("形象服务未返回图片")
		}
		return map[string]string{"image": "data:" + images[0].MIME + ";base64," + base64.StdEncoding.EncodeToString(images[0].Data)}, nil
	default:
		return nil, errors.New("不支持的短剧创作操作")
	}
	var body string
	if len(frames) > 0 {
		body, _, err = c.aiProviderClient().ChatCompleteVisionJSON(ctx, profile, system, input, frames, provider+".short_drama.frames")
	} else {
		body, _, err = c.aiProviderClient().ChatCompleteJSON(ctx, profile, system, input, provider+".short_drama")
	}
	if err != nil {
		return nil, safeError(err)
	}
	var result map[string]any
	if err := json.Unmarshal([]byte(body), &result); err != nil || len(result) == 0 {
		return nil, errors.New("创作服务未返回有效的结构化内容，请重试")
	}
	return result, nil
}
