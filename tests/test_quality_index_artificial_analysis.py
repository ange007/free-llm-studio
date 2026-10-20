"""`quality-index-build`: the Artificial Analysis source (rig-model-2026-10-01-the-quality-index-has-no-
artificial-analysis-scores).

What is pinned here, all on synthetic data, no network and no host file:

  * the three OpenRouter responses (agentic / coding / intelligence, each the top 100 of its task_type
    with the other indexes null) are merged by permaslug, and a null never overwrites a figure;
  * the AA scale is fitted onto BenchLM's before the two are combined (an AA-only row lands exactly on
    the fitted line; a shared model is the mean of the two; an imputed BenchLM figure is replaced);
  * matching never crosses a variant or a size: super != ultra != nano, flash != flash-lite,
    20b != 120b - an AA model with no exact counterpart becomes its own row, it does not borrow one;
  * a bare name belongs to the newest full-dated snapshot only, and a MoE size tail is dropped for a
    bare alias only when that is unambiguous;
  * with too few shared models nothing is mapped and every AA model is listed as unplaced;
  * the OpenRouter key goes into a request header and nowhere else: not into the cached copy, not into
    an error.
"""
import json
import os
import sys

import pytest

import conftest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LITELLM = os.path.join(ROOT, "core", "litellm")
SECRET = "sk-or-v1-THIS-MUST-NEVER-APPEAR"


def load(tmp_path, extra_env=None):
    if LITELLM not in sys.path:
        sys.path.insert(0, LITELLM)
    env = {"QI_OUT": str(tmp_path / "quality-index.json"), "QI_RATINGS": str(tmp_path / "ratings"),
           "QI_ENV_FILE": str(tmp_path / "no.env"), "QI_CATALOG": str(tmp_path / "no-catalog.json")}
    env.update(extra_env or {})
    return conftest._load_module_from_path(os.path.join(LITELLM, "quality-index-build"),
                                           "quality_index_build", env)


# BenchLM's scale is a known line of AA's, so the fit is exact and the expected figures are arithmetic.
LINE = {"intelligence": (1.5, 5.0), "coding": (1.2, 10.0), "agentic": (2.0, 3.0)}


def line(field, x):
    a, b = LINE[field]
    return a * x + b


def fitted(field, x):
    """What the index must hold for an AA figure x (stored rounded to 0.1, so compared with a tolerance)."""
    return pytest.approx(line(field, x), abs=0.06)


def aa(slug, intelligence=None, coding=None, agentic=None, name=None):
    row = {"slug": slug, "name": name or slug}
    for field, v in (("intelligence", intelligence), ("coding", coding), ("agentic", agentic)):
        if v is not None:
            row[field] = float(v)
    return row


def benchlm_row(qib, **cats):
    return dict({"source": "benchlm", "updated": "2026-10-01"}, **cats)


def world(qib, extra_built=None, extra_aa=None, fillers=12):
    """(built, names, aa rows): `fillers` models both sources rate, on the line above."""
    built, names, rows = {}, {}, []
    for i in range(fillers):
        x = 10 + 2 * i
        name = "filler-%d-model" % i
        key = qib.norm(name)
        built[key] = benchlm_row(qib, overall=line("intelligence", x), coding=line("coding", x + 3),
                                 agentic=line("agentic", x + 1))
        names[key] = [name]
        rows.append(aa("acme/" + name, x, x + 3, x + 1))
    for name, row in (extra_built or {}).items():
        built[qib.norm(name)] = row
        names[qib.norm(name)] = [name]
    rows.extend(extra_aa or [])
    return built, names, rows


def match(qib, built, names, model_id):
    import rating_match
    hit = rating_match.Matcher(built, {"names": names, "openrouter": []}).match(model_id)
    return hit and (hit[0], hit[2])


# -- reading the response -------------------------------------------------------------------------------

def test_the_three_responses_are_merged_by_permaslug_and_a_null_never_overwrites(tmp_path):
    qib = load(tmp_path)

    def resp(task, rows, as_of):
        return {"data": rows, "meta": {"as_of": as_of, "task_type": task}}
    docs = {
        "agentic": resp("agentic", [{"model_permaslug": "nvidia/nemotron-3-ultra-550b-a55b-20260604",
                                     "display_name": "Nemotron 3 Ultra", "agentic_index": 20.1,
                                     "coding_index": 49.3, "intelligence_index": None}], "2026-10-01T12:00:40Z"),
        "coding": resp("coding", [{"model_permaslug": "nvidia/nemotron-3-ultra-550b-a55b-20260604",
                                   "agentic_index": None, "coding_index": 49.3, "intelligence_index": 22.9},
                                  {"model_permaslug": "x/empty", "agentic_index": None,
                                   "coding_index": None, "intelligence_index": None}], "2026-09-30T08:00:00Z"),
        "intelligence": resp("intelligence", [], "2026-10-01T12:00:41Z"),
    }
    rows, as_of = qib.parse_aa(docs)
    assert as_of == "2026-10-01"
    assert len(rows) == 1, "a model with no figure at all is not a row"
    assert rows[0]["intelligence"] == 22.9 and rows[0]["coding"] == 49.3 and rows[0]["agentic"] == 20.1


def test_a_source_with_no_key_fails_without_leaking_anything(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    qib = load(tmp_path)
    spec = qib.SOURCES["artificial-analysis"]
    try:
        qib.fetch_source(spec)
    except RuntimeError as e:
        assert "OPENROUTER_API_KEY" in str(e)
    else:
        raise AssertionError("a fetch without a key must raise, not return an empty copy")


def test_the_key_is_sent_as_a_header_and_is_not_in_the_cached_copy_or_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", SECRET)
    qib = load(tmp_path)
    seen = []

    def fake(url, timeout=90, headers=None):
        seen.append((url, dict(headers or {})))
        task = url.split("task_type=")[1].split("&")[0]
        doc = {"data": [{"model_permaslug": "a/b-1", "intelligence_index": 10.0, "coding_index": None,
                         "agentic_index": None}], "meta": {"as_of": "2026-10-01T00:00:00Z"}}
        return json.dumps(doc).encode(), None
    qib.fetch_raw = fake
    monkeypatch.setattr(qib.time, "sleep", lambda s: None)
    data, meta = qib.load_source("artificial-analysis", qib.SOURCES["artificial-analysis"])
    assert [u.split("task_type=")[1].split("&")[0] for u, _ in seen] == ["agentic", "coding", "intelligence"]
    assert all(h.get("Authorization") == "Bearer " + SECRET for _, h in seen)
    assert all(u.startswith("https://openrouter.ai/api/v1/benchmarks?source=artificial-analysis") and
               "max_results=100" in u for u, _ in seen)
    assert meta["status"] == "fetched" and meta["source_date"] == "2026-10-01"
    assert SECRET not in open(os.path.join(qib.RATINGS, "artificial-analysis.json")).read()

    def boom(url, timeout=90, headers=None):
        raise OSError("HTTP Error 429")
    qib.fetch_raw = boom
    data2, meta2 = qib.load_source("artificial-analysis", qib.SOURCES["artificial-analysis"], refetch=True)
    assert meta2["status"].startswith("kept previous copy") and SECRET not in json.dumps(meta2)
    assert data2 == data, "a failed fetch keeps the last good copy"


# -- the scale ------------------------------------------------------------------------------------------

def test_an_aa_only_row_lands_on_the_fitted_line_and_carries_source_and_date(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(qib, extra_aa=[aa("nvidia/nemotron-3-ultra-550b-a55b-20260604", 22.8, 49.3, 20.1)])
    unplaced = qib.merge_aa(built, names, rows, [], "2026-10-01")
    assert unplaced == []
    row = built["nemotron3ultra550ba55b20260604"]
    assert row["source"] == "artificial-analysis" and row["updated"] == "2026-10-01"
    assert row["overall"] == fitted("intelligence", 22.8)
    assert row["coding"] == fitted("coding", 49.3) and row["agentic"] == fitted("agentic", 20.1)
    assert row["aa"]["intelligence"] == 22.8 and row["aa"]["as_of"] == "2026-10-01"
    assert row["sources"] == ["artificial-analysis@2026-10-01"]


def test_a_shared_model_is_the_mean_and_an_imputed_figure_is_replaced(tmp_path):
    qib = load(tmp_path)
    # two models at the same AA figures, BenchLM 10 above and 10 below the line: the fit stays on the line
    # and the blended figure of each is the line's value 5 away from where BenchLM had it
    big = benchlm_row(qib, overall=line("intelligence", 20) + 10, coding=line("coding", 40) + 10,
                      agentic=line("agentic", 15) + 10, imputed=["agentic"])
    small = benchlm_row(qib, overall=line("intelligence", 20) - 10, coding=line("coding", 40) - 10,
                        agentic=line("agentic", 15))
    built, names, rows = world(
        qib, extra_built={"glm-9-big": big, "glm-9-small": small},
        extra_aa=[aa("z-ai/glm-9-big-20260816", 20.0, 40.0, 15.0),
                  aa("z-ai/glm-9-small-20260816", 20.0, 40.0, 15.0)])
    qib.merge_aa(built, names, rows, [], "2026-10-01")
    row = built["glm9big"]
    assert row["overall"] == pytest.approx(line("intelligence", 20) + 5, abs=0.06)
    assert row["coding"] == pytest.approx(line("coding", 40) + 5, abs=0.06)
    assert built["glm9small"]["overall"] == pytest.approx(line("intelligence", 20) - 5, abs=0.06)
    assert row["agentic"] == fitted("agentic", 15.0), "an imputed BenchLM figure gives way to the measured one"
    assert "imputed" not in row
    assert "artificial-analysis@2026-10-01" in row["sources"] and row["aa"]["slug"].startswith("z-ai/glm-9-big")


def test_too_few_shared_models_means_no_mapping_and_everything_is_listed(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(qib, fillers=4, extra_aa=[aa("nvidia/nemotron-3-ultra-550b-a55b-20260604", 22.9)])
    before = json.dumps(built, sort_keys=True)
    unplaced = qib.merge_aa(built, names, rows, [], "2026-10-01")
    assert json.dumps(built, sort_keys=True) == before, "no unfitted number is mixed into the index"
    assert len(unplaced) == len(rows) and all(u["why"] for u in unplaced)


# -- never across a variant or a size -------------------------------------------------------------------

def test_super_ultra_nano_are_three_models(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(
        qib, extra_built={"nemotron-3-super": benchlm_row(qib, overall=line("intelligence", 12.8),
                                                          coding=line("coding", 37.7),
                                                          agentic=line("agentic", 14.0))},
        extra_aa=[aa("nvidia/nemotron-3-super-120b-a12b-20230311", 12.8, 37.7, 14.0),
                  aa("nvidia/nemotron-3-ultra-550b-a55b-20260604", 22.8, 49.3, 20.1),
                  aa("nvidia/nemotron-3-nano-30b-a3b", 14.0, None, 12.0)])
    qib.merge_aa(built, names, rows, [], "2026-10-01")
    sup, ult, nano = (match(qib, built, names, i) for i in
                      ("nemotron-3-super", "nemotron-3-ultra", "nemotron-3-nano"))
    assert sup and ult and nano and len({sup[0], ult[0], nano[0]}) == 3
    assert built[sup[0]]["aa"]["slug"].startswith("nvidia/nemotron-3-super")
    assert built[ult[0]]["aa"]["slug"].startswith("nvidia/nemotron-3-ultra")
    assert built[ult[0]]["overall"] == fitted("intelligence", 22.8)
    assert built[sup[0]]["overall"] == fitted("intelligence", 12.8)
    assert built[nano[0]]["overall"] == fitted("intelligence", 14.0)
    # the long ids the providers use reach the same rows
    assert match(qib, built, names, "nvidia/nemotron-3-super-120b-a12b:free")[0] == sup[0]
    assert match(qib, built, names, "nemotron-3-ultra-550b-a55b")[0] == ult[0]


def test_flash_lite_does_not_inherit_flash_and_20b_is_not_120b(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(
        qib,
        extra_built={"gemini-3.5-flash": benchlm_row(qib, overall=70.0, coding=70.0, agentic=70.0),
                     "gpt-oss-120b": benchlm_row(qib, overall=56.0, coding=50.0, agentic=20.0)},
        extra_aa=[aa("google/gemini-3.5-flash-lite-20260721", 22.2, 49.3, 14.3),
                  aa("openai/gpt-oss-20b", 11.0, None, 12.0)])
    qib.merge_aa(built, names, rows, [], "2026-10-01")
    assert "aa" not in built["gemini3.5flash"] and built["gemini3.5flash"]["overall"] == 70.0
    assert "aa" not in built["gptoss120b"] and built["gptoss120b"]["overall"] == 56.0
    lite = match(qib, built, names, "gemini-3.5-flash-lite")
    small = match(qib, built, names, "gpt-oss-20b")
    assert lite[0] != "gemini3.5flash" and built[lite[0]]["overall"] == fitted("intelligence", 22.2)
    assert small[0] != "gptoss120b" and built[small[0]]["overall"] == fitted("intelligence", 11.0)
    assert match(qib, built, names, "gemini-3.5-flash")[0] == "gemini3.5flash"
    assert match(qib, built, names, "gpt-oss-120b")[0] == "gptoss120b"


def test_the_variant_check_refuses_what_the_matcher_would_have_allowed(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(qib, extra_built={"foo-9-flash": benchlm_row(qib, overall=50.0)})
    e = qib.aa_entries([aa("acme/foo-9-flash-lite-20260101", 10.0)])[0]
    assert not qib.same_variant(e, "foo9flash", {"foo9flash": ["foo-9-flash"]})
    e2 = qib.aa_entries([aa("acme/foo-9-120b-20260101", 10.0)])[0]
    assert not qib.same_variant(e2, "foo920b", {"foo920b": ["foo-9-20b"]})
    assert qib.same_variant(e2, "foo9", {"foo9": ["foo-9"]}), "a key with no size may take a sized name"


# -- snapshots and aliases ------------------------------------------------------------------------------

def test_the_bare_name_is_the_newest_dated_snapshot_and_each_snapshot_keeps_its_own(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(
        qib, extra_aa=[aa("deepseek/deepseek-v4-flash-20260423", 24.4, 56.2, 26.3),
                       aa("deepseek/deepseek-v4-flash-20260731", 34.3, 69.1, 41.0),
                       aa("mistralai/mistral-small", None, 26.3, 1.2),
                       aa("mistralai/mistral-small-2603", 11.3, 26.6, 0.8)])
    qib.merge_aa(built, names, rows, [], "2026-10-01")
    bare = match(qib, built, names, "deepseek-v4-flash")
    assert built[bare[0]]["aa"]["intelligence"] == 34.3
    assert built[match(qib, built, names, "deepseek-v4-flash-20260423")[0]]["aa"]["intelligence"] == 24.4
    # an undated name owns the bare name; the snapshot next to it does not take it
    assert built[match(qib, built, names, "mistral-small")[0]]["aa"]["coding"] == 26.3


def test_a_moe_size_tail_gives_a_bare_alias_only_when_nothing_else_starts_with_it(tmp_path):
    qib = load(tmp_path)
    ents = qib.aa_entries([aa("qwen/qwen3.6-27b-20260422", 21.4), aa("qwen/qwen3.6-35b-a3b-20260415", 18.2),
                           aa("nvidia/nemotron-3-super-120b-a12b-20230311", 12.8)])
    by = {e["slug"]: e for e in ents}
    assert by["qwen/qwen3.6-35b-a3b-20260415"]["alias"] is None
    assert by["nvidia/nemotron-3-super-120b-a12b-20230311"]["alias"] == "nemotron-3-super"


def test_the_index_builder_names_the_sources_it_needs():
    """The task's sanity list lives in the live check, not here; this only guards the wiring."""
    qib_path = os.path.join(LITELLM, "quality-index-build")
    text = open(qib_path, encoding="utf-8").read()
    assert "source=artificial-analysis" in text and "Source: Artificial Analysis" in text


def test_a_figure_below_everything_the_fit_has_seen_is_not_extrapolated_upward(tmp_path):
    qib = load(tmp_path)
    built, names, rows = world(qib, extra_aa=[aa("mistralai/ministral-3b-2512", 5.0, None, None),
                                              aa("acme/at-the-edge-1", 10.0)])
    qib.merge_aa(built, names, rows, [], "2026-10-01")
    edge = built[qib.norm("at-the-edge-1")]["overall"]
    tiny = built[qib.norm("ministral-3b-2512")]["overall"]
    assert edge == fitted("intelligence", 10.0), "the lowest shared figure is still on the line"
    assert tiny == pytest.approx(line("intelligence", 10.0) * 5.0 / 10.0, abs=0.06)
    assert tiny < line("intelligence", 5.0), "the plain line would have given a 3B model %.1f" % line("intelligence", 5.0)
