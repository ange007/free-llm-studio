#!/usr/bin/env python3
"""`model-guard` probes the agent lanes (`code`, `review`, `reasoning`, `plan`) at agent request size
(`PROBE_TOKENS` = `AGENT_REQUEST_TOKENS`, currently 46,000 tokens, with tools offered) and never noticed
when two of those lanes are the same request.

Measured on the gateway 2026-09-21, reading `/etc/litellm/config.yaml` directly - the file `served_now()`
already reads - the four `LANES` resolve to these heads (the first `model_list` entry for each `model_name`,
the one carrying `weight: 20` against a paired low-weight duplicate's `1`, so the one LiteLLM's
simple-shuffle router answers from almost every time):

    code       openrouter/openrouter/free
    review     openai/glm-5.3-flash   (api_base, drop_params, max_tokens: 16384, timeout: 300, rpm: 30, ...)
    reasoning  openai/glm-5.3
    plan       openai/glm-5.3-flash   (byte-identical litellm_params to review's)

`review` and `plan` are the same model *and* the same params - a probe of one genuinely answers for the
other, and `measure()`'s full sweep was asking both anyway: one of its four ~46k-token requests, every
scheduled pass, proved something the pass had already proved. `rotate()`'s single-lane-per-pass rotation
carries the same duplication spread across passes instead of concentrated in one.

The trap a naive fix (dedup by model name) gets wrong, also measured against the same config: `bulk` and
`smart-reserve` both resolve to `nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b`, but `smart-reserve` carries
`rpm: 1`, `timeout: 150` and `max_tokens: 8192` where `bulk` has none of the first, `timeout: 120` and no
third. A probe of `bulk` does not answer for `smart-reserve` - the `rpm: 1` limit alone can make one fail
where the other passes. Deduping by model name would have collapsed this pair too and silently stopped
proving one of them works. (`bulk` and `smart-reserve` are not in model-guard's `LANES` today, so this pair
is not something this patch changes the probing of - it is the case that proves the fingerprint has to
include params, not just the model id; verified directly against the live config with no provider call:
`review`/`plan` share a fingerprint, `bulk`/`smart-reserve` do not, despite sharing a model id.)

What this installs, in `model-guard` only:

  - `head_params(lane)` / `fingerprint(lane)`: read the head deployment's full `litellm_params` from
    `/etc/litellm/config.yaml` (not just its `model:`) and turn (model, params) into a comparable key.
  - `measure()`: probes each lane once per *distinct* fingerprint. A lane whose fingerprint was already
    proved this sweep is not silently skipped - its row is filed with `answered_by` set to the lane that was
    actually asked, so it still carries a verdict, timing and served model in `guard.json`.
  - `rotate()`: the same dedup, scoped to one lap of `LANES` (`state["rotate_lap_fp"]`, reset whenever the
    rotation index wraps back to 0) - so a lane that shares a fingerprint with one already asked earlier in
    the same lap is attributed instead of spending its own turn's probe.

`llm-verify` is deliberately left alone. Its own comment records rig-model-14: `plan`, `plan-fb1` and
`plan-paid-fb1` answered `500 ... Missing credentials` while other lanes on the same models were fine, and
86% of that day's refusals were on that lane alone - proof that an alias can fail independently of the model
behind it, which is exactly the property a dedup-by-model would hide. `llm-verify`'s calls are also a "say
ok" with no tools at trivial size, not the expensive probe this measurement is about.

Idempotent: installs `model-guard` from the repo mirror only if the live file's md5 still matches what this
script was written against and does not already carry the marker; a second run is a no-op.
"""
import ast
import hashlib
import os
import subprocess
import sys

HOST = "root@192.168.1.162"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
REPO = "/home/ange007/Domains/free-llm/devtools-stacks/litellm"

NAME = "model-guard"
REMOTE = "/usr/local/bin/model-guard"
MODE = "755"
MARKER = "def fingerprint(lane):"
EXPECT_PRE_MD5 = "3fcdbf2d68dadb7640cf479641cbabe7"


def ssh(cmd, timeout=120):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                           "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=timeout)


def scp(local, remote_tmp, timeout=120):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                           local, "%s:%s" % (HOST, remote_tmp)], capture_output=True, text=True,
                          timeout=timeout)


def md5_of(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def main():
    ping = ssh("echo ok")
    if ping.returncode != 0 or "ok" not in ping.stdout:
        print("could not reach %s: %s" % (HOST, ping.stderr), file=sys.stderr)
        return 1

    local = os.path.join(REPO, NAME)
    src = open(local, encoding="utf-8").read()
    ast.parse(src)                                                   # the repo copy must be valid Python
    if MARKER not in src:
        print("REFUSING: the local repo copy does not carry the marker %r - nothing to install" % MARKER,
              file=sys.stderr)
        return 1

    exists = ssh("test -e %s && echo yes || echo no" % REMOTE)
    if exists.stdout.strip() != "yes":
        print("REFUSING: expected %s to exist live, but it does not" % REMOTE, file=sys.stderr)
        return 1

    already = ssh("grep -c -- %s %s || true" % (repr(MARKER), REMOTE))
    if already.stdout.strip().isdigit() and int(already.stdout.strip()) > 0:
        print("nothing to do - %s already carries the fingerprint dedup" % NAME)
        return 0

    live_md5 = ssh("md5sum %s | cut -d' ' -f1" % REMOTE).stdout.strip()
    if live_md5 != EXPECT_PRE_MD5:
        print("REFUSING: live md5 %s does not match the pre-patch md5 %s this script was written against "
              "- the live file moved since; re-derive the patch against it" % (live_md5, EXPECT_PRE_MD5),
              file=sys.stderr)
        return 1

    bak = REMOTE + ".bak-lane-twin-head"
    backup = ssh("test -e %s || cp -p %s %s" % (bak, REMOTE, bak))
    if backup.returncode != 0:
        print("REFUSING: backup failed: %s" % backup.stderr, file=sys.stderr)
        return 1

    tmp = "/tmp/%s.lane-twin-head-install" % NAME
    up = scp(local, tmp)
    if up.returncode != 0:
        print("REFUSING: scp failed: %s" % up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open(%r, encoding='utf-8').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, MODE, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("REFUSING: install failed: %s" % install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c -- %s %s || true" % (repr(MARKER), REMOTE))
    if not after.stdout.strip().isdigit() or int(after.stdout.strip()) < 1:
        print("post-install verify failed - the live file does not carry the marker", file=sys.stderr)
        return 1

    after_md5 = ssh("md5sum %s | cut -d' ' -f1" % REMOTE).stdout.strip()
    bak_md5 = ssh("md5sum %s | cut -d' ' -f1" % bak).stdout.strip()
    if after_md5 == bak_md5:
        print("live file is unchanged after install - refusing to call this a success", file=sys.stderr)
        return 1

    print("  %s: installed and verified (live md5 %s -> %s)" % (NAME, bak_md5, after_md5))
    print("done - a timer-driven oneshot, nothing to restart; litellm.service was not touched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
