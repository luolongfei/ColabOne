import { describe, expect, it } from "vitest";
import {
  colabOneDramaRetakePlan,
  colabOneDramaPendingTakes,
  colabOneDramaPreviousTake,
  colabOneDramaReviewFrame,
  colabOneDramaRetakePreview,
} from "./colabOneDramaRetakes";
import { colabOneDramaReviewChange } from "./colabOneDramaProduction";
import { colabOneDramaActionNotes } from "./colabOneDramaAction";
import {
  colabOneDramaBeatFor,
  colabOneDramaBeatNotes,
  colabOneDramaBeats,
} from "./colabOneDramaBeats";
import {
  colabOneDramaShot,
  colabOneDramaProject,
  colabOneDramaSnapshot,
  type ColabOneDramaVersion,
} from "./colabOneShortDrama";

function sheet() {
  const plan = colabOneDramaProject();
  plan.roles = ["张侨", "姚菁", "方唯"].map((name, i) => ({
    name,
    id: String(i),
    photos: [],
    intro: "",
    personality: "",
  }));
  plan.shots = [
    colabOneDramaShot(),
    colabOneDramaShot("card"),
    colabOneDramaShot(),
    colabOneDramaShot(),
    colabOneDramaShot(),
  ];
  const [a, card, b, c] = plan.shots;
  a.cast = ["2", "0"];
  a.lines = [
    { id: "voice", who: "0", mood: "惊慌", text: "趴下！", keep: true },
  ];
  a.views = { "0": ["pic"] };
  a.lastFrame = "street";
  a.memo = "私人备注，别把这句话发给模型";
  Object.assign(a, colabOneDramaReviewChange(a, "动作太慢"));
  Object.assign(c, colabOneDramaReviewChange(c, "道具穿帮"));
  card.review = "retake";
  b.review = "retake";
  b.locked = true;
  return plan;
}
describe("director take decisions", () => {
  it("steps on the edit grid without crossing either end of a shot", () => {
    expect(colabOneDramaReviewFrame(11, 11, 3, -1)).toMatchObject({
      index: 0,
      total: 72,
    });
    const next = colabOneDramaReviewFrame(11 + 14 / 24, 11, 3, 1);
    expect(next.index).toBe(15);
    expect(colabOneDramaReviewFrame(next.time, 11, 3, -1).index).toBe(14);
    const end = colabOneDramaReviewFrame(14, 11, 3, 1);
    expect(end.index).toBe(71);
    expect(end.time).toBeLessThan(14);
  });
  it("previews the actual next take without altering the director's approved notes", () => {
    const p = sheet(),
      s = p.shots[0];
    const shot = colabOneDramaRetakePreview(s)!;
    expect(s.setup?.pace).toBe("自动");
    expect(shot.setup?.pace).toBe("迅速");
    expect(colabOneDramaRetakePreview(p.shots[2])).toBeUndefined();
    colabOneDramaRetakePlan(p, 0);
    expect(colabOneDramaActionNotes(shot, p.roles)).toEqual(
      colabOneDramaActionNotes(s, p.roles),
    );
  });
  it("applies issue labels only to the eligible takes on a snapshot", () => {
    const p = sheet(),
      prev = structuredClone(p),
      next = colabOneDramaSnapshot(p);
    expect(colabOneDramaPendingTakes(next.shots)).toEqual([0, 3]);
    expect(colabOneDramaRetakePlan(next, "marked")).toEqual([0, 3]);
    expect(p).toEqual(prev);
    for (const i of [1, 2, 4]) expect(next.shots[i]).toEqual(p.shots[i]);
    for (const i of [0, 3]) {
      const sh = next.shots[i];
      expect(sh.seed).not.toBe(p.shots[i].seed);
      expect(sh.take).toBe(2);
      expect(sh.review).toBeUndefined();
      for (const k of [
        "lines",
        "views",
        "lastFrame",
        "cast",
        "memo",
        "seconds",
      ] as const)
        expect(sh[k]).toEqual(p.shots[i][k]);
    }
    expect(next.shots[0].setup?.pace).toBe("迅速");
    expect(colabOneDramaActionNotes(next.shots[0], next.roles)).not.toContain(
      "私人备注",
    );
    expect(next.shots[3].setup?.retakeIssues).toBe("道具穿帮");
    expect(() => colabOneDramaRetakePlan(next, "marked")).toThrow();
    for (const i of [1, 2, 7])
      expect(() => colabOneDramaRetakePlan(next, i)).toThrow();
  });
  it("finds the most recent comparable draft at the same timecode", () => {
    const p = sheet(),
      next = colabOneDramaSnapshot(p);
    colabOneDramaRetakePlan(next, 0);
    const v: ColabOneDramaVersion = { task: "a", pass: "draft", plan: p };
    const versions = [{ ...v, plan: next }, v];
    expect(colabOneDramaPreviousTake(versions, next, 0)).toBe(v);
    expect(colabOneDramaPreviousTake(versions, next, 3)).toBeUndefined();
    next.shots[1].seconds++;
    expect(colabOneDramaPreviousTake(versions, next, 0)).toBeUndefined();
  });
  it("compiles an ordered two-person beat using episode aliases and drops removed roles", () => {
    const {
      shots: [s],
      roles,
    } = sheet();
    s.setup = {
      blockingBeat: "道具交接",
      initiator: "方唯",
      recipient: "张侨",
    };
    const cue = colabOneDramaBeatNotes(s, roles, true);
    expect(cue.toLowerCase()).toMatch(/performer 3.*performer 1.*before/);
    s.cast = ["0"];
    expect(colabOneDramaBeatNotes(s, roles, true)).not.toMatch(/performer 3/i);
    expect(colabOneDramaBeatNotes(s, roles, false)).not.toMatch(
      /performer [0-9]/i,
    );
    s.excludeCast = true;
    expect(colabOneDramaBeatNotes(s, roles, true)).toBe("");
  });
  it("recognizes a plain rescue description without an explicit beat", () => {
    const shot = colabOneDramaShot();
    shot.desc = "他一脚把那个劫匪踢开，并且救下了他的相亲对象。";
    expect(colabOneDramaBeatFor(shot)?.name).toBe("踢击解围");
    expect(colabOneDramaActionNotes(shot, [])).toContain("full-body side-on");
    shot.desc = "他把椅子踢开，看向窗外。";
    expect(colabOneDramaBeatFor(shot)).toBeUndefined();
  });
  it("does not confuse spoken instructions, props at rest or negated action with stage directions", () => {
    const {
      shots: [s],
    } = sheet();
    for (const prose of [
      "他说“把信封放在桌面上”。",
      "双手放在桌上。",
      "没有举枪还击。",
      "她慢慢坐下。",
    ]) {
      s.desc = prose;
      expect(colabOneDramaBeatFor(s)).toBeUndefined();
    }
    s.desc = "听见脚步，抬眼看向门口。";
    expect(colabOneDramaBeatFor(s)?.name).toBe("视线反应");
    s.setup!.blockingBeat = "不套用";
    expect(colabOneDramaBeatFor(s)).toBeUndefined();
    for (const b of colabOneDramaBeats) {
      s.setup = {
        blockingBeat: b.name,
        initiator: "画外来物",
        recipient: "无名角色",
      };
      expect(colabOneDramaBeatNotes(s, [], true)).toMatch(/^[ -~]{1,240}$/);
    }
  });
});
