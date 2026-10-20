"""One .env name, one provider (2026-10-07: `opencode` and `opencode_zen` both read OPENCODE_API_KEY; the owner removed Zen
in the panel, `provider-apply` forgot the shared name, and 35 live deployments of the Go subscription lost their key).

Two things hold now: the registry gives every provider its own env name unless it says the sharing out loud
(`env_shared_with`), and taking a provider out never unsets a name another registry provider still lists.
Tier 1: stdlib only, no host."""
import importlib.machinery
import importlib.util
import json
import os
import sys
import time

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
REGISTRY = os.path.join(LITELLM, "providers-registry.json")


def _names(entry):
    return list(entry.get("env") or []) + list(entry.get("env_derived") or {})


def _sharing(providers):
    """{name: [ids]} for every name listed by more than one provider."""
    owners = {}
    for entry in providers:
        for name in _names(entry):
            owners.setdefault(name, []).append(entry["id"])
    return {name: ids for name, ids in owners.items() if len(ids) > 1}


def test_no_two_registry_providers_share_an_env_name_unless_the_registry_says_so():
    providers = json.load(open(REGISTRY, encoding="utf-8"))["providers"]
    by_id = {entry["id"]: entry for entry in providers}
    for name, ids in _sharing(providers).items():
        for one in ids:
            declared = set(by_id[one].get("env_shared_with") or [])
            assert set(ids) - {one} <= declared, (
                "%s is read by %s: each must list the others in `env_shared_with`, or get its own name" % (name, ids))


def test_the_two_opencode_plans_have_their_own_names():
    providers = {entry["id"]: entry for entry in json.load(open(REGISTRY, encoding="utf-8"))["providers"]}
    assert providers["opencode"]["env"] == ["OPENCODE_GO_API_KEY"]
    assert providers["opencode_zen"]["env"] == ["OPENCODE_ZEN_API_KEY"]


def test_the_docs_copy_of_the_registry_names_them_the_same_way():
    here = json.load(open(REGISTRY, encoding="utf-8"))["providers"]
    docs = json.load(open(os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json"), encoding="utf-8"))["providers"]
    assert {e["id"]: _names(e) for e in here} == {e["id"]: _names(e) for e in docs}


def test_the_uniqueness_check_catches_an_undeclared_share():
    fixture = [{"id": "a", "env": ["K"]}, {"id": "b", "env": ["K"]}, {"id": "c", "env": ["C"], "env_derived": {"D": "x"}}]
    assert _sharing(fixture) == {"K": ["a", "b"]}


# ---- the forget guard, on the real provider-apply with a fixture registry
@pytest.fixture
def apply_tool(monkeypatch):
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    loader = importlib.machinery.SourceFileLoader("t_provider_apply_env", os.path.join(LITELLM, "provider-apply"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    tool = importlib.util.module_from_spec(spec)
    loader.exec_module(tool)
    return tool


KNOWN = {
    "go": {"id": "go", "env": ["SHARED_KEY"]},
    "zen": {"id": "zen", "env": ["SHARED_KEY"], "env_derived": {"ZEN_BASE": "https://x/${ZEN_ACCOUNT}"}},
    "solo": {"id": "solo", "env": ["SOLO_KEY"]},
}


def _remove(tool, monkeypatch, tmp_path, provider, dry_run):
    present = {"SHARED_KEY", "SOLO_KEY", "ZEN_BASE"}
    unset = []
    monkeypatch.setattr(tool, "env_has", lambda name: name in present)
    monkeypatch.setattr(tool, "env_unset", lambda name: unset.append(name) or True)
    monkeypatch.setattr(tool, "policy_forget", lambda basket: [])
    monkeypatch.setattr(tool, "record_provenance", lambda basket, why: None)
    monkeypatch.setattr(tool, "unroute_provider", lambda item, provider: None)
    request = tmp_path / "req.json"
    request.write_text(json.dumps({"provider": provider, "action": "remove", "written": time.time()}))
    return tool.handle(str(request), KNOWN, {}, dry_run), unset


@pytest.mark.parametrize("dry_run", [True, False])
def test_removing_a_provider_keeps_a_name_a_sibling_still_reads(apply_tool, monkeypatch, tmp_path, dry_run):
    out, unset = _remove(apply_tool, monkeypatch, tmp_path, "zen", dry_run)
    assert "SHARED_KEY" not in unset, "the sibling's key must survive"
    assert "kept SHARED_KEY: still used by go" in out["did"]
    if not dry_run:
        assert unset == ["ZEN_BASE"] and "forgot ZEN_BASE" in out["did"], "its own derived name still goes"


def test_removing_a_provider_with_a_name_of_its_own_still_forgets_it(apply_tool, monkeypatch, tmp_path):
    out, unset = _remove(apply_tool, monkeypatch, tmp_path, "solo", False)
    assert unset == ["SOLO_KEY"] and "forgot SOLO_KEY" in out["did"]


def test_a_disabled_sibling_still_protects_the_name(apply_tool):
    assert apply_tool.env_kept_by(KNOWN, "go", "SHARED_KEY") == ["zen"]
    assert apply_tool.env_kept_by(KNOWN, "solo", "SOLO_KEY") == []
