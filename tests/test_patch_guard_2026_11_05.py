"""a44acf35 (efi-a11y-combobox-label-and-focus-s4), commit 020ac136, 2026-11-05: the rig applied a reviewer's find/replace that fitted the text (`git apply
--check`) and left a second `:aria-hidden` on one tag and `v-show="open || true"`. The commit the rig makes of a patch is now checked like a room's commit
(`review.patchguard`: duplicate attributes, `validate_code` on the touched files) and taken back when it breaks what the reviewed head did not."""
import conftest  # noqa: F401

from test_review_fixes_applied_by_project_2026_11_02 import BOTH, FOUND, NOTE, NICER, PATCH, _land, _rebind, _row, _stub

GOOD = '<div :aria-hidden="a" role="x" class="a" :class="b">\n  <input\n    id="i" />\n</div>'
BAD = '<div :aria-hidden="a" :aria-hidden="b" v-show="open || true">'


def test_a_tag_with_one_attribute_twice_is_found_and_class_or_style_are_not():
    import rigcore.review.patchguard as g
    assert g.duplicate_attributes(BAD) == ["<div> aria-hidden"]
    assert g.duplicate_attributes(GOOD) == []
    assert g.duplicate_attributes('<p aria-hidden="true" :aria-hidden="x">') == ["<p> aria-hidden"], "a static and a bound one are the same attribute"
    assert g.duplicate_attributes('<p\n  id="a"\n  id="b">') == ["<p> id"], "the tag may span lines"
    assert g.duplicate_attributes('if (a < b && c > d) {}  <3') == [], "not a tag"


def test_only_duplicates_the_head_before_did_not_have_count():
    import rigcore.review.patchguard as g
    assert g.new_duplicates({"a.vue": BAD}, {"a.vue": BAD}) == []
    assert g.new_duplicates({"a.vue": GOOD}, {"a.vue": BAD}) == ["a.vue: <div> aria-hidden"]
    assert g.new_duplicates({}, {"a.ts": BAD, "b.vue": None}) == [], "a script file and an unreadable one are not a template"


def _guarded(bridge, monkeypatch, after, red, seen):
    import rigcore.review.patchapply as pa
    import rigcore.review.patchguard as g
    _stub(bridge, monkeypatch, BOTH, seen)
    monkeypatch.setattr(pa, "read_files", lambda root, head, paths: {p: GOOD if head == "bbbbbbb2" else after for p in paths})
    monkeypatch.setattr(g, "red_lines", lambda project, key, paths: red)
    import rigcore.canvas as canvas
    first = canvas.oh_post

    def post(path, body, **kw):
        if "taken_back" in str(body.get("command")):
            seen.setdefault("reset", []).append(body["command"])
            return {"stdout": "RIG_PATCH:taken_back"}
        return first(path, body, **kw)
    monkeypatch.setattr(canvas, "oh_post", post)


def test_a_patch_that_makes_a_duplicate_attribute_is_taken_back_and_the_finding_goes_to_the_author(bridge, monkeypatch):
    _rebind()
    seen = {}
    _guarded(bridge, monkeypatch, BAD, [], seen)
    import rigcore.review.static as static
    from test_review_fixes_applied_by_project_2026_11_02 import DIFF
    monkeypatch.setattr(static, "_branch_diff_and_files", lambda cid, project, branch, cap_chars=0, since=None, info=None: (DIFF.replace("a.py", "a.vue"), []))
    bridge.module.save_goal("pg1", _row(round_snapshots=[{"round": 0, "head": "bbbbbbb2", "worse": False, "failed": 0, "files": ["app/a.vue"]}]))
    vue = [p.replace("app/a.py", "app/a.vue") for p in (PATCH, NICER)]
    got = _land(bridge, "pg1", bridge.module.VERDICT_CHANGES, [dict(FOUND, where="app/a.vue:2", patch=vue[0]), dict(NOTE, where="app/a.vue:3", severity="minor", patch=vue[1])])
    row = bridge.module.recall_goal("pg1")
    assert got == bridge.module.VERDICT_CHANGES
    (reset,) = seen["reset"]
    assert "bbbbbbb2" in reset and "c0ffee1234" in reset, "the branch goes back to the reviewed head, only if it still stands on the rig's commit"
    log = row["review_patch_log"][-1]
    assert log["state"] == "dropped" and "duplicate attribute" in log["why"] and log["commit"] == ""
    assert not row["review_findings"][0].get("applied") and "sent" in seen, "the finding is not applied: the author's round gets it"
    assert not row["review_improvements"][0].get("applied")
    assert "duplicate attribute" in seen["notes"][-1]


def test_a_patch_that_turns_the_validate_red_is_taken_back(bridge, monkeypatch):
    _rebind()
    seen = {}
    _guarded(bridge, monkeypatch, GOOD, ["FAIL app/a.vue:3:1: TS1005 ';' expected"], seen)
    bridge.module.save_goal("pg2", _row())
    _land(bridge, "pg2", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH), dict(NOTE, severity="minor", patch=NICER)])
    log = bridge.module.recall_goal("pg2")["review_patch_log"][-1]
    assert log["state"] == "dropped" and "validate: FAIL app/a.vue" in log["why"] and seen["reset"]


def test_a_clean_patch_stays_and_a_checker_that_says_nothing_does_not_drop_it(bridge, monkeypatch):
    _rebind()
    seen = {}
    _guarded(bridge, monkeypatch, GOOD, [], seen)
    bridge.module.save_goal("pg3", _row())
    _land(bridge, "pg3", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH), dict(NOTE, severity="minor", patch=NICER)])
    row = bridge.module.recall_goal("pg3")
    assert row["review_findings"][0]["applied"] == "c0ffee1234" and "reset" not in seen and row["review_patch_log"][-1]["state"] == "done"


def test_a_reset_that_did_not_happen_keeps_the_commit(bridge, monkeypatch):
    import rigcore.canvas as canvas
    _rebind()
    seen = {}
    _guarded(bridge, monkeypatch, BAD, [], seen)
    first = canvas.oh_post
    monkeypatch.setattr(canvas, "oh_post", lambda path, body, **kw: {"stdout": "RIG_PATCH:kept"} if "taken_back" in str(body.get("command")) else first(path, body, **kw))
    bridge.module.save_goal("pg4", _row())
    _land(bridge, "pg4", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH), dict(NOTE, severity="minor", patch=NICER)])
    assert bridge.module.recall_goal("pg4")["review_findings"][0]["applied"] == "c0ffee1234"
