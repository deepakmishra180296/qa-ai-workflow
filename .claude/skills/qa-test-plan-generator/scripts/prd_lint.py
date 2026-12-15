#!/usr/bin/env python3
"""Find candidate requirement gaps in a normalized PRD snapshot, deterministically.

Prints short pointers (PRD line numbers) for the gap analysis. A hint is a candidate,
not a gap: the model checks each one against the PRD text.

Groups
  conflicts  different values for the same unit inside one rule, and values to compare across rules
  timers     a timer offset ("7 days before") that is not shorter than a minimum duration on the same topic
  boundary   a rate tied to a time window, or a price that can change: which value applies mid-flow
  states     special states (paused, past due, offline ...) to check against every action
  pairs      opposing terms that both appear (refund/credit, immediately/end of period ...)
  groups     a user who can belong to several teams, accounts or fleets
  degraded   offline or failure modes next to limits that may not hold
  partner    prices or fees set by a third party, which can change after they are shown
  scope      out-of-scope items whose key words reappear in in-scope requirements
  roles      role table, and lines outside it that name a role
  money      amounts, rounding, units and tax lines
  time       time rules with no time zone, and "server time"
  events     backticked identifiers (events, webhooks) to check against every action
  examples   worked examples and formulas to recompute

Usage: prd_lint.py SNAPSHOT [--max-per-group N] [--json]
Exit codes: 0 ok, 2 file not found or unreadable.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

UNITS = r"(minutes?|mins?|hours?|hrs?|days?|business days?|weeks?|months?|years?)"
UNIT_HOURS = {"minute": 1 / 60, "min": 1 / 60, "hour": 1, "hr": 1, "day": 24, "business day": 24,
              "week": 168, "month": 720, "year": 8760}
DUR_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*-?\s*" + UNITS + r"\b", re.IGNORECASE)
COUNT_RE = re.compile(r"(?<![\w.])(\d+)\s+(times|retries|attempts|invoices?|seats?|users?|items?|addresses|%|percent)\b"
                      r"|\b(once|twice|thrice)\b", re.IGNORECASE)
OFFSET_RE = re.compile(r"(\d+)\s*" + UNITS + r"\s+(before|after|prior to)\b", re.IGNORECASE)
MIN_RE = re.compile(r"(?:minimum|min\.?|at least|no (?:less|fewer|shorter) than|shortest)\b[^.]{0,40}?(\d+)\s*" + UNITS
                    + r"|(\d+)[- ]" + UNITS + r"\s+minimum", re.IGNORECASE)
STATES = [
    ("past due", r"\bpast[- ]due\b|\boverdue\b|\bunpaid\b|\bpayments? fail|\bcharges? fails?\b|\bdeclined\b"),
    ("paused", r"\bpaused\b|\bwhile paus"),
    ("suspended", r"\bsuspend"),
    ("cancelled", r"\bcancell?ed\b"),
    ("pending change", r"\bpending\b|\bscheduled\b"),
    ("trial", r"\btrial\b"),
    ("expired", r"\bexpir"),
    ("locked", r"\blocked\b|\blockout\b|\block(?:ed)? out\b"),
    ("read-only", r"\bread-only\b"),
    ("on hold", r"\bon hold\b|\bheld\b"),
    ("rejected", r"\brejected\b|\bdenied\b"),
    ("deactivated", r"\bdeactivat|\bdisabled\b"),
    ("offline", r"\boffline\b|\bno (?:network|connection|connectivity)\b"),
]
PAIRS = [
    ("refund", r"\brefund", "credit", r"\bcredit"),
    ("immediately", r"\bimmediate(?:ly)?\b", "end of period",
     r"end of (?:the )?(?:current )?(?:\w+ )?(?:period|term|cycle|month|day|shift)|period end"),
    ("cancel", r"\bcancel", "suspend", r"\bsuspend"),
    ("automatic", r"\bautomatic(?:ally)?\b", "manual", r"\bmanual(?:ly)?\b"),
    ("delete", r"\bdelet|\bpurg", "retain/keep", r"\b(?:retain\w*|retention|kept|keep|archiv\w*)\b"),
    ("optional", r"\boptional\b", "required", r"\b(?:required|mandatory)\b"),
    ("guest", r"\bguest", "logged-in", r"\b(?:logged[- ]in|signed[- ]in|registered)\b"),
    ("online", r"\bonline\b|\breal[- ]time\b", "offline/batch", r"\boffline\b|\bbatch\b|\bnightly\b"),
    ("anonymised", r"\banonymi[sz]|\bde-?identif|\bmask", "identifiable", r"\bidentifiable\b|\bfull name\b|\bpersonal\b"),
]
TIME_RE = re.compile(r"\bmidnight\b|\bnoon\b|\b\d{1,2}(?::\d{2})?\s?(?:am|pm)\b|\b[0-2]?\d:[0-5]\d\b|\bdaily\b"
                     r"|\bend of (?:the )?day\b|\bcalendar (?:day|month)\b|\bper day\b|\bpeak\b", re.IGNORECASE)
SERVER_TIME_RE = re.compile(r"\b(?:server|system|platform) time\b", re.IGNORECASE)
WINDOW_RE = re.compile(r"\b[0-2]?\d[:.][0-5]\d\s*(?:to|-|–|until)\s*[0-2]?\d[:.][0-5]\d\b"
                       r"|\b\d{1,2}\s?(?:am|pm)\s*(?:to|-|–|until)\s*\d{1,2}\s?(?:am|pm)\b"
                       r"|\b(?:off-)?peak\b|\bbusiness hours\b|\bweekends?\b|\bovernight\b|\bpublic holidays?\b",
                       re.IGNORECASE)
RATE_RE = re.compile(r"\b(?:price|pricing|rate|tariff|surcharge|fee|discount|premium|multiplier)s?\b|\bper (?:kwh|hour|minute|km|mile|unit|night)\b",
                     re.IGNORECASE)
CHANGE_RE = re.compile(r"\b(?:price|rate|tariff|fee)s?\b[^.]{0,60}?\b(?:set by|changed?|updated?|edited|adjusted)\b"
                       r"|\b(?:sets?|changes?|updates?|edits?)\s+(?:the\s+)?(?:\w+\s+)?(?:price|rate|tariff)s?\b", re.IGNORECASE)
GROUP_RE = re.compile(r"\b(?:more than one|multiple|several|any number of|two or more)\s+(?:\w+\s+)?"
                      r"(teams?|fleets?|accounts?|organi[sz]ations?|groups?|compan(?:y|ies)|workspaces?|projects?|clinics?"
                      r"|branch(?:es)?|stores?|sites?|households?|tenants?|departments?|orgs?)\b", re.IGNORECASE)
DEGRADED_RE = re.compile(r"\boffline\b|\blos(?:es|e|t|ing) (?:its |the |a )?(?:network |internet )?connection|\breconnect"
                         r"|\bno (?:network|connection|connectivity|signal)\b|\boutage\b|\bunavailable\b|\bdowntime\b",
                         re.IGNORECASE)
LIMIT_RE = re.compile(r"\b(?:caps?|capped|limits?|maximum|minimum|at least|up to|blocked|block|balance|reaches)\b", re.IGNORECASE)
PARTNER_RE = re.compile(r"\b(?:partners?|third[- ]part(?:y|ies)|suppliers?|carriers?|vendors?|roaming|marketplace sellers?)\b",
                        re.IGNORECASE)
TZ_RE = re.compile(r"time ?zone|\bUTC\b|\bGMT\b|\bIST\b|\bPST\b|\bEST\b|\blocal time\b", re.IGNORECASE)
MONEY_RE = re.compile(r"\bround(?:ed|ing)?\b|\bcurrenc(?:y|ies)\b|\bcents?\b|\bdecimal|\bexchange rate|\bconver(?:t|sion)"
                      r"|\btax(?:es)?\b|\bVAT\b|\bGST\b|\bprorat|\bdiscount|\bfees?\b|\bprice|\brefund|\bcharged?\b"
                      r"|\bunits? of measure|\bdosage|\bdose\b|\bweight\b|\bkg\b", re.IGNORECASE)
EXAMPLE_RE = re.compile(r"×|\d\s*\*\s*\d|\)\s*\*|\d\s*/\s*\d|\s=\s|\be\.g\.|\bfor example\b|\bexample\b|\bworked\b", re.IGNORECASE)
BACKTICK_RE = re.compile(r"`([^`\s]{3,60})`")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
REQ_HEAD_RE = re.compile(r"^(?:FR|US|UC|REQ|FEAT)[-_]?\d+\s*[:.-]?\s*(.*)$")
STOP = set("""about above after again against also another because been before being below between both cannot
could does doing during each from further have having here into itself just more most must other over same should
some such than that their them then there these they this those through under until very were what when where
which while will with would your already separate project exists existing changing change""".split())
DYNAMIC_STOP_SHARE = 0.2  # stems on more than this share of PRD lines are too common to show coverage


def unit_key(u: str) -> str:
    u = u.lower().rstrip("s") if not u.lower().endswith("business days") else "business day"
    return {"min": "minute", "hr": "hour"}.get(u, u)


def hours(n: str, u: str) -> float:
    return float(n) * UNIT_HOURS.get(unit_key(u), 24)


COMMON: set = set()


def stems(text: str, n: int = 5) -> set:
    return {w.lower()[:n] for w in re.findall(r"[A-Za-z]{5,}", text) if w.lower() not in STOP} - COMMON


def short(text: str, n: int = 60) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"[*`#>|]", "", text)).strip(" -")
    return text if len(text) <= n else text[: n - 1] + "…"


def lint(text: str, max_per_group: int = 6) -> dict:
    lines = text.splitlines()
    heads = [(i, len(m.group(1)), m.group(2).strip()) for i, ln in enumerate(lines)
             if (m := HEADING_RE.match(ln))]
    body = [(i, ln) for i, ln in enumerate(lines) if ln.strip() and not HEADING_RE.match(ln)]
    hints: dict[str, list[str]] = {}
    COMMON.clear()
    freq: dict[str, int] = {}
    for _, ln in body:
        for st in {w.lower()[:5] for w in re.findall(r"[A-Za-z]{5,}", ln)}:
            freq[st] = freq.get(st, 0) + 1
    COMMON.update(st for st, n in freq.items() if body and n / len(body) > DYNAMIC_STOP_SHARE)

    def add(group, item):
        bucket = hints.setdefault(group, [])
        if len(bucket) < max_per_group and item not in bucket:
            bucket.append(item)

    # conflicts: two values of one unit in one line, then all values per unit
    by_unit: dict[str, list[tuple[int, str]]] = {}
    for i, ln in body:
        found = [(m.group(1), unit_key(m.group(2))) for m in DUR_RE.finditer(ln)]
        for m in COUNT_RE.finditer(ln):
            found.append((m.group(1) or m.group(3).lower(), (m.group(2) or "times").lower().rstrip("s")))
        per = {}
        for v, u in found:
            per.setdefault(u, set()).add(v)
            by_unit.setdefault(u, []).append((i + 1, v))
        for u, vals in per.items():
            if len(vals) > 1:
                add("conflicts", f"L{i + 1}: {', '.join(sorted(vals))} {u}s in one rule. Which happens first, "
                                 f"and what applies in between?")
    for u, items in sorted(by_unit.items(), key=lambda kv: -len(kv[1])):
        if len({v for _, v in items}) > 1:
            add("conflicts", f"{u}s: " + ", ".join(f"L{ln}={v}" for ln, v in items[:8]))

    # timers: offset not shorter than a minimum duration on the same topic
    offsets = [(i, m.group(1), m.group(2), m.group(3)) for i, ln in body for m in OFFSET_RE.finditer(ln)]
    minimums = []
    for i, ln in body:
        for m in MIN_RE.finditer(ln):
            n, u = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            minimums.append((i, n, u))
    for oi, on, ou, rel in offsets:
        for mi, mn, mu in minimums:
            if oi == mi:
                continue
            shared = stems(lines[oi]) & stems(lines[mi])
            if shared and hours(on, ou) >= hours(mn, mu):
                add("timers", f"L{oi + 1} '{on} {ou} {rel}' is not shorter than the minimum at L{mi + 1} "
                              f"'{mn} {mu}' (shared: {sorted(shared)[0]}). For the shortest case it fires at or "
                              f"before the start.")

    # special states: one line, the model checks each against every action
    found_states = []
    for name, rx in STATES:
        srx = re.compile(rx, re.IGNORECASE)
        state_lines = [i + 1 for i, ln in body if srx.search(ln)]
        if state_lines:
            found_states.append(f"{name} (L{', L'.join(map(str, state_lines[:3]))})")
    if found_states:
        add("states", ", ".join(found_states) + ". For each state, which actions are allowed, blocked or refunded?")

    # opposing pairs
    for a, ra, b, rb in PAIRS:
        la = [i + 1 for i, ln in body if re.search(ra, ln, re.IGNORECASE)]
        lb = [i + 1 for i, ln in body if re.search(rb, ln, re.IGNORECASE)]
        if la and lb:
            add("pairs", f"{a} (L{', L'.join(map(str, la[:5]))}) vs {b} (L{', L'.join(map(str, lb[:5]))})")

    # out-of-scope leaks
    for start, lvl, title in heads:
        if not re.search(r"out of scope|non-goals?|not in scope|exclusions?", title, re.IGNORECASE):
            continue
        end = next((i for i, l2, _ in heads if i > start and l2 <= lvl), len(lines))
        for k in range(start + 1, end):
            item = lines[k].strip()
            if not item.startswith(("-", "*")):
                continue
            for stem in sorted({w.lower()[:7] for w in re.findall(r"[A-Za-z]{6,}", item) if w.lower() not in STOP}):
                hits = [i + 1 for i, ln in body if not (start <= i < end) and re.search(r"\b" + stem, ln, re.I)]
                if 0 < len(hits) <= 3:
                    add("scope", f"L{k + 1} '{short(item, 40)}' is out of scope, but '{stem}…' appears at "
                                 f"L{', L'.join(map(str, hits))}")

    # roles
    roles = []
    for i, ln in enumerate(lines):
        if re.match(r"^\|\s*(role|persona|user type|actor)s?\s*\|", ln.strip(), re.IGNORECASE):
            j = i + 2
            while j < len(lines) and lines[j].strip().startswith("|"):
                cell = lines[j].strip().strip("|").split("|")[0].strip().strip("*")
                if cell:
                    roles.append((cell, j + 1))
                j += 1
            break
    if roles:
        table = {ln for _, ln in roles}
        start = next((i for i, lvl, _ in heads if lvl == 2), 0)
        named_at: dict[str, list[int]] = {}
        for i, ln in body:
            if i < start or i + 1 in table:
                continue
            for r, _ in roles:
                if re.search(r"\b" + re.escape(r) + r"s?\b", ln):
                    named_at.setdefault(r, []).append(i + 1)
        mentions = [f"{r} L{', L'.join(map(str, ls[:6]))}" for r, ls in named_at.items()]
        add("roles", f"table: {', '.join(r for r, _ in roles)} (L{roles[0][1]}-L{roles[-1][1]}). "
                     "Check each rule below against the table. Named in rules: " + ("; ".join(mentions) or "none"))

    # money and time zone
    money = [i + 1 for i, ln in body if MONEY_RE.search(ln)]
    if money:
        add("money", "amounts, rounding, units or tax at L" + ", L".join(map(str, money[:14])))
    if not TZ_RE.search(text):
        timed = [i + 1 for i, ln in body if TIME_RE.search(ln)]
        if timed:
            add("time", "time rules with no time zone anywhere: L" + ", L".join(map(str, timed[:10])))
    for i, ln in body:
        if SERVER_TIME_RE.search(ln):
            add("time", f"L{i + 1} uses {SERVER_TIME_RE.search(ln).group(0)!r}. Which time zone, and what do users in "
                        "other zones see?")

    # boundary: a rate tied to a time window, and prices that can change mid-flow
    for k, (i, ln) in enumerate(body):
        near = " ".join(b for _, b in body[max(0, k - 1):k + 2])
        if WINDOW_RE.search(ln) and RATE_RE.search(near):
            add("boundary", f"L{i + 1} ties a rate to a time window. Which rate applies to a session, booking or "
                            "order that spans the boundary?")
        if CHANGE_RE.search(ln):
            add("boundary", f"L{i + 1} lets a price or rate change. Which value applies to work already in progress "
                            "(open sessions, carts, bookings, quotes)?")

    # groups: membership of several teams or accounts
    for i, ln in body:
        m = GROUP_RE.search(ln)
        if m:
            noun = re.sub(r"(?:ies)$", "y", m.group(1).lower())
            noun = noun[:-2] if noun.endswith("ches") else noun.rstrip("s") if not noun.endswith("ss") else noun
            add("groups", f"L{i + 1} a user can belong to more than one {noun}. Whose limits, payer and "
                          "visibility apply, and what changes when they leave one?")

    # degraded: failure modes next to limits
    deg = [i + 1 for i, ln in body if DEGRADED_RE.search(ln)]
    lim = [i + 1 for i, ln in body if LIMIT_RE.search(ln) and i + 1 not in deg]
    if deg and lim:
        add("degraded", f"offline or failure at L{', L'.join(map(str, deg[:5]))}. Which limits and checks at "
                        f"L{', L'.join(map(str, lim[:6]))} still hold then, and what happens if it never recovers?")

    # partner: third-party prices or fees
    for i, ln in body:
        if PARTNER_RE.search(ln) and RATE_RE.search(ln):
            add("partner", f"L{i + 1} a third party sets a price or fee. Can it change after it is shown, and which "
                           "value is charged, refunded and settled?")

    # events
    idents = [(m.group(1), i + 1) for i, ln in body for m in BACKTICK_RE.finditer(ln)]
    if idents:
        add("events", "identifiers: " + ", ".join(t for t, _ in idents[:20])
            + ". Check each action has its event, email and audit entry, and duplicates or retries are safe.")

    # worked examples
    ex = [i + 1 for i, ln in body if EXAMPLE_RE.search(ln) and re.search(r"\d", ln)]
    if ex:
        add("examples", "recompute L" + ", L".join(map(str, ex[:10])))
    return hints


def render(hints: dict) -> str:
    order = ["conflicts", "timers", "boundary", "states", "pairs", "groups", "degraded", "partner", "scope", "roles",
             "money", "time", "events", "examples"]
    out = []
    for g in order:
        for h in hints.get(g, []):
            out.append(f"[{g}] {h}")
    return "\n".join(out) if out else "(no hints)"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                 epilog="Exit codes: 0 ok, 2 file not found or unreadable.")
    ap.add_argument("snapshot", help="normalized PRD text from extract_prd.py")
    ap.add_argument("--max-per-group", type=int, default=6, help="max hints per group (default 6)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = ap.parse_args(argv)
    p = Path(args.snapshot)
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"prd_lint: error: cannot read {p}: {exc}", file=sys.stderr)
        return 2
    hints = lint(text, args.max_per_group)
    print(json.dumps(hints, indent=1, ensure_ascii=False) if args.json else render(hints))
    return 0


if __name__ == "__main__":
    sys.exit(main())
