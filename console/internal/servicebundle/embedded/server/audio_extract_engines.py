"""Pinned model registry, isolated virtualenvs, and cache manager for ColabOne Audio Extraction.

Manages four lightweight isolated virtualenvs on the remote Colab runtime so audio separation,
diarization, Meta SAM 3 / SAM Audio, and SenseVoiceSmall never conflict with ComfyUI or TTS:
- ``audio_sep``: python-audio-separator (Bandit v2 / Mel-Band & BS-RoFormer / 6-stem / De-Reverb /
  Male-Female) + ClearerVoice-Studio (MossFormer2 48K SE / SS / SR / AV-TSE).
- ``audio_diar``: pyannote.audio + ONNX Runtime WeSpeaker / 3D-Speaker embeddings + optional SoloSpeech.
- ``audio_sam``: Meta SAM 3 + Meta SAM Audio Large/Base + optional ungated FlowSep fallback.
- ``audio_asr``: FunASR SenseVoiceSmall reusing ColabOne's shared Live Studio weights directory.
"""

from __future__ import annotations

import codecs
import json
import math
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from common.files import atomic_json
from server.audio_extract_worker_asr import AUDIO_EXTRACT_ASR_WORKER_BODY
from server.audio_extract_worker_diar import AUDIO_EXTRACT_DIAR_WORKER_BODY
from server.audio_extract_worker_sam import AUDIO_EXTRACT_SAM_WORKER_BODY
from server.audio_extract_worker_sep import AUDIO_EXTRACT_SEP_WORKER_BODY
from server.avatar_engines import (
    _ensure_parent_venv_pth,
    _sanitized_env,
    parse_colabone_progress_line,
)
from server.tts_engines import (
    _collect_installed_torch_constraints,
    _write_torch_constraints_file,
)

# ---------------------------------------------------------------------------
# Pinned upstream GitHub commits and HuggingFace model revisions (verified)
# ---------------------------------------------------------------------------

COLABONE_AUDIO_EXTRACT_REPOS: dict[str, dict[str, Any]] = {
    "python_audio_separator": {
        "repo": "https://github.com/nomadkaraoke/python-audio-separator.git",
        "commit": "f5aa3fd4bcc49a0ce6fa4e4f13e3d5fc469d1859",
        "license": "MIT",
        "commercial_ok": True,
    },
    "bandit": {
        "repo": "https://github.com/kwatcharasupat/bandit.git",
        "commit": "840d5eb9ede59d64569c423244547e58cb00f647",
        "license": "MIT",
        "commercial_ok": True,
    },
    "clearervoice_studio": {
        "repo": "https://github.com/modelscope/ClearerVoice-Studio.git",
        "commit": "6b3774dc79c46ae8bed2a4fa5f706f0ac8c75c61",
        "license": "Apache-2.0",
        "commercial_ok": True,
    },
    "3d_speaker": {
        "repo": "https://github.com/modelscope/3D-Speaker.git",
        "commit": "065629c313eaf1a01c65c640c46d77e61e9607b4",
        "license": "Apache-2.0",
        "commercial_ok": True,
    },
    "tiger": {
        "repo": "https://github.com/JusperLee/TIGER.git",
        "commit": "9f18d4a10a7137e1ce8052cfb62215179f1287b6",
        "license": "Apache-2.0",
        "commercial_ok": True,
    },
    "solospeech": {
        "repo": "https://github.com/WangHelin1997/SoloSpeech.git",
        "commit": "dae8bec3bec412eabfb34eb51032413a4f4753d8",
        "license": "CC-BY-NC-4.0",
        "commercial_ok": False,
    },
    "sam_audio": {
        "repo": "https://github.com/facebookresearch/sam-audio.git",
        "commit": "bb4c6999d2677c7402360e426afc01ddfad6dce0",
        "license": "SAM License",
        "commercial_ok": False,
    },
    "sam3": {
        "repo": "https://github.com/facebookresearch/sam3.git",
        "commit": "8a0d491a3db545df8ef4a72893a01dbb5de8a33d",
        "license": "SAM License",
        "commercial_ok": False,
    },
    "flowsep": {
        "repo": "https://github.com/Audio-AGI/FlowSep.git",
        "commit": "d8164db58bd461ef5bb6df8ffd372b536ee6afb4",
        "license": "Apache-2.0",
        "commercial_ok": True,
    },
}

COLABONE_AUDIO_EXTRACT_MODELS: dict[str, dict[str, Any]] = {
    "mel_band_roformer_vocals": {
        "repo": "becruily/mel-band-roformer-vocals",
        "revision": "cce57b846ff188a0d1c7f3af42c0585b33f02eb1",
        "gated": False,
        "cache_group": "audio_sep_roformer",
        "license": "MIT",
    },
    "bs_roformer_sw_6stem": {
        "repo": "FractalSurfer/BS-RoFormer-SW-6stem",
        "revision": "2b98254b19bdab07ce225d884ec4aa9dd8aafce1",
        "gated": False,
        "cache_group": "audio_sep_roformer",
        "license": "MIT",
    },
    "dereverb_mel_band_roformer": {
        "repo": "anvuew/dereverb_mel_band_roformer",
        "revision": "cef05ad2b5b3145ea5c149d3ad5d1f8439b34d06",
        "gated": False,
        "cache_group": "audio_sep_roformer",
        "license": "MIT",
    },
    "chorus_male_female_bs_roformer": {
        "repo": "Sucial/Chorus_Male_Female_BS_Roformer",
        "revision": "bb174dcf93b46ac283390355c5cc9f3cef248aac",
        "gated": False,
        "cache_group": "audio_sep_roformer",
        "license": "MIT",
    },
    "mossformer2_se_48k": {
        "repo": "alibabasglab/MossFormer2_SE_48K",
        "revision": "eff8c97925c8bec812af707814b3e5d777fd4503",
        "gated": False,
        "cache_group": "audio_clearvoice",
        "license": "Apache-2.0",
    },
    "mossformer2_ss_16k": {
        "repo": "alibabasglab/MossFormer2_SS_16K",
        "revision": "407cb030cd66340918ebb6c8cc63b18f8592cdbe",
        "gated": False,
        "cache_group": "audio_clearvoice",
        "license": "Apache-2.0",
    },
    "mossformer2_sr_48k": {
        "repo": "alibabasglab/MossFormer2_SR_48K",
        "revision": "39eb1f25ea84f5e0315ade9ac0070fff216fc690",
        "gated": False,
        "cache_group": "audio_clearvoice",
        "license": "Apache-2.0",
    },
    "av_mossformer2_tse_16k": {
        "repo": "alibabasglab/AV_MossFormer2_TSE_16K",
        "revision": "f168d2502161cf7ef5d55872d5f01f89e88e4c2e",
        "gated": False,
        "cache_group": "audio_clearvoice",
        "license": "Apache-2.0",
    },
    "pyannote_community_1": {
        "repo": "pyannote/speaker-diarization-community-1",
        "revision": "3533c8cf8e369892e6b79ff1bf80f7b0286a54ee",
        "gated": "auto",
        "cache_group": "audio_diar_voiceprint",
        "license": "CC-BY-4.0",
    },
    "wespeaker_resnet34_lm": {
        "repo": "wespeaker/wespeaker-voxceleb-resnet34-LM",
        "revision": "f0c48c298fd835726c27956a5d617bad7115627e",
        "gated": False,
        "cache_group": "audio_diar_voiceprint",
        "license": "Apache-2.0",
    },
    "solospeech_models": {
        "repo": "OpenSound/SoloSpeech-models",
        "revision": "a20eb37b089fd1d9be2574496d9736d9ce0dcace",
        "gated": False,
        "cache_group": "audio_solospeech",
        "license": "CC-BY-NC-4.0",
    },
    "sam_audio_large": {
        "repo": "facebook/sam-audio-large",
        "revision": "5f2cd3a9471a08c7282c06036be6893e18de8b70",
        "gated": "manual",
        "cache_group": "audio_sam_suite",
        "license": "SAM License",
    },
    "sam_audio_large_tv": {
        "repo": "facebook/sam-audio-large-tv",
        "revision": "b9fc94687ec044c570cbe30b8c28100cd056f1cb",
        "gated": "manual",
        "cache_group": "audio_sam_suite",
        "license": "SAM License",
    },
    "sam_audio_base": {
        "repo": "facebook/sam-audio-base",
        "revision": "81f64008f9f957c2b57a45923fb5299c66e9d186",
        "gated": "manual",
        "cache_group": "audio_sam_suite",
        "license": "SAM License",
    },
    "sam3": {
        "repo": "facebook/sam3",
        "revision": "3c879f39826c281e95690f02c7821c4de09afae7",
        "gated": "manual",
        "cache_group": "audio_sam_suite",
        "license": "SAM License",
    },
    "sensevoice_small": {
        "repo": "FunAudioLLM/SenseVoiceSmall",
        "revision": "3847d57b6bdf2dd8875cb1508d2af43d80a16bf7",
        "gated": False,
        "cache_group": "audio_asr_sensevoice",
        "license": "MIT",
    },
}

COLABONE_AUDIO_CACHE_GROUPS: dict[str, str] = {
    "audio_sep_roformer": "Bandit v2 / Mel-Band & BS-RoFormer 6 轨 / 去混响 / 男女声模型",
    "audio_clearvoice": "ClearerVoice-Studio 48kHz 降噪 / 解重叠 / 超分 / 唇动锁音模型",
    "audio_diar_voiceprint": "pyannote / WeSpeaker / 3D-Speaker 说话人日志与声纹模型",
    "audio_sam_suite": "Meta SAM 3 与 SAM Audio Large 视觉/文本万能抠音模型",
    "audio_solospeech": "SoloSpeech 生成式目标语音提取模型",
    "audio_flowsep": "FlowSep 无门控文本抠音兜底模型",
    "audio_asr_sensevoice": "SenseVoiceSmall 自动台词与情绪识别缓存（与直播工坊共享）",
    "audio_extract_uploads": "万能声音提取大文件分片上传临时缓存",
}

_WORKER_SPECS: dict[str, dict[str, Any]] = {
    "audio_sep": {
        "body": AUDIO_EXTRACT_SEP_WORKER_BODY,
        "script_name": "colabone_audio_sep_worker.py",
        "pip_packages": [
            "audio-separator[gpu]>=0.30.0",
            "clearvoice",
            "soundfile",
            "scipy",
            "numpy",
            "huggingface-hub",
        ],
    },
    "audio_diar": {
        "body": AUDIO_EXTRACT_DIAR_WORKER_BODY,
        "script_name": "colabone_audio_diar_worker.py",
        "pip_packages": [
            "pyannote.audio>=3.3.0",
            "onnxruntime-gpu",
            "soundfile",
            "scipy",
            "numpy",
            "huggingface-hub",
        ],
    },
    "audio_sam": {
        "body": AUDIO_EXTRACT_SAM_WORKER_BODY,
        "script_name": "colabone_audio_sam_worker.py",
        "pip_packages": [
            "soundfile",
            "scipy",
            "numpy",
            "pillow",
            "av",
            "einops",
            "huggingface-hub",
        ],
        "git_repos": ["sam_audio", "sam3"],
    },
    "audio_asr": {
        "body": AUDIO_EXTRACT_ASR_WORKER_BODY,
        "script_name": "colabone_audio_asr_worker.py",
        "pip_packages": [
            "funasr>=1.1.0",
            "huggingface-hub",
            "soundfile",
        ],
    },
}


def _dir_size_bytes(path: Path) -> int:
    if not path.exists() or path.is_symlink():
        return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
        for fname in files:
            fp = Path(root) / fname
            try:
                if not fp.is_symlink():
                    total += fp.stat().st_size
            except OSError:
                continue
    return total


class ColabOneAudioExtractEnvManager:
    """Manages isolated worker venvs, pinned source checkouts, and model cache groups."""

    def __init__(self, root: Path, *, logger: Callable[[str, str], None] | None = None) -> None:
        self.root = Path(root)
        self.cache_root = self.root / "cache" / "audio-extract"
        self.venvs_root = self.cache_root / "venvs"
        self.repos_root = self.cache_root / "repos"
        self.scripts_root = self.cache_root / "workers"
        self.models_root = self.cache_root / "models"
        self.shared_sensevoice_dir = self.root / "cache" / "live-studio" / "sensevoice_small"
        self.uploads_dir = self.cache_root / "uploads"
        self._logger = logger
        self._lock = threading.Lock()
        self._env_locks: dict[str, threading.Lock] = {}
        self._active_procs: dict[str, subprocess.Popen[str]] = {}

    def _get_env_lock(self, key: str) -> threading.Lock:
        with self._lock:
            lk = self._env_locks.get(key)
            if lk is None:
                lk = threading.Lock()
                self._env_locks[key] = lk
            return lk

    @staticmethod
    def _cancelled_error(msg: str = "音频提取任务已取消") -> BaseException:
        try:
            from server.runtime import ColabOneCancelledError

            return ColabOneCancelledError(msg)
        except Exception:
            return InterruptedError(msg)

    @staticmethod
    def _terminate_proc_group(proc: subprocess.Popen[Any], *, force: bool = False) -> None:
        if proc.poll() is not None:
            return
        sig = signal.SIGKILL if force else signal.SIGTERM
        pgid: int | None = None
        try:
            candidate_pgid = os.getpgid(proc.pid)
            if candidate_pgid > 0 and candidate_pgid != os.getpgrp():
                pgid = candidate_pgid
        except OSError:
            pgid = None
        try:
            if pgid is not None:
                os.killpg(pgid, sig)
            elif force:
                proc.kill()
            else:
                proc.terminate()
        except OSError:
            pass
        if not force:
            try:
                proc.wait(timeout=3.0)
                return
            except Exception:
                if proc.poll() is None:
                    try:
                        if pgid is not None:
                            os.killpg(pgid, signal.SIGKILL)
                        else:
                            proc.kill()
                    except OSError:
                        pass
        try:
            proc.wait(timeout=5.0)
        except Exception:
            pass

    def _log(self, msg: str, level: str = "info") -> None:
        if callable(self._logger):
            try:
                self._logger(msg, level)
            except Exception:
                pass

    def group_dir(self, group: str) -> Path:
        if group == "audio_asr_sensevoice":
            return self.shared_sensevoice_dir
        if group == "audio_extract_uploads":
            return self.uploads_dir
        return self.models_root / group

    def inspect_cache(self) -> dict[str, Any]:
        groups: list[dict[str, Any]] = []
        total_bytes = 0
        for gid, label in COLABONE_AUDIO_CACHE_GROUPS.items():
            gdir = self.group_dir(gid)
            size_b = _dir_size_bytes(gdir)
            total_bytes += size_b
            groups.append(
                {
                    "id": gid,
                    "label": label,
                    "path": str(gdir),
                    "exists": gdir.exists(),
                    "size_bytes": size_b,
                    "size_mib": round(size_b / (1024 * 1024), 1),
                }
            )
        return {
            "ok": True,
            "total_bytes": total_bytes,
            "total_mib": round(total_bytes / (1024 * 1024), 1),
            "groups": groups,
            "models_registry": COLABONE_AUDIO_EXTRACT_MODELS,
        }

    def clear_cache(self, groups: list[str] | None = None) -> dict[str, Any]:
        targets = list(groups or [])
        if not targets or "all" in targets:
            targets = list(COLABONE_AUDIO_CACHE_GROUPS.keys())
        cleared: list[str] = []
        freed_bytes = 0
        with self._lock:
            for gid in targets:
                if gid not in COLABONE_AUDIO_CACHE_GROUPS:
                    continue
                gdir = self.group_dir(gid)
                if not gdir.exists() or gdir.is_symlink():
                    continue
                freed_bytes += _dir_size_bytes(gdir)
                shutil.rmtree(gdir, ignore_errors=True)
                cleared.append(gid)
        return {
            "ok": True,
            "cleared_groups": cleared,
            "freed_bytes": freed_bytes,
            "freed_mib": round(freed_bytes / (1024 * 1024), 1),
        }

    def cancel_active_workers(self) -> None:
        with self._lock:
            procs = list(self._active_procs.values())
        for proc in procs:
            self._terminate_proc_group(proc, force=False)

    def cancel_task_workers(self, task_id: str) -> None:
        tid = str(task_id or "").strip()
        if not tid:
            return
        with self._lock:
            procs = [
                proc
                for key, proc in self._active_procs.items()
                if key.endswith(f":{tid}")
            ]
        for proc in procs:
            self._terminate_proc_group(proc, force=False)

    def _run_setup_command(
        self,
        cmd: list[str],
        *,
        env: dict[str, str],
        timeout_seconds: float = 600.0,
        task_id: str = "",
        is_cancelled: Callable[[], bool] | None = None,
        label: str = "音频提取环境初始化",
    ) -> str:
        if callable(is_cancelled) and is_cancelled():
            raise self._cancelled_error("音频提取任务已取消")
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=False,
            bufsize=0,
            env=env,
            start_new_session=True,
        )
        proc_key = f"setup:{task_id or proc.pid}"
        with self._lock:
            self._active_procs[proc_key] = proc

        deadline = time.monotonic() + float(timeout_seconds)
        chunks: list[bytes] = []
        total_bytes = 0
        max_capture = 65536
        try:
            assert proc.stdout is not None
            fd = proc.stdout.fileno()
            eof = False
            while not eof:
                if callable(is_cancelled) and is_cancelled():
                    self._terminate_proc_group(proc, force=False)
                    raise self._cancelled_error("音频提取任务已取消")
                if time.monotonic() > deadline:
                    self._terminate_proc_group(proc, force=True)
                    raise TimeoutError(f"{label}超时（{int(timeout_seconds)} 秒）")
                ready, _, _ = select.select([fd], [], [], 0.25)
                if ready:
                    data = os.read(fd, 4096)
                    if not data:
                        eof = True
                    else:
                        chunks.append(data)
                        total_bytes += len(data)
                        while total_bytes > max_capture and len(chunks) > 1:
                            dropped = chunks.pop(0)
                            total_bytes -= len(dropped)
                elif proc.poll() is not None:
                    while select.select([fd], [], [], 0.0)[0]:
                        data = os.read(fd, 4096)
                        if not data:
                            break
                        chunks.append(data)
                        total_bytes += len(data)
                        while total_bytes > max_capture and len(chunks) > 1:
                            dropped = chunks.pop(0)
                            total_bytes -= len(dropped)
                    eof = True
            rc = proc.wait(timeout=30)
        finally:
            with self._lock:
                self._active_procs.pop(proc_key, None)
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
            if proc.poll() is None:
                self._terminate_proc_group(proc, force=True)

        output = b"".join(chunks).decode("utf-8", errors="replace")
        if rc != 0:
            snippet = " | ".join(
                ln.strip() for ln in output.splitlines() if ln.strip()
            )[-400:]
            raise RuntimeError(f"{label}失败（code={rc}）：{snippet}")
        return output

    def ensure_optional_repo(
        self,
        repo_key: str,
        *,
        task_id: str = "",
        is_cancelled: Callable[[], bool] | None = None,
    ) -> Path:
        if repo_key not in COLABONE_AUDIO_EXTRACT_REPOS:
            raise ValueError(f"未知的可选推理仓库：{repo_key}")
        with self._get_env_lock(f"repo:{repo_key}"):
            return self._ensure_git_repo(
                repo_key,
                task_id=task_id,
                is_cancelled=is_cancelled,
            )

    def _ensure_git_repo(
        self,
        repo_key: str,
        *,
        task_id: str = "",
        is_cancelled: Callable[[], bool] | None = None,
    ) -> Path:
        spec = COLABONE_AUDIO_EXTRACT_REPOS[repo_key]
        dst = self.repos_root / repo_key
        marker = dst / ".colabone_commit"
        commit = str(spec["commit"]).strip()
        if dst.is_dir() and not dst.is_symlink() and marker.is_file() and not marker.is_symlink():
            try:
                if marker.read_text("utf-8").strip() == commit:
                    return dst
            except OSError:
                pass
        self.repos_root.mkdir(parents=True, exist_ok=True)
        if dst.exists() or dst.is_symlink():
            if dst.is_symlink():
                dst.unlink(missing_ok=True)
            else:
                shutil.rmtree(dst, ignore_errors=True)
        env = _sanitized_env()
        try:
            self._run_setup_command(
                ["git", "clone", "--depth", "1", str(spec["repo"]), str(dst)],
                env=env,
                timeout_seconds=300.0,
                task_id=task_id,
                is_cancelled=is_cancelled,
                label=f"克隆仓库 {repo_key}",
            )
            self._run_setup_command(
                ["git", "-C", str(dst), "fetch", "--depth", "1", "origin", commit],
                env=env,
                timeout_seconds=300.0,
                task_id=task_id,
                is_cancelled=is_cancelled,
                label=f"拉取仓库提交 {repo_key}@{commit[:10]}",
            )
            self._run_setup_command(
                ["git", "-C", str(dst), "checkout", "--force", commit],
                env=env,
                timeout_seconds=60.0,
                task_id=task_id,
                is_cancelled=is_cancelled,
                label=f"检出仓库提交 {repo_key}@{commit[:10]}",
            )
            head_out = self._run_setup_command(
                ["git", "-C", str(dst), "rev-parse", "HEAD"],
                env=env,
                timeout_seconds=30.0,
                task_id=task_id,
                is_cancelled=is_cancelled,
                label=f"校验仓库提交 {repo_key}",
            )
            actual_head = next(
                (ln.strip() for ln in head_out.splitlines() if ln.strip()),
                "",
            )
            if actual_head != commit:
                raise RuntimeError(
                    f"仓库 {repo_key} 提交校验不一致：期望 {commit}，实际 {actual_head or '未知'}"
                )
            marker.write_text(commit, encoding="utf-8")
            return dst
        except BaseException:
            shutil.rmtree(dst, ignore_errors=True)
            raise

    def ensure_worker_env(
        self,
        worker_kind: str,
        *,
        task_id: str = "",
        is_cancelled: Callable[[], bool] | None = None,
        on_progress: Callable[[float, str], None] | None = None,
    ) -> tuple[Path, Path]:
        if worker_kind not in _WORKER_SPECS:
            raise ValueError(f"未知的音频提取 worker 类型：{worker_kind}")
        spec = _WORKER_SPECS[worker_kind]
        with self._get_env_lock(f"venv:{worker_kind}"):
            self.scripts_root.mkdir(parents=True, exist_ok=True)
            script_path = self.scripts_root / str(spec["script_name"])
            script_path.write_text(str(spec["body"]), encoding="utf-8")

            venv_dir = self.venvs_root / worker_kind
            py_bin = venv_dir / "bin" / "python"
            ready_marker = venv_dir / ".colabone_ready.json"
            torch_constraints = _collect_installed_torch_constraints()
            expected_sig = {
                "worker": worker_kind,
                "packages": list(spec.get("pip_packages") or []),
                "git_repos": [
                    (rk, COLABONE_AUDIO_EXTRACT_REPOS[rk]["commit"])
                    for rk in (spec.get("git_repos") or [])
                ],
                "torch_constraints": torch_constraints,
            }
            if py_bin.is_file() and ready_marker.is_file() and not ready_marker.is_symlink():
                try:
                    existing = json.loads(ready_marker.read_text("utf-8"))
                    if existing == expected_sig:
                        return py_bin, script_path
                except Exception:
                    pass

            if callable(is_cancelled) and is_cancelled():
                raise self._cancelled_error("音频提取任务已取消")
            if callable(on_progress):
                on_progress(5.0, f"首次按需初始化隔离推理环境（{worker_kind}）...")
            self.venvs_root.mkdir(parents=True, exist_ok=True)
            if ready_marker.exists() or ready_marker.is_symlink():
                ready_marker.unlink(missing_ok=True)
            env = _sanitized_env()
            created_fresh_venv = not py_bin.is_file()
            try:
                if created_fresh_venv:
                    if venv_dir.exists() or venv_dir.is_symlink():
                        if venv_dir.is_symlink():
                            venv_dir.unlink(missing_ok=True)
                        else:
                            shutil.rmtree(venv_dir, ignore_errors=True)
                    self._run_setup_command(
                        [sys.executable, "-m", "venv", "--system-site-packages", str(venv_dir)],
                        env=env,
                        timeout_seconds=300.0,
                        task_id=task_id,
                        is_cancelled=is_cancelled,
                        label=f"创建隔离虚拟环境 {worker_kind}",
                    )
                _ensure_parent_venv_pth(venv_dir)
                pkgs = list(spec.get("pip_packages") or [])
                if pkgs:
                    if callable(on_progress):
                        on_progress(15.0, f"正在安装 {worker_kind} 推理依赖包...")
                    pip_cmd = [
                        str(py_bin),
                        "-m",
                        "pip",
                        "install",
                        "--quiet",
                        "--disable-pip-version-check",
                    ]
                    if torch_constraints:
                        constraints_path = _write_torch_constraints_file(
                            self.venvs_root / f".{worker_kind}-torch-constraints.txt",
                            torch_constraints,
                        )
                        pip_cmd.extend(["-c", str(constraints_path)])
                    pip_cmd.extend(pkgs)
                    self._run_setup_command(
                        pip_cmd,
                        env=env,
                        timeout_seconds=900.0,
                        task_id=task_id,
                        is_cancelled=is_cancelled,
                        label=f"安装 {worker_kind} 推理依赖包",
                    )
                for rk in spec.get("git_repos") or []:
                    if callable(on_progress):
                        on_progress(35.0, f"正在拉取并安装 {rk} 源码仓库...")
                    repo_dir = self._ensure_git_repo(
                        rk,
                        task_id=task_id,
                        is_cancelled=is_cancelled,
                    )
                    self._run_setup_command(
                        [
                            str(py_bin),
                            "-m",
                            "pip",
                            "install",
                            "--quiet",
                            "--disable-pip-version-check",
                            "--no-build-isolation",
                            "--no-deps",
                            "-e",
                            str(repo_dir),
                        ],
                        env=env,
                        timeout_seconds=300.0,
                        task_id=task_id,
                        is_cancelled=is_cancelled,
                        label=f"安装 {rk} 源码包",
                    )
                atomic_json(ready_marker, expected_sig)
                return py_bin, script_path
            except BaseException:
                if ready_marker.exists() or ready_marker.is_symlink():
                    try:
                        ready_marker.unlink(missing_ok=True)
                    except OSError:
                        pass
                if created_fresh_venv:
                    shutil.rmtree(venv_dir, ignore_errors=True)
                raise

    def run_worker(
        self,
        worker_kind: str,
        job: dict[str, Any],
        *,
        task_id: str = "",
        is_cancelled: Callable[[], bool] | None = None,
        on_progress: Callable[[float, str], None] | None = None,
        timeout_seconds: float = 3600.0,
    ) -> dict[str, Any]:
        if callable(is_cancelled) and is_cancelled():
            raise self._cancelled_error("音频提取任务已取消")
        py_bin, script_path = self.ensure_worker_env(
            worker_kind,
            task_id=task_id,
            is_cancelled=is_cancelled,
            on_progress=on_progress,
        )
        if callable(is_cancelled) and is_cancelled():
            raise self._cancelled_error("音频提取任务已取消")
        # Refresh LRU mtime on cache directories touched by this worker kind.
        _touch_groups = {
            "audio_sep": ("audio_sep_roformer", "audio_clearvoice"),
            "audio_diar": ("audio_diar_voiceprint",),
            "audio_sam": ("audio_sam_suite", "audio_solospeech", "audio_flowsep"),
            "audio_asr": ("audio_asr_sensevoice",),
        }.get(worker_kind, ())
        for gid in _touch_groups:
            gdir = self.group_dir(gid)
            try:
                if gdir.is_dir() and not gdir.is_symlink():
                    os.utime(gdir, None)
            except OSError:
                pass
        for sub_name in ("hf_home", "torch_home"):
            cdir = self.cache_root / sub_name
            try:
                if cdir.is_dir() and not cdir.is_symlink():
                    os.utime(cdir, None)
            except OSError:
                pass
        with tempfile.TemporaryDirectory(prefix=f"co_ae_{worker_kind}_") as td:
            try:
                os.chmod(td, 0o700)
            except OSError:
                pass
            job_path = Path(td) / "job.json"
            result_path = Path(td) / "result.json"

            # Never persist HF secrets into plaintext job.json; pass strictly via subprocess env
            hf_token = str(job.get("hf_token") or "").strip()
            sanitized_job = {k: v for k, v in job.items() if k != "hf_token"}
            job_path.write_text(json.dumps(sanitized_job, ensure_ascii=False), encoding="utf-8")

            env = _sanitized_env()
            if hf_token:
                env["HF_TOKEN"] = hf_token
                env["HUGGING_FACE_HUB_TOKEN"] = hf_token
            env["HF_HOME"] = str(self.cache_root / "hf_home")
            env["TORCH_HOME"] = str(self.cache_root / "torch_home")

            proc = subprocess.Popen(
                [str(py_bin), str(script_path), "--job", str(job_path), "--result", str(result_path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=False,
                bufsize=0,
                env=env,
                start_new_session=True,
            )
            proc_key = f"{worker_kind}:{task_id or proc.pid}"
            with self._lock:
                self._active_procs[proc_key] = proc

            deadline = time.monotonic() + float(timeout_seconds)
            tail_lines: list[str] = []
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            pending_text = ""

            def _handle_line(raw: str) -> None:
                line = raw.rstrip("\r\n")
                if line:
                    tail_lines.append(line)
                    if len(tail_lines) > 40:
                        tail_lines.pop(0)
                parsed = parse_colabone_progress_line(line)
                if parsed is not None and callable(on_progress):
                    raw_pct = parsed.get("progress")
                    if (
                        isinstance(raw_pct, (int, float))
                        and not isinstance(raw_pct, bool)
                        and math.isfinite(float(raw_pct))
                    ):
                        pct = max(0.0, min(100.0, float(raw_pct)))
                        msg = str(parsed.get("message") or "")
                        on_progress(pct, msg)

            try:
                assert proc.stdout is not None
                fd = proc.stdout.fileno()
                eof = False
                while not eof:
                    if callable(is_cancelled) and is_cancelled():
                        self._terminate_proc_group(proc, force=False)
                        raise self._cancelled_error("音频提取任务已取消")
                    if time.monotonic() > deadline:
                        self._terminate_proc_group(proc, force=True)
                        raise TimeoutError(f"音频提取子进程超时（{int(timeout_seconds)} 秒）")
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
                        # Process exited; drain any remaining kernel pipe bytes non-blockingly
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
                rc = proc.wait(timeout=30)
            finally:
                with self._lock:
                    self._active_procs.pop(proc_key, None)
                if proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except Exception:
                        pass
                if proc.poll() is None:
                    self._terminate_proc_group(proc, force=True)

            if result_path.is_file():
                try:
                    data = json.loads(result_path.read_text("utf-8"))
                    if isinstance(data, dict):
                        if data.get("ok") is False and rc != 0 and not data.get("gated_required"):
                            raise RuntimeError(str(data.get("error") or "音频提取子进程执行失败"))
                        return data
                except json.JSONDecodeError:
                    pass
            if rc != 0:
                snippet = " | ".join(tail_lines[-5:])
                raise RuntimeError(f"音频提取子进程退出异常（code={rc}）：{snippet}")
            return {"ok": True}
