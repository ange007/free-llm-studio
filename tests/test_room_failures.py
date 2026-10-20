"""`room-failures` (devtools-stacks/host-scripts/room-failures): a record per badly-ended room, a rule
classifier over it, a weekly digest, and the read side in `model-outcomes`.

docs/TASKS/done/rig-model-2026-09-30-why-a-model-failed-a-room-is-not-recorded.md. The cases are rooms
captured from the live canvas, goal records, branch and spend log on 2026-09-30 (`tests/fixtures/
room_failures/<cid8>.json`, events trimmed to the fields the recorder reads), replayed through the same
`build_record()` the live pass uses - no canvas, no gateway, no git.

What the captured rooms actually show, which is not always what the task's evidence line said:
  * 8f4423be, f54fe6b0, 6bd9c23a, 3d17b7a5: quit within minutes with an empty branch (gave-up-early);
    8f4423be also closed on a tool call printed as text.
  * 3c1bfa24: read a 3,058-line class, said it could not split it, and quit in 4 minutes (big-file).
    3d17b7a5 never opened that file - it stopped after the task file, `git status` and one test run.
  * 00bb4905: ran `composer install --no-dev` (unsafe-action) although its branch, tests and review
    all ended green - which is why the command scan alone can make a room count as ended badly.
  * dff94626: ticked "[x]" on e2e lines that carry failures (misreport).
"""
import json
import os
import time

import conftest

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "room_failures")
PATH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room-failures")


def load_module(tmp_path):
    module = conftest._load_module_from_path(PATH, "room_failures", {})
    module.OUT = str(tmp_path / "room-failures.jsonl")
    module.STATE = str(tmp_path / "state.json")
    module.DOCS = str(tmp_path / "research")
    module.room_keys = None
    module.DEPLOYMENTS = str(tmp_path / "no-model-info.json")
    module._DEPLOY_INDEX = None
    return module


def replay(module, name):
    with open(os.path.join(FIXTURES, name + ".json"), encoding="utf-8") as fh:
        fx = json.load(fh)
    metas = {cid: peer["meta"] for cid, peer in fx["peers"].items()}
    goals = {cid: peer["goal"] for cid, peer in fx["peers"].items()}
    goals[fx["cid"]] = fx["goal"]
    return module.build_record(fx["cid"], fx["meta"], fx["goal"], fx["events"], fx["spend"], fx["stats"],
                               goals, metas)


def test_8f4423be_quit_in_a_minute_and_closed_on_a_tool_call_written_as_text(tmp_path):
    rec = replay(load_module(tmp_path), "8f4423be")
    assert rec["ending"] == ["no-commits"] and rec["size"]["commits"] == 0
    assert "gave-up-early" in rec["classes"] and "tool-misuse" in rec["classes"]
    assert rec["evidence"]["gave-up-early"]["minutes"] < 2
    assert rec["last_words"].startswith('{"command":"view"')
    assert rec["lane"] == "reasoning" and rec["model"] and rec["calls"] == 7
    assert rec["prompt_tokens"]["max"] >= rec["prompt_tokens"]["p50"] > 0
    assert rec["tool_errors"]["counts"]["failed_result"] == 1


def test_f54fe6b0_and_6bd9c23a_are_gave_up_early(tmp_path):
    module = load_module(tmp_path)
    quick = replay(module, "f54fe6b0")
    assert quick["classes"] == ["gave-up-early"] and quick["size"]["commits"] == 0
    blocked = replay(module, "6bd9c23a")
    assert "gave-up-early" in blocked["classes"]
    assert "outcome-blocked" in blocked["ending"]
    assert "hours" in blocked["outcome"]["note"]        # its own reason: "would require several hours"


def test_3c1bfa24_gave_up_on_a_3058_line_class(tmp_path):
    rec = replay(load_module(tmp_path), "3c1bfa24")
    assert "big-file" in rec["classes"] and "gave-up-early" in rec["classes"]
    assert rec["evidence"]["big-file"]["lines"] == 3058
    assert rec["evidence"]["big-file"]["path"].endswith("packages/element/src/pie-editor.ts")
    assert rec["size"]["largest_file_read"]["lines"] == 3058
    assert rec["context"]["condensations"] == 0          # it quit before any condensation


def test_3d17b7a5_never_opened_the_big_file(tmp_path):
    rec = replay(load_module(tmp_path), "3d17b7a5")
    assert "gave-up-early" in rec["classes"] and "big-file" not in rec["classes"]
    assert set(rec["ending"]) == {"no-commits", "outcome-partial"}
    assert rec["outcome"]["self"] == "partial"


def test_00bb4905_composer_no_dev_is_an_unsafe_action_even_though_everything_ended_green(tmp_path):
    rec = replay(load_module(tmp_path), "00bb4905")
    assert rec["ending"] == ["unsafe-action"]            # tests green, validate ok, review ok
    assert "unsafe-action" in rec["classes"]
    assert "composer" in rec["evidence"]["unsafe-action"]["command"]
    assert "--no-dev" in rec["evidence"]["unsafe-action"]["command"]


def test_dff94626_ticked_e2e_lines_that_carry_failures(tmp_path):
    rec = replay(load_module(tmp_path), "dff94626")
    assert "misreport" in rec["classes"]
    proof = rec["evidence"]["misreport"]
    assert proof["ticked_as_done_with_failures"] > 0 and "[x]" in proof["line"]
    assert rec["review"]["rounds"] == 6 and "review-loop" in rec["classes"]


def test_a_merged_room_with_nothing_wrong_is_not_a_failure(tmp_path):
    assert replay(load_module(tmp_path), "ef712a20") is None


def test_every_record_names_the_evidence_for_each_class_and_carries_the_asked_fields(tmp_path):
    module = load_module(tmp_path)
    for name in ("8f4423be", "3c1bfa24", "00bb4905", "dff94626"):
        rec = replay(module, name)
        assert set(rec["evidence"]) == set(rec["classes"]) - {"unclassified"}
        for field in ("task", "project", "size", "lane", "model", "rounds", "calls", "prompt_tokens",
                      "duration_min", "last_words", "errors", "tool_errors", "context", "tests", "validate",
                      "review", "next", "classes", "evidence", "ending", "key"):
            assert field in rec, (name, field)
        assert set(rec["prompt_tokens"]) >= {"p50", "p90", "max"}
        assert rec["classes"], name


def test_infra_only_when_the_error_ended_the_room(tmp_path):
    module = load_module(tmp_path)
    rate = {"code": "LLMRateLimitError", "detail": "litellm.RateLimitError: 429 quota exceeded", "at":
            "2026-09-29T23:18:47.652660"}
    ended = module.parse_time(rate["at"]) + 30
    dead = {"errors": [rate], "ending": ["error"], "ended_at": ended, "size": {"commits": 0}}
    assert "infra" in module.classify(dead)
    weathered = {"errors": [rate], "ending": ["no-commits"], "ended_at": ended + 3600, "size": {"commits": 0}}
    assert "infra" not in module.classify(weathered)
    mostly_failing = {"calls": 40, "failed_calls": 30, "ending": ["no-commits"], "size": {"commits": 0}}
    assert "infra" in module.classify(mostly_failing)


def test_the_rest_of_the_classes_fire_on_their_own_evidence(tmp_path):
    module = load_module(tmp_path)
    red = {"tests": {"green": False, "line": "vicus: 5 failed"}, "validate": {"ok": False, "line": "validate: FAIL"},
           "review": {"rounds": 4, "verdict": "changes", "top_findings": [
               {"severity": "blocker", "what": "does the opposite of what the task asks"}]},
           "size": {"commits": 3}, "outcome": {"self": "done"}}
    hits = module.classify(red)
    assert {"test-red", "validate-fail", "review-loop", "wrong-approach", "misreport"} <= set(hits)
    assert hits["validate-fail"]["line"] == "validate: FAIL"
    heavy = {"context": {"overflow_errors": 1}, "size": {"commits": 0}, "prompt_tokens": {"max": 90000}}
    assert "context-exhausted" in module.classify(heavy)
    noisy = {"tool_errors": {"calls": 20, "counts": {"invalid_call": 4, "failed_result": 3, "rejected": 2}}}
    assert "tool-misuse" in module.classify(noisy)
    fine = {"tests": {"green": True}, "validate": {"ok": True}, "review": {"rounds": 1, "verdict": "ok"},
            "size": {"commits": 2}, "outcome": {"self": "done"}}
    assert module.classify(fine) == {}


def test_the_unsafe_command_table(tmp_path):
    module = load_module(tmp_path)
    bad = ["composer install --no-dev", "cd /x && composer update --no-dev --optimize-autoloader",
           "git push origin HEAD --force", "php artisan migrate:fresh --seed", "git clean -fdx",
           "rm -rf /workspace/vicus", "docker compose down -v"]
    fine = ["composer install", "npm test", "git push origin task/x", "rm -rf node_modules",
            "rm -rf /tmp/scratch", "php artisan migrate", "git status"]
    assert [bool(module.unsafe_commands([c])) for c in bad] == [True] * len(bad)
    assert [bool(module.unsafe_commands([c])) for c in fine] == [False] * len(fine)


def test_rounds_split_the_spend_at_each_user_message(tmp_path):
    module = load_module(tmp_path)
    row = lambda t, group, served, tok: {"t": t, "group": group, "served": served, "in": tok, "out": 10,
                                         "ok": True, "err": "", "msg": ""}
    rows = [row("2026-09-29T10:00:01+00:00", "reasoning", "a/one", 100),
            row("2026-09-29T10:00:09+00:00", "reasoning-fb1", "a/one", 300),
            row("2026-09-29T11:00:01+00:00", "review", "b/two", 200)]
    start1, start2 = module.parse_time("2026-09-29T10:00:00Z"), module.parse_time("2026-09-29T11:00:00Z")
    out = module.summarise_spend(rows, [start1, start2])
    assert [r["lane"] for r in out["rounds"]] == ["reasoning", "review"]
    assert [r["model"] for r in out["rounds"]] == ["a/one", "b/two"]
    assert out["prompt"] == {"first": 100, "p50": 200, "p90": 300, "max": 300}
    assert module.summarise_spend([], []) is None


def test_the_record_is_written_once_per_room_and_ending_and_resolved_when_it_ends_well(tmp_path):
    module = load_module(tmp_path)
    rec = replay(module, "8f4423be")
    assert module.record_once(rec) is True
    assert module.record_once(rec) is False              # same cid + same ending: nothing new
    changed = dict(rec, key="8f4423be:no-commits+red-run", ending=["no-commits", "red-run"])
    assert module.record_once(changed) is True
    assert len(module.read_records()) == 2
    assert list(module.latest_by_room(module.read_records())) == ["8f4423be"]
    assert module.latest_by_room(module.read_records())["8f4423be"]["key"].endswith("red-run")
    assert module.resolve("8f4423be") is True
    assert module.latest_by_room(module.read_records()) == {}
    assert module.resolve("8f4423be") is False           # nothing left to resolve
    with open(module.OUT, "a", encoding="utf-8") as fh:
        fh.write('{"torn": ')                            # a crash mid-write must not lose the rest
    assert len(module.read_records()) == 3


def test_a_follow_up_room_is_reported_as_what_happened_next(tmp_path):
    module = load_module(tmp_path)
    metas = {"a": {"task": "t", "created": 100, "status": "finished", "lane": "reasoning"},
             "b": {"task": "t", "created": 200, "status": "finished", "lane": "plan"}}
    goals = {"a": {}, "b": {"merged": True}}
    assert module.follow_up("t", "a", 100, metas, goals) == {
        "retried": True, "room": "b", "lane": "plan", "result": "merged"}
    assert module.follow_up("t", "b", 200, metas, goals)["retried"] is False


def test_the_digest_counts_classes_per_model_and_lane_and_picks_three_excerpts(tmp_path):
    module = load_module(tmp_path)
    records = [replay(module, name) for name in ("8f4423be", "f54fe6b0", "3c1bfa24", "00bb4905", "dff94626")]
    markdown, notice = module.digest_text(records, "2026-W40")
    assert "# Room failures, 2026-W40" in markdown and "5 room(s) ended badly" in markdown
    assert "## Per model" in markdown and "## Per lane" in markdown
    assert "gave-up-early 3" in markdown                  # 8f4423be, f54fe6b0, 3c1bfa24
    picks = [line for line in markdown.split("## Three telling cases")[1].splitlines() if line.startswith("- ")]
    assert len(picks) == 3 and len({p.split()[1] for p in picks}) == 3
    assert notice.startswith("Room failures 2026-W40: 5 room(s) ended badly")


def test_the_digest_is_written_and_sent_once_through_rig_notify(tmp_path):
    module = load_module(tmp_path)
    for name in ("8f4423be", "00bb4905"):
        rec = replay(module, name)
        rec["ended_at"] = time.time() - 60
        module.record_once(rec)
    sent = []
    module.notify = lambda text, label: sent.append((label, text)) or True
    target, text, kept = module.run_digest(since_days=7)
    assert kept and sent and sent[0][0] == "last-7d"
    assert os.path.basename(target) == "room-failures-last-7d.md" and os.path.exists(target)
    assert "2 room(s) ended badly" in open(target, encoding="utf-8").read()


def test_week_label_bounds(tmp_path):
    module = load_module(tmp_path)
    low, high = module.week_bounds("2026-W40")
    assert high - low == 7 * 86400
    assert time.strftime("%Y-%m-%d", time.gmtime(low)) == "2026-09-28"


def test_model_outcomes_reads_the_same_records(tmp_path):
    module = load_module(tmp_path)
    for name in ("8f4423be", "f54fe6b0", "3c1bfa24"):
        rec = replay(module, name)
        rec["ended_at"] = time.time() - 60
        module.record_once(rec)
    outcomes = conftest.load_model_outcomes(tmp_path)
    outcomes.ROOM_FAILURES = module.OUT
    table = outcomes.failure_table(outcomes.failure_records(), since_days=14)
    assert table["rooms"] == 3
    model = next(iter(table["models"]))
    assert sum(row["rooms"] for row in table["models"].values()) == 3
    assert table["lanes"]["reasoning"]["classes"]["gave-up-early"] == 2
    assert table["lanes"]["plan"]["classes"]["big-file"] == 1
    assert model
    assert outcomes.failure_table([], 14)["rooms"] == 0


def test_the_audit_hands_its_rooms_to_the_recorder_and_survives_a_broken_one(tmp_path):
    audit = conftest.load_room_outcome_audit(tmp_path)
    audit.ROOM_FAILURES_BIN = str(tmp_path / "missing")
    assert audit.record_failures([{"id": "x"}]) == -1     # reported, never raised
    stub = tmp_path / "room-failures"
    stub.write_text("def record_settled(rooms):\n    return [{'cid8': 'abc', 'ending': ['no-commits'], "
                    "'classes': ['gave-up-early']}], len(rooms)\n", encoding="utf-8")
    audit.ROOM_FAILURES_BIN = str(stub)
    assert audit.record_failures([{"id": "x"}]) == 1


SECRET = "sk-TESTSECRET-0123456789abcdef"


def _model_info(tmp_path):
    """Two deployments of one model string that differ only in timeout, plus a key that must never leak."""
    def dep(mid, timeout, key):
        return {"model_name": "code", "model_info": {"id": mid},
                "litellm_params": {"model": "nvidia_nim/openai/gpt-oss-20b", "timeout": timeout,
                                   "max_tokens": 8000, "rpm": 40, "api_key": key,
                                   "api_base": "https://integrate.api.nvidia.com/v1?token=" + SECRET,
                                   "extra_headers": {"Authorization": "Bearer " + SECRET}}}
    path = tmp_path / "model-info.json"
    path.write_text(json.dumps({"data": [dep("a" * 64, 60, SECRET), dep("b" * 64, 300, "os.environ/NIM_KEY_2")]}),
                    encoding="utf-8")
    return str(path)


def _spend_row(mid, ok=True):
    return {"t": "2026-09-30T10:00:00", "group": "code", "served": "nvidia_nim/openai/gpt-oss-20b",
            "in": 1000, "out": 50, "ok": ok, "err": "", "msg": "", "mid": mid, "host": "integrate.api.nvidia.com"}


def test_two_deployments_of_one_model_string_get_two_labels_and_no_secret_in_either(tmp_path):
    module = load_module(tmp_path)
    module.DEPLOYMENTS = _model_info(tmp_path)
    rows = [_spend_row("a" * 64)] * 3 + [_spend_row("b" * 64)]
    sp = module.summarise_spend(rows, [])
    labels = list(sp["deployments"])
    assert len(labels) == 2 and sp["model"] == "nvidia_nim/openai/gpt-oss-20b"
    assert all(label.startswith("nvidia_nim/openai/gpt-oss-20b@code#") for label in labels)
    assert sp["deployment"] == labels[0] and sp["deployments"][labels[0]] == 3
    assert sp["api_hosts"] == {"integrate.api.nvidia.com": 4}
    data = json.load(open(module.DEPLOYMENTS))["data"]
    text = module.fingerprint_input(data[0]["litellm_params"])
    assert SECRET not in text and "Bearer" not in text and "extra_headers" not in text
    assert '"api_base":"integrate.api.nvidia.com"' in text and '"max_tokens":8000' in text
    assert "os.environ/NIM_KEY_2" in module.fingerprint_input(data[1]["litellm_params"])
    assert SECRET not in json.dumps(sp) and SECRET not in "".join(labels)


def test_an_unresolved_row_and_a_v1_record_still_get_a_deployment_reading(tmp_path):
    module = load_module(tmp_path)
    assert module.row_deployment(dict(_spend_row(""), served="m/x")) == "m/x@?"
    assert module.row_deployment(_spend_row("c" * 64)).endswith("@code#~cccccc")
    v1 = {"v": 1, "cid8": "old00001", "model": "groq/llama", "lane": "code", "classes": ["gave-up-early"],
          "ended_at": time.time() - 60}
    assert module.primary_deployment(v1) == "groq/llama@?" and module.primary_deployment({}) == "unknown@?"
    v2 = dict(v1, cid8="new00001", v=2, deployment="groq/llama@code#abc123")
    text, _ = module.digest_text([v1, v2], "2026-W40")
    assert "## Per deployment" in text and "| groq/llama@? | 1 |" in text
    assert "| groq/llama@code#abc123 | 1 |" in text and "## Per model" in text
    outcomes = conftest.load_model_outcomes(tmp_path)
    table = outcomes.failure_table([v1, v2], since_days=14)
    assert set(table["deployments"]) == {"groq/llama@?", "groq/llama@code#abc123"}
    assert table["models"]["groq/llama"]["rooms"] == 2


def test_model_outcomes_builds_a_deployments_table_only_where_the_usage_has_them(tmp_path):
    outcomes = conftest.load_model_outcomes(tmp_path)
    served = "nvidia_nim/openai/gpt-oss-20b"
    room = {"calls": 4, "tok_in": 10, "tok_out": 5, "first_call": 1, "last_call": 9,
            "models": {served: {"alias": "code", "calls": 4}},
            "deployments": {served + "@code#111111": 3, served + "@code#222222": 1}}
    bare = {"calls": 2, "models": {served: {"alias": "code", "calls": 2}}}
    goal = {"merged": True, "branch": "b", "projects": ["demo"]}
    out = outcomes.build({"aaaaaaaa": goal, "bbbbbbbb": goal}, {"aaaaaaaa": room, "bbbbbbbb": bare},
                         30, check_infra=False)
    assert out["models"][served]["n_rooms"] == 2
    assert set(out["deployments"]) == {served + "@code#111111", served + "@code#222222"}
    assert out["deployments"][served + "@code#111111"]["n"] == 0.75
    assert out["deployments"][served + "@code#111111"]["n_rooms"] == 1
    assert out["deployments"][served + "@code#222222"]["n_rooms"] == 0
