#!/usr/bin/env python3
"""A deny gets a lifetime, re-measures itself, and comes back as a fallback before it comes back at all.

Measured on the gateway 2026-09-21. `/etc/litellm/providers.yaml` carries **30 deny entries**, the oldest
dated 2026-08-11, and *nothing that runs on this rig can remove any of them* unless it is `temporal`.
The nightly unit says so in its own description - `model-deny-recheck.service - Нічна перевірка
структурних заборон у політиці (нічого не знімає)` - and means it: `model-daily-cap --recheck` probed,
wrote the outcome into the entry, and left it. So a deny outlived the condition that justified it, and
the rig could only ever narrow its own pool of models.

The live case that prompted this, measured from `LiteLLM_SpendLogs` the same day. The `opencode-go`
account as a whole: **847 calls, 847 successes, 0 failures on 2026-09-21**, after 09-15..09-20 at 0
successes out of 209. The provider is plainly back, and both of today's agent rooms ran on lanes it heads.

But the deny is not on the provider - it is on **`minimax-m3` scoped to `providers: [opencode-go]`**, and
that exact route tells a different story:

    openai/minimax-m3 via https://opencode.ai/zen/go/v1, by day
      09-16  3 calls  0 ok      09-19  2 calls  0 ok      09-20  1 call  0 ok      09-21  1 call  1 ok

**One success in seven days.** A provider-level recovery is not a model-level recovery, and lifting on the
provider's numbers would re-admit a route that has failed six of its last seven calls. That distinction is
the whole design of the bar below, and the new code refuses this lift on the live policy today.

While measuring it, the deny's own cited evidence turned out to be misattributed - see the task file this
commit adds for the full table. In short: the 100%-failure days it quotes (09-07 156/156 failed, 09-08
16/16, 09-09 11/11, 09-10 8/8) belong to `nvidia_nim/minimaxai/minimax-m3` on the **NIM** route, which the
entry explicitly said it was *not* denying; the opencode-go route succeeded on every one of those days
(6/6, 3/3, 2/2, 1/1). The entry also reads "09-13 was 27/34 failed" where the log says 34 calls and 27
successes. The genuine failures at that scope are 09-16..09-20, after the entry was written.

What this installs into `model-daily-cap` (which is what `model-deny-recheck.service` runs):

  * **`recheck_after` becomes the lifetime.** Already on 20 of the 30 entries, already a date, already
    what the nightly unit reads - so no migration and no second date to disagree about. On the day it
    arrives, a `structural` deny is re-measured and lifted if it has earned it.
  * **`recheck_after: never` marks a deny permanent**, for a ban that is not a measurement of health -
    `mistral-large-2512`'s `403 tier_not_allowed` is the live example. `kind: policy` is permanent
    already and keeps both its locks.
  * **The bar is evidence of success at the scope the deny names**, never the absence of failure: 20
    successes over at least 2 distinct days at 95% or better in 7 days, and no all-failure day in the
    last 3. 23 of the 30 live entries have no rows in the log at all, so a "no failures lately" rule
    would have lifted all 23 on its first night.
  * **`capability` is excluded and cannot be lifted this way.** Run the bar over the live policy and
    three capability entries clear it outright - `codestral-2508` 198/198, `nemotron-3-nano-omni`
    122/128, `muse-glimmer-30b` 28/28 - while their recorded reasons are "prose at agent request size",
    "answers with non-text tokens on agent work" and "does not call tools". The gateway scores a call
    that returned prose instead of a tool call as a success, so this evidence cannot see the thing they
    are denied for.
  * **A second door for the 23 entries with no traffic**, which is the deadlock: a denied model is pruned
    out of the config and called by nobody, so it can never earn the evidence that would un-deny it. A
    liveness probe on **three separate days** (the owner's own «декілька днів підряд») opens it. One
    failed probe throws the streak away.
  * **The first re-admission is provisional**: the model returns into `agent_unfit`, not into the open.
    `model-plan` already moves an `agent_unfit` model below the fit ones in every agent chain and refuses
    it as a pinned head, and `policy-drift` already reports one found at a head - so a route that has
    just come back carries real traffic as a fallback and no lane depends on it.
  * **`check_relapse` runs on every pass** (every 30 minutes, not just nightly; it spends no requests)
    and puts the ban straight back when the failures resume, with twice the previous horizon.
  * Every line written carries `# auto: model-deny-recheck on <date>`, and a lift or a re-deny is
    announced through `rig-notify` and triggers the rebuild, since both move the routing.

Proven before install (`rig/.deny-lifetime-demo.py` - scp it to the gateway and run it there; it needs
the live database and the live registry, and it writes nothing outside memory):
a structural deny expired yesterday is lifted on 1241 of 1241 real successes; the same evidence lifts
nothing when the entry says `recheck_after: never`, when it has no `recheck_after`, when it is not due,
when it is `capability`, when it is `policy`, or when it carries no `kind`; three stubbed probe answers on
three days lift, two answers then a refusal do not; a real failing route (`whisper-large-v3-turbo` on
groq, 0 of 57) is re-denied with the horizon doubled; the second run is byte-identical; and all 30
pre-existing deny entries and all 4 `agent_unfit` entries come through unchanged.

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
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/litellm/model-daily-cap"
REMOTE = "/usr/local/bin/model-daily-cap"
SLUG = "a-deny-that-never-expires-is-a-rig-that-forgets"
BAK = REMOTE + ".bak-" + SLUG
MARKER = "def lift_verdict("
UNIT = "/etc/systemd/system/model-deny-recheck.service"
OLD_DESC = "Description=Нічна перевірка структурних заборон у політиці (нічого не знімає)"
NEW_DESC = ("Description=Нічна перевірка структурних заборон: знімає ту, що довела роботу "
            "(умовно, лише як fallback)")


def ssh(command, check=True):
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY, HOST, command],
        capture_output=True, text=True, timeout=180)
    if check and result.returncode != 0:
        sys.exit("ssh failed (%d): %s%s" % (result.returncode, result.stdout, result.stderr))
    return (result.stdout or "") + (result.stderr or "")


def main():
    source = io.open(LOCAL, encoding="utf-8").read()
    ast.parse(source)                                    # never ship a file that does not parse
    if MARKER not in source:
        sys.exit("the repo copy does not carry the change - refusing to install it")
    want = hashlib.md5(source.encode("utf-8")).hexdigest()
    print("repo copy parses, carries `%s`, md5 %s" % (MARKER.strip("("), want))

    live_md5 = ssh("md5sum %s" % REMOTE).split()[0]
    if live_md5 == want:
        print("the live file is already this exact copy - nothing to do (idempotent)")
    else:
        # The mode is read before and restored after: this file is executable and a scp of a fresh path
        # would not necessarily be.
        mode = ssh("stat -c %%a %s" % REMOTE).strip().splitlines()[-1]
        print("live md5 %s, mode %s - backing up to %s" % (live_md5, mode, os.path.basename(BAK)))
        ssh("cp -a %s %s" % (REMOTE, BAK))
        if subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "-i", IDENTITY, LOCAL,
                           "%s:%s.incoming" % (HOST, REMOTE)], timeout=180).returncode:
            sys.exit("scp failed")
        # Parsed again on the host, with the host's own interpreter, before it becomes the live file.
        ssh("python3 -c \"import ast,io; ast.parse(io.open('%s.incoming').read())\"" % REMOTE)
        ssh("mv %s.incoming %s && chmod %s %s" % (REMOTE, REMOTE, mode, REMOTE))

    after = ssh("md5sum %s %s" % (REMOTE, BAK))
    print(after.strip())
    if ssh("grep -c '%s' %s" % (MARKER, REMOTE)).strip() == "0":
        sys.exit("the live file does not carry the change after install")
    live_now = ssh("md5sum %s" % REMOTE).split()[0]
    back_now = ssh("md5sum %s" % BAK).split()[0]
    if live_now != want:
        sys.exit("the live file is not the repo copy after install")
    if live_now == back_now:
        sys.exit("the live file is identical to its backup - nothing was actually installed")
    print("live file carries the change and differs from its backup")

    # `--help` is the cheapest proof the module imports end to end on the host's interpreter.
    print(ssh("%s --help 2>&1 | head -6" % REMOTE))

    # The unit's description was the clearest statement of the behaviour this replaces, so it is the
    # thing most likely to mislead the next reader of `systemctl status`.
    unit = ssh("cat %s" % UNIT)
    if OLD_DESC in unit:
        ssh("cp -a %s %s.bak-%s" % (UNIT, UNIT, SLUG))
        ssh("python3 - <<'EOF'\n"
            "import io\n"
            "p = %r\n"
            "s = io.open(p, encoding='utf-8').read()\n"
            "s = s.replace(%r, %r)\n"
            "io.open(p, 'w', encoding='utf-8').write(s)\n"
            "EOF" % (UNIT, OLD_DESC, NEW_DESC))
        ssh("systemctl daemon-reload")
        print("unit description updated: it no longer says the re-check removes nothing")
    else:
        print("unit description already updated (idempotent)")
    print(ssh("systemctl cat model-deny-recheck.service | head -4"))


if __name__ == "__main__":
    main()
