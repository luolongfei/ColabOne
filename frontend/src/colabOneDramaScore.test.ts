import { expect, it } from "vitest";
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
  expect(payload()).toEqual(h3);
  expect(JSON.stringify(h3)).not.toContain("Muted strings");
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
