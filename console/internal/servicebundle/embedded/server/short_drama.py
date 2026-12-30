"""Colab-side H3-Base shot rendering, edit cache and sound-aware assembly."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from common.comfyui import (
    COLABONE_DRAMA_READINGS,
    FONT_INPUT_EXTENSIONS,
    ColabOneShortDramaLine,
    ColabOneDramaSubtitleCue,
    ColabOneShortDramaShot,
    ColabOneShortDramaSpec,
    WorkflowRunRequest,
    colabone_short_drama_request,
    is_valid_colabone_font_bytes,
)
from server.digital_human import _run_ffmpeg_command
from server.short_drama_align import colabone_drama_align_shots
from server.short_drama_mix import colabone_drama_mix
from server.short_drama_music import colabone_drama_score
from server.short_drama_regen import colabone_drama_regenerate
from server.short_drama_sr import COLABONE_DRAMA_SR_REVISION, colabone_drama_super_resolve
from server.short_drama_subtitles import (
    COLABONE_SUBTITLE_FONTS,
    colabone_build_drama_ass,
    colabone_build_drama_srt,
    colabone_burn_drama_subtitles,
    colabone_drama_subtitle_cues,
    colabone_extract_font_family_name,
    colabone_stage_subtitle_font,
    sanitize_colabone_font_family,
)

COLABONE_H3_VIDEO_NODE = "14"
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
    # The FL checkpoint also implements T2VA. Never send an empty set of
    # references to the reference-only checkpoint.
    return "ref2va" if shot.scene_image or shot.cast_images or shot.motion_sheets else "fl2va"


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


def _delivery_dimensions(spec: ColabOneShortDramaSpec) -> tuple[int, int]:
    if not spec.delivery:
        return _dimensions(spec)
    return (1920, 1080) if spec.aspect_ratio == "16:9" else (1080, 1920)


def _legacy_prompt(spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot) -> str:
    """Reproduce the old cache key for recovering previously approved audio only."""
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


def _steps(quality: str, shot: ColabOneShortDramaShot) -> int:
    # These are base weights, without a distilled turbo adapter. Give speech
    # enough joint A/V steps even when auditioning on the small canvas.
    if quality == "final":
        return 25 if _variant(shot) == "ref2va" else 20
    if len(set(shot.cast_image_names)) > 1:
        return 16
    return 12 if shot.dialogues or shot.cast_images else 8


def _reference_size(quality: str, shot: ColabOneShortDramaShot, memory: int, pixels: list[int]) -> str:
    # Each full-size reference adds tokens at every denoising step. Budget
    # the extra area over the native canvas, never drop views to fit it.
    if quality != "final" or _variant(shot) != "ref2va" or memory < 70 * 1024:
        return "match"
    canvas = 1344 * 768
    extra = sum(max(0, area - canvas) for area in pixels)
    budget = 8 if shot.duration_seconds <= 8 else 2
    return "max" if extra <= budget * canvas else "match"


def _alignment(shot: ColabOneShortDramaShot, delivery: str = "") -> str:
    """FL2VA refers only to keyframes that were actually supplied, in order."""
    end = f"{_frames(shot, delivery) / 24:.2f}"
    if shot.start_keyframe and shot.end_keyframe:
        return ("How the reference pictures align with the target video: "
                f"Picture 1 (from Shot 1) aligns with 0.00 seconds, Picture 2 (from Shot 1) with {end} seconds.")
    if shot.start_keyframe:
        return "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced."
    if shot.end_keyframe:
        return ("How the reference pictures align with the target video: "
                f"<Picture 1> (from [Shot 1]) aligns with the {end}-second mark of the target video.")
    return ""


def _rehearsal_direction(shot: ColabOneShortDramaShot) -> str:
    if shot.kind == "cutaway" or shot.offscreen:
        return ("<Video 1> ([Shot 1] timing): partially_preserved - follow the directed motion and camera path. "
                "Discard rehearsal figures, colors and materials.")
    return (
        "<Video 1> ([Shot 1] blocking): partially_preserved - "
        "follow only staging, movement timing, contact order and camera path. "
        "Colors identify performers only. Preserve balance and shift weight naturally through visible supports. "
        "Let posture and expression follow the scene. Avoid rigid poses and blank mannequin faces."
        " Never copy simplified mannequin hands. Reconstruct visible hands with a natural wrist "
        "aligned to the forearm, one thumb and four distinct fingers, allowing natural occlusion. "
        "Keep fingers separate, bending around the contact surface without passing through another "
        "hand, skin, fabric or a prop. Keep each held object continuous through occlusion. "
        "For a handoff, establish the receiving grip before release."
    )


def _listener_direction(shot: ColabOneShortDramaShot, subjects: dict[str, str], action: str) -> str:
    """Bind a two-person exchange when possible. The staged action assigns any larger group."""
    spoken = [line.speaker_name for line in shot.dialogues if line.delivery == "dialogue"]
    if not spoken or shot.offscreen or shot.kind == "cutaway":
        return ""
    # After alias substitution, remaining performer numbers are people without
    # portraits. Do not assign a bystander a line meant for one of them.
    participants = set(subjects).union(spoken, re.findall(r"\bperformer [0-9]+\b", action.lower()))
    if len(participants) < 2:
        return ""
    if len(subjects) == len(participants) == 2:
        listener = next(tag for name, tag in subjects.items() if name != spoken[0])
        roles = f"On the first dialogue line {listener} listens to {subjects[spoken[0]]}. Follow each change of speaker."
    else:
        roles = "Follow the addressed listener in each exchange. Others keep their own timing."
    return (roles + " The listener continues the existing action or stays still until the key words "
            "or visible change register. Respond to urgent commands at their audible onset. "
            "Avoid anticipatory reactions, automatic nods and mirrored gestures.")


def _speech_text(line: ColabOneShortDramaLine) -> tuple[str, str]:
    if not line.readings:
        return line.text_primary, ""
    # The model can ignore a direction alone for ambiguous Chinese text.
    # Confine the phonetic spelling to the speech tag, never the transcript.
    text = list(line.text_primary)
    cues = []
    for hint in sorted(line.readings, key=lambda x: x.index):
        text[hint.index] = COLABONE_DRAMA_READINGS[hint.char][hint.pinyin]
        cues.append(f"{hint.index + 1} {hint.pinyin}")
    return "".join(text), " (Mandarin syllables by character position: " + ", ".join(cues) + ")"


def _prompt(spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot) -> str:
    """Match the graph's picture order, including any previous shot's closing frame."""
    reference = _variant(shot) == "ref2va"
    anchors = {}
    definitions, retention = [], []
    for slot, key in (("first frame", shot.has_first_frame), ("last frame", shot.end_keyframe)):
        if not key:
            continue
        tag = f"<Picture {len(anchors) + 1}>"
        anchors[slot] = tag
        definitions.append(f"{tag} establishes the {slot} of [Shot 1].")
        retention.append(f"{tag} ([Shot 1] {slot}): fully_preserved - match this endpoint only.")

    # Only the two timed AddGuide slots are keyframes. A composition image
    # shares their reference sequence but cannot override the action or camera.
    sources = list(anchors.values())
    composition = ""
    if shot.scene_image:
        composition = f"<Picture {len(sources) + 1}>"
        sources.append(composition)
        definitions.append(f"{composition} establishes the composition of [Shot 1].")
        retention.append(
            f"{composition} ([Shot 1] composition): partially_preserved - "
            "preserve set layout, furnishings, light direction and screen axis. "
            "Use framing, depth, occlusion and relative placement of scripted subjects and props as guides. "
            "Ignore extra people, text and temporary props."
        )

    views: dict[str, list[str]] = {}
    if shot.kind == "cutaway" and shot.cast_images:
        # A legacy shot may retain portraits after conversion to a cutaway.
        for _ in shot.cast_images:
            tag = f"<Picture {len(sources) + 1}>"
            sources.append(tag)
            definitions.append(f"{tag} is an unused portrait.")
            retention.append(f"{tag} ([Shot 1]): weak_reference - exclude the sitter, pose and background.")
    else:
        for i, name in enumerate(shot.cast_image_names):
            view = shot.cast_image_views[i] if shot.cast_image_views else ""
            label = f"<Picture {len(sources) + i + 1}>"
            views.setdefault(name, []).append(f"{label} ({view})" if view else label)
    subjects = {name: f"<Subject {i}>" for i, name in enumerate(views, 1)}
    for name, pictures in views.items():
        label = subjects[name]
        definitions.append(f"{label} is {name}, the same individual in {', '.join(pictures)}.")
        retention.append(f"{label} (appears in [Shot 1]): fully_preserved - facial features, hair, build and wardrobe only.")

    style = spec.style if spec.style != "跟随参考图" else ""
    seconds = str(shot.duration_seconds)
    if _frames(shot, spec.delivery) != _frames(shot):
        seconds = f"{_frames(shot, spec.delivery) / 24:.2f}"
    duration = f"One continuous {spec.aspect_ratio} shot lasting {seconds} seconds."
    sections = []
    if reference:
        tasks = []
        if anchors:
            tasks.append("keyframe completion")
        tasks.append("reference generation")
        sources.extend(subjects.values())
        if shot.motion_sheets:
            sources.append("<Video 1>")
            definitions.append("<Video 1> is a silent blocking rehearsal for [Shot 1].")
            retention.append(_rehearsal_direction(shot))
        source_text = ", ".join(sources)
        sections.extend([
            "subject_definitions:\n" + "\n".join(definitions),
            f"summary: [{' + '.join(tasks)}] {duration} Follow the defined roles of {source_text}.",
            "retention_analysis:\n" + "\n".join(retention),
        ])
        opening = style or "Keep the scene's lighting and color palette consistent."
        body = [f"detailed_description: {opening}\n[Shot 1]"]
    else:
        if instruction := _alignment(shot, spec.delivery):
            sections.append(instruction)
        body = [f"integrated_multimodal_description: [Shot 1] {duration}", style]

    if first := anchors.get("first frame"):
        body.append(f"Begin precisely at {first}, preserving the opening composition and light.")
        if shot.continue_previous:
            body.append("This is the preceding take's actual closing frame. Continue in the same camera setup "
                        "from these exact poses, eyelines, wardrobe, hand positions and prop states. "
                        "Perform only the new beat. Never reset to a reference portrait or repeat a completed action.")
    if composition:
        body.append(f"Use {composition} for spatial continuity. Let poses, action and viewpoint evolve as directed.")
    if shot.motion_sheets:
        body.append("Fit the rehearsal motion in <Video 1> to the specified endpoints." if anchors else
                    "Use <Video 1> for motion timing.")
    if subjects:
        body.append("For " + ", ".join(subjects.values()) + ", ignore portrait backgrounds, "
                    "poses, expressions and incidental props.")
        if len(subjects) > 1:
            body.append("Keep identities distinct and eyelines matched through the directed movement.")
    if shot.kind == "cutaway":
        body.append("The frame contains no people.")
    offscreen = shot.offscreen or shot.kind == "cutaway"
    if shot.offscreen or (shot.kind == "cutaway" and shot.dialogues):
        body.append("Keep all speakers off screen throughout.")
    action = " ".join(filter(None, (shot.scene, shot.framing, shot.camera_motion, shot.continuity, shot.visual_prompt)))
    # English direction uses project-wide performer numbers. Subject numbers
    # are local to this shot and follow first appearance in its actual inputs.
    aliases = {key.lower(): tag for key, tag in subjects.items()}
    action = re.sub(r"\bperformer [0-9]+\b", lambda m: aliases.get(m[0].lower(), m[0]), action, flags=re.I)
    if direction := _listener_direction(shot, subjects, action):
        body.append(direction)
    voiceover = any(line.delivery != "dialogue" for line in shot.dialogues)
    if voiceover:
        # A conditional or remembered event in narration is not a blocking cue.
        # Keep this before line_cue=start, even if the shot opens with speech.
        body.append("Narration and thoughts are audio only. Show only the directed visible action. "
                    "Never act out events mentioned only in the voiceover.")
        if shot.kind == "cutaway":
            body.append("Keep props in their established positions unless the visual direction moves them. "
                        "No hands, figures or reflections of people enter the empty frame.")
    action_start = len(body)
    body.append(action)
    if not shot.dialogues:
        body.append("No speech or narration.")
    elif offscreen or voiceover:
        body.append("Deliver the lines once, in order. Never add a person, cut to a speaker "
                    "or animate lips for a voiceover.")
        if shot.kind != "cutaway" and voiceover:
            body.append("Only the audience hears narration or inner monologue. "
                        "Continue the staged action without reacting to those words.")
        if not offscreen and any(line.delivery == "dialogue" for line in shot.dialogues):
            body.append("Only the actor speaking an on-camera line moves their lips during that line.")
    else:
        body.append("Deliver the lines once, in order. Only the current speaker articulates the words.")
    speakers: dict[tuple[bool, str], int] = {}
    for index, line in enumerate(shot.dialogues):
        name = line.speaker_name
        # An actor's thoughts and dialogue share a voice. A narrator is never a cast member,
        # even if an actor happens to have the same name.
        narrator = line.delivery == "narration"
        speaker_id = speakers.setdefault((narrator, name), len(speakers) + 1)
        language = {"zh": "Chinese", "en": "English", "ja": "Japanese"}[line.language]
        voice = f" ({line.emotion_prompt})" if line.emotion_prompt else ""
        who = f"{subjects.get(name, name)} (S{speaker_id})"
        text, readings = _speech_text(line)
        voice += readings
        spoken = f"<d>[{language}] {text}</d>"
        if narrator:
            speech = (f"An unseen external narrator (S{speaker_id}){voice} delivers a voiceover, {spoken} "
                      "while all visible lips remain closed.")
        elif line.delivery == "inner":
            speech = (f"Inner monologue in the voice of {who}{voice}, heard only as a private voiceover, "
                      f"{spoken} while all visible lips remain closed.")
        elif offscreen:
            speech = f"{who}{voice} says in an off-screen voiceover: {spoken} while all visible lips remain closed."
        else:
            speech = f"{who} speaks{voice}, {spoken}"
        # Ref2VA and base both read in playback order. A warning delivered
        # after the description of the reaction can land after everyone ducks.
        if index == 0 and shot.line_cue == "start":
            body.insert(action_start, f"At the very first frame, {speech}")
        elif index == 0 and shot.line_cue == "after":
            body.append(f"As the main movement settles, {speech}")
        else:
            body.append(speech)
    if last := anchors.get("last frame"):
        body.append(f"Converge continuously on {last}. Finish in its exact composition without cutting.")
    body.append("Complete the action before the cut. Keep the image free of subtitles, overlays and watermarks.")
    # H3 provides a dry dialogue/Foley track. The score spans cuts and is
    # added only after editorial approval, never to audio guides or sample keys.
    sound = shot.sfx_prompt or "Natural location ambience and synchronized Foley."
    sections.extend([" ".join(filter(None, body)), "overall_soundscape: " + sound, "non_diegetic_music: None."])
    return "\n\n".join(sections)


def _frames(shot: ColabOneShortDramaShot, delivery: str = "") -> int:
    # Both H3 nodes support 17k+5 frames. A five-second minimum for short
    # reference shots can put the punchline entirely outside the edited cut.
    # Official regeneration needs the untouched H3 output, at least 107
    # frames. The editor maps both ends back to the requested shot length.
    native = shot.native_frames()
    return max(107, native) if delivery == "h3_1080" else native


def colabone_h3_graph(spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot,
                      models: list[dict], images: list[str], *, audio_guide: str = "",
                      ref_image_size: str = "match", motion_video: str = "") -> dict:
    """Native ComfyUI audiovisual graph. Both decoders consume the joint latent."""
    dit, encoder, video_vae, audio_vae = [Path(m["path"]).name for m in models]
    w, h = _dimensions(spec)
    frames = _frames(shot, spec.delivery)
    if bool(shot.motion_sheets) != bool(motion_video):
        raise ValueError("本镜运动参考与预演文件不一致")
    if len(images) != len(shot.media()) + int(shot.continue_previous):
        raise ValueError("分镜参考图与上传素材数量不一致")
    graph: dict[str, dict] = {}

    def node(key: str, kind: str, **inputs: Any) -> list:
        graph[key] = {"class_type": kind, "inputs": inputs}
        return [key, 0]

    model = node("1", "UNETLoader", unet_name=dit, weight_dtype="default")
    clip = node("2", "CLIPLoader", clip_name=encoder, type="minimax", device="default")
    video = node("3", "VAELoader", vae_name=video_vae)
    audio = node("4", "VAELoader", vae_name=audio_vae)
    loaders = [node(str(30 + i), "LoadImage", image=name) for i, name in enumerate(images)]
    anchors = {}
    if shot.has_first_frame:
        anchors["first_frame"] = loaders[0]
    if shot.end_keyframe:
        anchors["last_frame"] = loaders[len(anchors)]
    params = dict(clip=clip, vae=video, prompt=_prompt(spec, shot), width=w, height=h, length=frames)
    if _variant(shot) == "fl2va":
        conditioning = node("5", "MiniMaxH3ImageToVideo", **params, **anchors)
    else:
        # AddGuide pins a frame in time but is invisible to the text encoder.
        # Share the existing LoadImage nodes with the numbered reference slots.
        refs = {f"ref_images.ref_image_{i}": image for i, image in enumerate(loaders)}
        if motion_video:
            movie = node("17", "LoadVideo", file=motion_video)
            refs["ref_videos.ref_video_0"] = node("18", "GetVideoComponents", video=movie)
        conditioning = node("5", "MiniMaxH3ReferenceToVideo", **params, audio_vae=audio,
                            ref_image_size=ref_image_size, **refs)
        # The edit maps the first and last sampled frames to the shot boundaries.
        for k, (slot, image) in enumerate(anchors.items()):
            idx = 0 if slot == "first_frame" else frames - 1
            conditioning = node(str(20 + k), "MiniMaxH3AddGuide", positive=conditioning,
                                latent=["5", 1], vae=video, image=image, frame_idx=idx)
    if audio_guide:
        track = node("15", "LoadAudio", audio=audio_guide)
        conditioning = node("16", "MiniMaxH3AddGuide", positive=conditioning,
                            latent=["5", 1], audio_vae=audio, audio=track, frame_idx=0)
    noise = node("6", "RandomNoise", noise_seed=shot.seed)
    sampler = node("7", "KSamplerSelect", sampler_name="res_multistep")
    sigmas = node("8", "BasicScheduler", model=model, scheduler="simple",
                  steps=_steps(spec.quality, shot), denoise=1.0)
    guider = node("9", "BasicGuider", model=model, conditioning=conditioning)
    samples = node("10", "SamplerCustomAdvanced", noise=noise, sampler=sampler, sigmas=sigmas,
                   guider=guider, latent_image=["5", 1])
    pixels = node("11", "VAEDecode", samples=samples, vae=video)
    sound = node("12", "VAEDecodeAudio", samples=samples, vae=audio)
    movie = node("13", "CreateVideo", images=pixels, audio=sound, fps=24.0)
    node(COLABONE_H3_VIDEO_NODE, "SaveVideo", video=movie, format="mp4", filename_prefix="video/ColabOne_H3",
         **{"format.codec": "auto"})
    return graph


def colabone_h3_progress(event: dict) -> dict:
    """Map node-local counters onto a single shot, independent of reference count."""
    phase = event.get("phase")
    node = event.get("node_title")
    label, fraction = "准备拍摄", 0.02
    if phase == "done":
        label, fraction = "本镜拍摄完成", 1.0
    elif node in ("LoadVideo", "GetVideoComponents"):
        label, fraction = "读取运动参考", 0.07
    elif node == "LoadAudio":
        label, fraction = "读取初剪原声", 0.08
    elif node in ("MiniMaxH3ImageToVideo", "MiniMaxH3ReferenceToVideo", "MiniMaxH3AddGuide"):
        label, fraction = "处理参考画面", 0.08
    elif node == "SamplerCustomAdvanced" or (not node and phase == "sampling"):
        # The node count includes every image loader. It can be over 90% before
        # the first denoising step. Only the sampler's own steps drive this span.
        step, total = event.get("step"), event.get("max_steps")
        if phase == "sampling" and type(step) is int and type(total) is int and total > 1:
            return {**event, "node_title": "生成画面与声音",
                    "fraction": 0.15 + 0.73 * max(0, min(step, total)) / total}
        label, fraction = "准备生成画面与声音", 0.15
    elif node in ("VAEDecode", "VAEDecodeAudio"):
        label, fraction = "处理画面与声音", 0.90
    elif node in ("CreateVideo", "SaveVideo"):
        label, fraction = "保存本镜", 0.97
    return {**event, "node_title": label, "fraction": fraction, "step": None, "max_steps": None}


def _motion_video(task: Any, ffmpeg: str, sheets: list[Path], frames: int, work: Path) -> bytes:
    # The desktop samples both endpoints into 6x6 sheets. Only normalized
    # image assets reach this directory, never a client container or path.
    with tempfile.TemporaryDirectory(dir=work) as name:
        folder = Path(name)
        for i, path in enumerate(sheets):
            task.check()
            shutil.copyfile(path, folder / f"page-{i:02d}.png")
        dst = folder / "motion.mp4"
        _run_ffmpeg_command([
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", "2/3", "-i", str(folder / "page-%02d.png"),
            "-vf", "untile=6x6,setsar=1", "-frames:v", str(frames), "-an",
            "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", str(dst),
        ], task, folder / "motion.log")
        return dst.read_bytes()


def _guide_audio(task: Any, ffmpeg: str, draft: Path, shot: ColabOneShortDramaShot, work: Path,
                 delivery: str = "") -> bytes:
    # Undo the timing correction only for model conditioning. The final
    # mux copies the approved take's AAC packets without resampling them.
    seconds = _frames(shot, delivery) / 24
    if delivery == "h3_1080":
        seconds = min(15, seconds)
    tempo = shot.duration_seconds / seconds
    filters = []
    while tempo < 0.5:
        filters.append("atempo=0.5")
        tempo *= 2
    filters.extend([f"atempo={tempo:.10f}", "apad"])
    dst = work / "guide.wav"
    _run_ffmpeg_command([
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(draft),
        "-map", "0:a:0", "-af", ",".join(filters), "-t", str(seconds),
        "-ar", "32000", "-ac", "2", "-c:a", "pcm_s16le", str(dst),
    ], task, work / "guide.log")
    return dst.read_bytes()


def _edit_clip(task: Any, ffmpeg: str, src: Path, dst: Path, spec: ColabOneShortDramaSpec,
               shot: ColabOneShortDramaShot, draft: Path | None = None, *, source_audio: Path | None = None) -> None:
    width, height = _delivery_dimensions(spec)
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
        if spec.delivery == "h3_1080":
            vf = (f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
                  f"crop={width}:{height},setsar=1,fps=24")
        n, target = _frames(shot, spec.delivery), duration * 24
        if n != target:
            # Keep the complete performance, including late syllables, and
            # distribute the few padding frames across the whole take.
            vf += f",select='eq(n,round(selected_n*{n - 1}/{target - 1}))',setpts=N/(24*TB)"
            tempo = n / target
            while tempo > 2:
                af += "atempo=2,"
                tempo /= 2
            af += f"atempo={tempo:.10f},"
    if draft:
        args += ["-i", str(draft), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"]
    else:
        if source_audio:
            args += ["-i", str(source_audio), "-map", "0:v:0", "-map", "1:a:0"]
        args += ["-af", f"{af}apad,afade=t=out:st={duration - 0.04}:d=0.04",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    args += [
        "-t", str(duration), "-vf", vf,
        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "fast",
        "-crf", "19" if spec.quality == "draft" else "16",
        str(dst),
    ]
    _run_ffmpeg_command(args, task, dst.with_suffix(".log"))


def _cached_clip(cache: Path, fingerprint: list) -> Path:
    payload = json.dumps(fingerprint, ensure_ascii=False)
    return cache / (hashlib.sha256(payload.encode()).hexdigest() + ".mp4")


def _take_key(spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot, models: list[dict],
              digests: list[str], quality: str, ref_image_size: str = "match", *, legacy: bool = False) -> list:
    # Same bytes in a different role must not accidentally select another take.
    prompt = _legacy_prompt if legacy or shot.kind == "card" else _prompt
    key = [
        COLABONE_H3_REVISION, spec.project_id, quality, spec.aspect_ratio,
        [m["sha256"] for m in models], prompt(spec, shot), shot.kind, shot.seed,
        shot.take, shot.duration_seconds, shot.has_first_frame, bool(shot.end_keyframe),
        bool(shot.scene_image), digests,
    ]
    if shot.motion_sheets:
        # Only v2 guarantees the sampled take came from SaveVideo.
        key.append({"motion_v2": len(shot.motion_sheets)})
    if not legacy and shot.kind != "card":
        key.append({"fit_frames": _frames(shot, spec.delivery), "steps": _steps(quality, shot), "ref_image_size": ref_image_size})
    return key


def _approved_draft(cache: Path, spec: ColabOneShortDramaSpec, shot: ColabOneShortDramaShot,
                    models: list[dict], digests: list[str], memory: int) -> Path | None:
    spec = spec.model_copy(update={"quality": "draft", "delivery": "", "h3_confirmed": False})
    draft = _cached_clip(cache, _take_key(spec, shot, models, digests, "draft"))
    if draft.is_file() and not draft.is_symlink() and draft.stat().st_size:
        return draft
    if (shot.line_cue or shot.motion_sheets or shot.continue_previous
            or any(line.readings or line.delivery != "dialogue" for line in shot.dialogues)):
        # Legacy keys omit timing, motion, continuity, voiceovers and readings.
        return None
    # Older clients also sampled text-only shots with the reference checkpoint.
    # Legacy clips may supply approved sound, never replace a new render.
    previous = models if shot.media() else colabone_h3_models(memory, "ref2va")
    key = _take_key(spec, shot, previous, digests, "draft", legacy=True)
    for candidate in ([*key, {"fit_frames": _frames(shot)}], key):
        draft = _cached_clip(cache, candidate)
        if draft.is_file() and not draft.is_symlink() and draft.stat().st_size:
            return draft
    return None


def _render_order(count: int, pending: dict[int, str]) -> list[int]:
    """Batch uncached GPU shots by checkpoint, keeping cards and cache hits in place."""
    batches: dict[str, list[int]] = {}
    for index in range(count):
        if index in pending:
            batches.setdefault(pending[index], []).append(index)
    grouped = iter(index for batch in batches.values() for index in batch)
    return [next(grouped) if index in pending else index for index in range(count)]


def _trim_cache(cache: Path, limit: int = 2 * 1024**3, *, suffix: str = ".mp4") -> None:
    # Keep recently used takes on the VM. The output store owns the assembled films.
    try:
        entries = []
        for clip in cache.glob("*" + suffix):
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


def _has_clip(path: Path) -> bool:
    return not path.is_symlink() and path.is_file() and path.stat().st_size > 0


@dataclass
class _Take:
    shot: ColabOneShortDramaShot
    media: list[str]
    motion: list[Path]
    models: list[dict]
    base: Path
    output: Path
    draft: Path | None
    size: str
    guide: Path | None


def _closing_frame(task: Any, ffmpeg: str, take: _Take, work: Path) -> bytes:
    """Read the last *edited* 24 fps frame, before subtitles, score or upscaling."""
    if not _has_clip(take.base):
        raise ValueError("上镜的原始素材已失效，无法接续，请重新生成上镜")
    # An early EOF can return success with no image. Never reuse an earlier
    # boundary's still in that case, or take the last frame of a truncated clip.
    frame = take.shot.duration_seconds * 24 - 1
    dst = work / "closing.png"
    dst.unlink(missing_ok=True)
    _run_ffmpeg_command([
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-y",
        "-i", str(take.base), "-map", "0:v:0", "-an", "-vf", f"select='eq(n,{frame})'",
        "-frames:v", "1", "-update", "1", str(dst),
    ], task, work / "closing.log")
    if not _has_clip(dst):
        raise ValueError("上镜帧数不完整，无法接续，请重新生成上镜")
    return dst.read_bytes()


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

    def _deliver(self, task: Any, req: WorkflowRunRequest, spec: ColabOneShortDramaSpec,
                 ffmpeg: str, work: Path, files: dict[str, Path], takes: list[_Take]) -> None:
        # Two cuts may deliberately reuse an identical take. Process its
        # fingerprint once, especially before submitting paid regeneration.
        unique: dict[Path, tuple[int, _Take]] = {}
        for i, take in enumerate(takes, 1):
            if not _has_clip(take.output):
                unique.setdefault(take.output, (i, take))
        pending = list(unique.values())
        if not pending:
            return
        if spec.delivery == "sr1080":
            # Release once after *all* H3 sampling. Never reload 40GB per shot.
            free = getattr(self.comfy, "free_memory", None)
            if callable(free) and self.comfy.is_running():
                free(unload_models=True, release_tts_warm=False)
        for position, (index, take) in enumerate(pending, 1):
            task.check()
            shot = take.shot
            label = f"第 {index}/{len(takes)} 镜 · 1080P"
            enhanced, result = work / "enhanced.mp4", work / "delivery.mp4"
            receipt = take.output.with_suffix(".pending.json")
            if spec.delivery == "sr1080":
                task.update(message=f"{label} · Colab 超分")
                width, height = _delivery_dimensions(spec)
                colabone_drama_super_resolve(
                    task, self.comfy, ffmpeg, take.base, enhanced, frames=shot.duration_seconds * 24,
                    width=width, height=height, hf_token=req.hf_token,
                )
                task.check()
                _run_ffmpeg_command([
                    ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(enhanced), "-i", str(take.base), "-map", "0:v:0", "-map", "1:a:0",
                    "-t", str(shot.duration_seconds), "-c", "copy", "-video_track_timescale", "12288", str(result),
                ], task, work / "sound.log")
            elif spec.delivery == "h3_1080":
                task.update(message=f"{label} · MiniMax 官方再生成")
                width, height = _dimensions(spec)
                roles = ["reference_image"] * len(take.media)
                if _variant(shot) == "fl2va":
                    roles = [k for k, ref in (("first_frame", shot.start_keyframe),
                                               ("last_frame", shot.end_keyframe)) if ref]
                references = [(role, files[mid]) for role, mid in zip(roles, take.media, strict=True)]
                if take.guide:
                    _guide_audio(task, ffmpeg, take.guide, shot, work, spec.delivery)
                    references.append(("reference_audio", work / "guide.wav"))
                colabone_drama_regenerate(
                    task, ffmpeg, take.base, enhanced, api_key=req.minimax_api_key, region=req.minimax_region,
                    prompt=_prompt(spec, shot), references=references, frames=_frames(shot, spec.delivery),
                    width=width, height=height, pending=receipt,
                )
                task.check()
                _edit_clip(task, ffmpeg, enhanced, result, spec, shot, take.draft, source_audio=take.base)
            else:
                raise RuntimeError(f"第 {index} 镜缺少已拍素材，请重试")
            task.check()
            result.replace(take.output)
            if spec.delivery == "h3_1080":
                receipt.unlink(missing_ok=True)
            enhanced.unlink(missing_ok=True)
            task.update(progress=0.74 + 0.20 * position / len(pending), monotonic_progress=True)
            task.note(f"{label} 制作完成")

    def run(self, task: Any, wf: dict, req: WorkflowRunRequest) -> list[dict]:
        from PIL import Image

        start = time.monotonic()
        spec, ids = colabone_short_drama_request(req)
        scoring = bool(spec.score and spec.score.mode == "auto")
        remix = bool(spec.score and spec.score.remix_only)
        # Older clients and dry auditions did not send a score. Never opt them
        # into model loading or generation implicitly.
        if spec.score is None and len(spec.shots) > 1:
            task.note("未收到配乐设置，本次仅输出原声。需要配乐可使用分镜缓存单独混音。", "warning")
        subtitles_enabled = bool(spec.subtitles and spec.subtitles.mode == "auto")
        repackage = bool(remix or (spec.subtitles and spec.subtitles.repackage_only))
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("远端缺少 ffmpeg，无法剪辑短剧")

        def resolve(ref: str) -> str:
            return req.inputs[ref[6:]] if ref.startswith("input:") else ref[9:]

        custom_font_id = (
            resolve(spec.subtitles.style.custom_font)
            if (spec.subtitles and spec.subtitles.style.custom_font)
            else ""
        )
        custom_font_path: Path | None = None
        files: dict[str, Path] = {}
        digests: dict[str, str] = {}
        sizes: dict[str, tuple[int, int]] = {}
        for uid in ids:
            task.check()
            _, path = self.comfy.store.input_file(uid)
            if custom_font_id and uid == custom_font_id:
                ext = path.suffix.lstrip(".").lower()
                if ext not in FONT_INPUT_EXTENSIONS or not is_valid_colabone_font_bytes(path.read_bytes(), ext):
                    raise ValueError("自定义字幕字体必须为有效的 TTF 或 OTF 字体文件")
                custom_font_path = path
                continue
            if path.suffix.lower() != ".png":
                raise ValueError("短剧参考素材必须为已上传的图片")
            files[uid] = path
            with Image.open(path) as image:
                sizes[uid] = image.size
            with path.open("rb") as stream:
                digests[uid] = hashlib.file_digest(stream, "sha256").hexdigest()

        memory = self._memory()
        cache = Path(self.comfy.runtime.root) / "short-drama-clips"
        if cache.is_symlink():
            raise RuntimeError("分镜缓存目录不合法")
        cache.mkdir(exist_ok=True)
        count = len(spec.shots)
        uploaded: dict[str, str] = {}
        prepared = False
        needed: dict[str, dict] = {}
        pending: dict[int, str] = {}
        takes: list[_Take] = []
        native_spec = spec.model_copy(update={"delivery": "", "h3_confirmed": False})
        draft_spec = native_spec.model_copy(update={"quality": "draft"})
        previous_draft = ""
        sheet_size = (1920, 3456) if spec.aspect_ratio == "9:16" else (3456, 1920)

        for index, shot in enumerate(spec.shots, 1):
            media = [resolve(ref) for ref in shot.media()]
            motion = [resolve(ref) for ref in shot.motion_sheets]
            if any(sizes[mid] != sheet_size for mid in motion):
                raise ValueError(f"第 {index} 镜运动参考画幅不匹配，请重新同步预演")
            models = colabone_h3_models(memory, _variant(shot)) if shot.kind != "card" else []
            refs = [digests[mid] for mid in (*media, *motion)]
            # Use the preceding native take's fingerprint as the first picture's
            # identity. It already covers the full dependency chain. For draft
            # approval derive the parallel 480P chain, independent of HD audio/SR.
            draft_refs = refs
            if shot.continue_previous:
                draft_refs = ["closing-v1:" + previous_draft, *refs]
                refs = ["closing-v1:" + takes[-1].base.name, *refs]
            if index < count and spec.shots[index].continue_previous:
                previous_draft = _cached_clip(cache, _take_key(draft_spec, shot, models, draft_refs, "draft")).name
            size = _reference_size(spec.quality, shot, memory, [sizes[m][0] * sizes[m][1] for m in media])
            fingerprint = _take_key(spec, shot, models, refs, spec.quality, size)
            draft = None
            if spec.reuse_draft_audio and shot.kind != "card":
                # No client-supplied file paths or output IDs. Match the project,
                # approved take, prompt and actual input bytes, even after reupload.
                draft = _approved_draft(cache, spec, shot, models, draft_refs, memory)
                if draft is None:
                    raise ValueError(f"第 {index} 镜的初剪原声已不在这台设备。请在当前实例重新生成并审看 480P 初剪。")
                with draft.open("rb") as stream:
                    fingerprint.append({"draft_audio": hashlib.file_digest(stream, "sha256").hexdigest()})
            base = output = _cached_clip(cache, fingerprint)
            if spec.delivery and shot.kind == "card":
                base = output = _cached_clip(cache, ["card-1080-v1", base.name])
            elif spec.delivery == "sr1080":
                # Same approved 768P edit as a regular final, even if generated previously.
                output = _cached_clip(cache, [COLABONE_DRAMA_SR_REVISION, base.name])
            elif spec.delivery == "h3_1080":
                # The API requires the unedited joint audiovisual sample. Keep
                # the original and receipt across retries, including cancellation.
                base = _cached_clip(cache, ["h3-native-v1", base.name])
                output = _cached_clip(cache, ["h3-2k-1080-v1", req.minimax_region, base.name])
            # Preflight the *whole* edit before doing any work. A missing
            # 1080P take cannot fall back to re-upscaling the 768P source.
            # Static title cards (kind == "card") can be re-encoded locally in FFmpeg
            # without GPU sampling when the user adjusts cardStyle during repackage.
            if repackage and shot.kind != "card" and not _has_clip(output):
                action_label = "单独重压字幕" if (spec.subtitles and spec.subtitles.repackage_only and not remix) else "单独混音"
                raise ValueError(f"第 {index} 镜的原始素材不在当前实例，无法{action_label}。已保留原版，未重拍。")
            if models and not _has_clip(output) and not _has_clip(base):
                if shot.continue_previous and index - 2 not in pending and not _has_clip(takes[-1].base):
                    raise ValueError(f"第 {index} 镜需要上镜的原始素材，请先恢复上镜，无法从超分成片接续。")
                # Refuse first-pass HD sampling even for clients that bypass the studio.
                # Checking the same inputs as the audio guide does not enable that guide.
                if spec.quality == "final" and draft is None and _approved_draft(
                    cache, spec, shot, models, draft_refs, memory
                ) is None:
                    raise ValueError(
                        f"第 {index} 镜在当前实例没有匹配的 480P 初剪。请先生成并审看当前分镜的初剪，再制作正式版。"
                    )
                pending[index - 1] = _variant(shot)
                needed.update((m["path"], m) for m in models)
            guide = draft
            if spec.delivery == "h3_1080" and _variant(shot) == "fl2va" and media:
                # The official first/last frame mode excludes reference audio.
                # The local edit still honors the approved soundtrack.
                guide = None
            takes.append(_Take(shot, media, [files[m] for m in motion], models, base, output, draft, size, guide))

        with tempfile.TemporaryDirectory(dir=cache) as temp:
            work = Path(temp)
            # Each H3 checkpoint can exceed 40 GB. Only the sampling order changes.
            # Both ends of every continuation require cast references. They share
            # the stable Ref2VA batch, so every pending predecessor renders first.
            # A remix only links preflighted takes. If a cache entry vanishes
            # between preflight and linking, never enter the generation path.
            # During repackage, never enter GPU sampling; only re-encode uncached static title cards.
            order = (
                [i for i, t in enumerate(takes) if t.shot.kind == "card" and not _has_clip(t.output)]
                if repackage
                else _render_order(count, pending)
            )
            grouped = order != list(range(count))
            for position, idx in enumerate(order):
                task.check()
                take = takes[idx]
                shot, media, models, size = take.shot, take.media, take.models, take.size
                clip = take.output if _has_clip(take.output) else take.base
                number = f"进度 {position+1}/{count} · 第 {idx+1} 镜" if grouped else f"第 {idx+1}/{count} 镜"
                label = f"{number} · 第 {shot.take} 条"
                span = 0.6 if spec.delivery else 0.8
                begin, end = 0.14 + span * position / count, 0.14 + span * (position + 1) / count
                if _has_clip(clip):
                    task.update(message=f"{label} · 沿用已拍素材")
                    task.note(f"{label} · 沿用已拍素材")
                    clip.touch()
                else:
                    if shot.kind == "card":
                        src = files[media[0]]
                    else:
                        if idx not in pending:
                            raise ValueError(f"第 {idx+1} 镜的缓存已失效，请重新检查初剪后再提交。")
                        if not prepared:
                            self.ensure_ready(task, req.hf_token, (0.01, 0.14), models=list(needed.values()))
                            prepared = True
                        task.update(progress=begin, message=f"{label} · 准备参考画面", monotonic_progress=True)
                        for mid in media:
                            if mid not in uploaded:
                                task.check()
                                uploaded[mid] = self.comfy._upload_input_file(files[mid].name, files[mid])
                        detail = f" · 参考尺寸 {size}" if _variant(shot) == "ref2va" else ""
                        task.note(f"{label} · H3 {_variant(shot).upper()} · {len(media) + int(shot.continue_previous)} 张图"
                                  f" · {_steps(spec.quality, shot)} 步{detail}")
                        images = [uploaded[m] for m in media]
                        guide = video = opening = ""
                        try:
                            if shot.continue_previous:
                                task.update(message=f"{label} · 接续上镜实拍尾帧")
                                opening = self.comfy._stage_input_file(
                                    f"drama-{uuid.uuid4().hex}.png", _closing_frame(task, ffmpeg, takes[idx - 1], work),
                                )
                                images.insert(0, opening)
                            if take.motion:
                                task.update(message=f"{label} · 准备运动参考")
                                video = self.comfy._stage_input_file(
                                    f"drama-{uuid.uuid4().hex}.mp4",
                                    _motion_video(task, ffmpeg, take.motion, _frames(shot), work),
                                )
                                task.note(f"{label} · 运动参考 {_frames(shot)} 帧 · 24 fps · 静音")
                            if take.guide:
                                task.update(message=f"{label} · 准备初剪原声")
                                guide = self.comfy._stage_input_file(
                                    f"drama-{uuid.uuid4().hex}.wav",
                                    _guide_audio(task, ffmpeg, take.guide, shot, work, spec.delivery),
                                )
                            graph = colabone_h3_graph(spec, shot, models, images,
                                                       audio_guide=guide, ref_image_size=size, motion_video=video)
                            outputs = self.comfy._execute_single_prompt(
                                task, wf, graph, segment_label=label, save_to_store=False, output_dir=work,
                                output_node_id=COLABONE_H3_VIDEO_NODE,
                                progress_range=(begin, end - 0.02 / count), progress_mapper=colabone_h3_progress,
                            )
                        finally:
                            for staged in (video, guide, opening):
                                if staged:
                                    (self.comfy.io_in_dir / staged).unlink(missing_ok=True)
                        src = next((Path(o["path"]) for o in outputs if str(o["path"]).lower().endswith(".mp4")), None)
                        if not src:
                            raise RuntimeError(f"{label} 未返回视频")
                    task.check()
                    if spec.delivery == "h3_1080" and shot.kind != "card":
                        src.replace(clip)
                    else:
                        task.update(message=f"{label} · 剪辑本镜")
                        edited = work / "take.mp4"
                        _edit_clip(task, ffmpeg, src, edited, spec if shot.kind == "card" else native_spec,
                                   shot, take.draft)
                        edited.replace(clip)
                        if shot.kind != "card":
                            src.unlink(missing_ok=True)
                task.update(progress=end, monotonic_progress=True)

            task.check()
            if spec.delivery and not repackage:
                self._deliver(task, req, spec, ffmpeg, work, files, takes)
            for index, take in enumerate(takes, 1):
                if repackage and not _has_clip(take.output):
                    raise ValueError(f"第 {index} 镜缓存已失效，已停止后期封装，未重拍。")
                if not (work / take.output.name).exists():
                    (work / take.output.name).hardlink_to(take.output)
            task.check()

            # Stage A (pre-BGM): word-level forced alignment on clean per-shot clips.
            subtitle_cues: list[ColabOneDramaSubtitleCue] = []
            alignment_source = "none"
            if subtitles_enabled and spec.subtitles is not None:
                if spec.subtitles.cues:
                    subtitle_cues = colabone_drama_subtitle_cues(spec.subtitles.cues)
                    alignment_source = "manual"
                elif any(s.kind != "card" and s.dialogues for s in spec.shots):
                    free = getattr(self.comfy, "free_memory", None)
                    if callable(free) and self.comfy.is_running():
                        free(unload_models=True, release_tts_warm=False)
                    task.update(progress=0.94, message="正在使用 Qwen3-ForcedAligner 对齐对白字幕", monotonic_progress=True)
                    align_cache = cache.parent / "short-drama-subtitles"
                    models_dir = Path(getattr(self.comfy, "models_dir", Path(self.comfy.runtime.root) / "comfyui-models"))
                    subtitle_cues, alignment_source = colabone_drama_align_shots(
                        task,
                        ffmpeg,
                        spec,
                        [take.output for take in takes],
                        cache_dir=align_cache,
                        models_dir=models_dir,
                        work=work,
                        hf_token=req.hf_token,
                    )
                    if not align_cache.is_symlink():
                        _trim_cache(align_cache, 128 * 1024**2, suffix=".json")
            task.check()

            task.update(progress=0.95, message="正在合成短剧与现场声音", monotonic_progress=True)
            task.note("正在合成短剧与现场声音")
            # Only internally generated hex basenames enter the concat file.
            manifest = work / "timeline.txt"
            manifest.write_text("".join(
                f"file '{take.output.name}'\nduration {take.shot.duration_seconds}\n"
                for take in takes
            ), encoding="utf-8")
            result = work / "episode.mp4"
            # AAC priming starts before zero. Rebasing to its first packet shifts
            # every video cut by ~21 ms, so seeking to a shot shows the previous
            # take's last frame. Retain the zero-based video clock and trim padding.
            duration = sum(shot.duration_seconds for shot in spec.shots)
            # sr1080 shots come from ComfyUI SaveVideo (PyAV libx264 default preset) whereas
            # title/credit cards come from FFmpeg _edit_clip (-preset fast), producing different
            # H.264 SPS/PPS. Re-encode on mixed sr1080+card concat so clean_master avcC stays valid.
            has_mixed_sr_cards = spec.delivery == "sr1080" and any(shot.kind == "card" for shot in spec.shots)
            video_args = (
                ["-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "fast", "-crf", "16"]
                if has_mixed_sr_cards
                else ["-c:v", "copy"]
            )
            _run_ffmpeg_command([
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-copyts", "-f", "concat", "-safe", "1", "-i", str(manifest), "-t", str(duration),
                *video_args, "-af", "aresample=48000:async=1:first_pts=0:min_hard_comp=0.001,apad",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(result),
            ], task, work / "edit.log")
            task.check()
            if scoring:
                task.update(progress=0.96, message="AI 导演正在为全片配乐", monotonic_progress=True)
                music_cache = cache.parent / "short-drama-music"
                try:
                    score = colabone_drama_score(task, self.comfy, ffmpeg, spec, music_cache, work,
                                                 hf_token=req.hf_token)
                    task.check()
                    task.update(progress=0.98, message="正在混音 · 对白自动压低配乐", monotonic_progress=True)
                    master = work / "scored.mp4"
                    colabone_drama_mix(task, ffmpeg, result, score, master, spec, work)
                    task.check()
                    result = master
                except Exception:
                    task.check()
                    task.note("自动配乐未完成。当前实例已保留分镜缓存，可重试配乐或选择仅原声。", "warning")
                    raise
                finally:
                    if not music_cache.is_symlink():
                        _trim_cache(music_cache, 512 * 1024**2, suffix=".wav")
            task.check()

            quality = "1080P" if spec.delivery else ("480P" if spec.quality == "draft" else "768P")
            title = "".join(ch for ch in spec.title if ch.isalnum() or ch in " _-")[:48] or "短剧"
            audio_tag = "_配乐版" if scoring else ("_原声版" if remix or count > 1 else "")
            base_run_config: dict[str, Any] = {
                "pipeline": "short_drama",
                "project_id": spec.project_id,
                "quality": spec.quality,
                "aspect_ratio": spec.aspect_ratio,
                "shots": count,
            }
            params_meta: dict[str, Any] = {}
            if spec.score or count > 1:
                score_mode = "auto" if scoring else "off"
                base_run_config["score_mode"] = score_mode
                base_run_config["reuse_draft_audio"] = spec.reuse_draft_audio
                base_run_config["remix_only"] = remix
                params_meta["score_mode"] = score_mode
                params_meta["reuse_draft_audio"] = spec.reuse_draft_audio
            if spec.delivery:
                base_run_config["delivery"] = spec.delivery
                base_run_config["resolution"] = quality
                params_meta["delivery"] = spec.delivery
                params_meta["resolution"] = quality

            records: list[dict] = []
            if subtitles_enabled and spec.subtitles is not None:
                sub_cfg = spec.subtitles
                sub_style = sub_cfg.style
                will_burn = bool(
                    subtitle_cues
                    and (
                        (spec.quality == "draft" and sub_cfg.burn_in_draft)
                        or (spec.quality == "final" and sub_cfg.burn_in_final)
                    )
                )
                base_run_config["subtitle_mode"] = "auto"
                base_run_config["subtitle_preset"] = sub_style.preset
                params_meta["subtitle_mode"] = "auto"
                params_meta["subtitle_preset"] = sub_style.preset
                params_meta["subtitle_alignment"] = alignment_source
                params_meta["repackage_only"] = bool(sub_cfg.repackage_only)

                out_w, out_h = _delivery_dimensions(spec)
                srt_path = work / "subtitles.srt"
                ass_path = work / "subtitles.ass"
                fonts_dir: Path | None = None
                if will_burn:
                    task.update(progress=0.99, message="正在烧录短剧硬字幕", monotonic_progress=True)
                    fonts_cache = cache.parent / "short-drama-fonts"
                    font_family, fonts_dir = colabone_stage_subtitle_font(
                        task, sub_style, fonts_cache, work, custom_font_path=custom_font_path
                    )
                elif sub_style.font_id == "custom" and custom_font_path is not None:
                    extracted = colabone_extract_font_family_name(custom_font_path.read_bytes())
                    font_family = sanitize_colabone_font_family(extracted or sub_style.custom_font_name)
                else:
                    font_family = COLABONE_SUBTITLE_FONTS.get(
                        sub_style.font_id, COLABONE_SUBTITLE_FONTS["noto_sans_cjk"]
                    )["family"]

                srt_text = colabone_build_drama_srt(subtitle_cues)
                ass_text = colabone_build_drama_ass(
                    subtitle_cues,
                    sub_style,
                    width=out_w,
                    height=out_h,
                    font_family=font_family,
                    alignment_source=alignment_source,
                    project_id=spec.project_id,
                )
                if srt_text:
                    srt_path.write_text(srt_text, encoding="utf-8")
                ass_path.write_text(ass_text, encoding="utf-8")

                burned_mp4: Path | None = None
                if will_burn and fonts_dir is not None:
                    burned_mp4 = work / "subtitled.mp4"
                    colabone_burn_drama_subtitles(
                        task,
                        ffmpeg,
                        result,
                        ass_path,
                        fonts_dir,
                        burned_mp4,
                        crf=19 if spec.quality == "draft" else 16,
                    )
                    task.check()

                elapsed_total = time.monotonic() - start
                if burned_mp4 is not None and burned_mp4.is_file():
                    sub_rc = {
                        **base_run_config,
                        "artifact_role": "subtitled_master",
                        "params": {**params_meta, "artifact_role": "subtitled_master", "subtitle_burned_in": True},
                    }
                    records.append(
                        self.comfy.store.save_output_file(
                            src_path=burned_mp4, workflow_id=wf["id"], workflow_name=wf["name"],
                            filename=f"{title}_{quality}{audio_tag}_字幕版.mp4",
                            elapsed=elapsed_total, task_id=task.id, run_config=sub_rc,
                        )
                    )
                    if sub_cfg.export_clean_master:
                        clean_rc = {
                            **base_run_config,
                            "artifact_role": "clean_master",
                            "params": {**params_meta, "artifact_role": "clean_master", "subtitle_burned_in": False},
                        }
                        records.append(
                            self.comfy.store.save_output_file(
                                src_path=result, workflow_id=wf["id"], workflow_name=wf["name"],
                                filename=f"{title}_{quality}{audio_tag}_净版.mp4",
                                elapsed=elapsed_total, task_id=task.id, run_config=clean_rc,
                            )
                        )
                else:
                    clean_rc = {
                        **base_run_config,
                        "artifact_role": "clean_master",
                        "params": {**params_meta, "artifact_role": "clean_master", "subtitle_burned_in": False},
                    }
                    records.append(
                        self.comfy.store.save_output_file(
                            src_path=result, workflow_id=wf["id"], workflow_name=wf["name"],
                            filename=f"{title}_{quality}{audio_tag}.mp4",
                            elapsed=elapsed_total, task_id=task.id, run_config=clean_rc,
                        )
                    )

                if subtitle_cues and srt_path.is_file():
                    srt_rc = {
                        **base_run_config,
                        "artifact_role": "subtitle_srt",
                        "params": {**params_meta, "artifact_role": "subtitle_srt"},
                    }
                    records.append(
                        self.comfy.store.save_output_file(
                            src_path=srt_path, workflow_id=wf["id"], workflow_name=wf["name"],
                            filename=f"{title}_{quality}{audio_tag}.srt",
                            elapsed=elapsed_total, task_id=task.id, run_config=srt_rc,
                        )
                    )
                if subtitle_cues and ass_path.is_file():
                    ass_rc = {
                        **base_run_config,
                        "artifact_role": "subtitle_ass",
                        "params": {**params_meta, "artifact_role": "subtitle_ass"},
                    }
                    records.append(
                        self.comfy.store.save_output_file(
                            src_path=ass_path, workflow_id=wf["id"], workflow_name=wf["name"],
                            filename=f"{title}_{quality}{audio_tag}.ass",
                            elapsed=elapsed_total, task_id=task.id, run_config=ass_rc,
                        )
                    )
            else:
                # Even without subtitle cues the file needs explicit provenance.
                # A filename alone cannot prove that a frame is safe to reuse.
                base_run_config["artifact_role"] = "clean_master"
                base_run_config["params"] = {
                    **params_meta, "artifact_role": "clean_master", "subtitle_burned_in": False,
                }
                records.append(
                    self.comfy.store.save_output_file(
                        src_path=result, workflow_id=wf["id"], workflow_name=wf["name"],
                        filename=f"{title}_{quality}{audio_tag}.mp4", elapsed=time.monotonic() - start, task_id=task.id,
                        run_config=base_run_config,
                    )
                )

            with task.lock:
                task.outputs.extend(records)
            _trim_cache(cache)
            message = f"{quality} 短剧制作完成 · 共 {count} 镜"
            if scoring:
                message += " · 已配乐与混音"
            elif count > 1:
                message += " · 仅原声"
            if subtitles_enabled and subtitle_cues:
                message += " · 已烧录字幕并附带净版与字幕轨" if any(
                    (r.get("run_config") or {}).get("artifact_role") == "subtitled_master" for r in records
                ) else " · 已生成字幕轨"
            task.update(message=message)
            task.note(message)
            return records
