import { describe, expect, it, vi } from "vitest";
import { createSSRApp, h } from "vue";
import { renderToString } from "vue/server-renderer";
import ColabOneDramaBoards from "./ColabOneDramaBoards.vue";
import {
  colabOneDramaBoards,
  colabOneDramaBoardTasks,
  colabOneDramaSetBoard,
  colabOneDramaApproveBoard,
} from "./colabOneDramaBoards";
import { colabOneDramaProject, colabOneDramaShot } from "./colabOneShortDrama";
import {
  colabOneBoardFiles,
  colabOneBoardImport,
  colabOneBoardRequest,
  colabOneDrawDramaBoards,
  colabOneMissingBoards,
} from "./colabOneDramaBoardQueue";

function episode() {
  const plan = colabOneDramaProject();
  plan.boards = colabOneDramaBoards();
  plan.roles = [
    {
      id: "lead",
      name: "演员甲",
      intro: "",
      personality: "",
      photos: ["day", "night"],
    },
  ];
  const first = {
    ...colabOneDramaShot(),
    cast: ["lead"],
    scene: "茶馆 日 内",
    desc: "侧身应答",
  };
  first.views = { lead: ["day"] };
  plan.shots = [
    first,
    colabOneDramaShot("card"),
    {
      ...colabOneDramaShot("cutaway"),
      scene: "院子 日 外",
      desc: "花瓣落在台阶",
    },
    { ...colabOneDramaShot(), scene: first.scene, desc: "窗棂上的日影" },
  ];
  return plan;
}

const png = "data:image/png;base64,AAAA";
const jpg = "data:image/jpeg;base64,BBBB";

describe("short drama board panel", () => {
  async function render(
    project: ReturnType<typeof episode>,
    provider?: "openai",
  ) {
    const app = createSSRApp({
      render: () =>
        h(ColabOneDramaBoards, {
          project,
          photos: {},
          initial: "",
          register: () => "image",
          provider,
          providerName: provider ?? "",
          external: !!provider,
          download: true,
          readonly: false,
        }),
    });
    return renderToString(app);
  }
  it("keeps the offline import path and asks legacy projects before enabling", async () => {
    const plan = episode();
    const local = await render(plan);
    expect(local).toContain("批量导入");
    expect(local).toContain("制图清单");
    expect(local).not.toContain("批量补图");
    expect(await render(plan, "openai")).toContain("批量补图 · 2 张");
    delete plan.boards;
    const legacy = await render(plan);
    expect(legacy).toContain("启用拍前审图");
    expect(legacy).not.toContain("批量导入");
    expect(plan.boards).toBeUndefined();
  });
  it("maps batch files by their real shot numbers, not by selection order", () => {
    const tasks = colabOneDramaBoardTasks(episode());
    expect(colabOneBoardFiles(tasks).map((f) => f.name)).toEqual([
      "scene-01",
      "scene-02",
      "shot-01",
      "shot-03",
      "shot-04",
    ]);
    const named = (names: string[]) =>
      colabOneBoardImport(
        tasks,
        names.map((name) => ({ name })),
      );
    expect(
      named(["shot-04.JPEG", "shot-3.webp", "scene-01.png"]).map((r) => r.task),
    ).toEqual([tasks[0], tasks[3], tasks[4]]);
    expect(() => named(["shot-02.jpg"])).toThrow("没有");
    expect(() => named(["shot-1.png", "shot_01.jpeg"])).toThrow("同名");
    expect(() => named(["image03.jpg"])).toThrow("无法识别");
  });
  it("requests only the confirmed set of targets and labels references in provider order", () => {
    const plan = episode();
    const tasks = () => colabOneDramaBoardTasks(plan);
    const first = colabOneMissingBoards(tasks());
    expect(first.map((t) => t.kind)).toEqual(["scene", "scene"]);
    expect(
      colabOneBoardRequest(first[0], "volcengine", "9:16", {}),
    ).toMatchObject({
      provider: "volcengine",
      mode: "scene",
      images: [],
      image_roles: [],
      aspect_ratio: "9:16",
    });
    colabOneDramaSetBoard(plan, first[0], "cafe");
    expect(colabOneMissingBoards(tasks())).toHaveLength(1);
    colabOneDramaApproveBoard(plan, tasks()[0]);
    expect(first).toHaveLength(2);
    expect(colabOneMissingBoards(tasks())).toHaveLength(3);
    const shot = tasks()[2];
    const request = colabOneBoardRequest(shot, "openai", "9:16", {
      cafe: png,
      day: jpg,
    });
    expect(request.images).toEqual([png, jpg]);
    expect(request.image_roles[0]).toContain("空景");
    expect(request.image_roles[1]).toContain("演员甲");
    expect(JSON.parse(request.input).desc).toBe("侧身应答");
    expect(() =>
      colabOneBoardRequest(shot, "openai", "9:16", { cafe: png }),
    ).toThrow("演员甲");
    colabOneDramaSetBoard(plan, shot, "drawing");
    const revision = colabOneBoardRequest(
      tasks()[2],
      "openai",
      "9:16",
      { cafe: png, day: jpg, drawing: png + "A" },
      "光从左侧照进来",
    );
    expect(revision.image_roles.at(-1)).toBe("构图调整原稿");
    expect(JSON.parse(revision.input).revision).toBe("光从左侧照进来");
    expect(colabOneMissingBoards(tasks())).not.toContainEqual(tasks()[2]);
  });
  it("stops after the current request and never retries a failed image", async () => {
    const tasks = colabOneMissingBoards(colabOneDramaBoardTasks(episode()));
    let stopped = false;
    const save = vi.fn();
    const draw = vi.fn(async () => {
      stopped = true;
      return png;
    });
    const run = {
      current: (key: string) => tasks.find((t) => t.key === key),
      stop: () => stopped,
      draw,
      save,
    };
    await expect(colabOneDrawDramaBoards(tasks, run)).resolves.toBe(1);
    expect(save).toHaveBeenCalledWith(tasks[0], png);
    stopped = false;
    draw.mockRejectedValueOnce(new Error("图像服务拒绝"));
    await expect(colabOneDrawDramaBoards(tasks, run)).rejects.toThrow(
      "图像服务拒绝",
    );
    expect(draw).toHaveBeenCalledTimes(2);
    expect(save).toHaveBeenCalledTimes(1);
  });
  it("rejects a late response when the source or target changed in flight", async () => {
    const plan = episode();
    const save = vi.fn();
    await expect(
      colabOneDrawDramaBoards(
        colabOneMissingBoards(colabOneDramaBoardTasks(plan)),
        {
          current: (key) =>
            colabOneDramaBoardTasks(plan).find((t) => t.key === key),
          stop: () => false,
          draw: async () => {
            plan.style = "阴天漫反射";
            return png;
          },
          save,
        },
      ),
    ).rejects.toThrow("资料已变化");
    expect(save).not.toHaveBeenCalled();
  });
});
