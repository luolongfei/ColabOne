import { describe, expect, it, vi } from "vitest";
import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import ColabOneDramaLineText from "./ColabOneDramaLineText.vue";
import {
  colabOneDramaEditLineText,
  colabOneDramaLineLanguage,
  colabOneDramaNeedsReadingsUpdate,
  colabOneDramaReadingChoices,
  colabOneDramaReadings,
  colabOneDramaSetReading,
} from "./colabOneDramaReadings";
import {
  colabOneDramaDirection,
  colabOneDramaLines,
  colabOneDramaMatches,
  colabOneDramaParse,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaSnapshot,
  type ColabOneDramaPlan,
} from "./colabOneShortDrama";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import { colabOneDramaDirectionInput } from "./colabOneDramaDirection";
import { colabOneDramaRetakePlan } from "./colabOneDramaRetakes";
import {
  colabOneDramaSubtitlePlanSignature,
  colabOneEstimateDramaCues,
} from "./colabOneDramaSubtitles";

const xing = { index: 1, char: "行", pinyin: "xing2" };
const hang = { index: 1, char: "行", pinyin: "hang2" };
const photo = { portrait: "data:image/png;base64,AQ==" };
function episode() {
  const p = colabOneDramaProject();
  p.roles = [
    {
      id: "actor",
      name: "沈棠",
      intro: "",
      personality: "",
      photos: ["portrait"],
    },
  ];
  p.story =
    "沈棠翻开账本。\n旁白：横行的地痞。\n沈棠（内心独白）：银行？\n沈棠：行。";
  p.shots = colabOneDramaParse(p.story, p.roles);
  const shot = p.shots[0];
  shot.direction = colabOneDramaDirection(shot, p, {
    action: "Performer 1 reads.",
    ambience: "Quiet.",
    voices: ["Grave", "Curious", "Firm"],
  });
  return p;
}
function dialogue(p: ColabOneDramaPlan) {
  return colabOneDramaPayload(
    p,
    "draft",
    (v) => v,
    () => "",
  ).shots[0].dialogues;
}

describe("H3 Mandarin pronunciation", () => {
  it("shows contextual tone choices for individual occurrences, with no automatic edits", async () => {
    const shot = episode().shots[0];
    const line = shot.lines[0];
    const render = () =>
      renderToString(
        createSSRApp({
          render: () => h(ColabOneDramaLineText, { line, shot }),
        }),
      );
    line.text = "  𠮷在银行，横行。 ";
    const positions = colabOneDramaReadingChoices(line.text);
    expect(positions.map((p) => p.index)).toEqual([3, 6]);
    const html = await render();
    expect(html).toContain("第 4 字");
    // A closed Ant selector renders only its selection. The studio browser
    // test opens the popup and selects the second occurrence.
    expect(html).toContain("2 处可选");
    expect(positions[1]).toMatchObject({
      index: 6,
      char: "行",
      before: "行，横",
      after: "。",
    });
    expect(html).toContain("xíng · 横行");
    expect(html).toContain("háng · 银行");
    expect(line.readings).toBeUndefined();
    const checkpoint = vi.fn();
    colabOneDramaSetReading(shot, line, 6, "xing2", checkpoint);
    colabOneDramaSetReading(shot, line, 3, "hang2", checkpoint);
    expect(line.readings).toEqual([
      { ...hang, index: 3 },
      { ...xing, index: 6 },
    ]);
    shot.locked = true;
    const locked = await render();
    expect(locked).toContain("行 háng、行 xíng");
    expect(locked.match(/<button[^>]*disabled/g)).toHaveLength(3);
    expect(locked).toContain("ant-select-disabled");
    colabOneDramaSetReading(shot, line, 3, "", checkpoint);
    colabOneDramaEditLineText(shot, line, "行");
    expect(line.readings).toHaveLength(2);
    expect(checkpoint).toHaveBeenCalledTimes(2);
    shot.locked = false;
    for (const [text, language] of [
      ["行きます", "ja"],
      ["Go!", "en"],
      ["你好", "zh"],
    ]) {
      colabOneDramaEditLineText(shot, line, text);
      expect(colabOneDramaLineLanguage(text)).toBe(language);
      expect(await render()).not.toContain("多音字");
    }
  });

  it("invalidates the previous draft while preserving delivery, script, English direction and subtitle text", () => {
    const p = episode();
    const shot = p.shots[0];
    const before = colabOneDramaSnapshot(p);
    const original = dialogue(before);
    const cues = colabOneEstimateDramaCues(before);
    const checkpoint = vi.fn();
    const readings = [xing, hang, { ...xing, index: 0 }];
    shot.lines.forEach((line, i) =>
      colabOneDramaSetReading(
        shot,
        line,
        readings[i].index,
        readings[i].pinyin,
        checkpoint,
      ),
    );
    expect(dialogue(p)).toEqual(
      original.map((l, i) => ({ ...l, readings: [readings[i]] })),
    );
    expect(dialogue(p).map((line) => line.emotion_prompt)).toEqual([
      "Grave",
      "Curious",
      "Firm",
    ]);
    expect(colabOneDramaDirectionInput(p, shot)).toEqual(
      colabOneDramaDirectionInput(before, before.shots[0]),
    );
    expect(p.story).toEqual(before.story);
    expect(colabOneDramaMatches(before, p)).toBe(false);
    expect(colabOneDramaSubtitlePlanSignature(p)).toEqual(
      colabOneDramaSubtitlePlanSignature(before),
    );
    expect(colabOneEstimateDramaCues(p)).toEqual(cues);
    const retake = colabOneDramaSnapshot(p);
    colabOneDramaRetakePlan(retake, 0);
    expect(dialogue(retake)).toEqual(dialogue(p));
    shot.lines.forEach((line, i) =>
      colabOneDramaSetReading(shot, line, readings[i].index, "", checkpoint),
    );
    expect(dialogue(p)).toEqual(original);
    expect(colabOneDramaMatches(before, p)).toBe(true);
    expect(checkpoint).toHaveBeenCalledTimes(6);
  });

  it("omits empty lists and only requires the new service for a marked project", () => {
    const p = episode(),
      prior = colabOneDramaSnapshot(p);
    p.shots[0].lines[0].readings = [];
    expect(dialogue(p)[0]).not.toHaveProperty("readings");
    expect(colabOneDramaMatches(p, prior)).toBe(true);
    expect(colabOneDramaNeedsReadingsUpdate(p)).toBe(false);
    p.shots[0].lines[0].readings = [xing];
    expect(colabOneDramaNeedsReadingsUpdate(p)).toBe(true);
    expect(
      colabOneDramaNeedsReadingsUpdate(p, ["comfyui_short_drama_h3"]),
    ).toBe(true);
    expect(
      colabOneDramaNeedsReadingsUpdate(p, ["comfyui_short_drama_readings"]),
    ).toBe(false);
  });

  it("clears every old position on text changes and never accepts generated pronunciation instructions", () => {
    const p = episode(),
      shot = p.shots[0],
      line = shot.lines[0];
    line.readings = [xing];
    colabOneDramaEditLineText(shot, line, line.text);
    expect(line.readings).toEqual([xing]);
    const rewritten = (text: string) =>
      colabOneDramaLines(
        [{ ...line, text, readings: [hang] }],
        p.roles,
        shot.lines,
      )[0];
    expect(rewritten(line.text).readings).toEqual([xing]);
    expect(rewritten("横行？").readings).toBeUndefined();
    colabOneDramaEditLineText(shot, line, "横行？");
    expect(line.readings).toBeUndefined();
  });

  it("round trips portable projects and refuses stale readings on import, export and submit", async () => {
    const p = episode();
    p.shots[0].lines[0].readings = [xing];
    p.shots[0].lines[1].readings = [];
    const file = colabOneDramaFile(p, photo);
    const raw = JSON.parse(await file.text());
    expect(raw.plan.shots[0].lines[1]).not.toHaveProperty("readings");
    const loaded = await colabOneOpenDramaFile(file, new Set(), []);
    expect(dialogue(loaded.project)).toEqual(dialogue(p));
    raw.plan.shots[0].lines[0].text = "强盗。";
    await expect(
      colabOneOpenDramaFile(new Blob([JSON.stringify(raw)]), new Set(), []),
    ).rejects.toThrow(/读音/);
    p.shots[0].lines[0].text = "强盗。";
    expect(() => colabOneDramaFile(p, photo)).toThrow(/读音/);
    expect(() => dialogue(p)).toThrow(/第 1 镜第 1 句.*读音/);
  });

  it("rejects unsupported characters, wrong syllables, extra fields, bad offsets and duplicate marks", () => {
    for (const value of [
      null,
      "xing2",
      [null],
      [xing, hang],
      [{ ...xing, index: 1.5 }],
      [{ ...xing, index: "1" }],
      [{ ...xing, index: -1 }],
      [{ ...xing, index: 2 }],
      [{ ...xing, pinyin: "xing1" }],
      [{ ...xing, pinyin: "xíng" }],
      [{ ...xing, pinyin: "constructor" }],
      [{ ...xing, command: "replace" }],
      [{ ...xing, char: "横", index: 0 }],
    ])
      expect(() => colabOneDramaReadings("横行", value)).toThrow(/读音/);
    expect(() => colabOneDramaReadings("銀行に行く", [hang])).toThrow(/中文/);
  });

  it("allows edits at the limit but never commits a 33rd mark", () => {
    const shot = episode().shots[0],
      line = shot.lines[0],
      checkpoint = vi.fn();
    line.text = "行".repeat(33);
    for (let i = 0; i < 32; i++)
      colabOneDramaSetReading(shot, line, i, "xing2", checkpoint);
    expect(() =>
      colabOneDramaSetReading(shot, line, 32, "xing2", checkpoint),
    ).toThrow(/32/);
    expect(checkpoint).toHaveBeenCalledTimes(32);
    colabOneDramaSetReading(shot, line, 1, "hang2", checkpoint);
    expect(line.readings?.[1]).toEqual(hang);
    colabOneDramaSetReading(shot, line, 1, "", checkpoint);
    colabOneDramaSetReading(shot, line, 32, "xing2", checkpoint);
    expect(line.readings).toHaveLength(32);
  });
});
