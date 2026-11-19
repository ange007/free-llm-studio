"""docs/design/2026-10-26-third-party-updates-litellm-openhands.md, step t0, in rig-update status: the settle filter, the
newest patch of the newest settled minor line, the canvas tag/digest/revision triple, PyPI advisories, the corrected finding and
the `third_party` block. Every upstream answer is a fixture; nothing touches the network."""
import datetime
import json

import pytest

import conftest

RIG_UPDATE = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-update"
NOW = datetime.datetime(2026, 10, 26, 12, 0, tzinfo=datetime.timezone.utc)


@pytest.fixture(scope="module")
def ru():
    return conftest._load_module_from_path(RIG_UPDATE, "rig_update_status_t0", {})


def ago(days):
    return (NOW - datetime.timedelta(days=days, hours=1)).isoformat()


def feed(**ages):
    """{version: upload_time} from `v1_106_4=2` style keywords (days ago)."""
    return {k[1:].replace("_", "."): ago(v) for k, v in ages.items()}


def test_four_parallel_minor_lines_pick_the_newest_patch_of_the_newest_settled_line(ru):
    releases = feed(v1_99_0=60, v1_104_7=20, v1_105_3=9, v1_105_4=8, v1_105_5=3,
                    v1_106_0=8, v1_106_1=6, v1_106_2=1, v1_107_0=2, v1_103_9=40)
    pick = ru.pick_litellm(releases, 7, NOW)
    assert pick["version"] == "1.106.0" and not pick["security"]            # 1.107 and 1.106.1+ are younger than 7 days
    pick = ru.pick_litellm(dict(releases, **{"1.106.1": ago(7)}), 7, NOW)
    assert pick["version"] == "1.106.1"
    # an older line's later patch never beats the newest settled line
    late = dict(releases, **{"1.105.9": ago(8)})
    assert ru.pick_litellm(late, 7, NOW)["version"] == "1.106.0"
    assert ru.pick_litellm({"1.1.0": ago(1)}, 7, NOW)["version"] == ""


def test_a_daily_release_feed_still_names_a_settled_release_and_behind_is_a_finding(ru):
    releases = {"1.%d.%d" % (99 + i // 3, i % 3): ago(30 - i) for i in range(30)}
    releases["1.99.0"] = ago(90)
    pick = ru.pick_litellm(releases, 7, NOW)
    assert ru.days_since(pick["date"], NOW) >= 7 and pick["version"] != max(releases, key=ru.vkey)
    assert ru.behind_by_age("1.99.0", releases["1.99.0"], pick["version"], pick["date"], 14)
    assert not ru.behind_by_age(pick["version"], pick["date"], pick["version"], pick["date"], 14)
    assert not ru.behind_by_age("1.106.4", ago(1), "1.106.2", ago(3), 14)       # never behind a lower version
    assert not ru.behind_by_age("1.106.1", ago(20), "1.106.2", ago(15), 14)     # a 5 day gap is not stale
    assert ru.behind_by_age("1.99.0", "", "1.106.2", ago(9), 14)                # an unknown date counts as old


def test_an_advisory_against_the_installed_version_skips_the_settle_rule(ru):
    releases = feed(v1_99_0=90, v1_105_9=30, v1_106_3=6, v1_106_4=1)
    adv = [{"id": "PYSEC-1", "fixed_in": ["1.106.3"]}]
    pick = ru.pick_litellm(releases, 7, NOW, adv, "1.99.0")
    assert pick == {"version": "1.106.3", "date": releases["1.106.3"], "security": True, "skipped_settle": True,    # the smallest fix
                    "settled": "1.105.9"}
    ok = ru.pick_litellm(feed(v1_99_0=90, v1_106_3=9), 7, NOW, adv, "1.99.0")
    assert ok["version"] == "1.106.3" and ok["security"] and not ok["skipped_settle"]


def test_advisories_are_read_from_the_installed_versions_pypi_page_and_withdrawn_ones_dropped(ru, monkeypatch):
    seen = []
    body = {"vulnerabilities": [{"id": "GHSA-1", "aliases": ["CVE-1"], "fixed_in": ["1.100.0"], "summary": "bad"},
                                {"id": "GHSA-2", "fixed_in": ["1.101.0"], "withdrawn": "2026-01-01"}]}
    monkeypatch.setattr(ru, "fetch", lambda url, **kw: seen.append(url) or (200, {}, json.dumps(body).encode()))
    got = ru.pypi_advisories("litellm", "1.99.0")
    assert seen == ["https://pypi.org/pypi/litellm/1.99.0/json"]
    assert [a["id"] for a in got] == ["GHSA-1"] and got[0]["fixed_in"] == ["1.100.0"]


D1, D2 = "sha256:" + "a" * 64, "sha256:" + "b" * 64
C = "c" * 40


def triple(**kw):
    return dict({"commit": C, "sha_digest": D1, "tag_digest": D1, "revision": C}, **kw)


def test_a_disagreeing_canvas_triple_is_refused_and_the_next_agreeing_settled_release_is_used(ru):
    rows = [("v1.33.0", ago(9), "u33"), ("v1.32.0", ago(12), "u32"), ("v1.31.0", ago(20), "u31"), ("v1.34.0", ago(1), "u34"),
            ("1.35.0-rc1", ago(30), "x")]
    answers = {"v1.33.0": triple(sha_digest=D2), "v1.32.0": triple(revision="d" * 40), "v1.31.0": triple()}
    got = ru.pick_canvas(rows, 7, answers.__getitem__, NOW)
    assert got["version"] == "1.31.0" and got["digest"] == D1 and got["revision"] == C
    assert len(got["refused"]) == 2 and "sha-cccccc" in got["refused"][0] and "revision label" in got["refused"][1]
    none = ru.pick_canvas(rows[:2], 7, answers.__getitem__, NOW)
    assert none["version"] == "" and len(none["refused"]) == 2
    boom = ru.pick_canvas(rows[:1], 7, lambda t: 1 / 0, NOW)
    assert boom["version"] == "" and "1.33.0" in boom["refused"][0]


def test_the_triple_is_resolved_from_the_tags_commit_through_annotated_tags_and_never_latest(ru, monkeypatch):
    urls = []

    def fetch(url, headers=None, **kw):
        urls.append(url)
        if url.endswith("/git/ref/tags/v1.33.0"):
            return 200, {}, json.dumps({"object": {"type": "tag", "sha": "t" * 40, "url": "https://api/tagobj"}}).encode()
        if url == "https://api/tagobj":
            return 200, {}, json.dumps({"object": {"type": "commit", "sha": C}}).encode()
        raise AssertionError(url)

    class Reg:
        def __init__(self, image):
            self.image = image

        def info(self, ref):
            urls.append(ref)
            return {"digest": D1, "revision": C}

    monkeypatch.setattr(ru, "fetch", fetch)
    monkeypatch.setattr(ru, "Registry", Reg)
    got = ru.canvas_triple("OpenHands/OpenHands", "ghcr.io/openhands/agent-canvas", "v1.33.0")
    assert got == triple() and "sha-ccccccc" in urls and "1.33.0" in urls and "latest" not in urls
    assert ru.triple_refusal(got) == ""


def test_the_canvas_row_says_behind_when_the_pin_is_older_than_the_settled_release(ru, monkeypatch):
    monkeypatch.setattr(ru, "settle_days", lambda where=None: 7)
    pin = {"stack": "agent-canvas", "repo": "ghcr.io/openhands/agent-canvas", "digest": "sha256:" + "9" * 64}
    old = {"version": "1.21.0", "created": ago(60)}
    # canvas_row settles against the real clock: the release ages are measured from it, not from the frozen NOW of the other tests
    def real(days):
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days, hours=1)).isoformat()
    rows = [("1.33.0", real(9), "https://rel/1.33.0"), ("1.34.0", real(1), "https://rel/1.34.0")]
    row = ru.canvas_row({"component": "agent-canvas", "host": "CT 109"}, pin, old, rows, lambda tag: triple())
    assert row["behind"] == 1 and row["stale"] is True and row["latest"].startswith("1.33.0 ")
    assert row["installed"].startswith("1.21.0 ") and row["target"] == D1
    same = ru.canvas_row({"component": "agent-canvas", "host": "h"}, dict(pin, digest=D1), {"version": "1.33.0", "created": real(9)},
                         rows, lambda tag: triple())
    assert same["behind"] == 0 and not same["stale"]


def test_the_status_third_party_block_carries_both_components_and_findings_name_them(ru):
    rows = [{"component": "litellm", "host": "LXC 104", "installed": "1.99.0", "latest": "1.106.2", "latest_date": ago(9),
             "newest": "1.106.4", "settle_days": 7, "behind": 7, "stale": True, "advisories": [], "url": "u"},
            {"component": "agent-canvas", "host": "CT 109", "installed": "1.21.0 9999", "latest": "1.33.0 aaaa",
             "latest_date": ago(9), "behind": 1, "stale": True, "settle_days": 7, "target": D1, "refused": ["1.34.0: x"]},
            {"component": "searxng", "host": "CT 109", "installed": "x", "behind": 0}]
    block = ru.third_party_block(rows)
    assert set(block) == {"litellm", "agent_canvas"}
    assert block["litellm"]["behind"] is True and block["litellm"]["latest"] == "1.106.2" and block["litellm"]["newest"] == "1.106.4"
    assert block["agent_canvas"]["refused"] == ["1.34.0: x"] and block["agent_canvas"]["target"] == D1
    assert "advisories" not in block["litellm"]
