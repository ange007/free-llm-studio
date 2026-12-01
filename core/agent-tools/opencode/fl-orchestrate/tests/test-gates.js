// fl-orchestrate tests: quality gates (unit-level, offline).
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { RunManager, commandCovers } from "../runner.js";

let failed = 0;
function ok(cond, name) {
  if (cond) console.log(`ok - ${name}`);
  else {
    failed++;
    console.error(`FAIL - ${name}`);
  }
}

// The gate only needs a real, existing directory (canonicalDirectory resolves it).
const worktree = mkdtempSync(join(tmpdir(), "fl-gates-"));
process.on("exit", () => rmSync(worktree, { recursive: true, force: true }));
const mgr = new RunManager({ store: false,
  client: { session: { message: async () => ({ data: null }) } },
  v2client: { session: {} },
  directory: worktree,
  worktree,
  config: { enabled: true, schemaVersion: 1, testCommands: ["npm test"], policy: "free_first", generation: { providerId: "free-llm", lanes: { plan: "free-llm/plan" } } },
  assessment: null,
  capabilitySnapshot: null,
  now: () => Date.now(),
  log: () => {},
});

const gate = (...args) => mgr._gate(...args);
const mkRun = (stages) => ({ runId: "fl-t", task: "t", state: "running", stages, premium: { checkpoints: [], used: 0 }, diagnostics: [] });
const mkStage = (id, role, extra = {}) => ({ id, role, status: "pending", ...extra });
const implRes = (changed, extra = {}) => ({ stageId: "s1", status: "pass", summary: "ok", evidence: [{ kind: "diff", ref: "src/a.js", observation: "seen" }], changedPaths: changed, unverified: [], ...extra });
const DIFF = [{ file: "src/a.js" }];

// implementer, write mode
{
  let g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes([]), [], true);
  ok(!g.ok, "gate: write stage with no changes and empty diff fails");

  g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes(["src/a.js"]), [], true);
  ok(!g.ok, "gate: changedPaths claimed but diff empty -> not verified");

  g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes([]), DIFF, true);
  ok(!g.ok && g.problems[0].includes("did not report"), `gate: diff without claims is unverified work (problems: ${g.problems.join("; ")})`);

  g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes(["/abs/x.js"]), DIFF, true);
  ok(!g.ok, "gate: absolute changedPaths rejected");

  g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes(null, { status: "blocked", summary: "stuck" }), DIFF, true);
  ok(!g.ok && !g.revisable, "gate: blocked status fails without revision");

  g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes(["src/a.js"], { status: "changes" }), DIFF, true);
  ok(!g.ok && g.revisable, "gate: changes status is revisable");
}

// implementer, read mode
{
  let g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes(["src/a.js"]), null, false);
  ok(!g.ok, "gate: read-only stage claiming writes fails");
  g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes([]), null, false);
  ok(g.ok, "gate: read-only analysis stage passes with no claims");
}

// diff unknown (null) in write mode -> mandatory gate not met
{
  const g = gate(mkRun([]), mkStage("s1", "implementer"), "implementer", implRes(["src/a.js"]), null, true);
  ok(!g.ok, "gate: unreadable diff blocks the write result (unverified)");
}

// tester
{
  const noTests = { stageId: "s3", status: "pass", summary: "ok", evidence: [], unverified: [] };
  let g = gate(mkRun([]), mkStage("s3", "tester"), "tester", noTests, null, false);
  ok(!g.ok, "gate: tester without test evidence fails");

  const failedTest = { ...noTests, tests: [{ command: "npm test", exitCode: 1, status: "failed" }] };
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", failedTest, null, false);
  ok(!g.ok && !g.revisable, "gate: failed test blocks completion");

  const passed = { ...noTests, tests: [{ command: "npm test", exitCode: 0, status: "passed" }] };
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", passed, null, false);
  ok(!g.ok, "gate: a pass claim without a shell tool record fails");
  const native = [{ tool: "bash", state: { status: "completed", input: { command: "npm test" }, metadata: { exit: 0 } } }];
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", passed, null, false, native);
  ok(g.ok, "gate: a matching native exit-zero tool record passes");

  const skipped = { ...noTests, tests: [{ command: "npm test", exitCode: 0, status: "skipped" }] };
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", skipped, null, false);
  ok(!g.ok, "gate: skipped tests cannot satisfy required checks");

  // 2.x renames the bash tool "shell"; only trailing redirections may follow the reported command.
  const shellWrapped = [{ tool: "shell", state: { status: "completed", input: { command: "npm test 2>&1" }, metadata: { exit: 0 } } }];
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", passed, null, false, shellWrapped);
  ok(g.ok, `gate: a 2.x shell record with a trailing redirection matches the reported test (problems: ${g.problems.join("; ")})`);
  for (const command of ['npm test 2>&1; "EXIT=$LASTEXITCODE"', "npm test | tee out.log", "npm test && echo ok", "npm test || true", "npm test --silent", "npm test; npm test2"]) {
    g = gate(mkRun([]), mkStage("s3", "tester"), "tester", passed, null, false, [{ tool: "shell", state: { status: "completed", input: { command }, metadata: { exit: 0 } } }]);
    ok(!g.ok, `gate: a wrapped command (${command}) is not evidence for the reported test`);
  }
  ok(commandCovers("npm test", "npm test") && commandCovers("npm test", "npm test 2>&1") && commandCovers("npm test", "npm test > out.txt") && commandCovers("npm test", "npm test >> out.txt 2>&1"), "commandCovers: the exact command with trailing redirections");
  ok(!commandCovers("npm test", "npm test | cat") && !commandCovers("npm test", "npm test; true") && !commandCovers("npm test", "npm test && x") && !commandCovers("npm test", "npm test || x") && !commandCovers("npm test", "npm test -- a") && !commandCovers("npm test", ""), "commandCovers: pipes, ;, &&, ||, extra arguments never count");
  const shellFailed = [{ tool: "shell", state: { status: "completed", input: { command: "npm test" }, metadata: { exit: 1 } } }];
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", passed, null, false, shellFailed);
  ok(!g.ok, "gate: a non-zero shell exit is not passing evidence");
  const prefixOther = [{ tool: "shell", state: { status: "completed", input: { command: "npm test2" }, metadata: { exit: 0 } } }];
  g = gate(mkRun([]), mkStage("s3", "tester"), "tester", passed, null, false, prefixOther);
  ok(!g.ok, "gate: a different command sharing a prefix is not evidence for the reported test");
}

// reviewer requiredReview: native read evidence for every verified changed file
{
  const run = mkRun([
    mkStage("s1", "implementer", { status: "passed", verifiedChangedPaths: ["src/a.js"] }),
    mkStage("s4", "reviewer"),
  ]);
  const review = { stageId: "s4", status: "pass", summary: "reviewed", evidence: [{ kind: "file", ref: "src/a.js", observation: "read" }], findings: [], unverified: [] };
  let g = gate(run, mkStage("s4", "reviewer", { requiredReview: true }), "reviewer", review, null, false,
    [{ tool: "read", state: { status: "completed", input: { filePath: "src/a.js" } } }]);
  ok(g.ok, `gate: reviewer with 1.x read evidence (filePath) passes (problems: ${g.problems.join("; ")})`);
  g = gate(run, mkStage("s4", "reviewer", { requiredReview: true }), "reviewer", review, null, false,
    [{ tool: "read", state: { status: "completed", input: { path: "src/a.js" } } }]);
  ok(g.ok, `gate: reviewer with 2.x read evidence (path) passes (problems: ${g.problems.join("; ")})`);
  g = gate(run, mkStage("s4", "reviewer", { requiredReview: true }), "reviewer", review, null, false,
    [{ tool: "read", state: { status: "completed", input: { path: "src/other.js" } } }]);
  ok(!g.ok, "gate: reviewer missing a read of a changed file fails");
}

// reviewer
{
  const crit = { stageId: "s4", status: "pass", summary: "reviewed", findings: [{ severity: "critical", message: "data loss" }], unverified: [] };
  let g = gate(mkRun([]), mkStage("s4", "reviewer"), "reviewer", crit, null, false);
  ok(!g.ok && g.revisable, "gate: critical review finding is revisable");
  const warn = { ...crit, findings: [{ severity: "warning", message: "style" }] };
  g = gate(mkRun([]), mkStage("s4", "reviewer"), "reviewer", warn, null, false);
  ok(g.ok, "gate: warning-only review passes");
}

// planning scope bounds implementation writes
{
  const run = mkRun([
    mkStage("s0", "planner", { status: "passed", result: { scope: ["src/"], steps: [], acceptance: [] } }),
    mkStage("s1", "implementer"),
  ]);
  let g = gate(run, mkStage("s1", "implementer"), "implementer", implRes(["src/a.js"]), DIFF, true);
  ok(g.ok, `gate: change inside planning scope allowed (problems: ${g.problems.join("; ")})`);
  g = gate(run, mkStage("s1", "implementer"), "implementer", implRes(["docs/notes.md"]), [{ file: "docs/notes.md" }], true);
  ok(!g.ok, "gate: scope deviation stops the write");
}

{
  const stage = mkStage("s1", "implementer", { writePaths: ["src/a.js"] });
  const result = implRes(["src/a.js"]);
  const actualDiff = [{ file: "src/a.js" }, { file: "src/b.js" }];
  ok(!gate(mkRun([]), stage, "implementer", result, actualDiff, true).ok,
    "gate: claimed paths cannot hide an out-of-scope native change");
}

// planning gates
{
  let g = gate(mkRun([]), mkStage("s0", "planner"), "planner", { stageId: "s0", status: "pass", summary: "planned", scope: [], steps: ["a"], acceptance: ["b"] }, null, false);
  ok(!g.ok, "gate: planning stage with empty scope fails");
  g = gate(mkRun([]), mkStage("s0", "planner"), "planner", { stageId: "s0", status: "pass", summary: "planned", scope: ["src/"], steps: ["a"], acceptance: ["b"] }, null, false);
  ok(g.ok, "gate: complete planning result passes");
}

// P1-8: tester log tail in the handoff; P1-9: stage rules in every child prompt
{
  const longOut = "a" + "é".repeat(3000) + "b"; // 6002 bytes; a 4096-byte cut lands inside a character
  const passedT = { stageId: "s3", status: "pass", summary: "ok", evidence: [{ kind: "test", ref: "npm test", observation: "ran" }], unverified: [], tests: [{ command: "npm test", exitCode: 0, status: "passed" }] };
  const tester = mkStage("s3", "tester", { status: "passed", childID: "ses_t", result: passedT });
  const nativeOut = [{ id: "prt_9", sessionID: "ses_t", tool: "bash", state: { status: "completed", input: { command: "npm test" }, metadata: { exit: 0 }, output: longOut } }];
  gate(mkRun([]), tester, "tester", passedT, null, false, nativeOut);
  const run = mkRun([tester]);
  const text = mgr._handoff(run, mkStage("s4", "reviewer", { requiredReview: true }), "reviewer", false);
  const m = /output \(last (\d+) bytes\):\n([^]*?)\n(?=Rules:)/.exec(text);
  ok(m && Number(m[1]) <= 4096 && Buffer.byteLength(m[2]) <= 4096 && m[2].endsWith("b"), "handoff: tester output limited to the last 4096 bytes");
  ok(m && !m[2].includes("�") && /^é+b$/.test(m[2]), "handoff: multi-byte character is not split");
  ok(/command: npm test \| exit code: 0 \| full output: session ses_t, tool part prt_9/.test(text), "handoff: tester command, exit code and output reference present");

  const missing = mkStage("s3", "tester", { status: "passed", childID: "ses_t", result: passedT });
  gate(mkRun([]), missing, "tester", passedT, null, false, [{ id: "prt_1", sessionID: "ses_t", tool: "bash", state: { status: "completed", input: { command: "npm test" }, metadata: { exit: 0 } } }]);
  ok(mgr._handoff(mkRun([missing]), mkStage("s4", "implementer"), "implementer", true).includes("output not captured"), "handoff: missing native output says \"output not captured\"");

  const RULES = "Rules: do not ask for, switch to, or recommend another or a paid model";
  const REV = "Start from the task, acceptance criteria, actual diff and test evidence, without relying on the author's conversation history.";
  const rolesOk = ["planner", "implementer", "tester", "reviewer"].every((r) => mgr._handoff(mkRun([]), mkStage("s9", r), r, r === "implementer").includes(RULES));
  ok(rolesOk, "handoff: every child prompt contains the stage rules block");
  ok(mgr._handoff(mkRun([]), mkStage("s9", "reviewer"), "reviewer", false).includes(REV), "handoff: reviewer starts from primary evidence without the author's conversation");
  ok(!mgr._handoff(mkRun([]), mkStage("s9", "implementer"), "implementer", true).includes(REV), "handoff: implementer does not get the reviewer-only rule");
}

// P7-1: plan steps, evidence refs and open findings of passed dependency stages
{
  const FOOT = "Start from these references; do not re-scan the repository for what they already locate.";
  const planRes = {
    stageId: "s1", status: "pass", summary: "plan",
    scope: ["src"], acceptance: ["works"],
    steps: Array.from({ length: 15 }, (_, i) => `step-${i} ` + "x".repeat(300)),
    evidence: Array.from({ length: 14 }, (_, i) => ({ kind: "file", ref: `src/f${i}.js`, observation: "o".repeat(300) })),
    findings: [{ severity: "info", message: "info-only" }, ...Array.from({ length: 8 }, (_, i) => ({ severity: i % 2 ? "critical" : "warning", message: `finding-${i} ` + "m".repeat(300) }))],
    unverified: [],
  };
  const planner = mkStage("s1", "planner", { status: "passed", result: planRes });
  const impl = mkStage("s2", "implementer", { depends_on: ["s1"] });
  const text = mgr._handoff(mkRun([planner, impl]), impl, "implementer", true);
  ok(text.includes("step-0 ") && text.includes("step-11 ") && !text.includes("step-12 "), "refs: planner steps carried, at most 12");
  ok(text.includes("file src/f11.js - ") && !text.includes("src/f12.js"), "refs: evidence carried as kind ref - observation, at most 12");
  ok(!/o{121}/.test(text) && !/m{161}/.test(text) && !/x{201}/.test(text), "refs: observation, finding and step lengths bounded");
  ok(text.includes("[warning] finding-0") && text.includes("[critical] finding-1") && !text.includes("info-only") && !text.includes("finding-6"), "refs: only warning/critical findings, at most 6");
  ok(text.includes(FOOT), "refs: do-not-rescan line present");

  // oversized input: the block never exceeds its budget and keeps the footer
  const big = { ...planRes, steps: Array.from({ length: 12 }, (_, i) => `step-${i} ` + "x".repeat(190)),
    evidence: Array.from({ length: 12 }, (_, i) => ({ kind: "file", ref: "r".repeat(190) + i, observation: "o".repeat(120) })) };
  const bigPlanner = mkStage("s1", "planner", { status: "passed", result: big });
  const bt = mgr._handoff(mkRun([bigPlanner, impl]), impl, "implementer", true);
  const block = bt.slice(bt.indexOf("plan steps:"), bt.indexOf(FOOT) + FOOT.length);
  ok(block.length > 0 && block.length <= 4000 && bt.includes(FOOT), `refs: oversized input stays within the 4000-char budget (${block.length})`);
  ok(bt.includes("[warning] finding-0") && bt.includes("[critical] finding-5"), "refs: findings kept while least important items are dropped first");

  // no dependencies -> no block; a passed stage that is not a dependency is not used
  const lone = mkStage("s3", "implementer");
  const lt = mgr._handoff(mkRun([planner, lone]), lone, "implementer", true);
  ok(!lt.includes("plan steps:") && !lt.includes(FOOT) && !lt.includes("evidence references:"), "refs: stage without dependencies gets no block");
}

if (failed) {
  console.error(`\n${failed} gate test(s) FAILED`);
  process.exit(1);
}
console.log("\nall gate tests passed");
