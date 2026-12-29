import { describe, expect, it } from "vitest";
import {
  colabOneDramaCleanSource,
  colabOneDramaNeighborIssue,
} from "./colabOneDramaNeighborEdit";
import { colabOneDramaProject, colabOneDramaShot } from "./colabOneShortDrama";

function fixture() {
  const plan = colabOneDramaProject();
  plan.roles = [
    { id: "a", name: "阿月", intro: "", personality: "", photos: ["1"] },
  ];
  plan.shots = Array.from({ length: 3 }, () => ({
    ...colabOneDramaShot(),
    scene: "花房",
    cast: ["a"],
  }));
  return plan;
}
describe("repair a single shot between two clean takes", () => {
  it("requires the exact task and explicit, consistent clean-master evidence", () => {
    const params = { subtitle_burned_in: false, artifact_role: "clean_master" };
    const rc = { schema_version: 1, workflow_id: "short-drama-h3", params };
    const v = {
      id: "clean",
      kind: "video" as const,
      task_id: "task",
      filename: "标题_净版.mp4",
      run_config: rc,
    };
    expect(colabOneDramaCleanSource(v, "task")).toBe("clean");
    expect(colabOneDramaCleanSource(v, "old")).toBe("");
    for (const override of [
      { artifact_role: "subtitled_master" },
      { subtitle_burned_in: true },
      { params: {} },
      { params: { ...params, subtitle_burned_in: "false" } },
      { params: { artifact_role: "clean_master" } },
    ])
      expect(
        colabOneDramaCleanSource(
          { ...v, run_config: { ...rc, ...override } },
          "task",
        ),
      ).toBe("");
    expect(
      colabOneDramaCleanSource({ ...v, filename: "A_字幕版.mp4" }, "task"),
    ).toBe("");
    expect(colabOneDramaCleanSource({ ...v, run_config: null }, "task")).toBe(
      "",
    );
  });
  it("allows a compatible middle take without changing the plan or disconnecting predecessors", () => {
    const p = fixture();
    p.shots[1].continueFrom = p.shots[0].id;
    p.shots[2].firstFrame = "anchor";
    p.shots[0].locked = true;
    const before = JSON.stringify(p);
    expect(colabOneDramaNeighborIssue(p, 1)).toBe("");
    expect(JSON.stringify(p)).toBe(before);
    for (const n of [0, 2, 3, -1])
      expect(colabOneDramaNeighborIssue(p, n)).not.toBe("");
  });
  it("refuses to recycle a dependent successor, inconsistent framing or an obsolete cast", () => {
    for (const update of [
      { continueFrom: "prior" },
      { review: "retake" as const },
      { frame: "全景" },
      { scene: "卧室" },
      { kind: "card" as const },
      { excludeCast: true },
      { cast: [] },
      { cast: ["other"] },
    ]) {
      const p = fixture();
      Object.assign(p.shots[2], update);
      expect(colabOneDramaNeighborIssue(p, 1)).not.toBe("");
    }
    const p = fixture();
    p.shots[0].setup!.angle = "俯拍";
    p.shots[2].setup!.angle = "仰拍";
    expect(colabOneDramaNeighborIssue(p, 1)).toContain("机位");
  });
  it("respects a locked take, manual composition, and the two-frame budget", () => {
    const p = fixture();
    const mid = p.shots[1];
    mid.locked = true;
    expect(colabOneDramaNeighborIssue(p, 1)).toContain("锁定");
    mid.locked = false;
    mid.image = "manual";
    expect(colabOneDramaNeighborIssue(p, 1)).toContain("手工构图");
    mid.image = "";
    p.roles[0].photos = Array.from({ length: 8 }, (_, i) => String(i));
    mid.views = { a: p.roles[0].photos };
    expect(colabOneDramaNeighborIssue(p, 1)).toContain("名额");
  });
});
