import { describe, expect, it } from "vitest";
import {
  colabOneDramaAddLine,
  colabOneDramaArrange,
  colabOneDramaCast,
  colabOneDramaDirection,
  colabOneDramaLines,
  colabOneDramaMatches,
  colabOneDramaParse,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
  colabOneDramaSnapshot,
  type ColabOneDramaPlan,
} from "./colabOneShortDrama";
import {
  colabOneDramaParticipants,
  colabOneDramaSetDelivery,
} from "./colabOneDramaSpeech";
import {
  colabOneDramaAction,
  colabOneDramaLineCue,
} from "./colabOneDramaAction";
import { colabOneDramaDirectionInput } from "./colabOneDramaDirection";
import {
  colabOneDramaDirectorInput,
  colabOneDramaDirectorPlan,
} from "./colabOneDramaDirectorPlan";
import { colabOneDirectorObservation } from "./colabOneDramaDirectorRun";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import { colabOneDramaProduction } from "./colabOneDramaProduction";
import {
  colabOneStageEligible,
  colabOneStageInput,
} from "./colabOneDramaStage";
import {
  colabOneDramaSubtitlePlanSignature,
  colabOneEstimateDramaCues,
  colabOneParseDramaASSTimeline,
} from "./colabOneDramaSubtitles";

const render = (plan: ColabOneDramaPlan) =>
  colabOneDramaPayload(
    plan,
    "draft",
    (key) => key,
    () => "",
  ).shots[0];

function project() {
  const p = colabOneDramaProject();
  p.roles = ["沈棠", "顾砚舟"].map((name, i) => ({
    name,
    id: "r" + i,
    intro: "",
    personality: "克制",
    photos: ["f" + i],
  }));
  p.story =
    "雨水冲刷车窗。\n旁白（平静）：雨又下了。\n顾砚舟（内心独白，迟疑）：快趴下！\n沈棠：等我。";
  p.shots = colabOneDramaParse(p.story, p.roles);
  return p;
}

describe("Short drama line delivery", () => {
  it("keeps a voiceover-only cutaway and a script with no roles free of faces", () => {
    const p = colabOneDramaProject();
    const s = colabOneDramaShot("cutaway");
    s.desc = "站台空无一人。";
    p.shots = [s];
    colabOneDramaAddLine(s, "");
    s.lines[0].text = "快趴下！";
    expect(s.kind).toBe("cutaway");
    expect(s.lines[0]).toMatchObject({ who: "", delivery: "narration" });
    expect(colabOneStageEligible(s, p)).toBe(true);
    expect(colabOneStageInput(s, p).actors).toEqual([]);
    expect(render(p)).toMatchObject({
      cast_images: [],
      dialogues: [
        {
          delivery: "narration",
          speaker_name: "Narrator",
          text_primary: "快趴下！",
        },
      ],
    });
    expect(render(p).visual_prompt).toContain("No visible speech");
    expect(colabOneDramaLineCue(s)).toBeUndefined();
    p.shots = colabOneDramaParse("旁白：灯熄了。", []);
    expect(p.shots[0].desc).not.toContain("交谈");
    expect(render(p).dialogues[0].speaker_name).toBe("Narrator");
    const next = colabOneDramaDirectorPlan(p, {
      shots: [
        { source_id: p.shots[0].id, kind: "cutaway", desc: "灯光熄灭。" },
      ],
    });
    expect(render(next.plan).dialogues).toEqual(render(p).dialogues);
  });

  it("separates stage and voice casts and binds hidden thoughts to the global performer", () => {
    const p = project(),
      s = p.shots[0];
    expect(colabOneDramaCast(s)).toEqual(["r0"]);
    expect(colabOneDramaParticipants(s)).toContain("r1");
    expect(colabOneStageInput(s, p).actors.map((a) => a.name)).toEqual([
      "沈棠",
    ]);
    expect(colabOneDramaAction(s)).toMatchObject({
      urgent: false,
      drop: false,
    });
    const input = colabOneDramaDirectionInput(p, s);
    expect(input.cast.map((r) => r.name)).toEqual(["沈棠"]);
    expect(input.dialogue[1]).toMatchObject({
      speaker: "顾砚舟",
      delivery: "inner",
      alias: "performer 2",
      offscreen_profile: "克制",
      mood: "迟疑",
    });
    expect(render(p).dialogues.map((l) => l.speaker_name)).toEqual([
      "Narrator",
      "顾砚舟",
      "沈棠",
    ]);
    const technical = {
      action: "Performer 1 looks outside.",
      ambience: "Rain.",
      voices: ["Neutral", "Quiet", "Firm"],
    };
    expect(
      colabOneDramaDirection(s, p, {
        ...technical,
        action: "Performer 2 speaks.",
      }),
    ).toBeUndefined();
    s.direction = colabOneDramaDirection(s, p, technical);
    expect(render(p)).toMatchObject({
      cast_images: ["f0"],
      dialogues: [
        {
          speaker_name: "Narrator",
          delivery: "narration",
          emotion_prompt: "Neutral",
        },
        {
          speaker_name: "performer 2",
          delivery: "inner",
          emotion_prompt: "Quiet",
        },
        { speaker_name: "performer 1", emotion_prompt: "Firm" },
      ],
    });
    expect(render(p).dialogues[2]).not.toHaveProperty("delivery");
    expect(
      colabOneDirectorObservation(p, 0, "", "", []).shot.lines[1].delivery,
    ).toBe("inner");
    expect(colabOneDramaProduction(p).scenes[0].rows[0]).toMatchObject({
      cast: "沈棠",
      voiceover: "旁白、顾砚舟（内心独白）",
      issues: [],
    });
  });

  it("lets a visible actor think silently and invalidates stale speech cues without changing old dialogue", () => {
    const p = project(),
      s = p.shots[0];
    s.cast = ["r0"];
    s.lines = [s.lines[2]];
    s.direction = colabOneDramaDirection(s, p, {
      action: "Performer 1 speaks.",
      ambience: "Rain.",
      voices: ["Soft"],
    });
    const original = colabOneDramaSnapshot(p);
    const signature = colabOneDramaSubtitlePlanSignature(p);
    s.lines[0].delivery = "dialogue";
    expect(colabOneDramaMatches(p, original)).toBe(true);
    expect(colabOneDramaSubtitlePlanSignature(p)).toBe(signature);
    colabOneDramaSetDelivery(s, s.lines[0], "inner", "r0");
    expect(colabOneDramaDirection(s, p)).toBeUndefined();
    expect(render(p).cast_images).toEqual(["f0"]);
    expect(render(p).visual_prompt).toContain("Keep all lips still");
    expect(colabOneDramaSubtitlePlanSignature(p)).not.toBe(signature);
    expect(colabOneDramaMatches(p, original)).toBe(false);
    s.cast = [];
    expect(render(p).cast_images).toEqual([]);
    colabOneDramaSetDelivery(s, s.lines[0], "narration", "r0");
    expect(s.lines[0].who).toBe("");
    s.locked = true;
    colabOneDramaSetDelivery(s, s.lines[0], "dialogue", "r0");
    expect(s.lines[0].delivery).toBe("narration");
  });

  it("keeps delivery metadata through editing, preserving old-provider echoes and rejecting bad roles", () => {
    const p = project();
    const input = colabOneDramaDirectorInput(p, "只改变镜头焦距");
    const row = input.current[0];
    expect(row.lines.map((l) => l.delivery)).toEqual([
      "narration",
      "inner",
      undefined,
    ]);
    const { plan } = colabOneDramaDirectorPlan(p, {
      shots: [
        {
          ...row,
          lines: row.lines.map(({ who, text, mood }) => ({ who, text, mood })),
        },
      ],
    });
    expect(plan.shots[0].lines).toEqual(p.shots[0].lines);
    expect(() =>
      colabOneDramaLines(
        [{ who: "", delivery: "inner", text: "吓人。" }],
        p.roles,
      ),
    ).toThrow(/角色/);
    expect(() =>
      colabOneDramaArrange(
        [
          {
            desc: "空镜",
            lines: [{ who: "r1", text: "别动", delivery: "fake" }],
          },
        ],
        p.roles,
      ),
    ).toThrow(/台词类型/);
    expect(() =>
      colabOneDramaParse("陌生人（内心独白）：别动", p.roles),
    ).toThrow(/陌生人/);
    p.roles.pop();
    expect(() => render(p)).toThrow(/角色/);
  });

  it("round-trips the project and keeps metadata outside subtitle text", async () => {
    const p = project();
    const png = "data:image/png;base64,AQ==";
    const { project: next } = await colabOneOpenDramaFile(
      colabOneDramaFile(p, { f0: png, f1: png }),
      new Set(),
      [],
    );
    expect(next.shots[0].lines[0].who).toBe("");
    expect(next.shots[0].lines[1].who).toBe(next.roles[1].id);
    expect(render(next).dialogues).toEqual(render(p).dialogues);
    const captions = colabOneEstimateDramaCues(next);
    expect(captions.map((cue) => cue.speaker)).toEqual([
      "旁白",
      "顾砚舟（内心独白）",
      "沈棠",
    ]);
    expect(captions.map((cue) => cue.text)).toEqual([
      "雨又下了",
      "快趴下",
      "等我",
    ]);
    const parsed = colabOneParseDramaASSTimeline(
      "Dialogue: 0,0:00:01.00,0:00:02.00,Default,performer 2（内心独白）,0,0,0,,快趴下！",
      next.roles,
    );
    expect(parsed?.cues[0]).toMatchObject({
      speaker: "顾砚舟（内心独白）",
      text: "快趴下",
    });
  });
});
