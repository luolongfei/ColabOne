import { describe, expect, it } from "vitest";
import {
  colabOneDramaCostume,
  colabOneDramaFolders,
  colabOneDramaReplaceCostume,
} from "./colabOneDramaFolders";
import {
  colabOneDramaDirection,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaRefs,
  colabOneDramaShot,
  colabOneDramaSnapshot,
} from "./colabOneShortDrama";

function file(path: string, content = "") {
  return new File([content], path.split("/").at(-1)!, {
    type: path.endsWith(".json") ? "application/json" : "image/png",
  });
}
function selected(path: string, content = "") {
  const f = file(path, content);
  Object.defineProperty(f, "webkitRelativePath", { value: path });
  return f;
}

describe("Costume folders", () => {
  it("recasts a speaking or silent actor without carrying over retired views or visual notes", () => {
    const p = colabOneDramaProject();
    const role = {
      id: "a",
      name: "小米",
      intro: "旧衣",
      personality: "沉着",
      photos: ["old", "kept"],
    };
    p.roles = [role, { ...role, id: "b", name: "小安", photos: ["b1"] }];
    const previous = { old: "portrait", kept: "side", b1: "other" };
    const imported = { n1: "new", n2: "side", n3: "portrait" };
    const update = {
      ...role,
      id: "imported",
      intro: "新衣",
      personality: "",
      photos: ["n1", "n2"],
    };
    expect(
      colabOneDramaCostume(
        role,
        { ...update, photos: ["n2", "n3"] },
        previous,
        imported,
      ),
    ).toBeUndefined();
    const next = colabOneDramaCostume(role, update, previous, imported)!;
    expect(next).toEqual({ ...role, intro: "新衣", photos: ["n1", "kept"] });
    const first = colabOneDramaShot();
    first.firstFrame = "lobby";
    first.desc = "开门";
    first.cast = ["b"];
    first.priority = { a: "old", b: "b1" };
    first.lines = [
      { id: "l", who: "a", text: "快走！", mood: "急", keep: true },
    ];
    const other = colabOneDramaShot();
    other.desc = "等车";
    other.cast = ["b"];
    const silent = {
      ...colabOneDramaShot(),
      desc: "转身",
      cast: ["a"],
      priority: { a: "kept" },
    };
    p.shots = [first, silent, other];
    for (const shot of p.shots)
      shot.direction = colabOneDramaDirection(shot, p, {
        action: "Previous styling.",
        ambience: "Rain.",
        voices: shot.lines.map(() => "Urgent."),
      });
    const before = colabOneDramaSnapshot(p);
    colabOneDramaReplaceCostume(p, next);
    expect(before.roles[0].photos).toEqual(["old", "kept"]);
    expect(before.shots[0].priority.a).toBe("old");
    expect(first.priority).toEqual({ b: "b1" });
    expect(first.direction).toBeUndefined();
    expect(p.shots[1].direction).toBeUndefined();
    expect(other.direction).toBeDefined();
    for (const pass of ["draft", "final"] as const) {
      const { shots } = colabOneDramaPayload(
        p,
        pass,
        (k) => k,
        () => "",
      );
      expect(shots[0].cast_images).toEqual(["b1", "n1", "kept"]);
      expect(shots[0].dialogues[0].text_primary).toBe("快走！");
      expect(shots[0].start_keyframe).toBe("lobby");
      expect(shots[1].cast_images).toEqual(["kept", "n1"]);
      expect(shots[1].start_keyframe).toBeFalsy();
      expect(shots[1].end_keyframe).toBeUndefined();
    }
  });
  it("separates named actors without profiles and keeps angle folders together", async () => {
    const groups = await colabOneDramaFolders([
      selected("演员/小米/肖像.jpg"),
      selected("演员/小米/全身.jpg"),
      selected("演员/林安/正面/脸.png"),
    ]);
    expect(groups.map((g) => g.name)).toEqual(["小米", "林安"]);
    expect(groups[0].portrait).toEqual(groups[0].files[0]);
    expect(groups[0].full).toEqual(groups[0].files[1]);
    expect(groups[1].files).toHaveLength(1);
    expect(
      await colabOneDramaFolders([
        selected("小米/01-头部/1.png"),
        selected("小米/02-表情/2.png"),
      ]),
    ).toHaveLength(1);
  });
  it("keeps photos with their own profile and favors distinct angles", async () => {
    const files = ["小夏", "小林"].flatMap((name) => [
      selected(
        "角色/" + name + "/profile.json",
        JSON.stringify({
          name,
          age: 23,
          notes: "红衣",
          cover: "外景/定妆.png",
        }),
      ),
      ...[
        "全身环绕/01-正面",
        "全身环绕/02-左前45度",
        "全身环绕/03-侧面",
        "外景/定妆",
        "头部环绕/01-正面",
        "外景/全身造型",
        "表情/露齿笑",
      ].map((p) => selected("角色/" + name + "/" + p + ".png")),
    ]);
    const groups = await colabOneDramaFolders([
      ...files,
      selected("角色/其他.png"),
    ]);
    expect(groups.map((g) => g.name)).toEqual(["小夏", "小林"]);
    expect(groups[0].files.map((f) => f.name).slice(0, 4)).toEqual([
      "定妆.png",
      "全身造型.png",
      "01-正面.png",
      "露齿笑.png",
    ]);
    expect(groups[0].intro).toBe("23 岁。红衣");
    expect(groups[1].files).toHaveLength(7);
    expect(groups[1].portrait?.webkitRelativePath).toContain("小林");
    expect(groups[1].full).toBe(groups[1].files[1]);
  });
  it("keeps all angles as identity references unless a frame is explicitly supplied", () => {
    const r = {
      id: "r",
      name: "小林",
      intro: "",
      personality: "",
      photos: ["a", "b", "c", "d"],
    };
    const s = colabOneDramaShot();
    s.cast = [r.id];
    expect(colabOneDramaRefs(s, [r]).map((x) => x.photo)).toEqual(r.photos);
    expect(s.firstFrame).toBeUndefined();
    expect(s.lastFrame).toBeUndefined();
    s.firstFrame = "b";
    s.lastFrame = "a";
    expect(colabOneDramaRefs(s, [r]).map((x) => x.photo)).toEqual(["c", "d"]);
  });
  it("accepts a plain folder and rejects invalid profiles without loading arbitrary paths", async () => {
    const fallback = await colabOneDramaFolders([
      selected("小夏/2.png"),
      selected("小夏/1.png"),
    ]);
    expect(fallback[0].name).toBe("小夏");
    expect(fallback[0].files[0].name).toBe("1.png");
    await expect(
      colabOneDramaFolders([
        selected("a/profile.json", "{"),
        selected("a/x.png"),
      ]),
    ).rejects.toThrow("profile");
    const [role] = await colabOneDramaFolders([
      selected("a/profile.json", JSON.stringify({ cover: "../x.png" })),
      selected("a/y.png"),
      selected("x.png"),
    ]);
    expect(role.portrait).toBeUndefined();
  });
});
