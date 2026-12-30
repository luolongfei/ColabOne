#!/usr/bin/env python3
"""Resolve one GTA costume sheet for ColabOne's native folder importer (WSL)."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

MIB = 1024 * 1024
GTA = Path.home() / "code/GTA"


def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2 * MIB:
        raise ValueError(f"需要 2 MiB 以内的常规文件 {path}")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(f"无效的 JSON 对象 {path}")
    return data


def from_windows(value):
    """Only map the current WSL distro and local drives. No network shares."""
    value = value.replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", value):
        return Path("/mnt") / value[0].lower() / value[3:].lstrip("/")
    distro = os.environ.get("WSL_DISTRO_NAME", "Ubuntu-24.04")
    for prefix in (f"//wsl.localhost/{distro}/", f"//wsl$/{distro}/"):
        if value.casefold().startswith(prefix.casefold()):
            return Path("/" + value[len(prefix):].lstrip("/"))
    if value.startswith("/") and not value.startswith("//"):
        return Path(value)
    raise ValueError("请指定本机或当前 WSL 内的角色库")


def linked_root(settings):
    if settings:
        path = from_windows(settings)
    else:
        # A standalone skill installed in the user's .codex can infer the profile.
        home = next((p.parent for p in Path(__file__).resolve().parents if p.name == ".codex"), None)
        if not home:
            return None
        path = home / "AppData/Local/ColabOne/drama-library.json"
    if not path.is_file():
        return None
    directory = read_json(path).get("directory")
    return from_windows(directory).resolve() if directory else None


def locate(name, source, linked):
    roots = [source] if source else [
        GTA / ".asset-store/character-references",
        Path.home() / "3d-data/asset-store/character-references",
        linked,
    ]
    hits = {}
    for root in dict.fromkeys(roots):
        if not root or not root.is_dir():
            continue
        root = root.resolve()
        single_dir = (root / "profile.json").is_file()
        candidates = [root] if single_dir else sorted(root.iterdir())
        for folder in candidates:
            manifest = folder / "profile.json"
            if folder.is_symlink() or not manifest.is_file():
                continue
            try:
                data = read_json(manifest)
            except (OSError, ValueError):
                if single_dir and source is not None:
                    raise
                continue
            if str(data.get("name", "")).strip() == name:
                hits[folder] = data
    if len(hits) != 1:
        if hits:
            raise ValueError("同名资料不止一套，请核对后用 --root 指定单人目录 " + "、".join(map(str, hits)))
        raise ValueError(f"没有找到名为「{name}」的角色清单，请核对姓名或定妆源目录")
    return next(iter(hits.items()))


def validate_path(folder, rel):
    if (not isinstance(rel, str) or any(ch in rel for ch in '\\:*?"<>|')
            or any(not p or p in (".", "..") or p.endswith((".", " ")) for p in rel.split("/"))
            or any(ord(ch) < 32 for ch in rel)):
        raise ValueError(f"无效的相对路径 {rel!r}")
    image = folder
    for part in rel.split("/"):
        image /= part
        if image.is_symlink():
            raise ValueError(f"照片路径包含符号链接 {rel}")
    if (not image.is_file() or image.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp")
            or not 0 < image.stat().st_size <= 24 * MIB):
        raise ValueError(f"照片缺失、格式不支持或大小异常 {rel}")
    return image


def verify(folder, profile):
    photos = profile.get("photos")
    if not isinstance(photos, list) or not 1 <= len(photos) <= 4096:
        raise ValueError("缺少可用的照片清单或照片超过片场上限")
    paths, seen, groups = {}, set(), Counter()
    supplied = 0
    for item in photos:
        if not isinstance(item, dict):
            raise ValueError("照片清单的条目须为对象")
        rel = item.get("path")
        image = validate_path(folder, rel)
        if rel.casefold() in seen:
            raise ValueError(f"重复的照片路径 {rel}")
        seen.add(rel.casefold())
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        expected = item.get("sha256")
        if expected:
            if digest != str(expected).lower():
                raise ValueError(f"SHA-256 与清单不符 {rel}")
            supplied += 1
        paths[rel] = digest
        groups[str(Path(rel).parent)] += 1
    if profile.get("cover") and profile["cover"] not in paths:
        raise ValueError("封面不在定妆清单内")
    return paths, supplied, groups


def has_extras(folder, paths):
    # WebView hands the application every file in the selected directory.
    for file in folder.rglob("*"):
        if file.is_symlink():
            return True
        if not file.is_dir():
            rel = file.relative_to(folder).as_posix()
            if rel != "profile.json" and rel not in paths:
                return True
    return False


def stage(folder, profile, paths):
    # Use a private, new directory only when the original is unsuitable.
    out = Path(tempfile.mkdtemp(prefix="colabone-cast-"))
    try:
        for rel, expected in paths.items():
            data = validate_path(folder, rel).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"复制期间照片已改变 {rel}")
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (out / "profile.json").write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
        return out
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)
        raise


def main():
    parser = argparse.ArgumentParser(description="按姓名核对一名角色，给出短剧片场文件夹选择器所需的路径")
    parser.add_argument("name")
    parser.add_argument("--settings", help="本机 ColabOne 的 drama-library.json 路径（Windows 或 WSL）")
    parser.add_argument("--root", type=Path, help="仅从此 WSL 定妆库或单人目录查找")
    parser.add_argument("--check", action="store_true", help="只读检查，禁止创建临时副本")
    args = parser.parse_args()
    name = args.name.strip()
    if not name or len(name.encode("utf-16-le")) > 100 or any(ord(c) < 32 for c in name):
        raise ValueError("请输入片场可完整保存的角色名，最多 50 个字符")
    linked = linked_root(args.settings)
    folder, profile = locate(name, args.root, linked)
    paths, supplied, groups = verify(folder, profile)
    ids = set()
    for file in (GTA / "content/characters").glob("*/*/asset.json"):
        try:
            asset = read_json(file)
        except (OSError, ValueError):
            continue
        asset_id = asset.get("id")
        if asset.get("displayName") == name and isinstance(asset_id, str) and asset_id:
            ids.add(asset_id)
    if len(ids) > 1:
        raise ValueError("GTA 存在多个同名角色编号，请核对身份 " + "、".join(sorted(ids)))
    notes = (profile.get("notes") or "").strip()
    height = profile.get("heightCm")
    notes_changed = False
    # Folder imports use notes, while linked catalogs read height separately.
    if (
        isinstance(height, (int, float))
        and not isinstance(height, bool)
        and math.isfinite(height)
        and height > 0
        and str(height) not in notes
    ):
        profile["notes"] = f"{height} cm" + ("。" + notes if notes else "")
        notes_changed = True
    isolated = notes_changed or has_extras(folder, paths)
    chosen = folder
    if isolated:
        chosen = None if args.check else stage(folder, profile, paths)
    print(json.dumps({
        "name": name, "gta_id": next(iter(ids), None), "status": profile.get("status"),
        "source": str(folder), "linked": linked in (folder, folder.parent),
        "photos": len(paths), "verified_sha256": supplied, "distinct_images": len(set(paths.values())),
        "cover": profile.get("cover"), "groups": groups, "files_to_select": len(paths) + 1,
        "needs_staging": isolated, "temporary_copy": str(chosen) if chosen and isolated else None,
        "select_folder": subprocess.check_output(["/usr/bin/wslpath", "-w", str(chosen)],
                                                text=True).rstrip("\n") if chosen else None,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, AttributeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"无法准备角色资料，未向片场导入。{exc}")
