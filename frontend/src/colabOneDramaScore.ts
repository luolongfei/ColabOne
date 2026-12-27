import { colabOneDramaMusicPlan } from "./colabOneDramaMusic";
import type {
  ColabOneDramaPass,
  ColabOneDramaPlan,
  ColabOneDramaVersion,
} from "./colabOneShortDrama";

// Scoring happens once on the assembled cut. Keep it entirely separate
// from H3 shot requests, including the dry audio used to guide a final.
export function colabOneDramaScore(
  plan: ColabOneDramaPlan,
  pass: ColabOneDramaPass,
  supported: boolean,
  remix = false,
) {
  const cut = pass === "draft" || pass === "final";
  if (remix && (!supported || !cut))
    throw new Error("当前实例无法单独混音，请先热更新远端服务。");
  if (!supported) return;
  const score =
    !cut || plan.scoreMode === "off"
      ? { mode: "off" as const }
      : colabOneDramaMusicPlan(plan);
  return remix ? { ...score, remix_only: true } : score;
}

// A legacy take has no soundtrack marker even when its project has since
// opted into music. Only compare mixes after checking the picture matches.
export function colabOneDramaMixMatches(
  plan: ColabOneDramaPlan,
  v: ColabOneDramaVersion,
) {
  if (plan.scoreMode === "off") return v.scoreMode !== "auto";
  if (v.scoreMode !== "auto") return false;
  const expected = colabOneDramaMusicPlan(plan).cues;
  const actual = v.scoreCues ?? colabOneDramaMusicPlan(v.plan).cues;
  return (
    expected.length === actual.length &&
    expected.every(
      (cue, i) =>
        cue.start === actual[i].start &&
        cue.mood === actual[i].mood &&
        cue.intensity === actual[i].intensity &&
        cue.brief === actual[i].brief,
    )
  );
}

export function colabOneDramaMixLabel(v: ColabOneDramaVersion) {
  return v.scoreMode === "auto" ? "已配乐" : "仅原声";
}
