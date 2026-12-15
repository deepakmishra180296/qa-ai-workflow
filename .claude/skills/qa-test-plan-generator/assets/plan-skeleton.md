---
doc_type: qa-test-plan
feature: "{{Product or feature name}}"
slug: "{{slug}}"
version: "0.1"
status: Draft
prd_source: "{{PRD path or URL}}"
prd_snapshot: "sources/{{slug}}-prd.txt"
generated_on: "{{YYYY-MM-DD}}"
---

# Test Plan: {{Product or feature name}}

**Status:** Draft 0.1, {{date}}. **QA owner:** {{name or Unassigned}}. **Source:** [PRD snapshot](sources/{{slug}}-prd.txt), version {{PRD version or "not stated"}}. **Team standards:** [qa-standards.md](qa-standards.md).

## Contents

## 1. Summary

**What it is:** {{2 to 4 sentences: what the product does, for whom, on which platforms, and what this release covers}}

**Why it's being built:** {{the problem, and the PRD's goal or success measure}}

**How it works:**
- {{one bullet per main journey, in order: who does it, what happens, the key rule}}

**Rules that drive testing:**
- {{the money, limit, timer, state and data rules QA will check most}}

**Systems it depends on:** {{external services, devices and partners, and what each one does}}

**Readiness:** {{"Ready for test design", or "Not ready: N Critical gaps affect P0 features"}}

**Decide first:** {{up to three GAP IDs, each with its owner}}

## 2. Users, roles and access

| Action | {{Role A}} | {{Role B}} |
|---|---|---|
| {{action}} | ✅ | ❓ GAP-01 |

✅ allowed, ❌ denied, ❓ unclear (cites the gap).

- **Access rules:** {{sign-in, data visibility, audit. Only what the PRD says}}

## 3. Scope

- **In scope:** {{feature areas with requirement IDs}}
- **Out of scope:** {{items, with a short reason}}

## 4. Test approach

| Test type | Focus | How | Automated |
|---|---|---|---|
| {{Functional}} | {{requirement IDs or areas}} | {{approach and tool}} | {{Yes, in CI}} |

- **Integrations and dependencies:** {{each external system, and whether QA uses a sandbox, a mock, or the real service}}
- **Defects:** logged and triaged per [qa-standards.md](qa-standards.md).

## 5. Environments and test data

- {{environments, test accounts per role, and data sets this product needs beyond qa-standards.md}}

## 6. Risks

| ID | Risk | Impact | Mitigation | Owner |
|---|---|---|---|---|
| RISK-01 | {{delivery or test risk that isn't already a gap}} | {{High}} | {{action}} | {{owner}} |

## 7. Entry and exit criteria

- **Entry:** {{conditions to start, including which gaps must be answered}}
- **Exit:** {{measurable conditions to finish}}
- **Suspend and resume:** {{when to pause testing and what restarts it}}

## 8. Feature catalogue

**Key states:** {{State A → State B → State C. Remove this line if nothing has a lifecycle.}}

| ID | Feature | QA focus | Priority | Gaps |
|---|---|---|---|---|
| {{FR-01}} | {{short name}} | {{rules, limits, roles and integrations to verify}} | {{P0}} | {{GAP-01 or None}} |

## 9. Gap analysis

| ID | Req | Gap | Severity | Question | Owner | Assume until answered |
|---|---|---|---|---|---|---|
| GAP-01 | {{FR-03, AC-2}} | {{both sides of the conflict or the missing rule, and the loss}} | {{Critical: data}} | {{"A or B?"}} | {{Product}} | {{a safe reading, or "Blocked"}} |
