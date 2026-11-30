# run-roster.py — behaviour table

    python3 skills/lead/scripts/test_run_roster.py

Earlier units' rows are in the test classes' docstrings (`R7 ·`, `D4 ·`); this table starts at U56.

## 056 · a session folder nothing launched reads `briefed`

From U56 (briefed-tone), a direct build. A session the Planner briefed and nothing launched stores
`phase = preflight`, as a running preflight does. The state tool's `never_launched()` tells them apart: the
`briefed` state, no live session, no `session_id`, no `transcripts`, no `started_at`, nothing in `events.jsonl`.
Rows sourced `Assumed (Q1)` read the brief's `session` as `session_id` and `transcripts` (the launcher's pin) and its
`launched_at` as `started_at` (stamped by `preflight-pass`): neither key the brief names exists in any writer.

Fixture: `robowright-fixture-working` with `phase = preflight`, `session_id` and `started_at` empty, no
`events.jsonl`, units `U1` and `U2` todo.

| # | Area | Given | When | Then | Source | Test |
|---|---|---|---|---|---|---|
| 056-R1 | never launched | the fixture, no live session | `describe()` | verdict `briefed` | brief B2: "A never-launched session gets its own verdict, `briefed`" | `test_describe__a_session_nothing_launched_reads_briefed_not_orphaned` |
| 056-R2 | preflight running | the fixture, a busy live session matched by worktree | `describe()` | verdict `running` | brief B1: "A briefed session with a live session (preflight running) … is not unlaunched" | `test_describe__a_briefed_session_with_a_busy_live_session_reads_running` |
| 056-R3 | died in preflight, pinned | the fixture, `session_id` set, no live session | `describe()` | verdict `orphaned` | brief B2: "A launch that died in preflight stays `orphaned`"; Assumed (Q1) | `test_describe__a_briefed_session_the_launcher_pinned_reads_orphaned__when_no_session_is_live` |
| 056-R4 | a hand-edited start time | the fixture, `started_at` set, no live session | `describe()` | verdict `orphaned` | brief B1: "with `launched_at` set and no live session"; Assumed (Q1) | `test_describe__a_briefed_session_with_a_start_time_reads_orphaned__when_no_session_is_live` |
| 056-R6 | a registry `cwd` not a string | the fixture; a busy live record with `cwd` the number `1` | `describe()` | verdict `briefed`, no exception | gate review F3: `realpath(1)` raised `TypeError`, which the dashboard's page build does not catch; session-inputs rule (hold every value to its shape) | `test_describe__a_registry_row_whose_cwd_is_not_a_string_matches_nothing` |
| 056-R7 | a registry `cwd` with a NUL | the fixture; a busy live record with `cwd` the worktree plus a NUL | `describe()` | verdict `briefed`, no exception | gate review F3: `realpath` raised `ValueError`, every dashboard card an error row | `test_describe__a_registry_row_whose_cwd_holds_a_nul_matches_nothing` |
| 056-R5 | not unfinished work | the fixture, alone under the root; a first `--since` tick, then a second | the second tick | `no change since last tick: 1 session(s), 0 unfinished` | brief B2: "It is not counted as unfinished work" (the `--since` unfinished count) | `test_roster__since_counts_no_unfinished_work__when_the_only_session_was_never_launched` |

## 056 · `never_launched()` in `session-state.py`

Tested in `skills/robowright/scripts/test_session_state.py`, `NeverLaunchedTests`, on the module loaded by path.
Fixture: the suite's `given_session()` (`phase = preflight`, no `session_id`, no `started_at`, no `events.jsonl`).

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| 056-S1 | the fixture | `never_launched(…, is_live=False)` | `True` | brief B1: "`briefed` state, no `session`, no `launched_at`, and 0 events" | `test_never_launched__true_for_a_briefed_session_nothing_touched` |
| 056-S2 | the fixture | `is_live=True` | `False` | brief B1: "with a live session (preflight running) … is **not** unlaunched" | `test_never_launched__false_while_a_live_session_runs_preflight` |
| 056-S3 | `session_id` a UUID | `is_live=False` | `False` | brief B1: "no `session`"; Assumed (Q1) | `test_never_launched__false_once_the_launcher_pinned_a_session` |
| 056-S4 | `transcripts` one path | `is_live=False` | `False` | as S3 | `test_never_launched__false_once_the_launcher_pinned_a_transcript` |
| 056-S5 | `started_at` set | `is_live=False` | `False` | brief B1: "no `launched_at`"; Assumed (Q1) | `test_never_launched__false_once_a_start_time_is_stamped` |
| 056-S6 | one line in `events.jsonl` | `is_live=False` | `False` | brief B1: "0 events" | `test_never_launched__false_once_any_event_is_logged` |
| 056-S7 | `phase = intake`, nothing else set | `is_live=False` | `False` | brief B1: "`briefed` state" | `test_never_launched__false_past_the_briefed_state` |

Q1 (above) changes a Then of R3, R4, S3, S4 and S5 if the Owner meant a field a writer should start storing; B4
rules that out.

Red before the code: R1 (`'orphaned' != 'briefed'`), R5 (`'… 0 unfinished' not found in 'no change since last tick:
1 session(s), 1 unfinished'`), S1 (`False is not True`, the skeleton's constant). R2–R4 and S2–S7 were green at red;
their kills are in `tests/dash/TEST-LEDGER.md` → 056.
R6 and R7, added after the gate review, were red on the defect itself: `TypeError` and `ValueError` out of
`realpath`, the exceptions their Then rules out.

Changed after red: two tests in `skills/robowright/scripts/test_session_state.py`,
`test_roster__a_session_with_no_worktree_matches_no_live_session` and
`test_roster__one_undescribable_session_does_not_blind_the_rest`, built a bare `{"phase": "preflight"}` fixture, a
brief nothing launched, and asserted `orphaned` beside what each tests (no worktree matches no live session; one bad
file costs one row). B2 makes that fixture `briefed`, so their Then now reads `briefed`; neither row's subject changed.

## 052a · `park` from `briefed`

From U52a (final-fixes-a), a direct build. The Owner decided (2026-10-18) that `park` also leaves `briefed`, with
the guards it already has: `--by owner` and a non-empty `--reason`. The `parked` record keeps its shape; its `from`
reads `briefed`. Tested in `skills/robowright/scripts/test_session_state.py`: S rows in `ParkTests`, R1 in
`IntegrationTests`. Fixture: the suite's `given_session()` (`phase = preflight`, nothing launched).

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| 052a-S1 | the fixture | `park --by owner --reason <why>` | exit 0; `phase = parked`, `parked.from == "briefed"`, `parked.reason` the reason | REPLAN U52a → A: "`from` becomes `"briefed"` for this case" | `test_park__from_briefed_records_briefed_as_origin` |
| 052a-S2 | the fixture | `park --by owner`, no `--reason` | refused by the reason guard, `run.json` untouched | REPLAN U52a → A: "The guards `park-is-owner` and `park-reason-given` … apply unchanged" | `test_park__from_briefed_refused_without_a_reason` |
| 052a-S3 | the fixture | `park --by lead --reason <why>` | refused `park-is-owner`, `run.json` untouched | as S2 | `test_park__from_briefed_refused_for_anyone_but_the_owner` |
| 052a-S4 | `intake`, `implementing`, `end-of-stack`, `awaiting-rotation` in turn | `park --by owner --reason <why>` | refused `from-state`, `run.json` untouched | `state-machine.json` `park.from` = `briefed`, `done`, `stopped`; replaces U2's R2 set | `test_park__refused_from_every_state_but_briefed_done_and_stopped` |
| 052a-R1 | the fixture, parked by the state tool from `briefed` | the roster, `--json` | the row's verdict is `parked` | REPLAN U52a → A: "the roster prints a parked session on its `parked:` line unchanged" | `test_roster__a_session_parked_from_briefed_reads_parked` |

## 065 · a session with no ticket is labelled by its directory name

From U65 (parked-fixes), a direct build. Where `launch.json` names a ticket shape, a session may now carry no ticket;
its unit id is then its directory's name, as the launcher reads it. The roster's plan label matches the Task Breakdown
row on that unit id, not on the raw `ticket`, so a ticket-less session is labelled like any other. The row's `ticket`
field stays the raw value.

Fixture: a bare-slug session dir `export-csv`, `ticket` null, `project` `sample`, 3 of 5 brief units done, a busy live
session; project `sample` planning `| U9 | \`export-csv\` | Exports notes as CSV. | … |`.

| # | Area | Given | When | Then | Source | Test |
|---|---|---|---|---|---|---|
| 065-N1 | no ticket, bare slug | the fixture | `render()` | the units cell reads `U9 (export-csv) · 3/5` | the U65 note: a ticket-less session shows in each reader as its unit id, the directory name; the launcher's fallback | `test_render__labels_a_session_with_no_ticket_by_its_directory_name` |

Red before the code: N1 (`'3/5' != 'U9 (export-csv) · 3/5'`). A dir in the `<project>-NNN-<rest>` form would match
through the name rules already, so the row uses a bare slug.

## 061 · the sessions of an archived project leave the roster

A direct build. A session filed under an archived project (`is_archived` on `<projects root>/<project>/robowright.json`,
read once per project per run through `owner_git.read_unlinked`) whose `phase` is `done` or `parked` is skipped before
`describe()` runs, unless `--all` or `--only` names it. A live session of an archived project is described as
before, with `archived project` among its flags. The project a session is filed under is a non-empty
`run.json.project`, else the directory name's group (`filed_project`, which `plan_label` and the loop both use).

Fixture: project `sample` under a scratch projects root (`$ROBOWRIGHT_PROJECTS_ROOT`) with a `PROJECT.md` and
`robowright.json` `{"archived": true}`; sessions under a scratch sessions root, each last written an hour ago, inside
the 48 h window; no live session, a scratch `$HOME`.

| # | Area | Given | When | Then | Source | Test |
|---|---|---|---|---|---|---|
| 061-B1 | done | `sample-001-first` done | the roster | its name is nowhere in the output | briefing B1: "whose `phase` is `done` or `parked` is skipped" | `test_roster__leaves_out_a_done_session__when_its_project_is_archived` |
| 061-B2 | parked | `sample-001-first` parked | the roster | its name is nowhere in the output, no `parked:` line either | as B1 | `test_roster__leaves_out_a_parked_session__when_its_project_is_archived` |
| 061-B3 | `--all` | as B1 | the roster `--all` | a table row names it | briefing B1: "unless `--all` … names it" | `test_roster__lists_a_done_session_of_an_archived_project__with_all` |
| 061-B4 | `--only` | as B1 | the roster `--only sample-001-first` | a table row names it | briefing B1: "unless … `--only` names it" | `test_roster__lists_a_done_session_of_an_archived_project__when_only_names_it` |
| 061-B5 | live | `sample-001-first` implementing | the roster `--json` | its row's flags hold `archived project` | briefing B1: "A live session of an archived project is described as today, with `archived project` appended to its `flags`" | `test_roster__flags_a_live_session__when_its_project_is_archived` |
| 061-B6 | not the JSON `true` | as B1; `archived` the string `"true"` | the roster | a table row names it | briefing A1: "the JSON value `true` and nothing else" | `test_roster__lists_a_done_session__when_archived_is_not_json_true` |
| 061-B7 | refused read | as B1; `robowright.json` a symlink to a file outside holding `{"archived": true}` | the roster | a table row names it | briefing B2: "a refused or malformed read is "not archived"" | `test_roster__lists_a_done_session__when_robowright_json_is_a_link` |
| 061-B8 | filed by `run.json.project` | `notes-001-first` done, `project` `sample` | the roster | its name is nowhere in the output | briefing B1: "`run.json.project`, else `GROUP_REGEX` on the directory name" | `test_roster__leaves_out_a_done_session__when_run_json_files_it_under_an_archived_project` |
| 061-B9 | skipped before `describe()` | as B1; a FIFO at its `LEDGER.md` and `events.jsonl` | the roster, under a 20 s timeout | exit 0 within the timeout; its name nowhere in the output | briefing B1: "after `run.json` is read and before `describe()`" | `test_roster__reads_nothing_past_run_json__for_a_done_session_of_an_archived_project` |
| 061-B10 | `--since` | as B1, `sample` not yet archived; a `--since` tick; then `sample` archived | two more ticks | the first prints `sample-001-first: no longer on the roster …` once; the second does not | briefing B1: "a session that disappears prints its existing "no longer on the roster" line once" | `test_roster__since_reports_a_session_gone_once__when_its_project_is_archived` |

Red before the code: B1, B2, B5, B8, B9 and B10, each on its Then (B9 waited on the FIFO until the timeout; B10 printed
`no change since last tick`). B3, B4, B6 and B7 were green at red: an unarchived session already shows.
Kills, one mutation each: the skip removed (B1, B2, B8, B9, B10); `--all` not honoured (B3);
`--only` not honoured (B4); no `archived project` flag (B5); any truthy `archived` (B6); robowright.json read with
`open()`, links followed (B7); filed by the directory name only (B8); `parked` not settled (B2).

## accept.sh · the teardown line deletes every unit branch

    python3 skills/lead/scripts/test_accept.py TeardownTests

A stacked session's units each have a branch: `robowright/<slug>` for U1 and `robowright/<slug>-u<N>` for unit N
(the project hook's Naming), and the worktree ends on the top unit's. The teardown line named only the worktree's
branch, so `robowright-site-018-reel-review-feedback` and `robowright-site-015-reel-cuts` kept their U1 branches
after the Owner ran it. `<slug>` is the session folder's name, and the branches are read from the main clone, not
from `run.json`, which a session writes.

Fixture: the suite's session, its worktree on `robowright/sample-001-notes`. For a stack,
`robowright/sample-001-notes-u2` cut from that tip with one more commit, checked out in the worktree, and `run.json`
listing U1 and U2 with their branches.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| TD1 | a 2-unit stack | accept | `branch -D` names `robowright/<slug>` and `robowright/<slug>-u2` | Owner, 2026-10-24: "delete every branch the session's units used" (U18, U15) | `test_accept__the_teardown_deletes_every_unit_branch_of_a_stack` |
| TD2 | one unit | accept | `branch -D` names `robowright/<slug>` alone | the line before this change | `test_accept__a_single_unit_teardown_deletes_its_one_branch` |
| TD3 | the stack, then a commit on `robowright/<slug>` that the tip lacks | accept | `branch -D` names `-u2` alone; a `kept:` line names `robowright/<slug>` | Assumed: `-D` on a branch holding commits main lacks loses them, and the Owner runs the line as printed | `test_accept__a_unit_branch_holding_commits_the_tip_lacks_is_kept_and_named` |
| TD4 | the stack, and `robowright/<slug>-u2x` and `robowright/<slug>-review` at its tip | accept | neither is in `branch -D` | `rw_git.py` `is_own`: a session owns only `robowright/<slug>` and `-u<N>` | `test_accept__a_branch_that_only_shares_the_sessions_prefix_is_not_deleted` |
| TD5 | the worktree on `notes-by-hand`, `robowright/<slug>` behind it | accept | `branch -D` names `notes-by-hand` alone | the line before this change: the worktree's own branch, never one the session does not claim | `test_accept__a_worktree_off_the_sessions_branches_deletes_only_its_own` |
| TD6 | one unit; its branch gains a commit after the tip check, before the teardown is composed | accept | exit 0; the line removes the worktree and deletes no branch; a `kept:` line names `robowright/<slug>` | end-of-stack review F1: under bash 3.2 the empty `branch -D` list exited 1 after main had moved; TD3's rule for a branch holding a commit the tip lacks | `test_accept__a_branch_that_moves_past_the_tip_during_the_accept_is_kept_and_the_line_still_prints` |
| TD7 | one unit; `run.json` also lists a unit on `robowright/sample-002-other`, a branch at the tip | accept | `branch -D` names `robowright/<slug>` alone | end-of-stack review F3; `run.json` is session-written (repo `CLAUDE.md`, Trust model) | `test_accept__a_branch_run_json_names_outside_the_sessions_own_is_not_deleted` |

Red before the code: TD1 on its Then (`['robowright/sample-001-notes-u2'] != ['robowright/sample-001-notes',
'robowright/sample-001-notes-u2']`, the U18 line), TD3 (no `kept:` line), and TD4, though only for TD1's reason. TD2
and TD5 were green at red: the line already named a single unit's branch and the worktree's own.
Kills, predicted before each run, all matched, run 2026-10-24: `robowright/<slug>` itself not taken (TD1, TD3, TD4);
the first branch dropped from the printed line (TD1–TD5); no ancestor check (TD3); any branch under the prefix taken,
with and without the `for-each-ref` pattern widened to `<slug>-*` (TD4); no fallback to the worktree's branch (TD5).
A first try at the first kill, `[[ false || … ]]`, killed only TD4: inside `[[ ]]`, `false` is a non-empty string.

TD6 and TD7 came from the end-of-stack review (2026-10-25). TD6 was red on the defect: `teardown_branches[@]: unbound
variable`, exit 1. TD7 was green at red. Every mutation was re-run with both added, all predictions matched: the ones
above now also redden TD6 (`robowright/<slug>` not taken, no ancestor check) and TD7 (first branch dropped); the
`branch -D` list printed unguarded again (TD6); `run.json` `units[].branch` outside the prefix added to the line (TD7).

## A waiting rotation's released locks: the `locks-released` flag

A session awaiting rotation keeps its locks until the rotated session starts. The Lead or the Owner may free them
while the rotation waits with the state tool's `release-locks` event, which records the release in
`run.json.rotate.released = {by, reason, at, locks}`. The roster's verdict for that session stays `rotating`, and the
row carries one more flag, `locks-released`, beside the verdict where `over-wall` sits. The flag is a constant: the
roster prints neither the release's reason nor a lock name.

Fixture: `robowright-fixture-working`, unfinished (U1 done, U2 todo), its rotation requested 2 h ago and not resumed,
next unit U2. A release is `{by: owner, reason, at: 1 h ago, locks: [fixture-build]}`. The tick rows run the roster as a
subprocess with a scratch `$HOME` and an empty registry, the session written by the wall clock.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| LR1 | the fixture with a release | `describe()` | verdict exactly `rotating`; `flags` holds `locks-released` | A rotating row whose `rotate.released` is an object gains the flag; the verdict word does not change, because Workers match it exactly | `test_describe__a_rotating_row_whose_locks_were_released_reads_rotating_and_carries_locks_released` |
| LR2 | the fixture with a release | `render()` | the verdict cell reads `rotating · …` with `locks-released` among its flags | The flag shows beside the verdict in the text table, as every other flag does | `test_render__shows_locks_released_beside_the_rotating_verdict` |
| LR3 | the fixture with a release | `render()` | the output holds neither the reason nor `fixture-build` | The flag is a constant; the roster prints neither the reason nor a lock name | `test_render__prints_neither_the_release_reason_nor_a_lock_name` |
| LR4 | the fixture, no `released` key | `describe()` | `rotating`, no `locks-released` | Only a recorded release earns the flag | `test_describe__a_rotating_row_with_no_release_carries_no_locks_released_flag` |
| LR5 | the fixture resumed 1 h ago, still carrying a release; a busy live session | `describe()` | `running`, no `locks-released` | The flag is set only on a `rotating` row; the record outlives `rotation-resumed`, the flag does not | `test_describe__a_resumed_rotation_that_still_carries_a_release_has_no_locks_released_flag` |
| LR6 | the fixture, `released` the string `freed by hand` | `describe()` | `rotating`, no flag, no exception | Only an object counts as a release | `test_describe__a_release_that_is_a_string_earns_no_flag_and_no_error` |
| LR7 | the fixture, `released` the list `[fixture-build]` | `describe()` | `rotating`, no flag, no exception | Only an object counts as a release | `test_describe__a_release_that_is_a_list_earns_no_flag_and_no_error` |
| LR8 | the fixture, `released` `true` | `describe()` | `rotating`, no flag, no exception | Only an object counts as a release | `test_describe__a_release_that_is_true_earns_no_flag_and_no_error` |
| LR9 | a `--since` tick on the fixture with no release; then `rotate.released` added and nothing else changed | the next `--since` tick | the fixture's table row is printed | The `--since` fingerprint includes the flag, so a release applied between ticks shows on the next one | `test_roster__since_prints_a_rotating_row_that_gained_a_release` |

LR1, LR2 and LR9 are red before the flag exists. LR3–LR8 hold before it too (the roster sets no such flag and prints
nothing from `rotate`); each owes its kill first.
