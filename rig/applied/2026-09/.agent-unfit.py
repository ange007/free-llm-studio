# -*- coding: utf-8 -*-
"""Some models pass every probe and still cannot do the work. Write that down where the guard can read it.

`mistral/codestral-2508` answers a 25k-token request with a real tool call in 1.4 s - a perfect score on
everything `model-guard` can measure - and then abandons a task in two to seven minutes. Three rooms proved
it today: 4 min, 7 min (it read four READMEs and asked for a path), 5 min (one edit, then it stopped at a
denied command). A single call cannot show that; a hundred-step loop can, and nothing we can afford to run
every twenty minutes will.

So the knowledge goes into the policy as `agent_unfit` - substrings of model ids that must not lead a lane
the **rooms** use, even when they measure fine. The guard keeps reporting such a lane honestly (it does
answer), it simply stops recommending it, and `canvas-lane-follow` moves the profiles to a lane that both
answers and sustains.

This is deliberately a list of measured names, not a rule: every entry needs a reason and a date next to it,
and if a model improves the entry comes out and the rooms decide again.
"""
import ast
import io

POLICY = "/etc/litellm/providers.yaml"
GUARD = "/usr/local/bin/model-guard"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- the policy carries the list
text = io.open(POLICY, encoding="utf-8").read()
BLOCK = ("""
# Models that answer a probe well and cannot carry an agent loop. Not a quality judgement - a measurement of
# what happens over a hundred steps, which no probe we can afford will ever see. Each entry: why, and when.
agent_unfit:
  # 2026-09-07: three rooms on it ended in 4, 5 and 7 minutes with the task file untouched, while its probe
  # score was perfect (1.4 s, real tool call, 25k tokens). It is a completion model; a room is not completion.
  codestral: "gives up on a task within minutes (2026-09-07, three rooms)"
  # 2026-09-04, and again on 2026-09-07 through the bridge's rescue lane: answers 200 with tokens that are
  # not text, so every counter reads it as a success.
  nemotron-3-nano-omni: "answers with non-text tokens (2026-09-04, 2026-09-07)"
""")
if "agent_unfit:" in text:
    print("  the policy already lists the unfit")
else:
    marker = "\npin_head:"
    assert marker in text, "no pin_head section to anchor to"
    text = text.replace(marker, BLOCK + marker, 1)
    io.open(POLICY + ".bak-unfit", "w", encoding="utf-8").write(
        io.open(POLICY, encoding="utf-8").read())
    io.open(POLICY, "w", encoding="utf-8", newline="\n").write(text)
    import yaml
    data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read())
    print("  policy: agent_unfit = %s" % list((data.get("agent_unfit") or {})))

# ---------------------------------------------------------------- the guard honours it
text = lf(io.open(GUARD, encoding="utf-8").read())
HELPER = lf('''
def unfit():
    """Model ids that must not lead a lane the rooms use, from `agent_unfit` in the policy."""
    try:
        import yaml
        data = yaml.safe_load(io.open(POLICY, encoding="utf-8").read()) or {}
        return list((data.get("agent_unfit") or {}).keys())
    except Exception:                                             # noqa: BLE001 - then nothing is excluded
        return []


''')
OLD = lf('''def best_lane(rows):
    best = ""
    for lane in LANES:
        row = rows.get(lane) or {}
        if row.get("verdict") == "ok" and (not best or row["seconds"] < rows[best]["seconds"]):
            best = lane
    if not best:
        slow = [lane for lane in LANES if (rows.get(lane) or {}).get("verdict") == "slow"]
        best = min(slow, key=lambda lane: rows[lane]["seconds"]) if slow else ""
    return best''')
NEW = lf('''def best_lane(rows):
    """The lane to send rooms to: fastest that answers **and** is not led by a model measured to give up.

    A lane whose head is in `agent_unfit` still gets reported as it measured - it does answer - it just stops
    being recommended, because what a room needs is a hundred steps and not one.
    """
    barred = unfit()
    def fit(lane):
        served = str((rows.get(lane) or {}).get("served") or "")
        return not any(name in served for name in barred)

    for want in ("ok", "slow"):
        pool = [lane for lane in LANES
                if (rows.get(lane) or {}).get("verdict") == want and fit(lane)]
        if pool:
            return min(pool, key=lambda lane: rows[lane]["seconds"])
    # Everything that answers is unfit for a room: say so by naming the fastest anyway - a slow room beats
    # no room, and the dashboard shows which model it is.
    for want in ("ok", "slow"):
        pool = [lane for lane in LANES if (rows.get(lane) or {}).get("verdict") == want]
        if pool:
            return min(pool, key=lambda lane: rows[lane]["seconds"])
    return ""''')
if "def unfit(" not in text:
    assert OLD in text, "best_lane is not as expected"
    text = text.replace(OLD, HELPER.lstrip("\n") + NEW, 1)
    ast.parse(text)
    io.open(GUARD, "w", encoding="utf-8", newline="\n").write(text)
    print("  the guard stops recommending a lane led by an unfit model")
else:
    print("  the guard already honours it")
