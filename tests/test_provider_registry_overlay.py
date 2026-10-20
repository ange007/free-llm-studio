"""The registry is shipped data an install replaces; a host's own providers live in `providers-registry.local.json` beside it,
laid over it by `provider_map.read_registry` for every reader. Nothing installs that file, so an addition survives an install."""
import json
import os

import pytest

import conftest


@pytest.fixture
def pm():
    module = conftest.load_provider_map()
    module.RECHECK_SECONDS = 0
    return module


def _registry(tmp_path, monkeypatch, providers):
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"providers": providers}), encoding="utf-8")
    monkeypatch.setenv("LITELLM_REGISTRY", str(path))
    return path


def _overlay(path, data):
    local = path.parent / "providers-registry.local.json"
    local.write_text(json.dumps(data), encoding="utf-8")
    return local


def test_without_an_overlay_the_registry_read_is_the_shipped_file_as_it_is(pm):
    shipped = os.path.join(conftest.REPO_ROOT, "core", "litellm", "providers-registry.json")
    assert not os.path.exists(pm.overlay_path(shipped)), "this checkout has no overlay, as the rig has none"
    with open(shipped, encoding="utf-8") as handle:
        assert pm.read_registry(shipped) == json.load(handle)


def test_a_provider_a_host_added_survives_beside_the_shipped_registry(tmp_path, monkeypatch, pm):
    path = _registry(tmp_path, monkeypatch, [{"id": "acme", "allowance": "acme", "prefix": "acme_ai/", "env": ["ACME_API_KEY"]}])
    assert pm.basket_of("mine/x") is None
    _overlay(path, {"providers": [{"id": "mine", "prefix": "mine/", "api_base": "https://mine.test/v1", "env": ["MINE_KEY"]}]})
    assert pm.basket_of("mine/x") == "mine" and pm.env_of("mine") == "MINE_KEY", "seen as soon as the overlay is there"
    assert pm.basket_of("acme_ai/x") == "acme", "and the shipped providers are still known"
    assert [row["id"] for row in pm.read_registry(str(path))["providers"]] == ["acme", "mine"]
    # an install replaces the shipped file; the host's addition is a different file and stays
    path.write_text(json.dumps({"providers": [{"id": "acme", "prefix": "acme_ai/"}, {"id": "newer", "prefix": "newer/"}]}), encoding="utf-8")
    os.utime(path, (5, 5))
    assert pm.basket_of("mine/x") == "mine" and pm.basket_of("newer/x") == "newer"


def test_an_overlay_entry_with_a_shipped_id_changes_only_the_fields_it_names(tmp_path, monkeypatch, pm):
    path = _registry(tmp_path, monkeypatch, [{"id": "acme", "prefix": "acme_ai/", "api_base": "https://old.test/v1", "env": ["ACME_KEY"]}])
    data = json.loads(path.read_text(encoding="utf-8"))
    data["caps"] = {"rpm": {"acme": 10}, "tpm": {"acme": 99}}
    path.write_text(json.dumps(data), encoding="utf-8")
    _overlay(path, {"providers": [{"id": "acme", "api_base": "https://new.test/v1"}], "caps": {"rpm": {"mine": 5}}})
    merged = pm.read_registry(str(path))
    assert merged["providers"] == [{"id": "acme", "prefix": "acme_ai/", "api_base": "https://new.test/v1", "env": ["ACME_KEY"]}]
    assert merged["caps"] == {"rpm": {"mine": 5}, "tpm": {"acme": 99}}, "one level deep, the host's value wins"
    assert pm.basket_of("https://new.test/v1") == "acme" and pm.basket_of("https://old.test/v1") is None


def test_an_overlay_that_cannot_be_read_is_loud_and_a_good_view_survives_it(tmp_path, monkeypatch, pm):
    path = _registry(tmp_path, monkeypatch, [{"id": "acme", "prefix": "acme/"}])
    local = _overlay(path, {"providers": [{"id": "mine", "prefix": "mine/"}]})
    assert pm.basket_of("mine/x") == "mine"
    local.write_text("{ not json", encoding="utf-8")
    os.utime(local, (7, 7))
    assert pm.basket_of("mine/x") == "mine", "the last good view is kept"
    with pytest.raises(ValueError):
        pm.read_registry(str(path))
    pm.reset()
    with pytest.raises(pm.RegistryError):
        pm.basket_of("acme/x")                                       # no good view to fall back on: said, not skipped
    local.write_text("[1]", encoding="utf-8")
    with pytest.raises(ValueError):
        pm.read_registry(str(path))


def test_the_overlay_can_be_named_by_the_environment(tmp_path, monkeypatch, pm):
    _registry(tmp_path, monkeypatch, [{"id": "acme", "prefix": "acme/"}])
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text(json.dumps({"providers": [{"id": "mine", "prefix": "mine/"}]}), encoding="utf-8")
    monkeypatch.setenv("PROVIDER_REGISTRY_LOCAL", str(elsewhere))
    assert pm.basket_of("mine/x") == "mine"


def test_every_tool_that_reads_the_registry_file_reads_it_through_provider_map():
    """A tool that json.load()s the registry file itself would not see the host's additions."""
    offenders = []
    for name, path in conftest.gateway_tree():
        if "/" in name or name in ("provider_map.py",) or name.endswith((".json", ".yaml", ".md", ".service", ".timer", ".conf")):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            for number, line in enumerate(handle, 1):
                if "json.load" in line and ("REGISTRY" in line) and "provider_map" not in line:
                    offenders.append("%s:%d" % (name, number))
    assert not offenders, offenders
