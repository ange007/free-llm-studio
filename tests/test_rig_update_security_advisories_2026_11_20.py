"""GHSA-7hp6-4w63-5g45 (High, CVSS 7.7) stayed open 22 days on the gateway although `rig-update status` flagged it: the alert was
calm, named the newest release instead of the smallest fix, repeated whenever a release changed its text, printed no working command
and the upgrade waited for idle rooms. Every upstream answer is a fixture; nothing touches the network."""
import datetime
import json
import types

import pytest

import conftest

RIG_UPDATE = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-update"
NOW = datetime.datetime(2026, 11, 19, 12, 0, tzinfo=datetime.timezone.utc)
GHSA = "GHSA-7hp6-4w63-5g45"


@pytest.fixture(scope="module")
def ru():
    return conftest._load_module_from_path(RIG_UPDATE, "rig_update_security", {})


def ago(days):
    return (NOW - datetime.timedelta(days=days, hours=1)).isoformat()


def feed(*versions, age=30):
    return {v: ago(age) for v in versions}


def adv(fixed, id=GHSA, **kw):
    return dict({"id": id, "aliases": [], "fixed_in": fixed}, **kw)


def test_the_recommendation_is_the_smallest_fixed_version_and_the_newest_is_an_aside(ru):
    releases = feed("1.99.0", "1.99.1", "1.100.0", "1.100.4", "1.106.0", "1.109.1")
    pick = ru.pick_litellm(releases, 7, NOW, [adv(["1.100.4"])], "1.99.0")
    assert pick["version"] == "1.100.4" and pick["security"] and not pick["skipped_settle"]
    assert pick["settled"] == "1.109.1"                       # what the plain rule would have jumped to
    # the lowest fixed release of the installed line wins over a later line's
    assert ru.pick_litellm(releases, 7, NOW, [adv(["1.99.1", "1.100.4"])], "1.99.0")["version"] == "1.99.1"
    # a fix younger than the settle rule is still taken, and says so
    young = dict(releases, **{"1.100.4": ago(1)})
    assert ru.pick_litellm(young, 7, NOW, [adv(["1.100.4"])], "1.99.0")["skipped_settle"] is True


def test_the_smallest_release_that_closes_every_advisory_is_chosen(ru):
    releases = feed("1.99.0", "1.100.2", "1.100.4", "1.101.0")
    both = [adv(["1.100.2"], id="A"), adv(["1.100.4"], id="B")]
    assert ru.smallest_fix(releases, both, "1.99.0") == "1.100.4"
    assert ru.smallest_fix(releases, [adv(["1.99.5", "1.100.4"])], "1.99.0") == "1.100.4"   # 1.100.2 is short of its own line's fix
    assert ru.smallest_fix(releases, [adv(["1.100.2"])], "1.100.2") == "1.100.4"        # above the installed one only
    assert ru.smallest_fix(releases, [adv([])], "1.99.0") == "1.100.2"                  # no patched version named: the next release
    assert ru.smallest_fix(releases, [adv(["9.9.9"])], "1.99.0") == ""


def test_severity_comes_from_github_with_osv_as_the_fallback_and_never_raises(ru, monkeypatch):
    seen = []

    def fetch(url, headers=None, **kw):
        seen.append(url)
        if "api.github.com" in url:
            return 200, {}, json.dumps({"severity": "high", "cvss": {"score": 7.7}}).encode()
        raise AssertionError(url)

    monkeypatch.setattr(ru, "fetch", fetch)
    assert ru.advisory_severity(adv([], aliases=["CVE-1", GHSA], id="PYSEC-1")) == {"severity": "high", "cvss": 7.7}
    assert seen == ["https://api.github.com/advisories/" + GHSA]

    def osv_only(url, headers=None, **kw):
        if "osv.dev" in url:
            return 200, {}, json.dumps({"database_specific": {"severity": "CRITICAL"}}).encode()
        raise OSError("github is down")

    monkeypatch.setattr(ru, "fetch", osv_only)
    assert ru.advisory_severity(adv([])) == {"severity": "critical"}
    monkeypatch.setattr(ru, "fetch", lambda *a, **k: 1 / 0)
    assert ru.advisory_severity(adv([])) == {}


def test_high_and_critical_are_urgent_by_score_or_by_word_and_the_unknown_is_not(ru):
    assert ru.is_urgent({"cvss": 7.7, "severity": "high"}) and ru.is_urgent({"cvss": 7.0})
    assert ru.is_urgent({"severity": "critical"}) and ru.is_urgent({"severity": "High"})
    assert not ru.is_urgent({"cvss": 6.9, "severity": "medium"}) and not ru.is_urgent({})
    assert ru.advisory_words({"id": GHSA, "severity": "high", "cvss": 7.7}) == GHSA + " (High, CVSS 7.7)"
    assert "severity unknown" in ru.advisory_words({"id": GHSA})


def row(**kw):
    return dict({"component": "litellm", "host": "CT 104", "installed": "1.99.0", "latest": "1.100.4", "newest": "1.109.1",
                 "settle_days": 7, "security_skips_settle": False,
                 "advisories": [adv(["1.100.4"], severity="high", cvss=7.7)]}, **kw)


def test_the_finding_prints_the_exact_command_with_off_pin_why_post_install_and_the_idle_mode(ru):
    key, text, urgent = ru.security_finding(row())
    assert urgent
    assert "%s (High, CVSS 7.7)" % GHSA in text and "smallest fixed version: 1.100.4" in text and "newest release is 1.109.1" in text
    cmd = "rig-update litellm 1.100.4 --off-pin --why %s --post-install %s --idle gateway" % (GHSA, ru.LOCAL_FIXES)
    assert "upgrade: " + cmd in text
    assert ru.security_command("litellm", "1.100.4", row()["advisories"], False) == cmd.replace(" --idle gateway", "")
    assert "--why A,B" in ru.security_command("litellm", "1.100.4", [adv([], id="A"), adv([], id="B")])
    assert not ru.security_finding(row(advisories=[adv(["1.100.4"], severity="medium", cvss=5.0)]))[2]


def test_the_key_is_the_advisory_and_the_installed_version_not_the_text(ru):
    k1, t1, _ = ru.security_finding(row())
    k2, t2, _ = ru.security_finding(row(newest="1.110.0", settle_days=14))
    assert k1 == k2 and t1 != t2
    assert ru.security_finding(row(installed="1.100.0"))[0] != k1
    assert ru.security_finding(row(advisories=[adv(["1.100.4"]), adv(["1.100.5"], id="PYSEC-2")]))[0] != k1


def test_an_urgent_finding_comes_back_sooner_than_a_calm_one_and_a_told_one_stays_quiet(ru):
    now = 1_000_000.0
    keyed = [("u", "urgent", True), ("c", "calm", False)]
    day = 86400
    assert ru.fresh_findings({}, keyed, now, 7, 3) == keyed
    assert ru.fresh_findings({"u": now - day, "c": now - day}, keyed, now, 7, 3) == []
    assert ru.fresh_findings({"u": now - 4 * day, "c": now - 4 * day}, keyed, now, 7, 3) == [keyed[0]]


def test_the_idle_setting_is_read_from_the_store_and_defaults_to_the_security_side(ru):
    def host(rc, out):
        return {"devtools": types.SimpleNamespace(run=lambda argv, timeout=0: (rc, out, ""))}

    assert ru.security_idle_gateway_only(host(0, "false\n")) is False
    assert ru.security_idle_gateway_only(host(0, "true\n")) is True
    assert ru.security_idle_gateway_only(host(127, "")) is True


def test_the_setting_is_registered_with_both_labels_and_defaults_on():
    import rigcore.common.settings as settings
    item = settings.BY_KEY["updates.security_gateway_idle_only"]
    assert item.kind == "bool" and item.default is True and item.scope == "rig"
    assert item.en and item.uk and item.hint_en and item.hint_uk


def test_status_notifies_a_high_advisory_urgently_once_whatever_the_newest_release_says(ru, monkeypatch, tmp_path):
    sent = []
    monkeypatch.setattr(ru, "NOTIFIED", str(tmp_path / "notified.json"))
    monkeypatch.setattr(ru, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(ru, "notify", lambda hosts, args, text, urgent=True: sent.append((urgent, text)) or True)
    rows = {"now": row()}
    monkeypatch.setattr(ru, "st_litellm", lambda hosts: dict(rows["now"]))
    monkeypatch.setattr(ru, "st_images", lambda hosts: ([], {"running": []}))
    monkeypatch.setattr(ru, "st_ollama", lambda hosts: {"component": "ollama", "host": "h", "installed": "1", "behind": 0})
    monkeypatch.setattr(ru, "st_os", lambda host, refresh: {"component": "os", "host": "h", "installed": "", "latest": ""})
    guest = types.SimpleNamespace(label="h", agent=lambda *a, **k: {"in_flight": 0}, run=lambda argv, timeout=0: (0, "true\n", ""))
    hosts = {r: guest for r in ("gateway", "devtools", "local-model", "apphost")}
    args = types.SimpleNamespace(json=False, no_refresh=True, notify=True, no_notify=False)
    assert ru.cmd_status(args, hosts) == 0
    assert len(sent) == 1 and sent[0][0] is True and "SECURITY" in sent[0][1]
    assert "--off-pin --why %s" % GHSA in sent[0][1] and "CVSS 7.7" in sent[0][1]
    rows["now"] = row(newest="1.110.2")                        # a new release changes the text, not the advisory
    assert ru.cmd_status(args, hosts) == 0
    assert len(sent) == 1
