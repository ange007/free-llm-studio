"""rig-dispatch-2026-10-14-a-library-task-asks-for-app-e2e-its-room-cannot-run, acceptance (1): no acceptance that hands a library room another project's suite.

Room 7bdf6009 spent 479 calls on foundation-i18n-15, whose acceptance said "both apps' full e2e green (vicus baseline ..., kontrl its own)": a proof only the
consuming apps can give. The readiness check (`taskready`, the one door of the queue, and the dispatcher's `tasks.queue_check` for what is already queued) now
refuses it as `consumer_proof`: the acceptance of a LIBRARY task (`checkplan.is_library_room`) that has a sentence naming a project beside it under the
projects root and a suite word. The names come from the directory, never from a list in the code; an application's own acceptance, a library's mention of an
application with no suite in the same sentence, and a task that asks for the `app` profile are not touched. Tier 1, no network.
"""
import json
import os

import conftest

import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as ready

CHECK = " The check is tests/test_x.py::test_it."
CORPUS = os.path.join(conftest.REPO_ROOT, "tests", "fixtures", "library-acceptances.json")


def _world(tmp_path):
    for rel in ("vicus", "kontrl", "kontrl-mobile", "libs/foundation", "libs/php-foundation", "components/pie-js", ".worktrees"):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    return tmp_path


def _codes(tmp_path, project, acceptance, **more):
    root = _world(tmp_path) / project
    text = taskfile.render_task([("id", "t-1"), ("project", project), ("severity", "minor"), ("acceptance", acceptance + CHECK)] + list(more.items()), "# T\n\nDo it.\n")
    return [(item["code"], item["detail"].get("project", "")) for item in ready.check_ready(str(root), taskfile.parse(text)[0], taskfile.split(text)[1], split_above_h=6)]


def test_the_foundation_i18n_15_acceptance_is_refused_and_names_the_other_project(tmp_path):
    said = "The locale files are in the boot bundle and both apps' full e2e green (vicus baseline 61 passed / 18 skipped, kontrl its own)."
    assert _codes(tmp_path, "libs/foundation", said) == [("consumer_proof", "vicus")]
    assert ready.RULES.index("consumer_proof") < ready.RULES.index("needs_split") and "consumer_proof" not in ready.WARNINGS, "a refusal, not a note"
    assert _codes(tmp_path, "libs/foundation", "The locale files are in the boot bundle.") == [], "the clause removed: the task is ready"


def test_the_other_project_is_found_by_its_directory_and_a_longer_name_wins(tmp_path):
    assert _codes(tmp_path, "libs/foundation", "The kontrl-mobile e2e passes.") == [("consumer_proof", "kontrl-mobile")]
    assert _codes(tmp_path, "components/pie-js", "run_tests(app=\"kontrl\") is green.") == [("consumer_proof", "kontrl")]
    assert _codes(tmp_path, "libs/foundation", "The proj-test php-foundation unit suite is green.") == [("consumer_proof", "php-foundation")], "another library is another project"
    assert _codes(tmp_path, "libs/foundation", "The unit suite of an unlisted-app is green.") == [], "a name no directory has is no project"


def test_the_library_may_name_itself_or_an_application_without_asking_for_its_suite(tmp_path):
    assert _codes(tmp_path, "libs/foundation", "The foundation e2e passes: 61 passed.") == []
    assert _codes(tmp_path, "libs/foundation", "The locale list matches the one kontrl ships. The unit suite is green.") == [], "the name and the suite are in two sentences"
    assert _codes(tmp_path, "libs/foundation", "Nothing in .worktrees or docs/TASKS is touched; vicus is not run.") == [], "a dot directory is no project, and no suite is asked for"


def test_an_application_and_a_task_that_asks_for_the_app_profile_are_not_judged(tmp_path):
    assert _codes(tmp_path, "kontrl", "The full e2e of vicus passes.") == [], "an application's room has the tools of an application"
    assert _codes(tmp_path, "libs/foundation", "The full e2e of vicus passes.", tools="app") == [], "the task file chose another profile"


def test_a_tree_that_is_not_the_project_s_own_depth_asks_no_directory(tmp_path):
    root = _world(tmp_path)
    meta, body = {"project": "libs/foundation", "severity": "minor", "acceptance": "vicus e2e" + CHECK}, "# T\n"
    assert [i["code"] for i in ready.check_ready(str(root), meta, body)] == [], "a root that is not .../libs/foundation is not read as one"


def test_the_corpus_of_real_acceptances_is_refused_exactly_where_a_library_room_is_handed_another_suite(tmp_path):
    with open(CORPUS, encoding="utf-8") as handle:
        entries = json.load(handle)["entries"]
    refused = {}
    for entry in entries:
        project = entry["project"].replace("libs/@foundation", "libs/foundation")
        more = {"tools": entry["tools"]} if entry["tools"] else {}
        refused[entry["id"]] = [code for code, _name in _codes(tmp_path, project, entry["acceptance"], **more)]
    assert refused == {"foundation-i18n-15": ["consumer_proof"], "foundation-i18n-15-edited": [], "library-names-a-consumer-suite": ["consumer_proof"],
                       "application-names-its-own-suite": [], "library-asks-for-the-app-profile": []}
