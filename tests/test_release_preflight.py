from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import patch

import pytest

from tools import release_preflight as preflight


ROOT = Path(__file__).resolve().parents[1]
PREPARE_SCRIPT = ROOT / ".agents/skills/colabone-release/scripts/prepare_release.py"


def _run_git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        stdin=subprocess.DEVNULL,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.stdout.strip()


def _init_repo(repo: Path, version: str = "0.1.0", *, with_preflight_script: bool = True) -> None:
    (repo / "console").mkdir(parents=True, exist_ok=True)
    (repo / "frontend").mkdir(parents=True, exist_ok=True)
    (repo / "console/mygo.json").write_text(
        json.dumps({"name": "ColabOne", "version": version}, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (repo / "frontend/package.json").write_text(
        json.dumps({"name": "colabone-ui", "version": version}, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (repo / "frontend/package-lock.json").write_text(
        json.dumps(
            {
                "name": "colabone-ui",
                "version": version,
                "lockfileVersion": 3,
                "packages": {"": {"name": "colabone-ui", "version": version}},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if with_preflight_script:
        (repo / "tools").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "tools/release_preflight.py", repo / "tools/release_preflight.py")
    _run_git(repo, "init", "--initial-branch=main")
    _run_git(repo, "config", "user.name", "ColabOne Preflight Test")
    _run_git(repo, "config", "user.email", "preflight-test@example.com")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "initial commit")


def _run_prepare(repo: Path, *extra_args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(PREPARE_SCRIPT),
            "--repo-root",
            str(repo),
            "--changed-zh",
            "更新本地发版预检流程",
            "--changed-en",
            "Update local release preflight workflow",
            "--notes-output",
            str(repo / "tmp-release-notes.md"),
            *extra_args,
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_detect_required_checks_respects_change_scope_and_host():
    # No base tag forces all supported checks.
    assert preflight.colabone_detect_required_checks(
        (), base_tag=None, scope="auto", wsl_interop_available=True
    ) == ("full_offline", "e2e", "windows_go_test")
    assert preflight.colabone_detect_required_checks(
        (), base_tag=None, scope="auto", wsl_interop_available=False
    ) == ("full_offline", "e2e")

    # Docs-only change runs full_offline without redundant E2E or Windows Go tests.
    assert preflight.colabone_detect_required_checks(
        ("docs/guide.md",), base_tag="v0.1.59", scope="auto", wsl_interop_available=True
    ) == ("full_offline",)

    # Frontend-only change requires E2E, skips Windows Go tests.
    assert preflight.colabone_detect_required_checks(
        ("frontend/src/App.vue",),
        base_tag="v0.1.59",
        scope="auto",
        wsl_interop_available=True,
    ) == ("full_offline", "e2e")

    # Go backend change requires Windows Go tests on WSL, skips mock-backend E2E.
    assert preflight.colabone_detect_required_checks(
        ("console/internal/provider/allocation_modes.go",),
        base_tag="v0.1.59",
        scope="auto",
        wsl_interop_available=True,
    ) == ("full_offline", "windows_go_test")

    # Mixed frontend + backend change requires all three.
    assert preflight.colabone_detect_required_checks(
        ("frontend/src/App.vue", "console/wire.go"),
        base_tag="v0.1.59",
        scope="auto",
        wsl_interop_available=True,
    ) == ("full_offline", "e2e", "windows_go_test")

    # Explicit scope=all forces every supported check even on docs-only diff.
    assert preflight.colabone_detect_required_checks(
        ("docs/guide.md",), base_tag="v0.1.59", scope="all", wsl_interop_available=True
    ) == ("full_offline", "e2e", "windows_go_test")


def test_preflight_receipt_verifies_exact_head_and_invalidates_on_new_commit(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.59")
    _run_git(repo, "tag", "v0.1.59")

    # Add a frontend commit after v0.1.59.
    (repo / "frontend/app.ts").write_text("export const x = 1;\n", encoding="utf-8")
    _run_git(repo, "add", "frontend/app.ts")
    _run_git(repo, "commit", "-m", "feat: touch frontend")

    with pytest.raises(preflight.ColabOnePreflightError, match="missing local release preflight receipt"):
        preflight.colabone_verify_preflight_receipt(repo, wsl_interop_available=False)

    plan = preflight.colabone_build_preflight_plan(
        repo, scope="auto", wsl_interop_available=False
    )
    assert plan.base_tag == "v0.1.59"
    assert plan.required_checks == ("full_offline", "e2e")

    # Receipt missing required 'e2e' check must be rejected.
    preflight.colabone_write_preflight_receipt(
        repo,
        plan,
        {"full_offline": {"status": "passed", "duration_seconds": 1.0}},
    )
    with pytest.raises(preflight.ColabOnePreflightError, match="missing required passing check.*e2e"):
        preflight.colabone_verify_preflight_receipt(repo, wsl_interop_available=False)

    # Complete receipt passes verification.
    preflight.colabone_write_preflight_receipt(
        repo,
        plan,
        {
            "full_offline": {"status": "passed", "duration_seconds": 1.0},
            "e2e": {"status": "passed", "duration_seconds": 2.0},
        },
    )
    verified = preflight.colabone_verify_preflight_receipt(
        repo, wsl_interop_available=False
    )
    assert verified["head_sha"] == plan.head_sha
    assert verified["tree_sha"] == plan.tree_sha

    # Any new commit immediately invalidates the previous receipt.
    (repo / "frontend/app.ts").write_text("export const x = 2;\n", encoding="utf-8")
    _run_git(repo, "add", "frontend/app.ts")
    _run_git(repo, "commit", "-m", "fix: edit frontend")
    with pytest.raises(preflight.ColabOnePreflightError, match="stale release preflight receipt"):
        preflight.colabone_verify_preflight_receipt(repo, wsl_interop_available=False)


def test_prepare_release_hard_gate_blocks_without_receipt_and_passes_with_receipt(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.59", with_preflight_script=True)
    _run_git(repo, "tag", "v0.1.59")
    (repo / "docs").mkdir()
    (repo / "docs/note.md").write_text("release note\n", encoding="utf-8")
    _run_git(repo, "add", "docs/note.md")
    _run_git(repo, "commit", "-m", "docs: add note")

    before_manifest = (repo / "console/mygo.json").read_bytes()

    # 1. Dry-run still works without a receipt so operators can preview release notes.
    preview = _run_prepare(repo, "--dry-run", "--json")
    assert preview.returncode == 0, preview.stderr
    assert json.loads(preview.stdout)["version"] == "0.1.60"
    assert (repo / "console/mygo.json").read_bytes() == before_manifest

    # 2. Real prepare_release is blocked automatically when receipt is missing.
    blocked = _run_prepare(repo)
    assert blocked.returncode != 0
    assert "release preflight gate blocked" in blocked.stderr
    assert (repo / "console/mygo.json").read_bytes() == before_manifest

    # 3. Conflicting flags are rejected.
    conflict = _run_prepare(repo, "--require-preflight", "--skip-preflight")
    assert conflict.returncode != 0
    assert "cannot be combined" in conflict.stderr

    # 4. Writing a valid passing receipt for HEAD unlocks prepare_release cleanly.
    plan = preflight.colabone_build_preflight_plan(
        repo, scope="auto", wsl_interop_available=False
    )
    preflight.colabone_write_preflight_receipt(
        repo,
        plan,
        {"full_offline": {"status": "passed", "duration_seconds": 0.5}},
    )
    allowed = _run_prepare(repo, "--json")
    assert allowed.returncode == 0, allowed.stderr
    payload = json.loads(allowed.stdout)
    assert payload["version"] == "0.1.60"
    assert payload["preflight"]["verified"] is True
    assert payload["preflight"]["head_sha"] == plan.head_sha


def test_prepare_release_skip_preflight_warns_explicitly(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.59", with_preflight_script=True)
    _run_git(repo, "tag", "v0.1.59")

    res = _run_prepare(repo, "--skip-preflight", "--json")
    assert res.returncode == 0, res.stderr
    assert "WARNING: --skip-preflight" in res.stderr
    payload = json.loads(res.stdout)
    assert payload["preflight"] == {"skipped": True}


def test_detached_worktree_isolates_dirty_working_tree_and_cleans_up_on_error(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.0", with_preflight_script=False)
    head_sha = _run_git(repo, "rev-parse", "HEAD")

    # Dirty the working tree with uncommitted changes.
    (repo / "console/mygo.json").write_text('{"version": "9.9.9"}\n', encoding="utf-8")
    (repo / "untracked.txt").write_text("dirty\n", encoding="utf-8")

    observed_wt: Path | None = None
    with pytest.raises(RuntimeError, match="boom"):
        with preflight.colabone_detached_worktree(repo, head_sha) as wt:
            observed_wt = wt
            assert wt.is_dir()
            # Worktree sees committed HEAD, not dirty working tree edits.
            assert json.loads((wt / "console/mygo.json").read_text(encoding="utf-8"))["version"] == "0.1.0"
            assert not (wt / "untracked.txt").exists()
            raise RuntimeError("boom")

    assert observed_wt is not None
    assert not observed_wt.exists()
    worktree_list = _run_git(repo, "worktree", "list", "--porcelain")
    assert str(observed_wt) not in worktree_list


def test_stage_windows_repo_mirror_and_win_exec_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    worktree = tmp_path / "wt"
    (worktree / "server").mkdir(parents=True)
    (worktree / "server/app.py").write_text("# server\n", encoding="utf-8")
    (worktree / "common").mkdir(parents=True)
    (worktree / "common/util.py").write_text("# common\n", encoding="utf-8")
    (worktree / "catalog").mkdir(parents=True)
    (worktree / "catalog/presets.json").write_text("{}\n", encoding="utf-8")
    (worktree / "console/dist").mkdir(parents=True)
    (worktree / "console/dist/heavy.exe").write_bytes(b"heavy")
    (worktree / "console/frontend/dist").mkdir(parents=True)
    (worktree / "console/frontend/dist/app.js").write_text("heavy", encoding="utf-8")
    (worktree / "console/internal/pkg").mkdir(parents=True)
    (worktree / "console/mygo.json").write_text('{"version":"0.1.0"}\n', encoding="utf-8")

    stage_repo = tmp_path / "stage/repo"
    stage_bin = tmp_path / "stage/bin"
    preflight._stage_windows_repo_mirror(worktree, stage_repo)

    assert (stage_repo / "server/app.py").is_file()
    assert (stage_repo / "common/util.py").is_file()
    assert (stage_repo / "catalog/presets.json").is_file()
    assert (stage_repo / "console/mygo.json").is_file()
    assert (stage_repo / "console/internal/pkg").is_dir()
    assert not (stage_repo / "console/dist").exists()
    assert not (stage_repo / "console/frontend").exists()

    fake_bin = tmp_path / "pkg.test.exe"
    fake_bin.write_bytes(b"MZ")

    captured: dict[str, object] = {}

    class _FakeCompleted:
        returncode = 0

    def _fake_run(cmd, *, cwd, stdin, env, check):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        captured["colabone_root"] = env.get("COLABONE_ROOT")
        captured["wslenv"] = env.get("WSLENV")
        captured["staged_exists_during_run"] = Path(cmd[0]).is_file()
        return _FakeCompleted()

    monkeypatch.chdir(worktree / "console/internal/pkg")
    monkeypatch.setenv("COLABONE_WIN_EXEC_BIN_DIR", str(stage_bin))
    monkeypatch.setenv("COLABONE_WIN_EXEC_REPO_DIR", str(stage_repo))
    monkeypatch.setenv("COLABONE_WIN_EXEC_WIN_REPO", r"C:\Temp\colabone-repo")
    monkeypatch.setenv("COLABONE_WIN_EXEC_WORKTREE_ROOT", str(worktree))
    monkeypatch.setenv("WSLENV", "EXISTING_VAR")

    with patch.object(preflight.subprocess, "run", side_effect=_fake_run):
        rc = preflight.colabone_run_win_exec_helper([str(fake_bin), "-test.v"])

    assert rc == 0
    assert captured["staged_exists_during_run"] is True
    assert captured["cwd"] == stage_repo / "console/internal/pkg"
    assert captured["colabone_root"] == r"C:\Temp\colabone-repo"
    assert "COLABONE_ROOT" in str(captured["wslenv"]).split(":")
    # Staged binary must be cleaned up after execution.
    assert list(stage_bin.iterdir()) == []


_ACARD_TAG_RE = re.compile(
    r"""<!--.*?-->|<(/?)([A-Za-z][A-Za-z0-9_-]*)\b((?:"[^"]*"|'[^']*'|[^"'<>])*?)(/?)>""",
    re.DOTALL,
)
_VOID_HTML_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def _find_acard_direct_template_conditional_violations(
    text: str, rel_label: str
) -> list[str]:
    tpl_match = re.search(r"<template\b[^>]*>(.*)</template>", text, re.DOTALL)
    if not tpl_match:
        return []
    tpl_body = tpl_match.group(1)
    tpl_offset = tpl_match.start(1)
    stack: list[str] = []
    violations: list[str] = []
    for match in _ACARD_TAG_RE.finditer(tpl_body):
        closing, tag_name, attrs, self_closing = match.groups()
        if tag_name is None:
            continue  # HTML comment
        normalized = tag_name.lower()
        if closing:
            for idx in range(len(stack) - 1, -1, -1):
                if stack[idx] == normalized:
                    del stack[idx:]
                    break
            continue
        parent = stack[-1] if stack else ""
        if (
            parent in {"acard", "a-card"}
            and normalized == "template"
            and re.search(r"\bv-(?:if|else-if|else)\b", attrs)
            and not re.search(r"(?:\bv-slot\b|#)", attrs)
        ):
            line_no = text[: tpl_offset + match.start()].count("\n") + 1
            violations.append(
                f"{rel_label}:{line_no}: direct <template v-if/v-else> inside <ACard>; "
                "use a keyed concrete element wrapper instead"
            )
        if not self_closing and normalized not in _VOID_HTML_TAGS:
            stack.append(normalized)
    return violations


def test_acard_slots_never_use_direct_template_conditional_fragments():
    """Guard against Ant Design Vue ACard slot-Fragment flattening bug.

    Ant Design Vue's Card calls flattenChildren() on its default slot, which
    unwraps <template v-if>/<template v-else> Fragments and drops Vue's branch
    keys. When a skeleton branch element carries aria-hidden="true" and the
    loaded branch element compiles with PatchFlags.CLASS (dynamic :class), Vue
    patches the skeleton DOM node in place and leaves aria-hidden="true" stuck
    forever, hiding interactive controls from accessibility tools and E2E tests.

    Always wrap conditional branches inside <ACard> in explicitly keyed concrete
    elements (e.g. <div v-if="..." key="...">) instead of direct <template v-if>.
    """
    vue_files = sorted((ROOT / "frontend/src").rglob("*.vue"))
    assert vue_files, "Expected Vue source files under frontend/src"

    violations: list[str] = []
    for vue_path in vue_files:
        text = vue_path.read_text(encoding="utf-8")
        rel = vue_path.relative_to(ROOT).as_posix()
        violations.extend(_find_acard_direct_template_conditional_violations(text, rel))

    assert not violations, "\n".join(violations)


def test_acard_scanner_handles_angle_brackets_inside_quoted_vue_expressions():
    bad_sfc = (
        '<template>\n'
        '  <ACard :title="a < b && c > d">\n'
        '    <div :class="{ active: count > 1 && count < 10 }" @click="() => go()"></div>\n'
        '    <template v-if="loading"><span>sk</span></template>\n'
        '  </ACard>\n'
        '</template>\n'
    )
    hits = _find_acard_direct_template_conditional_violations(bad_sfc, "Bad.vue")
    assert len(hits) == 1
    assert "Bad.vue:4:" in hits[0]

    good_sfc = (
        '<template>\n'
        '  <ACard :title="a < b && c > d">\n'
        '    <template #extra><AButton :disabled="n > 0">Go</AButton></template>\n'
        '    <div v-if="loading" key="sk"><span>sk</span></div>\n'
        '    <div v-else key="ok"><template v-if="inner">nested ok</template></div>\n'
        '  </ACard>\n'
        '</template>\n'
    )
    assert _find_acard_direct_template_conditional_violations(good_sfc, "Good.vue") == []


def test_semver_prerelease_tag_sorting_and_non_ascii_diff_paths(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.59", with_preflight_script=False)
    _run_git(repo, "tag", "v0.1.59-rc.2")
    _run_git(repo, "tag", "v0.1.59-rc.10")
    assert preflight.colabone_latest_reachable_release_tag(repo) == "v0.1.59-rc.10"

    _run_git(repo, "tag", "v0.1.59")
    assert preflight.colabone_latest_reachable_release_tag(repo) == "v0.1.59"

    # Non-ASCII filenames must not be octal-quoted by git diff.
    non_ascii = repo / "frontend/src/说明.ts"
    non_ascii.parent.mkdir(parents=True, exist_ok=True)
    non_ascii.write_text("export const ok = true;\n", encoding="utf-8")
    _run_git(repo, "add", "frontend/src/说明.ts")
    _run_git(repo, "commit", "-m", "feat: add non-ascii file")

    changed = preflight.colabone_list_changed_files(repo, "v0.1.59", "HEAD")
    assert changed == ("frontend/src/说明.ts",)
    assert preflight.colabone_detect_required_checks(
        changed, base_tag="v0.1.59", scope="auto", wsl_interop_available=False
    ) == ("full_offline", "e2e")


def test_win_exec_helper_cli_forwards_arbitrary_flags_without_argparse_collision():
    captured: list[str] = []

    def _fake_helper(argv: list[str]) -> int:
        captured.extend(argv)
        return 0

    with patch.object(preflight, "colabone_run_win_exec_helper", side_effect=_fake_helper):
        rc = preflight.main(
            ["--win-exec-helper", "/tmp/pkg.test.exe", "--json", "--ref", "-test.v"]
        )
    assert rc == 0
    assert captured == ["/tmp/pkg.test.exe", "--json", "--ref", "-test.v"]


def test_failed_preflight_invalidates_previous_receipt_for_same_head(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.59", with_preflight_script=True)
    _run_git(repo, "tag", "v0.1.59")
    plan = preflight.colabone_build_preflight_plan(
        repo, scope="auto", wsl_interop_available=False
    )
    receipt = preflight.colabone_write_preflight_receipt(
        repo,
        plan,
        {"full_offline": {"status": "passed", "duration_seconds": 1.0}},
    )
    assert receipt.is_file()

    with (
        patch.object(preflight, "colabone_find_live_wsl_interop", return_value=None),
        patch.object(preflight, "_prepare_worktree_node_modules"),
        patch.object(
            preflight,
            "_run_step",
            side_effect=preflight.ColabOnePreflightError("simulated failure"),
        ),
    ):
        with pytest.raises(preflight.ColabOnePreflightError, match="simulated failure"):
            preflight.colabone_run_preflight(repo, scope="auto")

    assert not receipt.exists()


def test_prepare_release_rejects_forbidden_arrow_and_double_dash_typography(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo, "0.1.59", with_preflight_script=False)

    arrow = subprocess.run(
        [
            sys.executable,
            str(PREPARE_SCRIPT),
            "--repo-root",
            str(repo),
            "--dry-run",
            "--changed-zh",
            "从 A \u2192 B",
            "--changed-en",
            "From A to B",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert arrow.returncode != 0
    assert "right-pointing arrow" in arrow.stderr

    dash = subprocess.run(
        [
            sys.executable,
            str(PREPARE_SCRIPT),
            "--repo-root",
            str(repo),
            "--dry-run",
            "--changed-zh",
            "优化提示\u2014\u2014更清晰",
            "--changed-en",
            "Clearer guidance",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert dash.returncode != 0
    assert "double horizontal dashes" in dash.stderr

    # Normal text containing digits/letters ('u', '1', '2', '9', '4') must NOT false-positive.
    ok_note = subprocess.run(
        [
            sys.executable,
            str(PREPARE_SCRIPT),
            "--repo-root",
            str(repo),
            "--dry-run",
            "--changed-zh",
            "优化 GPU u2192 型号 1294 显示",
            "--changed-en",
            "Improve GPU model u2192 1294 display",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert ok_note.returncode == 0, ok_note.stderr


def test_colabone_subprocess_env_strips_release_secrets(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MYGO_UPDATER_PRIVATE_KEY", "secret-ed25519-key")
    monkeypatch.setenv("GH_TOKEN", "ghp_secret_token")
    monkeypatch.setenv("GITHUB_TOKEN", "ghs_secret_token")
    monkeypatch.setenv("COLABONE_NON_SECRET_TEST", "keep-me")

    env = preflight.colabone_subprocess_env()
    assert "MYGO_UPDATER_PRIVATE_KEY" not in env
    assert "GH_TOKEN" not in env
    assert "GITHUB_TOKEN" not in env
    assert env.get("COLABONE_NON_SECRET_TEST") == "keep-me"


def test_prepare_worktree_node_modules_verifies_installed_lockfile(tmp_path: Path):
    repo_root = tmp_path / "main"
    wt_root = tmp_path / "wt"
    (repo_root / "frontend/node_modules/pkg-a").mkdir(parents=True)
    (wt_root / "frontend").mkdir(parents=True)

    lock_payload = {
        "name": "colabone-ui",
        "version": "0.1.0",
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "colabone-ui", "version": "0.1.0"},
            "node_modules/pkg-a": {
                "version": "1.2.3",
                "integrity": "sha512-aaa",
                "resolved": "https://registry.npmjs.org/pkg-a/-/pkg-a-1.2.3.tgz",
            },
            "node_modules/pkg-opt": {
                "version": "1.0.0",
                "optional": True,
            },
        },
    }
    installed_payload = {
        "name": "colabone-ui",
        "lockfileVersion": 3,
        "packages": {
            "node_modules/pkg-a": {
                "version": "1.2.3",
                "integrity": "sha512-aaa",
                "resolved": "https://registry.npmjs.org/pkg-a/-/pkg-a-1.2.3.tgz",
            }
        },
    }

    lock_text = json.dumps(lock_payload, indent=2) + "\n"
    (repo_root / "frontend/package-lock.json").write_text(lock_text, encoding="utf-8")
    (wt_root / "frontend/package-lock.json").write_text(lock_text, encoding="utf-8")
    inst_lock = repo_root / "frontend/node_modules/.package-lock.json"

    # 1. Missing node_modules/.package-lock.json triggers npm ci fallback.
    ran_steps: list[list[str]] = []
    with patch.object(
        preflight, "_run_step", side_effect=lambda cmd, **_kw: ran_steps.append(list(cmd)) or 0.1
    ):
        preflight._prepare_worktree_node_modules(repo_root, wt_root, {})
    assert len(ran_steps) == 1 and ran_steps[0][-1] == "ci"

    # 2. Drifted version in node_modules/.package-lock.json triggers npm ci fallback.
    drifted = {
        "name": "colabone-ui",
        "lockfileVersion": 3,
        "packages": {
            "node_modules/pkg-a": {
                "version": "1.2.2",
                "integrity": "sha512-old",
                "resolved": "https://registry.npmjs.org/pkg-a/-/pkg-a-1.2.2.tgz",
            }
        },
    }
    inst_lock.write_text(json.dumps(drifted, indent=2) + "\n", encoding="utf-8")
    ran_steps.clear()
    with patch.object(
        preflight, "_run_step", side_effect=lambda cmd, **_kw: ran_steps.append(list(cmd)) or 0.1
    ):
        preflight._prepare_worktree_node_modules(repo_root, wt_root, {})
    assert len(ran_steps) == 1 and ran_steps[0][-1] == "ci"

    # 3. Extraneous installed package triggers npm ci fallback.
    (repo_root / "frontend/node_modules/pkg-extra").mkdir()
    extraneous = {
        "name": "colabone-ui",
        "lockfileVersion": 3,
        "packages": {
            **installed_payload["packages"],
            "node_modules/pkg-extra": {"version": "9.9.9"},
        },
    }
    inst_lock.write_text(json.dumps(extraneous, indent=2) + "\n", encoding="utf-8")
    ran_steps.clear()
    with patch.object(
        preflight, "_run_step", side_effect=lambda cmd, **_kw: ran_steps.append(list(cmd)) or 0.1
    ):
        preflight._prepare_worktree_node_modules(repo_root, wt_root, {})
    assert len(ran_steps) == 1 and ran_steps[0][-1] == "ci"
    (repo_root / "frontend/node_modules/pkg-extra").rmdir()

    # 4. Matching node_modules/.package-lock.json reuses main node_modules (no npm ci).
    inst_lock.write_text(json.dumps(installed_payload, indent=2) + "\n", encoding="utf-8")
    ran_steps.clear()
    with patch.object(
        preflight, "_run_step", side_effect=lambda cmd, **_kw: ran_steps.append(list(cmd)) or 0.1
    ):
        preflight._prepare_worktree_node_modules(repo_root, wt_root, {})
    if (wt_root / "frontend/node_modules").is_symlink():
        assert ran_steps == []
        (wt_root / "frontend/node_modules").unlink()


def test_resolve_wsl_windows_temp_dir_handles_utf16le_non_ascii_and_decode_errors(tmp_path: Path):
    target_dir = tmp_path / "win-temp-张三"
    target_dir.mkdir()
    utf16_bytes = ("\ufeffC:\\Users\\张三\\AppData\\Local\\Temp\r\n").encode("utf-16-le")

    def fake_run(cmd, **kwargs):
        if cmd[0].endswith("cmd.exe"):
            assert cmd[1:4] == ["/u", "/c", "echo %TEMP%"]
            return subprocess.CompletedProcess(cmd, 0, stdout=utf16_bytes, stderr=b"")
        assert cmd == ["wslpath", "-u", "C:\\Users\\张三\\AppData\\Local\\Temp"]
        return subprocess.CompletedProcess(cmd, 0, stdout=str(target_dir) + "\n", stderr="")

    with patch.object(preflight.subprocess, "run", side_effect=fake_run):
        resolved = preflight._resolve_wsl_windows_temp_dir("/run/WSL/1_interop")
    assert resolved == target_dir

    # Malformed odd-length UTF-16LE bytes must raise ColabOnePreflightError, not bare UnicodeDecodeError.
    def fake_bad_utf16(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout=b"\xff", stderr=b"")

    with patch.object(preflight.subprocess, "run", side_effect=fake_bad_utf16):
        with pytest.raises(preflight.ColabOnePreflightError, match="failed to query Windows %TEMP%"):
            preflight._resolve_wsl_windows_temp_dir("/run/WSL/1_interop")
