"""rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is.

Three reviewer texts gave three rules for a finding and the code applied a fourth: the agent brief said findings
outside the diff "are discarded" (the code keeps a broken caller since 1191b2a), its format line used the field
separator `|` as "or" (a literal copy parsed as `where="major"`), the tool allowed `minor` and a bare file, the
static prompt allowed `minor|nit`; and the arbiter quoted findings back, matched by loose text.

Now one rule (`review.brief.FINDING_RULE`) is stated by the agent brief, the static prompt and the v2 tool;
the brief's own example parses to a path:line; the arbiter rules by finding id.
"""
import json
import re

import conftest  # noqa: F401  (puts the checkout's rigcore first on sys.path)

import rigcore.review.brief as brief


def test_the_three_reviewer_texts_state_one_rule(bridge):
    m = bridge.module
    import rigcore.review.static as static
    agent = brief.build("main", "task/x", ["vicus"], "the page shows the price", "the suite is green.")
    assert brief.FINDING_RULE in agent and brief.FINDING_RULE in static.STATIC_REVIEW_SYSTEM
    for text in (agent, static.STATIC_REVIEW_SYSTEM):
        assert "blocker or major" in text and "path:line" in text and "At most 5" in text
        assert not re.search(r"\bminor\b|\bnit\b", text) and "discarded" not in text
        assert "blocker|major" not in text
    spec = m.REVIEW_TOOL_SPEC
    item = spec["parameters"]["properties"]["findings"]["items"]
    assert spec["name"] == "submit_review_v6" and m.REVIEW_TOOL_NAMES == ("submit_review_v6", "submit_review_v5", "submit_review_v4", "submit_review_v3", "submit_review_v2", "submit_review_v1")
    assert item["properties"]["severity"]["enum"] == ["blocker", "major"]
    assert "path:line" in item["properties"]["where"]["description"] and "where" in item["required"]
    assert "the file alone" not in json.dumps(spec)
    assert "diagnosis" in static.STATIC_REVIEW_SYSTEM


def test_the_briefs_own_example_line_parses_to_a_path_and_line(bridge):
    parse = bridge.module.parse_findings
    (one,) = parse("```findings\n%s\n```" % brief.FINDING_EXAMPLE)
    assert one["severity"] == "major" and one["where"] == "src/cart/total.ts:42"
    # the shape the old format line invited, copied literally
    (two,) = parse("blocker|major | f.ts:3 | the total is wrong -> round it")
    assert two["severity"] == "blocker" and two["where"] == "f.ts:3"


def test_a_v1_a_v2_and_a_v3_verdict_call_are_all_read(bridge):
    m = bridge.module
    for name in ("submit_review_v6", "submit_review_v5", "submit_review_v4", "submit_review_v3", "submit_review_v2", "submit_review_v1"):
        ev = {"kind": "ActionEvent", "tool_name": name,
              "action": {"state": "changes", "findings": [{"severity": "major", "where": "a.ts:3", "what": "x"}]}}
        state, _summary, findings = m.review_tool_call(ev)
        assert state == "changes" and findings[0]["where"] == "a.ts:3"


def test_the_static_reviewer_may_answer_diagnosis(bridge):
    got = bridge.module.parse_static_review('{"verdict": "diagnosis", "findings": []}')
    assert got and got[0] == "diagnosis"


def test_the_arbiter_rules_by_id_and_a_paraphrased_why_still_dismisses_the_right_finding(bridge):
    m = bridge.module
    a = {"severity": "major", "where": "src/a.ts:10", "what": "the discount is ignored"}
    b = {"severity": "major", "where": "src/b.ts:20", "what": "the total is not rounded"}
    prompt = m.build_arbiter_prompt("BUNDLE", [a, b], "fixed both")
    assert "F1 [major] src/a.ts:10 - the discount is ignored" in prompt and "F2 [major] src/b.ts:20" in prompt
    assert '"id": "F1"' in m.ARBITER_SYSTEM and "quote" not in m.ARBITER_SYSTEM
    # the why talks about rounding (b's subject) but names F1: F1 goes, F2 stays
    rulings = m.parse_arbiter_rulings('{"rulings": [{"id": "F1", "upheld": false, "why": "rounding is fine now '
                                      'in src/b.ts:20"}, {"id": "F2", "upheld": true, "why": "still unrounded"}]}')
    assert m.apply_arbiter_rulings([a, b], [a, b], rulings) == [b]
    # a ruling with no known id dismisses nothing
    assert m.apply_arbiter_rulings([a, b], [a, b], [{"finding": "src/a.ts:10", "upheld": False}]) == [a, b]
    labelled = m.label_rulings(rulings, [a, b])
    assert labelled[0]["finding"] == "src/a.ts:10 the discount is ignored"


def test_the_project_brief_line_only_when_the_diff_touches_it():
    plain = brief.build("main", "task/x", ["vicus"], "x", "no run recorded.")
    touched = brief.build("main", "task/x", ["vicus"], "x", "no run recorded.", project_brief=True)
    assert "PROJECT-BRIEF.md" not in plain
    assert touched.endswith(brief.PROJECT_BRIEF_LINE)


def test_done_is_the_check_when_there_is_one_and_big_files_are_read_with_sed():
    text = brief.build("main", "task/x", ["pie-js"], "the event fires", brief.check_result(
        {"check_state": "red"}, "npx vitest run a.test.ts"), check="npx vitest run a.test.ts")
    assert "DONE means: `npx vitest run a.test.ts` passes, and: the event fires" in text
    assert "`npx vitest run a.test.ts` is red." in text
    assert "sed -n 'A,Bp' FILE" in text and "view_range" not in text


def test_verdict_as_text_is_english_and_names_the_v3_tool(bridge):
    m = bridge.module
    assert "submit_review_v6" in m.MSG_EN["verdict_as_text"] and "verdict_as_text" in m.MODEL_KEYS
