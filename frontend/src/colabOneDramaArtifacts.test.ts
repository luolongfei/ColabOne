import { beforeEach, describe, expect, it } from "vitest";
import {
  buildColabOneDramaShelfItems,
  organizeColabOneDramaOutputGroups,
  parseColabOneChineseOrArabicInt,
  parseColabOneDramaOutputMeta,
  parseColabOneDramaProjectMeta,
} from "./colabOneDramaArtifacts";
import {
  buildColabOneDramaReviewKey,
  cycleColabOneDramaReviewStatus,
  getColabOneDramaReviewStatus,
  reloadColabOneDramaReviewStatusMap,
  setColabOneDramaReviewStatus,
} from "./colabOneDramaReviewStatus";
import { groupColabOneOutputs } from "./colabOneOutputGallery";
import {
  colabOneDramaProject,
  colabOneDramaSnapshot,
  type ColabOneDramaProject,
} from "./colabOneShortDrama";
import type { WorkflowOutput } from "./types";

function makeDramaOutput(
  overrides: Partial<WorkflowOutput> & { id: string; filename: string },
): WorkflowOutput {
  return {
    workflow_id: "short-drama-h3",
    workflow_name: "短剧片场 · MiniMax H3",
    kind: "video",
    extension: "mp4",
    mime: "video/mp4",
    size: 4_000_000,
    created_at: 1798400000,
    elapsed: 120,
    ...overrides,
  };
}

function makeProject(
  id: string,
  title: string,
  extra?: Partial<ColabOneDramaProject>,
): ColabOneDramaProject {
  const proj = colabOneDramaProject();
  proj.id = id;
  proj.title = title;
  Object.assign(proj, extra);
  return proj;
}

describe("parseColabOneChineseOrArabicInt", () => {
  it("parses arabic and Chinese chapter/episode numbers", () => {
    expect(parseColabOneChineseOrArabicInt("01")).toBe(1);
    expect(parseColabOneChineseOrArabicInt("12")).toBe(12);
    expect(parseColabOneChineseOrArabicInt("一")).toBe(1);
    expect(parseColabOneChineseOrArabicInt("五")).toBe(5);
    expect(parseColabOneChineseOrArabicInt("十")).toBe(10);
    expect(parseColabOneChineseOrArabicInt("十三")).toBe(13);
    expect(parseColabOneChineseOrArabicInt("二十五")).toBe(25);
    expect(parseColabOneChineseOrArabicInt("invalid")).toBeNull();
  });
});

describe("parseColabOneDramaOutputMeta", () => {
  it("distinguishes full episode deliverables, compilations, and intermediate batch/pickup clips", () => {
    const ep1Final = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-768",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P.mp4",
      }),
    );
    expect(ep1Final.role).toBe("episode");
    expect(ep1Final.seriesName).toBe("海棠藏锋");
    expect(ep1Final.episodeNumber).toBe(1);
    expect(ep1Final.episodeTitle).toBe("暴雨里的红玫瑰");
    expect(ep1Final.cutLabel).toBe("768P 正式版");

    const ep2Batch = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep2-b01",
        filename: "海棠藏锋  02 顾少爷买下整条花巷  01_480P_原声版.mp4",
      }),
    );
    expect(ep2Batch.role).toBe("intermediate");
    expect(ep2Batch.seriesName).toBe("海棠藏锋");
    expect(ep2Batch.episodeNumber).toBe(2);
    expect(ep2Batch.episodeTitle).toBe("顾少爷买下整条花巷");

    const ep1Pickup = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-p1",
        filename: "海棠藏锋  第一章  补拍 8-9_480P_原声版.mp4",
      }),
    );
    expect(ep1Pickup.role).toBe("intermediate");
    expect(ep1Pickup.seriesName).toBe("海棠藏锋");
    expect(ep1Pickup.episodeNumber).toBe(1);

    const genericPickup = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "gen-p1",
        filename: "海棠藏锋  480P 补拍 21 22_480P_原声版.mp4",
      }),
    );
    expect(genericPickup.role).toBe("intermediate");
    expect(genericPickup.seriesName).toBe("海棠藏锋");

    const compilation = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "comp-5",
        filename: "海棠藏锋-前5集-480P初剪.mp4",
      }),
    );
    expect(compilation.role).toBe("compilation");
    expect(compilation.seriesName).toBe("海棠藏锋");
    expect(compilation.stageLabel).toContain("前 5 集");
    expect(compilation.cutLabel).toBe("480P 初剪");

    const explicit = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "exp-4",
        filename: "04-她嫁进顾家.mp4",
        drama_series: "海棠藏锋",
        drama_episode: 4,
        drama_episode_title: "她嫁进顾家",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
      }),
    );
    expect(explicit.role).toBe("episode");
    expect(explicit.episodeNumber).toBe(4);
    expect(explicit.displayTitle).toBe("第 4 集 《她嫁进顾家》 · 480P 初剪");

    const shotClip = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "shot-clip",
        filename: "这不是谢礼_片尾双人镜头_1080P.mp4",
      }),
    );
    expect(shotClip.role).toBe("intermediate");
    expect(shotClip.seriesName).toBe("这不是谢礼");
  });

  it("parses real short_drama.py multi-tag filenames and honors run_config.artifact_role", () => {
    const sub768 = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-sub",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版_字幕版.mp4",
      }),
    );
    expect(sub768.role).toBe("episode");
    expect(sub768.seriesName).toBe("海棠藏锋");
    expect(sub768.episodeNumber).toBe(1);
    expect(sub768.episodeTitle).toBe("暴雨里的红玫瑰");
    expect(sub768.cutLabel).toBe("768P 字幕版");

    const clean768 = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-clean",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版_净版.mp4",
      }),
    );
    expect(clean768.role).toBe("episode");
    expect(clean768.episodeNumber).toBe(1);
    expect(clean768.episodeTitle).toBe("暴雨里的红玫瑰");
    expect(clean768.cutLabel).toBe("768P 净版");

    const draft480 = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-480-scored",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_480P_配乐版.mp4",
      }),
    );
    expect(draft480.role).toBe("episode");
    expect(draft480.episodeNumber).toBe(1);
    expect(draft480.episodeTitle).toBe("暴雨里的红玫瑰");
    expect(draft480.cutLabel).toBe("480P 初剪");

    const roleOverrideSub = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-role-sub",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版.mp4",
        run_config: {
          schema_version: 1,
          workflow_id: "short-drama-h3",
          artifact_role: "subtitled_master",
        },
      }),
    );
    expect(roleOverrideSub.cutLabel).toBe("768P 字幕版");

    const roleOverrideClean = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-role-clean",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版.mp4",
        run_config: {
          schema_version: 1,
          workflow_id: "short-drama-h3",
          artifact_role: "clean_master",
        },
      }),
    );
    expect(roleOverrideClean.cutLabel).toBe("768P 净版");

    const srtRole = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-srt",
        kind: "subtitle",
        extension: "srt",
        mime: "text/plain",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版.srt",
        run_config: {
          schema_version: 1,
          workflow_id: "short-drama-h3",
          artifact_role: "subtitle_srt",
        },
      }),
    );
    expect(srtRole.cutLabel).toBe("768P SRT 字幕");

    const assRole = parseColabOneDramaOutputMeta(
      makeDramaOutput({
        id: "ep1-ass",
        kind: "subtitle",
        extension: "ass",
        mime: "text/plain",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版.ass",
        run_config: {
          schema_version: 1,
          workflow_id: "short-drama-h3",
          artifact_role: "subtitle_ass",
        },
      }),
    );
    expect(assRole.cutLabel).toBe("768P ASS 字幕");

    const organized = organizeColabOneDramaOutputGroups(
      groupColabOneOutputs([
        makeDramaOutput({
          id: "ep1-sub",
          filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版_字幕版.mp4",
          created_at: 300,
          run_config: {
            schema_version: 1,
            workflow_id: "short-drama-h3",
            artifact_role: "subtitled_master",
          },
        }),
        makeDramaOutput({
          id: "ep1-clean",
          filename: "海棠藏锋  01 暴雨里的红玫瑰_768P_配乐版_净版.mp4",
          created_at: 299,
          run_config: {
            schema_version: 1,
            workflow_id: "short-drama-h3",
            artifact_role: "clean_master",
          },
        }),
        makeDramaOutput({
          id: "ep1-480",
          filename: "海棠藏锋  01 暴雨里的红玫瑰_480P_配乐版.mp4",
          created_at: 100,
          run_config: {
            schema_version: 1,
            workflow_id: "short-drama-h3",
            artifact_role: "clean_master",
          },
        }),
      ]),
    );
    expect(organized).toHaveLength(1);
    expect(organized[0].drama?.versionCuts?.map((c) => c.cutLabel)).toEqual([
      "768P 字幕版",
      "768P 净版",
      "480P 初剪",
    ]);
  });
});

describe("organizeColabOneDramaOutputGroups", () => {
  it("orders episodes ascending, places compilation separately, and nests intermediates by episode/stage", () => {
    const rawOutputs: WorkflowOutput[] = [
      // Intermediates scattered across episodes
      makeDramaOutput({
        id: "b2-1",
        filename: "海棠藏锋  02 顾少爷买下整条花巷  01_480P_原声版.mp4",
        created_at: 1798400500,
      }),
      makeDramaOutput({
        id: "b2-2",
        filename: "海棠藏锋  02 顾少爷买下整条花巷  02_480P_原声版.mp4",
        created_at: 1798400510,
      }),
      makeDramaOutput({
        id: "p1-1",
        filename: "海棠藏锋  第一章  补拍 8-9_480P_原声版.mp4",
        created_at: 1798400400,
      }),
      makeDramaOutput({
        id: "p1-2",
        filename: "海棠藏锋  01 暴雨里的红玫瑰  01_480P_原声版.mp4",
        created_at: 1798400410,
      }),
      makeDramaOutput({
        id: "p-gen",
        filename: "海棠藏锋  480P 补拍 21 22_480P_原声版.mp4",
        created_at: 1798400350,
      }),
      // Deliverables created out of order (ep 5 newest, ep 1 has both 480P and 768P)
      makeDramaOutput({
        id: "ep5",
        filename: "05-全家宠妻.mp4",
        drama_series: "海棠藏锋",
        drama_episode: 5,
        drama_episode_title: "全家宠妻",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
        created_at: 1798400900,
      }),
      makeDramaOutput({
        id: "ep2",
        filename: "02-顾少爷买下整条花巷.mp4",
        drama_series: "海棠藏锋",
        drama_episode: 2,
        drama_episode_title: "顾少爷买下整条花巷",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
        created_at: 1798400600,
      }),
      makeDramaOutput({
        id: "ep1-768",
        filename: "海棠藏锋  01 暴雨里的红玫瑰_768P.mp4",
        created_at: 1798400200,
      }),
      makeDramaOutput({
        id: "ep1-480",
        filename: "01-暴雨里的红玫瑰.mp4",
        drama_series: "海棠藏锋",
        drama_episode: 1,
        drama_episode_title: "暴雨里的红玫瑰",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
        created_at: 1798400550,
      }),
      makeDramaOutput({
        id: "comp5",
        filename: "海棠藏锋-前5集-480P初剪.mp4",
        drama_series: "海棠藏锋",
        drama_artifact_role: "compilation",
        drama_stage_label: "全剧合集 · 前 5 集",
        drama_cut_label: "480P 初剪",
        created_at: 1798401000,
      }),
      // Non-drama output stays untouched
      {
        id: "fashion-1",
        workflow_id: "fashion-tryon-h3",
        workflow_name: "AI 模特换装棚拍",
        kind: "image",
        filename: "look_01.png",
        extension: "png",
        mime: "image/png",
        size: 1024,
        created_at: 1798300000,
        elapsed: 10,
      },
    ];

    const organized = organizeColabOneDramaOutputGroups(
      groupColabOneOutputs(rawOutputs),
    );

    // Expect: Ep 1 (single card w/ 2 cuts), Ep 2, Ep 5, Compilation, Intermediates, Fashion
    expect(organized.map((g) => g.drama?.kind || g.workflowId)).toEqual([
      "episode",
      "episode",
      "episode",
      "compilation",
      "intermediate",
      "fashion-tryon-h3",
    ]);

    expect(organized[0].drama?.episodeNumber).toBe(1);
    expect(organized[0].isAlbum).toBe(false);
    expect(organized[0].drama?.versionCuts?.map((c) => c.itemId)).toEqual([
      "ep1-480",
      "ep1-768",
    ]);
    expect(organized[1].drama?.episodeNumber).toBe(2);
    expect(organized[2].drama?.episodeNumber).toBe(5);
    expect(organized[3].drama?.kind).toBe("compilation");

    const inter = organized[4];
    expect(inter.isAlbum).toBe(true);
    expect(inter.items).toHaveLength(5);
    expect(inter.drama?.subGroups).toHaveLength(3);
    // Ep 1 pickup + Ep 1 batch merged into one Ep 1 sub-group with backfilled title
    expect(inter.drama?.subGroups?.[0].title).toBe(
      "第 1 集 《暴雨里的红玫瑰》 · 分批与补拍",
    );
    expect(inter.drama?.subGroups?.[0].items).toHaveLength(2);
    expect(inter.drama?.subGroups?.[1].title).toBe(
      "第 2 集 《顾少爷买下整条花巷》 · 分批与补拍",
    );
    expect(inter.drama?.subGroups?.[1].items).toHaveLength(2);
    expect(inter.drama?.subGroups?.[2].title).toBe("补拍与试拍");
    expect(inter.drama?.subGroups?.[2].items).toHaveLength(1);
  });

  it("folds superseded duplicate takes of the same standalone drama into intermediates", () => {
    const raw = [
      makeDramaOutput({ id: "t1", filename: "相亲对象到了_480P.mp4", created_at: 100 }),
      makeDramaOutput({ id: "t2", filename: "相亲对象到了_480P.mp4", created_at: 200 }),
      makeDramaOutput({ id: "t3", filename: "相亲对象到了_480P.mp4", created_at: 300 }),
    ];
    const organized = organizeColabOneDramaOutputGroups(groupColabOneOutputs(raw));
    expect(organized).toHaveLength(2);
    expect(organized[0].drama?.kind).toBe("episode");
    expect(organized[0].items.map((i) => i.id)).toEqual(["t3"]);
    expect(organized[1].drama?.kind).toBe("intermediate");
    expect(organized[1].items.map((i) => i.id)).toEqual(["t1", "t2"]);
    expect(organized[1].drama?.subGroups?.[0].title).toBe("历史旧版");
  });

  it("leaves a lone single intermediate clip unfolded to avoid redundant 1-item wrappers", () => {
    const raw = [
      makeDramaOutput({
        id: "lone-107",
        filename: "海棠藏锋 04 她嫁进顾家 06_480P_原声版.mp4",
        output_seq: 107,
      }),
    ];
    const organized = organizeColabOneDramaOutputGroups(groupColabOneOutputs(raw));
    expect(organized).toHaveLength(1);
    expect(organized[0].id).toBe("item:lone-107");
    expect(organized[0].drama).toBeUndefined();
  });
});

describe("buildColabOneDramaShelfItems", () => {
  it("groups duplicate chapter snapshots and experiment projects into intermediate cards while ordering episodes ascending", () => {
    const projects: ColabOneDramaProject[] = [
      makeProject("ep1-v4", "海棠藏锋 · 第一章 · 分指复审"),
      makeProject("ep1-r2", "海棠藏锋 · 第一章 · 接戏初剪"),
      makeProject("ep1-h3", "海棠藏锋 · 01 暴雨里的红玫瑰 · H3 成片"),
      makeProject("ep1-r1", "海棠藏锋 · 01 暴雨里的红玫瑰"),
      makeProject("ep2", "海棠藏锋 · 02 顾少爷买下整条花巷"),
      makeProject("bus-a", "第一班车 · A 仅定妆照"),
      makeProject("bus-b", "第一班车 · B 白模参考"),
      makeProject("solo-test", "片场试拍"),
    ];

    const outputs: WorkflowOutput[] = [
      makeDramaOutput({
        id: "out-ep1",
        filename: "01-暴雨里的红玫瑰.mp4",
        drama_series: "海棠藏锋",
        drama_episode: 1,
        drama_episode_title: "暴雨里的红玫瑰",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
        created_at: 1798400500,
      }),
      makeDramaOutput({
        id: "out-ep2",
        filename: "02-顾少爷买下整条花巷.mp4",
        drama_series: "海棠藏锋",
        drama_episode: 2,
        drama_episode_title: "顾少爷买下整条花巷",
        drama_artifact_role: "episode",
        drama_cut_label: "480P 初剪",
        created_at: 1798400600,
      }),
      makeDramaOutput({
        id: "out-comp",
        filename: "海棠藏锋-前5集-480P初剪.mp4",
        drama_series: "海棠藏锋",
        drama_artifact_role: "compilation",
        drama_stage_label: "全剧合集 · 前 5 集",
        drama_cut_label: "480P 初剪",
        created_at: 1798400700,
      }),
      makeDramaOutput({
        id: "out-b1",
        filename: "海棠藏锋  02 顾少爷买下整条花巷  01_480P_原声版.mp4",
        created_at: 1798400550,
      }),
    ];

    const shelf = buildColabOneDramaShelfItems(projects, outputs, "ep1-r1");

    // 海棠藏锋: Ep 1 (canonical ep1-r1), Ep 2, Compilation, Intermediates (3 folded snapshots + 1 batch video)
    const haitang = shelf.filter((i) => i.seriesName === "海棠藏锋");
    expect(haitang.map((i) => `${i.kind}:${i.episodeNumber ?? ""}`)).toEqual([
      "episode:1",
      "episode:2",
      "compilation:",
      "intermediate:",
    ]);
    expect(haitang[0].project?.id).toBe("ep1-r1");
    expect(haitang[0].deliverableOutputs.map((o) => o.id)).toEqual(["out-ep1"]);
    expect(haitang[1].project?.id).toBe("ep2");
    expect(haitang[1].deliverableOutputs.map((o) => o.id)).toEqual(["out-ep2"]);
    expect(haitang[3].snapshotProjects?.map((p) => p.id)).toHaveLength(3);
    expect(haitang[3].intermediateOutputCount).toBe(1);

    // 第一班车 experiments collapse into 1 intermediate card
    const bus = shelf.filter((i) => i.seriesName === "第一班车");
    expect(bus).toHaveLength(1);
    expect(bus[0].kind).toBe("intermediate");
    expect(bus[0].snapshotProjects).toHaveLength(2);

    // Standalone "片场试拍" stays an outer card untouched
    const solo = shelf.find((i) => i.project?.id === "solo-test");
    expect(solo?.kind).toBe("episode");
    expect(parseColabOneDramaProjectMeta(projects[7]).isIntermediate).toBe(false);
  });

  it("places a recently opened named project ahead of older untitled drafts without merging untitled projects", () => {
    const projects: ColabOneDramaProject[] = [
      makeProject("untitled-1", ""),
      makeProject("untitled-2", "未命名短剧"),
      makeProject("named-recent", "山间来信"),
    ];

    const shelf = buildColabOneDramaShelfItems(projects, [], "named-recent");
    expect(shelf.map((i) => i.project?.id)).toEqual([
      "named-recent",
      "untitled-1",
      "untitled-2",
    ]);
    expect(shelf[0].recent).toBe(true);
    expect(shelf[1].recent).toBe(false);
    expect(shelf[2].recent).toBe(false);

    const activeUntitledShelf = buildColabOneDramaShelfItems(
      projects,
      [],
      "untitled-2",
    );
    expect(activeUntitledShelf.map((i) => i.project?.id)).toEqual([
      "untitled-2",
      "untitled-1",
      "named-recent",
    ]);
  });

  it("prefers newest final version cuts over older 480P drafts when resolving direct project outputs", () => {
    const proj = makeProject("ep-newest", "夜雨来信");
    const snap = colabOneDramaSnapshot(proj);
    // versions[0] is newest (inserted via unshift), versions[2] is oldest 480P draft
    proj.versions = [
      { task: "t-final-2", pass: "final", output: "out-final-2", plan: snap },
      { task: "t-final-1", pass: "final", output: "out-final-1", plan: snap },
      { task: "t-draft-1", pass: "draft", output: "out-draft-1", plan: snap },
    ];
    const outputs: WorkflowOutput[] = [
      makeDramaOutput({
        id: "out-draft-1",
        filename: "custom_draft_clip.mp4",
        created_at: 100,
      }),
      makeDramaOutput({
        id: "out-final-1",
        filename: "custom_final_v1.mp4",
        created_at: 200,
      }),
      makeDramaOutput({
        id: "out-final-2",
        filename: "custom_final_v2.mp4",
        created_at: 300,
      }),
    ];
    const shelf = buildColabOneDramaShelfItems([proj], outputs, proj.id);
    const card = shelf.find((item) => item.project?.id === proj.id);
    expect(card).toBeDefined();
    expect(card?.deliverableOutputs.map((o) => o.id)).toEqual([
      "out-final-2",
      "out-final-1",
      "out-draft-1",
    ]);
  });
});

describe("colabOneDramaReviewStatus", () => {
  const store = new Map<string, string>();
  const mockStorage: Storage = {
    get length() {
      return store.size;
    },
    clear: () => store.clear(),
    getItem: (k: string) => store.get(k) ?? null,
    key: (i: number) => [...store.keys()][i] ?? null,
    removeItem: (k: string) => {
      store.delete(k);
    },
    setItem: (k: string, v: string) => {
      store.set(k, v);
    },
  };

  beforeEach(() => {
    store.clear();
    reloadColabOneDramaReviewStatusMap(mockStorage);
  });

  it("shares and persists review state across gallery and studio via normalized keys", () => {
    const key = buildColabOneDramaReviewKey({
      seriesName: "海棠藏锋",
      role: "episode",
      episodeNumber: 4,
    });
    expect(getColabOneDramaReviewStatus(key)).toBe("pending");
    setColabOneDramaReviewStatus(key, "approved", mockStorage);
    expect(getColabOneDramaReviewStatus(key)).toBe("approved");
    reloadColabOneDramaReviewStatusMap(mockStorage);
    expect(getColabOneDramaReviewStatus(key)).toBe("approved");
    expect(cycleColabOneDramaReviewStatus(key, mockStorage)).toBe("needs_revision");
    expect(cycleColabOneDramaReviewStatus(key, mockStorage)).toBe("pending");
  });
});
