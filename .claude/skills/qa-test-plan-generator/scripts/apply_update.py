#!/usr/bin/env python3
"""Apply an update patch to a test plan, so an update needs one Write instead of many edits.

Patch format (one operation per header line; row text follows on the next lines):

  @meta version 0.2               set front matter version and the "Draft x.y, date" status line
  @meta date 2026-12-12           set generated_on and the status line date
  @delete GAP-03                  delete the table row whose first cell holds GAP-03; for a GAP ID,
                                  also remove it from every Gaps cell (an empty cell becomes None)
  @replace FR-13                  replace the row whose first cell holds this ID by the lines that follow
  | FR-13 | Early resume | ... |
  @replace-line 21                replace line 21 of the current plan by the lines that follow
  - **Readiness:** ...
  @add gap                        append rows to the gap table (any new ID, e.g. GAP-90; run the
  | GAP-90 | ... |                validator with --fix afterwards to sort and renumber)
  @add feature                    append rows to the last feature catalogue table
  @add risk                       append rows to the risk table

Line numbers and IDs refer to the plan before the patch. Lines starting with # are comments.
Usage: apply_update.py PLAN PATCH [--dry-run]
Exit codes: 0 applied, 1 an ID or line was not found (nothing written), 2 file or patch syntax error.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ID_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)*[-_]\d+(?:\.\d+)*\b")
FIRST_CELL_RE = re.compile(r"^\|([^|]*)\|")
OP_RE = re.compile(r"^@(meta|delete|replace-line|replace|add)\s+(.+?)\s*$")


def parse_patch(text: str):
    ops, cur = [], None
    for raw in text.splitlines():
        if raw.startswith("#") and not raw.startswith("##"):
            continue
        m = OP_RE.match(raw)
        if m:
            cur = {"op": m.group(1), "arg": re.sub(r"\s+#.*$", "", m.group(2)).strip(), "lines": []}
            ops.append(cur)
        elif cur is not None:
            cur["lines"].append(raw)
        elif raw.strip():
            raise ValueError(f"text before the first @operation: {raw[:60]!r}")
    for op in ops:
        while op["lines"] and not op["lines"][-1].strip():
            op["lines"].pop()
        if op["op"] in ("replace", "replace-line", "add") and not op["lines"]:
            raise ValueError(f"@{op['op']} {op['arg']} has no lines after it")
        if op["op"] == "add" and op["arg"] not in ("gap", "feature", "risk"):
            raise ValueError(f"@add needs gap, feature or risk, got {op['arg']!r}")
    return ops


def index_ids(lines):
    """Map every ID found in a table row's first cell to that row's index."""
    ids = {}
    for i, ln in enumerate(lines):
        m = FIRST_CELL_RE.match(ln.strip())
        if m and not re.fullmatch(r"\s*:?-{3,}:?\s*", m.group(1)):
            for found in ID_RE.findall(m.group(1).replace("*", "")):
                ids.setdefault(found, i)
    return ids


def table_end(lines, section_rx, header_rx, last=False):
    """Index of the last row of the first (or last) table in a matching H2 section whose header matches."""
    section, found, i = "", None, 0
    while i < len(lines):
        ln = lines[i]
        m = re.match(r"^##\s+(.*)", ln)
        if m:
            section = m.group(1).lower()
        elif re.search(section_rx, section) and ln.strip().startswith("|") and re.search(header_rx, ln, re.I):
            j = i
            while j + 1 < len(lines) and lines[j + 1].strip().startswith("|"):
                j += 1
            found = j
            if not last:
                return found
            i = j
        i += 1
    return found


def apply(plan_text: str, ops):
    lines = plan_text.split("\n")
    ids = index_ids(lines)
    replace, delete, after, errors, notes = {}, set(), {}, [], []
    removed_gaps = set()
    for op in ops:
        kind, arg = op["op"], op["arg"]
        if kind == "meta":
            continue
        if kind in ("delete", "replace"):
            if arg not in ids:
                errors.append(f"@{kind} {arg}: no row or bullet with this ID")
                continue
            if kind == "delete":
                delete.add(ids[arg])
                if arg.startswith("GAP-"):
                    removed_gaps.add(arg)
            else:
                replace[ids[arg]] = op["lines"]
        elif kind == "replace-line":
            if not arg.isdigit() or not 1 <= int(arg) <= len(lines):
                errors.append(f"@replace-line {arg}: no such line")
                continue
            replace[int(arg) - 1] = op["lines"]
        elif kind == "add":
            if arg == "gap":
                idx = table_end(lines, r"\bgaps?\b|open question", r"severity")
            elif arg == "feature":
                idx = table_end(lines, r"feature", r"priority|focus", last=True)
            else:
                idx = table_end(lines, r"risk", r"mitigation")
            if idx is None:
                errors.append(f"@add {arg}: target table or list not found")
                continue
            after.setdefault(idx, []).extend(op["lines"])
    if errors:
        return None, errors
    out = []
    for i, ln in enumerate(lines):
        if i in delete:
            pass
        elif i in replace:
            out.extend(replace[i])
        else:
            out.append(ln)
        if i in after:
            out.extend(after[i])
    text = "\n".join(out)

    if removed_gaps:
        fixed = []
        for ln in text.split("\n"):
            if ln.strip().startswith("|"):
                cells = ln.strip().strip("|").split("|")
                if len(cells) >= 2 and any(g in cells[-1] for g in removed_gaps):
                    last = cells[-1]
                    for g in removed_gaps:
                        last = re.sub(r",?\s*\b" + re.escape(g) + r"\b", "", last)
                    last = last.strip(" ,")
                    cells[-1] = f" {last or 'None'} "
                    ln = "|" + "|".join(cells) + "|"
            fixed.append(ln)
        text = "\n".join(fixed)
        notes.append(f"removed {', '.join(sorted(removed_gaps))} from Gaps cells")

    for op in ops:
        if op["op"] != "meta":
            continue
        key, _, val = op["arg"].partition(" ")
        val = val.strip()
        if key == "version":
            text = re.sub(r'(?m)^version:\s*".*?"', f'version: "{val}"', text, count=1)
            text = re.sub(r"Draft \d+(?:\.\d+)?", f"Draft {val}", text, count=1)
        elif key == "date":
            text = re.sub(r'(?m)^generated_on:\s*".*?"', f'generated_on: "{val}"', text, count=1)
            text = re.sub(r"(Draft \d+(?:\.\d+)?, )\d{4}-\d{2}-\d{2}", rf"\g<1>{val}", text, count=1)
    counts = {k: sum(1 for o in ops if o["op"] == k) for k in ("delete", "replace", "replace-line", "add", "meta")}
    notes.insert(0, ", ".join(f"{v} {k}" for k, v in counts.items() if v))
    return text, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("plan", help="test plan to update in place")
    ap.add_argument("patch", help="patch file")
    ap.add_argument("--dry-run", action="store_true", help="print the result instead of writing it")
    args = ap.parse_args(argv)
    try:
        plan_text = Path(args.plan).read_text(encoding="utf-8")
        ops = parse_patch(Path(args.patch).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"apply_update: error: {exc}", file=sys.stderr)
        return 2
    text, notes = apply(plan_text, ops)
    if text is None:
        print("apply_update: nothing written:\n  " + "\n  ".join(notes), file=sys.stderr)
        return 1
    if args.dry_run:
        sys.stdout.write(text)
    else:
        Path(args.plan).write_text(text, encoding="utf-8")
        print("APPLIED: " + "; ".join(n for n in notes if n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
