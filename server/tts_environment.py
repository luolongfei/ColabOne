"""Isolated TTS environments that share only the installed CUDA/PyTorch stack."""

from __future__ import annotations

import importlib.metadata
import re
import shutil
from dataclasses import dataclass
from pathlib import Path


COLABONE_TTS_ENV_VERSION = "isolated-torch-v1"
COLABONE_TTS_SHARED_PACKAGES = frozenset(
    {"torch", "torchaudio", "torchvision", "triton", "pytorch-triton"}
)
# Pins follow successful VoxCPM2, IndexTTS and Drama 3 synthesis diagnostics.
# Fish variants share source requirements; Transformers 4/5 engines stay separate.
COLABONE_TTS_COMPATIBILITY_CONSTRAINTS = {
    "voxcpm2": ("voxcpm==2.0.3", "transformers==4.57.6", "huggingface-hub==0.36.2"),
    "indextts2": ("transformers==4.52.1", "huggingface-hub==0.36.2"),
    "fish_drama3": ("transformers==5.19.0", "huggingface-hub==1.33.0"),
    "fish_s2_pro": ("transformers==5.19.0", "huggingface-hub==1.33.0"),
}


@dataclass(frozen=True)
class ColabOneSharedDistribution:
    name: str
    version: str
    root: Path
    files: tuple[str, ...]

    def fingerprint(self) -> dict[str, str]:
        return {"name": self.name, "version": self.version, "root": str(self.root)}


def colabone_collect_shared_torch(*, required: bool = True) -> list[ColabOneSharedDistribution]:
    """Read package metadata without importing torch or initializing a CUDA device."""
    shared: dict[str, ColabOneSharedDistribution] = {}
    for dist in importlib.metadata.distributions():
        name = re.sub(r"[-_.]+", "-", str(dist.metadata.get("Name") or "")).lower()
        if not (name in COLABONE_TTS_SHARED_PACKAGES or name.startswith(("nvidia-", "cuda-"))):
            continue
        if name in shared:
            continue
        files = tuple(str(path) for path in (dist.files or ()))
        if not files:
            raise RuntimeError(f"无法安全复用 {name}：安装包缺少文件清单")
        shared[name] = ColabOneSharedDistribution(
            name, dist.version, Path(dist.locate_file("")).resolve(), files
        )
    if required and not {"torch", "torchaudio"}.issubset(shared):
        raise RuntimeError("远端缺少已安装的 PyTorch/torchaudio，请先准备 CUDA 运行环境")
    return [shared[name] for name in sorted(shared)]


def colabone_link_shared_torch(
    child_site: Path, shared: list[ColabOneSharedDistribution], *, copy_files: bool = False
) -> None:
    """Link only files owned by the selected distributions, never a host search path.

    Namespace directories remain local so another CUDA distribution cannot expose
    unrelated host packages. Metadata is copied; pip can never edit host metadata.
    Scripts outside site-packages and executable .pth files are not inherited.
    """
    if child_site.is_symlink() or not child_site.is_dir():
        raise ValueError("TTS 虚拟环境 site-packages 目录无效")
    for dist in shared:
        for raw in dist.files:
            rel = Path(raw)
            if rel.is_absolute() or ".." in rel.parts or "\\" in raw:
                continue
            if not rel.parts or "__pycache__" in rel.parts or rel.suffix in {".pyc", ".pth"}:
                continue
            source = dist.root / rel
            if not source.is_file():
                raise RuntimeError(f"共享运行库文件缺失：{dist.name}/{rel.as_posix()}")
            target = child_site / rel
            parent = child_site
            for part in rel.parts[:-1]:
                parent = parent / part
                if parent.is_symlink():
                    raise ValueError("TTS 共享运行库目标目录不能是符号链接")
                parent.mkdir(exist_ok=True)
            if target.is_symlink():
                if target.resolve() == source.resolve():
                    continue
                raise ValueError("TTS 共享运行库存在不匹配的符号链接")
            if target.exists():
                if target.is_file() and target.read_bytes() == source.read_bytes():
                    continue
                raise ValueError(f"TTS 共享运行库文件冲突：{rel.as_posix()}")
            if copy_files or rel.parts[0].endswith((".dist-info", ".egg-info")):
                shutil.copyfile(source, target)
            else:
                target.symlink_to(source)


def colabone_seed_pip(child_site: Path) -> None:
    """Copy the host's pip tooling only; Colab/uv Python may omit ensurepip."""
    try:
        dist = importlib.metadata.distribution("pip")
    except importlib.metadata.PackageNotFoundError as exc:
        raise RuntimeError("远端缺少 pip，无法初始化 TTS 隔离环境安装工具") from exc
    if not dist.files:
        raise RuntimeError("远端 pip 安装缺少文件清单")
    colabone_link_shared_torch(child_site, [ColabOneSharedDistribution(
        "pip", dist.version, Path(dist.locate_file("")).resolve(),
        tuple(str(path) for path in dist.files),
    )], copy_files=True)


# Executed after the worker header, which installs the same backend and audio
# compatibility patches as inference. Imports do not download or load weights.
COLABONE_TTS_LOAD_CHECK = r'''
import importlib
import importlib.metadata
import site
import re

def colabone_block_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("TTS installation load check must remain offline")

sys.addaudithook(colabone_block_network)
venv_root = Path(sys.prefix).resolve()
config = (venv_root / "pyvenv.cfg").read_text(encoding="utf-8").lower()
if re.search(r"include-system-site-packages\s*=\s*true", config) or site.ENABLE_USER_SITE:
    raise RuntimeError("TTS environment must not inherit host or user packages")
for entry in sys.path:
    path = Path(entry).resolve()
    if path.name in {"site-packages", "dist-packages"} and not path.is_relative_to(venv_root):
        raise RuntimeError("Host package search path leaked into TTS environment")
engine_id, source_dir = sys.argv[1:3]
if source_dir:
    sys.path.insert(0, source_dir)
_disable_non_torch_backends()
import torch
import torchaudio
import numpy as np
import soundfile as sf
from huggingface_hub import snapshot_download
from transformers import AutoModel, AutoTokenizer

# Exercise the CPU tensor/NumPy bridge and libsndfile ABI, without reserving VRAM.
if float(torch.from_numpy(np.zeros(1, dtype=np.float32)).sum()) != 0.0:
    raise RuntimeError("PyTorch/NumPy ABI check failed")
audio = io.BytesIO()
sf.write(audio, np.zeros(16, dtype=np.float32), 16000, format="WAV")
audio.seek(0)
if sf.read(audio)[1] != 16000:
    raise RuntimeError("soundfile load check failed")
_patch_torchaudio_load_soundfile()

if engine_id == "voxcpm2":
    from voxcpm import VoxCPM
    if not callable(VoxCPM.from_pretrained):
        raise RuntimeError("VoxCPM loader is unavailable")
elif engine_id == "qwen3_tts":
    from qwen_tts import Qwen3TTSModel
    if not callable(Qwen3TTSModel.from_pretrained):
        raise RuntimeError("Qwen3 TTS loader is unavailable")
elif engine_id == "indextts2":
    # Fall back only when the entry module itself is absent. A broken dependency
    # inside an existing module must fail the check instead of selecting old code.
    for name, symbol in (("indextts.infer_v2_5", "IndexTTS2"),
                         ("indextts.infer_v2", "IndexTTS2"),
                         ("indextts.infer", "IndexTTS")):
        if importlib.util.find_spec(name) is not None:
            getattr(importlib.import_module(name), symbol)
            break
    else:
        raise ImportError("IndexTTS inference entrypoint is unavailable")
elif engine_id in {"fish_drama3", "fish_s2_pro"}:
    from fish_speech.inference_engine import TTSInferenceEngine
    from fish_speech.models.text2semantic.inference import launch_thread_safe_queue
    from fish_speech.utils.schema import ServeReferenceAudio, ServeTTSRequest
    if engine_id == "fish_s2_pro":
        from fish_speech.models.dac.inference import load_model
    else:
        from fish_speech.models.text2semantic.inference import load_codec_model
elif engine_id == "breeze_tts2":
    from breeze_infer.runtime import load_runtime, resolve_device, set_all_seeds
    from breeze_infer.templates import get_template, prepare_inputs, select_template_name
    from models.fast_streaming import FastBreezeStreamingRuntime, FastStreamingConfig
elif engine_id == "ming_3_tts":
    from ming_tiny import MingTinyTTS
elif engine_id == "moss_tts_v1_5":
    # MOSS uses model-repository code at synthesis time; check its local loader
    # dependencies here, without fetching the model repository or weights.
    from transformers import AutoProcessor
    import accelerate, einops, tiktoken, librosa, scipy, yaml, orjson
else:
    raise ValueError("Unsupported TTS load check: " + engine_id)
Path(sys.argv[3]).write_text(json.dumps({
    "engine_id": engine_id,
    "packages": {dist.metadata["Name"]: dist.version
                 for dist in importlib.metadata.distributions()},
}, sort_keys=True, indent=2), encoding="utf-8")
print("[colabone-tts] installation load check passed: " + engine_id, flush=True)
'''
