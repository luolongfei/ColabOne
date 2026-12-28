import { describe, expect, it } from "vitest";
import {
  colabOneDramaContinuationIssue,
  colabOneDramaDirection,
  colabOneDramaLinkShots,
  colabOneDramaPreviewStill,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
} from "./colabOneShortDrama";
import { colabOneDramaDirectorPlan } from "./colabOneDramaDirectorPlan";

import { colabOneDramaDirectionInput } from "./colabOneDramaDirection";

const shot = () => ({
  ...colabOneDramaShot(),
  title: "窗边",
  scene: "轿车后排 夜",
  desc: "两人仍坐着",
  cast: ["a"],
  frame: "中景",
});
function pair() {
  const plan = colabOneDramaProject();
  plan.roles = [
    {
      id: "a",
      name: "顾",
      intro: "",
      personality: "",
      photos: Array.from({ length: 10 }, (_, i) => "photo" + i),
    },
  ];
  plan.shots = [shot(), shot()];
  plan.shots[1].continueFrom = plan.shots[0].id;
  return plan;
}
const request = (p: ReturnType<typeof pair>) =>
  colabOneDramaPayload(
    p,
    "draft",
    (k) => k,
    (t) => t,
  );
describe("实拍尾帧接拍", () => {
  it("reserves one input slot and does not reuse a manually specified end picture", () => {
    const p = pair();
    p.shots[0].lastFrame = "planned";
    const [first, second] = request(p).shots;
    expect(first.continue_previous).toBeUndefined();
    expect(second.continue_previous).toBe(true);
    expect(second.start_keyframe).toBe("");
    expect(second.cast_images).toHaveLength(8);
    expect(second.visual_prompt).toContain("Portraits guide facial identity only");
  });
  it("prevents a stale link from silently following an inserted take", () => {
    const p = pair();
    p.shots.splice(1, 0, shot());
    expect(() => request(p)).toThrow("上镜已变化");
  });
  it("requires the same scene, people and setup, and rejects competing opening guides", () => {
    for (const patch of [
      { scene: "车外" },
      { frame: "全景" },
      { firstFrame: "still" },
      { image: "other" },
      { cast: [] },
      { kind: "card" },
      { excludeCast: true },
    ]) {
      const p = pair();
      Object.assign(p.shots[1], patch);
      expect(colabOneDramaContinuationIssue(p, 1)).not.toBe("");
      expect(() => request(p)).toThrow();
    }
  });
  it("keeps first-frame priority and numbers a generated opening before other inputs", () => {
    const p = pair();
    const [first, second] = p.shots;
    delete second.continueFrom;
    second.firstFrame = "manual";
    const rows = [{}, { continue_previous: true }];
    colabOneDramaLinkShots(p, rows);
    expect(second.continueFrom).toBeUndefined();
    delete second.firstFrame;
    second.lastFrame = "end";
    colabOneDramaLinkShots(p, rows);
    expect(second.continueFrom).toBe(first.id);
    expect(colabOneDramaDirectionInput(p, second).references.slice(0, 2)).toEqual([
      { purpose: "first frame", number: 1 },
      { purpose: "last frame", number: 2 },
    ]);
  });
  it.each([0, 1])("keeps actor aliases when only shot %i has English direction", (i) => {
    const p = pair();
    p.shots[i].direction = colabOneDramaDirection(p.shots[i], p, {
      action: "performer 1 watches.", ambience: "rain", voices: [],
    });
    const { shots } = request(p);
    expect(shots[0].cast_image_names[0]).toBe("performer 1");
    expect(shots[1].cast_image_names[0]).toBe("performer 1");
    expect(shots[1-i].visual_prompt).toContain("顾 = performer 1");
  });
  it("uses scene stills for local continuation previews, never an unrelated portrait", () => {
    const { shots } = pair();
    const [first, second] = shots;
    const third = { ...shot(), continueFrom: second.id, lastFrame: "after" };
    shots.push(third);
    first.firstFrame = "first";
    expect(colabOneDramaPreviewStill(shots, third)).toBe("first");
    first.lastFrame = "handoff";
    expect(colabOneDramaPreviewStill(shots, third)).toBe("handoff");
    expect(colabOneDramaPreviewStill(shots, third, 0.9)).toBe("after");
    shots.splice(1, 0, { ...shot(), firstFrame: "other" });
    expect(colabOneDramaPreviewStill(shots, third)).toBeUndefined();
  });
  it("honours the director only on eligible joins", () => {
    const p = pair();
    p.shots = [];
    const rows = [shot(), shot(), { ...shot(), scene: "车外" }].map((s) => ({
      ...s,
      continue_previous: true,
    }));
    const result = colabOneDramaDirectorPlan(p, { shots: rows });
    const [a, b, c] = result.plan.shots;
    expect(a.continueFrom).toBeUndefined();
    expect(b.continueFrom).toBe(a.id);
    expect(c.continueFrom).toBeUndefined();
  });
});
