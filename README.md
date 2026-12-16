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

Seven Claude skills that write test scenarios from a user story: functional, API, security, accessibility, performance, compatibility and usability. A scenario is a short, high-level statement of what to test, such as "Account lockout at checkout sign-in". The test cases a tester later writes from it carry the trigger, data and expected result. Most of the rules are the same, so they're written once and one command builds all seven.

An eighth skill, `test-case-design`, then adds the test cases to the same scenario file: one row per condition, the scenario's columns repeated on each row, and Test Case IDs running continuously (`TC-001`, `TC-002`, …). It is written by hand in `skills/test-case-design/`, not built from `source/`.

### What's in this folder

| Folder / file | What it is | When you touch it |
|---|---|---|
| `source/shared.md` | Rules every type follows: what a scenario is, input, output table, IDs, (practice) and (gap) tags, priority, sorting, reply | To change a rule for **all** types |
| `source/<type>.txt` | What one type does differently: description, focus, scenario shape, coverage list, priority levels, examples, ID prefix | To change **one** type |
| `source/defaults.txt` | Fallback values for slots a type file doesn't set | Rarely |
| `skills/<name>-test-scenarios/SKILL.md` | The finished scenario skills. These are the files you upload to Claude | Never edit by hand: the build overwrites them |
| `skills/test-case-design/` | The test case skill and its references. Not built | Edit by hand |
| `.claude/agents/` | `scenario-reviewer` and `test-case-reviewer`, the quality gates | When a rule changes |
| `build.py` | Builds `skills/` from `source/` | Never |

### Changing a rule

1. Edit `source/shared.md` (all types) or one `source/<type>.txt` file.
2. Run:
   ```bash
   python3 build.py
   ```
3. Upload each changed `skills/<name>/SKILL.md` to Claude (below).

The build stops with a message if a type file has a misspelt key or a slot is missing a value.

### Uploading to Claude (stays private to you)

On claude.ai, open **Plugins**. For each skill: **⋯** → **Upload new version** → drop in that skill's `SKILL.md` from `skills/<name>/` → **Upload**.

This replaces only your own copy, which is listed as "By you". Nothing is shared unless you choose **Share**, and earlier versions stay in the version history.

### How a type file works

Each value starts with a line `@@ key`, and everything up to the next `@@` line is its value. Keys fill the `{{key}}` slots in `shared.md`. Any key a type file leaves out falls back to `defaults.txt`.

To add a new type, copy `source/usability.txt`, change the values and run the build.
