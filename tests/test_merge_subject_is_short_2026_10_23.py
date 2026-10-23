"""A merge commit's subject is one short line (the owner's rule, 2026-10-23): at most 72 characters, cut at a word."""
import conftest  # noqa: F401  - puts this checkout's rigcore on the path
import rigcore.merge.policy as policy


def test_a_long_task_name_is_cut_at_a_word_within_the_limit():
    title = "pie-js blank document and size presets with a transparent page, a canvas size dialog and a size pack registry"
    got = policy.readable_subject("3059ae98-aaaa", "task/x-3059ae98", title)
    assert len(got) <= policy.SUBJECT_MAX and title.startswith(got) and not got.endswith((" ", ",")) and " " in got


def test_a_short_name_is_kept_and_one_long_word_is_still_cut():
    assert policy.readable_subject("c", "task/x", "object groups") == "object groups"
    assert len(policy.readable_subject("c", "task/x", "x" * 200)) == policy.SUBJECT_MAX
