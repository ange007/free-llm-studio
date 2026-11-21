#!/usr/bin/env python3
"""Point every sub-agent at the room's own LLM, because the profile path hands LiteLLM a ciphertext.

Measured inside room 902c23b8's own event stream (it issued two TaskActions of its own accord, and
they are the cleanest experiment anyone ran on this):

  subagent_type=code-explorer      model: bulk        -> is_error: True
      "Failed to execute task: Profile litellm_proxy/bulk not found in profile store."
      (that one was the pre-cd85b7f prefix bug)

  subagent_type=general-purpose    model: (absent)    -> is_error: False
      a real structured report on packages/element/src came back

`default.md` declares no `model:`, so `general-purpose` inherits the room's own LLM - already
decrypted, already authenticated - and works. Every other definition names an LLM *profile*, which is
resolved through `LLMProfileStore`, and that path hands LiteLLM the Fernet ciphertext the canvas
stores rather than the key:

      litellm.AuthenticationError: LiteLLM Virtual Key expected.
      Received=gAAA****-Xk=, expected to start with 'sk-'

The parent room authenticates fine on the same request, so the decryption happens on the room's agent
path and not on the sub-agent's. That is a canvas defect, filed as
`room-delegation-04-the-subagent-runs-and-gets-the-encrypted-key`, and not ours to patch.

So: `model: inherit` on all seven, which is the one configuration proven to work today.

What this costs and what it keeps, stated plainly so nobody restores the profiles by accident:

  LOST  - the cheap-model saving. A sub-agent now runs on whatever lane the room runs on.
          `max_budget_per_run` was already inert here (every candidate model is priced 0 on this
          gateway, confirmed by a stats event reading accumulated_cost: 0.0).
  KEPT  - the part that actually matters for the failure this was built to fix. Room 902c23b8 died on
          MaxIterationsReached having spent 263 terminal calls reading and changed no source. A
          sub-agent's reads do not enter the room's context and do not spend the room's steps; only
          its summary returns. `max_iteration_per_run` still caps it, and that cap is real.

Reverse this file once the canvas decrypts profile keys for sub-agents, and the cost saving comes back
for free.

Idempotent: re-running makes no further change.
"""

import hashlib
import os
import re
import shutil
import sys

SLUG = "subagents-inherit-the-rooms-key-until-the-profile-path-decrypts"

NOTE = (
    "# `inherit` = the room's own LLM, already decrypted. Naming a profile here instead sends\n"
    "# LiteLLM the stored Fernet ciphertext (\"Virtual Key expected. Received=gAAA...\") and every\n"
    "# delegation fails. Proven both ways in room 902c23b8. See room-delegation-04.\n"
)

# the comment this replaces, left by the pass that fixed the earlier litellm_proxy/ prefix bug
STALE = re.compile(
    r"^# Profile name, not a gateway model id[^\n]*\n", re.M)
MODEL = re.compile(r"^model:[ \t]+(?!inherit)(\S+)[ \t]*$", re.M)


def patch_one(path):
    src = open(path, encoding="utf-8").read()
    if "model: inherit" in src and NOTE.splitlines()[0] in src:
        return None, None

    out = STALE.sub("", src)
    hit = MODEL.search(out)
    if not hit:
        return None, None
    was = hit.group(1)
    out = MODEL.sub(NOTE + "model: inherit", out, count=1)

    mode = os.stat(path).st_mode
    backup = "%s.bak-%s" % (path, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    tmp = path + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(out)
    os.chmod(tmp, mode & 0o7777)
    os.replace(tmp, path)

    live = open(path, encoding="utf-8").read()
    assert "model: inherit" in live, "%s: the change is not live" % path
    assert not MODEL.search(live), "%s: another non-inherit model line remains" % path
    return was, hashlib.md5(live.encode()).hexdigest()


def main():
    roots = sys.argv[1:] or ["/root/.openhands-canvas/agents"]
    changed = 0
    for root in roots:
        if not os.path.isdir(root):
            print("skip (no such directory): %s" % root)
            continue
        for name in sorted(os.listdir(root)):
            if not name.endswith(".md") or name == "README.md":
                continue
            path = os.path.join(root, name)
            was, digest = patch_one(path)
            if was:
                changed += 1
                print("  %-22s %-8s -> inherit   md5 %s" % (name, was, digest))
            else:
                print("  %-22s unchanged" % name)
    print("changed: %d" % changed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
