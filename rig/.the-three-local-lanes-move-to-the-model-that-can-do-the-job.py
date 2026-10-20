#!/usr/bin/env python3
"""Point code-local, fast-local and agent at granite4:tiny-h instead of the three qwen models.

Measurement (measurements/local-model-bench-2026-09-23.md, 12 models benchmarked on LXC 110): the three
models these lanes carried today fail the job an agent room needs.

  - qwen2.5-coder:7b (code-local) does not call tools at all - independently reproduced here 2026-09-23
    by a direct /api/chat call with a `tools` array: it returned the call as text in `content`
    (`{"name": "read_file", "arguments": ...}`), `tool_calls` was `None`. 0/5 on the bench's tool-call
    tasks.
  - qwen3:4b (fast-local) calls tools (5/5) but reasons for 21-40s per call even with `think: false`,
    and hit the 1024-token cap on all 5 code tasks - it never finished one.
  - qwen3:8b (agent) is closer (5/5 tools, 4/5 code) but is the slowest of the three at every measured
    speed, and its KV cache is 1.1 GiB at this rig's fixed context of 8192 tokens.

granite4:tiny-h beat all three on every axis measured: 5/5 tools, 4/5 code, 157 tok/s reading a ~6k
prompt (qwen3:8b: 33), 23.3 tok/s generating (qwen3:8b: 7.4), and a KV cache of 119 MiB at 8192 tokens -
about a tenth of qwen3:8b's, which matters because ollama-floor's fixed overhead already over-reserves
for hybrid architectures like this one (filed separately).

This edits config.yaml's `litellm_params.model` on the three hand-written rows only - nothing else about
them (timeout, num_ctx, pricing) changes, and model-plan's own `ollama_local_window()` does not touch
`model`, so the change survives every future replan the way `code-local`/`fast-local`/`agent` already do.

Run on the gateway as root. Does NOT reload LiteLLM - the caller does that with
`litellm-reload --why "..."`, matching how every other config edit on this rig is applied.
"""
import os
import sys
import tempfile

import yaml

CONFIG = "/etc/litellm/config.yaml"
BACKUP = CONFIG + ".bak-the-three-local-lanes-move-to-the-model-that-can-do-the-job"
OLD_TO_NEW = {
    "ollama_chat/qwen2.5-coder:7b": "ollama_chat/granite4:tiny-h",
    "ollama_chat/qwen3:4b": "ollama_chat/granite4:tiny-h",
    "ollama_chat/qwen3:8b": "ollama_chat/granite4:tiny-h",
}
ROWS = {"code-local", "fast-local", "agent"}


def main():
    with open(CONFIG, encoding="utf-8") as f:
        text = f.read()
    cfg = yaml.safe_load(text)
    rows = [m for m in cfg.get("model_list") or [] if m.get("model_name") in ROWS]
    if len(rows) != len(ROWS):
        sys.exit("anchor miss: expected rows %s, found %s"
                  % (sorted(ROWS), sorted(m.get("model_name") for m in rows)))

    changed = []
    already = []
    for row in rows:
        params = row.get("litellm_params") or {}
        current = str(params.get("model") or "")
        if current == "ollama_chat/granite4:tiny-h":
            already.append(row["model_name"])
            continue
        if current not in OLD_TO_NEW:
            sys.exit("anchor miss: %s carries unexpected model %r" % (row["model_name"], current))
        params["model"] = OLD_TO_NEW[current]
        row["litellm_params"] = params
        changed.append(row["model_name"])

    if not changed:
        print("already installed, nothing to write (%s)" % ", ".join(sorted(already)))
        return

    if not os.path.exists(BACKUP):
        with open(BACKUP, "w", encoding="utf-8") as f:
            f.write(text)

    new_text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
    yaml.safe_load(new_text)  # refuse to write something the proxy cannot parse
    mode = os.stat(CONFIG).st_mode
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(CONFIG), prefix=".config.yaml.")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(new_text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode & 0o777)
    os.replace(tmp, CONFIG)

    with open(CONFIG, encoding="utf-8") as f:
        check = yaml.safe_load(f.read())
    for m in check.get("model_list") or []:
        if m.get("model_name") in ROWS:
            got = (m.get("litellm_params") or {}).get("model")
            if got != "ollama_chat/granite4:tiny-h":
                sys.exit("post-install assertion failed: %s carries %r" % (m["model_name"], got))
    print("moved %s to granite4:tiny-h (%s already were)" % (", ".join(changed), ", ".join(already) or "none"))


if __name__ == "__main__":
    main()
