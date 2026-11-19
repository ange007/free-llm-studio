"""Only a plain root file name the task declares exempts a root file (`hygiene.root_declared`): not a path in a directory, a glob, a parent or an absolute path."""
import importlib
import unittest
from unittest import mock

import test_hygiene as base
import conftest  # noqa: F401


class RootDeclaredTest(unittest.TestCase):

    def test_only_plain_root_names_count(self):
        hygiene = importlib.import_module("rigcore.gate.hygiene")
        got = hygiene.root_declared(["./credits.json", "eslint-suppressions.json", "src/config/settings.json", "../.env", "/abs/.env", "*", "*.md",
                                     "docs/*.md", "", ".."])
        self.assertEqual(got, {"credits.json", "eslint-suppressions.json"})


class StrayRootFileTest(base.HygieneScanTestCase):

    def _roots(self, facts, *paths):
        self._stage_and_commit_on_branch(base.TASK_BRANCH, [("add", p, "{}\n") for p in paths])
        hygiene = self.bridge.hygiene_scan_project.__globals__
        with mock.patch.object(hygiene["_check"], "task_facts", lambda cid, row=None: facts):
            findings, err = self.bridge.hygiene_scan_project("room-1", self.project, base.TASK_BRANCH)
        self.assertIsNone(err)
        return sorted(f["path"] for f in findings if f["kind"] == "root_file")

    def test_a_file_in_a_directory_does_not_exempt_the_same_name_at_the_root(self):
        self.assertEqual(self._roots({"task": "t", "files": ["src/config/settings.json"], "new_files": []}, "settings.json"), ["settings.json"])

    def test_a_glob_or_a_parent_or_an_absolute_path_exempts_nothing(self):
        got = self._roots({"task": "t", "files": ["*", "*.json", "../.env", "/abs/stray.json"], "new_files": []}, "stray.json", "other.json")
        self.assertEqual(got, ["other.json", "stray.json"])

    def test_a_dot_slash_root_name_does_exempt_it(self):
        self.assertEqual(self._roots({"task": "t", "files": ["./credits.json"], "new_files": []}, "credits.json"), [])


if __name__ == "__main__":
    unittest.main()
