"""One fixture stamp per path, and only when that path actually produced a verdict.

Caught by reading the first record the patched bench wrote:

    nim|poolside/laguna-xs-2.1
       tools_ok            True                                    <- measured 2026-08-22, old fixture
       tools_note          3/3
       tools_last_error    timed out                               <- tonight's gateway attempt, no verdict
       tools_fixture       edit_file(path,old_str,new_str)         <- tonight's fixture. Wrong.
       tools_when          2026-09-10 00:03

Both paths failed that run - the gateway timed out, NIM answered 503 - so nothing was written except the
stamps, which then claimed a verdict from August had been measured by a fixture that did not exist until
tonight. A record that misstates its own provenance is worse than one that is merely stale: `--check`
prints provenance, and a reader would have believed it.

So each path carries its own stamp, written inside the branch that writes that path's verdict:
`tools_fixture`/`tools_when`/`tools_served`/`tools_floor` for the gateway, `tools_direct_fixture` and
`tools_direct_when` for the provider's own endpoint. The 121 records relabelled earlier tonight are
corrected the same way: their stamp describes the direct verdict, because that is the only one they have.

Idempotent on both halves. Patches by line index against asserted anchors.
"""
import ast
import io
import json
import os
import sys

TOOL = "/usr/local/bin/model-context-bench"
BACKUP = TOOL + ".bak-tools-ok-through-the-proxy-stamp"
STORE = "/etc/litellm/bench-big.json"
MARKER = "tools_direct_fixture"

OLD_STAMP = '''    for field in ("tools_fixture", "tools_when", "tools_served", "tools_floor"):
        if fresh.get(field) is not None:
            merged[field] = fresh[field]
'''

NEW_STAMP = ""      # the stamps move inside the two branches below

PROXY_STAMP = '''        merged["tools_path"] = fresh.get("tools_path")
        for field in ("tools_fixture", "tools_when", "tools_served", "tools_floor"):
            if fresh.get(field) is not None:
                merged[field] = fresh[field]
'''

DIRECT_STAMP = '''        merged["tools_direct_path"] = fresh.get("tools_direct_path")
        merged["tools_direct_fixture"] = fresh.get("tools_fixture")
        merged["tools_direct_when"] = fresh.get("tools_when")
'''


def patch_tool():
    body = io.open(TOOL, encoding="utf-8").read()
    if MARKER in body:
        print("model-context-bench already stamps each path separately - nothing to do")
        return False
    assert OLD_STAMP in body, "the shared stamp block is not where it was left"
    assert body.count(OLD_STAMP) == 1, "the shared stamp block appears more than once"
    assert '        merged["tools_path"] = fresh.get("tools_path")\n' in body, "the proxy branch moved"
    assert '        merged["tools_direct_path"] = fresh.get("tools_direct_path")\n' in body, \
        "the direct branch moved"
    patched = body.replace(OLD_STAMP, NEW_STAMP)
    patched = patched.replace('        merged["tools_path"] = fresh.get("tools_path")\n', PROXY_STAMP, 1)
    patched = patched.replace('        merged["tools_direct_path"] = fresh.get("tools_direct_path")\n',
                              DIRECT_STAMP, 1)
    ast.parse(patched)
    assert patched.count('merged["tools_fixture"]') == 0, "the stamp is still assigned by name"
    assert "tools_direct_fixture" in patched, "the direct stamp was not installed"
    if not os.path.exists(BACKUP):
        with io.open(BACKUP, "w", encoding="utf-8") as fh:
            fh.write(body)
            fh.flush()
            os.fsync(fh.fileno())
    tmp = TOOL + ".new"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(patched)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, 0o755)
    os.replace(tmp, TOOL)
    print("patched %s (previous copy: %s)" % (TOOL, BACKUP))
    return True


def repair_store(write):
    store = json.load(io.open(STORE, encoding="utf-8"))
    fixed = []
    for key, record in store.items():
        stamp = record.get("tools_fixture")
        if not stamp:
            continue
        path = str(record.get("tools_path") or "")
        if not path.startswith(("direct (legacy", "none yet")):
            continue                       # a real gateway verdict: this stamp is its own, leave it
        # No gateway verdict here, so the stamp can only describe the direct one.
        record["tools_direct_fixture"] = record.get("tools_direct_fixture") or stamp
        record["tools_direct_when"] = record.get("tools_direct_when") or record.get("tools_when")
        record.pop("tools_fixture", None)
        record.pop("tools_when", None)
        record.pop("tools_floor", None)
        fixed.append(key)
    print("%d record(s) whose stamp described the direct verdict, not a gateway one" % len(fixed))
    for key in sorted(fixed)[:6]:
        print("   %s" % key)
    if len(fixed) > 6:
        print("   ... and %d more" % (len(fixed) - 6))
    if not write:
        print("the store was not written - pass --write")
        return
    tmp = STORE + ".new"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True))
        fh.flush()
        os.fsync(fh.fileno())
    reread = json.load(io.open(tmp, encoding="utf-8"))
    assert len(reread) == len(store), "the temporary file lost records"
    os.replace(tmp, STORE)
    print("wrote %s (%d records)" % (STORE, len(store)))


def main():
    patch_tool()
    repair_store("--write" in sys.argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
