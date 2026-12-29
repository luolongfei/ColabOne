import {
  colabOneDramaCast,
  colabOneDramaMinimumRefs,
  type ColabOneDramaPlan,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import type { WorkflowOutput } from "./types";

// A video filename or the "only video" fallback in playback is not proof.
// Reject conflicting fields, including ones inherited from a remixed cut.
export function colabOneDramaCleanSource(
  output:
    | Pick<
        WorkflowOutput,
        "id" | "kind" | "task_id" | "filename" | "run_config"
      >
    | undefined,
  task: string,
) {
  if (
    !output ||
    !task ||
    output.task_id !== task ||
    output.kind !== "video" ||
    output.filename.includes("_字幕版.")
  )
    return "";
  const rc = output.run_config;
  const roles = [rc?.artifact_role, rc?.params?.artifact_role].filter(
    (v) => v !== undefined,
  );
  const burned = [
    rc?.subtitle_burned_in,
    rc?.params?.subtitle_burned_in,
  ].filter((v) => v !== undefined);
  return roles.length &&
    roles.every((v) => v === "clean_master") &&
    burned.length &&
    burned.every((v) => v === false)
    ? output.id
    : "";
}

function visible(shot: ColabOneDramaShot) {
  return shot.excludeCast || shot.kind === "cutaway" || shot.kind === "card"
    ? []
    : [...colabOneDramaCast(shot)].sort();
}

export function colabOneDramaNeighborIssue(
  plan: ColabOneDramaPlan,
  index: number,
) {
  const left = plan.shots[index - 1];
  const shot = plan.shots[index];
  const right = plan.shots[index + 1];
  if (!left || !shot || !right) return "请选择前后都有实拍的中间镜。";
  if (shot.locked) return "本镜已锁定。";
  if (right.continueFrom)
    return "下镜依赖本镜尾帧。请先检查这组接拍，避免把本镜的错误带回尾帧。";
  if (shot.continueFrom && shot.continueFrom !== left.id)
    return "上镜已变化，请重新核对接拍来源。";
  if (shot.image) return "本镜有手工构图，请先核对并移除构图再指定首尾帧。";
  if (left.review === "retake" || right.review === "retake")
    return "邻镜还要重拍，请先确定前后两镜。";
  const trio = [left, shot, right];
  if (
    !shot.scene.trim() ||
    trio.some((s) => s.scene.trim() !== shot.scene.trim())
  )
    return "跨场景请保留各自的构图。";
  const angles = new Set(
    trio.map((s) => s.setup?.angle?.trim()).filter(Boolean),
  );
  if (angles.size > 1 || trio.some((s) => s.frame !== shot.frame))
    return "相邻三镜的机位或景别不一致，请另选首尾帧。";
  const cast = visible(shot);
  if (
    !cast.length ||
    trio.some((s) => JSON.stringify(visible(s)) !== JSON.stringify(cast)) ||
    cast.some((id) => !plan.roles.find((role) => role.id === id)?.photos.length)
  )
    return "需要相邻三镜的出镜演员一致且都有定妆照。";
  // Count both new frames even if an old anchor shares a portrait key.
  const candidate = {
    ...shot,
    firstFrame: "pending:first",
    lastFrame: "pending:last",
    continueFrom: undefined,
  };
  if (colabOneDramaMinimumRefs(candidate, plan.roles, plan) > 9)
    return "请给首尾帧留出两张参考图的名额。";
  return "";
}
