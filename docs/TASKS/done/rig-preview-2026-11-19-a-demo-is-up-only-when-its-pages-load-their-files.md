---
id: rig-preview-2026-11-19-a-demo-is-up-only-when-its-pages-load-their-files
project: free-llm-studio
source: owner-request
severity: moderate
evidence:
  - "Incident 2026-11-19, pie-js demo (stack pie-js-demo, http://192.168.1.247:8400): pie-js-77 reached the base with examples/app.html importing ./pie-core-examples.js, which the demo build never copied, and the live demo answered 404 for it until commit 79c6a9eb in pie-js. The rig had checked the task by its own unit `check:` and the demo as built."
  - "devtools-stacks/rig-core/rigcore/preview.py:277-278 - sk-run `preview` is `up` when the output has a `URL:` line and the exit code is 0, i.e. when the build and start succeeded; preview.py:105-106 (`preview_merge_check`) lets an automerge pass on `state == up`. Nothing fetches a page."
  - "devtools-stacks/app-host-scripts/sk-run-stacks.sh:180-191 (the demo rebuild) ends at `docker compose up -d --build`, a network connect and `echo $head > .sk-built-head`; a successful build records the head as built. grep for curl, wget and /dev/tcp in app-host-scripts/sk-run, sk-run-stacks.sh, sk-run-verbs.sh, sk-run-base.sh and sk-run-e2e.sh finds no HTTP probe, and grep for page.goto, pageerror and requestfailed in devtools-stacks/rig-core/rigcore/*.py finds no page load either."
  - "preview.py:262-275 turns only `did not build or start` and DENIED/REFUSED lines into `failed`/`refused`; a demo that builds and serves a 404 is `up`."
acceptance: "tests/test_demo_probe_finds_missing_assets.py (new) passes offline and fails before the change: with a fake fetcher serving an index page that has a script src, an import-map target and a stylesheet href, the probe returns the one missing file with its status and the page it was referenced from; a page whose files all answer 200 returns none; an external URL and a data: URL are not fetched; and `preview_result` of a built-and-started demo whose probe reports a missing file is `failed` with that line in `errors`, while the same output with a clean probe stays `up`."
generated_by: agent
proposed_on: 2026-11-19
check: python3 -m pytest tests/test_demo_probe_finds_missing_assets.py
files: devtools-stacks/rig-core/rigcore/preview.py
new_files: devtools-stacks/rig-core/rigcore/demo_probe.py, tests/test_demo_probe_finds_missing_assets.py
estimate_h: 4
assumptions:
  - "The probe runs where the rig can reach the demo URL (the `URL:` line sk-run prints) -> if the canvas cannot reach it, run the fetch on the app host through the same sk-run channel and keep the parser in demo_probe.py; say which in the notes."
  - "Only same-origin references are probed, the entry page and the html pages it links to one level deep (pie-js/examples has index.html linking the other pages) -> a demo with no html page (an API) is not probed and stays `up`."
  - "Default is report, not block, for a project whose demo is already red -> the owner turns blocking on by a setting; name it in the registry next to the other preview settings."
---

# A demo is up only when its pages load their files

## What it is / what it should become

The rig calls a demo `up` once its container started. A page that references a file the build never put in the served directory is up and broken, as pie-js-demo was on 2026-11-19, and the gate, the review and the automerge condition (`preview_merge_check`) all trust that `up`. After the build, the rig should fetch the demo's entry page and the html pages it links to, collect the same-origin `script src`, `link href`, `img src` and import-map targets, fetch each, and treat a 4xx/5xx as a failed preview whose `errors` name the file, the status and the page.

## How to check it is done

`python3 -m pytest tests/test_demo_probe_finds_missing_assets.py` passes (offline, fake fetcher), and fails on the base because `rigcore/demo_probe.py` does not exist. Then, with the room's notes: run the probe once against `http://192.168.1.247:8400` (pie-js-demo, healthy now) and paste its result; it must report no missing file. A console-error reading needs a browser, which this task does not add: say so in the notes rather than claim it.

## Boundaries

No browser or Playwright dependency, no change to how sk-run builds or to the `.sk-built-head` rule, no restart of anything. The pie-js side (an e2e smoke over every examples page) is task pie-js-103, in the project itself.

## Done

2026-11-21. New `rigcore/demo_probe.py` (stdlib `html.parser`): fetches the entry page and the html pages it links to (one level), collects same-origin `script src`, `link href`, `img src` and import-map targets (`imports` and `scopes`), fetches each, returns the 4xx/5xx ones with file, status and referencing page. External, `data:` and other non-http(s) references are never fetched; an unreadable demo or a probe exception is no finding (logged). `preview.preview_result` turns a built-and-started demo with a missing file into `failed` with one `errors` line per file (`preview.probe_missing`, en + uk); a clean probe stays `up`. Bounds: `budgets.DEMO_PROBE_PAGES_MAX` (12), `budgets.DEMO_PROBE_ASSETS_MAX` (80), `waits.DEMO_PROBE_TIMEOUT_S` (5, measurement). Layer `demo_probe: 1`.
Tests (CT 109, `rig/slot-test`): `tests/test_demo_probe_finds_missing_assets.py` 10 passed on the branch; on the base (test only) it errors on import of the missing module.
Not done: the live run against `http://192.168.1.247:8400` (no network probe from this room); no console-error reading (needs a browser). Report, not block, by default: the setting preview.probe_blocks (off) makes a missing file a failed preview; off, the preview stays up and the card names the files (missing). The acceptance case runs with the setting on.
