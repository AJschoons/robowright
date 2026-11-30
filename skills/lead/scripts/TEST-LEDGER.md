# Run roster — test ledger

Rows in `BEHAVIORS.md`. Each mutation was a literal text replacement in `run-roster.py` (or, for the template
rows, `skills/planner/PROJECT-TEMPLATE.md`), the suite run, and the file restored from the commit; `git status` was
clean after the pass. Predictions were written before each run. A round applies its mutations together, on
disjoint statements with disjoint predicted sets, except where a row says otherwise.

## 070 · a unit is named by its plain name, then its id (2026-11-29)

Run: `python3 skills/lead/scripts/test_run_roster.py` (about 8 s); the template rows by
`python3 -m unittest tests.dash.test_dash.ProjectTemplate`.

Red at the spec commit: 22 of 25 `UnitNameTests` and both `ProjectTemplate` tests, each on its assertion. Green at red,
so each owed a kill below: 039-N2, 070-R7, 070-R11a.

| # | round | mutation | predicted | observed | verdict |
|---|---|---|---|---|---|
| M2 | 1 | `clean_name` keeps whitespace runs (`.strip()` only) | R12a, R12b | R12a, R12b | KILLED |
| M4 | 1 | the `Name`-header cell-count guard never fires | R10a, R10b, R10c | R10a, R10b, R10c | KILLED |
| M7 | 1 | `render` prefixes `plan_unit` even when it is None | R7, 039-N2 | R7, 039-N2 | KILLED |
| M9 | 1 | the Name cell goes into the slug-tail field that maps a session | D17 | D17 | KILLED |
| M3 | 2 | `clean_name` keeps control bytes | R9a, R9b, R8c, R9c | R9a, R9b, R8c, R9c | KILLED |
| M8 | 2 | no name prints `U7 ()` instead of the bare id | R11a, R10c | R11a, R10c | KILLED |
| M10 | 2 | a tracker-key row ignores its Name cell | R5 | R5 | KILLED |
| M12 | 2 | template header without `Name` | T1 | T1 | KILLED |
| M1 | 3 | the Name cell is never used | R1, D17, R5, R8a, R8b, R8c, R9a, R12a, R12b, D7 | the same | KILLED |
| M13 | 3 | template Design + QA row with an empty Name cell | T2 | T2 | KILLED |
| M5 | 4 | the name cut at 39 instead of 40 | R8a, R8b, R8c, R8d | R8a, R8b, R8c, R8d | KILLED |
| M11 | 4 | an empty Name cell counts as a name (no fallback) | R2, R3a, R3b, R4, R4b, R6, R9b, R9c, R8d, R10a, R10b | the same | KILLED |

M5 and M11 both predicted R8d, by different paths; each has kills of its own besides it. No wrong prediction.
