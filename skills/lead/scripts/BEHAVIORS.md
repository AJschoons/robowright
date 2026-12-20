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
| 065-N1 | no ticket, bare slug | the fixture | `render()` | the units cell reads `export-csv (U9) · 3/5` (rewritten in 070: contract 11 changed to name first, id in parentheses; this row read `U9 (export-csv) · 3/5` before) | the U65 note: a ticket-less session shows in each reader as its unit id, the directory name; the launcher's fallback; 070 D1, D4 for the order | `test_render__labels_a_session_with_no_ticket_by_its_directory_name` |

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

## 070 · a unit is named by its plain name, then its id (2026-11-29)

From U1 of the plain-names brief. Contract 11 changed: a unit is named to the Owner as `<unit name> (<unit id>)`,
`Save notes as you type (U12)`, where the name is the new `Name` cell of the Task Breakdown row, between `Unit` and
`Summary`. With no `Name` column or a blank cell, the roster falls back to the name it derived before, in the new order:
the slug tail, `note-autosave (U12)`; for a tracker-key `Unit` cell the first three words of `Summary`; with neither,
the bare id. The name gets 40 characters and the id is never cut. The name is cleaned before it prints (the
`CONTROL_BYTES` set dropped, each whitespace run one space, the ends trimmed). The slug tail stays the key that maps
a session to its row (D17).

The four tests that pinned the old form (039-N1, 039-N3, 065-N1, 039-N4) were rewritten to the new form in the spec
commit because contract 11 changed. Their old Thens are kept as history in the rows below and in 065's table above.
The template's ten-cell header is pinned in `tests/dash/test_dash.py` → `ProjectTemplate` (070-T1, 070-T2).

Fixture: project `sample` under a scratch projects root; 3 of 5 brief units done; a busy live session. "Named plan"
means a header `| # | Unit | Name | Summary | Description | Size | Status |`, and "plain plan" the same without `Name`.
The session is `sample-012-note-autosave` (ticket the same) unless the row says otherwise, and `sample-007-totals`
with ticket `ENG-7` for a tracker-key row.

| # | Area | Given | When | Then | Expected value from | Test |
|---|---|---|---|---|---|---|
| 070-R1 | named | named plan; `U11 \| sample-011-sort-notes \| Sort notes by date`, `U12 \| sample-012-note-autosave \| Save notes as you type`; session `sample-012-note-autosave` | `render()` | units cell `Save notes as you type (U12) · 3/5` | brief U1 R1; D1: "A unit label is `<unit name> (<unit id>)`"; contract 11: "Name a unit to the Owner by its name, then its id" | `test_render__names_the_unit_by_its_name_cell_then_its_id__when_the_row_has_a_name` |
| 070-D17 | mapping key | named plan; `U12 \| …-note-autosave \| Save notes as you type`, which only the slug tail maps | `render()` | units cell `Save notes as you type (U12) · 3/5` | D17: "The slug tail stays the key that maps a session to its plan row … The `Name` cell goes in a new key and a new tuple field"; brief check 1: "a session whose slug tail matches a row that has a `Name` still gets that row's label". The `…-<tail>` Unit form is the existing short-name rule (pre-change behavior at 66cd305, `robowright-dash.py` `unit_name` doc) | `test_render__keeps_the_rows_name__when_the_session_maps_by_its_slug_tail` |
| 070-R2 | slug-tail fallback | plain plan (no `Name` column); `U11`, `U12 \| sample-012-note-autosave` | `render()` | units cell `note-autosave (U12) · 3/5` | brief U1 R2; D4: "The roster: the slug tail, `note-autosave (U12)`". Replaces 039-N1 (`U12 (note-autosave) · 3/5`): contract 11 changed | `test_render__names_the_sessions_plan_unit_then_the_briefs_progress` (039-N1, rewritten) |
| 070-R3a | slug-tail fallback | named plan; U12's Name cell empty | `render()` | units cell `note-autosave (U12) · 3/5` | brief U1 R3; D4: "or an empty `Name` cell, each reader falls back" | `test_render__falls_back_to_the_slug_tail__when_the_name_cell_is_empty` |
| 070-R3b | slug-tail fallback | named plan; U12's Name cell only spaces | `render()` | units cell `note-autosave (U12) · 3/5` | brief U1 R3: "this row's cell empty or only spaces" | `test_render__falls_back_to_the_slug_tail__when_the_name_cell_holds_only_spaces` |
| 070-R4 | Summary fallback | plain plan; `U7 \| ENG-7 \| Totals the sample's spend per unit.`; ticket `ENG-7` | `render()` | units cell `Totals the sample's (U7) · 3/5` | brief U1 R4; D4: "for a tracker-key `Unit` cell the first three words of `Summary`"; contract 11 same. Replaces 039-N3 (`U7 (Totals the sample's) · 3/5`): contract 11 changed | `test_render__names_a_tracker_key_unit_by_words_from_its_summary` (039-N3, rewritten) |
| 070-R4b | Summary fallback | named plan; `U7 \| ENG-7 \| (empty) \| Totals the sample's spend per unit.` | `render()` | units cell `Totals the sample's (U7) · 3/5` | D4: "With no `Name` column, or an empty `Name` cell … for a tracker-key `Unit` cell the first three words of `Summary`" (collision of R3 and R4) | `test_render__names_a_tracker_key_unit_by_words_from_its_summary__when_its_name_cell_is_empty` |
| 070-R5 | named | named plan; `U7 \| ENG-7 \| Total spend per unit \| Totals the sample's spend per unit.` | `render()` | units cell `Total spend per unit (U7) · 3/5` | brief U1 R5; D4: the Summary words are a fallback only "With no `Name` column, or an empty `Name` cell" | `test_render__names_a_tracker_key_unit_by_its_name_cell__not_its_summary` |
| 070-R6 | slug-tail fallback | plain plan; `U9 \| export-csv`; bare-slug dir `export-csv`, no ticket, project `sample` | `render()` | units cell `export-csv (U9) · 3/5` | brief U1 R6. Replaces 065-N1 (`U9 (export-csv) · 3/5`): contract 11 changed | `test_render__labels_a_session_with_no_ticket_by_its_directory_name` (065-N1, rewritten) |
| 070-R7 | unmapped | named plan whose only row is `U11 \| sample-011-sort-notes \| Sort notes by date`; session `sample-012-note-autosave` | `render()` | units cell `3/5` | brief U1 R7: "no plan row maps the session → `3/5`". 039-N2 (no project folder at all) stays as written | `test_render__prints_only_the_progress__when_no_row_of_a_named_plan_maps_the_session` |
| 070-R8a | width | named plan; Name `Save notes as you type and sync them all` (40 characters) | `render()` | units cell `Save notes as you type and sync them all (U12) · 3/5` | brief U1 R8: "A Name of exactly 40 prints uncut"; D8: "a name of 40 prints whole" | `test_render__prints_a_name_of_forty_characters_whole` |
| 070-R8b | width | named plan; Name `Save notes as you type and sync them soon` (41 characters) | `render()` | units cell `Save notes as you type and sync them so… (U12) · 3/5` | brief U1 R8: "its first 39, `…`, then ` (U12)` whole"; D8 | `test_render__cuts_a_name_of_forty_one_characters_to_thirty_nine_and_an_ellipsis__keeping_the_id_whole` |
| 070-R8c | width, cleaning | named plan; Name `Save notes` BEL ` as you type and sync them all` (41 with the BEL, 40 without) | `render()` | units cell `Save notes as you type and sync them all (U12) · 3/5` | D15: "A name is cleaned … before it prints"; D8: "a name of 40 prints whole". **Assumed (Q1)**: cleaned first, then measured | `test_render__measures_the_name_after_dropping_its_control_bytes` |
| 070-R8d | width | plain plan; session and row `sample-012-save-notes-as-you-type-and-sync-them-soon` (slug tail 41 characters) | `render()` | units cell `save-notes-as-you-type-and-sync-them-so… (U12) · 3/5` | contract 11: "A label cut for width loses characters from the name, never the id"; D8. **Assumed (Q2)**: a fallback standing in the name gets the same 40 | `test_render__cuts_a_long_slug_tail_fallback_before_its_id__keeping_the_id_whole` |
| 070-R9a | cleaning | named plan; Name `Save` ESC `[2J notes as` BEL ` you type` | `render()` | units cell `Save[2J notes as you type (U12) · 3/5` | brief U1 R9: "those bytes dropped"; D15: "the bytes of the roster's `CONTROL_BYTES` set dropped" (ESC and BEL are in it; `[2J` is printable and stays) | `test_render__drops_control_bytes_from_the_name` |
| 070-R9b | cleaning | named plan; Name BEL ESC DEL only | `render()` | units cell `note-autosave (U12) · 3/5` | brief U1 R9: "a Name that is empty after the drop falls back as R3" | `test_render__falls_back_to_the_slug_tail__when_the_name_is_only_control_bytes` |
| 070-R9c | cleaning | plain plan; `U7 \| ENG-7 \| Totals` ESC `[2J the` BEL ` sample's spend.` | `render()` | units cell `Totals[2J the sample's (U7) · 3/5` | D15 for the bytes, D4 for the fallback, D1 for the order. Replaces 039-N4 (`U7 (Totals[2J the sample's) · 3/5`): contract 11 changed | `test_render__prints_no_control_byte_from_the_plan__in_the_unit_label` (039-N4, rewritten) |
| 070-R10a | cell count | named plan; old row `U12 \| sample-012-note-autosave \| Saves the note as you type. \| …`, one cell short | `render()` | units cell `note-autosave (U12) · 3/5` | brief U1 R10: "only the row's `#` and `Unit` cells are read: the slug tail as R2 … Never the `Name` or `Summary` position's text" | `test_render__reads_only_the_id_and_unit_cells__when_a_row_lacks_the_name_cell` |
| 070-R10b | cell count | named plan; row `U12 \| sample-012-note-autosave \| Save notes as you type \| … \| extra`, one cell over | `render()` | units cell `note-autosave (U12) · 3/5` | brief U1 R10: "a row whose cell count differs from the header's" (differs either way) | `test_render__reads_only_the_id_and_unit_cells__when_a_row_has_a_cell_too_many` |
| 070-R10c / R11b | cell count, bare id | named plan; old row `U7 \| ENG-7 \| Totals the sample's spend per unit. \| …`, one cell short; ticket `ENG-7` | `render()` | units cell `U7 · 3/5` | brief U1 R10: "for a tracker-key row R11"; R11: "a tracker-key row under R10 → the bare id, `U7 · 3/5`" | `test_render__prints_the_bare_id__when_a_tracker_key_row_lacks_the_name_cell` |
| 070-R11a | bare id | named plan; `U7 \| ENG-7 \| (empty) \| (empty) \| …` | `render()` | units cell `U7 · 3/5` | brief U1 R11: "a tracker-key row with an empty `Summary` → the bare id, `U7 · 3/5`"; D4: "with neither, the bare id" | `test_render__prints_the_bare_id__when_a_tracker_key_row_has_no_name_and_no_summary` |
| 070-R12a | cleaning | named plan; Name `Save notes` TAB `as you type` | `render()` | units cell `Save notes as you type (U12) · 3/5` | brief U1 R12: "one space in its place"; D15: "each run of whitespace turned into one space" | `test_render__turns_a_tab_inside_the_name_into_one_space` |
| 070-R12b | cleaning | named plan; Name `Save   notes as  you type` | `render()` | units cell `Save notes as you type (U12) · 3/5` | brief U1 R12; D15 | `test_render__turns_a_run_of_spaces_inside_the_name_into_one_space` |
| 070-D7 | `--json` | named plan; `U12 \| sample-012-note-autosave \| Save notes as you type` | `describe()` (the `--json` row) | `plan_unit` is `Save notes as you type (U12)` | D7: "The roster's `--json` row keeps its `plan_unit` key …; its value is the same label the table prints, so it changes with D1" | `test_describe__gives_the_json_row_the_label_the_table_prints` |

Assumed rows: R8c (Q1, the name is cleaned before it is measured) and R8d (Q2, a fallback in the name's place gets
the same 40 characters). Neither is settled word for word: D8 and D15 do not say which comes first, and D8 speaks of
"the name".
Not pinned: a row whose cell count differs under a header with no `Name` column keeps today's reading (D4: "Plans
written before this change keep working"); R10 is stated only for a `Name` header.

## accept.sh · the session form merges onto a moved target

    python3 skills/lead/scripts/test_accept.py MovedMainTests MovedMainOutputTests MovedMainMergeTests MovedMainPreflightTests UnrelatedMainTests HappyPathTests

A done session whose main gained commits after it was cut is accepted: the session form merges the reviewed tip onto
the moved main the way `--direct` does: git finds the merge base (nothing for the merge is read from `run.json`, which a session
writes), the merge reads no attributes from a checkout, index or `core.attributesFile`, a conflict is refused `range-conflicts`, and the output carries
`--direct`'s `main moved:` and `patch-id:` lines in place of `tree-identical`. An
unmoved main behaves as before. "The cut" is `git merge-base main <tip>`.

Fixture: the suite's session, its branch two commits ahead of main adding `title.txt` and `list.txt`. "Notes at the
cut": `notes.txt` (eight lines) on main, the branch rebased onto it and spelling out line 6.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| MV1 | main gains `CHANGELOG.md` after the cut | accept | exit 0; one commit on the moved main, its tree `CHANGELOG.md`, `README.md`, `list.txt`, `title.txt` | the brief's rule 1; replaces L2 (a refusal of the tip behind main), which the brief retires | `test_accept__a_main_with_a_commit_the_tip_lacks_gains_one_commit_holding_both` (L2, rewritten) |
| MV2 | as MV1 | accept | `run.json.accepted.sha` is the new main | the brief's rule 1; `session-state.py accept --head` called unchanged | `test_accept__a_moved_main_records_the_merged_commit_as_accepted` |
| MV3 | main gains `CHANGELOG.md`; `run.json.base_sha` names the tip | accept | exit 0; the tree holds `CHANGELOG.md` and the session's files | the brief: "The session form passes no merge base: git finds it. Nothing for the merge is read from `run.json`" | `test_accept__a_moved_main_merge_ignores_the_base_run_json_names` |
| MV4 | notes at the cut; main spells out line 3, then commits `.gitattributes` naming a driver that always fails | accept | exit 0; `notes.txt` holds `line three` and `line six` | the brief's hotspot: the session form's merge takes `--direct`'s attributes-off flags (X15 for `--direct`) | `test_accept__a_moved_main_merge_runs_no_driver_the_main_checkout_names` |
| MV5 | main adds `list.txt` with its own text | accept | `refused: range-conflicts:`, exit 2, nothing changed | the brief's rule 2; one refusal code for one cause, `--direct`'s | `test_accept__refused_range_conflicts_when_main_added_the_sessions_file_with_other_text` |
| MV6 | notes at the cut; main rewrites line 6 | accept | `refused: range-conflicts:`, exit 2, nothing changed | the brief's rule 2: "the target changed the line the session changed" | `test_accept__refused_range_conflicts_when_main_changed_the_line_the_session_changed` |
| MV7 | as MV1 | accept | `main moved: 1 commit since <cut>` | the brief's rule 3; the count's base is the merge base | `test_accept__a_moved_main_says_it_moved_one_commit_since_the_cut` |
| MV8 | main gains `CHANGELOG.md` and `NEWS.md` | accept | exit 0; `main moved: 2 commits since <cut>` | the brief: the session form prints what `--direct` prints | `test_accept__a_main_moved_two_commits_says_two_commits_since_the_cut` |
| MV9 | as MV1 | accept | `patch-id: same` | the brief's rule 3 | `test_accept__a_moved_main_says_the_landed_diff_is_the_branchs` |
| MV10 | as MV1 | accept | exit 0; no `tree-identical` anywhere in the output | the brief's rule 3: `tree-identical: NO` with exit 1 would fail every merging accept | `test_accept__a_moved_main_prints_no_tree_identical_line` |
| MV11 | main commits the session's `title.txt` text identically, under its own subject | accept | exit 0; `patch-id: DIFFERENT` | the brief's rule 3 | `test_accept__says_the_patch_id_differs_when_main_already_made_one_of_the_sessions_edits` |
| MV12 | main at the cut | accept | no `main moved` and no `patch-id:` line; L1.5 still pins `tree-identical: yes` | the brief's rule 4: an unmoved main behaves exactly as before | `test_accept__prints_no_moved_main_line_when_main_has_not_moved` |
| MV13 | main reset to a root commit: no commit in common with the tip | accept | nonzero; no `refused:` line; nothing changed; `accepted` unset | the brief's rule 5. **Assumed (Q1)**: not a refusal, since it is no conflict and the brief names no new code. **Assumed (Q2)**: nothing the snapshot reads changes | `test_accept__a_main_sharing_no_commit_with_the_tip_ends_nonzero_with_nothing_integrated` |
| MV14 | main gains `CHANGELOG.md`; `README.md` edited uncommitted | accept | `refused: main-dirty:`, exit 2, nothing changed | the brief's goal: "every other preflight refusal stays" | `test_accept__a_moved_main_with_uncommitted_files_is_still_refused_main_dirty` |

## accept.sh · the merged-tree record says whether a merging accept was gated

    python3 skills/lead/scripts/test_accept.py GatedMergeTests MergedTreeRecordReadTests UnmovedMergedTreeRecordTests SessionAcceptedRecordTests DirectGatedTests DirectHappyPathTests

When main moved, the tree a merging accept lands is not the tree that was reviewed. The Lead may run the hook's gates
on that merged tree and write `MERGED-TREE.json` beside the `--message` file; accept never requires one. When main
moved, accept prints one `gated:` line: `gated: yes`, naming the record, when the record names the tree, the target
and the tip of this accept and lists one to eight gates that all passed; `gated: NO` otherwise, exit 0 either way. The
record is session text: read without following a link or waiting on a FIFO, within `owner_git.read_entry`'s 4096
bytes, every value held to its shape, nothing it holds deciding what is integrated. When main has not moved there is no
`gated:` line. `ACCEPTED.json`, beside the message in both forms now, gains `onto` (main before the accept), `moved`
and `gated` (null when not moved); `--direct` keeps `sha`, `at`, `base` and `tip`, the session form writes `sha`,
`at`, `tip`.

Fixture: the suite's session, its branch two commits ahead adding `title.txt` and `list.txt`; "moved" is main gaining
`CHANGELOG.md` after the cut. "The gated record" names the tree the test's own `git merge-tree --write-tree` gives for
main and the tip (the fixtures name no attribute), main, the tip, and two passing gates, `python-suites` and
`conventions`, each with a verdict line and an absolute log path. The `gated: yes` / `gated: NO` wording is assumed
(U2 spec, Q8).

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| G4.1 | moved; the gated record in prs/U1/ | accept | exit 0; one `gated: yes` line, naming the record's path | the brief's U2 rule 4 | `test_accept__a_gated_record_prints_one_line_saying_so_and_naming_the_record` |
| G4.2 | as G4.1 | accept | ACCEPTED.json `moved` true, `gated` true | the brief's U2 rule 4; D13 | `test_accept__a_gated_record_is_recorded_moved_and_gated` |
| G5.1 | moved; no record | accept | exit 0; one `gated: NO` line; ACCEPTED.json moved, not gated | U2 rule 5; D2: no record is required for a unit | `test_accept__a_moved_main_with_no_record_is_accepted_and_reads_not_gated` |
| G5.2 | moved; the gated record naming the tip's own tree | accept | as G5.1 | U2 rule 5: "names another tree" | `test_accept__a_record_naming_the_tips_own_tree_reads_not_gated` |
| G5.3 | moved; the gated record's `onto` the cut | accept | as G5.1 | U2 rule 5: "another … target" | `test_accept__a_record_naming_another_target_reads_not_gated` |
| G5.4 | moved; the gated record's `tip` the tip's parent | accept | as G5.1 | U2 rule 5: "another … tip" | `test_accept__a_record_naming_another_tip_reads_not_gated` |
| G5.5 | moved; `gates` empty | accept | as G5.1 | U2 rule 5: "lists no gate" | `test_accept__a_record_listing_no_gate_reads_not_gated` |
| G5.6 | moved; gates pass, fail | accept | as G5.1 | U2 rule 5: "a gate that is `fail`"; D2a | `test_accept__a_record_with_a_failing_gate_after_a_passing_one_reads_not_gated` |
| G5.7 | moved; gates pass, not-run with a reason | accept | as G5.1 | U2 rule 5: "or `not-run`"; D12 | `test_accept__a_record_with_a_gate_not_run_reads_not_gated` |
| G5.8 | moved; a passing record naming the tip's tree | accept | main's tree holds `CHANGELOG.md`, `README.md`, `list.txt`, `title.txt` | invariant: "accept.sh integrates the same commit whatever MERGED-TREE.json holds" | `test_accept__a_record_naming_the_tips_own_tree_still_lands_the_merge` |
| G6.1 | moved; MERGED-TREE.json a link to the gated record outside | accept | as G5.1 | U2 rule 6: "a link"; D9 | `test_accept__a_record_that_is_a_link_to_a_gated_record_reads_not_gated` |
| G6.2 | moved; MERGED-TREE.json a FIFO | accept, 30 s timeout | as G5.1, within the timeout | U2 rule 6: "a FIFO"; D9: "without … waiting on a FIFO" | `test_accept__a_record_that_is_a_fifo_reads_not_gated_without_waiting` |
| G6.3 | moved; the gated record padded to 4097 bytes | accept | as G5.1 | U2 rule 6: "too long"; D12: "within owner_git.read_entry's limit" (4096) | `test_accept__a_gated_record_one_byte_past_the_entry_limit_reads_not_gated` |
| G6.4 | moved; the gated record padded to 4096 bytes | accept | `gated: yes` | D12; `owner_git.read_entry` returns the bytes up to ENTRY_LIMIT inclusive | `test_accept__a_gated_record_at_the_entry_limit_reads_gated` |
| G6.5 | moved; the gated record's closing brace cut off | accept | as G5.1 | U2 rule 6: "not JSON" | `test_accept__a_record_that_is_not_json_reads_not_gated` |
| G6.6 | moved; a JSON list holding the gated record | accept | as G5.1 | U2 rule 6: a value outside D12's shapes | `test_accept__a_record_that_is_a_json_list_reads_not_gated` |
| G6.7 | moved; ESC and BEL in a gate line, a C1 in a gate name, as JSON escapes | accept | as G5.1; no ESC, BEL or C1 in stdout or stderr | U2 rule 6; D12: no control character | `test_accept__control_bytes_in_a_record_read_not_gated_and_are_not_printed` |
| G6.8 | moved; nine passing gates | accept | as G5.1 | D12: "a list of 1 to 8 entries" | `test_accept__a_record_listing_nine_passing_gates_reads_not_gated` |
| G6.9 | moved; one pass carrying a reason | accept | as G5.1 | D12: "`reason` present exactly when the verdict is `not-run`" | `test_accept__a_passing_gate_carrying_a_reason_reads_not_gated` |
| G6.10 | moved; a gate named `Python-Suites` | accept | as G5.1 | D12: `^[a-z0-9]+(-[a-z0-9]+)*$` | `test_accept__a_gate_name_out_of_shape_reads_not_gated` |
| G6.11 | moved; a 201-character gate line | accept | as G5.1 | D12: "at most 200 characters" | `test_accept__a_gate_line_of_201_characters_reads_not_gated` |
| G6.12 | moved; a log `logs/python-suites.log` | accept | as G5.1 | D12: "`log` an absolute path" | `test_accept__a_relative_log_path_reads_not_gated` |
| G6.13 | moved; a log with a `..` part | accept | as G5.1 | D12: "no `.`, `..` or empty part" | `test_accept__a_log_path_with_a_dot_dot_part_reads_not_gated` |
| G6.14 | moved; ESC, BEL and a C1 raw in the file's gate line | accept | as G5.1; none of those bytes in stdout or stderr | U2 rule 6: "none of its bytes reach the terminal unstripped" | `test_accept__raw_control_bytes_in_a_record_file_read_not_gated_and_are_not_printed` |
| G7.1 | main not moved; a passing record naming the tip's tree, main, the tip | accept | exit 0; no `gated:` line | U2 rule 7: "whatever the record says" | `test_accept__an_unmoved_main_prints_no_gated_line_beside_a_passing_record` |
| G7.2 | as G7.1 | accept | ACCEPTED.json `moved` false, `gated` null | U2 rule 7; D13: "`null` when not" | `test_accept__an_unmoved_main_is_recorded_not_moved_and_gated_null` |
| G9.1 | main not moved; no record | accept | prs/U1/ACCEPTED.json is exactly `{sha: new main, at (with offset), tip, onto: old main, moved: false, gated: null}` | U2 rule 9; D13: the session form writes `{sha, at, tip, onto, moved, gated}` | `test_accept__writes_the_accept_record_beside_the_message_with_sha_at_tip_onto_moved_and_gated` |
| G9.2 | moved; no record | accept | ACCEPTED.json `onto` the moved main, `moved` true, `gated` false, sha and tip as G9.1 | D13: "`onto`, the target's id before the accept" | `test_accept__a_merging_accept_records_onto_as_main_before_the_accept` |
| G9.3 | the message in prs/U2/ | accept | ACCEPTED.json in prs/U2/ naming the new main; none in prs/U1/ | D8, D14: the folder that holds the `--message` file | `test_accept__a_message_in_another_units_folder_gets_the_accept_record_there` |
| G9.4 | prs/U1/ACCEPTED.json a link to a file outside the session | accept | `refused: record-unwritable:`, exit 2, nothing changed, the link's target unchanged | U2 rule 9; D14: "refuses `record-unwritable`, as `--direct` does" | `test_accept__a_link_at_the_accept_record_is_refused_record_unwritable_before_integrating` |
| G9.5 | prs/U1/ read-only after the message is written | accept | nonzero; main at the squash; `run.json.accepted.sha` the squash; `Write it with: ` a line that writes the record | D14: written after `accept --head`; "dies with the line that writes it". **Assumed (Q13)**: `--direct`'s `Write it with: ` wording | `test_accept__an_accept_record_unwritable_after_the_fast_forward_prints_the_line_that_writes_it` |
| X2 | main at `--base` (rewritten) | `--direct` | ACCEPTED.json exactly `{sha, at, base, tip, onto: base, moved: false, gated: null}` | D13: "`--direct` writes `{sha, at, base, tip, onto, moved, gated}`" | `test_direct__writes_the_accept_record_with_sha_at_base_tip_onto_moved_and_gated` |
| G8.1 | main past `--base`; the gated record (merged from `--base`) in prs/<slug>/ | `--direct` | one `gated: yes` line naming the record | U2 rule 8 | `test_direct__a_gated_record_prints_one_line_saying_so_and_naming_the_record` |
| G8.2 | as G8.1 | `--direct` | ACCEPTED.json moved true, gated true, onto the moved main; sha, base, tip as before | U2 rule 8; D13 | `test_direct__a_gated_record_is_recorded_moved_and_gated_onto_main_before_the_accept` |
| G8.3 | main past `--base`; no record | `--direct` | exit 0; one `gated: NO`; moved, not gated | U2 rule 8 with rule 5; D2 | `test_direct__a_moved_main_with_no_record_is_accepted_and_reads_not_gated` |
| G8.4 | main past `--base`; the one gate `fail` | `--direct` | as G8.3 | U2 rule 8 with rule 5 | `test_direct__a_record_with_a_failing_gate_reads_not_gated` |
| G8.5 | main past `--base`; the record a link to the gated record outside | `--direct` | as G8.3 | U2 rule 8 with rule 6 | `test_direct__a_record_that_is_a_link_reads_not_gated` |
| G8.6 | main at `--base`; a passing record naming the tip's tree | `--direct` | no `gated:` line; moved false, gated null | U2 rule 8 with rule 7; D4: moved as `--direct` tests it | `test_direct__main_at_the_base_prints_no_gated_line_and_records_not_moved` |
| G8.7 | main and the branch share a README edit after `--base`, the branch reverts it, main then moves | `prepare --merge-base=<base>`, then `--direct` | prepare's `tree` is main's new tree (git's own base would give another) | U2 rule 8: "`prepare` given the build's `--merge-base`"; D10 | `test_direct__prepare_given_the_builds_merge_base_prints_the_tree_the_accept_lands` |

## merged_tree.py · the scratch checkout of the merged tree, and the record of its gates

    python3 skills/lead/scripts/test_merged_tree.py

`merged_tree.py prepare --repo=<main clone> --tip=<commit> --into=<new folder> [--merge-base=<commit>]` clones the
main clone into a folder that must not exist, merges the tip onto the main clone's checked-out branch there with the
merge-tree call and `no_attributes` flags accept uses, leaves a checkout of the merged tree, and prints three lines:
`tree <id>`, `onto <id>`, `tip <id>`. Nothing is written in the main clone. `merged_tree.py record --path=<file>
--tree= --onto= --tip=` then, once per gate, `--gate=<name> --verdict=<pass|fail|not-run> --line= --log=` and
`--reason=` for a not-run, writes `{tree, onto, tip, at, gates}` and prints `recorded: <path>`; any value outside
D12's shapes, or a file past 4096 bytes, is refused naming the field and nothing is written. The CLI and output are
assumed (U2 spec, Q1, Q4–Q6); no failure carries a `refused: <code>:` token.

Fixture: `prepare` runs on test_accept.py's session fixture; "moved" is main gaining `CHANGELOG.md`. `record` runs on
a scratch folder with made-up ids.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| M1.1 | moved | prepare | exit 0; stdout exactly `tree <git's merge-tree of main and the tip>`, `onto <main>`, `tip <tip>` | U2 rule 1. **Assumed (Q1)**: the line format | `test_prepare__prints_the_merged_trees_id_then_the_targets_then_the_tips` |
| M1.2 | moved | prepare | the folder holds `CHANGELOG.md`, `README.md`, `list.txt`, `title.txt` (beside `.git`), with main's and the session's text | U2 rule 1: "a checkout of the merged tree" | `test_prepare__leaves_a_checkout_of_the_merged_tree_in_the_folder` |
| M1.3 | `notes.txt` edited on both sides; main's `.gitattributes` names `merge=binary` for it | prepare, then accept | prepare's `tree` is the tree accept lands | U2 rule 1 and its example; D10: "the same `merge-tree` call and flags accept uses" | `test_prepare__the_tree_it_prints_is_the_tree_accept_lands_past_a_merge_driver` |
| M1.4 | moved | prepare | every file under the main clone's `.git` byte-identical | D10: "never in the main clone, whose git directory the Lead cannot write" | `test_prepare__writes_nothing_in_the_main_clones_git_directory` |
| M2.1 | main adds `list.txt` with its own text | prepare | nonzero; the output names `list.txt`; no folder | U2 rule 2. **Assumed (Q2)**: "names the conflict" is the conflicting path | `test_prepare__a_conflicting_tip_ends_nonzero_naming_the_file_and_leaves_no_folder` |
| M2.2 | moved; the folder exists, empty | prepare | nonzero; the folder still empty | U2 rule 2: "It refuses a folder that exists"; hotspot: "created fresh, never reused" | `test_prepare__an_empty_folder_that_exists_is_refused_and_left_empty` |
| M3.1 | gates pass, fail, not-run with a reason | record | exit 0; the file is exactly `{tree, onto, tip, at (with offset), gates}`, each gate `{name, verdict, line, log}` and the not-run's `reason` | U2 rule 3. **Assumed (Q5)**: the keys `verdict` and `at` | `test_record__writes_the_ids_the_time_and_one_entry_per_gate` |
| M3.2 | one passing gate | record | stdout `recorded: <path>` | **Assumed (Q4)** | `test_record__prints_the_path_it_wrote` |
| M3.3 | a record already at the path | record | the file holds this run's tree | D8: "One file, replaced by each run" | `test_record__replaces_a_record_already_at_the_path` |
| M3.4 | a 40-character name, 200-character line, 300-character log, 200-character reason | record | written as given | D12's limits, inclusive | `test_record__takes_each_value_at_its_longest` |
| M3.5 | eight short gates | record | all eight written | D12: "1 to 8 entries" | `test_record__takes_eight_gates` |
| M3.6 | `--verdict=passed` | record | nonzero; stderr names `verdict`; nothing written | U2 rule 3's example. **Assumed (Q6)**: the field is named | `test_record__a_verdict_of_passed_is_refused` |
| M3.7 | a 39-character tree id | record | nonzero; names `tree`; nothing written | U2 rule 3's example; D12: full commit ids | `test_record__a_tree_id_of_39_characters_is_refused` |
| M3.8 | a not-run with no reason | record | nonzero; names `reason`; nothing written | U2 rule 3's example | `test_record__a_gate_not_run_with_no_reason_is_refused` |
| M3.9 | each of: a pass with a reason; onto of 39; tip a branch name; no gate; nine gates; `Python-Suites`; `python--suites`; a 41-character name; a 201-character line; BEL in a line; ESC in a reason; a 201-character reason; a relative log; a log with `..`, `.` or an empty part; a 301-character log | record | nonzero; names the field; nothing written | D12, each clause | `test_record__every_other_value_out_of_shape_is_refused` |
| M3.10 | eight gates each at D12's longest, over 4096 bytes together | record | nonzero; nothing written | D12: "the whole file within `owner_git.read_entry`'s limit", "checked by the writer" | `test_record__eight_gates_at_their_longest_are_refused_past_the_entry_limit` |
