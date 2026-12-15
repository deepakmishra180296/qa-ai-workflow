---
name: qa-test-plan-generator
description: Generates or updates a validated Markdown QA test plan from a PRD in any industry, which doubles as the product's QA knowledge base. The plan explains the product, roles and access, scope, approach, environments, risks, and entry and exit criteria, then catalogues every PRD feature from a QA view and lists the Critical and High requirement gaps with owners and questions. Updates an existing plan from a changed PRD by analyzing only what changed. Reads Markdown, text, Word .docx, Confluence pages, pasted text, and optional OpenAPI specs. Use when the user asks to create, draft, update, or refresh a test plan, master test plan, or test strategy, to review a PRD, spec, or user stories for testability gaps, or to build a QA knowledge base, even if they only say "plan QA for this spec". Do NOT use for test scenarios, test cases, Gherkin, automation scripts, running tests, or logging or triaging defects.
effort: medium
---

# QA Test Plan Generator

Turn a PRD into a test plan with two parts. Sections 1 to 7 explain the product and how it will be tested, and read in 15 to 20 minutes. Sections 8 and 9 are reference tables, with every feature and every Critical and High gap, and have no length limit.

**Paths:** `<skill>` is this skill's base directory. Run commands from the project root.

## Hard rules

- **No test scenarios, test cases, steps, expected results, Gherkin, or defects.** The validator fails a plan that has them. If the user asks for them, say it's out of scope for this skill and stop.
- **Only Critical and High gaps go in the plan.**
- **Never invent** requirements, roles, numbers, or integrations. Anything the PRD doesn't settle becomes a gap.

## Token rules

- Run `prepare.py` once. Its output holds the PRD, hints, probes, and skeleton. Don't Read those files.
- Decide every gap and its severity before writing. Don't draft the plan in your reasoning.
- Write and validate in one Bash call (Step 5). Never re-read the plan.

## Step 1: Get the PRD

If the request names a file or a Confluence link, or contains requirements, go to Step 2. Otherwise ask once with `AskUserQuestion` ("Where is the PRD?": `Markdown or text file`, `Word document (.docx)`, `Confluence page`, `Paste the text`), then ask for the path or text and a short product name. Never guess a path.

## Step 2: Prepare

Run `python3 <skill>/scripts/prepare.py <prd> --slug "<name>"`.

- **Pasted text:** first write it unchanged to `docs/test-plans/sources/<name>-prd.source.md`.
- **Confluence:** save the page body from a tool whose name contains `confluence` or `atlassian` to `docs/test-plans/sources/<name>-prd.source.<html|md|json>`. Never write page content from memory.
- **PDF or .doc:** not supported. Ask for .docx, .md, or pasted text.
- **OpenAPI spec:** also run `python3 <skill>/scripts/summarize_openapi.py <spec>` and treat its signals as gap candidates.

Exit 2 means a bad path, 3 an unsupported format, 4 an unreadable file: relay the message. Exit 1 means update mode found no changes: say the plan is current and stop. If FACTS says `mode: UPDATE`, read `references/update-mode.md` and follow it instead of Steps 3 to 5. If the plan path says EXISTS, ask before overwriting, else write `-v2`.

## Step 3: Find the gaps

Confirm or drop each lint hint and probe against the PRD text. Then run every sweep. The sweeps are a floor: also log any other Critical or High gap a QA lead would raise in review.

1. **Contradictions:** two values or rules for the same thing. Each acceptance criterion against the rule it tests.
2. **Roles and access:** every role against every action, including actions missing from the role table. Who sees whose data. A user in several groups (teams, accounts, fleets, sites): whose limits, payer and visibility apply, and what changes when they leave.
3. **Numbers and money:** recompute every worked example. Tax included or added, rounding, units, inclusive or exclusive bounds, caps, minimum balances, and what happens when a balance or limit runs out mid-flow.
4. **Which rule applies:** an event that spans a boundary (peak hours, midnight, a period end), a value that changes mid-flow (price, plan, role), and a third-party value that can change after the user sees it.
5. **Time and states:** time zones, expiry, retries, and timers against minimum durations. What each action does in each special state.
6. **Lifecycle:** everything that is created, paid, reserved or credited. Cancel, fail, expire and refund on each path, and who may do each.
7. **Degraded mode:** offline devices, missing or duplicate callbacks, retries, out-of-order events, signature checks. Which limits and checks still hold, and what happens if it never recovers.
8. **Data:** retention against deletion, personal and payment data, consent, and the audit trail.
9. **Safety:** any remote or automatic action that could hurt a person or damage equipment.
10. **Measurability:** every NFR or vague term without a number QA can test.

Write one gap per decision the owner must make. Merge parts only when one answer settles them all.

**Severity.** Test each gap:

| Severity | Test |
|---|---|
| Critical | If it shipped as written, you would stop the release, because a person could be harmed (safety), the wrong person could see or change personal, payment or account data (security), data could be lost or kept or deleted against a legal duty (data), a law, tax or card rule would be broken (compliance), or money would be wrong on every transaction or without limit (money). |
| High | It changes how a P0 or P1 feature behaves, but the harm is bounded or the owner settles it by choosing between stated options. |

These are High unless they pass the Critical test on their own: two stated values that disagree (10 or 15 minutes), a wrong worked example, a missing time zone or boundary rule, an undefined fee or limit, a vague NFR. Critical is usually under a third of the gaps. If you have more, re-test each one.

In the Gap cell, cite both sides and name the concrete loss. **Assume until answered** is the reading QA tests with until the owner replies. Use only values the PRD states, and never the reading that hides the problem. If no reading is safe, write "Blocked".

## Step 4: Write the plan

Fill the PLAN SKELETON from the prepare output and keep its section order. Leave Contents empty: `--fix` builds it.

**Sections 1 to 7** (15 to 20 minutes, 4,000 words or fewer):
- **Summary:** describe the product so a new tester understands it without the PRD: what it is, why it's built, the main journeys in order, the rules that drive testing (money, limits, timers, states, data), and the systems it depends on. Use 250 to 500 words, in your own words.
- **Roles:** a role × action table with ✅ ❌ ❓, where ❓ cites the gap.
- **Approach:** only the test types this product needs. **Risks:** five or fewer delivery or test risks that aren't gaps. **Entry and exit:** name the gaps that must be answered before entry.
- Bullets stay under 60 words and table cells under 30. Describe a gap only in section 9 and cite its ID elsewhere.

**Section 8, feature catalogue:**
- Every requirement ID in FACTS appears in an ID cell. One feature per row ("FR-04, AC-2"). A PRD section with testable behaviour but no ID gets a QA ID such as QA-F01.
- **QA focus:** a comma list of the rules, limits, roles, states and integrations to verify. Not steps, not expected results.
- **Priority:** P0 for money, security, data, safety or the critical path. P1 core, P2 secondary, P3 cosmetic.
- **Gaps:** the gap IDs that affect the feature, or None. Every gap is cited by at least one feature.
- Over 12 rows: group them under `###` area headings. Put the key states on one line above the first table.

**Section 9, gap analysis:** every Critical and High gap from Step 3, Critical first.

**Style:** plain words, one idea per sentence. No em dashes, no semicolons, no stock phrasing ("robust", "seamless", "leverage", "comprehensive"). Write an unknown as "Not specified in the PRD. See GAP-03.", never TBD or TODO.

```markdown
| FR-07, AC-3 | Delivery slot booking | Slot capacity, 2-hour cut-off, depot time zone, dispatcher override | P0 | GAP-04 |
| GAP-04 | FR-07, BR-1 | Cut-off has no time zone, and depots span 3 zones. Orders placed near the cut-off can miss the van. | High | Depot or customer time zone? | Product | Depot time zone |
```

## Step 5: Write and validate in one call

Use one Bash call, with the paths from FACTS:

```bash
python3 <skill>/scripts/validate_test_plan.py <plan> --prd <snapshot> --fix --stdin <<'PLAN_EOF'
<the whole plan>
PLAN_EOF
```

If the shell rejects the command, write the plan with Write and run the same command without `--stdin`.

On exit 1, fix the errors with Edit and rerun without `--stdin`, three rounds at most. Also fix `W-COVERAGE-MISSING`, `W-GAP-ORPHAN`, `W-SUMMARY-THIN`, `W-REPEAT`, and `W-STYLE-*`. On `W-SEVERITY-SKEW`, re-test each Critical gap and change the ones that fail to High. Never fix a warning by dropping features or gaps. Don't report success without exit code 0.

## Step 6: Report

Use the validator STATS, in 10 lines or fewer:

```markdown
**Test plan:** `docs/test-plans/carelink-test-plan.md` (passed validation, sections 1 to 7 about 12 min)
**Features:** 24 rows, all 31 requirement IDs covered (P0 9, P1 10, P2 4, P3 1). **Gaps:** 5 Critical (data 3, safety 2), 14 High.

**Decide first**
1. GAP-01 (data): Are visit records deleted after 30 days (FR-06) or kept 7 years (NFR-2)? Product, Legal.

**Next:** send the gap questions to their owners.
```

## Guardrails

- Never overwrite a plan without confirmation, except in update mode. `--stdin` refuses to replace an existing file. Never change the source PRD.
- Never skip validation.

## Resources

| Path | When |
|---|---|
| `scripts/prepare.py` | Step 2. Extraction, lint, probes, the skeleton, and the diff in update mode |
| `scripts/validate_test_plan.py` | Step 5, always with `--fix` |
| `references/update-mode.md` | Only when prepare prints `mode: UPDATE` |
| `scripts/apply_update.py` | Update mode patch |
| `scripts/summarize_openapi.py` | Step 2, optional API spec |
| `scripts/extract_prd.py`, `prd_lint.py`, `diff_prd.py` | Called by prepare. Run directly only to debug (`--help`) |
| `references/probes.md`, `assets/*` | Printed or copied by prepare. Never Read them |
