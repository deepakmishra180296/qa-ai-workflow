#!/usr/bin/env python3
"""Builds every <type>-test-scenarios skill from source/shared.md, source/defaults.txt and source/<type>.txt.

Run:  python3 build.py
Output: skills/<name>/SKILL.md
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent
SOURCE = ROOT / "source"
SKILLS = ROOT / "skills"
DEFAULTS_FILE = SOURCE / "defaults.txt"
PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
MAX_NESTING = 5


def main():
    template = (SOURCE / "shared.md").read_text()
    defaults = read_values(DEFAULTS_FILE)
    type_files = sorted(f for f in SOURCE.glob("*.txt") if f != DEFAULTS_FILE)
    if not type_files:
        sys.exit("No type files found in source/")
    for type_file in type_files:
        values = {**defaults, **read_values(type_file)}
        check_no_unknown_keys(type_file, values, template)
        skill = render(template, values, type_file.name)
        write_skill(values["name"], skill)
    print(f"Built {len(type_files)} skills into {SKILLS}")


def read_values(path):
    values, key = {}, None
    for line in path.read_text().splitlines():
        if line.startswith("@@ "):
            key = line[3:].strip()
            values[key] = []
        elif key is not None:
            values[key].append(line)
    return {k: "\n".join(lines).strip("\n") for k, lines in values.items()}


def check_no_unknown_keys(type_file, values, template):
    used = set(PLACEHOLDER.findall(template))
    for value in values.values():
        used.update(PLACEHOLDER.findall(value))
    unknown = sorted(set(values) - used)
    if unknown:
        sys.exit(f"{type_file.name}: unknown keys {unknown} (typo, or not used in shared.md)")


def render(template, values, source_name):
    text = drop_empty_placeholder_lines(template, values)
    for _ in range(MAX_NESTING):
        filled = PLACEHOLDER.sub(lambda m: lookup(values, m.group(1), source_name), text)
        if filled == text:
            return filled
        text = filled
    sys.exit(f"{source_name}: placeholders nested too deeply")


def drop_empty_placeholder_lines(template, values):
    def is_empty_slot(line):
        match = PLACEHOLDER.fullmatch(line.strip())
        return match is not None and values.get(match.group(1), None) == ""

    return "\n".join(line for line in template.splitlines() if not is_empty_slot(line))


def lookup(values, key, source_name):
    if key not in values:
        sys.exit(f"{source_name}: missing value for {{{{{key}}}}}")
    return values[key]


def write_skill(name, skill):
    skill_path = SKILLS / name / "SKILL.md"
    skill_path.parent.mkdir(parents=True, exist_ok=True)
    skill_path.write_text(skill.rstrip("\n") + "\n")


if __name__ == "__main__":
    main()
