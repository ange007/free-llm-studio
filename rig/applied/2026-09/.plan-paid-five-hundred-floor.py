#!/usr/bin/env python3
"""Point `local_floor` at a model this gateway can actually load.

The measurement that justifies this (LXC 104, 2026-09-12, live, reproduced twice):

    $ curl -s localhost:11434/api/chat -d '{"model":"qwen3:8b","messages":[...],"stream":false}'
    {"error":"model requires more system memory (5.5 GiB) than is available (4.5 GiB)"}
    real    1m2.495s

    $ free -m
                   total        used        free      shared  buff/cache   available
    Mem:            6000        2370        1079          24        2574        3629

and the same model, as LiteLLM relays it to a caller of the `plan-paid` lane:

    litellm.APIConnectionError: OllamaException -
      {"error":"model requires more system memory (5.5 GiB) than is available (4.1 GiB)"}
      No fallback model group found for original model_group=plan-paid

`local_floor` is `model-plan`'s last resort: when no cloud candidate survives a tier's filters it writes
the local model instead (`model-plan:1623`). The floor is therefore the one deployment that must never
fail, and on a 6 GB container an 8B model at 5.23 GB on disk cannot be resident alongside the proxy, the
database and the page cache. It is not a transient: it needs 5.5 GiB and the box has never had that free
while serving.

`qwen3:4b` is already pulled, is 2.5 GB, and answers here in 8.0 s with a 4.3 s cold load:

    {"model":"qwen3:4b","done_reason":"length","total_duration":8019814188,"load_duration":4262540078}

`plan-paid` is not in `require_tool_calls` (that list is code, review, reasoning, plan), so the floor for
this lane is not asked to call tools - which is just as well, since `model-plan:1694` already records that
qwen3:8b "calls" a tool as text anyway.

The file is patched as text by line index, not through `yaml.safe_dump`, because it carries comments the
dumper would delete - the same choice `rig/.a-key-nobody-has-unroute-and-mark.py` documents.

Idempotent: re-running finds the floor already moved and writes nothing.
"""
import io
import os
import shutil
import sys

TARGET = "/etc/litellm/providers.yaml"
SLUG = ".bak-plan-paid-five-hundred"

OLD = "local_floor: qwen3:8b\n"
NEW = ("# The floor is the deployment `model-plan` falls back to when a tier has no cloud candidate left,\n"
       "# so it is the one that must never fail. qwen3:8b wants 5.5 GiB and this container has 6 GB in\n"
       "# total: measured 2026-09-12, ollama refused it outright with 4.5 GiB available while the\n"
       "# `plan-paid` lane relayed that refusal to callers as HTTP 500. qwen3:4b is 2.5 GB and answers.\n"
       "local_floor: qwen3:4b\n")


def main():
    source = io.open(TARGET, encoding="utf-8").read()

    if "local_floor: qwen3:4b" in source:
        print("already applied: local_floor is qwen3:4b - nothing to do")
        return 0
    if source.count(OLD) != 1:
        print("REFUSING: expected exactly one `local_floor: qwen3:8b` line, found %d"
              % source.count(OLD), file=sys.stderr)
        return 1

    patched = source.replace(OLD, NEW, 1)

    # It must still be the policy this gateway reads before it goes back on disk, and the floor must be a
    # tag ollama actually holds - a floor that is not pulled is the same defect with a different message.
    import yaml
    before = yaml.safe_load(source) or {}
    after = yaml.safe_load(patched) or {}
    if set(before) != set(after):
        print("REFUSING: the patch changed which top-level keys the policy has", file=sys.stderr)
        return 1
    if after.get("local_floor") != "qwen3:4b":
        print("REFUSING: local_floor did not come back as qwen3:4b", file=sys.stderr)
        return 1
    for key in before:
        if key != "local_floor" and before[key] != after[key]:
            print("REFUSING: the patch changed `%s` as well" % key, file=sys.stderr)
            return 1
    print("the policy still parses, %d top-level key(s), and only local_floor moved: %r -> %r"
          % (len(after), before.get("local_floor"), after.get("local_floor")))

    import json
    import urllib.request
    tags = json.loads(urllib.request.urlopen("http://localhost:11434/api/tags", timeout=30).read())
    held = {row.get("name") for row in (tags.get("models") or [])}
    if "qwen3:4b" not in held:
        print("REFUSING: ollama does not hold qwen3:4b - it holds %s" % sorted(held), file=sys.stderr)
        return 1
    print("ollama holds the new floor: qwen3:4b")

    backup = TARGET + SLUG
    if not os.path.exists(backup):
        shutil.copy2(TARGET, backup)
        print("backup: %s (%d b)" % (backup, os.path.getsize(backup)))
    else:
        print("backup already exists, left alone: %s" % backup)

    temporary = TARGET + ".new-plan-paid-five-hundred"
    with io.open(temporary, "w", encoding="utf-8") as handle:
        handle.write(patched)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(TARGET, temporary)
    os.replace(temporary, TARGET)
    print("installed: %s" % TARGET)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
