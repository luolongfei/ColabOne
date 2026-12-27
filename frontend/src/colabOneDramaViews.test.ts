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
import { colabOneDramaViewHint } from "./colabOneDramaViews";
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
      "pic10",
      "pic20",
      "pic30",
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
