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


if __name__ == "__main__":
    unittest.main()
