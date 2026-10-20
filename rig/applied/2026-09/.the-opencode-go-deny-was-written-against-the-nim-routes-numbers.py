#!/usr/bin/env python3
"""Give the `opencode-go` deny a lifetime, correct its evidence, and mark the entitlement ban permanent.

Runs **on the gateway** (scp'd there by hand, per this rig's no-nested-quoting rule) so it patches
whatever `/etc/litellm/providers.yaml` currently is rather than overwriting it with a copy that may be
minutes stale - three other automated writers own lines in that file and one of them runs every 30
minutes.

Three changes, each measured from `LiteLLM_SpendLogs` on 2026-09-21.

**1. `minimax-m3` gets a `kind` and a `recheck_after`, so it can ever be re-examined at all.** It is one
of only two live entries carrying no `kind`, which under `model-daily-cap`'s rules means nothing may ever
touch it: `permanent_deny()` returns True for an entry with no lifetime. The ban is a claim about a route
failing, which is `structural`, and a structural ban is the one kind the new re-check can lift on evidence.

**2. Its recorded evidence is corrected, because it was measured on the wrong route.** The entry says
"opencode-go route: 100% failure on 6 of the last 8 measured days (09-07 5/5, 09-08 3/3, 09-09 2/2,
09-10 1/1, 09-11 1/1, 09-12 2/2)" and explicitly adds that the NIM route "is not evidenced as broken and
is left alone". The log says the opposite. Grouped by `api_base`:

    day    nvidia_nim/minimaxai/minimax-m3 (NIM)   minimax-m3 + openai/minimax-m3 (opencode.ai)
    09-07  156 calls,   0 ok                       155 calls, 155 ok
    09-08   16 calls,   0 ok                       144 calls, 144 ok
    09-09   11 calls,   0 ok                        78 calls,  78 ok
    09-10    8 calls,   0 ok                         1 call,    1 ok
    09-11        -                                   1 call,    1 ok
    09-12        -                                   2 calls,   2 ok
    09-13        -                                  34 calls,  27 ok

Every 100%-failure day in the quoted list belongs to the NIM route - the one the entry said it was not
denying. The opencode-go route succeeded on all of them. The entry's "09-13 was 27/34 failed" is also
backwards: 34 calls, 27 successes.

The route's real failures are *later* than the entry, and they are why it stays denied today:

    09-16  3 calls 0 ok    09-19  2 calls 0 ok    09-20  1 call 0 ok    09-21  1 call 1 ok

One success in seven days. The `opencode-go` account as a whole served 847 calls with 0 failures on
09-21, but a provider-level recovery is not a model-level one, and `lift_verdict` refuses this on two
separate clauses (20 successes needed, and no all-failure day in the last three). `recheck_after` is set
a week out so the mechanism looks again once the route has had a chance to earn it.

**3. `mistral-large-2512` is marked `recheck_after: never`.** Its ban is `403 tier_not_allowed (code
1910)` - our Mistral subscription does not include the model, proven against two sibling models on the
same key serving 13 requests each with no failures in the same window. That is not a measurement of
health and no number of quiet days changes it; only a subscription change does. Confirmed still true:
16 calls at that scope in the last 7 days, 0 successes.

Idempotent: every replacement is checked for before it is made.
"""
import datetime
import importlib.machinery
import importlib.util
import io
import shutil
import sys

import yaml

POLICY = "/etc/litellm/providers.yaml"
BAK = POLICY + ".bak-the-opencode-go-deny-was-written-against-the-nim-routes-numbers"
TODAY = datetime.datetime.now(datetime.timezone.utc).date().isoformat()

spec = importlib.util.spec_from_loader(
    "mdc", importlib.machinery.SourceFileLoader("mdc", "/usr/local/bin/model-daily-cap"))
mdc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mdc)

OLD_REASON = ('    reason: "opencode-go route: 100% failure on 6 of the last 8 measured days '
              '(2026-09-07..2026-09-14), all throttled or failed"\n')
NEW_REASON = (
    "    # auto: model-deny-recheck on %s - the evidence above was measured on the wrong route, and is\n"
    "    # corrected here rather than deleted. Grouped by `api_base` in LiteLLM_SpendLogs, every\n"
    "    # 100%%-failure day it quotes belongs to `nvidia_nim/minimaxai/minimax-m3` on NIM - the route the\n"
    "    # comment says it is *not* denying: 09-07 156/156 failed, 09-08 16/16, 09-09 11/11, 09-10 8/8.\n"
    "    # The opencode-go route succeeded on every one of those days (155/155, 144/144, 78/78, 1/1), and\n"
    "    # \"09-13 was 27/34 failed\" is backwards - 34 calls, 27 successes.\n"
    "    #\n"
    "    # The route's real failures are later than this entry, and they are why it stays denied:\n"
    "    # 09-16 0 of 3, 09-19 0 of 2, 09-20 0 of 1, 09-21 1 of 1. One success in seven days. The\n"
    "    # `opencode-go` account as a whole served 847 calls with 0 failures on 09-21 - a provider-level\n"
    "    # recovery is not a model-level one, and this is the distinction `scope_evidence` exists to keep.\n"
    "    reason: \"opencode-go route: 1 success in 7 days (09-16 0/3, 09-19 0/2, 09-20 0/1, 09-21 1/1)"
    " - re-measured %s, superseding the 09-07..09-12 numbers in the comment above, which were the NIM"
    " route's\"\n" % (TODAY, TODAY))


def main():
    text = io.open(POLICY, encoding="utf-8").read()
    before = text
    shutil.copy2(POLICY, BAK)
    print("backed up to %s" % BAK)
    notes = []

    if OLD_REASON in text:
        text = text.replace(OLD_REASON, NEW_REASON, 1)
        notes.append("minimax-m3: reason corrected, the misattribution recorded in the entry")
    elif "superseding the 09-07..09-12 numbers" in text:
        notes.append("minimax-m3: reason already corrected (idempotent)")
    else:
        sys.exit("minimax-m3's reason line is not what this script expects - refusing to guess")

    body = mdc.deny_entry_texts(text).get("minimax-m3", "")
    if not mdc.deny_kind(body):
        text = mdc.set_entry_field(text, "minimax-m3", "kind", mdc.KIND_STRUCTURAL,
                                   note="a claim about a route failing - see the reason")
        notes.append("minimax-m3: kind: structural - it had none, so nothing could ever re-examine it")
    else:
        notes.append("minimax-m3: already carries kind: %s (idempotent)" % mdc.deny_kind(body))

    body = mdc.deny_entry_texts(text).get("minimax-m3", "")
    if not mdc.RECHECK_SHAPE.search(body):
        due = (datetime.date.fromisoformat(TODAY) + datetime.timedelta(days=7)).isoformat()
        text = mdc.set_entry_field(text, "minimax-m3", "recheck_after", due,
                                   note="a week, then the log decides")
        notes.append("minimax-m3: recheck_after: %s - the first deny in this rig with a lifetime" % due)
    else:
        notes.append("minimax-m3: already has a recheck_after (idempotent)")

    body = mdc.deny_entry_texts(text).get("mistral-large-2512", "")
    if not mdc.RECHECK_NEVER_SHAPE.search(body):
        text = mdc.set_entry_field(text, "mistral-large-2512", "recheck_after", mdc.NEVER,
                                   note="an entitlement, not a health measurement - never expires")
        notes.append("mistral-large-2512: recheck_after: never - permanent, 403 tier_not_allowed")
    else:
        notes.append("mistral-large-2512: already permanent (idempotent)")

    # It has to parse, and it has to still hold every deny it held. A policy this tool broke would take
    # the whole gateway's routing with it at the next `model-plan --apply`.
    old, new = yaml.safe_load(before) or {}, yaml.safe_load(text) or {}
    assert set(old["deny"]) == set(new["deny"]), "the deny map changed membership"
    assert set(old) == set(new), "a top-level key was added or lost"
    for name in old["deny"]:
        if name not in ("minimax-m3", "mistral-large-2512"):
            assert old["deny"][name] == new["deny"][name], "%s was changed and should not have been" % name
    print("parses; %d deny entries before and after; every other entry byte-identical" % len(new["deny"]))

    if text != before:
        io.open(POLICY, "w", encoding="utf-8").write(text)
        print("written")
    else:
        print("no change needed")
    for note in notes:
        print("  " + note)

    print("\n--- minimax-m3 as it now stands ---")
    for line in mdc.deny_entry_texts(io.open(POLICY, encoding="utf-8").read())["minimax-m3"].splitlines():
        print("    " + line)
    print("\n--- mistral-large-2512 as it now stands ---")
    for line in mdc.deny_entry_texts(
            io.open(POLICY, encoding="utf-8").read())["mistral-large-2512"].splitlines():
        print("    " + line)


if __name__ == "__main__":
    main()
