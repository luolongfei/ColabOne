#!/usr/bin/env python3
"""Clean-worktree local pre-release verification gate for ColabOne.

Eliminates the verification gap between local development and GitHub Actions
release.yml by validating an exact detached git worktree of HEAD (never a
dirty working tree) with:
  1. Full offline checks (`tools/install.py --check --scope full`)
  2. Local Playwright UI regression E2E (with automatic browser version sync)
  3. Native Windows `go test ./...` on WSL2 hosts via NTFS-staged WSL interop

On success, writes a tamper-evident receipt keyed by (head_sha, tree_sha) into
the repository Git common directory so `prepare_release.py` can enforce the
gate deterministically before bumping versions or tagging.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Iterator


COLABONE_REPO_ROOT = Path(__file__).resolve().parents[1]
COLABONE_PREFLIGHT_SCHEMA_VERSION = 1
COLABONE_PREFLIGHT_RECEIPT_FILENAME = "colabone-release-preflight.json"
COLABONE_RELEASE_SECRET_ENV_KEYS = frozenset(
    {
        "MYGO_UPDATER_PRIVATE_KEY",
        "GH_TOKEN",
        "GITHUB_TOKEN",
    }
)

_SEMVER_TAG_RE = re.compile(
    r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-((?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*))*))?$"
)

# File prefixes / exact paths that affect mock-backend Playwright UI E2E tests.
COLABONE_E2E_TRIGGER_PREFIXES = (
    "frontend/",
    "console/resources/",
    ".github/workflows/",
)
COLABONE_E2E_TRIGGER_FILES = frozenset(
    {
        "console/mygo.json",
        "tools/install.py",
        "tools/release_preflight.py",
    }
)

# File prefixes / exact paths that affect native Windows Go tests.
COLABONE_WINDOWS_GO_TRIGGER_PREFIXES = (
    "console/",
    "server/",
    "common/",
    "catalog/",
    "third_party/",
    ".github/workflows/",
)
COLABONE_WINDOWS_GO_TRIGGER_FILES = frozenset(
    {
        "tools/sync_service_bundle.py",
        "tools/release_version.py",
        "tools/release_preflight.py",
        "LICENSE",
        "NOTICE",
        "README.md",
    }
)


class ColabOnePreflightError(RuntimeError):
    """Raised when local release preflight fails or a receipt is invalid."""


@dataclass(frozen=True)
class ColabOnePreflightPlan:
    head_sha: str
    tree_sha: str
    base_tag: str | None
    scope: str
    changed_files: tuple[str, ...]
    required_checks: tuple[str, ...]
    host_os: str
    wsl: bool


def colabone_run_git(
    repo_root: Path, *args: str, check: bool = False
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or f"exit {result.returncode}"
        raise ColabOnePreflightError(f"git {' '.join(args)} failed: {detail}")
    return result


def colabone_git_common_dir(repo_root: Path) -> Path:
    result = colabone_run_git(repo_root, "rev-parse", "--git-common-dir", check=True)
    raw = Path(result.stdout.strip())
    return raw.resolve() if raw.is_absolute() else (repo_root / raw).resolve()


def colabone_receipt_path(repo_root: Path) -> Path:
    return colabone_git_common_dir(repo_root) / COLABONE_PREFLIGHT_RECEIPT_FILENAME


def colabone_resolve_ref_identity(repo_root: Path, ref: str = "HEAD") -> tuple[str, str]:
    head_sha = colabone_run_git(
        repo_root, "rev-parse", "--verify", f"{ref}^{{commit}}", check=True
    ).stdout.strip()
    tree_sha = colabone_run_git(
        repo_root, "rev-parse", "--verify", f"{ref}^{{tree}}", check=True
    ).stdout.strip()
    return head_sha, tree_sha


def _parse_semver_sort_key(
    tag: str,
) -> tuple[int, int, int, int, tuple[tuple[int, int | str], ...]] | None:
    match = _SEMVER_TAG_RE.fullmatch(tag.strip())
    if match is None:
        return None
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    pre_raw = match.group(4)
    if not pre_raw:
        return (major, minor, patch, 1, ())
    pre_key = tuple(
        (0, int(part)) if part.isdigit() else (1, part)
        for part in pre_raw.split(".")
    )
    return (major, minor, patch, 0, pre_key)


def colabone_latest_reachable_release_tag(
    repo_root: Path, ref: str = "HEAD"
) -> str | None:
    result = colabone_run_git(
        repo_root, "tag", "--merged", ref, "--list", "v*", check=False
    )
    if result.returncode != 0:
        return None
    candidates: list[
        tuple[tuple[int, int, int, int, tuple[tuple[int, int | str], ...]], str]
    ] = []
    for line in result.stdout.splitlines():
        tag = line.strip()
        key = _parse_semver_sort_key(tag)
        if key is not None:
            candidates.append((key, tag))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def colabone_list_changed_files(
    repo_root: Path, base_tag: str | None, ref: str = "HEAD"
) -> tuple[str, ...]:
    if not base_tag:
        return ()
    result = colabone_run_git(
        repo_root,
        "-c",
        "core.quotepath=false",
        "diff",
        "-z",
        "--name-only",
        f"{base_tag}..{ref}",
        check=True,
    )
    files = sorted({entry for entry in result.stdout.split("\0") if entry})
    return tuple(files)


def colabone_is_wsl_host() -> bool:
    if sys.platform != "linux":
        return False
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True
    try:
        version_text = Path("/proc/version").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return "microsoft" in version_text.lower()


def colabone_find_live_wsl_interop() -> str | None:
    if not colabone_is_wsl_host():
        return None
    cmd_exe = Path("/mnt/c/Windows/System32/cmd.exe")
    if not cmd_exe.is_file():
        return None

    candidates: list[str] = []
    current = os.environ.get("WSL_INTEROP", "").strip()
    if current:
        candidates.append(current)
    wsl_dir = Path("/run/WSL")
    if wsl_dir.is_dir():
        sockets = sorted(
            wsl_dir.glob("*_interop"),
            key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
            reverse=True,
        )
        for sock in sockets:
            s = str(sock)
            if s not in candidates:
                candidates.append(s)

    for sock in candidates:
        env = {**os.environ, "WSL_INTEROP": sock}
        try:
            probe = subprocess.run(
                [str(cmd_exe), "/c", "exit 0"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=3,
                check=False,
            )
            if probe.returncode == 0:
                return sock
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def colabone_detect_required_checks(
    changed_files: tuple[str, ...],
    *,
    base_tag: str | None,
    scope: str = "auto",
    wsl_interop_available: bool = False,
) -> tuple[str, ...]:
    if scope not in {"auto", "all"}:
        raise ColabOnePreflightError(f"unsupported preflight scope: {scope!r}")

    checks: list[str] = ["full_offline"]

    if scope == "all" or not base_tag:
        need_e2e = True
        need_win_go = True
    else:
        need_e2e = any(
            path in COLABONE_E2E_TRIGGER_FILES
            or path.startswith(COLABONE_E2E_TRIGGER_PREFIXES)
            for path in changed_files
        )
        need_win_go = any(
            path in COLABONE_WINDOWS_GO_TRIGGER_FILES
            or path.startswith(COLABONE_WINDOWS_GO_TRIGGER_PREFIXES)
            for path in changed_files
        )

    if need_e2e:
        checks.append("e2e")
    if need_win_go and wsl_interop_available:
        checks.append("windows_go_test")

    return tuple(checks)


def colabone_build_preflight_plan(
    repo_root: Path,
    *,
    ref: str = "HEAD",
    scope: str = "auto",
    wsl_interop_available: bool | None = None,
) -> ColabOnePreflightPlan:
    head_sha, tree_sha = colabone_resolve_ref_identity(repo_root, ref)
    base_tag = colabone_latest_reachable_release_tag(repo_root, ref)
    changed_files = colabone_list_changed_files(repo_root, base_tag, ref)
    is_wsl = colabone_is_wsl_host()
    if wsl_interop_available is None:
        wsl_interop_available = colabone_find_live_wsl_interop() is not None
    required_checks = colabone_detect_required_checks(
        changed_files,
        base_tag=base_tag,
        scope=scope,
        wsl_interop_available=wsl_interop_available,
    )
    return ColabOnePreflightPlan(
        head_sha=head_sha,
        tree_sha=tree_sha,
        base_tag=base_tag,
        scope=scope,
        changed_files=changed_files,
        required_checks=required_checks,
        host_os=sys.platform,
        wsl=is_wsl,
    )


def colabone_subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() not in COLABONE_RELEASE_SECRET_ENV_KEYS
    }
    if sys.platform == "linux":
        home = Path.home()
        local_bin = str(home / ".local/bin")
        cur_path = env.get("PATH", "")
        path_parts = [p for p in cur_path.split(os.pathsep) if p]
        if local_bin not in path_parts:
            env["PATH"] = os.pathsep.join([local_bin, *path_parts])
        sysroot_lib = str(home / ".local/sysroot/usr/lib/x86_64-linux-gnu")
        cur_ld = env.get("LD_LIBRARY_PATH", "")
        ld_parts = [p for p in cur_ld.split(os.pathsep) if p]
        if sysroot_lib not in ld_parts and Path(sysroot_lib).is_dir():
            env["LD_LIBRARY_PATH"] = os.pathsep.join([sysroot_lib, *ld_parts])
    if extra:
        env.update(extra)
    return env


def colabone_python_executable(repo_root: Path) -> str:
    for rel in (".venv/bin/python", ".venv/Scripts/python.exe"):
        candidate = repo_root / rel
        if candidate.is_file():
            return str(candidate)
    return sys.executable


@contextmanager
def colabone_detached_worktree(
    repo_root: Path, commit_sha: str
) -> Iterator[Path]:
    temp_root = Path(tempfile.mkdtemp(prefix="colabone-preflight-wt-"))
    worktree_dir = temp_root / "repo"
    added = False
    try:
        colabone_run_git(
            repo_root, "worktree", "add", "--detach", str(worktree_dir), commit_sha, check=True
        )
        added = True
        yield worktree_dir
    finally:
        # Unlink any symlinked node_modules before removing the worktree so no
        # platform-specific rmtree/git cleanup can ever traverse into the main repo.
        wt_nm = worktree_dir / "frontend/node_modules"
        if wt_nm.is_symlink():
            try:
                wt_nm.unlink()
            except OSError:
                pass
        if added:
            colabone_run_git(
                repo_root, "worktree", "remove", "--force", str(worktree_dir), check=False
            )
        shutil.rmtree(temp_root, ignore_errors=True)
        if added:
            colabone_run_git(repo_root, "worktree", "prune", check=False)


def _node_modules_matches_lockfile(node_modules_dir: Path, lock_path: Path) -> bool:
    """Verify node_modules/.package-lock.json matches the committed lockfile."""
    installed_lock_path = node_modules_dir / ".package-lock.json"
    if installed_lock_path.is_symlink() or not installed_lock_path.is_file():
        return False
    try:
        expected_data = json.loads(lock_path.read_text(encoding="utf-8"))
        installed_data = json.loads(installed_lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(expected_data, dict) or not isinstance(installed_data, dict):
        return False
    if (
        expected_data.get("lockfileVersion") is not None
        and installed_data.get("lockfileVersion") != expected_data.get("lockfileVersion")
    ):
        return False
    expected_pkgs = expected_data.get("packages")
    installed_pkgs = installed_data.get("packages")
    if not isinstance(expected_pkgs, dict) or not isinstance(installed_pkgs, dict):
        return False

    frontend_root = node_modules_dir.parent
    for pkg_path, inst_meta in installed_pkgs.items():
        if not pkg_path:
            continue
        exp_meta = expected_pkgs.get(pkg_path)
        if not isinstance(exp_meta, dict) or not isinstance(inst_meta, dict):
            return False
        for field in ("version", "integrity", "resolved"):
            if exp_meta.get(field) is not None and inst_meta.get(field) != exp_meta.get(field):
                return False
        if not (frontend_root / pkg_path).exists():
            return False

    for pkg_path, exp_meta in expected_pkgs.items():
        if not pkg_path or not isinstance(exp_meta, dict):
            continue
        if exp_meta.get("optional") or exp_meta.get("devOptional") or exp_meta.get("peer"):
            continue
        if pkg_path not in installed_pkgs:
            return False

    return True


def _prepare_worktree_node_modules(
    repo_root: Path, worktree_dir: Path, env: dict[str, str]
) -> None:
    main_nm = repo_root / "frontend/node_modules"
    main_lock = repo_root / "frontend/package-lock.json"
    wt_lock = worktree_dir / "frontend/package-lock.json"
    wt_nm = worktree_dir / "frontend/node_modules"
    if (
        main_nm.is_dir()
        and main_lock.is_file()
        and wt_lock.is_file()
        and main_lock.read_bytes() == wt_lock.read_bytes()
        and _node_modules_matches_lockfile(main_nm, wt_lock)
    ):
        try:
            os.symlink(main_nm, wt_nm, target_is_directory=True)
            return
        except OSError:
            # Windows hosts without Developer Mode may disallow directory symlinks;
            # fall back cleanly to `npm ci` inside the isolated worktree.
            pass
    npm = "npm.cmd" if os.name == "nt" else "npm"
    _run_step(
        [npm, "--prefix", "frontend", "ci"],
        cwd=worktree_dir,
        env=env,
        label="install frontend dependencies in preflight worktree (npm ci)",
    )


def _run_step(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    label: str,
) -> float:
    print(f"\n==> [preflight] {label}", flush=True)
    print(f"    cwd: {cwd}", flush=True)
    print(f"    cmd: {' '.join(cmd)}", flush=True)
    started = time.monotonic()
    result = subprocess.run(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        env=env,
        check=False,
    )
    elapsed = round(time.monotonic() - started, 2)
    if result.returncode != 0:
        raise ColabOnePreflightError(
            f"preflight step '{label}' failed with exit code {result.returncode} after {elapsed:.1f}s"
        )
    print(f"<== [preflight] {label} passed in {elapsed:.1f}s", flush=True)
    return elapsed


def colabone_ensure_playwright_browser(
    worktree_dir: Path, env: dict[str, str]
) -> None:
    frontend_dir = worktree_dir / "frontend"
    node_bin = "node.exe" if os.name == "nt" else "node"
    npx_bin = "npx.cmd" if os.name == "nt" else "npx"
    probe = subprocess.run(
        [
            node_bin,
            "-e",
            "const { chromium } = require('@playwright/test'); console.log(chromium.executablePath());",
        ],
        cwd=frontend_dir,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    exe_path = probe.stdout.strip().splitlines()[-1].strip() if probe.returncode == 0 and probe.stdout.strip() else ""
    if exe_path and Path(exe_path).is_file():
        return
    _run_step(
        [npx_bin, "playwright", "install", "chromium"],
        cwd=frontend_dir,
        env=env,
        label="install missing Playwright Chromium",
    )


def _resolve_wsl_windows_temp_dir(interop_sock: str) -> Path:
    cmd_exe = "/mnt/c/Windows/System32/cmd.exe"
    env = {**os.environ, "WSL_INTEROP": interop_sock}
    try:
        raw_out = subprocess.run(
            [cmd_exe, "/u", "/c", "echo %TEMP%"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=env,
            timeout=5,
            check=True,
        ).stdout
        out = raw_out.decode("utf-16-le").lstrip("\ufeff").strip("\r\n\x00 ")
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as error:
        raise ColabOnePreflightError(
            f"failed to query Windows %TEMP% via WSL interop: {error}"
        ) from error
    if not out or "%" in out:
        raise ColabOnePreflightError(f"failed to resolve Windows %TEMP%: {out!r}")
    try:
        wsl_path = subprocess.run(
            ["wslpath", "-u", out],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        raise ColabOnePreflightError(
            f"failed to convert Windows %TEMP% ({out!r}) with wslpath: {error}"
        ) from error
    target = Path(wsl_path)
    if not target.is_dir():
        raise ColabOnePreflightError(f"resolved Windows TEMP directory does not exist: {target}")
    return target


def _wsl_to_windows_path(path: Path) -> str:
    try:
        return subprocess.run(
            ["wslpath", "-w", str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as error:
        raise ColabOnePreflightError(
            f"failed to convert WSL path {path} to Windows path: {error}"
        ) from error


def _stage_windows_repo_mirror(worktree_dir: Path, stage_repo_dir: Path) -> None:
    """Mirror lightweight repository assets onto native Windows NTFS.

    Running Windows `.test.exe` with cwd on WSL2 9P (`\\wsl.localhost\\...`)
    triggers severe 9P stat/read latency whenever tests walk `server/`,
    `common/`, `catalog/`, or read `console/mygo.json`. Mirroring the small
    non-node_modules asset subset onto native Windows `%TEMP%` makes native
    Windows `go test ./...` 5x-15x faster while keeping 100% parity with CI.
    """
    stage_repo_dir.mkdir(parents=True, exist_ok=True)
    for dirname in ("server", "common", "catalog", "third_party"):
        src = worktree_dir / dirname
        if src.is_dir():
            shutil.copytree(
                src,
                stage_repo_dir / dirname,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                dirs_exist_ok=True,
            )
    for filename in ("README.md", "LICENSE", "NOTICE"):
        src = worktree_dir / filename
        if src.is_file():
            shutil.copy2(src, stage_repo_dir / filename)

    # Mirror console tree excluding heavy build/frontend directories so every Go
    # test can read relative files (mygo.json, resources, testdata, etc.) on NTFS.
    console_src = worktree_dir / "console"
    console_dst = stage_repo_dir / "console"
    if console_src.is_dir():
        shutil.copytree(
            console_src,
            console_dst,
            ignore=shutil.ignore_patterns("dist", "frontend", "__pycache__", "*.exe"),
            dirs_exist_ok=True,
        )


def colabone_run_win_exec_helper(argv: list[str]) -> int:
    """`go test -exec` helper: stage a cross-compiled Windows test binary on NTFS and execute it."""
    if not argv:
        sys.stderr.write("win-exec-helper requires a Windows test binary path\n")
        return 2
    stage_bin_dir = Path(os.environ["COLABONE_WIN_EXEC_BIN_DIR"])
    stage_repo_dir = Path(os.environ["COLABONE_WIN_EXEC_REPO_DIR"])
    win_repo_path = os.environ["COLABONE_WIN_EXEC_WIN_REPO"]
    worktree_root = Path(os.environ["COLABONE_WIN_EXEC_WORKTREE_ROOT"]).resolve()

    src_bin = Path(argv[0])
    test_args = argv[1:]
    rel_cwd = Path(".")
    try:
        rel_cwd = Path.cwd().resolve().relative_to(worktree_root)
    except ValueError:
        rel_cwd = Path("console")

    target_cwd = stage_repo_dir / rel_cwd
    target_cwd.mkdir(parents=True, exist_ok=True)
    stage_bin_dir.mkdir(parents=True, exist_ok=True)

    staged_bin = stage_bin_dir / f"{os.getpid()}-{src_bin.name}"
    shutil.copy2(src_bin, staged_bin)
    os.chmod(staged_bin, 0o755)
    try:
        child_env = dict(os.environ)
        child_env["COLABONE_ROOT"] = win_repo_path
        existing_wslenv = child_env.get("WSLENV", "")
        wslenv_parts = [p for p in existing_wslenv.split(":") if p]
        if "COLABONE_ROOT" not in wslenv_parts:
            wslenv_parts.append("COLABONE_ROOT")
        child_env["WSLENV"] = ":".join(wslenv_parts)
        proc = subprocess.run(
            [str(staged_bin), *test_args],
            cwd=target_cwd,
            stdin=subprocess.DEVNULL,
            env=child_env,
            check=False,
        )
        return proc.returncode
    finally:
        staged_bin.unlink(missing_ok=True)


def colabone_run_windows_go_tests_from_wsl(
    worktree_dir: Path,
    *,
    env: dict[str, str],
    interop_sock: str,
    python_exec: str | None = None,
    parallelism: int = 4,
) -> float:
    win_temp = _resolve_wsl_windows_temp_dir(interop_sock)
    stage_root = win_temp / f"colabone-win-gotest-{os.getpid()}-{int(time.time())}"
    stage_bin = stage_root / "bin"
    stage_repo = stage_root / "repo"
    wrapper_fd, wrapper_raw = tempfile.mkstemp(
        prefix="colabone-win-exec-", suffix=".sh"
    )
    wrapper_path = Path(wrapper_raw)
    try:
        _stage_windows_repo_mirror(worktree_dir, stage_repo)
        stage_bin.mkdir(parents=True, exist_ok=True)
        win_repo_path = _wsl_to_windows_path(stage_repo)
        helper_script = Path(__file__).resolve()
        py_exec = python_exec or colabone_python_executable(COLABONE_REPO_ROOT)
        fd_to_wrap = wrapper_fd
        wrapper_fd = -1
        with os.fdopen(fd_to_wrap, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(
                "#!/usr/bin/env bash\n"
                f"exec {shlex.quote(py_exec)} {shlex.quote(str(helper_script))} "
                '--win-exec-helper "$@"\n'
            )
        os.chmod(wrapper_path, 0o755)

        win_env = {
            **env,
            "WSL_INTEROP": interop_sock,
            "GOOS": "windows",
            "GOARCH": "amd64",
            "CGO_ENABLED": "0",
            "COLABONE_WIN_EXEC_BIN_DIR": str(stage_bin),
            "COLABONE_WIN_EXEC_REPO_DIR": str(stage_repo),
            "COLABONE_WIN_EXEC_WIN_REPO": win_repo_path,
            "COLABONE_WIN_EXEC_WORKTREE_ROOT": str(worktree_dir.resolve()),
        }
        return _run_step(
            [
                "go",
                "test",
                "-count=1",
                "-timeout=5m",
                "-p",
                str(max(1, parallelism)),
                "-exec",
                str(wrapper_path),
                "./...",
            ],
            cwd=worktree_dir / "console",
            env=win_env,
            label="native Windows go test ./... (via WSL2 NTFS-staged interop)",
        )
    finally:
        if wrapper_fd >= 0:
            os.close(wrapper_fd)
        wrapper_path.unlink(missing_ok=True)
        shutil.rmtree(stage_root, ignore_errors=True)


def colabone_write_preflight_receipt(
    repo_root: Path,
    plan: ColabOnePreflightPlan,
    checks: dict[str, dict[str, Any]],
) -> Path:
    receipt_file = colabone_receipt_path(repo_root)
    receipt_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": COLABONE_PREFLIGHT_SCHEMA_VERSION,
        "head_sha": plan.head_sha,
        "tree_sha": plan.tree_sha,
        "base_tag": plan.base_tag,
        "scope": plan.scope,
        "changed_files": list(plan.changed_files),
        "required_checks": list(plan.required_checks),
        "checks": checks,
        "host_os": plan.host_os,
        "wsl": plan.wsl,
        "completed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    tmp_fd, tmp_raw = tempfile.mkstemp(
        prefix=".colabone-release-preflight.",
        suffix=".tmp",
        dir=receipt_file.parent,
    )
    tmp_path = Path(tmp_raw)
    try:
        fd_to_wrap = tmp_fd
        tmp_fd = -1
        with os.fdopen(fd_to_wrap, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(payload, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, receipt_file)
    except BaseException:
        if tmp_fd >= 0:
            os.close(tmp_fd)
        tmp_path.unlink(missing_ok=True)
        raise
    return receipt_file


def _invalidate_matching_receipt(repo_root: Path, head_sha: str) -> None:
    receipt_file = colabone_receipt_path(repo_root)
    if not receipt_file.is_file():
        return
    try:
        data = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if isinstance(data, dict) and data.get("head_sha") == head_sha:
        receipt_file.unlink(missing_ok=True)


def colabone_verify_preflight_receipt(
    repo_root: Path,
    *,
    ref: str = "HEAD",
    wsl_interop_available: bool | None = None,
) -> dict[str, Any]:
    plan = colabone_build_preflight_plan(
        repo_root,
        ref=ref,
        scope="auto",
        wsl_interop_available=wsl_interop_available,
    )
    receipt_file = colabone_receipt_path(repo_root)
    if not receipt_file.is_file():
        raise ColabOnePreflightError(
            f"missing local release preflight receipt for {plan.head_sha[:12]} "
            f"(expected {receipt_file}); run 'python3 tools/release_preflight.py' first"
        )
    try:
        data = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ColabOnePreflightError(
            f"invalid release preflight receipt {receipt_file}: {error}"
        ) from error
    if not isinstance(data, dict) or data.get("schema_version") != COLABONE_PREFLIGHT_SCHEMA_VERSION:
        raise ColabOnePreflightError(
            f"unsupported release preflight receipt schema in {receipt_file}; "
            "re-run 'python3 tools/release_preflight.py'"
        )

    if data.get("head_sha") != plan.head_sha or data.get("tree_sha") != plan.tree_sha:
        recorded_sha = str(data.get("head_sha") or "")[:12] or "<none>"
        raise ColabOnePreflightError(
            f"stale release preflight receipt: receipt is for {recorded_sha}, "
            f"but current {ref} is {plan.head_sha[:12]}; "
            "re-run 'python3 tools/release_preflight.py'"
        )

    recorded_checks = data.get("checks")
    if not isinstance(recorded_checks, dict):
        raise ColabOnePreflightError(
            "release preflight receipt has invalid 'checks' section; "
            "re-run 'python3 tools/release_preflight.py'"
        )

    missing_or_failed = [
        name
        for name in plan.required_checks
        if not isinstance(recorded_checks.get(name), dict)
        or recorded_checks[name].get("status") != "passed"
    ]
    if missing_or_failed:
        raise ColabOnePreflightError(
            "release preflight receipt is missing required passing check(s) for "
            f"{plan.head_sha[:12]}: {', '.join(missing_or_failed)}; "
            "re-run 'python3 tools/release_preflight.py'"
        )

    return data


def colabone_run_preflight(
    repo_root: Path,
    *,
    ref: str = "HEAD",
    scope: str = "auto",
    e2e_workers: int | None = None,
    win_parallelism: int = 4,
    dry_run: bool = False,
) -> dict[str, Any]:
    interop_sock = colabone_find_live_wsl_interop()
    plan = colabone_build_preflight_plan(
        repo_root,
        ref=ref,
        scope=scope,
        wsl_interop_available=interop_sock is not None,
    )
    if dry_run:
        return {
            "dry_run": True,
            "head_sha": plan.head_sha,
            "tree_sha": plan.tree_sha,
            "base_tag": plan.base_tag,
            "scope": plan.scope,
            "changed_files": list(plan.changed_files),
            "required_checks": list(plan.required_checks),
            "host_os": plan.host_os,
            "wsl": plan.wsl,
            "receipt_path": str(colabone_receipt_path(repo_root)),
        }

    env = colabone_subprocess_env()
    py_exec = colabone_python_executable(repo_root)
    checks_summary: dict[str, dict[str, Any]] = {}

    print(
        f"ColabOne release preflight on clean worktree for {plan.head_sha[:12]} "
        f"(base_tag={plan.base_tag or 'none'}, required={', '.join(plan.required_checks)})",
        flush=True,
    )

    try:
        with colabone_detached_worktree(repo_root, plan.head_sha) as worktree_dir:
            _prepare_worktree_node_modules(repo_root, worktree_dir, env)

            # 1. Full offline checks (identical to ci.yml verify-linux).
            with tempfile.TemporaryDirectory(prefix="colabone-preflight-check-") as check_root:
                dur = _run_step(
                    [
                        py_exec,
                        "tools/install.py",
                        "--root",
                        check_root,
                        "--check",
                        "--scope",
                        "full",
                        "--pytest-reruns",
                        "1",
                    ],
                    cwd=worktree_dir,
                    env=env,
                    label="full offline checks (tools/install.py --check --scope full)",
                )
                checks_summary["full_offline"] = {
                    "status": "passed",
                    "duration_seconds": dur,
                }

            # 2. Local Playwright UI regression E2E (reusing dist built in step 1, CI=1 parity).
            if "e2e" in plan.required_checks:
                colabone_ensure_playwright_browser(worktree_dir, env)
                workers = (
                    e2e_workers
                    if e2e_workers is not None and e2e_workers > 0
                    else min(3, max(2, (os.cpu_count() or 4) // 2))
                )
                npx_bin = "npx.cmd" if os.name == "nt" else "npx"
                e2e_env = {**env, "CI": "1"}
                dur = _run_step(
                    [
                        npx_bin,
                        "playwright",
                        "test",
                        f"--workers={workers}",
                        "--reporter=dot",
                    ],
                    cwd=worktree_dir / "frontend",
                    env=e2e_env,
                    label=f"Playwright UI regression E2E (workers={workers}, CI=1 parity)",
                )
                checks_summary["e2e"] = {
                    "status": "passed",
                    "duration_seconds": dur,
                    "workers": workers,
                }
            else:
                checks_summary["e2e"] = {
                    "status": "skipped",
                    "reason": "no UI/frontend files changed since latest release tag",
                }

            # 3. Native Windows Go tests on WSL2 host via NTFS staging.
            if "windows_go_test" in plan.required_checks:
                assert interop_sock is not None
                dur = colabone_run_windows_go_tests_from_wsl(
                    worktree_dir,
                    env=env,
                    interop_sock=interop_sock,
                    python_exec=py_exec,
                    parallelism=win_parallelism,
                )
                checks_summary["windows_go_test"] = {
                    "status": "passed",
                    "duration_seconds": dur,
                }
            else:
                reason = (
                    "not a WSL2 host with Windows interop"
                    if interop_sock is None
                    else "no Go/remote bundle files changed since latest release tag"
                )
                checks_summary["windows_go_test"] = {
                    "status": "skipped",
                    "reason": reason,
                }
    except BaseException:
        _invalidate_matching_receipt(repo_root, plan.head_sha)
        raise

    receipt_file = colabone_write_preflight_receipt(repo_root, plan, checks_summary)
    return {
        "dry_run": False,
        "head_sha": plan.head_sha,
        "tree_sha": plan.tree_sha,
        "base_tag": plan.base_tag,
        "scope": plan.scope,
        "changed_files": list(plan.changed_files),
        "required_checks": list(plan.required_checks),
        "checks": checks_summary,
        "receipt_path": str(receipt_file),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Run isolated local pre-release checks on a clean detached git worktree "
            "and write a verified receipt for prepare_release.py."
        )
    )
    parser.add_argument(
        "--repo-root",
        default=str(COLABONE_REPO_ROOT),
        help="ColabOne repository root directory.",
    )
    parser.add_argument(
        "--ref",
        default="HEAD",
        help="Git ref or commit SHA to verify (defaults to HEAD).",
    )
    parser.add_argument(
        "--scope",
        choices=("auto", "all"),
        default="auto",
        help=(
            "'auto' always runs full offline checks and adds Playwright E2E / "
            "WSL Windows go test whenever relevant paths changed since the latest "
            "release tag; 'all' forces every supported check unconditionally."
        ),
    )
    parser.add_argument(
        "--e2e-workers",
        type=int,
        default=0,
        help="Override Playwright worker count (default: min(3, max(2, cpus/2))).",
    )
    parser.add_argument(
        "--win-parallelism",
        type=int,
        default=4,
        help="Override Go -p parallelism for WSL2 Windows go test (default: 4).",
    )
    parser.add_argument(
        "--verify-receipt",
        action="store_true",
        help="Only verify that a valid passing receipt already exists for --ref.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the resolved preflight plan without running checks.",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print machine-readable JSON summary.",
    )
    parser.add_argument(
        "--win-exec-helper",
        nargs=argparse.REMAINDER,
        default=None,
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # Bypass argparse completely for `--win-exec-helper` so arbitrary test flags
    # (including flags like `--json` or `--ref`) are forwarded verbatim.
    if raw_argv and raw_argv[0] == "--win-exec-helper":
        return colabone_run_win_exec_helper(raw_argv[1:])

    args = parse_args(raw_argv)
    if args.win_exec_helper is not None:
        return colabone_run_win_exec_helper(args.win_exec_helper)

    repo_root = Path(args.repo_root).resolve()
    try:
        if args.verify_receipt:
            receipt = colabone_verify_preflight_receipt(repo_root, ref=args.ref)
            if args.json_output:
                print(json.dumps(receipt))
            else:
                print(
                    f"Preflight receipt OK for {receipt['head_sha'][:12]} "
                    f"(checks: {', '.join(receipt.get('required_checks', []))})"
                )
            return 0

        summary = colabone_run_preflight(
            repo_root,
            ref=args.ref,
            scope=args.scope,
            e2e_workers=args.e2e_workers or None,
            win_parallelism=args.win_parallelism,
            dry_run=args.dry_run,
        )
    except ColabOnePreflightError as error:
        sys.stderr.write(f"error: {error}\n")
        return 1

    if args.json_output:
        print(json.dumps(summary))
    elif args.dry_run:
        print(
            f"[dry-run] Would run release preflight for {summary['head_sha'][:12]} "
            f"(base_tag={summary['base_tag'] or 'none'}): "
            f"{', '.join(summary['required_checks'])}"
        )
    else:
        print(
            f"\nRelease preflight PASSED for {summary['head_sha'][:12]}. "
            f"Receipt written to {summary['receipt_path']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
