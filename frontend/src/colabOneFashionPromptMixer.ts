/**
 * Offline multi-dimensional structured random prompt mixer for ColabOne Fashion Studio.
 *
 * Serves as Track 1 (zero-config, zero-API, zero-GPU fallback) for both:
 * 1. AI Model Persona inspiration chips (strong kidswear/child model + adult coverage)
 * 2. Virtual Try-On pose & framing inspiration chips
 *
 * All generated model prompts strictly enforce wholesome commercial apparel catalog
 * guidelines and clean minimalist solid-color fitted basewear for downstream try-on.
 */

export type ColabOneFashionAudienceId =
  | "all"
  | "kids_all"
  | "kids_toddler"
  | "kids_young"
  | "kids_older"
  | "kids_teen"
  | "adult_female"
  | "adult_male";

export type ColabOneFashionPoseMixerCategory =
  "all" | "kids" | "adult_female" | "adult_male" | "detail";

export type ColabOneModelStyleDirectionId =
  | "all"
  | "jiangnan"
  | "korean"
  | "japanese"
  | "guofeng"
  | "editorial"
  | "minimal";

export type ColabOneModelVibeDirectionId =
  | "all"
  | "sunny"
  | "cool"
  | "gentle"
  | "playful";

export interface ColabOneModelDirectionFilter {
  style?: ColabOneModelStyleDirectionId;
  vibe?: ColabOneModelVibeDirectionId;
  keywords?: string;
}

export const COLABONE_MODEL_STYLE_DIRECTION_IDS: ReadonlyArray<ColabOneModelStyleDirectionId> = [
  "all",
  "jiangnan",
  "korean",
  "japanese",
  "guofeng",
  "editorial",
  "minimal",
];

export const COLABONE_MODEL_VIBE_DIRECTION_IDS: ReadonlyArray<ColabOneModelVibeDirectionId> = [
  "all",
  "sunny",
  "cool",
  "gentle",
  "playful",
];

export interface ColabOneMixedChip {
  text: string;
  audience: Exclude<ColabOneFashionAudienceId, "all" | "kids_all">;
  styleTag: string;
}

interface ColabOneModelPersonaTemplate {
  audience: Exclude<ColabOneFashionAudienceId, "all" | "kids_all">;
  agesZh: string[];
  agesEn: string[];
  vibesZh: string[];
  vibesEn: string[];
  hairsZh: string[];
  hairsEn: string[];
  expressionsZh: string[];
  expressionsEn: string[];
  basewearZh: string[];
  basewearEn: string[];
  styleTags: string[];
}

const COLABONE_MODEL_PERSONA_POOLS: ColabOneModelPersonaTemplate[] = [
  {
    audience: "kids_toddler",
    agesZh: [
      "2岁半软萌圆脸幼童女宝",
      "3岁肉嘟嘟苹果脸小男宝",
      "2岁清秀爱笑东亚幼童女宝",
      "3岁灵动圆眼小男童",
    ],
    agesEn: [
      "2.5-year-old East Asian toddler girl",
      "3-year-old East Asian toddler boy",
      "2-year-old cheerful East Asian toddler girl",
      "3-year-old bright-eyed East Asian toddler boy",
    ],
    vibesZh: [
      "江南清甜童装感",
      "韩系软糯婴童感",
      "日系暖萌绘本感",
      "纯真自然电商主图感",
    ],
    vibesEn: [
      "sweet East Asian boutique kidswear look",
      "soft Korean toddler editorial style",
      "warm Japanese catalog feel",
      "natural e-commerce catalog look",
    ],
    hairsZh: [
      "蓬松齐刘海小抓揪",
      "柔软自然短卷毛",
      "双侧迷你小羊角辫",
      "清爽顺滑碎短发",
    ],
    hairsEn: [
      "fluffy bangs with tiny top pigtails",
      "soft natural baby curls",
      "tiny twin side puffs",
      "neat soft short baby hair",
    ],
    expressionsZh: [
      "露出甜甜小梨涡微笑",
      "好奇清澈望向镜头",
      "开心自然抿嘴浅笑",
      "乖巧抬头灿烂甜笑",
    ],
    expressionsEn: [
      "sweet dimpled smile",
      "bright curious gaze at camera",
      "gentle happy smile",
      "joyful innocent grin",
    ],
    basewearZh: [
      "纯米白极简纯棉短袖配同色长裤",
      "浅灰无印修身棉质打底套装",
      "柔雾浅灰纯棉圆领T恤配直筒裤",
    ],
    basewearEn: [
      "plain cream fitted cotton tee and matching trousers",
      "minimalist plain light-gray cotton basewear set",
      "plain heather-gray crew-neck cotton tee and straight pants",
    ],
    styleTags: ["童装幼童", "萌拍", "东亚"],
  },
  {
    audience: "kids_young",
    agesZh: [
      "4岁江南清甜小女童",
      "5岁精灵古怪韩系小女孩",
      "6岁阳光清爽小男孩",
      "5岁温柔书卷气中式小女童",
      "4岁元气圆眼小男童",
    ],
    agesEn: [
      "4-year-old sweet East Asian girl",
      "5-year-old charming Korean-style girl",
      "6-year-old sunny East Asian boy",
      "5-year-old gentle East Asian girl",
      "4-year-old lively East Asian boy",
    ],
    vibesZh: [
      "韩系童装买手店质感",
      "江浙沪清新电商棚拍风",
      "日系森系清透自然感",
      "新中式温润小模特气质",
      "法式学院乖巧童装感",
    ],
    vibesEn: [
      "Korean boutique kidswear lookbook",
      "fresh East Asian studio e-commerce aesthetic",
      "airy Japanese natural kidswear vibe",
      "refined modern Chinese kidswear charm",
      "clean preppy studio look",
    ],
    hairsZh: [
      "对称双丸子头配空气碎发",
      "自然齐肩微卷黑发",
      "清爽利落蓬松小短发",
      "高马尾碎刘海显元气",
      "低扎双麻花辫温婉乖巧",
    ],
    hairsEn: [
      "neat double space buns with wispy bangs",
      "natural shoulder-length softly wavy dark hair",
      "fresh fluffy short boy cut",
      "lively high ponytail with light bangs",
      "low braided twin pigtails",
    ],
    expressionsZh: [
      "明朗露齿甜笑眼神有光",
      "自然放松微微歪头浅笑",
      "乖巧端正面对镜头微笑",
      "自信活泼洋溢童真笑意",
    ],
    expressionsEn: [
      "bright authentic smile with sparkling eyes",
      "relaxed gentle head-tilt smile",
      "neat poised natural studio smile",
      "cheerful lively expression",
    ],
    basewearZh: [
      "浅灰纯棉修身圆领打底衫配白鞋",
      "纯白极简无标纯棉套装配小白鞋",
      "素色浅燕麦修身棉质打底衣裤",
    ],
    basewearEn: [
      "plain light-gray fitted cotton crew-neck basewear and white sneakers",
      "plain solid white logo-free cotton set and white sneakers",
      "minimalist plain oatmeal fitted cotton tee and straight trousers",
    ],
    styleTags: ["小童", "童装首选", "东亚"],
  },
  {
    audience: "kids_older",
    agesZh: [
      "8岁清甜优雅东亚中大童女孩",
      "9岁阳光挺拔小少年男童",
      "7岁灵气混血感清秀女童",
      "10岁大方自然学院风大童女孩",
      "8岁清爽运动感东亚男童",
    ],
    agesEn: [
      "8-year-old graceful East Asian girl",
      "9-year-old tall sunny East Asian boy",
      "7-year-old bright expressive girl",
      "10-year-old poised preppy East Asian girl",
      "8-year-old sporty fresh East Asian boy",
    ],
    vibesZh: [
      "高端童装画报棚拍感",
      "韩系质感学院风大片",
      "清爽户外运动品牌目录风",
      "江南文艺书卷气大童风",
    ],
    vibesEn: [
      "premium kidswear editorial studio",
      "Korean preppy studio lookbook",
      "clean athletic youth catalog style",
      "literary refined kidswear studio",
    ],
    hairsZh: [
      "垂顺黑长直披肩发",
      "蓬松清爽偏分短发",
      "干净利落高马尾",
      "自然微卷中长发配细发箍",
    ],
    hairsEn: [
      "sleek shoulder-length straight dark hair",
      "clean textured side-parted short hair",
      "neat high ponytail",
      "soft wavy medium-long hair",
    ],
    expressionsZh: [
      "淡雅清甜微笑仪态大方",
      "阳光自信直视镜头",
      "清新自然略带俏皮笑意",
      "从容放松标准电商微笑",
    ],
    expressionsEn: [
      "graceful natural smile with poised posture",
      "confident sunny gaze at camera",
      "fresh playful gentle smile",
      "calm authentic catalog smile",
    ],
    basewearZh: [
      "浅灰极简纯棉修身T恤与直筒棉裤",
      "素净纯灰无Logo修身打底服配纯白板鞋",
      "极简浅雾灰全覆盖纯棉打底套装",
    ],
    basewearEn: [
      "minimalist plain light-gray fitted cotton t-shirt and straight trousers",
      "logo-free solid gray fitted cotton basewear and plain white sneakers",
      "clean full-coverage heather-gray cotton basewear set",
    ],
    styleTags: ["中大童", "画报风", "东亚"],
  },
  {
    audience: "kids_teen",
    agesZh: [
      "12岁高挑清冷系少女大童模特",
      "13岁清爽阳光少年大童男模",
      "11岁活力学院风东亚少女",
      "14岁时尚运动感高挑少年",
    ],
    agesEn: [
      "12-year-old slender poised East Asian teen girl",
      "13-year-old fresh sunny East Asian teen boy",
      "11-year-old lively preppy East Asian girl",
      "14-year-old athletic East Asian teen boy",
    ],
    vibesZh: [
      "高阶少年装品牌 Lookbook 感",
      "日韩青春学院杂志画报感",
      "极简轻奢青少年棚拍风",
    ],
    vibesEn: [
      "modern youth fashion lookbook",
      "Japanese-Korean teen editorial magazine",
      "minimalist studio youth catalog",
    ],
    hairsZh: ["清爽低马尾自然碎发", "利落韩系纹理短发", "柔顺锁骨直发显清透"],
    hairsEn: [
      "clean low ponytail with soft strands",
      "neat Korean textured short haircut",
      "sleek collarbone-length straight hair",
    ],
    expressionsZh: [
      "清澈干净微微笑意",
      "阳光从容自然神态",
      "青春灵动目光专注镜头",
    ],
    expressionsEn: [
      "clear serene subtle smile",
      "relaxed sunny expression",
      "youthful focused gaze",
    ],
    basewearZh: [
      "纯灰修身极简纯棉长袖打底配直筒裤",
      "素色浅灰纯棉圆领短袖与纯白板鞋",
    ],
    basewearEn: [
      "plain gray fitted cotton base tee and straight pants",
      "solid light-gray crew-neck cotton set and plain white sneakers",
    ],
    styleTags: ["大童少年", "学院风", "东亚"],
  },
  {
    audience: "adult_female",
    agesZh: [
      "23岁清冷高级感东亚女装模特",
      "25岁温柔韩系氛围感女模",
      "22岁江南温婉甜系电商女模",
      "26岁高挑知性轻熟女装模特",
      "24岁国际化五官立体时尚女模",
    ],
    agesEn: [
      "23-year-old poised East Asian female fashion model",
      "25-year-old refined Korean aesthetic female model",
      "22-year-old soft elegant East Asian female e-commerce model",
      "26-year-old tall sophisticated female apparel model",
      "24-year-old international editorial female fashion model",
    ],
    vibesZh: [
      "极简设计师买手店画报风",
      "韩系清透自然光棚拍感",
      "高级通勤女装官网主图质感",
      "新中式清雅东方美人气质",
      "法式松弛轻奢女装目录感",
    ],
    vibesEn: [
      "minimalist designer boutique lookbook",
      "airy Korean daylight studio portrait",
      "refined commuter fashion catalog",
      "modern Eastern elegance studio look",
      "effortless Parisian chic e-commerce studio",
    ],
    hairsZh: [
      "黑茶色柔顺长直发中分",
      "法式微卷慵懒低发髻",
      "利落齐肩锁骨直发",
      "高颅顶自然大波浪长发",
    ],
    hairsEn: [
      "sleek center-parted dark-brown straight hair",
      "relaxed low studio chignon",
      "clean collarbone-length straight bob",
      "soft natural glossy waves",
    ],
    expressionsZh: [
      "从容高级微扬嘴角直视镜头",
      "温柔自然浅笑眼神清澈",
      "松弛自信杂志大片神态",
    ],
    expressionsEn: [
      "poised subtle editorial smile looking at camera",
      "gentle authentic e-commerce smile",
      "relaxed confident magazine gaze",
    ],
    basewearZh: [
      "纯浅灰修身纯棉圆领T恤配直筒长裤",
      "极简无标素色灰修身打底套装配白板鞋",
      "素雅浅灰全覆盖修身棉质基础打底",
    ],
    basewearEn: [
      "plain light-gray fitted cotton crew-neck tee and straight trousers",
      "logo-free solid gray fitted cotton basewear and plain white sneakers",
      "clean full-coverage minimalist gray cotton base outfit",
    ],
    styleTags: ["女装", "高级感", "百搭"],
  },
  {
    audience: "adult_male",
    agesZh: [
      "25岁清爽阳光东亚男装模特",
      "27岁挺拔高级感商务休闲男模",
      "23岁日韩少年感盐系男装模特",
      "28岁轮廓硬朗国际化男装模特",
    ],
    agesEn: [
      "25-year-old clean-cut East Asian male fashion model",
      "27-year-old tall smart-casual male apparel model",
      "23-year-old minimalist Japanese-Korean male model",
      "28-year-old sharp-featured international male fashion model",
    ],
    vibesZh: [
      "极简男装官网高定棚拍风",
      "韩系清爽买手店 Lookbook",
      "现代轻商务质感目录风",
      "运动潮流简约棚拍风",
    ],
    vibesEn: [
      "minimalist menswear flagship lookbook",
      "clean Korean menswear boutique studio",
      "modern smart-casual catalog style",
      "sleek contemporary menswear studio",
    ],
    hairsZh: ["清爽利落微分碎短发", "干净纹理三七分短发", "自然蓬松中短发"],
    hairsEn: [
      "neat textured curtain-fringe short hair",
      "clean side-parted tailored short hair",
      "natural fluffy short menswear cut",
    ],
    expressionsZh: [
      "从容沉稳自然微微笑意",
      "干净阳光直视镜头",
      "松弛自信微侧下颌神态",
    ],
    expressionsEn: [
      "calm composed subtle smile",
      "clean approachable gaze at camera",
      "relaxed confident studio expression",
    ],
    basewearZh: [
      "浅灰纯棉修身无标圆领T恤配直筒长裤",
      "极简纯灰修身棉质打底衣裤配小白鞋",
    ],
    basewearEn: [
      "plain light-gray fitted logo-free cotton crew-neck tee and straight trousers",
      "minimalist solid gray cotton basewear set and plain white sneakers",
    ],
    styleTags: ["男装", "清爽", "百搭"],
  },
];

interface ColabOnePoseTemplatePool {
  category: Exclude<ColabOneFashionPoseMixerCategory, "all">;
  subjectsZh: string[];
  subjectsEn: string[];
  actionsZh: string[];
  actionsEn: string[];
  framingsZh: string[];
  framingsEn: string[];
}

const COLABONE_POSE_MIXER_POOLS: ColabOnePoseTemplatePool[] = [
  {
    category: "kids",
    subjectsZh: [
      "童模自然开心",
      "小模特灵动俏皮",
      "童模乖巧端正",
      "孩子活力元气",
    ],
    subjectsEn: [
      "child model naturally smiling",
      "playful lively child model",
      "poised sweet child model",
      "energetic cheerful child model",
    ],
    actionsZh: [
      "双手轻提裙摆微微转圈展示裙身蓬度",
      "单手轻举向镜头打招呼另一手自然垂放",
      "双脚轻迈一小步像在快乐散步自然回头",
      "双手自然插兜挺直站立露出开朗甜笑",
      "单手轻扶衣领微歪头展示领口细节",
      "微微侧身45度双臂轻松摆动展示立体版型",
      "轻轻踮起脚尖微微张开双臂展现童趣活力",
      "双手背在身后微微前倾好奇望向镜头",
    ],
    actionsEn: [
      "gently lifting skirt hem in a playful half-twirl showing full drape",
      "waving happily with one hand while the other rests relaxed at side",
      "taking a cheerful small walking step with a natural glance back",
      "standing tall with both hands tucked casually into pockets and a bright smile",
      "lightly touching the collar with a gentle head tilt showing neckline craft",
      "standing at a 45-degree three-quarter angle with relaxed natural stride",
      "tiptoeing playfully with joyful open posture",
      "clasping hands softly behind back with a bright curious smile",
    ],
    framingsZh: [
      "全身正面完整构图",
      "全身微侧四分之三景别",
      "膝上七分活力构图",
      "半身特写突出领口与面容",
    ],
    framingsEn: [
      "full-body front framing",
      "full-body three-quarter framing",
      "three-quarter knee-up framing",
      "waist-up close-up highlighting collar and smile",
    ],
  },
  {
    category: "adult_female",
    subjectsZh: [
      "模特从容松弛",
      "模特优雅挺拔",
      "模特自然随性",
      "模特精致高级",
    ],
    subjectsEn: [
      "model poised and relaxed",
      "model graceful and tall",
      "model effortless and natural",
      "model refined editorial",
    ],
    actionsZh: [
      "单手轻搭腰际重心落于一侧展示收腰线条",
      "自然迈步向前走动衣摆微扬充满律动感",
      "优雅微侧45度回眸看向镜头展现肩背线条",
      "双手轻插裤袋肩部放松展现随性买手风",
      "单手轻抚领口或袖口自然低眉浅笑",
      "完整背面站立微侧脸回望展示背部剪裁与廓形",
      "单腿轻向前点地双臂自然垂落呈现修长比例",
      "微倾身体靠向光影侧展现高级杂志松弛感",
    ],
    actionsEn: [
      "resting one hand lightly on waist with relaxed weight shift showing silhouette",
      "striding naturally forward with gentle fabric movement in hem",
      "turning gracefully at a 45-degree angle glancing back toward camera",
      "sliding hands casually into pockets with relaxed shoulders",
      "lightly touching collar or cuff with a soft serene smile",
      "full rear-view stance with subtle over-the-shoulder glance showcasing back tailoring",
      "placing one foot softly forward elongating full-body proportions",
      "leaning gently toward soft studio window light with editorial poise",
    ],
    framingsZh: [
      "全身正面电商主图景别",
      "全身45度微侧构图",
      "全身背面廓形构图",
      "半身中景展现版型与面料",
    ],
    framingsEn: [
      "full-body front e-commerce framing",
      "full-body 45-degree side framing",
      "full-body back silhouette framing",
      "waist-up medium framing showcasing fabric drape",
    ],
  },
  {
    category: "adult_male",
    subjectsZh: ["男模挺拔利落", "男模松弛自然", "男模沉稳干练"],
    subjectsEn: [
      "male model tall and sharp",
      "male model relaxed and effortless",
      "male model calm and tailored",
    ],
    actionsZh: [
      "单手轻插裤袋另一手自然垂放正面稳健站立",
      "微侧身45度目光平视镜头展现立体肩线",
      "自然大步向前行走衣角微动充满质感",
      "双手轻扶外套前襟或整理袖口细节",
      "完整背面站立微侧头展现后背剪裁与版型",
    ],
    actionsEn: [
      "one hand casually in pocket, other relaxed at side, crisp front stance",
      "45-degree three-quarter stance looking cleanly at camera showing shoulder line",
      "confident natural walking stride with authentic fabric drape",
      "adjusting lapel or cuff gently with composed expression",
      "clean full back-view stance highlighting back tailoring",
    ],
    framingsZh: [
      "全身正面完整构图",
      "全身微侧四分之三景别",
      "半身中景突出肩领线条",
      "全身背面构图",
    ],
    framingsEn: [
      "full-body front framing",
      "full-body three-quarter framing",
      "waist-up medium framing",
      "full-body back framing",
    ],
  },
  {
    category: "detail",
    subjectsZh: [
      "微距半身构图",
      "中近景棚拍构图",
      "细节聚焦视角",
      "清晰面料特写",
    ],
    subjectsEn: [
      "close-up half-body framing",
      "medium-close studio framing",
      "detail-focused studio angle",
      "crisp fabric detail",
    ],
    actionsZh: [
      "正面半身轻抚领口与前胸印花清晰呈现织物肌理",
      "微侧半身抬手展示袖口走线与纽扣光泽",
      "背后半身特写展示后领压线与腰部收省工艺",
      "自然垂手半身正拍完整展示胸前刺绣与色彩还原",
    ],
    actionsEn: [
      "waist-up front close-up highlighting neckline stitching and chest texture",
      "three-quarter close-up subtly showing sleeve cuff tailoring and buttons",
      "rear upper-body close-up highlighting back collar seam and drape",
      "clean front waist-up portrait displaying true-to-life embroidery and color",
    ],
    framingsZh: ["胸上半身细节特写", "腰上七分高清质感景别"],
    framingsEn: ["chest-up detail close-up", "waist-up crisp texture framing"],
  },
];

type ColabOnePromptLocale = "zh-CN" | "zh-Hant" | "en" | "ja" | "ko";
type ColabOneModelAudience = ColabOneMixedChip["audience"];
type ColabOnePoseCategory = Exclude<ColabOneFashionPoseMixerCategory, "all">;

interface ColabOneModelPromptParts {
  ages: string[];
  hairs: string[];
  expressions: string[];
  vibes: string[];
  basewear: string[];
  styleTags: string[];
}

interface ColabOneLocalizedModelTemplate {
  ages: Record<ColabOneModelAudience, string[]>;
  hairs: string[];
  expressions: string[];
  vibes: string[];
  basewear: string[];
}

const COLABONE_LOCALIZED_MODEL_TEMPLATES: Record<
  "zh-Hant" | "ja" | "ko",
  ColabOneLocalizedModelTemplate
> = {
  "zh-Hant": {
    ages: {
      kids_toddler: [
        "2歲半開朗幼童女模特",
        "3歲活潑幼童男模特",
        "2歲圓臉幼童模特",
      ],
      kids_young: ["4歲清新小女孩模特", "5歲開朗小男孩模特", "6歲自然小童模特"],
      kids_older: ["7歲活潑女孩模特", "9歲陽光男孩模特", "10歲自然大童模特"],
      kids_teen: [
        "11歲清新少女模特",
        "13歲開朗少年男模特",
        "14歲運動風少年模特",
      ],
      adult_female: [
        "23歲清新女裝模特",
        "25歲優雅女裝模特",
        "26歲自然知性女模特",
      ],
      adult_male: ["23歲清爽男裝模特", "25歲休閒男裝模特", "28歲沉穩男裝模特"],
    },
    hairs: ["自然柔順黑髮", "清爽整齊的短髮", "蓬鬆自然微捲髮"],
    expressions: ["自然微笑看向鏡頭", "放鬆自信的表情", "開朗明亮的笑容"],
    vibes: ["清新服裝目錄攝影", "柔和自然光棚拍", "極簡電商商品照"],
    basewear: ["穿無標誌淺灰純棉上衣與長褲", "穿素色米白純棉上衣與直筒褲"],
  },
  ja: {
    ages: {
      kids_toddler: [
        "2歳半の幼児女の子モデル",
        "3歳の元気な幼児男の子モデル",
        "2歳の丸顔の幼児モデル",
      ],
      kids_young: [
        "4歳の明るい女の子モデル",
        "5歳の元気な男の子モデル",
        "6歳の自然なキッズモデル",
      ],
      kids_older: [
        "7歳の活発な女の子モデル",
        "9歳の爽やかな男の子モデル",
        "10歳の自然なキッズモデル",
      ],
      kids_teen: [
        "11歳の爽やかな少女モデル",
        "13歳の明るい少年モデル",
        "14歳のスポーティーな少年モデル",
      ],
      adult_female: [
        "23歳の爽やかな女性モデル",
        "25歳の上品な女性モデル",
        "26歳の落ち着いた女性モデル",
      ],
      adult_male: [
        "23歳の爽やかな男性モデル",
        "25歳のカジュアルな男性モデル",
        "28歳の落ち着いた男性モデル",
      ],
    },
    hairs: [
      "自然で滑らかな黒髪",
      "清潔感のある短い髪",
      "ふんわりした自然なウェーブヘア",
    ],
    expressions: [
      "カメラに向けて自然に微笑む",
      "リラックスした自信のある表情",
      "明るく親しみやすい笑顔",
    ],
    vibes: [
      "爽やかな衣服カタログ写真",
      "柔らかな自然光のスタジオ撮影",
      "シンプルな通販商品写真",
    ],
    basewear: [
      "無地の薄灰色の綿製トップスと長ズボンを着用",
      "無地の生成りの綿製トップスとストレートパンツを着用",
    ],
  },
  ko: {
    ages: {
      kids_toddler: [
        "두 살 반의 여자 유아 모델",
        "세 살의 활발한 남자 유아 모델",
        "두 살의 둥근 얼굴 유아 모델",
      ],
      kids_young: [
        "네 살의 밝은 여자 어린이 모델",
        "다섯 살의 활발한 남자 어린이 모델",
        "여섯 살의 자연스러운 어린이 모델",
      ],
      kids_older: [
        "일곱 살의 활발한 여자 어린이 모델",
        "아홉 살의 밝은 남자 어린이 모델",
        "열 살의 자연스러운 어린이 모델",
      ],
      kids_teen: [
        "열한 살의 산뜻한 소녀 모델",
        "열세 살의 밝은 소년 모델",
        "열네 살의 운동복 스타일 소년 모델",
      ],
      adult_female: [
        "23세의 산뜻한 여성 모델",
        "25세의 우아한 여성 모델",
        "26세의 차분한 여성 모델",
      ],
      adult_male: [
        "23세의 산뜻한 남성 모델",
        "25세의 캐주얼한 남성 모델",
        "28세의 차분한 남성 모델",
      ],
    },
    hairs: [
      "자연스럽고 매끄러운 검은 머리",
      "깔끔하게 정돈한 짧은 머리",
      "볼륨감 있는 자연스러운 웨이브 머리",
    ],
    expressions: [
      "카메라를 향한 자연스러운 미소",
      "편안하고 자신감 있는 표정",
      "밝고 친근한 웃음",
    ],
    vibes: [
      "산뜻한 의류 카탈로그 사진",
      "부드러운 자연광 스튜디오 촬영",
      "간결한 온라인 상품 사진",
    ],
    basewear: [
      "로고 없는 연회색 면 상의와 긴 바지 착용",
      "무지 크림색 면 상의와 일자 바지 착용",
    ],
  },
};

interface ColabOnePosePromptParts {
  subjects: string[];
  actions: string[];
  framings: string[];
}

const COLABONE_LOCALIZED_POSE_TEMPLATES: Record<
  "zh-Hant" | "ja" | "ko",
  Record<ColabOnePoseCategory, ColabOnePosePromptParts>
> = {
  "zh-Hant": {
    kids: {
      subjects: [
        "童模自然開朗",
        "小模特活潑可愛",
        "童模端正放鬆",
        "孩子充滿活力",
      ],
      actions: [
        "輕提裙襬自然轉身展示垂墜感",
        "單手向鏡頭揮手另一手自然垂放",
        "自然邁步並輕輕回頭",
        "雙手插袋站立微笑",
        "輕扶衣領展示領口細節",
        "側身45度展示立體版型",
        "輕輕踮起腳尖張開雙臂",
        "雙手放在身後輕輕前傾",
      ],
      framings: [
        "正面全身構圖",
        "側面全身構圖",
        "膝上構圖",
        "半身近景展示領口與表情",
      ],
    },
    adult_female: {
      subjects: [
        "女模特從容放鬆",
        "女模特優雅挺拔",
        "女模特自然隨性",
        "女模特精緻俐落",
      ],
      actions: [
        "單手輕搭腰際展示腰線",
        "自然向前邁步讓衣襬輕動",
        "側身45度回眸看向鏡頭",
        "雙手插袋並放鬆肩膀",
        "輕撫領口或袖口自然微笑",
        "完整背面站立展示背部剪裁",
        "單腿輕向前點地展示全身比例",
        "向柔光處輕傾身體",
      ],
      framings: [
        "正面全身商品照",
        "45度側面全身構圖",
        "背面全身構圖",
        "半身中景展示面料",
      ],
    },
    adult_male: {
      subjects: ["男模特挺拔俐落", "男模特放鬆自然", "男模特沉穩端正"],
      actions: [
        "單手插袋正面站立",
        "側身45度展示肩線",
        "自然向前大步行走",
        "輕整衣襟或袖口",
        "完整背面站立展示背部剪裁",
      ],
      framings: ["正面全身構圖", "側面全身構圖", "半身中景", "背面全身構圖"],
    },
    detail: {
      subjects: [
        "服裝細節特寫",
        "清晰棚拍細節",
        "面料質感展示",
        "剪裁細節展示",
      ],
      actions: [
        "正面近景展示領口與胸前面料",
        "側面近景展示袖口與鈕扣",
        "背面近景展示後領與腰部剪裁",
        "正面近景展示胸前刺繡",
      ],
      framings: ["胸部以上近景", "腰部以上近景"],
    },
  },
  ja: {
    kids: {
      subjects: [
        "自然で明るいキッズモデル",
        "元気で親しみやすいキッズモデル",
        "落ち着いたキッズモデル",
        "活発なキッズモデル",
      ],
      actions: [
        "スカートの裾を軽く持ち自然に回って形を見せる",
        "片手でカメラに手を振りもう一方は自然に下ろす",
        "自然に一歩進んで軽く振り返る",
        "両手をポケットに入れて立ち微笑む",
        "襟に軽く触れて首元の細部を見せる",
        "45度横を向いて服の立体感を見せる",
        "つま先立ちで両腕を軽く広げる",
        "両手を背中に回して少し前かがみになる",
      ],
      framings: [
        "正面の全身構図",
        "斜め向きの全身構図",
        "膝上の構図",
        "襟と表情を見せる半身の近景",
      ],
    },
    adult_female: {
      subjects: [
        "リラックスした女性モデル",
        "優雅な女性モデル",
        "自然体の女性モデル",
        "洗練された女性モデル",
      ],
      actions: [
        "片手を腰に軽く添えてウエストラインを見せる",
        "前へ自然に歩き服の裾を軽く動かす",
        "45度横を向いてカメラを振り返る",
        "両手をポケットに入れて肩をリラックスさせる",
        "襟か袖口に軽く触れて微笑む",
        "背面を向いて立ち背中の仕立てを見せる",
        "片足を前に軽く伸ばし全身のバランスを見せる",
        "柔らかな光の方向へ体を軽く傾ける",
      ],
      framings: [
        "正面の全身カタログ構図",
        "45度横向きの全身構図",
        "背面の全身構図",
        "生地を見せる半身の構図",
      ],
    },
    adult_male: {
      subjects: [
        "姿勢のよい男性モデル",
        "自然体の男性モデル",
        "落ち着いた男性モデル",
      ],
      actions: [
        "片手をポケットに入れて正面を向いて立つ",
        "45度横を向いて肩のラインを見せる",
        "自然に大きく一歩前へ進む",
        "襟元か袖口を軽く整える",
        "背面を向いて立ち背中の仕立てを見せる",
      ],
      framings: [
        "正面の全身構図",
        "斜め向きの全身構図",
        "半身の構図",
        "背面の全身構図",
      ],
    },
    detail: {
      subjects: [
        "服の細部のクローズアップ",
        "鮮明なスタジオの近景",
        "生地の質感を見せる構図",
        "仕立ての細部を見せる構図",
      ],
      actions: [
        "正面から襟元と胸の生地を見せる",
        "斜めから袖口とボタンを見せる",
        "背面から襟と腰の仕立てを見せる",
        "正面から胸の刺繍を見せる",
      ],
      framings: ["胸より上の近景", "腰より上の近景"],
    },
  },
  ko: {
    kids: {
      subjects: [
        "자연스럽고 밝은 어린이 모델",
        "활발하고 친근한 어린이 모델",
        "단정한 어린이 모델",
        "활기찬 어린이 모델",
      ],
      actions: [
        "치맛자락을 살짝 잡고 자연스럽게 돌아 형태를 보여 주기",
        "한 손으로 카메라를 향해 인사하고 다른 손은 편하게 내리기",
        "자연스럽게 한 걸음 걷고 살짝 뒤돌아보기",
        "양손을 주머니에 넣고 서서 미소 짓기",
        "옷깃에 가볍게 손을 대어 목선 디테일 보여 주기",
        "45도 측면으로 서서 옷의 입체감 보여 주기",
        "까치발을 들고 양팔을 가볍게 벌리기",
        "양손을 등 뒤에 두고 살짝 앞으로 기울이기",
      ],
      framings: [
        "정면 전신 구도",
        "측면 전신 구도",
        "무릎 위 구도",
        "옷깃과 표정을 보여 주는 반신 근접 구도",
      ],
    },
    adult_female: {
      subjects: [
        "편안한 여성 모델",
        "우아한 여성 모델",
        "자연스러운 여성 모델",
        "세련된 여성 모델",
      ],
      actions: [
        "한 손을 허리에 가볍게 올려 허리선 보여 주기",
        "앞으로 자연스럽게 걸어 옷자락을 가볍게 움직이기",
        "45도 측면으로 서서 카메라 돌아보기",
        "양손을 주머니에 넣고 어깨 힘 빼기",
        "옷깃이나 소매 끝을 가볍게 만지며 미소 짓기",
        "뒤를 향해 서서 등 부분 재단 보여 주기",
        "한 발을 앞으로 살짝 내밀어 전신 비율 보여 주기",
        "부드러운 빛 쪽으로 몸을 살짝 기울이기",
      ],
      framings: [
        "정면 전신 카탈로그 구도",
        "45도 측면 전신 구도",
        "후면 전신 구도",
        "원단을 보여 주는 반신 구도",
      ],
    },
    adult_male: {
      subjects: [
        "자세가 바른 남성 모델",
        "편안한 남성 모델",
        "차분한 남성 모델",
      ],
      actions: [
        "한 손을 주머니에 넣고 정면으로 서기",
        "45도 측면으로 서서 어깨선 보여 주기",
        "자연스럽게 앞으로 크게 한 걸음 걷기",
        "옷깃이나 소매 끝을 가볍게 정돈하기",
        "뒤를 향해 서서 등 부분 재단 보여 주기",
      ],
      framings: [
        "정면 전신 구도",
        "측면 전신 구도",
        "반신 구도",
        "후면 전신 구도",
      ],
    },
    detail: {
      subjects: [
        "의류 디테일 클로즈업",
        "선명한 스튜디오 근접 촬영",
        "원단 질감 구도",
        "재단 디테일 구도",
      ],
      actions: [
        "정면에서 옷깃과 가슴 부분 원단 보여 주기",
        "측면에서 소매 끝과 단추 보여 주기",
        "뒤에서 옷깃과 허리 부분 재단 보여 주기",
        "정면에서 가슴 부분 자수 보여 주기",
      ],
      framings: ["가슴 위 근접 구도", "허리 위 근접 구도"],
    },
  },
};

// The action determines the compatible camera direction and crop. Sampling these
// independently can request both a rear pose and a front frame in the same image.
const COLABONE_POSE_ACTION_FRAMINGS: Record<ColabOnePoseCategory, number[][]> =
  {
    kids: [
      [0, 1],
      [0, 2, 3],
      [0, 1],
      [0, 1],
      [0, 1, 3],
      [1],
      [0, 1],
      [0, 1, 2],
    ],
    adult_female: [
      [0, 1, 3],
      [0, 1],
      [1],
      [0, 1, 3],
      [0, 1, 3],
      [2],
      [0, 1],
      [0, 1, 3],
    ],
    adult_male: [[0], [1], [0, 1], [0, 1, 2], [3]],
    detail: [[0, 1], [0, 1], [1], [0, 1]],
  };

function colabOnePromptLocale(locale?: string): ColabOnePromptLocale {
  const value = (locale || "zh-CN").replace(/_/g, "-").toLowerCase();
  if (value.startsWith("ja")) return "ja";
  if (value.startsWith("ko")) return "ko";
  if (/^zh-(tw|hk|mo|hant)(-|$)/.test(value)) return "zh-Hant";
  return value.startsWith("zh") ? "zh-CN" : "en";
}

function colabOnePromptCount(count?: number): number {
  return Number.isFinite(count)
    ? Math.max(1, Math.min(10, Math.trunc(count!)))
    : 6;
}

function pickRandom<T>(arr: T[], rng: () => number): T {
  const value = rng();
  const fraction = Number.isFinite(value)
    ? Math.max(0, Math.min(1 - Number.EPSILON, value))
    : 0;
  return arr[Math.floor(fraction * arr.length)];
}

function colabOneModelPromptParts(
  pool: ColabOneModelPersonaTemplate,
  locale: ColabOnePromptLocale,
): ColabOneModelPromptParts {
  if (locale === "zh-Hant" || locale === "ja" || locale === "ko") {
    const translated = COLABONE_LOCALIZED_MODEL_TEMPLATES[locale];
    return {
      ...translated,
      ages: translated.ages[pool.audience],
      styleTags: [translated.vibes[0]],
    };
  }
  const en = locale === "en";
  return {
    ages: en ? pool.agesEn : pool.agesZh,
    hairs: en ? pool.hairsEn : pool.hairsZh,
    expressions: en ? pool.expressionsEn : pool.expressionsZh,
    vibes: en ? pool.vibesEn : pool.vibesZh,
    basewear: en ? pool.basewearEn : pool.basewearZh,
    styleTags: en ? [pool.vibesEn[0]] : pool.styleTags,
  };
}

function colabOnePosePromptParts(
  pool: ColabOnePoseTemplatePool,
  locale: ColabOnePromptLocale,
): ColabOnePosePromptParts {
  if (locale === "zh-Hant" || locale === "ja" || locale === "ko") {
    return COLABONE_LOCALIZED_POSE_TEMPLATES[locale][pool.category];
  }
  const en = locale === "en";
  return {
    subjects: en ? pool.subjectsEn : pool.subjectsZh,
    actions: en ? pool.actionsEn : pool.actionsZh,
    framings: en ? pool.framingsEn : pool.framingsZh,
  };
}

const COLABONE_MODEL_STYLE_DIRECTION_PHRASES: Record<
  ColabOnePromptLocale,
  Record<Exclude<ColabOneModelStyleDirectionId, "all">, string>
> = {
  "zh-CN": {
    jiangnan: "江南清甜画报感",
    korean: "韩系买手店简约风",
    japanese: "日系森系杂志感",
    guofeng: "新中式国风雅致感",
    editorial: "欧美高定画报质感",
    minimal: "极简商业电商棚拍风",
  },
  "zh-Hant": {
    jiangnan: "江南清甜畫報感",
    korean: "韓系買手店簡約風",
    japanese: "日系森系雜誌感",
    guofeng: "新中式國風雅緻感",
    editorial: "歐美高訂畫報質感",
    minimal: "極簡商業電商棚拍風",
  },
  en: {
    jiangnan: "soft Jiangnan boutique lookbook style",
    korean: "Korean select-shop minimalist aesthetic",
    japanese: "natural Japanese Mori magazine feel",
    guofeng: "modern Neo-Chinese elegant aesthetic",
    editorial: "Western high-fashion editorial presence",
    minimal: "clean minimalist studio e-commerce look",
  },
  ja: {
    jiangnan: "上品で爽やかな東アジアブティック感",
    korean: "韓国セレクトショップ風の洗練ミニマル感",
    japanese: "自然な森ガール雑誌テイスト",
    guofeng: "モダンなネオチャイニーズ上品感",
    editorial: "欧米ファッション誌のハイエンド感",
    minimal: "シンプルな商用スタジオECテイスト",
  },
  ko: {
    jiangnan: "청아한 동아시아 부티크 화보 무드",
    korean: "한국 편집숍 미니멀 룩북 무드",
    japanese: "내추럴 일본 모리 매거진 무드",
    guofeng: "모던 오리엔탈 우아한 무드",
    editorial: "유럽 하이패션 매거진 화보 무드",
    minimal: "깔끔한 미니멀 커머셜 스튜디오 무드",
  },
};

const COLABONE_MODEL_VIBE_DIRECTION_PHRASES: Record<
  ColabOnePromptLocale,
  Record<Exclude<ColabOneModelVibeDirectionId, "all">, string>
> = {
  "zh-CN": {
    sunny: "阳光元气明朗神态",
    cool: "清冷高级松弛气场",
    gentle: "温柔亲和治愈微笑",
    playful: "灵动俏皮鲜活表现力",
  },
  "zh-Hant": {
    sunny: "陽光元氣明朗神態",
    cool: "清冷高級鬆弛氣場",
    gentle: "溫柔親和治癒微笑",
    playful: "靈動俏皮鮮活表現力",
  },
  en: {
    sunny: "bright sunny energetic expression",
    cool: "cool composed editorial poise",
    gentle: "warm gentle approachable smile",
    playful: "lively playful expressive charm",
  },
  ja: {
    sunny: "明るく爽やかな元気表情",
    cool: "クールで洗練された余裕ある佇まい",
    gentle: "優しく親しみやすい癒やし微笑み",
    playful: "生き生きとしたお茶目な表現力",
  },
  ko: {
    sunny: "밝고 생기 넘치는 환한 표정",
    cool: "시크하고 세련된 여유로운 무드",
    gentle: "따뜻하고 친근한 부드러운 미소",
    playful: "발랄하고 생동감 있는 표현력",
  },
};

export function formatColabOneModelDirectionPrompt(
  direction?: ColabOneModelDirectionFilter,
): { styleHint: string; userInput: string } {
  if (!direction) return { styleHint: "", userInput: "" };
  const styleId =
    direction.style && direction.style !== "all" ? direction.style : undefined;
  const vibeId =
    direction.vibe && direction.vibe !== "all" ? direction.vibe : undefined;
  const keywords = (direction.keywords || "").trim();

  const styleHint = styleId
    ? COLABONE_MODEL_STYLE_DIRECTION_PHRASES["zh-CN"][styleId]
    : "";
  const clauses: string[] = [];
  if (styleHint) clauses.push(`视觉风格：${styleHint}`);
  if (vibeId) {
    clauses.push(
      `气质神态：${COLABONE_MODEL_VIBE_DIRECTION_PHRASES["zh-CN"][vibeId]}`,
    );
  }
  if (keywords) clauses.push(`核心细节关键词：${keywords}`);
  return {
    styleHint,
    userInput: clauses.join("；"),
  };
}

/** Generate fresh model descriptions without duplicates or excluded suggestions. */
export function mixColabOneModelChips(options: {
  audience?: ColabOneFashionAudienceId;
  direction?: ColabOneModelDirectionFilter;
  count?: number;
  exclude?: string[];
  locale?: string;
  rng?: () => number;
}): ColabOneMixedChip[] {
  const audience = options.audience || "all";
  const count = colabOnePromptCount(options.count);
  const seen = new Set((options.exclude || []).map((s) => s.trim()));
  const rng = options.rng || Math.random;
  const locale = colabOnePromptLocale(options.locale);
  const styleId =
    options.direction?.style && options.direction.style !== "all"
      ? options.direction.style
      : undefined;
  const vibeId =
    options.direction?.vibe && options.direction.vibe !== "all"
      ? options.direction.vibe
      : undefined;
  const keywords = (options.direction?.keywords || "").trim();
  const separator =
    locale === "zh-CN" || locale === "zh-Hant"
      ? "，"
      : locale === "ja"
        ? "、"
        : ", ";
  let pools = COLABONE_MODEL_PERSONA_POOLS.filter(
    (pool) =>
      audience === "all" ||
      (audience === "kids_all"
        ? pool.audience.startsWith("kids_")
        : pool.audience === audience),
  );
  if (!pools.length) pools = COLABONE_MODEL_PERSONA_POOLS;
  const results: ColabOneMixedChip[] = [];
  const styleOverride = styleId
    ? COLABONE_MODEL_STYLE_DIRECTION_PHRASES[locale][styleId]
    : "";
  const vibeOverride = vibeId
    ? COLABONE_MODEL_VIBE_DIRECTION_PHRASES[locale][vibeId]
    : "";
  const candidates = pools.map((pool) => {
    const parts = colabOneModelPromptParts(pool, locale);
    const dimensions = [
      parts.ages,
      parts.hairs,
      vibeOverride ? parts.expressions.map((exp) => `${exp}${separator}${vibeOverride}`) : parts.expressions,
      styleOverride ? [styleOverride] : parts.vibes,
      parts.basewear,
    ];
    return {
      pool,
      parts,
      dimensions,
      size: dimensions.reduce((size, values) => size * values.length, 1),
    };
  });
  function append(candidate: (typeof candidates)[number], index: number) {
    const parts = candidate.dimensions.map((values) => {
      const part = values[index % values.length];
      index = Math.floor(index / values.length);
      return part;
    });
    if (locale === "zh-CN") parts[4] = "穿" + parts[4];
    if (keywords) parts.push(keywords);
    const text = parts.join(separator);
    if (seen.has(text)) return;
    seen.add(text);
    results.push({
      text,
      audience: candidate.pool.audience,
      styleTag: styleOverride || pickRandom(candidate.parts.styleTags, rng),
    });
  }
  for (
    let attempt = 0;
    attempt < count * 18 && results.length < count;
    attempt++
  ) {
    const candidate = candidates[attempt % candidates.length];
    const fraction = rng();
    const index = Number.isFinite(fraction)
      ? Math.floor(
          Math.max(0, Math.min(1 - Number.EPSILON, fraction)) * candidate.size,
        )
      : 0;
    append(candidate, index);
  }
  // Deterministic exhaustion fallback also handles a low-entropy RNG without
  // returning fewer chips while unused combinations remain.
  for (
    let index = 0;
    results.length < count && candidates.some((c) => index < c.size);
    index++
  ) {
    for (const candidate of candidates) {
      if (results.length >= count) break;
      if (index < candidate.size) append(candidate, index);
    }
  }
  return results;
}

/** Generate coherent pose/camera pairs and sample without replacement. */
export function mixColabOnePoseChips(options: {
  category?: ColabOneFashionPoseMixerCategory;
  count?: number;
  exclude?: string[];
  locale?: string;
  rng?: () => number;
}): string[] {
  const category = options.category || "all";
  const count = colabOnePromptCount(options.count);
  const seen = new Set((options.exclude || []).map((s) => s.trim()));
  const rng = options.rng || Math.random;
  const locale = colabOnePromptLocale(options.locale);
  const separator =
    locale === "zh-CN" || locale === "zh-Hant"
      ? "，"
      : locale === "ja"
        ? "、"
        : ", ";
  let pools = COLABONE_POSE_MIXER_POOLS.filter(
    (pool) => category === "all" || pool.category === category,
  );
  if (!pools.length) pools = COLABONE_POSE_MIXER_POOLS;
  const candidates = pools.map((pool) => {
    const parts = colabOnePosePromptParts(pool, locale);
    const items: string[] = [];
    for (const subject of parts.subjects) {
      for (let index = 0; index < parts.actions.length; index++) {
        for (const frame of COLABONE_POSE_ACTION_FRAMINGS[pool.category][
          index
        ]) {
          const text = [
            subject,
            parts.actions[index],
            parts.framings[frame],
          ].join(separator);
          if (!seen.has(text)) {
            seen.add(text);
            items.push(text);
          }
        }
      }
    }
    return items;
  });
  const results: string[] = [];
  while (results.length < count && candidates.some((items) => items.length)) {
    for (const items of candidates) {
      if (!items.length || results.length >= count) continue;
      const choice = pickRandom(items, rng);
      results.push(choice);
      items.splice(items.indexOf(choice), 1);
    }
  }
  return results;
}
