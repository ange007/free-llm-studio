# fl-orchestrate

OpenCode Desktop 2.x plugin: configurable lane and model routing, a single Task Assessment per brief, and bounded
orchestration of child sessions, with a settings GUI. It talks to a free-llm gateway; see `docs/orchestration/` in the
free-llm repository for what it does and how.

The package is prebuilt. `dist/index.js` is the server entry (one ES module, its own code inlined) and
`dist/gui-experimental.cjs` the GUI (one CommonJS file). Nothing is compiled or installed on the machine that uses it:
OpenCode provides `@opencode/plugin` itself, which is why it is a peer dependency and stays external in the bundle.

## Install

Today the package is not on npm. Build and pack it from a checkout (Node 22):

```sh
cd agent-tools/opencode/fl-orchestrate
npm ci
npm run pack          # builds dist/ and writes fl-orchestrate-<version>.tgz
```

Then use either form:

- the tarball: `tar -xzf fl-orchestrate-<version>.tgz`, which unpacks to `package/`; give OpenCode that folder as a local
  plugin path (`"plugin": ["/path/to/package"]` in `opencode.jsonc`);
- the built folder: `npm run build`, then `node sync-local.js [target]` copies `dist/`, `package.json` and this README to
  `~/.config/opencode/fl-orchestrate` (or `FL_ORCHESTRATE_COPY`) and OpenCode loads that copy.
  `node setup.js install` does the build and links and registers the checkout itself.

Restart OpenCode after installing.

Later, when free-llm is released publicly and the package is published to npm, `opencode plugin add @<scope>/fl-orchestrate`
(or `"plugin": ["@<scope>/fl-orchestrate@^0.2"]`) installs it and OpenCode updates it on its own.

## Develop

`npm test` runs every plugin test; the tests import the source modules directly, and `tests/test-package.js` builds the
package in a temporary copy and checks it. `npm run build` writes `dist/` (not committed).
