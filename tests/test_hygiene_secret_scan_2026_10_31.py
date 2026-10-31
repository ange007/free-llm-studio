#!/usr/bin/env python3
"""rig-gate-2026-10-31-a-branch-is-merged-without-a-secret-scan: the hygiene scan runs gitleaks over what the squashed merge lands and
a hit is a blocking `secret` finding that never carries the value. gitleaks itself is stood in for by a fake set through
RIG_GITLEAKS (the real binary lives only in agent-canvas); the rest is `test_hygiene.py`'s setup - real bash, a throwaway repo."""
import importlib
import json
import os
import stat
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_hygiene as th  # noqa: E402 - the scan's fixture repo and its local-bash oh_post

LEAKED = "AKIAZ7Q3LKJH4MNBVCXQ"
HIT = [{"RuleID": "generic-api-key", "File": "app/Config.php", "StartLine": 12, "Commit": "99f0cd65d54b8bb7aa16ce3807b9a0c371fa28ce",
        "Secret": LEAKED, "Match": "key = '%s'" % LEAKED, "Fingerprint": "99f0cd65:app/Config.php:generic-api-key:12"}]


class SecretScanTestCase(unittest.TestCase):
    # test_hygiene's fixture, borrowed rather than inherited: a subclass would run all of its tests a second time
    setUp = th.HygieneScanTestCase.setUp
    _write = staticmethod(th.HygieneScanTestCase._write)
    _stage_and_commit_on_branch = th.HygieneScanTestCase._stage_and_commit_on_branch
    _scan = th.HygieneScanTestCase._scan

    def _fake_gitleaks(self, answer):
        """A stand-in gitleaks that records its arguments and prints `answer` as its JSON report."""
        path = os.path.join(self.tmp, "gitleaks")
        self.args_file = os.path.join(self.tmp, "gitleaks.args")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nprintf '%%s\\n' \"$@\" > '%s'\ncat <<'EOF'\n%s\nEOF\n" % (self.args_file, json.dumps(answer)))
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        os.environ["RIG_GITLEAKS"] = path

    def tearDown(self):
        os.environ.pop("RIG_GITLEAKS", None)
        th.HygieneScanTestCase.tearDown(self)

    def _branch_with_a_change(self):
        self._stage_and_commit_on_branch(th.TASK_BRANCH, [("add", "app/Config.php", "<?php return ['key' => 'x'];\n")])

    def test_a_secret_on_the_branch_is_a_blocking_finding(self):
        self._fake_gitleaks(HIT)
        self._branch_with_a_change()
        findings, err = self._scan()
        self.assertIsNone(err)
        secrets = [f for f in findings if f["kind"] == "secret"]
        self.assertEqual([(f["path"], f["line"]) for f in secrets], [("app/Config.php", 12)], findings)
        hygiene = importlib.import_module("rigcore.gate.hygiene")
        blocking, _advisory = hygiene.split_findings(findings)
        self.assertIn(secrets[0], blocking)
        shown = json.dumps(findings) + self.bridge.hygiene_summary_line(findings) + self.bridge.hygiene_findings_text(findings) \
            + hygiene.hygiene_fix_note(findings, base_of=lambda project: "master")
        self.assertNotIn(LEAKED, shown)
        self.assertIn("generic-api-key", secrets[0]["what"])
        with open(self.args_file, encoding="utf-8") as fh:
            args = fh.read().splitlines()
        self.assertIn("--redact", args)
        # what gitleaks reads is what the squashed merge lands: one commit of the branch's tree on the merge-base
        opts = [a for a in args if a.startswith("--log-opts=-1 ")]
        self.assertEqual(len(opts), 1, args)
        scanned = opts[0].split()[-1]
        self.assertEqual(th._git(self.repo, "rev-parse", scanned + "^{tree}"), th._git(self.repo, "rev-parse", th.TASK_BRANCH + "^{tree}"))
        self.assertEqual(th._git(self.repo, "rev-parse", scanned + "^"), th._git(self.repo, "merge-base", th.BASE_BRANCH, th.TASK_BRANCH))

    def test_a_clean_branch_has_no_secret_finding(self):
        self._fake_gitleaks([])
        self._branch_with_a_change()
        findings, err = self._scan()
        self.assertIsNone(err)
        self.assertEqual(findings, [])

    def test_no_scanner_is_no_finding(self):
        os.environ["RIG_GITLEAKS"] = os.path.join(self.tmp, "no-such-gitleaks")
        self._branch_with_a_change()
        findings, err = self._scan()
        self.assertIsNone(err)
        self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
