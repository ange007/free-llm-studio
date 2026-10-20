#!/usr/bin/env python3
"""`rig-health` and `chain-audit` decided "paid" from `primary.split("/")[0] == "openai"`, on both counts wrong.

`/etc/litellm/config.yaml` writes fifteen deployments on the paid opencode.ai subscription and two on the
free llm7 account, all as `openai/<model>` with an `api_base`, so the prefix cannot tell the two accounts
apart - measured: `fast`'s primary is `openai/codestral-latest` on `https://api.llm7.io/v1`, free, and the
OLD `rig-health` printed `tier fast is led by a paid model (codestral-latest)` for it, on a synthetic lane
that is otherwise identical to how `fast` is actually written in the live config. And because the check
read only `primary`, a paid deployment sitting at step 2 of a `paid_fallback_only` lane - ahead of a later
free step - passed both tools clean: OLD `chain-audit` on a `review` fixture (free primary, paid opencode.ai
at `review-fb1`, free llm7 at `review-fb2`) printed no violation for `review` at all.

This exact conflation was fixed three times today - `model-plan`'s own `basket_of_entry()` (the original),
`model-usage-json`'s `endpoint_host()`/`AS_POLICY_BY_HOST` (7de74d8), `llm-stats` (a1917b0) - and `model-plan
--dry-run CONFIG` now asks the whole question (endpoint identity, whole chain) as a standing gate. Rather
than growing a fourth and fifth copy of `basket_of_entry()`/`lane_chain()` in tools that do not otherwise
touch YAML deployment structure, both files now shell out to that gate once per run and fold its answer,
per lane, into the report they already print. `rig-health`'s own contract is unchanged: a `paid_fallback_only`
violation is a `problems` entry (data), only a `model-plan --dry-run` that cannot be run at all is an `errors`
entry (the unit fails). `chain-audit` has no separate error channel, so a failed call becomes a rule
violation instead of a silent gap.

Proven on the gateway with real fixtures under /tmp/rhca-proof (deleted after), and the real installed
model-plan:

  fast (openai/codestral-latest, api.llm7.io, free) named in paid_fallback_only:
    OLD rig-health/chain-audit : "tier fast is led by a paid model (codestral-latest)"      (false positive)
    NEW rig-health/chain-audit : not flagged; model-plan --dry-run says "ok", exit 0

  review (free primary -> openai/glm-5.2 @opencode.ai at step 2 -> free llm7 at step 3):
    OLD rig-health/chain-audit : no mention of review at all                                (false negative)
    NEW rig-health/chain-audit : "review: openai/glm-5.2 (opencode-go) at step 2, while
                                   openai/codestral-latest is still free at step 3"

  the real live config (code/reasoning carry opencode-go at the tail, review is a single free
  deployment - a genuinely clean set of paid_fallback_only lanes):
    NEW rig-health   : catalogue/dup-route/tool-call findings unchanged, no paid_fallback_only line
    NEW chain-audit  : dup-route and unmeasured-tool-call findings unchanged, no paid_fallback_only line

Tool only; nothing in config.yaml or providers.yaml is touched. rig-health.service (rig-health then
chain-audit, `OnFailure=` wired) is unaffected beyond what it prints; its 06:10 daily timer is not disturbed
by this install.

Idempotent: a no-op once both live files are these exact copies.
"""
import ast
import hashlib
import io
import os
import subprocess
import sys

HOST = "root@192.168.1.162"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
SLUG = "rig-health-chain-audit-ask-the-endpoint-not-the-primary"
PAIRS = [
    ("/home/ange007/Domains/free-llm/devtools-stacks/litellm/rig-health",
     "/usr/local/bin/rig-health",
     "def paid_fallback_offences():"),
    ("/home/ange007/Domains/free-llm/devtools-stacks/litellm/chain-audit",
     "/usr/local/bin/chain-audit",
     "def paid_fallback_offences():"),
]


def ssh(command, check=True):
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY, HOST, command],
        capture_output=True, text=True, timeout=300)
    if check and result.returncode != 0:
        sys.exit("ssh failed (%d): %s%s" % (result.returncode, result.stdout, result.stderr))
    return (result.stdout or "") + (result.stderr or "")


def install_one(local, remote, marker):
    source = io.open(local, encoding="utf-8").read()
    ast.parse(source)
    if marker not in source:
        sys.exit("%s: the repo copy does not carry the change - refusing to install it" % local)
    want = hashlib.md5(source.encode("utf-8")).hexdigest()
    print("%s: repo copy parses and carries the change, md5 %s" % (os.path.basename(local), want))

    bak = remote + ".bak-" + SLUG
    live = ssh("md5sum %s" % remote).split()[0]
    if live == want:
        print("%s: the live file is already this exact copy - nothing to do (idempotent)"
              % os.path.basename(remote))
    else:
        mode = ssh("stat -c %%a %s" % remote).strip().splitlines()[-1]
        print("%s: live md5 %s, mode %s - backing up" % (os.path.basename(remote), live, mode))
        ssh("cp -a %s %s" % (remote, bak))
        if subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "-i", IDENTITY, local,
                           "%s:%s.incoming" % (HOST, remote)], timeout=300).returncode:
            sys.exit("scp failed for %s" % local)
        ssh("python3 -c \"import ast,io; ast.parse(io.open('%s.incoming').read())\"" % remote)
        ssh("mv %s.incoming %s && chmod %s %s" % (remote, remote, mode, remote))

    print(ssh("md5sum %s %s" % (remote, bak)).strip())
    # -F: a literal-string search, so the marker's own parentheses need no BRE/ERE escaping games.
    count = ssh("grep -cF '%s' %s" % (marker, remote), check=False).strip()
    if count in ("", "0"):
        sys.exit("%s: the live file does not carry the change after install" % remote)
    if ssh("md5sum %s" % remote).split()[0] != want:
        sys.exit("%s: the live file is not the repo copy after install" % remote)
    return want


def main():
    for local, remote, marker in PAIRS:
        install_one(local, remote, marker)

    # Post-install assertion: run both installed tools for real against the live config, and confirm
    # neither raises and both still print. (Their exit codes are data, not pass/fail, by their own
    # documented contract - `rig-health` returns 0 even when `problems` is non-empty.)
    out = ssh("/usr/local/bin/rig-health; echo RC=$?; /usr/local/bin/chain-audit; echo RC=$?")
    print(out)
    if "Traceback" in out:
        sys.exit("a Traceback appeared in a real run after install")
    print("both tools ran for real against the live config with no traceback")


if __name__ == "__main__":
    main()
