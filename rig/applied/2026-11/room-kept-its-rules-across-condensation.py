#!/usr/bin/env python3
"""Did a finished room still have its scoped rules after it condensed?

The acceptance probe for `rig-canvas-47`. `activated_knowledge_skills` and
`activated_path_rules` are lists of what was loaded once; they say nothing about
whether the model can still see the rule. This reads a room's own persisted event
log and answers the question that matters, from the room's bytes:

  1. which events carried `extended_content` - the only channel a keyword skill's
     or a path rule's body ever reaches the LLM through;
  2. which events each `Condensation` actually forgot;
  3. whether any of the bodies from (1) were in (2) - and whether a trace of them
     survived into any summary.

Why (3) can only come out one way for a path rule: the condenser renders every
forgotten event with `str(fe)` (`LLMSummarizingCondenser._generate_condensation`),
and `ObservationEvent.__str__` builds its preview from `observation.to_llm_content`
alone, so `extended_content` is not in the string at all. A keyword skill on a
`MessageEvent` fares better - its body does reach the summariser, but truncated to
`N_CHAR_PREVIEW` (500 chars on `openhands-sdk 1.46.0`).

Run inside the canvas container, which is where the conversation stores live:

    docker exec agent-canvas python3 rig/room-kept-its-rules-across-condensation.py \\
        /home/openhands/.openhands/agent-canvas/conversations/<cid>

Read-only. Makes no LLM call, creates nothing, changes nothing.
"""

import json
import os
import sys


def load(d):
    out = []
    for f in sorted(os.listdir(d)):
        if not f.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                out.append((f, json.load(fh)))
        except (OSError, ValueError) as e:
            print("  [skip] %s: %s" % (f, e))
    return out


def main():
    if len(sys.argv) < 2:
        raise SystemExit("usage: %s <room-dir>" % os.path.basename(sys.argv[0]))
    room = sys.argv[1].rstrip("/")
    evs = load(os.path.join(room, "events"))

    with open(os.path.join(room, "base_state.json"), encoding="utf-8") as fh:
        st = json.load(fh)

    print("room     : %s" % os.path.basename(room))
    print("events   : %d" % len(evs))
    print("workdir  : %s" % ((st.get("workspace") or {}).get("working_dir")))
    print("path rules activated : %s" % (st.get("activated_path_rules") or []))
    print("skills activated     : %d" % len(st.get("activated_knowledge_skills") or []))
    cond = (st.get("agent") or {}).get("condenser") or {}
    print("condenser: %s" % {k: cond.get(k) for k in
                             ("max_size", "max_tokens", "keep_first",
                              "minimum_progress")})

    bodies = []
    for i, (_f, e) in enumerate(evs):
        if not e.get("extended_content"):
            continue
        txt = "".join(c.get("text", "") for c in e["extended_content"]
                      if isinstance(c, dict))
        bodies.append((i, e.get("kind"), e.get("id"), txt))

    print("\n-- events carrying rule / skill bodies --")
    for i, kind, _eid, txt in bodies:
        print("  idx=%-4d %-18s %7d chars  %s"
              % (i, kind, len(txt), txt[:80].replace("\n", " ")))
    if not bodies:
        print("  (none - no scoped rule or keyword skill ever fired in this room)")

    forgotten = set()
    summaries = []
    print("\n-- condensations --")
    ncond = 0
    for i, (_f, e) in enumerate(evs):
        if e.get("kind") not in ("Condensation", "CondensationRequest"):
            continue
        ncond += 1
        fids = e.get("forgotten_event_ids") or []
        forgotten |= set(fids)
        if e.get("summary"):
            summaries.append(e["summary"])
        print("  idx=%-4d %-20s keep_from=%-5s forgot=%-4d summary=%d chars"
              % (i, e.get("kind"), e.get("summary_offset"), len(fids),
                 len(e.get("summary") or "")))
    if not ncond:
        print("  (none - this room never crossed a condensation boundary)")

    print("\n-- verdict --")
    blob = "\n".join(summaries)
    failed = False
    for i, kind, eid, txt in bodies:
        if eid not in forgotten:
            print("  idx=%-4d %-18s KEPT in the view" % (i, kind))
            continue
        probes = [w for w in txt.split() if len(w) > 12][:12]
        hits = sum(1 for w in probes if w in blob)
        failed = True
        print("  idx=%-4d %-18s FORGOTTEN - %d chars gone; %d/%d distinctive "
              "tokens survived into a summary" % (i, kind, len(txt), hits,
                                                  len(probes)))
    if bodies and not failed:
        print("  every rule body this room loaded is still in its view.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
