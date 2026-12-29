import { expect, it, vi } from "vitest";
import {
  colabOneDramaProject,
  colabOneDramaInsert,
  colabOneDramaRemove,
  colabOneDramaShot,
  colabOneDramaPayload,
  colabOneDramaVisual,
  colabOneDramaMatches,
  colabOneDramaSnapshot,
} from "./colabOneShortDrama";
import {
  colabOneStageShots,
  colabOneStageDefault,
  colabOneStageInput,
  colabOneStagePictures,
  colabOneStageDecision,
  colabOneStageRead,
} from "./colabOneDramaStage";
import {
  colabOneDramaApproveBoard,
  colabOneDramaBoards,
  colabOneDramaBoardTasks,
  colabOneDramaSetBoard,
} from "./colabOneDramaBoards";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import {
  colabOneDramaMotionIssue,
  colabOneDramaMotionAnchors,
  colabOneNextDramaRehearsal,
  colabOneDramaStageReady,
} from "./colabOneDramaMotion";
import {
  colabOneRunDramaDirector,
  colabOneDirectorObservation,
} from "./colabOneDramaDirectorRun";

const written = {
  needed: true,
  reason: "需要展示接触",
  movement: "两人合托",
  camera: "下移推进",
  beat: "道具交接",
  start: 47,
  end: 58,
  script: [
    "actor(1,(-0.5,0,0),0)",
    "actor(2,(0.5,0,0),180)",
    "camera((0.12*sin(t),-5,1),(0,0,1),48)",
  ],
};
function setup() {
  const plan = colabOneDramaProject();
  plan.roles = ["林", "杜"].map((name, i) => ({
    id: "r" + i,
    name,
    personality: "",
    intro: i ? "在画面左侧" : "在画面右侧",
    photos: ["private" + i],
  }));
  const shot = colabOneDramaShot();
  Object.assign(shot, {
    desc: "杜把礼盒递给林，她接稳后他才松手。",
    frame: "双人全景",
    scene: "候车厅",
    camera: "缓慢推近",
    cast: ["r0", "r1"],
    setup: { blockingBeat: "道具交接", initiator: "杜", recipient: "林" },
  });
  plan.shots = [shot];
  const ac = new AbortController();
  const media: Record<string, string> = {
    private0: "data:image/png;base64,YWJj",
    private1: "data:image/png;base64,YWJj",
  };
  const render = vi.fn(async () => "data:video/mp4;base64,YWJj");
  const host = {
    plan,
    signal: ac.signal,
    checkpoint: vi.fn(),
    status: vi.fn(),
    render,
    attach: (data: string) => {
      const key = "render" + render.mock.calls.length;
      media[key] = data;
      return key;
    },
  };
  const payload = () =>
    colabOneDramaPayload(
      plan,
      "draft",
      (k) => media[k],
      () => "",
    );
  return { plan, host, shot, media, ac, payload };
}
it("只在单镜主动看图时发送指定首尾帧，文字和批量预演不附素材", async () => {
  const { host, shot } = setup();
  shot.firstFrame = "head";
  shot.lastFrame = "tail";
  const write = vi.fn(async (..._args: unknown[]) => written);
  await colabOneStageShots({ ...host, write }, "auto");
  expect(write.mock.calls[0]).toHaveLength(1);
  await expect(
    colabOneStageShots({ ...host, write }, { revision: "", guided: true }),
  ).rejects.toThrow("逐镜");
  await colabOneStageShots(
    { ...host, write },
    { revision: "手托盒底", guided: true },
    0,
  );
  expect(write.mock.calls[1][1]).toEqual({ first: "head", last: "tail" });
  expect(JSON.stringify(write.mock.calls[1])).not.toContain("private");
  expect(shot.motion?.enabled).toBe(false);
});
it("复用已确认的构图，冲突时保留原预演，换构图后重审", async () => {
  const { host, plan, shot, media } = setup();
  plan.boards = colabOneDramaBoards();
  const opts = { revision: "", guided: true };
  expect(colabOneStagePictures(shot, plan)).toEqual({});
  for (const i of [0, 1]) {
    const task = () => colabOneDramaBoardTasks(plan)[i];
    colabOneDramaSetBoard(plan, task(), "pic" + i);
    media["pic" + i] = "data:image/webp;base64," + btoa("pic" + i);
    colabOneDramaApproveBoard(plan, task());
  }
  expect(colabOneStagePictures(shot, plan)).toEqual({ composition: "pic1" });
  await expect(
    colabOneStageShots(
      { ...host, write: async () => ({ conflict: "同一串钥匙数量不同" }) },
      opts,
      0,
    ),
  ).rejects.toThrow("钥匙数量不同");
  expect(host.render).not.toHaveBeenCalled();
  const write = vi.fn(async (..._args: unknown[]) => written);
  host.render.mockRejectedValueOnce(
    new Error("白模手部穿模，第 42 帧 触到盒侧"),
  );
  await colabOneStageShots({ ...host, write }, opts, 0);
  expect(write.mock.calls.map((x) => x[1])).toEqual([
    { composition: "pic1" },
    { composition: "pic1" },
  ]);
  shot.motion!.enabled = true;
  const { project } = await colabOneOpenDramaFile(
    colabOneDramaFile(plan, media),
    new Set(),
    [],
  );
  const copy = project.shots[0];
  expect(copy.motion?.composition).toEqual(
    project.boards!.shots[copy.id].image,
  );
  expect(colabOneDramaMotionIssue(copy, project)).toBe("");
  project.boards!.shots[copy.id].image = "another";
  expect(colabOneDramaMotionIssue(copy, project)).toContain("构图");
});
it("等待期间调换首帧即丢弃旧调度，不回退到文字猜测", async () => {
  const { host, shot } = setup();
  const opts = { revision: "", guided: true };
  const write = vi.fn(async () => {
    shot.firstFrame = "new";
    return written;
  });
  await expect(colabOneStageShots({ ...host, write }, opts, 0)).rejects.toThrow(
    "请先确认",
  );
  expect(write).not.toHaveBeenCalled();
  shot.firstFrame = "old";
  await expect(colabOneStageShots({ ...host, write }, opts, 0)).rejects.toThrow(
    "参考图已变化",
  );
  expect(host.render).not.toHaveBeenCalled();
});

it("classifies a storyboard without giving the model access to images or execution paths", () => {
  const { shot, plan } = setup();
  const base = colabOneStageDefault(shot, plan);
  expect(base.layout).toMatchObject({
    lead: 2,
    partner: 1,
    action: "handoff",
    camera: "push",
    framing: "full",
    setting: "hall",
    start: 47,
    end: 58,
  });
  expect(JSON.stringify(colabOneStageInput(shot, plan))).not.toContain(
    "private",
  );
  const ai = colabOneStageDecision(base, {
    needed: true,
    reason: "交接",
    layout: {
      side: "right",
      move: 18,
      path: "elsewhere",
      seconds: 900,
      portrait: false,
      count: 4,
    },
  });
  expect(ai.layout).toMatchObject({
    side: "right",
    move: 18,
    seconds: 5,
    count: 2,
    portrait: true,
  });
  expect(ai.layout).not.toHaveProperty("path");
  for (const layout of [
    { action: "other" },
    { partner: 2 },
    { gap: 145 },
    { start: 89 },
    { move: 22.1 },
    { end: null },
    { side: "__proto__" },
  ]) {
    expect(() =>
      colabOneStageDecision(base, { needed: true, reason: "test", layout }),
    ).toThrow();
    expect(() =>
      colabOneStageRead({ ...base, layout: { ...base.layout, ...layout } }),
    ).toThrow();
  }
});
it("keeps cast colours when an actor changes local position or appears alone", async () => {
  const { host, plan, shot } = setup();
  const solo = {
    ...shot,
    id: "solo",
    cast: ["r1"],
    desc: "杜接过一把伞",
    setup: {},
  };
  plan.shots.push(solo);
  await colabOneStageShots(host, "preset", 0);
  await colabOneStageShots(host, "preset", 1);
  expect(host.render).toHaveBeenNthCalledWith(
    1,
    expect.objectContaining({ actorSlots: [1, 2] }),
    host.signal,
  );
  expect(host.render).toHaveBeenNthCalledWith(
    2,
    expect.objectContaining({ actorSlots: [2] }),
    host.signal,
  );
  expect(colabOneStageInput(solo, plan).actors[0]).toMatchObject({
    number: 1,
    slot: 2,
  });
});

it.each(["preset", "script"])(
  "invalidates %s on cast slot changes and keeps unarticulated previews out of H3",
  async (kind) => {
    const { host, plan, shot, payload } = setup();
    await colabOneStageShots(
      kind === "script" ? { ...host, write: async () => written } : host,
    );
    expect(colabOneDramaVisual(shot, plan).visual_prompt).not.toContain(
      "blue =",
    );
    shot.motion!.enabled = true;
    expect(colabOneDramaVisual(shot, plan).visual_prompt).toContain(
      "blue = 林, amber = 杜",
    );
    const key = JSON.parse(shot.motion!.source);
    expect(key.pop()).toEqual([1, 2]);
    plan.roles.unshift({ ...plan.roles[0], name: "陈", id: "opening" });
    expect(colabOneDramaStageReady(shot, plan)).toBe(false);
    plan.roles.shift();
    expect(key.pop()).toBe("hands-v1");
    const oldClip = shot.motion!.key;
    for (const old of [key, [...key, [1, 2]]]) {
      shot.motion!.source = JSON.stringify(old);
      expect(colabOneDramaVisual(shot, plan).visual_prompt).not.toContain(
        "blue =",
      );
      expect(colabOneDramaStageReady(shot, plan)).toBe(false);
      expect(payload).toThrow(/旧版白模未分指/);
    }
    const script = shot.stage!.layout.script;
    await colabOneStageShots(host);
    expect(host.render).toHaveBeenCalledTimes(2);
    expect(shot.stage!.layout.script).toBe(script);
    expect(shot.motion!.key).not.toBe(oldClip);
    expect(payload).toThrow(/预览并确认/);
    shot.motion!.enabled = true;
    expect(payload().shots[0].motion_video).toBeTruthy();
    shot.stage!.layout.end++;
    expect(colabOneDramaStageReady(shot, plan)).toBe(false);
  },
);

it("requires rechecking the hands after a plate or continuation changes, including after import", async () => {
  const { host, plan, media, shot, payload } = setup();
  await colabOneStageShots(host);
  shot.motion!.enabled = true;
  shot.firstFrame = "plate";
  media.plate = "data:image/png;base64,YWJj";
  media.end = "data:image/png;base64,ZGVm";
  expect(payload).toThrow(/首尾帧或接拍/);
  const reopen = () =>
    colabOneOpenDramaFile(colabOneDramaFile(plan, media), new Set(), []);
  const pending = (await reopen()).project;
  expect(colabOneDramaMotionIssue(pending.shots[0], pending)).toContain(
    "重新确认",
  );
  shot.motion!.anchors = colabOneDramaMotionAnchors(shot);
  expect(payload().shots[0].motion_video).toBe(media.render1);
  const approved = (await reopen()).project;
  expect(approved.shots[0].firstFrame).not.toBe("plate");
  expect(colabOneDramaMotionIssue(approved.shots[0], approved)).toBe("");
  shot.lastFrame = "end";
  expect(payload).toThrow(/首尾帧或接拍/);
  delete shot.firstFrame;
  delete shot.lastFrame;
  shot.continueFrom = "prior";
  expect(colabOneDramaMotionIssue(shot, plan)).toContain("接拍");
});

it("only renders selected shots, preserves other media and defers every new clip to approval", async () => {
  const { shot, plan, host, payload, media } = setup();
  const previous = colabOneDramaSnapshot(plan);
  const other = {
    ...shot,
    id: "still",
    desc: "她说“递给我”。",
    setup: {},
    camera: "固定",
  };
  const imported = {
    ...shot,
    id: "original",
    motion: { key: "manual", enabled: false, label: "manual", source: "" },
  };
  plan.shots.push(
    other,
    { ...shot, id: "locked", locked: true },
    imported,
    colabOneDramaShot("card"),
  );
  expect(await colabOneStageShots(host)).toEqual({
    generated: 1,
    skipped: 4,
    pending: [0],
  });
  expect(imported.motion.key).toBe("manual");
  expect(host.render).toHaveBeenCalledTimes(1);
  plan.shots = [shot];
  expect(colabOneDramaMatches(plan, previous)).toBe(true);
  expect(payload).toThrow("预览并确认");
  shot.motion!.enabled = true;
  expect(payload().shots[0].motion_video).toEqual(media.render1);
  expect(colabOneDramaMatches(plan, previous)).toBe(false);
  await colabOneStageShots(host);
  expect(host.render).toHaveBeenCalledTimes(1);
  const { project, photos } = await colabOneOpenDramaFile(
    colabOneDramaFile(plan, media),
    new Set(),
    [],
  );
  expect(project.shots[0].stage).toEqual(shot.stage);
  expect(colabOneDramaMotionIssue(project.shots[0], project)).toBe("");
  expect(photos[project.shots[0].motion!.key]).toBe(media.render1);
  shot.stage!.layout.move += 1;
  expect(payload).toThrow("重新生成");
  await colabOneStageShots(host, "render", 0);
  expect(host.render).toHaveBeenCalledTimes(2);
  expect(shot.motion?.enabled).toBe(false);
  shot.stage!.use = false;
  expect(payload().shots[0].motion_video).toBeUndefined();
  await colabOneStageShots(host);
  expect(host.render).toHaveBeenCalledTimes(2);
});
it("ignores results cancelled while planning or rendering, and refuses stale shots", async () => {
  const { host, shot, ac } = setup();
  host.render.mockImplementationOnce(async () => {
    shot.camera = "拉远";
    return "stale";
  });
  await expect(colabOneStageShots(host)).rejects.toThrow("分镜已变化");
  expect(shot.motion).toBeUndefined();
  await expect(
    colabOneStageShots({
      ...host,
      write: async () => {
        ac.abort();
        return { needed: true };
      },
    }),
  ).rejects.toThrow();
  expect(host.render).toHaveBeenCalledTimes(1);
});
it("execution director pauses before shooting, including auto-retakes, until the user accepts", async () => {
  const { plan, host } = setup();
  const render = vi.fn();
  const request = vi.fn(async () => ({
    direction: {
      action: "The giver hands the gift to the other performer.",
      ambience: "Wind.",
      voices: [],
    },
  }));
  await colabOneRunDramaDirector(
    {
      project: plan,
      signal: host.signal,
      status: host.status,
      request,
      cast: vi.fn(),
      commit: (p) => Object.assign(plan, p),
      rehearse: () => colabOneStageShots(host),
      existing: async () => undefined,
      render,
      media: vi.fn(),
    },
    "",
    "draft",
    true,
  );
  expect(render).not.toHaveBeenCalled();
  expect(host.render).toHaveBeenCalledTimes(1);
  expect(plan.director?.messages.at(-1)?.text).toContain("待确认");
});

it("restores an unsplit rehearsal and keeps independent edits on the second half", async () => {
  const { plan, shot, host } = setup();
  shot.lines = plan.roles.map(({ id }) => ({
    id,
    who: id,
    text: "早。",
    mood: "自然",
    keep: true,
  }));
  await colabOneStageShots(host);
  const clip = shot.motion?.key;
  expect(clip).toBeTruthy();
  colabOneDramaInsert(plan, 0, 1, "cutaway");
  expect(plan.shots[2].stage).toBeUndefined();
  colabOneDramaRemove(plan, 1);
  expect(plan.shots).toHaveLength(1);
  expect(shot.motion?.key).toBe(clip);
  expect(shot.lines).toHaveLength(2);
  colabOneDramaInsert(plan, 0, 1, "cutaway");
  plan.shots[2].stage = colabOneStageDefault(plan.shots[2], plan);
  colabOneDramaRemove(plan, 1);
  expect(plan.shots).toHaveLength(2);
});

it("carries the director's contact and release times into review without changing the script", async () => {
  const { shot, host, plan } = setup();
  shot.desc = "她把纸袋放进对方手里。";
  delete shot.setup;
  await colabOneStageShots({
    ...host,
    write: async () => ({
      ...written,
      reason: "纸袋转手",
      beat: "道具交接",
      start: 43,
      end: 67,
    }),
  });
  delete shot.beatRange;
  const observation = colabOneDirectorObservation(plan, 0, "", "", []);
  expect(shot.setup).toBeUndefined();
  expect(observation.shot.beat).toBe("道具交接");
  expect(observation.shot.phases?.[1]).toBe("接稳后再松手");
  expect(observation.shot.plannedActionSeconds).toEqual([2.15, 3.35]);
});

it("writes a per-shot timeline, persists the actual source and invalidates edits", async () => {
  const { plan, shot, host, media, payload } = setup();
  const write = vi.fn(async (_input: unknown) => written);
  const app = { ...host, write };
  await colabOneStageShots(app);
  const input = write.mock.calls[0][0];
  expect(input).not.toHaveProperty("defaults");
  expect(JSON.stringify(input)).not.toContain("private");
  expect(host.render).toHaveBeenCalledWith(
    expect.objectContaining({ script: written.script.join("\n") }),
    host.signal,
  );
  expect(payload).toThrow("预览并确认");
  shot.motion!.enabled = true;
  expect(payload().shots[0].motion_video).toBe(media.render1);
  expect(JSON.stringify(payload())).not.toContain("sin(t)");
  const reopened = await colabOneOpenDramaFile(
    colabOneDramaFile(plan, media),
    new Set(),
    [],
  );
  expect(reopened.project.shots[0].stage).toEqual(shot.stage);
  expect(
    colabOneDramaMotionIssue(reopened.project.shots[0], reopened.project),
  ).toBe("");
  shot.stage!.layout.script += "\na = 1";
  expect(payload).toThrow("重新生成");
  await colabOneStageShots(app, "render", 0);
  expect(write).toHaveBeenCalledTimes(1);
  expect(shot.motion?.enabled).toBe(false);
  await colabOneStageShots(app, { revision: "抬高机位" }, 0);
  expect(write.mock.calls[1][0]).toMatchObject({
    previous: expect.stringContaining("a = 1"),
    force: true,
    revision: "抬高机位",
  });
  await colabOneStageShots(app, "preset", 0);
  expect(shot.stage?.layout.script).toBeUndefined();
});
it("repairs only fresh invalid scripts once and never submits a failed clip", async () => {
  const { host, shot, payload } = setup();
  const write = vi.fn(async (_input: unknown) => written);
  host.render.mockRejectedValue(new Error("白模脚本校验失败，行号 2 位置错误"));
  await expect(colabOneStageShots({ ...host, write })).rejects.toThrow(
    "位置错误",
  );
  expect(host.render).toHaveBeenCalledTimes(2);
  expect(write).toHaveBeenCalledTimes(2);
  expect(write.mock.calls[1][0]).toMatchObject({
    previous: written.script.join("\n"),
    diagnostic: expect.stringContaining("行号 2"),
  });
  expect(shot.motion).toBeUndefined();
  expect(payload).toThrow("重新生成");
  await expect(
    colabOneStageShots({ ...host, write }, "render"),
  ).rejects.toThrow("位置错误");
  expect(write).toHaveBeenCalledTimes(2);
});
it("rehearses empty sets with a camera and props only, never a dummy actor", async () => {
  const { plan, host, media, payload } = setup();
  const empty = colabOneDramaShot("cutaway");
  Object.assign(empty, {
    seconds: 3,
    desc: "雨伞在空巷里翻滚",
    camera: "跟随",
  });
  plan.shots = [empty];
  expect((await colabOneStageShots(host)).skipped).toBe(1);
  expect(host.render).not.toHaveBeenCalled();
  const write = vi.fn(async (_request: unknown) => ({
    ...written,
    beat: "沿街滚动",
    script: [
      'ball("umbrella",(t,0,.3),(.6,.6,.6),(1,0,0))',
      "camera((t,-4,1),(t,0,.5),45)",
    ],
  }));
  const result = await colabOneStageShots({ ...host, write });
  expect(result.pending).toEqual([0]);
  expect(write.mock.calls[0][0]).toMatchObject({ actors: [] });
  expect(empty.stage?.layout).toMatchObject({ count: 0, lead: 0, partner: 0 });
  expect(payload).toThrow("预览并确认");
  const { project } = await colabOneOpenDramaFile(
    colabOneDramaFile(plan, media),
    new Set(),
    [],
  );
  expect(project.shots[0].stage?.layout.script).toEqual(
    empty.stage?.layout.script,
  );
  empty.motion!.enabled = true;
  expect(payload().shots[0]).toMatchObject({
    motion_video: media.render1,
    cast_images: [],
  });
  await colabOneStageShots(host, "render", 0);
  expect(host.render).toHaveBeenCalledTimes(2);
  expect(empty.motion!.enabled).toBe(false);
  empty.excludeCast = true;
  empty.kind = "shot";
  empty.cast = ["r0"];
  await colabOneStageShots({ ...host, write });
  expect(write.mock.calls[1][0]).toMatchObject({ actors: [] });
});

it("reports a cleared cutaway script before rendering or exporting it", async () => {
  const { plan, host, media } = setup();
  const empty = colabOneDramaShot("cutaway");
  Object.assign(empty, { seconds: 3, desc: "一束花滚入水中" });
  plan.shots = [empty];
  await colabOneStageShots({
    ...host,
    write: async () => ({ ...written, script: "camera((0,-4,1),(0,0,0),45)" }),
  });
  const layout = empty.stage!.layout;
  const script = layout.script;
  for (const code of ["", "  "]) {
    layout.script = code;
    await expect(colabOneStageShots(host, "render", 0)).rejects.toThrow(
      "脚本为空",
    );
    expect(() => colabOneDramaFile(plan, media)).toThrow(
      "第 1 镜，白模脚本为空",
    );
  }
  expect(host.render).toHaveBeenCalledTimes(1);
  layout.script = script;
  expect(() => colabOneDramaFile(plan, media)).not.toThrow();
});

it("visits only pending current clips and never approves the next one", async () => {
  const { plan, host } = setup();
  const shots = Array.from({ length: 7 }, (_, i) => ({
    ...plan.shots[0],
    id: "visit" + i,
  }));
  plan.shots = shots;
  await colabOneStageShots(host);
  shots[1].stage!.use = false;
  shots[2].motion!.enabled = true;
  shots[3].desc += "另一角度";
  shots[4].locked = true;
  delete shots[5].motion!.generated;
  expect(colabOneNextDramaRehearsal(shots[0], plan)).toBe(6);
  expect(shots[6].motion!.enabled).toBe(false);
  expect(colabOneNextDramaRehearsal(shots[6], plan)).toBe(0);
  shots[0].motion!.enabled = true;
  expect(colabOneNextDramaRehearsal(shots[6], plan)).toBeUndefined();
});

it("respects the writer's skip and does not interpret a broken reply as a preset", async () => {
  const { host } = setup();
  const result = await colabOneStageShots({
    ...host,
    write: async () => ({ needed: false, reason: "静止对白" }),
  });
  expect(result.skipped).toBe(1);
  await expect(
    colabOneStageShots(
      { ...host, write: async () => ({ ...written, script: [] }) },
      "decide",
    ),
  ).rejects.toThrow("脚本");
  expect(host.render).not.toHaveBeenCalled();
});

it.each(["白模手部穿模", "白模接触落空"])(
  "returns %s to the writer once and holds the repaired shot for review",
  async (reason) => {
    const { host, shot, plan, payload } = setup();
    const previous = {
      ...shot,
      id: "prior",
      desc: "林双手护住花枝。",
      firstFrame: "private-photo",
    };
    plan.shots.unshift(previous);
    const input = colabOneStageInput(shot, plan);
    expect(input.previousShot?.description).toBe(previous.desc);
    expect(JSON.stringify(input)).not.toContain("private-photo");
    previous.scene = "另一地点";
    expect(colabOneStageInput(shot, plan).previousShot).toBeUndefined();
    plan.shots.shift();
    const write = vi.fn(async (_input: unknown) => written);
    host.render.mockRejectedValueOnce(
      new Error(reason + "，第 25 帧（1.00 秒）角色 2 的左手食指与 Stem 相交"),
    );
    await colabOneStageShots({ ...host, write });
    expect(write).toHaveBeenCalledTimes(2);
    expect(write.mock.calls[1][0]).toMatchObject({
      diagnostic: expect.stringContaining("角色 2 的左手食指"),
    });
    expect(shot.motion?.enabled).toBe(false);
    expect(payload).toThrow(/预览并确认/);
  },
);
