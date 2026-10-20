"""rigcore.common.settings: the one registry of owner settings and the one store (/var/lib/rig/settings.json).

rig-panel-2026-10-04-settings-s01-one-registry-and-one-store. Tier 1: the registry's types, ranges and defaults, the store's read
and atomic write, the history and the undo value. Every test points the module at its own file under tmp_path (conftest's
autouse fixture); none touches the host's store.
"""
import json
import os
import stat
import sys

import pytest

import conftest


@pytest.fixture
def reg():
    return conftest.registry()


def _stored():
    with open(conftest.registry_store(), encoding="utf-8") as handle:
        return json.load(handle)


# ------------------------------------------------------------------------------------------ the table itself

def test_every_default_is_valid_for_its_own_kind_and_range(reg):
    for item in reg.SETTINGS:
        ok, value = reg.check(item, item.default)
        assert ok and value == item.default, (item.key, value)
        if item.kind == "choice":
            assert item.default in item.allowed(), item.key
        if item.kind in ("int", "float") and item.min is not None:
            assert item.min <= item.default <= item.max, item.key


def test_every_key_is_unique_and_has_a_ukrainian_label_where_the_page_shows_it(reg):
    keys = [item.key for item in reg.SETTINGS]
    assert len(keys) == len(set(keys))
    assert all(item.uk and item.en for item in reg.SETTINGS if item.page.get("section"))
    assert set(reg.BY_KEY) == set(keys) and not set(keys) & set(reg.RESERVED)


def test_the_registry_names_no_provider_and_no_model(reg):
    """The registry is generic: a setting is a name, a type, a range and a reader, never a provider or a model."""
    source = open(reg.__file__, encoding="utf-8").read().lower()
    for word in ("openrouter", "mistral", "nvidia", "copilot", "claude", "gpt", "gemini", "ollama", "litellm"):
        assert word not in source, word


def test_the_work_keys_are_what_the_task_files_name(reg):
    mode, limit = reg.BY_KEY["dispatch.mode"], reg.BY_KEY["rooms.max_running"]
    assert (mode.kind, mode.allowed(), mode.default) == ("choice", ("off", "dry", "on"), "dry")
    assert (limit.kind, limit.min, limit.max, limit.default) == ("int", 1, 4, 2)
    assert mode.reload == limit.reload == "tick"


# ---------------------------------------------------------------------------------------------- the types

@pytest.mark.parametrize("key,value,ok", [
    ("dispatch.mode", "on", True), ("dispatch.mode", "maybe", False), ("dispatch.mode", True, False),
    ("rooms.max_running", 1, True), ("rooms.max_running", 4, True), ("rooms.max_running", "3", True),
    ("rooms.max_running", 0, False), ("rooms.max_running", 5, False), ("rooms.max_running", 2.5, False),
    ("rooms.max_running", True, False), ("rooms.max_running", "many", False), ("rooms.max_running", None, False),
    ("rooms.max_running", float("inf"), False),
    ("refresh", 0, True), ("refresh", 15, True), ("refresh", 14, False), ("refresh", 900, True), ("refresh", 901, False),
    ("quiet_hours", True, True), ("quiet_hours", "yes", False), ("quiet_hours", 1, False),
    ("quiet_from", "23:00", True), ("quiet_from", "7:05", True), ("quiet_from", "24:00", False), ("quiet_from", "9", False),
    ("starting_instruction", "", True), ("starting_instruction", "x" * 4000, True), ("starting_instruction", "x" * 4001, False),
    ("starting_instruction", 7, False),
])
def test_check_accepts_only_the_kind_and_range(reg, key, value, ok):
    assert reg.check(reg.BY_KEY[key], value)[0] is ok


def test_check_returns_the_value_as_the_settings_own_type(reg):
    assert reg.check(reg.BY_KEY["rooms.max_running"], "3") == (True, 3)
    assert reg.check(reg.BY_KEY["quiet_from"], " 7:05 ") == (True, "7:05")


def test_the_float_and_ids_kinds_are_checked_too(reg):
    money = reg.Setting("x.usd", "float", 1.0, min=0, max=5)
    assert reg.check(money, "2.5") == (True, 2.5) and not reg.check(money, 5.01)[0] and not reg.check(money, True)[0]
    who = reg.Setting("x.ids", "ids", [])
    assert reg.check(who, ["119", "42"])[0] and not reg.check(who, ["119", "abc"])[0] and not reg.check(who, "119")[0]


# ----------------------------------------------------------------------------------------------- reading

def test_get_gives_the_default_when_there_is_no_store(reg):
    assert not os.path.exists(conftest.registry_store())
    assert (reg.get("dispatch.mode"), reg.get("rooms.max_running")) == ("dry", 2)


def test_get_never_looks_at_the_environment(reg, monkeypatch):
    for name in ("DISPATCH_MODE", "AUTODISPATCH_MODE", "MAX_ACTIVE_TASKS", "AUTODISPATCH_MAX_ACTIVE",
                 "ROOMS_MAX_RUNNING", "rooms.max_running", "dispatch.mode"):
        monkeypatch.setenv(name, "4" if "MAX" in name.upper() or "ROOMS" in name.upper() else "on")
    assert (reg.get("dispatch.mode"), reg.get("rooms.max_running")) == ("dry", 2)
    reg.write({"rooms.max_running": 3}, "test")
    monkeypatch.setenv("MAX_ACTIVE_TASKS", "1")
    assert reg.get("rooms.max_running") == 3


def test_a_stored_value_that_is_not_valid_reads_as_the_default(reg):
    os.makedirs(os.path.dirname(conftest.registry_store()))
    with open(conftest.registry_store(), "w", encoding="utf-8") as handle:
        json.dump({"dispatch.mode": "sideways", "rooms.max_running": 40, "filter": "working", "theme": "dark"}, handle)
    assert (reg.get("dispatch.mode"), reg.get("rooms.max_running"), reg.get("filter")) == ("dry", 2, "open")
    assert reg.get("theme") == "dark"


def test_an_unknown_key_is_a_keyerror_not_a_silent_default(reg):
    with pytest.raises(KeyError):
        reg.get("no.such.key")


def test_a_half_written_store_keeps_the_last_good_read(reg):
    reg.write({"rooms.max_running": 4}, "test")
    assert reg.get("rooms.max_running") == 4
    with open(conftest.registry_store(), "w", encoding="utf-8") as handle:
        handle.write('{"rooms.max_run')
    assert reg.get("rooms.max_running") == 4


def test_a_container_reads_the_read_only_copy_when_the_host_path_is_absent(reg, tmp_path):
    ro = tmp_path / "mounted" / "settings.json"
    ro.parent.mkdir()
    ro.write_text(json.dumps({"rooms.max_running": 3, "projects": {"kontrl": "auto-merge"}}), encoding="utf-8")
    reg.STORE_RO = str(ro)
    assert reg.get("rooms.max_running") == 3 and reg.get("project.level", "kontrl") == "auto-merge"


def test_a_rewrite_is_seen_on_the_next_read(reg):
    reg.write({"rooms.max_running": 3}, "test")
    assert reg.get("rooms.max_running") == 3
    reg.write({"rooms.max_running": 4}, "test")                  # the same size, a different inode
    assert reg.get("rooms.max_running") == 4


def test_values_lists_every_rig_wide_key_and_no_project_key(reg):
    got = reg.values()
    assert "dispatch.mode" in got and "rooms.max_running" in got and not any(key.startswith("project.") for key in got)


# ----------------------------------------------------------------------------------------------- writing

def test_write_refuses_an_unknown_key(reg):
    changed, refused = reg.write({"no.such.key": 1, "history": [], "projects": {}}, "test")
    assert changed == {} and set(refused) == {"no.such.key", "history", "projects"}
    assert not os.path.exists(conftest.registry_store())


def test_write_refuses_an_out_of_range_number_and_a_choice_not_in_choices(reg):
    changed, refused = reg.write({"rooms.max_running": 9, "dispatch.mode": "turbo"}, "test")
    assert changed == {} and "outside 1..4" in refused["rooms.max_running"] and "off, dry, on" in refused["dispatch.mode"]
    assert not os.path.exists(conftest.registry_store())


def test_a_refused_key_does_not_stop_the_valid_ones(reg):
    changed, refused = reg.write({"dispatch.mode": "off", "rooms.max_running": 0}, "test")
    assert changed == {"dispatch.mode": "off"} and list(refused) == ["rooms.max_running"]
    assert reg.get("dispatch.mode") == "off" and reg.get("rooms.max_running") == 2


def test_writing_the_value_already_in_force_changes_nothing_and_records_nothing(reg):
    assert reg.write({"dispatch.mode": "dry"}, "test") == ({}, {})
    assert not os.path.exists(conftest.registry_store())
    reg.write({"dispatch.mode": "on"}, "test")
    assert reg.write({"dispatch.mode": "on"}, "test") == ({}, {})
    assert len(_stored()["history"]) == 1


def test_the_store_is_replaced_atomically_with_mode_0644_and_no_temp_file_is_left(reg, monkeypatch):
    reg.write({"rooms.max_running": 3}, "test")
    folder = os.path.dirname(conftest.registry_store())
    before = os.stat(conftest.registry_store())
    seen = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda src, dst: (seen.append((src, dst)), real(src, dst))[1])
    reg.write({"rooms.max_running": 4}, "test")
    assert len(seen) == 1 and seen[0][1] == conftest.registry_store() and os.path.dirname(seen[0][0]) == folder
    assert os.listdir(folder) == ["settings.json"]
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(conftest.registry_store()).st_mode) == 0o644
        assert os.stat(conftest.registry_store()).st_ino != before.st_ino, "a replace, not a rewrite in place"


def test_a_failed_replace_leaves_the_old_store_whole_and_says_so(reg, monkeypatch):
    reg.write({"rooms.max_running": 3}, "test")
    kept = open(conftest.registry_store(), encoding="utf-8").read()

    def boom(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", boom)
    changed, refused = reg.write({"rooms.max_running": 4}, "test")
    assert changed == {} and "disk full" in refused["the file"]
    assert open(conftest.registry_store(), encoding="utf-8").read() == kept
    assert os.listdir(os.path.dirname(conftest.registry_store())) == ["settings.json"]
    monkeypatch.undo()
    assert reg.get("rooms.max_running") == 3


def test_a_store_that_cannot_be_made_is_a_refusal_not_a_crash(reg, tmp_path):
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    reg.STORE = str(blocker / "sub" / "settings.json")
    changed, refused = reg.write({"rooms.max_running": 3}, "test")
    assert changed == {} and "the file" in refused


def test_a_write_keeps_what_it_did_not_touch(reg):
    reg.write({"theme": "light", "quiet_from": "22:00"}, "test")
    reg.write({"rooms.max_running": 3}, "test")
    assert (reg.get("theme"), reg.get("quiet_from"), reg.get("rooms.max_running")) == ("light", "22:00", 3)


# ------------------------------------------------------------------------------------- history and undo

def test_every_change_adds_one_history_entry_with_the_old_value(reg):
    reg.write({"dispatch.mode": "off"}, "panel")
    reg.write({"dispatch.mode": "on"}, "mcp")
    first, second = _stored()["history"]
    assert (first["key"], first["was"], first["now"], first["who"]) == ("dispatch.mode", "dry", "off", "panel")
    assert (second["was"], second["now"], second["who"]) == ("off", "on", "mcp")
    assert first["at"].endswith("Z") and len(first["at"]) == 20


def test_one_save_of_two_keys_adds_two_entries_in_one_write(reg):
    reg.write({"dispatch.mode": "on", "rooms.max_running": 3}, "panel")
    assert [entry["key"] for entry in _stored()["history"]] == ["dispatch.mode", "rooms.max_running"]


def test_undo_puts_back_the_previous_value_and_a_second_undo_redoes_it(reg):
    reg.write({"dispatch.mode": "off"}, "panel")
    reg.write({"dispatch.mode": "on"}, "panel")
    assert reg.undo("dispatch.mode", "panel") == ({"dispatch.mode": "off"}, {})
    assert reg.get("dispatch.mode") == "off"
    assert reg.undo("dispatch.mode", "panel") == ({"dispatch.mode": "on"}, {})
    assert reg.history()[0]["was"] == "off" and reg.history()[0]["now"] == "on"


def test_undo_with_nothing_to_undo_is_refused(reg):
    assert reg.undo("dispatch.mode", "panel") == ({}, {"dispatch.mode": "nothing to undo"})
    reg.write({"rooms.max_running": 3}, "panel")
    assert reg.undo("dispatch.mode", "panel")[1] == {"dispatch.mode": "nothing to undo"}


def test_undo_goes_back_to_the_default_when_the_key_was_never_stored(reg):
    reg.write({"rooms.max_running": 4}, "panel")
    reg.undo("rooms.max_running", "panel")
    assert reg.get("rooms.max_running") == 2


def test_history_keeps_the_newest_fifty(reg):
    for number in range(60):
        reg.write({"rooms.max_running": 3 if number % 2 == 0 else 4}, "panel")
    assert len(_stored()["history"]) == 50 == len(reg.history())
    assert len(reg.history(5)) == 5 and reg.history()[0]["at"] >= reg.history()[-1]["at"]


# ------------------------------------------------------------------------------------- per-project keys

def test_a_project_key_needs_a_project(reg):
    assert reg.write({"project.level": "auto-merge"}, "panel")[1] == {"project.level": "which project?"}


def test_a_project_is_stored_in_the_shape_rig_has_always_kept_it(reg):
    reg.write({"project.level": "auto-merge"}, "panel", "kontrl")
    assert _stored()["projects"] == {"kontrl": "auto-merge"}
    reg.write({"project.parallel_rooms": 2, "project.parallel_safe": True}, "panel", "components/pie-js")
    assert _stored()["projects"]["components/pie-js"] == {"level": "auto-review", "parallel_rooms": 2, "parallel_safe": True}
    reg.write({"project.level": "auto-review"}, "panel", "kontrl")
    assert "kontrl" not in _stored()["projects"], "every field at its default: no entry at all"


def test_project_values_read_back_clamped_and_defaulted(reg):
    reg.write({"project.parallel_rooms": 3, "project.parallel_safe": True}, "panel", "pie-js")
    assert reg.project_entry("pie-js") == ("auto-review", 3, True)
    assert reg.project_entry("nobody") == ("auto-review", 1, False)
    assert reg.project_entry("old", {"old": {"level": "auto-merge", "parallel_rooms": 9}}) == ("auto-merge", 3, False)
    assert reg.get("project.level", "pie-js") == "auto-review" and reg.get("project.parallel_rooms", "pie-js") == 3


def test_a_project_entry_keeps_the_extra_fields_it_already_had(reg):
    os.makedirs(os.path.dirname(conftest.registry_store()))
    with open(conftest.registry_store(), "w", encoding="utf-8") as handle:
        json.dump({"projects": {"vicus": {"level": "auto-merge", "automerge_file_cap": 50}}}, handle)
    reg.write({"project.parallel_rooms": 2}, "panel", "vicus")
    assert _stored()["projects"]["vicus"] == {"automerge_file_cap": 50, "level": "auto-merge", "parallel_rooms": 2,
                                              "parallel_safe": False}
    reg.write({"project.level": "auto-review", "project.parallel_rooms": 1}, "panel", "vicus")
    assert _stored()["projects"]["vicus"]["automerge_file_cap"] == 50, "an entry with extras is never dropped"


def test_a_project_change_is_undone_for_that_project_only(reg):
    reg.write({"project.level": "auto-merge"}, "panel", "kontrl")
    reg.write({"project.level": "off"}, "panel", "vicus")
    assert reg.undo("project.level", "panel", "kontrl") == ({"project.level": "auto-review"}, {})
    assert reg.get("project.level", "vicus") == "off" and reg.get("project.level", "kontrl") == "auto-review"
    assert reg.history()[0]["project"] == "kontrl"


def test_projects_is_what_every_reader_of_the_policy_gets(reg):
    reg.write({"project.level": "auto-merge"}, "panel", "kontrl")
    assert reg.projects() == {"kontrl": "auto-merge"}


# ------------------------------------------------------------------------------------------ confirmation

def test_the_confirmation_is_asked_for_on_and_for_a_limit_above_two_and_nothing_else(reg):
    assert "Кімнати почнуть працювати" in reg.needs_confirm("dispatch.mode", "on")
    assert reg.needs_confirm("dispatch.mode", "dry") == reg.needs_confirm("dispatch.mode", "off") == ""
    assert "3" in reg.needs_confirm("rooms.max_running", 3) and reg.needs_confirm("rooms.max_running", 2) == ""
    assert reg.needs_confirm("rooms.max_running", 1) == "" and reg.needs_confirm("theme", "dark") == ""


def test_the_test_slot_keys_match_slotenvs_constants_and_have_ukrainian_labels(reg):
    sys.path.insert(0, os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts"))
    import slotenv
    ttl, cap = reg.BY_KEY["tests.slot_ttl_hours"], reg.BY_KEY["tests.slots_max_gb"]
    assert (ttl.default, cap.default) == (slotenv.SLOT_TTL_HOURS, slotenv.SLOTS_MAX_GB) == (2, 8)
    assert ttl.uk and cap.uk and ttl.hint_uk and cap.hint_uk
