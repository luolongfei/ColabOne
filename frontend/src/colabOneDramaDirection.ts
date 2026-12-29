import {
  colabOneDramaCast,
  colabOneDramaBeatSetup,
  colabOneDramaRefs,
  colabOneDramaSetupFields,
  type ColabOneDramaPlan,
  type ColabOneDramaRole,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import { colabOneDramaViewHint } from "./colabOneDramaViews";
import { colabOneDramaBoardUsage } from "./colabOneDramaBoards";
import { colabOneDramaIsDialogue } from "./colabOneDramaSpeech";
import {
  colabOneDramaAction,
  colabOneDramaActionIssues,
} from "./colabOneDramaAction";

// Keep aliases aligned with the H3 payload across a whole episode. Filter for
// a particular shot only after the aliases have been assigned.
export function colabOneDramaCastInfo(roles: ColabOneDramaRole[]) {
  return roles.map(({ id, name, intro, personality }, index) => ({
    id,
    name,
    intro,
    personality,
    alias: "performer " + (index + 1),
  }));
}

// This is a text-only request. Photos and their original filenames never go to
// the writing provider. Frame inference passes explicit endpoints separately.
export function colabOneDramaDirectionInput(
  plan: ColabOneDramaPlan,
  shot: ColabOneDramaShot,
) {
  const index = plan.shots.findIndex((s) => s.id === shot.id);
  const previous = index > 0 ? plan.shots[index - 1] : undefined;
  const next = index >= 0 ? plan.shots[index + 1] : undefined;
  const roles = colabOneDramaCastInfo(plan.roles);
  const visible = new Set(shot.excludeCast ? [] : colabOneDramaCast(shot));
  const adjacentProps = (other?: ColabOneDramaShot) => {
    if (
      !other ||
      other.kind === "card" ||
      other.excludeCast ||
      !shot.scene.trim() ||
      other.scene.trim() !== shot.scene.trim() ||
      !colabOneDramaCast(other).some((id) => visible.has(id))
    )
      return;
    return (
      other.setup?.propContinuity?.trim() ||
      other.setup?.props?.trim() ||
      undefined
    );
  };
  // Only infer from current edits. The previous translation can be stale.
  const setup = shot.setup && {
    ...shot.setup,
    blockingBeat: undefined,
    initiator: undefined,
    recipient: undefined,
    retakeIssues: colabOneDramaActionIssues(shot).join("、"),
    ...colabOneDramaBeatSetup(shot, plan.roles),
  };
  const action = colabOneDramaAction({ ...shot, setup }, null);
  const references: { purpose: string; alias?: string; view?: string }[] = [];
  if (shot.firstFrame || shot.continueFrom) references.push({ purpose: "first frame" });
  if (shot.lastFrame) references.push({ purpose: "last frame" });
  if (shot.image || (plan.boards && colabOneDramaBoardUsage(shot) === "scene_image"))
    references.push({ purpose: "composition" });
  for (const { name, photo } of colabOneDramaRefs(shot, plan.roles, plan)) {
    const roleIndex = plan.roles.findIndex((r) => r.name === name);
    const label = plan.roles[roleIndex].photoLabels?.[photo];
    references.push({
      purpose: "identity",
      alias: roles[roleIndex].alias,
      view: colabOneDramaViewHint(label) || undefined,
    });
  }
  return {
    kind: shot.kind,
    format: plan.format,
    style: plan.style,
    seconds: shot.seconds,
    scene: shot.scene,
    description: shot.desc,
    continuity: shot.continuity,
    sound: shot.sound,
    camera: shot.camera,
    framing: shot.frame,
    action_hint:
      action.urgent ||
      action.handheld ||
      (shot.setup?.pace && shot.setup.pace !== "自动")
        ? action
        : undefined,
    setup:
      setup &&
      Object.fromEntries(
        Object.entries(setup).filter(
          ([key, value]) =>
            Object.hasOwn(colabOneDramaSetupFields, key) && value?.trim(),
        ),
      ),
    ...(shot.continueFrom && { continue_previous: true }),
    previous: previous?.desc,
    previous_scene: previous?.scene,
    previous_continuity: previous?.continuity,
    previous_props: adjacentProps(previous),
    next: next?.desc,
    next_scene: next?.scene,
    next_continuity: next?.continuity,
    next_props: adjacentProps(next),
    references: references.map((ref, i) => ({ number: i + 1, ...ref })),
    cast: roles.filter((r) => visible.has(r.id)),
    dialogue: shot.lines.map((line) => {
      const speaker = roles.find((r) => r.id === line.who);
      return {
        ...(!colabOneDramaIsDialogue(line) && { delivery: line.delivery }),
        speaker: line.delivery === "narration" ? "Narrator" : speaker?.name,
        alias: speaker?.alias,
        offscreen_profile:
          shot.excludeCast || line.delivery === "inner"
            ? speaker?.personality
            : undefined,
        text: line.text,
        mood: line.mood,
      };
    }),
    offscreen: !!shot.excludeCast,
  };
}
