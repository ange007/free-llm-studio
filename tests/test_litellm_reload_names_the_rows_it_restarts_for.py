"""The journal line of a restart names the rows it is for; every start is counted per day.

A cap on such restarts was tried (13 Oct) and reversed: `publish` copies all or nothing, so it held 93% of member
removals for a median of 134 min, its 4 h timer caught other restarts, and `reload_pending()` stayed true for hours.
What is kept is the line and the per-day count; removals now go live without waiting (see the running-proxy test).
"""
import json
import time

import yaml


def _row(name, model, **params):
    return {"model_name": name, "litellm_params": dict({"model": model}, **params)}


def test_the_rows_a_restart_is_for_are_named_by_kind_even_in_a_group_of_several(litellm_reload, tmp_path):
    import gateway_store
    held = [_row("code", "p/one"), _row("code", "p/two"), _row("plan", "p/x")]
    wanted = [_row("code", "p/one"), _row("code", "p/two", api_base="b"), _row("code", "p/three"), _row("plan", "p/y"),
              _row("new-lane", "p/z")]
    (tmp_path / "config.yaml").write_text(yaml.safe_dump({"model_list": wanted}, sort_keys=False), encoding="utf-8")
    (tmp_path / "config.running.yaml").write_text(yaml.safe_dump({"model_list": held}, sort_keys=False), encoding="utf-8")
    rows = {gateway_store._row_digest(r) for r in wanted} - {gateway_store._row_digest(r) for r in held}
    line = litellm_reload.describe_rows(rows)
    assert line == "code params changed, code model changed, plan model changed, new-lane new", line


def test_every_start_is_counted_for_its_day(tmp_path, monkeypatch):
    import conftest
    monkeypatch.setenv("GATEWAY_RESTARTS_FILE", str(tmp_path / "restarts.json"))
    store = conftest._load_module_from_path(conftest.REPO_ROOT + "/core/litellm/gateway_store.py",
                                            "gateway_store_for_count", {})
    for _ in range(3):
        store.note_restart()
    record = json.loads((tmp_path / "restarts.json").read_text())
    assert record["per_day"] == {time.strftime("%Y-%m-%d"): 3} and len(record["at"]) == 3
