#!/usr/bin/env python3
"""Install the worker prefix cut: tool profiles, the short workspace skill, the structured brief.

rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window and
rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays.

Measured before (o200k_base, rig/prefix-measure.py on the room's own SystemPromptEvent): room 3c1bfa24
(pie-js) 41,331 tokens before its first step, d096a1a4 (vicus) 46,477; the gateway's spend log has the
same rooms' first calls at 45,020 and 45,630 provider tokens. The condenser fires at 70,000. The parts:
56 tool schemas 13.5k, keyword skills pulled into the brief 9.2k, the 4,739-word workspace skill 6.7k,
the skill list 2.5k, the brief 2.8k, `00-defaults` 1.2k.

What this changes on devtools (LXC 109), each file only when its live copy is what this script expects
(md5 of the whole file for copies, sha256 of the replaced range for hunks) - anything else is a drift
and the script stops before writing:

  hunks   /usr/local/bin/review-server          the worker brief and the worker profile choice
          /opt/stacks/serverkit-mcp/server.py    `?tools=` narrows the tool listing
          /usr/local/bin/canvas-lane-follow      the worker profiles follow the lane too
          /usr/local/bin/oh-apply-config         step 4e1 runs canvas-worker-profiles
  copies  /usr/local/share/oh-skills/01-workspace.md.tmpl, /etc/openhands/worker-suffix.md,
          /etc/openhands/worker-tool-profiles.json, /usr/local/bin/canvas-worker-profiles,
          /root/.openhands-canvas/skills/ws-demo/SKILL.md   (from --repo, default: this checkout)

    python3 .the-fixed-prefix-fits-the-condenser-window.py [--repo DIR]            check, change nothing
    python3 .the-fixed-prefix-fits-the-condenser-window.py [--repo DIR] --apply    write, .bak-<slug> beside
    python3 .the-fixed-prefix-fits-the-condenser-window.py --in-repo --apply       patch the repo's own copies

It writes files only. Restarts and renders are the operator's, in the order the task file's Outcome gives.
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "the-fixed-prefix-fits-the-condenser-window"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RS_MARK = "rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays: the worker brief is rules"

RS_BLOCK = r'''# rig-skills-2026-10-03-the-workspace-skill-and-brief-are-essays: the worker brief is rules, not an essay.
# TASK / FILES / DONE WHEN / STEPS / RULES / FINISH in about 250 words; the always-on workspace skill holds
# the standing rules, so nothing here repeats it. Byte-stable for one task and one tree: no clock and no
# counter, so two renders of the same inputs are the same bytes (the prompt cache keys on them).
WORKER_TOOL_PROFILES = os.environ.get("WORKER_TOOL_PROFILES", "/etc/openhands/worker-tool-profiles.json")
CANVAS_SKILLS_DIR = os.environ.get("CANVAS_SKILLS_DIR", "/root/.openhands-canvas/skills")
CONTAINER_SKILLS_DIR = "/home/openhands/.openhands/skills"
BRIEF_SKILLS_MAX = 2
BRIEF_SKILLS_CHARS = 4000

WORKER_BRIEF = """TASK  %(task)s in %(project)s: %(title)s
TASK FILE  %(taskfile)s%(boxes)s%(taskfile_note)s
WORKDIR  %(workdir)s
FILES: %(files)s. Note anything else in the task file; do not edit it.
DONE WHEN: %(done)s
STEPS:
%(steps)s
RULES
  - Make the first change to the code within 30 steps, or write `## Need more information` in the task file (what, why, what next) and take at most 40 more steps.
  - Nobody answers questions: decide, write why in the task file, continue.
  - No git writes, no package installs in the terminal: the rig commits; `install_deps` installs.
  - The same command twice with the same result: change the approach.
  - Stuck after 2 different attempts: report `blocked` with the exact error and options.
  - Bulk reading: a sub-agent (`task` tool, `code-explorer`) given a directory and a question.
  - Anything else worth fixing becomes a new task file.
FINISH: call `submit_task_outcome_v1` once (done | partial | blocked | wrong-task); `acceptance_quote` is the last DONE WHEN run."""

WORKER_STEPS_FIRST = ("Run `git status` in WORKDIR and note what you found in the task file; read the task "
                      "file and `PROJECT-MAP.md`.")
WORKER_STEPS_DEFAULT = (
    "Work one slice at a time; after each, write the command and its output into the task file.",
)
WORKER_STEPS_LAST = "Run `validate_code` on the files you changed, then the DONE WHEN check."


def worker_profiles():
    """worker-tool-profiles.json as a dict, {} when absent or unreadable - which keeps the old choice."""
    try:
        with io.open(WORKER_TOOL_PROFILES, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def task_front(path):
    """(front matter dict, title) of a docs/TASKS file. ({}, "") when it cannot be read."""
    try:
        text = io.open(path, encoding="utf-8", errors="replace").read(40000)
    except OSError:
        return {}, ""
    front, body = "", text
    if text.startswith("---"):
        end = text.find(NEWLINE + "---", 3)
        if end > 0:
            front, body = text[3:end], text[end + 4:]
    try:
        meta = yaml.safe_load(front) or {}
    except Exception:                                              # noqa: BLE001 - a task file is hand-written
        meta = {}
    title = re.search(r"^#\s+(.+)$", body, re.M)
    return (meta if isinstance(meta, dict) else {}), (title.group(1).strip() if title else "")


def worker_tool_profile(project, shape=(), served=(), meta=None, profiles=None):
    """(worker profile key, why) for one task, or ("", why) to keep `agent_profile_for`'s choice. Pure.

    Keyed off the project's stack: a library under `components/`/`libs/` gets `lib`, a PHP application
    ServerKit serves gets `app`. The task file's own `tools:` wins over both; a name that is not a worker
    profile (`tools: default`) keeps the old full profile on purpose.
    """
    table = (profiles or {}).get("profiles") or {}
    if not table:
        return "", "no worker tool profiles are installed"
    asked = str((meta or {}).get("tools") or "").strip()
    if asked:
        if asked in table:
            return asked, "the task file asks for `tools: %s`" % asked
        return "", "the task file asks for `tools: %s`, which is not a worker profile" % asked
    name = str(project or "").strip().strip("/")
    if any(name.startswith(tree) for tree in LIBRARY_TREES) and "lib" in table:
        return "lib", "a library under %s" % name.split("/", 1)[0]
    if "php" in set(shape or ()) and served and "app" in table:
        return "app", "a PHP application ServerKit serves (%s)" % ", ".join(served)
    return "", "no worker profile matches its shape (%s)" % (",".join(sorted(shape or ())) or "unknown")


def brief_skills(names, project, workdir):
    """The skills a worker room gets in its brief instead of by keyword: at most BRIEF_SKILLS_MAX, inlined
    while they fit in BRIEF_SKILLS_CHARS together, otherwise one line naming the file to read."""
    out, used = [], 0
    for name in list(dict.fromkeys(str(n).strip() for n in names if str(n).strip()))[:BRIEF_SKILLS_MAX]:
        candidates = [(os.path.join(PROJECTS_ROOT, project, ".agents", "skills", name, "SKILL.md"),
                       "%s/.agents/skills/%s/SKILL.md" % ((workdir or "/workspace/" + project).rstrip("/"), name)),
                      (os.path.join(CANVAS_SKILLS_DIR, name, "SKILL.md"),
                       "%s/%s/SKILL.md" % (CONTAINER_SKILLS_DIR, name))]
        for host_path, room_path in candidates:
            try:
                text = io.open(host_path, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if text.startswith("---"):
                end = text.find(NEWLINE + "---", 3)
                text = text[end + 4:] if end > 0 else text
            text = text.strip()
            if used + len(text) <= BRIEF_SKILLS_CHARS:
                out.append("SKILL %s" % name + NEWLINE + text)
                used += len(text)
            else:
                out.append("SKILL %s: read `%s` before the step it covers." % (name, room_path))
            break
    return (NEWLINE + NEWLINE).join(out)


def _brief_list(value):
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def worker_brief(task, project, workdir, branch, task_path, profile_name="", boxes=""):
    """The first message of a dispatched room. Everything it says is read from the task file, the room's
    own tree and worker-tool-profiles.json, so the same inputs always give the same text."""
    meta, title = task_front(task_path)
    shared = "/workspace/" + str(project or "")
    leaf = str(project or "").rstrip("/").rsplit("/", 1)[-1]
    here = (workdir or shared).rstrip("/")
    mine = "%s/docs/TASKS/%s.md" % (here, task)
    taskfile, taskfile_note = mine, ""
    if workdir and own_checkout(workdir, project):
        key = re.search(r"/\.worktrees/([0-9a-f]{8})", here)
        where = ("`%s` - your own checkout of `%s`%s. ServerKit: app `%s`, worktree/ref `%s`. Never "
                 "write to `%s`."
                 % (here, project, (" on branch `%s`" % branch) if branch else "", leaf,
                    key.group(1) if key else "?", shared))
        if not os.path.isfile(mine.replace("/workspace", PROJECTS_ROOT.rstrip("/"), 1)):
            taskfile = "%s/docs/TASKS/%s.md" % (shared, task)
            taskfile_note = (NEWLINE + "The task file is not in your branch yet: read it there, keep your "
                             "notes in `%s`." % mine)
    else:
        where = "`%s` - the shared checkout (no worktree was cut). Write only inside it." % here
    files = _brief_list(meta.get("files"))
    check = " ".join(str(meta.get("check") or "").split())
    acceptance = " ".join(str(meta.get("acceptance") or "").split())
    if check:
        done = "`%s` passes. Run it yourself before you stop." % check
    elif acceptance:
        done = "the acceptance line is met: \"%s\"" % acceptance
    else:
        done = "the task file's own acceptance section is met."
    steps = [WORKER_STEPS_FIRST] + (_brief_list(meta.get("steps")) or list(WORKER_STEPS_DEFAULT)) + [WORKER_STEPS_LAST]
    brief = WORKER_BRIEF % {
        "task": task, "project": project, "title": title or task, "taskfile": taskfile, "boxes": boxes,
        "taskfile_note": taskfile_note, "workdir": where,
        "files": ", ".join("`%s`" % f for f in files) if files else "only those the task file names",
        "done": done, "steps": NEWLINE.join("  %d. %s" % (n, s) for n, s in enumerate(steps, 1))}
    table = worker_profiles().get("profiles") or {}
    profile_skills = [s for row in table.values() if row.get("canvas_profile") == profile_name
                      for s in (row.get("skills") or [])]
    skills = brief_skills(_brief_list(meta.get("skills")) + profile_skills, project, workdir)
    return brief + ((NEWLINE + NEWLINE + skills) if skills else "")


def brief_language():
    """The language line a dispatched brief carries, or "" when this rig has not named one.

    `DEFAULT_LANG` in /etc/rig.conf, used only where nobody writes into the room; a person who does is
    answered in their own language. Appended after the brief's %-substitution, never inside it: a `%` in
    the value would otherwise be read as a format code.
    """
    want = rig_conf_get("DEFAULT_LANG").strip()
    if not want:
        return ""
    heading = " The heading `## Потрібно більше даних` also counts." if want.lower() == "uk" else ""
    return (NEWLINE + NEWLINE + "LANGUAGE: notes in " + want + "; answer a person in their own language."
            + heading + NEWLINE)


'''

SK_BLOCK = r'''def _tools_wanted(query):
    """The tool names a `?tools=a,b` URL query asks to list, or None for all of them. Pure.

    rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window: a worker room's MCP entry carries
    the tools its profile keeps in its URL, so the 34 schemas a room never calls stop riding on every
    request. Only the listing is narrowed; a call by name still reaches any tool.
    """
    from urllib.parse import parse_qs
    raw = ",".join(parse_qs(query or "").get("tools") or [])
    names = {name.strip() for name in raw.split(",") if name.strip()}
    return names or None


class _ProfiledServer(MCPServer):
    async def _handle_list_tools(self, ctx, params):
        result = await super()._handle_list_tools(ctx, params)
        request = getattr(ctx, "request", None)
        url = getattr(request, "url", None)
        wanted = _tools_wanted(getattr(url, "query", "") if url is not None else "")
        if not wanted:
            return result
        kept = [tool for tool in result.tools
                if tool.name in wanted or tool.name[len(_PREFIX):] in wanted]
        return result.model_copy(update={"tools": kept})


mcp = _ProfiledServer("serverkit")
'''

REVIEW_SERVER = [
    ("range", "# The same notes every hand dispatch has carried: each line here was a step some room lost.\n",
     "def own_checkout(workdir, project):\n",
     "93e956f5c484855209455b3ccf1d800fc7c6d7602f7d2d90c0acc776eb55fcf9", RS_BLOCK),
    ("range", "def brief_where(workdir, project, task, branch):\n", "def worktree_branch(project, workdir):\n",
     "0cfad9b1f98e586c8f2f88b240a837fb24b124cafe64c50ef96a6d40aba382fe", ""),
    ("exact", "def dispatch_agent_profile(project):\n", "def dispatch_agent_profile(project, meta=None):\n"),
    ("exact",
     "    want = agent_profile_for(project, shape, served)\n    if want in PROFILES_NEVER:\n",
     "    want = agent_profile_for(project, shape, served)\n"
     "    # rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window: a worker tool profile when one\n"
     "    # fits and the canvas has it; otherwise the choice above, unchanged.\n"
     "    profiles = worker_profiles()\n"
     "    worker, worker_why = worker_tool_profile(project, shape, served, meta, profiles)\n"
     "    canvas_name = str(((profiles.get(\"profiles\") or {}).get(worker) or {}).get(\"canvas_profile\") or \"\")\n"
     "    if worker and by_name.get(canvas_name):\n"
     "        return by_name[canvas_name], canvas_name, \"%s: %s\" % (project, worker_why)\n"
     "    if want in PROFILES_NEVER:\n"),
    ("exact",
     "    profile, profile_name, profile_why = dispatch_agent_profile(project)\n",
     "    profile, profile_name, profile_why = dispatch_agent_profile(project, task_front(task_path)[0])\n"),
    ("exact",
     "        # The ask tool the bridge also sends is deliberately absent: `DISPATCH_NOTES` tells this room\n",
     "        # The ask tool the bridge also sends is deliberately absent: the worker brief tells this room\n"),
    ("exact",
     "    taskfile, where = brief_where(workdir, project, task, branch)\n"
     "    brief = DISPATCH_BRIEF % {\"task\": task, \"project\": project, \"boxes\": boxes,\n"
     "                              \"taskfile\": taskfile, \"where\": where} + brief_language()\n",
     "    brief = worker_brief(task, project, workdir, branch, task_path, profile_name, boxes) + brief_language()\n"),
]

SK_MARK = "rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window: a worker room's MCP entry"
SERVERKIT = [
    ("exact", "mcp = MCPServer(\"serverkit\")\n", SK_BLOCK),
]

LF_MARK = "rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window: the worker profiles"
LANE_FOLLOW = [
    ("exact", "PROFILES = (\"default\", \"backend\", \"frontend\", \"lite\")\n",
     "PROFILES = (\"default\", \"backend\", \"frontend\", \"lite\")\n"
     "# rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window: the worker profiles follow the\n"
     "# lane too; without the file (not installed) the four stay the whole list.\n"
     "try:\n"
     "    with open(\"/etc/openhands/worker-tool-profiles.json\", encoding=\"utf-8\") as _worker_file:\n"
     "        PROFILES += tuple(str(_row[\"canvas_profile\"])\n"
     "                          for _row in json.load(_worker_file)[\"profiles\"].values())\n"
     "except (OSError, ValueError, KeyError, TypeError):\n"
     "    pass\n"),
]

AC_MARK = "-- 4e1. worker agent profiles"
APPLY_CONFIG = [
    ("exact",
     "/usr/local/bin/canvas-agent-profiles || true\n\necho \"-- 5. verification --\"\n",
     "/usr/local/bin/canvas-agent-profiles || true\n\n"
     "echo\n"
     "echo \"-- 4e1. worker agent profiles (per-stack tools, narrowed serverkit, no keyword skills) --\"\n"
     "# rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window. After 4e: it copies the LLM\n"
     "# reference from the default profile. Re-run after a skill is added, so the new one is disabled for workers.\n"
     "[ -x /usr/local/bin/canvas-worker-profiles ] && /usr/local/bin/canvas-worker-profiles || true\n\n"
     "echo \"-- 5. verification --\"\n"),
]

# (live path, repo path, edits, marker, how to check the result)
HUNKED = [
    ("/usr/local/bin/review-server", "devtools-stacks/host-scripts/review-server", REVIEW_SERVER, RS_MARK, "py"),
    ("/opt/stacks/serverkit-mcp/server.py", "devtools-stacks/serverkit-mcp/server.py", SERVERKIT, SK_MARK, "py"),
    ("/usr/local/bin/canvas-lane-follow", "devtools-stacks/host-scripts/canvas-lane-follow", LANE_FOLLOW, LF_MARK, "py"),
    ("/usr/local/bin/oh-apply-config", "devtools-stacks/host-scripts/oh-apply-config", APPLY_CONFIG, AC_MARK, "sh"),
]

# (repo path, live path, md5s the live file may have before, mode)
COPIED = [
    ("devtools-stacks/oh-skills/01-workspace.md.tmpl", "/usr/local/share/oh-skills/01-workspace.md.tmpl",
     ("75d49e99f7ef486a505e22dc0563c30a",), 0o644),
    ("devtools-stacks/etc-openhands/worker-suffix.md", "/etc/openhands/worker-suffix.md", (), 0o644),
    ("devtools-stacks/etc-openhands/worker-tool-profiles.json", "/etc/openhands/worker-tool-profiles.json", (), 0o644),
    ("devtools-stacks/host-scripts/canvas-worker-profiles", "/usr/local/bin/canvas-worker-profiles", (), 0o755),
    ("devtools-stacks/openhands-canvas/skills/ws-demo/SKILL.md", "/root/.openhands-canvas/skills/ws-demo/SKILL.md",
     (), 0o644),
]


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with io.open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def patch(text, edits, where):
    for edit in edits:
        if edit[0] == "range":
            _, start, end, sha, new = edit
            if text.count(start) != 1:
                sys.exit("%s: range start found %d times: %r" % (where, text.count(start), start[:70]))
            a = text.index(start)
            b = text.find(end, a)
            if b < 0:
                sys.exit("%s: range end missing: %r" % (where, end[:70]))
            got = hashlib.sha256(text[a:b].encode("utf-8")).hexdigest()
            if got != sha:
                sys.exit("%s: the range at %r drifted (sha256 %s, expected %s)" % (where, start[:50], got[:12], sha[:12]))
            text = text[:a] + new + text[b:]
        else:
            _, old, new = edit
            if text.count(old) != 1:
                sys.exit("%s: anchor found %d times: %r" % (where, text.count(old), old[:70]))
            text = text.replace(old, new, 1)
    return text


def verify(text, kind, where):
    if kind == "py":
        ast.parse(text, filename=where)
        return
    done = subprocess.run(["bash", "-n"], input=text.encode("utf-8"), capture_output=True)
    if done.returncode:
        sys.exit("%s: bash -n failed: %s" % (where, done.stderr.decode("utf-8", "replace")[:200]))


def write(path, text, mode=None):
    """Same directory, keep the mode, os.replace; a .bak-<slug> of what was there, once."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        mode = os.stat(path).st_mode & 0o777 if mode is None else mode
        bak = path + ".bak-" + SLUG
        if not os.path.exists(bak):
            shutil.copy2(path, bak)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode if mode is not None else 0o644)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default=HERE)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--in-repo", action="store_true", help="patch the repo's own copies of the hunked files")
    args = parser.parse_args()
    rc = 0
    for live, repo_rel, edits, mark, kind in HUNKED:
        path = os.path.join(args.repo, repo_rel) if args.in_repo else live
        text = read(path)
        if mark in text:
            print("[ok] %s: already installed (md5 %s)" % (path, md5(text)[:8]))
            continue
        new = patch(text, edits, path)
        verify(new, kind, path)
        if mark not in new:
            sys.exit("%s: the marker is missing after the patch" % path)
        if not args.apply:
            print("[ ? ] %s: would change, md5 %s -> %s" % (path, md5(text)[:8], md5(new)[:8]))
            continue
        write(path, new)
        check = read(path)
        if check != new:
            sys.exit("%s: read back differs from what was written" % path)
        print("[->] %s: installed, md5 %s -> %s" % (path, md5(text)[:8], md5(check)[:8]))
    if args.in_repo:
        return rc
    for repo_rel, live, before, mode in COPIED:
        want = read(os.path.join(args.repo, repo_rel))
        have = read(live) if os.path.exists(live) else None
        if have == want:
            print("[ok] %s: already installed (md5 %s)" % (live, md5(want)[:8]))
            continue
        if have is not None and md5(have) not in before:
            print("[!!] %s: live md5 %s is neither the expected old copy nor the new one - drift, not written"
                  % (live, md5(have)[:8]))
            rc = 1
            continue
        if not args.apply:
            print("[ ? ] %s: would %s, md5 %s" % (live, "replace" if have is not None else "create", md5(want)[:8]))
            continue
        write(live, want, mode)
        print("[->] %s: md5 %s" % (live, md5(read(live))[:8]))
    return rc


if __name__ == "__main__":
    sys.exit(main())
