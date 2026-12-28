import type {
  ColabOneDramaShot,
  ColabOneDramaRole,
} from "./colabOneShortDrama";
import {
  colabOneDramaCast,
  colabOneDramaVoiceOnly,
} from "./colabOneDramaSpeech";

// One continuous shot, not a request for the model to invent more cuts.
export const colabOneDramaBeats = [
  {
    name: "紧急避险",
    term: "同步动作",
    parts: ["危险信号出现", "喊话和闪避重叠", "保持掩护姿态"],
    a: "示警者",
    b: "避险者",
    match:
      /迅速蹲下|紧急下蹲|猛地趴下|扑向掩体|(?:枪响|枪声|爆炸).{0,25}(?:躲|趴|压低|蹲)/,
    cue: (a: string, b: string) =>
      `On ${a ? "the cue from " + a : "the danger cue"}, show ${b || "those at risk"} taking cover in one continuous move. Action overlaps the warning. Hold the protected position.`,
  },
  {
    name: "道具交接",
    term: "动作匹配",
    parts: ["交代原持有人", "接稳后再松手", "交代道具新归属"],
    a: "递出者",
    b: "接取者",
    match: /(?:递给|递出|交给|递过).{0,24}(?:接住|接稳|接过|接下)/,
    cue: (a: string, b: string) =>
      `${a || "The giver"} presents the single prop. ${b || "The recipient"} takes hold before the giver lets go. Keep the handoff visible. End with the recipient alone holding it.`,
  },
  {
    name: "撞击脱身",
    term: "接触与反应",
    parts: ["交代双方位置", "撞击后才失衡松手", "被困者脱身"],
    a: "撞击来源",
    b: "被撞者",
    match:
      /(?:撞上|撞到|撞击|撞向).{0,35}(?:松手|松开|人质).{0,22}(?:脱身|逃脱|挣开|挣脱)/,
    cue: (a: string, b: string) =>
      `${a || "The incoming force"} strikes ${b ? b + ", the captor" : "the captor"}. The captor only loses balance and releases the captive on impact, never initiating it. Only then does the captive break free.`,
  },
  {
    name: "踢击解围",
    term: "全身双人镜头 · 动作连续性",
    parts: ["同框交代双方位置", "看清一脚踢中", "受击者松手退开，人质脱身"],
    a: "出脚者",
    b: "受击者",
    match:
      /(?:一脚踢中|踢退|踢开|踢倒).{0,30}(?:人质|松手|脱身|挣脱|救下|救出|解救)/,
    cue: (a: string, b: string) =>
      `Keep both bodies and feet in one clear side view. ${a || "The rescuer"} kicks ${b || "the captor"} once. Show contact before recoil. The captor alone reels back and lets go. The captive escapes. No cutaway or other rescuers.`,
  },
  {
    name: "接人保护",
    term: "双人调度",
    parts: ["交代来向", "接稳后顺势卸力", "身体挡在危险一侧"],
    a: "保护者",
    b: "被保护者",
    match: /(?:接住|一把拉过|揽住).{0,25}(?:挡住|挡在|护住|护在|掩护)/,
    cue: (a: string, b: string) =>
      `${a || "The rescuer"} catches ${b || "the person at risk"} on arrival, absorbs their momentum, then shields them with the rescuer's own body. Keep the danger on the same side.`,
  },
  {
    name: "视线反应",
    term: "视线匹配",
    parts: ["建立视线方向", "刺激出现后眼神先动", "停在反应上"],
    a: "信号来源",
    b: "反应者",
    match: /(?:闻声|听到|听见).{0,18}(?:抬眼|转头|看向|循声)/,
    cue: (a: string, b: string) =>
      `Only after the cue from ${a || "the established source"}, ${b || "the listener"} reacts, eyes first, then head. Match the eyeline. Hold on the reaction.`,
  },
  {
    name: "拔出道具",
    term: "动作连续性",
    parts: ["交代道具原位", "持物手完成取出", "道具留在画内"],
    a: "持物者",
    b: "",
    match: /(?:从.{1,10})(?:拔出|抽出|掏出)/,
    cue: (a: string) =>
      `${a || "The performer"} reaches for the prop at its established position and draws it in one continuous gesture. End with the prop clearly visible in that hand.`,
  },
  {
    name: "放下道具",
    term: "动作连续性",
    parts: ["手持道具入画", "接触平面再松手", "手撤回，道具留在原处"],
    a: "持物者",
    b: "",
    match:
      /(?:钥匙|杯|瓶|手机|枪|道具|信封|包|戒指|相机|伞|花|书|刀|剑|照片|酒杯|箱子).{0,6}(?:放在|放到|搁在|搁到).{0,5}(?:地上|地面|地砖|桌上|桌面|台面)/,
    cue: (a: string) =>
      `${a || "The holder"} lowers the prop until it touches the surface, then releases it and withdraws the empty hand. The prop stays there. Nobody takes it.`,
  },
  {
    name: "对切交火",
    term: "正反打 · 轴线匹配",
    parts: ["建立射向", "动作与声响同步", "保持原侧视线"],
    a: "本镜射击者",
    b: "",
    match: /举枪还击|开枪还击/,
    cue: (a: string) =>
      `One side of a shot/reverse-shot pair. ${a || "The shooter"} fires on cue. Sync the report and recoil. Hold screen direction and eyeline across the action axis. No cut within this shot.`,
  },
] as const;
export const colabOneDramaBeatSources = {
  画外人物: "someone offscreen",
  画外来物: "an object entering from offscreen",
  无名角色: "the extra",
  现场全员: "everyone in frame",
};
export function colabOneDramaBeatExtras(
  name: string,
  at: "initiator" | "recipient",
): string[] {
  const beat = colabOneDramaBeats.find((b) => b.name === name);
  if (!beat || (at === "recipient" && !beat.b)) return [];
  return Object.keys(colabOneDramaBeatSources).filter((k) => {
    if (k === "画外来物")
      return at === "initiator" && ["撞击脱身", "视线反应"].includes(name);
    if (k === "现场全员")
      return at === "recipient" && ["视线反应", "紧急避险"].includes(name);
    if (k === "画外人物")
      return (
        at === "initiator" &&
        ["视线反应", "紧急避险", "道具交接"].includes(name)
      );
    return true;
  });
}
export function colabOneDramaBeatFor(s: ColabOneDramaShot) {
  if (
    s.kind === "card" ||
    s.kind === "cutaway" ||
    s.excludeCast ||
    colabOneDramaVoiceOnly(s)
  )
    return;
  const chosen = s.setup?.blockingBeat;
  if (chosen) return colabOneDramaBeats.find((b) => b.name === chosen);
  if (
    s.direction &&
    !s.setup?.pace &&
    !s.setup?.propContinuity &&
    !s.setup?.retakeIssues
  )
    return;
  const prose = [s.desc, s.setup?.blocking]
    .join("。")
    .replace(/“[^”]*”|「[^」]*」|"[^"]*"/g, "");
  if (
    /没有|并未|不要|并不|不准|不许|不能|不再|别|假装|并非|未能|试图|并没/.test(
      prose,
    )
  )
    return;
  return colabOneDramaBeats.find((b) => b.match.test(prose));
}
export function colabOneDramaBeatCast(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
) {
  const ids = new Set(colabOneDramaCast(s));
  return roles.filter((r) => ids.has(r.id) && r.name.trim());
}
export function colabOneDramaBeatNotes(
  s: ColabOneDramaShot,
  roles: ColabOneDramaRole[],
  technical: boolean,
) {
  const beat = colabOneDramaBeatFor(s);
  if (!beat) return "";
  const cast = colabOneDramaBeatCast(s, roles);
  const label = (at: "initiator" | "recipient") => {
    const name = s.setup?.[at];
    if (!name || !s.setup?.blockingBeat) return "";
    if (colabOneDramaBeatExtras(beat.name, at).includes(name))
      return colabOneDramaBeatSources[
        name as keyof typeof colabOneDramaBeatSources
      ];
    const actors = cast.filter((r) => r.name === name);
    return technical && actors.length === 1
      ? "performer " + (1 + roles.indexOf(actors[0]))
      : "";
  };
  const a = label("initiator");
  const b = beat.b && label("recipient");
  if (
    beat.name === "紧急避险" &&
    s.setup?.lineCue === "动作后说" &&
    s.lines.some((l) => l.text.trim())
  )
    return `On the danger cue, show ${b || "those at risk"} taking cover in one move. Hold low before the first line.`;
  return beat
    .cue(a, a === b ? "" : b)
    .replace(/(^|\. )([a-z])/g, (m) => m.toUpperCase());
}
