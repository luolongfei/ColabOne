import { expect, it } from "vitest";
import { colabOneUploadAnimeEpisodeMedia } from "./colabOneAnimeMedia";
import {
  colabOneDramaScore,
  colabOneDramaMixMatches,
  colabOneDramaMixLabel,
} from "./colabOneDramaScore";
import {
  colabOneDramaArrange,
  colabOneDramaMatches,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaSnapshot,
  type ColabOneDramaVersion,
} from "./colabOneShortDrama";

function production() {
  const plan = colabOneDramaProject();
  plan.shots = colabOneDramaArrange(
    [
      {
        desc: "车站。",
        music: { mood: "suspense", intensity: 3, brief: "Muted strings" },
      },
      { desc: "雨停了。", music: { mood: "relief", intensity: 2 } },
    ],
    [],
  );
  return plan;
}

it("scores complete cuts by default and leaves H3 shots unchanged", () => {
  const plan = production();
  const cues = [
    { start: 1, mood: "suspense", intensity: 3, brief: "Muted strings" },
    { start: 2, mood: "relief", intensity: 2 },
  ];
  for (const pass of ["draft", "final"] as const) {
    expect(colabOneDramaScore(plan, pass, true)).toEqual({
      mode: "auto",
      cues,
    });
    expect(colabOneDramaScore(plan, pass, true, true)).toEqual({
      mode: "auto",
      cues,
      remix_only: true,
    });
    expect(colabOneDramaScore(plan, pass, false)).toBeUndefined();
    expect(() => colabOneDramaScore(plan, pass, false, true)).toThrow(/热更新/);
  }
  for (const pass of ["audition", "trial"] as const) {
    expect(colabOneDramaScore(plan, pass, true)).toEqual({ mode: "off" });
    expect(colabOneDramaScore(plan, pass, false)).toBeUndefined();
    expect(() => colabOneDramaScore(plan, pass, true, true)).toThrow();
  }
  const before = colabOneDramaSnapshot(plan);
  const payload = () => colabOneDramaPayload(plan, "draft", String, String);
  const h3 = payload();
  plan.scoreMode = "off";
  delete plan.shots[0].music;
  expect(colabOneDramaScore(plan, "final", true)).toEqual({ mode: "off" });
  expect(colabOneDramaScore(plan, "draft", true, true)).toEqual({
    mode: "off",
    remix_only: true,
  });
  expect(colabOneDramaMatches(plan, before)).toBe(true);
  expect(payload()).toEqual({ ...h3, score: { mode: "off" } });
  expect(JSON.stringify(h3.shots)).not.toContain("Muted strings");
});

it("includes a score for programmatic cuts and keeps auditions and trial clips dry", async () => {
  const plan = production();
  expect(plan.scoreMode).toBe("auto");
  delete plan.scoreMode;
  for (const pass of ["draft", "final", "trial", "audition"] as const) {
    const payload = colabOneDramaPayload(plan, pass, String, String);
    expect(payload.quality).toBe(pass === "final" ? "final" : "draft");
    expect(payload.score).toEqual(colabOneDramaScore(plan, pass, true));
    const { cleanPayload } = await colabOneUploadAnimeEpisodeMedia(
      payload, async () => ({ id: "image" }), () => true, "drama",
    );
    expect(cleanPayload.score).toEqual(payload.score);
  }
  const warnings: string[] = [];
  const legacy = { scoreSupported: false };
  expect(() => colabOneDramaPayload(plan, "draft", String, String, legacy)).toThrow(/仅出原声/);
  const dry = colabOneDramaPayload(plan, "draft", String, String, {
    ...legacy, warn: (message) => warnings.push(message),
  });
  expect(dry).not.toHaveProperty("score");
  expect(warnings[0]).toContain("仅出原声");
});

it("preserves the chosen take's mix when only burning subtitles", () => {
  const plan = production();
  const take: ColabOneDramaVersion = { task: "old", pass: "draft", plan: colabOneDramaSnapshot(plan) };
  const options = { repackage: take };
  const send = () => colabOneDramaPayload(plan, "draft", String, String, options);
  expect(send().score).toEqual({ mode: "off" });
  take.scoreMode = "auto";
  take.scoreCues = [{ start: 1, mood: "tender", intensity: 3 }];
  plan.scoreMode = "off";
  expect(send().score).toEqual({ mode: "auto", cues: take.scoreCues });
  expect(() => colabOneDramaPayload(plan, "draft", String, String, {
    ...options, scoreSupported: false,
  })).toThrow(/保留原版本的配乐/);
});

it("matches visual takes across new score choices and never relabels an old dry cut", () => {
  const plan = production();
  const take: ColabOneDramaVersion = {
    task: "old",
    pass: "draft",
    plan: colabOneDramaSnapshot(plan),
  };
  expect(colabOneDramaMixLabel(take)).toBe("仅原声");
  expect(colabOneDramaMixMatches(plan, take)).toBe(false);
  plan.scoreMode = "off";
  expect(colabOneDramaMixMatches(plan, take)).toBe(true);
  take.scoreMode = "auto";
  expect(colabOneDramaMixMatches(plan, take)).toBe(false);
  plan.scoreMode = "auto";
  expect(colabOneDramaMixMatches(plan, take)).toBe(true);
  plan.shots[0].music = { mood: "action", intensity: 4 };
  expect(colabOneDramaMixMatches(plan, take)).toBe(false);
  expect(colabOneDramaMatches(plan, take.plan)).toBe(true);
  plan.shots[0].desc = "晴天。";
  expect(colabOneDramaMatches(plan, take.plan)).toBe(false);
});
