import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { colabOneImportDramaInbox } from "./colabOneDramaInbox";
import {
  COLABONE_DRAMA_FILE_BYTES,
  colabOneDramaFile,
  colabOneRestoreDramaLinks,
} from "./colabOneDramaFile";
import {
  colabOneDramaProject,
  colabOneDramaShot,
  colabOneDramaSnapshot,
  type ColabOneDramaDesk,
} from "./colabOneShortDrama";

const calls = vi.hoisted(() => ({
  desktop: vi.fn(),
  list: vi.fn(),
  read: vi.fn(),
  decode: vi.fn(),
}));
vi.mock("./api", () => ({ isColabOneDesktopRuntime: calls.desktop }));
vi.mock("./colabOneBridge", () => ({
  ColabOneDesktop: { dramaInbox: calls.list, dramaInboxChunk: calls.read },
}));
beforeEach(() => {
  vi.resetAllMocks();
  calls.desktop.mockReturnValue(true);
  vi.stubGlobal(
    "Image",
    class {
      naturalWidth = 1;
      naturalHeight = 1;
      decode = calls.decode;
    },
  );
});
afterEach(() => vi.unstubAllGlobals());

async function example() {
  const previous = colabOneDramaProject();
  previous.title = "旧工程";
  const role = {
    id: "role",
    name: "林夏",
    intro: "沿用旧造型",
    personality: "",
    photos: ["photo"],
  };
  const desk: ColabOneDramaDesk = {
    current: previous.id,
    projects: [previous],
    library: [role],
    text: "manual",
    image: "manual",
  };
  const photos: Record<string, string> = { photo: "old" };
  const project = colabOneDramaProject();
  project.title = "新剧集";
  project.roles = [{ ...role, intro: "新造型" }];
  project.shots = [colabOneDramaShot()];
  project.versions.push({
    task: "task",
    pass: "draft",
    output: "cut",
    plan: colabOneDramaSnapshot(project),
  });
  const blob = colabOneDramaFile(project, {
    photo: "data:image/jpeg;base64,AA==",
  });
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const file = {
    name: "短片.colabone.json",
    sha256: Array.from(new Uint8Array(digest), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join(""),
    size: bytes.length,
  };
  calls.list.mockResolvedValue({ files: [file], skipped: 0 });
  calls.read.mockImplementation(async (_: string, offset: number) =>
    btoa(String.fromCharCode(...bytes.subarray(offset, offset + 83))),
  );
  const receipts = new Set<string>();
  const db = {
    hasImported: async (digest: string) => receipts.has(digest),
    save: vi.fn(
      async (
        _: ColabOneDramaDesk,
        _photos: Record<string, string>,
        hash?: string,
      ) => {
        if (hash) receipts.add(hash);
      },
    ),
  };
  const run = (scope = "host", share = false, cancelled = () => false) =>
    colabOneImportDramaInbox(
      { scope, share },
      db,
      desk,
      photos,
      () => [],
      cancelled,
      vi.fn(),
    );
  return { run, desk, photos, previous, project, file, db, receipts };
}

it("does not query the inbox from a share, web browser or foreign scope", async () => {
  const { run } = await example();
  await run("host", true);
  await run("share.guest");
  calls.desktop.mockReturnValue(false);
  await run();
  expect(calls.list).not.toHaveBeenCalled();
});

it("loads a chunked archive once, preserves costumes and restores a late draft after a reload", async () => {
  const { run, desk, photos, previous, project, file, db } = await example();
  calls.list.mockResolvedValue({
    files: [file, { ...file, name: "copy.colabone.json" }],
    skipped: 0,
  });
  expect(await run()).toMatchObject({ added: 1, failed: 0 });
  expect(calls.read.mock.calls.length).toBeGreaterThan(1);
  expect(db.save).toHaveBeenCalledExactlyOnceWith(desk, photos, file.sha256);
  expect(desk.current).toBe(project.id);
  const added = desk.projects[0];
  expect(desk.projects).toEqual([added, previous]);
  expect(added.title).toBe(project.title);
  expect(added.roles[0].intro).toBe("新造型");
  expect(photos[added.roles[0].photos[0]]).toBe("data:image/jpeg;base64,AA==");
  expect(photos.photo).toBe("old");
  expect(desk.library.map((r) => r.intro)).toEqual(["沿用旧造型"]);
  const reopened = structuredClone(added);
  expect(reopened.pendingLinks?.ids).toEqual({ draft: "cut" });
  colabOneRestoreDramaLinks(reopened, [{ id: "cut", task_id: "remote" }]);
  expect(reopened.versions[0].task).toBe("remote");
  desk.projects.shift();
  calls.read.mockClear();
  expect((await run()).added).toBe(0);
  expect(calls.read).not.toHaveBeenCalled();
  expect(desk.projects).toEqual([previous]);
});

it("recognizes an already opened project without replacing local edits", async () => {
  const { run, desk, photos, project, receipts } = await example();
  desk.projects.push({ ...project, title: "本地新片名" });
  const original = structuredClone(desk);
  expect((await run()).added).toBe(0);
  expect(desk).toEqual(original);
  expect(photos).toEqual({ photo: "old" });
  expect(receipts.size).toBe(1);
});

it("keeps the shelf intact on cancellation, invalid media or transaction abort and retries", async () => {
  const { run, desk, photos, db, receipts } = await example();
  const original = structuredClone(desk);
  await run("host", false, () => calls.read.mock.calls.length > 0);
  calls.decode.mockRejectedValueOnce(new Error("bad image"));
  expect((await run()).failed).toBe(1);
  expect(db.save).not.toHaveBeenCalled();
  db.save.mockRejectedValueOnce(new DOMException("", "QuotaExceededError"));
  expect(await run()).toMatchObject({ added: 0, failed: 1, storageFull: true });
  expect(receipts.size).toBe(0);
  expect(desk).toEqual(original);
  expect(photos).toEqual({ photo: "old" });
  expect((await run()).added).toBe(1);
});

it("rejects oversized, changed and truncated transfers independently", async () => {
  const { run, file, db } = await example();
  calls.list.mockResolvedValue({
    skipped: 1,
    files: [
      { ...file, size: COLABONE_DRAMA_FILE_BYTES + 1 },
      { ...file, sha256: "0".repeat(64) },
      { ...file, size: file.size + 1 },
      file,
    ],
  });
  expect(await run()).toMatchObject({ added: 1, failed: 4 });
  expect(db.save).toHaveBeenCalledOnce();
});

it("does not restore previously deleted library actors from older projects", async () => {
  const { run, desk, previous } = await example();
  previous.roles = [
    {
      id: "deleted-role",
      name: "已删角色",
      intro: "",
      personality: "",
      photos: [],
    },
  ];
  desk.library = [];
  desk.librarySeeded = true;
  expect(await run()).toMatchObject({ added: 1, failed: 0 });
  expect(desk.library.map((r) => r.name)).toEqual(["林夏"]);
});
