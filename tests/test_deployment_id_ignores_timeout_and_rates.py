"""A timeout/rpm/tpm written to config.yaml must not change a deployment's id (live_timeout.keep_ids_stable).

Measured 2026-10-10 on 104: after `model-plan --adapt` changed the timeout of three one-row lanes, LiteLLM's
scheduled reconcile deleted those deployments from the running router (their id, a hash of all litellm_params,
no longer matched the config's), and the gateway answered `400 Invalid model name` for them. The Router is a
stand-in with the real hash's one relevant property: every litellm_param is in it."""
import hashlib
import importlib.util
import os
import re

import conftest

LITELLM = conftest.GATEWAY_DIR


def _load(name):
    spec = importlib.util.spec_from_file_location(name, conftest.gateway_file(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Router:
    @staticmethod
    def generate_model_id(model_group, litellm_params):
        return hashlib.sha256(repr((model_group, sorted(litellm_params.items()))).encode()).hexdigest()


def test_the_id_survives_a_timeout_and_rate_change():
    live = _load("live_timeout")
    row = {"model": "p/m", "api_key": "k", "timeout": 120}
    before = Router.generate_model_id("lane", row)
    live.keep_ids_stable(Router)
    live.keep_ids_stable(Router)                                   # idempotent
    assert Router.generate_model_id("lane", dict(row, timeout=195, rpm=7, tpm=900)) == \
        Router.generate_model_id("lane", row)
    assert Router.generate_model_id("lane", row) != before         # the wrapper is in effect
    assert Router.generate_model_id("lane", dict(row, model="p/other")) != Router.generate_model_id("lane", row)
    assert Router.generate_model_id("lane-b", row) != Router.generate_model_id("lane", row)


def test_the_volatile_set_is_what_the_restart_view_leaves_out_of_a_row():
    """gateway_store.restart_view decides whether a row is one the running proxy holds; it must ignore exactly what the
    proxy leaves out of the id, and the rates live_timeout applies in place are part of it (2026-10-26: no soft restart)."""
    live = _load("live_timeout")
    volatile = set(live.VOLATILE_PARAMS)
    assert set(_load("gateway_store").ID_FREE_PARAMS) == volatile
    assert set(live.RATE_PARAMS) <= volatile
    text = open(os.path.join(LITELLM, "litellm-reload"), encoding="utf-8").read()
    assert "SOFT_PARAMS" not in text, "the rpm/tpm drift goes in live: no soft hash, no 6 h restart"
