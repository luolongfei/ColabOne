import type { ColabOneDirectorReport } from "./colabOneDramaDirectorRun";
import { colabOneDramaMotionBeat } from "./colabOneDramaMotion";
import {
  colabOneDramaCast,
  colabOneDramaVoiceOnly,
} from "./colabOneDramaSpeech";
import type { ColabOneDramaShot } from "./colabOneShortDrama";

// This selects what to inspect. Neither the motion plan nor a few stills can
// establish how many fingers were visible throughout an interaction.
function handFocus(
  shots: readonly ColabOneDramaShot[],
  index: number,
  report?: ColabOneDirectorReport,
) {
  const shot = shots[index];
  if (
    shot.kind === "card" ||
    shot.kind === "cutaway" ||
    shot.excludeCast ||
    colabOneDramaVoiceOnly(shot)
  )
    return;

  const beat = shot.motion?.enabled
    ? colabOneDramaMotionBeat(shot)?.name
    : shot.setup?.blockingBeat;
  if (beat === "道具交接") return "道具交接";
  if (beat === "接人保护" || beat === "拔出道具" || beat === "放下道具")
    return beat;

  // Skip speech, camera handling and negated actions. In particular, do
  // not treat a prop inventory or continuity notes as a visible gesture.
  const action = [
    shot.frame,
    shot.desc,
    shot.setup?.blocking,
    shot.direction?.action,
    shot.motion?.enabled && shot.stage?.use ? shot.stage.notes?.beat : "",
  ]
    .join("。")
    .replace(
      /“[^”]*”|「[^」]*」|"[^"]*"|手持(?:镜头|拍摄|摄影|机位|运镜|跟拍)|接过话(?:头|茬)|抽出时间|抓住(?:机会|时机|重点)|接过话题/g,
      "",
    )
    .split(/[，,。；;.!！\n]/)
    .filter(
      (clause) =>
        !/并未|没有|不再|禁止|不要|不许|尚未|不能|不做|未能|避免|拒绝|\b(?:no|never|without|not|avoid|doesn't|don't)\b/i.test(
          clause,
        ),
    )
    .join("。");
  if (
    /递[给到出过上来交]|递(?:礼盒|手帕|钞票|车票|信封|花束|包裹|钱)|交接|接过|转交|双手交换|\b(?:handoff|hands? over|passes? .{1,36} to)\b/i.test(
      action,
    )
  )
    return "道具交接";
  if (
    /(?:揽|抱|护)在[^。]{0,5}怀|牵着|相拥|怀[里中][^。]{0,6}(?:抬头|起身|退开)/.test(
      action,
    )
  )
    return "搀扶与拥抱";
  if (
    /手部|手掌|掌心|手心|手腕|手指|指尖|指节|手背|握在手中|手伸[进向出]|手持(?:话筒|麦克风|枪|刀|剑|伞|花|信|包|杯)/.test(
      action,
    ) ||
    /托腕|托掌|翻掌|扶臂|伸手|握手|牵手|松手|接住|扶住|抱住|抓住|握[住紧着]|攥[住紧着]|捏[住紧着]|捧[着起]|掏出|抽出|拔出|披[上到在至]/.test(
      action,
    ) ||
    /(?:松开|放开|抽回)[^。]{0,5}(?:手|臂|腕|花茎)|[收藏塞][回进][左右]?袖|从[左右]?袖[口中里]滑出/.test(
      action,
    ) ||
    /(?:左手|右手|双手|手里|手中|的手)[^。]{0,8}(?:护|托|提|握|捧|持|接|拉|移|捏|按|拎|拿|举)/.test(
      action,
    ) ||
    /(?:拿起|举起|捧起|放下|托起|轻触|拿着|拉开)[^。]{0,6}(?:花|海棠|枪|刀|包|票|信|伞|杯|门|书|盒|手机|衣)/.test(
      action,
    ) ||
    /\b(?:fingers?|fingertips?|palms?|wrists?|supported hands|grasps?|reaches? for|gripping)\b/i.test(
      action,
    )
  )
    return "手部接触";
  if (
    report &&
    report.verdict !== "pass" &&
    /手型|手形|手部|手指|手掌|掌心|交接|握持|抓握|穿手/.test(report.reason)
  )
    return "手部疑点";

  // A cut to the same pair between taking hold and letting go still has
  // contact to check. Do not infer it across insert shots, faces or scenes.
  const prev = shots[index - 1],
    next = shots[index + 1];
  if (
    prev &&
    next &&
    shot.scene &&
    shot.kind === "shot" &&
    !/特写|仅脸|只拍脸/.test(shot.frame) &&
    /揽住|扶住|抱住|牵着|握住|怀里|怀中|托掌|扶臂/.test(prev.desc) &&
    /松手|松开|退开|抽回|放开|挣脱/.test(next.desc)
  ) {
    const cast = colabOneDramaCast(shot);
    if (
      cast.length === 2 &&
      [prev, next].every(
        (s) =>
          s.kind === "shot" &&
          !s.excludeCast &&
          s.scene === shot.scene &&
          cast.every((id) => colabOneDramaCast(s).includes(id)),
      )
    )
      return "持续接触";
  }
}

export function colabOneDramaHandReviews(
  shots: readonly ColabOneDramaShot[],
  reports: readonly ColabOneDirectorReport[],
) {
  return shots.flatMap((shot, index) => {
    const report = reports.find((r) => r.index === index);
    const focus = handFocus(shots, index, report);
    if (!focus) return [];
    const status = report
      ? {
          uncertain: "AI 证据不足",
          retake: "AI 建议重拍",
          pass: "AI 未报异常",
        }[report.verdict]
      : "无 AI 审片记录";
    return [
      {
        index,
        focus,
        status,
        key: JSON.stringify([
          shot.id,
          shot.take,
          focus,
          report?.verdict,
          report?.reason,
        ]),
        retake: shot.review === "retake",
      },
    ];
  });
}
