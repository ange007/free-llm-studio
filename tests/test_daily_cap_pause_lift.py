"""check_pauses() (core/litellm/model-daily-cap): a `paused:` entry with no `probe` field
must lift on its `retry_after` date, not sit forever.

rig-model-2026-09-27-a-provider-basket-pause-with-no-probe-never-lifts: `provider_budgets()` - the
only writer of a `paused:` entry - has never once written a `probe` field, and its own comment already
says why none is needed ("Nothing is probed until it resets: a spent window is a fact about a
clock"). But `check_pauses()`, until now, required one unconditionally: a due entry naming no `probe`
only printed a note and changed nothing - a silent, permanent no-op for every entry this policy has
ever parked.

Measured live on the gateway 2026-09-27: `openrouter` paused on 2026-09-23 with
`retry_after: 2026-09-25`, still present unchanged two days past its own date, on a 30-minute timer -
roughly 96 passes with no effect. `deny:` entries already self-drop the same way on a day rollover
(`current_blocks`/`drop_block`); `paused:` entries had no equivalent path once a `probe` was absent.
"""
import datetime
import os

import conftest

DAILY_CAP_PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-daily-cap")
NAMES = ["check_pauses", "drop_pause", "probe_route", "next_month_first"]


def _at(day):
    """An instant in the middle of the UTC date `day`. `check_pauses` reads a `retry_after` date in the provider's own calendar
    (`day_window.arrived`, the core's one owner of a provider's day), so it is given the instant, not only the date."""
    return datetime.datetime(day.year, day.month, day.day, 12, tzinfo=datetime.timezone.utc).timestamp()


def _load_day_window():
    return conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "core", "litellm", "day_window.py"), "day_window", {})


def _load_check_pauses(probe_route=None):
    """The real `check_pauses`, sliced out with its dependencies. `probe_route` may be swapped for a
    stub - the file this is sliced from dials a real provider from it."""
    ns = conftest.load_symbols_from_script(DAILY_CAP_PATH, names=NAMES,
                                           extra_globals={"datetime": datetime, "day_window": _load_day_window()})
    if probe_route is not None:
        ns["probe_route"] = probe_route
    return ns["check_pauses"]


POLICY_TEXT = (
    "enabled: {}\n"
    "tiers: {}\n"
    "deny:\n"
    "paused:\n"
    "  openrouter:\n"
    "    # auto: the shared daily allowance of this provider is spent (1043 attempts, 858\n"
    "    # answered, documented 1000 a day). Nothing is probed until it resets: a spent window\n"
    "    # is a fact about a clock.\n"
    "    retry_after: 2026-09-25\n"
    "    reason: the day's allowance is spent (1043 attempts, 858 answered)\n"
)


def test_a_due_pause_with_no_probe_lifts_on_the_date():
    """The exact live shape: two days past `retry_after`, no `probe` in the entry."""
    check_pauses = _load_check_pauses()
    today = datetime.date(2026, 9, 27)          # two days past the entry's own retry_after

    text, notes = check_pauses(POLICY_TEXT, today, dry_run=False, now=_at(today))

    assert any("PAUSE LIFTED" in note and "openrouter" in note for note in notes), notes
    assert "openrouter" not in text.split("paused:", 1)[1].split("deny:")[0]


def test_a_not_yet_due_pause_with_no_probe_is_left_alone():
    """A pause whose date has not arrived yet must not be touched at all."""
    check_pauses = _load_check_pauses()
    today = datetime.date(2026, 9, 24)          # one day before the entry's own retry_after

    text, notes = check_pauses(POLICY_TEXT, today, dry_run=False, now=_at(today))

    assert notes == []
    assert text == POLICY_TEXT


def test_dry_run_reports_the_lift_but_changes_nothing():
    """`--dry-run` must describe the lift without writing the policy."""
    check_pauses = _load_check_pauses()
    today = datetime.date(2026, 9, 27)

    text, notes = check_pauses(POLICY_TEXT, today, dry_run=True, now=_at(today))

    assert any("would lift" in note and "openrouter" in note for note in notes), notes
    assert text == POLICY_TEXT, "a dry run must never write the policy"


def test_a_probe_entry_is_still_probed_not_lifted_on_the_date_alone():
    """The fix only widens the no-probe case. An entry that does carry a `probe` must still go
    through `probe_route()` exactly as before - the date alone is never enough for that shape."""
    calls = []

    def fake_probe_route(route):
        calls.append(route)
        return False, "429 - the limit is still in force"

    check_pauses = _load_check_pauses(probe_route=fake_probe_route)
    text = (
        "enabled: {}\ntiers: {}\ndeny:\n"
        "paused:\n"
        "  cline_pass:\n"
        "    retry_after: 2026-09-25\n"
        "    probe: openai:gpt-nonexistent\n"
        "    reason: spent\n"
    )
    today = datetime.date(2026, 9, 27)

    _, notes = check_pauses(text, today, dry_run=False, now=_at(today))

    assert calls == ["openai:gpt-nonexistent"], "a `probe` entry must still be probed, not lifted blind"
    assert any("stays paused" in note for note in notes), notes


def test_a_pause_on_a_zoned_provider_lifts_at_its_own_midnight_not_at_00_utc():
    """Core rule 11 (`day_window`, 2026-10-23): a `retry_after` date is the provider's own date. For a Pacific-day provider (PDT, UTC-7)
    2026-09-25 begins at 07:00 UTC: at 03:00 UTC that day the pause stays, at 08:00 UTC it lifts."""
    day_window = _load_day_window()
    day_window.zone_of = lambda provider: "America/Los_Angeles" if provider == "openrouter" else None
    ns = conftest.load_symbols_from_script(DAILY_CAP_PATH, names=NAMES, extra_globals={"datetime": datetime, "day_window": day_window})
    utc = datetime.timezone.utc
    early = datetime.datetime(2026, 9, 25, 3, tzinfo=utc)
    late = datetime.datetime(2026, 9, 25, 8, tzinfo=utc)

    text, notes = ns["check_pauses"](POLICY_TEXT, early.date(), dry_run=False, now=early.timestamp())
    assert notes == [] and text == POLICY_TEXT

    _, notes = ns["check_pauses"](POLICY_TEXT, late.date(), dry_run=False, now=late.timestamp())
    assert any("PAUSE LIFTED" in note and "openrouter" in note for note in notes), notes
