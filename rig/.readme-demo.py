# -*- coding: utf-8 -*-
"""Write down the two things a reader of this folder now needs: the panel, and demos on demand."""
import io

PATH = "/opt/data/cloud/mega/Domains/free-llm/devtools-stacks/README.md"
text = io.open(PATH, encoding="utf-8").read()

OLD_ROW = "| `host-scripts/` | shadow-git, env-backup, oh-apply-config, oh-verify-infra, sk-run |"
NEW_ROW = ("| `host-scripts/` | the devtools host's scripts: shadow-git, env-backup, oh-apply-config,\n"
           "  oh-verify-infra, review-server (the review panel **and** the dashboard) |\n"
           "| `app-host-scripts/` | the application host's scripts: sk-run, sk-mem, sk-worktree,\n"
           "  sk-traefik-route.py. Copied by `sk-backup-copies` **there** - they used to land in\n"
           "  `host-scripts/`, which left a stale second copy of sk-run under the wrong name |")

ADDED = """

## Demos on demand

A demo is not a stack somebody remembers to remove. `sk-run` raises one from any directory inside any
project and takes it down again, and the project's files are never touched:

```
sk-run new-app pie-demo static components/pie-js/build    # http://pie-demo.now
sk-run remove-app pie-demo                                # gone, sources untouched
```

`static` serves the directory with nginx; `php` runs `php -S` in it. The third argument is what makes this
generic - before it, a demo that lived in a subdirectory needed a hand-written compose file, and one of those
sat routed and forgotten. Nothing project-specific belongs in the panel's top bar for the same reason.

## The panel

`review-server` on the devtools host serves both halves at `:8099`:

* `/` - review the changes of a branch: state measured from git (live / merged / branch gone), a file tree,
  unified or before/after diff, comments that anchor to a side of a diff, and one send into the task;
* `/dash` - the rig itself: health of every source the page reads, rooms with links into the canvas and into
  their Telegram topic, tasks per project, the model queues (the seven tiers we live on, the rest behind a
  toggle), the limits (subscription purse, OpenRouter balance and free band, our own ceilings), failures by
  reason, and spend.

Both pages share one language switch (uk/en) and one top bar. The dashboard reads the canvas API and the
gateway live, and takes usage from a snapshot the gateway writes for itself (`model-usage-json`, carried over
every fifteen minutes by `litellm-usage-push`) - the spend log is a database bound to localhost there, and
`/spend/logs` needs the master key, which does not leave that host.
"""

if "Demos on demand" in text:
    raise SystemExit("  already documented")
if OLD_ROW not in text:
    raise SystemExit("  [!!] the host-scripts row is not what this patch expects")

text = text.replace(OLD_ROW, NEW_ROW, 1).rstrip() + ADDED
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  README: demos on demand, the panel, and which folder belongs to which host")
