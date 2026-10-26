---
status: open
project: free-llm-studio
area: deploy parity / mirror carrier
filed: 2026-10-13
priority: P1
estimate_h: 2
triage: "2026-10-19: classified (110 mode-only, 14 CRLF, 13 generated, 1 wrong copy); carrier and drift check fixed (5b09bd46 (archive: «mirror carrier: a launcher is carried to its own path, drift compares…»), 8c91e7bf (archive: «Stop the drift check from failing on rig-written state and…»), d67fc922 (archive: «rig-mirror-drift: a per-machine .megaignore is sync config, not source»), test_rig_carry_tools.py) and core step 2 shrank the carrier to the records. rig-mirror-drift read mirror and repo agree on 2026-10-18 10:22 and on 2026-10-19 09:20 reported 2 uncommitted tool/config files (openhands/skills/01-workspace.md, serverkit-mcp/server.py) plus 16 rolling records. Open: no devtools-stacks/.megaignore yet, and those two files are not yet explained; acceptance (green for a day, or only explained files) is awaiting a day of the unit's journal"
---

# 156 carried files differ from the installed line

## State (2026-10-13 ~19:20)

- The MEGA free-llm sync on VM 105 had been disabled since September ("Insufficient disk space"). It was resumed after a tree backup, and its 22 conflicts were resolved.
- The 105 repo's index was moved to `installed` (0d5f4b38 (archive: «docs: mirror drift reconcile 2026-10-13»)) with `--mixed`, which left the files untouched.
- `rig-mirror-drift` now compares the right thing. It still reports 156 mirrored tool/config files that differ from `installed`, among them `app-host-scripts/project-dir-perms-guard`, `projects-root-watch`, `shared-perms-guard` and `sk-validate.py`.

## Wanted

1. For each of the 156 files, the carrier wrote the LIVE copy. Classify each one:
   - live equals an older commit of the line: the repo change was never installed;
   - live equals no commit: a hand edit on a host, to be brought into the repo;
   - live is generated or a stub, not source. For example, the carrier copies the 6-line `/usr/local/bin/model-plan` launcher over the 230-line repo `model-plan`.
2. Install what is not installed, through the usual md5-checked path, and commit the hand edits.
3. Fix the carrier so it never writes over a source file with a generated or launcher copy. Carry each such file to its own path, or skip it.
4. Stop MEGA conflicts on carried files: an ignore rule, or a carry directory outside tracked paths. See the conflict report of 2026-10-13: `model-plan`, `providers.yaml` and `config.yaml` conflicted.

## Acceptance

`rig-mirror-drift` is green for a day, or reports only files whose difference is explained.

## Classification, 2026-10-14 (MEGA tree on VM 105, 137 modified + 28 untracked under devtools-stacks)

Compared the working files with the CURRENT `installed` (2f06268e (archive: «lead and last-chance: a live member the selection drops goes through…»)); the mirror's own index still sits at 0d5f4b38 (archive: «docs: mirror drift reconcile 2026-10-13»).

| class | count | what |
|---|---|---|
| mode only | 110 | content equals `installed`; MEGA lands 0600, the carrier pushes 0644, git sees 109 mode changes. Includes `model-repair`, whose probe_judged change landed after 0d5f4b38 (archive: «docs: mirror drift reconcile 2026-10-13») |
| CRLF only | 14 | `openhands(-canvas)/skills/compress/scripts/*.py`: LF in `installed`, CRLF on disk (dated 2026-04-16, not the carrier) |
| generated state | 13 | config.yaml, providers.yaml, model-catalog.json, usage/guard/health/bench-big/quality-index/reliability/providers-state.json, inventory-*.json, oh-telegram/data/state.json |
| wrong copy | 1 | `litellm/model-plan`: the gateway launcher (7 lines) over the 230-line source; its own path is `model-plan-launcher` |
| not installed | 0 | no file equals an older commit of the line |
| hand edit | 0 | no tracked file equals no commit apart from the generated ones |
| untracked | 28 | 17 litellm/requests results, 6 generated state files, `.megaignore`, ws-demo, 2 systemd units, units-gateway.txt |

Fixed here: `host-scripts/rig-carry-tools` (source now in the repo; launcher mapped to its own path, a stub never replaces
a long file), `rig-mirror-drift` (content only, generated state counted like rolling), `tests/test_rig_carry_tools.py`.

Proposed, not applied: a MEGA ignore rule so the generated files stop conflicting. Add to `devtools-stacks/.megaignore`
(the readers run on 109, where the carrier writes, so they keep working; other machines stop receiving them):

    -fnG:litellm/requests/*.result.json
    -fnG:litellm/quota-state.json
    -fnG:litellm/providers-state.json
    -fnG:litellm/model-limits.json
    -fnG:litellm/*-credits.json
    -fnG:litellm/plan-membership.json
    -fnG:oh-telegram/data/state.json

Still to do on the hosts (not done, live): move the mirror repo's index to the current `installed`
(`git reset --mixed` there) and set `core.fileMode=false` in it.

## Audit 2026-10-26 (PARTLY)

Classified and the carrier/drift check fixed (5b09bd46, 8c91e7bf, d67fc922). Measured 2026-10-26: rig-mirror-drift (09:20) reports 12 uncommitted tool/config files (was 156) plus 16 rolling records; the rename window is moving the mirror (rig-ship now treats a renamed devtools-stacks folder as the same files, 93ec505c). Remains: name those 12 files, commit or explain them, and see the drift green for a day after the rename window.
