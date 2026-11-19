"""A file the task itself creates is not an "unknown file in the root" (vbb-10 s2: `eslint-suppressions.json`, listed in the task's own `files:`/`new_files:`,
held the merge with `gate.hygiene.kind_root_file` and the room was asked to delete its own deliverable). The task's `files:` and `new_files:` are the one
allow-list (`hygiene.task_own_files`); a root file the task does not name is still a finding, and it is found at the room's ending (handover), where the room is
asked to fix it - `hygiene_auto_fix` - not only at the merge.

Same fixture as `test_hygiene.py`: a real throwaway git repository, the scan run through a real `bash`.
"""
import unittest
from unittest import mock

import test_hygiene as base
import conftest  # noqa: F401


class TaskOwnFilesTest(base.HygieneScanTestCase):

    def _scan_as(self, facts):
        hygiene = self.bridge.hygiene_scan_project.__globals__
        with mock.patch.object(hygiene["_check"], "task_facts", lambda cid, row=None: facts):
            return self.bridge.hygiene_scan_project("room-1", self.project, base.TASK_BRANCH)

    def _root_findings(self, facts, *paths):
        self._stage_and_commit_on_branch(base.TASK_BRANCH, [("add", p, "{}\n") for p in paths])
        findings, err = self._scan_as(facts)
        self.assertIsNone(err)
        return sorted(f["path"] for f in findings if f["kind"] == "root_file")

    def test_a_root_file_the_task_lists_in_new_files_is_not_a_finding(self):
        got = self._root_findings({"task": "vbb-10-s2", "files": ["src/a.ts"], "new_files": ["eslint-suppressions.json"]}, "eslint-suppressions.json")
        self.assertEqual(got, [])

    def test_a_root_file_the_task_lists_in_files_is_not_a_finding(self):
        got = self._root_findings({"task": "t", "files": ["credits.json"], "new_files": []}, "credits.json")
        self.assertEqual(got, [])

    def test_a_root_file_the_task_does_not_name_is_still_a_finding(self):
        got = self._root_findings({"task": "t", "files": ["src/a.ts"], "new_files": ["eslint-suppressions.json"]}, "eslint-suppressions.json", "screenshot.png")
        self.assertEqual(got, ["screenshot.png"])

    def test_a_chat_room_with_no_task_file_has_no_allow_list(self):
        got = self._root_findings({}, "eslint-suppressions.json")
        self.assertEqual(got, ["eslint-suppressions.json"])

    def test_an_unreadable_task_file_is_no_allow_list_and_never_an_error(self):
        hygiene = self.bridge.hygiene_scan_project.__globals__

        def boom(cid, row=None):
            raise RuntimeError("task file unreadable")
        self._stage_and_commit_on_branch(base.TASK_BRANCH, [("add", "notes.json", "{}\n")])
        with mock.patch.object(hygiene["_check"], "task_facts", boom):
            findings, err = self.bridge.hygiene_scan_project("room-1", self.project, base.TASK_BRANCH)
        self.assertIsNone(err)
        self.assertEqual([f["path"] for f in findings if f["kind"] == "root_file"], ["notes.json"])


class HandoverFixesTest(unittest.TestCase):
    """The finding reaches the room as a fix item in the same branch (the ending pass's `hygiene_auto_fix`), once per head."""

    def test_the_fix_note_names_the_file_and_a_command_the_hook_lets_through(self):
        import importlib
        hygiene = importlib.import_module("rigcore.gate.hygiene")
        note = hygiene.hygiene_fix_note([{"project": "p", "path": "screenshot.png", "kind": "root_file"}], base_of=lambda project: "main")
        self.assertIn("screenshot.png", note)
        self.assertNotIn("git rm", note)

    def test_the_task_own_files_come_from_the_kept_task_facts(self):
        import importlib
        hygiene = importlib.import_module("rigcore.gate.hygiene")
        with mock.patch.object(hygiene._check, "task_facts", lambda cid, row=None: {"files": ["a.ts"], "new_files": ["b.json"]}):
            self.assertEqual(hygiene.task_own_files("room-1"), ["a.ts", "b.json"])
        self.assertEqual(hygiene.task_own_files(""), [])


if __name__ == "__main__":
    unittest.main()
