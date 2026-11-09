# Plan-usage tap, reader, guard — test ledger

Rows in `BEHAVIORS.md`. Every mutation below was a literal text replacement applied to the tree,
the whole suite run, and the file restored; `git status` was clean after the pass. Predictions
were written before the run. Run 2026-09-21.

Run: `python3 tests/usage/test_usage.py` (about 4 s)

Red at the skeleton step (constant exits, no writes): 26 of 30 failed on their Thens. Green at
red, so each owed a kill first: T2.1, T3.1, G2.1, G5.1 — killed by M1, M2/M3, G3, G9.

| # | file | mutation | predicted | observed |
|---|---|---|---|---|
| M1 | tap | write even with no windows | T2.1 | match |
| M2 | tap | the unchanged-API-time guard is `if False` | T3.1 | match |
| M3 | tap | the per-session mark is never written | T3.1 | match |
| M4 | tap | an absent window becomes `{used_percentage: 0}` | T1.2 | match |
| M5 | tap | `resets_at` recorded as null | T1.1 | match |
| M6 | tap | `session_id` dropped | T1.1 | match |
| M7 | tap | `captured_at` 20 min early | T1.1, T3.2 | match |
| M8 | tap | percent truncated, not rounded | T4.1, T5.2 | match |
| M9 | tap | absent window prints `0%` | T4.2 | match |
| M10 | tap | bad input prints an empty line | T5.1 | match |
| M11 | tap | a write failure re-raised | T5.2 | match |
| M12 | tap | model name hardcoded | T4.1 | match |
| M13 | tap | context percent hardcoded `--` | T4.1 | match |
| R1 | reader | a passed reset never counts as reset | U6.1, U6.2 | match |
| R2 | reader | `>=` → `>` threshold | U3.1, G1.3 | match |
| R3 | reader | age no longer makes a reading stale | U4.1, U4.2, G4.1 | match |
| R4 | reader | no current window is not stale | U6.2 | match |
| R5 | reader | `--max-age` ignored | U4.3 | match |
| R6 | reader | a parse error is not caught | U5.2 | match |
| R7 | reader | missing reported as stale | U5.1, G4.2 | wider: also U5.2 — the same return serves a corrupt file |
| R8 | reader | percent left out of the text | U1.1 | match |
| R9 | reader | reset time loses `%H:%M` | U1.1, G1.2, G1.4 | match |
| R10 | reader | `age` label renamed | U1.1 | match |
| R11 | reader | `stale:` label renamed | U4.1 | match |
| R12 | reader | `age_seconds` a string | U2.1 | wider: every text-mode test — `describe_age` compares the string and raises |
| R13 | reader | over checked before stale | U4.2, G4.1 | match |
| R14 | reader | only the 5-hour window read | U3.3 | wider: also G1.4, U6.1 (both read the weekly window); U3.3 confirmed by subtest label |
| R15 | reader | threshold − 1 | U3.2 | wider: also G3.1 (89 ≥ 89); U3.2 confirmed by subtest label |
| G1 | guard | stopped sessions skipped | G1.1 | match |
| G2 | guard | done sessions included | G1.1 | match |
| G3 | guard | STOP opened `w`, not `x` | G2.1 | match |
| G4 | guard | reset time dropped from the STOP line | G1.2, G1.4 | match |
| G5 | guard | only the first window over named | G1.4 | match |
| G6 | guard | default threshold 80 | G3.1 | match |
| G7 | guard | `--threshold` not passed to the reader | G3.2 | match |
| G8 | guard | `--watch` reads once, then only sleeps | G6.1 | match |
| G9 | guard | a dir without run.json treated as a session | G5.1 | match |
| G10 | guard | missing warning reworded | G4.2 | match |
| G11 | guard | STOP never written | G1.1, G1.2, G1.3, G1.4, G3.2, G6.1 | match |
| G12 | guard | stale returns 0 | G4.1 | match |

No survivors, no over-predictions. Four wider-than-predicted, each explained above.

## The sessions root — G7, G8 (run 2026-09-25)

Red at the skeleton step (`--runs-root` accepted and ignored): 15 of 17 failed on their Thens.
Green at red: G7.3, G7.12 — killed by S5, S12. Rounds were batches with disjoint predictions.

| # | file | mutation | predicted | observed |
|---|---|---|---|---|
| S1 | guard | `--runs-root` ignored | G7.1, G7.2 | match |
| S2 | guard | an empty `$ROBOWRIGHT_SESSIONS_ROOT` counts as set | G7.5, G7.7 | match |
| S3 | guard | a launch.json parse error is not caught | G7.10 | match |
| S4 | guard | only `~//` expanded, not `~/` | G8.2 | match |
| S5 | guard | launch.json read before the env var | G7.3 | match |
| S6 | guard | `sessions_root` not checked for a string | G7.9 (5, list, dict) | match |
| S7 | guard | the refusal applies to `--once` only | G7.11 | match |
| S8 | guard | docstring names the old default | G7.13 | match |
| S9 | guard | `~/` joined as a path (`/abs` drops `$HOME`) | G8.1 | match |
| S10 | guard | every other root through `expanduser` | G8.3, G8.4 | match |
| S11 | guard | the refusal exits 0 | G7.6–G7.11 | match |
| S12 | guard | a literal absolute `sessions_root` refused | G7.4, G7.5, G7.12 | match |

No survivors, no over-predictions.

## launch.json unreadable, not an object — G7.14, G7.15 (run 2026-09-26)

Written after the code, so green at red: each owed a kill first, K1 and K2. One mutation per run.

| # | file | mutation | predicted | observed |
|---|---|---|---|---|
| K1 | guard | the `isinstance(settings, dict)` check dropped | G7.15 | match |
| K2 | guard | the except swallows only `ValueError` | G7.14 | match |

No survivors, no over-predictions.

## `--record` and the tap's `source` — R1.1–R6.8, R1.H–R6.H (run 2026-11-06)

Red at the skeleton step (`--record` accepted, nothing written, nothing printed, exit 0): 45 of the 52
R tests failed on their Thens. Green at red, so each owed a kill first: R5.5, R5.6, R5.7, R6.1, R6.6,
R6.7, R6.8. The six held-out rows (`R<n>.H`) were written after the code. Three runs of four mutations,
each batch on disjoint statements with disjoint predictions.

| # | file | mutation | predicted | observed |
|---|---|---|---|---|
| M14 | tap | write even with no `rate_limits` | T2.1, R5.5 | match |
| M15 | reader | max age doubled for a `desktop-app` reading | R6.1 | match |
| M16 | reader | `percentUsed` range 0–100 not checked | R3.8, R3.18, R3.H | match |
| M17 | reader | `plan.status` other than `ok` accepted | R3.1, R3.2, R3.3, R4.6, R4.H | match |
| M18 | tap | `plan.json` written beside `latest.json` | R5.6, R5.7, R5.H | match |
| M19 | reader | model windows counted toward `over` | R6.6, R6.8 | match |
| M20 | reader | an offset-less `resetsAt` accepted | R3.9 | match |
| M21 | reader | model name not held to 1–40 printable | R3.5, R3.6 | match |
| M22 | reader | a model window counts as a current window | R6.7 | match |
| M23 | reader | `absent` lists the windows shown, not the missing | R2.1–R2.4, R1.H, R2.H | match |
| M24 | reader | a repeated label accepted | R3.14 | match |
| M25 | reader | `source` echoed as written, not held to the two values | R6.H | match |

No survivors, no over-predictions. Every other R row was last seen failing at the skeleton step, not
under a clause-level mutation: the round ceiling (3) came first. The next batches would have been the
refusals of a non-string label (R3.7), a non-list `windows` (R3.10), a non-object `plan` (R3.11), a
non-string plan name (R3.12) and `extraUsage` (R3.13); then the tap's `source` stamp (R5.1–R5.4) and
the reader's model-window line and source line (R6.4, R6.5).

### Gate fixes — R3.22–R3.24, R6.9

Regression tests for a percent too large for a float, an instant past the last showable time and JSON nested past the parser's limit, written before the fix: each failed on the unfixed tree with
the traceback (`OverflowError` in `is_number`, `ValueError` in `local_time`,
`RecursionError` from `json.loads`), and passes after it. That baseline is each test's kill.

R3.25 (an instant some zone cannot print: the R3.23 check ran `local_time` in the recorder's zone, so an instant UTC
can print and another zone cannot was recorded) failed on that tree with exit 0 for
`9999-12-30T20:00:00Z` and `0001-01-02T00:00:00Z`, and passes once the bound is UTC years 2–9998. Its
third instant, `0001-01-01T00:00:00+05:00`, was added with the fix and was already refused on that tree;
it is the only input reaching the `astimezone` overflow branch, which has no red of its own. R3.26 was green on both trees: it pins that the outermost
accepted instants print in the zones furthest from UTC. It is a **declared guard** against a bound
widened past what every zone can print; the round ceiling was reached, and the mutation it would get
next is `LAST_SHOWN_YEAR` 9998 → 9997 (predicted: R3.26, at `--record`'s exit).

## Absent and unknown, per-window check, margin, heartbeat — A, C, M, H, U7, G9 (run 2026-11-06)

Red at the skeleton step (repeatable `--check` and `--stale-margin` accepted; keyed checks and the margin
ignored; no new key, line or file): 45 of the 60 new tests failed on their Thens. Green at red, so each
owed a kill first: A6.1, C2.5, C2.6, M2.1, M2.3, M3.1, M3.2, M5.3, M6.2, M6.3, M6.4, M7.1, H2.1, U7.2,
G9.2. The twenty held-out rows (`<rule>.H`) were written after the code and run against the skeleton's
scripts: 15 failed there, and A6.H, M2.H, M3.H, M7.H and H2.H passed, as predicted, so those five owed a
kill too. Three runs of four mutations, each batch on disjoint statements with disjoint predictions.

| # | file | mutation | predicted | observed |
|---|---|---|---|---|
| N1 | reader | the margin skips the reset check | M3.1, M3.2, M3.H | match |
| N2 | reader | margin bound `threshold − margin + 1` | M2.1, M2.3, M2.H | match |
| N3 | guard | `--once` writes the heartbeat | H2.1, H2.H | match |
| N4 | guard | STOP line threshold printed `90.0%` | C2.6 | match |
| N5 | reader | a fresh reading also takes the margin path | M6.2, M6.4, R4.7 | match |
| N6 | reader | `missing` reads `ok` when a margin is given | M6.3 | match |
| N7 | reader | the margin clears a reading with no present window | M5.3 | match |
| N8 | reader | with no bare number, an unnamed window takes the lowest keyed threshold | C2.5, maybe C2.4 | match, C2.4 included |
| N9 | reader | an absent window counts as current | A6.1, A6.2, A6.H | match |
| N10 | both | exit code 3 renamed in both helps | U7.2, G9.2 | match |
| N11 | guard | a stale tick falls through to `under` | M7.1, M7.H, A5.3, G4.1 | match |
| N12 | reader | `guard.json` with `watch_seconds` ≤ 0 accepted | H3.4 | match |

No survivors, no over-predictions. Every other new row was last seen failing at the skeleton step, not
under a clause-level mutation: the round ceiling (3) came first. N11 kills M7.H through the stale branch;
the mutation that would prove it on its own claim, the guard passing `--stale-margin 20` to the reader
(predicted: M7.H alone), could not share a batch with N11 and is the next one owed.

### Gate fixes — M8.1, M6.5, G9.3

Regression tests for a non-finite or non-number percent, a negative margin and a non-finite guard threshold, written before the fix: each failed on the unfixed tree (exit 0 and `cleared by margin` for a `true` or `-Infinity` percent; exit 0 for
`--stale-margin -10`; a traceback and exit 1 for `usage-guard --threshold nan`), and passes after it. That
baseline is each test's kill.

### End-of-stack fixes — M9.1, R7.1

Regression tests for a window at its threshold under a zero margin and a closed stdin, written before the fix and red on the unfixed tree: exit 0
and `cleared_by: "margin"` for `--stale-margin 0` on a window at its threshold, with `over` listing it; an
`AttributeError` and exit 1 for `--record -` with stdin closed. Each passes after the fix, which is each
test's kill. `usage-guard` and `claude-usage` temp files keep the tap's `<path>.<pid>.tmp` name; no test can see it.

### Polish — R8.1–R8.4

R8.1 and R8.2 were red before the fix (each near-miss recorded with exit 0); R8.3 and R8.4 were green at that
step, so each owes a kill here. One mutation per run in `claude-usage`, each prediction written before its run, the
tree restored after.

| # | file | mutation | predicted | observed |
|---|---|---|---|---|
| P1 | claude-usage | `reads_as_all_models` matches a substring of the joined words, not a run of whole words | R8.3 (`Small models`, `Overall models`); R8.1 and R8.2 stay green | match |
| P2 | claude-usage | `window_key` casefolds and strips the label before the `GATE_LABELS` lookup | R8.4 (`5-Hour limit`, trailing space; the suffix still refuses); R3.4 (`5-hour Limit`, `weekly · all models`); R8.1 (`All models`, `ALL MODELS`, trailing space); R8.2 | match |
| P3 | claude-usage | the near-miss refusal in `window_key` removed | R8.1 (all seven), R8.2 | match |
| P4 | claude-usage | `reads_as_all_models` compares the whole word list, not a run | R8.1 (`all models (Sample)` only) | match |

No survivors, no over-predictions.

## Accepted untested

- **Atomic replace** (temp file + `os.replace`) in the tap. No seam shows a torn read from a
  single-process test; `os.rename` is equivalent on one filesystem. Protects the guard from
  parsing a half-written file when two sessions render at once.
- **The real status-line contract** — that Claude Code sends `rate_limits` and
  `cost.total_api_duration_ms` as documented. Measured once by hand (see the report), not
  tested.
- **`--record`'s one partial write.** It validates the whole reading, then writes `latest.json`, then
  `plan.json`; a write failure between the two leaves the new reading beside the old plan file and
  exits 2. No single-process test can fail the second write after the first succeeds.
- **G7.12's own claim** — no traceback on a missing root — is killed only by S12, which refuses
  the root instead. Declared guard against `open_sessions` listing the root with `os.listdir`.
