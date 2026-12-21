#!/usr/bin/env python3
"""Tests for run-launch.sh that the session-state suite beside it does not pin: the refusals, the
ledger lines, the session marker, the resume prompt's opener and the document roles' model source.

Driven against a scratch HOME holding a synthetic launch.json, a scratch git repo and worktree,
and a stub `claude` on PATH. Nothing here starts a real session: a `--dry-run` asserts the plan
the Lead reads, and a `--yes` runs the stub, which records its argv.

    python3 tests/run-launch/test_run_launch.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from datetime import datetime
from unittest import mock
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/robowright/scripts"
LAUNCHER = SCRIPTS / "run-launch.sh"
STATE_TOOL = SCRIPTS / "session-state.py"
# macOS /bin/bash is 3.2, which is what the launcher is written for.
BASH = "/bin/bash" if Path("/bin/bash").exists() else "bash"
GIT = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
OLD_ID = "aaaa1111-0000-4000-8000-000000000000"
NEW_ID = "bbbb2222-0000-4000-8000-000000000000"
# The launcher's lean built-in tool list, copied as a literal so a change to it reddens the tests that read it.
LEAN_TOOLS = "Bash,Read,Write,Edit,Grep,Glob,Agent,Skill,Monitor,TaskStop,ToolSearch,LSP,WebFetch,WebSearch"
# `~/` so the launcher's expansion of a home-relative root is exercised on every test.
LAUNCH_CONFIG = {
    "schema": 1,
    "sessions_root": "~/sessions",
    "review_guide_dir": "reviews",
    "report_scope": "project-prefix",
    "launch": "auto",
    "unit": {
        "ticket_regex": None,
        "ticket_example": None,
        "slug_regex": "^[a-z0-9]+(-[a-z0-9]+)*-[0-9]{3}(-[a-z0-9]+)+$",
        "slug_example": "sample-012-note-autosave",
        "group_regex": "^([0-9]*[a-z][a-z0-9]*(-[0-9]*[a-z][a-z0-9]*)*)-[0-9]{3}(-[a-z0-9]+)+$",
    },
}


HARDENING = ["--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "log.showSignature=false"]
ARGV_FIELD = "\x1f"
RECORDING_GIT = f"""#!/bin/sh
for a in "$@"; do printf '%s{ARGV_FIELD}' "$a"; done >> "$RECORDED_GIT_ARGV"
printf '\\n' >> "$RECORDED_GIT_ARGV"
exec {shutil.which("git")} "$@"
"""


def git_calls(log):
    return [line.split(ARGV_FIELD)[:-1] for line in Path(log).read_text().splitlines()] if Path(log).is_file() else []


def hint_call(call):
    """A git call a refusal's hint may run: `check-ref-format`, which reads a string; owner_git.argv's config hook read
    before it, which reads only config; or the `--attr-source` probe at `-C /`."""
    return ("check-ref-format" in call or call[-4:] == ["config", "--null", "--get-regexp", "^hook\\."]
            or "-C" in call and call[call.index("-C") + 1] == "/")


def runs_in(call, path):
    """A call that runs git inside `path`: `-C <path>` among its global options."""
    return any(call[i] == "-C" and os.path.realpath(call[i + 1]) == os.path.realpath(path) for i in range(len(call) - 1))


class LauncherCase(unittest.TestCase):
    """A scratch HOME (which moves the sessions root and the session registry), a repo with one
    linked worktree, a session dir under the sessions root, and a `claude` stub on PATH."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        # $TMPDIR is a symlink on macOS and the launcher resolves paths with `pwd -P`; an
        # unresolved HOME would put the sessions root on the other side of the symlink.
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        (self.home / ".claude/sessions").mkdir(parents=True)
        (self.home / ".claude/robowright").mkdir(parents=True)
        self.owner_repos = []
        self.given_launch_json(LAUNCH_CONFIG)
        self.runs_root = self.home / "sessions"
        self.runs_root.mkdir(parents=True)
        self.stub_calls = self.root / "argv.txt"
        stub = self.root / "bin"
        stub.mkdir()
        self.claude = stub / "claude"
        self.given_owner_repos(self.root / "repo")
        self.set_stub('printf "%%s\\n" "$@" >> "%s"\necho "backgrounded · bbbb2222 · worker"' % self.stub_calls)
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            PATH=f"{stub}:{os.environ['PATH']}",
        )
        # A launch writes the launch index and a resume writes the ledger; both resolve their root from
        # these first, so an inherited one would point a test at the Owner's files.
        for name in ("ROBOWRIGHT_ACCOUNTING_ROOT", "ROBOWRIGHT_SESSIONS_ROOT", "CLAUDE_USAGE_DIR"):
            self.env.pop(name, None)
        self.run_dir = self.runs_root / "sample-001-x"
        self.run_dir.mkdir()
        self.clock = 0

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------ given

    def given_launch_json(self, config):
        """launch.json as `config` says, its `repos` the repositories given_owner_repos configured unless `config` names its own."""
        config = dict({"repos": self.owner_repos}, **config)
        (self.home / ".claude/robowright/launch.json").write_text(json.dumps(config, indent=2) + "\n")

    def given_owner_repos(self, *repos):
        """The repositories the Owner configured, through $ROBOWRIGHT_PROJECTS_ROOT: the launcher runs git only in a worktree one of them lists."""
        projects = self.root / "owner-projects"
        (projects / "sample").mkdir(parents=True, exist_ok=True)
        entries = [{"name": f"repo-{i}", "path": str(r)} for i, r in enumerate(repos)]
        (projects / "sample" / "robowright.json").write_text(json.dumps({"repos": entries}) + "\n")
        self.owner_repos = [str(r) for r in repos]
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        self.given_launch_json({k: v for k, v in config.items() if k != "repos"})
        if os.environ.get("ROBOWRIGHT_PROJECTS_ROOT") != str(projects):
            previous = os.environ.get("ROBOWRIGHT_PROJECTS_ROOT")
            os.environ["ROBOWRIGHT_PROJECTS_ROOT"] = str(projects)
            self.addCleanup(lambda: os.environ.pop("ROBOWRIGHT_PROJECTS_ROOT", None) if previous is None
                            else os.environ.__setitem__("ROBOWRIGHT_PROJECTS_ROOT", previous))

    def given_recording_git(self):
        """A `git` on the launcher's PATH that records each call's argv and runs the real git."""
        (self.root / "bin" / "git").write_text(RECORDING_GIT)
        (self.root / "bin" / "git").chmod(0o755)
        log = self.root / "git-argv.log"
        self.env["RECORDED_GIT_ARGV"] = str(log)
        return log

    def set_stub(self, body):
        self.claude.write_text("#!/bin/bash\n%s\n" % body)
        self.claude.chmod(0o755)

    def given_worktree(self, ignore_claude=True):
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(GIT + ["init", "-q", str(repo)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=repo, check=True, capture_output=True)
        worktree = self.root / "worktrees" / "wt"
        worktree.parent.mkdir()
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", "robowright/sample-001-x", str(worktree)], cwd=repo, check=True, capture_output=True)
        if ignore_claude:
            (worktree / ".gitignore").write_text(".claude/\n")
            subprocess.run(GIT + ["add", "-A"], cwd=worktree, check=True, capture_output=True)
            subprocess.run(GIT + ["commit", "-q", "-m", "ignore"], cwd=worktree, check=True, capture_output=True)
        self.worktree = worktree
        return worktree

    def given_run(self, unit_ids=("U1", "U2"), unit_fields=(), **fields):
        run = {
            "phase": "preflight",
            "delegation": "planner",
            "max_gate_attempts": 3,
            "rotate_sessions": True,
            "rotate": None,
            "rebriefs": [],
            "stop_reason": None,
            "worktree": str(self.worktree),
            "units": [{"id": i, "status": "todo", "head": "", "gate_attempts": 0, "gate": {"review": ""}} for i in unit_ids],
        }
        run.update(fields)
        for unit, extra in zip(run["units"], unit_fields):
            unit.update(extra)
        (self.run_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
        (self.run_dir / "BRIEF.md").write_text("brief\n")
        (self.run_dir / "reviews").mkdir(exist_ok=True)

    def rewrite_run(self, **fields):
        run = dict(self.run_json(), **fields)
        (self.run_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")

    def given_implementing(self, **kwargs):
        self.given_run(**kwargs)
        self.must("preflight-pass")
        self.must("intake-complete")

    def given_unit_closed(self, unit):
        self.must("unit-start", "--unit", unit)
        review = self.run_dir / "reviews" / f"{unit}-gate.md"
        review.write_text("ADVANCE\n\nfindings\n")
        self.clock += 5
        stamp = time.time() + self.clock
        os.utime(review, (stamp, stamp))
        self.must("gate-advance", "--unit", unit)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", unit], cwd=self.worktree, check=True, capture_output=True)
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.worktree, check=True, capture_output=True, text=True).stdout.strip()
        self.must("unit-close", "--unit", unit, "--head", head)

    def given_project(self, **role_models):
        project = self.root / "project"
        project.mkdir(exist_ok=True)
        (project / "PROJECT.md").write_text("# plan\n")
        if role_models:
            (project / "robowright.json").write_text(json.dumps({"models": role_models}))
        self.project = project
        return project

    # ------------------------------------------------------------ when

    def must(self, *args):
        done = subprocess.run([sys.executable, str(STATE_TOOL), str(self.run_dir), *args], capture_output=True, text=True,
                              env=self.env)
        self.assertEqual(done.returncode, 0, f"{args}: {done.stderr}")
        return done.stdout

    def launch(self, *flags, cwd=None, env=None):
        """Run the launcher and return (exit code, output with printf %q's backslashes dropped)."""
        done = subprocess.run(
            [BASH, str(LAUNCHER), "--run-dir", str(self.run_dir), *flags],
            env=env or self.env, cwd=cwd, capture_output=True,
        )
        out = (done.stdout + done.stderr).decode(errors="replace")
        return done.returncode, out.replace("\\", "")

    def plan(self, *flags, **kwargs):
        return self.launch("--dry-run", *flags, **kwargs)

    def start(self, *flags):
        """Run the launcher for real against the stub; returns the argv the stub was handed."""
        self.stub_calls.write_text("")
        code, out = self.launch("--yes", *flags)
        self.assertEqual(code, 0, out)
        return self.stub_calls.read_text().splitlines(), out

    def doc_plan(self, *flags):
        done = subprocess.run([BASH, str(LAUNCHER), *flags, "--project", str(self.project), "--dry-run"], env=self.env, capture_output=True)
        out = (done.stdout + done.stderr).decode(errors="replace")
        return done.returncode, out.replace("\\", "")

    def doc_start(self, *flags):
        """A document-only launch for real against the stub, so the file it appends to is observable."""
        self.stub_calls.write_text("")
        done = subprocess.run([BASH, str(LAUNCHER), *flags, "--project", str(self.project), "--yes"], env=self.env, capture_output=True)
        out = (done.stdout + done.stderr).decode(errors="replace")
        return done.returncode, out.replace("\\", "")

    def given_dead_pid(self):
        """A pid that has exited and been reaped — `kill -0` on it is ESRCH, not EPERM."""
        dead = subprocess.Popen([BASH, "-c", "exit 0"])
        dead.wait()
        return dead.pid

    # ------------------------------------------------------------ then

    def run_json(self):
        return json.loads((self.run_dir / "run.json").read_text())

    def assert_lean_tools(self, argv):
        """`--tools` appears once in the started argv, its value the lean list, and no word names EnterWorktree."""
        self.assertEqual(argv.count("--tools"), 1, argv)
        self.assertEqual(argv[argv.index("--tools") + 1], LEAN_TOOLS)
        self.assertEqual([w for w in argv if "EnterWorktree" in w], [])

    def ledger(self):
        return (self.run_dir / "LEDGER.md").read_text()


class ResumeTests(LauncherCase):
    def test_launcher__the_resume_prompt_re_invokes_the_worker_skill(self):
        """A skill's hooks register when the skill is invoked and a resumed process starts with none: a resume that only pointed at LEDGER.md would run with the stop gate disarmed. The worker handbook's Phase 0 reads `Resume this Robowright Session` after the session dir as the resume marker, so the opener is a contract, not prose."""
        self.given_worktree()
        self.given_implementing(session_id=OLD_ID)
        code, out = self.plan("--resume")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"--resume=\S+ /worker " + re.escape(str(self.run_dir)) + r" Resume this Robowright Session:")

    # ------------------------------------------------------------ the fresh resume
    # A Worker run as an in-app background task never registers a session id, so a dead one cannot be woken by
    # id. `--resume --fresh` starts a new process with the resume prompt, once a decider's resume event records
    # that the old process is gone (BEHAVIORS.md, the fresh resume section).

    def refusal(self, out):
        """The launcher's `refusing:` line, or "" when it printed none."""
        return next((line for line in out.splitlines() if line.startswith("refusing:")), "")

    def assert_refused(self, code, out, *words):
        """Exit 1, each of `words` on the `refusing:` line, and no command planned."""
        self.assertEqual(code, 1, out)
        for word in words:
            self.assertIn(word, self.refusal(out), out)
        self.assertNotIn("command:", out)

    def command_line(self, out):
        """The plan's `command:` line, or "" when it printed none."""
        return next((line for line in out.splitlines() if line.startswith("command:")), "")

    def given_recorded_resume(self, phase="end-of-stack", **fields):
        """A session on opus stopped in `phase` (`end-of-stack` or `implement`) and resumed by the Owner: the newest
        applied event in events.jsonl is `resume`. The stop's code is incidental; any stop and its resume record it."""
        self.given_implementing(model="opus", **fields)
        if phase == "end-of-stack":
            self.given_unit_closed("U1")
            self.given_unit_closed("U2")
            self.must("begin-end-of-stack")
        self.must("stop", "--code", "verification-failed", "--detail", "why")
        self.must("resume", "--by", "owner", "--decision", "take route B")
        self.assertEqual(self.run_json()["phase"], phase)

    def assert_plans_a_fresh_session(self, code, out):
        """Exit 0; the command starts a new session under the name a launch gives this one (`worker-<model>-<unit>`),
        resumes no transcript, and carries the answered resume prompt; the plan's action says it is a fresh resume."""
        self.assertEqual(code, 0, out)
        command = self.command_line(out)
        self.assertNotIn("--resume", command)
        self.assertIn(" --name worker-opus-sample-001-x ", command)
        self.assertIn(" /worker %s Resume this Robowright Session: the decision that answered your stop" % self.run_dir, command)
        self.assertIn("\naction:    resume (fresh session)\n", out)

    def test_launcher__a_fresh_resume_starts_a_new_named_session_with_the_answered_prompt__from_end_of_stack(self):
        """A dead Worker with no id to wake is restarted as a new process under its launch name, sent by the resume prompt to the decision in LEDGER.md and to HANDOFF.md; a `--resume=` in that command names a transcript that does not exist, and the orphan prompt would tell it no decision is waiting."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        code, out = self.plan("--resume", "--fresh")
        self.assert_plans_a_fresh_session(code, out)

    def test_launcher__a_fresh_resume_starts_a_new_named_session_with_the_answered_prompt__from_implementing(self):
        """The fresh resume is legal from every state a resume is, so a Worker that died in the unit loop restarts the same way as one that died in end-of-stack."""
        self.given_worktree()
        self.given_recorded_resume("implement")
        code, out = self.plan("--resume", "--fresh")
        self.assert_plans_a_fresh_session(code, out)

    def test_launcher__fresh_without_resume_is_refused_naming_resume__on_every_route(self):
        """`--fresh` only says which resume to run; a launch, a rotation, a pin or a document role that took it would start something the Lead did not ask for while the flag claimed a fresh resume."""
        self.given_worktree()
        self.given_run()
        self.given_project()
        with self.subTest(route="launch"):
            code, out = self.plan("--fresh")
            self.assert_refused(code, out, "--resume")
        with self.subTest(route="rotate"):
            code, out = self.plan("--fresh", "--rotate")
            self.assert_refused(code, out, "--resume")
        with self.subTest(route="pin"):
            code, out = self.launch("--fresh", "--pin", NEW_ID)
            self.assert_refused(code, out, "--resume")
        with self.subTest(route="brief"):
            code, out = self.doc_plan("--brief", "--slug", "sample-003-z", "--fresh")
            self.assert_refused(code, out, "--resume")

    def test_launcher__a_fresh_resume_is_refused_without_a_recorded_resume__naming_the_state_tool_s_stop_and_resume(self):
        """The launcher cannot see an in-app background task that is still alive, so a decider's resume event, the newest one applied, is the only record that the old process is gone; without it a fresh resume could start a second Worker beside a live one. The refusal says how to record it."""
        self.given_worktree()
        with self.subTest("implementing, nothing stopped"):
            self.given_implementing(model="opus")
            code, out = self.plan("--resume", "--fresh")
            self.assert_refused(code, out, "session-state.py", "stop --code process-died", "resume")
        with self.subTest("an earlier resume, then a unit started"):
            (self.run_dir / "events.jsonl").unlink()
            self.given_recorded_resume("implement")
            self.must("unit-start")
            code, out = self.plan("--resume", "--fresh")
            self.assert_refused(code, out, "session-state.py", "stop --code process-died", "resume")
        with self.subTest("briefed, with no event log"):
            (self.run_dir / "events.jsonl").unlink()
            self.given_run(model="opus")
            code, out = self.plan("--resume", "--fresh")
            self.assert_refused(code, out, "session-state.py", "stop --code process-died", "resume")

    def test_launcher__a_refused_event_after_the_resume_leaves_the_resume_recorded(self):
        """A refused event never applied, so it says nothing about the process; read as the newest event, it would refuse a session its decider has already resumed."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        refused = subprocess.run([sys.executable, str(STATE_TOOL), str(self.run_dir), "unit-start"], capture_output=True, text=True, env=self.env)
        self.assertEqual(refused.returncode, 2, refused.stderr)
        newest = json.loads((self.run_dir / "events.jsonl").read_text().splitlines()[-1])
        self.assertEqual((newest["event"], newest.get("refused")), ("unit-start", True))
        code, out = self.plan("--resume", "--fresh")
        self.assertEqual(code, 0, out)

    def test_launcher__a_fresh_resume_of_a_stopped_session_is_refused_by_check_op_first(self):
        """A stopped session's decision is not recorded yet and the state tool is what says so; the recorded-resume refusal in its place would send the Lead to record a second stop over the first."""
        self.given_worktree()
        self.given_implementing(model="opus")
        self.must("stop", "--code", "verification-failed", "--detail", "why")
        code, out = self.plan("--resume", "--fresh")
        self.assert_refused(code, out, "session-state.py check-op resume said no")
        self.assertNotIn("process-died", self.refusal(out))

    def test_launcher__a_fresh_resume_over_uncommitted_work_plans_it_and_tells_the_new_process(self):
        """The work a dead process left uncommitted belongs to the session being resumed: the Lead sees it in the plan, and a new process not told of it could run git checkout over it."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        (self.worktree / "draft.txt").write_text("half a change\n")
        code, out = self.plan("--resume", "--fresh")
        self.assertEqual(code, 0, out)
        self.assertIn("\ndirty:     ", out)
        self.assertIn("?? draft.txt", out)
        command = self.command_line(out)
        self.assertIn(" /worker %s Resume this Robowright Session: the decision that answered your stop" % self.run_dir, command)
        self.assertTrue(command.endswith(
            " The worktree has uncommitted changes from before the process ended: inspect them with git status and git diff,"
            " keep what belongs to the unit in flight, and never run git checkout -- over them."), command)

    def test_launcher__a_resume_with_no_session_id_is_refused_naming_fresh(self):
        """With no id to wake, the refusal is where the Lead learns the way on; one that names only the roster leaves a session that never registered an id with no route back."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        code, out = self.plan("--resume")
        self.assert_refused(code, out, "needs a session id", "--fresh")

    def test_launcher__an_id_and_fresh_together_are_refused_naming_both(self):
        """`--resume <id>` names a transcript to continue and `--fresh` declines one; honouring either silently starts a session the Lead did not ask for."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack", session_id=OLD_ID)
        code, out = self.plan("--resume", NEW_ID, "--fresh")
        self.assert_refused(code, out, "--fresh", NEW_ID)

    def test_launcher__a_live_session_in_the_worktree_refuses_a_fresh_resume(self):
        """A recorded resume is the decider's belief that the old process is gone; a live session the registry does show in the worktree outranks it, or two Workers commit over each other."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        (self.home / ".claude/sessions/live.json").write_text(json.dumps(
            {"name": "worker-opus-sample-001-x", "cwd": str(self.worktree), "pid": os.getpid(), "sessionId": NEW_ID, "status": "idle"}))
        code, out = self.plan("--resume", "--fresh")
        self.assert_refused(code, out, "a live Claude session is already in %s" % self.worktree)


class DocumentOnlyTests(LauncherCase):
    def test_launcher__robowright_json_outranks_the_profile_and_the_flag_outranks_robowright_json(self):
        """robowright.json is where a project pins a role's model, and the profile is only the answer when it does not — a profile that overrode the file would make the pin unwritable, and a flag that lost to it would make a one-off unreachable."""
        self.given_project(planner="sonnet")
        code, out = self.doc_plan("--brief", "--slug", "sample-003-z")
        self.assertEqual(code, 0, out)
        self.assertIn("model:     sonnet (from robowright.json)", out)
        code, out = self.doc_plan("--brief", "--slug", "sample-003-z", "--model", "haiku")
        self.assertEqual(code, 0, out)
        self.assertIn("model:     haiku (from flag)", out)

    def test_launcher__the_report_prompt_sends_the_explainer_to_the_manual_smoke_pass(self):
        """The manual pass is the authority on what was verified by hand and what was not; a report written from INTAKE.md alone claims a confidence nobody checked."""
        self.given_project()
        code, out = self.doc_plan("--explainer", "report")
        self.assertEqual(code, 0, out)
        self.assertIn("smoke/MANUAL-PASS.md", out)

    def test_launcher__the_guide_prompt_names_the_owner_brief_the_guide_mode_and_its_limits(self):
        """078-G1: the guide Explainer is told which brief to write, in guide mode, never from the diff, and to push, post and launch nothing — a prompt without them writes another file, or lets the Explainer publish."""
        self.given_worktree()
        self.given_project()
        self.given_run(phase="done")
        (self.run_dir / "INTAKE.md").write_text("intake\n")

        code, out = self.doc_plan("--explainer", "guide", "--run-dir", str(self.run_dir))

        self.assertEqual(code, 0, out)
        command = next((line for line in out.splitlines() if line.startswith("command:")), "")
        self.assertIn("/explainer guide ", command)
        self.assertIn(str(self.project / "reviews" / "sample-001-x-owner-brief.md"), command)
        self.assertIn("never the diff", command)
        self.assertIn("Do not push, post, launch", command)

    def test_launcher__the_guide_prompt_names_no_brief_section_and_no_cap(self):
        """078-G2: the brief's sections and its word ceiling are the Explainer's template's to name — a prompt naming `Spot-check` or "the cap" asks for a section the brief no longer has (assumed Q7)."""
        self.given_worktree()
        self.given_project()
        self.given_run(phase="done")
        (self.run_dir / "INTAKE.md").write_text("intake\n")

        code, out = self.doc_plan("--explainer", "guide", "--run-dir", str(self.run_dir))

        self.assertEqual(code, 0, out)
        command = next((line for line in out.splitlines() if line.startswith("command:")), "")
        self.assertIn("/explainer guide ", command)
        named = [heading for heading in ("Spot-check", "Decide now", "Key decisions", "Where the detail lives",
                                         "What changed", "Needs you", "Decided for you", "Try it yourself")
                 if heading in command]
        self.assertEqual(named, [])
        self.assertNotRegex(command, r"(?i)\bthe cap\b")

    def test_launcher__every_document_role_starts_with_the_lean_tool_list(self):
        """TS-1: a launched session that holds every built-in tool can call EnterWorktree, which asks to move its permission root and waits on that prompt with no one there to answer it."""
        self.given_worktree()
        self.given_project()
        (self.project / "asks").mkdir()
        ask = self.project / "asks" / "replan.md"
        ask.write_text("Owner: add a unit.\n")
        run_dir = ("--run-dir", str(self.run_dir))
        roles = {
            "planner brief": lambda: (),
            "planner rebrief": lambda: (self.given_run(), self.must("stop", "--code", "budget", "--detail", "wall hours")),
            "planner review": lambda: (self.given_run(phase="done"), (self.run_dir / "INTAKE.md").write_text("intake\n")),
            "planner replan": lambda: (),
            "explainer guide": lambda: (self.given_run(phase="done"), (self.run_dir / "INTAKE.md").write_text("intake\n")),
            "explainer report": lambda: (),
        }
        flags = {
            "planner brief": ("--planner", "brief", "--slug", "sample-003-z"),
            "planner rebrief": ("--planner", "rebrief") + run_dir,
            "planner review": ("--planner", "review") + run_dir,
            "planner replan": ("--planner", "replan", "--ask", str(ask)),
            "explainer guide": ("--explainer", "guide") + run_dir,
            "explainer report": ("--explainer", "report"),
        }
        for role, given in roles.items():
            with self.subTest(role=role):
                given()
                code, out = self.doc_start(*flags[role])
                self.assertEqual(code, 0, out)
                self.assert_lean_tools(self.stub_calls.read_text().splitlines())


    def test_launcher__a_document_role_s_plan_names_the_lean_tool_list(self):
        """TS-1: the Lead reads the tool set in the plan before it starts a Planner or an Explainer."""
        self.given_project()
        for flags in (("--planner", "brief", "--slug", "sample-003-z"), ("--explainer", "report")):
            with self.subTest(flags=flags):
                code, out = self.doc_plan(*flags)
                self.assertEqual(code, 0, out)
                self.assertRegex(out, r"(?m)^tools:\s+%s$" % re.escape(LEAN_TOOLS))

class ReplanLaunchTests(LauncherCase):
    """R6 rows (BEHAVIORS.md): `--planner replan` starts a replan Planner from an ask file the Lead wrote, so a Lead that
    cannot start a session by hand still has a sanctioned launch for the Owner's decision to change the plan."""

    def setUp(self):
        LauncherCase.setUp(self)
        self.given_project()
        (self.project / "asks").mkdir()
        self.ask = self.project / "asks" / "clear-fix-replan.md"
        self.ask.write_text("Owner: add a unit for the /clear fix.\n")

    def replan(self, *flags, ask=None, dry_run=True):
        done = subprocess.run(
            [BASH, str(LAUNCHER), "--planner", "replan", "--project", str(self.project), "--ask", str(ask or self.ask),
             *flags, "--dry-run" if dry_run else "--yes"], env=self.env, capture_output=True)
        out = (done.stdout + done.stderr).decode(errors="replace")
        return done.returncode, out.replace("\\", "")

    def started(self):
        return self.stub_calls.read_text().splitlines() if self.stub_calls.exists() else []

    def test_launcher__a_replan_plan_names_the_session_the_ask_and_the_ledger_and_writes_nothing(self):
        """R6.1: the Lead reads the plan before `--yes`; the name, the ask file in the fixed prompt and the file the launch line goes to are what it checks."""
        code, out = self.replan()
        self.assertEqual(code, 0, out)
        self.assertIn("planner:   replan — project", out)
        self.assertIn(f"ask:       {self.ask}", out)
        self.assertIn("--name planner-project-replan-1", out)
        self.assertIn(f"/planner replan {self.project} {self.ask}:", out)
        self.assertIn(f"ledger:    {self.project}/DECISIONS.md (dry run: nothing appended)", out)
        self.assertFalse((self.project / "DECISIONS.md").exists())
        self.assertEqual(self.started(), [])

    def test_launcher__a_replan_starts_the_planner_with_no_mcp_and_the_brief_mode_s_grants(self):
        """R6.2: a replan reads the plan and writes markdown in the project folder, so it gets the document role's write grant and no MCP server, exactly as a brief Planner does; a wider grant would be a widening nobody decided."""
        code, replan = self.replan()
        self.assertEqual(code, 0, replan)
        code, brief = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
        self.assertEqual(code, 0, brief)
        for line in (l for l in replan.splitlines() if l.startswith(("writes:", "denied:"))):
            self.assertIn(line, brief.splitlines())
        self.assertIn("--strict-mcp-config --mcp-config {\"mcpServers\":{}}", replan.replace("\"", '"'))

    def test_launcher__a_replan_launch_runs_claude_once_and_logs_the_launch_in_the_projects_decisions(self):
        """R6.3: the launch line in DECISIONS.md is the only trace the Owner reads that a replan Planner was started, and by which launcher."""
        code, out = self.replan(dry_run=False)
        self.assertEqual(code, 0, out)
        argv = self.started()
        self.assertEqual(argv[argv.index("--name") + 1], "planner-project-replan-1")
        self.assertEqual(argv[-1].split(":", 1)[0], f"/planner replan {self.project} {self.ask}")
        decisions = (self.project / "DECISIONS.md").read_text()
        self.assertRegex(decisions, r" — planner launched \(replan, planner-project-replan-1, ")
        self.assertIn(f"via run-launch.sh --planner replan; project {self.project}", decisions)

    def test_launcher__the_second_replan_is_numbered_by_the_launches_the_project_already_logs(self):
        """R6.4: two replans in one project must not share a session name, or the second is refused as a live duplicate while the first is still open."""
        self.assertEqual(self.replan(dry_run=False)[0], 0)
        code, out = self.replan()
        self.assertEqual(code, 0, out)
        self.assertIn("--name planner-project-replan-2", out)

    def test_launcher__an_ask_that_is_not_one_markdown_file_directly_in_the_asks_folder_is_refused_and_nothing_starts(self):
        """R6.5: the ask's path is the only thing from argv that reaches the prompt, so it is held to one plain file in one place; a link or a stray name could point the Planner at, or smuggle words into its prompt from, anywhere."""
        (self.project / "asks" / "deeper").mkdir()
        (self.project / "asks" / "a-dir.md").mkdir()
        (self.project / "asks" / "notes.txt").write_text("x\n")
        (self.project / "asks" / "with space.md").write_text("x\n")
        os.link(self.ask, self.project / "asks" / "hard.md")
        (self.project / "asks" / "soft.md").symlink_to(self.ask)
        os.mkfifo(self.project / "asks" / "pipe.md")
        (self.projects_elsewhere() / "other.md").write_text("x\n")
        places = {"in the project folder": self.project / "PROJECT.md",
                  "in another folder": self.projects_elsewhere() / "other.md",
                  "a folder deeper": self.project / "asks" / "deeper" / "x.md",
                  "with a space": self.project / "asks" / "with space.md",
                  "not markdown": self.project / "asks" / "notes.txt",
                  "a directory": self.project / "asks" / "a-dir.md",
                  "a hard link": self.project / "asks" / "hard.md",
                  "a symlink": self.project / "asks" / "soft.md",
                  "a fifo": self.project / "asks" / "pipe.md",
                  "missing": self.project / "asks" / "missing.md"}
        (self.project / "asks" / "deeper" / "x.md").write_text("x\n")
        for what, path in places.items():
            with self.subTest(what):
                code, out = self.replan(ask=path, dry_run=False)
                self.assertEqual(code, 1, out)
                self.assertIn("--ask", out)
                self.assertEqual(self.started(), [])
                self.assertFalse((self.project / "DECISIONS.md").exists())

    def projects_elsewhere(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir(exist_ok=True)
        return elsewhere

    def test_launcher__a_replan_needs_its_ask_and_the_ask_flag_belongs_to_replan_alone(self):
        """R6.6: a replan with no ask has nothing to plan from, and an ask handed to another mode would be dropped without a word."""
        done = subprocess.run([BASH, str(LAUNCHER), "--planner", "replan", "--project", str(self.project), "--dry-run"],
                              env=self.env, capture_output=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("--planner replan needs --ask", (done.stdout + done.stderr).decode())
        code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z", "--ask", str(self.ask))
        self.assertEqual(code, 1, out)
        self.assertIn("--ask goes with --planner replan", out)
        self.given_launch_json(dict(LAUNCH_CONFIG, unit=dict(LAUNCH_CONFIG["unit"], ticket_regex="^ABC-[0-9]+$", ticket_example="ABC-1")))
        for extra in (("--slug", "sample-003-z"), ("--ticket", "ABC-1"), ("--run-dir", str(self.run_dir))):
            with self.subTest(extra):
                code, out = self.replan(*extra)
                self.assertEqual(code, 1, out)
                self.assertIn("names its session itself", out)

    def test_launcher__a_replan_under_paste_hands_off_the_line_with_the_ask_and_starts_nothing(self):
        """R6.7: the Lead's last route when it cannot start a session is the line the Owner pastes; it must carry the same fixed prompt, and the ledger must say nothing started."""
        self.given_launch_json(dict(LAUNCH_CONFIG, launch="paste"))
        code, out = self.replan(dry_run=False)
        self.assertEqual(code, 0, out)
        self.assertIn("launch is yours", out)
        self.assertIn(f"/planner replan {self.project} {self.ask}:", out)
        self.assertEqual(self.started(), [])
        self.assertIn("hand-off via", (self.project / "DECISIONS.md").read_text())


class RefusalTests(LauncherCase):
    def test_launcher__a_stop_file_refuses_the_launch(self):
        """A STOP file is how the Owner halts a Robowright Session; a launch over one spends a
        session that the session's own preflight stops again immediately."""
        self.given_worktree()
        self.given_run()
        (self.run_dir / "STOP").write_text("")
        code, out = self.plan()
        self.assertEqual(code, 1, out)
        self.assertIn("STOP exists", out)
        (self.run_dir / "STOP").unlink()
        self.assertEqual(self.plan()[0], 0, self.plan()[1])

    def test_launcher__a_live_session_in_the_worktree_refuses_the_launch(self):
        """Two sessions in one worktree commit over each other, and the live one may be the
        Owner's own; a session record whose process is gone is not a reason to refuse."""
        self.given_worktree()
        self.given_run()
        record = self.home / ".claude/sessions/live.json"
        record.write_text(json.dumps({"name": "worker-opus-sample-001-x", "cwd": str(self.worktree), "pid": os.getpid(), "sessionId": NEW_ID, "status": "idle"}))
        code, out = self.plan()
        self.assertEqual(code, 1, out)
        self.assertIn("a live Claude session is already in %s" % self.worktree, out)
        record.write_text(json.dumps({"name": "worker-opus-sample-001-x", "cwd": str(self.worktree), "pid": self.given_dead_pid(), "sessionId": NEW_ID, "status": "idle"}))
        self.assertEqual(self.plan()[0], 0, self.plan()[1])

    def test_launcher__the_worktree_must_be_a_linked_worktree_not_the_main_clone(self):
        """A run.json that names the main clone would have an unattended session committing to
        whatever branch the Owner left checked out there."""
        self.given_worktree()
        self.given_run()
        self.rewrite_run(worktree=str(self.root / "repo"))
        code, out = self.plan()
        self.assertEqual(code, 1, out)
        self.assertIn("never the main clone", out)

    def test_launcher__compact_pct_must_be_a_percentage(self):
        """The value goes straight into CLAUDE_AUTOCOMPACT_PCT_OVERRIDE: a junk or out-of-range
        percentage is a context window that compacts at a size nobody chose, and the plan would
        print it as if it were the setting."""
        self.given_worktree()
        self.given_run()
        # The two refusals are asserted apart: a range test that accepted either message would
        # leave the "whole number" guard uncovered, since a non-numeric value fails the range
        # comparison too — with a message about bounds it never had.
        for bad in ("fifty", "50%"):
            code, out = self.plan("--compact-pct", bad)
            self.assertEqual(code, 1, out)
            self.assertIn("--compact-pct must be a whole number of percent", out)
        for bad in ("9", "101"):
            code, out = self.plan("--compact-pct", bad)
            self.assertEqual(code, 1, out)
            self.assertIn("--compact-pct must be between 10 and 100", out)
        code, out = self.plan("--compact-pct", "10")
        self.assertEqual(code, 0, out)
        self.assertIn("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=10", out)
        self.rewrite_run(compact_pct="lots")
        code, out = self.plan()
        self.assertEqual(code, 1, out)
        self.assertIn("--compact-pct must be a whole number of percent", out)

    def test_launcher__stop_cap_must_be_a_whole_number(self):
        """The value goes straight into CLAUDE_CODE_STOP_HOOK_BLOCK_CAP, which is what holds an
        unattended session to the stop contract; a non-numeric cap is whatever Claude Code makes of
        it — plausibly zero blocks, so the session ends its turn at the first Stop — and neither the
        plan nor the ledger would say the cap was junk."""
        self.given_worktree()
        self.given_run()
        code, out = self.plan("--stop-cap", "forty")
        self.assertEqual(code, 1, out)
        self.assertIn("--stop-cap must be a whole number", out)
        code, out = self.plan("--stop-cap", "60")
        self.assertEqual(code, 0, out)
        self.assertIn("CLAUDE_CODE_STOP_HOOK_BLOCK_CAP=60", out)
        # Checked before the launch splits, so a document-only launch is refused the same way.
        self.given_project()
        code, out = self.doc_plan("--brief", "--slug", "sample-003-z", "--stop-cap", "forty")
        self.assertEqual(code, 1, out)
        self.assertIn("--stop-cap must be a whole number", out)

    def test_launcher__the_launch_writes_the_session_marker_into_the_worktree(self):
        """The marker is how every hook in the worktree finds the session dir it belongs to; a
        session started without it runs with no stop gate, no budget file and no cost record. A
        plan that starts nothing writes nothing."""
        self.given_worktree()
        self.given_run()
        marker = self.worktree / ".claude/autonomous-run"
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertFalse(marker.exists(), "a plan that starts nothing wrote the session marker")
        self.start()
        self.assertEqual(marker.read_text().strip(), str(self.run_dir))


class OwnerGitTests(LauncherCase):
    """The worktree run.json names is one a configured repository lists, and every git in it is hardened."""

    def test_launcher__refuses_a_worktree_no_configured_repository_lists_before_git_runs_inside_it(self):
        """W1 · a linked worktree of a repository no robowright.json names is refused, naming worktree-unlisted, on --dry-run too, and no git runs inside it — its fsmonitor would run as the Owner on the launcher's `git status`."""
        self.given_worktree()
        self.given_run()
        self.given_owner_repos(self.root / "some-other-clone")
        log = self.given_recording_git()

        code, out = self.plan()

        self.assertNotEqual(code, 0, out)
        self.assertIn("refused: worktree-unlisted: ", out)
        self.assertIn(str(self.worktree), out)
        self.assertEqual([c for c in git_calls(log) if runs_in(c, self.worktree)], [])

    def test_launcher__refuses_a_named_worktree_when_launch_json_has_no_repos_and_says_what_to_add(self):
        """W3 · with launch.json holding no `repos`, a worktree robowright.json names is refused repos-unconfigured on --dry-run, no git runs inside it, and the refusal names the file and prints the `"repos": [...]` line — the first launch after this change would fail with no word on how to fix it."""
        self.given_worktree()
        self.given_run()
        (self.home / ".claude/robowright/launch.json").write_text(json.dumps(LAUNCH_CONFIG, indent=2) + "\n")
        log = self.given_recording_git()

        code, out = self.plan()

        self.assertNotEqual(code, 0, out)
        self.assertIn("refused: repos-unconfigured: ", out)
        self.assertIn(str(self.home / ".claude/robowright/launch.json"), out)
        self.assertIn(f'"repos": [{json.dumps(str(self.root / "repo"))}]', out)
        self.assertEqual([c for c in git_calls(log) if runs_in(c, self.worktree)], [])

    def test_launcher__every_git_call_in_the_worktree_carries_the_overrides(self):
        """W2 · each git the launcher runs inside a listed worktree starts with the fsmonitor, hooksPath, pager and showSignature overrides — `status` would run the worktree's configured fsmonitor."""
        self.given_worktree()
        self.given_run()
        log = self.given_recording_git()

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        inside = [c for c in git_calls(log) if runs_in(c, self.worktree)]
        self.assertIn("status", [a for c in inside for a in c])
        for call in inside:
            self.assertEqual(call[:len(HARDENING)], HARDENING, call)


class SteeredValueTests(LauncherCase):
    """A Robowright Session writes its own run.json, so the values a later launch reads back from
    it are held to the shape this install gives them before a path, a name or a prompt is built
    from them."""

    def given_launch_config(self, **unit):
        config = dict(LAUNCH_CONFIG, unit=dict(LAUNCH_CONFIG["unit"], **unit))
        self.given_launch_json(config)

    def refusal(self, out):
        """The launcher's `refusing:` line, or "" when it printed none."""
        return next((line for line in out.splitlines() if line.startswith("refusing:")), "")

    def test_launcher__a_run_json_ticket_that_is_not_one_path_segment_is_refused_before_a_path_or_name_is_built_from_it(self):
        """The ticket is the unit id the owner-brief path and every session name are built from, and a `../` ticket a session wrote into its own run.json sent the guide Explainer to write outside the project folder."""
        self.given_worktree()
        self.given_project()
        for ticket in ("../../../../.config/x", "..", ".hidden", "a//b", "sample 001 x", "-rf"):
            with self.subTest(launch="worker", ticket=ticket):
                self.given_run(ticket=ticket)
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("run.json", self.refusal(out), out)
                self.assertIn("ticket", self.refusal(out), out)
                self.assertNotIn("command:", out)
        self.given_run(phase="done", ticket="../../../../.config/x")
        (self.run_dir / "INTAKE.md").write_text("intake\n")
        for mode in (("--explainer", "guide"), ("--planner", "review")):
            with self.subTest(launch=mode):
                code, out = self.plan(*mode, "--project", str(self.project))
                self.assertEqual(code, 1, out)
                self.assertIn("run.json", self.refusal(out), out)
                self.assertIn("ticket", self.refusal(out), out)
                self.assertNotIn("guide:", out)
                self.assertNotIn("owner-brief.md", out)
                self.assertNotIn("command:", out)
        # Inside the ticket form the ticket is the unit id; with none, the directory's name still is.
        self.given_run(ticket="sample_001.x-2")
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("(sample_001.x-2, phase", out)
        self.given_run()
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("(sample-001-x, phase", out)

    def test_launcher__where_launch_json_names_a_ticket_shape_a_run_json_ticket_outside_it_is_refused(self):
        """A run.json ticket is held to launch.json's ticket_regex, and to the ticket form as well, so a ticket_regex with no closing anchor lets no path through."""
        self.given_worktree()
        # No trailing `$`: a hand-written pattern that stops at the key, as both example group_regex values did.
        self.given_launch_config(ticket_regex="^[A-Z][A-Z0-9]+-[0-9]+", ticket_example="ABC-1234")
        for ticket in ("sample-001-x", "ABC-1/../../../x"):
            with self.subTest(ticket=ticket):
                self.given_run(ticket=ticket)
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("run.json", self.refusal(out), out)
                self.assertIn("ticket", self.refusal(out), out)
                self.assertNotIn("command:", out)
        self.given_run(ticket="ABC-1")
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("(ABC-1, phase", out)

    def test_launcher__a_ticket_flag_outside_the_ticket_form_is_refused_even_where_launch_json_s_ticket_shape_admits_it(self):
        """A brief started with a ticket that run.json's read-back refuses would write a session no later launch accepts, so the --ticket flag is held to the ticket form as well as to unit.ticket_regex."""
        self.given_project()
        self.given_launch_config(ticket_regex="^#?[0-9]+$", ticket_example="#42", slug_regex="^[a-z0-9]+(-[a-z0-9]+)*$", slug_example="fix")
        code, out = self.doc_plan("--planner", "brief", "--slug", "fix", "--ticket", "#42")
        self.assertEqual(code, 1, out)
        self.assertIn("--ticket", self.refusal(out), out)
        self.assertNotIn("command:", out)
        code, out = self.doc_plan("--planner", "brief", "--slug", "fix", "--ticket", "42")
        self.assertEqual(code, 0, out)
        self.assertIn("42-fix", out)

    def test_launcher__a_stop_code_outside_the_state_machine_s_six_is_refused_where_it_is_read(self):
        """The rebrief prompt and the Worker's plan carry run.json's stop code verbatim, and only the six names state-machine.json defines are one, so `budget; rm -rf ~` is refused by its key rather than handed to a Planner or left to the state tool's own complaint."""
        self.given_worktree()
        self.given_project()
        rebrief = ("--planner", "rebrief", "--project", str(self.project))
        self.given_run()
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.must("stop", "--code", "budget", "--detail", "wall hours")
        code, out = self.plan(*rebrief)
        self.assertEqual(code, 0, out)
        # A stopped session is still not a Worker launch; what refuses it is the state, not its code.
        code, out = self.plan()
        self.assertEqual(code, 1, out)
        self.assertIn("check-op launch", out)
        self.rewrite_run(stop_reason=dict(self.run_json()["stop_reason"], code="budget; rm -rf ~"))
        for flags in (rebrief, ()):
            with self.subTest(launch=flags or "worker"):
                code, out = self.plan(*flags)
                self.assertEqual(code, 1, out)
                self.assertIn("run.json", self.refusal(out), out)
                self.assertIn("stop_reason.code", self.refusal(out), out)
                self.assertNotIn("command:", out)


class LedgerTests(LauncherCase):
    def test_launcher__the_plan_names_the_file_the_entry_is_actually_appended_to(self):
        """A report Explainer is launched in the project folder and its entry goes to
        DECISIONS.md; a plan that names LEDGER.md sends the Lead to a file the launch never
        writes — and on a project folder without one, to a file that will never exist."""
        self.given_project()
        code, out = self.doc_plan("--explainer", "report")
        self.assertEqual(code, 0, out)
        self.assertIn("ledger:    %s/DECISIONS.md" % self.project, out)
        self.assertNotIn("LEDGER.md", out)
        code, out = self.doc_start("--explainer", "report")
        self.assertEqual(code, 0, out)
        self.assertIn("launched", (self.project / "DECISIONS.md").read_text())
        self.assertFalse((self.project / "LEDGER.md").exists())
        # Every other document-only mode does write the session dir's ledger.
        code, out = self.doc_plan("--brief", "--slug", "sample-003-z")
        self.assertEqual(code, 0, out)
        self.assertIn("ledger:    %s/sample-003-z/LEDGER.md" % self.runs_root, out)

    def test_launcher__a_dry_run_does_not_claim_an_entry_was_appended(self):
        """`--dry-run` is mandatory before every launch, so the plan is what the Lead reads
        most often: one that says an entry was appended has them record a launch that never
        happened, and the ledger tail the next roster tick prints is the previous session's."""
        self.given_worktree()
        self.given_run()
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("ledger:    %s/LEDGER.md (dry run: nothing appended)" % self.run_dir, out)
        self.assertFalse((self.run_dir / "LEDGER.md").exists())
        argv, out = self.start()
        self.assertIn("ledger:    %s/LEDGER.md (one entry will be appended)" % self.run_dir, out)
        self.assertIn("via run-launch.sh", self.ledger())
        # The document-only plan has the same two wordings.
        self.given_project()
        code, out = self.doc_plan("--brief", "--slug", "sample-003-z")
        self.assertEqual(code, 0, out)
        self.assertIn("(dry run: nothing appended)", out)
        code, out = self.doc_start("--brief", "--slug", "sample-003-z")
        self.assertEqual(code, 0, out)
        self.assertIn("(one entry will be appended)", out)

    def test_launcher__a_resume_records_the_id_it_resumed_not_a_name_it_invented(self):
        """A resume passes no `--name`: the session keeps the one it was launched with. The name the
        launcher recomputes is built from the *current* model, so once units name their own models a
        resume would record a session that was never created — `claude attach` and SendMessage
        addressing both miss it — while the id that does work is only in the background-id line."""
        self.given_worktree()
        self.given_run(unit_fields=({"model": "opus"}, {"model": "sonnet"}), session_id=OLD_ID)
        self.start()
        self.assertIn("- session name: worker-opus-sample-001-x", self.ledger())
        self.must("preflight-pass")
        self.must("intake-complete")
        self.given_unit_closed("U1")
        self.must("stop", "--code", "verification-failed", "--detail", "why")
        self.must("resume", "--by", "owner", "--decision", "take route B")
        argv, out = self.start("--resume")
        self.assertIn("model:     sonnet Worker (from unit U2)", out)
        self.assertIn("- resumed session: %s" % OLD_ID, self.ledger())
        self.assertNotIn("worker-sonnet-sample-001-x", self.ledger())


class LaunchModeTests(LauncherCase):
    """launch.json's `launch` key through the stub: `auto` runs the command the plan printed,
    `paste` hands that same command off unrun, and an EPERM under `auto` is still a hand-off whose
    hint names no settings key. The config reading itself (the default, the refusals, the plan's
    `launch:` line) is pinned by the session-state suite's LaunchConfigTests."""

    HINT = 'hint: this shell could not start a background session; see the machine profile\'s Launch section, or set "launch": "paste" in %s'

    def setUp(self):
        super().setUp()
        # One NUL after each argument, so an argument holding a newline cannot pass for two.
        self.set_stub('printf "%%s\\0" "$@" >> "%s"\necho "backgrounded · bbbb2222 · worker"' % self.stub_calls)

    def given_launch_mode(self, mode):
        self.given_launch_json(dict(LAUNCH_CONFIG, launch=mode))
        return self.home / ".claude/robowright/launch.json"

    def given_eperm_stub(self):
        self.set_stub('printf "%%s\\0" "$@" >> "%s"\necho "Error: EPERM: operation not permitted, mkdir \'/home/owner/.claude/bg\'" >&2\nexit 1' % self.stub_calls)

    def launch_unedited(self, *flags):
        """The launcher with `flags`, its stdout and stderr apart and printf %q's quoting kept."""
        return subprocess.run([BASH, str(LAUNCHER), *flags], env=self.env, capture_output=True, text=True, errors="replace")

    def stub_argv(self):
        return self.stub_calls.read_text().split("\0")[:-1] if self.stub_calls.is_file() else []

    @staticmethod
    def words(quoted):
        """The words bash reads from a line the launcher printed with printf %q."""
        done = subprocess.run([BASH, "-c", "printf '%s\\0' " + quoted], capture_output=True, text=True, check=True)
        return done.stdout.split("\0")[:-1]

    def planned_command(self, stdout):
        found = re.search(r"^command:  (.*)$", stdout, re.M)
        self.assertIsNotNone(found, stdout)
        return self.words(found.group(1))

    def test_launcher__auto_starts_the_session_with_the_command_the_plan_printed(self):
        """`auto` is today's only behaviour: the Lead approves the plan's command and the launcher runs exactly that — a mode switch that edited the command on its way to `claude` would start a session nobody read (R5.1; green before the mode exists, assumed Q9)."""
        self.given_worktree()
        self.given_run()
        self.given_launch_mode("auto")

        done = self.launch_unedited("--run-dir", str(self.run_dir), "--yes")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(["claude"] + self.stub_argv(), self.planned_command(done.stdout))
        self.assertIn("started. attach:", done.stdout)
        self.assertNotIn("hand-off via", self.ledger())

    def test_launcher__paste_hands_off_the_command_the_plan_printed_without_running_it(self):
        """`paste` is the EPERM hand-off with the `claude` call skipped, so the line the Owner pastes has to be the command the Lead approved, started in the worktree with CLAUDECODE unset — any other line starts a session the plan never showed (R5.2)."""
        self.given_worktree()
        self.given_run()
        self.given_launch_mode("paste")

        done = self.launch_unedited("--run-dir", str(self.run_dir), "--yes")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.stub_argv(), [], "claude was invoked under paste")
        planned = self.planned_command(done.stdout)
        pasted = re.search(r'^paste this yourself:\s*cd (.*?) && \[ "\$\(pwd -P\)" = (.*?) \] && (.*)$', done.stdout, re.M)
        self.assertIsNotNone(pasted, done.stdout)
        self.assertEqual(self.words(pasted.group(1)), [str(self.worktree)])
        self.assertEqual(self.words(pasted.group(2)), [str(self.worktree)])
        pasted_words = self.words(pasted.group(3))
        self.assertEqual(pasted_words[:3], ["env", "-u", "CLAUDECODE"], pasted.group(2))
        self.assertEqual(pasted_words[-len(planned):], planned, pasted.group(2))

    def test_launcher__an_eperm_under_auto_at_the_worker_site_hints_at_the_launch_section_not_a_settings_key(self):
        """Under `auto` an EPERM still means this shell could not start the session, and it is still a hand-off; the hint sends the Lead to the profile's Launch section or to `paste`, because which settings key unblocks a shell is one install's fact, not the launcher's (R5.3, assumed Q5)."""
        self.given_worktree()
        self.given_run()
        config = self.given_launch_mode("auto")
        self.given_eperm_stub()

        done = self.launch_unedited("--run-dir", str(self.run_dir), "--yes")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(done.stdout.rstrip().endswith("launch is yours"), done.stdout)
        self.assertIn(self.HINT % config + "\n", done.stderr)
        self.assertNotIn("excludedCommands", done.stderr)
        self.assertNotIn("sandbox", done.stderr)
        self.assertEqual(self.ledger().count("\n- EPERM; nothing started\n"), 1, self.ledger())
        self.assertNotIn("launch: paste", self.ledger())

    def test_launcher__an_eperm_under_auto_at_the_document_only_site_hints_at_the_launch_section_too(self):
        """The document-only site prints the same hint on the same refusal — the two hint lines are the two places the old settings key was named (R5.4, assumed Q5)."""
        self.given_project()
        config = self.given_launch_mode("auto")
        self.given_eperm_stub()

        done = self.launch_unedited("--planner", "brief", "--slug", "sample-003-z", "--project", str(self.project), "--yes")

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(done.stdout.rstrip().endswith("launch is yours"), done.stdout)
        self.assertIn(self.HINT % config + "\n", done.stderr)
        self.assertNotIn("excludedCommands", done.stderr)
        self.assertNotIn("sandbox", done.stderr)
        ledger = (self.runs_root / "sample-003-z/LEDGER.md").read_text()
        self.assertIn("EPERM; nothing started", ledger)
        self.assertNotIn("launch: paste", ledger)


class ProjectTests(LauncherCase):
    """run.json.project is the group_regex capture of the unit id the launcher already read, written
    once so every ledger record of the Robowright Session names the same project (accounting U1)."""

    def given_config(self, **keys):
        self.given_launch_json(dict(LAUNCH_CONFIG, **keys))

    def test_launcher__a_launch_writes_the_group_regex_capture_of_the_ticket_as_project__when_run_json_has_none(self):
        """A record copies run.json.project, so a session launched with none names no project in any rollup; `sample-013-ledger` under the example group_regex is project `sample` (D8; an absent key read as null, assumed Q16)."""
        self.given_worktree()
        for state, fields in (("null", {"project": None}), ("absent", {})):
            with self.subTest(project=state):
                self.given_run(ticket="sample-013-ledger", **fields)
                self.start()
                self.assertEqual(self.run_json().get("project"), "sample")

    def test_launcher__a_project_already_set_is_left_alone(self):
        """A project the Owner or an earlier launch set is the session's name in every record already written; overwriting it splits one session's rows over two projects (D8: "when null")."""
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", project="demo")

        self.start()

        self.assertEqual(self.run_json()["project"], "demo")

    def test_launcher__a_ticket_outside_group_regex_leaves_project_null_and_the_launch_goes_on(self):
        """A unit id this install's group_regex does not match has no project to capture; the launch is still the Owner's to make, and a guessed project is a wrong row (assumed Q15)."""
        self.given_worktree()
        self.given_config(unit=dict(LAUNCH_CONFIG["unit"], group_regex="^(other)-[0-9]{3}(-[a-z0-9]+)+$"))
        self.given_run(ticket="sample-013-ledger", project=None)

        self.start()

        self.assertIsNone(self.run_json()["project"])

    def test_launcher__a_paste_hand_off_leaves_project_null(self):
        """A hand-off starts nothing, and session-state's launcher contract is that it leaves run.json byte-for-byte as the Lead approved it; the project is written as pin_session writes, once a session started (D8; Q14 settled against test_session_state.py)."""
        self.given_worktree()
        self.given_config(launch="paste")
        self.given_run(ticket="sample-013-ledger", project=None)

        code, out = self.launch("--yes")

        self.assertEqual(code, 0, out)
        self.assertIsNone(self.run_json()["project"])

    def test_launcher__a_dry_run_writes_no_project(self):
        """`--dry-run` is the plan the Lead reads before every launch and starts nothing; it writes nothing, as it writes no session marker (assumed Q13; green before the unit exists)."""
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", project=None)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIsNone(self.run_json()["project"])


class AccountingRootConfigTests(LauncherCase):
    """launch.json's optional `accounting_root`: absent is fine, present must be a filled string (accounting U1)."""

    def given_accounting_root(self, *value):
        config = dict(LAUNCH_CONFIG)
        if value:
            config["accounting_root"] = value[0]
        self.given_launch_json(config)

    def refusal(self, out):
        return next((line for line in out.splitlines() if line.startswith("refusing:")), "")

    def test_launcher__an_empty_or_non_string_accounting_root_is_refused_by_name(self):
        """An empty root is what a half-written launch.json leaves, and read as a path it puts the ledger in whatever directory a script runs from; the refusal names the key so the Owner knows which line to fix (launch.json rule; null present, assumed Q17)."""
        self.given_worktree()
        self.given_run()
        for bad in ("", 5, None):
            with self.subTest(accounting_root=bad):
                self.given_accounting_root(bad)
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("accounting_root", self.refusal(out), out)
                self.assertNotIn("command:", out)

    def test_launcher__accounting_root_absent_or_a_filled_path_is_accepted(self):
        """Every install written before this unit has no accounting_root, and schema 1 is not bumped for it; refusing its absence would stop every launch on those installs (launch.json rule; green before the unit exists)."""
        self.given_worktree()
        self.given_run()
        for state, value in (("absent", ()), ("filled", ("~/accounting",))):
            with self.subTest(accounting_root=state):
                self.given_accounting_root(*value)
                code, out = self.plan()
                self.assertEqual(code, 0, out)


# ================================================================== U3 · the launch index and the previous session's ledger records
#
# Written from the accounting brief's evidence/U3-behaviors.md before either existed.

INDEX_FIELDS = ("session_id", "role", "project", "unit", "session_dir", "model")


class LaunchIndexTests(LauncherCase):
    """<accounting_root>/launches.jsonl: one line per session the launcher started in `auto` mode."""

    def setUp(self):
        super().setUp()
        self.accounting = self.root / "accounting"
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(self.accounting)
        # The stub registers the session it "started", as `claude --bg` does, so the launcher can read the full id back.
        self.set_stub(
            'printf "%%s\\n" "$@" >> "%s"\n'
            'printf \'{"sessionId": "%s", "cwd": "%%s"}\\n\' "$PWD" > "$HOME/.claude/sessions/bbbb2222.json"\n'
            'echo "backgrounded · bbbb2222 · worker"' % (self.stub_calls, NEW_ID))

    def given_config(self, **keys):
        self.given_launch_json(dict(LAUNCH_CONFIG, **keys))

    def given_launchable(self):
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", project=None, model="opus")

    def index_lines(self, root=None):
        path = (root or self.accounting) / "launches.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

    def test_launcher__an_auto_launch_appends_one_launch_index_line_naming_the_started_session(self):
        """The index is how a record learns which unit and session dir a session belonged to when its own marker cannot say; a line naming the wrong id enriches nobody (Language: launch index; U3 row; project and model, assumed Q17, Q18)."""
        self.given_launchable()

        self.start()

        lines = self.index_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual({k: lines[0].get(k) for k in INDEX_FIELDS}, {
            "session_id": NEW_ID, "role": "worker", "project": "sample", "unit": "sample-013-ledger",
            "session_dir": str(self.run_dir), "model": "opus"})

    def test_launcher__the_launch_index_line_is_stamped_with_an_offset_timestamp(self):
        """`at` is compared with record and event times written with an offset (assumed Q27)."""
        self.given_launchable()

        self.start()

        lines = self.index_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertIsNotNone(datetime.fromisoformat(lines[0]["at"]).utcoffset())

    def test_launcher__never_appends_its_launch_index_line_through_a_link(self):
        """SW-20: the accounting root sits inside the sandbox grant; the index is best effort, so the launch goes ahead."""
        self.given_launchable()
        self.accounting.mkdir()
        target = self.root / "target-launches"
        target.write_text(OWNER_TEXT)
        (self.accounting / "launches.jsonl").symlink_to(target)

        argv, out = self.start()

        self.assertNotEqual(argv, [])
        self.assertEqual(target.read_text(), OWNER_TEXT)
        self.assertIn("could not append", out)

    def test_launcher__a_paste_hand_off_appends_no_launch_index_line(self):
        """A hand-off starts nothing and the launcher never learns the session id, so there is no session to index (U3 row: "none in paste"; D6)."""
        self.given_launchable()
        self.given_config(launch="paste")

        code, out = self.launch("--yes")

        self.assertEqual(code, 0, out)
        self.assertEqual(list(self.root.rglob("launches.jsonl")), [])

    def test_launcher__a_planner_launch_under_auto_appends_its_line_with_its_role_unit_and_session_dir(self):
        """A doc role has no run.json; its index line is the only place its unit and session dir are written down (D6; Language: "one line per session the launcher started"; assumed Q16, Q17)."""
        self.given_project()

        code, out = self.doc_start("--brief", "--slug", "sample-003-z")

        self.assertEqual(code, 0, out)
        lines = self.index_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual({k: lines[0].get(k) for k in ("session_id", "role", "project", "unit", "session_dir")}, {
            "session_id": NEW_ID, "role": "planner", "project": "sample", "unit": "sample-003-z",
            "session_dir": str(self.runs_root / "sample-003-z")})

    def test_launcher__the_launch_index_goes_under_launch_json_s_accounting_root__without_the_environment(self):
        """The index sits beside the ledger its readers open; a launcher resolving another root writes an index nothing reads (Language: accounting root)."""
        self.env.pop("ROBOWRIGHT_ACCOUNTING_ROOT")
        self.given_config(accounting_root="~/ledger-home")
        self.given_launchable()

        self.start()

        self.assertEqual(len(self.index_lines(self.home / "ledger-home")), 1)

    def test_launcher__the_launch_index_defaults_beside_the_sessions_root(self):
        """With no accounting_root anywhere the root is <sessions_root>/../accounting, the same default the ledger's writer uses (Language: accounting root)."""
        self.env.pop("ROBOWRIGHT_ACCOUNTING_ROOT")
        self.given_launchable()

        self.start()

        self.assertEqual(len(self.index_lines(self.home / "accounting")), 1)

    def test_launcher__the_launch_index_defaults_beside_the_sessions_root_s_real_directory(self):
        """run-cost.py resolves a symlinked sessions root to its target; an index beside the link's parent is one no record reads (U3 gate F2)."""
        self.env.pop("ROBOWRIGHT_ACCOUNTING_ROOT")
        (self.root / "elsewhere").mkdir()
        (self.root / "elsewhere/sessions").symlink_to(self.home / "sessions")
        self.env["ROBOWRIGHT_SESSIONS_ROOT"] = str(self.root / "elsewhere/sessions")
        self.given_launchable()

        self.start()

        self.assertEqual(len(self.index_lines(self.home / "accounting")), 1)

    def test_launcher__a_launch_index_that_cannot_be_written_never_fails_the_launch(self):
        """The index is an enrichment; a launch the Lead approved still starts when it cannot be written (assumed Q20)."""
        not_a_dir = self.root / "not-a-dir"
        not_a_dir.write_text("a file where the accounting root should be\n")
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(not_a_dir)
        self.given_launchable()

        code, out = self.launch("--yes")

        self.assertEqual(code, 0, out)
        self.assertNotEqual(self.stub_calls.read_text(), "")
        self.assertIn("started.", out)


def previous_session_transcript():
    """Two opus requests of the session a --resume or --rotate replaces."""
    lines = []
    for msg_id, at in (("msg_q1", "2026-09-20T09:00:00.000Z"), ("msg_q2", "2026-09-20T09:20:00.000Z")):
        lines.append(json.dumps({
            "type": "assistant", "timestamp": at, "uuid": f"uuid-{msg_id}",
            "message": {"id": msg_id, "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                        "content": [{"type": "text", "text": "ok"}],
                        "usage": {"input_tokens": 1000, "output_tokens": 100, "cache_read_input_tokens": 10000,
                                  "cache_creation_input_tokens": 0}},
        }))
    return "\n".join(lines) + "\n"


class PreviousSessionLedgerTests(LauncherCase):
    """`claude stop` runs no SessionEnd hook, so a --rotate, or a --resume of another id, is the last moment
    the replaced session's records can reach the ledger (carried from the U1 gate; assumed Q21; U3 gate F1)."""

    def setUp(self):
        super().setUp()
        self.accounting = self.root / "accounting"
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(self.accounting)

    def given_previous_session(self):
        """run.json names OLD_ID and pins its transcript as pin_session writes it; U1 is closed."""
        self.given_worktree()
        project_dir = re.sub(r"[^A-Za-z0-9]", "-", str(self.worktree))
        transcript = self.home / ".claude/projects" / project_dir / f"{OLD_ID}.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text(previous_session_transcript())
        self.given_implementing(ticket="sample-001-x", project="sample", session_id=OLD_ID,
                                transcripts=[f"~/.claude/projects/{project_dir}/{OLD_ID}.jsonl"])
        self.given_unit_closed("U1")

    def given_resumable(self):
        self.given_previous_session()
        self.must("stop", "--code", "verification-failed", "--detail", "why")
        self.must("resume", "--by", "owner", "--decision", "take route B")

    def previous_session_records(self):
        path = self.accounting / "records.jsonl"
        records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []
        return [(r["role"], r["model"], r["requests"]) for r in records
                if r.get("scope") == "session" and r.get("session_id") == OLD_ID]

    def test_launcher__a_resume_of_the_same_session_appends_nothing__its_own_end_records_it(self):
        """`--resume` continues the same session id; a record now would make the ledger skip everything it does after (U3 gate F1)."""
        self.given_resumable()

        self.start("--resume")

        self.assertEqual(self.previous_session_records(), [])

    def test_launcher__a_resume_of_another_session_appends_the_replaced_session_s_records(self):
        """A stopped session never ran its hook; resuming a different id replaces it, so its requests reach the ledger now (assumed Q21)."""
        self.given_resumable()

        self.start("--resume", "bbbb2222-0000-4000-8000-000000000000")

        self.assertEqual(self.previous_session_records(), [("worker", "claude-opus-5-5", 2)])

    def test_launcher__a_rotation_appends_the_previous_session_s_records_to_the_ledger(self):
        """A rotation replaces a session that ended without its hook just as a resume does (assumed Q21)."""
        self.given_previous_session()
        self.must("request-rotate")

        self.start("--rotate")

        self.assertEqual(self.previous_session_records(), [("worker", "claude-opus-5-5", 2)])

    def test_launcher__a_ledger_that_cannot_be_written_never_fails_a_resume(self):
        """Recording the replaced session is best effort; the Owner's resume of another id still starts, and says why nothing was recorded (Landmine: "--ledger there is best effort and never fails a launch")."""
        not_a_dir = self.root / "not-a-dir"
        not_a_dir.write_text("a file where the accounting root should be\n")
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(not_a_dir)
        self.given_resumable()
        self.stub_calls.write_text("")

        code, out = self.launch("--yes", "--resume", "bbbb2222-0000-4000-8000-000000000000")

        self.assertEqual(code, 0, out)
        self.assertNotEqual(self.stub_calls.read_text(), "")
        self.assertIn("could not append the previous session's records", out)

    # ------------------------------------------------------------ the fresh resume (ResumeTests holds the rest)

    given_recorded_resume = ResumeTests.given_recorded_resume
    command_line = ResumeTests.command_line

    def given_previous_session_resumed_at_end_of_stack(self):
        """given_previous_session taken to end-of-stack, stopped and resumed by the Owner: OLD_ID, pinned in run.json,
        is the session a fresh resume replaces."""
        self.given_previous_session()
        self.given_unit_closed("U2")
        self.must("begin-end-of-stack")
        self.must("stop", "--code", "verification-failed", "--detail", "why")
        self.must("resume", "--by", "owner", "--decision", "take route B")

    def given_registering_stub(self):
        """LaunchIndexTests' stub: it registers the session it "started", as `claude --bg` does, so the launcher can read the full id back."""
        self.set_stub(
            'printf "%%s\\n" "$@" >> "%s"\n'
            'printf \'{"sessionId": "%s", "cwd": "%%s"}\\n\' "$PWD" > "$HOME/.claude/sessions/bbbb2222.json"\n'
            'echo "backgrounded · bbbb2222 · worker"' % (self.stub_calls, NEW_ID))

    def test_launcher__a_fresh_resume_of_a_session_with_an_id_plans_a_new_session__never_that_id(self):
        """`--fresh` is also the way past a transcript that cannot be resumed, so an id in run.json changes nothing: the plan starts a new named session with the answered resume prompt, and no `--resume=` on the old one."""
        self.given_previous_session_resumed_at_end_of_stack()

        code, out = self.plan("--resume", "--fresh")

        self.assertEqual(code, 0, out)
        command = self.command_line(out)
        self.assertNotIn("--resume", command)
        self.assertRegex(command, r" --name worker-[a-z0-9.-]+-sample-001-x ")
        self.assertIn(" /worker %s Resume this Robowright Session: the decision that answered your stop" % self.run_dir, command)
        self.assertIn("\naction:    resume (fresh session)\n", out)

    def test_launcher__a_fresh_resume_appends_the_replaced_session_s_records_to_the_ledger(self):
        """The replaced session ended without its hook and the new one runs under another id, so, as on a rotation, this start is the last moment its requests can reach the ledger."""
        self.given_previous_session_resumed_at_end_of_stack()

        self.start("--resume", "--fresh")

        self.assertEqual(self.previous_session_records(), [("worker", "claude-opus-5-5", 2)])

    def test_launcher__a_fresh_resume_is_recorded_in_the_session_ledger_as_a_launch_is(self):
        """A fresh resume starts a new session under the launch name, so its LEDGER.md entry is a launch's: the name to attach to, never a `resumed session:` line naming a transcript it did not continue."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        self.given_registering_stub()

        self.start("--resume", "--fresh")

        entry = self.ledger()[self.ledger().rindex("\n## "):]
        self.assertRegex(entry, r"^\n## .* — resume \(fresh session\) via run-launch\.sh\n")
        self.assertIn("\n- session name: worker-opus-sample-001-x\n", entry)
        self.assertNotIn("- resumed session:", entry)

    def test_launcher__a_fresh_resume_pins_its_new_session_so_a_later_resume_wakes_it_by_id(self):
        """After a fresh resume the new session is the one to wake; left unpinned, its next stop would leave the Lead with no id once more."""
        self.given_worktree()
        self.given_recorded_resume("end-of-stack")
        self.given_registering_stub()
        self.start("--resume", "--fresh")
        self.assertEqual(self.run_json()["session_id"], NEW_ID)

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertIn(" --resume=%s " % NEW_ID, out)


# ================================================================== P2 · project on --pin, a soft capture after launch, the desktop regex
#
# Written from the accounting polish's evidence/P2-behaviors.md before any of it existed.

PASTED_ID = "cccc3333-0000-4000-8000-000000000000"
# No parentheses: matches every unit id and folder name below and captures nothing.
CAPTURELESS_GROUP_REGEX = "^[a-z][a-z0-9-]*$"
DESKTOP_EXAMPLE = Path(__file__).resolve().parents[2] / "examples/desktop/launch.json"


class PinProjectTests(LauncherCase):
    """`--pin` is the one moment a paste install learns the session id, so it writes run.json.project
    as a started launch does: the group_regex capture of the unit id, once (P2 R1–R3)."""

    def given_pasted(self, group_regex=None, **fields):
        """A paste install whose hand-off was pasted: the session is registered and runs in the worktree."""
        unit = dict(LAUNCH_CONFIG["unit"], **({"group_regex": group_regex} if group_regex else {}))
        self.given_launch_json(dict(LAUNCH_CONFIG, launch="paste", unit=unit))
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", **fields)
        (self.home / ".claude/sessions" / f"{PASTED_ID[:8]}.json").write_text(json.dumps({"sessionId": PASTED_ID, "cwd": str(self.worktree)}))

    def pin(self, *flags):
        return self.launch("--pin", PASTED_ID[:8], *flags)

    def test_launcher__a_pin_writes_the_group_regex_capture_of_the_ticket_as_project__when_run_json_has_none(self):
        """On a paste install the pin is the only write after the session starts; without it every Worker record carries project null (P2.1: C1, D8)."""
        self.given_pasted(project=None)

        code, out = self.pin()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_json()["project"], "sample")

    def test_launcher__a_pin_leaves_a_project_already_set_alone(self):
        """A set project names every record already written; a pin that overwrote it would split one session's rows over two projects (P2.2: C1 "leaves a set value alone")."""
        self.given_pasted(project="demo")

        code, out = self.pin()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_json()["project"], "demo")

    def test_launcher__a_pin_whose_ticket_is_outside_group_regex_still_pins_and_leaves_project_null(self):
        """A unit id in no group has no project to name, and the pasted session still needs its id pinned for --resume and the cost reader (P2.3: C1, U1 Q15)."""
        self.given_pasted(group_regex="^(other)-[0-9]{3}(-[a-z0-9]+)+$", project=None)

        code, out = self.pin()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_json().get("session_id"), PASTED_ID)
        self.assertIsNone(self.run_json()["project"])

    def test_launcher__a_pin_under_a_group_regex_that_captures_nothing_still_pins_and_leaves_project_null(self):
        """The pin runs after the pasted session started, like the post-launch captures; refusing there leaves the session unpinned (P2.4: assumed P2 Q1)."""
        self.given_pasted(group_regex=CAPTURELESS_GROUP_REGEX, project=None)

        code, out = self.pin()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_json().get("session_id"), PASTED_ID)
        self.assertIsNone(self.run_json()["project"])

    def test_launcher__a_pin_dry_run_writes_no_project(self):
        """The dry run is how the Lead checks a pin before taking it, and it says "nothing written" (P2.5: the dry-run line)."""
        self.given_pasted(project=None)

        code, out = self.pin("--dry-run")

        self.assertEqual(code, 0, out)
        self.assertIn("would pin", out)
        self.assertIsNone(self.run_json()["project"])


class CapturelessGroupRegexTests(LauncherCase):
    """A group_regex that matches with no capture, met after `claude --bg` has started, leaves the
    project unnamed and the launch finishes as it did before the capture moved after the start (P2 R5, R6)."""

    def setUp(self):
        super().setUp()
        self.accounting = self.root / "accounting"
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(self.accounting)
        # The stub registers the session it "started", as `claude --bg` does, so the launcher can read the full id back.
        self.set_stub(
            'printf "%%s\\n" "$@" >> "%s"\n'
            'printf \'{"sessionId": "%s", "cwd": "%%s"}\\n\' "$PWD" > "$HOME/.claude/sessions/bbbb2222.json"\n'
            'echo "backgrounded · bbbb2222 · worker"' % (self.stub_calls, NEW_ID))
        unit = dict(LAUNCH_CONFIG["unit"], group_regex=CAPTURELESS_GROUP_REGEX)
        self.given_launch_json(dict(LAUNCH_CONFIG, unit=unit))

    def index_lines(self):
        path = self.accounting / "launches.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []

    def test_launcher__an_auto_launch_under_a_group_regex_that_captures_nothing_finishes_with_project_null(self):
        """The Worker is already running when the capture is read; exiting there leaves a live session with no launch entry and no `started.` line (P2.6: C3)."""
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", project=None)

        code, out = self.launch("--yes")

        self.assertEqual(code, 0, out)
        self.assertIn("started. attach: claude attach bbbb2222", out)
        self.assertRegex(self.ledger(), r"(?m)^## .* — launch via run-launch\.sh$")
        self.assertIsNone(self.run_json()["project"])

    def test_launcher__an_auto_launch_under_a_group_regex_that_captures_nothing_still_indexes_the_session_with_no_project(self):
        """The index line is how the session's records find their unit and dir; a launch without a project is still a started session (P2.7: C3, U3 row)."""
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", project=None)

        code, out = self.launch("--yes")

        self.assertEqual(code, 0, out)
        lines = self.index_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual({k: lines[0].get(k) for k in ("session_id", "role", "project", "unit")}, {
            "session_id": NEW_ID, "role": "worker", "project": None, "unit": "sample-013-ledger"})

    def test_launcher__a_planner_launch_under_a_group_regex_that_captures_nothing_finishes_and_indexes_the_folder_name(self):
        """A doc role's project is the folder it ran in when the capture names none; the Planner is already running when it is read (P2.8: C3, assumed P2 Q2)."""
        self.given_worktree()
        self.given_run(ticket="sample-013-ledger", phase="done")
        (self.run_dir / "INTAKE.md").write_text("intake\n")
        self.given_project()

        code, out = self.doc_start("--planner", "review", "--run-dir", str(self.run_dir))

        self.assertEqual(code, 0, out)
        self.assertIn("planner launched (review, ", self.ledger())
        lines = self.index_lines()
        self.assertEqual(len(lines), 1, lines)
        self.assertEqual({k: lines[0].get(k) for k in ("role", "project", "unit")}, {
            "role": "planner", "project": "project", "unit": "sample-013-ledger"})


class DesktopExampleRegexTests(LauncherCase):
    """The desktop example's group_regex names a Worker's project from the bare tracker key in
    run.json.ticket and still groups keyed session dirs for intake inheritance (P2 R8)."""

    def desktop_unit(self):
        return json.loads(DESKTOP_EXAMPLE.read_text())["unit"]

    def test_launcher__the_desktop_group_regex_captures_the_tracker_prefix_from_a_bare_key_and_a_keyed_dir_name(self):
        """A ticket install's run.json.ticket is the bare key; a regex that needs a slug names no project for any Worker there (P2.9: C5)."""
        regex = self.desktop_unit()["group_regex"]
        for name in ("SMPL-482", "SMPL-482-export-csv"):
            with self.subTest(name=name):
                done = subprocess.run([BASH, "-c", '[[ "$1" =~ $2 ]] && printf "%s" "${BASH_REMATCH[1]}"', "match", name, regex],
                                      capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stdout), (0, "SMPL"), done.stderr)

    def test_launcher__under_the_desktop_unit_block_a_brief_still_inherits_its_tracker_prefix_s_keyed_intake(self):
        """A new brief reads its group's newest intake; a regex that stopped matching keyed dir names would hand it none (P2.10: C5 "`latest_intake` still matches `SMPL-482-export-csv`")."""
        self.given_launch_json(dict(LAUNCH_CONFIG, unit=self.desktop_unit()))
        (self.runs_root / "SMPL-482-export-csv").mkdir()
        (self.runs_root / "SMPL-482-export-csv/INTAKE.md").write_text("intake\n")
        self.given_project()

        code, out = self.doc_plan("--planner", "brief", "--ticket", "SMPL-500", "--slug", "import-csv")

        self.assertEqual(code, 0, out)
        self.assertIn("intake:    %s/SMPL-482-export-csv/INTAKE.md\n" % self.runs_root, out)



class TicketlessTests(LauncherCase):
    """TL rows (BEHAVIORS.md): under the desktop example's ticket shape, a run.json with no ticket takes the session
    directory's name as its unit id, held to the install's unit form, and a Worker launch still names its project."""

    def setUp(self):
        super().setUp()
        self.unit = json.loads(DESKTOP_EXAMPLE.read_text())["unit"]
        self.given_launch_json(dict(LAUNCH_CONFIG, unit=self.unit))
        self.accounting = self.root / "accounting"
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(self.accounting)
        self.set_stub(
            'printf "%%s\\n" "$@" >> "%s"\n'
            'printf \'{"sessionId": "%s", "cwd": "%%s"}\\n\' "$PWD" > "$HOME/.claude/sessions/bbbb2222.json"\n'
            'echo "backgrounded · bbbb2222 · worker"' % (self.stub_calls, NEW_ID))

    def given_session_dir(self, name):
        self.run_dir = self.runs_root / name
        self.run_dir.mkdir(exist_ok=True)

    def refusal(self, out):
        return next((line for line in out.splitlines() if line.startswith("refusing:")), "")

    def index_lines(self):
        path = self.accounting / "launches.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []

    def test_launcher__a_session_with_no_ticket_launches_under_a_ticket_shape_named_by_its_directory(self):
        """TL-1: the Owner's decision (allow no ticket) — no ticket falls back to the directory-name unit form."""
        self.given_worktree()
        self.given_run(ticket=None, project="sample", model="opus")

        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("(sample-001-x, phase", out)

        argv, out = self.start()
        self.assertEqual(argv[argv.index("--name") + 1], "worker-opus-sample-001-x", out)
        lines = self.index_lines()
        self.assertEqual([(line["unit"], line["project"]) for line in lines], [("sample-001-x", "sample")], lines)

    def test_launcher__a_malformed_ticket_is_still_refused_where_no_ticket_is_accepted(self):
        """TL-2: the Owner's decision — a ticket that is present but malformed is still refused; no ticket launches."""
        self.given_worktree()
        for ticket in ("sample-001-x", "ABC-1/../../../x"):
            with self.subTest(ticket=ticket):
                self.given_run(ticket=ticket, project="sample")
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("run.json", self.refusal(out), out)
                self.assertIn("ticket", self.refusal(out), out)
                self.assertNotIn("command:", out)
        self.given_run(ticket=None, project="sample")
        code, out = self.plan()
        self.assertEqual(code, 0, out)

    def test_launcher__a_ticketless_worker_launch_outside_every_group_needs_run_json_project(self):
        """TL-3: a ticket-less session must still be attributed to its project; with no ticket shape, a no-match
        launch goes on with project null as before."""
        self.given_worktree()
        self.given_session_dir("export-csv")
        # A project that is not a string names no project to any reader, so it counts as none.
        for project in (None, 7, ["sample"]):
            with self.subTest(project=project):
                self.given_run(ticket=None, project=project)
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("run.json.project", self.refusal(out), out)
                self.assertIn("group_regex", self.refusal(out), out)
                self.assertNotIn("command:", out)

        self.given_run(ticket=None, project="sample")
        code, out = self.plan()
        self.assertEqual(code, 0, out)

        self.given_launch_json(dict(LAUNCH_CONFIG, unit=dict(self.unit, ticket_regex=None, ticket_example=None)))
        self.given_run(ticket=None, project=None)
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.run_json()["project"])

    def test_launcher__a_ticketless_session_dir_in_a_group_takes_its_project_from_the_capture(self):
        """TL-4: a ticket-shaped directory name is unchanged — the group capture names the project."""
        self.given_worktree()
        self.given_session_dir("SMPL-482-export-csv")
        self.given_run(ticket=None, project=None)

        self.start()

        self.assertEqual(self.run_json()["project"], "SMPL")

    def test_launcher__planner_brief_takes_no_ticket_under_a_ticket_shape(self):
        """TL-5: --ticket is optional; with none the session dir is <root>/<slug>, and a bare slug in no group
        inherits no intake."""
        (self.runs_root / "SMPL-482-export-csv").mkdir()
        (self.runs_root / "SMPL-482-export-csv/INTAKE.md").write_text("intake\n")
        self.given_project()

        code, out = self.doc_plan("--planner", "brief", "--slug", "import-csv")

        self.assertEqual(code, 0, out)
        self.assertIn("import-csv → %s/import-csv\n" % self.runs_root, out)
        self.assertIn("--name planner-import-csv ", out)
        self.assertIn("intake:    none found", out)

    def test_launcher__a_session_dir_neither_a_slug_nor_ticket_slug_is_still_refused(self):
        """TL-7: a ticket-less name passes exactly the checks a no-regex install's name passes (SI-11)."""
        self.given_worktree()
        self.given_session_dir("Not-A-Unit_x")
        self.given_run(ticket=None, project="sample")

        code, out = self.plan()

        self.assertEqual(code, 1, out)
        self.assertIn("run.json", self.refusal(out), out)
        self.assertIn("'Not-A-Unit_x'", self.refusal(out), out)
        self.assertNotIn("command:", out)


REPO = Path(__file__).resolve().parents[2]
# A model value that closes the JSON string it is written into: enough to show the shape check, no payload.
QUOTED_MODEL = 'claude-x","z":{"a'


class SessionInputTests(LauncherCase):
    """Values a session can write reach a JSON blob, a flag or a printed command only in the shape
    the launcher gives them (BEHAVIORS.md, SI rows)."""

    def refusal(self, out):
        """The launcher's `refusing:` line, or "" when it printed none."""
        return next((line for line in out.splitlines() if line.startswith("refusing:")), "")

    def assert_refused(self, code, out, *words):
        self.assertEqual(code, 1, out)
        for word in words:
            self.assertIn(word, self.refusal(out), out)
        self.assertNotIn("command:", out)

    def test_launcher__a_model_outside_the_model_shape_is_refused_by_the_source_it_came_from(self):
        """SI-1: a model is written into the --settings JSON and passed as --model, so a quote, a space or a leading dash is refused before anything starts, and the refusal names the file or flag that needs editing."""
        self.given_worktree()
        for model in (QUOTED_MODEL, "-opus", "claude-x y"):
            sources = (
                ("flag", {}, ("--model", model)),
                ("brief", {"model": model}, ()),
                ("unit U1", {"unit_fields": ({"model": model},)}, ()),
                ("--subagent-model", {}, ("--subagent-model", model)),
            )
            for source, fields, flags in sources:
                with self.subTest(model=model, source=source):
                    self.given_run(**fields)
                    code, out = self.plan(*flags)
                    self.assert_refused(code, out, "model", source)
        self.given_project(planner=QUOTED_MODEL)
        code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
        self.assert_refused(code, out, "model", "robowright.json")
        self.given_run(model="claude-opus-5-5")
        code, out = self.plan()
        self.assertEqual(code, 0, out)

    def test_launcher__the_settings_blob_is_json_with_exactly_the_intended_keys(self):
        """SI-2: --settings outranks the user's own settings files, so the blob carries effort, the per-model effort, the three env variables and the write scope (WS rows), and nothing else.

        Declared guard for the encoder (bound 1): every value reaching the blob is shape-checked first (SI-1), so a printf builder with the right format would pass this too. It catches a blob that gains, loses or misnames a key."""
        self.given_worktree()
        self.given_run(model="opus", effort="high")
        argv, _ = self.start()
        blob = json.loads(argv[argv.index("--settings") + 1])
        self.assertEqual(set(blob), {"effortLevel", "modelSettings", "env", "permissions", "sandbox"})
        self.assertEqual(blob["effortLevel"], "high")
        self.assertEqual(blob["modelSettings"], {"claude-opus-5-5": {"effortLevel": "high"}})
        self.assertEqual(blob["env"], {"CLAUDE_CODE_STOP_HOOK_BLOCK_CAP": "40", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "85", "CLAUDE_CODE_SUBAGENT_MODEL": "sonnet"})

    def given_resumable(self, session_id):
        """An implementing session with a fresh event log, its run.json naming session_id."""
        (self.run_dir / "events.jsonl").unlink(missing_ok=True)
        self.given_implementing(session_id=session_id)

    def test_launcher__a_session_id_reaches_resume_only_as_a_uuid_and_as_one_argument(self):
        """SI-8: --resume takes an optional value, so a flag-shaped id would be read as the next flag; only a UUID is passed, joined to the flag with `=`."""
        self.given_worktree()
        for session_id in ("--version", "abc"):
            with self.subTest(session_id=session_id):
                self.given_resumable(session_id)
                code, out = self.plan("--resume")
                self.assert_refused(code, out, "session_id")
        self.given_resumable(OLD_ID)
        code, out = self.plan("--resume", "notauuid")
        self.assert_refused(code, out, "--resume")
        code, out = self.plan("--resume")
        self.assertEqual(code, 0, out)
        self.assertIn(" --resume=%s " % OLD_ID, out)

    def test_launcher__tools_is_a_comma_list_of_known_tool_names(self):
        """SI-10: `default` or an unknown name would widen the next session's tool set past the brief's own list, so only known built-in names, comma-joined, are passed."""
        self.given_worktree()
        for tools in ("default", "Bash,Nope", "Bash Read", ["Bash"], ""):
            with self.subTest(tools=tools):
                self.given_run(tools=tools)
                code, out = self.plan()
                self.assert_refused(code, out, "tools")
        self.given_run(tools="Bash,Read")
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn(" --tools Bash,Read ", out)

    def test_launcher__a_worker_whose_run_json_tools_is_null_starts_with_the_lean_tool_list(self):
        """TS-2: null is the default a brief leaves, and the Worker's tool set must stay the lean list wherever the launcher defines it."""
        self.given_worktree()
        self.given_run(tools=None)
        argv, _ = self.start()
        self.assert_lean_tools(argv)

    def test_launcher__a_unit_id_taken_from_the_directory_name_must_be_a_unit_name(self):
        """SI-11: with no ticket, the session dir's name becomes the unit id that names the session and reaches a prompt, and any session can create a directory beside its own."""
        self.given_worktree()
        self.run_dir = self.runs_root / "Not-A-Unit_x"
        self.run_dir.mkdir()
        self.given_run()
        code, out = self.plan()
        self.assert_refused(code, out, "Not-A-Unit_x")
        self.run_dir = self.runs_root / "sample-001-x"
        self.given_run()
        code, out = self.plan()
        self.assertEqual(code, 0, out)

    def test_launcher__the_worktree_hint_quotes_its_branch_and_refuses_one_git_rejects(self):
        """SI-12: the hint is a command the reader pastes, and the branch in it comes from run.json."""
        self.worktree = self.root / "worktrees" / "gone"
        for branch, quoted in (("a;b", "a\\;b"), ("robowright/sample-001-x", "robowright/sample-001-x")):
            with self.subTest(branch=branch):
                self.given_run(unit_fields=({"branch": branch},))
                done = subprocess.run([BASH, str(LAUNCHER), "--run-dir", str(self.run_dir), "--dry-run"], env=self.env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn("git worktree add -b %s " % quoted, done.stderr)
        self.given_run(unit_fields=({"branch": "a..b"},))
        code, out = self.plan()
        self.assert_refused(code, out, "branch")
        self.assertNotIn("git worktree add", out)

    def test_launcher__this_repo_ignores_the_session_marker(self):
        """SI-16: the marker names the session dir the hooks write to, and a committed one would arm them in every clone."""
        # A fresh repo holding only the tracked .gitignore: a clone's info/exclude or the user's global excludes would pass this for any tree.
        clone = self.root / "clone"
        subprocess.run(GIT + ["init", "-q", str(clone)], check=True, capture_output=True)
        (clone / ".gitignore").write_text((REPO / ".gitignore").read_text())
        done = subprocess.run(["git", "-C", str(clone), "-c", "core.excludesFile=/dev/null", "check-ignore", "-q", ".claude/autonomous-run"])
        self.assertEqual(done.returncode, 0)



class WriteScopeTests(LauncherCase):
    """WS rows (BEHAVIORS.md): what each role the launcher starts may write, read from the --settings blob it is handed."""

    def blob(self, argv):
        return json.loads(argv[argv.index("--settings") + 1])

    def git_dir(self, repo):
        """The repository's whole git directory: Claude Code's linked-worktree rule opens it to a Worker's shell (U46)."""
        return [str(Path(os.path.realpath(repo)) / ".git")]

    def edit_rules(self, repo):
        return [f"Edit(/{path}/**)" for path in self.git_dir(repo)]

    def leaves(self, *roots):
        """A leaf deny on each root: every `.git` under it, file or folder, at any depth (U46 bound 3)."""
        return [f"{root}/**/.git" for root in roots]

    def leaf_rules(self, *roots):
        return [rule for leaf in self.leaves(*roots) for rule in (f"Edit(/{leaf})", f"Edit(/{leaf}/**)")]

    def project_configs(self, projects):
        """What Claude Code loads as project settings from a folder (`.claude`, `.mcp.json`): the projects root's own and
        each project folder's, named, and through a wildcard for a folder made later (review 5 F3)."""
        folders = [projects] + sorted(c for c in projects.iterdir() if c.is_dir() and not c.is_symlink() and not c.name.startswith("."))
        named = [str(folder / name) for folder in folders for name in (".claude", ".mcp.json")]
        return named + [str(projects / "**" / ".claude"), str(projects / "**" / ".mcp.json")]

    def config_rules(self, paths):
        return [f"Edit(/{path}/**)" if path.endswith("/.claude") else f"Edit(/{path})" for path in paths]

    def given_second_repo(self, name="dep"):
        dep = self.root / name
        subprocess.run(GIT + ["init", "-q", str(dep)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=dep, check=True, capture_output=True)
        return dep

    def with_config(self, **keys):
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        config.update(keys)
        self.given_launch_json(config)

    def test_launcher__a_worker_is_granted_its_session_folder_and_the_accounting_root_only(self):
        """WS-1: the Worker writes its ledger and run.json (C2, C3) and its unit's accounting records (C6); its worktree is its working directory. Nothing else is granted, so no other session's folder and no part of the projects root."""
        self.given_worktree()
        self.given_run()
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("writes:    %s %s" % (self.run_dir, self.home / "accounting"), out)
        argv, _ = self.start()
        self.assertEqual(self.blob(argv)["permissions"]["additionalDirectories"], [str(self.run_dir), str(self.home / "accounting")])

    def test_launcher__a_worker_is_denied_the_main_clones_git_directory_and_runs_rw_git_outside_the_sandbox(self):
        """WS-2: Claude Code's linked-worktree rule opens the main clone's .git to the shell but for config and hooks; the
        index, refs and info/attributes are as dangerous. The Worker stages and commits through rw-git instead."""
        self.given_worktree()
        self.given_run()
        blob = self.blob(self.start()[0])
        leaves = self.leaves(self.worktree, self.run_dir, self.home / "accounting")
        self.assertEqual(blob["sandbox"], {"filesystem": {"denyWrite": self.git_dir(self.root / "repo") + leaves},
                                           "excludedCommands": ["rw-git *"]})
        self.assertEqual(blob["permissions"]["deny"], self.edit_rules(self.root / "repo")
                         + self.leaf_rules(self.worktree, self.run_dir, self.home / "accounting"))
        self.assertEqual(blob["permissions"].get("allow"), ["Bash(rw-git *)"])

    def test_launcher__a_lock_is_granted_as_its_lock_directory_only(self):
        """WS-3: a Worker takes each lock run.json names at <sessions root>/.<name>-lock (C7); granting the sessions root would hand it every other session's folder."""
        self.given_worktree()
        self.given_run(locks=["sim"])
        grants = self.blob(self.start()[0])["permissions"]["additionalDirectories"]
        self.assertIn(str(self.runs_root / ".sim-lock"), grants)
        self.assertNotIn(str(self.runs_root), grants)

    def test_launcher__the_launcher_makes_a_dependency_checkout_and_grants_no_admin_dir(self):
        """WS-4: `git worktree add` for a depends_on checkout writes the dependency repo's admin dir (C8), whose name git picks, so no grant can name it; the launcher makes the checkout on the Owner's side. run.json is session-written: the path must be a repository launch.json lists, the session one path segment, the ref a commit id, and `deps` no link."""
        self.given_worktree()
        dep = self.given_second_repo()
        self.given_owner_repos(self.root / "repo", dep)
        ref = subprocess.run(["git", "-C", str(dep), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        entry = {"session": "sample-000-dep", "repo": "dep", "path": str(dep), "ref": ref, "build_output": ""}
        self.given_run(depends_on=[entry])
        checkout = self.run_dir / "deps" / "sample-000-dep"
        self.assertEqual(self.plan()[0], 0)
        self.assertFalse(checkout.exists())
        blob = self.blob(self.start()[0])
        head = subprocess.run(["git", "-C", str(checkout), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(head, ref)
        self.assertEqual(blob["permissions"]["additionalDirectories"], [str(self.run_dir), str(self.home / "accounting")])
        for path in self.git_dir(dep):
            self.assertIn(path, blob["sandbox"]["filesystem"]["denyWrite"])
        # The checkout is a worktree inside the session folder: every role's next launch must still be granted.
        for args in (["worker", str(self.run_dir), str(self.worktree)], ["document"]):
            done = subprocess.run([sys.executable, str(SCRIPTS / "role_grants.py"), *args], env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
        stray = self.given_second_repo("stray")
        for bad in (dict(entry, path=str(stray)), dict(entry, session="a/b"), dict(entry, ref="--orphan")):
            with self.subTest(entry=bad):
                self.given_run(depends_on=[bad])
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("depends_on", out)
                self.assertNotIn("command:", out)
        shutil.rmtree(self.run_dir / "deps")
        # Without the stale admin entry git would make the checkout, so only the link check can refuse it.
        subprocess.run(["git", "-C", str(dep), "worktree", "prune"], check=True)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (self.run_dir / "deps").symlink_to(elsewhere)
        self.given_run(depends_on=[entry])
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn("deps is a link", out)
        self.assertEqual(list(elsewhere.iterdir()), [])
        (self.run_dir / "deps").unlink()
        (self.run_dir / "deps").mkdir()
        (self.run_dir / "deps" / "sample-000-dep").symlink_to(elsewhere)
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn("sample-000-dep is a link", out)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_launcher__no_grant_reaches_a_configured_repo_or_the_home_directory(self):
        """WS-5: a grant at or above the clone's working tree hands the session the code the Owner runs unsandboxed; one at the home directory hands it everything."""
        self.given_worktree()
        self.given_run()
        for root in (str(self.root / "repo"), "~/"):
            with self.subTest(accounting_root=root):
                self.with_config(accounting_root=root)
                code, out = self.plan()
                self.assertEqual(code, 1, out)
                self.assertIn("accounting root", out)
                self.assertNotIn("command:", out)

    def test_launcher__the_environment_never_moves_a_grant(self):
        """WS-6: a Lead that runs the launcher sets its environment, so a grant read from it would let a session widen the next one's."""
        self.given_worktree()
        self.given_run()
        self.env["ROBOWRIGHT_ACCOUNTING_ROOT"] = str(self.root)
        argv, _ = self.start()
        self.assertEqual(self.blob(argv)["permissions"]["additionalDirectories"], [str(self.run_dir), str(self.home / "accounting")])

    def test_launcher__a_planner_and_an_explainer_are_granted_the_projects_and_sessions_roots(self):
        """WS-7: a Planner writes briefs into new session folders and the plan into project folders (C12-C14), an Explainer the owner brief and report (C15)."""
        self.given_worktree()
        projects = self.root / "projects"
        projects.mkdir()
        self.with_config(projects_root=str(projects))
        self.given_project()
        for flags in (("--planner", "brief", "--slug", "sample-003-z"), ("--explainer", "report")):
            with self.subTest(flags=flags):
                code, out = self.doc_start(*flags)
                self.assertEqual(code, 0, out)
                blob = self.blob(self.stub_calls.read_text().splitlines())
                self.assertEqual(blob["permissions"]["additionalDirectories"], [str(projects), str(self.runs_root)])
                configs = self.project_configs(projects)
                self.assertEqual(blob["sandbox"], {"filesystem": {"denyWrite": self.git_dir(self.root / "repo") + configs
                                                                  + self.leaves(projects, self.runs_root)}})
                self.assertEqual(blob["permissions"]["deny"], self.edit_rules(self.root / "repo") + self.config_rules(configs)
                                 + self.leaf_rules(projects, self.runs_root))
                self.assertNotIn("allow", blob["permissions"])

    def test_launcher__a_document_role_whose_projects_root_holds_a_configured_repo_is_refused(self):
        """WS-8: a blanket grant over the clones' parent as the projects root is what this unit removes. The root here is the repo itself, which holds no other protected path, so only the repository check can refuse it."""
        self.given_worktree()
        self.with_config(projects_root=str(self.root / "repo"))
        self.given_project()
        code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
        self.assertEqual(code, 1, out)
        self.assertIn("projects root", out)
        self.assertIn("the repository", out)
        self.assertNotIn("command:", out)

    def test_launcher__the_launcher_adds_the_marker_to_the_repos_info_exclude(self):
        """WS-9: the Worker's preflight used to add it (C5), and WS-2 now denies it .git/info."""
        self.given_worktree(ignore_claude=False)
        self.given_run()
        self.start()
        self.assertIn(".claude/autonomous-run", (self.root / "repo/.git/info/exclude").read_text().splitlines())
        done = subprocess.run(["git", "-C", str(self.worktree), "check-ignore", "-q", ".claude/autonomous-run"])
        self.assertEqual(done.returncode, 0)

    def test_launcher__the_exclude_line_is_never_written_through_a_link(self):
        """WS-16: the main clone's .git is open to a Worker's shell but for config and hooks, so it can put a link at info before the next launch."""
        self.given_worktree(ignore_claude=False)
        self.given_run()
        info = self.root / "repo/.git/info"
        elsewhere = self.root / "elsewhere"
        info.rename(elsewhere)
        info.symlink_to(elsewhere)
        before = (elsewhere / "exclude").read_text()
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn("info is a symlink", out)
        self.assertEqual((elsewhere / "exclude").read_text(), before)

    def test_launcher__no_root_grant_or_working_directory_has_a_link_at_or_above_it(self):
        """WS-10: a role granted a root can put a link in it, and a later role granted a path through that link would write the link's target. Following links safely is hard to get right, so none is followed: a link at any prefix is refused, the Owner's own included."""
        self.given_worktree()
        self.given_run(locks=["sim"])
        projects = self.root / "projects"
        projects.mkdir()
        self.with_config(projects_root=str(projects))
        self.given_project()
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())

        def linked(name, target_name=None):
            target = self.root / (target_name or name + "-real")
            target.mkdir(parents=True, exist_ok=True)
            link = self.root / name
            link.symlink_to(target)
            return link, target

        at, _ = linked("at")
        above, above_real = linked("above")
        (projects / "inside").symlink_to(above_real)
        for name in ("projects", "sessions", "accounting", "p"):
            (above_real / name).mkdir()
        (above_real / "p" / "PROJECT.md").write_text("# plan\n")
        (at.resolve() / "PROJECT.md").write_text("# plan\n")
        sessions = str(self.home / "sessions")
        layouts = [
            # (what, launch.json keys, run, the path named, the link named)
            ("the projects root a link", dict(projects_root=str(at)), "doc", str(at), str(at)),
            ("the projects root below a link", dict(projects_root=str(above / "projects")), "doc", str(above / "projects"), str(above)),
            ("the sessions root a link", dict(sessions_root=str(at)), "doc", str(at), str(at)),
            ("the sessions root below a link", dict(sessions_root=str(above / "sessions")), "doc", str(above / "sessions"), str(above)),
            ("the sessions root below a link in the projects root", dict(sessions_root=str(projects / "inside" / "sessions")), "doc",
             str(projects / "inside" / "sessions"), str(projects / "inside")),
            ("the accounting root a link", dict(accounting_root=str(at)), "worker", str(at), str(at)),
            ("the accounting root below a link", dict(accounting_root=str(above / "accounting")), "worker", str(above / "accounting"), str(above)),
            ("the accounting root below a link in the projects root", dict(accounting_root=str(projects / "inside" / "accounting")), "worker",
             str(projects / "inside" / "accounting"), str(projects / "inside")),
            ("a lock directory a link", {}, "lock", sessions + "/.sim-lock", sessions + "/.sim-lock"),
            ("the working directory a link in the projects root", {}, projects / "inside" / "p", str(projects / "inside" / "p"), str(projects / "inside")),
            ("the working directory a link", {}, at, str(at), str(at)),
            ("the working directory below a link", {}, above / "p", str(above / "p"), str(above)),
        ]
        for what, keys, run, path, link in layouts:
            with self.subTest(what):
                self.given_launch_json(dict(config, **keys))
                lock = Path(sessions) / ".sim-lock"
                if run == "lock":
                    lock.symlink_to(above_real)
                if run == "worker" or run == "lock":
                    code, out = self.plan()
                elif run == "doc":
                    code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
                else:
                    self.project = run
                    code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
                if lock.is_symlink():
                    lock.unlink()
                self.assertEqual(code, 1, out)
                self.assertIn(path, out)
                self.assertIn(link + " is a link", out)
                self.assertIn("real path", out)
                self.assertNotIn("command:", out)

    def test_launcher__no_root_grant_or_working_directory_holds_a_dot_or_dot_dot(self):
        """WS-18: `..` after a link took the kernel to one directory and the check to another (review 4 F1); with neither `.` nor `..` in a path, its spelling is the directory it names."""
        self.given_worktree()
        self.given_run()
        projects = self.root / "projects"
        (projects / "a").mkdir(parents=True)
        (projects / "p").mkdir()
        (projects / "p" / "PROJECT.md").write_text("# plan\n")
        self.with_config(projects_root=str(projects))
        self.given_project()
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        layouts = [
            ("the projects root with `.`", dict(projects_root=str(self.root) + "/./projects"), "doc", "`.`"),
            ("the projects root with `..`", dict(projects_root=str(projects) + "/a/.."), "doc", "`..`"),
            ("the sessions root with `.`", dict(sessions_root="~/./sessions"), "doc", "`.`"),
            ("the sessions root with `..`", dict(sessions_root="~/x/../sessions"), "doc", "`..`"),
            ("the accounting root with `.`", dict(accounting_root="~/./accounting"), "worker", "`.`"),
            ("the accounting root with `..`", dict(accounting_root="~/x/../accounting"), "worker", "`..`"),
            ("the working directory with `..`", {}, Path(str(projects) + "/a/../p"), "`..`"),
        ]
        for what, keys, run, component in layouts:
            with self.subTest(what):
                self.given_launch_json(dict(config, **keys))
                if run == "worker":
                    code, out = self.plan()
                else:
                    if run != "doc":
                        self.project = run
                    code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
                self.assertEqual(code, 1, out)
                self.assertIn("holds a %s component" % component, out)
                self.assertNotIn("command:", out)

    def test_launcher__a_protected_path_spelled_in_another_case_is_still_matched(self):
        """WS-19: the volume takes a name in any letter case as the same directory, and the home directory is spelled by
        $HOME, which no check holds to the disk's spelling; so protected paths compare by device and inode."""
        upper = str(self.home).swapcase()
        if not os.path.exists(upper) or not os.path.samefile(upper, self.home):
            self.skipTest("a case-sensitive volume names another directory, or none, by another case")
        self.given_worktree()
        self.given_project()
        # Every root spelled as on disk, so only the home directory's own spelling differs.
        self.with_config(projects_root=str(self.home), sessions_root=str(self.runs_root))
        env = dict(self.env, HOME=upper)
        done = subprocess.run([BASH, str(LAUNCHER), "--planner", "brief", "--slug", "sample-003-z", "--project",
                               str(self.project), "--dry-run"], env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("at or above the home directory", done.stdout + done.stderr)
        self.assertNotIn("command:", done.stdout)

    def test_launcher__a_root_project_or_repository_spelled_other_than_on_disk_is_refused(self):
        """WS-20: a grant or a deny is a string the sandbox matches; one spelled in another letter case or Unicode form
        than the disk's names the directory for the kernel but may not match the path git, the kernel and the sandbox
        report (review 5 F4), and the launcher compares the working directory it starts in by that spelling (F1)."""
        if not os.path.exists(str(self.root).swapcase()):
            self.skipTest("a case-sensitive volume names another directory, or none, by another case")
        self.given_worktree()
        projects = self.root / "projects"
        projects.mkdir()
        nfc = self.root / unicodedata.normalize("NFC", "caf\u00e9")
        nfc.mkdir()
        self.given_project()
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        repo = str(self.root / "repo")
        cases = [("the projects root in another case", dict(projects_root=str(self.root / "PROJECTS")), None, "PROJECTS", "projects"),
                 ("the sessions root in the other Unicode form", dict(sessions_root=unicodedata.normalize("NFD", str(nfc))), None,
                  unicodedata.normalize("NFD", "caf\u00e9"), unicodedata.normalize("NFC", "caf\u00e9")),
                 ("a repository in another case", dict(repos=[repo[:-4] + "REPO"]), None, "REPO", "repo"),
                 ("the --project in another case", {}, self.root / "PROJECT", "PROJECT", "project")]
        for what, keys, project, spelled, on_disk in cases:
            with self.subTest(what):
                self.given_launch_json(dict(dict(config, projects_root=str(projects)), **keys))
                if project is not None:
                    self.project = project
                code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
                self.assertEqual(code, 1, out)
                self.assertIn("spelled %s" % spelled, out)
                self.assertIn("names it %s" % on_disk, out)
                self.assertNotIn("command:", out)

    def given_python_swapping(self, swapped, target, to_link, when, at):
        """A `python3` on PATH that, `when` ("before" or "after") the launcher's first call naming `at`, turns the link
        `swapped` into a directory holding a PROJECT.md, or with `to_link` moves the directory aside and puts a link to
        `target` there. The race a role granted the projects root can run, made certain."""
        shim = self.root / "shim"
        shim.mkdir()
        flag = self.root / "swapped"
        swap = ('mv "$P" "$P.checked" && ln -s "%s" "$P"' % target if to_link
                else 'rm "$P" && mkdir "$P" && printf "# plan\\n" > "$P/PROJECT.md"')
        (shim / "python3").write_text(
            '#!/bin/bash\nP="%s"\nfirst=; case "$*" in *%s*) [ -e "%s" ] || { first=1; touch "%s"; } ;; esac\n'
            '[ -z "$first" ] || [ "%s" != before ] || { %s; }\n"%s" "$@"; code=$?\n'
            '[ -z "$first" ] || [ "%s" != after ] || { %s; }\nexit $code\n'
            % (swapped, at.replace(" ", "\\ "), flag, flag, when, swap, sys.executable, when, swap))
        (shim / "python3").chmod(0o755)
        return dict(self.env, PATH=f"{shim}:{self.env['PATH']}")

    def test_launcher__a_project_swapped_for_a_link_around_the_check_never_starts_there(self):
        """WS-21: a role granted the projects root can swap a folder in it for a link while the launcher runs (review 4
        F1, review 5 F1). The launcher checks the project as spelled before anything reads it, and starts only in the
        directory it checked, so neither the session's working directory nor its ledger lands in the repository. A swap
        of the project folder itself after the check is refused by the ledger's own write; one a level up is not, and
        one after the start finds the ledger written from inside the directory the session started in."""
        self.given_worktree()
        repo = self.root / "repo"
        projects = self.root / "projects"
        projects.mkdir()
        for inside in (repo / "sub", repo / "p"):
            inside.mkdir()
            (inside / "PROJECT.md").write_text("# plan\n")
        self.with_config(projects_root=str(projects))
        # (what, when, at which call, the folder swapped, the link's target, the --project)
        cases = [("before the check", "before", "role_grants.py document", projects / "p", repo / "sub", projects / "p"),
                 ("after the check", "after", "role_grants.py document", projects / "a", repo, projects / "a" / "p"),
                 ("after the start", "before", "session_write.py append", projects / "b", repo, projects / "b" / "p")]
        started = {"before the check": True, "after the check": False, "after the start": True}
        for what, when, at, swapped, target, project in cases:
            with self.subTest(what):
                shutil.rmtree(self.root / "shim", ignore_errors=True)
                (self.root / "swapped").unlink(missing_ok=True)
                for inside in (repo / "sub", repo / "p"):
                    (inside / "DECISIONS.md").unlink(missing_ok=True)
                if what == "before the check":
                    swapped.symlink_to(target)
                else:
                    project.mkdir(parents=True)
                    (project / "PROJECT.md").write_text("# plan\n")
                env = self.given_python_swapping(swapped, target, what != "before the check", when, at)
                pwd = self.root / "pwd.txt"
                pwd.write_text("")
                self.set_stub('pwd -P >> "%s"\necho "backgrounded · bbbb2222 · explainer"' % pwd)
                done = subprocess.run([BASH, str(LAUNCHER), "--explainer", "report", "--project", str(project), "--yes"],
                                      env=env, capture_output=True, text=True)
                out = done.stdout + done.stderr
                self.assertEqual([d for d in (repo / "sub", repo / "p") if (d / "DECISIONS.md").exists()], [], out)
                self.assertNotIn(str(repo), pwd.read_text(), out)
                if started[what]:
                    self.assertEqual(done.returncode, 0, out)
                    self.assertEqual(pwd.read_text().splitlines(), [str(project)], out)
                    if what == "after the start":
                        self.assertTrue((Path(str(swapped) + ".checked") / "p" / "DECISIONS.md").exists(), out)
                else:
                    self.assertEqual(done.returncode, 1, out)
                    self.assertIn("changed after it was checked", out)
                    self.assertEqual(pwd.read_text(), "", out)

    def test_launcher__a_pasted_hand_off_starts_only_in_the_directory_checked(self):
        """WS-25: in paste mode, the default, the Owner runs the hand-off line any time later; a role granted the projects
        root can swap a folder above the project for a link first, and a bare `cd` would start the session in the
        repository (review 6 F1). The line compares the shell's `pwd -P` with the path checked before it starts; the
        folder's space shows the compare quotes it (review 7 F2). The hand-off's own ledger line is written from inside
        the checked directory, so a swap just before it lands nowhere else (review 7 F1)."""
        self.given_worktree()
        repo = self.root / "repo"
        (repo / "p").mkdir()
        (repo / "p/PROJECT.md").write_text("# plan\n")
        projects = self.root / "projects"
        project = projects / "a b" / "p"
        project.mkdir(parents=True)
        (project / "PROJECT.md").write_text("# plan\n")
        self.with_config(projects_root=str(projects), launch="paste")
        done = subprocess.run([BASH, str(LAUNCHER), "--explainer", "report", "--project", str(project), "--yes"],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        line = re.search(r"^paste this yourself:\s*(cd .*)$", done.stdout, re.M).group(1)
        pwd = self.root / "pwd.txt"
        self.set_stub('pwd -P >> "%s"' % pwd)
        for what, swapped in (("after a swap", True), ("as checked", False)):
            with self.subTest(what):
                pwd.write_text("")
                if swapped:
                    (projects / "a b").rename(projects / "a.checked")
                    (projects / "a b").symlink_to(repo)
                ran = subprocess.run([BASH, "-c", line], env=self.env, cwd=self.root, capture_output=True, text=True)
                if swapped:
                    (projects / "a b").unlink()
                    (projects / "a.checked").rename(projects / "a b")
                    self.assertNotEqual(ran.returncode, 0, ran.stdout + ran.stderr)
                    self.assertEqual(pwd.read_text(), "")
                else:
                    self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
                    self.assertEqual(pwd.read_text().splitlines(), [str(project)])
        with self.subTest("a swap at the hand-off's ledger line"):
            (project / "DECISIONS.md").unlink()
            env = self.given_python_swapping(projects / "a b", repo, True, "before", "session_write.py append")
            done = subprocess.run([BASH, str(LAUNCHER), "--explainer", "report", "--project", str(project), "--yes"],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertFalse((repo / "p/DECISIONS.md").exists(), done.stdout + done.stderr)
            self.assertIn("hand-off via", (projects / "a b.checked/p/DECISIONS.md").read_text())

    def test_launcher__a_document_role_cannot_write_a_projects_claude_settings(self):
        """WS-22: Claude Code loads a folder's `.claude` settings and `.mcp.json` for a session started there, and runs
        their hooks and servers outside the sandbox; a Planner granted the projects root could plant them for the next
        session in another project, or for the Lead in the root (review 5 F3). The sandbox protects only the working
        directory's own and those above it."""
        self.given_worktree()
        projects = self.root / "projects"
        for folder in ("p1", "p2"):
            (projects / folder).mkdir(parents=True)
            (projects / folder / "PROJECT.md").write_text("# plan\n")
        self.with_config(projects_root=str(projects))
        self.project = projects / "p1"
        code, out = self.doc_start("--planner", "brief", "--slug", "sample-003-z")
        self.assertEqual(code, 0, out)
        blob = self.blob(self.stub_calls.read_text().splitlines())
        denied, rules = blob["sandbox"]["filesystem"]["denyWrite"], blob["permissions"]["deny"]
        for path in (projects / ".claude", projects / ".mcp.json", projects / "p2/.claude", projects / "p2/.mcp.json",
                     projects / "**/.claude", projects / "**/.mcp.json"):
            with self.subTest(path=str(path)):
                self.assertIn(str(path), denied)
                self.assertIn(f"Edit(/{path}/**)" if path.name == ".claude" else f"Edit(/{path})", rules)
        self.assertEqual(blob["permissions"]["additionalDirectories"], [str(projects), str(self.runs_root)])

    def test_launcher__a_grant_above_a_link_in_a_repositorys_spelling_is_refused(self):
        """WS-23: `repos` may name a clone through the Owner's own link; a role granted the directory holding that link
        could point it at another clone, and the denies and the allowlist would follow the new target."""
        self.given_worktree()
        links = self.root / "links"
        links.mkdir()
        (links / "repo").symlink_to(self.root / "repo")
        self.with_config(repos=[str(links / "repo")], projects_root=str(links))
        self.given_project()
        code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
        self.assertEqual(code, 1, out)
        self.assertIn("at or above the repository %s" % (links / "repo"), out)
        self.assertNotIn("command:", out)

    def test_launcher__role_grants_holds_a_workers_session_folder_itself(self):
        """WS-24: the launcher resolves the session folder before it asks, but role_grants.py is a tool of its own; a
        folder that is a link, or a directory elsewhere that only shares a session folder's name, would be granted."""
        self.given_worktree()
        self.given_run()
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        linked = elsewhere / "sample-009-q"
        shutil.copytree(self.run_dir, linked)
        (self.runs_root / "sample-009-q").symlink_to(linked)
        namesake = elsewhere / self.run_dir.name
        shutil.copytree(self.run_dir, namesake)
        for what, folder, named in (("a session folder that is a link", self.runs_root / "sample-009-q", "is a link"),
                                    ("a namesake outside the sessions root", namesake, "is not a session folder")):
            with self.subTest(what):
                done = subprocess.run([sys.executable, str(SCRIPTS / "role_grants.py"), "worker", str(folder), str(self.worktree)],
                                      env=self.env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn(named, done.stderr)
                self.assertEqual(done.stdout, "")

    def test_launcher__a_document_role_with_no_well_formed_repos_is_refused(self):
        """WS-11: with `repos` missing or malformed nothing is denied, and the projects root could hold every clone unchecked."""
        self.given_worktree()
        projects = self.root / "projects"
        projects.mkdir()
        self.given_project()
        for repos in (None, ["relative/path"]):
            with self.subTest(repos=repos):
                config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
                config["projects_root"] = str(projects)
                config.pop("repos", None)
                if repos is not None:
                    config["repos"] = repos
                (self.home / ".claude/robowright/launch.json").write_text(json.dumps(config))
                code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
                self.assertEqual(code, 1, out)
                self.assertIn("repos", out)
                self.assertNotIn("command:", out)

    def test_launcher__no_grant_reaches_the_launchers_clone_or_launch_jsons_real_directory(self):
        """WS-12: the clone is the installed skills and the launcher itself; launch.json is the trust root, and where it is a link into another directory its real directory is what a session must not write."""
        self.given_worktree()
        self.given_project()
        with self.subTest(projects_root="the launcher's clone"):
            self.with_config(projects_root=str(REPO))
            code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
            self.assertEqual(code, 1, out)
            self.assertIn("the launcher's own clone", out)
        linked_config = self.root / "linked-config"
        (linked_config / "robowright").mkdir(parents=True)
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        config["projects_root"] = str(linked_config)
        (linked_config / "robowright/launch.json").write_text(json.dumps(config))
        (self.home / ".claude/robowright/launch.json").unlink()
        (self.home / ".claude/robowright/launch.json").symlink_to(linked_config / "robowright/launch.json")
        with self.subTest(projects_root="above launch.json's real file"):
            code, out = self.doc_plan("--planner", "brief", "--slug", "sample-003-z")
            self.assertEqual(code, 1, out)
            self.assertIn("launch.json's real directory", out)
            self.assertNotIn("command:", out)

    def test_launcher__a_planted_commondir_is_refused_and_denied(self):
        """WS-17: a commondir file in the main clone's .git makes git read another directory's config and hooks, so the denies would move with it; the shell may write the rest of that .git."""
        self.given_worktree()
        self.given_run()
        blob = self.blob(self.start()[0])
        self.assertIn(str(Path(os.path.realpath(self.root / "repo")) / ".git"), blob["sandbox"]["filesystem"]["denyWrite"])
        planted = self.root / "planted"
        planted.mkdir()
        (self.root / "repo/.git/commondir").write_text(str(planted) + "\n")
        done = subprocess.run([sys.executable, str(SCRIPTS / "role_grants.py"), "document"], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn("commondir", done.stderr)

    def test_launcher__git_environment_never_moves_a_deny(self):
        """WS-13: GIT_DIR or GIT_COMMON_DIR in the environment role_grants.py runs in would make its git calls name another repository's files, and the real ones would go undenied."""
        self.given_worktree()
        other = self.given_second_repo("other")
        env = dict(self.env, GIT_DIR=str(other / ".git"), GIT_COMMON_DIR=str(other / ".git"))
        done = subprocess.run([sys.executable, str(SCRIPTS / "role_grants.py"), "document"], env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        denied = json.loads(done.stdout)["sandbox"]["filesystem"]["denyWrite"]
        self.assertEqual(denied[:1], self.git_dir(self.root / "repo"))
        self.assertNotIn(str(Path(os.path.realpath(other)) / ".git"), denied)

    def test_launcher__a_document_roles_working_directory_is_held_to_the_same_rule(self):
        """WS-14: the working directory is a write grant; a --project that holds a configured repository would grant it. The folder here holds that repository and not the home directory, so only the repository check can refuse it."""
        self.given_worktree()
        outer = self.root / "outer"
        outer.mkdir()
        inner = self.given_second_repo("outer/inner")
        self.with_config(repos=[str(self.root / "repo"), str(inner)])
        (outer / "PROJECT.md").write_text("# plan\n")
        done = subprocess.run([BASH, str(LAUNCHER), "--planner", "brief", "--slug", "sample-003-z", "--project", str(outer), "--dry-run"],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("working directory", done.stdout + done.stderr)
        self.assertIn("the repository", done.stdout + done.stderr)
        self.assertNotIn("command:", done.stdout)

    def test_launcher__a_document_roles_working_directory_inside_a_clone_or_worktree_is_refused(self):
        """WS-15: a folder holding a PROJECT.md inside a clone or a Worker's worktree (the launcher's own clone ships one), configured or not, would make that checkout the role's working directory, and so writable. A projects root that is itself a git repository is the Owner's own and starts."""
        self.given_worktree()
        projects = self.root / "projects"
        projects.mkdir()
        self.with_config(projects_root=str(projects))
        places = {"a configured repository": self.root / "repo" / "sub",
                  "a worktree": self.worktree / "sub",
                  "a clone launch.json does not list": self.given_second_repo("loose") / "sub",
                  "the launcher's own clone": REPO / "skills/one-off/templates"}
        for what, folder in places.items():
            with self.subTest(project=what):
                folder.mkdir(exist_ok=True)
                if not (folder / "PROJECT.md").exists():
                    (folder / "PROJECT.md").write_text("# plan\n")
                done = subprocess.run([BASH, str(LAUNCHER), "--planner", "brief", "--slug", "sample-003-z", "--project", str(folder), "--dry-run"],
                                      env=self.env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn("working directory", done.stdout + done.stderr)
                self.assertIn("inside", done.stdout + done.stderr)
                self.assertNotIn("command:", done.stdout)
        with self.subTest(project="in a projects root that is a git repository"):
            subprocess.run(GIT + ["init", "-q", str(projects)], check=True, capture_output=True)
            (projects / "plan").mkdir()
            (projects / "plan" / "PROJECT.md").write_text("# plan\n")
            done = subprocess.run([BASH, str(LAUNCHER), "--planner", "brief", "--slug", "sample-003-z", "--project", str(projects / "plan"), "--dry-run"],
                                  env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        with self.subTest(project="under a home directory that is a git repository"):
            shutil.rmtree(projects / ".git")
            subprocess.run(GIT + ["init", "-q", str(self.home)], check=True, capture_output=True)
            done = subprocess.run([BASH, str(LAUNCHER), "--planner", "brief", "--slug", "sample-003-z", "--project", str(projects / "plan"), "--dry-run"],
                                  env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)



SLUG = "sample-001-x"
BRANCH = "robowright/" + SLUG


class WorktreeCreationTests(LauncherCase):
    """WT rows (BEHAVIORS.md): a sandboxed Lead cannot write a repository's git directory, so the launcher creates a
    Worker's missing worktree on the Owner's side, from run.json values held to the hook's convention first."""

    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        subprocess.run(GIT + ["init", "-q", str(self.repo)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "base"], cwd=self.repo, check=True, capture_output=True)
        self.base = self.rev(self.repo, "HEAD")
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "after the base"], cwd=self.repo, check=True, capture_output=True)
        self.worktree = self.repo / ".worktrees" / SLUG
        self.log = self.given_recording_git()

    def rev(self, where, ref):
        return subprocess.run(["git", "-C", str(where), "rev-parse", ref], check=True, capture_output=True, text=True).stdout.strip()

    def given_briefed(self, worktree=None, branch=BRANCH, base=None, **fields):
        unit = {} if branch is None else {"branch": branch}
        self.given_run(worktree=str(worktree or self.worktree), base_sha=self.base if base is None else base,
                       unit_fields=(unit,), **fields)
        self.log.write_text("")

    def worktree_adds(self):
        return [c for c in git_calls(self.log) if "worktree" in c and "add" in c[c.index("worktree"):]]

    def repository_calls(self):
        """Every git call but those a refusal's hint may run (hint_call)."""
        return [c for c in git_calls(self.log) if not hint_call(c)]

    def assert_refused_before_git(self, code, out, named, path=None):
        self.assertEqual(code, 1, out)
        self.assertIn(named, out)
        self.assertFalse((path or self.worktree).exists())
        self.assertEqual(self.repository_calls(), [])
        self.assertNotIn("command:", out)

    def test_launcher__at_preflight_a_missing_worktree_on_the_convention_is_created_from_the_base(self):
        """WT-1: the Lead's sandbox cannot run `git worktree add` (review 3 F3), so the launch does it, with `-b` from base_sha while the branch does not exist yet; the dry run only says so."""
        self.given_briefed()
        code, out = self.plan()
        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.base), out)
        self.assertFalse(self.worktree.exists())
        self.assertEqual(self.worktree_adds(), [])
        argv, out = self.start()
        self.assertTrue(argv, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.base)
        branch = subprocess.run(["git", "-C", str(self.worktree), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True)
        self.assertEqual(branch.stdout.strip(), BRANCH)
        add = self.worktree_adds()
        self.assertEqual(len(add), 1, add)
        self.assertEqual(add[0][add[0].index("add"):], ["add", "--no-checkout", "-b", BRANCH, "--end-of-options", str(self.worktree), self.base])

    def test_launcher__a_hook_only_the_new_worktree_reads_does_not_run_as_it_is_checked_out(self):
        """WT-13: a config hook included only on the session's branch (`includeIf onbranch:robowright/**`), on
        post-index-change: the launch makes the worktree with the base's files, and the hook never runs — the checkout
        `worktree add` runs reads the new worktree's config, not the main clone's (gate F5)."""
        (self.repo / "notes.txt").write_text("base notes\n")
        subprocess.run(GIT + ["add", "notes.txt"], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "-m", "notes"], cwd=self.repo, check=True, capture_output=True)
        base = self.rev(self.repo, "HEAD")
        markers = self.root / "markers"
        markers.mkdir()
        program = self.root / "hook-pic"
        program.write_text(f"#!/bin/sh\ntouch '{markers / 'pic'}'\n")
        program.chmod(0o755)
        included = self.root / "branch.gitconfig"
        included.write_text(f"[hook \"pic\"]\n\tevent = post-index-change\n\tcommand = {program}\n")
        with open(self.repo / ".git" / "config", "a") as config:
            config.write(f'[includeIf "onbranch:robowright/**"]\n\tpath = {included}\n')
        self.given_briefed(base=base)

        argv, out = self.start()

        self.assertTrue(argv, out)
        self.assertEqual((self.worktree / "notes.txt").read_text(), "base notes\n")
        self.assertEqual(sorted(p.name for p in markers.iterdir()), [])

    def test_launcher__a_repository_with_a_submodule_and_submodule_recurse_still_launches(self):
        """WT-14: a base holding a submodule, `submodule.recurse = true` in the repository's config: the launch makes
        the worktree with the base's files, as `worktree add` alone does — its checkout never recurses (gate F7)."""
        library = self.root / "library"
        library.mkdir()
        subprocess.run(GIT + ["init", "-q"], cwd=library, check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "library"], cwd=library, check=True, capture_output=True)
        (self.repo / "notes.txt").write_text("base notes\n")
        subprocess.run(GIT + ["-c", "protocol.file.allow=always", "submodule", "add", "-q", str(library), "library"],
                       cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["add", "notes.txt"], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "-m", "notes and library"], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["config", "submodule.recurse", "true"], cwd=self.repo, check=True, capture_output=True)
        base = self.rev(self.repo, "HEAD")
        self.given_briefed(base=base)

        argv, out = self.start()

        self.assertTrue(argv, out)
        self.assertEqual((self.worktree / "notes.txt").read_text(), "base notes\n")

    def test_launcher__a_checkout_that_fails_leaves_no_worktree_and_no_branch(self):
        """WT-15: the checkout after `worktree add --no-checkout` fails: the launch refuses, and no worktree is left
        registered, no folder and no branch, so the next launch makes it afresh rather than reusing an empty index
        (adversarial F1)."""
        shim = self.root / "shim"
        shim.mkdir()
        (shim / "git").write_text('#!/bin/sh\ncase " $* " in *" reset --hard "*) exit 1 ;; esac\nexec "%s" "$@"\n'
                                  % (self.root / "bin" / "git"))
        (shim / "git").chmod(0o755)
        self.given_briefed()

        code, out = self.launch("--yes", env=dict(self.env, PATH=f"{shim}:{self.env['PATH']}"))

        self.assertNotEqual(code, 0, out)
        self.assertIn("git could not make the worktree", out)
        listed = subprocess.run(["git", "-C", str(self.repo), "worktree", "list", "--porcelain"], capture_output=True, text=True)
        self.assertNotIn(str(self.worktree), listed.stdout)
        self.assertFalse(self.worktree.exists())
        branch = subprocess.run(["git", "-C", str(self.repo), "branch", "--list", BRANCH], capture_output=True, text=True)
        self.assertEqual(branch.stdout, "")

    def test_launcher__after_preflight_the_existing_branch_is_attached(self):
        """WT-2: once preflight has passed the branch holds the session's commits; a new branch from the base would lose them, and `-b` refuses an existing branch."""
        subprocess.run(GIT + ["branch", BRANCH, self.base], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["worktree", "add", "-q", str(self.root / "scratch"), BRANCH], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "the session's work"], cwd=self.root / "scratch", check=True, capture_output=True)
        work = self.rev(self.root / "scratch", "HEAD")
        subprocess.run(GIT + ["worktree", "remove", str(self.root / "scratch")], cwd=self.repo, check=True, capture_output=True)
        self.given_implementing(worktree=str(self.worktree), base_sha=self.base, unit_fields=({"branch": BRANCH},))
        self.log.write_text("")
        # The state machine allows no plain launch past intake, so that launch makes nothing.
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn("check-op launch said no", out)
        self.assertFalse(self.worktree.exists())
        self.assertEqual(self.worktree_adds(), [])
        argv, out = self.start("--resume", NEW_ID)
        self.assertTrue(argv, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), work)
        add = self.worktree_adds()
        self.assertEqual(add[0][add[0].index("add"):], ["add", "--no-checkout", "--end-of-options", str(self.worktree), BRANCH])

    def test_launcher__a_finished_sessions_worktree_is_never_created(self):
        """WT-3: an accepted or parked session's worktree is torn down on purpose, and its branch is kept, so only the phase
        stops git attaching it again; role_grants.py refuses on its own as well as the launcher, and a phase that is no
        name at all is no later phase to attach in."""
        subprocess.run(GIT + ["branch", BRANCH, self.base], cwd=self.repo, check=True, capture_output=True)
        refused = {"done": "a finished session's worktree is not made", "parked": "a finished session's worktree is not made",
                   7: "is not a phase name"}
        for phase, named in (("done", "phase is done"), ("parked", "the session is finished"), (7, "does not exist")):
            with self.subTest(phase=phase):
                self.given_briefed(phase=phase)
                code, out = self.launch("--yes")
                self.assertEqual(code, 1, out)
                self.assertIn(named, out)
                for step in ("plan", "make"):
                    done = subprocess.run([sys.executable, str(SCRIPTS / "role_grants.py"), "worktree", str(self.run_dir), step],
                                          env=self.env, capture_output=True, text=True)
                    self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                    self.assertIn(refused[phase], done.stderr)
                self.assertFalse(self.worktree.exists())
                self.assertEqual(self.worktree_adds(), [])

    def test_launcher__a_worktree_path_off_the_convention_is_refused(self):
        """WT-4: run.json is session-written; the launcher creates only <repo>/.worktrees/<session dir name>, never a path a session chose."""
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        paths = {"beside the repository": self.root / "worktrees" / SLUG,
                 "another slug": self.repo / ".worktrees" / "sample-002-y",
                 "holding `..`": Path(str(self.repo) + "/.worktrees/../worktrees/" + SLUG),
                 "through a link at .worktrees": self.repo / ".worktrees" / SLUG,
                 "relative": Path("repo/.worktrees/" + SLUG)}
        for what, path in paths.items():
            with self.subTest(what):
                if what == "through a link at .worktrees":
                    (self.repo / ".worktrees").symlink_to(elsewhere)
                self.given_briefed(worktree=path)
                code, out = self.launch("--yes", cwd=self.root)
                self.assertEqual(code, 1, out)
                self.assertIn("%s/.worktrees/%s" % (self.repo, SLUG), out)
                self.assertEqual(self.repository_calls(), [])
                self.assertEqual(list(elsewhere.iterdir()), [])
                self.assertFalse((self.root / "worktrees").exists())
                if what == "through a link at .worktrees":
                    (self.repo / ".worktrees").unlink()
                self.assertFalse(self.worktree.exists())

    def test_launcher__a_run_json_naming_a_missing_worktree_at_the_old_place_is_refused_and_nothing_is_made(self):
        """WT-10: <repo>/.claude/worktrees/<slug> is the desktop app's place; the launcher makes a worktree only at
        <repo>/.worktrees/<slug>, so a missing one named there is refused like any other path off the convention."""
        old_place = self.repo / ".claude" / "worktrees" / SLUG
        self.given_briefed(worktree=old_place)
        self.stub_calls.write_text("")
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn("is not where the launcher makes one", out)
        self.assertEqual(self.worktree_adds(), [])
        self.assertFalse(old_place.exists())
        self.assertEqual(self.stub_calls.read_text(), "")

    def test_launcher__an_existing_worktree_at_the_old_place_is_started_where_it_is(self):
        """WT-16: the launcher starts a Worker in an existing listed worktree under any worktrees/ or .worktrees/ path
        component, the desktop app's <repo>/.claude/worktrees/<slug> included; rw-git then serves it by its own rule.
        A declared guard: it catches this admission narrowed to .worktrees/ only."""
        old_place = self.repo / ".claude" / "worktrees" / SLUG
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", BRANCH, str(old_place), self.base], cwd=self.repo, check=True, capture_output=True)
        self.given_briefed(worktree=old_place)
        argv, out = self.start()
        self.assertTrue(argv, out)
        self.assertEqual(self.worktree_adds(), [])
        self.assertEqual((old_place / ".claude/autonomous-run").read_text().strip(), str(self.run_dir))

    def test_launcher__a_worktree_made_under_dot_worktrees_stays_out_of_the_main_checkouts_status(self):
        """WT-11: accept.sh refuses a dirty main clone, and git lists a nested worktree as untracked."""
        self.given_briefed()
        self.assertTrue(self.start()[0])
        second = self.runs_root / "sample-002-y"
        second.mkdir()
        self.run_dir, saved = second, self.run_dir
        self.given_run(worktree=str(self.repo / ".worktrees" / "sample-002-y"), base_sha=self.base,
                       unit_fields=({"branch": "robowright/sample-002-y"},))
        self.assertTrue(self.start()[0])
        self.run_dir = saved
        exclude = (self.repo / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual(exclude.count("/.worktrees/"), 1, exclude)
        status = subprocess.run(["git", "-C", str(self.repo), "status", "--porcelain"], capture_output=True, text=True)
        self.assertEqual(status.stdout, "")

    def test_launcher__the_exclude_line_is_its_own_line_after_a_last_line_with_no_newline(self):
        """WT-12: appended bare, `/.worktrees/` would merge into the last line and ignore nothing."""
        (self.repo / ".git" / "info" / "exclude").write_text("/sample-local")
        self.given_briefed()

        self.assertTrue(self.start()[0])

        exclude = (self.repo / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual(exclude[:2], ["/sample-local", "/.worktrees/"])
        status = subprocess.run(["git", "-C", str(self.repo), "status", "--porcelain"], capture_output=True, text=True)
        self.assertEqual(status.stdout, "")

    def test_launcher__a_branch_off_the_convention_is_refused(self):
        """WT-5: `units[0].branch` reaches `git worktree add -b`; a value starting `-` would read as an option, and the hook names the branch robowright/<slug>."""
        for branch in ("-b", "other/" + SLUG, BRANCH + "/more", "robowright//" + SLUG, 7, None):
            with self.subTest(branch=branch):
                self.given_briefed(branch=branch)
                code, out = self.launch("--yes")
                self.assert_refused_before_git(code, out, "branch")

    def test_launcher__a_base_that_is_not_a_full_commit_id_of_the_repository_is_refused(self):
        """WT-6: base_sha reaches `git worktree add`; a short id can name another object later, and only a commit gives a
        branch. An annotated tag's own id peels to a commit, so git would take it; the id must be the commit's."""
        tree = self.rev(self.repo, "HEAD^{tree}")
        subprocess.run(GIT + ["tag", "-a", "-m", "a tag", "v1", self.base], cwd=self.repo, check=True, capture_output=True)
        tag = self.rev(self.repo, "refs/tags/v1")
        for base, git_runs in (("abc1234", False), ("g" * 40, False), ("1" * 40, True), (tree, True), (tag, True)):
            with self.subTest(base=base):
                self.given_briefed(base=base)
                code, out = self.launch("--yes")
                self.assertEqual(code, 1, out)
                self.assertIn("base_sha", out)
                self.assertFalse(self.worktree.exists())
                self.assertEqual(self.worktree_adds(), [])
                if not git_runs:
                    self.assertEqual(self.repository_calls(), [])

    def test_launcher__a_repository_launch_json_does_not_trust_gets_no_worktree(self):
        """WT-7: U36's allowlist is the Owner's word on which clones the Owner-side tools run git in."""
        stray = self.root / "stray"
        subprocess.run(GIT + ["init", "-q", str(stray)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=stray, check=True, capture_output=True)
        self.base = self.rev(stray, "HEAD")
        path = stray / ".worktrees" / SLUG
        self.given_briefed(worktree=path)
        code, out = self.launch("--yes")
        self.assert_refused_before_git(code, out, "repos", path)

    def test_launcher__the_new_branch_writes_no_ref_or_reflog_through_a_planted_link(self):
        """WT-9: a Worker's shell writes the shared .git, and `worktree add -b` writes the new branch's ref and appends
        its reflog as the Owner, following a link (found after review 7); a planted link would have the Owner's git
        append to, or create a file in, a place the session chose."""
        owner_file = self.root / "owner.txt"
        owner_dir = self.root / "owner-dir"
        logs = self.repo / ".git/logs/refs/heads"
        refs = self.repo / ".git/refs/heads"
        def reset():
            """No worktree, branch, ref or reflog left by the subtest before: each plant meets a fresh repository."""
            subprocess.run(GIT + ["worktree", "remove", "--force", str(self.worktree)], cwd=self.repo, capture_output=True)
            subprocess.run(GIT + ["branch", "-D", BRANCH], cwd=self.repo, capture_output=True)
            for leftover in (logs / "robowright", refs / "robowright", owner_dir):
                if leftover.is_symlink():
                    leftover.unlink()
                elif leftover.exists():
                    shutil.rmtree(leftover)
        plants = {"a link at the branch's reflog": (logs / BRANCH, owner_file),
                  "a link at the reflog's directory": (logs / "robowright", owner_dir),
                  "a link at the ref's directory": (refs / "robowright", owner_dir)}
        for what, (link, target) in plants.items():
            with self.subTest(what):
                reset()
                owner_file.write_text("the Owner's file\n")
                owner_dir.mkdir(exist_ok=True)
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(target)
                self.given_briefed()
                code, out = self.launch("--yes")
                link.unlink()
                self.assertEqual(code, 1, out)
                self.assertIn(str(link), out)
                self.assertEqual(owner_file.read_text(), "the Owner's file\n")
                self.assertEqual(list(owner_dir.iterdir()), [])
                self.assertEqual(self.worktree_adds(), [])
                self.assertFalse(self.worktree.exists())
        with self.subTest("a reflog directory link planted after the check"):
            reset()
            owner_dir.mkdir()
            shim = self.root / "shim"
            shim.mkdir()
            (shim / "git").write_text(
                '#!/bin/sh\ncase " $* " in *" worktree add "*) [ -e "%s" ] || ln -s "%s" "%s" ;; esac\nexec "%s" "$@"\n'
                % (logs / "robowright", owner_dir, logs / "robowright", self.root / "bin" / "git"))
            (shim / "git").chmod(0o755)
            self.given_briefed()
            code, out = self.launch("--yes", env=dict(self.env, PATH=f"{shim}:{self.env['PATH']}"))
            self.assertEqual(list(owner_dir.iterdir()), [], out)

    def test_launcher__git_environment_never_moves_the_worktree_made(self):
        """WT-8: the Lead's environment reaches the launcher; GIT_DIR there would point every git call at another
        repository, and the base would be looked up and the branch made in it. The launch itself then stops at
        owner_git's worktree listing, which reads the same environment: that refusal is U36's and fails closed."""
        other = self.root / "other"
        subprocess.run(GIT + ["init", "-q", str(other)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=other, check=True, capture_output=True)
        self.given_briefed()
        env = dict(self.env, GIT_DIR=str(other / ".git"), GIT_COMMON_DIR=str(other / ".git"), GIT_WORK_TREE=str(other))
        _, out = self.launch("--yes", env=env)
        self.assertIn("worktree:  made", out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.base)
        self.assertEqual(self.rev(self.repo, BRANCH), self.base)
        branches = subprocess.run(["git", "-C", str(other), "branch", "--list", BRANCH], capture_output=True, text=True)
        self.assertEqual(branches.stdout, "")


OWNER_TEXT = "the Owner's file\n"


class SessionWriteTests(LauncherCase):
    """SW-9 to SW-11 (BEHAVIORS.md): the launcher writes the marker, run.json and the ledger outside the sandbox, so
    never through an entry the session planted in its folder or its worktree."""

    def setUp(self):
        super().setUp()
        self.outside = self.root / "outside"
        self.outside.mkdir()

    def planted(self, link, text=OWNER_TEXT):
        target = self.outside / ("target-" + link.name.lstrip("."))
        target.write_text(text)
        link.symlink_to(target)
        return target

    def given_launchable(self):
        """A launchable session whose worktree ignores a `.claude` that is not a directory too."""
        self.given_worktree()
        with open(self.worktree / ".gitignore", "a") as f:
            f.write(".claude\n")
        subprocess.run(GIT + ["commit", "-q", "-am", "ignore any .claude"], cwd=self.worktree, check=True, capture_output=True)
        self.given_run()
        self.stub_calls.write_text("")

    def test_launcher__refuses_a_marker_whose_claude_dir_is_a_link(self):
        """SW-9: `mkdir -p` and the marker write would both follow a `.claude` link out of the worktree."""
        self.given_launchable()
        (self.worktree / ".claude").symlink_to(self.outside, target_is_directory=True)
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn(".claude is a symlink", out)
        self.assertEqual(list(self.outside.iterdir()), [])
        self.assertEqual(self.stub_calls.read_text(), "")

    def test_launcher__rotate_requested_at_reaches_the_plan_only_as_an_iso_time(self):
        """SW-17: the value reaches the plan and a ledger heading, so a newline in it would split that heading."""
        self.given_launchable()
        for requested, refused in (("2026-10-15T01:02:03+00:00\nSECOND LINE", True), ("2026-10-15T01:02:03+00:00", False)):
            with self.subTest(requested=requested):
                self.rewrite_run(rotate={"requested_at": requested, "resumed_at": None, "next_unit": "U1"})
                code, out = self.plan("--rotate")
                self.assertEqual("rotate.requested_at" in out and code == 1, refused, out)
                self.assertNotIn("SECOND LINE", out)

    def test_launcher__a_worktree_path_with_a_newline_never_reaches_the_ledger(self):
        """SW-18: the worktree path is session-chosen and goes into the ledger entry; a newline in it would split that line."""
        self.given_worktree()
        odd = self.root / "worktrees" / "w\nt"
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", "robowright/odd", str(odd)], cwd=self.root / "repo", check=True, capture_output=True)
        self.worktree = odd
        self.given_run()
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn("'worktree' holds a control character", out)
        self.assertFalse((self.run_dir / "LEDGER.md").exists())

    def assert_launch_refused(self, link):
        target = self.planted(link)
        code, out = self.launch("--yes")
        self.assertEqual(code, 1, out)
        self.assertIn(link.name, out)
        self.assertEqual(target.read_text(), OWNER_TEXT)
        self.assertEqual(self.stub_calls.read_text(), "")

    def test_launcher__never_writes_the_marker_through_a_link(self):
        """SW-10: the marker is refused before anything starts, so a refusal never leaves a session running unarmed."""
        self.given_launchable()
        (self.worktree / ".claude").mkdir()
        self.assert_launch_refused(self.worktree / ".claude" / "autonomous-run")

    def test_launcher__never_appends_its_ledger_entry_through_a_link(self):
        """SW-10: the ledger is checked before anything starts, so a refusal never leaves a session running unrecorded."""
        self.given_launchable()
        self.assert_launch_refused(self.run_dir / "LEDGER.md")

    def pin_with(self, name):
        PinProjectTests.given_pasted(self, project=None)
        target = self.planted(self.run_dir / name)
        code, out = self.launch("--pin", PASTED_ID[:8])
        self.assertEqual(target.read_text(), OWNER_TEXT)
        self.assertFalse((self.run_dir / "run.json").is_symlink())
        return code, out

    def test_launcher__a_pin_never_takes_the_lock_through_a_link(self):
        """SW-11: --pin writes run.json under the state tool's lock, which it opened for writing."""
        code, out = self.pin_with(".session-state.lock")
        self.assertNotEqual(code, 0, out)
        self.assertIn(".session-state.lock", out)

    def test_launcher__a_pin_never_writes_run_json_through_a_tmp_link(self):
        """SW-11: run.json.tmp was opened for writing, and the replace then moved the link onto run.json."""
        code, out = self.pin_with("run.json.tmp")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_json().get("session_id"), PASTED_ID)

    def test_launcher__a_pin_never_appends_its_ledger_entry_through_a_link(self):
        """SW-11: the pin's ledger entry is the third launcher ledger append."""
        code, out = self.pin_with("LEDGER.md")
        self.assertNotEqual(code, 0, out)
        self.assertIn("LEDGER.md", out)


DEP_SESSION = "sample-000-dep"


class AttrSourceTests(LauncherCase):
    """AS rows (BEHAVIORS.md): the Owner's process checks a Worker's worktree out, and runs git in it, with no
    attributes read from session content, so no filter the session names runs as the Owner."""

    def setUp(self):
        super().setUp()
        (self.root / "global-attributes").write_text("*.md filter=globalmark\n")
        with (self.home / ".gitconfig").open("a") as config:
            config.write(f"[core]\n\tattributesFile = {self.root / 'global-attributes'}\n")
        for name in ("mark", "globalmark", "depmark"):
            with (self.home / ".gitconfig").open("a") as config:
                config.write(f'[filter "{name}"]\n\tsmudge = "touch {self.root / (name + "-smudge")} && cat"\n'
                             f'\tclean = "touch {self.root / (name + "-clean")} && cat"\n')
        self.repo = self.given_filtered_repo(self.root / "repo", "mark")
        self.base = self.rev(self.repo, "HEAD")
        self.worktree = self.repo / ".worktrees" / SLUG

    def given_filtered_repo(self, repo, name):
        """HEAD holds a.txt under filter `name`, CLAUDE.md under the global attributes file's filter, and
        .claude/settings.json. Its files were written, never checked out; the fixture's own `add` ran `clean`, so the
        markers are cleared after it."""
        repo.mkdir()
        self.fixture_git("init", "-q", str(repo), cwd=self.root)
        (repo / "a.txt").write_text("a\n")
        (repo / "CLAUDE.md").write_text("instructions\n")
        (repo / ".claude").mkdir()
        (repo / ".claude" / "settings.json").write_text("{}\n")
        (repo / ".gitattributes").write_text(f"*.txt filter={name}\n")
        self.fixture_git("add", "-A", cwd=repo)
        self.fixture_git("commit", "-q", "-m", "base", cwd=repo)
        self.clear_markers()
        return repo

    def clear_markers(self):
        for marker in self.root.glob("*-smudge"):
            marker.unlink()
        for marker in self.root.glob("*-clean"):
            marker.unlink()

    def ran(self):
        return sorted(m.name for m in list(self.root.glob("*-smudge")) + list(self.root.glob("*-clean")))

    def given_briefed(self, **fields):
        self.given_run(worktree=str(self.worktree), base_sha=self.base, unit_fields=({"branch": BRANCH},), **fields)

    def fixture_git(self, *args, cwd):
        return subprocess.run(GIT + list(args), cwd=cwd, env=self.env, check=True, capture_output=True, text=True).stdout

    def rev(self, where, ref):
        return self.fixture_git("rev-parse", ref, cwd=where).strip()

    def tracked_bytes(self, where):
        return {name: (where / name).read_bytes() for name in (".gitattributes", "a.txt", "CLAUDE.md", ".claude/settings.json")}

    def test_attr_source__the_launchers_worktree_runs_no_filter_and_holds_every_file(self):
        """AS-1: both `worktree add` paths, the new branch at preflight and the existing branch after it."""
        expected = self.tracked_bytes(self.repo)
        self.given_briefed()
        self.start()
        with self.subTest(path="new branch"):
            self.assertEqual(self.tracked_bytes(self.worktree), expected)
            self.assertEqual(self.ran(), [])
        shutil.rmtree(self.worktree)
        self.fixture_git("worktree", "prune", cwd=self.repo)
        self.clear_markers()
        self.given_implementing(worktree=str(self.worktree), base_sha=self.base, unit_fields=({"branch": BRANCH},))
        self.start("--resume", NEW_ID)
        with self.subTest(path="existing branch"):
            self.assertEqual(self.tracked_bytes(self.worktree), expected)
            self.assertEqual(self.ran(), [])

    def test_attr_source__a_dependency_checkout_runs_no_filter_and_holds_every_file(self):
        """AS-2: `checkouts` makes deps/<session> as the Owner too."""
        dep = self.given_filtered_repo(self.root / "dep", "depmark")
        self.given_owner_repos(self.repo, dep)
        ref = self.rev(dep, "HEAD")
        self.given_briefed(depends_on=[{"session": DEP_SESSION, "repo": "dep", "path": str(dep), "ref": ref, "build_output": ""}])
        self.start()
        checkout = self.run_dir / "deps" / DEP_SESSION
        self.assertEqual(self.tracked_bytes(checkout), self.tracked_bytes(dep))
        self.assertEqual(self.rev(checkout, "HEAD"), ref)
        self.assertEqual(self.ran(), [])

    def test_attr_source__a_git_without_attr_source_is_refused(self):
        """AS-3: an older git would read the session's attributes again, and say nothing; nor may the refusal hand the
        Owner the plain `worktree add` line, which would."""
        real = shutil.which("git")
        shim = self.root / "old-git"
        shim.mkdir()
        (shim / "git").write_text(
            '#!/bin/sh\nfor a in "$@"; do case "$a" in --attr-source*) echo "unknown option: $a" >&2; exit 129 ;; '
            'version|--version) echo "git version 2.39.0"; exit 0 ;; esac; done\nexec "%s" "$@"\n' % real)
        (shim / "git").chmod(0o755)
        env = dict(self.env, PATH=f"{shim}:{self.env['PATH']}")
        self.given_briefed()
        for flag in ("--dry-run", "--yes"):
            with self.subTest(worktree="missing", flag=flag):
                self.stub_calls.write_text("")
                code, out = self.launch(flag, env=env)
                self.assertNotEqual(code, 0, out)
                self.assertIn("2.41.0", out)
                self.assertNotIn("worktree add", out)
                self.assertFalse(self.worktree.exists())
                self.assertEqual(self.stub_calls.read_text(), "")
        # Refused on run.json before any attributes probe, and --pin, which makes no worktree: still no line to run.
        (self.home / ".claude/sessions").mkdir(parents=True, exist_ok=True)
        (self.home / ".claude/sessions" / f"{PASTED_ID[:8]}.json").write_text(json.dumps({"sessionId": PASTED_ID, "cwd": str(self.worktree)}))
        for case, fields, flags in (("base not a commit", {"base_sha": "1" * 40}, ("--dry-run", "--yes")),
                                    ("past preflight, no branch", {"phase": "working"}, ("--dry-run", "--yes")),
                                    ("pin", {}, ("--pin",))):
            for flag in flags:
                with self.subTest(worktree="missing", refused=case, flag=flag):
                    self.given_briefed()
                    self.rewrite_run(**fields)
                    code, out = self.launch(*((flag, PASTED_ID[:8]) if flag == "--pin" else (flag,)), env=env)
                    self.assertNotEqual(code, 0, out)
                    self.assertIn("2.41.0", out)
                    self.assertNotIn("worktree add", out)
                    self.assertFalse(self.worktree.exists())
        self.given_briefed()
        self.start()
        for flag in ("--dry-run", "--yes"):
            with self.subTest(worktree="present", flag=flag):
                self.stub_calls.write_text("")
                code, out = self.launch(flag, env=env)
                self.assertNotEqual(code, 0, out)
                self.assertIn("2.41.0", out)
                self.assertEqual(self.stub_calls.read_text(), "")

    def test_attr_source__the_launchers_status_writes_no_index(self):
        """AS-4: a Worker's shell writes its worktree's admin dir; git writes a refreshed index through a link there,
        onto whatever file it names, another repository's index included."""
        self.given_briefed()
        self.start()
        admin = Path(self.fixture_git("rev-parse", "--absolute-git-dir", cwd=self.worktree).strip())
        copy = self.root / "another-index"
        shutil.copy(admin / "index", copy)
        (admin / "index").unlink()
        (admin / "index").symlink_to(copy)
        before = copy.read_bytes()
        stamp = time.time() + 60
        os.utime(self.worktree / "CLAUDE.md", (stamp, stamp))
        code, out = self.plan()
        self.assertEqual(copy.read_bytes(), before, out)

    def test_attr_source__the_launchers_status_runs_no_clean(self):
        """AS-5: `status` passes a stat-dirty file through `clean`; the launcher runs it on every launch over a worktree that exists."""
        self.given_briefed()
        self.start()
        self.clear_markers()
        stamp = time.time() + 60
        os.utime(self.worktree / "a.txt", (stamp, stamp))
        os.utime(self.worktree / "CLAUDE.md", (stamp, stamp))
        code, out = self.plan()
        self.assertEqual(self.ran(), [], out)



DIRECT_PROMPT = "Build directly from the briefing at %s: read it in full, and follow it."


class DirectLaunchTests(LauncherCase):
    """DL rows (BEHAVIORS.md): `--direct` makes a direct build's worktree on the Worker's hardened path and starts the
    build in it, every argv value held to its shape first."""

    def setUp(self):
        # Named, not super(): TicketlessDirectTests borrows this setUp without inheriting the DL tests.
        LauncherCase.setUp(self)
        self.projects = self.root / "owner-projects"
        self.repo = self.root / "repo"
        subprocess.run(GIT + ["init", "-q", str(self.repo)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "base"], cwd=self.repo, check=True, capture_output=True)
        self.base = self.rev(self.repo, "HEAD")
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "after the base"], cwd=self.repo, check=True, capture_output=True)
        self.with_projects_root()
        self.project = self.projects / "sample"
        (self.project / "briefings").mkdir()
        self.briefing = self.project / "briefings" / (SLUG + ".md")
        self.briefing.write_text("build it\n")
        self.worktree = self.repo / ".worktrees" / SLUG
        self.cwd_file = self.root / "direct-cwd.txt"
        self.argv_file = self.root / "direct-argv.txt"
        self.given_registering_stub()
        self.log = self.given_recording_git()

    def with_projects_root(self):
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        self.given_launch_json(dict(config, projects_root=str(self.projects)))

    def given_registering_stub(self, registered_cwd='"$(pwd -P)"'):
        """A `claude` that records its argv and working directory and registers its session in the scratch registry, with
        `registered_cwd` (shell) as its cwd, or registers nothing when it is None."""
        register = ("" if registered_cwd is None else
                    'jq -n --arg id "%s" --arg cwd %s \'{sessionId: $id, cwd: $cwd}\' > "$HOME/.claude/sessions/%s.json"\n'
                    % (NEW_ID, registered_cwd, NEW_ID[:8]))
        self.set_stub('pwd -P > "%s"\nprintf "%%s\\n" "$@" > "%s"\n%secho "backgrounded · %s · build"'
                      % (self.cwd_file, self.argv_file, register, NEW_ID[:8]))

    def given_launch_mode(self, mode):
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        self.given_launch_json(dict(config, launch=mode))

    def rev(self, where, ref):
        return subprocess.run(["git", "-C", str(where), "rev-parse", ref], check=True, capture_output=True, text=True).stdout.strip()

    def values(self, **values):
        found = {"project": self.project, "slug": SLUG, "repo": self.repo, "base": self.base, "briefing": self.briefing}
        found.update(values)
        return found

    def direct(self, *flags, env=None, **values):
        """Run `--direct` with the fixture's values, each overridden by `values` (None drops the flag); returns (exit code,
        output with printf %q's backslashes dropped)."""
        argv = [BASH, str(LAUNCHER), "--direct"]
        for name, value in self.values(**values).items():
            if value is not None:
                argv += ["--" + name, str(value)]
        done = subprocess.run(argv + list(flags), env=env or self.env, cwd=self.root, capture_output=True)
        return done.returncode, (done.stdout + done.stderr).decode(errors="replace").replace("\\", "")

    def grants_tool(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "role_grants.py"), *args], env=self.env, capture_output=True, text=True)

    def started_argv(self):
        return self.argv_file.read_text().splitlines() if self.argv_file.exists() else None

    def worktree_adds(self):
        return [c for c in git_calls(self.log) if "worktree" in c and "add" in c[c.index("worktree"):]]

    def repository_calls(self):
        """WorktreeCreationTests' filter: every git call but those a refusal's hint may run (hint_call)."""
        return [c for c in git_calls(self.log) if not hint_call(c)]

    def branch_exists(self, repo=None):
        return subprocess.run(["git", "-C", str(repo or self.repo), "rev-parse", "--verify", "--quiet", "refs/heads/" + BRANCH],
                              capture_output=True).returncode == 0

    def assert_refused(self, code, out, named, before_git=False):
        self.assertEqual(code, 1, out)
        self.assertIn(named, out)
        self.assertNotIn("command:", out)
        self.assertEqual(self.worktree_adds(), [])
        self.assertIsNone(self.started_argv(), out)
        if before_git:
            self.assertEqual(self.repository_calls(), [], out)

    def fresh(self):
        """No worktree, branch, stub record or git record left by a subtest before."""
        subprocess.run(GIT + ["worktree", "remove", "--force", str(self.worktree)], cwd=self.repo, capture_output=True)
        subprocess.run(GIT + ["worktree", "prune"], cwd=self.repo, capture_output=True)
        subprocess.run(GIT + ["branch", "-D", BRANCH], cwd=self.repo, capture_output=True)
        for leftover in (self.argv_file, self.cwd_file):
            if leftover.exists():
                leftover.unlink()
        self.log.write_text("")

    def test_direct__the_worktree_is_made_at_the_convention_path_on_the_convention_branch_from_the_base(self):
        """DL-1: a direct build has no run.json, and no sandboxed role can write the repository's git directory."""
        code, out = self.direct("--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.base)
        branch = subprocess.run(["git", "-C", str(self.worktree), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True)
        self.assertEqual(branch.stdout.strip(), BRANCH)
        add = self.worktree_adds()
        self.assertEqual(len(add), 1, add)
        self.assertEqual(add[0][add[0].index("add"):], ["add", "--no-checkout", "-b", BRANCH, "--end-of-options", str(self.worktree), self.base])

    def test_direct__a_repository_not_in_repos_is_refused_and_nothing_is_created(self):
        """DL-2: launch.json's `repos` is the Owner's word on which clones the Owner-side tools run git in."""
        stray = self.root / "stray"
        subprocess.run(GIT + ["init", "-q", str(stray)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=stray, check=True, capture_output=True)
        self.log.write_text("")
        code, out = self.direct("--yes", repo=stray, base=self.rev(stray, "HEAD"))
        self.assert_refused(code, out, "repos", before_git=True)
        self.assertFalse((stray / ".claude").exists())
        self.assertFalse(self.branch_exists(stray))

    def test_direct__a_base_that_is_not_a_full_commit_id_of_the_repository_is_refused(self):
        """DL-3: a short id can come to name another object, and only a commit's own id gives a branch."""
        tree = self.rev(self.repo, "HEAD^{tree}")
        subprocess.run(GIT + ["tag", "-a", "-m", "a tag", "v1", self.base], cwd=self.repo, check=True, capture_output=True)
        tag = self.rev(self.repo, "refs/tags/v1")
        for base, before_git in (("abc1234", True), ("g" * 40, True), ("1" * 40, False), (tree, False), (tag, False)):
            with self.subTest(base=base):
                self.log.write_text("")
                code, out = self.direct("--yes", base=base)
                self.assert_refused(code, out, "--base", before_git=before_git)
                self.assertFalse(self.worktree.exists())
                self.assertFalse(self.branch_exists())

    def test_direct__a_slug_or_branch_off_the_convention_is_refused(self):
        """DL-4: the slug names the worktree's directory and the branch; the launcher holds it to a unit name, and
        role_grants.py, which the Owner can run by hand, to one path segment and a branch git accepts."""
        for slug in ("-x", "a/b", "..", "Sample-001-X", "sample-x"):
            with self.subTest(launcher=slug):
                self.log.write_text("")
                code, out = self.direct("--yes", slug=slug)
                self.assert_refused(code, out, "--slug", before_git=True)
        for slug, named in (("a/b", "slug"), ("..", "slug"), (SLUG + ".lock", "branch")):
            with self.subTest(role_grants=slug):
                self.log.write_text("")
                done = self.grants_tool("direct", str(self.project), str(self.repo), slug, self.base, str(self.briefing), "plan")
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn(named, done.stderr)
                self.assertEqual(self.repository_calls(), [])
        self.assertFalse((self.repo / ".claude").exists())

    def test_direct__a_link_or_a_dot_at_any_prefix_of_the_repo_the_worktree_or_the_briefing_is_refused(self):
        """DL-5: a link the Lead or a session planted would point the Owner's git, or the prompt, somewhere it chose."""
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        other = self.root / "other-briefings"
        other.mkdir()
        (other / (SLUG + ".md")).write_text("other\n")
        (self.root / "repo-link").symlink_to(self.repo)
        (self.projects / "alias").symlink_to(self.project)
        plants = {
            "repo through a link": (dict(repo=self.root / "repo-link"), None, "repo-link"),
            "repo holding ..": (dict(repo=f"{self.root}/elsewhere/../repo"), None, "`..`"),
            ".worktrees a link": ({}, (self.repo / ".worktrees", elsewhere), ".worktrees"),
            "the worktree a link": ({}, (self.worktree, elsewhere), SLUG),
            "project through a link": (dict(project=self.projects / "alias", briefing=self.projects / "alias" / "briefings" / (SLUG + ".md")), None, "alias"),
            "briefings a link": (dict(project=self.projects / "linked", briefing=self.projects / "linked" / "briefings" / (SLUG + ".md")),
                                 (self.projects / "linked" / "briefings", other), "briefings"),
            "the briefing a link": (dict(briefing=self.project / "briefings" / "linked.md"),
                                    (self.project / "briefings" / "linked.md", other / (SLUG + ".md")), "linked.md"),
            "briefing holding ..": (dict(briefing=f"{self.project}/briefings/../briefings/{SLUG}.md"), None, "`..`"),
            "briefing holding .": (dict(briefing=f"{self.project}/briefings/./{SLUG}.md"), None, "`.`"),
        }
        for what, (values, plant, named) in plants.items():
            with self.subTest(what):
                self.log.write_text("")
                if plant:
                    link, target = plant
                    link.parent.mkdir(parents=True, exist_ok=True)
                    link.symlink_to(target)
                code, out = self.direct("--yes", **values)
                if plant:
                    link.unlink()
                self.assert_refused(code, out, named)
                self.assertEqual(list(elsewhere.iterdir()), [])
                self.assertFalse(self.worktree.exists())
                self.assertFalse(self.branch_exists())

    def test_direct__the_launchers_checkout_runs_no_filter_the_base_names(self):
        """DL-6: the checkout runs as the Owner, unsandboxed; a filter the base's .gitattributes names, defined in the
        Owner's global config, would run there."""
        with (self.home / ".gitconfig").open("a") as config:
            config.write(f'[filter "mark"]\n\tsmudge = "touch {self.root / "mark-smudge"} && cat"\n'
                         f'\tclean = "touch {self.root / "mark-clean"} && cat"\n')
        (self.root / "seed").mkdir()
        seed = self.root / "seed"
        (seed / "a.txt").write_text("a\n")
        (seed / ".gitattributes").write_text("*.txt filter=mark\n")
        env = dict(self.env, GIT_WORK_TREE=str(seed), GIT_DIR=str(self.repo / ".git"))
        subprocess.run(GIT + ["add", "-A"], cwd=seed, env=env, check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "-m", "filtered"], cwd=seed, env=env, check=True, capture_output=True)
        base = self.rev(self.repo, "HEAD")
        for marker in self.root.glob("mark-*"):
            marker.unlink()
        code, out = self.direct("--yes", base=base)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.worktree / "a.txt").read_text(), "a\n")
        self.assertEqual((self.worktree / ".gitattributes").read_text(), "*.txt filter=mark\n")
        self.assertEqual(sorted(m.name for m in self.root.glob("mark-*")), [])

    def test_direct__an_existing_worktree_of_the_branch_is_reused_and_anything_else_there_is_refused(self):
        """DL-7: a second launch of a build finds its worktree; anything else at that path is not the build's."""
        self.assertEqual(self.direct("--yes")[0], 0)
        self.fresh_record()
        code, out = self.direct("--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.worktree_adds(), [])
        self.assertEqual(self.cwd_file.read_text().strip(), str(self.worktree))
        # A direct build's worktree is only ever at the convention path: the build's worktree moved to the old place is
        # not looked for there, and nothing is made over its branch.
        old_place = self.repo / ".claude" / "worktrees" / SLUG
        old_place.parent.mkdir(parents=True)
        subprocess.run(GIT + ["worktree", "move", str(self.worktree), str(old_place)], cwd=self.repo, check=True, capture_output=True)
        self.fresh_record()
        code, out = self.direct("--yes")
        self.assert_refused(code, out, f"the branch {BRANCH} exists in {self.repo} but no worktree is at {self.worktree}; "
                                       "nothing is made over it")
        self.assertFalse(self.worktree.exists())
        subprocess.run(GIT + ["worktree", "move", str(old_place), str(self.worktree)], cwd=self.repo, check=True, capture_output=True)
        stray = self.root / "stray"
        subprocess.run(GIT + ["init", "-q", str(stray)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "init"], cwd=stray, check=True, capture_output=True)
        def directory():
            self.worktree.mkdir(parents=True)
            (self.worktree / "kept").write_text("kept\n")
        def a_file():
            self.worktree.parent.mkdir(parents=True, exist_ok=True)
            self.worktree.write_text("kept\n")
        def another_branch():
            subprocess.run(GIT + ["worktree", "add", "-q", "-b", "other", str(self.worktree), self.base], cwd=self.repo, check=True, capture_output=True)
        def detached():
            subprocess.run(GIT + ["worktree", "add", "-q", "--detach", str(self.worktree), self.base], cwd=self.repo, check=True, capture_output=True)
        def another_repository():
            subprocess.run(GIT + ["worktree", "add", "-q", "-b", BRANCH, str(self.worktree)], cwd=stray, check=True, capture_output=True)
        def the_branch_alone():
            subprocess.run(GIT + ["branch", BRANCH, self.base], cwd=self.repo, check=True, capture_output=True)
        for what, plant in (("a directory", directory), ("a file", a_file), ("another branch", another_branch),
                            ("detached", detached), ("another repository's", another_repository),
                            ("the branch with no worktree", the_branch_alone)):
            with self.subTest(what):
                self.fresh()
                subprocess.run(GIT + ["branch", "-D", "other"], cwd=self.repo, capture_output=True)
                plant()
                before = (sorted(str(p) for p in self.worktree.rglob("*")) if self.worktree.is_dir()
                          else self.worktree.read_text() if self.worktree.exists() else None)
                self.log.write_text("")
                code, out = self.direct("--yes")
                self.assert_refused(code, out, str(self.worktree))
                if what == "the branch with no worktree":
                    self.assertIn("branch -D", out)
                    self.assertFalse(self.worktree.exists())
                    self.assertEqual(self.rev(self.repo, BRANCH), self.base)
                    continue
                after = sorted(str(p) for p in self.worktree.rglob("*")) if self.worktree.is_dir() else self.worktree.read_text()
                self.assertEqual(after, before)
                if self.worktree.is_dir() and what != "another repository's":
                    shutil.rmtree(self.worktree)
                elif self.worktree.is_file():
                    self.worktree.unlink()
                subprocess.run(GIT + ["worktree", "remove", "--force", str(self.worktree)], cwd=stray, capture_output=True)

    def fresh_record(self):
        for leftover in (self.argv_file, self.cwd_file):
            if leftover.exists():
                leftover.unlink()
        self.log.write_text("")

    def test_direct__the_session_starts_in_the_worktree_with_documents_grants(self):
        """DL-8: a build started in the project folder has no grant on its worktree (DECISIONS.md, "U40 launched")."""
        code, out = self.direct("--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.cwd_file.read_text().strip(), str(self.worktree))
        argv = self.started_argv()
        self.assertEqual(argv[argv.index("--name") + 1], "build-" + SLUG)
        blob = json.loads(argv[argv.index("--settings") + 1])
        document = self.grants_tool("document")
        self.assertEqual(document.returncode, 0, document.stderr)
        expected = json.loads(document.stdout)
        leaf = f"{self.worktree}/**/.git"
        expected["sandbox"]["filesystem"]["denyWrite"].append(leaf)
        expected["permissions"]["deny"] += [f"Edit(/{leaf})", f"Edit(/{leaf}/**)"]
        expected["sandbox"]["excludedCommands"] = ["rw-git *"]
        expected["permissions"]["allow"] = ["Bash(rw-git *)"]
        self.assertEqual({k: blob[k] for k in ("permissions", "sandbox")}, expected)
        for granted in blob["permissions"]["additionalDirectories"]:
            self.assertIn(f"{granted}/**/.git", blob["sandbox"]["filesystem"]["denyWrite"], granted)

    def test_direct__the_prompt_is_the_fixed_sentence_and_a_briefing_elsewhere_is_refused(self):
        """DL-9: nothing free-form passes from argv into the prompt; only a briefing file's path, in its shape, does."""
        code, out = self.direct("--yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.started_argv()[-1], DIRECT_PROMPT % self.briefing)
        (self.projects / "other" / "briefings").mkdir(parents=True)
        (self.project / "briefings" / "deeper").mkdir()
        (self.project / "briefings" / "a-dir.md").mkdir()
        (self.project / "briefings" / "notes.txt").write_text("x\n")
        (self.project / "briefings" / "with space.md").write_text("x\n")
        os.link(self.briefing, self.project / "briefings" / "hard.md")
        places = {"in the project folder": self.project / (SLUG + ".md"),
                  "in another project": self.projects / "other" / "briefings" / (SLUG + ".md"),
                  "a folder deeper": self.project / "briefings" / "deeper" / (SLUG + ".md"),
                  "with a space": self.project / "briefings" / "with space.md",
                  "not markdown": self.project / "briefings" / "notes.txt",
                  "a directory": self.project / "briefings" / "a-dir.md",
                  "a hard link": self.project / "briefings" / "hard.md",
                  "missing": self.project / "briefings" / "missing.md"}
        for path in places.values():
            if not path.exists() and path.name != "missing.md":
                path.write_text("x\n")
        for what, path in places.items():
            with self.subTest(what):
                self.fresh()
                code, out = self.direct("--yes", briefing=path)
                self.assert_refused(code, out, "--briefing")
                self.assertFalse(self.worktree.exists())

    def test_direct__paste_hands_off_the_line_and_starts_nothing(self):
        """DL-10: the launch key decides who starts the session, as for every other shape."""
        self.given_launch_mode("paste")
        code, out = self.direct("--yes")
        self.assertEqual(code, 0, out)
        self.assertIsNone(self.started_argv())
        self.assertIn("paste this yourself:", out)
        line = out.split("paste this yourself:\n", 1)[1].splitlines()[0]
        self.assertTrue(line.startswith('cd %s && [ "$(pwd -P)" = %s ] &&' % (self.worktree, self.worktree)), line)
        self.assertIn(DIRECT_PROMPT % self.briefing, line)
        self.assertIn("launch is yours", out)
        self.assertIn("hand-off via", (self.project / "DECISIONS.md").read_text())

    def test_direct__a_registry_cwd_that_is_not_the_worktree_fails_the_launch_naming_both(self):
        """DL-11: a build that started anywhere but its worktree has no grant on it, and says nothing."""
        self.given_registering_stub(registered_cwd=f'"{self.project}"')
        code, out = self.direct("--yes")
        self.assertEqual(code, 1, out)
        refusal = out.split("refusing: ", 1)[-1]
        self.assertIn(str(self.worktree), refusal)
        self.assertIn(str(self.project), refusal)
        self.fresh()
        self.given_registering_stub(registered_cwd=None)
        for stale in (self.home / ".claude/sessions").glob("*.json"):
            stale.unlink()
        code, out = self.direct("--yes")
        self.assertEqual(code, 1, out)
        refusal = out.split("refusing: ", 1)[-1]
        self.assertIn(str(self.worktree), refusal)
        self.assertIn("no cwd", refusal)

    def test_direct__a_dry_run_prints_the_plan_and_creates_nothing(self):
        """DL-12: the Lead reads the plan before the Owner's process writes anything."""
        code, out = self.direct("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.base), out)
        self.assertIn("build-" + SLUG, out)
        self.assertIn(DIRECT_PROMPT % self.briefing, out)
        self.assertFalse(self.worktree.exists())
        self.assertFalse(self.branch_exists())
        self.assertFalse((self.project / "DECISIONS.md").exists())
        self.assertIsNone(self.started_argv())
        self.assertEqual(self.worktree_adds(), [])

    def test_direct__the_model_effort_and_other_shapes_flags_are_refused_by_name(self):
        """DL-13: the model reaches --model and the --settings JSON; the other shapes' flags mean nothing here."""
        for flags, named in ((("--model", 'op"us'), "flag"), (("--effort", "huge"), "effort"),
                             (("--run-dir", str(self.run_dir)), "--run-dir"), (("--name", "x"), "--name"),
                             (("--planner", "brief"), "--planner")):
            with self.subTest(flags=flags):
                code, out = self.direct("--dry-run", *flags)
                self.assertEqual(code, 1, out)
                self.assertIn(named, out)
                self.assertNotIn("command:", out)
        self.given_worktree_for_worker()
        for flag in ("--repo", "--base", "--briefing"):
            with self.subTest(without_direct=flag):
                code, out = self.launch("--dry-run", flag, "x")
                self.assertEqual(code, 1, out)
                self.assertIn("go with --direct", out)
                self.assertNotIn("command:", out)

    def test_direct__the_build_starts_with_the_lean_tool_list(self):
        """DL-14: a direct build that held every built-in tool called EnterWorktree on the worktree it was started in and waited on a permission prompt for over an hour."""
        code, out = self.direct("--yes")
        self.assertEqual(code, 0, out)
        self.assert_lean_tools(self.started_argv())

    def test_direct__the_plan_names_the_lean_tool_list(self):
        """DL-14: the Lead reads the tool set in the plan before it starts the build."""
        code, out = self.direct("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^tools:\s+%s$" % re.escape(LEAN_TOOLS))

    def given_worktree_for_worker(self):
        """A launchable Worker session beside the fixture, so a direct-only flag is the one thing wrong with its launch."""
        worktree = self.root / "worktrees" / "wt"
        worktree.parent.mkdir()
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", "robowright/sample-001-x", str(worktree)], cwd=self.repo, check=True, capture_output=True)
        self.given_run(worktree=str(worktree))


class TicketlessDirectTests(LauncherCase):
    """TL-6 (BEHAVIORS.md): DL's fixture and helpers, borrowed so the DL tests do not run twice, under the desktop
    example's ticket shape."""

    with_projects_root = DirectLaunchTests.with_projects_root
    given_registering_stub = DirectLaunchTests.given_registering_stub
    rev = DirectLaunchTests.rev
    values = DirectLaunchTests.values
    direct = DirectLaunchTests.direct
    started_argv = DirectLaunchTests.started_argv
    worktree_adds = DirectLaunchTests.worktree_adds
    assert_refused = DirectLaunchTests.assert_refused

    def setUp(self):
        DirectLaunchTests.setUp(self)
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        self.given_launch_json(dict(config, unit=json.loads(DESKTOP_EXAMPLE.read_text())["unit"]))

    def test_direct__a_plain_slug_is_a_unit_name_under_a_ticket_shape(self):
        """TL-6: in_unit_form accepts a plain slug (TICKET_FORM, then SLUG_REGEX) when the regex is set; DL-4."""
        code, out = self.direct("--dry-run", slug="export-csv")
        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b robowright/export-csv %s/.worktrees/export-csv " % self.repo, out)

        code, out = self.direct("--dry-run", slug="Not-A-Unit_x")
        self.assert_refused(code, out, "--slug")


# Declared worktree shape (DS rows, BEHAVIORS.md). The fixture: session SMPL-482-x, the entry
# {root <root>/worktrees, branch me/{ticket}/{slug}, base main}, the unit block below.
SESSION = "SMPL-482-x"
SHAPE_BRANCH = "me/SMPL-482/x"
SHAPE_UNIT = {
    "ticket_regex": "^SMPL-[0-9]+$",
    "ticket_example": "SMPL-482",
    "slug_regex": "^[a-z0-9]+(-[a-z0-9]+)*$",
    "slug_example": "export-csv",
    "group_regex": "^([A-Z][A-Z0-9]*)-[0-9]+(-[a-z0-9]+)*$",
}
NO_TICKET_UNIT = dict(SHAPE_UNIT, ticket_regex=None, ticket_example=None)
# The shared vector of session names both readers of a name are held to (DS-33 to DS-37).
UNIT_NAMES = Path(__file__).resolve().parent / "unit-names.json"
FIXTURE_ENTRY = object()
WRONG_BRANCH = "is not %s, the branch the launcher makes a worktree on" % SHAPE_BRANCH
NOT_TICKET_SLUG = "is not <ticket>-<slug> on this install"
ENTRY_REFUSAL = "`worktrees` entry for"
# Each a `worktrees` entry the Language calls malformed, or a root the launcher refuses, as entry() changes; None drops the key.
MALFORMED = {
    "missing branch": {"branch": None},
    "a dir key": {"dir": "{ticket}-{slug}"},
    "a placeholder outside the set": {"branch": "me/{unit}/x"},
    "a branch with neither {session} nor {slug}": {"branch": "me/fixed"},
    "a relative root": {"root": "worktrees"},
    "a base that is not a string": {"base": 7},
}
# A shared root (DS-45 to DS-57): `other`, a second trusted checkout, declares the fixture's
# root too, on its own branch template, so a row can tell the two repositories apart. Every tie-break refusal names
# TIE_BREAK; OLD_SHARED_REFUSAL is the retired any-shared-root refusal; rows assert it is absent.
OTHER_SHAPE_BRANCH = "other/{session}"
OTHER_BRANCH = "other/" + SESSION
TIE_BREAK = "run.json repo"
OLD_SHARED_REFUSAL = "more than one repository declares"
# Nested roots (DS-58 to DS-72): the two orders launch.json may list the two entries in, keyed by
# what each case is called; the value is given_roots' `other_first`.
ENTRY_ORDERS = {"repo's entry first": False, "other's entry first": True}
# The late check at any spelling (DS-73 to DS-85): the launcher's last line when `shaped` exits 2 carries
# OWNER_RULES_REFUSAL and never MAIN_CLONE_REFUSAL, R3.3's line, which only exit 3 with no `worktrees` component prints.
OWNER_RULES_REFUSAL = "refused by the Owner's worktree rules"
MAIN_CLONE_REFUSAL = "never the main clone"
GRANTS_TOOL = SCRIPTS / "role_grants.py"


def in_process_grants(case):
    """role_grants imported into this process, reading the case's scratch HOME and no inherited root variable until the
    case's cleanup."""
    patcher = mock.patch.dict(os.environ, {"HOME": str(case.home)})
    patcher.start()
    case.addCleanup(patcher.stop)
    for name in ("ROBOWRIGHT_ACCOUNTING_ROOT", "ROBOWRIGHT_SESSIONS_ROOT", "CLAUDE_USAGE_DIR"):
        os.environ.pop(name, None)
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import role_grants
    return role_grants


class DeclaredShapeTests(LauncherCase):
    """DS rows (BEHAVIORS.md): a repository's `worktrees` entry in launch.json declares where its worktrees go and what
    their branch is called; the launcher derives the one path and branch from it and the session directory's name, and
    run.json's must equal them."""

    rev = WorktreeCreationTests.rev
    worktree_adds = WorktreeCreationTests.worktree_adds
    repository_calls = WorktreeCreationTests.repository_calls
    assert_refused_before_git = WorktreeCreationTests.assert_refused_before_git

    def setUp(self):
        # Named, not super(): ShapeApiTests borrows this setUp without inheriting the DS launcher tests.
        LauncherCase.setUp(self)
        self.repo = self.root / "repo"
        self.base = self.given_repo(self.repo)
        self.shape_root = self.root / "worktrees"
        self.shape_root.mkdir()
        self.run_dir = self.runs_root / SESSION
        self.run_dir.mkdir()
        self.worktree = self.shape_root / SESSION
        self.given_declaration()
        self.log = self.given_recording_git()

    # ------------------------------------------------------------ given

    def given_repo(self, repo):
        """A repository on `main`: the base, then one commit after it, so the base is behind main's tip. Returns the base."""
        subprocess.run(GIT + ["init", "-q", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, check=True, capture_output=True)
        base = self.rev(repo, "HEAD")
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "after the base"], cwd=repo, check=True, capture_output=True)
        return base

    def off_main(self):
        """A commit of the repository whose parent is the base and which no branch holds, so main does not."""
        return subprocess.run(GIT + ["commit-tree", "-p", self.base, "-m", "off main", self.base + "^{tree}"], cwd=self.repo,
                              check=True, capture_output=True, text=True).stdout.strip()

    def entry(self, **changes):
        """The brief's declaration, root <root>/worktrees, with `changes` applied; a None drops the key."""
        entry = dict({"root": str(self.shape_root), "branch": "me/{ticket}/{slug}", "base": "main"}, **changes)
        return {key: value for key, value in entry.items() if value is not None}

    def given_declaration(self, worktrees=FIXTURE_ENTRY, unit=SHAPE_UNIT, **config):
        """launch.json with `unit` and `worktrees`: by default the repository's entry() alone; None writes no `worktrees`."""
        if worktrees is FIXTURE_ENTRY:
            worktrees = {str(self.repo): self.entry()}
        launch = dict(LAUNCH_CONFIG, unit=unit, **config)
        if worktrees is not None:
            launch["worktrees"] = worktrees
        self.given_launch_json(launch)

    def given_session(self, name):
        self.run_dir = self.runs_root / name
        self.run_dir.mkdir(exist_ok=True)

    def given_briefed(self, worktree=None, branch=SHAPE_BRANCH, base=None, **fields):
        self.given_run(worktree=str(worktree or self.worktree), base_sha=self.base if base is None else base,
                       unit_fields=({"branch": branch},), **fields)
        self.log.write_text("")

    # ------------------------------------------------------------ then

    def checked_out(self, worktree):
        return subprocess.run(["git", "-C", str(worktree), "symbolic-ref", "--short", "HEAD"], capture_output=True,
                              text=True).stdout.strip()

    def assert_refused_after_reads(self, code, out, named, path=None):
        """WT-6's last three cases: a refusal that may read the repository first, and makes nothing."""
        self.assertEqual(code, 1, out)
        self.assertIn(named, out)
        self.assertFalse((path or self.worktree).exists())
        self.assertEqual(self.worktree_adds(), [])
        self.assertNotIn("command:", out)

    def main_status(self):
        return subprocess.run(["git", "-C", str(self.repo), "status", "--porcelain"], capture_output=True, text=True).stdout

    # ------------------------------------------------------------ rows

    def test_launcher__a_dry_run_at_a_declared_shape_prints_the_derived_worktree_add_and_makes_nothing(self):
        """DS-1: the Lead reads the derived line before anything is made — a convention line here names a worktree that is never made."""
        self.given_briefed()

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, self.worktree, self.base), out)
        self.assertFalse(self.worktree.exists())
        self.assertEqual(self.worktree_adds(), [])

    def test_launcher__a_declared_shapes_worktree_is_made_on_the_derived_branch_at_the_base(self):
        """DS-2: the worktree is made at <root>/<session> on the derived branch at base_sha — anywhere else, or at main's tip, is not the work the brief planned."""
        self.given_briefed()

        argv, out = self.start()

        self.assertTrue(argv, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.base)
        self.assertEqual(self.checked_out(self.worktree), SHAPE_BRANCH)
        add = self.worktree_adds()
        self.assertEqual(len(add), 1, add)
        self.assertEqual(add[0][add[0].index("add"):],
                         ["add", "--no-checkout", "-b", SHAPE_BRANCH, "--end-of-options", str(self.worktree), self.base])

    def test_launcher__a_worktree_path_off_the_declared_shape_is_refused_before_git(self):
        """DS-3: run.json.worktree is session-written — a path other than <root>/<session> would have the Owner's git make a worktree where a session chose."""
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        paths = {"beside the root's folder": self.root / SESSION,
                 "holding `..`": Path(str(self.shape_root) + "/../worktrees/" + SESSION),
                 "one level deeper": self.shape_root / "a" / SESSION,
                 "the root a link to elsewhere": self.worktree,
                 "named for another session": self.shape_root / "SMPL-483-y"}
        for what, path in paths.items():
            with self.subTest(what):
                if what == "the root a link to elsewhere":
                    self.shape_root.rmdir()
                    self.shape_root.symlink_to(elsewhere)
                self.given_briefed(worktree=path)

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, "is not where the launcher makes one", path)
                self.assertEqual(list(elsewhere.iterdir()), [])
                if what == "the root a link to elsewhere":
                    self.shape_root.unlink()
                    self.shape_root.mkdir()

    def test_launcher__a_branch_other_than_the_derived_one_is_refused_before_git(self):
        """DS-4: units[0].branch is session-written — the convention's branch or another ticket's would be made by the Owner's git."""
        for branch in ("robowright/" + SESSION, "me/SMPL-483/x"):
            with self.subTest(branch=branch):
                self.given_briefed(branch=branch)

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, WRONG_BRANCH)

    def test_launcher__run_json_ticket_never_names_the_derived_branch(self):
        """DS-5: {ticket} comes from the directory name — a run.json ticket that moved it would let a session name another ticket's branch."""
        self.given_briefed(branch="me/SMPL-483/x", ticket="SMPL-483")

        code, out = self.launch("--yes")

        self.assert_refused_before_git(code, out, WRONG_BRANCH)

    def test_launcher__the_derived_branch_comes_from_the_directory_name_whatever_run_json_ticket_says(self):
        """DS-6: a run.json ticket that disagrees with the directory name does not change the derived branch — reading it would move the branch with session text."""
        self.given_briefed(ticket="SMPL-483")

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, self.worktree, self.base), out)

    def test_launcher__a_derived_branch_that_exists_at_preflight_is_refused_by_name(self):
        """DS-7: a branch already there at preflight, even at the base, is never made over — a new worktree on it would carry whatever it holds."""
        subprocess.run(GIT + ["branch", SHAPE_BRANCH, self.base], cwd=self.repo, check=True, capture_output=True)
        self.given_briefed()

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, "exists in")
        self.assertEqual(self.rev(self.repo, "refs/heads/" + SHAPE_BRANCH), self.base)

    def test_launcher__on_the_convention_a_branch_that_exists_at_preflight_is_refused_by_name_too(self):
        """DS-8: the existing-branch check runs for every shape — without it the convention falls through to git's own failure and no named refusal."""
        self.given_declaration(worktrees=None)
        convention = self.repo / ".worktrees" / SESSION
        subprocess.run(GIT + ["branch", "robowright/" + SESSION, self.base], cwd=self.repo, check=True, capture_output=True)
        self.given_briefed(worktree=convention, branch="robowright/" + SESSION)

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, "exists in", convention)

    def test_launcher__past_preflight_the_existing_derived_branch_is_attached_without_b(self):
        """DS-9: past preflight the branch holds the session's commits — a new branch from the base would lose them."""
        scratch = self.root / "scratch"
        subprocess.run(GIT + ["branch", SHAPE_BRANCH, self.base], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["worktree", "add", "-q", str(scratch), SHAPE_BRANCH], cwd=self.repo, check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "the session's work"], cwd=scratch, check=True, capture_output=True)
        work = self.rev(scratch, "HEAD")
        subprocess.run(GIT + ["worktree", "remove", str(scratch)], cwd=self.repo, check=True, capture_output=True)
        self.given_implementing(worktree=str(self.worktree), base_sha=self.base, unit_fields=({"branch": SHAPE_BRANCH},))
        self.log.write_text("")

        argv, out = self.start("--resume", NEW_ID)

        self.assertTrue(argv, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), work)
        add = self.worktree_adds()
        self.assertEqual(add[0][add[0].index("add"):], ["add", "--no-checkout", "--end-of-options", str(self.worktree), SHAPE_BRANCH])

    def test_launcher__past_preflight_a_branch_other_than_the_derived_one_is_still_refused(self):
        """DS-10: the shape is checked past preflight too — otherwise a resume attaches whatever branch run.json names."""
        subprocess.run(GIT + ["branch", "robowright/" + SESSION, self.base], cwd=self.repo, check=True, capture_output=True)
        self.given_implementing(worktree=str(self.worktree), base_sha=self.base, unit_fields=({"branch": "robowright/" + SESSION},))
        self.log.write_text("")

        code, out = self.launch("--resume", NEW_ID, "--yes")

        self.assert_refused_after_reads(code, out, WRONG_BRANCH)

    def test_launcher__a_base_sha_that_is_not_an_ancestor_of_the_declared_base_is_refused(self):
        """DS-11: with `base` declared, base_sha must be on it — a commit off main would start the work from history main never had."""
        self.given_briefed(base=self.off_main())

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, "is not an ancestor of main")

    def test_launcher__an_ancestor_check_git_cannot_answer_makes_nothing(self):
        """DS-12: merge-base exiting other than 0 or 1 is an error, not a no — reading it as yes would make a worktree nobody checked."""
        shim = self.root / "shim"
        shim.mkdir()
        (shim / "git").write_text('#!/bin/sh\ncase " $* " in *" merge-base "*) exit 128 ;; esac\nexec "%s" "$@"\n'
                                  % (self.root / "bin" / "git"))
        (shim / "git").chmod(0o755)
        self.given_briefed()

        code, out = self.launch("--yes", env=dict(self.env, PATH=f"{shim}:{self.env['PATH']}"))

        self.assert_refused_after_reads(code, out, "could not check")

    def test_launcher__a_declared_base_that_names_no_branch_cannot_be_checked(self):
        """DS-13: a `base` with no refs/heads entry makes git's ancestor check fail, which is "could not check" — never a yes (assumed Q5)."""
        self.given_declaration({str(self.repo): self.entry(base="release")})
        self.given_briefed()

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, "could not check")

    def test_launcher__with_no_declared_base_there_is_no_ancestor_check(self):
        """DS-14: `base` is optional — a check with no declared base would refuse work the Owner never asked to be on a branch."""
        off = self.off_main()
        self.given_declaration({str(self.repo): self.entry(base=None)})
        self.given_briefed(base=off)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, self.worktree, off), out)

    def test_launcher__a_declared_root_in_a_place_a_session_or_another_repository_owns_is_refused(self):
        """DS-15: the Owner's git must never be pointed at a folder a session or another repository owns."""
        other = self.root / "other"
        self.given_repo(other)
        self.given_owner_repos(self.repo, other)
        projects = self.root / "owner-projects"
        accounting = self.root / "accounting"
        roots = {"under the sessions root": self.runs_root / "worktrees",
                 "the sessions root itself": self.runs_root,
                 "under the projects root": projects / "worktrees",
                 "under the accounting root": accounting / "worktrees",
                 "inside another trusted repository": other / "worktrees",
                 "the main checkout itself": self.repo}
        for what, root in roots.items():
            with self.subTest(what):
                root.mkdir(parents=True, exist_ok=True)
                self.given_declaration({str(self.repo): self.entry(root=str(root))}, projects_root=str(projects),
                                       accounting_root=str(accounting))
                self.given_briefed(worktree=root / SESSION)

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, ENTRY_REFUSAL, root / SESSION / ".git")

    def test_launcher__a_root_inside_the_checkout_is_excluded_once_and_the_status_stays_clean(self):
        """DS-16: accept.sh refuses a dirty main clone, and git lists a nested worktree as untracked — the computed line is what keeps it clean."""
        inside = self.repo / "wt"
        inside.mkdir()
        self.given_declaration({str(self.repo): self.entry(root=str(inside))})
        self.given_briefed(worktree=inside / SESSION)
        self.assertTrue(self.start()[0])
        self.given_session("SMPL-483-y")
        self.given_briefed(worktree=inside / "SMPL-483-y", branch="me/SMPL-483/y")

        self.assertTrue(self.start()[0])

        exclude = (self.repo / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual(exclude.count("/wt/"), 1, exclude)
        self.assertEqual(self.main_status(), "")

    def test_launcher__the_computed_exclude_line_is_its_own_line_after_a_last_line_with_no_newline(self):
        """DS-17: appended bare, the computed line would merge into the last line and ignore nothing (WT-12, for the computed line)."""
        inside = self.repo / "wt"
        inside.mkdir()
        (self.repo / ".git" / "info" / "exclude").write_text("/sample-local")
        self.given_declaration({str(self.repo): self.entry(root=str(inside))})
        self.given_briefed(worktree=inside / SESSION)

        self.assertTrue(self.start()[0])

        exclude = (self.repo / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual(exclude[:2], ["/sample-local", "/wt/"])
        self.assertEqual(self.main_status(), "")

    def test_launcher__a_root_outside_the_checkout_writes_no_worktrees_exclude_line(self):
        """DS-18: a root outside the checkout cannot dirty its status — a line written anyway is a stray rule in a file every worktree shares."""
        self.given_briefed()

        self.assertTrue(self.start()[0])

        exclude = (self.repo / ".git" / "info" / "exclude").read_text().splitlines()
        self.assertEqual([line for line in exclude if "worktrees" in line and not line.startswith("#")], [], exclude)

    def test_launcher__a_malformed_entry_refuses_its_repositorys_launch_by_name(self):
        """DS-19: a malformed entry is refused by name before git — read loosely it would derive a path or branch the Owner never declared."""
        for what, change in MALFORMED.items():
            with self.subTest(what):
                self.given_declaration({str(self.repo): self.entry(**change)})
                self.given_briefed()

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, ENTRY_REFUSAL)

    def test_launcher__a_place_two_repositories_shapes_share_is_refused_by_name_when_run_json_names_no_repo(self):
        """DS-45: with no run.json repo, a <root>/<session> two shapes give is no one place — picking either makes the worktree in a repository the brief may not mean."""
        other = self.root / "other"
        self.given_repo(other)
        self.given_owner_repos(self.repo, other)
        self.given_declaration({str(self.repo): self.entry(), str(other): self.entry()})
        self.given_briefed()

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, TIE_BREAK)
        self.assert_names_each_candidate(out, self.repo, other)

    def test_launcher__a_malformed_entry_leaves_a_repository_with_no_entry_launching_as_before(self):
        """DS-20: one repository's malformed entry refuses that repository alone — refusing the others stops every unrelated session."""
        other = self.root / "other"
        other_base = self.given_repo(other)
        self.given_owner_repos(self.repo, other)
        self.given_session("SMPL-483-y")
        convention = other / ".worktrees" / "SMPL-483-y"
        for what, change in MALFORMED.items():
            with self.subTest(what):
                self.given_declaration({str(self.repo): self.entry(**change)})
                self.given_briefed(worktree=convention, branch="robowright/SMPL-483-y", base=other_base)

                code, out = self.plan()

                self.assertEqual(code, 0, out)
                self.assertIn("worktree add -b robowright/SMPL-483-y %s %s" % (convention, other_base), out)

    def test_launcher__a_worktrees_value_out_of_shape_refuses_every_repository(self):
        """DS-21: `worktrees` not an object, or a key no repository path, is Owner config out of shape — read as absent it would serve a repository the convention the Owner meant to replace (assumed Q2)."""
        convention = self.repo / ".worktrees" / SESSION
        for what, worktrees in (("a list", []), ("a key that is no repository path", {"sample": self.entry()})):
            with self.subTest(what):
                self.given_declaration(worktrees)
                self.given_briefed(worktree=convention, branch="robowright/" + SESSION)

                code, out = self.launch("--yes")

                self.assert_refused_after_reads(code, out, "`worktrees`", convention)

    def test_launcher__an_entry_keyed_to_no_located_repository_is_unused(self):
        """DS-22: an entry whose key matches no repository asked is neither read nor validated — validating it would refuse launches it has nothing to do with."""
        convention = self.repo / ".worktrees" / SESSION
        self.given_declaration({str(self.root / "elsewhere"): {"branch": "me/fixed"}})
        self.given_briefed(worktree=convention, branch="robowright/" + SESSION)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b robowright/%s %s %s" % (SESSION, convention, self.base), out)

    def test_launcher__an_entry_keyed_by_a_home_relative_link_to_the_repository_applies_to_it(self):
        """DS-23: a key is matched as `protected_branches` keys are, realpath(home_path(key)) — a literal compare would skip a declaration the Owner wrote as `repos` spells it."""
        (self.home / "sample-link").symlink_to(self.repo)
        self.given_declaration({"~/sample-link": self.entry()})
        self.given_briefed()

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, self.worktree, self.base), out)

    def test_launcher__a_derived_branch_git_does_not_accept_is_refused_and_nothing_is_made(self):
        """DS-24: the derived branch must pass check-ref-format — a ref git refuses reaches `worktree add -b` otherwise."""
        self.given_declaration({str(self.repo): self.entry(branch="me/{session}.lock")})
        self.given_briefed(branch="me/%s.lock" % SESSION)

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, "me/%s.lock" % SESSION)

    def test_launcher__ticket_and_slug_placeholders_are_refused_on_an_install_with_no_ticket_shape(self):
        """DS-25: with no unit.ticket_regex no name splits — filling {ticket} from anywhere else would read run.json's ticket."""
        self.given_declaration(unit=NO_TICKET_UNIT)
        self.given_briefed(ticket="SMPL-482")

        code, out = self.launch("--yes")

        self.assert_refused_before_git(code, out, NOT_TICKET_SLUG)

    def test_launcher__ticket_and_slug_placeholders_are_refused_for_a_name_that_does_not_split(self):
        """DS-26: a directory name with no <ticket>-<slug> split cannot fill {ticket} or {slug} — a guess would name some other branch."""
        self.given_session("SMPL482")
        self.given_briefed(worktree=self.shape_root / "SMPL482", ticket="SMPL-482")

        code, out = self.launch("--yes")

        self.assert_refused_before_git(code, out, NOT_TICKET_SLUG, self.shape_root / "SMPL482")

    def test_launcher__a_refused_worktrees_hint_is_the_derived_line_with_run_jsons_full_base(self):
        """DS-27: the hand-run hint shows the values the launcher would make — run.json's own values would hand the Owner the line just refused."""
        self.given_briefed(branch="robowright/" + SESSION)

        code, out = self.launch("--yes")

        self.assertEqual(code, 1, out)
        self.assertIn("git -C %s worktree add -b %s %s %s" % (self.repo, SHAPE_BRANCH, self.worktree, self.base), out)

    def test_launcher__a_refused_worktrees_hint_holds_a_base_placeholder_when_run_jsons_is_not_a_full_id(self):
        """DS-28: a base_sha that is not 40 hex never reaches the hint — `<base>` stands in, so no pasted line names an ambiguous id."""
        self.given_briefed(base="abc1234")

        code, out = self.launch("--yes")

        self.assertEqual(code, 1, out)
        self.assertIn("git -C %s worktree add -b %s %s <base>" % (self.repo, SHAPE_BRANCH, self.worktree), out)

    # ------------------------------------------------------------ a shared root (worktree-shape-002 U1)

    def given_shared_root(self, root=None):
        """`other` (`<root>/other`), a second trusted checkout, and both entries declaring the root `<root>/wt`: `repo`'s
        the fixture's (`me/{ticket}/{slug}`, base `main`), `other`'s `other/{session}` on base `trunk`, a branch only
        `other` holds, so a launch that reads one repository's shape for the other's worktree refuses on its base check.
        The root has no `worktrees` component, so the launcher's late check reaches `shaped`. `root`, when given, is the
        shared root instead (DS-73 on: `<root>/worktrees/shared`)."""
        self.other = self.root / "other"
        self.other_base = self.given_repo(self.other)
        subprocess.run(GIT + ["branch", "trunk", self.other_base], cwd=self.other, check=True, capture_output=True)
        self.shared_root = self.root / "wt" if root is None else root
        self.shared_root.mkdir()
        self.shared_worktree = self.shared_root / SESSION
        self.given_owner_repos(self.repo, self.other)
        self.given_declaration(self.shared_entries())

    def shared_entries(self):
        return {str(self.repo): self.entry(root=str(self.shared_root)),
                str(self.other): self.entry(root=str(self.shared_root), branch=OTHER_SHAPE_BRANCH, base="trunk")}

    def given_third_trusted_repo(self):
        """`<root>/sample`, trusted beside `repo` and `other`, with no entry: on the convention, so no candidate."""
        third = self.root / "sample"
        self.given_repo(third)
        self.given_owner_repos(self.repo, self.other, third)
        return third

    def given_briefed_at_the_shared_root(self, **fields):
        """run.json for `other`'s session at the shared root: worktree <root>/wt/SMPL-482-x, units[0].branch
        `other/SMPL-482-x`, base_sha other's base, plus `fields`; a `repo` not among them is absent."""
        self.given_briefed(worktree=self.shared_worktree, branch=OTHER_BRANCH, base=self.other_base, **fields)

    def given_others_worktree_past_preflight(self, **fields):
        """`other`'s worktree already at <root>/wt/SMPL-482-x on `other/SMPL-482-x` at its base, as DS-47 leaves it, and
        the session implementing with a session id, plus `fields`; a `repo` not among them is absent."""
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", OTHER_BRANCH, str(self.shared_worktree), self.other_base],
                       cwd=self.other, check=True, capture_output=True)
        self.given_implementing(worktree=str(self.shared_worktree), base_sha=self.other_base,
                                unit_fields=({"branch": OTHER_BRANCH},), session_id=OLD_ID, **fields)
        self.log.write_text("")

    def repository_of(self, worktree):
        """The main checkout whose repository `worktree` is a worktree of, read from git's own common directory."""
        common = subprocess.run(["git", "-C", str(worktree), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True).stdout.strip()
        return Path(os.path.realpath(common)).parent

    def assert_names_each_candidate(self, out, *candidates):
        """The refusal line naming `run.json repo` names each candidate's path (one `refused:` line)."""
        refusal = [line for line in out.splitlines() if TIE_BREAK in line]
        for candidate in candidates:
            self.assertTrue(any(str(candidate) in line for line in refusal), f"{candidate} is not in {refusal}")

    def assert_tie_break_refused(self, code, out, *candidates):
        """The tie-break refusal, before git: exit 1, nothing at the shared place, and the `run.json repo` line naming each candidate."""
        self.assert_refused_before_git(code, out, TIE_BREAK, self.shared_worktree)
        self.assert_names_each_candidate(out, *candidates)

    def test_launcher__a_dry_run_at_a_shared_root_prints_the_line_for_the_repository_run_json_repo_names(self):
        """DS-46: at a shared root the plan is the named repository's derived line — another candidate's line names a worktree the brief did not plan."""
        self.given_shared_root()
        self.given_briefed_at_the_shared_root(repo="other")

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (OTHER_BRANCH, self.shared_worktree, self.other_base), out)
        self.assertFalse(self.shared_worktree.exists())
        self.assertEqual(self.worktree_adds(), [])

    def test_launcher__a_shared_roots_worktree_is_made_in_the_repository_run_json_repo_names_on_its_branch(self):
        """DS-47: the tracer — two repositories at one root, and the session's worktree made in the one run.json repo names; made in the other, the Worker edits the wrong repository."""
        self.given_shared_root()
        self.given_briefed_at_the_shared_root(repo="other")

        argv, out = self.start()

        self.assertTrue(argv, out)
        self.assertEqual(self.repository_of(self.shared_worktree), self.other)
        self.assertEqual(self.checked_out(self.shared_worktree), OTHER_BRANCH)
        self.assertEqual(self.rev(self.shared_worktree, "HEAD"), self.other_base)

    def test_launcher__the_first_repository_at_a_shared_root_gets_the_worktree_on_its_own_branch_when_run_json_repo_names_it(self):
        """DS-48: the chosen candidate's own shape decides branch and base — the last repository listed overwriting the place hands the first's session the second's shape."""
        self.given_shared_root()
        self.given_briefed(worktree=self.shared_worktree, repo="repo")

        argv, out = self.start()

        self.assertTrue(argv, out)
        self.assertEqual(self.repository_of(self.shared_worktree), self.repo)
        self.assertEqual(self.checked_out(self.shared_worktree), SHAPE_BRANCH)
        self.assertEqual(self.rev(self.shared_worktree, "HEAD"), self.base)

    def test_launcher__a_run_json_repo_equal_to_no_candidates_basename_is_refused_by_name_before_git(self):
        """DS-49: only a candidate's exact checkout basename picks — a repository outside the place, a name matched loosely, or robowright.json's name would pick by something other than the derived place."""
        self.given_shared_root()
        self.given_third_trusted_repo()
        for what, repo in {"a trusted repository that is no candidate": "sample",
                           "the second's basename in other letter case": "Other",
                           "the name robowright.json gives the second": "repo-1"}.items():
            with self.subTest(what):
                self.given_briefed_at_the_shared_root(repo=repo)

                code, out = self.launch("--yes")

                self.assert_tie_break_refused(code, out, self.repo, self.other)

    def test_launcher__a_run_json_repo_two_candidates_share_as_basename_is_refused_by_name_before_git(self):
        """DS-50: two checkouts with one basename at one root are no one repository — picking either makes the worktree in a checkout the Owner cannot tell apart from the other."""
        self.given_shared_root()
        twin = self.root / "elsewhere" / "other"
        self.given_repo(twin)
        self.given_owner_repos(self.repo, self.other, twin)
        self.given_declaration(dict(self.shared_entries(),
                                    **{str(twin): self.entry(root=str(self.shared_root), branch=OTHER_SHAPE_BRANCH)}))
        self.given_briefed_at_the_shared_root(repo="other")

        code, out = self.launch("--yes")

        self.assert_tie_break_refused(code, out, self.repo, self.other, twin)

    def test_launcher__a_missing_run_json_repo_at_a_shared_root_is_refused_by_name_before_git(self):
        """DS-51: run.json repo is session-written — read loosely, an absent or ill-shaped value would fall back to some candidate the brief never named."""
        self.given_shared_root()
        for what, fields in {"absent": {}, "null": {"repo": None}, "the empty string": {"repo": ""},
                             "a list": {"repo": []}}.items():
            with self.subTest(what):
                self.given_briefed_at_the_shared_root(**fields)

                code, out = self.launch("--yes")

                self.assert_tie_break_refused(code, out, self.repo, self.other)

    def test_launcher__an_unshared_place_launches_as_before_whatever_run_json_repo_holds(self):
        """DS-52: with one candidate run.json repo is not read — reading it refuses every session whose brief names its repository loosely."""
        other = self.root / "other"
        self.given_repo(other)
        self.given_owner_repos(self.repo, other)
        for what, fields in {"a trusted repository that is no candidate": {"repo": "other"},
                             "not a string": {"repo": []}, "absent": {}}.items():
            with self.subTest(what):
                self.given_briefed(**fields)

                code, out = self.plan()

                self.assertEqual(code, 0, out)
                self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, self.worktree, self.base), out)
                self.assertFalse(self.worktree.exists())
                self.assertEqual(self.worktree_adds(), [])

    def test_launcher__the_late_check_admits_a_shared_roots_worktree_of_the_repository_run_json_repo_names(self):
        """DS-53: a resume of a worktree at a shared root must pass the admission — refused there, a session made at a shared root can never be resumed."""
        self.given_shared_root()
        self.given_others_worktree_past_preflight(repo="other")

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertNotIn(OLD_SHARED_REFUSAL, out)
        self.assertIn("--resume=%s" % OLD_ID, out)

    def test_launcher__the_late_check_refuses_a_shared_roots_worktree_when_run_json_repo_names_the_other_candidate(self):
        """DS-54: an existing worktree of `other` with run.json repo naming `repo` — admitted, the session runs in a repository its brief does not name."""
        self.given_shared_root()
        self.given_others_worktree_past_preflight(repo="repo")

        code, out = self.plan("--resume")

        self.assertEqual(code, 1, out)
        self.assertIn(TIE_BREAK, out)
        self.assertNotIn("--resume=%s" % OLD_ID, out)

    def test_launcher__the_late_check_refuses_a_shared_roots_worktree_when_run_json_repo_is_absent(self):
        """DS-55: at a shared root an absent run.json repo picks nothing at the late check either — admitted, the session runs in whichever repository git lists."""
        self.given_shared_root()
        self.given_others_worktree_past_preflight()

        code, out = self.plan("--resume")

        self.assertEqual(code, 1, out)
        self.assertIn(TIE_BREAK, out)
        self.assertNotIn("--resume=%s" % OLD_ID, out)

    def test_launcher__a_tie_break_refusal_hands_over_run_jsons_own_worktree_line(self):
        """DS-56: when no candidate is chosen, no derived hint exists — a `git -C <candidate>` line hands the Owner a command in a repository nobody chose."""
        self.given_shared_root()
        self.given_third_trusted_repo()
        self.given_briefed_at_the_shared_root(repo="sample")

        code, out = self.plan()

        self.assertEqual(code, 1, out)
        self.assertIn(TIE_BREAK, out)
        self.assertIn("git worktree add -b %s %s <base>" % (OTHER_BRANCH, self.shared_worktree), out)
        self.assertNotIn("git -C %s " % self.repo, out)
        self.assertNotIn("git -C %s " % self.other, out)

    # ------------------------------------------------------------ nested roots (worktree-shape-002 U2)

    def given_roots(self, root, other_root, other_first=False):
        """The shared-root fixture's two entries with `repo`'s `root` and `other`'s `root` written as given (`other`'s
        branch `other/{session}` on base `trunk`); `other_first` lists `other`'s entry first in launch.json."""
        mine = (str(self.repo), self.entry(root=root))
        theirs = (str(self.other), self.entry(root=other_root, branch=OTHER_SHAPE_BRANCH, base="trunk"))
        self.given_declaration(dict([theirs, mine] if other_first else [mine, theirs]))

    def given_nested_root(self):
        """The shared-root fixture with `other`'s root moved to `<root>/wt/inner`, an existing folder strictly inside
        `repo`'s `<root>/wt`."""
        self.given_shared_root()
        self.inner_root = self.shared_root / "inner"
        self.inner_root.mkdir()
        self.given_roots(str(self.shared_root), str(self.inner_root))

    def test_launcher__a_session_at_a_root_holding_another_entrys_root_is_refused_by_name_before_git_in_either_order(self):
        """DS-58: a root strictly inside another entry's refuses both, whichever comes first — the outer one launching puts a worktree beside another repository's worktrees, and an order-dependent answer changes with an edit to launch.json."""
        self.given_nested_root()
        worktree = self.shared_root / SESSION
        for what, other_first in ENTRY_ORDERS.items():
            with self.subTest(what):
                self.given_roots(str(self.shared_root), str(self.inner_root), other_first)
                self.given_briefed(worktree=worktree)

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, ENTRY_REFUSAL, worktree)
                self.assertIn(str(self.repo), out)
                self.assertIn(str(self.other), out)

    def test_launcher__a_session_at_a_root_inside_another_entrys_root_is_refused_by_name_before_git_in_either_order(self):
        """DS-59: the inner root's session is refused as the outer's is — launched, its worktree sits where the other repository's sessions are made."""
        self.given_nested_root()
        worktree = self.inner_root / SESSION
        for what, other_first in ENTRY_ORDERS.items():
            with self.subTest(what):
                self.given_roots(str(self.shared_root), str(self.inner_root), other_first)
                self.given_briefed(worktree=worktree, branch=OTHER_BRANCH, base=self.other_base)

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, ENTRY_REFUSAL, worktree)
                self.assertIn(str(self.repo), out)
                self.assertIn(str(self.other), out)

    def test_launcher__a_root_that_holds_trusted_checkouts_is_not_nested_and_launches_as_before(self):
        """DS-62: holding a checkout (and so its convention root) is not nesting — refusing it forbids roots like a whole projects folder, which WS26 keeps."""
        other = self.root / "other"
        self.given_repo(other)
        self.given_owner_repos(self.repo, other)
        self.given_declaration({str(self.repo): self.entry(root=str(self.root))})
        worktree = self.root / SESSION
        self.given_briefed(worktree=worktree)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, worktree, self.base), out)
        self.assertFalse(worktree.exists())
        self.assertEqual(self.worktree_adds(), [])

    def test_launcher__an_entry_repos_does_not_list_still_refuses_the_root_that_holds_its_root(self):
        """DS-63: every other entry with a text `root` counts, trusted or not, well-formed or not — skipping it lets a key nobody launches from hide a nested root."""
        outer = self.root / "wt"
        (outer / "inner").mkdir(parents=True)
        absent = self.root / "repos" / "absent"
        entries = {"a well-formed entry": {"root": str(outer / "inner"), "branch": OTHER_SHAPE_BRANCH},
                   "an entry with a dir key and no branch": {"root": str(outer / "inner"), "dir": "x"}}
        for what, theirs in entries.items():
            with self.subTest(what):
                self.given_declaration({str(self.repo): self.entry(root=str(outer)), str(absent): theirs})
                self.given_briefed(worktree=outer / SESSION)

                code, out = self.launch("--yes")

                self.assert_refused_before_git(code, out, ENTRY_REFUSAL, outer / SESSION)
                self.assertIn(str(absent), out)

    def test_launcher__an_entry_whose_root_is_not_text_nests_nothing_and_the_other_launches_as_before(self):
        """DS-64: a `root` that is no text is no root to nest — reading it as one refuses a well-formed entry, or crashes the check."""
        self.given_shared_root()
        self.given_roots(str(self.shared_root), 7)
        self.given_briefed(worktree=self.shared_worktree)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (SHAPE_BRANCH, self.shared_worktree, self.base), out)
        self.assertFalse(self.shared_worktree.exists())
        self.assertEqual(self.worktree_adds(), [])

    def test_launcher__an_entry_whose_root_is_not_text_refuses_its_own_repositorys_launch_by_name(self):
        """DS-65: that entry is still malformed for its own repository, as DS-19 — skipped for nesting must not mean skipped."""
        self.given_shared_root()
        self.given_roots(str(self.shared_root), 7)
        worktree = self.shared_root / "inner" / SESSION
        self.given_briefed(worktree=worktree, branch=OTHER_BRANCH, base=self.other_base)

        code, out = self.launch("--yes")

        self.assert_refused_before_git(code, out, ENTRY_REFUSAL, worktree)
        self.assertIn(str(self.other), out)

    # ------------------------------------------------------------ the late check at any spelling (worktree-shape-003 U1)

    def given_worktrees_spelled_shared_root(self):
        """The shared-root fixture with its root at `<root>/worktrees/shared`: a path whose `worktrees` component
        must not skip `shaped`."""
        self.given_shared_root(root=self.shape_root / "shared")

    def given_listed_worktree(self, checkout, worktree, branch, base, **fields):
        """`worktree` made by hand in `checkout` on a new `branch` at `base`, so `checkout` lists it, and the session
        implementing in it with a session id, plus `fields`; a `repo` not among them is absent."""
        worktree.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", branch, str(worktree), base], cwd=checkout, check=True,
                       capture_output=True)
        self.given_implementing(worktree=str(worktree), base_sha=base, unit_fields=({"branch": branch},),
                                session_id=OLD_ID, **fields)
        self.log.write_text("")

    def given_convention_worktree_of_a_repository_declaring_another_root(self):
        """`repo` declaring the root `<root>/wt`, and its worktree on the convention, `<root>/repo/.worktrees/SMPL-482-x`
        on `robowright/SMPL-482-x`, made by hand. Returns the worktree."""
        self.given_declaration({str(self.repo): self.entry(root=str(self.root / "wt"))})
        worktree = self.repo / ".worktrees" / SESSION
        self.given_listed_worktree(self.repo, worktree, "robowright/" + SESSION, self.base)
        return worktree

    def run_shaped(self, worktree):
        """`role_grants.py shaped <worktree> <session dir>` as the launcher runs it, with the fixture's HOME and PATH:
        (exit code, stdout, stderr)."""
        done = subprocess.run([sys.executable, str(GRANTS_TOOL), "shaped", str(worktree), str(self.run_dir)],
                              env=self.env, cwd=self.root, capture_output=True, text=True)
        return done.returncode, done.stdout, done.stderr

    def assert_refused_at_the_late_check(self, code, out, named, worktree):
        """The late check's refusal of an existing worktree: exit 1 carrying `named`, with no git call run inside
        `worktree`, no `worktree add`, no plan and no resume."""
        self.assertEqual(code, 1, out)
        self.assertIn(named, out)
        self.assertEqual([call for call in git_calls(self.log) if runs_in(call, worktree)], [])
        self.assertEqual(self.worktree_adds(), [])
        self.assertNotIn("command:", out)
        self.assertNotIn("--resume=%s" % OLD_ID, out)

    def assert_refused_by_the_owners_rules(self, out, worktree):
        """D3's last line when `shaped` exits 2: it names `worktree` and says the Owner's worktree rules refused it, and
        no line calls the worktree the main clone."""
        last = [line for line in out.splitlines() if line.strip()][-1]
        self.assertIn(OWNER_RULES_REFUSAL, last)
        self.assertIn(str(worktree), last)
        self.assertNotIn(MAIN_CLONE_REFUSAL, out)

    def test_launcher__the_late_check_admits_a_worktrees_spelled_shared_roots_worktree_of_the_repository_run_json_repo_names(self):
        """DS-73: a resume at a shared root whose path holds a `worktrees` component passes the tie-break for the named repository — refused, such a session can never be resumed."""
        self.given_worktrees_spelled_shared_root()
        self.given_others_worktree_past_preflight(repo="other")

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertIn("--resume=%s" % OLD_ID, out)

    def test_launcher__a_worktrees_spelled_shared_roots_worktree_of_the_repository_run_json_repo_names_is_started_where_it_is(self):
        """DS-74: the admitted worktree is started in place, in the named repository — a new worktree, or the Worker in the other repository, edits work the brief did not plan (assumed Q3)."""
        self.given_worktrees_spelled_shared_root()
        self.given_others_worktree_past_preflight(repo="other")

        argv, out = self.start("--resume")

        self.assertTrue(argv, out)
        self.assertEqual(self.worktree_adds(), [])
        self.assertEqual(self.repository_of(self.shared_worktree), self.other)
        self.assertEqual((self.shared_worktree / ".claude/autonomous-run").read_text().strip(), str(self.run_dir))

    def test_launcher__the_late_check_refuses_a_worktrees_spelled_shared_roots_worktree_when_run_json_repo_names_the_other_candidate(self):
        """DS-75: the tracer — at a `worktrees`-spelled shared root, `repo` naming the candidate that does not hold the worktree is refused on its own cause; admitted by spelling, the session runs in a repository its brief does not name (assumed Q1, Q2)."""
        self.given_worktrees_spelled_shared_root()
        self.given_others_worktree_past_preflight(repo="repo")

        code, out = self.plan("--resume")

        self.assert_refused_at_the_late_check(code, out, TIE_BREAK, self.shared_worktree)
        self.assert_refused_by_the_owners_rules(out, self.shared_worktree)

    def test_launcher__the_late_check_refuses_a_worktrees_spelled_shared_roots_worktree_when_run_json_repo_is_absent(self):
        """DS-76: an absent `repo` picks no candidate at a `worktrees`-spelled shared root either — admitted, the session runs in whichever repository git lists (assumed Q1, Q2)."""
        self.given_worktrees_spelled_shared_root()
        self.given_others_worktree_past_preflight()

        code, out = self.plan("--resume")

        self.assert_refused_at_the_late_check(code, out, TIE_BREAK, self.shared_worktree)
        self.assert_refused_by_the_owners_rules(out, self.shared_worktree)

    def test_launcher__an_existing_worktree_one_level_below_a_declared_root_is_admitted_by_its_worktrees_component(self):
        """DS-79: one level below a declared root is in no declared root, which the `worktrees` component forgives — refused, a worktree made by hand under a shared root can no longer be resumed."""
        self.given_worktrees_spelled_shared_root()
        self.given_listed_worktree(self.other, self.shared_root / "sub" / SESSION, OTHER_BRANCH, self.other_base,
                                   repo="repo")

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertIn("--resume=%s" % OLD_ID, out)

    def test_launcher__an_existing_convention_worktree_of_a_repository_declaring_another_root_is_admitted(self):
        """DS-80: a `.worktrees` worktree whose repository now declares another root is in no declared root, which the component forgives — refused, every session made before the entry was written is stranded."""
        self.given_convention_worktree_of_a_repository_declaring_another_root()

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertIn("--resume=%s" % OLD_ID, out)

    def test_launcher__an_existing_worktree_in_no_declared_root_with_no_worktrees_component_is_refused_as_never_the_main_clone(self):
        """DS-81: with no `worktrees` component, in no declared root is still refused with R3.3's line — admitted, a checkout anywhere a configured repository lists becomes a Worker's worktree."""
        self.given_declaration(None)
        worktree = self.root / "elsewhere" / SESSION
        self.given_listed_worktree(self.repo, worktree, "robowright/" + SESSION, self.base)

        code, out = self.plan("--resume")

        self.assertEqual(code, 1, out)
        self.assertIn(MAIN_CLONE_REFUSAL, out)
        self.assertNotIn("--resume=%s" % OLD_ID, out)

    def test_shaped__a_worktree_in_no_declared_root_with_no_entry_refused_exits_3_with_its_refused_line(self):
        """DS-82: `shaped` tells "in no declared root" apart by exit code, not text — exit 2 here and the launcher cannot forgive it without matching refusal text."""
        worktree = self.given_convention_worktree_of_a_repository_declaring_another_root()

        code, stdout, stderr = self.run_shaped(worktree)

        self.assertEqual(code, 3, stderr)
        self.assertTrue(stderr.startswith("refused:"), stderr)
        self.assertEqual(stdout, "")

    def test_shaped__a_tie_break_refusal_at_a_shared_root_exits_2_naming_run_json_repo(self):
        """DS-83: a tie-break refusal stays exit 2 — as exit 3, a `worktrees`-spelled path would forgive it."""
        self.given_worktrees_spelled_shared_root()
        self.given_others_worktree_past_preflight(repo="repo")

        code, stdout, stderr = self.run_shaped(self.shared_worktree)

        self.assertEqual(code, 2, stderr)
        self.assertIn(TIE_BREAK, stderr)

    def test_shaped__a_shared_roots_worktree_prints_the_repository_run_json_repo_names(self):
        """DS-85: at a shared root `shaped` prints the candidate `repo` names and exits 0 — another candidate printed, the launcher admits a worktree for the wrong repository."""
        self.given_worktrees_spelled_shared_root()
        self.given_others_worktree_past_preflight(repo="other")

        code, stdout, stderr = self.run_shaped(self.shared_worktree)

        self.assertEqual(code, 0, stderr)
        self.assertEqual(stdout.splitlines(), [str(self.other)])


class LateCheckOutsideRootsTests(LauncherCase):
    """DS-77, DS-78 and DS-84 (BEHAVIORS.md): the late check on the R rows' own fixture, an existing worktree
    `<root>/worktrees/wt` of `repo` on the convention, with `other` trusted beside it and the only `worktrees` entry.
    DeclaredShapeTests' helpers, borrowed so its launcher tests do not run twice."""

    rev = WorktreeCreationTests.rev
    worktree_adds = WorktreeCreationTests.worktree_adds
    given_repo = DeclaredShapeTests.given_repo
    run_shaped = DeclaredShapeTests.run_shaped
    assert_refused_at_the_late_check = DeclaredShapeTests.assert_refused_at_the_late_check
    assert_refused_by_the_owners_rules = DeclaredShapeTests.assert_refused_by_the_owners_rules

    def setUp(self):
        LauncherCase.setUp(self)
        self.log = self.given_recording_git()
        self.given_worktree()
        self.other = self.root / "other"
        self.given_repo(self.other)
        self.given_owner_repos(self.root / "repo", self.other)

    def given_other_entry(self, **changes):
        """launch.json's `worktrees` holding `other`'s entry alone — root `<root>/elsewhere`, `other/{session}` on base
        `main`, with `changes` added — and the session implementing in the fixture's worktree with a session id."""
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir(exist_ok=True)
        entry = dict({"root": str(elsewhere), "branch": OTHER_SHAPE_BRANCH, "base": "main"}, **changes)
        self.given_launch_json(dict(LAUNCH_CONFIG, worktrees={str(self.other): entry}))
        self.given_implementing(session_id=OLD_ID)
        self.log.write_text("")

    def test_launcher__a_malformed_entry_refuses_an_existing_worktrees_spelled_worktree_in_no_declared_root_by_name(self):
        """DS-77: no candidate with an entry refused is exit 2, which no spelling forgives — admitted, a malformed entry is read as if it declared nothing (assumed Q1, Q2, Q4)."""
        self.given_other_entry(**MALFORMED["a dir key"])

        code, out = self.plan("--resume")

        self.assert_refused_at_the_late_check(code, out, ENTRY_REFUSAL, self.worktree)
        self.assert_refused_by_the_owners_rules(out, self.worktree)

    def test_launcher__an_existing_worktrees_spelled_worktree_in_no_declared_root_is_admitted_beside_a_well_formed_entry(self):
        """DS-78: a `worktrees`-spelled worktree in no declared root is admitted — refused, every R-row session stops launching once any repository declares a root (assumed Q4)."""
        self.given_other_entry()

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertIn("--resume=%s" % OLD_ID, out)

    def test_launcher__an_admission_in_no_declared_root_prints_none_of_shapeds_refusal(self):
        """DS-87: exit 3 admitted by its `worktrees` component is silent — printed, every R-row launch tells the Owner its worktree was refused."""
        self.given_other_entry()

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertFalse([line for line in out.splitlines() if line.startswith("refused:")], out)

    def test_launcher__with_no_worktrees_entry_a_worktrees_spelled_worktree_prints_none_of_shapeds_refusal(self):
        """DS-88: with no `worktrees` entry the late check is the convention's: no refusal line — printed, every launch on the convention reads as a refusal."""
        self.given_implementing(session_id=OLD_ID)

        code, out = self.plan("--resume")

        self.assertEqual(code, 0, out)
        self.assertIn("--resume=%s" % OLD_ID, out)
        self.assertFalse([line for line in out.splitlines() if line.startswith("refused:")], out)

    def test_shaped__a_worktree_in_no_declared_root_beside_a_malformed_entry_exits_2_naming_the_entry(self):
        """DS-84: no candidate with an entry refused stays exit 2 — as exit 3, a `worktrees`-spelled path would forgive a malformed entry (assumed Q4)."""
        self.given_other_entry(**MALFORMED["a dir key"])

        code, stdout, stderr = self.run_shaped(self.worktree)

        self.assertEqual(code, 2, stderr)
        self.assertIn(ENTRY_REFUSAL, stderr)


class ShapeApiTests(LauncherCase):
    """DS-38 to DS-43 (BEHAVIORS.md): role_grants' derivation called in this process, as rw-git and the dashboard will
    call it. DeclaredShapeTests' fixture, borrowed so its launcher tests do not run twice."""

    setUp = DeclaredShapeTests.setUp
    rev = DeclaredShapeTests.rev
    given_repo = DeclaredShapeTests.given_repo
    entry = DeclaredShapeTests.entry
    given_declaration = DeclaredShapeTests.given_declaration
    given_shared_root = DeclaredShapeTests.given_shared_root
    shared_entries = DeclaredShapeTests.shared_entries
    given_roots = DeclaredShapeTests.given_roots
    given_nested_root = DeclaredShapeTests.given_nested_root

    def assert_entry_refused(self, grants, repo, *named):
        """shape_of(`repo`) raises EntryRefused — the malformed-entry refusal every tool reads by name — whose text
        carries "`worktrees` entry for", `repo` and each of `named`."""
        with self.assertRaises(grants.EntryRefused) as caught:
            grants.shape_of(str(repo), [str(self.repo), str(self.other)])
        for words in (ENTRY_REFUSAL, str(repo), *named):
            self.assertIn(words, str(caught.exception))

    def test_names_of__a_slug_name_on_an_install_with_no_ticket_shape_has_no_split(self):
        """DS-38: with no ticket_regex a name is a slug, whole — a split here would invent a {ticket} the install has no shape for."""
        self.given_declaration(unit=NO_TICKET_UNIT)
        grants = in_process_grants(self)

        self.assertIsNone(grants.names_of("export-csv"))

    def test_names_of__a_name_slug_regex_refuses_on_an_install_with_no_ticket_shape_is_refused(self):
        """DS-39: with no ticket_regex a name slug_regex refuses is no unit name — accepting it lets any directory name a branch."""
        self.given_declaration(unit=NO_TICKET_UNIT)
        grants = in_process_grants(self)

        with self.assertRaises(grants.Refused):
            grants.names_of(SESSION)

    def test_place_of__a_declared_repository_derives_its_root_and_filled_branch(self):
        """DS-40: place_of is the one derivation the launcher, rw-git and the dashboard share — a different answer here splits their idea of a session's branch."""
        grants = in_process_grants(self)

        self.assertEqual(grants.place_of(str(self.repo), SESSION, [str(self.repo)]), (str(self.worktree), SHAPE_BRANCH))

    def test_shape_of__a_repository_with_no_entry_has_the_convention(self):
        """DS-41: no entry is the convention, unchecked — anything else changes every repository that declared nothing (assumed Q4)."""
        self.given_declaration(worktrees=None)
        grants = in_process_grants(self)

        shape = grants.shape_of(str(self.repo), [str(self.repo)])

        self.assertEqual((shape.root, shape.branch, shape.base), (f"{self.repo}/.worktrees", "robowright/{session}", None))

    def test_place_of__a_session_placeholder_alone_works_on_an_install_with_no_ticket_shape(self):
        """DS-42: {session} needs no split — refusing it with no ticket_regex leaves such an install no declared branch at all."""
        self.given_declaration({str(self.repo): self.entry(branch="me/{session}")}, unit=NO_TICKET_UNIT)
        grants = in_process_grants(self)

        self.assertEqual(grants.place_of(str(self.repo), "export-csv", [str(self.repo)]),
                         (str(self.shape_root / "export-csv"), "me/export-csv"))

    def test_place_of__a_home_relative_root_is_expanded(self):
        """DS-43: `root` may be written `~/` — left unexpanded, the worktree would be a relative path under whatever folder the tool ran in."""
        (self.home / "worktrees").mkdir()
        self.given_declaration({str(self.repo): self.entry(root="~/worktrees")})
        grants = in_process_grants(self)

        self.assertEqual(grants.place_of(str(self.repo), SESSION, [str(self.repo)]),
                         (str(self.home / "worktrees" / SESSION), SHAPE_BRANCH))

    def test_shape_of__two_entries_declaring_the_same_root_both_keep_it(self):
        """DS-57: equal roots are a shared root, not a nested one — read as nested, every repository sharing one root is refused. Guards the nesting check against refusing equal roots."""
        self.given_shared_root()
        grants = in_process_grants(self)
        trusted = [str(self.repo), str(self.other)]

        first = grants.shape_of(str(self.repo), trusted)
        second = grants.shape_of(str(self.other), trusted)

        self.assertEqual((first.root, second.root), (str(self.shared_root), str(self.shared_root)))

    # ------------------------------------------------------------ nested roots (worktree-shape-002 U2)

    def test_shape_of__a_root_strictly_inside_another_entrys_refuses_both_entries_each_naming_the_other(self):
        """DS-60: each nested entry is an EntryRefused naming the other, in either order — a bare Refused stops every repository's launch, and an answer that hangs on entry order changes with an edit to launch.json."""
        self.given_nested_root()
        grants = in_process_grants(self)
        cases = (("repo's entry first", False, self.repo, self.other),
                 ("repo's entry first", False, self.other, self.repo),
                 ("other's entry first", True, self.repo, self.other),
                 ("other's entry first", True, self.other, self.repo))
        for what, other_first, refused, named in cases:
            with self.subTest(what, refused=refused.name):
                self.given_roots(str(self.shared_root), str(self.inner_root), other_first)

                self.assert_entry_refused(grants, refused, str(named))

    def test_shape_of__a_root_spelled_in_other_letter_case_inside_its_root_still_refuses_the_entry(self):
        """DS-66: letter case never separates two spellings of one folder — compared as text, `<root>/WT/inner` hides inside `<root>/wt` on a volume that folds case. Runs only where the scratch volume folds case (probed: `<root>/WT` is `<root>/wt`); skipped elsewhere, where they are two folders."""
        self.given_nested_root()
        folded = self.root / "WT"
        if not (folded.exists() and os.path.samefile(folded, self.shared_root)):
            self.skipTest("the scratch volume tells WT from wt, so the two spellings name two folders")
        self.given_roots(str(self.shared_root), str(folded / "inner"))
        grants = in_process_grants(self)

        self.assert_entry_refused(grants, self.repo, str(self.other))

    def test_shape_of__a_root_two_folders_inside_another_entrys_refuses_both_entries(self):
        """DS-67: inside is any parent folder, not only the nearest — checking the parent alone lets a root two folders down through."""
        self.given_shared_root()
        deeper = self.shared_root / "inner" / "deeper"
        deeper.mkdir(parents=True)
        self.given_roots(str(self.shared_root), str(deeper))
        grants = in_process_grants(self)
        for refused, named in ((self.repo, self.other), (self.other, self.repo)):
            with self.subTest(refused=refused.name):
                self.assert_entry_refused(grants, refused, str(named))

    def test_shape_of__a_sibling_root_whose_name_begins_with_another_entrys_root_is_not_nested(self):
        """DS-68: `<root>/wt2` is beside `<root>/wt`, not in it — a prefix compare of the spellings refuses two unrelated entries."""
        self.given_shared_root()
        sibling = self.root / "wt2"
        sibling.mkdir()
        self.given_roots(str(self.shared_root), str(sibling))
        grants = in_process_grants(self)
        trusted = [str(self.repo), str(self.other)]

        first = grants.shape_of(str(self.repo), trusted)
        second = grants.shape_of(str(self.other), trusted)

        self.assertEqual((first.root, second.root), (str(self.shared_root), str(sibling)))

    def test_shape_of__a_root_reached_through_a_link_inside_its_root_still_refuses_the_entry(self):
        """DS-69: the other root is compared where it really is — compared as spelled, a link above it hides a nested root."""
        self.given_nested_root()
        link = self.root / "wt-link"
        link.symlink_to(self.shared_root)
        self.given_roots(str(self.shared_root), str(link / "inner"))
        grants = in_process_grants(self)

        self.assert_entry_refused(grants, self.repo, str(self.other))

    def test_shape_of__another_entrys_root_that_is_itself_a_link_into_its_root_still_refuses_the_entry(self):
        """DS-72: the other root is resolved before its parents are walked — walked as spelled, a root that is a link to a folder inside this root has parents outside it."""
        self.given_nested_root()
        alias = self.root / "wt-alias"
        alias.symlink_to(self.inner_root)
        self.given_roots(str(self.shared_root), str(alias))
        grants = in_process_grants(self)

        self.assert_entry_refused(grants, self.repo, str(self.other))

    def test_shape_of__a_home_relative_root_inside_its_root_still_refuses_the_entry(self):
        """DS-70: the other root is `~/`-expanded first — left as written, `~/wt/inner` is a relative spelling that is inside nothing."""
        self.given_shared_root()
        home_root = self.home / "wt"
        (home_root / "inner").mkdir(parents=True)
        self.given_roots(str(home_root), "~/wt/inner")
        grants = in_process_grants(self)

        self.assert_entry_refused(grants, self.repo, str(self.other))

    def test_shape_of__roots_that_do_not_exist_yet_nested_one_inside_the_other_refuse_both_entries(self):
        """DS-71: a root git has not made yet still nests — comparing only folders that exist lets both through until the first worktree is made."""
        self.given_shared_root()
        later = self.root / "later"
        self.given_roots(str(later), str(later / "inner"))
        grants = in_process_grants(self)
        for refused, named in ((self.repo, self.other), (self.other, self.repo)):
            with self.subTest(refused=refused.name):
                self.assert_entry_refused(grants, refused, str(named))


class DeclaredDirectTests(LauncherCase):
    """DS-29 to DS-32 (BEHAVIORS.md): DL's fixture and helpers, borrowed so the DL tests do not run twice, with the brief's
    declaration for the repository, its default branch named main, and the session name as --slug."""

    with_projects_root = DirectLaunchTests.with_projects_root
    given_registering_stub = DirectLaunchTests.given_registering_stub
    rev = DirectLaunchTests.rev
    direct = DirectLaunchTests.direct
    started_argv = DirectLaunchTests.started_argv
    worktree_adds = DirectLaunchTests.worktree_adds
    repository_calls = DirectLaunchTests.repository_calls
    assert_refused = DirectLaunchTests.assert_refused
    given_repo = DeclaredShapeTests.given_repo

    def setUp(self):
        DirectLaunchTests.setUp(self)
        subprocess.run(GIT + ["branch", "-M", "main"], cwd=self.repo, check=True, capture_output=True)
        self.shape_root = self.root / "worktrees"
        self.shape_root.mkdir()
        self.worktree = self.shape_root / SESSION
        entry = {"root": str(self.shape_root), "branch": "me/{ticket}/{slug}", "base": "main"}
        self.given_launch_json(dict(LAUNCH_CONFIG, unit=SHAPE_UNIT, projects_root=str(self.projects),
                                    worktrees={str(self.repo): entry}))

    def values(self, **values):
        found = {"project": self.project, "slug": SESSION, "repo": self.repo, "base": self.base, "briefing": self.briefing}
        found.update(values)
        return found

    def test_direct__the_worktree_is_made_at_the_declared_root_on_the_derived_branch_from_the_base(self):
        """DS-29: --direct honours the shape — a build made at <repo>/.worktrees on robowright/<slug> is not where rw-git or the dashboard look for it."""
        code, out = self.direct("--yes")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.base)
        branch = subprocess.run(["git", "-C", str(self.worktree), "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True)
        self.assertEqual(branch.stdout.strip(), SHAPE_BRANCH)
        add = self.worktree_adds()
        self.assertEqual(len(add), 1, add)
        self.assertEqual(add[0][add[0].index("add"):],
                         ["add", "--no-checkout", "-b", SHAPE_BRANCH, "--end-of-options", str(self.worktree), self.base])
        self.assertEqual(self.cwd_file.read_text().strip(), str(self.worktree))

    def test_direct__the_builds_worktree_at_the_declared_root_is_reused(self):
        """DS-30: a second --direct finds the build's worktree at the shape — looking only at the convention would refuse it as a branch with no worktree."""
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", SHAPE_BRANCH, str(self.worktree), self.base], cwd=self.repo,
                       check=True, capture_output=True)

        code, out = self.direct("--yes")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.worktree_adds(), [])
        self.assertEqual(self.cwd_file.read_text().strip(), str(self.worktree))

    def test_direct__a_slug_with_no_ticket_split_is_refused_where_the_branch_names_ticket_and_slug(self):
        """DS-31: a --slug in_unit_form accepts whole has no {ticket} — filling it anyway would make up a branch."""
        code, out = self.direct("--dry-run", slug="export-csv")

        self.assert_refused(code, out, NOT_TICKET_SLUG, before_git=True)

    def test_direct__a_base_that_is_not_an_ancestor_of_the_declared_base_is_refused(self):
        """DS-32: --direct's --base is held to the declared base as run.json's base_sha is — a build off main would start from history main never had (assumed Q6)."""
        off = subprocess.run(GIT + ["commit-tree", "-p", self.base, "-m", "off main", self.base + "^{tree}"], cwd=self.repo,
                             check=True, capture_output=True, text=True).stdout.strip()

        code, out = self.direct("--dry-run", base=off)

        self.assert_refused(code, out, "is not an ancestor of main")

    def test_direct__a_root_nested_with_another_entrys_root_is_refused_by_name_before_git(self):
        """DS-61: --direct reads the shape through the same check, whichever of the two roots is its own — a direct build at a nested root puts a worktree among another repository's."""
        other = self.root / "other"
        self.given_repo(other)
        self.given_owner_repos(self.repo, other)
        outer = self.root / "wt"
        inner = outer / "inner"
        inner.mkdir(parents=True)
        cases = {"its root holds the other's": (outer, inner), "its root is inside the other's": (inner, outer)}
        for what, (root, other_root) in cases.items():
            with self.subTest(what):
                worktrees = {str(self.repo): {"root": str(root), "branch": "me/{ticket}/{slug}", "base": "main"},
                             str(other): {"root": str(other_root), "branch": OTHER_SHAPE_BRANCH, "base": "main"}}
                self.given_launch_json(dict(LAUNCH_CONFIG, unit=SHAPE_UNIT, projects_root=str(self.projects),
                                            worktrees=worktrees))
                self.log.write_text("")

                code, out = self.direct("--dry-run")

                self.assert_refused(code, out, ENTRY_REFUSAL, before_git=True)


class UnitNameVectorTests(LauncherCase):
    """DS-33 to DS-37 (BEHAVIORS.md): the launcher's in_unit_form and role_grants.names_of hold the one list in
    unit-names.json to the same verdicts under its unit block. The launcher half reads in_unit_form's verdict where
    `--direct --slug` prints it; DL's fixture and helpers, borrowed so the DL tests do not run twice."""

    with_projects_root = DirectLaunchTests.with_projects_root
    given_registering_stub = DirectLaunchTests.given_registering_stub
    rev = DirectLaunchTests.rev
    values = DirectLaunchTests.values
    direct = DirectLaunchTests.direct

    def setUp(self):
        DirectLaunchTests.setUp(self)
        self.vector = json.loads(UNIT_NAMES.read_text())
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        self.given_launch_json(dict(config, unit=self.vector["unit"]))

    def names(self, verdict, split=None):
        return [case for case in self.vector["names"] if case["verdict"] == verdict
                and (split is None or (case["split"] == "whole") == (split == "whole"))]

    def test_launcher__in_unit_form_accepts_each_name_the_shared_vector_accepts(self):
        """DS-33: the launcher's reading of a name is the reference names_of follows — a vector that disagreed with it would hold the twin to the wrong answer."""
        for case in self.names("accept"):
            with self.subTest(name=case["name"]):
                code, out = self.direct("--dry-run", slug=case["name"])

                self.assertEqual(code, 0, out)
                self.assertNotIn("--slug must be a unit name", out)

    def test_launcher__in_unit_form_rejects_each_name_the_shared_vector_rejects(self):
        """DS-34: in_unit_form rejects what the vector rejects — the twin is held to these verdicts, so a wrong one here is a wrong one there."""
        for case in self.names("reject"):
            with self.subTest(name=case["name"]):
                code, out = self.direct("--dry-run", slug=case["name"])

                self.assertEqual(code, 1, out)
                self.assertIn("--slug must be a unit name on this install", out)

    def test_names_of__splits_each_shared_ticket_slug_name_where_in_unit_form_does(self):
        """DS-35: names_of splits at in_unit_form's hyphen — a different split gives rw-git and the launcher two branches for one session."""
        grants = in_process_grants(self)
        for case in self.names("accept", split="pair"):
            with self.subTest(name=case["name"]):
                self.assertEqual(grants.names_of(case["name"]), tuple(case["split"]))

    def test_names_of__accepts_each_shared_whole_slug_name_with_no_split(self):
        """DS-36: a name slug_regex matches whole is accepted before any split — splitting it fills {ticket} for a name in_unit_form read as no ticket."""
        grants = in_process_grants(self)
        for case in self.names("accept", split="whole"):
            with self.subTest(name=case["name"]):
                self.assertIsNone(grants.names_of(case["name"]))

    def test_names_of__refuses_each_name_the_shared_vector_rejects(self):
        """DS-37: names_of refuses what in_unit_form refuses — accepting more lets a name the launcher never takes derive a branch in rw-git."""
        grants = in_process_grants(self)
        for case in self.names("reject"):
            with self.subTest(name=case["name"]):
                with self.assertRaises(grants.Refused):
                    grants.names_of(case["name"])


# A project's declared base (PB-L rows, BEHAVIORS.md): a project's robowright.json declares its project branch for a
# repository as `base`, and the launcher refuses a session's base_sha that branch does not hold.
PROJECT_BRANCH = "integration/sample"


class ProjectBaseLaunchTests(LauncherCase):
    """PB-L rows (BEHAVIORS.md): role_grants.py, which plans and makes a session's worktree, also holds base_sha to the
    project's declared base for the repository, beside the `worktrees` base, never in its place. The session
    sample-001-x falls in project `sample`; `repo` is on main (the base, then main's tip), and integration/sample is
    one commit past the base that main lacks (the project tip)."""

    rev = WorktreeCreationTests.rev
    worktree_adds = WorktreeCreationTests.worktree_adds
    assert_refused_after_reads = DeclaredShapeTests.assert_refused_after_reads

    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        subprocess.run(GIT + ["init", "-q", "-b", "main", str(self.repo)], check=True, capture_output=True)
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "base"], cwd=self.repo, check=True, capture_output=True)
        self.base = self.rev(self.repo, "HEAD")
        subprocess.run(GIT + ["commit", "-q", "--allow-empty", "-m", "main after the base"], cwd=self.repo, check=True,
                       capture_output=True)
        self.main_tip = self.rev(self.repo, "HEAD")
        self.project_tip = subprocess.run(GIT + ["commit-tree", "-p", self.base, "-m", "project work", self.base + "^{tree}"],
                                          cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()
        subprocess.run(GIT + ["branch", PROJECT_BRANCH, self.project_tip], cwd=self.repo, check=True, capture_output=True)
        self.settings = self.root / "owner-projects" / "sample" / "robowright.json"
        self.worktree = self.repo / ".worktrees" / SLUG
        self.log = self.given_recording_git()

    # ------------------------------------------------------------ given

    def given_declared(self, *base):
        """Project `sample`'s robowright.json naming `repo` as sample-repo; its entry declares `base` when one is given,
        None writing `"base": null`."""
        entry = {"name": "sample-repo", "path": str(self.repo)}
        if base:
            entry["base"] = base[0]
        self.settings.write_text(json.dumps({"repos": [entry]}) + "\n")

    def given_worktrees_base(self):
        """launch.json's `worktrees` entry for `repo`: root <root>/worktrees, branch robowright/{session}, base main."""
        root = self.root / "worktrees"
        root.mkdir()
        self.given_launch_json(dict(LAUNCH_CONFIG, worktrees={
            str(self.repo): {"root": str(root), "branch": "robowright/{session}", "base": "main"}}))
        self.worktree = root / SLUG

    def given_briefed(self, base_sha):
        self.given_run(worktree=str(self.worktree), base_sha=base_sha, unit_fields=({"branch": BRANCH},))
        self.log.write_text("")

    # ------------------------------------------------------------ rows

    def test_launcher__a_base_sha_off_the_projects_declared_base_is_refused_naming_the_branch_and_the_settings(self):
        """PB-L1: base_sha main's tip, which integration/sample does not hold, makes nothing, naming the branch and the project's robowright.json — the unit is built off history the project branch never had, and lands on it as a revert (U1 rule 4, assumed Q12)."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.main_tip)

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, PROJECT_BRANCH)
        self.assertIn(str(self.settings), out)

    def test_launcher__a_dry_run_off_the_declared_base_is_refused_too(self):
        """PB-L2: the same session's dry run exits 1 naming the branch and the project's robowright.json, with no worktree — the Lead's dry run shows a plan the real launch refuses (U1 rule 4, assumed Q12)."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.main_tip)

        code, out = self.plan()

        self.assertEqual(code, 1, out)
        self.assertIn(PROJECT_BRANCH, out)
        self.assertIn(str(self.settings), out)
        self.assertFalse(self.worktree.exists())

    def test_role_grants__plans_no_worktree_off_the_declared_base(self):
        """PB-L3: role_grants.py worktree <session> plan exits 2 naming the branch and the project's robowright.json — the refusal lives only in the launcher, and the tool the Owner can run by hand plans the worktree (D17, assumed Q12)."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.main_tip)

        done = subprocess.run([sys.executable, str(GRANTS_TOOL), "worktree", str(self.run_dir), "plan"], env=self.env,
                              capture_output=True, text=True)

        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn(PROJECT_BRANCH, done.stderr)
        self.assertIn(str(self.settings), done.stderr)

    def test_launcher__a_base_sha_on_the_declared_base_is_planned_as_today(self):
        """PB-L4: base_sha the project tip, on integration/sample and not on main, is planned with WT-1's line — a brief cut off the project branch is refused (U1 rule 5)."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.project_tip)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.project_tip), out)

    def test_launcher__a_project_declaring_no_base_is_planned_as_today(self):
        """PB-L5: with no `base` key, or `base` null, base_sha main's tip is planned with WT-1's line — a project with no declaration is held to a branch it never named (U1 rules 5 and 1)."""
        for what, declared in (("no base key", ()), ("base null", (None,))):
            with self.subTest(what):
                self.given_declared(*declared)
                self.given_briefed(self.main_tip)

                code, out = self.plan()

                self.assertEqual(code, 0, out)
                self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.main_tip), out)

    def test_launcher__a_worktrees_base_is_still_checked_beside_the_declared_base(self):
        """PB-L6: with a `worktrees` base of main, base_sha the project tip, on integration/sample but not main, makes nothing and names the `worktrees` base — the declared base replaces the Owner's own check (U1 rule 5; DS-11's text)."""
        self.given_worktrees_base()
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.project_tip)

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, "the `worktrees` base")

    def test_launcher__a_base_sha_on_the_worktrees_base_but_off_the_declared_base_is_refused(self):
        """PB-L7: with a `worktrees` base of main, base_sha main's tip, off integration/sample, makes nothing, naming the branch and the project's robowright.json — the `worktrees` check passing skips the declared one (U1 rules 4 and 5, assumed Q12)."""
        self.given_worktrees_base()
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.main_tip)

        code, out = self.launch("--yes")

        self.assert_refused_after_reads(code, out, PROJECT_BRANCH)
        self.assertIn(str(self.settings), out)

    def test_launcher__a_base_sha_on_both_bases_is_planned(self):
        """PB-L8: with a `worktrees` base of main, base_sha the base, on main and on integration/sample, is planned at the shape's path — the two checks together refuse a base both hold (U1 rule 5; DS-1's line)."""
        self.given_worktrees_base()
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.base)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.base), out)

    # ------------------------------------------------------------ the protected_branches note (U2 rule 10)

    def protected_lines(self, out):
        """The lines of `out` that name `protected_branches`."""
        return [line for line in out.splitlines() if "protected_branches" in line]

    def given_protected(self, *patterns):
        """launch.json's `protected_branches` for `repo`: `patterns`."""
        self.given_launch_json(dict(LAUNCH_CONFIG, protected_branches={str(self.repo): list(patterns)}))

    def test_launcher__a_dry_run_notes_a_declared_base_no_protected_pattern_covers(self):
        """PB-L9: integration/sample declared, which no default pattern covers, base_sha the project tip: exit 0, the worktree line, and exactly one line naming `protected_branches`, integration/sample and the repository — the Lead never learns a session in the main checkout could commit on the project branch (U2 rule 10; D18; assumed Q9)."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.project_tip)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.project_tip), out)
        lines = self.protected_lines(out)
        self.assertEqual(len(lines), 1, out)
        self.assertIn(PROJECT_BRANCH, lines[0])
        self.assertIn(str(self.repo), lines[0])

    def test_role_grants__the_worktree_plan_carries_the_protected_branches_note(self):
        """PB-L10: role_grants.py worktree <session> plan exits 0 and its stdout carries the one note line naming integration/sample — the note lives only in the launcher, which D18 keeps unedited (U2 rule 10; D18)."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.project_tip)

        done = subprocess.run([sys.executable, str(GRANTS_TOOL), "worktree", str(self.run_dir), "plan"], env=self.env,
                              capture_output=True, text=True)

        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = self.protected_lines(done.stdout)
        self.assertEqual(len(lines), 1, done.stdout)
        self.assertIn(PROJECT_BRANCH, lines[0])

    def test_launcher__a_launch_off_an_unprotected_declared_base_is_not_refused(self):
        """PB-L11: the same session launched with --yes starts, its worktree at the project tip — the note refuses the launch (U2 rule 10: "the launch is not refused")."""
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.project_tip)

        argv, out = self.start()

        self.assertTrue(argv, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.project_tip)

    def test_launcher__a_declared_base_a_protected_branches_pattern_covers_prints_no_note(self):
        """PB-L12: `protected_branches` for repo holding `integration/*`: the dry run exits 0 and no line names `protected_branches` or integration/sample — the Lead is told to add an entry already there (U2 rule 10: "When a pattern covers it ... the output is today's")."""
        self.given_protected("integration/*")
        self.given_declared(PROJECT_BRANCH)
        self.given_briefed(self.project_tip)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.protected_lines(out), [])
        self.assertNotIn(PROJECT_BRANCH, out)

    def test_launcher__a_declared_base_a_default_pattern_covers_prints_no_note(self):
        """PB-L13: release/sample declared, which the broker's default `release/*` covers: the dry run exits 0 and no line names `protected_branches` or release/sample — the note ignores the patterns rw_git.protected_patterns returns but the Owner's list (U2 rule 10; D18: "rw_git.protected_patterns")."""
        subprocess.run(GIT + ["branch", "release/sample", self.project_tip], cwd=self.repo, check=True, capture_output=True)
        self.given_declared("release/sample")
        self.given_briefed(self.project_tip)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.protected_lines(out), [])
        self.assertNotIn("release/sample", out)

    def test_launcher__a_project_declaring_no_base_prints_no_note(self):
        """PB-L14: no declaration, base_sha main's tip: the dry run exits 0 and no line names `protected_branches` — a project with no declared base sees a new line (U2 rule 10: "or no base is declared, the output is today's")."""
        self.given_declared()
        self.given_briefed(self.main_tip)

        code, out = self.plan()

        self.assertEqual(code, 0, out)
        self.assertEqual(self.protected_lines(out), [])


class ProjectBaseDirectLaunchTests(LauncherCase):
    """PB-L15 to PB-L23 (BEHAVIORS.md): DL's fixture and helpers, borrowed so the DL tests do not run twice. `repo` on
    main: the base, then main's tip; integration/sample one commit past the base that main lacks (the project tip);
    project `sample`, the build's --project, naming `repo` in owner-projects/sample/robowright.json with the row's base."""

    with_projects_root = DirectLaunchTests.with_projects_root
    given_registering_stub = DirectLaunchTests.given_registering_stub
    rev = DirectLaunchTests.rev
    values = DirectLaunchTests.values
    direct = DirectLaunchTests.direct
    grants_tool = DirectLaunchTests.grants_tool
    started_argv = DirectLaunchTests.started_argv
    worktree_adds = DirectLaunchTests.worktree_adds
    repository_calls = DirectLaunchTests.repository_calls
    assert_refused = DirectLaunchTests.assert_refused
    protected_lines = ProjectBaseLaunchTests.protected_lines

    def setUp(self):
        DirectLaunchTests.setUp(self)
        subprocess.run(GIT + ["branch", "-M", "main"], cwd=self.repo, check=True, capture_output=True)
        self.main_tip = self.rev(self.repo, "HEAD")
        self.project_tip = subprocess.run(GIT + ["commit-tree", "-p", self.base, "-m", "project work", self.base + "^{tree}"],
                                          cwd=self.repo, check=True, capture_output=True, text=True).stdout.strip()
        subprocess.run(GIT + ["branch", PROJECT_BRANCH, self.project_tip], cwd=self.repo, check=True, capture_output=True)
        self.settings = self.project / "robowright.json"

    def given_declared(self, *base):
        """Project `sample`'s robowright.json naming `repo` as sample-repo; its entry declares `base` when one is given."""
        entry = {"name": "sample-repo", "path": str(self.repo)}
        if base:
            entry["base"] = base[0]
        self.settings.write_text(json.dumps({"repos": [entry]}) + "\n")

    def given_protected(self, *patterns):
        """launch.json's `protected_branches` for `repo`: `patterns`, beside the fixture's settings."""
        config = json.loads((self.home / ".claude/robowright/launch.json").read_text())
        self.given_launch_json(dict(config, protected_branches={str(self.repo): list(patterns)}))

    # ------------------------------------------------------------ the declared base (U2 rule 9)

    def test_direct__a_base_off_the_projects_declared_base_is_refused_naming_the_branch_and_the_settings(self):
        """PB-L15: --base main's tip, which integration/sample does not hold, on a dry run: exit 1, naming integration/sample and the project's robowright.json, nothing made or started — a direct build is cut off history the project branch never had (U2 rule 9 with U1 rule 4; U1's Q12)."""
        self.given_declared(PROJECT_BRANCH)

        code, out = self.direct("--dry-run", base=self.main_tip)

        self.assert_refused(code, out, PROJECT_BRANCH)
        self.assertIn(str(self.settings), out)
        self.assertFalse(self.worktree.exists())

    def test_direct__a_launch_off_the_declared_base_makes_nothing(self):
        """PB-L16: the same with --yes: exit 1, naming integration/sample and the settings, no worktree, no branch, nothing started — the refusal is only a dry run's (U2 rule 9 with U1 rule 4)."""
        self.given_declared(PROJECT_BRANCH)

        code, out = self.direct("--yes", base=self.main_tip)

        self.assert_refused(code, out, PROJECT_BRANCH)
        self.assertIn(str(self.settings), out)
        self.assertFalse(self.worktree.exists())
        self.assertNotEqual(subprocess.run(["git", "-C", str(self.repo), "rev-parse", "--verify", "--quiet", "refs/heads/" + BRANCH],
                                           capture_output=True).returncode, 0)

    def test_role_grants__plans_no_direct_worktree_off_the_declared_base(self):
        """PB-L17: role_grants.py direct <project> <repo> <slug> <main's tip> <briefing> plan exits 2, its stderr naming integration/sample and the settings — the refusal lives in the launcher, not in role_grants.py (U2 rule 9; D17)."""
        self.given_declared(PROJECT_BRANCH)

        done = self.grants_tool("direct", str(self.project), str(self.repo), SLUG, self.main_tip, str(self.briefing), "plan")

        self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertIn(PROJECT_BRANCH, done.stderr)
        self.assertIn(str(self.settings), done.stderr)

    def test_direct__a_base_on_the_declared_base_is_planned(self):
        """PB-L18: --base the project tip: the dry run exits 0 with DL-12's worktree line from the project tip — a build cut off the project branch is refused (U2 rule 9 with U1 rule 5)."""
        self.given_declared(PROJECT_BRANCH)

        code, out = self.direct("--dry-run", base=self.project_tip)

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.project_tip), out)

    def test_direct__a_project_declaring_no_base_is_planned_as_today(self):
        """PB-L19: no declaration, --base main's tip: the dry run exits 0 with DL-12's line from main's tip — a project with no declared base is held to a branch (U2 rule 9 with U1 rule 5)."""
        self.given_declared()

        code, out = self.direct("--dry-run", base=self.main_tip)

        self.assertEqual(code, 0, out)
        self.assertIn("worktree add -b %s %s %s" % (BRANCH, self.worktree, self.main_tip), out)

    # ------------------------------------------------------------ the protected_branches note (U2 rule 10)

    def test_direct__a_dry_run_notes_a_declared_base_no_protected_pattern_covers(self):
        """PB-L20: integration/sample declared and uncovered, --base the project tip: exit 0 and exactly one line naming `protected_branches`, integration/sample and the repository — the Lead never learns the project branch is writable from the main checkout (U2 rule 10; D18; assumed Q9)."""
        self.given_declared(PROJECT_BRANCH)

        code, out = self.direct("--dry-run", base=self.project_tip)

        self.assertEqual(code, 0, out)
        lines = self.protected_lines(out)
        self.assertEqual(len(lines), 1, out)
        self.assertIn(PROJECT_BRANCH, lines[0])
        self.assertIn(str(self.repo), lines[0])

    def test_direct__a_launch_that_makes_the_worktree_carries_the_note_and_starts(self):
        """PB-L21: the same with --yes: exit 0, the worktree at the project tip, the build started, and the note line in the output — the note refuses the launch, or is shown only on a dry run (U2 rule 10; D18: "on every direct launch that makes a worktree")."""
        self.given_declared(PROJECT_BRANCH)

        code, out = self.direct("--yes", base=self.project_tip)

        self.assertEqual(code, 0, out)
        self.assertEqual(self.rev(self.worktree, "HEAD"), self.project_tip)
        self.assertIsNotNone(self.started_argv(), out)
        self.assertEqual(len(self.protected_lines(out)), 1, out)

    def test_direct__a_reused_worktree_prints_no_note(self):
        """PB-L22: the build's worktree already at the convention path on its branch: the dry run exits 0 and no line names `protected_branches` — the note repeats on every relaunch of a build (D18: "a reused worktree prints none")."""
        self.given_declared(PROJECT_BRANCH)
        subprocess.run(GIT + ["worktree", "add", "-q", "-b", BRANCH, str(self.worktree), self.project_tip], cwd=self.repo,
                       check=True, capture_output=True)

        code, out = self.direct("--dry-run", base=self.project_tip)

        self.assertEqual(code, 0, out)
        self.assertEqual(self.protected_lines(out), [])

    def test_direct__a_declared_base_a_protected_branches_pattern_covers_prints_no_note(self):
        """PB-L23: `protected_branches` for repo holding `integration/*`: the dry run exits 0 and no line names `protected_branches` — the Lead is told to add an entry already there (U2 rule 10)."""
        self.given_protected("integration/*")
        self.given_declared(PROJECT_BRANCH)

        code, out = self.direct("--dry-run", base=self.project_tip)

        self.assertEqual(code, 0, out)
        self.assertEqual(self.protected_lines(out), [])


if __name__ == "__main__":
    unittest.main()
