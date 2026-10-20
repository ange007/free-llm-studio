# -*- coding: utf-8 -*-
"""Close two deny-policy gaps found and diagnosed 2026-09-15/16.

1. `mistral/mistral-large-2512` failed 13 of 13 requests in a 24h window with a structural, not transient,
   cause: `LiteLLM_SpendLogs` on the gateway carries the identical answer on every failing row -
   `error_class APIError`, `error_code 403`, Mistral's own message verbatim: "This model is not available
   in your subscription tier" (`type: tier_not_allowed`, `code: 1910`). The two sibling models on the same
   key in the same window, `ministral-3b-2512` and `ministral-8b-2512`, each served 13 requests with zero
   failures - ruling out the credential itself. See
   docs/TASKS/proposed/rig-model-2026-09-15-mistral-large-2512-is-not-in-our-subscription-tier.md.

2. `deny.minimax-m3`'s `tiers` list (added for rig-overseer-2026-09-13, re-verified 2026-09-14) denies the
   opencode-go route across seven tiers but not `reasoning-paid-value`, which `config.yaml` still names as
   the deployment for that tier. See
   docs/TASKS/proposed/rig-model-2026-09-15-reasoning-paid-value-is-outside-the-minimax-m3-deny.md.
   This is the `providers.yaml` half of that task's acceptance only - the task's other half (a re-plan
   that removes the deployment from config.yaml's model_list) is left for whoever next runs
   `model-plan --apply --write`, since that layer was being worked by another agent in parallel tonight
   and this patch does not touch config.yaml or run a re-plan.

This file is rewritten by automated timers (model-guard's min_quality tuning, model-daily-cap's counters,
model-repair's pin_head substitutions) every few minutes, so this script reads the *live* file at install
time rather than a repo snapshot that may already be stale, and only ever appends/extends - it never
rewrites a line an automated writer owns.
"""
import io
import os
import shutil
import subprocess

PATH = "/etc/litellm/providers.yaml"
BAK = PATH + ".bak-two-deny-gaps-closed-2026-09-16"

NEW_DENY_BLOCK = """  mistral-large-2512:
    # auto: rig-model-2026-09-15, diagnosed against LiteLLM_SpendLogs 2026-09-15: 13 of 13 requests in a
    # 24h window failed with the identical cause on every row - HTTP 403, Mistral's own message "This
    # model is not available in your subscription tier" (type tier_not_allowed, code 1910). The two
    # sibling models on the same key in the same window (ministral-3b-2512, ministral-8b-2512) each
    # served 13 requests with zero failures, ruling out the credential - the account is simply not
    # entitled to call this one model under the current subscription. Structural, not a daily limit: it
    # will not resolve on its own without a subscription change.
    reason: "403 tier_not_allowed (code 1910): not available in our Mistral subscription tier (2026-09-15)"
    providers:
    - mistral
"""

MARKER_INSERT_AFTER = "  minimaxai/minimax-m3:\n"
OLD_MINIMAX_TIERS_TAIL = "    - plan-paid\n"
NEW_MINIMAX_TIERS_TAIL = "    - plan-paid\n    - reasoning-paid-value\n"


def main():
    text = io.open(PATH, encoding="utf-8").read()

    if "mistral-large-2512:" in text:
        print("mistral-large-2512 deny entry already present - nothing to add for gap 1")
        added_deny = False
    else:
        idx = text.index(MARKER_INSERT_AFTER)
        text = text[:idx] + NEW_DENY_BLOCK + text[idx:]
        added_deny = True

    if "reasoning-paid-value" in text.split("minimax-m3:")[1].split("nvidia_nim/moonshotai")[0]:
        print("reasoning-paid-value already in minimax-m3's tiers - nothing to add for gap 2")
        added_tier = False
    else:
        # Only the first occurrence of this exact tail after minimax-m3's own reason line, matched by
        # the surrounding minimax-m3 block text, not a bare string replace across the whole file - other
        # deny entries may share this same tail.
        head, _, tail = text.partition("minimax-m3:")
        mid, _, rest = tail.partition(OLD_MINIMAX_TIERS_TAIL)
        if not _:
            raise SystemExit("could not find minimax-m3's tiers tail to extend - refusing")
        text = head + "minimax-m3:" + mid + NEW_MINIMAX_TIERS_TAIL + rest
        added_tier = True

    if not (added_deny or added_tier):
        print("both gaps already closed - nothing to do")
        return

    # yaml.safe_load without pulling in the whole repo's dependency set - use the system's own PyYAML,
    # already required by every other tool that reads this file on this host.
    import yaml
    yaml.safe_load(text)

    if not os.path.exists(BAK):
        shutil.copyfile(PATH, BAK)
    mode = os.stat(PATH).st_mode
    tmp = PATH + ".tmp-two-deny-gaps"
    with io.open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    print("installed: mistral-large-2512 deny=%s, minimax-m3 reasoning-paid-value=%s"
          % (added_deny, added_tier))


if __name__ == "__main__":
    main()
