"""Development priority of a project: `projects.<name>.priority` in the settings store, higher first, 0 by default.

Tier 1. The one accessor (rigcore.common.places.priority_of), the registry round-trip, rig-autodispatch's ranking and its
residual behaviour (a lower project gets the lane only when the higher one has nothing dispatchable), the panel field.
"""
import pathlib

import conftest
import test_scout as ts
import test_scout_triage as tt

PANEL = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "review-panel" / "pages" / "projects.html"


def _ad_with(tmp_path, monkeypatch, projects):
    ad = ts._ad(tmp_path)
    monkeypatch.setattr(ad._settings, "projects", lambda: projects)
    return ad


def test_a_string_entry_and_a_dict_without_priority_mean_priority_zero():
    import rigcore.common.places as places
    assert places.priority_of("auto-merge") == 0
    assert places.priority_of(None) == 0
    assert places.priority_of({"level": "auto-merge", "parallel_rooms": 2}) == 0
    assert places.priority_of({"level": "auto-merge", "priority": 10}) == 10
    assert places.priority_of({"priority": "x"}) == 0


def test_the_priority_round_trips_through_the_registry_and_is_stored_only_when_set():
    reg = conftest.registry()
    assert reg.write({"project.priority": 10}, "panel", "components/pie-js")[1] == {}
    assert conftest.registry().get("project.priority", "components/pie-js") == 10
    reg.write({"project.parallel_rooms": 2, "project.parallel_safe": True}, "panel", "components/pie-js")
    assert reg.projects()["components/pie-js"] == {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True, "priority": 10}
    reg.write({"project.priority": 0, "project.parallel_rooms": 1, "project.parallel_safe": False}, "panel", "components/pie-js")
    assert "components/pie-js" not in reg.projects(), "every field at its default: no entry at all"
    reg.write({"project.level": "auto-merge"}, "panel", "kontrl")
    assert reg.projects()["kontrl"] == "auto-merge" and reg.get("project.priority", "kontrl") == 0
    assert reg.write({"project.priority": 5000}, "panel", "kontrl")[1].get("project.priority")
    assert reg.write({"project.priority": 1.5}, "panel", "kontrl")[1].get("project.priority")


def test_a_higher_project_outranks_a_lower_one_whatever_the_severity_or_age(tmp_path, monkeypatch):
    ad = _ad_with(tmp_path, monkeypatch, {"hi": {"level": "auto-merge", "priority": 10}, "mid": "auto-merge", "low": {"level": "auto-review", "priority": -1}})
    worst = {"severity": "critical", "source": "", "age": 99}
    mild = {"severity": "minor", "source": "", "age": 0}
    assert ad.rank("hi", mild) < ad.rank("mid", worst) < ad.rank("low", worst)
    assert ad.rank("mid", worst) < ad.rank("mid", mild), "inside a project the old order stands"
    assert ad.rank("unlisted", worst) == ad.rank("mid", worst)


def test_the_triage_order_keeps_the_priority_above_the_triage_class(tmp_path, monkeypatch):
    ts_ = tt.ts
    ts_._repo(tmp_path, tt.ALL)
    ad = _ad_with(tmp_path, monkeypatch, {ts_.PROJECT: {"level": "auto-merge", "priority": 10}})
    scout_task = (ad.rank(ts_.PROJECT, {"severity": "major"}), ts_.PROJECT, {"id": "nocheck-1", "severity": "major"})
    direct_elsewhere = (ad.rank("other", {"severity": "major"}), "other", {"id": "direct-1", "severity": "major"})
    ordered = ad.triage_order(sorted([direct_elsewhere, scout_task], key=lambda c: c[0]), {}, False)
    assert [c[1] for c in ordered] == [ts_.PROJECT, "other"]
    monkeypatch.setattr(ad._settings, "projects", lambda: {})
    scout_task = (ad.rank(ts_.PROJECT, {"severity": "major"}), ts_.PROJECT, {"id": "nocheck-1", "severity": "major"})
    ordered = ad.triage_order([scout_task, direct_elsewhere], {}, False)
    assert [c[1] for c in ordered] == ["other", ts_.PROJECT], "with no priority a task a room can start on still goes before one that needs the scout"


def test_a_lower_project_gets_the_lane_only_when_the_higher_one_has_nothing_dispatchable(tmp_path, monkeypatch):
    ad = _ad_with(tmp_path, monkeypatch, {"hi": {"level": "auto-merge", "priority": 10}, "lo": "auto-merge"})
    ad.SPLIT_MODE = "off"
    monkeypatch.setattr(ad, "check_on_base", lambda entry, state, live: True)
    monkeypatch.setattr(ad, "dispatch_lane", lambda project, task: ("lane", "why"))
    row = {"severity": "minor", "source": "", "age": 0}
    hi, lo = (ad.rank("hi", row), "hi", dict(row, id="h1")), (ad.rank("lo", dict(row, severity="critical")), "lo", dict(row, id="l1", severity="critical"))
    both = sorted([lo, hi], key=lambda c: c[0])
    assert ad.pick_with_lane_gate(both, {}, False, "lane")[0][1] == "hi"
    # the higher project is at its parallel_rooms limit: project_usable refuses it, so it contributes no candidate
    usable, why, category = ad.project_usable("hi", {"hi": [{"cid": "c1", "task": "x", "branch": "b"}]}, {}, {}, ad._settings.projects())
    assert not usable and category == "held"
    assert ad.pick_with_lane_gate([lo], {}, False, "lane")[0][1] == "lo"


def test_a_higher_project_with_two_rooms_is_usable_until_it_is_full_but_a_second_lane_is_still_its_first(tmp_path, monkeypatch):
    policy = {"hi": {"level": "auto-merge", "priority": 10, "parallel_rooms": 2, "parallel_safe": True}}
    ad = _ad_with(tmp_path, monkeypatch, policy)
    one = {"hi": [{"cid": "c1", "task": "x", "branch": "b"}]}
    two = {"hi": [{"cid": "c1", "task": "x", "branch": "b"}, {"cid": "c2", "task": "y", "branch": "b2"}]}
    assert "limit" not in ad.project_usable("hi", one, {}, {}, policy)[1], "one room of two: the project still takes a second"
    usable, why, category = ad.project_usable("hi", two, {}, {}, policy)
    assert not usable and category == "held" and "limit 2" in why


def test_the_panel_has_the_priority_field_and_its_words_in_both_languages():
    html = PANEL.read_text(encoding="utf-8")
    assert "data-pf=priority" in html and 'priority: "priority__"' in html
    assert html.count("pol_prio:") == 2 and html.count("pol_prio_hint:") == 2
    assert 'pol_prio: "Priority"' in html and "Higher goes first; lower projects get lanes only when higher ones have nothing to dispatch" in html
    assert not html.split("pol_prio:")[1].split(",")[0].strip().isascii(), "the first block is Ukrainian"
    import rigcore.common.i18n as i18n
    for lang in ("en", "uk"):
        words = i18n.catalogue(lang)
        assert (lang == "en" or not words["common.settings.project.priority.label"].isascii()) and words["common.settings.project.priority.label"] and words["common.settings.project.priority.hint"], lang
    assert i18n.catalogue("en")["common.settings.project.priority.hint"].startswith("Higher goes first")
    import rigcore.panel.settings as panel
    assert ("priority__", "project.priority") in panel._PROJECT_FIELDS
