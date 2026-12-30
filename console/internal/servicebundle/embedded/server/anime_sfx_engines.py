"""Isolated remote Video-to-Audio (SFX/Foley) engine manager & procedural anime SFX synthesizer.

Supports two pinned open-weight remote V2A foley engines in isolated virtualenvs:
- ``hunyuan_foley``: Tencent HunyuanVideo-Foley (48 kHz cinematic flagship, >= 20 GiB VRAM).
- ``mmaudio_v2``: MMAudio V2 Large 44k (MIT, lightweight 6-8 GiB VRAM fallback/fast mode).

Also provides a 100% offline, zero-dependency, royalty-free procedural 48 kHz stereo
anime SFX synthesizer for classic manga/anime dramatic cues (whoosh, sparkle,
impact_heavy, heartbeat, suspense_boom).
"""

from __future__ import annotations

import array
import codecs
import json
import math
import os
import random
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

from server.anime_sfx_worker_foley import HUNYUAN_FOLEY_WORKER_BODY
from server.anime_sfx_worker_mmaudio import MMAUDIO_V2_WORKER_BODY
from server.avatar_engines import (
    _ensure_parent_venv_pth,
    _sanitized_env,
    parse_colabone_progress_line,
)

COLABONE_HUNYUAN_FOLEY_REPO = "https://github.com/Tencent-Hunyuan/HunyuanVideo-Foley.git"
COLABONE_HUNYUAN_FOLEY_COMMIT = "df7b005b5023df2a9b73e1d66dd51d452799884e"
COLABONE_HUNYUAN_FOLEY_HF_REPO = "tencent/HunyuanVideo-Foley"
COLABONE_HUNYUAN_FOLEY_HF_REV = "3abd4e833b95b8db0fc9c687afc52483a48e9a97"

COLABONE_MMAUDIO_REPO = "https://github.com/hkchengrex/MMAudio.git"
COLABONE_MMAUDIO_COMMIT = "974010a026c731054592d8f777218bd9d85a6c24"
COLABONE_MMAUDIO_HF_REPO = "hkchengrex/MMAudio"
COLABONE_MMAUDIO_HF_REV = "eb13a1a98fdbec91753775c57b074ccdfc60587c"

COLABONE_ANIME_SFX_ENGINES: dict[str, dict[str, Any]] = {
    "hunyuan_foley": {
        "id": "hunyuan_foley",
        "name": "HunyuanVideo-Foley（48kHz 电影级拟音旗舰）",
        "source_repo": COLABONE_HUNYUAN_FOLEY_REPO,
        "source_commit": COLABONE_HUNYUAN_FOLEY_COMMIT,
        "hf_repo": COLABONE_HUNYUAN_FOLEY_HF_REPO,
        "hf_rev": COLABONE_HUNYUAN_FOLEY_HF_REV,
        "sample_rate": 48000,
        "min_vram_mib": 20480,
        "min_disk_mib": 16384,
        "license": "Tencent Hunyuan Community License",
        "commercial_ok": False,
        "allow_patterns": [
            "hunyuanvideo_foley.pth",
            "hunyuanvideo_foley_xl.pth",
            "synchformer_state_dict.pth",
            "vae_128d_48k.pth",
            "*.json",
            "*.yaml",
        ],
        "pip_packages": [
            "diffusers>=0.32.0,<0.36",
            "transformers>=4.44.0,<5.0",
            "accelerate",
            "safetensors",
            "huggingface-hub",
            "soundfile",
            "scipy",
            "einops",
            "omegaconf",
            "av",
            "pillow",
            "tqdm",
        ],
    },
    "mmaudio_v2": {
        "id": "mmaudio_v2",
        "name": "MMAudio V2 Large（44.1kHz 轻量极速 · MIT）",
        "source_repo": COLABONE_MMAUDIO_REPO,
        "source_commit": COLABONE_MMAUDIO_COMMIT,
        "hf_repo": COLABONE_MMAUDIO_HF_REPO,
        "hf_rev": COLABONE_MMAUDIO_HF_REV,
        "sample_rate": 44100,
        "min_vram_mib": 8192,
        "min_disk_mib": 8192,
        "license": "MIT",
        "commercial_ok": True,
        "allow_patterns": [
            "weights/mmaudio_large_44k_v2.pth",
            "ext_weights/v1-44.pth",
            "ext_weights/synchformer_state_dict.pth",
        ],
        "pip_packages": [
            "safetensors",
            "huggingface-hub",
            "soundfile",
            "scipy",
            "einops",
            "open_clip_torch",
            "av",
            "pillow",
            "tqdm",
        ],
    },
}

COLABONE_PROCEDURAL_ANIME_SFX_TAGS: tuple[str, ...] = (
    "whoosh",
    "sparkle",
    "impact_heavy",
    "heartbeat",
    "suspense_boom",
)


def resolve_colabone_sfx_engine(requested: str | None, vram_mib: int) -> str:
    """Resolve effective remote SFX engine ('hunyuan_foley', 'mmaudio_v2', or 'off')."""
    req = str(requested or "auto").strip().lower()
    if req in ("off", "none", "disabled"):
        return "off"
    if req == "hunyuan_foley":
        return "hunyuan_foley"
    if req == "mmaudio_v2":
        return "mmaudio_v2"
    # auto: 40 GB+ GPUs prefer 48 kHz flagship HunyuanVideo-Foley; <= 24 GB use lightweight MMAudio V2.
    if int(vram_mib or 0) >= 38000:
        return "hunyuan_foley"
    return "mmaudio_v2"


def normalize_anime_sfx_tags(raw: str | list[str] | None) -> list[str]:
    """Parse and allowlist procedural anime SFX cue tags."""
    if raw is None:
        return []
    tokens: list[str] = []
    if isinstance(raw, str):
        for part in raw.replace("，", ",").replace(";", ",").split(","):
            t = part.strip().lower()
            if t:
                tokens.append(t)
    elif isinstance(raw, (list, tuple)):
        for item in raw:
            t = str(item or "").strip().lower()
            if t:
                tokens.append(t)
    out: list[str] = []
    seen: set[str] = set()
    for t in tokens:
        if t in COLABONE_PROCEDURAL_ANIME_SFX_TAGS and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def synthesize_colabone_anime_sfx_tag(
    tag: str,
    out_wav: Path,
    *,
    sample_rate: int = 48000,
) -> Path:
    """Procedurally synthesize a crisp, royalty-free 48 kHz stereo anime SFX WAV offline."""
    clean_tag = str(tag or "").strip().lower()
    if clean_tag not in COLABONE_PROCEDURAL_ANIME_SFX_TAGS:
        raise ValueError(f"不支持的内置动漫音效标签：{tag!r}")

    sr = max(16000, int(sample_rate))
    rng = random.Random(20261201 + hash(clean_tag) % 10000)

    duration_map = {
        "whoosh": 0.65,
        "sparkle": 0.90,
        "impact_heavy": 0.75,
        "heartbeat": 1.10,
        "suspense_boom": 1.60,
    }
    dur = duration_map[clean_tag]
    n_samples = int(sr * dur)
    pcm = array.array("h", [0] * (n_samples * 2))

    # Simple 1-pole filter state for shaped noise cues.
    lp_l = 0.0
    lp_r = 0.0

    for i in range(n_samples):
        t = i / sr
        frac = t / dur
        left = 0.0
        right = 0.0

        if clean_tag == "whoosh":
            # Sweeping stereo noise whoosh with bell envelope and rising-then-falling filter cutoff.
            env = math.sin(math.pi * frac) ** 1.6
            alpha = 0.04 + 0.32 * math.sin(math.pi * frac)
            wn_l = rng.uniform(-1.0, 1.0)
            wn_r = rng.uniform(-1.0, 1.0)
            lp_l = lp_l + alpha * (wn_l - lp_l)
            lp_r = lp_r + alpha * (wn_r - lp_r)
            pan = 0.25 + 0.50 * frac
            tone = 0.12 * math.sin(2.0 * math.pi * (220.0 + 480.0 * frac) * t)
            left = (lp_l * 0.85 + tone) * env * (1.0 - pan * 0.5)
            right = (lp_r * 0.85 + tone) * env * (0.5 + pan * 0.5)

        elif clean_tag == "sparkle":
            # Shimmering anime crystal arpeggio (C6-E6-G6-B6-C7).
            notes = ((0.0, 1046.5), (0.07, 1318.5), (0.14, 1568.0), (0.21, 1975.5), (0.28, 2093.0))
            val_l = 0.0
            val_r = 0.0
            for idx_n, (onset, freq) in enumerate(notes):
                if t >= onset:
                    dt = t - onset
                    env = math.exp(-dt * 5.2) * min(1.0, dt / 0.008)
                    sig = (
                        0.65 * math.sin(2.0 * math.pi * freq * dt)
                        + 0.25 * math.sin(2.0 * math.pi * freq * 2.0 * dt)
                        + 0.10 * math.sin(2.0 * math.pi * freq * 3.0 * dt)
                    ) * env
                    stereo = 0.3 + 0.4 * (idx_n / max(1, len(notes) - 1))
                    val_l += sig * (1.0 - stereo * 0.4)
                    val_r += sig * (0.6 + stereo * 0.4)
            left = val_l * 0.45
            right = val_r * 0.45

        elif clean_tag == "impact_heavy":
            # Sub-bass anime punch pitch drop + sharp metallic crack transient.
            freq = 32.0 + 135.0 * math.exp(-t * 18.0)
            phase = 2.0 * math.pi * (32.0 * t + (135.0 / 18.0) * (1.0 - math.exp(-t * 18.0)))
            sub = math.sin(phase) * math.exp(-t * 5.0) * min(1.0, t / 0.003)
            crack = rng.uniform(-1.0, 1.0) * math.exp(-t * 42.0) * 0.75
            val = math.tanh((sub * 1.3 + crack) * 1.2) * 0.85
            left = val
            right = val * 0.96

        elif clean_tag == "heartbeat":
            # Double pulse lub-dub at t=0.05s and t=0.32s.
            val = 0.0
            for onset, f0, amp in ((0.05, 58.0, 0.9), (0.30, 48.0, 0.65)):
                if t >= onset:
                    dt = t - onset
                    env = math.exp(-dt * 14.0) * min(1.0, dt / 0.012)
                    val += amp * math.sin(2.0 * math.pi * (f0 * math.exp(-dt * 4.0)) * dt) * env
            left = val * 0.85
            right = val * 0.85

        elif clean_tag == "suspense_boom":
            # Dramatic cinematic low drop with dark metallic harmonic shimmer.
            env = math.exp(-t * 2.1) * min(1.0, t / 0.015)
            sub_f = 36.0 + 48.0 * math.exp(-t * 3.5)
            sub = math.sin(2.0 * math.pi * sub_f * t)
            overtone = 0.22 * math.sin(2.0 * math.pi * 112.0 * t) * math.exp(-t * 3.0)
            shimmer = 0.14 * math.sin(2.0 * math.pi * 247.0 * t) * math.exp(-t * 2.4)
            left = math.tanh((sub + overtone + shimmer) * 1.15) * env * 0.80
            right = math.tanh((sub + overtone - shimmer * 0.7) * 1.15) * env * 0.80

        pcm[2 * i] = max(-32767, min(32767, int(left * 32767.0)))
        pcm[2 * i + 1] = max(-32767, min(32767, int(right * 32767.0)))

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


class ColabOneAnimeSfxRunner:
    """Manages isolated remote venvs, weight snapshots, and worker execution for V2A SFX engines."""

    def __init__(self, root: Path, runtime: Any | None = None) -> None:
        self.root = Path(root)
        self.runtime = runtime
        self.base_dir = self.root / "anime-sfx"
        self.venvs_dir = self.base_dir / "venvs"
        self.sources_dir = self.base_dir / "sources"
        self.models_dir = self.base_dir / "models"

    def engine_spec(self, engine_id: str) -> dict[str, Any]:
        key = str(engine_id or "").strip().lower()
        if key not in COLABONE_ANIME_SFX_ENGINES:
            raise ValueError(f"不支持的拟音引擎：{engine_id!r}")
        return dict(COLABONE_ANIME_SFX_ENGINES[key])

    def _venv_python(self, engine_id: str) -> Path:
        venv_dir = self.venvs_dir / engine_id
        for cand in (venv_dir / "bin" / "python", venv_dir / "Scripts" / "python.exe"):
            if cand.is_file():
                return cand
        return venv_dir / "bin" / "python"

    def ensure_engine_ready(
        self,
        task: Any,
        engine_id: str,
        *,
        hf_token: str = "",
    ) -> tuple[Path, Path, Path]:
        """Provision isolated venv, pinned Git checkout, and HF weights for the chosen SFX engine."""
        spec = self.engine_spec(engine_id)
        venv_dir = self.venvs_dir / engine_id
        src_dir = self.sources_dir / engine_id
        model_dir = self.models_dir / engine_id
        marker = venv_dir / ".colabone_ready.json"

        clean_env = _sanitized_env()
        hf_env = _sanitized_env({"HF_TOKEN": hf_token} if hf_token else None)
        py_bin = self._venv_python(engine_id)

        if not marker.is_file() or not py_bin.is_file():
            if task is not None:
                task.note(f"正在准备隔离拟音运行环境（{spec['name']}）")
            venv_dir.parent.mkdir(parents=True, exist_ok=True)
            if not py_bin.is_file():
                subprocess.run(
                    [sys.executable, "-m", "venv", "--system-site-packages", str(venv_dir)],
                    check=True,
                    stdin=subprocess.DEVNULL,
                    env=clean_env,
                )
            _ensure_parent_venv_pth(venv_dir)
            py_bin = self._venv_python(engine_id)
            pkgs = list(spec.get("pip_packages") or [])
            if pkgs:
                subprocess.run(
                    [str(py_bin), "-m", "pip", "install", "--no-input", "--upgrade-strategy", "only-if-needed", *pkgs],
                    check=True,
                    stdin=subprocess.DEVNULL,
                    env=clean_env,
                )
            marker.write_text(json.dumps({"engine_id": engine_id, "commit": spec["source_commit"]}), encoding="utf-8")

        # Checkout pinned Git source (never pass HF_TOKEN to git).
        src_marker = src_dir / ".colabone_commit"
        if not src_marker.is_file() or src_marker.read_text(encoding="utf-8").strip() != spec["source_commit"]:
            if src_dir.exists():
                shutil.rmtree(src_dir, ignore_errors=True)
            src_dir.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["git", "clone", "--depth", "1", spec["source_repo"], str(src_dir)],
                check=True,
                stdin=subprocess.DEVNULL,
                env=clean_env,
            )
            subprocess.run(
                ["git", "-C", str(src_dir), "fetch", "--depth", "1", "origin", spec["source_commit"]],
                check=True,
                stdin=subprocess.DEVNULL,
                env=clean_env,
            )
            subprocess.run(
                ["git", "-C", str(src_dir), "checkout", "--force", spec["source_commit"]],
                check=True,
                stdin=subprocess.DEVNULL,
                env=clean_env,
            )
            src_marker.write_text(spec["source_commit"], encoding="utf-8")

        # Snapshot HF model weights lazily; pass HF_TOKEN strictly via env, never CLI args.
        wt_marker = model_dir / ".colabone_rev"
        if not wt_marker.is_file() or wt_marker.read_text(encoding="utf-8").strip() != spec["hf_rev"]:
            min_disk_mib = int(spec.get("min_disk_mib") or 0)
            if min_disk_mib > 0 and self.runtime is not None:
                req_bytes = min_disk_mib * 1024 * 1024
                usage_base = self.models_dir if self.models_dir.exists() else self.root
                try:
                    free_bytes = int(shutil.disk_usage(usage_base).free)
                except OSError:
                    free_bytes = req_bytes
                if free_bytes < req_bytes:
                    reclaim_fn = getattr(self.runtime, "reclaim_workflow_disk_caches", None)
                    if callable(reclaim_fn):
                        try:
                            from server.disk_reclaim import ColabOneDiskKeepSet

                            reclaim_fn(
                                req_bytes,
                                active_keep=ColabOneDiskKeepSet(
                                    anime_sfx_engines={engine_id}
                                ),
                                task=task,
                                usage_path=usage_base,
                            )
                        except Exception:
                            pass
            if task is not None:
                task.note(f"正在下载拟音模型权重（{spec['hf_repo']}）")
            model_dir.mkdir(parents=True, exist_ok=True)
            dl_script = (
                "import os, sys, json; from huggingface_hub import snapshot_download; "
                "cfg = json.loads(sys.argv[1]); "
                "snapshot_download(repo_id=cfg['repo'], revision=cfg['rev'], local_dir=cfg['dir'], "
                "allow_patterns=cfg['patterns'], token=os.environ.get('HF_TOKEN') or None)"
            )
            dl_cfg = {
                "repo": spec["hf_repo"],
                "rev": spec["hf_rev"],
                "dir": str(model_dir),
                "patterns": list(spec.get("allow_patterns") or []),
            }
            subprocess.run(
                [str(py_bin), "-c", dl_script, json.dumps(dl_cfg)],
                check=True,
                stdin=subprocess.DEVNULL,
                env=hf_env,
            )
            wt_marker.write_text(spec["hf_rev"], encoding="utf-8")
        else:
            try:
                if model_dir.is_dir() and not model_dir.is_symlink():
                    os.utime(model_dir, None)
            except OSError:
                pass

        return py_bin, src_dir, model_dir

    def run_foley_jobs(
        self,
        task: Any,
        engine_id: str,
        jobs: list[dict[str, Any]],
        *,
        hf_token: str = "",
        vram_mib: int = 0,
    ) -> list[dict[str, Any]]:
        """Execute V2A foley generation in an isolated subprocess; exits releasing 100% CUDA VRAM."""
        if not jobs:
            return []
        py_bin, src_dir, model_dir = self.ensure_engine_ready(task, engine_id, hf_token=hf_token)
        worker_body = HUNYUAN_FOLEY_WORKER_BODY if engine_id == "hunyuan_foley" else MMAUDIO_V2_WORKER_BODY

        with tempfile.TemporaryDirectory(prefix=f"colabone-sfx-{engine_id}-") as tmp_dir:
            tmp = Path(tmp_dir)
            worker_py = tmp / "worker.py"
            cfg_json = tmp / "job.json"
            result_json = tmp / "result.json"
            worker_py.write_text(worker_body, encoding="utf-8")
            cfg_json.write_text(
                json.dumps(
                    {
                        "source_dir": str(src_dir),
                        "model_dir": str(model_dir),
                        "result_json": str(result_json),
                        "model_size": "xl" if (vram_mib > 0 and vram_mib < 36000) else "xxl",
                        "enable_offload": bool(vram_mib > 0 and vram_mib < 40000),
                        "jobs": jobs,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            env = _sanitized_env({"PYTHONUNBUFFERED": "1"})
            proc = subprocess.Popen(
                [str(py_bin), str(worker_py), str(cfg_json)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=False,
                bufsize=0,
                stdin=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
            )

            def _kill_proc_group() -> None:
                if proc.poll() is not None:
                    return
                try:
                    if os.name != "nt":
                        os.killpg(proc.pid, signal.SIGTERM)
                    else:
                        proc.terminate()
                except OSError:
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        if os.name != "nt":
                            os.killpg(proc.pid, signal.SIGKILL)
                        else:
                            proc.kill()
                    except OSError:
                        try:
                            proc.kill()
                        except OSError:
                            pass
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        pass

            def _is_cancelled() -> bool:
                return bool(
                    task is not None
                    and getattr(task, "cancel", None) is not None
                    and task.cancel.is_set()
                )

            def _raise_cancelled() -> None:
                _kill_proc_group()
                check_fn = getattr(task, "check", None)
                if callable(check_fn):
                    check_fn()
                raise RuntimeError("操作已取消")

            tail: list[str] = []

            def _handle_line(raw_line: str) -> None:
                cleaned = raw_line.rstrip("\r\n")
                if not cleaned:
                    return
                parsed = parse_colabone_progress_line(cleaned)
                if parsed is not None and task is not None:
                    note = str(parsed.get("note") or "").strip()
                    if note:
                        task.note(note)
                else:
                    tail.append(cleaned)
                    if len(tail) > 40:
                        tail.pop(0)

            try:
                assert proc.stdout is not None
                use_selector = os.name != "nt" and hasattr(proc.stdout, "fileno")
                if use_selector:
                    fd = proc.stdout.fileno()
                    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                    pending_text = ""
                    eof = False
                    while not eof:
                        if _is_cancelled():
                            _raise_cancelled()
                        ready, _, _ = select.select([fd], [], [], 0.25)
                        if ready:
                            chunk = os.read(fd, 4096)
                            if not chunk:
                                eof = True
                            else:
                                pending_text += decoder.decode(chunk, final=False)
                                while "\n" in pending_text:
                                    ln, pending_text = pending_text.split("\n", 1)
                                    _handle_line(ln)
                        elif proc.poll() is not None:
                            while select.select([fd], [], [], 0.0)[0]:
                                chunk = os.read(fd, 4096)
                                if not chunk:
                                    break
                                pending_text += decoder.decode(chunk, final=False)
                                while "\n" in pending_text:
                                    ln, pending_text = pending_text.split("\n", 1)
                                    _handle_line(ln)
                            eof = True
                    pending_text += decoder.decode(b"", final=True)
                    if pending_text:
                        _handle_line(pending_text)
                else:
                    for raw_b in proc.stdout:
                        text_line = raw_b.decode("utf-8", errors="replace") if isinstance(raw_b, (bytes, bytearray)) else str(raw_b)
                        _handle_line(text_line)
                        if _is_cancelled():
                            _raise_cancelled()
                rc = proc.wait()
            finally:
                _kill_proc_group()
            if rc != 0 or not result_json.is_file():
                err_msg = "\n".join(tail[-8:]) or f"拟音子进程退出码 {rc}"
                raise RuntimeError(f"远端拟音引擎（{engine_id}）执行失败：{err_msg}")
            payload = json.loads(result_json.read_text(encoding="utf-8"))
            return list(payload.get("results") or [])
