"""`rigcore.panel.modelident`: which catalogue rows are ONE model, over plain dicts.

The rule is the planner's own, read from what it stamps: `matched_by` names the index key a row answers to, and the index says which keys are
one model in several precisions (the same non-empty `family_key`, names that differ only by a tail of `QUANT_VARIANT_SUFFIXES`). Held here:
every form of `matched_by` the core writes names its key; the suffix list is the core's (it is copied, the panel host carries no gateway module);
quantization variants merge and a different family or a different size does not; a row with no key meets the rated rows through its normalized id;
nothing is a model or provider name (the fixtures invent them).
"""
import ast
import os

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import modelident as mi

SETTINGS = os.path.join(conftest.REPO_ROOT, "core", "litellm", "modelplan", "settings.py")


def _core_suffixes():
    with open(SETTINGS, encoding="utf-8") as fh:
        for node in ast.parse(fh.read()).body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "QUANT_VARIANT_SUFFIXES" for t in node.targets):
                return ast.literal_eval(node.value)
    raise AssertionError("the core no longer has QUANT_VARIANT_SUFFIXES")


def test_the_suffix_list_is_the_cores_own():
    assert tuple(mi.QUANT_VARIANT_SUFFIXES) == tuple(_core_suffixes()), "the planner learned a precision the panel does not know (or the reverse)"


def test_every_form_of_matched_by_the_core_writes_names_its_key():
    forms = {
        "id=kimi26": ("kimi26", "key"),
        "openrouter:hugging_face_id=qwen3.827b": ("qwen3.827b", "key"),
        "id~nemotron3ultra+550b-a55b": ("nemotron3ultra", "key"),
        "openrouter:id~gptoss+120b": ("gptoss", "key"),
        "id:gpt-4o~gpt-4o": ("gpt-4o", "family"),
        "model-plan near key kimik2.7code": ("kimik2.7code", "key"),
        "model-plan quantization-variants: base beam1.0501ba23b": ("beam1.0501ba23b", "key"),
        "model-plan quantization-variants: lowest of beam1.0501ba23bfp8, beam1.0501ba23bnvfp4": ("beam1.0501ba23bfp8", "variants"),
        "id=gemini3.5flash (moving alias)": ("gemini3.5flash", "key"),
        "": (None, None),
        None: (None, None),
        "something nobody wrote": (None, None),
    }
    for text, want in forms.items():
        assert mi.index_key(text) == want, text


def test_one_model_in_several_precisions_is_one_identity_and_a_different_size_or_family_is_not():
    index = {
        "zed": {"overall": 70, "family_key": "fam-z"}, "zed-fp8": {"overall": 69, "family_key": "fam-z"}, "zed-nvfp4": {"overall": 68, "family_key": "fam-z"},
        "yak-8b": {"overall": 50, "family_key": "fam-y"}, "yak-70b": {"overall": 60, "family_key": "fam-y"},
        "wolf": {"overall": 40, "family_key": "fam-w1"}, "wolf-fp8": {"overall": 39, "family_key": "fam-w2"},
        "lone-fp8": {"overall": 30, "family_key": "fam-l"}, "bare": {"overall": 20}, "bare-fp8": {"overall": 19},
        "flat-number": 55,
    }
    got = mi.variant_stems(index)
    assert got == {"zed": "zed", "zedfp8": "zed", "zednvfp4": "zed"}, "one family, names that differ only by a precision tail"
    assert "yak8b" not in got and "yak70b" not in got, "one family at two sizes is two models"
    assert "wolf" not in got and "wolffp8" not in got, "the same stem in two families is not known to be one model"
    assert "lonefp8" not in got, "a precision tail with no sibling is just a name"
    assert "bare" not in got and "barefp8" not in got, "no family_key at all: not known to be one model"
    assert mi.variant_stems(None) == {} and mi.variant_stems([]) == {}
    variants = mi.variant_stems(index)
    ident = lambda by, mid="x/y": mi.identity({"matched_by": by}, mid, variants)["k"]            # noqa: E731
    assert ident("id=zed") == ident("id=zed-fp8") == ident("id=zed-nvfp4") == "zed"
    assert ident("model-plan quantization-variants: base zed") == "zed"
    assert ident("model-plan quantization-variants: lowest of zed-fp8, zed-nvfp4") == "zed"
    assert ident("id=yak-8b") == "yak8b" and ident("id=yak-70b") == "yak70b"
    assert ident("id=lone-fp8") == "lonefp8"
    assert mi.identity({"matched_by": "model-plan quantization-variants: lowest of lone-fp8, lone-nvfp4"}, "m", {})["k"] == "lone", \
        "the planner already said they are variants: with no index at hand the tail still comes off"


def test_rows_with_no_key_meet_the_rated_rows_through_their_normalized_id():
    variants = {}
    keyed = mi.identity({"matched_by": "id=step5preview", "matched_as": "exact"}, "vendor-a/step-5-preview", variants)
    assert keyed == {"k": "step5preview", "keyed": True, "key": "step5preview", "kind": "key", "as": "exact"}
    for mid in ("step-5-preview:free", "vendor-b/Step-5-Preview-free", "~vendor-c/step-5-preview-20261001", "step-5-preview-2026-10-01", "STEP-5-PREVIEW"):
        one = mi.identity(None, mid, variants)
        assert one["k"] == "step5preview" and one["keyed"] is False and one["key"] is None, mid
    assert mi.identity({}, "vendor/other-thing", variants)["k"] == "otherthing"
    assert mi.identity({"matched_by": "id=x", "matched_as": "family"}, "m", {})["as"] == "family"
    assert mi.identity(None, "", {})["k"] == "", "an empty id is never an error"


def test_a_model_id_is_normalized_the_way_the_page_names_it():
    assert mi.normalized("Vendor/Some-Model:free") == "some-model"
    assert mi.normalized("some-model-free") == "some-model"
    assert mi.normalized("~vendor/some-model-latest") == "some-model-latest", "a moving alias is not a date and not a tag"
    assert mi.normalized("m-0813") == "m" and mi.normalized("m-0813", dates=False) == "m-0813"
    assert mi.normalized("m-20260731-free") == "m", "a tail and a date come off in either order"
    assert mi.normalized("m-2026-07-31") == "m" and mi.normalized("m-07-2026") == "m"
    assert mi.normalized("gpt-4o") == "gpt-4o" and mi.normalized("llama-3.1-8b-instruct") == "llama-3.1-8b-instruct"
    assert mi.normalized(None) == "" and mi.normalized("-free") == "-free", "nothing left of a name: it stays as it was"


def test_the_canonical_name_is_the_commonest_spelling_then_the_shortest():
    assert mi.display_name(["a/model-x", "model-x:free", "b/Model-X-free", "model-x-fp8"], keyed=False) == "model-x"
    assert mi.display_name(["a/model-x-0813", "model-x-0813", "model-x"], keyed=True) == "model-x-0813", "the planner's key names the snapshot: the date stays"
    assert mi.display_name(["a/model-x-0813", "model-x"], keyed=False) == "model-x", "no key: the date is noise"
    assert mi.display_name(["a/long-name", "b/lo"], keyed=False) == "lo", "equals: the shorter"
    assert mi.display_name([], keyed=False) == ""
