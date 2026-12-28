import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  colabOneDramaEntries,
  colabOneDramaLibrary,
  colabOneKeepDramaCast,
  colabOneLinkedDramaRole,
  colabOneSameDramaGallery,
} from "./colabOneDramaLibrary";
import {
  colabOneDramaProject,
  type ColabOneDramaDesk,
} from "./colabOneShortDrama";

const calls = vi.hoisted(() => ({
  list: vi.fn(),
  read: vi.fn(),
  deleteLinked: vi.fn(),
  anime: vi.fn(),
  deleteAnime: vi.fn(),
}));
vi.mock("./colabOneBridge", () => ({
  ColabOneDesktop: {
    dramaLibrary: calls.list,
    dramaLibraryPhoto: calls.read,
    deleteDramaLibraryRole: calls.deleteLinked,
  },
}));
vi.mock("./api", () => ({
  isColabOneDesktopRuntime: () => true,
  colabOneListAnimeCast: calls.anime,
  colabOneDeleteAnimeCast: calls.deleteAnime,
  colabOneGetAnimeCastAsset: vi.fn(),
}));

const profile = {
  id: "cast_01",
  name: "夏青",
  age: 23,
  heightCm: 160,
  notes: "白衬衫",
  personality: "果断",
  photos: [
    { id: "ref_1", label: "00-原始定妆/01-夏青-选定肖像.png" },
    { id: "ref_2", label: "02-头部环绕/03-左侧90度.png" },
  ],
};
const portrait = "data:image/jpeg;base64,YQ==";
beforeEach(() => {
  vi.resetAllMocks();
  calls.list.mockResolvedValue({ linked: true, roles: [profile], skipped: 0 });
  calls.read.mockResolvedValue(portrait);
  calls.anime.mockResolvedValue([]);
});

describe("Short drama library", () => {
  it("makes a portable actor reusable without binding the current project or merging different costumes", () => {
    const source = colabOneLinkedDramaRole(profile);
    expect(source.intro).toBe("23 岁。160 cm。白衬衫");
    expect(source.photoLabels?.ref_2).toBe("头部环绕 / 左侧90度");
    const project = colabOneDramaProject();
    const desk: ColabOneDramaDesk = {
      current: project.id,
      projects: [project],
      library: [],
      text: "auto",
      image: "auto",
    };
    const portable = {
      ...source,
      id: "copy",
      photos: ["a", "b"],
      photoLabels: { a: "原始定妆 / 选定肖像", b: "头部环绕 / 左侧90度" },
    };
    project.roles.push(portable);
    colabOneKeepDramaCast(desk, project.roles);
    colabOneKeepDramaCast(desk, project.roles);
    expect(desk.library).toHaveLength(1);
    expect(colabOneDramaEntries([source], desk.library, [])).toHaveLength(1);
    portable.personality = "内向";
    portable.photos.pop();
    project.roles = [];
    expect(desk.library[0].photos).toHaveLength(2);
    expect(desk.library[0].personality).toBe("果断");
    expect(colabOneSameDramaGallery(source, portable)).toBe(false);
    expect(
      colabOneSameDramaGallery(source, { ...source, photos: ["v2", "ref_2"] }),
    ).toBe(false);
  });
  it("loads covers on entry, reuses cached photos and discovers updates", async () => {
    const photos: Record<string, string> = {};
    const lib = colabOneDramaLibrary(() => [], photos, false);
    await lib.scan();
    expect(calls.read).toHaveBeenCalledTimes(1);
    expect(lib.entries.value[0].role.photos).toHaveLength(2);
    await lib.load(["ref_1", "ref_2"], () => false);
    expect(calls.read).toHaveBeenCalledTimes(2);
    expect(photos.ref_2).toBe(portrait);
    calls.list.mockResolvedValue({
      linked: true,
      roles: [profile, { ...profile, id: "cast_2", name: "凌夏" }],
    });
    await lib.scan();
    expect(lib.entries.value).toHaveLength(2);
    expect(calls.read).toHaveBeenCalledTimes(2);
    calls.list.mockResolvedValue({ cancelled: true });
    await lib.scan("pick");
    expect(lib.entries.value).toHaveLength(2);
  });
  it("finishes sibling reads before ending a failed load", async () => {
    const lib = colabOneDramaLibrary(() => [], {}, false);
    calls.read
      .mockRejectedValueOnce(new Error("moved"))
      .mockResolvedValue(portrait);
    const progress = vi.fn();
    await expect(
      lib.load(["ref_1", "ref_2"], () => false, progress),
    ).rejects.toThrow("moved");
    expect(progress).toHaveBeenCalledTimes(1);
  });
  it("never opens host files or the host anime catalog in shared mode", async () => {
    const lib = colabOneDramaLibrary(() => [], {}, true);
    lib.refresh();
    await lib.scan("pick");
    await expect(lib.load(["ref_1"], () => false)).rejects.toThrow();
    expect(calls.list).not.toHaveBeenCalled();
    expect(calls.anime).not.toHaveBeenCalled();
    expect(calls.read).not.toHaveBeenCalled();
  });
  it("reports whether an entry id still exists in the anime catalog", async () => {
    calls.anime.mockResolvedValue([
      {
        id: "cast-001",
        category: "character",
        name: "小漫",
        images: [{ filename: "front.png", sha256: "a".repeat(64) }],
      },
    ]);
    const lib = colabOneDramaLibrary(() => [], {}, false);
    lib.refresh();
    await vi.waitFor(() =>
      expect(lib.hasAnimeRole("anime_cast-001")).toBe(true),
    );
    expect(lib.animeCastId("anime_cast-001")).toBe("cast-001");
    expect(lib.hasAnimeRole("local_only")).toBe(false);
  });
  it("hides external roles locally and deletes linked or anime sources on demand", async () => {
    calls.list.mockResolvedValue({
      linked: true,
      roles: [{ ...profile, canDelete: true }],
      skipped: 0,
    });
    calls.anime.mockResolvedValue([
      {
        id: "anime-01",
        category: "character",
        name: "苏晚樱",
        images: [{ filename: "front.png", sha256: "b".repeat(64) }],
      },
    ]);
    calls.deleteLinked.mockResolvedValue({
      linked: true,
      roles: [],
      skipped: 0,
    });
    calls.deleteAnime.mockResolvedValue({ ok: true, items: [] });
    let hidden: string[] = [];
    const lib = colabOneDramaLibrary(
      () => [],
      {},
      false,
      () => hidden,
    );
    await lib.scan();
    lib.refresh();
    await vi.waitFor(() => expect(lib.entries.value).toHaveLength(2));
    expect(lib.entries.value[0].canDeleteSource).toBe(true);
    expect(lib.entries.value[1].animeCastId).toBe("anime-01");

    hidden = ["cast_01", "anime_anime-01"];
    expect(
      colabOneDramaEntries(
        [colabOneLinkedDramaRole(profile)],
        [],
        [
          {
            role: {
              id: "anime_anime-01",
              name: "苏晚樱",
              intro: "",
              personality: "",
              photos: [],
            },
            origin: "漫剧工坊",
            animeCastId: "anime-01",
            canDeleteSource: true,
          },
        ],
        hidden,
      ),
    ).toHaveLength(0);

    hidden = [];
    await lib.deleteLinkedRole("cast_01");
    expect(calls.deleteLinked).toHaveBeenCalledWith("cast_01");
    await lib.deleteAnimeRole("anime-01");
    expect(calls.deleteAnime).toHaveBeenCalledWith("anime-01");
    expect(lib.entries.value).toHaveLength(0);
  });
});
