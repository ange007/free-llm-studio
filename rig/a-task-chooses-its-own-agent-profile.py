#!/usr/bin/env python3
"""Let the task decide which agent profile its room runs on, instead of every room inheriting one.

THE MEASUREMENT (2026-09-22, devtools 192.168.1.232)

Before this, `dispatch_task` read `active_agent_profile_id` and sent it for every room, whatever
the task was. Five `roomkey-*` profiles existed for five rooms - jQuery CRLF line endings, a vicus
checkout flow, foundation test coverage, kontrl tariffs and a pie-js TypeScript monorepo - and all
five carried `litellm_proxy/review`.

What the four agent profiles actually differ in, read from the live canvas and from
`canvas-agent-profiles`' own `PROFILES` table:

    default    tools terminal,file_editor,task_tracker,browser_tool_set,task_tool_set   mcp serverkit
    backend    tools terminal,file_editor,task_tracker,task_tool_set                    mcp serverkit,websearch
    frontend   tools terminal,file_editor,task_tracker,browser_tool_set,task_tool_set   mcp context7,websearch
    lite       tools terminal,file_editor                                               mcp -

They do **not** differ in lane, and cannot: `canvas-lane-follow` rewrites `llm_profile_ref` on all
four profiles to one `recommended_lane` on every pass (its `PROFILES = ("default", "backend",
"frontend", "lite")` loop), driven by `model-guard`'s measurement of which lanes answer. Measured
twice three minutes apart on 2026-09-22: all four read `review` at 15:31 and all four read `code`
at 15:58, when the guard lifted a pause and recommended `code`. So the lane is a property of the
gateway's health, not of the task, and this change deliberately does not touch it - see the report
in `docs/TASKS` for the three measurements behind that.

WHAT DECIDES, AND WHY IT IS THE PROJECT

The corpus was counted before a new front-matter field was invented for people to fill in. Across
586 task files under every `docs/TASKS` on this rig:

    id 586   severity 585   source 583   project 583   evidence 582   acceptance 581

`project` is already a parameter of `dispatch_task(task, project)`, so it costs nothing and cannot
be left blank. `severity` is as universal but its values (major 377, minor 143, blocker 39,
critical 22) say how urgent a task is, not what it is made of - and nothing in the profile table
above is an urgency. `source` has twenty distinct values and would need a mapping nobody maintains.

The project maps onto the profile table through two facts, both measured rather than assumed:

  * ServerKit manages exactly three applications on this rig - `postgresql`, `vicus`, `kontrl`
    (live `list_apps` over the serverkit MCP on :8933, 2026-09-22). The `serverkit` MCP server is
    how a room runs `php artisan test`, `run_phpunit`, `run_npm_script`, `run_e2e` and app
    control, and every one of those tools takes an `app` that must be one of those names. For a
    room working in `components/pie-js` or `libs/@foundation` the whole server is schema resent on
    every step that can never apply.
  * Tracked-file composition per project (`git ls-files`, same day):
        kontrl            php 568, ts 106, vue 103
        vicus             php 297, scss 74
        libs/php-foundation php 142
        components/pie-js ts 162, js 35
        libs/@foundation  ts 121, scss 115, vue 86
        components/JQueryFormStyler-Modern  scss 24, js 13
        free-llm          py 552

So:

    components/*, libs/*     -> frontend   no ServerKit application exists for any of them, so the
                                           serverkit schema is unusable weight; they are TypeScript,
                                           Vue and SCSS libraries, which is what `context7` is for.
    kontrl, vicus            -> default    the two ServerKit applications: they need serverkit, and
                                           they also need the browser - see below.
    anything else            -> default    including `free-llm` itself and any project not seen
                                           before.

`backend` is never chosen, and that is a finding rather than an oversight. It is `default` minus the
browser plus websearch, and on this rig every project that has a ServerKit application also has a
UI: `project-shapes.json` - the file `bridge.py`'s own chooser reads - lists `kontrl` and `vicus` as
the only two projects carrying `e2e`, alongside `php` and `js`, and they hold 103 and ~100 `.vue`
and `.scss` files. `pick_profile()` in `bridge.py` decides the same case the same way, in as many
words: *"A project with both halves will eventually be asked about a page: the browser belongs in
the toolbox from the start, not after the agent has been told to look and had nothing to look
with."* Sending them to `backend` would take a tool they have today away from them, and buy
`websearch` - which `canvas-agent-profiles`' own comment records as called zero times in the last 40
conversations at 856 tokens per step. `backend` is the right profile for a headless PHP service
registered with ServerKit; this rig has not got one.

`lite` is never chosen either. Measured: it carries no `task_tool_set`, and a room on it asked to
delegate to a sub-agent silently did nothing.

THE DEFAULT, AND WHY IT IS `default`

An unmatched task lands on `default` - which is what every room has been getting anyway, so the
unmatched case is by construction no worse off than before this change. It is also the only one of
the four whose behaviour has a year of measurements behind it on this rig. If the canvas does not
offer a profile by that name either, the dispatch falls back to `active_agent_profile_id`, i.e. the
exact pre-change behaviour, and says so in the action log rather than refusing.

The lane an unmatched task ends up calling is the one `model-guard` currently recommends, because
that is the only lane the profiles are allowed to point at. Measured 2026-09-22 15:58 UTC with a
real chat completion through a freshly minted room key: `code` answered in 1.7 s, `plan` in 3.1 s,
`fast` in 1.5 s, and `guard.json` read `recommended_lane: "code", usable_lanes: ["code"]`.

WHAT THIS DOES NOT DO

`dispatch_agent_settings` still wins when the operator has set a standing instruction: the canvas
refuses `agent_profile_id` and `agent_settings` in one create body ("`agent_profile_id` is mutually
exclusive with `agent` and `agent_settings`"), and `agent_settings` has no `mcp_server_refs` - it
carries `mcp_config`, a different shape - so the choice cannot be expressed through it without
rebuilding the MCP block by hand. That case is now logged instead of being silent. The setting is
empty on this host (`/var/lib/review-server/settings.json`, `starting_instruction: ""`), so no live
dispatch takes that path today.

ALSO HERE: the roomkey sweep gets a caller.

`room_keys.sweep_profiles()` (see `rig/a-roomkey-profile-does-not-outlive-its-room.py`) deletes
`roomkey-*` profiles whose conversation is gone. It is called from the two places that can know a
room has just stopped existing - the panel's own delete button, and a timer - because rooms also
disappear from the canvas's own UI, where this file never hears about it.

Idempotent: every edit is guarded by a marker already in the file.
"""
import ast
import os
import shutil
import sys
from pathlib import Path

SLUG = "a-task-chooses-its-own-agent-profile"
TARGET = Path(os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server"))

if not TARGET.is_file():
    sys.exit("no review-server at %s" % TARGET)

src = original = TARGET.read_text(encoding="utf-8")

# ---------------------------------------------------------------- 1. the policy

ANCHOR_CONSTS = """# How many times a room's creation is attempted, and how long between tries. Bounded on purpose: the"""

POLICY = '''# ────────────────────── which agent profile a task gets ──────────────────────
#
# The reasoning, the counts and the two live measurements behind this table are in
# `rig/a-task-chooses-its-own-agent-profile.py`. The short of it: an agent profile decides which
# tools and which MCP servers a room may reach, and nothing else - the lane is rewritten on all four
# profiles at once by `canvas-lane-follow`, from `model-guard`'s measurement of which lanes answer,
# so it is not a per-task choice and is not made one here.

# The applications ServerKit manages, measured live over the serverkit MCP on 2026-09-22:
#     list_apps -> postgresql (docker), vicus (php), kontrl (php)
# `postgresql` is infrastructure and has no task corpus. A room in any other project cannot use a
# single serverkit tool: `run_tests`, `run_phpunit`, `run_npm_script`, `run_e2e`, `start_app` and the
# rest all take an `app` that must be one of these names. Re-measure with
#     curl -s -X POST http://localhost:8933/mcp -H 'Accept: application/json, text/event-stream' \\
#          -H 'Content-Type: application/json' \\
#          -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_apps","arguments":{}}}'
# and set PANEL_SERVERKIT_APPS if it ever changes; a wrong entry costs a room the `default` profile,
# which is what every room got before this existed.
SERVERKIT_APPS = tuple(name.strip().lower() for name
                       in (os.environ.get("PANEL_SERVERKIT_APPS") or "kontrl,vicus").split(",")
                       if name.strip())

# Projects with no ServerKit application behind them. `components/` and `libs/` are the two trees
# this rig keeps libraries in - pie-js (ts 162), @foundation (ts 121, vue 86, scss 115),
# JQueryFormStyler-Modern (scss 24, js 13), vue-image-crop, poster-gen, php-foundation (php 142).
# A library room needs `context7` to look an API up and has nothing to say to ServerKit.
LIBRARY_TREES = ("components/", "libs/")

# Never dispatched onto, whatever the project.
#   `lite`    carries no `task_tool_set`, and a room on it asked to delegate to a sub-agent silently
#             did nothing - measured on this rig.
#   `backend` is `default` without the browser. Every ServerKit application here also has a UI
#             (`project-shapes.json` gives `kontrl` and `vicus` php+js+e2e, and they are the only two
#             projects carrying `e2e` at all), so taking the browser away buys `websearch` - measured
#             by `canvas-agent-profiles` as called zero times in 40 conversations at 856 tokens a
#             step. It is the right profile for a headless PHP service; this rig has not got one.
PROFILES_NEVER = ("lite", "backend")

# Where an unmatched task goes. Not an arbitrary pick: it is the profile every room has been given
# since the panel could dispatch at all, so a task this table does not recognise is no worse off
# than it was before the table existed.
PROFILE_FALLBACK = "default"


def agent_profile_for(project):
    """The agent profile name this project's rooms should run on. Pure - no I/O, no canvas."""
    name = str(project or "").strip().strip("/")
    leaf = name.rsplit("/", 1)[-1].lower()
    if leaf in SERVERKIT_APPS or name.lower() in SERVERKIT_APPS:
        return PROFILE_FALLBACK          # serverkit *and* a browser - see PROFILES_NEVER
    if any(name.startswith(tree) for tree in LIBRARY_TREES):
        return "frontend"
    return PROFILE_FALLBACK


def dispatch_agent_profile(project):
    """(profile_id, profile_name, why) for one dispatch, or ("", "", why) when the canvas won't say.

    Three things can go wrong between the table and a real id, and each degrades one step rather
    than refusing: a name the canvas does not offer falls back to `PROFILE_FALLBACK`, a fallback it
    does not offer either falls back to `active_agent_profile_id` - which is exactly what this
    function replaced, so the worst case is the old behaviour - and only a canvas that answers
    nothing at all is a refusal, because a create with no profile is one the canvas refuses moments
    later anyway.
    """
    try:
        got = canvas("/api/agent-profiles", timeout=30)
    except Exception as error:                                     # noqa: BLE001
        return "", "", "the canvas would not say which agent profiles exist (%s)" % str(error)[:90]
    by_name = {str(row.get("name") or ""): str(row.get("id") or "")
               for row in (got.get("profiles") or []) if isinstance(row, dict)}
    active = str(got.get("active_agent_profile_id") or "")
    want = agent_profile_for(project)
    if want in PROFILES_NEVER:
        want = PROFILE_FALLBACK
    if by_name.get(want):
        leaf = str(project or "").strip("/").rsplit("/", 1)[-1].lower()
        why = ("no rule matches, so it gets the profile every room used to get"
               if want == PROFILE_FALLBACK else
               "no ServerKit application exists for it, so serverkit is dead weight and "
               "context7/websearch are what it can use")
        if want == PROFILE_FALLBACK and leaf in SERVERKIT_APPS:
            why = "a ServerKit application with a UI - it needs serverkit and the browser both"
        return by_name[want], want, "%s: %s" % (project, why)
    if by_name.get(PROFILE_FALLBACK):
        return (by_name[PROFILE_FALLBACK], PROFILE_FALLBACK,
                "the canvas offers no %r profile, so this falls back to %r" % (want, PROFILE_FALLBACK))
    if active:
        named = ([name for name, ident in by_name.items() if ident == active] or [active[:8]])[0]
        return active, named, ("the canvas offers neither %r nor %r - this is the active profile, "
                               "which is what every dispatch sent before there was a choice"
                               % (want, PROFILE_FALLBACK))
    return "", "", ("the canvas names no agent profile at all (%d offered) - there is nothing to "
                    "start a room with" % len(by_name))


def sweep_room_profiles(why, quiet=False):
    """Delete `roomkey-*` LLM profiles whose room is gone. Returns the names deleted.

    A thin caller, deliberately: every rule about what is safe to delete lives in
    `room_keys.sweep_profiles`, which refetches the canvas's conversation list immediately before
    each deletion and refuses an unreadable or an empty one. This file decides only *when* to ask.

    `quiet` writes a line only when the pass did something or could not run. The timer below passes
    it: a pass that spared everything is the normal case, it happens ninety-six times a day, and
    `actions.log` is a file a person reads. An asked-for sweep says what it kept as well, because
    there the question being answered is "what is in that list and why".

    Never raises. The sweep is housekeeping on a list a person reads; a canvas hiccup during it must
    not reach a delete button's response or take the panel's timer thread down.
    """
    if room_keys is None:
        return []
    spared = []
    try:
        gone = room_keys.sweep_profiles(spared=spared)
    except AttributeError:
        note_action("roomkey profiles NOT swept", why,
                    "this host's room_keys.py has no sweep_profiles - install "
                    "rig/a-roomkey-profile-does-not-outlive-its-room.py")
        return []
    except Exception as error:                                     # noqa: BLE001
        note_action("roomkey profiles NOT swept", why, str(error)[:200])
        return []
    if gone or (spared and not quiet):
        note_action("roomkey profiles swept", why,
                    "deleted %s; kept %s" % (", ".join(gone) or "none",
                                             ", ".join(spared) or "none"))
    return gone


# How often the timer below looks. Rooms are deleted from the canvas's own UI as well as from this
# panel, and this file never hears about those at all - so a sweep that only ran on the delete
# button would miss exactly the deletions nobody told it about.
PROFILE_SWEEP_EVERY = int(os.environ.get("PROFILE_SWEEP_EVERY", "900"))


def profile_sweep_loop():
    """Sweep orphaned room profiles on a timer, forever. Daemon thread, started from __main__."""
    while True:
        time.sleep(PROFILE_SWEEP_EVERY)
        sweep_room_profiles("timer", quiet=True)


'''

if "def dispatch_agent_profile(" not in src:
    if ANCHOR_CONSTS not in src:
        sys.exit("anchor missing: the CREATE_ATTEMPTS comment block")
    src = src.replace(ANCHOR_CONSTS, POLICY + ANCHOR_CONSTS, 1)

# ---------------------------------------------------------------- 2. dispatch_task uses it

ANCHOR_PICK = """    try:
        profile = (canvas("/api/agent-profiles", timeout=30).get("active_agent_profile_id") or "")
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "error": "no profile to start with: %s" % str(error)[:80]}, 502
"""
NEW_PICK = """    profile, profile_name, profile_why = dispatch_agent_profile(project)
    if not profile:
        return {"ok": False, "error": "no profile to start with: %s" % profile_why[:120]}, 502
    note_action("agent profile chosen", "%s/%s" % (project, task),
                "%s - %s" % (profile_name, profile_why))
"""
if "profile, profile_name, profile_why = dispatch_agent_profile(project)" not in src:
    if ANCHOR_PICK not in src:
        sys.exit("anchor missing: dispatch_task's active_agent_profile_id read")
    src = src.replace(ANCHOR_PICK, NEW_PICK, 1)

# ---------------------------------------------------------------- 3. the room says which it got

ANCHOR_TAGS = """        "tags": {"source": "panel-dispatch", "task": task, "project": project},"""
NEW_TAGS = """        # `agentprofile` is the witness this change is provable by: the choice is readable from
        # the room itself, through `GET /api/conversations`, without reading this dispatcher.
        # One word, no underscore, and that is the canvas's rule rather than a style: measured
        # 2026-09-22, `agent_profile` is a 422 - "Tag key 'agent_profile' is invalid: keys must be
        # lowercase alphanumeric only" - which refused the whole create. Every tag already here
        # (`source`, `task`, `project`, `projects`, `branch`) obeys the same rule.
        "tags": {"source": "panel-dispatch", "task": task, "project": project,
                 "agentprofile": profile_name},"""
if '"agentprofile": profile_name' not in src:
    if ANCHOR_TAGS not in src:
        sys.exit("anchor missing: the dispatch payload's tags")
    src = src.replace(ANCHOR_TAGS, NEW_TAGS, 1)

# ---------------------------------------------------------------- 4. say so when it cannot apply

ANCHOR_SETTINGS = """    agent_settings = dispatch_agent_settings(starting_instruction())
    if agent_settings is not None:
        payload.pop("agent_profile_id", None)
        payload["agent_settings"] = agent_settings
"""
NEW_SETTINGS = """    agent_settings = dispatch_agent_settings(starting_instruction())
    if agent_settings is not None:
        payload.pop("agent_profile_id", None)
        payload["agent_settings"] = agent_settings
        # The per-task choice cannot survive this path and is not pretended to. `agent_settings`
        # carries `mcp_config`, not `mcp_server_refs`, so the chosen profile's MCP servers have no
        # field to travel in, and the canvas refuses both keys in one body. Logged rather than
        # silent: a room that did not get the profile this file chose is a fact about the run.
        note_action("agent profile NOT applied", "%s/%s" % (project, task),
                    "a standing instruction is set and the canvas refuses `agent_profile_id` "
                    "together with `agent_settings`, so this room runs on the settings object "
                    "rather than on %r" % profile_name)
"""
if "agent profile NOT applied" not in src:
    if ANCHOR_SETTINGS not in src:
        sys.exit("anchor missing: dispatch_task's agent_settings swap")
    src = src.replace(ANCHOR_SETTINGS, NEW_SETTINGS, 1)

# ---------------------------------------------------------------- 5. after a delete, and on a timer

ANCHOR_DELETE = """                        note_action("room key revoked" if gone else "room key not revoked",
                                    cid[:8], gone or why or "none found", caller=caller)
"""
NEW_DELETE = """                        note_action("room key revoked" if gone else "room key not revoked",
                                    cid[:8], gone or why or "none found", caller=caller)
                        # And the profile that held that key, if `revoke` did not already take it.
                        # The sweep re-reads the live conversation list first, so this cannot
                        # remove a profile belonging to a room that survived the delete.
                        sweep_room_profiles("room delete %s" % cid[:8])
"""
if 'sweep_room_profiles("room delete' not in src:
    if ANCHOR_DELETE not in src:
        sys.exit("anchor missing: the room-delete key revoke note")
    src = src.replace(ANCHOR_DELETE, NEW_DELETE, 1)

ANCHOR_MAIN = """    serve_tls()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()"""
NEW_MAIN = """    serve_tls()
    threading.Thread(target=profile_sweep_loop, daemon=True, name="profile-sweep").start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()"""
if "profile-sweep" not in src:
    if ANCHOR_MAIN not in src:
        sys.exit("anchor missing: the __main__ serve block")
    src = src.replace(ANCHOR_MAIN, NEW_MAIN, 1)

# ---------------------------------------------------------------- install

if src == original:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

ast.parse(src)

backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(TARGET, backup)

tmp = TARGET.with_name(TARGET.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8") as handle:
    handle.write(src)
    handle.flush()
    os.fsync(handle.fileno())
shutil.copystat(TARGET, tmp)
os.replace(tmp, TARGET)

# post-install assertion: the policy really is in there, and it really does map the rig's projects
tree = ast.parse(TARGET.read_text(encoding="utf-8"))
names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
for wanted in ("agent_profile_for", "dispatch_agent_profile", "sweep_room_profiles",
               "profile_sweep_loop"):
    if wanted not in names:
        sys.exit("post-install check failed: %s is not defined in %s" % (wanted, TARGET))

namespace = {"os": os}
block = TARGET.read_text(encoding="utf-8")
start = block.index("SERVERKIT_APPS = tuple(")
end = block.index("def dispatch_agent_profile(")
exec(compile(block[start:end], "<policy>", "exec"), namespace)          # noqa: S102
expect = {"kontrl": "default", "vicus": "default",
          "components/pie-js": "frontend", "libs/@foundation": "frontend",
          "components/JQueryFormStyler-Modern": "frontend", "libs/php-foundation": "frontend",
          "free-llm": "default", "something-new": "default"}
for project, want in expect.items():
    got = namespace["agent_profile_for"](project)
    if got != want:
        sys.exit("post-install check failed: %s -> %s, expected %s" % (project, got, want))

print("%s: installed into %s (backup %s)" % (SLUG, TARGET, backup.name))
print("  policy: " + ", ".join("%s -> %s" % (p, namespace["agent_profile_for"](p))
                               for p in sorted(expect)))
