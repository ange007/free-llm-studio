#!/bin/bash
# make-rig.sh — assemble the public *optional integration* repository from this private one.
#
# The owner's decision of 2026-09-14 (`docs/TASKS/rig-split-69-...`): three roads were measured and this is
# the one taken. The integration half — canvas, the Telegram bridge, the room/task/dispatch machinery — is
# published as a **generated clean export with no inherited history**. This repository's own history is
# never rewritten, and this repository stays private forever: `log.md`, `keys.md`, `docs/TASKS/`, the
# measurements and every address stay exactly where they are.
#
# This is the rig-side twin of `make-core.sh` and it obeys the same rule for the same reason: a file
# travels because it is **named**, not because nobody remembered to exclude it. `make-public.sh` was the
# other way round — rsync everything, subtract an EXCLUDE list — and that is how `install.ps1` shipped with
# this gateway's address inside it, because nobody had remembered `.ps1`.
#
#   rig/rig-manifest.py     decides what the integration half is, and checks itself against core's manifest
#   docs/rig/manifest.json  the result, which this reads
#
# It refuses to finish if `rig/publish-audit.py` still blocks the built tree. That refusal is the point: a
# build that "mostly" redacted is worse than no build, because it looks finished. The same gate refuses a
# survivor of the other kind: this installation's own project names are data in
# `docs/rig/export-private.json` (the private side of the seam, read at build time and never copied), and
# `rig/export-privacy.py` neutralises them, then fails the build if one is left in the tree.
#
#   ./rig/make-rig.sh                  build into ../free-llm-rig and report
#   ./rig/make-rig.sh --out DIR        somewhere else
#   ./rig/make-rig.sh --keep-going     build and audit, but report instead of exiting 1
#
# It never creates a git repository in the export and never pushes anything. Turning the tree into a
# published repository is a later, deliberate act by the owner.
set -u

SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(dirname "$SRC")/free-llm-rig"
KEEP_GOING=0

# Written into the export the moment it is created. Nothing without it is ever deleted by this script:
# `make-core.sh` opens with a bare `rm -rf "$OUT"`, so one wrong `--out` takes a real repository with it.
STAMP=".free-llm-export"

while [ $# -gt 0 ]; do
    case "$1" in
        --out) shift; OUT="${1:-}" ;;
        --keep-going) KEEP_GOING=1 ;;
        -h|--help) sed -n '2,27p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) echo "unknown argument: $1"; exit 2 ;;
    esac
    shift
done

MANIFEST="$SRC/docs/rig/manifest.json"
[ -f "$MANIFEST" ] || { echo "no manifest — run: python3 rig/rig-manifest.py"; exit 1; }

# The private half of the export seam: this installation's own project names, and the neutral example
# each one becomes in the export. Read here, never copied into the built tree (step 1 skips the whole
# directory), and a build that cannot read it is a build that checks for nothing - so it refuses.
INVENTORY="$SRC/docs/rig/export-private.json"
[ -f "$INVENTORY" ] || { echo "no export inventory — docs/rig/export-private.json (this installation's own project names); a build that checks for nothing publishes everything"; exit 1; }

# ---- 0. is this destination safe to destroy?
#
# Everything below is a refusal, not a warning. The cost of being wrong here is somebody else's working
# tree, and the only reason this script is allowed an `rm -rf` at all is that the answer is checked first.
refuse() { echo "  refusing: $1"; echo; echo "  nothing was deleted."; exit 2; }

[ -n "$OUT" ] || refuse "--out was given an empty value"
case "$OUT" in
    -*) refuse "--out looks like a flag, not a path: $OUT" ;;
esac
# Resolve it without requiring it to exist: the parent must, the directory itself need not.
OUT_PARENT="$(cd "$(dirname "$OUT")" 2>/dev/null && pwd)" \
    || refuse "the parent of --out does not exist: $(dirname "$OUT")"
OUT="$OUT_PARENT/$(basename "$OUT")"

case "$OUT" in
    /|/root|/home|/usr|/etc|/var|/opt|/tmp) refuse "$OUT is a system directory" ;;
esac
[ "$OUT" = "$HOME" ] && refuse "$OUT is your home directory"
[ "$OUT" = "$SRC" ] && refuse "the destination is this repository itself"
case "$OUT/" in "$SRC"/*) refuse "the destination is inside this repository: $OUT" ;; esac
case "$SRC/" in "$OUT"/*) refuse "this repository is inside the destination: $OUT" ;; esac

if [ -e "$OUT" ]; then
    [ -d "$OUT" ] || refuse "$OUT exists and is not a directory"
    # An export this script made carries the stamp. Anything else — a git repository, a checkout, a
    # directory somebody is using — does not, and is never deleted without being emptied by hand first.
    if [ ! -f "$OUT/$STAMP" ]; then
        if [ -n "$(ls -A "$OUT" 2>/dev/null)" ]; then
            refuse "$OUT is not empty and was not built by this script (no $STAMP)"
        fi
    fi
fi

echo "from: $SRC"
echo "to:   $OUT"
echo

rm -rf "$OUT"
mkdir -p "$OUT" || exit 1
printf 'Built by rig/make-rig.sh from a private repository. Not a checkout — do not edit in place.\n' \
    > "$OUT/$STAMP"

# ---- 1. copy exactly what the manifest names
python3 - "$SRC" "$OUT" "$MANIFEST" <<'PY'
import fnmatch
import json
import pathlib
import shutil
import sys

src, out, manifest_path = (pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3])
manifest = json.load(open(manifest_path, encoding="utf-8"))

# Debris that must not travel even from inside an included directory. `data/state.json` is the one that
# matters: it is the bridge's learned chats and room ids, 151 uuids of conversations that happened here.
SKIP_NAMES = ("*.bak-*", "*.pyc", "__pycache__", ".env", "state.json", "ROLLBACK-*.md",
              ".rclone*", ".debris", "inventory-*.json")
# `data` is the export's own. The rest are the same directories the rewrite and the check skip
# (rig/export-privacy.py's SKIP_DIRS): a build directory the copy brings in and both tools skip is a
# room neither one reads, so the copy must never bring it in - and the check refuses the tree anyway
# if one arrives with a file in it, whatever list drift let it through.
SKIP_DIRS = ("data", ".git", "node_modules", "__pycache__", ".venv", "dist", "build", ".pytest_cache")
# The private side of the seam, never copied whatever a manifest row later names. The export reads
# `docs/rig/manifest.json` from here, and beside it sits `docs/rig/export-private.json` - this
# installation's own project names. An include row that one day grows a `docs` entry must not carry
# them out with it, so the directory is skipped by rule rather than by anybody remembering.
SKIP_RELDIRS = ("docs/rig",)

skipped_paths = {entry["path"] for entry in manifest.get("exclude_paths") or []}


def keep(path: pathlib.Path) -> bool:
    rel = str(path.relative_to(src)).replace("\\", "/")
    if rel in skipped_paths:
        return False
    if rel in SKIP_RELDIRS or any(rel.startswith(folder + "/") for folder in SKIP_RELDIRS):
        return False
    if any(part in SKIP_DIRS for part in path.relative_to(src).parts[:-1]):
        return False
    return not any(fnmatch.fnmatch(path.name, pattern) for pattern in SKIP_NAMES)


copied, skipped, missing = 0, [], []


def take(source: pathlib.Path, destination: pathlib.Path) -> None:
    global copied
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    copied += 1


def take_named(folder: str, entries, label: str) -> None:
    for entry in entries or []:
        source = src / folder / entry["name"]
        if source.is_file():
            take(source, out / folder / entry["name"])
        elif source.is_dir():                       # a skill is a directory with a SKILL.md in it
            for item in sorted(source.rglob("*")):
                if item.is_file() and keep(item):
                    take(item, out / item.relative_to(src))
        else:
            missing.append("%s: %s" % (label, entry["name"]))


for entry in manifest["include"]:
    source = src / entry["path"]
    if source.is_dir():
        for item in sorted(source.rglob("*")):
            if item.is_dir():
                continue
            if not keep(item):
                skipped.append(str(item.relative_to(src)))
                continue
            take(item, out / item.relative_to(src))
    elif source.is_file():
        take(source, out / entry["path"])
    else:
        missing.append("include: %s" % entry["path"])

take_named("devtools-stacks/openhands-canvas/skills", manifest.get("skills"), "skill")
take_named("devtools-stacks/host-scripts", manifest.get("host_scripts"), "host-script")
take_named("devtools-stacks/systemd", manifest.get("units"), "unit")
take_named("devtools-stacks/litellm", manifest.get("litellm_tools"), "gateway-host tool")

readme = manifest.get("readme") or {}
if readme:
    source = src / readme["from"]
    if source.is_file():
        take(source, out / readme["to"])
    else:
        missing.append("readme: %s" % readme["from"])

print("   files copied: %d" % copied)
if skipped:
    names = sorted({pathlib.Path(name).name for name in skipped})
    print("   live state and debris left behind: %d (%s)" % (len(skipped), ", ".join(names[:5])))
for name in missing:
    print("   MISSING FROM THE MIRROR: %s" % name)
PY

# ---- 2. per-installation values become defaults, not this rig's answer
#
# Before the anonymiser, and separately from it, because these are not redactions. `PROJECTS_ROOT=/mnt/mega`
# anonymised is `PROJECTS_ROOT=${PROJECTS_ROOT}`, which is not a default — it is a broken file that reads as
# a working one. `rig-host-29` is the whole reason `/etc/rig.conf` exists; this is the export's half of it.
python3 - "$OUT" "$MANIFEST" <<'PY'
import io
import json
import pathlib
import re
import sys

out, manifest = pathlib.Path(sys.argv[1]), json.load(open(sys.argv[2], encoding="utf-8"))
applied, absent = 0, []
for rule in manifest.get("defaults") or []:
    path = out / rule["path"]
    if not path.is_file():
        absent.append(rule["path"])
        continue
    body = io.open(path, encoding="utf-8").read()
    fresh, count = re.subn(rule["match"], rule["replace"], body, flags=re.M)
    if count:
        io.open(path, "w", encoding="utf-8", newline="\n").write(fresh)
        applied += 1
    else:
        # A rule that matches nothing is a rule about a file that changed shape. Say so: silently not
        # applying a default is how this rig's own address would travel next time.
        print("   DEFAULT NOT APPLIED (no match): %s  %s" % (rule["path"], rule["match"]))
print("   defaults applied: %d" % applied)
for name in sorted(set(absent)):
    print("   DEFAULT SKIPPED (file not in the export): %s" % name)
PY

# ---- 3. anonymise what remains
python3 - "$OUT" <<'PY'
import pathlib
import re
import sys

root = pathlib.Path(sys.argv[1])

# Longest first, or a shorter pattern eats part of a longer one.
RULES = [
    (re.compile(r'/opt/data/cloud/mega/Domains'), '${PROJECTS_ROOT}'),
    # The bare form too. `make-core.sh` has only the `/Domains` one, and `publish-audit.py` looks for
    # both — so a path one character shorter than the rule survived the build that called itself ready.
    (re.compile(r'/opt/data/cloud/mega'), '${PROJECTS_ROOT}'),
    (re.compile(r'/mnt/mega'), '${PROJECTS_ROOT}'),
    (re.compile(r'/srv/git'), '${GIT_MIRROR}'),
    (re.compile(r'\b192\.168\.\d+\.\d+\b'), '<host>'),
    (re.compile(r'\b10\.\d+\.\d+\.\d+\b'), '<host>'),
    # Container and guest numbers only mean anything on this hypervisor.
    (re.compile(r'\b(LXC|CT|VM) \*{0,2}(\d{3})\*{0,2}'), r'\1 <id>'),
    (re.compile(r'\bpct (exec|push|pull|start|stop|status) (\d{3})\b'), r'pct \1 <id>'),
]

# `.cjs` and `.mjs` sit beside `.js` by rule: the 2026-12-01 build measured two JavaScript module
# extensions the list had once missed, and a name in a comment of either would have travelled.
TEXT = {'.md', '.sh', '.py', '.yaml', '.yml', '.json', '.conf', '.example', '.tmpl', '.txt', '.html',
        '.css', '.js', '.cjs', '.mjs', '.ps1', '.psm1', '.cmd', '.bat',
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
print("   files anonymised: %d" % touched)
PY

# ---- 3b. this installation's own project names become a neutral example
#
# The owner's decision of 2026-11-30: a project of the owner's is not named in a published example
# either - not in a comment, not in a docstring, not in a markdown code block. The 2026-11-20 ratchet
# had been *counting* those words without blocking, and a count nobody reads is not a gate. So the
# words are neutralised: a deterministic, longest-first, exact-string mapping read from the private
# inventory, applied to the same text files the rules above read, and what this cannot rewrite is
# refused by step 4 rather than published.
python3 "$SRC/rig/export-privacy.py" scrub "$OUT" --inventory "$INVENTORY"

# ---- 4. refuse to call it finished if something survived
echo
echo "-- pre-publication check --"
leak=0

# Two files carry the *patterns* that find keys rather than keys: the CI check and `llm-verify`. A scanner
# that finds itself trains the reader to ignore it.
found=$(LC_ALL=C.UTF-8 grep -rlP -f "$SRC/rig/key-shapes.pcre" "$OUT" 2>/dev/null \
        | grep -v '\.github/workflows/checks.yml' | grep -v '/llm-verify$' | head -5)
[ -n "$found" ] && { echo "$found" | sed 's/^/   KEY SHAPE: /'; leak=1; }

found=$(find "$OUT" -name "keys.md" -o -name ".env" -o -name "state.json" 2>/dev/null | head -5)
[ -n "$found" ] && { echo "$found" | sed 's/^/   SECRET FILE: /'; leak=1; }

# Empty is never correct: every path in the manifest is a tool, a unit or a document. A sync truncated
# `model-bootstrap` to zero bytes, the build shipped it and still said "ready", and the failure only
# appeared on a clean host in the one install step that runs it.
# Empty is never correct, with one named exception: a toolchain *fixture*'s own package marker is a
# zero-byte `__init__.py` on purpose - the package under test does not have to import itself - and the six
# such files the 2026-11-30 build shipped (`toolchains/*/fixture[-red]/tests/__init__.py`) refused over what
# was a false alarm. Anything else that is zero bytes is a truncated source, and still refused.
FIXTURE_PACKAGE_MARKER='toolchains/python[0-9]+/fixture(-red)?/tests/__init__\.py$'
found=$(find "$OUT" -type f -size 0 -not -name '.gitignore' 2>/dev/null \
        | grep -vE "$FIXTURE_PACKAGE_MARKER" | head -5)
[ -n "$found" ] && { echo "$found" | sed 's/^/   EMPTY FILE (truncated source): /'; leak=1; }

# A private name that survived the anonymiser blocks the build, and the aggregate is the whole message:
# the 2026-11-20 ratchet counted this installation's own project names without refusing, the owner made
# that count a refusal on 2026-11-30, and a private word written into a log line is the same leak on a
# different wall. The generic monorepo directory names this tree happens to use are deliberately not on
# this list - they are conventions, not this rig's own projects; the inventory's note says which values
# the scanner treats as general.
python3 "$SRC/rig/export-privacy.py" check "$OUT" --inventory "$INVENTORY" || leak=1

echo
echo "-- rig/publish-audit.py, against the built tree --"
# `--side core`, not `--side rig`: the side names the *audience*, not the half. This tree is for
# publication, so a private reference in it is a leak exactly as it would be in core's.
python3 "$SRC/rig/publish-audit.py" "$OUT" --side core --limit 4
audit=$?

echo
echo "-- what was built --"
printf '   files:       %s\n' "$(find "$OUT" -type f | wc -l)"
printf '   size:        %s\n' "$(du -sh "$OUT" | cut -f1)"
printf '   stacks:      %s\n' "$(find "$OUT/devtools-stacks" -maxdepth 1 -type d 2>/dev/null | tail -n +2 | wc -l)"
printf '   host tools:  %s\n' "$(find "$OUT/devtools-stacks/host-scripts" -type f 2>/dev/null | wc -l)"
printf '   units:       %s\n' "$(find "$OUT/devtools-stacks/systemd" -type f 2>/dev/null | wc -l)"
printf '   skills:      %s\n' "$(find "$OUT/devtools-stacks/openhands-canvas/skills" -name 'SKILL.md' 2>/dev/null | wc -l)"
printf '   documents:   %s\n' "$(find "$OUT" -maxdepth 1 -name '*.md' | wc -l)"

echo
if [ "$leak" -ne 0 ] || [ "$audit" -ne 0 ]; then
    echo "   NOT ready: the findings above have to be dealt with first."
    [ "$KEEP_GOING" -eq 1 ] && { echo "   (--keep-going: exiting 0 anyway, the tree is on disk to inspect)"; exit 0; }
    exit 1
fi
echo "   ready: the audit finds nothing, and nothing private survived the build."
