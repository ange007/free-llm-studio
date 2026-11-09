"""allowances() (core/litellm/model-usage-json): the per-model capacity table
(`model_capacity`, the real Gemini 20/day) beats the provider-wide capacity when both apply.

rig-model-2026-09-22: a provider row used to be measured only against the provider-wide `capacity`
(`google: 14400`, Gemma's own ceiling) - three rooms died on a real Google 429 the same night this
read "google 3.7% of 14400" while the flash models actually spent were capped at 20/day each. The fix:
a provider's own `day_capacity`/`percent` is the *worst* of its own models' figures against
`model_capacity` (substring match, first match in the file's own order wins), not calls-over-blended-
provider-capacity.

`model-usage-json` cannot be imported whole - it dials Postgres and reads `/etc/litellm/*` at module
scope, with no `if __name__` guard at all. `conftest.load_symbols_from_script` slices the real
`allowances()` (and what it calls: `PROVIDER_SQL`, `provider_map`, `identity`) out of the actual file with
`ast` instead, so this test still breaks the moment that function's real behaviour changes.
"""
import os
import time

import conftest


def _load_day_window():
    """The real `day_window` (the day a provider counts its allowance in): `allowances()` and `day_fields()` read it."""
    return conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "core", "litellm", "day_window.py"), "day_window", {})


def _load_allowances():
    provider_map = conftest.load_provider_map()
    ns = conftest.load_symbols_from_script(
        conftest.MODEL_USAGE_JSON_PATH,
        names=["allowances", "day_fields", "PROVIDER_SQL", "PROVIDER_COLUMNS"],
        extra_globals={"provider_map": provider_map, "identity": provider_map.identity, "day_window": _load_day_window(), "time": time})
    return ns["allowances"]


def _rows_of_stub(rows):
    def rows_of(sql, columns):
        return rows
    return rows_of


def test_model_capacity_beats_the_blended_provider_capacity(monkeypatch):
    allowances = _load_allowances()
    rules = {
        "capacity": {"google": 14400},
        "model_capacity": {"gemini-3.6-flash": 20, "gemini": 14400},
        "free_providers": {"google"},
        "enabled": {"google"},
        "paid": {},
    }
    rows = [
        {"provider": "gemini", "api_base": "https://generativelanguage.googleapis.com/v1",
         "model": "gemini-3.6-flash", "calls": 15, "failed": 3, "tok_in": 1000},
    ]
    # inject the rows_of stub into the same globals the extracted allowances() closure reads from
    allowances.__globals__["rows_of"] = _rows_of_stub(rows)
    out = allowances(rules)
    google = next(row for row in out if row["provider"] == "google")
    assert google["day_capacity"] == 20, "the tight per-model cap must win, not gemini's blended 14400"
    assert google["percent"] == 75.0
    assert "model_capacity: gemini-3.6-flash" in google["capacity_source"]


def test_provider_capacity_used_when_no_model_capacity_entry_matches(monkeypatch):
    allowances = _load_allowances()
    rules = {
        "capacity": {"groq": 1000},
        "model_capacity": {"gemini": 14400},
        "free_providers": {"groq"},
        "enabled": {"groq"},
        "paid": {},
    }
    rows = [{"provider": "groq", "api_base": "https://api.groq.com/openai/v1",
            "model": "llama-3.3-70b", "calls": 50, "failed": 0, "tok_in": 500}]
    allowances.__globals__["rows_of"] = _rows_of_stub(rows)
    out = allowances(rules)
    groq = next(row for row in out if row["provider"] == "groq")
    assert groq["day_capacity"] == 1000
    assert groq["capacity_source"] == "provider capacity"


def test_worst_model_drives_the_providers_own_percent(monkeypatch):
    """Two models under one provider: the tighter one's percentage is the provider's own, not an
    average across both."""
    allowances = _load_allowances()
    rules = {
        "capacity": {"google": 14400},
        "model_capacity": {"gemini-3.6-flash": 20, "gemini-3.6-pro": 1500},
        "free_providers": {"google"},
        "enabled": {"google"},
        "paid": {},
    }
    rows = [
        {"provider": "gemini", "api_base": "https://generativelanguage.googleapis.com/v1",
         "model": "gemini-3.6-flash", "calls": 18, "failed": 0, "tok_in": 10},
        {"provider": "gemini", "api_base": "https://generativelanguage.googleapis.com/v1",
         "model": "gemini-3.6-pro", "calls": 30, "failed": 0, "tok_in": 10},
    ]
    allowances.__globals__["rows_of"] = _rows_of_stub(rows)
    out = allowances(rules)
    google = next(row for row in out if row["provider"] == "google")
    # flash: 18/20=90%, pro: 30/1500=2% - the worse one (flash) must decide the provider's own figure.
    assert google["percent"] == 90.0
    assert google["day_capacity"] == 20
