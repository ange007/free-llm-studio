"""The must-fix list of docs/research/panel-redesign-2026-10-04/live-review-3.md, tested on records shaped like the live rig's
(`tests/fixtures/panel_live_2026_10_04.json`: the tasks, rooms and dispatcher groups of LXC 109 at 08:03 that morning, cut to
the tasks the review names).

The queue and the inbox are one source; hold reasons are a code with a Ukrainian line; a gave-up card says how the last room
really ended; an umbrella is judged by its stages; a check that verified nothing is not green; and the pages keep the owner's
place and the words they promise.
"""
import calendar
import copy
import json
import os
import re
import time

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import ending, holds, inbox as ib, now as pn, projects as pj, stages, taskpage as tp

NOW = calendar.timegm(time.strptime("2026-10-04 08:10:00", "%Y-%m-%d %H:%M:%S"))
FIXTURE = os.path.join(conftest.REPO_ROOT, "tests", "fixtures", "panel_live_2026_10_04.json")
PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel")
POSTER = "poster-gen-01-warnings-in-the-png"
GONE = "foundation-test-13-app-kernel-startup-crash"
FREE = "pie-js-24-s13-strokes-become-objects"
UMB12 = "pie-js-12-a-template-is-not-a-document"
UMB47 = "vicus-prod-47-no-checkout"


def fx():
    with open(FIXTURE, encoding="utf-8") as handle:
        return copy.deepcopy(json.load(handle))


def iso(minutes_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - minutes_ago * 60))


def by_task(out):
    return {c["task"]: c for c in out["cards"]}


def rig_by_task(out):
    return {r["task"]: r for r in out["rig"]}


def with_poster_waiting_on_the_owner(data):
    """poster-gen-01 as the owner saw it: its room finished and the review sent changes back (one fix round)."""
    data["tasks"]["components/poster-gen"] = {"open": [
        {"id": POSTER, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 1.0,
         "room": {"room_id": "030c6e08-0000-0000-0000-000000000000", "status": "finished", "review_verdict": "changes",
                  "auto_fix_rounds": 1, "updated": iso(15)}}]}
    return data


# ------------------------------------------------------------------ 1. the queue is the inbox's

def test_the_queue_lists_only_the_tasks_the_inbox_calls_queued():
    """/api/now put poster-gen-01 (waits on the owner) and foundation-test-13 (the rig gave up) under 'Готові', where the inbox
    had them as needs-me and gave-up: the queue now asks the inbox, not the dispatcher's own rules."""
    data = with_poster_waiting_on_the_owner(fx())
    inbox = ib.inbox_answer(data["tasks"], rooms=data["rooms"], now=NOW)
    assert by_task(inbox)[POSTER]["group"] == "merge" and by_task(inbox)[GONE]["group"] == "gaveup"
    last = {"at": NOW - 60, "decision": "refused", "code": "lanes_full", "pool": dict(data["pool"], eligible=3),
            "eligible": [{"project": "components/poster-gen", "task": POSTER}, {"project": "libs/@foundation", "task": GONE},
                         {"project": "components/pie-js", "task": FREE}], "held": data["held"]}
    queue = pn.dispatch_queue(last, inbox)
    assert [e["task"] for e in queue["ready"]] == [FREE], "only a task the inbox calls queued is ready"
    assert queue["pool"]["eligible"] == 1, "the count in the heading is the list's, not the dispatcher's"
    assert queue["open"] == inbox["open"], "and the split by state is inbox.counts' own"


def test_a_task_the_inbox_shows_as_held_is_not_ready_either_and_without_an_inbox_the_dispatchers_list_stands():
    data = fx()
    inbox = ib.inbox_answer(data["tasks"], rooms=data["rooms"], now=NOW)
    waiting = [t for t, r in rig_by_task(inbox).items() if r["state"] == "waiting"][0]
    working = [t for t, r in rig_by_task(inbox).items() if r["state"] == "working"][0]
    last = {"eligible": [{"project": "p", "task": waiting}, {"project": "p", "task": working}], "pool": {"eligible": 2}}
    rows = {r["task"]: r["project"] for r in inbox["rig"]}
    last["eligible"] = [{"project": rows[waiting], "task": waiting}, {"project": rows[working], "task": working}]
    assert pn.dispatch_queue(last, inbox)["ready"] == []
    assert pn.dispatch_queue(last, None)["ready"] == last["eligible"], "the inbox's source is down: nothing to disprove it with"


def test_the_now_answer_wires_the_queue_to_the_inbox_end_to_end(tmp_path):
    data = with_poster_waiting_on_the_owner(fx())
    mirror, state = tmp_path / "mirror", tmp_path / "state"
    mirror.mkdir()
    state.mkdir()
    (state / "last.json").write_text(json.dumps({
        "at": NOW - 60, "decision": "idle", "code": "nothing", "pool": data["pool"], "held": data["held"],
        "eligible": [{"project": "components/poster-gen", "task": POSTER}, {"project": "libs/@foundation", "task": GONE}]}))
    out = pn.now_answer({"tasks": lambda: data["tasks"], "rooms": lambda: {"rows": data["rooms"]}}, str(mirror), str(state), NOW)
    assert out["queue"]["ready"] == [] and out["queue"]["counted"] is True
    assert out["inbox"] == ib.inbox_answer(data["tasks"], rooms=data["rooms"], now=NOW)["count"]


# ------------------------------------------------------------------ 2. why a task is held, in Ukrainian

SENTENCES = {                      # the sentences judge_task() / project_usable() return, one per code
    "own_repo": "this rig's own repository - a room here rewrites the rig, which a person starts",
    "project_busy": "room(s) 4fa9bb5f, 9a484c74 working there (limit 2)",
    "project_busy_unsafe": "room(s) 4fa9bb5f working there (not marked parallel-safe)",
    "project_error": "room cef83df6 there ended in error and may still be recovered by the rig; it stops holding the project in 4.0 h (rigcore.common.stale), after which its task is a card for a person",
    "project_backoff": "a dispatch there was project-caused-refused 1.2 h ago, backed off 30 min (step 1 of escalating 30/60/120/240, capped 24 h) - 20 min left",
    "no_git": "not a git repository, so a room cannot get its own branch",
    "git_error": "git will not answer here (timeout)",
    "no_commit": "no commit to branch from - a room needs its own worktree",
    "room_on_it": "room 4fa9bb5f is on it",
    "stage_merged": "room c94ddfa8 already merged this task into the base (branch task/x): it gets no second room - edit the file or move it back to open to re-open it",
    "audit_unknown": "what room b803a76e left cannot be read yet (the bridge's look at its tree is not recorded or unreadable) - it is read again every pass",
    "check_rig_unmeasured": "the task check could not be run (the rig's fault); it is measured again, and nothing is re-sent meanwhile",
    "fix_round_pending": "the room's gate is red: its fix round comes first, no new room is sent meanwhile",
    "look_pending": "the bridge has not yet looked at what room b803a76e left - room-outcome-audit reads it after that look",
    "cooloff": "dispatched 30 min ago (cool-off 45 min) - the same rung on the same brief is not re-sent at once",
    "on_review": "on review: room abcd1234 finished 1.9 h ago and its review is running - no new room meanwhile",
    "merge_pending": "waiting for its merge: room abcd1234 was approved 1.0 h ago and the task is not closed yet - no new room meanwhile (at most 6 h)",
    "overlap_unknown": "no evidence file path is named in its evidence or title - an unknown overlap counts as one while 4fa9bb5f already works in pie-js",
    "overlap_unread": "room 4fa9bb5f's changed files could not be read - an unknown overlap counts as one",
    "overlap": "room 4fa9bb5f already changes src/a.ts, src/b.ts",
    "verdict": "every box in the file is ticked - it wants a verdict, not a room",
    "too_big": "2408 words - a survey, not a unit of work; it wants splitting first",
    "bad_severity": "severity is '?', which this does not know how to rank",
    "no_front": "the file has no front matter this can read",
    "blocked": "the file says it is blocked: blocked_on: split into stages, see below - do not dispatch this file itself",
    "umbrella": "waits for its stages: s4, s5 (closes itself when they merge)",
    "no_acceptance": "no acceptance criterion - a room would have no way to know it had finished",
    "wants_person": "its acceptance asks for a decision, not a change - that is the owner's call, not a room's",
    "depends": "it waits for pf-02-auth-tests, which is still open",
    "dep_rejected": "it depends on pf-02, which was rejected - it is never released; take the dependency out of the file or bring that task back",
    "rig_gap": "the rig cannot run e2e for component libs/x yet",
    "check_no_runner": "its check cannot be measured (no_runner): no runner for `make test`",
    "check_verb_refused": "its check cannot be measured (verb_refused): `php artisan test A.php` (run_tests) is sent to sk-run as `tests`, which it refuses for a component",
    "check_runner_absent": "its check cannot be measured (runner_absent): `npm test` cannot run in libs/x: no package.json",
    "check_green_on_base": "its check is green on the base before any work - done already, or it tests nothing (на базі перевірка зелена)",
    "check_holds_on_base": "its measurement already holds on the base before any work (Tests  61 passed | 18 skipped)",
    "check_measuring_on_base": "its measurement is running on the base (started 3 min ago, `npx playwright test`): the task waits for the result, no room is opened",
    "check_measure_failed": "base measurement failed twice: no attempt left a result (the unit was killed or lost)",
    "stage0_carried": "room abcd1234's stage-0 branch task/x is approved and carried to the last stage: it is not merged on its own and gets no new room",
    "carry_conflict": "parked for the owner (carry_conflict, room abcd1234, no branch): the approved stage-0 test of t-3 cannot be merged into the branch of p",
    "check_base_unmeasured": "its check ran on the base and proved nothing (`vitest`: код 1 - без жодного звіту про тести)",
    "check_base_unrunnable": "its check cannot run on the base: red there before any work (`npm test`: код 1 · 3 test files failed to load or run)",
    "base_broken": "its base is broken (tests/Unit/Tariff/BenefitsFieldTest.php:96 Parse error: syntax error): every run there dies before its first test, so no room is opened until the base loads its suite again",
    "canon_dirty": "its canonical tree has staged changes that HEAD does not (last room seen writing there: d6eb44ce; docs/TASKS/a.md): no room is opened until the index equals HEAD again - a person resets it",
    "canon_off_base": "its canonical tree is on branch spike/fabric-objects-agent, not on its base future: no room is opened until a person checks the base out again (other branches belong in their own worktree)",
    "task_parked": "parked for the owner (same_red, room abcd1234, task/x): обидві останні кімнати завершили той самий червоний прогін",
    "ready_unmerged": "room abcd1234's branch task/x is green and review-approved but not merged - the task waits for the owner's merge, not another attempt",
    "carry_missing": "This is the last stage of a split, and its stage-0 test of demo-s0 has no approved head any more: it waits until stage 0 is approved again.",
    "carry_stale": "This is the last stage of a split, and its branch does not contain the approved stage-0 head abc123def456 of demo-s0 (it was redone since): the branch must take the current head in first.",
    "base_red_cooloff": "the room ended on a red base; re-sent when the base is green",
    "project_off": "automation is off for it (project.level) - only a person starts a room here",
    "project_held": "project held by claude until 18:30 UTC - freezing it",
    "project_paused": "project held by claude until released - freezing it",
    "not_ready": "not ready for the queue: The task names no check: put a test file or test name, a spec, or the exact test command in its acceptance.",
    "resource_warming": "waiting for toolchain flutter344: being prepared since 12:03 UTC (typical 9 min)",
    "resource_failed": "waiting for toolchain flutter344: not ready - the disk floor refuses it: 8.1 GB free, the pack needs 3.0 GB and 15 GB must stay free; the app host retries it",
    "split_person": "the split of the task ended with a person (stage 1: its check runs a.spec.ts, which no step writes): not asked again until the task file changes",
    "split_refused": "its split was refused for its form after every mend (stage 1 touches 5 files (at most 3)): the rig's own limit, asked again when the rig or the brief changes",
    "base_pin": "its base pin does not confirm its base (the pinned base of poster-gen is not in place (missing: the pinned branch ref refs/heads/base/next is missing) - the operation is held until the checkout is back on base/next): no room is opened until it does",
}


def test_every_hold_code_the_dispatcher_can_write_has_one_ukrainian_line_and_every_sentence_gets_its_code(autodispatch):
    written = {code for _needle, code in autodispatch.HOLD_CODES}
    assert written == set(holds.HOLD) == set(SENTENCES), "a code the dispatcher writes with no line, or a line nothing writes"
    for code, sentence in SENTENCES.items():
        assert autodispatch.hold_code(sentence) == code, sentence
        line = holds.line(code, sentence)
        assert line and not any(c in line for c in "{}"), (code, line)
        assert any("Ѐ" <= c <= "ӿ" for c in line),"a Ukrainian line, not the dispatcher's English"
    assert autodispatch.hold_code("something no needle knows") == ""


def test_the_live_hold_groups_get_their_lines_with_the_numbers_from_the_sentence(autodispatch):
    wanted = {"room(s) 4fa9bb5f, 9a484c74 working there (limit 2)": "у проєкті зайнято місць: 2 при ліміті 2 (кімната в паузі теж тримає місце): чекає, поки звільниться",
              "room(s) c262813d, a600d2e7, a8aba80b, 7d1ab530 working there (limit 1)": "у проєкті зайнято місць: 4 при ліміті 1 (кімната в паузі теж тримає місце): чекає, поки звільниться",
              "dispatched 8.7 h ago (cool-off 24 h) - a machine does not re-send the same task the same day":
                  "ту саму спробу (та сама лінія, той самий текст задачі) щойно запущено: коротка пауза, щоб не повторювати її одразу; невдала спроба або виправлена задача йдуть без неї"}
    seen = set()
    for row in fx()["held"]:
        if "left the file untouched" in row["why"]:
            continue                       # the 72 h audit mark of the 2026-10-07 capture: retired (retry by cause), its sentence is no longer written
        group = holds.group(dict(row, code=autodispatch.hold_code(row["why"])))
        assert group["line"], "every live group has a line: " + row["why"]
        if row["why"] in wanted:
            assert group["line"] == wanted[row["why"]]
            seen.add(row["why"])
    assert seen == set(wanted)


def test_a_group_with_no_known_code_says_the_dispatchers_own_words_scrubbed_never_a_blank():
    key = "sk-" + "a1b2c3d4" * 4
    for code in ("", "a_code_added_later"):
        group = holds.group({"project": "p", "why": "something new about " + key, "code": code, "category": "other"})
        assert group["line"] == "" and key not in group["raw"] and "•••" in group["raw"]
    assert holds.line("depends", "no number in it at all") == "", "a line that lacks its number is not shown half-filled"


def test_the_queue_carries_the_line_and_the_raw_sentence_and_the_dispatcher_writes_the_code():
    data = fx()
    held = [dict(row, code="project_busy") for row in data["held"][:1]]
    queue = pn.dispatch_queue({"pool": {}, "held": held}, None)
    assert queue["held"][0]["line"].startswith("у проєкті зайнято місць: 2 при ліміті 2") and queue["held"][0]["raw"].startswith("room(s) 4fa9bb5f")
    assert "why" not in queue["held"][0], "the English sentence is `raw`: the page folds it"
    source = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch"))
    writes = re.findall(r'"code": (?:_explain\.)?hold_code\(why\)', source)
    assert len(writes) == 3, "all three places a held group is made write its code"


# ------------------------------------------------------------------ 3. the real ending of a gave-up room

def test_a_gave_up_card_says_how_the_last_room_really_ended_on_the_live_records():
    """About 12 of 16 cards said 'a second empty run'. The old rule knew only a room that died on an error; a room that
    finished, was sent back by the review, said `partial` or came out red was all 'empty'."""
    data = fx()

    def coded(node):
        # recorded 2026-10-04, before the gate published its code: the code it publishes for a red validate or a red run (`panel.ending` reads the code)
        if isinstance(node, dict):
            if str(node.get("merge_why") or "").startswith(("validate:", "останній прогін червоний")):
                node["merge_code"] = "red"
            for value in node.values():
                coded(value)
        elif isinstance(node, list):
            for value in node:
                coded(value)
    coded(data)
    cards = by_task(ib.inbox_answer(data["tasks"], rooms=data["rooms"], now=NOW))
    assert cards[GONE]["ended"] == {"code": "review", "vars": {"rounds": 1}}, "the room got 'рев'ю просило правки'"
    assert cards["foundation-i18n-15-locales-in-the-boot-bundle"]["ended"]["code"] == "partial"
    assert cards["foundation-test-14-app-widgets-missing-vitest-and-vite"]["ended"]["code"] == "partial"
    assert cards["pie-js-04-pie-path-event"]["ended"]["code"] == "red", "validate: 3 ok, 3 FAIL"
    assert cards["pf-03-auth-billing-tariff-have-almost-no-tests"]["ended"]["code"] == "red", "останній прогін червоний"
    assert cards["kontrl-ts-16e-vue-components-lang-ts"]["ended"] is None, "no room left to say otherwise: the park's own reason stands"
    assert all(c["reason"]["code"] == "owner_park" for c in cards.values() if c["task"] in (GONE, "pie-js-04-pie-path-event")), \
        "the state's own reason is untouched: every page agrees on it"


def test_a_room_that_died_on_a_gateway_auth_error_says_so_not_empty():
    """kontrl-ts-16e: its room ended in a gateway auth error ('Ключ не прийнято' on Зараз), and the card said 'empty'."""
    data = fx()
    data["rooms"].append({"cid": "cef83df6-0000-0000-0000-000000000000", "task": "kontrl-ts-16e-vue-components-lang-ts", "project": "kontrl",
                          "status": "error", "updated": iso(120), "fail_detail": "litellm.AuthenticationError: 401 Invalid API key"})
    card = by_task(ib.inbox_answer(data["tasks"], rooms=data["rooms"], now=NOW))["kontrl-ts-16e-vue-components-lang-ts"]
    assert card["ended"] == {"code": "error", "vars": {"kind": "auth", "fault": "", "status": "error"}}
    assert card["error"]["kind"] == "auth"


def test_the_ending_goes_by_how_much_each_fact_is_worth():
    audit = {"state": "gaveup", "reason": {"code": "owner_park", "vars": {"kind": "empty", "reason": "x"}}}
    base = {"status": "finished", "cid": "aaaaaaaa-0", "outcome": "partial", "review_verdict": "changes", "review_rounds": 2,
            "merge_why": "останній прогін червоний", "merge_code": "red", "verdict_why": "the room stopped without reporting an outcome at all"}
    assert ending.ended(dict(base, status="error", fail_detail="429 quota exceeded"), audit)["code"] == "error"
    assert ending.ended(base, audit)["code"] == "partial", "what the room said of its own work"
    assert ending.ended(dict(base, outcome="blocked"), audit)["code"] == "blocked"
    assert ending.ended(dict(base, outcome=""), audit) == {"code": "review", "vars": {"rounds": 2}}
    assert ending.ended(dict(base, outcome="", review_verdict="ok"), audit)["code"] == "red"
    assert ending.ended(dict(base, outcome="", review_verdict="", merge_why="", merge_code=""), audit) is None, "a room that stopped and said nothing: the park's own reason stands"
    # only a reason that does not already name the end is second-guessed, and an error with no readable cause says nothing new
    assert ending.ended(base, {"state": "gaveup", "reason": {"code": "out_of_steps", "vars": {}}}) is None
    assert ending.ended({"status": "error"}, {"state": "gaveup", "reason": {"code": "room_error", "vars": {}}}) is None
    assert ending.ended({"status": "error", "fail_detail": "401 Unauthorized"},
                        {"state": "gaveup", "reason": {"code": "room_error", "vars": {}}})["vars"]["kind"] == "auth"


# ------------------------------------------------------------------ 4. an umbrella is judged by its stages

def test_stages_are_found_by_a_stated_parent_by_the_umbrellas_own_list_or_range_and_by_the_id():
    """pie-js-12, -14 and -15 said 'етапів: 0' while their stages existed: the old splits carry no `parent:`."""
    rows = [r for entry in fx()["tasks"].values() for r in entry["open"] if r["id"].startswith(("pie-js", "vicus-prod-47"))]
    parent = stages.parents(rows, extra=["pie-js-12-s1-history-serialize", "pie-js-12-s5-loader-double-decode"])
    stage_ids = lambda umbrella: sorted(k for k, v in parent.items() if v == umbrella)      # noqa: E731
    assert stage_ids(UMB12) == ["pie-js-12-s1-history-serialize", "pie-js-12-s2-document-is-template", "pie-js-12-s3-editor-round-trip",
                                "pie-js-12-s4-element-save-load", "pie-js-12-s5-loader-double-decode"], "by the id, closed ones too"
    assert stage_ids("pie-js-14-the-layer-model-question") == [FREE], "named by a range: pie-js-24-s05..s14"
    assert stage_ids("pie-js-15-a-placed-object-is-a-dead-end") == ["pie-js-15-s3-render-hook-consumers"]
    assert len(stage_ids("pie-js-24-s15-add-image-object")) == 5, "stated parents"
    assert parent[FREE] != "pie-js-24-s15-add-image-object", "an umbrella that is itself a stage is not its siblings' umbrella"
    assert stage_ids(UMB47) == ["vicus-prod-47-s1-manual-checkout-carries-hours", "vicus-prod-47-s2-page-says-what-happens-next",
                                "vicus-prod-47-s3-cancel-hidden-on-free"], "named in its blocked_on"
    assert stages.parents([{"id": "a-s1-x", "parent_task": "gone"}]) == {}, "a stage whose umbrella is not open stands alone"


def test_an_umbrella_is_never_a_card_and_waits_for_its_stages_and_a_given_up_stage_shows():
    data = fx()
    out = ib.inbox_answer(data["tasks"], rooms=data["rooms"], now=NOW)
    umbrellas = {UMB12, UMB47, "pie-js-14-the-layer-model-question", "pie-js-15-a-placed-object-is-a-dead-end"}
    assert not umbrellas & set(by_task(out)), "no run, split, clean-start or merge-despite-review offered on an umbrella"
    rig = rig_by_task(out)
    assert rig[UMB12]["state"] == "waiting" and rig[UMB12]["reason"] == {"code": "umbrella", "vars": {"n": 3, "stuck": 0, "first": "", "stages": "s2, s3, s4"}}
    assert rig[UMB47]["reason"]["code"] == "umbrella_stuck" and {k: v for k, v in rig[UMB47]["reason"]["vars"].items() if k != "stages"} == {
        "n": 3, "stuck": 2, "first": "vicus-prod-47-s1-manual-checkout-carries-hours"} and rig[UMB47]["reason"]["vars"]["stages"].startswith("s1"), "which stages it waits for"
    assert out["gaveup"] == sum(1 for c in out["cards"] if c["group"] == "gaveup"), "and the count is the cards' own"


def test_the_projects_page_nests_the_old_splits_and_counts_their_stages():
    data = fx()
    projects = pj.projects_answer(data["tasks"], rooms=data["rooms"], now=NOW)["projects"]
    pie = {t["id"]: t for p in projects if p["project"] == "components/pie-js" for t in p["tasks"]}
    assert pie[UMB12]["stages"] == 3 and pie["pie-js-14-the-layer-model-question"]["stages"] == 1
    assert pie["pie-js-15-a-placed-object-is-a-dead-end"]["stages"] == 1 and pie["pie-js-24-s15-add-image-object"]["stages"] == 5
    assert pie["pie-js-12-s2-document-is-template"]["depth"] == 1 and pie["pie-js-12-s2-document-is-template"]["parent"] == UMB12
    assert pie[FREE]["parent"] == "pie-js-14-the-layer-model-question" and pie[FREE]["depth"] == 1


def test_a_junk_about_line_is_dropped_not_shown():
    for junk in ("1.", "Salvage of the failed room: `/opt/data/cloud/mega/Domains/.salvage/6f0a390a.tar.gz` (packages/plugin-image)", "  "):
        assert pj._about({"about": junk}) == ""
    assert pj._about({"about": "Крок 4 з `kontrl-ts-16`."}) == "Крок 4 з kontrl-ts-16."


def test_the_umbrellas_task_page_says_its_stages_and_offers_no_decision():
    data = fx()
    rows = data["tasks"]["vicus"]["open"]
    umbrella = next(r for r in rows if r["id"] == UMB47)
    rooms = [r for r in data["rooms"] if r["task"] == UMB47]
    out = tp.task_page("vicus", UMB47, umbrella, rooms, {}, {}, siblings=rows, closed=[])
    assert out["umbrella"] is True and out["state"] == "waiting" and out["reason"]["code"] == "umbrella_stuck"
    assert out["next"] is None, "no card: nothing to run, split or restart on an umbrella"
    assert out["why"]["merge"] == {"code": "stages", "need": [], "vars": {"merged": 0, "total": 3, "stuck": 2,
                                                                          "first": "vicus-prod-47-s1-manual-checkout-carries-hours"}}
    assert out["why"]["items"] == [] and not any(d["on"] for d in out["review"]["decide"].values()), "no 'merge despite review'"
    assert (out["stages"]["merged"], out["stages"]["total"], out["stages"]["stuck"]) == (0, 3, 2)


def test_the_old_splits_task_page_counts_its_closed_stages_from_the_id():
    data = fx()
    rows = data["tasks"]["components/pie-js"]["open"]
    umbrella = next(r for r in rows if r["id"] == UMB12)
    out = tp.task_page("components/pie-js", UMB12, umbrella, [], {}, {}, siblings=rows,
                       closed=["pie-js-12-s1-history-serialize", "pie-js-12-s5-loader-double-decode"])
    assert (out["stages"]["merged"], out["stages"]["total"]) == (2, 5)
    assert [s["id"] for s in out["stages"]["rows"]] == ["pie-js-12-s2-document-is-template", "pie-js-12-s3-editor-round-trip",
                                                         "pie-js-12-s4-element-save-load"]
    stage = next(r for r in rows if r["id"] == "pie-js-12-s3-editor-round-trip")
    assert tp.task_page("components/pie-js", stage["id"], stage, [], {}, {}, siblings=rows)["parent"] == UMB12


# ------------------------------------------------------------------ 5. a check that verified nothing is not green

def test_a_check_that_verified_nothing_is_not_green():
    for line in ("0 ok | 5 не перевірено (demo/ajax.php, …)", "не перевірено: 5", "0 ok, 5 unverified", "5 skipped"):
        assert tp.verified(line) is False, line
    for line in ("5 ok", "3 ok | 2 не перевірено", "0 errors", "", None, "3 ok, 3 FAIL (a.ts)"):
        assert tp.verified(line) is True, line
    unchecked = {"ok": True, "line": "0 ok | 5 не перевірено (demo/ajax.php, …)"}
    out = tp.checklist({"room_id": "r", "merge_ok": False}, {}, {"validate": unchecked, "hygiene": {"ok": True, "line": "0 files"}}, False, True)
    got = {i["key"]: (i["status"], i["code"]) for i in out["items"]}
    assert got["validate"] == ("na", "unverified"), "○, not ✓"
    assert got["hygiene"] == ("ok", "ok")
    assert "validate" in [n["key"] for n in out["merge"]["need"]], "and the merge line still waits for it"
    real = tp.checklist({"room_id": "r", "merge_ok": False}, {}, {"validate": {"ok": True, "line": "5 ok"}}, False, True)
    assert {i["key"]: i["status"] for i in real["items"]}["validate"] == "ok"
    failed = tp.checklist({"room_id": "r", "merge_ok": False}, {}, {"validate": {"ok": False, "line": "3 ok, 3 FAIL"}}, False, True)
    assert {i["key"]: i["code"] for i in failed["items"]}["validate"] == "fail"


# ------------------------------------------------------------------ the merge line of a verdict task and of a task with no room

def test_a_verdict_task_closes_when_its_boxes_are_decided_and_never_reads_as_an_empty_template():
    verdict = {"id": "pie-js-07-pack-licences", "boxes": 4, "todo": 0, "blocked_on": "", "depends_on": "", "owner_hold": None, "room": {}}
    out = tp.task_page("components/pie-js", verdict["id"], verdict, [], {}, {})
    assert out["why"]["merge"] == {"code": "verdict", "vars": {"boxes": 4}, "need": []}
    assert out["review"]["cid"] == "" and out["why"]["items"] == []
    fresh = dict(verdict, id="x-1", todo=2)
    assert tp.task_page("p", "x-1", fresh, [], {}, {})["why"]["merge"]["code"] == "no_room"


# ------------------------------------------------------------------ 7. the headline: lanes and live rooms, one snapshot

def _room(cid, **fields):
    return dict({"cid": cid * 8, "task": "t-" + cid, "project": "demo", "status": "running", "updated": iso(0.5), "queue": "reasoning",
                 "model": "m", "kind": "task", "events": 10, "calls": 10}, **fields)


def _answer(tmp_path, rows):
    mirror, state = tmp_path / "mirror", tmp_path / "state"
    mirror.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True)
    (state / "last.json").write_text(json.dumps({"at": NOW - 60, "decision": "refused", "code": "lanes_full", "active": 2, "max_active": 2,
                                                 "why": "every lane this may use is taken (2 of 2)"}))
    return pn.now_answer({"rooms": lambda: {"rows": rows}, "health": lambda: {}}, str(mirror), str(state), NOW)


def test_the_headline_never_says_all_lanes_are_taken_beside_no_live_rooms(tmp_path):
    out = _answer(tmp_path, [])
    assert out["why"]["held"] is False and out["weather"]["held"] is False and out["weather"]["live"] == 0
    assert out["why"]["code"] == "lanes_full" and out["why"]["active"] == 0, "the same snapshot gives both numbers"


def test_lanes_taken_by_reviewer_rooms_are_counted_and_the_headline_says_so(tmp_path):
    out = _answer(tmp_path, [_room("a"), _room("b", review_of="x" * 8)])
    assert out["why"]["held"] is True and out["why"]["active"] == 2
    assert out["weather"]["live"] == 2 and out["weather"]["working"] == 2, "a reviewer with no task card is a card: 2 working beside '2 of 2'"


# ------------------------------------------------------------------ 6, 8, 9. the pages

def _page(*parts):
    with open(os.path.join(PANEL, *parts), encoding="utf-8") as handle:
        return handle.read()


def test_every_task_link_keeps_plain_when_the_page_was_opened_with_it():
    panel = _page("panel.js")
    assert "/[?&]plain=1(&|$)/.test(location.search)" in panel and 'url.searchParams.set("plain", "1")' in panel and '(api|static)' in panel
    assert '["click", "auxclick"]' in panel, "a tap, a key and a middle click"


def test_the_projects_page_keeps_the_open_project_and_the_place_through_the_history_entry_and_the_fragment():
    page = _page("pages", "projects.html")
    for needle in ('history.scrollRestoration = "manual"', "history.state", "history.replaceState({open:", "window.scrollTo(0, PLACE.y)",
                   'addEventListener("pagehide", keepPlace)', "encodeURIComponent(last)", "decodeURIComponent(location.hash.slice(1))"):
        assert needle in page, needle
    assert "data-o='" in page and ":set'" in page, "the project's automation is behind a fold of its own"
    assert "/projects#" in _page("pages", "task.html"), "the task page's project link opens that project"


def test_the_phone_diff_scrolls_inside_its_box_says_so_and_the_review_is_one_tap_from_the_top():
    css = _page("review.css")
    assert ".code{display:grid;grid-template-columns:minmax(max-content,1fr);overflow-x:auto" in css
    assert "minmax(max-content,1fr)" in css, "the highlight runs the width of the longest line, not each line's own"
    assert "data-cue" in _page("review.js") and "rv_cue" in _page("review.js")
    task = _page("pages", "task.html")
    assert "href='#review' data-to-review" in task and "Review.open()" in task and "hasReview" in task


def test_the_owner_facing_pages_fold_the_raw_english_and_keep_both_languages_in_step():
    now_page, cards, task = _page("pages", "now.html"), _page("cards.js"), _page("pages", "task.html")
    assert "g.line" in now_page and "q_raw" in now_page, "the queue shows a line, and the dispatcher's sentence folded"
    assert "taskSays(c.reason)" in cards and 'i_taskSays' in cards and "{what}" not in cards.split("r_decision:")[1].split(",")[0]
    assert task.count("Cards.fold(t(\"i_roomSays\")") >= 4, "the previous attempt, the base and each attempt's words are folded"
    for key in ("tr_umbrella", "tr_umbrella_stuck", "e_review", "e_partial", "e_blocked", "e_red"):
        assert cards.count(key + ":") == 2, key
    for key in ("k_mergeStages", "k_mergeVerdict", "k_mergeNoRoom", "k_jump", "k_validate_unverified"):
        assert task.count(key + ":") == 2, key
