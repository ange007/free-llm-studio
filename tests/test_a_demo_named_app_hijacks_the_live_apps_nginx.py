"""a-demo-named-app-hijacks-the-live-apps-nginx (sk-demo.py, sk-run).

Measured 2026-09-28/29: every demo/preview stack routes a service the project itself is free to name
`app` or `web` (poster-gen-demo and a pie-js preview both did). Compose always gives a service it manages
the network attachment for an alias equal to the service's own name - so joining the shared `proxy`
network the ordinary way made both containers answer to the bare name `app` on that network, which is
also the name kontrl's and vicus's own nginx look up for their real, own `app` service. vicus-web picked
one of the demo containers on a restart and served 502s from ~21:05 to ~22:26 UTC.

`sk-traefik-route.py` never reads that alias - it targets the container by its compose-assigned name
(`<stack>-<service>-1`), which stays unique on its own - so the fix is to stop compose from managing the
routed service's `proxy` attachment at all: `sk-demo.py`'s override no longer puts `proxy` in any
service's `networks:`, and `sk-run` joins the container to `proxy` afterwards, by container id, carrying
no alias.
"""
import importlib.machinery
import importlib.util
import itertools
import os
import sys

import skrun_src

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SK_DEMO_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-demo.py")
SK_RUN_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run")

_counter = itertools.count()


def _load_sk_demo():
    name = "sk_demo_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, SK_DEMO_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_override_never_puts_the_routed_service_on_proxy():
    """The bug's exact shape: a project whose compose.demo.yaml routes a service called `app`."""
    skdemo = _load_sk_demo()
    data = {"services": {"app": {"image": "php:8.3-cli", "ports": ["8080:80"]}}}
    text = skdemo.override_text(data, "/opt/data/cloud/mega/Domains/poster-gen/demo",
                                 "poster-gen-demo", 8405, "app", 80, "now")
    assert "proxy" not in text, "the override must never join proxy itself - sk-run does it, unaliased"

    import yaml
    parsed = yaml.safe_load(text.replace("!override", "").replace("!reset", ""))
    assert parsed["services"]["app"].get("networks") in (["default"], None)


def test_override_never_puts_a_web_named_service_on_proxy():
    """The same shape when the routed service is named `web`, the other name check() ever picks."""
    skdemo = _load_sk_demo()
    data = {"services": {
        "web": {"image": "nginx:alpine", "ports": ["8080:80"]},
        "db": {"image": "postgres:16-alpine"},
    }}
    text = skdemo.override_text(data, "/opt/data/cloud/mega/Domains/some-project",
                                 "some-project-demo", 8410, "web", 80, "now")
    assert "proxy" not in text


def test_sk_run_never_lists_proxy_in_the_generated_demo_compose_file():
    """kind=php/static (sk-run's own generated docker-compose.yml, not sk-demo.py) had the same bug:
    the hardcoded `app` service joined `proxy` the ordinary, compose-managed way."""
    text = skrun_src.text()
    marker = 'echo "  app:"'
    start = text.index(marker)
    # The block this test is about ends once the heredoc-style generator closes its redirect.
    end = text.index('} > "$STACKS/$name/docker-compose.yml"', start)
    block = text[start:end]
    assert "- proxy" not in block, "the generated compose file must not declare `proxy` on the app service"
    assert "docker network connect proxy" in text, \
        "sk-run must join proxy itself, by container id, after `up` - with no alias"
