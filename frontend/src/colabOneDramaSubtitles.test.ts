import { describe, expect, it } from "vitest";
import {
  COLABONE_ASS_TIMELINE_PREFIX,
  COLABONE_DRAMA_SUBTITLE_FONTS,
  COLABONE_DRAMA_SUBTITLE_PRESETS,
  colabOneBuildDramaASS,
  colabOneBuildDramaSRT,
  colabOneCleanDramaCues,
  colabOneDistributeWords,
  colabOneDramaDefaultCardStyle,
  colabOneDramaDefaultSubtitles,
  colabOneDramaSubtitlePlanSignature,
  colabOneDramaSubtitleText,
  colabOneDramaSubtitlesPayload,
  colabOneEstimateDramaCues,
  colabOneExtractFontFamilyName,
  colabOneFindActiveSubtitleCue,
  colabOneIsValidFontHeader,
  colabOneMergeSubtitleCues,
  colabOneNudgeSubtitleCue,
  colabOneParseDramaASSTimeline,
  colabOneSplitSubtitleCue,
  colabOneToggleWordEmphasis,
  colabOneUpdateSubtitleCueText,
} from "./colabOneDramaSubtitles";
import {
  resolveColabOneCoverItems,
  sortColabOneGalleryItems,
} from "./colabOneOutputGallery";
import {
  colabOneDramaMatches,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
} from "./colabOneShortDrama";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import { colabOneLayoutDramaCue } from "./colabOneDramaSubtitleText";

function buildSyntheticSfnt(family: string, otf = false): Uint8Array {
  const utf16: number[] = [];
  for (let i = 0; i < family.length; i += 1) {
    const code = family.charCodeAt(i);
    utf16.push((code >> 8) & 0xff, code & 0xff);
  }
  const strOffset = 6 + 12;
  const nameLen = strOffset + utf16.length;
  const total = 12 + 16 + nameLen;
  const buf = new Uint8Array(total);
  const view = new DataView(buf.buffer);
  if (otf) {
    buf.set([0x4f, 0x54, 0x54, 0x4f], 0); // OTTO
  } else {
    buf.set([0x00, 0x01, 0x00, 0x00], 0);
  }
  view.setUint16(4, 1, false); // numTables
  buf.set([0x6e, 0x61, 0x6d, 0x65], 12); // 'name'
  view.setUint32(20, 28, false); // offset
  view.setUint32(24, nameLen, false); // length
  view.setUint16(28 + 2, 1, false); // count
  view.setUint16(28 + 4, strOffset, false); // stringOffset
  // platform=3 (Windows), encoding=1, lang=1033, nameID=16
  view.setUint16(28 + 6, 3, false);
  view.setUint16(28 + 8, 1, false);
  view.setUint16(28 + 10, 1033, false);
  view.setUint16(28 + 12, 16, false);
  view.setUint16(28 + 14, utf16.length, false);
  view.setUint16(28 + 16, 0, false);
  buf.set(utf16, 28 + strOffset);
  return buf;
}

describe("colabOneDramaSubtitles", () => {
  it("provides 5 SIL OFL fonts and 4 presets tailored to aspect ratio", () => {
    expect(COLABONE_DRAMA_SUBTITLE_FONTS).toHaveLength(5);
    expect(COLABONE_DRAMA_SUBTITLE_PRESETS).toHaveLength(4);
    const v = colabOneDramaDefaultSubtitles("9:16");
    const h = colabOneDramaDefaultSubtitles("16:9");
    expect(v.burnInDraft).toBe(false);
    expect(v.burnInFinal).toBe(true);
    expect(v.exportCleanMaster).toBe(true);
    expect(v.style.marginVPct).toBeGreaterThan(h.style.marginVPct);
  });

  it("validates SFNT font headers and extracts family names", () => {
    const ttf = buildSyntheticSfnt("Studio Drama Sans", false);
    const otf = buildSyntheticSfnt("Cinema Title OTF", true);
    expect(colabOneIsValidFontHeader(ttf, "ttf")).toBe(true);
    expect(colabOneIsValidFontHeader(ttf, "otf")).toBe(false);
    expect(colabOneIsValidFontHeader(otf, "otf")).toBe(true);
    expect(colabOneIsValidFontHeader(new Uint8Array([1, 2, 3, 4]), "ttf")).toBe(
      false,
    );
    expect(colabOneExtractFontFamilyName(ttf)).toBe("Studio Drama Sans");
    expect(colabOneExtractFontFamilyName(otf)).toBe("Cinema Title OTF");
  });

  it("sizes portrait presets for a phone and wraps a copy of long captions without clipping", () => {
    const { style } = colabOneDramaDefaultSubtitles("9:16");
    expect(style).toMatchObject({
      fontId: "noto_sans_cjk", fontSize: 84, marginVPct: 19, maxCharsPerLine: 11,
    });
    const text = "民国二十年，上海滩的雨总下个不停";
    const cue = {
      id: "cue", shotId: "s", speaker: "", text,
      language: "zh" as const, startMs: 0, endMs: 2400,
      words: Array.from(text).map((w, i) => ({
        text: w, startMs: 120 * i, endMs: 120 * (i + 1),
      })),
    };
    const [clean] = colabOneCleanDramaCues([cue]);
    const wrapped = colabOneLayoutDramaCue(clean, style, "9:16");
    expect(wrapped.text).toBe("民国二十年\n上海滩的雨总下个不停");
    expect(wrapped.words.map((w) => w.text).join("")).toBe(wrapped.text);
    expect(wrapped.words.map((w) => w.startMs)).toEqual(clean.words.map((w) => w.startMs));
    const ass = colabOneBuildDramaASS([cue], style, "9:16");
    expect(ass).toContain("Style: ColabOneDrama,Noto Sans CJK SC,122,");
    expect(ass).toContain("民国二十年\\N上海滩的雨总下个不停");
    expect(colabOneParseDramaASSTimeline(ass)?.cues[0].text).toBe(text);
    expect(colabOneLayoutDramaCue(clean, style, "16:9")).toBe(clean);
    const long = { ...clean, words: [], text: "雨夜里的海棠花".repeat(6) };
    for (const preset of COLABONE_DRAMA_SUBTITLE_PRESETS) {
      const st = preset.build("9:16");
      const rendered = colabOneLayoutDramaCue(long, st, "9:16").text.split("\n");
      expect(st.fontSize).toBeGreaterThanOrEqual(76);
      expect(rendered.join("")).toBe(long.text);
      for (const row of rendered) {
        expect(row.length).toBeLessThanOrEqual(st.maxCharsPerLine);
        expect(row.length * (st.fontSize + st.letterSpacing)).toBeLessThanOrEqual(950);
      }
    }
  });

  it("estimates cues, supports split/merge/nudge/emphasis, and exports SRT & ASS round-trip", () => {
    const p = colabOneDramaProject();
    p.format = "9:16";
    p.roles = [{ id: "r1", name: "林岚", intro: "", personality: "", photos: [] }];
    const s1 = colabOneDramaShot("shot");
    s1.seconds = 5;
    s1.lines = [
      {
        id: "l1",
        who: "r1",
        text: "今晚别回头，快往前面跑！",
        mood: "urgent",
        keep: true,
      },
    ];
    p.shots = [s1];

    const cues = colabOneEstimateDramaCues(p, 14);
    expect(cues.length).toBeGreaterThan(0);
    expect(cues[0].speaker).toBe("林岚");

    const active = colabOneFindActiveSubtitleCue(cues, cues[0].startMs + 200);
    expect(active?.cue.id).toBe(cues[0].id);
    expect(active?.activeWordIndex).toBeGreaterThanOrEqual(0);

    const edited = colabOneUpdateSubtitleCueText(
      cues,
      cues[0].id,
      "测试 {防注入}\\台词",
    );
    const emphasized = colabOneToggleWordEmphasis(edited, edited[0].id, 0);
    expect(emphasized[0].words[0].emphasis).toBe(true);

    const nudged = colabOneNudgeSubtitleCue(
      emphasized,
      emphasized[0].id,
      500,
      3500,
    );
    expect(nudged[0].startMs).toBe(500);
    expect(nudged[0].endMs).toBe(3500);

    const split = colabOneSplitSubtitleCue(nudged, nudged[0].id);
    expect(split.length).toBe(nudged.length + 1);
    const merged = colabOneMergeSubtitleCues(split, split[0].id);
    expect(merged.length).toBe(nudged.length);

    const srt = colabOneBuildDramaSRT(nudged);
    expect(srt).toContain("00:00:00,500 --> 00:00:03,500");

    const style = colabOneDramaDefaultSubtitles("9:16").style;
    style.highlightMode = "karaoke_fill";
    const ass = colabOneBuildDramaASS(nudged, style, "9:16", {
      projectId: p.id,
      alignmentSource: "manual",
    });
    expect(ass).not.toContain("\\{");
    expect(ass).not.toContain("\\}");
    expect(ass).not.toContain("\\\\");
    expect(srt).toContain("测试 防注入台词");
    expect(ass).toContain("\\kf");
    const parsed = colabOneParseDramaASSTimeline(ass);
    expect(parsed?.alignmentSource).toBe("manual");
    expect(parsed?.cues[0].startMs).toBe(500);
    expect(parsed?.cues[0].words[0].emphasis).toBe(true);
  });

  it("allows only interior commas per subtitle line without changing the script or speech", () => {
    expect(colabOneDramaSubtitleText(
      "，, “下雨了！” ，,快走……。，\r\n ,！？\n‘Hello,  world.’\n❤️‍🔥",
    )).toBe("下雨了，快走\nHello, world");
    const plan = colabOneDramaProject();
    plan.roles = [{ id: "r1", name: "阿棠", intro: "", personality: "", photos: [] }];
    const shot = colabOneDramaShot("shot");
    const original = "“对、对不起……”我不是故意的。";
    shot.desc = "湿漉漉的街口";
    shot.lines = [{ id: "l1", who: "r1", text: original, mood: "", keep: true }];
    const card = colabOneDramaShot("card");
    card.desc = "民国二十年，雨夜。";
    plan.shots = [shot, card];
    const cues = colabOneEstimateDramaCues(plan, 20);
    expect(cues.map((c) => c.text)).toEqual(["对对不起我不是故意的"]);
    const payload = () => colabOneDramaPayload(plan, "final", () => "", (txt) => txt);
    expect(payload().shots[0].dialogues[0].text_primary).toBe(original);
    expect(payload().shots[1].start_keyframe).toBe("民国二十年，雨夜");
    expect(card.desc).toBe("民国二十年，雨夜。");
    card.desc = "……";
    expect(payload).toThrow("时间字幕");
  });

  it("cleans legacy, manually edited and aligned cues in all rendered and exported forms", () => {
    const cue = {
      id: "c1", shotId: "s1", speaker: "顾砚舟", language: "zh" as const,
      startMs: 10, endMs: 1500, text: "「别看了，雨会冷！」",
      words: [
        { text: "别看了", startMs: 15, endMs: 450 },
        { text: "，", startMs: 450, endMs: 460 },
        { text: "雨会冷！", startMs: 950, endMs: 1450, emphasis: true },
      ],
    };
    const cues = [{ ...cue, id: "empty", text: " ，…。" }, cue];
    const clean = colabOneCleanDramaCues(cues);
    expect(clean).toHaveLength(1);
    expect(clean[0].words).toEqual([
      { ...cue.words[0], text: "别看了，" },
      { ...cue.words[2], text: "雨会冷" },
    ]);
    expect(colabOneFindActiveSubtitleCue(clean, 1000)?.activeWordIndex).toBe(1);
    expect(colabOneBuildDramaSRT(cues)).toBe(
      "1\n00:00:00,010 --> 00:00:01,500\n别看了，雨会冷\n",
    );
    const plan = colabOneDramaProject();
    plan.subtitles = {
      ...colabOneDramaDefaultSubtitles("9:16"), cues, cuesEdited: true,
    };
    const wire = colabOneDramaSubtitlesPayload(plan, () => "");
    expect(wire.cues).toHaveLength(1);
    expect(wire.cues[0].text).toBe(clean[0].text);
    expect(wire.cues[0].words[1]).toMatchObject({ text: "雨会冷", start_ms: 950 });
    const style = plan.subtitles.style;
    for (const highlightMode of ["karaoke_fill", "karaoke_pop", "keyword", "none"] as const) {
      const ass = colabOneBuildDramaASS(cues, { ...style, highlightMode }, "9:16");
      const events = ass.split("\n").filter((s) => s.startsWith("Dialogue:"));
      expect(events).toHaveLength(1);
      expect(events[0].replace(/\{[^}]*\}/g, "")).toMatch(/,,别看了，雨会冷$/);
      const meta = ass.split("\n").find((s) => s.startsWith(COLABONE_ASS_TIMELINE_PREFIX))!;
      expect(JSON.parse(meta.slice(COLABONE_ASS_TIMELINE_PREFIX.length)).cues).toEqual(wire.cues);
    }
    const legacy = COLABONE_ASS_TIMELINE_PREFIX + JSON.stringify({ cues });
    expect(colabOneParseDramaASSTimeline(legacy)?.cues).toEqual(clean);
    const split = colabOneSplitSubtitleCue(clean, cue.id);
    expect(split.map((c) => c.text)).toEqual(["别看了", "雨会冷"]);
    expect(colabOneUpdateSubtitleCueText(clean, cue.id, "别看了，雨会冷？")).toEqual(clean);
    expect(colabOneUpdateSubtitleCueText(clean, cue.id, "……")).toEqual(clean);
    expect(colabOneCleanDramaCues([{ ...cue, text: "看看雨。" }])[0].words).toEqual([]);
    expect(cue.words[2].text).toBe("雨会冷！");
  });

  it("excludes subtitle edits from visual take matching and round-trips .colabone.json with custom fonts", async () => {
    const p1 = colabOneDramaProject();
    const s = colabOneDramaShot("shot");
    s.desc = "雨夜街角";
    p1.shots = [s];

    const p2 = structuredClone(p1);
    const fontKey = "f1234567890abcdef1234567";
    const ttf = buildSyntheticSfnt("Portable Font");
    const fontUrl = `data:font/ttf;base64,${btoa(String.fromCharCode(...ttf))}`;
    p2.subtitles = {
      ...colabOneDramaDefaultSubtitles("9:16"),
      style: {
        ...colabOneDramaDefaultSubtitles("9:16").style,
        preset: "custom",
        fontId: "custom",
        customFontKey: fontKey,
        customFontName: "Portable Font",
        primaryColor: "#FFF59D",
      },
      cuesEdited: true,
      cues: [
        {
          id: "c1",
          shotId: s.id,
          speaker: "林岚",
          text: "保存进工程文件",
          startMs: 100,
          endMs: 1800,
          language: "zh",
          words: [{ text: "保存进工程文件", startMs: 100, endMs: 1800, emphasis: true }],
        },
      ],
    };
    p2.cardStyle = {
      ...colabOneDramaDefaultCardStyle(),
      followSubtitle: false,
      bgColor: "#1A1D29",
      textColor: "#FFE047",
      align: "lower",
    };

    // Changing subtitle colors/cues must NEVER invalidate approved video takes.
    expect(colabOneDramaMatches(p1, p2)).toBe(true);

    const payload = colabOneDramaSubtitlesPayload(
      p2,
      (k) => (k === fontKey ? fontUrl : ""),
      { repackageOnly: true },
    );
    expect(payload.repackage_only).toBe(true);
    expect(payload.style.font_id).toBe("custom");
    expect(payload.style.custom_font).toBe(fontUrl);
    expect(payload.cues).toHaveLength(1);

    const blob = colabOneDramaFile(p2, { [fontKey]: fontUrl });
    const opened = await colabOneOpenDramaFile(blob, new Set(), []);
    expect(opened.project.subtitles?.style.fontId).toBe("custom");
    expect(opened.project.subtitles?.style.customFontName).toBe("Portable Font");
    expect(opened.project.subtitles?.cues?.[0].text).toBe("保存进工程文件");
    expect(opened.project.cardStyle?.bgColor).toBe("#1A1D29");
    expect(opened.project.cardStyle?.align).toBe("lower");
    const newFontKey = opened.project.subtitles?.style.customFontKey;
    expect(newFontKey && opened.photos[newFontKey]).toBe(fontUrl);
  });

  it("isolates karaoke_pop style resets, forces burn-in on repackage, drops stale cues, and keeps gallery covers visual", () => {
    const p = colabOneDramaProject();
    const s = colabOneDramaShot("shot");
    s.seconds = 4;
    s.lines = [
      { id: "l1", who: "r1", text: "第一句台词", mood: "", keep: true },
    ];
    p.shots = [s];
    const sig = colabOneDramaSubtitlePlanSignature(p);
    const cues = colabOneEstimateDramaCues(p);
    const style = colabOneDramaDefaultSubtitles("9:16").style;
    style.highlightMode = "karaoke_pop";
    const popAss = colabOneBuildDramaASS(cues, style, "9:16");
    expect(popAss).toContain("{\\r\\1c");

    p.subtitles = {
      ...colabOneDramaDefaultSubtitles("9:16"),
      burnInDraft: false,
      cuesEdited: true,
      cuesSignature: sig,
      cues,
    };
    const forced = colabOneDramaSubtitlesPayload(p, () => "", {
      repackageOnly: true,
      forceBurnIn: true,
    });
    expect(forced.burn_in_draft).toBe(true);
    expect(forced.cues.length).toBe(cues.length);

    // Mutating dialogue invalidates stale cuesSignature so reshoots re-align cleanly.
    s.lines[0].text = "彻底改写的新台词";
    const afterScriptEdit = colabOneDramaSubtitlesPayload(p, () => "");
    expect(afterScriptEdit.cues).toEqual([]);

    // Output gallery sorting & cover selection must prioritize video over .srt/.ass sidecars.
    const items = [
      { id: "a", filename: "01.ass", kind: "subtitle" },
      { id: "s", filename: "01.srt", kind: "subtitle" },
      { id: "v", filename: "02_字幕版.mp4", kind: "video" },
    ];
    const sorted = sortColabOneGalleryItems(items);
    expect(sorted[0].id).toBe("v");
    const covers = resolveColabOneCoverItems(sorted, 1);
    expect(covers[0].id).toBe("v");
  });

  it("clamps/sorts nudged cues without overlap, preserves aligned word timings/emphasis, bounds word distribution, and eliminates karaoke_fill drift", () => {
    // 1. colabOneDistributeWords never exceeds cueEndMs even for dense tokens in short windows
    const tightWords = colabOneDistributeWords("一二三四五六七八九十甲乙丙丁戊", 1000, 1180, "zh");
    expect(tightWords.length).toBe(15);
    expect(tightWords[0].startMs).toBe(1000);
    expect(tightWords[tightWords.length - 1].endMs).toBe(1180);
    for (let i = 0; i < tightWords.length; i += 1) {
      expect(tightWords[i].startMs).toBeGreaterThanOrEqual(1000);
      expect(tightWords[i].endMs).toBeLessThanOrEqual(1180);
      expect(tightWords[i].endMs).toBeGreaterThanOrEqual(tightWords[i].startMs);
      if (i > 0) {
        expect(tightWords[i].startMs).toBeGreaterThanOrEqual(tightWords[i - 1].endMs);
      }
    }

    // 2. colabOneNudgeSubtitleCue clamps against neighbors, sorts chronologically, and scales aligned words + per-index emphasis
    const cues = [
      {
        id: "c1",
        shotId: "s1",
        speaker: "甲",
        text: "前一句",
        language: "zh" as const,
        startMs: 0,
        endMs: 1000,
        words: [
          { text: "前", startMs: 0, endMs: 300 },
          { text: "一句", startMs: 300, endMs: 1000 },
        ],
      },
      {
        id: "c2",
        shotId: "s1",
        speaker: "甲",
        text: "好好的好",
        language: "zh" as const,
        startMs: 1200,
        endMs: 2200,
        words: [
          { text: "好", startMs: 1250, endMs: 1400 },
          { text: "好", startMs: 1450, endMs: 1700, emphasis: true },
          { text: "的", startMs: 1700, endMs: 1900 },
          { text: "好", startMs: 1950, endMs: 2150 },
        ],
      },
      {
        id: "c3",
        shotId: "s1",
        speaker: "甲",
        text: "后一句",
        language: "zh" as const,
        startMs: 2500,
        endMs: 3500,
        words: [{ text: "后一句", startMs: 2500, endMs: 3500 }],
      },
    ];

    // Overlapping both neighbors clamps cleanly to [1000, 2500] and scales Qwen3 offsets by 1.5x
    const clamped = colabOneNudgeSubtitleCue(cues, "c2", 800, 2800);
    expect(clamped.map((c) => [c.id, c.startMs, c.endMs])).toEqual([
      ["c1", 0, 1000],
      ["c2", 1000, 2500],
      ["c3", 2500, 3500],
    ]);
    // Per-index emphasis preserved ONLY on index 1 (not spread to repeated "好" at index 0 or 3)
    expect(clamped[1].words.map((w) => Boolean(w.emphasis))).toEqual([
      false,
      true,
      false,
      false,
    ]);
    expect(clamped[1].words[0]).toMatchObject({ startMs: 1075, endMs: 1300 });
    expect(clamped[1].words[1]).toMatchObject({ startMs: 1375, endMs: 1750 });

    // Moving c2 past c3 reorders chronologically without overlap
    const reordered = colabOneNudgeSubtitleCue(cues, "c2", 3600, 4600);
    expect(reordered.map((c) => c.id)).toEqual(["c1", "c3", "c2"]);
    expect(reordered[2].words[0]).toMatchObject({ startMs: 3650, endMs: 3800 });

    // 3. karaoke_fill centisecond cursor eliminates cumulative rounding drift
    const driftCue = {
      id: "kf",
      shotId: "s1",
      speaker: "",
      text: "一二三四五六七八九十",
      language: "zh" as const,
      startMs: 0,
      endMs: 150,
      words: Array.from("一二三四五六七八九十").map((ch, i) => ({
        text: ch,
        startMs: i * 15,
        endMs: (i + 1) * 15,
      })),
    };
    const style = colabOneDramaDefaultSubtitles("16:9").style;
    style.highlightMode = "karaoke_fill";
    const ass = colabOneBuildDramaASS([driftCue], style, "16:9");
    const dialogue = ass.split("\n").find((line) => line.startsWith("Dialogue:"))!;
    const kfSum = [...dialogue.matchAll(/\\kf(\d+)/g)].reduce(
      (sum, m) => sum + Number(m[1]),
      0,
    );
    expect(kfSum).toBe(15);
  });
});
