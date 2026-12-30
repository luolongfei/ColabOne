/**
 * Pure helper utilities for ColabOne Universal Audio Extraction Studio & Audio Asset Library.
 * Fully offline unit-testable with Vitest.
 */

import { t, type ColabOneMessageKey } from "./i18n";
import type {
  ColabOneAudioAssetCategory,
  ColabOneAudioExtractPoint,
  ColabOneAudioExtractStemMeta,
  ColabOneAudioExtractVisualPrompt,
  WorkflowOutput,
} from "./types";

export const COLABONE_AUDIO_LIBRARY_CATEGORIES: ReadonlyArray<{
  key: ColabOneAudioAssetCategory;
  labelKey: ColabOneMessageKey;
}> = [
  { key: "voice_clone", labelKey: "audioLib.catVoiceClone" },
  { key: "bgm", labelKey: "audioLib.catBgm" },
  { key: "sfx", labelKey: "audioLib.catSfx" },
  { key: "instrument", labelKey: "audioLib.catInstrument" },
  { key: "dialogue", labelKey: "audioLib.catDialogue" },
];

export const COLABONE_AUDIO_EXTRACT_PROMPT_PRESETS: ReadonlyArray<{
  prompt: string;
  labelKey: ColabOneMessageKey;
}> = [
  { prompt: "acoustic guitar", labelKey: "audioExtract.presetGuitar" },
  { prompt: "piano solo", labelKey: "audioExtract.presetPiano" },
  { prompt: "guzheng playing", labelKey: "audioExtract.presetGuzheng" },
  { prompt: "violin solo", labelKey: "audioExtract.presetViolin" },
  { prompt: "male voice speaking", labelKey: "audioExtract.presetMaleVoice" },
  { prompt: "female voice speaking", labelKey: "audioExtract.presetFemaleVoice" },
  { prompt: "drums and percussion", labelKey: "audioExtract.presetDrums" },
  { prompt: "rain and thunder", labelKey: "audioExtract.presetRain" },
];

export function formatColabOneMediaTime(sec: number): string {
  const safe = Number.isFinite(sec) && sec > 0 ? sec : 0;
  const total = Math.floor(safe);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const tenths = Math.floor((safe - total) * 10);
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${tenths}`;
}

export function normalizeColabOneCanvasPoint(
  clientX: number,
  clientY: number,
  rect: { left: number; top: number; width: number; height: number },
  label: 0 | 1,
): ColabOneAudioExtractPoint {
  const w = Math.max(1, rect.width);
  const h = Math.max(1, rect.height);
  const x = Math.max(0, Math.min(1, (clientX - rect.left) / w));
  const y = Math.max(0, Math.min(1, (clientY - rect.top) / h));
  return {
    x: Math.round(x * 10000) / 10000,
    y: Math.round(y * 10000) / 10000,
    label,
  };
}

export function normalizeColabOneCanvasBox(
  p1: { x: number; y: number },
  p2: { x: number; y: number },
): [number, number, number, number] | null {
  const x1 = Math.max(0, Math.min(1, Math.min(p1.x, p2.x)));
  const y1 = Math.max(0, Math.min(1, Math.min(p1.y, p2.y)));
  const x2 = Math.max(0, Math.min(1, Math.max(p1.x, p2.x)));
  const y2 = Math.max(0, Math.min(1, Math.max(p1.y, p2.y)));
  if (x2 - x1 < 0.015 || y2 - y1 < 0.015) {
    return null;
  }
  return [
    Math.round(x1 * 10000) / 10000,
    Math.round(y1 * 10000) / 10000,
    Math.round(x2 * 10000) / 10000,
    Math.round(y2 * 10000) / 10000,
  ];
}

export function validateColabOneClipRange(
  startSec: number,
  endSec: number,
  totalDurationSec: number,
): { valid: boolean; start: number; end: number; error: string } {
  const s = Number.isFinite(startSec) ? Math.max(0, startSec) : 0;
  const e = Number.isFinite(endSec) ? Math.max(0, endSec) : 0;
  if (e > 0 && e <= s) {
    return {
      valid: false,
      start: s,
      end: e,
      error: t("audioExtract.clipEndAfterStart"),
    };
  }
  if (totalDurationSec > 0 && s >= totalDurationSec) {
    return {
      valid: false,
      start: s,
      end: e,
      error: t("audioExtract.clipStartExceedsDuration"),
    };
  }
  return {
    valid: true,
    start: Math.round(s * 100) / 100,
    end: totalDurationSec > 0 && e > totalDurationSec ? Math.round(totalDurationSec * 100) / 100 : Math.round(e * 100) / 100,
    error: "",
  };
}

export function serializeColabOneVisualPrompt(
  vp: ColabOneAudioExtractVisualPrompt,
): string {
  if (vp.mode === "none") {
    return "";
  }
  return JSON.stringify({
    mode: vp.mode,
    frame_sec: Number(vp.frame_sec || 0),
    points: vp.points || [],
    box: vp.box || null,
    text_hint: String(vp.text_hint || "").trim(),
    face_track_ids: vp.face_track_ids || [],
    face_bboxes: vp.face_bboxes || [],
  });
}

export const COLABONE_AUDIO_EXTRACT_MANAGED_FIELD_KEYS = new Set<string>([
  "pipeline.scene_mode",
  "pipeline.quality_tier",
  "pipeline.text_prompt",
  "pipeline.start_sec",
  "pipeline.end_sec",
  "pipeline.media_input_id",
  "pipeline.media_filename",
  "pipeline.visual_prompt_json",
]);

export function extractColabOneAudioStemsFromOutputs(
  outputs: WorkflowOutput[],
  taskId?: string,
): Array<{ output: WorkflowOutput; stem: ColabOneAudioExtractStemMeta }> {
  const results: Array<{ output: WorkflowOutput; stem: ColabOneAudioExtractStemMeta }> = [];
  for (const out of outputs || []) {
    if (out.workflow_id !== "audio-extract-studio" && out.kind !== "audio") {
      continue;
    }
    if (taskId && out.task_id && out.task_id !== taskId) {
      continue;
    }
    const cfg = (out.run_config || {}) as Record<string, unknown>;
    const rawStem = cfg.audio_extract_stem as Record<string, unknown> | undefined;
    if (!rawStem || typeof rawStem !== "object") {
      if (out.workflow_id === "audio-extract-studio" && out.kind === "audio") {
        results.push({
          output: out,
          stem: {
            output_id: out.id,
            stem_key: out.filename,
            filename: out.filename,
            label: out.filename,
            category: "dialogue",
            mime: out.mime,
            size: out.size,
          },
        });
      }
      continue;
    }
    results.push({
      output: out,
      stem: {
        output_id: out.id,
        stem_key: String(rawStem.stem_key || out.filename),
        filename: String(rawStem.filename || out.filename),
        label: String(rawStem.label || out.filename),
        category: (String(rawStem.category || "dialogue") as ColabOneAudioAssetCategory),
        gender: String(rawStem.gender || "unknown"),
        f0_median_hz: Number(rawStem.f0_median_hz || 0),
        language: String(rawStem.language || ""),
        emotion: String(rawStem.emotion || ""),
        ref_text: String(rawStem.ref_text || ""),
        duration_sec: Number(rawStem.duration_sec || 0),
        sample_rate: Number(rawStem.sample_rate || 48000),
        channels: Number(rawStem.channels || 1),
        snr_db: Number(rawStem.snr_db || 0),
        is_golden_clip: Boolean(rawStem.is_golden_clip),
        parent_speaker_id: String(rawStem.parent_speaker_id || ""),
        similarity:
          rawStem.similarity !== undefined && rawStem.similarity !== null
            ? Number(rawStem.similarity)
            : undefined,
        engine_used: String(rawStem.engine_used || ""),
        mime: out.mime,
        size: out.size,
      },
    });
  }
  results.sort(
    (a, b) => (Number(b.output.created_at) || 0) - (Number(a.output.created_at) || 0),
  );
  return results;
}

export function inferAudioLibraryCategoryForField(
  fieldKey: string,
): ColabOneAudioAssetCategory | "all" {
  const k = String(fieldKey || "").toLowerCase();
  if (
    k.includes("voice_ref") ||
    k.includes("emotion_ref") ||
    k.includes("target_ref")
  ) {
    return "voice_clone";
  }
  if (k.includes("bgm")) {
    return "bgm";
  }
  if (k.includes("sfx")) {
    return "sfx";
  }
  return "all";
}

export function dataUrlToColabOneAudioFile(
  dataUrl: string,
  filename: string,
  mimeFallback = "audio/wav",
): File {
  const parts = dataUrl.split(",");
  const header = parts[0] || "";
  const b64 = parts[1] || parts[0] || "";
  const mimeMatch = header.match(/^data:([^;]+);base64$/i);
  const mime = mimeMatch ? mimeMatch[1] : mimeFallback;
  const binary = atob(b64);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new File([bytes], filename || "audio_asset.wav", { type: mime });
}
