# friction.py — behaviour table

    python3 skills/robowright/scripts/test_friction.py

## gather: a friction entry written in any of the four places is read back by one command

Expected values come from the friction-notes brief's rules 1–6 and decisions (D1–D3, D5, D8, D13)
and the design fixed with it: the command, root resolution, files read, the section and entry form,
the output keys. "Design" below means that design. Assumed rows: 6 of 46
(Q1–Q6).

## Rules

1. An entry written in the one form in a `HANDBACK.md` friction section, an `INTAKE.md` friction
   section, a change description's friction section, or a Lead friction log comes back with every
   D2 field, the file it was read from and its source; Owner minutes absent is none given, never
   zero; a field allowed to be `unknown` comes back `unknown`.
2. A friction section that says none, and a file with no friction section, yield zero entries and
   no error.
3. An entry the parser cannot read (bad heading, unknown kind, bad minutes, a non-date, a missing,
   unknown or repeated field, a stray line, a repeated id) is reported with its file and heading
   line, and the entries beside it are still read.
4. An INTAKE entry marked as a copy of an entry read from the same session's HANDBACK is listed
   under `copied`, not `entries` (D3); with no such read entry it stays in `entries`.
5. Each root resolves flag, else environment variable, else `launch.json` (`~/` against `$HOME`);
   a root nothing names is `null` and not read; with no friction root the command still reads the
   other two and exits 0.
6. Entry text leaves the command only inside JSON built by `json.dumps`; no control byte reaches
   the terminal.
7. (D8) `gather` writes nothing. (Design) Only regular files are read: a symlink or FIFO at a read
   name is reported, never followed or opened.
8. (Design) Hotspot: a heading inside entry text (indented) neither ends the section nor starts an
   entry; an entry heading left outside every section is reported, never dropped.

## Questions

| Q | Question | Default taken | Rows |
|---|---|---|---|
| Q1 | A file repeats an id: which occurrence is unreadable? | The first is read; each later one is reported at its own heading line | R3.11 |
| Q2 | A `Copies` field in a HANDBACK, change description or Lead log ("INTAKE only") | The entry is unreadable: the field is not one the form has in that place | R3.14 |
| Q3 | What a refused non-regular file's `reason` names and what its `line` is | `line` is `null`; the reason names what was found, containing `FIFO` or `symlink` (case-insensitive) | F.1, F.2 |
| Q4 | A `Copies` value not of the form `F<digits>` — the design's unreadable list does not name it | The entry is unreadable (an id held to its shape, brief invariant 1) | R3.13 |
| Q5 | Is a path in `file` / `roots` canonicalized? | The root as resolved (flag or env value, launch.json `~/` expanded) joined with the relative path. The tests use canonical scratch paths, so both readings agree; no row depends on it | — |
| Q6 | Rule 6's "terminal" — stdout only (design) or stderr too? | stderr carries no control byte from entry text either | R6.1 |

## Behavior table

Line numbers: the test helpers put the section heading on line 3 and the body on line 5; one entry
with no optional field is seven lines, so the second entry's heading is line 12.

| # | Rule | Given | When | Then | Expected value from | Test |
|---|---|---|---|---|---|---|
| R1.1 | 1 | HANDBACK `## 11. Friction` holding `### F3 · 2026-12-10 · env · Build waited on a prompt`, minutes lost 15, Owner minutes 5, what happened, cause, evidence `evidence/U1-build.log`, suggested fix | gather | `entries` is exactly that entry with every key, source `handback`, `minutes_lost` 15, `owner_minutes` 5, `copies` null, `file` the HANDBACK path; `unreadable` empty | Brief rule 1: "kind `env`, 15 minutes lost, dated, with a cause and an evidence path, comes back with those values and the file"; "Owner minutes of 5 comes back with 5"; design output keys | `ReadBackTests.test_reads_back_every_field_and_its_file__from_a_hand_back_friction_section` |
| R1.2 | 1 | INTAKE `## 9. System friction` with one entry, kind `robowright`, no Copies | gather | one entry, source `intake`, `copies` null | Brief rule 1 ("an `INTAKE.md` friction section"); design: Copies optional, sources | `test_reads_an_intake_entry_as_source_intake__with_no_copy_mark` |
| R1.3 | 1 | `<projects>/sample/prs/note-autosave.md` with `## Friction`, one entry kind `process` | gather | one entry, source `change-description` | Brief rule 1; design "`<projects_root>/*/prs/*.md` → source `change-description`" | `test_reads_a_change_description_entry_as_source_change_description` |
| R1.4 / R5.2 | 1, 5 | `<friction>/sample/FRICTION.md`: a `# ` title and a sentence, then an entry with title and Owner minutes 5; friction root by flag | gather | one entry, source `lead-log`, title, `owner_minutes` 5 | Brief rule 5 "with one, it also reads `<friction_root>/*/FRICTION.md`"; design "In a Lead log the whole file is the section"; lead-in ignored | `test_reads_a_lead_log_entry_as_source_lead_log__the_whole_file_being_its_section` |
| R1.5 | 1 | HANDBACK entry with no Owner minutes line | gather | `owner_minutes` null (not 0) | Brief rule 1 "with the field absent it comes back with none given"; D2 "never as zero" | `test_owner_minutes_come_back_as_none_given__when_the_field_is_absent` |
| R1.6 | 1 | HANDBACK entry with minutes lost, Owner minutes, cause, evidence, suggested fix all `unknown` | gather | read (not unreadable); each of the five is `"unknown"` | Brief rule 1 "with `unknown` it comes back unknown"; D2 "the cause, the evidence path and the suggested fix may each be `unknown`" | `test_every_field_that_may_be_unknown_comes_back_unknown` |
| R1.7 | 1 | What happened `the build waited` and a next line `  on a sandbox prompt` (two-space indent) | gather | `what_happened` = `the build waited on a sandbox prompt` | Design "a continuation of the previous field indented by at least two spaces (joined with a space)" | `test_joins_an_indented_continuation_line_to_its_field_with_one_space` |
| R1.8 | 1 | `sample-013-sync-retry/HANDBACK.md` holding F2 then F1; `sample-012-note-autosave/INTAKE.md` holding F4 | gather | entries in order (012 INTAKE, F4), (013 HANDBACK, F2), (013 HANDBACK, F1) | Design "Entries are ordered by file path then line" | `test_lists_entries_by_file_path_then_line` |
| R1.9 | 1 | INTAKE section heading `## 9. SYSTEM FRICTION` | gather | its entry is read | Design: heading pattern "(case-insensitive)" | `test_finds_the_friction_section__whatever_the_heading_s_case` |
| R2.1 | 2 | HANDBACK §11 holding only `None.` | gather | zero entries, nothing unreadable | Brief rule 2 "A friction section that says none yields zero entries and no error"; design "`None.` there yields zero entries" | `test_reads_zero_entries_and_reports_nothing__from_a_section_that_says_none` |
| R2.2 | 2 | A HANDBACK written before this unit: §1, §3 with `### U1 · Save notes as you type` and a `- **Status:**` line, no friction section | gather | zero entries, nothing unreadable | Brief rule 2 "every hand-back written before this unit has none"; invariant "a file with no friction section… behave[s] as before" | `test_reads_zero_entries_and_reports_nothing__from_a_hand_back_with_no_friction_section` |
| R3.1 | 3 | F1 ok, F2 kind `tooling`, F3 ok | gather | unreadable exactly (HANDBACK, line 12) with a reason; entries F1, F3 | Brief rule 3 "kind is not one of the three… reported… with its file and its position, and the entries beside it are still read" | `UnreadableTests.test_reports_an_entry_whose_kind_is_not_one_of_the_three__and_reads_its_neighbours` |
| R3.2 | 3 | F2 minutes lost `about 15` | gather | unreadable (line 12); entries F1, F3 | Brief rule 3 "minutes lost… neither a whole number nor `unknown`" | `test_reports_minutes_lost_that_are_neither_a_whole_number_nor_unknown` |
| R3.3 | 3 | F2 minutes lost `１５` (fullwidth digits) | gather | unreadable (line 12); entries F1, F3 | Brief invariant "minutes and requests are parsed from plain digits"; session-inputs "Match plain digits" | `test_reports_minutes_lost_written_in_non_ascii_digits` |
| R3.3b | 3 | F2 minutes lost of 5,000 `9`s | gather | unreadable (line 12); entries F1, F3; exit 0 | Brief rule 3 (the entries beside it are still read); added from the U1 gate: a run of over 4,300 digits stops `int()` and lost the whole report | `test_reports_minutes_lost_too_long_to_be_a_count__and_reads_its_neighbours` |
| R3.4 | 3 | F2 Owner minutes `a few` | gather | unreadable (line 12); entries F1, F3 | Brief rule 3 "or Owner minutes that are neither a whole number nor `unknown`" | `test_reports_owner_minutes_that_are_neither_a_whole_number_nor_unknown` |
| R3.5 | 3 | F2 dated `2026-02-30` | gather | unreadable (line 12); entries F1, F3 | Brief rule 3 "a date that is not a date"; design "(a real calendar date)" | `test_reports_a_date_that_is_not_on_the_calendar` |
| R3.6 | 3 | F2 dated `20261210` | gather | unreadable (line 12); entries F1, F3 | Design "date `YYYY-MM-DD`" | `test_reports_a_date_not_written_yyyy_mm_dd` |
| R3.7 | 3 | F2 with no Cause line | gather | unreadable (line 12); entries F1, F3 | Design "a missing required field" | `test_reports_an_entry_missing_a_required_field` |
| R3.8 | 3 | F2 with an extra `- **Severity:** high` | gather | unreadable (line 12); entries F1, F3 | Design "an unknown… field" | `test_reports_an_entry_with_a_field_the_form_does_not_have` |
| R3.9 | 3 | F2 with a second `- **Cause:**` line | gather | unreadable (line 12); entries F1, F3 | Design "a… repeated field" | `test_reports_an_entry_that_repeats_a_field` |
| R3.10 | 3 | F2 with a line ` the build hung again` (one-space indent) | gather | unreadable (line 12); entries F1, F3 | Design "a stray non-field line"; continuation needs "at least two spaces" | `test_reports_a_line_that_is_neither_a_field_nor_a_continuation__indented_one_space` |
| R3.11 | 3 | F1 ("the first F1"), F1 again, F3 | gather | unreadable (line 12); entries F1, F3, the F1 read being the first | Design "an id repeated in the same file"; **Assumed Q1**: the first is read, the repeat reported | `test_reports_the_later_entry__when_a_file_repeats_an_id` |
| R3.12 | 3 | F2's heading `### F2 2026-12-10 env` (no ` · `) | gather | unreadable (line 12); entries F1, F3 | Design "a bad heading form starting `### ` inside the section" | `test_reports_a_heading_inside_the_section_not_in_the_entry_form` |
| R3.13 | 3 | INTAKE F2 with `Copies: HANDBACK F2` | gather | unreadable (INTAKE, line 12); entries F1, F3 | Design "Copies… an id `F<digits>`"; brief invariant "every session-file value is held to its shape"; **Assumed Q4** | `test_reports_a_copy_mark_that_is_not_an_entry_id` |
| R3.14 | 3 | HANDBACK F2 with `Copies: F1` | gather | unreadable (line 12); entries F1, F3 | Design "Copies (INTAKE only…)"; **Assumed Q2** | `test_reports_a_copy_mark_outside_an_intake` |
| H1 | 8 | F1's What happened `the log ended with` continued by `  ## 12. Notes`; F2 after it | gather | entries F1, F2; F1 `what_happened` = `the log ended with ## 12. Notes`; nothing unreadable | Brief hotspot "a heading inside an entry's text must not end the section early or start a false entry"; design "an indented line starting `#` is text" | `SectionBoundaryTests.test_keeps_an_indented_heading_as_entry_text__and_the_section_open` |
| H2 | 8 | §11 holds F1, then `## Aside`, then F2 (heading on line 14) | gather | entries F1 only; unreadable exactly (HANDBACK, 14), reason saying outside | Design "a line that starts like an entry heading… outside… reported unreadable with reason saying it is outside a friction section" | `test_reports_an_entry_heading_left_outside_the_section_by_a_stray_level_2_heading` |
| B.1 | 8 | INTAKE §9 holds F1, a blank, then `READY` (the intake prompt's closing line) | gather | entries F1; nothing unreadable | Design, added after green: an entry ends at a blank line | `test_ends_an_entry_at_a_blank_line__so_the_intake_s_closing_line_is_not_entry_text` |
| B.2 | 3 | F1 with a blank line before its Evidence field | gather | no entries; unreadable at 5 (missing field), 10 and 11 (field lines outside an entry) | Design, added after green: an entry ends at a blank line, and a field line left outside one is reported, never dropped | `test_reports_a_field_line_cut_off_from_its_entry_by_a_blank_line` |
| R4.1 | 4 | Session HANDBACK F2 (readable); same session INTAKE F1 `Copies: F2` | gather | entries = HANDBACK F2 only; `copied` = [{intake, F1, copies {handback, F2}}] | Brief rule 4 / D3 "counts once"; design `copied` shape | `CopyTests.test_lists_an_intake_copy_under_copied_and_not_in_entries__when_its_hand_back_entry_was_read` |
| R4.2 | 4 | HANDBACK holds F1 only; INTAKE F1 `Copies: F2` | gather | INTAKE F1 stays in entries with `copies` `F2`; `copied` empty | Brief rule 4 boundary "the same mark with no such HANDBACK entry on disk counts once"; hotspot "must not drop the INTAKE entry" | `test_keeps_an_intake_copy_in_entries__when_the_hand_back_has_no_entry_with_that_id` |
| R4.3 | 4 | HANDBACK F1 ok, F2 unknown kind; INTAKE F1 `Copies: F2` | gather | INTAKE F1 in entries; `copied` empty; HANDBACK line 12 unreadable | Design "names an entry that was read (readable)… when no such HANDBACK entry was read it stays" | `test_keeps_an_intake_copy_in_entries__when_the_hand_back_entry_it_names_is_unreadable` |
| R4.4 | 4 | `sample-013` HANDBACK has F2; `sample-012` has no HANDBACK, its INTAKE F1 `Copies: F2` | gather | INTAKE F1 in entries; `copied` empty | Design "an entry in the same session directory's HANDBACK.md" | `test_keeps_an_intake_copy_in_entries__when_only_another_session_s_hand_back_has_that_id` |
| R5.1 | 5 | sessions and projects roots by flag, each with one entry; no friction flag, env or launch.json | gather | exit 0; `roots.friction` null; sources `change-description`, `handback` | Brief rule 5 "With no `friction_root`, the command reads friction sections under the sessions root and the projects root and exits 0"; D5 | `RootTests.test_reads_sessions_and_projects_and_names_no_friction_root__when_nothing_names_one` |
| R5.3 | 5 | `--sessions-root` names a root with F1; `$ROBOWRIGHT_SESSIONS_ROOT` names another with F2 | gather | `roots.sessions` is the flag's; only F1 read | Brief rule 5 "a flag, else `$ROBOWRIGHT_SESSIONS_ROOT`, else `launch.json`" | `test_the_sessions_root_flag_wins_over_ROBOWRIGHT_SESSIONS_ROOT` |
| R5.4 | 5 | `$ROBOWRIGHT_PROJECTS_ROOT` names a root with F1; launch.json `projects_root` names another with F2 | gather | `roots.projects` is the env's; only F1 read | Brief rule 5 "(`$ROBOWRIGHT_PROJECTS_ROOT`, else `launch.json`)" | `test_ROBOWRIGHT_PROJECTS_ROOT_wins_over_launch_json` |
| R5.5 | 5 | launch.json `sessions_root` `~/sessions`, `projects_root` `~/projects`, `friction_root` `~/friction`, one entry under each; no flag, no env | gather | `roots` = the three under `$HOME`; sources `change-description`, `handback`, `lead-log` | Brief rule 5; design "A launch.json value starting `~/` is expanded against `$HOME`"; `owner_git.py:124-126` | `test_reads_every_root_launch_json_names__with_a_leading_tilde_as_HOME` |
| R5.6 | 5 | `$ROBOWRIGHT_FRICTION_ROOT` names a root with a Lead log; no friction flag | gather | `roots.friction` is that root; the lead-log entry read | Brief rule 5 "The friction root is a flag, else `$ROBOWRIGHT_FRICTION_ROOT`" | `test_reads_lead_logs_under_ROBOWRIGHT_FRICTION_ROOT__without_the_flag` |
| R6.1 | 6 | What happened holds an ESC byte | gather | stdout has no byte below 0x20 but its final newline; stderr has no ESC | Brief rule 6 "control bytes never reach the terminal"; design "no byte below 0x20 other than the final newline reaches stdout"; **Assumed Q6** for stderr | `OutputSafetyTests.test_no_control_byte_reaches_stdout_or_stderr__when_an_entry_holds_one` |
| R6.2 | 6 | What happened holds an ESC byte, a `"` and a `\` | gather | stdout parses as JSON and `what_happened` equals the text exactly | Brief rule 6 "printed only inside the JSON `json.dumps` builds"; design "valid JSON for any entry text… comes back escaped" | `test_entry_text_with_a_control_byte_a_quote_and_a_backslash_comes_back_intact` |
| D8.1 | 7 | A HANDBACK, an INTAKE, a change description, a Lead log, a launch.json under scratch roots and HOME | gather | every file byte-identical, no path added | D8 "reads everything and writes only the register" (no register in U1); invariant "byte-identical before and after any run" | `ReadOnlyTests.test_leaves_every_file_under_the_roots_and_home_unchanged` |
| F.1 | 7 | A FIFO at `sample-012/HANDBACK.md`; `sample-013/HANDBACK.md` holds F1 | gather (30 s timeout) | finishes, exit 0; entries = sample-013 F1; unreadable exactly (fifo path, null), reason names a FIFO | Design "a FIFO must not hang the command"; **Assumed Q3** for null line and wording | `test_reports_a_fifo_at_a_hand_back_s_name_without_opening_it__and_reads_the_rest` |
| F.2 | 7 | `sample-012/HANDBACK.md` is a symlink to a hand-back elsewhere holding F1 | gather | entries empty; unreadable exactly (link path, null), reason names a symlink | Design "a symlink… is reported… never followed"; **Assumed Q3** | `test_reports_a_symlink_at_a_hand_back_s_name_without_following_it` |
| C.1 | — | — | `gather --sessions-roots=…` (misspelt) | exit 2 | Design "A usage error (unknown subcommand/flag) exits 2" | `CommandTests.test_exits_2_on_a_flag_it_does_not_know` |
| C.2 | — | — | `collect` | exit 2 | Design, as C.1 | `test_exits_2_on_a_subcommand_it_does_not_know` |

Every test's `gather` also asserts exit 0 and that stdout is one JSON object (design "exit 0
whenever it ran").

Not covered by a row, on purpose: the order of `unreadable` and `copied` (no rule fixes it; tests
compare one-item lists); a directory at a read name (same refusal path as F.1/F.2; the design names
it); a root naming a missing directory; an unparseable launch.json.

## API assumed

```
python3 skills/robowright/scripts/friction.py gather [--sessions-root=DIR] [--projects-root=DIR] [--friction-root=DIR]
```

- Run as a subprocess with `sys.executable`, under `HOME=<scratch>/home`, with
  `ROBOWRIGHT_SESSIONS_ROOT`, `ROBOWRIGHT_PROJECTS_ROOT`, `ROBOWRIGHT_FRICTION_ROOT` and
  `ROBOWRIGHT_ACCOUNTING_ROOT` removed from the inherited environment unless a test sets one.
- Environment variables read: those three roots; `HOME` for `~/.claude/robowright/launch.json` and
  `~/` expansion.
- stdout: one JSON object, keys `roots` {`sessions`, `projects`, `friction`}, `entries` (each with
  exactly `file`, `source`, `id`, `date`, `kind`, `title`, `minutes_lost`, `owner_minutes`,
  `what_happened`, `cause`, `evidence`, `suggested_fix`, `copies`), `copied` (each `file`, `id`,
  `copies` {`file`, `id`}), `unreadable` (each `file`, `line`, `reason`). Read as bytes.
- Exit 0 whenever it ran; 2 on an unknown flag or subcommand.

## Signals, the known-issues register, and standing: a resolved issue stops counting

Expected values come from the friction-notes brief's U2 rules 1–9 and decisions (D2, D4–D8, D10,
D13) and the design fixed with it: gather's `--accounting-root` and `--all`, the `signals`, `unread`
and `issues` keys, the register's shape, and `friction.py issue new|link|resolve|wont-fix`.
"Design" below means that design. Rows C.1–C.4 bound the parser's minutes and heading runs.
Assumed rows: 15 of 113 (Q1–Q10).

## Rules

1. (Brief rule 1, D7) Each signal is reported with its session directory's name and the fact behind
   it: a `stop` event with its code; a refused event with its event and guard; a `gate-hold` with its
   unit; each `run.json.rebriefs` entry; a ceiling hit (a unit's `gate_attempts` equal to
   `max_gate_attempts`, a unit's `mutation_rounds` equal to `verification.max_mutation_rounds_per_unit`,
   `extra_review_subagents_used` equal to its maximum; a maximum of 0 is no ceiling, S1.7b). A refused line is a refused signal only.
2. (Brief rule 2, D7) A spend outlier is a finished session (`phase` `done`) whose requests are more
   than twice the median of the same project's other finished sessions, counted only when the project
   has at least three others. A session's requests are the sum of its session-scope ledger records; a
   session with no cost on record is left out and never flagged.
3. (Brief rule 3) A session directory with no `events.jsonl`, an unreadable `run.json`, or an
   `events.jsonl` line that is not JSON is named under `unread`, and every other directory is still
   read. Nothing under a session directory is written.
4. (Brief rule 4, D6) Standing, from the register alone: `new` (no issue names the entry), `open`,
   `history` (resolved, entry dated on or before the date), `recurrence` (resolved, dated after),
   `wont-fix` (whatever the date). A source matches an entry when file and id are both equal.
5. (Brief rule 5) The default output leaves out every `history` and `wont-fix` entry and every
   resolved or `wont-fix` issue left with no entry; every `open` issue shows, whatever its sources.
   `--all` shows everything. Signals are always shown.
6. (Brief rule 6, D4, D13) A register write checks the id exists (or allocates `I<max+1>`), the
   status is one of three, the date is a date, a resolution carries a fix and a date, and a close verb's
   write (`resolve`, `wont-fix`) checks the issue is open; a wrong value
   refuses by name and leaves the file byte-identical. A register that is not valid JSON or has an
   unknown `schema` refuses every command that reads it, gather included, and is never rewritten.
7. (Brief rule 7) Each issue reports minutes lost and Owner minutes as two sums over its counted
   entries, each with the count of entries whose value is `unknown` or not given; the register stores
   no minutes.
8. (Brief rule 8, D5) A register write with no friction root refuses naming the key; the first write
   creates the register; an absent register reads as no issues.
9. (Brief rule 9, D8) The command writes no file other than the register, in any mode; a write
   leaves no temp file.
10. (Design) gather's report gains `roots.accounting`, `signals`, `unread`, `issues`; the accounting
    root resolves flag, else `$ROBOWRIGHT_ACCOUNTING_ROOT`, else launch.json `accounting_root`, else
    `accounting` beside the sessions root (links resolved), as `run-cost.py` resolves it; none only
    with no sessions root.
11. (Parser bounds) Minutes lost of six digits reads; seven is unreadable with neighbours read.
    An entry heading with a 50,000-space run after its title reads with the title stripped, and one
    with a 200,000-space run inside its title reads in time.

## Questions

| Q | Question | Default taken | Rows |
|---|---|---|---|
| Q1 | The median of an even number of other sessions | **Assumed**: the mean of the two middle values (200, 210, 220, 230 → 215) | S2.10 |
| Q2 | A session dir with `events.jsonl` but no `run.json` ("unreadable `run.json`") | **Assumed**: unread, as with no `events.jsonl` | S3.6 |
| Q3 | Does a torn `events.jsonl` line cost the rest of that file? | **Assumed**: that line only; the other lines still give signals (session-state.py's own reader keeps the rest: "A half-written append must cost one line") | S3.8 |
| Q4 | A dir whose one file is unread: are the other file's signals reported? | **Assumed** (the design's stated default): yes | S3.2, S3.4 |
| Q5 | `run.json` / `events.jsonl` at a symlink | **Assumed**: read only as a regular file reached through no link, as U1 reads notes; a link is unread and not followed | S3.9 |
| Q6 | Without `--all`, does an issue's `entries` list hold its hidden entries? | **Assumed**: only its shown entries, matching the sums | S5.5 |
| Q7 | An issue with only signal sources, without `--all` | **Assumed** (design): shown while `open`, left out otherwise; every open issue shows, whatever its sources (S5.8) | S5.6, S5.7, S5.8 |
| Q8 | An unknown verb (`issue reopen`): refusal line or argparse usage? | **Assumed**: exit 2, stdout empty, stderr names the verb, register untouched; the `refused:` prefix is not pinned for this case | S6.10 |
| Q9 | "names the id": the word `id` or the value? | **Assumed**: the bad value (`I9`, `issue-1`, `F1x`) appears on the refusal line | S6.5, S6.11 |
| Q10 | `issue link --signal=` with a type not among the six | **Assumed**: refused, naming the value (D13 holds every structured value to a shape) | S6.12 |
| Q11 | Does the `stop` event line carry the code, or only `run.json.stop_reason`? | Answered, not assumed: `session-state.py` copies `code` into the applied event record (`:1102-1104`); refused records carry no code. Tests put `code` on the stop line | S1.1, S1.11 |

Not covered by a row, on purpose: a ceiling value above its maximum (D7 says "equals"); an entry
named by two issues; an empty `--title`/`--cause`; a ledger line that is not JSON; the order of `unread`
and of `issues` (tests compare one-item or sorted lists); a session missing `project`.

## Behavior table

Fixtures: sessions `sample-012-note-autosave` (SESSION) and `sample-013-sync-retry` (OTHER);
spend sessions `sample-020…024` (SEARCH, TAGS, EXPORT, OFFLINE, SHARE), project `sample`.
`given_session` defaults hit no ceiling (gate 1/3, mutation 1/4, extra reviews 1/2), phase
`implement`. Resolved issues carry fix `sample#12`.

| # | Rule | Given | When | Then | Expected value from | Test |
|---|---|---|---|---|---|---|
| G.1 | 10 | Empty roots, accounting root by flag | gather | keys exactly `copied, entries, issues, roots, signals, unread, unreadable`; `roots.accounting` the flag value; signals, unread, issues `[]` | Design: report keys | `GatherShapeTests.test_adds_signals_unread_issues_and_the_accounting_root__beside_u1_s_keys` |
| G.2 | 10 | 100/110/120/400 ledger under a dir named only by `$ROBOWRIGHT_ACCOUNTING_ROOT` | gather, no accounting flag | `roots.accounting` that dir; OFFLINE flagged | Design "else `$ROBOWRIGHT_ACCOUNTING_ROOT`" | `test_reads_the_ledger_under_ROBOWRIGHT_ACCOUNTING_ROOT__without_the_flag` |
| G.3 | 10 | launch.json `accounting_root: ~/accounting` | gather, no flag/env | `roots.accounting` = `$HOME/accounting` | Design "else launch.json `accounting_root`"; U1 rule 5 `~/` | `test_reads_launch_json_s_accounting_root__with_a_leading_tilde_as_HOME` |
| G.4 | 10 | 100/110/120/400 ledger in `accounting/` beside the sessions root; nothing names an accounting root | gather | `roots.accounting` that `accounting/`; OFFLINE flagged | Brief U1 rule 5: the accounting root as `run-cost.py:345-366` resolves it, whose last step is `accounting` beside the sessions root (Spec dispute, end-of-stack) | `test_reads_the_ledger_in_accounting_beside_the_sessions_root__when_nothing_names_an_accounting_root` |
| G.5 | 2, 10 | Four done sessions, accounting root with no `records.jsonl` | gather | exit 0; no spend-outlier | Rule 2 "no cost on record is left out" | `test_flags_no_outlier_and_exits_0__when_the_accounting_root_holds_no_ledger` |
| S1.1 | 1 | SESSION events: two `stop` code `verification-failed` | gather | signals = two `{session: SESSION, type: stop, code: verification-failed}`; unread `[]` | Brief rule 1 example | `SignalTests.test_reports_one_stop_signal_per_stop_event__each_with_its_code` |
| S1.2 | 1 | `max_gate_attempts` 3, U1 `gate_attempts` 3 | gather | one `{type: ceiling, unit: U1, ceiling: gate_attempts}` | Brief rule 1 example "3 under 3 yields one ceiling hit" | `test_reports_a_ceiling_hit__when_a_unit_s_gate_attempts_equal_the_maximum` |
| S1.3 | 1 | `max_gate_attempts` 3, U1 `gate_attempts` 2 | gather | signals `[]` | Brief rule 1 example "`gate_attempts` 2 yields none" | `test_reports_no_signal__when_a_unit_s_gate_attempts_are_under_the_maximum` |
| S1.4 | 1 | `max_gate_attempts` 5; U1 at 3, U3 at 5 | gather | one ceiling naming U3 | D7 "a unit whose `gate_attempts` equals `max_gate_attempts`" (held-out) | `test_reports_the_unit_at_the_ceiling__among_units_under_it` |
| S1.5 | 1 | max mutation rounds 4, U1 at 4 | gather | one `{ceiling, unit: U1, ceiling: mutation_rounds}` | D7; design ceiling facts | `test_reports_a_ceiling_hit__when_a_unit_s_mutation_rounds_equal_the_maximum` |
| S1.6 | 1 | max mutation rounds 4, U1 at 3 | gather | signals `[]` | D7 "equals" | `test_reports_no_signal__when_a_unit_s_mutation_rounds_are_under_the_maximum` |
| S1.7 | 1 | extra review subagents used 2 of 2 | gather | one `{ceiling, unit: null, ceiling: extra_review_subagents}` | D7; design "unit `null`" | `test_reports_a_ceiling_hit_with_no_unit__when_extra_review_subagents_used_equal_the_maximum` |
| S1.7b | 1 | `max_gate_attempts` 0, max mutation rounds 0, extra reviews 0 of 0; U1 at 0 gate attempts, 0 rounds | gather | no signal | Finish review (Decided, Planner): a ceiling hit needs a maximum above zero, so a docs unit with a ceiling of 0 is no hit | `test_reports_no_ceiling_hit__when_the_maximum_is_zero` |
| S1.8 | 1 | one refused `handback` line, guard `handback-exists` | gather | `{type: refused, event: handback, guard: handback-exists}` | D7 "each event marked `refused` with its guard"; design facts | `test_reports_a_refused_event_with_its_event_and_guard` |
| S1.9 | 1 | one refused `stop` line, guard `stop-code-known` | gather | only the refused signal (event `stop`); no stop signal | Design "`stop` … that is not refused" | `test_reports_a_refused_stop_as_refused_only__not_as_a_stop` |
| S1.10 | 1 | one `gate-hold` event, unit U2 | gather | `{type: gate-hold, unit: U2}` | D7; design facts | `test_reports_a_gate_hold_with_its_unit` |
| S1.11 | 1 | `run.json.rebriefs` two entries | gather | rebrief signals index 0, 1 | D7; design "0-based position" | `test_reports_one_rebrief_signal_per_rebriefs_entry__by_its_0_based_index` |
| S1.12 | 1 | events `start`, `gate-advance`, `unit-close` | gather | signals `[]` | D7 lists the signals; these are none | `test_reports_no_signal_for_ordinary_events` |
| S1.13 | 1 | OTHER: stop `one-way-door`. SESSION: gate 3/3, one rebrief, events gate-hold U1, stop `verification-failed`, refused handback, stop `wall-hours` | gather | SESSION stop v-f, stop w-h, refused, gate-hold, rebrief 0, ceiling; then OTHER stop | Design "by session name, then the order above, then file order" | `test_lists_signals_by_session_then_type_then_file_order` |
| S2.1 | 2 | done sessions 100, 110, 120, 400 | gather | exactly `{session: OFFLINE, type: spend-outlier, project: sample, requests: 400, median: 110}` | Brief rule 2 example; 400 > 2×110 = 220; 120 vs median(100,110,400)=110 → 120 ≤ 220 | `SpendOutlierTests.test_flags_the_400_request_session_and_no_other__among_100_110_120_400` |
| S2.2 | 2 | done sessions 100, 110, 900 | gather | no spend-outlier | Brief rule 2 "three finished sessions in all flags none" | `test_flags_none__when_the_project_has_three_finished_sessions_in_all` |
| S2.3 | 2 | done 100, 110, 400, and EXPORT done with no records | gather | none (OFFLINE has two counted others) | Brief rule 2 "no cost on record is left out of the median and never flagged" | `test_leaves_a_session_with_no_cost_on_record_out_of_the_count__so_two_others_flag_none` |
| S2.4 | 2 | 100; 60+50; 120; 150+250 | gather | OFFLINE, requests 400, median 110 | Brief landmine: a session's several session-scope records are summed before the median | `test_sums_every_session_record_of_one_session_before_the_median` |
| S2.5 | 2 | 100/110/120/400 plus a unit-scope record of 500 naming EXPORT | gather | only OFFLINE, median 110 | Design "with `"scope": "session"`" | `test_counts_only_session_scope_records__not_unit_scope_records_naming_the_same_session` |
| S2.6 | 2 | done 100, 110, 120; OFFLINE 900 phase `stopped` | gather | none | D7 "a finished session (`run.json.phase` is `done`)" | `test_neither_counts_nor_flags_a_session_whose_phase_is_not_done` |
| S2.7 | 2 | sample 100, 110, 400; EXPORT 120 in `sample-web` | gather | none | D7 "the same project's other finished sessions" | `test_counts_only_the_same_project_s_sessions` |
| S2.8 | 2 | 100, 110, 120, 220 | gather | none (220 = 2×110) | D7 "more than twice" | `test_flags_none__when_a_session_is_exactly_twice_the_median` |
| S2.9 | 2 | 100, 110, 120, 221 | gather | OFFLINE, 221, median 110 | D7 "more than twice" | `test_flags_a_session_one_request_over_twice_the_median` |
| S2.10 | 2 | 200, 210, 220, 230, 500 | gather | OFFLINE, 500, median 215; no other (230 vs 215, 220 vs 220) | D7 (held-out); **Assumed Q1** | `test_takes_the_mean_of_the_two_middle_values__when_the_others_are_an_even_count` |
| S3.1 | 3 | SESSION no `events.jsonl`; OTHER stop | gather | unread `[SESSION]` with a reason; signals = OTHER's stop | Brief rule 3 | `UnreadSessionTests.test_names_a_session_with_no_events_jsonl_as_unread__and_reads_the_others` |
| S3.2 | 3 | SESSION no `events.jsonl`, one rebrief | gather | unread `[SESSION]`; rebrief index 0 reported | **Assumed Q4** | `test_still_reports_run_json_s_signals__when_events_jsonl_is_missing` |
| S3.3 | 3 | SESSION `run.json` torn JSON; OTHER stop | gather | unread `[SESSION]`; OTHER's stop in signals | Brief rule 3 "an unreadable `run.json`" | `test_names_a_session_whose_run_json_is_not_json_as_unread__and_reads_the_others` |
| S3.4 | 3 | SESSION `run.json` = `not json`, events stop | gather | unread `[SESSION]`; its stop reported | **Assumed Q4** | `test_still_reports_events_jsonl_s_signals__when_run_json_is_not_json` |
| S3.5 | 3 | `run.json` = `["implement"]` | gather | unread `[SESSION]` | Design "non-JSON-object `run.json`" | `test_names_a_session_whose_run_json_is_json_but_not_an_object_as_unread` |
| S3.6 | 3 | events present, no `run.json` | gather | unread `[SESSION]` | **Assumed Q2** | `test_names_a_session_with_no_run_json_as_unread` |
| S3.7 | 3 | events: a stop line, then a torn line | gather | unread `[SESSION]` | Brief rule 3 "a line of `events.jsonl` that is not JSON" | `test_names_a_session_with_an_events_line_that_is_not_json_as_unread` |
| S3.8 | 3 | stop v-f, torn line, stop w-h | gather | both stops reported | **Assumed Q3** | `test_still_reports_the_events_on_lines_around_one_that_is_not_json` |
| S3.9 | 3 | `run.json` a symlink to a file holding a rebrief | gather | unread `[SESSION]`; no rebrief signal | Held-out; **Assumed Q5** | `test_names_a_session_whose_run_json_is_a_symlink_as_unread__without_following_it` |
| S4.1 | 4 | I1 resolved 2026-12-10, source F1 dated 12-09 | gather `--all` | F1 `history`, issue I1 | Brief rule 4 example "dated the 9th is `history`" | `StandingTests.test_reads_an_entry_dated_the_day_before_its_issue_was_resolved_as_history` |
| S4.2 | 4 | same, F1 dated 12-10 | gather `--all` | `history` | Brief rule 4 "dated the 10th is `history`" | `test_reads_an_entry_dated_the_day_its_issue_was_resolved_as_history` |
| S4.3 | 4 | same, F1 dated 12-11 | gather | `recurrence`, I1 | Brief rule 4 "dated the 11th is `recurrence`" | `test_reads_an_entry_dated_the_day_after_its_issue_was_resolved_as_recurrence` |
| S4.4 | 4 | resolved 2026-12-31, F1 dated 2027-01-01 | gather | `recurrence` | D6 "dated after it" (held-out) | `test_reads_an_entry_dated_after_a_year_end_resolution_as_recurrence` |
| S4.5 | 4 | I1 `wont-fix` 12-10, F1 dated 12-11 | gather `--all` | `wont-fix` | Brief rule 4 "A `wont-fix` issue's later entry is `wont-fix`" | `test_reads_a_wont_fix_issue_s_later_entry_as_wont_fix` |
| S4.6 | 4 | I1 `wont-fix` 12-10, F1 dated 12-01 | gather `--all` | `wont-fix` | D6 "whatever the date" | `test_reads_a_wont_fix_issue_s_earlier_entry_as_wont_fix` |
| S4.7 | 4 | I1 open naming F2 only; F1 on disk | gather | F1 `new`, issue null | D6 "`new` when no issue names it" | `test_reads_an_entry_no_issue_names_as_new__with_no_issue` |
| S4.8 | 4 | I1 open naming F1 | gather | `open`, I1 | D6 "`open` when its issue is open" | `test_reads_an_entry_of_an_open_issue_as_open` |
| S4.9 | 4 | F1 in SESSION and OTHER hand-backs; resolved I1 names OTHER's F1 | gather `--all` | SESSION F1 `new`; OTHER F1 `history` | Design "`file` and `id` equal"; D2 "an id local to its file" | `test_matches_a_source_only_on_both_file_and_entry_id` |
| S5.1 | 5 | F1 new, F2 open I1, F3 history/F4 recurrence I2 (resolved 12-10), F5 wont-fix I3, F6 history I4 | gather | entries F1 new, F2 open, F4 recurrence | Brief rule 5; D6 "default output shows `new`, `open` and `recurrence`" | `DefaultViewTests.test_shows_new_open_and_recurrence_entries_by_default__and_leaves_out_history_and_wont_fix` |
| S5.2 | 5 | same | gather `--all` | all six with their standings | Brief rule 5 "one flag shows everything" | `test_shows_every_entry_with_its_standing__under_all` |
| S5.3 | 5 | same | gather | issues I1, I2 (I3, I4 left out) | Brief rule 5 "every issue all of whose entries are left out" | `test_leaves_out_every_issue_all_of_whose_entries_are_left_out__by_default` |
| S5.4 | 5 | same | gather `--all` | issues I1–I4 | Brief rule 5; design "With `--all` every issue shows" | `test_shows_every_issue__under_all` |
| S5.5 | 5 | same | gather | I2 `entries` = `[{file, id: F4, standing: recurrence}]` | **Assumed Q6** | `test_lists_only_an_issue_s_shown_entries_under_it__by_default` |
| S5.6 | 5 | I1 open, sources: one signal | gather | issues `[I1]` | Design; **Assumed Q7** | `test_shows_an_open_issue_with_only_signal_sources__by_default` |
| S5.7 | 5 | I1 resolved, sources: one signal | gather | issues `[]` | Design; **Assumed Q7** | `test_leaves_out_a_resolved_issue_with_only_signal_sources__by_default` |
| S5.8 | 5 | I1 open, sources: one entry no file gathered holds | gather | issues `[I1]` | Rule 5 hides only `history` and `wont-fix`, and an open issue's entries are `open` (end-of-stack review) | `test_shows_an_open_issue_whose_entry_sources_are_not_read_this_run__by_default` |
| S5.9 | 5 | SESSION stop; resolved I1 names that signal | gather | the stop signal still listed | Design "Signals are always shown" | `test_still_reports_a_signal_whose_issue_is_resolved__by_default` |
| S6.1 | 6, 8 | no register | `issue new --title --kind=env --cause` | prints `{"issue": {id I1, status open, fix null, date null, sources []…}}`; register `{"schema": 1, "issues": [that]}` | Brief rule 8 "The first write creates the register"; design | `RegisterWriteTests.test_creates_the_register_with_issue_I1__on_the_first_new_issue` |
| S6.2 | 6 | register I1, I3 | `issue new` | I4; register I1, I3, I4 | Brief rule 6 "allocates the next one"; design "`I<max n + 1>`" | `test_allocates_one_past_the_highest_id__not_one_past_the_count` |
| S6.3 | 6 | I1 with a signal source | `issue link --file --entry=F2` | sources: the signal, then `{file, entry: F2}` | Design "appends that source" | `test_appends_an_entry_source__keeping_the_sources_already_there` |
| S6.4 | 6 | I1, no sources | `issue link --session --signal=gate-hold` | sources `[{session, signal: gate-hold}]` | Design | `test_appends_a_signal_source` |
| S6.5 | 6 | I1 only | `issue link --id=I9 …` | refused naming `I9`; tree unchanged | Brief rule 6 "validates the issue id exists"; **Assumed Q9** (value named) | `RegisterRefusalTests.test_refuses_to_link_an_issue_id_the_register_does_not_hold` |
| S6.5b | 6 | I1 only | `issue resolve --id=I9 …` | refused naming `I9`; unchanged | Brief rule 6; **Assumed Q9** | `test_refuses_to_resolve_an_issue_id_the_register_does_not_hold` |
| S6.6 | 6 | I1 open with a signal source | `issue resolve --id=I1 --fix=sample#12 --date=2026-12-10` | status resolved, fix, date set, sources kept | Brief rule 6; D10; design | `RegisterWriteTests.test_resolves_an_issue_with_its_fix_and_date__keeping_its_sources` |
| S6.7 | 6 | I2 open | `issue wont-fix --fix=sample#14 --date=2026-12-11` | status `wont-fix`, fix, date | Design | `test_marks_an_issue_wont_fix_with_its_fix_reference_and_date` |
| S6.8 | 6 | I1 | `resolve --date=10 Dec 2026` | refused naming `date`; unchanged | Brief rule 6 "the date is a date" | `RegisterRefusalTests.test_refuses_a_resolution_date_that_is_not_a_date__by_name` |
| S6.8b | 6 | I1 | `wont-fix --date=2026-02-30` | refused naming `date` | Brief rule 6 (held-out) | `test_refuses_a_resolution_date_not_on_the_calendar__by_name` |
| S6.9 | 6 | I1 | `resolve` with no `--fix` | refused naming `fix` | Brief rule 6 "carries a fix reference and a date" | `test_refuses_a_resolution_with_no_fix_reference__by_name` |
| S6.9b | 6 | I1 | `wont-fix` with no `--date` | refused naming `date` | Brief rule 6 | `test_refuses_a_wont_fix_with_no_date__by_name` |
| S6.10 | 6 | I1 | `issue reopen --id=I1` | exit 2, stdout empty, stderr names `reopen`; unchanged | Brief rule 6 "the status is one of three"; **Assumed Q8** | `test_refuses_a_status_verb_it_does_not_know__naming_it` |
| S6.11 | 6 | I1 | `resolve --id=issue-1` | refused naming `issue-1` | D13 "id" held to shape; **Assumed Q9** | `test_refuses_an_issue_id_not_written_I_n__by_naming_it` |
| S6.11b | 6 | I1 | `link --entry=F1x` | refused naming `F1x` | D13 (held-out); **Assumed Q9** | `test_refuses_an_entry_id_not_written_F_n__by_naming_it` |
| S6.12 | 6 | I1 | `link --signal=crash` | refused naming `crash` | D13 (held-out); **Assumed Q10** | `test_refuses_a_signal_type_that_is_not_one_of_the_six__by_naming_it` |
| S6.13 | 6 | no register | `issue new --kind=tooling` | refused naming `kind`; register still absent | Brief rule 6 "a wrong value refuses by name"; D13 kind | `test_refuses_a_kind_that_is_not_one_of_the_three__by_name` |
| S6.14 | 6 | register `{"schema": 1, "issues": [` | `issue new` | refused naming `not valid JSON`; unchanged | Brief rule 6 "not valid JSON … refuses … never rewritten" | `test_refuses_a_write_to_a_register_that_is_not_valid_json__and_never_rewrites_it` |
| S6.15 | 6 | register schema 2 | `issue resolve` | refused naming `schema`; unchanged | Brief rule 6 "whose `schema` is unknown" | `test_refuses_a_write_to_a_register_of_an_unknown_schema__and_never_rewrites_it` |
| S6.16 | 6 | torn register; a hand-back entry | gather | refused naming `not valid JSON`; tree unchanged | Brief rule 6 "refuses every command that reads it"; design "gather included" | `test_refuses_gather_when_the_register_is_not_valid_json` |
| S6.17 | 6 | register schema 2 | gather | refused naming `schema` | Brief rule 6; design | `test_refuses_gather_when_the_register_s_schema_is_unknown` |
| S6.18 | 6 | I1 `resolved`, fix `sample#12`, date 2026-12-10 | `issue resolve --id=I1 --fix=sample#20 --date=2026-12-12` | refused naming `I1` and `resolved`, neither `wont-fix` nor `open`; tree unchanged | Rule 6 "a close verb's write checks the issue is open" | `RegisterRefusalTests.test_refuses_to_resolve_an_issue_already_resolved__naming_it_and_its_status` |
| S6.19 | 6 | same | `issue wont-fix` with those flags | refused naming `I1` and `resolved`, neither `wont-fix` nor `open`; unchanged | Rule 6; the line names the status held, not the one the verb would set | `test_refuses_to_mark_a_resolved_issue_wont_fix__naming_it_and_its_status` |
| S6.20 | 6 | I1 `wont-fix`, fix `sample#12`, date 2026-12-10 | `issue resolve` with those flags | refused naming `I1` and `wont-fix`, neither `resolved` nor `open`; unchanged | Rule 6; the line names the status held | `test_refuses_to_resolve_a_wont_fix_issue__naming_it_and_its_status` |
| S6.21 | 6 | same | `issue wont-fix` with those flags | refused naming `I1` and `wont-fix`, neither `resolved` nor `open`; unchanged | Rule 6 | `test_refuses_to_mark_a_wont_fix_issue_wont_fix_again__naming_it_and_its_status` |
| S6.22 | 6 | I1 `resolved` 2026-12-10, source `(SESSION, stop)` | `issue link --session=SESSION --signal=gate-hold` | exit 0; sources `(SESSION, stop)` then `(SESSION, gate-hold)`; status, fix and date as given | Rule 6 checks only a close verb; the tune skill links a note to a resolved issue as history | `RegisterWriteTests.test_links_a_signal_source_to_a_resolved_issue__keeping_its_fix_and_date` |
| S6.23 | 6 | I1 `wont-fix` 2026-12-10, no sources | `issue link --file --entry=F2` | exit 0; sources `[{file, entry: F2}]`; status, fix and date as given | Rule 6 checks only a close verb; the tune skill links a note to a wont-fix issue | `test_links_an_entry_source_to_a_wont_fix_issue__keeping_its_fix_and_date` |
| S7.1 | 7 | open I1: F1 10 min, Owner 5; F2 20 min, Owner absent | gather | issue exactly: title, kind, cause, status open, fix/date null, entries F1, F2 `open`, signals 0, `minutes_lost {total 30, uncounted 0}`, `owner_minutes {total 5, uncounted 1}` | Brief rule 7 example; design issue shape | `IssueSumTests.test_sums_10_and_20_minutes_lost__and_owner_minutes_5_with_one_not_given` |
| S7.2 | 7 | F1 7/Owner 3; F2 8/Owner unknown; F3 unknown/Owner absent | gather | `{15, 1}` and `{3, 2}` | Brief rule 7 "`unknown` or not given" (held-out) | `test_counts_unknown_values_as_uncounted_in_both_sums` |
| S7.3 | 7 | resolved 12-10: F1 12-09 40 min, F2 12-11 15 min | gather | minutes lost `{15, 0}` | Brief rule 7 "counted entries"; design "shown entries" | `test_sums_only_the_shown_entries__by_default` |
| S7.4 | 7 | same | gather `--all` | `{55, 0}` | Design "With `--all` … its sums run over all its entries" | `test_sums_every_entry__under_all` |
| S7.5 | 7 | I1 sources: one entry, two signals | gather | `signals` 2 | Design "count of signal sources" | `test_counts_an_issue_s_signal_sources` |
| S8.1 | 8 | no friction root anywhere | `issue new` | refused naming `friction_root`; tree unchanged | Brief rule 8; D5 "refuses naming the key" | `RegisterRefusalTests.test_refuses_a_write_naming_friction_root__when_none_is_set` |
| S8.2 | 8 | friction root only in `$ROBOWRIGHT_FRICTION_ROOT` | `issue new` | I1 written there | Design "friction root resolved as gather resolves it" (held-out) | `RegisterWriteTests.test_writes_under_ROBOWRIGHT_FRICTION_ROOT__without_the_flag` |
| S8.3 | 8 | friction root, no register, one entry | gather | issues `[]`; F1 `new` | Brief rule 8 "an absent register reads as no issues" | `test_reads_an_absent_register_as_no_issues__every_entry_new` |
| S9.1 | 3, 9 | hand-back, session with events and rebrief, ledger, register | gather `--all` | scratch tree byte-identical | Brief rules 3, 9; D8 | `WritesOnlyRegisterTests.test_gather_all_leaves_every_session_folder_ledger_register_and_note_unchanged` |
| S9.2 | 9 | no register | `issue new` | the only changed path is `issues.json` (no temp left) | Brief rule 9; design atomic write | `test_issue_new_adds_the_register_and_nothing_else__leaving_no_temp_file` |
| S9.3 | 9 | register I1 | `issue resolve` | only `issues.json` changed | Brief rule 9; design | `test_issue_resolve_rewrites_the_register_and_nothing_else__leaving_no_temp_file` |
| C.1 | 11 | minutes lost `999999` | gather | `minutes_lost` 999999; nothing unreadable | U1 gate, six-digit bound (U1 design `[0-9]{1,6}`) | `MinutesBoundTests.test_reads_minutes_lost_of_999999__the_longest_count_the_form_takes` |
| C.2 | 11 | F1, F2 `1000000`, F3 | gather | unreadable (line 12); entries F1, F3 | U1 rule 3; U1 gate bound | `test_reports_minutes_lost_of_1000000_as_unreadable__and_reads_its_neighbours` |
| C.3 | 11 | heading `… · Build waited on a prompt` + 50,000 spaces | gather (30 s timeout) | title `Build waited on a prompt` | U1 gate; U1 design "title stripped" | `LongHeadingTests.test_reads_a_heading_whose_title_trails_50000_spaces__with_the_title_stripped` |
| C.4 | 11 | title `Build waited` + 200,000 spaces + `on a prompt` | gather (30 s timeout) | F1 read; title starts `Build waited `, ends ` on a prompt` | U1 gate "must not go quadratic" (held-out) | `test_reads_a_heading_whose_title_words_are_200000_spaces_apart__in_time` |
| V.1 | 1, 3 | events: stop code `not a code`, then stop `wall-hours` | gather | signals only the `wall-hours` stop; unread `[SESSION]` | D13; session-inputs "a test that a wrong shape is refused" (gate review) | `SignalShapeTests.test_names_a_session_whose_stop_code_is_not_a_name_as_unread__and_gives_that_line_no_signal` |
| V.2 | 1 | `max_gate_attempts` 1, U1 `gate_attempts` `true` | gather | signals `[]` | D13 "whole-number" counts (gate review) | `SignalShapeTests.test_reads_a_boolean_gate_attempts_as_no_count__so_true_under_a_maximum_of_1_is_no_ceiling` |
| V.3 | 6 | register I1 status `closed`, fix and date set | gather | refused naming `status`; tree unchanged | Rule 6 "the status is one of three" (gate review) | `RegisterShapeTests.test_refuses_a_register_holding_a_status_that_is_not_one_of_three__by_name` |
| V.4 | 6 | register I1 `resolved`, date null | gather | refused naming `date` | Rule 6 "carries a fix reference and a date" (gate review) | `test_refuses_a_register_holding_a_resolved_issue_with_no_date__by_name` |
| V.5 | 6 | register I1 `resolved`, fix null | gather | refused naming `fix` | Rule 6 (gate review) | `test_refuses_a_register_holding_a_resolved_issue_with_no_fix__by_name` |
| V.6 | 6 | register I1 kind `tooling` | gather | refused naming `kind` | D13 kind (gate review) | `test_refuses_a_register_holding_a_kind_that_is_not_one_of_the_three__by_name` |
| V.7 | 6 | register source `{file: ["x"], entry: F1}` | gather | refused naming `source`, exit 2, no traceback | D4 "refuses by name" (gate review) | `test_refuses_a_register_whose_source_file_is_not_a_string__by_name_and_without_a_traceback` |
| V.8 | 6 | register source entry `G1` | gather | refused naming `source` | D13 entry id (gate review) | `test_refuses_a_register_whose_source_entry_is_not_an_entry_id__by_name` |
| V.9 | 6 | register source signal `crash` | gather | refused naming `source` | D13 (gate review) | `test_refuses_a_register_whose_source_signal_is_not_one_of_the_six__by_name` |
| V.10 | 6 | register I1 | `issue link --session=../up --signal=stop` | refused naming `../up`; tree unchanged | D13 (gate review) | `test_refuses_to_link_a_session_that_is_not_a_directory_name__naming_it` |
| V.11 | 6 | register I999999 | `issue new` | refused naming `I1000000`; tree unchanged | D4 "every write is validated" (gate review 2) | `RegisterShapeTests.test_refuses_a_new_issue_whose_next_id_would_leave_the_I_n_form__naming_it` |
| V.12 | 6 | register with two issues `I1` | gather | refused naming the id `twice` | D4 "each issue: an id" (gate review 2) | `test_refuses_a_register_holding_one_id_twice__by_name` |
| V.13 | 6 | register schema `true` | `issue new` | refused naming `schema`; tree unchanged | Brief rule 6 "whose `schema` is unknown"; SECURITY.md "exactly 1" (end-of-stack review) | `test_refuses_a_write_to_a_register_whose_schema_is_true__and_never_rewrites_it` |
| V.14 | 6 | register schema `1.0` | gather | refused naming `schema` | Brief rule 6; SECURITY.md "exactly 1" (end-of-stack review) | `test_refuses_gather_when_the_register_s_schema_is_a_float` |
| V.15 | 6 | register I1 holding a `{session, signal: gate-hold}` source | `issue link` the same pair | refused naming `already`; tree unchanged | D4 "every write is validated"; a repeat counts as a second signal (end-of-stack review) | `test_refuses_a_source_the_issue_already_holds__by_naming_it` |

Every refusal row's `assertRefused` also asserts exit 2, empty stdout, exactly one stderr line
starting `refused:` (except S6.10, Q8), and every refusal row compares the whole scratch tree
before and after.

## API assumed

```
friction.py gather [--sessions-root=DIR] [--projects-root=DIR] [--friction-root=DIR] [--accounting-root=DIR] [--all]
friction.py issue new      [--friction-root=DIR] --title=T --kind=env|robowright|process --cause=C
friction.py issue link     [--friction-root=DIR] --id=I<n> --file=PATH --entry=F<n>
friction.py issue link     [--friction-root=DIR] --id=I<n> --session=NAME --signal=stop|refused|gate-hold|rebrief|ceiling|spend-outlier
friction.py issue resolve  [--friction-root=DIR] --id=I<n> --fix=REF --date=YYYY-MM-DD
friction.py issue wont-fix [--friction-root=DIR] --id=I<n> --fix=REF --date=YYYY-MM-DD
```

- `$ROBOWRIGHT_ACCOUNTING_ROOT`; launch.json `accounting_root` (`~/` against `$HOME`).
- Files read: `<sessions>/*/run.json` (`project`, `phase`, `max_gate_attempts`,
  `verification.{max_mutation_rounds_per_unit, max_extra_review_subagents, extra_review_subagents_used}`,
  `rebriefs`, `units[].{id, gate_attempts, mutation_rounds}`); `<sessions>/*/events.jsonl` (`event`,
  `code`, `unit`, `refused`, `guard`); `<accounting>/records.jsonl` (`scope`, `unit`, `requests`);
  `<friction>/issues.json`.
- gather output adds `roots.accounting`; `entries[].standing`, `entries[].issue`; `signals[]`
  (`session`, `type`, plus `code` | `event`,`guard` | `unit` | `index` | `unit`,`ceiling` |
  `project`,`requests`,`median`); `unread[]` (`session`, `reason`); `issues[]` (`id`, `title`, `kind`,
  `cause`, `status`, `fix`, `date`, `entries[]` {`file`, `id`, `standing`}, `signals`, `minutes_lost`
  {`total`, `uncounted`}, `owner_minutes` {`total`, `uncounted`}).
- Register: `{"schema": 1, "issues": [{id, title, kind, cause, status, fix, date, sources: [{file, entry} | {session, signal}]}]}`.
- A write prints `{"issue": {...}}` and exits 0; a refusal exits 2, prints nothing on stdout and one
  stderr line `refused: …`.

## owner_git.py · a project's declared base, and the branch-name check

    python3 skills/robowright/scripts/test_owner_git.py DeclaredBaseTests BranchNameCheckTests

A project declares its project branch for a repository as `base` on that repository's `robowright.json.repos[]` entry:
a local branch name, absent or `null` meaning the base ref. One function reads it, `owner_git.declared_base(project_dir,
repo)`, and `accept.sh` reaches it through `owner_git.py declared-base <project_dir> <repo>`. Every name is held to one
named check, `owner_git.branch_name_problem(name)`: at most 255 bytes, nothing `rw_git.UNWRITABLE` refuses, no leading
`-`, and accepted by `git check-ref-format refs/heads/<name>`. Source: the project-branch brief, U1 rules 1, 2 and 10,
D1, D2, D10–D12. Rows marked Assumed are the spec writer's defaults (Q3–Q5, Q8, Q11 in the unit's evidence).

Fixture: the suite's `OwnerGitCase`; `projects/sample/robowright.json` rewritten per row, its entry naming `repo` as
`sample-repo`. "The subcommand" is `owner_git.py declared-base <project folder> <repo>`.

| # | Rule | Given | When | Then | Expected value from | Test |
|---|---|---|---|---|---|---|
| PB-O1 | one reader | the entry declares `integration/sample` | the subcommand | exit 0; stdout exactly `integration/sample\n` | D11. **Assumed (Q3)**: the line | `test_declared_base__prints_the_branch_the_projects_entry_for_the_repository_declares` |
| PB-O2 | absent is none | the entry has no `base` | the subcommand | exit 0; stdout `\n` | Language: "Absent means the base ref". **Assumed (Q3)** | `test_declared_base__prints_an_empty_line_when_the_entry_declares_none` |
| PB-O3 | null is none | `base` `null` | the subcommand | exit 0; stdout `\n` | U1 rule 1. **Assumed (Q3)** | `test_declared_base__prints_an_empty_line_when_base_is_null` |
| PB-O4 | per repository | `base` only on another repository's entry | the subcommand for `repo` | exit 0; `\n` | Language: the entry "for a repository". **Assumed (Q11)** | `test_declared_base__reads_no_base_another_repositorys_entry_declares` |
| PB-O5 | same directory | the entry's `path` reaches `repo` through a link; `base` `integration/sample` | the subcommand with `repo`'s path | exit 0; `integration/sample\n` | **Assumed (Q11)**: compared as `configured_repos` compares | `test_declared_base__matches_an_entry_whose_path_names_the_repository_through_a_link` |
| PB-O6 | no settings is none | a project folder with no `robowright.json`; a folder that does not exist | the subcommand | exit 0; `\n` | D10: a standalone brief "behaves as today". **Assumed (Q5)** | `test_declared_base__prints_an_empty_line_for_a_project_folder_with_no_settings` |
| PB-O7 | the check holds | `base` `-x`, `a..b`, `x@{-1}`, `""`, `7` | the subcommand | exit 2; stdout empty; stderr names the file and `` `base` `` | D12: "the declared base wherever it is read". **Assumed (Q4)** | `test_declared_base__refuses_a_base_that_fails_the_branch_name_check` |
| PB-O8 | no link followed | `robowright.json` a link to a declaring file | the subcommand | exit 2; stdout empty | the brief's hotspot: "read without following a link". **Assumed (Q4)** | `test_declared_base__refuses_a_settings_file_that_is_a_link` |
| PB-O9 | unreadable refuses | `robowright.json` not JSON | the subcommand | exit 2; stdout empty | **Assumed (Q4)**: read as none, it would land a project's unit on the base ref (D10's why) | `test_declared_base__refuses_a_settings_file_that_is_not_json` |
| PB-O10 | a free name | `integration/sample`, `team-a/epic_1`, `main`, a 255-byte name | `branch_name_problem` | `None` | D2, D12. **Assumed (Q8)**: the return | `test_branch_name_problem__accepts_a_free_name_up_to_255_bytes` |
| PB-O11 | one named check | `-x`, `a..b`, `x@{-1}`, `""`, 256 bytes, `intégration/sample`, `a b`, a tab, `~`, `^`, `:`, `?`, `*`, `[`, `\`, `x.lock`, `/x`, `x/`, `a//b`, `.x`, `x.`, `7`, `null` | `branch_name_problem` | a non-empty reason | D12, each clause, and its cost: "a name outside printable ASCII is refused". **Assumed (Q8)** for `7`, `null` | `test_branch_name_problem__refuses_each_name_the_check_names` |
| PB-O12 | the function | `sample` declares `integration/sample` for `repo`; `other` unnamed | `declared_base` for each | `"integration/sample"`, then `None` | D11: "`role_grants.py` and the dashboard import it" | `test_declared_base__the_function_returns_the_branch_or_none` |
| PB-O13 | the function refuses | `base` `a..b` | `declared_base` | raises `DeclarationRefused` | D12. **Assumed (Q4)** | `test_declared_base__the_function_raises_on_a_base_that_fails_the_check` |
| PB-O14 | a linked projects root | `sample` declares `integration/sample`; the project folder is named through a link to the projects root | the subcommand | exit 0; `integration/sample\n` | Held-out example (U1 rule 1): the root's own link is resolved as `named_repos` resolves it; a link at the project folder or the file still refuses | `test_declared_base__reads_a_project_folder_reached_through_a_linked_projects_root` |
