---
id: rig-apphost-2026-10-25-node-and-php-suites-run-with-no-network-and-no-capabilities
project: free-llm-studio
source: operator
severity: minor
priority: P3
estimate_h: 4
depends_on: []
evidence:
  - "Toolchain packs design 2026-10-25, Q3 and Q10, owner's answer for s6/s7: node and php keep today's network (docker's bridge) and their capabilities; hardening is a separate task. The declarative packs (flutter344, go127) already run every suite but deps with `--network none`, `--cap-drop ALL` and `no-new-privileges` (packrun.docker_argv)."
  - "2026-10-25, VM 105: the node runner's containers (packnode.Run.argv, sk-run tool_run) have none of the three; an e2e suite starts its webServer inside its own container (pie-js's playwright config, port 4183 by default), so none of the node suites measured in s6 (pie-js unit 1216 tests, typecheck, build, e2e-desktop 518, kontrl unit 4 vitest runs) needs the host's network by design - it was not measured with `--network none`."
acceptance: "pie-js unit/typecheck/build/e2e-desktop, vue-block-builder unit and kontrl unit, and php-foundation phpunit run once on VM 105 with `--network none --cap-drop ALL --security-opt no-new-privileges` in a scratch copy of the runner, counts equal to a normal run; then both runners (packnode, sk-run tool_run) take them for every suite but deps/install, with a test of the argv; what needed the network (a test fetching a font, a browser download) is named here."
generated_by: operator
proposed_on: 2026-10-25
---

# node and php suites run with no network and no capabilities

The declarative packs' suites are offline and capability-free; the built-in node and php runners are not (the owner kept them as they were
for s6/s7). Measure the node and php suites the rig runs once without the network and without capabilities, then give both runners the same
three flags the declarative packs have, deps and install excepted.
