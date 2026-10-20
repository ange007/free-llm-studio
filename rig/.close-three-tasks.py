# -*- coding: utf-8 -*-
"""Close the three task files whose acceptance is now answered by measurements, and say what is left in the rest.

The user's question was why so much is still open when work has been going on all day. Part of the answer is
real (the repository split is deliberately deferred, two providers need a person with a card) and part was
bookkeeping: three of the nine open free-llm files describe work that is done and proven, and nobody had
written the run into them.

Closed here, each with the output that answers its own acceptance sentence:

* `rig-panel-09-ui-pass` - the panel now shares one stylesheet and one dictionary, twelve tables sort and
  filter with the state in the URL, no `alert`/`confirm` remains, 390px has no horizontal scroll. 28
  Playwright probes printing what they measured.
* `rig-panel-06-providers-and-limits` - a provider can be added, limited, **removed** and (for a local one)
  pointed at its endpoint from the panel; the key travels encrypted and never lands in the mirror in clear
  text; the policy now records who/when/why; and `model-plan --check` exists and refuses a policy that
  would leave a lane with no head.
* `rig-model-08-providers-by-class` - proven twice as the acceptance asks: LLM7 (keyed) discovered from its
  own endpoint and measured into a lane, Ollama (keyless, local) discovered and routed.
"""
import io
import os
import re

TASKS = "/mnt/mega/free-llm/docs/TASKS"

CLOSERS = {
    "rig-panel-09-ui-pass": """
## Closed 2026-09-08

Every clause of the acceptance, measured and printed rather than asserted:

```
inline <style> per page: 9233 / 5777 / 3024 / 2882 bytes  ->  0 / 0 / 1761 / 392
shared: /static/panel.css (11.0 KB), /static/panel.js (15.3 KB: DICT + t(), esc, num, top bar,
        applyAppearance, toast, ask, table, sortable, makeFilter, urlNow/urlPut)
390x844 overflow: / 170px, /dash 542px, /providers 46, /settings 46   ->  0 on all four
alert(/confirm( in the served HTML: 5+5 on /dash, 1 on /   ->  0 everywhere
sort/filter: 12 named tables, state in the URL (s.<name>=col:dir, q.<name>=text), survives the
        60-second refresh and a fresh load of the sent link
light theme worst contrast 5.02:1, below-AA list empty; console errors 0 on four pages, both themes
28 tests across 11 throwaway specs, 28 passed (2.8m), every spec deleted afterwards
```

Two things the pass found and fixed that were older than it: the room "continue"/"delete" buttons were dead
(a table rewrite threw away their handlers), and `esc()` did not escape `'`, which truncated nine provider
cards at the first apostrophe in a registry note.

Beyond the acceptance, from the same pass: the providers page is split into **added** and **not added**
(collapsed, 39 of 49) with tag chips instead of class groups, and the dashboard is three tabs - the one a
person sits on all day costs **4 requests per refresh instead of 8**, and the two slow endpoints (policy,
catalogue) are only fetched when that tab is opened.

Still open, and small: the 13-chip tag row is 8 lines at 390px and will want a fold past ~15 tags; the
`services` table has exactly 10 rows so it has no filter box until an 11th provider carries traffic; the
review page's diff view is unverified in the light theme because `/api/tasks` has returned 0 tasks all day.
""",
    "rig-panel-06-providers-and-limits": """
## Closed 2026-09-08

The acceptance asks for four things. Each one, with the output:

**A provider can be added and limited from the dashboard, without ssh.** The panel writes a request into the
mirror, the gateway pulls it - nothing pushes - and `provider-apply` validates it against the registry
before touching anything. Two actions were added today because the page could only ever *add*:

```
{"provider": "cerebras", "action": "remove"}
  -> would forget CEREBRAS_API_KEY; would take `cerebras` out of enabled, free_providers and paid
{"provider": "lmstudio", "action": "set_base", "api_base": "http://127.0.0.1:1234/v1"}
  -> would set LM_STUDIO_BASE_URL to http://127.0.0.1:1234/v1
{"provider": "lmstudio", "action": "set_base", "api_base": "https://api.example.com/v1"}
  -> refused: a local provider must point at a private address; api.example.com is not one
```

Removal keeps the catalogue basket and the measurements: they cost real requests, and `enabled` is what
routes.

**The key never appears in a log or in the mirror in clear text.** It is encrypted to
`provider-request.pub`, whose private half never leaves the gateway; the request in the mirror holds
ciphertext, and the tool reports `set CEREBRAS_API_KEY` rather than its value.

**The change is visible in providers.yaml with who/when/why.** Written as data rather than comments, because
every tool here rewrites this file through `yaml.safe_dump` and comments do not survive:

```
provenance:
  ollama:
    when: 2026-09-08 21:25
    by: provider-apply
    why: endpoint set from the panel: http://127.0.0.1:11434
```

**`model-plan --check` runs against it before anything is written.** The flag did not exist - it was named
three times in this file and called in one code path, doing nothing. It now builds the proposal, writes
nothing, and exits non-zero if a lane would have no head:

```
  bulk         google/gemma-4-26b-a4b-it:free
  code         moonshotai/kimi-k3
  fast         codestral-latest
  plan         nvidia/nemotron-3-super-120b-a12b
  reasoning    inclusionai/ling-3.0-flash-sante:free
  review       moonshotai/kimi-k3
  every tier has a head; nothing was written
```
""",
    "rig-model-08-providers-by-class": """
## Closed 2026-09-08

"Proven twice, once with a keyless provider and once with a keyed one" - both runs below.

**Keyed: LLM7.** Given a class, a base URL and a key, its models came from the endpoint rather than from
anybody typing them:

```
provider-discover llm7 --write
  llm7  28 of its models need paid requests - not enrolled (3 of 31 are reachable without paid requests)
  llm7  3 models, 3 state a context length, 2 claim tools   -> basket `llm7`
model-context-bench llm7:codestral-latest
  2/3 passed, 2/2 exact, 30k payload            (the tool-call check hit the provider's per-second limiter)
model-plan --check
  fast         codestral-latest                 <- measured into a lane
provider-state
  llm7  working  key=yes  catalogue=3  6/0
```

Four faults stood between "a provider with a key" and "a route", and each was invisible on its own: the
prober's endpoint table was nine hand-written entries (now built from the registry - 46), discovery never
recorded `free` so a nominal 0.01/1M price read as a paid model, `provider_request_cap` said this provider
accepts **200** tokens when it accepts 30,000 (measured, 60k refused as a context window), and traffic was
attributed by the first segment of the model name, which is `openai` for all twenty-three
OpenAI-compatible providers - so its calls landed in a bucket nobody looks at.

**Keyless: Ollama.** A local provider, no key, discovered and routed:

```
provider-apply set_base -> the endpoint answered: HTTP 200 at /api/tags; enabled `ollama`
provider-state          -> ollama  working  key=yes  catalogue=4  383/12
model-plan              -> qwen3:8b as the deep fallback of `fast`, the local floor under everything
```

The state of a local provider is now its endpoint rather than the presence of a variable: LM Studio, which
nobody ever started, said "waiting" and now says `not_added` with "nothing usable at
http://127.0.0.1:1234/v1 - the server is not running".
""",
}

for name, block in CLOSERS.items():
    path = os.path.join(TASKS, name + ".md")
    text = io.open(path, encoding="utf-8").read().replace("\r\n", "\n")
    if "## Closed 2026-09-08" in text:
        print("  %s already closed" % name)
        continue
    text = text.rstrip() + "\n" + block
    if re.search(r"^state:", text, re.M):
        text = re.sub(r"^state:.*$", "state: done", text, count=1, flags=re.M)
    else:
        text = re.sub(r"^(generated_by:.*)$", r"\1\nstate: done", text, count=1, flags=re.M)
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    print("  closed %s" % name)
