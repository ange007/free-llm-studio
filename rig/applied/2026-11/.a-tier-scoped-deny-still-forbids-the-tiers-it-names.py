#!/usr/bin/env python3
"""A deny scoped to tiers kept serving the very lanes it named, and two tools disagreed about it.

`model-plan`'s pruner and `policy-drift` have read the same YAML two ways since both were written, and
`rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back.md` section 3 filed it
as unresolved: *"One of the two is wrong and it is not obvious which."*

  * `model-plan` skipped a tier-scoped deny entirely when pruning deployments, reasoning that *a deny
    scoped to particular tiers is a statement about lanes, not about the model existing*;
  * `policy-drift` counted a deployment whose lane sits inside that deny's `tiers:` as a live violation.

**Settled in favour of `policy-drift`.** The principle `model-plan` states is right and is kept - a
tier-scoped deny must not delete the model's deployments on *other* lanes. What was wrong is that it
dropped the whole question instead of asking it per row, and a `model_list` row's `model_name` **is** a
lane name. Keeping a row whose lane is inside the scope keeps the model serving exactly the lane it is
denied on, which no reading of the entry supports. Selection (`denied()`) already refuses such a
candidate; this is the pruner catching up, so a row written before a deny cannot outlive it.

Measured on the gateway 2026-09-21, the live case:

  * `minimax-m3` is denied on `providers: [opencode-go]` for eight lanes including `reasoning-paid-value`;
  * `config.yaml` served `reasoning-paid-value` -> `openai/minimax-m3` via `https://opencode.ai/zen/go/v1`;
  * that route has **1 success in its last 7 calls** (09-16 0/3, 09-19 0/2, 09-20 0/1, 09-21 1/1);
  * `policy-drift` reported it as a divergence and was right to.

It cannot empty a lane. `reasoning-paid-value` is not in the policy's `tiers:` (`bulk, code, fast, plan,
plan-paid, reasoning, review`) and has taken **0 calls in 30 days**, so it is an orphan alias rather than
a lane. `model-plan`'s own lane-never-empty guard takes `lanes = set(plan) | set(pol["tiers"])` and this
alias is in neither, so it lands in the branch whose comment already describes exactly this change:
*"Not a lane, so not an outage - but an alias ... the pause and deny filters above remove those
deliberately. Said, not refused."*

Proven before install with the candidate file on the gateway, `model-plan --apply --no-verify` (builds
`config.yaml.proposed`, writes nothing live, spends no probes):

    removed 1 deployment(s) of denied model(s): reasoning-paid-value (minimax-m3)
    1 alias(es) this config no longer serves: reasoning-paid-value

and no lane was refused. This installs the tool only; the change reaches `config.yaml` at the next
`model-plan --apply --write`, which `model-guard`, `model-daily-cap` and `model-autoroute` all run on
their own timers. Paying a restart now is a decision, and this script does not take it.

Idempotent: a no-op once the marker is present.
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
BAK = REMOTE + ".bak-a-tier-scoped-deny-still-forbids-the-tiers-it-names"
MARKER = "pruner catching up with selection"


def ssh(command, check=True):
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY, HOST, command],
        capture_output=True, text=True, timeout=180)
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
                           "%s:%s.incoming" % (HOST, REMOTE)], timeout=180).returncode:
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
    print(ssh("%s --help 2>&1 | head -3" % REMOTE))


if __name__ == "__main__":
    main()
