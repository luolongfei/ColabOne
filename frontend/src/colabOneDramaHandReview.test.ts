import { describe, expect, it } from "vitest";
import { colabOneDramaShot } from "./colabOneShortDrama";
import { colabOneDramaHandReviews } from "./colabOneDramaHandReview";
import type { ColabOneDirectorReport } from "./colabOneDramaDirectorRun";

function movieShot(desc: string) {
  return { ...colabOneDramaShot(), desc, cast: ["a", "b"] };
}
const uncertain: ColabOneDirectorReport = {
  index: 0,
  title: "回望",
  seconds: 2,
  verdict: "uncertain",
  reason: "袖口挡住手指，看不清具体接触点",
  issues: [],
  fix: "",
};

describe("human checks before final delivery", () => {
  it("keeps actual contact, prop transfer and sleeve motion linked to their shot numbers", () => {
    const shots = [
      movieShot("她抬头看向雨幕"),
      movieShot("伸手扶住她，掌心碰到手腕"),
      movieShot("顾先生抽出一叠钞票递给她"),
      movieShot("她把银色手枪收回袖中"),
      movieShot("他脱下西装外套，披上她的肩头"),
      movieShot("她握住衣角"),
      { ...movieShot("看向对方"), frame: "掌心转近景" },
      { ...movieShot("双方同时入画"), setup: { blockingBeat: "道具交接" } },
    ];
    expect(
      colabOneDramaHandReviews(shots, []).map((r) => [r.index, r.focus]),
    ).toEqual([
      [1, "手部接触"],
      [2, "道具交接"],
      [3, "手部接触"],
      [4, "手部接触"],
      [5, "手部接触"],
      [6, "手部接触"],
      [7, "道具交接"],
    ]);
  });

  it("tracks palm support and the two sides of a sleeve reveal", () => {
    const shots = [
      "他扶臂托掌",
      "两人对视",
      "她抽回左手，退开半步",
      "银色道具从右袖口滑出",
      "她把道具收回右袖",
      "他没有扶臂托掌",
      "雨水滑过袖口",
    ].map((desc) => ({ ...movieShot(desc), scene: "车站" }));
    expect(colabOneDramaHandReviews(shots, []).map((s) => s.index)).toEqual([
      0, 1, 2, 3, 4,
    ]);
  });
  it("includes the intervening two-shot while the same pair remains in contact", () => {
    const shots = ["她在他怀里抬头", "他们同时看向远处", "她从他怀里退开"].map(
      (desc) => ({ ...movieShot(desc), scene: "车站" }),
    );
    expect(colabOneDramaHandReviews(shots, []).map((s) => s.index)).toEqual([
      0, 1, 2,
    ]);
    shots[1].frame = "脸部特写";
    expect(colabOneDramaHandReviews(shots, []).map((s) => s.index)).toEqual([
      0, 2,
    ]);
    shots[1].frame = "中景";
    shots[1].scene = "餐厅";
    expect(colabOneDramaHandReviews(shots, []).map((s) => s.index)).toEqual([
      0, 2,
    ]);
  });
  it("skips cards, offscreen requests, props in the background, and dialogue", () => {
    const a = movieShot("她伸手拿起礼盒");
    const line = {
      id: "l",
      text: "请把礼盒递给他",
      who: "a",
      mood: "",
      keep: true,
    };
    const base = movieShot("手持镜头跟拍。她说“把票递给我”。他没有伸手");
    expect(
      colabOneDramaHandReviews(
        [
          { ...a, kind: "card" },
          { ...a, kind: "cutaway" },
          { ...a, excludeCast: true },
          { ...a, cast: [], lines: [{ ...line, delivery: "inner" }] },
          {
            ...base,
            setup: { props: "桌上有手枪", propContinuity: "上镜曾握住礼盒" },
            lines: [line],
          },
          movieShot("他抽出时间，抓住机会，说出了心事"),
          movieShot("两人对视，镜头推到眼睛"),
        ],
        [],
      ),
    ).toEqual([]);
  });
  it("retains a hand check after general approval and distinguishes model doubt from a new take", () => {
    const shot = movieShot("他低头看了看");
    expect(colabOneDramaHandReviews([shot], [uncertain])[0]).toMatchObject({
      status: "AI 证据不足",
      focus: "手部疑点",
    });
    const prop = { ...movieShot("她接过信封"), review: "retain" as const };
    const passed = { ...uncertain, verdict: "pass" as const, reason: "已接稳" };
    const first = colabOneDramaHandReviews([prop], [passed])[0];
    expect(first).toMatchObject({
      status: "AI 未报异常",
      focus: "道具交接",
      retake: false,
    });
    expect(colabOneDramaHandReviews([prop], [uncertain])[0].key).not.toBe(
      first.key,
    );
    expect(
      colabOneDramaHandReviews([{ ...prop, take: prop.take + 1 }], [passed])[0]
        .key,
    ).not.toBe(first.key);
    expect(
      colabOneDramaHandReviews([{ ...prop, review: "retake" }], [passed])[0]
        .retake,
    ).toBe(true);
  });
});
