#!/usr/bin/env bash
# Assemble rig/state-backup-<host>.py from its parts. Run from the repo root after changing a part, the common block, or
# any file the installers embed (the tool, a unit, a manifest):   rig/state-backup/build.sh
#
# Each installer is ONE self-contained file (it is piped to a host over ssh, and the host has no checkout), so the files it installs
# are embedded as raw strings with their md5s, and the shared installer block is pasted in. tests/test_state_backup_installers.py
# fails when an embedded copy differs from the repo file or the shared block differs between installers.
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

build() {
    local host="$1" part="rig/state-backup/$1.part.py" out="rig/state-backup-$1.py"
    local files
    files=$(grep -o '^    ("devtools-stacks/[^"]*"' "$part" | tr -d ' ("')
    {
        cat "$part"
        if [ "$host" != hypervisor ]; then cat rig/state-backup/guest-steps.py; fi
        echo
        echo "# ---- the files this installer writes, embedded (raw strings, each starting after the newline that follows the opening quotes)"
        echo "CONTENT = {"
        for f in $files; do
            printf '    "%s": r'"'''"'\n' "$f"
            cat "$f"
            printf "''',\n"
        done
        echo "}"
        echo "CONTENT = {k: v[1:] for k, v in CONTENT.items()}"
        echo "CONTENT.update(GENERATED)"
        echo "TO_MD5 = {"
        for f in $files; do
            printf '    "%s": "%s",\n' "$f" "$(md5sum "$f" | cut -c1-32)"
        done
        echo "}"
        echo
        cat rig/state-backup/common.py
    } > "$out"
    chmod +x "$out"
    echo "built $out ($(wc -c < "$out") bytes)"
}

for host in hypervisor gateway devtools apphost; do build "$host"; done
