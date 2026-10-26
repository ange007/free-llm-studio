#!/bin/bash
# Install and switch the lean room prompt prefix on CT 109, and read which rooms are on it.
#
#   SRC=<tree from `git archive feat/prompt-prefix-cut`> rig/room-prompt-ab.sh install [--apply]
#                                                            # files only: nothing changes for a room until the canvas restarts
#   rig/room-prompt-ab.sh on  <profile[,profile...]|*> [--apply]    # setting rooms.lean_prompt_profiles: those profiles' NEW rooms
#   rig/room-prompt-ab.sh off [--apply]                             # empty: every new room is back on the SDK system prompt
#   rig/room-prompt-ab.sh sections on|off [--apply]                 # setting rooms.repo_context_on_demand (rig-wide)
#   rig/room-prompt-ab.sh status
#
# Two changes, two switches, both read at each room start (a running room keeps the prompt it started with):
#   - the trimmed SYSTEM prompt (prompts/room-system-prompt.j2): per profile, by the setting. The A/B arm is the profile.
#   - the ON-DEMAND sections of the workspace skill (a pointer line + prompts/workspace-rules-more.md): rig-wide, by the setting.
# The files are inert until the canvas restarts and loads the patch (room_prompt_switch.py, on_demand_sections.py, canvas_ui_tool.py);
# the setting does nothing without the template file; the template does nothing for a profile the setting does not name.
# DEFAULTS: after rigcore (the two settings) is installed and the canvas restarted, worker-lib is on the trimmed system prompt (the A/B arm, since 2026-10-27; widen to `*` once prompt-prefix-ab shows the lean arm is no worse) and every
# profile gets the on-demand skill section, with no further command; `on <profiles>` changes the list, `off` and `sections off` undo it.
# Read the result with rig/prompt-prefix-ab.py after about a day of rooms. Dry run unless the last word is --apply.
set -u
SUF=.bak-prompt-prefix
PROMPTS=/root/.openhands-canvas/prompts
TOOLS=/root/canvas-workspace/rig-tools
TMPL=/usr/local/share/oh-skills/01-workspace.md.tmpl
KEY_LEAN=rooms.lean_prompt_profiles
KEY_SECT=rooms.repo_context_on_demand
cmd=${1:-status}; arg=${2:-}
apply=0; [ "${!#}" = "--apply" ] && apply=1
[ "$arg" = "--apply" ] && arg=""

setting() {    # setting <key> <value-as-json>; the registry validates it and records who changed it
  python3 - "$1" "$2" "$apply" <<'PY'
import json, sys
sys.path.insert(0, "/usr/local/lib/free-llm")
import rigcore.common.settings as S
key, value, apply = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3] == "1"
if key not in S.BY_KEY:
    sys.exit("  [!!] the installed rigcore has no setting %s: install rigcore from the same commit first (devtools-stacks/rig-core/install)" % key)
print("  %s: %r -> %r" % (key, S.get(key), value))
if apply:
    changed, refused = S.write({key: value}, "room-prompt-ab.sh")
    print("  written" if changed else "  unchanged", ("REFUSED: %s" % refused) if refused else "")
else:
    print("  dry run - add --apply")
PY
}

put() {        # put <repo file> <live file> <mode> [owner]
  if [ -f "$2" ] && cmp -s "$1" "$2"; then echo "  = $2"; return; fi
  echo "  -> $2 ($([ -f "$2" ] && md5sum < "$2" | cut -c1-8) -> $(md5sum < "$1" | cut -c1-8))"
  [ $apply = 1 ] || return
  [ -f "$2" ] && [ ! -e "$2$SUF" ] && cp -p "$2" "$2$SUF"
  install -D -m "$3" ${4:+-o ${4%:*} -g ${4#*:}} "$1" "$2.tmp-pab" && mv "$2.tmp-pab" "$2"
}

case "$cmd" in
  install)
    DS=${SRC:-}/devtools-stacks
    [ -f "$DS/etc-openhands/room-system-prompt.j2" ] || { echo "SRC must be an extracted git archive of the branch"; exit 1; }
    OWNER=$(stat -c %u:%g /root/.openhands-canvas)
    echo "1. the trimmed system prompt template"; put "$DS/etc-openhands/room-system-prompt.j2" $PROMPTS/room-system-prompt.j2 0644 "$OWNER"
    [ $apply = 1 ] && chown "$OWNER" $PROMPTS
    echo "2. the canvas launch patches (read at canvas start)"
    for f in canvas_ui_tool.py on_demand_sections.py room_prompt_switch.py; do put "$DS/canvas-workspace/rig-tools/$f" $TOOLS/$f 0644; done
    echo "3. the workspace skill: template, renderer"
    put "$DS/oh-skills/01-workspace.md.tmpl" $TMPL 0644
    put "$DS/host-scripts/oh-workspace-skill" /usr/local/bin/oh-workspace-skill 0755
    [ $apply = 1 ] || { echo "dry run - nothing written; SRC=... $0 install --apply"; exit 0; }
    /usr/local/bin/oh-skills-lint || { echo "skills lint failed - restore the .bak-prompt-prefix files"; exit 1; }
    echo "4. render the skill and the file its pointer names"; /usr/local/bin/oh-workspace-skill
    echo "Next: restart agent-canvas between rooms (docker compose up -d in /opt/stacks/agent-canvas). From then worker-lib (the A/B arm) launches on the trimmed prompt by default (rigcore must have the setting; $0 on <profiles> to change it)"
    echo "Verify: docker logs agent-canvas | grep -E 'room prompt|on-demand sections' shows both patches; rig/room-prompt-ab.sh status" ;;
  on)
    [ -n "$arg" ] || { echo "usage: $0 on <profile[,profile...]|*> [--apply]"; exit 1; }
    [ -f $PROMPTS/room-system-prompt.j2 ] || echo "  [!!] $PROMPTS/room-system-prompt.j2 is not installed: the setting would change nothing"
    for p in $(echo "$arg" | tr ',' ' '); do
      [ "$p" = "*" ] || [ -f /root/.openhands-canvas/agent-profiles/$p.json ] || { echo "  [!!] no profile $p"; exit 1; }
    done
    setting $KEY_LEAN "$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$arg")" ;;
  off)    setting $KEY_LEAN '""' ;;
  sections)
    case "$arg" in on) v=true ;; off) v=false ;; *) echo "usage: $0 sections on|off [--apply]"; exit 1 ;; esac
    setting $KEY_SECT $v ;;
  status)
    python3 - <<'PY'
import sys
sys.path.insert(0, "/usr/local/lib/free-llm")
import rigcore.common.settings as S
for key in ("rooms.lean_prompt_profiles", "rooms.repo_context_on_demand"):
    print("setting %s = %r  (default %r)" % (key, S.get(key), S.BY_KEY[key].default) if key in S.BY_KEY
          else "setting %s: the installed rigcore does not know it yet (install rigcore first)" % key)
PY
    ls -l $PROMPTS 2>/dev/null || echo "no $PROMPTS: every room is on the SDK prompt and the full skill"
    for f in canvas_ui_tool.py on_demand_sections.py room_prompt_switch.py; do
      [ -n "${SRC:-}" ] && { cmp -s "$SRC/devtools-stacks/canvas-workspace/rig-tools/$f" $TOOLS/$f && echo "  = $f equals SRC" || echo "  != $f differs from SRC"; }
    done
    grep -c "room_prompt_switch" $TOOLS/canvas_ui_tool.py | sed 's/^/launch patch reads the setting (lines in the mounted file): /'
    echo "workspace skill in the rendered file: $(wc -c < /root/.openhands-canvas/skills/01-workspace.md) bytes; on-demand marker: $(grep -c 'on-demand:' /root/.openhands-canvas/skills/01-workspace.md)"
    docker logs agent-canvas 2>&1 | grep -E "room prompt|on-demand sections" | tail -4 | cut -c1-240 ;;
  *) echo "usage: $0 install|on|off|sections|status"; exit 1 ;;
esac
