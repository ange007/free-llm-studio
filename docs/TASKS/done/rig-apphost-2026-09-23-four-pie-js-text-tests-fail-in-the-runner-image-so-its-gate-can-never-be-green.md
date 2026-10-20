---
id: rig-apphost-2026-09-23-four-pie-js-text-tests-fail-in-the-runner-image-so-its-gate-can-never-be-green
project: free-llm
source: measurement
severity: major
status: done
closed: 2026-09-24
evidence:
  - "Measured 2026-09-23 20:16 on VM 105: `sk-run npm pie-js test` in the canonical checkout (future 22bd3ea)
    -> `Test Files 1 failed | 36 passed (37)`, `Tests 4 failed | 439 passed (443)`, exit 1, 28 s. Room tree
    f7d54b0f (pie-js-18, same base): the same four. All four are packages/plugin-text/src/text.test.ts:
    'fonts as data > notices a font stack the renderer silently refused' (expected 190 to be greater than
    950), 'line breaking > wraps on words' (expected 1 to be greater than 1), 'line breaking > breaks a word
    that cannot fit' (expected 1 to be greater than 2), 'the export shows what the preview showed > replays
    the caption' (expected 0.185 to be less than 0.02)."
  - "The runner is tool_run's `node:22-slim` (`.freellm/toolchain` = node22) with no fonts installed; the
    assertions are about measured text widths, so they depend on the fonts the canvas backend finds."
  - "Since rig/.a-room-ends-with-a-card-the-owner-can-open.py the merge gate measures a component room's own
    `npm test` in its tree and reads the exit code. With these four red on the base itself, no pie-js room
    can ever reach a green gate, whatever it does."
acceptance: "`sk-run npm pie-js test` in the canonical checkout exits 0 - either the runner image gives the
  text tests the fonts they measure (and the four pass), or pie-js's own tests stop depending on the host's
  fonts - and a pie-js room whose change is clean gets `Ворота злиття: відкриті` on its merge card."
generated_by: measurement
proposed_on: 2026-09-23
---

# Four pie-js text tests fail in the runner image, so a pie-js gate can never be green

Found while proving that the gate can now measure a component. Which side is wrong (the image or the
tests) is not decided here: the tests may be right that text must be measured with real fonts, in which
case the runner is what lacks them.

## Closed 2026-09-24 - `rig/.a-component-gate-can-go-green.py`

The runner was what lacked them. node:22-slim has no font file at all, and `canvas` then measured
`100px sans-serif` exactly as wide as `10px sans-serif` (190.0 px for "the quick brown fox"). The tests
are unchanged; the `node22` toolchain is now `rig-node22:<md5-12 of its Dockerfile>`, built on first use
by sk-run from `devtools-stacks/app-host-scripts/images/node22/Dockerfile` (installed at
/usr/local/lib/sk-images/node22/): the node:22-slim digest this host already ran (node v22.23.2) plus
`fontconfig-config=2.14.1-4 fonts-dejavu-core=2.37-6`.

Measured on `future` 4994da4:

* one `git archive` copy, both images, per-test JSON reports: plain 443 / 439 passed / 4 failed, rig
  image 443 / 443 passed; same 443 test ids, and the only four whose status differs are these four,
  failed -> passed. The renderer line now reads "measures 98.8px and is narrowed to ... 988.2px".
* `sk-run npm pie-js test` in the canonical checkout: `Tests 443 passed (443)`, `---EXIT:0---`.
* the bridge's own `component_gate_run` (taken verbatim out of bridge.py) through the live serverkit MCP,
  on a throwaway room-shaped tree cut from `future` with the rig's link node_modules: green,
  `Tests: 443 passed (443)`; the same tree on a throwaway branch with one expectation broken: red,
  `Tests: 1 failed | 442 passed (443)`, the excerpt naming `packages/plugin-text/src/text.test.ts > fonts
  as data > shows a pack registered after this module was evaluated in the panel, because schema is a
  getter`.

Not proven here: the literal `Ворота злиття: відкриті` on a live room's merge card - that needs a pie-js
room to finish clean; the function that decides it now returns green for a clean tree.
