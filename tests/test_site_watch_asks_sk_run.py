import json
import subprocess
import types

from conftest import REPO_ROOT, load_symbols_from_script

SCRIPT = REPO_ROOT + "/devtools-stacks/host-scripts/site-watch"

APPS = """refused=auctia where=auctia why=no-stack
app=dx12-probe kind=application source=dx12-probe managed=yes expires=- demo=-
app=kontrl-mobile kind=standalone source=kontrl-mobile managed=no expires=- demo=-
app=kontrl kind=application source=kontrl managed=no expires=- demo=-
app=vicus kind=application source=vicus managed=no expires=- demo=-
app=pie-js kind=component source=components/pie-js managed=no expires=- demo=compose
app=pie-js-demo kind=stack source=components/pie-js managed=yes expires=- demo=compose
---EXIT:0---
"""


def _load(run=None, rig=None):
    rigconf = types.SimpleNamespace(get=lambda name, fallback="": (rig or {}).get(name) or fallback,
                                    bridge_dir=lambda *parts: "/".join(("/bridge",) + parts))
    ns = load_symbols_from_script(SCRIPT, ["CONF", "DEFAULTS", "parse_apps", "discover"], {
        "rigconf": rigconf, "subprocess": types.SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired),
        "os": __import__("os")})
    return ns


def _conf(ns, **over):
    return dict(ns["DEFAULTS"], **over)


def test_sites_are_the_owners_applications_at_their_dev_domain():
    ns = _load()
    assert ns["parse_apps"](APPS) == [("kontrl", "kontrl.now"), ("vicus", "vicus.now")]


def test_the_dev_domain_suffix_comes_from_the_rig_conf():
    ns = _load(rig={"DEV_DOMAIN": "dev"})
    assert ns["parse_apps"](APPS)[0] == ("kontrl", "kontrl.dev")


def test_discover_asks_sk_run_apps_over_the_serverkit_mcp_key():
    seen = {}

    def run(argv, **kw):
        seen["argv"] = argv
        return types.SimpleNamespace(returncode=0, stdout=APPS, stderr="")
    ns = _load(run, {"APPHOST": "10.0.0.5"})
    assert ns["discover"](_conf(ns)) == [("kontrl", "kontrl.now"), ("vicus", "vicus.now")]
    argv = seen["argv"]
    assert argv[0] == "ssh" and argv[-1] == "apps" and "root@10.0.0.5" in argv
    assert argv[argv.index("-i") + 1] == "/opt/stacks/serverkit-mcp/id_sk"
    assert "BatchMode=yes" in argv


def test_conf_ssh_host_beats_rig_conf():
    seen = {}

    def run(argv, **kw):
        seen["argv"] = argv
        return types.SimpleNamespace(returncode=0, stdout=APPS, stderr="")
    ns = _load(run, {"APPHOST": "10.0.0.5"})
    ns["discover"](_conf(ns, ssh_host="10.9.9.9"))
    assert "root@10.9.9.9" in seen["argv"]


def test_a_failed_ask_is_none_not_an_empty_list():
    for result in (types.SimpleNamespace(returncode=255, stdout="", stderr="no route"),
                   types.SimpleNamespace(returncode=0, stdout="app=vicus kind=application managed=no\n", stderr="")):
        ns = _load(lambda argv, **kw: result, {"APPHOST": "10.0.0.5"})
        assert ns["discover"](_conf(ns)) is None

    def boom(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 60)
    ns = _load(boom, {"APPHOST": "10.0.0.5"})
    assert ns["discover"](_conf(ns)) is None


def test_no_application_host_is_a_failed_ask():
    ns = _load(lambda argv, **kw: (_ for _ in ()).throw(AssertionError("must not dial")))
    assert ns["discover"](_conf(ns)) is None


def test_the_script_no_longer_depends_on_serverkit_or_its_mcp():
    src = open(SCRIPT, encoding="utf-8").read()
    assert "mcp_call" not in src and "8933" not in src and "list_apps" not in src
