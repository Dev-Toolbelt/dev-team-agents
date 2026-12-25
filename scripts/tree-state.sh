#!/usr/bin/env bash
# Prints one line: the git tree hash of the working tree content (tracked changes plus untracked
# non-ignored files), or `unavailable` when it cannot be computed. Always exits 0.
# Compare two results with:
#   git diff-tree -r --no-renames --ignore-submodules=none --name-only <old> <new>
# Any non-zero exit means unavailable. Two different hashes with an empty list mean everything is stale.
#
# The hash is built in a throwaway index and object directory inside the git dir: the real index, HEAD and
# the working tree are not written, and no blob reaches the real object store. Only the new tree objects
# (file names, modes and hashes) are copied there, unreferenced, so an old hash lasts only until `git gc`
# prunes it (gc.pruneExpire, two weeks by default).
#
# What runs from repository config: the clean / process filters of changed or untracked files (Git LFS,
# custom filters), as `git add` would run them. They stay on because without them the hash would differ from
# what a commit records. Git LFS storage is redirected to the temp dir, so changed and untracked LFS files are
# copied there temporarily, and git-lfs may add `lfs.repositoryformatversion` to .git/config (as `git add`
# would). Another filter that stores content (git-annex, say) still stores it.
# core.fsmonitor and hooks (post-index-change) are turned off, and a partial clone does not fetch.
#
# Not covered: uncommitted content inside a submodule or nested repository (only its HEAD counts), and
# local edits to a skip-worktree path.
set -euo pipefail

export GIT_OPTIONAL_LOCKS=0 GIT_NO_LAZY_FETCH=1 GIT_TERMINAL_PROMPT=0

TMP_DIR=""
trap '[ -z "$TMP_DIR" ] || rm -rf "$TMP_DIR"' EXIT
exec 3>&1
PRINTED=""
trap '[ -n "$PRINTED" ] || echo unavailable >&3; exit 0' HUP INT TERM

GIT=(git -c core.fsmonitor=false -c core.hooksPath=/dev/null -c core.splitIndex=false
    -c core.untrackedCache=false -c core.safecrlf=false -c advice.addEmbeddedRepo=false)

# Every failure returns explicitly: `set -e` is off inside a function called from an `||` list.
compute() {
    local top git_dir index objects name hooks tree
    top="$("${GIT[@]}" rev-parse --show-toplevel)" && [ -n "$top" ] || return 1
    git_dir="$("${GIT[@]}" rev-parse --absolute-git-dir)" || return 1
    index="$("${GIT[@]}" rev-parse --git-path index)" || return 1
    case "$index" in
        /* | ?:*) ;;
        *) index="$PWD/$index" ;;
    esac
    # The common object store, also from a linked worktree.
    objects="$("${GIT[@]}" rev-parse --git-path objects)" || return 1
    case "$objects" in
        /* | ?:*) ;;
        *) objects="$PWD/$objects" ;;
    esac
    # Native git.exe reads this path from a file, where MSYS does not convert `/c/...`.
    if command -v cygpath >/dev/null; then
        objects="$(LC_ALL=C.UTF-8 cygpath -m "$objects")" || return 1
    fi
    # A caller such as a git hook may export a relative GIT_DIR, which the `cd` below would break.
    if [ -n "${GIT_DIR:-}" ]; then
        export GIT_DIR="$git_dir" GIT_WORK_TREE="$top"
    fi
    cd "$top" || return 1

    # Hooks declared in config (git 2.54+) ignore core.hooksPath.
    hooks="$("${GIT[@]}" config --name-only --get-regexp '^hook\..*\.event$')" || [ $? -eq 1 ] || return 1 # 1: none declared
    # Split by IFS, not `<<<`: a here-string needs a writable TMPDIR, and its failure would leave hooks on.
    set -f
    IFS=$'\n'
    for name in $hooks; do
        name="${name%.event}"
        case "$name" in
            *=*) # `-c` cannot express it
                IFS=$' \t\n'
                set +f
                return 1
                ;;
        esac
        GIT+=(-c "$name.enabled=false")
    done
    IFS=$' \t\n'
    set +f

    TMP_DIR="$(mktemp -d "$git_dir/tree-state.XXXXXX")" || return 1
    # -p keeps the index mtime, which git needs to notice a file rewritten in the same instant.
    if [ -f "$index" ]; then
        cp -p "$index" "$TMP_DIR/index" || return 1
    fi
    export GIT_INDEX_FILE="$TMP_DIR/index"
    # The LFS clean filter stores a copy of each file it reads; that copy goes with the temp dir.
    GIT+=(-c "lfs.storage=$TMP_DIR/lfs")
    # New objects land in the temp dir. An alternates file, not the env var, avoids its per-OS separator.
    mkdir -p "$TMP_DIR/objects/info" || return 1
    printf '%s\n' "$objects" >"$TMP_DIR/objects/info/alternates" || return 1
    export GIT_OBJECT_DIRECTORY="$TMP_DIR/objects"

    # assume-unchanged would hide an edit; clear it in the copy (lowercase tag in `ls-files -v`).
    "${GIT[@]}" ls-files -v | LC_ALL=C sed -n 's/^[a-z] //p' |
        "${GIT[@]}" update-index --no-assume-unchanged --stdin || return 1
    "${GIT[@]}" add -A || return 1
    tree="$("${GIT[@]}" write-tree)" || return 1
    keep_trees "$objects" || return 1
    printf '%s\n' "$tree"
}

# Writes the tree objects of the temp store into the real one, through git so that core.sharedRepository
# applies; blobs are dropped with the temp dir.
keep_trees() {
    local objects="$1" file rel oid type rest
    for file in "$TMP_DIR"/objects/??/*; do
        [ -f "$file" ] || continue
        rel="${file#"$TMP_DIR"/objects/}"
        printf '%s%s\n' "${rel%/*}" "${rel#*/}"
    done | "${GIT[@]}" cat-file --batch-check | while read -r oid type rest; do
        [ "$type" = tree ] || continue
        "${GIT[@]}" cat-file tree "$oid" |
            GIT_OBJECT_DIRECTORY="$objects" "${GIT[@]}" hash-object -w -t tree --stdin >/dev/null || exit 1
    done
}

compute 2>/dev/null || echo unavailable
PRINTED=1
exit 0
