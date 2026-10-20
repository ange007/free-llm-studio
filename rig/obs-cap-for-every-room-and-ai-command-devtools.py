#!/usr/bin/env python3
"""Install, on LXC 109, the 2026-10-06 wave: trimmed test/build output for every room, sub-agents that can run what they are
given, sub-agent spend tagged with the room, and `ai_command`.

Files are copied byte for byte from a checkout of this repo (never regenerated), each with a one-time `.bak-aic2` beside it:

  hooks dir  /root/.openhands-canvas/hooks     obs_trim.py (new), obs-cap.py, obs-cap-guard.py, deny-npm-install.py
  workspace  /root/canvas-workspace            ai_command.py + ai-tasks.json (new), gen-image (now an alias),
                                               rig-tools/canvas_ui_tool.py (sub-agent spend tag)
  bin        /usr/local/bin                    ai (new, the CLI)
  stacks     /opt/stacks/{serverkit-mcp,conversation-mcp,agent-canvas}   server.py / compose.yaml (mounts)
  agents     /root/oh-subagents, /root/.openhands-canvas/agents          bash_runner.md; skills side-calls/SKILL.md
  dirs       /var/lib/rig/sk-raw, /var/lib/rig/ai-usage                  created

Dry run by default.

  python3 rig/obs-cap-for-every-room-and-ai-command-devtools.py             # what would change
  python3 rig/obs-cap-for-every-room-and-ai-command-devtools.py --apply
  python3 rig/obs-cap-for-every-room-and-ai-command-devtools.py --rollback

Not done here, by design (each is the operator's call, in this order, after --apply):
  1. `oh-hooks-apply`                      the generated `hooks:` line goes back into the agents' definitions;
  2. `docker compose up -d` in /opt/stacks/serverkit-mcp and /opt/stacks/conversation-mcp  (new mounts + new code);
  3. `docker compose up -d` in /opt/stacks/agent-canvas  - recreates the canvas: new mounts and the sub-agent tag are read
     at server start, and a recreate pauses running rooms (canvas-lane-follow resumes them), so do it between rooms.
The obs-cap guard itself needs no restart: the dispatcher loads guards per call. The settings registry change
(rigcore.common.settings: three keys) ships with the next rigcore install on the panel host, not here.
"""
import hashlib
import os
import shutil
import sys

REPO = os.environ.get("REPO_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get("INSTALL_ROOT", "")          # a test points this at a scratch directory
SUFFIX = ".bak-aic2"
NEW_MARK = SUFFIX + "-absent"
DS = os.path.join(REPO, "devtools-stacks")

HOOKS = "/root/.openhands-canvas/hooks"
CW = "/root/canvas-workspace"
# (repo file, target path, mode)
PLAN = [
    (DS + "/canvas-workspace/obs_trim.py", HOOKS + "/obs_trim.py", 0o755),
    (DS + "/canvas-workspace/obs-cap.py", HOOKS + "/obs-cap.py", 0o755),
    (DS + "/canvas-workspace/obs-cap-guard.py", HOOKS + "/obs-cap-guard.py", 0o755),
    (DS + "/canvas-workspace/deny-npm-install.py", HOOKS + "/deny-npm-install.py", 0o755),
    (DS + "/canvas-workspace/ai_command.py", CW + "/ai_command.py", 0o644),
    (DS + "/canvas-workspace/ai-tasks.json", CW + "/ai-tasks.json", 0o644),
    (DS + "/canvas-workspace/gen-image", CW + "/gen-image", 0o755),
    (DS + "/canvas-workspace/rig-tools/canvas_ui_tool.py", CW + "/rig-tools/canvas_ui_tool.py", 0o644),
    (DS + "/host-scripts/ai", "/usr/local/bin/ai", 0o755),
    (DS + "/serverkit-mcp/server.py", "/opt/stacks/serverkit-mcp/server.py", 0o644),
    (DS + "/serverkit-mcp/compose.yaml", "/opt/stacks/serverkit-mcp/compose.yaml", 0o644),
    (DS + "/conversation-mcp/server.py", "/opt/stacks/conversation-mcp/server.py", 0o644),
    (DS + "/conversation-mcp/compose.yaml", "/opt/stacks/conversation-mcp/compose.yaml", 0o644),
    (DS + "/agent-canvas/compose.yaml", "/opt/stacks/agent-canvas/compose.yaml", 0o644),
    (DS + "/oh-subagents/bash_runner.md", "/root/oh-subagents/bash_runner.md", 0o644),
    (DS + "/oh-subagents/bash_runner.md", "/root/.openhands-canvas/agents/bash_runner.md", 0o644),
    (DS + "/openhands-canvas/skills/side-calls/SKILL.md", "/root/.openhands-canvas/skills/side-calls/SKILL.md", 0o644),
]
DIRS = ["/var/lib/rig/sk-raw", "/var/lib/rig/ai-usage"]


def path(target):
    return ROOT + target


def md5(file):
    with open(file, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def present():
    """The plan entries whose target directory exists - a host without that stack is not asked to grow one."""
    for source, target, mode in PLAN:
        if os.path.isdir(os.path.dirname(path(target))):
            yield source, path(target), mode


def apply(dry):
    done = 0
    for source, target, mode in present():
        if not os.path.isfile(source):
            sys.exit("FAIL: %s is not in the repo checkout" % source)
        same = os.path.isfile(target) and md5(source) == md5(target)
        print("  %s %s  (repo md5 %s)" % ("=" if same else "->", target, md5(source)))
        if same or dry:
            continue
        if os.path.isfile(target):
            if not os.path.exists(target + SUFFIX):
                shutil.copy2(target, target + SUFFIX)
        else:
            open(target + NEW_MARK, "w").close()
        tmp = target + ".tmp-aic2"
        shutil.copyfile(source, tmp)
        os.chmod(tmp, mode)
        os.replace(tmp, target)
        done += 1
    for directory in DIRS:
        if os.path.isdir(os.path.dirname(path(directory))) and not os.path.isdir(path(directory)):
            print("  + mkdir %s" % path(directory))
            if not dry:
                os.makedirs(path(directory), exist_ok=True)
    if dry:
        print("dry run - nothing written; --apply to install")
        return
    print("installed %d file(s). Next, in order: oh-hooks-apply; docker compose up -d in serverkit-mcp and conversation-mcp; "
          "docker compose up -d in agent-canvas between rooms." % done)


def rollback():
    for _source, target, _mode in present():
        if os.path.exists(target + SUFFIX):
            os.replace(target + SUFFIX, target)
            print("  restored %s (md5 %s)" % (target, md5(target)))
        elif os.path.exists(target + NEW_MARK):
            if os.path.exists(target):
                os.remove(target)
            print("  removed %s (it did not exist before)" % target)
        else:
            print("  nothing to roll back for %s" % target)
            continue
        if os.path.exists(target + NEW_MARK):
            os.remove(target + NEW_MARK)
    print("Then re-run oh-hooks-apply and `docker compose up -d` in the three stacks.")


def main():
    args = sys.argv[1:]
    if "--rollback" in args:
        rollback()
    else:
        apply(dry="--apply" not in args)


if __name__ == "__main__":
    main()
