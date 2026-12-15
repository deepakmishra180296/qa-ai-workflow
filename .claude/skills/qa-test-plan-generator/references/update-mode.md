# Update mode

Read this only when prepare prints `mode: UPDATE`. It replaces Steps 3 to 5 of SKILL.md.

The prepare output lists the changed PRD lines, the requirement IDs they touch, the full plan rows that cite those IDs, and sections 1 to 7 with line numbers. Don't Read the plan.

1. Analyze only the changed lines, with the Step 3 sweeps, the severity test, and the hints on changed lines.
2. Write every change into one patch file at the `patch` path from FACTS, then run `python3 <skill>/scripts/apply_update.py <plan> <patch>`:

   ```text
   @meta version 0.2
   @meta date <date from FACTS>
   @delete GAP-03                   # a gap the change resolves (also cleared from Gaps cells)
   @replace FR-04                   # rewrite a feature or gap row by the ID in its first cell
   | FR-04 | ... full new row ... |
   @replace-line 19                 # a line in sections 1 to 7, by its line number
   - **Readiness:** ...
   @add feature                     # rows for new requirements
   | FR-13 | ... |
   @add gap                         # new gaps, with any new ID such as GAP-90
   | GAP-90 | ... |
   @add risk
   | RISK-04 | ... |
   ```

   Line numbers and IDs refer to the plan before the patch. Exit 1 lists any ID or line that wasn't found, and nothing is written. Correct the patch and rerun.
3. If the change alters what the product does, update the matching Summary lines with `@replace-line`.
4. Run `python3 <skill>/scripts/validate_test_plan.py <plan> --prd <snapshot> --fix`. `--fix` renumbers the gaps once no stale reference remains. Fix an `E-UNDEFINED-REF` with a one-line Edit. Don't report success without exit code 0.
5. Report: start with what changed (gaps resolved and added, features edited), then the Step 6 lines.
