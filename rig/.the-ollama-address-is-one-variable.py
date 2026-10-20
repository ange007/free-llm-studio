#!/usr/bin/env python3
"""One place says where Ollama is: `OLLAMA_BASE_URL` in /etc/litellm/.env, the registry's `api_base` behind it.

Measured 2026-09-22 (docs/TASKS/.../rig-model-2026-09-22-the-ollama-address-is-written-in-four-places-and-
the-panel-sets-a-fifth.md), on the live gateway: the address was written in four places - `config.yaml`
(`code-local`, `fast-local`, `agent` with `api_base: http://localhost:11434`; `bulk-fb5`, `fast-fb5`,
`plan-paid-fb2` with none, i.e. LiteLLM's default), `model-catalog:204,215` (hard-coded `/api/tags` and
`/api/show`), `providers-registry.json` (`http://127.0.0.1:11434`, which model-plan never used for ollama
because its `learn_providers_from_registry` only copies bases for `openai/` prefixes) and
`model-bootstrap:128` (`OLLAMA_API_BASE`). The panel's "set endpoint" (`provider-apply set_base`) writes a
fifth, `OLLAMA_BASE_URL`, and a grep found no reader of it. Re-measured 2026-09-23 before this patch: the
same six deployments, `.env` line 14 `OLLAMA_BASE_URL` = `http://127.0.0.1:11434` (md5 f74a3200...).

What this changes, in three standalone tools that share no module (so the reader is written three times
and must stay identical):

* `ollama_base()` - `OLLAMA_BASE_URL` from `.env` (the file the panel writes), then the process env;
  `OLLAMA_API_BASE` accepted as an alias for one release; then the registry's `api_base`; then loopback.
* model-plan: every `ollama/` and `ollama_chat/` deployment, generated or hand-written, leaves with
  `api_base: ollama_base()` - one pass just before the serving-header and key gates, which is the last
  point that sees every row. `baskets_of_entry` / `basket_of_entry` compare a row's base against the
  endpoint the registry entry *effectively* has, so a moved Ollama is still filed under `ollama`.
* model-catalog: both GETs (`/api/tags`, `/api/show`) use `ollama_base()` and say which address they read.
* model-bootstrap: `OLLAMA_BASE` is `ollama_base()`, and its ollama rows carry it as `api_base`.

Usage:  .the-ollama-address-is-one-variable.py [BIN_DIR]     (default /usr/local/bin)
A missing model-bootstrap is reported and skipped (it is not installed on the gateway); every other miss,
and every anchor miss, exits non-zero. Idempotent.
"""
import ast
import hashlib
import os
import shutil
import sys

SLUG = "the-ollama-address-is-one-variable"
BIN = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin"
MARK = "def ollama_base():"

READER = '''
# rig-model-2026-09-22: the one answer to "where is Ollama". Before it the address was written in four
# places and the panel's "set endpoint" wrote a fifth that nothing read. The same function is written in
# model-plan, model-catalog and model-bootstrap - three standalone tools with no module in common - and
# the three copies must stay identical.
OLLAMA_ENV_FILE = "/etc/litellm/.env"
OLLAMA_REGISTRY = "/etc/litellm/providers-registry.json"
OLLAMA_DEFAULT = "http://127.0.0.1:11434"


def ollama_base():
    """Where Ollama answers, without a trailing slash.

    `OLLAMA_BASE_URL` is the name the registry lists under `env` and the one the panel's "set endpoint"
    writes into `/etc/litellm/.env`, so the file is read first and the process environment second.
    `OLLAMA_API_BASE` - LiteLLM's own name, which `model-bootstrap` used to read - is accepted as an alias
    for one release. Then the registry's `api_base`, then the historical loopback address.
    """
    import json as _json
    import shlex as _shlex

    def from_file(name):
        try:
            for line in open(OLLAMA_ENV_FILE, encoding="utf-8"):
                line = line.strip()
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if line.startswith(name + "="):
                    raw = line.split("=", 1)[1].strip()
                    try:
                        parts = _shlex.split(raw, comments=True)
                    except ValueError:
                        parts = [raw.strip("'\\"")]
                    return parts[0].strip() if parts else ""
        except OSError:
            pass
        return ""

    for name in ("OLLAMA_BASE_URL", "OLLAMA_API_BASE"):
        value = from_file(name) or os.environ.get(name, "").strip()
        if value:
            return value.rstrip("/")
    try:
        for item in (_json.load(open(OLLAMA_REGISTRY, encoding="utf-8")) or {}).get("providers") or []:
            if item.get("id") == "ollama" and item.get("api_base"):
                return str(item["api_base"]).rstrip("/")
    except Exception:                                             # noqa: BLE001 - then the default
        pass
    return OLLAMA_DEFAULT
'''

PLAN_EDITS = [
    # the reader, and the registry's effective endpoint
    ("_LEARNED = learn_providers_from_registry()\n",
     "_LEARNED = learn_providers_from_registry()\n" + READER + '''

def registry_base(item):
    """The endpoint a registry entry effectively has: Ollama's is wherever `ollama_base()` says."""
    if str(item.get("id") or "") == "ollama":
        return ollama_base()
    return str(item.get("api_base") or "").rstrip("/")


def ollama_endpoints(cfg):
    """Every `ollama/` and `ollama_chat/` deployment carries `ollama_base()`. Returns (base, rows, changed).

    Generated and hand-written rows alike: `code-local`, `fast-local` and `agent` were written by hand with
    the gateway's own loopback address, and `bulk-fb5`, `fast-fb5`, `plan-paid-fb2` carried no base at all and fell to
    LiteLLM's default - so a panel that moved Ollama moved none of them.
    """
    base = ollama_base()
    rows = changed = 0
    for item in cfg.get("model_list") or []:
        params = item.get("litellm_params") or {}
        if not str(params.get("model") or "").startswith(("ollama/", "ollama_chat/")):
            continue
        rows += 1
        if str(params.get("api_base") or "").rstrip("/") != base:
            params["api_base"] = base
            item["litellm_params"] = params
            changed += 1
    return base, rows, changed
''', 1),
    ('            if item.get("api_base") and str(item["api_base"]).rstrip("/") == base:\n',
     '            if registry_base(item) and registry_base(item) == base:\n', 2),
    ("    deployments_missing_serving_headers(cfg)\n",
     "    ollama_at, ollama_rows, ollama_moved = ollama_endpoints(cfg)\n"
     "    if ollama_rows:\n"
     "        print(\"   ollama: %d deployment(s) carry %s%s\" % (ollama_rows, ollama_at,\n"
     "              \" (%d changed)\" % ollama_moved if ollama_moved else \"\"))\n"
     "    deployments_missing_serving_headers(cfg)\n", 1),
]

CATALOG_EDITS = [
    ("DEFAULT_POLICY = {\n", READER.lstrip("\n") + "\n\nDEFAULT_POLICY = {\n", 1),
    ("def ollama():\n    d = get(\"http://localhost:11434/api/tags\")\n",
     "def ollama():\n    base = ollama_base()\n"
     "    sys.stderr.write(\"ollama: tags read from %s\\n\" % base)\n"
     "    d = get(base + \"/api/tags\")\n", 1),
    ('            req = urllib.request.Request("http://localhost:11434/api/show",\n',
     '            req = urllib.request.Request(base + "/api/show",\n', 1),
]

BOOTSTRAP_EDITS = [
    ('OLLAMA_BASE = os.environ.get("OLLAMA_API_BASE", "http://127.0.0.1:11434")\n',
     READER.lstrip("\n") + "\n\nOLLAMA_BASE = ollama_base()\n"
     "# The rows it writes carry the same address the probe below asked, rather than LiteLLM's default.\n"
     "API_BASE[\"ollama\"] = OLLAMA_BASE\n", 1),
]

TARGETS = [("model-plan", PLAN_EDITS, True), ("model-catalog", CATALOG_EDITS, True),
           ("model-bootstrap", BOOTSTRAP_EDITS, False)]


def patch(path, edits):
    src = open(path, encoding="utf-8").read()
    if MARK in src:
        print("%s: already patched (%s)" % (path, hashlib.md5(src.encode()).hexdigest()))
        return 0
    out = src
    for old, new, count in edits:
        found = out.count(old)
        if found != count:
            print("FAILED: %s: anchor found %d time(s), expected %d: %r" % (path, found, count, old[:70]))
            return 1
        out = out.replace(old, new)
    for literal in ("localhost:11434", "OLLAMA_API_BASE\", \"http"):
        if literal in out.replace(READER, ""):
            print("FAILED: %s still carries %r outside the reader" % (path, literal))
            return 1
    ast.parse(out)
    mode = os.stat(path).st_mode & 0o7777
    backup = "%s.bak-%s" % (path, SLUG)
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    tmp = "%s.tmp-%s" % (path, SLUG)
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    live = open(path, encoding="utf-8").read()
    assert live == out and live.count(MARK) == 1, "post-install content check failed"
    assert os.stat(path).st_mode & 0o7777 == mode, "mode changed"
    print("%s: patched, md5 %s -> %s (backup %s)" % (path, hashlib.md5(src.encode()).hexdigest(),
                                                     hashlib.md5(out.encode()).hexdigest(), backup))
    return 0


def main():
    rc = 0
    for name, edits, required in TARGETS:
        path = os.path.join(BIN, name)
        if not os.path.exists(path):
            if required:
                print("FAILED: %s does not exist" % path)
                rc = 1
            else:
                print("%s: not installed here - skipped" % path)
            continue
        rc |= patch(path, edits)
    return rc


if __name__ == "__main__":
    sys.exit(main())
