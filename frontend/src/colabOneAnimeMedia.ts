import { colabOneDramaMotionSheets } from "./colabOneDramaMotionUpload";
import { colabOneDramaMotionFrames } from "./colabOneDramaMotion";
export class ColabOneAnimeRunScope {
  generation = 0;
  private prepared: {
    runtimeId: string | undefined;
    workflowId: string;
    json: string;
  } | null = null;

  reset() {
    this.generation += 1;
    this.prepared = null;
  }

  prepare(runtimeId: string | undefined, workflowId: string, json: string) {
    this.prepared = { runtimeId, workflowId, json };
  }

  matches(
    runtimeId: string | undefined,
    workflowId: string,
    json: unknown,
  ): boolean {
    return Boolean(
      this.prepared &&
      this.prepared.runtimeId === runtimeId &&
      this.prepared.workflowId === workflowId &&
      this.prepared.json === json,
    );
  }
}

function animeMimeToExt(mime: string, fallback: string): string {
  const m = mime.toLowerCase();
  if (m.includes("png")) return "png";
  if (m.includes("jpeg") || m.includes("jpg")) return "jpg";
  if (m.includes("webp")) return "webp";
  if (m.includes("mpeg") || m.includes("mp3")) return "mp3";
  if (m.includes("flac")) return "flac";
  if (m.includes("ogg")) return "ogg";
  if (m.includes("mp4") || m.includes("m4a")) return "m4a";
  if (m.includes("wav")) return "wav";
  if (m.includes("otf") || m.includes("opentype")) return "otf";
  if (m.includes("ttf") || m.includes("truetype") || m.includes("sfnt"))
    return "ttf";
  return fallback;
}

export async function colabOneUploadAnimeEpisodeMedia(
  episodePayload: Record<string, unknown>,
  upload: (payload: {
    filename: string;
    data: string;
  }) => Promise<{ id?: string }>,
  isCurrent: () => boolean,
  prefix: "anime" | "drama" = "anime",
  onProgress?: (done: number, total: number) => void,
  signal?: AbortSignal,
): Promise<{
  cleanPayload: Record<string, unknown>;
  extraInputs: Record<string, string>;
}> {
  // Clone only the edited containers. Serializing a full episode here could
  // duplicate the same high-resolution portrait hundreds of times in memory.
  const cloned: Record<string, unknown> = { ...episodePayload };
  for (const key of ["scenes", "shots"]) {
    const rows = episodePayload[key];
    if (Array.isArray(rows))
      cloned[key] = rows.map((row) => {
        if (!row || typeof row !== "object") return row;
        const copy = { ...row };
        if (Array.isArray(row.dialogues))
          copy.dialogues = row.dialogues.map((d: unknown) =>
            d && typeof d === "object" ? { ...d } : d,
          );
        return copy;
      });
  }
  const extraInputs: Record<string, string> = {};
  const dedup = new Map<string, string>();
  let uploadIndex = 0;

  async function offloadIfDataUrl(
    val: unknown,
    filePrefix: string,
    defaultExt: string,
  ): Promise<unknown> {
    if (!isCurrent())
      throw new Error("工作流或远端实例已切换，已取消本次分镜素材上传");
    if (typeof val !== "string") return val;
    const trimmed = val.trim();
    if (!trimmed.startsWith("data:")) return val;
    const cached = dedup.get(trimmed);
    if (cached) return cached;
    const match = /^data:([^;]+);base64,(.+)$/s.exec(trimmed);
    if (!match)
      throw new Error("分镜素材不是有效的 Base64 数据，请重新选择素材");
    const ext = animeMimeToExt(match[1], defaultExt);
    const idx = uploadIndex++;
    const filename = `${filePrefix}_${idx + 1}.${ext}`;
    const res = await upload({
      filename,
      data: match[2],
    });
    if (!isCurrent()) {
      throw new Error("工作流或远端实例已切换，已取消本次分镜素材上传");
    }
    const assetId = typeof res?.id === "string" ? res.id.trim() : "";
    if (!/^[a-f0-9]{32}$/.test(assetId)) {
      throw new Error(`远端上传分镜素材失败：${filename}`);
    }
    let marker: string;
    if (idx < 32) {
      const slotKey = `pipeline.${prefix}_media_${idx}`;
      extraInputs[slotKey] = assetId;
      marker = `input:${slotKey}`;
    } else {
      marker = `input_id:${assetId}`;
    }
    dedup.set(trimmed, marker);
    return marker;
  }

  // Preload the unique images in small parallel batches. Slot IDs are reserved
  // in shot order above, even when network responses arrive out of order.
  if (prefix === "drama" && Array.isArray(cloned.shots)) {
    const unique = new Set<string>();
    for (const shot of cloned.shots) {
      if (!shot || typeof shot !== "object") continue;
      for (const url of [
        shot.start_keyframe,
        shot.end_keyframe,
        shot.scene_image,
        ...(Array.isArray(shot.cast_images) ? shot.cast_images : []),
      ]) {
        if (typeof url === "string" && url.trim().startsWith("data:"))
          unique.add(url.trim());
      }
    }
    const videos = new Map<string, Map<number, string[]>>();
    let total = unique.size;
    for (const shot of cloned.shots) {
      if (shot?.motion_video === undefined) continue;
      const durations =
        videos.get(shot.motion_video) ?? new Map<number, string[]>();
      if (!durations.has(shot.duration_seconds)) {
        durations.set(shot.duration_seconds, []);
        total += Math.ceil(
          colabOneDramaMotionFrames(shot.duration_seconds) / 36,
        );
      }
      videos.set(shot.motion_video, durations);
    }
    const queue = unique.values();
    let failed = false;
    let done = 0;
    async function worker() {
      try {
        while (!failed) {
          const item = queue.next();
          if (item.done) return;
          await offloadIfDataUrl(item.value, "drama_reference", "png");
          if (!failed) onProgress?.(++done, total);
        }
      } catch (e) {
        failed = true;
        throw e;
      }
    }
    if (total) onProgress?.(0, total);
    const results = await Promise.allSettled(
      Array.from({ length: Math.min(3, unique.size) }, worker),
    );
    for (const result of results)
      if (result.status === "rejected") throw result.reason;

    for (const shot of cloned.shots) {
      if (shot?.motion_video === undefined) continue;
      const source = shot.motion_video;
      delete shot.motion_video;
      const durations = videos.get(source)!;
      const seconds = shot.duration_seconds;
      let sheets = durations.get(seconds)!;
      if (!sheets.length) {
        sheets = await colabOneDramaMotionSheets(
          source,
          seconds,
          cloned.aspect_ratio,
          async (sheet) => {
            const marker = await offloadIfDataUrl(sheet, "drama_motion", "png");
            onProgress?.(++done, total);
            return String(marker);
          },
          isCurrent,
          signal,
        );
        durations.set(seconds, sheets);
      }
      shot.motion_sheets = sheets;
    }
  }

  if (Array.isArray(cloned.scenes)) {
    for (let si = 0; si < cloned.scenes.length; si += 1) {
      const sc = cloned.scenes[si];
      if (!sc || typeof sc !== "object") continue;
      const scObj = sc as Record<string, unknown>;
      scObj.location_image = await offloadIfDataUrl(
        scObj.location_image,
        `${prefix}_scene_${si + 1}_loc`,
        "png",
      );
      scObj.bgm_audio = await offloadIfDataUrl(
        scObj.bgm_audio,
        `${prefix}_scene_${si + 1}_bgm`,
        "wav",
      );
    }
  }

  if (Array.isArray(cloned.shots)) {
    for (let i = 0; i < cloned.shots.length; i += 1) {
      const sh = cloned.shots[i];
      if (!sh || typeof sh !== "object") continue;
      const shObj = sh as Record<string, unknown>;
      shObj.start_keyframe = await offloadIfDataUrl(
        shObj.start_keyframe,
        `${prefix}_shot_${i + 1}_start`,
        "png",
      );
      shObj.end_keyframe = await offloadIfDataUrl(
        shObj.end_keyframe,
        `${prefix}_shot_${i + 1}_end`,
        "png",
      );
      shObj.scene_image = await offloadIfDataUrl(
        shObj.scene_image,
        `${prefix}_shot_${i + 1}_scene`,
        "png",
      );
      shObj.custom_sfx_audio = await offloadIfDataUrl(
        shObj.custom_sfx_audio,
        `${prefix}_shot_${i + 1}_sfx`,
        "wav",
      );
      if (Array.isArray(shObj.cast_images)) {
        const nextCast: unknown[] = [];
        for (let ci = 0; ci < shObj.cast_images.length; ci += 1) {
          nextCast.push(
            await offloadIfDataUrl(
              shObj.cast_images[ci],
              `${prefix}_shot_${i + 1}_cast_${ci + 1}`,
              "png",
            ),
          );
        }
        shObj.cast_images = nextCast;
      }
      if (Array.isArray(shObj.dialogues)) {
        for (let di = 0; di < shObj.dialogues.length; di += 1) {
          const dlg = shObj.dialogues[di];
          if (!dlg || typeof dlg !== "object") continue;
          const dObj = dlg as Record<string, unknown>;
          dObj.voice_ref_audio = await offloadIfDataUrl(
            dObj.voice_ref_audio,
            `${prefix}_shot_${i + 1}_dlg_${di + 1}_voice`,
            "wav",
          );
          dObj.emotion_ref_audio = await offloadIfDataUrl(
            dObj.emotion_ref_audio,
            `${prefix}_shot_${i + 1}_dlg_${di + 1}_emo`,
            "wav",
          );
        }
      }
    }
  }

  if (cloned.subtitles && typeof cloned.subtitles === "object") {
    const subObj = { ...(cloned.subtitles as Record<string, unknown>) };
    if (subObj.style && typeof subObj.style === "object") {
      const styleObj = { ...(subObj.style as Record<string, unknown>) };
      if (
        typeof styleObj.custom_font === "string" &&
        styleObj.custom_font.trim().startsWith("data:")
      ) {
        styleObj.custom_font = await offloadIfDataUrl(
          styleObj.custom_font,
          `${prefix}_subtitle_font`,
          "ttf",
        );
      }
      subObj.style = styleObj;
    }
    cloned.subtitles = subObj;
  }

  return { cleanPayload: cloned, extraInputs };
}
