"""The registry the panel reads is the gateway's merged copy (shipped + the host's overlay, with its `_hash`), carried by litellm-usage-push as
`providers-registry.merged.json`: read with its hash checked, from nowhere else, and shown as "registry not carried" when it is not there
(rigcore.panel.carried_registry; design docs/research/2026-10-20-one-identity-layer-design.md, "The registry the panel reads").

The hash recipe is core's `identity.registry_hash`; the panel holds the same three lines until it imports the core's copy, and this test holds them equal."""
import json
import sys
import os

import pytest

import conftest
import carried_registry_fixture as fixture
import rigcore.panel.carried_registry as carried

CORE_IDENTITY = os.path.join(conftest.REPO_ROOT, "core", "lib", "identity.py")


def _identity():
    return conftest._load_module_from_path(CORE_IDENTITY, "identity_core_for_carried_registry", {})


def test_the_panels_hash_is_the_cores():
    ident = _identity()
    with open(fixture.SHIPPED, encoding="utf-8") as handle:
        data = json.load(handle)
    assert carried.registry_digest(data) == ident.registry_hash(data)
    assert carried.registry_digest(dict(data, _hash="x")) == carried.registry_digest(data), "the stated hash is not part of what it hashes"
    overlay = ident.merge_registry(data, {"providers": [{"id": "fixture_x", "api_base": "https://x.example/v1"}], "caps": {"a": 1}})
    assert carried.registry_digest(overlay) == ident.registry_hash(overlay) != carried.registry_digest(data)


def test_a_carried_copy_that_states_its_hash_is_read(tmp_path):
    path = fixture.write(tmp_path / carried.NAME)
    registry, why = carried.read_carried(path)
    assert why == "" and registry["providers"] and registry["_hash"] == carried.registry_digest(registry)


def test_an_overlay_only_provider_is_in_the_carried_copy_the_panel_reads(tmp_path):
    ident = _identity()
    with open(fixture.SHIPPED, encoding="utf-8") as handle:
        shipped = json.load(handle)
    merged = ident.merge_registry(shipped, {"providers": [{"id": "fixture_x", "api_base": "https://x.example/v1"}]})
    registry, why = carried.read_carried(fixture.write(tmp_path / carried.NAME, merged))
    assert why == "" and "fixture_x" in [row["id"] for row in registry["providers"]]


def test_a_missing_copy_is_registry_not_carried(tmp_path):
    registry, why = carried.read_carried(carried.carried_path(str(tmp_path)))
    assert registry == {} and why.startswith(carried.NOT_CARRIED) and carried.NAME in why


def test_a_torn_or_edited_copy_is_refused(tmp_path):
    path = fixture.write(tmp_path / carried.NAME)
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    data["providers"][0]["api_base"] = "https://edited.example/v1"                 # the bytes moved, the stated hash did not
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    assert carried.read_carried(path) == ({}, "the carried registry does not match its hash (a torn or edited copy)")
    del data["_hash"]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    assert carried.read_carried(path)[0] == {}, "a registry that does not state its hash is not one the gateway published"


def test_the_providers_page_says_the_registry_is_not_carried(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    providers = sys.modules["rigcore.panel.providers"]
    if not os.path.abspath(providers.__file__).startswith(os.path.join(conftest.REPO_ROOT, "devtools-stacks")):
        pytest.skip("rigcore.panel.providers is the HOST's installed copy in this worker (an earlier test put it first on sys.path): this checkout's page is not what is run")
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    rs.MIRROR = str(mirror)
    rs.REGISTRY_FILE = carried.carried_path(str(mirror))
    rs.REQUEST_DIR = str(tmp_path / "requests")
    rs.rig_api = lambda *args, **kwargs: (0, {}, "stubbed")
    answer = rs.dash_providers()
    assert answer["rows"] == [] and carried.NOT_CARRIED in answer["error"]


def test_the_stamp_of_when_is_no_part_of_the_hash_and_a_day_old_copy_is_warned_about(tmp_path):
    with open(fixture.SHIPPED, encoding="utf-8") as handle:
        data = json.load(handle)
    now = 1.8e9
    assert carried.registry_digest(dict(data, _written=123)) == carried.registry_digest(data) == _identity().registry_hash(dict(data, _written=456))
    registry, why = carried.read_carried(fixture.write(tmp_path / carried.NAME, dict(data, _written=now - 3 * 86400)))
    assert why == "" and registry["_written"] == now - 3 * 86400, "a stamped copy still passes its hash"
    assert "3 days old" in carried.registry_warning(registry, now) and "publisher" in carried.registry_warning(registry, now)
    assert carried.registry_warning(dict(registry, _written=now - 3600), now) == "", "an hour old is fresh"
    assert carried.registry_warning(data, now) == "" and carried.registry_warning({}, now) == "", "a copy with no stamp is not called old"


def test_the_words_that_name_no_provider_are_the_cores_generic_words():
    """The panel's generic prefix words (`generic_words`) are core identity's `Registry.generic` on the shipped registry: no `openai` literal
    in the panel (identity cutover C11)."""
    path = os.path.join(conftest.REPO_ROOT, "core", "litellm", "providers-registry.json")
    with open(path, encoding="utf-8") as fh:
        registry = json.load(fh)
    assert carried.generic_words(registry) == frozenset(_identity().Registry(registry).generic) != frozenset()
    assert carried.generic_words({"providers": [{"id": "a", "prefix": "x/"}, {"id": "b", "route_prefix": "x/"}, {"id": "c", "prefix": "y/"}]}) == {"x"}
