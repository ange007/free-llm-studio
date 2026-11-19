"""F4 live check (docs/plans/PLAN-fl-orchestrate-integration.md, F4 step 1): does the gateway's spend
log carry the room keys' aliases on its rows, and does the alias-filtered read through the narrow route
reproduce the wide read's rows of that alias? The check is `rig/run-budget-check`, run read-only on the
host where the rig-api and the log are. These fixture tests pin what it measures, so the live numbers
are read against a known shape: the room- aliases out of the window's rows, the two reads through the
same route (the wide one, the filtered one), and the verdict - attribution stands when the filtered
read returns only the alias's rows with the same spend as its share of the wide read."""
import importlib.machinery
import importlib.util
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(REPO, "rig", "run-budget-check")

NOW = 1_797_000_000.0

WIDE_ROWS = [
    (1.50, "room-abc12345-T1"),
    (0.25, "room-abc12345-T1"),
    (2.00, "room-def67890-T2"),
    (0.10, "lead"),                      # a non-room key on the same log
    (0.05, None),                        # a row the log did not attribute to a key
    (3.00, "room-abc12345-T1"),
]


def _load():
    loader = importlib.machinery.SourceFileLoader("run_budget_check", PATH)
    spec = importlib.util.spec_from_loader("run_budget_check", loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.argv = ["run-budget-check"]                      # main() parses it; under pytest it carries pytest's flags
    return module


def _answers(rows, filtered_alias=None):
    """A stand-in route: the wide read answers with `rows` (spend, alias pairs); the filtered one with
    the same rows narrowed to its alias - the behaviour the check is measuring."""
    def call(url, token, since, until, key_alias):
        pick = [(s, a) for s, a in rows if key_alias is None or a == key_alias]
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[s, a] for s, a in pick]}
    return call


def test_room_aliases_and_spend_come_out_of_the_window(tmp_path, capsys):
    module = _load()
    capsys.readouterr()
    code = module.main(call=_answers(WIDE_ROWS), now=NOW)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rows_total"] == 6
    assert out["spend_total"] == 6.90
    # the rows the ledger attributes on: the set aliases
    assert out["rows_with_alias"] == 5
    assert out["spend_with_alias"] == 6.85
    # the rooms' own keys
    assert out["room_rows"] == 4
    assert out["room_spend"] == 6.75
    assert out["room_aliases"] == 2
    top = {t["alias"]: t for t in out["top"]}
    assert top["room-abc12345-T1"]["spend"] == 4.75
    assert top["room-abc12345-T1"]["rows"] == 3
    assert top["room-def67890-T2"]["spend"] == 2.00
    assert top["lead"]["spend"] == 0.10
    # the top room alias was the one read filtered
    assert out["filter"]["alias"] == "room-abc12345-T1"
    assert out["filter"]["rows_returned"] == 3
    assert out["filter"]["spend_returned"] == 4.75
    assert out["filter"]["spend_in_wide"] == 4.75
    assert out["filter"]["matches"] is True
    assert "reproduces them" in out["verdict"]
    # the window: settled in the past, clamped to the log's keep
    assert out["until"] == NOW - module.SETTLE_S
    assert out["since"] == out["until"] - 30 * 86400


def test_filter_mismatch_fails_the_check(tmp_path, capsys):
    module = _load()

    def call(url, token, since, until, key_alias):
        if key_alias is None:
            rows = WIDE_ROWS
        else:
            rows = WIDE_ROWS + [(9.00, key_alias)]        # the filtered read saw MORE than its share
        return {"ok": True, "columns": ["spend", "key_alias"], "rows": [[s, a] for s, a in rows]}
    capsys.readouterr()
    code = module.main(call=call, now=NOW)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["filter"]["matches"] is False
    assert "not trustworthy" in out["verdict"]


def test_no_alias_in_the_window_is_said_not_failing(tmp_path, capsys):
    module = _load()
    capsys.readouterr()
    code = module.main(call=_answers([(1.00, None), (0.50, None)]), now=NOW)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["room_aliases"] == 0
    assert out["filter"]["alias"] is None
    assert "no key alias" in out["verdict"]


def test_a_non_room_alias_is_read_when_no_room_key_was_seen(tmp_path, capsys):
    module = _load()
    capsys.readouterr()
    code = module.main(call=_answers([(0.10, "lead"), (2.00, "lead")]), now=NOW)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["room_rows"] == 0
    assert out["filter"]["alias"] == "lead"
    assert out["filter"]["matches"] is True


def test_no_route_is_an_error(tmp_path, monkeypatch, capsys):
    module = _load()
    monkeypatch.setenv("AUTODISPATCH_SPEND_URL", "")
    monkeypatch.delenv("SPEND_WINDOW_URL", raising=False)
    monkeypatch.setattr(module, "SPEND_URL_FILE", str(tmp_path / "spend-window.url"))        # hermetic: never the host's own /etc/free-llm files
    monkeypatch.setattr(module, "SPEND_TOKEN_FILE", str(tmp_path / "spend-window.token"))
    capsys.readouterr()
    code = module.main(now=NOW)
    assert code == 1
    out = json.loads(capsys.readouterr().out)
    assert "no route" in out["error"]


def test_a_route_error_is_said(tmp_path, capsys):
    module = _load()

    def call(url, token, since, until, key_alias):
        raise RuntimeError("the spend route answered 503")
    capsys.readouterr()
    code = module.main(call=call, now=NOW)
    assert code == 1
    out = json.loads(capsys.readouterr().out)
    assert "the wide read did not stand" in out["error"]


def test_the_days_bound_is_clamped_to_the_log_keep(tmp_path, monkeypatch, capsys):
    module = _load()
    monkeypatch.setattr(sys, "argv", ["run-budget-check", "--days", "900"])
    capsys.readouterr()
    code = module.main(call=_answers(WIDE_ROWS), now=NOW)
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["days"] == module.LOG_KEEP_DAYS
