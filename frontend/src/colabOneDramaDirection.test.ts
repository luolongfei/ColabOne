import { describe, it, expect } from "vitest";
import {
  colabOneDramaCastInfo,
  colabOneDramaDirectionInput,
} from "./colabOneDramaDirection";
import {
  colabOneDramaDirection,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
  type ColabOneDramaRole,
} from "./colabOneShortDrama";

const roles: ColabOneDramaRole[] = ["甲", "乙", "丙"].map((name, i) => ({
  id: "r" + i,
  name,
  intro: name + "穿深蓝大衣",
  personality: "音色偏低，语速慢",
  photos: ["private-portrait-" + i, "private-profile-" + i],
  photoLabels: {
    ["private-portrait-" + i]: "private-folder/选定肖像",
    ["private-profile-" + i]: "private-folder/头部环绕 / 左侧90度",
  },
}));

function episode() {
  const plan = colabOneDramaProject();
  plan.roles = roles;
  const shot = colabOneDramaShot();
  shot.desc = "丙站在门边，乙把钥匙推到桌角。";
  shot.scene = "内景 前厅 夜";
  shot.camera = "慢速推轨";
  shot.frame = "中近景";
  shot.setup = { lens: "35 mm", lighting: "右侧暖光", blocking: "丙停在左侧" };
  shot.lines = [
    { id: "l1", who: "r1", text: "是你吗？", mood: "迟疑", keep: true },
  ];
  shot.cast = ["r2"];
  shot.views = { r2: ["private-profile-2", "private-portrait-2"] };
  shot.firstFrame = "private-first";
  shot.lastFrame = "private-last";
  shot.image = "private-composition";
  shot.memo = "private-review";
  plan.shots = [
    {
      ...colabOneDramaShot(),
      desc: "门被推开。",
      continuity: "钥匙握在右手。",
    },
    shot,
    { ...colabOneDramaShot(), desc: "丙转身。", scene: "外景 走廊 夜" },
  ];
  return { plan, shot };
}

describe("Short drama shooting notes", () => {
  it("keeps global performer aliases and the actual H3 picture order even when a silent actor is first", () => {
    const { plan, shot } = episode();
    const before = structuredClone(plan);
    const cast = colabOneDramaCastInfo(plan.roles);
    expect(cast.map((r) => r.alias)).toEqual([
      "performer 1",
      "performer 2",
      "performer 3",
    ]);
    const request = colabOneDramaDirectionInput(plan, shot);
    expect(request.cast).toEqual(cast.slice(1));
    expect(request.dialogue).toMatchObject([
      { alias: "performer 2", speaker: "乙", text: "是你吗？", mood: "迟疑" },
    ]);
    expect(request.references.slice(0, 4)).toEqual([
      { number: 1, purpose: "first frame" },
      { number: 2, purpose: "last frame" },
      { number: 3, purpose: "composition" },
      {
        number: 4,
        purpose: "identity",
        alias: "performer 3",
        view: "left profile portrait",
      },
    ]);
    expect(request).toMatchObject({
      setup: shot.setup,
      scene: shot.scene,
      camera: shot.camera,
      framing: shot.frame,
      description: shot.desc,
      previous: "门被推开。",
      previous_continuity: "钥匙握在右手。",
      next: "丙转身。",
      next_scene: "外景 走廊 夜",
    });
    expect(JSON.stringify([request, cast])).not.toContain("private-");
    expect(plan).toEqual(before);
    shot.direction = colabOneDramaDirection(shot, plan, {
      action:
        "At the door, performer 3 watches performer 2 slide a key across the table.",
      ambience: "A key slides over wood.",
      voices: ["Low and hesitant."],
    });
    const result = colabOneDramaPayload(
      plan,
      "draft",
      (id) => id,
      () => "",
    ).shots[1];
    expect(request.references.slice(3).map((r) => r.alias)).toEqual(
      result.cast_image_names,
    );
    expect(request.references.slice(3).map((r) => r.view)).toEqual(
      result.cast_image_views,
    );
    expect(result.dialogues[0].speaker_name).toEqual(request.dialogue[0].alias);
    expect(result.dialogues[0].text_primary).toBe("是你吗？");
  });

  it("keeps the voice of a hidden performer without sending portraits or making actors appear", () => {
    const { plan, shot } = episode();
    shot.excludeCast = true;
    delete shot.firstFrame;
    shot.image = "";
    const request = colabOneDramaDirectionInput(plan, shot);
    expect(request.cast).toEqual([]);
    expect(request.references).toEqual([{ number: 1, purpose: "last frame" }]);
    expect(request.offscreen).toBe(true);
    expect(request.dialogue[0]).toMatchObject({
      alias: "performer 2",
      offscreen_profile: roles[1].personality,
    });
    expect(JSON.stringify(request)).not.toContain("深蓝大衣");
  });

  it("directs from current action cues and checks props only across shared scene and cast", () => {
    const { plan, shot } = episode();
    const [prev, , next] = plan.shots;
    prev.scene = shot.scene;
    prev.cast = next.cast = ["r2"];
    prev.setup = { props: "桌边的钥匙", propContinuity: "丙左手握钥匙" };
    next.setup = { props: "丙拿伞" };
    shot.setup = {
      pace: "自动",
      propContinuity: "丙左手把钥匙交给乙",
      blockingBeat: "道具交接",
      initiator: "丙",
      recipient: "乙",
      retakeIssues: "道具穿帮、走位不对",
    };
    shot.lines[0].text = "快趴下！";
    expect(colabOneDramaDirectionInput(plan, shot)).toMatchObject({
      action_hint: { pace: "迅速", drop: true, handheld: true },
      setup: shot.setup,
      previous_props: "丙左手握钥匙",
      next_props: undefined,
    });
    prev.cast = ["r0"];
    next.scene = shot.scene;
    shot.setup.pace = "自然";
    expect(colabOneDramaDirectionInput(plan, shot)).toMatchObject({
      action_hint: { pace: "自然" },
      previous_props: undefined,
      next_props: "丙拿伞",
    });
    shot.excludeCast = true;
    const hidden = colabOneDramaDirectionInput(plan, shot);
    expect(hidden.next_props).toBeUndefined();
    expect(hidden.setup).not.toHaveProperty("blockingBeat");
    expect(hidden.setup).not.toHaveProperty("recipient");
    expect(hidden.setup).not.toHaveProperty("initiator");
  });

  it("drops stale actor labels after a cast edit and ignores a disabled beat", () => {
    const { plan, shot } = episode();
    shot.setup = { blockingBeat: "道具交接", initiator: "丙", recipient: "乙" };
    shot.cast = [];
    expect(colabOneDramaDirectionInput(plan, shot).setup).toEqual({
      blockingBeat: "道具交接",
      recipient: "乙",
    });
    shot.setup.blockingBeat = "不套用";
    expect(colabOneDramaDirectionInput(plan, shot).setup).toEqual({});
  });

  it("keeps an empty cutaway free of absent actors and unrelated context", () => {
    const { plan } = episode();
    const shot = colabOneDramaShot("cutaway");
    const request = colabOneDramaDirectionInput(plan, shot);
    expect(request.cast).toEqual([]);
    expect(request.references).toEqual([]);
    expect(request.previous).toBeUndefined();
    expect(request.next).toBeUndefined();
    expect(request.dialogue).toEqual([]);
  });
});
