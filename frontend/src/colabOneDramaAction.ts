import type {
  ColabOneDramaRole,
  ColabOneDramaShot,
} from "./colabOneShortDrama";
import { colabOneDramaBeatNotes } from "./colabOneDramaBeats";
import { colabOneDramaCraft } from "./colabOneDramaCraft";
import {
  colabOneDramaCast,
  colabOneDramaIsDialogue,
  colabOneDramaVoiceOnly,
} from "./colabOneDramaSpeech";

export const colabOneDramaPaces = ["自动", "迅速", "自然", "舒缓"] as const;
export const colabOneDramaLineCues = ["自动", "起幅即说", "动作后说"] as const;
export const colabOneDramaFixOptions = [
  "动作太慢",
  "道具穿帮",
  "走位不对",
  "对白不准",
  "人物走样",
] as const;

export function colabOneDramaActionIssues(s: ColabOneDramaShot): string[] {
  const selected = s.setup?.retakeIssues?.split("、") ?? [];
  return colabOneDramaFixOptions.filter((issue) => selected.includes(issue));
}

// Keep the editor's free-form review memo private, even after repeated takes.
export function colabOneDramaActionFix(
  s: ColabOneDramaShot,
  issues: readonly string[],
) {
  if (s.kind === "card" || s.locked) return;
  const known = colabOneDramaFixOptions.filter((issue) =>
    issues.includes(issue),
  );
  if (!known.length) return;
  const selected = new Set([...colabOneDramaActionIssues(s), ...known]);
  s.setup = {
    ...s.setup,
    pace: known.includes("动作太慢") ? "迅速" : s.setup?.pace || "自动",
    retakeIssues: colabOneDramaFixOptions
      .filter((i) => selected.has(i))
      .join("、"),
  };
}

type Direction = ColabOneDramaShot["direction"] | null;
const urgentMove =
  /紧急避险|紧急避让|飞扑|扑倒|猛地|疾跑|飞奔|急刹|急停|还击|下意识(?:闪|蹲|扑)|(?:迅速|立刻|猛然|突然|赶紧|立即|飞快|慌忙|急忙).{0,8}(?:按低|闪|蹲|扑|躲|跑|冲|避|转身|退后|挡|拉|护|推|跳|抢|低头)|\b(?:instantly|immediately|quickly|abruptly|suddenly)\s+(?:duck|run|jump|drop|spring|dive|pull|rush|push|crouch|lunge)\w*/i;
const duck =
  /(?<!不要|不许|别|不能|禁止|不用)(?:卧倒|趴下|扑向掩体|猛然蹲下|紧急下蹲|迅速蹲下|压低身子躲)|\b(?:hit the deck|dive[s]? for cover|duck[s]? for cover|drop[s]? prone)\b/i;
const warning =
  /(?:^|[，,！!。.\s])(?:快|赶快|赶紧|马上|立刻|都)?(趴下|蹲下|低头|卧倒|躲起来|躲开|快跑|闪开|让开|跑|跳车|住手|停下|duck|get down|run|take cover|watch out)(?=[！!。.，,\s]|$)/i;
const heldChinese =
  /手持|持枪|拔枪|举枪|握枪|端枪|开枪|还击|持刀|持剑|持伞|举伞|(?:左手|右手|双手|手里|手中|手上).{0,6}(?:持|提|有|捏|拿|握|抓|端|捧|举|托|夹|拎|攥)|(?:拿|提着|握着|握住|握紧|掏出|举起|举着|抬起|接过|递出|递来|拔出|亮出|捧着|捏着|攥着|端着|托着|拎着|手里的|手中的).{0,8}(?:枪|刀|剑|包|伞|花|玫瑰|钱|信|笔|本|书|绳|纸|灯|机|杯|棒|瓶|钥匙|戒指|卡|照片|道具|手表|工具)/;
const heldEnglish =
  /\b(?:holds?|holding|carries|carrying|grips?|gripping|brandishes?|wields?)\s+(?:a|an|the|his|her|their)\s+(?!gaze|breath|pose|frame|shot|focus|position|mark|look|line|hand|arm|shoulder|eyes)\w+|\bin (?:his|her|their) (?:right|left) hand\b|\b(?:pistol|handgun|rifle|revolver|firearm|sidearm)\b/i;

function stagedAction(text: string) {
  return text
    .replace(/“[^”]*”|「[^」]*」|"[^"]*"/g, "")
    .replace(/手持(?:镜头|拍摄|摄影|机位|运镜|跟拍)/g, "")
    .replace(
      /(?:并未|并没|没有|不再|不许|不准|禁止|不要|别|拒绝)(?:立即|马上|立刻)?(?:举枪还击|举枪|开枪|持枪|拔枪|还击|趴下|卧倒|扑倒)/g,
      "",
    );
}

function slowPerformance(text: string) {
  // Camera motion and performance speed are independent. An existing English
  // direction can also explicitly *exclude* slow motion.
  const action = text.replace(
    /(?:no|without|avoid)\s+(?:any\s+)?slow[- ]motion|(?:不要|不用|避免|禁止)慢动作/gi,
    "",
  );
  return action
    .split(/[。，,;.!]/)
    .some(
      (part) =>
        !/镜头|机位|摄影机|推轨|\bcamera\b/i.test(part) &&
        /慢动作|(?:慢慢|缓缓|慢速).{0,8}(?:低头|躺|压低|蹲|趴|卧倒|扑|走|跑|抬|转身|起身|拉|推)|\bslow[- ]motion\b|\bslowly (?:ducks?|drops?|crouches?|lies?)\b/i.test(
          part,
        ),
    );
}

export function colabOneDramaAction(
  s: ColabOneDramaShot,
  technical: Direction = s.direction,
) {
  const visible =
    s.kind !== "card" &&
    s.kind !== "cutaway" &&
    !s.excludeCast &&
    !colabOneDramaVoiceOnly(s);
  // Scene continuity can mention other performers and other takes. Only the
  // current action and prop settings provide evidence of a held object.
  const body = stagedAction(
    [s.desc, s.setup?.blocking, s.setup?.blockingBeat, technical?.action].join(
      "。",
    ),
  );
  const commands = s.lines
    .filter(colabOneDramaIsDialogue)
    .flatMap((l) => l.text.trim().match(warning)?.slice(1) ?? []);
  const drop =
    visible &&
    (duck.test(body) ||
      commands.some((c) =>
        /趴下|蹲下|卧倒|低头|duck|get down|take cover/i.test(c),
      ));
  const urgent =
    visible && (!!commands.length || drop || urgentMove.test(body));
  const items = [body, s.setup?.props].join(" ");
  const handheld =
    visible &&
    (colabOneDramaActionIssues(s).includes("道具穿帮") ||
      !!s.setup?.propContinuity?.trim() ||
      /道具交接|拔出道具|放下道具|对切交火/.test(s.setup?.blockingBeat || "") ||
      heldChinese.test(items) ||
      heldEnglish.test(items));
  const manual = colabOneDramaPaces.find((p) => p === s.setup?.pace);
  const pace: Exclude<(typeof colabOneDramaPaces)[number], "自动"> =
    manual && manual !== "自动"
      ? manual
      : urgent && !slowPerformance(body)
        ? "迅速"
        : "自然";
  return { pace, urgent, handheld, drop };
}

// Empty line editors are not spoken or sent to H3. A warning later in a
// conversation must never bring forward the first speaker's entrance.
export function colabOneDramaLineCue(
  s: ColabOneDramaShot,
  technical: Direction = s.direction,
): "start" | "after" | undefined {
  const line = s.lines.find((l) => l.text.trim());
  const first = line?.text.trim();
  if (!first || s.kind === "card") return;
  if (s.setup?.lineCue === "起幅即说") return "start";
  if (s.setup?.lineCue === "动作后说") return "after";
  if (!s.setup?.pace && s.setup?.lineCue !== "自动") return;
  if (
    !line ||
    !colabOneDramaIsDialogue(line) ||
    s.excludeCast ||
    s.kind === "cutaway"
  )
    return;
  const call = warning.exec(first);
  if (!call) return;
  // Allow a short vocative before the command, e.g. 阿夏，趴下！
  const lead = first.slice(0, call.index).trim();
  if (
    lead &&
    (!/^[，,！!]/.test(call[0]) ||
      !/^(?:[\u3400-\u9fff]{1,5}|[a-z]{1,16})$/i.test(lead) ||
      /说|如果|记得|不要|不能/.test(lead))
  )
    return;
  if (!/^[！!。，,.]|^$/.test(first.slice(call.index + call[0].length).trim()))
    return;
  if (colabOneDramaAction(s, technical).pace === "迅速") return "start";
}

// Keep the H3 direction printable ASCII. The writing provider receives full
// prose for complex transfers. Offline, only attach unambiguous prop cues.
const propNames: [RegExp, string][] = [
  [/手枪|配枪|短枪|\bpistol\b|\bhandgun\b/i, "pistol"],
  [/步枪|\brifle\b/i, "rifle"],
  [/枪(?!声|响|战|击|口)|\bgun\b|\bsidearm\b/i, "gun"],
  [/钥匙|鑰匙|\bkeys?\b/i, "key"],
  [/手机|手機|\bphone\b/i, "phone"],
  [/相机|相機|\bcamera\b/i, "camera"],
  [/玫瑰|\brose\b/i, "rose"],
  [/花束|捧花|\bbouquet\b/i, "bouquet"],
  [/钱包|錢包|\bwallet\b/i, "wallet"],
  [/纸钞|钞票|纸币|\bbanknotes?\b/i, "banknotes"],
  [/伞|傘|\bumbrella\b/i, "umbrella"],
  [/警徽|\bbadge\b/i, "badge"],
  [/戒指|指环|\bring\b/i, "ring"],
  [/信封|\benvelope\b/i, "envelope"],
  [/奖杯|\btrophy\b/i, "trophy"],
  [/水杯|茶杯|酒杯|杯子|\bcup\b/i, "cup"],
  [/匕首|小刀|短刀|\bknife\b/i, "knife"],
  [/宝剑|长剑|\bsword\b/i, "sword"],
  [/行李箱|皮箱|\bsuitcase\b/i, "suitcase"],
  [/手提包|挎包|背包|\bbag\b/i, "bag"],
  [/照片|相片|\bphoto\b/i, "photo"],
];
const colors: Record<string, string> = {
  红: "red",
  黑: "black",
  白: "white",
  金: "gold",
  蓝: "blue",
  绿: "green",
  银: "silver",
};
function propCue(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  technical: Direction,
) {
  const note = s.setup?.propContinuity?.trim() || "";
  if (
    note &&
    /^[a-z0-9 .,'()/-]+$/i.test(note) &&
    !/\bperformer\s*\d/i.test(note)
  )
    return note.slice(0, 180);
  const source = stagedAction(note || [s.setup?.props, s.desc].join("。"));
  const actorIDs = new Set(colabOneDramaCast(s));
  const parts = new Set<string>();
  for (const part of source.split(/[。；;，,！!\n]/)) {
    const found = propNames.find(([match]) => match.test(part));
    // Contact between two hands is not a prop. Leave changes of grip,
    // containers and their contents to the shot's timed direction.
    if (
      !found ||
      /松开|放下|收回|收进|换手|递给|交给|并未|没有|不再|不要/.test(part)
    )
      continue;
    const hands = new Set(part.match(/右手|左手|双手/g));
    const rest = part.replace(found[0], "");
    if (hands.size > 1 || propNames.some(([match]) => match.test(rest)))
      continue;
    const hand = hands.has("右手")
      ? "right hand"
      : hands.has("左手")
        ? "left hand"
        : hands.has("双手")
          ? "both hands"
          : "";
    if (!hand && !note && !heldChinese.test(part)) continue;
    const owners = roles.filter((r) => r.name && part.includes(r.name));
    if (owners.length > 1 || (owners.length && !actorIDs.has(owners[0].id)))
      continue;
    const actor =
      technical && owners.length && !s.excludeCast && s.kind !== "cutaway"
        ? "performer " + (roles.indexOf(owners[0]) + 1)
        : "";
    const color = part
      .slice(0, part.search(found[0]))
      .match(/([红黑白金蓝绿银])色?的?$/)?.[1];
    const object = found[1];
    const item = color ? colors[color] + " " + object : object;
    parts.add([actor, item, hand].filter(Boolean).join(", "));
    if (parts.size === 2) break;
  }
  return [...parts].join(". ");
}

export function colabOneDramaAutoCraft(
  s: ColabOneDramaShot,
  technical: Direction = s.direction,
) {
  if (s.kind === "card") return false;
  if (s.setup?.cameraGuide) return s.setup.cameraGuide === "自动";
  return !technical || !!s.setup?.pace;
}

export function colabOneDramaActionNotes(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  technical: Direction = s.direction,
  visualLength = (technical?.action || s.desc).length,
) {
  if (s.kind === "card") return "";
  const issues = colabOneDramaActionIssues(s);
  const voiceover = s.lines.some(
    (l) => !colabOneDramaIsDialogue(l) && l.text.trim(),
  );
  if (
    technical &&
    !voiceover &&
    !s.setup?.pace &&
    !s.setup?.propContinuity &&
    !s.setup?.blockingBeat &&
    !issues.length &&
    !colabOneDramaAutoCraft(s, technical)
  )
    return ""; // Existing approved takes retain their original cache keys.
  const { pace, drop, handheld } = colabOneDramaAction(s, technical);
  const notes: string[] = [];
  const actors =
    s.kind !== "cutaway" && !s.excludeCast && !colabOneDramaVoiceOnly(s);
  if (voiceover)
    notes.push(
      actors
        ? "Keep all lips still during voiceovers. Never add an on-screen speaker for a voiceover."
        : "Keep people out of frame throughout. No visible speech or lip movement.",
    );
  if (pace === "迅速") {
    notes.push(
      drop
        ? (s.setup?.lineCue === "动作后说" && s.lines.some((l) => l.text.trim())
            ? "On the danger cue"
            : "On the first warning syllable or danger cue") +
            ", those at risk drop low within 0.6 seconds. Stay low until the next cue. No slow motion."
        : "Move immediately on the cue. The first decisive beat lands within 0.7 seconds. Follow through in real time.",
    );
  } else if (pace === "舒缓") {
    notes.push(
      "Play measured, unhurried movements. Keep speech at its original rhythm.",
    );
  } else if (s.setup?.pace === "自然") {
    notes.push("Use natural real-time movement and realistic inertia.");
  }
  if (handheld || s.setup?.propContinuity || issues.includes("道具穿帮")) {
    const cue = propCue(s, roles, technical);
    notes.push(
      (cue ? "Match " + cue.replace(/\.$/, "") + ". " : "") +
        "Preserve prop size and color. Ignore incidental objects in costume photos." +
        (actors
          ? " Keep each object in the same hand through natural occlusion until a scripted change of grip, release or transfer."
          : ""),
    );
  }
  const beat = colabOneDramaBeatNotes(s, roles, !!technical);
  if (beat) notes.push(beat);
  else if (actors && issues.includes("走位不对"))
    notes.push(
      "Match start and end marks, eyelines and screen direction. For contact beats, the initiator acts first, the recipient reacts on contact. Keep offscreen causes offscreen. Extras never take over.",
    );
  if (s.lines.some((line) => line.text.trim()) && issues.includes("对白不准"))
    notes.push(
      "Speak each exact line once in order. Finish before the cut." +
        (actors && !voiceover ? " Only the speaker moves their lips." : ""),
    );
  if (actors && issues.includes("人物走样"))
    notes.push(
      "Keep each face, hair and wardrobe consistent through movement and occlusion.",
    );
  const constraints = notes.join(" ");
  const space = Math.min(540, 4000 - visualLength - constraints.length - 2);
  const camera =
    space > 0 && colabOneDramaAutoCraft(s, technical)
      ? colabOneDramaCraft(s, space)
      : "";
  return [constraints, camera].filter(Boolean).join(" ");
}
