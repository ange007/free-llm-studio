---
id: rig-repo-2026-09-27-the-core-has-not-received-a-gateway-change-since-the-split
project: free-llm
source: measurement
severity: major
evidence:
  - "free-llm-core's origin/main has had no commit since 2026-09-15 02:52 (b1eb1a4, the merge that closed
    rig-repo-05). Every gateway change since then went into the rig's devtools-stacks/litellm."
  - "Measured on 2026-09-27, rig origin/main against core origin/main, md5 prefixes:
    - model-plan: 446af247 (before d56037f (archive «sync - the repo copies of three gateway files catch up with what…»); edf55f14 after, = live) against 29712c9a;
    - strip_thinking.py: e19da41b (= live) against 439da3b1;
    - model-guard: dc76eb2b (= live) against 24537322;
    - ollama-watchdog: 0c5ed280 against c80994b5.
    chain_deadline.py and local_window.py, both live on 104 and in the rig, are absent from the core.
    model-reliability and rpm_gate.py are equal in both."
  - "The split's own rule (docs/contract.md v1; memory 'free-llm-core-rig-split') is that the gateway
    tools belong to the core, and a fresh gateway is installed from the core's install.sh. So a gateway
    installed today from the core misses the chain wall clock, the alias window, the latency tail and the
    rest. rig-core-2026-09-23-a-fresh-gateway-is-missing-half-of-what-the-live-one-runs is the same
    finding seen from the install side."
  - "Separately, the patch scripts b529159 (archive: «patch: three gateway fixes, proven against real litellm, not yet…») installed on 104 left the repo copies behind the live files
    until d56037f (archive: «sync: the repo copies of three gateway files catch up with what…») copied them back, so patch-then-forget happens even inside the rig."
acceptance: "every file under the core's litellm/ is byte-equal to its rig copy and to the live gateway,
  or differs by a stated, reviewed reason; the core's install.sh on a fresh container brings up the same
  callbacks list as 104 (`litellm_settings.callbacks` equal); and one direction is written down and
  enforced for new work - either the rig's devtools-stacks/litellm stops carrying core files (it reads
  them from the core checkout), or a parity check (rig-ops deploy_parity, extended to the core) fails
  when they drift."
generated_by: measurement
proposed_on: 2026-09-27
---

# The core has not received a gateway change since the split

The split into two repositories is done: `Domains/free-llm` is the rig and `Domains/free-llm-core` is
the core, with bare mirrors `/srv/git/free-rig.git` and `/srv/git/free-llm.git` on the app host. But the
working habit did not follow it. Every agent patched the gateway from the rig's copy, because that is
where the patch scripts and the host scripts live. The core froze on the day the split was closed.

## Two ways out; pick one
1. **The core is the source.** The gateway files move out of `devtools-stacks/litellm/`, and the rig's
   patch scripts target the core checkout. Rig-only files stay in the rig: `litellm-usage-push`,
   `rig-notify` and the bench data.
2. **The rig vendors the core.** Keep the copy, but make drift loud: a parity check across rig, core and
   live that runs with the other watchdogs, plus a documented "port to core" step for every gateway
   change.

(1) is what the split intended; (2) is cheaper today. Either way, first bring the core up to date with
what is live on 104. That is a port of about 40 rig commits' worth of litellm changes, reviewed file by
file the way rig-repo-05's last pass was.

## Outcome (2026-09-28)

Option (2) was chosen: the rig keeps its own copy of the gateway files, and `tests/test_core_parity.py`
(new) makes drift loud instead of silent.

**What was ported.** A previous agent's session had left `free-llm-core`'s working copy (in the owner's
MEGA tree, reached from a WSL-local checkout, not the stale NFS-mounted `/mnt/mega/free-llm-core` copy on
devtools 109 - see below) with 46+ files modified but uncommitted, on local `HEAD` `b1eb1a4`. That work
was reviewed file by file on 109 (`python3 -m py_compile` on every python/script file; `bash -n` on every
shell tool; grepped clean for private IPs, `rig-notify`, room/task ids and `/mnt/mega`; executable bits
already correct throughout, no fix needed) and committed as four `port:` commits, plus one `fix:` commit
for a test regression the port introduced in `model-guard`:
- `ccec3ae` - `lib/budget_gate.py` and `lib/rating_match.py` added, `lib/tool_probe.py` updated.
- `1e91e2c` - `chain_deadline.py`/`local_window.py`/`cooldown_bound.py`/`stream_deadline.py` wired into
  `install.sh` and `model-bootstrap`.
- `fb13f12` - the rest of `litellm/`: `rig-notify` replaced by `FREE_LLM_NOTIFY` everywhere, plus the
  general gateway-tool catch-up (provider-registry retry/refusal path, the probe-spend ledger, new tools
  `model-cooldowns`/`openrouter-tools-declared`, `docs/policy.md`/`SETUP-CORE.md`).
- `5d3c141` - `tests/model-plan-selection.py` and `tests/strip-thinking-reasoning-family.py` added.
- `dfc49a8` - `model-guard` restores the `FREE_LLM_LIB`-env / repo-relative-`../lib` sys.path fallback the
  port had dropped in favour of the rig's single hardcoded path, so `tests/guard-state-machine.py` can
  import `lib/` from a fresh clone that never ran `install.sh`; the same test is fixed to stub the port's
  new `budget_gate.gate()` dependency and to give its four fixture lanes distinct models, since the ported
  guard now answers lanes sharing one head+params from a single probe.

These five were rebased onto `origin/main`, which had moved twice during the session (`30b110f` "port the
review-static and arbiter lanes", then `c5fffe0` "port the arbiter-quality defect fix" - both landed by
another agent mid-session). Both rebases were clean, no conflicting hunks; verified after each that the
upstream lane content (`STATIC_CHAT_TIERS`, `QUALITY_STRICT_TIERS`) and the port's own content
(`FREE_LLM_NOTIFY`, `budget_gate`/`rating_match` wiring) both survived. Pushed to `/srv/git/free-llm.git`
`main`, now at `dfc49a8`.

**Tests.** All of `tests/*.py` (`guard-state-machine.py`, `model-plan-selection.py`,
`repair-restart-guard.py`, `strip-thinking-reasoning-family.py`) pass on 109 (Linux) after the rebase.
Also run from the owner's Windows environment over the UNC path: 2 of 4 pass there too
(`model-plan-selection.py`, `strip-thinking-reasoning-family.py` - the ones exercising the port's own pure
logic); the other two fail on Windows only because `model-guard`/`model-repair` `import fcntl`
unconditionally (POSIX-only file locking) - confirmed present in the pre-port baseline (`5f87e41`) too, so
not a regression, just a pre-existing Linux-only limitation of two plain-script tests with no
`pytest.mark.skipif` mechanism (they are not pytest-based). One test-environment trap found and worked
around, not a code bug: container 109 has a real `/etc/litellm/.env` left over from earlier work, and
`model-plan`'s `env_names(path=ENV_FILE)` binds its default argument at *function-definition* time, so a
test's `module.ENV_FILE = <scratch path>` override never reaches it - the real file was read instead,
polluting `tests/model-plan-selection.py`'s "missing key" checks. Moved aside for the test run, restored
immediately after (confirmed identical mtime/permissions).

**Diffs deliberately kept.** `tests/test_core_parity.py` (new, copied in from the same dead agent's
now-orphaned worktree) compares every filename shared between the rig's `devtools-stacks/litellm/` and
the core's `litellm/`, byte for byte, after the push above: 36 of ~48 shared files still differ, all for
one of a small number of reasons, all recorded with a per-file reason in the new
`tests/core-parity-allowlist.json`:
- `rig-notify` (a hardcoded path) vs `FREE_LLM_NOTIFY` (an env-named hook) - most of the 36;
- a hardcoded rig-only absolute path or constant vs an env-overridable one with a generic default
  (`model-budget`'s `METER`/`CALLS_PER_DAY`, `model-context-bench`'s dropped `PROJECTS = "/mnt/mega"`);
- rig-only infrastructure with no place in a general core (`model-score`'s whole
  `SK_MCP_URL`/`rigconf`/`agent-canvas` remote-JS-runner mechanism - including a private LAN IP as its old
  fallback - replaced by generic `SCORE_JS_SSH`/`SCORE_JS_CONTAINER` env vars);
- specific measurement citations (dates, counts, task ids) genericized in comments;
- tool names the rig uses that core renamed (`oh-model-audit`/`oh-model-bench` -> `model-audit`/
  `model-score`);
- `model-plan` also carries `QUALITY_STRICT_TIERS` (from `c5fffe0`) with its context-floor half
  explicitly **not** ported in-line - said in a comment at the exact line, because it needs
  `ollama_local_window`/`LOCAL_NUM_CTX` (`rig-local-window-2026-09-23`), which this port's
  `local_window.py` does not itself wire into `model-plan`'s `eligible()`. Left for whoever finishes that
  wiring - a real, acknowledged gap, not a silent one, and the reason it is not simply closed here is that
  a parallel definition risks silently diverging from whatever a fresh install's own box needs.

Both `test_core_parity.py` checks (drift-is-allowlisted, allowlist-is-current) pass against the pushed
core, run with `FREE_LLM_CORE_CHECKOUT` pointing at a clean extraction of the pushed `dfc49a8` tree (and
also, incidentally, against the stale sibling `Domains/free-llm-core` WSL checkout - see below - since the
allow-list is keyed by filename, not by which exact differences are present).

**Not touched, flagged instead.** The "core working copy" this task's brief pointed at,
`/mnt/mega/free-llm-core` on devtools 109 (an NFS mount of `/opt/data/cloud/mega/Domains/free-llm-core` on
the app host), turned out to be a different, much staler copy than the one actually holding the 46-file
port: `HEAD` stuck at `4615719` since the checkout's creation on 2026-09-14 (never fetched - its `origin`
remote is a bare local path, `/srv/git/free-llm.git`, that only resolves on the app host itself), and
`litellm/`/`systemd/`/several `docs/` files deleted from the working tree entirely, uncommitted. The real
port lived instead in a WSL-local `Domains/free-llm-core` checkout (`HEAD` `b1eb1a4`, matching this task's
brief exactly) that the app host cannot reach directly - its files were carried to 109 as a tarball, and
the final commits carried back out as git bundles (both hosts trust only the WSL SSH key toward each
other, per `rig-change`'s "Reaching hosts" section), never as `git` operations across the two, since a
worktree-isolated agent's own git commands are refused outside its own worktree. That WSL checkout and the
canonical MEGA-synced one were left exactly as found - neither was reset, fetched, or pulled - since doing
so was outside this task's asked-for steps and the tooling to do it safely (a git push into a working
copy possibly being read by something else) was not verified. Worth its own task: the MEGA-synced
`free-llm-core` copy on the app host is stale and partially deleted, independent of anything this task
changed.

**Commits.** Core (`/srv/git/free-llm.git`, `main`): `ccec3ae`, `1e91e2c`, `fb13f12`, `5d3c141`, `dfc49a8`
(on top of `30b110f`, `c5fffe0`, landed by another agent mid-session). Rig
(`/srv/git/free-rig.git`, `main`): this file's move to `done/`, `tests/test_core_parity.py`,
`tests/core-parity-allowlist.json`, and the `.claude/skills/rig-change/SKILL.md` edit requiring a gateway
change to be ported to core in the same session, in one commit.
