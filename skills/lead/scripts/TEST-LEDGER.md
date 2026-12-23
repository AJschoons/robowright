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

## 082 · a stacked unit merges from the tip it was cut from (`accept.sh`)

Run: `python3 skills/lead/scripts/test_accept.py`, each kill scoped to the classes its predicted tests are in. Rows in
`BEHAVIORS.md`, SB1–SB14, with MV3, MV11 and PB-A39. One mutation at a time, a literal replacement checked against its
anchor, the scoped suite run, and the file restored from the commit; `git status` was clean after each.

The fixture change came first: `given_session` writes `base_sha`, the commit the branch was cut from; the whole file
stayed green with no test added. Red at the spec commit: SB1–SB6, SB9, SB11, SB12 and the rewritten MV3, each on its
assertion. Green at red, so each owed a kill: SB7, SB8, SB10, SB13, MV11 (its fixture changed), PB-A39 (unedited: its
project branch already holds `NEWS.md`, so its tree matches none of the session's).

| # | mutation | predicted | observed | verdict |
|---|---|---|---|---|
| 082-1 | the derivation finds nothing | SB1, SB2, SB3, SB4, SB7, SB9, SB11, SB12 | the same | KILLED |
| 082-2 | the oldest match wins | SB3 | SB3 | KILLED |
| 082-3 | a derived base is used whatever `base_sha` says | SB4 | SB4 | KILLED |
| 082-4 | no derived base and `base_sha` off the target merges as before | SB5, MV3, SB6 (40 zeros) | the same | KILLED |
| 082-5 | `base_sha` is not held to `COMMIT_FORM` | SB6 (the escape string, the seven characters) | the same | KILLED |
| 082-6 | the cross-check also runs on an unmoved target | SB8 | SB8 | KILLED |
| 082-7 | the session's merge gets no `--merge-base` | SB1, SB2, SB3 | the same | KILLED |
| 082-8 | the patch-id compares from the cut | SB1, SB2 | the same | KILLED |
| 082-9 | no `base: ` line, in either form | SB1, SB3, SB11 | the same | KILLED |
| 082-10 | a `base: ` line when no base was derived | SB10 | SB10 | KILLED |
| 082-11 | the direct form refuses every `--base` off the target | SB11, SB12 | the same | KILLED |
| 082-12 | the direct form takes any `--base` off the target | SB13, X8 | the same | KILLED |
| 082-13 | the tip is not a candidate | SB9 | SB9 | KILLED |
| 082-14 | the no-shared-commit check runs after the cross-check | MV13 | MV13 | KILLED |
| 082-15 | `patch-id` always prints `same` | MV11, PB-A39 | the same | KILLED |
| 082-16 | the direct form takes an off-target `--base` an older commit of its history matches | SB14 | SB14 | KILLED |

No wrong prediction. 082-3 does not redden SB9: the tip-is-the-base refusal is its own check, before the comparison
with `base_sha`. 082-5 reddens SB6 on its print assertion: nothing resolves `base_sha`, so without the shape check the
seven characters are refused by the comparison and the escape string by the ancestor check, each text printing the
value.

The review found the direct form's own-tree clause unpinned (no test failed under 082-16); SB14 was added, written
after the code, so it owed 082-16. Every kill was then run again on the fixed commit: each observed set as above, but
082-12 also reddens SB14, whose case it covers; its prediction was written before SB14 existed. Every new test is
killed.

## 083 · each accept records its landing in a local ref (`accept.sh`)

Run: `python3 skills/lead/scripts/test_accept.py`, each kill on the four landing-ref classes and the three stacked
ones. Rows in `BEHAVIORS.md`, RF1–RF17. One mutation at a time, a literal replacement checked against its anchor, each
in its own scratch copy of the commit, every prediction written before the first run.

Red at the spec commit: RF1–RF4, RF9–RF11 and RF13–RF17, each on its assertion. Green at red, since nothing read a
ref, so each owed a kill: RF5–RF8 and RF12.

| # | mutation | predicted | observed | verdict |
|---|---|---|---|---|
| 083-1 | the read finds no ref | RF4, RF9, RF10, RF11, RF17 | the same | KILLED |
| 083-2 | every ref is tried before any tree match | RF6 | RF6 | KILLED |
| 083-3 | a ref is used wherever it points | RF7 (a commit main lacks, a commit the tip has, a tree) | the same | KILLED |
| 083-4 | a symbolic ref is not ignored | RF7 (symbolic) | the same | KILLED |
| 083-5 | the `base: ` line takes the landing ref's wording whichever proof was used | RF5 (both forms), RF6 | the same | KILLED |
| 083-6 | no form check on the name, and a name matches a commit by prefix in either direction | RF8 | RF8, also with one direction alone, each | KILLED |
| 083-7 | the form check alone is dropped | none | none | declared guard, below |
| 083-8 | the session form writes no ref | RF1, RF2, RF13, RF16 | the same | KILLED |
| 083-9 | the direct form writes no ref | RF3, RF14, RF15 | the same | KILLED |
| 083-10 | a failed write ends the accept there | RF13, RF14 | the same | KILLED |
| 083-11 | the write only creates, never replaces | RF15, RF16 | the same | KILLED |
| 083-12 | the cross-check is skipped when a ref is the proof | RF10 | RF10 | KILLED |
| 083-13 | the direct form takes a ref on any commit of the branch | RF12 | RF12 | KILLED |
| 083-14 | no `landing ref: ` line | RF1, RF2, RF3, RF15 | the same | KILLED |
| 083-15 | the `landing ref: ` line names the target | RF1, RF2, RF3, RF15 | the same | KILLED |
| 083-16 | the already-landed check counts only a tree match | RF9 | RF9 | KILLED |
| 083-17 | the write follows a symbolic ref | RF16 | RF16 | KILLED |
| 083-18 | the tree match is tried before the ref at one commit | RF17 | RF17 | KILLED |
| 083-19 | git's warnings from the read are printed | RF7 (no id) | the same | KILLED |

Every new test is killed. 083-7 is a guard in the script, not a test: a commit id equals no malformed name, so no input
tells the two apart. It holds a name to its shape before use, against a later edit that compares or prints it loosely.
RF7's "no id" case was added after the red run, to pin that a broken ref's name is not printed; 083-19 is its kill.

## The land · `--land` puts a project branch on the base ref as one squash (`accept.sh`, `merged_tree.py`)

Run: the `Land…`, `…FormUsageTests`, `GatedGateListTests`, `GatedAsTodayTests` and `PreparedLandTests` classes. Rows in
`BEHAVIORS.md`, LD1–LD60. Each mutation is a literal replacement checked against its anchor, in its own scratch copy, and
every prediction was written before the first run.

Red at the spec commit: every row of LD1–LD56 but LD47, LD48, LD54 and LD55, each on its assertion. Those four pin what the
other forms and `gated` already did, so each owed a kill.

| # | mutation | predicted | observed | verdict |
|---|---|---|---|---|
| LD-M1 | the line's own checks (usage, tip, shape, gates, both names, slug) are dropped | LD8, LD12–LD16, LD18, LD19, LD24, LD36, LD42 | the same | KILLED |
| LD-M2 | the message file is read wherever it is, with `cat` | LD30, LD33, LD34, LD42 | the same | KILLED |
| LD-M3 | `--repo` is trusted, and the declaration and the script's own place go unchecked | LD11, LD21, LD22, LD37, LD42, LD43 | the same | KILLED |
| LD-M4 | the two branches are read by bare name, the tip is not compared, and an earlier land is not looked for | LD17, LD20, LD23, LD29, LD44, LD45 | the same | KILLED |
| LD-M5 | the target moves by `update-ref` whichever checkout holds it | LD2, LD38, LD45 | those and LD56 | KILLED; LD56 also reads the landed file in the checkout |
| LD-M6 | the message is taken as read | LD1, LD32, LD35, LD39, LD40, LD45 | the same | KILLED |
| LD-M7 | the commit takes the tip's own tree | LD3, LD6, LD10, LD28, LD40, LD45, LD56 | the same | KILLED |
| LD-M8 | no gate, and neither nothing-to-land check | LD4, LD5, LD6, LD25, LD26, LD41, LD44, LD46 | the same | KILLED |
| LD-M9 | the record lists the commits oldest first | LD27, LD28 | the same | KILLED |
| LD-M10 | `gated:` before `landed:`, a landing ref written, a failed record write ignored | LD2, LD31, LD39, LD40, LD41 | the same | KILLED |
| LD-M11 | the other forms take the land's options in silence | LD47, LD48 | the same | KILLED |
| LD-M12 | the listed gates need only be in the record | LD4, LD50, LD51 | the same | KILLED |
| LD-M13 | the gates must be in the record's order | LD7, LD49 | the same | KILLED |
| LD-M14 | a list out of shape reads as no list | LD52 | LD52 | KILLED |
| LD-M15 | seven gates at most | LD9, LD53 | the same | KILLED |
| LD-M16 | a record may not repeat a gate name | LD54, LD55 | the same | KILLED |

LD25 needs both nothing-to-land checks gone: with one left, the other gives the same refusal. The first is there for its
order, before an earlier land's record, which LD44 pins.

LD57 to LD60 pin defects a review found, so their baseline is the land before each fix, where each failed on its
assertion: the land went on and the main clone showed the project's files as deleted. LD57 and LD58 failed before the land asked
for a branch's exact name; LD59 and LD60 before it stopped at a second branch differing only by case, and at a symbolic ref. LD58 is
skipped on a disk that tells `Main` from `main`. The second case of LD57 (`--from`) and of LD59
(`--onto=Main`) failed at that baseline on `already-landed`, left by the case before it, so only their first cases were
seen failing for the defect itself.

## The land · `--land=branch` lands the whole branch, and both shapes say what is left to do (`accept.sh`)

Run: `LandBranchTests`, `LandBranchRefusalTests`, `LandBranchUnrecordedTests`, `LandSecondNameTests`, `LandSignTests`,
`LandTargetHolderTests`, `LandSourceHeldTests`, `LandBranchOutputTests`, `LandDeleteBlockTests`, `LandCommitsCapTests` and
`LandDisplayTests`. Rows in `BEHAVIORS.md`, LD61–LD97. Each mutation is one or more literal replacements checked against
their anchors, in its own scratch copy, and every prediction was written before the run.

Red at the spec commit: every row but LD71, LD75, LD76, LD80 and LD97, each on its assertion. Those five pin what the land
already did, so each owed a kill.

| # | mutation | predicted | observed | verdict |
|---|---|---|---|---|
| LD-M17 | the whole branch makes a commit on an unmoved target too | LD61–LD64, LD68, LD72, LD73, LD79, LD81, LD84–LD86, LD89, LD91, LD92, LD94, LD96 | the same | KILLED |
| LD-M18 | the whole branch never makes one | LD65–LD67, LD77, LD82, LD87, LD95 | the same | KILLED |
| LD-M19 | the merge commit's first parent is the tip | LD65, LD66, LD77, LD82 | the same | KILLED |
| LD-M20 | no gate where no commit is made | LD68, LD78 | the same | KILLED |
| LD-M21 | `-S` is dropped, and a target no checkout holds moves from whatever id it has | LD76, LD77, LD83 | the same | KILLED |
| LD-M22 | nothing is said of an unused message, an unused `-S` or a moved target | LD63, LD64, LD87 | the same | KILLED |
| LD-M23 | the main clone is not listed as holding the project branch | LD91 | LD91 | KILLED |
| LD-M24 | the `held:` line is printed raw, and the delete line unquoted | LD92, LD96 | the same | KILLED |
| LD-M25 | no line about `base` | LD88–LD91 | the same | KILLED |
| LD-M26 | the record's limit is 899 | LD93, LD94 | the same | KILLED |
| LD-M27 | the limit is not mentioned, and names that differ only by letter case are taken | LD74, LD93 | the same | KILLED |
| LD-M28 | a symbolic `--from` is taken, and the record's folder is not checked | LD71, LD75 | the same | KILLED |
| LD-M29 | a dirty linked holder is taken, and so is a merge that changes nothing | LD70, LD80 | the same | KILLED |
| LD-M30 | an earlier land is not looked for, and a failed record write is ignored | LD72, LD73 | the same | KILLED |
| LD-M31 | no checkout is taken as the target's holder | LD61, LD79, LD80, LD84 | the same | KILLED |
| LD-M32 | the message and the refusals are printed raw, and a declared base goes unchecked | LD95, LD97 | the same | KILLED |

LD69 has no mutation of its own: it was seen failing on its assertion at the spec commit, and it guards against a merge
commit made from a conflicted tree. LD97 needs both halves of its mutation: a declared base is held to the branch-name
check before it is printed, and a refusal is stripped as well.

LD98 to LD101 pin defects a review found, so their baseline is the land before the fix, where each failed on its
assertion: with a rebase of `main` stopped in a checkout the land went on, and an `--onto` ending in a line feed was
refused `same-branch`. LD98, LD100 and LD101 are in `LandRebaseTests`, which the run above leaves out.

LD102 to LD104 pin a defect the whole-change review found, and were written before the fix: each failed on its
assertion, the land exiting 0 with the target not at the landed commit. They are in `LandTargetUnmovedTests`, which the
run above leaves out too. A check that only asks whether the target has the landed
commit would let LD103's land through.

## 084 · an accept says it landed only once the target is at the squash (`accept.sh`)

Run: `python3 skills/lead/scripts/test_accept.py SessionTargetUnmovedTests ProjectBranchTargetUnmovedTests
DirectTargetUnmovedTests LandTargetUnmovedTests`. Rows in `BEHAVIORS.md`, TA1–TA8; LD102–LD104 are the land's, which shares
the check. Each mutation is one or more literal replacements checked against their anchors, in its own scratch copy of the
commit, and every prediction was written before the first run.

Red at the spec commit: all eight, each on its assertion. TA1–TA5 found `run.json.accepted` written, TA6 and TA7 found
`ACCEPTED.json`, and TA8's first accept exited 0.

| # | mutation | predicted | observed | verdict |
|---|---|---|---|---|
| 084-1 | the session form does not check the target | TA1–TA5, TA8 | the same | KILLED |
| 084-2 | the direct form does not check the target | TA6, TA7 | the same | KILLED |
| 084-3 | the check passes when the target only contains the squash | TA2, TA4, TA7, LD103 | the same | KILLED |
| 084-4 | in both forms the check runs after the landing ref is written | TA1–TA7 | the same | KILLED |
| 084-5 | in the session form the check runs after `run.json.accepted` is written | TA1–TA5, TA8 | the same | KILLED |
| 084-6 | the stop's line for an accept names the land's `--from` | TA1–TA7 | the same | KILLED |
| 084-7 | the stop's line names the main clone where a linked worktree holds the target | TA5, LD104 | the same | KILLED |
| 084-8 | the land does not check the target | LD102–LD104 | the same | KILLED |
| 084-9 | the stop's line for an accept leaves out the id the target goes back to | TA1–TA7 | the same | KILLED |
