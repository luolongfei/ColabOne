"""Colab-side H3-Base shot rendering, edit cache and sound-aware assembly."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

from common.comfyui import (
    ColabOneShortDramaShot,
    ColabOneShortDramaSpec,
    WorkflowRunRequest,
    colabone_short_drama_request,
)
from server.digital_human import _run_ffmpeg_command

COLABONE_H3_REVISION = "7361244d1a5a44bb6d1b3e72b9b2fe3d7bba968e"
COLABONE_H3_WEIGHTS = {
    "diffusion_models/minimax_h3_fl2va_pruned_bf16.safetensors": (
        40225724176, "a32572fb90b5508b201ec7c2eddcc184b13ddfd3c6f6d2cf06a0b46535d541b4",
    ),
    "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors": (
        20970379616, "e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a",
    ),
    "diffusion_models/minimax_h3_ref2va_pruned_bf16.safetensors": (
        40225724176, "37c0da793e20ca735272ec2be655f08a2e10f97a3ec8fdfb40f5b39a736ed6fe",
    ),
    "diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors": (
        20970379616, "9255f52b6677845ad238f20dfaafa94727053694127ab7f255c048f0f9365779",
    ),
    "text_encoders/qwen3vl_32b_minimax_h3_bf16.safetensors": (
        51506295256, "600d567f6a9629c8574e8e7041b199bdd9c59a986afa7906910a81919610607d",
    ),
    "text_encoders/qwen3vl_32b_minimax_h3_int8_convrot.safetensors": (
        27141342152, "bc2ced0fbea64757fa9acddccfc0b3f4819d1dcf1da6c124d690d368be283923",
    ),
    "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": (
        15687142551, "35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6",
    ),
    "vae/minimax_h3_audio_vae_fp32.safetensors": (
        605254808, "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48",
    ),
    "vae/minimax_h3_video_vae_fp16.safetensors": (
        5207808496, "7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522",
    ),
    "vae/minimax_h3_video_vae_int8_convrot.safetensors": (
        2811065184, "52a2c8c73583c86e4f41cdcce3a6ad0ea562987bc0bf3d60a0cef5f5c8e60c0e",
    ),
}


def _variant(shot: ColabOneShortDramaShot) -> str:
    if (shot.start_keyframe or shot.end_keyframe) and not (shot.scene_image or shot.cast_images):
        return "fl2va"
    return "ref2va"


def colabone_h3_models(vram_mib: int, variant: str = "ref2va") -> list[dict]:
    """Use the same weights for both passes so draft approval keeps the cast conditioning."""
    large = vram_mib >= 70 * 1024
    dit = "bf16" if large else "int8_convrot"
    encoder = "bf16" if vram_mib >= 90 * 1024 else "int8_convrot" if vram_mib >= 40 * 1024 else "nvfp4_awq"
    vae = "fp16" if large else "int8_convrot"
    paths = [
        f"diffusion_models/minimax_h3_{variant}_pruned_{dit}.safetensors",
        f"text_encoders/qwen3vl_32b_minimax_h3_{encoder}.safetensors",
        f"vae/minimax_h3_video_vae_{vae}.safetensors",
        "vae/minimax_h3_audio_vae_fp32.safetensors",
    ]
    return [
        {
            "repo": "Comfy-Org/MiniMax-H3", "revision": COLABONE_H3_REVISION,
            "path": path, "target_dir": path.split("/")[0],
            "size": COLABONE_H3_WEIGHTS[path][0], "sha256": COLABONE_H3_WEIGHTS[path][1],
        }
        for path in paths
    ]


def _dimensions(spec: ColabOneShortDramaSpec) -> tuple[int, int]:
    w, h = (832, 480) if spec.quality == "draft" else (1344, 768)
    return (w, h) if spec.aspect_ratio == "16:9" else (h, w)


def _prompt(spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot) -> str:
    # Use one visual identity across all views, and one voice label per speaker.
    views: dict[str, list[str]] = {}
    for i, name in enumerate(shot.cast_image_names, 2 if shot.scene_image else 1):
        views.setdefault(name, []).append(f"<Picture {i}>")
    subjects = {name: f"<Subject {i}>" for i, name in enumerate(views, 1)}
    speakers: dict[str, int] = {}
    definitions, retention = [], []
    if shot.scene_image:
        definitions.append("<Picture 1> anchors the environment and composition of [Shot 1].")
        retention.append("<Picture 1> ([Shot 1]): fully_preserved - setting, lighting and viewpoint.")
    for name, pictures in views.items():
        label = subjects[name]
        definitions.append(f"{label} is {name}, the same individual in {', '.join(pictures)}.")
        retention.append(f"{label} ([Shot 1]): fully_preserved - identity, face, hair and costume.")
    parts = [
        "subject_definitions:", *definitions,
        f"summary: One continuous {spec.aspect_ratio} shot. Complete the action and speech within "
        f"{shot.duration_seconds} seconds, then hold. No subtitles, overlays or watermarks.",
        "retention_analysis:", *retention,
        "detailed_description:", spec.style,
        "[Shot 1] " + " ".join(filter(None, (shot.scene, shot.framing, shot.camera_motion,
                                             shot.continuity, shot.visual_prompt))),
    ]
    if shot.start_keyframe:
        parts.append("Start precisely in the supplied opening frame, preserving the subjects, layout and lighting.")
    if shot.end_keyframe:
        parts.append("Move continuously into the supplied closing frame. Resolve the action there without a cut.")
    if shot.kind == "cutaway":
        parts.append("An empty establishing shot with no people.")
    if shot.offscreen:
        parts.append("Keep all speakers off screen. No cut to a talking face, no visible lip movement.")
    if not shot.dialogues:
        parts.append("No speech.")
    for line in shot.dialogues:
        name = line.speaker_name
        speaker_id = speakers.setdefault(name, len(speakers) + 1)
        language = {"zh": "Chinese", "en": "English", "ja": "Japanese"}[line.language]
        mood = f" ({line.emotion_prompt})" if line.emotion_prompt else ""
        delivery = "speaks off screen" if shot.offscreen else "speaks"
        parts.append(f"{subjects.get(name, name)} (S{speaker_id}) {delivery}{mood}, "
                     f"<d>[{language}] {line.text_primary}</d>")
    parts.extend(["overall_soundscape: " + (shot.sfx_prompt or "Natural location ambience and synchronized Foley."),
                  "non_diegetic_music: None."])
    return "\n".join(filter(None, parts))


def _frames(shot: ColabOneShortDramaShot) -> int:
    # FL2VA ends on the last sampled frame. Short inserts use the nearest supported grid.
    n = shot.duration_seconds * 24
    if not (shot.end_keyframe and _variant(shot) == "fl2va"):
        n = max(124, n)
    return n + (5 - n) % 17


def colabone_h3_graph(spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot,
                      models: list[dict], images: list[str]) -> dict:
    """Native ComfyUI audiovisual graph. Both decoders consume the joint latent."""
    dit, encoder, video_vae, audio_vae = [Path(m["path"]).name for m in models]
    w, h = _dimensions(spec)
    frames = _frames(shot)
    if len(images) != len(shot.media()):
        raise ValueError("分镜参考图与上传素材数量不一致")
    graph: dict[str, dict] = {}

    def node(key: str, kind: str, **inputs: Any) -> list:
        graph[key] = {"class_type": kind, "inputs": inputs}
        return [key, 0]

    model = node("1", "UNETLoader", unet_name=dit, weight_dtype="default")
    clip = node("2", "CLIPLoader", clip_name=encoder, type="minimax", device="default")
    video = node("3", "VAELoader", vae_name=video_vae)
    audio = node("4", "VAELoader", vae_name=audio_vae)
    loaders = iter(node(str(30 + i), "LoadImage", image=name) for i, name in enumerate(images))
    anchors = {}
    if shot.start_keyframe:
        anchors["first_frame"] = next(loaders)
    if shot.end_keyframe:
        anchors["last_frame"] = next(loaders)
    params = dict(clip=clip, vae=video, prompt=_prompt(spec, shot), width=w, height=h, length=frames)
    if _variant(shot) == "fl2va":
        conditioning = node("5", "MiniMaxH3ImageToVideo", **params, **anchors)
    else:
        refs = {f"ref_images.ref_image_{i}": image for i, image in enumerate(loaders)}
        conditioning = node("5", "MiniMaxH3ReferenceToVideo", **params, audio_vae=audio,
                            ref_image_size="match", **refs)
        # Mixed shots have a separate reference track. Anchor the last frame of the
        # edited shot, since the sampler may produce extra frames beyond this cut.
        for k, (slot, image) in enumerate(anchors.items()):
            idx = 0 if slot == "first_frame" else shot.duration_seconds * 24 - 1
            conditioning = node(str(20 + k), "MiniMaxH3AddGuide", positive=conditioning,
                                latent=["5", 1], vae=video, image=image, frame_idx=idx)
    noise = node("6", "RandomNoise", noise_seed=shot.seed)
    sampler = node("7", "KSamplerSelect", sampler_name="res_multistep")
    sigmas = node("8", "BasicScheduler", model=model, scheduler="simple",
                  steps=8 if spec.quality == "draft" else 20, denoise=1.0)
    guider = node("9", "BasicGuider", model=model, conditioning=conditioning)
    samples = node("10", "SamplerCustomAdvanced", noise=noise, sampler=sampler, sigmas=sigmas,
                   guider=guider, latent_image=["5", 1])
    pixels = node("11", "VAEDecode", samples=samples, vae=video)
    sound = node("12", "VAEDecodeAudio", samples=samples, vae=audio)
    movie = node("13", "CreateVideo", images=pixels, audio=sound, fps=24.0)
    node("14", "SaveVideo", video=movie, format="mp4", filename_prefix="video/ColabOne_H3",
         **{"format.codec": "auto"})
    return graph


def _edit_clip(task: Any, ffmpeg: str, src: Path, dst: Path, spec: ColabOneShortDramaSpec,
               shot: ColabOneShortDramaShot) -> None:
    width, height = _dimensions(spec)
    duration = shot.duration_seconds
    args = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    vf = f"scale={width}:{height},setsar=1,fps=24"
    af = ""
    if shot.kind == "card":
        args += ["-loop", "1", "-framerate", "24", "-i", str(src),
                 "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        vf += f",fade=t=in:d=0.25,fade=t=out:st={duration - 0.25}:d=0.25"
    else:
        args += ["-i", str(src)]
        if shot.end_keyframe and _variant(shot) == "fl2va":
            # Evenly discard padding frames between the two endpoints. Trimming with
            # -t alone would throw away the very last (conditioned) frame.
            n, target = _frames(shot), duration * 24
            vf += f",select='eq(n,round(selected_n*{n - 1}/{target - 1}))',setpts=N/(24*TB)"
            af = f"atempo={n / target:.10f},"
    args += [
        "-t", str(duration), "-vf", vf, "-af", f"{af}apad,afade=t=out:st={duration - 0.04}:d=0.04",
        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "fast",
        "-crf", "19" if spec.quality == "draft" else "16",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(dst),
    ]
    _run_ffmpeg_command(args, task, dst.with_suffix(".log"))


def _trim_cache(cache: Path, limit: int = 2 * 1024**3) -> None:
    # Keep recently used takes on the VM. The output store owns the assembled films.
    try:
        entries = []
        for clip in cache.glob("*.mp4"):
            if len(clip.stem) == 64 and all(c in "0123456789abcdef" for c in clip.stem) and not clip.is_symlink():
                meta = clip.stat()
                entries.append((meta.st_mtime_ns, meta.st_size, clip))
        for _, size, clip in sorted(entries, reverse=True):
            if size > limit:
                clip.unlink(missing_ok=True)
            else:
                limit -= size
    except OSError:
        # Best-effort cleanup must never turn a completed export into a failed task.
        pass


class ColabOneShortDramaRunner:
    def __init__(self, comfy: Any) -> None:
        self.comfy = comfy

    def _memory(self) -> int:
        return int((self.comfy.runtime.gpu_info() or {}).get("total_mib") or 0)

    def ensure_ready(self, task: Any, hf_token: str = "", progress_range=None, *, models=None) -> None:
        if not models:
            models = colabone_h3_models(self._memory())
        pack = {
            "id": "short-drama-h3", "name": "短剧片场 · H3-Base",
            "models": models, "custom_nodes": [], "node_patches": [], "pip_packages": [],
            "min_vram_mib": 22528,
            "min_disk_mib": sum(item["size"] for item in models) // (1024 * 1024) + 4096,
        }
        self.comfy.ensure_template_ready(task, pack, hf_token=hf_token, progress_range=progress_range)

    def run(self, task: Any, wf: dict, req: WorkflowRunRequest) -> list[dict]:
        start = time.monotonic()
        spec, ids = colabone_short_drama_request(req)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("远端缺少 ffmpeg，无法剪辑短剧")
        files: dict[str, Path] = {}
        digests: dict[str, str] = {}
        for uid in ids:
            task.check()
            _, path = self.comfy.store.input_file(uid)
            if path.suffix.lower() != ".png":
                raise ValueError("短剧参考素材必须为已上传的图片")
            files[uid] = path
            with path.open("rb") as stream:
                digests[uid] = hashlib.file_digest(stream, "sha256").hexdigest()

        memory = self._memory()
        cache = Path(self.comfy.runtime.root) / "short-drama-clips"
        cache.mkdir(exist_ok=True)
        count = len(spec.shots)
        uploaded: dict[str, str] = {}
        prepared = False
        needed: dict[str, dict] = {}
        takes = []
        for shot in spec.shots:
            media = [req.inputs[r[6:]] if r.startswith("input:") else r[9:] for r in shot.media()]
            models = colabone_h3_models(memory, _variant(shot)) if shot.kind != "card" else []
            # The same photo in the first and last slots has different meaning.
            fingerprint = json.dumps([
                COLABONE_H3_REVISION, spec.project_id, spec.quality, spec.aspect_ratio,
                [m["sha256"] for m in models], _prompt(spec, shot), shot.kind, shot.seed,
                shot.take, shot.duration_seconds, bool(shot.start_keyframe), bool(shot.end_keyframe),
                bool(shot.scene_image), [digests[mid] for mid in media],
            ], ensure_ascii=False)
            clip = cache / (hashlib.sha256(fingerprint.encode()).hexdigest() + ".mp4")
            if not clip.is_file() or not clip.stat().st_size:
                needed.update((m["path"], m) for m in models)
            takes.append((shot, media, models, clip))

        with tempfile.TemporaryDirectory(dir=cache) as temp:
            work = Path(temp)
            playlist = []
            for idx, (shot, media, models, clip) in enumerate(takes):
                task.check()
                label = f"第 {idx+1}/{count} 镜 · 第 {shot.take} 条"
                if clip.is_file() and clip.stat().st_size > 0:
                    task.note(f"{label} · 沿用已拍素材")
                    clip.touch()
                else:
                    if shot.kind == "card":
                        src = files[media[0]]
                    else:
                        if not prepared:
                            self.ensure_ready(task, req.hf_token, (0.01, 0.14), models=list(needed.values()))
                            prepared = True
                        for mid in media:
                            if mid not in uploaded:
                                task.check()
                                uploaded[mid] = self.comfy._upload_input_file(files[mid].name, files[mid])
                        task.note(f"{label} · H3 {_variant(shot).upper()} · {len(media)} 张图")
                        graph = colabone_h3_graph(spec, shot, models, [uploaded[m] for m in media])
                        outputs = self.comfy._execute_single_prompt(
                            task, wf, graph, segment_label=label, save_to_store=False, output_dir=work,
                            progress_range=(0.14 + 0.8 * idx / count, 0.14 + 0.8 * (idx + 1) / count),
                        )
                        src = next((Path(o["path"]) for o in outputs if str(o["path"]).lower().endswith(".mp4")), None)
                        if not src:
                            raise RuntimeError(f"{label} 未返回视频")
                    task.check()
                    edited = work / "take.mp4"
                    _edit_clip(task, ffmpeg, src, edited, spec, shot)
                    edited.replace(clip)
                    if shot.kind != "card":
                        src.unlink(missing_ok=True)
                if not (work / clip.name).exists():
                    (work / clip.name).hardlink_to(clip)
                playlist.append(f"file '{clip.name}'\nduration {shot.duration_seconds}\n")

            task.check()
            task.note("正在合成短剧与现场声音")
            # Only internally generated hex basenames enter the concat file.
            manifest = work / "timeline.txt"
            manifest.write_text("".join(playlist), encoding="utf-8")
            result = work / "episode.mp4"
            _run_ffmpeg_command([
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "1", "-i", str(manifest),
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(result),
            ], task, work / "edit.log")
            task.check()
            quality = "480P" if spec.quality == "draft" else "768P"
            title = "".join(ch for ch in spec.title if ch.isalnum() or ch in " _-")[:48] or "短剧"
            record = self.comfy.store.save_output_file(
                src_path=result, workflow_id=wf["id"], workflow_name=wf["name"],
                filename=f"{title}_{quality}.mp4", elapsed=time.monotonic() - start, task_id=task.id,
                run_config={"pipeline": "short_drama", "project_id": spec.project_id,
                            "quality": spec.quality, "aspect_ratio": spec.aspect_ratio, "shots": count},
            )
            with task.lock:
                task.outputs.append(record)
            _trim_cache(cache)
            task.note(f"{quality} 短剧制作完成 · 共 {count} 镜")
            return [record]
