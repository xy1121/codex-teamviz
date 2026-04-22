#!/usr/bin/env python3
"""Install Codex TeamViz into a user's Codex CLI home."""

from __future__ import annotations

import argparse
import os
import shutil
import re
import sys
from pathlib import Path


PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SKILL_NAMES = ["codex-teamviz"]
LEGACY_SKILL_NAMES = ["teamviz-observer"]


def ignore_runtime(_, names):
    ignored = {"data", "dist", "__pycache__", ".git", ".DS_Store"}
    return {name for name in names if name in ignored}


def ensure_mcp_entry(config_path: Path, server_script: Path, python_executable: str) -> None:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if config_path.exists():
        text = config_path.read_text(encoding="utf-8")
    else:
        text = ""
    server_path = server_script.resolve().as_posix()
    python_path = Path(python_executable).resolve().as_posix()

    block = (
        "\n[mcp_servers.teamviz]\n"
        f'command = "{python_path}"\n'
        f'args = [ "{server_path}" ]\n'
    )
    pattern = re.compile(r"\n?\[mcp_servers\.teamviz\]\n(?:.*\n)*?(?=\n\[|$)", re.MULTILINE)
    if pattern.search(text):
        text = pattern.sub(block, text)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        text += block
    config_path.write_text(text, encoding="utf-8")


def copy_plugin(target_root: Path) -> Path:
    dest = target_root / "plugins" / "teamviz"
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(PLUGIN_ROOT, dest, ignore=ignore_runtime)
    return dest


def copy_skills(target_root: Path, plugin_root: Path) -> None:
    skills_root = target_root / "skills"
    skills_root.mkdir(parents=True, exist_ok=True)
    for skill_name in LEGACY_SKILL_NAMES:
        legacy = skills_root / skill_name
        if legacy.exists():
            shutil.rmtree(legacy)
    for skill_name in SKILL_NAMES:
        src = plugin_root / "skills" / skill_name
        if not src.exists():
            continue
        dest = skills_root / skill_name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(src, dest, ignore=ignore_runtime)


def main() -> int:
    default_codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    parser = argparse.ArgumentParser(description="Install Codex TeamViz for Codex CLI.")
    parser.add_argument("--codex-home", default=str(default_codex_home), help="Target Codex home directory")
    args = parser.parse_args()

    codex_home = Path(args.codex_home).expanduser().resolve()
    installed_plugin = copy_plugin(codex_home)
    copy_skills(codex_home, installed_plugin)
    ensure_mcp_entry(
        codex_home / "config.toml",
        installed_plugin / "scripts" / "teamviz_server.py",
        sys.executable,
    )

    print(f"Installed plugin to {installed_plugin}")
    print(f"Installed skills: {', '.join(SKILL_NAMES)}")
    print(f"Updated config: {codex_home / 'config.toml'}")
    print(f"Configured Python runtime: {Path(sys.executable).resolve()}")
    print("Open a new terminal and run: codex mcp list")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
