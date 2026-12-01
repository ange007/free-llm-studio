# AGENTS.md — working in the free-llm core

For a coding agent (or a person in a hurry) changing this repository. What the gateway is and how to run it is
in [README.md](README.md) and [SETUP-CORE.md](SETUP-CORE.md); this file is the rules for changing it.

## What is where

| path | what | where it lands (see `install/manifest.tsv`) |
|---|---|---|
| `litellm/` (no suffix) | the tools: `model-*`, `provider-*`, `quota-*`, `litellm-*`, `llm-*`, `workstation-key` | `/usr/local/bin` |
| `litellm/*.py` | proxy callbacks (`strip_thinking`, `lane_wait`, `quota_gate`, the gates, …) and the modules the tools import | `/etc/litellm` (the proxy's `PYTHONPATH`) |
| `litellm/modelplan/`, `model-plan`, `model-plan-launcher`, `modelplan-install` | the planner: a package, its entry, a fixed launcher, and the installer that swaps one release atomically | `/usr/local/lib/free-llm/modelplan`, `/usr/local/bin/model-plan` |
| `litellm/*.service`, `litellm/*.timer`, `systemd/` | units | `/etc/systemd/system` |
| `litellm/providers-registry.json`, `litellm/rating-set/` | data: what is true of each provider; the measured-rating test set | `/etc/litellm` |
| `lib/` | stdlib helpers every tool may import: `filestore`, `envfile`, `env`, `notify`, `pkginstall`, … | `/usr/local/lib/free-llm` |
| `policy/providers.example.yaml`, `install/hooks.env.example` | the seeds for the host's own files | `/etc/litellm`, written once |
| `install/manifest.tsv`, `install.sh` | the only list of installable files, and the script that reads it | |
| `install/retired.tsv` | the only list of paths a release stopped installing (path, reason); each install backs up a listed path that exists under `/var/backups/free-llm-retired/<date>/` and removes it | |
| `tests/` | plain scripts and one smoke test | not installed |
| `quickstart/`, `docs/`, `SETUP-*.md` | the container quickstart and the documentation | not installed |

## Branches

`future` is the development line: cut a branch from `origin/future` and bring it back by fast-forward or squash.
For every task that changes files, use a separate Git worktree on a task branch from verified `origin/future`.
Use the task's assigned worktree if it already has the correct base. Do not edit, stage, or commit in the
main checkout or the synced project folder. If Git or `origin/future` is missing, stop and report it instead
of initializing Git in a file-only copy or substituting another branch. Read-only inspection needs no worktree.
`main` is the release/public line and only moves to a tested commit already on `future`. Both only fast-forward;
the server's `pre-receive` hook refuses a rewind, a deletion and a `main` outside `future`. A deployment that pins
the core (the studio's `core.pin`) pins only commits on `main`. Details and each refusal's fix: README.md "Branches".

## The rules

1. **No provider or model names in code.** Which provider a route string, a host or a basket means comes from
   `provider_map.py`, which derives every table from `providers-registry.json`. A new provider is a registry
   object, and nothing else changes; `if provider == "x"` is a bug. A behaviour that differs per provider is a field
   of its registry entry (`adapter`, `access`, `allowance`, …), not a branch.
2. **Data-driven, generic defaults.** A fresh install with no agent and no policy must configure itself from data.
   When a deployment needs something the code hard-codes (a path, a URL, a threshold, a key name), make it a key —
   a policy key in `providers.yaml`, or a setting in `hooks.env` read with `lib/env.py` — with a default that is
   right for a stranger. Never patch a core file to suit one deployment.
3. **One door for each write.** `config.yaml` and `providers.yaml` are written only through `gateway_store`
   (lock, atomic install, backup, validation, reload); the gateway's JSON stores are read and written only through
   its `read_json`/`write_json`/`update_json`; bytes reach a disk only through `lib/filestore.atomic_write`. Who
   leads a lane, and in what order, is decided by `model-plan` alone: a tool that has a decision about a lane
   records it as planner input (`write_policy`) and calls `request_plan`; it does not edit the lanes.
4. **The core never notifies.** Say something with `notify.notify(text, source, ...)` from `lib/notify.py`; it runs
   the hook `FREE_LLM_NOTIFY` names, and with none records the notice locally. No call to a messenger, no
   `OnFailure=` in a unit. Read a host setting with `env.setting(name, default)`, not `os.environ` alone.
   ([docs/contract.md](docs/contract.md) §5.)
5. **Helpers: stdlib only in `lib/`.** Tools may use PyYAML. A tool finds a helper beside itself, then in
   `$FREE_LLM_LIB` (default `/usr/local/lib/free-llm`), and never by importing anything from outside this repository.
6. **A file that installs has a manifest row.** A new tool, module, unit or data file gets a row in
   `install/manifest.tsv` (destination, mode, role, and for a unit the `enable` column); `install.sh` holds no list
   and `tests/smoke-install.sh` fails for a shipped file without a row. A file a release moves or stops installing gets a row in
   `install/retired.tsv` in the same commit (`tests/install-retired.sh`), or its old copy stays on every host that had it. A timer needs its service; a unit may run
   only a tool the manifest installs. A unit that spends money or someone's allowance without being asked is `no`.
7. **Every fix carries the test that would have caught it.** Tests are plain scripts in `tests/`: run with
   `python3`, exit non-zero on failure, offline, loading the tool from this checkout, building their own fixtures,
   never touching `/etc/litellm` or a live gateway. Name the measured failure in the test, not a ticket.
8. **Nothing private in the tree.** No key (CI scans for the shapes), no address that is not a
   placeholder, no path that exists on one machine, no task id, no name of someone's private project or notifier,
   no reference to a document a stranger cannot open. A comment says why in words and, when it was measured, with
   the number and the date. `tests/private-refs.sh` enforces this as a ratchet: the references that arrived with the
   ported files are in `tests/private-refs.baseline` and may fall, never rise. `.gitignore` keeps runtime state and
   keys out; do not force-add what it ignores.
9. **Say what a change did to the contract.** `usage.json`, `guard.json`, `health.json` and the `model-watch` report
   are versioned ([docs/contract.md](docs/contract.md)); adding a field is free, changing or removing one bumps
   `version`. Behaviour a stranger would notice goes into `README.md` or `docs/` in the same commit.
10. **Idempotent, and honest on failure.** `install.sh` and every watchdog may be run twice; a tool exits `1` only when
    it could not read what it needed, never because a *model* failed (that is data).
11. **One owner for a provider's day, one rule for an empty setting.** When an allowance renews, which date a pause lasts until and what "today" means for a provider come from
    `litellm/day_window.py` (the registry's `adapter.day_zone`, DST-safe, UTC by default; `rolling:<hours>` for a rolling window) - never a `replace(hour=0)`, a `timedelta(days=1)` on a
    reset, an epoch divided by 86400, a host-local date or a fixed `+03`; `tests/day-boundary-scan.py` fails on a new one. A setting whose value is empty is unset (`first_set` in `lib/env.py`):
    read a setting with `env.setting` or `env.environ`, not `os.environ.get(name, default)` (`tests/settings-empty-value.py` counts those down).
12. **No stray directories; leave no test data behind.** Do not create new directories beside the repository, in the
    home directory or in a shared temp folder for tests, experiments or notes unless the task needs one. Use the
    places that exist: fixtures under `tests/`, documents under `docs/`, throwaway data in a fresh `mktemp -d`, branch
    work in a git worktree. Name anything you do create for its purpose (`tmp-<task>-<date>`), never `test`, `smoke`
    or `base`. When the work ends, also on failure, remove what you made: scratch directories, temporary worktrees
    (`git worktree remove`), test projects, run records, stashes, and restore any configuration you changed for a
    test. Before deleting, check that nothing unique is inside (uncommitted changes, unpushed commits); if there is,
    report it instead. A test builds its fixtures in a temporary directory and deletes them, pass or fail.

## Checks

During development, run checks for changed behavior, direct callers and quick repository guards.
After integration, add scenarios that test the changed components together. Reserve broad suites
for the release candidate or an explicit project requirement. If a run disconnects without a
verdict, report it as unknown and check that it ended before retrying.

For each new test, name the concrete failure it catches. For a fix, verify the regression fails
for that reason before the fix and passes afterward. Prefer the normal entry point and observable
outcomes; when refusing a write, check that state and external actions are unchanged. Mock only
the boundaries needed for the test. Add coverage at another layer only if it catches a distinct
failure, and use explicit synchronization in race tests.
Extend the nearest existing test when it covers the same contract. Mechanical edits and behavior
already covered need no new test. Keep environment-only probes temporary; when one uncovers a product
defect, add an isolated regression to the normal test entry point.

Start independent review in a fresh session with a reviewer of comparable capability, preferably
from another model family. Pass the task, acceptance criteria, exact diff and test evidence without
the author's conversation history. Escalate only on request or for significant risk, conflicting
findings or unresolved decisions; send the narrower questions and links to primary evidence.

```bash
for t in tests/*.py; do python3 "$t" || echo "FAILED: $t"; done   # the core's tests
bash tests/smoke-install.sh        # install.sh --destdir into a temporary root: every manifest row lands with its mode and bytes
bash tests/private-refs.sh         # no new reference to a private tree; `--update` after a count falls
```

CI (`.github/workflows/checks.yml`) runs these plus the key-shape and private-address greps, `bash -n` and `ast.parse`
over every script, and JSON/YAML validity. Run them before you push; on a machine where a runaway test could hurt,
run them in a throwaway container, not on a host that serves traffic.

## Shell: a script, not an inline quote

On this host every shell call crosses the PowerShell → WSL boundary, and that boundary breaks shell text:
`&&` typed as a separator, `\b` and `\|` inside a grep pattern, `$(...)` in double quotes. Each of these has
already produced a silently partial result here - an empty grep read as "no matches", a chain that stopped
midway read as "done", a `$(...)` substituted from the wrong working directory. A call is non-trivial if it
owes a verdict or contains `|`, `\|`, `&&`, `$(`, backticks, or a quoted pattern - treat those as code:

- Write a script file and run it with one fixed, single-quoted invocation:
  `wsl.exe -d Ubuntu-24.04 -e bash -lc 'bash /path/to/script.sh'`. No interpolation, no chained commands.
- Group sequential commands into one script instead of chaining them inline. A script that owes a verdict
  prints each command with its exit code.
- A throwaway script ends with its own deletion on success (`rm -- "$0"` as the last line); on failure it
  stays so the next session can see what ran. Sweep the leftovers of finished work in one pass.
- Scratch scripts live in a directory named for the task (`tmp-<task>-<date>`) or in the worktree they
  serve. The rules 12 applies to them.

## Where this code came from

Most of `litellm/`, `systemd/` and `lib/` was ported byte for byte from the private tree this repository was carved out
of (the commits titled `port:`). `lib/env.py`, `lib/notify.py`, `install/`, `install.sh`, `tests/` and the docs are
written here. If you edit a ported file, say so in the commit message, so that the change can be carried back.

## Known gaps

What a stranger will hit today, as of 2026-10-18. They are the next things to fix, at the source:

* `lead_lane` and `last_chance` admit the callers named by `LEAD_CALLERS` and `LAST_CHANCE_CALLERS` (`litellm/callers.py`, read through `lib/env.py`); `room_sticky` and `lane_wait` ask the caller's class (`litellm/caller_classes.py`: `AGENT_CALLERS` default `room-*`, `SERVICE_CALLERS`, `CLIENT_CALLERS` default `client-*`, a key's metadata `free_llm_class`). The defaults are every other key waiting the chain and
  the lane names `lead,lead-*` and `last-chance,last-chance-*` for the two gates; a host whose keys are named
  differently sets them in `hooks.env`.
* `provider-apply` is the gateway end of a panel: it pulls request files (keys encrypted to a keypair it makes) from a
  directory. Without a panel, a provider is added by hand: its key in `.env`, an object in
  `/etc/litellm/providers-registry.local.json` (laid over the registry by id, never written by install), and
  `providers.yaml`.
* `model-score` looks for a JS runtime in a container named `agent-canvas` on the host of `SK_MCP_URL`.
* `systemd/litellm.service` runs `/root/.local/bin/litellm` by default (where `uv tool install` as root puts it); a host
  that installed it elsewhere sets `LITELLM_BIN` in `/etc/default/litellm`. `systemd/litellm.service.d/10-memory-max.conf`
  bounds the proxy at 3G, so `litellm-memory-watch` has a `MemoryMax` to measure; a drop-in of your own that sorts
  after it changes the number.
* Comments in ported files cite documents and hosts a stranger cannot see (`tests/private-refs.baseline` counts them),
  and the provider registry still carries Ukrainian text.
* The private tree's tests that guard the single doors (one writer for the config, one door for the JSON stores, the
  planner's import layering) have not been ported; the rules above hold by review until they are.
