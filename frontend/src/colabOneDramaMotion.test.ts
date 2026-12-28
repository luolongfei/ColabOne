import { expect, it } from "vitest";
import {
  colabOneDramaMatches,
  colabOneDramaPayload,
  colabOneDramaProject,
  colabOneDramaShot,
  colabOneDramaSnapshot,
} from "./colabOneShortDrama";
import {
  colabOneDramaBeatRange,
  colabOneDramaBeatTimes,
  colabOneDramaMotionFrames,
  colabOneDramaReferenceTime,
  colabOneDramaMotionSource,
} from "./colabOneDramaMotion";
import { colabOneDramaFile, colabOneOpenDramaFile } from "./colabOneDramaFile";
import { colabOneUploadAnimeEpisodeMedia } from "./colabOneAnimeMedia";
import { colabOneDirectorObservation } from "./colabOneDramaDirectorRun";

it("uses the same first, middle and last guide samples for inspection and upload", () => {
  for (const seconds of [2, 4, 8, 14]) {
    const count = colabOneDramaMotionFrames(seconds);
    const at = (index: number) => colabOneDramaReferenceTime(seconds, count, index);
    expect(at(0)).toBe(0);
    expect(at(count - 1)).toBeCloseTo(seconds - 1 / 24, 8);
    expect(at(-1)).toBe(0);
    expect(at(count)).toBe(at(count - 1));
    for (let i = 1; i < count; i++)
      expect(at(i) - at(i - 1)).toBeCloseTo(at(1), 8);
  }
});

const media: Record<string, string> = {
  box: "data:video/mp4;base64,YWJj",
  actor: "data:image/png;base64,ZGVm",
};
function scene() {
  const p = colabOneDramaProject();
  const s = colabOneDramaShot();
  p.shots = [s];
  p.roles = [
    { id: "one", name: "夏", intro: "", personality: "", photos: ["actor"] },
  ];
  s.desc = "她接过礼盒。";
  s.seconds = 5;
  s.cast = ["one"];
  s.setup = { blockingBeat: "道具交接" };
  s.motion = {
    key: "box",
    enabled: false,
    source: colabOneDramaMotionSource(s, p),
    label: "交接",
  };
  return { p, s };
}

it("keeps preview-only media and shot review controls out of H3, including cache equality", async () => {
  const { p, s } = scene();
  const clean = colabOneDramaSnapshot(p);
  delete clean.shots[0].motion;
  s.beatRange = [45, 57];
  expect(colabOneDramaMatches(p, clean)).toBe(true);
  const payload = () =>
    colabOneDramaPayload(
      p,
      "draft",
      (k) => media[k],
      () => "",
    );
  const files: string[] = [];
  const result = await colabOneUploadAnimeEpisodeMedia(
    payload(),
    async ({ filename }) => {
      files.push(filename);
      return { id: "1".repeat(32) };
    },
    () => true,
    "drama",
  );
  expect(files).toEqual(["drama_reference_1.png"]);
  expect(JSON.stringify(result.cleanPayload)).not.toContain('"motion');
  const baseline = payload().shots[0];
  s.motion!.enabled = true;
  expect(payload().shots[0]).toEqual({ ...baseline, motion_video: media.box });
  expect(colabOneDramaMatches(p, clean)).toBe(false);
  s.camera = "绕场";
  expect(payload).toThrow("重新确认白模");
  s.motion!.enabled = false;
  expect(payload().shots[0]).not.toHaveProperty("motion_video");
});

it("round trips actor and movement keys separately and rejects remote URLs", async () => {
  const { p, s } = scene();
  s.motion!.enabled = true;
  s.beatRange = [45, 57];
  const file = colabOneDramaFile(p, media);
  const { project, photos } = await colabOneOpenDramaFile(file, new Set(), []);
  const shot = project.shots[0];
  expect(shot.motion!.key).not.toBe("box");
  expect(shot.beatRange).toEqual([45, 57]);
  const payload = colabOneDramaPayload(
    project,
    "draft",
    (k) => photos[k],
    () => "",
  );
  expect(payload.shots[0].motion_video).toBe(media.box);
  expect(payload.shots[0].cast_images).toEqual([media.actor]);
  for (const url of [
    "https://example.invalid/scene.mp4",
    "file:///movie",
    media.actor,
  ]) {
    const invalid = colabOneDramaFile(p, { ...media, box: url });
    await expect(
      colabOneOpenDramaFile(invalid, new Set(), []),
    ).rejects.toThrow();
  }
});

it("samples two points inside shared support with evidence before and after", () => {
  const { p, s } = scene();
  expect(colabOneDramaMotionFrames(5)).toBe(124);
  const range = colabOneDramaBeatRange(s)!;
  expect(range).toEqual([47, 58]);
  const times = colabOneDramaBeatTimes(s.seconds, range);
  expect(times.slice(3, 7)).toEqual([2.12, 2.45, 2.75, 3.2]);
  const observation = colabOneDirectorObservation(p, 0, "", "", times);
  expect(observation.shot.plannedActionSeconds).toEqual([2.35, 2.9]);
  expect(JSON.stringify(observation)).not.toContain('"motion');
  for (const size of [1, 2, 5, 14, 15]) {
    for (const [a, b] of [
      [10, 14],
      [47, 58],
      [86, 90],
      [10, 90],
    ]) {
      const samples = colabOneDramaBeatTimes(size, [a, b]);
      expect(samples.length).toBe(9);
      expect(
        samples.every(
          (t, i) => t > 0 && t < size && (!i || t > samples[i - 1]),
        ),
      ).toBe(true);
    }
  }
  s.setup = { blockingBeat: "紧急避险" };
  expect(colabOneDramaBeatRange(s)).toBeUndefined();
});
