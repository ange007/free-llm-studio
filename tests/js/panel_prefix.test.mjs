// Proof (task item "fail-before"): reasonBucket() one commit before a310dc4 reads an unstarted task
// as "noRun" instead of "queued" - the bug that commit fixed ("an unstarted task reads 'в черзі'").
//
// The pre-fix source is fetched with `git show a310dc4^:...` (child_process, run once at import time)
// and loaded through the same vm harness as the current-code tests in panel.test.mjs.
import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadPanel } from "./load_panel.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, "..", "..");

function gitShow(refPath) {
  return execFileSync("git", ["show", refPath], { cwd: REPO_ROOT, encoding: "utf-8", maxBuffer: 1024 * 1024 * 16 });
}

test("pre-fix reasonBucket reads an unstarted task as noRun, not queued", () => {
  const preFixSource = gitShow("a310dc4^:devtools-stacks/review-panel/panel.js");
  const { reasonBucket } = loadPanel(preFixSource);
  const bucket = reasonBucket({ task: "some-task", project: "demo" });
  assert.equal(bucket, "noRun", "expected the pre-fix code to still say noRun - if this is 'queued' " +
    "already, the proof no longer reproduces the bug a310dc4 fixed");
});
