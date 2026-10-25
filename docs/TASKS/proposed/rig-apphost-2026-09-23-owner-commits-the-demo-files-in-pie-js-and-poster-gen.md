---
id: rig-apphost-2026-09-23-owner-commits-the-demo-files-in-pie-js-and-poster-gen
project: free-llm-studio
source: measurement
severity: major
status: proposed
depends_on: []
evidence:
  - "Written into the synced working trees on 2026-09-23, uncommitted (no commits were made in project
    repositories): components/pie-js/compose.demo.yaml (drafted by `sk-run init-demo pie-js`, then
    reviewed: `npm run build && node packages/element/e2e/prepare.mjs`, icon.png beside the pages);
    components/pie-js/.rig -> .freellm (git shows ` D .rig/toolchain`, `?? .freellm/`);
    components/poster-gen/.rig -> .freellm (its deploy file was never tracked)."
  - "pie-js-demo (port 8400, pie-js-demo.now, pie-js.local) is served from that compose.demo.yaml now:
    pie-element.js f6d93cf76bf4 equals an independent fresh build of the `future` working tree, while
    the committed examples/pie-element.js is f0805ef7e978 (bef9d95). index.html and editor.html load in
    a headless browser with 0 console errors or warnings."
  - "poster-gen's legacy demo (kind php, serve demo) answers index.html 200 but demo.php and ajax.php
    die: `require_once(../src/Options.php): Failed to open stream` - only demo/ is mounted, so ../src is
    not there. Same before and after this change."
  - "components/pie-js/.rig/deploy (untracked) is now unused: compose.demo.yaml wins; after the rename
    it is .freellm/deploy and can be deleted."
priority: P2
estimate_h: 2
triage: "narrowed to poster-gen: its demo mounts only poster-gen/demo:/app while demo.php/ajax.php require ../src, no compose.demo.yaml; pie-js half done (2026-10-13)"
---

# Commit the demo files in pie-js and poster-gen

## What to do

pie-js: commit `compose.demo.yaml` and the `.rig/` -> `.freellm/` rename (`git add -A .rig .freellm
compose.demo.yaml`); delete `.freellm/deploy`, which nothing reads once compose.demo.yaml is there.
Rooms on older branches still carry `.rig/toolchain`; sk-run reads it as a fallback.

poster-gen: commit `.freellm/deploy`, or better replace it with a compose.demo.yaml that mounts or
copies the whole project and uses demo/ as the document root, which is what fixes demo.php/ajax.php:
`sk-run init-demo poster-gen` drafts one (php:8.3-cli with GD+FreeType built in; composer.json requires
ext-gd and `^5.6|^7`, which no current image satisfies). Check `demo.php` answers an image.

## Acceptance

- `git -C components/pie-js status --short` shows no `.rig`, `.freellm` or compose.demo.yaml entries.
- `sk-run apps` prints no `deprecated=` line for pie-js or poster-gen.
- poster-gen's demo.php returns an image through `serve_for("poster-gen-demo", minutes=10)`.

## Triage note (2026-10-13)

Scope narrowed by the verifier (2026-10-13): the pie-js half is done (no .rig / .freellm / compose.demo.yaml untracked entries). Only poster-gen remains: the live /opt/stacks/poster-gen-demo mounts only `poster-gen/demo:/app` while demo.php and ajax.php `require_once '../src/...'`, so they die; no poster-gen-demo container runs and poster-gen has no compose.demo.yaml. Acceptance 3 (the demo serves) is the only open item.
