#!/usr/bin/env python3
"""Compare two PRD snapshots section by section, for updating an existing test plan.

Prints the sections that were added, removed, or changed (only the changed lines, with
line numbers in the new snapshot), the requirement IDs they touch, and, with --plan, the
plan lines that cite those IDs. Unchanged sections are not printed, so only the changes
need analysis.

Usage: diff_prd.py OLD_SNAPSHOT NEW_SNAPSHOT [--plan PLAN.md] [--width N] [--json]
Exit codes: 0 changes found, 1 no changes, 2 file not found or unreadable.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
ID_RE = re.compile(r"\b(?:FR|NFR|REQ|US|UC|BR|AC|FEAT|EPIC|STORY)[-_]?\d{1,4}(?:\.\d{1,3})*\b|\bQA-F\d{2,3}\b")


def sections(text: str):
    """Return ordered {key: (title, start_line_1based, [(line_no, text), ...])}."""
    out, key, title, start, body = {}, "__preamble__", "(before first heading)", 1, []
    lines = text.splitlines()
    for i, ln in enumerate(lines, 1):
        m = HEADING_RE.match(ln)
        if m:
            out[key] = (title, start, body)
            title = m.group(2).strip()
            ids = ID_RE.findall(title)
            key = ids[0] if ids else re.sub(r"^\d+(\.\d+)*[.)]?\s*", "", title).lower()
            n, base = 2, key
            while key in out:
                key, n = f"{base}#{n}", n + 1
            start, body = i, []
        else:
            body.append((i, ln))
    out[key] = (title, start, body)
    return out


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def diff(old_text: str, new_text: str):
    old, new = sections(old_text), sections(new_text)
    result = {"added": [], "removed": [], "changed": [], "ids": set(), "new_lines": set()}
    for key, (title, start, body) in new.items():
        if key not in old:
            if any(t.strip() for _, t in body) or key != "__preamble__":
                result["added"].append({"title": title, "line": start,
                                        "lines": [(n, t) for n, t in body if t.strip()]})
                result["ids"] |= set(ID_RE.findall(title + " " + " ".join(t for _, t in body)))
                result["new_lines"] |= {start} | {n for n, _ in body}
            continue
        o_title, _, o_body = old[key]
        o_lines = [norm(t) for _, t in o_body if t.strip()]
        n_pairs = [(n, t) for n, t in body if t.strip()]
        n_lines = [norm(t) for _, t in n_pairs]
        if o_lines == n_lines and norm(o_title) == norm(title):
            continue
        sm = difflib.SequenceMatcher(a=o_lines, b=n_lines, autojunk=False)
        hunks = []
        for op, a1, a2, b1, b2 in sm.get_opcodes():
            if op == "equal":
                continue
            for k in range(a1, a2):
                hunks.append(("-", None, o_lines[k]))
                result["ids"] |= set(ID_RE.findall(o_lines[k]))
            for k in range(b1, b2):
                n, t = n_pairs[k]
                hunks.append(("+", n, t.strip()))
                result["ids"] |= set(ID_RE.findall(t))
                result["new_lines"].add(n)
        result["ids"] |= set(ID_RE.findall(title))
        result["changed"].append({"title": title, "line": start, "hunks": hunks})
    for key, (title, start, body) in old.items():
        if key not in new:
            result["removed"].append({"title": title, "line": start})
            result["ids"] |= set(ID_RE.findall(title + " " + " ".join(t for _, t in body)))
    return result


def affected_plan_lines(plan_text: str, ids: set, width: int = 0):
    rows = []
    for i, ln in enumerate(plan_text.splitlines(), 1):
        s = ln.strip()
        if not (s.startswith("|") or s.startswith(("-", "*"))):
            continue
        hit = set(ID_RE.findall(s)) & ids
        if hit:
            rows.append((i, s if not width or len(s) <= width else s[:width - 1] + "…"))
    return rows


def render(res, plan_rows) -> str:
    out = [f"changed sections: {len(res['changed'])} · added: {len(res['added'])} · removed: {len(res['removed'])}",
           "requirement IDs touched: " + (", ".join(sorted(res["ids"])) or "none")]
    for c in res["changed"]:
        out.append(f"\n~ CHANGED  L{c['line']} {c['title']}")
        out += [f"  {sign} {('L' + str(n)) if n else '    '} {t}" for sign, n, t in c["hunks"]]
    for a in res["added"]:
        out.append(f"\n+ ADDED    L{a['line']} {a['title']}")
        out += [f"  + L{n} {t.strip()}" for n, t in a["lines"]]
    for r in res["removed"]:
        out.append(f"\n- REMOVED  {r['title']}")
    if plan_rows is not None:
        out.append("\nplan lines citing these IDs:" if plan_rows else "\nplan lines citing these IDs: none")
        for path, n, s in plan_rows:
            out.append(f"  {path}:{n} {s}")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 epilog="Exit codes: 0 changes found, 1 no changes, 2 file not found or unreadable.")
    ap.add_argument("old", help="previous PRD snapshot")
    ap.add_argument("new", help="new PRD snapshot")
    ap.add_argument("--plan", help="existing test plan, to list the lines that cite changed IDs")
    ap.add_argument("--json", action="store_true", help="print JSON")
    ap.add_argument("--width", type=int, default=170, help="cut plan lines to this width (0 = full lines)")
    args = ap.parse_args(argv)
    try:
        old_t = Path(args.old).read_text(encoding="utf-8")
        new_t = Path(args.new).read_text(encoding="utf-8")
        plans = [(args.plan, Path(args.plan).read_text(encoding="utf-8"))] if args.plan else []
    except (OSError, UnicodeDecodeError) as exc:
        print(f"diff_prd: error: {exc}", file=sys.stderr)
        return 2
    res = diff(old_t, new_t)
    if not (res["changed"] or res["added"] or res["removed"]):
        print("NO CHANGES: the PRD text is the same as the last snapshot.")
        return 1
    plan_rows = None
    if args.plan:
        plan_rows = [(p, n, s) for p, t in plans for n, s in affected_plan_lines(t, res["ids"], args.width)]
    if args.json:
        res = {**res, "ids": sorted(res["ids"]), "new_lines": sorted(res["new_lines"]), "plan_rows": plan_rows}
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print(render(res, plan_rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
