import pronunciations from "./colabOneDramaReadings.json";
import type {
  ColabOneDramaLine,
  ColabOneDramaPlan,
  ColabOneDramaShot,
} from "./colabOneShortDrama";

export type ColabOneDramaReading = {
  index: number;
  char: string;
  pinyin: string;
};

const dictionary: Record<string, Record<string, string>> = pronunciations;
export const COLABONE_DRAMA_READING_LIMIT = 32;
export const COLABONE_DRAMA_READINGS_UPDATE =
  "本剧指定了多音字读音，请先热更新远端服务再拍摄。";

// Keep language detection identical for display and H3, including mixed scripts.
export function colabOneDramaLineLanguage(text: string) {
  if (/[ぁ-ヿ]/.test(text)) return "ja";
  if (/[a-z]/i.test(text) && !/[\u3400-\u9fff]/.test(text)) return "en";
  return "zh";
}

export function colabOneDramaReadingChoices(text: string) {
  if (colabOneDramaLineLanguage(text) !== "zh") return [];
  const letters = Array.from(text.trim());
  return letters.flatMap((char, index) => {
    if (!Object.hasOwn(dictionary, char)) return [];
    const before = letters.slice(Math.max(0, index - 3), index).join("");
    const after = letters.slice(index + 1, index + 4).join("");
    return [{ index, char, before, after, options: dictionary[char] }];
  });
}

// Validate portable files and local drafts at the transport boundary. Never
// reinterpret stale positions, pass untrusted free text, or silently drop a cue.
export function colabOneDramaReadings(
  text: string,
  value: unknown,
): ColabOneDramaReading[] | undefined {
  if (value === undefined) return;
  if (!Array.isArray(value) || value.length > COLABONE_DRAMA_READING_LIMIT)
    throw new Error("每句台词最多指定 32 处读音。");
  if (!value.length) return;
  if (colabOneDramaLineLanguage(text) !== "zh")
    throw new Error("只有中文台词可以指定多音字读音。");
  const letters = Array.from(text.trim());
  const used = new Set<number>();
  const result: ColabOneDramaReading[] = [];
  for (const raw of value) {
    if (
      !raw ||
      typeof raw !== "object" ||
      Array.isArray(raw) ||
      Object.keys(raw).length !== 3
    )
      throw new Error("多音字读音格式无效。");
    const { index, char, pinyin } = raw;
    if (
      !Number.isInteger(index) ||
      index < 0 ||
      index >= 1200 ||
      used.has(index) ||
      typeof char !== "string" ||
      letters[index] !== char
    )
      throw new Error("读音位置重复或与台词不符，请重新指定。");
    if (
      !Object.hasOwn(dictionary, char) ||
      typeof pinyin !== "string" ||
      !Object.hasOwn(dictionary[char], pinyin)
    )
      throw new Error("请选择支持的中文多音字读音。");
    used.add(index);
    result.push({ index, char, pinyin });
  }
  return result.sort((a, b) => a.index - b.index);
}

export function colabOneDramaSetReading(
  shot: ColabOneDramaShot,
  line: ColabOneDramaLine,
  index: number,
  pinyin: string,
  checkpoint: () => void,
) {
  if (shot.locked || shot.kind === "card" || !shot.lines.includes(line)) return;
  const current = line.readings ?? [];
  if ((current.find((entry) => entry.index === index)?.pinyin ?? "") === pinyin)
    return;
  const next = current.filter((entry) => entry.index !== index);
  if (pinyin)
    next.push({ index, char: Array.from(line.text.trim())[index], pinyin });
  const validated = colabOneDramaReadings(line.text, next);
  checkpoint();
  if (validated) line.readings = validated;
  else delete line.readings;
}

export function colabOneDramaEditLineText(
  shot: ColabOneDramaShot,
  line: ColabOneDramaLine,
  text: string,
) {
  if (shot.locked || shot.kind === "card" || line.text === text) return;
  line.text = text;
  line.keep = true;
  delete line.readings;
  delete shot.music;
}

export function colabOneDramaNeedsReadingsUpdate(
  plan: Pick<ColabOneDramaPlan, "shots">,
  capabilities?: readonly string[],
) {
  return (
    !capabilities?.includes("comfyui_short_drama_readings") &&
    plan.shots.some((shot) => shot.lines.some((line) => line.readings?.length))
  );
}
