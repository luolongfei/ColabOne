import { describe, expect, it } from "vitest";
import {
  colabOneDramaDirection,
  colabOneDramaMatches,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
  colabOneDramaSnapshot,
  type ColabOneDramaShot,
} from "./colabOneShortDrama";
import {
  colabOneDramaClock,
  colabOneDramaFilterSheet,
  colabOneDramaProduction,
  colabOneDramaProductionCsv,
} from "./colabOneDramaProduction";

function fixture() {
  const plan = colabOneDramaProject();
  plan.roles = [
    {
      id: "a",
      name: "林",
      photos: ["a1", "a2"],
      photoLabels: { a2: "头部 / 正面" },
      intro: "",
      personality: "",
    },
    { id: "b", name: "夏", photos: ["b1"], intro: "", personality: "" },
  ];
  const two = colabOneDramaShot();
  Object.assign(two, {
    scene: "内景 客厅 夜",
    seconds: 6,
    cast: ["b"],
    desc: "夏看向林，两人同框。",
    views: { a: ["a2"] },
    lines: [{ id: "li", who: "a", text: "几点了？", mood: "轻声", keep: true }],
    take: 3,
    setup: { props: "黄铜钥匙", lens: "35 mm" },
  });
  const outside = colabOneDramaShot("cutaway");
  outside.scene = "外景 门廊 夜";
  outside.desc = "门口的灯灭了。";
  const back = colabOneDramaShot();
  back.scene = two.scene;
  back.seconds = 3;
  back.firstFrame = "first";
  back.lastFrame = "last";
  back.excludeCast = true;
  back.lines = [...two.lines];
  plan.shots = [two, outside, back, colabOneDramaShot("card")];
  function approve(shot: ColabOneDramaShot) {
    shot.direction = colabOneDramaDirection(shot, plan, {
      action: "One steady shot.",
      ambience: "Low room tone.",
      voices: shot.lines.map(() => "Hushed."),
    });
  }
  approve(two);
  approve(back);
  return { plan, two, outside, back };
}

describe("Production sheet", () => {
  it("only offers to prepare unlocked shots with a picture description or endpoint", () => {
    const { plan, two, back } = fixture();
    two.desc = "";
    two.locked = true;
    back.direction = undefined;
    plan.shots.push(colabOneDramaShot());
    expect(colabOneDramaProduction(plan)).toMatchObject({
      missing: 4,
      locked: 1,
      incomplete: 1,
      preparable: 2,
    });
  });
  it("keeps contiguous scene order, absolute time and silent cast through combined filters", () => {
    const { plan, two, back } = fixture();
    const before = colabOneDramaSnapshot(plan);
    two.review = "retain";
    back.review = "retake";
    back.memo = "补拍";
    expect(colabOneDramaMatches(plan, before)).toBe(true);
    const sheet = colabOneDramaProduction(plan);
    expect(sheet.scenes.map((scene) => scene.name)).toEqual([
      "内景 客厅 夜",
      "外景 门廊 夜",
      "内景 客厅 夜",
      "未标场次",
    ]);
    expect(sheet).toMatchObject({ seconds: 14, lines: 2, missing: 1 });
    const first = sheet.scenes[0].rows[0];
    expect(first).toMatchObject({
      index: 0,
      start: 0,
      cast: "夏、林",
      images: 2,
      issues: [],
      photos: ["夏 · 定妆照 1（自动）", "林 · 头部 / 正面（指定）"],
    });
    expect(
      colabOneDramaFilterSheet(sheet.scenes, "b", "all").visible[0].rows,
    ).toEqual([first]);
    const spoken = colabOneDramaFilterSheet(sheet.scenes, "a", "attention");
    expect(spoken.counts).toEqual({
      all: 2,
      attention: 1,
      retain: 1,
      retake: 1,
    });
    expect(spoken.visible).toHaveLength(1);
    expect(spoken.visible[0].rows[0]).toMatchObject({
      index: 2,
      start: 9,
      cast: "",
      voiceover: "林",
      images: 2,
      anchors: ["首帧", "尾帧"],
      issues: [],
    });
    expect(colabOneDramaClock(65)).toBe("01:05");
  });
  it("detects stale H3 notes and missing references without changing approved shots", () => {
    const { plan, two, back } = fixture();
    two.seconds = 1;
    two.desc = "";
    plan.roles[1].photos = [];
    back.lines = [{ ...back.lines[0], text: "" }];
    const snapshot = colabOneDramaSnapshot(plan);
    const sheet = colabOneDramaProduction(plan);
    expect(sheet.missing).toBe(3);
    const first = sheet.scenes[0].rows[0];
    expect(first.directionStatus).toBe("指令待更新");
    expect(first.direction).toBeUndefined();
    expect(first.issues).toEqual([
      "缺少画面描述",
      expect.stringMatching(/对白预计/),
      "夏 没有定妆参考",
    ]);
    expect(sheet.scenes[2].rows[0].issues).toEqual(["有空白台词"]);
    expect(colabOneDramaProductionCsv(plan)).not.toContain("One steady shot.");
    expect(colabOneDramaSnapshot(plan)).toEqual(snapshot);
  });
  it("checks the exact per-shot image budget against the rendering payload", () => {
    const { plan, two } = fixture();
    const photos = Array.from({ length: 10 }, (_, i) => "a" + (i + 1));
    plan.roles[0].photos = photos;
    two.firstFrame = "first";
    two.lastFrame = "last";
    two.image = "scene";
    two.views = { a: photos.slice(0, 5) };
    const output = colabOneDramaPayload(
      plan,
      "draft",
      (k) => k,
      () => "title",
    ).shots[0];
    const first = colabOneDramaProduction(plan).scenes[0].rows[0];
    expect(first.images).toBe(9);
    expect(first.photos).toHaveLength(output.cast_images.length);
    expect(first.anchors).toEqual(["首帧", "尾帧", "构图"]);
    expect(first.issues).toEqual([]);
    two.views.a.push("a6");
    expect(
      colabOneDramaProduction(plan).scenes[0].rows[0].issues.join(),
    ).toContain("9 张");
  });
  it("exports the whole sheet as BOM-prefixed CSV with shot boundaries, lens, continuity, quotes and escaped formulas", () => {
    const { plan, two, back } = fixture();
    two.title = "=1+1";
    two.memo = '摄影说"保留"\n画外音';
    two.continuity = " +SUM(2,3)";
    back.memo = "\t@TEST";
    back.review = "retake";
    const csv = colabOneDramaProductionCsv(plan);
    expect(csv.startsWith('\ufeff"片名"')).toBe(true);
    expect(csv.endsWith("\r\n")).toBe(true);
    for (const value of [
      "00:00:06:00",
      "00:00:09:00",
      "00:00:14:00",
      "林（轻声）　几点了？",
      "35 mm",
      "黄铜钥匙",
      '摄影说""保留""\n画外音',
      "'=1+1",
      "' +SUM(2,3)",
      "'\t@TEST",
      "待重拍",
      "头部 / 正面",
    ])
      expect(csv).toContain(value);
  });
});
