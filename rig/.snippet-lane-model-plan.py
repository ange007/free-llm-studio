#!/usr/bin/env python3
"""Let a hand-written chain declare itself a lane, so `share_account_rates` stops rationing it per name.

Measurement (rig-model-2026-09-23-small-jobs-go-to-small-providers, live config md5 d3e6d2f3, 2026-09-23):
every hand-written group on the providers a `snippet` lane would use is capped by this function at its
measured share of the account - and a group with no traffic yet gets the floor:

    codestral  mistral/codestral-2508      rpm 1  tpm 1000
    devstral   mistral/devstral-medium     rpm 1  tpm 1000
    oss-groq   groq/openai/gpt-oss-120b    rpm 1  tpm 1000

Measured on `codestral` (rpm 1, tpm 1000): two 2,507-token requests 3 s apart - the first 200, the
second 429 "No deployments available for selected model" after 34.5 s. `add_standbys()` documents that
such a router refusal (`RouterRateLimitError`, a ValueError) does not walk the fallback chain. And the
same function, unpatched, gave the snippet chain's groq links `tpm` 1,016-1,220 once the bench had given
them some traffic. So a new hand-written chain is born able to take one call a minute per link, and its
share only grows with traffic it cannot serve.

A planned lane is exempt: its `rpm` is popped and its `tpm` is the provider's whole documented figure,
because for a lane "the chain is the rate limiter". This lets a row say it belongs to such a chain with
`model_info.hand_lane: <name>`, the same way for every row of it, and changes nothing for any row that
does not say so. The chain stays out of `plan`, so `ours()` still never deletes it.

Usage: .snippet-lane-model-plan.py [PATH]   (default /usr/local/bin/model-plan). Idempotent.
"""
import ast
import os
import shutil
import sys
import tempfile

SLUG = "snippet-lane"
PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/model-plan"
MARK = "# snippet-lane >>"

ANCHOR = "    lanes = set(plan or {})\n    usage = load_usage()\n"
NEW = (
    "    lanes = set(plan or {})\n"
    "    # snippet-lane >>\n"
    "    # A hand-written chain whose rows carry `model_info.hand_lane` is a lane here too. Rationed per\n"
    "    # name, a quiet group gets `rpm: 1, tpm: 1000`: measured on `codestral`, the second 2.5k request\n"
    "    # in a minute is refused, and a router refusal does not walk the chain (`add_standbys`).\n"
    "    # rig-model-2026-09-23-small-jobs-go-to-small-providers.\n"
    "    for item in cfg.get(\"model_list\") or []:\n"
    "        info = item.get(\"model_info\") if isinstance(item.get(\"model_info\"), dict) else {}\n"
    "        if info.get(\"hand_lane\"):\n"
    "            lanes.add(str(info[\"hand_lane\"]))\n"
    "    # << snippet-lane\n"
    "    usage = load_usage()\n"
)


def main():
    with open(PATH, encoding="utf-8") as fh:
        text = fh.read()
    if NEW in text:
        print("already installed in %s" % PATH)
        return 0
    if MARK in text:
        # An earlier revision of this same block: put the anchor back, then install this one.
        start = text.index("    # snippet-lane >>\n")
        end = text.index("    # << snippet-lane\n", start) + len("    # << snippet-lane\n")
        text = text[:start] + text[end:]
    if text.count(ANCHOR) != 1:
        print("anchor miss: %d copies of the share_account_rates anchor in %s" % (text.count(ANCHOR), PATH))
        return 1
    new_text = text.replace(ANCHOR, NEW, 1)
    ast.parse(new_text)
    backup = PATH + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(PATH, backup)
    mode = os.stat(PATH).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(PATH)), prefix=".model-plan.")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    with open(PATH, encoding="utf-8") as fh:
        check = fh.read()
    assert check.count(MARK) == 1, "post-install: marker count"
    assert "lanes.add(str(info[\"hand_lane\"]))" in check, "post-install: the rule is missing"
    assert (os.stat(PATH).st_mode & 0o7777) == mode, "post-install: mode changed"
    ast.parse(check)
    print("installed in %s (backup %s)" % (PATH, backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
