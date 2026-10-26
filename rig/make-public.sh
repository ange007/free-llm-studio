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
#   ./rig/make-public.sh              build into ../free-llm-public and print the report
#   ./rig/make-public.sh --out DIR    a different destination
set -u

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(dirname "$SRC")/free-llm-public"

while [ $# -gt 0 ]; do
    case "$1" in
        --out) shift; OUT="${1:-}" ;;
        -h|--help) sed -n '2,14p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) echo "unknown argument: $1"; exit 2 ;;
    esac
    shift
done

echo "from: $SRC"
echo "to:   $OUT"
echo

rm -rf "$OUT"
mkdir -p "$OUT"

# 1. What never travels. Keys and state, obviously; attic is the history of our own edits, of no use to
#    anybody else; app-stacks is the compose of two applications that do not belong to this set;
#    measurements and plans are our own numbers and intentions.
EXCLUDE=(
    "--exclude=keys.md"
    "--exclude=attic"
    "--exclude=plans"
    "--exclude=measurements"
    "--exclude=rig/notes"
    "--exclude=devtools-stacks/app-stacks"
    "--exclude=devtools-stacks/studio-bridge/data"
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

rsync -a "${EXCLUDE[@]}" "$SRC"/ "$OUT"/ 2>/dev/null || {
    echo "no rsync — copying with cp -r and cleaning by hand"
    cp -r "$SRC"/. "$OUT"/
    rm -rf "$OUT/keys.md" "$OUT/attic" "$OUT/plans" "$OUT/measurements" \
           "$OUT/devtools-stacks/app-stacks" "$OUT/devtools-stacks/studio-bridge/data" "$OUT/.git"
    find "$OUT" -name "*.bak-*" -delete
}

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
if LC_ALL=C.UTF-8 grep -rlP -f "$SRC/rig/key-shapes.pcre" "$OUT" 2>/dev/null | grep -v 'rig/make-public.sh' | grep -v 'rig/publish-audit.sh' | grep -v '.github/workflows/checks.yml' | head -5 | sed 's/^/   KEY? /'; then
    leak=1
fi

printf '   IPs left:           %s files\n' "$(grep -rlE '\b(192\.168|10\.[0-9])\.[0-9]+\.[0-9]+\b' "$OUT" 2>/dev/null | wc -l)"
printf '   /mnt/mega left:     %s files\n' "$(grep -rl '/mnt/mega' "$OUT" 2>/dev/null | wc -l)"
printf '   our project names:  %s files\n' "$(grep -rlE '\b(kontrl|vicus)\b' "$OUT" 2>/dev/null | wc -l)"
printf '   size: %s\n' "$(du -sh "$OUT" 2>/dev/null | cut -f1)"

if command -v git >/dev/null 2>&1 && [ ! -d "$OUT/.git" ]; then
    git -C "$OUT" init -q -b main
    git -C "$OUT" add -A
    git -C "$OUT" -c user.name=rig -c user.email=rig@localhost commit -qm "free-llm: initial public snapshot"
    echo "   git: repository created, first commit made ($(git -C "$OUT" rev-parse --short HEAD))"
fi

echo
echo "Our project names stay on purpose: they appear in the examples and in measured stories"
echo "("on kontrl this cost 12 minutes of downtime"). An example with a real name is more honest than"
echo "foo/bar, and the name is no secret. Removing them is a separate pass, not an automatic one."
