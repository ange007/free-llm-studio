"""A consumer suite that is red with no readable failing test is read against the canonical library too
(docs/TASKS/done/rig-gate-2026-11-10-a-consumer-suite-red-with-no-readable-failure-is-read-on-the-base.md).

kontrl's unit suite runs vue-block-builder's tests first; their vue3 config did not load (`@vitejs/plugin-vue` missing from the canonical
checkout's node_modules), so the run exits 1 with no failing test named - with the library at the branch and on the canonical library alike.
`judge_suite` called that unverified without asking the base, so every vue-edit-form-inputs merge would have been held for a red the change
did not cause. The same unreadable red on the base is green ("red on the base"); a green, earlier-stopping or unreadable base stays unverified.
"""
import os
import stat
import sys

import pytest

from test_consumer_gate import CID, mod, room, world  # noqa: F401  (the faked serverkit, map and landing tree)
from test_sk_run_gate import calls, host, sk  # noqa: F401  (the sk-run-under-bash fixture)

PROBE = "CONSUMER_PROBE:ok library=@foundation\n"
HEADER = "---SUITE pack=node22@ef691ea9 suite=unit parser=vitest tree=1ea17bd8a---\n"
CRASH = ("> vue-block-builder@0.2.0 test:vue3\n> vitest run --config vitest.config.vue3.ts\n\n"
         "failed to load config from /components/vue-block-builder/vitest.config.vue3.ts\n\n"
         "⎯⎯⎯ Unhandled Error ⎯⎯⎯\n"
         "Error [ERR_MODULE_NOT_FOUND]: Cannot find package '@vitejs/plugin-vue' imported from "
         "/components/vue-block-builder/vitest.config.vue3.ts.timestamp-%s-15eec04fb36e6.mjs\n")


def run_text(passed, stamp="1794334062251"):
    """kontrl's unit output: the vue2 line passed `passed` tests, then the vue3 config did not load."""
    return (HEADER + " ✓ src/__tests__/unit/composables/useWindowWidth.spec.ts  (3 tests) 53ms\n\n"
            " Test Files  %d passed (%d)\n      Tests  %d passed (%d)\n\n" % (passed // 10 or 1, passed // 10 or 1, passed, passed) + CRASH % stamp)


def kontrl_unit(rec):
    return rec["libraries"]["libs/@foundation"]["consumers"]["kontrl"]["suites"]["unit"], rec["libraries"]["libs/@foundation"]["consumers"]["kontrl"]


def test_the_fixture_is_an_unreadable_red():
    said = mod("actions.result").interpret({"exit_code": 1, "output": run_text(1341) + "---EXIT:1---"}, "kontrl unit")
    assert said["state"] == "red" and mod("actions.result").failing_ids(said["said"]) is None


def test_the_same_unreadable_red_on_the_base_is_not_the_branchs(bridge, world):
    room(bridge)
    world.answers[("kontrl", "unit", True)] = (1, run_text(1341) + PROBE)
    world.answers[("kontrl", "unit", False)] = (1, run_text(1341, stamp="1794334999999"))
    rec = mod("gate.consumers").ensure_consumers(CID)
    unit, kontrl = kontrl_unit(rec)
    assert ("kontrl", "unit", "", "") in world.asked, "an unreadable red is read on the canonical library"
    assert unit["state"] == "green" and unit["base"] == {"state": "red", "exit": 1}, unit
    assert kontrl["state"] == "green" and "unit: " in kontrl["line"]
    assert rec["state"] == "green"


@pytest.mark.parametrize("base,why", [
    ((0, "Tests  1341 passed (1341)\n"), "a green base: the candidate broke the run"),
    ((1, run_text(1500)), "the base passed more tests before it stopped: the candidate stopped earlier"),
    ((2, run_text(1341)), "another exit code is another failure"),
    ((1, "FAIL src/boot.spec.ts > boots\nTests  1 failed | 2 passed (3)\n"), "a readable base red is not the candidate's unreadable one"),
])
def test_a_base_that_is_not_the_same_unreadable_red_leaves_it_unverified(bridge, world, base, why):
    room(bridge)
    world.answers[("kontrl", "unit", True)] = (1, run_text(1341) + PROBE)
    world.answers[("kontrl", "unit", False)] = base
    rec = mod("gate.consumers").ensure_consumers(CID)
    unit, _kontrl = kontrl_unit(rec)
    assert ("kontrl", "unit", "", "") in world.asked
    assert unit["state"] == "unverified" and unit["base"]["exit"] == base[0], why
    assert rec["state"] == "unverified", why


def test_a_base_that_cannot_be_read_leaves_it_unverified(bridge, world, monkeypatch):
    room(bridge)
    world.answers[("kontrl", "unit", True)] = (1, run_text(1341) + PROBE)
    c = mod("gate.consumers")
    monkeypatch.setattr(c._serverkit, "sk_post", lambda path, form, timeout=0: world.sk_post(path, form, timeout) if form.get("library_tree") else None)
    rec = c.ensure_consumers(CID)
    unit, _kontrl = kontrl_unit(rec)
    assert unit["state"] == "unverified" and unit["base"]["state"] == "unreachable", unit


# ------------------------------------------------------------------ the root: the app container sees a library's install where its checkout keeps none

DOCKER_THAT_SHOWS_THE_DEPS = ('echo "docker ${PWD##*/} $*" >> "$STUB_LOG"\n'
                              'for a in "$@"; do case "$a" in *sk-lib-deps.*) cat "$a" >> "$STUB_LOG";; esac; done\nexit 0\n')


@pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run under bash on Linux")
def test_an_apps_unit_run_mounts_the_install_of_a_library_whose_checkout_keeps_none(host):
    comps = host / "projects" / "components"
    for name, own in (("vue-edit-form-inputs", False), ("vue-block-builder", True)):
        (comps / name / "node_modules").mkdir(parents=True)          # an empty directory is no install
        (comps / name / "package.json").write_text("{}")
        if own:
            (comps / name / "node_modules" / ".package-lock.json").write_text("{}")
    (host / "projects" / "kontrl" / "package.json").write_text('{"scripts": {"test": "vitest run"}}')
    docker = host / "bin" / "docker"
    docker.write_text("#!/bin/sh\n" + DOCKER_THAT_SHOWS_THE_DEPS)
    docker.chmod(docker.stat().st_mode | stat.S_IXUSR)
    rc, out, err = sk(host, "suite kontrl unit", TMPDIR=str(host))
    assert rc == 0, (out, err)
    log = "\n".join(calls(host))
    run = [c for c in calls(host) if "npm run test" in c][-1]
    assert " -f %s/sk-lib-deps." % host in run, run
    assert '"nodedeps_vue-edit-form-inputs:/components/vue-edit-form-inputs/node_modules:ro"' in log, log
    assert "nodedeps_vue-block-builder:" not in log, "a checkout with its own install keeps it"
    assert "external: true" in log
    assert not [f for f in os.listdir(str(host)) if f.startswith("sk-lib-deps.")], "the file is removed with the call"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="runs sk-run under bash on Linux")
def test_a_php_run_and_a_build_get_no_library_dependencies(host):
    comps = host / "projects" / "components" / "vue-edit-form-inputs"
    comps.mkdir(parents=True)
    (comps / "package.json").write_text("{}")
    (host / "projects" / "kontrl" / "package.json").write_text('{"scripts": {"test": "vitest run", "build": "vite build"}}')
    for command in ("tests kontrl", "npm kontrl build"):
        sk(host, command, TMPDIR=str(host))
    assert not [c for c in calls(host) if "sk-lib-deps." in c]
