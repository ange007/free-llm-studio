"""The splitter works without the owner (2026-10-31).

Measured on CT 109 (journal 2026-10-27..31, gateway spend log): of 42 splitter calls 19 split, 19 were "the lead lane did not answer" and 4
were refused by the rules for their form. Causes and the rules here:

* the head of `lead` (kimi-k3.1-pro) refused EVERY call with HTTP 400 "invalid temperature: only 1 is allowed" - the splitter asked for 0.
  The single completions send no temperature;
* a link that hangs takes its row's whole 300 s, which was the split's whole deadline: each attempt now asks the gateway for a per-link
  timeout of half its wait (`link_timeout`), so a hung link leaves time for the next one;
* an empty answer the token limit cut (the reasoning spent all 12000 tokens, 60-250 s each) was asked again twice on the same lane:
  it is now returned as a cut-off answer at once, and the splitter asks for a shorter plan;
* "one stage is not a split": the task runs whole (`run_whole`, what the card's `whole` door writes), or - for a task whose ladder ended -
  that one stage is its next brief; never a person;
* "steps must be 1-6 short lines": the steps are merged and cut by rule, the full text kept in the stage file;
* a check with a redirect, an output trimmer or `;`, and `grep -q <text> <file>`: rewritten into the runner's form;
* a refusal that is left says what a person must decide.

Tier 1: real git repositories in tmp_path and a fake model or a fake urlopen, no network, no runner.
"""
import pytest
import copy
import importlib
import json
import os

import conftest  # noqa: F401
from test_task_split import BIG, GOOD, PROJECT, _git, _model, _repo, _split, _stage


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)


def _first(**changes):
    plan = copy.deepcopy(GOOD)
    plan["stages"][0].update(changes)
    return plan


def _text(root, task):
    return (root / "docs" / "TASKS" / (task + ".md")).read_text(encoding="utf-8")


def _go(tmp_path, root, complete, task="big-1", **kw):
    return _split().run_split(str(root), PROJECT, task, complete, str(tmp_path / "projects"), date="2026-10-31", **kw)


# ------------------------------------------------------------------------------------------ 1. the lead lane is asked so that it can answer

class _Reply:
    def __init__(self, message, finish="stop"):
        self.body = json.dumps({"choices": [{"message": message, "finish_reason": finish}]}).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def _urlopen(monkeypatch, sp, replies):
    seen = []

    def urlopen(request, timeout=None):
        seen.append({"body": json.loads(request.data.decode("utf-8")), "timeout": timeout})
        return replies.pop(0) if len(replies) > 1 else replies[0]
    monkeypatch.setattr(sp.urllib.request, "urlopen", urlopen)
    return seen


def test_no_temperature_is_sent_and_each_link_gets_half_the_wait(monkeypatch):
    sp = _split()
    seen = _urlopen(monkeypatch, sp, [_Reply({"content": "{}"})])
    assert sp.gateway_complete("http://g", "k", "s", "u") == "{}"
    body = seen[0]["body"]
    assert "temperature" not in body, "kimi-k3.1-pro answers HTTP 400 to temperature 0"
    assert body["timeout"] == sp.link_timeout(seen[0]["timeout"]) == 300 and seen[0]["timeout"] == 600


def test_the_link_timeout_leaves_room_for_a_second_link():
    sp = _split()
    assert sp.link_timeout(300) == 150, "the split's 300 s: a link that hangs 150 s leaves 150 s for the next"
    assert sp.link_timeout(600) == 300 and sp.link_timeout(100) == 60 and sp.link_timeout(40) == 40


def test_an_empty_answer_cut_by_the_token_limit_is_not_asked_again_on_the_same_lane(monkeypatch):
    sp = _split()
    seen = _urlopen(monkeypatch, sp, [_Reply({"content": "", "reasoning_content": "thinking and thinking"}, "length")])
    got = sp.gateway_complete("http://g", "k", "s", "u")
    assert len(seen) == 1, "measured 2026-10-28: three 12000-token asks of 65 s each, the same cut every time"
    assert str(got) == "" and got.finish == "length"
    assert "cut off" in sp.parse_plan(got, got.finish)[1]
    # an empty answer that was NOT cut (a reasoning model's `stop`) is still tried again, as before
    seen = _urlopen(monkeypatch, sp, [_Reply({"content": "", "reasoning_content": "x"}), _Reply({"content": "{}"})])
    assert sp.gateway_complete("http://g", "k", "s", "u") == "{}" and len(seen) == 2


def test_a_cut_off_empty_answer_is_asked_again_shorter(tmp_path):
    sp = _split()
    root = _repo(tmp_path, {"big-1": BIG})
    cut = sp.Answer("")
    cut.finish = "length"
    answers, asked = [cut, "```json\n%s\n```" % json.dumps(GOOD)], []

    def complete(system, user):
        asked.append(user)
        return answers.pop(0)
    res = _go(tmp_path, root, complete)
    assert res["status"] == "split" and len(asked) == 2
    assert "cut off" in asked[1] and "Keep it short" in asked[1]


def test_the_review_and_arbiter_completion_sends_no_temperature_either(monkeypatch):
    _split()
    gw = importlib.import_module("rigcore.gateway")
    sent = []

    class _R:
        ok = True

        def json(self):
            return {"choices": [{"message": {"content": "fine"}}]}

    monkeypatch.setattr(gw._config, "LITELLM_KEY", "k", raising=False)
    monkeypatch.setattr(gw._config, "LITELLM_URL", "http://g", raising=False)
    monkeypatch.setattr(gw, "lane_timeout", lambda lane, base=0: base)
    monkeypatch.setattr(gw.requests, "post", lambda url, headers=None, json=None, timeout=None: sent.append(json) or _R())
    assert gw.gateway_chat_completion("lead", "s", "u") == "fine"
    assert "temperature" not in sent[0]


# ------------------------------------------------------------------------------------------ 2. one stage: run whole, never a person

ONE = {"stages": [_stage("ab-only", ["src/a.ts", "src/b.ts"], ["src/__tests__/ab.test.ts"], "npx vitest run src/__tests__/ab.test.ts")]}


def test_a_one_stage_plan_runs_the_task_whole_and_asks_nobody(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    model = _model(ONE)
    res = _go(tmp_path, root, model, write=True)
    assert res["status"] == "whole" and len(model.calls) == 1, res.get("why")
    text = _text(root, "big-1")
    common_tf = importlib.import_module("rigcore.common.taskfile")
    assert common_tf.owner_runs_whole(text) and "by the splitter" in text
    assert "blocked_on" not in text and "wants a split by a person" not in text
    assert sorted(os.listdir(str(root / "docs" / "TASKS"))) == ["big-1.md"], "no stage file"
    assert _git(root, "status", "--porcelain") == "" and "runs whole" in _git(root, "log", "--format=%s", "-1")
    # and the splitter never cuts or marks it again
    again = _go(tmp_path, root, _model(GOOD), write=True, force=True)
    assert again["status"] == "small" and "run_whole" in again["why"]


def test_a_one_stage_answer_lifts_an_old_person_mark_of_ours(tmp_path):
    marked = BIG.replace("generated_by: test\n", "generated_by: test\nblocked_on: \"wants a split by a person: one stage is not a split\"\n")
    root = _repo(tmp_path, {"big-1": marked})
    res = _go(tmp_path, root, _model(ONE), write=True, force=True)
    assert res["status"] == "whole"
    assert "blocked_on" not in _text(root, "big-1")


STAGE_ID = "big-1-s2-cd-pair"
STAGE_FILE = BIG.replace("id: big-1", "id: " + STAGE_ID)


def test_a_stage_whose_ladder_ended_gets_its_one_stage_as_the_next_brief(tmp_path):
    root = _repo(tmp_path, {STAGE_ID: STAGE_FILE})
    res = _go(tmp_path, root, _model(ONE), task=STAGE_ID, write=True, force=True, ended=True, burned="## What the burned rooms left\n\nbranch x")
    assert res["status"] == "split" and res["stages"] == [STAGE_ID + "-s1-ab-only"], res.get("why")
    stage = _text(root, STAGE_ID + "-s1-ab-only")
    assert "check: npx vitest run src/__tests__/ab.test.ts" in stage and "What the burned rooms left" in stage
    assert "split into " + STAGE_ID + "-s1-ab-only" in _text(root, STAGE_ID)


def test_a_stage_of_a_stage_is_never_cut_again_by_a_one_stage_plan(tmp_path):
    deep = "big-1-s2-cd-pair-s1-ab-only"
    root = _repo(tmp_path, {deep: BIG.replace("id: big-1", "id: " + deep)})
    res = _go(tmp_path, root, _model(ONE), task=deep, write=True, force=True, ended=True)
    assert res["status"] == "whole" and res["stages"] == []


def test_the_scouts_own_one_stage_plan_is_still_a_split(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    res = _go(tmp_path, root, _model(ONE), force=True, min_stages=1)
    assert res["status"] == "split" and len(res["stages"]) == 1


# ------------------------------------------------------------------------------------------ 3. steps: merged and cut by rule, nothing lost

LONG = ("Update src/a.ts so that the sticker credit text is laid out under the image with the same font, size and colour as the "
        "caption, keeping the export scale and the background region exactly as the editor shows them, and note why in a comment")


def test_normal_steps_merges_and_cuts_and_keeps_the_full_text():
    sp = _split()
    steps = ["%d. step number %d" % (i, i) for i in range(1, 10)] + [LONG + " " + LONG]
    short, full = sp.normal_steps(steps, keep=["ab.test.ts"])
    assert 1 <= len(short) <= sp.MAX_STEPS and all(len(s) <= sp.MAX_STEP_CHARS for s in short), short
    assert full[0] == "step number 1" and full[-1] == LONG + " " + LONG, "the plan's own words, numbering dropped"
    assert sp.normal_steps(["a", "b"]) == (["a", "b"], None), "steps that keep the rule are left alone"
    assert sp.normal_steps([]) == ([], None), "no steps are not invented"
    hidden = ["Change a"] * 6 + [("x " * 130) + "then write src/__tests__/ab.test.ts"]
    short, _full = sp.normal_steps(hidden, keep=["ab.test.ts"])
    assert len(short) <= sp.MAX_STEPS and "ab.test.ts" in short[0], "the check's spec stays named in a step"


def test_the_measured_refusal_steps_must_be_six_short_lines_is_mended_without_asking_again(tmp_path):
    """pie-js-sticker-credit-in-svg-export and vbb-ux-unreadable-...-s3 (2026-10-28/30): 'stage 1: steps must be 1-6 short lines; stage 2: ...'."""
    root = _repo(tmp_path, {"big-1": BIG})
    plan = copy.deepcopy(GOOD)
    plan["stages"][0]["steps"] = ["Write ab.test.ts asserting a and b"] + ["Change src/a.ts part %d" % i for i in range(8)]
    plan["stages"][1]["steps"] = ["Write cd.test.ts", LONG + " " + LONG]
    model = _model(plan)
    res = _go(tmp_path, root, model, write=True)
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    one = _text(root, "big-1-s1-ab-pair")
    common_tf = importlib.import_module("rigcore.common.taskfile")
    steps = common_tf.parse(one)[0]["steps"]
    assert len(steps) <= 6 and all(len(s) <= 240 for s in steps)
    assert "## Steps in full (as planned)" in one and "Change src/a.ts part 7" in one


# ------------------------------------------------------------------------------------------ 4. a check in the runner's form

def test_redirects_trimmers_and_semicolons_are_rewritten():
    sp = _split()
    exists = lambda p: True  # noqa: E731
    stage = _stage("ab-pair", ["src/a.ts"], ["src/__tests__/ab.test.ts"], "npx vitest run src/__tests__/ab.test.ts 2>&1 | tail -n 20 ; npm run typecheck >/dev/null")
    assert sp.runnable_check(stage, PROJECT, exists)["check"] == "npx vitest run src/__tests__/ab.test.ts && npm run typecheck"
    for left in ("npm test | tee out.txt", "npm test | grep passed", "npm test || true", "make test"):
        assert sp.runnable_check(dict(stage, check=left), PROJECT, exists)["check"] == left, left


def test_a_grep_check_becomes_a_spec_that_expects_the_same(tmp_path):
    """pie-js-host-embedding-api-and-docs (2026-10-27): `grep -q 'install' docs/EMBEDDING.md` - no runner, a person card."""
    root = _repo(tmp_path, {"big-1": BIG})
    (root / "docs" / "EMBEDDING.md").write_text("# Embedding\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "docs")
    plan = _first(files=["src/a.ts", "docs/EMBEDDING.md"], new_files=[], check="grep -q 'install' docs/EMBEDDING.md && ! grep -qi 'TODO' docs/EMBEDDING.md",
                  steps=["Add an install section to docs/EMBEDDING.md", "Export a from src/a.ts"])
    model = _model(plan)
    res = _go(tmp_path, root, model, write=False)
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    stage = res["plan"]["stages"][0]
    spec = stage["new_files"][-1]
    assert stage["check"] == "npx vitest run " + spec and "ab-pair-content" in spec
    assert stage["steps"][0].startswith("Write " + spec)
    said = " ".join(stage.get("steps_full") or stage["steps"])          # a long write step is cut in `steps`, whole in `steps_full`
    assert "to contain the text `install`" in said and "not to contain the text `TODO` (ignoring case)" in said


def test_a_grep_whose_meaning_is_not_plain_or_that_has_no_room_is_left_to_the_rules():
    sp = _split()
    exists = lambda p: True  # noqa: E731
    bre = _stage("ab-pair", ["src/a.ts"], [], "grep -q 'a\\|b' docs/X.md")
    assert sp.runnable_check(bre, PROJECT, exists) == bre, "a basic grep's \\| is not a test's |"
    full = _stage("ab-pair", ["src/a.ts", "src/b.ts", "docs/X.md"], [], "grep -q install docs/X.md")
    assert sp.runnable_check(full, PROJECT, exists) == full, "three files already: no room for the spec"


def test_a_new_spec_the_check_runs_but_the_stage_forgot_to_list_is_its_new_file(tmp_path):
    """2026-10-27, 6 parks: 'the check's test X is not one of the stage's own files'."""
    root = _repo(tmp_path, {"big-1": BIG})
    plan = _first(new_files=[], steps=["Change src/a.ts", "Change src/b.ts"])
    model = _model(plan)
    res = _go(tmp_path, root, model)
    stage = res["plan"]["stages"][0]
    assert res["status"] == "split" and len(model.calls) == 1, res.get("why")
    assert stage["new_files"] == ["src/__tests__/ab.test.ts"] and "ab.test.ts" in stage["steps"][0]
    # a spec that is already on the base is not this case: it passes before the stage and proves nothing
    (root / "src" / "__tests__" / "ab.test.ts").write_text("test('x', () => {})\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "spec")
    again = _go(tmp_path, root, _model(plan))
    assert again["status"] == "person"


# ------------------------------------------------------------------------------------------ 5. a refusal that is left says what to decide

def test_a_refusal_that_is_left_names_what_a_person_decides(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    four = _first(files=["src/a.ts", "src/b.ts", "src/c.ts", "src/d.ts"])
    res = _go(tmp_path, root, _model(four), write=True)
    assert res["status"] == "person" and "touches" in res["why"]
    assert "a person decides: how to cut the work into stages of at most 3 files" in res["why"]
    assert "a person decides: how to cut" in _text(root, "big-1")
    sp = _split()
    assert "nothing about the task" in sp.person_decides([], unreadable=True)
    assert sp.person_decides(["stage 1: check is not runnable (no runner for `make`)"]).startswith("a person decides: a check the rig can run")
