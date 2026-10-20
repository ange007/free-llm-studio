---
id: rig-overseer-29-the-nightly-bench-is-counted-by-the-wrong-stamp
project: free-llm
source: measurement
severity: minor
supersedes:
  - rig-overseer-2026-09-11-investigate-why-nightly-bench-measured-0-of-185-deployments
  - rig-overseer-2026-09-12-investigate-why-nightly-bench-measured-zero-deployments
evidence:
  - "the bench ran on both nights the drafts called dead. `journalctl -u model-bench-refresh` on LXC 104: `Sep 11 04:43:39 openwebui model-context-bench[96003]: wrote: /etc/litellm/bench-big.json (185 records, 1 measured this run)` and `Sep 12 04:47:26 openwebui model-context-bench[137886]: wrote: /etc/litellm/bench-big.json (186 records, 2 measured this run)` - started, selected stale routes, obtained real gateway verdicts (`tool call: True 3/3 ... via proxy:plan`, `via proxy:bulk`), wrote the store, `Deactivated successfully` both nights. No failure, no crash, no auth error"
  - "`model-widen.service` - the second nightly bench unit - also ran: `Sep 12 03:27:20 openwebui model-widen[135915]: Passed the call check: 0 of 8`, eight routes touched"
  - "the digest counted a stamp those runs structurally cannot write. `rig-overseer`'s `build_digest()` scored `measured today` off `row.get(\"when\")`; `when` is the *size*-benchmark stamp, and `model-context-bench --tools-only` sets `args.tries = 0`, after which `merge_record` (`model-context-bench:235-240`) gates `when` behind `tried_size = bool(fresh.get(\"big_tries\"))` and never copies it. `merged[\"last_checked\"] = fresh.get(\"when\")` is the line that does get set"
  - "counted per stamp against the live `/etc/litellm/bench-big.json` on 104, 2026-09-13 - `when` / `tools_when` / `last_checked` / union: 09-10 = 4/7/2/8, 09-11 = 0/2/2/2, 09-12 = 0/4/16/16, 09-13 = 1/5/7/8. The digest's zero nights are the two where nobody happened to run a full size bench by hand"
  - "proof of the record shape: `nim|meta/muse-glimmer-30b` carries `tools_when: 2026-09-12 04:47`, `last_checked: 2026-09-12 04:47`, `tools_path: proxy:bulk`, `tools_ok: True` - a real gateway verdict from that night's timer - and `when: 2026-08-13 23:35`, a month old, because no size run has touched it since"
  - "fix verified live on LXC 109 by running the installed `build_digest()` against the real store, before and after: `BEFORE NIGHTLY BENCH: 188 deployments, 1 measured today, 3 unrouted` / `AFTER NIGHTLY BENCH: 188 deployments, 8 measured today (5 tool-call, 1 big-context), 3 unrouted` - 8 matches the independently computed union for 2026-09-13"
acceptance: "the daily digest's `NIGHTLY BENCH` line reflects the measurements the nightly units actually write, so a night on which `model-bench-refresh` ran and wrote the store cannot read as `0 measured today`; verified by a real run of the installed tool against the real store producing a non-zero count"
generated_by: measurement
---

# The nightly bench was working; the digest was counting the stamp it never writes

`rig-overseer`'s daily pass filed two drafts on two consecutive nights:

    2026-09-11  NIGHTLY BENCH: 185 deployments, 0 measured today, 3 unrouted   (severity: minor)
    2026-09-12  NIGHTLY BENCH: 186 deployments, 0 measured today, 3 unrouted   (severity: major)

and escalated the second on the strength of the repetition - "the measurement pipeline did not run".

It ran. Both nights. The repetition was real and the reasoning from it was wrong, which is exactly the
failure mode the drafts' own footer warns about: an LLM wrote it from a digest, not from the system.

## What actually happens on 104

Two nightly units measure the fleet, and both measure **tool calls only**:

| unit | time | what it runs |
|---|---|---|
| `model-widen.timer` | 03:27 | `model-widen --count 8` - never-measured models |
| `model-bench-refresh.timer` | 04:40 | `model-context-bench --from-config --stale 14 --limit 12 --tools-only` |

`bench-big.json` carries three different stamps and they do not mean the same thing:

* `when` - the **size**-benchmark stamp, written by the ~30k-token payload run;
* `tools_when` - the tool-call verdict stamp;
* `last_checked` - "this record was looked at", set unconditionally by `merge_record`.

`--tools-only` sets `args.tries = 0`, and `merge_record` then deliberately refuses to write `when`:

    tried_size = bool(fresh.get("big_tries"))
    if tried_size and (answered or not transient(fresh.get("big_error"))):
        for field in ("big_ok", "big_tries", ... "when"):

That refusal is correct and is **not** what this task changes - a run that made no attempt at size is not a
verdict about size, and `rig-model-06` put that guard there on purpose.

The defect is one line up the chain, in the reader. `build_digest()` scored the day off `when` alone, so the
`NIGHTLY BENCH` line could only ever be non-zero on a day somebody ran a *full* size benchmark by hand. It
read `4 measured today` on 2026-09-10 because that night's `rig-model-06` work did exactly that. Every
unattended night since has read `0` while the bench was working normally.

Per-stamp counts against the live store, 2026-09-13:

| day | `when` | `tools_when` | `last_checked` | union (the honest number) | digest printed |
|---|---|---|---|---|---|
| 2026-09-10 | 4 | 7 | 2 | 8 | 4 |
| 2026-09-11 | 0 | 2 | 2 | **2** | **0** |
| 2026-09-12 | 0 | 4 | 16 | **16** | **0** |
| 2026-09-13 | 1 | 5 | 7 | 8 | 1 → 8 after the fix |

## The three timeline hypotheses, all negative

* **LiteLLM 1.79 → 1.99** (`rig-canvas-20`): not it. The bench's gateway verdicts on both "dead" nights came
  back `True 3/3 via proxy:plan` / `via proxy:bulk` - the proxy was answering fine across the upgrade, and
  the digest's zero has no dependency on the proxy at all, only on a JSON field.
* **the debounce / premature-verification fixes** (`rig-model-21`): not it. Those touch gateway automation's
  restart behaviour; the miscount is in a reader on a different host that makes no gateway call.
* **something that started on 2026-09-11**: not it either. The miscount is structural and has been true of
  this line since `rig-overseer` was installed on 2026-09-10 18:30. It was masked on its first day by
  coincidental hand-run bench activity, and has been wrong every day since.

## The `3 unrouted`, which both drafts also flagged

Left alone, deliberately. They are `cerebras|gemma-4-31b`, `cerebras|gpt-oss-120b` and
`cerebras|qwen-3.8-27b` - `unrouted: no gateway address for cerebras`. There is no cerebras deployment;
`unrouted` is the honest verdict, not a fault. Same distinction `rig-model-27` draws for the 91 legacy
records with no deployment.

## Its relationship to `rig-model-27` - connected, but not the same mechanism

Same job, different question, and it matters which is which:

* **`rig-model-27`** measures the *producer*: `model-bench-refresh` re-measures 1-2 routes a night out of
  188 records, because `routes_from_config()` only yields tier primaries and fb1/fb2 and `--stale 14` gates
  even those. That is a real, unresolved finding about **reach and rate**, and it needs an owner's cost
  decision (widen the fb cap, or correct the unit comment) - it is not a bug with one safe fix.
* **this task** is the *reporting* of that job: whatever the bench measured, the digest scored it against a
  stamp the bench never writes, so it printed `0`.

They meet at one point and it is worth stating plainly: **the drain rate `rig-model-27` measured from the
consumer side is not caused by anything found here, and fixing this counter does not raise it.** `1` and
`2` routes a night are the true numbers; the digest was not hiding a larger figure, it was hiding a small
one behind a zero. Anyone reading the corrected `NIGHTLY BENCH` line should still expect single-digit
tool-call counts on an unattended night, and `rig-model-27` is the file that says why.

This also means the second draft's acceptance line - "measurements for at least 50% of routed deployments
in the next run" - was never achievable by fixing the zero, and would have sent whoever picked it up
straight into `rig-model-27`'s cost decision under the impression they were fixing an outage.

## The fix

`rig/.the-nightly-bench-is-counted-by-the-wrong-stamp.py` - idempotent, `ast.parse`-validated before it
writes, `.bak-<slug>` kept, refuses to guess if the block it expects is not there, and takes an optional
path argument so it can be proven on a copy before touching the installed tool.

It counts the same stamps `model-context-bench`'s own `age_of()` treats as a check
(`last_checked or when`), plus `tools_when`, and reports which kind of measurement the day produced:

    NIGHTLY BENCH: %d deployments, %d measured today (%d tool-call, %d big-context), %d unrouted

so a night of tool-call work can never again read as a dead one. `facts["bench"]` gains `tool_call_today`
and `size_today` alongside `measured_today`, which is also the idempotency marker.

Day-boundary note, left as it was rather than widened into a timezone change: the stamps are written in
104's local time (EEST) and compared against 109's UTC date. The nightly units run 03:27 and 04:43 EEST =
00:27 and 01:43 UTC - the same calendar date either way.

## Execution log, 2026-09-13

Gateway reachable again (`pct exec 104 -- hostname` → `openwebui`), so all of the below is live, not read
off the MEGA mirror.

1. **Located the job.** `systemctl list-timers` on 104 → `model-bench-refresh.timer` (04:40, `Persistent`,
   `RandomizedDelaySec=600`) and `model-widen.timer` (03:27). Read both unit files; `model-bench-refresh`
   runs `model-context-bench --from-config --stale 14 --limit 12 --tools-only` with `OnFailure=rig-notify@`.
2. **Checked whether it ran.** `journalctl -u model-bench-refresh --since 2026-09-08`: ran on the 9th (0
   stale, nothing to do), 10th (2 measured), 11th (1 measured), 12th (2 measured). Every run finished
   `Deactivated successfully`. No `OnFailure` firing, no crash, nothing silent.
3. **Found the miscount.** Compared the digest's counter against the store's field shapes; confirmed
   `merge_record`'s `when` gate and read the per-day per-stamp counts above off the live
   `/etc/litellm/bench-big.json`.
4. **Ruled out the two suggested correlations** and the "started on the 11th" reading (above).
5. **Validated before installing.** Pushed the patch to 109, ran it against a copy of the installed tool,
   confirmed the second run says `already patched`, confirmed `ast.parse` passes, then imported both the
   unpatched and patched copies and called `build_digest()` on the real store:

       BEFORE NIGHTLY BENCH: 188 deployments, 1 measured today, 3 unrouted
       AFTER  NIGHTLY BENCH: 188 deployments, 8 measured today (5 tool-call, 1 big-context), 3 unrouted

6. **Installed and re-proved against the installed file**, not the copy: same `8 measured today (5
   tool-call, 1 big-context)`, `facts["bench"] = {'deployments': 188, 'measured_today': 8,
   'tool_call_today': 5, 'size_today': 1, 'unrouted': 3}`. Backup at
   `/usr/local/bin/rig-overseer.bak-the-nightly-bench-is-counted-by-the-wrong-stamp`.
7. **Repo copy kept in step**: `rig/.rig-overseer-18.py` and `/usr/local/bin/rig-overseer` are byte-identical
   (`md5 77cabe128945d18c0807a8e9260a7548`).
8. No live gateway state, `config.yaml`, `bench-big.json` or any `model-*` tool was modified. `.scratch/` and
   `/tmp/bench-stamp` on 109 removed. No key value was printed at any point. No git operation was performed -
   the working tree has ~40 uncommitted files from other in-flight work, so committing was left to the owner.

## Side finding, not fixed here - `rig-overseer` cannot currently write its drafts

Every `build_digest()` run tonight printed:

    [!!] cannot list /mnt/mega/free-llm/docs/TASKS: FileNotFoundError
    [!!] cannot list /mnt/mega/free-llm/docs/TASKS/done: FileNotFoundError

`/mnt/mega/free-llm` on 109 holds only `devtools-stacks` and `measurements`; `docs/` is absent. The pass
reads `bench-big.json` fine (same tree), but `docs/TASKS/proposed/` is where its whole confirmation gate
lives, and `task_movement()` is silently reporting `0 open, 0 in done/`. It wrote drafts on the 11th and
12th, so this is new - most likely fallout from the outage or from the provisioning work in flight on 109
tonight. **Not touched**, because 109's provisioning is another agent's scope and the mount is being changed
underneath. It needs an owner or that agent to restore the `docs/` half of the MEGA tree on 109, otherwise
tonight's 20:40 pass will produce a digest with no task movement in it and will be unable to file anything
it notices.
