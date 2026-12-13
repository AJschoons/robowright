# friction.py — test ledger

Rows in `BEHAVIORS.md`. Every mutation below was a literal text replacement applied to the tree, the
whole suite run, and the file restored; `git status` was clean after the pass. Predictions were
written before each run, four mutations a round with disjoint predicted sets.

Run: `python3 skills/robowright/scripts/test_friction.py` (a few seconds)

## gather (2026-12-12)

Red at the skeleton step (an empty report, exit 0): 37 of 43 failed on their Thens. Green at red,
so each owed a kill first: C.1, C.2, R2.1, R2.2, R6.1, D8.1. Added after green with the blank-line
rule, so also owed: B.1 (an intake's closing line is not entry text), B.2 (a field cut off by a blank
line is reported).

| # | round | mutation | predicted | observed |
|---|---|---|---|---|
| M1 | 1 | `parse_known_args`: an unknown flag is ignored | C.1 | match |
| M2 | 1 | `gather` gains the alias `collect` | C.2 | match |
| M3 | 1 | any non-blank line outside an entry is reported | R2.1, R1.4, B.1 | match |
| M4 | 1 | the section heading pattern is any `## ` heading | R2.2, H2 | match |
| M5 | 2 | each entry's text is also printed raw to stderr | R6.1 | match |
| M6 | 2 | gather writes `.friction-seen` into the sessions root | D8.1 | match |
| M7 | 2 | a blank line no longer ends an entry | B.1, B.2 | match |
| M8 | 2 | a `#` heading ends a Lead log's section too | R1.4, R5.5, R5.6 | match |
| M9 | 3 | a field line outside an entry is not reported | B.2 | match |
| M10 | 3 | the copy match ignores the session directory | R4.4 | match |
| M11 | 3 | a continuation joins with no space | R1.7, H1 | match |
| M12 | 3 | a date is checked by pattern only, not the calendar | R3.5 | match |

R3.3b, added from the gate review, was red on the unfixed tree (`ValueError: Exceeds the limit (4300 digits)`, exit 1) and green after `WHOLE_MINUTES` was bounded to six digits: its baseline is its kill.

Three rounds of the four allowed. Every test is killed: the 37 by the red run, the other eight above, R3.3b by its baseline.

## signals, the register and standing (2026-12-12)

Red at the skeleton step (gather's U1 report, `issue` printing `{}` and exiting 0): 84 of the 90 new
tests failed on their Thens, a missing report key or a wrong exit. Green at red, so each owed a kill:
C.1, C.2, C.3, C.4, S6.10, S9.1. C.4 at its first length (50,000 spaces) could not fail: the lazy
title pattern took about 4 s on it, inside the 30 s timeout, so its Given was raised to 200,000.

| # | round | mutation | predicted | observed |
|---|---|---|---|---|
| M1 | 1 | minutes bound to five digits | C.1 | match |
| M2 | 1 | the title group back to lazy, `(.*?) *$` | C.4 | match (timeout) |
| M3 | 1 | the title is not stripped | C.3 | survived: M2's ` *$` strips the trailing run itself; re-run alone as M6 |
| M4 | 1 | gather writes `.gathered` into the sessions root | S9.1, D8.1 | match, and two RootTests that name no sessions root crashed on the write |
| M5 | 2 | minutes bound to seven digits | C.2 | match |
| M6 | 2 | the title is not stripped (alone) | C.3 | match |
| M7 | 2 | an `issue reopen` verb that finds the issue and writes | S6.10 | match |
| M8 | 2 | an outlier at exactly twice the median | S2.8 | match |
| M9 | 3 | `history` only before the resolution day, not on it | S4.2 | S4.2 and S4.9 (its entry is dated the resolution day) |
| M10 | 3 | the median includes the session itself | S2.1–S2.5, S2.7, S2.9, S2.10, G.2 | all but G.2, which asserts only the flagged session |
| M11 | 3 | the schema is not checked | S6.15, S6.17 | match |
| M12 | 3 | the register is written in place, the temporary file left | S9.2, S9.3 | match |

Added from the gate review, V.1–V.10 (refusals of a wrong shape). V.5–V.9 were red on the tree
before `issue_problem` checked kind, fix and sources (V.7 a traceback, exit 1): V.5–V.9's baseline
is their kill. Green there, so owed a kill:

| # | round | mutation | predicted | observed |
|---|---|---|---|---|
| M13 | 4 | `is_name` takes any string | V.1, V.10 | match |
| M14 | 4 | `count` takes a boolean | V.2 | match |
| M15 | 4 | the stored status checked only to be a string | V.3 | match |
| M16 | 4 | the stored date not checked | V.4 | match |

V.11 and V.12, from the second gate review, were red on the tree before the write checked the next id
and the read checked for a repeated id: their baseline is their kill.

Four rounds of the four allowed. Every test is killed: 84 by the red run, seven by their baseline, the
other eleven above by mutation.

Accepted untested: that a write interrupted before its rename leaves the old register whole. No test
can interrupt the process between the two steps.

## End-of-stack review

V.13 to V.15 were red on the tree before the fix, the schema check by equality and `link` with no
repeat check (two failures and one, each on its assertion): their baseline is their kill. They ran
outside the per-unit mutation ceiling, as the end-of-stack fix they prove.

S5.8 likewise: red on the tree that hid an open issue whose entry sources gather did not read (one
failure, exactly it), green once every open issue shows.

G.4 changed its Then by a Spec dispute (the brief resolves the accounting root as run-cost.py does,
fallback included): red on the tree with no fallback (one failure, exactly it), and the two root rows
that pinned `accounting: null` now expect the fallback.

## Polish (finish review)

S1.7b red first (one failure, exactly it). One round, each of the three ceiling comparisons
reverted to `is not None` on its own: predicted S1.7b for each, observed S1.7b for each (match).

## A close verb on a closed issue

Rows S6.18–S6.23. Red before the check: S6.18–S6.21 failed on their exit code (0 where 2 was
expected), 4 of the 33 in `RegisterWriteTests` and `RegisterRefusalTests`, nothing else. S6.22 and
S6.23 were green there, so each owed a kill. One round against the committed check, which sits after
the id lookup and before the fix and date checks; the scoped run was those two classes, plus
`WritesOnlyRegisterTests` for K6.

| # | mutation | predicted | observed |
|---|---|---|---|
| K1 | the check deleted | S6.18–S6.21 | match |
| K2 | the check refuses `resolved` only | S6.20, S6.21 | match |
| K3 | the check refuses `wont-fix` only | S6.18, S6.19 | match |
| K4 | the check moved into the id lookup, so `link` meets it too | S6.22, S6.23 | match |
| K5 | the refusal names the status the verb would set | S6.19, S6.20 | match |
| K6 | the check refuses every status, `open` included | S6.6, S6.7, S9.3, S6.8, S6.8b, S6.9, S6.9b | match |

Every new test is killed: S6.18–S6.21 by the red run and K1, S6.22 and S6.23 by K4.

Accepted untested: the check moved below the write of status, fix and date reddens nothing, since the
refusal still stops the save. No test can tell the two placements apart.
