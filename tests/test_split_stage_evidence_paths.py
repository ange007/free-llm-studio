"""A split stage is dispatched: the overlap check reads its `files:`, and a stage with none inherits its parent's paths.

pie-js-25-...-s1-fix-a11y-spec-failures was refused at preflight - "names no evidence file path - an unknown overlap
counts as one" - because the reader looked only at `evidence:` and the title, and a generated stage has `files:`
and `parent:` instead. One reader (`taskfile.evidence_paths`) serves review-server and rig-autodispatch.
"""
import rigcore.common.taskfile as taskfile

STAGE = """---
id: big-s1-fix
project: demo
parent: big
files: packages/el/e2e/a11y.spec.ts, packages/el/e2e/__tests__/a11y-fixes.spec.ts
check: npx vitest run
generated_by: split
---

# big stage 1 - fix
"""
PARENT = "---\nid: big\nproject: demo\nevidence:\n  - \"26 failures in `packages/el/e2e/` and `docs/x.md`\"\n---\n\n# big\n"
BARE = "---\nid: big-s2-tests\nproject: demo\nparent: big\ngenerated_by: split\n---\n\n# big stage 2\n"


def _tasks(tmp_path, **files):
    for name, text in files.items():
        (tmp_path / (name + ".md")).write_text(text, encoding="utf-8")
    return str(tmp_path)


def test_a_stage_names_its_own_files(tmp_path):
    d = _tasks(tmp_path, **{"big-s1-fix": STAGE, "big": PARENT})
    assert taskfile.evidence_paths(d, "big-s1-fix") == [
        "packages/el/e2e/a11y.spec.ts", "packages/el/e2e/__tests__/a11y-fixes.spec.ts"]


def test_a_stage_without_files_inherits_the_parents_evidence(tmp_path):
    d = _tasks(tmp_path, **{"big-s2-tests": BARE, "big": PARENT})
    assert taskfile.evidence_paths(d, "big-s2-tests") == ["packages/el/e2e/", "docs/x.md"]


def test_nothing_anywhere_stays_unknown(tmp_path):
    d = _tasks(tmp_path, **{"big-s2-tests": BARE, "big": "---\nid: big\n---\n\n# big\n"})
    assert taskfile.evidence_paths(d, "big-s2-tests") == []
    assert taskfile.evidence_paths(d, "missing") == []


def test_a_parent_loop_does_not_recurse_forever(tmp_path):
    d = _tasks(tmp_path, a="---\nid: a\nparent: b\n---\n# a\n", b="---\nid: b\nparent: a\n---\n# b\n")
    assert taskfile.evidence_paths(d, "a") == []


def _own_evidence(tmp_path, evidence, title="# t"):
    return _tasks(tmp_path, t="---\nid: t\nproject: demo\nevidence:\n  - \"%s\"\n---\n\n%s\n" % (evidence, title))


def test_plain_path_with_line_in_evidence_is_named(tmp_path):
    d = _own_evidence(tmp_path, "src/a/b.ts:24-26 sets x")
    assert taskfile.evidence_paths(d, "t") == ["src/a/b.ts"]


def test_prose_that_looks_like_a_path_is_not_named(tmp_path):
    for text in ("0.5 of 3/4", "see https://example.com/a/b.html for it", "and/or so", "model openai/Qwen3.8-27B answers"):
        assert taskfile.evidence_paths(_own_evidence(tmp_path, text), "t") == [], text


def test_a_backticked_path_still_counts(tmp_path):
    d = _own_evidence(tmp_path, "`src/a/b.ts` and plain src/c/d.vue:3")
    assert taskfile.evidence_paths(d, "t") == ["src/a/b.ts", "src/c/d.vue"]
