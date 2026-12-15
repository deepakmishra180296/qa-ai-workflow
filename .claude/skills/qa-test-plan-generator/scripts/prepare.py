#!/usr/bin/env python3
"""Prepare everything the model needs to write or update a QA test plan, in one call.

Full mode (no plan yet, or --full): extracts the PRD, copies qa-standards.md unless the team
already has one, runs prd_lint.py, picks the concept probes the PRD triggers, and prints one
bundle: FACTS, LINT HINTS, PROBES, the line-numbered PRD, and the PLAN SKELETON.

Update mode (the plan and an earlier snapshot already exist): keeps the earlier snapshot as
<slug>-prd.prev.txt, extracts the new PRD, and prints FACTS, the changed PRD lines, the full plan
rows that cite changed IDs, the lint hints on changed lines, and the plan's sections 1 to 7 with
line numbers. The model then writes one patch for apply_update.py.

The PRD is printed with its snapshot line numbers. Blank lines are left out to save tokens.

Usage: prepare.py PRD [--slug NAME] [--out-dir docs/test-plans] [--plan PATH] [--full]
Exit codes: 0 ok, 1 update mode found no changes, 2 bad path or usage, 3 unsupported format,
4 unreadable or empty PRD.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(HERE))
import diff_prd  # noqa: E402
import prd_lint  # noqa: E402

MIN_TRIGGERS = 3
MAX_CONCEPTS = 6  # probes are one line each, so most matched concepts fit


def run_extract(args_list):
    res = subprocess.run([sys.executable, str(HERE / "extract_prd.py"), *args_list], capture_output=True, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stderr or res.stdout)
        raise SystemExit(res.returncode)
    try:
        return json.loads(res.stderr[res.stderr.index("{"):])
    except (ValueError, json.JSONDecodeError):
        sys.stderr.write("prepare: error: could not read the extract_prd.py summary\n" + res.stderr)
        raise SystemExit(4)


def load_probes():
    """Return [(name, [triggers], [bullets])] from references/probes.md."""
    path = SKILL / "references" / "probes.md"
    if not path.exists():
        return []
    out, cur = [], None
    for ln in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(\S.*)$", ln)
        if m:
            cur = [m.group(1).strip(), [], []]
            out.append(cur)
        elif cur and ln.lower().startswith("triggers:"):
            cur[1] = [t.strip().lower() for t in ln.split(":", 1)[1].split(",") if t.strip()]
        elif cur and ln.startswith("- "):
            cur[2].append(ln)
    return out


def match_probes(text: str):
    low = text.lower()
    hits = []
    for name, triggers, bullets in load_probes():
        found = [t for t in triggers if re.search(r"\b" + re.escape(t), low)]
        if len(found) >= MIN_TRIGGERS:
            hits.append((len(found), name, bullets))
    hits.sort(key=lambda h: -h[0])
    return [(name, bullets) for _, name, bullets in hits[:MAX_CONCEPTS]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 epilog="Exit codes: 0 ok, 1 no changes in update mode, 2 bad path or usage, "
                                        "3 unsupported format, 4 unreadable or empty PRD.")
    ap.add_argument("prd", help="PRD file: .md .txt .html .mht .json .docx")
    ap.add_argument("--slug", help="short product or feature name used in file names")
    ap.add_argument("--out-dir", default="docs/test-plans", help="plan folder (default docs/test-plans)")
    ap.add_argument("--plan", help="explicit plan path (default <out-dir>/<slug>-test-plan.md)")
    ap.add_argument("--full", action="store_true", help="full analysis even if a plan already exists")
    ap.add_argument("--max-inline-chars", type=int, default=40000,
                    help="print the PRD inline up to this size; larger PRDs are read by outline (default 40000)")
    args = ap.parse_args(argv)

    out_dir = Path(args.out_dir)
    sources = out_dir / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    slug_args = ["--slug", args.slug] if args.slug else []

    probe = run_extract([args.prd, "--summary-only", *slug_args])
    slug = probe["slug"]
    snapshot = sources / f"{slug}-prd.txt"
    prev = sources / f"{slug}-prd.prev.txt"
    plan = Path(args.plan) if args.plan else out_dir / f"{slug}-test-plan.md"
    update = plan.exists() and snapshot.exists() and not args.full
    if update:
        shutil.copyfile(snapshot, prev)

    summary = run_extract([args.prd, "--out-dir", str(sources), *slug_args])
    text = snapshot.read_text(encoding="utf-8")

    standards = out_dir / "qa-standards.md"
    copied = not standards.exists()
    if copied:
        shutil.copyfile(SKILL / "assets" / "qa-standards.md", standards)

    facts = [
        "== FACTS ==",
        f"mode: {'UPDATE' if update else 'FULL'}",
        f"date: {dt.date.today().isoformat()}",
        f"plan: {plan}" + ("  (EXISTS: ask before overwriting, else use -v2)" if plan.exists() and not update else ""),
        f"snapshot: {snapshot} ({summary['words']} words)",
        f"standards: {standards} ({'copied' if copied else 'kept team copy'})",
        f"requirement_ids ({summary['requirement_id_count']}): {', '.join(summary['requirement_ids']) or 'none'}",
    ]

    if update:
        res = diff_prd.diff(prev.read_text(encoding="utf-8"), text)
        if not (res["changed"] or res["added"] or res["removed"]):
            print("\n".join(facts) + "\nNO CHANGES: the PRD matches the last snapshot. The plan is current.")
            return 1
        plan_text = plan.read_text(encoding="utf-8")
        rows = [(str(plan), n, s) for n, s in diff_prd.affected_plan_lines(plan_text, res["ids"], 0)]
        hints = [h for h in prd_lint.render(prd_lint.lint(text, 12)).splitlines()
                 if any(int(n) in res["new_lines"] for n in re.findall(r"\bL(\d+)", h))]
        narrative, in_front, front_seen = [], False, 0
        for i, ln in enumerate(plan_text.splitlines(), 1):
            if ln.strip() == "---" and front_seen < 2:
                front_seen += 1
                in_front = front_seen == 1
                continue
            if in_front:
                continue
            if re.match(r"^##\s+.*feature", ln, re.IGNORECASE):
                break
            if ln.strip():
                narrative.append(f"{i:>4}| {ln}")
        out = facts + [f"patch: {sources / (slug + '-update.patch')}",
                       "next: read <skill>/references/update-mode.md and follow it", "",
                       "== CHANGES ==", diff_prd.render(res, rows), "",
                       "== LINT HINTS ON CHANGED LINES ==", "\n".join(hints) or "(none)", "",
                       "== PLAN SECTIONS 1 TO 7 (line-numbered) ==", "\n".join(narrative)]
        print("\n".join(out))
        return 0

    probes = match_probes(text)
    facts += [
        "open_markers: " + ("; ".join(f"L{m['line']} {m['text'][:60]}" for m in summary["open_markers"]) or "none"),
        "vague_terms: " + (", ".join(f"{k} (L{', L'.join(map(str, v['lines']))})"
                                    for k, v in summary["vague_terms"].items()) or "none"),
        f"probe concepts: {', '.join(n for n, _ in probes) or 'none matched'}",
    ]
    if summary.get("warnings"):
        facts.append("warnings: " + "; ".join(summary["warnings"]))
    if summary["words"] < 150:
        facts.append("note: the PRD is thin (under 150 words). Tell the user and continue.")
    out = facts + ["", "== LINT HINTS (candidates, verify each) ==", prd_lint.render(prd_lint.lint(text))]
    if probes:
        out += ["", "== PROBES (ask each one that applies) =="]
        for name, bullets in probes:
            out += [f"[{name}]"] + bullets
    out.append("")
    if len(text) <= args.max_inline_chars:
        out.append("== PRD (line-numbered) ==")
        out += [f"{i:>3}| {ln}" for i, ln in enumerate(text.splitlines(), 1) if ln.strip()]
    else:
        out.append(f"== PRD too large to print ({len(text)} chars). Read {snapshot} by these outline lines ==")
        out += [f"L{ln} {'#' * lvl} {title}" for ln, lvl, title in summary["outline"]]
    out += ["", "== PLAN SKELETON ==", (SKILL / "assets" / "plan-skeleton.md").read_text(encoding="utf-8")]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
