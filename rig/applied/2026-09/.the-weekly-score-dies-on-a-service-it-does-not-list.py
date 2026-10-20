#!/usr/bin/env python3
"""`model-score` asks the prober for a service it does not list, instead of dying with a KeyError.

Measured on the gateway 2026-09-23: /etc/litellm/bench.json (model-score's store) is dated 2026-09-04 and
no timer runs model-score. Its one scheduled caller is the weekly `model-autoroute --apply`, whose
`model-refresh` runs `model-plan --verify --score`; on 2026-09-20 05:33 that died in
`model-score ask(): url, keyvar = ENDPOINTS[provider]` with `KeyError: 'llm7'` - the table here lists 8
services while the provider registry (`model-probe --endpoints`) lists 45, llm7 among them. The crash
went unnoticed because `model-refresh` returned 0 regardless (fixed by
`.the-daily-evidence-run-overwrites-the-usage-file.py`, which now makes the same crash fail the weekly
apply - so this has to be fixed first).

Fix: one lookup, `endpoint_for()`: the local table first (unchanged entries), then the prober's table,
asked once per process - the same source `model-context-bench` already uses. A service neither knows is
reported as not scored (`checked: 0`) rather than scored 0 of 5 or raised.

Idempotent; `.bak-the-weekly-score-dies-on-a-service-it-does-not-list` first (only if absent);
`ast.parse` before install; temp file + fsync + `os.replace`, mode kept; asserted afterwards, including
`endpoint_for('llm7')` against the live registry.
"""
import ast
import hashlib
import os
import subprocess
import sys
import tempfile

SLUG = "the-weekly-score-dies-on-a-service-it-does-not-list"
TARGET = "/usr/local/bin/model-score"

ASK_OLD = '''def ask(provider, model, prompt, timeout, max_tokens=900):
    url, keyvar = ENDPOINTS[provider]
'''
ASK_NEW = '''_PROBE_ENDPOINTS = {}


def endpoint_for(provider):
    """(url, key variable) for a service, or None: this table first, then the prober's registry.

    The table above lists 8 services and the registry 45. On 2026-09-20 the weekly apply's scoring died
    here with `KeyError: 'llm7'`, and bench.json has not been written since 2026-09-04.
    """
    if provider in ENDPOINTS:
        return ENDPOINTS[provider]
    if "table" not in _PROBE_ENDPOINTS:
        table = {}
        try:
            printed = subprocess.check_output([sys.executable, "/usr/local/bin/model-probe", "--endpoints"],
                                              stderr=subprocess.DEVNULL, timeout=60)
            for name, pair in (json.loads(printed.decode("utf-8")) or {}).items():
                if isinstance(pair, (list, tuple)) and len(pair) == 2:
                    table[name] = (pair[0], pair[1])
        except Exception:                                         # noqa: BLE001 - then only the table above
            table = {}
        _PROBE_ENDPOINTS["table"] = table
    return _PROBE_ENDPOINTS["table"].get(provider)


def ask(provider, model, prompt, timeout, max_tokens=900):
    pair = endpoint_for(provider)
    if not pair:
        return "", 0, "unknown service %s" % provider
    url, keyvar = pair
'''
SCORE_OLD = '''def score_model(provider, model, timeout):
    marks, total_ms, notes, checked = [], 0, [], 0
'''
SCORE_NEW = '''def score_model(provider, model, timeout):
    if not endpoint_for(provider):
        # Not a failure of the model: nobody here knows where to send the question.
        return {"score": 0, "checked": 0, "marks": "", "latency": 0,
                "notes": ["unknown service %s: not scored" % provider]}
    marks, total_ms, notes, checked = [], 0, [], 0
'''
MAIN_OLD = '''        if provider not in ENDPOINTS:
            print("  %s — unknown service" % spec)
'''
MAIN_NEW = '''        if not endpoint_for(provider):
            print("  %s — unknown service" % spec)
'''

PROOF = r'''
import sys, importlib.util, importlib.machinery
loader = importlib.machinery.SourceFileLoader("model_score_proof", sys.argv[1])
spec = importlib.util.spec_from_loader("model_score_proof", loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)
pair = m.endpoint_for("llm7")
assert pair and pair[0].startswith("https://api.llm7.io/"), pair
assert m.endpoint_for("nim") == m.ENDPOINTS["nim"]
assert m.endpoint_for("no-such-service") is None
r = m.score_model("no-such-service", "x", 5)
assert r["checked"] == 0 and "not scored" in r["notes"][0], r
print("endpoint_for('llm7') ->", pair[0], "| unknown service ->", r["notes"][0])
'''


def md5(data):
    return hashlib.md5(data.encode("utf-8")).hexdigest()


def edit(text, old, new, name):
    found = text.count(old)
    if found != 1:
        sys.exit("anchor miss in %s: expected 1, found %d" % (name, found))
    return text.replace(old, new)


def main():
    text = open(TARGET, encoding="utf-8").read()
    if "def endpoint_for(" in text:
        print("model-score: already patched")
    else:
        new = edit(text, ASK_OLD, ASK_NEW, "ask()")
        new = edit(new, SCORE_OLD, SCORE_NEW, "score_model()")
        new = edit(new, MAIN_OLD, MAIN_NEW, "main() unknown service")
        ast.parse(new)
        mode = os.stat(TARGET).st_mode & 0o7777
        bak = TARGET + ".bak-" + SLUG
        if not os.path.exists(bak):
            with open(bak, "w", encoding="utf-8") as out:
                out.write(text)
            os.chmod(bak, mode)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(TARGET), prefix=".model-score.")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(new)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, TARGET)
        print("installed %s md5 %s (mode %o)" % (TARGET, md5(new), mode))

    on_disk = open(TARGET, encoding="utf-8").read()
    ast.parse(on_disk)
    assert "ENDPOINTS[provider]\n" not in on_disk.replace("return ENDPOINTS[provider]\n", "")
    assert on_disk.count("def endpoint_for(") == 1
    assert os.access(TARGET, os.X_OK)
    done = subprocess.run([sys.executable, "-B", "-c", PROOF, TARGET], capture_output=True, text=True, timeout=120)
    print(done.stdout.strip() or done.stderr.strip()[-600:])
    assert done.returncode == 0, "endpoint_for does not answer against the live registry"
    print("assertions passed; md5 model-score %s" % md5(on_disk))


if __name__ == "__main__":
    main()
