"""Reproducible remote provisioning for the separate Avatar-Mini environment."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

from common.files import atomic_json
from server.avatar_mini_patch import COLABONE_BASE, COLABONE_FILES, COLABONE_SGLANG_REVISION, colabone_patch_checkout

COLABONE_AVATAR_WEIGHTS = "7c4b7ba85b3d9fad8e88eb46010ab4bd595ecaf6"
COLABONE_AVATAR_T5 = "b72b180286acafe42287e8287684dd49e0a7b846"
COLABONE_AVATAR_SAGE = "eb615cf6cf4d221338033340ee2de1c37fbdba4a"


def colabone_encoder_index(index: dict) -> dict:
    """Keep complete encoder tensors and their original shard names only."""
    mapping = index.get("weight_map", {})
    selected = {name: shard for name, shard in mapping.items()
                if name.startswith(("encoder.", "model.encoder.", "shared.", "model.shared."))}
    if not selected or not any("layers." in name for name in selected):
        raise ValueError("T5Gemma checkpoint has no recognized encoder tensors")
    if not all(isinstance(shard, str) and re.fullmatch(r"[A-Za-z0-9_.-]+\.safetensors", shard)
               for shard in selected.values()):
        raise ValueError("Invalid T5Gemma shard filename")
    # The original total_size includes the unused decoder; omit stale metadata.
    return {"metadata": {}, "weight_map": selected}


def ensure_colabone_avatar_mini(manager, task, *, hf_token=""):
    from server.live_studio import _ensure_safe_dir, _sanitized_live_provision_env, _task_update
    root = manager.root
    env_dir = root / "live-envs/avatar_mini"
    model = root / "cache/live-studio/avatar_mini"
    for path in (env_dir, model):
        _ensure_safe_dir(path, "Avatar-Mini 实验运行目录")
    constraints = Path(__file__).resolve().parents[1] / "catalog/avatar_mini_constraints.txt"
    fingerprint = {"engine_id": "avatar_mini", "source": COLABONE_SGLANG_REVISION,
        "weights": COLABONE_AVATAR_WEIGHTS, "t5": COLABONE_AVATAR_T5,
        "sage": COLABONE_AVATAR_SAGE,
        "constraints": hashlib.sha256(constraints.read_bytes()).hexdigest(),
        "patch": hashlib.sha256(Path(__file__).with_name("avatar_mini_patch.py").read_bytes()).hexdigest(),
        "version": 1}
    ready = env_dir / ".ready.json"
    installing = env_dir / ".installing"
    weights_ready = model / ".visual-ready.json"
    venv = env_dir / ".venv"
    source = env_dir / "source"
    sage = env_dir / "sage"
    py = venv / "bin/python"
    for path in (ready, installing, weights_ready, venv, source, sage):
        if path.is_symlink():
            raise ValueError("Avatar-Mini runtime paths cannot be symlinks")
    if ready.is_file() and weights_ready.is_file() and py.is_file() and not installing.exists():
        try:
            saved = json.loads(weights_ready.read_text())
            files = saved["files"]
            if (json.loads(ready.read_text()) == fingerprint and saved["fingerprint"] == fingerprint
                    and files and all(not Path(n).is_absolute() and ".." not in Path(n).parts
                        and (model / n).is_file() and (model / n).stat().st_size == size
                        for n, size in files.items())):
                source_hashes = saved.get("source_files", {})
                if set(source_hashes) == {COLABONE_BASE + n for n, _ in COLABONE_FILES.values()} and all(
                        not Path(n).is_absolute() and ".." not in Path(n).parts
                        and not (source / n).is_symlink() and (source / n).is_file()
                        and hashlib.sha256((source / n).read_bytes()).hexdigest() == digest
                        for n, digest in source_hashes.items()):
                    return py, model
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    env = _sanitized_live_provision_env()
    env.update(UV_NO_CACHE="1", SGLANG_BUILD_RUST_EXTS="none",
               HF_XET_CHUNK_CACHE_SIZE_BYTES="0", TOKENIZERS_PARALLELISM="false")

    def run(command, label, timeout=1200, extra_env=None):
        manager._run_provision_command(command, task, env=extra_env or env,
            timeout=timeout, secret_to_scrub=hf_token, stage_label=label)

    def checkout(repo, commit, target):
        # Extract only the fixed source archive, including its license notices.
        script = """import pathlib,sys,tempfile,urllib.request,tarfile,shutil
target=pathlib.Path(sys.argv[1])
with tempfile.TemporaryDirectory(prefix='source-',dir=target.parent) as temp:
 archive=pathlib.Path(temp)/'source.tar.gz'
 urllib.request.urlretrieve(sys.argv[2],archive)
 with tarfile.open(archive) as tf:
  prefix=tf.getmembers()[0].name
  tf.extractall(pathlib.Path(temp)/'unpacked',filter='data')
 extracted=pathlib.Path(temp)/'unpacked'/prefix
 if target.exists(): shutil.rmtree(target)
 shutil.move(str(extracted),str(target))
"""
        run([str(py), "-c", script, str(target),
             f"https://api.github.com/repos/{repo}/tarball/{commit}"], "Avatar-Mini 固定源码", 600)

    _task_update(task, progress=.43, message="正在准备 Avatar-Mini 独立实验环境", monotonic_progress=True)
    installing.write_text("installing", encoding="utf-8")
    uv = shutil.which("uv")
    if uv:
        uv_command = [uv]
    else:
        bootstrap = root / "live-envs/.uv-bootstrap"
        _ensure_safe_dir(bootstrap, "安装工具目录")
        run([sys.executable, "-m", "pip", "install", "--no-input", "--target", str(bootstrap), "uv>=0.7,<1"],
            "Avatar-Mini 安装工具", 300)
        env["PYTHONPATH"] = str(bootstrap)
        uv_command = [sys.executable, "-m", "uv"]
    # Reuse downloaded weights, but never reuse a half-installed interpreter.
    if venv.exists():
        shutil.rmtree(venv)
    run([*uv_command, "venv", "--python", "3.12", str(venv)], "Avatar-Mini Python 3.12", 600)
    checkout("niehen6174/sglang", COLABONE_SGLANG_REVISION, source)
    colabone_patch_checkout(source)
    run([*uv_command, "pip", "install", "--python", str(py), "--prerelease=allow",
         "-c", str(constraints), "-e", str(source / "python") + "[diffusion]", "pynvml"],
        "Avatar-Mini SGLang 与 CUDA 依赖", 1800)
    checkout("thu-ml/SageAttention", COLABONE_AVATAR_SAGE, sage)
    setup = sage / "setup.py"
    setup.write_text(setup.read_text().replace("c++17", "c++20"))
    build_env = dict(env, PATH=str(venv / "bin") + ":" + env.get("PATH", ""),
                     MAX_JOBS="4", TORCH_CUDA_ARCH_LIST="12.0")
    run([*uv_command, "pip", "install", "--python", str(py), "--no-build-isolation",
         "-c", str(constraints), str(sage)], "Avatar-Mini SageAttention SM120", 1200, build_env)

    def download(repo, revision, target, patterns):
        manager._download_hf_repo_with_progress(task, repo_id=repo, revision=revision,
            label="Avatar-Mini " + target.name, comp_id="avatar_mini", local_dir=target,
            venv_python=py, hf_token=hf_token, allow_patterns=patterns, progress_range=(.55, .78))

    download("GensPI/Vidu-S3", COLABONE_AVATAR_WEIGHTS, model,
        ["model_index.json", "*.json", "avatar-mini/backbone/quantized/*", "refiner/avatar/quantized/*",
         "lightvae/*", "audio_vae/*", "LICENSE*", "NOTICE*"])
    text = model / "local/text_encoder"
    download("google/t5gemma-9b-9b-prefixlm-it", COLABONE_AVATAR_T5, text,
             ["*.json", "*.model", "*.txt", "LICENSE*", "NOTICE*"])
    index_path = text / "model.safetensors.index.json"
    index = colabone_encoder_index(json.loads(index_path.read_text()))
    download("google/t5gemma-9b-9b-prefixlm-it", COLABONE_AVATAR_T5, text,
             sorted(set(index["weight_map"].values())))
    atomic_json(index_path, index)
    download("facebook/wav2vec2-base-960h", "22aad52d435eb6dbaf354bdad9b0da84ce7d6156",
             model / "local/wav2vec", ["*.json", "model.safetensors", "LICENSE*", "NOTICE*"])
    download("Wan-AI/Wan2.2-TI2V-5B", "921dbaf3f1674a56f47e83fb80a34bac8a8f203e",
             model / "local/video_vae", ["Wan2.2_VAE.pth", "LICENSE*", "NOTICE*"])
    files = {p.relative_to(model).as_posix(): p.stat().st_size for p in model.rglob("*")
             if p.is_file() and ".cache" not in p.relative_to(model).parts
             and p.suffix in (".json", ".safetensors", ".bin", ".pth", ".model")
             and p.name != ".visual-ready.json"}
    if not any(size > 1000000 for size in files.values()):
        raise RuntimeError("Avatar-Mini download produced no model weights")
    source_hashes = {COLABONE_BASE + relative: hashlib.sha256((source / COLABONE_BASE / relative).read_bytes()).hexdigest()
                     for relative, _ in COLABONE_FILES.values()}
    atomic_json(weights_ready, {"fingerprint": fingerprint, "files": files, "source_files": source_hashes})
    atomic_json(model / ".colabone_ready", {"repo": "GensPI/Vidu-S3", "revision": COLABONE_AVATAR_WEIGHTS})
    atomic_json(ready, fingerprint)
    installing.unlink()
    return py, model
