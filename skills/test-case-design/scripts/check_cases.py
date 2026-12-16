#!/usr/bin/env python3
"""Mechanical checks for a test-case-design draft. Run before the reviewer agent.

Usage:  python3 check_cases.py <draft.md> [--live <scenario file>]

--live is the scenario file as it was before cases were added. Leave it out on the
story route. Exit 0 = no errors (warnings are printed). Exit 1 = errors.
Needs Python 3.8 or newer, standard library only.
"""
import re
import sys

CASE_COLS = ["Test Case Title", "Preconditions", "Test data", "Steps", "Expected result", "Postconditions"]
FILLER = ["successfully", "properly", "seamlessly", "ensure that the system", "etc.", "and so on",
          "works correctly", "as expected", "handled properly", "tbd", "todo"]
STEP_RESULT_WORDS = re.compile(r"\b(should|is displayed|are displayed|verify|check that|confirm that)\b", re.I)
SECRET_LABEL = re.compile(r"(password|passcode|token|secret|api key|apikey)", re.I)


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def read_table(path):
    header, rows, source = None, [], None
    for line in open(path, encoding="utf-8"):
        if line.startswith("Source:"):
            source = line.strip()
        elif line.startswith("|") and header is None:
            header = cells(line)
        elif line.startswith("|") and not re.match(r"^\|[\s\-|:]+\|?\s*$", line):
            rows.append(cells(line))
    return header, rows, source


def numbered(text):
    items = text.split("<br>")
    return items, all(re.match(r"^%d\. \S" % (i + 1), t) for i, t in enumerate(items))


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    draft = argv[0]
    live = argv[argv.index("--live") + 1] if "--live" in argv else None
    errors, warnings = [], []
    header, rows, source = read_table(draft)
    if not header:
        print("ERROR no table found")
        return 1

    # Layout: Scenario ID, Requirement ID, Test Case ID, rest of scenario columns, case columns
    if live:
        lh, lrows, _ = read_table(live)
        case_cols = ([] if "Category" in lh else ["Category"]) + CASE_COLS
        expected = lh[:2] + ["Test Case ID"] + lh[2:] + case_cols
        if header != expected:
            errors.append("columns differ from the expected layout.\n  expected: %s\n  found:    %s" % (expected, header))
            return report(errors, warnings)
        scen_idx = [i for i, h in enumerate(header) if h in lh]
        live_by_id = {r[0]: r for r in lrows}
        live_order = [r[0] for r in lrows]
    else:
        for need in ["Scenario ID", "Requirement ID", "Test Case ID"] + CASE_COLS:
            if need not in header:
                errors.append("missing column: " + need)
        live_by_id, live_order, scen_idx = {}, [], []
        if errors:
            return report(errors, warnings)
    col = {h: i for i, h in enumerate(header)}

    seen_ids, seen_titles, prev_n, case_rows, order = set(), set(), None, 0, []
    for n, r in enumerate(rows, 1):
        if len(r) != len(header):
            errors.append("row %d has %d cells, expected %d" % (n, len(r), len(header)))
            continue
        sid, tid = r[col["Scenario ID"]], r[col["Test Case ID"]]
        label = tid if tid != "—" else "%s (no cases yet)" % sid
        if not order or order[-1] != sid:
            if sid in order:
                errors.append("%s: rows of scenario %s are not together" % (label, sid))
            order.append(sid)
        if live and sid in live_by_id:
            lrow = live_by_id[sid]
            for di, h in enumerate(header):
                if h in lh and r[di] != lrow[lh.index(h)]:
                    errors.append("%s: scenario column '%s' differs from the live file" % (label, h))
        elif live and sid != "—":
            errors.append("%s: scenario %s is not in the live file" % (label, sid))
        if tid == "—":
            if any(r[col[c]] != "—" for c in case_cols_of(header)):
                errors.append("%s: a scenario with no cases must have — in every case column" % label)
            continue
        case_rows += 1
        if not re.match(r"^TC-\d{3,}$", tid) or (len(tid) > 6 and tid.startswith("TC-0")):
            errors.append("%s: Test Case ID must be TC- plus three digits (four above 999), no suffix" % tid)
        if tid in seen_ids:
            errors.append("%s: duplicate Test Case ID" % tid)
        seen_ids.add(tid)
        m = re.match(r"^TC-(\d+)$", tid)
        if m:
            num = int(m.group(1))
            if prev_n is not None and num != prev_n + 1:
                warnings.append("%s: not the next number after TC-%03d (fine on a later run, wrong on a first run)" % (tid, prev_n))
            prev_n = num
        for c in case_cols_of(header):
            v = r[col[c]]
            if not v or v.lower() in ("tbd", "todo"):
                errors.append("%s: %s is blank" % (tid, c))
        title = r[col["Test Case Title"]]
        if title in seen_titles:
            errors.append("%s: title is not unique" % tid)
        seen_titles.add(title)
        if "Scenario" in col or "Test scenario" in col:
            sc = r[col.get("Test scenario", col.get("Scenario"))]
            if title.strip().lower() == sc.strip().lower():
                errors.append("%s: title repeats the scenario" % tid)
        pre, steps = r[col["Preconditions"]], r[col["Steps"]]
        if pre != "None" and not numbered(pre)[1]:
            errors.append("%s: Preconditions must be numbered '1. …<br>2. …'" % tid)
        items, ok = numbered(steps)
        if not ok:
            errors.append("%s: Steps must be numbered '1. …<br>2. …'" % tid)
        for t in items:
            if not t.rstrip().endswith("."):
                errors.append("%s: step does not end with a full stop: %s" % (tid, t[:50]))
            if STEP_RESULT_WORDS.search(t):
                warnings.append("%s: step may hold an expected result: %s" % (tid, t[:60]))
            if re.search(r"\band then\b|, then\b", t):
                warnings.append("%s: step may hold more than one action: %s" % (tid, t[:60]))
        data = r[col["Test data"]]
        if data != "None":
            labels = []
            for item in data.split("<br>"):
                if ":" not in item:
                    errors.append("%s: Test data item is not 'Label: value': %s" % (tid, item[:40]))
                    continue
                lab, val = item.split(":", 1)
                labels.append(lab.strip())
                if SECRET_LABEL.search(lab) and "<" not in val and "empty" not in val.lower():
                    errors.append("%s: '%s' must be a placeholder, never a real value" % (tid, lab.strip()))
            if len(labels) != len(set(labels)):
                errors.append("%s: Test data has a repeated label" % tid)
        text = " | ".join(r[col[c]] for c in case_cols_of(header)).lower()
        for w in FILLER:
            if re.search(r"\b%s" % re.escape(w), text):
                errors.append("%s: filler or banned phrase '%s'" % (tid, w))

    if live:
        missing = [s for s in live_order if s not in order]
        if missing:
            errors.append("scenarios missing from the draft: " + ", ".join(missing))
        if [s for s in order if s in live_order] != [s for s in live_order if s in order]:
            errors.append("scenario order differs from the live file")
        m = re.search(r"(\d+) scenarios · (\d+) test cases", source or "")
        if not m:
            errors.append("Source line missing or not in the form 'Source: <name> · N scenarios · M test cases'")
        elif (int(m.group(1)), int(m.group(2))) != (len(live_order), case_rows):
            errors.append("Source line says %s scenarios and %s cases, draft has %d and %d"
                          % (m.group(1), m.group(2), len(live_order), case_rows))
    return report(errors, warnings)


def case_cols_of(header):
    return [h for h in header if h in CASE_COLS or h == "Category" and header.index(h) > header.index("Priority")]


def report(errors, warnings):
    for w in warnings:
        print("WARN  " + w)
    for e in errors:
        print("ERROR " + e)
    print("RESULT: %s (%d errors, %d warnings)" % ("FAIL" if errors else "PASS", len(errors), len(warnings)))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
