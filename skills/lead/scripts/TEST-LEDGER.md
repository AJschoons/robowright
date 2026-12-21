# Lead scripts — test ledger

Rows in `BEHAVIORS.md`. Each mutation was a literal text replacement in the script under test (or, for the template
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

## 080 · an accept names its target, wherever the branch is held (`accept.sh`, `merged_tree.py`)

Run: `python3 skills/lead/scripts/test_accept.py` and `python3 skills/lead/scripts/test_merged_tree.py`. Rows in
`BEHAVIORS.md`, PB-A24 on and PB-M1 on. Each mutation was a literal replacement checked against its anchor, the suites
run, and the file restored; `git status` was clean after each round. Predictions were written before each run.

Red at the spec commit: every row but those below, each on its assertion. Green at red, so each owed a kill:
PB-A24–A30, A32, A33, A37–A39, A42–A45, A54–A59, PB-M1, M2, M6–M8, M10.

| # | round | mutation | predicted | observed | verdict |
|---|---|---|---|---|---|
| 080M-a | 1 | both `integrated:` lines say `on main (<target>)` | A24, A32, A33, A56 | A24, A32, A33, A56, A27, A57 | KILLED |
| 080M-b | 1 | `recorded:` becomes `record:` | A25 | A25 | KILLED |
| 080M-c | 1 | the session form's main-clone clean check never refuses | A26, A43, A44 | A26, A43, A44 | KILLED |
| 080M-f | 2 | the patch-id comparison inverted | A30, A37, A39 | A30, A37, A39 | KILLED |
| 080M-g | 2 | the gated verdict inverted | A28, A29, A38, M10 | A28, A29, A38, M9, M10 | KILLED |
| 080M-i | 2 | `prepare` reads `--onto` after making its folder, outside the cleanup | M6, M7, M8 | M6, M7, M8 | KILLED |
| 080M-j | 3 | an unheld target moved by `update-ref` without the old id | A54, A55 | A54, A55, A76 | KILLED |
| 080M-k | 3 | a main-clone holder moved by `update-ref`, not a fast-forward | A42 | A42 | KILLED |
| 080M-l | 3 | `prepare` without the attribute flags | M1, M2 | M1, M2 | KILLED |

A27 and A57 were predicted for a mutation of the `moved:` line, which became redundant once 080M-a reddened them; its
slot went to the launcher (`tests/run-launch/TEST-LEDGER.md`). No wrong prediction here.

Deleted, unproven at the three-round ceiling (the rows stay, marked untested): A45, A58, A59. A fourth round would have
run: the session form's target defaulting to `main`; `is not on <target>` becoming `is not on the target` in the
direct form; the direct conflict dropping `onto <target>`.

## 080 · an accepted session says its commit and the branch it landed on (`run-roster.py`)

Unproven at red: R1, R3, R4, R18 (`BEHAVIORS.md`, run-roster.py · 080). The other fifteen failed on their Thens before
the change. One scoped run of `AcceptedRowTests`, `AcceptRecordTests` and `AcceptedJsonTests` per round.

| # | round | mutation | predicted | observed | verdict |
|---|---|---|---|---|---|
| 080M-r1 | 1 | an accepted session's verdict becomes `accepted` | R1 (+ R2, R5–R17) | R1, R2, R5–R17, R4 | KILLED |
| 080M-r2 | 2 | `ACCEPTED_SHA` accepts any non-empty text | R4, its string cases | R4's five string cases | KILLED |
| 080M-r3 | 3 | every `done` row prints `accepted` and the id, or nothing | R3 (+ R4) | R3, R4 | KILLED |
| 080M-r4 | gate fix | `accepted_branch` takes any record's branch, and runs with no accepted commit | R18 (+ R8, R9) | R18, R8, R9 | KILLED |

080M-r1 also reddened R4, which asserts no `accepted` in the cell: a wrong prediction, which masked 080M-r2 in round
1, so 080M-r2 ran alone in round 2. R4's integer case is held by the `isinstance` check, not by `ACCEPTED_SHA`. No
tests deleted.

080M-r4 ran after the unit gate found R18 left out of the three rounds; it is outside the round ceiling. R20 is the
regression test for the gate's other finding (an accept between two `--since` ticks printed `no change`): red on the
unfixed tree (`no change since last tick: 1 session(s), 0 unfinished`), green with the two keys in `fingerprint`.

## 079 · the session form merges onto a moved target (`accept.sh`)

Run: `python3 skills/lead/scripts/test_accept.py`, one run per round. Rows MV1–MV14 (accept.sh · the session form
merges onto a moved target); X-rows are the `--direct` tests the shared helpers reach. Predicted before each round.

| # | round | mutation | predicted | observed | verdict |
|---|---|---|---|---|---|
| 079A-1 | 1 | an unmoved target also prints `main moved: 0 commits` | MV12 | harness error: the edit landed in the moved branch, so the unmoved path never ran mutated | re-run in round 2 |
| 079A-2 | 1 | the moved accept records the target's id, not the squash | MV2 | MV2 | KILLED |
| 079A-3 | 1 | the main-clone clean check skipped when the target moved | MV14 | MV14 | KILLED |
| 079A-4 | 1 | a moved accept also prints `tree-identical: no` | MV10 | MV10 | KILLED |
| 079A-1 | 2 | as round 1, placed in the unmoved branch | MV12 | MV12 | KILLED |
| 079A-5 | 2 | an unexpected merge-tree exit refuses `range-conflicts` instead of failing | MV13 | MV13 | KILLED |
| 079A-6 | 2 | merge-tree's conflict exit read as a clean merge | MV5, MV6, X5 | MV5, MV6, X5 | KILLED |
| 079A-7 | 2 | after the merge, the landed tree reset to the tip's | MV1, MV3, MV4, MV9 | MV1, MV3, MV4, MV9 | KILLED |
| 079A-8 | 3 | merge-tree run without the attribute flags | MV4, X15 | MV4, X15 | KILLED |
| 079A-9 | 3 | the session form passes `run.json`'s `base_sha` as the merge base | MV3 | MV3 | KILLED |
| 079A-10 | 3 | the `moved:` line says `since` the target's id, not the cut | MV7, MV8 | MV7, MV8 | KILLED |
| 079A-11 | 3 | the patch-id comparison always reads `same` | MV11, X11 | MV11, X11 | KILLED |

Every new row is killed by a mutation written for it. No survivor and no wrong prediction; 079A-1's first placement was
a harness error, not a verdict. Three of three rounds.

## 079 · the merged-tree record says whether a merging accept was gated (`accept.sh`, `merged_tree.py`)

Run: `python3 skills/lead/scripts/test_accept.py` and `python3 skills/lead/scripts/test_merged_tree.py`, both per
round. Rows G4.1–G9.5 and M1.1–M3.10. Unproven at red, so owed first: G5.8, G7.1, M2.2, M3.10, and G8.6, which errored
at red and was never seen failing on its Then.

| # | round | mutation | predicted | observed | verdict |
|---|---|---|---|---|---|
| 079B-1 | 1 | `prepare` drops `--merge-base` | G8.7 | G8.7 | KILLED |
| 079B-2 | 1 | the gated check ignores the gates' verdicts | G5.6, G5.7, G8.4 | G5.6, G5.7, G8.4 | KILLED |
| 079B-3 | 1 | `--direct` prints `gated:` when the target is at the base | G8.6 | G8.6 | KILLED |
| 079B-4 | 1 | the session form prints `gated:` when the target did not move | G7.1 | G7.1 | KILLED |
| 079B-5 | 2 | a moved session accept lands the tip's own tree after the merge | G5.8, G4.1, G4.2, G6.4, M1.3, and the moved-target MV rows | the same with four MV rows, and G5.2 | KILLED |
| 079B-6 | 2 | `record` drops the entry size limit | M3.10 | M3.10 | KILLED |
| 079B-7 | 2 | `prepare` accepts a folder that exists | M2.2 | M2.2 | KILLED |
| 079B-8 | 2 | `prepare` skips the checkout of the merged tree | M1.2 | M1.2 | KILLED |
| 079B-9 | 3 | a gate with no log is accepted | M3.9's five log cases, G6.12, G6.13 | the same | KILLED |
| 079B-10 | 3 | the gated check ignores the target's id | G5.3 | G5.3 | KILLED |
| 079B-11 | 3 | the gated check ignores the tip | G5.4 | G5.4 | KILLED |
| 079B-12 | 3 | the record read with a plain `open`, following links and FIFOs | G6.1, G6.2, G6.3, G8.5 | the same; G6.2 as an error (the reader waited on the FIFO) | KILLED |

079B-5 also reddened G5.2, which was not predicted: with the tip's own tree landed, a record naming that tree reads
gated. A right kill. The rest were proven by the red run alone, failing on their Thens. A fourth round would have
mutated `gate_problem`'s reason clause, the eight-gate limit, the control-byte class and the session preflight's
writability check.

## 080 · a project's declared base (`robowright-resolve.py`, `owner_git.py`, `role_grants.py`, `accept.sh`)

Run: the resolver, owner-git, launcher and accept suites; round 1's accept run covered two classes. Rows B125–B133
(`test_robowright_resolve.py`'s `/// B` docstrings), PB-O (`skills/robowright/scripts/BEHAVIORS.md`), PB-L
(`tests/run-launch/BEHAVIORS.md`) and PB-A (here). Green at red, so each owed a kill: B125, B126, B130, PB-O2, O3, O4,
O6, O10, PB-L4, L5, L6, L8, PB-A17.

| # | round | mutation | predicted | observed | verdict |
|---|---|---|---|---|---|
| 080U-1 | 1 | the resolver's branch-exists check inverted | B125, B130 (+ B129, B132) | the same | KILLED |
| 080U-2 | 1 | `declared_base` never matches the repository's entry | PB-O4 (+ O1, O5, O12, A1–A5, A18, L1–L3, L7) | PB-O1, O4, O5, O7, O12, O13, A1–A4, L1–L3, L7; A5 and A18 stayed green, not explained in the record | KILLED |
| 080U-3 | 1 | the launcher's declared-base check refuses on success | PB-L4, L8 | neither | wrong prediction: 080U-2 meant no declaration was read; re-run alone |
| 080U-4 | 1 | a line with `--onto` and no declaration is not refused | PB-A17 (+ every earlier session accept, unchecked) | PB-A17 | KILLED |
| 080U-3 | 2 | as round 1 | PB-L4, L8 (+ L5) | PB-L4, L8, L5 | KILLED |
| 080U-5 | 2 | the resolver refuses `base: null` | B126 (+ every row with no `base`) | the same | KILLED |
| 080U-6 | 2 | no `base` reads as `main` | PB-O2, O3 (+ O4) | the same | KILLED |
| 080U-7 | 2 | the name limit 255 becomes 254 | PB-O10 | PB-O10 | KILLED |
| 080U-8 | 3 | a missing `robowright.json` refuses | PB-O6 | PB-O6 | KILLED |
| 080U-9 | 3 | the launcher refuses a project that declares no base | PB-L5 | PB-L5 | KILLED |
| 080U-10 | 3 | the launcher never checks the `worktrees` base | PB-L6 | PB-L6 | KILLED |

All thirteen are killed. 080U-3's round-1 miss was a cross-file interaction: with the entry never matched, the
launcher read no declaration and its check never ran. A held-out example found that a projects root reached through a
link refused every declaration under it; PB-O14 is the regression test, red on the unfixed join and green after.
Three of three rounds.
