# -*- coding: utf-8 -*-
"""Point `log.md` at the session record, and commit both plus tonight's task files.

`log.md` is the narrative diary and it is 671 KB; the session record is a separate document because it is
meant to be read in one sitting by somebody who was not here. The diary gets a pointer rather than a copy -
two texts saying the same thing drift, and the one that drifts is always the one nobody re-reads.

The commit is the point of the exercise: the rig had no history at all until tonight, and a record that
lives only in a working copy is one crash truncation away from being gone. Two files were recovered from
MEGA's version history this week for exactly that reason.
"""
import io
import os
import subprocess

ROOT = "/home/ange007/Domains/free-llm"
LOG = os.path.join(ROOT, "log.md")
MARK = "## 2026-09-10 - the rig's own record for this session"

POINTER = u"""

""" + MARK + u"""

The full account is in **`docs/SESSION-2026-09-10-rig.md`**, written separately because the conversation it
came out of drifted toward `components/pie-js` and the rig's details are the kind that do not survive a
summary. It carries every number with the command that produced it, and where a subagent reported
something, the number recorded is the one re-measured afterwards.

Headlines, so this diary is readable without opening it:

* an **ssh private key** (`serverkit-mcp/id_sk`, root on the application host under the `sk-run` forced
  command) had been in the MEGA-synced tree since 2026-08-04. Rotated end to end, old key refused,
  `stacks-backup` now refuses key material by name and by first line - it had only ever missed the `.env`
  files because a shell glob skips dotfiles.
* provider keys are **encrypted in the browser** to a pinned public key, over a new HTTPS listener on 8100
  (`crypto.subtle` does not exist on a plain-HTTP origin). There had been **no pin at all**, so a
  substituted public key in the mirror would have captured every key silently.
* the panel's **loopback write exemption is gone**: every write on both ports needs `X-Panel-Token`,
  proven through the two internal callers' own code paths.
* `/api/tasks` had been answering `[]` on a rig with six live rooms, so the review view had never had data;
  and a **working room read as `merged`** because the chip came from `ahead == 0` alone, while the agents
  produce no commits at all.
* the proxy's **background health check was 56.3% of the fleet's requests for 0.10% of its prompt tokens**,
  and it is off - but the hypothesis that it caused the lanes' 429s was **disproved** by case-control
  (3.3% of refusals inside a check window against a 3.8% baseline, and 7.1% of successes).
* **`model-plan` now refuses to write a deployment whose key name is absent** from the environment it will
  run in. The same gate refuses 916 catalogue models across 8 baskets.
* **two repositories exist**: `free-rig.git` (`b32c6fb`, 841 files) and `free-llm.git` (`0642c6f`, 101
  files, publication audit clean). This tree had no git history of any kind before tonight.

Still owed by the owner: rotating the gateway master key and the four provider keys, and the decision on
`rig-model-13` (one key for the whole fleet, so 0 of 64 808 spend rows can be traced to a room).
"""

text = io.open(LOG, encoding="utf-8", errors="replace").read()
if MARK in text:
    print("  log.md already points at the session record")
else:
    io.open(LOG, "a", encoding="utf-8", newline="\n").write(POINTER)
    print("  appended %d characters to log.md" % len(POINTER))


def git(*args):
    got = subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, text=True, timeout=300)
    return ((got.stdout or "") + (got.stderr or "")).strip()


# Only the record and the task files: the rest of the working tree is a live mirror of two hosts and
# belongs in its own commit, not smuggled into this one.
for path in ("docs/SESSION-2026-09-10-rig.md", "log.md", "docs/TASKS"):
    git("add", path)
staged = git("diff", "--cached", "--name-only")
print("=== staged for this commit")
print(staged or "(nothing)")

if staged:
    message = (
        "Record the rig's own account of 2026-09-09/10, and tonight's task files\n"
        "\n"
        "The conversation this came out of drifted toward components/pie-js, and the rig's details are the\n"
        "kind that do not survive a summary: which measurement justified which change, which reports were\n"
        "wrong in detail and how, and which decisions are still the owner's.\n"
        "\n"
        "docs/SESSION-2026-09-10-rig.md is the account; log.md gets a pointer rather than a copy, because\n"
        "two texts saying the same thing drift and the one that drifts is the one nobody re-reads.\n"
        "\n"
        "Task files in this commit: rig-model-12 (health checks, open with named remainders), rig-model-13\n"
        "(no request can be traced to a room), rig-model-14 (three deployments have no key - closed),\n"
        "rig-panel-11 (a working room read as merged - closed), and the execution log on rig-repo-05.\n"
        "\n"
        "Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
    )
    io.open("/tmp/rig-commit-message", "w", encoding="utf-8", newline="\n").write(message)
    print(git("-c", "user.name=ange007", "-c", "user.email=v.borisenko@expoplatform.com",
              "commit", "-q", "-F", "/tmp/rig-commit-message") or "(committed)")
    os.remove("/tmp/rig-commit-message")
    print("=== the commit")
    print(git("log", "--oneline", "-2"))
    print(git("show", "--stat", "--oneline", "HEAD").split("\n")[-1])
