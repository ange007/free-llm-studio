// fl-orchestrate / stage-gates.js
// Quality gates (spec 11.2): the child's diff and tool parts, path mapping, and the gate that decides whether a stage result passes.
// Moved out of runner.js unchanged: the methods are installed on RunManager.prototype (see the end of runner.js), so `this` is the RunManager.

import { isAbsolute, relative, sep } from "node:path";
import { PLANNING_ROLES } from "./roles.js";
import { TEST_LOG_MAX_ENTRIES, TEST_LOG_TAIL_BYTES, tailUtf8 } from "./handoffs.js";
import { commandCovers } from "./verification.js";

export const gateMethods = {
  async _childDiff(childID, messageID) {
    // OpenCode 1.19.5 returns an empty diff when messageID is omitted.
    if (typeof messageID !== "string" || !messageID) return null;
    try {
      const response = await this.v2.session.diff({ sessionID: childID, directory: this.directory, messageID });
      const diff = response?.data ?? response;
      return Array.isArray(diff) ? diff : null;
    } catch {
      return null;
    }
  },

  async _childToolParts(childID) {
    try {
      const response = await this.v2.session.messages({ sessionID: childID, directory: this.directory, limit: 64 });
      const messages = response?.data ?? response;
      if (!Array.isArray(messages)) return [];
      return messages.flatMap((message) => message?.info?.role === "assistant" &&
        message.info.sessionID === childID && Array.isArray(message.parts) ? message.parts : [])
        .filter((part) => part?.type === "tool" && part.sessionID === childID);
    } catch {
      return [];
    }
  },

  _worktreePath(file) {
    if (typeof file !== "string") return "";
    return (isAbsolute(file) ? relative(this.worktree, file) : file).split(sep).join("/");
  },

  _projectPath(file) {
    if (typeof file !== "string" || !file || file.includes("\0") || isAbsolute(file) || /^[A-Za-z]:|^\\\\/.test(file)) return false;
    const parts = file.replaceAll("\\", "/").split("/");
    return !parts.some((part) => part === ".." || !part);
  },

  _gate(run, stage, role, result, diff, isWrite, nativeParts = []) {
    const problems = [];
    const unverified = [];
    if (result.status === "blocked") {
      problems.push("stage reported blocked");
      if (typeof result.summary === "string") problems[0] += `: ${result.summary.slice(0, 200)}`;
      return { ok: false, problems, revisable: false };
    }
    const changesRequested = result.status === "changes";
    if (changesRequested && !isWrite) {
      problems.push("stage reported changes");
      return { ok: false, problems, revisable: true };
    }
    if (PLANNING_ROLES.has(role)) {
      if (!Array.isArray(result.scope) || !result.scope.length) problems.push("planning gate: scope empty");
      if (!Array.isArray(result.acceptance) || !result.acceptance.length) problems.push("planning gate: acceptance empty");
      for (const u of result.unverified ?? []) unverified.push(u);
    }
    if (role === "implementer") {
      if (isWrite) {
        const claimed = Array.isArray(result.changedPaths) ? result.changedPaths : [];
        if (diff === null) {
          problems.push("diff evidence unavailable - result marked unverified, mandatory gate not met");
          return { ok: false, problems, revisable: false };
        }
        if (claimed.length === 0 && diff.length === 0 && !stage.optionalWrites) {
          problems.push("no changes reported and no diff found - nothing verified");
          return { ok: false, problems, revisable: false };
        }
        if (claimed.length > 0 && Array.isArray(diff) && diff.length === 0) {
          problems.push("changedPaths reported but session diff is empty - claim not verified");
          return { ok: false, problems, revisable: false };
        }
        const files = new Set(diff.map((entry) => this._worktreePath(entry?.file)));
        if (claimed.length !== files.size || claimed.some((path) => !this._projectPath(path) || !files.has(path))) {
          problems.push(claimed.length === 0
            ? "session diff contains changes the stage did not report"
            : "reported changes do not match native session diff");
        }
        if ([...files].some((path) => !this._projectPath(path))) {
          problems.push("native session diff contains a file outside the project");
        }
        // Planning scope bounds implementation writes (defense in depth: the
        // session permission ruleset is the primary boundary, the gate is the audit).
        const scope = run.stages.flatMap((entry) =>
          entry.role === "planner" && entry.status === "passed" && Array.isArray(entry.result?.scope)
            ? entry.result.scope.filter((s) => typeof s === "string" && s.length > 0) : []);
        if (scope.length && files.size > 0 && !stage.optionalWrites) {
          const inScope = (path) => scope.some((s) =>
            path === s || path.startsWith(s.endsWith("/") ? s : s + "/"));
          const out = [...files].filter((path) => path && !inScope(path));
          if (out.length) problems.push(`changes outside planning scope: ${out.slice(0, 4).join(", ")}`);
        }
        if (problems.length === 0) {
          stage.verifiedChangedPaths = [...new Set([...(stage.verifiedChangedPaths ?? []), ...files])];
          // P8-5: size of the native diff; lines are unknown (null) unless every entry reports additions/deletions.
          const counted = diff.every((entry) => Number.isFinite(entry?.additions) && Number.isFinite(entry?.deletions));
          stage.diffStats = { files: files.size, lines: counted ? diff.reduce((n, entry) => n + entry.additions + entry.deletions, 0) : null };
        }
        if (changesRequested) {
          const revisable = problems.length === 0;
          problems.push("stage reported changes");
          return { ok: false, problems, revisable };
        }
      } else {
        const claimed = Array.isArray(result.changedPaths) ? result.changedPaths : [];
        if (claimed.length > 0) {
          problems.push("read-only stage claims changedPaths - not possible without write mode");
          return { ok: false, problems, revisable: false };
        }
      }
    }
    if (role === "tester") {
      stage.testLogs = [];
      const tests = Array.isArray(result.tests) ? result.tests : [];
      // OpenCode 1.x named the shell tool "bash"; 2.x renamed it "shell".
      const native = [];
      for (const part of nativeParts) {
        if (part.tool !== "bash" && part.tool !== "shell") continue;
        const state = part.state;
        if (!this._isConfiguredTest(state?.input)) continue;
        native.push({
          command: state.input.command,
          passed: state.status === "completed" && state.metadata?.exit === 0,
        });
        // P1-8/P6-2: keep the exit code and the output tail for later stages; persisted with the run (tails <= 4096 bytes).
        const output = typeof state.output === "string" ? state.output : typeof state.metadata?.output === "string" ? state.metadata.output : null;
        if (stage.testLogs.length >= TEST_LOG_MAX_ENTRIES) stage.testLogs.shift();
        stage.testLogs.push({
          command: String(state.input.command).slice(0, 1000),
          exit: Number.isInteger(state.metadata?.exit) ? state.metadata.exit : null,
          tail: output === null ? null : tailUtf8(output, TEST_LOG_TAIL_BYTES),
          ref: `session ${part.sessionID ?? stage.childID ?? "?"}, tool part ${part.id ?? part.callID ?? "?"}`,
        });
      }
      // A native command is evidence for a reported command only when it IS that command, optionally followed by trailing
      // redirections (2>&1, > file, >> file): no pipe, ;, &&, || and no extra argument (commandCovers).
      const matches = (reported) => native.filter((entry) => commandCovers(reported, entry.command));
      const reported = new Set(tests.map((test) => test.command));
      const planCommands = this._planCommands(run);
      if (!tests.length) {
        // Only the discover-or-report tester (no plan commands) may have nothing to list, and only with a reason and no native command run.
        if (planCommands.length || native.length || typeof result.noTestsReason !== "string" || !result.noTestsReason.trim()) {
          problems.push("tester gate: checks require matching native exit-zero evidence; failed commands must be resolved");
        } else {
          (Array.isArray(result.unverified) ? result.unverified : (result.unverified = [])).push(`no automated checks ran: ${result.noTestsReason.slice(0, 200)}`);
          unverified.push(result.unverified.at(-1));
        }
      } else if (reported.size !== tests.length || tests.some((test) =>
        test.status !== "passed" || test.exitCode !== 0 || !matches(test.command).some((entry) => entry.passed)
      ) || native.some((entry) => !entry.passed)) {
        problems.push("tester gate: checks require matching native exit-zero evidence; failed commands must be resolved");
      }
      // Every plan command needs its own native exit-zero evidence: the exact command (trailing redirections allowed only).
      for (const command of planCommands) {
        const hit = native.some((entry) => entry.passed && commandCovers(command, entry.command));
        if (!hit) problems.push(`tester gate: plan command has no native exit-zero evidence: ${command.slice(0, 160)}`);
      }
      // The configured lint commands are part of the checks: each needs its own native exit-zero evidence too.
      for (const command of this.lintCommands) {
        if (!native.some((entry) => entry.passed && commandCovers(command, entry.command))) problems.push(`tester gate: lint command has no native exit-zero evidence: ${command.slice(0, 160)}`);
      }
    }
    if (stage.requiredReview) {
      const expected = run.stages.flatMap((entry) => entry.verifiedChangedPaths ?? []);
      // 1.x read input is "filePath"; 2.x renamed the field to "path".
      const inspected = new Set(nativeParts.filter((part) =>
        part.tool === "read" && part.state?.status === "completed"
      ).map((part) => this._worktreePath(part.state.input?.filePath ?? part.state.input?.path)));
      if (!expected.length || expected.some((path) => !inspected.has(path)) || !result.evidence?.length) {
        problems.push("independent review has no native inspection evidence for every changed file");
      }
    }
    if (role === "reviewer" || stage.requiredReview) {
      for (const f of result.findings ?? []) {
        if (f.severity === "critical") {
          problems.push(`reviewer critical finding: ${String(f.message).slice(0, 200)}`);
          return { ok: false, problems, revisable: true };
        }
      }
    }
    return { ok: problems.length === 0, problems, revisable: false, unverified };
  },
};
