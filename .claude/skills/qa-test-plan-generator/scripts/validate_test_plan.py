#!/usr/bin/env python3
"""Validate a Markdown QA test plan written by the qa-test-plan-generator skill.

Checks (E = error, W = warning)
  E  front-matter H1 title; required H2 sections present, unique, and in this order:
     Contents, Summary, Users roles and access, Scope, Test approach, Environments and test data,
     Risks, Entry and exit criteria, Feature catalogue, Gap analysis (matched by keyword)
  E  empty sections, placeholders ({{...}}, TODO, TBD, TBC, FIXME, [insert ...]), GUIDE comments
  E  broken tables, or text glued to the end of a table
  E  feature catalogue table with ID, QA focus and Priority (P0-P3) columns
  E  gap table rows: Severity is "Critical: money|security|data|safety|compliance" or "High"
     (Medium and Low gaps are left out of the plan)
  E  risk table with ID, Risk and Mitigation columns
  E  duplicate GAP/RISK IDs, and references to GAP/RISK IDs that are not defined
  E  hard rule: no test scenarios, test cases, steps, expected results, Gherkin, or defects
  E  sections 1 to 7 longer than --max-words (default 4000, about 20 min to read). The feature
     catalogue and gap analysis are reference tables with no length limit
  W  PRD requirement IDs missing from the feature catalogue (--prd), or IDs not in the PRD
  W  Summary under 200 words (W-SUMMARY-THIN)
  W  Critical is more than 40% of gaps, with more than 6 Critical (W-SEVERITY-SKEW)
  W  in sections 1 to 7: table cells over 30 words, bullets over 60 words. Anywhere: repeated sentences
  W  gaps not sorted Critical then High, gaps no feature row cites, more than 6 risks
  W  Contents out of date, broken links, em dashes, semicolons in prose, stock phrasing

--fix rewrites the plan before validating: sections moved into the order above and renumbered (plans
from older versions), Contents rebuilt from the H2 headings, Severity,
Priority and Impact wording, empty Gaps cells set to None, gap rows sorted and renumbered with
every reference updated (skipped while a cited gap is undefined), spaced em dashes, semicolons
inside table cells, and a blank line after every table.

--stdin writes the plan from standard input first, so one shell call writes and validates. It refuses
to replace an existing file unless --overwrite is given.

Exit codes: 0 pass (warnings allowed unless --strict), 1 validation failed, 2 usage or file error.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

DEFAULT_ID_PATTERN = r"\b(?:FR|NFR|REQ|US|UC|BR|AC|FEAT|EPIC|STORY)[-_]?\d{1,4}(?:\.\d{1,3})*\b"
QA_ID_RE = re.compile(r"\bQA-F\d{2,3}\b")

# key, display title, heading regex (on the heading text without its number), required
SECTIONS = [
    ("contents", "Contents", r"^contents$|table of contents", True),
    ("summary", "Summary", r"summary|overview", True),
    ("roles", "Users, roles and access", r"\brole|access|\busers?\b", True),
    ("scope", "Scope", r"scope", True),
    ("approach", "Test approach", r"approach|strategy", True),
    ("environment", "Environments and test data", r"environment|test data", True),
    ("risks", "Risks", r"risk", True),
    ("criteria", "Entry and exit criteria", r"entry|exit|criteria", True),
    ("features", "Feature catalogue", r"feature", True),
    ("gaps", "Gap analysis", r"\bgaps?\b|open question", True),
]
IMPACTS = ["money", "security", "data", "safety", "compliance"]
CRITICAL_RE = re.compile(r"^critical\s*[:(\-–]\s*(" + "|".join(IMPACTS) + r")\b", re.IGNORECASE)
SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}
PRIORITIES = {"P0", "P1", "P2", "P3"}
MAX_RISKS, CELL_WORDS, PARA_WORDS = 6, 30, 60
SUMMARY_MIN_WORDS = 200
SKEW_SHARE, SKEW_MIN = 0.4, 6
WPM = 200

PLACEHOLDERS = [
    (re.compile(r"\{\{[^}]*\}\}"), "template placeholder"),
    (re.compile(r"\bTODO\b|\bTBD\b|\bTBC\b|\bFIXME\b"), "unresolved marker"),
    (re.compile(r"\[\s*(?:insert|add|enter|fill(?:\s+in)?|describe|placeholder|replace)\b[^\]]*\]", re.I),
     "bracket placeholder"),
    (re.compile(r"lorem ipsum", re.I), "filler text"),
]
NO_SCENARIO_ID = re.compile(r"\b(?:TS|TC|SCN|BUG|DEF|DEFECT)-\d+\b")
NO_SCENARIO_HEADING = re.compile(r"\b(?:test )?scenarios?\b|\btest cases?\b|\b(?:defects?|bugs?) (?:found|log|list|report)"
                                 r"|\bknown (?:bugs|defects)\b", re.I)
NO_SCENARIO_HEADER = re.compile(r"^(?:test )?steps?$|steps to reproduce|^expected(?: results?)?$|^actual(?: results?)?$"
                                r"|^(?:test )?scenarios?|^test cases?$|^(?:defect|bug) ids?$", re.I)
GHERKIN = re.compile(r"^\s*(?:Given|When|Then|Scenario(?: Outline)?:|Background:|Examples:)\s")
UNKNOWN_RE = re.compile(r"not\s+(?:specified|defined|stated)\s+in\s+(?:the\s+)?prd|prd\s+(?:is\s+)?silent", re.I)
REF_RE = re.compile(r"\b(?:GAP|RISK)-\d{1,4}\b")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
STYLE_WORDS = re.compile(r"\b(?:delve|leverag(?:e|es|ing)|seamless(?:ly)?|robust|comprehensive|holistic|cutting-edge"
                         r"|game[- ]changer|utili[sz]e|furthermore|moreover|it is worth noting|in today's)\b", re.I)
REPEAT_STOP = set("""the and for with that this from are was were has have not but its into than then when what
which who will would can could should must may any all each per via does did been being there their they them our
your plan test tests testing qa prd see gap gaps none""".split())
FRONT_KEYS = ["doc_type", "feature", "slug", "version", "status", "prd_source", "generated_on"]


# ---------------------------------------------------------------- parsing helpers

def norm(value: str) -> str:
    return re.sub(r"[*_`]", "", value or "").strip()


def split_row(line: str):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


def join_row(cells) -> str:
    return "| " + " | ".join(c.strip() for c in cells) + " |"


def is_sep(cells) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c.replace(" ", "")) for c in cells)


def anchor(text: str) -> str:
    s = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return s.replace(" ", "-")


def heading_key(text: str):
    bare = re.sub(r"^\d+(?:\.\d+)*[.)]?\s*", "", norm(text)).lower()
    return bare


def words(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", re.sub(r"`[^`]*`|\(#[^)]*\)|\]\([^)]*\)", " ", text)))


class Doc:
    """Line-level view of the plan: front matter, code fences, H2 sections, tables."""

    def __init__(self, text: str):
        self.text = text
        self.lines = text.split("\n")
        self.front = {}
        self.body_start = 0
        if self.lines and self.lines[0].strip() == "---":
            for i in range(1, len(self.lines)):
                if self.lines[i].strip() == "---":
                    self.body_start = i + 1
                    break
                m = re.match(r"^([A-Za-z_]+):\s*(.*)$", self.lines[i])
                if m:
                    self.front[m.group(1)] = m.group(2).strip().strip('"')
        self.code = set()
        fence = False
        for i, ln in enumerate(self.lines):
            if re.match(r"^\s*(```|~~~)", ln):
                fence = not fence
                self.code.add(i)
            elif fence:
                self.code.add(i)
        self.h2 = []  # (index, text)
        self.headings = []  # (index, level, text)
        for i in range(self.body_start, len(self.lines)):
            if i in self.code:
                continue
            m = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", self.lines[i])
            if m:
                self.headings.append((i, len(m.group(1)), m.group(2)))
                if len(m.group(1)) == 2:
                    self.h2.append((i, m.group(2)))
        self.tables = []  # dict(start, end, section, header, rows=[(index, cells)], sep)
        i = self.body_start
        while i < len(self.lines):
            if i not in self.code and self.lines[i].strip().startswith("|"):
                j = i
                while j + 1 < len(self.lines) and self.lines[j + 1].strip().startswith("|") and j + 1 not in self.code:
                    j += 1
                header = split_row(self.lines[i])
                sep = split_row(self.lines[i + 1]) if i + 1 <= j else []
                rows = [(k, split_row(self.lines[k])) for k in range(i + 2, j + 1)] if is_sep(sep) else []
                self.tables.append({"start": i, "end": j, "section": self.section_at(i), "header": header,
                                    "sep": sep, "rows": rows})
                i = j + 1
            else:
                i += 1

    def section_at(self, index: int) -> str:
        cur = ""
        for i, t in self.h2:
            if i <= index:
                cur = t
            else:
                break
        return cur

    def section_range(self, heading_index: int):
        nxt = [i for i, _ in self.h2 if i > heading_index]
        return heading_index + 1, (nxt[0] if nxt else len(self.lines))


def col(header, rx):
    for k, c in enumerate(header):
        if re.search(rx, norm(c).lower()):
            return k
    return None


def cell(cells, k):
    return cells[k] if k is not None and k < len(cells) else ""


# ---------------------------------------------------------------- validator

class Validator:
    def __init__(self, text: str, plan_path: Path, args):
        self.d = Doc(text)
        self.path = plan_path
        self.args = args
        self.id_re = re.compile(args.id_pattern)
        self.issues = []
        self.stats = {}
        self.sec = {}  # key -> heading index

    def err(self, code, idx, msg):
        self.issues.append(("E", code, idx + 1 if idx is not None else 0, msg))

    def warn(self, code, idx, msg):
        self.issues.append(("W", code, idx + 1 if idx is not None else 0, msg))

    def lines_in(self, key):
        if key not in self.sec:
            return range(0)
        a, b = self.d.section_range(self.sec[key])
        return range(a, b)

    def tables_in(self, key):
        if key not in self.sec:
            return []
        a, b = self.d.section_range(self.sec[key])
        return [t for t in self.d.tables if a <= t["start"] < b]

    # ------------------------------------------------------------ structure
    def check_structure(self):
        d = self.d
        missing = [k for k in FRONT_KEYS if k not in d.front]
        if missing:
            self.warn("W-FRONT-MATTER", 0, "Front matter is missing: " + ", ".join(missing))
        elif d.front.get("doc_type") != "qa-test-plan":
            self.warn("W-FRONT-MATTER", 0, "doc_type should be qa-test-plan")
        if not any(level == 1 for _, level, _ in d.headings):
            self.err("E-TITLE", d.body_start, "The plan needs one H1 title")
        for idx, text in d.h2:
            bare = heading_key(text)
            for key, _title, rx, _req in SECTIONS:
                if key not in self.sec and re.search(rx, bare):
                    self.sec[key] = idx
                    break
            else:
                for key, _title, rx, _req in SECTIONS:
                    if key in self.sec and re.search(rx, bare):
                        self.err("E-SECTION-DUP", idx, f"Second '{text}' section. Merge it into the first one")
                        break
        for key, title, _rx, req in SECTIONS:
            if req and key not in self.sec:
                self.err("E-SECTION-MISSING", None, f"Missing section: {title}")
        order = [self.sec[k] for k, *_ in SECTIONS if k in self.sec]
        if order != sorted(order):
            self.err("E-SECTION-ORDER", None, "Sections are out of order. Expected: "
                     + ", ".join(t for _, t, _, _ in SECTIONS))
        for key, idx in self.sec.items():
            a, b = d.section_range(idx)
            if not any(d.lines[i].strip() for i in range(a, b)):
                self.err("E-SECTION-EMPTY", idx, f"Section '{d.lines[idx].strip('# ')}' is empty"
                         + (" (run with --fix to build it)" if key == "contents" else ""))

    def check_text(self):
        d = self.d
        guide, unknown = [], []
        for i in range(d.body_start, len(d.lines)):
            if i in d.code:
                continue
            ln = d.lines[i]
            for rx, label in PLACEHOLDERS:
                m = rx.search(ln)
                if m:
                    self.err("E-PLACEHOLDER", i, f"Unfilled {label}: '{m.group(0)[:40]}'")
                    break
            if "<!--" in ln and "GUIDE" in ln:
                guide.append(i)
            if UNKNOWN_RE.search(ln) and not re.search(r"GAP-\d", ln):
                unknown.append(i)
        if guide:
            self.err("E-GUIDE", guide[0], f"{len(guide)} GUIDE comment(s) left in the plan")
        if unknown:
            self.warn("W-UNSPECIFIED-NO-GAP", unknown[0], "'Not specified in the PRD' without a GAP ID at lines "
                      + ", ".join(str(i + 1) for i in unknown[:8]))

    def check_tables(self):
        d = self.d
        for t in d.tables:
            if not is_sep(t["sep"]):
                self.err("E-TABLE", t["start"], "Table has no separator row under its header")
                continue
            if any(not norm(c) for c in t["header"]):
                self.err("E-TABLE", t["start"], "Table has an empty header cell")
            bad = [k for k, cells in t["rows"] if len(cells) != len(t["header"])]
            if bad:
                self.err("E-TABLE", bad[0], f"{len(bad)} row(s) have a different number of cells from the header")
            nxt = t["end"] + 1
            if nxt < len(d.lines) and d.lines[nxt].strip():
                self.err("E-TABLE-ADJACENT", nxt, "Leave a blank line after the table (--fix does it)")

    # ------------------------------------------------------------ content
    def check_no_scenarios(self):
        d = self.d
        hits = []
        for i in range(d.body_start, len(d.lines)):
            if i in d.code:
                continue
            ln = d.lines[i]
            m = NO_SCENARIO_ID.search(ln)
            if m:
                hits.append((i, f"ID {m.group(0)}"))
            elif GHERKIN.match(ln):
                hits.append((i, "Gherkin line"))
        for i, level, text in d.headings:
            if NO_SCENARIO_HEADING.search(norm(text)):
                hits.append((i, f"heading '{text}'"))
        for t in d.tables:
            for c in t["header"]:
                if NO_SCENARIO_HEADER.search(norm(c)):
                    hits.append((t["start"], f"column '{norm(c)}'"))
                    break
        if hits:
            self.err("E-NO-SCENARIOS", hits[0][0], "The plan must not contain test scenarios, test cases, steps, "
                     "expected results, Gherkin, or defects. Found: "
                     + "; ".join(f"L{i + 1} {what}" for i, what in hits[:6]))

    def check_gaps(self):
        tables = [t for t in self.tables_in("gaps") if col(t["header"], r"severity") is not None]
        self.gap_ids, self.gap_lines = [], {}
        counts = {"Critical": 0, "High": 0}
        impacts = {k: 0 for k in IMPACTS}
        if not tables:
            text = " ".join(self.d.lines[i] for i in self.lines_in("gaps")).lower()
            if "gaps" in self.sec and not re.search(r"\bno (critical|high|open)\b|\bnone\b", text):
                self.err("E-TABLE-MISSING", self.sec["gaps"], "Gap analysis needs a gap table, or a line saying "
                         "no Critical or High gaps were found")
            self.stats["gaps"] = {"total": 0, **counts, "impacts": impacts}
            return
        t = tables[0]
        h = t["header"]
        c_id, c_sev, c_q = col(h, r"^(gap\s*)?id$"), col(h, r"severity"), col(h, r"question")
        for name, k in (("ID", c_id), ("Question", c_q)):
            if k is None:
                self.err("E-COLUMN-MISSING", t["start"], f"Gap table needs a {name} column")
        ranks = []
        for idx, cells in t["rows"]:
            gid = norm(cell(cells, c_id))
            if gid:
                if not re.fullmatch(r"GAP-\d{2,3}", gid):
                    self.warn("W-ID-FORMAT", idx, f"Gap ID '{gid}' should look like GAP-01")
                if gid in self.gap_lines:
                    self.err("E-ID-DUP", idx, f"{gid} is defined twice")
                self.gap_ids.append(gid)
                self.gap_lines[gid] = idx
            sev = norm(cell(cells, c_sev))
            base = re.split(r"[\s:(\-–]", sev, maxsplit=1)[0].lower()
            if base in ("medium", "low"):
                self.err("E-GAP-SEVERITY", idx, f"{gid or 'Gap'} is {base.title()}. The plan keeps Critical and High "
                         "gaps only. Remove the row")
            elif base == "critical":
                m = CRITICAL_RE.match(sev)
                if not m:
                    self.err("E-CRITICAL-IMPACT", idx, f"{gid or 'Gap'} is Critical without an impact. Write "
                             "'Critical: " + "|".join(IMPACTS) + "', or make it High")
                else:
                    impacts[m.group(1).lower()] += 1
                counts["Critical"] += 1
            elif base == "high":
                counts["High"] += 1
            else:
                self.err("E-ENUM", idx, f"Severity '{sev}' must be 'Critical: <impact>' or 'High'")
            ranks.append(SEVERITY_RANK.get(base, 9))
        if ranks != sorted(ranks):
            self.warn("W-GAP-ORDER", t["start"], "Sort the gap table: Critical first, then High (--fix does it)")
        total = len(t["rows"])
        if counts["Critical"] > SKEW_MIN and counts["Critical"] > SKEW_SHARE * total:
            self.warn("W-SEVERITY-SKEW", t["start"], f"{counts['Critical']} of {total} gaps are Critical. Re-test each "
                      "against the Critical test (release-stopping harm). Conflicting stated values, a wrong example, "
                      "a missing time zone or boundary rule are High unless they pass the test on their own")
        self.stats["gaps"] = {"total": total, **counts, "impacts": impacts}

    def check_risks(self):
        tables = self.tables_in("risks")
        self.risk_ids = []
        if "risks" in self.sec and not tables:
            self.err("E-TABLE-MISSING", self.sec["risks"], "Risks needs a table with ID, Risk and Mitigation")
            return
        if not tables:
            return
        t = tables[0]
        h = t["header"]
        c_id = col(h, r"^(risk\s*)?id$")
        for name, rx in (("ID", r"^(risk\s*)?id$"), ("Risk", r"^risk$|risk(?!.*id)"), ("Mitigation", r"mitigation")):
            if col(h, rx) is None:
                self.err("E-COLUMN-MISSING", t["start"], f"Risk table needs a {name} column")
        for idx, cells in t["rows"]:
            rid = norm(cell(cells, c_id))
            if rid:
                if rid in self.risk_ids:
                    self.err("E-ID-DUP", idx, f"{rid} is defined twice")
                self.risk_ids.append(rid)
        if len(t["rows"]) > MAX_RISKS:
            self.warn("W-RISK-COUNT", t["start"], f"{len(t['rows'])} risks. Keep the {MAX_RISKS} that matter most, "
                      "and leave anything already in the gap table out")
        self.stats["risks"] = len(t["rows"])

    def check_features(self, prd_ids):
        tables = [t for t in self.tables_in("features") if col(t["header"], r"priority") is not None
                  or col(t["header"], r"focus|verify") is not None]
        self.stats["features"] = {"rows": 0, "priority": {p: 0 for p in sorted(PRIORITIES)}}
        if "features" in self.sec and not tables:
            self.err("E-TABLE-MISSING", self.sec["features"], "Feature catalogue needs a table with ID, Feature, "
                     "QA focus, Priority and Gaps columns")
            return
        listed = set()
        for t in tables:
            h = t["header"]
            c_id = col(h, r"^(req(uirement)?s?\s*)?ids?$|^req")
            c_focus, c_prio = col(h, r"focus|verify"), col(h, r"priority")
            for name, k in (("ID", c_id), ("QA focus", c_focus), ("Priority", c_prio)):
                if k is None:
                    self.err("E-COLUMN-MISSING", t["start"], f"Feature table needs a {name} column")
            for idx, cells in t["rows"]:
                self.stats["features"]["rows"] += 1
                ids = set(self.id_re.findall(cell(cells, c_id))) | set(QA_ID_RE.findall(cell(cells, c_id)))
                if c_id is not None and not ids:
                    self.warn("W-FEATURE-ID", idx, "Feature row has no requirement ID. Use the PRD ID, or a QA ID "
                              "such as QA-F01 for a PRD section without one")
                listed |= ids
                p = norm(cell(cells, c_prio)).upper()
                if c_prio is not None:
                    if p in PRIORITIES:
                        self.stats["features"]["priority"][p] += 1
                    else:
                        self.err("E-ENUM", idx, f"Priority '{norm(cell(cells, c_prio))}' must be P0, P1, P2 or P3")
        self.stats["features"]["ids"] = len(listed)
        if prd_ids is not None:
            missing = sorted(prd_ids - listed)
            unknown = sorted(i for i in listed - prd_ids if not QA_ID_RE.fullmatch(i))
            self.stats["coverage"] = f"{len(prd_ids) - len(missing)}/{len(prd_ids)}"
            if missing:
                self.warn("W-COVERAGE-MISSING", self.sec.get("features"), f"{len(missing)} PRD requirement ID(s) "
                          "missing from the feature catalogue: " + ", ".join(missing[:20]))
            if unknown:
                self.warn("W-COVERAGE-UNKNOWN", self.sec.get("features"), "IDs not found in the PRD (typo or "
                          "invented?): " + ", ".join(unknown[:12]))

    def check_refs(self):
        d = self.d
        defined = set(self.gap_ids) | set(self.risk_ids)
        seen, cited_outside = {}, set()
        gap_rows = set(self.gap_lines.values())
        for i in range(d.body_start, len(d.lines)):
            if i in d.code:
                continue
            for ref in REF_RE.findall(d.lines[i]):
                seen.setdefault(ref, i)
                if i not in gap_rows:
                    cited_outside.add(ref)
        for ref, i in sorted(seen.items(), key=lambda kv: kv[1]):
            if ref not in defined:
                self.err("E-UNDEFINED-REF", i, f"{ref} is cited but not defined")
        orphans = [g for g in self.gap_ids if g not in cited_outside]
        if orphans:
            self.warn("W-GAP-ORPHAN", self.gap_lines[orphans[0]], "Gaps no feature row cites: " + ", ".join(orphans[:10])
                      + ". Add each to the Gaps cell of the feature it affects")

    def check_roles(self):
        if "roles" in self.sec and not self.tables_in("roles"):
            self.warn("W-ROLES-TABLE", self.sec["roles"], "Add a role and action table (✅ ❌ ❓ with the gap ID)")

    # ------------------------------------------------------------ length and style
    def check_length_style(self):
        d = self.d
        contents = set(self.lines_in("contents"))
        feat_start = self.sec.get("features", len(d.lines))
        narrative = total = 0
        long_cells, long_paras, dashes, semis, stock, units = [], [], [], [], [], []
        table_lines = {k for t in d.tables for k in range(t["start"], t["end"] + 1)}
        sep_lines = {t["start"] + 1 for t in d.tables}
        for i in range(d.body_start, len(d.lines)):
            if i in d.code or i in contents or i in sep_lines:
                continue
            ln = d.lines[i]
            if "<!--" in ln:
                ln = re.sub(r"<!--.*?-->", "", ln)
            n = words(ln)
            total += n
            in_narrative = i < feat_start
            if in_narrative:
                narrative += n
            if "—" in ln:
                dashes.append(i)
            if STYLE_WORDS.search(ln):
                stock.append(i)
            if i in table_lines:
                if in_narrative and any(words(c) > CELL_WORDS for c in split_row(ln)):
                    long_cells.append(i)
                parts = split_row(ln)
            else:
                if ";" in re.sub(r"`[^`]*`|&\w+;", "", ln):
                    semis.append(i)
                if in_narrative and not ln.lstrip().startswith("#") and n > PARA_WORDS:
                    long_paras.append(i)
                parts = re.split(r"(?<=[.!?])\s+", ln)
            for part in parts:
                ws = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", REF_RE.sub(" ", part))} - REPEAT_STOP
                if len(ws) >= 8:
                    units.append((i, ws))
        limit = self.args.max_words
        self.stats.update(narrative_words=narrative, total_words=total,
                          narrative_min=max(1, round(narrative / WPM)), total_min=max(1, round(total / WPM)))
        if narrative > limit:
            self.err("E-LENGTH", self.sec.get("summary"), f"Sections 1 to 7 have {narrative} words (about "
                     f"{round(narrative / WPM)} min). Cut them to {limit} or fewer (about {round(limit / WPM)} min). "
                     "The feature catalogue and gap analysis don't count")
        if "summary" in self.sec:
            sw = sum(words(d.lines[i]) for i in self.lines_in("summary"))
            self.stats["summary_words"] = sw
            if sw < SUMMARY_MIN_WORDS:
                self.warn("W-SUMMARY-THIN", self.sec["summary"], f"Summary has {sw} words. Describe what the product "
                          "is, who uses it, the main journeys, the rules that drive testing and the systems it "
                          f"depends on, in {SUMMARY_MIN_WORDS} to 500 words")
        if long_cells:
            self.warn("W-CELL-LONG", long_cells[0], f"Table cells over {CELL_WORDS} words at lines "
                      + ", ".join(str(i + 1) for i in long_cells[:8]) + ". Keep cells to a short phrase or list")
        if long_paras:
            self.warn("W-PARA-LONG", long_paras[0], f"Bullets over {PARA_WORDS} words in sections 1 to 7 at lines "
                      + ", ".join(str(i + 1) for i in long_paras[:8]))
        if dashes:
            self.warn("W-STYLE-DASH", dashes[0], f"Em dashes at lines {', '.join(str(i + 1) for i in dashes[:8])}")
        if semis:
            self.warn("W-STYLE-SEMICOLON", semis[0], "Semicolons in prose at lines "
                      + ", ".join(str(i + 1) for i in semis[:8]) + ". Write two sentences")
        if stock:
            self.warn("W-STYLE-WORD", stock[0], f"Stock phrasing at lines {', '.join(str(i + 1) for i in stock[:8])}")
        pairs = []
        for a in range(len(units)):
            la, wa = units[a]
            for b in range(a + 1, len(units)):
                lb, wb = units[b]
                if la != lb and len(wa & wb) / len(wa | wb) >= 0.7:
                    pairs.append((la, lb))
        if pairs:
            self.warn("W-REPEAT", pairs[0][0], f"{len(pairs)} near-duplicate sentence(s) or cell(s). Say it once and "
                      "cite its ID: " + ", ".join(f"L{a + 1}~L{b + 1}" for a, b in pairs[:8]))

    def check_toc_links(self):
        d = self.d
        targets = {anchor(t) for _, _, t in d.headings}
        if "contents" in self.sec:
            want = [anchor(t) for i, t in d.h2 if i > self.sec["contents"]]
            have = [unquote(m.group(1))[1:] for i in self.lines_in("contents")
                    for m in LINK_RE.finditer(d.lines[i]) if m.group(1).startswith("#")]
            if have != want:
                self.warn("W-TOC", self.sec["contents"], "Contents doesn't match the H2 headings (--fix rebuilds it)")
        broken = []
        for i in range(d.body_start, len(d.lines)):
            if i in d.code:
                continue
            for m in LINK_RE.finditer(d.lines[i]):
                target = unquote(m.group(1))
                if re.match(r"^[a-z]+:", target):
                    continue
                if target.startswith("#"):
                    ok = target[1:] in targets
                else:
                    ok = (self.path.parent / target.split("#")[0]).exists()
                if not ok:
                    broken.append((i, target))
        if broken:
            self.warn("W-LINK-BROKEN", broken[0][0], "Links with no target: "
                      + ", ".join(f"L{i + 1} {t}" for i, t in broken[:6]))

    def run(self, prd_ids):
        self.check_structure()
        self.check_text()
        self.check_tables()
        self.check_no_scenarios()
        self.check_gaps()
        self.check_risks()
        self.check_features(prd_ids)
        self.check_refs()
        self.check_roles()
        self.check_length_style()
        self.check_toc_links()
        return self.issues, self.stats


# ---------------------------------------------------------------- fixes

def reorder_sections(text: str):
    """Move known H2 sections into the SECTIONS order and renumber them (plans from older versions)."""
    d = Doc(text)
    if not d.h2:
        return text, None
    lines = text.split("\n")
    keys, used = [], set()
    for _idx, t in d.h2:
        bare = heading_key(t)
        k = next((key for key, _t, rx, _r in SECTIONS if key not in used and re.search(rx, bare)), None)
        if k is None:
            return text, None  # an unknown section: leave the order alone
        used.add(k)
        keys.append(k)
    canon = [k for k, *_ in SECTIONS]
    if keys == sorted(keys, key=canon.index):
        return text, None
    starts = [i for i, _ in d.h2] + [len(lines)]
    blocks = []
    for n, key in enumerate(keys):
        blk = lines[starts[n]:starts[n + 1]]
        while blk and not blk[-1].strip():
            blk.pop()
        blocks.append((key, blk))
    blocks.sort(key=lambda b: canon.index(b[0]))
    out, num = lines[:starts[0]], 0
    for _key, blk in blocks:
        m = re.match(r"^##\s+\d+[.)]?\s+(.*)$", blk[0])
        if m:
            num += 1
            blk = [f"## {num}. {m.group(1)}"] + blk[1:]
        out += blk + [""]
    return "\n".join(out), "sections reordered and renumbered"


def apply_fixes(text: str):
    """Deterministic clean-up. Returns (new_text, notes)."""
    counts, notes = {}, []
    text, moved = reorder_sections(text)
    if moved:
        notes.append(moved)
    lines = text.split("\n")

    def bump(k, n=1):
        counts[k] = counts.get(k, 0) + n

    # table cells, blank line after tables
    d = Doc("\n".join(lines))
    for t in sorted(d.tables, key=lambda t: -t["start"]):
        h = t["header"]
        c_sev, c_prio = col(h, r"severity"), col(h, r"priority")
        c_imp = col(h, r"^impact$|likelihood")
        c_gap = col(h, r"^gaps?$|gap ids?")
        for idx, cells in t["rows"]:
            orig = list(cells)
            if c_sev is not None and c_sev < len(cells):
                v = norm(cells[c_sev])
                m = re.match(r"^(critical|high|medium|low)\s*(?:[:(\-–]\s*(" + "|".join(IMPACTS) + r")\)?)?\s*$", v, re.I)
                if m:
                    new = m.group(1).capitalize() + (f": {m.group(2).lower()}" if m.group(2) else "")
                    if new != cells[c_sev]:
                        cells[c_sev] = new
                        bump("Severity wording")
            if c_prio is not None and c_prio < len(cells):
                m = re.match(r"^\**p([0-3])\b", cells[c_prio].strip(), re.I)
                if m and cells[c_prio].strip() != f"P{m.group(1)}":
                    cells[c_prio] = f"P{m.group(1)}"
                    bump("Priority wording")
            if c_imp is not None and c_imp < len(cells):
                v = norm(cells[c_imp]).lower()
                lvl = {"h": "High", "high": "High", "m": "Medium", "med": "Medium", "medium": "Medium",
                       "l": "Low", "low": "Low"}.get(v)
                if lvl and cells[c_imp].strip() != lvl:
                    cells[c_imp] = lvl
                    bump("Impact wording")
            if c_gap is not None and c_gap < len(cells) and re.fullmatch(r"\s*(?:-|–|n/?a|none|no|)\s*",
                                                                          cells[c_gap], re.I):
                if cells[c_gap].strip() != "None":
                    cells[c_gap] = "None"
                    bump("empty Gaps cell")
            for k, c in enumerate(cells):
                if "; " in c:
                    cells[k] = c.replace("; ", ", ")
                    bump("semicolon in a table cell")
            if cells != orig:
                lines[idx] = join_row(cells)
        nxt = t["end"] + 1
        if nxt < len(lines) and lines[nxt].strip():
            lines.insert(nxt, "")
            bump("blank line after a table")

    # gap rows: sort and renumber
    d = Doc("\n".join(lines))
    gap_tables = [t for t in d.tables if re.search(r"\bgaps?\b|open question", heading_key(t["section"]))
                  and col(t["header"], r"severity") is not None]
    if gap_tables:
        t = gap_tables[0]
        c_sev, c_id = col(t["header"], r"severity"), col(t["header"], r"^(gap\s*)?id$")
        rows = [idx for idx, _ in t["rows"]]

        def rank(idx):
            v = norm(cell(split_row(lines[idx]), c_sev)).lower()
            return SEVERITY_RANK.get(re.split(r"[\s:(\-–]", v, maxsplit=1)[0], 9)
        ordered = sorted(rows, key=lambda r: (rank(r), rows.index(r)))
        texts = [lines[r] for r in ordered]
        mapping = {}
        for k, row in enumerate(texts, 1):
            gid = norm(cell(split_row(row), c_id))
            if re.fullmatch(r"GAP-\d+", gid):
                mapping[gid] = f"GAP-{k:02d}"
        cited = set(re.findall(r"\bGAP-\d+\b", "\n".join(lines)))
        if cited - set(mapping):
            notes.append("gap renumbering skipped: " + ", ".join(sorted(cited - set(mapping)))
                         + " cited but not defined. Fix those references, then run --fix again")
            mapping = {}
        if texts != [lines[r] for r in rows]:
            for r, row in zip(rows, texts):
                lines[r] = row
            notes.append("gap rows sorted")
        if any(a != b for a, b in mapping.items()):
            pat = re.compile(r"\bGAP-\d+\b")
            for k in range(len(lines)):
                lines[k] = pat.sub(lambda m: mapping.get(m.group(0), m.group(0)), lines[k])
            notes.append(f"gaps renumbered GAP-01 to GAP-{len(texts):02d}, references updated")

    # em dashes
    out = "\n".join(lines)
    n = len(re.findall(r" [—–] ", out))
    if n:
        out = re.sub(r" [—–] ", ", ", out)
        bump("spaced dash", n)

    # contents
    d = Doc(out)
    lines = out.split("\n")
    toc = [(i, t) for i, t in d.h2 if re.search(r"^contents$|table of contents", heading_key(t))]
    if toc:
        start = toc[0][0]
        a, b = d.section_range(start)
        entries = [f"- [{norm(t)}](#{anchor(t)})" for i, t in d.h2 if i > start]
        new_block = [""] + entries + [""]
        if [ln for ln in lines[a:b] if ln.strip()] != entries:
            lines[a:b] = new_block
            notes.append("Contents rebuilt")
    out = "\n".join(lines)
    notes = [f"{v} {k}" for k, v in counts.items()] + notes
    return out, notes


# ---------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog=__doc__.split("\n", 2)[2])
    ap.add_argument("plan", help="test plan Markdown file")
    ap.add_argument("--prd", help="PRD snapshot, to check that every requirement ID is in the feature catalogue")
    ap.add_argument("--fix", action="store_true", help="apply the deterministic fixes listed above first")
    ap.add_argument("--max-words", type=int, default=4000,
                    help="limit for sections 1 to 7, about 20 min to read (default 4000)")
    ap.add_argument("--stdin", action="store_true", help="write the plan from standard input, then validate")
    ap.add_argument("--overwrite", action="store_true", help="with --stdin, allow replacing an existing plan")
    ap.add_argument("--id-pattern", default=DEFAULT_ID_PATTERN, help="regex for PRD requirement IDs")
    ap.add_argument("--strict", action="store_true", help="fail on warnings too")
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args(argv)

    path = Path(args.plan)
    if args.stdin:
        if path.exists() and not args.overwrite:
            print(f"validate_test_plan: error: {path} exists. Ask before replacing it, or write to a -v2 path",
                  file=sys.stderr)
            return 2
        incoming = sys.stdin.read()
        if not incoming.strip():
            print("validate_test_plan: error: --stdin received no text", file=sys.stderr)
            return 2
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(incoming.rstrip("\n") + "\n", encoding="utf-8")
    try:
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        prd_text = Path(args.prd).read_text(encoding="utf-8") if args.prd else None
        re.compile(args.id_pattern)
    except (OSError, UnicodeDecodeError, re.error) as exc:
        print(f"validate_test_plan: error: {exc}", file=sys.stderr)
        return 2
    fixes = None
    if args.fix:
        fixed, fixes = apply_fixes(text)
        if fixed != text:
            path.write_text(fixed, encoding="utf-8")
            text = fixed
    prd_ids = set(re.findall(args.id_pattern, prd_text)) if prd_text is not None else None
    issues, stats = Validator(text, path, args).run(prd_ids)
    errors = [i for i in issues if i[0] == "E"]
    warnings = [i for i in issues if i[0] == "W"]
    failed = bool(errors) or (args.strict and bool(warnings))

    if args.json:
        print(json.dumps({"result": "FAIL" if failed else "PASS", "fixes": fixes, "stats": stats,
                          "issues": [dict(zip(("level", "code", "line", "message"), i)) for i in issues]},
                         indent=1, ensure_ascii=False))
        return 1 if failed else 0
    if fixes is not None:
        print("FIXED: " + ("; ".join(fixes) if fixes else "nothing to fix"))
    print(f"RESULT: {'FAIL' if failed else 'PASS'} ({len(errors)} errors, {len(warnings)} warnings)")
    for level, code, line, msg in errors + warnings:
        print(f"  L{line:<5} {code:<22} {msg}")
    g, f = stats.get("gaps", {}), stats.get("features", {})
    imp = ", ".join(f"{k} {v}" for k, v in g.get("impacts", {}).items() if v)
    print("STATS")
    print(f"  Read time ...... about {stats.get('narrative_min', 0)} min for sections 1 to 7 "
          f"({stats.get('narrative_words', 0)} words, summary {stats.get('summary_words', 0)}). "
          f"Whole plan with reference tables {stats.get('total_words', 0)} words")
    prio = " · ".join(f"{k} {v}" for k, v in f.get("priority", {}).items())
    cov = f", PRD coverage {stats['coverage']}" if "coverage" in stats else ""
    print(f"  Features ....... {f.get('rows', 0)} rows ({prio}){cov}")
    print(f"  Gaps ........... {g.get('total', 0)} (Critical {g.get('Critical', 0)}"
          + (f": {imp}" if imp else "") + f" · High {g.get('High', 0)})")
    print(f"  Risks .......... {stats.get('risks', 0)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
