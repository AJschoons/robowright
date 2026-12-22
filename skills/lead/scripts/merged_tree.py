#!/usr/bin/env python3
"""
merged_tree — the scratch checkout of the tree a merging accept lands, and the Lead's record of the hook's gates run
on it. accept.sh reads that record, MERGED-TREE.json beside the squash message, and says whether it gates the merge;
an accept never requires one and never decides what to integrate from it; a land refuses without one.

    merged_tree.py prepare --repo=<main clone> --tip=<commit> --into=<new folder> [--merge-base=<commit>] [--onto=<branch>]
        Clones the main clone into <new folder>, which must not exist, merges <tip> onto the branch --onto names, else
        the main clone's checked-out commit, there with the merge-tree call and attribute flags accept.sh uses, and
        checks the merged tree out. Give it the accept line's --onto.
        Nothing is written in the main clone. Prints `tree <id>`, `onto <id>`, `tip <id>`. A direct build passes its
        --merge-base; a session passes one only when it is a stacked unit, its base the tip it was cut from, and
        otherwise none, and git finds it. On a conflict it names the files and leaves no folder.

    merged_tree.py record --path=<file> --tree=<id> --onto=<id> --tip=<id> (--gate=<name> --verdict=pass|fail|not-run
                          --line=<text> --log=<absolute path> [--reason=<text>])...
        Writes the record at <file>, replacing one there, through session_write.py. A gate's --verdict, --line, --log
        and --reason belong to the --gate before them; --reason only, and always, with not-run. Nothing is written
        when any value is out of shape (record_problem below) or the record would pass owner_git.read_entry's limit.

    merged_tree.py gated --path=<file> --tree=<id> --onto=<id> --tip=<id> [--gates=<name>,<name>...]
        `yes` when the record at <file> names that tree, target and tip, holds to its shape, and every gate in it
        passed, and with --gates only when it holds each gate listed once and no other, in any order; else `no`, as for
        a --gates that is not one to eight distinct gate names. Read through owner_git.read_entry: no link followed, no FIFO waited on. It prints nothing
        the record holds.

The gates themselves never run here: the Lead runs each in the checkout, as the project hook says.
"""

import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "robowright", "scripts"))
import owner_git  # noqa: E402
import session_write  # noqa: E402

EXIT_FAILED = 1
EXIT_USAGE = 2
# A full commit id, SHA-1 or SHA-256, as accept.sh's COMMIT_FORM.
COMMIT_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
GATE_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
NAME_LIMIT = 40
TEXT_LIMIT = 200
LOG_LIMIT = 300
GATES_LIMIT = 8
VERDICTS = ("pass", "fail", "not-run")
RECORD_KEYS = {"tree", "onto", "tip", "at", "gates"}
GATE_KEYS = {"name", "verdict", "line", "log"}
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
USAGE = ("usage: merged_tree.py prepare --repo=<main clone> --tip=<commit> --into=<new folder> [--merge-base=<commit>]"
         " [--onto=<branch>]"
         " | record --path=<file> --tree=<id> --onto=<id> --tip=<id> (--gate=<name> --verdict=<v> --line=<text>"
         " --log=<path> [--reason=<text>])... | gated --path=<file> --tree=<id> --onto=<id> --tip=<id>"
         " [--gates=<name>,<name>...]")


class Failed(Exception):
    """A plain refusal line for stderr; the text names the value that was out of shape where there is one."""


def say(stream, text: str):
    owner_git.emit(stream, owner_git.shown(text) + "\n")


def is_text(value, limit: int) -> bool:
    return isinstance(value, str) and len(value) <= limit and not CONTROL.search(value)


def is_clean_path(value: str) -> bool:
    """Absolute, with no `.`, `..` or empty part."""
    return value.startswith("/") and not any(part in ("", ".", "..") for part in value.split("/")[1:])


def is_gate_name(value) -> bool:
    return isinstance(value, str) and len(value) <= NAME_LIMIT and GATE_NAME.fullmatch(value) is not None


def gate_list(value: str):
    """The names a comma-joined --gates holds, or None unless they are one to GATES_LIMIT distinct gate names."""
    names = value.split(",")
    is_shaped = len(names) <= GATES_LIMIT and len(set(names)) == len(names) and all(map(is_gate_name, names))
    return names if is_shaped else None


def gate_problem(gate) -> str:
    """The field of one gate entry that is out of shape, or ''."""
    if not isinstance(gate, dict):
        return "gates"
    has_reason = "reason" in gate
    if set(gate) - {"reason"} != GATE_KEYS:
        return "gates"
    if not is_gate_name(gate["name"]):
        return "name"
    if gate["verdict"] not in VERDICTS:
        return "verdict"
    if not is_text(gate["line"], TEXT_LIMIT):
        return "line"
    if not (is_text(gate["log"], LOG_LIMIT) and is_clean_path(gate["log"])):
        return "log"
    if has_reason != (gate["verdict"] == "not-run") or has_reason and not is_text(gate["reason"], TEXT_LIMIT):
        return "reason"
    return ""


def record_problem(record) -> str:
    """The field of a record that is out of shape, or '': checked by the writer and again by accept."""
    if not isinstance(record, dict) or set(record) != RECORD_KEYS:
        return "record"
    for key in ("tree", "onto", "tip"):
        if not (isinstance(record[key], str) and COMMIT_ID.fullmatch(record[key])):
            return key
    if not is_text(record["at"], NAME_LIMIT):
        return "at"
    try:
        datetime.fromisoformat(record["at"])
    except ValueError:
        return "at"
    gates = record["gates"]
    if not isinstance(gates, list) or not 1 <= len(gates) <= GATES_LIMIT:
        return "gates"
    return next((problem for problem in map(gate_problem, gates) if problem), "")



def options(args, known) -> dict:
    """`--key=value` arguments into a dict, each key in `known` at most once."""
    found = {}
    for arg in args:
        key, is_option, value = arg.partition("=")
        if not is_option or key[2:] not in known or not key.startswith("--") or key[2:] in found:
            raise Failed(USAGE)
        found[key[2:]] = value
    return found


def commit_option(found: dict, key: str) -> str:
    value = found.get(key)
    if value is None or not COMMIT_ID.fullmatch(value):
        raise Failed(f"options: --{key} is not a full commit id")
    return value


def git(what: str, cwd, *args) -> str:
    """stdout of a hardened git call in `cwd`, or Failed naming `what` it was for."""
    done = owner_git.run(cwd, *args, timeout=300)
    if done.returncode != 0:
        raise Failed(f"prepare: {what} failed in {cwd}: {done.stderr.strip()}")
    return done.stdout


def merge(into: str, onto: str, tip: str, merge_base) -> str:
    """The tree of `tip` merged onto `onto` in the clone `into`, under owner_git.no_attributes, as accept.sh's merge_onto."""
    off = owner_git.no_attributes(into)
    if off is None:
        raise Failed(f"prepare: {owner_git.attributes_refusal()}")
    base = [f"--merge-base={merge_base}"] if merge_base else []
    done = owner_git.run(into, *off, "merge-tree", "--write-tree", "--no-messages", "--name-only", *base, onto, tip,
                         timeout=300)
    lines = done.stdout.splitlines()
    if done.returncode == 1:
        raise Failed(f"prepare: {tip} conflicts with {onto} in: {', '.join(lines[1:]) or '(no file named)'}; "
                     f"no folder was left")
    if done.returncode != 0 or not lines or not COMMIT_ID.fullmatch(lines[0]):
        raise Failed(f"prepare: merge-tree failed: {done.stderr.strip()}")
    git("the checkout of the merged tree", into, *off, "read-tree", "--reset", "-u", lines[0])
    return lines[0]


def onto_commit(repo: str, branch) -> str:
    """The commit `branch` names in `repo`, held to the branch-name check and read as refs/heads/<branch>, so a tag of
    that name is never it; the checked-out commit when no branch is given."""
    if branch is None:
        return git("reading the checked-out commit", repo, "rev-parse", "--verify", "--end-of-options",
                   "HEAD^{commit}").strip()
    problem = owner_git.branch_name_problem(branch)
    if problem is not None:
        raise Failed(f"options: --onto {json.dumps(branch)} is {problem}")
    return git(f"reading the branch {branch}", repo, "rev-parse", "--verify", "--end-of-options",
               f"refs/heads/{branch}^{{commit}}").strip()


def prepare(args) -> int:
    found = options(args, {"repo", "tip", "into", "merge-base", "onto"})
    if "repo" not in found or "into" not in found:
        raise Failed(USAGE)
    tip = commit_option(found, "tip")
    merge_base = commit_option(found, "merge-base") if "merge-base" in found else None
    repo, into = os.path.realpath(found["repo"]), os.path.abspath(found["into"])
    onto = onto_commit(repo, found.get("onto"))
    try:
        os.mkdir(into)
    except OSError as error:
        raise Failed(f"prepare: {into} could not be made fresh ({error.strerror}): prepare never reuses a folder")
    try:
        git("the clone", repo, "clone", "--quiet", "--no-checkout", "--no-hardlinks", "--template=", "--", repo, into)
        git(f"finding {tip}", into, "cat-file", "-e", f"{tip}^{{commit}}")
        tree = merge(into, onto, tip, merge_base)
    except BaseException:
        shutil.rmtree(into, ignore_errors=True)
        raise
    owner_git.emit(sys.stdout, f"tree {tree}\nonto {onto}\ntip {tip}\n")
    return 0


def record(args) -> int:
    ids, gates = [], []
    for arg in args:
        if arg.startswith("--gate="):
            gates.append({"name": arg[len("--gate="):]})
        elif gates and arg.split("=", 1)[0] in ("--verdict", "--line", "--log", "--reason"):
            key, _, value = arg[2:].partition("=")
            if key in gates[-1]:
                raise Failed(USAGE)
            gates[-1][key] = value
        else:
            ids.append(arg)
    found = options(ids, {"path", "tree", "onto", "tip"})
    path = found.get("path")
    if path is None or not is_clean_path(path):
        raise Failed("record: --path is not an absolute path with no `.`, `..` or empty part")
    entry = {"tree": found.get("tree"), "onto": found.get("onto"), "tip": found.get("tip"),
             "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
             "gates": [dict({"verdict": None, "line": None, "log": None}, **gate) for gate in gates]}
    problem = record_problem(entry)
    if problem:
        raise Failed(f"record: {problem} is out of shape; nothing was written")
    data = json.dumps(entry, indent=2) + "\n"
    if len(data.encode()) > owner_git.ENTRY_LIMIT:
        raise Failed(f"record: gates: the record is {len(data.encode())} bytes, past the {owner_git.ENTRY_LIMIT} "
                     f"accept reads; nothing was written")
    try:
        session_write.replace(path, data)
    except session_write.Refused as refusal:
        raise Failed(f"record: refused: {refusal}") from None
    say(sys.stdout, f"recorded: {path}")
    return 0


def is_gated(path: str, tree: str, onto: str, tip: str, names) -> bool:
    """`names`, when not None, are the gates the record must hold, each once, and no other."""
    data = owner_git.read_entry(path)
    try:
        entry = json.loads(data.decode("utf-8")) if data is not None else None
    except (ValueError, RecursionError):
        return False
    return (not record_problem(entry) and (entry["tree"], entry["onto"], entry["tip"]) == (tree, onto, tip)
            and all(gate["verdict"] == "pass" for gate in entry["gates"])
            and (names is None or sorted(gate["name"] for gate in entry["gates"]) == sorted(names)))


def gated(args) -> int:
    found = options(args, {"path", "tree", "onto", "tip", "gates"})
    if "path" not in found:
        raise Failed(USAGE)
    ids = [commit_option(found, key) for key in ("tree", "onto", "tip")]
    names = gate_list(found["gates"]) if "gates" in found else None
    is_list_refused = "gates" in found and names is None
    print("yes" if not is_list_refused and is_gated(found["path"], *ids, names) else "no")
    return 0


def main(args) -> int:
    commands = {"prepare": prepare, "record": record, "gated": gated}
    if not args or args[0] not in commands:
        say(sys.stderr, USAGE)
        return EXIT_USAGE
    try:
        return commands[args[0]](args[1:])
    except Failed as failure:
        say(sys.stderr, str(failure))
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
