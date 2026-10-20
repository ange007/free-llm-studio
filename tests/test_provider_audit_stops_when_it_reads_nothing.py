"""rig-model-2026-10-12-provider-audit-reads-a-name-model-plan-no-longer-has.

`provider-audit` compared the key variable of the registry with the one the planner reads. The planner now reads the same
registry (`provider_map.env_of`), so the comparison could not fire and is gone. What stays: a registry it cannot read, or one
with no providers, stops the audit with one line and a non-zero exit, because an empty answer reads as "nothing wrong".
"""
import json
import os

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR


def _audit(monkeypatch, registry):
    monkeypatch.setenv("PROVIDER_REGISTRY", str(registry))
    return conftest._load_module_from_path(os.path.join(LITELLM, "provider-audit"), "provider_audit", {})


def test_no_comparison_with_the_planner_is_left():
    source = open(os.path.join(LITELLM, "provider-audit"), encoding="utf-8").read()
    assert "planner_keys" not in source and "the planner reads" not in source


@pytest.mark.parametrize("content", [None, "not json", json.dumps({"providers": []})])
def test_a_registry_that_cannot_be_read_or_is_empty_stops_the_audit_with_one_line(monkeypatch, tmp_path, content):
    registry = tmp_path / "registry.json"
    if content is not None:
        registry.write_text(content, encoding="utf-8")
    audit = _audit(monkeypatch, registry)
    with pytest.raises(SystemExit) as stop:
        audit.main()
    assert str(stop.value).startswith("provider-audit:") and "\n" not in str(stop.value)
