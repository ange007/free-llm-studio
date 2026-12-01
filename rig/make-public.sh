#!/bin/bash
# make-public.sh — assemble, from this directory, the part that can go public on GitHub.
#
# Why not publish the directory as it is: it is simultaneously (a) documentation and (b) a live recovery
# mirror carrying our addresses, paths and project names. The two roles want opposite things — a mirror
# needs real values, a publication needs their absence. So the public repository is **assembled** from
# the private one rather than being it.
#
# Measured on 2026-09-05 before the first build: 76 files with our IPs, 80 with the /mnt/mega path,
# 130 with our project names, plus keys.md and the bridge state holding chat ids.
#
#   ./rig/make-public.sh              build from HEAD into ../free-llm-public and print the report
#   ./rig/make-public.sh --out DIR    a different destination
#   ./rig/make-public.sh --ref REF    build from this commit (default HEAD); only committed files can travel
#   ./rig/make-public.sh --author "Name <noreply address>"   author of the first commit of the public repository
#
# The tree is `git archive <ref>`, never a copy of the working directory: a git-ignored local directory (a copied
# worktree, browser page snapshots with e-mail addresses) is not in a commit, so it cannot reach the output.
set -u

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(dirname "$SRC")/free-llm-public"
REF=HEAD
# The public history carries one public author, never the local git identity.
AUTHOR="free-llm <free-llm@users.noreply.github.com>"

while [ $# -gt 0 ]; do
    case "$1" in
        --out) shift; OUT="${1:-}" ;;
        --ref) shift; REF="${1:-}" ;;
        --author) shift; AUTHOR="${1:-}" ;;
        -h|--help) sed -n '2,18p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) echo "unknown argument: $1"; exit 2 ;;
    esac
    shift
done

case "$AUTHOR" in
    *"<"*">"*) AUTHOR_NAME="${AUTHOR%%<*}"; AUTHOR_NAME="${AUTHOR_NAME% }"; AUTHOR_MAIL="${AUTHOR#*<}"; AUTHOR_MAIL="${AUTHOR_MAIL%>*}" ;;
    *) echo "--author needs the form \"Name <address>\""; exit 2 ;;
esac
COMMIT="$(git -C "$SRC" rev-parse --verify --quiet "$REF^{commit}")" || { echo "not a commit: $REF"; exit 2; }

echo "from: $SRC @ $REF ($(printf '%s' "$COMMIT" | cut -c1-8))"
echo "to:   $OUT"
echo

rm -rf "$OUT"
mkdir -p "$OUT"

# 1. What never travels. Keys and state, obviously; attic is the history of our own edits, of no use to
#    anybody else; app-stacks is the compose of two applications that do not belong to this set;
#    measurements and plans are our own numbers and intentions; docs/TASKS is the task record (room ids, host
#    names, measured stories); docs/research is our own measurements.
#    Names without a slash match at any depth, names with one only from the root (tar --anchored / --no-anchored).
EXCLUDE=(
    --anchored
    "--exclude=rig/notes"
    "--exclude=docs/TASKS"
    "--exclude=core/docs/TASKS"
    "--exclude=docs/research"
    "--exclude=devtools-stacks/app-stacks"
    "--exclude=devtools-stacks/studio-bridge/data"
    --no-anchored
    "--exclude=keys.md"
    "--exclude=plans"
    "--exclude=measurements"
    "--exclude=attic"
    "--exclude=*.bak-*"
    "--exclude=.git"
    # MEGA/rclone sync debris: old versions of files stacked next to the tree.
    "--exclude=.debris"
    "--exclude=.rclone*"
    "--exclude=model-audit.md"
    # The rig journal: 7,000 lines of dated entries about our machines and our tasks.
    # Its conclusions live in the documentation; the journal itself is of no use to others and is partly private.
    "--exclude=log.md"
    "--exclude=model-bench-*.txt"
)

# Only what is committed at $REF: git archive reads the object database, so ignored and untracked files are not there.
git -C "$SRC" archive --format=tar "$COMMIT" | tar -x -C "$OUT" "${EXCLUDE[@]}" || { echo "git archive of $REF failed"; exit 1; }

# 2. Replace this rig's specifics with placeholders. Values come from /etc/rig.conf where the script
#    can do that; the rest is what a reader has to fill in for themselves.
python3 - "$OUT" <<'PY'
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])

# The order matters: longer patterns first, otherwise a shorter one eats part of a longer one.
RULES = [
    (re.compile(r'/opt/data/cloud/mega/Domains'), '${PROJECTS_ROOT}'),
    (re.compile(r'/mnt/mega'), '${PROJECTS_ROOT}'),
    (re.compile(r'\b192\.168\.\d+\.\d+\b'), '<host>'),
    (re.compile(r'\b10\.\d+\.\d+\.\d+\b'), '<host>'),
]

# systemd units are text too, and they are exactly where our mounts and addresses live: without .service
# here, openhands-serve.service would have travelled with /mnt/mega and an IP inside it.
TEXT = {'.md', '.sh', '.py', '.yaml', '.yml', '.json', '.conf', '.example', '.tmpl', '.txt',
        '.service', '.timer', '.path', '.socket', '.ini', '.cfg', '.toml', '.env', ''}

touched = 0
for path in root.rglob('*'):
    if not path.is_file() or path.suffix not in TEXT:
        continue
    try:
        body = path.read_text(encoding='utf-8')
    except (UnicodeDecodeError, OSError):
        continue
    fresh = body
    for pattern, replacement in RULES:
        fresh = pattern.sub(replacement, fresh)
    if fresh != body:
        path.write_text(fresh, encoding='utf-8')
        touched += 1

print('files anonymised:', touched)
PY

# 2b. The public repository opens with the public page, not our internal one.
if [ -f "$OUT/README-public.draft.md" ]; then
    mv -f "$OUT/README.md" "$OUT/README-internal.md" 2>/dev/null || true
    mv -f "$OUT/README-public.draft.md" "$OUT/README.md"
    echo "README: the public page is now first, the internal one stayed as README-internal.md"
fi

# 3. Що лишилось підозрілого — не мовчати, а показати.
echo
echo "-- pre-publication check --"

leak=0
# The scanners themselves contain key patterns — otherwise they would forever find themselves.
# The shapes are the one table of key shapes (rigcore/common/secretmask.py; rig/key-shapes.pcre is held equal to it by a test).
# grep exits 0 on a hit, 1 on no hit, 2 when it could not run at all. A scan that could not run is a
# refusal, not a pass: the gate must not open on an unreadable check. The self-exclusions name exact
# relative paths, not substrings, so a file that only looks like a scanner is still scanned.
scan_rc=0
scan_hits=$(LC_ALL=C.UTF-8 grep -rlP -f "$SRC/rig/key-shapes.pcre" "$OUT" 2>/dev/null) || scan_rc=$?
filtered_hits=""
while IFS= read -r f; do
    [ -z "$f" ] && continue
    rel=${f#"$OUT"/}
    case "$rel" in
        "rig/make-public.sh"|"rig/publish-audit.sh"|".github/workflows/checks.yml") continue ;;
    esac
    filtered_hits+="$f"$'\n'
done <<<"$scan_hits"
if [ "$scan_rc" -ne 0 ] && [ "$scan_rc" -ne 1 ]; then
    echo "   NOT ready: the pre-publication scan could not run (grep exited $scan_rc). Not a pass."
    exit 1
fi
if [ -n "$filtered_hits" ]; then
    printf '%s\n' "$filtered_hits" | sed 's/^/   KEY? /' | sed -n '1,5p'
    leak=1
fi

printf '   IPs left:           %s files\n' "$(grep -rlE '\b(192\.168|10\.[0-9])\.[0-9]+\.[0-9]+\b' "$OUT" 2>/dev/null | wc -l)"
printf '   /mnt/mega left:     %s files\n' "$(grep -rl '/mnt/mega' "$OUT" 2>/dev/null | wc -l)"
printf '   our project names:  %s files\n' "$(grep -rlE '\b(kontrl|vicus)\b' "$OUT" 2>/dev/null | wc -l)"
printf '   size: %s\n' "$(du -sh "$OUT" 2>/dev/null | cut -f1)"

# The refusal comes before git init and before the first commit: a tree with a key-shaped file must not
# become a published repository, and it must not become public history either.
if [ "$leak" -ne 0 ]; then
    echo "   NOT ready: the pre-publication check failed - key-shaped content survived into the tree."
    exit 1
fi

if command -v git >/dev/null 2>&1 && [ ! -d "$OUT/.git" ]; then
    git -C "$OUT" init -q -b main
    git -C "$OUT" config core.autocrlf false
    git -C "$OUT" add -A
    GIT_AUTHOR_NAME="$AUTHOR_NAME" GIT_AUTHOR_EMAIL="$AUTHOR_MAIL" GIT_COMMITTER_NAME="$AUTHOR_NAME" GIT_COMMITTER_EMAIL="$AUTHOR_MAIL"         git -C "$OUT" -c core.autocrlf=false -c user.name="$AUTHOR_NAME" -c user.email="$AUTHOR_MAIL" commit -qm "free-llm: initial public snapshot"
    echo "   git: repository created, first commit made ($(git -C "$OUT" rev-parse --short HEAD))"
fi

echo
echo "Our project names stay on purpose: they appear in the examples and in measured stories"
echo "("on kontrl this cost 12 minutes of downtime"). An example with a real name is more honest than"
echo "foo/bar, and the name is no secret. Removing them is a separate pass, not an automatic one."
