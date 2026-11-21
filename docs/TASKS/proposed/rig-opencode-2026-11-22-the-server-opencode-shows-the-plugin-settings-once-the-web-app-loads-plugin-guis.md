---
id: rig-opencode-2026-11-22-the-server-opencode-shows-the-plugin-settings-once-the-web-app-loads-plugin-guis
project: free-llm-studio
source: measurement
severity: minor
generated_by: agent
proposed_on: 2026-11-22
estimate_h: 3
blocked_on: "an OpenCode release that contains anomalyco/opencode PR #62608 (experimental.plugin_gui_web)"
files: devtools-stacks/opencode/Dockerfile, devtools-stacks/host-scripts/rig-opencode, devtools-stacks/opencode/opencode.json, tests/test_opencode_stack_2026_11_09.py
evidence:
  - "OpenCode 2.3.2 (CT 109, opencode serve): the web app's platform object (`hX`, platform `web`) has no `plugins` bridge, so the plugin GUI loader (`bridge.pluginGuis()`) never runs; the docs list plugin GUIs under Settings > Extensions > Plugins of OpenCode Desktop only (opencode.ai/docs/build/plugins/gui), and the served UI's CSP blocks evaluating a bundle (anomalyco/opencode#60976)."
  - "OpenCode Desktop connected to a remote server shows no GUI either: it loads GUI parts only from its own sidecar (anomalyco/opencode#64788)."
  - "Open PR anomalyco/opencode#62608 adds `experimental.plugin_gui_web` (a list of plugin ids, or true) and GET /api/experimental/plugin/web."
  - "The image builds no GUI today: rig-opencode plugin_files() copies only top-level *.js and package*.json (gui.tsx is left out) and the Dockerfile installs --omit=dev and never runs `npm run build:gui`, so /opt/fl-orchestrate/dist/gui-experimental.cjs does not exist."
acceptance: "On an OpenCode release that carries plugin_gui_web: OPENCODE_VERSION and both sums moved; the image builds the plugin GUI in a builder stage (`npm run build:gui`, the GUI sources laid in by rig-opencode) and ships dist/gui-experimental.cjs; the generated config sets experimental.plugin_gui_web to [\"fl-orchestrate\"]; rig-opencode up fails when the bundle is missing; in a browser at http://opencode.local the fl-orchestrate settings page renders (checked with a headless browser, not only by the API)."
---

# The server OpenCode shows the plugin's settings once the web app loads plugin GUIs

Today the fl-orchestrate settings page exists only in OpenCode Desktop on the machine that runs it: the server's web app (opencode.local) cannot load
plugin GUIs, and Desktop shows none for a remote server. Until OpenCode ships web loading, the server plugin's settings live in the config
`rig-opencode` generates (roleRoutes, roleBands, escalation); the owner asks and they change in the repo.

## How to check it is done

Open http://opencode.local in a browser: Settings shows the fl-orchestrate page, and a change made there survives a container restart.

## Boundaries

Do not patch or fork OpenCode's web bundle; wait for the release. Do not loosen the served UI's CSP by hand.
