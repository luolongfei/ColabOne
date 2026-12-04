import { describe, expect, it, vi } from "vitest";
import {
  ColabOneAnimeRunScope,
  colabOneUploadAnimeEpisodeMedia,
} from "./colabOneAnimeMedia";

const image = "data:image/png;base64,aW1hZ2U=";
const audio = "data:audio/wav;base64,YXVkaW8=";
const assetId = (index: number) => index.toString(16).padStart(32, "0");

describe("anime episode media transport", () => {
  it("uploads every media field, deduplicates shared assets, and preserves the editable source", async () => {
    const source = {
      scenes: [{ location_image: image, bgm_audio: audio }],
      shots: [
        {
          start_keyframe: image,
          end_keyframe: image,
          scene_image: image,
          custom_sfx_audio: audio,
          cast_images: [image],
          dialogues: [{ voice_ref_audio: audio, emotion_ref_audio: audio }],
        },
      ],
    };
    const original = JSON.stringify(source);
    const upload = vi
      .fn()
      .mockResolvedValueOnce({ id: assetId(1) })
      .mockResolvedValueOnce({ id: assetId(2) });
    const { cleanPayload, extraInputs } = await colabOneUploadAnimeEpisodeMedia(
      source,
      upload,
      () => true,
    );
    expect(upload).toHaveBeenCalledTimes(2);
    expect(JSON.stringify(source)).toBe(original);
    const json = JSON.stringify(cleanPayload);
    expect(json).not.toContain("data:");
    expect(json.match(/input:pipeline\.anime_media_0/g)).toHaveLength(5);
    expect(json.match(/input:pipeline\.anime_media_1/g)).toHaveLength(4);
    expect(extraInputs).toEqual({
      "pipeline.anime_media_0": assetId(1),
      "pipeline.anime_media_1": assetId(2),
    });
  });

  it("keeps the 32-slot request limit and references later uploads by ID", async () => {
    const shots = Array.from({ length: 34 }, (_, index) => ({
      start_keyframe: `data:image/png;base64,${btoa(String(index))}`,
    }));
    let sequence = 0;
    const upload = vi.fn(async () => ({ id: assetId(++sequence) }));
    const result = await colabOneUploadAnimeEpisodeMedia(
      { shots },
      upload,
      () => true,
    );
    expect(Object.keys(result.extraInputs)).toHaveLength(32);
    expect(
      Object.keys(result.extraInputs).every((key) =>
        /^[A-Za-z0-9_-]+\.[^.]{1,80}$/.test(key),
      ),
    ).toBe(true);
    const clean = result.cleanPayload.shots as Array<{
      start_keyframe: string;
    }>;
    expect(clean[31].start_keyframe).toBe("input:pipeline.anime_media_31");
    expect(clean[32].start_keyframe).toBe(`input_id:${assetId(33)}`);
    expect(clean[33].start_keyframe).toBe(`input_id:${assetId(34)}`);
  });

  it("discards in-flight uploads after a scope change even if the same runtime is selected again", async () => {
    const scope = new ColabOneAnimeRunScope();
    const generation = scope.generation;
    let finish!: (value: { id: string }) => void;
    const upload = vi.fn(
      () =>
        new Promise<{ id: string }>((resolve) => {
          finish = resolve;
        }),
    );
    const pending = colabOneUploadAnimeEpisodeMedia(
      { shots: [{ start_keyframe: image, end_keyframe: audio }] },
      upload,
      () => scope.generation === generation,
    );
    const rejected = expect(pending).rejects.toThrow("已切换");
    scope.reset();
    finish({ id: assetId(1) });
    await rejected;
    expect(upload).toHaveBeenCalledTimes(1);
  });

  it("does not reuse prepared references after reset, edited JSON, or a different runtime", () => {
    const scope = new ColabOneAnimeRunScope();
    scope.prepare("runtime-a", "anime", "episode");
    expect(scope.matches("runtime-a", "anime", "episode")).toBe(true);
    expect(scope.matches("runtime-b", "anime", "episode")).toBe(false);
    expect(scope.matches("runtime-a", "other", "episode")).toBe(false);
    expect(scope.matches("runtime-a", "anime", "edited")).toBe(false);
    scope.reset();
    expect(scope.matches("runtime-a", "anime", "episode")).toBe(false);
  });

  it("rejects malformed media and failed upload responses, then permits a fresh retry", async () => {
    const upload = vi
      .fn()
      .mockResolvedValueOnce({ id: "bad-id" })
      .mockResolvedValueOnce({ id: assetId(1) });
    await expect(
      colabOneUploadAnimeEpisodeMedia(
        { shots: [{ start_keyframe: "data:image/png,broken" }] },
        upload,
        () => true,
      ),
    ).rejects.toThrow("Base64");
    expect(upload).not.toHaveBeenCalled();
    const source = { shots: [{ start_keyframe: image }] };
    await expect(
      colabOneUploadAnimeEpisodeMedia(source, upload, () => true),
    ).rejects.toThrow("上传分镜素材失败");
    const retry = await colabOneUploadAnimeEpisodeMedia(
      source,
      upload,
      () => true,
    );
    expect(retry.extraInputs["pipeline.anime_media_0"]).toBe(assetId(1));
  });
});
