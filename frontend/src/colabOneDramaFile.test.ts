import { colabOneDramaMixMatches } from "./colabOneDramaScore";
import { it, expect } from "vitest";
import {
  colabOneDramaProject,
  colabOneDramaDirection,
  colabOneDramaShot,
  colabOneDramaSnapshot,
  colabOneDramaVersionKey,
  colabOneDramaPayload,
} from "./colabOneShortDrama";
import {
  colabOneDramaFile,
  colabOneOpenDramaFile,
  colabOneRestoreDramaLinks,
} from "./colabOneDramaFile";
import { colabOneUploadAnimeEpisodeMedia } from "./colabOneAnimeMedia";
function example() {
  const p = colabOneDramaProject();
  p.roles = [
    {
      id: "a",
      name: "夏",
      intro: "",
      personality: "",
      photos: ["a1", "a2", "a3"],
    },
  ];
  const sh = colabOneDramaShot();
  sh.desc = "她停了下来。";
  sh.firstFrame = "a1";
  sh.lastFrame = "a2";
  sh.lines = [
    { id: "line", who: "a", mood: "轻快", text: "到了吗？", keep: true },
  ];
  sh.priority = { a: "a3" };
  p.shots = [sh];
  p.versions.push({
    task: "old",
    output: "clip",
    pass: "draft",
    plan: colabOneDramaSnapshot(p),
  });
  const photos = {
    a1: "data:image/jpeg;base64,AA==",
    a2: "data:image/png;base64,AQ==",
    a3: "data:image/webp;base64,Ag==",
    extra: "unrelated",
  };
  return { p, photos, blob: colabOneDramaFile(p, photos) };
}
it("opens an independent editable cut with all references and only authorized matching output links", async () => {
  const { p, photos, blob } = example();
  const src = await blob.text();
  expect(src).not.toContain("unrelated");
  const restored = await colabOneOpenDramaFile(blob, new Set(), [
    { id: "clip", task_id: "current" },
  ]);
  const next = restored.project;
  expect(next.versions[0].task).toBe("current");
  expect(next.roles[0].id).not.toBe("a");
  expect(next.roles[0].photos[1]).toBe(next.shots[0].lastFrame);
  expect(next.shots[0].lines[0].who).toBe(next.roles[0].id);
  expect(
    colabOneDramaPayload(
      next,
      "draft",
      (k) => restored.photos[k],
      () => "",
    ),
  ).toEqual(
    colabOneDramaPayload(
      p,
      "draft",
      (k) => photos[k as keyof typeof photos],
      () => "",
    ),
  );
  const copy = await colabOneOpenDramaFile(blob, new Set([p.id]), []);
  expect(copy.project.versions).toHaveLength(0);
  expect(copy.project.id).not.toBe(p.id);
  const reimport = await colabOneOpenDramaFile(
    colabOneDramaFile(copy.project, copy.photos),
    new Set([copy.project.id, p.id]),
    [],
  );
  expect(reimport.project.id).not.toBe(copy.project.id);
  expect(
    colabOneDramaPayload(
      reimport.project,
      "final",
      (k) => reimport.photos[k],
      () => "",
    ),
  ).toEqual(
    colabOneDramaPayload(
      p,
      "final",
      (k) => photos[k as keyof typeof photos],
      () => "",
    ),
  );
});
it("restores late library links once and keeps them tied to the imported cut", async () => {
  const { project, photos } = await colabOneOpenDramaFile(
    example().blob,
    new Set(),
    [],
  );
  const saved = async () =>
    JSON.parse(await colabOneDramaFile(project, photos).text()).links;
  expect(await saved()).toEqual({ draft: "clip" });
  project.shots[0].desc = "她向前一步。";
  expect(await saved()).toEqual({});
  colabOneRestoreDramaLinks(project, [{ id: "other" }]);
  expect(project.versions).toHaveLength(0);
  for (let i = 0; i < 2; i++)
    colabOneRestoreDramaLinks(project, [{ id: "clip", task_id: "late" }]);
  expect(project.pendingLinks).toBeUndefined();
  expect(project.versions).toHaveLength(1);
  expect(project.versions[0].task).toBe("late");
  expect(project.versions[0].plan.shots[0].desc).toBe("她停了下来。");
  expect(await saved()).toEqual({});
});
it("keeps separate 768P, upscaled and regenerated cuts through late restores without carrying payment state", async () => {
  const { p, photos } = example();
  const plan = colabOneDramaSnapshot(p);
  for (const delivery of [undefined, "sr1080", "h3_1080"] as const) {
    const task = delivery || "native";
    p.versions.push({ task, pass: "final", delivery, plan, output: task });
  }
  const blob = colabOneDramaFile(p, photos);
  const data = JSON.parse(await blob.text());
  expect(data.links).toEqual({
    draft: "clip",
    final: "native",
    sr1080: "sr1080",
    h3_1080: "h3_1080",
  });
  expect(data.plan).not.toHaveProperty("delivery");
  const { project, photos: media } = await colabOneOpenDramaFile(
    blob,
    new Set(),
    [{ id: "native" }, { id: "clip" }],
  );
  expect(project.pendingLinks?.ids).toEqual({
    sr1080: "sr1080",
    h3_1080: "h3_1080",
  });
  expect(
    JSON.parse(await colabOneDramaFile(project, media).text()).links,
  ).toEqual(data.links);
  for (const id of ["sr1080", "h3_1080"])
    colabOneRestoreDramaLinks(project, [{ id }]);
  expect(project.pendingLinks).toBeUndefined();
  expect(project.versions.map(colabOneDramaVersionKey)).toEqual([
    "final",
    "draft",
    "sr1080",
    "h3_1080",
  ]);
  expect(project.versions.filter((v) => v.pass === "final")).toHaveLength(3);
  expect(
    JSON.parse(await colabOneDramaFile(project, media).text()).links,
  ).toEqual(data.links);
  data.links.sr1080 = "native";
  await expect(
    colabOneOpenDramaFile(new Blob([JSON.stringify(data)]), new Set(), []),
  ).rejects.toThrow();
});
it("preserves current direction across photo and role remapping, drops stale notes on export", async () => {
  const { p, photos } = example();
  const s = p.shots[0];
  s.direction = colabOneDramaDirection(s, p, {
    action: "Camera glides away.",
    ambience: "Rain.",
    voices: ["Light."],
  });
  const file = colabOneDramaFile(p, photos);
  const { project } = await colabOneOpenDramaFile(file, new Set(), []);
  expect(project.shots[0].direction?.action).toBe("Camera glides away.");
  p.roles[0].personality = "急性子";
  const json = JSON.parse(await colabOneDramaFile(p, photos).text());
  expect(json.plan.shots[0].direction).toBeUndefined();
});
it("rejects device paths, missing assets, invalid role bindings and unsafe image content", async () => {
  const raw = await example().blob.text();
  for (const [key, value] of [
    ["data:image/jpeg;base64,AA==", "file:///plain.jpg"],
    ["data:image/png;base64,AQ==", "data:image/svg+xml;base64,AA=="],
    ['"who":"a"', '"who":"unknown"'],
    ['"lastFrame":"a2"', '"lastFrame":"missing"'],
    ['"a3":', '"__proto__":'],
    ['"draft":"clip"', '"draft":"file:///output"'],
  ]) {
    const modified = raw.replace(key, value);
    expect(modified).not.toBe(raw);
    await expect(
      colabOneOpenDramaFile(new Blob([modified]), new Set(), []),
    ).rejects.toThrow();
  }
});
it("limits simultaneous uploads, deduplicates endpoints, and retains the original shot order past 32 references", async () => {
  const urls = Array.from(
    { length: 36 },
    (_, i) => "data:image/jpeg;base64," + i,
  );
  const shots = Array.from({ length: 4 }, (_, i) => ({
    start_keyframe: urls[i * 9],
    end_keyframe: urls[i * 9 + 1],
    cast_images: urls.slice(i * 9 + 2, i * 9 + 9),
  }));
  let concurrent = 0,
    peak = 0,
    calls = 0;
  const progress: number[] = [];
  const { extraInputs, cleanPayload } = await colabOneUploadAnimeEpisodeMedia(
    { shots: [...shots, shots[0]] },
    async ({ data }) => {
      concurrent++;
      calls++;
      peak = Math.max(peak, concurrent);
      await new Promise((ok) => setTimeout(ok, Number(data) % 3 === 0 ? 8 : 1));
      concurrent--;
      return { id: Number(data).toString(16).padStart(32, "0") };
    },
    () => true,
    "drama",
    (n) => progress.push(n),
  );
  expect(calls).toBe(36);
  expect(peak).toBe(3);
  expect(extraInputs["pipeline.drama_media_1"]).toBe("1".padStart(32, "0"));
  expect((cleanPayload.shots as any[])[3].cast_images.at(-1)).toBe(
    "input_id:" + (35).toString(16).padStart(32, "0"),
  );
  expect((cleanPayload.shots as any[])[4].start_keyframe).toBe(
    "input:pipeline.drama_media_0",
  );
  expect(progress).toEqual(Array.from({ length: 37 }, (_, i) => i));
  expect(JSON.stringify(cleanPayload)).not.toContain("base64");
});
it("stops starting uploads on failure and drains the others before retry", async () => {
  let started = 0,
    active = 0;
  await expect(
    colabOneUploadAnimeEpisodeMedia(
      {
        shots: [
          {
            cast_images: ["1", "2", "3", "4"].map(
              (x) => "data:image/png;base64," + x,
            ),
          },
        ],
      },
      async ({ data }) => {
        started++;
        if (data === "1") throw new Error("failed");
        active++;
        await new Promise((r) => setTimeout(r, 5));
        active--;
        return { id: "a".repeat(32) };
      },
      () => true,
      "drama",
    ),
  ).rejects.toThrow("failed");
  expect(active).toBe(0);
  expect(started).toBe(3);
});
it("exports both soundtracks for the same picture and restores late dry links", async () => {
  const { p, photos } = example();
  p.scoreMode = "off";
  p.shots[0].music = { mood: "suspense", intensity: 3, brief: "Soft pulse" };
  const plan = colabOneDramaSnapshot(p);
  p.versions.unshift(
    {
      task: "scored",
      output: "music",
      pass: "draft",
      scoreMode: "auto",
      plan,
    },
    {
      task: "guided",
      output: "hd",
      pass: "final",
      delivery: "sr1080",
      scoreMode: "auto",
      reuseDraftAudio: true,
      plan,
    },
  );
  p.shots[0].music = { mood: "playful", intensity: 2 };
  const file = colabOneDramaFile(p, photos);
  const raw = JSON.parse(await file.text());
  expect(raw.links).toEqual({ draft: "music", sr1080: "hd" });
  const { project, photos: images } = await colabOneOpenDramaFile(
    file,
    new Set(),
    [{ id: "music" }, { id: "hd" }],
  );
  expect(project.scoreMode).toBe("off");
  expect(project.shots[0].music).toEqual(p.shots[0].music);
  expect(
    colabOneDramaMixMatches(
      { ...project, scoreMode: "auto" },
      project.versions[1],
    ),
  ).toBe(false);
  expect(
    colabOneDramaMixMatches(
      { ...plan, scoreMode: "auto" },
      project.versions[1],
    ),
  ).toBe(true);
  expect(project.versions).toMatchObject([
    { output: "hd", scoreMode: "auto", reuseDraftAudio: true },
    { output: "music", scoreMode: "auto" },
  ]);
  expect(project.pendingLinks?.ids).toEqual({ draft: "clip" });
  const saved = colabOneDramaFile(project, images);
  expect(JSON.parse(await saved.text()).mixes).toHaveLength(3);
  colabOneRestoreDramaLinks(project, [{ id: "clip" }]);
  expect(project.versions.at(-1)).toMatchObject({
    output: "clip",
    scoreMode: "off",
  });
  expect(project.pendingLinks).toBeUndefined();
  raw.mixes.push({ key: "draft", output: "../other", scoreMode: "auto" });
  await expect(
    colabOneOpenDramaFile(new Blob([JSON.stringify(raw)]), new Set(), []),
  ).rejects.toThrow();
});
