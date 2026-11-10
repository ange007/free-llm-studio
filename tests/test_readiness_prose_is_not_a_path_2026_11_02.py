"""rig-tasks-2026-11-02-the-readiness-check-reads-prose-as-a-missing-path: a token is a path only when it looks like one.

Measured 2026-11-02, making 45 not-ready drafts ready through the panel's edit door: 30 `evidence_missing`/`other_repo` findings were prose the check read as
a path. The strings below are the ones met that day. `rigcore.common.taskready` judges a slash-joined token a path when it has a file extension, is a
trailing-slash folder, goes up or is absolute, or (no extension) is in the tree as written or with a source extension; an elided `.../x/` is not a path and
a path inside a quoted error line is the tool's words. A real missing file and another project's file cited as a path are still named.
"""
import conftest  # noqa: F401

import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as ready

CHECK = "the check is tests/test_x.py::test_it"


def _put(root, *rels):
    for rel in rels:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")


def _codes(root, evidence, acceptance=CHECK):
    fields = [("id", "demo-1-t"), ("project", "demo"), ("severity", "minor"), ("evidence", list(evidence)), ("acceptance", acceptance)]
    text = taskfile.render_task(fields, "# T\n\nDo it.\n")
    found = ready.check_ready(str(root), taskfile.parse(text)[0], taskfile.split(text)[1], split_above_h=6)
    return [(item["code"], item["detail"].get("path", "")) for item in found]


def _tree(tmp_path):
    root = tmp_path / "demo"
    _put(root, "app/Http/Kernel.php", "base-state/acl/ability.ts", "libs/keep.txt", "docs/research/shots/after/a.png", "src/real.py")
    return root


# ------------------------------------------------------------------------------------------------ prose that is not a path

def test_words_joined_by_a_slash_in_a_sentence_are_not_a_missing_path(tmp_path):
    root = _tree(tmp_path)
    assert _codes(root, ["the job failed inside the app/queue containers, where no Reverb listens"]) == []
    assert _codes(root, ["and/or the hot/cold split is described in prose"]) == []


def test_a_module_named_without_its_extension_resolves_with_a_source_extension(tmp_path):
    root = _tree(tmp_path)
    assert _codes(root, ["ability (base-state/acl/ability) is a process-wide singleton"]) == []


def test_an_elided_path_is_not_a_path(tmp_path):
    root = _tree(tmp_path)
    assert _codes(root, ["screenshots in docs/research/shots/ (before) and .../after/ (after the rebuild)"]) == []


def test_a_library_named_in_a_sentence_is_neither_missing_nor_another_project(tmp_path):
    root = _tree(tmp_path)
    assert _codes(root, ["[project libs/@foundation] the shared tab bar component uses the key"]) == []
    assert _codes(root, ["the Node half lives in one shared place (libs/@foundation, its ssr service)"]) == []


def test_a_path_inside_a_quoted_error_line_is_the_tools_words(tmp_path):
    root = _tree(tmp_path)
    error = ("run of `npm test`: app-widgets never load: 'Failed to resolve import \"lodash\" from "
             "\"../../../components/vue-edit-form-inputs/src/core/FormStore.ts\"'")
    assert _codes(root, [error]) == []


# ------------------------------------------------------------------------------------------------ what is still named

def test_a_real_missing_file_with_an_extension_is_still_named(tmp_path):
    root = _tree(tmp_path)
    assert _codes(root, ["src/real.py:3 holds it", "app/queue/Worker.php:9 and base-state/acl/gone.ts:2"]) == [
        ("evidence_missing", "app/queue/Worker.php"), ("evidence_missing", "base-state/acl/gone.ts")]
    assert _codes(root, ["see docs/research/shots/nothing/"]) == [("evidence_missing", "docs/research/shots/nothing/")]


def test_a_missing_path_next_to_a_quoted_error_or_an_apostrophe_is_still_named(tmp_path):
    root = _tree(tmp_path)
    assert _codes(root, ["src/gone.py:3 fails: 'Error: cannot open src/also_gone.py'"]) == [("evidence_missing", "src/gone.py")]
    assert _codes(root, ["kontrl's src/gone.py:3 and kontrl's error handler"]) == [("evidence_missing", "src/gone.py")]


def test_another_projects_file_cited_as_a_path_is_still_other_repo(tmp_path):
    root = _tree(tmp_path)
    _put(tmp_path, "other/app/x.php")
    (tmp_path / "other" / ".git").mkdir()
    assert _codes(root, ["other/app/x.php:3 builds the query"]) == [("other_repo", "other/app/x.php")]
    assert _codes(root, ["[project kontrl] app/Http/Foo.php:12 does it"]) == [("other_repo", "app/Http/Foo.php")]
    assert _codes(root, ["../kontrl/app/x.php does it"]) == [("other_repo", "../kontrl/app/x.php")]
