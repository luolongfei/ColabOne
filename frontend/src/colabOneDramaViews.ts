import type {
  ColabOneDramaShot,
  ColabOneDramaRole,
} from "./colabOneShortDrama";
import { colabOneDramaIsDialogue } from "./colabOneDramaSpeech";
import {
  colabOneDramaAction,
  colabOneDramaActionIssues,
} from "./colabOneDramaAction";

// Only describe recognized views. Never send local file paths or arbitrary filenames to H3.
export function colabOneDramaViewHint(label = "") {
  const angle = /左前/.test(label)
    ? "left three-quarter"
    : /右前/.test(label)
      ? "right three-quarter"
      : /左侧/.test(label)
        ? "left profile"
        : /右侧/.test(label)
          ? "right profile"
          : /后45/.test(label)
            ? "rear three-quarter"
            : /正背|背面/.test(label)
              ? "rear"
              : /仰视/.test(label)
                ? "low angle"
                : /俯视/.test(label)
                  ? "high angle"
                  : /正面/.test(label)
                    ? "frontal"
                    : "";
  const subject = /全身/.test(label)
    ? "full body and wardrobe"
    : /头部|肖像/.test(label)
      ? "portrait"
      : /表情/.test(label)
        ? "facial expression reference"
        : /服装|配件/.test(label)
          ? "wardrobe detail"
          : /五官/.test(label)
            ? "face detail"
            : /身体细节/.test(label)
              ? "body detail"
              : "";
  return [angle, subject].filter(Boolean).join(" ");
}

// These are label hints, not image recognition. An original pose may carry
// its own props, even if the label only says it is the selected portrait.
function originalPhotoRisk(label = "") {
  const text = label.replace(
    /(?:无|没有|未)(?:手持)?(?:道具|持物|遮挡)|(?:no|without)[-_ ]+props?|empty[-_ ]handed/gi,
    "",
  );
  return /原始定妆|选定肖像|全身造型|剧照|外景|场景照|生活照|手持|手拿|手捧|手握|持物|道具|遮挡|拿着|握着|holding|with[-_ ]+props?|on[-_ ]+location/i.test(
    text,
  );
}

export function colabOneDramaPhotoRisk(label = "") {
  return (
    originalPhotoRisk(label) ||
    /手扶|扶着|倚靠|倚着|车门|车旁|车内|剧组照|场景定妆|片场照|scene[-_ ]+still|car[-_ ]+door|leaning[-_ ]+(?:on|against)/i.test(
      label,
    )
  );
}

function standardView(label = "", original = false) {
  return (
    !(original ? originalPhotoRisk : colabOneDramaPhotoRisk)(label) &&
    !/五官|身体细节|配件|表情|局部/.test(label) &&
    ((!original && /证件照|头像|人像|肖像|portrait/i.test(label)) ||
      /头部|全身|半身|正面|侧面|侧脸|前45|侧90|转台|环绕|headshot|full[-_ ]body|frontal|profile|turntable/i.test(
        label,
      ))
  );
}

export function colabOneDramaPreferNeutral(shot: ColabOneDramaShot) {
  if (
    shot.setup?.propContinuity?.trim() ||
    colabOneDramaActionIssues(shot).some(
      (issue) => issue === "道具穿帮" || issue === "人物走样",
    )
  )
    return true;
  const { pace, urgent, handheld } = colabOneDramaAction(shot);
  return pace === "迅速" || urgent || handheld;
}

// Prefer evidence for this shot. Stable ties preserve the wardrobe's curated order.
function rankedViews(
  s: ColabOneDramaShot,
  r: ColabOneDramaRole,
  neutral: boolean,
) {
  const first = r.photos.includes(s.priority[r.id])
    ? s.priority[r.id]
    : neutral
      ? ""
      : r.photos[0];
  if (!r.photoLabels)
    return [first, ...r.photos.filter((k) => k !== first)].filter(Boolean);
  const main = r.photoLabels[first] || "";
  const personal = [s.setup?.blocking, s.desc]
    .filter(Boolean)
    .join(" ")
    .split(/[，。！？；、,;.!?]/)
    .filter((clause) => clause.includes(r.name))
    .join(" ");
  const context = [s.frame, s.setup?.angle, s.setup?.composition, personal]
    .filter(Boolean)
    .join(" ");
  const close = /特写|近景|close.up/i.test(s.frame);
  const wide = /全景|远景|全身|wide shot/i.test(s.frame);
  const side = /侧面|侧脸|侧身|侧影|侧拍|profile/i.test(context);
  const back =
    /背影|背面|背对|背身|from behind/i.test(context) ||
    personal.includes("越过" + r.name + "的肩") ||
    personal.includes("从" + r.name + "肩后");
  const dialogue = s.lines.filter(
    (l) => colabOneDramaIsDialogue(l) && l.who === r.id,
  );
  const talking = dialogue.some((l) => l.text.trim());
  const moods = [s.desc, ...dialogue.map((l) => l.mood)].join(" ");
  function rank(k: string) {
    if (k === first) return 1000;
    const label = r.photoLabels?.[k] || "";
    if (!label) return 0;
    if (/头部.*正面/.test(label)) return 200;
    if (neutral && /全身.*正面/.test(label) && !/全身/.test(main)) return 110;
    if (/选定肖像/.test(label)) return /头部.*正面/.test(main) ? 89 : 94;
    if (/全身造型/.test(label) && !/全身/.test(main))
      return wide ? 130 : close ? 67 : 96;
    const full = /全身/.test(label);
    const head = /头部/.test(label);
    if (head || full) {
      const base = full
        ? close
          ? 43
          : wide
            ? 78
            : 65
        : close
          ? 80
          : wide
            ? 66
            : 73;
      if (/背|后45/.test(label))
        return back &&
          !/背|后45/.test(main) &&
          /正背/.test(label) &&
          full === wide
          ? 135
          : -2;
      if (/侧90/.test(label))
        return base + (side && !/侧90/.test(main) ? 27 : -9);
      if (/仰视/.test(label))
        return /仰拍|低机位/.test(context) ? base + 25 : 8;
      if (/俯视/.test(label))
        return /俯拍|高机位/.test(context) ? base + 25 : 8;
      if (/正面|全身造型/.test(label)) return base + 11;
      return base + (/左前/.test(label) ? 4 : 2);
    }
    if (/表情/.test(label)) {
      if (/张口/.test(label) && talking) return close ? 84 : 63;
      if (
        (/皱眉/.test(label) && /皱眉|愤怒|生气/.test(moods)) ||
        (/惊讶/.test(label) && /惊讶|惊愕|惊恐/.test(moods)) ||
        (/浅笑/.test(label) && /微笑|浅笑/.test(moods))
      )
        return 85;
      return -3;
    }
    if (/服装|配件|身体细节|五官/.test(label)) return -5;
    return 0;
  }
  const ranked = r.photos
    .map((key) => ({ key, rank: rank(key) }))
    .sort((a, b) => b.rank - a.rank);
  return ranked.filter((v) => v.rank >= 0).map((v) => v.key);
}

function reserved(s: ColabOneDramaShot, key: string) {
  return key === s.firstFrame || key === s.lastFrame || key === s.image;
}

// The gallery uses this same ordering for explicit, single-click selection.
export function colabOneDramaNeutralViews(
  s: ColabOneDramaShot,
  r: ColabOneDramaRole,
) {
  return rankedViews(s, r, true).filter(
    (key) => !reserved(s, key) && standardView(r.photoLabels?.[key]),
  );
}

// Use face references for identity. Do not let a posed full-body still set
// the starting location, wardrobe props or a repeated opening action.
export function colabOneDramaPortraits(
  s: ColabOneDramaShot,
  r: ColabOneDramaRole,
) {
  return colabOneDramaNeutralViews(s, r)
    .filter((key) => {
      const label = r.photoLabels?.[key] || "";
      return (
        !/全身|背|后45|仰视|俯视|full[-_ ]body|rear|back/i.test(label) &&
        /头部|证件照|头像|人像|肖像|侧脸|headshot|portrait|profile/i.test(label)
      );
    })
    .slice(0, 3);
}

export function colabOneDramaAutoViews(
  s: ColabOneDramaShot,
  r: ColabOneDramaRole,
) {
  // Opening an already directed episode must not change a cached take.
  const legacy =
    !s.autoPortraits &&
    s.direction?.source &&
    !s.setup?.pace &&
    !s.setup?.propContinuity &&
    !s.setup?.retakeIssues;
  const action = colabOneDramaPreferNeutral(s);
  if (!r.photoLabels || legacy || (!s.autoPortraits && !action))
    return rankedViews(s, r, false);
  const priority = s.priority[r.id];
  const faces =
    s.autoPortraits &&
    (!action || s.motion?.enabled || s.continuity.trim() || s.firstFrame || s.continueFrom)
      ? colabOneDramaPortraits(s, r)
      : [];
  const neutral = faces.length
    ? faces
    : rankedViews(s, r, true).filter(
        (key) =>
          !reserved(s, key) &&
          standardView(r.photoLabels?.[key], !s.autoPortraits),
      );
  if (neutral.length) {
    if (
      r.photos.includes(priority) &&
      !reserved(s, priority) &&
      !neutral.includes(priority)
    )
      neutral.unshift(priority);
    return neutral;
  }

  // Sparse or custom galleries should never lose the only available likeness.
  const fallback = rankedViews(s, r, false).filter((k) => !reserved(s, k));
  const risk = s.autoPortraits ? colabOneDramaPhotoRisk : originalPhotoRisk;
  const ordinary = fallback.filter(
    (k) => k === priority || !risk(r.photoLabels?.[k]),
  );
  if (ordinary.length) return ordinary;
  const only =
    fallback[0] ??
    r.photos.find(
      (k) =>
        !reserved(s, k) && standardView(r.photoLabels?.[k], !s.autoPortraits),
    );
  return only ? [only] : [];
}
