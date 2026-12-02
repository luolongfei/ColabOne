/**
 * Offline multi-dimensional 2D anime prompt inspiration mixer for ColabOne.
 *
 * Serves as Track 1 (instant, zero-API, zero-GPU) alongside LLM API prompt generation
 * across 2D characters, scenes, key props, story outlines, and surgical tweak chips.
 */

export type ColabOneAnimeArchetypeId =
  | "all"
  | "shonen"
  | "heroine"
  | "guofeng"
  | "cyber"
  | "mystery"
  | "cute";

export interface ColabOneAnimeMixedChip {
  text: string;
  suggestedName: string;
  archetype?: Exclude<ColabOneAnimeArchetypeId, "all">;
  styleTag?: string;
}

export interface ColabOneAnimeStoryChip {
  title: string;
  outline: string;
  style: "jp_cel" | "cn_cinematic";
}

interface ColabOneAnimeCharacterPool {
  archetype: Exclude<ColabOneAnimeArchetypeId, "all">;
  styleTag: string;
  names: string[];
  hairs: string[];
  eyes: string[];
  outfits: string[];
  accessories: string[];
}

const ANIME_CHARACTER_POOLS: ColabOneAnimeCharacterPool[] = [
  {
    archetype: "shonen",
    styleTag: "热血少年",
    names: ["凌炎", "星野岚", "赤羽翔", "陆川", "苍真"],
    hairs: [
      "利落微翘的黑红挑染短发",
      "蓬松银灰色碎发配额前护额",
      "飞扬的深蓝刺猬短发",
      "干净凌厉的乌黑少年短发",
    ],
    eyes: [
      "炽热琥珀金瞳、眼神坚定燃魂",
      "锐利赤红眼眸、嘴角带着自信笑意",
      "清亮翠绿双瞳、神情果决无畏",
      "深邃星蓝瞳孔、眉宇透着倔强",
    ],
    outfits: [
      "黑金高领立领战斗夹克配束腿战术裤与短靴",
      "白蓝学院风敞怀风衣内搭连帽卫衣与露指手套",
      "绯红织纹羽织配修身黑色劲装与绷带护腕",
      "深灰机能风短款冲锋衣配亮橙色织带束腰",
    ],
    accessories: [
      "腰间佩挂散发微光的银刃太刀",
      "手腕缠绕符文绷带与发光指环",
      "颈间挂着一枚裂纹星辰吊坠",
      "背负可折叠双刃能量长刀",
    ],
  },
  {
    archetype: "heroine",
    styleTag: "高颜少女",
    names: ["林渊", "白川汐", "朝仓晴", "苏晚樱", "璃月"],
    hairs: [
      "飘逸银白高马尾配轻盈空气刘海",
      "及腰黑长直姬发式配绯红丝带",
      "柔雾樱花粉微卷双马尾",
      "渐层星夜蓝长发侧编细麻花辫",
    ],
    eyes: [
      "清澈琥珀琉璃瞳、神情温柔又笃定",
      "璀璨紫罗兰星瞳、微微浅笑有灵气",
      "明澈海蓝双眸、目光澄澈专注",
      "清冷绯红凤眼、自带高岭之花气质",
    ],
    outfits: [
      "黑金滚边学院风剑士短外套配百褶裙与过膝长袜",
      "纯白荷叶边水手领连衣裙配藏青蝴蝶结披肩",
      "星轨刺绣靛蓝斗篷配白色修身骑士裙与长靴",
      "淡樱色针织开衫配浅灰格纹百褶裙与乐福鞋",
    ],
    accessories: [
      "手持细长水晶星纹细剑",
      "发间别着半透明发光蝶翼发卡",
      "腰畔垂挂鎏金怀表与星盘挂饰",
      "手握漂浮光粒的魔法书",
    ],
  },
  {
    archetype: "guofeng",
    styleTag: "古风仙侠",
    names: ["沈清辞", "谢云舟", "云舒", "裴景行", "扶摇"],
    hairs: [
      "墨黑长发高束玉冠、额侧垂落两缕碎发",
      "雪白及腰长发以青玉流苏簪半挽",
      "乌黑顺滑长发编双环发髻配金步摇",
      "墨玉长发随风微扬、束玄金发带",
    ],
    eyes: [
      "温润丹凤墨瞳、气质清雅出尘",
      "琉璃金瞳、眉心一点朱砂灵印",
      "冷冽寒星眼眸、神色淡然孤傲",
      "含笑杏眼、眼尾轻扫淡绯红晕",
    ],
    outfits: [
      "青白渐变云纹广袖仙袍配鎏金腰封与轻纱披帛",
      "玄黑暗金麒麟纹劲装长袍配流苏玉带",
      "霜白绣竹立领大袖道袍配墨青长裙",
      "朱红鎏金敦煌飞天飘带衣裙配镂空臂钏",
    ],
    accessories: [
      "背负一柄寒光缭绕的青霜古剑",
      "手持折扇扇面绘水墨山河",
      "腰悬温润发亮的灵玉佩与竹笛",
      "指尖环绕微光灵符与青莲虚影",
    ],
  },
  {
    archetype: "cyber",
    styleTag: "赛博都市",
    names: ["零号·夜", "赛琳娜", "K-09 凛", "陆离", "霓虹"],
    hairs: [
      "荧光青蓝挑染狼尾短发",
      "赛博紫银渐变齐耳波波头",
      "冷白利落偏分短发配全息发夹",
      "霓虹粉紫高挑双丸子头",
    ],
    eyes: [
      "义眼流光青瞳、带细微数据刻度环",
      "冷酷冰蓝电光眸、神情冷静锐利",
      "异色金蓝双瞳、带俏皮不羁神态",
      "深紫霓虹瞳孔、目光敏锐沉着",
    ],
    outfits: [
      "透明镭射反光机能夹克内搭黑色战术背心与多口袋工装裤",
      "哑光黑配荧光青线条紧身作战服与悬浮短靴",
      "银灰拼接科技感风衣配发光灯带立领",
      "街头潮酷涂鸦飞行夹克配机械护膝与滑板鞋",
    ],
    accessories: [
      "头戴透明发光猫耳全息耳机",
      "左臂为精致白金流线型机械义肢",
      "手中握着蓝光脉冲高频战刃",
      "鼻梁架着半透明 HUD 数据护目镜",
    ],
  },
  {
    archetype: "mystery",
    styleTag: "高冷气场",
    names: ["夜未央", "黑川怜", "司徒烬", "绯音", "莫言"],
    hairs: [
      "优雅酒红色波浪大长发",
      "冷峻鸦黑齐肩狼尾发遮住一侧眉梢",
      "银灰大背头留几缕散落额发",
      "乌黑高盘发配银色玫瑰发钗",
    ],
    eyes: [
      "狭长冷金竖瞳、神态从容压迫感十足",
      "深邃酒红魅眸、唇角噙着神秘弧度",
      "寒霜灰蓝眼瞳、面容冷峻克制",
      "暗紫幽光眼眸、眉梢微挑气场强大",
    ],
    outfits: [
      "修身暗黑哥特风长款燕尾大衣配酒红丝绒马甲",
      "黑银刺绣高开叉修身礼服外套披肩大衣",
      "深墨军装风双排扣长风衣配金链肩章与黑手套",
      "黑紫渐变华丽宫廷立领长袍配金属胸针",
    ],
    accessories: [
      "戴着单边金链单片眼镜",
      "手持银雕乌鸦柄细长手杖",
      "指尖燃着一簇幽蓝冷焰",
      "肩头停着一只机械黑羽渡鸦",
    ],
  },
  {
    archetype: "cute",
    styleTag: "元气萌系",
    names: ["小桃", "米可", "星糖", "小满", "糯米团"],
    hairs: [
      "蓬松焦糖棕卷发双团子头配毛绒发圈",
      "奶黄色齐刘海波波头配星星发夹",
      "薄荷绿微卷双马尾配蝴蝶结丝带",
      "暖橘色短卷发头顶有一撮可爱呆毛",
    ],
    eyes: [
      "圆润亮晶晶琥珀大眼、元气满满灿烂甜笑",
      "水汪汪樱粉圆瞳、微微歪头软萌好奇",
      "清甜薄荷绿星眼、露出一颗小虎牙笑意",
      "明亮天蓝大眼睛、脸颊带着柔粉红晕",
    ],
    outfits: [
      "奶油白蓬蓬灯笼袖连衣裙配莓果红背带小围裙",
      "浅蓝水手领元气针织毛衣配格纹小短裙与泡泡袜",
      "软萌小熊连帽卫衣配牛仔背带短裤与彩色帆布鞋",
      "淡黄向日葵印花小洋装配蕾丝边短披风",
    ],
    accessories: [
      "斜挎一只发光星星造型毛绒小包",
      "怀里抱着一只圆滚滚的魔法小猫玩偶",
      "手持粉色爱心泡泡魔法棒",
      "头上戴着精致贝雷帽配铃铛挂饰",
    ],
  },
];

const ANIME_SCENE_POOLS: ColabOneAnimeMixedChip[] = [
  {
    suggestedName: "雨夜霓虹天台",
    text: "深夜细雨中的赛博都市高楼天台，湿润地面倒映青蓝与洋红霓虹招牌，远处雾气摩天楼林立，电影级逆光与飘散雨丝",
  },
  {
    suggestedName: "黄昏樱花校园天台",
    text: "金色夕阳洒满日系高中教学楼天台，铁丝网外漫天粉色樱花瓣随风飞舞，远方橘红晚霞与积雨云层次分明",
  },
  {
    suggestedName: "云海玉阶仙宗",
    text: "群山云海之上的国风古韵仙门玉阶，飞檐琉璃亭阁沐浴在金色晨光丁达尔光束中，仙鹤掠过翻涌云雾",
  },
  {
    suggestedName: "星夜古镇灯火桥",
    text: "江南水乡石拱桥夜景，两岸挂满暖橘色手绘灯笼倒映碧波河面，青瓦白墙在微蓝星月光下静谧悠远",
  },
  {
    suggestedName: "落日海滨电车站",
    text: "面朝蔚蓝大海的无人海滨小车站，橘金落日将海面染成碎金，铁轨旁摇曳着白色芦苇与海风",
  },
  {
    suggestedName: "秘境荧光森林",
    text: "幽深奇幻的古代巨树森林，林间漂浮着青蓝色荧光孢子与发光蘑菇，一束清冷月光穿透树冠照亮青苔石碑",
  },
  {
    suggestedName: "午后旧书店咖啡馆",
    text: "阳光斜射的温暖木质旧书店与手冲咖啡吧台，空气中微尘闪耀，满墙精装书架与窗外摇曳绿荫",
  },
  {
    suggestedName: "雪夜朱红神社阶梯",
    text: "飘雪静夜中的百级石阶与朱红色鸟居长廊，石灯笼透出暖黄微光，白雪轻覆松枝，氛围静谧空灵",
  },
  {
    suggestedName: "浮空遗迹钟楼",
    text: "漂浮在蓝天白云间的远古机械石质钟楼遗迹，巨大鎏金齿轮缓缓转动，瀑布自崖边倾泻化作彩虹水雾",
  },
  {
    suggestedName: "雷暴剑冢荒原",
    text: "乌云压境的苍茫古战场荒原，无数残剑插满岩石，远处紫色闪电划破苍穹，飞沙与火星随疾风卷起",
  },
];

const ANIME_PROP_POOLS: ColabOneAnimeMixedChip[] = [
  {
    suggestedName: "星陨发光太刀",
    text: "修长弧形黑金刀鞘配半透明星蓝结晶刀刃，护手镂空雕刻星轨纹样，刀身缠绕淡淡青白光晕，纯白干净背景",
  },
  {
    suggestedName: "晨曦星盘法杖",
    text: "象牙白与鎏金交织的细长魔法杖，顶端悬浮旋转的双环黄金星盘与发光蓝宝石核心，垂挂蓝色丝带，纯色背景",
  },
  {
    suggestedName: "青霜灵玉古佩",
    text: "通透青翠冰种古玉雕琢的镂空云龙玉佩，中央嵌微光金纹符印，下坠墨蓝编织流苏穗子，极简背景",
  },
  {
    suggestedName: "脉冲高频战刃",
    text: "赛博朋克流线型银黑钛合金单手战刃，刃缘镶嵌高亮荧光青等离子光条与机械散热孔，纯色背景",
  },
  {
    suggestedName: "时之齿轮怀表",
    text: "复古黄铜雕花翻盖魔法怀表，打开的表盘内悬浮蓝色星图指针与微缩旋转齿轮，拖曳细金链条，纯色背景",
  },
  {
    suggestedName: "赤羽朱雀折扇",
    text: "乌木鎏金扇骨配绯红金箔绘火焰凤凰图案的国风古韵折扇，扇尾垂挂红玛瑙流苏挂坠，纯色背景",
  },
  {
    suggestedName: "魔导水晶圣典",
    text: "深蓝丝绒封面镶嵌鎏金星辰边角与发光紫晶锁扣的厚重魔法古书，书页隐隐浮现金色符文光粒，纯色背景",
  },
  {
    suggestedName: "全息猫耳战术耳机",
    text: "哑光珠光白与霓虹粉透明亚克力打造的未来感猫耳头戴式耳机，耳罩外圈亮起柔和青粉霓虹光环，纯色背景",
  },
];

export const COLABONE_ANIME_STORY_PRESETS: ColabOneAnimeStoryChip[] = [
  {
    title: "雨夜天台 · 宿敌重逢",
    style: "jp_cel",
    outline:
      "深夜暴雨中的霓虹高楼天台，银发少女林渊独自站在积水边缘，突然黑衣宿敌凌炎从雷光中现身。两人简短针锋相对后同时拔刀冲向彼此，刀锋相撞迸发蓝金火花，少女借势跃起一剑斩开雨幕。",
  },
  {
    title: "云海剑鸣 · 问心之约",
    style: "cn_cinematic",
    outline:
      "晨光穿透云海照亮青石仙门玉阶，白衣剑修沈清辞抚剑远望。师妹云舒御风而来递上一枚发光灵玉，告知魔渊异动。两人四目相对立下守护之誓，随后青霜剑出鞘化作流光直冲云霄。",
  },
  {
    title: "黄昏车站 · 未寄出的信",
    style: "jp_cel",
    outline:
      "夕阳西下的海滨无人电车站，海风吹起少女白川汐的长发。电车进站铃声响起，少年星野岚气喘吁吁奔跑上月台，把一封折好的信递进她手里，在橘红晚霞中约定明年樱花季再见。",
  },
  {
    title: "霓虹暗巷 · 零号觉醒",
    style: "cn_cinematic",
    outline:
      "赛博都市雨夜暗巷，警报红光闪烁。少女零号被机械无人机包围，她轻触耳畔全息耳机启动义眼扫描，脉冲蓝刃瞬间展开，在漫天霓虹倒影中高速穿梭击落无人机，转头冷静望向镜头。",
  },
  {
    title: "星灯古桥 · 元气奇遇",
    style: "jp_cel",
    outline:
      "灯笼高挂的江南古镇石桥夜晚，元气少女小桃不小心弄丢了发光魔法怀表。一只会说话的星光小猫突然跃上桥栏引路，带着她在漫天萤火与绚烂烟花中找回怀表，露出灿烂笑容。",
  },
];

export const COLABONE_ANIME_EDIT_QUICK_CHIPS: Record<
  "character" | "scene" | "prop" | "keyframe" | "endframe",
  Array<{ label: string; instruction: string }>
> = {
  character: [
    {
      label: "换发型/发色",
      instruction: "保持人物五官、服装和姿势不变，将发型调整为更有层次感的银白渐变高马尾，发丝更飘逸自然",
    },
    {
      label: "改瞳色眼神",
      instruction: "保持人物和服装不变，将眼睛改成明亮通透的琥珀金瞳孔，增加二次元高光细节，眼神更有神",
    },
    {
      label: "改成温柔微笑",
      instruction: "保持人物身份、发型与服装完全一致，将面部表情调整为温暖明亮的二次元微笑",
    },
    {
      label: "改成战斗神情",
      instruction: "保持人物身份与服装完全一致，将表情调整为锐利坚定的战斗神情，微微皱眉气场更强",
    },
    {
      label: "微调服装配色",
      instruction: "保持人物面容和发型不变，将服装主色调微调为黑金配色并增加精致衣领与金属扣细节",
    },
    {
      label: "优化手部与线稿",
      instruction: "保持原图构图、人物和配色不变，精细修复手部五指自然比例，让 2D 轮廓线稿更锐利干净",
    },
    {
      label: "加二次元逆光",
      instruction: "保持人物设计与动作不变，为发丝和衣角增加柔和的动漫边缘轮廓光，画面层次更通透",
    },
  ],
  scene: [
    {
      label: "切换黄昏夕阳",
      instruction: "保持建筑构图不变，将整体光线与天空改成温暖绚丽的金色夕阳晚霞氛围",
    },
    {
      label: "切换雨夜霓虹",
      instruction: "保持场景结构不变，改成细雨飘落的夜晚并加入湿润地面反光与柔和霓虹灯效",
    },
    {
      label: "加入飘落花瓣",
      instruction: "保持原场景不变，在前景与空中点缀随风轻舞的樱花花瓣与柔和光斑",
    },
    {
      label: "增强电影景深",
      instruction: "保持原场景内容不变，强化远近景空气透视和丁达尔体积光束，提升 2D 动画电影质感",
    },
  ],
  prop: [
    {
      label: "增强发光符文",
      instruction: "保持道具造型不变，强化表面精细刻纹与柔和青蓝色能量光效",
    },
    {
      label: "改黑金配色",
      instruction: "保持道具轮廓结构不变，将主材质调整为高级哑光黑与鎏金镶边配色",
    },
    {
      label: "锐化 2D 线稿",
      instruction: "保持道具设计与配色不变，让 2D 手绘轮廓线与高光反光更利落清晰",
    },
  ],
  keyframe: [
    {
      label: "改震惊表情+汗滴",
      instruction: "保持同一角色、服装与背景不变，把人物表情改成震惊张口，并加上经典动漫额头汗滴",
    },
    {
      label: "改坚毅微笑",
      instruction: "保持同一角色、服装与背景不变，将人物神情调整为温柔而坚定的微笑并望向镜头",
    },
    {
      label: "加动态光效花瓣",
      instruction: "保持人物与背景构图不变，画面四周增加动漫速度线、飘落花瓣与戏剧化轮廓逆光",
    },
    {
      label: "修复手部与五官",
      instruction: "严格锁定原图画风和构图，精细修正手部五指结构并让人物五官和眼神更加精致对称",
    },
  ],
  endframe: [
    {
      label: "挥剑收势动作",
      instruction: "保持同一角色、服装与背景完全一致，将姿势调整为挥剑完成后的帅气收势动作，衣摆与花瓣随风飞扬",
    },
    {
      label: "转身回眸定格",
      instruction: "保持同一角色与场景不变，将人物改为微微侧身回眸望向镜头，发丝随风轻扬的尾帧画面",
    },
    {
      label: "镜头拉近特写",
      instruction: "保持同一角色与场景光影不变，构图自然推进至人物情绪饱满的中近景特写",
    },
  ],
};

function pickRandom<T>(arr: readonly T[]): T {
  return arr[Math.floor(Math.random() * arr.length)];
}

export function mixColabOneAnimeChips(options: {
  category: "character" | "scene" | "prop";
  archetype?: ColabOneAnimeArchetypeId;
  count?: number;
  exclude?: string[];
}): ColabOneAnimeMixedChip[] {
  const count = Math.max(1, Math.min(8, options.count ?? 6));
  const excludeSet = new Set((options.exclude || []).map((s) => s.trim()));

  if (options.category === "scene" || options.category === "prop") {
    const src = options.category === "scene" ? ANIME_SCENE_POOLS : ANIME_PROP_POOLS;
    const fresh = src.filter((item) => !excludeSet.has(item.text));
    const pool = fresh.length >= count ? [...fresh] : [...src];
    for (let i = pool.length - 1; i > 0; i -= 1) {
      const j = Math.floor(Math.random() * (i + 1));
      [pool[i], pool[j]] = [pool[j], pool[i]];
    }
    return pool.slice(0, count);
  }

  const arch = options.archetype || "all";
  const pools =
    arch === "all"
      ? ANIME_CHARACTER_POOLS
      : ANIME_CHARACTER_POOLS.filter((p) => p.archetype === arch);
  const activePools = pools.length > 0 ? pools : ANIME_CHARACTER_POOLS;

  const out: ColabOneAnimeMixedChip[] = [];
  const localSeen = new Set<string>(excludeSet);
  let attempts = 0;

  while (out.length < count && attempts < count * 12) {
    attempts += 1;
    const pool = activePools[(out.length + attempts) % activePools.length];
    const name = pickRandom(pool.names);
    const hair = pickRandom(pool.hairs);
    const eye = pickRandom(pool.eyes);
    const outfit = pickRandom(pool.outfits);
    const acc = pickRandom(pool.accessories);
    const text = `${hair}、${eye}，身着${outfit}，${acc}`;
    if (localSeen.has(text)) continue;
    localSeen.add(text);
    out.push({
      text,
      suggestedName: `${name}（${pool.styleTag}）`,
      archetype: pool.archetype,
      styleTag: pool.styleTag,
    });
  }

  return out;
}
