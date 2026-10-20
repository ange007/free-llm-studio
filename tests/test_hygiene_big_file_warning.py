#!/usr/bin/env python3
"""The hygiene scan warns when a branch adds a source file, or makes one longer, past `hygiene.big_file_lines` (default 600)
(task `rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context`, item 3).

Same fixture as `test_hygiene.py`: a real throwaway git repo, `oh_post` running the scan's own shell locally. The finding is
advisory (`ADVISORY_KINDS`): it names the file and its line count for the reviewer and the owner and never blocks a merge.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_hygiene  # noqa: E402  - the module, not the class: importing the class by name would collect it a second time


def _lines(n):
    return "x = 1\n" * n


class BigFileWarningTestCase(test_hygiene.HygieneScanTestCase):

    def _commit_base(self, files):
        for rel, text in files.items():
            self._write(self.repo, rel, text)
        test_hygiene._git(self.repo, "add", "-A")
        test_hygiene._git(self.repo, "commit", "-q", "-m", "base files")

    def _big(self):
        findings, err = self._scan()
        self.assertIsNone(err)
        return [f for f in findings if f["kind"] == "big_file"]

    def test_a_new_source_file_over_the_limit_is_named_with_its_size(self):
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [("add", "src/huge.py", _lines(650)), ("add", "src/small.py", _lines(40))])
        big = self._big()
        self.assertEqual([(f["path"], f["lines"], f["status"]) for f in big], [("src/huge.py", 650, "A")])
        self.assertIn("650", big[0]["what"])
        self.assertIn("600", big[0]["what"])

    def test_the_finding_is_advisory_and_never_blocks(self):
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [("add", "src/huge.py", _lines(700))])
        findings, _err = self._scan()
        blocking, advisory = self.bridge.split_findings(findings)
        self.assertEqual(blocking, [])
        self.assertEqual([f["kind"] for f in advisory], ["big_file"])
        self.assertIn("src/huge.py", self.bridge.hygiene_findings_text(advisory))
        self.assertIn("big_file", {f["kind"] for f in findings})
        self.assertNotEqual(self.bridge.hygiene_summary_line(findings), "")

    def test_growing_a_file_already_over_the_limit_is_flagged(self):
        self._commit_base({"src/big.ts": _lines(700)})
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [("add", "src/big.ts", _lines(712))])
        big = self._big()
        self.assertEqual([(f["path"], f["lines"], f["status"]) for f in big], [("src/big.ts", 712, "M")])

    def test_shortening_or_rewriting_a_big_file_in_place_is_not_flagged(self):
        self._commit_base({"src/a.ts": _lines(900), "src/b.ts": _lines(900)})
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [
            ("add", "src/a.ts", _lines(650)),                        # shortened, still over the limit
            ("add", "src/b.ts", "y = 2\n" * 900),                    # same size, other content
        ])
        self.assertEqual(self._big(), [])

    def test_a_file_under_the_limit_and_non_source_files_are_not_flagged(self):
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [
            ("add", "src/ok.py", _lines(599)),
            ("add", "docs/notes.md", _lines(2000)),
            ("add", "data/table.json", _lines(2000)),
        ])
        self.assertEqual(self._big(), [])

    def test_generated_and_vendored_paths_are_skipped(self):
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [
            ("add", "dist/bundle.js", _lines(900)),
            ("add", "web/app.min.js", _lines(900)),
            ("add", "vendor/lib/x.php", _lines(900)),
            ("add", "_ide_helper.php", _lines(900)),
            ("add", "src/real.js", _lines(900)),
        ])
        self.assertEqual([f["path"] for f in self._big()], ["src/real.js"])

    def test_the_projects_own_readignore_is_honoured(self):
        self._commit_base({".freellm/readignore": "# generated\nsrc/generated/\nsrc/*.pb.js\n"})
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [
            ("add", "src/generated/types.ts", _lines(900)),
            ("add", "src/api.pb.js", _lines(900)),
            ("add", "src/hand.ts", _lines(900)),
        ])
        self.assertEqual([f["path"] for f in self._big()], ["src/hand.ts"])

    def test_the_limit_is_the_setting_and_zero_turns_it_off(self):
        import rigcore.gate.hygiene as hygiene
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [("add", "src/mid.py", _lines(400))])
        original = hygiene.big_file_limit
        try:
            hygiene.big_file_limit = lambda: 300
            self.assertEqual([f["lines"] for f in self._big()], [400])
            self.assertIn("300", self._big()[0]["what"])
            hygiene.big_file_limit = lambda: 0
            self.assertEqual(self._big(), [])
        finally:
            hygiene.big_file_limit = original

    def test_the_card_note_lists_the_biggest_files_and_counts_the_rest(self):
        self._stage_and_commit_on_branch(test_hygiene.TASK_BRANCH, [("add", "src/f%d.py" % i, _lines(610 + i)) for i in range(8)])
        note = self.bridge.big_file_note(self._big())
        self.assertIn("src/f7.py", note)                            # the biggest first
        self.assertNotIn("src/f0.py", note)                         # past the six shown
        self.assertEqual(self.bridge.big_file_note([]), "")

    def test_the_default_is_six_hundred_lines(self):
        import rigcore.gate.hygiene as hygiene
        self.assertEqual(hygiene.big_file_limit(), 600)


for _name in dir(test_hygiene.HygieneScanTestCase):             # the inherited scenarios belong to test_hygiene.py, not to this file
    if _name.startswith("test_") and _name not in vars(BigFileWarningTestCase):
        setattr(BigFileWarningTestCase, _name, None)


if __name__ == "__main__":
    unittest.main()
