#!/usr/bin/env python3
"""`canvas-agent-profiles` leaves `active_agent_profile_id` unset on a fresh host. Set it.

Found by the second fresh-install proof, and it is a gap the *correct* ordering exposes rather than one
that was always visible. The canvas sets that pointer only in its lazy seed, and the seed runs only
when `GET /api/agent-profiles` finds the store empty (`agent_profiles_router.py:218`, "*Double-checked
under the lock … if store.list(): return*"). With `oh-apply-config` step 3 now running before 4e, the
first thing to touch the store is `canvas-agent-profiles`'s own `POST`, so the store is never empty
when it is next listed, the seed never runs, and the pointer is never written.

Nothing complains, and then the panel's dispatch does — `review-server:2030` reads exactly that field:

    profile = (canvas("/api/agent-profiles", timeout=30).get("active_agent_profile_id") or "")

and hands the empty string to the create, which is refused:

    POST /api/conversations -> HTTP 422
    {"detail": [{"type": "uuid_parsing", "loc": ["body", "agent_profile_id"],
      "msg": "Input should be a valid UUID, invalid length: expected length 32 for simple format,
      found 0", "input": ""}]}

So the tool that creates the profiles is the one that should say which is current. `default` is the
right choice and not an arbitrary one: it is the profile this tool writes the tuned settings into, and
the name every other part of the rig means by "the agent profile". Activation is by `id`, not name
(`/{profile_id}/activate`, "pointer only"), and it is done only when nothing is active — the same rule
`canvas-llm-profiles` uses for the LLM pointer, so re-running never overrides a human's choice in the
GUI.

    python3 .agentprofileactive.py            check the anchor, change nothing
    python3 .agentprofileactive.py --apply    write, .bak-agentprofileactive beside the file changed
"""
import ast
import os
import sys

SLUG = "agentprofileactive"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "devtools-stacks", "host-scripts", "canvas-agent-profiles")
APPLY = "--apply" in sys.argv[1:]
GUARD = "/activate"

OLD = '''    print("  the profile is chosen in the GUI when a conversation is created; currently active: %s"
          % (req(BASE + "/agent-profiles").get("active_agent_profile_id") or "?")[:8])
    return rc
'''

NEW = '''    # The pointer, and why it is set here. The canvas writes `active_agent_profile_id` only in its
    # lazy seed, which runs only if `GET /api/agent-profiles` finds the store empty — and after the
    # loop above it never is. So on a fresh host the field stays empty, and `review-server`'s dispatch
    # reads it straight into a create that answers `422 uuid_parsing … found 0`.
    #
    # Only when nothing is active: in the GUI this is a person's choice, and a configuration run has no
    # business overruling it. `default` is the profile whose tuning this tool exists to write.
    listed = req(BASE + "/agent-profiles")
    active = listed.get("active_agent_profile_id") or ""
    if not active:
        by_name = {p.get("name"): p.get("id") for p in (listed.get("profiles") or [])}
        want = by_name.get("default") or next(iter(by_name.values()), "")
        if want:
            try:
                req(BASE + "/agent-profiles/%s/activate" % want, "POST", {})
                active = want
                print("  [->] nothing was active: activated `default` (%s) — without this the panel"
                      " dispatches an empty agent_profile_id and the create is refused" % str(want)[:8])
            except Exception as error:                             # noqa: BLE001
                print("  [!!] could not activate a profile: %s" % str(error)[:80])
                rc = 1
        else:
            print("  [!!] no agent profile to activate")
            rc = 1
    print("  the profile is chosen in the GUI when a conversation is created; currently active: %s"
          % (active or "?")[:8])
    return rc
'''


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    if GUARD in before:
        print("  canvas-agent-profiles: already patched (%r present) — skipped" % GUARD)
        return 0
    if before.count(OLD) != 1:
        print("  [!!] anchor appears %d times, expected 1" % before.count(OLD))
        return 1
    line = before[:before.index(OLD)].count("\n") + 1
    text = before.replace(OLD, NEW, 1)
    print("  canvas-agent-profiles: line %d, %d -> %d lines" % (line, OLD.count("\n"),
                                                                NEW.count("\n")))
    ast.parse(text)
    print("       ast.parse ok")
    if not APPLY:
        print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
        return 0
    bak = TARGET + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(before)
            fh.flush()
            os.fsync(fh.fileno())
    tmp = TARGET + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, TARGET)
    print("       [ -> ] written, canvas-agent-profiles.bak-%s kept" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
