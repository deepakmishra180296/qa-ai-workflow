# Test scenario workflow and quality gate

Applies to every scenario skill: functional, API, security, accessibility, usability, performance, compatibility (any `*-test-scenarios` skill).

## Inputs: collected once

The user gives the user story and the test plan once, at the start (pasted text, file or link).

1. On first receipt, save both in full to `test-scenarios/<story-id>/.inputs/user-story.md` and `test-scenarios/<story-id>/.inputs/test-plan.md` (use a short feature name if there is no story ID).
2. For every later scenario skill in the same session or story, reuse these files. Never ask for the story or plan again unless one is missing or the user says it changed.

## Gate: runs automatically on every scenario skill run

1. Write the skill's output to a draft at `test-scenarios/<story-id>/.drafts/<type>.md`, not to its final path.
2. Spawn the `scenario-reviewer` agent with the draft path, the two `.inputs/` paths and the skill name. Do this without being asked.
3. If it returns FAIL, apply every fix to the draft (keep existing Scenario IDs stable) and re-run the reviewer. Repeat up to 3 rounds.
4. Only after PASS, move the draft to `test-scenarios/<story-id>/<type>.md` and present it. If that file already holds test cases (it has a Test Case ID column), ask before replacing it and keep every case row of the scenarios that stay. Until then the user sees nothing: no draft, no review output, no rounds.
5. Reply with the skill's usual output (file path, count, assumptions, gaps) plus one line: "Reviewed against the skill rules: passed."
6. If it still fails after 3 rounds, do not present the file as final. Say so in one line, list only the unresolved items, and leave the draft in `.drafts/`.

## Test case skill gate

The `test-case-design` skill (test cases written from a scenario file or a story) runs its own gate. It adds the test cases to the scenario file itself, as new columns and rows with the scenario columns repeated on every row. It writes the extended file to a draft at `test-scenarios/<story-id>/.drafts/<type>.md`, spawns the `test-case-reviewer` agent with the draft and the live scenario file, applies fixes for up to 3 rounds, and only after PASS moves the draft over `test-scenarios/<story-id>/<type>.md`. It never changes the scenario columns, and the live file stays as it is until PASS. On the story route (no scenarios) the file is `test-scenarios/<story-id>/story-test-cases.md`. Test Case IDs run continuously (`TC-001`, `TC-002`, …) and are never reused. The `scenario-reviewer` agent reviews the scenario columns only.
