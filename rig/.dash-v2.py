# -*- coding: utf-8 -*-
"""The dashboard, second pass: universal, bilingual, with health, history, failures and cost per task.

Four things the owner asked for, in one pass because they touch the same page:

* **universal**: the top bar carries only what free-llm itself installs and configures - the canvas and
  code-server. `pie-demo` is gone from it: a demo of one project is not a rig tool, and a panel that links to
  it stops being usable on a rig where that project does not exist.
* **bilingual everywhere**: the dashboard had Ukrainian strings baked into its markup, so the review panel's
  language switch decided nothing here. Both pages now read the same `reviewLang` key, and the switch sits in
  the shared top bar.
* **health**, so the page says whether its own sources answer: the canvas, the gateway (and its database),
  how old the usage snapshot and the config mirror are, how many project trees were found.
* **history, failures by reason, cost per task**: a day of calls and failures as a sparkline; failures split
  by `error_class` from the spend log with the tokens each kind threw away (that is what turns "561 failures"
  into a decision); and the token cost of a task summed over every room that carried its tag.

The limits block also becomes generic: the snapshot now hands over a **list** of limits, so a lane we start
paying for shows up without touching this page.
"""
import io
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"
PAGE = sys.argv[2] if len(sys.argv) > 2 else "dash-page.html"

text = io.open(PATH, encoding="utf-8").read()
page = io.open(PAGE, encoding="utf-8").read()

if '"""' in page:
    raise SystemExit("  [!!] the page contains a triple quote and cannot go into a raw string")

start = text.index('PAGE_DASH = r"""')
end = text.index('"""', start + len('PAGE_DASH = r"""'))
text = text[:start] + 'PAGE_DASH = r"""' + page + text[end:]

# The review page's own top bar loses the project-specific link too.
text = text.replace('<a class=out href="http://pie-demo.now" target="_blank">pie-demo</a>', "", 1)

# The health endpoint: what this page reads, and whether it answers.
HEALTH = '''

def dash_health():
    """Does every source this page depends on answer, and how fresh is what it cannot ask live.

    A dashboard that cannot say "the gateway is not answering" reports zeros as if they were facts.
    """
    def produce():
        out = {"canvas": {"ok": False, "error": ""}, "gateway": {"ok": False, "error": "", "db": ""},
               "snapshot_minutes": None, "mirror_minutes": None, "projects": 0}
        try:
            canvas("/api/conversations/search?limit=1", timeout=15)
            out["canvas"]["ok"] = True
        except Exception as error:                                # noqa: BLE001
            out["canvas"]["error"] = str(error)[:60]
        try:
            ready = fetch(LITELLM + "/health/readiness", litellm_key(), timeout=15)
            out["gateway"]["ok"] = str(ready.get("status")) == "healthy"
            out["gateway"]["db"] = str(ready.get("db") or "")
        except Exception as error:                                # noqa: BLE001
            out["gateway"]["error"] = str(error)[:60]
        for key, name in (("snapshot_minutes", "usage.json"), ("mirror_minutes", "config.yaml")):
            try:
                out[key] = (time.time() - os.path.getmtime(os.path.join(MIRROR, name))) / 60.0
            except OSError:
                out[key] = None
        out["projects"] = len(dash_tasks())
        return out
    return cached("dash_health", 30, produce)

'''
text = text.replace("\n\nPAGE_DASH = r\"\"\"", HEALTH + "\nPAGE_DASH = r\"\"\"", 1)

OLD_ROUTES = '''            producers = {"rooms": dash_rooms, "tasks": dash_tasks, "queues": dash_queues,
                         "policy": dash_policy, "usage": dash_usage, "groups": dash_groups}'''
NEW_ROUTES = '''            producers = {"rooms": dash_rooms, "tasks": dash_tasks, "queues": dash_queues,
                         "policy": dash_policy, "usage": dash_usage, "groups": dash_groups,
                         "health": dash_health}'''
if OLD_ROUTES not in text:
    raise SystemExit("  [!!] the dashboard routes are not what this patch expects")
text = text.replace(OLD_ROUTES, NEW_ROUTES, 1)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  dashboard page replaced, health endpoint added (%d lines)" % len(text.splitlines()))
