import { describe, expect, it } from "vitest";
import {
  COLABONE_DRAMA_SUBTITLE_FONTS,
  COLABONE_DRAMA_SUBTITLE_PRESETS,
  colabOneBuildDramaASS,
  colabOneBuildDramaSRT,
  colabOneDramaDefaultCardStyle,
  colabOneDramaDefaultSubtitles,
  colabOneDramaSubtitlePlanSignature,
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
  colabOneDramaProject,
  colabOneDramaShot,
} from "./colabOneShortDrama";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";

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
    expect(ass).toContain("\\{");
    expect(ass).toContain("\\}");
    expect(ass).toContain("\\\\");
    expect(ass).toContain("\\kf");
    const parsed = colabOneParseDramaASSTimeline(ass);
    expect(parsed?.alignmentSource).toBe("manual");
    expect(parsed?.cues[0].startMs).toBe(500);
    expect(parsed?.cues[0].words[0].emphasis).toBe(true);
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
});
