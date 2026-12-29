import { describe, expect, it } from "vitest";
import {
  colabOneDramaCameras,
  colabOneDramaCameraFor,
  colabOneDramaCameraPlan,
  colabOneDramaCameraBlock,
  colabOneDramaUseCamera,
  colabOneDramaDirectCamera,
} from "./colabOneDramaCameras";
import {
  colabOneDramaShot,
  colabOneDramaProject,
  colabOneDramaPayload,
  colabOneDramaSnapshot,
  colabOneDramaMatches,
} from "./colabOneShortDrama";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";

const find = (name: string) =>
  colabOneDramaCameras.find((c) => c.name === name)!;
describe("Classic camera techniques", () => {
  it("holds the observer side across two views through shutters without inventing a listener", () => {
    const watcher = colabOneDramaShot();
    watcher.cast = ["one"];
    watcher.desc = "她从百叶窗缝窥视屋内";
    const insert = colabOneDramaShot("cutaway");
    insert.desc = "透过窗缝，只见灯下的账本";
    const choices = colabOneDramaCameraPlan(
      [watcher, insert],
      [{ camera_name: "过肩镜头" }, { camera_name: "过肩镜头" }],
    );
    expect(choices.map(({ camera }) => camera.name)).toEqual([
      "框式构图",
      "移焦",
    ]);
  });
  it("applies real framing and camera prompts, preserving all approved script and reference fields", () => {
    const project = colabOneDramaProject();
    const shot = colabOneDramaShot();
    project.roles = [
      { id: "l", name: "林", photos: ["view"], intro: "", personality: "" },
    ];
    shot.lines = [
      { who: "l", text: "有谁在吗？", id: "line", keep: true, mood: "试探" },
    ];
    Object.assign(shot, {
      desc: "她打开盒子。",
      firstFrame: "first",
      lastFrame: "last",
      continuity: "右手开盖",
      take: 2,
      seed: 308,
    });
    project.shots = [shot];
    const was = colabOneDramaSnapshot(project);
    const payload = () =>
      colabOneDramaPayload(
        project,
        "draft",
        (key) => key,
        () => "",
      ).shots[0];
    const before = payload();
    const camera = find("物件主观镜头");
    colabOneDramaUseCamera(shot, camera);
    expect(colabOneDramaCameraFor(shot)).toBe(camera);
    expect(colabOneDramaMatches(project, was)).toBe(false);
    expect(payload()).toEqual({
      ...before,
      framing: before.framing,
      camera_motion: expect.stringContaining(camera.movement),
      visual_prompt: expect.stringContaining(camera.english),
    });
    expect(payload().camera_motion).toContain("首尾构图");
    expect(
      payload().visual_prompt.startsWith(
        before.visual_prompt.split(" Locked Off")[0],
      ),
    ).toBe(true);
    expect(payload().visual_prompt).not.toContain("Locked Off");
    expect(payload().camera_motion.length).toBeLessThanOrEqual(160);
    shot.camera = "我自己写的移动轨迹";
    expect(colabOneDramaCameraFor(shot)).toBeUndefined();
  });
  it("uses valid suggestions while avoiding actors in empty shots, time jumps over dialogue and changes to locked or title shots", () => {
    const shot = colabOneDramaShot();
    shot.desc = "她翻开一个盒子";
    shot.cast = ["l"];
    shot.lines = [{ who: "l", text: "啊", mood: "", id: "1", keep: true }];
    const empty = colabOneDramaShot("cutaway");
    empty.desc = "天亮了，云影在地面流转。";
    const locked = { ...colabOneDramaShot(), locked: true };
    const card = colabOneDramaShot("card");
    const p = colabOneDramaCameraPlan(
      [shot, empty, card, locked],
      [{ camera_name: "过肩镜头" }, { camera_name: "缓慢推轨" }],
    );
    expect(p.map((x) => x.camera.name)).toEqual(["物件主观镜头", "延时摄影"]);
    expect(
      colabOneDramaCameraPlan([shot], [{ camera_name: "移焦" }])[0].camera.name,
    ).toBe("移焦");
    expect(
      colabOneDramaCameraPlan([shot], [{ camera_name: "未知拍法" }])[0].camera
        .name,
    ).toBe("物件主观镜头");
    expect(() => colabOneDramaUseCamera(locked, find("物件主观镜头"))).toThrow(
      "解锁",
    );
    expect(() => colabOneDramaUseCamera(card, find("缓慢推轨"))).toThrow(
      "时间字幕",
    );
    expect(colabOneDramaCameraBlock(find("延时摄影"), shot)).toBeTruthy();
    expect(
      colabOneDramaCameraBlock(find("过肩镜头"), { ...shot, cast: ["l", "b"] }),
    ).toBe("");
    expect(
      colabOneDramaCameraBlock(find("过肩镜头"), {
        ...shot,
        cast: ["l", "b"],
        excludeCast: true,
      }),
    ).toBeTruthy();
  });
  it("combines camera travel, composition, angle and focus without overwriting framing", () => {
    const sh = colabOneDramaShot();
    sh.cast = ["a", "b"];
    for (const technique of ["推轨", "过肩镜头", "低机位仰拍", "移焦"])
      colabOneDramaDirectCamera(sh, find(technique));
    expect(colabOneDramaCameraFor(sh)?.name).toBe("推轨");
    expect(sh.camera).not.toContain("首尾");
    expect(sh.setup).toEqual({
      pace: "自动",
      composition: "过肩镜头",
      angle: "低机位仰拍",
      focus: "移焦",
    });
    expect(sh.frame).toBe("中景");
  });
  it("keeps the optional style and manual shot choice across file round trips", async () => {
    expect(new Set(colabOneDramaCameras.map((c) => c.name)).size).toBe(
      colabOneDramaCameras.length,
    );
    const p = colabOneDramaProject();
    p.autoCamera = true;
    p.shots = [colabOneDramaShot("cutaway")];
    colabOneDramaUseCamera(p.shots[0], find("深焦摄影"));
    const imported = await colabOneOpenDramaFile(
      colabOneDramaFile(p, {}),
      new Set(),
      [],
    );
    expect(imported.project.autoCamera).toBe(true);
    expect(colabOneDramaCameraFor(imported.project.shots[0])?.name).toBe(
      "深焦摄影",
    );
  });
});
