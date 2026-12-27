import { describe, expect, it } from "vitest";
import { colabOneDramaCameras } from "./colabOneDramaCameras";
import { colabOneDramaCraft } from "./colabOneDramaCraft";
import { colabOneDramaShot } from "./colabOneShortDrama";

describe("H3 cinematography cues", () => {
  it.each(colabOneDramaCameras)(
    "compiles the stored $english direction",
    (c) => {
      const shot = colabOneDramaShot();
      shot.cast = c.needs === "empty" ? [] : ["a", "b"];
      shot.camera = c.movement;
      const cue = colabOneDramaCraft(shot);
      expect(cue).toContain(c.english + ": ");
      expect(cue).toMatch(/^[ -~]+\.$/);
      expect(cue.length).toBeLessThanOrEqual(540);
    },
  );
  it("distinguishes motion parallax, pivoting, and optical magnification", () => {
    const cue = (camera: string) =>
      colabOneDramaCraft({ ...colabOneDramaShot(), camera });
    expect(cue("左移")).toContain("parallel optical axis");
    expect(cue("左摇")).toContain("fixed vertical axis");
    expect(cue("变焦推近")).toContain("increase focal length");
    expect(cue("推轨")).toContain("fixed focal length");
    expect(cue("拉轨")).toContain("parallax");
    expect(cue("变焦拉远")).toContain("unchanged perspective");
    expect(cue("Zoom Out")).toBe(cue("变焦拉远"));
  });
  it("respects offscreen sound, empty framing and an explicitly selected reverse focus pull", () => {
    const shot = colabOneDramaShot("cutaway");
    shot.camera = "移焦";
    shot.frame = "全身侧面全景";
    shot.sound = "画外脚步声";
    shot.setup = { focus: "移焦（后景至前景）" };
    const cue = colabOneDramaCraft(shot);
    expect(cue).toContain("background to foreground");
    expect(cue).toContain("wide shot");
    expect(cue).not.toMatch(
      /full-body|profile|footstep|visible|foreground to background/,
    );
  });
  it("preserves custom framing, lighting and lens choices within a hard sentence budget", () => {
    const shot = colabOneDramaShot();
    shot.frame = "两人侧面中景至近景";
    shot.cast = ["a", "b"];
    shot.setup = {
      angle: "齐肩机位",
      lens: "35 mm",
      lighting: "侧逆光",
      composition: "纵深构图",
      focus: "移焦（后景至前景）",
    };
    shot.sound = "脚步声";
    const cue = colabOneDramaCraft(shot);
    for (const term of [
      "profile medium shot to tight medium shot",
      "shoulder height",
      "35 mm",
      "rear three-quarter light",
      "layered depth",
      "background to foreground",
      "180-degree",
      "eyelines",
      "Sync",
    ])
      expect(cue).toContain(term);
    expect(colabOneDramaCraft(shot, 1)).toBe("");
    expect(colabOneDramaCraft(shot, 0)).toBe("");
    for (const budget of [50, 100, 220, 350, 440]) {
      const result = colabOneDramaCraft(shot, budget);
      expect(result.length).toBeLessThanOrEqual(budget);
      if (result) {
        expect(result.endsWith(".")).toBe(true);
        for (const sentence of result.split(". "))
          expect(cue).toContain(sentence);
      }
    }
  });
  it("makes the kick and delayed response legible without cutting to a close-up or inventing dialogue", () => {
    const shot = colabOneDramaShot();
    shot.frame = "大特写";
    shot.cast = ["a", "b"];
    shot.camera = "缓慢推轨";
    shot.setup = {
      blockingBeat: "踢击解围",
      lens: "100 mm 微距",
      angle: "垂直俯拍",
      composition: "过肩镜头",
      focus: "浅景深",
    };
    const cue = colabOneDramaCraft(shot);
    expect(cue).toContain("full-body side-on wide shot");
    expect(cue).toContain("before the recipient recoils");
    expect(cue).toContain("primary impact");
    expect(cue).toContain("secondary movement sounds");
    expect(cue).not.toMatch(
      /close-up|Dolly In|shallow|shoulder|overhead|speak|dialogue|macro/i,
    );
    shot.sound = "静音";
    expect(colabOneDramaCraft(shot)).not.toContain("impact");
  });
  it("keeps offscreen speakers out of the composition and omits unrecognized free text", () => {
    const shot = colabOneDramaShot("cutaway");
    shot.excludeCast = true;
    shot.cast = ["a", "b"];
    shot.camera = "过肩镜头";
    shot.setup = {
      blockingBeat: "踢击解围",
      composition: "双人镜头",
      lens: "<private>",
    };
    shot.frame = "user field";
    shot.lines = [
      { id: "line", who: "a", text: "private", mood: "", keep: true },
    ];
    expect(colabOneDramaCraft(shot)).toBe("");
    expect(colabOneDramaCraft(colabOneDramaShot("card"))).toBe("");
  });
});
