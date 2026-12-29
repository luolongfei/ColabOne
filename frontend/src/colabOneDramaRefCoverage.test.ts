import { describe, expect, it } from "vitest";
import {
  colabOneDramaProject,
  colabOneDramaShot,
  colabOneDramaPayload,
  colabOneDramaRefs,
  colabOneDramaMatches,
  colabOneDramaRefCoverage,
  colabOneDramaSnapshot,
  type ColabOneDramaPlan,
  type ColabOneDramaRole,
} from "./colabOneShortDrama";
import {
  colabOneDramaBoards,
  colabOneDramaBoardTasks,
  colabOneDramaApproveBoard,
  colabOneDramaSetBoard,
} from "./colabOneDramaBoards";

function fixture(count = 1) {
  const p = colabOneDramaProject();
  p.boards = colabOneDramaBoards();
  p.roles = Array.from({ length: count }, (_, i): ColabOneDramaRole => {
    const name = ["顾砚舟", "沈棠", "陈伯"][i] ?? "宾客" + i;
    const id = "r" + i;
    const labels = {
      front: "02-头部环绕/01-正面.png",
      other: "婚礼造型 / 头部环绕 / 右侧90度",
      prop: "头部环绕 / 右侧90度 手持礼盒",
      a: "头部环绕 / 左前45度",
      b: "02-头部环绕/08-向右前45度.png",
      left: "头部环绕 / 左侧90度",
      right: "02-头部环绕/07-向右侧90度.png",
      dup: "头部环绕 / 右侧90度",
      waist: "全身环绕 / 正面",
      outfit: "01-全身环绕/02-向左前45度.png",
      coat: "全身环绕 / 右前45度",
      rear: "全身环绕 / 正背",
      costume: "民国定妆 / 婚礼白西装肖像",
    };
    return {
      id,
      name,
      photos: Object.keys(labels).map((k) => id + k),
      photoLabels: Object.fromEntries(
        Object.entries(labels).map(([k, v]) => [id + k, v]),
      ),
      intro: "",
      personality: "",
    };
  });
  const s = colabOneDramaShot();
  s.cast = p.roles.map((r) => r.id);
  s.scene = "大堂 日";
  s.desc = "停在门边，听对方说完";
  p.shots = [s];
  return {
    p,
    s,
    refs: () => colabOneDramaRefs(s, p.roles, p).map((r) => r.photo),
    coverage: () => colabOneDramaRefCoverage(s, p.roles, p),
    render: () => colabOneDramaPayload(p, "draft", String, String).shots,
  };
}
function sign(p: ColabOneDramaPlan) {
  for (const i of colabOneDramaBoardTasks(p).keys()) {
    const task = () => colabOneDramaBoardTasks(p)[i];
    colabOneDramaSetBoard(p, task(), "board" + i);
    colabOneDramaApproveBoard(p, task());
  }
}

describe("按镜头分配身份参考", () => {
  it("手选同造型侧照算入已覆盖视角，换装和自动选择保持隔离", () => {
    const { p, s, coverage } = fixture();
    const label = p.roles[0].photoLabels!;
    label.r0front = "定妆/顾砚舟-炭灰西装-近半身肖像-a.webp";
    label.r0right = "定妆/顾砚舟-炭灰西装-向右前45度肖像-b.webp";
    s.desc = "顾砚舟向右转头";
    s.views = { r0: ["r0front", "r0right"] };
    expect(coverage().suggestions).toEqual([]);
    label.r0right = label.r0right.replace("炭灰西装", "婚礼西服");
    expect(coverage().suggestions).toHaveLength(1);
    delete s.views;
    s.priority.r0 = "r0front";
    expect(coverage().refs.map((a) => a.photo)).toEqual(["r0front"]);
  });
  it("保持日常镜头精简，忽略台词、上一镜和否定动作", () => {
    const { s, refs, coverage } = fixture(2);
    s.desc = "不转身，回答“把她抱起来”，两人互不遮挡";
    s.camera = "固定机位，不横移";
    s.lines = [
      { id: "l", who: "r0", text: "回头看！", keep: true, mood: "急切" },
    ];
    s.continuity = "接上一镜抱起后转身";
    s.memo = "遮挡太多";
    s.setup = { lighting: "右侧窗光" };
    expect(refs()).toEqual(["r0front", "r1front"]);
    expect(coverage()).toMatchObject({
      risks: [],
      suggestions: [],
      capacity: 8,
      used: 2,
    });
  });

  it("手指局部动作按人补同装体态，手选、否定动作和普通旧照片保持原样", () => {
    const { s, p, refs, coverage } = fixture(2);
    s.desc = "顾砚舟不许回头，沈棠不转身";
    expect(coverage().risks).toEqual([]);
    s.desc += "，沈棠攥紧衣角";
    expect(coverage().risks).toEqual(["手部动作"]);
    expect(refs()).toEqual(["r0front", "r1front", "r1outfit"]);
    expect(coverage().actors.map((a) => a.recommended)).toEqual([false, true]);
    s.views = { r1: ["r1front", "r1outfit"] };
    expect(coverage().actors[1]).toMatchObject({
      recommended: false,
      manual: true,
    });
    s.firstFrame = "head";
    delete s.views;
    expect(coverage().actors.map((a) => a.recommended)).toEqual([false, true]);
    delete s.autoPortraits;
    expect(coverage().actors.some((a) => a.recommended)).toBe(false);
    delete p.boards;
    expect(coverage().actors.some((a) => a.recommended)).toBe(false);
  });

  it("只为实际转头者补正确方向，H3 同步收到角度标识", () => {
    const { p, s, refs, coverage, render } = fixture(2);
    s.setup = { blocking: "顾砚舟向右转头，沈棠站定" };
    expect(refs()).toEqual(["r0front", "r1front", "r0right"]);
    expect(coverage().actors.map((a) => a.photos)).toEqual([
      ["r0front", "r0right"],
      ["r1front"],
    ]);
    expect(coverage().suggestions).toEqual([]);
    expect(coverage().refs).toEqual(colabOneDramaRefs(s, p.roles, p));
    sign(p);
    expect(coverage().actors.map((a) => a.recommended)).toEqual([true, false]);
    expect(render()[0]).toMatchObject({
      scene_image: "board1",
      cast_images: refs(),
      cast_image_views: [
        "frontal portrait",
        "frontal portrait",
        "right profile portrait",
      ],
    });
  });

  it("对逆光、遮挡和环绕运镜补前侧肖像，同一角度只用一次", () => {
    const { s, refs, coverage } = fixture(2);
    s.setup = {
      lighting: "右侧逆光",
      composition: "过肩镜头，两人短暂交错遮挡",
    };
    s.camera = "绕主体弧线移摄";
    expect(refs()).toEqual(["r0front", "r1front", "r0a", "r1a"]);
    expect(coverage().risks).toEqual(["逆光", "前后遮挡", "动态运镜"]);
    s.setup.angle = "右前45度";
    expect(refs()).toEqual(["r0front", "r1front", "r0b", "r1b"]);
  });

  it("区分动作方和视线目标，保留两人各自的方向", () => {
    const { s, refs } = fixture(2);
    s.desc = "顾砚舟向右转头望向沈棠";
    expect(refs()).toEqual(["r0front", "r1front", "r0right"]);
    s.desc += "，沈棠转向左侧";
    expect(refs()).toEqual(["r0front", "r1front", "r0right", "r1left"]);
  });

  it("已有锚点和优先图会占用角度，不用同角度的另一张凑数", () => {
    const { s, refs } = fixture();
    s.desc = "向右转身";
    s.firstFrame = "r0right";
    expect(refs()).toEqual(["r0front", "r0b"]);
    delete s.firstFrame;
    s.priority.r0 = "r0right";
    expect(refs()).toEqual(["r0right", "r0front"]);
  });

  it("抱起和接物时选无道具的同装全身照，转身时再补一张不同角度侧脸", () => {
    const { s, refs, coverage } = fixture(3);
    s.desc = "顾砚舟抱起沈棠，陈伯留在门外";
    expect(refs()).toEqual([
      "r0front",
      "r1front",
      "r2front",
      "r0outfit",
      "r1outfit",
    ]);
    s.desc = "顾砚舟抱起沈棠向右转身，陈伯留在门外";
    expect(refs()).toEqual([
      "r0front",
      "r1front",
      "r2front",
      "r0coat",
      "r1coat",
      "r0right",
      "r1right",
    ]);
    expect(coverage().suggestions).toEqual([]);
    s.desc = "两人站在门边";
    s.setup = {
      blockingBeat: "道具交接",
      initiator: "顾砚舟",
      recipient: "沈棠",
    };
    expect(refs()).toEqual([
      "r0front",
      "r1front",
      "r2front",
      "r0outfit",
      "r1outfit",
    ]);
  });

  it("锁定优先和手选，不混用未知造型、道具照和另一侧的照片", () => {
    const { p, s, coverage, refs } = fixture(2);
    s.desc = "两人向右转身";
    s.priority.r0 = "r0costume";
    s.views = { r1: ["r1front"] };
    expect(refs()).toEqual(["r0costume", "r1front"]);
    expect(coverage().suggestions).toEqual([
      "顾砚舟，建议补充同造型右侧脸照",
      "沈棠，已手动指定，建议核对同造型右侧脸照",
    ]);
    s.priority = {};
    p.roles[0].photos = ["r0front", "r0other", "r0prop", "r0left", "r0outfit"];
    expect(refs()).toEqual(["r0front", "r1front"]);
    s.views.r1.push("r1b");
    expect(coverage().actors[1]).toMatchObject({
      manual: true,
      photos: ["r1front", "r1b"],
      suggestion: "",
    });
  });

  it("构图、首尾帧和接拍只占用实际发送的图位", () => {
    const { p, s, render, refs, coverage } = fixture();
    s.desc = "向左转头";
    s.firstFrame = "r0left";
    s.lastFrame = "end";
    s.image = "composition";
    expect(coverage().capacity).toBe(6);
    expect(refs()).toEqual(["r0front", "r0a"]);
    p.shots.push({
      ...s,
      id: "s2",
      firstFrame: undefined,
      lastFrame: undefined,
      image: "",
      continueFrom: s.id,
    });
    const next = p.shots[1];
    expect(colabOneDramaRefCoverage(next, p.roles, p).capacity).toBe(8);
    sign(p);
    const [a, b] = render();
    expect(a).toMatchObject({
      start_keyframe: "r0left",
      end_keyframe: "end",
      scene_image: "composition",
      cast_images: refs(),
    });
    expect(b).toMatchObject({
      continue_previous: true,
      cast_images: ["r0front", "r0left"],
    });
    expect(b.scene_image).toBeUndefined();
    expect(colabOneDramaRefCoverage(next, p.roles, p).used).toBe(
      b.cast_images.length,
    );
  });

  it("同一图库照片被多位演员引用时保留各自身份，冲突的手选必须处理", () => {
    const { p, refs, s, render } = fixture(2);
    delete p.boards;
    p.roles[1].photos = ["r0front"];
    expect(refs().slice(0, 2)).toEqual(["r0a", "r0front"]);
    s.views = { r0: ["r0front"], r1: ["r0front"] };
    expect(render).toThrow(/重复/);
  });

  it("先保障每人首张和手选，最后才分配风险补图，超额不能静默删图", () => {
    const { p, s, coverage, refs, render } = fixture(4);
    s.desc = "沈棠在逆光下站定，陈伯向右转头";
    s.views = { r0: ["r0front", "r0a", "r0b", "r0rear"] };
    expect(refs()).toEqual([
      "r0front",
      "r1front",
      "r2front",
      "r3front",
      "r0a",
      "r0b",
      "r0rear",
      "r2right",
    ]);
    expect(coverage().suggestions[0]).toContain("沈棠，名额已满");
    s.views.r0.push("r0coat");
    expect(refs()).toHaveLength(8);
    expect(coverage().actors.every((a) => a.photos.length)).toBe(true);
    expect(coverage().actors.some((a) => a.recommended)).toBe(false);
    sign(p);
    expect(render()[0].cast_images).toEqual(refs());
    s.views.r0.push("r0costume");
    expect(render).toThrow(/9 张/);
    s.excludeCast = true;
    expect(coverage()).toMatchObject({
      risks: [],
      actors: [],
      suggestions: [],
      used: 0,
    });
  });

  it("已送角度标识影响出片匹配，未选照片标签和预审图不影响", () => {
    const { p, s, render } = fixture();
    s.desc = "转身";
    s.views = { r0: ["r0front", "r0a"] };
    delete p.boards;
    const before = colabOneDramaSnapshot(p);
    const view = render()[0].cast_image_views;
    p.roles[0].photoLabels!.r0coat = "全身环绕 / 正背";
    expect(colabOneDramaMatches(p, before)).toBe(true);
    p.roles[0].photoLabels!.r0a = "头部环绕 / 右前45度";
    expect(render()[0].cast_image_views).not.toEqual(view);
    expect(colabOneDramaMatches(p, before)).toBe(false);
  });
});
