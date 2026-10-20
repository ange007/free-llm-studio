# -*- coding: utf-8 -*-
"""Two first-run defects, both of which turn a working gateway into a broken one.

**`model-plan` emptied a working config.** On the second install the config already existed, so the planner
ran - and on a host with no ratings, no measured latency and no tool-call rates, every tier reports "0 models
pass the conditions". It then wrote that: a `model_list` with nothing in it. Every request answered
`Invalid model`, including the ones that had worked five minutes earlier. A planner that cannot plan must
leave the config alone; it now refuses to write when it has planned nothing, and says so.

**`workstation-key` needs a database.** Virtual keys live in LiteLLM's Postgres, so on an install without
`--with-db` the tool gets a `500` and the installer printed a traceback in the middle of an otherwise
successful run. The installer now explains instead: with no spend log there are no virtual keys, and the
master key is the only key - which is fine on a host you own and wrong to hand to a laptop.
"""
import ast
import io

PLAN = "/usr/local/bin/model-plan"
INSTALL = "/mnt/mega/free-llm/install.sh"

# ---------------------------------------------------------------- the planner refuses to empty the config
text = io.open(PLAN, encoding="utf-8").read()
OLD = '''    cfg["model_list"] = entries
    cfg.setdefault("router_settings", {})["fallbacks"] = fallbacks'''
NEW = '''    # A planner that planned nothing must not write. On a host with no measurements every tier reports
    # "0 models pass the conditions", and writing that emptied a working config: every request answered
    # `Invalid model`. If nothing was planned for any alias, the existing config is better than ours.
    planned = [alias for alias, picked in plan.items() if picked]
    if not planned:
        print("Nothing was planned for any tier: no ratings, no measurements, or every candidate is denied.")
        print("The config is left exactly as it was. `model-bootstrap` writes a starter one from what the")
        print("providers claim; `model-guard` then measures the lanes and this tool takes over.")
        return 1

    cfg["model_list"] = entries
    cfg.setdefault("router_settings", {})["fallbacks"] = fallbacks'''
if "A planner that planned nothing must not write" in text:
    print("  the planner already refuses")
else:
    assert OLD in text, "the write step is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(PLAN + ".bak-empty", "w", encoding="utf-8").write(io.open(PLAN, encoding="utf-8").read())
    io.open(PLAN, "w", encoding="utf-8", newline="\n").write(text)
    print("  model-plan refuses to write an empty config")

# ---------------------------------------------------------------- the installer explains the key
text = io.open(INSTALL, encoding="utf-8").read()
OLD = '''step "a key for your agents"
if [ -x "$PREFIX/bin/workstation-key" ]; then
    "$PREFIX/bin/workstation-key" 2>&1 | sed 's/^/   /'
else
    note "workstation-key is not in the tree; use the master key only on this host"
fi'''
NEW = '''step "a key for your agents"
if [ "$WITH_DB" != "1" ]; then
    # Virtual keys are rows in LiteLLM's database. Without it there is one key - the master key - and it
    # opens everything, which is why it must not travel to a laptop.
    note "no spend-log database, so there are no per-agent keys yet."
    note "the master key in $ETC/.env works from this host; run install.sh --with-db to get keys you can"
    note "hand out (free lanes only, its own ceiling, revocable)."
elif [ -x "$PREFIX/bin/workstation-key" ]; then
    "$PREFIX/bin/workstation-key" 2>&1 | sed 's/^/   /'
else
    note "workstation-key is not in the tree; use the master key only on this host"
fi'''
if "Virtual keys are rows in LiteLLM" in text:
    print("  the installer already explains it")
else:
    assert OLD in text, "the key step is not as expected"
    text = text.replace(OLD, NEW, 1)
    io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text)
    print("  the installer explains why there is no workstation key without a database")
