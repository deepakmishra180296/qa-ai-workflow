# playwright-test-agents
Testing framework using playwright test agents (Planner, generator and healer) in TS.

## AI Workflow and Framework

### What we have
- User story
- Application

### Workflow by phase

#### 1. Requirement review, test strategy, test planning, test infrastructure
- **Test Agent – Planner:** Based on the user story, it creates the test plan.

#### 2. Test design and analysis (what you need for testing), automation architecture
- **Hook: Setup**
  - Install dependencies (Playwright)
  - Initialise the git repo
  - Project scaffolding
- **Skill 0:** Establish test designs, coding standards, principles and framework.
- **Skill 1:** Feature file creation from the test plan (created by the Planner agent).
- **Skill 2:** Page Object Model (POM) – Playwright MCP will do this.
- **Hook / Skill:** Fixtures and utilities.

#### 3. Test script generation
- **Test Agent – Generator** creates the test scripts.

#### 4. Debugging
- **Test Agent – Healer** debugs and fixes failing tests.

#### 5. Reporting
- **Hook: Reports**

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
| `test-scenarios/<story-id>/` | Output: scenario files with test cases, plus `.inputs/` and `.drafts/` |
| `docs/test-plans/` | Output of `qa-test-plan-generator` |

`test-scenarios/` and `docs/` are written at run time and are git-ignored.

### Building the scenario skills (local only)

The seven `*-test-scenarios` skills share most of their rules, so they are generated from templates and are not edited by hand. The templates and scripts are kept locally and are git-ignored:

- `source/shared.md`: rules every type follows (what a scenario is, input, output table, IDs, `(practice)` and `(gap)` tags, priority, sorting, reply)
- `source/<type>.txt`: what one type does differently. Each value starts with a `@@ key` line and runs to the next `@@` line. Keys fill the `{{key}}` slots in `shared.md`; missing keys fall back to `source/defaults.txt`
- `build.py`: builds each `SKILL.md` from `source/`
- `package_plugins.py`: packages the skills into plugin folders and zips under `plugins/`

To change a rule, edit `source/shared.md` (all types) or one `source/<type>.txt`, then run `python3 build.py`. `test-case-design` and `qa-test-plan-generator` are written by hand and are not built.

### Uploading to Claude (stays private to you)

On claude.ai, open **Plugins**. For each skill: **...** > **Upload new version** > drop in that skill's `SKILL.md` > **Upload**. This replaces only your own copy. Nothing is shared unless you choose **Share**, and earlier versions stay in the version history.
