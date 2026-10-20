# -*- coding: utf-8 -*-
"""The watchdog was eating the quota it guards. Make it read the traffic first and ask only when blind.

Measured tonight: `code` and `review` answered `HTTP 429` right after a run of 25k-token probes, while
`reasoning` - the lane the rooms were on - had frozen. NIM's allowance is shared across every model we reach
through it, so four probes of 25 000 tokens every twenty minutes are not a measurement of the lanes, they are
a competitor to the rooms for the same allowance. 72 probes a day is 1.8M tokens spent on watching.

Three changes, in the order of how much they save:

1. **Read the spend log before asking anything.** If the lane's head answered real requests in the last forty
   minutes, it demonstrably works - better evidence than a synthetic probe, and free. The row then says so:
   `detail: "7 live calls"`, and the dashboard shows where the verdict came from.
2. **A scheduled probe is smaller.** The 25k size exists to catch a model that answers a small question and
   dies on a real one; it is worth paying for once a day, in the full sweep, not every twenty minutes. The
   rotation asks 8k - still a real request with tools, a third of the cost.
3. **Less often.** Twenty minutes was picked without a number behind it; forty-five is the same coverage of
   four lanes in three hours, and a bad answer still escalates to a full sweep immediately.

Together: about 0.3M tokens a day instead of 1.9M, and during working hours nearly nothing, because the rooms
themselves are the evidence.
"""
import ast
import io

TOOL = "/usr/local/bin/model-guard"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(TOOL, encoding="utf-8").read())

# ---- 1. the probe takes a size, and the rotation asks for a smaller one
OLD = lf('''def probe(lane, token):
    """(verdict, seconds, served model, detail). Verdicts: ok, slow, prose, garbage, dead."""
    body = json.dumps({''')
NEW = lf('''def probe(lane, token, size=None):
    """(verdict, seconds, served model, detail). Verdicts: ok, slow, prose, garbage, dead.

    `size` is the prompt in tokens. The full sweep asks at agent size (25k, the whole point of this tool);
    a scheduled rotation asks smaller, because the sweep already covers the "dies on a real request" case
    once a day and the probes themselves compete with the rooms for the same provider allowance.
    """
    size = size or PROBE_TOKENS
    body = json.dumps({''')
if "`size` is the prompt in tokens" not in text:
    assert OLD in text, "probe() is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''        "messages": [{"role": "user", "content": FILLER * max(1, (PROBE_TOKENS * 4) // len(FILLER))''')
NEW = lf('''        "messages": [{"role": "user", "content": FILLER * max(1, (size * 4) // len(FILLER))''')
if "(size * 4)" not in text:
    assert OLD in text, "the filler line is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''PROBE_TOKENS = 25000''')
NEW = lf('''PROBE_TOKENS = 25000
# What a scheduled pass asks. The big size is for the daily sweep; asking it every twenty minutes made the
# watchdog a competitor to the rooms for the same NIM allowance, and produced the 429s it then reported.
ROTATE_TOKENS = 8000
# How long a real answer counts as proof that a lane works. Long enough to cover the gap between rooms'
# steps, short enough that a lane which died ten minutes ago still gets asked.
LIVE_MINUTES = 40''')
if "ROTATE_TOKENS" not in text:
    assert OLD in text, "PROBE_TOKENS is not where expected"
    text = text.replace(OLD, NEW, 1)

# ---- 2. the spend log is the first source
HELPER = lf('''
def live_traffic(lane):
    """Real calls on this lane in the last `LIVE_MINUTES`: (successes, failures, avg seconds, served).

    Free, and better evidence than a probe: a lane carrying a room's steps is answering by definition. The
    query is the same table `model-usage-json` reads.
    """
    sql = (\'SELECT count(*) FILTER (WHERE status = \\\'success\\\'), \'
           \'count(*) FILTER (WHERE status <> \\\'success\\\'), \'
           \'coalesce(round(avg(EXTRACT(EPOCH FROM ("endTime" - "startTime")))::numeric, 1), 0), \'
           \'coalesce(max(model), \\\'\\\') \'
           \'FROM "LiteLLM_SpendLogs" \'
           \'WHERE coalesce(nullif(model_group,\\\'\\\'), model) = \\\'%s\\\' \'
           \'AND "startTime" > (now() AT TIME ZONE \\\'UTC\\\') - interval \\\'%d minutes\\\'\'
           % (lane.replace("\\'", ""), LIVE_MINUTES))
    try:
        result = subprocess.run(
            ["su", "-", "postgres", "-c",
             "psql -d litellm -P pager=off -A -F'|' -t -c \\"%s\\"" % sql.replace(\'"\', \'\\\\"\')],
            capture_output=True, text=True, timeout=120)
        parts = [p.strip() for p in (result.stdout or "").strip().split("|")]
        if len(parts) == 4 and parts[0].isdigit():
            return int(parts[0]), int(parts[1]), float(parts[2] or 0), parts[3]
    except Exception:                                             # noqa: BLE001 - then we simply ask instead
        pass
    return 0, 0, 0.0, ""

''')
if "def live_traffic(" not in text:
    text = text.replace(lf("\ndef rotate(state, token):"), HELPER + lf("\ndef rotate(state, token):"), 1)

OLD = lf('''    index = int(state.get("rotate") or 0) % len(LANES)
    lane = LANES[index]
    state["rotate"] = (index + 1) % len(LANES)
    verdict, took, served, detail = probe(lane, token)''')
NEW = lf('''    index = int(state.get("rotate") or 0) % len(LANES)
    lane = LANES[index]
    state["rotate"] = (index + 1) % len(LANES)

    # Evidence before questions: a lane that just carried real work does not need a synthetic request.
    good, bad, avg, served = live_traffic(lane)
    if good >= 2 and good > bad:
        rows = dict(state.get("lanes") or {})
        rows[lane] = {"verdict": "ok", "seconds": round(avg, 1), "checked": int(time.time()),
                      "served": served or served_now(lane), "detail": "%d live calls, %d failed" % (good, bad),
                      "evidence": "traffic"}
        say("== %s: %d real calls in the last %d min (%d failed) - no probe needed"
            % (lane, good, LIVE_MINUTES, bad))
        return rows, lane

    verdict, took, served, detail = probe(lane, token, ROTATE_TOKENS)''')
if "Evidence before questions" not in text:
    assert OLD in text, "rotate() is not as expected"
    text = text.replace(OLD, NEW, 1)

OLD = lf('''    rows[lane] = {"verdict": verdict, "seconds": round(took, 1), "checked": int(time.time()),
                  "served": served or served_now(lane), "detail": detail}
    return rows, lane''')
NEW = lf('''    rows[lane] = {"verdict": verdict, "seconds": round(took, 1), "checked": int(time.time()),
                  "served": served or served_now(lane), "detail": detail,
                  "evidence": "probe %dk" % (ROTATE_TOKENS // 1000)}
    return rows, lane''')
if '"evidence": "probe' not in text:
    assert OLD in text, "the rotation row is not as expected"
    text = text.replace(OLD, NEW, 1)

# ---- 3. and the full sweep says which size it used
OLD = lf('''    say("== the agent lanes, asked a %dk-token question with tools" % (PROBE_TOKENS // 1000))''')
NEW = lf('''    say("== the agent lanes, asked a %dk-token question with tools (the full size, once a day)"
        % (PROBE_TOKENS // 1000))''')
if "the full size, once a day" not in text:
    assert OLD in text, "the sweep banner moved"
    text = text.replace(OLD, NEW, 1)

if "import subprocess" not in text:
    raise SystemExit("  [!!] subprocess is not imported - the query cannot run")

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the guard reads the traffic first, asks 8k when it must, and 25k once a day")
