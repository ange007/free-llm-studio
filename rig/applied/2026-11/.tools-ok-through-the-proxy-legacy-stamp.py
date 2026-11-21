"""A verdict labelled `direct (legacy)` was measured by the old fixture. Make the store say so.

The residue of two repairs in a row: `nim|poolside/laguna-xs-2.1` ended up with

    tools_direct_path      direct (legacy: the provider's own endpoint, before 2026-09-09)
    tools_direct_note      3/3                             <- measured 2026-08-22
    tools_direct_fixture   edit_file(path,old_str,new_str)  <- tonight's fixture. Still wrong.

because the bench had already stamped tonight's fixture onto the record before the stamp was split per
path, and the split then moved that stamp to the side it did not belong to either.

There is no guessing needed: the path label is the answer. `direct (legacy...)` can only mean the fixture
that existed before 2026-09-09, so that is written as an invariant rather than inferred. Idempotent by
construction - it sets a value that depends only on another field.
"""
import io
import json
import os
import sys

STORE = "/etc/litellm/bench-big.json"
OLD_FIXTURE = "edit_file(command,path,old_str)"
LEGACY = "direct (legacy"


def main():
    store = json.load(io.open(STORE, encoding="utf-8"))
    wrong = []
    for key, record in store.items():
        for path_field, stamp_field in (("tools_direct_path", "tools_direct_fixture"),
                                        ("tools_path", "tools_fixture")):
            if not str(record.get(path_field) or "").startswith(LEGACY):
                continue
            if record.get(stamp_field) != OLD_FIXTURE:
                wrong.append("%s %s: %r" % (key, stamp_field, record.get(stamp_field)))
                record[stamp_field] = OLD_FIXTURE
    print("%d stamp(s) that contradicted their own path label:" % len(wrong))
    for line in sorted(wrong)[:10]:
        print("   %s" % line)
    if not wrong:
        print("   none - the invariant already holds")
        return 0
    if "--write" not in sys.argv:
        print("nothing written - pass --write")
        return 0
    tmp = STORE + ".new"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True))
        fh.flush()
        os.fsync(fh.fileno())
    assert len(json.load(io.open(tmp, encoding="utf-8"))) == len(store), "the temporary file lost records"
    os.replace(tmp, STORE)
    print("wrote %s (%d records)" % (STORE, len(store)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
