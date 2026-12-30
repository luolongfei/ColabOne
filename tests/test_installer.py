import json
from pathlib import Path
import sys
import zipfile

import pytest

from tools import install as install_mod
from tools import live_acceptance
from tools import package as package_mod
from tools import runtime_bundle
from tools.install import replace_tree
from tools.sync_service_bundle import sync_service_bundle


def test_reinstall_removes_obsolete_resources_and_keeps_user_state(tmp_path):
    source, target = tmp_path / "source", tmp_path / "installed" / "app"
    source.mkdir()
    target.mkdir(parents=True)
    (source / "current.py").write_text("new", encoding="utf-8")
    (target / "obsolete.py").write_text("old", encoding="utf-8")
    state = target.parent / "settings.json"
    state.write_text("user settings", encoding="utf-8")
    replace_tree(source, target)
    assert sorted(p.name for p in target.iterdir()) == ["current.py"]
    assert state.read_text(encoding="utf-8") == "user settings"


def test_failed_install_restores_previous_tree(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "app"
    source.mkdir()
    target.mkdir()
    (source / "new").touch()
    (target / "previous").touch()
    rename = Path.rename

    def fail(self, destination):
        if self.name == "new" and self.parent.name.startswith(".colabone-update-"):
            raise OSError("replacement failed")
        return rename(self, destination)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(OSError, match="replacement failed"):
        replace_tree(source, target)
    assert sorted(p.name for p in target.iterdir()) == ["previous"]


def test_failed_rollback_keeps_the_recoverable_backup(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "app"
    source.mkdir()
    target.mkdir()
    (target / "original").touch()
    rename = Path.rename

    def fail(self, destination):
        if Path(destination) == target:
            raise OSError("destination temporarily locked")
        return rename(self, destination)

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(OSError, match="locked"):
        replace_tree(source, target)
    assert len(list(tmp_path.glob(".colabone-update-*/previous/original"))) == 1


def test_gpl3_license_notices_and_catalog_packaging_invariants():
    root = Path(__file__).resolve().parents[1]
    license_text = (root / "LICENSE").read_text(encoding="utf-8")
    assert "GNU GENERAL PUBLIC LICENSE" in license_text
    assert "Version 3" in license_text
    notice_text = (root / "NOTICE").read_text(encoding="utf-8")
    assert "GPL-3.0" in notice_text
    assert "Apache License, Version 2.0" in notice_text
    assert "ComfyUI" in notice_text
    assert (root / "catalog/comfyui.json").is_file()
    assert not (root / "catalog/creative.json").exists()
    assert not (root / "third_party/stable-diffusion.cpp.LICENSE").exists()
    assert (root / "third_party/rclone.LICENSE").is_file()
    assert (root / "third_party/sarasa-gothic.LICENSE").is_file()
    assert "Sarasa UI SC" in notice_text
    assert "SIL OFL 1.1" in notice_text
    for weight in ("regular", "semibold", "bold"):
        font_file = root / f"frontend/src/assets/fonts/sarasa-ui-sc-{weight}.woff2"
        assert font_file.is_file()
        assert font_file.read_bytes()[:4] == b"wOF2"


def test_sync_service_bundle_mirrors_remote_files_and_cleans_stale(tmp_path):
    fake_root = tmp_path / "repo"
    for folder in ("server", "common", "catalog"):
        (fake_root / folder).mkdir(parents=True)
    (fake_root / "server/runtime.py").write_text("print('ok')\n", encoding="utf-8")
    (fake_root / "server/requirements.txt").write_text("fastapi==0.165.0\n", encoding="utf-8")
    (fake_root / "server/ignored.pyc").write_bytes(b"\x00\x01")
    (fake_root / "common/models.py").write_text("VALUE = 1\n", encoding="utf-8")
    (fake_root / "catalog/comfyui.json").write_text('{"port": 8188}\n', encoding="utf-8")

    embed_dir = tmp_path / "embedded"
    (embed_dir / "server").mkdir(parents=True)
    (embed_dir / "server/stale.py").write_text("old", encoding="utf-8")

    copied = sync_service_bundle(root=fake_root, embed_dir=embed_dir)
    assert copied == 4
    assert not (embed_dir / "server/stale.py").exists()
    assert not (embed_dir / "server/ignored.pyc").exists()
    assert (embed_dir / "server/runtime.py").read_text(encoding="utf-8") == "print('ok')\n"
    assert (embed_dir / "server/requirements.txt").read_text(encoding="utf-8") == "fastapi==0.165.0\n"
    assert (embed_dir / "common/models.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert (embed_dir / "catalog/comfyui.json").read_text(encoding="utf-8") == '{"port": 8188}\n'

    # Also verify against the real repository tree into an isolated temp dir.
    real_embed = tmp_path / "real-embedded"
    real_count = sync_service_bundle(embed_dir=real_embed)
    assert real_count > 0
    assert (real_embed / "server/runtime.py").is_file()
    assert (real_embed / "common/models.py").is_file()
    assert (real_embed / "catalog/comfyui.json").is_file()


def _make_clean_pure_go_stage(stage: Path) -> None:
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "ColabOne.exe").write_bytes(b"MZ-stub")
    (stage / "README.md").write_text("# ColabOne\n", encoding="utf-8")
    (stage / "LICENSE").write_text("GPL-3.0\n", encoding="utf-8")
    (stage / "NOTICE").write_text("Notices\n", encoding="utf-8")
    tp = stage / "third_party"
    tp.mkdir()
    (tp / "rclone.LICENSE").write_text("MIT\n", encoding="utf-8")


@pytest.mark.parametrize(
    "legacy_dir",
    ["runtime", "site-packages", "bridge", "server", "common", "catalog"],
)
def test_package_audit_rejects_accidental_legacy_dirs(tmp_path, legacy_dir):
    assert set(package_mod.FORBIDDEN_LEGACY_DIRS) == {
        "runtime",
        "site-packages",
        "bridge",
        "server",
        "common",
        "catalog",
    }
    stage = tmp_path / "stage"
    _make_clean_pure_go_stage(stage)
    package_mod.audit(stage)

    # Rejects even an empty leaked directory.
    leaked = stage / legacy_dir
    leaked.mkdir()
    with pytest.raises(RuntimeError, match=legacy_dir):
        package_mod.audit(stage)

    # Also rejects populated leaked directory.
    (leaked / "artifact.txt").write_text("legacy", encoding="utf-8")
    with pytest.raises(RuntimeError, match=legacy_dir):
        package_mod.audit(stage)


@pytest.mark.parametrize(
    ("goos", "goarch", "expected"),
    [
        ("darwin", "arm64", "macos-arm64"),
        ("darwin", "amd64", "macos-x64"),
        ("windows", "amd64", "windows-x64"),
        ("windows", "arm64", "windows-arm64"),
        ("linux", "amd64", "linux-x64"),
        ("linux", "arm64", "linux-arm64"),
    ],
)
def test_package_archive_platform_mapping(goos, goarch, expected):
    assert package_mod._archive_platform(goos, goarch) == expected


def test_package_archive_platform_defaults_and_fallback(monkeypatch):
    monkeypatch.setattr(install_mod, "_host_goos", lambda: "linux")
    monkeypatch.setattr(install_mod, "_host_goarch", lambda: "arm64")
    assert package_mod._archive_platform() == "linux-arm64"
    assert package_mod._archive_platform("linux", "riscv64") == "linux-riscv64"


@pytest.mark.parametrize(
    ("platform_name", "machine", "goos", "goarch", "mygo_name", "expected_name"),
    [
        ("darwin", "arm64", "darwin", "arm64", "colabone-0.9.9-arm64.dmg", "ColabOne-0.9.9-macos-arm64.dmg"),
        ("darwin", "x86_64", "darwin", "amd64", "colabone-0.9.9-amd64.dmg", "ColabOne-0.9.9-macos-x64.dmg"),
        ("win32", "AMD64", "windows", "amd64", "colabone-setup-0.9.9-amd64.exe", "ColabOne-0.9.9-windows-x64-setup.exe"),
        ("win32", "ARM64", "windows", "arm64", "colabone-setup-0.9.9-arm64.exe", "ColabOne-0.9.9-windows-arm64-setup.exe"),
        ("linux", "x86_64", "linux", "amd64", None, "ColabOne-0.9.9-linux-x64.zip"),
        ("linux", "aarch64", "linux", "arm64", None, "ColabOne-0.9.9-linux-arm64.zip"),
    ],
)
def test_package_main_stages_native_installer_or_linux_archive(
    tmp_path, monkeypatch, capsys, platform_name, machine, goos, goarch, mygo_name, expected_name
):
    monkeypatch.setattr(sys, "platform", platform_name)
    monkeypatch.setattr(install_mod.platform, "machine", lambda: machine)

    fake_root = tmp_path / "repo"
    (fake_root / "console").mkdir(parents=True)
    (fake_root / "console" / "mygo.json").write_text(
        json.dumps({"name": "ColabOne", "slug": "colabone", "version": "0.9.9"}),
        encoding="utf-8",
    )
    platform_dir = fake_root / "console/dist" / f"{goos}-{goarch}"
    platform_dir.mkdir(parents=True)
    if mygo_name is not None:
        (platform_dir / mygo_name).write_bytes(b"native-installer-bytes")

    installer_flags = []

    def fake_install(root_dir, build_installer=False):
        installer_flags.append(build_installer)
        target = Path(root_dir) / "Programs" / "ColabOne"
        _make_clean_pure_go_stage(target)
        return target

    monkeypatch.setattr(install_mod, "ROOT", fake_root)
    monkeypatch.setattr(install_mod, "install", fake_install)

    out_dir = tmp_path / "dist"
    package_mod.main(["--out", str(out_dir)])

    expected_artifact = (out_dir / expected_name).resolve()
    assert expected_artifact.is_file()
    assert capsys.readouterr().out.strip() == str(expected_artifact)
    assert installer_flags == [goos in ("windows", "darwin")]

    if mygo_name is not None:
        assert expected_artifact.read_bytes() == b"native-installer-bytes"
        assert list(out_dir.glob("*.zip")) == []
    else:
        with zipfile.ZipFile(expected_artifact) as zf:
            names = set(zf.namelist())
        assert "ColabOne/README.md" in names
        for forbidden in package_mod.FORBIDDEN_LEGACY_DIRS:
            assert not any(forbidden in Path(name).parts for name in names)


def test_package_stage_platform_installer_rejects_missing_or_empty(tmp_path):
    platform_dir = tmp_path / "console-dist" / "windows-amd64"
    platform_dir.mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(RuntimeError, match="Windows NSIS installer"):
        package_mod.stage_platform_installer(
            platform_dir, out, "0.1.9", "windows", "amd64"
        )

    empty_exe = platform_dir / "colabone-setup-0.1.9-amd64.exe"
    empty_exe.write_bytes(b"")
    with pytest.raises(RuntimeError, match="Windows NSIS installer"):
        package_mod.stage_platform_installer(
            platform_dir, out, "0.1.9", "windows", "amd64"
        )

    mac_dir = tmp_path / "console-dist" / "darwin-arm64"
    mac_dir.mkdir(parents=True)
    with pytest.raises(RuntimeError, match="macOS disk image"):
        package_mod.stage_platform_installer(
            mac_dir, out, "0.1.9", "darwin", "arm64"
        )


def test_package_audit_rejects_private_state_and_credentials(tmp_path):
    stage = tmp_path / "stage"
    _make_clean_pure_go_stage(stage)
    package_mod.audit(stage)

    for private_name in (
        "settings.json",
        "vault.enc",
        "vault.key",
        "vault.enc.corrupt.1234",
        ".env.local",
        "debug.log",
        "cert.pem",
        "backup.colabone",
    ):
        private_file = stage / private_name
        private_file.write_text("{}", encoding="utf-8")
        with pytest.raises(RuntimeError, match="Private state"):
            package_mod.audit(stage)
        private_file.unlink()

    notes = stage / "notes.txt"
    notes.write_text("hf_" + "A" * 35, encoding="utf-8")
    with pytest.raises(RuntimeError, match="Credential pattern"):
        package_mod.audit(stage)


def test_runtime_bundle_pure_go_helpers(tmp_path):
    paths = runtime_bundle.ColabOneInstallPaths(str(tmp_path))
    assert paths.is_sandbox is True
    assert paths.target_install == tmp_path.resolve() / "Programs" / "ColabOne"
    assert runtime_bundle.go_env()["GOTOOLCHAIN"]

    exe = tmp_path / "ColabOne.exe"
    exe.write_bytes(b"stub")
    assert runtime_bundle.app_binary_exists(exe) is True
    assert runtime_bundle.app_executable(exe) == exe

    app_bundle = tmp_path / "ColabOne.app"
    app_bundle.mkdir()
    assert runtime_bundle.app_binary_exists(app_bundle) is True
    assert runtime_bundle.app_executable(app_bundle) == (
        app_bundle / "Contents" / "MacOS" / "ColabOne"
    )


@pytest.mark.parametrize(
    (
        "platform_name",
        "expected_local_parts",
        "expected_start_menu_parts",
        "expected_exe_name",
    ),
    [
        ("darwin", ("Library", "Application Support"), ("Applications",), "ColabOne.app"),
        ("win32", ("AppData", "Local"), ("StartMenu",), "ColabOne.exe"),
        ("linux", (".local", "share"), (".local", "share", "applications"), "colabone"),
    ],
)
def test_install_paths_sandbox_across_platforms(
    tmp_path,
    monkeypatch,
    platform_name,
    expected_local_parts,
    expected_start_menu_parts,
    expected_exe_name,
):
    monkeypatch.setattr(sys, "platform", platform_name)
    sandbox = tmp_path / f"sandbox-{platform_name}"
    paths = runtime_bundle.ColabOneInstallPaths(str(sandbox))
    resolved = sandbox.resolve()

    assert paths.is_sandbox is True
    assert paths.local_appdata == resolved.joinpath(*expected_local_parts)
    assert paths.target_install == resolved / "Programs" / "ColabOne"
    assert paths.target_config == paths.local_appdata / "ColabOne"
    assert paths.start_menu == resolved.joinpath(*expected_start_menu_parts)
    assert paths.desktop == resolved / "Desktop"
    assert paths.target_exe == paths.target_install / expected_exe_name
    assert paths.cache_dir == paths.target_config / "cache"


def test_install_paths_non_sandbox_across_platforms(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    fake_roaming = fake_home / "AppData" / "Roaming"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("APPDATA", str(fake_roaming))
    monkeypatch.setattr(
        runtime_bundle, "desktop_folder", lambda: fake_home / "Desktop"
    )

    monkeypatch.setattr(sys, "platform", "darwin")
    mac = runtime_bundle.ColabOneInstallPaths()
    assert mac.is_sandbox is False
    assert mac.local_appdata == fake_home / "Library" / "Application Support"
    assert mac.target_install == mac.local_appdata / "Programs" / "ColabOne"
    assert mac.target_config == fake_home / "Library" / "Application Support" / "ColabOne"
    assert mac.start_menu == fake_home / "Applications"
    assert mac.desktop == fake_home / "Desktop"
    assert mac.target_exe == mac.target_install / "ColabOne.app"

    monkeypatch.setattr(sys, "platform", "win32")
    win = runtime_bundle.ColabOneInstallPaths()
    assert win.is_sandbox is False
    assert win.local_appdata == fake_home / "AppData" / "Local"
    assert win.target_install == win.local_appdata / "Programs" / "ColabOne"
    assert win.target_config == fake_home / "AppData" / "Local" / "ColabOne"
    assert win.start_menu == (
        fake_roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    )
    assert win.desktop == fake_home / "Desktop"
    assert win.target_exe == win.target_install / "ColabOne.exe"

    monkeypatch.setattr(sys, "platform", "linux")
    lin = runtime_bundle.ColabOneInstallPaths()
    assert lin.is_sandbox is False
    assert lin.local_appdata == fake_home / ".local" / "share"
    assert lin.target_install == lin.local_appdata / "Programs" / "ColabOne"
    assert lin.target_config == fake_home / ".local" / "share" / "ColabOne"
    assert lin.start_menu == fake_home / ".local" / "share" / "applications"
    assert lin.desktop == fake_home / "Desktop"
    assert lin.target_exe == lin.target_install / "colabone"
    assert lin.cache_dir == lin.target_config / "cache"

    # LOCALAPPDATA override on Linux stays consistent with Go DefaultConfigDir().
    custom_local = tmp_path / "custom-local"
    monkeypatch.setenv("LOCALAPPDATA", str(custom_local))
    lin_override = runtime_bundle.ColabOneInstallPaths()
    assert lin_override.target_config == custom_local / "ColabOne"
    assert lin_override.target_exe == custom_local / "Programs" / "ColabOne" / "colabone"


@pytest.mark.parametrize(
    ("platform_name", "goos", "goarch", "expected_app_name"),
    [
        ("darwin", "darwin", "arm64", "ColabOne.app"),
        ("win32", "windows", "amd64", "ColabOne.exe"),
        ("linux", "linux", "amd64", "colabone"),
    ],
)
def test_install_stages_pure_go_binary_and_removes_legacy_dirs(
    tmp_path, monkeypatch, platform_name, goos, goarch, expected_app_name
):
    monkeypatch.setattr(sys, "platform", platform_name)
    monkeypatch.setattr(install_mod, "_host_goarch", lambda: goarch)

    fake_root = tmp_path / "repo"
    (fake_root / "third_party").mkdir(parents=True)
    (fake_root / "third_party/rclone.LICENSE").write_text("MIT\n", encoding="utf-8")
    for name in ("README.md", "LICENSE", "NOTICE"):
        (fake_root / name).write_text(name + "\n", encoding="utf-8")

    dist_dir = fake_root / "console/dist" / f"{goos}-{goarch}"
    dist_dir.mkdir(parents=True)
    if goos == "darwin":
        built = dist_dir / "ColabOne.app"
        (built / "Contents/MacOS").mkdir(parents=True)
        (built / "Contents/MacOS/ColabOne").write_bytes(b"macho-stub")
    elif goos == "windows":
        built = dist_dir / "ColabOne.exe"
        built.write_bytes(b"pe-stub")
        (dist_dir / "colabone-setup-0.1.3-amd64.exe").write_bytes(b"nsis-stub")
    else:
        built = dist_dir / "colabone"
        built.write_bytes(b"elf-stub")
        (dist_dir / "colabone-0.1.3-linux-amd64.tar.gz").write_bytes(b"tar-stub")
        (dist_dir / "PKGBUILD").write_text("pkgname=colabone\n", encoding="utf-8")

    sandbox = tmp_path / "sandbox"
    pre_target = sandbox / "Programs" / "ColabOne"
    for legacy in runtime_bundle.LEGACY_STAGE_DIRS:
        (pre_target / legacy).mkdir(parents=True, exist_ok=True)
        (pre_target / legacy / "old.txt").write_text("stale", encoding="utf-8")

    events = []

    def fake_sync(root=fake_root, embed_dir=None):
        events.append(("sync", Path(root)))
        return 10

    def fake_run(args, cwd=fake_root, timeout=300, **kwargs):
        events.append(("run", list(args), Path(cwd), kwargs.get("env")))

    monkeypatch.setattr(install_mod, "ROOT", fake_root)
    monkeypatch.setattr(install_mod, "sync_service_bundle", fake_sync)
    monkeypatch.setattr(install_mod, "run", fake_run)
    monkeypatch.setenv("MYGO_UPDATER_PRIVATE_KEY", "test-ed25519-secret")
    monkeypatch.setenv("GH_TOKEN", "ghp_test_secret")

    target = install_mod.install(str(sandbox), check_only=False)
    assert target == pre_target.resolve()
    assert events[0] == ("sync", fake_root)
    # Frontend build runs first under a sanitized env without release secrets.
    assert events[1][0] == "run"
    assert events[1][1][1:] == ["run", "build"]
    assert events[1][2] == fake_root / "frontend"
    assert "MYGO_UPDATER_PRIVATE_KEY" not in (events[1][3] or {})
    assert "GH_TOKEN" not in (events[1][3] or {})
    # mygo build skips buildCommand and receives release secrets exclusively.
    assert events[2][0] == "run"
    assert events[2][1][:7] == [
        "go",
        "tool",
        "mygo",
        "build",
        "-skip-build-command",
        "-platform",
        f"{goos}/{goarch}",
    ]
    assert (events[2][3] or {}).get("MYGO_UPDATER_PRIVATE_KEY") == "test-ed25519-secret"
    assert (events[2][3] or {}).get("GH_TOKEN") == "ghp_test_secret"
    if goos == "darwin":
        assert "-skip-dmg" in events[2][1]
    elif goos == "windows":
        assert "-skip-installer" in events[2][1]

    expected_exec = runtime_bundle.app_executable(target / expected_app_name)
    assert events[3][:3] == ("run", [str(expected_exec), "--self-test"], target)

    # Enabling build_installer omits -skip-dmg / -skip-installer and uses extended timeout.
    events.clear()
    timeouts = []

    def fake_run_with_timeout(args, cwd=fake_root, timeout=300, **kwargs):
        events.append(("run", list(args), Path(cwd)))
        timeouts.append(timeout)

    monkeypatch.setattr(install_mod, "run", fake_run_with_timeout)
    install_mod.install(str(sandbox), check_only=False, build_installer=True)
    assert events[2][1] == [
        "go",
        "tool",
        "mygo",
        "build",
        "-skip-build-command",
        "-platform",
        f"{goos}/{goarch}",
    ]
    assert timeouts[1] == 600

    staged_names = sorted(p.name for p in target.iterdir())
    assert staged_names == sorted(
        [expected_app_name, "LICENSE", "NOTICE", "README.md", "third_party"]
    )
    package_mod.audit(target)


def test_package_stages_native_installer_updater_artifacts_and_optional_portable_zip(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(install_mod, "_host_goarch", lambda: "amd64")

    fake_root = tmp_path / "repo"
    (fake_root / "third_party").mkdir(parents=True)
    (fake_root / "third_party/rclone.LICENSE").write_text("MIT\n", encoding="utf-8")
    for name in ("README.md", "LICENSE", "NOTICE"):
        (fake_root / name).write_text(name + "\n", encoding="utf-8")
    (fake_root / "console").mkdir(parents=True)
    (fake_root / "console/mygo.json").write_text(
        json.dumps({"name": "ColabOne", "slug": "colabone", "version": "0.1.7"}),
        encoding="utf-8",
    )

    dist_dir = fake_root / "console/dist/windows-amd64"
    dist_dir.mkdir(parents=True)
    (dist_dir / "ColabOne.exe").write_bytes(b"pe-stub")
    (dist_dir / "colabone-setup-0.1.7-amd64.exe").write_bytes(b"nsis-installer-stub")
    (dist_dir / ".mygo-files").write_text("ColabOne.exe\nLICENSE\nNOTICE\nREADME.md\nthird_party\n", encoding="utf-8")
    (dist_dir / "colabone-0.1.7-windows-amd64.tar.gz").write_bytes(b"tar-stub")
    (dist_dir / "colabone-0.1.6-to-0.1.7-windows-amd64.delta").write_bytes(b"delta-stub")
    (dist_dir / "update-windows-amd64.json").write_text(
        json.dumps(
            {
                "version": "0.1.7",
                "url": "https://example.invalid/colabone-0.1.7-windows-amd64.tar.gz",
                "size": 8,
                "signature": "sig",
                "signature2": "sig2",
                "deltas": [
                    {
                        "from": "0.1.6",
                        "url": "https://example.invalid/colabone-0.1.6-to-0.1.7-windows-amd64.delta",
                        "size": 10,
                        "signature": "dsig",
                        "signature2": "dsig2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(install_mod, "ROOT", fake_root)
    monkeypatch.setattr(install_mod, "sync_service_bundle", lambda root=fake_root, embed_dir=None: 10)
    monkeypatch.setattr(install_mod, "run", lambda args, cwd=fake_root, timeout=300, **kw: None)

    out_dir = tmp_path / "out"
    package_mod.main(["--out", str(out_dir)])

    installer_path = out_dir / "ColabOne-0.1.7-windows-x64-setup.exe"
    assert installer_path.is_file()
    assert installer_path.read_bytes() == b"nsis-installer-stub"
    assert not (out_dir / "ColabOne-0.1.7-windows-x64.zip").exists()
    assert (out_dir / "colabone-0.1.7-windows-amd64.tar.gz").is_file()
    assert (out_dir / "colabone-0.1.6-to-0.1.7-windows-amd64.delta").is_file()
    assert (out_dir / "update-windows-amd64.json").is_file()

    # Passing --portable-zip emits the portable zip alongside the native installer.
    portable_out = tmp_path / "out-portable"
    package_mod.main(["--out", str(portable_out), "--portable-zip"])
    assert (portable_out / "ColabOne-0.1.7-windows-x64-setup.exe").is_file()
    zip_path = portable_out / "ColabOne-0.1.7-windows-x64.zip"
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path) as zf:
        assert "ColabOne/.mygo-files" in set(zf.namelist())

    # If updater artifact staging fails after copying the installer, out dir is rolled back cleanly.
    (dist_dir / "colabone-0.1.7-windows-amd64.tar.gz").unlink()
    failed_out = tmp_path / "out-failed"
    with pytest.raises(RuntimeError, match="missing archive"):
        package_mod.main(["--out", str(failed_out)])
    assert list(failed_out.iterdir()) == []


def test_check_runs_pure_go_pipeline_without_bridge(monkeypatch):
    events = []
    committed_bridge = install_mod.ROOT / "frontend" / "src" / "colabOneBridge.ts"
    bridge_bytes = committed_bridge.read_bytes()

    def fake_check_bundle(root=install_mod.ROOT, embed_dir=None):
        events.append(("check_bundle", Path(root)))
        return 27

    def fake_run(args, cwd=install_mod.ROOT, timeout=300, **kwargs):
        events.append(("run", list(args), Path(cwd)))
        if args[:4] == ["go", "tool", "mygo", "generate"] and "-o" in args:
            out_path = Path(args[args.index("-o") + 1])
            out_path.write_bytes(bridge_bytes)

    monkeypatch.setattr(install_mod, "check_service_bundle", fake_check_bundle)
    monkeypatch.setattr(install_mod, "run", fake_run)

    install_mod.check()

    assert events[0][0] == "run"
    compileall_args = events[0][1]
    assert "compileall" in compileall_args
    assert "bridge" not in compileall_args
    assert {"server", "common", "tools"}.issubset(set(compileall_args))

    assert events[1] == ("check_bundle", install_mod.ROOT)
    assert events[2][1][:4] == ["go", "tool", "mygo", "generate"]
    assert "-o" in events[2][1]
    assert events[-1] == ("run", ["go", "run", ".", "--self-test"], install_mod.ROOT / "console")
    for kind, *rest in events:
        if kind == "run":
            assert not any("bridge" in str(arg) for arg in rest[0])


def test_verify_mygo_bindings_fails_when_output_missing_or_drifted(tmp_path, monkeypatch):
    fake_root = tmp_path / "repo"
    committed = fake_root / "frontend" / "src" / "colabOneBridge.ts"
    committed.parent.mkdir(parents=True)
    committed.write_text("// committed\n", encoding="utf-8")
    (fake_root / "console").mkdir()
    monkeypatch.setattr(install_mod, "ROOT", fake_root)

    # Case 1: generator exits 0 without writing the output file -> must fail loudly.
    monkeypatch.setattr(install_mod, "run", lambda args, cwd=fake_root, **kw: None)
    with pytest.raises(RuntimeError, match="did not produce output file"):
        install_mod._verify_mygo_bindings_up_to_date()

    # Case 2: generator writes drifted content -> must fail loudly without overwriting committed file.
    def fake_run_drift(args, cwd=fake_root, **kw):
        out_path = Path(args[args.index("-o") + 1])
        out_path.write_text("// drifted\n", encoding="utf-8")

    monkeypatch.setattr(install_mod, "run", fake_run_drift)
    with pytest.raises(RuntimeError, match="out of date"):
        install_mod._verify_mygo_bindings_up_to_date()
    assert committed.read_text(encoding="utf-8") == "// committed\n"


def test_check_service_bundle_detects_drift_without_mutating(tmp_path):
    from tools.sync_service_bundle import check_service_bundle, sync_service_bundle

    (tmp_path / "server").mkdir()
    (tmp_path / "common").mkdir()
    (tmp_path / "catalog").mkdir()
    (tmp_path / "server" / "app.py").write_text("x = 1\n", encoding="utf-8")
    embed = tmp_path / "embedded"

    assert sync_service_bundle(tmp_path, embed) == 1
    assert check_service_bundle(tmp_path, embed) == 1

    # Drift in source must fail read-only check and NOT overwrite embedded/.
    (tmp_path / "server" / "app.py").write_text("x = 2\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="mismatched=server/app.py"):
        check_service_bundle(tmp_path, embed)
    assert (embed / "server" / "app.py").read_text(encoding="utf-8") == "x = 1\n"


def test_live_acceptance_module_has_no_bridge_dependency_and_validates_budget(monkeypatch):
    assert live_acceptance.SMOKE_MODEL["id"] == "qwen25-05b"
    monkeypatch.delenv("COLABONE_ACCEPTANCE_URL", raising=False)
    monkeypatch.delenv("COLABONE_ACCEPTANCE_TOKEN", raising=False)

    monkeypatch.setattr(sys, "argv", ["live_acceptance.py", "--max-cu", "6"])
    with pytest.raises(SystemExit, match="within 5 CU"):
        live_acceptance.main()

    monkeypatch.setattr(sys, "argv", ["live_acceptance.py", "--max-cu", "5"])
    with pytest.raises(SystemExit, match="pure Go"):
        live_acceptance.main()


def test_check_host_scope_runs_native_go_and_host_packaging_contracts_only(monkeypatch):
    calls: list[tuple[list[str], Path]] = []
    bundle_checks: list[Path] = []

    monkeypatch.setattr(
        install_mod, "check_service_bundle", lambda root: bundle_checks.append(root)
    )
    monkeypatch.setattr(
        install_mod,
        "run",
        lambda args, cwd=install_mod.ROOT, **kw: calls.append((list(args), Path(cwd))),
    )

    install_mod.check(with_e2e=False, scope="host")

    assert bundle_checks == [install_mod.ROOT]
    assert calls == [
        (["go", "vet", "./..."], install_mod.ROOT / "console"),
        (["go", "test", "./..."], install_mod.ROOT / "console"),
        (
            [sys.executable, "-m", "pytest", "-q", *install_mod.COLABONE_HOST_PYTEST_TARGETS],
            install_mod.ROOT,
        ),
    ]
    # Host scope must never run remote Linux server/ pytest or frontend E2E unless requested.
    assert not any("tests" in args and args[-1] == "tests" for args, _ in calls)
    assert not any("playwright" in args for args, _ in calls)

    with pytest.raises(ValueError, match="Unsupported check scope"):
        install_mod.check(scope="unknown")


def test_conftest_defers_server_and_pydantic_imports_for_minimal_host_runners():
    import ast

    conftest_path = install_mod.ROOT / "tests" / "conftest.py"
    tree = ast.parse(conftest_path.read_text(encoding="utf-8"))
    top_level_imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level_imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_level_imports.append(node.module)
    for forbidden in ("common.models", "server", "pydantic", "fastapi", "httpx"):
        assert not any(
            mod == forbidden or mod.startswith(f"{forbidden}.")
            for mod in top_level_imports
        ), f"tests/conftest.py must import {forbidden!r} lazily inside fixtures"


def test_run_pytest_retries_only_small_lastfailed_sets_and_never_masks_collection_errors(
    tmp_path, monkeypatch
):
    import subprocess

    monkeypatch.setattr(install_mod, "ROOT", tmp_path)
    monkeypatch.setattr(install_mod.time, "sleep", lambda _s: None)
    cache_file = tmp_path / ".pytest_cache" / "v" / "cache" / "lastfailed"
    cache_file.parent.mkdir(parents=True)

    # Case 1: 1 transient failure succeeds on --lf retry.
    calls: list[list[str]] = []

    def fake_run_flake(args, **kw):
        calls.append(list(args))
        if len(calls) == 1:
            cache_file.write_text('{"tests/test_a.py::test_flake": true}', encoding="utf-8")
            raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(install_mod, "run", fake_run_flake)
    install_mod._run_pytest(("tests",), reruns=1, durations=10)
    assert len(calls) == 2
    assert "--durations=10" in calls[0]
    assert "--lf" in calls[1] and "--lfnf=none" in calls[1]

    # Case 2: stale lastfailed from an earlier run is cleared before running, so a
    # collection/syntax error that writes no new lastfailed must NOT retry.
    calls.clear()
    cache_file.write_text('{"tests/test_old.py::test_stale": true}', encoding="utf-8")

    def fake_run_collection_error(args, **kw):
        calls.append(list(args))
        raise subprocess.CalledProcessError(2, args)

    monkeypatch.setattr(install_mod, "run", fake_run_collection_error)
    with pytest.raises(subprocess.CalledProcessError):
        install_mod._run_pytest(("tests",), reruns=1)
    assert len(calls) == 1

    # Case 3: systemic failure (> COLABONE_MAX_PYTEST_RERUN_FAILURES) must NOT retry.
    calls.clear()
    many = {f"tests/test_a.py::test_{i}": True for i in range(install_mod.COLABONE_MAX_PYTEST_RERUN_FAILURES + 1)}

    def fake_run_systemic(args, **kw):
        calls.append(list(args))
        cache_file.write_text(json.dumps(many), encoding="utf-8")
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(install_mod, "run", fake_run_systemic)
    with pytest.raises(subprocess.CalledProcessError):
        install_mod._run_pytest(("tests",), reruns=1)
    assert len(calls) == 1


def test_stage_mygo_updater_artifacts_rolls_back_partial_copies_and_ignores_unreferenced_deltas(
    tmp_path, monkeypatch
):
    platform_dir = tmp_path / "console-dist" / "windows-amd64"
    platform_dir.mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()

    (platform_dir / "colabone-0.1.7-windows-amd64.tar.gz").write_bytes(b"archive")
    (platform_dir / "colabone-0.1.6-to-0.1.7-windows-amd64.delta").write_bytes(b"delta-valid")
    (platform_dir / "colabone-0.1.5-to-0.1.7-windows-amd64.delta").write_bytes(b"delta-stray")
    (platform_dir / "update-windows-amd64.json").write_text(
        json.dumps(
            {
                "version": "0.1.7",
                "url": "https://example.invalid/colabone-0.1.7-windows-amd64.tar.gz",
                "size": 7,
                "signature": "sig",
                "signature2": "sig2",
                "deltas": [
                    {
                        "from": "0.1.6",
                        "url": "https://example.invalid/colabone-0.1.6-to-0.1.7-windows-amd64.delta",
                        "size": 11,
                        "signature": "dsig",
                        "signature2": "dsig2",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # Unreferenced stray delta file must not be staged.
    copied = package_mod.stage_mygo_updater_artifacts(
        platform_dir, out, "0.1.7", "windows", "amd64"
    )
    assert [p.name for p in copied] == [
        "colabone-0.1.7-windows-amd64.tar.gz",
        "colabone-0.1.6-to-0.1.7-windows-amd64.delta",
        "update-windows-amd64.json",
    ]
    assert not (out / "colabone-0.1.5-to-0.1.7-windows-amd64.delta").exists()

    # Mid-copy error must clean up earlier copied updater files in out.
    fail_out = tmp_path / "fail-out"
    fail_out.mkdir()
    real_copy2 = package_mod.shutil.copy2

    def fail_on_manifest(src, dst, *a, **kw):
        if Path(src).name == "update-windows-amd64.json":
            raise OSError("disk full")
        return real_copy2(src, dst, *a, **kw)

    monkeypatch.setattr(package_mod.shutil, "copy2", fail_on_manifest)
    with pytest.raises(OSError, match="disk full"):
        package_mod.stage_mygo_updater_artifacts(
            platform_dir, fail_out, "0.1.7", "windows", "amd64"
        )
    assert list(fail_out.iterdir()) == []


def test_runtime_bundle_ps1_encoding_timeout_and_localappdata_stripping(
    tmp_path, monkeypatch
):
    import subprocess

    fake_home = tmp_path / "home"
    with monkeypatch.context() as mp:
        mp.setattr(Path, "home", classmethod(lambda cls: fake_home))
        mp.setenv("LOCALAPPDATA", "   ")
        mp.setattr(runtime_bundle, "desktop_folder", lambda: fake_home / "Desktop")

        for plat, expected_dir in (
            ("darwin", fake_home / "Library" / "Application Support"),
            ("win32", fake_home / "AppData" / "Local"),
            ("linux", fake_home / ".local" / "share"),
        ):
            mp.setattr(sys, "platform", plat)
            paths = runtime_bundle.ColabOneInstallPaths()
            assert paths.local_appdata == expected_dir

    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = list(cmd)
        captured["kwargs"] = dict(kwargs)
        return subprocess.CompletedProcess(cmd, 0, stdout="C:\\Users\\张三\\Desktop\n", stderr="")

    monkeypatch.setattr(runtime_bundle.shutil, "which", lambda name: "/usr/bin/pwsh")
    monkeypatch.setattr(runtime_bundle.subprocess, "run", fake_run)
    res = runtime_bundle.run_ps1("Write-Output 'ok'", ["arg1"], timeout=45)
    assert res.returncode == 0
    assert captured["kwargs"]["timeout"] == 45
    assert captured["kwargs"]["encoding"] == "utf-8"
    assert "UTF8Encoding" in captured["cmd"][3]

    monkeypatch.setattr(sys, "platform", "win32")
    desk = runtime_bundle.desktop_folder()
    assert desk == Path("C:\\Users\\张三\\Desktop")
    assert captured["kwargs"]["encoding"] == "utf-8"
    assert "UTF8Encoding" in captured["cmd"][3]


def test_benchmark_avatar_mini_handles_zero_elapsed_and_stop_process_race():
    import os
    from tools import benchmark_avatar_mini as bench
    from tools import benchmark_avatar_mini_live as bench_live

    chunks = [
        {"index": i, "frames": 13 if i == 0 else 12, "sent_s": 0.0, "received_s": 1.0}
        for i in range(120)
    ]
    summary = bench.colabone_benchmark_summary(
        chunks, requested_chunks=120, warmup_chunks=20, paced=True
    )
    assert summary["steady_fps"] is None
    assert summary["stable_delivery"] is False

    class _VanishingProc:
        pid = 999999
        def poll(self):
            return None
        def wait(self, timeout=None):
            return 0

    real_killpg = getattr(os, "killpg", None)
    if real_killpg is not None:
        from unittest.mock import patch
        with patch.object(bench_live.os, "killpg", side_effect=ProcessLookupError):
            bench_live.colabone_stop_owned_process(_VanishingProc())


def test_prepare_cast_handles_null_notes_bool_height_broken_siblings_and_stage_cleanup(
    tmp_path, monkeypatch
):
    import hashlib
    import importlib.util

    script_path = (
        install_mod.ROOT
        / ".agents/skills/colabone-import-character/scripts/prepare_cast.py"
    )
    spec = importlib.util.spec_from_file_location("colabone_prepare_cast_test", script_path)
    assert spec is not None and spec.loader is not None
    cast_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cast_mod)

    lib = tmp_path / "refs"
    broken = lib / "00-broken"
    broken.mkdir(parents=True)
    (broken / "profile.json").write_text("{corrupt-json", encoding="utf-8")

    valid = lib / "01-alice"
    valid.mkdir(parents=True)
    img_bytes = b"\x89PNG\r\n\x1a\nfake-image"
    (valid / "front.png").write_bytes(img_bytes)
    img_sha = hashlib.sha256(img_bytes).hexdigest()
    (valid / "profile.json").write_text(
        json.dumps(
            {
                "name": "Alice",
                "notes": None,
                "heightCm": True,
                "cover": "front.png",
                "photos": [{"path": "front.png", "sha256": img_sha}],
            }
        ),
        encoding="utf-8",
    )

    # Broken sibling profile must not abort locating Alice.
    folder, profile = cast_mod.locate("Alice", lib, None)
    assert folder == valid.resolve()

    # Run main --check: notes=None and heightCm=True must NOT trigger staging or corrupt notes.
    monkeypatch.setattr(cast_mod, "GTA", tmp_path / "missing-gta")
    monkeypatch.setattr(
        cast_mod.subprocess,
        "check_output",
        lambda cmd, **kw: "C:\\fake\\alice\n",
    )
    monkeypatch.setattr(
        sys, "argv", ["prepare_cast.py", "Alice", "--root", str(lib), "--check"]
    )
    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        cast_mod.main()
    payload = json.loads(buf.getvalue())
    assert payload["needs_staging"] is False
    assert payload["temporary_copy"] is None
    assert payload["select_folder"] == "C:\\fake\\alice"

    # Failed stage() must remove its temporary colabone-cast-* directory.
    created_dirs: list[Path] = []
    real_mkdtemp = cast_mod.tempfile.mkdtemp

    def track_mkdtemp(**kw):
        d = real_mkdtemp(dir=str(tmp_path), **kw)
        created_dirs.append(Path(d))
        return d

    monkeypatch.setattr(cast_mod.tempfile, "mkdtemp", track_mkdtemp)
    with pytest.raises(ValueError, match="复制期间照片已改变"):
        cast_mod.stage(valid, profile, {"front.png": "0" * 64})
    assert len(created_dirs) == 1
    assert not created_dirs[0].exists()
