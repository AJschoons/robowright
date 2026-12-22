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

    def prepare(self, *options, env=None):
        """merged_tree.py prepare on the main clone, the session branch's tip now and self.into, then `options`, under
        `env` (the fixture's unless given)."""
        done = subprocess.run([sys.executable, str(MERGED_TREE), "prepare", f"--repo={self.main}", f"--tip={self.branch_tip()}",
                               f"--into={self.into}", *options], capture_output=True, text=True, env=env or self.env(),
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



# ------------------------------------------------------------------ prepare's attribute flags, and --onto (PB-M rows)

PROJECT_BRANCH = test_accept.PROJECT_BRANCH
NEWS_SUBJECT = test_accept.NEWS_SUBJECT


class PrepareAttributeFlagTests(PrepareCase):
    """PB-M1, PB-M2 · prepare's merge and checkout read no attribute from core.attributesFile, which the scratch global
    git config names here: the flags accept.sh's merge carries (U2 rule 11; D23)."""

    def global_attributes(self, text):
        """An env whose global git config names a core.attributesFile holding `text`."""
        attributes = self.root / "global-attributes"
        attributes.write_text(text)
        config = self.root / "global-gitconfig"
        config.write_text(f"[core]\n\tattributesFile = {attributes}\n")
        return dict(self.env(), GIT_CONFIG_GLOBAL=str(config))

    def test_prepare__merges_past_a_merge_driver_core_attributes_file_names(self):
        """PB-M1 notes.txt edited on both sides, line 6 on the branch and line 3 on main, and a global core.attributesFile naming the binary merge driver for it: exit 0, and the checkout's notes.txt holds `line three` and `line six` — prepare's merge reads the attributes file, conflicts where accept's merge does not, and the Lead can gate no merge (U2 rule 11)."""
        (self.main / "notes.txt").write_text(test_accept.NOTES)
        self.git(self.main, "add", "notes.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: eight lines")
        self.git(self.worktree, "rebase", "-q", "main")
        (self.worktree / "notes.txt").write_text(test_accept.NOTES.replace("line 6\n", "line six\n"))
        self.git(self.worktree, "commit", "-q", "-am", "notes: spell out six")
        (self.main / "notes.txt").write_text(test_accept.NOTES.replace("line 3\n", "line three\n"))
        self.git(self.main, "commit", "-q", "-am", "notes: spell out three")

        code, _, err = self.prepare(env=self.global_attributes("notes.txt merge=binary\n"))

        self.assertEqual(code, 0, err)
        self.assertEqual((self.into / "notes.txt").read_text(),
                         "line 1\nline 2\nline three\nline 4\nline 5\nline six\nline 7\nline 8\n")

    def test_prepare__checks_the_merged_tree_out_with_no_filter_core_attributes_file_names(self):
        """PB-M2 main moved, and a global core.attributesFile naming `text eol=crlf` for *.txt and *.md: the checkout's title.txt and CHANGELOG.md hold the tree's LF bytes — prepare's checkout runs the conversions the attributes file names, and the gates run on files that are not the tree's (U2 rule 11)."""
        self.given_main_moved()

        code, _, err = self.prepare(env=self.global_attributes("*.txt text eol=crlf\n*.md text eol=crlf\n"))

        self.assertEqual(code, 0, err)
        self.assertEqual((self.into / "title.txt").read_bytes(), f"{test_accept.FIRST_SUBJECT}\n".encode())
        self.assertEqual((self.into / "CHANGELOG.md").read_bytes(), f"{MOVED_SUBJECT}\n".encode())


class PrepareOntoCase(PrepareCase, test_accept.TargetCase):
    """test_accept.py's project fixture: integration/sample one commit (PROJECT.md) past the cut, the session's branch
    rebased onto it, main one commit (CHANGELOG.md) past the cut on its own and checked out in the main clone, the
    project declaring integration/sample; then integration/sample gains NEWS.md, so the accept merges."""

    def setUp(self):
        super().setUp()
        self.given_project_branch()
        self.moved = self.given_project_branch_commit("NEWS.md", NEWS_SUBJECT)

    def prepared_ids(self, out):
        """prepare's three lines as a dict: tree, onto, tip."""
        return dict(line.split(" ", 1) for line in out.splitlines())

    def record_from(self, out):
        """merged_tree.py record beside the session's message, from prepare's output `out`, with one passing gate."""
        ids = self.prepared_ids(out)
        done = subprocess.run([sys.executable, str(MERGED_TREE), "record", f"--path={self.unit_folder / 'MERGED-TREE.json'}",
                               f"--tree={ids['tree']}", f"--onto={ids['onto']}", f"--tip={ids['tip']}", "--gate=python-suites",
                               "--verdict=pass", "--line=python-suites: Ran 3 tests, OK",
                               f"--log={self.root / 'logs' / 'python-suites.log'}"],
                              capture_output=True, text=True, env=self.env(), cwd=self.tmp.name, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)


class PrepareOntoTests(PrepareOntoCase):
    """PB-M3 to PB-M5 · `prepare --onto=integration/sample` merges the tip onto that branch, whatever the main clone has
    checked out, and prints the tree accept lands for a line with the same --onto (U2 rule 7; D16)."""

    def test_prepare__onto_the_project_branch_prints_its_merged_tree_its_id_and_the_tip(self):
        """PB-M3 with main checked out in the main clone: stdout is exactly `tree <merge of integration/sample and the tip>`, `onto <integration/sample>`, `tip <tip>` — prepare merges onto main, and no record made from it can gate an accept onto the project branch (U2 rule 7; M1.1's lines)."""
        tip = self.branch_tip()
        merged = self.git(self.main, "merge-tree", "--write-tree", "--no-messages", PROJECT_BRANCH, test_accept.BRANCH).splitlines()[0]

        code, out, err = self.prepare(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), [f"tree {merged}", f"onto {self.moved}", f"tip {tip}"])

    def test_prepare__onto_the_project_branch_checks_out_its_files_and_not_mains(self):
        """PB-M4 the folder holds NEWS.md, PROJECT.md, README.md, list.txt and title.txt, and not main's CHANGELOG.md — the Lead's gates run on main's merge, not the project branch's (U2 rule 7: "whatever the main clone has checked out")."""
        code, _, err = self.prepare(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(code, 0, err)
        self.assertEqual(self.files(self.into), ["NEWS.md", "PROJECT.md", "README.md", "list.txt", "title.txt"])

    def test_prepare__onto_the_project_branch_prints_the_tree_accept_onto_it_lands(self):
        """PB-M5 prepare --onto, then accept --onto=integration/sample: prepare's `tree` line is the tree integration/sample then holds — the gated tree and the landed tree differ (U2 rule 7; the invariant "the tree `prepare` prints is the tree accept lands, for the same `--onto` and tip")."""
        code, out, err = self.prepare(f"--onto={PROJECT_BRANCH}")
        self.assertEqual(code, 0, err)

        accepted, _, accept_err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(accepted, 0, accept_err)
        self.assertIn(f"tree {self.git(self.main, 'rev-parse', PROJECT_BRANCH + '^{tree}')}", out.splitlines())


class PrepareOntoRefusalTests(PrepareOntoCase):
    """PB-M6 to PB-M8 · prepare refuses an --onto that fails the branch-name check or names no branch, and leaves no
    folder (U2 rule 7; D12; assumed Q8: nonzero, no output on stdout, no refusal code)."""

    def assert_no_folder(self, value):
        code, out, err = self.prepare(f"--onto={value}")
        self.assertNotEqual(code, 0, err)
        self.assertEqual(out, "")
        self.assertFalse(self.into.exists() or self.into.is_symlink())

    def test_prepare__onto_a_name_the_branch_name_check_refuses_ends_nonzero_with_no_folder(self):
        """PB-M6 --onto= -x, a..b or x@{-1}: nonzero, nothing on stdout, no folder — a name git reads as a flag, a range or a reflog entry reaches git, or a checkout is left to gate (U2 rule 7; D12; assumed Q8)."""
        for value in ("-x", "a..b", "x@{-1}"):
            with self.subTest(onto=value):
                self.assert_no_folder(value)

    def test_prepare__onto_a_branch_that_does_not_exist_ends_nonzero_with_no_folder(self):
        """PB-M7 --onto=integration/missing: nonzero, nothing on stdout, no folder — prepare merges onto HEAD, or onto nothing, and prints a tree (U2 rule 7; assumed Q8)."""
        self.assert_no_folder("integration/missing")

    def test_prepare__onto_a_name_only_a_tag_holds_ends_nonzero_with_no_folder(self):
        """PB-M8 a tag release/sample and no such branch: --onto=release/sample ends nonzero with no folder — the tag's commit is merged onto as if it were the branch (U2 rule 7; the invariant "spelled `refs/heads/<name>`"; assumed Q8)."""
        self.git(self.main, "tag", "release/sample", "main")

        self.assert_no_folder("release/sample")


class PrepareOntoGatedTests(PrepareOntoCase):
    """PB-M9, PB-M10 · a merged-tree record made from prepare's output gates an accept onto integration/sample only when
    prepare was given the same --onto (U2 rule 8)."""

    def test_accept__a_record_made_from_prepare_onto_the_project_branch_reads_gated_yes(self):
        """PB-M9 prepare --onto=integration/sample, record from its lines with one passing gate, then accept --onto=integration/sample: one `gated: yes` line — a gated merge onto a project branch can never read gated (U2 rule 8; D16's why)."""
        code, out, err = self.prepare(f"--onto={PROJECT_BRANCH}")
        self.assertEqual(code, 0, err)
        self.record_from(out)

        accepted, accept_out, accept_err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(accepted, 0, accept_err)
        self.assertTrue(self.the_gated_line(accept_out, accept_err).startswith("gated: yes"), accept_out)

    def test_accept__a_record_made_from_prepare_without_onto_reads_gated_no(self):
        """PB-M10 prepare with no --onto while the main clone holds main, record from its lines, then accept --onto=integration/sample: one `gated: NO` line — a record of main's merge vouches for the project branch's (U2 rule 8)."""
        code, out, err = self.prepare()
        self.assertEqual(code, 0, err)
        self.record_from(out)

        accepted, accept_out, accept_err = self.accept(f"--onto={PROJECT_BRANCH}")

        self.assertEqual(accepted, 0, accept_err)
        self.assertTrue(self.the_gated_line(accept_out, accept_err).startswith("gated: NO"), accept_out)


# ------------------------------------------------------------------ gated --gates, and the tree a land takes (LD rows)


class GatedGateListCase(RecordCase):
    """A record written as JSON by the test, and `gated` asked of it with the ids it names."""

    def entry(self, name, verdict="pass"):
        """One gate as the record lists it; a not-run carries its reason."""
        gate = {"name": name, "verdict": verdict, "line": f"{name}: Ran 3 tests, OK", "log": self.log(name)}
        return dict(gate, reason="the scratch checkout reaches no device") if verdict == "not-run" else gate

    def given_record(self, *gates):
        """A record of TREE, ONTO and TIP holding `gates`, each a passing gate's name or a whole entry."""
        self.path.write_text(json.dumps({"tree": TREE, "onto": ONTO, "tip": TIP, "at": "2026-01-02T03:04:05+00:00",
                                         "gates": [self.entry(g) if isinstance(g, str) else g for g in gates]}) + "\n")

    def gated(self, gates=None, tree=TREE, onto=ONTO, tip=TIP):
        """What `gated` prints for the record, with --gates=<gates> unless None."""
        options = [] if gates is None else [f"--gates={gates}"]
        done = subprocess.run([sys.executable, str(MERGED_TREE), "gated", f"--path={self.path}", f"--tree={tree}",
                               f"--onto={onto}", f"--tip={tip}", *options], capture_output=True, text=True,
                              env=dict(os.environ, HOME=str(self.home)), cwd=self.tmp.name, timeout=60)
        return done.stdout


class GatedGateListTests(GatedGateListCase):
    """LD49 to LD53 · with --gates, `yes` needs the record to hold exactly those gates, once each, all passing."""

    def test_gated__a_record_holding_exactly_the_listed_gates_prints_yes_in_any_order(self):
        """LD49 a record of build then suite prints yes for --gates=build,suite and for suite,build — a land over a good record is refused for the order the Lead ran the gates in."""
        self.given_record("build", "suite")
        for gates in ("build,suite", "suite,build"):
            with self.subTest(gates=gates):
                self.assertEqual(self.gated(gates), "yes\n")

    def test_gated__a_record_missing_a_listed_gate_or_holding_another_or_one_twice_prints_no(self):
        """LD50 for --gates=build,suite a record of build alone, of build, suite and sweep, of build, suite and suite, and of build twice each print no — a gate the line names never ran, or the record is not the list the Owner read."""
        for gates in (("build",), ("build", "suite", "sweep"), ("build", "suite", "suite"), ("build", "build")):
            with self.subTest(record=gates):
                self.given_record(*gates)
                self.assertEqual(self.gated("build,suite"), "no\n")

    def test_gated__the_listed_gates_do_not_stand_in_for_a_pass_or_the_ids(self):
        """LD51 with both listed gates in the record: suite failed, suite not run, or another tree, target or tip prints no — naming the gates lets a failed one, or a run on another tree, through."""
        for verdict in ("fail", "not-run"):
            with self.subTest(suite=verdict):
                self.given_record("build", self.entry("suite", verdict))
                self.assertEqual(self.gated("build,suite"), "no\n")
        self.given_record("build", "suite")
        for key in ("tree", "onto", "tip"):
            with self.subTest(another=key):
                self.assertEqual(self.gated("build,suite", **{key: "d4" * 20}), "no\n")

    def test_gated__a_gate_list_out_of_shape_prints_no(self):
        """LD52 over a record of build alone, an empty --gates, build twice, nine names, a capital, an empty name, a newline and 41 characters each print no — a list of repeats reads as the one gate that ran, or the command fails with nothing for accept to read."""
        self.given_record("build")
        for case, gates in (("empty", ""), ("build twice", "build,build"), ("nine names", "build,g2,g3,g4,g5,g6,g7,g8,g9"),
                            ("a capital", "Build"), ("an empty name", "build,"), ("a newline", "build\n"),
                            ("41 characters", "a" * 41)):
            with self.subTest(gates=case):
                self.assertEqual(self.gated(gates), "no\n")

    def test_gated__takes_eight_names_one_of_them_forty_characters_long(self):
        """LD53 eight distinct names, one of 40 characters, over a record holding them prints yes — the list allows less than the record does, and a project with eight gates can never land."""
        names = ("g1", "g2", "g3", "g4", "g5", "g6", "g7", "a" * 40)
        self.given_record(*names)
        self.assertEqual(self.gated(",".join(names)), "yes\n")


class GatedAsTodayTests(GatedGateListCase):
    """LD54, LD55 · without --gates no list is asked of a record: a unit's accept names none."""

    def test_gated__without_a_gate_list_any_passing_record_still_prints_yes(self):
        """LD54 with no --gates, a record of one passing gate and one repeating a name print yes, and one with a failed gate no — a unit's accept starts to read not gated over records it reads as gated now."""
        for case, gates, printed in (("one gate", ("build",), "yes\n"), ("a repeated name", ("build", "build"), "yes\n"),
                                     ("a failed gate", ("build", self.entry("suite", "fail")), "no\n")):
            with self.subTest(record=case):
                self.given_record(*gates)
                self.assertEqual(self.gated(), printed)

    def test_record__still_writes_a_gate_named_twice(self):
        """LD55 `record` given build twice writes both, exit 0 — the check a land needs is put on the writer, and a record the Lead can write now is refused."""
        code, _, err = self.record(self.gate("build"), self.gate("build", line="Ran 4 tests, OK"))
        self.assertEqual(code, 0, err)
        self.assertEqual([g["name"] for g in self.written()["gates"]], ["build", "build"])


class PreparedLandTests(PrepareCase, test_accept.LandCase):
    """LD56 · the Lead's steps for a land, in order: prepare onto main, record the gates, and the Owner's line."""

    def merged_tree(self, *args):
        """merged_tree.py with `args`, which must succeed; returns its stdout."""
        done = subprocess.run([sys.executable, str(MERGED_TREE), *args], capture_output=True, text=True, env=self.env(),
                              cwd=self.tmp.name, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def given_both_sides_edited_past_a_merge_driver(self):
        """notes.txt edited on both sides, line 6 on the project branch and line 3 on main, and a .gitattributes on main
        naming the binary merge driver for it."""
        (self.main / "notes.txt").write_text(test_accept.NOTES)
        self.git(self.main, "add", "notes.txt")
        self.git(self.main, "commit", "-q", "-m", "notes: eight lines")
        self.git(self.main, "switch", "-q", PROJECT_BRANCH)
        self.git(self.main, "rebase", "-q", "main")
        (self.main / "notes.txt").write_text(test_accept.NOTES.replace("line 6\n", "line six\n"))
        self.git(self.main, "commit", "-q", "-am", "notes: spell out six")
        self.git(self.main, "switch", "-q", "main")
        (self.main / "notes.txt").write_text(test_accept.NOTES.replace("line 3\n", "line three\n"))
        self.git(self.main, "commit", "-q", "-am", "notes: spell out three")
        (self.main / ".gitattributes").write_text("notes.txt merge=binary\n")
        self.git(self.main, "add", ".gitattributes")
        self.git(self.main, "commit", "-q", "-m", "attributes: a merge driver for notes")
        self.project_tip = self.rev(PROJECT_BRANCH)

    def test_land__lands_the_tree_prepare_checked_out_past_a_merge_driver(self):
        """LD56 prepare --onto=main for the project branch's tip, record its ids with build and suite, then land: exit 0, and main's tree is the one prepare printed, both edits in it — the land merges under attributes prepare does not read, so it conflicts, or no record can ever gate it."""
        self.given_both_sides_edited_past_a_merge_driver()
        printed = self.merged_tree("prepare", f"--repo={self.main}", f"--tip={self.project_tip}", f"--into={self.into}",
                                   "--onto=main")
        ids = dict(line.split(" ", 1) for line in printed.splitlines())
        self.merged_tree("record", f"--path={self.records / 'MERGED-TREE.json'}", f"--tree={ids['tree']}",
                         f"--onto={ids['onto']}", f"--tip={ids['tip']}",
                         "--gate=build", "--verdict=pass", "--line=build: OK", f"--log={self.root / 'logs' / 'build.log'}",
                         "--gate=suite", "--verdict=pass", "--line=suite: OK", f"--log={self.root / 'logs' / 'suite.log'}")

        code, _, err = self.land()

        self.assertEqual(code, 0, err)
        self.assertEqual(self.git(self.main, "rev-parse", "main^{tree}"), ids["tree"])
        self.assertEqual((self.main / "notes.txt").read_text(),
                         "line 1\nline 2\nline three\nline 4\nline 5\nline six\nline 7\nline 8\n")


if __name__ == "__main__":
    unittest.main()
