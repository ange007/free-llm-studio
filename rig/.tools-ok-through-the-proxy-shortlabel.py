"""Shorten the two path labels so `model-plan --check` can print them whole.

Measured by reading the output the change was made for:

  code   openrouter-free  poolside/laguna-s-2.1:free  tools yes  67% via direct (legacy: the provider's own endpoint, before

- truncated mid-word at the 52 characters `tools_evidence` allows a path. A label a reader cannot finish
is not provenance. The wording carried the reasoning; the reasoning belongs in the code that wrote it, and
tool_probe.py and the migration script both hold it. The store only needs the name.

    direct (legacy: the provider's own endpoint, before 2026-09-09)   -> direct (legacy, pre-2026-09-09)
    none yet: the legacy verdict was voided, the gateway has not been asked -> not asked yet (legacy voided)

Idempotent: a store already carrying the short labels reports nothing to do.
"""
import io
import json
import os
import sys

STORE = "/etc/litellm/bench-big.json"
RENAME = {
    "direct (legacy: the provider's own endpoint, before 2026-09-09)": "direct (legacy, pre-2026-09-09)",
    "none yet: the legacy verdict was voided, the gateway has not been asked":
        "not asked yet (legacy voided)",
}


def main():
    store = json.load(io.open(STORE, encoding="utf-8"))
    changed = 0
    for record in store.values():
        for field in ("tools_path", "tools_direct_path"):
            new = RENAME.get(record.get(field))
            if new:
                record[field] = new
                changed += 1
    print("%d label(s) shortened" % changed)
    if not changed:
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
