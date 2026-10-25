"""The corpus replay (toolchain packs design 2026-10-25, section 8; task rig-core-2026-10-25-the-node-and-php-result-parsers-join-the-registry).

The chain `rigcore.actions.result` held until s6/s7 moved into the registry (`parsers.testrunner`; `vitest`, `jest`, `playwright` and
`phpunit` are that reader under the runner's name). Before the old chain could be deleted from result.py, every run serverkit saved in
/var/lib/rig/sk-raw (CT 109) is read by the OLD result.py (the installed line's, from git) as it was saved - no header - and by the NEW one
twice: as it was saved, and with the suite header a run of the node/php runner prints now (`parser=vitest|playwright|phpunit|jest`). State,
counts, failing ids, why a file did not load, where, not-collected, the load storm, the excerpt and the line must be identical. Skipped where
there is no corpus (anywhere but CT 109) or no git object of the old file.
"""
import glob
import importlib.util
import os
import re
import subprocess
import sys
import warnings

import conftest
import pytest

CORPUS = os.environ.get("RIG_SK_RAW", "/var/lib/rig/sk-raw")
OLD_AT = "1716d297"                                    # the installed line the move was made on
OLD_PATH = "devtools-stacks/rig-core/rigcore/actions/result.py"
EXIT = re.compile(r"---EXIT:(\d+)---")


def _old_result(tmp_path):
    got = subprocess.run(["git", "-C", conftest.REPO_ROOT, "show", "%s:%s" % (OLD_AT, OLD_PATH)], capture_output=True, text=True)
    if got.returncode != 0:
        pytest.skip("no git object of the old result.py here (%s)" % got.stderr.strip()[:80])
    path = tmp_path / "old_result.py"
    path.write_text(got.stdout, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("old_result_corpus", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _new_result():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    import importlib
    return importlib.import_module("rigcore.actions.result")


def runner_of(text):
    """The parser a header of today's node/php runner would name for a saved run (only for the replay: every one of them is one reader)."""
    if re.search(r"(?m)^\s*\d+ passed \([\d.]+m?s\)|\[(?:desktop|wrappers|mobile)\] ›|Running \d+ tests? using", text):
        return "playwright"
    if re.search(r"(?m)Test Suites:", text):
        return "jest"
    if re.search(r"(?m)PHPUnit \d|^\s*OK \(\d+ tests?|Tests:\s+\d+ (?:passed|failed)", text) and "Test Files" not in text:
        return "phpunit"
    return "vitest"


def _reading(mod, text):
    code = EXIT.findall(text)
    got = {"output": text, "exit_code": int(code[-1]) if code else None}
    shaped = mod.shape(text, got["exit_code"])
    return {"state": mod.interpret(got, "corpus", "run")["state"], "counts": shaped["counts"], "ids": mod.failing_ids(text),
            "load_error": mod.load_error(text), "load_site": mod.load_site(text), "not_collected": mod.not_collected(text),
            "storm": mod.load_storm(text), "excerpt": shaped["excerpt"], "line": shaped["line"],
            "package_line": mod.shape(text, got["exit_code"], style="package")["line"], "crashed": mod.crashed(text, got["exit_code"])}


def test_every_saved_run_reads_the_same_through_the_old_chain_and_the_registry(tmp_path, request):
    named = [str(arg) for arg in request.config.args if str(arg).split("::")[0].endswith(".py")]
    if not named or any("test_parser_corpus" not in arg for arg in named):
        pytest.skip("an operator run (about 8 minutes over 300 runs): name this file ALONE - rig/slot-test <slot> tests/test_parser_corpus_2026_10_25.py "
                    "(an --affected or --full run lists many modules and skips it)")
    files = sorted(glob.glob(os.path.join(CORPUS, "*.txt")))
    if not files:
        pytest.skip("no corpus at %s (it is CT 109's)" % CORPUS)
    old, new = _old_result(tmp_path), _new_result()
    real = old._parsers

    class Chain:                       # the registry as it was before s6 for a node/php header: no parser of that name, so the chain read it
        of = staticmethod(lambda text: None)
    seen, differ = {}, []
    for path in files:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        name = runner_of(text)
        header = "---SUITE pack=node22@00000000 suite=unit parser=%s tree=-----\n" % name
        for variant, said, registry in (("as saved", text, real), ("with header", header + text, Chain)):
            old._parsers = registry
            before, after = _reading(old, said), _reading(new, said)
            if after != before:
                differ.append((os.path.basename(path), variant, {k: (before[k], after[k]) for k in before if before[k] != after[k]}))
            if variant == "as saved":
                seen[(name, before["state"])] = seen.get((name, before["state"]), 0) + 1
    old._parsers = real
    warnings.warn("corpus: %d runs; by parser and state: %s" % (len(files), ", ".join("%s %s %d" % (n, s, c) for (n, s), c in sorted(seen.items()))))
    assert not differ, differ[:3]


def test_the_test_runner_parsers_are_one_reader_under_four_names():
    parsers = __import__("rigcore.actions.parsers", fromlist=["REGISTRY"])
    for name in ("vitest", "jest", "playwright", "phpunit"):
        module = parsers.get(name)
        assert module is not None and module.READER is parsers.TESTRUNNER and module.NAME == name, name
    assert sys.modules["rigcore.actions.parsers.testrunner"] is parsers.TESTRUNNER
    text = "---SUITE pack=node22@1 suite=unit parser=vitest tree=-----\n FAIL  a.spec.ts > x > y\n Tests  1 failed | 2 passed (3)\n"
    result = _new_result()
    assert result.shape(text, 1)["counts"]["failed"] == 1 and result.failing_ids(text) == {"a.spec.ts > x > y": 1}
    assert result.not_collected('npm error Missing script: "test"\n') == "" and parsers.get("vitest").missing('npm error Missing script: "test"') \
        == 'Missing script: "test"'
