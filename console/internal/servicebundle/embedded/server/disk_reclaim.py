"""Unified queue-aware LRU remote workflow disk cache reclaimer.

Reclaims remote disk space on demand when a workflow or media engine preflight
detects insufficient free space, evicting idle workflow/TTS/Live-Studio model
weights in global Least-Recently-Used (LRU) order while:

1. Strictly protecting the currently executing workflow/stage's required models
   (``active_keep``).
2. Preferentially preserving models needed by workflows already waiting in the
   remote queue or sibling stages of the current workflow (Tier 2 fallback only
   if Tier 0 stale partials + Tier 1 truly idle models cannot satisfy the
   current task's space budget).
3. Never touching Public API LLM weights (``runtime.models_dir``), ComfyUI
   custom nodes, isolated Python virtualenvs, source checkouts, user-placed
   checkpoints outside ``verified.json``, uploaded inputs, or user outputs.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

_FALLBACK_DISK_RECLAIM_LOCK = threading.RLock()


def colabone_touch_path_mtime(path: Path | None) -> None:
    """Best-effort refresh mtime on a non-symlink file or directory for LRU accuracy."""
    if path is None:
        return
    try:
        p = Path(path)
        if p.is_symlink() or not p.exists():
            return
        os.utime(p, None)
    except OSError:
        pass


def _safe_dir_stats(path: Path) -> tuple[int, float]:
    """Return ``(total_bytes, latest_mtime)`` for a non-symlink directory tree."""
    if path.is_symlink() or not path.exists():
        return 0, 0.0
    try:
        latest = float(path.stat().st_mtime)
    except OSError:
        latest = 0.0
    if path.is_file():
        try:
            return int(path.stat().st_size), latest
        except OSError:
            return 0, latest
    if not path.is_dir():
        return 0, latest

    total = 0
    for root_str, dirs, files in os.walk(path, followlinks=False):
        root_p = Path(root_str)
        dirs[:] = [d for d in dirs if not (root_p / d).is_symlink()]
        for fname in files:
            fp = root_p / fname
            if fp.is_symlink():
                continue
            try:
                st = fp.stat()
                total += int(st.st_size)
                if st.st_mtime > latest:
                    latest = float(st.st_mtime)
            except OSError:
                continue
    return total, latest


def _existing_disk_usage_path(path: Path | None, fallback: Path | None = None) -> Path:
    for base in (path, fallback):
        if base is None:
            continue
        p = Path(base)
        for cand in (p, *p.parents):
            try:
                if cand.exists():
                    return cand
            except OSError:
                continue
    return Path("/")


@dataclass
class ColabOneDiskKeepSet:
    """Set of workflow/engine model assets protected from disk eviction."""

    comfy_model_paths: set[Path] = field(default_factory=set)
    tts_engines: set[str] = field(default_factory=set)
    keep_longcat: bool = False
    keep_upscale_modes: set[str] = field(default_factory=set)
    anime_sfx_engines: set[str] = field(default_factory=set)
    audio_extract_groups: set[str] = field(default_factory=set)
    keep_audio_extract_hf_cache: bool = False
    live_components: set[str] = field(default_factory=set)

    def update(self, other: ColabOneDiskKeepSet | None) -> None:
        if other is None:
            return
        self.comfy_model_paths.update(other.comfy_model_paths)
        self.tts_engines.update(other.tts_engines)
        if other.keep_longcat:
            self.keep_longcat = True
        self.keep_upscale_modes.update(other.keep_upscale_modes)
        self.anime_sfx_engines.update(other.anime_sfx_engines)
        self.audio_extract_groups.update(other.audio_extract_groups)
        if other.keep_audio_extract_hf_cache:
            self.keep_audio_extract_hf_cache = True
        self.live_components.update(other.live_components)


@dataclass
class ColabOneDiskEvictionCandidate:
    """Single evictable cached model unit across any workflow cache pool."""

    pool: str
    key: str
    label: str
    tier: int
    last_used_at: float
    estimated_bytes: int
    evict_fn: Callable[[], bool]


def _add_comfy_models_to_keep(
    packs: Any,
    models: Iterable[Any],
    dest: set[Path],
) -> None:
    if packs is None or not models:
        return
    target_fn = getattr(packs, "model_target_path", None)
    if not callable(target_fn):
        return
    for item in models:
        if not isinstance(item, dict):
            continue
        try:
            dest.add(Path(target_fn(item)))
        except Exception:
            continue


def _detect_gpu_total_mib(runtime: Any) -> int | None:
    gpu_fn = getattr(runtime, "gpu_info", None)
    if not callable(gpu_fn):
        return None
    try:
        info = gpu_fn() or {}
        total = info.get("total_mib")
        if isinstance(total, (int, float)) and total > 0:
            return int(total)
    except Exception:
        pass
    return None


def colabone_infer_workflow_keep_set(
    comfy_mgr: Any,
    wf: dict[str, Any] | None,
    req: Any = None,
    *,
    overrides: dict[str, Any] | None = None,
    gpu_total_mib: int | None = None,
) -> ColabOneDiskKeepSet:
    """Infer all model weights required by a workflow template + request overrides.

    Used to protect both active and pending queued workflows from premature cache
    eviction while maintaining strict LRU semantics.
    """
    keep = ColabOneDiskKeepSet()
    if not isinstance(wf, dict):
        return keep

    packs = getattr(comfy_mgr, "packs", None)
    runtime = getattr(comfy_mgr, "runtime", None)
    if gpu_total_mib is None and runtime is not None:
        gpu_total_mib = _detect_gpu_total_mib(runtime)

    ov: dict[str, Any] = {}
    if isinstance(overrides, dict):
        ov = dict(overrides)
    elif req is not None:
        raw_ov = getattr(req, "overrides", None)
        if isinstance(raw_ov, dict):
            ov = dict(raw_ov)

    inputs_map = getattr(req, "inputs", None) if req is not None else None
    if not isinstance(inputs_map, dict):
        inputs_map = {}

    pipeline = wf.get("pipeline")
    if hasattr(pipeline, "model_dump"):
        pipeline = pipeline.model_dump()
    pipeline_dict = pipeline if isinstance(pipeline, dict) else {}
    kind = str(pipeline_dict.get("kind") or "").strip().lower()

    if kind == "fashion_tryon":
        try:
            from server.fashion_hand_guard import (
                resolve_colabone_hand_guard_mode,
                resolve_colabone_hand_refiner_engine,
            )
            from server.fashion_tryon import (
                resolve_colabone_fashion_models,
                resolve_colabone_fashion_precision,
                resolve_colabone_fashion_tryon_engine,
            )

            precision = resolve_colabone_fashion_precision(
                str(ov.get("pipeline.precision_mode") or "auto"),
                gpu_total_mib=gpu_total_mib,
            )
            garment_cleanup = str(
                ov.get("pipeline.garment_cleanup") or "rmbg3"
            ).strip().lower()
            tryon_engine = resolve_colabone_fashion_tryon_engine(
                ov.get("pipeline.tryon_engine")
            )
            hand_guard_mode = resolve_colabone_hand_guard_mode(
                ov.get("pipeline.hand_proportion_guard")
            )
            hand_refiner_raw = ov.get("pipeline.hand_refiner_engine")
            if hand_guard_mode == "off":
                effective_hand_refiner = ""
            elif hand_refiner_raw is None or not str(hand_refiner_raw).strip():
                effective_hand_refiner = "colab_qwen_edit"
            else:
                effective_hand_refiner = resolve_colabone_hand_refiner_engine(
                    hand_refiner_raw
                )
            req_models, _ = resolve_colabone_fashion_models(
                precision,
                garment_cleanup=garment_cleanup,
                tryon_engine=tryon_engine,
                hand_refiner_engine=effective_hand_refiner,
            )
            _add_comfy_models_to_keep(packs, req_models, keep.comfy_model_paths)
        except Exception:
            _add_comfy_models_to_keep(packs, wf.get("models") or [], keep.comfy_model_paths)
        return keep

    if kind == "digital_human":
        try:
            from server.digital_human import (
                parse_target_resolution,
                resolve_longcat_native_preset,
            )

            video_backend = str(
                ov.get("pipeline.video_backend")
                or ov.get("video_backend")
                or pipeline_dict.get("video_backend")
                or ""
            ).strip().lower()
            if video_backend in ("", "auto"):
                if gpu_total_mib is not None and gpu_total_mib >= 48_000:
                    video_backend = "longcat_avatar_native"
                else:
                    video_backend = "comfyui"
            if video_backend == "longcat_avatar_native":
                keep.keep_longcat = True
                preset_ov = dict(ov)
                if (
                    "pipeline.upscale_mode" not in preset_ov
                    and "upscale_mode" not in preset_ov
                ):
                    preset_ov["pipeline.upscale_mode"] = str(
                        pipeline_dict.get("upscale_mode") or "auto"
                    )
                default_tw = int(pipeline_dict.get("target_width") or 1920)
                default_th = int(pipeline_dict.get("target_height") or 1080)
                res_spec = preset_ov.get("pipeline.target_resolution") or preset_ov.get(
                    "target_resolution"
                )
                tw, th = parse_target_resolution(
                    str(res_spec) if res_spec else "",
                    default=(default_tw, default_th),
                )
                preset = resolve_longcat_native_preset(
                    preset_ov, target_w=tw, target_h=th
                )
                up_eng = str(preset.get("upscale_engine") or "").strip().lower()
                if up_eng and up_eng != "none":
                    keep.keep_upscale_modes.add(up_eng)
            else:
                _add_comfy_models_to_keep(
                    packs, wf.get("models") or [], keep.comfy_model_paths
                )
        except Exception:
            _add_comfy_models_to_keep(
                packs, wf.get("models") or [], keep.comfy_model_paths
            )

        audio_source = str(
            ov.get("pipeline.audio_source")
            or ov.get("audio_source")
            or "tts"
        ).strip().lower()
        if audio_source != "audio":
            tts_engine = str(
                ov.get("pipeline.tts_engine")
                or ov.get("tts_engine")
                or "indextts2"
            ).strip()
            if tts_engine:
                keep.tts_engines.add(tts_engine)
            voice_preset = str(
                ov.get("pipeline.voice_preset") or ov.get("voice_preset") or ""
            ).strip().lower()
            has_ref_audio = bool(
                inputs_map.get("pipeline.voice_ref_audio")
                or inputs_map.get("2.audio")
            )
            if not has_ref_audio and voice_preset and voice_preset != "custom":
                keep.tts_engines.add("voxcpm2")
        return keep

    if kind == "short_drama":
        from server.short_drama import colabone_h3_models

        for variant in ("ref2va", "fl2va"):
            _add_comfy_models_to_keep(packs, colabone_h3_models(int(gpu_total_mib or 0), variant), keep.comfy_model_paths)
        try:
            from server.short_drama_music import _MODEL as short_drama_music_model

            _add_comfy_models_to_keep(packs, [short_drama_music_model], keep.comfy_model_paths)
        except Exception:
            pass
        try:
            from server.short_drama_sr import _MODEL as short_drama_sr_model

            _add_comfy_models_to_keep(packs, [short_drama_sr_model], keep.comfy_model_paths)
        except Exception:
            pass
        return keep

    if kind == "anime_drama":
        try:
            from server.anime_drama import COLABONE_ANIME_MODEL_FILES
            from server.anime_sfx_engines import resolve_colabone_sfx_engine
            from server.fashion_tryon import COLABONE_FASHION_MODEL_FILES

            precision_mode = str(ov.get("pipeline.precision_mode") or "auto").strip().lower()
            is_bf16 = precision_mode == "bf16" or (
                precision_mode == "auto"
                and gpu_total_mib is not None
                and gpu_total_mib >= 65_536
            )
            kf_eng = str(ov.get("pipeline.keyframe_engine") or "qwen21").strip().lower()
            vid_eng = str(ov.get("pipeline.video_engine") or "wan_hybrid").strip().lower()
            sfx_req = str(ov.get("pipeline.sfx_engine") or "auto").strip().lower()
            upscale_mode = str(ov.get("pipeline.upscale_mode") or "anime_2x_sharp").strip().lower()
            tts_eng = str(ov.get("pipeline.tts_engine") or "indextts2").strip()
            if tts_eng:
                keep.tts_engines.add(tts_eng)

            raw_ep_json = str(ov.get("pipeline.episode_json") or "").strip()
            if raw_ep_json:
                try:
                    import json as _json

                    ep_obj = _json.loads(raw_ep_json)
                    if isinstance(ep_obj, dict):
                        kf_eng = str(ep_obj.get("keyframe_engine") or kf_eng).strip().lower()
                        vid_eng = str(ep_obj.get("video_engine") or vid_eng).strip().lower()
                        sfx_req = str(ep_obj.get("sfx_engine") or sfx_req).strip().lower()
                        upscale_mode = str(ep_obj.get("upscale_mode") or upscale_mode).strip().lower()
                        for shot in ep_obj.get("shots") or []:
                            if not isinstance(shot, dict):
                                continue
                            for dlg in shot.get("dialogues") or []:
                                if isinstance(dlg, dict):
                                    dt = str(dlg.get("tts_engine") or "").strip()
                                    if dt:
                                        keep.tts_engines.add(dt)
                except Exception:
                    pass

            anime_keys: list[str] = []
            if kf_eng in ("minimax_h3", "colab_minimax_h3"):
                anime_keys.extend(
                    ["minimax_dit_bf16", "minimax_clip_int8", "minimax_vae"]
                    if is_bf16
                    else ["minimax_dit_int8", "minimax_clip_nvfp4", "minimax_vae"]
                )
            elif kf_eng in ("flux2", "colab_flux2"):
                anime_keys.extend(
                    ["flux2_dit_fp8mixed", "flux2_clip_bf16", "flux2_vae"]
                    if is_bf16
                    else ["flux2_dit_fp8mixed", "flux2_clip_fp8", "flux2_vae"]
                )
            else:
                anime_keys.extend(
                    ["qwen21_dit_bf16", "qwen21_clip_bf16", "qwen21_vae"]
                    if is_bf16
                    else ["qwen21_dit_int8", "qwen21_clip_fp8", "qwen21_vae"]
                )

            if vid_eng in ("ltx23", "ltx_23"):
                anime_keys.extend([
                    "ltx23_dit_bf16" if is_bf16 else "ltx23_dit_fp8",
                    "ltx23_gemma3_fp8",
                    "ltx23_text_proj",
                    "ltx23_video_vae",
                    "ltx23_audio_vae",
                    "ltx23_ic_lora",
                ])
            else:
                anime_keys.extend([
                    "anisora_v32_high_fp8",
                    "anisora_v32_low_fp8",
                    "wan22_i2v_high_bf16" if is_bf16 else "wan22_i2v_high_fp8",
                    "wan22_i2v_low_bf16" if is_bf16 else "wan22_i2v_low_fp8",
                    "wan22_s2v_bf16" if is_bf16 else "wan22_s2v_fp8",
                    "wan22_umt5_fp16" if is_bf16 else "wan22_umt5_fp8",
                    "wan21_vae",
                    "wan22_wav2vec2",
                    "wan22_lightx2v_high_lora",
                    "wan22_lightx2v_low_lora",
                    "wan21_i2v_14b_fp8",
                    "wan21_clip_vision_h",
                    "wan21_lightx2v_lora",
                    "infinitetalk_multi_fp8",
                    "wav2vec2_cn_fp16",
                ])
            if upscale_mode != "off":
                anime_keys.append("anime_upscale_2x_sharp")
            anime_keys.append("acestep_15_turbo_aio")

            model_refs: list[dict[str, Any]] = []
            for k in anime_keys:
                if k in COLABONE_ANIME_MODEL_FILES:
                    model_refs.append(dict(COLABONE_ANIME_MODEL_FILES[k]))
                elif k in COLABONE_FASHION_MODEL_FILES:
                    model_refs.append(dict(COLABONE_FASHION_MODEL_FILES[k]))
            _add_comfy_models_to_keep(packs, model_refs, keep.comfy_model_paths)

            resolved_sfx = resolve_colabone_sfx_engine(sfx_req, int(gpu_total_mib or 0))
            if resolved_sfx in ("hunyuan_foley", "mmaudio_v2"):
                keep.anime_sfx_engines.add(resolved_sfx)
        except Exception:
            _add_comfy_models_to_keep(
                packs, wf.get("models") or [], keep.comfy_model_paths
            )
        return keep

    if kind == "audio_extract":
        try:
            from server.audio_extract_engines import COLABONE_AUDIO_CACHE_GROUPS

            for gid in COLABONE_AUDIO_CACHE_GROUPS:
                if gid != "audio_extract_uploads":
                    keep.audio_extract_groups.add(gid)
            keep.keep_audio_extract_hf_cache = True
            keep.live_components.add("sensevoice_small")
        except Exception:
            pass
        return keep

    _add_comfy_models_to_keep(packs, wf.get("models") or [], keep.comfy_model_paths)
    return keep


def _tts_keep_repo_dirs(tts_runner: Any, keep_engine_ids: Iterable[str]) -> set[str]:
    keep_model_dirs: set[str] = set()
    engines_by_id = getattr(tts_runner, "engines_by_id", None)
    if not isinstance(engines_by_id, dict):
        return keep_model_dirs
    for eid in keep_engine_ids:
        clean_eid = str(eid or "").strip()
        if not clean_eid:
            continue
        spec = engines_by_id.get(clean_eid)
        if not isinstance(spec, dict):
            continue
        for repo_key in ("repo", "aux_repo", "custom_voice_repo"):
            repo_val = str(spec.get(repo_key) or "").strip()
            if repo_val and "/" in repo_val:
                keep_model_dirs.add("models--" + repo_val.replace("/", "--"))
    return keep_model_dirs


def _resolve_avatar_engines(runtime: Any, comfy_mgr: Any) -> Any:
    if comfy_mgr is not None:
        av = getattr(comfy_mgr, "avatar_engines", None)
        if av is not None:
            return av
        dh = getattr(comfy_mgr, "digital_human", None)
        if dh is not None:
            getter = getattr(dh, "get_avatar_engines", None)
            if callable(getter):
                try:
                    return getter()
                except Exception:
                    pass
    root = getattr(runtime, "root", None)
    if isinstance(root, (str, os.PathLike)) and str(root).strip():
        candidate_dir = Path(root) / "avatar-engines" / "weights"
        if candidate_dir.is_dir() and not candidate_dir.is_symlink():
            try:
                from server.avatar_engines import ColabOneAvatarEngineManager

                return ColabOneAvatarEngineManager(Path(root))
            except Exception:
                pass
    return None


def _collect_eviction_candidates(
    runtime: Any,
    *,
    active_keep: ColabOneDiskKeepSet,
    preferred_keep: ColabOneDiskKeepSet,
) -> list[ColabOneDiskEvictionCandidate]:
    """Scan all idle workflow/TTS/Live-Studio weight pools and build sorted candidates."""
    candidates: list[ColabOneDiskEvictionCandidate] = []
    seen_paths: set[Path] = set()

    comfy_mgr = getattr(runtime, "comfy", None)
    packs = getattr(comfy_mgr, "packs", None) if comfy_mgr is not None else None
    tts_runner = getattr(comfy_mgr, "tts", None) if comfy_mgr is not None else None
    anime_drama = getattr(comfy_mgr, "anime_drama", None) if comfy_mgr is not None else None
    audio_extract = getattr(comfy_mgr, "audio_extract", None) if comfy_mgr is not None else None
    live_mgr = getattr(runtime, "live", None)
    av_eng = _resolve_avatar_engines(runtime, comfy_mgr)

    comfy_unloaded = {"done": False}
    tts_warm_released = {"done": False}

    def _ensure_comfy_models_unloaded() -> None:
        if comfy_unloaded["done"] or comfy_mgr is None:
            return
        comfy_unloaded["done"] = True
        is_running_fn = getattr(comfy_mgr, "is_running", None)
        free_fn = getattr(comfy_mgr, "free_memory", None)
        if callable(is_running_fn) and callable(free_fn):
            try:
                if is_running_fn():
                    free_fn(unload_models=True, release_tts_warm=False)
            except Exception:
                pass

    def _ensure_tts_warm_released() -> None:
        if tts_warm_released["done"] or tts_runner is None:
            return
        tts_warm_released["done"] = True
        try:
            with tts_runner._warm_state_lock:
                warm_eid = (
                    tts_runner._warm_worker.engine_id
                    if tts_runner._warm_worker is not None
                    else ""
                )
            if warm_eid and warm_eid not in active_keep.tts_engines:
                tts_runner.release_warm_worker(reason="disk_cache_eviction")
        except Exception:
            pass

    def _register_path(p: Path) -> bool:
        try:
            key_p = p.resolve(strict=False)
        except OSError:
            key_p = p
        if key_p in seen_paths:
            return False
        seen_paths.add(key_p)
        return True

    # ---- Pool 1 & 2: ComfyUI managed pack models + stale .part partials ----
    if packs is not None:
        models_dir = getattr(packs, "models_dir", None)
        if (
            isinstance(models_dir, Path)
            and not models_dir.is_symlink()
            and models_dir.is_dir()
        ):
            from server.comfy_packs import COMFY_MODEL_SUBDIRS
            from server.download import metadata_path

            for subdir_name in COMFY_MODEL_SUBDIRS:
                subdir = models_dir / subdir_name
                if subdir.is_symlink() or not subdir.is_dir():
                    continue

                # Tier 0: Orphan / stale .part partial downloads not in active_keep
                try:
                    for part_p in subdir.glob("*.part"):
                        if part_p.is_symlink() or not part_p.is_file():
                            continue
                        base_name = part_p.name[:-5]
                        base_target = subdir / base_name
                        if base_target in active_keep.comfy_model_paths:
                            continue
                        if not _register_path(part_p):
                            continue
                        sz, mtime = _safe_dir_stats(part_p)

                        def _evict_partial(p: Path = part_p) -> bool:
                            removed = False
                            try:
                                if p.exists() and not p.is_symlink():
                                    p.unlink(missing_ok=True)
                                    removed = True
                                meta_p = metadata_path(p)
                                if meta_p.exists() and not meta_p.is_symlink():
                                    meta_p.unlink(missing_ok=True)
                            except OSError:
                                pass
                            return removed

                        candidates.append(
                            ColabOneDiskEvictionCandidate(
                                pool="comfy_partial",
                                key=f"comfy_partial:{subdir_name}/{part_p.name}",
                                label=f"未完成缓存 {part_p.name}",
                                tier=0,
                                last_used_at=mtime,
                                estimated_bytes=sz,
                                evict_fn=_evict_partial,
                            )
                        )
                except OSError:
                    pass

                # Verified ColabOne-managed ComfyUI pack models (never touch user checkpoints)
                receipt = packs._read_verified_receipt(subdir)
                for filename in receipt:
                    if (
                        not filename
                        or "/" in filename
                        or "\\" in filename
                        or filename in (".", "..")
                    ):
                        continue
                    target = subdir / filename
                    if (
                        target in active_keep.comfy_model_paths
                        or target.is_symlink()
                        or not target.is_file()
                    ):
                        continue
                    if not _register_path(target):
                        continue
                    sz, mtime = _safe_dir_stats(target)
                    tier = 2 if target in preferred_keep.comfy_model_paths else 1

                    def _evict_comfy_pack(
                        sdir: Path = subdir,
                        tgt: Path = target,
                        fname: str = filename,
                        pk: Any = packs,
                    ) -> bool:
                        _ensure_comfy_models_unloaded()
                        try:
                            with pk.lock:
                                if tgt.is_symlink() or not tgt.is_file():
                                    return False
                                tgt.unlink(missing_ok=True)
                                part_p = tgt.with_name(tgt.name + ".part")
                                if part_p.exists() and not part_p.is_symlink():
                                    part_p.unlink(missing_ok=True)
                                meta_p = metadata_path(part_p)
                                if meta_p.exists() and not meta_p.is_symlink():
                                    meta_p.unlink(missing_ok=True)
                                receipt_path = sdir / "verified.json"
                                if not receipt_path.is_symlink():
                                    rec = pk._read_verified_receipt(sdir)
                                    if fname in rec:
                                        rec.pop(fname, None)
                                        from server.comfy_packs import atomic_json

                                        atomic_json(receipt_path, rec)
                                pk.active_pack_id = ""
                            return True
                        except OSError:
                            return False

                    candidates.append(
                        ColabOneDiskEvictionCandidate(
                            pool="comfy_pack",
                            key=f"comfy_pack:{subdir_name}/{filename}",
                            label=f"ComfyUI 模型 {filename}",
                            tier=tier,
                            last_used_at=mtime,
                            estimated_bytes=sz,
                            evict_fn=_evict_comfy_pack,
                        )
                    )

    # ---- Pool 3: Native Avatar & VSR weights (LongCat 1.6 / SeedVR2 / FlashVSR) ----
    if av_eng is not None:
        weights_dir = getattr(av_eng, "weights_dir", None)
        if (
            isinstance(weights_dir, Path)
            and not weights_dir.is_symlink()
            and weights_dir.is_dir()
        ):
            active_vsr = {m.strip().lower() for m in active_keep.keep_upscale_modes if m}
            pref_vsr = {m.strip().lower() for m in preferred_keep.keep_upscale_modes if m}

            # Stale HF download scratch under avatar weights_dir/.cache when no avatar active
            av_hf_cache = weights_dir / ".cache"
            if (
                not active_keep.keep_longcat
                and not active_vsr
                and av_hf_cache.is_dir()
                and not av_hf_cache.is_symlink()
                and _register_path(av_hf_cache)
            ):
                sz, mtime = _safe_dir_stats(av_hf_cache)
                if sz > 0:
                    candidates.append(
                        ColabOneDiskEvictionCandidate(
                            pool="avatar_weights",
                            key="avatar_weights:.cache",
                            label="原生视频下载临时缓存",
                            tier=0,
                            last_used_at=mtime,
                            estimated_bytes=sz,
                            evict_fn=lambda p=av_hf_cache: (
                                shutil.rmtree(p, ignore_errors=True) or True
                            )
                            if p.is_dir() and not p.is_symlink()
                            else False,
                        )
                    )

            seedvr2_dir = weights_dir / "seedvr2"
            if seedvr2_dir.is_dir() and not seedvr2_dir.is_symlink():
                active_seedvr = active_vsr & {"seedvr2_7b", "seedvr2_7b_sharp"}
                pref_seedvr = pref_vsr & {"seedvr2_7b", "seedvr2_7b_sharp"}
                if not active_seedvr:
                    if _register_path(seedvr2_dir):
                        sz, mtime = _safe_dir_stats(seedvr2_dir)
                        candidates.append(
                            ColabOneDiskEvictionCandidate(
                                pool="avatar_weights",
                                key="avatar_weights:seedvr2",
                                label="SeedVR2 超分权重",
                                tier=2 if pref_seedvr else 1,
                                last_used_at=mtime,
                                estimated_bytes=sz,
                                evict_fn=lambda p=seedvr2_dir: (
                                    shutil.rmtree(p, ignore_errors=True) or True
                                )
                                if p.is_dir() and not p.is_symlink()
                                else False,
                            )
                        )
                elif len(active_seedvr) == 1:
                    only_mode = next(iter(active_seedvr))
                    unused_dit = (
                        "seedvr2_ema_7b_fp16.safetensors"
                        if only_mode == "seedvr2_7b_sharp"
                        else "seedvr2_ema_7b_sharp_fp16.safetensors"
                    )
                    unused_mode = (
                        "seedvr2_7b" if only_mode == "seedvr2_7b_sharp" else "seedvr2_7b_sharp"
                    )
                    cand_file = seedvr2_dir / unused_dit
                    if (
                        cand_file.is_file()
                        and not cand_file.is_symlink()
                        and _register_path(cand_file)
                    ):
                        sz, mtime = _safe_dir_stats(cand_file)

                        def _unlink_seedvr_variant(p: Path = cand_file) -> bool:
                            try:
                                if p.is_file() and not p.is_symlink():
                                    p.unlink(missing_ok=True)
                                    return True
                            except OSError:
                                pass
                            return False

                        candidates.append(
                            ColabOneDiskEvictionCandidate(
                                pool="avatar_weights",
                                key=f"avatar_weights:seedvr2/{unused_dit}",
                                label=f"SeedVR2 闲置变体 {unused_dit}",
                                tier=2 if unused_mode in pref_seedvr else 1,
                                last_used_at=mtime,
                                estimated_bytes=sz,
                                evict_fn=_unlink_seedvr_variant,
                            )
                        )

            flashvsr_dir = weights_dir / "flashvsr_plus"
            if (
                "flashvsr_plus" not in active_vsr
                and flashvsr_dir.is_dir()
                and not flashvsr_dir.is_symlink()
                and _register_path(flashvsr_dir)
            ):
                sz, mtime = _safe_dir_stats(flashvsr_dir)
                candidates.append(
                    ColabOneDiskEvictionCandidate(
                        pool="avatar_weights",
                        key="avatar_weights:flashvsr_plus",
                        label="FlashVSR+ 超分权重",
                        tier=2 if "flashvsr_plus" in pref_vsr else 1,
                        last_used_at=mtime,
                        estimated_bytes=sz,
                        evict_fn=lambda p=flashvsr_dir: (
                            shutil.rmtree(p, ignore_errors=True) or True
                        )
                        if p.is_dir() and not p.is_symlink()
                        else False,
                    )
                )

            if not active_keep.keep_longcat:
                for sub_name in ("longcat16_avatar", "longcat16_base"):
                    sub = weights_dir / sub_name
                    if sub.is_dir() and not sub.is_symlink() and _register_path(sub):
                        sz, mtime = _safe_dir_stats(sub)
                        candidates.append(
                            ColabOneDiskEvictionCandidate(
                                pool="avatar_weights",
                                key=f"avatar_weights:{sub_name}",
                                label=f"LongCat 权重 {sub_name}",
                                tier=2 if preferred_keep.keep_longcat else 1,
                                last_used_at=mtime,
                                estimated_bytes=sz,
                                evict_fn=lambda p=sub: (
                                    shutil.rmtree(p, ignore_errors=True) or True
                                )
                                if p.is_dir() and not p.is_symlink()
                                else False,
                            )
                        )

    # ---- Pool 4: TTS HF model cache (tts-engines/_hf_cache/models--*) ----
    if tts_runner is not None:
        engines_dir = getattr(tts_runner, "engines_dir", None)
        if isinstance(engines_dir, Path) and not engines_dir.is_symlink():
            hf_cache = engines_dir / "_hf_cache"
            if hf_cache.is_dir() and not hf_cache.is_symlink():
                active_tts_dirs = _tts_keep_repo_dirs(tts_runner, active_keep.tts_engines)
                pref_tts_dirs = _tts_keep_repo_dirs(tts_runner, preferred_keep.tts_engines)
                try:
                    entries = list(hf_cache.iterdir())
                except OSError:
                    entries = []
                for entry in entries:
                    if (
                        entry.is_symlink()
                        or not entry.is_dir()
                        or not entry.name.startswith("models--")
                        or entry.name in active_tts_dirs
                    ):
                        continue
                    if not _register_path(entry):
                        continue
                    sz, mtime = _safe_dir_stats(entry)
                    tier = 2 if entry.name in pref_tts_dirs else 1

                    def _evict_tts_repo(
                        repo_dir: Path = entry,
                        runner: Any = tts_runner,
                    ) -> bool:
                        _ensure_tts_warm_released()
                        if repo_dir.is_symlink() or not repo_dir.is_dir():
                            return False
                        shutil.rmtree(repo_dir, ignore_errors=True)
                        prune_fn = getattr(runner, "_prune_unreferenced_shared_blobs", None)
                        if callable(prune_fn):
                            try:
                                prune_fn()
                            except Exception:
                                pass
                        return True

                    candidates.append(
                        ColabOneDiskEvictionCandidate(
                            pool="tts_cache",
                            key=f"tts_cache:{entry.name}",
                            label=f"TTS 权重 {entry.name}",
                            tier=tier,
                            last_used_at=mtime,
                            estimated_bytes=sz,
                            evict_fn=_evict_tts_repo,
                        )
                    )

    # ---- Pool 5: 2D Anime SFX weights (anime-sfx/models/<engine_id>) ----
    sfx_runner = getattr(anime_drama, "sfx", None) if anime_drama is not None else None
    if sfx_runner is not None:
        sfx_models_dir = getattr(sfx_runner, "models_dir", None)
        if (
            isinstance(sfx_models_dir, Path)
            and not sfx_models_dir.is_symlink()
            and sfx_models_dir.is_dir()
        ):
            for sfx_id in ("hunyuan_foley", "mmaudio_v2"):
                if sfx_id in active_keep.anime_sfx_engines:
                    continue
                sdir = sfx_models_dir / sfx_id
                if sdir.is_dir() and not sdir.is_symlink() and _register_path(sdir):
                    sz, mtime = _safe_dir_stats(sdir)
                    if sz <= 0:
                        continue
                    tier = 2 if sfx_id in preferred_keep.anime_sfx_engines else 1
                    candidates.append(
                        ColabOneDiskEvictionCandidate(
                            pool="anime_sfx",
                            key=f"anime_sfx:{sfx_id}",
                            label=f"动漫拟音权重 {sfx_id}",
                            tier=tier,
                            last_used_at=mtime,
                            estimated_bytes=sz,
                            evict_fn=lambda p=sdir: (
                                shutil.rmtree(p, ignore_errors=True) or True
                            )
                            if p.is_dir() and not p.is_symlink()
                            else False,
                        )
                    )

    # ---- Pool 6: Audio Extract model groups + hf_home/torch_home ----
    ae_env_mgr = (
        getattr(audio_extract, "env_mgr", None) if audio_extract is not None else None
    )
    if ae_env_mgr is not None:
        has_active_ae = False
        try:
            with ae_env_mgr._lock:
                has_active_ae = bool(getattr(ae_env_mgr, "_active_procs", None))
        except Exception:
            has_active_ae = False
        if not has_active_ae:
            try:
                from server.audio_extract_engines import COLABONE_AUDIO_CACHE_GROUPS
            except Exception:
                COLABONE_AUDIO_CACHE_GROUPS = {}
            for gid in COLABONE_AUDIO_CACHE_GROUPS:
                if gid == "audio_extract_uploads":
                    continue
                if gid in active_keep.audio_extract_groups:
                    continue
                if gid == "audio_asr_sensevoice" and (
                    "sensevoice_small" in active_keep.live_components
                    or (
                        live_mgr is not None
                        and callable(getattr(live_mgr, "is_running", None))
                        and live_mgr.is_running()
                    )
                ):
                    continue
                gdir = ae_env_mgr.group_dir(gid)
                if gdir.is_symlink() or not gdir.is_dir():
                    continue
                if (gdir / ".downloading").exists():
                    continue
                if not _register_path(gdir):
                    continue
                sz, mtime = _safe_dir_stats(gdir)
                if sz <= 0:
                    continue
                is_pref = gid in preferred_keep.audio_extract_groups or (
                    gid == "audio_asr_sensevoice"
                    and "sensevoice_small" in preferred_keep.live_components
                )
                candidates.append(
                    ColabOneDiskEvictionCandidate(
                        pool="audio_extract",
                        key=f"audio_extract:{gid}",
                        label=f"声音提取权重 {gid}",
                        tier=2 if is_pref else 1,
                        last_used_at=mtime,
                        estimated_bytes=sz,
                        evict_fn=lambda p=gdir: (
                            shutil.rmtree(p, ignore_errors=True) or True
                        )
                        if p.is_dir() and not p.is_symlink()
                        else False,
                    )
                )

            if not active_keep.keep_audio_extract_hf_cache:
                cache_root = getattr(ae_env_mgr, "cache_root", None)
                if isinstance(cache_root, Path) and not cache_root.is_symlink():
                    for sub_name in ("hf_home", "torch_home"):
                        cdir = cache_root / sub_name
                        if cdir.is_dir() and not cdir.is_symlink() and _register_path(cdir):
                            sz, mtime = _safe_dir_stats(cdir)
                            if sz <= 0:
                                continue
                            candidates.append(
                                ColabOneDiskEvictionCandidate(
                                    pool="audio_extract",
                                    key=f"audio_extract:{sub_name}",
                                    label=f"声音提取缓存 {sub_name}",
                                    tier=2 if preferred_keep.keep_audio_extract_hf_cache else 1,
                                    last_used_at=mtime,
                                    estimated_bytes=sz,
                                    evict_fn=lambda p=cdir: (
                                        shutil.rmtree(p, ignore_errors=True) or True
                                    )
                                    if p.is_dir() and not p.is_symlink()
                                    else False,
                                )
                            )

    # ---- Pool 7: Live Studio idle model cache (cache/live-studio/<comp_id>) ----
    live_active = False
    if live_mgr is not None:
        for live_check_name in ("is_running", "is_starting"):
            check_fn = getattr(live_mgr, live_check_name, None)
            if callable(check_fn):
                try:
                    if check_fn():
                        live_active = True
                        break
                except Exception:
                    live_active = True
                    break
    if not live_active and bool(getattr(runtime, "_live_starting", False)):
        live_active = True
    if not live_active:
        try:
            tasks_map = getattr(runtime, "tasks", None)
            if isinstance(tasks_map, dict):
                rt_lock = getattr(runtime, "lock", None)
                if rt_lock is not None:
                    with rt_lock:
                        tasks_snapshot = list(tasks_map.values())
                else:
                    tasks_snapshot = list(tasks_map.values())
                for t in tasks_snapshot:
                    if getattr(t, "kind", "") != "live_start":
                        continue
                    t_lock = getattr(t, "lock", None)
                    if t_lock is not None:
                        with t_lock:
                            st = getattr(t, "state", "")
                    else:
                        st = getattr(t, "state", "")
                    if st in ("running", "queued"):
                        live_active = True
                        break
        except Exception:
            live_active = True
    has_clients_fn = getattr(runtime, "_live_has_active_clients", None)
    if not live_active and callable(has_clients_fn):
        try:
            live_active = bool(has_clients_fn())
        except Exception:
            live_active = True

    root_attr = getattr(runtime, "root", None)
    if (
        not live_active
        and isinstance(root_attr, (str, os.PathLike))
        and str(root_attr).strip()
    ):
        live_cache_root = Path(root_attr) / "cache" / "live-studio"
        if live_cache_root.is_dir() and not live_cache_root.is_symlink():
            try:
                live_entries = list(live_cache_root.iterdir())
            except OSError:
                live_entries = []
            for entry in live_entries:
                if entry.is_symlink() or not entry.is_dir():
                    continue
                comp_id = entry.name
                if comp_id.startswith(".") or comp_id in ("venvs", "repos", "workers"):
                    continue
                if comp_id in active_keep.live_components:
                    continue
                if (
                    comp_id == "sensevoice_small"
                    and "audio_asr_sensevoice" in active_keep.audio_extract_groups
                ):
                    continue
                if (entry / ".downloading").exists():
                    continue
                if not _register_path(entry):
                    continue
                sz, mtime = _safe_dir_stats(entry)
                if sz <= 0:
                    continue
                is_pref = comp_id in preferred_keep.live_components or (
                    comp_id == "sensevoice_small"
                    and "audio_asr_sensevoice" in preferred_keep.audio_extract_groups
                )
                candidates.append(
                    ColabOneDiskEvictionCandidate(
                        pool="live_studio",
                        key=f"live_studio:{comp_id}",
                        label=f"实时演播权重 {comp_id}",
                        tier=2 if is_pref else 1,
                        last_used_at=mtime,
                        estimated_bytes=sz,
                        evict_fn=lambda p=entry: (
                            shutil.rmtree(p, ignore_errors=True) or True
                        )
                        if p.is_dir() and not p.is_symlink()
                        else False,
                    )
                )

    candidates.sort(key=lambda c: (c.tier, c.last_used_at, c.key))
    return candidates


def colabone_estimate_reclaimable_workflow_bytes(
    runtime: Any,
    *,
    active_keep: ColabOneDiskKeepSet | None = None,
) -> int:
    """Estimate total reclaimable bytes across idle workflow/TTS/Live-Studio weight pools."""
    keep_active = active_keep or ColabOneDiskKeepSet()
    candidates = _collect_eviction_candidates(
        runtime,
        active_keep=keep_active,
        preferred_keep=ColabOneDiskKeepSet(),
    )
    return sum(max(0, c.estimated_bytes) for c in candidates)


def colabone_reclaim_workflow_disk(
    runtime: Any,
    required_free_bytes: int,
    *,
    active_keep: ColabOneDiskKeepSet | None = None,
    preferred_keep: ColabOneDiskKeepSet | None = None,
    task: Any = None,
    usage_path: Path | None = None,
) -> dict[str, Any]:
    """Reclaim remote disk space on demand using queue-aware global LRU eviction.

    Never touches Public API LLM models, ComfyUI custom nodes, virtualenvs,
    user-placed checkpoints, uploads, or user outputs.
    """
    comfy_mgr = getattr(runtime, "comfy", None)
    default_usage = getattr(comfy_mgr, "models_dir", None) if comfy_mgr is not None else None
    runtime_root = getattr(runtime, "root", None)
    disk_path = _existing_disk_usage_path(
        usage_path or (Path(default_usage) if default_usage else None),
        Path(runtime_root) if runtime_root else None,
    )

    reclaim_lock = getattr(runtime, "_disk_reclaim_lock", None) or _FALLBACK_DISK_RECLAIM_LOCK
    with reclaim_lock:
        try:
            start_free = int(shutil.disk_usage(disk_path).free)
        except OSError:
            return {"freed_bytes": 0, "evicted": [], "pools": [], "free_bytes": 0}

        if required_free_bytes <= 0 or start_free >= required_free_bytes:
            return {"freed_bytes": 0, "evicted": [], "pools": [], "free_bytes": start_free}

        eff_active = ColabOneDiskKeepSet()
        eff_active.update(active_keep)
        active_fn = getattr(runtime, "snapshot_active_workflow_keep_set", None)
        if callable(active_fn):
            try:
                eff_active.update(active_fn())
            except Exception:
                pass

        eff_preferred = ColabOneDiskKeepSet()
        eff_preferred.update(preferred_keep)
        pending_fn = getattr(runtime, "snapshot_pending_workflow_keep_set", None)
        if callable(pending_fn):
            try:
                eff_preferred.update(pending_fn())
            except Exception:
                pass

        candidates = _collect_eviction_candidates(
            runtime,
            active_keep=eff_active,
            preferred_keep=eff_preferred,
        )
        if not candidates:
            return {"freed_bytes": 0, "evicted": [], "pools": [], "free_bytes": start_free}

        evicted_labels: list[str] = []
        evicted_pools: set[str] = set()
        for cand in candidates:
            try:
                removed = bool(cand.evict_fn())
            except Exception:
                removed = False
            if not removed:
                continue
            evicted_labels.append(cand.label)
            evicted_pools.add(cand.pool)
            try:
                cur_free = int(shutil.disk_usage(disk_path).free)
                if cur_free >= required_free_bytes:
                    break
            except OSError:
                break

        try:
            end_free = int(shutil.disk_usage(disk_path).free)
        except OSError:
            end_free = start_free
        freed_bytes = max(0, end_free - start_free)

        invalidate_fn = getattr(runtime, "_invalidate_reclaimable_disk_cache", None)
        if evicted_labels and callable(invalidate_fn):
            try:
                invalidate_fn()
            except Exception:
                pass

        if evicted_labels and comfy_mgr is not None:
            if "comfy_pack" in evicted_pools:
                packs = getattr(comfy_mgr, "packs", None)
                if packs is not None:
                    try:
                        pk_lock = getattr(packs, "lock", None)
                        if pk_lock is not None:
                            with pk_lock:
                                packs.active_pack_id = ""
                        else:
                            packs.active_pack_id = ""
                    except Exception:
                        pass
            if "avatar_weights" in evicted_pools and any(
                "LongCat" in lbl for lbl in evicted_labels
            ):
                comfy_lock = getattr(comfy_mgr, "lock", None)
                try:
                    if comfy_lock is not None:
                        with comfy_lock:
                            comfy_mgr._native_active_pack_id = ""
                    else:
                        comfy_mgr._native_active_pack_id = ""
                except Exception:
                    pass

        if evicted_labels and freed_bytes > 0:
            msg = (
                f"远端磁盘空间紧张，已按需自动清理空闲工作流模型缓存"
                f"（释放 {freed_bytes / (1024.0**3):.1f} GiB），继续执行当前任务"
            )
            note_fn = getattr(task, "note", None) if task is not None else None
            if callable(note_fn):
                try:
                    note_fn(msg)
                except Exception:
                    pass
            log_fn = getattr(runtime, "log", None)
            if callable(log_fn):
                try:
                    log_fn(msg)
                except Exception:
                    pass

        return {
            "freed_bytes": freed_bytes,
            "evicted": evicted_labels,
            "pools": sorted(evicted_pools),
            "free_bytes": end_free,
        }
