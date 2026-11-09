#!/usr/bin/env python3
"""Tests for the plan-usage tap, the `claude-usage` reader and `usage-guard`, driven through their
command lines against scratch directories. Rows are named for `BEHAVIORS.md`; the kill for each
test is in `TEST-LEDGER.md`.

    python3 tests/usage/test_usage.py

Every path is overridden by env var, so nothing here reads or writes ~/.claude/usage or a real
Robowright Session.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TAP = REPO / "skills/robowright/scripts/usage-tap.py"
READER = REPO / "skills/robowright/scripts/claude-usage"
GUARD = REPO / "skills/robowright/scripts/usage-guard"

# 2100-01-01 00:00 UTC: a reset that never passes while these tests exist.
FAR_RESET = 4102444800
FAR_RESET_TEXT = "2100-01-01 00:00"
SIXTEEN_MINUTES = 16 * 60


class Scratch(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.usage_dir = self.root / "usage"
        self.sessions = self.root / "sessions"
        self.usage_dir.mkdir()
        self.sessions.mkdir()
        self.latest = self.usage_dir / "latest.json"

    def tearDown(self):
        self._tmp.cleanup()

    def env(self):
        return {
            **os.environ,
            "CLAUDE_USAGE_DIR": str(self.usage_dir),
            "ROBOWRIGHT_SESSIONS_ROOT": str(self.sessions),
            "TZ": "UTC",
        }

    def run_tool(self, tool, *args, stdin=""):
        return subprocess.run(
            [sys.executable, str(tool), *args], input=stdin, capture_output=True, text=True,
            env=self.env(), timeout=20,
        )

    def write_latest(self, five_hour=None, seven_day=None, age_seconds=0, session_id="s-fixture", **fields):
        """A latest.json as the tap writes it; `session_id=None` and `fields` (source, plan, extra_usage,
        model_windows) shape it as `--record` writes it instead."""
        windows = {}
        if five_hour is not None:
            windows["five_hour"] = {"used_percentage": five_hour[0], "resets_at": five_hour[1]}
        if seven_day is not None:
            windows["seven_day"] = {"used_percentage": seven_day[0], "resets_at": seven_day[1]}
        stamp = {"captured_at": int(time.time()) - age_seconds}
        if session_id is not None:
            stamp["session_id"] = session_id
        record = {**stamp, **windows, **fields}
        self.latest.write_text(json.dumps(record))

    def session(self, name, phase):
        path = self.sessions / name
        path.mkdir()
        (path / "run.json").write_text(json.dumps({"phase": phase}))
        return path


def status_input(session_id="s1", api_ms=2300, five_hour=None, seven_day=None, ctx=34,
                 model="Opus"):
    data = {
        "session_id": session_id,
        "model": {"id": "claude-opus-5", "display_name": model},
        "cost": {"total_api_duration_ms": api_ms},
        "context_window": {"used_percentage": ctx},
    }
    limits = {}
    if five_hour is not None:
        limits["five_hour"] = {"used_percentage": five_hour[0], "resets_at": five_hour[1]}
    if seven_day is not None:
        limits["seven_day"] = {"used_percentage": seven_day[0], "resets_at": seven_day[1]}
    if limits:
        data["rate_limits"] = limits
    return json.dumps(data)


class Tap(Scratch):
    def test_records_every_present_window_with_session_and_time(self):
        """T1.1 — the tap records both windows — the guard would read nothing."""
        result = self.run_tool(TAP, stdin=status_input(
            five_hour=(23.5, FAR_RESET), seven_day=(41.2, FAR_RESET - 1)))
        record = json.loads(self.latest.read_text())
        self.assertEqual(result.returncode, 0)
        self.assertEqual(record["five_hour"], {"used_percentage": 23.5, "resets_at": FAR_RESET})
        self.assertEqual(record["seven_day"], {"used_percentage": 41.2, "resets_at": FAR_RESET - 1})
        self.assertEqual(record["session_id"], "s1")
        self.assertLess(abs(record["captured_at"] - time.time()), 5)

    def test_leaves_out_a_window_the_input_does_not_carry(self):
        """T1.2 — an absent window stays absent — a phantom window would be read as current."""
        self.run_tool(TAP, stdin=status_input(seven_day=(41.2, FAR_RESET)))
        record = json.loads(self.latest.read_text())
        self.assertNotIn("five_hour", record)
        self.assertEqual(record["seven_day"]["used_percentage"], 41.2)

    def test_leaves_the_previous_file_untouched_without_rate_limits(self):
        """T2.1 — no rate_limits keeps the last reading — a new session would erase it."""
        self.write_latest(five_hour=(50, FAR_RESET), age_seconds=60)
        before = self.latest.read_bytes()
        self.run_tool(TAP, stdin=status_input(session_id="s2"))
        self.assertEqual(self.latest.read_bytes(), before)

    def test_does_not_refresh_the_stamp_on_a_rerender_without_an_api_response(self):
        """T3.1 — a re-render keeps the old stamp — an idle session would pass stale numbers off as fresh."""
        self.run_tool(TAP, stdin=status_input(api_ms=2300, five_hour=(50, FAR_RESET)))
        self.write_latest(five_hour=(50, FAR_RESET), age_seconds=20 * 60)
        before = self.latest.read_bytes()
        self.run_tool(TAP, stdin=status_input(api_ms=2300, five_hour=(50, FAR_RESET)))
        self.assertEqual(self.latest.read_bytes(), before)

    def test_refreshes_the_stamp_after_a_new_api_response(self):
        """T3.2 — a new API response is recorded — the reading would go stale while work runs."""
        self.run_tool(TAP, stdin=status_input(api_ms=2300, five_hour=(50, FAR_RESET)))
        self.write_latest(five_hour=(50, FAR_RESET), age_seconds=20 * 60)
        self.run_tool(TAP, stdin=status_input(api_ms=2900, five_hour=(51, FAR_RESET)))
        record = json.loads(self.latest.read_text())
        self.assertLess(abs(record["captured_at"] - time.time()), 5)
        self.assertEqual(record["five_hour"]["used_percentage"], 51)

    def test_prints_model_context_and_both_windows_on_one_line(self):
        """T4.1 — the status line shows the four fields — the Owner loses the at-a-glance usage."""
        result = self.run_tool(TAP, stdin=status_input(
            five_hour=(23.5, FAR_RESET), seven_day=(41.2, FAR_RESET)))
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 1)
        for part in ("Opus", "34%", "5h 24%", "7d 41%"):
            self.assertIn(part, lines[0])

    def test_prints_dashes_for_absent_windows(self):
        """T4.2 — an absent window prints `--` — a blank or 0 reads as "no usage"."""
        result = self.run_tool(TAP, stdin=status_input())
        self.assertIn("5h --", result.stdout)
        self.assertIn("7d --", result.stdout)

    def test_exits_zero_quietly_on_input_that_is_not_json(self):
        """T5.1 — garbage in never errors — the status line goes blank or shows a traceback."""
        result = self.run_tool(TAP, stdin="{not json")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertTrue(result.stdout.strip())
        self.assertFalse(self.latest.exists())

    def test_swallows_a_write_failure_and_still_prints(self):
        """T5.2 — an unwritable usage dir never errors — the status line goes blank."""
        self.usage_dir.rmdir()
        self.usage_dir.write_text("a file where the directory should be")
        result = self.run_tool(TAP, stdin=status_input(five_hour=(23.5, FAR_RESET)))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertIn("5h 24%", result.stdout)


class Reader(Scratch):
    def test_prints_percent_local_reset_time_and_age(self):
        """U1.1 — the text report carries pct, reset and age — the Lead cannot quote a window."""
        self.write_latest(five_hour=(23.5, FAR_RESET), age_seconds=120)
        result = self.run_tool(READER)
        self.assertEqual(result.returncode, 0)
        for part in ("23.5%", FAR_RESET_TEXT, "age"):
            self.assertIn(part, result.stdout)

    def test_json_carries_state_windows_and_age(self):
        """U2.1 — `--json` is machine-readable — scripts parse prose."""
        self.write_latest(five_hour=(23.5, FAR_RESET), age_seconds=120)
        report = json.loads(self.run_tool(READER, "--json").stdout)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report["windows"]["five_hour"]["used_percentage"], 23.5)
        self.assertIsInstance(report["age_seconds"], (int, float))

    def test_check_exit_codes_on_fresh_data(self):
        """U3.1–U3.3 — at or above the threshold in any window is over — the gate lets a launch through at the cap."""
        cases = [
            ("U3.1 at the threshold", (90.0, FAR_RESET), None, 1),
            ("U3.2 just under", (89.9, FAR_RESET), (10, FAR_RESET), 0),
            ("U3.3 weekly over", (10, FAR_RESET), (95, FAR_RESET), 1),
        ]
        for label, five_hour, seven_day, expected in cases:
            with self.subTest(label):
                self.write_latest(five_hour=five_hour, seven_day=seven_day)
                self.assertEqual(self.run_tool(READER, "--check", "90").returncode, expected)

    def test_stale_data_is_never_reported_as_under(self):
        """U4.1 — old data exits stale, not ok — a launch starts on a reading from before the burst."""
        self.write_latest(five_hour=(10, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        result = self.run_tool(READER, "--check", "90")
        self.assertEqual(result.returncode, 3)
        self.assertIn("stale", result.stdout)

    def test_stale_wins_over_over(self):
        """U4.2 — stale exits stale even above the threshold — callers act on a reading they cannot trust."""
        self.write_latest(five_hour=(95, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        self.assertEqual(self.run_tool(READER, "--check", "90").returncode, 3)

    def test_max_age_flag_widens_freshness(self):
        """U4.3 — `--max-age` sets the stale age in minutes — the flag is ignored."""
        self.write_latest(five_hour=(10, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        self.assertEqual(self.run_tool(READER, "--check", "90", "--max-age", "30").returncode, 0)

    def test_missing_file_exits_missing(self):
        """U5.1 — no file exits missing — a machine with no tap looks fine."""
        self.assertEqual(self.run_tool(READER, "--check", "90").returncode, 4)

    def test_unreadable_file_exits_missing(self):
        """U5.2 — a corrupt file exits missing — it crashes with a traceback instead."""
        self.latest.write_text("{not json")
        self.assertEqual(self.run_tool(READER).returncode, 4)

    def test_window_past_its_reset_is_not_counted(self):
        """U6.1 — a reset window no longer counts — a launch waits on a window that already reset."""
        self.write_latest(five_hour=(95, int(time.time()) - 60), seven_day=(40, FAR_RESET))
        self.assertEqual(self.run_tool(READER, "--check", "90").returncode, 0)

    def test_no_current_window_is_stale_not_ok(self):
        """U6.2 — every window reset exits stale — no data would be reported as under."""
        self.write_latest(five_hour=(40, int(time.time()) - 60))
        self.assertEqual(self.run_tool(READER, "--check", "90").returncode, 3)


class Guard(Scratch):
    def test_writes_stop_into_every_non_terminal_session(self):
        """G1.1 — STOP lands in live and stopped sessions, not done ones — a session runs past the cap."""
        self.write_latest(five_hour=(91, FAR_RESET))
        live = self.session("a-live", "implement")
        stopped = self.session("b-stopped", "stopped")
        done = self.session("c-done", "done")
        result = self.run_tool(GUARD, "--once")
        self.assertTrue((live / "STOP").exists())
        self.assertTrue((stopped / "STOP").exists())
        self.assertFalse((done / "STOP").exists())
        self.assertEqual(result.returncode, 1)

    def test_stop_is_one_line_naming_window_percent_and_reset(self):
        """G1.2 — the STOP line says why — the Lead has nothing to quote."""
        self.write_latest(five_hour=(91, FAR_RESET))
        live = self.session("a-live", "implement")
        self.run_tool(GUARD, "--once")
        lines = (live / "STOP").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        for part in ("five_hour", "91", FAR_RESET_TEXT):
            self.assertIn(part, lines[0])

    def test_stop_names_every_window_over_the_threshold(self):
        """G1.4 (held out) — both windows over are both named — the Lead schedules after the wrong reset."""
        self.write_latest(five_hour=(92, FAR_RESET), seven_day=(96, FAR_RESET - 3600))
        live = self.session("a-live", "implement")
        self.run_tool(GUARD, "--once")
        line = (live / "STOP").read_text()
        for part in ("five_hour", "92", "seven_day", "96", "2099-12-31 23:00"):
            self.assertIn(part, line)

    def test_at_the_threshold_writes_stop(self):
        """G1.3 — exactly 90% stops — the cap is exceeded before anything acts."""
        self.write_latest(five_hour=(90.0, FAR_RESET))
        live = self.session("a-live", "implement")
        self.run_tool(GUARD, "--once")
        self.assertTrue((live / "STOP").exists())

    def test_never_overwrites_an_existing_stop(self):
        """G2.1 — an existing STOP is kept — the Owner's reason is lost."""
        self.write_latest(five_hour=(95, FAR_RESET))
        live = self.session("a-live", "implement")
        (live / "STOP").write_text("the Owner's own\n")
        self.run_tool(GUARD, "--once")
        self.assertEqual((live / "STOP").read_text(), "the Owner's own\n")

    def test_under_the_threshold_writes_nothing(self):
        """G3.1 — under the cap writes nothing — sessions stop for no reason."""
        self.write_latest(five_hour=(89, FAR_RESET), seven_day=(50, FAR_RESET))
        live = self.session("a-live", "implement")
        result = self.run_tool(GUARD, "--once")
        self.assertFalse((live / "STOP").exists())
        self.assertEqual(result.returncode, 0)

    def test_threshold_flag_lowers_the_cap(self):
        """G3.2 — `--threshold` sets the cap — the Owner's ceiling is ignored."""
        self.write_latest(five_hour=(85, FAR_RESET))
        live = self.session("a-live", "implement")
        self.run_tool(GUARD, "--once", "--threshold", "80")
        self.assertTrue((live / "STOP").exists())

    def test_stale_data_writes_nothing_and_warns(self):
        """G4.1 — stale data never stops a session — a reading from before a reset stops live work."""
        self.write_latest(five_hour=(95, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        live = self.session("a-live", "implement")
        result = self.run_tool(GUARD, "--once")
        self.assertFalse((live / "STOP").exists())
        self.assertIn("stale", result.stdout + result.stderr)
        self.assertEqual(result.returncode, 3)

    def test_missing_data_writes_nothing_and_warns(self):
        """G4.2 — no data never stops a session, and says so — silence reads as "under"."""
        live = self.session("a-live", "implement")
        result = self.run_tool(GUARD, "--once")
        self.assertFalse((live / "STOP").exists())
        self.assertIn("missing", result.stdout + result.stderr)
        self.assertEqual(result.returncode, 4)

    def test_skips_a_directory_that_is_not_a_session(self):
        """G5.1 — a dir without run.json is left alone — stray folders collect STOP files."""
        self.write_latest(five_hour=(95, FAR_RESET))
        stray = self.sessions / "notes"
        stray.mkdir()
        self.run_tool(GUARD, "--once")
        self.assertFalse((stray / "STOP").exists())

    def test_watch_acts_when_usage_crosses_between_polls(self):
        """G6.1 — `--watch` re-reads each poll — a watch started under the cap never fires."""
        self.write_latest(five_hour=(50, FAR_RESET))
        live = self.session("a-live", "implement")
        watcher = subprocess.Popen(
            [sys.executable, str(GUARD), "--watch", "1"], env=self.env(),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            time.sleep(1.5)
            self.assertFalse((live / "STOP").exists())
            self.write_latest(five_hour=(95, FAR_RESET))
            deadline = time.time() + 5
            while time.time() < deadline and not (live / "STOP").exists():
                time.sleep(0.2)
            self.assertTrue((live / "STOP").exists())
        finally:
            watcher.kill()
            watcher.wait()


# ------------------------------------------------------------------------------------------------
# The guard's sessions root is --runs-root (repeatable), else $ROBOWRIGHT_SESSIONS_ROOT, else
# `sessions_root` in ~/.claude/robowright/launch.json — never a built-in path; with none of them it
# refuses by name, exits 2 and writes no STOP. launch.json's root is read as the launcher reads it:
# a leading `~/` is $HOME followed by everything after the `~`, so `~//abs` is $HOME/abs; a bare `~`
# or a `~user/…` is read as written, against the cwd.

SESSION = "sample-001-x"
SESSION_ELSEWHERE = "sample-002-x"
# A user every macOS and Linux box has, so `~root/…` expanded would name a real home outside the scratch dirs.
OTHER_USER = "root"
# An old machine default the guard no longer reads (U1's `usage-guard:41` carried one), under the scratch HOME.
OLD_DEFAULT = Path("Projects/robowright-sessions")


class GuardSessionsRoot(Scratch):
    """G7–G8 · where the guard looks for sessions. A scratch HOME and cwd for every run;
    $ROBOWRIGHT_SESSIONS_ROOT only where a test sets it, since Scratch.env() sets it for every other test."""

    def setUp(self):
        super().setUp()
        # Resolved, so a path the guard builds from $HOME is the path the test looks at (macOS's temp
        # dir sits under /var, a link to /private/var).
        base = Path(os.path.realpath(self.root))
        self.base = base
        self.home = base / "home"
        self.home.mkdir()
        self.cwd = base / "cwd"
        self.cwd.mkdir()
        self.launch_json = self.home / ".claude" / "robowright" / "launch.json"
        self.env_root = None

    def env(self):
        env = {key: value for key, value in super().env().items() if key != "ROBOWRIGHT_SESSIONS_ROOT"}
        env["HOME"] = str(self.home)
        if self.env_root is not None:
            env["ROBOWRIGHT_SESSIONS_ROOT"] = self.env_root
        return env

    # ------------------------------------------------------------ given

    def given_session_at(self, root, name=SESSION):
        """A non-done session (phase implement) at <root>/<name>."""
        path = Path(root) / name
        path.mkdir(parents=True)
        (path / "run.json").write_text(json.dumps({"phase": "implement"}))
        return path

    def given_launch_settings(self, **settings):
        # Every install's launch.json carries `repos` (owner_git.py); the guards read past it.
        self.given_launch_json_text(json.dumps(dict({"repos": ["~/Code/sample"]}, **settings)) + "\n")

    def given_launch_json_text(self, text):
        self.launch_json.parent.mkdir(parents=True, exist_ok=True)
        self.launch_json.write_text(text)

    def given_usage_over(self, percent=95):
        self.write_latest(five_hour=(percent, FAR_RESET))

    # ------------------------------------------------------------ when

    def guard(self, *args, timeout=20):
        """usage-guard as a subprocess, from the scratch cwd under the scratch HOME."""
        return subprocess.run(
            [sys.executable, str(GUARD), *args], capture_output=True, text=True,
            env=self.env(), cwd=str(self.cwd), timeout=timeout,
        )

    # ------------------------------------------------------------ then

    def assertRefusedForSessionsRoot(self, done):
        """Exit 2 and one stderr line naming launch.json, $ROBOWRIGHT_SESSIONS_ROOT and --runs-root."""
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        lines = done.stderr.splitlines()
        self.assertEqual(len(lines), 1, done.stderr)
        line = lines[0]
        # The brief spells the file `~/.claude/robowright/launch.json`; spend-guard.py prints it expanded.
        self.assertTrue(
            any(name in line for name in ("~/.claude/robowright/launch.json", str(self.launch_json))),
            f"refusal does not name launch.json: {line}",
        )
        self.assertIn("ROBOWRIGHT_SESSIONS_ROOT", line)
        self.assertIn("--runs-root", line)

    def assertStopped(self, *sessions):
        for session in sessions:
            self.assertTrue((session / "STOP").exists(), f"no STOP in {session}")

    def assertNotStopped(self, *sessions):
        for session in sessions:
            self.assertFalse((session / "STOP").exists(), f"STOP written into {session}")

    # ------------------------------------------------------------ G7 · flag, else env, else launch.json, else refuse

    def test_guard_root__stops_only_under_the_runs_root_when_the_env_and_launch_json_name_other_roots(self):
        """G7.1 — --runs-root wins over the env and launch.json — a guard pointed at one root would STOP sessions under another."""
        self.given_usage_over()
        flagged = self.given_session_at(self.base / "flag-root")
        from_env = self.given_session_at(self.base / "env-root")
        from_file = self.given_session_at(self.home / "file-root")
        self.env_root = str(self.base / "env-root")
        self.given_launch_settings(sessions_root="~/file-root")

        self.guard("--once", "--runs-root", str(self.base / "flag-root"))

        self.assertStopped(flagged)
        self.assertNotStopped(from_env, from_file)

    def test_guard_root__stops_under_every_runs_root_given(self):
        """G7.2 — --runs-root is repeatable — a second root's sessions would run past the ceiling."""
        self.given_usage_over()
        first = self.given_session_at(self.base / "flag-root")
        second = self.given_session_at(self.base / "second-flag-root", SESSION_ELSEWHERE)

        self.guard("--once", "--runs-root", str(self.base / "flag-root"),
                   "--runs-root", str(self.base / "second-flag-root"))

        self.assertStopped(first, second)

    def test_guard_root__stops_under_the_env_root_and_not_the_launch_json_root_when_both_are_set(self):
        """G7.3 — the env root wins over launch.json — the Owner's override would be ignored."""
        self.given_usage_over()
        from_env = self.given_session_at(self.base / "env-root")
        from_file = self.given_session_at(self.home / "file-root")
        self.env_root = str(self.base / "env-root")
        self.given_launch_settings(sessions_root="~/file-root")

        self.guard("--once")

        self.assertStopped(from_env)
        self.assertNotStopped(from_file)

    def test_guard_root__stops_under_launch_json_s_sessions_root_with_no_flag_and_no_env(self):
        """G7.4 — launch.json's sessions_root is read — an install configured only there would never be enforced."""
        self.given_usage_over()
        from_file = self.given_session_at(self.base / "file-root")
        at_old_default = self.given_session_at(self.home / OLD_DEFAULT)
        self.given_launch_settings(sessions_root=str(self.base / "file-root"))

        self.guard("--once")

        self.assertStopped(from_file)
        self.assertNotStopped(at_old_default)

    def test_guard_root__reads_launch_json_when_the_env_root_is_empty(self):
        """G7.5 — an empty $ROBOWRIGHT_SESSIONS_ROOT is unset — it would be taken as the cwd, or hide launch.json."""
        self.given_usage_over()
        from_file = self.given_session_at(self.base / "file-root")
        in_cwd = self.given_session_at(self.cwd, SESSION_ELSEWHERE)
        self.env_root = ""
        self.given_launch_settings(sessions_root=str(self.base / "file-root"))

        self.guard("--once")

        self.assertStopped(from_file)
        self.assertNotStopped(in_cwd)

    def test_guard_root__refuses_by_name_and_writes_no_stop_with_nothing_configured_even_at_100_percent(self):
        """G7.6 — nothing configured is a named refusal that writes nothing — a built-in root would STOP one install's sessions on another's machine."""
        self.given_usage_over(100)
        at_old_default = self.given_session_at(self.home / OLD_DEFAULT)
        in_cwd = self.given_session_at(self.cwd, SESSION_ELSEWHERE)

        done = self.guard("--once")

        self.assertRefusedForSessionsRoot(done)
        self.assertNotStopped(at_old_default, in_cwd)

    def test_guard_root__refuses_by_name_when_the_env_root_is_empty_and_there_is_no_launch_json(self):
        """G7.7 — an empty env var configures nothing — it would be taken as the cwd and STOP what sits there."""
        self.given_usage_over(100)
        in_cwd = self.given_session_at(self.cwd)
        self.env_root = ""

        done = self.guard("--once")

        self.assertRefusedForSessionsRoot(done)
        self.assertNotStopped(in_cwd)

    def test_guard_root__refuses_by_name_when_sessions_root_is_an_empty_string(self):
        """G7.8 — an empty sessions_root is no root — it would be taken as the cwd and STOP what sits there."""
        self.given_usage_over(100)
        in_cwd = self.given_session_at(self.cwd)
        self.given_launch_settings(sessions_root="")

        done = self.guard("--once")

        self.assertRefusedForSessionsRoot(done)
        self.assertNotStopped(in_cwd)

    def test_guard_root__refuses_by_name_when_sessions_root_is_not_a_string(self):
        """G7.9 — a non-string sessions_root is no root — it would crash, or be read as a path it is not."""
        self.given_usage_over(100)
        in_cwd = self.given_session_at(self.cwd)
        for value in (5, ["~/x"], None, {"path": "~/x"}):
            with self.subTest(sessions_root=value):
                self.given_launch_settings(sessions_root=value)

                done = self.guard("--once")

                self.assertRefusedForSessionsRoot(done)
                self.assertNotStopped(in_cwd)

    def test_guard_root__refuses_by_name_when_launch_json_is_not_json(self):
        """G7.10 — a launch.json that does not parse names no root: a named refusal — a traceback, or a silent fallback, instead."""
        self.given_usage_over(100)
        in_cwd = self.given_session_at(self.cwd)
        self.given_launch_json_text('{"sessions_root": "~/x",\n')

        done = self.guard("--once")

        self.assertRefusedForSessionsRoot(done)
        self.assertNotStopped(in_cwd)

    def test_guard_root__refuses_by_name_when_launch_json_is_unreadable(self):
        """G7.14 — a launch.json that cannot be read names no root: a named refusal — a traceback instead (a directory stands in for an unreadable file)."""
        self.given_usage_over(100)
        in_cwd = self.given_session_at(self.cwd)
        self.launch_json.mkdir(parents=True)

        done = self.guard("--once")

        self.assertRefusedForSessionsRoot(done)
        self.assertNotStopped(in_cwd)

    def test_guard_root__refuses_by_name_when_launch_json_is_not_an_object(self):
        """G7.15 — a launch.json that is not an object has no sessions_root — `.get` on a list would crash."""
        self.given_usage_over(100)
        in_cwd = self.given_session_at(self.cwd)
        self.given_launch_json_text("[]\n")

        done = self.guard("--once")

        self.assertRefusedForSessionsRoot(done)
        self.assertNotStopped(in_cwd)

    def test_guard_root__watch_refuses_once_instead_of_polling_with_nothing_configured(self):
        """G7.11 — `--watch` refuses before its poll loop — it would spin forever enforcing nothing, or print the refusal every poll."""
        self.given_usage_over(100)
        try:
            done = self.guard("--watch", "1", timeout=10)
        except subprocess.TimeoutExpired:
            self.fail("usage-guard --watch 1 was still running after 10 s with nothing configured")

        self.assertRefusedForSessionsRoot(done)

    def test_guard_root__a_launch_json_root_that_does_not_exist_is_no_sessions_and_no_traceback(self):
        """G7.12 — a configured root that is not there yet holds no sessions — the guard would crash on a fresh install.
        Guard: against `open_sessions` listing the root with `os.listdir`, which raises on a missing dir."""
        self.given_usage_over()
        self.given_launch_settings(sessions_root=str(self.base / "not-created-yet"))

        done = self.guard("--once")

        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)

    def test_guard_root__help_names_the_new_precedence_and_not_the_old_default(self):
        """G7.13 — --help says where the root comes from — the Owner would configure a path the guard no longer reads."""
        done = self.guard("--help")

        self.assertEqual(done.returncode, 0, done.stderr)
        for part in ("--runs-root", "ROBOWRIGHT_SESSIONS_ROOT", "launch.json", "sessions_root"):
            self.assertIn(part, done.stdout)
        self.assertNotIn(str(OLD_DEFAULT), done.stdout)

    # ------------------------------------------------------------ G8 · launch.json's root, read as the launcher reads it

    def test_guard_root__stops_under_home_abs_when_launch_json_names_tilde_double_slash_abs(self):
        """G8.1 — launch.json's `~//abs` is $HOME/abs, as the launcher reads it — joined as a path, `/abs` drops $HOME and the install's sessions run past the ceiling."""
        self.given_usage_over()
        under_home = self.given_session_at(self.home / "abs")
        self.given_launch_settings(sessions_root="~//abs")

        self.guard("--once")

        self.assertStopped(under_home)

    def test_guard_root__stops_under_home_abs_when_launch_json_names_tilde_abs(self):
        """G8.2 — launch.json's `~/abs` is $HOME/abs — the install's root would be missed, or a dir named `~` under the cwd read instead."""
        self.given_usage_over()
        under_home = self.given_session_at(self.home / "abs")
        unexpanded = self.given_session_at(self.cwd / "~" / "abs", SESSION_ELSEWHERE)
        self.given_launch_settings(sessions_root="~/abs")

        self.guard("--once")

        self.assertStopped(under_home)
        self.assertNotStopped(unexpanded)

    def test_guard_root__reads_a_bare_tilde_as_a_dir_named_tilde_under_the_cwd(self):
        """G8.3 — launch.json's bare `~` is read as written, as the launcher reads it — the guard would STOP sessions under $HOME the launcher never put there."""
        self.given_usage_over()
        in_home = self.given_session_at(self.home)
        as_written = self.given_session_at(self.cwd / "~", SESSION_ELSEWHERE)
        self.given_launch_settings(sessions_root="~")

        self.guard("--once")

        self.assertStopped(as_written)
        self.assertNotStopped(in_home)

    def test_guard_root__reads_tilde_user_abs_as_written_and_not_as_that_users_home(self):
        """G8.4 — launch.json's `~root/abs` is read as written — the guard would look in another user's home, where the launcher reads `<cwd>/~root/abs`."""
        self.given_usage_over()
        as_written = self.given_session_at(self.cwd / f"~{OTHER_USER}" / "abs")
        self.given_launch_settings(sessions_root=f"~{OTHER_USER}/abs")

        self.guard("--once")

        self.assertStopped(as_written)


# ------------------------------------------------------------------------------------------------
# `claude-usage --record <file|->` (rows R1–R6): the Desktop app's own usage tool's text, its `plan`
# object, recorded into latest.json (`source: desktop-app`, the gate windows, `model_windows`) and
# plan.json (the plan's slow facts and the gate windows the app's card did not show). Anything outside
# the recognised shape refuses the whole reading: exit 2, one stderr line, nothing written. Fixtures are
# invented values in the tool's shape, written as UTF-8 files: the model-window label's dot is U+00B7.

DOT = "·"
FIVE_HOUR_LABEL = "5-hour limit"
WEEKLY_LABEL = f"Weekly {DOT} all models"
FAR_RESET_ISO = "2100-01-01T00:00:00Z"
PLAN_NAME = "Sample Plan"


def model_label(model):
    return f"Weekly {DOT} {model}"


def iso_z(epoch):
    """An epoch as the app writes an instant: ISO-8601 with a trailing Z."""
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def app_window(label, used, resets_at=FAR_RESET_ISO, resets_in="in 3 days"):
    return {"label": label, "percentUsed": used, "resetsAt": resets_at, "resetsIn": resets_in}


def full_windows(five_hour=12.5, seven_day=34, fable=15):
    """The three window kinds: the 5-hour, the weekly all-models, and one model's weekly window."""
    return [
        app_window(FIVE_HOUR_LABEL, five_hour, resets_in="in 4 hr"),
        app_window(WEEKLY_LABEL, seven_day),
        app_window(model_label("Fable"), fable),
    ]


def app_reading(windows, status="ok", plan_name=PLAN_NAME, extra_enabled=True):
    """The app tool's text: `plan` is what --record reads; `context` and other top-level keys are ignored."""
    return {
        "plan": {
            "status": status,
            "plan": plan_name,
            "windows": windows,
            "extraUsage": {"enabled": extra_enabled, "note": "sample"},
        },
        "context": ["ignored by --record"],
        "version": "sample-1",
    }


def without(mapping, key):
    return {k: v for k, v in mapping.items() if k != key}


class RecordScratch(Scratch):
    """The app's text in a UTF-8 file outside the usage dir; the scripts run with UTF-8 stdio, so a label
    with U+00B7 or U+2022 reads back as written."""

    def setUp(self):
        super().setUp()
        self.plan_json = self.usage_dir / "plan.json"
        self.app_file = self.root / "app-usage.json"

    def env(self):
        return {**super().env(), "PYTHONIOENCODING": "utf-8"}

    def run_tool(self, tool, *args, stdin=""):
        return subprocess.run(
            [sys.executable, str(tool), *args], input=stdin, capture_output=True, encoding="utf-8",
            env=self.env(), timeout=20,
        )

    # ------------------------------------------------------------ given

    def given_app_text(self, text):
        self.app_file.write_bytes(text.encode("utf-8"))

    def given_app_reading(self, reading):
        self.given_app_text(json.dumps(reading, ensure_ascii=False))

    def given_prior_readings(self):
        """A tap reading and an earlier app plan file, so a refusal that writes anything shows."""
        self.write_latest(five_hour=(10, FAR_RESET), seven_day=(20, FAR_RESET), source="status-line")
        self.plan_json.write_text(json.dumps({
            "recorded_at": int(time.time()) - 3600, "source": "desktop-app", "plan": PLAN_NAME,
            "extra_usage": False, "absent": ["five_hour"],
        }) + "\n")
        return self.usage_dir_state()

    def given_app_latest(self, five_hour=None, seven_day=None, model_windows=None, age_seconds=0):
        """A latest.json as --record writes it: no session_id; source, plan, extra_usage, model_windows."""
        self.write_latest(
            five_hour=five_hour, seven_day=seven_day, age_seconds=age_seconds, session_id=None,
            source="desktop-app", plan=PLAN_NAME, extra_usage=True, model_windows=model_windows or {},
        )

    def given_tap_latest(self, five_hour=None, seven_day=None, age_seconds=0):
        self.write_latest(five_hour=five_hour, seven_day=seven_day, age_seconds=age_seconds, source="status-line")

    # ------------------------------------------------------------ when

    def record(self, *args):
        return self.run_tool(READER, "--record", str(self.app_file), *args)

    # ------------------------------------------------------------ then

    def usage_dir_state(self):
        """Every entry in the usage dir and its bytes; None when the dir is not there."""
        if not self.usage_dir.exists():
            return None
        return {p.name: (p.read_bytes() if p.is_file() else "<dir>") for p in sorted(self.usage_dir.iterdir())}

    def latest_record(self):
        return json.loads(self.latest.read_text())

    def plan_record(self):
        return json.loads(self.plan_json.read_text())

    def assertRefused(self, done, before, *named):
        """Exit 2, one stderr line containing each of `named`, and the usage dir exactly as before."""
        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        lines = done.stderr.splitlines()
        self.assertEqual(len(lines), 1, done.stderr)
        for part in named:
            self.assertIn(part, lines[0])
        self.assertEqual(self.usage_dir_state(), before)


class RecordWrites(RecordScratch):
    """R1–R2 · what a recognised reading writes."""

    def test_record__writes_source_plan_gate_windows_and_model_windows_and_no_session_id__from_a_full_reading(self):
        """R1.1 — a full app reading becomes latest.json in the documented shape — the gate and the guard read nothing, or a key they do not know."""
        in_three_hours = int(time.time()) + 3 * 3600
        self.given_app_reading(app_reading([
            app_window(FIVE_HOUR_LABEL, 12.5, iso_z(in_three_hours), "in 3 hr"),
            app_window(WEEKLY_LABEL, 34, "2099-12-31T23:30:00-01:30"),
            app_window(model_label("Fable"), 15, FAR_RESET_ISO),
        ], extra_enabled=True))

        done = self.record()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        record = self.latest_record()
        self.assertEqual(set(record), {"captured_at", "source", "plan", "extra_usage", "five_hour", "seven_day",
                                       "model_windows"})
        self.assertLess(abs(record["captured_at"] - time.time()), 5)
        self.assertEqual(record["source"], "desktop-app")
        self.assertEqual(record["plan"], PLAN_NAME)
        self.assertIs(record["extra_usage"], True)
        self.assertEqual(record["five_hour"], {"used_percentage": 12.5, "resets_at": in_three_hours})
        # 2099-12-31T23:30 at -01:30 is 2100-01-01T01:00Z: FAR_RESET + 3600.
        self.assertEqual(record["seven_day"], {"used_percentage": 34, "resets_at": 4102448400})
        self.assertEqual(record["model_windows"], {"Fable": {"used_percentage": 15, "resets_at": FAR_RESET}})

    def test_record__prints_the_report_of_the_reading_it_just_recorded(self):
        """R1.2 — --record prints the normal report of the new reading — the Lead needs a second call, or quotes the old one."""
        self.given_tap_latest(five_hour=(77.5, FAR_RESET), seven_day=(66, FAR_RESET))
        self.given_app_reading(app_reading(full_windows(five_hour=12.5, seven_day=34)))

        done = self.record()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for part in ("five_hour", "12.5%", "seven_day", "34%", "age"):
            self.assertIn(part, done.stdout)
        self.assertNotIn("77.5%", done.stdout)

    def test_record__keeps_model_windows_in_the_order_the_app_listed_them(self):
        """R1.3 — model_windows keep the app's order — the text lists them in an order the app never showed."""
        self.given_app_reading(app_reading([
            app_window(FIVE_HOUR_LABEL, 12.5),
            app_window(WEEKLY_LABEL, 34),
            app_window(model_label("Quill"), 61),
            app_window(model_label("Fable"), 15),
        ]))

        self.record()

        self.assertEqual(list(self.latest_record()["model_windows"]), ["Quill", "Fable"])

    def test_record__leaves_only_latest_json_and_plan_json_in_the_usage_dir(self):
        """R1.4 — the two files are replaced atomically, no temp file left — a reader finds a half-written file or litter."""
        self.given_app_reading(app_reading(full_windows()))

        self.record()

        self.assertEqual(sorted(os.listdir(self.usage_dir)), ["latest.json", "plan.json"])

    def test_record__creates_the_usage_dir_when_it_is_not_there_yet(self):
        """R1.5 — a machine the tap never ran on can record — a Desktop-only Lead's first --record fails."""
        self.usage_dir.rmdir()
        self.given_app_reading(app_reading(full_windows()))

        done = self.record()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.latest_record()["source"], "desktop-app")
        self.assertTrue(self.plan_json.exists())

    def test_record__lists_five_hour_absent_and_writes_no_five_hour__when_the_app_shows_no_5_hour_window(self):
        """R2.1 — a 5-hour window the card does not show is absent on the plan — it is invented, or lost as unknown."""
        self.given_app_reading(app_reading([app_window(WEEKLY_LABEL, 34), app_window(model_label("Fable"), 15)]))

        self.record()

        record = self.latest_record()
        self.assertNotIn("five_hour", record)
        self.assertEqual(record["seven_day"]["used_percentage"], 34)
        self.assertEqual(self.plan_record()["absent"], ["five_hour"])

    def test_record__lists_nothing_absent__when_the_app_shows_both_gate_windows_over_an_older_plan_file(self):
        """R2.2 — both gate windows shown is `absent: []`, replacing an older list — a window the plan has would stay absent."""
        self.given_prior_readings()
        self.given_app_reading(app_reading(full_windows()))

        self.record()

        self.assertEqual(self.plan_record()["absent"], [])

    def test_record__lists_seven_day_absent__when_the_app_shows_no_weekly_all_models_window(self):
        """R2.3 — no `Weekly · all models` window is seven_day absent — the weekly gate is invented, or lost as unknown."""
        self.given_app_reading(app_reading([app_window(FIVE_HOUR_LABEL, 12.5), app_window(model_label("Fable"), 15)]))

        self.record()

        self.assertNotIn("seven_day", self.latest_record())
        self.assertEqual(self.plan_record()["absent"], ["seven_day"])

    def test_record__lists_both_gate_windows_absent__when_the_app_shows_only_model_windows(self):
        """R2.4 — a card with only model windows lists both gate windows absent — a model window is read as a gate window."""
        self.given_app_reading(app_reading([app_window(model_label("Fable"), 15)]))

        self.record()

        record = self.latest_record()
        self.assertNotIn("five_hour", record)
        self.assertNotIn("seven_day", record)
        self.assertCountEqual(self.plan_record()["absent"], ["five_hour", "seven_day"])

    def test_record__plan_json_carries_recorded_at_source_plan_and_extra_usage(self):
        """R2.5 — plan.json has the documented keys — a reader of the plan's slow facts finds other keys, or none."""
        self.given_app_reading(app_reading(full_windows(), plan_name=PLAN_NAME, extra_enabled=False))

        self.record()

        plan = self.plan_record()
        self.assertEqual(set(plan), {"recorded_at", "source", "plan", "extra_usage", "absent"})
        self.assertLess(abs(plan["recorded_at"] - time.time()), 5)
        self.assertEqual(plan["source"], "desktop-app")
        self.assertEqual(plan["plan"], PLAN_NAME)
        self.assertIs(plan["extra_usage"], False)


class RecordRefuses(RecordScratch):
    """R3 · a reading outside the recognised shape is refused whole: exit 2, one stderr line naming the cause,
    latest.json and plan.json byte-identical to before (or still absent)."""

    def refuse_case(self, text, *args):
        """Prior files in place, the app file holding `text`, then --record: (result, the usage dir before)."""
        before = self.given_prior_readings()
        self.given_app_text(text)
        return self.record(*args), before

    def reading_text(self, windows, **plan_fields):
        return json.dumps(app_reading(windows, **plan_fields), ensure_ascii=False)

    def test_record__refuses_naming_unavailable__when_the_plan_status_is_unavailable(self):
        """R3.1 — `unavailable` is refused by name — a reading the app could not take is recorded as fresh."""
        done, before = self.refuse_case(self.reading_text([], status="unavailable"))

        self.assertRefused(done, before, "unavailable")

    def test_record__refuses_naming_not_applicable__when_the_plan_status_is_not_applicable(self):
        """R3.2 — `not_applicable` is refused by name — a plan without limits is recorded as 0% everywhere."""
        done, before = self.refuse_case(self.reading_text([], status="not_applicable"))

        self.assertRefused(done, before, "not_applicable")

    def test_record__refuses_naming_the_status__when_it_is_any_other_value_or_missing(self):
        """R3.3 — every status but `ok` refuses, the line naming it — an unknown status is guessed to be ok."""
        cases = [
            ("another status", self.reading_text(full_windows(), status="paused"), "paused"),
            ("no status", json.dumps({"plan": without(app_reading(full_windows())["plan"], "status")},
                                     ensure_ascii=False), "status"),
        ]
        for label, text, named in cases:
            with self.subTest(label):
                done, before = self.refuse_case(text)

                self.assertRefused(done, before, named)

    def test_record__refuses_quoting_the_label__when_a_label_is_outside_the_three_shapes(self):
        """R3.4 — a label outside the three shapes is refused, quoted — a look-alike is guessed into a window it is not."""
        for label in ("Monthly limit", "5-hour Limit", "5 hour limit", f"weekly {DOT} all models",
                      "Weekly - Fable", "Weekly • Fable", f"Weekly{DOT}Fable", f"Weekly {DOT}Fable",
                      f"Weekly{DOT} Fable"):
            with self.subTest(label=label):
                done, before = self.refuse_case(self.reading_text(full_windows() + [app_window(label, 5)]))

                self.assertRefused(done, before, label)

    def test_record__refuses__when_the_model_name_is_not_1_to_40_printable_characters(self):
        """R3.5 — a model name empty, over 40 characters or holding a control character is refused — an unbounded or unprintable key reaches the terminal."""
        for label, model in (("41 characters", "F" * 41), ("empty", ""), ("a tab", "Fa\tble")):
            with self.subTest(label):
                done, before = self.refuse_case(self.reading_text(full_windows() + [app_window(model_label(model), 5)]))

                self.assertRefused(done, before)

    def test_record__refuses_quoting_the_label__when_the_model_name_is_41_characters(self):
        """R3.6 — the over-long model label is quoted in the refusal — the Lead cannot tell which window was refused."""
        label = model_label("F" * 41)
        done, before = self.refuse_case(self.reading_text(full_windows() + [app_window(label, 5)]))

        self.assertRefused(done, before, label)

    def test_record__refuses_naming_label__when_a_label_is_missing_or_not_a_string(self):
        """R3.7 — a window without a string label is refused — it is skipped, or crashes the writer."""
        for case, window in (("missing", without(app_window(FIVE_HOUR_LABEL, 12.5), "label")),
                             ("a number", {**app_window(FIVE_HOUR_LABEL, 12.5), "label": 5})):
            with self.subTest(case):
                done, before = self.refuse_case(self.reading_text([window, app_window(WEEKLY_LABEL, 34)]))

                self.assertRefused(done, before, "label")

    def test_record__refuses_naming_percentUsed__when_it_is_missing_a_string_a_bool_or_outside_0_to_100(self):
        """R3.8 — percentUsed is a finite number 0–100, bools excluded — a gate reads `true` as 1%, NaN as under, or 101 as a reading."""
        bad_values = [("a string", "8"), ("true", True), ("below 0", -1), ("above 100", 100.5),
                      ("NaN", float("nan")), ("infinity", float("inf"))]
        cases = [(label, [{**app_window(FIVE_HOUR_LABEL, 12.5), "percentUsed": value}, app_window(WEEKLY_LABEL, 34)])
                 for label, value in bad_values]
        cases.append(("missing", [without(app_window(FIVE_HOUR_LABEL, 12.5), "percentUsed"),
                                  app_window(WEEKLY_LABEL, 34)]))
        cases.append(("101 on a model window", full_windows()[:2] + [app_window(model_label("Fable"), 101)]))
        for label, windows in cases:
            with self.subTest(label):
                done, before = self.refuse_case(self.reading_text(windows))

                self.assertRefused(done, before, "percentUsed")

    def test_record__refuses_naming_resetsAt__when_it_is_not_an_iso_instant_with_an_offset(self):
        """R3.9 — resetsAt is an ISO instant with an offset or Z — an offset-less time is read in the machine's zone, hours off."""
        bad_values = [("offset-less", "2100-01-01T00:00:00"), ("a date only", "2100-01-01"), ("prose", "in 3 hr"),
                      ("empty", ""), ("a number", FAR_RESET), ("null", None)]
        cases = [(label, [{**app_window(FIVE_HOUR_LABEL, 12.5), "resetsAt": value}, app_window(WEEKLY_LABEL, 34)])
                 for label, value in bad_values]
        cases.append(("missing", [without(app_window(FIVE_HOUR_LABEL, 12.5), "resetsAt"),
                                  app_window(WEEKLY_LABEL, 34)]))
        cases.append(("offset-less on a model window",
                      full_windows()[:2] + [app_window(model_label("Fable"), 15, "2100-01-01T00:00:00")]))
        for label, windows in cases:
            with self.subTest(label):
                done, before = self.refuse_case(self.reading_text(windows))

                self.assertRefused(done, before, "resetsAt")

    def test_record__refuses_naming_windows__when_windows_is_not_a_list(self):
        """R3.10 — `windows` must be a list — an object or null is read as no windows and every gate window recorded absent."""
        base = app_reading(full_windows())
        for label, plan in (("an object", {**base["plan"], "windows": {}}),
                            ("a string", {**base["plan"], "windows": FIVE_HOUR_LABEL}),
                            ("null", {**base["plan"], "windows": None}),
                            ("missing", without(base["plan"], "windows"))):
            with self.subTest(label):
                done, before = self.refuse_case(json.dumps({**base, "plan": plan}, ensure_ascii=False))

                self.assertRefused(done, before, "windows")

    def test_record__refuses_naming_plan__when_plan_is_not_an_object(self):
        """R3.11 — the top-level `plan` must be an object — a string or null crashes the writer, or records nothing as fresh."""
        base = app_reading(full_windows())
        for label, text in (("a string", json.dumps({**base, "plan": PLAN_NAME})),
                            ("a list", json.dumps({**base, "plan": []})),
                            ("null", json.dumps({**base, "plan": None})),
                            ("missing", json.dumps(without(base, "plan")))):
            with self.subTest(label):
                done, before = self.refuse_case(text)

                self.assertRefused(done, before, "plan")

    def test_record__refuses_naming_plan__when_the_plan_name_is_not_a_string(self):
        """R3.12 — the plan's name is a string — a number or null reaches plan.json and the terminal unchecked."""
        base = app_reading(full_windows())
        for label, plan in (("a number", {**base["plan"], "plan": 5}),
                            ("null", {**base["plan"], "plan": None}),
                            ("missing", without(base["plan"], "plan"))):
            with self.subTest(label):
                done, before = self.refuse_case(json.dumps({**base, "plan": plan}, ensure_ascii=False))

                self.assertRefused(done, before, "plan")

    def test_record__refuses_naming_extraUsage__when_it_is_missing_or_enabled_is_not_a_bool(self):
        """R3.13 — extraUsage is an object with a bool `enabled` — `extra_usage` is recorded as a guess."""
        base = app_reading(full_windows())
        for label, plan in (("missing", without(base["plan"], "extraUsage")),
                            ("not an object", {**base["plan"], "extraUsage": True}),
                            ("enabled a string", {**base["plan"], "extraUsage": {"enabled": "yes"}}),
                            ("enabled missing", {**base["plan"], "extraUsage": {"note": "sample"}})):
            with self.subTest(label):
                done, before = self.refuse_case(json.dumps({**base, "plan": plan}, ensure_ascii=False))

                self.assertRefused(done, before, "extraUsage")

    def test_record__refuses_quoting_the_label__when_a_label_appears_twice(self):
        """R3.14 — a label shown twice is refused, quoted — one of two different numbers is kept by guess."""
        for label, windows in (
            ("the 5-hour window twice", full_windows() + [app_window(FIVE_HOUR_LABEL, 40)]),
            ("a model window twice", full_windows() + [app_window(model_label("Fable"), 9)]),
        ):
            with self.subTest(label):
                done, before = self.refuse_case(self.reading_text(windows))

                self.assertRefused(done, before, windows[-1]["label"])

    def test_record__refuses_naming_json__when_the_input_is_not_json(self):
        """R3.15 — input that does not parse is refused — a traceback, or an empty reading recorded."""
        for label, text in (("truncated", '{"plan": {"status": "ok",'), ("empty", "")):
            with self.subTest(label):
                done, before = self.refuse_case(text)

                self.assertRefused(done, before)
                self.assertIn("json", done.stderr.lower())

    def test_record__refuses__when_the_input_is_json_but_not_an_object(self):
        """R3.16 — top-level JSON that is not an object is refused — `.get` on a list crashes with a traceback."""
        for label, text in (("a list", json.dumps([app_reading(full_windows())])), ("a string", '"ok"')):
            with self.subTest(label):
                done, before = self.refuse_case(text)

                self.assertRefused(done, before)

    def test_record__refuses_naming_the_path__when_the_file_cannot_be_read(self):
        """R3.17 — an unreadable file is refused, naming it — a traceback, or the last reading reported as if new."""
        missing = self.root / "not-written.json"
        a_directory = self.root / "a-directory"
        a_directory.mkdir()
        for path in (missing, a_directory):
            with self.subTest(path=path.name):
                before = self.given_prior_readings()

                done = self.run_tool(READER, "--record", str(path))

                self.assertRefused(done, before, str(path))

    def test_record__writes_neither_file__when_a_reading_is_refused_with_no_files_there_before(self):
        """R3.18 — a refusal on an empty usage dir leaves it empty — a half-written latest.json or plan.json is read as a reading."""
        self.given_app_reading(app_reading(full_windows()[:2] + [app_window(model_label("Fable"), 101)]))

        done = self.record()

        self.assertRefused(done, {}, "percentUsed")
        self.assertFalse(self.latest.exists())
        self.assertFalse(self.plan_json.exists())

    def test_record__accepts_percent_used_at_0_and_at_100(self):
        """R3.19 — 0 and 100 are inside the range — a full or empty window is refused and the Lead has no reading."""
        self.given_app_reading(app_reading([app_window(FIVE_HOUR_LABEL, 0), app_window(WEEKLY_LABEL, 100)]))

        done = self.record()

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        record = self.latest_record()
        self.assertEqual(record["five_hour"]["used_percentage"], 0)
        self.assertEqual(record["seven_day"]["used_percentage"], 100)

    def test_record__accepts_a_model_name_of_exactly_40_characters(self):
        """R3.20 — a 40-character model name is inside the bound — a long model name is refused and the whole reading lost."""
        self.given_app_reading(app_reading(full_windows()[:2] + [app_window(model_label("F" * 40), 8)]))

        done = self.record()

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(list(self.latest_record()["model_windows"]), ["F" * 40])

    def test_record__reads_a_trailing_z_and_an_explicit_offset_as_the_same_instant(self):
        """R3.21 — Z, +00:00 and +05:30 name one instant — a Z is refused on Python before 3.11, or an offset ignored."""
        for resets_at in ("2100-01-01T00:00:00Z", "2100-01-01T00:00:00+00:00", "2100-01-01T05:30:00+05:30"):
            with self.subTest(resets_at=resets_at):
                self.given_app_reading(app_reading([app_window(FIVE_HOUR_LABEL, 12.5, resets_at),
                                                    app_window(WEEKLY_LABEL, 34)]))

                done = self.record()

                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.latest_record()["five_hour"]["resets_at"], FAR_RESET)


class RecordNearMiss(RecordScratch):
    """R8 · a label one spelling away from a gate window is refused, never recorded as a model window."""

    refuse_case = RecordRefuses.refuse_case
    reading_text = RecordRefuses.reading_text

    def test_record__refuses_quoting_the_label__when_a_model_name_reads_as_all_models_beside_the_exact_window(self):
        """R8.1 — a model name carrying the all-models words is refused, quoted — a look-alike of the weekly gate is recorded as a model window."""
        for model in ("All models", "ALL MODELS", "all models ", " all models", "all models (Sample)", "all-models",
                      "AllModels"):
            label = model_label(model)
            with self.subTest(label=label):
                done, before = self.refuse_case(self.reading_text(full_windows() + [app_window(label, 5)]))

                self.assertRefused(done, before, label)

    def test_record__refuses_and_writes_nothing__when_a_near_miss_stands_in_for_the_all_models_window(self):
        """R8.2 — a near-miss in place of the weekly gate is refused, nothing written — seven_day is listed absent and a 99% week clears."""
        label = model_label("All models")
        done, before = self.refuse_case(self.reading_text([app_window(FIVE_HOUR_LABEL, 12.5), app_window(label, 99)]))

        self.assertRefused(done, before, label)

    def test_record__records_the_model_window__when_its_name_only_shares_letters_with_all_models(self):
        """R8.3 — a real model name is still recorded — a whole-word check refuses `Small models` or `Allegro`."""
        for model in ("Opus 5.5", "Allegro", "Small models", "Overall models"):
            with self.subTest(model=model):
                self.given_app_reading(app_reading(full_windows()[:2] + [app_window(model_label(model), 15)]))

                done = self.record()

                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(list(self.latest_record()["model_windows"]), [model])

    def test_record__refuses_quoting_the_label__when_a_label_is_one_spelling_from_the_5_hour_window(self):
        """R8.4 — a 5-hour look-alike is refused, quoted — it is normalised into the 5-hour gate."""
        for label in ("5-Hour limit", "5-hour limit ", "5-hour limit (Sample)"):
            with self.subTest(label=label):
                done, before = self.refuse_case(self.reading_text(full_windows() + [app_window(label, 5)]))

                self.assertRefused(done, before, label)


class RecordFlags(RecordScratch):
    """R4 · stdin, and --record with the report's own flags: record first, then report under them."""

    def test_record__reads_the_reading_from_stdin__given_a_dash(self):
        """R4.1 — `--record -` reads stdin — a Lead must write a file it could have piped."""
        done = self.run_tool(READER, "--record", "-",
                             stdin=json.dumps(app_reading(full_windows(five_hour=12.5)), ensure_ascii=False))

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        record = self.latest_record()
        self.assertEqual(record["source"], "desktop-app")
        self.assertEqual(record["five_hour"]["used_percentage"], 12.5)

    def test_record__refuses_and_writes_nothing__when_stdin_is_not_json(self):
        """R4.2 — garbage on stdin is refused like a bad file — a traceback, or a reading recorded from nothing."""
        before = self.given_prior_readings()

        done = self.run_tool(READER, "--record", "-", stdin="{not json")

        self.assertRefused(done, before)

    def test_record__exits_over__when_the_recorded_reading_is_over_the_check(self):
        """R4.3 — --check judges the reading just recorded — a launch is cleared on the reading it replaced."""
        self.given_tap_latest(five_hour=(10, FAR_RESET), seven_day=(20, FAR_RESET))
        self.given_app_reading(app_reading(full_windows(five_hour=95, seven_day=34)))

        done = self.record("--check", "90")

        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(self.latest_record()["five_hour"]["used_percentage"], 95)

    def test_record__prints_one_json_report_of_the_new_reading__with_json(self):
        """R4.4 — --record --json prints only the JSON report, of the new reading — usage-guard's json.loads breaks, or reads the old reading."""
        self.given_tap_latest(five_hour=(10, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        self.given_app_reading(app_reading(full_windows(five_hour=12.5)))

        done = self.record("--json")

        report = json.loads(done.stdout)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report["windows"]["five_hour"]["used_percentage"], 12.5)

    def test_record__reports_under_the_max_age_given(self):
        """R4.5 — --max-age still sets the report's stale age after a record — the flag is dropped in record mode."""
        self.given_app_reading(app_reading(full_windows()))

        done = self.record("--json", "--max-age", "30")

        self.assertEqual(json.loads(done.stdout)["max_age_seconds"], 1800)

    def test_record__prints_nothing_on_stdout_and_writes_nothing__when_refused_under_check_and_json(self):
        """R4.6 — a refusal under --check --json is exit 2 with an empty stdout — a caller parses a report of the old reading as the new one."""
        before = self.given_prior_readings()
        self.given_app_text(json.dumps(app_reading([], status="unavailable")))

        done = self.record("--check", "90", "--json")

        self.assertRefused(done, before, "unavailable")
        self.assertEqual(done.stdout, "")


class TapSource(RecordScratch):
    """R5 · the tap stamps its readings `status-line`, never carries app facts, never touches plan.json."""

    def test_tap__writes_source_status_line__when_it_records_both_windows(self):
        """R5.1 — a tap reading says where it came from — a status-line reading passes for an app reading."""
        self.run_tool(TAP, stdin=status_input(five_hour=(23.5, FAR_RESET), seven_day=(41.2, FAR_RESET)))

        self.assertEqual(self.latest_record()["source"], "status-line")

    def test_tap__writes_source_status_line__when_it_records_one_window(self):
        """R5.2 — the one-window write path stamps the source too — a partial tap reading has no source."""
        self.run_tool(TAP, stdin=status_input(seven_day=(41.2, FAR_RESET)))

        self.assertEqual(self.latest_record()["source"], "status-line")

    def test_tap__writes_source_status_line__when_a_new_api_response_refreshes_the_reading(self):
        """R5.3 — the refresh path stamps the source — a refreshed reading keeps an older reading's source."""
        self.run_tool(TAP, stdin=status_input(api_ms=2300, five_hour=(50, FAR_RESET)))
        self.given_app_latest(five_hour=(40, FAR_RESET), age_seconds=20 * 60)

        self.run_tool(TAP, stdin=status_input(api_ms=2900, five_hour=(51, FAR_RESET)))

        record = self.latest_record()
        self.assertEqual(record["five_hour"]["used_percentage"], 51)
        self.assertEqual(record["source"], "status-line")

    def test_tap__drops_plan_extra_usage_and_model_windows__when_it_replaces_an_app_reading(self):
        """R5.4 — the tap carries no app fact forward — the app's model windows and plan pass off as fresh."""
        self.given_app_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET),
                              model_windows={"Fable": {"used_percentage": 15, "resets_at": FAR_RESET}})

        self.run_tool(TAP, stdin=status_input(five_hour=(23.5, FAR_RESET), seven_day=(41.2, FAR_RESET)))

        record = self.latest_record()
        self.assertEqual(record["source"], "status-line")
        for key in ("plan", "extra_usage", "model_windows"):
            self.assertNotIn(key, record)

    def test_tap__leaves_an_app_reading_byte_identical__when_the_input_has_no_rate_limits(self):
        """R5.5 — no rate_limits writes nothing, over an app reading too — a new CLI session erases the Lead's app reading."""
        self.given_app_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET),
                              model_windows={"Fable": {"used_percentage": 15, "resets_at": FAR_RESET}})
        before = self.latest.read_bytes()

        self.run_tool(TAP, stdin=status_input(session_id="s2"))

        self.assertEqual(self.latest.read_bytes(), before)

    def test_tap__leaves_plan_json_byte_identical__when_it_records_a_reading(self):
        """R5.6 — the tap never touches plan.json — the app's absent windows are lost on every API response."""
        self.given_prior_readings()
        plan_before = self.plan_json.read_bytes()

        self.run_tool(TAP, stdin=status_input(api_ms=4100, five_hour=(23.5, FAR_RESET)))

        self.assertEqual(self.latest_record()["five_hour"]["used_percentage"], 23.5)
        self.assertEqual(self.plan_json.read_bytes(), plan_before)

    def test_tap__creates_no_plan_json__when_it_records_a_reading(self):
        """R5.7 — only --record writes plan.json — the tap claims an absence it cannot see."""
        self.run_tool(TAP, stdin=status_input(seven_day=(41.2, FAR_RESET)))

        self.assertTrue(self.latest.exists())
        self.assertFalse(self.plan_json.exists())


class ReaderAppReading(RecordScratch):
    """R6 · claude-usage without --record reads an app-written latest.json as it reads a tap-written one,
    and shows its source and model windows without gating on them."""

    FABLE = {"Fable": {"used_percentage": 15, "resets_at": FAR_RESET}}

    def test_reader__gives_an_app_reading_the_state_a_tap_reading_gets__for_the_same_gate_windows_and_age(self):
        """R6.1 — the state depends on the gate windows and age, not the source — an app reading gates differently from the same tap reading."""
        cases = [
            ("fresh, under", (40, FAR_RESET), (50, FAR_RESET), 0, 0, "ok"),
            ("fresh, 5h over", (95, FAR_RESET), (50, FAR_RESET), 0, 1, "over"),
            ("16 min old", (40, FAR_RESET), (50, FAR_RESET), SIXTEEN_MINUTES, 3, "stale"),
        ]
        for label, five_hour, seven_day, age, exit_code, state in cases:
            with self.subTest(label):
                self.given_tap_latest(five_hour=five_hour, seven_day=seven_day, age_seconds=age)
                from_tap = self.run_tool(READER, "--json", "--check", "90")
                self.given_app_latest(five_hour=five_hour, seven_day=seven_day, model_windows=self.FABLE,
                                      age_seconds=age)

                from_app = self.run_tool(READER, "--json", "--check", "90")

                self.assertEqual((from_app.returncode, json.loads(from_app.stdout)["state"]), (exit_code, state))
                self.assertEqual((from_tap.returncode, json.loads(from_tap.stdout)["state"]), (exit_code, state))

    def test_reader__json_carries_source_and_model_windows__for_an_app_reading(self):
        """R6.2 — --json shows the source and each model window — a script cannot tell an app reading or see the model windows."""
        self.given_app_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET), model_windows=self.FABLE)

        report = json.loads(self.run_tool(READER, "--json").stdout)

        self.assertEqual(report["source"], "desktop-app")
        self.assertEqual(report["model_windows"]["Fable"]["used_percentage"], 15)
        self.assertEqual(report["model_windows"]["Fable"]["resets_at"], FAR_RESET)

    def test_reader__json_carries_source_status_line__for_a_tap_reading(self):
        """R6.3 — a tap reading's source shows as `status-line` — every reading reports the app as its source."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

        report = json.loads(self.run_tool(READER, "--json").stdout)

        self.assertEqual(report["source"], "status-line")

    def test_reader__prints_one_line_per_model_window_in_the_recorded_order(self):
        """R6.4 — each model window is one line, label, % and reset, in the app's order — the Lead cannot quote a model's weekly window."""
        self.given_app_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET), model_windows={
            "Quill": {"used_percentage": 61, "resets_at": FAR_RESET - 3600},
            "Fable": {"used_percentage": 15, "resets_at": FAR_RESET},
        })

        lines = self.run_tool(READER).stdout.splitlines()

        quill = [i for i, line in enumerate(lines) if f"Weekly {DOT} Quill 61%" in line]
        fable = [i for i, line in enumerate(lines) if f"Weekly {DOT} Fable 15%" in line]
        self.assertEqual(len(quill), 1, lines)
        self.assertEqual(len(fable), 1, lines)
        self.assertLess(quill[0], fable[0])
        self.assertIn("resets 2099-12-31 23:00", lines[quill[0]])
        self.assertIn(f"resets {FAR_RESET_TEXT}", lines[fable[0]])

    def test_reader__text_names_the_source__for_an_app_reading(self):
        """R6.5 — the text says where the reading came from — the Lead cannot tell an app reading from a tap one."""
        self.given_app_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET), model_windows=self.FABLE)

        self.assertIn("desktop-app", self.run_tool(READER).stdout)

    def test_reader__clears_the_check__when_only_a_model_window_is_over_it(self):
        """R6.6 — a model window at 99% never makes the reading over — a per-model gate the Owner never set blocks launches."""
        self.given_app_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET),
                              model_windows={"Fable": {"used_percentage": 99, "resets_at": FAR_RESET}})

        done = self.run_tool(READER, "--json", "--check", "90")

        report = json.loads(done.stdout)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report["over"], [])

    def test_reader__is_stale__when_every_gate_window_has_reset_and_only_a_model_window_is_current(self):
        """R6.7 — a current model window is not a current gate window — a reading with no gate data clears a launch."""
        reset_a_minute_ago = int(time.time()) - 60
        self.given_app_latest(five_hour=(40, reset_a_minute_ago), seven_day=(30, reset_a_minute_ago),
                              model_windows=self.FABLE)

        self.assertEqual(self.run_tool(READER, "--check", "90").returncode, 3)

    def test_guard__writes_no_stop__when_only_a_model_window_is_over_the_threshold(self):
        """R6.8 — the guard never stops on a model window — sessions stop on a window the Owner never put a ceiling on."""
        self.given_app_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET),
                              model_windows={"Fable": {"used_percentage": 99, "resets_at": FAR_RESET}})
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertFalse((live / "STOP").exists())
        self.assertEqual(done.returncode, 0)


class RecordHeldOut(RecordScratch):
    """One held-out example per rule R1–R6."""

    def test_record__records_both_gate_windows__when_the_5_hour_window_is_listed_after_the_model_windows(self):
        """R1.H — a gate window is found wherever the app lists it — a reordered card drops the 5-hour window."""
        self.given_app_reading(app_reading([
            app_window(model_label("Quill"), 61), app_window(WEEKLY_LABEL, 34), app_window(FIVE_HOUR_LABEL, 12.5),
        ]))

        done = self.record()

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.latest_record()["five_hour"]["used_percentage"], 12.5)
        self.assertEqual(self.plan_record()["absent"], [])

    def test_record__lists_five_hour_absent__when_a_later_reading_drops_the_5_hour_window(self):
        """R2.H — each reading rewrites what is absent — a window the plan lost stays listed present."""
        self.given_app_reading(app_reading(full_windows()))
        self.record()
        self.given_app_reading(app_reading([app_window(WEEKLY_LABEL, 35)]))

        self.record()

        self.assertEqual(self.plan_record()["absent"], ["five_hour"])
        self.assertNotIn("five_hour", self.latest_record())

    def test_record__refuses_naming_percentUsed__when_a_model_window_is_below_0(self):
        """R3.H — a negative model-window percent is refused — an impossible reading is recorded."""
        before = self.given_prior_readings()
        self.given_app_reading(app_reading(full_windows(fable=-0.5)))

        self.assertRefused(self.record(), before, "percentUsed")

    def test_record__prints_nothing_and_exits_2__when_stdin_holds_an_unavailable_reading_under_json(self):
        """R4.H — a refusal from stdin prints no report — the guard parses the old reading as the new one."""
        before = self.given_prior_readings()

        done = self.run_tool(READER, "--record", "-", "--json",
                             stdin=json.dumps(app_reading([], status="unavailable")))

        self.assertRefused(done, before, "unavailable")
        self.assertEqual(done.stdout, "")

    def test_tap__leaves_plan_json_byte_identical__when_it_records_only_the_5_hour_window(self):
        """R5.H — the tap's one-window path leaves plan.json alone too — the app's absent list is overwritten."""
        self.given_prior_readings()
        plan_before = self.plan_json.read_bytes()

        self.run_tool(TAP, stdin=status_input(api_ms=5200, five_hour=(30, FAR_RESET)))

        self.assertEqual(self.latest_record()["source"], "status-line")
        self.assertEqual(self.plan_json.read_bytes(), plan_before)

    def test_reader__reports_no_source__when_latest_json_names_one_it_does_not_know(self):
        """R6.H — a source outside the two is held to shape, never echoed — a session-written string reaches the Owner's terminal."""
        self.write_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET), source="sample-unknown")

        done = self.run_tool(READER, "--json")

        self.assertIsNone(json.loads(done.stdout)["source"])
        self.assertNotIn("sample-unknown", self.run_tool(READER).stdout)


class RecordOutOfRange(RecordScratch):
    """R3.22–R3.24, R6.9 · values Python can parse but not hold or show: refused or skipped, never a
    traceback."""

    def test_record__refuses_naming_percentUsed__when_it_is_an_integer_too_large_for_a_float(self):
        """R3.22 — a 401-digit percent is refused — the reader crashes, exiting 1, which `--check` reads as over."""
        before = self.given_prior_readings()
        windows = full_windows()
        windows[0]["percentUsed"] = 10 ** 400
        self.given_app_reading(app_reading(windows))

        self.assertRefused(self.record(), before, "percentUsed")

    def test_record__refuses_naming_resetsAt__when_the_instant_is_past_the_last_local_time(self):
        """R3.23 — an instant past year 9999 UTC is refused — latest.json is written and every later read crashes."""
        before = self.given_prior_readings()
        windows = full_windows()
        windows[0]["resetsAt"] = "9999-12-31T23:59:59-14:00"
        self.given_app_reading(app_reading(windows))

        self.assertRefused(self.record(), before, "resetsAt")

    def test_record__refuses_naming_resetsAt__when_the_instant_is_in_utc_year_1_or_9999(self):
        """R3.25 — an instant one zone can print and another cannot is refused — recorded under UTC, it crashes a reader in another zone."""
        for resets_at in ("9999-12-30T20:00:00Z", "0001-01-02T00:00:00Z", "0001-01-01T00:00:00+05:00"):
            with self.subTest(resets_at=resets_at):
                before = self.given_prior_readings()
                windows = full_windows()
                windows[0]["resetsAt"] = resets_at
                self.given_app_reading(app_reading(windows))

                self.assertRefused(self.record(), before, "resetsAt")

    def test_reader__prints_the_report_in_any_zone__for_the_outermost_instants_record_accepts(self):
        """R3.26 — what --record accepts, a reader in any zone can print — the reader exits 1, read as over."""
        self.given_app_reading(app_reading([
            app_window(FIVE_HOUR_LABEL, 12.5, "9998-12-31T23:59:59Z"),
            app_window(WEEKLY_LABEL, 34, "0002-01-01T00:00:00Z"),
        ]))
        self.assertEqual(self.record().returncode, 0)
        for zone in ("Pacific/Kiritimati", "Etc/GMT+12", "America/Los_Angeles"):
            with self.subTest(zone=zone):
                done = subprocess.run([sys.executable, str(READER), "--check", "90"], capture_output=True,
                                      encoding="utf-8", env={**self.env(), "TZ": zone}, timeout=20)

                self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_record__refuses_naming_json__when_the_input_nests_deeper_than_the_parser_can(self):
        """R3.24 — JSON nested past the parser's limit is refused as not JSON — the recursion error escapes as exit 1."""
        before = self.given_prior_readings()
        self.given_app_text("[" * 200000 + "]" * 200000)

        done = self.record()

        self.assertRefused(done, before)
        self.assertIn("json", done.stderr.lower())

    def test_reader__skips_a_model_window__when_its_percent_is_an_integer_too_large_for_a_float(self):
        """R6.9 — a hand-shaped model window the reader cannot hold is not shown — every claude-usage and guard run crashes."""
        self.given_app_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET),
                              model_windows={"Fable": {"used_percentage": 10 ** 400, "resets_at": FAR_RESET}})

        done = self.run_tool(READER, "--json", "--check", "90")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["model_windows"], {})


# ------------------------------------------------------------------------------------------------
# Rows A, C, M, H, R4.7, U7, G9: what the reader and the guard make of a reading. A gate window
# missing from the reading is absent when plan.json lists it, else unknown; an unknown window clears with
# a warning naming it, never silently, and `over` is decided on the known windows. `--check KEY=PCT` sets
# one gate window's threshold. `--stale-margin PCT` lets a stale reading clear a `--check` only with
# every gate window present or absent, nothing from before a reset, every present window PCT points
# under its own threshold, and guard.json, the guard's heartbeat, saying it is alive. Times a boundary
# depends on are relative to now, not FAR_RESET.

FIVE_HOUR_WARNING = ("warning: five_hour not in the reading and not absent on the plan — "
                     "not evidence of being under its threshold")
SEVEN_DAY_WARNING = ("warning: seven_day not in the reading and not absent on the plan — "
                     "not evidence of being under its threshold")
FABLE_ONLY = {"Fable": {"used_percentage": 15, "resets_at": FAR_RESET}}
TWENTY_MINUTES = 20 * 60
THREE_HOURS = 3 * 3600
FOUR_DAYS = 4 * 86400
# The launch path's flags: the profile's gates, 5-hour 70 and weekly 85, with a 20-point margin.
MARGIN_FLAGS = ("--check", "five_hour=70", "--check", "seven_day=85", "--stale-margin", "20")
FIXTURE_PID = 4242


def from_now(seconds):
    return int(time.time()) + seconds


class UsageStateScratch(RecordScratch):
    """A usage dir that can also hold plan.json and guard.json, and the guard run under --watch."""

    def setUp(self):
        super().setUp()
        self.guard_json = self.usage_dir / "guard.json"
        self.watchers = []

    def tearDown(self):
        for watcher in self.watchers:
            self.end_watch(watcher)
        super().tearDown()

    # ------------------------------------------------------------ given

    def plan_doc(self, *absent):
        """plan.json as --record writes it, listing `absent`."""
        return {"recorded_at": int(time.time()) - 600, "source": "desktop-app", "plan": PLAN_NAME,
                "extra_usage": True, "absent": list(absent)}

    def given_plan_absent(self, *absent):
        self.given_plan_text(json.dumps(self.plan_doc(*absent)))

    def given_plan_text(self, text):
        self.plan_json.write_text(text)

    def given_heartbeat(self, age_seconds, watch_seconds=60, **fields):
        """guard.json as `usage-guard --watch` writes it, `age_seconds` old; `fields` replace any key."""
        beat = {"beat_at": int(time.time()) - age_seconds, "pid": FIXTURE_PID, "threshold": 90.0,
                "watch_seconds": watch_seconds, "state": "ok", **fields}
        self.given_heartbeat_text(json.dumps(beat))
        return beat

    def given_heartbeat_text(self, text):
        self.guard_json.write_text(text)

    def given_m1(self, five_hour=None, seven_day=None):
        """M1's reading: 20 min old; 5h 40 resetting in 3 h and 7d 50 resetting in 4 d unless replaced."""
        self.given_app_latest(
            five_hour=five_hour or (40, from_now(THREE_HOURS)),
            seven_day=seven_day or (50, from_now(FOUR_DAYS)),
            age_seconds=TWENTY_MINUTES,
        )

    # ------------------------------------------------------------ when

    def report(self, *args):
        done = self.run_tool(READER, "--json", *args)
        return done, json.loads(done.stdout)

    def start_watch(self, seconds):
        watcher = subprocess.Popen(
            [sys.executable, str(GUARD), "--watch", seconds], env={**self.env(), "PYTHONUNBUFFERED": "1"},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
        )
        self.watchers.append(watcher)
        return watcher

    def end_watch(self, watcher):
        """Kill the watcher if it still runs; what it printed on stdout, the first time it is asked."""
        if watcher.poll() is None:
            watcher.kill()
        if watcher.stdout.closed:
            return ""
        return watcher.communicate(timeout=10)[0]

    # ------------------------------------------------------------ then

    def warnings(self, done):
        return [line for line in done.stdout.splitlines() if line.startswith("warning:")]

    def heartbeat(self):
        return json.loads(self.guard_json.read_text())

    def wait_for(self, path, seconds):
        deadline = time.time() + seconds
        while time.time() < deadline and not path.exists():
            time.sleep(0.1)
        return path.exists()


class ReaderAbsentUnknown(UsageStateScratch):
    """A1–A4, A6 · a gate window missing from the reading is absent when plan.json lists it, else unknown;
    an unknown window clears with a warning naming it, and over and stale are decided on the known windows."""

    def test_reader__shows_five_hour_absent_on_the_plan_without_a_warning__when_plan_json_lists_it_absent(self):
        """A1.1 — a window the plan does not have is shown as absent, not warned about — the Lead reads the plan's shape as a fault."""
        self.given_app_latest(seven_day=(40, FAR_RESET))
        self.given_plan_absent("five_hour")

        done = self.run_tool(READER)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"five_hour\s+absent on the plan")
        self.assertEqual(self.warnings(done), [])

    def test_reader__clears_the_check_with_nothing_unknown__when_the_only_missing_window_is_absent_on_the_plan(self):
        """A1.2 — an absent window neither blocks nor counts as unknown — a plan without a 5-hour window can never launch."""
        self.given_app_latest(seven_day=(40, FAR_RESET))
        self.given_plan_absent("five_hour")

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report["over"], [])
        self.assertEqual(report.get("unknown"), [])

    def test_reader__counts_a_window_present_in_the_reading__when_an_older_plan_json_lists_it_absent(self):
        """A1.3 — a window in the reading is counted whatever plan.json says — a tap reading at 95% clears because an old app card lacked the window."""
        self.given_tap_latest(five_hour=(95, FAR_RESET), seven_day=(40, FAR_RESET))
        self.given_plan_absent("five_hour")

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(report["state"], "over")
        self.assertEqual(report["over"], ["five_hour"])
        self.assertEqual(report.get("unknown"), [])

    def test_reader__prints_one_warning_naming_five_hour_after_the_window_lines__when_there_is_no_plan_json(self):
        """A2.1 — an unknown window is named in a warning, never silent — a dropped window reads as under its threshold."""
        self.given_app_latest(seven_day=(40, FAR_RESET))

        done = self.run_tool(READER)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.warnings(done), [FIVE_HOUR_WARNING])
        lines = done.stdout.splitlines()
        seven_day_line = next(i for i, line in enumerate(lines) if line.startswith("seven_day"))
        self.assertGreater(lines.index(FIVE_HOUR_WARNING), seven_day_line)

    def test_reader__clears_the_check_and_lists_five_hour_unknown__when_there_is_no_plan_json(self):
        """A2.2 — an unknown window warns but clears, and the JSON lists it — scripts cannot see the window is unknown, or a launch is blocked the Owner chose to clear."""
        self.given_app_latest(seven_day=(40, FAR_RESET))

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report.get("unknown"), ["five_hour"])

    def test_reader__lists_five_hour_unknown__when_plan_json_is_not_json_not_an_object_or_absent_is_not_a_list_of_strings(self):
        """A2.3 — a plan.json not held to shape lists nothing absent — a malformed file silences the warning, or crashes the reader."""
        cases = [
            ("not JSON", '{"absent": ["five_hour"'),
            ("not an object", json.dumps(["five_hour"])),
            ("absent a string", json.dumps({**self.plan_doc(), "absent": "five_hour"})),
            ("absent holds a number", json.dumps(self.plan_doc("five_hour", 5))),
            ("no absent key", json.dumps(without(self.plan_doc("five_hour"), "absent"))),
        ]
        for label, text in cases:
            with self.subTest(label):
                self.given_app_latest(seven_day=(40, FAR_RESET))
                self.given_plan_text(text)

                done, report = self.report("--check", "90")

                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(report["state"], "ok")
                self.assertEqual(report.get("unknown"), ["five_hour"])

    def test_reader__clears_the_check_with_the_warning_in_the_text__when_five_hour_is_unknown(self):
        """A2.4 — the check's text carries the warning — the Lead's launch check clears without saying a window is unknown."""
        self.given_app_latest(seven_day=(40, FAR_RESET))

        done = self.run_tool(READER, "--check", "90")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(FIVE_HOUR_WARNING, done.stdout.splitlines())

    def test_reader__reports_nothing_unknown__when_there_is_no_reading(self):
        """A2.5 — a missing report carries `unknown: []` — scripts reading `unknown` fail on the missing path."""
        done, report = self.report()

        self.assertEqual(done.returncode, 4, done.stderr)
        self.assertEqual(report["state"], "missing")
        self.assertEqual(report.get("unknown"), [])

    def test_reader__is_over_on_the_known_window_and_lists_seven_day_unknown__when_five_hour_is_over(self):
        """A3.1 — the known window still decides over — a half-known reading clears at 95%."""
        self.given_tap_latest(five_hour=(95, FAR_RESET))
        self.given_plan_absent()

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(report["state"], "over")
        self.assertEqual(report["over"], ["five_hour"])
        self.assertEqual(report.get("unknown"), ["seven_day"])

    def test_reader__warns_about_seven_day__when_five_hour_is_over_and_seven_day_is_unknown(self):
        """A3.2 — an over report still names the unknown window — the Lead waits for the 5-hour reset not knowing the weekly window is blind."""
        self.given_tap_latest(five_hour=(95, FAR_RESET))
        self.given_plan_absent()

        done = self.run_tool(READER, "--check", "90")

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(SEVEN_DAY_WARNING, done.stdout.splitlines())

    def test_reader__is_stale_and_still_warns_about_five_hour__when_a_16_minute_old_reading_lacks_it(self):
        """A4.1 — a stale reading still names its unknown window — the warning hides behind the stale line."""
        self.given_tap_latest(seven_day=(40, FAR_RESET), age_seconds=SIXTEEN_MINUTES)

        done = self.run_tool(READER, "--check", "90")

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("stale", done.stdout)
        self.assertIn(FIVE_HOUR_WARNING, done.stdout.splitlines())

    def test_reader__is_stale_with_one_warning_per_window__when_neither_gate_window_is_in_the_reading(self):
        """A4.2 — each unknown window gets its own warning, and none current is stale — one window's warning is dropped, or a blind reading clears."""
        self.given_app_latest(model_windows=FABLE_ONLY)

        done = self.run_tool(READER)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertCountEqual(self.warnings(done), [FIVE_HOUR_WARNING, SEVEN_DAY_WARNING])

    def test_reader__is_stale__when_five_hour_is_absent_and_seven_day_has_reset(self):
        """A6.1 — absence does not stand in for a current window — a reading with nothing current clears as under."""
        self.given_app_latest(seven_day=(40, int(time.time()) - 60))
        self.given_plan_absent("five_hour")

        self.assertEqual(self.run_tool(READER, "--check", "90").returncode, 3)

    def test_reader__is_stale_with_nothing_unknown__when_both_gate_windows_are_absent_on_the_plan(self):
        """A6.2 — a reading with no gate window at all is stale — a launch clears on no data."""
        self.given_app_latest(model_windows=FABLE_ONLY)
        self.given_plan_absent("five_hour", "seven_day")

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(report["state"], "stale")
        self.assertEqual(report.get("unknown"), [])


class GuardUnknownWindow(UsageStateScratch):
    """A5 · the guard prints the reader's warning on every tick with an unknown window and acts on the known ones."""

    def test_guard__warns_about_seven_day_then_reports_under_and_writes_no_stop__when_seven_day_is_unknown(self):
        """A5.1 — the guard warns before its under line — the guard's log reads "under" on a half-blind reading."""
        self.given_tap_latest(five_hour=(50, FAR_RESET))
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse((live / "STOP").exists())
        lines = done.stdout.splitlines()
        self.assertIn(SEVEN_DAY_WARNING, lines)
        under_line = next(i for i, line in enumerate(lines) if line.startswith("under "))
        self.assertLess(lines.index(SEVEN_DAY_WARNING), under_line)

    def test_guard__writes_stop_and_still_warns_about_seven_day__when_five_hour_is_over(self):
        """A5.2 — the guard still stops at the ceiling on a half-known reading — sessions run past the cap."""
        self.given_tap_latest(five_hour=(95, FAR_RESET))
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertTrue((live / "STOP").exists())
        self.assertIn(SEVEN_DAY_WARNING, done.stdout.splitlines())

    def test_guard__writes_nothing_and_still_warns_about_seven_day__when_the_reading_is_stale(self):
        """A5.3 — a stale tick still prints the warning — the warning is lost on the tick's early return."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertFalse((live / "STOP").exists())
        self.assertIn(SEVEN_DAY_WARNING, done.stdout.splitlines())

    def test_guard__warns_on_every_tick__when_watching_a_reading_with_seven_day_unknown(self):
        """A5.4 — --watch repeats the warning each tick — the warning shows once and the watch log looks clean after."""
        self.given_tap_latest(five_hour=(50, FAR_RESET))
        watcher = self.start_watch("1")

        time.sleep(2.5)
        printed = self.end_watch(watcher)

        self.assertGreaterEqual(printed.splitlines().count(SEVEN_DAY_WARNING), 2, printed)


class ReaderPerWindowCheck(UsageStateScratch):
    """C1–C3 · `--check KEY=PCT` sets one gate window's threshold; a bare `--check PCT` is the default for the rest."""

    def test_reader__is_over_on_exactly_the_windows_at_or_above_their_own_threshold__with_a_threshold_per_window(self):
        """C1.1–C1.4 — each window is held to its own threshold — the profile's 70 and 85 gates collapse to one number."""
        cases = [
            ("C1.1 5h over 70", 72, 50, 1, ["five_hour"]),
            ("C1.2 7d over 85", 60, 86, 1, ["seven_day"]),
            ("C1.3 both under", 60, 80, 0, []),
            ("C1.4 both at their threshold", 70, 85, 1, ["five_hour", "seven_day"]),
        ]
        for label, five_hour, seven_day, exit_code, over in cases:
            with self.subTest(label):
                self.given_tap_latest(five_hour=(five_hour, FAR_RESET), seven_day=(seven_day, FAR_RESET))

                done, report = self.report("--check", "five_hour=70", "--check", "seven_day=85")

                self.assertEqual(done.returncode, exit_code, done.stderr)
                self.assertCountEqual(report["over"], over)

    def test_reader__applies_the_bare_number_to_five_hour_and_the_named_one_to_seven_day__with_both_forms(self):
        """C2.1–C2.2 — the bare number is the default for the window not named — one form overrides the other wholesale."""
        cases = [
            ("C2.1 5h at the bare 90", 90, 84, ["five_hour"]),
            ("C2.2 7d at its own 85", 89, 85, ["seven_day"]),
        ]
        for label, five_hour, seven_day, over in cases:
            with self.subTest(label):
                self.given_tap_latest(five_hour=(five_hour, FAR_RESET), seven_day=(seven_day, FAR_RESET))

                done, report = self.report("--check", "90", "--check", "seven_day=85")

                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertEqual(report["over"], over)

    def test_reader__json_keeps_threshold_as_the_bare_number_and_adds_thresholds_per_window(self):
        """C2.3 — `threshold` stays a number and `thresholds` holds each window's — the guard's STOP line formats a non-number."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

        _, report = self.report("--check", "90", "--check", "seven_day=85")

        self.assertEqual(report["threshold"], 90)
        self.assertEqual(report.get("thresholds"), {"five_hour": 90, "seven_day": 85})

    def test_reader__json_threshold_is_null_and_thresholds_has_seven_day__with_only_a_keyed_check(self):
        """C2.4 — with no bare number `threshold` is null — a script reads a threshold nobody gave."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

        _, report = self.report("--check", "seven_day=85")

        self.assertIsNone(report["threshold"])
        self.assertEqual(report.get("thresholds", {}).get("seven_day"), 85)

    def test_reader__does_not_check_five_hour__when_only_seven_day_has_a_threshold(self):
        """C2.5 — a window with no threshold is not checked — a keyed check invents a default for the other window."""
        self.given_tap_latest(five_hour=(99, FAR_RESET), seven_day=(50, FAR_RESET))

        done, report = self.report("--check", "seven_day=85")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report["over"], [])

    def test_guard__writes_the_same_stop_line_as_before__under_its_bare_check(self):
        """C2.6 — the STOP line names the window, its percent, its reset and the threshold — the Lead quotes a line in a new form, or the guard crashes formatting it."""
        self.given_tap_latest(five_hour=(91, FAR_RESET))
        live = self.session("a-live", "implement")

        self.run_tool(GUARD, "--once")

        lines = (live / "STOP").read_text().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertRegex(lines[0], r"^usage-guard: five_hour at 91% \(resets 2100-01-01 00:00 UTC\) >= 90% threshold, "
                                   r"at \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$")

    def test_reader__exits_2_printing_nothing__when_a_keyed_check_names_no_gate_window_or_no_number(self):
        """C3.1 — a bad keyed check is a usage error with nothing on stdout — a typo gates on no threshold, or the guard parses an error as a report."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))
        for check in ("model=50", "five_hour=abc", "=5", "seven_day="):
            with self.subTest(check):
                done = self.run_tool(READER, "--check", check)

                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertEqual(done.stdout, "")


class ReaderStaleMargin(UsageStateScratch):
    """M1–M7 · `--stale-margin PCT` clears a stale reading only when every condition holds: nothing unknown, none reset, each window under its threshold by PCT, guard alive."""

    def test_reader__clears_a_20_minute_old_reading_by_margin__when_every_condition_holds(self):
        """M1.1 — a stale reading far under its thresholds with a live guard clears — the Desktop Lead is blocked on every launch."""
        self.given_m1()
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report["state"], "ok")
        self.assertEqual(report.get("cleared_by"), "margin")

    def test_reader__says_stale_cleared_by_margin__when_the_margin_clears_the_reading(self):
        """M1.2 — the text says the clear came from the margin — the Lead reports a stale reading as fresh."""
        self.given_m1()
        self.given_heartbeat(age_seconds=2)

        done = self.run_tool(READER, *MARGIN_FLAGS)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("stale, cleared by margin", done.stdout)

    def test_reader__stays_stale__when_seven_day_is_one_point_above_its_threshold_less_the_margin(self):
        """M2.1 — 66 > 85 − 20 stays stale — a launch clears inside the margin."""
        self.given_m1(seven_day=(66, from_now(FOUR_DAYS)))
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(report["state"], "stale")

    def test_reader__clears_by_margin__when_seven_day_is_exactly_its_threshold_less_the_margin(self):
        """M2.2 — at 85 − 20 = 65 the reading clears — the boundary is read as `<` and blocks a launch it should clear."""
        self.given_m1(seven_day=(65, from_now(FOUR_DAYS)))
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report.get("cleared_by"), "margin")

    def test_reader__stays_stale__when_five_hour_is_one_point_above_its_own_threshold_less_the_margin(self):
        """M2.3 — 51 > 70 − 20 stays stale — the 5-hour window is measured against the weekly threshold."""
        self.given_m1(five_hour=(51, from_now(THREE_HOURS)))
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(report["state"], "stale")

    def test_reader__stays_stale__when_five_hour_reset_after_the_reading(self):
        """M3.1 — a window that has reset since the reading never clears it — a pre-reset 40% clears a window now full."""
        self.given_m1(five_hour=(40, int(time.time()) - 60))
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(report["state"], "stale")

    def test_reader__stays_stale__when_five_hour_has_no_reset_time(self):
        """M3.2 — a window with no reset time cannot show it is current — an unchecked value clears a launch."""
        self.given_m1(five_hour=(40, None))
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(report["state"], "stale")

    def test_reader__stays_stale_and_says_the_guard_never_ran__when_there_is_no_heartbeat(self):
        """M4.1 — no guard, no margin — a launch clears with nothing to stop it at the ceiling."""
        self.given_m1()

        done = self.run_tool(READER, *MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("guard: never ran", done.stdout.splitlines())

    def test_reader__stays_stale_and_says_the_guard_is_not_alive__when_the_heartbeat_is_older_than_three_intervals(self):
        """M4.2 — a dead guard's old heartbeat does not clear — a launch clears on a guard that stopped."""
        self.given_m1()
        self.given_heartbeat(age_seconds=181, watch_seconds=60)

        done = self.run_tool(READER, *MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("guard not alive", done.stdout)

    def test_reader__stays_stale_and_warns__when_five_hour_is_unknown(self):
        """M5.1 — the margin never clears a reading with an unknown window — a stale half-blind reading launches."""
        self.given_app_latest(seven_day=(50, from_now(FOUR_DAYS)), age_seconds=TWENTY_MINUTES)
        self.given_heartbeat(age_seconds=2)

        done = self.run_tool(READER, *MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn(FIVE_HOUR_WARNING, done.stdout.splitlines())

    def test_reader__clears_by_margin__when_five_hour_is_absent_on_the_plan(self):
        """M5.2 — an absent window does not block the margin — a plan without a 5-hour window can never clear a stale reading."""
        self.given_app_latest(seven_day=(50, from_now(FOUR_DAYS)), age_seconds=TWENTY_MINUTES)
        self.given_plan_absent("five_hour")
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report.get("cleared_by"), "margin")

    def test_reader__stays_stale__when_both_gate_windows_are_absent_on_the_plan(self):
        """M5.3 — a reading with no gate window shows no margin — every condition holds vacuously and a blind reading clears."""
        self.given_app_latest(model_windows=FABLE_ONLY, age_seconds=TWENTY_MINUTES)
        self.given_plan_absent("five_hour", "seven_day")
        self.given_heartbeat(age_seconds=2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(report["state"], "stale")

    def test_reader__exits_2_printing_nothing__given_a_margin_without_a_check(self):
        """M6.1 — the margin needs thresholds to measure against — it is silently ignored."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

        done = self.run_tool(READER, "--stale-margin", "20")

        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertEqual(done.stdout, "")

    def test_reader__gives_u3_s_exits__when_a_margin_is_added_to_a_fresh_reading(self):
        """M6.2 — the margin changes nothing on fresh data — a fresh over reading clears."""
        cases = [
            ("U3.1 at the threshold", (90.0, FAR_RESET), None, 1),
            ("U3.2 just under", (89.9, FAR_RESET), (10, FAR_RESET), 0),
            ("U3.3 weekly over", (10, FAR_RESET), (95, FAR_RESET), 1),
        ]
        self.given_heartbeat(age_seconds=2)
        for label, five_hour, seven_day, expected in cases:
            with self.subTest(label):
                self.write_latest(five_hour=five_hour, seven_day=seven_day)

                done = self.run_tool(READER, "--check", "90", "--stale-margin", "20")

                self.assertEqual(done.returncode, expected, done.stderr)

    def test_reader__exits_missing__when_a_margin_is_given_and_there_is_no_reading(self):
        """M6.3 — the margin never clears a missing reading — a machine with no reading launches."""
        self.given_heartbeat(age_seconds=2)

        self.assertEqual(self.run_tool(READER, "--check", "90", "--stale-margin", "20").returncode, 4)

    def test_reader__reports_no_clearing__when_a_fresh_reading_is_under_with_a_margin_given(self):
        """M6.4 — a fresh ok is not reported as cleared by margin — the Lead reads a fresh reading as stale."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))
        self.given_heartbeat(age_seconds=2)

        done, report = self.report("--check", "90", "--stale-margin", "20")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report["state"], "ok")
        self.assertIsNone(report.get("cleared_by"))

    def test_guard__writes_nothing_and_warns_stale__when_a_live_heartbeat_is_present(self):
        """M7.1 — the guard never clears by margin — it stops live work on a reading from before a reset."""
        self.given_tap_latest(five_hour=(95, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        self.given_heartbeat(age_seconds=2)
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertFalse((live / "STOP").exists())
        self.assertIn("stale", done.stdout + done.stderr)

    def test_record__records_first_then_exits_over__with_keyed_checks_and_a_margin(self):
        """R4.7 — --record with the launch path's flags records, then judges the new reading — the launch check judges the old reading or refuses the flags."""
        self.given_tap_latest(five_hour=(10, FAR_RESET), seven_day=(20, FAR_RESET))
        self.given_app_reading(app_reading(full_windows(five_hour=95, seven_day=34)))

        done = self.record(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertEqual(self.latest_record()["five_hour"]["used_percentage"], 95)


class GuardHeartbeat(UsageStateScratch):
    """H1–H2 · `usage-guard --watch` writes guard.json on every tick, before it sleeps; `--once` writes none."""

    def test_guard__writes_guard_json_with_beat_pid_threshold_interval_and_state__under_watch(self):
        """H1.1 — the heartbeat carries beat_at, pid, threshold, watch_seconds, state — a sandboxed Lead cannot tell the guard is alive."""
        self.given_tap_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET))
        watcher = self.start_watch("1")

        self.assertTrue(self.wait_for(self.guard_json, 5))
        beat = self.heartbeat()

        self.assertLessEqual(abs(time.time() - beat["beat_at"]), 5)
        self.assertEqual(beat["pid"], watcher.pid)
        self.assertEqual(beat["threshold"], 90)
        self.assertEqual(beat["watch_seconds"], 1)
        self.assertEqual(beat["state"], "ok")

    def test_guard__rewrites_guard_json_on_every_tick__under_watch(self):
        """H1.2 — every tick beats again — a guard that died after its first tick still looks alive."""
        self.given_tap_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET))
        self.start_watch("1")
        self.assertTrue(self.wait_for(self.guard_json, 5))
        first = (self.heartbeat()["beat_at"], self.guard_json.stat().st_mtime_ns)

        time.sleep(2)
        second = (self.heartbeat()["beat_at"], self.guard_json.stat().st_mtime_ns)

        self.assertNotEqual(first, second)

    def test_guard__writes_guard_json_before_its_first_sleep__under_a_long_watch(self):
        """H1.3 — the beat comes before the sleep — a guard at a 30 s interval shows "never ran" for its first 30 s."""
        self.given_tap_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET))
        self.start_watch("30")

        self.assertTrue(self.wait_for(self.guard_json, 5))

    def test_guard__writes_guard_json_with_state_stale__when_watching_a_stale_reading(self):
        """H1.4 — a stale tick beats too — the guard looks dead whenever the reading is stale."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), age_seconds=SIXTEEN_MINUTES)
        self.start_watch("1")

        self.assertTrue(self.wait_for(self.guard_json, 5))
        self.assertEqual(self.heartbeat()["state"], "stale")

    def test_guard__writes_no_guard_json__under_once(self):
        """H2.1 — a one-shot check is not a running guard — a single --once reads as a live guard for three intervals."""
        self.given_tap_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET))

        self.run_tool(GUARD, "--once")

        self.assertFalse(self.guard_json.exists())


class ReaderGuardLine(UsageStateScratch):
    """H3–H4 · claude-usage reports the guard from guard.json, held to shape: alive while the beat is at most three
    watch intervals old."""

    def setUp(self):
        super().setUp()
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

    def test_reader__json_reports_the_guard_alive_with_its_beat_age_threshold_and_interval__for_a_2_second_old_beat(self):
        """H3.1 — `--json` carries the guard object — scripts cannot see the guard."""
        beat = self.given_heartbeat(age_seconds=2, watch_seconds=60)

        _, report = self.report()

        guard = report.get("guard")
        self.assertIsNotNone(guard)
        self.assertEqual(set(guard), {"alive", "beat_at", "age_seconds", "threshold", "watch_seconds"})
        self.assertIs(guard["alive"], True)
        self.assertEqual(guard["beat_at"], beat["beat_at"])
        self.assertGreaterEqual(guard["age_seconds"], 2)
        self.assertLessEqual(guard["age_seconds"], 7)
        self.assertEqual(guard["threshold"], 90)
        self.assertEqual(guard["watch_seconds"], 60)

    def test_reader__json_reports_the_guard_alive_only_within_three_watch_intervals(self):
        """H3.2 — alive ⇔ age ≤ 3 × interval — one slow tick reads as a dead guard, or a dead one as alive."""
        for label, age, alive in (("170 s at 60", 170, True), ("181 s at 60", 181, False)):
            with self.subTest(label):
                self.given_heartbeat(age_seconds=age, watch_seconds=60)

                _, report = self.report()

                self.assertIsNotNone(report.get("guard"))
                self.assertIs(report["guard"]["alive"], alive)

    def test_reader__json_reports_guard_null__when_there_is_no_guard_json(self):
        """H3.3 — no heartbeat is `guard: null` — scripts cannot tell "never ran" from the key missing."""
        _, report = self.report()

        self.assertIn("guard", report)
        self.assertIsNone(report["guard"])

    def test_reader__json_reports_guard_null__when_beat_at_is_not_a_number_or_watch_seconds_not_a_positive_number(self):
        """H3.4 — a heartbeat not held to shape is no heartbeat — a hand-written file reads as alive, or crashes the reader."""
        cases = [
            ("beat_at a string", {"beat_at": "recent"}),
            ("beat_at a bool", {"beat_at": True}),
            ("beat_at NaN", {"beat_at": float("nan")}),
            ("watch_seconds 0", {"watch_seconds": 0}),
            ("watch_seconds negative", {"watch_seconds": -60}),
            ("watch_seconds a string", {"watch_seconds": "60"}),
            ("watch_seconds infinite", {"watch_seconds": float("inf")}),
        ]
        for label, fields in cases:
            with self.subTest(label):
                self.given_heartbeat(age_seconds=2, **fields)

                done, report = self.report()

                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("guard", report)
                self.assertIsNone(report["guard"])

    def test_reader__json_reports_guard_null__when_guard_json_is_not_a_json_object_or_threshold_is_not_a_number(self):
        """H3.5 — a malformed heartbeat file is no heartbeat — the reader crashes or prints an unchecked value."""
        cases = [
            ("not JSON", '{"beat_at":'),
            ("not an object", "[]"),
            ("threshold a string", json.dumps({"beat_at": int(time.time()) - 2, "pid": FIXTURE_PID,
                                               "threshold": "90", "watch_seconds": 60, "state": "ok"})),
        ]
        for label, text in cases:
            with self.subTest(label):
                self.given_heartbeat_text(text)

                done, report = self.report()

                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("guard", report)
                self.assertIsNone(report["guard"])

    def test_reader__prints_guard_alive_with_the_beat_age_and_threshold__for_a_live_heartbeat(self):
        """H4.1 — the text says the guard is alive, how recently, at what threshold — the Lead falls back to pgrep, which its sandbox refuses."""
        self.given_heartbeat(age_seconds=2, watch_seconds=60)

        done = self.run_tool(READER)

        self.assertRegex(done.stdout, r"(?m)^guard alive \(beat \d+s ago, threshold 90%\)$")

    def test_reader__prints_guard_not_alive_with_the_last_beat_age__for_an_old_heartbeat(self):
        """H4.2 — the text says the guard is not alive and when it last beat — the Lead launches thinking the guard is up."""
        self.given_heartbeat(age_seconds=3 * 3600 + 2 * 60 + 10, watch_seconds=60)

        done = self.run_tool(READER)

        self.assertIn("guard not alive (last beat 3h02m ago)", done.stdout.splitlines())

    def test_reader__prints_guard_never_ran__when_there_is_no_guard_json(self):
        """H4.3 — the text says the guard never ran — silence reads as a running guard."""
        done = self.run_tool(READER)

        self.assertIn("guard: never ran", done.stdout.splitlines())


class UsageHelp(UsageStateScratch):
    """U7, G9 · each script's --help names the new flags, warning and files, and the exit codes do not move."""

    def test_reader__help_names_the_margin_the_keyed_check_the_unknown_warning_plan_json_and_guard_json(self):
        """U7.1 — the reader's help names the new flags and files — the Lead cannot find the flags its handbook cites."""
        done = self.run_tool(READER, "--help")

        self.assertEqual(done.returncode, 0, done.stderr)
        for part in ("--stale-margin", "unknown", "plan.json", "guard.json"):
            self.assertIn(part, done.stdout)
        self.assertRegex(done.stdout, r"KEY=PCT|five_hour=")

    def test_reader__help_keeps_exit_codes_0_to_4_and_their_names(self):
        """U7.2 — the reader's exit codes keep their numbers and names — callers branch on a code that moved."""
        done = self.run_tool(READER, "--help")

        for code, name in (("0", "ok"), ("1", "over"), ("2", "usage"), ("3", "stale"), ("4", "missing")):
            with self.subTest(code):
                self.assertRegex(done.stdout, rf"(?m)^\s+{code}\s+{name}\b")

    def test_guard__help_names_the_unknown_warning_plan_json_and_guard_json(self):
        """G9.1 — the guard's help names the new flags and files — the Owner cannot tell what the guard's new warning and file mean."""
        done = self.run_tool(GUARD, "--help")

        self.assertEqual(done.returncode, 0, done.stderr)
        for part in ("unknown", "plan.json", "guard.json"):
            self.assertIn(part, done.stdout)

    def test_guard__help_keeps_its_exit_code_line(self):
        """G9.2 — the guard's exit-code line is unchanged — the Lead's reading of a guard exit drifts."""
        done = self.run_tool(GUARD, "--help")

        self.assertIn("Exit codes (--once): 0 under · 1 at or over (STOP written or already present) · "
                      "2 no sessions root · 3 stale · 4 missing", " ".join(done.stdout.split()))


class UsageStateHeldOut(UsageStateScratch):
    """One held-out example per rule A1–A6, C1–C3, M1–M7, H1–H4."""

    def test_reader__shows_seven_day_absent_on_the_plan__when_plan_json_lists_the_weekly_window_absent(self):
        """A1.H — absence is per window, not only the 5-hour one — a plan without a weekly window reads as a fault."""
        self.given_app_latest(five_hour=(30, FAR_RESET))
        self.given_plan_absent("seven_day")

        done = self.run_tool(READER)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"seven_day\s+absent on the plan")
        self.assertEqual(self.warnings(done), [])

    def test_reader__lists_five_hour_unknown__when_plan_json_lists_only_the_window_that_is_present(self):
        """A2.H — only a listed window is absent — any plan.json silences the warning for every window."""
        self.given_app_latest(seven_day=(40, FAR_RESET))
        self.given_plan_absent("seven_day")

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report.get("unknown"), ["five_hour"])

    def test_reader__is_over_on_seven_day_and_lists_five_hour_unknown__when_the_weekly_window_is_over(self):
        """A3.H — the known weekly window still stops — an unknown 5-hour window hides a weekly over."""
        self.given_app_latest(seven_day=(91, FAR_RESET))

        done, report = self.report("--check", "90")

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(report["over"], ["seven_day"])
        self.assertEqual(report.get("unknown"), ["five_hour"])

    def test_reader__is_stale_with_only_the_seven_day_warning__when_a_30_minute_old_reading_lacks_the_weekly_window(self):
        """A4.H — a stale reading names its unknown window — the warning is dropped on the stale path."""
        self.given_app_latest(five_hour=(20, FAR_RESET), age_seconds=30 * 60)
        self.given_plan_absent()

        done = self.run_tool(READER, "--check", "90")

        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual(self.warnings(done), [SEVEN_DAY_WARNING])

    def test_guard__warns_about_five_hour_then_reports_under__when_the_5_hour_window_is_unknown(self):
        """A5.H — the guard names whichever window is unknown — the guard warns about the weekly window only."""
        self.given_app_latest(seven_day=(50, FAR_RESET))
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertFalse((live / "STOP").exists())
        lines = done.stdout.splitlines()
        self.assertIn(FIVE_HOUR_WARNING, lines)
        self.assertTrue(lines[-1].startswith("under "), done.stdout)

    def test_reader__is_stale__when_seven_day_is_absent_and_five_hour_has_reset(self):
        """A6.H — an absent window is never a current one — a reset 5-hour reading clears on the weekly window's absence."""
        self.given_app_latest(five_hour=(30, from_now(-60)))
        self.given_plan_absent("seven_day")

        done = self.run_tool(READER, "--check", "90")

        self.assertEqual(done.returncode, 3, done.stdout)

    def test_reader__is_over_on_five_hour__with_keyed_checks_given_weekly_first(self):
        """C1.H — keyed checks match by key, not by order — the second --check is applied to the second window."""
        self.given_tap_latest(five_hour=(30, FAR_RESET), seven_day=(49, FAR_RESET))

        done, report = self.report("--check", "seven_day=50", "--check", "five_hour=30")

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(report["over"], ["five_hour"])

    def test_reader__applies_the_bare_number_to_five_hour__when_it_follows_the_keyed_check(self):
        """C2.H — the bare number is the default wherever it appears — a bare number after a key overrides the key."""
        self.given_tap_latest(five_hour=(60, FAR_RESET), seven_day=(90, FAR_RESET))

        done, report = self.report("--check", "seven_day=95", "--check", "60")

        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(report["over"], ["five_hour"])
        self.assertEqual(report["threshold"], 60)
        self.assertEqual(report.get("thresholds"), {"five_hour": 60, "seven_day": 95})

    def test_reader__exits_2_printing_nothing__when_a_keyed_check_names_a_window_in_capitals(self):
        """C3.H — keys match the gate windows exactly — `FIVE_HOUR=70` is silently ignored."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

        done = self.run_tool(READER, "--check", "FIVE_HOUR=70")

        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, "")

    def test_reader__clears_a_40_minute_old_reading_by_margin__under_one_bare_threshold(self):
        """M1.H — the margin applies under a bare --check too — only keyed checks enable the margin."""
        self.given_app_latest(five_hour=(10, from_now(3600)), seven_day=(20, from_now(2 * 86400)),
                              age_seconds=40 * 60)
        self.given_heartbeat(5, watch_seconds=10)

        done, report = self.report("--check", "90", "--stale-margin", "30")

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(report.get("cleared_by"), "margin")

    def test_reader__stays_stale__when_seven_day_is_one_point_over_the_bare_threshold_less_the_margin(self):
        """M2.H — the margin's bound is threshold less margin, inclusive — 66 against 90 − 25 clears."""
        self.given_m1(five_hour=(65, from_now(THREE_HOURS)), seven_day=(66, from_now(FOUR_DAYS)))
        self.given_heartbeat(2)

        done, report = self.report("--check", "90", "--stale-margin", "25")

        self.assertEqual(done.returncode, 3, done.stdout)
        self.assertEqual(report["state"], "stale")

    def test_reader__stays_stale__when_seven_day_reset_10_seconds_ago(self):
        """M3.H — any present window that reset keeps it stale — only the 5-hour window's reset is checked."""
        self.given_m1(seven_day=(50, from_now(-10)))
        self.given_heartbeat(2)

        done, report = self.report(*MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stdout)
        self.assertEqual(report["state"], "stale")

    def test_reader__stays_stale_and_says_not_alive__when_the_beat_is_31_seconds_old_at_a_10_second_watch(self):
        """M4.H — liveness scales with the watch interval — a beat 31 s old at --watch 10 counts as alive."""
        self.given_m1()
        self.given_heartbeat(31, watch_seconds=10)

        done = self.run_tool(READER, *MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stdout)
        self.assertIn("guard not alive (last beat 3", done.stdout)

    def test_reader__stays_stale_and_warns_about_seven_day__when_plan_json_lists_the_other_window_absent(self):
        """M5.H — an absent 5-hour window does not excuse an unknown weekly one — the margin clears on half a reading."""
        self.given_app_latest(five_hour=(40, from_now(THREE_HOURS)), age_seconds=TWENTY_MINUTES)
        self.given_plan_absent("five_hour")
        self.given_heartbeat(2)

        done = self.run_tool(READER, *MARGIN_FLAGS)

        self.assertEqual(done.returncode, 3, done.stdout)
        self.assertEqual(self.warnings(done), [SEVEN_DAY_WARNING])

    def test_reader__exits_2_printing_nothing__given_a_margin_with_json_but_no_check(self):
        """M6.H — --json does not stand in for --check — the margin runs with no threshold to measure from."""
        self.given_m1()

        done = self.run_tool(READER, "--json", "--stale-margin", "20")

        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, "")

    def test_guard__writes_nothing__when_a_stale_reading_is_inside_the_margin_and_the_guard_is_alive(self):
        """M7.H — the guard never clears by margin — a stale reading the margin would clear reads as under."""
        self.given_app_latest(five_hour=(30, from_now(THREE_HOURS)), seven_day=(30, from_now(FOUR_DAYS)),
                              age_seconds=TWENTY_MINUTES)
        self.given_heartbeat(2)
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 3, done.stdout + done.stderr)
        self.assertFalse((live / "STOP").exists())
        self.assertFalse(any(line.startswith("under ") for line in done.stdout.splitlines()), done.stdout)

    def test_guard__writes_its_own_threshold_and_interval__under_watch_2_at_85(self):
        """H1.H — the heartbeat carries the guard's own flags — every guard.json says 90 and 1."""
        self.given_tap_latest(five_hour=(50, FAR_RESET), seven_day=(40, FAR_RESET))
        watcher = subprocess.Popen(
            [sys.executable, str(GUARD), "--threshold", "85", "--watch", "2"], env=self.env(),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(watcher.wait)
        self.addCleanup(watcher.kill)

        self.assertTrue(self.wait_for(self.guard_json, 5))
        beat = self.heartbeat()

        self.assertEqual(beat["threshold"], 85)
        self.assertEqual(beat["watch_seconds"], 2)

    def test_guard__writes_stop_and_no_guard_json__under_once_on_an_over_reading(self):
        """H2.H — --once writes no heartbeat on an over tick either — a one-shot stop reads as a live guard."""
        self.given_tap_latest(five_hour=(95, FAR_RESET), seven_day=(40, FAR_RESET))
        live = self.session("a-live", "implement")

        done = self.run_tool(GUARD, "--once")

        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertTrue((live / "STOP").exists())
        self.assertFalse(self.guard_json.exists())

    def test_reader__json_reports_the_guard_alive_at_28_seconds_and_not_at_33__under_a_10_second_watch(self):
        """H3.H — three intervals of the file's own watch — a fixed 180 s window for every guard."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))
        for age, alive in ((28, True), (33, False)):
            with self.subTest(age=age):
                self.given_heartbeat(age, watch_seconds=10)

                _, report = self.report()

                self.assertEqual((report.get("guard") or {}).get("alive"), alive)

    def test_reader__prints_guard_alive_with_threshold_87_5__for_a_live_heartbeat_at_87_5(self):
        """H4.H — the guard line shows the guard's own threshold — every guard line reads 90%."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))
        self.given_heartbeat(5, threshold=87.5)

        done = self.run_tool(READER)

        self.assertRegex(done.stdout, r"guard alive \(beat \d+s ago, threshold 87\.5%\)")


class UsageStateGateFixes(UsageStateScratch):
    """M8.1, M6.5, G9.3 · a non-finite or non-number percent, a negative margin and a non-finite guard threshold are refused."""

    def test_reader__stays_stale__when_a_window_percent_is_not_a_finite_number_under_the_margin(self):
        """M8.1 — the margin reads only a finite, non-bool percent — `true` or -Infinity clears a stale launch."""
        for used in (True, float("-inf")):
            with self.subTest(used=used):
                self.given_m1(five_hour=(used, from_now(THREE_HOURS)))
                self.given_heartbeat(2)

                done = self.run_tool(READER, *MARGIN_FLAGS)

                self.assertEqual(done.returncode, 3, done.stdout)
                self.assertNotIn("cleared by margin", done.stdout)

    def test_reader__exits_2_printing_nothing__given_a_negative_margin(self):
        """M6.5 — a margin is points under the threshold, never over — `--stale-margin -10` clears a reading above its threshold."""
        self.given_m1(five_hour=(75, from_now(THREE_HOURS)))
        self.given_heartbeat(2)

        done = self.run_tool(READER, "--check", "five_hour=70", "--check", "seven_day=85", "--stale-margin", "-10")

        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, "")

    def test_guard__exits_2__given_a_threshold_that_is_not_a_finite_number(self):
        """G9.3 — the guard refuses what its reader refuses — `--threshold nan` tracebacks, and exit 1 reads as over."""
        self.given_tap_latest(five_hour=(40, FAR_RESET), seven_day=(50, FAR_RESET))

        done = self.run_tool(GUARD, "--once", "--threshold", "nan")

        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)


class UsageStateEndOfStackFixes(UsageStateScratch):
    """M9.1, R7.1 · a window at its threshold never clears by margin; a closed stdin is a refusal."""

    def test_reader__stays_stale__when_the_margin_is_zero_and_a_window_sits_at_its_threshold(self):
        """M9.1 — the margin never clears a window at its threshold — `--stale-margin 0` clears what a fresh reading calls over."""
        self.given_m1(seven_day=(85, from_now(FOUR_DAYS)))
        self.given_heartbeat(2)

        done, report = self.report("--check", "five_hour=70", "--check", "seven_day=85", "--stale-margin", "0")

        self.assertEqual(done.returncode, 3, done.stdout)
        self.assertEqual(report["state"], "stale")
        self.assertIsNone(report["cleared_by"])

    def test_record__exits_2_naming_stdin__when_stdin_is_closed(self):
        """R7.1 — `--record -` with no stdin is a refusal — an AttributeError exits 1, which a caller reads as over."""
        before = self.given_prior_readings()

        done = subprocess.run(
            [sys.executable, str(READER), "--record", "-"], capture_output=True, encoding="utf-8",
            env=self.env(), timeout=20, preexec_fn=lambda: os.close(0),
        )

        self.assertRefused(done, before, "stdin")


if __name__ == "__main__":
    unittest.main()
