import { describe, expect, it } from "vitest";
import {
  colabOneDramaAction,
  colabOneDramaActionFix,
  colabOneDramaActionIssues,
  colabOneDramaActionNotes,
  colabOneDramaFixOptions,
  colabOneDramaLineCue,
} from "./colabOneDramaAction";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import {
  colabOneDramaArrange,
  colabOneDramaDirection,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
  type ColabOneDramaPlan,
} from "./colabOneShortDrama";

function episode() {
  const plan = colabOneDramaProject();
  plan.roles = ["旁人", "星野", "林安"].map((name, i) => ({
    id: "r" + i,
    name,
    intro: "",
    personality: "",
    photos: [],
  }));
  const shot = colabOneDramaShot();
  shot.desc = "林安看向星野。";
  shot.cast = ["r2", "r1"];
  shot.lines = [
    { id: "l", who: "r2", text: "星野，趴下！", keep: true, mood: "急促" },
  ];
  plan.shots = [shot];
  const direction = {
    action: "Performer 3 shouts to performer 2 as the two turn.",
    ambience: "A sharp clap.",
    voices: ["Urgent."],
  };
  return { plan, shot, direction };
}
function submit(plan: ColabOneDramaPlan, pass: "draft" | "final" = "draft") {
  return colabOneDramaPayload(
    plan,
    pass,
    (k) => k,
    () => "",
  ).shots[0];
}
describe("Shot motion and prop continuity", () => {
  it("opens immediately only on a fast, first spoken command", () => {
    const { plan, shot, direction } = episode();
    shot.lines[0].text = "阿夏，趴下！";
    expect(colabOneDramaLineCue(shot)).toBe("start");
    expect(submit(plan).line_cue).toBe("start");
    shot.lines.unshift({ ...shot.lines[0], id: "blank", text: "  " });
    expect(submit(plan, "final").line_cue).toBe("start");
    shot.lines[0].text = "我们快走吧。";
    expect(submit(plan)).not.toHaveProperty("line_cue");
    shot.lines.shift();
    shot.setup!.pace = "自然";
    expect(submit(plan)).not.toHaveProperty("line_cue");
    shot.setup!.pace = "自动";
    shot.direction = colabOneDramaDirection(shot, plan, direction);
    Reflect.deleteProperty(shot, "setup");
    expect(submit(plan)).not.toHaveProperty("line_cue");
    shot.setup = { lineCue: "动作后说" };
    expect(submit(plan).line_cue).toBe("after");
    expect(submit(plan).visual_prompt).toBe(direction.action);
    shot.setup.lineCue = "起幅即说";
    expect(submit(plan).line_cue).toBe("start");
    shot.lines[0].text = " ";
    expect(submit(plan)).not.toHaveProperty("line_cue");
  });
  it("preserves explicitly directed first-line timing through scripts and project files", async () => {
    const { plan, shot } = episode();
    const entry = { desc: shot.desc, lines: shot.lines };
    plan.shots = colabOneDramaArrange(
      [
        { ...entry, setup: { lineCue: "动作后说" } },
        { ...entry, setup: { lineCue: "unsupported" } },
      ],
      plan.roles,
    );
    expect(plan.shots[1].setup?.lineCue).toBeUndefined();
    const { project } = await colabOneOpenDramaFile(
      colabOneDramaFile(plan, {}),
      new Set(),
      [],
    );
    expect(submit(project).line_cue).toBe("after");
    expect(project.shots[0].setup?.lineCue).toBe("动作后说");
  });
  it("reacts to an urgent cue as it starts, including handwritten shots and prepared English", () => {
    const { plan, shot, direction } = episode();
    expect(colabOneDramaAction(shot)).toMatchObject({
      urgent: true,
      drop: true,
      pace: "迅速",
    });
    expect(submit(plan).visual_prompt).toContain("0.6 seconds");
    shot.direction = colabOneDramaDirection(shot, plan, direction);
    const draft = submit(plan);
    expect(draft.visual_prompt).toContain("first warning syllable");
    expect(draft.visual_prompt).toContain(direction.action);
    expect(draft.visual_prompt).toMatch(/^[ -~]+$/);
    expect(draft.dialogues[0].text_primary).toBe("星野，趴下！");
    expect(draft).toEqual(submit(plan, "final"));
  });
  it("respects manual pacing and separates camera speed from actor speed", () => {
    const { plan, shot, direction } = episode();
    shot.lines = [];
    shot.camera = "慢动作推轨";
    shot.desc = "镜头缓缓推近，两人卧倒。";
    shot.direction = colabOneDramaDirection(shot, plan, {
      ...direction,
      action: "Two people dive for cover. No slow motion.",
      voices: [],
    });
    expect(colabOneDramaAction(shot).pace).toBe("迅速");
    shot.setup!.pace = "自然";
    expect(submit(plan).visual_prompt).toContain("natural real-time");
    expect(submit(plan).visual_prompt).not.toContain("0.6");
    shot.setup!.pace = "舒缓";
    expect(submit(plan).visual_prompt).toContain("unhurried");
    expect(colabOneDramaDirection(shot, plan)).toEqual(shot.direction);
    shot.setup!.pace = "自动";
    delete shot.direction;
    shot.desc = "她慢慢趴下，伸手去够床底的东西。";
    expect(colabOneDramaAction(shot).pace).toBe("自然");
    shot.desc = "他们小心翼翼地挪开。";
    expect(colabOneDramaAction(shot).urgent).toBe(false);
    shot.desc = "她说不要趴下。";
    expect(colabOneDramaAction(shot).urgent).toBe(false);
    shot.desc = "手持镜头缓缓接近，他没有举枪还击，只是说“放下手枪”。";
    expect(colabOneDramaAction(shot)).toMatchObject({
      urgent: false,
      handheld: false,
    });
    shot.desc = "Both dive for cover without slow motion.";
    expect(colabOneDramaAction(shot).pace).toBe("迅速");
  });
  it.each([
    "他握住奖杯",
    "她右手捧着花",
    "他持枪还击",
    "他还击",
    "他从容举伞",
    "她拿一枝玫瑰",
    "She draws a pistol.",
  ])("tracks a held prop in %s", (desc) => {
    const shot = { ...colabOneDramaShot(), desc };
    expect(colabOneDramaAction(shot).handheld).toBe(true);
    expect(colabOneDramaActionNotes(shot, [])).toContain("same hand");
  });
  it.each([
    "星野双手垂下，林安右手由下托住星野左手，掌心有一道血痕。",
    "左手指尖将手枪收回右手袖口。",
    "林安右手从钱包抽出一叠纸钞。",
    "星野双手放下花束，林安说“右手拿好手枪”。",
  ])("leaves ambiguous hand beats to the approved action in %s", (note) => {
    const { plan, shot, direction } = episode();
    shot.setup = { propContinuity: note };
    shot.direction = colabOneDramaDirection(shot, plan, direction);
    const prompt = submit(plan).visual_prompt;
    expect(prompt).toContain(direction.action);
    expect(prompt).toContain("natural occlusion");
    expect(prompt).not.toMatch(
      /scripted prop|visible in the same hand|Match .*hand/,
    );
  });
  it("transfers only the declared object and keeps the container separate", () => {
    const { plan, shot, direction } = episode();
    shot.setup = {
      propContinuity: "星野左手托住钱包，星野右手取出纸钞。林安左手接稳。",
      blockingBeat: "道具交接",
      initiator: "星野",
      recipient: "林安",
    };
    shot.direction = colabOneDramaDirection(shot, plan, direction);
    const prompt = submit(plan).visual_prompt;
    expect(prompt).toContain("performer 2, wallet, left hand");
    expect(prompt).toContain("performer 2, banknotes, right hand");
    expect(prompt).toContain("Other items keep their owners");
    expect(prompt).not.toContain("single prop");
  });
  it("keeps other cast, offscreen commands and unrelated prop mentions out of the action", () => {
    const { shot, plan, direction } = episode();
    shot.desc = "她听见枪声，抬手看向窗外。";
    shot.continuity = "上一镜，旁人右手拿枪。";
    expect(colabOneDramaAction(shot).handheld).toBe(false);
    shot.excludeCast = true;
    shot.direction = colabOneDramaDirection(shot, plan, direction);
    expect(colabOneDramaAction(shot)).toMatchObject({
      handheld: false,
      urgent: false,
      drop: false,
    });
    expect(submit(plan).visual_prompt).not.toMatch(
      /same hand|0\.6|performer 1/i,
    );
    const card = colabOneDramaShot("card");
    colabOneDramaActionFix(card, colabOneDramaFixOptions);
    expect(card.setup).toBeUndefined();
    expect(colabOneDramaActionNotes(card, [])).toBe("");
  });
  it("preserves existing English and legacy cache until the director opts into retake changes", async () => {
    const { shot, plan, direction } = episode();
    Reflect.deleteProperty(shot, "setup");
    shot.direction = colabOneDramaDirection(shot, plan, direction);
    const cached = submit(plan);
    expect(cached.visual_prompt).toBe(direction.action);
    const oldFile = await colabOneOpenDramaFile(
      colabOneDramaFile(plan, {}),
      new Set(),
      [],
    );
    expect(submit(oldFile.project)).toEqual(cached);
    shot.memo = "private review notes";
    colabOneDramaActionFix(shot, ["private review notes"]);
    expect(submit(plan)).toEqual(cached);
    colabOneDramaActionFix(shot, ["道具穿帮", "动作太慢", "动作太慢"]);
    colabOneDramaActionFix(shot, ["道具穿帮", "走位不对", "invalid issue"]);
    expect(colabOneDramaActionIssues(shot)).toEqual([
      "动作太慢",
      "道具穿帮",
      "走位不对",
    ]);
    shot.setup = { ...shot.setup, propContinuity: "星野右手握着黑色手枪" };
    expect(shot.setup?.pace).toBe("迅速");
    expect(colabOneDramaDirection(shot, plan)).toEqual(shot.direction);
    const updated = submit(plan);
    expect(updated.visual_prompt).toContain(
      "performer 2, black pistol, right hand",
    );
    expect(updated.visual_prompt).toContain("Ignore incidental objects");
    expect(updated.visual_prompt).not.toMatch(
      /private|invalid|[\u3400-\u9fff]/,
    );
    expect(updated.dialogues).toEqual(cached.dialogues);
    const { project } = await colabOneOpenDramaFile(
      colabOneDramaFile(plan, {}),
      new Set(),
      [],
    );
    expect(project.shots[0].setup).toEqual(shot.setup);
    expect(submit(project)).toEqual(updated);
    shot.desc = "他们走开。";
    expect(colabOneDramaDirection(shot, plan)).toBeUndefined();
  });
  it("keeps blocking clear and constrains all notes to the H3 text budget", () => {
    const { shot, plan, direction } = episode();
    shot.lines[0].text = "你好。";
    colabOneDramaActionFix(shot, colabOneDramaFixOptions);
    shot.setup!.propContinuity = "blue cup " + "a".repeat(171);
    shot.direction = colabOneDramaDirection(shot, plan, {
      ...direction,
      action: "A".repeat(3000),
    });
    const fallback = submit(plan).visual_prompt;
    expect(fallback).toContain("initiator acts first");
    expect(fallback).toContain("recipient reacts on contact");
    expect(fallback).toContain("Only the speaker");
    expect(fallback).toContain("occlusion");
    expect(fallback.length).toBeLessThanOrEqual(4000);
    Object.assign(shot.setup!, {
      blockingBeat: "道具交接",
      initiator: "星野",
      recipient: "林安",
    });
    const beat = submit(plan).visual_prompt;
    expect(beat).toMatch(/performer 2/i);
    expect(beat).toMatch(/performer 3/i);
    expect(beat.length).toBeLessThanOrEqual(4000);
    expect(colabOneDramaDirection(shot, plan)).toEqual(shot.direction);
  });
  it("uses only selected actors in handwritten beats and never performs a prop release from a line", () => {
    const { shot, plan } = episode();
    shot.lines[0].text = "把东西放下！";
    const plain = submit(plan).visual_prompt;
    expect(plain).not.toMatch(/releases|withdraws|lowers|0\.6|0\.7/);
    Object.assign(shot.setup!, {
      blockingBeat: "道具交接",
      initiator: "星野",
      recipient: "林安",
    });
    expect(submit(plan).visual_prompt).toContain("递出者星野，接取者林安");
    shot.setup!.recipient = "旁人";
    expect(submit(plan).visual_prompt).not.toContain("旁人");
    shot.setup!.recipient = "星野";
    expect(submit(plan).visual_prompt).not.toContain("接取者星野");
    shot.excludeCast = true;
    expect(submit(plan).visual_prompt).not.toContain("递出者");
  });
  it("accepts only named beats, current cast and exact source options from automatic direction", () => {
    const { plan } = episode();
    const setup = {
      pace: "自动",
      blockingBeat: "道具交接",
      initiator: "星野",
      recipient: "林安",
    };
    const entry = { desc: "星野递出一束花。", cast: ["r1", "r2"], setup };
    const [valid, single, extras, stale, invalid, empty, misplaced] =
      colabOneDramaArrange(
        [
          entry,
          { ...entry, setup: { ...setup, blockingBeat: "放下道具" } },
          {
            ...entry,
            setup: {
              ...setup,
              blockingBeat: "紧急避险",
              initiator: "画外人物",
              recipient: "现场全员",
            },
          },
          {
            ...entry,
            setup: { ...setup, initiator: "旁人", recipient: "未知" },
          },
          { ...entry, setup: { ...setup, blockingBeat: "道具交接还击" } },
          { ...entry, kind: "cutaway" },
          {
            ...entry,
            setup: { ...setup, initiator: "现场全员", recipient: "画外来物" },
          },
        ],
        plan.roles,
      );
    expect(valid.setup).toEqual(setup);
    expect(single.setup).not.toHaveProperty("recipient");
    expect(extras.setup).toMatchObject({
      initiator: "画外人物",
      recipient: "现场全员",
    });
    expect(stale.setup).toEqual({ pace: "自动", blockingBeat: "道具交接" });
    expect(invalid.setup).toEqual({ pace: "自动" });
    expect(empty.setup).toEqual({ pace: "自动" });
    expect(misplaced.setup).toEqual({ pace: "自动", blockingBeat: "道具交接" });
  });
  it("accepts only known pace choices from automatic direction, never review or arbitrary markup", () => {
    const shots = colabOneDramaArrange(
      [
        {
          desc: "一杯水。",
          setup: { pace: "舒缓", propContinuity: "白色水杯" },
        },
        {
          desc: "室内。",
          setup: {
            pace: "bad",
            retakeIssues: "走位不对",
            propContinuity: "<S>performer 8<E>",
          },
        },
      ],
      [],
    );
    expect(shots[0].setup).toEqual({
      pace: "舒缓",
      propContinuity: "白色水杯",
    });
    expect(shots[1].setup?.pace).toEqual("自动");
    expect(shots[1].setup?.retakeIssues).toBeUndefined();
    expect(colabOneDramaActionNotes(shots[1], [])).not.toMatch(
      /<|>|performer 8/,
    );
  });
  it("keeps editable cinematography in the plan and compiles it into the actual H3 request", () => {
    const plan = colabOneDramaProject();
    const setup = {
      angle: "腰平机位",
      lens: "35 mm",
      composition: "三分法构图",
      focus: "跟焦",
      lighting: "侧逆光",
      blocking: "主体从左向右移动",
      props: "蓝色上衣",
    };
    plan.shots = colabOneDramaArrange(
      [
        {
          desc: "旅客沿站台前行。",
          camera: "平行跟拍",
          setup: {
            ...setup,
            cameraGuide: "按原文",
            retakeIssues: "动作太慢",
          },
        },
      ],
      [],
    );
    expect(plan.shots[0].setup).toEqual({ ...setup, pace: "自动" });
    const actual = submit(plan).visual_prompt;
    expect(actual).toContain("主体从左向右移动");
    expect(actual).toContain("waist height, 35 mm, rule of thirds");
    expect(actual).toContain("rear three-quarter light");
    expect(actual).toContain("Follow focus");
  });
});
