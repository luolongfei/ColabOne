import type {
  ColabOneDramaLine,
  ColabOneDramaRole,
  ColabOneDramaShot,
} from "./colabOneShortDrama";

export const colabOneDramaLineTypes = {
  dialogue: "对白",
  narration: "旁白",
  inner: "角色内心独白",
} as const;
export type ColabOneDramaLineDelivery = keyof typeof colabOneDramaLineTypes;

export function colabOneDramaLineDelivery(
  value: unknown,
): ColabOneDramaLineDelivery {
  if (value === undefined || value === "dialogue") return "dialogue";
  if (value === "narration" || value === "inner") return value;
  throw new Error("台词类型无效，请选择对白、旁白或角色内心独白。");
}

export function colabOneDramaIsDialogue(l: ColabOneDramaLine) {
  return !l.delivery || l.delivery === "dialogue";
}

// The explicit cast can include a silent listener. Only ordinary dialogue
// adds its speaker to the shot automatically. excludeCast still hides both.
export function colabOneDramaCast(s: ColabOneDramaShot) {
  return [
    ...new Set([
      ...s.cast,
      ...s.lines.filter(colabOneDramaIsDialogue).map((l) => l.who),
    ]),
  ].filter(Boolean);
}

export function colabOneDramaParticipants(s: ColabOneDramaShot) {
  return [...new Set([...s.cast, ...s.lines.map((l) => l.who)])].filter(
    Boolean,
  );
}

export function colabOneDramaVoiceOnly(s: ColabOneDramaShot) {
  return (
    s.lines.some((l) => !colabOneDramaIsDialogue(l)) &&
    !colabOneDramaCast(s).length
  );
}

export function colabOneDramaSpeaker(
  line: ColabOneDramaLine,
  roles: ColabOneDramaRole[],
) {
  if (line.delivery === "narration") return "旁白";
  const name = roles.find((r) => r.id === line.who)?.name || "角色缺失";
  return line.delivery === "inner" ? name + "（内心独白）" : name;
}

export function colabOneDramaSetDelivery(
  shot: ColabOneDramaShot,
  line: ColabOneDramaLine,
  delivery: ColabOneDramaLineDelivery,
  who: string,
) {
  if (shot.locked || shot.kind === "card") return;
  if (delivery !== "narration" && !who) throw new Error("请先为台词选择角色。");
  if (delivery === "dialogue") {
    delete line.delivery;
    if (shot.kind === "cutaway" || shot.kind === "reaction") shot.kind = "shot";
  } else line.delivery = delivery;
  line.who = delivery === "narration" ? "" : who;
  line.keep = true;
  delete shot.music;
}
