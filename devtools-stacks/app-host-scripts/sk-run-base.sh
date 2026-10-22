# shellcheck shell=bash
# sk-run-base.sh - which branch is this project's base? The ONE rule, for the shell scripts of the app host (sourced by sk-run and by sk-worktree,
# never run alone). Installed beside the other sk-run libraries as /usr/local/lib/sk-run-base.sh. Functions only.
#
#   freellm_base_branch TREE      prints the base branch of the project TREE belongs to (its main tree, or any worktree of it); nothing when
#                                 TREE is no repository
#
# The order: `.freellm/branch` in the project's main tree when it names a local branch; the branch the main tree has checked out unless it is a
# room's own (task/, openhands/, review/); master, else main; what the tree has checked out. It is `rigcore.common.basebranch.RULE_SH`, the rule the
# rig's canvas shell and its Python readers use, byte for byte with `@R@` as "$1" - tests/test_one_base_branch_2026_10_22.py holds the body below
# equal to it and runs both against the same repositories. Change the rule THERE, then paste it here; do not edit the body by hand.
# (A subshell, so the variables the rule sets stay out of the caller, and git is told the tree is safe whoever owns it.)
freellm_base_branch() (
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0='*'
  C=$(git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null); M=$(dirname "$C" 2>/dev/null); BASE=; if [ -n "$C" ] && [ -r "$M/.freellm/branch" ]; then BASE=$(head -n1 "$M/.freellm/branch" | tr -d ' \t\r'); fi; if [ -n "$BASE" ] && ! git -C "$1" rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null 2>&1; then BASE=; fi; if [ -z "$BASE" ] && [ -n "$C" ]; then BASE=$(git --git-dir="$C" symbolic-ref --quiet --short HEAD 2>/dev/null); case "$BASE" in task/*|openhands/*|review/*) BASE=;; esac; fi; if [ -z "$BASE" ]; then BASE=master; git -C "$1" rev-parse --verify --quiet refs/heads/master >/dev/null 2>&1 || BASE=main; git -C "$1" rev-parse --verify --quiet "refs/heads/$BASE" >/dev/null 2>&1 || BASE=$(git -C "$1" rev-parse --abbrev-ref HEAD 2>/dev/null); fi;
  printf '%s\n' "$BASE"
)
