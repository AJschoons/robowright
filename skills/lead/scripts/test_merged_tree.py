#!/usr/bin/env python3
"""Tests for merged_tree.py: the scratch checkout of the tree a merging accept lands, and the Lead's record of the
hook's gates run on it.

    python3 skills/lead/scripts/test_merged_tree.py

`prepare` runs on test_accept.py's fixture, a main clone on `main` and a session branch two commits ahead in a
worktree, with a scratch HOME and projects root, so a test can run accept.sh on the same target and tip and compare
the trees. `record` needs no repository: it writes the file at the path it is given, under a scratch dir; the ids it
records are made up. No test runs a gate. Never the real main clone.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import test_accept

HERE = Path(__file__).resolve().parent
MERGED_TREE = HERE / "merged_tree.py"
BRANCH = test_accept.BRANCH
MOVED_SUBJECT = "changelog: a commit the session never saw"
# Made-up full commit ids: `record` holds them to a shape and never looks them up.
TREE = "a1" * 20
ONTO = "b2" * 20
TIP = "c3" * 20


class PrepareCase(test_accept.AcceptCase):
    """test_accept.py's session fixture, and a folder for prepare that does not exist yet."""

    def setUp(self):
        super().setUp()
        self.into = self.root / "merged"

    def prepare(self, *options):
        """merged_tree.py prepare on the main clone, the session branch's tip now and self.into, then `options`."""
        done = subprocess.run([sys.executable, str(MERGED_TREE), "prepare", f"--repo={self.main}", f"--tip={self.branch_tip()}",
                               f"--into={self.into}", *options], capture_output=True, text=True, env=self.env(),
                              cwd=self.tmp.name, timeout=120)
        return done.returncode, done.stdout, done.stderr

    def given_main_moved(self):
        self.commit(self.main, "CHANGELOG.md", MOVED_SUBJECT)
        return self.git(self.main, "rev-parse", "main")

    def git_dir_files(self):
        """Every file in the main clone's git directory, with its bytes."""
        git_dir = self.main / ".git"
        return {str(p.relative_to(git_dir)): p.read_bytes() for p in sorted(git_dir.rglob("*")) if p.is_file()}


class PrepareTests(PrepareCase):
    """M1 · prepare leaves a checkout of the merged tree in a new folder and prints its id, the target's and the tip's;
    the id is the tree accept lands for the same target and tip."""

    def test_prepare__prints_the_merged_trees_id_then_the_targets_then_the_tips(self):
        """M1.1 main moved by CHANGELOG.md: stdout is `tree <merged tree>`, `onto <main>`, `tip <tip>`, nothing else (assumed Q1) — the Lead has no ids to hand record, or copies the wrong one."""
        moved = self.given_main_moved()
        tip = self.branch_tip()
        code, out, err = self.prepare()
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), [f"tree {self.merged_tree_of()}", f"onto {moved}", f"tip {tip}"])

    def test_prepare__leaves_a_checkout_of_the_merged_tree_in_the_folder(self):
        """M1.2 the folder holds main's CHANGELOG.md and the session's files, as the merge leaves them — the Lead's gates would run on a tree that is not the one that lands."""
        self.given_main_moved()
        code, _, err = self.prepare()
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in self.into.iterdir() if p.name != ".git"),
                         ["CHANGELOG.md", "README.md", "list.txt", "title.txt"])
        self.assertEqual((self.into / "CHANGELOG.md").read_text(), f"{MOVED_SUBJECT}\n")
        self.assertEqual((self.into / "title.txt").read_text(), f"{test_accept.FIRST_SUBJECT}\n")

    def test_prepare__the_tree_it_prints_is_the_tree_accept_lands_past_a_merge_driver(self):
        """M1.3 notes.txt edited on both sides, line 6 on the branch and line 3 on main, and a `.gitattributes` on main naming the binary merge driver for it: the tree prepare prints is the tree accept then lands — a merge read with attributes on would conflict or give another tree, and every merge would read not gated."""
        (self.main / "notes.txt").write_text(test_accept.NOTES)
        self.git(self.main, "add", "notes.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: eight lines")
        self.git(self.worktree, "rebase", "-q", "main")
        (self.worktree / "notes.txt").write_text(test_accept.NOTES.replace("line 6\n", "line six\n"))
        self.git(self.worktree, "commit", "-q", "-am", "notes: spell out six")
        self.given_session(phase="done")
        (self.main / "notes.txt").write_text(test_accept.NOTES.replace("line 3\n", "line three\n"))
        self.git(self.main, "commit", "-q", "-am", "notes: spell out three")
        (self.main / ".gitattributes").write_text("notes.txt merge=binary\n")
        self.git(self.main, "add", ".gitattributes")
        self.git(self.main, "commit", "-q", "-m", "attributes: a merge driver for notes")

        code, out, err = self.prepare()
        self.assertEqual(code, 0, err)
        accepted, _, accept_err = self.accept()
        self.assertEqual(accepted, 0, accept_err)
        self.assertIn(f"tree {self.git(self.main, 'rev-parse', 'main^{tree}')}", out.splitlines())

    def test_prepare__writes_nothing_in_the_main_clones_git_directory(self):
        """M1.4 every file in the main clone's .git is byte for byte what it was — the merge ran in the main clone, whose git directory the Lead cannot write."""
        self.given_main_moved()
        before = self.git_dir_files()
        code, _, err = self.prepare()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.git_dir_files(), before)


class PrepareRefusalTests(PrepareCase):
    """M2 · prepare on a conflicting tip ends nonzero naming the conflict and leaves no folder; a folder that exists is
    refused."""

    def test_prepare__a_conflicting_tip_ends_nonzero_naming_the_file_and_leaves_no_folder(self):
        """M2.1 main adding list.txt with its own text ends nonzero, the output names list.txt, and the folder does not exist (assumed Q2) — the Lead would gate a half-merged checkout, or not know which file to look at."""
        self.commit(self.main, test_accept.CONFLICTING, MOVED_SUBJECT)
        code, out, err = self.prepare()
        self.assertNotEqual(code, 0, out)
        self.assertIn(test_accept.CONFLICTING, out + err)
        self.assertFalse(self.into.exists() or self.into.is_symlink())

    def test_prepare__an_empty_folder_that_exists_is_refused_and_left_empty(self):
        """M2.2 the folder already exists, empty: nonzero, and it is still empty — a reused folder could hold what a session planted, and the gates would run on it."""
        self.given_main_moved()
        self.into.mkdir()
        code, out, _ = self.prepare()
        self.assertNotEqual(code, 0, out)
        self.assertEqual(list(self.into.iterdir()), [])


class RecordCase(unittest.TestCase):
    """A scratch unit folder for the record; no repository."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name))
        self.path = self.root / "prs" / "U1" / "MERGED-TREE.json"
        self.path.parent.mkdir(parents=True)
        self.home = self.root / "home"
        self.home.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def log(self, name="python-suites"):
        return f"{self.root}/logs/{name}.log"

    def gate(self, name="python-suites", verdict="pass", line="Ran 3 tests, OK", log=None, reason=None):
        """One gate's options to record: --gate=, then its --verdict=, --line=, --log= and, when given, --reason=."""
        options = [f"--gate={name}", f"--verdict={verdict}", f"--line={line}", f"--log={log or self.log(name)}"]
        return options + ([f"--reason={reason}"] if reason is not None else [])

    def record(self, *gates, tree=TREE, onto=ONTO, tip=TIP, path=None):
        """merged_tree.py record at `path` (self.path unless given) with the ids and each gate's options in turn."""
        options = [option for gate in gates for option in gate]
        done = subprocess.run([sys.executable, str(MERGED_TREE), "record", f"--path={path or self.path}", f"--tree={tree}",
                               f"--onto={onto}", f"--tip={tip}", *options], capture_output=True, text=True,
                              env=dict(os.environ, HOME=str(self.home)), cwd=self.tmp.name, timeout=60)
        return done.returncode, done.stdout, done.stderr

    def written(self, path=None):
        return json.loads((path or self.path).read_text())

    def assert_refused(self, field, *gates, path=None, **ids):
        """record ends nonzero, names `field` on stderr, and nothing is at the path (assumed Q6)."""
        path = path or self.path
        code, out, err = self.record(*gates, path=path, **ids)
        self.assertNotEqual(code, 0, out)
        self.assertIn(field, err)
        self.assertFalse(path.exists() or path.is_symlink())


class RecordTests(RecordCase):
    """M3 · record writes the tree, the target, the tip, the time and one entry per gate at the path it is given."""

    def test_record__writes_the_ids_the_time_and_one_entry_per_gate(self):
        """M3.1 a pass, a fail and a not-run with its reason are written as {tree, onto, tip, at, gates}, each gate {name, verdict, line, log} and the not-run's reason, nothing else (assumed Q5) — accept could not read the record, or a failed gate would be dropped."""
        code, _, err = self.record(
            self.gate("python-suites"),
            self.gate("conventions", "fail", line="FAILED (failures=1)"),
            self.gate("device-smoke", "not-run", line="not run", reason="the scratch checkout reaches no device"))
        self.assertEqual(code, 0, err)
        written = self.written()
        self.assertEqual(sorted(written), ["at", "gates", "onto", "tip", "tree"])
        self.assertEqual((written["tree"], written["onto"], written["tip"]), (TREE, ONTO, TIP))
        self.assertIsNotNone(datetime.fromisoformat(written["at"]).tzinfo)
        self.assertEqual(written["gates"], [
            {"name": "python-suites", "verdict": "pass", "line": "Ran 3 tests, OK", "log": self.log("python-suites")},
            {"name": "conventions", "verdict": "fail", "line": "FAILED (failures=1)", "log": self.log("conventions")},
            {"name": "device-smoke", "verdict": "not-run", "line": "not run", "log": self.log("device-smoke"),
             "reason": "the scratch checkout reaches no device"},
        ])

    def test_record__prints_the_path_it_wrote(self):
        """M3.2 stdout says `recorded: <path>` (assumed Q4) — the Lead hands the accept line over without knowing the record is where accept reads it."""
        code, out, err = self.record(self.gate())
        self.assertEqual(code, 0, err)
        self.assertIn(f"recorded: {self.path}", out)

    def test_record__replaces_a_record_already_at_the_path(self):
        """M3.3 a record from an earlier run at the path is replaced by this run's — a stale record would stand beside the new merge."""
        self.path.write_text(json.dumps({"tree": "d4" * 20}) + "\n")
        code, _, err = self.record(self.gate())
        self.assertEqual(code, 0, err)
        self.assertEqual(self.written()["tree"], TREE)

    def test_record__takes_each_value_at_its_longest(self):
        """M3.4 a 40-character name, a 200-character line, a 300-character log and a 200-character reason are written as given — a Lead's real gate would be refused at D12's own limits."""
        name, line, log, reason = "a" * 40, "x" * 200, "/" + "l" * 299, "y" * 200
        code, _, err = self.record(self.gate(name, line=line, log=log),
                                   self.gate("device-smoke", "not-run", line="not run", reason=reason))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.written()["gates"][0], {"name": name, "verdict": "pass", "line": line, "log": log})
        self.assertEqual(self.written()["gates"][1]["reason"], reason)

    def test_record__takes_eight_gates(self):
        """M3.5 eight short gates, D12's most, are all written — a hook with eight gates could not be recorded."""
        code, _, err = self.record(*[self.gate(f"suite-{n}") for n in range(1, 9)])
        self.assertEqual(code, 0, err)
        self.assertEqual([g["name"] for g in self.written()["gates"]], [f"suite-{n}" for n in range(1, 9)])


class RecordRefusalTests(RecordCase):
    """M3 · any value outside D12's shapes is refused and nothing is written."""

    def test_record__a_verdict_of_passed_is_refused(self):
        """M3.6 `--verdict=passed` is refused naming verdict, nothing written (assumed Q6) — a misspelt verdict would read as pass, or as a record accept cannot read."""
        self.assert_refused("verdict", self.gate(verdict="passed"))

    def test_record__a_tree_id_of_39_characters_is_refused(self):
        """M3.7 a tree id one character short of a full commit id is refused naming tree, nothing written — a short id names no tree accept can compare."""
        self.assert_refused("tree", self.gate(), tree=TREE[:39])

    def test_record__a_gate_not_run_with_no_reason_is_refused(self):
        """M3.8 a not-run with no --reason is refused naming reason, nothing written — the Owner is told a gate was skipped and not why."""
        self.assert_refused("reason", self.gate(verdict="not-run"))

    def test_record__every_other_value_out_of_shape_is_refused(self):
        """M3.9 each of D12's other shapes, one value past it, is refused naming its field, nothing written — a record accept refuses to read would be written as if it were good."""
        cases = {
            "a pass carrying a reason": ("reason", [self.gate(reason="ran it twice")], {}),
            "an onto of 39 characters": ("onto", [self.gate()], {"onto": ONTO[:39]}),
            "a tip that is a branch name": ("tip", [self.gate()], {"tip": BRANCH}),
            "no gate": ("gates", [], {}),
            "nine gates": ("gates", [self.gate(f"suite-{n}") for n in range(1, 10)], {}),
            "a name with a capital": ("name", [self.gate("Python-Suites")], {}),
            "a name with an empty segment": ("name", [self.gate("python--suites")], {}),
            "a name of 41 characters": ("name", [self.gate("a" * 41)], {}),
            "a line of 201 characters": ("line", [self.gate(line="x" * 201)], {}),
            "a line holding BEL": ("line", [self.gate(line="Ran 3 tests, OK\x07")], {}),
            "a reason holding ESC": ("reason", [self.gate(verdict="not-run", reason="no device\x1b[2J")], {}),
            "a reason of 201 characters": ("reason", [self.gate(verdict="not-run", reason="y" * 201)], {}),
            "a relative log": ("log", [self.gate(log="logs/python-suites.log")], {}),
            "a log with a .. part": ("log", [self.gate(log=f"{self.root}/logs/../python-suites.log")], {}),
            "a log with a . part": ("log", [self.gate(log=f"{self.root}/logs/./python-suites.log")], {}),
            "a log with an empty part": ("log", [self.gate(log=f"{self.root}/logs//python-suites.log")], {}),
            "a log of 301 characters": ("log", [self.gate(log="/" + "l" * 300)], {}),
        }
        for number, (case, (field, gates, ids)) in enumerate(cases.items(), start=1):
            with self.subTest(case=case):
                self.assert_refused(field, *gates, path=self.path.with_name(f"MERGED-TREE-{number}.json"), **ids)

    def test_record__eight_gates_at_their_longest_are_refused_past_the_entry_limit(self):
        """M3.10 eight gates each with a 40-character name, a 200-character line and a 300-character log, over 4096 bytes together, are refused and nothing written — the writer would leave a record accept reads as not gated."""
        gates = [self.gate("a" * 39 + str(n), line="x" * 200, log="/" + "l" * 299) for n in range(1, 9)]
        code, out, _ = self.record(*gates)
        self.assertNotEqual(code, 0, out)
        self.assertFalse(self.path.exists() or self.path.is_symlink())


if __name__ == "__main__":
    unittest.main()
