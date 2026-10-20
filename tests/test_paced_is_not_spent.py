"""A provider held only by today's share of a longer window is PACED, not spent (owner, 2026-10-18: "the panel shows the subscription as
exhausted, but OpenCode says we used only 27% of the monthly limit").

The watcher marks the hold where it decides it (`hold_kind` "pace"); `quota_state.paced` reads that field, `provider-state` carries it as
`quota.spent_kind`, `rigcore.panel.allowance` turns it into the reason `paced` of the Now page's quota block, `provider_state.provider_view`
into the reason `quota_paced` of the /providers card. No text is parsed. Providers in the fixtures are invented.
"""
import calendar
import importlib.machinery
import importlib.util
import os
import re
import sys
import time

import conftest
from test_gateway_review_2026_10_06_pacing import TOMORROW, World, _net, _windows, qs_module, subscription   # noqa: F401
from test_quota_watch import NOW as WATCH_NOW
from rigcore.panel import allowance as al
from rigcore.panel import now as pn
from rigcore.panel import provider_state as ps

NOW = calendar.timegm(time.strptime("2026-10-18 09:45:00", "%Y-%m-%d %H:%M:%S"))
MIDNIGHT = NOW + 14 * 3600 + 15 * 60
RESET = NOW + 24 * 86400
PACE_WHY = "today's pace: 3 of 3 percent used (the rest of the window is spread over 24 more days)"
PAGES = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages")


def _monthly(**over):
    window = {"kind": "monthly", "unit": "percent", "percent": 27.0, "reset": RESET, "day_used": 3.0, "day_budget": 3.0,
              "hold": True, "hold_until": MIDNIGHT, "hold_why": PACE_WHY, "hold_kind": "pace", "stop_percent": 100.0}
    window.update(over)
    return window


# ------------------------------------------------------------------------------------------ the watcher marks the pace hold
def test_the_watcher_marks_a_pace_hold_and_the_row_reads_as_paced(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, [subscription()], env="ALPHA_KEY=k\n")
    world.run(_net(monthly=62))
    assert "hold_kind" not in _windows(world)["monthly"], "no hold, no kind"
    world.run(_net(monthly=67), now=WATCH_NOW + 600)            # five points in ten minutes against a day's 3.8
    monthly = _windows(world)["monthly"]
    qs = qs_module()
    assert monthly["hold_kind"] == "pace" and monthly["hold_until"] == TOMORROW
    assert qs.paced(world.rows()["alpha-plan"], WATCH_NOW + 600) is True
    world.run(_net(monthly=67), now=WATCH_NOW + 86400 + 5)      # the next UTC day: no hold, and the kind goes with it
    assert "hold_kind" not in _windows(world)["monthly"]


def test_a_spent_window_beside_a_pace_hold_makes_the_account_spent_not_paced():
    qs = qs_module()
    pace = _monthly()
    spent = {"kind": "weekly", "unit": "percent", "percent": 100.0, "reset": RESET, "stop_percent": 100.0}
    assert qs.paced({"windows": [pace]}, NOW) is True
    assert qs.paced({"windows": [pace, spent]}, NOW) is False
    assert qs.paced({"windows": [spent]}, NOW) is False
    assert qs.paced({"windows": [dict(spent, hold_until=MIDNIGHT, hold_why="the owner's reserve")]}, NOW) is False, "a hold of another kind"
    assert qs.paced({"windows": [_monthly(hold_until=NOW - 5)]}, NOW) is False, "a pace hold whose time has passed holds nothing"
    assert qs.paced({"windows": [{"kind": "monthly", "unit": "percent", "percent": 27.0, "reset": RESET}]}, NOW) is False


def test_settle_hold_and_a_provider_spent_signal_drop_the_kind_with_the_hold():
    qs = qs_module()
    assert "hold_kind" not in qs.settle_hold({"hold_until": None, "hold_why": "", "hold_kind": "pace"})
    window = {"kind": "monthly", "unit": "requests", "estimated": True, "used": 10, "limit": 20, "reset": RESET, "hold_kind": "pace"}
    assert qs.apply_spent({"windows": [window]}, MIDNIGHT, "HTTP 429, spent", {}, "alpha", NOW)
    assert "hold_kind" not in window and qs.paced({"windows": [window]}, NOW) is False


# ----------------------------------------------------------------------------------------------------- the gateway's card object
def _provider_state_tool():
    path = os.path.join(conftest.REPO_ROOT, "core", "litellm", "provider-state")
    loader = importlib.machinery.SourceFileLoader("t_provider_state_paced", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    tool = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = tool
    spec.loader.exec_module(tool)
    return tool


def test_the_quota_object_says_paced_only_when_nothing_but_the_pace_holds_it():
    tool = _provider_state_tool()
    item = {"id": "acme_x", "allowance": "acme"}
    row = {"acme": {"billing": "flat", "read_at": NOW, "windows": [_monthly()]}}
    got = tool.quota_of(item, row, NOW, {})
    assert got["spent"] is True and got["spent_kind"] == "paced" and got["windows"][0]["hold_kind"] == "pace"
    assert got["windows"][0]["day_used"] == 3.0 and got["windows"][0]["day_budget"] == 3.0
    name = tool.quota_gate._name("acme")
    same = {name: (MIDNIGHT, PACE_WHY + " (acme)", False)}
    assert tool.quota_of(item, row, NOW, same)["spent_kind"] == "paced", "the gate says what the state says"
    other = {name: (NOW + 99 * 3600, "HTTP 402, an allowance spent (x)", False)}
    assert tool.quota_of(item, row, NOW, other)["spent_kind"] is None, "a 402 beside the pace: spent"
    spent = {"acme": {"billing": "flat", "read_at": NOW, "windows": [{"kind": "monthly", "unit": "percent", "percent": 100.0,
                                                                      "status": "rate-limited", "reset": RESET}]}}
    assert tool.quota_of(item, spent, NOW, {})["spent_kind"] is None
    assert tool.quota_of(item, {"acme": {"billing": "flat", "windows": [_monthly(hold_until=None, hold_kind=None)]}}, NOW, {})["spent"] is False


# ------------------------------------------------------------------------------------------------------------- the Now page
def _quota_state(window):
    return {"opencode-go": {"windows": [window]}}


def _state(spent_kind="paced"):
    return {"opencode": {"basket": "opencode-go", "quota": {"spent": True, "spent_until": MIDNIGHT, "spent_why": PACE_WHY + " (opencode-go)",
                                                            "spent_kind": spent_kind}}}


def _blocks(window, state):
    rows = pn.quotas({"quota": {"baskets": _quota_state(window)}}, NOW)
    return al.blocks(rows, state, {}, {}, NOW, None)


def test_a_paced_account_is_reason_paced_with_the_days_figures_on_the_window_and_nothing_dimmed():
    entry = _blocks(_monthly(), _state())[0]
    assert entry["spent"]["paced"] is True and entry["spent"]["until"] == MIDNIGHT and entry["reason"] == "paced"
    window = entry["windows"][0]
    assert (window["day_used"], window["day_budget"], window["paced"], window["unit"]) == (3.0, 3.0, True, "%")
    assert window["used"] == 27.0 and window["reset"] == RESET and window["binding"] is True and not window.get("dim")


def test_an_account_with_a_spent_window_is_not_paced_whatever_its_day_figures_say():
    spent = _monthly(percent=100.0, hold_until=None, hold_kind=None, hold_why="", status="rate-limited", hold=None)
    state = {"opencode": {"basket": "opencode-go", "quota": {"spent": True, "spent_until": RESET, "spent_why": "monthly: the provider says rate-limited"}}}
    entry = _blocks(spent, state)[0]
    assert entry["reason"] in ("window", "other") and "paced" not in entry["spent"], "a spent share window keeps its old words"
    assert not entry["windows"][0].get("paced")


def test_the_day_figures_are_shown_on_a_window_that_is_not_paced_too():
    window = _monthly(day_used=1.0, hold_until=None, hold_kind=None, hold_why="", hold=None)
    entry = _blocks(window, {"opencode": {"basket": "opencode-go", "quota": {"spent": False}}})[0]
    assert entry["spent"] is None and entry["reason"] is None
    row = entry["windows"][0]
    assert (row["day_used"], row["day_budget"]) == (1.0, 3.0) and not row.get("paced")


def test_a_window_with_no_budget_carries_no_day_figures():
    rows = pn.quotas({"quota": {"baskets": _quota_state({"kind": "day", "unit": "requests", "left": 5.0, "limit": 10.0, "reset": MIDNIGHT})}}, NOW)
    assert "day_budget" not in rows[0] and "paced" not in rows[0]


def test_reading_marks_paced_only_from_the_quota_not_from_a_hold_or_a_waiting_row():
    quota = {"spent": True, "spent_until": MIDNIGHT, "spent_why": PACE_WHY, "spent_kind": "paced"}
    assert al.reading(quota, now=NOW)["spent"] == {"until": MIDNIGHT, "why": PACE_WHY, "paced": True}
    assert "paced" not in al.reading(dict(quota, spent_kind=None), now=NOW)["spent"]
    held = {"spent": {"until": MIDNIGHT, "why": "x"}, "models": {}}
    assert "paced" not in al.reading(None, held, now=NOW)["spent"]


# --------------------------------------------------------------------------------------------------------- the /providers card
def _card(**over):
    quota = {"billing": "flat", "spent": True, "spent_until": MIDNIGHT, "spent_why": PACE_WHY, "spent_kind": "paced",
             "windows": [{"kind": "monthly", "unit": "percent", "percent": 27.0, "left": None, "limit": None, "reset": RESET, "status": "ok",
                          "day_used": 3.0, "day_budget": 3.0, "hold_kind": "pace"}]}
    row = {"state": "working", "seen": True, "key_present": True, "in_catalogue": 9, "enabled": True, "calls": 5, "failed": 0, "quota": quota}
    row.update(over)
    return ps.provider_view(row, None, NOW)


def test_the_card_says_quota_paced_with_the_figures_never_quota_spent():
    got = _card()
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("waiting", "quota_paced", False)
    vars_ = got["reason"]["vars"]
    assert (vars_["day_used"], vars_["day_budget"], vars_["unit"], vars_["window"], vars_["used"], vars_["limit"], vars_["reset"]) == (
        3.0, 3.0, "%", "monthly", 27.0, 100, RESET)
    assert vars_["time"] == "00:00 UTC" and "kind" not in vars_, "`kind` would pick another sentence on the page"
    assert [l for l in got["quota_lines"] if l["type"] == "spent"] == [{"type": "spent", "until": MIDNIGHT, "why": PACE_WHY, "paced": True}]
    line = next(l for l in got["quota_lines"] if l["type"] == "window")
    assert (line["day_used"], line["day_budget"]) == (3.0, 3.0)


def test_the_card_still_says_quota_spent_for_a_spent_allowance():
    got = _card(quota={"billing": "flat", "spent": True, "spent_until": RESET, "spent_why": "monthly: the provider says rate-limited", "windows": []})
    assert got["reason"]["code"] == "quota_spent"


def test_a_plan_exclusion_by_the_quota_reads_paced_while_only_the_pace_holds():
    plan = {"lanes": {}, "why_none": {"code": "quota_spent", "vars": {"until": MIDNIGHT, "why": PACE_WHY}}}
    assert _card(plan=plan, plan_written=NOW - 60)["excluded"] == {"code": "quota_paced", "vars": {"until": MIDNIGHT}}
    spent = dict(plan=plan, plan_written=NOW - 60, quota={"spent": True, "spent_until": RESET, "spent_why": "x", "windows": []})
    assert _card(**spent)["excluded"]["code"] == "quota_spent"


# ------------------------------------------------------------------------------------------------------------------ the pages
def _page(name):
    with open(os.path.join(PAGES, name), encoding="utf-8") as handle:
        return handle.read()


def test_both_pages_word_the_pause_in_both_languages_and_never_as_spent():
    now = _page("now.html")
    for key in ("o_paced", "o_pacedMonth", "o_pacedPause", "o_today"):
        assert now.count(key + ":") == 2, "%s is worded in both languages" % key
    assert "денна частка використана: {u} з {m} — пауза до {at} UTC" in now and "скидання через" in now
    assert 'e.reason === "paced"' in now and "pacedText" in now
    providers = _page("providers.html")
    for key in ("qPaced", "qToday", "why_quota_paced", "why_quota_paced_bare", "why_quota_paced_month", "ex_quota_paced"):
        assert providers.count(key + ":") == 2, "%s is worded in both languages" % key
    assert "денна частка використана: {u} з {m} — пауза до {time}" in providers
    for text, keys in ((now, ("o_paced", "o_pacedMonth", "o_pacedPause")), (providers, ("qPaced", "why_quota_paced", "why_quota_paced_bare", "ex_quota_paced"))):
        for key in keys:
            found = re.findall(r"\b" + key + r': "([^"]*)"', text)
            assert len(found) == 2, key
            for words in map(str.lower, found):
                assert "вичерпан" not in words and "spent" not in words and "exhaust" not in words, (key, words)
    assert 'q.type === "spent"' in providers and 'q.paced ? "qPaced" : "qSpent"' in providers
