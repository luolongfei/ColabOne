import { describe, expect, it } from "vitest";
import {
  colabOneDramaAddLine,
  colabOneDramaArrange,
  colabOneDramaDirection,
  colabOneDramaInsert,
  colabOneDramaMatches,
  colabOneDramaParse,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaRefs,
  colabOneDramaRemove,
  colabOneDramaShot,
  colabOneDramaSnapshot,
  colabOneDramaSpeechSeconds,
} from "./colabOneShortDrama";

const roles = ["林安", "何夏", "周明"].map((name, i) => ({
  id: "r" + i,
  name,
  personality: "沉稳",
  intro: "",
  photos: Array.from({ length: 12 }, (_, j) => i + "-" + j),
}));
describe("Short drama production", () => {
  it("isolates dialogue from localized notes and always honors later edits", () => {
    const p = colabOneDramaProject();
    p.roles = roles;
    const s = colabOneDramaShot();
    s.cast = [roles[0].id];
    s.desc = "深夜，她看向被风吹开的窗。";
    s.lines = [
      {
        id: "line",
        who: roles[0].id,
        text: "你听见了吗？",
        mood: "焦急",
        keep: true,
      },
    ];
    p.shots = [s];
    const notes = {
      action: "At night the camera tracks the woman turning to the window.",
      ambience: "Wind outside.",
      voices: ["Anxious and hushed."],
    };
    for (const invalid of [
      { ...notes, voices: [] },
      { ...notes, action: "深夜，她看向窗户。" },
      { ...notes, action: "Speech <d>not a line</d>" },
      { ...notes, ambience: "Rain.\nMore." },
    ])
      expect(colabOneDramaDirection(s, p, invalid)).toBeUndefined();
    s.direction = colabOneDramaDirection(s, p, notes);
    const render = () =>
      colabOneDramaPayload(
        p,
        "draft",
        (key) => key,
        () => "",
      );
    const request = render();
    expect(request.style).toBe("");
    const shot = request.shots[0];
    expect(shot.visual_prompt.startsWith(notes.action)).toBe(true);
    expect(shot.visual_prompt).toContain("Locked Off");
    expect(shot.sfx_prompt).toBe(notes.ambience);
    expect(shot.dialogues[0].speaker_name).toBe(shot.cast_image_names[0]);
    expect(shot.dialogues[0].emotion_prompt).toBe(notes.voices[0]);
    expect(shot.dialogues[0].text_primary).toBe("你听见了吗？");
    expect(JSON.stringify(request)).not.toContain("深夜");
    s.camera = "高位俯视";
    expect(render().shots[0].visual_prompt).toContain(s.desc);
    expect(render().shots[0].camera_motion).toBe(s.camera);
    s.camera = "固定";
    s.lines[0].text = "谁在那里？";
    expect(render().shots[0].dialogues[0].text_primary).toBe("谁在那里？");
    expect(render().style).toBe(p.style);
  });
  it("does not narrate a pictured actor's profile or use it as a scene endpoint", () => {
    const p = colabOneDramaProject();
    p.roles = roles;
    const sh = colabOneDramaShot("reaction");
    sh.cast = [roles[0].id];
    p.shots = [sh];
    const [shot] = colabOneDramaPayload(
      p,
      "draft",
      (id) => id,
      () => "",
    ).shots;
    expect(shot.visual_prompt.startsWith(sh.desc)).toBe(true);
    expect(shot.visual_prompt).not.toContain(roles[0].name);
    expect(shot.cast_images).toHaveLength(9);
    expect(shot.start_keyframe).toBe("");
    expect(shot.end_keyframe).toBeUndefined();
    expect(shot.dialogues).toEqual([]);
  });
  it("estimates dialogue time and leaves room between turns", () => {
    expect(colabOneDramaSpeechSeconds([{ text: "   " }])).toBe(0);
    expect(colabOneDramaSpeechSeconds([{ text: "你那儿能看见海吗？" }])).toBe(
      3,
    );
    expect(
      colabOneDramaSpeechSeconds([
        { text: "你那儿能看见海吗？" },
        { text: "我在老地方，你在哪里？" },
      ]),
    ).toBeGreaterThan(4);
    expect(
      colabOneDramaSpeechSeconds([{ text: "Have you seen the sea?" }]),
    ).toBe(3);
    expect(
      colabOneDramaSpeechSeconds([{ text: "等一下。".repeat(24) }]),
    ).toBeGreaterThan(15);
  });
  it("reserves the composition and rotates across every actor before repeating", () => {
    const sh = colabOneDramaShot();
    sh.cast = roles.map((r) => r.id);
    sh.image = "scene";
    sh.priority.r2 = "2-8";
    expect(colabOneDramaRefs(sh, roles).map((v) => v.photo)).toEqual([
      "0-0",
      "1-0",
      "2-8",
      "0-1",
      "1-1",
      "2-0",
      "0-2",
      "1-2",
    ]);
    sh.image = "";
    expect(colabOneDramaRefs(sh, roles)).toHaveLength(9);
  });
  it("adds a speaker immediately and only reuses an unfilled line", () => {
    const sh = colabOneDramaShot();
    const id = colabOneDramaAddLine(sh, "r2");
    expect(sh.lines[0]).toMatchObject({ id, who: "r2", text: "" });
    expect(colabOneDramaAddLine(sh, "r1")).toBe(id);
    sh.lines[0].text = "台词";
    expect(colabOneDramaAddLine(sh, "r0")).not.toBe(id);
    expect(sh.lines).toHaveLength(2);
  });
  it("splits and rejoins at the original dialogue boundary without losing edits", () => {
    const p = colabOneDramaProject();
    p.roles = roles;
    p.shots = colabOneDramaParse(
      "站台。\n林安（小声）：下雨了。\n何夏：带伞了吗？",
      roles,
    );
    expect(p.shots[0].lines[0].mood).toBe("小声");
    const original = colabOneDramaSnapshot(p);
    colabOneDramaInsert(p, 0, 1, "reaction");
    expect(p.shots[1].cast).toEqual(["r1"]);
    expect(p.shots.map((s) => s.lines.length)).toEqual([1, 0, 1]);
    colabOneDramaRemove(p, 1);
    expect(colabOneDramaMatches(p, original)).toBe(true);
    colabOneDramaInsert(p, 0, 1, "cutaway");
    p.shots[2].camera = "侧移";
    colabOneDramaRemove(p, 1);
    expect(p.shots[1].camera).toBe("侧移");
    expect(p.shots[0].lines[0].text).toBe("下雨了。");
  });
  it("keeps the approved shot plan between passes and rejects unmapped speakers", () => {
    const p = colabOneDramaProject();
    p.roles = roles;
    const raw = {
      desc: "站台上两个人在等车。",
      cast: ["林安"],
      lines: [{ who: "r1", text: "好久不见。" }],
    };
    expect(() =>
      colabOneDramaArrange([{ ...raw, cast: ["陌生人"] }], roles),
    ).toThrow(/角色/);
    p.shots = colabOneDramaArrange([raw], roles);
    colabOneDramaInsert(p, 0, -1, "card");
    const first = colabOneDramaPayload(
      p,
      "draft",
      (id) => id,
      () => "image",
    );
    const second = colabOneDramaPayload(
      p,
      "final",
      (id) => id,
      () => "image",
    );
    expect(first.shots).toEqual(second.shots);
    expect(first.shots[0].cast_image_names.slice(0, 2)).toEqual([
      "林安",
      "何夏",
    ]);
    expect(first.shots[1].start_keyframe).toBe("image");
    const plan = colabOneDramaSnapshot(p);
    p.shots[0].locked = true;
    expect(colabOneDramaMatches(p, plan)).toBe(true);
    p.shots[0].seconds++;
    expect(colabOneDramaMatches(p, plan)).toBe(false);
  });
});

describe("Short drama keyframes", () => {
  it("reserves endpoints independently of cast and composition photos", () => {
    const p = colabOneDramaProject();
    p.roles = roles;
    const sh = colabOneDramaShot();
    sh.firstFrame = "begin";
    sh.lastFrame = "end";
    sh.image = "composition";
    sh.cast = roles.map((r) => r.id);
    p.shots = [sh];
    const render = () =>
      colabOneDramaPayload(
        p,
        "draft",
        (id) => id,
        () => "",
      ).shots[0];
    expect(render()).toMatchObject({
      start_keyframe: "begin",
      end_keyframe: "end",
      scene_image: "composition",
      cast_images: ["0-0", "1-0", "2-0", "0-1", "1-1", "2-1"],
    });
    sh.excludeCast = true;
    colabOneDramaAddLine(sh, "r0");
    sh.lines[0].text = "你看。";
    expect(render().cast_images).toEqual([]);
    expect(render().visual_prompt).toContain("画外音");
    expect(render().visual_prompt).not.toContain("林安");
    expect(render().dialogues[0].text_primary).toBe("你看。");
    expect(
      colabOneDramaPayload(
        p,
        "final",
        (id) => id,
        () => "",
      ).shots[0],
    ).toEqual(render());
  });
  it("can start with only an ending and no script or characters", () => {
    const p = colabOneDramaProject();
    const sh = colabOneDramaShot();
    sh.lastFrame = "last";
    p.shots = [sh];
    const [out] = colabOneDramaPayload(
      p,
      "draft",
      (id) => id,
      () => "",
    ).shots;
    expect(out.visual_prompt).toContain("尾帧");
    expect(out.start_keyframe).toBe("");
    expect(out.end_keyframe).toBe("last");
    expect(out.cast_images).toHaveLength(0);
  });
  it("keeps the outer anchors when splitting and rejoining dialogue", () => {
    const p = colabOneDramaProject();
    p.roles = roles;
    p.shots = colabOneDramaParse("林安：早。\n何夏：早。", roles);
    p.shots[0].firstFrame = "one";
    p.shots[0].lastFrame = "two";
    const original = colabOneDramaSnapshot(p);
    colabOneDramaInsert(p, 0, 1, "cutaway");
    expect(p.shots.map((s) => [s.firstFrame, s.lastFrame])).toEqual([
      ["one", undefined],
      [undefined, undefined],
      [undefined, "two"],
    ]);
    colabOneDramaRemove(p, 1);
    expect(colabOneDramaMatches(p, original)).toBe(true);
    colabOneDramaInsert(p, 0, 1, "cutaway");
    p.shots[2].firstFrame = "three";
    colabOneDramaRemove(p, 1);
    expect(p.shots[1].firstFrame).toBe("three");
  });
});
