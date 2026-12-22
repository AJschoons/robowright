# rw-git — behaviour table

`skills/robowright/scripts/rw_git.py`, run as `rw-git`: the one program a sandboxed session uses to write a
repository's git directory. It runs outside the sandbox, as the Owner, so every row below is about what it refuses
to do, or what it keeps git from running.

Every test runs against a scratch `HOME` whose `.gitconfig` names a made-up identity and whose
`.claude/robowright/launch.json` lists one scratch repository `sample`, with a sessions root and a projects root
beside it. The repository has a linked worktree at `<repo>/.worktrees/sample-001-x` on `robowright/sample-001-x`.
A test that needs a remote patches the module's protocol allowlist in a child process (`file`, `http`), since a
scratch remote cannot be `ssh` or `https`; the shipped list is checked on its own (P1).

A marker test plants the program as a script that touches `<scratch>/markers/<key>` and exits 1, so a key that runs
fails loudly as well as leaving its marker.

Source of every expected value: the brief (`briefings/git-broker.md`, bound 1, "Verify"), the scope
(`design/u46/SCOPE.md`, "The design"), and `git help config` for which keys name a program.

## Where it runs

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| W1 | a worktree of a listed repository at `<repo>/.worktrees/<slug>` is served | the worktree, a new file | `rw-git add f` from it | exit 0, `f` staged | bound 1, "Where it runs" |
| W2 | the main checkout of a listed repository is served | the main checkout, a new file | `rw-git add f` | exit 0, `f` staged | bound 1 |
| W3 | a checkout of a repository `repos` does not list is refused | a second repository, not in `repos` | `rw-git add f` there | exit 2, `refused: worktree-unlisted`, nothing staged | bound 1 |
| W4 | a subdirectory of a worktree is not a worktree | `cwd` = `<worktree>/sub` | `rw-git add f` | exit 2, `refused: worktree-unlisted` | bound 1; the check compares the whole path |
| W5 | no `repos` in `launch.json`, nothing is trusted | `launch.json` without `repos` | `rw-git add f` | exit 2, `refused: launch-config`, nothing staged | bound 1, "membership" |
| W6 | a `repos` entry spelled through a link is refused | the entry names the repository through a symlink | `rw-git add f` | exit 2, `refused: launch-config` naming the link | bound 1, "no link at any prefix" |
| W7 | a listed worktree whose `.git` names another git dir is refused | the worktree's `.git` file names the main clone's git dir | `rw-git add f` | exit 2, `refused: worktree-foreign-gitdir` | bound 1 |
| W7.1 | the refusal for a directory outside every listed checkout says what rw-git serves | a repository `repos` does not list (W3's) | `rw-git add f` there | exit 2, `refused: worktree-unlisted:` naming `repos`, `desktop_roots` and a granted folder | U52a brief D2: "a worktree or main checkout of a `repos` repository, or a main checkout under a `desktop_roots` entry or a granted folder" |
| W7.2 | … and for a directory that is no repository, it claims neither way | a plain directory under the scratch root | `rw-git add f` there | exit 2, the same text as W7.1; nothing saying the directory is or is not a repository | U52a brief D2: "Wording only: run no git in the unlisted directory" |
| W7.3 | owner_git's untrusted-configuration hint passes through | as W7.1, plus a `robowright.json` under the projects root naming a repository `repos` does not list | `rw-git add f` | exit 2, `refused: worktree-unlisted:` with owner_git's text and its hint, not W7.1's | U52a brief D2: "the `:369` hint codes … pass through as today" |
| W7.4 | a foreign git dir passes through | W7's fixture | `rw-git add f` | exit 2, `refused: worktree-foreign-gitdir:` with owner_git's text, not W7.1's | U52a brief D2: "`worktree-foreign-gitdir` (`:373`) … pass through" |
| W8 | a worktree at the old place, `<repo>/.claude/worktrees/<slug>`, is an unmanaged checkout | a worktree at `<repo>/.claude/worktrees/sample-002-y` on `robowright/sample-002-y` | `rw-git where` there | exit 0, `kind: unmanaged` | old-place brief R1: "A linked worktree whose parent is `<repo>/.claude/worktrees` is an unmanaged checkout"; D1: rw-git keeps only `.worktrees`; D2: served as unmanaged, not refused. Retires U46 bound 4's "keeps working" (D6) |

## Its environment

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| E1 | `GIT_DIR` from the caller is dropped | `GIT_DIR` names a second repository | `rw-git add f` | `f` staged in the worktree; the second repository's index unchanged | bound 1, "drops every `GIT_*`" |
| E2 | `GIT_CONFIG_PARAMETERS` from the caller is dropped | it carries `core.fsmonitor=<marker>` and an author name | `add`, `commit` | no marker; the commit's author is the scratch identity | bound 1 |
| E3 | `GIT_EXEC_PATH` from the caller is dropped | it names a folder of `git-*` marker scripts | `add`, `commit`, `switch -c` | no marker | bound 1 |
| E4 | git comes from a fixed path, not `PATH` | a `git` marker script first on `PATH` | `add` | no marker; `f` staged | bound 1, "resolves `git` from a fixed trusted path (not `PATH`)" |
| E5 | `HOME` comes from the account database, not the caller | `HOME` names a folder holding a `launch.json` that lists the repository and a `.gitconfig` naming a marker credential helper | `fetch` from an http origin | no marker; the origin was reached | design: `HOME` chooses `launch.json` and git's global config, whose credential helpers rw-git puts back; an `HOME=… rw-git` prefix must not choose them |
| E6 | `XDG_CONFIG_HOME` from the caller is dropped | it names a folder whose `git/config` names a marker credential helper | `fetch` from an http origin | no marker; the origin was reached | design: git reads `$XDG_CONFIG_HOME/git/config` as global config too |
| E7 | `DEVELOPER_DIR` from the caller is dropped, before rw-git's own lookups too (macOS) | it names a folder whose `usr/bin/xcrun` is a marker | `rw-git add f` | exit 0; no marker; `f` staged | design: macOS's `/usr/bin/git` is an xcrun shim that runs `$DEVELOPER_DIR/usr/bin/xcrun`; rw-git keeps only the variables `KEPT` names |

## Its arguments and subcommands

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| S1 | `add <paths>` stages exactly those paths, relative or absolute inside the worktree | two new files | `add a <abs>/b` | both staged, a third file not | bound 1 |
| S2 | `restore --staged <paths>` unstages | a staged file | `restore --staged f` | not staged; the file unchanged | bound 1 |
| S3 | `restore <paths>` puts the index copy back in the worktree | a tracked file edited | `restore f` | the file reads as committed | load-bearing-tests reverts a mutation; a session cannot take the index lock |
| S4 | `commit --message-file` commits exactly as `git commit -F` does today | the message file in the session folder, a staged change | `commit --message-file <f>` | one commit: the scratch identity as author and committer, no `gpgsig`, the message bytes as `git commit -F` writes them in a twin repository | bound 1, "Commits are the same as today's" |
| S5 | `switch -c` makes the hook's branch | on `robowright/sample-001-x` | `switch -c robowright/sample-001-x-u2` | on the new branch | bound 1; the hook's Naming |
| S6 | `switch` goes back to an own branch | on `robowright/sample-001-x-u2` | `switch robowright/sample-001-x` | on it | bound 1 |
| S7 | `rebase <full id>` rebases the own branch, non-interactively, and says where it was | the branch behind a new base commit | `rebase <base id>` | the branch's parent is the base; stdout names the old tip | bound 1 |
| S8 | `rebase --autosquash <id>` folds a `fixup!` commit | a commit and its `fixup!` | `rebase --autosquash <base id>` | one commit | worker handbook's fold |
| S9 | `rebase --abort` and `--continue` finish a stopped rebase | a conflicting rebase | `--abort`; then again, resolve, `add`, `--continue` | back on the old tip; then the rebased tip | a stopped rebase is otherwise stuck: a session cannot write the git dir |
| S10 | `cherry-pick <full id>` applies one commit | a commit on another own branch | `cherry-pick <id>` | its change on HEAD | bound 1 |
| S11 | `cherry-pick --abort` and `--continue` finish a stopped pick | a conflicting pick | `--abort`; again, resolve, `--continue` | back; then picked | as S9 |
| S12 | `stash push` and `stash pop` keep to this worktree's entry | an entry another worktree pushed after this one's | `stash push f`, then the other's push, then `stash pop` | this worktree's change back, the other's entry still listed | bound 1; SECURITY.md: worktrees share `refs/stash` |
| S13 | `fetch` updates origin's remote-tracking branches only | origin has a new commit on `main` | `fetch` | `refs/remotes/origin/main` moves; local `main` does not | bound 1 |
| S14 | `push <own branch>` pushes that branch only, with no tags; `--force-with-lease` rewrites it | a hook saying `publish_strategy: draft-pr`; a tag | `push robowright/sample-001-x`, then amend and `push --force-with-lease …` | origin holds that branch and no tag; then the rewritten tip | bound 1 |
| S15 | `--help` documents subcommands, refusals and exit codes | — | `rw-git --help` | exit 0, every subcommand and refusal code named | bound 1, "Exit codes and output" |
| S16.1 | a helper keyed by a URL holding `=` is put back whole | beside S16's helper, one under `[credential "https://h.invalid/p?a=b"]` | `fetch` | git parses every option; the origin sees credentials | gate F4: `-c` splits at the first `=`; C1 "never `-c` for a key whose middle segment is a name" |
| S16 | the Owner's own credential helper still answers | a helper in the scratch global config; an http origin answering 401 | `fetch` | the origin sees credentials | "only the Owner's system and global helpers are put back": an https push needs them |

## Refusals

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| R1 | anything but the typed subcommands is refused | — | `rw-git status`, `reset --hard`, `branch -D x`, `config k v`, `init`, `commit -m x`, `commit --no-verify …`, `push --force …`, `rebase -i …`, `rebase --exec …`, `-c k=v add f` | each exit 2, `refused: usage`, git never runs | bound 1, "Absent, not off" |
| R2 | a path outside the worktree is refused | — | `add ../x`, `add /etc/hosts`, `add sub/../../x` | exit 2, `refused: path-outside`, nothing staged | bound 1, "Paths must stay inside the worktree" |
| R3 | a path through a linked folder is refused | `link` → a folder outside | `add link/f` | exit 2, `refused: path-outside` | bound 1 |
| R4 | a path naming a `.git` is refused, in any case | — | `add .git/config`, `add sub/.GIT/x` | exit 2, `refused: path-outside` | the git dir is what the sandbox denies |
| R5 | `switch -c` makes only the hook's branch | — | `switch -c main`, `robowright/sample-002-y`, `feature/x` | exit 2, `refused: branch-not-own`, no branch made | bound 1, "the project hook's branch convention only" |
| R6 | `switch` goes only to an own branch | `main` exists | `switch main` | exit 2, `refused: branch-not-own`, still on the own branch | bound 1, "own branches only" |
| R7 | nothing commits, rebases, picks or stashes on a branch that is not own | the worktree on `main`, then detached | `commit`, `rebase`, `cherry-pick`, `stash push` | exit 2, `refused: head-not-own`, no new commit | bound 1, "anything touching `main`" |
| R8 | the main checkout takes no message from a session folder | the main checkout on `notes`, a message under `<sessions_root>/<slug>/`, no folder granted | `commit --message-file …` | exit 2, `refused: message-file`; HEAD stays | U48 B1 replaced `head-not-own` here: an unmanaged checkout commits, its message from a temp or granted folder only (B3) |
| R9 | a rebase or pick target is a full id of a commit in this repository | — | a short id, a branch name, 40 hex naming nothing | exit 2, `refused: commit-unknown` | bound 1, "`rebase <full sha>`… onto a commit of that repo" |
| R10 | the message file lies under the session's own folders | files in the worktree, `$TMPDIR`, another session's folder, a project's `prs/` for another slug | `commit --message-file <each>` | exit 2, `refused: message-file`, no commit | bound 1, "from a file under the session's own folders" |
| R11 | the message file is a plain file read without following a link | a symlink to an own file; a folder link on its path; a FIFO; 65 KiB | `commit --message-file <each>` | exit 2, `refused: message-file`, no commit, no wait | the read runs as the Owner |
| R12 | a push leaves only where the hook publishes pushed branches | the hook says `local-branch`; no hook | `push robowright/sample-001-x` | exit 2, `refused: push-unpublished`, origin unchanged | bound 1, "the project hook's publishing pattern" |
| R13 | a push names an own branch | `publish_strategy: draft-pr` | `push main` | exit 2, `refused: branch-not-own` | bound 1, "never a protected branch" |
| R14 | `stash pop` with no entry of this worktree pops nothing | only another worktree's entry | `stash pop` | exit 2, `refused: stash-none`, the entry kept | as S12 |
| R15 | git failing is exit 1 | a commit with nothing staged | `commit --message-file …` | exit 1, git's message on stderr | bound 1, "Exit codes" |
| R16 | a path whose attributes would make plain `git add` store other bytes is refused, and nothing is staged | `.gitattributes`: `*.dat filter=ptr`, `*.id ident`, `*.enc working-tree-encoding=UTF-16`, with `filter.ptr.clean` a marker | `add` each such file; `add .` | exit 2, `refused: attributes` naming the path and attribute; nothing staged; no marker | review 1 F2: rw-git reads no attributes, so it would store the raw bytes where plain `git add` (today's commits, bound 1) stores converted ones |
| R17 | a line-ending attribute refuses a file with a CRLF | `*.txt text eol=lf`, `*.eol eol=crlf`; `a.txt` and `i.eol` are `one\r\ntwo\r\n` | `add` each | exit 2, `refused: attributes`; nothing staged | review 1 F2: plain `git add` stores `one\ntwo\n` for each; `eol` alone forces text (R24) |
| R18 | a line-ending attribute passes a file git would not convert | `*.txt text eol=lf`, `* text=auto`, `*.raw -text eol=lf`; `b.txt` is `one\ntwo\n`; `c.bin` holds a NUL and `\r\n`; `d.raw` is `one\r\ntwo\r\n`; `e.bin` is `one\rtwo\r\n` (a lone CR); `f.bin` is `one\r\ntwo\r` (a lone CR last); `g.txt` is `one\rtwo\n` | `add` all six | exit 0; all staged, byte for byte | git's `convert.c`: no CRLF in `b.txt` or `g.txt` (a forced `text` keeps a lone CR); `text=auto` takes a NUL or a lone CR for binary; `-text` turns conversion off, `eol` too |
| R19 | the check follows no link, and a FIFO does not stop it | `* text`; a FIFO `p.txt` and a link `l.txt` to a file holding CRLF | `add .` | returns at once, exit 0; `l.txt` staged as a link | rw-git runs as the Owner: a link would read outside the worktree. git lists no FIFO; the read's `O_NONBLOCK` is shared with the message file's, and R11 kills its removal (TEST-LEDGER, M74) |
| R20 | a listed folder is no file to scan | `* text`; `sub/` an untracked repository with one commit; a tracked `t.txt` now a folder holding `f` | `add .` | exit 0; no traceback; `t.txt/f` staged | review 2 F1: git lists the repository as `sub/`, and the replaced file as `t.txt`, with no slash; plain `git add .` stages both |
| R21 | a forced `text`, or the older `crlf`, refuses a CRLF even in a file holding a NUL | `*.txt text`, `*.old crlf`; `a.txt` is `one\r\ntwo\0\r\n`, `h.old` is `one\r\ntwo\r\n` | `add` each | exit 2, `refused: attributes`; nothing staged | review 2 F2; git's `convert.c`: only `text=auto` takes a NUL for binary; `eol` alone forces text (R24) |
| R22 | the scan follows no link at any folder | `d/f` tracked; then `d` a link to an outside folder whose `f` holds CRLF; `* text` | `add d` | exit 0: the outside file is never read, so it cannot decide the result | review 2 F3: refused-or-staged would tell the caller a bit of a file outside, read as the Owner |
| R23 | a deletion stores no bytes, so its attributes do not matter | `*.dat filter=ptr`; `b.dat` tracked, then deleted | `add b.dat` | exit 0; the deletion staged | review 2 F5 |
| R24 | `eol` alone forces text: a CRLF is refused whatever else the file holds | `* eol=lf`; `a.txt` is `one\0\r\ntwo\r\n`, `b.txt` `one\rtwo\r\n`, `c.txt` `one\r\ntwo\r` | `add` each | exit 2, `refused: attributes`; nothing staged | review 3 F1, F3; plain git converts each (`evidence/probe-convert.py`): `convert_attrs` makes `eol` with no `text` a forced text, not auto |
| R25 | the Owner's `core.autocrlf` is weighed on both sides | `core.autocrlf=input` in the Owner's config; `*.bin -text`, `*.ctl text`; `a.bin` `one\r\ntwo\r\n`, `c.ctl` `one\x01\x01two\r\n`, `u.txt` `one\r\ntwo\r\n` | `add` each | `a.bin` and `c.ctl` refused; `u.txt` staged as `one\ntwo\n` | review 3 F2: rw-git's `add` applies `core.autocrlf` to `a.bin` (its `-text` unread), plain git does not; plain git forces `c.ctl` to text, rw-git's autocrlf takes it for binary; `u.txt` has no attribute, so both convert |
| R26 | `text=auto` takes a file of control bytes, or a NUL, for binary, and counts a CRLF split across reads | `* text=auto`; `a.bin` `one\x01\x01two\r\n`, `b.bin` `one\x7ftwo\r\n`, `f.bin` 200 `a`s then `\0\r\n`, `h.bin` `\x01` then 200 `\r\n`; `e.txt` `one\r\ntwo\x1a`, `g.txt` 1 MiB less one `a` then `\r\ntwo\r\n` | `add a.bin b.bin f.bin h.bin`; `add` each of `e.txt`, `g.txt` | the first four staged byte for byte; `e.txt` and `g.txt` refused | `convert_is_binary`: a NUL, or more than one control byte per 128 printable ones, is binary, a CR or LF counting as neither; a final `\x1a` is not counted, so `e.txt` is text; `g.txt`'s first CRLF straddles rw-git's 1 MiB read; plain git converts both |
| R27 | `text=auto` keeps a file whose index copy already holds a CRLF | `* text=auto`; `a.txt` tracked as `one\r\n`, `b.txt` as `one\0\r\n`; each now `one\r\ntwo\r\n` | `add a.txt`; `add b.txt` | `a.txt` staged byte for byte; `b.txt` refused | `has_crlf_in_index`: only a text index copy holding a CRLF stops the conversion; `b.txt`'s is binary |
| R28 | an attribute rw-git reads too makes no difference | `*.txt text` in the repository's `info/attributes`, none in the checkout; `a.txt` `one\r\ntwo\r\n` | `add a.txt` | exit 0; staged as `one\ntwo\n` | git reads `info/attributes` under `--attr-source` too, so both sides convert |
| R29 | `core.autocrlf=false` leaves rw-git's own `add` converting nothing | `core.autocrlf=false` in the Owner's config; `* text=auto`; `a.txt` `one\r\ntwo\r\n` | `add a.txt` | exit 2, `refused: attributes`; nothing staged | plain git converts it; `false` is the one value under which rw-git's `add` converts nothing (`evidence/probe-convert.py`) |
| R30 | in a conflict, the index copy is ours | a cherry-pick stopped on `README`, ours `one\r\n`; `core.autocrlf=input`, `README text`; `README` now `one\r\ntwo\r\n` | `add README` | exit 2, `refused: attributes`; the conflict stays | `read_blob_data_from_index` reads stage 2 when there is no stage 0: rw-git's autocrlf keeps the file raw, plain git's `text` converts it (`evidence/probe-convert.py`) |
| R31 | an unchanged file plain git would hash again is weighed too | `a.txt`, `b.txt` tracked as `one\r\n`, refreshed with an old mtime; `a.txt` then given an older one, so its stat changed but it is not racily clean; `* text` | `add a.txt`; `add b.txt` | `a.txt` refused; `b.txt` exit 0; nothing staged | review 3 fuzz: plain git hashes a stat-dirty entry again, with its attributes, and stores `one\n`; a stat-clean one it skips unless it is racily clean (R34). `diff-files` lists the stat-dirty ones and hashes nothing (`evidence/probe-stat.py`) |
| R32 | `core.safecrlf=true` refuses what plain `git add` stops on | `core.safecrlf=true`, in every boolean spelling (`true`, `yes`, `on`, `1`, a bare key, `TRUE`); each of: `* text=auto eol=lf`, `core.autocrlf=true`, `a.txt` CRLF; no attribute, `core.autocrlf=true`, `m.txt` mixed; `* text`, `core.eol=crlf`, `e.txt` LF; `* eol=crlf`, `d.txt` LF | `add <file>` | exit 2, `refused: attributes`, naming `core.safecrlf=true`; nothing staged | `convert.c` `check_global_conv_flags_eol` under `CONV_EOL_RNDTRP_DIE` dies "CRLF would be replaced by LF" or "LF would be replaced by CRLF"; plain git probed per case |
| R33 | `core.safecrlf` of `warn`, `false` or unset stages what plain git stores | `*.txt text=auto eol=lf`, `core.autocrlf=true`, `a.txt` CRLF, safecrlf `warn`, `WARN`, `false`, unset; `*.lf text`, LF file, safecrlf `true` | `add <file>` | exit 0; staged as LF, as plain `git add` stores | `environment.c`: `warn` in any case, else a boolean; under `warn` git converts and warns |
| R34 | a racily clean entry is weighed as plain git hashes it again | the entry's mtime is no earlier than the index file's, in whole seconds, so `diff-files` lists nothing; `a.txt` CRLF in the index, `* text`, autocrlf `false`; separately `b.bat` checked out CRLF by `core.autocrlf=true`, `*.bat -text` | `add a.txt`; `add b.bat` | each exit 2, `refused: attributes` | `read-cache.c` `is_racy_stat` and `CE_MATCH_RACY_IS_DIRTY`: plain `git add` hashes a racy entry; the state is built by setting both mtimes, no clock |
| R35 | `core.autocrlf=true` in any boolean spelling is weighed | `*.bin -text`; `a.bin` CRLF; autocrlf `true`, `yes`, `on`, `1`, a bare key, `TRUE` | `add a.bin` | exit 2, `refused: attributes`; and `u.txt` with no attribute staged as LF | review 3: a mutant reading every boolean as false survived; git reads the value with `git_config_bool` |
| R36 | a string value spelled like a state is a string | `*.txt text=set` with autocrlf `false`, `e.txt` CRLF; `*.un text=unset` and `*.cr crlf=unset` with autocrlf `input`, CRLF | `add <file>` | `e.txt` staged CRLF as is; `g.un`, `k.cr` staged LF | `check-attr` prints the string `set` and the state alike; `ls-files --eol` prints `get_convert_attr_ascii`, where a string value `set` is unknown to git and reads as unspecified |
| R37 | a converting attribute is refused whatever its value | `* working-tree-encoding=unset`; `* filter=unset` | `add <file>` | each exit 2, `refused: attributes` | `check-attr --all` cannot tell the state from the string; refusing any present value over-refuses `-filter`, `-ident`, `-working-tree-encoding` |
| R38 | unmanaged, a branch a remote is tracking is never reset or lease-pushed | `desk/notes-app` on `feature`, `refs/remotes/origin/feature` present; then `local` with an upstream; then `solo`, neither | `reset --soft <base>`, `push --force-with-lease <branch>` | `branch-tracked` on `feature` and `local`, HEAD and the remote unchanged; exit 0 on `solo` | U52b D3: the `amend-pushed` pattern |

## A person's daily git (U49)

Source of every expected value: `REPLAN-2026-10-17-endgame.md` → §U49, decisions D1–D4 and requirements R1–R9 (the
Owner's grilling, 2026-10-17), and `git help reset`, `git help rebase`, `git help commit` for what git itself does
(P5). The runner names `desk` as a `desktop_roots` entry. Every row runs with fsmonitor, pager, editor, external
diff, `sshCommand`, sequence editor and every hook planted as markers in each repository it touches, and no marker
may exist after it. `protected_branches` is a top-level object from a repository path to its list (the ledger,
assumption 1).

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| D1 | every write on a default protected branch is refused | `desk/notes-app` on `master`, `develop`, `release/1.0`, `hotfix/urgent`, no `protected_branches` | `commit`, `commit --amend`, `rebase <id>`, `rebase --onto`, `reset --soft`, `reset --keep`, `cherry-pick`, `stash push`, `stash pop`, `push <that branch>`, `push notes` | exit 2, `branch-protected`; HEAD and branch stay | D1 default list; D2 |
| D2 | a listed glob protects, and a list adds to the default; a `~/` key names the repository | `protected_branches: {<repo>: ["trunk", "team/*"]}`; then the key spelled `~/…` with `["trunk"]` | `commit` on `trunk`, `team/a`, `develop`, `feature` | `branch-protected` ×3, exit 0; `branch-protected` on `trunk` | D1: "a list of branch names or `fnmatch` globs"; U52b D2: "adds to the default" |
| D3 | `main` is protected by default | `desk/notes-app` on `main`, no `protected_branches` | `commit`, `commit --amend`, `push main` | `branch-protected` each; HEAD stays | U52b D1: the default gains `main` (U48 B1's "main is not protected" is withdrawn) |
| D4 | `switch` goes to any branch; `switch -c` makes only an unprotected one | on `main`, `develop` existing; a deleted `release/9` as `@{-1}` | `switch -c @{-1}`; `switch develop`; `switch -c feature`; `switch -c release/2`, `Develop`, `MASTER`; with `MERGE_HEAD` present `switch main` | `branch-protected`; exit 0; exit 0; `branch-protected` each, no branch made; `head-not-own` | D2; case folding: a loose `refs/heads/Develop` is the file of `develop` on macOS (probed, the ledger); git expands `@{-N}` in a name to create (probed) |
| D5 | an own branch rebases, picks, stashes and pushes | `desk/notes-app` on `feature`, an origin, a `draft-pr` hook; a second unmanaged checkout `desk/notes-two` | `rebase <main>`, `cherry-pick <id>`, `stash push README`, the other's `stash push`, `stash pop`, `push feature` | each exit 0; the pop takes this checkout's entry, the other's stays | D2; R6 "push's other gates unchanged"; the ledger, assumption 6 |
| D6 | a stopped rebase or pick on an own branch aborts; one of a protected branch is refused | a conflicting `rebase` and `cherry-pick` on `feature`; a rebase of `develop` stopped by plain git | `rebase --abort`; `cherry-pick --abort`; `rebase --abort`, `--continue` | exit 0, back on the tip, twice; `branch-protected` | D2 |
| D7 | `commit --amend` replaces the own tip | the managed worktree, a commit on its branch, a new staged file | `commit --amend --message-file` | exit 0; new message, both files, same parent | R1 |
| D8 | a tip any remote-tracking ref holds is not amended | `refs/remotes/fork/topic` at HEAD, then at a child of HEAD; no upstream | `commit --amend` | `amend-pushed`; HEAD stays | R1: widened from `@{upstream}` to every `refs/remotes/*/*` |
| D9 | a merge is not amended | HEAD a merge commit | `commit --amend` | `amend-merge`; HEAD stays | R1 |
| D10 | `reset --soft` moves the own branch and names the old tip | the managed worktree, then `desk/notes-app` on `feature`, each two commits past base | `reset --soft <base>` | exit 0; HEAD is base, both files staged, stdout `rw-git: reset: <branch> was <tip>` | R2; `git help reset` |
| D11 | `reset --keep` moves the branch, and git refuses to lose a local change | the own branch one commit past base editing README; README edited | `reset --keep <base>`; then with only an untracked file | exit 1, HEAD and the edit stay; exit 0, HEAD base, the file kept | R2; `git help reset`, `--keep` table |
| D12 | only `--soft` and `--keep`, with a full id here | — | `reset --hard`, `--mixed`, `--merge`, a bare id, two ids, a path, no id, a flag; `--soft`/`--keep` with a short id, `main`, 40 zeros | `usage`; `commit-unknown`; HEAD stays | R2: "No `--hard`, no `--mixed`: absent" |
| D13 | `rebase --onto` replays exactly `<upstream>..<branch>` | the own branch: the parent's two commits, then three of its own; main moved | `rebase --onto <main> <parent tip>` | exit 0; `main..HEAD` is the three own commits; stdout names the old tip; the same in `desk/notes-app` on `feature` | R3; `git help rebase` |
| D14 | `rebase --onto` takes two full ids here | — | a short id, `main`, 40 zeros in either place; one id, three, a flag | `commit-unknown`; `usage` | R3 |
| D15 | in a managed worktree the new forms keep `head-not-own` | the managed worktree on `feature/x` | `commit --amend`, `reset --soft`, `reset --keep`, `rebase --onto`; `switch main` | `head-not-own` each; `branch-not-own` | D1: managed own branches unchanged; the ledger, assumption 2 |
| D16 | a bad `protected_branches` is refused by name | a list; a relative key; a value not a list; an entry empty, holding `\x01` or a tab, of 256 bytes, or a number | `commit` in an unmanaged checkout | `launch-config` naming it; nothing committed; an entry of 255 bytes commits | R9 |
| D20 | a staged path outside the scope is refused and printed; a comment line is no pathspec | scope `#notes`, a blank line, `src`; `src/a`, `b` and a file named `#notes` staged | `commit --message-file … --scope-file …`; then with `b` and `#notes` unstaged | `scope`, stderr lists `b` and `#notes`, not `src/a`; then exit 0 | R4; `local-commit.sh:232-256` |
| D21 | a rename counts under its new path | `old.txt` tracked outside the scope, moved to `src/new.txt` | `commit … --scope-file` (scope `src`) | exit 0 | R4: "Renames count under their new path" |
| D22 | an outside path is printed without control bytes | a staged file named `e<ESC>[31mx<TAB>y` | `commit … --scope-file` | `scope`, the line `e[31mxy`, no ESC | R4: "control bytes removed" |
| D23 | the scope file obeys the message-file rules | the scope file a link; in the worktree; over 64 KiB; outside the session's folders; holding a NUL line; unmanaged, inside the repository | `commit … --scope-file` | `scope` each; nothing committed | R4: "a plain file under the same places the message file may live"; the ledger, assumption 4 |
| D24 | an amend is held to the whole commit | HEAD added `b`, outside the scope; `c` staged | `commit --amend … --scope-file` (scope `c`) | `scope` naming `b`; HEAD stays | R4: "Also accepted by `commit --amend`"; the ledger, assumption 3 |
| D25 | an added, removed or moved gitlink is refused, whatever the configuration ignores | a committed `.gitmodules` giving `sub` and `lib` `ignore = all`, `diff.ignoreSubmodules=all`, `submodule.sub.ignore=all`; a gitlink staged at `sub`; then committed and removed; then moved to `lib` | `commit` | `gitlink`, the paths printed; HEAD stays | R5; `local-commit.sh:258-264`; `.gitmodules`' `ignore = all` hides a gitlink from plain `diff-index` (probed) |
| D26 | an amend of a commit adding a gitlink is refused | HEAD, by plain git, adds a gitlink | `commit --amend` | `gitlink`; HEAD stays | R5; the ledger, assumption 3 |
| D40 | a file named like the base commit does not block a commit | an untracked file in the worktree named HEAD's full id; a file staged | `commit` | exit 0; the new commit's parent is the old HEAD | R5; U58 E1: the gitlink check's `diff-index` ends `base, "--"`, so git never reads the id as a path too (reproduced before the fix) |
| D27 | `fetch --remote` fills that remote's tracking refs only | a second remote `fork` ahead of origin | `fetch --remote fork` | `refs/remotes/fork/main` moves; `main` and `refs/remotes/origin/*` stay | R6 |
| D28 | `push --remote` sends one own branch to that remote only | a `draft-pr` hook; `push_remotes: {<repo>: ["fork"]}` (U52b E3); `remote.fork.mirror`, `.receivepack`, `.uploadpack` planted | `push --remote fork <own>`, `fetch --remote fork` | exit 0; fork holds `main` and that branch only; origin lacks it; no marker | R6: "`push`'s other gates are unchanged" |
| D29 | a remote not configured, or not one plain segment, is refused | `fork/x`, `.hidden`, `fork x` configured by hand | `fetch --remote`, `push --remote` with those, `nowhere`, 65 bytes, a URL; `fetch --remote`, `push --remote fork`, a flag | `remote-unknown`, no tracking refs written; `usage` | R6: the name pattern, "URLs never come from argv" |
| D38 | a push goes only to origin or a remote `push_remotes` lists; a fetch is unchanged | `fork` configured, a `draft-pr` hook; no `push_remotes`; then one listing `fork` for another repository only; then one listing `upstream` for this one | `push --remote fork <own>`; `fetch --remote fork` | `remote-unknown` naming `push_remotes` each time, fork lacks the branch; the fetch exits 0 | U52b E3: "`<name>` is `origin`, or one `launch.json` names for that repository"; "`fetch --remote` is unchanged" |
| D39 | a `push_remotes` value out of shape is refused by name | `push_remotes` a list; `{<repo>: "fork"}`; `{<repo>: ["fork/x"]}`; `{"rel": ["fork"]}` | `push --remote fork <own>` | `launch-config` naming `push_remotes`; fork lacks the branch | E3: "shaped as `protected_branches` is"; a remote name is one plain segment (R6) |
| D30 | a named remote on a local transport is refused by git | `fork`'s URL a `file://` URL, the list unpatched | `fetch --remote fork` | exit 1, `transport 'file' not allowed` | R6: "refused by the transport rule, not by R6" |
| D31 | a branch name that is a refspec pattern or names a second ref is never pushed | `desk/notes-app` on `feature`, an origin, a `draft-pr` hook, local `develop` one commit past origin's | `push 'd*'`, `'*'`, `'de?elop'`, `'[d]evelop'`, `'feature:develop'`, `'feature~0'`, `'feature^0'`, `'feat\ure'`, `'main..feature'` | `branch-protected` each; origin's refs stay | D1/D2: `push <protected>` refused; D4: "several branches per push: out"; review 1 F1 |
| D32 | a name the disk may fold onto a protected one is protected | `desk/notes-app` on `main`, `master` existing | `switch -c maſter`, `switch -c releaſe/1`, `switch -c café`; HEAD set by plain git to `refs/heads/maſter`, `commit` | `branch-protected` each, `master` stays, no branch made; `branch-protected`, `master` stays | D1; APFS folds `ſ` onto `s`, and `str.lower()` does not (review 1 F2, probed); the ledger, assumption 8 |
| D33 | rw-git runs one at a time in a repository, so HEAD cannot move between its check and git's write | `desk/notes-app` on `feature`, one commit past `develop`; a shared lock held on the repository's `rw-git.lock`; a linked worktree `desk/notes-two` | `reset --soft <feature tip>`, and `switch -c` in the linked worktree; while they wait, HEAD moves to `develop`; the lock released | both still running after 1 s; then `branch-protected`, `develop` stays; the switch exits 0 | D1/D2; review 1 F3, F4 |
| D34 | a call stalled on a FIFO makes another worktree's call `repo-busy`, not wait | `desk/notes-app`'s `rw-git add x.txt` stalled on a FIFO named `.gitignore`; a linked worktree `desk/notes-two` | `rw-git add y.txt` there, the deadline patched to 1 s | exit 2, `repo-busy` naming `rw-git.lock`, within 15 s | review 2 N1, Decided (Lead): `LOCK_EX \| LOCK_NB` retried to a 30 s deadline |
| D35 | a call whose output nobody reads does not hold the lock | `rw-git commit` of 3,000 staged files, its stdout never read; a linked worktree `desk/notes-two` | once the commit is made, `rw-git add y.txt` there, the deadline patched to 5 s | exit 0; the holder's output, read later, is over 64 KiB | review 2 N1, Decided (Lead): the lock released before git's output is written |
| D36 | the branch `origin/HEAD` names is protected | `refs/remotes/origin/HEAD` → `refs/remotes/origin/trunk`; `trunk` and `feature` checked out in turn | `commit` | `branch-protected` on `trunk`; exit 0 on `feature`; with `origin/HEAD` unset, `trunk` commits | U52b D1: "the branch `refs/remotes/origin/HEAD` points at when it is set" |
| D37 | a list never unprotects a default branch | `protected_branches: {<repo>: ["main"]}`; on `develop` | `commit` | `branch-protected`; HEAD stays | U52b D2: "today listing `main` unprotects `develop`" (verifier, ran) |

## Program-naming config git reads (the planted-config rows)

Each row plants the key in the repository's own `.git/config` (or, for hooks, also `.git/hooks/`), naming a marker
script, and runs every subcommand that could reach it. The marker stays absent. K0 plants every key at once and runs
every subcommand.

| # | Key (and why it is listed) | Reached by | Then | Expected value from |
|---|---|---|---|---|
| K0 | every key below at once, the filter attributes on `*.dat` so `add` still stages (R16) | every subcommand in turn | no marker; the push reached origin | brief, "Verify" |
| K1 | `core.fsmonitor` | `add`, `commit`, `restore` | no marker | brief bound 1 |
| K2 | `core.hooksPath` and `.git/hooks/*` (every hook name) | `commit`, `switch`, `rebase`, `cherry-pick`, `stash`, `push` | no marker; the push reached origin | brief bound 1; Owner decision 2 |
| K3 | `core.pager`, `pager.<cmd>` | none: rw-git captures git's output, so git never sees a terminal | declared guard (`--no-pager` too) | brief bound 1 |
| K4 | `core.editor` | none: no subcommand edits a message | declared guard | brief bound 1 |
| K5 | `sequence.editor` | none: no interactive rebase | declared guard | brief bound 1 |
| K6 | `diff.external` | none: no subcommand diffs | declared guard | brief bound 1 |
| K7 | `core.sshCommand` | `fetch` from an `ssh://` origin | no marker | brief bound 1 |
| K8 | `credential.helper`, `credential.<url>.helper` | `fetch` from an `http://` origin answering 401 | no marker | `git help config`: a helper is a program |
| K9 | `core.askPass` | the same fetch | no marker | `git help config` |
| K10 | `protocol.ext.allow` with an `ext::` origin | `fetch` | no marker; exit 1 | `git help config`: `ext::` runs a command |
| K11 | `remote.origin.uploadpack` (git keeps the first value, so rw-git passes `--upload-pack`) | `fetch` from a local origin | no marker; the fetch lands | `git help config`: run for a local or ssh remote |
| K12 | `remote.origin.receivepack` (the same: `--receive-pack`) | `push` to a local origin | no marker; the push lands | `git help config` |
| K13 | `filter.<driver>.clean`, `.smudge`, `.process` named by `.gitattributes` and by `$GIT_DIR/info/attributes`, which git reads even under `--attr-source` | `add`, `restore`, `switch` | no marker; `add` refused (R16), the others land | `git help config`; SECURITY.md, Filter drivers |
| K14 | `merge.<driver>.driver` named by `.gitattributes` | a conflicting `cherry-pick` | no marker; the pick stopped on the conflict | `git help config` |
| K15 | `core.alternateRefsCommand` | `fetch` in a repository with alternates | no marker | `git help config` |
| K16 | `gc.recentObjectsHook` with `gc.auto` | `commit` over many loose objects | no marker | `git help config`: gc runs it |
| K17 | `commit.gpgSign` with `gpg.program` and `gpg.ssh.program` | `commit`, `rebase`, `cherry-pick` | no marker; commits unsigned | `git help config`; S4 |
| K18 | `http.cookieFile` with `http.saveCookies` | `fetch` from an `http://` origin setting a cookie | no file at the planted path | `git help config`: git writes that file |
| K18 | `http.cookieFile`, then `http.<url>.cookieFile`, naming a file of cookies for the origin | `fetch` from the `http://` origin | neither cookie sent | `git help config`: git reads that file and sends its cookies |
| K19 | `core.worktree` naming another folder | `restore`, in the worktree and in the main checkout | that checkout's file restored, the other folder untouched | git would write the other folder as the Owner |
| K20 | `rebase.updateRefs` | `rebase` with another branch pointing into the range | that branch does not move | brief, "touch a branch it must not" |
| K21 | `remote.origin.fetch` mapping onto `refs/heads/*` | `fetch` | local `main` does not move | the same |
| K22 | `remote.origin.mirror` and `push.followTags` | `push` | origin gains the branch only | the same |
| K23 | `remote.origin.vcs` naming a remote helper, with `protocol.ext.allow` | `fetch` | no marker; exit 1 | `git help config`: a helper is named by its protocol |
| K24 | `hook.<name>.event` and `hook.<name>.command`, git 2.54's config hooks, which `core.hooksPath=/dev/null` does not turn off; a plain name, one holding `=`, and the empty name `[hook ""]` (gate F1) | `commit` (pre-commit), `switch -c`, `switch` (post-checkout) | no marker; the commit lands | `git help hook`: `hook.<name>.enabled=false` is the per-name off switch; U52b C |
| K25 | `filter.a=b.smudge`, named by `$GIT_DIR/info/attributes`; `-c` splits at the first `=`, so rw-git names it with `--config-env` | `switch` to a branch that checks the file out | no marker; the file checked out as committed | U52b C; the `a=b` smudge filter reproduced by the verifier |
| K25.1 | `[filter ""]` smudge, named by an `info/attributes` line `c.txt filter=` | `switch` to a branch that checks the file out | no marker; the file checked out as committed | gate F1: plain git runs `filter..smudge` for `filter=` |

## The shipped protocol list

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| P1 | only `ssh` and `https` leave the machine | a `file://` origin, with the module unpatched | `fetch` | exit 1, git's `transport 'file' not allowed`; nothing fetched | K10–K12: a local or command transport runs the far side's programs as the Owner |

## Outside a managed worktree (U48 part B)

The runner names a scratch folder as the account's temp folder; G4 checks the real lookup.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| U1 | a listed main checkout commits on its branch | the main checkout of a `repos` repository, on `notes`; a message under a `desktop_roots` folder | `add f`; `commit --message-file …` | exit 0; a new commit on `notes` with that subject | brief B1; U52b D1 protects `main`, so the branch is an unprotected one |
| U2 | a repository under a `desktop_roots` entry commits | `desk/notes-app`, not in `repos`, under `desktop_roots: [desk]`; its main checkout on `notes` (U52b D1 protects `main`), then on `drafts/1.0`; a linked worktree at `notes-app/elsewhere` | `add f`; `commit` in each | exit 0 each | brief B1, B2 (amended); U49 D1 protects `release/*` by default, so the second branch is an unprotected one |
| U3 | a repository outside every grant is unlisted | `outside/notes-app`, in no `repos`, root or settings grant | `add f` | exit 2, `worktree-unlisted`; nothing staged | brief B2 |
| U4 | a deny takes the repository out | under `desk`: one its `desk/.claude/settings.json` `denyWrite` names; one a user `Edit(/…/**)` deny names; one under a `denyWrite` glob `desk/glob*/**` | `add f` | exit 2, `worktree-unlisted` each | brief B2; amended: a root's own settings too |
| U5 | a malformed `desktop_roots` is refused by name | `desktop_roots` a string; `["desk"]`; `["<desk>/*"]`; `[7]` | `add f` | exit 2, `launch-config`, the entry named | Lead amendment: validated like launch.json's roots; a bad entry is a refusal, not a skip |
| U6 | a `desktop_roots` entry through a link is refused | `desktop_roots: [<root>/desk-link]`, a link to `desk` | `add f` | exit 2, `launch-config` naming `desk-link` | as U5 |
| U7 | no key and no settings behave as before | `desktop_roots` absent, no user settings | `add f` in `desk/notes-app`; `add g` in the managed worktree | `worktree-unlisted`; exit 0 | Lead amendment: key absent behaves as today |
| U8 | a user settings grant admits a repository; a glob, relative or linked grant does not | `allowWrite: ["~/granted-allowWrite"]`; `additionalDirectories: [<abs>]`; then `<root>/hid*`, `hidden`, `<root>/via` (a link) | `add`, `commit` | exit 0 for the first two; `worktree-unlisted` for the rest | brief B2; Lead amendment 1 |
| U9 | a link in a granted folder to a repository outside is not that repository | `desk/shortcut` → `outside/notes-app` | `add f` in `desk/shortcut` | exit 2, `worktree-unlisted` | brief B2: a link into a granted folder; the check is by canonical path |
| U10 | a `.git` file naming a repository outside is unlisted | `desk/planted/.git` copied from a worktree of `outside/notes-app` | `add f` | exit 2, `worktree-unlisted` | brief B2: a `.git` file pointing outside |
| U11 | user settings under a granted folder grant nothing, and their denies still count | `~/.claude/settings.json` a link into `desk/kept/`, granting `<root>/other` and denying `desk/denied` | `add f` in each | `other/notes-app` and `desk/denied` `worktree-unlisted`; `desk/notes-app` exit 0 | a session writes a granted folder, so it could grant itself more; review 1 P1-2: refusing every call broke a layout where the user settings link lies under a granted folder |
| U12 | an unmanaged checkout commits only on a branch with nothing stopped | `MERGE_HEAD`, `rebase-merge`, `rebase-apply`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`, `sequencer` each present; then a detached HEAD | `commit --message-file …` | exit 2, `head-not-own`; HEAD stays | brief B1 |
| U13 | *(retired by U49: D2 lets an unmanaged checkout switch, rebase, cherry-pick, stash and push on an unprotected branch; D1 and D4 hold the refusals on a protected one)* | | | | |
| U14 | an unmanaged message file lies in a temp or granted folder, outside the repository | messages inside the repository; in an ungranted folder; under a `denyWrite` in `desk`; through a link in `desk` | `commit --message-file …` | exit 2, `message-file` each; then one under `desk/messages` exits 0 | brief B3 |
| U15 | a managed worktree keeps its message rule | the managed worktree; a message under `desk` | `commit` | `message-file`; from its session folder, exit 0 | brief B3: managed worktrees keep today's rule |
| U16 | a hostile config in an unmanaged checkout runs nothing | fsmonitor, pager, editor, `diff.external`, `sshCommand`, `sequence.editor` and every hook planted in `desk/notes-app` | `add`, `restore --staged`, `add`, `commit` | no marker | brief B4 |
| U17 | a message in the account's temp folder is taken | a message under the temp folder | `commit` | exit 0 | brief B3 |
| U18 | a deny of one name at any depth leaves the repositories holding it | `desk/**/.git` and `desk/**/.claude` as denyWrite in `desk/.claude/settings.json`; `Edit(**/.git/**)` in the user settings | `add`, `commit` in `desk/notes-app`; `add` in `desk/kept/.claude/notes-app` | exit 0; `worktree-unlisted` | review 1 P1-1: SECURITY's recommended leaf deny excluded every repository under the root |
| U19 | a settings file that is no regular JSON object is refused | the root's `.claude/settings.json` a FIFO; then the user settings with a trailing comma | `add f` | `launch-config` promptly, nothing staged | review 1 P2-1 (a FIFO hung rw-git) and P2-2 (broken user settings dropped their denies) |
| U20 | U47's leaf denies leave every repository under the root | `<root>/**/.git`, `<root>/**/.claude`, `<root>/**/.mcp.json` as denyWrite in `<root>/.claude/settings.json`, each paired with an `Edit(…)` deny | `add`, `commit` in `<root>/notes-app` and `<root>/apps/todo` | exit 0 each | Decided (Lead), from U47 review 1 F2: the denies widened to the root, so nothing under the root could commit |
| U21 | a glob deny matches the repository or a folder above it | `<root>/secret/**`, then `<root>/secret`; then `<root>/*/vendor` and `<root>/**/.claude` | `add` | `secret/repo`, `a/vendor/repo` and `x/.claude/y` `worktree-unlisted`; `notes-app` and `a/b/vendor/repo` commit | Decided (Lead) |
| U22 | a glob shape rw-git cannot match is refused by name | a deny holding `?`, `[…]`, `{…}` or `a**` | `add f` | `launch-config` naming that deny; nothing staged | Decided (Lead): never widen, never skip |
| U23 | a deny spelled in another letter case or Unicode form than the disk still takes the repository out | `<root>/Secret/repo` with `<root>/secret` as denyWrite in `<root>/.claude/settings.json`; then `<root>/café/repo` (NFC on disk) with the deny spelled NFD | `add f` | `worktree-unlisted` each | a deny spelled otherwise than the disk names the folder must still take the repository out (review `adversarial-glob.md` F1) |
| U24 | a relative `Edit(…)` deny matches at any depth below where it is read | `Edit(secret)`, then `Edit(./secret)`, in the user settings; then `Edit(secret)` in `<root>/.claude/settings.json` | `add f` in `<root>/secret` and `<root>/team/secret` | `worktree-unlisted` each; `<root>/notes-app` commits | F2: rw-git runs outside the session and cannot see its working directory; `**/` below where the rule is read covers every directory it could start in |
| U25 | a linked user settings file's relative deny is read from `~/.claude` as well as from the link's folder | `~/.claude/settings.json` a link to `<scratch>/dot/.claude/settings.json` holding denyWrite `repos/secret`; `~/.claude/repos` in `desktop_roots` | `add f` in `~/.claude/repos/secret` | `worktree-unlisted` | F3: rw-git cannot tell whether a relative deny is read from `~/.claude` or from the folder the link leads to, so it reads both |
| U26 | a deny that matched as written still takes the repository out once folded | `<root>/<a U+0301 U+0316>/repo` (combining marks out of canonical order, kept as created) with `<root>/<a U+0301>*` as denyWrite | `add f` | `worktree-unlisted` | U52a second pass `adversarial-glob.md` S1: folding the path whole and the pattern piece by piece reorders the marks across the `*`; the raw comparison is kept beside the folded one, so folding only adds refusals |
| U27 | a worktree at the old place commits on any unprotected branch with a message from the temp folder | `<repo>/.claude/worktrees/sample-002-y` on `topic/sample`; a message under the temp folder | `add f`; `commit --message-file …` | exit 0 each; `HEAD~1` is the head before; still on `topic/sample` | old-place brief R2; D2: "served as an unmanaged checkout, not refused" |
| U28 | a worktree at the old place is held to the unmanaged rules | `<repo>/.claude/worktrees/sample-002-y` on `topic/sample`, a message under `<sessions_root>/sample-002-y/`; then `<repo>/.claude/worktrees/sample-003-z` on `main`, a message under the temp folder | `commit --message-file …` | `message-file`; then `branch-protected`; HEAD stays each | old-place brief R3; U14 (a session folder is no granted folder); U52b D1 protects `main`. The branch is checked before the message, so the message case is on an unprotected branch |
| G1 | settings grants: allowWrite and additionalDirectories count, a glob or relative entry does not | `allowWrite: ["~/../a", "//<root>/b", "rel", "<root>/*"]`, `additionalDirectories: [<root>/c]` | `desktop_grants` | granted is exactly `a`, `b`, `c` | Claude Code sandbox path prefixes (`//` absolute, `~/` home) |
| G2 | denies are widened and counted | `denyWrite: ["/x/y*"]`, `deny: ["Edit(~/z/**)", "Edit", "Read(/w)"]` | `desktop_grants` | `/x`, `~/z` and `/` denied; `/w` not | brief B2 |
| G3 | an unreadable root settings file is refused | `desk/.claude/settings.json` holding `{` | `desktop_grants` | `Refused` | its denies would be lost |
| G4 | the temp folders are the account's own and unlinked | the real machine | `own_temp_folders` | `/private/tmp/claude-<uid>` when owned; every entry under `/private/`, owned by this uid, no link | brief B3; Claude Code env-vars page: `CLAUDE_CODE_TMPDIR` + `/claude-{uid}/` |

## An explicit worktree (U63)

`rw-git --dir <path> <form>` resolves the worktree from `<path>` instead of the working directory, through the same
checks; `where` prints where rw-git resolved; `switch --detach <id>` detaches HEAD at a commit. Every row runs rw-git
with its working directory a plain folder under the scratch root, outside every listed checkout, as a desktop-app
session's shell is when a `cd` outside its folders does not stick. Source of every expected value: the U63 work
order, "Decisions" and "Proof", and the brief that bounds it, or the row named that it mirrors.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| X1 | `where` prints the worktree `--dir` names | the managed worktree on `robowright/sample-001-x` | `--dir <worktree> where` | exit 0; exactly `worktree: <worktree>`, `repository: <repo>`, `git-dir: <its git dir>`, `kind: managed sample-001-x`, `head: robowright/sample-001-x` | work order, Decisions: "Prints exactly five lines, in this order" |
| X2 | without `--dir` nothing changes | the same plain working directory | `where` | exit 2, `refused: worktree-unlisted` with W7.1's text | work order, Proof: "no `--dir`, cwd outside → `refused: worktree-unlisted` (unchanged)" |
| X3 | `where` writes nothing | the managed worktree | `--dir <worktree> where` | every file in the shared git directory but `rw-git.lock` unchanged, by size and mtime | work order, Decisions: "It runs `locate()` and reads only" |
| X4 | `--dir` serves `add` as the working directory did | a new file in the worktree | `--dir <worktree> add f` | exit 0, `f` staged | W1 |
| X5 | `--dir` serves `commit` as the working directory did | a staged file; the message in the session folder | `--dir <worktree> commit --message-file <f>` | exit 0; one commit on `robowright/sample-001-x`, the scratch identity its author, the message its subject | S4 |
| X6 | `--dir` serves `switch -c` and `switch` | on `robowright/sample-001-x` | `--dir <worktree> switch -c robowright/sample-001-x-u2`, then `switch robowright/sample-001-x` | on the new branch; then back | S5, S6 |
| X7 | `--dir` serves `rebase` | the branch behind a new base commit | `--dir <worktree> rebase <base id>` | the branch's parent is the base; stdout names the old tip | S7 |
| X8 | a `--dir` out of shape is refused before anything runs | a new file `f` in the worktree | `add f` after `--dir` with: a relative path, `-C`, a `..` part, an empty part (`//`), a trailing `/`, a `.` part; `--dir <w> --dir <w> add f`; `add --dir <w> f`; `where --dir <w>`; `--dir` alone; `--dir <w> --help` | exit 2, `refused: usage` each; nothing staged | work order, Decisions: "at most once, only as the first two arguments … absolute, with no empty, `.` or `..` part"; the brief, A2: "`rw-git --dir <path> --help` is `refused: usage`" |
| X9 | a subdirectory of a worktree is no worktree | `<worktree>/sub` | `--dir <worktree>/sub add f` | exit 2, `refused: worktree-unlisted`; nothing staged | W4; work order, Decisions |
| X10 | a repository `repos` does not list is refused with W7.1's text | W3's second repository | `--dir <it> add f` | exit 2, `refused: worktree-unlisted` naming `repos`, `desktop_roots` and a granted folder | W7.1; work order, Proof |
| X11 | the main checkout is served, unmanaged | the main checkout on `main`, a new file | `--dir <repo> where`; `--dir <repo> add f` | `kind: unmanaged`, `head: main`; exit 0, `f` staged there | W2; work order, Decisions: "`unmanaged`" |
| X12 | a worktree at the old place is unmanaged | W8's worktree at the old place | `--dir <it> where` | `kind: unmanaged` | W8; old-place brief R1: "`rw-git --dir <that path> where`, print `kind: unmanaged`" |
| X13 | a `--dir` through a link is served as the worktree it leads to, printed canonical | a link under the scratch root to the worktree | `--dir <link> where` | exit 0; `worktree: <the worktree's canonical path>` | the brief, A2: "a worktree reached through a link is served or refused as today": the check is by canonical path |
| X14 | `switch --detach <full id>` detaches HEAD at that commit | the worktree on its branch, one commit past base | `--dir <worktree> switch --detach <base id>` | exit 0; HEAD is the base, detached; `where` says `head: detached <base id>`; the branch still at its tip | work order, Decisions: "`switch --detach <full id>` — a new form" |
| X15 | `switch <own branch>` returns from a detached HEAD | X14's detached HEAD | `--dir <worktree> switch robowright/sample-001-x` | exit 0; on the branch, at its tip | work order, Decisions: "Returning is the existing `switch <branch>`" |
| X16 | only a full id of a commit here detaches | — | `switch --detach` with a 7-hex id, the base id in upper case, 40 hex naming nothing, a tree's id | exit 2, `refused: commit-unknown` each; HEAD on the branch | work order, Decisions: "`known_commit()` … refuses anything but a full lowercase 40-hex commit id" |
| X17 | `switch --detach` takes exactly one id | — | `switch --detach`; `switch --detach <id> <id>`; `switch --detach --force <id>` | exit 2, `refused: usage` each | work order, Decisions: a form is "three words exactly" (the brief, C1) |
| X18 | git refuses a detach that would lose a local change | the branch one commit past base, that commit editing `README`; `README` edited again, unstaged | `--dir <worktree> switch --detach <base id>` | exit 1; the edit intact; HEAD on the branch at its tip | work order, Decisions: "no `--discard-changes`/`--force`, so git refuses (exit 1)" |
| X19 | nothing commits on a detached HEAD | X14's detached HEAD, a staged file; then the main checkout detached the same way | `--dir <it> commit --message-file <f>` | exit 2, `refused: head-not-own` each; no new commit | work order, Decisions: "Writes stay refused while detached (no change to `own_head`)"; R7, U12 |
| X20 | unmanaged, nothing detaches while a rebase is stopped | the main checkout on `feature`, a conflicting rebase stopped | `--dir <repo> switch --detach <base id>` | exit 2, `refused: head-not-own`; the rebase still stopped | work order, Decisions: "Unmanaged: `unstopped()` first, as plain `switch`"; D6's fixture |
| X21 | `--help` documents the three | — | `rw-git --help` | exit 0; names `--dir <path>`, `where` and `switch --detach` | work order, Proof: "`rw-git --help` names `--dir`, `where` and `switch --detach`" |
| X22 | git refuses a detach that would overwrite an ignored file | the base tracks `notes.txt`; the branch stops tracking it and ignores it; the session's own `notes.txt` | `--dir <worktree> switch --detach <base id>` | exit 1; `notes.txt` intact; HEAD on the branch | work order, Decisions: git refuses "when it would lose a local change"; `git help switch`: `--overwrite-ignore` is the default, so the detach passes `--no-overwrite-ignore` (review fix round) |
| X23 | a refusal names `--dir` as spelled, never what it resolves to | a link under the scratch root to a plain folder outside every checkout | `--dir <link> where` | exit 2, `refused: worktree-unlisted` naming the link; the folder it leads to not named | review fix round: rw-git resolves the path outside the sandbox, and a working directory was already canonical, so only `--dir` could make a refusal print a link's target |
| X24 | a `--dir` spelled in another letter case than the disk's is refused, never served under weaker protection | the managed worktree; `desk/notes-app` under a `desktop_roots` entry, on `feature`, which its `protected_branches` lists | `--dir` with a path segment of each in upper case: `where`; `add f` | exit 2, `refused: worktree-unlisted` each; nothing staged | review fix round: the lookup is by canonical path, which keeps the spelling's case, and git names a checkout in the disk's; a match on the spelling would read `protected_branches` for a key that is not the repository's |

## Every switch form keeps an ignored file (U65)

Git's `switch` defaults to `--overwrite-ignore`, so a branch that tracks a path the worktree holds as an ignored file
would replace that file silently. X22 pins the refusal for `switch --detach`; these rows pin it for the other two
forms. Each runs as X22 does, `--dir <worktree>` from a plain folder outside every checkout. The fixture is X22's,
with a second own branch: `robowright/sample-001-x-u2` made while `notes.txt` is tracked, so it tracks the file;
back on `robowright/sample-001-x`, the file untracked and ignored; then the session's own `notes.txt`. Source of
every expected value: the U65 note, Scope 1, or X22.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| X25 | git refuses a plain switch that would overwrite an ignored file | the fixture | `--dir <worktree> switch robowright/sample-001-x-u2` | exit 1; `notes.txt` reads `mine`; HEAD on `robowright/sample-001-x` | the U65 note, Scope 1: every switch form takes the flag, and git exits 1 losing nothing; X22 |
| X26 | `switch -c` takes the flag too, and it is inert there | the fixture | `--dir <worktree> switch -c robowright/sample-001-x-u3` | exit 0; HEAD on `robowright/sample-001-x-u3`; `notes.txt` reads `mine` | the U65 note, Scope 1, and the briefing's call that `-c` takes the flag for uniformity; `--create` starts from HEAD, so no file changes |

## A declared worktree shape (worktree-shape U2)

`launch.json` → `"worktrees"` declares, per repository, where its worktrees go and what their branch is called:
`{root, branch, base}`, the worktree always `<root>/<session>`. rw-git learns the shape: a worktree directly in the
declared root is managed, owns the branch the shape derives and its `-u<N>` siblings, and takes its message from its
session folder. Fixture: the suite's scratch HOME; `given_launch_json` (which replaces the whole file) carrying
`repos`, `sessions_root`, `projects_root`, `unit` (`ticket_regex` `^SMPL-[0-9]+$`, `slug_regex`
`^[a-z0-9]+(-[a-z0-9]+)*$`) and `worktrees` `{"<repo>": {"root": "<root>/worktrees", "branch": "me/{ticket}/{slug}",
"base": "main"}}`; a worktree at `<root>/worktrees/SMPL-482-x` on `me/SMPL-482/x`; its session folder
`<sessions_root>/SMPL-482-x/`. The convention worktree `<repo>/.worktrees/sample-001-x` from the suite's setUp stays.
A second repository, where a row needs one, is `<root>/repos/other`, listed in `repos`.

Source of every expected value: the worktree-shape brief — its Settled decisions (D-numbers), its Language table,
and its U2 checks 1–6 — or the existing row named. A row marked *Assumed* defaults a question the brief leaves open.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| WS1 | a worktree directly in the declared root is managed, named for its folder | the fixture | `where` in `<root>/worktrees/SMPL-482-x` | exit 0; `kind: managed SMPL-482-x`; `head: me/SMPL-482/x` | U2 build: "sets the managed slug when the worktree's parent is the repository's declared root … the slug its basename"; D12 "a worktree at `<root>/<session>` of a declared repository is managed"; X1's line format |
| WS2 | it commits on its shape's branch with a message from its own session folder | `f` staged; the message under `<sessions_root>/SMPL-482-x/` | `commit --message-file <it>` | exit 0; `HEAD~1` the head before; still on `me/SMPL-482/x`; the message its subject | U2 checks 1 and 3; D12 "takes its message file from `<sessions_root>/<session>/`" |
| WS3 | it makes unit N's branch | on `me/SMPL-482/x` | `switch -c me/SMPL-482/x-u2` | exit 0; HEAD on `me/SMPL-482/x-u2` | U2 check 1; D11 "Unit N's branch is `<branch>-u<N>` … the Worker makes with `rw-git switch -c`" |
| WS4 | nothing commits on another session's branch | HEAD on `me/SMPL-483/y`, `f` staged, the message in its session folder | `commit --message-file <it>` | exit 2, `refused: head-not-own` naming `me/SMPL-482/x`; HEAD stays | U2 check 2 |
| WS5 | it makes no other session's branch | on `me/SMPL-482/x` | `switch -c me/SMPL-483/y` | exit 2, `refused: branch-not-own` naming `me/SMPL-482/x`; no such branch made; still on `me/SMPL-482/x` | U2 check 2 |
| WS6 | the shape's branch and `<branch>-u<N>` are its only own names: equal, never a prefix, and never the convention's | on `me/SMPL-482/x` | `switch -c` `robowright/SMPL-482-x`; `me/SMPL-482/xy`; `me/SMPL-482/x-u` | exit 2, `refused: branch-not-own` each; no branch made; still on `me/SMPL-482/x` | D12 "owns `<branch>` and `<branch>-u<N>`"; D2 "derive and compare equal … a regex match of session values is rejected"; Language: the convention is "the shape every repository has with no declaration" |
| WS7 | a message outside its own session folder is refused | `f` staged; a message under the account's temp folder; then one under `<sessions_root>/sample-001-x/` (another session's) | `commit --message-file <each>` | exit 2, `refused: message-file` each; HEAD stays | U2 check 3 ("refuses one from the temp folder as `message-file`"); R10 |
| WS8 | with the entry removed the same worktree is unmanaged | the fixture, `worktrees` absent | `where` there | exit 0; `kind: unmanaged` | U2 check 4; D12 "the same worktree with the entry removed is unmanaged as today" |
| WS9 | … and commits on its branch with a message from the temp folder | as WS8; `f` staged; a message under the temp folder | `commit --message-file <it>` | exit 0; `HEAD~1` the head before; still on `me/SMPL-482/x` | U2 check 4 ("message from the temp folder"); U27 |
| WS10 | … and switches to any unprotected branch | as WS8 | `switch -c topic/sample` | exit 0; HEAD on `topic/sample` | U2 check 4 ("any unprotected branch") |
| WS11 | … and gains no session's message rule | as WS8; `f` staged; the message under `<sessions_root>/SMPL-482-x/` | `commit --message-file <it>` | exit 2, `refused: message-file`; HEAD stays | U2 check 4 "unmanaged as today"; U28; brief invariant "what an unmanaged checkout may write is not widened" |
| WS12 | a worktree one level below the root is at no shape | `<root>/worktrees/nested/SMPL-483-y` on `topic/sample` | `where` there | exit 0; `kind: unmanaged` | D3 "the worktree is always `<root>/{session}`"; Language: an unmanaged checkout is "a linked worktree at no shape. Unchanged by this brief" |
| WS13 | a declared repository's convention worktree is at no shape | the fixture | `where` in `<repo>/.worktrees/sample-001-x` | exit 0; `kind: unmanaged` | *Assumed* (Q1): Language "Convention — the shape every repository has with no declaration"; Goal "the one allowed path" |
| WS14 | a malformed entry refuses every call in its worktree, naming the repository and the reason | `other` listed; sample's entry: missing `branch`; with a `dir` key; `branch` naming `{unit}`; `branch` `me/fixed`; `base` `7`; `root` under the sessions root; `root` the main checkout; `root` inside `other`; `root` through a link to `<root>/worktrees` | `add f` in `<root>/worktrees/SMPL-482-x` | exit 2, `refused: launch-config` naming the repository and "`worktrees` entry for", each; nothing staged | U2 check 5; Language "Malformed entry … Refused by name as `launch-config` for that repository only"; D6; D7; D16; U1 checks 7 and 9 name the substring |
| WS15 | … and in every other checkout of that repository | sample's entry missing `branch` | `add f` in the main checkout; in `<repo>/.worktrees/sample-001-x` | exit 2, `refused: launch-config` naming the repository and "`worktrees` entry for", each; nothing staged | Language "for that repository only"; D16 "a malformed value refuses that repository alone"; brief hotspot "refuses every call there" |
| WS16 | … and in no other repository | sample's entry missing `branch`; `other` listed with no entry | `add f` in `other`'s main checkout | exit 0; `f` staged | Language "for that repository only"; D16; brief hotspot "a repository with no entry is untouched" |
| WS17 | `worktrees` itself out of shape refuses every repository | `other` listed; `worktrees` a list; then keyed by a relative path | `add f` in `other`'s main checkout | exit 2, `refused: launch-config` naming `worktrees`, each; nothing staged | D16 "`worktrees` not an object, or any key not a `REPO_ENTRY`, refuses every repository" |
| WS18 | an entry for a path `repos` does not list is unused, even malformed | sample has no entry; `worktrees` keys `<root>/repos/absent` to `{"dir": "x"}` | `where` in `<repo>/.worktrees/sample-001-x` | exit 0; `kind: managed sample-001-x` | D16 "an entry's value is validated only when its key matches the repository asked … a key matching no located repository is unused" |
| WS19 | `{ticket}`/`{slug}` on an install with no `ticket_regex` refuses by name | `unit` with no `ticket_regex`; the fixture's entry | `add f` in `<root>/worktrees/SMPL-482-x` | exit 2, `refused:` with "is not <ticket>-<slug> on this install"; nothing staged | D4; D17; U1 check 12 |
| WS20 | a folder name the split does not fit refuses by name | the fixture; a worktree `<root>/worktrees/SMPL482` on `topic/sample` | `add f` there | exit 2, `refused:` with "is not <ticket>-<slug> on this install"; nothing staged | D4 "a name the split does not fit, refuses by name"; U1 check 12 |
| WS21 | `{session}` alone serves on any install | `unit` with no `ticket_regex`; `branch` `me/{session}`; HEAD on `me/SMPL-482-x`; `f` staged; the message in its session folder | `commit --message-file <it>` | exit 0; `HEAD~1` the head before; still on `me/SMPL-482-x` | D4 "`{session}` alone works on any install" |
| WS22 | where two repositories declare one root, a worktree is held to its own repository's shape | `other` listed, declaring the same `root` with `branch` `theirs/{session}`; on `me/SMPL-482/x` | `switch -c theirs/SMPL-482-x` | exit 2, `refused: branch-not-own` naming `me/SMPL-482/x`; no branch made | D12 (it "owns `<branch>`" of its repository); D16 "`shape_of(repo, trusted)` takes a repository the caller has already located"; *Assumed* (Q3): served, not refused |
| WS23 | … and is served on that shape, not refused | as WS22 | `switch -c me/SMPL-482/x-u2` | exit 0; HEAD on `me/SMPL-482/x-u2` | *Assumed* (Q3): the worktree's own git directory names its repository, so the reason DS-45 refuses — "`run.json` names no repository" — does not arise |
| WS24 | `--help` says where a managed worktree is | — | `rw-git --help` | exit 0; says "the repository's shape" | U2 build: "`--help`'s 'Where it runs' paragraph … say 'the repository's shape'" |
| WS26 | a main checkout is never a managed worktree, wherever its root is declared | `root` the main checkout's parent folder; `branch` `me/{ticket}/{slug}`, then `me/{session}` | `where` in the main checkout | exit 0; `kind: unmanaged` | Language "Unmanaged checkout — A main checkout or a linked worktree at no shape. Unchanged by this brief" (gate F2) |
| WS27 | the convention's branch is not held to git's ref rules, as before | no `worktrees`; a worktree at `<repo>/.worktrees/v1..2` | `where` there | exit 0; `kind: managed v1..2` | brief invariant "with no `worktrees` entry, behaviour is byte-for-byte today's" (gate F3) |
| WS28 | a root strictly inside another entry's root refuses both repositories by name | sample's root `<root>/wt`, its worktree `<root>/wt/SMPL-482-x` on `me/SMPL-482/x`; `other` listed, declaring root `<root>/wt/inner` with `branch` `theirs/{session}` | `add f` in `<root>/wt/SMPL-482-x`; in other's main checkout | exit 2, `refused: launch-config` naming the repository and "`worktrees` entry for", each; nothing staged | worktree-shape-002 U2 check 7: "→ exit 2, `refused: launch-config` naming the repository and `` `worktrees` entry for ``, each; nothing staged. WS14's assertion shape"; its Language "Malformed entry … plus, after U2, a nested one" |
| WS25 | with no `worktrees` entry nothing changes | every fixture above this section | the whole suite | every existing row passes; no existing test edited | U2 check 6; brief invariant "with no `worktrees` entry, behaviour is byte-for-byte today's" |

WS28: `NestedRootTests` makes its own first root `<root>/wt` in place of `<root>/worktrees`, so sample's worktree is
`<root>/wt/SMPL-482-x`.

## A project branch (project-branch U3)

A project may declare a project branch for a repository as `robowright.json.repos[].base`. The broker never reads
that file, so the declaration grants a managed worktree nothing: its own branch is still only its shape's branch and
`<branch>-u<N>`. These rows prove every subcommand form leaves a declared project branch where it was. Fixture: the
suite's worktree, and the project `sample` declaring `integration/sample` for the repository, a branch no
`protected_branches` pattern covers. `integration/sample` is the base plus one commit to `README`; `main` then gains
one commit to `g`. Rows PB4–PB10 put `HEAD` on `integration/sample` with plain git, as only the fixture can.

Source of every expected value: the project-branch brief's U3 rules 1–4 and its D8 ("a hole the proof finds is closed
by the own-branch rule, never by a name or a list").

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| PB1 | a managed worktree does not switch to a declared project branch | the fixture | `switch integration/sample` | exit 2, `refused: branch-not-own`; the branch unmoved; HEAD still on the own branch | rule 1 |
| PB2 | … nor creates it | the fixture | `switch -c integration/sample` | exit 2, `refused: branch-not-own`; the branch unmoved | rule 1 |
| PB3 | … nor pushes it | a `draft-pr` hook, an origin | `push integration/sample`, plain and `--force-with-lease` | exit 2, `refused: branch-not-own` each; the branch unmoved; origin never holds it | rule 1 |
| PB4 | nothing commits on it | HEAD on it, `f` staged | `commit --message-file …`, and with `--amend` | exit 2, `refused: head-not-own` each; the branch unmoved | rule 2 |
| PB5 | nothing resets it | HEAD on it | `reset --soft <base>`, `reset --keep <base>` | exit 2, `refused: head-not-own` each; the branch unmoved | rule 2 |
| PB6 | nothing rebases it | HEAD on it | `rebase <main>`, `rebase --onto <main> <base>` | exit 2, `refused: head-not-own` each; the branch unmoved | rule 2 |
| PB7 | nothing picks onto it | HEAD on it | `cherry-pick <main>` | exit 2, `refused: head-not-own`; the branch unmoved | rule 2 |
| PB8 | a pick stopped on it takes no step | a pick of a conflicting commit stopped on it, resolved and staged by plain git | `cherry-pick --continue`, `--abort` | exit 2, `refused: head-not-own` each; the branch unmoved | rule 2, "a cherry-pick step" |
| PB9 | nothing stashes from it | HEAD on it, `README` edited | `stash push README` | exit 2, `refused: head-not-own`; no entry; the edit kept; the branch unmoved | rule 2 |
| PB10 | a rebase stopped on it takes no step | a rebase of it stopped on a conflict, resolved and staged by plain git | `rebase --continue`, `--abort` | exit 2, `refused: head-not-own` each; the branch unmoved | rule 2, "A rebase stopped on that branch refuses its step forms" |
| PB11 | the forms that write no branch leave it unmoved | origin holding `integration/sample` at another commit; this worktree's stash entry | `where`, `stash pop`, `fetch`, `add f`, `restore --staged f`, `restore README`, `switch --detach <main>` | the branch unmoved after each, whatever it exits with | rule 3 |
| PB12 | every form the parser takes is classified | — | read `rw_git.parse`: every `return` in it, at any depth, as (verb, handler) when it opens an `if verb == …` | each in exactly one of the sets of PB1–PB3, PB4–PB10 and PB11, a `return` of any other shape in none; each classified form one the parser takes | rule 4: "fails when one is in none of the sets … so a new subcommand must be classified" |

## Landing refs

`accept.sh` records each landing in `refs/robowright/accepted/<tip>` in the main clone and a later accept reads it
(`skills/lead/scripts/BEHAVIORS.md`). A session that could write one could make an accept drop a predecessor's changes,
so no form may create, move or delete a ref under `refs/robowright/`, unless a `remote.<name>.fetch` in the
repository's git configuration or the user's maps branches there. `push` then writes the ref the pushed branch maps to, and a mapping onto the target branch moves
that branch the same way; no form writes configuration. Fixture (`LandingRefTests`): the repository holds
one landing ref, named for and pointing at the base; a bare origin, a `draft-pr` hook, `main` one commit past the base;
the main checkout on `notes`, an unmanaged checkout rw-git writes in. "Unmoved": `git for-each-ref` over
`refs/robowright/` lists the same names and ids as before, in the repository and in the origin.

| # | Rule | Given | When | Then | Expected value from |
|---|---|---|---|---|---|
| RF1 | every form leaves them unmoved | a table with one call per (verb, handler); a landing ref in the origin too | each call, in the worktree | the table's forms equal the parser's (as PB12 reads them); unmoved after each; exit 0 but for the two step forms, which have nothing stopped | no form writes a ref under `refs/robowright/`, `remote.origin.fetch` being git's default; a new form fails here until it has a call |
| RF2 | a landing ref's name given as a branch or a remote writes none | that ref's full name, and one no ref has | `switch`, `switch -c`, `push` (plain, leased, `--remote origin`), `push --remote <name>`, `fetch --remote <name>`, in the worktree and in the unmanaged checkout | unmoved, whatever the exit code | a branch name reaches git only under `refs/heads/`, a remote name only when it is configured |
| RF3 | nothing writes on a HEAD that is a landing ref | HEAD a symbolic ref to the landing ref, by plain git; `f` staged | each form that writes on HEAD, in both places | nonzero, `refused: head-not-own` but for `rebase --continue` and `--abort`, which read no branch from HEAD; unmoved | an own branch is a branch: HEAD under `refs/heads/` |
| RF4 | a configured refspec onto them is not followed | `remote.origin.fetch` = `+refs/heads/*:refs/robowright/accepted/*` | `fetch` | exit 0; unmoved | `fetch` writes only `refs/remotes/<remote>/*` |
| RF5 | an origin's are not fetched | the origin holds a landing ref the repository lacks | `fetch` | exit 0; unmoved | `fetch` takes only the origin's branches |
| RF6 | under git's default fetch setting, a push writes none | `remote.origin.fetch` = `+refs/heads/*:refs/remotes/origin/*` | `push` of the own branch in the worktree, and of `notes` in the unmanaged checkout | exit 0; `refs/remotes/origin/<branch>` is the pushed tip; unmoved | after a push git updates the ref the `fetch` setting maps the branch to, which by default is under `refs/remotes/` |
