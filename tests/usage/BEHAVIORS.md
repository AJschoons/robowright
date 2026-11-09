# Plan-usage tap, reader and guard — behaviour table

Written before the code, from the usage-tap brief (2026-09-21) and the
status-line doc (https://code.claude.com/docs/en/statusline.md, read 2026-09-21). `Assumed` rows
are defaults taken unattended; each one changes a Then if the Owner answers otherwise.

Paths: `$CLAUDE_USAGE_DIR` (default `~/.claude/usage`) holds `latest.json` (the tap's or `claude-usage --record`'s
reading), `plan.json` (`--record`'s plan facts) and `guard.json` (`usage-guard --watch`'s heartbeat). Row prefixes:
T tap, U reader, G guard, R record, A absent and unknown windows, C per-window `--check`, M margin, H heartbeat.
The sessions root holds the Robowright Sessions: `usage-guard --runs-root <dir>` (repeatable), else
`$ROBOWRIGHT_SESSIONS_ROOT`, else `sessions_root` in `~/.claude/robowright/launch.json` — no default;
with none of them the guard refuses by name (G7).

## Tap — `skills/robowright/scripts/usage-tap.py` (statusLine.command)

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| T1.1 | records every present window | 5h 23.5% resets R1, 7d 41.2% resets R2, session s1 | the tap runs | latest.json holds both windows' pct and resets_at, session_id s1, captured_at within 5s of now | brief, Deliverable 1 |
| T1.2 | a missing window is not invented | only 7d 41.2% | the tap runs | latest.json has seven_day and no five_hour | doc: "each window may be independently absent" |
| T2.1 | no rate_limits leaves the file alone | a prior latest.json | the tap runs on input with no rate_limits | latest.json byte-identical | brief: "leaves the previous file untouched" |
| T3.1 | a re-render with no new API response does not refresh the stamp | session s1 wrote at api_duration 2300; latest.json then back-dated 20 min | s1 runs again with api_duration 2300 | latest.json unchanged | Assumed: the doc lists re-run triggers with no API call (permission mode, a passed `resets_at`, `refreshInterval`); re-stamping those would pass stale numbers off as fresh |
| T3.2 | a new API response does refresh it | as T3.1 | s1 runs with api_duration 2900 | captured_at within 5s of now | brief, Deliverable 1 |
| T4.1 | prints one short line | Opus, context 34%, 5h 23.5%, 7d 41.2% | the tap runs | stdout is exactly one line containing `Opus`, `34%`, `5h 24%`, `7d 41%` | brief lists the four fields; Assumed: whole percents, `5h`/`7d` labels |
| T4.2 | absent windows print as `--` | no rate_limits | the tap runs | line contains `5h --` and `7d --` | Assumed |
| T5.1 | never errors visibly | stdin is not JSON | the tap runs | exit 0, one non-empty line, no stderr, no latest.json | brief: "never errors visibly, always exits 0" |
| T5.2 | a write failure is swallowed | CLAUDE_USAGE_DIR is a regular file | the tap runs with rate_limits | exit 0, the line printed, no stderr | brief, same |

## Reader — `claude-usage`

Exit codes (Assumed numbering; the brief asks only that they are distinct): 0 ok · 1 over
threshold · 2 usage error (argparse's own) · 3 stale · 4 missing.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| U1.1 | prints pct, local reset time and age | fresh: 5h 23.5% resets 2100-01-01 00:00 UTC, TZ=UTC | `claude-usage` | exit 0; output has `23.5%`, `2100-01-01 00:00`, and `age` | brief, Deliverable 2 |
| U2.1 | `--json` for scripts | as U1.1 | `--json` | JSON with `state: ok`, `windows.five_hour.used_percentage 23.5`, `age_seconds` a number | brief |
| U3.1 | at the threshold is over | fresh 5h 90.0 | `--check 90` | exit 1 | brief: "at or above" |
| U3.2 | just under is ok | fresh 5h 89.9, 7d 10 | `--check 90` | exit 0 | brief |
| U3.3 | any window counts | fresh 5h 10, 7d 95 | `--check 90` | exit 1 | brief: "any window" |
| U4.1 | stale is never "under" | 5h 10 captured 16 min ago | `--check 90` | exit 3, output says stale | brief: default 15 min; stale never reported as under |
| U4.2 | stale wins over over | 5h 95 captured 16 min ago | `--check 90` | exit 3 | brief: the guard acts only on fresh data |
| U4.3 | the age is a flag | 5h 10 captured 16 min ago | `--check 90 --max-age 30` | exit 0 | brief: "flag-set age"; Assumed: minutes |
| U5.1 | missing file | no latest.json | `--check 90` | exit 4 | brief |
| U5.2 | an unreadable file counts as missing | latest.json is `{not json` | `claude-usage` | exit 4 | Assumed |
| U6.1 | a window past its reset is not counted | fresh; 5h 95 reset 1 min ago; 7d 40 | `--check 90` | exit 0 | Assumed, from the doc: Claude Code drops a window once `resets_at` passes |
| U6.2 | nothing current left is stale, not ok | fresh; only 5h 40, reset 1 min ago | `--check 90` | exit 3 | Assumed; brief: never "under" without data |

## Guard — `usage-guard`

Non-terminal = `run.json` `phase` is anything but `done` (`robowright/STATES.md`: only `done`
is terminal; `stopped` is resumable). A directory without a readable `run.json` is not a Robowright
Session. Exit codes match the reader's.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| G1.1 | STOP into every non-terminal session | fresh 5h 91; sessions A implement, B stopped, C done | `--once` | A and B have STOP; C has none; exit 1 | brief, Deliverable 3 |
| G1.2 | the STOP is one line naming window, pct, reset | as G1.1, TZ=UTC, 5h resets 2100-01-01 00:00 UTC | `--once` | A/STOP is one line containing `five_hour`, `91`, `2100-01-01 00:00` | brief |
| G1.4 (held out) | every window over is named | fresh 5h 92, 7d 96 resets 2099-12-31 23:00 UTC | `--once` | the STOP line names both windows, both pcts, both resets | brief: the line names "the window"; Assumed: all of them when two are over |
| G1.3 | at the threshold is over | fresh 5h 90.0; A implement | `--once` | A has STOP | brief |
| G2.1 | never overwrites a STOP | A already has STOP `the Owner's own` | `--once` at 5h 95 | A/STOP still reads `the Owner's own` | brief: idempotent |
| G3.1 | under writes nothing | fresh 5h 89, 7d 50; A implement | `--once` | no STOP; exit 0 | brief |
| G3.2 | the threshold is a flag | fresh 5h 85; A implement | `--once --threshold 80` | A has STOP | brief |
| G4.1 | stale writes nothing and warns | 5h 95 captured 16 min ago; A implement | `--once` | no STOP; output has `stale`; exit 3 | brief |
| G4.2 | missing writes nothing and warns | no latest.json; A implement | `--once` | no STOP; output has `missing`; exit 4 | brief |
| G5.1 | a directory that is not a session is skipped | a dir with no run.json | `--once` at 5h 95 | no STOP there | Assumed |
| G6.1 | `--watch` acts when usage crosses between polls | 5h 50; A implement | `--watch 1`, then latest.json rewritten to 5h 95 | A has STOP within 5 s | brief: `--watch <seconds>` |

### Guard — the sessions root

Written before the code, from the onboarding brief (2026-09-25: decisions D3 and D4, rules R1 and R2).
An empty `$ROBOWRIGHT_SESSIONS_ROOT` is absent; an empty or non-string `sessions_root` is absent.
launch.json's root is read as the launcher reads it (`run-launch.sh:358`): a leading `~/` is `$HOME`
followed by everything after the `~`; a bare `~` or `~user/…` is read as written, against the cwd.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| G7.1 | `--runs-root` wins | fresh 5h 95; a session under each of the flag root, the env root, and launch.json's `~/file-root` | `--once --runs-root <flag root>` | STOP in the flag root's session only | brief R1: "with `--runs-root <dir>` uses that dir"; D3 |
| G7.2 | `--runs-root` is repeatable | fresh 5h 95; a session under each of two roots | `--once --runs-root <a> --runs-root <b>` | STOP in both | D3: "`--runs-root` (repeatable)" |
| G7.3 | the env root wins over launch.json | fresh 5h 95; a session under the env root and under launch.json's root | `--once` | STOP under the env root only | brief R1: "with none, `$ROBOWRIGHT_SESSIONS_ROOT`" |
| G7.4 | launch.json's `sessions_root` is read | fresh 5h 95; no flag, no env; launch.json names an absolute root; a session there and one at the old default `~/Projects/robowright-sessions` | `--once` | STOP under launch.json's root; none at the old default | brief R1: "with neither, `launch.json`'s `sessions_root`"; D3: the default "is deleted" |
| G7.5 | an empty env var is absent | fresh 5h 95; env root `""`; launch.json names a root; a session in the cwd | `--once` | STOP under launch.json's root; none in the cwd | brief R1: "an empty env var is absent" |
| G7.6 | nothing configured is a refusal by name | 5h 100; no flag, env or launch.json; a session at the old default and one in the cwd | `--once` | exit 2; stderr is one line naming launch.json, `ROBOWRIGHT_SESSIONS_ROOT` and `--runs-root`; no STOP anywhere | brief R1: "exits 2 and writes no `STOP` — even at 100% usage"; D3. Assumed: launch.json named as `~/.claude/robowright/launch.json` or `$HOME` expanded — either names the file |
| G7.7 | an empty env var with no launch.json refuses | 5h 100; env root `""`; a session in the cwd | `--once` | as G7.6's refusal; no STOP in the cwd | brief R1: "an empty env var is absent" |
| G7.8 | an empty `sessions_root` refuses | 5h 100; `sessions_root: ""`; a session in the cwd | `--once` | as G7.6's refusal; no STOP | brief R1: "an empty … `sessions_root` is absent" |
| G7.9 | a non-string `sessions_root` refuses | 5h 100; `sessions_root` 5, a list, null, an object | `--once` | as G7.6's refusal, each | brief R1: "non-string `sessions_root` is absent" |
| G7.10 | a launch.json that does not parse refuses | 5h 100; launch.json is `{"sessions_root": "~/x",` | `--once` | as G7.6's refusal (so no traceback) | D3: "the shape at `spend-guard.py:197-228`" — an unreadable file gives no root |
| G7.11 | `--watch` refuses once | 5h 100; nothing configured | `--watch 1` | exits within 10 s with G7.6's refusal | brief R1's refusal is not limited to `--once`; D3 "exit 2" |
| G7.12 | a configured root that does not exist holds no sessions | fresh 5h 95; launch.json names a dir not created | `--once` | exit 1 (over); no traceback | brief hotspot: "a root that does not exist must yield no sessions and no traceback"; exit 1 is "at or over" (`usage-guard:17`) |
| G7.13 | `--help` says the new precedence | nothing configured | `--help` | exit 0; names `--runs-root`, `ROBOWRIGHT_SESSIONS_ROOT`, `launch.json`, `sessions_root`; not `Projects/robowright-sessions` | D3: "`usage-guard:15` … say the new precedence"; the default "is deleted" |
| G7.14 | a launch.json that cannot be read refuses | 5h 100; launch.json is a directory; a session in the cwd | `--once` | as G7.6's refusal (so no traceback); no STOP in the cwd | D3: "the shape at `spend-guard.py:197-228`", whose reader the Lead's R5.4 pins; added 2026-09-26 (PLAN-REVIEW §4 item 4) |
| G7.15 | a launch.json that is not an object refuses | 5h 100; launch.json is `[]`; a session in the cwd | `--once` | as G7.6's refusal (so no traceback); no STOP in the cwd | D3, as G7.14; the Lead's R5.5; added 2026-09-26 (PLAN-REVIEW §4 item 4) |
| G8.1 | `~//abs` is `$HOME/abs` | fresh 5h 95; `sessions_root: "~//abs"`; a session at `$HOME/abs/sample-001-x` | `--once` | STOP there | brief R2; D4: "`~//abs` names the directory `$HOME/abs`" |
| G8.2 | `~/abs` is `$HOME/abs` | as G8.1 with `"~/abs"`; a session at `<cwd>/~/abs` too | `--once` | STOP at `$HOME/abs`'s session only | brief R2: "The same four with `~/abs` behave the same"; D4 |
| G8.3 | a bare `~` is read as written | fresh 5h 95; `sessions_root: "~"`; a session in `$HOME` and one in `<cwd>/~` | `--once` | STOP in `<cwd>/~`'s only | D4: "Bare `~` … stay read as written" |
| G8.4 | `~user/abs` is read as written | fresh 5h 95; `sessions_root: "~root/abs"`; a session at `<cwd>/~root/abs` | `--once` | STOP there | D4: "`~user/x` stay read as written" |

## Record — `claude-usage --record <file|->` (the Desktop app's reading)

Written before the code, from the usage-reading brief (2026-11-05: decisions D1–D3 and D7, rules R1–R6).
`--record` reads the text of the Desktop app's own usage tool, an object whose `plan` holds `status`,
`plan`, `windows` and `extraUsage`. It writes `latest.json` (`source: desktop-app`) and `plan.json` beside it.
Labels match exactly: `5-hour limit` → `five_hour`, `Weekly · all models` → `seven_day`, and `Weekly · <Model>`
(U+00B7, a space each side, 1–40 printable characters) → model window `<Model>`. Anything else refuses the
whole reading. A refusal exits 2 with one stderr line, and both files stay byte-identical (or absent). Fixtures
are invented values in the tool's shape. "Prior files" means a tap reading in `latest.json` and an earlier
`plan.json` listing `five_hour` absent.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| R1.1 | a full app reading is recorded in D3's shape | `5-hour limit` 12.5 resetting in 3 h (`…Z`); `Weekly · all models` 34 resetting `2099-12-31T23:30:00-01:30`; `Weekly · Fable` 15 resetting `2100-01-01T00:00:00Z`; plan `Sample Plan`, extra usage on; extra top-level `context`, `version` | `--record <file>` | exit 0; `latest.json` keys exactly `captured_at source plan extra_usage five_hour seven_day model_windows`; `captured_at` within 5 s; `source` `desktop-app`; `five_hour` `{12.5, now+3h}`; `seven_day` `{34, 4102448400}` (2100-01-01T01:00Z); `model_windows` `{"Fable": {15, 4102444800}}` | brief R1; D3: "carries `plan` … `extra_usage` … `model_windows` … and no `session_id`. The gate windows keep today's keys"; D2: "stored as epoch seconds", "`context` and every other top-level key are ignored" |
| R1.2 | prints the report of the reading just recorded | prior tap reading 5h 77.5, 7d 66; app 5h 12.5, 7d 34 | `--record <file>` | exit 0; stdout has `five_hour`, `12.5%`, `seven_day`, `34%`, `age`; no `77.5%` | brief R1: "then prints the normal report (so the Lead sees the numbers in the same call)" |
| R1.3 | model windows keep the app's order | windows 5h, weekly, `Weekly · Quill` 61, `Weekly · Fable` 15 | `--record <file>` | `model_windows` keys in order `Quill`, `Fable` | brief R6: "in the order recorded" |
| R1.4 | the write leaves nothing else behind | empty usage dir | `--record <file>`, full reading | the usage dir holds exactly `latest.json`, `plan.json` | D3: "Both written with the tap's atomic replace" |
| R1.5 | a missing usage dir is created | no usage dir | `--record <file>`, full reading | exit 0; both files exist | Assumed: created as the tap creates it (`usage-tap.py` `os.makedirs`), since a Desktop-only machine may never have run the tap |
| R2.1 | no 5-hour window is `five_hour` absent | windows weekly 34, `Weekly · Fable` 15 | `--record <file>` | `latest.json` has `seven_day`, no `five_hour`; `plan.json` `absent` `["five_hour"]` | brief R2 |
| R2.2 | both gate windows is nothing absent | prior files (`absent: ["five_hour"]`); full reading | `--record <file>` | `plan.json` `absent` `[]` | brief R2: "a reading with both gate windows writes `absent: []`" |
| R2.3 | no weekly all-models window is `seven_day` absent | windows 5h 12.5, `Weekly · Fable` 15 | `--record <file>` | no `seven_day` in `latest.json`; `absent` `["seven_day"]` | D3: "`absent`: [<gate window keys the app's card did not show>]" |
| R2.4 | only model windows lists both absent | windows `Weekly · Fable` 15 only | `--record <file>` | neither gate key in `latest.json`; `absent` holds `five_hour` and `seven_day`, any order | D3, as R2.3 |
| R2.5 | `plan.json` is D3's shape | full reading, plan `Sample Plan`, extra usage off | `--record <file>` | keys exactly `recorded_at source plan extra_usage absent`; `recorded_at` within 5 s; `source` `desktop-app`; `plan` `Sample Plan`; `extra_usage` false | brief R2; D3: "`{"recorded_at", "source": "desktop-app", "plan", "extra_usage", "absent"}`" |
| R3.1 | `unavailable` refuses | prior files; `status` `unavailable` | `--record <file>` | refused; the line has `unavailable` | brief R3; D2: "`plan.status` other than `ok` refuses …, the line naming the status" |
| R3.2 | `not_applicable` refuses | prior files; `status` `not_applicable` | `--record <file>` | refused; the line has `not_applicable` | brief R3; D2, as R3.1 |
| R3.3 | any other status, or none, refuses | prior files; `status` `paused`; no `status` | `--record <file>` | refused; the line has `paused`; `status` | D2: "other than `ok` refuses"; "one line naming the field" |
| R3.4 | a label outside the three shapes refuses, quoted | prior files; a window labelled `Monthly limit`, `5-hour Limit`, `5 hour limit`, `weekly · all models`, `Weekly - Fable`, `Weekly • Fable` (U+2022), `Weekly·Fable`, `Weekly ·Fable`, `Weekly· Fable` | `--record <file>` | refused, each; the line has the label | brief R3: "the line quotes the label"; D2: "Labels are matched exactly … U+00B7 with a space each side"; hotspot: "a hyphen, a bullet (U+2022) or no spaces is a different label and refuses" |
| R3.5 | a model name not 1–40 printable characters refuses | prior files; `Weekly · ` + 41 × `F`; `Weekly · ` (empty); `Weekly · Fa<tab>ble` | `--record <file>` | refused, each | D2: "`<Model>` 1–40 printable characters" |
| R3.6 | the over-long label is quoted | prior files; `Weekly · ` + 41 × `F` | `--record <file>` | refused; the line has the label | brief R3: "the line quotes the label" |
| R3.7 | a window with no string label refuses | prior files; a window with no `label`; `label` 5 | `--record <file>` | refused, each; the line has `label` | D2: "Anything else refuses … one line naming the field or label" |
| R3.8 | `percentUsed` is a finite number 0–100 | prior files; 5h `percentUsed` `"8"`, `true`, -1, 100.5, NaN, Infinity, missing; a model window at 101 | `--record <file>` | refused, each; the line has `percentUsed` | brief R3; D2: "a finite number 0–100 (`bool` excluded)" |
| R3.9 | `resetsAt` is an ISO instant with an offset | prior files; 5h `resetsAt` `2100-01-01T00:00:00`, `2100-01-01`, `in 3 hr`, `""`, 4102444800, null, missing; a model window offset-less | `--record <file>` | refused, each; the line has `resetsAt` | brief R3; D2: "an offset-less string refuses"; hotspot: "a naive timestamp … must be refused" |
| R3.10 | `windows` is a list | prior files; `windows` `{}`, a string, null, missing | `--record <file>` | refused, each; the line has `windows` | brief R3: "`windows` not a list" |
| R3.11 | `plan` is an object | prior files; `plan` a string, `[]`, null, missing | `--record <file>` | refused, each; the line has `plan` | brief R3: "`plan` not an object" |
| R3.12 | the plan's name is a string | prior files; `plan.plan` 5, null, missing | `--record <file>` | refused, each; the line has `plan` | D2: "`plan` (string)" |
| R3.13 | `extraUsage` is an object with a bool `enabled` | prior files; `extraUsage` missing, `true`, `{"enabled": "yes"}`, no `enabled` | `--record <file>` | refused, each; the line has `extraUsage` | Assumed: D2 lists `extraUsage` (`{enabled, …}`) in the shape and D3 stores `extra_usage` as a bool; "anything else refuses" |
| R3.14 | a label shown twice refuses, quoted | prior files; `5-hour limit` twice; `Weekly · Fable` twice | `--record <file>` | refused, each; the line has the repeated label | Assumed: two numbers for one window cannot be recorded without a guess; the note: the writer "must refuse what it does not recognise, never guess" |
| R3.15 | input that is not JSON refuses | prior files; file `{"plan": {"status": "ok",`; an empty file | `--record <file>` | refused, each; the line has `json` (any case) | brief R3: "input not JSON"; Assumed: the cause is named by the word JSON |
| R3.16 | JSON that is not an object refuses | prior files; a JSON list; a JSON string | `--record <file>` | refused, each | D2: "an object whose `plan` is an object" |
| R3.17 | an unreadable file refuses, named | prior files; a path not written; a directory | `--record <path>` | refused, each; the line has the path as given | brief R3: "the file unreadable"; Assumed: the cause is named by the path |
| R3.18 | a refusal on an empty usage dir writes nothing | empty usage dir; a model window at 101 | `--record <file>` | refused (`percentUsed`); the usage dir still empty | brief R3: "nothing written (… or still missing)"; invariant D2: "a refusal … cannot leave the first written" |
| R3.19 | 0 and 100 are in range | 5h 0, weekly 100 | `--record <file>` | exit 0; recorded 0 and 100 | D2: "a finite number 0–100" |
| R3.20 | a 40-character model name is in range | `Weekly · ` + 40 × `F` | `--record <file>` | exit 0; `model_windows` key the 40 × `F` | D2: "1–40 printable characters" |
| R3.21 | `Z` and explicit offsets read as one instant | 5h `resetsAt` `2100-01-01T00:00:00Z`; `…+00:00`; `2100-01-01T05:30:00+05:30` | `--record <file>` | exit 0; `resets_at` 4102444800, each | D2: "an ISO-8601 instant with an offset or a trailing `Z` (replace a trailing `Z` with `+00:00` …)" |
| R4.1 | `-` reads stdin | the full reading on stdin | `--record -` | exit 0; `latest.json` `source` `desktop-app`, 5h 12.5 | brief R4: "`-` reads stdin"; D1 |
| R4.2 | bad stdin refuses | prior files; stdin `{not json` | `--record -` | refused | brief R3, R4 |
| R4.3 | `--check` judges the reading just recorded | prior tap reading 5h 10, 7d 20; app 5h 95, 7d 34 | `--record <file> --check 90` | exit 1; `latest.json` 5h 95 | brief R4: "still records first, then reports under those flags"; U3.1 |
| R4.4 | `--json` prints only the new reading's report | prior tap reading 5h 10, 16 min old; app 5h 12.5 | `--record <file> --json` | stdout parses as one JSON object; `state` `ok`; `windows.five_hour.used_percentage` 12.5 | brief R4; landmine: "a `--record` … change that prints anything but JSON under `--json` breaks the guard" |
| R4.5 | `--max-age` still applies | full reading | `--record <file> --json --max-age 30` | `max_age_seconds` 1800 | brief R4; U4.3 (minutes) |
| R4.6 | a refusal under `--check --json` prints no report | prior files; `status` `unavailable` | `--record <file> --check 90 --json` | refused (`unavailable`); stdout empty | Assumed: exit 2 is a usage-class exit, and C3 sets "exit 2, nothing else printed on stdout" for the reader's usage errors |
| R5.1 | the tap stamps `status-line` | rate_limits 5h 23.5, 7d 41.2 | the tap runs | `latest.json` `source` `status-line` | brief R5; D3: "`source` (`status-line` from the tap …)" |
| R5.2 | … on the one-window path | only 7d 41.2 | the tap runs | `source` `status-line` | brief R5: "in every reading it writes" |
| R5.3 | … on the refresh path | s1 wrote at api 2300; `latest.json` then an app reading 20 min old | s1 runs at api 2900, 5h 51 | 5h 51; `source` `status-line` | brief R5 |
| R5.4 | the tap carries no app fact forward | an app reading with `plan`, `extra_usage`, `model_windows` | the tap runs with rate_limits | `source` `status-line`; no `plan`, `extra_usage`, `model_windows` | D3: the tap "must not carry app facts forward as fresh" |
| R5.5 | no rate_limits leaves an app reading alone | an app reading | the tap runs with no rate_limits | `latest.json` byte-identical | brief R5: "T2.1 … unchanged"; hotspot: "the no-`rate_limits` path still leaves the file untouched" |
| R5.6 | the tap never touches `plan.json` | prior files | the tap runs with rate_limits (api 4100, 5h 23.5) | `latest.json` 5h 23.5; `plan.json` byte-identical | brief R5: "The tap never touches `plan.json`" |
| R5.7 | the tap never creates `plan.json` | no `plan.json` | the tap runs with rate_limits | `latest.json` exists; no `plan.json` | brief R5; out of scope: "only the app path writes `plan.json`" |
| R6.1 | the source does not change the state | the same gate windows and age, once tap-written, once app-written with `Fable` 15: 5h 40/7d 50 fresh; 5h 95/7d 50 fresh; 5h 40/7d 50 16 min old | `--json --check 90` | both: exit 0 `ok`; exit 1 `over`; exit 3 `stale` | brief R6: "the same `state` for the same gate windows and age"; U3.1, U3.2, U4.1 |
| R6.2 | `--json` shows source and model windows | app reading 5h 40, 7d 50, `Fable` 15 | `--json` | `source` `desktop-app`; `model_windows.Fable` `used_percentage` 15, `resets_at` 4102444800 | brief R6: "`source` and `model_windows` appear in `--json`"; D3's `model_windows` shape |
| R6.3 | a tap reading's source shows | tap reading with `source` `status-line` | `--json` | `source` `status-line` | brief R6 |
| R6.4 | one text line per model window, in order | app reading; `model_windows` `Quill` 61 (resets 2099-12-31 23:00 UTC), then `Fable` 15 (2100-01-01 00:00 UTC); TZ=UTC | `claude-usage` | exactly one line with `Weekly · Quill 61%`, one with `Weekly · Fable 15%`, Quill's first; each line has `resets <its local reset time>` | brief R6: "one line per model window, `Weekly · Fable 15%  resets …`, in the order recorded"; Assumed: the reset is printed as the gate lines print it |
| R6.5 | the text names the source | app reading | `claude-usage` | stdout has `desktop-app` | brief R6: "`source` … appear[s] … in the text"; Assumed: as its value |
| R6.6 | a model window never makes a reading over | fresh; 5h 50, 7d 40; `Fable` 99 | `--json --check 90` | exit 0; `state` `ok`; `over` `[]` | brief R6: "nothing in `model_windows` affects `state` or `over`"; D7 |
| R6.7 | a current model window is not a current gate window | fresh; 5h and 7d both reset 1 min ago; `Fable` 15 resetting 2100 | `--check 90` | exit 3 | D7: "`--check` and the guard read gate windows only"; U6.2 |
| R6.8 | the guard never stops on a model window | fresh; 5h 50, 7d 40; `Fable` 99; session A implement | `usage-guard --once` | no STOP; exit 0 | D7: "never checked or guarded"; G3.1 |

Held out: one example per rule, kept apart from the rows above.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| R1.H | a gate window is found wherever the app lists it | windows `Weekly · Quill` 61, weekly 34, 5h 12.5, in that order | `--record <file>` | exit 0; `five_hour` 12.5; `absent` `[]` | brief R1, R2 |
| R2.H | each reading rewrites what is absent | a full reading recorded, then one with only weekly 35 | `--record <file>` twice | `absent` `["five_hour"]`; no `five_hour` in `latest.json` | brief R2 |
| R3.H | a negative model-window percent refuses | prior files; `Fable` −0.5 | `--record <file>` | refused; the line has `percentUsed` | brief R3: "outside 0–100" |
| R4.H | a stdin refusal under `--json` prints no report | prior files; stdin with `status` `unavailable` | `--record - --json` | refused (`unavailable`); stdout empty | brief R4; as R4.6 |
| R5.H | the tap's one-window path leaves `plan.json` alone | prior files | the tap runs with only 5h 30 | `source` `status-line`; `plan.json` byte-identical | brief R5 |
| R6.H | a source outside the two is not echoed | tap-shaped latest.json with `source` `sample-unknown` | `--json`; plain | JSON `source` null; text lacks `sample-unknown` | brief invariant: every value read from `latest.json` held to its shape; a printed value fenced or stripped |

Values Python parses but cannot hold or show.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| R3.22 | a percent too large for a float refuses | prior files; 5h `percentUsed` 10^400 | `--record <file>` | refused; the line has `percentUsed` | D2: "`percentUsed` a finite number 0–100 … Anything else refuses the whole reading" |
| R3.23 | an instant past the last showable time refuses | prior files; 5h `resetsAt` `9999-12-31T23:59:59-14:00` | `--record <file>` | refused; the line has `resetsAt` | D2: "anything else refuses"; Assumed: an instant the reader cannot print is not recognised — writing it would crash every later read |
| R3.25 | an instant some zone cannot print refuses, whatever the recorder's zone | prior files; TZ=UTC; 5h `resetsAt` `9999-12-30T20:00:00Z`, `0001-01-02T00:00:00Z`, `0001-01-01T00:00:00+05:00` | `--record <file>` | refused, each; the line has `resetsAt` | as R3.23 (under UTC these print; under Pacific/Kiritimati or America/Los_Angeles they do not); Assumed: the bound is UTC years 2–9998 |
| R3.26 | the outermost accepted instants print in every zone | TZ=UTC; 5h `9998-12-31T23:59:59Z`, weekly `0002-01-01T00:00:00Z` recorded | `--check 90` under TZ `Pacific/Kiritimati`, `Etc/GMT+12`, `America/Los_Angeles` | exit 0, no stderr, each | brief invariant: every value read from `latest.json` held to shape, never a traceback |
| R3.24 | JSON nested past the parser's limit refuses | prior files; 200 000 nested arrays | `--record <file>` | refused; the line has `json` | brief R3: "input not JSON"; D2: "exits 2" |
| R6.9 | a model window the reader cannot hold is skipped | app latest.json, 5h 40, 7d 50; `Fable` `used_percentage` 10^400 | `--json --check 90` | exit 0; `model_windows` `{}` | brief invariant: "every value read from `latest.json` … is held to its shape before use"; D7 |

## Absent and unknown windows, per-window `--check`, `--stale-margin`, the guard's heartbeat

Written before the code, from the usage-reading brief (2026-11-06: decisions D4–D8, rules A1–A6, C1–C3,
M1–M7, H1–H4, and U2's acceptance check on `--help`). A gate window (`five_hour`, `seven_day`) missing from
the reading is *absent* when `plan.json` lists it, else *unknown*: unknown warns but clears, with the line
`warning: <window> not in the reading and not absent on the plan — not evidence of being under its threshold`.
`--check KEY=PCT` sets one gate window's threshold; a bare `--check PCT` is the default for the rest.
`--stale-margin PCT` clears a stale reading (`cleared_by: "margin"`) only when every gate window is present or
absent, every present one resets later than now and sits at or below its threshold − PCT, and `guard.json`
says the guard is alive (its `beat_at` within three `watch_seconds`). Fixture times a boundary depends on are
relative to now. "M1 reading": 20 min old, 5h 40 resetting +3 h, 7d 50 resetting +4 d, a heartbeat 2 s old at
60, run under `--check five_hour=70 --check seven_day=85 --stale-margin 20` ("the margin flags").

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| A1.1 | an absent window is shown, not warned about | fresh app reading, 7d 40; `plan.json` absent `["five_hour"]` | `claude-usage` | exit 0; text matches `five_hour\s+absent on the plan`; no `warning:` line | brief A1: "text shows `five_hour absent on the plan`"; A2: "A1's output carries no warning". Assumed Q1 (spacing) |
| A1.2 | an absent window clears and is not unknown | as A1.1 | `--json --check 90` | exit 0; `state` `ok`; `over` `[]`; `unknown` `[]` | brief A1: "state `ok`, exit 0 … `--check 90` exit 0"; A2: "A1's output carries … `unknown: []`"; A6: "absent → not stale" |
| A1.3 | a present window counts though `plan.json` lists it absent | tap reading 5h 95, 7d 40, both FAR; `plan.json` absent `["five_hour"]` | `--json --check 90` | exit 1; `state` `over`; `over` `["five_hour"]`; `unknown` `[]` | D4: "A gate window **missing from the reading** is `absent` when `plan.json` lists it" — a present one is not missing; invariant D4: "`over` and `ok` are decided on the known windows" |
| A2.1 | an unknown window is warned about by name, after the window lines | fresh app reading, 7d 40; no `plan.json` | `claude-usage` | exit 0; the only `warning:` line is exactly `warning: five_hour not in the reading and not absent on the plan — not evidence of being under its threshold`, after the `seven_day` line | D4: the warning text quoted, "one per unknown window, after the window lines"; brief A2 |
| A2.2 | an unknown window clears the check and is listed | as A2.1 | `--json --check 90` | exit 0; `state` `ok`; `unknown` `["five_hour"]` | brief A2: "state `ok`, exit 0 … JSON `unknown: ["five_hour"]`; `--check 90` exit 0"; D4: "warn but clear" |
| A2.3 | a `plan.json` not held to shape lists nothing absent | fresh app reading, 7d 40; `plan.json` each of: `{"absent": ["five_hour"` (not JSON); `["five_hour"]`; `absent` `"five_hour"`; `absent` `["five_hour", 5]`; no `absent` key | `--json --check 90` | each: exit 0; `state` `ok`; `unknown` `["five_hour"]` | brief A2: "a `plan.json` that is not JSON, not an object, or whose `absent` is not a list of strings"; D4: "A missing or unreadable `plan.json` lists nothing absent" |
| A2.4 | the text check carries the warning | as A2.1 | `--check 90` | exit 0; the warning line naming `five_hour` | brief A2: "`--check 90` exit 0 with the same warning" |
| A2.5 | a missing reading lists nothing unknown | no `latest.json` | `--json` | exit 4; `state` `missing`; `unknown` `[]` | D4: "a `missing` report … carries `unknown: []` too" |
| A3.1 | a known window over is over beside an unknown one | tap reading 5h 95 FAR, no 7d; `plan.json` absent `[]` | `--json --check 90` | exit 1; `state` `over`; `over` `["five_hour"]`; `unknown` `["seven_day"]` | brief A3: "→ `over` (exit 1), `over: ["five_hour"]`"; D4: "`over` on the known windows still wins" |
| A3.2 | … and the text still warns | as A3.1 | `--check 90` | exit 1; the warning line naming `seven_day` | brief A3: "the warning names `seven_day`" |
| A4.1 | stale with an unknown window is stale, and warns | tap reading 7d 40 FAR, 16 min old, no 5h, no `plan.json` | `--check 90` | exit 3; stdout has `stale` and the warning line naming `five_hour` | brief A4: "→ `stale`, exit 3, and the warning still names the unknown window" |
| A4.2 | one warning per unknown window; none current is stale | fresh app reading with only `model_windows` `Fable` 15; no `plan.json` | `claude-usage` | exit 3; the `warning:` lines are exactly the two naming `five_hour` and `seven_day` | D4: "one per unknown window"; Language: stale is "with no gate window current" |
| A6.1 | absence does not make the other window current | fresh app reading, 7d 40 reset 1 min ago; `plan.json` absent `["five_hour"]` | `--check 90` | exit 3 | brief A6: "contrast U6.2, which stays: a present window that has reset, and nothing else, is stale"; Language: stale "with no gate window current" |
| A6.2 | both absent is stale | fresh app reading with only `Fable` 15; `plan.json` absent `["five_hour", "seven_day"]` | `--json --check 90` | exit 3; `state` `stale`; `unknown` `[]` | Assumed Q2: Language "stale … with no gate window current; exit 3, unchanged"; D4 (absent is not unknown) |
| A5.1 | the guard warns, then reports under | tap reading 5h 50 FAR, no 7d, no `plan.json`; session A `implement` | `usage-guard --once` | exit 0; no A/STOP; stdout has the `seven_day` warning line, before the `under` line | brief A5: "writes no STOP, prints the warning naming the window and then its `under` line, exits 0"; D4: "`usage-guard` prints the same warning" |
| A5.2 | the guard stops on the known window, warning included | tap reading 5h 95 FAR, no 7d; session A `implement` | `usage-guard --once` | exit 1; A/STOP exists; stdout has the `seven_day` warning line | brief A5: "with the known window over, writes STOP and exits 1 as G1.1, warning included" |
| A5.3 | a stale tick with an unknown window still warns | tap reading 5h 40 FAR, 16 min old, no 7d; session A `implement` | `usage-guard --once` | exit 3; no A/STOP; stdout has the `seven_day` warning line | D4: "prints the same warning on every tick that has one"; invariant D4: "every guard tick with one prints the warning"; hotspot `tick()` |
| A5.4 | `--watch` warns on every tick | tap reading 5h 50 FAR, no 7d | `usage-guard --watch 1`, 2.5 s | the `seven_day` warning line printed at least twice | brief A5: "`--watch` prints the warning on every tick that has one" |
| C1.1 | each window is over at its own threshold | fresh 5h 72, 7d 50 | `--json --check five_hour=70 --check seven_day=85` | exit 1; `over` `["five_hour"]` | brief C1 |
| C1.2 | … | fresh 5h 60, 7d 86 | as C1.1 | exit 1; `over` `["seven_day"]` | brief C1 |
| C1.3 | … | fresh 5h 60, 7d 80 | as C1.1 | exit 0; `over` `[]` | brief C1 |
| C1.4 | at each window's threshold is over | fresh 5h 70, 7d 85 | as C1.1 | exit 1; `over` both | D5 + U3.1 ("at the threshold is over"; brief: "at or above") |
| C2.1 | the bare number is the unnamed window's threshold | fresh 5h 90, 7d 84 | `--json --check 90 --check seven_day=85` | exit 1; `over` `["five_hour"]` | brief C2: "the bare number is the default for `five_hour`"; U3.1 |
| C2.2 | … and the named one to its window | fresh 5h 89, 7d 85 | as C2.1 | exit 1; `over` `["seven_day"]` | brief C2; D5 |
| C2.3 | `--json` keeps `threshold` and adds `thresholds` | fresh 5h 40, 7d 50 | as C2.1 | `threshold` 90; `thresholds` `{"five_hour": 90, "seven_day": 85}` | brief C2, quoted |
| C2.4 | only keyed forms: `threshold` null | fresh 5h 40, 7d 50 | `--json --check seven_day=85` | `threshold` null; `thresholds.seven_day` 85 | brief C2: "`--check seven_day=85` alone gives `threshold` `null`"; D5 |
| C2.5 | an unnamed window with no default is not checked | fresh 5h 99, 7d 50 | `--json --check seven_day=85` | exit 0; `over` `[]` | Assumed Q5; D5 |
| C2.6 | the guard's STOP line names the window, its percent, its reset and the threshold | tap 5h 91 FAR, TZ=UTC; session A `implement` | `usage-guard --once` | A/STOP is one line matching `usage-guard: five_hour at 91% (resets 2100-01-01 00:00 UTC) >= 90% threshold, at <YYYY-MM-DD HH:MM UTC>` | brief C2: "G1.2's STOP line is unchanged for `--check 90`"; the line's form is the guard's behavior before this change |
| C3.1 | a bad keyed check is a usage error | fresh 5h 40, 7d 50 | `--check` each of `model=50`, `five_hour=abc`, `=5`, `seven_day=` | each: exit 2; stdout empty | brief C3: "→ exit 2, nothing else printed on stdout"; D5: "a `KEY` outside the two gate windows is a usage error (exit 2)" |
| M1.1 | a stale reading inside the margin clears | M1 reading | `--json` + the margin flags | exit 0; `state` `ok`; `cleared_by` `margin` | brief M1; D6 |
| M1.2 | … and says so | M1 reading | the margin flags | exit 0; stdout has `stale, cleared by margin` | D6: "a text line `stale, cleared by margin …`"; brief M1 |
| M2.1 | above threshold − margin stays stale | M1 reading with 7d 66 | `--json` + the margin flags | exit 3; `state` `stale` | brief M2: "66 > 85 − 20" |
| M2.2 | at threshold − margin clears | M1 reading with 7d 65 | `--json` + the margin flags | exit 0; `cleared_by` `margin` | brief M2: "with 7d 65 → ok (at the boundary clears)"; D6 `<=` |
| M2.3 | each window against its own threshold | M1 reading with 5h 51 | `--json` + the margin flags | exit 3; `state` `stale` | D6: "`used_percentage <= threshold(window) − PCT`": 51 > 70 − 20 |
| M3.1 | nothing from before a reset | M1 reading with 5h resetting 1 min ago | `--json` + the margin flags | exit 3; `state` `stale` | brief M3; D6: "`resets_at` is a number later than now"; hotspot: "`resets_at <= now` as 'from before a reset'" |
| M3.2 | a reset time that is not a number does not clear | M1 reading with 5h `resets_at` null | `--json` + the margin flags | exit 3; `state` `stale` | D6: "every present window's `resets_at` is **a number** later than now" |
| M4.1 | a guard that never ran does not clear | M1 reading, no `guard.json` | the margin flags | exit 3; a line `guard: never ran` | brief M4; D8's three lines |
| M4.2 | a guard not alive does not clear | M1 reading, heartbeat 181 s old at 60 | the margin flags | exit 3; stdout has `guard not alive` | brief M4: "older than three watch intervals → stale, text says the guard is not alive"; D8 |
| M5.1 | an unknown window never clears by margin | M1 reading without 5h; no `plan.json` | the margin flags | exit 3; the `five_hour` warning line | brief M5; D6: "a stale reading with an unknown window … is never cleared by margin" |
| M5.2 | an absent window does clear | M1 reading without 5h; `plan.json` absent `["five_hour"]` | `--json` + the margin flags | exit 0; `cleared_by` `margin` | brief M5: "with `five_hour` absent on the plan → ok"; D6: "every gate window is present or absent" |
| M5.3 | no present window is never cleared by margin | 20-min-old app reading with only `Fable` 15; `plan.json` absent both; alive heartbeat | `--json` + the margin flags | exit 3; `state` `stale` | Assumed Q3 |
| M6.1 | the margin needs `--check` | fresh 5h 40, 7d 50 | `--stale-margin 20` | exit 2; stdout empty | D6: "only with `--check`, refused otherwise"; brief M6. Assumed Q9 (stdout) |
| M6.2 | the margin changes nothing on fresh data | U3.1–U3.3's readings | `--check 90 --stale-margin 20` | exits 1, 0, 1 | brief M6: "U3.1–U3.3 with it added give the same exits" |
| M6.3 | the margin never clears missing | no `latest.json`; alive heartbeat | `--check 90 --stale-margin 20` | exit 4 | D6: "when all hold: a reading exists"; invariant D4: "clears `stale` only, never `missing`" |
| M6.4 | fresh ok is not cleared by margin | fresh 5h 40, 7d 50; alive heartbeat | `--json --check 90 --stale-margin 20` | exit 0; `state` `ok`; `cleared_by` absent or null | D6: "A `stale` reading becomes `ok` with `cleared_by`"; Assumed Q8 |
| M7.1 | the guard never clears by margin | tap 5h 95 FAR, 16 min old; alive heartbeat; session A `implement` | `usage-guard --once` | exit 3; no A/STOP; output has `stale` | brief M7: "G4.1 unchanged with a live heartbeat present"; D6: "The guard never passes it" |
| R4.7 | `--record` combines with keyed checks and the margin | prior tap reading 5h 10, 7d 20; app 5h 95, 7d 34 | `--record <file>` + the margin flags | exit 1; `latest.json` 5h 95 | brief R4: "A `--record` combined with `--check`, `--json`, `--max-age` or `--stale-margin` still records first, then reports under those flags"; U1 spec Q9 |
| H1.1 | `--watch` writes the heartbeat | fresh tap 5h 50, 7d 40 | `usage-guard --watch 1` | `guard.json` appears within 5 s: `beat_at` within 5 s of now; `pid` the watcher's; `threshold` 90; `watch_seconds` 1; `state` `ok` | brief H1; D8's shape. Assumed Q4 (`ok`) |
| H1.2 | … rewritten every tick | as H1.1 | `--watch 1`, two reads 2 s apart | (`beat_at`, mtime) differ | brief H1: "two reads 2 s apart differ in `beat_at` or the file's mtime" |
| H1.3 | … before the first sleep | as H1.1 | `--watch 30` | `guard.json` within 5 s | invariant D8: "written before `time.sleep`, every tick"; D8: "on every tick, before sleeping" |
| H1.4 | … on a stale tick too | tap 5h 40 FAR, 16 min old | `--watch 1` | `guard.json` within 5 s; `state` `stale` | D8: "on every tick … `state`: the tick's state"; invariant D8: "every tick, including a tick that printed a warning" |
| H2.1 | `--once` writes none | fresh tap 5h 50, 7d 40 | `usage-guard --once` | no `guard.json` | brief H2; D8: "`--once` writes none" |
| H3.1 | `--json` reports a live guard | fresh tap 5h 40, 7d 50; heartbeat 2 s old at 60 | `--json` | `guard` keys exactly `alive beat_at age_seconds threshold watch_seconds`; `alive` true; `beat_at` the file's; `age_seconds` 2–7; `threshold` 90; `watch_seconds` 60 | brief H3; D8: "JSON `guard: {"alive", "beat_at", "age_seconds", "threshold", "watch_seconds"}`" |
| H3.2 | alive while within three intervals | heartbeat at 60: 170 s old; 181 s old | `--json` | `alive` true; false | brief H3 ("false at 181 s"); D8: "Alive ⇔ `age_seconds <= 3 × watch_seconds`" — 170 ≤ 180 < 181 |
| H3.3 | no file is null | no `guard.json` | `--json` | `guard` present and null | brief H3; D8: "or `null`" |
| H3.4 | a file not held to shape is null | `guard.json` with `beat_at` `"recent"`, `true`, NaN; `watch_seconds` 0, −60, `"60"`, Infinity | `--json` | each: exit 0; `guard` null | brief H3: "`null` for a file whose `beat_at` is not a number or whose `watch_seconds` is not a positive number (held to shape, never a traceback)"; invariant: "bools excluded from numbers, finite numbers only" |
| H3.5 | other malformed files are null | `guard.json` `{"beat_at":` (not JSON); `[]`; `threshold` `"90"` | `--json` | each: exit 0; `guard` null | Assumed Q7; D8: "holds every field to its type" |
| H4.1 | text: alive | heartbeat 2 s old at 60, `threshold` 90.0 | `claude-usage` | a line matching `guard alive (beat <n>s ago, threshold 90%)` | D8: "text `guard alive (beat 12s ago, threshold 90%)`"; brief H4 |
| H4.2 | text: not alive | heartbeat 3 h 02 m 10 s old at 60 | `claude-usage` | a line `guard not alive (last beat 3h02m ago)` | D8: "`guard not alive (last beat 3h02m ago)`" |
| H4.3 | text: never ran | no `guard.json` | `claude-usage` | a line `guard: never ran` | D8: "or `guard: never ran`" |
| U7.1 | the reader's help names the new surface | — | `claude-usage --help` | exit 0; has `--stale-margin`, `KEY=PCT` or `five_hour=`, `unknown`, `plan.json`, `guard.json` | acceptance check U2: "`--help` of both scripts names the new flags, the `unknown` warning, `plan.json` and `guard.json`". Assumed Q10 |
| U7.2 | the reader's exit codes keep their names | — | `claude-usage --help` | lines `0 ok`, `1 over`, `2 usage`, `3 stale`, `4 missing` | acceptance check U2: "the exit-code table is unchanged"; Assumed Q6 |
| G9.1 | the guard's help names the new surface | — | `usage-guard --help` | exit 0; has `unknown`, `plan.json`, `guard.json` | acceptance check U2, as U7.1 |
| G9.2 | the guard's exit-code line reads as before | — | `usage-guard --help` | whitespace-normalised help has `Exit codes (--once): 0 under · 1 at or over (STOP written or already present) · 2 no sessions root · 3 stale · 4 missing` | acceptance check U2: "the exit-code table is unchanged"; Assumed Q6 |

### Held out — A1.H–H4.H

One example per rule, kept apart from the rows above (`UsageStateHeldOut`).

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| A1.H | absence is per window | fresh app 5h 30; `plan.json` absent `["seven_day"]` | `claude-usage` | exit 0; `seven_day … absent on the plan`; no warning | brief A1, the other window |
| A2.H | only a listed window is absent | fresh app 7d 40; `plan.json` absent `["seven_day"]` | `--json --check 90` | exit 0; `unknown` `["five_hour"]` | D4: "`absent` when `plan.json` lists it, else `unknown`" |
| A3.H | the known weekly window stops | fresh app 7d 91, no 5h, no `plan.json` | `--json --check 90` | exit 1; `over` `["seven_day"]`; `unknown` `["five_hour"]` | brief A3, windows swapped |
| A4.H | a stale reading names its unknown window | 30-min-old app 5h 20; `plan.json` absent `[]` | `--check 90` | exit 3; warnings exactly the `seven_day` one | brief A4 |
| A5.H | the guard names whichever window is unknown | fresh app 7d 50, no `plan.json`; session `implement` | `usage-guard --once` | exit 0; no STOP; `five_hour` warning; last line `under` | brief A5, windows swapped |
| A6.H | an absent window is never current | fresh app 5h 30 reset 1 min ago; `plan.json` absent `["seven_day"]` | `--check 90` | exit 3 | brief A6; Language: stale "with no gate window current" |
| C1.H | keyed checks match by key | tap 5h 30, 7d 49 | `--json --check seven_day=50 --check five_hour=30` | exit 1; `over` `["five_hour"]` | brief C1; D5 |
| C2.H | the bare number is the default wherever it appears | tap 5h 60, 7d 90 | `--json --check seven_day=95 --check 60` | exit 1; `over` `["five_hour"]`; `threshold` 60; `thresholds` `{five_hour: 60, seven_day: 95}` | brief C2; D5 |
| C3.H | keys match the gate windows exactly | tap 5h 40, 7d 50 | `--check FIVE_HOUR=70` | exit 2; stdout empty | brief C3; D5: "a `KEY` outside the two gate windows is a usage error" |
| M1.H | the margin under one bare threshold | 40-min-old app 5h 10 +1 h, 7d 20 +2 d; heartbeat 5 s at 10 | `--json --check 90 --stale-margin 30` | exit 0; `cleared_by` `margin` | brief M1; D6 |
| M2.H | threshold less margin, inclusive | M1 reading 5h 65, 7d 66; alive heartbeat | `--json --check 90 --stale-margin 25` | exit 3; `stale` | brief M2: 66 > 90 − 25 |
| M3.H | any present window that reset | M1 reading, 7d reset 10 s ago; alive heartbeat | `--json` + the margin flags | exit 3; `stale` | brief M3; D6 |
| M4.H | liveness scales with the interval | M1 reading; heartbeat 31 s old at 10 | the margin flags | exit 3; `guard not alive (last beat 3…` | brief M4; D8: alive ⇔ age ≤ 3 × watch |
| M5.H | an absent 5h does not excuse an unknown 7d | 20-min-old app 5h 40 +3 h, no 7d; `plan.json` absent `["five_hour"]`; alive heartbeat | the margin flags | exit 3; warnings exactly the `seven_day` one | brief M5; D6: none unknown |
| M6.H | `--json` is not `--check` | M1 reading | `--json --stale-margin 20` | exit 2; stdout empty | brief M6; D6 |
| M7.H | the guard never clears by margin | 20-min-old app 5h 30, 7d 30, both future; alive heartbeat; session `implement` | `usage-guard --once` | exit 3; no STOP; no `under` line | brief M7; D6: "The guard never passes it" |
| H1.H | the heartbeat carries the guard's flags | fresh tap 5h 50, 7d 40 | `usage-guard --threshold 85 --watch 2` | `guard.json` `threshold` 85, `watch_seconds` 2 | brief H1; D8 |
| H2.H | `--once` writes none on an over tick | tap 5h 95, 7d 40; session `implement` | `usage-guard --once` | exit 1; STOP; no `guard.json` | brief H2 |
| H3.H | three of the file's own intervals | heartbeat at 10: 28 s old; 33 s old | `--json` | `alive` true; false | brief H3; D8 |
| H4.H | the line shows the guard's threshold | heartbeat 5 s at 60, `threshold` 87.5 | `claude-usage` | `guard alive (beat <n>s ago, threshold 87.5%)` | D8; brief H4 |

### Gate fixes — M8.1, M6.5, G9.3

Rows for a non-finite or non-number percent, a negative margin and a non-finite guard threshold (`UsageStateGateFixes`).

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| M8.1 | the margin reads only a finite, non-bool percent | M1 reading with 5h `used_percentage` `true`; `-Infinity`; alive heartbeat | the margin flags | each: exit 3; no `cleared by margin` | invariant (session-inputs): "bools excluded from numbers, finite numbers only"; "no arithmetic on unchecked data" |
| M6.5 | a margin is never negative | M1 reading with 5h 75; alive heartbeat | `--check five_hour=70 --check seven_day=85 --stale-margin -10` | exit 2; stdout empty | Language: margin is "the points under a window's threshold"; C3/M6 usage-error form |
| G9.3 | the guard refuses a non-finite threshold | fresh tap 5h 40, 7d 50 | `usage-guard --once --threshold nan` | exit 2; no traceback | the reader refuses a non-finite `--check` (D5); exit 1 reads as over (G exit line) |

### End-of-stack fixes — M9.1, R7.1

Rows for a window at its threshold under a zero margin, and a closed stdin (`UsageStateEndOfStackFixes`).

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| M9.1 | the margin never clears a window at its threshold | M1 reading with 7d 85, thresholds 70 and 85; alive heartbeat | `--json --check five_hour=70 --check seven_day=85 --stale-margin 0` | exit 3; `state` `stale`; `cleared_by` null | the same window on a fresh reading is over (`>=`, U3.1); D6: the margin clears `stale` and never `over` |
| R7.1 | a closed stdin is a refusal | prior files; stdin closed | `--record -` | exit 2; one stderr line naming stdin; usage dir unchanged | R3: a refusal exits 2 and writes nothing; exit 1 reads as over |

### Polish — R8.1–R8.4

Rows for a label in the model shape whose model name reads as the all-models window, and for a 5-hour label that
almost matches (`RecordNearMiss`).

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| R8.1 | a near-miss beside the exact all-models window refuses, quoted | prior files; `full_windows()` plus one window labelled `Weekly · All models`, `Weekly · ALL MODELS`, `Weekly · all models ` (trailing space), `Weekly ·  all models` (two spaces), `Weekly · all models (Sample)`, `Weekly · all-models`, `Weekly · AllModels` | `--record <file>` | refused, each; the line has the label; the usage dir unchanged | D2: "a label it does not recognise refuses the whole reading"; a model name that carries the words of the all-models window refuses |
| R8.2 | a near-miss in place of the all-models window refuses and writes nothing | prior files; windows `5-hour limit` 12.5 and `Weekly · All models` 99, no exact weekly window | `--record <file>` | refused; the line has the label; the usage dir unchanged (no `seven_day` absent written) | D2, as R8.1; a model name that carries the words of the all-models window refuses |
| R8.3 | a real model label is still recorded | `full_windows()` with the model window relabelled `Weekly · Opus 5.5`; `Weekly · Allegro`; `Weekly · Small models`; `Weekly · Overall models` | `--record <file>` | exit 0, each; `model_windows` key `Opus 5.5`; `Allegro`; `Small models`; `Overall models` | D2: "`<Model>` 1–40 printable characters"; the all-models words match as whole words, never inside another word |
| R8.4 | a 5-hour near-miss refuses, quoted | prior files; `full_windows()` plus `5-Hour limit`; `5-hour limit ` (trailing space); `5-hour limit (Sample)` | `--record <file>` | refused, each; the line has the label | D2: "a label it does not recognise refuses the whole reading"; "Labels are matched exactly" |
