#!/usr/bin/env python3
"""Packages skills into upload-ready plugin folders and zips.

Run:  python3 package_plugins.py        (run build.py first if you changed source/)
Output: plugins/<name>/.claude-plugin/plugin.json + plugins/<name>/skills/<name>/ (whole skill folder),
        plugins/<name>.zip with the same content at the zip root (for "add as plugin"),
        and plugins/skill-zips/<name>.zip with only the skill folder, no manifest (for "upload new version" of a skill).
"""
import json
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
SKILLS = ROOT / "skills"
OUT = ROOT / "plugins"
VERSION = "2.0.0"
PACKAGED = [
    "functional-test-scenarios", "api-test-scenarios", "security-test-scenarios",
    "accessibility-test-scenarios", "performance-test-scenarios",
    "compatibility-test-scenarios", "usability-test-scenarios", "test-case-design",
]


def description(skill_md):
    text = skill_md.read_text(encoding="utf-8")
    match = re.search(r'^description:\s*"(.*)"\s*$', text, re.M)
    if not match:
        raise SystemExit(f"{skill_md}: no description line in the frontmatter")
    return match.group(1).replace('\\"', '"')


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    for name in PACKAGED:
        src = SKILLS / name
        plugin = OUT / name
        shutil.copytree(src, plugin / "skills" / name,
                        ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc"))
        manifest = {"name": name, "version": VERSION, "description": description(src / "SKILL.md")}
        (plugin / ".claude-plugin").mkdir(parents=True)
        (plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with zipfile.ZipFile(OUT / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(plugin.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(plugin))
        skill_zip_dir = OUT / "skill-zips"
        skill_zip_dir.mkdir(exist_ok=True)
        with zipfile.ZipFile(skill_zip_dir / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted((plugin / "skills" / name).rglob("*")):
                if f.is_file():
                    z.write(f, Path(name) / f.relative_to(plugin / "skills" / name))
        print("packaged", name)


if __name__ == "__main__":
    main()
