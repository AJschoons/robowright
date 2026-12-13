#!/usr/bin/env python3
"""
friction.py — gathers friction entries: what cost a Robowright Session, a direct build or a Lead time.

    friction.py gather [--sessions-root=DIR] [--projects-root=DIR] [--friction-root=DIR] [--accounting-root=DIR] [--all]
    friction.py issue new      [--friction-root=DIR] --title=T --kind=env|robowright|process --cause=C
    friction.py issue link     [--friction-root=DIR] --id=I<n> (--file=PATH --entry=F<n> | --session=NAME --signal=TYPE)
    friction.py issue resolve  [--friction-root=DIR] --id=I<n> --fix=REF --date=YYYY-MM-DD
    friction.py issue wont-fix [--friction-root=DIR] --id=I<n> --fix=REF --date=YYYY-MM-DD

gather prints one JSON object and writes nothing: the entries below, each with its standing against the
known-issues register (new, open, history, recurrence, wont-fix; history and wont-fix only with --all),
the signals each session directory's run.json and events.jsonl and the accounting ledger show, the
session directories it could not read, and each issue with its minutes summed over its shown entries.
`issue` is the register's only writer: <friction root>/issues.json, validated first, written atomically,
printed as {"issue": ...}. resolve and wont-fix close an open issue only; on a resolved or wont-fix
issue they refuse. A refusal exits 2 with one `refused:` line on stderr and writes nothing; a
register that is not valid JSON or not schema 1 refuses every command that reads it.

Files gather reads for entries, each only when it is a regular file reached
through no link: <sessions root>/*/HANDBACK.md and INTAKE.md, <projects root>/*/prs/*.md (a direct
build's change description), <friction root>/*/FRICTION.md (a Lead's log). In the first three the
friction section starts at a `## Friction` or `## <n>. System friction` heading and ends at the next
`#` or `##` heading; a Lead's log is all section. Prose in a section outside an entry is ignored, so
`None.` is zero entries; a field line outside an entry is reported.

The entry form, the one every friction section and Lead log uses:

    ### F1 · 2026-01-31 · env|robowright|process · optional short title
    - **Minutes lost:** 15 | unknown
    - **Owner minutes:** 5 | unknown          (optional; absent is "not given", never zero)
    - **What happened:** one line; a longer value continues on lines indented two spaces
    - **Cause:** text | unknown
    - **Evidence:** a path | unknown
    - **Suggested fix:** text | unknown
    - **Copies:** F2                           (INTAKE.md only: the HANDBACK.md entry it copies)

Minutes are your best estimate; write `unknown` only when you cannot estimate within a factor of two.

An entry ends at a blank line or the next line starting `#`. One it cannot read is listed under
`unreadable` with its file and line, and the entries beside it are still read. An INTAKE entry whose
Copies names an entry read from the same session's HANDBACK.md is listed under `copied` instead of
`entries`, so a problem both report counts once.

Roots: each its flag, else $ROBOWRIGHT_SESSIONS_ROOT / $ROBOWRIGHT_PROJECTS_ROOT /
$ROBOWRIGHT_FRICTION_ROOT / $ROBOWRIGHT_ACCOUNTING_ROOT, else launch.json's sessions_root / projects_root /
friction_root / accounting_root, else none; the accounting root last falls back to `accounting` beside the
sessions root, as run-cost.py's does.
"""

import argparse
import json
import os
import re
import stat
import statistics
import sys
import tempfile
from datetime import date
from pathlib import Path

LAUNCH_JSON = Path(".claude") / "robowright" / "launch.json"
MAX_FILE_BYTES = 1_000_000  # a hand-back is under two pages; anything near this is not one
MAX_RECORD_BYTES = 16_000_000  # run.json, events.jsonl and the register
MAX_LEDGER_BYTES = 256_000_000  # the accounting ledger grows by every Claude session on the machine

KINDS = ("env", "robowright", "process")
SECTION_HEADING = re.compile(r"^## +(?:[0-9]+\. +)?(?:system friction|friction) *$", re.IGNORECASE)
SECTION_END = re.compile(r"^#{1,2} ")
ENTRY_HEADING = re.compile(r"^### +(F[0-9]+) +· +([^ ]+) +· +([^ ]+)(?: +· +(.*))?$")  # greedy, stripped in checked(): `(.*?) *$` is quadratic on a run of spaces
ENTRY_LIKE = re.compile(r"^### +F[0-9]+ +·")
FIELD_LINE = re.compile(r"^- \*\*([^*]+):\*\* ?(.*)$")
ENTRY_ID = re.compile(r"F[0-9]+")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
WHOLE_MINUTES = re.compile(r"[0-9]{1,6}")  # a longer run of digits is no count of minutes, and stops int()
ISSUE_ID = re.compile(r"I[0-9]{1,6}")
NAME_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")  # a session dir, project, event, guard, code or unit name
MAX_COUNT = 10 ** 12  # requests and attempt counts from JSON; anything larger is no count

REGISTER_NAME = "issues.json"
REGISTER_SCHEMA = 1
STATUSES = ("open", "resolved", "wont-fix")
SHOWN_BY_DEFAULT = ("new", "open", "recurrence")
SIGNAL_TYPES = ("stop", "refused", "gate-hold", "rebrief", "ceiling", "spend-outlier")
OUTLIER_FACTOR = 2  # more than twice the median of the project's other finished sessions
OUTLIER_FLOOR = 3  # and only when the project has at least this many others

FIELDS = {"Minutes lost": "minutes_lost", "Owner minutes": "owner_minutes", "What happened": "what_happened",
          "Cause": "cause", "Evidence": "evidence", "Suggested fix": "suggested_fix", "Copies": "copies"}
REQUIRED = ("minutes_lost", "what_happened", "cause", "evidence", "suggested_fix")


def is_entry_id(value):
    return isinstance(value, str) and ENTRY_ID.fullmatch(value) is not None


def is_kind(value):
    return value in KINDS


def is_date(value):
    if ISO_DATE.fullmatch(value) is None:
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def is_issue_id(value):
    return isinstance(value, str) and ISSUE_ID.fullmatch(value) is not None


def is_status(value):
    return value in STATUSES


def is_name(value):
    return isinstance(value, str) and NAME_FORM.fullmatch(value) is not None


def count(value):
    """A whole number from JSON as an int, else None: a bool, a float or a negative is no count."""
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < MAX_COUNT:
        return None
    return value


def minutes(value):
    """A whole number of minutes as an int, `unknown` as itself, anything else None."""
    if value == "unknown":
        return "unknown"
    if WHOLE_MINUTES.fullmatch(value) is not None:
        return int(value, 10)
    return None


# ------------------------------------------------------------ roots

def home_path(value):
    return str(Path.home()) + value[1:] if value.startswith("~/") else value


def launch_settings():
    try:
        settings = json.loads((Path.home() / LAUNCH_JSON).read_text())
    except (OSError, ValueError):
        return {}
    return settings if isinstance(settings, dict) else {}


def resolve_root(flag, env_name, key, settings):
    if flag:
        return os.path.expanduser(flag)
    if os.environ.get(env_name):
        return os.path.expanduser(os.environ[env_name])
    named = settings.get(key)
    return home_path(named) if isinstance(named, str) and named else None


# ------------------------------------------------------------ reading

def read_regular(path, limit):
    """The file's text, or the reason it is not read: never through a link, never a FIFO, never past the size cap."""
    try:
        info = os.lstat(path)
    except OSError as error:
        return None, f"cannot stat: {error.strerror}"
    if stat.S_ISLNK(info.st_mode):
        return None, "a symlink, not followed"
    if stat.S_ISFIFO(info.st_mode):
        return None, "a FIFO, not opened"
    if not stat.S_ISREG(info.st_mode):
        return None, "not a regular file"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        return None, f"cannot open: {error.strerror}"
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return None, "not a regular file"
        data = handle.read(limit + 1)
    if len(data) > limit:
        return None, f"larger than {limit} bytes"
    return data.decode("utf-8", errors="replace"), None


def real_dirs(root):
    """The real directories directly under root, sorted; a link is never descended."""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    found = []
    for name in names:
        path = os.path.join(root, name)
        try:
            if stat.S_ISDIR(os.lstat(path).st_mode):
                found.append(path)
        except OSError:
            continue
    return found


def present(path):
    try:
        os.lstat(path)
    except OSError:
        return False
    return True


def candidate_files(roots):
    """(path, source) for every file gather reads, in path order."""
    found = []
    if roots["sessions"]:
        for session in real_dirs(roots["sessions"]):
            for name, source in (("HANDBACK.md", "handback"), ("INTAKE.md", "intake")):
                path = os.path.join(session, name)
                if present(path):
                    found.append((path, source))
    if roots["projects"]:
        for project in real_dirs(roots["projects"]):
            prs = os.path.join(project, "prs")
            if not os.path.isdir(prs) or os.path.islink(prs):
                continue
            try:
                names = sorted(os.listdir(prs))
            except OSError:
                continue
            for name in names:
                if name.endswith(".md"):
                    found.append((os.path.join(prs, name), "change-description"))
    if roots["friction"]:
        for lead in real_dirs(roots["friction"]):
            path = os.path.join(lead, "FRICTION.md")
            if present(path):
                found.append((path, "lead-log"))
    return sorted(found)


# ------------------------------------------------------------ parsing

class Draft:
    """One entry as written: its heading line, the parts of its heading, its fields, and the first problem seen."""

    def __init__(self, line, match):
        self.line = line
        self.id, self.date, self.kind, self.title = match.groups()
        self.fields = {}
        self.last = None
        self.problem = None

    def add(self, text):
        field = FIELD_LINE.match(text)
        if field is not None:
            label, value = field.groups()
            key = FIELDS.get(label)
            if key is None:
                self.flag(f"a field the form does not have: {label}")
            elif key in self.fields:
                self.flag(f"the field {label} twice")
            else:
                self.fields[key] = value.strip()
                self.last = key
            return
        if text.startswith("  ") and self.last is not None:
            self.fields[self.last] = (self.fields[self.last] + " " + text.strip()).strip()
            return
        self.flag("a line that is neither a field nor an indented continuation")

    def flag(self, reason):
        if self.problem is None:
            self.problem = reason


def checked(draft, source):
    """The entry's values, or the reason it cannot be read."""
    if draft.problem is not None:
        return None, draft.problem
    if not is_kind(draft.kind):
        return None, "a kind that is not env, robowright or process"
    if not is_date(draft.date):
        return None, "a date that is not YYYY-MM-DD on the calendar"
    missing = [label for label, key in FIELDS.items() if key in REQUIRED and not draft.fields.get(key)]
    if missing:
        return None, f"missing the field {missing[0]}"
    lost = minutes(draft.fields["minutes_lost"])
    if lost is None:
        return None, "minutes lost that are neither a whole number nor unknown"
    owner = None
    if "owner_minutes" in draft.fields:
        owner = minutes(draft.fields["owner_minutes"])
        if owner is None:
            return None, "Owner minutes that are neither a whole number nor unknown"
    copies = draft.fields.get("copies")
    if copies is not None:
        if source != "intake":
            return None, "a Copies field outside INTAKE.md"
        if not is_entry_id(copies):
            return None, "a Copies value that is not an entry id F<n>"
    title = draft.title.strip() if draft.title and draft.title.strip() else None
    return {"id": draft.id, "date": draft.date, "kind": draft.kind, "title": title, "minutes_lost": lost,
            "owner_minutes": owner, "what_happened": draft.fields["what_happened"], "cause": draft.fields["cause"],
            "evidence": draft.fields["evidence"], "suggested_fix": draft.fields["suggested_fix"], "copies": copies}, None


def parse(text, path, source):
    """(entries, unreadable) from one file's text."""
    entries, unreadable, seen = [], [], set()
    in_section = source == "lead-log"
    draft = None
    bad_heading = False

    def close():
        nonlocal draft
        if draft is None:
            return
        values, reason = checked(draft, source)
        if reason is None and draft.id in seen:
            reason = f"the id {draft.id} again in this file"
        if reason is None:
            seen.add(draft.id)
            entries.append(dict({"file": path, "source": source}, **values))
        else:
            unreadable.append({"file": path, "line": draft.line, "reason": reason})
        draft = None

    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.rstrip("\r")
        if not in_section:
            if source != "lead-log" and SECTION_HEADING.match(line):
                in_section = True
            elif ENTRY_LIKE.match(line):
                unreadable.append({"file": path, "line": number, "reason": "an entry heading outside a friction section"})
            continue
        if line.startswith("#"):
            close()
            bad_heading = False
            if source != "lead-log" and SECTION_END.match(line):
                in_section = SECTION_HEADING.match(line) is not None
                continue
            heading = ENTRY_HEADING.match(line)
            if heading is not None:
                draft = Draft(number, heading)
            elif line.startswith("### "):
                unreadable.append({"file": path, "line": number, "reason": "a heading not in the entry form"})
                bad_heading = True
            continue
        if not line.strip():
            close()
            continue
        if draft is not None:
            draft.add(line)
        elif not bad_heading and FIELD_LINE.match(line):
            unreadable.append({"file": path, "line": number, "reason": "a field line outside an entry"})
    close()
    return entries, unreadable


def gather(roots):
    entries, unreadable = [], []
    for path, source in candidate_files(roots):
        text, reason = read_regular(path, MAX_FILE_BYTES)
        if text is None:
            unreadable.append({"file": path, "line": None, "reason": reason})
            continue
        found, problems = parse(text, path, source)
        entries.extend(found)
        unreadable.extend(problems)
    return dedup_copies(entries, unreadable)


def dedup_copies(entries, unreadable):
    """An INTAKE entry copying an entry read from its own session's HANDBACK.md moves to `copied`."""
    read_handback = {(os.path.dirname(e["file"]), e["id"]): e["file"] for e in entries if e["source"] == "handback"}
    kept, copied = [], []
    for e in entries:
        source_file = read_handback.get((os.path.dirname(e["file"]), e["copies"])) if e["source"] == "intake" else None
        if source_file is None:
            kept.append(e)
        else:
            copied.append({"file": e["file"], "id": e["id"], "copies": {"file": source_file, "id": e["copies"]}})
    return kept, copied, unreadable


# ------------------------------------------------------------ signals

def read_json_object(path):
    """A JSON object from a regular file, or the reason it is not read."""
    text, reason = read_regular(path, MAX_RECORD_BYTES)
    if text is None:
        return None, reason
    try:
        value = json.loads(text)
    except ValueError:
        return None, "not valid JSON"
    if not isinstance(value, dict):
        return None, "not a JSON object"
    return value, None


def json_lines(text):
    """(line number, the line's JSON object or None) for every non-blank line."""
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError:
            value = None
        yield number, value if isinstance(value, dict) else None


def event_signal(name, record):
    """The signal one events.jsonl record shows, None when it shows none, or False when a value is out of its form."""
    event = record.get("event")
    if not is_name(event):
        return False
    if record.get("refused") is True:
        guard = record.get("guard")
        return {"session": name, "type": "refused", "event": event, "guard": guard} if is_name(guard) else False
    if event == "stop":
        code = record.get("code")
        return {"session": name, "type": "stop", "code": code} if is_name(code) else False
    if event == "gate-hold":
        held = record.get("unit")
        return {"session": name, "type": "gate-hold", "unit": held} if is_name(held) else False
    return None


def event_signals(session_dir, name):
    """(signals by type, unread reasons) from a session's events.jsonl."""
    path = os.path.join(session_dir, "events.jsonl")
    by_type = {"stop": [], "refused": [], "gate-hold": []}
    if not present(path):
        return by_type, ["events.jsonl: absent"]
    text, reason = read_regular(path, MAX_RECORD_BYTES)
    if text is None:
        return by_type, [f"events.jsonl: {reason}"]
    unread = []
    for number, record in json_lines(text):
        signal = event_signal(name, record) if record is not None else False
        if signal is False:
            unread.append(f"events.jsonl: line {number} is not an event in its form")
        elif signal is not None:
            by_type[signal["type"]].append(signal)
    return by_type, unread


def run_signals(run, name):
    """(rebrief signals, ceiling signals) from a session's run.json."""
    rebriefs = run.get("rebriefs")
    rebrief_signals = [{"session": name, "type": "rebrief", "index": index}
                       for index in range(len(rebriefs))] if isinstance(rebriefs, list) else []
    ceilings = []
    verification = run.get("verification") if isinstance(run.get("verification"), dict) else {}
    max_gate = count(run.get("max_gate_attempts"))
    max_rounds = count(verification.get("max_mutation_rounds_per_unit"))
    units = run.get("units") if isinstance(run.get("units"), list) else []
    for item in units:
        if not isinstance(item, dict) or not is_name(item.get("id")):
            continue
        if max_gate and count(item.get("gate_attempts")) == max_gate:
            ceilings.append({"session": name, "type": "ceiling", "unit": item["id"], "ceiling": "gate_attempts"})
        if max_rounds and count(item.get("mutation_rounds")) == max_rounds:
            ceilings.append({"session": name, "type": "ceiling", "unit": item["id"], "ceiling": "mutation_rounds"})
    max_extra = count(verification.get("max_extra_review_subagents"))
    if max_extra and count(verification.get("extra_review_subagents_used")) == max_extra:  # a maximum of 0 is no ceiling
        ceilings.append({"session": name, "type": "ceiling", "unit": None, "ceiling": "extra_review_subagents"})
    return rebrief_signals, ceilings


def ledger_requests(accounting_root):
    """{session dir name: summed requests} over the ledger's session-scope records; {} with no readable ledger."""
    if not accounting_root:
        return {}
    path = os.path.join(accounting_root, "records.jsonl")
    if not present(path):
        return {}
    text, _ = read_regular(path, MAX_LEDGER_BYTES)
    totals = {}
    for _, record in json_lines(text or ""):
        if record is None or record.get("scope") != "session" or not is_name(record.get("unit")):
            continue
        requests = count(record.get("requests"))
        if requests is not None:
            totals[record["unit"]] = totals.get(record["unit"], 0) + requests
    return totals


def spend_outliers(finished, requests_by_session):
    """{session name: outlier signal} for each finished session over OUTLIER_FACTOR times its project's median."""
    counted = [(name, project, requests_by_session[name]) for name, project in finished if name in requests_by_session]
    flagged = {}
    for name, project, requests in counted:
        others = [r for other, p, r in counted if p == project and other != name]
        if len(others) < OUTLIER_FLOOR:
            continue
        middle = statistics.median(others)
        if requests > OUTLIER_FACTOR * middle:
            median = int(middle) if middle == int(middle) else middle
            flagged[name] = {"session": name, "type": "spend-outlier", "project": project, "requests": requests,
                             "median": median}
    return flagged


def gather_signals(sessions_root, accounting_root):
    """(signals, unread) over every session directory: by session name, then SIGNAL_TYPES order, then file order."""
    per_session, unread, finished = [], [], []
    for session_dir in (real_dirs(sessions_root) if sessions_root else []):
        name = os.path.basename(session_dir)
        by_type, reasons = event_signals(session_dir, name)
        run, reason = read_json_object(os.path.join(session_dir, "run.json"))
        if run is None:
            reasons.insert(0, f"run.json: {reason}")
            by_type["rebrief"], by_type["ceiling"] = [], []
        else:
            by_type["rebrief"], by_type["ceiling"] = run_signals(run, name)
            if run.get("phase") == "done" and is_name(run.get("project")):
                finished.append((name, run["project"]))
        unread.extend({"session": name, "reason": r} for r in reasons)
        per_session.append((name, by_type))
    outliers = spend_outliers(finished, ledger_requests(accounting_root))
    signals = []
    for name, by_type in per_session:
        by_type["spend-outlier"] = [outliers[name]] if name in outliers else []
        for kind in SIGNAL_TYPES:
            signals.extend(by_type[kind])
    return signals, unread


# ------------------------------------------------------------ the register

class Refused(Exception):
    """A command refused: the message names what was wrong, and nothing was written."""


def shown(value):
    """A value for a refusal line: JSON-quoted, so no control byte reaches the terminal."""
    return json.dumps(value, ensure_ascii=True)


def issue_problem(item):
    """Why one stored issue is out of the register's form, or None."""
    if not isinstance(item, dict) or not is_issue_id(item.get("id")):
        return "an issue without an id I<n>"
    if not is_status(item.get("status")):
        return f"issue {item['id']}: a status that is not open, resolved or wont-fix"
    if item["status"] != "open" and not (isinstance(item.get("date"), str) and is_date(item["date"])):
        return f"issue {item['id']}: a {item['status']} status with no date"
    if item["status"] != "open" and not (isinstance(item.get("fix"), str) and item["fix"].strip()):
        return f"issue {item['id']}: a {item['status']} status with no fix"
    if not is_kind(item.get("kind")):
        return f"issue {item['id']}: a kind that is not env, robowright or process"
    if not isinstance(item.get("sources"), list) or not all(is_source(s) for s in item["sources"]):
        return f"issue {item['id']}: a source that is neither {{file, entry F<n>}} nor {{session, signal}}"
    return None


def is_source(value):
    """Exactly {file: text, entry: F<n>} or {session: a name, signal: one of SIGNAL_TYPES}."""
    if not isinstance(value, dict):
        return False
    if set(value) == {"file", "entry"}:
        return isinstance(value["file"], str) and bool(value["file"]) and is_entry_id(value["entry"])
    if set(value) == {"session", "signal"}:
        return is_name(value["session"]) and value["signal"] in SIGNAL_TYPES
    return False


def load_register(friction_root):
    """The register's issues; [] when it is absent. Refused when it cannot be read, is not valid JSON, or is of an unknown schema."""
    path = os.path.join(friction_root, REGISTER_NAME)
    if not present(path):
        return []
    text, reason = read_regular(path, MAX_RECORD_BYTES)
    if text is None:
        raise Refused(f"register {shown(path)}: {reason}")
    try:
        register = json.loads(text)
    except ValueError:
        raise Refused(f"register {shown(path)}: not valid JSON; it is left as it is")
    schema = register.get("schema") if isinstance(register, dict) else None
    if type(schema) is not int or schema != REGISTER_SCHEMA:  # JSON true and 1.0 both equal 1 in Python
        raise Refused(f"register {shown(path)}: an unknown schema (this command reads schema {REGISTER_SCHEMA})")
    issues = register.get("issues")
    if not isinstance(issues, list):
        raise Refused(f"register {shown(path)}: no issues list")
    problem = register_problem(issues)
    if problem is not None:
        raise Refused(f"register {shown(path)}: {problem}")
    return issues


def register_problem(issues):
    """Why a list of issues is out of the register's form, or None."""
    seen = set()
    for item in issues:
        problem = issue_problem(item)
        if problem is not None:
            return problem
        if item["id"] in seen:
            return f"issue {item['id']}: the id twice"
        seen.add(item["id"])
    return None


def save_register(friction_root, issues):
    """Write the register atomically: a temporary file beside it, then a rename over it."""
    data = (json.dumps({"schema": REGISTER_SCHEMA, "issues": issues}, indent=2, ensure_ascii=True) + "\n").encode()
    fd, temporary = tempfile.mkstemp(prefix=".issues.", suffix=".tmp", dir=friction_root)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, os.path.join(friction_root, REGISTER_NAME))
    except BaseException:
        os.unlink(temporary)
        raise


def required(args, flag):
    value = getattr(args, flag.replace("-", "_"))
    if value is None or not value.strip():
        raise Refused(f"--{flag} is required")
    return value


def checked_date(args):
    value = required(args, "date")
    if not is_date(value):
        raise Refused(f"date {shown(value)} is not YYYY-MM-DD on the calendar")
    return value


def find_issue(issues, args):
    wanted = required(args, "id")
    if not is_issue_id(wanted):
        raise Refused(f"id {shown(wanted)} is not written I<n>")
    for item in issues:
        if item["id"] == wanted:
            return item
    raise Refused(f"no issue {shown(wanted)} in the register")


def new_issue(issues, args):
    kind = required(args, "kind")
    if not is_kind(kind):
        raise Refused(f"kind {shown(kind)} is not env, robowright or process")
    title, cause = required(args, "title"), required(args, "cause")
    taken = [int(item["id"][1:], 10) for item in issues]
    next_id = f"I{max(taken, default=0) + 1}"
    if not is_issue_id(next_id):
        raise Refused(f"id {shown(next_id)}, the next one, would leave the I<n> form")
    item = {"id": next_id, "title": title, "kind": kind, "cause": cause, "status": "open",
            "fix": None, "date": None, "sources": []}
    issues.append(item)
    return item


def link_issue(issues, args):
    item = find_issue(issues, args)
    if args.file is not None or args.entry is not None:
        path, entry_id = required(args, "file"), required(args, "entry")
        if not is_entry_id(entry_id):
            raise Refused(f"entry {shown(entry_id)} is not written F<n>")
        source = {"file": path, "entry": entry_id}
    else:
        session, signal = required(args, "session"), required(args, "signal")
        if not is_name(session):
            raise Refused(f"session {shown(session)} is not a session directory name")
        if signal not in SIGNAL_TYPES:
            raise Refused(f"signal {shown(signal)} is not one of {', '.join(SIGNAL_TYPES)}")
        source = {"session": session, "signal": signal}
    if source in item["sources"]:
        raise Refused(f"{shown(item['id'])} already holds that source")
    item["sources"].append(source)
    return item


def close_issue(issues, args, status):
    item = find_issue(issues, args)
    if item["status"] != "open":
        raise Refused(f"issue {shown(item['id'])} is already {shown(item['status'])}: a closed issue is never closed again")
    fix, when = required(args, "fix"), checked_date(args)
    item.update({"status": status, "fix": fix, "date": when})
    return item


def write_issue(friction_root, args):
    """Apply one issue verb to the register and return the issue it wrote; Refused leaves the register as it was."""
    if not friction_root:
        raise Refused("no friction root: set launch.json's friction_root, $ROBOWRIGHT_FRICTION_ROOT or --friction-root")
    if not os.path.isdir(friction_root):
        raise Refused(f"friction_root {shown(friction_root)} is not a directory")
    issues = load_register(friction_root)
    if args.verb == "new":
        item = new_issue(issues, args)
    elif args.verb == "link":
        item = link_issue(issues, args)
    elif args.verb == "resolve":
        item = close_issue(issues, args, "resolved")
    elif args.verb == "wont-fix":
        item = close_issue(issues, args, "wont-fix")
    else:
        raise Refused(f"no verb {shown(args.verb)}")
    save_register(friction_root, issues)
    return item


# ------------------------------------------------------------ standing

def standing_of(issue):
    """A function from an entry to its standing against `issue`."""
    def standing(entry):
        if issue is None:
            return "new"
        if issue["status"] == "open":
            return "open"
        if issue["status"] == "wont-fix":
            return "wont-fix"
        return "history" if entry["date"] <= issue["date"] else "recurrence"
    return standing


def apply_register(entries, issues, show_all):
    """(entries with standing and issue, issue summaries); without show_all, history and wont-fix entries, and a non-open issue with no entry left, are left out."""
    owner = {}
    for item in issues:
        for source in item["sources"]:
            key = (source.get("file"), source.get("entry"))
            if key[0] is not None and key not in owner:
                owner[key] = item
    marked = []
    for e in entries:
        item = owner.get((e["file"], e["id"]))
        marked.append(dict(e, standing=standing_of(item)(e), issue=item["id"] if item else None))
    visible = [e for e in marked if show_all or e["standing"] in SHOWN_BY_DEFAULT]
    summaries = []
    for item in issues:
        mine = [e for e in visible if e["issue"] == item["id"]]
        if not show_all and item["status"] != "open" and not mine:
            continue
        summaries.append(summary(item, mine))
    return visible, summaries


def summary(item, mine):
    lost = [e["minutes_lost"] for e in mine]
    owner = [e["owner_minutes"] for e in mine]
    return {"id": item["id"], "title": item.get("title"), "kind": item.get("kind"), "cause": item.get("cause"),
            "status": item["status"], "fix": item.get("fix"), "date": item.get("date"),
            "entries": [{"file": e["file"], "id": e["id"], "standing": e["standing"]} for e in mine],
            "signals": sum(1 for source in item["sources"] if "signal" in source),
            "minutes_lost": {"total": sum(m for m in lost if isinstance(m, int)),
                             "uncounted": sum(1 for m in lost if not isinstance(m, int))},
            "owner_minutes": {"total": sum(m for m in owner if isinstance(m, int)),
                              "uncounted": sum(1 for m in owner if not isinstance(m, int))}}


# ------------------------------------------------------------ commands

def resolved_roots(args, settings):
    roots = {"sessions": resolve_root(args.sessions_root, "ROBOWRIGHT_SESSIONS_ROOT", "sessions_root", settings),
             "projects": resolve_root(args.projects_root, "ROBOWRIGHT_PROJECTS_ROOT", "projects_root", settings),
             "friction": resolve_root(args.friction_root, "ROBOWRIGHT_FRICTION_ROOT", "friction_root", settings),
             "accounting": resolve_root(args.accounting_root, "ROBOWRIGHT_ACCOUNTING_ROOT", "accounting_root", settings)}
    if roots["accounting"] is None and roots["sessions"]:
        roots["accounting"] = os.path.join(os.path.dirname(os.path.realpath(roots["sessions"])), "accounting")  # run-cost.py's fallback
    return roots


def run_gather(args):
    roots = resolved_roots(args, launch_settings())
    issues = load_register(roots["friction"]) if roots["friction"] else []
    entries, copied, unreadable = gather(roots)
    signals, unread = gather_signals(roots["sessions"], roots["accounting"])
    entries, summaries = apply_register(entries, issues, args.all)
    return {"roots": roots, "entries": entries, "copied": copied, "unreadable": unreadable, "signals": signals,
            "unread": unread, "issues": summaries}


def run_issue(args):
    friction_root = resolve_root(args.friction_root, "ROBOWRIGHT_FRICTION_ROOT", "friction_root", launch_settings())
    return {"issue": write_issue(friction_root, args)}


def arguments(argv):
    parser = argparse.ArgumentParser(prog="friction.py", description="Gather friction; write only the known-issues register.")
    commands = parser.add_subparsers(dest="command", required=True)
    gather_parser = commands.add_parser("gather")
    for flag in ("--sessions-root", "--projects-root", "--friction-root", "--accounting-root"):
        gather_parser.add_argument(flag)
    gather_parser.add_argument("--all", action="store_true")
    issue_parser = commands.add_parser("issue")
    verbs = issue_parser.add_subparsers(dest="verb", required=True)
    verb_flags = {"new": ("--title", "--kind", "--cause"), "link": ("--id", "--file", "--entry", "--session", "--signal"),
                  "resolve": ("--id", "--fix", "--date"), "wont-fix": ("--id", "--fix", "--date")}
    for verb, flags in verb_flags.items():
        verb_parser = verbs.add_parser(verb)
        for flag in ("--friction-root",) + flags:
            verb_parser.add_argument(flag)
    return parser.parse_args(argv)


def main(argv):
    args = arguments(argv)
    try:
        report = run_gather(args) if args.command == "gather" else run_issue(args)
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))


