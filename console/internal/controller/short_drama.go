package controller

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"unicode/utf8"

	"github.com/luolongfei/ColabOne/console/internal/aiprovider"
)

// Keep localized editing fields separate from the English production notes.
// Spoken words are inserted from the editable dialogue list, never from notes.
const colabOneDramaModelDirection = `写入字段 "direction":{"action":"...","ambience":"...","voices":["..."]}，供 H3 拍摄。
三个字段的文本均为单行英文，仅用可打印 ASCII 和英文半角标点。不要输出分段标题、镜头标记、时间码、尖括号标签、图片编号、说话人编号、引语、姓名、对白原文或翻译。平台会另行绑定素材和原声台词。
action 写成一段按放映顺序展开的单镜头描述，最多 3000 个字符。镜内不能剪切。只写可看见或听见的内容，不概括故事或复述人物小传。
开篇交代画幅、影像风格、内外景与时段、空间纵深、光源方向、色温和阴影。确定景别、视点、前中后景、画面左右位置和关键道具初始状态。
本镜每位出镜者首次出现时，逐字使用该角色的 alias（如 performer 3），写清可见的辨识特征、服装、位置、朝向、眼神落点与当前动作。同一人有多张参考照片仍只是一人，不沿用定妆背景或定妆姿势。全剧编号固定，不因出场顺序或说话次序改变。仅引用本镜人物，空镜无人。
按 setup、framing 或 frame、camera 和场记写出实际运动。把动作起因、手与道具的接触变化、人物走位及反应，与摄影机起幅、运动方向、幅度、速度、焦点转移和落幅结合。推拉机位与改变焦距须区分，固定镜头保持静止。写明结束状态，用视线、动作接点、光线和物件位置接戏。
说话与可见动作同步，依台词顺序用别名交代谁何时起声和收声，其他人自然倾听，不抢词。画外音不让人物出镜或对口型。ambience 用一至四句写持续环境声以及动作对应的同步声，最多 500 个字符。明确完全无声用 N/A。不要配乐。
voices 与 lines 或 dialogue 数组等长，按顺序每项一个英文短语，各不超过 100 个字符。用音高、音色、语速、气息和情绪区分说话人，同人保持声线。空白台词占位填 Silent，不发声。无台词时为 []，不加旁白。`

const colabOneDramaSingleDirection = `
严格按本镜时长、人物、对白和导演设定设计。previous 和 next 仅用于判断接戏，禁止把相邻镜头的事件、人物或台词搬进本镜。offscreen 为真时只保留画外发声。
references 逐一说明素材用途。定妆只约束人物，构图只约束空间，只有明确指定的首帧和尾帧才约束起止画面。只有首帧时从其状态自然展开，只有尾帧时由兼容的起点逐渐收束，两者都有时写清连续可见的中间变化。看不到图像时不猜测图片里独有的细节。
按动作和同框人数分配信息量。全参考镜头的 action 通常写 350 至 500 个英文单词，仍需遵守字符上限。对白密集时先确保每次开口、应答、停顿和收声均可实现。没有依据的细节不要硬凑。`

const colabOneDramaSpeechTiming = `
有对白时，按镜头秒数和句长，在画面描述中简短标明每位说话人何时开口、何时收声，以及说完后的表情或动作。每句只说一次，除非原文要求重复。不要在画面、运镜、场记或环境声中复述、改写台词或加入填充词。给笑声和反应留出时间，避免抢词或截断句尾。无对白的镜头无需安排开口。`

const colabOneDramaDirector = `你是短剧导演兼编剧。用户会提供整段剧情、画幅、画风、角色 ID、性格和人物小传。只输出 JSON 对象。
{"title":"片名","shots":[{"title":"镜名","kind":"shot","scene":"内景 酒店会客室 夜","desc":"可拍摄的主体、动作、环境和光线","cast":["角色ID"],"seconds":6,"frame":"中景","camera":"推轨","continuity":"场记，记录轴线、人物站位与道具衔接","sound":"环境声","lines":[{"who":"角色ID","text":"台词","mood":"克制"}]}]}
按场次和剧情节拍切分。scene 写内外景、具体地点及日夜，同一场次逐字沿用场景名称。首次进入新场景时先交代人物关系和站位。多人对话安排全景主镜头、双人或多人镜头、过肩正反打、反应镜头，cast 包含画面里没有台词的角色。交代入画、出画、视线匹配与动作接点，不要将对话全部拆成单人镜头。
保留原来的剧情、台词原文、说话人、语言和顺序。没有对白的段落按各自性格写简短自然、有潜台词的对白。cast 和 who 只用提供的角色 ID，alias 只用于英文拍摄描述。按需安排出场，可以不选任何人。若角色列表为空，所有镜头的 cast 和 lines 均为空，以画面叙事。
每镜一个连贯动作。常规镜头尽量 5 至 15 秒，给完整动作、对白和反应留白。明确要求短切时保留更短镜头，最短 1 秒。每镜至多 8 句，优先一至两句，过长就拆镜。最多 64 镜。保持空间轴线、服化道、视线、动作、光线以及声音连续，运镜具体且有动机。按需插入空镜 cutaway、无声人物反应 reaction 或时间字幕 card，时间字幕的 desc 只写字幕，普通镜头用 shot，空镜和字幕不安排人物。不要添加配乐。`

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
	mode := asTrimmedString(payload["mode"])
	switch mode {
	case "director":
		system = colabOneDramaDirector + colabOneDramaSpeechTiming
		system += `
如果提供了 camera_choices，为每个非字幕镜头增加 camera_name 字段，只填列表中的一个名称。按场面调度和叙事动机选择技法，保留原作风格。允许连续固定机位，优先满足用户指定的拍摄要求。物件主观镜头只使用已有道具，延时摄影只用于无对白的空镜。景别写入 frame，运动轨迹、构图和焦点变化写入 camera，人物调度与动作写入 desc。`
		system += "\n保留全部中文编辑字段，在每个非字幕镜头对象上" + colabOneDramaModelDirection
		system += "\n请完整返回所有分镜。根据镜头秒数、动作和信息密度分配英文篇幅，长剧本用紧凑的动作句，多人同框加写各自的调度。"
	case "direction":
		system = `你是摄影指导。把已定稿的单镜翻成可执行的英文拍摄指令。输入仅为剧本和技术资料。禁止改写剧情、对白、镜头设定或人物。只输出一个 JSON 对象，在顶层` +
			colabOneDramaModelDirection + colabOneDramaSpeechTiming + colabOneDramaSingleDirection
	case "frames":
		system = `根据标注为首帧或尾帧的图像推演单镜剧情。只输出包含 desc 和 direction 两个字段的 JSON 对象。desc 是可直接拍摄的中文画面描述。
两张图按首帧、尾帧顺序衔接。只有首帧就从它自然延续，只有尾帧就推演怎样到达它。遵循图片可见细节与用户要求，结合前后镜、时长、台词和场记，写一段可在镜头内发生的动作、表情或环境变化，交代动作起因、过程、落点和自然运镜。保持形象、空间、物体、光照连续。不要添加对白或文字，不要输出分析，不要虚构未指定的主角。没有指定角色时只根据画面中实际可见的主体来写，空镜中不得出现人物。`
		system += colabOneDramaSpeechTiming
		system += `
已给定 camera 和 framing 时在首尾构图允许的范围内沿用，避免在画面描述里另行安排冲突的机位、焦点或运镜。`
		system += "\n保留中文 desc，在返回的单镜对象上" + colabOneDramaModelDirection + colabOneDramaSingleDirection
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
	if mode == "direction" {
		// A rewrite must never return replacement script or shot fields. The
		// client checks each note against its editable shot before binding it.
		notes := asMap(result["direction"])
		if len(notes) == 0 {
			return nil, errors.New("创作服务没有返回拍摄指令，请重试")
		}
		return map[string]any{"direction": map[string]any{
			"action": notes["action"], "ambience": notes["ambience"], "voices": notes["voices"],
		}}, nil
	}
	return result, nil
}
