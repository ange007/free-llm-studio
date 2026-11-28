"""The /api/sync `projects_health` mapping (design 2026-11-27, project base branch and sync health): the OPTIONAL
health data of the panel's sync page - the CONFIGURED base of a project (its pinned branch, read through the
branch policy's own store, `basepinstore`) and the OBSERVED server checkout kept apart, each sync backend of the
project with the state the app host itself reported and when it was observed, and the PC `unknown` until a fresh
client report exists. The page only displays: it edits no base and issues no pause or resume.

What is asserted here (the measured failures this file would have caught):
  * the pin is read through the policy's own store as the page's declared dependency: the panel imports
    `basepinstore` at module level (no import-time masking, no path where the page pretends the policy is absent),
    a clean PINNED read shows the base, an UNPINNED project (no record, or the unpinned tombstone) reads
    `not_configured`, and an UNREADABLE store (a member that is not a dict, a record that is not the store's
    shape, a damaged file) reads `unavailable` - the page fails closed and never guesses a base;
  * a GET adds no call through the door: the page is served from the status it already cached (no per-project
    Git/SSH fanout), and a cold page asks the door once for `status` and then nothing until the TTL is over;
  * the field is optional and compatible: every legacy field of the page is unchanged, the host not answering
    keeps the page ok with every backend `unknown` and no time claimed, and host junk never breaks the page;
  * a backend's observation time is the moment THAT copy of the status was read, bound to the payload by
    `host_status`: a newer entry that lands behind the served copy does not date it;
  * a backend's state is what the host's own row says: a pair the host reports an error on is `failed` - and the
    MEGAcmd spelling of no error, the string `NO`, is never one, a successful row never reads as failed - a
    stopped pair is a stopped pair, not a pause, and a running pair proves no freshness, so both read `unknown`;
    a container unit that cannot isolate the project is `unsupported`; a rclone job the host finished `failed`
    is `failed`, observed at the job's own `finished` (a time the panel cannot place - not finite, beyond the
    clock skew ahead - falls back to the fetch's), and anything else - idle, ok, a dry run - is `unknown`;
  * the guard's state is not inferred: a `pause` token the host names for a unit or a job - allowlisted or not -
    is never relayed and never echoed, until the guard reports it through its own typed verb;
  * a pinned project with no verified checkout in the host's data reads `unavailable`: the observation and its
    time come from the app host's status alone, a verified checkout `match`es or `mismatch`es the pin, an
    observation older than the page's bound reads `stale`, a row the panel cannot place (not a number, not
    finite, more than the clock skew ahead of the panel) is no observation, and every token the page emits is
    one the view's allowlists render;
  * the MONITOR half of the guard (design 2026-11-27, "Pause only the affected project"): every row carries
    `guard`, the pure decision of `rigcore.panel.syncguard` over THIS copy of the status's row and the
    project's exact pin, in `monitor` mode only - a CONFIRMED typed mismatch (fresh, for this project, at the
    pin's own revision) reads `would_pause` on every backend it could pause and proposes nothing, a fresh
    typed reading that is not a mismatch reads `not-mismatch`, and the verdict's freshness is the row's own
    bound, so an old typed mismatch is `stale-observation`, not a pause;
  * a strict mismatch is never fabricated from a legacy branch-only sample: a row the host did not type
    against a pin (no reason of the probe's vocabulary, no project of its own, no policy revision) is the
    verdict's `malformed-observation` and confirms nothing, however different its branch reads;
  * the verdict's rungs each have their own word and none of them below the pin is reachable without it: an
    unpinned pin is `unpinned`, an unreadable store is `unreadable-pin`, an absent row is
    `missing-observation`, a row that names another project is `project-mismatch`, a row at a revision other
    than the pin's is `revision-mismatch`.

Nothing touches a host: the door is a stub or the page's own cached copy of the status. The pin's tests read
through the REAL `basepinstore` (a declared dependency of the page; the sibling workstream's file is verified
beside it in this checkout and lands with that workstream). The guard's tests ask the REAL `syncguard` (the
page's declared dependency) and hold it to the probe's own vocabulary.
"""
import json
import time

import pytest

import conftest
import rigcore.common.basepin as basepin
import rigcore.common.settings as settings
import rigcore.panel.projsync as projsync
import rigcore.panel.syncguard as syncguard
from test_project_sync_v1_2026_10_25 import Door, panel  # noqa

# The view's allowlists (devtools-stacks/review-panel/pages/sync.html, design 2026-11-27): every token the page
# emits must be one the view renders as a label; anything else the view falls back on, and this test keeps the
# two in lockstep.
BH_STATES = {"match", "mismatch", "not_configured", "disabled", "stale", "unavailable"}
PC_STATES = {"unknown", "paused", "running", "offline"}
BACKEND_STATES = {"would_pause", "pause_requested", "paused", "partial", "failed", "unsupported", "unknown"}

UNITS = {
    "app": {"kind": "megacmd", "path": "/Develop/app", "mode": "bisync", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "libs": {"kind": "megacmd", "path": "/Develop/libs", "mode": "bisync", "rig_owned": False, "inherit": True, "ignore_add": [], "ignore_remove": []},
    "data": {"kind": "rclone", "remote": "webdav", "path": "/data", "mode": "bisync", "every": "manual", "rig_owned": False,
             "inherit": True, "ignore_add": [], "ignore_remove": []},
}
PROJECTS = {
    "app": {"unit": "app", "source": {"kind": "git", "url": "https://git.example.lan/app.git"}},
    "libs/pie": {"unit": "", "source": {"kind": "upload", "from": "sftp"}},
    "data": {"unit": "data", "source": {"kind": "rclone", "remote": "webdav", "path": "/data"}},
}


@pytest.fixture(autouse=True)
def _own_store(monkeypatch):
    """This test's registry and pin store: the page reads both through the settings module it holds, so the
    module the page has is the one pointed at the test's own store (a test that reloads rigcore leaves projsync
    with an older module object)."""
    monkeypatch.delenv("RIG_SYNC_DATA", raising=False)
    store = conftest.registry_store()
    monkeypatch.setattr(projsync._settings, "STORE", store)
    monkeypatch.setattr(projsync._settings, "STORE_RO", store + ".ro")
    projsync._settings._CACHE.update(path=None, stamp=None, data={})
    monkeypatch.setattr(settings, "BASE_PINS", "base_pins", raising=False)   # the member the pin's owner reads (design 2026-11-27)
    conftest.pin_setting("sync_units", UNITS)
    conftest.pin_setting("sync_projects", PROJECTS)


def _status(got, why="host", stamp=None):
    """The page's cached copy of the app host's status, read at `stamp` (now, when not named) - everything the
    page may show; returns the stamp it wrote."""
    stamp = time.time() if stamp is None else stamp
    projsync._CACHE["status"] = (stamp, got, why)
    return stamp


def _page(got, **kw):
    _status(got, **kw)
    return projsync.sync_page()


def _write_pins(pins, broken_member=False):
    """The policy's member into this test's store, in the pin's own shape ({project: {branch, revision}})."""
    path = conftest.registry_store()
    with open(path, encoding="utf-8") as fh:
        held = json.load(fh)
    held["base_pins"] = ("oops",) if broken_member else pins
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(held, fh)


def _assert_tokens(health):
    for row in health.values():
        assert set(row) == {"configured_branch", "observed_branch", "branch_state", "observed_at", "pc_state", "backends", "guard"}, row
        assert row["branch_state"] in BH_STATES, row
        assert row["pc_state"] in PC_STATES, row
        for one in row["backends"]:
            assert set(one) == {"kind", "state", "observed_at"}, one
            assert one["state"] in BACKEND_STATES, one
            assert one["observed_at"] is None or (isinstance(one["observed_at"], (int, float)) and not isinstance(one["observed_at"], bool)), one
        guard = row["guard"]
        assert set(guard) == {"why", "confirmed_mismatch", "observation", "backends"}, row
        assert guard["why"] in syncguard.WHYS, row
        assert isinstance(guard["confirmed_mismatch"], bool), row
        obs = guard["observation"]
        assert set(obs) == {"state", "reason", "branch", "at", "revision"}, row
        assert obs["state"] in syncguard.OBSERVATION_STATES, row
        assert obs["reason"] is None or isinstance(obs["reason"], str), row
        assert obs["branch"] is None or isinstance(obs["branch"], str), row
        assert obs["at"] is None or (isinstance(obs["at"], (int, float)) and not isinstance(obs["at"], bool)), row
        assert obs["revision"] is None or (isinstance(obs["revision"], int) and not isinstance(obs["revision"], bool)), row
        for one in guard["backends"]:
            assert set(one) == {"unit", "kind", "state", "reason"}, one
            assert one["state"] in syncguard.BACKEND_STATES, one
            assert one["reason"] is None or one["reason"] in syncguard.BACKEND_REASONS, one


# ------------------------------------------------------------------------------------------------ the page stays the page

def test_the_page_keeps_its_legacy_fields_and_the_health_is_their_own(panel):
    page = _page(None)                                  # the host did not answer: the page still draws
    for key in ("ok", "units", "projects", "listed", "ignore", "host", "host_error", "app_host", "rollout", "secure",
                "storages", "secret_shapes", "modes", "kit", "bisync_canary"):
        assert key in page, key
    assert page["ok"] is True and page["host"] is None and page["host_error"]
    health = page["projects_health"]
    assert set(health) == {"app", "data", "libs/pie"}
    _assert_tokens(health)
    for row in health.values():
        assert row["configured_branch"] is None and row["observed_branch"] is None and row["observed_at"] is None
        assert row["pc_state"] == "unknown"
        assert row["branch_state"] == "not_configured"  # the store reads clean and holds no pin: nothing is configured, nothing claimed
    # no copy of the status: nothing was observed, so no backend claims a time either
    assert health["app"]["backends"] == [{"kind": "megacmd", "state": "unknown", "observed_at": None}]
    assert health["data"]["backends"] == [{"kind": "rclone", "state": "unknown", "observed_at": None}]
    assert health["libs/pie"]["backends"] == [{"kind": "megacmd", "state": "unsupported", "observed_at": None}]


def test_the_page_never_fans_out_per_project_on_a_get(panel, monkeypatch):
    got = {"units": {"app": {"pair": {"id": "1", "local": "/x/app", "remote": "/app", "run_state": "Running", "status": "Synced", "error": ""}}}}
    _status(got)
    door = Door({"status": (None, "host")})             # a door that would fail loudly on any call
    monkeypatch.setattr(projsync, "host_call", door)
    page = projsync.sync_page()
    assert door.calls == [], "a GET must be served from the cached status: no call through the door"
    assert page["projects_health"]["app"]["backends"][0]["state"] == "unknown"


def test_a_cold_page_asks_the_door_once_for_status_and_then_nothing(panel, monkeypatch):
    got = {"units": {"app": {"pair": {"id": "1", "local": "/x/app", "remote": "/app", "run_state": "Stopped", "status": "", "error": ""}}}}
    door = Door({"status": (got, "")})
    monkeypatch.setattr(projsync, "host_call", door)
    projsync.sync_page()
    assert [words for words, _ in door.calls] == [["status"]]
    projsync.sync_page()                                # the second GET within the TTL adds nothing
    assert [words for words, _ in door.calls] == [["status"]]


def test_host_junk_never_breaks_the_page(panel):
    got = {"units": {"app": {"pair": "garbage", "megaignore": "unknown"}}, "jobs": {"data": "garbage"}, "branch": "garbage"}
    page = _page(got)
    health = page["projects_health"]
    _assert_tokens(health)
    assert health["app"]["backends"][0]["state"] == "unknown"      # a pair that is not a row is no observation
    assert health["data"]["backends"][0]["state"] == "unknown"     # a job that is not a record is no observation
    assert health["app"]["observed_branch"] is None                # a junk observation is no observation


# ------------------------------------------------------------------------------------------------ the backends show what the host observed

def test_a_backends_state_is_what_the_hosts_own_row_says(panel):
    got = {"units": {
        "app": {"pair": {"id": "1", "local": "/x/app", "remote": "/app", "run_state": "Stopped", "status": "", "error": ""}},
        "libs": {"pair": {"id": "2", "local": "/x/libs", "remote": "/libs", "run_state": "Running", "status": "Synced", "error": ""}},
    }, "jobs": {"data": {"state": "failed", "op": "run", "finished": 1699999900, "error": "rclone: timeout"}}}
    stamp = _status(got)
    health = projsync.sync_page()["projects_health"]
    _assert_tokens(health)
    assert health["app"]["backends"] == [{"kind": "megacmd", "state": "unknown", "observed_at": stamp}]   # a stopped pair is a stopped pair, not a pause
    assert health["libs/pie"]["backends"] == [{"kind": "megacmd", "state": "unsupported", "observed_at": stamp}]
    # a failed job is observed at the time the host recorded it - the job's own `finished`, not the page's
    assert health["data"]["backends"] == [{"kind": "rclone", "state": "failed", "observed_at": 1699999900.0}]
    assert all(row["pc_state"] == "unknown" for row in health.values())


def test_only_a_real_pair_error_is_failed_and_MEGAs_no_error_spelling_is_not(panel):
    for error in ("", "NO"):                              # the MEGAcmd spelling of no error, normalized or raw: a successful row
        got = {"units": {"app": {"pair": {"id": "1", "local": "/x", "remote": "/y", "run_state": "Stopped", "status": "Synced", "error": error}}}}
        _status(got)
        assert projsync.sync_page()["projects_health"]["app"]["backends"][0]["state"] == "unknown", error
    got = {"units": {"app": {"pair": {"id": "1", "local": "/x", "remote": "/y", "run_state": "Running", "status": "Syncing", "error": "mega: no network"}}}}
    _status(got)
    assert projsync.sync_page()["projects_health"]["app"]["backends"][0]["state"] == "failed"


def test_a_pause_the_host_names_for_a_unit_or_job_is_never_trusted(panel):
    pair = {"id": "1", "local": "/x", "remote": "/y", "run_state": "Stopped", "status": "", "error": ""}
    for pause in ("paused", "pause_requested", "would_pause", "not-a-state"):
        got = {"units": {"app": {"pair": pair, "pause": pause}}, "jobs": {"data": {"state": "ok", "op": "run", "pause": pause}}}
        stamp = _status(got)
        health = projsync.sync_page()["projects_health"]
        assert health["app"]["backends"][0] == {"kind": "megacmd", "state": "unknown", "observed_at": stamp}, pause
        assert health["data"]["backends"][0] == {"kind": "rclone", "state": "unknown", "observed_at": stamp}, pause


def test_a_failed_job_is_observed_at_the_time_the_host_recorded_it(panel):
    _status({"jobs": {"data": {"state": "failed", "op": "run", "finished": 1699999900}}})
    assert projsync.sync_page()["projects_health"]["data"]["backends"][0] == {"kind": "rclone", "state": "failed", "observed_at": 1699999900.0}
    stamp = _status({"jobs": {"data": {"state": "ok", "op": "run", "finished": 1699999900, "last_ok": 1699999900}}})
    assert projsync.sync_page()["projects_health"]["data"]["backends"][0] == {"kind": "rclone", "state": "unknown", "observed_at": stamp}
    # a `finished` the panel cannot place (not finite, or beyond the clock skew ahead of it) falls back to the fetch's stamp
    for finished in (float("inf"), time.time() + 10 * 3600):
        stamp = _status({"jobs": {"data": {"state": "failed", "op": "run", "finished": finished}}})
        assert projsync.sync_page()["projects_health"]["data"]["backends"][0] == {"kind": "rclone", "state": "failed", "observed_at": stamp}, finished


def test_the_page_dates_observations_with_the_stamp_of_the_served_copy(panel, monkeypatch):
    got = {"units": {"app": {"pair": {"id": "1", "local": "/x/app", "remote": "/app", "run_state": "Running", "status": "Synced", "error": ""}}}}
    stamp = _status(got)
    real = projsync.host_status

    def racy():
        payload, why, st = real()                         # the copy the page serves
        with projsync._LOCK:
            projsync._CACHE["status"] = (st + 1000.0, dict(payload), why)   # a newer copy lands behind it
        return payload, why, st

    monkeypatch.setattr(projsync, "host_status", racy)
    health = projsync.sync_page()["projects_health"]
    assert health["app"]["backends"][0]["observed_at"] == stamp     # the served copy's own stamp, never the newer entry's


# ------------------------------------------------------------------------------------------------ the configured base, through the policy's own store

def test_a_pinned_project_shows_its_base_and_no_observation_is_unavailable(panel):
    _write_pins({"app": {"branch": "future", "revision": 1}})
    health = _page({"units": {}})["projects_health"]
    _assert_tokens(health)
    row = health["app"]
    assert row["configured_branch"] == "future" and row["branch_state"] == "unavailable"
    assert row["observed_branch"] is None and row["observed_at"] is None     # a pin is no observation
    assert health["data"]["configured_branch"] is None and health["data"]["branch_state"] == "not_configured"


def test_unpinned_projects_read_not_configured(panel):
    _write_pins({"app": {"branch": "", "revision": 2}})                      # the tombstone: a pin once was, the policy says no base
    health = _page({"units": {}})["projects_health"]
    assert health["app"]["branch_state"] == "not_configured" and health["app"]["configured_branch"] is None
    assert health["data"]["branch_state"] == "not_configured"                # no record at all: the same reading


def test_a_verified_checkout_matches_mismatches_and_goes_stale(panel):
    _write_pins({"app": {"branch": "future", "revision": 1}})
    now = time.time()
    fresh = _page({"units": {}, "branch": {"app": {"branch": "future", "at": now - 60}}})["projects_health"]["app"]
    assert (fresh["configured_branch"], fresh["observed_branch"], fresh["branch_state"], fresh["observed_at"]) == \
        ("future", "future", "match", now - 60)
    # a host clock that runs ahead within the skew still places the observation
    assert _page({"units": {}, "branch": {"app": {"branch": "future", "at": now + 60}}})["projects_health"]["app"]["branch_state"] == "match"
    assert _page({"units": {}, "branch": {"app": {"branch": "main", "at": now - 60}}})["projects_health"]["app"]["branch_state"] == "mismatch"
    stale = _page({"units": {}, "branch": {"app": {"branch": "future", "at": now - 3600}}})["projects_health"]["app"]
    assert stale["branch_state"] == "stale" and stale["observed_branch"] == "future" and stale["observed_at"] == now - 3600
    # a row the panel cannot place is no observation, not an error: not a number, not finite, or beyond the skew
    for junk in ({"branch": 7, "at": now}, {"at": now}, {"branch": "future"}, {"branch": "future", "at": True}, "not-a-row",
                 {"branch": "future", "at": float("inf")}, {"branch": "future", "at": now + 10 * 3600}):
        assert _page({"units": {}, "branch": {"app": junk}})["projects_health"]["app"]["branch_state"] == "unavailable", junk


def test_an_unreadable_policy_store_fails_closed(panel):
    _write_pins(None, broken_member=True)
    health = _page({"units": {}})["projects_health"]
    assert health["app"]["branch_state"] == "unavailable" and health["app"]["configured_branch"] is None
    _write_pins({"app": {"branch": "future", "revision": 0}})                # a record that is not the store's shape
    assert _page({"units": {}})["projects_health"]["app"]["branch_state"] == "unavailable"
    with open(conftest.registry_store(), "w", encoding="utf-8") as fh:        # a damaged store file
        fh.write("not json{")
    page = _page({"units": {}})
    assert page["ok"] is True
    assert all(row["branch_state"] == "unavailable" and row["configured_branch"] is None
               for row in page["projects_health"].values())


# ------------------------------------------------------------------------------------------------ every token the page emits is one the view renders

def test_every_token_the_page_emits_is_one_the_view_allowlists(panel):
    now = time.time()
    got = {"units": {
        "app": {"pair": {"id": "1", "local": "/x", "remote": "/y", "run_state": "Stopped", "status": "", "error": ""}, "pause": "would_pause"},
        "libs": {"pair": None},
    }, "jobs": {"data": {"state": "failed", "finished": now - 900, "pause": "partial"}},
        "branch": {"app": {"branch": "future", "at": now - 3600}}}
    for health in (_page(got)["projects_health"], _page(None)["projects_health"]):
        _assert_tokens(health)
    # the `pause` tokens the host named were not relayed: the row alone decided
    health = _page(got)["projects_health"]
    assert health["app"]["backends"][0]["state"] == "unknown"
    assert health["data"]["backends"][0]["state"] == "failed"


# ------------------------------------------------------------------------------------------------ the monitor half of the guard

TIP, HEAD_AT = "b" * 40, "a" * 40                                     # the exact object ids a reading names


def _typed_row(project, branch, now, reason="mismatch", revision=1, head_commit=None, commit=None):
    """The host's TYPED reading of `project`'s checkout - the row `projbranch` keeps when it probes a verified
    checkout against the copy's pin (the legacy {branch, at} plus the probe's word, the project of the reading
    and the policy revision it was taken against)."""
    row = {"branch": branch, "at": now, "project": project, "reason": reason, "head_branch": branch, "revision": revision}
    if head_commit is not None:
        row["head_commit"] = head_commit
    if commit is not None:
        row["commit"] = commit
    return row


def _guard(health, project):
    return health[project]["guard"]


def test_a_confirmed_typed_mismatch_reads_would_pause_on_its_backends_and_proposes_nothing(panel):
    _write_pins({"app": {"branch": "future", "revision": 1}, "data": {"branch": "main", "revision": 2}})
    now = time.time()
    got = {"units": {}, "branch": {
        "app": _typed_row("app", "main", now - 60, revision=1, head_commit=HEAD_AT, commit=TIP),
        "data": _typed_row("data", "dev", now - 60, revision=2, head_commit=HEAD_AT, commit=TIP)}}
    health = _page(got)["projects_health"]
    _assert_tokens(health)
    assert _guard(health, "app") == {
        "why": "confirmed-mismatch", "confirmed_mismatch": True,
        "observation": {"state": "ok", "reason": "mismatch", "branch": "main", "at": now - 60, "revision": 1},
        "backends": [{"unit": "app", "kind": "megacmd", "state": "would_pause", "reason": None}]}
    assert _guard(health, "data") == {
        "why": "confirmed-mismatch", "confirmed_mismatch": True,
        "observation": {"state": "ok", "reason": "mismatch", "branch": "dev", "at": now - 60, "revision": 2},
        "backends": [{"unit": "data", "kind": "rclone", "state": "would_pause", "reason": None}]}
    # an unpinned project with no row is the pin's own word, whatever the data says
    assert _guard(health, "libs/pie") == {
        "why": "unpinned", "confirmed_mismatch": False,
        "observation": {"state": "missing", "reason": None, "branch": None, "at": None, "revision": None},
        "backends": []}
    # the display's own legacy reading stands unchanged beside the verdict
    assert health["app"]["branch_state"] == "mismatch" and health["app"]["configured_branch"] == "future"
    assert health["app"]["observed_branch"] == "main"


def test_a_legacy_branch_only_sample_is_never_a_strict_mismatch(panel):
    _write_pins({"app": {"branch": "future", "revision": 1}})
    now = time.time()
    got = {"units": {}, "branch": {"app": {"branch": "main", "at": now - 60}}}   # the legacy shape, however different it reads
    health = _page(got)["projects_health"]
    _assert_tokens(health)
    assert health["app"]["branch_state"] == "mismatch"                            # the display keeps its own reading
    assert _guard(health, "app") == {
        "why": "malformed-observation", "confirmed_mismatch": False,
        "observation": {"state": "malformed", "reason": None, "branch": None, "at": now - 60, "revision": None},
        "backends": []}


def test_a_fresh_typed_reading_that_is_not_a_mismatch_confirms_nothing(panel):
    _write_pins({"app": {"branch": "future", "revision": 1}})
    now = time.time()
    for reason, extra in (("match", {"head_commit": TIP, "commit": TIP}),
                          ("stale", {"head_commit": HEAD_AT, "commit": TIP}),
                          ("missing", {"head_commit": TIP})):
        got = {"units": {}, "branch": {"app": _typed_row("app", "future", now - 60, reason=reason, **extra)}}
        guard = _guard(_page(got)["projects_health"], "app")
        assert guard["why"] == "not-mismatch" and guard["confirmed_mismatch"] is False and guard["backends"] == [], reason
        assert guard["observation"]["state"] == "ok" and guard["observation"]["reason"] == reason, reason


def test_the_verdicts_rungs_each_have_their_own_word_and_none_below_the_pin(panel):
    _write_pins({"app": {"branch": "future", "revision": 2}})
    now = time.time()
    guard = _guard(_page({"units": {}, "branch": {"app": _typed_row("data", "main", now - 60, revision=2)}})["projects_health"], "app")
    assert guard["why"] == "project-mismatch" and guard["confirmed_mismatch"] is False and guard["backends"] == []
    guard = _guard(_page({"units": {}, "branch": {"app": _typed_row("app", "main", now - 60, revision=1)}})["projects_health"], "app")
    assert guard["why"] == "revision-mismatch" and guard["confirmed_mismatch"] is False and guard["backends"] == []
    # a typed mismatch older than the row's own bound: the word is carried and shown, but it cannot act
    guard = _guard(_page({"units": {}, "branch": {"app": _typed_row("app", "main", now - 3600, revision=2)}})["projects_health"], "app")
    assert guard["why"] == "stale-observation" and guard["confirmed_mismatch"] is False and guard["backends"] == []
    assert guard["observation"] == {"state": "stale", "reason": "mismatch", "branch": "main", "at": now - 3600, "revision": 2}
    # no row at all: a missing observation is not a mismatch
    guard = _guard(_page({"units": {}})["projects_health"], "app")
    assert guard["why"] == "missing-observation" and guard["confirmed_mismatch"] is False and guard["backends"] == []


def test_an_unpinned_or_unreadable_pin_never_reaches_the_observation(panel):
    _write_pins({"app": {"branch": "", "revision": 1}})                     # the tombstone: a pin once was, the policy says no base
    now = time.time()
    got = {"units": {}, "branch": {"app": _typed_row("app", "main", now - 60, revision=1)}}
    guard = _guard(_page(got)["projects_health"], "app")
    assert guard["why"] == "unpinned" and guard["confirmed_mismatch"] is False and guard["backends"] == []
    _write_pins(None, broken_member=True)                                  # a pin member the page cannot trust
    guard = _guard(_page(got)["projects_health"], "app")
    assert guard["why"] == "unreadable-pin" and guard["confirmed_mismatch"] is False and guard["backends"] == []


def test_the_page_never_asks_the_guard_in_enforce_mode(panel, monkeypatch):
    """The page asks the guard in `monitor` mode only - the rollout's initial state, and the only state the
    page ever sends: a confirmed mismatch reads `would_pause`, and no token but the exact `enforce` may say
    `pause_requested`, which nothing here ever passes."""
    _write_pins({"app": {"branch": "future", "revision": 1}})
    real = syncguard.decide_sync_pause
    seen = []

    def spy(project, observation, pin, reg, mode="monitor", now=None, fresh_after=600.0, clock_skew=300.0):
        seen.append((mode, fresh_after, clock_skew))
        return real(project, observation, pin, reg, mode=mode, now=now, fresh_after=fresh_after, clock_skew=clock_skew)

    monkeypatch.setattr(projsync._syncguard, "decide_sync_pause", spy)
    now = time.time()
    got = {"units": {}, "branch": {"app": _typed_row("app", "main", now - 60, revision=1)}}
    health = _page(got)["projects_health"]
    assert seen and set(seen) == {("monitor", 600.0, 300.0)}                # the row's own bounds, the page's clock
    assert _guard(health, "app")["why"] == "confirmed-mismatch"
    assert _guard(health, "app")["backends"] == [{"unit": "app", "kind": "megacmd", "state": "would_pause", "reason": None}]
    assert "pause_requested" not in json.dumps(health)


# ------------------------------------------------------------------------------------------------ the pins the door carries to the app host

def test_the_door_carries_the_pinned_records_of_the_registered_projects_only(panel):
    _write_pins({"app": {"branch": "future", "revision": 1}, "data": {"branch": "", "revision": 2},
                "unregistered": {"branch": "future", "revision": 1}})
    assert projsync.host_members()["base_pins"] == {"app": {"branch": "future", "revision": 1}}   # tombstone and unregistered: no record
    _write_pins({"app": {"branch": "future", "revision": 0}})
    assert projsync.host_members()["base_pins"] == {}                # a record that is not the store's shape: no record
    _write_pins(None, broken_member=True)
    assert projsync.host_members()["base_pins"] == {}                # a damaged member sends nothing, and the page stays ok
    with open(conftest.registry_store(), "w", encoding="utf-8") as fh:
        fh.write("not json{")
    assert projsync.host_members()["base_pins"] == {}                # a damaged store sends nothing, and the page stays ok
