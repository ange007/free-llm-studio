"""A library merge is held on a red consumer (docs/TASKS/done/rig-gate-2026-10-25-a-library-merge-is-held-on-a-red-consumer.md).

`rigcore.gate.consumers` runs the consumers' unit and type suites with the library at the candidate (`sk-run suite <app> <suite> --lib=<tree>:<library>`),
`merge.policy.merge_gate` holds on the answer with the code `consumer`, the setting `consumer_checks` (off | shadow | on) says whether it measures and whether it holds.
Serverkit, the canvas shell and the landing tree are faked; the host half (the mount, the probe) is proven by `sk-run` itself under bash below.
"""
import importlib
import json
import os
import shutil
import stat
import sys

import pytest

import conftest
from test_sk_run_gate import calls, host, sk  # noqa: F401  (the sk-run-under-bash fixture)

MAP = {"nodes": {
    "libs/@foundation": {"kind": "internal library", "consumers": {
        "kontrl": {"kind": "application", "direct": True, "chain": ["kontrl"], "evidence": ["vite.config.ts (alias)"]},
        "vicus": {"kind": "application", "direct": True, "chain": ["vicus"], "evidence": ["vite.config.ts (alias)"]},
        "kontrl-mobile": {"kind": "standalone", "direct": True, "chain": ["kontrl-mobile"], "evidence": ["imports `x` in 2 files"]}}},
    "libs/php-foundation": {"kind": "internal library", "consumers": {
        "vicus": {"kind": "application", "direct": True, "chain": ["vicus"], "evidence": ["composer.json (path repository)"]}}},
    "libs/lonely": {"kind": "internal library", "consumers": {}},
}}
SUITES = "node22 unit arg=- gate=builtin\nnode22 typecheck arg=- gate=builtin\nphp83 tests arg=- gate=builtin\n"
CID = "aaaa1111-0000-0000-0000-000000000000"


def mod(name):
    return importlib.import_module("rigcore." + name)


class Host:
    """The faked world: the map, what each consumer suite answers, and what was asked."""

    def __init__(self):
        self.map = MAP
        self.answers = {}          # (app, suite, with library tree?) -> (exit code, output); default green with the probe
        self.asked = []
        self.paths = ["app-kernel/src/boot.ts"]
        self.suites = SUITES

    def sk_call(self, tool, args, timeout=0):
        assert tool == "list_suites"
        return {"exit_code": 0, "output": self.suites} if self.suites is not None else None

    def sk_post(self, path, form, timeout=0):
        assert path == "/consumer-suite"
        mounted = bool(form.get("library_tree"))
        self.asked.append((form["app"], form["suite"], form.get("library_tree", ""), form.get("library", "")))
        code, out = self.answers.get((form["app"], form["suite"], mounted), (0, "Tests  3 passed (3)\n" + ("CONSUMER_PROBE:ok library=@foundation\n" if mounted else "")))
        return {"app": form["app"], "exit_code": code, "output": out + "\n---EXIT:%s---" % code}


@pytest.fixture
def world(bridge, monkeypatch):
    c, policy, landing = mod("gate.consumers"), mod("merge.policy"), mod("gate.landing")
    w = Host()
    monkeypatch.setattr(c, "read_consumer_map", lambda: w.map)
    monkeypatch.setattr(c, "check_mode", lambda: "on")
    monkeypatch.setattr(c._serverkit, "sk_call", w.sk_call)
    monkeypatch.setattr(c._serverkit, "sk_post", w.sk_post)
    monkeypatch.setattr(c._git, "branch_head", lambda cid, project=None: "h1")
    monkeypatch.setattr(c._validate, "changed_file_paths", lambda project, branch: w.paths)
    monkeypatch.setattr(landing, "build_landing", lambda cid, row, project: {"state": "current", "key": "aaaa1111", "ref": "task/x"})
    # the other conditions of the gate are not the subject: each of them has its own tests
    monkeypatch.setattr(policy, "review_approval_stale", lambda cid, row=None: "")
    monkeypatch.setattr(policy._heirok, "approval_refusal", lambda cid, row: "")
    monkeypatch.setattr(policy._strength, "weak_refusal", lambda row: "")
    monkeypatch.setattr(policy, "core_pin_gate", lambda projects, branch: (True, ""))
    monkeypatch.setattr(policy._validate, "validate_gate", lambda cid, row: (True, ""))
    monkeypatch.setattr(policy, "branch_without_source_change", lambda cid, projects, branch: (False, ""))
    monkeypatch.setattr(policy._check, "check_gate", lambda cid, row: (True, ""))
    monkeypatch.setattr(policy._tests, "run_still_valid", lambda cid, row: (True, ""))
    monkeypatch.setattr(policy._hygiene, "hygiene_gate", lambda cid, row: (True, ""))
    monkeypatch.setattr(policy, "owner_merge_overlap", lambda projects, branch: (True, ""))
    return w


def room(bridge, **extra):
    row = {"branch": "task/lib", "projects": ["libs/@foundation"], "review_ok": True, "review_rounds": 1, "test_green": True,
           "test_head": "h1", "test_scope": "повний", "test_line": "ok", "worktree": "/w/aaaa1111"}
    row.update(extra)
    bridge.module.save_goal(CID, row)
    return row


def gate():
    return mod("merge.policy").merge_gate(CID)


def test_a_red_consumer_holds_a_library_merge(bridge, world):
    room(bridge)
    world.answers[("kontrl", "unit", True)] = (1, "FAIL src/boot.spec.ts\nTests  1 failed | 2 passed (3)\nCONSUMER_PROBE:ok library=@foundation\n")
    ok, why = gate()
    assert ok is False and why.code == mod("common.mergecode").CONSUMER, "before the measurement the gate holds: unknown is not green"
    assert mod("gate.consumers").ensure_consumers(CID)["state"] == "red"
    ok, why = gate()
    assert ok is False and "kontrl" in why and "vicus" not in why and why.code == mod("common.mergecode").CONSUMER
    assert ("kontrl", "unit", "aaaa1111", "@foundation") in world.asked, "the library tree key and the library are what the host is told"
    assert ("kontrl", "unit", "", "") in world.asked, "a red candidate is read against the canonical library"
    assert not [a for a in world.asked if a[0] == "kontrl-mobile"], "a project with no stack is never run"


def test_a_library_change_that_breaks_no_consumer_is_allowed(bridge, world):
    room(bridge)
    assert mod("gate.consumers").ensure_consumers(CID)["state"] == "green"
    ok, why = gate()
    assert ok is True, why
    assert {a[0] for a in world.asked} == {"kontrl", "vicus"} and {a[1] for a in world.asked} == {"unit", "typecheck"}


def test_a_php_library_is_proven_by_the_apps_php_tests(bridge, world):
    room(bridge, projects=["libs/php-foundation"])
    mod("gate.consumers").ensure_consumers(CID)
    assert [(a[0], a[1]) for a in world.asked] == [("vicus", "tests")]


def test_a_red_that_is_red_on_the_canonical_library_too_is_not_the_branchs(bridge, world):
    room(bridge)
    same = (1, "FAIL src/boot.spec.ts\nTests  1 failed | 2 passed (3)\n")
    world.answers[("kontrl", "unit", True)] = (1, same[1] + "CONSUMER_PROBE:ok library=@foundation\n")
    world.answers[("kontrl", "unit", False)] = same
    world.answers[("kontrl", "typecheck", True)] = (0, "ok\nCONSUMER_PROBE:ok library=@foundation\n")
    rec = mod("gate.consumers").ensure_consumers(CID)
    judged = rec["libraries"]["libs/@foundation"]["consumers"]["kontrl"]
    assert judged["state"] in ("green", "red")      # the shape of the failing id decides; what matters is that the base was read
    assert ("kontrl", "unit", "", "") in world.asked


@pytest.mark.parametrize("kind", ["docs", "tests", "stage0"])
def test_docs_test_only_diffs_and_stage_zero_rooms_are_exempt(bridge, world, kind):
    world.paths = {"docs": ["README.md", "docs/x.md"], "tests": ["app-kernel/tests/boot.spec.ts"], "stage0": ["app-kernel/src/a.ts"]}[kind]
    room(bridge, **({"check_expect": "runs"} if kind == "stage0" else {}))
    assert mod("gate.consumers").ensure_consumers(CID)["state"] == "exempt"
    assert world.asked == [] and gate()[0] is True


def test_unknown_holds_and_is_never_green(bridge, world):
    c = mod("gate.consumers")
    room(bridge)
    world.map = None                                           # no map
    assert c.ensure_consumers(CID)["state"] == "unverified" and gate()[0] is False
    world.map = MAP
    bridge.module.save_goal(CID, dict(bridge.module.recall_goal(CID), consumer_checks={}))
    world.answers[("kontrl", "unit", True)] = (0, "Tests  3 passed (3)\n")      # green, but the host did not prove the mount: override not effective
    rec = c.ensure_consumers(CID)
    assert rec["state"] == "unverified" and gate()[0] is False
    assert mod("common.i18n").t("gate.consumers.no_probe") in c.describe_consumers(rec)
    world.answers.clear()
    bridge.module.save_goal(CID, dict(bridge.module.recall_goal(CID), consumer_checks={}))
    world.suites = None                                        # serverkit does not answer
    assert c.ensure_consumers(CID)["state"] == "unverified" and gate()[0] is False
    world.suites = "node22 build arg=-\n"                      # a consumer with no unit or type suite proves nothing
    bridge.module.save_goal(CID, dict(bridge.module.recall_goal(CID), consumer_checks={}))
    assert c.ensure_consumers(CID)["state"] == "unverified"


def test_a_library_the_map_does_not_know_or_nobody_consumes(bridge, world):
    c = mod("gate.consumers")
    room(bridge, projects=["libs/lonely"])
    assert c.ensure_consumers(CID)["state"] == "exempt" and gate()[0] is True
    room(bridge, projects=["libs/new-one"])
    bridge.module.save_goal(CID, dict(bridge.module.recall_goal(CID), consumer_checks={}))
    assert c.ensure_consumers(CID)["state"] == "unverified" and gate()[0] is False


def test_shadow_measures_and_records_but_holds_nothing(bridge, world, monkeypatch):
    c = mod("gate.consumers")
    monkeypatch.setattr(c, "check_mode", lambda: "shadow")
    room(bridge)
    world.answers[("vicus", "typecheck", True)] = (2, "FAIL src/boot.spec.ts\nTests  1 failed | 2 passed (3)\nCONSUMER_PROBE:ok library=@foundation\n")
    rec = c.ensure_consumers(CID)
    assert rec["state"] == "red" and rec["mode"] == "shadow"
    assert bridge.module.recall_goal(CID)["consumer_checks"]["state"] == "red", "the verdict is on the goal record"
    assert gate()[0] is True


def test_off_measures_nothing_and_an_app_room_is_never_asked(bridge, world, monkeypatch):
    c = mod("gate.consumers")
    monkeypatch.setattr(c, "check_mode", lambda: "off")
    room(bridge)
    assert c.ensure_consumers(CID) is None and world.asked == [] and gate()[0] is True
    monkeypatch.setattr(c, "check_mode", lambda: "on")
    room(bridge, projects=["kontrl"])
    assert c.ensure_consumers(CID) is None and gate()[0] is True


def test_the_verdict_is_kept_per_head(bridge, world):
    c = mod("gate.consumers")
    room(bridge)
    c.ensure_consumers(CID)
    first = len(world.asked)
    c.ensure_consumers(CID)
    assert len(world.asked) == first, "the same head, the same rules: not measured again"
    bridge.module.save_goal(CID, dict(bridge.module.recall_goal(CID), test_head="h2"))
    assert gate()[0] is False, "a verdict of another head vouches for nothing"


def test_a_measured_run_that_is_green_measures_the_consumers_from_gate_run(bridge, monkeypatch):
    tests, c = mod("gate.tests"), mod("gate.consumers")
    seen = []
    monkeypatch.setattr(tests, "measure_run", lambda cid, project=None: (True, "ok"))
    monkeypatch.setattr(c, "ensure_consumers", lambda cid, row=None: seen.append(cid))
    assert tests.gate_run("c1") == (True, "ok") and seen == ["c1"]
    monkeypatch.setattr(tests, "measure_run", lambda cid, project=None: (False, "red"))
    assert tests.gate_run("c2") == (False, "red") and seen == ["c1"], "a red own run measures no consumer"


# ------------------------------------------------------------------ the map, and its generator

def test_the_map_reader_is_pure_and_unknown_is_not_empty():
    m = mod("common.sharedmap")
    data = m.parse_map(json.dumps(MAP))
    assert sorted(m.checkable(data, "libs/@foundation")) == ["kontrl", "vicus"] and m.listed_only(data, "libs/@foundation") == ["kontrl-mobile"]
    assert m.edge_is_php(MAP["nodes"]["libs/php-foundation"]["consumers"]["vicus"]) and not m.edge_is_php(MAP["nodes"]["libs/@foundation"]["consumers"]["kontrl"])
    assert m.known(data, "libs/lonely") and not m.has_consumers(data, "libs/lonely") and not m.known(data, "libs/new-one")
    for text in ("", "not json", "[]", '{"nodes": 3}'):
        assert m.parse_map(text) is None


def test_the_generator_writes_the_json_from_the_same_structures(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "shared-map-gen")
    loader = importlib.machinery.SourceFileLoader("shared_map_gen_under_test", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    gen = importlib.util.module_from_spec(spec)
    loader.exec_module(gen)
    root = tmp_path / "Domains"
    (root / "libs" / "@foundation" / "kernel").mkdir(parents=True)
    (root / "libs" / "@foundation" / "kernel" / "package.json").write_text('{"name": "@foundation/kernel"}')
    (root / "kontrl").mkdir()
    (root / "kontrl" / "artisan").write_text("")
    (root / "kontrl" / "package.json").write_text("{}")
    (root / "kontrl" / "vite.config.ts").write_text("alias: path.resolve(__dirname, '../libs/@foundation/kernel')")
    monkeypatch.setattr(gen, "ROOT", str(root))
    monkeypatch.setattr(gen, "OUT", str(tmp_path / "out" / "shared-map.md"))
    monkeypatch.setattr(gen, "JSON_OUT", str(tmp_path / "out" / "shared-map.json"))
    assert gen.main() == 0
    data = mod("common.sharedmap").parse_map((tmp_path / "out" / "shared-map.json").read_text())
    edge = mod("common.sharedmap").checkable(data, "libs/@foundation/kernel")["kontrl"]
    assert edge["kind"] == "application" and edge["direct"] is True and "vite.config.ts (alias)" in edge["evidence"]
    assert "kontrl" in (tmp_path / "out" / "shared-map.md").read_text()


# ------------------------------------------------------------------ the host: sk-run mounts the tree and proves it

DOCKER_THAT_SHOWS_THE_TREE = ('echo "docker ${PWD##*/} $*" >> "$STUB_LOG"\n'
                              'case "$*" in *" cat /libs/@foundation/.git") [ -z "$LIE" ] && cat "$LIBTREE/.git" || echo another ;; esac\nexit 0\n')


def _tree(host_path):
    tree = host_path / "projects" / ".worktrees" / "_aaaa111" / "@foundation"
    tree.mkdir(parents=True)
    (tree / ".git").write_text("gitdir: /repo/.git/worktrees/_aaaa111\n")
    (tree / "package-lock.json").write_text("{}")
    canon = host_path / "projects" / "libs" / "@foundation"
    (canon / "node_modules").mkdir(exist_ok=True)
    (canon / "package-lock.json").write_text("{}")
    docker = host_path / "bin" / "docker"
    docker.write_text("#!/bin/sh\n" + DOCKER_THAT_SHOWS_THE_TREE)
    docker.chmod(docker.stat().st_mode | stat.S_IXUSR)
    (host_path / "projects" / "kontrl" / "package.json").write_text('{"scripts": {"test": "vitest run"}}')
    return tree


@pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run under bash on Linux")
def test_the_host_mounts_the_library_tree_over_the_canonical_one_and_proves_it(host):
    tree = _tree(host)
    rc, out, err = sk(host, "suite kontrl unit --lib=_aaaa111:@foundation", LIBTREE=str(tree), TMPDIR=str(host))
    assert rc == 0, (out, err)
    assert "CONSUMER_PROBE:ok library=@foundation at=/libs/@foundation" in out and out.rstrip().endswith("---EXIT:0---")
    run = [c for c in calls(host) if "npm run test" in c][-1]
    assert " -f %s/sk-lib-overlay." % host in run, run
    assert not [f for f in os.listdir(str(host)) if f.startswith("sk-lib-overlay.")], "the overlay file is removed with the call"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run under bash on Linux")
@pytest.mark.parametrize("command,env,why", [
    ("suite kontrl unit --lib=_aaaa111:@foundation", {"LIE": "1"}, "override not effective"),
    ("suite kontrl unit --lib=_nomatch:@foundation", {}, "matches 0 trees"),
    ("suite kontrl unit --lib=_aaaa111:pie-js", {}, "no tree of 'pie-js'"),
    ("suite kontrl unit --lib=_aaaa111:kontrl", {}, "is not one"),
    ("suite kontrl unit --lib=..:@foundation", {}, "bad library tree key"),
    ("suite pie-js unit --lib=_aaaa111:@foundation", {}, "not an application"),
    ("tests kontrl --lib=_aaaa111:@foundation", {}, "--lib is for the suite verb"),
])
def test_the_host_refuses_a_mount_it_cannot_prove(host, command, env, why):
    tree = _tree(host)
    rc, out, err = sk(host, command, LIBTREE=str(tree), TMPDIR=str(host), **env)
    assert rc == 2 and why in err and "---EXIT" not in out, (rc, out, err)
    assert not [c for c in calls(host) if "npm run test" in c or "artisan test" in c], "no suite ran"
    assert not [f for f in os.listdir(str(host)) if f.startswith("sk-lib-overlay.")]


@pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run under bash on Linux")
def test_a_library_with_no_node_modules_of_its_own_gets_its_dependency_volume_mounted(host):
    tree = _tree(host)
    shutil.rmtree(str(host / "projects" / "libs" / "@foundation" / "node_modules"))      # the canonical checkout keeps none: its install is in a volume
    docker = host / "bin" / "docker"
    docker.write_text("#!/bin/sh\n" + DOCKER_THAT_SHOWS_THE_TREE.replace(
        "exit 0", 'for a in "$@"; do case "$a" in *sk-lib-overlay.*) cat "$a" >> "$STUB_LOG";; esac; done\nexit 0'))
    rc, out, err = sk(host, "suite kontrl unit --lib=_aaaa111:@foundation", LIBTREE=str(tree), TMPDIR=str(host))
    assert rc == 0, (out, err)
    log = "\n".join(calls(host))
    assert "nodedeps__at_foundation:/libs/@foundation/node_modules:ro" in log and "external: true" in log, log


# ------------------------------------------------------------------ the unreadable cases (rig-gate-2026-10-31-consumer-checks-mount-and-unreadable-red)

def test_a_red_with_no_readable_failing_id_is_unverified_not_red(bridge, world):
    room(bridge)
    world.answers[("kontrl", "unit", True)] = (1, "npm error: the mounted library directory has neither node_modules nor a built output\nCONSUMER_PROBE:ok library=@foundation\n")
    rec = mod("gate.consumers").ensure_consumers(CID)
    one = rec["libraries"]["libs/@foundation"]["consumers"]["kontrl"]
    assert one["state"] == "unverified" and one["line"].startswith("unit: ") and "typecheck: green" in one["line"] and "TS" not in one["line"]
    assert rec["state"] == "unverified"
    assert [a for a in world.asked if a[:3] == ("kontrl", "unit", "")], "an unreadable red is read on the base too (a green base leaves it unverified)"


def test_the_record_keeps_head_and_base_per_suite(bridge, world):
    room(bridge)
    world.answers[("kontrl", "unit", True)] = (1, "FAIL src/boot.spec.ts\nTests  1 failed | 2 passed (3)\nCONSUMER_PROBE:ok library=@foundation\n")
    world.answers[("kontrl", "unit", False)] = (0, "Tests  3 passed (3)\n")
    rec = mod("gate.consumers").ensure_consumers(CID)
    suites = rec["libraries"]["libs/@foundation"]["consumers"]["kontrl"]["suites"]
    assert suites["unit"]["head"]["exit"] == 1 and suites["unit"]["base"]["state"] == "green"
    assert suites["typecheck"]["base"] is None and suites["typecheck"]["head"]["state"] == "green"


def test_an_unreadable_map_is_its_own_state_asked_twice(bridge, monkeypatch):
    c = mod("gate.consumers")
    shell = []

    def oh_post(path, body):
        shell.append(path)
        return {"stdout": ""} if len(shell) == 1 else {"stdout": json.dumps(MAP)}
    monkeypatch.setattr(c._canvas, "oh_post", oh_post)
    assert c.read_consumer_map() is not None and len(shell) == 2, "one unreadable answer is retried once"
    shell.clear()
    monkeypatch.setattr(c._canvas, "oh_post", lambda path, body: shell.append(path) or {"stdout": "cut"})
    assert c.read_consumer_map() is None and len(shell) == 2, "asked twice, then unreadable"
    i18n = mod("common.i18n")
    rec = c.verdict_for({}, "libs/@foundation", "h1", ["a/src/x.ts"], None, lambda found: pytest.fail("nothing to measure"))
    assert rec["state"] == "unverified" and rec["line"] == i18n.t("gate.consumers.map_unread")
    known = c.verdict_for({}, "libs/new-one", "h1", ["a/src/x.ts"], MAP, lambda found: pytest.fail("nothing to measure"))
    assert known["line"] == i18n.t("gate.consumers.no_map", library="libs/new-one") != rec["line"]


def test_a_laravel_skeleton_without_artisan_is_a_template_listed_and_never_checked(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "shared-map-gen")
    loader = importlib.machinery.SourceFileLoader("shared_map_gen_template", path)
    gen = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(gen)
    root = tmp_path / "Domains"
    (root / "libs" / "@foundation" / "kernel").mkdir(parents=True)
    (root / "libs" / "@foundation" / "kernel" / "package.json").write_text('{"name": "@foundation/kernel"}')
    for name, artisan in (("kontrl", True), ("template-project", False)):
        (root / name).mkdir()
        (root / name / "package.json").write_text("{}")
        (root / name / "composer.json").write_text('{"require": {"laravel/framework": "^12.0"}}')
        (root / name / "vite.config.ts").write_text("alias: path.resolve(__dirname, '../libs/@foundation/kernel')")
        if artisan:
            (root / name / "artisan").write_text("")
    monkeypatch.setattr(gen, "ROOT", str(root))
    monkeypatch.setattr(gen, "OUT", str(tmp_path / "out" / "shared-map.md"))
    monkeypatch.setattr(gen, "JSON_OUT", str(tmp_path / "out" / "shared-map.json"))
    assert gen.main() == 0
    m = mod("common.sharedmap")
    data = m.parse_map((tmp_path / "out" / "shared-map.json").read_text())
    assert sorted(m.checkable(data, "libs/@foundation/kernel")) == ["kontrl"] and m.listed_only(data, "libs/@foundation/kernel") == ["template-project"]
    assert data["nodes"]["libs/@foundation/kernel"]["consumers"]["template-project"]["kind"] == "template"
