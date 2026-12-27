import type {
  ColabOneDramaShot,
  ColabOneDramaRole,
} from "./colabOneShortDrama";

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

// Prefer evidence for this shot. Stable ties preserve the wardrobe's curated order.
// Keep unlabelled projects and the director's own priority image intact.
export function colabOneDramaAutoViews(
  s: ColabOneDramaShot,
  r: ColabOneDramaRole,
) {
  const first = r.photos.includes(s.priority[r.id])
    ? s.priority[r.id]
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
  const talking = s.lines.some((l) => l.who === r.id && l.text.trim());
  const moods = [
    s.desc,
    ...s.lines.filter((l) => l.who === r.id).map((l) => l.mood),
  ].join(" ");
  function rank(k: string) {
    if (k === first) return 1000;
    const label = r.photoLabels?.[k] || "";
    if (!label) return 0;
    if (/头部.*正面/.test(label)) return 200;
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
