import { describe, expect, it } from "vitest";
import {
  colabOneDramaProject,
  colabOneDramaShot,
  colabOneDramaRefs,
  colabOneDramaMinimumRefs,
  colabOneDramaDirection,
  colabOneDramaPayload,
  colabOneDramaMatches,
  colabOneDramaSnapshot,
  colabOneDramaParse,
  type ColabOneDramaRole,
} from "./colabOneShortDrama";
import {
  colabOneDramaAutoViews,
  colabOneDramaNeutralViews,
  colabOneDramaPhotoRisk,
  colabOneDramaViewHint,
} from "./colabOneDramaViews";
import {
  colabOneDramaRepeatedStills,
  colabOneDramaUsePortraits,
} from "./colabOneDramaStills";
import {
  colabOneDramaPhotoLabel,
  colabOneDramaReplaceCostume,
} from "./colabOneDramaFolders";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import {
  colabOneDramaUseCamera,
  colabOneDramaCameras,
} from "./colabOneDramaCameras";

function example() {
  const p = colabOneDramaProject();
  p.roles = ["林安", "小米", "小明", "安然"].map(
    (name, i): ColabOneDramaRole => {
      const labels = [
        "原始定妆 / 选定肖像",
        "全身环绕 / 左前45度",
        "头部环绕 / 正面",
        "头部环绕 / 左侧90度",
        "头部环绕 / 正背",
        "表情 / 双眼轻闭",
        "身体细节 / 手背",
        "全身环绕 / 正背",
        "全身环绕 / 正面",
        "表情 / 自然张口",
      ];
      const photos = labels.map((_, j) => "pic" + i + j);
      return {
        name,
        id: "r" + i,
        photos,
        photoLabels: Object.fromEntries(photos.map((k, j) => [k, labels[j]])),
        intro: "",
        personality: "",
      };
    },
  );
  const shot = colabOneDramaShot();
  shot.cast = p.roles.map((r) => r.id);
  shot.lines = [
    { id: "ln", who: "r0", text: "开门！", mood: "急切", keep: true },
  ];
  shot.desc = "林安抬起相机，屏幕里闪过一张陌生人的背影。";
  p.shots = [shot];
  const render = () =>
    colabOneDramaPayload(
      p,
      "draft",
      (x) => x,
      () => "",
    ).shots[0];
  return { p, shot, render };
}
describe("Director photo selection and continuity", () => {
  it("uses neutral portraits and full-body angles for a prop shot without changing the role library", () => {
    const { p, shot, render } = example();
    const r = p.roles[0];
    const extra = [
      "原始定妆 / 全身造型",
      "全身环绕 / 正面手持道具",
      "头部环绕 / 右前45度",
      "头部环绕 / 左前45度",
      "头部环绕 / 右侧90度",
      "全身环绕 / 左侧90度",
      "全身环绕 / 右前45度",
      "全身环绕 / 右侧90度",
    ];
    extra.forEach((label, i) => {
      r.photos.push("extra" + i);
      r.photoLabels!["extra" + i] = label;
    });
    shot.cast = [r.id];
    const before = colabOneDramaSnapshot(p);
    const req = render();
    expect(req.cast_images.slice(0, 2)).toEqual(["pic02", "pic08"]);
    expect(req.cast_images).toHaveLength(9);
    expect(req.cast_image_views?.slice(0, 2)).toEqual([
      "frontal portrait",
      "frontal full body and wardrobe",
    ]);
    expect(req.cast_images).toEqual(
      colabOneDramaNeutralViews(shot, r).slice(0, 9),
    );
    for (const key of req.cast_images) {
      expect(r.photoLabels![key]).toMatch(/环绕/);
      expect(colabOneDramaPhotoRisk(r.photoLabels![key])).toBe(false);
    }
    expect(p.roles).toEqual(before.roles);
    expect(shot.views).toBeUndefined();
    expect(shot.priority).toEqual({});
  });
  it("defaults to neutral portraits on new dialogue but preserves older take allocations", () => {
    const { p, shot } = example();
    const first = () => colabOneDramaRefs(shot, p.roles)[0]?.photo;
    shot.desc = "林安在门前等人。";
    expect(first()).toBe("pic02");
    delete shot.autoPortraits;
    expect(first()).toBe("pic00");
    shot.lines[0].text = "快趴下！";
    expect(first()).toBe("pic02");
    delete shot.setup;
    shot.direction = colabOneDramaDirection(shot, p, {
      action: "They dive for cover.",
      ambience: "Street noise.",
      voices: ["Urgent."],
    });
    expect(shot.direction?.source).toBeTruthy();
    expect(first()).toBe("pic00");
    shot.setup = { pace: "自动" };
    expect(first()).toBe("pic02");
    delete shot.direction;
    shot.lines[0].text = "有人吗？";
    shot.setup = { pace: "迅速" };
    expect(first()).toBe("pic02");
    shot.setup = { propContinuity: "钥匙始终留在左手" };
    expect(first()).toBe("pic02");
    shot.setup = { retakeIssues: "道具穿帮" };
    expect(first()).toBe("pic02");
    shot.setup = { pace: "舒缓" };
    expect(first()).toBe("pic00");
  });
  it("separates a rainy street still from identity in dialogue, rehearsals and returning shots", async () => {
    const { p, shot, render } = example();
    const r = p.roles[0];
    shot.cast = [r.id];
    shot.desc = "后排座位上，他侧过脸询问。";
    shot.lines[0].text = "一直在看什么？";
    r.photoLabels!.pic00 = "00-原始定妆/01-顾砚舟-雨夜短寸-选定肖像.png";
    r.photoLabels!.pic02 = "02-头部环绕/01-正面.png";
    r.photoLabels!.pic03 = "02-头部环绕/02-左前45度.png";
    expect(colabOneDramaPhotoRisk("正面全身 手扶车门.png")).toBe(true);
    expect(render().cast_images).toEqual(["pic02", "pic03"]);
    shot.continuity = "保持坐姿";
    shot.setup = { propContinuity: "车门已经关好" };
    expect(render().cast_images).toEqual(["pic02", "pic03"]);
    shot.continuity = "";
    shot.motion = { key: "mock", label: "预演", enabled: true, source: "mock" };
    expect(colabOneDramaRefs(shot, p.roles).map((r) => r.photo)).toEqual([
      "pic02",
      "pic03",
    ]);
    delete shot.motion;
    delete shot.setup;
    const old = { ...shot, id: "legacy" };
    delete old.autoPortraits;
    p.shots.push(old);
    const photos = Object.fromEntries(
      p.roles.flatMap((r) =>
        r.photos.map((k) => [k, "data:image/png;base64,AA=="]),
      ),
    );
    const { project } = await colabOneOpenDramaFile(
      colabOneDramaFile(p, photos),
      new Set(),
      [],
    );
    expect(project.shots.map((s) => s.autoPortraits)).toEqual([
      true,
      undefined,
    ]);
    const [first, second] = project.shots.map(
      (s) => colabOneDramaRefs(s, project.roles)[0].photo,
    );
    expect(first).toBe(project.roles[0].photos[2]);
    expect(second).toBe(project.roles[0].photos[0]);
  });
  it("flags only repeated actual cast inputs and swaps just the selected still on eligible shots", () => {
    const { p, shot } = example();
    const [r, r2] = p.roles;
    delete shot.autoPortraits;
    const make = () => ({
      ...colabOneDramaShot(),
      cast: [r.id, r2.id],
      views: { r0: ["pic00", "pic02", "pic03"], r1: ["pic12"] },
      priority: { r0: "pic00" },
      firstFrame: "key",
    });
    p.shots = [
      make(),
      make(),
      { ...make(), locked: true },
      { ...make(), review: "retain" },
      { ...make(), excludeCast: true },
      { ...make(), firstFrame: "pic00" },
    ];
    for (const sh of p.shots) delete sh.autoPortraits;
    const before = colabOneDramaSnapshot(p);
    const [issue] = colabOneDramaRepeatedStills(p);
    expect(issue.indices).toEqual([0, 1, 2, 3]);
    expect(issue.manual).toEqual(issue.indices);
    expect(issue.changes.map((c) => c.index)).toEqual([0, 1]);
    expect(p.shots).toEqual(before.shots);
    colabOneDramaUsePortraits(p, issue);
    expect(p.shots.slice(2)).toEqual(before.shots.slice(2));
    expect(p.roles).toEqual(before.roles);
    for (const s of p.shots.slice(0, 2)) {
      expect(s.firstFrame).toBe("key");
      expect(s.priority.r0).toBeUndefined();
      expect(s.views).toEqual({ r0: ["pic02", "pic03"], r1: ["pic12"] });
    }
    expect(colabOneDramaRepeatedStills(p)[0].changes).toEqual([]);
  });
  it("replaces repeated automatic defaults without taking slots from pinned actors", () => {
    const { p, shot } = example();
    shot.desc = "两人聊着天。";
    shot.cast = ["r0", "r1"];
    shot.firstFrame = "pic02";
    shot.image = "scene";
    delete shot.autoPortraits;
    shot.views = { r1: ["pic12", "pic13", "pic11", "pic14", "pic16", "pic17"] };
    p.shots = [shot, structuredClone(shot)];
    const [issue] = colabOneDramaRepeatedStills(p);
    expect(issue.manual).toEqual([]);
    colabOneDramaUsePortraits(p, issue);
    for (const s of p.shots) {
      expect(s.views?.r0).toEqual(["pic03"]);
      expect(colabOneDramaMinimumRefs(s, p.roles)).toBe(9);
    }
    expect(colabOneDramaRepeatedStills(p)).toEqual([]);
  });
  it("honors even an original pinned pose, while automatic additions avoid props and reserved frames", () => {
    const { p, shot, render } = example();
    shot.cast = ["r0"];
    shot.priority.r0 = "pic00";
    shot.image = "pic08";
    shot.firstFrame = "pic03";
    shot.lastFrame = "pic01";
    expect(colabOneDramaNeutralViews(shot, p.roles[0])).toEqual(["pic02"]);
    expect(render().cast_images).toEqual(["pic00", "pic02"]);
    shot.views = { r0: ["pic06", "pic00"] };
    expect(render().cast_images).toEqual(["pic06", "pic00"]);
  });
  it("falls back to available identities when standard angles are missing", () => {
    const { p, shot } = example();
    const r = p.roles[0];
    r.photos = ["a", "b"];
    r.photoLabels = { a: "原始定妆 / 选定肖像", b: "外景剧照" };
    expect(colabOneDramaNeutralViews(shot, r)).toEqual([]);
    expect(colabOneDramaAutoViews(shot, r)).toEqual(["a"]);
    shot.image = "a";
    expect(colabOneDramaAutoViews(shot, r)).toEqual(["b"]);
    shot.image = "";
    r.photoLabels.b = "个人照片";
    expect(colabOneDramaAutoViews(shot, r)).toEqual(["b"]);
    delete r.photoLabels;
    expect(colabOneDramaAutoViews(shot, r)).toEqual(["a", "b"]);
    expect(colabOneDramaPhotoRisk("全身环绕 / 正面 无道具 无遮挡")).toBe(false);
    expect(colabOneDramaPhotoRisk("profile holding a book")).toBe(true);
    expect(colabOneDramaPhotoRisk("full body without props")).toBe(false);
  });
  it("reserves one priority and another clear portrait per person, and ignores a bystander's back in a prop", () => {
    const { p, shot, render } = example();
    shot.frame = "侧面全景";
    shot.priority = Object.fromEntries(p.roles.map((r) => [r.id, r.photos[1]]));
    const req = render();
    expect(req.cast_images.slice(0, 8)).toEqual([
      ...p.roles.map((r) => r.photos[1]),
      ...p.roles.map((r) => r.photos[2]),
    ]);
    expect(req.cast_image_views).toHaveLength(9);
    expect(req.cast_image_views?.some((v) => v.includes("rear"))).toBe(false);
    expect(req.start_keyframe).toBe("");
    expect(req.end_keyframe).toBeUndefined();
    expect(colabOneDramaViewHint("unrelated personal filename")).toBe("");
  });
  it("preserves manual choices, reserves anchors, and refuses to silently discard a selected view", () => {
    const { p, shot, render } = example();
    shot.firstFrame = "room";
    shot.lastFrame = "street";
    shot.image = "layout";
    shot.views = { r0: ["pic05", "pic06", "pic04"] };
    expect(colabOneDramaMinimumRefs(shot, p.roles)).toBe(9);
    const req = render();
    expect(req.cast_images).toEqual([
      "pic05",
      "pic12",
      "pic22",
      "pic32",
      "pic06",
      "pic04",
    ]);
    expect(req.cast_image_names.filter((n) => n === "林安")).toHaveLength(3);
    shot.views.r0.push("pic01");
    expect(() => render()).toThrow(/9 张/);
    shot.excludeCast = true;
    expect(render().cast_images).toEqual([]);
    expect(colabOneDramaMinimumRefs(shot, p.roles)).toBe(3);
  });
  it("keeps all production choices in portable files, and retires only missing photos on a costume change", async () => {
    const { p, shot } = example();
    const photos = Object.fromEntries(
      p.roles
        .flatMap((r) => r.photos)
        .map((k) => [k, "data:image/png;base64,AA=="]),
    );
    shot.views = { r0: ["pic04", "pic02"] };
    shot.setup = {
      lens: "50 mm",
      blocking: "林安在门外，小米在门内。",
      props: "胸袋露出信封",
    };
    shot.review = "retake";
    shot.memo = "低头动作慢半拍";
    const { project } = await colabOneOpenDramaFile(
      colabOneDramaFile(p, photos),
      new Set(),
      [],
    );
    const r = project.roles[0],
      s = project.shots[0];
    expect(s.views?.[r.id]).toEqual([r.photos[4], r.photos[2]]);
    expect(r.photoLabels?.[r.photos[4]]).toBe("头部环绕 / 正背");
    expect(s.setup).toEqual(shot.setup);
    expect(s.memo).toBe(shot.memo);
    expect(s.review).toBe("retake");
    colabOneDramaReplaceCostume(project, {
      ...r,
      photos: r.photos.slice(0, 3),
    });
    expect(s.views?.[r.id]).toEqual([r.photos[2]]);
    expect(colabOneDramaRefs(s, project.roles)[0].photo).toBe(r.photos[2]);
  });
  it("keeps setup independent from the dolly, and never reads review notes as spoken or visual content", () => {
    const { p, shot, render } = example();
    shot.setup = { composition: "过肩镜头", focus: "前景移至后景" };
    shot.frame = "大特写";
    colabOneDramaUseCamera(
      shot,
      colabOneDramaCameras.find((c) => c.english === "Dolly In")!,
    );
    const before = colabOneDramaSnapshot(p);
    shot.review = "retain";
    shot.memo = "剪辑时提前切";
    expect(colabOneDramaMatches(p, before)).toBe(true);
    expect(render().framing).toBe("大特写");
    expect(render().camera_motion).toContain("沿光轴");
    expect(render().visual_prompt).toContain("过肩镜头");
    expect(JSON.stringify(render())).not.toContain("剪辑时");
    shot.direction = colabOneDramaDirection(shot, p, {
      action: "One slow push in.",
      ambience: "Room tone.",
      voices: ["Hurried."],
    });
    expect(render().visual_prompt).toBe("One slow push in.");
    shot.setup.focus = "改为跟焦";
    expect(render().visual_prompt).toContain("改为跟焦");
  });
  it("reads a shooting script with scene headings, shared shots, silent characters and empty inserts", () => {
    const { p } = example();
    const shots = colabOneDramaParse(
      "第一场 内景 大堂 夜\n林安和小米听见门响。\n林安：开门。\n\n小米笑了。\nEXT. STREET - NIGHT\n空镜，街灯熄灭。",
      p.roles,
    );
    expect(shots).toHaveLength(3);
    expect(shots[1].scene).toBe("第一场 内景 大堂 夜");
    expect(shots[2].scene).toBe("EXT. STREET - NIGHT");
    expect(shots.map((s) => s.cast)).toEqual([["r0", "r1"], ["r1"], []]);
    const file = {
      name: "03-林安-左侧90度.png",
      webkitRelativePath: "定妆库/林安/02-头部环绕/03-林安-左侧90度.png",
    } as File;
    expect(colabOneDramaPhotoLabel(file, "林安")).toBe("头部环绕 / 左侧90度");
  });
});
