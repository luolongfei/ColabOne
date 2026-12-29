import type { ColabOneDramaShot } from "./colabOneShortDrama";
import {
  colabOneDramaCast,
  colabOneDramaIsDialogue,
} from "./colabOneDramaSpeech";

export const colabOneDramaCameraGroups = [
  "推拉与摇摄",
  "移摄与跟摄",
  "升降与特技",
  "视点与构图",
  "焦点与变焦",
] as const;
export interface ColabOneDramaCamera {
  name: string;
  english: string;
  group: (typeof colabOneDramaCameraGroups)[number];
  frame: string;
  intent: string;
  movement: string;
  needs?: "face" | "two" | "empty" | "silent";
}
function technique(
  name: string,
  group: ColabOneDramaCamera["group"],
  english: string,
  frame: string,
  intent: string,
  movement: string,
  needs?: ColabOneDramaCamera["needs"],
): ColabOneDramaCamera {
  return { name, english, group, frame, intent, movement, needs };
}

// Store ordinary shot directions, so existing projects, services and custom edits keep working.
export const colabOneDramaCameras = [
  technique(
    "固定镜头",
    "推拉与摇摄",
    "Locked Off",
    "中景",
    "机位与光轴保持不变",
    "固定机位，保持视轴、构图与焦距稳定，主体在画内调度。",
  ),
  technique(
    "推轨",
    "推拉与摇摄",
    "Dolly In",
    "中景",
    "机位沿光轴前移",
    "沿光轴向主体平稳推进，焦距不变，利用前后景视差强化纵深。",
  ),
  technique(
    "拉轨",
    "推拉与摇摄",
    "Dolly Out",
    "中景",
    "机位沿光轴后移",
    "沿光轴匀速向后移动摄影机，焦距不变，逐步带出周围环境。",
  ),
  technique(
    "左摇",
    "推拉与摇摄",
    "Pan Left",
    "全景",
    "原地绕垂直轴向左旋转",
    "机位固定，水平向左摇摄，起落幅平稳，不横移。",
  ),
  technique(
    "右摇",
    "推拉与摇摄",
    "Pan Right",
    "全景",
    "原地绕垂直轴向右旋转",
    "机位固定，水平向右摇摄，起落幅平稳，不横移。",
  ),
  technique(
    "上摇",
    "推拉与摇摄",
    "Tilt Up",
    "中景",
    "原地由下向上转动光轴",
    "机位固定，由下向上垂直摇摄，保持水平线稳定。",
  ),
  technique(
    "下摇",
    "推拉与摇摄",
    "Tilt Down",
    "中景",
    "原地由上向下转动光轴",
    "机位固定，由上向下垂直摇摄，保持水平线稳定。",
  ),
  technique(
    "甩镜头",
    "推拉与摇摄",
    "Whip Pan",
    "中景",
    "快速摇摄，落幅后停稳",
    "机位不动，快速横摇到第二个主体，摇动中保留运动模糊，落幅清晰。",
  ),
  technique(
    "左移",
    "移摄与跟摄",
    "Truck Left",
    "全景",
    "机位向左平移，保持光轴方向",
    "摄影机向左沿直线平移，维持光轴朝向，产生自然视差。",
  ),
  technique(
    "右移",
    "移摄与跟摄",
    "Truck Right",
    "全景",
    "机位向右平移，保持光轴方向",
    "摄影机向右沿直线平移，维持光轴朝向，产生自然视差。",
  ),
  technique(
    "前方跟拍",
    "移摄与跟摄",
    "Leading Shot",
    "中景",
    "在主体前方同步后退",
    "在运动主体前方等速后退，保持拍摄距离和主体景别。",
  ),
  technique(
    "后方跟拍",
    "移摄与跟摄",
    "Following Shot",
    "中景",
    "在主体后方同步前进",
    "在运动主体身后同速跟进，保持拍摄距离，避免越轴。",
  ),
  technique(
    "弧形移摄",
    "移摄与跟摄",
    "Arc Shot",
    "中景",
    "绕主体作等半径弧线运动",
    "保持与主体的距离，以主体为圆心绕行小段弧线，持续调整光轴指向主体。",
  ),
  technique(
    "升镜头",
    "升降与特技",
    "Pedestal Up",
    "全景",
    "垂直提升机位",
    "摄影机垂直上升，镜头朝向不变，保持画面水平。",
  ),
  technique(
    "降镜头",
    "升降与特技",
    "Pedestal Down",
    "全景",
    "垂直降低机位",
    "摄影机垂直下降，镜头朝向不变，保持画面水平。",
  ),
  technique(
    "摇臂升摄",
    "升降与特技",
    "Crane Up",
    "远景",
    "机位沿摇臂弧线升高",
    "摄影机沿摇臂弧线上升，同时下俯保持主体入画，最终展示环境全貌。",
  ),
  technique(
    "摇臂降摄",
    "升降与特技",
    "Crane Down",
    "全景",
    "从高位向主体降落",
    "高机位沿摇臂弧线下降并靠近主体，平缓收于主体高度。",
  ),
  technique(
    "变焦推近",
    "焦点与变焦",
    "Zoom In",
    "中景",
    "保持机位，增大焦距",
    "固定摄影机，光学变焦由短焦到长焦，主体在画面中放大，保持透视关系。",
  ),
  technique(
    "变焦拉远",
    "焦点与变焦",
    "Zoom Out",
    "全景",
    "保持机位，减小焦距",
    "固定摄影机，光学变焦由长焦到短焦，视场逐渐拓宽，保持透视关系。",
  ),
  technique(
    "主观镜头",
    "视点与构图",
    "POV Shot",
    "中景",
    "摄影机模拟角色的视点",
    "采用当前视点人物的眼睛高度与视线方向，观察其所见。视点人物面部不入画。",
  ),
  technique(
    "倾斜构图",
    "视点与构图",
    "Dutch Angle",
    "中景",
    "地平线呈倾斜角度",
    "绕光轴设置轻微的侧倾角，固定倾斜的地平线，不在镜内反复滚转。",
  ),
  technique(
    "物件主观镜头",
    "视点与构图",
    "Object POV",
    "近景",
    "从道具所在位置观察动作",
    "把机位固定在本场已有的关键物件边缘，从物件所在高度向外看。近处保留少量物件轮廓，动作自然靠近镜头，机位不动。",
  ),
  technique(
    "横移揭示镜头",
    "移摄与跟摄",
    "Reveal Shot",
    "中景",
    "利用前景遮挡与视差揭示主体",
    "从已有前景遮挡后向一侧平稳滑出，利用前后景视差逐步露出关键信息。看清后停住，不穿过物体。",
  ),
  technique(
    "移焦",
    "焦点与变焦",
    "Rack Focus",
    "近景",
    "焦平面由前景过渡到后景",
    "固定机位，先让前景细节清晰，再一次平稳把焦点移向后景主体。焦点到位后停住，不改变景别。",
  ),
  technique(
    "框式构图",
    "视点与构图",
    "Frame Within a Frame",
    "中远景",
    "以门窗或前景限定视域",
    "借已有门框、窗沿或前景边界限定视野。摄影机固定在观察者这一侧，保留遮挡和内外关系，只拍框内已有的主体。主观视点不带入观察者本人。",
  ),
  technique(
    "低机位仰拍",
    "视点与构图",
    "Low Angle",
    "近景",
    "低于视线，向上取景",
    "镜头接近地面，从低处微仰看向角色。人物靠近时仅小幅上摇保持眼睛入画，避免五官畸变。",
    "face",
  ),
  technique(
    "缓慢推轨",
    "推拉与摇摄",
    "Slow Dolly In",
    "中景至近景",
    "沿光轴缓慢接近人物",
    "从眼平中景沿视线轴线缓慢前移，背景自然产生视差。关键表情出现时停在近景，留住眼神和句尾。",
    "face",
  ),
  technique(
    "固定机位反应镜头",
    "视点与构图",
    "Reaction Shot",
    "近景",
    "保持构图，记录听者的反应",
    "将角色双眼放在上三分线，机位完全固定。让表演在画内完成，台词或动作结束后留出短暂停顿，不追着表情摇镜。",
    "face",
  ),
  technique(
    "过肩镜头",
    "视点与构图",
    "Over the Shoulder",
    "近景",
    "用近侧肩线交代对话关系",
    "在对话轴线同一侧，借近处人物一小段虚焦肩线框住对面角色。焦点稳留在听者眼睛上，保持双方视线方向。",
    "two",
  ),
  technique(
    "侧向移摄",
    "移摄与跟摄",
    "Lateral Dolly",
    "中近景",
    "沿视线方向移动机位",
    "保持眼平高度，沿角色视线方向缓慢横移一小段。先保留侧脸，再为视线方向让出空间，目光停下时收镜。",
    "face",
  ),
  technique(
    "滑动变焦",
    "焦点与变焦",
    "Dolly Zoom",
    "中近景",
    "后拉机位并变长焦，维持主体大小",
    "关键反应时机位缓缓后移，同步拉长焦距，使脸部大小与五官保持稳定，只有背景透视逐渐压缩。只做一次。",
    "face",
  ),
  technique(
    "负空间构图",
    "视点与构图",
    "Negative Space",
    "大远景",
    "广角远距离构图，突出环境比例",
    "远距离广角固定构图，主体落在画面一角，保留大面积环境和清楚的空间层次。让细小的动作在空旷中发生。",
  ),
  technique(
    "深焦摄影",
    "焦点与变焦",
    "Deep Focus",
    "全景",
    "前景与远景同时清晰",
    "广角镜头紧贴现场已有的小物件，置于画面一侧，远处环境铺开。采用深焦，让前景细节和远处动作同时清楚，固定观察。",
  ),
  technique(
    "高机位俯拍",
    "视点与构图",
    "High Angle",
    "全景",
    "向下取景交代人物调度",
    "高位向下俯拍，保留地面线条与空间边界。锁定方向，让主体移动交代彼此距离，不旋转地平线。",
  ),
  technique(
    "缓慢拉轨",
    "推拉与摇摄",
    "Slow Dolly Out",
    "近景至全景",
    "沿光轴缓慢后移，扩大视域",
    "先紧贴已有细节，再沿原轴线平稳后退，逐层交代周围空间。全貌出现才停住，不突然变焦。",
  ),
  technique(
    "肩扛跟拍",
    "移摄与跟摄",
    "Shoulder Tracking",
    "中近景",
    "从侧后方随人物同步移动",
    "从人物侧后方近距离跟随步伐，只有克制的呼吸感和轻微上下起伏。保持同侧，人物停下时平稳收住。",
    "face",
  ),
  technique(
    "物体固定机位",
    "移摄与跟摄",
    "Object Mounted Shot",
    "特写",
    "相机与运动物体保持相对静止",
    "机位与剧情中正在移动的物件同步，物件边缘在画面中位置稳定，周围环境产生清晰流动和视差。不穿模，不切镜。",
    "silent",
  ),
  technique(
    "平行跟拍",
    "移摄与跟摄",
    "Parallel Tracking",
    "全景",
    "与主体同向等速横移",
    "沿主体行进方向平行移动，保持主体大小和前进方向稳定，前景掠过，终点缓稳停住。",
  ),
  technique(
    "延时摄影",
    "升降与特技",
    "Time Lapse",
    "远景",
    "固定机位压缩时间",
    "固定远景，建筑和地平线始终不动。以连续加速的云影、光照或地面阴影呈现时间流逝，保持空景无人，不添加字卡。",
    "empty",
  ),
  technique(
    "固定机位入画",
    "视点与构图",
    "Static Frame Entry",
    "全景",
    "预留入画空间，人物进入既有构图",
    "机位固定，先留一小段环境，人物从景框边缘走入并在画内停住。镜头不提前转向，不新增其他人物。",
    "face",
  ),
];

const byName = new Map(colabOneDramaCameras.map((c) => [c.name, c]));

export function colabOneDramaCameraBlock(
  c: ColabOneDramaCamera,
  s: ColabOneDramaShot,
) {
  if (s.locked) return "请先解锁本镜";
  if (s.kind === "card") return "时间字幕不使用运镜";
  const actors =
    s.excludeCast || s.kind === "cutaway" ? 0 : colabOneDramaCast(s).length;
  const speech = s.lines.some(
    (l) => colabOneDramaIsDialogue(l) && l.text.trim(),
  );
  if (c.needs === "face" && !actors) return "需要有人物出镜";
  if (c.needs === "two" && actors < 2) return "需要两人同框";
  if (c.needs === "empty" && (actors || speech || s.kind === "reaction"))
    return "适合无对白的空镜";
  if (c.needs === "silent" && speech) return "适合无对白的细节镜头";
  if (c.name === "固定机位入画" && s.firstFrame) return "需要自由安排开场";
  if ((c.name === "滑动变焦" || c.name === "延时摄影") && s.seconds < 3)
    return "建议至少 3 秒";
  return "";
}
export function colabOneDramaCameraFor(s: ColabOneDramaShot) {
  return (
    byName.get(s.camera === "固定" ? "固定镜头" : s.camera) ??
    colabOneDramaCameras.find(
      (c) => s.camera === c.movement || s.camera === cameraDirection(c),
    )
  );
}
function cameraDirection(c: ColabOneDramaCamera) {
  return (
    c.movement +
    "遵从指定的首尾构图，镜内机位和运动以此处为准，不叠加其他运镜。"
  );
}
export function colabOneDramaUseCamera(
  s: ColabOneDramaShot,
  c: ColabOneDramaCamera,
  useFraming = false,
) {
  const issue = colabOneDramaCameraBlock(c, s);
  if (issue) throw new Error(issue);
  if (useFraming) s.frame = c.frame;
  s.camera = s.firstFrame || s.lastFrame ? cameraDirection(c) : c.movement;
}

// In the manual director palette a lens setting can coexist with a camera move.
const setupByName: Record<string, "composition" | "angle" | "focus"> = {
  倾斜构图: "composition",
  过肩镜头: "composition",
  负空间构图: "composition",
  框式构图: "composition",
  低机位仰拍: "angle",
  高机位俯拍: "angle",
  移焦: "focus",
  深焦摄影: "focus",
};
export function colabOneDramaCameraSelected(
  shot: ColabOneDramaShot,
  camera: ColabOneDramaCamera,
) {
  const field = setupByName[camera.name];
  return (
    colabOneDramaCameraFor(shot)?.name === camera.name ||
    !!(field && shot.setup?.[field] === camera.name)
  );
}
export function colabOneDramaDirectCamera(
  shot: ColabOneDramaShot,
  camera: ColabOneDramaCamera,
) {
  const issue = colabOneDramaCameraBlock(camera, shot);
  if (issue) throw new Error(issue);
  const field = setupByName[camera.name];
  if (!field) {
    colabOneDramaUseCamera(shot, camera);
    return;
  }
  const was = colabOneDramaCameraFor(shot);
  if (was && setupByName[was.name] === field) shot.camera = "固定镜头";
  shot.setup = { ...shot.setup, [field]: camera.name };
}

export function colabOneDramaCameraPlan(
  shots: ColabOneDramaShot[],
  directed?: unknown,
) {
  const proposals = Array.isArray(directed)
    ? directed.filter((x) => x && typeof x === "object")
    : [];
  let last = "";
  return shots.flatMap((s, i) => {
    if (s.locked || s.kind === "card") return [];
    const text = [s.title, s.scene, s.desc].join(" ");
    const options: string[] = [];
    if (typeof proposals[i]?.camera_name === "string")
      options.push(proposals[i].camera_name);
    if (s.firstFrame && s.lastFrame) {
      if (/后退|拉远|拉开|退开/.test(text + " " + s.camera))
        options.push("缓慢拉轨");
      options.push("缓慢推轨", "侧向移摄", "横移揭示镜头");
    }
    if (/昼夜|日落|云影|时光|时间流逝|入夜|天亮/.test(text))
      options.push("延时摄影");
    if (s.kind === "reaction" || /愣住|停顿|笑出|迟疑/.test(text))
      options.push("固定机位反应镜头", "缓慢推轨");
    if (/惊愕|震惊|难以置信/.test(text)) options.push("滑动变焦");
    if (/奔跑|追赶|匆匆|飞奔/.test(text)) options.push("肩扛跟拍", "平行跟拍");
    if (
      /门缝|窗缝|百叶[窗缝]|窥视|窥看|透过.{0,5}[窗帘]|through (?:the |a )?(?:slats|shutters|gap|crack)/i.test(
        text,
      )
    )
      options.push("框式构图", "移焦");
    else if (/窗外|隔着/.test(text)) options.push("框式构图", "横移揭示镜头");
    if (/打开|翻开|抽屉|盒子|箱子|袋口/.test(text))
      options.push("物件主观镜头", "深焦摄影");
    if (/线索|发现|钥匙|纸条/.test(text)) options.push("移焦", "深焦摄影");
    if (s.kind === "cutaway" || s.excludeCast)
      options.push("负空间构图", "深焦摄影", "高机位俯拍");
    if (s.lines.some(colabOneDramaIsDialogue))
      options.push(
        "过肩镜头",
        i === shots.length - 1 ? "固定机位反应镜头" : "缓慢推轨",
        "侧向移摄",
      );
    if (i === 0) options.push("负空间构图");
    if (i === shots.length - 1) options.push("缓慢拉轨");
    options.push("固定镜头", "推轨", "横移揭示镜头");
    const choices = options
      .map((name) => byName.get(name))
      .filter(
        (c): c is ColabOneDramaCamera => !!c && !colabOneDramaCameraBlock(c, s),
      );
    const camera =
      choices[0]?.name === proposals[i]?.camera_name
        ? choices[0]
        : choices.find((c) => c.name !== last) || choices[0];
    if (!camera) return [];
    last = camera.name;
    return [{ shot: s, camera, index: i }];
  });
}
