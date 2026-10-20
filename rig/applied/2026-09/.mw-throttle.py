# -*- coding: utf-8 -*-
"""A rate limit is not a dead model, and this tool was one sweep away from pruning on one.

The first run measured 82 links and called 32 of them problems - almost all `litellm.RateLimitError`, which
is what a spent free allowance looks like at any hour of the day. `prune_dead` excludes `slow` and nothing
else, so two sweeps in a row during a busy hour would have removed working routes from the chains.

This is the fault `model-refusals` already had: it denied `nemotron-3-ultra`, the only working head at the
time, on ninety rate-limited failures. The rule that came out of it applies here too - **429 is data about
an allowance, not about a model**. So a failure now has three kinds:

    failing     a real refusal: a 4xx that is not 429, a 5xx, a bad response
    throttled   429 / RateLimitError - listed separately, never pruned, never a "problem"
    slow        a timeout - listed, never pruned

Only `failing` reaches `problems`, and only `failing` can be pruned.
"""
import ast
import io

PATH = "/mnt/mega/free-llm/devtools-stacks/litellm/model-watch"
text = io.open(PATH, encoding="utf-8").read().replace("\r\n", "\n")

if "def kind_of(" in text:
    print("  the three kinds are already there")
    raise SystemExit(0)

HELPER = '''def kind_of(error):
    """failing | throttled | slow - the three ways a call can fail, which mean different things.

    429 is the most common and the least interesting: a free allowance is spent and will be back. Treating
    it as death is how a chain loses a working route during a busy hour.
    """
    lowered = (error or "").lower()
    if "429" in lowered or "ratelimit" in lowered.replace(" ", "") or "rate limit" in lowered:
        return "throttled"
    if "timed out" in lowered or "timeout" in lowered:
        return "slow"
    return "failing"


def budgets():'''
text = text.replace("def budgets():", HELPER, 1)

OLD = '''        if not answer["ok"]:
            problems.append("`%s` did not answer: %s" % (alias, answer["error"][:80]))
            lines.append("  %-10s FAILED %s" % (alias, answer["error"][:60]))
            verdicts[alias] = {"ok": False, "error": answer["error"][:120],
                               "latency": int(answer["s"] * 1000)}
            lanes[alias] = {"ok": False, "primary": primary, "error": answer["error"][:120],
                            "seconds": answer["s"]}
            continue'''
NEW = '''        if not answer["ok"]:
            kind = kind_of(answer.get("error"))
            if kind == "throttled":
                throttled.append("`%s` is rate-limited right now" % alias)
            elif kind == "slow":
                slow.append("`%s` timed out" % alias)
            else:
                problems.append("`%s` did not answer: %s" % (alias, answer["error"][:80]))
            lines.append("  %-10s %-9s %s" % (alias, kind.upper(), answer["error"][:56]))
            # `slow` in a verdict means "do not prune this": prune_dead and the planner both read it, and a
            # throttled link is exactly as unsafe to remove as a slow one.
            verdicts[alias] = {"ok": False, "error": answer["error"][:120], "kind": kind,
                               "slow": kind != "failing", "latency": int(answer["s"] * 1000)}
            lanes[alias] = {"ok": False, "kind": kind, "primary": primary,
                            "error": answer["error"][:120], "seconds": answer["s"]}
            continue'''
assert OLD in text, "the lane failure branch is not as expected"
text = text.replace(OLD, NEW, 1)

text = text.replace("    problems, lines, lanes = [], [], {}",
                    "    problems, lines, lanes = [], [], {}\n    throttled, slow = [], []", 1)

OLD = '''            error = answer.get("error", "")
            slow = "timed out" in error.lower() or "timeout" in error.lower()
            deep_lines.append("  %-22s %s %s" % (alias, "slow" if slow else "FAILED", error[:50]))
            verdicts[alias] = {"ok": False, "slow": slow, "error": error[:120],
                               "latency": int(answer["s"] * 1000)}
            if not slow:
                deep_problems.append("`%s` is not answering: %s" % (alias, error[:70]))'''
NEW = '''            error = answer.get("error", "")
            kind = kind_of(error)
            deep_lines.append("  %-22s %-9s %s" % (alias, kind, error[:50]))
            verdicts[alias] = {"ok": False, "kind": kind, "slow": kind != "failing",
                               "error": error[:120], "latency": int(answer["s"] * 1000)}
            if kind == "failing":
                deep_problems.append("`%s` is not answering: %s" % (alias, error[:70]))
            elif kind == "throttled":
                throttled.append("`%s` is rate-limited" % alias)
            else:
                slow.append("`%s` timed out" % alias)'''
assert OLD in text, "the deep sweep failure branch is not as expected"
text = text.replace(OLD, NEW, 1)

OLD = '''        print("  %d link(s) checked, %d with a problem" % (len(deep_lines), len(deep_problems)))'''
NEW = '''        print("  %d link(s) checked: %d failing, %d rate-limited, %d slow"
              % (len(deep_lines), len(deep_problems),
                 sum(1 for line in deep_lines if "throttled" in line),
                 sum(1 for line in deep_lines if " slow " in line)))'''
assert OLD in text, "the deep counter is not as expected"
text = text.replace(OLD, NEW, 1)

text = text.replace("def write_report(problems, money, lanes, deep, pruned, always):",
                    "def write_report(problems, money, lanes, deep, pruned, always, throttled=(), slow=()):",
                    1)

OLD = '''        "problems": problems,
        "money": money,'''
NEW = '''        "problems": problems,
        # Separate lists on purpose: a spent allowance and a dead model both stop work, but only one of them
        # is worth waking somebody for, and only one means the chain has to change.
        "throttled": list(throttled),
        "slow": list(slow),
        "money": money,'''
assert OLD in text, "the report body is not as expected"
text = text.replace(OLD, NEW, 1)

OLD = '''    print("  report: %s (%d problem(s), %d spend note(s))" % (REPORT, len(problems), len(money)))'''
NEW = '''    print("  report: %s (%d problem(s), %d rate-limited, %d slow, %d spend note(s))"
          % (REPORT, len(problems), len(report["throttled"]), len(report["slow"]), len(money)))'''
assert OLD in text, "the report print is not as expected"
text = text.replace(OLD, NEW, 1)

text = text.replace("    write_report(problems, money, lanes, due, pruned, args.always)",
                    "    write_report(problems, money, lanes, due, pruned, args.always, throttled, slow)", 1)

ast.parse(text)
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  a rate limit is its own state now: listed, never pruned, never a problem")
