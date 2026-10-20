"""Decide, once and in writing, what happens to the 180 tool-call records measured on the old path.

The situation: every `tools_ok` in /etc/litellm/bench-big.json was measured by asking the provider's own
endpoint with a fixture that declared `command`, `path`, `old_str` and required all three, while the prompt
asked to "replace the line 'old value' with 'new value'" - a replacement the fixture gave the model no way
to express. Measured 2026-09-09, same model, same minute:

    fixture as it was    inclusionai/ling-3.0-flash-sante:free  false  0/3: missing fields: old_str; ...
    fixture corrected    inclusionai/ling-3.0-flash-sante:free  true   2/3
    fixture as it was    nvidia/nemotron-3-super-120b-a12b      false  0/3: no call, only text   (stored)
    fixture corrected    nvidia/nemotron-3-super-120b-a12b      true   3/3

So `false` is not evidence about any model in this store: two of the two `false` verdicts re-measured turned
`true` under a fixture that could express the task. What is chosen here, and why:

  * `tools_ok: true`  is KEPT. A model that made a well-formed call with the fields that were declared
    made a well-formed call. Its `tools_rate` may be depressed by the missing field and the refresh timer
    re-measures it within a week; until then a true is better evidence than a blank.

  * `tools_ok: false` is VOIDED to `null`, with the reason written into `tools_note`. `null` means unknown:
    the planner still refuses to put such a model at the head of a tool-requiring lane (that needs
    `is True`, at model-plan lines 1029 and 1096), but it stops treating it as proven incapable
    (lines 398 and 964). The veto was ours, not the model's.

  * The old value is not thrown away. It moves to `tools_ok_direct`, which is exactly what it measured:
    the provider's endpoint, nothing in between. Every migrated record is stamped
    `tools_fixture: "edit_file(command,path,old_str)"` and `tools_path: "direct (legacy)"`, so
    `model-plan --check` can say out loud which decisions still rest on the old evidence.

No `tools_ok: true` changes value, so no lane moves tonight because of this file.

Idempotent: a record already carrying `tools_fixture` is left alone. Writes through a temporary file with
fsync then os.replace - an emptied bench file would silently un-measure the whole fleet.
"""
import collections
import io
import json
import os
import sys

STORE = "/etc/litellm/bench-big.json"
BACKUP = STORE + ".bak-tools-ok-through-the-proxy"
OLD_FIXTURE = "edit_file(command,path,old_str)"
# Short on purpose: `model-plan --check` gives a path 52 characters and the first wording was cut mid-word.
# The reasoning lives here and in tool_probe.py; the store only needs the name.
LEGACY_PATH = "direct (legacy, pre-2026-09-09)"
VOID = ("voided by the fixture fix of 2026-09-09: this verdict was measured with a tool schema that "
        "declared no `new_str` while the prompt asked for a replacement, and both verdicts re-measured "
        "under the corrected fixture came out true. The old value is kept as tools_ok_direct.")


def counts(store):
    tally = collections.Counter()
    for record in store.values():
        tally["tools_ok=%s" % record.get("tools_ok")] += 1
        tally["tools_ok_direct=%s" % record.get("tools_ok_direct")] += 1
        for field in ("tools_path", "tools_fixture", "tools_rate", "tools_direct_rate", "tools_when"):
            if record.get(field) is not None:
                tally["has:" + field] += 1
    return tally


def show(label, tally):
    print("%s (%d keys)" % (label, sum(v for k, v in tally.items() if k.startswith("tools_ok="))))
    for key in sorted(tally):
        print("   %-28s %d" % (key, tally[key]))


def main():
    store = json.load(io.open(STORE, encoding="utf-8"))
    before = counts(store)
    show("before", before)

    already, moved, voided = 0, 0, []
    for key, record in store.items():
        # Either stamp counts as "already done". `tools_fixture` alone was the first guard, and the later
        # split of the stamp per path moved it to `tools_direct_fixture` on the voided records - which
        # would have made this script migrate them a second time and lose the value it had just saved.
        if record.get("tools_fixture") or record.get("tools_direct_fixture"):
            already += 1
            continue
        touched = record.get("tools_ok") is not None or record.get("tools_note") is not None
        if not touched:
            continue
        record["tools_fixture"] = OLD_FIXTURE
        record["tools_ok_direct"] = record.get("tools_ok")
        record["tools_direct_note"] = record.get("tools_note")
        record["tools_direct_rate"] = record.get("tools_rate")
        record["tools_direct_path"] = LEGACY_PATH
        record["tools_path"] = LEGACY_PATH
        moved += 1
        if record.get("tools_ok") is False:
            record["tools_ok"] = None
            record["tools_rate"] = None
            record["tools_note"] = VOID
            record["tools_path"] = "none yet: the legacy verdict was voided, the gateway has not been asked"
            voided.append(key)

    after = counts(store)
    print()
    print("%d record(s) already carried a fixture stamp and were left alone" % already)
    print("%d record(s) relabelled: the old verdict is now tools_ok_direct" % moved)
    print("%d record(s) voided (tools_ok false -> null):" % len(voided))
    for key in sorted(voided):
        print("   %s" % key)
    print()
    show("after", after)

    if not os.path.exists(BACKUP):
        with io.open(BACKUP, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(json.load(io.open(STORE, encoding="utf-8")),
                                ensure_ascii=False, indent=1, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        print("kept the file as it was in %s" % BACKUP)
    if "--write" not in sys.argv:
        print("nothing was written - re-run with --write")
        return 0
    tmp = STORE + ".new"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True))
        fh.flush()
        os.fsync(fh.fileno())
    reread = json.load(io.open(tmp, encoding="utf-8"))
    assert len(reread) == len(store), "the temporary file lost records: %d of %d" % (len(reread), len(store))
    os.replace(tmp, STORE)
    print("wrote %s (%d records)" % (STORE, len(store)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
