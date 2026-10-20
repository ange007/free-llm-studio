---
id: rig-portability-2026-09-22-five-scripts-bypass-etc-rig-conf
project: free-llm
source: analysis
severity: minor
evidence:
  - "`/etc/rig.conf` + the `rigconf` module (mirrored `devtools-stacks/host-scripts/rig.conf`) is a real,
    working per-rig config layer - `PROJECTS_ROOT`, `KIT_DIR`, `LITELLM_URL`, `SK_MCP_URL`, `APPHOST`
    etc. - already used correctly in `bridge.py`, `review-server`, `rig-overseer`
    (`os.environ.get(\"LITELLM_URL\", \"http://192.168.1.162:4000\")`, host-scripts/rig-overseer:102),
    `serverkit-mcp/sk_tools.py`'s `_remote()` (refuses to run with no `SSH_HOST` rather than guessing),
    and `oh-topology-skill` (live-patches the topology table in `self-infrastructure/SKILL.md` from
    this config every apply, labeling the leftover static example rows as 'an example from a different
    installation' rather than asserting them as fact)."
  - "Five scripts were written before or alongside that convention and never retrofitted:
    `litellm/oh-model-bench:26,28` hardcodes both `/mnt/mega/free-llm/keys.md` (re-deriving
    PROJECTS_ROOT+KIT_DIR as a literal path) and `http://192.168.1.162:4000/...` (LITELLM_URL) with no
    env var, in the same file that could import the pattern from `rig-overseer` three files over.
    `litellm/model-score:147,178,208` makes three `ssh root@192.168.1.232` calls, no env var, no
    `rigconf` import. `app-host-scripts/sk-worktree:734`'s gc loop is `for app in kontrl vicus`, a bare
    literal pair inside the exact function whose own comment (lines 689-691) already documents being
    burned once by this identical pattern for a different part of the same loop - the `components/*`/
    `libs/*` half two lines below already globs instead of naming projects, the app pair does not.
    `host-scripts/rig-hv-pull:104` - `NOTIFY_CT = \"104\"` (a Proxmox container id), no override of any
    kind, while `--repo-url` three lines earlier in the same file shows the override pattern this file
    already uses elsewhere. `serverkit-mcp/sk_tools.py:70,80,120` - three MCP tool docstrings state
    'Allowed apps: kontrl, vicus' as prompt text a model reads to decide what to call; enforcement is
    server-side so this is not a security gap, but it is stale/misleading prompt text for a differently
    configured rig, the same class of problem `oh-topology-skill` exists to solve for the topology
    table."
  - "Not a stray literal, a structural choice worth naming rather than silently fixing: this operator's
    two actual application stacks (`app-stacks/kontrl/`, `app-stacks/vicus/` - compose files,
    Dockerfiles) live directly inside the same tree as generic tooling (`litellm/`, `host-scripts/`),
    with no manifest separating 'rig tooling any operator could reuse' from 'this operator's specific
    deployed apps'. Consistent with the mirror being a daily copy of everything a rig is, per
    SETUP-NEW-RIG.md - flagged for a decision, not treated as a bug to auto-fix."
acceptance: "the five scripts above resolve their gateway/devtools-host address and app list through
  rig.conf/rigconf (or an explicit CLI flag matching the pattern already used by --repo-url) instead of a
  bare literal, and re-running them on a differently-configured rig would need no source edit - only a
  different /etc/rig.conf. The app-stacks/ structural question is left for the operator to decide; this
  task's acceptance does not require moving those directories."
generated_by: analysis
proposed_on: 2026-09-22
status: done
outcome: "fixed and proven, per this file's own 'Status (2026-09-22, done)' section: all five scripts
  (oh-model-bench, model-score, sk-worktree's gc loop, rig-hv-pull's NOTIFY_CT, sk_tools.py's
  docstrings) now resolve through rigconf/env/CLI-flag instead of a bare literal, each with old==new
  parity measured before patching and md5 parity repo==host after (three of five on live hosts this
  session had ssh to; the other two proven at the source/import level with the reason stated - no
  hypervisor access, and no live deployment of sk_tools.py exists to prove against). The app-stacks/
  structural question is explicitly left for the operator, as the file's own acceptance intended."
---

# Five scripts bypass /etc/rig.conf, one docstring set goes stale with it

The config layer this repo needs already exists and is used correctly in the newer/more-scrutinized
files. These five are the ones that predate it or never got the pass - small, mechanical fixes, each one
copying a pattern already present elsewhere in the same repo:

- `oh-model-bench` - one `os.environ.get("LITELLM_URL", ...)`, one `rigconf` read for the keys-file path.
- `model-score` - import `rigconf`, replace three literal `192.168.1.232` hosts.
- `sk-worktree`'s gc loop - glob `"$STACKS"/*/docker-compose.yml` (or similar) instead of naming
  `kontrl vicus`, matching the technique the `components/*`/`libs/*` half already uses two lines down.
- `rig-hv-pull` - `NOTIFY_CT` gets an env var + CLI flag, same shape as `--repo-url` in the same file.
- `sk_tools.py`'s three docstrings - either template them the way `oh-topology-skill` templates the
  topology table, or reword to "run `list_apps` to see what's available here" so they can't go stale.

Left alone deliberately: `app-stacks/kontrl`/`app-stacks/vicus` living inside the shared tooling tree.
That's a design call about what the mirror bundles, not a hardcoded literal with an easy swap - worth the
operator's own decision before anyone moves it.

## Status (2026-09-22, done)

All five fixed. Patch discipline throughout: idempotent `rig/.<slug>.py` scripts, exact-anchor, exit
non-zero on a miss, syntax-checked (`ast.parse`/`bash -n`) before install, mode preserved
(`shutil.copystat`), `.bak-<slug>` kept, atomic `os.replace`, re-run confirmed no-op on every one.

**1. `oh-model-bench` (litellm/, `rig/.oh-model-bench-litellm-rigconf.py`).** Imports `rigconf` (the
canvas-workspace sibling's own ImportError-safe shim - measured live: this host has no
`/usr/local/lib/rigconf.py`, `oh-provision` never touches it). `KEYS_MD = rigconf.get("PROJECTS_ROOT",
"/mnt/mega") + "/" + rigconf.get("KIT_DIR", "free-llm") + "/keys.md"`; `URL = rigconf.get("LITELLM_URL",
"http://192.168.1.162:4000") + "/v1/chat/completions"`. This file is genuinely live - the gateway's own
`/usr/local/bin/oh-model-bench`, manually invoked (no timer; confirmed via `systemctl list-timers`, the
only bench-named timer there runs the unrelated `model-context-bench`). Old==new measured on the gateway
before patching: `/etc/rig.conf` there carries none of PROJECTS_ROOT/KIT_DIR/LITELLM_URL (only
`RIG_API_ADDR`), so every `rigconf.get()` fell through to the same default as the literal it replaced -
`MK` and `URL` byte-identical, and executing the live patched header directly confirmed the same result
post-install. **md5 parity: `ef4733cd56b8c7abb276e98fc0d4923c` repo == gateway (192.168.1.162).**

**2. `model-score` (litellm/, `rig/.model-score-devtools-host-rigconf.py`).** Three `root@192.168.1.232`
ssh calls replaced with `root@" + DEVTOOLS_HOST + "`, where `DEVTOOLS_HOST =
urllib.parse.urlparse(rigconf.get("SK_MCP_URL", "http://192.168.1.232:8933/mcp")).hostname or
"192.168.1.232"` - reusing the one rig.conf key that already names this host (its serverkit-mcp endpoint)
rather than inventing a second one. Re-read live before patching: the repo's backup copy was one
unrelated block stale (missing a later `_install_user_agent()` opener addition) - synced from live first,
then patched; the anchors are matched against live text throughout. Old==new measured on the gateway:
`SK_MCP_URL` unset in that host's `/etc/rig.conf`, so the derived host falls through to the same literal.
**md5 parity: `407c8d0572245666d68d42c907921e7f` repo == gateway (192.168.1.162).**

**3. `sk-worktree`'s gc loop (app-host-scripts/, `rig/.sk-worktree-gc-glob-stacks.py`).** `for app in
kontrl vicus` replaced with a glob over `"$STACKS"/*/docker-compose.yml`, matching the technique the
components/libs loop two lines down already uses; the existing `[ -d "$CANON/$app/.git" ] || continue`
guard is untouched, so an infra stack under `/opt/stacks` with no matching project checkout (traefik,
dnsmasq, rclone, ... - none of them have a `$CANON/<name>/.git`, measured live) is filtered out exactly
as before. Old==new measured on the app host: both loops produce the identical app set, `kontrl vicus`.
Also ran `sk-worktree gc --dry-run` for real post-install: processed both a stack app (`vicus`, kept -
unmerged commits) and a component (`pie-js`, kept - uncommitted changes), no errors. **md5 parity:
`e08a61f43c76a6c349a14542e2f36db0` repo == app host (192.168.1.247).**

**4. `rig-hv-pull`'s `NOTIFY_CT` (host-scripts/, `rig/.rig-hv-pull-notify-ct-override.py`).**
`NOTIFY_CT = os.environ.get("NOTIFY_CT", "104")`, plus a `--notify-ct` argparse flag defaulting to it
(same shape as `--repo-url`); `tell()` takes the resolved id as a parameter instead of reading the
module constant directly. **Not proven on a live host**: this tool runs only on the Proxmox hypervisor
itself (the one machine `pct` commands work on), which was not one of the three hosts this pass had ssh
access to (gateway 192.168.1.162, devtools 192.168.1.232, app host 192.168.1.247), and no hypervisor
address/credentials were available. Proved instead by importing the patched module directly (its top
level makes no network call) and checking: no override still resolves `NOTIFY_CT` to `"104"`, byte-
identical to the old literal; a `--notify-ct` flag overrides it; `$NOTIFY_CT` overrides the module-level
default too.

**5. `sk_tools.py`'s three docstrings (serverkit-mcp/).** Reworded all three away from the literal
`kontrl`/`vicus`/`Allowed apps:` text to "run `list_apps` to see what's available on this rig" (an
existing tool, `server.py:77`), and the `compose_up` docstring's `app_type=php` mechanism explanation
generalized the same way. **Finding, not just a gap:** this file is dead code. Searched the live
deployment (devtools host, container `serverkit-mcp`, `build: .` from `/opt/stacks/serverkit-mcp`) and
found only `server.py` (487 lines) - no `sk_tools.py` anywhere in the running image, and the live
`server.py`'s own `run_tests`/`run_phpunit`/`compose_up` docstrings already carry neither the literal
app names nor the `Allowed apps:` phrasing the task's evidence quoted (they were independently rewritten
at some point, with different signatures - `worktree`, `timeout` params sk_tools.py's copy never grew).
The repo's `server.py` already matches live byte-for-byte (`9eb6be60e44fcdceba0cfee134ab4892`, both).
`sk_tools.py` exists only as repo/mirror checkouts (confirmed via `find` on the app host: this repo's
working copy, one worktree, and a `.debris/2026-09-13/` archive - never a running copy). No patch script
or live install applies; the repo edit is the whole fix, kept for source hygiene since the file is still
tracked and could be redeployed. No rig.conf/host touch was needed or made for this item.

**Not proven on a live host: #4 (no hypervisor access) and #5 (no live deployment exists to prove
against).** Both are proven at the source/local level instead, as described above.
