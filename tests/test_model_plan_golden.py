"""The golden test of `model-plan`: the planner is run as a subprocess against a closed copy of the gateway's stores and everything it
says and writes is compared with what the installed line (`installed`, commit 0fb0150e) said and wrote.

Why it exists: the planner is being split into a package (docs/research/2026-10-12-model-plan-split-design.md). Every step of that
split must leave the planner's behaviour exactly as it was, and the 400 KB file has no other proof that spans a whole run: its unit
tests call single functions, and `--check` alone stops at 6732 of 7292 lines. Each case runs one command line of the planner's own:

    check, lanes_check, apply_no_verify, urgent, dry_run, score, verify_apply   (previews: nothing live is written)
    adapt_moved, adapt_quiet                                                    (`--adapt`: exit 10 / exit 0)
    write_no_verify, write_verified                                             (`--apply --write`, without and with the live checks)

and compares the exit code, stdout, stderr and EVERY file under the run's root: the files the run wrote or changed, byte for byte,
and that no input file was lost. Goldens are directories, `tests/golden/model_plan/<case>/` (`stdout.txt`, `stderr.txt`, `exit-code`,
`files/<path under the root>`), so a change shows as a diff of the thing that changed.

The world is `tests/golden/run_plan.py` (see its docstring: paths, clock, subprocess, network, the two live tool-call probes and the
prober and scorer are stubs) over `tests/golden/fixture/` (a frozen copy of the stores; `env.fixture` holds key NAMES with made-up
values). The interpreter starts with PYTHONHASHSEED=0 (set iteration order is part of the output) and the goldens were recorded on the
interpreter the rig's test host has: string hashing is a property of the Python version, so a different minor version may reorder a set
and fail here with nothing wrong in the planner - re-record with `MODEL_PLAN_GOLDEN_UPDATE=1` and read the diff.

The golden changes only when the planner's behaviour is meant to change. Re-record with `MODEL_PLAN_GOLDEN_UPDATE=1 pytest
tests/test_model_plan_golden.py` and commit the diff with the reason. On CT 109, where the suite runs, `rig/slot-test <slot>
tests/test_model_plan_golden.py --golden-update` is the same (slot-test cannot set an environment variable on the host; the option is in
tests/conftest.py): the slot's `tests/golden/model_plan` is then copied back (the recipe is in rig/core-pin's refusal) and the diff read.
`rig/core-pin` runs the golden cases on every pin and refuses a pin whose goldens are red, so a core pin cannot leave them behind.
"""
import ast
import json
import os
import shutil
import subprocess
import sys

import pytest

import conftest

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, "golden")
sys.path.insert(0, GOLDEN)
import coverage_report  # noqa: E402
import modules  # noqa: E402
FIXTURE = os.path.join(GOLDEN, "fixture")
RUNNER = os.path.join(GOLDEN, "run_plan.py")
WORLD_NOW = 1788791400.0    # run_plan.NOW, the closed world's frozen clock (run_plan is not imported: it patches time on import)
EXPECTED = os.path.join(GOLDEN, "model_plan")
UPDATE = bool(os.environ.get("MODEL_PLAN_GOLDEN_UPDATE"))
_needs_symlinks = pytest.mark.skipif(sys.platform == "win32", reason="the release is a symlink swap: the gateway is Linux (see test_rigcore_install)")
UNREACHED = os.path.join(GOLDEN, "unreached.json")
SUFFIX = ".golden"          # a recorded file keeps its name plus this: .gitignore holds back *.log and *.bak-*, which the planner writes

ROUTE = "mistral/codestral-2508"

# case -> (spend log, planner arguments); `{live}` is the closed world's copy of /etc/litellm
CASES = {
    "check": ("quiet", ["--check"]),
    "lanes_check": ("quiet", ["--lanes", "code", "--check"]),
    "apply_no_verify": ("quiet", ["--apply", "--no-verify"]),
    "urgent": ("quiet", ["--apply", "--no-verify", "--urgent", "code=" + ROUTE]),
    "dry_run": ("quiet", ["--dry-run", "{live}/config.yaml"]),
    "score": ("quiet", ["--apply", "--no-verify", "--score"]),
    "verify_apply": ("quiet", ["--apply", "--verify"]),
    "adapt_moved": ("slow", ["--adapt"]),
    "adapt_quiet": ("quiet", ["--adapt"]),
    "write_no_verify": ("quiet", ["--apply", "--write", "--no-verify"]),
    "write_verified": ("quiet", ["--apply", "--write"]),
}


def _tree(root):
    out = {}
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d != "__pycache__"]          # bytecode of a module loaded from the world's /etc/litellm: not the planner's output
        for name in names:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, root).replace(os.sep, "/")] = fh.read()
    return out


def _normal(data, root):
    """What a run said, without where it ran: the root is `<root>`, and the closed world's live dir is the gateway's `/etc/litellm`."""
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    for form in {root, os.path.realpath(root)}:
        text = text.replace(form + "/live", "/etc/litellm").replace(form, "<root>")
    return text


def run_case(tmp_path, spend, args, extra=(), env_extra=None, installed_modules=()):
    """One run of the planner in its closed world. `env_extra` is added to the runner's environment; `installed_modules` are files of
    core/litellm put in the world's `/etc/litellm`, as the gateway has them (a planner run from an installed release does not sit
    beside them, and finds them there)."""
    root = str(tmp_path / "world")
    os.makedirs(os.path.join(root, "live"))
    os.makedirs(os.path.join(root, "run"))
    for name in os.listdir(FIXTURE):
        shutil.copy(os.path.join(FIXTURE, name), os.path.join(root, "live", ".env" if name == "env.fixture" else name))
    for name in installed_modules:
        shutil.copy(os.path.join(conftest.GATEWAY_DIR, name), os.path.join(root, "live", name))
    for name in os.listdir(os.path.join(root, "live")):   # a store's age is its mtime (the lane cards' checkedAt): the world's frozen clock, not the copy's
        os.utime(os.path.join(root, "live", name), (WORLD_NOW, WORLD_NOW))
    before = _tree(root)
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONHASHSEED": "0", "PYTHONIOENCODING": "utf-8", "HOME": root, "LC_ALL": "C.UTF-8"}
    env.update(env_extra or {})
    command = [sys.executable, "-W", "ignore", RUNNER, root, "--spend", spend] + list(extra) + ["--"] + [a.format(live=os.path.join(root, "live")) for a in args]
    done = subprocess.run(command, capture_output=True, env=env, timeout=600, cwd=root)
    after = _tree(root)
    files = {rel: data for rel, data in after.items() if before.get(rel) != data}
    lost = sorted(set(before) - set(after))
    return {"exit-code": "%d\n" % done.returncode, "stdout.txt": _normal(done.stdout, root), "stderr.txt": _normal(done.stderr, root),
            "files": {rel: _normal(data, root) for rel, data in files.items()}, "lost": lost}


def _read(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def _golden(case):
    base = os.path.join(EXPECTED, case)
    out = {"files": {}}
    for name in ("exit-code", "stdout.txt", "stderr.txt"):
        out[name] = _read(os.path.join(base, name))
    top = os.path.join(base, "files")
    for walked, _dirs, names in os.walk(top):
        for name in names:
            path = os.path.join(walked, name)
            out["files"][os.path.relpath(path, top).replace(os.sep, "/")[:-len(SUFFIX)]] = _read(path)
    return out


def _record(case, got):
    base = os.path.join(EXPECTED, case)
    shutil.rmtree(base, ignore_errors=True)
    for name in ("exit-code", "stdout.txt", "stderr.txt"):
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, name), "w", encoding="utf-8", newline="") as fh:
            fh.write(got[name])
    for rel, text in got["files"].items():
        path = os.path.join(base, "files", rel + SUFFIX)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_planner_says_and_writes_what_it_did_on_the_installed_line(tmp_path, case):
    spend, args = CASES[case]
    got = run_case(tmp_path, spend, args)
    assert got["lost"] == [], "the run removed input files: %s" % got["lost"]
    if UPDATE:
        _record(case, got)
        return
    _assert_golden(case, got)


def _assert_golden(case, got):
    want = _golden(case)
    assert got["exit-code"] == want["exit-code"], (case, got["stdout.txt"][-1500:], got["stderr.txt"][-1500:])
    for name in ("stdout.txt", "stderr.txt"):
        assert got[name] == want[name], "%s of %s differs from the golden (re-record deliberately with MODEL_PLAN_GOLDEN_UPDATE=1)" % (name, case)
    assert sorted(got["files"]) == sorted(want["files"]), (case, sorted(set(got["files"]) ^ set(want["files"])))
    for rel in want["files"]:
        assert got["files"][rel] == want["files"][rel], "%s: %s differs from the golden" % (case, rel)


# The modules the gateway holds in /etc/litellm that the planner reads from beside itself when it runs from a checkout.
GATEWAY_MODULES = ("last_chance.py", "lead_lane.py", "quota_gate.py", "latency_plan.py")


def _install_release(tmp_path):
    """The planner as the gateway has it from S2 on: `modelplan-install --install-launcher` into a scratch library and bin. Returns
    (library directory, launcher path)."""
    litellm = conftest.GATEWAY_DIR
    source = tmp_path / "source" / "devtools-stacks" / "litellm"
    os.makedirs(str(source))
    shutil.copytree(os.path.join(litellm, "modelplan"), str(source / "modelplan"), ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("model-plan", "model-plan-launcher"):
        shutil.copy(os.path.join(litellm, name), str(source / name))
    lib, launcher = str(tmp_path / "lib"), str(tmp_path / "bin" / "model-plan")
    os.makedirs(os.path.dirname(launcher))
    done = subprocess.run([sys.executable, os.path.join(litellm, "modelplan-install"), "--ref", "f" * 40, "--source-dir", str(tmp_path / "source"),
                           "--root", lib, "--launcher-path", launcher, "--install-launcher"], capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, FREE_LLM_LIB=conftest.HELPERS_DIR))     # the installer finds pkginstall/filestore in $FREE_LLM_LIB
    assert done.returncode == 0, done.stdout + done.stderr
    return lib, launcher


@_needs_symlinks
@pytest.mark.parametrize("case", sorted(CASES))
def test_the_installed_release_run_through_the_launcher_says_and_writes_the_same(tmp_path, case):
    """S2 of the split: the planner is installed as a release (`modelplan/_entry.py` = the repo file `model-plan`) behind a fixed launcher.
    Every golden case run that way - launcher, then the release's own entry - says and writes what the repo file says and writes.

    Both runs get the gateway's modules in `/etc/litellm` (`GATEWAY_MODULES`: an installed planner does not sit beside them, and the
    checkout does), so the comparison is of the two layouts in the world the gateway has, not of either against the closed world of the
    golden, where the callbacks of a module nobody installed are not listed. The checkout's run in the closed world is the golden above."""
    if UPDATE:
        pytest.skip("recording")
    spend, args = CASES[case]
    lib, launcher = _install_release(tmp_path)
    (tmp_path / "repo").mkdir()
    (tmp_path / "release").mkdir()
    from_file = run_case(tmp_path / "repo", spend, args, installed_modules=GATEWAY_MODULES)
    from_release = run_case(tmp_path / "release", spend, args, env_extra={"MODEL_PLAN_LAUNCHER": launcher, "MODELPLAN_LIB": lib},
                            installed_modules=GATEWAY_MODULES)
    assert from_release["lost"] == from_file["lost"] == []
    for name in ("exit-code", "stdout.txt", "stderr.txt"):
        assert from_release[name] == from_file[name], "%s of %s differs between the installed release and the repo file" % (name, case)
    assert sorted(from_release["files"]) == sorted(from_file["files"]), (case, sorted(set(from_release["files"]) ^ set(from_file["files"])))
    for rel in from_file["files"]:
        assert from_release["files"][rel] == from_file["files"][rel], "%s: %s differs" % (case, rel)
    assert from_file["stdout.txt"], "the run said something"


def test_every_case_runs_in_a_closed_world():
    """The runner refuses what would make a golden depend on the host: a write outside the root, an unstubbed command, the network."""
    text = _read(RUNNER)
    for guard in ("a write outside the root", "an unstubbed command", "a network call"):
        assert guard in text


def test_the_fixture_holds_no_key_values():
    env = _read(os.path.join(FIXTURE, "env.fixture"))
    for line in env.splitlines():
        name, _eq, value = line.partition("=")
        assert value.startswith(("golden-not-a-key-", "http://golden.invalid", "postgresql://golden:golden@")), name
    assert conftest.REPO_ROOT


def _source():
    return _read(conftest.MODEL_PLAN_PATH)


def test_every_top_level_name_of_the_planner_has_a_future_module():
    """tests/golden/modules.py is the table the coverage list is cut by: a new def has to be placed in it."""
    _owner, missing = modules.assign(_source())
    assert missing == [], "name these in tests/golden/modules.py: %s" % missing


def test_the_unreached_lines_are_recorded(tmp_path):
    """tests/golden/unreached.json: per future module, the executable lines no golden case reaches (offsets from the top-level name that
    holds them). A module's unreached branches get a unit test before its move step. Regenerated with MODEL_PLAN_COVERAGE_UPDATE=1."""
    if os.environ.get("MODEL_PLAN_COVERAGE_UPDATE"):
        hits = set()
        for case, (spend, args) in sorted(CASES.items()):
            cover = str(tmp_path / ("hits-%s.json" % case))
            run_case(tmp_path / case, spend, args, extra=["--cover", cover])
            with open(cover, encoding="utf-8") as fh:
                data = json.load(fh)
            hits |= set(data.get("model-plan", []))
        with open(UNREACHED, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(coverage_report.report(hits, _source()), fh, indent=1, sort_keys=True)
            fh.write("\n")
        return
    with open(UNREACHED, encoding="utf-8") as fh:
        recorded = json.load(fh)
    names = {getattr(node, "name", None) for node in ast.parse(conftest.model_plan_source()).body}      # the launcher's and the package's
    for module, entry in recorded["modules"].items():
        assert entry["unreached"] <= entry["executable"], module
        for name in entry["names"]:
            assert name in names or name.isupper() or name.startswith("_") or name == "<module level>", (module, name)


def test_the_state_map_is_current():
    """tests/golden/state_map.json is `rig/modelplan-state-map --json`: which def writes and which only reads each run singleton
    (design 2.3). The split moves the singletons to `state`; this is the table that says where data flows through them."""
    import importlib.machinery
    import importlib.util
    path = os.path.join(conftest.REPO_ROOT, "rig", "modelplan-state-map")
    loader = importlib.machinery.SourceFileLoader("modelplan_state_map", path)
    tool = importlib.util.module_from_spec(importlib.util.spec_from_loader("modelplan_state_map", loader))
    loader.exec_module(tool)
    with open(os.path.join(GOLDEN, "state_map.json"), encoding="utf-8") as fh:
        recorded = json.load(fh)
    assert tool.table(tool.planner_source()) == recorded, "regenerate: rig/modelplan-state-map --json > tests/golden/state_map.json"
    state = os.path.join(conftest.REPO_ROOT, "core", "litellm", "modelplan", "state.py")
    if os.path.isfile(state):                                         # modelplan.state carries the same table (design 2.3)
        flows = ast.literal_eval(next(node.value for node in ast.parse(_read(state)).body
                                      if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "FLOWS"))
        assert flows == recorded, "modelplan/state.py FLOWS differs from tests/golden/state_map.json: regenerate both"
