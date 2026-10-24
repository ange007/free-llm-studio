"""rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes: rig-update's gateway rollback runs the upgrade's
--post-install scripts before it starts the old proxy, so a rollback that had to reinstall from PyPI does not bring back the
crash the local fixes cure. The gateway agent's own code (embedded in rig-update) runs here with the system calls stubbed."""
import types

import conftest

RIG_UPDATE = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-update"


def _agent(tmp_path, versions, post_rc):
    """The gateway agent's namespace with every host call stubbed -> (namespace, commands run, result)."""
    mod = conftest._load_module_from_path(RIG_UPDATE, "rig_update_rollback", {})
    ns = {"__name__": "rig_update_agent"}
    exec(compile(mod.COMMON + mod.GATEWAY, "rig-update-gateway-agent", "exec"), ns)
    ran, said = [], {}

    def run(cmd, env=None, timeout=900, input=None):
        ran.append(list(cmd))
        rc = post_rc if cmd[0] == "python3" else 0
        return types.SimpleNamespace(returncode=rc, stdout="", stderr="refused: an unknown line" if rc else "")

    (tmp_path / "backup").mkdir()
    ns.update(run=run, T=str(tmp_path / "tool"), ETC=str(tmp_path / "etc"),
              dist=lambda name, root=None: (versions.pop(0), ""),
              _install_cmd=lambda p, *a: (["uv", "tool", "install", "litellm==" + p["version"]], {}),
              prisma=lambda args, **k: ran.append(["prisma"] + list(args)),
              proxy_schema=lambda: "/nonexistent/schema.prisma", extras=lambda root=None: ("/x/schema.prisma", "", []),
              readiness=lambda: (200, {"litellm_version": "1.99.0"}),
              time=types.SimpleNamespace(time=__import__("time").time, sleep=lambda s: None),
              result=lambda **kw: said.update(kw))
    return ns, ran, said


def _rollback(ns, tmp_path):
    ns["c_rollback"]({"dir": str(tmp_path / "backup"), "expect": "1.99.0", "with": [], "python": "3.13",
                      "post_install": ["/tmp/rig-update-post-0-litellm-local-fixes"], "timeout": 30})


def test_a_rollback_from_pypi_puts_the_local_fixes_back_before_the_proxy_starts(tmp_path):
    ns, ran, said = _agent(tmp_path, ["1.98.0", "1.99.0"], post_rc=0)       # the hard-linked copy is not 1.99.0
    _rollback(ns, tmp_path)
    order = [" ".join(c[:2]) for c in ran]
    assert order.index("uv tool") < order.index("python3 /tmp/rig-update-post-0-litellm-local-fixes") < order.index("systemctl start")
    assert said["ok"] is True
    assert any(s.startswith("reinstalled from PyPI") for s in said["steps"])
    assert any(s.startswith("post-install rig-update-post-0-litellm-local-fixes -> rc 0") for s in said["steps"])


def test_the_hard_linked_copy_runs_the_same_scripts_where_they_are_a_no_op(tmp_path):
    ns, ran, said = _agent(tmp_path, ["1.99.0"], post_rc=0)
    _rollback(ns, tmp_path)
    assert ["python3", "/tmp/rig-update-post-0-litellm-local-fixes"] in ran and said["ok"] is True
    assert not any(c[0] == "uv" for c in ran)


def test_fixes_that_cannot_be_put_back_fail_the_rollback_with_the_reason_and_the_proxy_still_starts(tmp_path):
    ns, ran, said = _agent(tmp_path, ["1.98.0", "1.99.0"], post_rc=2)
    _rollback(ns, tmp_path)
    assert said["ok"] is False and ["systemctl", "start", "litellm"] in ran
    assert "[!!] the local fixes could not be put back: litellm 1.99.0 starts without them" in said["steps"]
    assert any("rc 2 refused: an unknown line" in s for s in said["steps"])


def test_the_upgrade_and_the_rollback_get_the_same_pushed_scripts():
    text = open(RIG_UPDATE, encoding="utf-8").read()
    assert '"post_install", {"paths": inside}' in text and '"post_install": inside' in text
    assert "WITHOUT the local fixes" not in text                        # the warning that asked a person to do it is gone
