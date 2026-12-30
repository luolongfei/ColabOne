"""Offline unit tests for 2D Anime / Manga Drama (漫剧) remote engine, ComfyUI v0.47.0 hybrid offload, SFX, and post-production."""

from __future__ import annotations

import json
import re
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from common.comfyui import (
    ColabOneAnimeEpisodeSpec,
    WorkflowRunRequest,
    colabone_anime_storyboard_input_ids,
    ComfyCatalog,
    validate_comfy_api_workflow,
)
from server.anime_drama import (
    COLABONE_ANIME_MODEL_FILES,
    ColabOneAnimeDramaRunner,
    anime_final_dimensions,
    anime_render_dimensions,
    build_acestep_15_bgm_graph,
    build_anime_keyframe_edit_graph,
    build_anime_keyframe_graph,
    build_anime_style_prompt,
    build_anime_upscale_2x_graph,
    build_anisora_v32_or_wan22_i2v_graph,
    build_colabone_25d_parallax_ffmpeg_cmd,
    build_colabone_anime_mix_cmd,
    build_colabone_bilingual_ass,
    build_colabone_rgba_cutout_from_matte,
    build_infinitetalk_multi_graph,
    build_ltx23_ia2v_graph,
    build_wan22_s2v_graph,
    compute_colabone_anime_stage_hash,
    resolve_colabone_anime_runtime_profile,
    resolve_colabone_anime_shot_engine,
)
from server.anime_sfx_engines import (
    COLABONE_ANIME_SFX_ENGINES,
    COLABONE_MMAUDIO_HF_REPO,
    COLABONE_PROCEDURAL_ANIME_SFX_TAGS,
    HUNYUAN_FOLEY_WORKER_BODY,
    MMAUDIO_V2_WORKER_BODY,
    normalize_anime_sfx_tags,
    resolve_colabone_sfx_engine,
    synthesize_colabone_anime_sfx_tag,
)
from server.comfyui import colabone_comfy_hybrid_launch_args


def test_storyboard_input_ids_cover_all_media_and_overflow_slots():
    identities = [f"{index:032x}" for index in range(1, 10)]
    refs = [f"input_id:{identity}" for identity in identities]
    episode = {
        "scenes": [{"scene_id": "scene_1", "location_image": refs[0], "bgm_audio": refs[1]}],
        "shots": [{
            "shot_id": "shot_1", "start_keyframe": "input:pipeline.anime_media_0",
            "end_keyframe": refs[3], "scene_image": refs[4], "cast_images": [refs[5]],
            "custom_sfx_audio": refs[6],
            "dialogues": [{"voice_ref_audio": refs[7], "emotion_ref_audio": refs[8]}],
        }],
    }
    request = WorkflowRunRequest(
        workflow_id="anime-drama-2d",
        inputs={"pipeline.anime_media_0": identities[2]},
        overrides={"pipeline.work_mode": "storyboard", "pipeline.episode_json": json.dumps(episode)},
    )
    assert colabone_anime_storyboard_input_ids(request) == set(identities)


@pytest.mark.parametrize("reference", ["input:anime_media_0", "input:pipeline.anime_media_0", "input_id:bad", "project_asset:old.png"])
def test_storyboard_rejects_missing_or_unuploaded_media(reference):
    request = WorkflowRunRequest(
        workflow_id="anime-drama-2d",
        overrides={"pipeline.work_mode": "storyboard", "pipeline.episode_json": json.dumps({
            "shots": [{"shot_id": "shot_1", "start_keyframe": reference}],
        })},
    )
    with pytest.raises(ValueError, match="分镜素材"):
        colabone_anime_storyboard_input_ids(request)


def test_storyboard_requires_episode_and_missing_refs_never_fall_back(tmp_path):
    request = WorkflowRunRequest(workflow_id="anime-drama-2d", overrides={"pipeline.work_mode": "storyboard"})
    with pytest.raises(ValueError, match="整集分镜为空"):
        colabone_anime_storyboard_input_ids(request)
    runner = ColabOneAnimeDramaRunner.__new__(ColabOneAnimeDramaRunner)
    store = MagicMock()
    store.input_file.side_effect = KeyError("missing")
    runner.comfy = SimpleNamespace(store=store)
    for reference in ("input:pipeline.anime_media_0", f"input_id:{'a' * 32}"):
        with pytest.raises(ValueError, match="已失效"):
            runner._resolve_media_ref(reference, {}, tmp_path, "frame.png")


def test_comfy_catalog_and_anime_template_valid():
    cat_path = Path(__file__).resolve().parents[1] / "catalog" / "comfyui.json"
    data = json.loads(cat_path.read_text(encoding="utf-8"))
    catalog = ComfyCatalog.model_validate(data)
    assert catalog.tag == "v0.50.0"
    assert catalog.commit == "908b255d84823bcd8449ce149bdd1ef3706a6490"

    tmpl = next((t for t in catalog.templates if t.id == "anime-drama-2d"), None)
    assert tmpl is not None
    assert tmpl.pipeline is not None
    assert tmpl.pipeline.kind == "anime_drama"
    assert tmpl.pipeline.video_backend == "anime_wan_hybrid"
    assert tmpl.pipeline.upscale_mode == "anime_2x_sharp"

    # All 8 TTS engines should include the 12 new bilingual CN/JP anime voice presets.
    anime_ids = {
        "anime_zh_shonen",
        "anime_zh_genki",
        "anime_zh_cool_sis",
        "anime_zh_villain",
        "anime_zh_wuxia",
        "anime_zh_narrator",
        "anime_ja_shonen",
        "anime_ja_heroine",
        "anime_ja_oneesan",
        "anime_ja_rival",
        "anime_ja_healing",
        "anime_ja_narrator",
    }
    assert len(catalog.tts_engines) >= 8
    for eng in catalog.tts_engines:
        preset_ids = {p.id for p in eng.voice_presets}
        assert anime_ids.issubset(preset_ids), f"engine {eng.id} missing anime presets"


def test_all_anime_model_files_have_valid_sha256_and_sizes():
    hex64 = re.compile(r"^[0-9a-f]{64}$")
    hex40 = re.compile(r"^[0-9a-f]{40}$")
    assert len(COLABONE_ANIME_MODEL_FILES) >= 18
    for key, spec in COLABONE_ANIME_MODEL_FILES.items():
        assert hex40.fullmatch(spec["revision"]), f"{key} invalid revision"
        assert hex64.fullmatch(spec["sha256"]), f"{key} invalid sha256"
        assert int(spec["size"]) > 1_000_000, f"{key} invalid size"
        assert spec["target_dir"] in {
            "diffusion_models",
            "text_encoders",
            "vae",
            "loras",
            "audio_encoders",
            "upscale_models",
            "checkpoints",
            "wav2vec2",
            "clip_vision",
        }


def test_comfy_hybrid_launch_args_vram_tiers():
    # 96G / 80G flagship GPU: full GPU-resident, zero async RAM offload.
    assert colabone_comfy_hybrid_launch_args(98304, 131072) == ["--disable-mmap"]
    assert colabone_comfy_hybrid_launch_args(81920, 85000) == ["--disable-mmap"]

    # 40G A100 with >= 48G Host RAM: async offload + 2.0 GB headroom.
    args_40 = colabone_comfy_hybrid_launch_args(40960, 85000)
    assert "--async-offload" in args_40
    assert "--vram-headroom" in args_40
    assert "2.0" in args_40

    # 24G L4 with >= 48G Host RAM: async offload + 2.5 GB headroom.
    args_24 = colabone_comfy_hybrid_launch_args(24576, 54000)
    assert "--async-offload" in args_24
    assert "2.5" in args_24

    # 24G L4 with small Host RAM (< 24G): avoid aggressive async offload.
    args_24_low_ram = colabone_comfy_hybrid_launch_args(24576, 16000)
    assert args_24_low_ram == []

    # Unknown / CPU fallback.
    assert colabone_comfy_hybrid_launch_args(0, 0) == []


def test_runtime_profile_hybrid_vram_ram_offload():
    p96 = resolve_colabone_anime_runtime_profile(98304, 131072, "auto")
    assert p96["precision_tier"] == "bf16"
    assert p96["hybrid_ram_offload"] is False
    assert p96["wan_blocks_to_swap"] == 0
    assert p96["clip_device"] == "default"

    p40_auto = resolve_colabone_anime_runtime_profile(40960, 85000, "auto")
    assert p40_auto["precision_tier"] == "fp8"
    assert p40_auto["hybrid_ram_offload"] is True
    assert p40_auto["wan_blocks_to_swap"] == 10

    p24_bf16 = resolve_colabone_anime_runtime_profile(24576, 54000, "bf16_hybrid")
    assert p24_bf16["precision_tier"] == "bf16"
    assert p24_bf16["hybrid_ram_offload"] is True
    assert p24_bf16["clip_device"] == "cpu"
    assert p24_bf16["wan_blocks_to_swap"] == 24
    assert p24_bf16["vae_tiled"] is True

    # Insufficient RAM refuses forced bf16_hybrid on 24G.
    p24_low = resolve_colabone_anime_runtime_profile(24576, 24000, "bf16_hybrid")
    assert p24_low["precision_tier"] == "fp8"


def test_shot_engine_routing():
    assert resolve_colabone_anime_shot_engine("talking_single", "wan_hybrid", dialogue_count=1) == "wan22_s2v"
    assert resolve_colabone_anime_shot_engine("talking_single", "wan_hybrid", dialogue_count=0) == "anisora_v32"
    assert resolve_colabone_anime_shot_engine("talking_dual", "wan_hybrid", dialogue_count=2) == "infinitetalk_multi"
    assert resolve_colabone_anime_shot_engine("action_i2v", "wan_hybrid") == "anisora_v32"
    assert resolve_colabone_anime_shot_engine("action_flf2v", "wan_hybrid") == "wan22_flf2v"
    assert resolve_colabone_anime_shot_engine("parallax_25d", "wan_hybrid") == "parallax_25d"
    assert resolve_colabone_anime_shot_engine("action_i2v", "ltx23") == "ltx23"
    assert resolve_colabone_anime_shot_engine("talking_dual", "ltx23", dialogue_count=2) == "infinitetalk_multi"
    assert resolve_colabone_anime_shot_engine("action_i2v", "wan_hybrid", shot_override="ltx23") == "ltx23"


def test_all_comfy_v0470_anime_graph_builders_validate():
    prof_bf16 = resolve_colabone_anime_runtime_profile(98304, 131072, "auto")
    prof_24g = resolve_colabone_anime_runtime_profile(24576, 54000, "bf16_hybrid")

    g_kf_qwen = build_anime_keyframe_graph(
        prompt_text="silver hair anime heroine holding glowing katana",
        anime_style="jp_cel",
        aspect_ratio="16:9",
        engine="qwen21",
        reference_images=["cast1.png", "scene1.png"],
        precision_tier="bf16",
    )
    validate_comfy_api_workflow(g_kf_qwen)
    assert any(n["class_type"] == "TextEncodeQwenImage21" for n in g_kf_qwen.values())

    g_kf_mm = build_anime_keyframe_graph(
        prompt_text="cinematic donghua hero standing on snowy rooftop",
        anime_style="cn_cinematic",
        aspect_ratio="9:16",
        engine="minimax_h3",
        reference_images=["cast1.png"],
        precision_tier="fp8",
    )
    validate_comfy_api_workflow(g_kf_mm)

    g_edit = build_anime_keyframe_edit_graph(
        source_image="shot1.png",
        edit_instruction="change expression to shocked gasp with anime sweat drop",
        anime_style="jp_cel",
        aspect_ratio="16:9",
        extra_refs=["cast1.png"],
    )
    validate_comfy_api_workflow(g_edit)

    g_anisora = build_anisora_v32_or_wan22_i2v_graph(
        start_image="shot1.png",
        prompt_text="wind blows silver hair dramatically",
        anime_style="jp_cel",
        aspect_ratio="16:9",
        use_anisora=True,
        runtime_profile=prof_24g,
    )
    validate_comfy_api_workflow(g_anisora)
    assert any(n["class_type"] == "WanImageToVideo" for n in g_anisora.values())
    assert any(n["class_type"] == "VAEDecodeTiled" for n in g_anisora.values())

    g_flf = build_anisora_v32_or_wan22_i2v_graph(
        start_image="shot1_start.png",
        end_image="shot1_end.png",
        prompt_text="sword slash transition",
        anime_style="cn_cinematic",
        aspect_ratio="16:9",
        use_anisora=False,
        runtime_profile=prof_bf16,
    )
    validate_comfy_api_workflow(g_flf)
    assert any(n["class_type"] == "WanFirstLastFrameToVideo" for n in g_flf.values())
    assert any(n["class_type"] == "LoraLoaderModelOnly" for n in g_flf.values())

    g_s2v = build_wan22_s2v_graph(
        ref_image="shot2.png",
        audio_file="dlg.wav",
        prompt_text="heroine speaks passionately",
        anime_style="jp_cel",
        aspect_ratio="16:9",
        runtime_profile=prof_24g,
    )
    validate_comfy_api_workflow(g_s2v)
    assert any(n["class_type"] == "WanSoundImageToVideo" for n in g_s2v.values())

    g_multi = build_infinitetalk_multi_graph(
        ref_image="shot3.png",
        audio_file_1="spk0.wav",
        audio_file_2="spk1.wav",
        mask_1_image="m1.png",
        mask_2_image="m2.png",
        prompt_text="two rivals argue in rain",
        anime_style="jp_cel",
        aspect_ratio="16:9",
        runtime_profile=prof_24g,
    )
    validate_comfy_api_workflow(g_multi)
    assert any(n["class_type"] == "MultiTalkModelLoader" for n in g_multi.values())
    assert any(n["class_type"] == "WanVideoBlockSwap" for n in g_multi.values())

    g_ltx = build_ltx23_ia2v_graph(
        start_image="shot4.png",
        prompt_text="rooftop battle charge",
        anime_style="cn_cinematic",
        aspect_ratio="16:9",
        audio_file="dlg.wav",
        runtime_profile=prof_bf16,
    )
    validate_comfy_api_workflow(g_ltx)
    assert any(n["class_type"] == "LTXVConcatAVLatent" for n in g_ltx.values())

    g_bgm = build_acestep_15_bgm_graph(
        tags_prompt="epic orchestral anime battle theme",
        duration_seconds=32.0,
        bpm=136,
    )
    validate_comfy_api_workflow(g_bgm)
    assert any(n["class_type"] == "TextEncodeAceStepAudio1.5" for n in g_bgm.values())

    g_up = build_anime_upscale_2x_graph(video_path_input="/tmp/shot.mp4", fps=24)
    validate_comfy_api_workflow(g_up)
    assert any(n["class_type"] == "ImageUpscaleWithModel" for n in g_up.values())


def test_procedural_anime_sfx_tags_and_engine_selection(tmp_path: Path):
    assert resolve_colabone_sfx_engine("auto", 49152) == "hunyuan_foley"
    assert resolve_colabone_sfx_engine("auto", 24576) == "mmaudio_v2"
    assert resolve_colabone_sfx_engine("off", 98304) == "off"
    assert normalize_anime_sfx_tags("whoosh, sparkle, invalid_tag, impact_heavy") == [
        "whoosh",
        "sparkle",
        "impact_heavy",
    ]
    for tag in COLABONE_PROCEDURAL_ANIME_SFX_TAGS:
        out_wav = tmp_path / f"{tag}.wav"
        res = synthesize_colabone_anime_sfx_tag(tag, out_wav, sample_rate=48000)
        assert res.is_file()
        with wave.open(str(res), "rb") as wf:
            assert wf.getnchannels() == 2
            assert wf.getframerate() == 48000
            assert wf.getnframes() >= 12000


def test_25d_parallax_bilingual_ass_and_4track_ducking_mix(tmp_path: Path):
    bg = tmp_path / "bg.png"
    fg = tmp_path / "fg.png"
    bg.write_bytes(b"fake")
    fg.write_bytes(b"fake")
    out_mp4 = tmp_path / "out.mp4"

    cmd = build_colabone_25d_parallax_ffmpeg_cmd(
        ffmpeg_bin="ffmpeg",
        bg_image=bg,
        fg_rgba_image=fg,
        out_mp4=out_mp4,
        duration_seconds=4.5,
        aspect_ratio="9:16",
        fps=24,
        camera_motion="pan_right",
    )
    filt = cmd[cmd.index("-filter_complex") + 1]
    assert "zoompan" in filt and "overlay=0:0" in filt
    assert "1080x1920" in filt

    ass_169 = build_colabone_bilingual_ass(
        [
            {
                "start": 0.2,
                "end": 2.8,
                "speaker": "林渊",
                "text_primary": "决不会让你们再前进一步！",
                "text_secondary": "これ以上、一歩も通さない！",
                "language": "zh",
            }
        ],
        aspect_ratio="16:9",
        subtitle_mode="bilingual_zh_ja",
    )
    assert "PlayResX: 1920" in ass_169
    assert "AnimePrimary" in ass_169 and "AnimeSecondary" in ass_169
    assert "决不会让你们再前进一步！" in ass_169
    assert "これ以上、一歩も通さない！" in ass_169

    ass_916 = build_colabone_bilingual_ass(
        [{"start": 0.0, "end": 1.5, "speaker": "主角", "text_primary": "出发吧", "text_secondary": ""}],
        aspect_ratio="9:16",
        subtitle_mode="zh",
    )
    assert "PlayResX: 1080" in ass_916 and "PlayResY: 1920" in ass_916
    assert ",260," in ass_916  # 9:16 safe bottom margin clears short-video UI chrome

    dlg = tmp_path / "dlg.wav"
    sfx = tmp_path / "sfx.wav"
    bgm = tmp_path / "bgm.wav"
    for p in (dlg, sfx, bgm):
        p.write_bytes(b"RIFF")
    mix_cmd = build_colabone_anime_mix_cmd(
        ffmpeg_bin="ffmpeg",
        dialogue_wav=dlg,
        sfx_wav=sfx,
        bgm_wav=bgm,
        out_master_wav=tmp_path / "master.wav",
        total_duration=12.0,
    )
    mix_fc = mix_cmd[mix_cmd.index("-filter_complex") + 1]
    assert "sidechaincompress=" in mix_fc
    assert "loudnorm=I=-14" in mix_fc


def test_anime_cache_inspect_clear_and_episode_spec(tmp_path: Path):
    models_dir = tmp_path / "comfyui-models"
    (models_dir / "diffusion_models").mkdir(parents=True)
    ltx_name = Path(COLABONE_ANIME_MODEL_FILES["ltx23_dit_fp8"]["path"]).name
    ltx_file = models_dir / "diffusion_models" / ltx_name
    ltx_file.write_bytes(b"0" * 4096)

    runtime = SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 49152})
    comfy = SimpleNamespace(runtime=runtime, models_dir=models_dir)
    runner = ColabOneAnimeDramaRunner(comfy, MagicMock())

    status = runner.inspect_model_cache()
    ltx_group = next(g for g in status["groups"] if g["group"] == "ltx23")
    assert ltx_group["cached_files"] == 1
    assert ltx_group["cached_bytes"] == 4096

    cleared = runner.clear_model_cache(["ltx23"])
    assert cleared["removed_files"] == 1
    assert cleared["freed_bytes"] == 4096
    assert not ltx_file.exists()

    # Deterministic stage hash stability check.
    h1 = compute_colabone_anime_stage_hash({"a": 1, "b": "测试"})
    h2 = compute_colabone_anime_stage_hash({"b": "测试", "a": 1})
    assert h1 == h2

    # Episode spec validation & dimension helpers.
    ep = ColabOneAnimeEpisodeSpec.model_validate({
        "project_id": "ep_test_01",
        "title": "第一话·雨夜邂逅",
        "shots": [{"shot_id": "shot_01", "visual_prompt": "anime street in neon rain"}],
    })
    assert ep.project_id == "ep_test_01"
    assert anime_render_dimensions("16:9", for_keyframe=True) == (1536, 896)
    assert anime_final_dimensions("9:16") == (1080, 1920)
    pos, neg = build_anime_style_prompt("hero leaps", "jp_cel", "push_in", is_video=True)
    assert "cel-shaded" in pos and "3D render" in neg


def test_audit_regressions_comfy_loaders_masks_loras_and_ffmpeg_mix(tmp_path: Path):
    # 1. ComfyUI v0.47.0 LTXAVTextEncoderLoader / LTXVAudioVAELoader strictly read from models/checkpoints/.
    assert COLABONE_ANIME_MODEL_FILES["ltx23_text_proj"]["target_dir"] == "checkpoints"
    assert COLABONE_ANIME_MODEL_FILES["ltx23_audio_vae"]["target_dir"] == "checkpoints"

    # 2. All 5 InfiniteTalk-Multi base models must be registered in COLABONE_ANIME_MODEL_FILES.
    for req_key in (
        "wan21_i2v_14b_fp8",
        "wav2vec2_cn_fp16",
        "wan21_umt5_fp8",
        "wan21_lightx2v_lora",
        "wan21_vae_bf16",
    ):
        assert req_key in COLABONE_ANIME_MODEL_FILES

    # 3. InfiniteTalk-Multi wires speaker masks (ImageBatch + ImageToMask -> ref_target_masks) and LightX2V LoRA.
    g_multi = build_infinitetalk_multi_graph(
        ref_image="shot.png",
        audio_file_1="spk0.wav",
        audio_file_2="spk1.wav",
        mask_1_image="m1.png",
        mask_2_image="m2.png",
        prompt_text="two anime heroes converse",
        anime_style="jp_cel",
        aspect_ratio="16:9",
    )
    assert g_multi["17"]["class_type"] == "ImageBatch"
    assert g_multi["18"]["class_type"] == "ImageToMask"
    assert g_multi["10"]["inputs"]["ref_target_masks"] == ["18", 0]
    assert g_multi["19"]["class_type"] == "WanVideoLoraSelect"
    assert g_multi["8"]["inputs"]["lora"] == ["19", 0]

    # 4. LTX-2.3 enforces 32-aligned width & height.
    for ar in ("16:9", "9:16"):
        g_ltx = build_ltx23_ia2v_graph(
            start_image="shot.png",
            prompt_text="action",
            anime_style="jp_cel",
            aspect_ratio=ar,
        )
        assert g_ltx["8"]["inputs"]["width"] % 32 == 0
        assert g_ltx["8"]["inputs"]["height"] % 32 == 0

    # 5. ACE-Step 1.5 passes all required ComfyUI v0.47.0 V3 Schema inputs.
    g_bgm = build_acestep_15_bgm_graph(tags_prompt="anime battle", duration_seconds=20.0)
    for node_id in ("2", "3"):
        for req_in in ("cfg_scale", "temperature", "top_p", "top_k", "min_p"):
            assert req_in in g_bgm[node_id]["inputs"]

    # 6. VHS_LoadVideo does not pass deprecated force_size input.
    g_up = build_anime_upscale_2x_graph(video_path_input="shot_raw.mp4", fps=24)
    assert "force_size" not in g_up["1"]["inputs"]

    # 7. FFmpeg 4-track mix must NOT leave dangling [dlg_sc] pad when BGM is absent.
    dlg = tmp_path / "dlg.wav"
    sfx = tmp_path / "sfx.wav"
    dlg.write_bytes(b"RIFF")
    sfx.write_bytes(b"RIFF")
    no_bgm_cmd = build_colabone_anime_mix_cmd(
        ffmpeg_bin="ffmpeg",
        dialogue_wav=dlg,
        sfx_wav=sfx,
        bgm_wav=None,
        out_master_wav=tmp_path / "master_nobgm.wav",
        total_duration=6.0,
    )
    fc_nobgm = no_bgm_cmd[no_bgm_cmd.index("-filter_complex") + 1]
    assert "[dlg_sc]" not in fc_nobgm
    assert "asplit=" not in fc_nobgm
    assert "[dlg_mix]" in fc_nobgm


def test_audit_regressions_rmbg_rgba_cutout_sfx_workers_and_media_ref_isolation(tmp_path: Path):
    from PIL import Image

    # 1. Bria RMBG 3.0 matte -> true RGBA cutout conversion + degenerate matte rejection.
    rgb_path = tmp_path / "orig.png"
    matte_path = tmp_path / "matte.png"
    out_rgba = tmp_path / "cutout.png"
    Image.new("RGB", (64, 64), (220, 80, 90)).save(rgb_path, format="PNG")
    matte = Image.new("L", (64, 64), 0)
    for y in range(16, 48):
        for x in range(16, 48):
            matte.putpixel((x, y), 255)
    matte.save(matte_path, format="PNG")

    res_rgba = build_colabone_rgba_cutout_from_matte(rgb_path, matte_path, out_rgba)
    assert res_rgba == out_rgba and out_rgba.is_file()
    with Image.open(out_rgba) as im:
        assert im.mode == "RGBA"
        assert im.getpixel((0, 0))[3] == 0
        assert im.getpixel((32, 32))[3] == 255

    # Empty (all-black) and full (all-white) mattes must be rejected cleanly.
    all_black = tmp_path / "black.png"
    all_white = tmp_path / "white.png"
    Image.new("L", (32, 32), 0).save(all_black, format="PNG")
    Image.new("L", (32, 32), 255).save(all_white, format="PNG")
    assert build_colabone_rgba_cutout_from_matte(rgb_path, all_black, tmp_path / "o1.png") is None
    assert build_colabone_rgba_cutout_from_matte(rgb_path, all_white, tmp_path / "o2.png") is None

    # 2. SFX worker security & upstream compatibility invariants.
    assert COLABONE_MMAUDIO_HF_REPO == "hkchengrex/MMAudio"
    mmaudio_patterns = COLABONE_ANIME_SFX_ENGINES["mmaudio_v2"]["allow_patterns"]
    assert all(p.endswith(".pth") for p in mmaudio_patterns)
    assert "hunyuanvideo-foley-{model_size}.yaml" in HUNYUAN_FOLEY_WORKER_BODY
    assert "wav_t.ndim == 3" in HUNYUAN_FOLEY_WORKER_BODY
    assert "mmaudio_large_44k_v2.pth" in MMAUDIO_V2_WORKER_BODY

    sfx_src = (Path(__file__).resolve().parents[1] / "server" / "anime_sfx_engines.py").read_text(encoding="utf-8")
    assert '"token": hf_token' not in sfx_src
    assert "os.environ.get('HF_TOKEN')" in sfx_src
    assert "os.sys.executable" not in sfx_src

    # 3. _resolve_media_ref resolves input_id:<id> + touches store, and blocks arbitrary host paths.
    inputs_dir = tmp_path / "comfyui-inputs"
    inputs_dir.mkdir(parents=True)
    uploaded = inputs_dir / "abc123.png"
    uploaded.write_bytes(b"PNGDATA")
    outside = tmp_path / "secret_outside.txt"
    outside.write_text("SECRET", encoding="utf-8")

    touched: list[str] = []
    store = SimpleNamespace(
        inputs_dir=inputs_dir,
        input_file=lambda aid: ("abc123.png", uploaded) if aid == "abc123" else (_ for _ in ()).throw(KeyError(aid)),
        touch_inputs=lambda ids: touched.extend(ids),
    )
    runtime = SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 49152})
    comfy = SimpleNamespace(runtime=runtime, models_dir=tmp_path / "models", store=store)
    runner = ColabOneAnimeDramaRunner(comfy, MagicMock())

    dest_dir = tmp_path / "anime-projects" / "ep1"
    dest_dir.mkdir(parents=True)
    assert runner._resolve_media_ref("input_id:abc123", {}, dest_dir, "f.png") == uploaded
    assert touched == ["abc123"]
    assert runner._resolve_media_ref(str(outside), {}, dest_dir, "f.png") is None


def test_pass2_audit_regressions_clip_vision_overrides_duplicate_ids_and_ja_tts_anchor(tmp_path: Path):
    from pydantic import ValidationError
    from server.tts_engines import (
        COLABONE_TTS_VOICE_PRESETS,
        COLABONE_VOICE_PRESET_ANCHOR_TEXT,
        COLABONE_VOICE_PRESET_ANCHOR_TEXT_JA,
        ColabOneRemoteTtsRunner,
    )

    # 1. InfiniteTalk-Multi includes CLIPVisionLoader + WanVideoClipVisionEncode + ImageResizeKJv2
    #    and only attaches WanVideoBlockSwap when blocks_to_swap > 0.
    assert COLABONE_ANIME_MODEL_FILES["wan21_clip_vision_h"]["target_dir"] == "clip_vision"
    prof_96g = resolve_colabone_anime_runtime_profile(98304, 131072, "auto")
    g_flagship = build_infinitetalk_multi_graph(
        ref_image="shot.png",
        audio_file_1="spk0.wav",
        audio_file_2="spk1.wav",
        mask_1_image="m1.png",
        mask_2_image="m2.png",
        prompt_text="dual anime dialogue",
        anime_style="jp_cel",
        aspect_ratio="16:9",
        runtime_profile=prof_96g,
    )
    validate_comfy_api_workflow(g_flagship)
    assert g_flagship["20"]["class_type"] == "ImageResizeKJv2"
    assert g_flagship["21"]["class_type"] == "CLIPVisionLoader"
    assert g_flagship["22"]["class_type"] == "WanVideoClipVisionEncode"
    assert g_flagship["13"]["inputs"]["clip_embeds"] == ["22", 0]
    assert g_flagship["11"]["inputs"]["quantization"] == "fp8_e4m3fn"
    assert "7" not in g_flagship
    assert "block_swap_args" not in g_flagship["8"]["inputs"]

    # 2. Per-shot overrides normalize infinitetalk & wan22_i2v cleanly.
    assert resolve_colabone_anime_shot_engine("talking_dual", "wan_hybrid", shot_override="infinitetalk", dialogue_count=2) == "infinitetalk_multi"
    assert resolve_colabone_anime_shot_engine("talking_single", "wan_hybrid", shot_override="infinitetalk", dialogue_count=1) == "infinitetalk_single"
    assert resolve_colabone_anime_shot_engine("action_i2v", "wan_hybrid", shot_override="wan22_i2v") == "wan22_flf2v"

    # 3. EpisodeSpec rejects duplicate shot_id and duplicate scene_id.
    with pytest.raises(ValidationError):
        ColabOneAnimeEpisodeSpec.model_validate({
            "project_id": "ep_dup",
            "shots": [
                {"shot_id": "shot_01", "visual_prompt": "a"},
                {"shot_id": "shot_01", "visual_prompt": "b"},
            ],
        })
    with pytest.raises(ValidationError):
        ColabOneAnimeEpisodeSpec.model_validate({
            "project_id": "ep_dup_sc",
            "scenes": [
                {"scene_id": "scene_1", "title": "A"},
                {"scene_id": "scene_1", "title": "B"},
            ],
            "shots": [{"shot_id": "shot_01", "visual_prompt": "a"}],
        })

    # 4. Japanese anime voice presets use Japanese anchor text while Chinese presets stay unchanged.
    tts_runner = ColabOneRemoteTtsRunner(tmp_path, {})
    _, _, _, ja_meta = tts_runner._preset_anchor_fingerprint(COLABONE_TTS_VOICE_PRESETS["anime_ja_heroine"])
    _, _, _, zh_meta = tts_runner._preset_anchor_fingerprint(COLABONE_TTS_VOICE_PRESETS["anime_zh_shonen"])
    assert ja_meta["anchor_text"] == COLABONE_VOICE_PRESET_ANCHOR_TEXT_JA
    assert zh_meta["anchor_text"] == COLABONE_VOICE_PRESET_ANCHOR_TEXT


def test_anime_flux2_keyframe_graph_and_portrait_aspect_ratios():
    assert anime_render_dimensions("3:4", for_keyframe=True) == (1024, 1344)
    assert anime_render_dimensions("1:1", for_keyframe=True) == (1024, 1024)
    assert anime_render_dimensions("9:16", for_keyframe=True) == (896, 1536)
    assert anime_render_dimensions("16:9", for_keyframe=True) == (1536, 896)

    g_flux2 = build_anime_keyframe_graph(
        prompt_text="silver-haired anime swordswoman standing on rooftop",
        anime_style="cn_cinematic",
        aspect_ratio="3:4",
        engine="colab_flux2",
        reference_images=["anchor_front.png"],
        precision_tier="bf16",
        seed=42,
    )
    validate_comfy_api_workflow(g_flux2)
    class_types = {node["class_type"] for node in g_flux2.values()}
    assert "EmptyFlux2LatentImage" in class_types
    assert "Flux2Scheduler" in class_types
    assert "ReferenceLatent" in class_types

    # Episode schema and catalog must both accept colab_flux2 for full episode Stage 2 rendering.
    ep_flux = ColabOneAnimeEpisodeSpec.model_validate({
        "project_id": "ep_flux2",
        "keyframe_engine": "colab_flux2",
        "shots": [{"shot_id": "shot_01", "visual_prompt": "anime swordswoman under neon rain"}],
    })
    assert ep_flux.keyframe_engine == "colab_flux2"
    import json
    catalog_data = json.loads((Path(__file__).resolve().parents[1] / "catalog" / "comfyui.json").read_text(encoding="utf-8"))
    anime_wf = next(w for w in catalog_data["templates"] if w["id"] == "anime-drama-2d")
    kf_field = next(f for f in anime_wf["fields"] if f["key"] == "pipeline.keyframe_engine")
    assert "colab_flux2" in kf_field["options"]
    assert "colab_flux2" in kf_field["option_labels"]


def test_anime_dialogue_concat_2line_and_3line_input_indices_and_aformat(tmp_path: Path):
    from server.anime_drama import build_colabone_anime_dialogue_concat_cmd

    w0, w1, w2 = tmp_path / "l0.wav", tmp_path / "l1.wav", tmp_path / "l2.wav"
    out = tmp_path / "dialogue.wav"

    # 2-line shot: inputs must be 0=w0, 1=anullsrc, 2=w1 and filtergraph must normalize both speech inputs.
    cmd2 = build_colabone_anime_dialogue_concat_cmd(
        ffmpeg_bin="ffmpeg", wav_paths=[w0, w1], out_wav=out, pause_seconds=0.25
    )
    inputs2 = [cmd2[i + 1] for i, tok in enumerate(cmd2) if tok == "-i"]
    assert inputs2 == [str(w0), "anullsrc=r=48000:cl=stereo:d=0.250", str(w1)]
    fc2 = cmd2[cmd2.index("-filter_complex") + 1]
    assert "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[l0]" in fc2
    assert "[1:a]aformat=sample_rates=48000:channel_layouts=stereo[p0]" in fc2
    assert "[2:a]aformat=sample_rates=48000:channel_layouts=stereo[l1]" in fc2
    assert "[l0][p0][l1]concat=n=3:v=0:a=1[out]" in fc2

    # 3-line shot: inputs 0=w0, 1=p0, 2=w1, 3=p1, 4=w2 in strict sequential order.
    cmd3 = build_colabone_anime_dialogue_concat_cmd(
        ffmpeg_bin="ffmpeg", wav_paths=[w0, w1, w2], out_wav=out, pause_seconds=0.25
    )
    inputs3 = [cmd3[i + 1] for i, tok in enumerate(cmd3) if tok == "-i"]
    assert inputs3 == [
        str(w0),
        "anullsrc=r=48000:cl=stereo:d=0.250",
        str(w1),
        "anullsrc=r=48000:cl=stereo:d=0.250",
        str(w2),
    ]
    fc3 = cmd3[cmd3.index("-filter_complex") + 1]
    assert "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[l0]" in fc3
    assert "[2:a]aformat=sample_rates=48000:channel_layouts=stereo[l1]" in fc3
    assert "[4:a]aformat=sample_rates=48000:channel_layouts=stereo[l2]" in fc3
    assert "[l0][p0][l1][p1][l2]concat=n=5:v=0:a=1[out]" in fc3


def test_anime_parallax_no_input_loop_preserves_alpha_and_video_concat_sync(tmp_path: Path, monkeypatch):
    from server.anime_drama import build_colabone_anime_video_concat_cmd

    bg = tmp_path / "bg.png"
    fg = tmp_path / "fg.png"
    bg.write_bytes(b"bg")
    fg.write_bytes(b"fg")
    out_mp4 = tmp_path / "parallax.mp4"

    # 2-layer RGBA branch: no -loop 1 before -i, explicit output -t, and alphaextract + alphamerge.
    cmd_2l = build_colabone_25d_parallax_ffmpeg_cmd(
        ffmpeg_bin="ffmpeg",
        bg_image=bg,
        fg_rgba_image=fg,
        out_mp4=out_mp4,
        duration_seconds=4.0,
        aspect_ratio="16:9",
        fps=24,
    )
    assert "-loop" not in cmd_2l
    assert "-t" in cmd_2l and cmd_2l[cmd_2l.index("-t") + 1] == "4.000"
    fc_2l = cmd_2l[cmd_2l.index("-filter_complex") + 1]
    assert "alphaextract" in fc_2l and "alphamerge" in fc_2l and "overlay=0:0" in fc_2l

    # 1-layer branch: also feeds single still frame without -loop 1 and sets output -t.
    cmd_1l = build_colabone_25d_parallax_ffmpeg_cmd(
        ffmpeg_bin="ffmpeg",
        bg_image=bg,
        fg_rgba_image=None,
        out_mp4=out_mp4,
        duration_seconds=3.5,
        aspect_ratio="16:9",
        fps=24,
    )
    assert "-loop" not in cmd_1l
    assert "-t" in cmd_1l and cmd_1l[cmd_1l.index("-t") + 1] == "3.500"

    # Per-shot video concat normalizes each shot to exact timeline duration via tpad + trim.
    c1, c2 = tmp_path / "s1.mp4", tmp_path / "s2.mp4"
    v_cmd = build_colabone_anime_video_concat_cmd(
        ffmpeg_bin="ffmpeg",
        shot_clips=[(c1, 3.25), (c2, 4.75)],
        out_mp4=tmp_path / "concat.mp4",
        width=1920,
        height=1080,
        target_fps=24,
        deflicker_enabled=True,
    )
    v_fc = v_cmd[v_cmd.index("-filter_complex") + 1]
    assert "tpad=stop_mode=clone:stop_duration=3.250,trim=duration=3.250" in v_fc
    assert "tpad=stop_mode=clone:stop_duration=4.750,trim=duration=4.750" in v_fc
    assert "[v0][v1]concat=n=2:v=1:a=0,deflicker=mode=pm:size=5,format=yuv420p[vout]" in v_fc

    # SFX assembly skips stale foley.wav when sfx_engine='off' and inserts alimiter on multi-layer amix.
    proj_dir = tmp_path / "proj"
    s_dir = proj_dir / "shots" / "shot_01"
    s_dir.mkdir(parents=True)
    (s_dir / "foley.wav").write_bytes(b"RIFF-STALE")

    captured_cmds: list[list[str]] = []

    def fake_run(cmd, **_kw):
        captured_cmds.append(list(cmd))
        Path(cmd[-1]).write_bytes(b"RIFF")

    monkeypatch.setattr("server.anime_drama.subprocess.run", fake_run)
    runner = ColabOneAnimeDramaRunner(
        SimpleNamespace(runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 24576}), models_dir=tmp_path),
        MagicMock(),
    )

    ep_off = ColabOneAnimeEpisodeSpec.model_validate({
        "project_id": "ep_sfx_off",
        "sfx_engine": "off",
        "shots": [{"shot_id": "shot_01", "visual_prompt": "quiet room", "anime_sfx_tags": []}],
    })
    res_off = runner._assemble_sfx_stem("ffmpeg", {}, ep_off, {"shot_01": 3.0}, proj_dir, tmp_path / "sfx_off.wav")
    assert res_off is None
    assert captured_cmds == []

    captured_cmds.clear()
    ep_multi = ColabOneAnimeEpisodeSpec.model_validate({
        "project_id": "ep_sfx_multi",
        "sfx_engine": "mmaudio_v2",
        "shots": [{"shot_id": "shot_01", "visual_prompt": "blade clash", "anime_sfx_tags": ["whoosh"]}],
    })
    runner._assemble_sfx_stem("ffmpeg", {}, ep_multi, {"shot_01": 3.0}, proj_dir, tmp_path / "sfx_multi.wav")
    merge_cmd = captured_cmds[0]
    merge_fc = merge_cmd[merge_cmd.index("-filter_complex") + 1]
    assert "amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:attack=3:release=40[m]" in merge_fc


def test_anime_ass_speaker_sanitization_hf_token_validation_and_sfx_cancel(tmp_path: Path, monkeypatch):
    import sys
    import threading
    import time
    from server.anime_sfx_engines import ColabOneAnimeSfxRunner

    # 1. ASS speaker sanitization strips commas/newlines/braces so ASS event fields never shift.
    ass = build_colabone_bilingual_ass(
        [{
            "start": 0.0,
            "end": 2.0,
            "speaker": "林渊,0,0,0,,INJECT\nDialogue: 0,0:00:00.00,0:00:05.00,AnimePrimary,evil,0,0,0,,hack{tag}",
            "text_primary": "正片台词",
            "text_secondary": "",
        }],
        aspect_ratio="16:9",
        subtitle_mode="zh",
    )
    dialogue_lines = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]
    assert len(dialogue_lines) == 1
    fields = dialogue_lines[0].split(",", 9)
    assert len(fields) == 10
    assert "," not in fields[4] and "\n" not in fields[4] and "{" not in fields[4]
    assert fields[9].endswith("正片台词")

    # 2. Anime GPU action endpoints validate hf_token via validate_colabone_hf_token.
    runner = ColabOneAnimeDramaRunner(
        SimpleNamespace(runtime=SimpleNamespace(root=tmp_path, gpu_info=lambda: {"total_mib": 24576}), models_dir=tmp_path),
        MagicMock(),
    )
    task_stub = SimpleNamespace(check=lambda: None, note=lambda *_a, **_kw: None)
    bad_token = "hf_bad\ntoken with spaces"
    with pytest.raises(ValueError):
        runner.generate_cast_views(task_stub, {"hf_token": bad_token, "prompt": "hero"})
    with pytest.raises(ValueError):
        runner.generate_shot_keyframe(task_stub, {"hf_token": bad_token, "prompt": "hero"})
    with pytest.raises(ValueError):
        runner.edit_shot_keyframe(task_stub, {"hf_token": bad_token, "source_image": "data:image/png;base64,AAAA"})

    # 3. SFX worker cancellation preempts a silent GPU subprocess promptly via selector polling.
    sfx_runner = ColabOneAnimeSfxRunner(tmp_path / "sfx_root")
    monkeypatch.setattr(sfx_runner, "ensure_engine_ready", lambda *_a, **_kw: (Path(sys.executable), tmp_path, tmp_path))
    monkeypatch.setattr(
        "server.anime_sfx_engines.MMAUDIO_V2_WORKER_BODY",
        "import time\ntime.sleep(30)\n",
    )
    cancel_ev = threading.Event()
    task_cancel = SimpleNamespace(
        cancel=cancel_ev,
        check=lambda: (_ for _ in ()).throw(RuntimeError("cancelled_by_test")) if cancel_ev.is_set() else None,
        note=lambda *_a, **_kw: None,
    )
    timer = threading.Timer(0.2, cancel_ev.set)
    timer.start()
    started = time.monotonic()
    try:
        with pytest.raises(RuntimeError, match="cancelled_by_test"):
            sfx_runner.run_foley_jobs(task_cancel, "mmaudio_v2", [{"shot_id": "s1"}])
    finally:
        timer.cancel()
    assert time.monotonic() - started < 3.0
