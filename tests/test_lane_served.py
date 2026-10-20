"""`core/litellm/lane_served.py`: which model really serves a lane (the one reader of the spend log for it).

Fixture rows are the shape of the spend-log query on the gateway: three days to 2026-10-18, `code` was served 77% by one model
(54% through one provider and 23% through another's `:free` copy), the planner's head for it served 21%."""
import importlib.util
import os
import subprocess
import sys

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "lane_served.py")


def _load():
    spec = importlib.util.spec_from_file_location("lane_served_test", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CODE_DAY = [
    ("code", "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", 967, 971),
    ("code", "openrouter/cohere/north-mini-code:free", 398, 398),
    ("code", "nvidia_nim/stepfun-ai/step-5-preview", 387, 389),
    ("code", "openrouter/nvidia/nemotron-3-super-120b-a12b:free", 118, 118),
    ("code", "nvidia_nim/z-ai/glm-5.3", 0, 11),
    ("code", "code", 0, 3),                              # a refusal before any model was chosen names the group itself
    ("code", "code-fb4", 0, 1),
]


def test_one_model_on_two_providers_is_one_family():
    m = _load()
    fam = m.family("nvidia_nim/nvidia/nemotron-3-super-120b-a12b")
    assert fam and fam == m.family("openrouter/nvidia/nemotron-3-super-120b-a12b:free")
    # a precision tail is how it is served, not what it is
    assert m.family("nvidia_nim/nvidia/nemotron-3-super-120b-a12b-fp8") == fam
    # a variant word, a release and a size are part of the name
    assert m.family("nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b") != fam
    assert m.family("nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b") != fam
    assert m.family("nvidia_nim/openai/gpt-oss-20b") != m.family("nvidia_nim/openai/gpt-oss-120b")
    assert m.family("") == ""


def test_the_share_of_a_lane_is_taken_over_successful_calls_across_providers():
    m = _load()
    row = m.summarise(CODE_DAY)["code"]
    assert row["ok"] == 967 + 398 + 387 + 118 and row["total"] == 971 + 398 + 389 + 118 + 11
    fam = m.family("nvidia_nim/nvidia/nemotron-3-super-120b-a12b")
    assert row["dominant"] == fam
    assert abs(row["dominant_share"] - (967 + 118) / float(row["ok"])) < 1e-4 and round(row["dominant_share"] * 100) == 58
    assert len(row["models"][fam]["ids"]) == 2
    glm = row["models"][m.family("nvidia_nim/z-ai/glm-5.3")]
    assert (glm["ok"], glm["attempts"]) == (0, 11), "failed attempts are kept: that is how a head that does not serve is seen"
    assert "code" not in row["models"] and "code-fb4" not in row["models"], "the group's own name is not a model"


def test_a_lane_with_no_success_has_no_dominant_model():
    m = _load()
    row = m.summarise([("code", "nvidia_nim/x/y", 0, 3)])["code"]
    assert row["dominant"] == "" and row["dominant_share"] == 0.0 and m.dominant_map({"code": row}) == {}


def test_psql_output_is_parsed_and_noise_is_ignored():
    m = _load()
    text = "strong|nvidia_nim/moonshotai/kimi-k3|31|72\nnot a row\ncode|openrouter/openrouter/free|x|y\n\n"
    assert m.parse(text) == [("strong", "nvidia_nim/moonshotai/kimi-k3", 31, 72)]


def test_the_query_windows_on_utc_and_names_the_room_lanes():
    m = _load()
    query = m.sql(168)
    assert "now() AT TIME ZONE 'UTC'" in query and "168 hours" in query
    for lane in ("code", "reasoning", "review", "strong"):
        assert "'%s'" % lane in query


class _Result:
    def __init__(self, out, code=0):
        self.stdout, self.returncode = out, code


def test_an_unreadable_log_is_no_data_never_all_clear():
    m = _load()
    assert m.fetch(24, runner=lambda *a, **k: _Result("", 1)) is None, "None, not {}: an empty log is a fact, an unreadable one is not"

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("psql", 1)
    assert m.fetch(24, runner=boom) is None
    assert m.fetch(24, runner=lambda *a, **k: _Result("")) == {}


def test_fetch_reads_through_psql_and_summarises():
    m = _load()
    seen = {}

    def runner(command, **kwargs):
        seen["command"] = command
        return _Result("code|openrouter/openrouter/free|242|242\ncode|nvidia_nim/nvidia/nemotron-3-super-120b-a12b|89|89\n")
    got = m.fetch(24, runner=runner)
    assert seen["command"][:3] == ["su", "postgres", "-c"] and "psql -d litellm" in seen["command"][3]
    assert got["code"]["dominant"] == m.family("openrouter/free") and m.dominant_map(got) == {"code": m.family("openrouter/free")}


def test_the_compact_form_keeps_what_the_panel_and_the_ladder_read():
    m = _load()
    small = m.compact(m.summarise(CODE_DAY), top=2)["code"]
    assert small["dominant"] == m.family("nvidia_nim/nvidia/nemotron-3-super-120b-a12b") and len(small["models"]) == 2
    assert set(small["models"][0]) == {"model", "ok", "share", "attempts", "ids"}


def test_a_lane_counts_as_served_only_with_enough_calls_and_share_and_the_ladder_view_follows_it():
    m = _load()
    thin = m.summarise([("code", "nvidia_nim/x/a", m.MIN_OK - 1, m.MIN_OK - 1)])["code"]
    assert thin["dominant"] and not m.serves(thin), "a top model over fewer calls than the threshold is not what serves the lane"
    enough = m.summarise([("code", "nvidia_nim/x/a", m.MIN_OK, m.MIN_OK)])["code"]
    assert m.serves(enough)
    split = m.summarise([("code", "nvidia_nim/x/a", 30, 30), ("code", "nvidia_nim/x/b", 30, 30), ("code", "nvidia_nim/x/c", 30, 30)])["code"]
    assert split["dominant_share"] < m.MIN_SHARE and not m.serves(split)
    both = {"code": enough, "review": thin, "plan": split}
    assert m.dominant_map(both) == {"code": enough["dominant"]}, "what the ladder compares holds only the lanes that count"
    flags = {lane: row["serves"] for lane, row in m.compact(both).items()}
    assert flags == {"code": True, "review": False, "plan": False}, "the snapshot says which lanes count, so a reader needs no threshold of its own"
    assert m.serves(None) is False and m.serves({}) is False


def test_the_planner_and_the_snapshot_use_the_one_threshold(tmp_path):
    import inspect
    m = conftest.load_model_plan(tmp_path)
    source = inspect.getsource(sys.modules["modelplan.served"]) + inspect.getsource(sys.modules["modelplan.settings"])
    assert "SERVED_MIN_OK" not in source and "SERVED_SHARE" not in source, "the thresholds are lane_served.MIN_OK / MIN_SHARE and nowhere else"
    assert sys.modules["modelplan.served"].lane_served.MIN_OK == _load().MIN_OK


def test_the_room_lanes_come_from_the_lane_roles_and_the_policy_can_move_one():
    m = _load()
    lanes = m.room_lanes()
    assert {"code", "review", "reasoning", "strong", "plan"} <= set(lanes) and "fast" not in lanes and "condense" not in lanes
    assert "fast" in m.room_lanes({"roles": {"fast": {"steps": True}}}), "a policy `roles:` entry makes a lane a room lane"
    assert "code" not in m.room_lanes({"roles": {"code": {"steps": False}}})
    query = m.sql(24, lanes=["only-this"])
    assert "'only-this'" in query and "'code'" not in query


def test_the_snapshot_names_every_deployment_string_with_its_family():
    m = _load()
    day = m.summarise(CODE_DAY)
    families = m.family_map(day, m.summarise([("review", "nvidia_nim/other/model-x", 5, 5)]))
    nemotron = m.family("nvidia_nim/nvidia/nemotron-3-super-120b-a12b")
    assert families["nvidia_nim/nvidia/nemotron-3-super-120b-a12b"] == nemotron
    assert families["openrouter/nvidia/nemotron-3-super-120b-a12b:free"] == nemotron
    assert families["nvidia_nim/other/model-x"] == m.family("nvidia_nim/other/model-x")
