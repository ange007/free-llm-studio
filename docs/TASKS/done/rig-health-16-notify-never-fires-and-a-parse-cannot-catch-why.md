---
id: rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why
project: free-llm
source: measurement
severity: major
evidence:
  - "self-audit, 2026-09-10: `rig-health.service` on the gateway throws `NameError: name 'urllib' is not defined` at module load - `_install_user_agent()` is called at line 27, and `import urllib.request` exists only indented inside a function at line 68, never at module scope"
  - "introduced by `rig/user-agent-everywhere.py` on 2026-09-08 15:00 (`rig-health.bak-ua` sits beside the live file) - this predates tonight's work entirely and is not a regression from anything done during this session"
  - "`rig-health.service` is the **only** one of the gateway's fifteen `model-*`/`litellm-*`/`rig-*` units with no `OnFailure=rig-notify@%n.service` drop-in - every other one got this tonight or in an earlier pass; this one was missed, which is exactly why six days of failures reached nobody"
  - "`ast.parse`, the check every patch script in this rig runs before installing, cannot catch this class of bug: the file is syntactically valid Python, the `NameError` only fires at runtime when the module actually loads"
acceptance: "rig-health runs clean on its normal schedule, proven by a real service run rather than a syntax check; every gateway unit that can fail silently has an OnFailure notifier, proven by grepping for the drop-in across all fifteen rather than trusting a list; and the patch discipline this rig already uses gains a cheap way to catch a NameError before install, not only a syntax error"
generated_by: measurement
---

# A tool has been failing every day since 2026-09-08, and nothing said so

`rig-health` throws before it does anything: `_install_user_agent()` runs at import time and reaches for
`urllib.request`, which was only ever imported inside a function body a few lines below. Every invocation
since the patch that introduced this - six days - has crashed at the first line and never produced a
result, an error, or a notification. It is the one gateway unit missing the `OnFailure=rig-notify@%n.service`
drop-in every other tool got, which is the second half of why nobody noticed: even a unit that fails loudly
in its own journal is invisible if nothing forwards that failure anywhere a person reads.

## Why `ast.parse` was not enough

The patch discipline this rig already follows - write a script, `ast.parse` the result before installing -
catches a broken *syntax*. It cannot catch a broken *reference*: `urllib` is a perfectly valid name to a
parser, and only becomes an error when the interpreter actually tries to resolve it and finds nothing in
scope. That is exactly what happened here, and it is worth naming as a category rather than fixing once:
any future patch that moves an import into a narrower scope than the thing that uses it will pass every
check this rig currently runs and still crash on first load.

## What to do

1. Fix the immediate bug: move `import urllib.request` to module scope in `/usr/local/bin/rig-health`, or
   drop the errant top-level call to `_install_user_agent()` if it was never meant to run there - read
   `rig-health.bak-ua` to see what the patch intended before choosing.
2. Add the missing `OnFailure=rig-notify@%n.service` drop-in, matching the other fourteen units exactly.
3. Prove it with a real `systemctl start rig-health.service` and a real exit code, not a read of the
   source.
4. Consider a cheap second gate for every future patch script in this rig: `python3 -c "import <module>"`
   (or `python3 -m py_compile` is not enough either, since that also only checks syntax) actually
   **imports** the file after installing it, which would have caught this in seconds. Whether that becomes
   a standing step in the patch convention, or stays a one-off check for this fix, is worth deciding here
   rather than silently changing everyone's workflow.

## Why this is worth a task file rather than a quiet fix

It predates tonight's work and touches nothing anyone is relying on right now - which is exactly the
profile of a bug that survives another six days if it is fixed invisibly instead of named.

---

# Execution log, 2026-09-10

Patch script: `rig/.rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why.py`, carried
`scp` → `pct push 104` → `python3`. Both halves idempotent; re-run at the end confirms it.

## Before: the real exit code, not a read of the source

`systemctl start rig-health.service` on LXC 104, 15:19, with the timer's own last run at 06:10 the same
morning behaving identically:

```
START-RC=1
Job for rig-health.service failed because the control process exited with error code.
Result=exit-code
ExecMainStatus=1
ActiveState=failed
```

```
Starting rig-health.service - Перевірка стенду: дублікати маршрутів, неміряні ланки, платне на чолі...
Traceback (most recent call last):
  File "/usr/local/bin/rig-health", line 27, in <module>
    _install_user_agent()
    ~~~~~~~~~~~~~~~~~~~^^
  File "/usr/local/bin/rig-health", line 22, in _install_user_agent
    opener = urllib.request.build_opener()
             ^^^^^^
NameError: name 'urllib' is not defined. Did you forget to import 'urllib'?
rig-health.service: Main process exited, code=exited, status=1/FAILURE
rig-health.service: Failed with result 'exit-code'.
```

`OnFailure=` was empty, so this reached nobody. Six occurrences, one per day since 09-08.

## 1. The fix: the import moves, the call stays

`rig/user-agent-everywhere.py` inserts the helper **and** a module-scope call to it "after the last import
line, so `urllib` is bound and nothing runs before it" (its own comment, line 71). It finds that line with
`line.startswith(("import ", "from "))` - column 0 only. In `rig-health` the *only* `import urllib.request`
is indented inside `openrouter_balance()`, so the scan landed on `import sys` and the call went in above a
name nothing at module scope ever bound. Twenty-one of the twenty-two tools it patched do import `urllib`
at module scope; `rig-health` was the one that did not.

Both repairs the task offers would make the file load. They are not equivalent:

* **Dropping the top-level call** would make `rig-health` load and silently undo the patch. The whole
  mechanism is `urllib.request.install_opener()`, which is *process-global* - that is why the patch calls it
  once at module scope and why its docstring says "every `urlopen` in the process picks it up, including the
  ones inside helper functions nobody remembers". The helper it exists for here is exactly
  `openrouter_balance()`, which calls a provider API from behind a CDN. Its function-local
  `import urllib.request` re-binds the name locally but installs no opener, so removing the call restores
  the `403`-with-a-working-key the patch was written to fix - invisibly, since the tool would appear healthy.
* **Moving the import to module scope** keeps the patch doing what it was for. Chosen.

One inserted line, in the file's existing alphabetical import block:

```
--- /usr/local/bin/rig-health.bak-rig-health-16-notify-never-fires-and-a-parse-cannot-catch-why
+++ /usr/local/bin/rig-health
@@ -14,6 +14,7 @@
 import re
 import subprocess
 import sys
+import urllib.request
 
 # One identity for every outbound request in this process. `urllib` otherwise announces
```

The now-redundant local `import urllib.request` inside `openrouter_balance()` is left where it is: it is
harmless, and narrowing this patch to one line keeps the diff reviewable.

Assertions the script refused to proceed without: exactly one column-0 `_install_user_agent()`; exactly one
column-0 `import sys`; the anchor strictly above the call; the call neither duplicated nor lost; and
`len(out) == len(text) + len(WANT) + 1`, so nothing but the one line changed. `.bak-<slug>` beside the file,
`os.replace` after `fsync`.

## 2. The drop-in, copied rather than retyped

```
installed /etc/systemd/system/rig-health.service.d/50-notify-on-failure.conf
  (byte-identical to /etc/systemd/system/model-health.service.d/50-notify-on-failure.conf)
daemon-reload: ok
```

The script reads `model-health.service.d/50-notify-on-failure.conf` and writes those bytes, so "matches the
other fourteen" is a fact rather than a claim about what was typed. `cmp` against the template afterwards:
identical. Contents:

```
[Unit]
# A silent failure is not a failure anybody acts on. See rig-notify@.service.
OnFailure=rig-notify@%n.service
```

All fifteen units, resolved through `systemctl show -p OnFailure` rather than by grepping for a file - so a
drop-in that exists but does not take effect could not pass:

```
ok       litellm.service -> rig-notify@litellm.service.service
ok       litellm-snapshot.service -> rig-notify@litellm-snapshot.service.service
ok       litellm-unpin.service -> rig-notify@litellm-unpin.service.service
ok       model-autoroute-apply.service -> rig-notify@model-autoroute-apply.service.service
ok       model-autoroute-check.service -> rig-notify@model-autoroute-check.service.service
ok       model-bench-refresh.service -> rig-notify@model-bench-refresh.service.service
ok       model-daily-cap.service -> rig-notify@model-daily-cap.service.service
ok       model-guard.service -> rig-notify@model-guard.service.service
ok       model-guard-sweep.service -> rig-notify@model-guard-sweep.service.service
ok       model-health.service -> rig-notify@model-health.service.service
ok       model-prune.service -> rig-notify@model-prune.service.service
ok       model-repair.service -> rig-notify@model-repair.service.service
ok       model-refusals.service -> rig-notify@model-refusals.service.service
ok       model-widen.service -> rig-notify@model-widen.service.service
ok       rig-health.service -> rig-notify@rig-health.service.service
total=15 missing=0
```

(Two of the fourteen - `litellm-snapshot` and `model-bench-refresh` - carry the line inline in the unit
rather than in a drop-in. Left as they are: `systemctl show` proves the setting is live, which is what
matters, and rewriting two working units for tidiness is not this task.)

## 3. After: a real service run, and the first result in six days

`systemctl start rig-health.service`, 15:25:

```
START-RC=1
Result=exit-code
ExecMainStatus=1
ActiveState=failed
OnFailure=rig-notify@rig-health.service.service
```

**The exit code is still 1, and that is the tool working.** `rig-health`'s own docstring: *"Exit code is 1
when something needs a person, so it can also run from a timer."* Before, `1` was a `NameError` at line 27
and no output. Now `1` is a report with two findings in it:

```
=== the rig's state ===
  catalogue: 1126 models from 16 services
  tool-call measurements: 62
  code      openrouter/inclusionai/ling-3.0-flash-sante:free
  plan      gemini/gemini-3.1-flash-lite
  review    gemini/gemini-3.6-flash
  reasoning nvidia_nim/poolside/laguna-xs-2.1
  fast      mistral/codestral-2508
  bulk      nvidia_nim/nvidia/nemotron-3-super-120b-a12b
  OpenRouter credit: $-0.20 (price ceiling $None/1M)
  paused: cline_pass until None

=== needs attention ===
  [!] identical routes (LiteLLM balances between them instead of taking the newest): code x2, plan x2, reasoning x2, review x2
  [!] the OpenRouter credit is nearly spent: $-0.20
what to run: model-plan --apply --write --reprobe   (rebuild the chains)
             model-context-bench --tools-only <service:model>  (measure the call)
rig-health.service: Main process exited, code=exited, status=1/FAILURE
rig-health.service: Triggering OnFailure= dependencies.
```

The `OpenRouter credit: $-0.20` line is incidental proof that the user-agent patch now does its job: that
number comes from a live `urlopen` to `openrouter.ai` inside `openrouter_balance()`, through the default
opener installed at module scope.

And the notifier fired and delivered:

```
rig-notify@rig-health.service.service   Result=success  ExecMainStatus=0  ActiveState=inactive
Starting rig-notify@rig-health.service.service - Tell a human that rig-health.service failed...
Finished rig-notify@rig-health.service.service - Tell a human that rig-health.service failed.
```

The timer is live and unchanged - `enabled`, `active`, last fired 2026-09-10 06:10:12 (the crash), next
2026-09-11 06:10:00, which is the first scheduled run that will produce a result:

```
NEXT                         LEFT LAST                         PASSED UNIT             ACTIVATES
Fri 2026-09-11 06:10:00 EEST  14h Thu 2026-09-10 06:10:12 EEST 9h ago rig-health.timer rig-health.service
```

Re-run of the patch script, both halves:

```
/usr/local/bin/rig-health already imports urllib.request at module scope - nothing to do
/etc/systemd/system/rig-health.service.d/50-notify-on-failure.conf already exists - nothing to do
RERUN-RC=0
```

## 4. The decision: a real-import gate, and whether it becomes convention

**It works, and it is genuinely cheap.** Both gates run against the same broken file - the backup this fix
just took - side by side:

```
--- gate one (ast.parse) on the broken file:
ast.parse: ok - VERDICT: install it
rc=0
--- gate two (real import) on the same broken file:
NameError: name 'urllib' is not defined. Did you forget to import 'urllib'?
rc=1
```

Gate one waves the bug through. Gate two catches it in about 200 ms. `py_compile` behaves like gate one -
the task file is right that it is not enough.

**Recommendation: adopt it as a standing step, with one stated precondition.** A real import executes
module scope. That is safe when everything with an effect is behind `if __name__ == "__main__"`, which is
this rig's convention but not a guarantee - measured on 104 just now, **34 of 38** Python tools in
`/usr/local/bin` have the guard. The four that do not are `llm-verify`, `model-usage-json`,
`oh-model-bench`, `rig-inventory-local`; importing one of those runs it. So the convention should read:
*after `ast.parse` and before `os.replace`, import the candidate in a subprocess - unless the target has no
`__main__` guard, in which case say so in the script and skip it.* Not "always import", which would turn a
safety check into a way to fire a tool by accident.

**Flagging this explicitly, because it changes a shared workflow.** This log recommends the convention and
implements the gate in *this* script (`PROBE`, using an explicit `SourceFileLoader` because the candidate is
a `.tmp-<slug>` file and file-location lookup would find no loader for that extension). It does **not** edit
any other patch script or any skill text, so nobody else's workflow changed tonight. Making it the standing
rule is a one-paragraph edit to the patch discipline wherever that is written down, and it is yours to make.

## Found on the way, not fixed here

* **`rig-health`'s unit treats a report as a failure, so the notifier will now fire on every run that has
  findings.** The first `ExecStart` has no `-` prefix, so exit 1 - the documented "something needs a person"
  code - marks the unit `failed`. That is arguably exactly right, and it is what delivered a message
  tonight. But it means a daily notification for as long as the two findings above stand, which is the road
  back to a channel nobody reads. Worth a decision once those findings are cleared: either fix them, or give
  `rig-health` a distinct exit code for "crashed" versus "found something". Not touched here - changing it
  would have hidden the very run this task needed to prove.
* **The two findings themselves are real and pre-existing.** `identical routes: code x2, plan x2,
  reasoning x2, review x2` matches what `chain-audit` and `rig-model-15` already recorded from the day's
  repair passes, and `OpenRouter credit: $-0.20` means that purse is empty and slightly overdrawn. Neither
  is in scope for this task; both are now visible daily, which is the point of the tool running at all.
* **`rig/user-agent-everywhere.py` still has the flaw that caused this.** Its insertion point is "after the
  last column-0 `import`", and it does not verify that `urllib` is bound at module scope before inserting a
  module-scope call that needs it. It found only one victim in 22 tools, and all 22 are correct now
  (`llm-verify` looked suspicious on a `^import urllib` grep but binds it on a combined
  `import json, sys, time, urllib.request` line). Left alone because the script has finished its pass and
  re-running it is a no-op on already-patched files - but if it is ever run against new tools, it wants
  either the real-import gate above or an explicit `import urllib.request` insertion of its own.

## Acceptance

Met.

* *"rig-health runs clean on its normal schedule, proven by a real service run rather than a syntax check"* -
  real `systemctl start` at 15:25 produced the full report above; exit 1 is the tool's documented findings
  code, not a crash. Timer `enabled`/`active`, next run 2026-09-11 06:10.
* *"every gateway unit that can fail silently has an OnFailure notifier, proven by grepping ... across all
  fifteen rather than trusting a list"* - 15/15 via `systemctl show -p OnFailure`, `missing=0`, and the
  notifier for `rig-health` actually ran and exited 0.
* *"the patch discipline ... gains a cheap way to catch a NameError before install"* - implemented and
  demonstrated catching this exact bug; adopting it repo-wide is recommended above and flagged as yours to
  approve rather than done silently.

Not committed to git - commits on this repository are the owner's.
