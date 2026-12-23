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
the moved main the way `--direct` does: git finds the merge base, unless a derived base exists (the stacked-unit
section below); `run.json`'s `base_sha`, which a session writes, is compared with that base and never used as one; the merge reads no attributes from a checkout, index or `core.attributesFile`, a conflict is refused `range-conflicts`, and the output carries
`--direct`'s `main moved:` and `patch-id:` lines in place of `tree-identical`. An
unmoved main behaves as before. "The cut" is `git merge-base main <tip>`.

Fixture: the suite's session, its branch two commits ahead of main adding `title.txt` and `list.txt`. "Notes at the
cut": `notes.txt` (eight lines) on main, the branch rebased onto it and spelling out line 6.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| MV1 | main gains `CHANGELOG.md` after the cut | accept | exit 0; one commit on the moved main, its tree `CHANGELOG.md`, `README.md`, `list.txt`, `title.txt` | the brief's rule 1; replaces L2 (a refusal of the tip behind main), which the brief retires | `test_accept__a_main_with_a_commit_the_tip_lacks_gains_one_commit_holding_both` (L2, rewritten) |
| MV2 | as MV1 | accept | `run.json.accepted.sha` is the new main | the brief's rule 1; `session-state.py accept --head` called unchanged | `test_accept__a_moved_main_records_the_merged_commit_as_accepted` |
| MV3 | main gains `CHANGELOG.md`; `run.json.base_sha` names the tip | accept | `refused: base-mismatch:`, exit 2, nothing changed | the brief: "Nothing for the merge is read from `run.json`"; since the stacked-accept change a recorded base off a moved target with no derived base is refused | `test_accept__a_moved_main_merge_refuses_a_base_run_json_names_off_main` |
| MV4 | notes at the cut; main spells out line 3, then commits `.gitattributes` naming a driver that always fails | accept | exit 0; `notes.txt` holds `line three` and `line six` | the brief's hotspot: the session form's merge takes `--direct`'s attributes-off flags (X15 for `--direct`) | `test_accept__a_moved_main_merge_runs_no_driver_the_main_checkout_names` |
| MV5 | main adds `list.txt` with its own text | accept | `refused: range-conflicts:`, exit 2, nothing changed | the brief's rule 2; one refusal code for one cause, `--direct`'s | `test_accept__refused_range_conflicts_when_main_added_the_sessions_file_with_other_text` |
| MV6 | notes at the cut; main rewrites line 6 | accept | `refused: range-conflicts:`, exit 2, nothing changed | the brief's rule 2: "the target changed the line the session changed" | `test_accept__refused_range_conflicts_when_main_changed_the_line_the_session_changed` |
| MV7 | as MV1 | accept | `main moved: 1 commit since <cut>` | the brief's rule 3; the count's base is the merge base | `test_accept__a_moved_main_says_it_moved_one_commit_since_the_cut` |
| MV8 | main gains `CHANGELOG.md` and `NEWS.md` | accept | exit 0; `main moved: 2 commits since <cut>` | the brief: the session form prints what `--direct` prints | `test_accept__a_main_moved_two_commits_says_two_commits_since_the_cut` |
| MV9 | as MV1 | accept | `patch-id: same` | the brief's rule 3 | `test_accept__a_moved_main_says_the_landed_diff_is_the_branchs` |
| MV10 | as MV1 | accept | exit 0; no `tree-identical` anywhere in the output | the brief's rule 3: `tree-identical: NO` with exit 1 would fail every merging accept | `test_accept__a_moved_main_prints_no_tree_identical_line` |
| MV11 | main commits the session's `title.txt` text identically, with `NEWS.md`, under its own subject | accept | exit 0; `patch-id: DIFFERENT` | the brief's rule 3 | `test_accept__says_the_patch_id_differs_when_main_already_made_one_of_the_sessions_edits` |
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
| G9.1 | main not moved; no record | accept | prs/U1/ACCEPTED.json is exactly `{sha: new main, at (with offset), tip, onto: old main, moved: false, gated: null, branch: main}` | U2 rule 9; D13: the session form writes `{sha, at, tip, onto, moved, gated}`; project-branch brief D15: "`ACCEPTED.json` gains `branch`, the target's name, in both forms ... The rows that pin the two key sets are rewritten" | `test_accept__writes_the_accept_record_beside_the_message_with_sha_at_tip_onto_moved_and_gated` |
| G9.2 | moved; no record | accept | ACCEPTED.json exactly G9.1's keys; `onto` the moved main, `moved` true, `gated` false, `branch` `main`, sha and tip as G9.1 | D13: "`onto`, the target's id before the accept"; project-branch brief D15 | `test_accept__a_merging_accept_records_onto_as_main_before_the_accept` |
| G9.3 | the message in prs/U2/ | accept | ACCEPTED.json in prs/U2/ naming the new main; none in prs/U1/ | D8, D14: the folder that holds the `--message` file | `test_accept__a_message_in_another_units_folder_gets_the_accept_record_there` |
| G9.4 | prs/U1/ACCEPTED.json a link to a file outside the session | accept | `refused: record-unwritable:`, exit 2, nothing changed, the link's target unchanged | U2 rule 9; D14: "refuses `record-unwritable`, as `--direct` does" | `test_accept__a_link_at_the_accept_record_is_refused_record_unwritable_before_integrating` |
| G9.5 | prs/U1/ read-only after the message is written | accept | nonzero; main at the squash; `run.json.accepted.sha` the squash; `Write it with: ` a line that writes the record | D14: written after `accept --head`; "dies with the line that writes it". **Assumed (Q13)**: `--direct`'s `Write it with: ` wording | `test_accept__an_accept_record_unwritable_after_the_fast_forward_prints_the_line_that_writes_it` |
| X2 | main at `--base` | `--direct` | ACCEPTED.json exactly `{sha, at, base, tip, onto: base, moved: false, gated: null, branch: main}` | D13: "`--direct` writes `{sha, at, base, tip, onto, moved, gated}`"; project-branch brief D15 | `test_direct__writes_the_accept_record_with_sha_at_base_tip_onto_moved_and_gated` |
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

## accept.sh · `--onto` lands a session on its project's declared base

    python3 skills/lead/scripts/test_accept.py ProjectBranchAcceptTests ProjectBranchPreflightTests ProjectBranchMismatchTests NoDeclarationOntoTests StandaloneSessionTests RunJsonProjectTests

The accept line names its target: `--onto=<branch>`, else the branch the main clone has checked out. Accept
reads the project's declared base (`robowright.json.repos[].base`, through `owner_git.py declared-base`) only to
refuse. A project that declares a base must be accepted with `--onto` naming it, and one that declares none must be
accepted with no `--onto`. Any other line refuses `onto-mismatch` before anything is written. `--onto` is held to the
branch-name check (`onto-invalid`) and must be an existing branch (`onto-missing`), both before anything is read from
the session. The session's project is `run.json.project` when that is a non-empty string, else its folder's group. A
target nothing holds moves by `update-ref`, so the main clone's clean check plays no part, and `tree-identical` reads
the target's tree. Source: the project-branch brief, U1 rules 6–11, D9–D13. Rows marked Assumed are the spec writer's
defaults (Q6, Q7, Q9 in the unit's evidence). Rows marked Q10 pin D10's Planner clauses, from which the implementer may
depart on evidence, through a spec dispute.

Fixture: the suite's session `sample-001-notes`, group `sample`, the main clone `sample` on `main`. "The project
fixture" builds on it. `integration/sample` is one commit (`PROJECT.md`) past the commit the session was first cut
from. The session branch is rebased onto it. `main` gains `CHANGELOG.md` on its own. `projects/sample/robowright.json`
declares `integration/sample` for the main clone, and nothing holds that branch. "Refused X" is `assert_refused`: exit
2, `refused: X: `, and the main clone's HEAD, status and refs, and the session's files, unchanged.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| PB-A1 | the project fixture | accept `--onto=integration/sample` | exit 0; `integration/sample` one commit past its old id, parented on it | U1 rule 6 | `test_accept__onto_the_project_branch_lands_one_commit_on_its_old_id` |
| PB-A2 | as PB-A1 | as PB-A1 | `main`'s id unchanged; the main clone on `main`, status empty, files `CHANGELOG.md`, `README.md` | U1 rule 6; the invariant "the base ref's id does not change" | `test_accept__onto_the_project_branch_leaves_main_and_the_main_clones_files_alone` |
| PB-A3 | as PB-A1 | as PB-A1 | `run.json.accepted.sha` is the branch's new id | U1 rule 6 | `test_accept__onto_the_project_branch_records_the_landed_commit_as_accepted` |
| PB-A4 | as PB-A1 | as PB-A1 | a line starting `tree-identical: yes` | U1 rule 6: the check "reads the target branch's tree" | `test_accept__onto_the_project_branch_says_the_tree_is_identical` |
| PB-A5 | the project fixture; an untracked `draft.txt` in the main clone | accept `--onto=integration/sample` | exit 0; one commit on the branch; `draft.txt` kept | U1 rule 7; D13 | `test_accept__onto_an_unheld_project_branch_ignores_an_untracked_file_in_the_main_clone` |
| PB-A6 | the project fixture | `--onto=` `-x`, `a..b`, `x@{-1}`, empty | refused `onto-invalid` | U1 rule 8; D12. **Assumed (Q7)** for the empty value | `test_accept__refused_onto_invalid_for_a_name_the_branch_name_check_refuses` |
| PB-A7 | the project fixture; phase `end-of-stack` | `--onto=a..b` | refused `onto-invalid`, not `phase-not-done` | U1 rule 8: "before anything is read from the session" | `test_accept__onto_invalid_is_refused_before_run_json_is_read` |
| PB-A8 | the project fixture | `--onto=integration/missing` | refused `onto-missing` | U1 rule 8. **Assumed (Q9)** | `test_accept__refused_onto_missing_for_a_branch_no_repository_holds` |
| PB-A9 | the project fixture; a tag `release/sample`, no such branch | `--onto=release/sample` | refused `onto-missing` | U1 rule 8; the invariant "spelled `refs/heads/<name>`". **Assumed (Q9)** | `test_accept__refused_onto_missing_for_a_name_only_a_tag_holds` |
| PB-A10 | the project fixture; phase `end-of-stack` | `--onto=integration/missing` | refused `onto-missing`, not `phase-not-done` | U1 rule 8. **Assumed (Q9)** | `test_accept__onto_missing_is_refused_before_run_json_is_read` |
| PB-A11 | the project fixture | no `--onto` | refused `onto-mismatch` | U1 rule 9's first example; D10 | `test_accept__refused_onto_mismatch_when_a_declaring_projects_line_carries_no_onto` |
| PB-A12 | the project fixture | `--onto=main` | refused `onto-mismatch` | U1 rule 9's second example | `test_accept__refused_onto_mismatch_when_the_line_names_main_over_the_declared_base` |
| PB-A13 | no declaration; a branch `integration/sample` at `main` | `--onto=integration/sample` | refused `onto-mismatch` | U1 rule 9's third example; D10 (Q10) | `test_accept__refused_onto_mismatch_when_a_project_declaring_none_names_a_branch` |
| PB-A14 | the project fixture; a branch `release/sample`; the declaration edited to it | `--onto=integration/sample` | refused `onto-mismatch` | U1 rule 9's fourth example; D10 | `test_accept__refused_onto_mismatch_after_the_declaration_was_edited_to_another_base` |
| PB-A15 | no declaration | `--onto=main` | refused `onto-mismatch` | D10: "the line must carry no `--onto`" (Q10) | `test_accept__refused_onto_mismatch_when_a_project_declaring_none_names_main` |
| PB-A16 | `projects/sample` removed; the main clone named by `projects/keeper`, declaring none; a branch `integration/sample` | `--onto=integration/sample` | refused `onto-mismatch` | D10: "a standalone brief takes no `--onto`" (Q10) | `test_accept__refused_onto_mismatch_when_a_standalone_sessions_line_names_a_branch` |
| PB-A17 | as PB-A16 | no `--onto` | exit 0; one commit on `main`; `tree-identical: yes` | D10: "and behaves as today"; U1 rule 11 | `test_accept__a_standalone_session_with_no_onto_lands_on_main_as_today` |
| PB-A18 | branches `integration/sample` and `team-a/epic_1` at `main`; `sample` declares the first, `other` the second; `run.json.project` `other` | `--onto=team-a/epic_1` | exit 0; one commit on `team-a/epic_1`, parented on its old id; `integration/sample` unchanged | U1 rule 10's example; D11 | `test_accept__run_json_project_picks_the_declaration_and_the_line_lands_there` |
| PB-A19 | as PB-A18 | `--onto=integration/sample` | refused `onto-mismatch` | U1 rule 10's example | `test_accept__run_json_project_over_the_folder_group_refuses_the_groups_branch` |
| PB-A20 | `projects/sample` declares `a..b` | no `--onto` | refused `onto-mismatch` | D12; D10's why. **Assumed (Q6)** | `test_accept__refused_onto_mismatch_when_the_declared_base_fails_the_branch_name_check` |
| PB-A22 | 11 | no declaration; the session folder spelled through a link to the sessions root | accept with no `--onto` | exit 0; `main` one commit ahead | U1 rule 11 ("behaves as today"); gate review F1: the declaration's reader refused the link | `test_accept__a_session_folder_named_through_a_linked_root_is_accepted_as_today` |
| PB-A23 | 11 | no declaration; a tag `main` beside the checked-out branch `main` | accept with no `--onto` | exit 0; the branch `main` one commit ahead | U1 rule 11; gate review F2: `symbolic-ref --short` printed `heads/main` | `test_accept__a_tag_named_like_the_checked_out_branch_is_accepted_as_today` |

U1 rule 11 is the rest of this suite: a project with no declared base, accepted with no `--onto`, passes the rows that predate project branches
unedited, but for the `branch` key G9.1, G9.2 and X2 carry (D15).

Expected at red: every row but PB-A17 fails on its Then. The base reads `--onto` as a usage error and exits 1, and
it lands PB-A11 and PB-A20 on `main`. PB-A17 pins today's behavior and passes; it owes its kill in `TEST-LEDGER.md`.

## accept.sh · the target named wherever it is held

    python3 skills/lead/scripts/test_accept.py MainTargetOutputTests MainMovedOutputTests SessionConflictNextStepTests ProjectBranchOutputTests ProjectBranchMovedOutputTests ProjectBranchConflictTests MainCloneHolderTests LinkedHolderTests ConcurrentMoveTests DirectMainOutputTests DirectProjectBranchAcceptTests DirectProjectBranchPreflightTests DirectProjectBranchMovedTests DirectHolderTests

Both forms take `--onto=<branch>`; `--direct` reads the declaration from its `<project_dir>`. How the target moves
depends on its holder: the main clone (its clean check, `main-dirty`, and a fast-forward there), one linked worktree
(it passes `owner_git.py worktree`, is clean or refused `onto-dirty`, and the fast-forward runs there), or none
(`update-ref` from the id read before the commit, so a concurrent move ends the accept with nothing recorded). Every
line that names the target names its branch; on a target called `main` with no `--onto`, each such line is today's,
byte for byte. `ACCEPTED.json` gains `branch` in both forms. The session form's conflict refusal names the follow-up
build cut from the target; the direct form keeps its rebase step. Source: the project-branch brief, U2 rules 1–6, 11
and 12, D13–D15, D19, D22. Rows marked Assumed are the spec writer's defaults (Q1–Q7, Q10 in the unit's evidence).
"Today's" rows pin behavior the base's accept.sh already had; each owes its kill.

Fixture: the suite's session `sample-001-notes` and its main clone `sample` on `main`. "The project fixture" is
PB-A1's: `integration/sample` one commit (`PROJECT.md`) past the cut, the session branch rebased onto it, `main` one
commit (`CHANGELOG.md`) past the cut, `projects/sample` declaring `integration/sample`, nothing holding it. "Moved"
on the project branch is `NEWS.md` committed on it after the rebase. "The holder" is a linked worktree of the main
clone at `<root>/sample-project` with `integration/sample` checked out. "The direct fixture" is X1's: the build's
branch two commits past `--base`, main's tip. "The direct project fixture" is the project fixture with
`--direct`: `--base` the project branch's tip, the build's branch rebased onto it. "Names main in no line": no line of
stdout or stderr uses `main` as a word, but for `main clone`, once the scratch root's path is taken out.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| PB-A24 | the suite's session; no declaration | accept | exit 0; the stdout lines naming main are exactly `integrated: <squash> on main in <main clone>` and `tree-identical: yes (main has <tree>, the tree of <branch> at <tip>)`; none on stderr | U2 rule 5: "On a target called `main`, with no `--onto`, the output ... byte-identical to today's"; the base's accept.sh:553, :571 | `test_accept__an_unmoved_accept_on_main_names_main_only_in_todays_two_lines` |
| PB-A25 | as PB-A24 | accept | a stdout line exactly `recorded: <unit folder>/ACCEPTED.json` | U2 rule 11; D22: "Every session accept prints `recorded: <path>`" | `test_accept__an_unmoved_session_accept_prints_the_path_it_recorded` |
| PB-A26 | an untracked `draft.txt` in the main clone | accept | refused `main-dirty`; the line exactly `refused: main-dirty: <main clone> has uncommitted or untracked files: main fast-forwards only over a clean tree` | U2 rule 5; the base's accept.sh:525 | `test_accept__main_dirty_on_main_reads_as_today` |
| PB-A27 | main gains `CHANGELOG.md` after the cut | accept | exit 0; the stdout lines naming main are exactly the integrated line and `main moved: 1 commit since <cut>` | U2 rule 5; the base's accept.sh:258, :553 | `test_accept__a_moved_accept_on_main_names_main_only_in_todays_two_lines` |
| PB-A28 | as PB-A27, no record | accept | the gated line exactly `gated: NO: no record at <unit folder>/MERGED-TREE.json names the tree that landed with every gate passing; the merge was not gated` | U2 rule 5; the base's accept.sh:283. **Assumed (Q1)**: the NO line names no target, so it stays | `test_accept__a_moved_accept_on_main_with_no_record_prints_todays_not_gated_line` |
| PB-A29 | as PB-A27, the gated record | accept | the gated line exactly `gated: yes: <path> says every gate it lists passed on the tree that landed, onto main at its id before the accept, from the tip accepted` | U2 rule 5; the base's accept.sh:281 | `test_accept__a_gated_accept_on_main_prints_todays_gated_line` |
| PB-A30 | as PB-A27; main also commits the session's `title.txt` identically | accept | one patch-id line, `patch-id: DIFFERENT (main <id>, <branch> <id>): read git show <squash> against the branch` | U2 rule 5; the base's accept.sh:266 | `test_accept__a_different_patch_id_on_main_reads_as_today` |
| PB-A31 | main adds `list.txt` with its own text; no declaration | accept | refused `range-conflicts`, nothing changed; the line holds `follow-up build` and `cut from main`, and no `rebase` | U2 rule 12; D19. **Assumed (Q3)**: rule 12 changes this line on main too, over rule 5's byte-identity. **Assumed (Q4)**: the words | `test_accept__a_conflict_on_main_names_a_follow_up_build_cut_from_main_and_no_rebase` |
| PB-A32 | the project fixture | accept `--onto=integration/sample` | stdout carries `integrated: <squash> on integration/sample in <main clone>` and `tree-identical: yes (integration/sample has <tree>, the tree of <branch> at <tip>)` | U2 rule 5; D14 | `test_accept__an_unmoved_accept_onto_the_project_branch_names_it_in_both_lines` |
| PB-A33 | as PB-A32 | as PB-A32 | exit 0; names main in no line | U2 rule 5; D14. **Assumed (Q2)**: how "uses `main` as the name of the target" is read | `test_accept__an_unmoved_accept_onto_the_project_branch_names_main_in_no_line` |
| PB-A34 | as PB-A32 | as PB-A32 | ACCEPTED.json keys `at, branch, gated, moved, onto, sha, tip`; `branch` `integration/sample`, `sha` its new id, `onto` its old id, `moved` false | U2 rule 6; D15 | `test_accept__an_accept_onto_the_project_branch_records_the_branch` |
| PB-A35 | the project fixture, moved | accept `--onto=integration/sample` | a stdout line exactly `integration/sample moved: 1 commit since <cut>` | U2 rule 5's example | `test_accept__a_moved_project_branch_says_how_far_it_moved_by_its_name` |
| PB-A36 | as PB-A35 | as PB-A35 | exit 0; names main in no line | U2 rule 5: "no line of that accept uses `main` as the name of the target". **Assumed (Q2)** | `test_accept__a_moved_project_branch_accept_names_main_in_no_line` |
| PB-A37 | as PB-A35 | as PB-A35 | one `patch-id: same` line | U2 rule 5's example: "the `patch-id:` line" | `test_accept__a_moved_project_branch_prints_the_patch_id_line` |
| PB-A38 | as PB-A35; a gated record for the project branch's id and the merged tree | as PB-A35 | one `gated: yes` line holding `onto integration/sample at its id before the accept` | U2 rule 5's example: "a `gated:` line naming `integration/sample`"; D14. **Assumed (Q1)**: the naming line is `gated: yes` | `test_accept__a_gated_record_onto_the_project_branch_prints_a_gated_line_naming_it` |
| PB-A39 | as PB-A35; the project branch also commits the session's `title.txt` identically | as PB-A35 | one patch-id line, `patch-id: DIFFERENT (integration/sample <id>, <branch> <id>): ` | U2 rule 5; D14 | `test_accept__a_different_patch_id_on_the_project_branch_names_it` |
| PB-A40 | as PB-A35 | as PB-A35 | ACCEPTED.json `branch` `integration/sample`, `onto` its moved id, `moved` true, `gated` false | U2 rule 6; D15 | `test_accept__a_moved_project_branch_records_the_branch_and_its_moved_id` |
| PB-A41 | the project fixture; the project branch then commits its own `list.txt` | accept `--onto=integration/sample` | refused `range-conflicts`, nothing changed; the line holds `follow-up build` and `cut from integration/sample`, and no `rebase` | U2 rule 12; D19; D14. **Assumed (Q4)** | `test_accept__a_conflict_on_the_project_branch_names_a_follow_up_build_cut_from_it_and_no_rebase` |
| PB-A42 | the project fixture; the main clone switched to `integration/sample` | accept `--onto=integration/sample` | exit 0; one commit on its old id; the main clone on it at the new id, status empty, files `PROJECT.md`, `README.md`, `list.txt`, `title.txt`; `main` unchanged | U2 rule 2: "landed as today ... its files are the landed tree afterwards"; D13 | `test_accept__onto_a_branch_the_main_clone_holds_lands_there_and_its_files_are_the_landed_tree` |
| PB-A43 | as PB-A42; an untracked `draft.txt` in the main clone | as PB-A42 | refused `main-dirty`, nothing changed | U2 rule 2: "the main clone must be clean (`main-dirty`)" | `test_accept__onto_a_branch_the_main_clone_holds_is_refused_main_dirty_over_an_untracked_file` |
| PB-A44 | as PB-A43 | as PB-A42 | the line exactly `refused: main-dirty: <main clone> has uncommitted or untracked files: integration/sample fast-forwards only over a clean tree` | U2 rule 5; D14: "the refusal texts name the branch. Refusal codes keep their names"; accept.sh:525's form | `test_accept__main_dirty_on_a_held_project_branch_names_the_branch` |
| PB-A45 | as PB-A42; no declaration | accept, no `--onto` | exit 0; one commit on `integration/sample`; `main` unchanged | U2 rule 2: "`--onto` or not"; D9: "without it the target is the main clone's checked-out branch, as today" | untested: no mutation slot was left to prove a test for it, so it was removed |
| PB-A46 | the project fixture; the holder | accept `--onto=integration/sample` | exit 0; one commit on its old id; the holder still on it, its `HEAD` the new id | U2 rule 3: "landed there"; D13 | `test_accept__onto_a_branch_a_linked_worktree_holds_lands_one_commit_there` |
| PB-A47 | as PB-A46 | as PB-A46 | the holder's files `PROJECT.md`, `README.md`, `list.txt`, `title.txt`; `git status --porcelain` there empty | U2 rule 3: "that worktree's files are the landed tree and `git status` there is empty" | `test_accept__the_holders_files_are_the_landed_tree_and_its_status_is_empty` |
| PB-A48 | as PB-A46 | as PB-A46 | `main` unchanged; the main clone on `main`, clean, files `CHANGELOG.md`, `README.md` | the invariant "on an accept onto a project branch the base ref's id does not change"; D13 | `test_accept__onto_a_held_branch_leaves_main_and_the_main_clone_alone` |
| PB-A49 | as PB-A46; `PROJECT.md` edited, not committed, in the holder | as PB-A46 | refused `onto-dirty`, nothing changed; the holder's HEAD, status and `PROJECT.md` unchanged | U2 rule 3: "With an uncommitted ... file there, accept refuses `onto-dirty` and writes nothing" | `test_accept__an_uncommitted_edit_in_the_holder_is_refused_onto_dirty_and_kept` |
| PB-A50 | as PB-A46; an untracked `draft.txt` in the holder | as PB-A46 | refused `onto-dirty`, nothing changed; the draft kept | U2 rule 3: "or untracked file" | `test_accept__an_untracked_file_in_the_holder_is_refused_onto_dirty_and_kept` |
| PB-A51 | as PB-A50 | as PB-A46 | the `onto-dirty` line names the holder's path and `integration/sample` | D14: "the refusal texts name the branch". **Assumed (Q6)**: and the holder's path | `test_accept__onto_dirty_names_the_holder_and_the_branch` |
| PB-A52 | as PB-A46; the holder's `.git` names a worktree of another clone | as PB-A46 | refused `worktree-foreign-gitdir`, nothing changed; that clone's `main` unchanged | U2 rule 3: "A holder that fails `owner_git.py worktree` refuses as that check does"; L18's case | `test_accept__a_holder_whose_git_file_names_another_repository_is_refused_as_the_worktree_check_refuses` |
| PB-A53 | as PB-A46; an untracked `draft.txt` in the main clone | as PB-A46 | exit 0; one commit on the branch; the draft kept | D13 names only the holder's checks for a linked holder. **Assumed (Q5)**: the main clone's clean check plays no part | `test_accept__an_untracked_file_in_the_main_clone_does_not_refuse_a_linked_holders_accept` |
| PB-A54 | the project fixture; a `git` on PATH that, at accept's first `update-ref`, first moves `integration/sample` to a child of its id | accept `--onto=integration/sample` | nonzero; `integration/sample` at that child | U2 rule 4: "accept ends nonzero, the branch keeps the other process's id" | `test_accept__a_target_moved_between_read_and_write_keeps_the_other_processs_commit` |
| PB-A55 | as PB-A54 | as PB-A54 | `run.json` has no `accepted`; no `ACCEPTED.json` in the unit folder | U2 rule 4: "nothing is recorded as accepted" | `test_accept__a_target_moved_between_read_and_write_records_nothing_as_accepted` |
| PB-A56 | the direct fixture; main at `--base`; no declaration | `--direct` | exit 0; the stdout lines naming main are exactly `integrated: <squash> on main in <main clone>` and `main at the base: <squash> carries the tree of <branch> at <tip>` | U2 rule 5: "in both forms"; the base's accept.sh:426, :441 | `test_direct__an_unmoved_accept_on_main_names_main_only_in_todays_two_lines` |
| PB-A57 | the direct fixture; main gains `CHANGELOG.md` | `--direct` | exit 0; the lines naming main exactly the integrated line and `main moved: 1 commit since <base>` | U2 rule 5; the base's accept.sh:258, :426 | `test_direct__a_moved_accept_on_main_names_main_only_in_todays_two_lines` |
| PB-A58 | the direct fixture | `--direct --base <the branch's first commit>` | refused `base-not-on-main`; the line exactly `refused: base-not-on-main: --base <id> is not on main (<main>): the range would leave out the branch's commits before it; give the commit the build was cut from` | U2 rule 5; the base's accept.sh:393 | untested: no mutation slot was left to prove a test for it, so it was removed |
| PB-A59 | the direct fixture; main commits its own `list.txt` | `--direct` | refused `range-conflicts`; the line exactly `refused: range-conflicts: <base>..<branch> conflicts with main (<main>): nothing integrated; rebase <branch> onto main first` | U2 rule 12: "the direct form's keeps its own next step"; the base's accept.sh:417 | untested: no mutation slot was left to prove a test for it, so it was removed |
| PB-A60 | the direct project fixture | `--direct --onto=integration/sample` | exit 0; one commit on `integration/sample` parented on `--base`, its old id, with the tip's tree | U2 rule 1 with U1 rule 6 | `test_direct__onto_the_project_branch_lands_one_commit_with_the_tips_tree_on_its_old_id` |
| PB-A61 | as PB-A60 | as PB-A60 | `main` unchanged; the main clone on `main`, clean, files `CHANGELOG.md`, `README.md` | U2 rule 1 with U1 rule 6 | `test_direct__onto_the_project_branch_leaves_main_and_the_main_clone_alone` |
| PB-A62 | as PB-A60 | as PB-A60 | `prs/<slug>/ACCEPTED.json` keys `at, base, branch, gated, moved, onto, sha, tip`; `sha` the branch's new id, `branch` `integration/sample`, `base` and `onto` its old id, `moved` false, `gated` null | U2 rule 1: "writes `<project_dir>/prs/<slug>/ACCEPTED.json` naming the commit"; rule 6 | `test_direct__onto_the_project_branch_writes_the_record_naming_the_commit_and_the_branch` |
| PB-A63 | as PB-A60 | as PB-A60 | a stdout line exactly `integration/sample at the base: <squash> carries the tree of <branch> at <tip>` | U2 rule 1: "prints `integration/sample at the base:`"; D14 | `test_direct__onto_the_project_branch_says_it_is_at_the_base_by_its_name` |
| PB-A64 | as PB-A60 | as PB-A60 | names main in no line | U2 rule 5. **Assumed (Q2)** | `test_direct__onto_the_project_branch_names_main_in_no_line` |
| PB-A65 | the direct project fixture; an untracked `draft.txt` in the main clone | `--direct --onto=integration/sample` | exit 0; one commit on the branch; the draft kept | U2 rule 1 with U1 rule 7 | `test_direct__onto_an_unheld_project_branch_ignores_an_untracked_file_in_the_main_clone` |
| PB-A66 | the direct project fixture | `--onto=` `-x`, `a..b`, `x@{-1}` | refused `onto-invalid`, nothing changed | U2 rule 1 with U1 rule 8; D12 | `test_direct__refused_onto_invalid_for_a_name_the_branch_name_check_refuses` |
| PB-A67 | as PB-A66 | `--onto=integration/missing` | refused `onto-missing`, nothing changed | U2 rule 1 with U1 rule 8 | `test_direct__refused_onto_missing_for_a_branch_no_repository_holds` |
| PB-A68 | as PB-A66 | `--base` the cut (on both branches), no `--onto` | refused `onto-mismatch`, nothing changed | U2 rule 1 with U1 rule 9's first example; D10 | `test_direct__refused_onto_mismatch_when_the_declaring_projects_line_carries_no_onto` |
| PB-A69 | as PB-A66 | `--base` the cut, `--onto=main` | refused `onto-mismatch`, nothing changed | U2 rule 1 with U1 rule 9's second example | `test_direct__refused_onto_mismatch_when_the_line_names_main_over_the_declared_base` |
| PB-A70 | as PB-A66; no declaration | `--onto=integration/sample` | refused `onto-mismatch`, nothing changed | U2 rule 1 with U1 rule 9's third example; D10 (U1's Q10) | `test_direct__refused_onto_mismatch_when_a_project_declaring_none_names_a_branch` |
| PB-A71 | the direct project fixture; the project branch then commits `NEWS.md` | `--direct --onto=integration/sample` | exit 0; a stdout line exactly `integration/sample moved: 1 commit since <base>` | U2 rule 5; D14 | `test_direct__a_moved_project_branch_says_how_far_it_moved_by_its_name` |
| PB-A72 | the direct project fixture; the project branch then commits its own `list.txt` | as PB-A71 | refused `range-conflicts`, nothing changed; the line holds `rebase <branch> onto integration/sample first` and no `follow-up build` | U2 rule 12: "the direct form's keeps its own"; D19; D14 | `test_direct__a_conflict_on_the_project_branch_keeps_the_rebase_step_naming_it` |
| PB-A73 | the direct project fixture | `--onto=integration/sample --base <the build's first commit>` | refused `base-not-on-main`; the line holds `--base <id> is not on integration/sample (<its id>)` | U2 rule 5; D14: codes keep their names (`base-not-on-main`), texts name the branch | `test_direct__base_not_on_the_project_branch_is_refused_base_not_on_main_naming_it` |
| PB-A74 | the direct project fixture; the holder | `--direct --onto=integration/sample` | exit 0; the holder's `HEAD` the new commit, its files the landed tree, its status empty | U2 rule 3; D13. **Assumed (Q7)**: rules 3 and 4 hold in the direct form | `test_direct__onto_a_branch_a_linked_worktree_holds_lands_there_with_a_clean_status` |
| PB-A75 | as PB-A74; an untracked `draft.txt` in the holder | as PB-A74 | refused `onto-dirty`, nothing changed; the draft kept | U2 rule 3. **Assumed (Q7)** | `test_direct__an_untracked_file_in_the_holder_is_refused_onto_dirty` |
| PB-A76 | the direct project fixture; PB-A54's `git` | as PB-A74 | nonzero; `integration/sample` at the other commit; no `ACCEPTED.json` | U2 rule 4. **Assumed (Q7)** | `test_direct__a_target_moved_between_read_and_write_keeps_the_other_commit_and_records_nothing` |

Rule 1's no-declaration case and rule 6's key sets on `main` are the rest of this file: every `--direct` row above
(X1–X11, G8.1–G8.7) passes, with G9.1, G9.2 and X2 carrying `branch` (D15).

Expected at red (predicted; nothing was run): `--direct` with `--onto` is a usage error before this change, so PB-A60–PB-A76
fail on exit 1 where 0 or 2 is expected (PB-A76 on the branch's id). A linked holder dies exit 1 (PB-A46–PB-A53). The
moved project branch prints `main moved:` (PB-A35, PB-A36). No record has `branch` (PB-A34, PB-A40, G9.1, G9.2, X2).
The session conflict text has no follow-up build (PB-A31, PB-A41). Green at red, each owing its kill first:
PB-A24–PB-A30 (today's lines), PB-A32, PB-A33, PB-A37–PB-A39 (U1 already names the target there), PB-A42–PB-A44 (a
main-clone holder lands as today), PB-A54 and PB-A55 (the `update-ref` that lands an unheld target already carries the old id).

## merged_tree.py · `prepare` reads no attribute, and merges onto the branch `--onto` names

    python3 skills/lead/scripts/test_merged_tree.py PrepareAttributeFlagTests PrepareOntoTests PrepareOntoRefusalTests PrepareOntoGatedTests

`prepare --onto=<branch>` merges the tip onto that branch of the main clone, not onto its `HEAD`, and prints the tree
an accept with the same `--onto` lands; it refuses a name the branch-name check refuses or no branch holds, and
leaves no folder. Without `--onto` it is unchanged (M1.1–M2.2). Its merge and checkout carry `no_attributes`'
options, so a `core.attributesFile` in the Owner's global config names no driver or filter there. Source: the
project-branch brief, U2 rules 7, 8 and 11, D16, D23. Rows marked Assumed are the spec writer's defaults (Q8).

Fixture: PB-M1 and PB-M2 run on M1's session fixture, with a scratch global git config naming a
`core.attributesFile`. PB-M3 to PB-M10 run on the accept suite's project fixture (PB-A1's), the main clone on `main`,
after which `integration/sample` gains `NEWS.md`.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| PB-M1 | `notes.txt` edited on both sides (line 3 on main, line 6 on the branch); the global `core.attributesFile` naming `notes.txt merge=binary` | prepare | exit 0; the checkout's `notes.txt` is the eight lines with `line three` and `line six` | U2 rule 11: "a test that fails when `prepare`'s merge runs without the attribute flags"; `no_attributes`: nothing reads attributes from "core.attributesFile" | `test_prepare__merges_past_a_merge_driver_core_attributes_file_names` |
| PB-M2 | main moved; the global `core.attributesFile` naming `text eol=crlf` for `*.txt` and `*.md` | prepare | exit 0; the checkout's `title.txt` and `CHANGELOG.md` hold the tree's bytes, LF only | U2 rule 11 (the checkout is in `merge`, merged_tree.py:141-153); `no_attributes` | `test_prepare__checks_the_merged_tree_out_with_no_filter_core_attributes_file_names` |
| PB-M3 | the project fixture, moved | prepare `--onto=integration/sample` | exit 0; stdout exactly `tree <the test's merge-tree of integration/sample and the tip>`, `onto <integration/sample>`, `tip <tip>` | U2 rule 7: "merges the tip onto that branch ... whatever the main clone has checked out"; M1.1's lines | `test_prepare__onto_the_project_branch_prints_its_merged_tree_its_id_and_the_tip` |
| PB-M4 | as PB-M3 | as PB-M3 | the folder holds `NEWS.md`, `PROJECT.md`, `README.md`, `list.txt`, `title.txt`, and not main's `CHANGELOG.md` | U2 rule 7 | `test_prepare__onto_the_project_branch_checks_out_its_files_and_not_mains` |
| PB-M5 | as PB-M3 | prepare `--onto=integration/sample`, then accept `--onto=integration/sample` | prepare's `tree` line is `integration/sample`'s tree after the accept | U2 rule 7: "prints the tree id accept lands for a line with the same `--onto`"; the invariant of the same words | `test_prepare__onto_the_project_branch_prints_the_tree_accept_onto_it_lands` |
| PB-M6 | as PB-M3 | prepare `--onto=` `-x`, `a..b`, `x@{-1}` | nonzero; stdout empty; no folder | U2 rule 7: "refuses a branch that fails the branch-name check ... and leaves no folder"; D12. **Assumed (Q8)**: no refusal code, nothing on stdout | `test_prepare__onto_a_name_the_branch_name_check_refuses_ends_nonzero_with_no_folder` |
| PB-M7 | as PB-M3 | prepare `--onto=integration/missing` | as PB-M6 | U2 rule 7: "or does not exist". **Assumed (Q8)** | `test_prepare__onto_a_branch_that_does_not_exist_ends_nonzero_with_no_folder` |
| PB-M8 | as PB-M3; a tag `release/sample`, no such branch | prepare `--onto=release/sample` | as PB-M6 | U2 rule 7; the invariant "spelled `refs/heads/<name>`". **Assumed (Q8)** | `test_prepare__onto_a_name_only_a_tag_holds_ends_nonzero_with_no_folder` |
| PB-M9 | as PB-M3 | prepare `--onto=integration/sample`, `record` from its three lines with one passing gate, then accept `--onto=integration/sample` | exit 0; one `gated: yes` line | U2 rule 8: "A merged-tree record made from rule 7's output reads `gated: yes` on that accept" | `test_accept__a_record_made_from_prepare_onto_the_project_branch_reads_gated_yes` |
| PB-M10 | as PB-M3 | prepare with no `--onto`, `record` from its lines, then accept `--onto=integration/sample` | exit 0; one `gated: NO` line | U2 rule 8: "one made without `--onto` while the main clone holds another branch reads `gated: NO`" | `test_accept__a_record_made_from_prepare_without_onto_reads_gated_no` |

Expected at red (predicted; nothing was run): `prepare` takes no `--onto` before this change and exits 1 with its usage, so
PB-M3, PB-M4, PB-M5 and PB-M9 fail on their Then. Green at red, each owing its kill first: PB-M1 and PB-M2 (the flags
exist; these are the owed pins of D23), PB-M6–PB-M8 (the usage refusal also leaves no folder), PB-M10.

## run-roster.py · an accepted session says its commit and the branch it landed on (080 U4)


Roster fixture defaults (`AcceptedCase`): a session folder `sample-001-first` under the scratch sessions root, phase
`done`, every unit done, last written an hour before `NOW`, no events log (so its flags hold `no-event-log`),
`run.json.accepted = {sha: 1a2b3c4d×5, at}` unless the row says otherwise. `ACCEPTED_SHA` = `1a2b3c4d1a2b…` (40 hex),
its first seven `1a2b3c4`; `OTHER_SHA` = `9f8e7d6c×5`. A record is `accept.sh`'s key set
`{sha, at, tip, onto, moved, gated, branch}` (U2 rule 6) at `prs/U1/ACCEPTED.json` unless the row says otherwise.
"Cell" is the table's verdict column. `describe`/`render` are called in-process; `--json` and the FIFO row run the
script with a scratch `$HOME` and `--only sample-001-first`.

| # | Rule | Given | When | Then | Expected value from | Test |
|---|---|---|---|---|---|---|
| 080-R1 | R1 | accepted, no record | `describe` | `verdict` is `done` | D20: "The roster's verdict for a finished session stays `done`" | `AcceptedRowTests.test_describe__keeps_the_verdict_done__when_the_session_is_accepted` |
| 080-R2 | R1 | accepted, no `prs/` | `render` | cell matches `^done · accepted 1a2b3c4( · \|$)`; no `onto` | U4-1: "its roster row says `accepted <first seven of the commit id>`"; placement Assumed Q2 | `…test_render__says_accepted_and_the_first_seven_of_the_commit__when_the_session_is_accepted` |
| 080-R3 | R1 | done, no `accepted` | `render` | cell holds no `accepted` and no `onto` | U4-1: "One with no `accepted` is unchanged" | `…test_render__adds_nothing__when_the_session_is_not_accepted` |
| 080-R4 | R1 | `accepted.sha` each of `1a2b3c` (6), `main`, `1A2B3C4D×5`, 41 hex, `7`, `zz\x1b]0;PWNED\x07` | `render` | cell holds no `accepted`; no unfenced line holds `PWNED` | Invariants: "`run.json.accepted.sha`, which the roster now prints" is held to its shape; form Assumed Q4 | `…test_render__adds_nothing__when_the_accepted_commit_id_is_out_of_shape` |
| 080-R5 | R1 | `accepted.sha` = `1a2b3c4` (7 hex, the shortest the guard writes) | `render` | cell matches `^done · accepted 1a2b3c4( · \|$)` | Assumed Q4 (7 is in shape) | `…test_render__says_accepted__when_the_commit_id_is_seven_characters` |
| 080-R6 | R2 | record in `prs/U1` naming `integration/sample` | `render` | cell matches `^done · accepted 1a2b3c4 · onto integration/sample( · \|$)` | U4-2: "the row adds `onto <branch>`"; placement Assumed Q2 | `AcceptRecordTests.test_render__says_onto_the_branch__when_the_accept_record_names_one` |
| 080-R7 | R2 | `prs/U1` holds only `commit-message.txt`; the record is in `prs/U2` | `render` | cell as R6 | `SECURITY.md:167`: the record is "beside the `--message` file", which may be "any `<session_dir>/prs/<unit>/` folder"; Assumed Q2 | `…test_render__says_onto_the_branch__when_the_record_is_in_another_unit_folder` |
| 080-R8 | R2 | `prs/U1`: record of `OTHER_SHA` naming `team-a/epic_1`; `prs/U2`: record of this accept naming `integration/sample` | `render` | cell as R6 | Assumed Q1 | `…test_render__takes_the_branch_from_this_accepts_record__when_two_unit_folders_hold_one` |
| 080-R9 | R2 | the only record names `OTHER_SHA` and `integration/sample` | `render` | cell says `accepted 1a2b3c4`; no `onto` | Assumed Q1 | `…test_render__adds_no_branch__when_the_record_names_another_commit` |
| 080-R10 | R2 | `prs/U1/ACCEPTED.json` a link to a valid record naming `team-a/epic_1` | `render` | cell says `accepted 1a2b3c4`; no `onto`; no unfenced line holds `team-a/epic_1` | U4-2: "A record that is … a link … adds nothing, and none of its bytes are printed unfenced" | `…test_render__adds_no_branch_and_prints_none_of_it__when_the_record_is_a_link` |
| 080-R11 | R2 | a valid record naming `team-a/epic_1`, padded with spaces to 4097 bytes | `render` | cell says `accepted 1a2b3c4`; no `onto`; `team-a/epic_1` not unfenced | U4-2: "too long … adds nothing"; limit Assumed Q5 | `…test_render__adds_no_branch_and_prints_none_of_it__when_the_record_is_longer_than_4096_bytes` |
| 080-R12 | R2 | the same record naming `integration/sample`, padded to exactly 4096 bytes | `render` | cell as R6 | Assumed Q5 (at the limit is read) | `…test_render__says_onto_the_branch__when_the_record_is_exactly_4096_bytes` |
| 080-R13 | R2 | record text `{"sha": "<ACCEPTED_SHA>", "branch": "team-a/epic_1"` (unterminated) | `render` | cell says `accepted 1a2b3c4`; no `onto`; `team-a/epic_1` not unfenced | U4-2: "not JSON … adds nothing, and none of its bytes are printed unfenced" | `…test_render__adds_no_branch_and_prints_none_of_it__when_the_record_is_not_json` |
| 080-R14 | R2 | record `branch` each of `-x`, `a..b`, `x@{-1}`, `""`, `7`, `integration/sample.lock`, 256 × `a` | `render` | cell still says `accepted 1a2b3c4`; no `onto` | U4-2: "naming a branch that fails the check adds nothing"; D12's check (255 bytes, `UNWRITABLE`, leading `-`, `check-ref-format`); examples from U1 rule 2 | `…test_render__adds_no_branch__when_the_record_names_one_that_fails_the_branch_name_check` |
| 080-R15 | R2 | record `branch` `integration/\x1b]0;PWNED\x07sample` | `render` | cell says `accepted 1a2b3c4`; no `onto`; output holds no `\x1b` or `\x07`; no unfenced line holds `PWNED` | U4-2: "none of its bytes are printed unfenced"; session-inputs: "Fence or strip session text" | `…test_render__prints_no_byte_of_the_branch__when_it_holds_control_bytes` |
| 080-R16 | R2 | `prs/U1/ACCEPTED.json` a FIFO | the roster runs (20 s limit) | exits 0 in time; cell says `accepted 1a2b3c4`, no `onto` | Assumed Q6 | `…test_roster__finishes_and_adds_no_branch__when_the_record_is_a_fifo` |
| 080-R17 | R3 | accepted; record naming `integration/sample` | `--json` | the row's `(verdict, accepted_sha, accepted_branch)` = `("done", ACCEPTED_SHA, "integration/sample")` | U4-3: "`--json` carries the commit id and the branch as two keys … `verdict` is unchanged"; names Assumed Q3 | `AcceptedJsonTests.test_json__carries_the_commit_and_the_branch__when_the_session_is_accepted` |
| 080-R18 | R3 | no `accepted`; a record naming `integration/sample` | `--json` | `("done", None, None)` | U4-3: "`null` when absent"; D20: "An accepted one adds …"; names Assumed Q3 | `…test_json__carries_nulls__when_the_session_is_not_accepted` |
| 080-R19 | R3 | accepted; no record | `--json` | `("done", ACCEPTED_SHA, None)` | U4-3: "`null` when absent"; names Assumed Q3 | `…test_json__carries_a_null_branch__when_there_is_no_accept_record` |
| 080-R20 | R1 | done, not accepted, a record naming `integration/sample`; one `--since` tick; then `run.json.accepted` written | the next `--since` tick | the row prints, its cell `done · accepted 1a2b3c4 · onto integration/sample` | U4-1 and D20: the row says the accept; the Lead reads the roster through `--since` (`skills/lead/SKILL.md`), where an unprinted row is unseen. Added at the unit gate (Spec dispute Q13) | `AcceptedSinceTests.test_since__prints_the_row__when_the_session_is_accepted_between_ticks` |

Assumed (no answer in the contract):
- Q1 — of the records in `prs/*/`, only one whose `sha` equals `run.json.accepted.sha` gives the branch; none, or two
  naming different branches, adds nothing.
- Q2 — the words go in the verdict cell after `done`, before any flag: `done · accepted 1a2b3c4 · onto integration/sample`.
- Q3 — `--json` keys `accepted_sha` (the full id) and `accepted_branch`; `onto` already names the target's old id in
  `ACCEPTED.json`.
- Q4 — `run.json.accepted.sha` is printed only when it is 7–40 lowercase hex.
- Q5 — a record over 4096 bytes is too long; exactly 4096 is read. Q6 — a FIFO is never waited on.

## accept.sh · a stacked unit merges from the tip it was cut from, once that tip has landed

    python3 skills/lead/scripts/test_accept.py StackedSessionTests StackedCrossCheckTests DirectStackedTests

A stacked unit is cut from its predecessor's reviewed tip before that predecessor is accepted. Once the predecessor's
squash is on the target, the target is no ancestor of the stacked unit's tip, and a merge from the cut puts the
predecessor's changes on both sides. On a moved target the session form merges from the **derived base**: the newest
commit of the tip's own history (the tip included, in `git log --topo-order`) whose tree is the tree of a commit the
target gained, which is its **proving commit**. `run.json`'s `base_sha` is only compared with it, never used as a
base: a disagreement is refused `base-mismatch` with nothing written. The direct form accepts a `--base` off the
target when its tree is the tree of a commit the target gained, and merges from `--base` as before. "The cut" is
`git merge-base <target> <tip>`.

Fixture (`StackedCase`, `DirectStackedTests`): the predecessor P is the suite's branch's two commits (`title.txt`,
`list.txt`), cut from main; it lands as a `commit-tree` of P's tip's tree parented on main, main fast-forwarded to it
(`given_landed`). The unit's own commit rewrites `list.txt`, the file P added, so a merge from the cut conflicts.
`given_session` now writes `base_sha` as main's merge base with the branch, the commit it was cut from.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| SB1 | P landed as main's head; `base_sha` P's tip | accept | exit 0; the squash's parent is the landed commit and its tree the session tip's; one `base: ` line holding P's tip and the landed commit; `patch-id: same`; `main moved: 1 commit since <the cut>` | the base is derived from git; the output names the base used and its proving commit, counts from the cut and compares the patch-id from the base used | `test_accept__a_session_on_a_landed_predecessor_lands_its_own_tree_from_the_predecessors_tip` |
| SB2 | SB1, then main gains `CHANGELOG.md` | accept | exit 0; main's names plus the session's own `list.txt` text; `patch-id: same`; `main moved: 2 commits since <the cut>` | the base is derived from git; the target's later commits are kept | `test_accept__a_session_on_a_landed_predecessor_keeps_a_later_main_commit` |
| SB3 | P1 landed, then P2 (cut from P1's tip, rewriting `list.txt`) landed; the session on P2's tip, `base_sha` P2's tip | accept | exit 0; the `base: ` line holds P2's tip, not P1's; the squash's tree is the session tip's | "newest" is the first match in `git log --topo-order` from the tip | `test_accept__a_session_on_two_landed_predecessors_merges_from_the_newer` |
| SB4 | main commits the session's `title.txt` identically; `base_sha` the cut | accept | `refused: base-mismatch:`, exit 2, nothing changed; stderr holds the derived commit and `base_sha` | the recorded base is only compared: a derived base it does not name is refused | `test_accept__a_derived_base_base_sha_does_not_name_is_refused_naming_both` |
| SB5 | P never landed; main gains `CHANGELOG.md`; `base_sha` P's tip | accept | `refused: base-mismatch:`, exit 2, nothing changed; stderr says the earlier unit is accepted first | no derived base and a recorded base off the target is refused; the text names the route out | `test_accept__a_base_sha_off_main_with_no_landed_predecessor_is_refused_saying_it_lands_first` |
| SB6 | main gains `CHANGELOG.md` and `base_sha` absent, 40 zeros, or an escape byte and `STAND-IN`; or SB1's stack with `base_sha` the first seven characters of P's tip | accept | each `refused: base-mismatch:`, exit 2, nothing changed; the `STAND-IN` string and the seven characters in neither stdout nor stderr | a recorded base missing or not a full commit id is refused before the comparison with a derived base and never printed; a full id naming no commit is no ancestor of the target | `test_accept__a_base_sha_missing_malformed_or_naming_no_commit_is_refused_and_never_printed` |
| SB7 | SB1's stack, then main rewrites `list.txt` with other text | accept | `refused: range-conflicts:`, not `base-mismatch`, exit 2, nothing changed | a conflict in the session's own range is refused as before | `test_accept__a_session_on_a_landed_predecessor_still_refuses_a_conflict_in_its_own_range` |
| SB8 | main at the cut; `run.json` has no `base_sha` | accept | exit 0; `tree-identical: yes`; no `base: ` line | an unmoved target reads no base and prints today's lines | `test_accept__an_unmoved_main_never_reads_base_sha` |
| SB9 | main commits the session tip's `title.txt` and `list.txt` identically; `base_sha` the cut | accept | `refused: base-mismatch:`, exit 2, nothing changed; stderr holds main's commit | a derived base that is the tip itself means nothing is left to integrate: refused whatever `base_sha` says, naming the proving commit | `test_accept__a_session_whose_own_tree_main_already_has_is_refused_naming_that_commit` |
| SB10 | main gains `CHANGELOG.md`; `base_sha` the cut | accept | exit 0; no `base: ` line; `main moved: 1 commit since <the cut>` | with no derived base and a recorded base on the target, the merge and the output are today's | `test_accept__a_session_cut_from_main_lands_as_today_with_no_base_line` |
| SB11 | P landed as main's head; the build cut from P's tip; `--base` P's tip | `--direct` | exit 0; the squash's tree is the tip's; one `base: ` line holding `--base` and the landed commit; `main moved: 1 commit since <the cut>`; `patch-id: same`; `ACCEPTED.json`'s keys the unstacked build's, `base` `--base` | a `--base` off the target whose tree the target gained is accepted and merged from; `ACCEPTED.json` gains no key | `test_direct__a_build_on_a_landed_predecessor_lands_its_tree_from_its_base` |
| SB12 | SB11, then main gains `CHANGELOG.md` | `--direct` | exit 0; main's names plus the build's own `list.txt` text; `patch-id: same` | as SB11 | `test_direct__a_build_on_a_landed_predecessor_keeps_a_later_main_commit` |
| SB13 | `--base` P's tip; P never landed; main gains `CHANGELOG.md` | `--direct` | `refused: base-not-on-main:`, exit 2, nothing changed | no match keeps the refusal and its text | `test_direct__a_base_off_main_whose_tree_main_never_had_is_still_refused` |
| SB14 | P landed; the build has two commits of its own on P's tip; `--base` the build's own first commit | `--direct` | `refused: base-not-on-main:`, exit 2, nothing changed | only a `--base` whose own tree the target gained is accepted: an older match would leave the build's first commit out of the range | `test_direct__a_base_after_the_landed_predecessor_is_still_refused` |

Changed by this section: MV3 (a recorded base off a moved main is now refused, the same purpose: a session cannot
choose what the merge drops) and MV11's fixture (main commits `NEWS.md` with the title, so no tree matches).

## accept.sh · a stack survives other landings: each accept records its own in a landing ref

    python3 skills/lead/scripts/test_accept.py LandingRefWriteTests LandingRefReadTests LandingRefIgnoredTests DirectLandingRefTests

A tree match misses a predecessor accepted after the target gained changes its tip lacks: that squash holds those
changes too, so its tree is not the tip's. So each accept that lands writes a **landing ref** in the main clone,
`refs/robowright/accepted/<tip>`, named for the full id of the reviewed tip and pointing at the squash.

- **The two proofs.** The derived base is the newest commit of the tip's own history with a proof. At each commit a
  usable landing ref named for it is tried first, then the tree match above. The proving commit is the ref's value, or
  the commit whose tree matched.
- **Usable.** What follows `refs/robowright/accepted/` is a full commit id and nothing else, the ref is not symbolic,
  and its value is the id of a commit the target has and the tip lacks. Any other ref there is ignored, and the
  read prints neither its name nor its value. git's own warnings elsewhere can name one whose object is missing.
- **The write** comes after the target moves and before the records. It replaces a ref of that name and follows no
  symbolic ref. When it fails, one stderr line starting `landing ref: NOT written` holds the line that writes it; the
  records are written and the exit code is what it would have been.
- The refs are read only where a base is derived: a moved target in the session form, a `--base` off the target in the
  direct form.

Fixture: as the section above, with the predecessor P landed **as a merge** where a row says so: main gains
`CHANGELOG.md`, then a commit whose tree is P's tip merged onto that main (`given_landed_as_a_merge`), so no commit on
main carries P's tip's tree. **P's landing ref** is written by the test's own `git update-ref`, pointing at that commit
unless the row says otherwise.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| RF1 | main at the cut | accept | exit 0; `refs/robowright/accepted/<tip>` is main's new head; one stdout line starting `landing ref: `, directly after `integrated:`, holding the ref's name and that id and not the target's name; `tree-identical: yes` | each accept that lands writes the ref, named for the reviewed tip and pointing at its squash, and says so in one line | `test_accept__an_accept_on_an_unmoved_main_writes_the_landing_ref_and_says_so` |
| RF2 | main gains `CHANGELOG.md` after the cut | accept | exit 0; the ref is main's new head; one `landing ref: ` line | the ref is written whether or not the target moved | `test_accept__a_merging_accept_writes_the_landing_ref` |
| RF3 | main at `--base`; then a main that gained `CHANGELOG.md` | `--direct` | each exit 0; the ref named for the build's tip is main's new head; one `landing ref: ` line as in RF1 | both forms write the ref | `test_direct__writes_the_landing_ref_whether_main_moved_or_not` |
| RF4 | P landed as a merge, with P's landing ref; `base_sha` P's tip | accept | exit 0; the squash changes `list.txt` alone; main keeps `CHANGELOG.md`; one line starting `base: <P's tip>: ` that holds the merge commit, says a landing ref records it and not `has its tree at`; `patch-id: same` | a landing ref proves a landing no tree match can, and the output names the proof used | `test_accept__a_session_whose_predecessor_landed_as_a_merge_lands_only_its_own_change` |
| RF5 | P landed with its tip's tree, no ref | accept; `--direct` | exit 0; the `base: ` line is the tree match's, byte for byte | a landing with no ref is proven, and printed, as before | `test_accept__a_tree_match_with_no_landing_ref_prints_the_line_it_always_did`, `test_direct__a_tree_match_with_no_landing_ref_prints_the_line_it_always_did` |
| RF6 | P1 landed as a merge, with its ref; then P2, cut from P1's tip, landed with its tip's tree, no ref; `base_sha` P2's tip | accept | exit 0; the `base: ` line is P2's tree match | the newest commit with either proof is the base | `test_accept__a_newer_tree_match_wins_over_an_older_landing_ref` |
| RF7 | P landed as a merge; P's landing ref points at a commit main lacks, at the cut, at a tree, is symbolic to `refs/heads/main`, or its file holds no id; `base_sha` P's tip | accept, for each | `refused: base-mismatch:`, exit 2, nothing changed; both streams as with no ref, neither holding `refs/robowright` | a ref whose value is no target-only commit, or that is symbolic, is ignored and never printed | `test_accept__a_landing_ref_whose_value_is_no_commit_main_gained_is_ignored` |
| RF8 | P landed as a merge; refs pointing at the merge commit named by seven characters of P's tip, by P's tip and an `x`, and by a full id that is no commit of the branch; `base_sha` P's tip | accept | as RF7 | a ref proves only the landing of the commit its name is the full id of | `test_accept__a_landing_ref_not_named_for_a_commit_of_the_tip_is_ignored` |
| RF9 | the session's own tip landed as a merge, with its ref; `run.json.accepted` unset; `base_sha` the cut | accept | `refused: base-mismatch:`, exit 2, nothing changed; stderr holds the ref's value and not the cut | a tip whose own landing is recorded has nothing left to integrate: the refusal names that squash | `test_accept__a_session_whose_own_landing_is_recorded_is_refused_naming_that_squash` |
| RF10 | RF4 with `base_sha` the cut | accept | `refused: base-mismatch:`, exit 2, nothing changed; stderr holds P's tip and the cut | the recorded base is compared with the derived one whichever proof derived it | `test_accept__a_recorded_base_base_sha_does_not_name_is_refused_naming_both` |
| RF11 | P landed as a merge, with its ref; the build cut from P's tip; `--base` P's tip | `--direct` | exit 0; the squash changes `list.txt` alone; a `base: ` line as RF4's, holding `--base`; `ACCEPTED.json`'s keys the unstacked build's | a `--base` off the target with a usable landing ref is accepted and merged from; `ACCEPTED.json` gains no key | `test_direct__a_build_whose_predecessor_landed_as_a_merge_lands_only_its_own_change` |
| RF12 | RF11, the build with two commits of its own, `--base` its own first | `--direct` | `refused: base-not-on-main:`, exit 2, nothing changed | only `--base`'s own landing ref counts | `test_direct__a_base_after_the_recorded_predecessor_is_still_refused` |
| RF13 | a ref at `refs/robowright/accepted/<tip>/x`, so the write cannot succeed | accept | exit 0; main at the squash; `run.json.accepted` and `ACCEPTED.json` name it; no `landing ref: ` line on stdout; one stderr line starting `landing ref: NOT written` that holds `update-ref`, the ref's name and the squash | a failed write is reported with the line that repairs it, and stops nothing | `test_accept__a_landing_ref_that_cannot_be_written_is_reported_and_the_records_are_still_written` |
| RF14 | as RF13 | `--direct` | as RF13, with `ACCEPTED.json` | as RF13 | `test_direct__a_landing_ref_that_cannot_be_written_is_reported_and_the_record_is_still_written` |
| RF15 | accepted; main put back to `--base`, `ACCEPTED.json` removed | `--direct` again, with another message | exit 0; the ref is the second squash | the write replaces a ref of that name | `test_direct__a_build_accepted_again_moves_its_landing_ref_to_the_new_squash` |
| RF16 | the landing ref's name held by a symbolic ref to a branch `other` | accept | exit 0; `other` keeps its id; the ref is not symbolic and is main's new head | the write follows no symbolic ref | `test_accept__a_symbolic_ref_at_the_landing_refs_name_is_replaced_and_not_followed` |
| RF17 | P landed with its tip's tree, and P's landing ref points at that commit; `base_sha` P's tip | accept | exit 0; the `base: ` line has the landing ref's wording | where one commit has both proofs, the ref is the one named | `test_accept__a_landing_ref_is_the_proof_named_when_the_tree_matches_too` |

## accept.sh · `--land` puts a project branch on the base ref as one squash, gated

    python3 skills/lead/scripts/test_accept.py LandSquashTests LandGateTests LandGateListTests LandConflictTests LandDeclarationTests LandLineTests LandNamesTests LandSpellingTests LandRepoTests LandTipTests LandNothingTests LandRecordTests LandMessageTests LandPlaceTests LandOutputTests LandLandingRefTests LandOrderTests SessionFormUsageTests DirectFormUsageTests
    python3 skills/lead/scripts/test_merged_tree.py GatedGateListTests GatedAsTodayTests PreparedLandTests

A **land** puts a project branch on the repository's base ref. It is accept.sh's third form:
`--land=squash|branch [-S] --repo=<main clone> --from=<project branch> --onto=<base ref's branch> --tip <commit>
--gates=<names> [--message <file>] <project_dir> <slug>`. These rows are the squash's.

- **The line names everything.** The source is `--from`, the target `--onto`, and neither is read from a file or a
  checkout. The project's declared base is compared with `--from`, and can only stop the land.
- **The gate is required.** `MERGED-TREE.json` in `<project_dir>/prs/<slug>/` must name the landed tree, the target's id
  and the tip, and hold exactly the gates `--gates` lists, once each and all passing. A unit's accept only reports
  its record; a land refuses without one.
- **A refusal** is exit 2 with one `refused: <code>: ` line on stderr. "Nothing changed" is every ref of the main clone,
  its `HEAD` and status, and every file of the project folder, `robowright.json` included.
- **The order of the checks**: `--tip`, the shape, `--gates`, `--from`, `--onto`, `<slug>`; the message's place and bytes;
  `--repo`, the declaration, the two branches, the tip, nothing to land, an earlier land, the record's folder, the
  clean check; the message's content, the merge, and last the gate.
- **The land record** is `LANDED.json` in the same folder. A land writes no other project file and no landing ref.

Fixture ("the land fixture"): the suite's main clone on `main`, unmoved; `integration/sample` two commits (`PROJECT.md`,
`NEWS.md`) past it, declared by project `sample` and checked out nowhere; an empty `prs/sample-land/`. "Gated" is a
`MERGED-TREE.json` there for the land run now, with `build` and `suite` passing, and the line's `--gates=build,suite`.
"The land's usage line" starts `usage: accept.sh --land=squash|branch` and names each of its options.

LD47, LD48, LD54 and LD55 pin behavior from before the land: green before the code, each owes its kill. Rows marked
Assumed are the spec writer's defaults:

- Q1: a conflict's text holds the literal words `nothing … landed` and `resolve`.
- Q2: a wrong count of positionals is the land's usage error.
- Q3: an empty `--from=` is a name out of shape, not a missing option.
- Q4: a line with both names out of shape is refused for `--from`.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| LD1 | the land fixture, gated; a message file with a `#` line | land | exit 0; `main` gains one commit, its one parent `main`'s old id, its tree the project branch tip's, its message the file's without the `#` line; the project branch keeps its id | a squash is one new commit on the target carrying the landed tree, with the reviewed message | `test_land__a_squash_on_an_unmoved_main_adds_one_commit_with_the_project_branchs_tree` |
| LD2 | as LD1 | land | every ref but `main` is what it was; the main clone, on `main`, holds the landed files with a clean status | a land moves one ref, the target's branch, in the checkout that holds it | `test_land__moves_only_main_and_the_main_clones_files_follow` |
| LD3 | `main` gained `CHANGELOG.md`; gated | land | the new commit's one parent is that `main`; its tree holds `CHANGELOG.md`; it changes `NEWS.md` and `PROJECT.md` alone | on a moved target the landed tree is the tip merged onto the target | `test_land__a_squash_on_a_moved_main_keeps_mains_file_and_adds_the_project_branchs_changes` |
| LD4 | `--gates=build,suite` and, in turn: no record; one naming another tree, another target id, another tip; `suite` failed; `suite` not run; only `build`; `sweep` as well; `suite` twice; a marker in every gate's line | land, for each | `refused: land-ungated:`, exit 2, nothing changed; the marker on neither stream | a land needs a record of the landed tree, the target's id and the tip, holding exactly the line's gates, each passing; a refusal prints none of the record | `test_land__refused_land_ungated_unless_the_record_gates_this_land` |
| LD5 | the record is a link to a good one, a FIFO, or a good one cut short | land, for each | as LD4, within the timeout | the record is session text: no link is followed and no FIFO waited on | `test_land__refused_land_ungated_when_the_record_is_a_link_a_fifo_or_not_json` |
| LD6 | `main` gained `CHANGELOG.md`; the record names the project branch tip's own tree | land | `refused: land-ungated:`, exit 2, nothing changed | the gates must have run on the tree that lands, not on the branch alone | `test_land__refused_land_ungated_on_a_moved_main_when_the_record_names_the_project_branchs_own_tree` |
| LD7 | `--gates=suite,build`; the record lists `build` then `suite`, both passing | land | exit 0; `main` gains one commit; `LANDED.json`'s `gates` is `suite`, `build` | the order of the gates does not matter, and the land record keeps the line's | `test_land__lands_when_the_record_lists_the_lines_gates_in_another_order` |
| LD8 | no `--gates`; an empty one; a repeated name; nine names; a capital, an empty name, a trailing comma, a space, a newline, a leading `-`, 41 characters; no message file, and no repository at `--repo` | land, for each | `refused: gates-invalid:`, exit 2, nothing changed | `--gates` is one to eight distinct gate names, checked before anything is read | `test_land__refused_gates_invalid_for_a_missing_or_misshapen_gate_list` |
| LD9 | eight distinct names, one of 40 characters; the record holds them all | land | exit 0; `main` gains one commit | the limits themselves are allowed | `test_land__takes_eight_gates_one_of_them_forty_characters_long` |
| LD10 | `main` has its own `PROJECT.md`; no record | land | `refused: range-conflicts:`, exit 2, nothing changed; the line holds both branch names, `nothing … landed` and `resolve`, and neither `rebase` nor `follow-up build` | a conflict writes nothing, and is the Owner's to resolve on the project branch. Assumed (Q1): those literal words | `test_land__a_conflict_is_refused_naming_both_branches_and_where_to_resolve_it` |
| LD11 | another project names the main clone too; `sample` declares no base; `release/sample`, a branch too; `a..b`; or its `robowright.json` is a link | land, for each | `refused: from-mismatch:`, exit 2, nothing changed; the line holds the project folder, and `release/sample` where that is declared | the declaration is compared with `--from`: it can stop a land and never redirect it | `test_land__refused_from_mismatch_unless_the_project_declares_the_lines_branch` |
| LD12 | `--land=`, `--land=fast`, a bare `--land` | land, for each | `refused: land-shape:`, exit 2, nothing changed; the line names `squash` and `branch` | the shape is required and has no default | `test_land__refused_land_shape_unless_the_line_names_squash_or_branch` |
| LD13 | a good line with `--direct`, or with `--base` | land, for each | exit 1; one land usage line and nothing of the other forms'; nothing changed | the forms do not mix | `test_land__with_direct_or_base_is_the_lands_usage_error` |
| LD14 | a good line without `--repo`, `--from` or `--onto` | land, for each | as LD13 | the line names its clone, its source and its target; none is inferred | `test_land__without_repo_from_or_onto_is_the_lands_usage_error` |
| LD15 | a good line without `<slug>`, or with a third positional | land, for each | as LD13 | Assumed (Q2): as the other two forms treat a wrong count | `test_land__with_one_or_three_positionals_is_the_lands_usage_error` |
| LD16 | `--from=` `-x`, `a..b`, `x@{-1}`, empty | land, for each | `refused: from-invalid:`, exit 2, nothing changed; the line holds `--from` and not `--onto` | `--from` is held to the branch-name check under a code of its own. Assumed (Q3) for the empty value | `test_land__refused_from_invalid_for_a_name_the_branch_name_check_refuses` |
| LD17 | declared and named: `integration/missing`; then `release/sample`, which only a tag has | land, for each | `refused: from-missing:`, exit 2, nothing changed | the source is a branch of the main clone | `test_land__refused_from_missing_for_a_declared_branch_the_main_clone_does_not_have` |
| LD18 | `--onto=integration/sample`, the same as `--from` | land | `refused: same-branch:`, exit 2, nothing changed | a branch does not land on itself | `test_land__refused_same_branch_when_from_is_onto` |
| LD19 | `--onto=` `a..b`, `-x`, empty; `integration/missing`; `release/sample`, which only a tag has | land, for each | `refused: onto-invalid:` for the first three, `refused: onto-missing:` for the others; exit 2, nothing changed | `--onto` is held to the check an accept's is | `test_land__refused_onto_invalid_or_onto_missing_as_an_accept_is` |
| LD20 | a second configured repository alone has `release/next`; `--onto=release/next`; then `--from=release/next`, declared | land, for each | `refused: onto-missing:`, then `refused: from-missing:`; exit 2, nothing changed | both branches are the main clone's own | `test_land__refused_when_only_another_configured_repository_has_the_branch` |
| LD21 | `--repo` a linked worktree of the main clone; gated | land | `refused: repo-not-main-clone:`, exit 2, nothing changed | `--repo` is a configured repository's main clone | `test_land__refused_repo_not_main_clone_for_a_linked_worktree` |
| LD22 | `--repo` a clone no configuration lists | land | `refused: worktree-unlisted:`, the line `owner_git.py worktree` prints for that path; exit 2, nothing changed | what `owner_git.py` refuses is refused in its words | `test_land__a_repository_nothing_configures_is_refused_by_owner_gits_own_line` |
| LD23 | the project branch gained a commit after the line was composed | land | `refused: tip-moved:`, exit 2, nothing changed | a land integrates the commit the line names, or nothing | `test_land__refused_tip_moved_when_the_project_branch_gained_a_commit` |
| LD24 | no `--tip`; 39 characters; a branch name; `HEAD` | land, for each | `refused: tip-missing:`, then `refused: tip-invalid:`; exit 2, nothing changed | `--tip` is a full commit id, as an accept's is | `test_land__refused_without_a_full_commit_id_as_the_tip` |
| LD25 | `main` at the project branch's tip; then one commit past it; gated | land, for each | `refused: nothing-to-land:`, exit 2, nothing changed | a tip the target holds has landed | `test_land__refused_nothing_to_land_when_main_holds_the_tip` |
| LD26 | `main` has the project branch's changes in a commit of its own; gated | land | as LD25 | a land that leaves the target's tree as it is makes no commit | `test_land__refused_nothing_to_land_when_the_landed_tree_is_mains_own` |
| LD27 | as LD1 | land | `LANDED.json` holds exactly `sha` (the new commit), `at` with an offset, `tip`, `onto` (`main`'s old id), `branch` `main`, `from`, `shape` `squash`, `moved` false, `gates`, `commits` (the project branch's two, newest first); no other project file changes, `robowright.json` included | the land record says what landed without git's help, and is the one project file a land writes | `test_land__writes_the_land_record_and_no_other_project_file` |
| LD28 | `main` gained `CHANGELOG.md`; gated | land | `sha` the new commit, `onto` that `main`, `moved` true, `commits` the project branch's two alone | `onto` is the target's id before the land; `commits` is what the target lacked | `test_land__a_moved_main_is_recorded_as_moved_with_only_the_project_branchs_commits` |
| LD29 | landed; then `main` put back at its old id | land again, for each | `refused: already-landed:`, exit 2, nothing changed | a slug lands once | `test_land__a_second_land_with_the_same_slug_is_refused_even_with_main_put_back` |
| LD30 | `prs/<slug>/` a link to a folder holding a good message and record; then no such folder; `--message` in it | land, for each | `refused: message-unreadable:`, exit 2, nothing changed, nothing written through the link | the land's folder is read and written without following a link, checked before the target moves | `test_land__refused_message_unreadable_when_the_lands_folder_is_a_link_or_missing` |
| LD31 | `prs/<slug>/` read-only, so the record's write fails after `main` moved; gated | land; then the line it printed | exit 1; `main` at the new commit; stderr holds that commit and `Write it with: ` a line that writes a whole `LANDED.json` | a landing that could not be recorded says so, with the line that records it | `test_land__a_record_that_cannot_be_written_after_main_moved_ends_1_with_the_line_that_writes_it` |
| LD32 | no `--message`; gated | land | `refused: message-missing:`, exit 2, nothing changed | a squash makes a commit, so it needs a message | `test_land__a_squash_with_no_message_is_refused_message_missing` |
| LD33 | a message beside `prs/`, in another land's folder, a folder too deep, outside the project, or spelled with `..` | land, for each | `refused: message-outside:`, exit 2, nothing changed, its text on neither stream | the message sits directly in the land's own folder | `test_land__refused_message_outside_for_a_file_not_directly_in_the_lands_folder` |
| LD34 | the message missing, a link to a file outside, or a FIFO | land, for each | `refused: message-unreadable:`, exit 2, nothing changed, the link's target on neither stream | the message is read as a direct build's is | `test_land__refused_message_unreadable_for_a_missing_file_a_link_or_a_fifo` |
| LD35 | a message of `#` lines alone; git's default squash subject | land, for each | `refused: message-empty:`, `refused: message-git-default:`; exit 2, nothing changed | as LD34 | `test_land__refused_for_a_message_of_comments_alone_or_gits_default_subject` |
| LD36 | `<slug>` `a/b`, `..`, `a b`, `sample.lock`, empty | land, for each | `refused: slug-invalid:`, exit 2, nothing changed | `<slug>` is one name, as a direct build's is | `test_land__refused_slug_invalid_for_a_slug_that_is_not_one_name` |
| LD37 | the main clone's own copy of `accept.sh`; gated | land with that copy | `refused: accept-in-target:`, exit 2, nothing changed; the line names the installed path | a land never runs from the repository it moves | `test_land__an_accept_sh_inside_the_main_clone_is_refused` |
| LD38 | the main clone, on `main`, with an untracked file; then an edited tracked one; gated | land, for each | `refused: main-dirty:`, exit 2, nothing changed | the target moves only over a clean checkout | `test_land__a_dirty_main_clone_holding_main_is_refused` |
| LD39 | as LD1 | land | stdout, in this order: the message as accept shows it; one `landed: <sha> on main in <main clone>` line that holds the project branch and its tip; one `gated: yes: ` line that holds the record's path and both gates; `recorded: <LANDED.json>`. No `main moved:`, and no line starting `integrated:`, `landing ref:`, `teardown` or `patch-id:` | the Owner reads what landed, on which gates, and where it is recorded, and none of an accept's lines | `test_land__prints_the_message_then_what_landed_that_it_was_gated_and_where_it_is_recorded` |
| LD40 | `main` gained two commits; gated | land | as LD39, with `main moved: 2 commits since <cut>` after `landed:` and before `gated: yes: ` | on a moved target the land says how far it moved, and leaves the tree's check to the gate record | `test_land__on_a_moved_main_says_how_far_it_moved_between_the_landed_and_gated_lines` |
| LD41 | a landing ref for the project branch's first commit; no record, then a good one | land, for each | refused, then landed; `for-each-ref refs/robowright/` prints the same after each | a land writes, reads and deletes no landing ref | `test_land__landing_refs_are_the_same_after_a_refused_land_and_after_a_land` |
| LD42 | every check broken, then repaired one at a time | land, for each | refused, in turn: `tip-missing`, `land-shape`, `gates-invalid`, `from-invalid`, `onto-invalid`, `slug-invalid`, `message-outside`, `message-unreadable`, `repo-not-main-clone`, `from-mismatch`; nothing changed | the line is checked, then the message, then the repository, then the declaration. Assumed (Q4): `--from` before `--onto` | `test_land__the_line_is_checked_then_the_message_then_the_repository_then_the_declaration` |
| LD43 | `--from=integration/missing`, neither declared nor there | land | `refused: from-mismatch:`, exit 2, nothing changed | the declaration comes before the branches | `test_land__the_declaration_is_compared_before_the_branch_is_looked_for` |
| LD44 | `main` at the project branch's tip, and a `LANDED.json`; `--tip` one commit back; then the right one | land, for each | `refused: tip-moved:`, then `refused: nothing-to-land:`; exit 2, nothing changed | the tip, then nothing to land, then an earlier land | `test_land__the_tip_then_nothing_to_land_are_checked_before_an_earlier_land_record` |
| LD45 | a `LANDED.json`, a dirty main clone, a message of comments and a conflict, with no gate record; each removed in turn | land, for each | refused, in turn: `already-landed`, `main-dirty`, `message-empty`, `range-conflicts`; nothing changed | an earlier land, the clean check, the message's content, the merge, and last the gate | `test_land__the_land_record_then_the_clean_check_then_the_message_then_the_merge_come_before_the_gate` |
| LD46 | as LD26, with no gate record | land | `refused: nothing-to-land:`, exit 2, nothing changed | the gate is checked last | `test_land__a_landed_tree_that_is_mains_own_is_refused_before_the_gate` |
| LD47 | a session line with no session folder; a good one with `--gates=`, `--repo=` or `--from=` added | accept, for each | exit 1, nothing on stdout, stderr exactly the usage line of the two accept forms; nothing changed | the land has a usage line of its own, and the other forms keep theirs | `test_accept__a_session_line_out_of_form_prints_the_usage_line_it_always_did` |
| LD48 | a direct line with no `--base`; a good one with `--gates=`, `--repo=` or `--from=` added | `--direct`, for each | as LD47 | as LD47 | `test_direct__a_direct_line_out_of_form_prints_the_usage_line_it_always_did` |
| LD49 | a record of `build` then `suite` | `gated --gates=build,suite`, and `suite,build` | `yes` | the record holds each listed name once and no other, in any order | `test_gated__a_record_holding_exactly_the_listed_gates_prints_yes_in_any_order` |
| LD50 | a record of `build`; of `build`, `suite`, `sweep`; of `build`, `suite`, `suite`; of `build`, `build` | `gated --gates=build,suite`, for each | `no` | as LD49 | `test_gated__a_record_missing_a_listed_gate_or_holding_another_or_one_twice_prints_no` |
| LD51 | both listed gates there, with `suite` failed or not run; or another tree, target or tip asked for | `gated --gates=build,suite`, for each | `no` | the list is asked for as well as the ids and the passes, never instead | `test_gated__the_listed_gates_do_not_stand_in_for_a_pass_or_the_ids` |
| LD52 | a record of `build`; `--gates` empty, `build` twice, nine names, a capital, an empty name, a newline, 41 characters | `gated`, for each | `no` | a value out of shape is never a match | `test_gated__a_gate_list_out_of_shape_prints_no` |
| LD53 | a record of eight gates, one name of 40 characters | `gated` with those eight | `yes` | the limits themselves are allowed | `test_gated__takes_eight_names_one_of_them_forty_characters_long` |
| LD54 | a record of `build`; of `build` twice; of `build` and a failed `suite` | `gated` with no `--gates`, for each | `yes`, `yes`, `no` | without the option nothing changes | `test_gated__without_a_gate_list_any_passing_record_still_prints_yes` |
| LD55 | `build` given twice | `record` | exit 0; both written | the writer does not change | `test_record__still_writes_a_gate_named_twice` |
| LD56 | `notes.txt` edited on both sides, and a `.gitattributes` on `main` naming the binary merge driver for it | `prepare --onto=main`, `record`, land | exit 0; `main`'s tree is the one `prepare` printed, with both edits | the tree that lands is the tree the gates ran on, merged under the same attribute flags | `test_land__lands_the_tree_prepare_checked_out_past_a_merge_driver` |
| LD57 | `README.md` edited in the main clone; a disk that ignores letter case | `--onto=Main`; a declared `--from=Integration/Sample` | `refused: onto-missing:`, `refused: from-missing:`, nothing changed | an `--onto` or a `--from` the main clone has no branch for is refused, and a disk that reads two spellings as one file does not make one | `test_land__refused_when_from_or_onto_is_a_branchs_name_in_another_letter_case` |
| LD58 | the same disk; the main clone's `HEAD` names `refs/heads/Main` | land | exit 1, stderr naming the main clone, nothing changed | the target moves in the checkout that holds it, never under one | `test_land__stops_when_a_checkout_holds_the_target_under_another_letter_case` |
| LD59 | the same disk; packed branches `main` and `Main` | the main clone on `Main`, `--onto=main`; then on `main` with an edited `README.md`, `--onto=Main` | exit 1 each time, stderr naming the main clone, nothing changed | as LD58: two branch names one file holds are one branch to the checkout | `test_land__stops_when_a_checkout_holds_a_second_branch_that_differs_only_by_letter_case` |
| LD60 | `refs/heads/trunk` a symbolic ref to `main`; `README.md` edited in the main clone, on `main` | `--onto=trunk` | `refused: onto-missing:`, nothing changed | the target is the branch `--onto` names, and that ref is another branch's second name | `test_land__refused_onto_missing_for_a_symbolic_ref_to_a_branch` |

## accept.sh · `--land=branch` lands the whole branch, and either shape lands wherever the target is held

    python3 skills/lead/scripts/test_accept.py LandBranchTests LandBranchRefusalTests LandBranchUnrecordedTests LandSecondNameTests LandSignTests LandTargetHolderTests LandSourceHeldTests LandBranchOutputTests LandDeleteBlockTests LandCommitsCapTests LandDisplayTests LandRebaseTests LandTargetUnmovedTests

The land's other shape. The line, the checks and their order, the refusals, the land record and "the land fixture" are
those of the squash's part above; these rows are what differs, and what both shapes do in a checkout.

- **The commit.** On a target that has not moved, `--land=branch` makes none: the target goes to the tip. On one that
  has, it makes one merge commit, parents the target then the tip. `--message` is required only where a commit is
  made, and `-S` signs only a commit that is made; given where none is, each is answered with a line of its own.
- **The holder** is the checkout with the target checked out: the main clone, one linked worktree, or none. The target
  moves there with its files, and only over a clean checkout; held nowhere, it moves by `update-ref`, from the id
  read before the commit. A checkout stopped in the middle of a rebase of the target is on no branch and still owns it:
  ending the rebase writes the target's id, so the land stops. After the move the target must be at the landed commit,
  else the land ends with no record and no delete line: git's own merge settings can make the move do something else.
- **The source** is only read. The land deletes no branch and edits no declaration: it ends by printing, in this order,
  that `base` must come out of `robowright.json` and the line that deletes the branch.
- **`commits`** in the land record is at most 900 ids, the newest.

LD71, LD75, LD76, LD80 and LD97 pin what the land did before the whole branch was built: green before the code, each owes
its kill. Rows marked Assumed are the spec writer's defaults:

- Q8: a `--from` and an `--onto` that differ only by letter case are refused under `same-branch`, not a code of their own.
- Q9: the line about `base` holds the words `remove` and `before`.
- Q10: a whole branch whose landed tree is the target's own is `nothing-to-land`, as a squash is.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| LD61 | the land fixture, gated; no `--message` | `--land=branch` | exit 0; `main` is the project branch's tip itself; every other ref is what it was; the main clone, on `main`, holds the landed files with a clean status | on an unmoved target the whole branch lands as a fast-forward, with no commit and so no message | `test_land__the_whole_branch_on_an_unmoved_main_puts_main_at_the_tip_itself` |
| LD62 | as LD61 | `--land=branch` | `LANDED.json` holds exactly its ten keys: `sha` equal to `tip`, `onto` `main`'s old id, `branch` `main`, `from`, `shape` `branch`, `moved` false, `gates`, `commits` (the project branch's two, newest first), and `at` with an offset | the land record names what the target holds after the land, which is then the tip | `test_land__the_whole_branch_on_an_unmoved_main_is_recorded_with_the_tip_as_its_sha` |
| LD63 | as LD61, with `--message` | `--land=branch` | exit 0; `main` is the tip; one stdout line starts `message not used:` | a message no commit carries is said to be unused, and stops nothing | `test_land__a_message_given_where_no_commit_is_made_is_said_to_be_unused_and_the_land_goes_on` |
| LD64 | as LD61 | `--land=branch -S` | exit 0; `main` is the tip; one stdout line starts `not signed:` | `-S` signs the commit a land makes; where none is made the land says so | `test_land__dash_s_where_no_commit_is_made_is_said_to_have_signed_nothing` |
| LD65 | `main` gained `CHANGELOG.md`; gated; a message file with a `#` line | `--land=branch` | exit 0; `main`'s new commit has two parents, `main`'s old id then the project branch's tip, the merged tree, and the message without the `#` line; `main..integration/sample` is empty; every other ref is what it was | on a moved target the whole branch lands as one merge commit, the target its first parent | `test_land__the_whole_branch_on_a_moved_main_makes_one_merge_commit_of_main_then_the_tip` |
| LD66 | `main` gained `CHANGELOG.md`; gated | `--land=branch` | `sha` the merge commit, `tip` the project branch's, `onto` that `main`, `shape` `branch`, `moved` true, `commits` the project branch's two alone | as LD62, where a commit is made | `test_land__a_merged_branch_is_recorded_as_moved_with_the_merge_commit_as_its_sha` |
| LD67 | `main` gained `CHANGELOG.md`; gated; no `--message` | `--land=branch` | `refused: message-missing:`, exit 2, nothing changed | a merge commit needs a message, as a squash does | `test_land__the_whole_branch_on_a_moved_main_with_no_message_is_refused_message_missing` |
| LD68 | unmoved: no record, then one of `build` alone; `main` moved: no record, then one naming the project branch tip's own tree | `--land=branch`, for each | `refused: land-ungated:`, exit 2, nothing changed | the gate holds for the whole branch as for a squash, a commit made or not | `test_land__the_whole_branch_ungated_is_refused_whether_main_moved_or_not` |
| LD69 | `main` has its own `PROJECT.md`; no record | `--land=branch` | `refused: range-conflicts:`, exit 2, nothing changed | a conflict writes nothing in either shape | `test_land__the_whole_branch_in_conflict_with_main_is_refused_range_conflicts` |
| LD70 | `main` has the project branch's changes in a commit of its own; gated | `--land=branch` | `refused: nothing-to-land:`, exit 2, nothing changed | a land that leaves the target's tree as it is makes no commit. Assumed (Q10): in this shape too | `test_land__the_whole_branch_whose_landed_tree_is_mains_own_is_refused_nothing_to_land` |
| LD71 | unmoved; no `--message`; `prs/<slug>/` a link to a folder holding a good record; then no such folder | `--land=branch`, for each | `refused: record-unwritable:`, exit 2, nothing changed, nothing written through the link | the record's folder is checked before the gate and before the target moves, message or none | `test_land__refused_record_unwritable_when_the_lands_folder_is_a_link_or_missing_and_no_message_is_given` |
| LD72 | landed whole; then `main` put back at its old id | `--land=branch` again, for each | `refused: nothing-to-land:`, then `refused: already-landed:`; exit 2, nothing changed | a slug lands once; a target that holds the tip is refused before the record is looked for | `test_land__a_second_land_of_the_whole_branch_is_refused_even_with_main_put_back` |
| LD73 | `prs/<slug>/` read-only; unmoved; gated | `--land=branch`; then the line it printed | exit 1; `main` at the tip; stderr holds that id and `Write it with: ` a line that writes a whole `LANDED.json`, `sha` the tip, `shape` `branch`, `moved` false | a landing that could not be recorded says so, with the line that records it | `test_land__a_fast_forward_that_cannot_be_recorded_ends_1_with_the_line_that_writes_the_record` |
| LD74 | declared `Main`, `--from=Main --onto=main`; declared `integration/sample`, `--onto=Integration/Sample` | `--land=squash` and `--land=branch`, for each | `refused: same-branch:`, exit 2, nothing changed, whatever the disk's case rule | two spellings that differ only by letter case can be one file, so they are not a source and a target. Assumed (Q8): the code | `test_land__refused_same_branch_when_from_and_onto_differ_only_by_letter_case` |
| LD75 | `refs/heads/integration/alias` a symbolic ref to `integration/sample`, declared | `--land=branch --from=integration/alias` | `refused: from-missing:`, exit 2, nothing changed | the source is a branch of its own, never another's second name | `test_land__refused_from_missing_for_a_symbolic_ref_to_the_project_branch` |
| LD76 | an SSH signing key configured in the main clone; gated | `--land=squash -S` | exit 0; `main`'s new commit has a `gpgsig` header | `-S` signs the commit a land makes | `test_land__dash_s_signs_the_squash` |
| LD77 | as LD76; `main` gained `CHANGELOG.md` | `--land=branch -S` | exit 0; `main`'s new commit has both parents and a `gpgsig` header; no stdout line starts `not signed:` | as LD76 | `test_land__dash_s_signs_the_merge_commit` |
| LD78 | as LD76, with no record | `-S`: a squash; the whole branch, unmoved; the whole branch, moved | `refused: land-ungated:`, exit 2, nothing changed | a signature stands in for no gate | `test_land__dash_s_with_no_gate_record_is_refused_land_ungated` |
| LD79 | `main` checked out in a clean linked worktree, the main clone on another branch; gated | `--land=branch` | exit 0; `main` is the tip; the worktree, still on `main`, holds the landed files with a clean status; the main clone is untouched | the target moves in the checkout that holds it, with its files | `test_land__onto_a_main_a_clean_linked_worktree_holds_moves_that_worktrees_files` |
| LD80 | as LD79, the worktree with an untracked file; then an edited tracked one | `--land=branch`, for each | `refused: onto-dirty:`, exit 2, nothing changed there or in the main clone | the target moves only over a clean checkout | `test_land__onto_a_main_a_dirty_linked_worktree_holds_is_refused_onto_dirty` |
| LD81 | the main clone on `integration/sample`, `main` held nowhere; gated | `--land=branch` | exit 0; `main` is the tip; the main clone keeps its branch, files and clean status | a target no checkout holds moves alone | `test_land__with_the_main_clone_on_the_project_branch_main_moves_and_the_checkout_does_not` |
| LD82 | `main` gained `CHANGELOG.md`; the main clone's `HEAD` detached there; gated | `--land=branch` | exit 0; `main` is a commit whose parents are that `main` and the tip; `HEAD`, the files and the status are what they were | a main clone on no branch holds nothing, and is no error | `test_land__with_the_main_clone_on_no_branch_main_moves_and_the_checkout_does_not` |
| LD83 | `main` moved and held nowhere; another process moves it just before the land writes it | `--land=branch` | a nonzero exit; `main` at that process's commit; no `LANDED.json` | the target moves only from the id read before the commit | `test_land__a_main_another_process_moved_keeps_that_commit_and_no_land_is_recorded` |
| LD84 | an untracked file in the main clone, on `main`; then on `integration/sample` | `--land=branch`, for each | `refused: main-dirty:`, exit 2, nothing changed; then exit 0, `main` is the tip and the file is kept | the main clone must be clean only when the land moves its files | `test_land__a_dirty_main_clone_stops_a_land_only_while_it_holds_main` |
| LD85 | `integration/sample` in a linked worktree with an edited `PROJECT.md` and an untracked file; gated | `--land=branch` | exit 0; `main` is the tip, with the committed `PROJECT.md`; the worktree's `HEAD`, status and files are what they were | the source is only read, at its commit | `test_land__a_project_branch_checked_out_with_uncommitted_files_lands_and_that_checkout_is_untouched` |
| LD86 | as LD61 | `--land=branch` | stdout, in this order: `landed: <main's id> on main in <main clone>`, holding the project branch and its tip; `gated: yes: `, holding the record's path and both gates; `recorded: <LANDED.json>`; the block of LD88. No line starting `main moved:`, `message not used:`, `not signed:`, `integrated:`, `landing ref:`, `teardown` or `patch-id:` | the Owner reads the same lines for either shape, and none that does not apply | `test_land__the_whole_branch_on_an_unmoved_main_prints_what_landed_its_gates_and_its_record` |
| LD87 | `main` gained `CHANGELOG.md`; gated; a message | `--land=branch` | as LD86, with the message's lines first and `main moved: 1 commit since <cut>` after `landed:` and before `gated: yes: ` | as LD86, where a commit is made | `test_land__the_whole_branch_on_a_moved_main_prints_the_message_and_how_far_main_moved` |
| LD88 | as LD1 | `--land=squash` | stdout ends, after `recorded:`, with a line starting `the project branch is the Owner's to delete; accept.sh never runs it:`, then a line saying `base` must be removed from the main clone's entry in `<project_dir>/robowright.json` before the branch is deleted, then `git -C <main clone> branch -D integration/sample`, and no more; the branch and `robowright.json` are what they were | a declared base that names a missing branch stops every later launch, so it goes first; the land runs neither step. Assumed (Q9): the words `remove` and `before` | `test_land__a_squash_ends_with_the_base_line_then_the_delete_line_and_runs_neither` |
| LD89 | as LD61 | `--land=branch` | as LD88 | as LD88, in both shapes. Assumed (Q9) | `test_land__the_whole_branch_ends_with_the_base_line_then_the_delete_line_and_runs_neither` |
| LD90 | `integration/sample` in a linked worktree; gated | `--land=squash` | the block has one more line, starting `held:` and naming that worktree | git refuses to delete a branch a checkout holds, so the Owner is told which | `test_land__a_linked_worktree_on_the_project_branch_is_named_as_holding_it` |
| LD91 | the main clone on `integration/sample`; gated | `--land=branch` | the block has one more line, starting `held:` and naming the main clone | as LD90: the main clone is a checkout too | `test_land__a_main_clone_on_the_project_branch_is_named_as_holding_it` |
| LD92 | a main clone at `<root>/sample app`; the project branch `integration/owner's-notes`; gated | `--land=branch` | the delete line is `git -C <root>/sample\ app branch -D integration/owner\'s-notes` | each value in a line made to be pasted is quoted for the shell | `test_land__the_delete_line_quotes_the_clone_and_the_branch_for_the_shell` |
| LD93 | the project branch 901 commits past `main`; gated | `--land=squash` | exit 0; `commits` is the newest 900, newest first, without the oldest; one stdout line holds both 900 and 901 | the record is bounded for its reader, and says when it is not the whole list | `test_land__901_commits_are_recorded_as_the_newest_900_and_the_land_says_so` |
| LD94 | the project branch exactly 900 commits past `main`; gated | `--land=branch` | exit 0; `commits` is all 900, newest first; no stdout line holds 900 | the limit itself is a whole record | `test_land__900_commits_are_all_recorded_and_nothing_is_said_of_a_limit` |
| LD95 | `main` moved; gated; a message with C0 and C1 control bytes | `--land=branch` | exit 0; the message's lines are printed without those bytes, and neither stream holds one | session text is stripped before the Owner reads it | `test_land__control_bytes_in_the_message_are_not_printed` |
| LD96 | `integration/sample` in a linked worktree whose folder name has control bytes; gated | `--land=branch` | exit 0; the `held:` line names the folder without those bytes, and neither stream holds one | as LD95: a session names its own worktrees | `test_land__control_bytes_in_the_path_of_the_checkout_holding_the_project_branch_are_not_printed` |
| LD97 | the project declares a base with control bytes in it | `--land=branch` | `refused: from-mismatch:`, exit 2, nothing changed; neither stream holds one of those bytes | as LD95, on a refusal | `test_land__control_bytes_in_the_declared_base_are_not_printed` |
| LD98 | a rebase of `main` stopped at a conflict in the main clone; gated | `--land=squash` | exit 1, stderr naming that checkout, nothing changed | the target moves only where nothing else is about to write it: `git rebase --abort` puts back the id it started from | `test_land__stops_while_the_main_clone_is_in_the_middle_of_a_rebase_of_the_target` |
| LD99 | the land fixture | `--from=main`, `--onto=` `main` with a line feed after it | `refused: onto-invalid:`, exit 2, nothing changed | a name is compared as the line spells it, its last byte too | `test_land__a_line_feed_after_the_targets_name_is_onto_invalid_and_not_the_same_branch` |
| LD100 | as LD98, the rebase run with `--apply` | `--land=branch` | exit 1, stderr naming that checkout, nothing changed | as LD98: git's two backends keep a rebase in two folders | `test_land__stops_while_a_rebase_of_the_target_by_the_apply_backend_is_stopped` |
| LD101 | a rebase of `main` stopped in a linked worktree, the main clone on another branch; gated | `--land=branch` | exit 1, stderr naming that checkout, nothing changed | as LD98: any checkout can hold the rebase | `test_land__stops_while_a_linked_worktree_is_in_the_middle_of_a_rebase_of_the_target` |
| LD102 | `branch.main.mergeOptions` is `--squash` in the main clone, on `main`; gated | `--land=squash` | exit 1, stderr naming the main clone and the setting; `main` at its old id; no `landed:` line, no delete line, no `LANDED.json` | exit 0 and `landed:` mean the target is at the landed commit; the delete line would take the only branch that has the work | `test_land__stops_when_the_main_clones_merge_options_leave_the_target_where_it_was` |
| LD103 | the same setting as `-s ours`; gated | `--land=branch` | as LD102, but `main` is on a merge commit with its old tree | as LD102: a target that moved elsewhere has not landed either | `test_land__stops_when_the_main_clones_merge_options_put_another_commit_on_the_target` |
| LD104 | `main` in a linked worktree whose own `config.worktree` sets `--squash`; gated | `--land=branch` | as LD102, stderr naming that worktree | as LD102: any checkout can hold the target | `test_land__stops_when_a_linked_worktrees_own_merge_options_leave_the_target_where_it_was` |

## accept.sh · an accept says it landed only once the target is at the squash

    python3 skills/lead/scripts/test_accept.py SessionTargetUnmovedTests ProjectBranchTargetUnmovedTests DirectTargetUnmovedTests

An accept moves the target with `git merge --ff-only` in the checkout that holds it, and git can exit 0 there with the
target somewhere else. So after the move, and before it records anything or says the work landed, each accept form
reads the target; when it is not at the squash, the accept stops, as the land does.

- **What the setting does.** git reads `branch.<target>.mergeOptions` from the configuration of the checkout that holds
  the target. With `--squash` the target stays where it was, and the squash's files are staged in that checkout. With
  `-s ours` the target is on a merge commit of its old id and the squash, with its old tree, and the checkout is clean.
- **The stop** is exit 1 and one stderr line with no refusal code, since git's merge has already run. The line names the
  accepted branch, the checkout, the setting, and the id the target was at before.
- **Unwritten after it:** the landing ref, `run.json.accepted` and `ACCEPTED.json`. No line says the work is on the
  target, and no teardown line is printed. The accept puts nothing back: the target and the checkout stay as git left them.

**Nothing recorded**, in the rows below: exit 1; no ref under `refs/robowright/accepted/`; `run.json` byte for byte what it
was (session form); no `ACCEPTED.json`; the accepted branch at its tip; no stdout line starting `integrated:`,
`landing ref:`, `tree-identical:`, `base:` or `gated:`; neither stream holding `branch -D` or `worktree remove`. **The
stop's line**: one stderr line holding `did not land`, the accepted branch's name, the holder's path,
`branch.<target>.mergeOptions` with the target's name in it, `git log`, and the full id the target was at. The setting is
`branch.<target>.mergeOptions` in the checkout that holds the target.

| # | Given | When | Then | Source | Test |
|---|---|---|---|---|---|
| TA1 | `main` unmoved; the setting is `--squash` in the main clone | a session accept | nothing recorded; the stop's line; `main` at its old id | an accept says and records a landing only when the target is at the squash | `test_accept__stops_when_the_merge_options_leave_an_unmoved_main_where_it_was` |
| TA2 | `main` unmoved; the setting is `-s ours` | a session accept | nothing recorded; the stop's line; `main` on a merge commit whose parents are its old id and one new commit, with its old tree | as TA1: this merge commit has the squash in its history and none of its files | `test_accept__stops_when_the_merge_options_put_an_unmoved_main_on_another_commit` |
| TA3 | `main` gained `CHANGELOG.md` after the cut; `--squash` | a session accept | as TA1 | as TA1, where the target has moved | `test_accept__stops_when_the_merge_options_leave_a_moved_main_where_it_was` |
| TA4 | `main` gained `CHANGELOG.md` after the cut; `-s ours` | a session accept | as TA2 | as TA2, where the target has moved | `test_accept__stops_when_the_merge_options_put_a_moved_main_on_another_commit` |
| TA5 | `integration/sample` in a linked worktree whose own `config.worktree` sets `--squash` | a session accept, `--onto=integration/sample` | nothing recorded; the stop's line, naming that worktree and `branch.integration/sample.mergeOptions`; both branches at their old ids | any checkout can hold the target, and the Owner is sent to the one that does | `test_accept__stops_when_a_linked_worktrees_own_merge_options_leave_the_project_branch_where_it_was` |
| TA6 | `main` at `--base`; `--squash` | `--direct` | nothing recorded; the stop's line, naming `robowright/<slug>`; `main` at its old id | as TA1, in the direct form | `test_direct__stops_when_the_merge_options_leave_main_at_the_base` |
| TA7 | `main` gained `CHANGELOG.md`; `-s ours` | `--direct` | nothing recorded; the stop's line; `main` as in TA2 | as TA2, in the direct form | `test_direct__stops_when_the_merge_options_put_a_moved_main_on_another_commit` |
| TA8 | TA3's stop; then the setting removed and `git reset --hard` in the main clone | the same session accept again | exit 0; `main` one commit past its old id; `run.json.accepted.sha` and `ACCEPTED.json` name it; a `landing ref:` line | the stop leaves nothing that refuses the next accept | `test_accept__the_same_line_lands_once_the_setting_is_gone_and_the_checkout_is_put_back` |
