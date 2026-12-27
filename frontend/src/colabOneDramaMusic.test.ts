import { describe, expect, it } from "vitest";
import {
  colabOneDramaMusic,
  colabOneDramaMusicLabels,
  colabOneDramaMusicPlan,
  type ColabOneDramaMusic,
  type ColabOneDramaMusicMood,
} from "./colabOneDramaMusic";
import {
  colabOneDramaArrange,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";

const scene = (desc: string, more: Partial<ColabOneDramaShot> = {}) => ({
  ...colabOneDramaShot(),
  desc,
  ...more,
});
const plan = (...shots: ColabOneDramaShot[]) => ({
  ...colabOneDramaProject(),
  shots,
});
const cue = (
  mood: ColabOneDramaMusicMood,
  intensity: number,
  brief?: string,
): ColabOneDramaMusic => ({ mood, intensity, ...(brief && { brief }) });

describe("Short drama score decisions", () => {
  it("validates mood, dynamics and optional instrumentation independently", () => {
    for (const key of Object.keys(colabOneDramaMusicLabels)) {
      const music = { mood: key, intensity: 3 };
      expect(
        colabOneDramaMusic({ ...music, url: "untrusted", start: 99 }),
      ).toEqual(music);
    }
    for (const bad of [
      null,
      [],
      {},
      { mood: "constructor", intensity: 3 },
      { mood: "__proto__", intensity: 1 },
      { mood: "unknown", intensity: 3 },
      ...[0, -1, 1.5, 6, NaN, "3", true].map((intensity) => ({
        mood: "action",
        intensity,
      })),
    ])
      expect(colabOneDramaMusic(bad)).toBeUndefined();
    const music = cue("tender", 2);
    for (const brief of [
      "",
      "a".repeat(201),
      false,
      "a\nb",
      "data:image/png",
      "https://example.invalid",
      "<audio>",
      "sk-secret",
      "Bearer secret",
      {},
    ])
      expect(colabOneDramaMusic({ ...music, brief })).toEqual(music);
    expect(
      colabOneDramaMusic({ ...music, brief: "  quiet felt piano   " }),
    ).toEqual({ ...music, brief: "quiet felt piano" });
    expect(colabOneDramaMusic(cue("silence", 1, "piano"))).toEqual(
      cue("silence", 1),
    );
  });

  it("groups reactions, dialogue cuts and silent scenes without modifying their H3 instructions", () => {
    const cue1 = cue("tender", 2, "soft piano");
    const cue2 = cue("action", 4, "staccato strings");
    const storyboard = plan(
      ...colabOneDramaArrange(
        [
          { desc: "两人在灯下重逢。", music: cue1, sound: "脚步声" },
          { desc: "看向对方。", kind: "reaction", seconds: 2 },
          {
            desc: "窗外，一辆列车经过。",
            kind: "cutaway",
            music: cue1,
            sound: "一片寂静",
          },
          { desc: "两人突然奔向出口。", music: cue2 },
          { desc: "五分钟前", kind: "card" },
        ],
        [],
      ),
    );
    const original = structuredClone(storyboard);
    const score = colabOneDramaMusicPlan(storyboard);
    expect(score).toEqual({
      mode: "auto",
      cues: [
        { ...cue1, start: 1 },
        { ...cue2, start: 4 },
      ],
    });
    expect(storyboard).toEqual(original);
    const unscored = structuredClone(storyboard);
    for (const shot of unscored.shots) delete shot.music;
    const shots = (p: typeof storyboard) =>
      colabOneDramaPayload(
        p,
        "draft",
        () => "",
        () => "card",
      ).shots;
    expect(shots(storyboard)).toEqual(shots(unscored));
    expect(shots(storyboard)[0].sfx_prompt).toBe("脚步声");
  });

  it("tracks deliberate rests and reprises when the camera cuts back", () => {
    const intro = cue("suspense", 2, "low strings");
    const climax = cue("suspense", 5, "tremolo");
    const rest = cue("silence", 1);
    const sceneWith = (music?: ColabOneDramaMusic) =>
      scene("一枚硬币落下。", { music });
    const { cues } = colabOneDramaMusicPlan(
      plan(
        sceneWith(intro),
        sceneWith(intro),
        sceneWith(climax),
        sceneWith(rest),
        sceneWith(rest),
        sceneWith(),
      ),
    );
    expect(cues).toEqual([
      { start: 1, ...intro },
      { start: 3, ...climax },
      { start: 4, ...rest },
      { start: 6, ...climax },
    ]);
  });

  it("reads performance, staging and scene context in manual and older scripts", () => {
    const { cues } = colabOneDramaMusicPlan(
      plan(
        scene("她放下行李。", {
          lines: [
            { id: "l", who: "a", text: "我爱你。", mood: "轻声", keep: true },
          ],
        }),
        scene("一杯凉茶。"),
        scene("马路对面出现一个黑影。"),
        scene("镜头停留在女人的脸上。", {
          seconds: 2,
          kind: "reaction",
          sound: "平静",
        }),
        scene("两个人都屏息等待。"),
        scene("她挡在朋友面前。", { setup: { blockingBeat: "接人保护" } }),
        scene("他终于松了一口气。"),
        scene("两人拥吻。"),
        scene("她忍俊不禁。"),
      ),
    );
    expect(cues.map((c) => [c.start, c.mood])).toEqual([
      [1, "tender"],
      [3, "suspense"],
      [6, "action"],
      [7, "relief"],
      [8, "tender"],
      [9, "playful"],
    ]);
  });

  it("keeps a music-only revision local and preserves subtle dynamics", () => {
    const quiet = cue("suspense", 1, "soft tremolo");
    const rise = cue("suspense", 2, "soft tremolo");
    const turn = cue("suspense", 2, "muted strings");
    const p = plan(
      scene("她把照片放下。"),
      scene("车灯亮起。", { music: quiet }),
      scene("她紧张地回头。"),
      scene("车子开动。", { music: rise }),
      scene("她拔腿。", { music: turn }),
    );
    p.story = "一段暗恋。";
    expect(colabOneDramaMusicPlan(p).cues).toEqual([
      { start: 1, mood: "suspense", intensity: 3 },
      { start: 2, ...quiet },
      { start: 4, ...rise },
      { start: 5, ...turn },
    ]);
  });

  it("prefers explicit music to visual cues and preserves a short intentional change", () => {
    const a = scene("大家都在狂奔。", { music: cue("somber", 1) });
    const b = scene("看向门口。", {
      kind: "reaction",
      seconds: 2,
      music: cue("wonder", 2),
    });
    expect(
      colabOneDramaMusicPlan(plan(a, b, a)).cues.map((c) => c.mood),
    ).toEqual(["somber", "wonder", "somber"]);
  });

  it("avoids silent or invalid automatic plans and never invents shot IDs", () => {
    expect(colabOneDramaMusicPlan(plan()).cues).toEqual([]);
    const one = scene("桌上有碗热汤。", { music: cue("silence", 1) });
    expect(colabOneDramaMusicPlan(plan(one)).cues).toEqual([
      { start: 1, mood: "neutral", intensity: 2 },
    ]);
    const p = plan(
      ...Array.from({ length: 64 }, () => scene("桌上有碗热汤。")),
    );
    p.story = "A quiet reunion";
    expect(colabOneDramaMusicPlan(p).cues).toEqual([
      { start: 1, mood: "tender", intensity: 2 },
    ]);
    p.shots.at(-1)!.music = cue("silence", 1);
    expect(colabOneDramaMusicPlan(p).cues.at(-1)).toEqual({
      start: 64,
      mood: "silence",
      intensity: 1,
    });
  });
});
