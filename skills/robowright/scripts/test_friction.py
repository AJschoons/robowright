#!/usr/bin/env python3
"""Tests for friction.py: gather, the signals, the known-issues register and standing; the rows are
BEHAVIORS.md beside this file.

    python3 skills/robowright/scripts/test_friction.py

Each test writes invented hand-backs, intakes, change descriptions and Lead friction logs under
scratch roots, runs `friction.py gather` as a subprocess under a scratch HOME, and reads the one JSON
object it prints: {"roots": {"sessions", "projects", "friction"}, "entries": [...], "copied": [...],
"unreadable": [{"file", "line", "reason"}]}.

Line numbers: given_handback and given_intake put the friction section's heading on line 3 and the
body on line 5. entry() with no optional field is seven lines (heading, five fields, a blank), so in
entry("F1") + entry("F2", ...) the second entry's heading is line 12, whatever the second holds.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "friction.py"

SESSION = "sample-012-note-autosave"
OTHER_SESSION = "sample-013-sync-retry"

FIELDS = (("minutes_lost", "Minutes lost"), ("owner_minutes", "Owner minutes"), ("what_happened", "What happened"),
          ("cause", "Cause"), ("evidence", "Evidence"), ("suggested_fix", "Suggested fix"), ("copies", "Copies"))
DEFAULTS = {"minutes_lost": "15", "owner_minutes": None, "what_happened": "the build waited on a prompt",
            "cause": "a sandbox prompt nobody answered", "evidence": "evidence/U1-build.log",
            "suggested_fix": "a profile note", "copies": None}


def entry(id="F1", date="2026-12-10", kind="env", title=None, heading=None, extra=(), **fields):
    """One entry in the form, then a blank line. A field set to None is left out; Owner minutes and Copies are
    left out unless named. `heading` replaces the heading line; `extra` lines follow the last field."""
    unknown = set(fields) - set(DEFAULTS)
    assert not unknown, f"entry() has no field {unknown}"
    values = dict(DEFAULTS, **fields)
    if heading is None:
        heading = f"### {id} · {date} · {kind}" + (f" · {title}" if title else "")
    lines = [heading] + [f"- **{label}:** {values[key]}" for key, label in FIELDS if values[key] is not None]
    return "\n".join(lines + list(extra) + [""]) + "\n"


def located(report):
    return [(e["file"], e["id"]) for e in report["entries"]]


def ids(report):
    return [e["id"] for e in report["entries"]]


class FrictionCase(unittest.TestCase):
    """A scratch HOME with no launch.json, and empty scratch sessions, projects and friction roots; the
    environment names no root."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        self.sessions = self.root / "sessions"
        self.projects = self.root / "projects"
        self.friction = self.root / "friction"
        for d in (self.home, self.sessions, self.projects, self.friction):
            d.mkdir()
        inherited = ("ROBOWRIGHT_SESSIONS_ROOT", "ROBOWRIGHT_PROJECTS_ROOT", "ROBOWRIGHT_FRICTION_ROOT",
                     "ROBOWRIGHT_ACCOUNTING_ROOT")
        self.env = {k: v for k, v in os.environ.items() if k not in inherited}
        self.env["HOME"] = str(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------ given

    def given_file(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def given_handback(self, body, session=SESSION, root=None):
        """<root>/<session>/HANDBACK.md: a title, a blank, `## 11. Friction` on line 3, a blank, the body from line 5."""
        head = f"# HANDBACK — {session} → Lead: what downstream inherits\n\n## 11. Friction\n\n"
        return self.given_file((root or self.sessions) / session / "HANDBACK.md", head + body)

    def given_intake(self, body, session=SESSION):
        """<sessions>/<session>/INTAKE.md: a title, a blank, `## 9. System friction` on line 3, a blank, the body from line 5."""
        head = f"# INTAKE — {session}\n\n## 9. System friction\n\n"
        return self.given_file(self.sessions / session / "INTAKE.md", head + body)

    def given_change_description(self, body, root=None):
        head = "# Save notes as you type (U12)\n\nNotes now save as the user types.\n\n## Friction\n\n"
        return self.given_file((root or self.projects) / "sample" / "prs" / "note-autosave.md", head + body)

    def given_lead_log(self, body, root=None):
        head = "# Lead friction log — sample\n\nOne entry per problem, appended, never edited.\n\n"
        return self.given_file((root or self.friction) / "sample" / "FRICTION.md", head + body)

    def given_launch_json(self, **keys):
        path = self.home / ".claude" / "robowright" / "launch.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        # Every install's launch.json carries `repos` (owner_git.py); the command reads past it.
        path.write_text(json.dumps(dict({"repos": ["~/Code/sample"]}, **keys)) + "\n")

    def tree(self):
        """Every path under the scratch dir, a file's bytes beside it, a directory's as None."""
        found = {}
        for dirpath, dirnames, filenames in os.walk(self.root):
            for name in dirnames:
                found[os.path.join(dirpath, name)] = None
            for name in filenames:
                found[os.path.join(dirpath, name)] = Path(dirpath, name).read_bytes()
        return found

    # ------------------------------------------------------------ when

    def root_flags(self):
        return [f"--sessions-root={self.sessions}", f"--projects-root={self.projects}", f"--friction-root={self.friction}"]

    def run_command(self, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=env or self.env, capture_output=True, timeout=30)

    def gather(self, *flags, roots=True, env=None):
        """gather with the three scratch roots as flags (roots=False: only `flags`); fails the test unless it exits 0."""
        done = self.run_command("gather", *(self.root_flags() if roots else []), *flags, env=env)
        self.assertEqual(done.returncode, 0, repr(done.stderr))
        return json.loads(done.stdout)

    # ------------------------------------------------------------ then

    def unreadable_at(self, report):
        """[(file, line)] of every unreadable item, each checked to carry a non-empty reason."""
        for item in report["unreadable"]:
            self.assertIsInstance(item["reason"], str)
            self.assertTrue(item["reason"], item)
        return [(item["file"], item["line"]) for item in report["unreadable"]]

    def reason(self, report):
        return report["unreadable"][0]["reason"].lower()


# ------------------------------------------------------------ R1 · an entry in any of the four places comes back with every field

class ReadBackTests(FrictionCase):
    def test_reads_back_every_field_and_its_file__from_a_hand_back_friction_section(self):
        """A hand-back entry comes back with every D2 field and its file — a dropped field is a note nobody can act on (rule 1)."""
        path = self.given_handback(entry("F3", date="2026-12-10", kind="env", title="Build waited on a prompt",
                                         minutes_lost="15", owner_minutes="5",
                                         what_happened="the build waited on a prompt",
                                         cause="a sandbox prompt nobody answered",
                                         evidence="evidence/U1-build.log", suggested_fix="a profile note"))

        report = self.gather()

        self.assertEqual(report["entries"], [{
            "file": path, "source": "handback", "id": "F3", "date": "2026-12-10", "kind": "env",
            "title": "Build waited on a prompt", "minutes_lost": 15, "owner_minutes": 5,
            "what_happened": "the build waited on a prompt", "cause": "a sandbox prompt nobody answered",
            "evidence": "evidence/U1-build.log", "suggested_fix": "a profile note", "copies": None,
            "standing": "new", "issue": None}])
        self.assertEqual(report["unreadable"], [])

    def test_reads_an_intake_entry_as_source_intake__with_no_copy_mark(self):
        """An intake's §9 entry is read and named as an intake's — the intake reviewer's additions would vanish (rule 1)."""
        path = self.given_intake(entry("F1", kind="robowright"))

        report = self.gather()

        self.assertEqual([(e["file"], e["source"], e["id"], e["kind"], e["copies"]) for e in report["entries"]],
                         [(path, "intake", "F1", "robowright", None)])

    def test_reads_a_change_description_entry_as_source_change_description(self):
        """A direct build's change description is the third place — a direct build's friction would go unread (rule 1)."""
        path = self.given_change_description(entry("F1", kind="process"))

        report = self.gather()

        self.assertEqual([(e["file"], e["source"], e["id"], e["kind"]) for e in report["entries"]],
                         [(path, "change-description", "F1", "process")])

    def test_reads_a_lead_log_entry_as_source_lead_log__the_whole_file_being_its_section(self):
        """A Lead log needs no section heading, its title is lead-in — the Lead's own notes, the main Owner-minutes source, would be lost (rules 1, 5)."""
        path = self.given_lead_log(entry("F1", date="2026-12-11", kind="process", title="Owner answered a prompt",
                                         owner_minutes="5"))

        report = self.gather()

        self.assertEqual([(e["file"], e["source"], e["id"], e["title"], e["owner_minutes"]) for e in report["entries"]],
                         [(path, "lead-log", "F1", "Owner answered a prompt", 5)])
        self.assertEqual(report["unreadable"], [])

    def test_owner_minutes_come_back_as_none_given__when_the_field_is_absent(self):
        """No Owner-minutes line is none given — reading it as 0 would claim the Owner spent nothing (rule 1, D2)."""
        self.given_handback(entry("F1"))

        report = self.gather()

        self.assertIsNone(report["entries"][0]["owner_minutes"])

    def test_every_field_that_may_be_unknown_comes_back_unknown(self):
        """`unknown` is a valid value for minutes, Owner minutes, cause, evidence and fix — an honest note would be refused (rule 1, D2)."""
        self.given_handback(entry("F1", minutes_lost="unknown", owner_minutes="unknown", cause="unknown",
                                  evidence="unknown", suggested_fix="unknown"))

        report = self.gather()

        e = report["entries"][0]
        self.assertEqual((e["minutes_lost"], e["owner_minutes"], e["cause"], e["evidence"], e["suggested_fix"]),
                         ("unknown", "unknown", "unknown", "unknown", "unknown"))
        self.assertEqual(report["unreadable"], [])

    def test_joins_an_indented_continuation_line_to_its_field_with_one_space(self):
        """A wrapped field reads as one value — a long note would be refused or cut at its first line (design: continuation)."""
        self.given_handback(entry("F1", what_happened="the build waited\n  on a sandbox prompt"))

        report = self.gather()

        self.assertEqual(report["entries"][0]["what_happened"], "the build waited on a sandbox prompt")

    def test_lists_entries_by_file_path_then_line(self):
        """Entries come in path order, then file order — two runs over the same records would list them differently (design)."""
        handback = self.given_handback(entry("F2") + entry("F1"), session=OTHER_SESSION)
        intake = self.given_intake(entry("F4"), session=SESSION)

        report = self.gather()

        self.assertEqual(located(report), [(intake, "F4"), (handback, "F2"), (handback, "F1")])

    def test_finds_the_friction_section__whatever_the_heading_s_case(self):
        """The section heading matches in any case — a capitalised heading would hide every entry under it (design)."""
        self.given_file(self.sessions / SESSION / "INTAKE.md", "# INTAKE\n\n## 9. SYSTEM FRICTION\n\n" + entry("F1"))

        report = self.gather()

        self.assertEqual(ids(report), ["F1"])


# ------------------------------------------------------------ R2 · none, and no section, are zero entries and no error

class NoneAndNoSectionTests(FrictionCase):
    def test_reads_zero_entries_and_reports_nothing__from_a_section_that_says_none(self):
        """`None.` is a valid answer — every quiet session would be reported as unreadable (rule 2)."""
        self.given_handback("None.\n")

        report = self.gather()

        self.assertEqual((report["entries"], report["unreadable"]), ([], []))

    def test_reads_zero_entries_and_reports_nothing__from_a_hand_back_with_no_friction_section(self):
        """A hand-back from before this unit is no error — every old session would be flagged (rule 2)."""
        self.given_file(self.sessions / SESSION / "HANDBACK.md",
                        "# HANDBACK — sample-012-note-autosave → Lead\n\n"
                        "## 1. Read this first\n\nNotes save as you type.\n\n"
                        "## 3. Behaviour changes\n\n### U1 · Save notes as you type\n\n- **Status:** done\n")

        report = self.gather()

        self.assertEqual((report["entries"], report["unreadable"]), ([], []))


# ------------------------------------------------------------ R3 · an unreadable entry is reported by file and line, its neighbours read

class UnreadableTests(FrictionCase):
    def test_reports_an_entry_whose_kind_is_not_one_of_the_three__and_reads_its_neighbours(self):
        """An unknown kind is reported at its heading and the rest still read — one bad note would hide or take its neighbours (rule 3)."""
        path = self.given_handback(entry("F1") + entry("F2", kind="tooling") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_minutes_lost_that_are_neither_a_whole_number_nor_unknown(self):
        """`about 15` is refused — a guessed number would be summed as if measured (rule 3)."""
        path = self.given_handback(entry("F1") + entry("F2", minutes_lost="about 15") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_minutes_lost_written_in_non_ascii_digits(self):
        """Minutes are plain ASCII digits only — a digit-class check would let other scripts' digits through (brief invariant)."""
        path = self.given_handback(entry("F1") + entry("F2", minutes_lost="１５") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_minutes_lost_too_long_to_be_a_count__and_reads_its_neighbours(self):
        """Seven digits or more is refused — an over-long number stops int() and the whole report is lost (rule 3)."""
        path = self.given_handback(entry("F1") + entry("F2", minutes_lost="9" * 5000) + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_owner_minutes_that_are_neither_a_whole_number_nor_unknown(self):
        """`a few` Owner minutes is refused — the Owner's time would be reported as a number nobody wrote (rule 3)."""
        path = self.given_handback(entry("F1") + entry("F2", owner_minutes="a few") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_a_date_that_is_not_on_the_calendar(self):
        """2026-02-30 is refused — a shape-only date check would pass a day that never was (rule 3)."""
        path = self.given_handback(entry("F1") + entry("F2", date="2026-02-30") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_a_date_not_written_yyyy_mm_dd(self):
        """20261210 is refused — a lenient date parser would take a form the entry form does not have (design)."""
        path = self.given_handback(entry("F1") + entry("F2", date="20261210") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_an_entry_missing_a_required_field(self):
        """An entry with no Cause is refused — a half-written note would pass as complete (design)."""
        path = self.given_handback(entry("F1") + entry("F2", cause=None) + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_an_entry_with_a_field_the_form_does_not_have(self):
        """A `Severity` field is refused — a misspelt field would be dropped without a word (design)."""
        path = self.given_handback(entry("F1") + entry("F2", extra=["- **Severity:** high"]) + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_an_entry_that_repeats_a_field(self):
        """Two Cause lines are refused — one of the two would be lost without a word (design)."""
        path = self.given_handback(entry("F1") + entry("F2", extra=["- **Cause:** a second cause"]) + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_a_line_that_is_neither_a_field_nor_a_continuation__indented_one_space(self):
        """A line indented one space is stray, not a continuation — text would be dropped or glued to the wrong field (design)."""
        # One leading space: a continuation needs at least two.
        path = self.given_handback(entry("F1") + entry("F2", extra=[" the build hung again"]) + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_the_later_entry__when_a_file_repeats_an_id(self):
        """A repeated id is reported at the repeat and the first kept — a copy mark naming the id would be ambiguous (design; assumed Q1)."""
        path = self.given_handback(entry("F1", what_happened="the first F1")
                                   + entry("F1", what_happened="the second F1") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual([(e["id"], e["what_happened"]) for e in report["entries"]],
                         [("F1", "the first F1"), ("F3", "the build waited on a prompt")])

    def test_reports_a_heading_inside_the_section_not_in_the_entry_form(self):
        """`### F2 2026-12-10 env` is reported, not skipped — an entry with a mistyped heading would vanish (design)."""
        path = self.given_handback(entry("F1") + entry("F2", heading="### F2 2026-12-10 env") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_a_copy_mark_that_is_not_an_entry_id(self):
        """`Copies: HANDBACK F2` is refused — an id of the wrong shape would be looked up as if it were one (design; assumed Q4)."""
        path = self.given_intake(entry("F1") + entry("F2", copies="HANDBACK F2") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])

    def test_reports_a_copy_mark_outside_an_intake(self):
        """A hand-back entry carrying Copies is refused — a field the place does not have would pass unseen (design; assumed Q2)."""
        path = self.given_handback(entry("F1") + entry("F2", copies="F1") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])


# ------------------------------------------------------------ Hotspot · headings inside text, and the section ended early

class SectionBoundaryTests(FrictionCase):
    def test_keeps_an_indented_heading_as_entry_text__and_the_section_open(self):
        """An indented `## …` is text — it would end the section early and drop every entry after it (brief hotspot)."""
        self.given_handback(entry("F1", what_happened="the log ended with\n  ## 12. Notes") + entry("F2"))

        report = self.gather()

        self.assertEqual([(e["id"], e["what_happened"]) for e in report["entries"]],
                         [("F1", "the log ended with ## 12. Notes"), ("F2", "the build waited on a prompt")])
        self.assertEqual(report["unreadable"], [])

    def test_reports_an_entry_heading_left_outside_the_section_by_a_stray_level_2_heading(self):
        """An entry after a stray `##` is reported as outside the section — it would be dropped without a word (brief hotspot)."""
        # Lines 5-11 F1, 12 `## Aside`, 13 blank, 14 F2's heading.
        path = self.given_handback(entry("F1") + "## Aside\n\n" + entry("F2"))

        report = self.gather()

        self.assertEqual(ids(report), ["F1"])
        self.assertEqual(self.unreadable_at(report), [(path, 14)])
        self.assertIn("outside", self.reason(report))

    def test_ends_an_entry_at_a_blank_line__so_the_intake_s_closing_line_is_not_entry_text(self):
        """The intake prompt ends INTAKE.md with a READY line after §9 — every intake's last entry would be unreadable (design)."""
        self.given_intake(entry("F1") + "READY\n")

        report = self.gather()

        self.assertEqual(ids(report), ["F1"])
        self.assertEqual(report["unreadable"], [])

    def test_reports_a_field_line_cut_off_from_its_entry_by_a_blank_line(self):
        """A blank between fields leaves the rest outside the entry — the field would vanish without a word (design)."""
        # Line 5 heading, 6-8 three fields, 9 blank, 10 `- **Evidence:**`, 11 `- **Suggested fix:**`.
        text = entry("F1").replace("- **Evidence:**", "\n- **Evidence:**")
        path = self.given_handback(text)

        report = self.gather()

        self.assertEqual(ids(report), [])
        self.assertEqual(self.unreadable_at(report), [(path, 5), (path, 10), (path, 11)])


# ------------------------------------------------------------ R4 · an intake copy of a read hand-back entry counts once (D3)

class CopyTests(FrictionCase):
    def test_lists_an_intake_copy_under_copied_and_not_in_entries__when_its_hand_back_entry_was_read(self):
        """An intake entry copying a read hand-back entry counts once — every reported problem would count twice (rule 4, D3)."""
        handback = self.given_handback(entry("F2"))
        intake = self.given_intake(entry("F1", copies="F2"))

        report = self.gather()

        self.assertEqual(located(report), [(handback, "F2")])
        self.assertEqual(report["copied"], [{"file": intake, "id": "F1", "copies": {"file": handback, "id": "F2"}}])

    def test_keeps_an_intake_copy_in_entries__when_the_hand_back_has_no_entry_with_that_id(self):
        """A copy mark naming an id the hand-back lacks keeps the intake entry — the only record of the problem would be dropped (rule 4 boundary)."""
        handback = self.given_handback(entry("F1"))
        intake = self.given_intake(entry("F1", copies="F2"))

        report = self.gather()

        self.assertEqual([(e["file"], e["id"], e["copies"]) for e in report["entries"]],
                         [(handback, "F1", None), (intake, "F1", "F2")])
        self.assertEqual(report["copied"], [])

    def test_keeps_an_intake_copy_in_entries__when_the_hand_back_entry_it_names_is_unreadable(self):
        """A copy of an unreadable hand-back entry stays — the problem would be counted nowhere (design: "read (readable)")."""
        handback = self.given_handback(entry("F1") + entry("F2", kind="tooling"))
        intake = self.given_intake(entry("F1", copies="F2"))

        report = self.gather()

        self.assertEqual(located(report), [(handback, "F1"), (intake, "F1")])
        self.assertEqual(report["copied"], [])
        self.assertEqual(self.unreadable_at(report), [(handback, 12)])

    def test_keeps_an_intake_copy_in_entries__when_only_another_session_s_hand_back_has_that_id(self):
        """The copy is looked up in its own session's hand-back only — ids are local, so another session's F2 would swallow it (design)."""
        other = self.given_handback(entry("F2"), session=OTHER_SESSION)
        intake = self.given_intake(entry("F1", copies="F2"), session=SESSION)

        report = self.gather()

        self.assertEqual(located(report), [(intake, "F1"), (other, "F2")])
        self.assertEqual(report["copied"], [])


# ------------------------------------------------------------ R5 · each root resolves as the existing scripts resolve it

class RootTests(FrictionCase):
    def test_reads_sessions_and_projects_and_names_no_friction_root__when_nothing_names_one(self):
        """With no friction root the other two are read and it exits 0 — a machine without the key would lose every note (rule 5, D5)."""
        self.given_handback(entry("F1"))
        self.given_change_description(entry("F1"))

        report = self.gather(f"--sessions-root={self.sessions}", f"--projects-root={self.projects}", roots=False)

        self.assertEqual(report["roots"], {"sessions": str(self.sessions), "projects": str(self.projects), "friction": None,
                                           "accounting": beside_accounting(self.sessions)})
        self.assertEqual(sorted(e["source"] for e in report["entries"]), ["change-description", "handback"])

    def test_the_sessions_root_flag_wins_over_ROBOWRIGHT_SESSIONS_ROOT(self):
        """The flag beats the environment — a stale variable would point every run at the wrong sessions (rule 5)."""
        path = self.given_handback(entry("F1"))
        other = self.root / "other-sessions"
        self.given_handback(entry("F2"), root=other)

        report = self.gather(env=dict(self.env, ROBOWRIGHT_SESSIONS_ROOT=str(other)))

        self.assertEqual(report["roots"]["sessions"], str(self.sessions))
        self.assertEqual(located(report), [(path, "F1")])

    def test_ROBOWRIGHT_PROJECTS_ROOT_wins_over_launch_json(self):
        """The environment beats launch.json for the projects root — as owner_git.py resolves it; a test or a Lead override would be ignored (rule 5)."""
        self.given_launch_json(projects_root="~/launch-projects")
        self.given_change_description(entry("F2"), root=self.home / "launch-projects")
        path = self.given_change_description(entry("F1"))

        report = self.gather(roots=False, env=dict(self.env, ROBOWRIGHT_PROJECTS_ROOT=str(self.projects)))

        self.assertEqual(report["roots"]["projects"], str(self.projects))
        self.assertEqual(located(report), [(path, "F1")])

    def test_reads_every_root_launch_json_names__with_a_leading_tilde_as_HOME(self):
        """launch.json's three roots are read, `~/` against HOME — the machine's own setting would be ignored (rule 5)."""
        self.given_launch_json(sessions_root="~/sessions", projects_root="~/projects", friction_root="~/friction")
        self.given_handback(entry("F1"), root=self.home / "sessions")
        self.given_change_description(entry("F1"), root=self.home / "projects")
        self.given_lead_log(entry("F1"), root=self.home / "friction")

        report = self.gather(roots=False)

        self.assertEqual(report["roots"], {"sessions": str(self.home / "sessions"), "projects": str(self.home / "projects"),
                                           "friction": str(self.home / "friction"),
                                           "accounting": beside_accounting(self.home / "sessions")})
        self.assertEqual(sorted(e["source"] for e in report["entries"]), ["change-description", "handback", "lead-log"])

    def test_reads_lead_logs_under_ROBOWRIGHT_FRICTION_ROOT__without_the_flag(self):
        """$ROBOWRIGHT_FRICTION_ROOT names the friction root — a Lead's log would go unread when the variable is how it was set (rule 5)."""
        path = self.given_lead_log(entry("F1"))

        report = self.gather(roots=False, env=dict(self.env, ROBOWRIGHT_FRICTION_ROOT=str(self.friction)))

        self.assertEqual(report["roots"]["friction"], str(self.friction))
        self.assertEqual([(e["file"], e["source"]) for e in report["entries"]], [(path, "lead-log")])


# ------------------------------------------------------------ R6 · entry text leaves only inside JSON; no control byte reaches the terminal

class OutputSafetyTests(FrictionCase):
    def test_no_control_byte_reaches_stdout_or_stderr__when_an_entry_holds_one(self):
        """An ESC in entry text comes out escaped — a session could write bytes the Owner's terminal acts on (rule 6; stderr assumed Q6)."""
        self.given_handback(entry("F1", what_happened="the log held \x1b here"))

        done = self.run_command("gather", *self.root_flags())

        self.assertEqual(done.returncode, 0, repr(done.stderr))
        self.assertIsNone(re.search(rb"[\x00-\x1f]", done.stdout[:-1]), repr(done.stdout))
        self.assertEqual(done.stdout[-1:], b"\n")
        self.assertNotIn(b"\x1b", done.stderr)

    def test_entry_text_with_a_control_byte_a_quote_and_a_backslash_comes_back_intact(self):
        """Any entry text round-trips through valid JSON — a quote or backslash would break the output or change the note (rule 6)."""
        self.given_handback(entry("F1", what_happened='the log held \x1b, a "quote" and a \\ backslash'))

        report = self.gather()

        self.assertEqual(report["entries"][0]["what_happened"], 'the log held \x1b, a "quote" and a \\ backslash')


# ------------------------------------------------------------ D8 and regular files only · gather writes nothing and opens only regular files

class ReadOnlyTests(FrictionCase):
    def test_leaves_every_file_under_the_roots_and_home_unchanged(self):
        """gather writes nothing — a read-only command that edits a session folder breaks append-only notes (D8)."""
        self.given_launch_json(friction_root="~/friction")
        self.given_handback(entry("F1"))
        self.given_intake(entry("F1", copies="F1"))
        self.given_change_description(entry("F1"))
        self.given_lead_log(entry("F1"))
        before = self.tree()

        self.gather()

        self.assertEqual(self.tree(), before)

    def test_reports_a_fifo_at_a_hand_back_s_name_without_opening_it__and_reads_the_rest(self):
        """A FIFO named HANDBACK.md is reported, not opened — a session could hang the command forever (design; assumed Q3)."""
        fifo = self.sessions / SESSION / "HANDBACK.md"
        fifo.parent.mkdir()
        os.mkfifo(fifo)
        other = self.given_handback(entry("F1"), session=OTHER_SESSION)

        report = self.gather()

        self.assertEqual(located(report), [(other, "F1")])
        self.assertEqual(self.unreadable_at(report), [(str(fifo), None)])
        self.assertIn("fifo", self.reason(report))

    def test_reports_a_symlink_at_a_hand_back_s_name_without_following_it(self):
        """A symlink named HANDBACK.md is reported, not followed — a session could make the command read any file on the machine (design; assumed Q3)."""
        target = self.given_handback(entry("F1"), root=self.root / "elsewhere")
        link = self.sessions / SESSION / "HANDBACK.md"
        link.parent.mkdir()
        link.symlink_to(target)

        report = self.gather()

        self.assertEqual(report["entries"], [])
        self.assertEqual(self.unreadable_at(report), [(str(link), None)])
        self.assertIn("symlink", self.reason(report))


# ------------------------------------------------------------ usage

class CommandTests(FrictionCase):
    def test_exits_2_on_a_flag_it_does_not_know(self):
        """A misspelt flag is a usage error — a typo'd root would silently read nothing (design)."""
        done = self.run_command("gather", f"--sessions-roots={self.sessions}")

        self.assertEqual(done.returncode, 2)

    def test_exits_2_on_a_subcommand_it_does_not_know(self):
        """An unknown subcommand is a usage error — a caller would take silence for an empty gather (design)."""
        done = self.run_command("collect")

        self.assertEqual(done.returncode, 2)


# ------------------------------------------------------------ U1 carry-overs · the minutes bound and a long heading

class MinutesBoundTests(FrictionCase):
    def test_reads_minutes_lost_of_999999__the_longest_count_the_form_takes(self):
        """Six digits is a count — a bound one digit short would drop a real, if large, number (U1 gate; carry-over)."""
        self.given_handback(entry("F1", minutes_lost="999999"))

        report = self.gather()

        self.assertEqual([(e["id"], e["minutes_lost"]) for e in report["entries"]], [("F1", 999999)])
        self.assertEqual(report["unreadable"], [])

    def test_reports_minutes_lost_of_1000000_as_unreadable__and_reads_its_neighbours(self):
        """Seven digits is no count of minutes — the bound would let any length through to int() (U1 gate; carry-over)."""
        path = self.given_handback(entry("F1") + entry("F2", minutes_lost="1000000") + entry("F3"))

        report = self.gather()

        self.assertEqual(self.unreadable_at(report), [(path, 12)])
        self.assertEqual(ids(report), ["F1", "F3"])


class LongHeadingTests(FrictionCase):
    def test_reads_a_heading_whose_title_trails_50000_spaces__with_the_title_stripped(self):
        """A title followed by a long run of spaces comes back stripped — the spaces would ride into every report that shows the title (U1 gate; carry-over)."""
        self.given_handback(entry("F1", heading="### F1 · 2026-12-10 · env · Build waited on a prompt" + " " * 50000))

        report = self.gather()

        self.assertEqual([(e["id"], e["title"]) for e in report["entries"]], [("F1", "Build waited on a prompt")])

    def test_reads_a_heading_whose_title_words_are_200000_spaces_apart__in_time(self):
        """Spaces inside a title read inside the 30 s timeout — a lazy title match before ` *$` backtracks over every space, about a minute at this length (U1 gate; held-out)."""
        self.given_handback(entry("F1", heading="### F1 · 2026-12-10 · env · Build waited" + " " * 200000 + "on a prompt"))

        report = self.gather()

        self.assertEqual(ids(report), ["F1"])
        self.assertTrue(report["entries"][0]["title"].startswith("Build waited "), report["entries"][0]["title"][:40])
        self.assertTrue(report["entries"][0]["title"].endswith(" on a prompt"), report["entries"][0]["title"][-40:])


# ================================================================== U2 · signals, the register, standing
#
# gather also reads <sessions>/*/run.json and events.jsonl, <accounting root>/records.jsonl and
# <friction root>/issues.json, and adds `roots.accounting`, `signals`, `unread` and `issues`, and
# `standing` and `issue` on every entry; `--all` shows history and wont-fix too. `friction.py issue
# new|link|resolve|wont-fix` is the register's only writer.

SEARCH = "sample-020-search-index"
TAGS = "sample-021-tag-filter"
EXPORT = "sample-022-export-pdf"
OFFLINE = "sample-023-offline-mode"
SHARE = "sample-024-share-sheet"

TITLE = "Sandbox prompts stall the build"
CAUSE = "a sandbox prompt nobody answered"
NEW_ISSUE = (f"--title={TITLE}", "--kind=env", f"--cause={CAUSE}")


def unit(id="U1", gate_attempts=1, mutation_rounds=1):
    """A run.json unit; the defaults sit under every ceiling given_session sets (3 gate attempts, 4 mutation rounds)."""
    return {"id": id, "title": "Save notes as you type", "kind": "behavior", "status": "doing",
            "gate_attempts": gate_attempts, "mutation_rounds": mutation_rounds}


def event(name, **facts):
    """One events.jsonl record as session-state.py writes it; `facts` adds code, unit and the like."""
    return dict({"n": 1, "at": "2026-12-10T09:00:00Z", "event": name, "machine": "session"}, **facts)


def refused(name, guard):
    """A refused event as session-state.py logs it: no code, `refused`, the guard and why."""
    return event(name, refused=True, guard=guard, why="the rule the guard checks did not hold")


def rebrief(n):
    return {"n": n, "at": "2026-12-10T10:00:00Z", "by": "planner", "verdict": "recut", "why": "a unit was too large",
            "stop_code": "verification-failed"}


def issue(id="I1", status="open", fix=None, date=None, sources=(), title=TITLE, kind="env", cause=CAUSE):
    return {"id": id, "title": title, "kind": kind, "cause": cause, "status": status, "fix": fix, "date": date,
            "sources": list(sources)}


def resolved(id, date, sources, status="resolved"):
    return issue(id, status=status, fix="sample#12", date=date, sources=sources)


def beside_accounting(sessions):
    """`accounting` beside the sessions root, links resolved: run-cost.py's fallback when nothing names an accounting root."""
    return str(Path(os.path.realpath(sessions)).parent / "accounting")


def from_entry(file, entry_id):
    return {"file": file, "entry": entry_id}


def from_signal(session, signal):
    return {"session": session, "signal": signal}


def standings(report):
    return [(e["id"], e["standing"], e["issue"]) for e in report["entries"]]


def issue_ids(report):
    return sorted(i["id"] for i in report["issues"])


class U2Case(FrictionCase):
    """FrictionCase plus an empty scratch accounting root beside the sessions root, named by flag in gather()."""

    def setUp(self):
        super().setUp()
        self.accounting = self.root / "accounting"
        self.accounting.mkdir()
        self.register_path = self.friction / "issues.json"

    def root_flags(self):
        return super().root_flags() + [f"--accounting-root={self.accounting}"]

    # ------------------------------------------------------------ given

    def given_session(self, name=SESSION, events=(), project="sample", phase="implement", units=None,
                      max_gate_attempts=3, max_mutation_rounds=4, extra_used=1, max_extra=2, rebriefs=()):
        """<sessions>/<name>/run.json, and events.jsonl holding `events` (None: no events.jsonl). The defaults hit no ceiling."""
        run = {"ticket": name, "project": project, "phase": phase, "max_gate_attempts": max_gate_attempts,
               "verification": {"max_mutation_rounds_per_unit": max_mutation_rounds,
                                "max_extra_review_subagents": max_extra, "extra_review_subagents_used": extra_used},
               "rebriefs": list(rebriefs), "units": [unit()] if units is None else units, "stop_reason": None}
        self.given_file(self.sessions / name / "run.json", json.dumps(run, indent=2) + "\n")
        if events is not None:
            self.given_file(self.sessions / name / "events.jsonl", "".join(json.dumps(e) + "\n" for e in events))
        return name

    def given_spend(self, name, *requests, project="sample", scope="session", ledger=None):
        """One accounting record naming the session `name` per value in `requests`, appended to <ledger>/records.jsonl."""
        path = (ledger or self.accounting) / "records.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for count in requests:
                handle.write(json.dumps({"scope": scope, "at": "2026-12-10T12:00:00Z", "source": "hook",
                                         "project": project, "unit": name, "unit_id": "U1" if scope == "unit" else None,
                                         "role": "worker", "model": "opus", "requests": count}) + "\n")

    def given_finished(self, name, *requests, project="sample", phase="done", ledger=None):
        """A session in `phase` (done unless named) of `project`, with one session-scope record per `requests` value."""
        self.given_session(name, project=project, phase=phase)
        self.given_spend(name, *requests, project=project, ledger=ledger)

    def given_register(self, *issues, schema=1):
        return self.given_file(self.register_path, json.dumps({"schema": schema, "issues": list(issues)}, indent=2) + "\n")

    # ------------------------------------------------------------ when

    def run_issue(self, verb, *flags, env=None, root=True):
        """`friction.py issue <verb>` with the scratch friction root by flag (root=False: none)."""
        return self.run_command("issue", verb, *([f"--friction-root={self.friction}"] if root else []), *flags, env=env)

    # ------------------------------------------------------------ then

    def written(self, done):
        """The issue a write printed, after checking it exited 0 and printed exactly {"issue": ...}."""
        self.assertEqual(done.returncode, 0, repr(done.stderr))
        printed = json.loads(done.stdout)
        self.assertEqual(list(printed), ["issue"])
        return printed["issue"]

    def register(self):
        return json.loads(self.register_path.read_text())

    def assertRefused(self, done, word):
        """Exit 2, nothing on stdout, one stderr line starting `refused:` that names `word` (any case)."""
        self.assertEqual(done.returncode, 2, repr(done.stderr))
        self.assertEqual(done.stdout, b"")
        lines = done.stderr.decode("utf-8", "replace").strip().split("\n")
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("refused:"), lines)
        self.assertIn(word.lower(), lines[0].lower())

    def signals_of(self, report, type):
        return [s for s in report["signals"] if s["type"] == type]

    def unread_sessions(self, report):
        """[session] of every unread item, each checked to carry a non-empty reason."""
        for item in report["unread"]:
            self.assertIsInstance(item["reason"], str)
            self.assertTrue(item["reason"], item)
        return [item["session"] for item in report["unread"]]

    def changed(self, before, after):
        """Paths added, removed or rewritten between two tree() snapshots."""
        gone = object()
        return sorted(p for p in set(before) | set(after) if before.get(p, gone) != after.get(p, gone))


# ------------------------------------------------------------ U2 design · the report's new keys and the accounting root

class GatherShapeTests(U2Case):
    def test_adds_signals_unread_issues_and_the_accounting_root__beside_u1_s_keys(self):
        """The report carries the new keys, empty when nothing is there — a caller indexing them would crash on a quiet machine (design)."""
        report = self.gather()

        self.assertEqual(sorted(report), ["copied", "entries", "issues", "roots", "signals", "unread", "unreadable"])
        self.assertEqual(report["roots"]["accounting"], str(self.accounting))
        self.assertEqual((report["signals"], report["unread"], report["issues"]), ([], [], []))

    def test_reads_the_ledger_under_ROBOWRIGHT_ACCOUNTING_ROOT__without_the_flag(self):
        """$ROBOWRIGHT_ACCOUNTING_ROOT names the accounting root — spend outliers would vanish where the variable sets it (design; brief U1 rule 5)."""
        ledger = self.root / "env-accounting"
        self.given_finished(SEARCH, 100, ledger=ledger)
        self.given_finished(TAGS, 110, ledger=ledger)
        self.given_finished(EXPORT, 120, ledger=ledger)
        self.given_finished(OFFLINE, 400, ledger=ledger)

        report = self.gather(f"--sessions-root={self.sessions}", roots=False,
                             env=dict(self.env, ROBOWRIGHT_ACCOUNTING_ROOT=str(ledger)))

        self.assertEqual(report["roots"]["accounting"], str(ledger))
        self.assertEqual([s["session"] for s in self.signals_of(report, "spend-outlier")], [OFFLINE])

    def test_reads_launch_json_s_accounting_root__with_a_leading_tilde_as_HOME(self):
        """launch.json's accounting_root is read, `~/` against HOME — the machine's own ledger would be ignored (design; brief U1 rule 5)."""
        self.given_launch_json(accounting_root="~/accounting")

        report = self.gather(f"--sessions-root={self.sessions}", roots=False)

        self.assertEqual(report["roots"]["accounting"], str(self.home / "accounting"))

    def test_reads_the_ledger_in_accounting_beside_the_sessions_root__when_nothing_names_an_accounting_root(self):
        """No flag, variable or key falls back to `accounting` beside the sessions root, as run-cost.py resolves it — a machine with no accounting_root would see no spend outlier (brief U1 rule 5)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 400)

        report = self.gather(f"--sessions-root={self.sessions}", roots=False)

        self.assertEqual(report["roots"]["accounting"], beside_accounting(self.sessions))
        self.assertEqual([s["session"] for s in self.signals_of(report, "spend-outlier")], [OFFLINE])

    def test_flags_no_outlier_and_exits_0__when_the_accounting_root_holds_no_ledger(self):
        """An accounting root with no records.jsonl is no spend on record — a missing ledger must not stop the gather (rule 2, design)."""
        self.given_finished(SEARCH)
        self.given_finished(TAGS)
        self.given_finished(EXPORT)
        self.given_finished(OFFLINE)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [])


# ------------------------------------------------------------ U2 R1 · each signal, with its session's name and the fact behind it

class SignalTests(U2Case):
    def test_reports_one_stop_signal_per_stop_event__each_with_its_code(self):
        """Two verification-failed stops are two stop signals naming the session — a repeated stop is how a stuck session shows (rule 1)."""
        self.given_session(events=[event("stop", code="verification-failed"), event("stop", code="verification-failed")])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "stop", "code": "verification-failed"},
                                             {"session": SESSION, "type": "stop", "code": "verification-failed"}])
        self.assertEqual(report["unread"], [])

    def test_reports_a_ceiling_hit__when_a_unit_s_gate_attempts_equal_the_maximum(self):
        """gate_attempts 3 under max_gate_attempts 3 is one ceiling hit naming the unit — a unit that ran out of tries would look normal (rule 1)."""
        self.given_session(max_gate_attempts=3, units=[unit("U1", gate_attempts=3)])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "ceiling", "unit": "U1", "ceiling": "gate_attempts"}])

    def test_reports_no_signal__when_a_unit_s_gate_attempts_are_under_the_maximum(self):
        """gate_attempts 2 under 3 is no signal — every retried unit would read as a ceiling hit (rule 1)."""
        self.given_session(max_gate_attempts=3, units=[unit("U1", gate_attempts=2)])

        report = self.gather()

        self.assertEqual(report["signals"], [])

    def test_reports_the_unit_at_the_ceiling__among_units_under_it(self):
        """With max_gate_attempts 5 only the unit at 5 is a hit — a hard-coded 3, or the wrong unit named, sends the builder to the wrong place (rule 1; held-out)."""
        self.given_session(max_gate_attempts=5, units=[unit("U1", gate_attempts=3), unit("U3", gate_attempts=5)])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "ceiling", "unit": "U3", "ceiling": "gate_attempts"}])

    def test_reports_a_ceiling_hit__when_a_unit_s_mutation_rounds_equal_the_maximum(self):
        """mutation_rounds 4 under max 4 is a ceiling hit — a unit whose tests never settled would go unseen (rule 1, D7)."""
        self.given_session(max_mutation_rounds=4, units=[unit("U1", mutation_rounds=4)])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "ceiling", "unit": "U1", "ceiling": "mutation_rounds"}])

    def test_reports_no_signal__when_a_unit_s_mutation_rounds_are_under_the_maximum(self):
        """mutation_rounds 3 under 4 is no signal — every mutated unit would read as a ceiling hit (rule 1, D7)."""
        self.given_session(max_mutation_rounds=4, units=[unit("U1", mutation_rounds=3)])

        report = self.gather()

        self.assertEqual(report["signals"], [])

    def test_reports_no_ceiling_hit__when_the_maximum_is_zero(self):
        """0 gate attempts, 0 rounds and 0 extra reviews under maximums of 0 are no hit — every docs unit would read as a ceiling hit (finish review)."""
        self.given_session(max_gate_attempts=0, max_mutation_rounds=0, extra_used=0, max_extra=0,
                           units=[unit("U1", gate_attempts=0, mutation_rounds=0)])

        report = self.gather()

        self.assertEqual(report["signals"], [])

    def test_reports_a_ceiling_hit_with_no_unit__when_extra_review_subagents_used_equal_the_maximum(self):
        """Extra review subagents 2 of 2 is a session-wide ceiling hit — the reviews' budget running out would go unseen (rule 1, D7)."""
        self.given_session(extra_used=2, max_extra=2)

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "ceiling", "unit": None,
                                              "ceiling": "extra_review_subagents"}])

    def test_reports_a_refused_event_with_its_event_and_guard(self):
        """A refused line is a signal naming the event and the guard — a session fighting the state tool would look smooth (rule 1, D7)."""
        self.given_session(events=[refused("handback", "handback-exists")])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "refused", "event": "handback",
                                              "guard": "handback-exists"}])

    def test_reports_a_refused_stop_as_refused_only__not_as_a_stop(self):
        """A stop the state tool refused never happened — counting it as a stop would invent one (rule 1, design "not refused")."""
        self.given_session(events=[refused("stop", "stop-code-known")])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "refused", "event": "stop", "guard": "stop-code-known"}])

    def test_reports_a_gate_hold_with_its_unit(self):
        """Each gate-hold is a signal naming the unit — a unit held at the gate would go unseen (rule 1, D7)."""
        self.given_session(events=[event("gate-hold", machine="unit", unit="U2")])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "gate-hold", "unit": "U2"}])

    def test_reports_one_rebrief_signal_per_rebriefs_entry__by_its_0_based_index(self):
        """Each run.json rebrief is a signal — a session the Planner had to re-cut twice would read as once or never (rule 1, D7)."""
        self.given_session(rebriefs=[rebrief(1), rebrief(2)])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "rebrief", "index": 0},
                                             {"session": SESSION, "type": "rebrief", "index": 1}])

    def test_reports_no_signal_for_ordinary_events(self):
        """Starts, gate advances and unit closes are no signal — every session would be all friction (rule 1, D7)."""
        self.given_session(events=[event("start"), event("gate-advance", machine="unit", unit="U1"),
                                   event("unit-close", machine="unit", unit="U1")])

        report = self.gather()

        self.assertEqual(report["signals"], [])

    def test_lists_signals_by_session_then_type_then_file_order(self):
        """Signals come session by session in a fixed type order — two runs over the same records would list them differently (design)."""
        self.given_session(OTHER_SESSION, events=[event("stop", code="one-way-door")])
        self.given_session(SESSION, max_gate_attempts=3, units=[unit("U1", gate_attempts=3)], rebriefs=[rebrief(1)],
                           events=[event("gate-hold", machine="unit", unit="U1"), event("stop", code="verification-failed"),
                                   refused("handback", "handback-exists"), event("stop", code="wall-hours")])

        report = self.gather()

        self.assertEqual(report["signals"], [
            {"session": SESSION, "type": "stop", "code": "verification-failed"},
            {"session": SESSION, "type": "stop", "code": "wall-hours"},
            {"session": SESSION, "type": "refused", "event": "handback", "guard": "handback-exists"},
            {"session": SESSION, "type": "gate-hold", "unit": "U1"},
            {"session": SESSION, "type": "rebrief", "index": 0},
            {"session": SESSION, "type": "ceiling", "unit": "U1", "ceiling": "gate_attempts"},
            {"session": OTHER_SESSION, "type": "stop", "code": "one-way-door"}])


# ------------------------------------------------------------ U2 R2 · a spend outlier, against the same project's other finished sessions

class SpendOutlierTests(U2Case):
    def test_flags_the_400_request_session_and_no_other__among_100_110_120_400(self):
        """400 is over twice 110, the median of the other three; 100, 110 and 120 are not — a session that cost four times the norm would go unseen (rule 2)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 400)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [
            {"session": OFFLINE, "type": "spend-outlier", "project": "sample", "requests": 400, "median": 110}])

    def test_flags_none__when_the_project_has_three_finished_sessions_in_all(self):
        """Two others are too few to call a median — one costly session among three would be flagged on no baseline (rule 2, D7 floor)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(OFFLINE, 900)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [])

    def test_leaves_a_session_with_no_cost_on_record_out_of_the_count__so_two_others_flag_none(self):
        """A finished session with no records is not a zero — counting it would make three others and flag the 400 (rule 2)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(OFFLINE, 400)
        self.given_finished(EXPORT)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [])

    def test_sums_every_session_record_of_one_session_before_the_median(self):
        """150 + 250 is one session of 400, and 60 + 50 one of 110 — per-record counts would flag the wrong number (rule 2; brief landmine)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 60, 50)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 150, 250)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [
            {"session": OFFLINE, "type": "spend-outlier", "project": "sample", "requests": 400, "median": 110}])

    def test_counts_only_session_scope_records__not_unit_scope_records_naming_the_same_session(self):
        """Unit-scope records repeat a session's spend — adding them would double it and flag the 120 session as 620 (design)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 400)
        self.given_spend(EXPORT, 500, scope="unit")

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [
            {"session": OFFLINE, "type": "spend-outlier", "project": "sample", "requests": 400, "median": 110}])

    def test_neither_counts_nor_flags_a_session_whose_phase_is_not_done(self):
        """A stopped session of 900 is not finished — it would be flagged, and make three others for the rest (rule 2, D7 "phase is done")."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 900, phase="stopped")

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [])

    def test_counts_only_the_same_project_s_sessions(self):
        """Another project's session is not a sibling — counting it would make three others and flag the 400 (rule 2, D7 "same project")."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(OFFLINE, 400)
        self.given_finished(EXPORT, 120, project="sample-web")

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [])

    def test_flags_none__when_a_session_is_exactly_twice_the_median(self):
        """220 against a median of 110 is not more than twice — `>=` would flag a session at the line (rule 2, D7 "more than twice")."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 220)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [])

    def test_flags_a_session_one_request_over_twice_the_median(self):
        """221 against a median of 110 is more than twice — a bound off by one would hide the first real outlier (rule 2, D7)."""
        self.given_finished(SEARCH, 100)
        self.given_finished(TAGS, 110)
        self.given_finished(EXPORT, 120)
        self.given_finished(OFFLINE, 221)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [
            {"session": OFFLINE, "type": "spend-outlier", "project": "sample", "requests": 221, "median": 110}])

    def test_takes_the_mean_of_the_two_middle_values__when_the_others_are_an_even_count(self):
        """Among 200, 210, 220, 230 the median is 215 and 500 is over 430 — a low or high median would report a different baseline (rule 2; held-out; assumed Q1)."""
        self.given_finished(SEARCH, 200)
        self.given_finished(TAGS, 210)
        self.given_finished(EXPORT, 220)
        self.given_finished(SHARE, 230)
        self.given_finished(OFFLINE, 500)

        report = self.gather()

        self.assertEqual(self.signals_of(report, "spend-outlier"), [
            {"session": OFFLINE, "type": "spend-outlier", "project": "sample", "requests": 500, "median": 215}])


# ------------------------------------------------------------ U2 R3 · a session directory that cannot be read is named, and the rest still read

class UnreadSessionTests(U2Case):
    def test_names_a_session_with_no_events_jsonl_as_unread__and_reads_the_others(self):
        """No events.jsonl is named unread and the next session still read — one broken folder would hide every session (rule 3)."""
        self.given_session(SESSION, events=None)
        self.given_session(OTHER_SESSION, events=[event("stop", code="one-way-door")])

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])
        self.assertEqual(report["signals"], [{"session": OTHER_SESSION, "type": "stop", "code": "one-way-door"}])

    def test_still_reports_run_json_s_signals__when_events_jsonl_is_missing(self):
        """The readable run.json still gives its rebrief — one missing file would hide what the other holds (rule 3; assumed Q4)."""
        self.given_session(SESSION, events=None, rebriefs=[rebrief(1)])

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])
        self.assertEqual(report["signals"], [{"session": SESSION, "type": "rebrief", "index": 0}])

    def test_names_a_session_whose_run_json_is_not_json_as_unread__and_reads_the_others(self):
        """A run.json that is not JSON is named unread and the next session still read — a half-written file would stop the gather (rule 3)."""
        self.given_session(SESSION)
        self.given_file(self.sessions / SESSION / "run.json", '{"ticket": "sample-012-note-autosave", "phase": \n')
        self.given_session(OTHER_SESSION, events=[event("stop", code="one-way-door")])

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])
        self.assertIn({"session": OTHER_SESSION, "type": "stop", "code": "one-way-door"}, report["signals"])

    def test_still_reports_events_jsonl_s_signals__when_run_json_is_not_json(self):
        """The readable events.jsonl still gives its stop — one broken file would hide what the other holds (rule 3; assumed Q4)."""
        self.given_session(SESSION, events=[event("stop", code="verification-failed")])
        self.given_file(self.sessions / SESSION / "run.json", "not json\n")

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])
        self.assertEqual(report["signals"], [{"session": SESSION, "type": "stop", "code": "verification-failed"}])

    def test_names_a_session_whose_run_json_is_json_but_not_an_object_as_unread(self):
        """A run.json holding a list is unreadable — reading keys off it would crash the gather (rule 3, design)."""
        self.given_session(SESSION)
        self.given_file(self.sessions / SESSION / "run.json", '["implement"]\n')

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])

    def test_names_a_session_with_no_run_json_as_unread(self):
        """No run.json is unread like no events.jsonl — a folder missing its record would pass as a quiet session (rule 3; assumed Q2)."""
        self.given_session(SESSION)
        (self.sessions / SESSION / "run.json").unlink()

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])

    def test_names_a_session_with_an_events_line_that_is_not_json_as_unread(self):
        """A torn events.jsonl line names the session unread — a half-written append would pass as nothing (rule 3)."""
        self.given_session(SESSION)
        self.given_file(self.sessions / SESSION / "events.jsonl",
                        json.dumps(event("stop", code="verification-failed")) + "\n" + '{"n": 2, "event": "st\n')

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])

    def test_still_reports_the_events_on_lines_around_one_that_is_not_json(self):
        """A torn line costs that line only — one bad append would hide every stop in the file (rule 3; assumed Q3)."""
        self.given_session(SESSION)
        self.given_file(self.sessions / SESSION / "events.jsonl",
                        json.dumps(event("stop", code="verification-failed")) + "\n" + '{"n": 2, "event": "st\n'
                        + json.dumps(event("stop", code="wall-hours")) + "\n")

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "stop", "code": "verification-failed"},
                                             {"session": SESSION, "type": "stop", "code": "wall-hours"}])

    def test_names_a_session_whose_run_json_is_a_symlink_as_unread__without_following_it(self):
        """A run.json that is a link is not followed — a session could make the command read any file on the machine (rule 3; held-out; assumed Q5)."""
        elsewhere = self.root / "elsewhere"
        self.given_session(SESSION, rebriefs=[rebrief(1)])
        elsewhere.mkdir()
        (self.sessions / SESSION / "run.json").rename(elsewhere / "run.json")
        (self.sessions / SESSION / "run.json").symlink_to(elsewhere / "run.json")

        report = self.gather()

        self.assertEqual(self.unread_sessions(report), [SESSION])
        self.assertEqual(self.signals_of(report, "rebrief"), [])


# ------------------------------------------------------------ U2 R4 · standing, from the register alone (D6)

class StandingTests(U2Case):
    def test_reads_an_entry_dated_the_day_before_its_issue_was_resolved_as_history(self):
        """Resolved on the 10th, an entry of the 9th is history — the fixed problem would keep counting (rule 4, D6)."""
        path = self.given_handback(entry("F1", date="2026-12-09"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1")]))

        report = self.gather("--all")

        self.assertEqual(standings(report), [("F1", "history", "I1")])

    def test_reads_an_entry_dated_the_day_its_issue_was_resolved_as_history(self):
        """Resolved on the 10th, an entry of the 10th is history — "on or before" off by one turns a fix into a recurrence (rule 4, D6)."""
        path = self.given_handback(entry("F1", date="2026-12-10"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1")]))

        report = self.gather("--all")

        self.assertEqual(standings(report), [("F1", "history", "I1")])

    def test_reads_an_entry_dated_the_day_after_its_issue_was_resolved_as_recurrence(self):
        """Resolved on the 10th, an entry of the 11th is a recurrence — the builder would never learn the fix did not hold (rule 4, D6)."""
        path = self.given_handback(entry("F1", date="2026-12-11"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1")]))

        report = self.gather()

        self.assertEqual(standings(report), [("F1", "recurrence", "I1")])

    def test_reads_an_entry_dated_after_a_year_end_resolution_as_recurrence(self):
        """Resolved 2026-12-31, an entry of 2027-01-01 is a recurrence — a date compared by day or month alone gets the year wrong (rule 4; held-out)."""
        path = self.given_handback(entry("F1", date="2027-01-01"))
        self.given_register(resolved("I1", "2026-12-31", [from_entry(path, "F1")]))

        report = self.gather()

        self.assertEqual(standings(report), [("F1", "recurrence", "I1")])

    def test_reads_a_wont_fix_issue_s_later_entry_as_wont_fix(self):
        """A wont-fix issue's entry after its date is still wont-fix — a decided problem would surface as a recurrence (rule 4, D6)."""
        path = self.given_handback(entry("F1", date="2026-12-11"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1")], status="wont-fix"))

        report = self.gather("--all")

        self.assertEqual(standings(report), [("F1", "wont-fix", "I1")])

    def test_reads_a_wont_fix_issue_s_earlier_entry_as_wont_fix(self):
        """wont-fix holds whatever the date — reading an earlier entry as history mislabels why it stopped counting (rule 4, D6 "whatever the date")."""
        path = self.given_handback(entry("F1", date="2026-12-01"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1")], status="wont-fix"))

        report = self.gather("--all")

        self.assertEqual(standings(report), [("F1", "wont-fix", "I1")])

    def test_reads_an_entry_no_issue_names_as_new__with_no_issue(self):
        """An entry no issue names is new — it would never reach the builder's first look (D6)."""
        path = self.given_handback(entry("F1"))
        self.given_register(issue("I1", sources=[from_entry(path, "F2")]))

        report = self.gather()

        self.assertEqual(standings(report), [("F1", "new", None)])

    def test_reads_an_entry_of_an_open_issue_as_open(self):
        """An open issue's entry is open and names the issue — it would be grouped as new every run (D6)."""
        path = self.given_handback(entry("F1", date="2026-12-01"))
        self.given_register(issue("I1", sources=[from_entry(path, "F1")]))

        report = self.gather()

        self.assertEqual(standings(report), [("F1", "open", "I1")])

    def test_matches_a_source_only_on_both_file_and_entry_id(self):
        """A source naming F1 in another session's hand-back leaves this F1 new — ids are local to their file, so matching on id alone resolves the wrong note (design, D2)."""
        other = self.given_handback(entry("F1"), session=OTHER_SESSION)
        path = self.given_handback(entry("F1"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(other, "F1")]))

        report = self.gather("--all")

        self.assertEqual([(e["file"], e["standing"]) for e in report["entries"]], [(path, "new"), (other, "history")])


# ------------------------------------------------------------ U2 R5 · the default view leaves out history and wont-fix; --all shows everything

class DefaultViewTests(U2Case):
    def given_one_of_each(self):
        """F1 new; F2 open (I1); F3 history and F4 recurrence (I2, resolved the 10th); F5 wont-fix (I3); F6 history (I4)."""
        path = self.given_handback(entry("F1") + entry("F2") + entry("F3", date="2026-12-09")
                                   + entry("F4", date="2026-12-11") + entry("F5", date="2026-12-11")
                                   + entry("F6", date="2026-12-09"))
        self.given_register(issue("I1", sources=[from_entry(path, "F2")]),
                            resolved("I2", "2026-12-10", [from_entry(path, "F3"), from_entry(path, "F4")]),
                            resolved("I3", "2026-12-10", [from_entry(path, "F5")], status="wont-fix"),
                            resolved("I4", "2026-12-10", [from_entry(path, "F6")]))
        return path

    def test_shows_new_open_and_recurrence_entries_by_default__and_leaves_out_history_and_wont_fix(self):
        """By default only new, open and recurrence entries show — a resolved issue that keeps counting is what the Owner asked to stop (rule 5, D6)."""
        self.given_one_of_each()

        report = self.gather()

        self.assertEqual(standings(report), [("F1", "new", None), ("F2", "open", "I1"), ("F4", "recurrence", "I2")])

    def test_shows_every_entry_with_its_standing__under_all(self):
        """--all shows history and wont-fix too — the builder could never check what was resolved (rule 5)."""
        self.given_one_of_each()

        report = self.gather("--all")

        self.assertEqual(standings(report), [("F1", "new", None), ("F2", "open", "I1"), ("F3", "history", "I2"),
                                             ("F4", "recurrence", "I2"), ("F5", "wont-fix", "I3"), ("F6", "history", "I4")])

    def test_leaves_out_every_issue_all_of_whose_entries_are_left_out__by_default(self):
        """I3 (wont-fix only) and I4 (history only) drop out; I2 stays for its recurrence — a closed issue would clutter every run (rule 5)."""
        self.given_one_of_each()

        report = self.gather()

        self.assertEqual(issue_ids(report), ["I1", "I2"])

    def test_shows_every_issue__under_all(self):
        """--all shows every issue, closed ones too — the builder could not see what the register holds (rule 5)."""
        self.given_one_of_each()

        report = self.gather("--all")

        self.assertEqual(issue_ids(report), ["I1", "I2", "I3", "I4"])

    def test_lists_only_an_issue_s_shown_entries_under_it__by_default(self):
        """I2 lists its recurrence and not its history entry — the hidden entry would come back through the issue (rule 5; assumed Q6)."""
        path = self.given_one_of_each()

        report = self.gather()

        self.assertEqual([i["entries"] for i in report["issues"] if i["id"] == "I2"],
                         [[{"file": path, "id": "F4", "standing": "recurrence"}]])

    def test_shows_an_open_issue_with_only_signal_sources__by_default(self):
        """An open issue grouped from signals alone shows — friction no one wrote down would never reach the builder (design; assumed Q7)."""
        self.given_register(issue("I1", sources=[from_signal(SESSION, "stop")]))

        report = self.gather()

        self.assertEqual(issue_ids(report), ["I1"])

    def test_shows_an_open_issue_whose_entry_sources_are_not_read_this_run__by_default(self):
        """An open issue whose linked note moved still shows — rule 5 hides only history and wont-fix, and an open issue would vanish unannounced (end-of-stack F2)."""
        self.given_register(issue("I1", sources=[from_entry("moved/HANDBACK.md", "F1")]))

        report = self.gather()

        self.assertEqual(issue_ids(report), ["I1"])

    def test_leaves_out_a_resolved_issue_with_only_signal_sources__by_default(self):
        """A resolved signal-only issue drops out — a fixed issue would keep showing with nothing to hide it by (design; assumed Q7)."""
        self.given_register(resolved("I1", "2026-12-10", [from_signal(SESSION, "stop")]))

        report = self.gather()

        self.assertEqual(issue_ids(report), [])

    def test_still_reports_a_signal_whose_issue_is_resolved__by_default(self):
        """Signals carry no standing and always show — a stop linked to a closed issue would vanish from the record (design)."""
        self.given_session(events=[event("stop", code="verification-failed")])
        self.given_register(resolved("I1", "2026-12-10", [from_signal(SESSION, "stop")]))

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "stop", "code": "verification-failed"}])


# ------------------------------------------------------------ U2 R7 · minutes lost and Owner minutes, two sums per issue, side by side

class IssueSumTests(U2Case):
    def test_sums_10_and_20_minutes_lost__and_owner_minutes_5_with_one_not_given(self):
        """10 + 20 is 30 minutes lost; Owner minutes 5 with one entry not given — a missing value read as 0 hides the Owner's time (rule 7)."""
        path = self.given_handback(entry("F1", minutes_lost="10", owner_minutes="5") + entry("F2", minutes_lost="20"))
        self.given_register(issue("I1", sources=[from_entry(path, "F1"), from_entry(path, "F2")]))

        report = self.gather()

        self.assertEqual(report["issues"], [{
            "id": "I1", "title": TITLE, "kind": "env", "cause": CAUSE, "status": "open", "fix": None, "date": None,
            "entries": [{"file": path, "id": "F1", "standing": "open"}, {"file": path, "id": "F2", "standing": "open"}],
            "signals": 0, "minutes_lost": {"total": 30, "uncounted": 0}, "owner_minutes": {"total": 5, "uncounted": 1}}])

    def test_counts_unknown_values_as_uncounted_in_both_sums(self):
        """7 + 8 + unknown is 15 lost with one uncounted; Owner 3, unknown and not given is 3 with two uncounted (rule 7; held-out)."""
        path = self.given_handback(entry("F1", minutes_lost="7", owner_minutes="3")
                                   + entry("F2", minutes_lost="8", owner_minutes="unknown")
                                   + entry("F3", minutes_lost="unknown"))
        self.given_register(issue("I1", sources=[from_entry(path, "F1"), from_entry(path, "F2"), from_entry(path, "F3")]))

        report = self.gather()

        self.assertEqual([(i["minutes_lost"], i["owner_minutes"]) for i in report["issues"]],
                         [({"total": 15, "uncounted": 1}, {"total": 3, "uncounted": 2})])

    def test_sums_only_the_shown_entries__by_default(self):
        """A history entry's 40 minutes drop out, leaving the recurrence's 15 — a fixed problem's cost would keep counting (rule 7 "counted entries", rule 5)."""
        path = self.given_handback(entry("F1", date="2026-12-09", minutes_lost="40") + entry("F2", date="2026-12-11", minutes_lost="15"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1"), from_entry(path, "F2")]))

        report = self.gather()

        self.assertEqual([i["minutes_lost"] for i in report["issues"]], [{"total": 15, "uncounted": 0}])

    def test_sums_every_entry__under_all(self):
        """Under --all the sums run over all entries, 40 + 15 — the builder checking a fix would see a partial cost (design)."""
        path = self.given_handback(entry("F1", date="2026-12-09", minutes_lost="40") + entry("F2", date="2026-12-11", minutes_lost="15"))
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1"), from_entry(path, "F2")]))

        report = self.gather("--all")

        self.assertEqual([i["minutes_lost"] for i in report["issues"]], [{"total": 55, "uncounted": 0}])

    def test_counts_an_issue_s_signal_sources(self):
        """Two signal sources and one entry source is 2 signals — the issue's weight would ignore what the record showed (design)."""
        path = self.given_handback(entry("F1"))
        self.given_register(issue("I1", sources=[from_entry(path, "F1"), from_signal(SESSION, "stop"),
                                                 from_signal(OTHER_SESSION, "gate-hold")]))

        report = self.gather()

        self.assertEqual([i["signals"] for i in report["issues"]], [2])


# ------------------------------------------------------------ U2 R6, R8 · a register write: what it writes

class RegisterWriteTests(U2Case):
    def test_creates_the_register_with_issue_I1__on_the_first_new_issue(self):
        """The first write creates issues.json holding I1, open — an absent register must not need hand-making (rules 6, 8)."""
        done = self.run_issue("new", *NEW_ISSUE)

        expected = {"id": "I1", "title": TITLE, "kind": "env", "cause": CAUSE, "status": "open", "fix": None, "date": None,
                    "sources": []}
        self.assertEqual(self.written(done), expected)
        self.assertEqual(self.register(), {"schema": 1, "issues": [expected]})

    def test_allocates_one_past_the_highest_id__not_one_past_the_count(self):
        """With I1 and I3 the next is I4 — counting would reuse I3 and merge two causes (rule 6 "allocates the next one")."""
        self.given_register(issue("I1"), issue("I3"))

        done = self.run_issue("new", f"--title={TITLE}", "--kind=process", f"--cause={CAUSE}")

        self.assertEqual(self.written(done)["id"], "I4")
        self.assertEqual([i["id"] for i in self.register()["issues"]], ["I1", "I3", "I4"])

    def test_appends_an_entry_source__keeping_the_sources_already_there(self):
        """link --file --entry adds that source after the others — a link that replaced them would unlink every earlier note (design, D4)."""
        path = self.given_handback(entry("F1") + entry("F2"))
        self.given_register(issue("I1", sources=[from_signal(SESSION, "stop")]))

        done = self.run_issue("link", "--id=I1", f"--file={path}", "--entry=F2")

        expected = issue("I1", sources=[from_signal(SESSION, "stop"), from_entry(path, "F2")])
        self.assertEqual(self.written(done), expected)
        self.assertEqual(self.register()["issues"], [expected])

    def test_appends_a_signal_source(self):
        """link --session --signal adds a signal source — an issue grouped from signals could not be recorded (design, D4)."""
        self.given_register(issue("I1"))

        done = self.run_issue("link", "--id=I1", f"--session={SESSION}", "--signal=gate-hold")

        self.assertEqual(self.written(done)["sources"], [from_signal(SESSION, "gate-hold")])
        self.assertEqual(self.register()["issues"][0]["sources"], [from_signal(SESSION, "gate-hold")])

    def test_resolves_an_issue_with_its_fix_and_date__keeping_its_sources(self):
        """resolve sets status, fix and date — the resolution the Owner asked for, that stops an issue counting (rule 6, D10)."""
        self.given_register(issue("I1", sources=[from_signal(SESSION, "stop")]))

        done = self.run_issue("resolve", "--id=I1", "--fix=sample#12", "--date=2026-12-10")

        expected = issue("I1", status="resolved", fix="sample#12", date="2026-12-10", sources=[from_signal(SESSION, "stop")])
        self.assertEqual(self.written(done), expected)
        self.assertEqual(self.register()["issues"], [expected])

    def test_marks_an_issue_wont_fix_with_its_fix_reference_and_date(self):
        """wont-fix sets that status, fix and date — a decision not to fix would keep resurfacing (rule 6, D4)."""
        self.given_register(issue("I2"))

        done = self.run_issue("wont-fix", "--id=I2", "--fix=sample#14", "--date=2026-12-11")

        self.assertEqual((self.written(done)["status"], self.register()["issues"][0]),
                         ("wont-fix", issue("I2", status="wont-fix", fix="sample#14", date="2026-12-11")))

    def test_links_a_signal_source_to_a_resolved_issue__keeping_its_fix_and_date(self):
        """link still appends to a resolved issue and leaves its resolution — the tune skill links a note to a resolved issue as history (rule 6)."""
        self.given_register(resolved("I1", "2026-12-10", [from_signal(SESSION, "stop")]))

        done = self.run_issue("link", "--id=I1", f"--session={SESSION}", "--signal=gate-hold")

        expected = resolved("I1", "2026-12-10", [from_signal(SESSION, "stop"), from_signal(SESSION, "gate-hold")])
        self.assertEqual(self.written(done), expected)
        self.assertEqual(self.register()["issues"], [expected])

    def test_links_an_entry_source_to_a_wont_fix_issue__keeping_its_fix_and_date(self):
        """link still appends to a wont-fix issue and leaves its reason and date — the tune skill links a note to a wont-fix issue (rule 6)."""
        path = self.given_handback(entry("F1") + entry("F2"))
        self.given_register(resolved("I1", "2026-12-10", [], status="wont-fix"))

        done = self.run_issue("link", "--id=I1", f"--file={path}", "--entry=F2")

        expected = resolved("I1", "2026-12-10", [from_entry(path, "F2")], status="wont-fix")
        self.assertEqual(self.written(done), expected)
        self.assertEqual(self.register()["issues"], [expected])

    def test_writes_under_ROBOWRIGHT_FRICTION_ROOT__without_the_flag(self):
        """A write resolves the friction root as gather does — a Lead whose root is set by variable could not record a resolution (design; held-out)."""
        done = self.run_issue("new", *NEW_ISSUE, root=False, env=dict(self.env, ROBOWRIGHT_FRICTION_ROOT=str(self.friction)))

        self.assertEqual(self.written(done)["id"], "I1")
        self.assertEqual([i["id"] for i in self.register()["issues"]], ["I1"])

    def test_reads_an_absent_register_as_no_issues__every_entry_new(self):
        """No issues.json is an empty register — a machine before its first write would fail every gather (rule 8)."""
        self.given_handback(entry("F1"))

        report = self.gather()

        self.assertEqual((report["issues"], standings(report)), ([], [("F1", "new", None)]))


# ------------------------------------------------------------ U2 R6, R8 · a register write: what it refuses

class RegisterRefusalTests(U2Case):
    def test_refuses_a_write_naming_friction_root__when_none_is_set(self):
        """No friction root refuses by the key's name and writes nothing — the register would land wherever the command ran (rule 8, D5)."""
        before = self.tree()

        done = self.run_issue("new", *NEW_ISSUE, root=False)

        self.assertRefused(done, "friction_root")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_kind_that_is_not_one_of_the_three__by_name(self):
        """kind `tooling` refuses naming kind and leaves the register absent — an issue no sink fits would reach the skill (rule 6, D13)."""
        before = self.tree()

        done = self.run_issue("new", f"--title={TITLE}", "--kind=tooling", f"--cause={CAUSE}")

        self.assertRefused(done, "kind")
        self.assertEqual(self.tree(), before)

    def test_refuses_to_link_an_issue_id_the_register_does_not_hold(self):
        """Linking I9 when only I1 exists refuses naming I9 — a source would be lost or attached to nothing (rule 6; assumed Q9)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("link", "--id=I9", f"--session={SESSION}", "--signal=stop")

        self.assertRefused(done, "I9")
        self.assertEqual(self.tree(), before)

    def test_refuses_to_resolve_an_issue_id_the_register_does_not_hold(self):
        """Resolving I9 when only I1 exists refuses naming I9 — the Lead's one-command-per-id close would silently miss (rule 6, D10; assumed Q9)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("resolve", "--id=I9", "--fix=sample#12", "--date=2026-12-10")

        self.assertRefused(done, "I9")
        self.assertEqual(self.tree(), before)

    def test_refuses_an_issue_id_not_written_I_n__by_naming_it(self):
        """`issue-1` is not an issue id — an id held to no shape is a value the session could fill with anything (rule 6, D13; assumed Q9)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("resolve", "--id=issue-1", "--fix=sample#12", "--date=2026-12-10")

        self.assertRefused(done, "issue-1")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_resolution_date_that_is_not_a_date__by_name(self):
        """`10 Dec 2026` refuses naming date — a date D6 cannot compare would make every entry history or recurrence (rule 6)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("resolve", "--id=I1", "--fix=sample#12", "--date=10 Dec 2026")

        self.assertRefused(done, "date")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_resolution_date_not_on_the_calendar__by_name(self):
        """2026-02-30 has the shape and is no date — a shape-only check lets it through (rule 6; held-out)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("wont-fix", "--id=I1", "--fix=sample#12", "--date=2026-02-30")

        self.assertRefused(done, "date")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_resolution_with_no_fix_reference__by_name(self):
        """resolve without --fix refuses naming fix — a resolution nobody can trace back to its fix (rule 6, D4)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("resolve", "--id=I1", "--date=2026-12-10")

        self.assertRefused(done, "fix")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_wont_fix_with_no_date__by_name(self):
        """wont-fix without --date refuses naming date — D6 has no date to read the issue's entries against (rule 6, D4)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("wont-fix", "--id=I1", "--fix=sample#12")

        self.assertRefused(done, "date")
        self.assertEqual(self.tree(), before)

    def test_refuses_to_resolve_an_issue_already_resolved__naming_it_and_its_status(self):
        """A second resolve on I1 refuses and keeps the first fix and date — a later date would turn a recurrence into history after the fact (rule 6)."""
        self.given_register(resolved("I1", "2026-12-10", []))
        before = self.tree()

        done = self.run_issue("resolve", "--id=I1", "--fix=sample#20", "--date=2026-12-12")

        self.assertRefused(done, "I1")
        self.assertRefused(done, "resolved")
        self.assertNotIn(b"wont-fix", done.stderr.lower())
        self.assertNotIn(b"open", done.stderr.lower())
        self.assertEqual(self.tree(), before)

    def test_refuses_to_mark_a_resolved_issue_wont_fix__naming_it_and_its_status(self):
        """wont-fix on a resolved I1 refuses naming resolved, not the status it would set — the recorded fix and date would be replaced (rule 6)."""
        self.given_register(resolved("I1", "2026-12-10", []))
        before = self.tree()

        done = self.run_issue("wont-fix", "--id=I1", "--fix=sample#20", "--date=2026-12-12")

        self.assertRefused(done, "I1")
        self.assertRefused(done, "resolved")
        self.assertNotIn(b"wont-fix", done.stderr.lower())
        self.assertNotIn(b"open", done.stderr.lower())
        self.assertEqual(self.tree(), before)

    def test_refuses_to_resolve_a_wont_fix_issue__naming_it_and_its_status(self):
        """resolve on a wont-fix I1 refuses naming wont-fix, not the status it would set — a resolve would start the date rule on a decision not to fix (rule 6)."""
        self.given_register(resolved("I1", "2026-12-10", [], status="wont-fix"))
        before = self.tree()

        done = self.run_issue("resolve", "--id=I1", "--fix=sample#20", "--date=2026-12-12")

        self.assertRefused(done, "I1")
        self.assertRefused(done, "wont-fix")
        self.assertNotIn(b"resolved", done.stderr.lower())
        self.assertNotIn(b"open", done.stderr.lower())
        self.assertEqual(self.tree(), before)

    def test_refuses_to_mark_a_wont_fix_issue_wont_fix_again__naming_it_and_its_status(self):
        """A second wont-fix on I1 refuses and keeps the first reason and date — the recorded decision would be replaced silently (rule 6)."""
        self.given_register(resolved("I1", "2026-12-10", [], status="wont-fix"))
        before = self.tree()

        done = self.run_issue("wont-fix", "--id=I1", "--fix=sample#20", "--date=2026-12-12")

        self.assertRefused(done, "I1")
        self.assertRefused(done, "wont-fix")
        self.assertNotIn(b"resolved", done.stderr.lower())
        self.assertNotIn(b"open", done.stderr.lower())
        self.assertEqual(self.tree(), before)

    def test_refuses_a_status_verb_it_does_not_know__naming_it(self):
        """`issue reopen` is no status — a fourth status would be one D6 cannot read (rule 6 "the status is one of three"; assumed Q8)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("reopen", "--id=I1")

        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, b"")
        self.assertIn(b"reopen", done.stderr)
        self.assertEqual(self.tree(), before)

    def test_refuses_an_entry_id_not_written_F_n__by_naming_it(self):
        """`F1x` is not an entry id — a source that can match no entry would sit in the register forever (D13; held-out; assumed Q9)."""
        path = self.given_handback(entry("F1"))
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("link", "--id=I1", f"--file={path}", "--entry=F1x")

        self.assertRefused(done, "F1x")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_signal_type_that_is_not_one_of_the_six__by_naming_it(self):
        """`crash` is no signal type — a source no signal can match (D13; held-out; assumed Q10)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("link", "--id=I1", f"--session={SESSION}", "--signal=crash")

        self.assertRefused(done, "crash")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_source_the_issue_already_holds__by_naming_it(self):
        """Linking one session and signal twice refuses — a repeat would count as a second signal and read as recurred (end-of-stack F3)."""
        self.given_register(issue("I1", sources=[from_signal(SESSION, "gate-hold")]))
        before = self.tree()

        done = self.run_issue("link", "--id=I1", f"--session={SESSION}", "--signal=gate-hold")

        self.assertRefused(done, "already")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_write_to_a_register_that_is_not_valid_json__and_never_rewrites_it(self):
        """A torn register refuses by name and stays as it is — rewriting it would lose every resolution (rule 6, D4)."""
        self.given_file(self.register_path, '{"schema": 1, "issues": [\n')
        before = self.tree()

        done = self.run_issue("new", *NEW_ISSUE)

        self.assertRefused(done, "not valid JSON")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_write_to_a_register_of_an_unknown_schema__and_never_rewrites_it(self):
        """schema 2 refuses naming schema — a later format read as this one would be rewritten and lose its fields (rule 6, D4)."""
        self.given_register(issue("I1"), schema=2)
        before = self.tree()

        done = self.run_issue("resolve", "--id=I1", "--fix=sample#12", "--date=2026-12-10")

        self.assertRefused(done, "schema")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_write_to_a_register_whose_schema_is_true__and_never_rewrites_it(self):
        """schema true refuses — JSON true equals 1 in Python, and a write would rewrite it as schema 1 (rule 6, SECURITY.md "exactly 1")."""
        self.given_register(issue("I1"), schema=True)
        before = self.tree()

        done = self.run_issue("new", *NEW_ISSUE)

        self.assertRefused(done, "schema")
        self.assertEqual(self.tree(), before)

    def test_refuses_gather_when_the_register_s_schema_is_a_float(self):
        """schema 1.0 refuses — a number that only equals 1 is not the integer schema 1 (rule 6, SECURITY.md "exactly 1")."""
        self.given_register(issue("I1"), schema=1.0)

        done = self.run_command("gather", *self.root_flags())

        self.assertRefused(done, "schema")

    def test_refuses_gather_when_the_register_is_not_valid_json(self):
        """gather reads the register too and refuses a torn one by name — every entry would read as new and resolved issues count again (rule 6 "every command that reads it")."""
        self.given_handback(entry("F1"))
        self.given_file(self.register_path, '{"schema": 1, "issues": [\n')
        before = self.tree()

        done = self.run_command("gather", *self.root_flags())

        self.assertRefused(done, "not valid JSON")
        self.assertEqual(self.tree(), before)

    def test_refuses_gather_when_the_register_s_schema_is_unknown(self):
        """gather refuses schema 2 by name — reading a later format as this one would misread every standing (rule 6)."""
        self.given_register(issue("I1"), schema=2)

        done = self.run_command("gather", *self.root_flags())

        self.assertRefused(done, "schema")


# ------------------------------------------------------------ U2 R3, R9 · the command writes no file but the register, in any mode

class WritesOnlyRegisterTests(U2Case):
    def test_gather_all_leaves_every_session_folder_ledger_register_and_note_unchanged(self):
        """gather --all over every input writes nothing — a read-only pass that touched a session folder breaks append-only notes (rules 3, 9; D8)."""
        path = self.given_handback(entry("F1"))
        self.given_session(events=[event("stop", code="verification-failed"), refused("handback", "handback-exists")],
                           rebriefs=[rebrief(1)])
        self.given_finished(SEARCH, 100)
        self.given_register(resolved("I1", "2026-12-10", [from_entry(path, "F1"), from_signal(SESSION, "stop")]))
        before = self.tree()

        self.gather("--all")

        self.assertEqual(self.tree(), before)

    def test_issue_new_adds_the_register_and_nothing_else__leaving_no_temp_file(self):
        """The first write adds issues.json alone — a leftover temp file or a stray write is a file D8 says the command never makes (rule 9, design atomic write)."""
        self.given_handback(entry("F1"))
        before = self.tree()

        self.written(self.run_issue("new", *NEW_ISSUE))

        self.assertEqual(self.changed(before, self.tree()), [str(self.register_path)])

    def test_issue_resolve_rewrites_the_register_and_nothing_else__leaving_no_temp_file(self):
        """A resolution rewrites issues.json alone — a half-done atomic write leaves a temp file beside it (rule 9, design)."""
        self.given_register(issue("I1"))
        before = self.tree()

        self.written(self.run_issue("resolve", "--id=I1", "--fix=sample#12", "--date=2026-12-10"))

        self.assertEqual(self.changed(before, self.tree()), [str(self.register_path)])


# ------------------------------------------------------------ U2 gate F1, F2 · every value read from a session or the register is held to its shape

class SignalShapeTests(U2Case):
    def test_names_a_session_whose_stop_code_is_not_a_name_as_unread__and_gives_that_line_no_signal(self):
        """A stop code with a space is out of form: its line gives no signal and the session is unread — session text would pass as a signal fact unchecked (D13, session-inputs)."""
        self.given_session(events=[event("stop", code="not a code"), event("stop", code="wall-hours")])

        report = self.gather()

        self.assertEqual(report["signals"], [{"session": SESSION, "type": "stop", "code": "wall-hours"}])
        self.assertEqual(self.unread_sessions(report), [SESSION])

    def test_reads_a_boolean_gate_attempts_as_no_count__so_true_under_a_maximum_of_1_is_no_ceiling(self):
        """JSON true is no count, though Python reads it as 1 — a session writing `true` would fake a ceiling hit (D13, session-inputs)."""
        self.given_session(max_gate_attempts=1, units=[unit("U1", gate_attempts=True)])

        report = self.gather()

        self.assertEqual(report["signals"], [])


class RegisterShapeTests(U2Case):
    def assertGatherRefused(self, *issues, word):
        self.given_handback(entry("F1"))
        self.given_register(*issues)
        before = self.tree()

        done = self.run_command("gather", *self.root_flags())

        self.assertRefused(done, word)
        self.assertEqual(self.tree(), before)

    def test_refuses_a_register_holding_a_status_that_is_not_one_of_three__by_name(self):
        """A stored status `closed` is no state the standing rule knows — the entry's standing would be guessed (rule 6, D4)."""
        self.assertGatherRefused(issue("I1", status="closed", fix="sample#12", date="2026-12-10"), word="status")

    def test_refuses_a_register_holding_a_resolved_issue_with_no_date__by_name(self):
        """A resolution with no date leaves history and recurrence undecidable (rule 6, D6)."""
        self.assertGatherRefused(issue("I1", status="resolved", fix="sample#12", date=None), word="date")

    def test_refuses_a_register_holding_a_resolved_issue_with_no_fix__by_name(self):
        """A resolution carries a fix reference — a hand-edited register could close an issue with nothing to point at (rule 6, D4)."""
        self.assertGatherRefused(issue("I1", status="resolved", fix=None, date="2026-12-10"), word="fix")

    def test_refuses_a_register_holding_a_kind_that_is_not_one_of_the_three__by_name(self):
        """A stored kind `tooling` is out of form — it would reach every report unchecked (D13)."""
        self.assertGatherRefused(issue("I1", kind="tooling"), word="kind")

    def test_refuses_a_register_whose_source_file_is_not_a_string__by_name_and_without_a_traceback(self):
        """A source file that is a list is refused by name — not a crash with a traceback (rule 6, D4)."""
        self.assertGatherRefused(issue("I1", sources=[{"file": ["x"], "entry": "F1"}]), word="source")

    def test_refuses_a_register_whose_source_entry_is_not_an_entry_id__by_name(self):
        """A source entry `G1` names no entry — it would silently match nothing (D13)."""
        self.assertGatherRefused(issue("I1", sources=[{"file": "/notes/HANDBACK.md", "entry": "G1"}]), word="source")

    def test_refuses_a_register_whose_source_signal_is_not_one_of_the_six__by_name(self):
        """A source signal `crash` is no signal type — it would count as a signal source of nothing (D13)."""
        self.assertGatherRefused(issue("I1", sources=[{"session": SESSION, "signal": "crash"}]), word="source")

    def test_refuses_to_link_a_session_that_is_not_a_directory_name__naming_it(self):
        """`--session=../up` is no session directory name — the register would hold a path, not a name (D13)."""
        self.given_register(issue("I1"))
        before = self.tree()

        done = self.run_issue("link", "--id=I1", "--session=../up", "--signal=stop")

        self.assertRefused(done, "../up")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_new_issue_whose_next_id_would_leave_the_I_n_form__naming_it(self):
        """After I999999 the next id is out of form — writing it would make every later command refuse the register (D4 "every write is validated")."""
        self.given_register(issue("I999999"))
        before = self.tree()

        done = self.run_issue("new", *NEW_ISSUE)

        self.assertRefused(done, "I1000000")
        self.assertEqual(self.tree(), before)

    def test_refuses_a_register_holding_one_id_twice__by_name(self):
        """Two issues with one id leave a link or a resolution ambiguous (D4: each issue an id)."""
        self.assertGatherRefused(issue("I1"), issue("I1", kind="process"), word="twice")


if __name__ == "__main__":
    unittest.main()
