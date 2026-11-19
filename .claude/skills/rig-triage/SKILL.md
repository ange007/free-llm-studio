---
name: rig-triage
description: Find why something in the free-llm rig is broken or slow - rooms not finishing, merges refused, dispatch idle, gateway errors, a host wedged - by walking from symptom to measured cause. Use whenever the owner reports a rig problem or asks "what is wrong / why doesn't X work", before proposing any fix.
---

# Rig triage: from symptom to a measured cause

Read `rig-architecture` first if you do not know which host owns the behaviour.

## Ground rules
- **Measure before you explain.** Every claim in your answer needs a number, log line, record field or
  file:line you actually read in this session. "Probably" is a hypothesis to test, not a finding.
- **Verify reports.** That covers a subagent's report, your own earlier message, a memory note, and a
  task file's claim. Memory notes are point-in-time and have been wrong before: the core/rig split was
  "not done" in memory while it was done.
- **Never print secrets:** keys, the panel token, bot tokens, chat ids. Report names, lengths and md5s
  only.
- **Tools.** Use the `rig-ops` MCP when it is connected: `rig_status`, `rooms`, `room`, `logs`,
  `gateway_errors`, `deploy_parity`. Otherwise write a script file and pipe it to the host
  (`ssh host bash -s < f`). Never nest quotes through `wsl bash -lc`.

## Start every triage with one wide look
Run `rig_status` (or the equivalent by hand), which covers:
- gateway liveliness, the query-engine RSS and litellm restarts;
- the canvas, bridge and panel containers;
- NFS 'not responding' in serv1's dmesg;
- guest states and disk free;
- the autodispatch mode and its last decisions.

Half of all problems show up here.

## Symptom → where to look → causes we have already met

| symptom | look at | known causes (verify, do not assume) |
|---|---|---|
| nothing gets dispatched | `journalctl -t rig-autodispatch` on 109 | mode off/dry (`rig-setting dispatch.mode`, set on /settings); a room in `error` holds its project (TROUBLED_STATES); every lane taken; the 45-min gap; no ready task (`depends_on`/`blocked_on`) |
| a room "finished" but never merges | the room row's `merge_why`, goal record test_*/review_* | the reviewer asked for changes and nobody sent them back; review ended with no verdict; no green run recorded ("невідоме це не зелене"); a library with no test script; a dirty main tree |
| a merge is refused | `<cid>.decision.result` text | a dirty main tree: CR-only dirt from Windows `core.autocrlf=true` over MEGA is now auto-restored, a real edit is not; the gate is shut; a conflict |
| a room burns steps or tokens | its events (see `rig-room-analysis`) | re-reading files; a failing test loop; a broken environment (see the next row); model refusals on auth/payment code |
| tests die with "Bus error (core dumped)" | serv1 `dmesg \| grep 'not responding'` | the soft NFS mount from VM 105 stalls, and node's mmapped modules get SIGBUS. Check VM 105's load |
| a room tree has `.git` as a directory, or "no commits" | `git -C <tree> rev-parse HEAD`, `git worktree list` in the project | the worktree link was lost (suspected NFS/EIO). Salvage the tree (tar without node_modules) before any cleanup |
| a reviewer never delivers a verdict | the reviewer room's execution_status | a reviewer that hit `error` (a transient LLM error) used to be read as "still speaking" forever; there is now a watchdog: retry once, then drop |
| a room stops at `error` MaxIterationsReached | the row's fail_code | 300 steps spent. Find out why before pressing `continue`; the environment may be broken |
| gateway errors or slow lanes | `journalctl -u litellm` on 104, `model-plan --verify` | a provider 429 or refusing; "isn't mapped yet" for openrouter free aliases; a chain with no wall clock (now `chain_deadline`, 240 s) |
| gateway dies or wedges | the query-engine RSS, `systemctl show litellm` | a runaway Prisma engine (MemoryMax=3G on litellm now) |
| the local model refuses to load | `ollama-floor` log on 110 | the memory floor estimate. It learns real sizes in `/var/lib/ollama-floor/observed.json` |
| the hypervisor is unresponsive, `qm` hangs | serv1, over Windows ssh | VM 105 dead with dirty NFS pages. Follow the `nfs-hard-deadlock` memory **exactly**; do not reboot first |
| the panel shows stale state | compare the panel with the record files | the task file was not moved to done/ after a merge; the card was not refreshed |
| something is "live" in the repo but not on the host | `deploy_parity` | a patch installed without copying back, or the reverse. Always compare against `installed` (what is deployed) |

## Before you report
- State the cause with its evidence. State what you did NOT measure.
- **Fix, or file.** If the fix is small, safe and reversible, do it with the `rig-change` skill. If it
  needs an owner decision (anything outward-facing, a restart of apps, deleting work), stop and ask.
- **File a task.** Every finding worth fixing gets a task file the same turn (format in `rig-change`),
  even when you also fix it.
