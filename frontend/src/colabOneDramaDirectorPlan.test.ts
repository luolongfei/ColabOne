import { describe, expect, it } from "vitest";
import {
  colabOneDramaDirectorInput,
  colabOneDramaDirectorPlan,
} from "./colabOneDramaDirectorPlan";
import {
  colabOneDramaDirection,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
} from "./colabOneShortDrama";

const handoff = {
  action: "Performer 2 offers a rose to performer 1. Hold on his reaction.",
  ambience: "Wind rustles the leaves.",
  voices: ["Soft and nervous."],
};
function production() {
  const plan = colabOneDramaProject();
  plan.id = "private-project";
  plan.title = "红玫瑰";
  plan.autoCamera = true;
  plan.story = "林安把玫瑰递给顾航。";
  plan.roles = ["顾航", "林安"].map((name, i) => ({
    name,
    id: "role" + i,
    personality: "话少",
    intro: "白衬衫",
    photos: ["private-photo-" + i, "private-profile-" + i],
    photoLabels: { ["private-photo-" + i]: "private-folder" },
  }));
  const a = colabOneDramaShot("cutaway");
  a.id = "a";
  a.desc = "落叶。";
  a.locked = true;
  const b = colabOneDramaShot();
  Object.assign(b, {
    id: "b",
    title: "递花",
    desc: "林安走向顾航。",
    scene: "公园",
    cast: ["role1", "role0"],
    firstFrame: "private-first",
    lastFrame: "private-last",
    image: "private-layout",
    views: { role1: ["private-profile-1"] },
    priority: { role1: "private-profile-1" },
    memo: "private-note",
    setup: {
      lens: "35 mm",
      retakeIssues: "走位不对",
      apiKey: "private-provider",
    },
    lines: [
      {
        id: "private-line",
        who: "role1",
        text: "给你。",
        mood: "小声",
        keep: true,
      },
    ],
  });
  b.direction = colabOneDramaDirection(b, plan, handoff);
  const c = colabOneDramaShot();
  c.id = "c";
  c.desc = "顾航低头看花。";
  c.cast = ["role0"];
  c.camera = "我的运镜";
  plan.shots = [a, b, c];
  return plan;
}
const previous = ["a", "b", "c"].map((source_id) => ({
  source_id,
  unchanged: true,
}));
describe("Executing director brief", () => {
  it("sends only writing fields, aliases and the presence of image anchors", () => {
    const p = production();
    const before = structuredClone(p);
    const messages = [
      {
        role: "user" as const,
        text: "安排送花。",
        uploads: ["private-uploads"],
      },
      { role: "director" as const, text: "在公园见面。" },
      { role: "user" as const, text: "全景。" },
    ];
    const request = colabOneDramaDirectorInput(p, "全景。", messages);
    expect(request.wish).toBe("全景。");
    expect(request.history).toEqual([
      { role: "user", text: "安排送花。" },
      messages[1],
    ]);
    expect(request.locked).toEqual(["a"]);
    expect(request.current[1]).toMatchObject({
      source_id: "b",
      first_frame: true,
      last_frame: true,
      composition_reference: true,
      lines: [{ who: "role1", text: "给你。", keep: true }],
      setup: { lens: "35 mm" },
    });
    expect(request.cast[1].alias).toBe("performer 2");
    expect(request.camera_choices?.length).toBeGreaterThan(10);
    expect(JSON.stringify(request)).not.toMatch(
      /private-|走位不对|Wind rustles/,
    );
    expect(p).toEqual(before);
  });
  it("drops old turns to fit the input cap without dropping script or attachments into text", () => {
    const p = colabOneDramaProject();
    p.story = "雨".repeat(46500);
    const input = colabOneDramaDirectorInput(p, "下雪", [
      { role: "user", text: "晴".repeat(1500) },
    ]);
    expect(input.history).toHaveLength(0);
    expect(input.story).toBe(p.story);
    expect(input.camera_choices).toBeUndefined();
    p.story = "雨".repeat(48000);
    expect(() => colabOneDramaDirectorInput(p, "下雪")).toThrow(/分集/);
    p.story = "";
    for (const value of [
      "data:image/png;base64,abc",
      "input_id:upload",
      "input:pipeline.ref",
      "Bearer abcdefghijklmnop",
    ]) {
      expect(() => colabOneDramaDirectorInput(p, value)).toThrow(/图片/);
    }
  });
});
describe("Executing director cut", () => {
  it("preserves the original takes and pinned media by shot ID across an inserted cutaway", () => {
    const p = production(),
      before = structuredClone(p);
    const result = {
      title: "改名",
      reply: "她先开口。",
      shots: [
        { ...previous[0], desc: "锁定镜头不采用返回的描述。" },
        {
          kind: "cutaway",
          desc: "落叶掠过长椅。",
          camera_name: "固定镜头",
          image: "untrusted",
          seed: -1,
          locked: true,
        },
        {
          source_id: "b",
          desc: "林安将花递到顾航手中。",
          camera_name: "过肩镜头",
          direction: handoff,
          criteria: "看清是她把花递给他。",
          firstFrame: "untrusted",
          memo: "untrusted",
          views: {},
        },
        previous[2],
      ],
    };
    const { plan, reply, criteria } = colabOneDramaDirectorPlan(p, result);
    expect(plan.title).toBe(p.title);
    expect(reply).toBe(result.reply);
    expect(criteria).toEqual({ b: "看清是她把花递给他。" });
    const [a, insert, b, c] = plan.shots;
    expect(a).toEqual(p.shots[0]);
    expect(c).toEqual(p.shots[2]);
    expect(insert).toMatchObject({
      kind: "cutaway",
      locked: false,
      image: "",
      cast: [],
    });
    expect(insert.seed).toBeGreaterThanOrEqual(0);
    expect(b).toMatchObject({
      id: "b",
      image: "private-layout",
      firstFrame: "private-first",
      lastFrame: "private-last",
      priority: p.shots[1].priority,
      views: p.shots[1].views,
      memo: "private-note",
      lines: p.shots[1].lines,
      seed: p.shots[1].seed,
    });
    expect(b.camera).toContain("首尾构图");
    const shot = colabOneDramaPayload(
      plan,
      "draft",
      (k) => k,
      () => "",
    ).shots[2];
    expect(shot.visual_prompt).toContain(handoff.action);
    expect(shot.cast_image_names[0]).toBe("performer 2");
    expect(shot.cast_images[0]).toBe("private-profile-1");
    expect(shot.dialogues[0].speaker_name).toBe("performer 2");
    expect(shot.visual_prompt).toContain("Over the Shoulder");
    b.views!.role1.length = 0;
    c.camera = "改动结果";
    expect(p).toEqual(before);
  });
  it("allows an original silent scene with no cast and no images", () => {
    const p = colabOneDramaProject();
    const { plan, reply } = colabOneDramaDirectorPlan(p, {
      title: "雨",
      shots: [
        {
          kind: "cutaway",
          desc: "雨落在窗沿。",
          direction: {
            action: "Rain pours down.",
            ambience: "Water.",
            voices: [],
          },
        },
      ],
    });
    expect(plan.title).toBe("雨");
    expect(reply).toContain("1 镜");
    expect(plan.shots[0].direction?.action).toBe("Rain pours down.");
    expect(plan.shots[0].cast).toEqual([]);
    expect(plan.roles).toEqual([]);
    expect(p.shots).toEqual([]);
  });
  it("never accepts stale performer aliases or notes describing an incompatible camera", () => {
    const p = production();
    const edited = (change: Record<string, unknown>) =>
      colabOneDramaDirectorPlan(p, {
        shots: [
          previous[0],
          previous[1],
          {
            source_id: "c",
            desc: "顾航开口。",
            camera_name: "固定镜头",
            ...change,
          },
        ],
      }).plan.shots[2];
    expect(
      edited({ direction: { ...handoff, voices: [] } }).direction,
    ).toBeUndefined();
    expect(
      edited({
        camera_name: "过肩镜头",
        direction: { ...handoff, action: "Performer 1 waves.", voices: [] },
      }).direction,
    ).toBeUndefined();
  });
  it("rejects changes to locked shots, unknown cast, lost media, omitted and repeated IDs atomically", () => {
    const p = production(),
      before = structuredClone(p);
    const [a, b, c] = previous;
    const run = (...shots: unknown[]) =>
      colabOneDramaDirectorPlan(p, { shots });
    expect(() => run({ source_id: "a", desc: "换景" }, b, c)).toThrow(/锁定/);
    expect(() => run(a, b)).toThrow(/漏掉/);
    expect(() => run(a, { desc: "没有原镜编号" }, c)).toThrow(/编号/);
    expect(() => run(a, b, b, c)).toThrow(/编号/);
    expect(() => run(a, c, b)).toThrow(/编号/);
    expect(() => run(a, b, c, { source_id: "d", desc: "新镜" })).toThrow(
      /编号/,
    );
    expect(() => run(a, b, c, { unchanged: true })).toThrow(/沿用/);
    expect(() => run(a, { ...b, unchanged: "true" }, c)).toThrow(/沿用/);
    expect(() => run(a, { source_id: "b", lines: [{}] }, c)).toThrow(
      /台词格式/,
    );
    expect(() => run(a, { source_id: "b", kind: ["shot"] }, c)).toThrow(/类型/);
    expect(() => run(a, { source_id: "b", cast: ["外来角色"] }, c)).toThrow(
      /角色/,
    );
    expect(() =>
      run(a, { source_id: "b", lines: [{ who: "外来角色", text: "你好" }] }, c),
    ).toThrow(/角色/);
    expect(() =>
      run(a, { source_id: "b", kind: "card", cast: [], lines: [] }, c),
    ).toThrow(/首尾帧/);
    expect(() => run(null)).toThrow(/有效镜头/);
    expect(p).toEqual(before);
  });
});

it("allows the director to rescore an unchanged picture without changing locked scenes or H3 input", () => {
  const p = production();
  p.shots[1].music = { mood: "action", intensity: 3 };
  expect(
    colabOneDramaDirectorInput(p, "换成轻喜剧", []).current[1].music,
  ).toEqual(p.shots[1].music);
  const music = { mood: "playful", intensity: 2, brief: "Light strings" };
  const { plan } = colabOneDramaDirectorPlan(p, {
    shots: previous.map((row) => ({ ...row, music })),
  });
  expect(plan.shots[0].music).toBeUndefined();
  expect(plan.shots[1].music).toEqual(music);
  expect(p.shots[1].music?.mood).toBe("action");
  const before = colabOneDramaPayload(p, "draft", String, String);
  const after = colabOneDramaPayload(plan, "draft", String, String);
  expect(after.score).not.toEqual(before.score);
  expect(after).toEqual({ ...before, score: after.score });
});
