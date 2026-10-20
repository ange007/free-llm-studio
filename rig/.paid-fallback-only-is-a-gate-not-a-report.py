#!/usr/bin/env python3
"""`paid_fallback_only` was a promise nothing compared to the file, and a spent purse changed nothing.

Satisfies the acceptance of
`docs/TASKS/proposed/rig-model-2026-09-22-paid-fallback-only-is-not-enforced-and-a-spent-purse-is-the-head-of-two-lanes.md`:

  * *"a config in which a lane named by `paid_fallback_only` carries a paid deployment at anything other
    than the tail of its chain is refused before it is applied, and named - proven by constructing that
    config under `--dry-run` and showing the refusal"*;
  * *"with the purse over its ceiling, a lane whose head is that paid service is not dispatched onto, or
    is re-planned off it"*.

Measured on the gateway 2026-09-22 14:20 EEST, worse than the task file recorded at 09:11: **all three**
lanes the policy names - `code`, `reasoning`, `review` - were led by `opencode-go` at weight 20 against 1,
i.e. 95.2% of each lane, onto a subscription window at `purse: monthly 100.0%` against its published
`ceiling_percent: 85`. Across the 40 config snapshots in `/etc/litellm/.git` the paid service leads a
named lane in 28 of them; it is not a one-off.

**How it got to the head, found rather than guessed.** `chain_for` places paid behind free correctly and
then `smart_first` lifts it straight back:

    flat = set(pol.get("flat_rate_providers") or ())     # {'opencode-go'}
    paid = {p for p, ok in (pol.get("paid") or {}).items() if ok and p not in flat}   # -> empty

so on a lane in `smart_first_tiers` the highest-rated model wins first place and the subscription is not
counted as paid at all. Its own comment says *"The purse is bounded elsewhere (purse_capacity + the tier's
capacity floor)"* - and that bound does not exist for the model that led the lane: `purse_capacity()`
returns `None` for the subscription's **free band** (no `purse_in` price), and measured the window against
100% rather than against the published ceiling.

Five changes, all in `model-plan`:

 1. `lane_chain` / `chain_rank` / `paid_fallback_violations` - the check, over the whole chain (head by
    weight, then `-fb1`, `-fb2`, ...) rather than the primary only, asking `basket_of_entry()` which
    **service** a deployment spends. That is the fix made twice already today in `model-usage-json`
    (7de74d8) and `llm-stats` (a1917b0), and this reuses `model-plan`'s own resolver rather than adding a
    fourth copy of it. Proven: with `fast` (`openai/codestral-latest` on `https://api.llm7.io/v1`) named
    in `paid_fallback_only`, it is **not** flagged - a prefix check would flag it, because `openai/` is the
    paid subscription fifteen times and a free account twice in the same file. The local model is rank 2,
    behind paid, because *"a chain never ends on a provider that can run out - the local model is the
    floor, always last"* is this file's own opening rule. A lane with no free deployment at all is not an
    offence: that is an empty free pool, already said out loud by `chain_for`, and refusing it would leave
    the lane un-replanned rather than free.
 2. `paid_to_the_tail` - repair before refusal. Only payloads move between slots; `model_name`s, weights
    and every `router_settings.fallbacks` row that names them stay put, so nothing downstream learns of
    it. A lane that can be made legal is made legal; a config that is never written is an outage of its
    own.
 3. The write path calls both, last, after the pruner, the standbys and the aliases - the position a lane
    is written with is the only position that matters - and refuses exactly the way the lane-never-empty
    guard beside it already refuses, leaving the live config untouched and telling `rig-notify`.
 4. `--dry-run CONFIG` - the gate over a file, planning nothing and writing nothing.
 5. The purse gets a consequence. `purse_windows()` reads `usage.json`'s `limits.rows`, the published row
    that carries the percentage **and** the ceiling and names the account (`lane: opencode-go`) - the same
    row `rig-autodispatch`'s `budget_ok()` reads, so the two cannot disagree. `spent_purses()` turns it
    into a verdict; `purse_capacity()` now measures what is left against the ceiling; and a basket over
    its ceiling plans at zero capacity for **every** model of the subscription, free band included,
    because the service refuses the free band too. `smart_first` stops treating a flat rate as free on a
    `paid_fallback_only` lane and on a spent purse.

Proven before install with the candidate file at `/tmp/pfo/model-plan` on the gateway:

    --dry-run on the live config          REFUSED, 6 deployments named across code/reasoning/review
    --dry-run after paid_to_the_tail()    ok, not refused                      (the negative case)
    --dry-run with paid put back at        REFUSED, 1 deployment named on review alone
      step 2 of `review` only
    --dry-run with a paid head on `plan`  ok, not refused - `plan` is not in paid_fallback_only
    spent_purses() at 80/84.9/85/90%      not spent, not spent, spent, spent   (the ceiling binds at 85)
    model-plan --check --tier reasoning   "opencode-go has spent its purse (monthly 100.0% of a 85%
                                           ceiling) - its models plan at zero capacity and do not lead"

This installs the tool only. The change reaches `config.yaml` at the next `model-plan --apply --write`,
which `model-daily-cap`, `model-guard` and `model-repair` each run on their own timers. Paying a restart
now is a decision, and this script does not take it.

Idempotent: a no-op once the live file is this exact copy.
"""
import ast
import hashlib
import io
import os
import subprocess
import sys

HOST = "root@192.168.1.162"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/litellm/model-plan"
REMOTE = "/usr/local/bin/model-plan"
SLUG = "paid-fallback-only-is-a-gate-not-a-report"
BAK = REMOTE + ".bak-" + SLUG
MARKER = "paid_fallback_only` as a gate on the file"


def ssh(command, check=True):
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY, HOST, command],
        capture_output=True, text=True, timeout=300)
    if check and result.returncode != 0:
        sys.exit("ssh failed (%d): %s%s" % (result.returncode, result.stdout, result.stderr))
    return (result.stdout or "") + (result.stderr or "")


def main():
    source = io.open(LOCAL, encoding="utf-8").read()
    ast.parse(source)
    if MARKER not in source:
        sys.exit("the repo copy does not carry the change - refusing to install it")
    want = hashlib.md5(source.encode("utf-8")).hexdigest()
    print("repo copy parses and carries the change, md5 %s" % want)

    live = ssh("md5sum %s" % REMOTE).split()[0]
    if live == want:
        print("the live file is already this exact copy - nothing to do (idempotent)")
    else:
        mode = ssh("stat -c %%a %s" % REMOTE).strip().splitlines()[-1]
        print("live md5 %s, mode %s - backing up" % (live, mode))
        ssh("cp -a %s %s" % (REMOTE, BAK))
        if subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "-i", IDENTITY, LOCAL,
                           "%s:%s.incoming" % (HOST, REMOTE)], timeout=300).returncode:
            sys.exit("scp failed")
        ssh("python3 -c \"import ast,io; ast.parse(io.open('%s.incoming').read())\"" % REMOTE)
        ssh("mv %s.incoming %s && chmod %s %s" % (REMOTE, REMOTE, mode, REMOTE))

    print(ssh("md5sum %s %s" % (REMOTE, BAK)).strip())
    if ssh("grep -c '%s' %s" % (MARKER, REMOTE)).strip() == "0":
        sys.exit("the live file does not carry the change after install")
    if ssh("md5sum %s" % REMOTE).split()[0] != want:
        sys.exit("the live file is not the repo copy after install")
    if ssh("md5sum %s" % REMOTE).split()[0] == ssh("md5sum %s" % BAK).split()[0]:
        sys.exit("the live file is identical to its backup - nothing was installed")
    print("live file carries the change and differs from its backup")
    print(ssh("%s --help 2>&1 | grep -A3 dry-run" % REMOTE))


if __name__ == "__main__":
    main()
