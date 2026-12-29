import { describe, expect, it } from "vitest";
import {
  colabOneDramaApproveBoard,
  colabOneDramaApplyLanding,
  colabOneDramaLanding,
  colabOneDramaOpeningMode,
  colabOneDramaSetOpening,
  colabOneDramaBoardImage,
  colabOneDramaBoardIssue,
  colabOneDramaBoardMedia,
  colabOneDramaBoards,
  colabOneDramaBoardTasks,
  colabOneDramaSetBoard,
} from "./colabOneDramaBoards";
import {
  colabOneDramaMatches,
  colabOneDramaMinimumRefs,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaRefs,
  colabOneDramaShot,
  colabOneDramaSnapshot,
  type ColabOneDramaPlan,
} from "./colabOneShortDrama";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import { colabOneBoardRequest } from "./colabOneDramaBoardQueue";
import { colabOneDramaDirectionInput } from "./colabOneDramaDirection";
import { colabOneDramaProduction } from "./colabOneDramaProduction";
import { colabOneDramaPhotoKeys } from "./colabOneDramaStorage";
import { colabOneStageDefault } from "./colabOneDramaStage";
import { colabOneDramaStageKey } from "./colabOneDramaMotion";

function sample() {
  const p = colabOneDramaProject();
  p.boards = colabOneDramaBoards();
  p.roles = [
    {
      id: "a",
      name: "主演",
      intro: "西装，偏分短发",
      personality: "",
      photos: Array.from({ length: 50 }, (_, i) => "look" + i),
    },
  ];
  p.shots = ["宅院   日", "厅堂 夜", "宅院 日"].map((scene, i) => ({
    ...colabOneDramaShot(),
    id: "s" + i,
    scene,
    desc: "手搭在桌边，抬眼向左看",
    cast: ["a"],
    continuity: "门在左，窗在右",
    setup: {
      angle: "平视",
      lighting: "右侧窗光",
      props: "茶盘",
      blocking: "站在窗前",
    },
  }));
  return p;
}
function board(p: ColabOneDramaPlan, i: number) {
  return colabOneDramaBoardTasks(p)[i];
}
function sign(p: ColabOneDramaPlan) {
  for (const i of colabOneDramaBoardTasks(p).keys()) {
    colabOneDramaSetBoard(p, board(p, i), "pic" + i);
    colabOneDramaApproveBoard(p, board(p, i));
  }
}
const render = (p: ColabOneDramaPlan) =>
  colabOneDramaPayload(p, "draft", String, String);
function media(p: ColabOneDramaPlan) {
  const keys = [
    ...colabOneDramaBoardMedia(p),
    ...p.roles.flatMap((r) => r.photos),
    ...p.shots.flatMap((s) =>
      [s.image, s.firstFrame, s.lastFrame].filter((k): k is string => !!k),
    ),
  ];
  return Object.fromEntries(
    keys.map((k) => [k, "data:image/webp;base64," + btoa(k)]),
  );
}

describe("空景与逐镜构图", () => {
  it("可单独锁首帧，保留选中角度，工程重开后可恢复为构图", async () => {
    const p = sample();
    const shot = p.shots[0];
    shot.desc = "主演站在花房，向右转身";
    p.roles[0].photoLabels = {
      look0: "头部环绕 / 正面",
      look1: "头部环绕 / 右侧90度",
    };
    sign(p);
    const initial = board(p, 2);
    const before = render(p).shots[0];
    expect(before.scene_image).toBe("pic2");
    expect(before.cast_images).toEqual(["look0", "look1"]);
    expect(colabOneDramaOpeningMode(p, initial)).toBe("composition");
    colabOneDramaSetOpening(p, initial, true);
    expect(colabOneDramaBoardIssue(p, media(p))).toBe("");
    expect(colabOneDramaOpeningMode(p, board(p, 2))).toBe("opening");
    expect(() => colabOneDramaSetOpening(p, initial, true)).toThrow();
    const pinned = render(p).shots[0];
    expect(pinned.start_keyframe).toBe("pic2");
    expect(pinned.end_keyframe).toBeUndefined();
    expect(pinned.scene_image).toBeUndefined();
    expect(pinned.cast_images).toEqual(before.cast_images);
    const copy = await colabOneOpenDramaFile(
      colabOneDramaFile(p, media(p)),
      new Set(),
      [],
    );
    const plan = copy.project;
    expect(colabOneDramaBoardIssue(plan, copy.photos)).toBe("");
    expect(colabOneDramaOpeningMode(plan, board(plan, 2))).toBe("opening");
    const frame = render(plan).shots[0].start_keyframe!;
    expect(copy.photos[frame]).toBe(media(p).pic2);
    colabOneDramaSetOpening(plan, board(plan, 2), false);
    expect(colabOneDramaBoardIssue(plan, copy.photos)).toBe("");
    expect(render(plan).shots[0].scene_image).toBe(frame);
    expect(render(plan).shots[0].start_keyframe).toBe("");
    const end = colabOneDramaLanding(p, board(p, 2))!;
    colabOneDramaApplyLanding(p, end, "landed");
    expect(render(p).shots[0].end_keyframe).toBe("landed");
    expect(colabOneDramaOpeningMode(p, board(p, 2))).toBeUndefined();
  });

  it("拒绝覆盖已有首尾帧、接拍、手传图、锁镜或已变化的分镜", () => {
    for (const patch of [
      { locked: true },
      { continueFrom: "s0" },
      { firstFrame: "my-first" },
      { lastFrame: "my-last" },
      { image: "manual" },
    ]) {
      const p = sample();
      Object.assign(p.shots[1], patch);
      sign(p);
      const copy = JSON.stringify(p);
      expect(colabOneDramaOpeningMode(p, board(p, 3))).toBeUndefined();
      expect(() => colabOneDramaSetOpening(p, board(p, 3), true)).toThrow();
      expect(JSON.stringify(p)).toBe(copy);
    }
    const p = sample();
    sign(p);
    const first = board(p, 2);
    const duplicate = { ...media(p), pic2: media(p).look0 };
    expect(() => colabOneDramaSetOpening(p, first, true, duplicate)).toThrow(
      "定妆照",
    );
    expect(() => colabOneDramaSetOpening(p, board(p, 0), true)).toThrow();
    colabOneDramaApproveBoard(p, first, false);
    expect(() => colabOneDramaSetOpening(p, first, true)).toThrow();
    colabOneDramaApproveBoard(p, board(p, 2));
    p.shots[0].desc = "换了机位";
    expect(() => colabOneDramaSetOpening(p, first, true)).toThrow();
    expect(() => colabOneDramaSetOpening(p, board(p, 2), true)).toThrow();
    expect(p.shots[0].firstFrame).toBeFalsy();
  });

  it("转身镜定妆侧角同时供起幅与拍摄使用，补落幅后逐帧固定并随工程往返", async () => {
    const p = sample();
    const s = p.shots[0];
    s.desc = "主演向右转身，在窗前停住";
    p.roles[0].photoLabels = {
      look0: "头部环绕 / 正面",
      look1: "头部环绕 / 右侧90度",
      look2: "头部环绕 / 左侧90度",
    };
    sign(p);
    const primary = board(p, 2);
    const identities = render(p).shots[0].cast_images;
    expect(identities).toEqual(["look0", "look1"]);
    expect(primary.references).toEqual(["pic0", ...identities]);
    const end = colabOneDramaLanding(p, primary)!;
    expect(end.references).toEqual(["pic2", ...primary.references]);
    const request = colabOneBoardRequest(end, "openai", p.format, media(p));
    expect(request.mode).toBe("landing");
    expect(JSON.parse(request.input).instruction).toContain("结束");
    expect(request.image_roles[0]).toContain("起始画面");
    expect(s.firstFrame || s.lastFrame).toBeFalsy();
    expect(() => colabOneDramaSetBoard(p, end, "end")).toThrow();
    expect(() => colabOneDramaApplyLanding(p, end, "pic2")).toThrow();
    colabOneDramaApplyLanding(p, end, "end");
    expect(colabOneDramaBoardIssue(p, media(p))).toBe("");
    const next = render(p).shots[0];
    expect(next.start_keyframe).toBe("pic2");
    expect(next.end_keyframe).toBe("end");
    expect(next.scene_image).toBeUndefined();
    expect(next.cast_images).toEqual(identities);
    expect(colabOneDramaLanding(p, board(p, 2))).toBeUndefined();
    const copy = await colabOneOpenDramaFile(
      colabOneDramaFile(p, media(p)),
      new Set(),
      [],
    );
    expect(colabOneDramaBoardIssue(copy.project, copy.photos)).toBe("");
    const sent = render(copy.project).shots[0];
    expect(copy.photos[sent.end_keyframe!]).toBe(media(p).end);
    expect(copy.photos[sent.start_keyframe!]).toBe(media(p).pic2);
  });

  it("不改手传首帧或接拍，拒绝过期、锁镜、已有尾帧和手传构图", () => {
    const p = sample();
    p.shots[0].firstFrame = "my-head";
    p.shots[1].continueFrom = "s0";
    p.shots[2].image = "manual";
    sign(p);
    const first = colabOneDramaLanding(p, board(p, 2))!;
    expect(first.references[0]).toBe("my-head");
    p.shots[0].locked = true;
    expect(() => colabOneDramaApplyLanding(p, first, "end")).toThrow();
    p.shots[0].locked = false;
    colabOneDramaApplyLanding(p, first, "end");
    expect(p.shots[0].firstFrame).toBe("my-head");
    const continuation = colabOneDramaLanding(p, board(p, 3))!;
    p.shots[1].desc += "抬手";
    expect(() => colabOneDramaApplyLanding(p, continuation, "new")).toThrow();
    p.shots[1].desc = p.shots[1].desc.slice(0, -2);
    colabOneDramaApplyLanding(p, continuation, "end2");
    expect(p.shots[1].firstFrame).toBeFalsy();
    expect(p.shots[1].continueFrom).toBe("s0");
    expect(p.shots[1].lastFrame).toBe("end2");
    expect(colabOneDramaLanding(p, board(p, 4))).toBeUndefined();
  });

  it("不挤掉八张手选定妆，使用者可减少选图或拆镜", () => {
    const p = sample();
    p.shots[0].views = { a: p.roles[0].photos.slice(0, 8) };
    sign(p);
    const end = colabOneDramaLanding(p, board(p, 2))!;
    expect(end.issue).toContain("7 张");
    expect(() => colabOneDramaApplyLanding(p, end, "last")).toThrow();
    expect(render(p).shots[0].cast_images).toHaveLength(8);
  });

  it("同场切回共享空景，保留日夜，卡片豁免，每镜独立复核", () => {
    const p = sample();
    p.shots.push(colabOneDramaShot("card"));
    p.shots[1].scene = "宅院 夜";
    expect(colabOneDramaBoardTasks(p).map((t) => t.kind)).toEqual([
      "scene",
      "scene",
      "composition",
      "composition",
      "composition",
    ]);
    expect(() => render(p)).toThrow("缺少图片");
    const old = board(p, 2);
    colabOneDramaSetBoard(p, board(p, 0), "set");
    expect(() => colabOneDramaSetBoard(p, old, "late")).toThrow("变化");
    colabOneDramaSetBoard(p, board(p, 2), "proposal");
    expect(() => colabOneDramaApproveBoard(p, board(p, 2))).toThrow("空景");
    colabOneDramaApproveBoard(p, board(p, 0));
    expect(board(p, 2).status).toBe("pending");
    const waiting = colabOneDramaProduction(p).scenes[0].rows[0];
    expect(waiting.issues).toContain("构图待审");
    expect(waiting.images).toBe(1);
    expect(() => colabOneDramaSetBoard(p, board(p, 4), "proposal")).toThrow(
      "独立",
    );
    expect(() => colabOneDramaSetBoard(p, board(p, 4), "set")).toThrow("独立");
    expect(board(p, 4).references).toEqual(["set", "look0"]);
    expect(board(p, 4).setKey).toEqual(board(p, 0).key);
    expect(JSON.parse(board(p, 2).prompt).setup).toMatchObject(
      p.shots[0].setup!,
    );
    expect(colabOneDramaBoardIssue(p, undefined, ["s0"])).toContain("确认");
    colabOneDramaApproveBoard(p, board(p, 2));
    expect(colabOneDramaBoardIssue(p, undefined, ["s0"])).toBe("");
    expect(colabOneDramaBoardIssue(p, undefined, [p.shots[3].id])).toBe("");
    expect(() => render(p)).toThrow("缺少图片");
  });

  it("锁定首尾帧与实际接拍，手工构图优先，只有独立镜发送新构图", () => {
    const p = sample();
    p.shots[1].firstFrame = "head";
    p.shots[1].lastFrame = "tail";
    p.shots[2].image = "manual";
    p.shots.push({ ...p.shots[2], id: "s3", image: "", continueFrom: "s2" });
    sign(p);
    const payload = render(p).shots;
    expect(payload.map((s) => s.scene_image)).toEqual([
      "pic2",
      undefined,
      "manual",
      undefined,
    ]);
    expect(payload[0].cast_images).toEqual(["look0"]);
    expect(colabOneDramaProduction(p).scenes[0].rows[0]).toMatchObject({
      anchors: ["构图"],
      images: 2,
    });
    expect(payload[1]).toMatchObject({
      start_keyframe: "head",
      end_keyframe: "tail",
    });
    expect(payload[3]).toMatchObject({
      start_keyframe: "",
      continue_previous: true,
    });
    expect(colabOneDramaBoardImage(p, p.shots[3])).toBe("");
    expect(
      colabOneDramaDirectionInput(p, p.shots[0]).references.map(
        (ref) => ref.purpose,
      ),
    ).toEqual(["composition", "identity"]);
    const old = colabOneDramaSnapshot(p);
    colabOneDramaSetBoard(p, board(p, 3), "alt");
    expect(colabOneDramaMatches(old, p)).toBe(true);
    expect(() => render(p)).toThrow("确认");
    colabOneDramaApproveBoard(p, board(p, 3));
    expect(render(p).shots).toEqual(payload);
    colabOneDramaSetBoard(p, board(p, 2), "new");
    colabOneDramaApproveBoard(p, board(p, 2));
    expect(colabOneDramaMatches(old, p)).toBe(false);
    expect(old.boards!.shots.s0.image).toBe("pic2");
  });

  it("试演仅检查选中镜的依赖，接拍拆出试演也不会误发构图", () => {
    const p = sample();
    p.shots[2].continuity = "回到宅院";
    p.shots.push({ ...p.shots[2], id: "s3", continueFrom: "s2" });
    sign(p);
    p.shots[1].desc = "更换未试演镜头的动作";
    expect(() => render(p)).toThrow("过期");
    const single = colabOneDramaSnapshot(p);
    const trial = () =>
      colabOneDramaPayload(single, "trial", String, String, {
        originalPlan: p,
      });
    single.shots = [p.shots[2]];
    expect(trial().shots[0].scene_image).toBe("pic4");
    single.shots = [{ ...p.shots[3], continueFrom: undefined }];
    expect(trial().shots[0].scene_image).toBeUndefined();
    single.shots[0].desc += "改变调度";
    expect(trial).toThrow("过期");
  });

  it("改机位、调度、道具、脸和服装后旧审批失效，文字校对不重画", () => {
    const p = sample();
    sign(p);
    const shot = p.shots[0];
    shot.lines.push({
      id: "v",
      who: "",
      text: "往事",
      delivery: "narration",
      keep: true,
      mood: "沉静",
    });
    expect(colabOneDramaBoardIssue(p)).toBe("");
    const approved = colabOneDramaSnapshot(p);
    for (const change of [
      { camera: "缓推" },
      { desc: "转身" },
      { setup: { ...shot.setup, props: "新茶釜" } },
      { setup: { ...shot.setup, blocking: "后退" } },
      { priority: { a: "look3" } },
      { views: { a: ["look2"] } },
      { lastFrame: "new" },
    ]) {
      const next = colabOneDramaSnapshot(approved);
      Object.assign(next.shots[0], change);
      expect(board(next, 2).status).toBe("stale");
      expect(() => colabOneDramaApproveBoard(next, board(next, 2))).toThrow(
        "过期",
      );
    }
    colabOneDramaSetBoard(p, board(p, 0), "reset");
    colabOneDramaApproveBoard(p, board(p, 0));
    expect(board(p, 2).status).toBe("stale");
    expect(board(p, 3).status).toBe("approved");
    expect(board(p, 4).status).toBe("stale");
    const sequel = sample();
    sequel.boards = colabOneDramaBoards(approved);
    expect(board(sequel, 0).status).toBe("approved");
    expect(board(sequel, 2).status).toBe("missing");
    colabOneDramaApproveBoard(sequel, board(sequel, 0), false);
    expect(board(approved, 0).status).toBe("approved");
  });

  it("留够身份和构图名额，超限、缺失定妆、重复媒体均不放行", () => {
    const p = sample();
    const s = p.shots[0],
      role = p.roles[0];
    s.views = { a: role.photos.slice(0, 8) };
    sign(p);
    expect(render(p).shots[0].cast_images).toEqual(s.views.a);
    const photos = media(p);
    photos.pic4 = photos.pic2;
    expect(colabOneDramaBoardIssue(p, photos)).toContain("独立图片");
    delete photos.pic2;
    expect(colabOneDramaBoardIssue(p, photos)).toContain("缺少图片");
    s.views.a.push("look8");
    expect(colabOneDramaMinimumRefs(s, p.roles, p)).toBe(10);
    expect(() => render(p)).toThrow("9 张");
    delete s.views;
    role.photos = [];
    expect(colabOneDramaBoardIssue(p)).toContain("定妆");
  });

  it("导出重开时重映射图片并保留审批，陈旧图、未知审批及缺图不放行", async () => {
    const p = sample();
    p.shots[0].priority.a = "look2";
    p.shots[2].firstFrame = "start";
    sign(p);
    const photos = media(p);
    const file = colabOneDramaFile(p, photos);
    const copy = await colabOneOpenDramaFile(file, new Set([p.id]), []);
    expect(colabOneDramaBoardIssue(copy.project, copy.photos)).toBe("");
    expect(board(copy.project, 2).image).not.toBe("pic2");
    expect(copy.photos[board(copy.project, 2).image]).toEqual(photos.pic2);
    expect(copy.photos[render(copy.project).shots[0].cast_images[0]]).toEqual(
      photos.look2,
    );
    const raw = JSON.parse(await file.text());
    raw.plan.shots[0].desc += "把茶盘交给客人";
    raw.plan.boards.shots.s1.approved = true;
    const open = () =>
      colabOneOpenDramaFile(new Blob([JSON.stringify(raw)]), new Set(), []);
    const changed = (await open()).project;
    expect(board(changed, 2).status).toBe("stale");
    expect(board(changed, 3).status).toBe("pending");
    delete raw.media.pic2;
    await expect(open()).rejects.toThrow("不完整");
  });

  it("旧工程保留发片参数，试妆、字幕卡和重混无需构图", () => {
    const p = sample();
    delete p.boards;
    p.shots[0].image = "manual";
    const old = render(p);
    expect(old.shots[0].scene_image).toBe("manual");
    expect(colabOneDramaRefs(p.shots[0], p.roles, p)).toHaveLength(8);
    p.boards = colabOneDramaBoards();
    expect(() =>
      colabOneDramaPayload(p, "audition", String, String),
    ).not.toThrow();
    expect(() =>
      colabOneDramaPayload(p, "draft", String, String, { remix: true }),
    ).not.toThrow();
    p.shots = [colabOneDramaShot("card")];
    expect(render(p).shots[0].scene_image).toBeUndefined();
  });

  it("白模画面与构图独立确认，脚本留在本机，重新导入后仍能找到白模", async () => {
    const p = sample();
    const shot = p.shots[0];
    const stage = colabOneStageDefault(shot, p);
    stage.use = true;
    stage.layout.script = "actor(1,(0,0,0),0)\ncamera((0,-5,1),(0,0,1),48)";
    stage.notes = {
      camera: "镜头微推",
      movement: "指尖搭桌边",
      beat: "停顿抬眼",
    };
    shot.stage = stage;
    shot.motion = {
      key: "localVideo",
      label: "本地预演",
      generated: true,
      enabled: false,
      source: colabOneDramaStageKey(shot, p),
    };
    sign(p);
    expect(() => render(p)).toThrow("确认本镜白模");
    const task = board(p, 2);
    expect(JSON.parse(task.prompt).rehearsal).toEqual(stage.notes);
    expect(task.prompt).not.toContain("actor(");
    expect(task.references).not.toContain("localVideo");
    shot.motion.enabled = true;
    expect(render(p).shots[0]).toMatchObject({
      scene_image: "pic2",
      motion_video: "localVideo",
    });
    const file = colabOneDramaFile(p, {
      ...media(p),
      localVideo: "data:video/mp4;base64,YWJj",
    });
    const next = await colabOneOpenDramaFile(file, new Set(), []);
    expect(colabOneDramaBoardIssue(next.project, next.photos)).toBe("");
    expect(next.photos[render(next.project).shots[0].motion_video!]).toBe(
      "data:video/mp4;base64,YWJj",
    );
    shot.motion.key = "otherVideo";
    expect(board(p, 2).status).toBe("stale");
  });

  it("本机保留当前、历史版和等待关联影片的所有画板媒体", () => {
    const p = sample();
    sign(p);
    p.versions.push({
      pass: "draft",
      task: "draft",
      plan: colabOneDramaSnapshot(p),
    });
    colabOneDramaSetBoard(p, board(p, 0), "nextset");
    colabOneDramaSetBoard(p, board(p, 2), "pending");
    p.pendingLinks = { plan: colabOneDramaSnapshot(p), ids: { final: "film" } };
    colabOneDramaSetBoard(p, board(p, 2), "editing");
    const keys = colabOneDramaPhotoKeys({
      current: p.id,
      library: [],
      projects: [p],
      image: "manual",
      text: "manual",
    });
    for (const id of ["pic0", "pic2", "pending", "nextset", "editing"])
      expect(keys.has(id)).toBe(true);
  });

  it("空景基础布局变化时，重新采用同图仍需按更新的轴线核对反打", () => {
    const p = sample();
    sign(p);
    p.shots[0].continuity = "门在右，窗在左";
    expect(board(p, 0).status).toBe("stale");
    colabOneDramaSetBoard(p, board(p, 0), "pic0");
    colabOneDramaApproveBoard(p, board(p, 0));
    expect(board(p, 4).status).toBe("stale");
    expect(JSON.parse(board(p, 4).prompt).setContinuity).toBe("门在右，窗在左");
  });
});
