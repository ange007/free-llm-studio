---
id: rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses
project: free-llm
source: owner
severity: moderate
evidence:
  - "Owner, 2026-09-27: 'I see a hardcoded server IP in the bridge - that is not universal. Do we have much
    of this?'"
  - "Measured on origin/main: 300 lines hold a 192.168.x.x address. About 225 of them are comments and docs,
    one-off rig/.*.py patch scripts that already ran, and self-test fixtures inside rig-vhost-nfs-guard.
    Config is where addresses belong: rig.conf, rig/mcp/hosts.toml, and the generated litellm config.yaml.
    bridge.py has none in code: its 4 hits are comments, and RIG_CHECK_SSH defaults to empty."
  - "Real fallbacks to THIS rig's addresses in working code:
    - review-server:3845 `APP_HOST = os.environ.get(\"APP_HOST\", \"192.168.1.247\")`;
    - review-server:8104 builds a demo URL as `\"http://192.168.1.247:%s\"`, ignoring APP_HOST altogether (a bug);
    - rig-hv-pull:99 `REMOTE_DEFAULT = \"ssh://root@192.168.1.247/srv/git/free-rig.git\"`;
    - rig-overseer:103 `LITELLM_URL` defaults to `http://192.168.1.162:4000`;
    - oh-model-bench:56 and model-score:65-66 fall back to .162 and .232 when rig.conf lacks the key.
    On another rig each of these silently dials ours."
acceptance: "no working-code file (outside comments, docstrings, one-off rig/.*.py scripts and test
  fixtures) holds a literal private address; each of the places above reads rig.conf (or the env var it
  documents) and, when the key is missing, exits with 'set <KEY> in rig.conf' instead of guessing; the
  demo URL uses APP_HOST; and a test in tests/ fails if a new literal 192.168/10./172.16-31 address
  appears in working code - proven by the test failing on the pre-fix tree and passing after, and by the
  panel's demo links still resolving live."
generated_by: owner
proposed_on: 2026-09-27
---

# Rig code falls back to this rig's addresses

The rule: **rig.conf is the only place a host address is written.** Code reads it (or a documented env
var), and on a missing key it fails loudly. A default pointing at our own hosts is the worst failure mode,
because a fresh rig does not break: it quietly talks to this one. Comments may name addresses, since they
record where something was measured. Config files and test fixtures may hold them.

## What changed, per file

- **`devtools-stacks/host-scripts/review-server`**: `APP_HOST` read via `rigconf.get("APPHOST", "")` -
  not `os.environ.get("APP_HOST", ...)`, which was reading the *wrong* env var name all along
  (bootstrap.sh writes `APPHOST`, no underscore - the same key `oh-verify-infra` already reads). No
  literal fallback, and **no process-killing exit either**: this is a long-running server with many
  unrelated features, so a missing `APPHOST` degrades only the one feature that needs it (the demo
  URL falls back to the `.now` mDNS name it already offers when there is no port, rather than a
  guessed IP). The `~8104`-example demo URL (`dash_demos()`'s `row["url"]`) now reads `APP_HOST`
  instead of the old literal, fixing the "ignores APP_HOST" bug named in this task's own evidence.
- **`devtools-stacks/host-scripts/rig-hv-pull`**: `REMOTE_DEFAULT` built from a local `_conf()` reader
  (this hypervisor script has no `rigconf` module to import) against `APPHOST`; empty when unset. Since
  `--repo-url` overrides it and a test/`--root` rehearsal already depends on that, the loud failure
  moves to `main()`, right after argument parsing: only a bare run with neither `--repo-url` nor
  `APPHOST` set actually exits.
- **`devtools-stacks/host-scripts/rig-overseer`**: gained the same `rigconf` import (with the same
  ImportError shim review-server/oh-model-bench already carry, since 109 does have the real module);
  `GATEWAY` reads `LITELLM_URL` with no fallback, `SystemExit` on empty - this is a oneshot batch
  process with no other feature to protect, so a hard fail here is unambiguously correct.
- **`devtools-stacks/litellm/oh-model-bench`**: mirrors the *already-fixed* sibling copy in
  `devtools-stacks/canvas-workspace/oh-model-bench` (a different deploy target, same file, fixed by an
  earlier session) - `_gateway()`/`_this_host_address()`, deriving this host's own address via a
  connected UDP socket (no packet sent) when `LITELLM_URL` is unset, `SystemExit` only if neither
  works.
- **`devtools-stacks/litellm/model-score`**: `_devtools_host()` now returns `""` rather than
  `192.168.1.232` when `SK_MCP_URL` is unset - deliberately **not** a `SystemExit` like the other four:
  `js_runner()` already treats "no JS runtime reachable" as a normal, existing outcome (one of
  `check_code`'s three answers is "unchecked", precisely so a missing tool never reads as a failed
  answer), and the code/bug/json/logic checks that need no JS runtime at all must keep working when
  this one address is unset, exactly as they do today when node is simply not installed anywhere. A
  one-time stderr notice (`_warn_no_devtools_host_once()`) replaces the silent wrong guess. **Flagged
  for the owner**: this is the one place that deviates from "exits ... instead of guessing" - if a hard
  fail is actually wanted here too, `js_runner()` is where to add it.
- **`devtools-stacks/host-scripts/sk-worktree-rooms`** (found during the sweep, not in the task's
  original list of five - a sixth real fallback, `report()`'s own operator-facing message, "on
  192.168.1.247"): now reads `APPHOST` the same way, omitting the clause entirely rather than guessing
  when unset (this script's job is carrying the room roster, not the notification's wording).
- **Test harness**: `tests/conftest.py`'s `load_review_server()` now sets `APPHOST=198.51.100.10` (RFC
  5737 documentation address) for every test, so the suite proves the code with no real rig's address
  at all, rather than happening to work because it matches this rig's own.

## The guard test

`tests/test_no_private_addresses_in_working_code.py`, two cases:
- `test_no_literal_private_address_in_working_code` - walks `devtools-stacks/` (skipping generated/
  config files: `.json`, `.yaml`/`.yml`, `.md`, images, `rig.conf` itself), strips `#` comments and
  real docstrings (via `ast`, not a heuristic) and self-test sections (`rig-vhost-nfs-guard`'s own,
  found the same way the task's evidence already named it), and fails if any `192.168.x.x`/`10.x.x.x`/
  `172.16-31.x.x` literal remains.
- `test_guard_fails_on_the_pre_fix_tree_and_passes_after` - reads each of the five named files as they
  stood at `5e147eff60b474e5ca214360bc8f136baccd4989` (archive: «docs: the outcome note names the bridge.py md5 after the rebase and…») (the commit right before this fix, via `git show`,
  not retyped) and proves the scanner actually catches the exact address the task's evidence named
  there, then proves the current working tree does not.

`pytest tests/test_no_private_addresses_in_working_code.py`: 2/2 pass. Full suite: tier-1 786/786
(excluding a pre-existing, unrelated `test_hygiene.py` gap, filed separately -
`rig-repo-2026-09-27-test-hygiene-finds-nothing-on-a-windows-checkout.md`), tier-2 18/18, tier-3 15/15 +
1 skip.

## Deployed and proven live, 2026-09-27

Parity checked before touching anything (`git show origin/main:<path> | md5sum` against the live file) -
all six matched origin/main exactly, none had drifted:

| file | host | live md5 before | live md5 after |
|---|---|---|---|
| `review-server` | 109 (`/usr/local/bin/`) | `e3bd9e14…` | `ad6941ed…` |
| `rig-overseer` | 109 | `596474b4…` | `b165ba28…` |
| `sk-worktree-rooms` | 109 | `cc28bccc…` | `a5d48e2e…` |
| `panel.js` | 109 (`/usr/local/share/review-panel/`) | `00e2554c…` | `12e97d97…` |
| `oh-model-bench` | 104 (`/usr/local/bin/`) | `ef4733cd…` | `81f65166…` |
| `model-score` | 104 | `41043344…` | `08816e25…` |
| `rig-hv-pull` | serv1 (`/usr/local/bin/`) | `5ded60d1…` | `7c3ff3c4…` |

Each installed via a temp file + `chmod` (mode preserved) + `mv`, with a `.bak-rig-repo-2026-09-27`
kept beside the original. `review-server` restarted (`systemctl restart review-server` on 109) - clean
log, no traceback, `/`/`/dash` both answer 200. `oh-model-bench`/`model-score` installed only, not run
(104 is a "no tests here" host per this session's own brief) - the rig.conf values they now need were
verified readable through the file's own fallback shim (no `rigconf` module on 104 either). `rig-hv-pull`
rehearsed with `--root /tmp/rig-hv-pull-rehearsal --dry-run`: resolved `APPHOST` from the freshly-created
`/etc/rig.conf`, built the remote URL, and fetched the real file from the real mirror over `git archive
--remote` - "would change (0 -> 9582 bytes)" for `litellm-usage-push`, proving the whole address-
derivation chain end to end.

**rig.conf updated so nothing breaks**: 109 already had `APPHOST`/`LITELLM_URL`/`SK_MCP_URL` set
(pre-existing, unrelated to this task) - no change needed there. 104 had neither `LITELLM_URL` nor
`SK_MCP_URL`; added both (matching the values this rig actually uses, so `oh-model-bench`'s
self-derivation and `model-score`'s JS-check path both keep working exactly as before, only now
explicitly rather than by lucky self-derivation). serv1 had no `/etc/rig.conf` at all; created one with
`APPHOST` (rig-hv-pull's only need).

**Tier 4 (live, read-only)**: `rig/panel-smoke http://192.168.1.232:8099` (the wrapper script itself
choked on this Windows checkout invoking `python3`, which is not on PATH here - ran the same command
directly instead): **0 findings**, against the freshly-restarted, freshly-deployed panel.

Not proven live: the demo URL's actual rendered text (no demo is currently raised on 109 to read it
from - `raised: {}` at the time of this check) - the code path was verified by reading, and the
endpoint itself answers cleanly with the candidates list.
