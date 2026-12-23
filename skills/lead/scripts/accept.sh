#!/usr/bin/env bash
# accept.sh [-S|--sign] --tip <commit> --message <file> <session_dir> — integrates a finished Robowright Session: one
# squash commit carrying the session branch tip's tree, or that tip merged onto the main clone's checked-out branch when
# that moved, parented on that branch, which then fast-forwards to it. The Owner runs the installed copy, never one
# inside the clone it integrates; a Lead or a Worker hands the Owner the line, with --message naming a file that holds
# the squash message. -S signs the squash with the main clone's own signing configuration.
#
# accept.sh --direct [-S|--sign] --base <commit> --tip <commit> --message <file> [--onto=<branch>] <project_dir> <slug>
# — the same for a direct build, which has no session folder: the range <base>..robowright/<slug> becomes one commit on
# the target, and <project_dir>/prs/<slug>/ACCEPTED.json records it. Its refusals are listed at direct_accept.
#
# accept.sh --land=squash|branch [-S|--sign] --repo=<main clone> --from=<project branch> --onto=<base ref's branch>
# --tip <commit> --gates=<name>,<name>... [--message <file>] <project_dir> <slug> — a land, not an accept: it puts a
# finished project branch on the branch --onto names, whatever the main clone has checked out. squash makes one commit;
# branch lands the whole branch, by one merge commit when the target has moved, else by moving the target to the tip. It
# needs <project_dir>/prs/<slug>/MERGED-TREE.json to say that exactly the gates --gates lists passed on the tree it
# lands, and only compares the project's declared base with --from. It writes LANDED.json there, no other project file and
# no landing ref. Its refusals are listed at land; the rest of this header is about the two accept forms.
#
# The target is the branch --onto names, else the main clone's checked-out branch. --onto must be the base the
# project declares for the main clone in its robowright.json, and is absent when it declares none (onto-mismatch);
# nothing read from that file is ever the target. The target moves in the checkout that holds it: the main clone,
# over its clean check; one linked worktree, which must pass owner_git.py worktree and be clean (onto-dirty); or, held
# by none, by update-ref from the id read before the commit. Every line that names the target names its branch.
#
# A session's worktree is run.json's, accepted only when a repository that launch.json's `repos` lists and
# a robowright.json under the projects root names lists it (owner_git.py), and the main clone is
# that configured repository. Every
# git call carries owner_git.py's overrides: no fsmonitor, no hooks (config hooks turned off by name, read in the
# checkout the call runs in), no pager.
# No editor runs.
#
# --tip is the full id of the branch tip the line was composed for; the accept integrates that commit or nothing.
#
# Preflight, each refused by name with exit 2 before anything is written:
#   tip-missing              no --tip was given (both modes, before anything is read)
#   tip-invalid              --tip is not a full commit id (both modes, before anything is read)
#   message-missing          no --message was given
#   message-outside          --message is not a file directly in a unit folder <session_dir>/prs/<unit>/, spelled with
#                            no `.`, `..` or empty part, <session_dir> links resolved; nothing is read
#   message-unreadable       session_write.py would not read the --message file: missing, a link on its path, not a
#                            regular file with one link, or over 64 KiB
#   phase-not-done           run.json phase is not done
#   already-accepted         run.json.accepted is set
#   intake-missing           <session_dir>/INTAKE.md does not exist
#   repos-unconfigured       launch.json has no well-formed `repos`, so no repository is trusted
#   worktree-unlisted        no configured repository lists run.json.worktree
#   worktree-foreign-gitdir  a listed worktree whose .git names another repository's git dir
#   accept-in-target         accept.sh, resolved, is inside the main clone or a worktree it lists; run the installed copy
#   tip-moved                the session branch's tip is not --tip
#   main-dirty               the main clone holds the target and `git status --porcelain --ignore-submodules=all` there
#                            prints anything
#   onto-dirty               a linked worktree holds the target and its status prints anything
#   record-unwritable        session_write.py would refuse to write ACCEPTED.json beside the --message file
# `#` lines are dropped from the message, and it is refused, exit 2, nothing integrated:
#   message-empty        nothing is left
#   message-git-default  the first line is git's `Squashed commit of the following:`
# then, when the target is not an ancestor of the tip (it moved after the session was cut):
#   base-mismatch        run.json.base_sha disagrees with the base git derives: it is missing or not a full commit id;
#                        or a base was derived that it does not name; or none was and it is not on the target; or the
#                        derived base is the tip itself, its tree already on the target, so nothing is left to integrate
#   range-conflicts      the tip does not merge cleanly onto it from that base; the text names the follow-up build cut
#                        from the target that carries the session over
# A moved branch gets the tip merged in by `merge-tree`, as --direct does, from the derived base when there is one,
# else from the base git finds: the derived base is the newest commit of the tip's own history that has a usable landing
# ref or whose tree is the tree of a commit the target gained, the ref tried first at each commit: the tip of a stacked
# unit's predecessor once that has landed. base_sha is only compared with it, never used as a base. Else the commit
# carries the tip's tree.
# Every accept that lands, --direct too, writes the landing ref refs/robowright/accepted/<tip> in the main clone, pointing
# at the squash; a write that fails is reported on stderr with the line that repairs it, and stops nothing.
# After the move, both accept forms read the target: when it is not at the squash, the accept ends with exit 1 and writes
# no landing ref, run.json.accepted or ACCEPTED.json, and whatever git's merge left in the holder stays there.
# Session-written text is printed with its control bytes removed. After the fast-forward,
# run.json.accepted is written through session-state.py's `accept` event, then the tree-identical check, or on a moved
# branch how far it moved and whether the patch-id is the branch's, is printed, and so is the teardown line, which this
# script never runs. ACCEPTED.json beside the --message file records the squash, the tip, the target before it, whether
# it moved, its name and, when it moved, whether MERGED-TREE.json there gates the merged tree (merged_tree.py); that record is read only
# after the fast-forward, and never refuses an accept. Its `branch -D` names every unit branch of the
# session that the tip holds; a unit branch holding a commit the tip lacks is printed as kept instead.

set -uo pipefail

readonly EXIT_REFUSED=2
# accept.sh itself, links resolved; the scripts beside it are its clone's.
SELF=$(python3 -I -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "${BASH_SOURCE[0]}") && [[ -n "$SELF" ]] \
    || { echo "accept: cannot resolve accept.sh's own path: nothing was run" >&2; exit 1; }
readonly SELF
readonly SCRIPTS="$(dirname "$SELF")/../../robowright/scripts"
# The accept line's portable spelling: install.sh links it to a clone no session can write.
readonly INSTALLED='~/.claude/skills/lead/scripts/accept.sh'
readonly SESSION_STATE="$SCRIPTS/session-state.py"
readonly OWNER_GIT="$SCRIPTS/owner_git.py"
readonly SESSION_WRITE="$SCRIPTS/session_write.py"
readonly MERGED_TREE="$(dirname "$SELF")/merged_tree.py"
# A unit name `robowright/<slug>` takes as one branch segment, as BRANCH_SLUG in tools/robowright-dash.py.
readonly SLUG_FORM='^[A-Za-z0-9]+([._-][A-Za-z0-9]+)*$'
# A full commit id, SHA-1 or SHA-256.
readonly COMMIT_FORM='^([0-9a-f]{40}|[0-9a-f]{64})$'
# Where the main clone keeps its landing refs, each named for a reviewed tip and pointing at the squash that landed it.
readonly LANDING_REFS='refs/robowright/accepted/'
# The commit ids LANDED.json lists at most: this many, at either id length, fit owner_git.READ_LIMIT.
readonly LANDED_COMMITS_LIMIT=900

# Text a session wrote, as printed: tab and newline kept, every other C0, DEL and C1 control dropped.
show() { python3 "$OWNER_GIT" show; }
refuse() { echo "refused: $1: $2" | show >&2; exit "$EXIT_REFUSED"; }
die() { echo "accept: $1" | show >&2; exit 1; }

readonly USAGE="usage: accept.sh [-S|--sign] --tip <commit> --message <file> [--onto=<branch>] <session_dir>, or accept.sh --direct [-S|--sign] --base <commit> --tip <commit> --message <file> [--onto=<branch>] <project_dir> <slug>"
# The land's own, printed for any line that carries --land.
readonly LAND_USAGE="usage: accept.sh --land=squash|branch [-S|--sign] --repo=<main clone> --from=<project branch> --onto=<base ref's branch> --tip <commit> --gates=<name>,<name>... [--message <file>] <project_dir> <slug>"
has_message_file=false
is_direct=false
is_land=false
is_malformed=false
has_repo=false
has_from=false
has_gates=false
shape=""
repo=""
from=""
gates=""
has_base=false
has_tip=false
has_onto=false
onto=""
message_file=""
base=""
expected_tip=""
positionals=()
sign=()
while [[ $# -gt 0 ]]; do
    case $1 in
        --message|--base|--tip)
            [[ $# -ge 2 ]] || { is_malformed=true; break; }
            case $1 in
                --message) has_message_file=true; message_file=$2 ;;
                --base) has_base=true; base=$2 ;;
                --tip) has_tip=true; expected_tip=$2 ;;
            esac
            shift 2 ;;
        --onto=*) has_onto=true; onto=${1#--onto=}; shift ;;
        --direct) is_direct=true; shift ;;
        --land) is_land=true; shape=""; shift ;;
        --land=*) is_land=true; shape=${1#--land=}; shift ;;
        --repo=*) has_repo=true; repo=${1#--repo=}; shift ;;
        --from=*) has_from=true; from=${1#--from=}; shift ;;
        --gates=*) has_gates=true; gates=${1#--gates=}; shift ;;
        -S|--sign) sign=(-S); shift ;;
        -*) is_malformed=true; shift ;;
        *) positionals+=("$1"); shift ;;
    esac
done
if $is_land; then
    ! $is_malformed || die "$LAND_USAGE"
elif $is_malformed || $has_repo || $has_from || $has_gates; then
    die "$USAGE"
fi

# Refused before anything is read unless --tip is a full commit id.
check_tip_form() {
    $has_tip || refuse tip-missing "accept.sh integrates the commit the line names: add --tip <the full id of the reviewed branch tip>"
    [[ "$expected_tip" =~ $COMMIT_FORM ]] || refuse tip-invalid "--tip '$expected_tip' is not a full commit id"
}

# Refused slug-invalid unless $1 is one branch segment and does not end .lock.
check_slug_form() {
    [[ "$1" =~ $SLUG_FORM && "$1" != *.lock ]] || refuse slug-invalid "'$1' is not a unit name robowright/<slug> can hold"
}

# The line's own --onto, for a hint that repeats the line: empty when it carried none.
onto_option() { if $has_onto; then printf ' --onto=%s' "$onto"; fi; }

# Refused onto-invalid or onto-missing, before anything is read from the session, unless --onto passes the branch-name
# check and names a branch of a configured repository; owner_git.py prints the refusal line.
check_onto_form() {
    $has_onto || return 0
    python3 "$OWNER_GIT" onto "$onto" || exit "$EXIT_REFUSED"
}

# Refused onto-mismatch unless the line's --onto is the base $2 declares for the main clone $1, or the line has none and
# it declares none; $2 is the project's name in the text, and the rest owner_git.py's subcommand and its project.
# Nothing read here is ever the target; it is only compared with it.
check_onto_declared() {
    local main_clone=$1 project=$2 declared why
    shift 2
    if ! declared=$(python3 "$OWNER_GIT" "$@" "$main_clone" 2>/dev/null); then
        why=$(python3 "$OWNER_GIT" "$@" "$main_clone" 2>&1 >/dev/null)
        refuse onto-mismatch "the declared base of $project for $main_clone cannot be read (${why#owner_git: }): nothing was integrated"
    fi
    if [[ -n "$declared" ]]; then
        $has_onto && [[ "$onto" == "$declared" ]] \
            || refuse onto-mismatch "$project declares $declared as its base for $main_clone: the line must carry --onto=$declared; nothing was integrated"
    elif $has_onto; then
        refuse onto-mismatch "$project declares no base for $main_clone: the line must carry no --onto; nothing was integrated"
    fi
}

# Into $holder, the checkout of the main clone $1 that has the target $2 checked out: $1 when $3, the branch the main
# clone has checked out, is the target; else the one linked worktree whose `branch` field is refs/heads/<target>, matched
# whole; else empty.
find_holder() {
    if [[ "$2" == "$3" ]]; then
        holder=$1
        return 0
    fi
    holder=$("${GIT[@]}" -C "$1" worktree list --porcelain -z | python3 -I -c '
import os, sys
wanted = b"branch refs/heads/" + sys.argv[1].encode("utf-8", "surrogateescape")
found, path = [], None
for field in sys.stdin.buffer.read().split(b"\0"):
    if field.startswith(b"worktree "):
        path = os.fsdecode(field[len(b"worktree "):])
    elif field == wanted and path is not None:
        found.append(path)
if len(found) > 1:
    sys.exit(3)
print(found[0] if found else "")
' "$2") || die "could not find which checkout of $1 holds $2: nothing was integrated"
}

# Refused unless the holder $holder, a linked worktree of the main clone $1, passes owner_git.py worktree (its refusal
# line passed through) and is clean (onto-dirty); into $holder_git, the git it runs under.
check_holder() {
    local main_clone=$1 checked off=() status
    checked=$(python3 "$OWNER_GIT" worktree "$holder") || exit $?
    holder=$(printf '%s\n' "$checked" | sed -n 1p)
    [[ "$(printf '%s\n' "$checked" | sed -n 2p)" == "$main_clone" ]] \
        || die "$holder is not a worktree of $main_clone: nothing was integrated"
    while IFS= read -r flag; do off+=("$flag"); done < <(python3 "$OWNER_GIT" attributes "$holder")
    (( ${#off[@]} > 0 )) || die "no git call runs in $holder without --attr-source: nothing was integrated"
    # The holder reads config the main clone may not (config.worktree, an includeIf onbranch), so its hooks too.
    hardened_git "$holder"
    holder_git=("${GIT[@]}")
    hardened_git "$main_clone"
    status=$("${holder_git[@]}" "${off[@]}" -C "$holder" status --porcelain --ignore-submodules=all) \
        || die "git status failed in $holder"
    [[ -z "$status" ]] || refuse onto-dirty "$holder has $main_branch checked out, with uncommitted or untracked files: $main_branch moves only over a clean tree there; nothing was integrated"
}

# Moves the target $main_branch from $main_sha to the commit $2 in the main clone $1: a fast-forward in the checkout
# that holds it, so its files follow, else update-ref from the id read before the commit, so a commit added since is
# never lost. $3, when given, ends a failure's text in place of saying that $2 is unreferenced.
move_target() {
    local main_clone=$1 squash=$2 left=${3-, and $2 is unreferenced}
    if [[ "$holder" == "$main_clone" ]]; then
        "${GIT[@]}" -C "$main_clone" merge --ff-only --quiet "$squash" \
            || die "$main_branch did not fast-forward to $squash: nothing integrated$left"
    elif [[ -n "$holder" ]]; then
        "${holder_git[@]}" -C "$holder" merge --ff-only --quiet "$squash" \
            || die "$main_branch did not fast-forward to $squash in $holder: nothing integrated$left"
    else
        "${GIT[@]}" -C "$main_clone" update-ref "refs/heads/$main_branch" "$squash" "$main_sha" \
            || die "$main_branch did not move from $main_sha to $squash: nothing integrated$left"
    fi
}

# Dies unless the target $main_branch in the main clone $1 is at the commit $2, which was to put the branch $3 on it:
# branch.<target>.mergeOptions, read from the holder's config, can make move_target's merge exit 0 with the target left
# where it was, or on another commit. The land and both accept forms call it; an accept's text also says how to go back.
check_target_is_at() {
    local now look="git status" undo=""
    now=$("${GIT[@]}" -C "$1" rev-parse --verify --quiet --end-of-options "refs/heads/$main_branch^{commit}") || now="no commit"
    [[ "$now" != "$2" ]] || return 0
    if ! $is_land; then
        look="git status and git log $main_branch"
        undo=". If that setting did this, then before you run the line again, change it and put $main_branch back at $main_sha, where it was, with that checkout clean"
    fi
    die "$3 did not land: git reported the move as done, but $main_branch is at $now, not at $2. Keep $3. Look at $look in ${holder:-$1}, and at branch.$main_branch.mergeOptions in its git config, which can change what git merge does; nothing was recorded$undo"
}

# Writes the landing ref of the tip $2 in the main clone $1, pointing at the squash $3. A failure is reported with the
# line that writes it, and the accept goes on: the squash has landed.
write_landing_ref() {
    local ref="$LANDING_REFS$2" rewrite
    if "${GIT[@]}" -C "$1" update-ref --no-deref --end-of-options "$ref" "$3"; then
        echo "landing ref: $ref is $3" | show
    else
        printf -v rewrite 'git -C %q update-ref --no-deref %q %q' "$1" "$ref" "$3"
        echo "landing ref: NOT written, so a unit stacked on this one may be refused. Write it with: $rewrite" | show >&2
    fi
}

# Refused, naming both ids, when the branch tip $1 is not --tip's: the branch moved after the line was composed.
check_tip_moved() {
    [[ "$1" == "$expected_tip" ]] \
        || refuse tip-moved "$2 is at $1, not at --tip $expected_tip: a commit was added after the line was composed; nothing was integrated. Review the branch again, then run the line with its new tip"
}

# $1 with its links resolved, as check_message_place compares it.
real_path() { python3 -I -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1"; }

# Refused message-outside, before the --message file is read, unless its path is absolute with no `.`, `..` or empty
# part and its folder is $1/prs/$2, $1 links resolved, or $1/prs/<any one segment> when no $2 is given. The --message path
# itself is not resolved: a link on it is message-unreadable, and resolving it would read the folders it names.
check_message_place() {
    local folder
    folder=$(python3 -I -c '
import os, sys
message, prefix = sys.argv[1:3]
unit = sys.argv[3] if len(sys.argv) > 3 else None
real = os.path.realpath(prefix)
parts = message.split("/")
print(os.path.join(real, "prs", "<unit>" if unit is None else unit))
is_shaped = message.startswith("/") and not any(part in ("", ".", "..") for part in parts[1:])
is_placed = len(parts) >= 3 and "/".join(parts[:-2]) == os.path.join(real, "prs") and (unit is None or parts[-2] == unit)
sys.exit(0 if is_shaped and is_placed else 3)
' "$message_file" "$@")
    case $? in
        0) return 0 ;;
        3) refuse message-outside "$message_file is not a file directly in $folder/: accept.sh reads the squash message only from there; nothing was read or written" ;;
        *) die "could not check where $message_file lies: nothing was read or written" ;;
    esac
}

# The --message file's bytes into $raw_message, read by session_write.py: a session writes that file, and can plant a
# link or a FIFO at its name or on its path. Refused message-unreadable with session_write.py's reason.
read_message() {
    raw_message=$(python3 "$SESSION_WRITE" read "$message_file" 2>/dev/null) && return 0
    local why
    why=$(python3 "$SESSION_WRITE" read "$message_file" 2>&1 >/dev/null)
    refuse message-unreadable "${why#refused: }: nothing was written"
}

# The message, as read, into $message with its # lines dropped; refused when nothing, or git's default, is left. $2 is
# what it is called in the text, a squash message when not given.
# It moves only through variables and pipes: sessions can write $TMPDIR, and bash 3.2 puts a here-string there.
# With -S and gpg.format=ssh, git itself still writes the commit it signs to a file in $TMPDIR.
take_message() {
    echo "${2:-squash} message, from $message_file:" | show
    printf '%s\n' "$raw_message" | sed 's/^/  | /' | show
    message=$(printf '%s\n' "$raw_message" | "${GIT[@]}" -C "$1" stripspace --strip-comments)
    [[ -n "$message" ]] || refuse message-empty "the message is empty once its # lines are dropped: nothing was committed"
    [[ "$(printf '%s\n' "$message" | head -n 1)" != "Squashed commit of the following:" ]] \
        || refuse message-git-default "the subject is git's 'Squashed commit of the following:': nothing integrated; write the subject this change deserves"
}

# Refused when accept.sh is inside a checkout of the repository it integrates into: after the fast-forward, the scripts
# beside it would be the build's, run as the Owner.
refuse_in_target() {
    local checkout
    checkout=$("${GIT[@]}" -C "$1" worktree list --porcelain -z | python3 -I -c '
import os, sys
sys.path.insert(0, sys.argv[2])
import owner_git
fields = sys.stdin.buffer.read().split(b"\0")
# The main entry names the git dir, not the clone, when that lives elsewhere (--separate-git-dir): the clone is added.
checkouts = [sys.argv[3]] + [os.fsdecode(f[len(b"worktree "):]) for f in fields if f.startswith(b"worktree ")]
print(next((c for c in checkouts if owner_git.is_within(sys.argv[1], [c])), ""))
' "$SELF" "$SCRIPTS" "$1") || die "could not list the checkouts of $1: nothing was integrated"
    [[ -z "$checkout" ]] || refuse accept-in-target "$SELF is inside $checkout, a checkout of the repository this accept rewrites: run $INSTALLED, linked by install.sh to a clone no session can write"
}

# The full commit id an accept record names, or nothing; the record is session-written, so it is read as owner_git reads one.
recorded_sha() {
    python3 -I -c '
import json, re, sys
sys.path.insert(0, sys.argv[1])
import owner_git
data = owner_git.read_entry(sys.argv[2])
try:
    sha = json.loads(data).get("sha") if data is not None else None
except (ValueError, AttributeError, RecursionError):
    sha = None
print(sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha) else "")
' "$SCRIPTS" "$1" 2>/dev/null
}

# $GIT for the main clone $1, and the variables its --config-env options name exported, from owner_git.py flags.
hardened_git() {
    GIT=(git)
    local line is_env=false
    while IFS= read -r line; do
        if [[ "$line" == "--env" ]]; then
            is_env=true
        elif $is_env; then
            export "$line"
        else
            GIT+=("$line")
        fi
    done < <(python3 "$OWNER_GIT" flags "$1")
    (( ${#GIT[@]} > 1 )) && $is_env || die "owner_git.py printed no git options: nothing was run"
}

# Into $main_off, the options under which a git call in the main clone $1 reads no attributes from a checkout, its
# index or core.attributesFile.
attributes_off() {
    main_off=()
    while IFS= read -r flag; do main_off+=("$flag"); done < <(python3 "$OWNER_GIT" attributes "$1")
    (( ${#main_off[@]} > 0 )) || die "no git call runs in $1 without --attr-source: nothing was integrated"
}

# Into $tree, the tree of the tip $3 merged onto $2 in the main clone $1, under $main_off; $5, when given, is the
# --merge-base= option, else git finds the base. A conflict is refused range-conflicts with $4 as its text.
merge_onto() {
    local main_clone=$1 onto=$2 tip=$3 conflict=$4 merged
    attributes_off "$main_clone"
    merged=$("${GIT[@]}" "${main_off[@]}" -C "$main_clone" merge-tree --write-tree --no-messages ${5+"$5"} "$onto" "$tip")
    case $? in
        0) tree=$(printf '%s\n' "$merged" | head -n 1) ;;
        1) refuse range-conflicts "$conflict" ;;
        *) die "merge-tree failed in $main_clone: nothing integrated" ;;
    esac
}

# Into $landings, a `<tip> <squash>` line for each usable landing ref of the main clone $1: named by a full commit id, not
# symbolic, its value the id of a commit in $2, `<id> <tree>` lines. git's warnings, which name broken refs, are dropped.
read_landings() {
    local targets=$'\n'$2 refs name value symref
    landings=""
    refs=$("${GIT[@]}" -C "$1" for-each-ref --format='%(refname) %(objectname) %(symref)' "$LANDING_REFS" 2>/dev/null) \
        || die "for-each-ref failed in $1: nothing integrated"
    while read -r name value symref; do
        name=${name#"$LANDING_REFS"}
        if [[ "$name" =~ $COMMIT_FORM && -z "$symref" && "$targets" == *$'\n'"$value "* ]]; then
            landings+="$name $value"$'\n'
        fi
    done < <(printf '%s\n' "$refs")
}

# Into $derived, the newest commit in `git log --topo-order` from $4 that the target $2 lacks and that has a proof: a
# usable landing ref, else its tree is the tree of a commit the target has and the tip $3 lacks; into $proving, the ref's
# value or the first such target commit; into $proof, which one, in words. All empty when none.
derive_base() {
    local main_clone=$1 main_sha=$2 tip=$3 from=$4 targets candidates landings sha tree name value target target_tree
    derived="" proving="" proof=""
    targets=$("${GIT[@]}" -C "$main_clone" log --topo-order --format='%H %T' --end-of-options "$tip..$main_sha") \
        || die "git log failed in $main_clone: nothing integrated"
    candidates=$("${GIT[@]}" -C "$main_clone" log --topo-order --format='%H %T' --end-of-options "$main_sha..$from") \
        || die "git log failed in $main_clone: nothing integrated"
    read_landings "$main_clone" "$targets"
    while read -r sha tree; do
        while read -r name value; do
            if [[ -n "$sha" && "$sha" == "$name" ]]; then
                derived=$sha proving=$value proof="a landing ref records its landing on $main_branch at $value"
                return 0
            fi
        done < <(printf '%s' "$landings")
        while read -r target target_tree; do
            if [[ -n "$tree" && "$tree" == "$target_tree" ]]; then
                derived=$sha proving=$target proof="$main_branch has its tree at $target"
                return 0
            fi
        done < <(printf '%s\n' "$targets")
    done < <(printf '%s\n' "$candidates")
}

# Prints how many commits the target $4, at $3 in the main clone $1, gained since the cut $2.
report_commits_since() {
    local moved
    moved=$("${GIT[@]}" -C "$1" rev-list --count "$2..$3") || die "rev-list failed in $1"
    echo "$4 moved: $moved commit$([[ "$moved" == 1 ]] || echo s) since $2" | show
}

# Prints how far main moved from the cut $2 to $4, and whether the diff the squash $6 landed is the tip $5's diff from
# the base $3; $1 the main clone, $7 the branch and $8 main's branch. Reads $main_off.
report_moved() {
    local main_clone=$1 cut=$2 base=$3 main_sha=$4 tip=$5 squash=$6 branch=$7 main_branch=$8 branch_id squash_id
    report_commits_since "$main_clone" "$cut" "$main_sha" "$main_branch"
    branch_id=$("${GIT[@]}" "${main_off[@]}" -C "$main_clone" diff-tree -p -U0 --no-ext-diff --no-textconv "$base" "$tip" \
        | "${GIT[@]}" -C "$main_clone" patch-id --stable | cut -d' ' -f1)
    squash_id=$("${GIT[@]}" "${main_off[@]}" -C "$main_clone" diff-tree -p -U0 --no-ext-diff --no-textconv "$main_sha" "$squash" \
        | "${GIT[@]}" -C "$main_clone" patch-id --stable | cut -d' ' -f1)
    if [[ -n "$branch_id" && "$branch_id" == "$squash_id" ]]; then
        echo "patch-id: same ($squash_id): the integrated diff is the branch's" | show
    else
        echo "patch-id: DIFFERENT ($main_branch ${squash_id:-none}, $branch ${branch_id:-none}): read git show $squash against the branch" | show
    fi
}

# `yes` when the merged-tree record $1 gates the tree $2 landed on $3 from the tip $4, under the --gates= option $5 when
# given, else `no`; the record is session text, so merged_tree.py checks its shape and prints none of it.
merged_gated() {
    local verdict
    verdict=$(python3 -I "$MERGED_TREE" gated --path="$1" --tree="$2" --onto="$3" --tip="$4" ${5+"$5"} 2>/dev/null)
    [[ "$verdict" == yes ]] && echo yes || echo no
}

# The one line saying whether the merge was gated: $1 is merged_gated's verdict, $2 the record's path.
report_gated() {
    if [[ "$1" == yes ]]; then
        echo "gated: yes: $2 says every gate it lists passed on the tree that landed, onto $main_branch at its id before the accept, from the tip accepted" | show
    else
        echo "gated: NO: no record at $2 names the tree that landed with every gate passing; the merge was not gated" | show
    fi
}

# ACCEPTED.json's JSON: $1 sha, $2 tip, $3 the target before the accept, $4 moved (true|false), $5 gated (yes|no, or
# empty when the target did not move), $6 the target's name, and $7, given only by --direct, its base.
accepted_json() {
    python3 -I -c '
import json, sys
from datetime import datetime, timezone
sha, tip, onto, moved, gated, branch = sys.argv[1:7]
record = {"sha": sha, "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")}
if len(sys.argv) > 7:
    record["base"] = sys.argv[7]
record.update(tip=tip, onto=onto, moved=moved == "true", gated={"yes": True, "no": False}.get(gated), branch=branch)
print(json.dumps(record))
' "$@"
}

# Writes the accept record $2 at $1 through session_write.py, or dies saying the squash $3 is on main, what $4 that
# leaves unrecorded, and the line that writes it.
write_accepted() {
    local record=$1 accepted=$2 squash=$3 unrecorded=$4
    if ! printf '%s\n' "$accepted" | python3 "$SESSION_WRITE" replace "$record"; then
        local rewrite
        printf -v rewrite "printf '%%s\\\\n' %q | python3 %q replace %q" "$accepted" "$SESSION_WRITE" "$record"
        die "$squash is on $main_branch but $record was not written; $unrecorded. Write it with: $rewrite"
    fi
    echo "recorded: $record" | show
}

# Into $teardown_branches, the session's unit branches in the main clone $1 that the tip $3 holds: robowright/<slug> and
# robowright/<slug>-u<N>, as rw-git owns them, <slug> the session folder's name; into $kept_branches, those it does not.
# Only the worktree's branch $2 when <slug> is out of shape or $2 is not one of them.
collect_unit_branches() {
    local main_clone=$1 head=$2 tip=$3 slug own ref name number is_head_own=false
    teardown_branches=() kept_branches=()
    slug=$(basename "$(real_path "$session_dir")")
    own="robowright/$slug"
    if [[ "$slug" =~ $SLUG_FORM && "$slug" != *.lock ]]; then
        while IFS= read -r ref; do
            name=${ref#refs/heads/}
            number=${name#"$own-u"}
            [[ "$name" == "$own" || ( "$number" != "$name" && "$number" =~ ^[1-9][0-9]*$ ) ]] || continue
            [[ "$name" == "$head" ]] && is_head_own=true
            if "${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$ref" "$tip" 2>/dev/null; then
                teardown_branches+=("$name")
            else
                kept_branches+=("$name")
            fi
        done < <("${GIT[@]}" -C "$main_clone" for-each-ref --sort=version:refname --format='%(refname)' \
            "refs/heads/$own" "refs/heads/$own-u*")
    fi
    if ! $is_head_own; then
        teardown_branches=("$head") kept_branches=()
    fi
}

# Preflight for --direct, each refused by name with exit 2 before anything is written, after tip-missing, tip-invalid,
# onto-invalid, onto-missing, message-missing, message-outside (the file is not directly in <project_dir>/prs/<slug>/) and message-unreadable:
#   slug-invalid         <slug> is not one branch segment (SLUG_FORM), or ends .lock
#   base-invalid         --base is not a full commit id
#   description-missing  <project_dir>/prs/<slug>.md, the change description, does not exist
#   already-accepted     <project_dir>/prs/<slug>/ACCEPTED.json exists
#   record-unwritable    session_write.py would refuse to write ACCEPTED.json: prs/<slug>/ made a link or removed after
#                        the message was read through it
#   branch-missing       no trusted repository (owner_git.py) holds refs/heads/robowright/<slug>
#   branch-ambiguous     more than one does
#   accept-in-target     accept.sh, resolved, is inside the main clone or a worktree it lists
#   tip-moved            the branch tip is not --tip
#   base-not-ancestor    --base is not an ancestor of the branch tip
#   onto-mismatch        --onto is not the base <project_dir> declares for the main clone, or is given when it
#                        declares none, or is absent when it declares one
#   base-not-on-main     --base is not an ancestor of the target, has no usable landing ref itself, and its tree is not
#                        the tree of a commit the target gained (a stacked build's has one of the two once its
#                        predecessor landed: the range is then merged from --base)
#   main-dirty           the main clone holds the target and has uncommitted or untracked files
#   onto-dirty           a linked worktree holds the target and has any
#   worktree-dirty       the worktree with the branch checked out has any
# then message-empty and message-git-default, and
#   range-conflicts      the range does not merge cleanly onto the target
# With that branch still at --base, the commit carries the tip's tree; past it, the range is merged in by
# `merge-tree`, which writes no index and no checkout. The output says how far main moved and whether the integrated
# diff's patch-id is the branch's.
direct_accept() {
    local project_dir=$1 slug=$2
    check_slug_form "$slug"
    [[ "$base" =~ $COMMIT_FORM ]] || refuse base-invalid "--base '$base' is not a full commit id"
    local description="$project_dir/prs/$slug.md" record="$project_dir/prs/$slug/ACCEPTED.json"
    [[ -f "$description" ]] || refuse description-missing "$description does not exist: a direct build is accepted from its change description"
    if [[ -e "$record" || -L "$record" ]]; then
        local recorded
        recorded=$(recorded_sha "$record")
        refuse already-accepted "$record exists, naming ${recorded:-no commit id}: a build is accepted once. A session can write that file: before any teardown, check the commit is on main with git merge-base --is-ancestor <commit> <main branch> in the main clone"
    fi
    python3 "$SESSION_WRITE" check "$record" 2>/dev/null \
        || refuse record-unwritable "$record could not be written (prs/$slug/ missing, or a link): nothing was integrated"

    local branch="robowright/$slug" held main_clone worktree
    # owner_git.py prints its own refusal line and exits 2.
    held=$(python3 "$OWNER_GIT" branch "$branch") || exit $?
    main_clone=$(printf '%s\n' "$held" | sed -n 1p)
    worktree=$(printf '%s\n' "$held" | sed -n 2p)
    hardened_git "$main_clone"
    refuse_in_target "$main_clone"
    # The Owner's own argument, its links resolved as check_message_place resolves it; nothing below it is followed.
    check_onto_declared "$main_clone" "the project $project_dir" declared-base "$(real_path "$project_dir")"

    # The target: --onto's branch, else the main clone's checked-out branch. Its id is read once.
    local checked_out main_branch main_sha tip
    # The full refname, so a tag of the same name never makes git print the short name `heads/<branch>`.
    checked_out=$("${GIT[@]}" -C "$main_clone" symbolic-ref HEAD) && [[ "$checked_out" == refs/heads/?* ]] \
        || die "$main_clone has no branch checked out"
    checked_out=${checked_out#refs/heads/}
    main_branch=${onto:-$checked_out}
    [[ "$main_branch" != "$branch" ]] || die "$main_clone has $branch checked out: switch it to the branch the build integrates into"
    find_holder "$main_clone" "$main_branch" "$checked_out"
    main_sha=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --end-of-options "refs/heads/$main_branch^{commit}") \
        || die "$main_clone has no commit on $main_branch"
    tip=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --end-of-options "refs/heads/$branch^{commit}") || die "$branch does not resolve in $main_clone"
    check_tip_moved "$tip" "$branch"
    "${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$base" "$tip" 2>/dev/null \
        || refuse base-not-ancestor "--base $base is not an ancestor of $branch ($tip) in $main_clone: give the commit the build was cut from"
    # A --base off the target is a stacked build's: accepted when a landing ref or its tree proves it landed, and merged from it.
    local cut="" derived="" proving="" proof=""
    if ! "${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$base" "$main_sha" 2>/dev/null; then
        derive_base "$main_clone" "$main_sha" "$tip" "$base"
        [[ -n "$derived" && "$derived" == "$base" ]] \
            || refuse base-not-on-main "--base $base is not on $main_branch ($main_sha): the range would leave out the branch's commits before it; give the commit the build was cut from"
        cut=$("${GIT[@]}" -C "$main_clone" merge-base --end-of-options "$main_sha" "$tip") \
            || die "$main_branch and $branch have no merge base in $main_clone: nothing integrated"
    fi
    local status
    if [[ "$holder" == "$main_clone" ]]; then
        status=$("${GIT[@]}" -C "$main_clone" status --porcelain --ignore-submodules=all) || die "git status failed in $main_clone"
        [[ -z "$status" ]] || refuse main-dirty "$main_clone has uncommitted or untracked files: $main_branch fast-forwards only over a clean tree"
    elif [[ -n "$holder" ]]; then
        check_holder "$main_clone"
    fi
    if [[ -n "$worktree" ]]; then
        python3 "$OWNER_GIT" worktree "$worktree" > /dev/null || exit $?
        local off=() worktree_git=()
        while IFS= read -r flag; do off+=("$flag"); done < <(python3 "$OWNER_GIT" attributes "$worktree")
        (( ${#off[@]} > 0 )) || die "no git call runs in $worktree without --attr-source: nothing was integrated"
        # The worktree reads config the main clone may not (config.worktree, an includeIf onbranch), so its hooks too.
        hardened_git "$worktree"
        worktree_git=("${GIT[@]}")
        hardened_git "$main_clone"
        status=$("${worktree_git[@]}" "${off[@]}" -C "$worktree" status --porcelain --ignore-submodules=all) || die "git status failed in $worktree"
        [[ -z "$status" ]] || refuse worktree-dirty "$worktree has uncommitted or untracked files: commit them on $branch, or remove them, first"
    fi
    take_message "$main_clone"

    local tree
    if [[ "$main_sha" == "$base" ]]; then
        attributes_off "$main_clone"
        tree=$("${GIT[@]}" -C "$main_clone" rev-parse --verify "$tip^{tree}") || die "$tip has no tree: nothing integrated"
    else
        merge_onto "$main_clone" "$main_sha" "$tip" \
            "$base..$branch conflicts with $main_branch ($main_sha): nothing integrated; rebase $branch onto $main_branch first" \
            --merge-base="$base"
    fi

    local squash
    squash=$(printf '%s\n' "$message" | "${GIT[@]}" -C "$main_clone" commit-tree ${sign[@]+"${sign[@]}"} "$tree" -p "$main_sha" -F -) \
        || die "commit-tree failed: nothing integrated"
    move_target "$main_clone" "$squash"
    check_target_is_at "$main_clone" "$squash" "$branch"
    echo "integrated: $squash on $main_branch in $main_clone" | show
    write_landing_ref "$main_clone" "$tip" "$squash"

    local moved=false gated="" accepted
    if [[ "$main_sha" != "$base" ]]; then
        moved=true
        gated=$(merged_gated "$(dirname "$record")/MERGED-TREE.json" "$tree" "$main_sha" "$tip")
    fi
    accepted=$(accepted_json "$squash" "$tip" "$main_sha" "$moved" "$gated" "$main_branch" "$base") \
        || die "$squash is on $main_branch but its record could not be built; the dashboard reads this build as not accepted"
    write_accepted "$record" "$accepted" "$squash" "the dashboard reads this build as not accepted"

    if $moved; then
        [[ -z "$cut" ]] || echo "base: $base: $proof, so the range was merged from it" | show
        report_moved "$main_clone" "${cut:-$base}" "$base" "$main_sha" "$tip" "$squash" "$branch" "$main_branch"
        report_gated "$gated" "$(dirname "$record")/MERGED-TREE.json"
    else
        echo "$main_branch at the base: $squash carries the tree of $branch at $tip" | show
    fi

    echo "teardown is the Owner's; accept.sh never runs it:"
    if [[ -n "$worktree" ]]; then
        printf '  git -C %q worktree remove %q && git -C %q branch -D %q\n' "$main_clone" "$worktree" "$main_clone" "$branch"
    else
        printf '  git -C %q branch -D %q\n' "$main_clone" "$branch"
    fi
}

# Refused gates-invalid, before anything is read, unless --gates is a list of names merged_tree.py takes.
check_gates_form() {
    python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import merged_tree
sys.exit(0 if merged_tree.gate_list(sys.argv[2]) else 3)
' "$(dirname "$SELF")" "$gates"
    case $? in
        0) return 0 ;;
        3) refuse gates-invalid "--gates '$gates' is not one to eight distinct gate names joined by commas: name every gate the record must hold; nothing was read" ;;
        *) die "could not check --gates: nothing was read" ;;
    esac
}

# LANDED.json's JSON: $1 sha, $2 tip, $3 the target before the land, $4 the target's name, $5 the project branch's, $6 the
# shape, $7 moved (true|false), $8 --gates; stdin, the ids of the commits the project branch brought, newest first.
landed_json() {
    python3 -I -c '
import json, sys
from datetime import datetime, timezone
sha, tip, onto, branch, source, shape, moved, gates = sys.argv[1:9]
print(json.dumps({"sha": sha, "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"), "tip": tip,
                  "onto": onto, "branch": branch, "from": source, "shape": shape, "moved": moved == "true",
                  "gates": gates.split(","), "commits": sys.stdin.read().split()}))
' "$@"
}

# Refused from-mismatch unless the project folder $2 declares --from as its base for the main clone $1. Nothing read here
# is ever the source or the target; it is only compared.
check_from_declared() {
    local main_clone=$1 project_dir=$2 declared why
    if ! declared=$(python3 "$OWNER_GIT" declared-base "$project_dir" "$main_clone" 2>/dev/null); then
        why=$(python3 "$OWNER_GIT" declared-base "$project_dir" "$main_clone" 2>&1 >/dev/null)
        refuse from-mismatch "the declared base of the project $project_dir for $main_clone cannot be read (${why#owner_git: }): nothing landed"
    fi
    [[ -n "$declared" ]] \
        || refuse from-mismatch "the project $project_dir declares no base for $main_clone, so $from is not its project branch: nothing landed"
    [[ "$declared" == "$from" ]] \
        || refuse from-mismatch "the project $project_dir declares $declared as its base for $main_clone, not $from: nothing landed"
}

# Whether the main clone $1 has a branch spelled exactly $2 that is no symbolic ref. On a disk that ignores letter case
# rev-parse takes `Main` for main, and through a symbolic ref the branch that moves is another one.
is_plain_branch() {
    [[ "$("${GIT[@]}" -C "$1" for-each-ref --format='%(refname)%(symref)' "refs/heads/$2")" == "refs/heads/$2" ]]
}

# Dies when a checkout of the main clone $1 has a branch checked out whose name differs from the target $2 only by letter
# case: a disk that ignores case keeps both in one file, so moving the target would move that checkout's branch.
check_no_case_twin() {
    local checkout
    checkout=$("${GIT[@]}" -C "$1" worktree list --porcelain -z | python3 -I -c '
import os, sys
target, path = "refs/heads/" + sys.argv[1], ""
for field in sys.stdin.buffer.read().split(b"\0"):
    key, _, value = os.fsdecode(field).partition(" ")
    if key == "worktree":
        path = value
    elif key == "branch" and value != target and value.casefold() == target.casefold():
        print(path)
        break
' "$2") || die "could not list the checkouts of $1: nothing landed"
    [[ -z "$checkout" ]] || die "$checkout has a branch checked out whose name differs from $2 only by letter case, which some disks keep as one: switch it to another branch first; nothing landed"
}

# Dies when a checkout of the main clone $1 is stopped in a rebase of the target $2: it is on no branch, so no other check
# sees it, and ending the rebase writes the target: `git rebase --abort` would put back its id from before the land.
check_no_rebase() {
    local common checkout
    common=$("${GIT[@]}" -C "$1" rev-parse --path-format=absolute --git-common-dir) && checkout=$(python3 -I -c '
import os, sys
sys.path.insert(0, sys.argv[1])
import owner_git
main_clone, common, target = sys.argv[2], sys.argv[3], "refs/heads/" + sys.argv[4]
linked = os.path.join(common, "worktrees")
folders = [common] + [os.path.join(linked, name) for name in sorted(os.listdir(linked) if os.path.isdir(linked) else [])]
for folder in folders:
    # The merge backend keeps its state in rebase-merge, the apply backend in rebase-apply.
    names = [owner_git.read_entry(os.path.join(folder, state, "head-name")) for state in ("rebase-merge", "rebase-apply")]
    if any(name is not None and os.fsdecode(name).strip().casefold() == target.casefold() for name in names):
        link = owner_git.read_entry(os.path.join(folder, "gitdir"))
        print(main_clone if folder == common else os.path.dirname(os.fsdecode(link or b"").strip()) or folder)
        break
' "$SCRIPTS" "$1" "$common" "$2") || die "could not look for a rebase of $2 in the checkouts of $1: nothing landed"
    [[ -z "$checkout" ]] || die "$checkout is stopped in a rebase of $2, and ending it would write $2: finish it or abort it first; nothing landed"
}

# Whether the branch names $1 and $2 are one but for letter case. The dot keeps a line feed at a name's end.
is_same_but_for_case() {
    [[ "$(printf '%s.' "$1" | tr '[:upper:]' '[:lower:]')" == "$(printf '%s.' "$2" | tr '[:upper:]' '[:lower:]')" ]]
}

# A `held: ` line for each checkout of the main clone $1 that has the branch $2 checked out. Each path stays on its line:
# a session names its own worktrees, and these lines stand beside one the Owner pastes.
held_lines() {
    "${GIT[@]}" -C "$1" worktree list --porcelain -z | python3 -I -c '
import os, sys
main_clone, wanted = sys.argv[1], b"branch refs/heads/" + os.fsencode(sys.argv[2])
path, is_first = "", True
for field in sys.stdin.buffer.read().split(b"\0"):
    if field.startswith(b"worktree "):
        # The main entry names the git dir, not the clone, when that lives elsewhere (--separate-git-dir).
        path = main_clone if is_first else os.fsdecode(field[len(b"worktree "):])
        is_first = False
    elif field == wanted:
        sys.stdout.buffer.write(b"  held: " + os.fsencode(path).replace(b"\n", b" ").replace(b"\t", b" ") + b" has it checked out: git refuses the delete until that checkout is on another branch or removed\n")
' "$1" "$2" | show
}

# The checks of --land, each refused by name with exit 2 before anything is written, in this order after tip-missing and
# tip-invalid:
#   land-shape           --land names neither shape
#   gates-invalid        --gates is missing, or not one to eight distinct gate names joined by commas
#   from-invalid         --from fails the branch-name check
#   same-branch          --from is --onto, or differs from it only by letter case
#   onto-invalid, onto-missing   as for an accept; onto-missing too when the main clone itself has no branch of
#                        that exact name, or it is a symbolic ref
#   slug-invalid         <slug> is not one branch segment (SLUG_FORM), or ends .lock
#   message-outside, message-unreadable   as for --direct, when the line carries --message
#   repo-not-main-clone  --repo is a linked worktree; a path owner_git.py refuses is refused by its own line
#   accept-in-target     accept.sh, resolved, is inside the main clone or a worktree it lists
#   from-mismatch        --from is not the base <project_dir> declares for the main clone
#   from-missing         the main clone has no branch of that exact name, or it is a symbolic ref
#   tip-moved            --from's tip is not --tip
#   nothing-to-land      the target has the tip already; or, found once merged, the landed tree is the target's own
#   already-landed       <project_dir>/prs/<slug>/LANDED.json exists
#   record-unwritable    session_write.py would refuse to write it
#   main-dirty, onto-dirty   the checkout that holds the target has uncommitted or untracked files
#   message-missing, message-empty, message-git-default   the land makes a commit, and it has no message
#   range-conflicts      the tip does not merge cleanly onto the target
#   land-ungated         MERGED-TREE.json beside LANDED.json does not say that exactly the gates --gates lists each passed
#                        on the landed tree, for the target's id and the tip
# The landed tree is the tip merged onto the target by merge_onto, as merged_tree.py prepare merges it. --land=squash puts
# it on the target as one commit; --land=branch as one merge commit, the target its first parent, or, when the target has
# not moved, makes no commit and moves the target to the tip itself. No landing ref is read or written, and LANDED.json is
# the one file written. A checkout holding a branch that differs from the target only by letter case, or stopped in a
# rebase of the target, ends it with exit 1, nothing written. So does a target that is not at the landed commit after the
# move, with no record and no delete line, whatever git's merge left in the checkout.
land() {
    local project_dir slug=$2
    project_dir=$(real_path "$1")
    local folder="$project_dir/prs/$slug"
    local record="$folder/LANDED.json" gate_record="$folder/MERGED-TREE.json"
    local checked main_clone
    checked=$(python3 "$OWNER_GIT" worktree "$repo") || exit $?
    main_clone=$(printf '%s\n' "$checked" | sed -n 2p)
    [[ "$(printf '%s\n' "$checked" | sed -n 1p)" == "$main_clone" ]] \
        || refuse repo-not-main-clone "--repo $repo is a linked worktree of $main_clone: name the main clone; nothing landed"
    hardened_git "$main_clone"
    refuse_in_target "$main_clone"
    check_from_declared "$main_clone" "$project_dir"

    local main_branch=$onto main_sha tip checked_out
    main_sha=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --quiet --end-of-options "refs/heads/$main_branch^{commit}") \
        && is_plain_branch "$main_clone" "$main_branch" \
        || refuse onto-missing "$main_clone has no branch spelled $main_branch, or it is a symbolic ref to another: nothing landed"
    tip=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --quiet --end-of-options "refs/heads/$from^{commit}") \
        && is_plain_branch "$main_clone" "$from" \
        || refuse from-missing "$main_clone has no branch spelled $from, or it is a symbolic ref to another: nothing landed"
    check_tip_moved "$tip" "$from"
    ! "${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$tip" "$main_sha" 2>/dev/null \
        || refuse nothing-to-land "$main_branch ($main_sha) already has $from at $tip: nothing landed"
    [[ ! -e "$record" && ! -L "$record" ]] \
        || refuse already-landed "$record exists: a land is recorded once, under one name; nothing landed. A session can write that file: check git log $main_branch in $main_clone"
    python3 "$SESSION_WRITE" check "$record" 2>/dev/null \
        || refuse record-unwritable "$record could not be written (prs/$slug/ missing, or a link): nothing landed"

    # The checkout matters only as the target's holder: a main clone on no branch holds nothing.
    checked_out=$("${GIT[@]}" -C "$main_clone" symbolic-ref --quiet HEAD) || checked_out=""
    check_no_case_twin "$main_clone" "$main_branch"
    check_no_rebase "$main_clone" "$main_branch"
    find_holder "$main_clone" "$main_branch" "${checked_out#refs/heads/}"
    if [[ "$holder" == "$main_clone" ]]; then
        local status
        status=$("${GIT[@]}" -C "$main_clone" status --porcelain --ignore-submodules=all) || die "git status failed in $main_clone"
        [[ -z "$status" ]] || refuse main-dirty "$main_clone has uncommitted or untracked files: $main_branch moves only over a clean tree; nothing landed"
    elif [[ -n "$holder" ]]; then
        check_holder "$main_clone"
    fi

    local is_moved=false
    "${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$main_sha" "$tip" 2>/dev/null || is_moved=true
    local makes_commit=true kind=squash parents=(-p "$main_sha") manner="as one squash" left_behind
    if [[ "$shape" == branch ]]; then
        kind=merge parents+=(-p "$tip") manner="the whole branch, as one merge commit"
        $is_moved || { makes_commit=false; manner="the whole branch, with no new commit"; }
    fi
    if $makes_commit; then
        $has_message_file || refuse message-missing "this land makes a commit: write its message to $folder/commit-message.txt and add --message with that path; nothing landed"
        take_message "$main_clone" "$kind"
    fi

    local tree main_tree cut="" moved_line="" commits total held gated accepted landed
    merge_onto "$main_clone" "$main_sha" "$tip" \
        "$from ($tip) conflicts with $main_branch ($main_sha): nothing has landed. Resolve it on $from, in whatever way you choose; then the gates run again on the new merged tree, and the line names the new tip"
    main_tree=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --end-of-options "$main_sha^{tree}") || die "$main_sha has no tree: nothing landed"
    [[ "$tree" != "$main_tree" ]] \
        || refuse nothing-to-land "$from at $tip changes nothing on $main_branch ($main_sha), which has its tree already: nothing landed"
    gated=$(merged_gated "$gate_record" "$tree" "$main_sha" "$tip" --gates="$gates")
    [[ "$gated" == yes ]] \
        || refuse land-ungated "no record at $gate_record says that exactly these gates each passed on the tree this land makes ($tree), from $tip onto $main_branch at $main_sha: ${gates//,/, }. Nothing landed"

    # Everything that can fail runs before the target moves, so only the move's own check and the record's write follow it.
    if $is_moved; then
        cut=$("${GIT[@]}" -C "$main_clone" merge-base --end-of-options "$main_sha" "$tip") \
            || die "$main_branch and $from have no merge base in $main_clone: nothing landed"
        moved_line=$(report_commits_since "$main_clone" "$cut" "$main_sha" "$main_branch") || exit 1
    fi
    commits=$("${GIT[@]}" -C "$main_clone" rev-list --max-count="$LANDED_COMMITS_LIMIT" --end-of-options "$main_sha..$tip") \
        || die "rev-list failed in $main_clone: nothing landed"
    total=$("${GIT[@]}" -C "$main_clone" rev-list --count --end-of-options "$main_sha..$tip") && [[ "$total" =~ ^[0-9]+$ ]] \
        || die "rev-list failed in $main_clone: nothing landed"
    held=$(held_lines "$main_clone" "$from") || die "could not list the checkouts of $main_clone: nothing landed"
    if $makes_commit; then
        landed=$(printf '%s\n' "$message" | "${GIT[@]}" -C "$main_clone" commit-tree ${sign[@]+"${sign[@]}"} "$tree" "${parents[@]}" -F -) \
            || die "commit-tree failed: nothing landed"
        left_behind=", and $landed is unreferenced"
    else
        landed=$tip
        left_behind=""
    fi
    accepted=$(printf '%s\n' "$commits" | landed_json "$landed" "$tip" "$main_sha" "$main_branch" "$from" "$shape" "$is_moved" "$gates") \
        || die "the land record could not be built: nothing landed"
    move_target "$main_clone" "$landed" "$left_behind"
    check_target_is_at "$main_clone" "$landed" "$from"

    echo "landed: $landed on $main_branch in $main_clone: $from at $tip, $manner" | show
    ! $is_moved || printf '%s\n' "$moved_line"
    if ! $makes_commit; then
        ! $has_message_file || echo "message not used: this land made no commit to carry $message_file" | show
        (( ${#sign[@]} == 0 )) || echo "not signed: this land made no commit for -S to sign"
    fi
    echo "gated: yes: $gate_record says each of these passed on the tree that landed: ${gates//,/, }" | show
    write_accepted "$record" "$accepted" "$landed" "the dashboard cannot tell which units it landed"
    (( 10#$total <= LANDED_COMMITS_LIMIT )) \
        || echo "commits: the record lists the newest $LANDED_COMMITS_LIMIT of the $total that landed" | show

    echo "the project branch is the Owner's to delete; accept.sh never runs it:"
    echo "  first, base must be removed from the entry for $main_clone in $project_dir/robowright.json, before the branch is deleted: a declared base that names no branch stops the project's launches" | show
    printf '  git -C %q branch -D %q\n' "$main_clone" "$from"
    [[ -z "$held" ]] || printf '%s\n' "$held"
}

if $is_land; then
    [[ ${#positionals[@]} -eq 2 ]] && ! $is_direct && ! $has_base && $has_repo && $has_from && $has_onto || die "$LAND_USAGE"
    check_tip_form
    [[ "$shape" == squash || "$shape" == branch ]] \
        || refuse land-shape "--land must say how the project branch lands: --land=squash, as one commit, or --land=branch, the whole branch"
    check_gates_form
    python3 "$OWNER_GIT" from "$from" || exit "$EXIT_REFUSED"
    # Before --onto is looked up: whether git finds another spelling of a branch depends on the disk.
    ! is_same_but_for_case "$from" "$onto" \
        || refuse same-branch "--from $from and --onto $onto are one branch, or differ only by letter case, which some disks keep as one: a land puts one branch on another"
    check_onto_form
    check_slug_form "${positionals[1]}"
    if $has_message_file; then
        check_message_place "${positionals[0]}" "${positionals[1]}"
        read_message
    fi
    land "${positionals[0]}" "${positionals[1]}"
    exit 0
fi
if $is_direct; then
    [[ ${#positionals[@]} -eq 2 ]] && $has_base || die "$USAGE"
    check_tip_form
    check_onto_form
    $has_message_file || refuse message-missing "accept.sh takes the squash message from a file: write it, then run $INSTALLED --direct --base $base --tip $expected_tip --message $(real_path "${positionals[0]}")/prs/${positionals[1]}/commit-message.txt$(onto_option) ${positionals[0]} ${positionals[1]}"
    check_message_place "${positionals[0]}" "${positionals[1]}"
    read_message
    direct_accept "${positionals[0]}" "${positionals[1]}"
    exit 0
fi
[[ ${#positionals[@]} -eq 1 ]] && ! $has_base || die "$USAGE"
session_dir=${positionals[0]}
check_tip_form
check_onto_form
$has_message_file || refuse message-missing "accept.sh takes the squash message from a file: write it, then run $INSTALLED --tip $expected_tip --message $(real_path "$session_dir")/prs/<unit>/commit-message.txt$(onto_option) $session_dir"
check_message_place "$session_dir"
read_message
run_json="$session_dir/run.json"
[[ -f "$run_json" ]] || die "$run_json does not exist"

# One line each: phase, worktree, accepted.sha, base_sha; a field that is not a string prints empty, and so does a
# base_sha holding a newline.
fields=$(python3 -I -c '
import json, sys
run = json.load(open(sys.argv[1]))
accepted = run.get("accepted") if isinstance(run.get("accepted"), dict) else {}
base_sha = run.get("base_sha") if isinstance(run.get("base_sha"), str) and "\n" not in run.get("base_sha") else ""
for value in (run.get("phase"), run.get("worktree"), accepted.get("sha"), base_sha):
    print(value if isinstance(value, str) else "")
' "$run_json" 2>/dev/null) || die "$run_json is not readable JSON"
phase=$(printf '%s\n' "$fields" | sed -n 1p)
worktree=$(printf '%s\n' "$fields" | sed -n 2p)
accepted_sha=$(printf '%s\n' "$fields" | sed -n 3p)
base_sha=$(printf '%s\n' "$fields" | sed -n 4p)
# Session text: compared with the base git derives on a moved target, never used as one, never printed unless a full id.
is_base_sha_formed=false
[[ "$base_sha" =~ $COMMIT_FORM ]] && is_base_sha_formed=true

[[ "$phase" == "done" ]] || refuse phase-not-done "run.json phase is '${phase:-preflight}': only a done session is accepted"
[[ -z "$accepted_sha" ]] || refuse already-accepted "run.json.accepted says $accepted_sha: this session is on main already"
[[ -f "$session_dir/INTAKE.md" ]] || refuse intake-missing "$session_dir/INTAKE.md does not exist: the Lead's intake comes before the accept"
[[ -d "$worktree" ]] || die "run.json.worktree '$worktree' is not a directory"

# owner_git.py prints its own refusal line and exits 2; the main clone is the configured repository.
checked=$(python3 "$OWNER_GIT" worktree "$worktree") || exit $?
worktree=$(printf '%s\n' "$checked" | sed -n 1p)
main_clone=$(printf '%s\n' "$checked" | sed -n 2p)
hardened_git "$worktree"
worktree_git=("${GIT[@]}")
hardened_git "$main_clone"
refuse_in_target "$main_clone"
check_onto_declared "$main_clone" "this session's project" session-base "$session_dir"

# The target: --onto's branch, else the main clone's checked-out branch, which then holds it. Its id is read once.
branch=$("${worktree_git[@]}" -C "$worktree" symbolic-ref --short HEAD) || die "$worktree has no branch checked out"
# The full refname, so a tag of the same name never makes git print the short name `heads/<branch>`.
checked_out=$("${GIT[@]}" -C "$main_clone" symbolic-ref HEAD) && [[ "$checked_out" == refs/heads/?* ]] \
    || die "$main_clone has no branch checked out"
checked_out=${checked_out#refs/heads/}
main_branch=${onto:-$checked_out}
find_holder "$main_clone" "$main_branch" "$checked_out"
main_sha=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --end-of-options "refs/heads/$main_branch^{commit}") \
    || die "$main_clone has no branch $main_branch"
tip=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --end-of-options "$branch^{commit}") || die "$branch does not resolve in $main_clone"
check_tip_moved "$tip" "$branch"

# Moved: main gained commits the tip lacks, so the tip is merged onto it, from the base git derives (derive_base) or
# else finds. Nothing for the merge is read from run.json: base_sha is only compared with that base.
is_moved=false
"${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$main_sha" "$tip" 2>/dev/null || is_moved=true
if [[ "$holder" == "$main_clone" ]]; then
    status=$("${GIT[@]}" -C "$main_clone" status --porcelain --ignore-submodules=all) || die "git status failed in $main_clone"
    [[ -z "$status" ]] || refuse main-dirty "$main_clone has uncommitted or untracked files: $main_branch fast-forwards only over a clean tree"
elif [[ -n "$holder" ]]; then
    check_holder "$main_clone"
fi
unit_folder=$(dirname "$message_file")
accept_record="$unit_folder/ACCEPTED.json"
python3 "$SESSION_WRITE" check "$accept_record" 2>/dev/null \
    || refuse record-unwritable "$accept_record could not be written (a link, or not a file): nothing was integrated"

take_message "$main_clone"

derived=""
if $is_moved; then
    cut=$("${GIT[@]}" -C "$main_clone" merge-base --end-of-options "$main_sha" "$tip") \
        || die "$main_branch and $branch have no merge base in $main_clone: nothing integrated"
    carry="carry it over with a follow-up build cut from $main_branch: pick only the session's own commits there, those after the tip its brief says it was cut from, review it, accept it with --direct, then record this session with python3 $SESSION_STATE $session_dir accept --head <that commit>"
    derive_base "$main_clone" "$main_sha" "$tip" "$tip"
    [[ "$derived" != "$tip" ]] \
        || refuse base-mismatch "$branch is at $tip, and $proof: nothing is left to integrate, and nothing integrated. Check first whether $proving is this session's own landing"
    $is_base_sha_formed \
        || refuse base-mismatch "run.json base_sha is missing or not a full commit id, so the commit $branch was cut from cannot be checked: nothing integrated; $carry"
    if [[ -n "$derived" ]]; then
        [[ "$derived" == "$base_sha" ]] \
            || refuse base-mismatch "git derives $derived as the base of $branch ($proof), but run.json base_sha names $base_sha: nothing integrated; $carry"
    else
        "${GIT[@]}" -C "$main_clone" merge-base --is-ancestor --end-of-options "$base_sha" "$main_sha" 2>/dev/null \
            || refuse base-mismatch "run.json base_sha $base_sha is not on $main_branch ($main_sha), and $main_branch has the tree of no commit of $branch: nothing integrated. The earlier unit it was cut from must be accepted first; if it already was, $carry"
    fi
    merge_onto "$main_clone" "$main_sha" "$tip" \
        "$branch ($tip) conflicts with $main_branch ($main_sha), which moved after the session was cut: nothing integrated. Carry it over with a follow-up build cut from $main_branch: pick the session's commits there, review it, accept it with --direct, then record this session with python3 $SESSION_STATE $session_dir accept --head <that commit>" \
        ${derived:+"--merge-base=$derived"}
else
    tree=$("${GIT[@]}" -C "$main_clone" rev-parse --verify "$tip^{tree}") || die "$tip has no tree: nothing integrated"
fi

squash=$(printf '%s\n' "$message" | "${GIT[@]}" -C "$main_clone" commit-tree ${sign[@]+"${sign[@]}"} "$tree" -p "$main_sha" -F -) \
    || die "commit-tree failed: nothing integrated"
move_target "$main_clone" "$squash"
check_target_is_at "$main_clone" "$squash" "$branch"
echo "integrated: $squash on $main_branch in $main_clone" | show
write_landing_ref "$main_clone" "$tip" "$squash"

python3 "$SESSION_STATE" "$session_dir" accept --head "$squash" \
    || die "$squash is on $main_branch but run.json.accepted was not written; apply: python3 $SESSION_STATE $session_dir accept --head $squash"

gated=""
$is_moved && gated=$(merged_gated "$unit_folder/MERGED-TREE.json" "$tree" "$main_sha" "$tip")
accepted=$(accepted_json "$squash" "$tip" "$main_sha" "$is_moved" "$gated" "$main_branch") \
    || die "$squash is on $main_branch but $accept_record could not be built; run.json.accepted names it"
write_accepted "$accept_record" "$accepted" "$squash" "run.json.accepted names it"

if $is_moved; then
    [[ -z "$derived" ]] || echo "base: $derived: $proof, so the tip was merged from it" | show
    report_moved "$main_clone" "$cut" "${derived:-$cut}" "$main_sha" "$tip" "$squash" "$branch" "$main_branch"
    report_gated "$gated" "$unit_folder/MERGED-TREE.json"
else
    main_tree=$("${GIT[@]}" -C "$main_clone" rev-parse --verify --end-of-options "refs/heads/$main_branch^{tree}")
    tip_tree=$("${GIT[@]}" -C "$main_clone" rev-parse "$tip^{tree}")
    if [[ "$main_tree" == "$tip_tree" ]]; then
        echo "tree-identical: yes ($main_branch has $main_tree, the tree of $branch at $tip)" | show
    else
        echo "tree-identical: NO ($main_branch has $main_tree, $branch at $tip has $tip_tree)" | show
        exit 1
    fi
fi

collect_unit_branches "$main_clone" "$branch" "$tip"
echo "teardown is the Owner's; accept.sh never runs it:"
printf '  git -C %q worktree remove %q' "$main_clone" "$worktree"
if (( ${#teardown_branches[@]} > 0 )); then
    printf ' && git -C %q branch -D' "$main_clone"
    printf ' %q' "${teardown_branches[@]}"
fi
printf '\n'
for kept in ${kept_branches[@]+"${kept_branches[@]}"}; do
    echo "kept: $kept holds a commit $branch at $tip lacks: read it before you delete it" | show
done
