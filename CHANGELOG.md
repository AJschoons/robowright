# Changelog

Landed 2026-09-18: the renames; the fresh Lead and per-brief Planner in both handbooks, with
`/planner brief <slug>` as the argument path; the `model` field through brief → `run.json` →
launch; a subagent default model set per session; the four Reviewer and one Reader agent files;
hunks-by-range in the review prompts; `rotate_sessions: true` as the template default;
`run-roster.py --tail` / `--since`; the transcript pin in the cost scripts; `run-cost.py`'s
`per request:` and `by role:` lines, quoted into every unit-close ledger entry; a 1-hour prompt
cache TTL, which a machine's `settings.json` may set. Later the same day: the post-publish watch as
a Lead duty; the delegation tiers (`robowright.json`, the Owner-only floor, `Decided (Lead)`, the
decision review at intake); the Planner's `rebrief` and `review` modes; models per role within
floors; the Explainer (explainer) with its two modes.

Landed 2026-09-19: every machine fact behind `~/.claude/robowright/profile.md` and every
platform fact behind the project hook; the extension points `skills/robowright/SKILL.md` lists, all but `reviewer.overlay`.

Landed 2026-10-22: `rw-git --dir <path> <form>`, the worktree resolved from `<path>` instead of the working
directory, through the same checks, since a `cd` outside a desktop-app session's folders does not stick;
`rw-git where`, printing the worktree, repository, git directory, kind and HEAD it resolved; and
`rw-git switch --detach <full id>`, with `switch <branch>` as the way back.

Landed 2026-10-23: every `rw-git switch` form passes `--no-overwrite-ignore`, so a switch that would replace an
ignored file the target tracks exits 1 instead; and on an install whose `launch.json` sets `unit.ticket_regex`, work
with no tracker key is briefed and launched, its unit id the session directory's name, and built directly from a
plain `--slug`.

Landed 2026-10-24: `accept.sh`'s teardown line deletes every unit branch of a stacked session, `robowright/<slug>`
and each `robowright/<slug>-u<N>` the integrated tip holds, where it named only the top unit's; a unit branch holding a
commit the tip lacks is printed as `kept` instead.

Landed 2026-10-25: `robowright-resolve.py` reads a project folder through its `robowright.json` `repos` when the
folder sits inside another repository's checkout, such as a projects root kept in git, instead of resolving the
enclosing checkout and refusing for want of a hook for its origin; a checkout's own root still resolves as that
checkout.

Landed 2026-11-27: `run-launch.sh --planner replan --project <dir> --ask <project>/asks/<file>.md`, the launcher mode
a Lead uses to start a replan Planner on the Owner's yes, with the brief mode's grants and no MCP server, a fixed prompt
naming the ask file, a `planner-<project>-replan-<n>` name and a launch line in the project's `DECISIONS.md`; the
`lead` skill's "Starting a Planner", with the order to follow when a launch is refused; and the planner skill's
launcher-started replan case.

Landed 2026-11-29: a unit is named to the Owner by its plain name, then its id, `Save notes as you type (U12)`, and a
project by its name, then its folder, `Sample notes app (sample)` (`robowright` → Contracts every role keeps, 11). The
name comes from a new `Name` column in the Task Breakdown, which the Planner fills with the row, and the project's
from an optional `name` in its `robowright.json`. A unit with no name falls back to the slug's tail; where the Unit
cell is a tracker key, to the key in the dashboard and the first three words of its Summary in the roster. A project
with no name falls back to the bare folder. The roster prints the unit label, in its table and in `--json`'s
`plan_unit`; the dashboard prints unit and project labels, and its Detailed TODO parser takes `**<name> (U12)**`
beside the old form. Paths, branches, commands, `run.json`, JSON keys and the dashboard's `/attention.json` keep the
id, the slug and the folder.

Landed 2026-12-12: friction notes. A hand-back gains §11 Friction, an intake §9 System friction, a direct build's
change description a `## Friction` section, and each Lead an append-only `FRICTION.md` under `launch.json`'s new
optional `friction_root`, all in one entry form with minutes lost and optional Owner minutes. `friction.py gather`
reads every entry and the signals a session's record holds (stops, refused events, gate holds, rebriefs, ceiling
hits, spend outliers) and writes nothing; `friction.py issue` is the only writer of the known-issues register,
`<friction_root>/issues.json`, where a resolved issue stops counting until an entry dated after its fix recurs.
`/robowright-tune`, manual-only, groups that by cause and proposes a fix for what recurred or cost real time, to the
builder's own setup, to Robowright, or as advice, and applies none of it. The Lead resolves the issue ids an
accepted unit names, and suggests the skill at project end.

Landed 2026-12-13: documents for the Owner in plain words. Every question is routed before it reaches the Owner, by
the new "Who decides a question" section of the Robowright skill: the Owner's layer is a short, concrete list, a
ratify-only question is the Lead's to decide and report, a design call inside an approved brief is the Planner's, and
a status is never asked. "Reversing a settled decision" on the shared floor now means reversing a decision the Owner
made, and "schema" a change to data a user already has. The owner brief opens with what changed, then at most three
questions under `## Needs you`, then `## Decided for you`, `## Try it yourself` and a one-line `## Details`, under a
300- or 600-word ceiling, with its citations in a sources file beside it and no code spot-check unless the Owner reads
code; a unit with nothing for the Owner gets a five-line short form. The dashboard counts the
questions under `## Needs you` and still reads `## Decide now` in an older brief. Contract 12 binds every Owner
document to plain words, and the doc-gate flags a bare id, a path alias or a citation column when the reader is the
Owner. `PROJECT.md` opens with a three-line `## Now` block the Lead rewrites at every launch, stop, intake and
accept; a change description opens with the outcome, with the ids and verification after it and `## Friction` last; a manual pass keeps only
the rows that need a human; and a file under `asks/` says in its first line that nothing in it needs the Owner.

Landed 2026-12-22: `accept.sh --land=squash|branch`, which puts a finished project branch on the base ref's branch, as
one squash or as the whole branch. It lands only when a record says that exactly the gates the line names passed on the
tree it lands. It writes `LANDED.json`, which the dashboard reads, and deletes no branch.

Landed 2026-12-22: an accept, of a session or a direct build, reads the target after moving it, and stops with nothing
recorded when the target is not at the commit it made. Before, a `branch.<target>.mergeOptions` setting in git's
configuration could leave the target without the work while the accept recorded it as landed.
