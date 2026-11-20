"""`rig/nightly-file-unfiled`: the rig's own tasks the nightly run kept (its tree stands on no branch) become proposals on origin/future. The id, the file text,
the dedupe by the file marker. No ssh, no push."""
import importlib.machinery
import importlib.util
import os

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "nightly-file-unfiled")


def load():
    loader = importlib.machinery.SourceFileLoader("nightly_file_unfiled_t", SCRIPT)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("nightly_file_unfiled_t", loader))
    loader.exec_module(mod)
    return mod


ENTRY = {"project": "free-llm-studio", "night": "2026-11-21", "commit": "b" * 40,
         "fields": {"title": "a test that passed before fails: tests/test_a.py::test_one", "acceptance": "the id passes", "severity": "major",
                    "goal": "body\n\n<!-- nightly-file:free-llm-studio:tests/test_a.py -->",
                    "fields": {"priority": "high", "source": "agent", "files": ["tests/test_a.py"], "check": "rig/slot-test <slot> tests/test_a.py",
                               "evidence": ["nightly full run 2026-11-21 on bbbbbbbbb: 1 test failed"]}}}


def test_the_file_is_a_proposal_with_the_rigs_own_id_and_agent_front_matter():
    import rigcore.common.taskfile as taskfile
    mod = load()
    assert mod.task_id(ENTRY) == "tests-2026-11-21-a-test-that-passed-before-fails-tests-test-a-py-test-one"
    text = mod.task_text(ENTRY, taskfile)
    head, body = taskfile.split(text)
    assert "id: tests-2026-11-21-" in head and "project: free-llm-studio" in head and "generated_by: agent" in head and "priority: high" in head
    assert "acceptance:" in head and "check:" in head and body.lstrip().startswith("# a test that passed before fails")


def test_a_proposal_that_already_names_the_file_marker_is_not_filed_again(tmp_path):
    mod = load()
    (tmp_path / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    assert mod.already_there(str(tmp_path), ENTRY) == ""
    (tmp_path / "docs" / "TASKS" / "proposed" / "tests-2026-11-20-old.md").write_text("x\n<!-- nightly-file:free-llm-studio:tests/test_a.py -->\n")
    assert mod.already_there(str(tmp_path), ENTRY) == "tests-2026-11-20-old"
    assert mod.marker_of(ENTRY) == "nightly-file:free-llm-studio:tests/test_a.py"
