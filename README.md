# QA-AI-Workflow
AI-assisted QA workflow built on Claude skills and agents. Generate a test plan from a PRD, write scenarios across seven test types, expand them into ISTQB-style test cases, with reviewer agents gating every output. Playwright test agents for automation.

---

## QA test scenario skills

Claude skills that take a user story and a test plan and produce test scenarios, then test cases. A scenario is a short, high-level statement of what to test, such as "Account lockout at checkout sign-in". The test cases a tester later writes from it carry the trigger, data and expected result.

The skills live in `.claude/skills/`, so Claude Code picks them up when it runs in this folder.

| Skill | What it does |
|---|---|
| `qa-test-plan-generator` | Builds or updates a QA test plan from a PRD. Writes to `docs/test-plans/` |
| `functional-test-scenarios` | Functional scenarios: journeys, business rules, negative, boundary and edge conditions |
| `api-test-scenarios` | API workflows: contract, validation, authorisation, errors |
| `security-test-scenarios` | Abuse and threat cases |
| `accessibility-test-scenarios` | Key user flows with assistive technology (keyboard, screen reader, contrast, zoom) |
| `performance-test-scenarios` | User journeys under load, stress, spike and endurance |
| `compatibility-test-scenarios` | Critical flows across the browser, device and OS tiers in the test plan |
| `usability-test-scenarios` | User tasks: wording, feedback, error recovery, efficiency |
| `test-case-design` | Adds step-by-step test cases to a scenario file: one row per condition, scenario columns repeated on each row, Test Case IDs running continuously (`TC-001`, `TC-002`, ...) |

### How it runs

1. Give the user story and the test plan once. They are saved to `test-scenarios/<story-id>/.inputs/` and reused by every later skill.
2. Run a scenario skill. It writes a draft to `test-scenarios/<story-id>/.drafts/<type>.md`.
3. The `scenario-reviewer` agent checks the draft against the skill rules, the story and the plan. Failures are fixed and re-checked, up to 3 rounds.
4. On PASS, the file moves to `test-scenarios/<story-id>/<type>.md`.
5. Run `test-case-design` to add test cases to that file. The `test-case-reviewer` agent gates it the same way.

The gate rules are in `CLAUDE.md`. The two reviewer agents are in `.claude/agents/`.

### What's in this folder

| Path | What it is |
|---|---|
| `.claude/skills/` | The skills above |
| `.claude/agents/` | `scenario-reviewer` and `test-case-reviewer`, the quality gates |
| `CLAUDE.md` | The workflow and quality gate that every scenario skill follows |

`test-scenarios/` and `docs/` are written at run time and are git-ignored.
