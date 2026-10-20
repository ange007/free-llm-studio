---
id: pie-js-2026-09-23-the-examples-link-to-pages-outside-the-served-directory
project: components/pie-js
source: measurement
severity: minor
status: proposed
depends_on: []
evidence:
  - "Every href/src in examples/*.html, fetched from the demo at http://192.168.1.247:8400 on
    2026-09-23: all 200 except four links that leave examples/:
    `../packages/element/e2e/hosts/bare.html`, `../packages/element/e2e/hosts/bootstrap.html`,
    `../packages/element/e2e/hosts/tailwind.html`, `../packages/playground/dist/index.html` -> 404.
    They were 404 under the old nginx-on-examples/ stack too (its root was examples/)."
  - "`../icon.png` is 200 now only because compose.demo.yaml copies icon.png beside the pages."
---

# The examples link to pages outside the directory the demo serves

## What to do

Either copy those pages into the demo image in compose.demo.yaml (the e2e hosts under /e2e/, the
playground build under /playground/ - the playground needs its own `vite build` output) and point the
links there, or drop the links from the pages. Decide which of them a visitor is meant to reach.

## Acceptance

- Fetching every href/src of every examples/*.html from the demo returns no 404.

## Closed 2026-10-13 (triage): belongs to project components/pie-js

What the project should do: Fix the four example pages that link to `../packages/...` pages outside the served examples/ directory (demo served on :8400), so they stop returning 404.

Evidence: Four 404 links in pie-js examples; compose.demo.yaml is pie-js's.
