"""rig-review-2026-11-10-reviewer-rating-keeps-versions-apart: the reviewer's rating lookup (`rigcore.review.independence._entry`) finds a model by its exact key or by a
name the index's own entry carries (`names`, written by core `rating_match`), and never by a spelling with its dots dropped: `x-2.5` is not `x25` (docs/OPERATOR.md, "a model's
rating is found by name through ONE matcher"). The dot-less fallbacks in `_entry` and `named_keys` were a second matcher."""
import conftest  # noqa: F401  - puts the rigcore package on the path

import rigcore.review.independence as ind

INDEX = {
    "x25": {"agentic": 40.0, "overall": 40.0},
    "kimik3": {"agentic": 80.0},
    "mistrallarge4": {"agentic": 61.0, "names": ["mistral-large-4-0", "mistral-large-4.1"]},
}


def test_a_version_with_a_dot_never_meets_the_key_without_it():
    assert ind.rating_of("vendor/x-2.5", INDEX) is None, "x-2.5 must not read the rating of x25"
    assert ind._entry("vendor/x-2.5", INDEX)[1] is None
    assert ind.rating_of("vendor/x-25", INDEX) == 40.0, "the exact key still matches"


def test_a_name_the_index_entry_carries_is_its_key_and_only_as_written():
    assert ind.rating_of("vendor/mistral-large-4-0", INDEX) == 61.0
    assert ind.rating_of("vendor/mistral-large-4.1", INDEX) == 61.0, "the entry's own name, dots as written"
    assert ind.rating_of("vendor/mistral-large-41", INDEX) is None, "the same name with its dot dropped is another model"


def test_named_keys_holds_each_name_once_as_written():
    keys = ind.named_keys({"a1": {"names": ["m-1.5"]}, "b1": {"names": ["m-2.5"]}})
    assert keys == {"m1.5": "a1", "m2.5": "b1"}, keys
    assert "m15" not in keys and "m25" not in keys


def test_exact_keys_and_dotted_index_keys_still_match():
    assert ind.rating_of("nvidia_nim/moonshotai/kimi-k3", INDEX) == 80.0
    assert ind.rating_of("z-ai/glm-5.3", {"glm5.3": {"agentic": 77.5}}) == 77.5
