"""TTS isolation and installation checks, using only local packages and subprocesses."""

import importlib.metadata
import json
import os
import subprocess
import sys
import threading
import types
import venv
import zipfile
from pathlib import Path

import pytest

from server import tts_engines, tts_environment
from server.runtime import ColabOneCancelledError, ColabOneTask
from server.tts_environment import (
    COLABONE_TTS_ENV_VERSION,
    COLABONE_TTS_LOAD_CHECK,
    ColabOneSharedDistribution,
    colabone_collect_shared_torch,
    colabone_link_shared_torch,
    colabone_seed_pip,
)


def colabone_distribution(root, name, code="", requires=()):
    package = name.replace("-", "_")
    paths = {f"{package}/__init__.py": code}
    meta = f"{package}-1.0.dist-info"
    paths[f"{meta}/METADATA"] = (
        f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n"
        + "".join(f"Requires-Dist: {req}\n" for req in requires)
    )
    paths[f"{meta}/WHEEL"] = "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    paths[f"{meta}/RECORD"] = "".join(f"{path},,\n" for path in [*paths, f"{meta}/RECORD"])
    for path, content in paths.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return ColabOneSharedDistribution(name, "1.0", root.resolve(), tuple(paths))


@pytest.fixture
def colabone_venv(tmp_path):
    root = tmp_path / "isolated"
    venv.EnvBuilder(with_pip=False).create(root)
    python = tts_engines._find_venv_python_on_disk(root)
    assert python is not None
    child_site = tts_engines._find_venv_site_packages_dir(root)
    colabone_seed_pip(child_site)
    return root, python, child_site


def colabone_run(python, *args):
    return subprocess.run(
        [str(python), *map(str, args)], capture_output=True, text=True,
        stdin=subprocess.DEVNULL, timeout=45, env=tts_engines._sanitized_tts_env(),
    )


def test_real_venv_shares_only_selected_files_and_resolves_local_dependencies(
    tmp_path, colabone_venv
):
    root, python, child_site = colabone_venv
    host = tmp_path / "host"
    torch = colabone_distribution(host, "torch", "value = 42\n", ["colabone-dep==1.0"])
    colabone_distribution(host, "colabone-host-only", "raise AssertionError('host leak')\n")
    (host / "host_hook.pth").write_text("import nonexistent_host_hook\n")
    colabone_link_shared_torch(child_site, [torch])
    # Metadata is private; only selected package files reference the shared stack.
    assert not (child_site / "torch-1.0.dist-info/METADATA").is_symlink()
    assert (child_site / "torch/__init__.py").is_symlink()
    assert not (child_site / "host_hook.pth").exists()
    result = colabone_run(python, "-c", "import torch, importlib.util; assert torch.value == 42; "
                          "assert importlib.util.find_spec('colabone_host_only') is None")
    assert result.returncode == 0, result.stderr
    result = colabone_run(python, "-m", "pip", "check")
    assert result.returncode != 0
    assert "colabone-dep" in result.stdout

    # Install a wheel from disk only, proving pip sees shared metadata and can
    # satisfy its pure-Python dependencies without inheriting the host packages.
    dep = colabone_distribution(tmp_path / "wheel-source", "colabone-dep")
    wheel = tmp_path / "colabone_dep-1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path in dep.files:
            archive.write(dep.root / path, path)
    result = colabone_run(python, "-m", "pip", "install", "--no-index", "--disable-pip-version-check", wheel)
    assert result.returncode == 0, result.stdout + result.stderr
    assert colabone_run(python, "-m", "pip", "check").returncode == 0
    # Breaking a local dependency fails pip check while host metadata is unchanged.
    metadata = child_site / "colabone_dep-1.0.dist-info/METADATA"
    metadata.write_text(metadata.read_text().replace("Version: 1.0", "Version: 2.0"))
    metadata.parent.rename(child_site / "colabone_dep-2.0.dist-info")
    assert colabone_run(python, "-m", "pip", "check").returncode != 0
    assert "colabone-dep==1.0" in (host / "torch-1.0.dist-info/METADATA").read_text()


def test_shared_namespace_does_not_expose_unselected_host_files(tmp_path):
    host, child = tmp_path / "host", tmp_path / "child"
    (host / "nvidia/cublas").mkdir(parents=True)
    (host / "nvidia/cublas/lib.so").write_bytes(b"cuda")
    (host / "nvidia/other.py").write_text("secret = 1")
    child.mkdir()
    dist = ColabOneSharedDistribution("nvidia-cublas-cu13", "1", host, ("nvidia/cublas/lib.so",))
    colabone_link_shared_torch(child, [dist])
    assert not (child / "nvidia").is_symlink()
    assert not (child / "nvidia/other.py").exists()
    assert (child / "nvidia/cublas/lib.so").read_bytes() == b"cuda"
    # A redirected destination must never write or remove anything in the host.
    other = tmp_path / "redirected"
    other.mkdir()
    (other / "nvidia").symlink_to(host / "nvidia", target_is_directory=True)
    with pytest.raises(ValueError, match="符号链接"):
        colabone_link_shared_torch(other, [dist])
    assert (host / "nvidia/other.py").exists()


def test_shared_stack_collection_excludes_host_python_packages(tmp_path, monkeypatch):
    for name in ("torch", "torchaudio", "nvidia-cublas-cu13", "transformers", "protobuf", "gcsfs"):
        colabone_distribution(tmp_path, name)
    distributions = list(importlib.metadata.distributions(path=[str(tmp_path)]))
    monkeypatch.setattr(tts_environment.importlib.metadata, "distributions", lambda: iter(distributions))
    shared = colabone_collect_shared_torch()
    assert {dist.name for dist in shared} == {"torch", "torchaudio", "nvidia-cublas-cu13"}
    monkeypatch.setattr(tts_environment.importlib.metadata, "distributions", lambda: iter(()))
    with pytest.raises(RuntimeError, match="PyTorch"):
        colabone_collect_shared_torch()


@pytest.fixture
def colabone_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(tts_engines, "colabone_collect_shared_torch", lambda **kw: [])
    runtime = types.SimpleNamespace(root=tmp_path / "runtime", stopping=threading.Event())
    engine = {"id": "voxcpm2", "name": "VoxCPM2", "pip_packages": ["voxcpm", "soundfile"]}
    calls = []
    failure = {"stage": ""}

    def command(args, **kwargs):
        calls.append((args, kwargs))
        if args[1:3] == ["-m", "venv"]:
            root = Path(args[-1])
            (root / "bin").mkdir(parents=True)
            (root / "bin/python").touch()
            (root / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
        is_check = args[1:4] == ["-m", "pip", "check"]
        is_load = len(args) > 1 and args[1].endswith(".colabone-load-check.py")
        if is_check or is_load:
            assert kwargs["env"]["HF_HUB_OFFLINE"] == "1"
            assert kwargs["env"]["CUDA_VISIBLE_DEVICES"] == ""
            assert "HF_TOKEN" not in kwargs["env"]
        if (is_check and failure["stage"] == "check") or (is_load and failure["stage"] == "load"):
            raise RuntimeError("incompatible dependency or missing loader")
        if is_load and failure["stage"] == "cancel":
            raise ColabOneCancelledError("cancelled")

    runner = tts_engines.ColabOneRemoteTtsRunner(runtime, {"voxcpm2": engine}, run_cmd_fn=command)
    return runner, engine, calls, failure


def test_install_checks_precede_ready_and_cached_environment_checks_once(colabone_setup):
    runner, engine, calls, _ = colabone_setup
    task = ColabOneTask("tts", "test")
    env = runner.ensure_engine_env(task, engine)
    commands = [args for args, _ in calls]
    assert commands[0] == [sys.executable, "-m", "venv", "--without-pip", str(env / ".venv")]
    assert commands[-2][1:] == ["-m", "pip", "check"]
    assert commands[-1][1].endswith(".colabone-load-check.py")
    assert json.loads((env / ".ready.json").read_text())["venv_mode"] == COLABONE_TTS_ENV_VERSION
    constraints = (env / ".colabone-torch-constraints.txt").read_text()
    assert "transformers==4.57.6" in constraints and "huggingface-hub==0.36.2" in constraints
    calls.clear()
    runner.ensure_engine_env(task, engine)
    assert not calls
    # A new service process verifies the cached environment again without pip install.
    runner._checked_envs.clear()
    runner.ensure_engine_env(task, engine)
    assert len(calls) == 2


@pytest.mark.parametrize("stage", ["check", "load", "cancel"])
def test_failed_install_never_becomes_ready_and_retry_rebuilds(colabone_setup, stage):
    runner, engine, calls, failure = colabone_setup
    failure["stage"] = stage
    task = ColabOneTask("tts", "test")
    expected = ColabOneCancelledError if stage == "cancel" else RuntimeError
    with pytest.raises(expected):
        runner.ensure_engine_env(task, engine)
    env = runner.engines_dir / "voxcpm2"
    assert not (env / ".ready.json").exists()
    assert not runner._checked_envs
    partial = env / ".venv/partial-install"
    partial.touch()
    failure["stage"] = ""
    runner.ensure_engine_env(task, engine)
    assert not partial.exists()
    assert (env / ".ready.json").exists()


def test_legacy_environment_migration_preserves_weights_and_failed_cache_is_invalidated(colabone_setup):
    runner, engine, calls, failure = colabone_setup
    task = ColabOneTask("tts", "test")
    env = runner.ensure_engine_env(task, engine)
    legacy = env / ".venv/legacy.pth"
    legacy.write_text("/host/site-packages\n")
    weights = env / "weights.safetensors"
    weights.write_bytes(b"cached weights")
    marker = env / ".ready.json"
    payload = json.loads(marker.read_text())
    payload["venv_mode"] = "system-site-packages"
    marker.write_text(json.dumps(payload))
    calls.clear()
    runner.ensure_engine_env(task, engine)
    assert not legacy.exists()
    assert weights.read_bytes() == b"cached weights"
    assert calls[0][0][1:3] == ["-m", "venv"]
    runner._checked_envs.clear()
    failure["stage"] = "load"
    with pytest.raises(RuntimeError, match="加载检查失败"):
        runner.ensure_engine_env(task, engine)
    assert not marker.exists()


def test_tts_setup_ignores_host_package_overrides(monkeypatch):
    for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_CONSTRAINT", "PIP_INDEX_URL", "HF_TOKEN"):
        monkeypatch.setenv(key, "untrusted-parent-value")
    env = tts_engines._sanitized_tts_env()
    assert env["PYTHONNOUSERSITE"] == "1"
    assert env["PIP_CONFIG_FILE"] == os.devnull
    assert all(key not in env for key in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_CONSTRAINT", "PIP_INDEX_URL", "HF_TOKEN"))


@pytest.mark.parametrize("mode", ["success", "import_error", "network", "abi_error"])
def test_load_probe_imports_engine_without_loading_weights(tmp_path, colabone_venv, mode):
    _, python, _ = colabone_venv
    source = tmp_path / "source"
    source.mkdir()
    modules = {
        "numpy.py": "float32 = 'float32'\nclass ColabOneArray(list):\n def sum(self): return sum(self)\ndef zeros(n, dtype): return ColabOneArray([0.0]*n)\n",
        "torch.py": "def from_numpy(data): return data\n",
        "torchaudio.py": "",
        "soundfile.py": "def write(file, data, rate, format): file.write(b'wav')\ndef read(file): return ([], 16000)\n",
        "huggingface_hub.py": "def snapshot_download(*a, **kw): raise AssertionError('weights must not load')\n",
        "transformers.py": "AutoModel = AutoTokenizer = object\n",
        "voxcpm.py": "class VoxCPM:\n @classmethod\n def from_pretrained(cls, *a, **kw): raise AssertionError('weights must not load')\n",
    }
    if mode == "import_error":
        modules["voxcpm.py"] = "import colabone_missing_engine_dependency\n"
    elif mode == "network":
        modules["voxcpm.py"] = "import socket\nsocket.create_connection(('127.0.0.1', 9))\n"
    elif mode == "abi_error":
        modules["torch.py"] = "def from_numpy(data): raise RuntimeError('incompatible NumPy ABI')\n"
    for name, code in modules.items():
        (source / name).write_text(code)
    probe = tmp_path / "load-check.py"
    probe.write_text(tts_engines._WORKER_COMMON_HEADER + COLABONE_TTS_LOAD_CHECK)
    report = tmp_path / "installed.json"
    result = colabone_run(python, probe, "voxcpm2", source, report)
    if mode == "success":
        assert result.returncode == 0, result.stderr
        assert json.loads(report.read_text())["engine_id"] == "voxcpm2"
    else:
        assert result.returncode != 0
        assert not report.exists()
        expected = {"import_error": "colabone_missing_engine_dependency",
                    "network": "must remain offline", "abi_error": "incompatible NumPy ABI"}
        assert expected[mode] in result.stderr
