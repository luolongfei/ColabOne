import {
  colabOneDramaRefs,
  type ColabOneDramaPlan,
  type ColabOneDramaRole,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaPhotoRisk,
  colabOneDramaPortraits,
} from "./colabOneDramaViews";

// Count the pictures that actually reach H3, including legacy and manual
// selections. Composition, first/last frames and library-only photos are
// intentionally outside this check.
export function colabOneDramaRepeatedStills(plan: ColabOneDramaPlan) {
  const uses = new Map<ColabOneDramaRole, Map<string, number[]>>();
  const refs = plan.shots.map((shot) =>
    shot.kind === "card" ? [] : colabOneDramaRefs(shot, plan.roles, plan),
  );
  for (const [index, group] of refs.entries()) {
    for (const { name, photo } of group) {
      const role = plan.roles.find(
        (r) => r.name === name && r.photos.includes(photo),
      );
      if (!role || !colabOneDramaPhotoRisk(role.photoLabels?.[photo])) continue;
      let pictures = uses.get(role);
      if (!pictures) uses.set(role, (pictures = new Map()));
      const indices = pictures.get(photo) ?? [];
      indices.push(index);
      pictures.set(photo, indices);
    }
  }
  return Array.from(uses).flatMap(([role, pictures]) =>
    Array.from(pictures)
      .filter(([, indices]) => indices.length > 1)
      .map(([photo, indices]) => {
        const manual = indices.filter((i) => {
          const shot = plan.shots[i];
          return (
            shot.views?.[role.id]?.includes(photo) ||
            shot.priority[role.id] === photo
          );
        });
        const changes = indices.flatMap((index) => {
          const shot = plan.shots[index];
          if (shot.locked || shot.review === "retain") return [];
          const slots = refs[index].filter(
            (ref) => ref.name === role.name,
          ).length;
          const views = replacement(shot, role, photo, slots);
          return views ? [{ index, views }] : [];
        });
        return { role, photo, indices, manual, changes };
      }),
  );
}

// Reuse only the same actor's slots. If the take already pins frontal and
// profile views, removing the repeated still is sufficient.
function replacement(
  shot: ColabOneDramaShot,
  role: ColabOneDramaRole,
  photo: string,
  slots: number,
) {
  const faces = colabOneDramaPortraits(shot, role);
  if (!faces.length) return;
  const chosen = shot.views?.[role.id];
  const pinned = shot.priority[role.id];
  if (chosen?.includes(photo)) {
    const keep = chosen.filter((key) => key !== photo);
    if (keep.some((key) => faces.includes(key))) return keep;
    return chosen.map((key) => (key === photo ? faces[0] : key));
  }
  if (
    pinned &&
    pinned !== photo &&
    role.photos.includes(pinned) &&
    ![shot.firstFrame, shot.lastFrame, shot.image].includes(pinned)
  )
    return [...new Set([pinned, ...faces])].slice(0, slots);
  return faces.slice(0, slots);
}

export function colabOneDramaUsePortraits(
  plan: ColabOneDramaPlan,
  issue: ReturnType<typeof colabOneDramaRepeatedStills>[number],
) {
  const { role, photo, changes } = issue;
  for (const { index, views } of changes) {
    const shot = plan.shots[index];
    if (shot.locked || shot.review === "retain") continue;
    shot.views = { ...shot.views, [role.id]: views };
    if (shot.priority[role.id] === photo) delete shot.priority[role.id];
  }
}
