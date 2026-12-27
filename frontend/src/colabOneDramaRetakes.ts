import {
  colabOneDramaSeed,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
  type ColabOneDramaVersion,
} from "./colabOneShortDrama";
import { colabOneDramaActionFix } from "./colabOneDramaAction";
import { colabOneDramaMarkedIssues } from "./colabOneDramaProduction";

// Playback and the shot log share the 24 fps edit grid. Seek to the center
// of a frame, so a decoder rounding a boundary never shows the preceding cut.
export function colabOneDramaReviewFrame(
  seconds: number,
  start: number,
  duration: number,
  offset = 0,
) {
  const total = Math.max(1, duration * 24);
  const relative = Math.floor((seconds - start) * 24 + 1e-6);
  const index = Math.max(0, Math.min(total - 1, relative + offset));
  return { index, total, time: start + (index + 0.5) / 24 };
}

export function colabOneDramaRetakePreview(s: ColabOneDramaShot) {
  const issues = colabOneDramaMarkedIssues(s);
  if (!issues.length || s.locked || s.kind === "card") return;
  const shot = { ...s };
  colabOneDramaActionFix(shot, issues);
  return shot;
}

export function colabOneDramaPendingTakes(shots: ColabOneDramaShot[]) {
  return shots.flatMap((sh, i) =>
    sh.review === "retake" && !sh.locked && sh.kind !== "card" ? [i] : [],
  );
}

// Apply only to a disposable snapshot. The live plan is updated after the
// queue acknowledges the job, so a failed upload never loses review notes.
export function colabOneDramaRetakePlan(
  plan: ColabOneDramaPlan,
  selection: "marked" | number,
) {
  const indices =
    selection === "marked"
      ? colabOneDramaPendingTakes(plan.shots)
      : [selection];
  if (!indices.length) throw new Error("没有可重拍的镜头。");
  for (const i of indices) {
    const sh = plan.shots[i];
    if (!sh || sh.locked || sh.kind === "card")
      throw new Error("请先选择未锁定的拍摄镜头。");
    const issues = colabOneDramaMarkedIssues(sh);
    if (issues.length) colabOneDramaActionFix(sh, issues);
    const seed = colabOneDramaSeed();
    sh.seed = seed === sh.seed ? (seed + 1) % 2147483647 : seed;
    sh.take++;
    delete sh.review;
  }
  return indices;
}

// A comparison is a read-only player change. Never replace the script, its
// selected take, or the director's new annotations with an earlier snapshot.
export function colabOneDramaPreviousTake(
  versions: ColabOneDramaVersion[],
  plan: ColabOneDramaPlan,
  index: number,
) {
  const current = plan.shots[index];
  if (!current || current.take < 2) return;
  return versions.find(
    (v) =>
      v.pass === "draft" &&
      v.plan.format === plan.format &&
      v.plan.shots.length === plan.shots.length &&
      v.plan.shots[index].take < current.take &&
      v.plan.shots.every(
        (sh, i) =>
          sh.id === plan.shots[i].id && sh.seconds === plan.shots[i].seconds,
      ),
  );
}
