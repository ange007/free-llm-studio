set -u
cd /opt/data/cloud/mega/Domains/free-llm

mkdir -p attic/bak attic/one-off

# 1. Backups written by earlier edits. Nothing reads them; MEGA keeps versions anyway.
moved_bak=0
for f in *.bak-* rig/*.bak-*; do
    [ -e "$f" ] || continue
    mv -f "$f" attic/bak/ && moved_bak=$((moved_bak + 1))
done

# 2. One-off patch scripts: each was written for a single edit that is already applied, and each
#    documents in its own docstring what it changed and why. Kept, not deleted — they are the record of
#    how the live config got the way it is — but out of the working directory.
moved_one=0
for f in \
    rig/fix-deny-scope.py rig/fix-git-endpoints.py rig/fix-head-floor.py \
    rig/fix-purse-three-windows.py rig/fix-smart-first-flat.py rig/fix-unknown-capacity.py \
    rig/litellm-unused-features.py rig/opencode-session-header.py rig/pin-reasoning-glm.py \
    rig/pin-reasoning-volume.py rig/reasoning-tier-floor.py rig/ua-cloudflare-1010.py \
    rig/poll-becomes-safety-net.py rig/probe-toolcall-shape.py rig/check-spendlog-columns.sh \
    rig/setup-litellm-section.md rig/tg-status.html rig/tg-models.html \
    rig/canvas-dispatch-19d.py rig/canvas-dispatch-cmd32.py rig/canvas-dispatch-parallel.py \
    rig/_tmp-*.sh rig/_tmp-*.py; do
    [ -e "$f" ] || continue
    mv -f "$f" attic/one-off/ && moved_one=$((moved_one + 1))
done

printf 'у attic/bak: %s | у attic/one-off: %s\n' "$moved_bak" "$moved_one"
printf 'лишилось у корені: %s .md, у rig/: %s файлів\n' "$(ls -1 *.md 2>/dev/null | wc -l)" "$(ls -1 rig/ 2>/dev/null | wc -l)"
ls -1 rig/
