#!/usr/bin/env python3
"""Tests for accept.sh: the Owner's squash of a finished Robowright Session onto the main clone.

    python3 skills/lead/scripts/test_accept.py

Every test builds a synthetic repository under a scratch dir: a main clone on `main`, a worktree
on a session branch two commits ahead, a scratch projects root whose robowright.json names the
main clone, and a session dir whose run.json is baselined through session-state.py's `adopt`, so
the `accept` event meets a legal, logged session. accept.sh runs as a subprocess with HOME and git's
global config pointed at scratch, and with a `git` on PATH that records its argv and then runs
the real git. No test writes a hook, an fsmonitor or an editor. Never the real main clone.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ACCEPT = HERE / "accept.sh"
SESSION_STATE = HERE.parent.parent / "robowright" / "scripts" / "session-state.py"
MERGED_TREE = HERE / "merged_tree.py"
BRANCH = "robowright/sample-001-notes"
# accept()'s and direct()'s default: --tip names the branch's tip at the call.
TIP_NOW = object()
# A full commit id that names no commit in any fixture repository.
NO_COMMIT = "0" * 40
FIRST_SUBJECT = "notes: store a note's title"
SECOND_SUBJECT = "notes: show the title in the list"
EDITED = "notes: a note has a title\n\nsquashed from the sample-001 session\n"
PREPARED = "notes: a prepared title message\n\nwritten to a file before the accept\n# a note to self\n"
GIT_DEFAULT = "Squashed commit of the following:\n\ncommit 0123456789abcdef\n"
# A file the Owner can read that is no squash message: its text must never be printed or committed.
OUTSIDE_TEXT = "STAND-IN-TEXT-OUTSIDE (not a message)\n"
REAL_GIT = shutil.which("git")
# The accept line's portable spelling, which accept-in-target names.
INSTALLED = "~/.claude/skills/lead/scripts/accept.sh"
HARDENING = ["--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false"]
FIELD = "\x1f"
RECORDING_GIT = f"""#!/bin/sh
for a in "$@"; do printf '%s{FIELD}' "$a"; done >> "$GIT_ARGV_LOG"
printf '\\n' >> "$GIT_ARGV_LOG"
exec {REAL_GIT} "$@"
"""


def git_calls(log: Path) -> list:
    if not log.is_file():
        return []
    return [line.split(FIELD)[:-1] for line in log.read_text().splitlines()]


def runs_in(call: list, path: Path) -> bool:
    """A call that runs git inside `path`: `-C <path>` among its global options."""
    return any(call[i] == "-C" and os.path.realpath(call[i + 1]) == os.path.realpath(path) for i in range(len(call) - 1))


def gated_lines(text: str) -> list:
    """The lines of `text` that say whether a merging accept was gated."""
    return [line for line in text.splitlines() if line.startswith("gated:")]


def subcommand(call: list) -> str:
    """The git subcommand: the first argument after the global options and their values."""
    i = 0
    while i < len(call) and call[i].startswith("-"):
        i += 2 if call[i] in ("-c", "-C") else 1
    return call[i] if i < len(call) else ""


class AcceptCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # Resolved: macOS's temp dir is a link, and accept.sh prints canonical paths.
        root = Path(os.path.realpath(self.tmp.name))
        self.root = root
        self.home = root / "home"
        self.home.mkdir()
        self.main = root / "sample"
        self.worktree = root / "sample-wt"
        self.projects = root / "projects"
        self.dir = root / "sessions" / "sample-001-notes"
        self.unit_folder = self.dir / "prs" / "U1"
        self.unit_folder.mkdir(parents=True)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        (bin_dir / "git").write_text(RECORDING_GIT)
        (bin_dir / "git").chmod(0o755)
        self.path = f"{bin_dir}:{os.environ['PATH']}"
        self.log = root / "git-argv.log"
        self.given_repository()
        self.given_configured(self.main)
        self.given_allowlisted(self.main)
        self.given_session(phase="done")
        (self.dir / "INTAKE.md").write_text("# Intake\n")

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------ given

    def env(self):
        # An editor path that names no file: an accept that still asked git for one fails instead of waiting on a terminal.
        env = {k: v for k, v in os.environ.items() if k not in ("VISUAL", "EDITOR")}
        env.update(GIT_EDITOR="/nonexistent/editor", HOME=str(self.home), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   ROBOWRIGHT_PROJECTS_ROOT=str(self.projects), GIT_CEILING_DIRECTORIES=str(self.root))
        return env

    def accept_env(self):
        return dict(self.env(), PATH=self.path, GIT_ARGV_LOG=str(self.log))

    def git(self, where, *args):
        done = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, env=self.env())
        self.assertEqual(done.returncode, 0, f"git {args}: {done.stderr}")
        return done.stdout.strip()

    def commit(self, where, name, subject):
        (Path(where) / name).write_text(f"{subject}\n")
        self.git(where, "add", name)
        self.git(where, "commit", "-q", "-m", subject)

    def given_repository(self):
        self.main.mkdir()
        self.git(self.main, "init", "-q", "-b", "main")
        self.git(self.main, "config", "user.name", "Sample Owner")
        self.git(self.main, "config", "user.email", "owner@example.invalid")
        self.commit(self.main, "README.md", "readme: the sample app")
        self.git(self.main, "worktree", "add", "-q", "-b", BRANCH, str(self.worktree), "main")
        self.commit(self.worktree, "title.txt", FIRST_SUBJECT)
        self.commit(self.worktree, "list.txt", SECOND_SUBJECT)

    def given_configured(self, *repos):
        folder = self.projects / "sample"
        folder.mkdir(parents=True, exist_ok=True)
        entries = [{"name": Path(r).name, "path": str(r), "origin": "git@example.invalid:sample.git"} for r in repos]
        (folder / "robowright.json").write_text(json.dumps({"project": "sample", "repos": entries}) + "\n")

    def given_allowlisted(self, *repos):
        """launch.json's `repos`: the repositories the Owner trusts."""
        self.given_launch_json({"schema": 1, "repos": [str(r) for r in repos]})

    def given_launch_json(self, settings):
        path = self.home / ".claude" / "robowright" / "launch.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings) + "\n")

    def given_session(self, phase, worktree=None, units=None):
        """run.json baselined through `adopt`; its `base_sha` is the commit the fixture branch was cut from, main's
        merge base with it now, as `given_base_sha` replaces."""
        run = {
            "ticket": "sample-001-notes",
            "worktree": str(worktree or self.worktree),
            "phase": phase,
            "delegation": "planner",
            "rotate": None,
            "rebriefs": [],
            "stop_reason": None,
            "units": units or [{"id": "U1", "status": "done", "head": self.git(self.worktree, "rev-parse", "HEAD"), "gate_attempts": 1}],
            "base_sha": self.git(self.main, "merge-base", "main", self.git(self.worktree, "rev-parse", "HEAD")),
        }
        (self.dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
        done = subprocess.run([sys.executable, str(SESSION_STATE), str(self.dir), "adopt", "--by", "owner", "--reason", "fixture"],
                              capture_output=True, text=True, env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)

    def given_base_sha(self, commit):
        """run.json's `base_sha`, the field session-state.py's `rebase` writes, set to `commit` (removed when None) and
        baselined again."""
        run = self.run_json()
        run.pop("base_sha", None)
        if commit is not None:
            run["base_sha"] = commit
        (self.dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
        done = subprocess.run([sys.executable, str(SESSION_STATE), str(self.dir), "adopt", "--by", "owner", "--reason", "fixture"],
                              capture_output=True, text=True, env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)

    def given_landed(self, commit):
        """`commit`'s tree landed on main as an accept from main at its base lands it: a commit-tree of that tree parented
        on main, and main fast-forwarded to it. Returns the landed commit."""
        landed = self.git(self.main, "commit-tree", f"{commit}^{{tree}}", "-p", "main", "-m", "notes: an earlier unit, accepted")
        self.git(self.main, "merge", "--ff-only", "-q", landed)
        return landed

    def given_landed_as_a_merge(self, commit):
        """`commit` landed on a main that had moved: main gains CHANGELOG.md, then a commit whose tree is `commit` merged
        onto that main, so no commit on main carries `commit`'s own tree. Returns the landed commit."""
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the predecessor never saw")
        merged = self.git(self.main, "merge-tree", "--write-tree", "--no-messages", "main", commit).splitlines()[0]
        self.assertNotEqual(merged, self.git(self.main, "rev-parse", f"{commit}^{{tree}}"))
        landed = self.git(self.main, "commit-tree", merged, "-p", "main", "-m", "notes: an earlier unit, accepted by a merge")
        self.git(self.main, "merge", "--ff-only", "-q", landed)
        return landed

    def landing_ref(self, name):
        return f"refs/robowright/accepted/{name}"

    def given_landing_ref(self, name, value):
        """The landing ref named `name` in the main clone, pointing at `value`, written by the test's own git."""
        self.git(self.main, "update-ref", "--no-deref", self.landing_ref(name), value)

    def assert_landing_recorded(self, tip, out):
        """`tip`'s landing ref is main's new head, and stdout's one `landing ref: ` line, directly after `integrated:`,
        holds the ref's name and that id and not the target's name."""
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname)", "refs/robowright/").splitlines(),
                         [f"{self.landing_ref(tip)} {new}"])
        lines = out.splitlines()
        found = [i for i, line in enumerate(lines) if line.startswith("landing ref: ")]
        self.assertEqual(len(found), 1, out)
        self.assertTrue(lines[found[0] - 1].startswith("integrated:"), out)
        self.assertIn(self.landing_ref(tip), lines[found[0]])
        self.assertIn(new, lines[found[0]])
        self.assertNotIn("main", lines[found[0]])

    def assert_landing_not_recorded(self, tip, out, err):
        """No `landing ref: ` line on stdout, and one on stderr that says it was not written and holds the line that
        writes it."""
        self.assertEqual([line for line in out.splitlines() if line.startswith("landing ref: ")], [])
        lines = [line for line in err.splitlines() if line.startswith("landing ref: NOT written")]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("update-ref", lines[0])
        self.assertIn(self.landing_ref(tip), lines[0])
        self.assertIn(self.git(self.main, "rev-parse", "main"), lines[0])

    def base_lines(self, out, err):
        """The `base: ` lines accept printed, all on stdout."""
        self.assertNotIn("base: ", err)
        return [line for line in out.splitlines() if line.startswith("base: ")]

    def landed_names(self):
        return sorted(self.git(self.main, "ls-tree", "--name-only", "main").split())

    # ------------------------------------------------------------ when / then

    def accept(self, *options, message=EDITED, cwd=None, tip=TIP_NOW, timeout=None):
        """accept.sh with `options`, `--message` naming a file holding `message` unless `message` is None, and `--tip`
        naming the session branch's tip now (or `tip`; none when None), run from `cwd` (the scratch root unless given),
        failing the test past `timeout` seconds when given."""
        if tip is not None:
            options = ("--tip", self.branch_tip() if tip is TIP_NOW else tip, *options)
        if message is not None:
            options = ("--message", str(self.message_file(message)), *options)
        done = subprocess.run(["bash", str(ACCEPT), *options, str(self.dir)], capture_output=True, text=True,
                              env=self.accept_env(), cwd=cwd or self.tmp.name, timeout=timeout)
        return done.returncode, done.stdout, done.stderr

    def branch_tip(self):
        """The session branch's tip in the main clone, or a full id naming no commit when the branch is gone."""
        done = subprocess.run(["git", "-C", str(self.main), "rev-parse", "--verify", "--quiet", f"refs/heads/{BRANCH}"],
                              capture_output=True, text=True, env=self.env())
        return done.stdout.strip() or NO_COMMIT

    def message_path(self):
        """Where the hook puts the squash message: the unit's folder under the session's prs/."""
        return self.unit_folder / "commit-message.txt"

    def message_file(self, text):
        path = self.message_path()
        path.write_text(text)
        return path

    def given_unwritable_tmpdir(self):
        scratch = self.root / "scratch-tmp"
        scratch.mkdir()
        scratch.chmod(0o500)
        return scratch

    def given_accept_scripts_in_the_main_clone(self):
        """accept.sh, owner_git.py and session_write.py committed in the main clone, as in this repository, and the
        branch rebased onto them; returns the clone's own accept.sh."""
        for script in (ACCEPT, HERE.parent.parent / "robowright" / "scripts" / "owner_git.py",
                       HERE.parent.parent / "robowright" / "scripts" / "session_write.py"):
            copy = self.main / script.relative_to(HERE.parent.parent.parent)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(script, copy)
        (self.main / ".gitignore").write_text("__pycache__/\n")
        self.git(self.main, "add", "skills", ".gitignore")
        self.git(self.main, "commit", "-q", "-m", "skills: the accept scripts, in the clone they integrate into")
        self.git(self.worktree, "rebase", "-q", "main")
        return self.main / "skills" / "lead" / "scripts" / "accept.sh"

    def snapshot(self):
        """Everything a refusal must leave alone: the main clone's HEAD, status and refs, and the session dir's files but
        the message, which the call itself writes; a file nobody may read, by its mode."""
        files = {str(p.relative_to(self.dir)): p.read_bytes() if os.access(p, os.R_OK) else p.stat().st_mode
                 for p in sorted(self.dir.rglob("*")) if p.is_file() and p != self.message_path()}
        return (self.git(self.main, "rev-parse", "HEAD"), self.git(self.main, "status", "--porcelain"),
                self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname)"), files)

    def run_json(self):
        return json.loads((self.dir / "run.json").read_text())

    def assert_refused(self, name, *options, message=EDITED, tip=TIP_NOW):
        before = self.snapshot()
        code, _, err = self.accept(*options, message=message, tip=tip)
        self.assertEqual(code, 2, err)
        self.assertIn(f"refused: {name}: ", err)
        self.assertEqual(self.snapshot(), before)
        return err

    # ------------------------------------------------------------ the merged-tree record

    def merged_tree_of(self, merge_base=None):
        """The tree git merges the branch's tip onto main to, read with the test's own git: the fixtures name no
        attribute, so it is the tree a merging accept lands. `merge_base`, when given, goes in as --merge-base=."""
        options = [f"--merge-base={merge_base}"] if merge_base else []
        return self.git(self.main, "merge-tree", "--write-tree", "--no-messages", *options, "main", BRANCH).splitlines()[0]

    def gate(self, name, verdict="pass", **extra):
        """One gate as a merged-tree record lists it: a name, a verdict, the verdict line and the log's path; `extra`
        adds a reason or replaces any of them."""
        return dict({"name": name, "verdict": verdict, "line": f"{name}: Ran 3 tests, OK",
                     "log": str(self.root / "logs" / f"{name}.log")}, **extra)

    def gated_record(self, **values):
        """A merged-tree record that is gated for an accept run now: the tree of the tip merged onto main, main, the
        tip, and two passing gates; `values` replace any of them."""
        record = {"tree": self.merged_tree_of(), "onto": self.git(self.main, "rev-parse", "main"), "tip": self.branch_tip(),
                  "at": "2026-01-02T03:04:05+00:00", "gates": [self.gate("python-suites"), self.gate("conventions")]}
        record.update(values)
        return record

    def given_merged_tree_record(self, value, folder=None):
        """MERGED-TREE.json beside the message, in `folder` (the session's unit folder unless given): `value` as JSON,
        or its text as is when it is a str. Returns the record's path."""
        path = (folder or self.unit_folder) / "MERGED-TREE.json"
        path.write_text(value if isinstance(value, str) else json.dumps(value) + "\n")
        return path

    def accepted_record(self, folder=None):
        """ACCEPTED.json in `folder`, the session's unit folder unless given."""
        return json.loads(((folder or self.unit_folder) / "ACCEPTED.json").read_text())

    def the_gated_line(self, out, err):
        """The one `gated:` line accept printed, on stdout; fails when there is none, more than one, or one on stderr."""
        self.assertEqual(gated_lines(err), [], err)
        lines = gated_lines(out)
        self.assertEqual(len(lines), 1, out)
        return lines[0]


class HappyPathTests(AcceptCase):
    """L1 · a done session with an intake, a tip ahead of main, a clean main clone and a message file is integrated."""

    def setUp(self):
        super().setUp()
        self.old_main = self.git(self.main, "rev-parse", "main")
        self.tip = self.git(self.main, "rev-parse", BRANCH)
        self.code, self.out, self.err = self.accept()

    def test_accept__main_gains_one_commit_on_the_old_main_with_the_tips_tree(self):
        """L1.1 main moves by exactly one commit, parented on the old main, carrying the tip's tree — anything else replays or loses the session's work."""
        self.assertEqual(self.code, 0, self.err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, self.old_main])
        self.assertEqual(self.git(self.main, "rev-parse", f"{new}^{{tree}}"), self.git(self.main, "rev-parse", f"{self.tip}^{{tree}}"))

    def test_accept__the_commit_message_is_the_message_files(self):
        """L1.2 the squash commit carries the --message file's text — the Owner's reviewed message would not be what is integrated."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main").strip(), EDITED.strip())

    def test_accept__run_json_records_the_accepted_sha_through_the_accept_event(self):
        """L1.4 run.json.accepted = {sha, at} for the new main, and events.jsonl ends with `accept` — the roster and intake could not tell an accepted session from one awaiting acceptance."""
        self.assertEqual(self.code, 0, self.err)
        accepted = self.run_json().get("accepted") or {}
        self.assertEqual(accepted.get("sha"), self.git(self.main, "rev-parse", "main"))
        self.assertTrue(accepted.get("at"))
        last = json.loads((self.dir / "events.jsonl").read_text().splitlines()[-1])
        self.assertEqual((last["event"], last.get("refused", False)), ("accept", False))

    def test_accept__prints_that_the_integrated_tree_is_the_tips(self):
        """L1.5 the output says `tree-identical: yes` — the Owner has no line to check the squash against the reviewed tip."""
        self.assertEqual(self.code, 0, self.err)
        self.assertIn("tree-identical: yes", self.out)

    def test_accept__prints_the_teardown_line_and_never_runs_it(self):
        """L1.6 the worktree-remove line is printed and the worktree and branch still exist — teardown is the Owner's."""
        self.assertEqual(self.code, 0, self.err)
        self.assertIn(f"worktree remove {self.worktree}", self.out)
        self.assertTrue(self.worktree.is_dir())
        self.assertEqual(self.git(self.main, "rev-parse", BRANCH), self.tip)

    def test_accept__prints_no_moved_main_line_when_main_has_not_moved(self):
        """MV12 main still where the session was cut: no `main moved` and no `patch-id:` line — the Owner would read a merge report for an accept that merged nothing."""
        self.assertEqual(self.code, 0, self.err)
        self.assertNotIn("main moved", self.out + self.err)
        self.assertNotIn("patch-id:", self.out + self.err)


class TeardownTests(AcceptCase):
    """TD1–TD5 · the teardown line's `branch -D` names every unit branch the integrated tip holds, and only those."""

    def given_stack(self):
        """U2 on `<BRANCH>-u2`, cut from U1's tip with one more commit, checked out in the worktree; returns its tip."""
        u1 = self.git(self.worktree, "rev-parse", "HEAD")
        self.git(self.worktree, "switch", "-q", "-c", f"{BRANCH}-u2")
        self.commit(self.worktree, "sort.txt", "notes: sort the list by title")
        u2 = self.git(self.worktree, "rev-parse", "HEAD")
        self.given_session(phase="done", units=[
            {"id": "U1", "status": "done", "branch": BRANCH, "head": u1, "gate_attempts": 1},
            {"id": "U2", "status": "done", "branch": f"{BRANCH}-u2", "head": u2, "gate_attempts": 1},
        ])
        return u2

    def deleted(self, out):
        """The branches the printed teardown line's `branch -D` names."""
        line = next(line for line in out.splitlines() if " branch -D " in line)
        words = shlex.split(line.split("&&")[-1])
        return words[words.index("-D") + 1:]

    def accepted(self, tip):
        code, out, err = self.accept(tip=tip)
        self.assertEqual(code, 0, err)
        return out

    def test_accept__the_teardown_deletes_every_unit_branch_of_a_stack(self):
        """TD1 a 2-unit stack's line deletes both unit branches — U1's was left behind after U18 and U15."""
        out = self.accepted(self.given_stack())
        self.assertEqual(sorted(self.deleted(out)), [BRANCH, f"{BRANCH}-u2"])

    def test_accept__a_single_unit_teardown_deletes_its_one_branch(self):
        """TD2 one unit's line deletes its one branch — the session's branch would outlive its accept."""
        out = self.accepted(self.branch_tip())
        self.assertEqual(self.deleted(out), [BRANCH])

    def test_accept__a_unit_branch_holding_commits_the_tip_lacks_is_kept_and_named(self):
        """TD3 a unit branch with a commit the tip lacks is left out of `branch -D` and named as kept — running the line would lose that commit."""
        tip = self.given_stack()
        self.git(self.main, "worktree", "add", "-q", str(self.root / "u1-wt"), BRANCH)
        self.commit(self.root / "u1-wt", "late.txt", "notes: a fix made on U1 after U2 was cut")
        self.git(self.main, "worktree", "remove", str(self.root / "u1-wt"))
        out = self.accepted(tip)
        self.assertEqual(self.deleted(out), [f"{BRANCH}-u2"])
        self.assertIn(f"kept: {BRANCH} ", out)

    def test_accept__a_branch_that_only_shares_the_sessions_prefix_is_not_deleted(self):
        """TD4 `<BRANCH>-u2x` and `<BRANCH>-review` stay out of `branch -D` — another session's branch would be deleted."""
        tip = self.given_stack()
        self.git(self.main, "branch", f"{BRANCH}-u2x", tip)
        self.git(self.main, "branch", f"{BRANCH}-review", tip)
        out = self.accepted(tip)
        self.assertEqual(sorted(self.deleted(out)), [BRANCH, f"{BRANCH}-u2"])

    def test_accept__a_worktree_off_the_sessions_branches_deletes_only_its_own(self):
        """TD5 a worktree on `notes-by-hand` deletes that branch alone — `robowright/<slug>` is not the branch this session claims."""
        self.git(self.worktree, "switch", "-q", "-c", "notes-by-hand")
        self.commit(self.worktree, "sort.txt", "notes: sort the list by title")
        self.given_session(phase="done")
        out = self.accepted(self.git(self.worktree, "rev-parse", "HEAD"))
        self.assertEqual(self.deleted(out), ["notes-by-hand"])

    def given_branch_moves_when_the_teardown_is_composed(self):
        """The first `for-each-ref` accept.sh runs first moves BRANCH to a child of its tip: a commit a live session made
        after the tip check."""
        tip = self.branch_tip()
        child = self.git(self.main, "commit-tree", f"{tip}^{{tree}}", "-p", tip, "-m", "notes: a commit after the tip check")
        mark = self.root / "move-once"
        mark.write_text("")
        (self.root / "bin" / "git").write_text(RECORDING_GIT.replace(f"exec {REAL_GIT}", f"""case " $* " in
  *" for-each-ref "*) if [ -f {shlex.quote(str(mark))} ]; then
    rm -f {shlex.quote(str(mark))}
    {REAL_GIT} -C {shlex.quote(str(self.main))} update-ref refs/heads/{BRANCH} {child}
  fi ;;
esac
exec {REAL_GIT}"""))
        return tip

    def test_accept__a_branch_that_moves_past_the_tip_during_the_accept_is_kept_and_the_line_still_prints(self):
        """TD6 a branch moved past the tip once the tip was checked is kept, and the line removes only the worktree — accept.sh exited 1 under bash 3.2 after main had moved, printing a bare `branch -D`."""
        tip = self.given_branch_moves_when_the_teardown_is_composed()
        code, out, err = self.accept(tip=tip)
        self.assertEqual(code, 0, err)
        self.assertNotIn("branch -D", out)
        self.assertIn(f"worktree remove {self.worktree}\n", out)
        self.assertIn(f"kept: {BRANCH} ", out)

    def test_accept__a_branch_run_json_names_outside_the_sessions_own_is_not_deleted(self):
        """TD7 a unit `run.json` lists on `robowright/sample-002-other` stays out of `branch -D` — a session could have the Owner delete any branch by writing its name."""
        tip = self.branch_tip()
        self.git(self.main, "branch", "robowright/sample-002-other", tip)
        self.given_session(phase="done", units=[
            {"id": "U1", "status": "done", "branch": BRANCH, "head": tip, "gate_attempts": 1},
            {"id": "U2", "status": "done", "branch": "robowright/sample-002-other", "head": tip, "gate_attempts": 1},
        ])
        out = self.accepted(tip)
        self.assertEqual(self.deleted(out), [BRANCH])


class RefusalTests(AcceptCase):
    """L3–L8 · each preflight refuses by name, exit 2, and changes nothing."""

    def test_accept__refused_when_the_main_worktree_is_dirty(self):
        """L3 a modified tracked file in the main clone is refused main-dirty — the fast-forward would run over the Owner's uncommitted work."""
        (self.main / "README.md").write_text("an edit the Owner has not committed\n")
        self.assert_refused("main-dirty")

    def test_accept__refused_when_the_session_has_no_intake(self):
        """L4 no INTAKE.md is refused intake-missing — the plan would never absorb what the session changed."""
        (self.dir / "INTAKE.md").unlink()
        self.assert_refused("intake-missing")

    def test_accept__refused_when_the_session_is_not_done(self):
        """L5 phase end-of-stack is refused phase-not-done — unreviewed, unfinished work would be integrated."""
        self.given_session(phase="end-of-stack")
        self.assert_refused("phase-not-done")

    def test_accept__refused_when_the_session_is_already_accepted(self):
        """L7 a second accept of an accepted session is refused already-accepted — main, at the first squash, is past the tip, and an accept that ran anyway would land an empty commit and overwrite accepted (gate F3)."""
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assert_refused("already-accepted")

    def test_accept__an_unreadable_run_json_is_an_error_and_not_a_refusal(self):
        """L8 a truncated run.json exits 1 naming the file, with no refusal line — it was refused phase-not-done quoting a phase the file never held (gate F1)."""
        (self.dir / "run.json").write_text('{"phase": "do')
        code, _, err = self.accept()
        self.assertEqual(code, 1, err)
        self.assertIn("is not readable JSON", err)
        self.assertNotIn("refused:", err)


class MovedMainTests(AcceptCase):
    """MV1, MV2, MV7, MV9, MV10 · main gained CHANGELOG.md after the session was cut: the tip is merged onto it as one
    commit, and the output says how far main moved and whether the landed diff is the branch's."""

    def setUp(self):
        super().setUp()
        self.cut = self.git(self.main, "rev-parse", "main")
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
        self.moved = self.git(self.main, "rev-parse", "main")
        self.code, self.out, self.err = self.accept()

    def test_accept__a_main_with_a_commit_the_tip_lacks_gains_one_commit_holding_both(self):
        """MV1 a moved main gains one commit on the moved main whose tree holds main's CHANGELOG.md and the session's two files — the squash of the tip's tree would silently revert main's newer commit, and a refusal leaves a finished session unaccepted."""
        self.assertEqual(self.code, 0, self.err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, self.moved])
        self.assertEqual(sorted(self.git(self.main, "ls-tree", "--name-only", new).split()),
                         ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])

    def test_accept__a_moved_main_records_the_merged_commit_as_accepted(self):
        """MV2 run.json.accepted.sha is the commit the merging accept landed — the roster and intake would read a landed session as awaiting acceptance."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual((self.run_json().get("accepted") or {}).get("sha"), self.git(self.main, "rev-parse", "main"))

    def test_accept__a_moved_main_says_it_moved_one_commit_since_the_cut(self):
        """MV7 the output says `main moved: 1 commit since <cut>`, the cut being the merge base of main and the tip — the Owner is not told the landed tree is not the reviewed one."""
        self.assertEqual(self.code, 0, self.err)
        self.assertIn(f"main moved: 1 commit since {self.cut}", self.out)

    def test_accept__a_moved_main_says_the_landed_diff_is_the_branchs(self):
        """MV9 main editing beside the change prints `patch-id: same` — the Owner cannot tell the landed diff is the reviewed one."""
        self.assertEqual(self.code, 0, self.err)
        self.assertIn("patch-id: same", self.out)

    def test_accept__a_moved_main_prints_no_tree_identical_line(self):
        """MV10 a merging accept exits 0 and prints no `tree-identical` line — `tree-identical: NO` with exit 1 would fail every merging accept."""
        self.assertEqual(self.code, 0, self.err)
        self.assertNotIn("tree-identical", self.out + self.err)


class MovedMainOutputTests(AcceptCase):
    """MV8, MV11 · how far main moved, counted from the cut, and a landed diff that is not the branch's."""

    def test_accept__a_main_moved_two_commits_says_two_commits_since_the_cut(self):
        """MV8 main gaining CHANGELOG.md and NEWS.md prints `main moved: 2 commits since <cut>` — a count from another base tells the Owner the wrong distance."""
        cut = self.git(self.main, "rev-parse", "main")
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
        self.commit(self.main, "NEWS.md", "news: a second commit the session never saw")
        code, out, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assertIn(f"main moved: 2 commits since {cut}", out)

    def test_accept__says_the_patch_id_differs_when_main_already_made_one_of_the_sessions_edits(self):
        """MV11 main committing the session's title.txt identically, with NEWS.md in the same commit, integrates, exit 0, and prints `patch-id: DIFFERENT` — the Owner reads `same` for a commit that is not the reviewed change."""
        # The session's text under main's own subject: the session's commit itself would make main an ancestor of the tip.
        # NEWS.md in the same commit, so main's tree is no tree of the branch's.
        (self.main / "title.txt").write_text(f"{FIRST_SUBJECT}\n")
        (self.main / "NEWS.md").write_text("news: the title, made on main\n")
        self.git(self.main, "add", "title.txt", "NEWS.md")
        self.git(self.main, "commit", "-q", "-m", "notes: the title, made on main")
        code, out, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assertIn("patch-id: DIFFERENT", out)


class MovedMainMergeTests(AcceptCase):
    """MV3–MV6 · the merge onto a moved main: git finds the base, no attribute from a checkout, index or core.attributesFile steers it, a conflict is refused."""

    def given_notes_at_the_cut(self):
        """notes.txt, eight lines, committed on main; the branch rebased onto it and spelling out line 6; run.json naming
        the new tip."""
        (self.main / "notes.txt").write_text(NOTES)
        self.git(self.main, "add", "notes.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: eight lines")
        self.git(self.worktree, "rebase", "-q", "main")
        (self.worktree / "notes.txt").write_text(NOTES.replace("line 6\n", "line six\n"))
        self.git(self.worktree, "commit", "-q", "-am", "notes: spell out six")
        self.given_session(phase="done")

    def main_edits_notes(self, old, new, subject):
        (self.main / "notes.txt").write_text(NOTES.replace(old, new))
        self.git(self.main, "commit", "-q", "-am", subject)

    def test_accept__a_moved_main_merge_refuses_a_base_run_json_names_off_main(self):
        """MV3 run.json.base_sha naming the session's tip, on a main moved by CHANGELOG.md, is refused base-mismatch with nothing written — a session could choose what the merge drops by writing its base."""
        tip = self.branch_tip()
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
        self.given_base_sha(tip)
        self.assert_refused("base-mismatch")

    def test_accept__a_moved_main_merge_runs_no_driver_the_main_checkout_names(self):
        """MV4 a `.gitattributes` on main naming a merge driver that always fails for notes.txt, main spelling out line 3 beside the session's line 6, lands both edits — the merge would run a driver main's checkout names, as the Owner."""
        self.given_notes_at_the_cut()
        self.main_edits_notes("line 3\n", "line three\n", "notes: spell out three")
        (self.main / ".gitattributes").write_text("notes.txt merge=refuses\n")
        self.git(self.main, "add", ".gitattributes")
        self.git(self.main, "commit", "-q", "-m", "attributes: a merge driver for notes")
        self.git(self.main, "config", "merge.refuses.driver", "false")
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "show", "main:notes.txt"),
                         "line 1\nline 2\nline three\nline 4\nline 5\nline six\nline 7\nline 8")

    def test_accept__refused_range_conflicts_when_main_added_the_sessions_file_with_other_text(self):
        """MV5 main adding list.txt with its own text after the cut is refused range-conflicts, nothing written anywhere — a half-applied merge would leave the Owner's main mid-conflict, or drop one side's line."""
        self.commit(self.main, CONFLICTING, "changelog: a commit the session never saw")
        self.assert_refused("range-conflicts")

    def test_accept__refused_range_conflicts_when_main_changed_the_line_the_session_changed(self):
        """MV6 main rewriting line 6, the line the session spelled out, is refused range-conflicts, nothing written anywhere — one side's edit to that line would be lost."""
        self.given_notes_at_the_cut()
        self.main_edits_notes("line 6\n", "line 6, edited on main\n", "notes: edit line 6 on main")
        self.assert_refused("range-conflicts")


# The session's own commit in the stacked fixtures: it rewrites list.txt, the file the predecessor added.
OWN_SUBJECT = "notes: list the titles by date"
# A second predecessor's commit, rewriting list.txt before the session does.
SECOND_PREDECESSOR_SUBJECT = "notes: list the titles by name"


class StackedCase(AcceptCase):
    """A session cut from its predecessor's reviewed tip. The predecessor P is the fixture branch's two commits, cut
    from main; the session's own commit rewrites list.txt, which P added, so a merge from the cut conflicts. P lands as
    a commit-tree of its tip's tree on main (`given_landed`), the commit an accept from main at its base makes."""

    def setUp(self):
        super().setUp()
        self.cut = self.git(self.main, "rev-parse", "main")
        self.p = self.branch_tip()

    def given_session_on(self, predecessor, base_sha):
        """The session's own commit on `predecessor`, the branch's tip now, and run.json naming it with `base_sha`;
        returns the session's tip."""
        self.assertEqual(self.branch_tip(), predecessor)
        self.commit(self.worktree, "list.txt", OWN_SUBJECT)
        self.given_session(phase="done")
        self.given_base_sha(base_sha)
        return self.branch_tip()

    def tree(self, commit):
        return self.git(self.main, "rev-parse", f"{commit}^{{tree}}")


class StackedSessionTests(StackedCase):
    """SB1–SB3, SB7 · a stacked session accepted after its predecessor landed merges from the tip it was cut from, which
    git derives, and lands only its own changes."""

    def test_accept__a_session_on_a_landed_predecessor_lands_its_own_tree_from_the_predecessors_tip(self):
        """SB1 P landed as main's head and base_sha naming P's tip: exit 0, one commit on the landed commit carrying the session tip's tree, a `base: ` line naming P's tip and the landed commit, `patch-id: same`, and `main moved: 1 commit since <the cut>` — git's own base, the cut, puts P's changes on both sides and the accept conflicts."""
        landed = self.given_landed(self.p)
        tip = self.given_session_on(self.p, self.p)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, landed])
        self.assertEqual(self.tree(new), self.tree(tip))
        lines = self.base_lines(out, err)
        self.assertEqual(len(lines), 1, out)
        self.assertIn(self.p, lines[0])
        self.assertIn(landed, lines[0])
        self.assertIn("patch-id: same", out)
        self.assertIn(f"main moved: 1 commit since {self.cut}", out)

    def test_accept__a_session_on_a_landed_predecessor_keeps_a_later_main_commit(self):
        """SB2 SB1, and main then gains CHANGELOG.md: exit 0, main's names plus the session's own list.txt text, `patch-id: same`, and `main moved: 2 commits since <the cut>` — the derived base would drop main's newer commit, or count from it."""
        self.given_landed(self.p)
        self.given_session_on(self.p, self.p)
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.landed_names(), ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])
        self.assertEqual(self.git(self.main, "show", "main:list.txt"), OWN_SUBJECT)
        self.assertIn("patch-id: same", out)
        self.assertIn(f"main moved: 2 commits since {self.cut}", out)

    def test_accept__a_session_on_two_landed_predecessors_merges_from_the_newer(self):
        """SB3 P1 landed, then P2 (cut from P1's tip, rewriting list.txt) landed; the session on P2's tip, base_sha P2's tip: exit 0, the `base: ` line names P2's tip and not P1's, and the squash carries the session tip's tree — the older match puts P2's change on both sides."""
        self.given_landed(self.p)
        self.commit(self.worktree, "list.txt", SECOND_PREDECESSOR_SUBJECT)
        p2 = self.branch_tip()
        self.given_landed(p2)
        tip = self.given_session_on(p2, p2)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        lines = self.base_lines(out, err)
        self.assertEqual(len(lines), 1, out)
        self.assertIn(p2, lines[0])
        self.assertNotIn(self.p, lines[0])
        self.assertEqual(self.tree("main"), self.tree(tip))

    def test_accept__a_session_on_a_landed_predecessor_still_refuses_a_conflict_in_its_own_range(self):
        """SB7 SB1's stack, and main then rewrites list.txt, the line the session's own commit rewrites, with other text: refused range-conflicts, not base-mismatch, nothing written — a conflict in the session's own range would be named as a disagreement about its base, or land one side."""
        self.given_landed(self.p)
        self.given_session_on(self.p, self.p)
        self.commit(self.main, "list.txt", "notes: list the titles, edited on main")

        err = self.assert_refused("range-conflicts")

        self.assertNotIn("base-mismatch", err)


class StackedCrossCheckTests(StackedCase):
    """SB4–SB6, SB8–SB10 · run.json's base_sha is only compared with the base git derives: any disagreement on a moved
    main is refused base-mismatch with nothing written; an unmoved main never reads it."""

    def test_accept__a_derived_base_base_sha_does_not_name_is_refused_naming_both(self):
        """SB4 main committing the session's title.txt identically, base_sha the cut: refused base-mismatch naming the derived commit and base_sha, nothing written — a merge from a base the session did not say it was cut from drops or re-carries changes silently."""
        first = self.git(self.main, "rev-parse", f"{BRANCH}~1")
        # The session's text under main's own subject: the same subject in the same second is the session's commit.
        (self.main / "title.txt").write_text(f"{FIRST_SUBJECT}\n")
        self.git(self.main, "add", "title.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: the title, made on main")

        err = self.assert_refused("base-mismatch")

        self.assertIn(first, err)
        self.assertIn(self.cut, err)

    def test_accept__a_base_sha_off_main_with_no_landed_predecessor_is_refused_saying_it_lands_first(self):
        """SB5 P never landed, main gains CHANGELOG.md, base_sha P's tip: refused base-mismatch, nothing written, the text saying the earlier unit is accepted first — git's own base would land P's changes inside this session's squash."""
        self.given_session_on(self.p, self.p)
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")

        err = self.assert_refused("base-mismatch")

        self.assertIn("earlier unit", err)
        self.assertIn("accepted first", err)

    def test_accept__a_base_sha_missing_malformed_or_naming_no_commit_is_refused_and_never_printed(self):
        """SB6 base_sha absent, 40 zeros, a string holding an escape byte and STAND-IN (main gaining CHANGELOG.md), or the first seven characters of P's tip on SB1's stack: each refused base-mismatch with nothing written, the STAND-IN string and the seven characters in neither stdout nor stderr — a session's text would reach git or the Owner's terminal unchecked."""
        cases = {
            "absent": None,
            "no commit": NO_COMMIT,
            "escape": "\x1b[2J STAND-IN base",
            "seven characters": "stacked",
        }
        for name, value in cases.items():
            with self.subTest(base_sha=name):
                self.tearDown()
                self.setUp()
                if value == "stacked":
                    self.given_landed(self.p)
                    value = self.p[:7]
                    self.given_session_on(self.p, value)
                else:
                    self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
                    self.given_base_sha(value)
                before = self.snapshot()

                code, out, err = self.accept()

                self.assertEqual(code, 2, err)
                self.assertIn("refused: base-mismatch: ", err)
                self.assertEqual(self.snapshot(), before)
                if name in ("escape", "seven characters"):
                    printed = "STAND-IN" if name == "escape" else value
                    self.assertNotIn(printed, out + err)

    def test_accept__an_unmoved_main_never_reads_base_sha(self):
        """SB8 main at the cut and run.json with no base_sha: exit 0, `tree-identical: yes`, no `base: ` line — an unmoved accept, today's, would refuse a session that never had a base_sha."""
        self.given_base_sha(None)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertIn("tree-identical: yes", out)
        self.assertEqual(self.base_lines(out, err), [])

    def test_accept__a_session_whose_own_tree_main_already_has_is_refused_naming_that_commit(self):
        """SB9 main committing the session tip's title.txt and list.txt identically, base_sha the cut: refused base-mismatch naming main's commit, nothing written — an empty squash lands and reads as the session's accept."""
        (self.main / "title.txt").write_text(f"{FIRST_SUBJECT}\n")
        (self.main / "list.txt").write_text(f"{SECOND_SUBJECT}\n")
        self.git(self.main, "add", "title.txt", "list.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: the session's change, made on main")
        made = self.git(self.main, "rev-parse", "main")

        err = self.assert_refused("base-mismatch")

        self.assertIn(made, err)

    def test_accept__a_session_cut_from_main_lands_as_today_with_no_base_line(self):
        """SB10 main gains CHANGELOG.md and base_sha is the cut: exit 0, no `base: ` line, `main moved: 1 commit since <the cut>` — a session cut from main itself would be refused or told of a base it never had."""
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.base_lines(out, err), [])
        self.assertIn(f"main moved: 1 commit since {self.cut}", out)


class LandingRefWriteTests(StackedCase):
    """RF1, RF2, RF13, RF16 · every accept that lands writes refs/robowright/accepted/<tip>, pointing at its squash, and a
    write that fails stops nothing."""

    def test_accept__an_accept_on_an_unmoved_main_writes_the_landing_ref_and_says_so(self):
        """RF1 main at the cut: exit 0, the ref named for the tip is main's new head, one `landing ref: ` line directly after `integrated:`, `tree-identical: yes` still printed — a unit stacked on this one is refused once another unit lands."""
        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assert_landing_recorded(self.p, out)
        self.assertIn("tree-identical: yes", out)

    def test_accept__a_merging_accept_writes_the_landing_ref(self):
        """RF2 main gains CHANGELOG.md after the cut: exit 0, the ref is main's new head, one `landing ref: ` line — a merging accept is the one whose squash carries no tip's tree, so its landing leaves no other proof."""
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assert_landing_recorded(self.p, out)

    def test_accept__a_landing_ref_that_cannot_be_written_is_reported_and_the_records_are_still_written(self):
        """RF13 a ref under the landing ref's own name, so the write cannot succeed: exit 0, main at the squash, run.json.accepted and ACCEPTED.json naming it, one stderr line holding the line that writes the ref — a landed squash would have no record, or nobody would know the ref is missing."""
        self.given_landing_ref(f"{self.p}/x", self.cut)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, self.cut])
        self.assertEqual(self.run_json()["accepted"]["sha"], new)
        self.assertEqual(self.accepted_record()["sha"], new)
        self.assert_landing_not_recorded(self.p, out, err)

    def test_accept__a_symbolic_ref_at_the_landing_refs_name_is_replaced_and_not_followed(self):
        """RF16 the landing ref's name held by a symbolic ref to the branch `other`: exit 0, `other` keeps its id, the ref is no longer symbolic and is main's new head — the write would move a branch the Owner never named."""
        self.git(self.main, "branch", "other")
        self.git(self.main, "symbolic-ref", self.landing_ref(self.p), "refs/heads/other")

        code, _, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "rev-parse", "refs/heads/other"), self.cut)
        self.assertEqual(self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname) [%(symref)]", "refs/robowright/"),
                         f"{self.landing_ref(self.p)} {self.git(self.main, 'rev-parse', 'main')} []")


class LandingRefReadTests(StackedCase):
    """RF4–RF6, RF9, RF10, RF17 · on a moved main the derived base is the newest commit of the tip's history with a usable
    landing ref or a tree match, the ref tried first at each commit; base_sha is still only compared with it."""

    def test_accept__a_session_whose_predecessor_landed_as_a_merge_lands_only_its_own_change(self):
        """RF4 P landed as a merge with P's landing ref, base_sha P's tip: exit 0, the squash changes list.txt alone, main keeps CHANGELOG.md, the `base: ` line names P's tip and the merge commit as a recorded landing, `patch-id: same` — a stack stops at the first unit that lands beside it."""
        landed = self.given_landed_as_a_merge(self.p)
        self.given_landing_ref(self.p, landed)
        self.given_session_on(self.p, self.p)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "diff", "--name-only", "main^", "main"), "list.txt")
        self.assertEqual(self.git(self.main, "show", "main:list.txt"), OWN_SUBJECT)
        self.assertEqual(self.landed_names(), ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])
        lines = self.base_lines(out, err)
        self.assertEqual(len(lines), 1, out)
        self.assertTrue(lines[0].startswith(f"base: {self.p}: "), lines[0])
        self.assertIn(landed, lines[0])
        self.assertIn("landing ref", lines[0])
        self.assertNotIn("has its tree at", lines[0])
        self.assertIn("patch-id: same", out)

    def test_accept__a_tree_match_with_no_landing_ref_prints_the_line_it_always_did(self):
        """RF5 P landed with its tip's tree and no ref: exit 0 and the tree-match `base: ` line, byte for byte — a landing no ref records would be said to be recorded."""
        landed = self.given_landed(self.p)
        self.given_session_on(self.p, self.p)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.base_lines(out, err),
                         [f"base: {self.p}: main has its tree at {landed}, so the tip was merged from it"])

    def test_accept__a_newer_tree_match_wins_over_an_older_landing_ref(self):
        """RF6 P1 landed as a merge with its ref, then P2, cut from P1's tip, landed with its tip's tree and no ref; base_sha P2's tip: exit 0, the `base: ` line is P2's tree match — every ref before any tree match derives P1's tip and refuses the session."""
        self.given_landing_ref(self.p, self.given_landed_as_a_merge(self.p))
        self.commit(self.worktree, "list.txt", SECOND_PREDECESSOR_SUBJECT)
        p2 = self.branch_tip()
        landed = self.given_landed(p2)
        self.given_session_on(p2, p2)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.base_lines(out, err),
                         [f"base: {p2}: main has its tree at {landed}, so the tip was merged from it"])

    def test_accept__a_session_whose_own_landing_is_recorded_is_refused_naming_that_squash(self):
        """RF9 the session's own tip landed as a merge with its ref, run.json.accepted unset, base_sha the cut: refused base-mismatch naming the ref's commit and not the cut, nothing written — the session lands a second, empty squash."""
        landed = self.given_landed_as_a_merge(self.p)
        self.given_landing_ref(self.p, landed)

        err = self.assert_refused("base-mismatch")

        self.assertIn(landed, err)
        self.assertNotIn(self.cut, err)

    def test_accept__a_recorded_base_base_sha_does_not_name_is_refused_naming_both(self):
        """RF10 P landed as a merge with its ref, base_sha the cut: refused base-mismatch naming P's tip and the cut, nothing written — a landing ref would override the session's word on what it was cut from."""
        self.given_landing_ref(self.p, self.given_landed_as_a_merge(self.p))
        self.given_session_on(self.p, self.cut)

        err = self.assert_refused("base-mismatch")

        self.assertIn(self.p, err)
        self.assertIn(self.cut, err)

    def test_accept__a_landing_ref_is_the_proof_named_when_the_tree_matches_too(self):
        """RF17 P landed with its tip's tree and P's landing ref points at that commit: exit 0, the `base: ` line says a landing ref records it — the output would hide that the ref was read."""
        landed = self.given_landed(self.p)
        self.given_landing_ref(self.p, landed)
        self.given_session_on(self.p, self.p)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        lines = self.base_lines(out, err)
        self.assertEqual(len(lines), 1, out)
        self.assertIn(landed, lines[0])
        self.assertIn("landing ref", lines[0])
        self.assertNotIn("has its tree at", lines[0])


class LandingRefIgnoredTests(StackedCase):
    """RF7, RF8 · a ref under refs/robowright/accepted/ that is no usable landing ref changes nothing an accept refuses
    or prints. P landed as a merge, base_sha P's tip."""

    def setUp(self):
        super().setUp()
        self.landed = self.given_landed_as_a_merge(self.p)
        self.given_session_on(self.p, self.p)

    def given_broken_landing_ref(self, name):
        """A loose ref file holding no id, which git lists with a warning that names it."""
        path = self.main / ".git" / self.landing_ref(name)
        path.parent.mkdir(parents=True)
        path.write_text("no id\n")

    def refusal(self):
        """accept's (exit code, stdout, stderr), refused base-mismatch with nothing changed and no landing ref named."""
        before = self.snapshot()
        code, out, err = self.accept()
        self.assertEqual(code, 2, err)
        self.assertIn("refused: base-mismatch: ", err)
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn("refs/robowright", out + err)
        return code, out, err

    def test_accept__a_landing_ref_whose_value_is_no_commit_main_gained_is_ignored(self):
        """RF7 P's landing ref pointing at a commit main lacks, at the cut, at a tree, symbolic to refs/heads/main, or holding no id at all: each refused as with no ref, nothing written — a stray ref would make an accept drop a predecessor that never landed."""
        cases = {
            "a commit main lacks": lambda: self.given_landing_ref(
                self.p, self.git(self.main, "commit-tree", "main^{tree}", "-p", "main", "-m", "notes: never on main")),
            "a commit the tip has": lambda: self.given_landing_ref(self.p, self.cut),
            "a tree": lambda: self.given_landing_ref(self.p, self.tree("main")),
            "symbolic": lambda: self.git(self.main, "symbolic-ref", self.landing_ref(self.p), "refs/heads/main"),
            "no id": lambda: self.given_broken_landing_ref(self.p),
        }
        for name, given in cases.items():
            with self.subTest(value=name):
                self.tearDown()
                self.setUp()
                without = self.refusal()
                given()

                self.assertEqual(self.refusal(), without)

    def test_accept__a_landing_ref_not_named_for_a_commit_of_the_tip_is_ignored(self):
        """RF8 refs pointing at the merge commit, named by seven characters of P's tip, P's tip and an `x`, and a full id that is no commit of the branch: refused as with no ref, nothing written — a ref is taken for a commit it does not name."""
        without = self.refusal()
        for name in (self.p[:7], f"{self.p}x", "1" * 40):
            self.given_landing_ref(name, self.landed)

        self.assertEqual(self.refusal(), without)


class MovedMainPreflightTests(AcceptCase):
    """MV14 · a moved main keeps every other preflight refusal."""

    def test_accept__a_moved_main_with_uncommitted_files_is_still_refused_main_dirty(self):
        """MV14 main moved by CHANGELOG.md and an uncommitted README.md edit in the main clone is refused main-dirty — the fast-forward would run over the Owner's uncommitted work."""
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
        (self.main / "README.md").write_text("an edit the Owner has not committed\n")
        self.assert_refused("main-dirty")


class UnrelatedMainTests(AcceptCase):
    """MV13 · a merge that fails for a reason other than a conflict integrates nothing."""

    def given_main_with_no_common_commit(self):
        """main reset to a root commit holding README.md and CHANGELOG.md: no commit in common with the session's tip."""
        self.git(self.main, "checkout", "-q", "--orphan", "sample-unrelated")
        self.commit(self.main, "CHANGELOG.md", "changelog: a history the session never shared")
        self.git(self.main, "branch", "-f", "main", "sample-unrelated")
        self.git(self.main, "checkout", "-q", "main")
        self.git(self.main, "branch", "-D", "sample-unrelated")

    def test_accept__a_main_sharing_no_commit_with_the_tip_ends_nonzero_with_nothing_integrated(self):
        """MV13 a main with no commit in common with the tip ends nonzero with no refusal line, main, run.json and the unit folder unchanged, and accepted unset (assumed Q1, Q2) — a squash of unrelated trees would land, or the failure would read as a conflict to rebase away."""
        self.given_main_with_no_common_commit()
        before = self.snapshot()
        code, _, err = self.accept()
        self.assertNotEqual(code, 0, err)
        self.assertNotIn("refused:", err)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.run_json().get("accepted"))


class TipTests(AcceptCase):
    """L40–L42 · --tip names the commit the line was composed for, and the accept integrates that commit or nothing."""

    def test_accept__no_tip_is_refused_before_anything_is_read(self):
        """L40 no --tip, with no --message and no run.json either, is refused tip-missing, and nothing changes — an
        accept without it integrates whatever the branch holds when the Owner runs the line."""
        (self.dir / "run.json").unlink()
        self.assert_refused("tip-missing", message=None, tip=None)

    def test_accept__a_tip_that_is_not_a_full_commit_id_is_refused(self):
        """L41 --tip a short id, a branch name, or 40 characters with a non-hex one is refused tip-invalid — a name
        resolves to whatever it points at when the line runs."""
        for tip in ("abc1234", BRANCH, "g" * 40):
            with self.subTest(tip=tip):
                self.assert_refused("tip-invalid", tip=tip)

    def test_accept__a_branch_past_the_tip_is_refused_naming_both_ids(self):
        """L42 a commit added on the session branch after the line was composed is refused tip-moved, naming the tip
        the line gives and the branch's, and main does not move — the commit added would be integrated unreviewed."""
        composed = self.branch_tip()
        self.commit(self.worktree, "late.txt", "notes: a commit after the line was composed")
        err = self.assert_refused("tip-moved", tip=composed)
        self.assertIn(composed, err)
        self.assertIn(self.branch_tip(), err)


class MessageFileTests(AcceptCase):
    """L9–L11, L15, L20 · the message is the `--message` file, and nothing else."""

    def test_accept__a_message_file_is_integrated_with_its_comment_lines_stripped(self):
        """L9 main's new commit carries the file's message minus `#` lines — a comment meant for the Owner reaches history."""
        code, _, err = self.accept(message=PREPARED)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main").strip(),
                         "notes: a prepared title message\n\nwritten to a file before the accept")

    def test_accept__refused_when_the_message_file_holds_only_comments(self):
        """L10 a file of `#` lines only is refused message-empty, nothing written — an empty commit message would be integrated."""
        self.assert_refused("message-empty", message="# nothing to say\n")

    def test_accept__refused_by_name_when_the_message_file_is_missing_or_unreadable(self):
        """L11 a missing or mode-000 message file is refused message-unreadable naming the path, before anything is written — a half-run accept with no message (assumed Q1)."""
        missing = self.unit_folder / "no-such-message.txt"
        unreadable = self.unit_folder / "unreadable.txt"
        unreadable.write_text(PREPARED)
        unreadable.chmod(0)
        for path in (missing, unreadable):
            with self.subTest(path=path.name):
                err = self.assert_refused("message-unreadable", "--message", str(path), message=None)
                self.assertIn(str(path), err)

    def test_accept__refused_when_the_message_file_is_a_link_and_never_prints_its_target(self):
        """L11.1 a message file that is a symlink to a file outside the session's folders is refused message-unreadable,
        nothing on main, and the target's text is printed nowhere — it became main's commit message."""
        target = self.root / "outside" / "kept.txt"
        target.parent.mkdir()
        target.write_text("STAND-IN-TEXT-OUTSIDE (not a message)\n")
        link = self.unit_folder / "commit-message.txt"
        link.symlink_to(target)
        before = self.snapshot()
        code, out, err = self.accept("--message", str(link), message=None)
        self.assertEqual(code, 2, err)
        self.assertIn("refused: message-unreadable: ", err)
        self.assertIn(link.name, err)
        self.assertNotIn("STAND-IN-TEXT-OUTSIDE", out + err)
        self.assertEqual(self.snapshot(), before)

    def test_accept__refused_at_once_when_the_message_file_is_a_fifo(self):
        """L11.2 a FIFO at the message path is refused message-unreadable within seconds — `cat` waited on it for a
        writer that never comes."""
        fifo = self.unit_folder / "commit-message.txt"
        os.mkfifo(fifo)
        before = self.snapshot()
        done = subprocess.run(["bash", str(ACCEPT), "--tip", self.branch_tip(), "--message", str(fifo), str(self.dir)], capture_output=True,
                              text=True, env=self.accept_env(), cwd=self.tmp.name, timeout=5)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("refused: message-unreadable: ", done.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_accept__refused_when_the_message_file_has_gits_default_squash_subject(self):
        """L15 a file whose first line is `Squashed commit of the following:` is refused message-git-default — main gains a subject that says nothing (assumed Q2)."""
        self.assert_refused("message-git-default", message=GIT_DEFAULT)

    def test_accept__refused_without_a_message_file_and_never_asks_git_for_an_editor(self):
        """L20, M9 no --message is refused message-missing naming the hook's message path, nothing written, and no `git var` runs — the editor git's config names would run as the Owner, and a hint naming any file teaches a line accept.sh refuses."""
        err = self.assert_refused("message-missing", message=None)
        self.assertIn(f"--message {self.dir}/prs/<unit>/commit-message.txt ", err)
        done = subprocess.run(["bash", str(ACCEPT), "--tip", self.branch_tip(), f"{self.dir}/"], capture_output=True, text=True,
                              env=self.accept_env(), cwd=self.tmp.name)
        self.assertIn(f"--message {self.dir}/prs/<unit>/commit-message.txt ", done.stderr)
        self.assertNotIn("var", [subcommand(c) for c in git_calls(self.log)])


class MessagePlaceTests(AcceptCase):
    """M1–M8 · the squash message is read only from a unit folder directly under the session's prs/."""

    def assert_outside(self, path):
        """`path` holding outside text is refused message-outside naming the unit folders, nothing changed, its text
        printed nowhere."""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(OUTSIDE_TEXT)
        before = self.snapshot()
        code, out, err = self.accept("--message", str(path), message=None)
        self.assertEqual(code, 2, err)
        self.assertIn("refused: message-outside: ", err)
        self.assertIn(f"{self.dir}/prs/<unit>", err)
        self.assertNotIn(OUTSIDE_TEXT.strip(), out + err)
        self.assertEqual(self.snapshot(), before)

    def test_accept__a_message_outside_a_unit_folder_of_the_session_is_refused_and_never_printed(self):
        """M1–M6 a message beside prs/, outside the session, directly in prs/, a folder too deep, a `..` that lands in the
        unit folder or stands for it, and a sibling session whose name starts with this one's are each refused
        message-outside — any file the Owner can read became main's commit message and was printed (U58 B1)."""
        cases = {
            "beside prs": lambda: self.dir / "commit-message.txt",
            "outside the session": lambda: self.root / "outside" / "message.txt",
            "directly in prs": lambda: self.dir / "prs" / "commit-message.txt",
            "one folder too deep": lambda: self.unit_folder / "notes" / "commit-message.txt",
            "a dot-dot landing inside": lambda: f"{self.unit_folder}/../U1/commit-message.txt",
            "a dot-dot as the unit folder": lambda: f"{self.dir}/prs/../commit-message.txt",
            "a folder sharing the leading characters":
                lambda: self.root / "sessions" / f"{self.dir.name}-other" / "prs" / "U1" / "commit-message.txt",
        }
        for name, place in cases.items():
            with self.subTest(place=name):
                self.tearDown()
                self.setUp()
                self.assert_outside(place())

    def test_accept__a_message_in_another_units_folder_is_integrated(self):
        """M7 a message in prs/U2/ integrates: run.json is read only after the message, so the folder is not pinned to
        the session's unit — a later tightening must show up as this test changing."""
        other = self.dir / "prs" / "U2" / "commit-message.txt"
        other.parent.mkdir()
        other.write_text(PREPARED)
        code, _, err = self.accept("--message", str(other), message=None)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%s", "main"), "notes: a prepared title message")


class ConfigHookTests(AcceptCase):
    """L30 · the fast-forward runs no config hook (git 2.54's `hook.<name>.*`), which core.hooksPath=/dev/null leaves
    running, a name holding `=` included (U52b C4)."""

    def given_config_hooks(self, repo, event):
        markers = self.root / "markers"
        markers.mkdir(exist_ok=True)
        for name in ("probe", "a=b"):
            program = self.root / f"hook-{name}"
            program.write_text(f"#!/bin/sh\ntouch '{markers / name}'\n")
            program.chmod(0o755)
            self.git(repo, "config", f"hook.{name}.event", event)
            self.git(repo, "config", f"hook.{name}.command", str(program))
        return markers

    def test_accept__the_fast_forward_runs_no_post_merge_config_hook(self):
        """L30 post-merge config hooks `probe` and `a=b` in the main clone: the accept integrates and no marker exists."""
        markers = self.given_config_hooks(self.main, "post-merge")

        code, _, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in markers.iterdir()), [])


class WorktreeTests(AcceptCase):
    """L17–L19 · the worktree is one the configured repository lists, and the main clone is that repository."""

    def test_accept__refused_when_no_configured_repository_lists_the_worktree(self):
        """L17 a worktree of a repository no robowright.json names is refused worktree-unlisted, nothing changed, and no git runs inside it — its config and hooks would run as the Owner."""
        self.given_configured(self.root / "some-other-clone")
        err = self.assert_refused("worktree-unlisted")
        self.assertIn(str(self.worktree), err)
        self.assertEqual([c for c in git_calls(self.log) if runs_in(c, self.worktree)], [])

    def test_accept__refused_when_the_worktree_s_git_file_names_another_repository(self):
        """L18 a listed worktree whose .git points into another clone is refused worktree-foreign-gitdir, and that clone's main does not move — accept.sh took the main clone from the worktree's own metadata."""
        decoy = self.root / "decoy"
        decoy.mkdir()
        self.git(decoy, "init", "-q", "-b", "main")
        self.git(decoy, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "decoy")
        self.git(decoy, "worktree", "add", "-q", "-b", BRANCH, str(self.root / "decoy-wt"), "main")
        decoy_main = self.git(decoy, "rev-parse", "main")
        (self.worktree / ".git").write_text((self.root / "decoy-wt" / ".git").read_text())

        self.assert_refused("worktree-foreign-gitdir")

        self.assertEqual(self.git(decoy, "rev-parse", "main"), decoy_main)

    def test_accept__every_git_call_carries_the_overrides(self):
        """L19 every git accept.sh runs, in the worktree and in the main clone, starts with the fsmonitor, hooksPath, pager and showSignature overrides — the merge would run the clone's post-merge hook as the Owner."""
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        calls = git_calls(self.log)
        self.assertIn("merge", [subcommand(c) for c in calls])
        for call in calls:
            self.assertEqual(call[:len(HARDENING)], HARDENING, call)


class AllowlistTests(AcceptCase):
    """L24–L25 · accept.sh integrates only into a repository launch.json's `repos` lists."""

    def test_accept__a_repository_a_new_robowright_json_plants_is_refused_and_does_not_move(self):
        """L24 the N-1 reproduction: a session's repository and worktree, named by a new project folder's robowright.json and not by launch.json's `repos`, is refused worktree-unlisted naming `repos`, its main does not move, and no git runs in it — accept.sh integrated into the planted repository with its own config in force."""
        planted = self.root / "planted"
        planted.mkdir()
        self.git(planted, "init", "-q", "-b", "main")
        self.git(planted, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "planted")
        planted_wt = self.root / "planted-wt"
        self.git(planted, "worktree", "add", "-q", "-b", BRANCH, str(planted_wt), "main")
        self.git(planted_wt, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "ahead")
        planted_main = self.git(planted, "rev-parse", "main")
        folder = self.projects / "newfolder"
        folder.mkdir(parents=True)
        (folder / "robowright.json").write_text(json.dumps({"repos": [{"name": "planted", "path": str(planted)}]}) + "\n")
        self.given_session(phase="done", worktree=planted_wt)

        err = self.assert_refused("worktree-unlisted")

        self.assertIn("`repos`", err)
        self.assertEqual(self.git(planted, "rev-parse", "main"), planted_main)
        self.assertEqual([c for c in git_calls(self.log) if runs_in(c, planted) or runs_in(c, planted_wt)], [])

    def test_accept__no_repos_key_is_refused_naming_the_key_the_file_and_the_line_to_add(self):
        """L25 with launch.json holding no `repos`, accept.sh is refused repos-unconfigured, nothing changed, and stderr names the file and prints the `"repos": [...]` line holding the configured repository — the first accept after this change would fail with no word on how to fix it."""
        self.given_launch_json({"schema": 1})

        err = self.assert_refused("repos-unconfigured")

        self.assertIn(str(self.home / ".claude/robowright/launch.json"), err)
        self.assertIn(f'"repos": [{json.dumps(str(self.main))}]', err)


class SubmoduleTests(AcceptCase):
    def test_accept__the_main_clone_status_does_not_descend_into_submodules(self):
        """L23 the main-dirty check runs `status --porcelain --ignore-submodules=all` in the main clone — status would run git in each submodule under that submodule's own config (review 2 F11)."""
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        statuses = [c for c in git_calls(self.log) if subcommand(c) == "status"]
        self.assertEqual([("--ignore-submodules=all" in c) for c in statuses], [True])


class DisplayTests(AcceptCase):
    """L21 · session-written text accept.sh prints carries no control bytes."""

    def test_accept__control_bytes_in_the_message_and_the_phase_are_not_printed(self):
        """L21 an escape sequence, C0 or C1, in the message file and in run.json.phase reaches neither stdout nor stderr — it could hide or rewrite what the Owner reads before the accept."""
        code, out, _ = self.accept(message="notes: a title\x1b[2J\n\nbody\x07 and \u009b2J é\n")
        self.assertEqual(code, 0)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)
        self.assertNotIn("\u009b", out)
        self.assertIn("notes: a title[2J", out)
        self.assertIn("body and 2J é", out)

        run = self.run_json()
        run["phase"] = "end\x1b]0;x\x07-of-stack"
        (self.dir / "run.json").write_text(json.dumps(run))
        code, _, err = self.accept()
        self.assertEqual(code, 2, err)
        self.assertIn("refused: phase-not-done: ", err)
        self.assertNotIn("\x1b", err)
        self.assertNotIn("\x07", err)


class SignTests(AcceptCase):
    """L22 · `-S` signs the squash with the main clone's own signing configuration; without it nothing is signed."""

    def given_ssh_signing(self):
        key = self.root / "signing-key"
        made = subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "sample", "-f", str(key)], capture_output=True, text=True)
        if made.returncode != 0:
            self.skipTest(f"ssh-keygen could not make a key: {made.stderr}")
        self.git(self.main, "config", "gpg.format", "ssh")
        self.git(self.main, "config", "user.signingkey", str(key))

    def commit_tree_calls(self):
        return [c for c in git_calls(self.log) if subcommand(c) == "commit-tree"]

    def test_accept__dash_s_reaches_commit_tree_and_the_squash_is_signed(self):
        """L22.1 `accept.sh -S` runs `commit-tree -S` and main's new commit carries a signature — a session's squash could not be signed like a direct build's."""
        self.given_ssh_signing()
        code, _, err = self.accept("-S")
        self.assertEqual(code, 0, err)
        self.assertEqual([("-S" in c) for c in self.commit_tree_calls()], [True])
        self.assertIn("gpgsig", self.git(self.main, "cat-file", "commit", "main"))

    def test_accept__sign_is_the_long_spelling_of_dash_s(self):
        """L22.2 `--sign` is `-S` — the spelling in a pasted accept line would be refused as unknown."""
        self.given_ssh_signing()
        code, _, err = self.accept("--sign")
        self.assertEqual(code, 0, err)
        self.assertEqual([("-S" in c) for c in self.commit_tree_calls()], [True])

    def test_accept__without_dash_s_the_squash_is_not_signed(self):
        """L22.3 with signing configured but no -S, commit-tree gets no -S and the commit has no signature — behaviour without the flag changed. Guard: a default of `-S` breaks every unsigned accept, so no edit reddens this test alone; it guards an unsigned accept that starts signing."""
        self.given_ssh_signing()
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assertEqual([("-S" in c) for c in self.commit_tree_calls()], [False])
        self.assertNotIn("gpgsig", self.git(self.main, "cat-file", "commit", "main"))



SLUG = "sample-001-notes"
CONFLICTING = "list.txt"
# Text, not Python: an accept that imported it would fail with a SyntaxError, and nothing in it runs either way.
NOT_PYTHON = "a build's file named like a standard library module; not Python\n"
NOTES = "".join(f"line {n}\n" for n in range(1, 9))
DIRECT_REFUSALS = ("message-missing", "message-unreadable", "message-empty", "message-git-default", "description-missing",
                   "already-accepted", "branch-missing", "base-not-ancestor", "base-not-on-main", "main-dirty", "worktree-dirty",
                   "slug-invalid", "base-invalid", "tip-missing", "tip-invalid", "tip-moved")


class DirectCase(AcceptCase):
    """A direct build: no session folder, its records in the project folder's prs/<slug>/, the change description beside
    them, and its branch in the trusted main clone, two commits ahead of the base."""

    def setUp(self):
        super().setUp()
        self.folder = self.projects / "sample"
        self.records = self.folder / "prs" / SLUG
        self.records.mkdir(parents=True)
        (self.folder / "prs" / f"{SLUG}.md").write_text("# Change description\n")
        self.base = self.git(self.main, "rev-parse", "main")
        self.tip = self.git(self.main, "rev-parse", BRANCH)

    def message_path(self):
        """Where the hook puts a direct build's squash message: prs/<slug>/ in the project folder."""
        return self.records / "commit-message.txt"

    def direct(self, *options, message=EDITED, base=None, slug=SLUG, cwd=None, script=ACCEPT, tip=TIP_NOW):
        """`script` --direct with `options`, --base (the fixture's base unless given), --tip (the branch's tip now
        unless given; none when None), --message naming a file holding `message` unless it is None, the project folder
        and `slug`, run from `cwd` (the scratch root unless given)."""
        args = ["--direct", "--base", base or self.base, *options]
        if tip is not None:
            args = ["--tip", self.branch_tip() if tip is TIP_NOW else tip, *args]
        if message is not None:
            args = ["--message", str(self.message_file(message)), *args]
        done = subprocess.run(["bash", str(script), *args, str(self.folder), slug], capture_output=True, text=True,
                              env=self.accept_env(), cwd=cwd or self.tmp.name)
        return done.returncode, done.stdout, done.stderr

    def direct_snapshot(self):
        """Everything a refusal must leave alone: main's HEAD, status and refs, the worktree's status, the project's files
        but the message, which the call itself writes."""
        files = {str(p.relative_to(self.folder)): p.read_bytes() for p in sorted(self.folder.rglob("*"))
                 if p.is_file() and p != self.message_path()}
        return (self.git(self.main, "rev-parse", "HEAD"), self.git(self.main, "status", "--porcelain"),
                self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname)"),
                self.git(self.worktree, "status", "--porcelain"), files)

    def assert_direct_refused(self, name, *options, **kwargs):
        before = self.direct_snapshot()
        code, _, err = self.direct(*options, **kwargs)
        self.assertEqual(code, 2, err)
        self.assertIn(f"refused: {name}: ", err)
        self.assertEqual(self.direct_snapshot(), before)
        return err

    def record(self):
        return json.loads((self.records / "ACCEPTED.json").read_text())

    def given_main_moved(self, name="CHANGELOG.md"):
        self.commit(self.main, name, "changelog: a commit the build never saw")
        return self.git(self.main, "rev-parse", "main")


class DirectHappyPathTests(DirectCase):
    """X1–X3 · main still at the base: one commit carrying the tip's tree, the record, the teardown line."""

    def setUp(self):
        super().setUp()
        self.code, self.out, self.err = self.direct()

    def test_direct__main_at_base_gains_one_commit_with_the_tips_tree_and_the_files_message(self):
        """X1 main moves by one commit on the base, with the tip's tree and the message file's text — the build's reviewed tree would not be what is integrated."""
        self.assertEqual(self.code, 0, self.err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, self.base])
        self.assertEqual(self.git(self.main, "rev-parse", f"{new}^{{tree}}"), self.git(self.main, "rev-parse", f"{self.tip}^{{tree}}"))
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main").strip(), EDITED.strip())

    def test_direct__writes_the_accept_record_with_sha_at_base_tip_onto_moved_and_gated(self):
        """X2 prs/<slug>/ACCEPTED.json holds sha (the new main), at, base, tip, onto (main before the accept, here the base), moved false, gated null and branch `main`, and nothing else (U2 rule 6) — the dashboard has no record to verify, the Owner's record cannot say the merge was gated, or the roster cannot say which branch the build landed on."""
        self.assertEqual(self.code, 0, self.err)
        record = self.record()
        self.assertEqual(sorted(record), ["at", "base", "branch", "gated", "moved", "onto", "sha", "tip"])
        self.assertEqual((record["sha"], record["base"], record["tip"], record["onto"], record["moved"], record["gated"], record.get("branch")),
                         (self.git(self.main, "rev-parse", "main"), self.base, self.tip, self.base, False, None, "main"))
        self.assertIsNotNone(datetime.fromisoformat(record["at"]).tzinfo)

    def test_direct__prints_the_teardown_and_never_runs_it(self):
        """X3 the worktree-remove and branch-delete line is printed and both still exist — teardown is the Owner's."""
        self.assertEqual(self.code, 0, self.err)
        self.assertIn(f"worktree remove {self.worktree}", self.out)
        self.assertIn(f"branch -D {BRANCH}", self.out)
        self.assertTrue(self.worktree.is_dir())
        self.assertEqual(self.git(self.main, "rev-parse", BRANCH), self.tip)


class DirectRecordUnwritableTests(DirectCase):
    """052a-X1 · the record write fails after main fast-forwarded: prs/<slug>/ is read-only, which session_write.py
    check passes (the record is missing) and replace refuses."""

    def setUp(self):
        super().setUp()
        self.message_file(EDITED)
        self.records.chmod(0o555)

    def recovery_line(self, err):
        """The line after `Write it with: ` in `err`, as the two argv lists its `|` separates."""
        match = re.search(r"Write it with: (.*)$", err, re.M)
        self.assertIsNotNone(match, err)
        words = shlex.split(match.group(1))
        cut = words.index("|")
        return words[:cut], words[cut + 1:]

    def test_direct__an_unwritable_record_after_the_fast_forward_prints_the_line_that_writes_it(self):
        """052a-X1 nonzero exit with main at the squash, and the message carries the line that writes ACCEPTED.json — main moved and nothing says how to record it, so the dashboard never reads the build landed."""
        code, _, err = self.direct("--message", str(self.message_path()), message=None)

        self.assertNotEqual(code, 0, err)
        squash = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", squash).split(), [squash, self.base])
        printer, writer = self.recovery_line(err)
        self.records.chmod(0o755)
        printed = subprocess.run(printer, capture_output=True, check=True).stdout
        subprocess.run(writer, input=printed, capture_output=True, check=True)
        self.assertEqual((self.record()["sha"], self.record()["base"], self.record()["tip"]), (squash, self.base, self.tip))


class DirectMovedMainTests(DirectCase):
    """X4–X5 · main moved past the base: the range applied as one commit, or refused on a conflict."""

    def test_direct__a_moved_main_gets_the_range_applied_and_says_so(self):
        """X4 main gains one commit on the moved main holding main's new file and the branch's two, and the output says main moved 1 commit and the patch-id matches (assumed Q2) — the Owner's hand-run cherry-pick, the accepted baseline, would be refused or silent."""
        moved = self.given_main_moved()
        code, out, err = self.direct()
        self.assertEqual(code, 0, err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, moved])
        self.assertEqual(sorted(self.git(self.main, "ls-tree", "--name-only", new).split()),
                         ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])
        self.assertIn("main moved: 1 commit", out)
        self.assertIn("patch-id: same", out)

    def test_direct__says_the_patch_id_differs_when_main_already_holds_part_of_the_change(self):
        """X11 main making the branch's first edit identically after the base integrates cleanly and prints `patch-id: DIFFERENT` — the Owner reads `same` for a commit that is not the reviewed change."""
        self.commit(self.main, "title.txt", FIRST_SUBJECT)
        code, out, err = self.direct()
        self.assertEqual(code, 0, err)
        self.assertIn("patch-id: DIFFERENT", out)

    def test_direct__a_conflicting_range_is_refused_with_main_and_the_worktree_untouched(self):
        """X5 main changing the line the branch changes is refused range-conflicts, nothing written anywhere — a half-applied pick would leave the Owner's main checkout mid-conflict."""
        self.given_main_moved(name=CONFLICTING)
        self.assert_direct_refused("range-conflicts")
        self.assertFalse((self.records / "ACCEPTED.json").exists())


class DirectStackedTests(DirectCase):
    """SB11–SB14 · a direct build cut from its predecessor's tip, --base that tip: accepted after the predecessor landed
    when --base's tree is the tree of a commit main gained, and merged from --base. The predecessor is the fixture
    branch's two commits, landed as a commit-tree of its tip's tree (`given_landed`); the build's own commit rewrites
    list.txt, which the predecessor added."""

    def given_build_on_the_predecessor(self):
        """The build's own commit on the branch's tip, the predecessor's; returns the build's tip."""
        self.commit(self.worktree, "list.txt", OWN_SUBJECT)
        return self.branch_tip()

    def test_direct__a_build_on_a_landed_predecessor_lands_its_tree_from_its_base(self):
        """SB11 P landed as main's head, the build cut from P's tip, --base P's tip: exit 0, the squash carries the tip's tree, a `base: ` line naming --base and the landed commit, `main moved: 1 commit since <the cut>`, `patch-id: same`, and ACCEPTED.json with the unstacked build's keys and base --base — today's base-not-on-main leaves a stacked build a hand restack."""
        landed = self.given_landed(self.tip)
        tip = self.given_build_on_the_predecessor()

        code, out, err = self.direct(base=self.tip)

        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "rev-parse", "main^{tree}"), self.git(self.main, "rev-parse", f"{tip}^{{tree}}"))
        lines = self.base_lines(out, err)
        self.assertEqual(len(lines), 1, out)
        self.assertIn(self.tip, lines[0])
        self.assertIn(landed, lines[0])
        self.assertIn(f"main moved: 1 commit since {self.base}", out)
        self.assertIn("patch-id: same", out)
        record = self.record()
        self.assertEqual(sorted(record), ["at", "base", "branch", "gated", "moved", "onto", "sha", "tip"])
        self.assertEqual(record["base"], self.tip)

    def test_direct__a_build_on_a_landed_predecessor_keeps_a_later_main_commit(self):
        """SB12 SB11, and main then gains CHANGELOG.md: exit 0, main's names plus the build's own list.txt text, `patch-id: same` — the merge would drop main's newer commit."""
        self.given_landed(self.tip)
        self.given_build_on_the_predecessor()
        self.given_main_moved()

        code, out, err = self.direct(base=self.tip)

        self.assertEqual(code, 0, err)
        self.assertEqual(self.landed_names(), ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])
        self.assertEqual(self.git(self.main, "show", "main:list.txt"), OWN_SUBJECT)
        self.assertIn("patch-id: same", out)

    def test_direct__a_base_off_main_whose_tree_main_never_had_is_still_refused(self):
        """SB13 --base P's tip, P never landed, main gains CHANGELOG.md: refused base-not-on-main with nothing written — the range would leave out P's commits, or land them inside this build's squash."""
        self.given_build_on_the_predecessor()
        self.given_main_moved()

        self.assert_direct_refused("base-not-on-main", base=self.tip)

    def test_direct__a_base_after_the_landed_predecessor_is_still_refused(self):
        """SB14 P landed, the build's two own commits on P's tip, --base the build's own first commit: refused base-not-on-main with nothing written — an older tree match accepts --base and the range leaves the build's first commit out."""
        self.given_landed(self.tip)
        first = self.given_build_on_the_predecessor()
        self.commit(self.worktree, "sizes.txt", "notes: a size for each note")

        self.assert_direct_refused("base-not-on-main", base=first)


class DirectLandingRefTests(DirectCase):
    """RF3, RF5, RF11, RF12, RF14, RF15 · the direct form writes the landing ref as the session form does, and accepts a
    --base off the target that has a usable one."""

    def given_build_on_the_predecessor(self):
        """The build's own commit on the branch's tip, the predecessor's; returns the build's tip."""
        self.commit(self.worktree, "list.txt", OWN_SUBJECT)
        return self.branch_tip()

    def test_direct__writes_the_landing_ref_whether_main_moved_or_not(self):
        """RF3 main at --base, then a main that gained CHANGELOG.md: each exit 0, the ref named for the build's tip is main's new head, one `landing ref: ` line — a unit stacked on a direct build is refused once another unit lands."""
        for moved in (False, True):
            with self.subTest(moved=moved):
                self.tearDown()
                self.setUp()
                if moved:
                    self.given_main_moved()

                code, out, err = self.direct()

                self.assertEqual(code, 0, err)
                self.assert_landing_recorded(self.tip, out)

    def test_direct__a_tree_match_with_no_landing_ref_prints_the_line_it_always_did(self):
        """RF5 the predecessor landed with its tip's tree and no ref, --base its tip: exit 0 and the tree-match `base: ` line, byte for byte — a landing no ref records would be said to be recorded."""
        landed = self.given_landed(self.tip)
        self.given_build_on_the_predecessor()

        code, out, err = self.direct(base=self.tip)

        self.assertEqual(code, 0, err)
        self.assertEqual(self.base_lines(out, err),
                         [f"base: {self.tip}: main has its tree at {landed}, so the range was merged from it"])

    def test_direct__a_build_whose_predecessor_landed_as_a_merge_lands_only_its_own_change(self):
        """RF11 the predecessor landed as a merge with its ref, --base its tip: exit 0, the squash changes list.txt alone, a `base: ` line naming --base and the merge commit as a recorded landing, ACCEPTED.json with the unstacked build's keys — a stacked build is refused once another unit lands."""
        landed = self.given_landed_as_a_merge(self.tip)
        self.given_landing_ref(self.tip, landed)
        self.given_build_on_the_predecessor()

        code, out, err = self.direct(base=self.tip)

        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "diff", "--name-only", "main^", "main"), "list.txt")
        self.assertEqual(self.git(self.main, "show", "main:list.txt"), OWN_SUBJECT)
        lines = self.base_lines(out, err)
        self.assertEqual(len(lines), 1, out)
        self.assertTrue(lines[0].startswith(f"base: {self.tip}: "), lines[0])
        self.assertIn(landed, lines[0])
        self.assertIn("landing ref", lines[0])
        self.assertNotIn("has its tree at", lines[0])
        self.assertEqual(sorted(self.record()), ["at", "base", "branch", "gated", "moved", "onto", "sha", "tip"])

    def test_direct__a_base_after_the_recorded_predecessor_is_still_refused(self):
        """RF12 the predecessor landed as a merge with its ref, --base the build's own first of two commits: refused base-not-on-main with nothing written — an older commit's ref accepts --base and the range leaves the build's first commit out."""
        self.given_landing_ref(self.tip, self.given_landed_as_a_merge(self.tip))
        first = self.given_build_on_the_predecessor()
        self.commit(self.worktree, "sizes.txt", "notes: a size for each note")

        self.assert_direct_refused("base-not-on-main", base=first)

    def test_direct__a_landing_ref_that_cannot_be_written_is_reported_and_the_record_is_still_written(self):
        """RF14 a ref under the landing ref's own name, so the write cannot succeed: exit 0, main at the squash, ACCEPTED.json naming it, one stderr line holding the line that writes the ref — a landed build would read as not accepted."""
        self.given_landing_ref(f"{self.tip}/x", self.base)

        code, out, err = self.direct()

        self.assertEqual(code, 0, err)
        new = self.git(self.main, "rev-parse", "main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, self.base])
        self.assertEqual(self.record()["sha"], new)
        self.assert_landing_not_recorded(self.tip, out, err)

    def test_direct__a_build_accepted_again_moves_its_landing_ref_to_the_new_squash(self):
        """RF15 accepted, main put back to --base, ACCEPTED.json removed, accepted again with another message: exit 0 and the ref is the second squash — the ref keeps naming a squash main no longer has, and the next stacked unit is refused."""
        code, _, err = self.direct()
        self.assertEqual(code, 0, err)
        first = self.git(self.main, "rev-parse", "main")
        self.git(self.main, "reset", "-q", "--hard", self.base)
        (self.records / "ACCEPTED.json").unlink()

        code, out, err = self.direct(message="notes: a note has a title, accepted again\n")

        self.assertEqual(code, 0, err)
        self.assertNotEqual(self.git(self.main, "rev-parse", "main"), first)
        self.assert_landing_recorded(self.tip, out)


class DirectRefusalTests(DirectCase):
    """X8–X10 · each preflight refuses by name, exit 2, before anything is written."""

    def test_direct__refused_by_name_before_anything_is_written(self):
        """X8 each of the brief's preflight cases is refused by its name with main, the worktree and the project's files unchanged — a half-run accept, or one over the Owner's or the build's uncommitted work."""
        cases = {
            "message-missing": lambda: {"message": None},
            "message-unreadable": lambda: {"message": None, "options": ("--message", str(self.records / "no-such.txt"))},
            "message-empty": lambda: {"message": "# nothing to say\n"},
            "message-git-default": lambda: {"message": GIT_DEFAULT},
            "description-missing": lambda: (self.folder / "prs" / f"{SLUG}.md").unlink() or {},
            "already-accepted": lambda: [(self.records / "ACCEPTED.json").write_text("{}\n"), {}][1],
            "branch-missing": lambda: self.given_message_for(**self.given_described("sample-002-other")),
            "base-not-ancestor": lambda: {"base": self.given_main_moved()},
            "base-not-on-main": lambda: {"base": self.git(self.main, "rev-parse", f"{BRANCH}~1")},
            "main-dirty": lambda: [(self.main / "README.md").write_text("an edit the Owner has not committed\n"), {}][1],
            "worktree-dirty": lambda: [(self.worktree / "title.txt").write_text("an edit the build never committed\n"), {}][1],
            "slug-invalid": lambda: self.given_message_for(f"{SLUG}.lock"),
            "base-invalid": lambda: {"base": "HEAD~1"},
            "tip-missing": lambda: {"tip": None},
            "tip-invalid": lambda: {"tip": BRANCH},
            "tip-moved": lambda: {"tip": self.given_tip_moved()},
        }
        self.assertEqual(tuple(cases), DIRECT_REFUSALS)
        for name, given in cases.items():
            with self.subTest(refusal=name):
                self.tearDown()
                self.setUp()
                kwargs = given()
                options = kwargs.pop("options", ())
                self.assert_direct_refused(name, *options, **kwargs)

    def test_direct__a_branch_past_the_tip_is_refused_naming_both_ids(self):
        """X30 --direct, a commit added on the branch after the line was composed: tip-moved naming both ids, and nothing
        written — --direct keeps no phase guard, so --tip is what pins the reviewed commit."""
        composed = self.given_tip_moved()
        err = self.assert_direct_refused("tip-moved", tip=composed)
        self.assertIn(composed, err)
        self.assertIn(self.branch_tip(), err)

    def given_tip_moved(self):
        """A commit added on the branch after the line was composed; returns the tip the line names."""
        composed = self.branch_tip()
        self.commit(self.worktree, "late.txt", "notes: a commit after the line was composed")
        return composed

    def given_message_for(self, slug):
        """The message at prs/<slug>/ for a build other than the fixture's, so the refusal after the message is reached."""
        path = self.folder / "prs" / slug / "commit-message.txt"
        path.parent.mkdir(exist_ok=True)
        path.write_text(EDITED)
        return {"slug": slug, "message": None, "options": ("--message", str(path))}

    def given_described(self, slug):
        """A change description and records folder for `slug`, a build no repository has a branch for."""
        (self.folder / "prs" / f"{slug}.md").write_text("# Change description\n")
        (self.folder / "prs" / slug).mkdir()
        return {"slug": slug}

    def test_direct__refused_when_two_trusted_repositories_hold_the_branch(self):
        """X9 a second trusted repository the project names, also holding robowright/<slug>, is refused branch-ambiguous and neither main moves — the accept would pick one of two branches by order."""
        other = self.root / "other"
        other.mkdir()
        self.git(other, "init", "-q", "-b", "main")
        self.git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "other")
        self.git(other, "branch", BRANCH)
        other_main = self.git(other, "rev-parse", "main")
        self.given_configured(self.main, other)
        self.given_allowlisted(self.main, other)
        self.assert_direct_refused("branch-ambiguous")
        self.assertEqual(self.git(other, "rev-parse", "main"), other_main)

    def test_direct__a_branch_only_in_an_untrusted_repository_is_missing_and_no_git_runs_there(self):
        """X10 robowright/<slug> held only by a repository robowright.json names and launch.json's `repos` does not list is refused branch-missing, and no git runs in it — its config and hooks would run as the Owner."""
        planted = self.root / "planted"
        planted.mkdir()
        self.git(planted, "init", "-q", "-b", "main")
        self.git(planted, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "planted")
        self.git(planted, "branch", BRANCH)
        self.git(self.worktree, "switch", "-q", "--detach")
        self.git(self.main, "branch", "-D", BRANCH)
        self.given_configured(self.main, planted)
        self.assert_direct_refused("branch-missing")
        self.assertEqual([c for c in git_calls(self.log) if runs_in(c, planted)], [])


class DirectMessagePlaceTests(DirectCase):
    """X40–X49 · a direct build's squash message is read only from <project_dir>/prs/<slug>/, <project_dir> links
    resolved."""

    def assert_outside(self, path, folder=None):
        """`path` holding outside text is refused message-outside naming prs/<slug>/ under the real project folder,
        nothing written, its text printed nowhere; the project folder is given as `folder`, else the real one."""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(OUTSIDE_TEXT)
        self.folder, given = Path(folder or self.folder), self.folder
        try:
            before = self.direct_snapshot()
            code, out, err = self.direct("--message", str(path), message=None)
            after = self.direct_snapshot()
        finally:
            self.folder = given
        self.assertEqual(code, 2, err)
        self.assertIn("refused: message-outside: ", err)
        self.assertIn(f"{self.records}", err)
        self.assertNotIn(OUTSIDE_TEXT.strip(), out + err)
        self.assertEqual(after, before)
        self.assertFalse((self.records / "ACCEPTED.json").exists())

    def test_direct__a_message_outside_the_builds_prs_folder_is_refused_and_never_printed(self):
        """X40–X46 a message beside prs/, outside the project, directly in prs/, a folder too deep, a `..` that lands in
        the folder, a folder whose name starts with the slug, and another build's folder are each refused message-outside
        — the line is session text, and any file the Owner can read became main's commit message and was printed (U58 B1)."""
        cases = {
            "beside prs": lambda: self.folder / "commit-message.txt",
            "outside the project": lambda: self.root / "outside" / "message.txt",
            "directly in prs": lambda: self.folder / "prs" / "commit-message.txt",
            "one folder too deep": lambda: self.records / "notes" / "commit-message.txt",
            "a dot-dot landing inside": lambda: f"{self.records}/../{SLUG}/commit-message.txt",
            "a folder sharing the leading characters": lambda: self.folder / "prs" / f"{SLUG}-other" / "commit-message.txt",
            "another build's folder": lambda: self.folder / "prs" / "sample-002-other" / "commit-message.txt",
        }
        for name, place in cases.items():
            with self.subTest(place=name):
                self.tearDown()
                self.setUp()
                self.assert_outside(place())

    def test_direct__a_project_folder_given_through_a_link_takes_the_message_only_from_its_real_folder(self):
        """X47–X48 with the project folder given as a link, the message spelled through the link is refused
        message-outside and the one in the real folder integrates — the prefix is compared as the disk spells it."""
        link = self.root / "linked-project"
        link.symlink_to(self.folder)
        self.assert_outside(link / "prs" / SLUG / "commit-message.txt", folder=link)
        self.message_file(EDITED)
        args = ["--tip", self.tip, "--message", str(self.message_path()), "--direct", "--base", self.base, str(link), SLUG]
        done = subprocess.run(["bash", str(ACCEPT), *args], capture_output=True, text=True, env=self.accept_env(), cwd=self.tmp.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main").strip(), EDITED.strip())

    def test_direct__no_message_names_the_builds_message_path(self):
        """X49 no --message is refused message-missing, and the line it prints names prs/<slug>/commit-message.txt —
        a hint naming any file teaches a line accept.sh refuses."""
        err = self.assert_direct_refused("message-missing", message=None)
        self.assertIn(f"--message {self.folder}/prs/{SLUG}/commit-message.txt ", err)

    def test_direct__no_message_names_the_real_message_path_for_a_folder_spelled_with_a_trailing_slash(self):
        """X49.1 the project folder given as `<folder>/` still gets prs/<slug>/commit-message.txt under its real path in
        the hint — `<folder>//prs/…` has an empty part, and message-outside refuses the line the hint taught (gate F1)."""
        args = ["--tip", self.tip, "--direct", "--base", self.base, f"{self.folder}/", SLUG]
        done = subprocess.run(["bash", str(ACCEPT), *args], capture_output=True, text=True, env=self.accept_env(), cwd=self.tmp.name)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"--message {self.folder}/prs/{SLUG}/commit-message.txt ", done.stderr)

    def test_direct__a_records_folder_that_is_a_link_is_refused_before_the_message_is_read(self):
        """X8.1 prs/<slug>/ a link to a folder holding the message is refused message-unreadable, nothing written — the
        message, and then ACCEPTED.json, would be read and written through a link a session planted."""
        moved = self.root / "records-elsewhere"
        self.records.rename(moved)
        self.records.symlink_to(moved)
        (moved / "commit-message.txt").write_text(EDITED)
        err = self.assert_direct_refused("message-unreadable", "--message", str(self.message_path()), message=None)
        self.assertNotIn("record-unwritable", err)


class DirectConfigHookTests(DirectCase):
    """L31 · a config hook only the build's worktree reads (its config.worktree) does not run when accept.sh --direct
    checks that worktree's status (gate F2)."""

    def test_direct__a_hook_in_the_worktrees_own_config_does_not_run_on_its_status(self):
        """L31 extensions.worktreeConfig on, `hook.pic` on post-index-change in the worktree's config.worktree only, a
        tracked file touched so status rewrites the index: the accept integrates and no marker exists."""
        markers = self.root / "markers"
        markers.mkdir()
        program = self.root / "hook-pic"
        program.write_text(f"#!/bin/sh\ntouch '{markers / 'pic'}'\n")
        program.chmod(0o755)
        self.git(self.main, "config", "extensions.worktreeConfig", "true")
        self.git(self.worktree, "config", "--worktree", "hook.pic.event", "post-index-change")
        self.git(self.worktree, "config", "--worktree", "hook.pic.command", str(program))
        tracked = next(p for p in self.worktree.iterdir() if p.is_file() and p.name != ".git")
        os.utime(tracked, (1, 1))

        code, _, err = self.direct()

        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in markers.iterdir()), [])


class DirectGitTests(DirectCase):
    """X6–X7 · -S reaches the commit; every git call carries the overrides."""

    def test_direct__dash_s_reaches_commit_tree_and_signs(self):
        """X6 `--direct -S` runs commit-tree with -S and main's new commit carries a signature — this repository's main tip must be signed."""
        SignTests.given_ssh_signing(self)
        code, _, err = self.direct("-S")
        self.assertEqual(code, 0, err)
        self.assertEqual([("-S" in c) for c in git_calls(self.log) if subcommand(c) == "commit-tree"], [True])
        self.assertIn("gpgsig", self.git(self.main, "cat-file", "commit", "main"))

    def test_direct__every_git_call_carries_the_overrides(self):
        """X7 every git --direct runs starts with the fsmonitor, hooksPath, pager and showSignature overrides — the merge would run the main clone's post-merge hook as the Owner."""
        code, _, err = self.direct()
        self.assertEqual(code, 0, err)
        calls = git_calls(self.log)
        self.assertIn("merge", [subcommand(c) for c in calls])
        for call in calls:
            self.assertEqual(call[:len(HARDENING)], HARDENING, call)


class ImportPathTests(AcceptCase):
    """L26 · accept.sh run from the main clone's root never imports a module from it."""

    def test_accept__a_main_holding_a_module_named_like_the_standard_librarys_is_accepted_from_the_main_clone(self):
        """L26 main and the branch holding a `json.py` that is not Python, accept.sh run from the main clone, integrates and records the accept — a file the build put in main would run as the Owner on the next accept."""
        (self.main / "json.py").write_text(NOT_PYTHON)
        self.git(self.main, "add", "json.py")
        self.git(self.main, "commit", "-q", "-m", "a module named like the standard library's")
        self.git(self.worktree, "rebase", "-q", "main")
        self.given_session(phase="done")
        code, _, err = self.accept(cwd=self.main)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.run_json()["accepted"]["sha"], self.git(self.main, "rev-parse", "main"))


class TargetTests(AcceptCase):
    """L27–L28 · accept.sh runs from outside the clone it rewrites, and keeps the message out of the temp folder."""

    def test_accept__an_accept_sh_inside_the_main_clone_is_refused(self):
        """L27 the main clone's own accept.sh is refused accept-in-target naming the installed path, nothing changed — after the fast-forward it would run the build's scripts as the Owner."""
        script = self.given_accept_scripts_in_the_main_clone()
        self.given_session(phase="done")
        before = self.snapshot()
        done = subprocess.run(["bash", str(script), "--tip", self.branch_tip(), "--message", str(self.message_file(EDITED)), str(self.dir)],
                              capture_output=True, text=True, env=self.accept_env(), cwd=self.main)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("refused: accept-in-target: ", done.stderr)
        self.assertIn(INSTALLED, done.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_accept__the_message_never_goes_through_the_temp_folder(self):
        """L28 with TMPDIR a folder nothing may write, the accept integrates the message and the folder stays empty — a message file there can be swapped by a live session between display and commit (adversarial-4 F11)."""
        scratch = self.given_unwritable_tmpdir()
        done = subprocess.run(["bash", str(ACCEPT), "--tip", self.branch_tip(), "--message", str(self.message_file(EDITED)), str(self.dir)],
                              capture_output=True, text=True, env=dict(self.accept_env(), TMPDIR=str(scratch)), cwd=self.tmp.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main").strip(), EDITED.strip())
        self.assertEqual(sorted(p.name for p in scratch.iterdir()), [])


class DirectImportPathTests(DirectCase):
    """X12–X13, X20–X23 · accept.sh --direct never imports a module the build put in its cwd, runs from outside the clone it
    rewrites, and keeps the message out of the temp folder."""

    def test_direct__a_build_shipping_modules_named_like_the_standard_librarys_is_accepted_from_the_main_clone(self):
        """X12 a branch adding a `json.py` and a `datetime.py` that are not Python, accepted from the main clone, integrates and writes its record — the fast-forward puts the build's files in the cwd, and the record writer would run them as the Owner."""
        for name in ("json.py", "datetime.py"):
            self.commit(self.worktree, name, NOT_PYTHON.strip())
        self.tip = self.git(self.main, "rev-parse", BRANCH)
        code, _, err = self.direct(cwd=self.main)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.record()["sha"], self.git(self.main, "rev-parse", "main"))

    def test_direct__already_accepted_names_the_recorded_commit_from_the_main_clone(self):
        """X13 an existing record naming main's tip, with main holding a `json.py` that is not Python, is refused already-accepted naming that commit, from the main clone — reading the record would run main's file as the Owner."""
        (self.main / "json.py").write_text(NOT_PYTHON)
        self.git(self.main, "add", "json.py")
        self.git(self.main, "commit", "-q", "-m", "a module named like the standard library's")
        recorded = self.git(self.main, "rev-parse", "main")
        (self.records / "ACCEPTED.json").write_text(json.dumps({"sha": recorded}) + "\n")
        code, _, err = self.direct(cwd=self.main)
        self.assertEqual(code, 2, err)
        self.assertIn(f"refused: already-accepted: {self.records / 'ACCEPTED.json'} exists, naming {recorded}", err)


    def given_accept_scripts_in_the_main_clone(self):
        """The base moves to the commit adding accept.sh's scripts; returns the clone's own accept.sh."""
        script = super().given_accept_scripts_in_the_main_clone()
        self.base = self.git(self.main, "rev-parse", "main")
        return script

    def assert_refused_in_target(self, script):
        before = self.direct_snapshot()
        code, _, err = self.direct(cwd=self.main, script=script)
        self.assertEqual(code, 2, err)
        self.assertIn("refused: accept-in-target: ", err)
        self.assertIn(INSTALLED, err)
        self.assertEqual(self.direct_snapshot(), before)

    def test_direct__an_accept_sh_inside_the_main_clone_is_refused(self):
        """X21 the main clone's own accept.sh --direct is refused accept-in-target naming the installed path, nothing changed — after the fast-forward it would run the build's scripts as the Owner."""
        self.assert_refused_in_target(self.given_accept_scripts_in_the_main_clone())

    def test_direct__an_accept_sh_inside_a_worktree_of_the_main_clone_is_refused(self):
        """X22 the branch's worktree's accept.sh --direct is refused accept-in-target — that copy is the build's own (assumed Q6)."""
        self.given_accept_scripts_in_the_main_clone()
        self.assert_refused_in_target(self.worktree / "skills" / "lead" / "scripts" / "accept.sh")

    def test_direct__a_link_outside_the_clone_to_its_accept_sh_is_refused(self):
        """X23 a link outside every checkout naming the main clone's accept.sh is refused accept-in-target — the check would read the link's own path."""
        script = self.given_accept_scripts_in_the_main_clone()
        link = self.root / "installed" / "accept.sh"
        link.parent.mkdir()
        link.symlink_to(script)
        self.assert_refused_in_target(link)

    def test_direct__an_accept_sh_inside_a_main_clone_with_a_separate_git_dir_is_refused(self):
        """X24 the main clone's own accept.sh is refused accept-in-target when its git dir lives elsewhere (`--separate-git-dir`) — `worktree list` names the git dir, not the clone, for the main entry (adversarial-5 F12)."""
        script = self.given_accept_scripts_in_the_main_clone()
        self.git(self.main, "init", "-q", f"--separate-git-dir={self.root / 'store.git'}")
        self.git(self.main, "worktree", "repair")
        self.assert_refused_in_target(script)

    def test_direct__the_message_never_goes_through_the_temp_folder(self):
        """X20 with TMPDIR a folder nothing may write, the accept integrates the message and the folder stays empty — a message file there can be swapped by a live session between display and commit (adversarial-4 F11)."""
        scratch = self.given_unwritable_tmpdir()
        env = dict(self.accept_env(), TMPDIR=str(scratch))
        args = ["--message", str(self.message_file(EDITED)), "--direct", "--base", self.base, "--tip", self.tip,
                str(self.folder), SLUG]
        done = subprocess.run(["bash", str(ACCEPT), *args], capture_output=True, text=True, env=env, cwd=self.tmp.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main").strip(), EDITED.strip())
        self.assertEqual(sorted(p.name for p in scratch.iterdir()), [])


class DirectBesideTests(DirectCase):
    """X14–X16 · main edited beside the change: the same change, merged with no attribute the checkouts name."""

    def given_edits_beside_each_other(self):
        """notes.txt at a new base; the branch, rebased onto it, edits line 6; main then edits line 3."""
        (self.main / "notes.txt").write_text(NOTES)
        self.git(self.main, "add", "notes.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: eight lines")
        self.base = self.git(self.main, "rev-parse", "main")
        self.git(self.worktree, "rebase", "-q", "main")
        (self.worktree / "notes.txt").write_text(NOTES.replace("line 6\n", "line six\n"))
        self.git(self.worktree, "commit", "-q", "-am", "notes: spell out six")
        self.tip = self.git(self.main, "rev-parse", BRANCH)
        (self.main / "notes.txt").write_text(NOTES.replace("line 3\n", "line three\n"))
        self.git(self.main, "commit", "-q", "-am", "notes: spell out three")

    def test_direct__says_the_patch_id_is_the_same_when_main_edited_beside_the_change(self):
        """X14 main editing line 3 after the branch edited line 6 integrates and prints `patch-id: same` (assumed Q6) — every accept onto a busy main would warn DIFFERENT for the reviewed change."""
        self.given_edits_beside_each_other()
        code, out, err = self.direct()
        self.assertEqual(code, 0, err)
        self.assertIn("patch-id: same", out)

    def test_direct__the_merge_runs_no_driver_the_checkout_names(self):
        """X15 a `.gitattributes` on main naming a merge driver that always fails for notes.txt leaves the merge clean — the merge would run a driver main's checkout names, as the Owner."""
        self.given_edits_beside_each_other()
        (self.main / ".gitattributes").write_text("notes.txt merge=refuses\n")
        self.git(self.main, "add", ".gitattributes")
        self.git(self.main, "commit", "-q", "-m", "attributes: a merge driver for notes")
        self.git(self.main, "config", "merge.refuses.driver", "false")
        code, _, err = self.direct()
        self.assertEqual(code, 0, err)
        self.assertNotIn("range-conflicts", err)

    def test_direct__the_worktree_check_runs_no_filter_the_build_names(self):
        """X16 the branch's `.gitattributes` naming a required clean filter that always fails, defined in the worktree's own config, with title.txt stat-dirty, still passes the worktree check — the status would run a filter the build names, as the Owner."""
        (self.worktree / ".gitattributes").write_text("title.txt filter=refuses\n")
        self.git(self.worktree, "add", ".gitattributes")
        self.git(self.worktree, "commit", "-q", "-m", "attributes: a filter for the title")
        self.tip = self.git(self.main, "rev-parse", BRANCH)
        self.git(self.main, "config", "extensions.worktreeConfig", "true")
        self.git(self.worktree, "config", "--worktree", "filter.refuses.clean", "false")
        self.git(self.worktree, "config", "--worktree", "filter.refuses.required", "true")
        later = (self.worktree / "title.txt").stat().st_mtime + 3600
        os.utime(self.worktree / "title.txt", (later, later))
        code, _, err = self.direct()
        self.assertEqual(code, 0, err)


class DirectTagTests(DirectCase):
    """X17 · only a branch is the branch."""

    def test_direct__a_tag_named_like_the_branch_holds_no_branch(self):
        """X17 a second trusted repository the project names, holding a tag named `refs/heads/robowright/<slug>`, leaves the accept to the main clone's branch — a tag would block the accept as ambiguous, or stand in for a branch no worktree check reaches."""
        other = self.root / "other"
        other.mkdir()
        self.git(other, "init", "-q", "-b", "main")
        self.git(other, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "other")
        self.git(other, "tag", f"refs/heads/{BRANCH}")
        self.given_configured(self.main, other)
        self.given_allowlisted(self.main, other)
        code, out, err = self.direct()
        self.assertEqual(code, 0, err)
        self.assertIn(f"in {self.main}", out)



# ------------------------------------------------------------------ the merged-tree record (G4–G9)

class MovedMainCase(AcceptCase):
    """main gained CHANGELOG.md after the session was cut, so the accept merges the tip onto it."""

    def setUp(self):
        super().setUp()
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
        self.moved = self.git(self.main, "rev-parse", "main")

    def assert_not_gated(self, code, out, err):
        """Exit 0, one line saying the merge was not gated, and ACCEPTED.json beside the message saying moved and not
        gated. The `gated: NO` wording is assumed (Q8)."""
        self.assertEqual(code, 0, err)
        line = self.the_gated_line(out, err)
        self.assertTrue(line.startswith("gated: NO"), line)
        record = self.accepted_record()
        self.assertEqual((record.get("moved"), record.get("gated")), (True, False))


class GatedMergeTests(MovedMainCase):
    """G4, G5 · a merging accept says in one line whether MERGED-TREE.json beside the message gates the tree it lands,
    and ACCEPTED.json says so; it exits 0 either way."""

    def test_accept__a_gated_record_prints_one_line_saying_so_and_naming_the_record(self):
        """G4.1 a record naming the merged tree, main and the tip, with two passing gates, prints one `gated: yes` line naming the record's path (assumed Q8) — the Owner cannot tell the landed tree was the one gated, or which record says so."""
        path = self.given_merged_tree_record(self.gated_record())
        code, out, err = self.accept()
        self.assertEqual(code, 0, err)
        line = self.the_gated_line(out, err)
        self.assertTrue(line.startswith("gated: yes"), line)
        self.assertIn(str(path), line)

    def test_accept__a_gated_record_is_recorded_moved_and_gated(self):
        """G4.2 the same record leaves ACCEPTED.json beside the message saying moved true and gated true — the fact is lost once the terminal is closed."""
        self.given_merged_tree_record(self.gated_record())
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        record = self.accepted_record()
        self.assertEqual((record.get("moved"), record.get("gated")), (True, True))

    def test_accept__a_moved_main_with_no_record_is_accepted_and_reads_not_gated(self):
        """G5.1 no MERGED-TREE.json: exit 0, one `gated: NO` line, ACCEPTED.json moved and not gated — accept would require a record for a unit, or say nothing of an ungated merge."""
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_naming_the_tips_own_tree_reads_not_gated(self):
        """G5.2 a record naming the tip's tree, not the merged one, reads not gated — a gate run on the reviewed tree would vouch for a tree that never lands."""
        self.given_merged_tree_record(self.gated_record(tree=self.git(self.main, "rev-parse", f"{BRANCH}^{{tree}}")))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_naming_another_target_reads_not_gated(self):
        """G5.3 a record whose onto is the cut, not main now, reads not gated — a record from before main moved again would read as gating this merge."""
        self.given_merged_tree_record(self.gated_record(onto=self.git(self.main, "rev-parse", "main~1")))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_naming_another_tip_reads_not_gated(self):
        """G5.4 a record whose tip is the tip's parent reads not gated — a gate run before the last commit would read as gating it."""
        self.given_merged_tree_record(self.gated_record(tip=self.git(self.main, "rev-parse", f"{BRANCH}~1")))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_listing_no_gate_reads_not_gated(self):
        """G5.5 a record with an empty gates list reads not gated — a record that ran nothing would read as passing everything."""
        self.given_merged_tree_record(self.gated_record(gates=[]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_with_a_failing_gate_after_a_passing_one_reads_not_gated(self):
        """G5.6 gates pass then fail read not gated, and the accept still exits 0 — a failed gate would read as gated, or refuse a unit the Lead judged fit."""
        self.given_merged_tree_record(self.gated_record(gates=[self.gate("python-suites"), self.gate("conventions", "fail")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_with_a_gate_not_run_reads_not_gated(self):
        """G5.7 gates pass then not-run, with its reason, read not gated — a gate the Lead could not run would read as passed."""
        self.given_merged_tree_record(self.gated_record(gates=[
            self.gate("python-suites"), self.gate("device-smoke", "not-run", reason="the scratch checkout reaches no device")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_naming_the_tips_own_tree_still_lands_the_merge(self):
        """G5.8 a passing record naming the tip's tree still lands the merged tree, CHANGELOG.md and the session's files — a record a session writes would choose what is integrated, here a squash that reverts main's commit."""
        self.given_merged_tree_record(self.gated_record(tree=self.git(self.main, "rev-parse", f"{BRANCH}^{{tree}}")))
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(self.git(self.main, "ls-tree", "--name-only", "main").split()),
                         ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])


class MergedTreeRecordReadTests(MovedMainCase):
    """G6 · MERGED-TREE.json is session text: one that is a link, a FIFO, too long, not JSON, or holding a value out of
    shape reads as not gated, and none of its bytes reach the terminal unstripped."""

    def given_record_of_size(self, size):
        """The gated record, padded with spaces after its JSON to exactly `size` bytes."""
        text = json.dumps(self.gated_record())
        text += " " * (size - len(text.encode()) - 1) + "\n"
        self.assertEqual(len(text.encode()), size)
        return self.given_merged_tree_record(text)

    def test_accept__a_record_that_is_a_link_to_a_gated_record_reads_not_gated(self):
        """G6.1 MERGED-TREE.json a link to a gated record outside the folder reads not gated — a session could point accept at any file the Owner can read."""
        outside = self.root / "elsewhere"
        outside.mkdir()
        target = outside / "MERGED-TREE.json"
        target.write_text(json.dumps(self.gated_record()) + "\n")
        (self.unit_folder / "MERGED-TREE.json").symlink_to(target)
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_that_is_a_fifo_reads_not_gated_without_waiting(self):
        """G6.2 MERGED-TREE.json a FIFO reads not gated within the timeout — accept would wait on a writer that never comes."""
        os.mkfifo(self.unit_folder / "MERGED-TREE.json")
        code, out, err = self.accept(timeout=30)
        self.assert_not_gated(code, out, err)

    def test_accept__a_gated_record_one_byte_past_the_entry_limit_reads_not_gated(self):
        """G6.3 the gated record padded to 4097 bytes, one past owner_git's ENTRY_LIMIT, reads not gated — accept would read an unbounded file a session wrote."""
        self.given_record_of_size(4097)
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_gated_record_at_the_entry_limit_reads_gated(self):
        """G6.4 the gated record padded to exactly 4096 bytes reads gated — a record within the limit D12 sets would read not gated."""
        self.given_record_of_size(4096)
        code, out, err = self.accept()
        self.assertEqual(code, 0, err)
        self.assertTrue(self.the_gated_line(out, err).startswith("gated: yes"), out)

    def test_accept__a_record_that_is_not_json_reads_not_gated(self):
        """G6.5 the gated record with its closing brace cut off reads not gated, exit 0 — a broken record would fail a clean accept."""
        self.given_merged_tree_record(json.dumps(self.gated_record())[:-1] + "\n")
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_record_that_is_a_json_list_reads_not_gated(self):
        """G6.6 a JSON list holding the gated record reads not gated, exit 0 — a record of another shape would fail a clean accept or read as gated."""
        self.given_merged_tree_record([self.gated_record()])
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__control_bytes_in_a_record_read_not_gated_and_are_not_printed(self):
        """G6.7 a gate line holding ESC and BEL and a gate name holding a C1 control read not gated, and none of those bytes reaches stdout or stderr — a record could hide or rewrite what the Owner reads."""
        self.given_merged_tree_record(self.gated_record(gates=[
            self.gate("python-suites", line="Ran 3 tests\x1b[2J, OK\x07"), self.gate("conventions\u009b2J")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)
        for control in ("\x1b", "\x07", "\u009b"):
            self.assertNotIn(control, out + err)

    def test_accept__raw_control_bytes_in_a_record_file_read_not_gated_and_are_not_printed(self):
        """G6.14 the gated record with ESC, BEL and a C1 control written raw into a gate line, not as JSON escapes, reads not gated, and none of those bytes reaches stdout or stderr — a reader that printed the file's text could hide or rewrite what the Owner reads."""
        text = json.dumps(self.gated_record(gates=[self.gate("python-suites", line="Ran 3 tests MARK, OK")]))
        self.given_merged_tree_record(text.replace("MARK", "\x1b[2J\x07\u009b2J") + "\n")
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)
        for control in ("\x1b", "\x07", "\u009b"):
            self.assertNotIn(control, out + err)

    def test_accept__a_record_listing_nine_passing_gates_reads_not_gated(self):
        """G6.8 nine passing gates, one past D12's eight, read not gated — accept would take a record no writer could produce."""
        self.given_merged_tree_record(self.gated_record(gates=[self.gate(f"suite-{n}") for n in range(1, 10)]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_passing_gate_carrying_a_reason_reads_not_gated(self):
        """G6.9 a pass with a reason, which only a not-run carries, reads not gated — a gate the Lead could not run, its verdict edited to pass, would read as gated."""
        self.given_merged_tree_record(self.gated_record(gates=[self.gate("python-suites", reason="ran it twice")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_gate_name_out_of_shape_reads_not_gated(self):
        """G6.10 a gate named `Python-Suites`, outside `^[a-z0-9]+(-[a-z0-9]+)*$`, reads not gated — a name accept never checked reaches the Owner's terminal."""
        self.given_merged_tree_record(self.gated_record(gates=[self.gate("Python-Suites")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_gate_line_of_201_characters_reads_not_gated(self):
        """G6.11 a verdict line of 201 characters, one past D12's 200, reads not gated — accept would print an unbounded line a session wrote."""
        self.given_merged_tree_record(self.gated_record(gates=[self.gate("python-suites", line="x" * 201)]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_relative_log_path_reads_not_gated(self):
        """G6.12 a log `logs/python-suites.log`, not absolute, reads not gated — the record points at no file the Owner can find."""
        self.given_merged_tree_record(self.gated_record(gates=[self.gate("python-suites", log="logs/python-suites.log")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)

    def test_accept__a_log_path_with_a_dot_dot_part_reads_not_gated(self):
        """G6.13 a log path with a `..` part reads not gated — the path the Owner reads is not the file it names."""
        self.given_merged_tree_record(self.gated_record(gates=[
            self.gate("python-suites", log=f"{self.root}/logs/../python-suites.log")]))
        code, out, err = self.accept()
        self.assert_not_gated(code, out, err)


class UnmovedMergedTreeRecordTests(AcceptCase):
    """G7 · main has not moved: no gated line whatever the record says, and ACCEPTED.json says not moved."""

    def setUp(self):
        super().setUp()
        self.given_merged_tree_record(self.gated_record(tree=self.git(self.main, "rev-parse", f"{BRANCH}^{{tree}}")))
        self.code, self.out, self.err = self.accept()

    def test_accept__an_unmoved_main_prints_no_gated_line_beside_a_passing_record(self):
        """G7.1 a record naming the tip's tree, main and the tip, all passing, on an unmoved main prints no `gated:` line — the Owner would read a merge report for an accept that merged nothing."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual(gated_lines(self.out) + gated_lines(self.err), [])

    def test_accept__an_unmoved_main_is_recorded_not_moved_and_gated_null(self):
        """G7.2 the same accept leaves ACCEPTED.json moved false and gated null — a record would say an unmerged accept was gated, or not."""
        self.assertEqual(self.code, 0, self.err)
        record = self.accepted_record()
        self.assertEqual((record.get("moved"), record.get("gated")), (False, None))


class SessionAcceptedRecordTests(AcceptCase):
    """G9 · the session form writes ACCEPTED.json in the unit folder holding the --message file on every accept, and
    refuses record-unwritable before integrating when it could not."""

    def test_accept__writes_the_accept_record_beside_the_message_with_sha_at_tip_onto_moved_and_gated(self):
        """G9.1 an unmoved accept leaves prs/U1/ACCEPTED.json holding sha (the new main), at, tip, onto (main before the accept), moved false, gated null and branch `main`, and nothing else (U2 rule 6) — the session's accept leaves no record beside its message, one the dashboard misreads, or one that cannot say which branch it landed on."""
        old_main = self.git(self.main, "rev-parse", "main")
        tip = self.branch_tip()
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        record = self.accepted_record()
        self.assertEqual(sorted(record), ["at", "branch", "gated", "moved", "onto", "sha", "tip"])
        self.assertEqual((record["sha"], record["tip"], record["onto"], record["moved"], record["gated"], record.get("branch")),
                         (self.git(self.main, "rev-parse", "main"), tip, old_main, False, None, "main"))
        self.assertIsNotNone(datetime.fromisoformat(record["at"]).tzinfo)

    def test_accept__a_merging_accept_records_onto_as_main_before_the_accept(self):
        """G9.2 main moved by CHANGELOG.md, no record: ACCEPTED.json holds sha (the new main), the tip, onto the moved main (not the cut), moved true, gated false and branch `main` (U2 rule 6) — the record would name the wrong target."""
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")
        moved = self.git(self.main, "rev-parse", "main")
        tip = self.branch_tip()
        code, _, err = self.accept()
        self.assertEqual(code, 0, err)
        record = self.accepted_record()
        self.assertEqual(sorted(record), ["at", "branch", "gated", "moved", "onto", "sha", "tip"])
        self.assertEqual((record["sha"], record["tip"], record["onto"], record["moved"], record["gated"], record.get("branch")),
                         (self.git(self.main, "rev-parse", "main"), tip, moved, True, False, "main"))

    def test_accept__a_message_in_another_units_folder_gets_the_accept_record_there(self):
        """G9.3 a --message in prs/U2/ leaves ACCEPTED.json in prs/U2/ and none in prs/U1/ — the record lands beside a message the accept never read."""
        other = self.dir / "prs" / "U2"
        other.mkdir()
        message = other / "commit-message.txt"
        message.write_text(EDITED)
        code, _, err = self.accept("--message", str(message), message=None)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.accepted_record(other)["sha"], self.git(self.main, "rev-parse", "main"))
        self.assertFalse((self.unit_folder / "ACCEPTED.json").exists())

    def test_accept__a_link_at_the_accept_record_is_refused_record_unwritable_before_integrating(self):
        """G9.4 prs/U1/ACCEPTED.json a link to a file outside the session is refused record-unwritable, exit 2, nothing written anywhere and the link's target unchanged — accept would write through a link the session planted, or integrate and then fail to record."""
        elsewhere = self.root / "elsewhere.json"
        elsewhere.write_text("{}\n")
        (self.unit_folder / "ACCEPTED.json").symlink_to(elsewhere)
        self.assert_refused("record-unwritable")
        self.assertEqual(elsewhere.read_text(), "{}\n")

    def test_accept__an_accept_record_unwritable_after_the_fast_forward_prints_the_line_that_writes_it(self):
        """G9.5 a read-only unit folder, which the preflight check passes: nonzero exit, main at the squash, run.json.accepted naming it, and the error carries the line that writes ACCEPTED.json (assumed Q13) — main moved and nothing says how to record it."""
        self.message_file(EDITED)
        self.unit_folder.chmod(0o555)
        tip = self.branch_tip()
        code, _, err = self.accept("--message", str(self.message_path()), message=None)

        self.assertNotEqual(code, 0, err)
        squash = self.git(self.main, "rev-parse", "main")
        self.assertEqual((self.run_json().get("accepted") or {}).get("sha"), squash)
        match = re.search(r"Write it with: (.*)$", err, re.M)
        self.assertIsNotNone(match, err)
        words = shlex.split(match.group(1))
        cut = words.index("|")
        self.unit_folder.chmod(0o755)
        printed = subprocess.run(words[:cut], capture_output=True, check=True).stdout
        subprocess.run(words[cut + 1:], input=printed, capture_output=True, check=True)
        self.assertEqual((self.accepted_record()["sha"], self.accepted_record()["tip"]), (squash, tip))


class DirectGatedTests(DirectCase):
    """G8 · G4–G7 for --direct: moved when main is past --base, MERGED-TREE.json beside the message in prs/<slug>/,
    and prepare given the build's --merge-base."""

    def given_moved_and_recorded(self, **values):
        """main moved by CHANGELOG.md, and a record gated for the range merged onto it from --base; `values` replace
        any of the record's."""
        self.moved = self.given_main_moved()
        record = self.gated_record(tree=self.merged_tree_of(self.base))
        record.update(values)
        return self.given_merged_tree_record(record, folder=self.records)

    def assert_not_gated(self, code, out, err):
        self.assertEqual(code, 0, err)
        line = self.the_gated_line(out, err)
        self.assertTrue(line.startswith("gated: NO"), line)
        self.assertEqual((self.record().get("moved"), self.record().get("gated")), (True, False))

    def test_direct__a_gated_record_prints_one_line_saying_so_and_naming_the_record(self):
        """G8.1 main past --base and a gated record in prs/<slug>/ print one `gated: yes` line naming it (assumed Q8) — a direct build's merge would never read gated."""
        path = self.given_moved_and_recorded()
        code, out, err = self.direct()
        self.assertEqual(code, 0, err)
        line = self.the_gated_line(out, err)
        self.assertTrue(line.startswith("gated: yes"), line)
        self.assertIn(str(path), line)

    def test_direct__a_gated_record_is_recorded_moved_and_gated_onto_main_before_the_accept(self):
        """G8.2 the same accept leaves ACCEPTED.json with moved true, gated true, onto the moved main, and base, tip and sha as before — the direct record would lose the gate, or name the base as the target."""
        self.given_moved_and_recorded()
        code, _, err = self.direct()
        self.assertEqual(code, 0, err)
        record = self.record()
        self.assertEqual((record["moved"], record["gated"], record["onto"], record["base"], record["tip"], record["sha"]),
                         (True, True, self.moved, self.base, self.tip, self.git(self.main, "rev-parse", "main")))

    def test_direct__a_moved_main_with_no_record_is_accepted_and_reads_not_gated(self):
        """G8.3 main past --base and no record: exit 0, one `gated: NO` line, ACCEPTED.json moved and not gated — a direct build would need a record to land."""
        self.given_main_moved()
        code, out, err = self.direct()
        self.assert_not_gated(code, out, err)

    def test_direct__a_record_with_a_failing_gate_reads_not_gated(self):
        """G8.4 a record whose one gate failed reads not gated — a failed gate on a direct build would read as gated."""
        self.given_moved_and_recorded(gates=[self.gate("python-suites", "fail")])
        code, out, err = self.direct()
        self.assert_not_gated(code, out, err)

    def test_direct__a_record_that_is_a_link_reads_not_gated(self):
        """G8.5 prs/<slug>/MERGED-TREE.json a link to a gated record outside reads not gated — the direct reader would follow a link the build planted."""
        path = self.given_moved_and_recorded()
        target = self.root / "elsewhere.json"
        path.rename(target)
        path.symlink_to(target)
        code, out, err = self.direct()
        self.assert_not_gated(code, out, err)

    def test_direct__main_at_the_base_prints_no_gated_line_and_records_not_moved(self):
        """G8.6 main at --base, a passing record naming the tip's tree, the base and the tip: no `gated:` line, ACCEPTED.json moved false and gated null — the Owner reads a merge report for an accept that merged nothing."""
        self.given_merged_tree_record(self.gated_record(tree=self.git(self.main, "rev-parse", f"{BRANCH}^{{tree}}")),
                                      folder=self.records)
        code, out, err = self.direct()
        self.assertEqual(code, 0, err)
        self.assertEqual(gated_lines(out) + gated_lines(err), [])
        self.assertEqual((self.record()["moved"], self.record()["gated"]), (False, None))

    def test_direct__prepare_given_the_builds_merge_base_prints_the_tree_the_accept_lands(self):
        """G8.7 the branch reverts a README edit main and it share after --base, and main then moves: `prepare --merge-base=<base>` prints the tree `--direct` lands, where git's own merge base gives another — every direct merge would read not gated."""
        self.commit(self.main, "README.md", "readme: the second edition")
        self.git(self.worktree, "rebase", "-q", "main")
        self.commit(self.worktree, "README.md", "readme: the sample app")
        self.given_main_moved()
        prepared = subprocess.run([sys.executable, str(MERGED_TREE), "prepare", f"--repo={self.main}", f"--tip={self.branch_tip()}",
                                   f"--into={self.root / 'merged'}", f"--merge-base={self.base}"],
                                  capture_output=True, text=True, env=self.env(), cwd=self.tmp.name, timeout=120)
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        code, _, err = self.direct()
        self.assertEqual(code, 0, err)
        self.assertIn(f"tree {self.git(self.main, 'rev-parse', 'main^{tree}')}", prepared.stdout.splitlines())


# ------------------------------------------------------------------ a project branch (PB-A rows, BEHAVIORS.md)

PROJECT_BRANCH = "integration/sample"


class DeclaredBaseCase(AcceptCase):
    """The helpers a project's declaration needs; the declaration itself is each subclass's or test's."""

    def given_declared(self, base, project="sample"):
        """projects/<project>/robowright.json naming the main clone, its entry declaring `base`; None declares none."""
        entry = {"name": "sample", "path": str(self.main), "origin": "git@example.invalid:sample.git"}
        if base is not None:
            entry["base"] = base
        folder = self.projects / project
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "robowright.json").write_text(json.dumps({"project": project, "repos": [entry]}) + "\n")

    def given_run_project(self, project):
        """run.json's `project` set to `project` and baselined again."""
        run = self.run_json()
        run["project"] = project
        (self.dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
        done = subprocess.run([sys.executable, str(SESSION_STATE), str(self.dir), "adopt", "--by", "owner", "--reason", "fixture"],
                              capture_output=True, text=True, env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)

    def rev(self, branch):
        """The id of refs/heads/<branch> in the main clone."""
        return self.git(self.main, "rev-parse", "--verify", f"refs/heads/{branch}")

    def assert_one_commit_on(self, branch, old):
        """`branch` is exactly one commit past `old`, parented on it; returns that commit."""
        new = self.rev(branch)
        self.assertEqual(self.git(self.main, "rev-list", "--count", f"{old}..{new}"), "1")
        self.assertEqual(self.git(self.main, "rev-parse", f"{new}^"), old)
        return new


class ProjectBranchCase(DeclaredBaseCase):
    """Project `sample` declares integration/sample for the main clone: the project branch, one commit (PROJECT.md)
    past the commit the session was first cut from; the session's branch rebased onto it; main one commit
    (CHANGELOG.md) past that cut on its own. The main clone has main checked out, and nothing holds the project branch."""

    def setUp(self):
        super().setUp()
        self.git(self.main, "switch", "-q", "-c", PROJECT_BRANCH)
        self.commit(self.main, "PROJECT.md", "project: the sample project's first commit")
        self.git(self.main, "switch", "-q", "main")
        self.git(self.worktree, "rebase", "-q", PROJECT_BRANCH)
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit on main the project branch never saw")
        self.given_session(phase="done")
        self.given_declared(PROJECT_BRANCH)


class ProjectBranchAcceptTests(ProjectBranchCase):
    """PB-A1 to PB-A4 · a line carrying --onto=integration/sample lands the session on the project branch, which nothing
    holds, and leaves main and the main clone alone."""

    def setUp(self):
        super().setUp()
        self.old_project = self.rev(PROJECT_BRANCH)
        self.old_main = self.rev("main")
        self.code, self.out, self.err = self.accept(f"--onto={PROJECT_BRANCH}")

    def test_accept__onto_the_project_branch_lands_one_commit_on_its_old_id(self):
        """PB-A1 integration/sample gains exactly one commit, parented on its old id — the unit lands on main, or replays or drops the project's commits (U1 rule 6)."""
        self.assertEqual(self.code, 0, self.err)
        self.assert_one_commit_on(PROJECT_BRANCH, self.old_project)

    def test_accept__onto_the_project_branch_leaves_main_and_the_main_clones_files_alone(self):
        """PB-A2 main keeps its id, and the main clone stays on main with its own files and a clean status — an accept onto a project branch moves the base ref, or rewrites the Owner's checkout (U1 rule 6)."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual(self.rev("main"), self.old_main)
        self.assertEqual(self.git(self.main, "symbolic-ref", "--short", "HEAD"), "main")
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")
        self.assertEqual(sorted(p.name for p in self.main.iterdir() if p.name != ".git"), ["CHANGELOG.md", "README.md"])

    def test_accept__onto_the_project_branch_records_the_landed_commit_as_accepted(self):
        """PB-A3 run.json.accepted.sha is integration/sample's new id — the session reads accepted on a commit no branch the line named holds (U1 rule 6)."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual(self.run_json()["accepted"]["sha"], self.rev(PROJECT_BRANCH))

    def test_accept__onto_the_project_branch_says_the_tree_is_identical(self):
        """PB-A4 the output carries `tree-identical: yes` — the check reads the main clone's HEAD, compares main's tree, and exits 1 on a clean accept (U1 rule 6)."""
        self.assertEqual(self.code, 0, self.err)
        self.assertTrue(any(line.startswith("tree-identical: yes") for line in self.out.splitlines()), self.out)


class ProjectBranchPreflightTests(ProjectBranchCase):
    """PB-A5 to PB-A10 · the main clone's clean check plays no part on an unheld target, and --onto is held to the
    branch-name check and to an existing branch before anything is read from the session."""

    def test_accept__onto_an_unheld_project_branch_ignores_an_untracked_file_in_the_main_clone(self):
        """PB-A5 an untracked draft.txt in the main clone does not refuse the accept, and stays — the Owner must clean a checkout the accept never touches (U1 rule 7; D13)."""
        (self.main / "draft.txt").write_text("a draft the Owner keeps in the main clone\n")
        old = self.rev(PROJECT_BRANCH)

        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on(PROJECT_BRANCH, old)
        self.assertTrue((self.main / "draft.txt").is_file())

    def test_accept__refused_onto_invalid_for_a_name_the_branch_name_check_refuses(self):
        """PB-A6 --onto= -x, a..b, x@{-1} or empty is refused onto-invalid with nothing changed — a name git reads as a flag, a range or a reflog entry reaches git as the Owner (U1 rule 8; D12; assumed Q7 for the empty value)."""
        for value in ("-x", "a..b", "x@{-1}", ""):
            with self.subTest(onto=value):
                self.assert_refused("onto-invalid", f"--onto={value}")

    def test_accept__onto_invalid_is_refused_before_run_json_is_read(self):
        """PB-A7 with run.json at end-of-stack, --onto=a..b is refused onto-invalid, not phase-not-done — the name is checked only after session text is read (U1 rule 8)."""
        self.given_session(phase="end-of-stack")

        self.assert_refused("onto-invalid", "--onto=a..b")

    def test_accept__refused_onto_missing_for_a_branch_no_repository_holds(self):
        """PB-A8 --onto=integration/missing is refused onto-missing with nothing changed — accept creates the branch, or fails later with something written (U1 rule 8, assumed Q9)."""
        self.assert_refused("onto-missing", "--onto=integration/missing")

    def test_accept__refused_onto_missing_for_a_name_only_a_tag_holds(self):
        """PB-A9 a tag release/sample and no such branch: --onto=release/sample is refused onto-missing — the tag's commit is read as the target, or a branch is made beside it (U1 rule 8; the refs/heads/ invariant; assumed Q9)."""
        self.git(self.main, "tag", "release/sample", "main")

        self.assert_refused("onto-missing", "--onto=release/sample")

    def test_accept__onto_missing_is_refused_before_run_json_is_read(self):
        """PB-A10 with run.json at end-of-stack, --onto=integration/missing is refused onto-missing, not phase-not-done — the branch is looked for only after session text is read (U1 rule 8, assumed Q9)."""
        self.given_session(phase="end-of-stack")

        self.assert_refused("onto-missing", "--onto=integration/missing")


class ProjectBranchMismatchTests(ProjectBranchCase):
    """PB-A11, PB-A12, PB-A14, PB-A20 · a line that disagrees with the project's declaration refuses onto-mismatch, exit
    2, with the target, run.json and the unit folder unchanged."""

    def test_accept__refused_onto_mismatch_when_a_declaring_projects_line_carries_no_onto(self):
        """PB-A11 no --onto, with integration/sample declared, is refused onto-mismatch — a forgotten --onto lands the project's unit on main (U1 rule 9; D10)."""
        self.assert_refused("onto-mismatch")

    def test_accept__refused_onto_mismatch_when_the_line_names_main_over_the_declared_base(self):
        """PB-A12 --onto=main, with integration/sample declared, is refused onto-mismatch — a line naming the base ref lands a project's unit there (U1 rule 9)."""
        self.assert_refused("onto-mismatch", "--onto=main")

    def test_accept__refused_onto_mismatch_after_the_declaration_was_edited_to_another_base(self):
        """PB-A14 robowright.json edited to declare release/sample, a branch too: the line's --onto=integration/sample is refused onto-mismatch — an edit to a file a session can write redirects, or is ignored by, the Owner's line (U1 rule 9; D10)."""
        self.git(self.main, "branch", "release/sample", "main")
        self.given_declared("release/sample")

        self.assert_refused("onto-mismatch", f"--onto={PROJECT_BRANCH}")

    def test_accept__refused_onto_mismatch_when_the_declared_base_fails_the_branch_name_check(self):
        """PB-A20 a declared base of a..b and no --onto is refused onto-mismatch — a declaration out of shape reads as none, and the unit lands on main (D12; D10's why; assumed Q6)."""
        self.given_declared("a..b")

        self.assert_refused("onto-mismatch")


class NoDeclarationOntoTests(DeclaredBaseCase):
    """PB-A13, PB-A15 · a project that declares no base takes no --onto (D10, a Planner clause: Q10)."""

    def setUp(self):
        super().setUp()
        self.git(self.main, "branch", PROJECT_BRANCH, "main")

    def test_accept__refused_onto_mismatch_when_a_project_declaring_none_names_a_branch(self):
        """PB-A13 --onto=integration/sample, with no declaration, is refused onto-mismatch — a line lands a project's unit on a branch its project never declared (U1 rule 9; D10, Q10)."""
        self.assert_refused("onto-mismatch", f"--onto={PROJECT_BRANCH}")

    def test_accept__refused_onto_mismatch_when_a_project_declaring_none_names_main(self):
        """PB-A15 --onto=main, with no declaration, is refused onto-mismatch — the line's form differs by project with no rule for when (D10: "the line must carry no --onto", Q10)."""
        self.assert_refused("onto-mismatch", "--onto=main")


class StandaloneSessionTests(DeclaredBaseCase):
    """PB-A16, PB-A17 · a session in no project folder: projects/sample removed, the main clone named by projects/keeper,
    which declares none; a branch integration/sample at main."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.projects / "sample")
        self.given_declared(None, project="keeper")
        self.git(self.main, "branch", PROJECT_BRANCH, "main")

    def test_accept__refused_onto_mismatch_when_a_standalone_sessions_line_names_a_branch(self):
        """PB-A16 --onto=integration/sample for a standalone session is refused onto-mismatch — a session no project declares for lands wherever its line says (D10, Q10)."""
        self.assert_refused("onto-mismatch", f"--onto={PROJECT_BRANCH}")

    def test_accept__a_standalone_session_with_no_onto_lands_on_main_as_today(self):
        """PB-A17 with no --onto, the standalone session lands one commit on main and says `tree-identical: yes` — a session in no project folder is refused for want of a declaration (D10; U1 rule 11)."""
        old_main = self.rev("main")

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on("main", old_main)
        self.assertTrue(any(line.startswith("tree-identical: yes") for line in out.splitlines()), out)


class AsTodayEdgeTests(DeclaredBaseCase):
    """PB-A22, PB-A23 · a project with no declared base, accepted with no --onto, lands on the checked-out branch on two spellings the
    fixture's resolved paths hide: a session folder named through a link, and a tag named like the checked-out branch."""

    def test_accept__a_session_folder_named_through_a_linked_root_is_accepted_as_today(self):
        """PB-A22 the session folder spelled through a link to the sessions root, no declaration, no --onto: exit 0 and main one commit ahead — the declaration's reader refuses the link and the accept is refused onto-mismatch (U1 rule 11; gate F1)."""
        linked = self.root / "linked-sessions"
        linked.symlink_to(self.dir.parent)
        old_main = self.rev("main")
        self.dir = linked / self.dir.name

        code, _, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on("main", old_main)

    def test_accept__a_tag_named_like_the_checked_out_branch_is_accepted_as_today(self):
        """PB-A23 a tag `main` beside the checked-out branch main, no declaration, no --onto: exit 0 and the branch main one commit ahead — `symbolic-ref --short` prints heads/main, and the target is read as a branch that does not exist (U1 rule 11; gate F2)."""
        self.git(self.main, "tag", "main", "main")
        old_main = self.rev("main")

        code, _, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on("main", old_main)


class RunJsonProjectTests(DeclaredBaseCase):
    """PB-A18, PB-A19 · the session's project is run.json.project when that is a non-empty string: the folder's group
    `sample` declares integration/sample, run.json names `other`, which declares team-a/epic_1; both branches at main."""

    def setUp(self):
        super().setUp()
        self.git(self.main, "branch", PROJECT_BRANCH, "main")
        self.git(self.main, "branch", "team-a/epic_1", "main")
        self.given_declared(PROJECT_BRANCH)
        self.given_declared("team-a/epic_1", project="other")
        self.given_run_project("other")

    def test_accept__run_json_project_picks_the_declaration_and_the_line_lands_there(self):
        """PB-A18 --onto=team-a/epic_1 is accepted, team-a/epic_1 gains one commit on its old id, and integration/sample keeps its id — the folder's group overrides run.json's project, and the line naming that project's branch is refused (U1 rule 10; D11)."""
        old_epic, old_project = self.rev("team-a/epic_1"), self.rev(PROJECT_BRANCH)

        code, _, err = self.accept("--onto=team-a/epic_1")

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on("team-a/epic_1", old_epic)
        self.assertEqual(self.rev(PROJECT_BRANCH), old_project)

    def test_accept__run_json_project_over_the_folder_group_refuses_the_groups_branch(self):
        """PB-A19 --onto=integration/sample, the folder group's declaration, is refused onto-mismatch — two readers of a session's project disagree, and the line is compared with the wrong declaration (U1 rule 10; D11)."""
        self.assert_refused("onto-mismatch", f"--onto={PROJECT_BRANCH}")



# ------------------------------------------------------------------ the target named wherever it is held (PB-A24 on)

# `main` used as a word: not inside a longer name or a path segment, and not `main clone`, the checkout's name.
MAIN_WORD = re.compile(r"(?<![\w.-])main(?![\w.-]| clone)")
FOLLOW_UP = "follow-up build"
NEWS_SUBJECT = "news: a commit on the project branch the session never saw"
HOLDER = "sample-project"


def lines_naming_main(text: str, root: Path) -> list:
    """The lines of `text` that use `main` as a word, once the scratch root's path is taken out of them."""
    return [line for line in text.splitlines() if MAIN_WORD.search(line.replace(str(root), "<root>"))]


class TargetCase(DeclaredBaseCase):
    """The helpers the target's holders need: a project branch moved by hand, a linked worktree holding it, a git that
    moves it as another process would, and the lines a refusal or an accept prints."""

    def given_project_branch(self):
        """ProjectBranchCase's fixture, for a case that cannot inherit it: integration/sample one commit (PROJECT.md) past
        main, the session's branch rebased onto it, main one commit (CHANGELOG.md) past the cut on its own, and the
        project declaring integration/sample. Returns the cut."""
        cut = self.rev("main")
        self.git(self.main, "switch", "-q", "-c", PROJECT_BRANCH)
        self.commit(self.main, "PROJECT.md", "project: the sample project's first commit")
        self.git(self.main, "switch", "-q", "main")
        self.git(self.worktree, "rebase", "-q", PROJECT_BRANCH)
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit on main the project branch never saw")
        self.given_session(phase="done")
        self.given_declared(PROJECT_BRANCH)
        return cut

    def given_project_branch_commit(self, name, subject):
        """One commit on integration/sample writing `name`, made while nothing holds it; returns the branch's new id."""
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)
        self.commit(self.main, name, subject)
        self.git(self.main, "switch", "-q", "main")
        return self.rev(PROJECT_BRANCH)

    def given_holder(self):
        """A linked worktree of the main clone, <root>/sample-project, with integration/sample checked out."""
        self.holder = self.root / HOLDER
        self.git(self.main, "worktree", "add", "-q", str(self.holder), PROJECT_BRANCH)
        return self.holder

    def given_target_moves_before_the_write(self, branch=PROJECT_BRANCH):
        """The first `update-ref` accept.sh runs first moves `branch` to a child of its id, as another process would
        between accept's read and its write; returns that child."""
        old = self.rev(branch)
        other = self.git(self.main, "commit-tree", f"{old}^{{tree}}", "-p", old, "-m", "project: a commit another process made")
        mark = self.root / "move-once"
        mark.write_text("")
        (self.root / "bin" / "git").write_text(RECORDING_GIT.replace(f"exec {REAL_GIT}", f"""case " $* " in
  *" update-ref "*) if [ -f {shlex.quote(str(mark))} ]; then
    rm -f {shlex.quote(str(mark))}
    {REAL_GIT} -C {shlex.quote(str(self.main))} update-ref refs/heads/{branch} {other}
  fi ;;
esac
exec {REAL_GIT}"""))
        return other

    def files(self, where):
        """The names in the checkout `where`, but its .git."""
        return sorted(p.name for p in Path(where).iterdir() if p.name != ".git")

    def refusal_line(self, err, name):
        """The one stderr line carrying `refused: <name>: `."""
        lines = [line for line in err.splitlines() if f"refused: {name}: " in line]
        self.assertEqual(len(lines), 1, err)
        return lines[0]


class MainTargetOutputTests(TargetCase):
    """PB-A24 to PB-A26 · on a target called main with no --onto, the lines that name it are exactly those below, and
    no other line names it (U2 rule 5); and an unmoved accept prints `recorded:`."""

    def test_accept__an_unmoved_accept_on_main_names_main_only_in_todays_two_lines(self):
        """PB-A24 the lines naming main are exactly `integrated: <squash> on main in <main clone>` and `tree-identical: yes (main has <tree>, the tree of <branch> at <tip>)`, and none on stderr — renaming the target in the output changes every accept onto main (U2 rule 5)."""
        tip = self.branch_tip()
        tip_tree = self.git(self.main, "rev-parse", f"{tip}^{{tree}}")

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        squash = self.rev("main")
        self.assertEqual(lines_naming_main(out, self.root),
                         [f"integrated: {squash} on main in {self.main}",
                          f"tree-identical: yes (main has {tip_tree}, the tree of {BRANCH} at {tip})"])
        self.assertEqual(lines_naming_main(err, self.root), [])

    def test_accept__an_unmoved_session_accept_prints_the_path_it_recorded(self):
        """PB-A25 an unmoved session accept prints the line `recorded: <unit folder>/ACCEPTED.json` — the Owner is not told where the accept record went (U2 rule 11; D22)."""
        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertIn(f"recorded: {self.unit_folder / 'ACCEPTED.json'}", out.splitlines())

    def test_accept__main_dirty_on_main_reads_as_today(self):
        """PB-A26 an untracked file in the main clone, holding main, is refused with the line `... main fast-forwards only over a clean tree` — the refusal text changes for a project with no declaration (U2 rule 5)."""
        (self.main / "draft.txt").write_text("a draft the Owner keeps in the main clone\n")

        err = self.assert_refused("main-dirty")

        self.assertEqual(self.refusal_line(err, "main-dirty"),
                         f"refused: main-dirty: {self.main} has uncommitted or untracked files: main fast-forwards only over a clean tree")


class MainMovedOutputTests(TargetCase):
    """PB-A27 to PB-A30 · main moved by CHANGELOG.md after the cut, no --onto: the moved accept's lines that name the
    target are exactly those below (U2 rule 5)."""

    def setUp(self):
        super().setUp()
        self.cut = self.rev("main")
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the session never saw")

    def test_accept__a_moved_accept_on_main_names_main_only_in_todays_two_lines(self):
        """PB-A27 with no record, the lines naming main are exactly `integrated: <squash> on main in <main clone>` and `main moved: 1 commit since <cut>` — a moved accept onto main prints other words (U2 rule 5)."""
        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(lines_naming_main(out, self.root),
                         [f"integrated: {self.rev('main')} on main in {self.main}", f"main moved: 1 commit since {self.cut}"])
        self.assertEqual(lines_naming_main(err, self.root), [])

    def test_accept__a_moved_accept_on_main_with_no_record_prints_todays_not_gated_line(self):
        """PB-A28 with no record, the gated line is exactly `gated: NO: no record at <unit folder>/MERGED-TREE.json names the tree that landed with every gate passing; the merge was not gated` — the not-gated line on main prints other words (U2 rule 5)."""
        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.the_gated_line(out, err),
                         f"gated: NO: no record at {self.unit_folder / 'MERGED-TREE.json'} names the tree that landed with every "
                         f"gate passing; the merge was not gated")

    def test_accept__a_gated_accept_on_main_prints_todays_gated_line(self):
        """PB-A29 with the gated record, the gated line is exactly `gated: yes: <path> says every gate it lists passed on the tree that landed, onto main at its id before the accept, from the tip accepted` — the gated line on main prints other words (U2 rule 5)."""
        path = self.given_merged_tree_record(self.gated_record())

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.the_gated_line(out, err),
                         f"gated: yes: {path} says every gate it lists passed on the tree that landed, onto main at its id "
                         f"before the accept, from the tip accepted")

    def test_accept__a_different_patch_id_on_main_reads_as_today(self):
        """PB-A30 main making the session's title.txt edit identically prints exactly `patch-id: DIFFERENT (main <id>, <branch> <id>): read git show <squash> against the branch` — the differing patch-id line on main prints other words (U2 rule 5)."""
        self.commit(self.main, "title.txt", FIRST_SUBJECT)

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        squash = self.rev("main")
        lines = [line for line in out.splitlines() if line.startswith("patch-id:")]
        self.assertEqual(len(lines), 1, out)
        self.assertRegex(lines[0], rf"^patch-id: DIFFERENT \(main [0-9a-f]{{40}}, {re.escape(BRANCH)} [0-9a-f]{{40}}\): "
                                   rf"read git show {squash} against the branch$")


class SessionConflictNextStepTests(TargetCase):
    """PB-A31 · the session form's conflict refusal on main names the follow-up build cut from the target, and tells the
    finished session nothing about a rebase (U2 rule 12; D19)."""

    def test_accept__a_conflict_on_main_names_a_follow_up_build_cut_from_main_and_no_rebase(self):
        """PB-A31 main adding list.txt with its own text is refused range-conflicts, nothing written, and the line names a follow-up build cut from main and says nothing of a rebase — the Owner is told to rebase a finished session, which no transition allows (U2 rule 12; D19; assumed Q3, Q4)."""
        self.commit(self.main, CONFLICTING, "list: main's own list")

        err = self.assert_refused("range-conflicts")

        line = self.refusal_line(err, "range-conflicts")
        self.assertIn(FOLLOW_UP, line)
        self.assertIn("cut from main", line)
        self.assertNotRegex(line, r"(?i)rebase")


class ProjectBranchOutputTests(ProjectBranchCase, TargetCase):
    """PB-A32 to PB-A34 · an unmoved accept onto integration/sample, which nothing holds: the lines name the branch, no
    line names main, and the accept record says where it landed."""

    def test_accept__an_unmoved_accept_onto_the_project_branch_names_it_in_both_lines(self):
        """PB-A32 the output carries `integrated: <squash> on integration/sample in <main clone>` and `tree-identical: yes (integration/sample has <tree>, the tree of <branch> at <tip>)` — the Owner reads a landing on main (U2 rule 5; D14)."""
        tip = self.branch_tip()
        tip_tree = self.git(self.main, "rev-parse", f"{tip}^{{tree}}")

        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertIn(f"integrated: {self.rev(PROJECT_BRANCH)} on {PROJECT_BRANCH} in {self.main}", lines)
        self.assertIn(f"tree-identical: yes ({PROJECT_BRANCH} has {tip_tree}, the tree of {BRANCH} at {tip})", lines)

    def test_accept__an_unmoved_accept_onto_the_project_branch_names_main_in_no_line(self):
        """PB-A33 no line of stdout or stderr uses main as a word, but for `main clone` — a line still names main as the target (U2 rule 5; D14; assumed Q2)."""
        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(lines_naming_main(out + err, self.root), [])

    def test_accept__an_accept_onto_the_project_branch_records_the_branch(self):
        """PB-A34 ACCEPTED.json holds sha, at, tip, onto, moved, gated and branch `integration/sample`, with sha its new id and onto its old one — the roster and the dashboard cannot say where the unit landed (U2 rule 6; D15)."""
        old = self.rev(PROJECT_BRANCH)

        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        record = self.accepted_record()
        self.assertEqual(sorted(record), ["at", "branch", "gated", "moved", "onto", "sha", "tip"])
        self.assertEqual((record.get("branch"), record["sha"], record["onto"], record["moved"]),
                         (PROJECT_BRANCH, self.rev(PROJECT_BRANCH), old, False))


class ProjectBranchMovedOutputTests(ProjectBranchCase, TargetCase):
    """PB-A35 to PB-A40 · integration/sample gained NEWS.md after the session was rebased onto it, and nothing holds it:
    the merging accept's lines name integration/sample, and none names main."""

    def setUp(self):
        super().setUp()
        self.cut = self.rev(PROJECT_BRANCH)
        self.moved = self.given_project_branch_commit("NEWS.md", NEWS_SUBJECT)

    def project_record(self):
        """The gated record for this accept: the test's own merge-tree of integration/sample and the tip, its id, the tip."""
        merged = self.git(self.main, "merge-tree", "--write-tree", "--no-messages", PROJECT_BRANCH, BRANCH).splitlines()[0]
        return self.gated_record(tree=merged, onto=self.moved)

    def test_accept__a_moved_project_branch_says_how_far_it_moved_by_its_name(self):
        """PB-A35 the output carries `integration/sample moved: 1 commit since <cut>` — the Owner reads `main moved` for a branch main never was (U2 rule 5's example; D14)."""
        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertIn(f"{PROJECT_BRANCH} moved: 1 commit since {self.cut}", out.splitlines())

    def test_accept__a_moved_project_branch_accept_names_main_in_no_line(self):
        """PB-A36 no line of stdout or stderr uses main as a word, but for `main clone` — `main moved:` survives on a project branch (U2 rule 5: "no line of that accept uses `main` as the name of the target"; assumed Q2)."""
        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(lines_naming_main(out + err, self.root), [])

    def test_accept__a_moved_project_branch_prints_the_patch_id_line(self):
        """PB-A37 the output carries one `patch-id: same` line — the merging accept onto a project branch says nothing of whether the landed diff is the reviewed one (U2 rule 5's example)."""
        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(len([line for line in out.splitlines() if line.startswith("patch-id: same")]), 1, out)

    def test_accept__a_gated_record_onto_the_project_branch_prints_a_gated_line_naming_it(self):
        """PB-A38 a gated record for integration/sample's id and the merged tree prints one `gated: yes` line saying `onto integration/sample at its id before the accept` — the gated line names main, or reads not gated (U2 rule 5's example; D14; assumed Q1)."""
        self.given_merged_tree_record(self.project_record())

        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        line = self.the_gated_line(out, err)
        self.assertTrue(line.startswith("gated: yes"), line)
        self.assertIn(f"onto {PROJECT_BRANCH} at its id before the accept", line)

    def test_accept__a_different_patch_id_on_the_project_branch_names_it(self):
        """PB-A39 integration/sample making the session's title.txt edit identically prints `patch-id: DIFFERENT (integration/sample <id>, <branch> <id>): ...` — the line names main as the branch the squash's diff was read against (U2 rule 5; D14)."""
        self.given_project_branch_commit("title.txt", FIRST_SUBJECT)

        code, out, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        lines = [line for line in out.splitlines() if line.startswith("patch-id:")]
        self.assertEqual(len(lines), 1, out)
        self.assertRegex(lines[0], rf"^patch-id: DIFFERENT \({re.escape(PROJECT_BRANCH)} [0-9a-f]{{40}}, {re.escape(BRANCH)} "
                                   rf"[0-9a-f]{{40}}\): ")

    def test_accept__a_moved_project_branch_records_the_branch_and_its_moved_id(self):
        """PB-A40 ACCEPTED.json holds branch `integration/sample`, onto its moved id, moved true, gated false — the record names main, or the cut, as the target (U2 rule 6; D15)."""
        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        record = self.accepted_record()
        self.assertEqual((record.get("branch"), record["onto"], record["moved"], record["gated"]), (PROJECT_BRANCH, self.moved, True, False))


class ProjectBranchConflictTests(ProjectBranchCase, TargetCase):
    """PB-A41 · integration/sample gained its own list.txt after the session was rebased onto it."""

    def test_accept__a_conflict_on_the_project_branch_names_a_follow_up_build_cut_from_it_and_no_rebase(self):
        """PB-A41 accept --onto=integration/sample is refused range-conflicts, nothing written, and the line names integration/sample, a follow-up build cut from integration/sample, and no rebase — the Owner is told to rebase a finished session (U2 rule 12; D19; D14; assumed Q4)."""
        self.given_project_branch_commit(CONFLICTING, "list: the project's own list")

        err = self.assert_refused("range-conflicts", f"--onto={PROJECT_BRANCH}")

        line = self.refusal_line(err, "range-conflicts")
        self.assertIn(FOLLOW_UP, line)
        self.assertIn(f"cut from {PROJECT_BRANCH}", line)
        self.assertNotRegex(line, r"(?i)rebase")


class MainCloneHolderTests(ProjectBranchCase, TargetCase):
    """PB-A42 to PB-A45 · the main clone has integration/sample checked out: it lands through the main clone's
    clean check and a fast-forward there (U2 rule 2; D13)."""

    def setUp(self):
        super().setUp()
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)

    def test_accept__onto_a_branch_the_main_clone_holds_lands_there_and_its_files_are_the_landed_tree(self):
        """PB-A42 --onto=integration/sample: one commit on its old id, the main clone still on it at the new id with a clean status and the landed tree's files, main unchanged — the main clone's HEAD moves under its files, or main moves (U2 rule 2)."""
        old, old_main = self.rev(PROJECT_BRANCH), self.rev("main")

        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        new = self.assert_one_commit_on(PROJECT_BRANCH, old)
        self.assertEqual(self.git(self.main, "symbolic-ref", "HEAD"), f"refs/heads/{PROJECT_BRANCH}")
        self.assertEqual(self.git(self.main, "rev-parse", "HEAD"), new)
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")
        self.assertEqual(self.files(self.main), ["PROJECT.md", "README.md", "list.txt", "title.txt"])
        self.assertEqual(self.rev("main"), old_main)

    def test_accept__onto_a_branch_the_main_clone_holds_is_refused_main_dirty_over_an_untracked_file(self):
        """PB-A43 an untracked draft.txt in the main clone, which holds the target, is refused main-dirty with nothing changed — a fast-forward runs over the Owner's files (U2 rule 2)."""
        (self.main / "draft.txt").write_text("a draft the Owner keeps in the main clone\n")

        self.assert_refused("main-dirty", f"--onto={PROJECT_BRANCH}")

    def test_accept__main_dirty_on_a_held_project_branch_names_the_branch(self):
        """PB-A44 that refusal's line is `refused: main-dirty: <main clone> has uncommitted or untracked files: integration/sample fast-forwards only over a clean tree` — the refusal names main for a branch main is not (U2 rule 5; D14: "the refusal texts name the branch")."""
        (self.main / "draft.txt").write_text("a draft the Owner keeps in the main clone\n")

        err = self.assert_refused("main-dirty", f"--onto={PROJECT_BRANCH}")

        self.assertEqual(self.refusal_line(err, "main-dirty"),
                         f"refused: main-dirty: {self.main} has uncommitted or untracked files: {PROJECT_BRANCH} fast-forwards "
                         f"only over a clean tree")



class LinkedHolderTests(ProjectBranchCase, TargetCase):
    """PB-A46 to PB-A53 · a linked worktree of the main clone, <root>/sample-project, holds integration/sample: the accept
    lands there, after that worktree passes owner_git.py worktree and is clean (U2 rule 3; D13)."""

    def setUp(self):
        super().setUp()
        self.given_holder()

    def holder_state(self):
        """What a refusal must leave alone in the holder: its HEAD, its status and PROJECT.md's bytes."""
        return (self.git(self.holder, "rev-parse", "HEAD"), self.git(self.holder, "status", "--porcelain"),
                (self.holder / "PROJECT.md").read_bytes())

    def test_accept__onto_a_branch_a_linked_worktree_holds_lands_one_commit_there(self):
        """PB-A46 exit 0; integration/sample one commit past its old id; the holder still on it, its HEAD the new id — accept dies on a held branch, or moves its HEAD without its files (U2 rule 3)."""
        old = self.rev(PROJECT_BRANCH)

        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        new = self.assert_one_commit_on(PROJECT_BRANCH, old)
        self.assertEqual(self.git(self.holder, "symbolic-ref", "HEAD"), f"refs/heads/{PROJECT_BRANCH}")
        self.assertEqual(self.git(self.holder, "rev-parse", "HEAD"), new)

    def test_accept__the_holders_files_are_the_landed_tree_and_its_status_is_empty(self):
        """PB-A47 the holder's files are PROJECT.md, README.md, list.txt and title.txt, and `git status --porcelain` there prints nothing — update-ref moved the branch under the holder, which now shows the session's work as staged deletions (U2 rule 3; D13's measurement)."""
        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(self.files(self.holder), ["PROJECT.md", "README.md", "list.txt", "title.txt"])
        self.assertEqual(self.git(self.holder, "status", "--porcelain"), "")

    def test_accept__onto_a_held_branch_leaves_main_and_the_main_clone_alone(self):
        """PB-A48 main keeps its id; the main clone stays on main, clean, with CHANGELOG.md and README.md — the landing runs in the main clone (U2 rule 3; the invariant "the base ref's id does not change")."""
        old_main = self.rev("main")

        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(self.rev("main"), old_main)
        self.assertEqual(self.git(self.main, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")
        self.assertEqual(self.files(self.main), ["CHANGELOG.md", "README.md"])

    def test_accept__an_uncommitted_edit_in_the_holder_is_refused_onto_dirty_and_kept(self):
        """PB-A49 PROJECT.md edited and not committed in the holder is refused onto-dirty, nothing changed, the holder's edit kept — the fast-forward runs over work in the other checkout (U2 rule 3)."""
        (self.holder / "PROJECT.md").write_text("an edit nobody committed\n")
        before = self.holder_state()

        self.assert_refused("onto-dirty", f"--onto={PROJECT_BRANCH}")

        self.assertEqual(self.holder_state(), before)

    def test_accept__an_untracked_file_in_the_holder_is_refused_onto_dirty_and_kept(self):
        """PB-A50 an untracked draft.txt in the holder is refused onto-dirty, nothing changed, the draft kept — the landed tree is checked out over a file the accept never looked at (U2 rule 3)."""
        (self.holder / "draft.txt").write_text("a draft in the project checkout\n")
        before = self.holder_state()

        self.assert_refused("onto-dirty", f"--onto={PROJECT_BRANCH}")

        self.assertEqual(self.holder_state(), before)
        self.assertTrue((self.holder / "draft.txt").is_file())

    def test_accept__onto_dirty_names_the_holder_and_the_branch(self):
        """PB-A51 the onto-dirty line names the holder's path and integration/sample — the Owner cannot tell which checkout to clean (D14: "the refusal texts name the branch"; assumed Q6)."""
        (self.holder / "draft.txt").write_text("a draft in the project checkout\n")

        err = self.assert_refused("onto-dirty", f"--onto={PROJECT_BRANCH}")

        line = self.refusal_line(err, "onto-dirty")
        self.assertIn(str(self.holder), line)
        self.assertIn(PROJECT_BRANCH, line)

    def test_accept__a_holder_whose_git_file_names_another_repository_is_refused_as_the_worktree_check_refuses(self):
        """PB-A52 the holder's .git pointing into another clone is refused worktree-foreign-gitdir, nothing changed, and that clone's main does not move — git runs as the Owner in a checkout whose config another repository holds (U2 rule 3: "refuses as that check does")."""
        decoy = self.root / "decoy"
        decoy.mkdir()
        self.git(decoy, "init", "-q", "-b", "main")
        self.git(decoy, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "decoy")
        self.git(decoy, "worktree", "add", "-q", "-b", PROJECT_BRANCH, str(self.root / "decoy-wt"), "main")
        decoy_main = self.git(decoy, "rev-parse", "main")
        (self.holder / ".git").write_text((self.root / "decoy-wt" / ".git").read_text())

        self.assert_refused("worktree-foreign-gitdir", f"--onto={PROJECT_BRANCH}")

        self.assertEqual(self.git(decoy, "rev-parse", "main"), decoy_main)

    def test_accept__an_untracked_file_in_the_main_clone_does_not_refuse_a_linked_holders_accept(self):
        """PB-A53 an untracked draft.txt in the main clone, which does not hold the target: exit 0, the branch one commit ahead, the draft kept — the Owner must clean a checkout the accept never touches (D13; assumed Q5)."""
        (self.main / "draft.txt").write_text("a draft the Owner keeps in the main clone\n")
        old = self.rev(PROJECT_BRANCH)

        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on(PROJECT_BRANCH, old)
        self.assertTrue((self.main / "draft.txt").is_file())


class ConcurrentMoveTests(ProjectBranchCase, TargetCase):
    """PB-A54, PB-A55 · nothing holds integration/sample, and another process moves it between accept's read of its id
    and accept's write (U2 rule 4; D13)."""

    def setUp(self):
        super().setUp()
        self.other = self.given_target_moves_before_the_write()

    def test_accept__a_target_moved_between_read_and_write_keeps_the_other_processs_commit(self):
        """PB-A54 the accept ends nonzero and integration/sample is at the other process's commit — update-ref without the old id overwrites a commit made meanwhile (U2 rule 4)."""
        code, _, err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertNotEqual(code, 0, err)
        self.assertEqual(self.rev(PROJECT_BRANCH), self.other)

    def test_accept__a_target_moved_between_read_and_write_records_nothing_as_accepted(self):
        """PB-A55 run.json has no accepted and the unit folder no ACCEPTED.json — the session reads accepted on a commit no branch holds (U2 rule 4: "nothing is recorded as accepted")."""
        self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertIsNone(self.run_json().get("accepted"))
        self.assertFalse((self.unit_folder / "ACCEPTED.json").exists())


class DirectMainOutputTests(DirectCase, TargetCase):
    """PB-A56 to PB-A59 · --direct on main with no --onto: the lines that name the target are exactly those below
    (U2 rules 5 and 12)."""

    def test_direct__an_unmoved_accept_on_main_names_main_only_in_todays_two_lines(self):
        """PB-A56 the lines naming main are exactly `integrated: <squash> on main in <main clone>` and `main at the base: <squash> carries the tree of <branch> at <tip>` — a direct accept onto main prints other words (U2 rule 5)."""
        code, out, err = self.direct()

        self.assertEqual(code, 0, err)
        squash = self.rev("main")
        self.assertEqual(lines_naming_main(out, self.root),
                         [f"integrated: {squash} on main in {self.main}", f"main at the base: {squash} carries the tree of {BRANCH} at {self.tip}"])
        self.assertEqual(lines_naming_main(err, self.root), [])

    def test_direct__a_moved_accept_on_main_names_main_only_in_todays_two_lines(self):
        """PB-A57 main moved by CHANGELOG.md: the lines naming main are exactly the integrated line and `main moved: 1 commit since <base>` — a direct moved accept onto main prints other words (U2 rule 5)."""
        self.given_main_moved()

        code, out, err = self.direct()

        self.assertEqual(code, 0, err)
        self.assertEqual(lines_naming_main(out, self.root),
                         [f"integrated: {self.rev('main')} on main in {self.main}", f"main moved: 1 commit since {self.base}"])
        self.assertEqual(lines_naming_main(err, self.root), [])



class DirectProjectBranchCase(DirectCase, TargetCase):
    """A direct build cut from integration/sample: TargetCase's project fixture, --base the project branch's tip, the
    build's branch rebased onto it, main one commit (CHANGELOG.md) past the cut on its own, nothing holding
    integration/sample, and projects/sample, the build's <project_dir>, declaring it."""

    def setUp(self):
        super().setUp()
        self.cut = self.given_project_branch()
        self.base = self.rev(PROJECT_BRANCH)
        self.tip = self.branch_tip()


class DirectProjectBranchAcceptTests(DirectProjectBranchCase):
    """PB-A60 to PB-A64 · `--direct --onto=integration/sample` lands the build on the project branch (U2 rule 1)."""

    def setUp(self):
        super().setUp()
        self.old_main = self.rev("main")
        self.code, self.out, self.err = self.direct(f"--onto={PROJECT_BRANCH}")

    def test_direct__onto_the_project_branch_lands_one_commit_with_the_tips_tree_on_its_old_id(self):
        """PB-A60 integration/sample gains one commit parented on the base, its old id, with the tip's tree — the build lands on main, or replays the project's commits (U2 rule 1 with U1 rule 6)."""
        self.assertEqual(self.code, 0, self.err)
        new = self.assert_one_commit_on(PROJECT_BRANCH, self.base)
        self.assertEqual(self.git(self.main, "rev-parse", f"{new}^{{tree}}"), self.git(self.main, "rev-parse", f"{self.tip}^{{tree}}"))

    def test_direct__onto_the_project_branch_leaves_main_and_the_main_clone_alone(self):
        """PB-A61 main keeps its id; the main clone stays on main, clean, with CHANGELOG.md and README.md — a direct accept onto a project branch moves the base ref (U2 rule 1 with U1 rule 6)."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual(self.rev("main"), self.old_main)
        self.assertEqual(self.git(self.main, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")
        self.assertEqual(self.files(self.main), ["CHANGELOG.md", "README.md"])

    def test_direct__onto_the_project_branch_writes_the_record_naming_the_commit_and_the_branch(self):
        """PB-A62 prs/<slug>/ACCEPTED.json holds sha the branch's new id, branch integration/sample, base and onto the old id, tip, moved false, gated null — the dashboard verifies a commit main never gets (U2 rules 1 and 6)."""
        self.assertEqual(self.code, 0, self.err)
        record = self.record()
        self.assertEqual(sorted(record), ["at", "base", "branch", "gated", "moved", "onto", "sha", "tip"])
        self.assertEqual((record["sha"], record.get("branch"), record["base"], record["onto"], record["tip"], record["moved"], record["gated"]),
                         (self.rev(PROJECT_BRANCH), PROJECT_BRANCH, self.base, self.base, self.tip, False, None))

    def test_direct__onto_the_project_branch_says_it_is_at_the_base_by_its_name(self):
        """PB-A63 the output carries `integration/sample at the base: <squash> carries the tree of <branch> at <tip>` — the Owner reads `main at the base` for a landing on the project branch (U2 rule 1; D14; the friction entry)."""
        self.assertEqual(self.code, 0, self.err)
        self.assertIn(f"{PROJECT_BRANCH} at the base: {self.rev(PROJECT_BRANCH)} carries the tree of {BRANCH} at {self.tip}",
                      self.out.splitlines())

    def test_direct__onto_the_project_branch_names_main_in_no_line(self):
        """PB-A64 no line of stdout or stderr uses main as a word, but for `main clone` — a direct accept still names main as its target (U2 rule 5; assumed Q2)."""
        self.assertEqual(self.code, 0, self.err)
        self.assertEqual(lines_naming_main(self.out + self.err, self.root), [])


class DirectProjectBranchPreflightTests(DirectProjectBranchCase):
    """PB-A65 to PB-A70 · --direct holds --onto to the branch-name check, to an existing branch and to <project_dir>'s
    declaration, with nothing written on a refusal, and ignores the main clone's files on an unheld target (U2 rule 1
    with U1 rules 7 to 9)."""

    def test_direct__onto_an_unheld_project_branch_ignores_an_untracked_file_in_the_main_clone(self):
        """PB-A65 an untracked draft.txt in the main clone: exit 0, the branch one commit ahead, the draft kept — main-dirty refuses an accept that never touches the main clone (U2 rule 1 with U1 rule 7)."""
        (self.main / "draft.txt").write_text("a draft the Owner keeps in the main clone\n")

        code, _, err = self.direct(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assert_one_commit_on(PROJECT_BRANCH, self.base)
        self.assertTrue((self.main / "draft.txt").is_file())

    def test_direct__refused_onto_invalid_for_a_name_the_branch_name_check_refuses(self):
        """PB-A66 --onto= -x, a..b or x@{-1} is refused onto-invalid with nothing changed — a name git reads as a flag, a range or a reflog entry reaches git as the Owner (U2 rule 1 with U1 rule 8; D12)."""
        for value in ("-x", "a..b", "x@{-1}"):
            with self.subTest(onto=value):
                self.assert_direct_refused("onto-invalid", f"--onto={value}")

    def test_direct__refused_onto_missing_for_a_branch_no_repository_holds(self):
        """PB-A67 --onto=integration/missing is refused onto-missing with nothing changed — the direct accept makes the branch (U2 rule 1 with U1 rule 8)."""
        self.assert_direct_refused("onto-missing", "--onto=integration/missing")

    def test_direct__refused_onto_mismatch_when_the_declaring_projects_line_carries_no_onto(self):
        """PB-A68 --base the cut, which main and integration/sample share, and no --onto: refused onto-mismatch, nothing changed — a forgotten --onto lands the project's build on main (U2 rule 1 with U1 rule 9; D10)."""
        self.assert_direct_refused("onto-mismatch", base=self.cut)

    def test_direct__refused_onto_mismatch_when_the_line_names_main_over_the_declared_base(self):
        """PB-A69 --base the cut and --onto=main: refused onto-mismatch, nothing changed — a line naming the base ref lands a project's build there (U2 rule 1 with U1 rule 9)."""
        self.assert_direct_refused("onto-mismatch", "--onto=main", base=self.cut)

    def test_direct__refused_onto_mismatch_when_a_project_declaring_none_names_a_branch(self):
        """PB-A70 no declaration and --onto=integration/sample: refused onto-mismatch, nothing changed — a direct line lands on a branch its project never declared (U2 rule 1 with U1 rule 9; D10, U1's Q10)."""
        self.given_declared(None)

        self.assert_direct_refused("onto-mismatch", f"--onto={PROJECT_BRANCH}")


class DirectProjectBranchMovedTests(DirectProjectBranchCase):
    """PB-A71 to PB-A73 · --direct onto integration/sample past --base: its lines name the branch, a conflict keeps the
    direct form's own next step, and --base off the branch is refused naming it (U2 rules 5 and 12)."""

    def test_direct__a_moved_project_branch_says_how_far_it_moved_by_its_name(self):
        """PB-A71 integration/sample gained NEWS.md after --base: exit 0 and the output carries `integration/sample moved: 1 commit since <base>` — the Owner reads `main moved` (U2 rule 5; D14)."""
        self.given_project_branch_commit("NEWS.md", NEWS_SUBJECT)

        code, out, err = self.direct(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertIn(f"{PROJECT_BRANCH} moved: 1 commit since {self.base}", out.splitlines())

    def test_direct__a_conflict_on_the_project_branch_keeps_the_rebase_step_naming_it(self):
        """PB-A72 integration/sample gained its own list.txt: refused range-conflicts, nothing changed, the line saying `rebase <branch> onto integration/sample first` and naming no follow-up build — the direct form is told to start a build it already is (U2 rule 12; D19; D14)."""
        self.given_project_branch_commit(CONFLICTING, "list: the project's own list")

        err = self.assert_direct_refused("range-conflicts", f"--onto={PROJECT_BRANCH}")

        line = self.refusal_line(err, "range-conflicts")
        self.assertIn(f"rebase {BRANCH} onto {PROJECT_BRANCH} first", line)
        self.assertNotIn(FOLLOW_UP, line)

    def test_direct__base_not_on_the_project_branch_is_refused_base_not_on_main_naming_it(self):
        """PB-A73 --base the build's first commit, not on integration/sample: refused base-not-on-main with `--base <id> is not on integration/sample (<id>): ...` — the code is renamed, or the text names main (U2 rule 5; D14)."""
        first = self.git(self.main, "rev-parse", f"{BRANCH}~1")

        err = self.assert_direct_refused("base-not-on-main", f"--onto={PROJECT_BRANCH}", base=first)

        self.assertIn(f"--base {first} is not on {PROJECT_BRANCH} ({self.base})", self.refusal_line(err, "base-not-on-main"))


class DirectHolderTests(DirectProjectBranchCase):
    """PB-A74 to PB-A76 · --direct onto integration/sample where a linked worktree holds it, or where another process
    moves it between read and write (U2 rules 3 and 4, in the direct form: assumed Q7)."""

    def test_direct__onto_a_branch_a_linked_worktree_holds_lands_there_with_a_clean_status(self):
        """PB-A74 the holder <root>/sample-project: exit 0, its HEAD the new commit, its files the landed tree, its status empty — the direct form dies on a held branch, or moves it under its files (U2 rule 3; assumed Q7)."""
        self.given_holder()

        code, _, err = self.direct(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        new = self.assert_one_commit_on(PROJECT_BRANCH, self.base)
        self.assertEqual(self.git(self.holder, "rev-parse", "HEAD"), new)
        self.assertEqual(self.files(self.holder), ["PROJECT.md", "README.md", "list.txt", "title.txt"])
        self.assertEqual(self.git(self.holder, "status", "--porcelain"), "")

    def test_direct__an_untracked_file_in_the_holder_is_refused_onto_dirty(self):
        """PB-A75 an untracked draft.txt in the holder is refused onto-dirty, nothing changed — the direct form lands over the other checkout's files (U2 rule 3; assumed Q7)."""
        self.given_holder()
        (self.holder / "draft.txt").write_text("a draft in the project checkout\n")

        self.assert_direct_refused("onto-dirty", f"--onto={PROJECT_BRANCH}")

        self.assertTrue((self.holder / "draft.txt").is_file())

    def test_direct__a_target_moved_between_read_and_write_keeps_the_other_commit_and_records_nothing(self):
        """PB-A76 another process moving integration/sample just before the write: nonzero, the branch at its commit, no ACCEPTED.json — the direct form overwrites a commit made meanwhile (U2 rule 4; assumed Q7)."""
        other = self.given_target_moves_before_the_write()

        code, _, err = self.direct(f"--onto={PROJECT_BRANCH}")

        self.assertNotEqual(code, 0, err)
        self.assertEqual(self.rev(PROJECT_BRANCH), other)
        self.assertFalse((self.records / "ACCEPTED.json").exists())


# ------------------------------------------------------------------ the land: a project branch onto main (LD rows)

LAND_SLUG = "sample-land"
OWNER_GIT = HERE.parent.parent / "robowright" / "scripts" / "owner_git.py"
# Text planted in a merged-tree record: a refused land must print none of it.
GATE_MARKER = "STAND-IN-GATE-LINE"
LANDED_KEYS = ["at", "branch", "commits", "from", "gates", "moved", "onto", "sha", "shape", "tip"]
# What the session and the direct form print on a usage error, as a whole.
OTHER_FORMS_USAGE = (
    "accept: usage: accept.sh [-S|--sign] --tip <commit> --message <file> [--onto=<branch>] <session_dir>, or accept.sh "
    "--direct [-S|--sign] --base <commit> --tip <commit> --message <file> [--onto=<branch>] <project_dir> <slug>\n")


class LandCase(TargetCase):
    """A project branch ready to land: integration/sample two commits (PROJECT.md, NEWS.md) past main, declared by project
    `sample`, held by no checkout; main unmoved and checked out in the main clone; an empty prs/sample-land/ in the
    project folder. No gate record: each test that lands writes one."""

    def setUp(self):
        super().setUp()
        self.folder = self.projects / "sample"
        self.records = self.folder / "prs" / LAND_SLUG
        self.records.mkdir(parents=True)
        self.old_main = self.rev("main")
        self.git(self.main, "switch", "-q", "-c", PROJECT_BRANCH)
        self.commit(self.main, "PROJECT.md", "project: the sample project's first commit")
        self.commit(self.main, "NEWS.md", "news: the sample project's second commit")
        self.git(self.main, "switch", "-q", "main")
        self.given_declared(PROJECT_BRANCH)
        self.project_tip = self.rev(PROJECT_BRANCH)
        self.project_first = self.git(self.main, "rev-parse", f"{PROJECT_BRANCH}~1")

    # ------------------------------------------------------------ given

    def given_main_commit(self, name, subject):
        """One commit on main writing `name`; returns main's new id."""
        self.commit(self.main, name, subject)
        return self.rev("main")

    def given_main_conflicting(self):
        """main gains its own PROJECT.md, which the project branch wrote too."""
        return self.given_main_commit("PROJECT.md", "project: main's own text")

    def land_record(self, **values):
        """The merged-tree record a land run now takes: integration/sample merged onto main by the test's own git, main's
        id, the branch's tip, and passing gates `build` and `suite`; `values` replace any of them."""
        merged = self.git(self.main, "merge-tree", "--write-tree", "--no-messages", "main", PROJECT_BRANCH).splitlines()[0]
        return self.gated_record(**dict({"tree": merged, "onto": self.rev("main"), "tip": self.rev(PROJECT_BRANCH),
                                         "gates": [self.gate("build"), self.gate("suite")]}, **values))

    def given_no_land_record(self):
        path = self.records / "MERGED-TREE.json"
        if path.is_symlink() or path.exists():
            path.unlink()
        return path

    def given_land_record(self, value=None):
        """MERGED-TREE.json in prs/sample-land/, replacing whatever is there: `value`, or land_record() when None."""
        self.given_no_land_record()
        return self.given_merged_tree_record(self.land_record() if value is None else value, folder=self.records)

    # ------------------------------------------------------------ when

    def land_argv(self, *extra, **changed):
        """The land line's arguments: a squash of integration/sample onto main in the main clone, gates `build,suite`,
        with `extra` first. `changed` gives shape, repo, source (--from), onto, tip, gates or slug another value, and
        None leaves the option off. `message` is the text of the file --message names, written now; `message_at` is a
        path given as it is, with nothing written."""
        line = dict(shape="squash", repo=self.main, source=PROJECT_BRANCH, onto="main", tip=self.project_tip,
                    gates="build,suite", message=EDITED, message_at=None, slug=LAND_SLUG)
        self.assertEqual(set(changed) - set(line), set())
        line.update(changed)
        argv = list(extra)
        for option, key in (("land", "shape"), ("repo", "repo"), ("from", "source"), ("onto", "onto"), ("gates", "gates")):
            if line[key] is not None:
                argv.append(f"--{option}={line[key]}")
        if line["tip"] is not None:
            argv += ["--tip", line["tip"]]
        if line["message_at"] is not None:
            argv += ["--message", str(line["message_at"])]
        elif line["message"] is not None:
            path = self.records / "commit-message.txt"
            path.write_text(line["message"])
            argv += ["--message", str(path)]
        return argv + [str(self.folder), line["slug"]]

    def run_land(self, argv, script=ACCEPT):
        """`script` with `argv` from the scratch root; the test fails past 60 seconds."""
        done = subprocess.run(["bash", str(script), *argv], capture_output=True, text=True, env=self.accept_env(),
                              cwd=self.tmp.name, timeout=60)
        return done.returncode, done.stdout, done.stderr

    def land(self, *extra, **changed):
        return self.run_land(self.land_argv(*extra, **changed))

    # ------------------------------------------------------------ then

    def refs(self):
        """Every ref of the main clone and its id."""
        listed = self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in listed.splitlines())

    def project_files(self):
        """Every entry in the project folder, robowright.json among them: a file by its bytes, a link by its target, and
        anything else by its mode. Nothing is followed or waited on."""
        files = {}
        for path in sorted(self.folder.rglob("*")):
            name = str(path.relative_to(self.folder))
            if path.is_symlink():
                files[name] = ("link", os.readlink(path))
            elif path.is_file():
                files[name] = path.read_bytes()
            else:
                files[name] = path.lstat().st_mode
        return files

    def land_snapshot(self):
        """Everything a refused land must leave alone."""
        return (self.refs(), self.git(self.main, "symbolic-ref", "HEAD"), self.git(self.main, "status", "--porcelain"),
                self.project_files())

    def assert_land_refused(self, name, *extra, script=ACCEPT, **changed):
        """The land exits 2 with one `refused: ` line on stderr, its code `name`, and changes nothing. Returns that line
        and both streams together."""
        argv = self.land_argv(*extra, **changed)
        before = self.land_snapshot()
        code, out, err = self.run_land(argv, script=script)
        self.assertEqual(code, 2, err)
        refusals = [line for line in err.splitlines() if line.startswith("refused: ")]
        self.assertEqual([line.split(": ")[1] for line in refusals], [name], err)
        self.assertEqual(self.land_snapshot(), before)
        return refusals[0], out + err

    def assert_land_usage(self, argv):
        """The land exits 1 with the land's own usage line and nothing of the other forms', and changes nothing."""
        before = self.land_snapshot()
        code, _, err = self.run_land(argv)
        self.assertEqual(code, 1, err)
        lines = [line for line in err.splitlines() if "usage: accept.sh --land=squash|branch" in line]
        self.assertEqual(len(lines), 1, err)
        for word in ("--repo=", "--from=", "--onto=", "--tip", "--gates=", "--message", "<project_dir>", "<slug>"):
            self.assertIn(word, lines[0])
        self.assertNotIn("--direct", err)
        self.assertNotIn("<session_dir>", err)
        self.assertEqual(self.land_snapshot(), before)

    def assert_landed(self, code, err):
        """Exit 0, and main one commit past its id before the land; returns that commit."""
        self.assertEqual(code, 0, err)
        return self.assert_one_commit_on("main", self.old_main)

    def landed_record(self):
        return json.loads((self.records / "LANDED.json").read_text())

    def index_of(self, out, start):
        """Where stdout's one line starting `start` is."""
        found = [i for i, line in enumerate(out.splitlines()) if line.startswith(start)]
        self.assertEqual(len(found), 1, f"{start!r} in: {out}")
        return found[0]


class LandSquashTests(LandCase):
    """LD1 to LD3 · a gated squash puts one commit on main and moves nothing else."""

    def test_land__a_squash_on_an_unmoved_main_adds_one_commit_with_the_project_branchs_tree(self):
        """LD1 main gains one commit, its one parent main's old id, its tree the project branch tip's, its message the file's without its # line, and the project branch keeps its id — the land replays, drops or rewrites the project's work, or a note to the Owner reaches history."""
        self.given_land_record()

        code, _, err = self.land(message=PREPARED)

        new = self.assert_landed(code, err)
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, self.old_main])
        self.assertEqual(self.git(self.main, "rev-parse", f"{new}^{{tree}}"),
                         self.git(self.main, "rev-parse", f"{self.project_tip}^{{tree}}"))
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main"),
                         "notes: a prepared title message\n\nwritten to a file before the accept")
        self.assertEqual(self.rev(PROJECT_BRANCH), self.project_tip)

    def test_land__moves_only_main_and_the_main_clones_files_follow(self):
        """LD2 every ref but main keeps its id, none appears or goes, and the main clone, on main, holds the landed files with a clean status — the land moves or deletes another branch, or leaves the Owner's checkout showing the project's work as deleted."""
        self.given_land_record()
        before = self.refs()

        code, _, err = self.land()

        self.assertEqual(code, 0, err)
        after = self.refs()
        self.assertNotEqual(after.pop("refs/heads/main"), before.pop("refs/heads/main"))
        self.assertEqual(after, before)
        self.assertEqual(self.git(self.main, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(self.files(self.main), ["NEWS.md", "PROJECT.md", "README.md"])
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")

    def test_land__a_squash_on_a_moved_main_keeps_mains_file_and_adds_the_project_branchs_changes(self):
        """LD3 main gained CHANGELOG.md: the new commit's one parent is that main, its tree holds CHANGELOG.md, and it changes NEWS.md and PROJECT.md alone — the land carries the project branch's own tree and reverts what main gained."""
        moved = self.given_main_commit("CHANGELOG.md", "changelog: a commit the project branch never saw")
        self.given_land_record()

        code, _, err = self.land()

        self.assertEqual(code, 0, err)
        new = self.rev("main")
        self.assertEqual(self.git(self.main, "rev-list", "--parents", "-n", "1", new).split(), [new, moved])
        self.assertEqual(self.landed_names(), ["CHANGELOG.md", "NEWS.md", "PROJECT.md", "README.md"])
        self.assertEqual(self.git(self.main, "diff", "--name-only", moved, new).split(), ["NEWS.md", "PROJECT.md"])


class LandGateTests(LandCase):
    """LD4 to LD7 · a land goes on only over a record that names the landed tree, main's id and the tip, and holds
    exactly the line's gates, each passing."""

    def marked(self, name, verdict="pass", **extra):
        """A gate entry whose line holds the marker."""
        return self.gate(name, verdict, line=f"{GATE_MARKER} {name}", **extra)

    def test_land__refused_land_ungated_unless_the_record_gates_this_land(self):
        """LD4 with --gates=build,suite: no record, one for another tree, target or tip, a failed or not-run suite, a missing, extra or repeated gate are each refused land-ungated, nothing changed, none of the record's text printed — main takes a tree some gate never passed on."""
        build, suite = self.marked("build"), self.marked("suite")
        records = {
            "no record": None,
            "another tree": self.land_record(gates=[build, suite], tree=self.git(self.main, "rev-parse", "main^{tree}")),
            "another target id": self.land_record(gates=[build, suite], onto=self.project_first),
            "another tip": self.land_record(gates=[build, suite], tip=self.project_first),
            "suite failed": self.land_record(gates=[build, self.marked("suite", "fail")]),
            "suite not run": self.land_record(gates=[build, self.marked("suite", "not-run", reason=f"{GATE_MARKER} no device")]),
            "only build": self.land_record(gates=[build]),
            "sweep as well": self.land_record(gates=[build, suite, self.marked("sweep")]),
            "suite twice": self.land_record(gates=[build, suite, suite]),
        }
        for case, record in records.items():
            with self.subTest(record=case):
                if record is None:
                    self.given_no_land_record()
                else:
                    self.given_land_record(record)
                _, streams = self.assert_land_refused("land-ungated")
                self.assertNotIn(GATE_MARKER, streams)

    def test_land__refused_land_ungated_when_the_record_is_a_link_a_fifo_or_not_json(self):
        """LD5 a link to a good record, a FIFO and a record cut short are each refused land-ungated within the timeout, nothing changed, none of its text printed — a session points the check at a file elsewhere, or hangs the Owner's command."""
        good = json.dumps(self.land_record(gates=[self.marked("build"), self.marked("suite")]))
        elsewhere = self.root / "elsewhere.json"
        elsewhere.write_text(good + "\n")
        path = self.records / "MERGED-TREE.json"
        plants = {
            "a link": lambda: path.symlink_to(elsewhere),
            "a FIFO": lambda: os.mkfifo(path),
            "not JSON": lambda: path.write_text(good[:-1] + "\n"),
        }
        for case, plant in plants.items():
            with self.subTest(record=case):
                self.given_no_land_record()
                plant()
                _, streams = self.assert_land_refused("land-ungated")
                self.assertNotIn(GATE_MARKER, streams)

    def test_land__refused_land_ungated_on_a_moved_main_when_the_record_names_the_project_branchs_own_tree(self):
        """LD6 main gained CHANGELOG.md, and the record names the project branch tip's tree: refused land-ungated, nothing changed — gates run on the branch alone vouch for a merged tree nothing was run on."""
        self.given_main_commit("CHANGELOG.md", "changelog: a commit the project branch never saw")
        self.given_land_record(self.land_record(tree=self.git(self.main, "rev-parse", f"{PROJECT_BRANCH}^{{tree}}")))

        self.assert_land_refused("land-ungated")

    def test_land__lands_when_the_record_lists_the_lines_gates_in_another_order(self):
        """LD7 --gates=suite,build over a record listing build then suite lands, and LANDED.json's gates are suite, build — a good record is refused for its order, or the land record keeps the record's list and not the Owner's line."""
        self.given_land_record()

        code, _, err = self.land(gates="suite,build")

        self.assert_landed(code, err)
        self.assertEqual(self.landed_record()["gates"], ["suite", "build"])


class LandGateListTests(LandCase):
    """LD8, LD9 · the line's --gates is one to eight distinct gate names, held to that before anything is read."""

    def test_land__refused_gates_invalid_for_a_missing_or_misshapen_gate_list(self):
        """LD8 no --gates, an empty one, a repeated name, nine names, and names out of shape are each refused gates-invalid with no message file and no repository at --repo — the land goes on with no gate named, or a value never checked reaches a later step."""
        values = {
            "missing": None,
            "empty": "",
            "a repeated name": "build,build",
            "nine names": "g1,g2,g3,g4,g5,g6,g7,g8,g9",
            "a capital": "Build,suite",
            "an empty name": "build,,suite",
            "a trailing comma": "build,suite,",
            "a space": "build, suite",
            "a newline": "build\nsuite",
            "a flag": "--build",
            "41 characters": "a" * 41,
        }
        for case, value in values.items():
            with self.subTest(gates=case):
                self.assert_land_refused("gates-invalid", gates=value, repo=self.root / "no-repository",
                                         message_at=self.records / "no-message.txt")

    def test_land__takes_eight_gates_one_of_them_forty_characters_long(self):
        """LD9 eight distinct names, one of 40 characters, over a record holding them all, land — a project at the limit the gate record itself allows can never land."""
        names = ["g1", "g2", "g3", "g4", "g5", "g6", "g7", "a" * 40]
        self.given_land_record(self.land_record(gates=[self.gate(name) for name in names]))

        code, _, err = self.land(gates=",".join(names))

        self.assert_landed(code, err)


class LandConflictTests(LandCase):
    """LD10 · a conflict refuses, and its next step is the Owner's own git on the project branch."""

    def test_land__a_conflict_is_refused_naming_both_branches_and_where_to_resolve_it(self):
        """LD10 main with its own PROJECT.md: refused range-conflicts, nothing changed, the line naming both branches, that nothing landed and to resolve it, and neither a rebase nor a follow-up build (assumed Q1) — a half-merged main, or the Owner is sent to a step that does not fit a project branch."""
        self.given_main_conflicting()

        line, _ = self.assert_land_refused("range-conflicts")

        self.assertIn(PROJECT_BRANCH, line)
        self.assertRegex(line.replace(str(self.root), "<root>"), MAIN_WORD)
        self.assertRegex(line, r"(?i)\bnothing\b[^.;:]*\blanded\b")
        self.assertRegex(line, r"(?i)\bresolve")
        self.assertNotRegex(line, r"(?i)rebase")
        self.assertNotIn(FOLLOW_UP, line)


class LandDeclarationTests(LandCase):
    """LD11 · the project's declaration can stop a land and never redirect it. projects/keeper names the main clone too,
    so it stays configured whatever `sample`'s file becomes."""

    def test_land__refused_from_mismatch_unless_the_project_declares_the_lines_branch(self):
        """LD11 no declared base, another branch declared, a base out of shape, and a robowright.json that is a link are each refused from-mismatch, nothing changed, the line naming the project folder and the branch declared — a project's land takes a branch the project never declared, or follows an edit a session made."""
        self.given_declared(None, project="keeper")
        self.git(self.main, "branch", "release/sample", "main")
        self.given_land_record()
        settings = self.folder / "robowright.json"

        def linked():
            self.given_declared(PROJECT_BRANCH)
            settings.rename(self.root / "elsewhere.json")
            settings.symlink_to(self.root / "elsewhere.json")

        cases = (
            ("no base", lambda: self.given_declared(None), str(self.folder)),
            ("another branch", lambda: self.given_declared("release/sample"), "release/sample"),
            ("a base out of shape", lambda: self.given_declared("a..b"), str(self.folder)),
            ("a link", linked, str(self.folder)),
        )
        for case, declare, named in cases:
            with self.subTest(declared=case):
                declare()
                line, _ = self.assert_land_refused("from-mismatch")
                self.assertIn(str(self.folder), line)
                self.assertIn(named, line)


class LandLineTests(LandCase):
    """LD12 to LD15 · the shape has no default, and a line of another form is the land's own usage error."""

    def test_land__refused_land_shape_unless_the_line_names_squash_or_branch(self):
        """LD12 `--land=`, `--land=fast` and a bare `--land` are each refused land-shape, nothing changed, the line naming both shapes — the land picks a shape the Owner was never asked about."""
        self.given_land_record()
        for case, extra, shape in (("empty", (), ""), ("fast", (), "fast"), ("bare", ("--land",), None)):
            with self.subTest(land=case):
                line, _ = self.assert_land_refused("land-shape", *extra, shape=shape)
                self.assertRegex(line, r"\bsquash\b")
                self.assertRegex(line, r"\bbranch\b")

    def test_land__with_direct_or_base_is_the_lands_usage_error(self):
        """LD13 --land=squash with --direct before it, or with --base, exits 1 with the land's own usage line, nothing changed — one form's option is dropped and the other form runs."""
        self.given_land_record()
        for extra in (("--direct",), ("--base", self.old_main)):
            with self.subTest(option=extra[0]):
                self.assert_land_usage(self.land_argv(*extra))

    def test_land__without_repo_from_or_onto_is_the_lands_usage_error(self):
        """LD14 a line with no --repo, no --from or no --onto exits 1 with the land's own usage line, nothing changed — the land infers its clone, its source or its target from a checkout or a file."""
        self.given_land_record()
        for option in ("repo", "source", "onto"):
            with self.subTest(left_off=option):
                self.assert_land_usage(self.land_argv(**{option: None}))

    def test_land__with_one_or_three_positionals_is_the_lands_usage_error(self):
        """LD15 a line with no <slug>, or with a third positional, exits 1 with the land's own usage line, nothing changed (assumed Q2) — the land records under a name the Owner did not write, or drops a word of the line."""
        self.given_land_record()
        argv = self.land_argv()
        for case, line in (("no slug", argv[:-1]), ("three", [*argv, "another-land"])):
            with self.subTest(positionals=case):
                self.assert_land_usage(line)


class LandNamesTests(LandCase):
    """LD16 to LD20 · --from and --onto are held to the branch-name check, and each names a branch of the main clone."""

    def given_tag(self):
        """A tag release/sample in the main clone, and no branch of that name."""
        self.git(self.main, "tag", "release/sample", self.project_tip)

    def given_second_repository(self, branch):
        """<root>/sample-docs, configured beside the main clone through projects/keeper, with a branch `branch`."""
        other = self.root / "sample-docs"
        other.mkdir()
        self.git(other, "init", "-q", "-b", "main")
        self.git(other, "config", "user.name", "Sample Owner")
        self.git(other, "config", "user.email", "owner@example.invalid")
        self.commit(other, "README.md", "readme: the sample docs")
        self.git(other, "branch", branch)
        self.given_allowlisted(self.main, other)
        keeper = self.projects / "keeper"
        keeper.mkdir()
        (keeper / "robowright.json").write_text(json.dumps({"project": "keeper", "repos": [
            {"name": "sample-docs", "path": str(other), "origin": "git@example.invalid:sample-docs.git"}]}) + "\n")

    def test_land__refused_from_invalid_for_a_name_the_branch_name_check_refuses(self):
        """LD16 --from= -x, a..b, x@{-1} or empty (the empty one assumed Q3) is refused from-invalid, nothing changed, the line naming --from and not --onto — a name git reads as a flag, a range or a reflog entry reaches git, or the Owner fixes the wrong option."""
        for value in ("-x", "a..b", "x@{-1}", ""):
            with self.subTest(source=value):
                line, _ = self.assert_land_refused("from-invalid", source=value)
                self.assertIn("--from", line)
                self.assertNotIn("--onto", line)

    def test_land__refused_from_missing_for_a_declared_branch_the_main_clone_does_not_have(self):
        """LD17 a declared --from that names no branch, or that only a tag has, is refused from-missing, nothing changed — a tag's commit lands as if it were the project branch."""
        self.given_tag()
        for value in ("integration/missing", "release/sample"):
            with self.subTest(source=value):
                self.given_declared(value)
                self.assert_land_refused("from-missing", source=value)

    def test_land__refused_same_branch_when_from_is_onto(self):
        """LD18 --onto=integration/sample beside --from=integration/sample is refused same-branch, nothing changed — the Owner reads that there is nothing to land and not that the line is wrong."""
        self.assert_land_refused("same-branch", onto=PROJECT_BRANCH)

    def test_land__refused_onto_invalid_or_onto_missing_as_an_accept_is(self):
        """LD19 --onto= a..b, -x or empty is refused onto-invalid, and a name no branch has, or only a tag has, onto-missing, nothing changed — the land creates its target, or lands on a name git reads another way."""
        self.given_tag()
        for value, name in (("a..b", "onto-invalid"), ("-x", "onto-invalid"), ("", "onto-invalid"),
                            ("integration/missing", "onto-missing"), ("release/sample", "onto-missing")):
            with self.subTest(onto=value):
                self.assert_land_refused(name, onto=value)

    def test_land__refused_when_only_another_configured_repository_has_the_branch(self):
        """LD20 release/next is a branch of a second configured repository alone: --onto=release/next is refused onto-missing and a declared --from=release/next from-missing, nothing changed — the check asks any repository, and the land then dies or creates the branch in this one."""
        self.given_second_repository("release/next")
        with self.subTest(option="--onto"):
            self.assert_land_refused("onto-missing", onto="release/next")
        with self.subTest(option="--from"):
            self.given_declared("release/next")
            self.assert_land_refused("from-missing", source="release/next")


class LandSpellingTests(LandCase):
    """LD57 to LD60 · a branch is the one the line spells, letter case included, on a disk that takes two spellings for one
    file, and never another branch's second name."""

    def given_draft(self):
        """README.md edited and not committed in the main clone."""
        (self.main / "README.md").write_text("an edit the Owner has not committed\n")

    def assert_land_stops(self, **changed):
        """The land exits 1, its stderr naming the main clone, and changes nothing."""
        argv = self.land_argv(**changed)
        before = self.land_snapshot()
        code, _, err = self.run_land(argv)
        self.assertEqual(code, 1, err)
        self.assertIn(str(self.main), err)
        self.assertEqual(self.land_snapshot(), before)

    def test_land__refused_when_from_or_onto_is_a_branchs_name_in_another_letter_case(self):
        """LD57 --onto=Main, and a declared --from=Integration/Sample, over a record that gates the land and an edited README.md, are refused onto-missing and from-missing, nothing changed — main moves under the checkout that holds it, which then shows the project's work as deleted."""
        self.given_land_record()
        self.given_draft()
        with self.subTest(option="--onto"):
            self.assert_land_refused("onto-missing", onto="Main")
        with self.subTest(option="--from"):
            self.given_declared("Integration/Sample")
            self.assert_land_refused("from-missing", source="Integration/Sample")

    def test_land__stops_when_a_checkout_holds_the_target_under_another_letter_case(self):
        """LD58 the main clone's HEAD naming refs/heads/Main, which the disk reads as main: exit 1, the line naming that clone, nothing changed — the land finds no checkout holding main and moves it under this one."""
        self.git(self.main, "symbolic-ref", "HEAD", "refs/heads/Main")
        if subprocess.run(["git", "-C", str(self.main), "rev-parse", "--verify", "--quiet", "HEAD"], capture_output=True,
                          env=self.env()).returncode != 0:
            self.skipTest("this disk tells Main from main")
        self.given_land_record()

        self.assert_land_stops()

    def test_land__stops_when_a_checkout_holds_a_second_branch_that_differs_only_by_letter_case(self):
        """LD59 packed branches main and Main: with the main clone on Main and --onto=main, then on main with --onto=Main and an edited README.md, exit 1, nothing changed — the new id is written to the file both names read, under a checkout the land took for another branch's."""
        self.git(self.main, "pack-refs", "--all")
        self.git(self.main, "switch", "-q", "-c", "Main")
        self.git(self.main, "pack-refs", "--all")
        self.given_land_record()
        with self.subTest(onto="main"):
            self.assert_land_stops()
        self.git(self.main, "switch", "-q", "main")
        self.given_draft()
        with self.subTest(onto="Main"):
            self.assert_land_stops(onto="Main")

    def test_land__refused_onto_missing_for_a_symbolic_ref_to_a_branch(self):
        """LD60 refs/heads/trunk a symbolic ref to main, the main clone on main with an edited README.md: --onto=trunk is refused onto-missing, nothing changed — main moves through its second name, under the checkout that holds it and past the clean check."""
        self.git(self.main, "symbolic-ref", "refs/heads/trunk", "refs/heads/main")
        self.given_land_record()
        self.given_draft()

        self.assert_land_refused("onto-missing", onto="trunk")


class LandRepoTests(LandCase):
    """LD21, LD22 · --repo is the main clone of a configured repository."""

    def test_land__refused_repo_not_main_clone_for_a_linked_worktree(self):
        """LD21 --repo naming a linked worktree of the main clone is refused repo-not-main-clone, nothing changed — the land runs under a checkout a session can configure."""
        self.given_land_record()

        self.assert_land_refused("repo-not-main-clone", repo=self.worktree)

    def test_land__a_repository_nothing_configures_is_refused_by_owner_gits_own_line(self):
        """LD22 --repo naming a repository no configuration lists is refused worktree-unlisted, the line the one owner_git.py prints for that path, nothing changed — the land runs git in a repository the Owner never trusted."""
        stranger = self.root / "stranger"
        self.git(self.root, "clone", "-q", str(self.main), str(stranger))
        printed = subprocess.run([sys.executable, str(OWNER_GIT), "worktree", str(stranger)], capture_output=True, text=True,
                                 env=self.env(), cwd=self.tmp.name)
        self.assertEqual(printed.returncode, 2, printed.stderr)

        line, _ = self.assert_land_refused("worktree-unlisted", repo=stranger)

        self.assertEqual(line, printed.stderr.strip())


class LandTipTests(LandCase):
    """LD23, LD24 · --tip is the project branch's tip, as a full commit id."""

    def test_land__refused_tip_moved_when_the_project_branch_gained_a_commit(self):
        """LD23 the project branch gains a commit after the line was composed: refused tip-moved, nothing changed — a commit the Owner's line never named lands on main."""
        self.given_project_branch_commit("LATE.md", "late: a commit after the line was composed")
        self.given_land_record()

        self.assert_land_refused("tip-moved")

    def test_land__refused_without_a_full_commit_id_as_the_tip(self):
        """LD24 no --tip is refused tip-missing, and 39 characters, a branch name or HEAD tip-invalid, nothing changed — the land takes whatever the branch holds when it runs."""
        for value, name in ((None, "tip-missing"), (self.project_tip[:39], "tip-invalid"), (PROJECT_BRANCH, "tip-invalid"),
                            ("HEAD", "tip-invalid")):
            with self.subTest(tip=value):
                self.assert_land_refused(name, tip=value)


class LandNothingTests(LandCase):
    """LD25, LD26 · a land that would change nothing on main refuses."""

    def test_land__refused_nothing_to_land_when_main_holds_the_tip(self):
        """LD25 main at the project branch's tip, then one commit past it, is refused nothing-to-land each time, nothing changed — main gains an empty commit, and a land record says a project landed twice."""
        self.git(self.main, "merge", "--ff-only", "-q", PROJECT_BRANCH)
        with self.subTest(main="at the tip"):
            self.given_land_record()
            self.assert_land_refused("nothing-to-land")
        with self.subTest(main="past the tip"):
            self.given_main_commit("CHANGELOG.md", "changelog: a commit after the project branch")
            self.given_land_record()
            self.assert_land_refused("nothing-to-land")

    def test_land__refused_nothing_to_land_when_the_landed_tree_is_mains_own(self):
        """LD26 main has the project branch's changes in a commit of its own, so it lacks the tip and the merge gives main's tree: refused nothing-to-land over a record that gates it, nothing changed — main gains an empty commit."""
        self.given_landed(PROJECT_BRANCH)
        self.given_land_record()

        self.assert_land_refused("nothing-to-land")


class LandRecordTests(LandCase):
    """LD27 to LD31 · LANDED.json says what landed, once, and a land that cannot write it says how to."""

    def recovery_line(self, err):
        """The line after `Write it with: ` in `err`, as the two argv lists its `|` separates."""
        match = re.search(r"Write it with: (.*)$", err, re.M)
        self.assertIsNotNone(match, err)
        words = shlex.split(match.group(1))
        cut = words.index("|")
        return words[:cut], words[cut + 1:]

    def test_land__writes_the_land_record_and_no_other_project_file(self):
        """LD27 LANDED.json holds exactly sha, at, tip, onto, branch, from, shape, moved, gates and commits, the project branch's two commits newest first, and no other project file changes, robowright.json included — the dashboard cannot tell which units landed once the branch is deleted, or the land edits the declaration."""
        self.given_land_record()
        argv = self.land_argv()
        before = self.project_files()

        code, _, err = self.run_land(argv)

        new = self.assert_landed(code, err)
        record = self.landed_record()
        self.assertEqual(sorted(record), LANDED_KEYS)
        self.assertIsNotNone(datetime.fromisoformat(record.pop("at")).tzinfo)
        self.assertEqual(record, {"sha": new, "tip": self.project_tip, "onto": self.old_main, "branch": "main",
                                  "from": PROJECT_BRANCH, "shape": "squash", "moved": False, "gates": ["build", "suite"],
                                  "commits": [self.project_tip, self.project_first]})
        after = self.project_files()
        after.pop(f"prs/{LAND_SLUG}/LANDED.json")
        self.assertEqual(after, before)

    def test_land__a_moved_main_is_recorded_as_moved_with_only_the_project_branchs_commits(self):
        """LD28 main gained CHANGELOG.md: the record says moved true, onto that main, sha the new commit, and lists the project branch's two commits alone — the record names the cut as the target, or counts main's own commit as the project's."""
        moved = self.given_main_commit("CHANGELOG.md", "changelog: a commit the project branch never saw")
        self.given_land_record()

        code, _, err = self.land()

        self.assertEqual(code, 0, err)
        record = self.landed_record()
        self.assertEqual((record["sha"], record["onto"], record["moved"], record["commits"]),
                         (self.rev("main"), moved, True, [self.project_tip, self.project_first]))

    def test_land__a_second_land_with_the_same_slug_is_refused_even_with_main_put_back(self):
        """LD29 after a land, the same line is refused already-landed, nothing changed, and again once main is put back at its old id — the project lands twice, and the first land's record is lost."""
        self.given_land_record()
        code, _, err = self.land()
        self.assert_landed(code, err)

        with self.subTest(main="landed"):
            self.assert_land_refused("already-landed")
        with self.subTest(main="put back"):
            self.git(self.main, "reset", "-q", "--hard", self.old_main)
            self.assert_land_refused("already-landed")

    def test_land__refused_message_unreadable_when_the_lands_folder_is_a_link_or_missing(self):
        """LD30 prs/sample-land/ a link to a folder holding a good message and record, then no such folder: each refused message-unreadable, nothing changed and nothing written through the link — main moves and the record goes to a folder a session chose, or nowhere."""
        self.given_land_record()
        message = self.records / "commit-message.txt"
        message.write_text(EDITED)
        elsewhere = self.root / "elsewhere"
        self.records.rename(elsewhere)
        self.records.symlink_to(elsewhere)
        with self.subTest(folder="a link"):
            self.assert_land_refused("message-unreadable", message_at=message)
            self.assertEqual(sorted(p.name for p in elsewhere.iterdir()), ["MERGED-TREE.json", "commit-message.txt"])
        self.records.unlink()
        with self.subTest(folder="missing"):
            self.assert_land_refused("message-unreadable", message_at=message)

    def test_land__a_record_that_cannot_be_written_after_main_moved_ends_1_with_the_line_that_writes_it(self):
        """LD31 prs/sample-land/ read-only: exit 1 with main at the new commit, stderr naming that commit, and the line it prints writes a whole LANDED.json — main moved, and nothing says so or how to record it."""
        self.given_land_record()
        argv = self.land_argv()
        self.records.chmod(0o555)
        try:
            code, _, err = self.run_land(argv)
        finally:
            self.records.chmod(0o755)

        self.assertEqual(code, 1, err)
        new = self.assert_one_commit_on("main", self.old_main)
        self.assertIn(new, err)
        self.assertFalse((self.records / "LANDED.json").exists())
        printer, writer = self.recovery_line(err)
        printed = subprocess.run(printer, capture_output=True, check=True).stdout
        subprocess.run(writer, input=printed, capture_output=True, check=True)
        record = self.landed_record()
        self.assertEqual(sorted(record), LANDED_KEYS)
        self.assertEqual((record["sha"], record["tip"]), (new, self.project_tip))


class LandMessageTests(LandCase):
    """LD32 to LD36 · a squash's message is a file directly in the land's own folder, held to what a direct build's is."""

    def setUp(self):
        super().setUp()
        self.given_land_record()

    def test_land__a_squash_with_no_message_is_refused_message_missing(self):
        """LD32 no --message is refused message-missing, nothing changed — main gains a commit with no reviewed message."""
        self.assert_land_refused("message-missing", message=None)

    def test_land__refused_message_outside_for_a_file_not_directly_in_the_lands_folder(self):
        """LD33 a message beside prs/, in another land's folder, a folder too deep, spelled with `..`, or outside the project is refused message-outside, nothing changed, its text printed nowhere — any file the Owner can read becomes main's commit message."""
        places = {
            "beside prs": self.folder / "commit-message.txt",
            "another land's folder": self.folder / "prs" / "another-land" / "commit-message.txt",
            "a folder too deep": self.records / "notes" / "commit-message.txt",
            "outside the project": self.root / "outside" / "message.txt",
        }
        for path in places.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(OUTSIDE_TEXT)
        (self.records / "commit-message.txt").write_text(OUTSIDE_TEXT)
        places["a dot-dot landing inside"] = f"{self.records}/../{LAND_SLUG}/commit-message.txt"
        for case, path in places.items():
            with self.subTest(place=case):
                _, streams = self.assert_land_refused("message-outside", message_at=path)
                self.assertNotIn(OUTSIDE_TEXT.strip(), streams)

    def test_land__refused_message_unreadable_for_a_missing_file_a_link_or_a_fifo(self):
        """LD34 a missing message, a link to a file outside and a FIFO are each refused message-unreadable within the timeout, nothing changed, the link's target printed nowhere — a file a session points at becomes main's message, or the command hangs."""
        outside = self.root / "outside.txt"
        outside.write_text(OUTSIDE_TEXT)
        link = self.records / "linked.txt"
        link.symlink_to(outside)
        fifo = self.records / "fifo.txt"
        os.mkfifo(fifo)
        for path in (self.records / "no-message.txt", link, fifo):
            with self.subTest(path=path.name):
                _, streams = self.assert_land_refused("message-unreadable", message_at=path)
                self.assertNotIn(OUTSIDE_TEXT.strip(), streams)

    def test_land__refused_for_a_message_of_comments_alone_or_gits_default_subject(self):
        """LD35 a file of # lines alone is refused message-empty and git's default squash subject message-git-default, nothing changed — main gains a commit whose message says nothing."""
        for text, name in (("# nothing to say\n", "message-empty"), (GIT_DEFAULT, "message-git-default")):
            with self.subTest(refused=name):
                self.assert_land_refused(name, message=text)

    def test_land__refused_slug_invalid_for_a_slug_that_is_not_one_name(self):
        """LD36 a slug a/b, .., with a space, ending .lock or empty is refused slug-invalid, nothing changed — the land record is written outside the project's prs/ folders."""
        for slug in ("a/b", "..", "a b", "sample.lock", ""):
            with self.subTest(slug=slug):
                self.assert_land_refused("slug-invalid", slug=slug)


class LandPlaceTests(LandCase):
    """LD37, LD38 · where a land runs from, and over what."""

    def test_land__an_accept_sh_inside_the_main_clone_is_refused(self):
        """LD37 the main clone's own accept.sh is refused accept-in-target naming the installed path, nothing changed — once main moves, the scripts beside it are the project branch's, run as the Owner."""
        script = self.given_accept_scripts_in_the_main_clone()
        shutil.copy2(MERGED_TREE, script.parent)
        self.given_land_record()

        line, _ = self.assert_land_refused("accept-in-target", script=script)

        self.assertIn(INSTALLED, line)

    def test_land__a_dirty_main_clone_holding_main_is_refused(self):
        """LD38 an untracked file, then an edited tracked one, in the main clone on main is refused main-dirty, nothing changed — the land runs over the Owner's own edits."""
        self.given_land_record()
        draft = self.main / "draft.txt"
        draft.write_text("a draft the Owner keeps in the main clone\n")
        with self.subTest(dirty="untracked"):
            self.assert_land_refused("main-dirty")
        draft.unlink()
        (self.main / "README.md").write_text("an edit the Owner has not committed\n")
        with self.subTest(dirty="edited"):
            self.assert_land_refused("main-dirty")


class LandOutputTests(LandCase):
    """LD39, LD40 · what a landing prints on stdout, in order. Lines after `recorded:` are not pinned here."""

    def assert_no_accept_lines(self, out):
        """No line of an accept that a land has no use for."""
        for start in ("integrated:", "landing ref:", "teardown", "patch-id:"):
            self.assertEqual([line for line in out.splitlines() if line.startswith(start)], [])

    def assert_landed_and_gated_lines(self, out, record):
        """The `landed:` and `gated: yes: ` lines hold what the Owner checks; `record` is the gate record's path."""
        lines = out.splitlines()
        landed = lines[self.index_of(out, "landed: ")]
        self.assertTrue(landed.startswith(f"landed: {self.rev('main')} on main in {self.main}"), landed)
        self.assertIn(PROJECT_BRANCH, landed)
        self.assertIn(self.project_tip, landed)
        gated = lines[self.index_of(out, "gated: yes: ")]
        self.assertIn(str(record), gated)
        for gate in ("build", "suite"):
            self.assertRegex(gated.replace(str(record), ""), rf"\b{gate}\b")
        self.assertIn(f"recorded: {self.records / 'LANDED.json'}", lines)

    def test_land__prints_the_message_then_what_landed_that_it_was_gated_and_where_it_is_recorded(self):
        """LD39 on an unmoved main: the message as accept shows it, `landed:` with the commit, the clone, the project branch and its tip, `gated: yes: ` with the record's path and both gates, and `recorded:`, in that order, no `main moved:` line and none of an accept's — the Owner cannot check what landed, or on which gates."""
        record = self.given_land_record()

        code, out, err = self.land(message=PREPARED)

        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        shown = lines.index(f"squash message, from {self.records / 'commit-message.txt'}:")
        self.assertEqual(lines[shown + 1:shown + 5], ["  | notes: a prepared title message", "  | ",
                                                      "  | written to a file before the accept", "  | # a note to self"])
        order = [shown, *(self.index_of(out, start) for start in ("landed: ", "gated: yes: ", "recorded: "))]
        self.assertEqual(order, sorted(order))
        self.assert_landed_and_gated_lines(out, record)
        self.assertNotIn("main moved:", out)
        self.assert_no_accept_lines(out)

    def test_land__on_a_moved_main_says_how_far_it_moved_between_the_landed_and_gated_lines(self):
        """LD40 main two commits past the cut: `main moved: 2 commits since <cut>` stands after `landed:` and before `gated: yes: `, and no line starts `patch-id:` — the Owner is not told the landed tree is a merge, or reads a patch-id verdict the land never made."""
        self.given_main_commit("CHANGELOG.md", "changelog: a commit the project branch never saw")
        self.given_main_commit("LICENSE.md", "license: another commit the project branch never saw")
        record = self.given_land_record()

        code, out, err = self.land()

        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines()[self.index_of(out, "main moved: ")], f"main moved: 2 commits since {self.old_main}")
        order = [self.index_of(out, start) for start in ("squash message, from ", "landed: ", "main moved: ", "gated: yes: ",
                                                         "recorded: ")]
        self.assertEqual(order, sorted(order))
        self.assert_landed_and_gated_lines(out, record)
        self.assert_no_accept_lines(out)


class LandLandingRefTests(LandCase):
    """LD41 · a land neither writes nor deletes a landing ref."""

    def test_land__landing_refs_are_the_same_after_a_refused_land_and_after_a_land(self):
        """LD41 with a landing ref for the project branch's first commit, `for-each-ref refs/robowright/` prints the same after a refused land and after a land — a later stacked accept loses its proof, or gains one no accept made."""
        self.given_landing_ref(self.project_first, self.old_main)
        listed = f"{self.landing_ref(self.project_first)} {self.old_main}"
        with self.subTest(land="refused"):
            self.assert_land_refused("land-ungated")
            self.assertEqual(self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname)", "refs/robowright/"), listed)
        with self.subTest(land="landed"):
            self.given_land_record()
            code, _, err = self.land()
            self.assert_landed(code, err)
            self.assertEqual(self.git(self.main, "for-each-ref", "--format=%(refname) %(objectname)", "refs/robowright/"), listed)


class LandOrderTests(LandCase):
    """LD42 to LD46 · a line or a fixture that breaks two checks is refused by the earlier one. Each step of LD42 and LD45
    repairs what the step before it was refused for, and leaves every later check broken."""

    def test_land__the_line_is_checked_then_the_message_then_the_repository_then_the_declaration(self):
        """LD42 with every check broken and then repaired in turn, the refusals come tip-missing, land-shape, gates-invalid, from-invalid, onto-invalid (after from-invalid: assumed Q4), slug-invalid, message-outside, message-unreadable, repo-not-main-clone, from-mismatch — a file or a repository is read before the line that names it is known to be whole."""
        self.given_declared("release/sample")
        outside = self.root / "message.txt"
        outside.write_text(OUTSIDE_TEXT)
        line = dict(tip=None, shape="fast", gates="Build", source="a..b", onto="x@{-1}", slug="a/b", message_at=outside,
                    repo=self.worktree)
        steps = (
            ("tip-missing", {}),
            ("land-shape", {"tip": self.project_tip}),
            ("gates-invalid", {"shape": "squash"}),
            ("from-invalid", {"gates": "build,suite"}),
            ("onto-invalid", {"source": PROJECT_BRANCH}),
            ("slug-invalid", {"onto": "main"}),
            ("message-outside", {"slug": LAND_SLUG}),
            ("message-unreadable", {"message_at": self.records / "no-message.txt"}),
            ("repo-not-main-clone", {"message_at": None}),
            ("from-mismatch", {"repo": self.main}),
        )
        for name, repaired in steps:
            line.update(repaired)
            with self.subTest(refused=name):
                self.assert_land_refused(name, **line)

    def test_land__the_declaration_is_compared_before_the_branch_is_looked_for(self):
        """LD43 --from=integration/missing, a branch neither declared nor there, is refused from-mismatch — the Owner is sent to create a branch the project never declared."""
        self.assert_land_refused("from-mismatch", source="integration/missing")

    def test_land__the_tip_then_nothing_to_land_are_checked_before_an_earlier_land_record(self):
        """LD44 main at the project branch's tip with a LANDED.json there: a --tip one commit back is refused tip-moved, and the right one nothing-to-land — the refusal names an earlier land when the line itself is stale."""
        self.git(self.main, "merge", "--ff-only", "-q", PROJECT_BRANCH)
        (self.records / "LANDED.json").write_text(json.dumps({"sha": self.project_tip}) + "\n")
        with self.subTest(tip="one commit back"):
            self.assert_land_refused("tip-moved", tip=self.project_first)
        with self.subTest(tip="the branch's"):
            self.assert_land_refused("nothing-to-land")

    def test_land__the_land_record_then_the_clean_check_then_the_message_then_the_merge_come_before_the_gate(self):
        """LD45 a LANDED.json, a dirty main clone, a message of comments and a conflict, with no gate record, each removed in turn: already-landed, main-dirty, message-empty, range-conflicts — the Owner is sent to run gates for a land that could never go on."""
        self.given_main_conflicting()
        landed = self.records / "LANDED.json"
        landed.write_text(json.dumps({"sha": self.old_main}) + "\n")
        draft = self.main / "draft.txt"
        draft.write_text("a draft the Owner keeps in the main clone\n")
        comments = "# nothing to say\n"
        with self.subTest(refused="already-landed"):
            self.assert_land_refused("already-landed", message=comments)
        landed.unlink()
        with self.subTest(refused="main-dirty"):
            self.assert_land_refused("main-dirty", message=comments)
        draft.unlink()
        with self.subTest(refused="message-empty"):
            self.assert_land_refused("message-empty", message=comments)
        with self.subTest(refused="range-conflicts"):
            self.assert_land_refused("range-conflicts")

    def test_land__a_landed_tree_that_is_mains_own_is_refused_before_the_gate(self):
        """LD46 main has the project branch's changes in a commit of its own, and there is no gate record: refused nothing-to-land — the Lead runs every gate on a tree main already has."""
        self.given_landed(PROJECT_BRANCH)

        self.assert_land_refused("nothing-to-land")


# ------------------------------------------------------------------ the land, whole branch (LD61 on, BEHAVIORS.md)

# How the block that ends a landing's stdout starts.
DELETE_HEADER = "the project branch is the Owner's to delete; accept.sh never runs it:"
# main's file once it has moved, and the commit that adds it.
MOVED_FILE = "CHANGELOG.md"
MOVED_SUBJECT = "changelog: a commit the project branch never saw"


class LandBranchCase(LandCase):
    """The land fixture, landed whole: --land=branch, with --message only where a test gives one."""

    def land_branch(self, *extra, message=None, **changed):
        """--land=branch, with no --message unless `message` is given."""
        return self.land(*extra, shape="branch", message=message, **changed)

    def given_main_moved(self):
        """main gains CHANGELOG.md, which the project branch never saw; returns main's new id."""
        return self.given_main_commit(MOVED_FILE, MOVED_SUBJECT)

    def parents(self, commit):
        return self.git(self.main, "rev-list", "--parents", "-n", "1", commit).split()[1:]

    def tree(self, commit):
        return self.git(self.main, "rev-parse", f"{commit}^{{tree}}")

    def lines_starting(self, out, start):
        return [line for line in out.splitlines() if line.startswith(start)]

    def checkout_state(self, where):
        """The checkout `where`: its HEAD's id, its status, and every file in it by its bytes, .git aside."""
        return (self.git(where, "rev-parse", "HEAD"), self.git(where, "status", "--porcelain", "--branch"),
                {path.name: path.read_bytes() for path in sorted(Path(where).iterdir()) if path.is_file() and path.name != ".git"})


class LandBranchTests(LandBranchCase):
    """LD61 to LD67 · the whole branch: a fast-forward to the tip where main has not moved, one merge commit where it has."""

    def test_land__the_whole_branch_on_an_unmoved_main_puts_main_at_the_tip_itself(self):
        """LD61 with no --message, main is the project branch's tip, every other ref keeps its id, and the main clone, on main, holds the landed files with a clean status — main gains a commit nobody asked for, or the Owner's checkout shows the project's work as deleted."""
        self.given_land_record()
        before = self.refs()

        code, _, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.refs(), dict(before, **{"refs/heads/main": self.project_tip}))
        self.assertEqual(self.git(self.main, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(self.files(self.main), ["NEWS.md", "PROJECT.md", "README.md"])
        self.assertEqual(self.git(self.main, "status", "--porcelain"), "")

    def test_land__the_whole_branch_on_an_unmoved_main_is_recorded_with_the_tip_as_its_sha(self):
        """LD62 LANDED.json holds exactly its ten keys, sha equal to tip, shape branch, moved false, onto main's old id, and the project branch's two commits newest first — the record names a commit main does not have, or calls the land a squash."""
        self.given_land_record()

        code, _, err = self.land_branch()

        self.assertEqual(code, 0, err)
        record = self.landed_record()
        self.assertEqual(sorted(record), LANDED_KEYS)
        self.assertIsNotNone(datetime.fromisoformat(record.pop("at")).tzinfo)
        self.assertEqual(record, {"sha": self.project_tip, "tip": self.project_tip, "onto": self.old_main, "branch": "main",
                                  "from": PROJECT_BRANCH, "shape": "branch", "moved": False, "gates": ["build", "suite"],
                                  "commits": [self.project_tip, self.project_first]})

    def test_land__a_message_given_where_no_commit_is_made_is_said_to_be_unused_and_the_land_goes_on(self):
        """LD63 --message on an unmoved main: main is the tip, and one stdout line starts `message not used:` — the Owner looks for a message no commit carries, or a land that could go on is refused."""
        self.given_land_record()

        code, out, err = self.land_branch(message=EDITED)

        self.assertEqual(code, 0, err)
        self.assertEqual(self.rev("main"), self.project_tip)
        self.assertEqual(len(self.lines_starting(out, "message not used:")), 1, out)

    def test_land__dash_s_where_no_commit_is_made_is_said_to_have_signed_nothing(self):
        """LD64 -S on an unmoved main: main is the tip, and one stdout line starts `not signed:` — the Owner believes main's new head carries a signature."""
        self.given_land_record()

        code, out, err = self.land_branch("-S")

        self.assertEqual(code, 0, err)
        self.assertEqual(self.rev("main"), self.project_tip)
        self.assertEqual(len(self.lines_starting(out, "not signed:")), 1, out)

    def test_land__the_whole_branch_on_a_moved_main_makes_one_merge_commit_of_main_then_the_tip(self):
        """LD65 main gained CHANGELOG.md: main's new commit has two parents, that main then the project branch's tip, the merged tree, and the message without its # line; main then holds every commit of the project branch, and every other ref keeps its id — `git log --first-parent main` walks the project's commits, or main's own file is reverted."""
        moved = self.given_main_moved()
        merged = self.land_record()["tree"]
        self.given_land_record()
        before = self.refs()

        code, _, err = self.land_branch(message=PREPARED)

        self.assertEqual(code, 0, err)
        new = self.rev("main")
        self.assertEqual(self.parents(new), [moved, self.project_tip])
        self.assertEqual(self.tree(new), merged)
        self.assertEqual(self.landed_names(), ["CHANGELOG.md", "NEWS.md", "PROJECT.md", "README.md"])
        self.assertEqual(self.git(self.main, "log", "-1", "--format=%B", "main"),
                         "notes: a prepared title message\n\nwritten to a file before the accept")
        self.assertEqual(self.git(self.main, "rev-list", f"main..{PROJECT_BRANCH}"), "")
        self.assertEqual(self.refs(), dict(before, **{"refs/heads/main": new}))

    def test_land__a_merged_branch_is_recorded_as_moved_with_the_merge_commit_as_its_sha(self):
        """LD66 main gained CHANGELOG.md: the record's sha is the merge commit, tip the project branch's, onto that main, shape branch, moved true, and commits the project branch's two alone — the record names the tip as what main holds, or counts main's own commit as the project's."""
        moved = self.given_main_moved()
        self.given_land_record()

        code, _, err = self.land_branch(message=EDITED)

        self.assertEqual(code, 0, err)
        record = self.landed_record()
        self.assertEqual(self.parents(record["sha"]), [moved, self.project_tip])
        self.assertEqual({key: record[key] for key in ("sha", "tip", "onto", "shape", "moved", "commits")},
                         {"sha": self.rev("main"), "tip": self.project_tip, "onto": moved, "shape": "branch", "moved": True,
                          "commits": [self.project_tip, self.project_first]})

    def test_land__the_whole_branch_on_a_moved_main_with_no_message_is_refused_message_missing(self):
        """LD67 main gained CHANGELOG.md, and the line carries no --message: refused message-missing, nothing changed — main gains a merge commit with no reviewed message."""
        self.given_main_moved()
        self.given_land_record()

        self.assert_land_refused("message-missing", shape="branch", message=None)


class LandBranchRefusalTests(LandBranchCase):
    """LD68 to LD72 · the whole branch is held to the checks a squash is, a commit made or not."""

    def test_land__the_whole_branch_ungated_is_refused_whether_main_moved_or_not(self):
        """LD68 on an unmoved main, no record, then one without `suite`; on a moved main, no record, then one naming the project branch's own tree: each refused land-ungated, nothing changed — a fast-forward or a merge puts on main a tree some gate never passed on."""
        with self.subTest(main="unmoved", record="none"):
            self.assert_land_refused("land-ungated", shape="branch", message=None)
        with self.subTest(main="unmoved", record="only build"):
            self.given_land_record(self.land_record(gates=[self.gate("build")]))
            self.assert_land_refused("land-ungated", shape="branch", message=None)
        self.given_main_moved()
        with self.subTest(main="moved", record="none"):
            self.given_no_land_record()
            self.assert_land_refused("land-ungated", shape="branch")
        with self.subTest(main="moved", record="the branch's own tree"):
            self.given_land_record(self.land_record(tree=self.tree(PROJECT_BRANCH)))
            self.assert_land_refused("land-ungated", shape="branch")

    def test_land__the_whole_branch_in_conflict_with_main_is_refused_range_conflicts(self):
        """LD69 main with its own PROJECT.md: refused range-conflicts, nothing changed — a merge commit carries conflict markers onto main."""
        self.given_main_conflicting()

        self.assert_land_refused("range-conflicts", shape="branch")

    def test_land__the_whole_branch_whose_landed_tree_is_mains_own_is_refused_nothing_to_land(self):
        """LD70 main has the project branch's changes in a commit of its own, over a record that gates the merge: refused nothing-to-land, nothing changed (assumed Q10) — main gains a merge commit that changes no file."""
        self.given_landed(PROJECT_BRANCH)
        self.given_land_record()

        self.assert_land_refused("nothing-to-land", shape="branch")

    def test_land__refused_record_unwritable_when_the_lands_folder_is_a_link_or_missing_and_no_message_is_given(self):
        """LD71 prs/sample-land/ a link to a folder holding a good gate record, then no such folder, with no --message: each refused record-unwritable, nothing changed and nothing written through the link — main moves and the land record goes to a folder a session chose, or nowhere."""
        self.given_land_record()
        elsewhere = self.root / "elsewhere"
        self.records.rename(elsewhere)
        self.records.symlink_to(elsewhere)
        with self.subTest(folder="a link"):
            self.assert_land_refused("record-unwritable", shape="branch", message=None)
            self.assertEqual([path.name for path in elsewhere.iterdir()], ["MERGED-TREE.json"])
        self.records.unlink()
        with self.subTest(folder="missing"):
            self.assert_land_refused("record-unwritable", shape="branch", message=None)

    def test_land__a_second_land_of_the_whole_branch_is_refused_even_with_main_put_back(self):
        """LD72 after a land of the whole branch the same line is refused nothing-to-land, main holding the tip, and already-landed once main is put back at its old id; nothing changed — the project lands twice, and the first land's record is lost."""
        self.given_land_record()
        code, _, err = self.land_branch()
        self.assertEqual(code, 0, err)

        with self.subTest(main="landed"):
            self.assert_land_refused("nothing-to-land", shape="branch", message=None)
        with self.subTest(main="put back"):
            self.git(self.main, "reset", "-q", "--hard", self.old_main)
            self.assert_land_refused("already-landed", shape="branch", message=None)


class LandBranchUnrecordedTests(LandBranchCase):
    """LD73 · a fast-forward whose record cannot be written says so, as a squash does."""

    recovery_line = LandRecordTests.recovery_line

    def test_land__a_fast_forward_that_cannot_be_recorded_ends_1_with_the_line_that_writes_the_record(self):
        """LD73 prs/sample-land/ read-only: exit 1 with main at the tip, stderr naming it, and the line it prints writes a LANDED.json with sha the tip and shape branch — main moved, and nothing says so or how to record it."""
        self.given_land_record()
        self.records.chmod(0o555)
        try:
            code, _, err = self.land_branch()
        finally:
            self.records.chmod(0o755)

        self.assertEqual(code, 1, err)
        self.assertEqual(self.rev("main"), self.project_tip)
        self.assertIn(self.project_tip, err)
        self.assertFalse((self.records / "LANDED.json").exists())
        printer, writer = self.recovery_line(err)
        printed = subprocess.run(printer, capture_output=True, check=True).stdout
        subprocess.run(writer, input=printed, capture_output=True, check=True)
        record = self.landed_record()
        self.assertEqual(sorted(record), LANDED_KEYS)
        self.assertEqual((record["sha"], record["shape"], record["moved"]), (self.project_tip, "branch", False))


class LandSecondNameTests(LandBranchCase):
    """LD74, LD75, LD99 · the source is a branch of its own: not the target in another letter case, and not a second name of one."""

    def test_land__refused_same_branch_when_from_and_onto_differ_only_by_letter_case(self):
        """LD74 a declared --from=Main beside --onto=main, and --from=integration/sample beside --onto=Integration/Sample, in either shape, are refused same-branch on any disk, nothing changed (the code: assumed Q8) — both land where git keeps them packed, and the delete line then deletes main."""
        self.given_land_record()
        for shape in ("squash", "branch"):
            for source, onto in (("Main", "main"), (PROJECT_BRANCH, "Integration/Sample")):
                with self.subTest(shape=shape, source=source):
                    self.given_declared(source)
                    self.assert_land_refused("same-branch", shape=shape, source=source, onto=onto)

    def test_land__a_line_feed_after_the_targets_name_is_onto_invalid_and_not_the_same_branch(self):
        """LD99 --from=main and an --onto of `main` with a line feed after it: refused onto-invalid, nothing changed — a name no branch can have is taken for the one before the line feed."""
        self.assert_land_refused("onto-invalid", source="main", onto="main\n")

    def test_land__refused_from_missing_for_a_symbolic_ref_to_the_project_branch(self):
        """LD75 refs/heads/integration/alias a symbolic ref to integration/sample, declared and named by --from: refused from-missing, nothing changed — the land takes a name that is no branch of its own, and its delete line removes that name and leaves the branch."""
        self.git(self.main, "symbolic-ref", "refs/heads/integration/alias", f"refs/heads/{PROJECT_BRANCH}")
        self.given_declared("integration/alias")
        self.given_land_record()

        self.assert_land_refused("from-missing", shape="branch", message=None, source="integration/alias")


class LandRebaseTests(LandBranchCase):
    """LD98, LD100, LD101 · a rebase stopped halfway still owns the branch it rebases: ending it writes that branch's id."""

    def assert_stops_naming(self, where, shape):
        """The land exits 1, its stderr naming the checkout `where`, and changes no ref, no project file and nothing in
        that checkout."""
        argv = self.land_argv(shape=shape)
        before = self.refs(), self.project_files(), self.checkout_state(where)
        code, _, err = self.run_land(argv)
        self.assertEqual(code, 1, err)
        self.assertIn(str(where), err)
        self.assertEqual((self.refs(), self.project_files(), self.checkout_state(where)), before)

    def given_a_rebase_of_main_will_stop(self):
        """main and release/sample each with a CHANGELOG.md of its own, and a record that gates the land."""
        self.git(self.main, "switch", "-q", "-c", "release/sample")
        (self.main / MOVED_FILE).write_text("the release's own changes\n")
        self.git(self.main, "add", MOVED_FILE)
        self.git(self.main, "commit", "-q", "-m", "changelog: the release's own")
        self.git(self.main, "switch", "-q", "main")
        self.given_main_moved()
        self.given_land_record()

    def given_rebase_of_main_stopped(self, where, backend):
        """In the checkout `where`, on main, a rebase of main onto release/sample stopped at the conflict."""
        done = subprocess.run(["git", "-C", str(where), "rebase", backend, "release/sample"], capture_output=True, text=True,
                              env=self.env())
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.git(where, "rev-parse", "--abbrev-ref", "HEAD"), "HEAD")

    def test_land__stops_while_the_main_clone_is_in_the_middle_of_a_rebase_of_the_target(self):
        """LD98 a rebase of main stopped at a conflict in the main clone: --land=squash ends 1, the line naming that clone, nothing changed — the land is recorded, and `git rebase --abort` then puts main back without a word."""
        self.given_a_rebase_of_main_will_stop()
        self.given_rebase_of_main_stopped(self.main, "--merge")

        self.assert_stops_naming(self.main, "squash")

    def test_land__stops_while_a_rebase_of_the_target_by_the_apply_backend_is_stopped(self):
        """LD100 as LD98, the rebase run with --apply, and --land=branch: exit 1, the line naming the main clone, nothing changed — git keeps that rebase in another folder, and the land does not look there."""
        self.given_a_rebase_of_main_will_stop()
        self.given_rebase_of_main_stopped(self.main, "--apply")

        self.assert_stops_naming(self.main, "branch")

    def test_land__stops_while_a_linked_worktree_is_in_the_middle_of_a_rebase_of_the_target(self):
        """LD101 a rebase of main stopped in a linked worktree, the main clone on release/sample: --land=branch ends 1, the line naming that worktree, nothing changed — only the main clone's own rebase is looked for."""
        self.given_a_rebase_of_main_will_stop()
        self.git(self.main, "switch", "-q", "release/sample")
        linked = self.root / "sample-main"
        self.git(self.main, "worktree", "add", "-q", str(linked), "main")
        self.given_rebase_of_main_stopped(linked, "--merge")

        self.assert_stops_naming(linked, "branch")


class LandTargetUnmovedTests(LandBranchCase):
    """LD102 to LD104 · a land says it landed only once the target is at the commit it made: `branch.main.mergeOptions` can turn the move into another merge that exits 0."""

    def assert_stops_unlanded(self, code, out, err, holder):
        """Exit 1, stderr naming the checkout `holder` and the setting to look at; no `landed:` line, no delete line, no
        LANDED.json, and the project branch at its tip."""
        self.assertEqual(code, 1, out)
        self.assertIn(str(holder), err)
        self.assertIn("branch.main.mergeOptions", err)
        self.assertEqual(self.lines_starting(out, "landed:"), [])
        self.assertNotIn("branch -D", out + err)
        self.assertFalse((self.records / "LANDED.json").exists())
        self.assertEqual(self.rev(PROJECT_BRANCH), self.project_tip)

    def test_land__stops_when_the_main_clones_merge_options_leave_the_target_where_it_was(self):
        """LD102 branch.main.mergeOptions=--squash in the main clone, on main: --land=squash ends 1 with main at its old id, nothing recorded, no delete line — the land reports a commit main does not hold, and the line it prints deletes the only branch that has the work."""
        self.given_land_record()
        self.git(self.main, "config", "branch.main.mergeOptions", "--squash")

        code, out, err = self.land()

        self.assertEqual(self.rev("main"), self.old_main)
        self.assert_stops_unlanded(code, out, err, self.main)

    def test_land__stops_when_the_main_clones_merge_options_put_another_commit_on_the_target(self):
        """LD103 branch.main.mergeOptions=`-s ours` in the main clone, on main: --land=branch ends 1, nothing recorded, no delete line, main on a merge commit with its old tree — a target that moved, but not to the landed commit, is taken for a land."""
        self.given_land_record()
        self.git(self.main, "config", "branch.main.mergeOptions", "-s ours")

        code, out, err = self.land_branch()

        self.assertEqual(self.parents("main"), [self.old_main, self.project_tip])
        self.assertEqual(self.tree("main"), self.tree(self.old_main))
        self.assert_stops_unlanded(code, out, err, self.main)

    def test_land__stops_when_a_linked_worktrees_own_merge_options_leave_the_target_where_it_was(self):
        """LD104 main in a linked worktree whose own config.worktree sets mergeOptions to --squash: --land=branch ends 1 naming that worktree, main at its old id, nothing recorded, no delete line — only the main clone's own move is checked."""
        self.git(self.main, "switch", "-q", "-c", "release/sample")
        linked = self.root / "sample-main"
        self.git(self.main, "worktree", "add", "-q", str(linked), "main")
        self.git(self.main, "config", "extensions.worktreeConfig", "true")
        self.git(linked, "config", "--worktree", "branch.main.mergeOptions", "--squash")
        self.given_land_record()

        code, out, err = self.land_branch()

        self.assertEqual(self.rev("main"), self.old_main)
        self.assert_stops_unlanded(code, out, err, linked)


class StoppedAcceptCase(TargetCase):
    """TA rows · an accept, in either form, whose move left the target somewhere other than at the squash:
    `branch.<target>.mergeOptions`, read in the checkout that holds the target, can make git's fast-forward exit 0 and
    do something else."""

    def given_merge_options(self, value):
        """branch.main.mergeOptions set to `value` in the main clone, which has main checked out."""
        self.git(self.main, "config", "branch.main.mergeOptions", value)

    def given_main_gains_an_unrelated_file(self):
        """main gains CHANGELOG.md, which the accepted branch never saw; returns main's new id."""
        self.commit(self.main, "CHANGELOG.md", "changelog: a commit the branch never saw")
        return self.rev("main")

    def assert_stop(self, code, out, err, holder, target, old, tip):
        """Exit 1; one stderr line that says the branch did not land and names it, the checkout `holder`, the setting for
        `target`, `git log`, and, in what it says to do about the setting, the id `target` was at; no line on stdout that
        reports a landing; no teardown line; no landing ref; and the accepted branch still at `tip`."""
        self.assertEqual(code, 1, out)
        lines = [line for line in err.splitlines() if "did not land" in line]
        self.assertEqual(len(lines), 1, err)
        setting = f"branch.{target}.mergeOptions"
        for part in (BRANCH, str(holder), setting, "git log"):
            self.assertIn(part, lines[0])
        self.assertIn(old, lines[0].split(setting, 1)[1])
        for start in ("integrated:", "landing ref:", "tree-identical:", "base:", "gated:"):
            self.assertEqual([line for line in out.splitlines() if line.startswith(start)], [])
        for text in ("branch -D", "worktree remove"):
            self.assertNotIn(text, out + err)
        self.assertEqual(self.git(self.main, "for-each-ref", "refs/robowright/accepted/"), "")
        self.assertEqual(self.rev(BRANCH), tip)

    def assert_main_on_a_merge_without_the_work(self, old, tip):
        """main is on a merge commit of `old` and one commit that is new, with `old`'s tree."""
        parents = self.git(self.main, "rev-list", "--parents", "-n", "1", "main").split()[1:]
        self.assertEqual(len(parents), 2)
        self.assertEqual(parents[0], old)
        self.assertNotEqual(parents[1], tip)
        self.assertEqual(self.git(self.main, "rev-parse", "main^{tree}"), self.git(self.main, "rev-parse", f"{old}^{{tree}}"))


class SessionStoppedCase(StoppedAcceptCase):
    """The session form's half of a stop."""

    def accept_and_assert_unrecorded(self, *options, holder, target, old):
        """The accept stops (assert_stop), with run.json's bytes what they were and no ACCEPTED.json."""
        run_json, tip = (self.dir / "run.json").read_bytes(), self.branch_tip()
        code, out, err = self.accept(*options)
        self.assertEqual((self.dir / "run.json").read_bytes(), run_json)
        self.assertFalse((self.unit_folder / "ACCEPTED.json").exists())
        self.assert_stop(code, out, err, holder, target, old, tip)


class SessionTargetUnmovedTests(SessionStoppedCase):
    """TA1 to TA4, TA8 · a session accept says it landed, and records it, only once main is at the squash."""

    def test_accept__stops_when_the_merge_options_leave_an_unmoved_main_where_it_was(self):
        """TA1 --squash, main unmoved: exit 1, nothing recorded, main at its old id — the session is recorded accepted at a commit main does not hold."""
        old = self.rev("main")
        self.given_merge_options("--squash")

        self.accept_and_assert_unrecorded(holder=self.main, target="main", old=old)

        self.assertEqual(self.rev("main"), old)

    def test_accept__stops_when_the_merge_options_put_an_unmoved_main_on_another_commit(self):
        """TA2 `-s ours`, main unmoved: exit 1, nothing recorded, main on a merge commit with its old tree — a main that has the squash in its history, and none of its files, is taken for a landing."""
        old, tip = self.rev("main"), self.branch_tip()
        self.given_merge_options("-s ours")

        self.accept_and_assert_unrecorded(holder=self.main, target="main", old=old)

        self.assert_main_on_a_merge_without_the_work(old, tip)

    def test_accept__stops_when_the_merge_options_leave_a_moved_main_where_it_was(self):
        """TA3 --squash, main moved after the cut: as TA1 — the accept exits 0 and prints the line that deletes the only branch that has the work."""
        old = self.given_main_gains_an_unrelated_file()
        self.given_merge_options("--squash")

        self.accept_and_assert_unrecorded(holder=self.main, target="main", old=old)

        self.assertEqual(self.rev("main"), old)

    def test_accept__stops_when_the_merge_options_put_a_moved_main_on_another_commit(self):
        """TA4 `-s ours`, main moved after the cut: as TA2 — the accept exits 0 and prints the line that deletes the only branch that has the work."""
        old, tip = self.given_main_gains_an_unrelated_file(), self.branch_tip()
        self.given_merge_options("-s ours")

        self.accept_and_assert_unrecorded(holder=self.main, target="main", old=old)

        self.assert_main_on_a_merge_without_the_work(old, tip)

    def test_accept__the_same_line_lands_once_the_setting_is_gone_and_the_checkout_is_put_back(self):
        """TA8 after TA3's stop, the setting removed and the main clone reset: the same accept exits 0, main one commit past its old id, both records naming it, and a `landing ref:` line — the stop leaves something behind that refuses the next accept."""
        old = self.given_main_gains_an_unrelated_file()
        self.given_merge_options("--squash")
        stopped, _, _ = self.accept()
        self.assertEqual(stopped, 1)
        self.git(self.main, "config", "--unset", "branch.main.mergeOptions")
        self.git(self.main, "reset", "-q", "--hard")

        code, out, err = self.accept()

        self.assertEqual(code, 0, err)
        landed = self.assert_one_commit_on("main", old)
        self.assertEqual(self.run_json()["accepted"]["sha"], landed)
        self.assertEqual(json.loads((self.unit_folder / "ACCEPTED.json").read_text())["sha"], landed)
        self.assert_landing_recorded(self.branch_tip(), out)


class ProjectBranchTargetUnmovedTests(ProjectBranchCase, SessionStoppedCase):
    """TA5 · as TA1, for a project branch that a linked worktree holds."""

    def test_accept__stops_when_a_linked_worktrees_own_merge_options_leave_the_project_branch_where_it_was(self):
        """TA5 integration/sample in a linked worktree whose own config.worktree sets --squash: exit 1 naming that worktree and that branch's setting, nothing recorded, both branches at their old ids — only a target the main clone holds is checked, or the Owner is sent to the wrong checkout."""
        holder = self.given_holder()
        self.git(self.main, "config", "extensions.worktreeConfig", "true")
        self.git(holder, "config", "--worktree", f"branch.{PROJECT_BRANCH}.mergeOptions", "--squash")
        old_project, old_main = self.rev(PROJECT_BRANCH), self.rev("main")

        self.accept_and_assert_unrecorded(f"--onto={PROJECT_BRANCH}", holder=holder, target=PROJECT_BRANCH, old=old_project)

        self.assertEqual((self.rev(PROJECT_BRANCH), self.rev("main")), (old_project, old_main))


class DirectTargetUnmovedTests(DirectCase, StoppedAcceptCase):
    """TA6, TA7 · a direct accept says it landed, and records it, only once main is at the squash."""

    def direct_and_assert_unrecorded(self, old):
        """The direct accept stops (assert_stop), with no ACCEPTED.json."""
        code, out, err = self.direct()
        self.assertFalse((self.records / "ACCEPTED.json").exists())
        self.assert_stop(code, out, err, self.main, "main", old, self.tip)

    def test_direct__stops_when_the_merge_options_leave_main_at_the_base(self):
        """TA6 --squash, main at --base: exit 1 naming robowright/<slug>, no ACCEPTED.json, main at its old id — the dashboard reads the build as landed, and the teardown line deletes the only branch that has it."""
        self.given_merge_options("--squash")

        self.direct_and_assert_unrecorded(self.base)

        self.assertEqual(self.rev("main"), self.base)

    def test_direct__stops_when_the_merge_options_put_a_moved_main_on_another_commit(self):
        """TA7 `-s ours`, main past --base: exit 1, no ACCEPTED.json, main on a merge commit with its old tree — as TA6, with a main that moved but not to the squash."""
        old = self.given_main_gains_an_unrelated_file()
        self.given_merge_options("-s ours")

        self.direct_and_assert_unrecorded(old)

        self.assert_main_on_a_merge_without_the_work(old, self.tip)


class LandSignTests(LandBranchCase):
    """LD76 to LD78 · -S signs the commit a land makes, with the main clone's signing configuration, and stands in for no
    gate."""

    given_ssh_signing = SignTests.given_ssh_signing

    def setUp(self):
        super().setUp()
        self.given_ssh_signing()

    def signed_header(self, commit):
        """The commit object's header, before its message."""
        return self.git(self.main, "cat-file", "commit", commit).split("\n\n")[0]

    def test_land__dash_s_signs_the_squash(self):
        """LD76 --land=squash -S: main's new commit carries a signature — the Owner's flag is dropped in silence."""
        self.given_land_record()

        code, _, err = self.land("-S")

        self.assertIn("\ngpgsig ", self.signed_header(self.assert_landed(code, err)))

    def test_land__dash_s_signs_the_merge_commit(self):
        """LD77 --land=branch -S on a moved main: main's new commit has both parents and a signature, and no stdout line starts `not signed:` — the merge goes unsigned, or the land says it did."""
        moved = self.given_main_moved()
        self.given_land_record()

        code, out, err = self.land_branch("-S", message=EDITED)

        self.assertEqual(code, 0, err)
        new = self.rev("main")
        self.assertEqual(self.parents(new), [moved, self.project_tip])
        self.assertIn("\ngpgsig ", self.signed_header(new))
        self.assertEqual(self.lines_starting(out, "not signed:"), [])

    def test_land__dash_s_with_no_gate_record_is_refused_land_ungated(self):
        """LD78 -S and no record: a squash, the whole branch on an unmoved main, and the whole branch on a moved one are each refused land-ungated, nothing changed — the Owner's signature lets an ungated tree onto main."""
        for shape in ("squash", "branch"):
            with self.subTest(main="unmoved", shape=shape):
                self.assert_land_refused("land-ungated", "-S", shape=shape)
        self.given_main_moved()
        with self.subTest(main="moved", shape="branch"):
            self.assert_land_refused("land-ungated", "-S", shape="branch")


class LandTargetHolderTests(LandBranchCase):
    """LD79 to LD84 · main moves in the checkout that holds it, with its files, or by update-ref where none does."""

    def given_linked_main(self):
        """The main clone on release/sample, a branch at main's id, and main checked out in a linked worktree,
        <root>/sample-main; returns the worktree."""
        self.git(self.main, "switch", "-q", "-c", "release/sample")
        linked = self.root / "sample-main"
        self.git(self.main, "worktree", "add", "-q", str(linked), "main")
        return linked

    def test_land__onto_a_main_a_clean_linked_worktree_holds_moves_that_worktrees_files(self):
        """LD79 main held by a clean linked worktree: main is the tip, the worktree, still on main, has the landed files and a clean status, and the main clone is untouched — main moves under a checkout, which then shows the project's work as deleted."""
        linked = self.given_linked_main()
        self.given_land_record()
        before = self.checkout_state(self.main)

        code, _, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.rev("main"), self.project_tip)
        self.assertEqual(self.git(linked, "symbolic-ref", "HEAD"), "refs/heads/main")
        self.assertEqual(self.files(linked), ["NEWS.md", "PROJECT.md", "README.md"])
        self.assertEqual(self.git(linked, "status", "--porcelain"), "")
        self.assertEqual(self.checkout_state(self.main), before)

    def test_land__onto_a_main_a_dirty_linked_worktree_holds_is_refused_onto_dirty(self):
        """LD80 an untracked file, then an edited tracked one, in the linked worktree holding main: refused onto-dirty, nothing changed there or in the main clone — the land runs over work in the other checkout."""
        linked = self.given_linked_main()
        self.given_land_record()
        draft = linked / "draft.txt"
        for case, path in (("untracked", draft), ("edited", linked / "README.md")):
            with self.subTest(dirty=case):
                draft.unlink(missing_ok=True)
                path.write_text("an edit nobody has committed\n")
                before = self.checkout_state(linked)
                self.assert_land_refused("onto-dirty", shape="branch", message=None)
                self.assertEqual(self.checkout_state(linked), before)

    def test_land__with_the_main_clone_on_the_project_branch_main_moves_and_the_checkout_does_not(self):
        """LD81 the main clone on integration/sample and main held nowhere: main is the tip, and the main clone keeps its branch, its files and a clean status — the land fast-forwards whatever the main clone has checked out."""
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)
        self.given_land_record()
        before = self.checkout_state(self.main)

        code, _, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.rev("main"), self.project_tip)
        self.assertEqual(self.git(self.main, "symbolic-ref", "HEAD"), f"refs/heads/{PROJECT_BRANCH}")
        self.assertEqual(self.checkout_state(self.main), before)

    def test_land__with_the_main_clone_on_no_branch_main_moves_and_the_checkout_does_not(self):
        """LD82 the main clone's HEAD detached at a main that gained CHANGELOG.md: main is the merge of that main and the tip, and HEAD, the files and the status stay as they were — the land dies where the main clone has no branch, or moves a detached HEAD."""
        moved = self.given_main_moved()
        self.given_land_record()
        self.git(self.main, "switch", "-q", "--detach")
        before = self.checkout_state(self.main)

        code, _, err = self.land_branch(message=EDITED)

        self.assertEqual(code, 0, err)
        self.assertEqual(self.parents(self.rev("main")), [moved, self.project_tip])
        self.assertEqual((self.git(self.main, "rev-parse", "HEAD"), self.checkout_state(self.main)), (moved, before))

    def test_land__a_main_another_process_moved_keeps_that_commit_and_no_land_is_recorded(self):
        """LD83 main held nowhere, and moved by another process just before the land writes it: a nonzero exit, main at that process's commit, no LANDED.json — a commit made meanwhile is lost, and the record says main holds one it does not."""
        self.given_main_moved()
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)
        self.given_land_record()
        other = self.given_target_moves_before_the_write(branch="main")

        code, _, err = self.land_branch(message=EDITED)

        self.assertNotEqual(code, 0, err)
        self.assertEqual(self.rev("main"), other)
        self.assertFalse((self.records / "LANDED.json").exists())

    def test_land__a_dirty_main_clone_stops_a_land_only_while_it_holds_main(self):
        """LD84 an untracked draft.txt in the main clone: on main, refused main-dirty, nothing changed; on integration/sample, main is the tip and the draft is kept — the land runs over the Owner's files, or asks for a clean checkout it never touches."""
        self.given_land_record()
        draft = self.main / "draft.txt"
        draft.write_text("a draft the Owner keeps in the main clone\n")
        with self.subTest(main_clone="on main"):
            self.assert_land_refused("main-dirty", shape="branch", message=None)
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)
        with self.subTest(main_clone="on the project branch"):
            code, _, err = self.land_branch()
            self.assertEqual(code, 0, err)
            self.assertEqual(self.rev("main"), self.project_tip)
            self.assertEqual(draft.read_text(), "a draft the Owner keeps in the main clone\n")


class LandSourceHeldTests(LandBranchCase):
    """LD85 · the source is only read."""

    def test_land__a_project_branch_checked_out_with_uncommitted_files_lands_and_that_checkout_is_untouched(self):
        """LD85 integration/sample in a linked worktree with PROJECT.md edited and a draft.txt: the land goes on, main holds the committed PROJECT.md, and the worktree keeps its HEAD, its status and its files — a session's unfinished work stops the Owner's land, or is lost to it or lands with it."""
        holder = self.given_holder()
        committed = (holder / "PROJECT.md").read_text().strip()
        (holder / "PROJECT.md").write_text("an edit nobody has committed\n")
        (holder / "draft.txt").write_text("a draft in the project's checkout\n")
        self.given_land_record()
        before = self.checkout_state(holder)

        code, _, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.rev("main"), self.project_tip)
        self.assertEqual(self.git(self.main, "show", "main:PROJECT.md"), committed)
        self.assertEqual(self.git(holder, "symbolic-ref", "HEAD"), f"refs/heads/{PROJECT_BRANCH}")
        self.assertEqual(self.checkout_state(holder), before)


class LandBranchOutputTests(LandBranchCase):
    """LD86, LD87 · what a landing of the whole branch prints on stdout, in order."""

    assert_no_accept_lines = LandOutputTests.assert_no_accept_lines
    assert_landed_and_gated_lines = LandOutputTests.assert_landed_and_gated_lines

    def test_land__the_whole_branch_on_an_unmoved_main_prints_what_landed_its_gates_and_its_record(self):
        """LD86 with neither --message nor -S: `landed:` with main's id, the clone, the project branch and its tip, `gated: yes: ` with the record's path and both gates, `recorded:`, and the delete block's first line, in that order, and no `main moved:`, `message not used:` or `not signed:` line nor any of an accept's — the Owner cannot check what landed, or reads of a message and a signature never asked for."""
        record = self.given_land_record()

        code, out, err = self.land_branch()

        self.assertEqual(code, 0, err)
        order = [self.index_of(out, start) for start in ("landed: ", "gated: yes: ", "recorded: ", DELETE_HEADER)]
        self.assertEqual(order, sorted(order))
        self.assert_landed_and_gated_lines(out, record)
        for start in ("main moved:", "message not used:", "not signed:"):
            self.assertEqual(self.lines_starting(out, start), [])
        self.assert_no_accept_lines(out)

    def test_land__the_whole_branch_on_a_moved_main_prints_the_message_and_how_far_main_moved(self):
        """LD87 main one commit past the cut: the message's lines, `landed:` with the merge commit, `main moved: 1 commit since <cut>`, `gated: yes: `, `recorded:` and the delete block's first line, in that order, and no `message not used:` line nor any of an accept's — the Owner is not told the landed tree is a merge, or under which message."""
        self.given_main_moved()
        record = self.given_land_record()

        code, out, err = self.land_branch(message=PREPARED)

        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines()[self.index_of(out, "main moved: ")], f"main moved: 1 commit since {self.old_main}")
        order = [self.index_of(out, start) for start in ("  | notes: a prepared title message", "landed: ", "main moved: ",
                                                         "gated: yes: ", "recorded: ", DELETE_HEADER)]
        self.assertEqual(order, sorted(order))
        self.assert_landed_and_gated_lines(out, record)
        self.assertEqual(self.lines_starting(out, "message not used:"), [])
        self.assert_no_accept_lines(out)


class LandDeleteBlockTests(LandBranchCase):
    """LD88 to LD92 · a landing ends by saying what the Owner does next with the project branch, and does none of it."""

    def delete_block(self, out):
        """The lines under the block's first line, to the end of stdout, each without its indent. The block is after
        `recorded: `."""
        start = self.index_of(out, DELETE_HEADER)
        self.assertGreater(start, self.index_of(out, "recorded: "))
        return [line.strip() for line in out.splitlines()[start + 1:]]

    def assert_base_line(self, line):
        """`line` says `base` must be removed from the main clone's entry in the project's robowright.json first."""
        settings = str(self.folder / "robowright.json")
        self.assertIn(settings, line)
        rest = line.replace(settings, "<settings>")
        self.assertIn(str(self.main), rest)
        rest = rest.replace(str(self.main), "<main clone>")
        self.assertRegex(rest, r"\bbase\b")
        self.assertRegex(rest, r"(?i)\bremove")
        self.assertRegex(rest, r"(?i)\bbefore\b")

    def assert_ends_with_the_block(self, land):
        """`land` lands; stdout ends with the block's two lines, the base line then the delete line; and the project
        branch and robowright.json are what they were."""
        self.given_land_record()
        settings = (self.folder / "robowright.json").read_bytes()

        code, out, err = land()

        self.assertEqual(code, 0, err)
        block = self.delete_block(out)
        self.assertEqual(len(block), 2, out)
        self.assert_base_line(block[0])
        self.assertEqual(block[1], f"git -C {self.main} branch -D {PROJECT_BRANCH}")
        self.assertEqual(self.rev(PROJECT_BRANCH), self.project_tip)
        self.assertEqual((self.folder / "robowright.json").read_bytes(), settings)

    def assert_held_line_names(self, out, checkout):
        """The block has the base line, the delete line and one `held:` line, which names `checkout`."""
        block = self.delete_block(out)
        held = [line for line in block if line.startswith("held:")]
        self.assertEqual((len(block), len(held)), (3, 1), out)
        self.assertIn(str(checkout), held[0])

    def test_land__a_squash_ends_with_the_base_line_then_the_delete_line_and_runs_neither(self):
        """LD88 after a squash, stdout ends with the block: `base` must be removed from the main clone's entry in robowright.json before the branch is deleted, then `git -C <main clone> branch -D integration/sample`; the branch and robowright.json are what they were (the words `remove` and `before`: assumed Q9) — the Owner deletes a branch the project still declares, and every later launch stops."""
        self.assert_ends_with_the_block(self.land)

    def test_land__the_whole_branch_ends_with_the_base_line_then_the_delete_line_and_runs_neither(self):
        """LD89 as LD88 after --land=branch (assumed Q9) — one shape tells the Owner what is left to do and the other does not."""
        self.assert_ends_with_the_block(self.land_branch)

    def test_land__a_linked_worktree_on_the_project_branch_is_named_as_holding_it(self):
        """LD90 integration/sample checked out in a linked worktree: the block has one more line, starting `held:` and naming that worktree — git refuses the delete line, and nothing told the Owner why."""
        holder = self.given_holder()
        self.given_land_record()

        code, out, err = self.land()

        self.assertEqual(code, 0, err)
        self.assert_held_line_names(out, holder)

    def test_land__a_main_clone_on_the_project_branch_is_named_as_holding_it(self):
        """LD91 the main clone itself on integration/sample: the block has one more line, starting `held:` and naming the main clone — only linked worktrees are looked at, and git refuses the delete line."""
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)
        self.given_land_record()

        code, out, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assert_held_line_names(out, self.main)

    def test_land__the_delete_line_quotes_the_clone_and_the_branch_for_the_shell(self):
        """LD92 a main clone at `sample app` and a project branch integration/owner's-notes: the delete line is `git -C <root>/sample\\ app branch -D integration/owner\\'s-notes` — the Owner pastes a line the shell reads as other words."""
        self.main = self.main.rename(self.root / "sample app")
        self.git(self.main, "worktree", "repair")
        self.given_allowlisted(self.main)
        source = "integration/owner's-notes"
        self.git(self.main, "branch", source, PROJECT_BRANCH)
        self.given_declared(source)
        self.given_land_record()

        code, out, err = self.land_branch(source=source)

        self.assertEqual(code, 0, err)
        self.assertEqual([line for line in self.delete_block(out) if " branch -D " in line],
                         [rf"git -C {self.root}/sample\ app branch -D integration/owner\'s-notes"])


class LandCommitsCapTests(LandBranchCase):
    """LD93, LD94 · the land record lists at most 900 commits, the newest, and the land says when it left some out."""

    def given_project_commits(self, total):
        """integration/sample `total` commits past main: the fixture's two, then the rest through git fast-import, each
        with a message of its own. Returns their ids, newest first."""
        stream, stamp = [], self.git(self.main, "log", "-1", "--format=%ct", PROJECT_BRANCH)
        for n in range(1, total - 1):
            message, text = f"bulk: commit {n}\n", f"line {n}\n"
            parent = f"from refs/heads/{PROJECT_BRANCH}^0\n" if n == 1 else ""
            stream.append(f"commit refs/heads/{PROJECT_BRANCH}\ncommitter Sample Owner <owner@example.invalid> {stamp} +0000\n"
                          f"data {len(message)}\n{message}{parent}M 100644 inline BULK.md\ndata {len(text)}\n{text}\n")
        done = subprocess.run(["git", "-C", str(self.main), "fast-import", "--quiet"], input="".join(stream),
                              capture_output=True, text=True, env=self.env())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.project_tip = self.rev(PROJECT_BRANCH)
        ids = self.git(self.main, "rev-list", f"{self.old_main}..{self.project_tip}").split()
        self.assertEqual((len(ids), ids[0], ids[-1]), (total, self.project_tip, self.project_first))
        return ids

    def lines_with(self, out, number):
        """stdout's lines holding `number` as a word, the scratch root's path aside."""
        return [line for line in out.splitlines() if re.search(rf"\b{number}\b", line.replace(str(self.root), "<root>"))]

    def test_land__901_commits_are_recorded_as_the_newest_900_and_the_land_says_so(self):
        """LD93 a project branch 901 commits past main: `commits` is the newest 900, newest first, without the oldest, and one stdout line holds both 900 and 901 — the record outgrows what its reader takes, or the units it leaves out read as never landed and nobody was told."""
        ids = self.given_project_commits(901)
        self.given_land_record()

        code, out, err = self.land()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.landed_record()["commits"], ids[:900])
        self.assertEqual(len(self.lines_with(out, 901)), 1, out)
        self.assertEqual(self.lines_with(out, 900), self.lines_with(out, 901))

    def test_land__900_commits_are_all_recorded_and_nothing_is_said_of_a_limit(self):
        """LD94 a project branch exactly 900 commits past main: `commits` is all 900, and no stdout line holds 900 — a whole record is called cut short, or the limit is one less than it says."""
        ids = self.given_project_commits(900)
        self.given_land_record()

        code, out, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.landed_record()["commits"], ids)
        self.assertEqual(self.lines_with(out, 900), [])


class LandDisplayTests(LandBranchCase):
    """LD95 to LD97 · what a session can write reaches the Owner's terminal without its control bytes."""

    def assert_no_control_bytes(self, streams):
        for byte in ("\x1b", "\x07", "\u009b"):
            self.assertNotIn(byte, streams)

    def test_land__control_bytes_in_the_message_are_not_printed(self):
        """LD95 a merge's message with C0 and C1 control bytes lands, and its lines are printed without them — a session's message hides or rewrites what the Owner reads."""
        self.given_main_moved()
        self.given_land_record()

        code, out, err = self.land_branch(message="notes: a \x1btitle\n\nbody\x07 and \u009bmore\n")

        self.assertEqual(code, 0, err)
        self.assert_no_control_bytes(out + err)
        self.assertIn("  | notes: a title", out.splitlines())
        self.assertIn("  | body and more", out.splitlines())

    def test_land__control_bytes_in_the_path_of_the_checkout_holding_the_project_branch_are_not_printed(self):
        """LD96 integration/sample checked out in a linked worktree whose folder name holds control bytes: the `held:` line names it without them — a folder name a session chose rewrites the line above the delete command."""
        self.git(self.main, "worktree", "add", "-q", str(self.root / "sample-\x1bproject\x07"), PROJECT_BRANCH)
        self.given_land_record()

        code, out, err = self.land_branch()

        self.assertEqual(code, 0, err)
        self.assert_no_control_bytes(out + err)
        held = [line.strip() for line in out.splitlines() if line.strip().startswith("held:")]
        self.assertEqual(len(held), 1, out)
        self.assertIn(str(self.root / "sample-project"), held[0])

    def test_land__control_bytes_in_the_declared_base_are_not_printed(self):
        """LD97 the project declaring a base with control bytes in it: refused from-mismatch, nothing changed, none of them printed — a declaration a session wrote rewrites the refusal the Owner reads."""
        self.given_declared("integration/\x1bsample\x07")
        self.given_land_record()

        _, streams = self.assert_land_refused("from-mismatch", shape="branch", message=None)

        self.assert_no_control_bytes(streams)


class SessionFormUsageTests(AcceptCase):
    """LD47 · the land's options are none of the session form's."""

    def test_accept__a_session_line_out_of_form_prints_the_usage_line_it_always_did(self):
        """LD47 no session folder, or a good line with --gates=, --repo= or --from= added, exits 1 with exactly the usage line of the two accept forms, nothing changed — a land's option is taken in silence on an accept, or the accept's own usage changes."""
        before = self.snapshot()
        with self.subTest(line="no session folder"):
            done = subprocess.run(["bash", str(ACCEPT), "--tip", self.branch_tip()], capture_output=True, text=True,
                                  env=self.accept_env(), cwd=self.tmp.name)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", OTHER_FORMS_USAGE))
        for option in ("--gates=build", f"--repo={self.main}", "--from=integration/sample"):
            with self.subTest(option=option.split("=")[0]):
                self.assertEqual(self.accept(option), (1, "", OTHER_FORMS_USAGE))
        self.assertEqual(self.snapshot(), before)


class DirectFormUsageTests(DirectCase):
    """LD48 · the land's options are none of the direct form's."""

    def test_direct__a_direct_line_out_of_form_prints_the_usage_line_it_always_did(self):
        """LD48 --direct with no --base, or a good line with --gates=, --repo= or --from= added, exits 1 with exactly the usage line of the two accept forms, nothing changed — a land's option is taken in silence on a direct build, or its own usage changes."""
        before = self.direct_snapshot()
        with self.subTest(line="no --base"):
            done = subprocess.run(["bash", str(ACCEPT), "--direct", "--tip", self.tip, str(self.folder), SLUG],
                                  capture_output=True, text=True, env=self.accept_env(), cwd=self.tmp.name)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (1, "", OTHER_FORMS_USAGE))
        for option in ("--gates=build", f"--repo={self.main}", "--from=integration/sample"):
            with self.subTest(option=option.split("=")[0]):
                self.assertEqual(self.direct(option), (1, "", OTHER_FORMS_USAGE))
        self.assertEqual(self.direct_snapshot(), before)


if __name__ == "__main__":
    unittest.main()
