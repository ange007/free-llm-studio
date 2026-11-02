"""Guard: text a person reads lives in one catalogue, not inside the code.

docs/TASKS/proposed/rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian.md. `rigcore/i18n/en.json` is the source and
`rigcore/i18n/uk.json` its translation, keyed by stable ids with named `{placeholders}`; code asks for `rigcore.common.i18n.t(id, ...)`.
Comments, docstrings and log lines are English in the code and never go through it.

Two checks:

* the catalogues agree: same ids, same placeholders per id, and every text formats with them (a stray brace is a KeyError at send time);
* a RATCHET like `test_persisted_reads_ratchet`: `tests/user-text-cyrillic-ratchet.json` holds, per file, how many lines still carry
  Cyrillic outside the catalogue. The test fails when a count rises, when a file with Cyrillic appears that is not in the baseline,
  and when a count FALLS without the baseline being lowered. Regenerate after migrating a file:
  `USER_TEXT_RATCHET_WRITE=1 pytest tests/test_user_text_catalogue.py`.

Scope: every `rigcore/**/*.py` and the scripts that still carry their own text. Not counted (the allow-list): the catalogue itself
(JSON), `rigcore/common/i18n.py` (the model-text dictionaries and the `CYR` transliteration table, ratcheted by
`tests/model-text-cyrillic-ratchet.json`), and the tests (their fixtures carry real Ukrainian input on purpose).
"""
# slot-test: reads every source file
import json
import os
import re
import string

import conftest

BASELINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user-text-cyrillic-ratchet.json")
CATALOGUE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n")
RIGCORE = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore")
SCRIPTS = ("devtools-stacks/studio-bridge/bridge.py", "devtools-stacks/studio-bridge/goal-watch.py",
           "devtools-stacks/host-scripts/review-server", "devtools-stacks/host-scripts/room-outcome-audit",
           "devtools-stacks/host-scripts/rig-autodispatch")
ALLOW = {"devtools-stacks/rig-core/rigcore/common/i18n.py"}
CYRILLIC = re.compile("[Ѐ-ӿ]")


def _load(language):
    with open(os.path.join(CATALOGUE, language + ".json"), encoding="utf-8") as handle:
        return json.load(handle)


def _fields(text):
    return {name.split(".")[0].split("[")[0] for _, name, _, _ in string.Formatter().parse(text) if name}


def test_the_catalogues_agree():
    en, uk = _load("en"), _load("uk")
    assert en, "the English catalogue is the source and is not empty"
    assert set(en) == set(uk), "ids only in en: %s; only in uk: %s" % (sorted(set(en) - set(uk))[:10], sorted(set(uk) - set(en))[:10])
    bad = []
    for key in en:
        if _fields(en[key]) != _fields(uk[key]):
            bad.append("%s: en %s, uk %s" % (key, sorted(_fields(en[key])), sorted(_fields(uk[key]))))
            continue
        for text in (en[key], uk[key]):
            try:
                text.format(**{name: "x" for name in _fields(text)})
            except (KeyError, IndexError, ValueError) as err:
                bad.append("%s does not format: %r" % (key, err))
    assert not bad, "placeholders differ between the languages (or a text does not format):\n  " + "\n  ".join(bad)
    assert not [k for k, v in en.items() if CYRILLIC.search(v)], "the English source carries Cyrillic"


def _files():
    for folder, dirs, names in os.walk(RIGCORE):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith(".py"):
                yield os.path.join(folder, name)
    for rel in SCRIPTS:
        yield os.path.join(conftest.REPO_ROOT, *rel.split("/"))


def scan(root=None):
    """`{file: lines with Cyrillic}` (the repo by default; a checkout of an older commit for a before-and-after count)."""
    root = root or conftest.REPO_ROOT
    found = {}
    for path in _files():
        rel = os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/")
        if rel in ALLOW or not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as handle:
            n = sum(1 for line in handle if CYRILLIC.search(line))
        if n:
            found[rel] = n
    return found


def test_cyrillic_outside_the_catalogue_only_goes_down():
    found = scan()
    if os.environ.get("USER_TEXT_RATCHET_WRITE"):
        with open(BASELINE, "w", encoding="utf-8") as handle:
            json.dump({"total": sum(found.values()), "files": found}, handle, indent=0, sort_keys=True)
            handle.write("\n")
    with open(BASELINE, encoding="utf-8") as handle:
        baseline = json.load(handle)["files"]
    rose = ["%s: %d, baseline %d" % (rel, n, baseline.get(rel, 0)) for rel, n in found.items() if n > baseline.get(rel, 0)]
    fell = ["%s: %d, baseline %d" % (rel, found.get(rel, 0), n) for rel, n in baseline.items() if found.get(rel, 0) < n]
    assert not rose, ("Cyrillic text in code: put what a person reads in rigcore/i18n/{en,uk}.json and call rigcore.common.i18n.t(id, ...); "
                      "comments, docstrings and log lines are English:\n  " + "\n  ".join(rose))
    assert not fell, ("less Cyrillic than the baseline - lower tests/user-text-cyrillic-ratchet.json "
                      "(USER_TEXT_RATCHET_WRITE=1):\n  " + "\n  ".join(fell))
