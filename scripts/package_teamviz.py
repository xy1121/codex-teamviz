#!/usr/bin/env python3
"""Create a clean distributable zip for Codex TeamViz."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
DIST_ROOT = PLUGIN_ROOT / "dist"
MANIFEST_PATH = PLUGIN_ROOT / ".codex-plugin" / "plugin.json"

EXCLUDED_NAMES = {
    ".git",
    ".DS_Store",
    "__pycache__",
    "data",
    "dist",
}

EXCLUDED_SUFFIXES = {
    ".log",
    ".pyc",
    ".pyo",
    ".pyd",
}


def should_skip(path: Path) -> bool:
    if any(part in EXCLUDED_NAMES for part in path.parts):
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def plugin_version() -> str:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return str(payload["version"])


def stage_source(target_root: Path) -> Path:
    stage_root = target_root / "codex-teamviz"
    stage_root.mkdir(parents=True, exist_ok=True)

    for source in PLUGIN_ROOT.rglob("*"):
        relative = source.relative_to(PLUGIN_ROOT)
        if not relative.parts:
            continue
        if should_skip(relative):
            continue
        destination = stage_root / relative
        if source.is_dir():
            destination.mkdir(parents=True, exist_ok=True)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)

    return stage_root


def main() -> int:
    version = plugin_version()
    DIST_ROOT.mkdir(parents=True, exist_ok=True)
    archive_base = DIST_ROOT / f"codex-teamviz-v{version}"
    archive_path = Path(f"{archive_base}.zip")

    if archive_path.exists():
        archive_path.unlink()

    with tempfile.TemporaryDirectory(prefix="teamviz-package-") as temp_dir:
        temp_root = Path(temp_dir)
        stage_root = stage_source(temp_root)
        shutil.make_archive(str(archive_base), "zip", root_dir=stage_root.parent, base_dir=stage_root.name)

    print(f"Created release package: {archive_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
