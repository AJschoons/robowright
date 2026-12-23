# The Owner's guide

*For the person running a project through Robowright. `README.md` describes how the system
moves. This guide describes how the Owner moves through it: what to decide, when, and what can
safely be left to the other roles. The commands for each task are in `../../MANUAL.md`.*

You are the Owner (owner). Six other roles do the work: the Planner plans, the Lead leads, the
Worker builds, the Reviewer reviews, the Reader reads, and the Explainer explains. The Owner's
part is deliberately small. You take part while the work is being **planned**, step away while
it is being **built**, and return when it is **ready for review**. In between, only the Lead
contacts you, and only about decisions that are yours.

## When to use Robowright

Robowright carries real overhead: a plan, a brief, a Lead, and a review at every gate. It
earns it when all three of these are true.

- **The scope is long-running.** Four or more hours of work, up to a full day or more.
- **The work should run completely autonomously.** Overnight, or while you work on something
  else.
- **Quality and correctness matter more than cost (token usage).** A single session generally
  uses fewer tokens; a multi-agent system can produce higher-quality results at higher usage.

If any of the three is false, consider a single session with an adversarial review at the end
instead. For a short task of one to three hours that should still be planned first and
run through Robowright, type `/one-off <ask>` in plan mode: you plan it in your own console,
and one Worker builds it on the cheaper model with no Lead.

## The Owner's path

Hexagons mark decisions only the Owner can make. Every other node is an action you take or a
stretch when you are not needed.

```mermaid
flowchart TD
    IDEA([An idea and, optionally, a time box]) --> LONG{Is the scope long-running?<br/>Four or more hours, up to a full day of work}
    LONG -->|No| PLAIN["Consider a single session with<br/>an adversarial review at the end,<br/>or /one-off for a one- to three-hour task"]
    LONG -->|Yes| AUTO{Should it run completely autonomously?<br/>Overnight, or while you work on something else}
    AUTO -->|No| PLAIN
    AUTO -->|Yes| QUAL{Do quality and correctness matter more than cost?<br/>A multi-agent run uses more tokens than a single session}
    QUAL -->|No| PLAIN
    QUAL -->|Yes| KICK[Start a Planner and answer its kickoff questions]

    subgraph planning [Planning: you take part in the conversation]
        KICK --> SET{{Decide Robowright settings, once:<br/>delegation level, a model per role, the review switches}}
        SET --> FIT1{{Fit call: which units feel deliverable,<br/>and which feel risky?}}
        FIT1 --> DIVE{{For each scope question, choose an option<br/>from the decision document}}
        DIVE -->|Another open question| DIVE
        DIVE --> FIT3{{Fit call: does the unit breakdown<br/>still feel deliverable?}}
        FIT3 --> BRIEF{{Ratify the first brief:<br/>its units, its one-way doors, its budget}}
    end

    BRIEF -->|Ratified| LEAD[Start the Lead in the project folder,<br/>then step away]

    subgraph away [Building: you are not part of the conversation]
        LEAD --> WAIT([The Lead watches, Workers build, Reviewers gate])
        WAIT -->|The Lead brings you a decision| CALL{{Answer it in your own words}}
        CALL -->|The Lead records the answer and resumes the session| WAIT
        WAIT -.->|You want the session stopped| BRAKE[Write the STOP file]
        BRAKE --> CALL
    end

    WAIT -->|A Robowright Session finishes| READ[Read the owner brief,<br/>then the decision review]

    subgraph review [Review: the work is now yours]
        READ --> OVER{Do you disagree with a decision<br/>made on your behalf?}
        OVER -->|No| REVIEW[Review the published work]
        REVIEW --> VERDICT{{Give your verdict}}
        OVER -->|Yes| FB[State what should change. A Planner writes a feedback brief<br/>and one more Robowright Session runs]
        VERDICT -->|Changes needed| FB
        VERDICT -->|Rejected| REJECT[The Lead records the rejection and the reason]
        VERDICT -->|Approved| ACCEPT([Accept the work. Anything another person reads is yours to send])
    end

    FB --> WAIT
    READ -.->|"Meanwhile, if the plan has more units,<br/>the Lead has a Planner write the next brief"| NEXT{{Ratify the next brief and its budget}}
    NEXT --> WAIT
    ACCEPT -->|It was the last unit| REPORT{{Read the project report.<br/>It is published only with your approval}}
```

The next brief does not wait for your review. The Lead requests it once the finished session is
folded back into the plan, so reviewing one stack and ratifying the next brief overlap. A
project hook may narrow this (→ Publishing): where only accepted work is a valid base, a brief that
depends on the stack under review waits until you accept it.

**When the project has a project branch.** If the project's `robowright.json` names a branch for the repository, its
work is accepted onto that branch, not onto `main`. The line the Lead hands you carries
`--onto=<that branch>`. Check the name before you run it. The `integrated:` line names the branch (`integrated: <id> on <branch>`), and `main` does not
change. A line whose `--onto` does
not match the project's `robowright.json`, or that has none when the project names a branch, stops with
`onto-mismatch` and changes nothing. If that branch is checked out somewhere with uncommitted or untracked files, the accept stops
and changes nothing (`main-dirty` for your main checkout, `onto-dirty` for another worktree).

You create that branch yourself, with a line you are handed at the start. When the project is finished, the Lead asks how
the branch should go onto `main`, and gives you one line to run:

- **as one squash**: `main` gains a single commit;
- **as the whole branch**: `main` gains the branch's own commits, plus one merge commit if `main` has commits the branch does not.

The line stops and changes nothing:

- unless a record says that every check the line lists passed on exactly what would land;
- when the two branches conflict, which is yours to resolve on the project branch, in whatever way you like;
- when the project branch moved since the line was written, or `main` moved since the checks ran;
- when the checkout that has `main` checked out has uncommitted or untracked files.

One stop can leave something behind: when an accept line, or this one, ends by saying the work did not land, nothing has
been recorded, but the checkout of the branch the work was going onto can be left with staged files or an extra merge
commit, and the thing to look at is a git setting for that branch in that checkout's configuration,
`branch.<branch>.mergeOptions`.

Tell the Lead once the line has run: it takes the branch's name out of the project's settings. Once it says that is done,
delete the branch with the line the land printed.

**When `main` moved before you accept.** Other work may land on `main` while a session runs. A project branch can
move the same way, and everything in this paragraph applies to it, with the branch's name where this says `main`. The
accept line then merges the session's work onto the newer `main` and lands it as one commit; it
does not refuse. If the two changed the same lines, it stops with nothing changed and says the
two conflict. Work built on earlier work that was still waiting lands only its own changes when it is accepted after
the earlier work. Each accept leaves a small local record of what it landed, or says it could not; an ordinary push or
clone does not carry it, and deleting it is safe once all work built on other waiting work has been accepted. When the
line cannot tell what the work was built from, it stops with nothing changed. That can happen when the earlier work was
accepted before your installed copy kept these records, from another copy of the repository, or before you made a fresh
copy; when a follow-up build carried it over; when its record could not be written or was deleted; or when it has not
been accepted at all. When it lands the work, the line also prints how many commits `main` gained
and a line that starts `gated:`.
`gated: yes` means a record file, saved in the same folder as the commit message file, names
exactly the merged result that landed, and every check it lists passed. The script does not check
who wrote that record or whether it lists every check the project has. The Lead writes it, and
tells you when a record it did not write is there. `gated: NO` means no such record covers the merged
result. That is allowed for a unit and the accept still goes through. Ask the Lead before you
accept if you want the merged result checked first.

## Decisions, in order

| When | What reaches you | What you are deciding | Where it is recorded |
|---|---|---|---|
| Kickoff | The Planner proposes the default Robowright settings | How often you are willing to be interrupted, and which model each role runs on | `robowright.json` in the project folder |
| End of Phase 1 | Every anticipated unit, sized (XS to XL) and rated for complexity | Which units you are confident in, which are risky, and which are stretch. Applies only when the project has a time box | The scope that Phase 2 negotiates |
| Each Phase 2 deep dive | A decision document: two or three options, each sized, with one recommended | The scope question itself. The Planner proposes and you decide | `PROJECT.md`, Resolved Decisions |
| End of Phase 5 | One exploration doc per unit, each sized | Whether the breakdown still feels deliverable before anything is built | `PROJECT.md`, Task Breakdown |
| End of a one-off's plan | The one unit's row, sized and rated, the model it implies, and the budget | Whether the plan is one unit, and whether the brief is the contract you want executed | `robowright.json`, then `BRIEF.md` |
| Each brief | `BRIEF.md`: units, acceptance checks, the one-way doors that stop the session, what is out of scope, and the budget | Whether this is the contract you want executed unattended, and what it may cost | `BRIEF.md` and `run.json` in the session directory |
| Mid-session, rarely | One message from the Lead: the options, what each costs downstream, and its recommendation | A decision on your floor (see below), or every stop if you chose `owner` delegation | `LEDGER.md` and `DECISIONS.md`, in your words |
| A session finishes | The owner brief and the decision review | Whether you agree with what was decided on your behalf, then whether the work is good | Accepted, rejected, or a feedback brief |
| A project with a project branch is finished | The Lead's question, then one line to run | Whether the branch goes onto `main` as one squash or whole | `PROJECT.md` |
| The last unit is accepted | `REPORT.md` | Whether it is accurate, and whether anyone else should read it | Published with your approval, or not at all |

## Who holds the work

The Owner holds the work at both ends. In the middle it moves between sessions that never
contact you. Every hand-off is a file, so any of it can be read without asking anyone.

A one-off has no Lead, and a Lead running for another project leaves its rows alone
(`skills/lead/SKILL.md`, "Whose row"). At its finish the Worker has a Reviewer write `INTAKE.md`
and the Explainer write the owner brief, and a stop waits for you on the roster or the
dashboard: you answer it and resume the session yourself.

```mermaid
sequenceDiagram
    actor O as Owner
    participant P as Planner
    participant L as Lead
    participant W as Worker
    participant R as Reviewer
    participant E as Explainer

    O->>P: Idea, inputs, time box
    P->>O: Settings, sizings, decision documents
    O->>P: Your decisions
    P->>O: PROJECT.md and the first BRIEF.md
    O->>L: Brief ratified, watch started
    L->>W: Launch
    loop Each unit
        W->>R: The unit's diff and its contract
        R->>W: ADVANCE or HOLD
    end
    opt A stop the Lead may not decide
        W->>L: Stopped, with the reason
        L->>O: The decision, with options
        O->>L: Your answer
        L->>W: Resume
    end
    W->>L: HANDOFF.md and HANDBACK.md
    L->>E: Write the owner brief
    E->>L: The owner brief
    L->>O: What was published, the owner brief, the decision review
    L->>P: Next brief, from the corrected plan
    P->>O: The next brief, to ratify
    O->>L: Accept it, or what to change
```

## Delegation level

The delegation level, chosen at kickoff, sets how much of a stopped session reaches you. A brief
may tighten it for a risky unit but never loosen it.

| Level | What reaches you | Suited to |
|---|---|---|
| `owner` | Every stop | The first project in a codebase, or any project whose plan you do not yet trust |
| `lead` | Your floor, plus approval of a rebrief when a session has stopped three times | Projects where execution decisions can be made for you, but a rewritten brief should be seen before it runs |
| `planner` (default) | Your floor, plus any rebrief the Planner is not confident in, and a second rebrief of the same work | Projects with a solid plan, where you want to return to finished work |

**The Owner's floor does not move, whatever the level.** In short it is money, time, what users
see, other people, and undoing a decision you made, plus whatever this machine's profile adds
under its Owner-only floor. The full list is the routing rule in the Robowright skill, "Who
decides a question". No role makes those decisions for you, and a STOP file
you wrote is only ever answered by you.

The remaining settings are on by default and apply at every level. `owner_brief`
(`review_guide` in an older file) and `project_report` are the Explainer's documents.
`plan_review: finish` (`planner_review: true` in an older file) has a fresh Planner check the
finished stack against the plan's intent inside the session, before it finishes and before you
read it: a small polish it asks for is applied there, except at `owner` level, where it comes to
you first. `off` skips it.

## Guidance for each decision

**Ratifying a brief.** This decision carries the most leverage. At `lead` or `planner`
delegation, very little below your floor returns to you until the session is done. Check four
things: each unit is something you could review in one sitting; every acceptance check is a
command that can be run rather than a judgment; the one-way doors you care about are listed as
stops; and what is out of scope is written down. Then check the budget. The Lead proposes it
from what comparable sessions cost, and the figure you ratify is the one enforced. No role
raises it.

**Answering a decision.** The Lead brings the options, their downstream cost, and a
recommendation. It may not choose for you, and it may not pre-empt you with a "safe" option.
Answer in a sentence you would be content to read in the decision log, because it is recorded
there and attributed to you. You do not run anything yourself: the Lead records your answer and
resumes the session.

**Reading the decision review.** Everything the Lead or a Planner decided under your delegation
reaches you once, ranked by how confident the decider was, each with the condition that would
make it wrong. Overruling a decision is not a message to a session. It is a feedback brief,
because undoing the decision is work.

**Reviewing.** Read the owner brief first. It opens with what you or a user can now do, then
at most three questions that are yours, each with the options and a recommendation, then the
three decisions made for you with the most consequence, then up to three things to try yourself.
It stays under 600 words, 300 for a small unit, and a unit with nothing for you gets five lines.
The session folder in its last line holds the rest; the sources file beside it says where each
sentence came from. Code lines with a question come only when the brief says you read code for
that unit, or you ask the Lead for them.

**Every other page written for you** follows the same plain words: an id appears only after
words saying what it is. The three lines under `## Now` at the top of `PROJECT.md` say what is
running, what waits on you and what is next, and the Lead rewrites them at every launch, stop,
intake and accept. A question in the Lead's report takes the owner brief's form. The manual pass
holds only rows that need you, or one line when nothing does. A change description opens with
what you or a user can now do, then what is still owed, with the branch, the reviewed tip and the
verification after them. The
files under `asks/` in the project folder are input for agents, and each says so in its first line.

**Stopping a session.** Write a `STOP` file in the session directory. A Worker treats that file
as one of its seven stop reasons, and it is the only one no other role may answer: the session
remains stopped until you delete the file and say what happens next. Ending the session
directly also works, but the Lead then finds an orphaned session rather than a stop with a
reason.

**Restarting a dead session.** When a Worker's process is gone and it cannot be resumed by id,
the Lead (or you, where the delegation is `owner`) records a `process-died` stop and a resume,
then restarts it with `run-launch.sh --resume --fresh`. The new process has no memory of the old
one: it starts from `run.json`, `LEDGER.md` and `HANDOFF.md`.

**Parking a session.** When a `briefed`, `done` or `stopped` session should be left alone rather
than launched, resumed or rebriefed, run
`python3 ~/.claude/skills/robowright/scripts/session-state.py <session_dir> park --by owner --reason "<why>"`.
Nobody else may park. Parking is terminal: no `unpark` exists. To continue the work later, have
a Planner write a new brief. Parking removes each lock in `run.json.locks` whose owner is this
session and records their names in `run.json.parked.released`. It leaves any lock another
session holds, and it never touches the worktree. The roster then lists the
session on a `parked:` line and the Lead leaves it be.

Park a `briefed` session only while the roster reads it `briefed` or `orphaned`, never while it
reads a live session. State `briefed` also covers a preflight that is running, and `park` does
not check for one.

**Freeing a waiting rotation's locks.** When a session reads `rotating` and its rotation cannot
start soon, because the plan's usage limit holds it or another session should have the device first, run
`python3 ~/.claude/skills/robowright/scripts/session-state.py <session_dir> release-locks --by owner --reason "<why>"`.
It is legal only while the session awaits rotation and holds a lock of its own. Run it only while
the roster shows no Claude session for the row; the tool does not check. It removes only
this session's own locks and leaves the rotation pending: the rotated session takes the lock again
when it starts, and the launcher refuses the rotation while another session holds it. The roster
then shows the row as `rotating` with the flag `locks-released`.

## Where to look

Observing is always optional and always possible. The Lead provides the observe command in the
same message that starts any background session.

| Question | Where to find the answer |
|---|---|
| What is in flight, blocked, or waiting on me? | Ask the Lead, or run the roster (`lead/scripts/run-roster.py`) |
| What state is this session in, and what may happen next? | `session-state.py <session_dir> status`, in `robowright/scripts/` |
| What has the session done so far? | `LEDGER.md` in the session directory, newest entry last |
| Why was a decision made? | `DECISIONS.md` in the project folder |
| What does a state or a verdict mean? | `STATES.md`, next to this file |
| How are sessions launched, watched and stopped on this machine? | The profile's Launch section |
| Where did the tokens go, by project, unit, role or model? | `robowright-cost.py --by …`, in `robowright/scripts/` (→ Accounting) |
| Where could the spend be cut, and by how much? | `/spend-debug` with a project, a unit slug, or `--since YYYY-MM-DD` |
| What keeps slowing the work, and what would fix it? | `/robowright-tune`, which reads every friction section, each Lead's `FRICTION.md` and the session signals through `friction.py`, and proposes fixes it never applies |
| What is every project and session doing right now, and what did each cost? | The dashboard, `tools/robowright-dash.py` in the clone (→ Dashboard) |

### Dashboard

`python3 <clone>/tools/robowright-dash.py` prints a summary of every project; add a project name for
its units, `--serve PORT` for a page per project, or `--once DIR` to write the pages. Run from the
clone (`tools/` is not linked), it reads each `PROJECT.md` Task Breakdown (a unit's purpose line is
its `Summary` cell, else its `Description`; its name is its `Name` cell, else its slug tail, printed
`Save notes as you type (U12)` in running text), each project's `robowright.json` `name` (printed
`Sample notes app (sample)` on the index and the project heading, and alone elsewhere on the pages;
browser notifications and a project with no name show the folder), each session's `run.json`, `events.jsonl`, `LEDGER.md`
and `HANDOFF.md`, and `records.jsonl` for spend. A session is filed under its `run.json.project`,
else the project its directory name captures. A finished card adds its newest plan-review verdict
and its owner brief's **Needs you** questions, or **Decide now** asks in a brief written
before that section, the brief read from `launch.json`'s `review_guide_dir`
(`reviews` when absent). The sessions root is `--runs-root`, else
`$ROBOWRIGHT_SESSIONS_ROOT`, else `launch.json`'s `sessions_root`, or it refuses as the roster does;
the projects root follows the same order, else the sessions root's parent. A project's spend line is
its `robowright-cost.py --by project` row, a card's its ticket's session records, both empty until
`--migrate` or a hook write. Each has requests, output tokens and active hours, plus dollars only
where the brief sets `spend_threshold_usd` or `spend_cap_usd` (for a project, every session's brief;
a direct build has none). Every page adds the status line's latest 5-hour and 7-day usage, if any.

## The status line

On a subscription, plan usage comes from the status line: `usage-tap.py` records each API
response's 5-hour and 7-day usage to `~/.claude/usage/latest.json`, where `claude-usage` and
`usage-guard` read it. Robowright ships no settings file, so the entry is yours to paste into
your own `~/.claude/settings.json`:

```json
"statusLine": {
  "type": "command",
  "command": "[ -x \"$HOME/.claude/skills/robowright/scripts/usage-tap.py\" ] || exit 0; exec \"$HOME/.claude/skills/robowright/scripts/usage-tap.py\""
}
```

The `-x` test leaves the status line blank rather than failing when the clone is not installed.

The Desktop app runs no status line. A Lead there saves the app's usage tool text to a file and
runs `claude-usage --record <file>`, which writes `latest.json` (`"source": "desktop-app"`; the tap
writes `"status-line"`) and `plan.json` beside it. `plan.json` holds facts the tap does not write:

```json
{"recorded_at": 1700000000, "source": "desktop-app", "plan": "Sample Plan", "extra_usage": false, "absent": ["five_hour"]}
```

`absent` lists the gate windows (`five_hour`, `seven_day`) the app's reading did not show; a missing window
it does not list is unknown, and the reader warns. With no app, write `plan.json` by hand in that
shape. `usage-guard --watch` writes `guard.json` every tick (`beat_at`, `pid`, `threshold`,
`watch_seconds`, `state`); `claude-usage` reads it to say whether the guard is alive. Both write the usage dir
(`$CLAUDE_USAGE_DIR`, default `~/.claude/usage`), so the sandbox of the session that runs each must
allow that write: without it `--record` exits 2 with `cannot write`, and the guard prints the same
warning on every tick.

## Accounting

Every session appends what it used to one ledger, `records.jsonl` in the accounting root. The
accounting root is `$ROBOWRIGHT_ACCOUNTING_ROOT`, else `launch.json`'s `accounting_root`, else a
folder named `accounting` beside the sessions root. `run-cost.py` and `robowright-cost.py` also
take `--accounting-root`, for that one command; the hook and the launcher do not. The ledger is
append-only: a line, once written, is never rewritten or reordered.

**What writes a record.** Each record covers one Claude session, one role and one model:
requests, tokens by class, estimated USD, wall and active seconds, and the newest plan-usage
reading.

- **A Worker's session end.** The SessionEnd hook appends that session's records. Its subagents
  are counted by agent type: `reviewer-code`, `reviewer-prose`, `reader`, `spec`, and `subagent`
  for any other type.
- **A Worker's unit close.** `run-cost.py --ledger --unit <id>` appends `unit`-scope records for
  that unit's `unit-start` to its first `unit-close`, less any time the session was stopped. It
  counts every request inside that window, from the pinned transcripts and from any other
  session in the worktree, such as one started by pasting the hand-off. A session end also
  appends any closed unit that has none.
- **A Planner, Lead or Explainer session end.** Each skill registers the same hook with its
  role. The session's subagents are bucketed by agent type, as a Worker's are, so a Reviewer a
  Planner spawned is counted in that Planner's session. The record's project is the session's
  folder name, unless the launch index names one.
- **The launch index.** When the launcher starts a session itself (`auto` mode), it appends one
  line to `launches.jsonl` naming that session's project, unit and session directory. A
  record reads it for those three fields only. In `paste` mode nothing is written, so on a
  ticket install that pastes, a Planner's, Lead's or Explainer's project is the folder the
  session ran in, while a Worker's is the tracker prefix (`SMPL`), which the launcher writes to
  `run.json` at `--pin` or after an `auto` start.
- **Catch-up.** A session ended with `claude stop`, or left idle, never runs its hook. For a
  Worker session, the launcher's `--rotate` and `--resume` and the Lead's intake record it
  instead. A Planner, Lead or Explainer session ended that way is never recorded. No session is
  recorded twice, whichever writer reaches it first, and a session directory is keyed by its
  physical path, so one reached through a symlink is still one directory.

**Reading it back.**

```sh
python3 ~/.claude/skills/robowright/scripts/robowright-cost.py --by project|unit|role|model|unit-id
```

prints one row per value: requests, tokens by class, estimated USD, active hours, and the plan
percentages of the newest record that carries a reading. `--json` prints the same for a script.
`--project <name>` keeps one project. `--since YYYY-MM-DD` keeps records written on or after that day, read in the
local offset each record was written in. `--by project`, `unit`, `role` and `model` sum
`session`-scope records only, and a row's active hours count each session once. `--by unit-id`
sums `unit`-scope records only, one row per unit of work and unit id (`sample-013-ledger U2`),
and a row's active hours count each unit window once, however many sessions ran inside it. The
two scopes measure the same tokens twice over, so no report adds them together; `--json` names
the one it summed in `scope`.

**Pricing is yours to maintain.** Every USD figure is an estimate from
`skills/robowright/pricing.json`. Model prices change often, and nothing fetches them for you:
when they change, edit the file's rows (USD per million tokens for input, output, cache read,
and the 5-minute and 1-hour cache writes) and set `updated_at`. A model id takes the row of its
longest matching key, else `default`; a key never matches mid-number, so `claude-opus-4-1`
does not match `claude-opus-4-10`. Every text report prints `prices as of <updated_at>`.
Once that date is more than 30 days old, every report warns on stderr and still prices with
the file. Without the file, every USD figure is null and every token count is unchanged. Each
record keeps the `price_as_of` it was priced at; editing the file does not reprice old records.
On a subscription the USD column is not what you pay; tokens and plan percentages are the
facts.

**Backfilling finished sessions.** `robowright-cost.py --migrate` appends records, tagged
`source: "migrate"`, for every Worker session under the sessions root whose `phase` is `done`.
The sessions root is `--runs-root`, else `$ROBOWRIGHT_SESSIONS_ROOT`, else `launch.json`'s
`sessions_root`. A directory with no `run.json`, or not `done`, is skipped by name. Running it
again appends nothing already present, including anything a hook recorded. Its limits:

- A migrated record's date is the day of the migration, so `--since` cannot separate the
  history it backfilled. Its price is that day's too. Its plan percentages are null, since that
  day's reading says nothing about the session.
- A session with no pinned transcripts is measured from its worktree's transcripts and marked
  `transcripts_pinned: false`. It leaves out any transcript another session directory pins or
  names as its `session_id`, whatever that directory's phase. A session started by pasting the
  hand-off and not yet pinned is named by nothing, so run `--migrate` when no such session is
  live on a shared worktree. Where several finished sessions shared one worktree, every other
  transcript in it is counted once, under the first of those session directories by name.
- Planner, Lead and Explainer sessions from before the hook existed are not migrated: nothing
  marks their role.

## What stays with the Owner

You never have to write a brief, watch a session, or read a build log. A role exists for each,
though you may do any of them. The one thing never done by hand is editing a session's
`run.json`: its state has a single writer, the state tool, and a hand edit is flagged on the
roster.

No role posts, replies, merges, accepts, pushes, or publishes on your behalf. Roles prepare
drafts, and the Owner sends them.

**Worktrees.** No session can write a repository's git directory, so a Worker's worktree is made by the launcher, as
you, on the launch after its dry run (`SECURITY.md` → What each role can write). Two cases come to you as a line to
run in your own shell: a build a session starts directly, outside the launcher (the planner handbook → Size `S` or
below), and a brief whose worktree is off the hook's convention, which the launcher refuses and prints.
