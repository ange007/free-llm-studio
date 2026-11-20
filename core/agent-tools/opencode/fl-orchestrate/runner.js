// fl-orchestrate / runner.js
// Managed run execution (spec 7.3, 8, 9, 11, 12).
//
// Responsibilities and limits, kept minimal on purpose:
//   - one Assessment per root brief (the AssessmentClient does the HTTP)
//   - in-memory run record keyed by workspaceIdentity + parentSessionID + rootMessageID
//   - topological stage execution, <= parallelReadStages concurrent read-only children,
//     exactly one managed writer per workspace
//   - technical fallback: at most one confirmed alternate free lane per stage
//   - quality escalation: at most maxQualityRevisions targeted revisions
//   - paid stages are selected only from a verified capability snapshot and a
//     bounded per-run paid child-session budget
//   - cancellation: abort every active child, terminal state, replay blocked
//   - 30-minute sweep of finished records; dispose with a bounded deadline
//
// The runner never calls permission.reply, never runs shell itself, and treats
// assessment/child output strictly as data.

import { randomUUID } from "node:crypto";
import { RunStore } from "./run-store.js";
import { normalizeModelFamily, normalizeRoutes, searchLanes, stageCandidates, tierDifficulty } from "./routes.js";
import { classifyChildError } from "./errors.js";
import { BAND_ORDER, PaidCounters, PAID_DENY_REASON, addUsage, allowedBands, applyChildUsage, bandOf, cacheLine, childUsage, consentDecision, costProblem, isPaidBand, markPaidCostUnknown, paidLimitProblem, restrictiveChanges, startBand, takeReservation, usd } from "./paid-policy.js";
import { countAffectedFiles } from "./assessment.js";
import { collectProjectFacts } from "./project-facts.js";
import { canonicalDirectory, workspaceFingerprint } from "./workspace-state.js";
import { isAbsolute, join, relative, resolve, sep } from "node:path";
import {
  ERR,
  parseEnvelope,
  parsePlainMessage,
  ENVELOPE_MARKER,
  validateAssessmentDocument,
  validateCapabilitySnapshot,
  laneCapability,
  validateStageResult,
  extractFinalJson,
  workspaceIdentity,
  mergeLimits,
  isTestCommand,
  laneBand,
  effectiveEscalation,
  paidAllowed,
  assessmentQuestions,
  classificationFromAnswers,
  classificationConflict,
  taskInfoOf,
} from "./contracts.js";

import { EXEC_ROLES, PERMISSION_ALIASES, PLANNING_ROLES, ROLE_AGENTS, WRITE_ROLES } from "./roles.js";
import { handoffMethods, HANDOFF_MAX_CHARS, TEST_LOG_MAX_ENTRIES, TEST_LOG_TAIL_BYTES, stageContractRule, stageRules, tailUtf8 } from "./handoffs.js";
import { questionMethods, roundMarker } from "./questions.js";
import { guardMethods } from "./guards.js";
import { researchMethods } from "./research.js";
import { commandCovers, verificationMethods } from "./verification.js";
// Kept importable from runner.js (tests and callers use these names).
export { DIALOG_SKILL_RULE, planDetailInstruction, stageContractRule } from "./handoffs.js";
export { readQuestionToolPart, roundMarker } from "./questions.js";
export { commandCovers } from "./verification.js";
export { ROLE_AGENTS };

// Conservative capability floor (spec 8.1): managed children are tool-using.
export const CAP_FLOOR = Object.freeze({ contextTokens: 8192, outputTokens: 2048, toolCall: true });

// Roles whose children need no tools (P2-10): the toolCall floor is dropped, context/output floors stay.
const TEXT_ONLY_ROLES = new Set(["reporter"]);
export const capFloorFor = (stage) => ({ ...CAP_FLOOR, toolCall: !TEXT_ONLY_ROLES.has(stage?.role) });

const TERMINAL = new Set(["done", "failed", "blocked", "cancelled"]);
// States in which the run clock is paused and no mutation lock is held: the run waits for the user.
const WAITING = new Set(["awaiting_escalation", "awaiting_answer"]);
// onFreeUnavailable = subscription: when every free route reports a Retry-After shorter than this, the stage waits
// instead of moving to the subscription.
export const FREE_SHORT_RETRY_AFTER_MS = 20_000;
const CARRY_PATCH_MAX = 6000;
const CARRY_FILES_MAX = 50;

// Effective band of a stage; records written before bands existed only carry priceClass.

// Seconds or HTTP-date `retry-after` header of a child error, in ms, or null when unknown.
function retryAfterMs(error, nowMs) {
  const headers = error?.data?.responseHeaders;
  if (!headers || typeof headers !== "object") return null;
  const key = Object.keys(headers).find((name) => name.toLowerCase() === "retry-after");
  const raw = key === undefined ? undefined : String(headers[key]).trim();
  if (!raw) return null;
  if (/^\d+(\.\d+)?$/.test(raw)) return Math.round(Number(raw) * 1000);
  const at = Date.parse(raw);
  return Number.isNaN(at) ? null : Math.max(0, at - nowMs);
}
const RECORD_TTL_MS = 30 * 60 * 1000;
const COORDINATOR_FIX = "Set the fl-coordinator agent's model to a free lane (default: <providerId>/plan-free) in the OpenCode agent settings.";
const DISPOSE_DEADLINE_MS = 5000;
// P1-8: tester log tails travel in their own bounded block; exit-code headers are never dropped.
// P4-1: images attached to the /fl-run message. At most 8, total encoded size (data URLs) <= 10 MB.
const MAX_IMAGES = 8;
const MAX_IMAGE_BYTES = 10 * 1024 * 1024;

// Image file parts of the user message -> { images: [{type:"file", mime, url, filename}], notes: [string] }.
export function collectImages(parts) {
  const images = [];
  const notes = [];
  let total = 0;
  for (const p of Array.isArray(parts) ? parts : []) {
    if (!p || p.type !== "file" || typeof p.mime !== "string" || !p.mime.toLowerCase().startsWith("image/") || typeof p.url !== "string" || !p.url) continue;
    if (images.length >= MAX_IMAGES) { notes.push(`image skipped: more than ${MAX_IMAGES} images attached`); continue; }
    if (total + p.url.length > MAX_IMAGE_BYTES) { notes.push(`image skipped: total image size would exceed ${MAX_IMAGE_BYTES / 1048576} MB`); continue; }
    total += p.url.length;
    images.push({ type: "file", mime: p.mime, url: p.url, ...(typeof p.filename === "string" ? { filename: p.filename.slice(0, 200) } : {}) });
  }
  return { images, notes };
}

// ---------------------------------------------------------------------------
// Permission rulesets (session-level, v2 PermissionRuleset = array of
// {permission, pattern, action}). Last matching rule wins. These are the
// restrictive defaults; native user permissions are never weakened.
// ---------------------------------------------------------------------------

const rule = (permission, action, pattern = "*") => ({ permission, pattern, action });
// Each plugin rule is emitted under both the 1.x and the 2.x permission name (PERMISSION_ALIASES), the new one right
// after the old one, so the rule order (last match wins) is the same on 1.x and 2.x; a name the running version does not
// know never matches anything.
const withAliases = (rules) => rules.flatMap((entry) => (Object.hasOwn(PERMISSION_ALIASES, entry.permission)
  ? [entry, { ...entry, permission: PERMISSION_ALIASES[entry.permission] }]
  : [entry]));

export function rulesetFor(role, mode, writePaths = [], nativePermission = [], testCommands = [], skills = []) {
  const write = mode === "write" && WRITE_ROLES.has(role);
  const exec = EXEC_ROLES.has(role);
  // OpenCode evaluates native agent rules first. Do not add grants here:
  // doing so would override native path-specific asks/denials. Only narrow
  // permissions for the stage's role; file/command choice is project-specific.
  const rs = [...nativePermission];
  if (!write) rs.push(rule("edit", "deny"));
  if (!exec && !write) rs.push(rule("bash", "deny"));
  // OpenCode 2.x "execute" (code mode) runs model-written code that calls other tools; a stage that does not write has
  // read/grep/glob for everything it needs, so it gets no second way to reach tools it is denied.
  if (!write) rs.push(rule("execute", "deny"));
  rs.push(rule("task", "deny"));
  rs.push(rule("todowrite", "deny"));
  rs.push(rule("skill", "deny"));
  // generation.stageSkills: the listed skills of this role are allowed AFTER the deny (last matching rule wins) and
  // BEFORE the native denials re-appended below, so a native deny of a skill still wins.
  for (const name of Array.isArray(skills) ? skills : []) rs.push(rule("skill", "allow", name));
  rs.push(rule("fl_orchestrate", "deny"));
  // testCommands is an exact-match allowlist for the tester only: no wildcard can be in the list (isTestCommand), so each
  // rule matches exactly one command string. Placed before the native denials re-appended below, so those still win.
  // Every other command (plan-provided or not) keeps the native decision, normally "ask". The write implementer gets no
  // bash grant at all.
  if (role === "tester") {
    for (const command of Array.isArray(testCommands) ? testCommands : []) if (isTestCommand(command)) rs.push(rule("bash", "allow", command));
  }
  // Questions go through the coordinator (planner questions arrive in the StageResult), never through the native tool.
  rs.push(rule("question", "deny"));
  // Session rules come after agent rules in OpenCode. Keep native denials
  // last so a narrowed session grant cannot override them.
  rs.push(...nativePermission.filter((entry) => entry.action === "deny"));
  // The leading copy of the native rules stays as OpenCode gave it; everything the plugin adds gets the 2.x aliases.
  return [...rs.slice(0, nativePermission.length), ...withAliases(rs.slice(nativePermission.length))];
}

export class RunManager {
  /**
   * @param {object} deps
   *   client: legacy SDK client (input.client) - message lookup
   *   v2client: v2 SDK client bound to the same server (session ops with permission)
   *   directory, worktree: workspace identity
   *   config: validated plugin config
   *   assessment: AssessmentClient | null
   *   capabilitySnapshot: parsed snapshot object | null
   *   now, log: injectable for tests
   */
  constructor(deps) {
    this.client = deps.client;
    this.v2 = deps.v2client;
    this.directory = deps.directory;
    this.worktree = deps.worktree;
    this.workspace = canonicalDirectory(deps.worktree || deps.directory || process.cwd());
    this.store = deps.store === false ? null : deps.store ?? new RunStore({ workspace: this.workspace, directory: deps.directory });
    this.config = deps.config;
    // Optional user conversation language (plugin config or the shared GUI
    // settings profile). Empty means "mirror the task text's language".
    this.language = typeof deps.config?.language === "string" ? deps.config.language.trim() : "";
    this.limits = mergeLimits(deps.config);
    this.assessment = deps.assessment ?? null;
    this.snapshot = deps.capabilitySnapshot ?? null;
    this.now = deps.now ?? (() => Date.now());
    this.log = deps.log ?? (() => {});
    this.providerId = deps.config?.generation?.providerId ?? "free-llm";
    this.lanes = { ...(deps.config?.generation?.lanes ?? {}) };
    this.laneProviders = { ...(deps.config?.generation?.laneProviders ?? {}) };
    // Optional async () => ({ snapshot, lanes }): re-reads the capability cards when a paid escalation is approved.
    this.notify = typeof deps.notify === "function" ? deps.notify : null;
    this.refreshSnapshot = typeof deps.refreshSnapshot === "function" ? deps.refreshSnapshot : null;
    // Optional () => latest validated config (the saved settings) or null. Only its RESTRICTIVE subset is applied to this
    // manager, before every paid dispatch/consent (see applyRestrictive).
    this.liveSettings = typeof deps.liveSettings === "function" ? deps.liveSettings : null;
    this.directCapabilities = deps.directCapabilities ?? {};
    // lane -> variant IDs the host catalog lists for that lane's model [P8-7].
    this.modelVariants = deps.modelVariants ?? {};
    // lane -> { input, cacheRead } USD per 1M tokens from the host catalog; absent = unknown (no savings estimate).
    this.lanePrices = deps.lanePrices ?? {};
    this.roleAlternates = deps.config?.generation?.roleAlternates ?? {};
    this.capMaxAgeSec = deps.config?.generation?.capabilityMaxAgeSec ?? 86400;
    this.testCommands = [...new Set((deps.config?.testCommands ?? []).filter(isTestCommand))];
    // Exact allowlist of lint/quick-check commands (same safety rules as testCommands): the tester may run them without a prompt and a
    // run's checks must pass them before the reviewer is dispatched.
    this.lintCommands = [...new Set((deps.config?.lintCommands ?? []).filter(isTestCommand))];
    this.stageSkills = deps.config?.generation?.stageSkills ?? {};

    /** @type {Map<string, object>} runKey -> run record */
    this.runs = new Map();
    /** @type {Map<string, string>} workspace -> runId holding the write slot */
    this.writers = new Map();
    this._mutationTokens = new Map();
    // Per-manager UTC-day paid counter, used only when there is no run store (the store counter is shared).
    this.counters = new PaidCounters(() => this.store, () => this.now());
    this._executing = new Set();
    this.activeRuns = 0;
    this._sweeper = null;
    this._disposed = false;
    this._sweep();
    if (typeof this._sweeper.unref === "function") this._sweeper.unref?.();
  }

  _sweep() {
    const tick = () => this._sweepOnce();
    this._sweeper = setInterval(tick, 1000);
    if (typeof this._sweeper.unref === "function") this._sweeper.unref();
  }

  _sweepOnce() {
    const t = this.now();
    for (const [key, run] of this.runs) {
      if (!TERMINAL.has(run.state) && !run._restored && this.store?.cancelRequested(key, run.runId)) {
        void this._cancel(run, "cancel requested by another chat/process").then(() => this._persist(run)).catch(() => {});
      }
      if (TERMINAL.has(run.state) && t - run.updatedAt > RECORD_TTL_MS) this.runs.delete(key);
    }
  }

  // -------------------------------------------------------------------------
  // Tool entry points
  // -------------------------------------------------------------------------

  async start(ctx, toolArgs) {
    if (!this.store) return this._start(ctx, toolArgs);
    const scope = await this._checkScope(ctx, toolArgs, "run");
    if (!scope.ok) return this._refusal(scope.code, scope.message, {});
    if (scope.parsed?.plain) {
      // A plain message typed while the run waits for answers IS the answer (free text, applied to every open question).
      this._loadStored();
      const waiting = this._awaitingAnswerRun(ctx.sessionID);
      if (waiting) return this._answerEntry(ctx, waiting, scope.parsed.task);
    }
    const key = `${this.workspace}|${ctx.sessionID}`;
    const claim = this.store.acquire("run", key, scope.rootMessageID);
    if (!claim) return this._refusal(ERR.RUN_CONFLICT, scope.parsed?.plain ? this._plainActiveMessage(ctx.sessionID) : "This chat has an active or interrupted run. Open the run monitor to inspect or recover it.", {});
    this._executing.add(ctx.sessionID);
    try {
      this._loadStored();
      return await this._start(ctx, toolArgs);
    } finally {
      this._executing.delete(ctx.sessionID);
      this.store.release(claim);
    }
  }

  async _start(ctx, toolArgs) {
    if (!this._enabled()) return this._refusal(ERR.DISABLED, "fl_orchestrate is disabled in the plugin config (enabled: false).", {});
    const scope = await this._checkScope(ctx, toolArgs, "run");
    if (!scope.ok) return this._refusal(scope.code, scope.message, {});
    const envelope = scope.parsed;
    if (envelope.templateUnfilled) {
      return this._refusal(ERR.TEMPLATE_UNFILLED, "the /fl-run command template was not substituted: the envelope still carries an unfilled {{...}} placeholder, so no task exists to run. Send the task as the /fl-run command argument and run /fl-run again.", {});
    }

    // The coordinator must run on a guaranteed-free lane: its own tokens are outside every paid limit.
    const coordinator = this._coordinatorStatus(scope.coordinator);
    if (coordinator.free === false && !envelope.dry) {
      this._syncRestrictive();
      if (!this._paidAllowed()) {
        return this._refusal(ERR.COORDINATOR_NOT_FREE, `${coordinator.text} Paid models is Never, so no run was started. ${COORDINATOR_FIX}`, {});
      }
    }

    const runKey = `${this.workspace}|${ctx.sessionID}|${scope.rootMessageID}`;
    const existing = this.runs.get(runKey);
    if (existing) {
      // Repeated tool call for the same user message: report state, no duplicate run.
      return this._report(existing, "run already exists for this message; no new run started");
    }
    if (envelope.plain) {
      const waiting = this._awaitingAnswerRun(ctx.sessionID);
      if (waiting) return this._answerEntry(ctx, waiting, envelope.task);
    }
    if (this._hasActiveRunInParent(ctx.sessionID)) {
      return this._refusal(ERR.RUN_CONFLICT, envelope.plain ? this._plainActiveMessage(ctx.sessionID) : "one active run per parent session; finish or cancel it first", {});
    }

    const run = {
      runId: `fl-${randomUUID()}`,
      state: "assessing",
      workspace: this.workspace,
      parentSessionID: ctx.sessionID,
      rootMessageID: scope.rootMessageID,
      task: envelope.task,
      mode: envelope.write ? "write" : "read",
      plainMessage: envelope.plain === true,
      strategy: null,
      stages: [],
      order: [],
      assessment: null,
      paidDispatches: 0,
      costUsd: 0,
      costUnknown: false,
      paidCostUnknown: 0,
      pausedMs: 0,
      analysis: null,
      diagnostics: [],
      startedAt: this.now(),
      updatedAt: this.now(),
      activeChildren: new Map(),
      qualityRevisions: 0,
      _abort: null,
      _cancelRequested: false,
      executionConfig: this._executionConfig(),
      checkpointFingerprint: this.store ? workspaceFingerprint(this.worktree) : null,
    };
    // P4-1: the image bytes stay in memory (never in the run record); the record keeps only how many existed.
    if (scope.images?.length) { run._images = scope.images; run.imageCount = scope.images.length; }
    if (scope.imageNotes?.length) run.diagnostics.push(...scope.imageNotes);
    if (coordinator.free === false) run.coordinatorWarning = `${coordinator.text} ${COORDINATOR_FIX}`.slice(0, 600);
    // /fl-run --dry [P8-3]: the run lives in memory only (never persisted), creates no child session and asks nothing.
    if (envelope.dry) { run._dry = true; run.dry = true; }
    this.runs.set(runKey, run);
    this._persist(run);
    this.activeRuns++;
    if (ctx.abort && typeof ctx.abort.addEventListener === "function") {
      run._abort = ctx.abort;
      if (ctx.abort.aborted) {
        await this._cancel(run, "user cancellation");
        this.activeRuns--;
        return this._report(run, "cancelled before assessment");
      }
      ctx.abort.addEventListener("abort", () => this._cancel(run, "user cancellation"), { once: true });
    }

    // Exactly one assessment per root brief (spec 7.3, 11 step 2); a classification the user answered adds one more.
    const assessRes = await this._assess(run);
    if (run._cancelRequested) {
      this.activeRuns--;
      return this._report(run, "cancelled during assessment");
    }
    const applied = this._applyAssessment(run, assessRes);
    if (applied.report) {
      this.activeRuns--;
      return applied.report;
    }
    if (applied.reassess) {
      // Mode recommended (or the question rounds are used up): the recommended answers were taken as assumptions.
      const again = await this._reassess(run);
      if (again.report) {
        this.activeRuns--;
        return again.report;
      }
    }

    run.state = "running";
    try {
      await this._executePlan(run);
    } catch (e) {
      run.state = "failed";
      run.diagnostics.push(`runner error: ${String(e?.message ?? e).slice(0, 300)}`);
    }
    this.activeRuns--;
    this._releaseWriter(run);
    return this._report(run);
  }

  // The context sent with the assessment request: counts and enums only (never names, paths or contents).
  _assessContext(run, classification = null) {
    const affected = countAffectedFiles(run.task, this.workspace);
    const project = collectProjectFacts(this.workspace, { filesAffected: affected });
    return {
      ...(affected > 0 ? { affected_files: affected } : {}),
      ...(run.imageCount > 0 ? { has_images: true } : {}),
      ...(project ? { project } : {}),
      ...(classification ? { classification } : {}),
    };
  }

  async _assess(run, classification = null) {
    if (!this.assessment) return { ok: false, degraded: true, code: ERR.ASSESSMENT_UNAVAILABLE, message: "assessment client not configured" };
    const context = this._assessContext(run, classification);
    return this.assessment.assess({ task: run.task, mode: this.config?.assessment?.mode ?? "model", ...(Object.keys(context).length ? { context } : {}) });
  }

  // Everything between an Assessment answer and the first dispatch. Returns { report } when the run stops here (blocked,
  // failed, asking, dry report), { reassess: true } when the classification questions were answered by assumptions and
  // the door must be asked again, else {} and the caller executes the plan.
  _applyAssessment(run, assessRes) {
    run.assessment = {
      mode: this.config?.assessment?.mode ?? "model",
      ok: assessRes.ok,
      cached: assessRes.cached === true,
      fallbackUsed: assessRes.doc?.metadata?.fallback_used === true,
      code: assessRes.code,
      message: assessRes.message,
      diagnostics: assessRes.diagnostics ?? {},
    };
    if (!assessRes.ok) {
      run.state = "blocked";
      if (assessRes.code === ERR.CLASSIFIER_UNAVAILABLE) {
        // Mode model without a configured classifier: a clear stop. No heuristic fallback is used behind the user's back.
        run.diagnostics.push(`the task classifier is not available on the assessment server (${assessRes.code})`);
        return { report: this._report(run, "the task classifier is not configured on the assessment server (CLASSIFIER_UNAVAILABLE): no heuristic fallback was used and nothing ran. Configure the classifier on the free-llm server, or change assessment.mode to heuristic in the \"assessment\" block of the fl-orchestrate plugin options in opencode.jsonc (it is not a settings-profile value) to run without it") };
      }
      if (assessRes.code === ERR.INVALID_REQUEST && run.classification) {
        // The door refused the user's classification itself (for example kind and writes contradict each other): say so and
        // ask the two questions again instead of calling it "assessment unavailable".
        return this._reaskClassification(run, ["kind", "writes"], classificationConflict(run.classification) ?? "the assessment server rejected this combination of task kind, change files and difficulty");
      }
      // Spec 12: assessment unavailable + free generation available -> manual mode.
      // No local duplicate of Task Assessment, no automatic edits.
      run.diagnostics.push(`assessment unavailable (${assessRes.code}): ${assessRes.message}`);
      return { report: this._report(run, "assessment unavailable - managed run blocked; native free path available") };
    }

    const docCheck = validateAssessmentDocument(assessRes.doc);
    if (!docCheck.ok) {
      run.state = "failed";
      run.diagnostics.push("assessment document rejected");
      return { report: this._report(run, "assessment document failed validation") };
    }
    const taskInfo = taskInfoOf(assessRes.doc);
    if (taskInfo) run.taskInfo = taskInfo;

    // The door could not decide what the task is (needs_input): it sends three blocking questions and one placeholder
    // stage. The placeholder never runs; the run waits for the user's classification and asks the door again.
    if (taskInfo?.needsInput) {
      run.stages = [];
      run.order = [];
      if (run._dry) {
        run.state = "done";
        return { report: this._report(run, "dry run: the assessment needs your classification of the task (kind / change files / difficulty); a real run would ask you") };
      }
      if ((run.assessmentRounds ?? 0) >= this.limits.maxReassessments) {
        run.state = "blocked";
        run.diagnostics.push("the assessment still could not classify the task after the user's answers");
        return { report: this._report(run, "the task could not be classified even with your answers; start a new run with a clearer brief") };
      }
      const questions = assessmentQuestions(assessRes.doc);
      if (!questions.length) {
        run.state = "blocked";
        return { report: this._report(run, "the assessment needs a classification but sent no question to ask") };
      }
      run.classificationQuestions = questions.map((q) => ({ ...q }));
      run.classificationPartial = null;
      run.classificationReasks = 0;
      run.awaitingClassification = true;
      // Classification questions are NEVER assumed (not even with questions.mode recommended): only the user can say what the task is.
      const routed = this._routeQuestions(run, questions, { always: true });
      if (routed === "exhausted") {
        run.state = "blocked";
        run.awaitingClassification = false;
        run.diagnostics.push("the classification questions could not be asked (the question rounds of this run are used up)");
        return { report: this._report(run, "the task could not be classified: the question rounds of this run are used up and a classification is never assumed; start a new run with a clearer brief") };
      }
      if (routed === "wait") return { report: this._report(run, "the assessment needs you to classify the task before execution") };
      return { reassess: true };
    }
    run.awaitingClassification = false;

    // Blocking missing_information becomes questions (state awaiting_answer, or assumptions in mode recommended).
    // A dry run, or a document whose questions cannot be shown, keeps the old terminal "blocked".
    let docQuestions = [];
    if (docCheck.blocked) {
      docQuestions = run._dry ? [] : assessmentQuestions(assessRes.doc);
      if (!docQuestions.length) {
        run.state = "blocked";
        return { report: this._report(run, "assessment requires clarification before execution") };
      }
    }

    // A plain message to fl-coordinator reads unless the user typed --write or the assessment says the task changes files
    // (task.writes === true). /fl-run keeps its flag as typed.
    if (run.plainMessage && run.mode !== "write") {
      if (taskInfo?.writes === true) {
        run.mode = "write";
        run.writeNote = "write mode: the assessment says this task changes files";
      } else {
        run.writeNote = `read-only run${taskInfo?.kind ? ` (task kind: ${taskInfo.kind})` : ""}: the assessment did not say the task changes files. To let it edit files, send the message again starting with --write`;
      }
    }

    run.strategy = docCheck.strategy;
    // L1/L2 inputs (00-architecture 4): only the two numbers the level depends on are kept.
    run.analysis = { risk: assessRes.doc.analysis.risk, complexity: assessRes.doc.analysis.complexity, scope: assessRes.doc.analysis.scope };
    const plan = this._completeWritePlan(run, docCheck);
    run.order = plan.order;
    run.stages = plan.stages.map((s) => ({
      ...s,
      role: s.role,
      depends_on: s.depends_on ?? [],
      status: "pending",
      childID: null,
      attempt: 0,
      lane: null,
      agent: null,
      result: null,
      errors: [],
      qualityFailures: {},
      approvedBands: [],
    }));

    if (run.stages.length > this.limits.maxStages) {
      run.state = "blocked";
      return { report: this._report(run, "plan exceeds stage limit") };
    }

    // Admission (spec 8 order): capabilities and lane mapping first, for every stage.
    const admission = this._admitAll(run);
    if (run._dry) {
      run.state = "done";
      return { report: this._dryReport(run, admission) };
    }
    if (!admission.ok) {
      run.state = "blocked";
      run.diagnostics.push(...admission.problems);
      return { report: this._report(run, "stage admission failed") };
    }
    if (docQuestions.length && this._routeQuestions(run, docQuestions) === "wait") {
      return { report: this._report(run, "the assessment needs your answers before execution") };
    }
    return {};
  }

  // The user answered the classification questions (or the recommended options were assumed): ask the door once more with
  // context.classification. Returns { report } when the run stops, { reassess: true } when it must ask again, else {}.
  async _reassess(run) {
    run.assessmentRounds = (run.assessmentRounds ?? 0) + 1;
    run.awaitingClassification = false;
    const answers = (run.answers ?? []).filter((entry) => entry.askedBy === "assessment" && entry.source !== "assumption");
    const partial = run.classificationPartial;
    const classification = partial && partial.kind && typeof partial.writes === "boolean" && partial.difficulty && !classificationConflict(partial)
      ? { kind: partial.kind, writes: partial.writes, difficulty: partial.difficulty }
      : classificationFromAnswers(run.classificationQuestions, answers);
    if (!classification) {
      run.state = "blocked";
      run.diagnostics.push("the answers could not be read as task kind / change files / difficulty");
      return { report: this._report(run, "your answers could not be read as task kind, change files and difficulty; answer with one of the listed options") };
    }
    run.classification = classification;
    const assessRes = await this._assess(run, classification);
    if (run._cancelRequested) return { report: this._report(run, "cancelled during assessment") };
    const applied = this._applyAssessment(run, assessRes);
    if (applied.reassess) return this._reassess(run);
    return applied;
  }

  async resume(ctx, toolArgs) {
    if (!this._enabled()) return this._refusal(ERR.DISABLED, "fl_orchestrate is disabled in the plugin config (enabled: false).", {});
    const scope = await this._checkScope(ctx, toolArgs, "resume");
    if (!scope.ok) return this._refusal(scope.code, scope.message, {});
    const envelope = scope.parsed;
    if (envelope.templateUnfilled) {
      return this._refusal(ERR.TEMPLATE_UNFILLED, "the /fl-resume command template was not substituted: the envelope still carries an unfilled {{...}} placeholder. Run /fl-resume <run-id> [stage-result] with the values as the command arguments.", {});
    }
    this._loadStored();
    const run = [...this.runs.values()].find((r) => r.runId === envelope.runId);
    if (!run) {
      return this._refusal(ERR.OUT_OF_SCOPE, `unknown run id "${envelope.runId}" in this workspace`, {});
    }
    if (run.workspace !== this.workspace || run.parentSessionID !== ctx.sessionID) {
      return this._refusal(ERR.OUT_OF_SCOPE, "run belongs to another workspace or parent session", {});
    }
    if (this.store && !this._executing.has(ctx.sessionID)) return this.recover(run.runId, ctx, false, null, envelope.decision ?? null);
    if (TERMINAL.has(run.state)) {
      return this._report(run, `run is terminal (${run.state}); no continuation`);
    }
    if (run.state === "awaiting_answer") return this._answerEntry(ctx, run, null);
    if (run.state === "running") {
      return this._report(run, "run is still running; nothing resumed");
    }
    // Paid-escalation consent [P1-6]. The decision comes ONLY from the parsed user envelope (`envelope.decision`);
    // nothing the coordinator passes as a tool argument is looked at.
    if (run.stages.some((s) => s.escalation)) {
      if (envelope.decision) {
        const decided = await this._decide(run, envelope.decision);
        return this._report(run, decided.note);
      }
      if (run.state === "awaiting_escalation") {
        return this._report(run, "waiting for your decision on a paid escalation (see the request below)");
      }
    }
    if (run.state === "awaiting_escalation") {
      // No open consent request is left (it was decided or withdrawn): continue the plan.
      if (run.activeChildren.size) return this._report(run, "waiting for child termination confirmation");
      this._endPause(run);
      run.state = "running";
      run.updatedAt = this.now();
      try {
        await this._executePlan(run);
      } catch (e) {
        run.state = "failed";
        run.diagnostics.push(`runner error: ${String(e?.message ?? e).slice(0, 300)}`);
      }
      this._releaseWriter(run);
      return this._report(run, "no consent request is open; continuing");
    }
    // blocked/failed with a note: report only; no silent replay or reassessment (spec 12).
    run.diagnostics.push(`resume note (not applied automatically): ${note2(envelope.args).slice(0, 400)}`);
    run.updatedAt = this.now();
    return this._report(run, "run is not resumable automatically; start a new /fl-run with the updated brief if requirements changed");
  }

  // -------------------------------------------------------------------------
  // Scope / envelope verification (spec 11 step 1)
  // -------------------------------------------------------------------------

  _enabled() {
    return this.config?.enabled === true;
  }

  // Route candidates per role and band [P1-3]. Recomputed when the capability snapshot is replaced
  // (index.js assigns mgr.snapshot per call), so the cards behind a pending paidRoleLanes band stay current.
  get routes() {
    const snapshot = this.snapshot;
    if (!this._routesCache || this._routesCache.snapshot !== snapshot) {
      const cards = { ...(snapshot && typeof snapshot.lanes === "object" ? snapshot.lanes : {}), ...this.directCapabilities };
      this._routesCache = { snapshot, routes: normalizeRoutes(this.config, { cards }) };
    }
    return this._routesCache.routes;
  }

  _executionConfig() {
    const g = this.config?.generation ?? {};
    return { limits: this.limits, lanes: this.lanes,
      laneProviders: this.laneProviders,
      // Consent is bound to the band rules it was given under: a changed band/escalation/route setting is a
      // different plan, so a recovered run is refused instead of dispatching an earlier approval under new rules.
      roleBands: g.roleBands, escalation: effectiveEscalation(this.config), roleRoutes: g.roleRoutes, roleAlternates: g.roleAlternates };
  }

  _runKey(run) { return `${this.workspace}|${run.parentSessionID}|${run.rootMessageID}`; }

  _persist(run) {
    if (this.store && !run._dry) this.store.save(this._runKey(run), run);
  }

  _loadStored() {
    if (!this.store) return;
    const loaded = this.store.load();
    // A record the store or this check cannot use is skipped, not fatal: one bad or newer file must not
    // block every run of the workspace. Each skip is logged once and kept for listRuns().
    const skipped = [...(this.store.skipped ?? [])];
    for (const saved of loaded) {
      if (saved.workspace !== this.workspace || !Array.isArray(saved.stages) || !Array.isArray(saved.order) ||
          typeof saved.parentSessionID !== "string" || typeof saved.rootMessageID !== "string") {
        skipped.push({ file: String(saved.runKey ?? saved.runId ?? "unknown"), reason: "invalid saved run structure" });
        continue;
      }
      const key = this._runKey(saved);
      // A run saved by a version that had premium checkpoints: that wait no longer exists, the run is closed.
      if (saved.state === "awaiting_premium") { saved.state = "blocked"; (saved.diagnostics ??= []).push("premium checkpoints were removed; this run was closed"); }
      const current = this.runs.get(key);
      if (this._executing.has(saved.parentSessionID) && current) continue;
      if (current && current.updatedAt >= saved.updatedAt) continue;
      this.runs.set(key, { ...saved, activeChildren: new Map(), _restored: true,
        _unconfirmed: [...new Set([...(saved.activeChildIds ?? []), ...saved.stages.filter((s) => s.status === "running").map((s) => s.childID).filter(Boolean)])] });
    }
    this.skippedRecords = skipped;
    this._reportedSkips ??= new Set();
    for (const skip of skipped) {
      const line = `run record skipped: ${skip.file}: ${skip.reason}`;
      if (!this._reportedSkips.has(line)) { this._reportedSkips.add(line); this.log(line); }
    }
  }

  listRuns() {
    this._loadStored();
    return [...this.runs.values()].sort((a, b) => b.updatedAt - a.updatedAt).slice(0, 100).map((run) => ({
      runId: run.runId, parentSessionID: run.parentSessionID, state: run.state, mode: run.mode,
      startedAt: run.startedAt, updatedAt: run.updatedAt, stages: run.stages, diagnostics: run.diagnostics,
      reportPath: this.store?.reportPath(this._runKey(run)),
      cancelable: !TERMINAL.has(run.state) || run.workspaceBusy || run._unconfirmed?.length > 0 || run.activeChildren.size > 0,
      recoverable: !this._executing.has(run.parentSessionID) &&
        (!TERMINAL.has(run.state) || run.workspaceBusy || run._unconfirmed?.length > 0),
      reason: run._restored && !TERMINAL.has(run.state) ? "Saved run: reconcile sessions and workspace before continuing" : undefined,
    }));
  }

  async cancelRun(runId) {
    this._loadStored();
    const run = [...this.runs.values()].find((r) => r.runId === runId);
    if (!run) return { ok: false, error: "Run not found in this workspace" };
    if (run.workspaceBusy && !run.activeChildren.size) {
      run.workspaceBusy = false; run.state = "cancelled"; run.updatedAt = this.now();
      this._persist(run); return { ok: true };
    }
    if (TERMINAL.has(run.state) && run.activeChildren.size) return this.recover(runId, undefined, true);
    // An unverified session creation keeps the workspace lock; Cancel is the way to release it (repeats nothing).
    // A LIVE run holds its parent session in _executing (recover would answer "already executing" and the Cancel
    // would be lost while session.create hangs): it is cancelled in process below.
    if (this.store && !run.activeChildren.size && run.stages.some((s) => s.uncertainDispatch) && (run._restored || !this._executing.has(run.parentSessionID))) return this.recover(runId, undefined, true);
    if (!run._restored) {
      await this._cancel(run, "cancelled from run monitor");
      this._persist(run);
      return { ok: true };
    }
    const owner = this.store?.owner("run", `${this.workspace}|${run.parentSessionID}`);
    if (owner?.alive) {
      this.store.requestCancel(this._runKey(run), run.runId);
      return { ok: true, pending: true };
    }
    return this.recover(runId, undefined, true);
  }

  // GUI consent entry points [P1-6]: the Approve/Deny buttons of the runs panel. A GUI click is the user's own
  // action, so it is as authoritative as the `/fl-resume` envelope; the nonce still has to match one open
  // escalation of this run and stage.
  approveEscalation(runId, { stageId, nonce } = {}) { return this._guiDecision(runId, "approve", stageId, nonce); }
  denyEscalation(runId, { stageId, nonce } = {}) { return this._guiDecision(runId, "deny", stageId, nonce); }

  async _guiDecision(runId, action, stageId, nonce) {
    if (typeof runId !== "string" || typeof stageId !== "string" || typeof nonce !== "string") return { ok: false, error: "runId, stageId and nonce are required" };
    const decision = { action, nonce, stageId };
    if (this.store) return this.recover(runId, undefined, false, decision);
    this._loadStored();
    const run = [...this.runs.values()].find((r) => r.runId === runId);
    if (!run) return { ok: false, error: "Run not found in this workspace" };
    return this._decideAndRun(run, decision);
  }

  async _decideAndRun(run, decision) {
    this.activeRuns++;
    try {
      const out = await this._decide(run, decision);
      return { ok: out.ok, state: run.state, note: out.note, error: out.ok ? undefined : out.note };
    } finally { this.activeRuns--; this._releaseWriter(run); }
  }

  // `consent` is the decision parsed from the user's envelope: recover() only uses it to judge a changed workspace
  // (the decision itself is applied later by resume()); `decision` (GUI) is applied here.
  async recover(runId, ctx, cancel = false, decision = null, consent = null, answer = null) {
    this._loadStored();
    const run = [...this.runs.values()].find((r) => r.runId === runId);
    if (!run || (ctx && ctx.sessionID !== run.parentSessionID)) return { ok: false, error: "Run not found in this chat/workspace" };
    if (!this.store || this._executing.has(run.parentSessionID)) return { ok: false, error: "Run is already executing" };
    const key = `${this.workspace}|${run.parentSessionID}`;
    const owner = this.store.owner("run", key);
    if (owner && (!owner.alive && this.store.reclaim("run", key, owner.nonce))) {
      // A dead coordinator is not evidence that its native children stopped.
    }
    const claim = this.store.acquire("run", key, run.runId);
    if (!claim) return { ok: false, error: "Another process owns this chat; finish/cancel it there" };
    this._executing.add(run.parentSessionID);
    this.activeRuns++;
    try {
      const ids = [...new Set([...(run._unconfirmed ?? []), ...run.activeChildren.keys(),
        ...run.stages.filter((s) => s.status === "running").map((s) => s.childID).filter(Boolean)])];
      for (const id of ids) {
        const confirmed = this.v2.session.confirmStopped
          ? await this.v2.session.confirmStopped({ sessionID: id }) : await this._abortChild(id);
        if (!confirmed) return { ok: false, error: "Child termination is unconfirmed; workspace lock retained" };
      }
      run.activeChildren.clear();
      run._unconfirmed = [];
      run.activeChildIds = [];
      // A paid session that was running or unverified when the coordinator died (or is cancelled here) was never
      // settled: its cost is unknown, not 0, so a cap fails closed for later paid dispatches.
      for (const s of run.stages) if ((s.uncertainDispatch || s.status === "running") && isPaidBand(bandOf(s))) this._markPaidCostUnknown(run, s);
      const mutationOwner = this.store.owner("mutation", this.workspace);
      // Cancel is the user's way out of an unverified creation: it repeats nothing and releases the lock below.
      if (!cancel && run.stages.some((s) => s.uncertainDispatch)) return { ok: false, error: "A session creation response was lost; inspect native sessions before releasing the workspace lock. No dispatch was repeated. Cancel the run to release the workspace lock." };
      if (mutationOwner?.owner === run.runId && !this._mutationTokens.has(run.runId)) {
        // Holding the parent claim excludes the previous coordinator. Every
        // recorded child was confirmed stopped above, including orphaned ones.
        if (!this.store.reclaim("mutation", this.workspace, mutationOwner.nonce, { reconciled: true })) return { ok: false, error: "Could not reconcile workspace lock" };
      }
      if (cancel) {
        if (run.stages.some((s) => s.uncertainDispatch)) {
          for (const s of run.stages) s.uncertainDispatch = false;
          run.diagnostics.push("cancelled with an unverified session creation: a native child session may exist; inspect the native sessions. Nothing was repeated.");
        }
        run.state = "cancelled"; run._cancelRequested = true; run.updatedAt = this.now();
        this._persist(run); this._releaseWriter(run);
        return { ok: true };
      }
      if (JSON.stringify(run.executionConfig) !== JSON.stringify(this._executionConfig())) {
        // A run that waits for the user (consent, answers) is never stranded by a settings change: a denial, answers and a
        // plain resume continue under the CURRENT settings. Only an APPROVAL given under other settings is refused (the
        // consent was bound to the old band rules); the user can still deny it.
        const waiting = run.state === "awaiting_escalation" || run.state === "awaiting_answer";
        const approving = (decision ?? consent)?.action === "approve";
        if (!waiting || approving) {
          return { ok: false, error: "Routing/settings changed; start a new explicit run instead of replaying the saved plan" + (waiting ? " (a paid approval given under other settings is not applied; deny it or cancel the run)" : "") };
        }
        run.diagnostics.push("settings changed while the run was waiting: it continues under the current settings");
        run.executionConfig = this._executionConfig();
      }
      if (run.stages.some((s) => s.uncertainDispatch || s.status === "running")) {
        run.state = "blocked";
        run.diagnostics.push("Interrupted dispatch was stopped but its final result is unverified. Inspect the child session and changes, then start a new explicit task; it was not replayed.");
        run.updatedAt = this.now(); this._persist(run); this._releaseWriter(run);
        return { ok: false, error: run.diagnostics.at(-1) };
      }
      const fingerprint = workspaceFingerprint(this.worktree);
      if (!fingerprint || fingerprint !== run.checkpointFingerprint) {
        // A consent wait must stay answerable after an edit: deny dispatches nothing, an approve is safe for a
        // read-only stage; an approve of a write stage is withdrawn so the run ends instead of hanging.
        const verdict = run.state === "awaiting_answer" ? this._changedWorkspaceAnswer(run) : this._changedWorkspaceDecision(run, decision ?? consent);
        if (verdict === "withdrawn") {
          const message = run.diagnostics.at(-1);
          return ctx ? this._report(run, message) : { ok: false, state: run.state, error: message };
        }
        if (verdict !== "apply") return { ok: false, error: "Workspace changed or cannot be verified; saved results cannot be resumed automatically" };
      }
      run._restored = false;
      if (run.state === "awaiting_answer") {
        // The wait survives a restart; answers come from the question tool part or a plain message in the original chat.
        if (!ctx) return { ok: true, state: run.state, waiting: true };
        return await this._answerRun(ctx, run, answer?.text ?? null);
      }
      if (decision && run.stages.some((s) => s.escalation)) return await this._decideAndRun(run, decision);
      if (run.state === "awaiting_escalation") {
        // A restart restores the wait; nothing is dispatched until the user decides (GUI or /fl-resume).
        if (!ctx) return { ok: true, state: run.state, waiting: true };
        return await this.resume(ctx, { op: "resume", runId });
      }
      if (TERMINAL.has(run.state) && !run.workspaceBusy) return { ok: false, error: "Run is terminal; no actions replayed" };
      run.workspaceBusy = false;
      run.state = "running";
      run.updatedAt = this.now();
      await this._executePlan(run);
      return ctx ? this._report(run, "recovered from a verified checkpoint") : { ok: true, state: run.state };
    } finally {
      this._persist(run); this._releaseWriter(run);
      this.activeRuns--; this._executing.delete(run.parentSessionID); this.store.release(claim);
    }
  }

  // Consent decision while the workspace fingerprint no longer matches. Returns "apply" (go on and let the normal
  // decision path handle it), "withdrawn" (write-stage approve: request withdrawn, stage and run blocked) or null.
  _changedWorkspaceDecision(run, decision) {
    if (!decision || run.state !== "awaiting_escalation") return null;
    const stage = run.stages.find((s) => s.escalation && s.escalation.nonce === decision.nonce && (decision.stageId === undefined || s.id === decision.stageId));
    if (!stage) return "apply"; // no match: the decision path refuses it and changes nothing
    if (decision.action !== "approve" && decision.action !== "deny") return null;
    // A run that writes or runs checks must not continue on a tree that changed under it (the fingerprint rule that
    // guards every resume): the decision is recorded and the run ends. A read-only run continues - it changes nothing.
    const touchesTree = run.mode === "write" || run.stages.some((s) => EXEC_ROLES.has(s.role));
    if (!touchesTree) return "apply";
    const escalation = stage.escalation;
    delete stage.escalation;
    const denied = decision.action === "deny";
    (stage.escalationHistory ??= []).push({ ...escalation, decision: denied ? "denied_workspace_changed" : "withdrawn_workspace_changed", decidedAt: this.now() });
    this._blockStage(run, stage, denied
      ? "user declined paid escalation; the workspace changed while waiting, so the run ends here. Start a new run (/fl-run) for the rest"
      : "workspace changed while waiting for consent; the approval was not applied. Start a new run (/fl-run) for this task");
    this._endPause(run);
    run.state = "blocked";
    run.updatedAt = this.now();
    return "withdrawn";
  }

  // A question wait on a tree that changed meanwhile: harmless before any stage ran or for a read-only run; a run that
  // writes or runs checks ends (same rule as a paid-consent wait).
  _changedWorkspaceAnswer(run) {
    const touchesTree = run.mode === "write" || run.stages.some((s) => EXEC_ROLES.has(s.role));
    if (!touchesTree || run.stages.every((s) => s.status === "pending")) return "apply";
    run.diagnostics.push("workspace changed while waiting for your answers; the run ends here. Start a new run (/fl-run) for this task");
    this._endPause(run);
    run.questions = [];
    run.state = "blocked";
    run.updatedAt = this.now();
    return "withdrawn";
  }

  // -------------------------------------------------------------------------
  // Questions and answers (assessment missing_information, planner questions)
  // -------------------------------------------------------------------------

  _checkScope(ctx, toolArgs, op) {
    if (typeof ctx?.agent !== "string" || ctx.agent !== "fl-coordinator") {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: `fl_orchestrate is only callable by the fl-coordinator agent (got "${ctx?.agent}")` };
    }
    if (!toolArgs || toolArgs.op !== (op === "run" ? "start" : "resume")) {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: "tool args must carry op start|resume" };
    }
    return this._checkScopeAsync(ctx, toolArgs, op);
  }

  async _checkScopeAsync(ctx, toolArgs, op) {
    // Recover the parent user message through the current assistant message.
    let assistant;
    try {
      const res = this.client?.session?.message
        ? await this.client.session.message({ path: { id: ctx.sessionID, messageID: ctx.messageID }, query: { directory: this.directory } })
        : null;
      assistant = res?.data ?? res;
    } catch (e) {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: `could not read current message (${String(e?.message ?? e).slice(0, 160)})` };
    }
    const parentID = assistant?.info?.parentID ?? assistant?.parentID;
    if (!parentID) return { ok: false, code: ERR.OUT_OF_SCOPE, message: "current message has no parent user message" };
    let user;
    try {
      const res = await this.client.session.message({ path: { id: ctx.sessionID, messageID: parentID }, query: { directory: this.directory } });
      user = res?.data ?? res;
    } catch (e) {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: `could not read parent user message (${String(e?.message ?? e).slice(0, 160)})` };
    }
    const parts = user?.parts ?? [];
    // Only text the user typed counts: synthetic/ignored parts (attached file text, tool echoes) can carry a forged
    // envelope, so they are never read. The command template puts the marker first; a marker anywhere else is refused.
    const text = parts
      .filter((p) => p && p.type === "text" && typeof p.text === "string" && p.synthetic !== true && p.ignored !== true)
      .map((p) => p.text)
      .join("\n");
    let parsed = text.trimStart().startsWith(ENVELOPE_MARKER) ? parseEnvelope(text.trimStart()) : null;
    // A plain message (no envelope marker at all) typed to the fl-coordinator agent starts a run, op=start only. The
    // agent comes from the message info: the user message's `agent` (1.x UserMessage.agent; 2.x user message agent),
    // else the assistant message's `agent`/`mode`. Undeterminable -> refused. Resume/approval/denial/nonce are never
    // derived from a plain message: an "approve <nonce>" there is only task text.
    if (!parsed && op === "run" && !text.trimStart().startsWith(ENVELOPE_MARKER)) {
      const messageAgent = [user?.info?.agent, assistant?.info?.agent, assistant?.info?.mode].find((v) => typeof v === "string" && v);
      if (messageAgent === "fl-coordinator") parsed = parsePlainMessage(text);
    }
    if (!parsed) {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: "parent user message does not carry a valid FL-ORCHESTRATE envelope" };
    }
    if (parsed.op !== (op === "run" ? "run" : "resume")) {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: `envelope op "${parsed.op}" does not match the requested operation` };
    }
    if (op === "resume" && toolArgs.runId && parsed.runId !== toolArgs.runId) {
      return { ok: false, code: ERR.OUT_OF_SCOPE, message: "envelope run id differs from the tool argument" };
    }
    const { images, notes } = collectImages(parts);
    return { ok: true, rootMessageID: parentID, parsed, images, imageNotes: notes, coordinator: this._servedModel(assistant?.info) };
  }

  // Is the model the fl-coordinator answered with a strict-free lane? { free: true | false | null (cannot be verified), text }.
  // Gateway model -> its lane card; a direct OpenCode model -> the card of the lane that maps to it; anything else (or a
  // card that says included/priced or is missing) is not free. No model information at all -> null (nothing is claimed).
  _coordinatorStatus(model) {
    if (!model) return { free: null };
    const snap = this.snapshot;
    const lane = model.providerID === this.providerId ? model.modelID
      : Object.keys(this.lanes).find((name) => this.lanes[name] === model.modelID && (this.laneProviders[name] ?? this.providerId) === model.providerID);
    const card = lane === undefined ? null : Object.hasOwn(this.directCapabilities, lane) ? this.directCapabilities[lane] : (snap?.lanes && Object.hasOwn(snap.lanes, lane) ? snap.lanes[lane] : null);
    const band = laneBand(card);
    if (band === "free") return { free: true };
    const name = `${model.providerID}/${model.modelID}`;
    return { free: false, band, text: `WARNING: the fl-coordinator agent runs on ${name}, which is not a guaranteed-free lane (${band ?? "no capability card"}); the coordinator's own tokens are billed outside the paid limits.` };
  }

  _plainActiveMessage(sessionID) {
    const active = [...this.runs.values()].find((run) => run.parentSessionID === sessionID && !TERMINAL.has(run.state));
    return `a run is active${active ? ` (${active.runId}, state ${active.state})` : ""}: /fl-resume ${active?.runId ?? "<id>"} or wait; this message started no new run`;
  }

  _hasActiveRunInParent(sessionID) {
    for (const run of this.runs.values()) {
      if (run.parentSessionID === sessionID && !TERMINAL.has(run.state)) return true;
    }
    return false;
  }

  // -------------------------------------------------------------------------
  // Settings saved while this manager lives. Only what makes paid use STRICTER takes effect for the running manager,
  // before the next child dispatch: Paid models -> a lower mode (auto -> ask -> never), lower session limits
  // (maxPaidDispatches / maxPaidDispatchesPerDay), USD caps turned on or lowered, narrower paid roleBands (a paid band
  // left out of a role). Anything more permissive waits for the next run (the manager is re-created when idle).
  // In-flight children are never aborted. Returns the list of applied changes (also logged and noted on active runs).
  applyRestrictive(latest) {
    if (!latest || typeof latest !== "object") return [];
    const { applied, generation, limits } = restrictiveChanges(this.config, this.limits, latest);
    if (!applied.length) return applied;
    this.config = { ...this.config, generation };
    this.limits = limits;
    const note = `stricter settings applied before the next dispatch: ${applied.join("; ")}`;
    this.log(note);
    for (const run of this.runs.values()) {
      if (TERMINAL.has(run.state)) continue;
      run.diagnostics.push(note.slice(0, 400));
      // Tightening must not make a waiting run un-resumable: it continues (and can be denied or cancelled) under the new, stricter settings.
      run.executionConfig = this._executionConfig();
      this._persist(run);
    }
    return applied;
  }

  _syncRestrictive() {
    if (!this.liveSettings) return;
    try { this.applyRestrictive(this.liveSettings()); } catch { /* an unreadable profile changes nothing */ }
  }

  // Admission: policy, capabilities, lane mapping (spec 8, 8.1, 9, 11.1)
  // -------------------------------------------------------------------------

  _completeWritePlan(run, docCheck) {
    const writes = docCheck.stages.filter((stage) => WRITE_ROLES.has(stage.role));
    if (run.mode !== "write" || !writes.length) return docCheck;

    const stages = docCheck.stages.map((stage) => ({ ...stage }));
    const order = [...docCheck.order];
    const byId = new Map(stages.map((stage) => [stage.id, stage]));
    const dependencies = new Map();
    for (const id of order) {
      const direct = byId.get(id).depends_on;
      dependencies.set(id, new Set(direct.flatMap((dep) => [dep, ...dependencies.get(dep)])));
    }

    const addVerification = (role, dependsOn, purpose) => {
      const existing = stages.find((stage) => stage.role === role &&
        dependsOn.every((id) => dependencies.get(stage.id).has(id)));
      if (existing) return existing;
      let index = 1;
      while (byId.has("fl-" + role + "-" + index)) index++;
      const stage = {
        id: "fl-" + role + "-" + index, role, depends_on: dependsOn,
        recommended_lane: "review", model_tier: "free", required_capabilities: [],
        purpose, validation: purpose, escalation_conditions: [], autoAdded: true,
      };
      stages.push(stage);
      byId.set(stage.id, stage);
      dependencies.set(stage.id, new Set(dependsOn.flatMap((id) => [id, ...dependencies.get(id)])));
      order.push(stage.id);
      return stage;
    };

    const finalWrites = writes.map((stage) => stage.id);
    const requiredBeforeReview = [...finalWrites];
    {
      // A tester the assessment already carries keeps its own validation. A write run whose assessment named none gets
      // one that takes its commands from the plan's verification at run time (planner, else implementer): the plan's
      // commands, or - when neither the assessment nor the plan said anything - discover and run, or report a reason.
      const tester = addVerification("tester", finalWrites, "Run the plan's verification commands for the final changes; if the plan names none, discover the project's checks or report why there are none");
      tester.requiredVerification = true;
      requiredBeforeReview.push(tester.id);
    }
    const reviewer = addVerification("reviewer", requiredBeforeReview, "Independently review the final changes");
    reviewer.requiredReview = true;
    return { order, stages };
  }

  // -------------------------------------------------------------------------
  // Bands and the ONE precedence table (00-architecture 5): roleBands x escalation.mode. There is no routing policy:
  // a stage starts in the cheapest band its role allows (Start), and only Start, the two unavailability opt-ins and two
  // quality failures move it. Every move into a paid band, the starting band included, passes _requestBand().
  // -------------------------------------------------------------------------

  // The one rule for paid models (contracts.paidAllowed): false for escalation.mode never.
  _paidAllowed() { return paidAllowed(this.config); }
  _paidDenyReason() { return PAID_DENY_REASON; }

  // roleBands[role] intersected with the bands escalation.mode permits (never -> free), in cost order (paid-policy.js).
  _allowedBands(stage) { return allowedBands(this.config, stage); }

  // Start of a role (paid-policy.js startBand): a paid Start that cannot be honoured returns { band: "free", fallback }.
  _startBand(stage) { return startBand(this.config, stage); }

  // First admissible route in one of the allowed paid bands (cheapest band first), or null.
  _selectPaid(stage, snap, allowed) {
    for (const band of allowed.filter(isPaidBand)) {
      const route = this._selectLane(stage, snap, null, band);
      if (route) return { ...route, band };
    }
    // Legacy: a stage-level recommended lane that the snapshot verifies as paid.
    const legacy = this._selectLane(stage, snap, null, "premium");
    if (legacy) {
      const cards = { ...(snap?.ok ? snap.lanes : {}), ...this.directCapabilities };
      const band = laneBand(cards[legacy.lane]);
      if (isPaidBand(band) && allowed.includes(band)) return { ...legacy, band };
    }
    return null;
  }

  // Paid limits and USD caps live in paid-policy.js; the per-day counters in this.counters.
  _paidLimitProblem(run, band = "priced") { return paidLimitProblem(this.limits, run, this.counters, band); }
  _costProblem(run) { return costProblem(this.limits, run, this.counters); }
  _costToday() { return this.counters.costToday(); }
  _addDailyCost(usdKnown, unknownPaid, settles = false) { return this.counters.addCost(usdKnown, unknownPaid, settles); }

  // Identity the OpenCode answer reports [P6-1]: 1.x providerID/modelID, 2.x model: { id, providerID }; null when absent.
  // For a gateway lane the modelID is the LANE alias, not the deployment: it names a model only for direct routes.
  _servedModel(info) {
    const providerID = info?.providerID ?? info?.model?.providerID;
    const modelID = info?.modelID ?? info?.model?.id;
    return typeof providerID === "string" && providerID && typeof modelID === "string" && modelID ? { providerID, modelID } : null;
  }

  // After a child prompt settled [P6-1, P6-3]: record the served model and add the cost of ALL the child's assistant
  // messages (one prompt can span several) to stage/run/day. Unknown stays unknown: a message without a numeric
  // cost, an unreadable or truncated message list, or no assistant message at all marks costUnknown (for a PAID
  // session it also blocks further paid dispatch under a cap).
  async _recordChildUsage(run, stage, childID, outcome, paid, skip = 0) {
    const info = outcome?.kind === "response" ? (outcome.response?.data?.info ?? outcome.response?.info) : null;
    stage.servedModel = this._servedModel(info);
    let messages = null;
    try {
      const response = await this.v2.session.messages({ sessionID: childID, directory: this.directory, limit: 64 });
      const list = response?.data ?? response;
      if (Array.isArray(list) && list.length < 64) {
        messages = list.map((m) => m?.info).filter((i) => i?.role === "assistant" && (i.sessionID === undefined || i.sessionID === childID));
        // A dialog child is prompted again: earlier rounds were counted already, only the new messages are added.
        const all = messages.length;
        if (skip > 0) messages = messages.slice(skip);
        stage.messagesSeen = all;
      }
    } catch { /* unreadable: unknown */ }
    if (!stage.servedModel && messages?.length) stage.servedModel = this._servedModel(messages[messages.length - 1]);
    const usage = childUsage(messages, outcome, paid);
    const daily = applyChildUsage(run, stage, usage, this.lanePrices?.[stage.lane]);
    if (!this._addDailyCost(daily.dailyKnown, daily.dailyUnknownPriced, paid && takeReservation(stage)) && bandOf(stage) === "priced") run.paidCostUnknown = (run.paidCostUnknown ?? 0) + 1;
    this._persist(run);
  }

  // A paid stage whose session was interrupted (recover) or cancelled while unverified: the cost is unknown (once per stage);
  // also releases the stage's pending daily reservation.
  _markPaidCostUnknown(run, stage) {
    const effect = markPaidCostUnknown(run, stage);
    if (!effect) return;
    this._addDailyCost(0, effect.unknownPaid, takeReservation(stage));
    this._persist(run);
  }

  _paidToday() { return this.counters.paidToday(); }

  // Reserve ONE paid child session against the per-day, workspace-wide counter (PaidCounters.reserve).
  _reserveDaily(band = "priced") { return this.counters.reserve(this.limits, band); }

  // The single gate in front of a paid band. Returns "go" (dispatch may proceed), "wait" (a consent request is open,
  // stage state already set) or "blocked" (stage already marked blocked with the reason).
  // `route` is the admissible route in `toBand` (the caller selected it); `fromBand` is null for the starting band.
  _requestBand(run, stage, toBand, fromBand, reason, route) {
    if (!isPaidBand(toBand)) return "go";
    this._syncRestrictive();
    const decision = consentDecision(this.config, stage, toBand, { dry: !!run._dry, limitProblem: () => this._paidLimitProblem(run, toBand) });
    if (decision.action === "blocked") {
      this._blockStage(run, stage, decision.message);
      return "blocked";
    }
    if (decision.action === "dry") {
      // Dry run: no request, nonce or toast; the consent point is only reported.
      (run._dryConsent ??= []).push({ stageId: stage.id, fromBand: fromBand ?? null, toBand, reason: String(reason ?? "").slice(0, 200), route: route?.lane ?? null });
      return "go";
    }
    if (decision.action === "go") return "go";
    stage.escalation = {
      nonce: randomUUID().replaceAll("-", "").slice(0, 16),
      fromBand: fromBand ?? null,
      toBand,
      reason: String(reason ?? "").slice(0, 300),
      route: {
        lane: route?.lane ?? null,
        providerID: route ? (this.laneProviders[route.lane] ?? this.providerId) : null,
        model: route?.model ?? null,
        variant: route ? (this._variantFor(stage, route.lane) ?? null) : null,
      },
      openedAt: this.now(),
    };
    stage.status = "pending";
    run.diagnostics.push(`stage ${stage.id}: paid escalation ${fromBand ?? "start"} -> ${toBand} needs your consent (${stage.escalation.reason})`);
    this._toast(`${run.runId} stage ${stage.id}: ${fromBand ?? "start"} -> ${toBand} needs your consent. Approve with /fl-resume ${run.runId} approve ${stage.escalation.nonce} or in Settings`);
    return "wait";
  }

  // Host notification [P8-4] when a request for the user opens. Fire-and-forget: an absent API or a failing
  // call never blocks or fails the run.
  _toast(message) {
    if (!this.notify) return;
    try {
      const pending = this.notify({ title: "fl-orchestrate", message: String(message).slice(0, 400), variant: "warning" });
      if (pending && typeof pending.catch === "function") pending.catch(() => {});
    } catch { /* no host toast */ }
  }

  _blockStage(run, stage, message) {
    stage.status = "blocked";
    stage.errors.push(message.slice(0, 300));
    run.diagnostics.push(`stage ${stage.id}: ${message}`.slice(0, 400));
  }

  // Next allowed band after `band` for a quality escalation; the band must have an admissible route.
  // `only` restricts the result to one band (the free -> subscription fallback never lands in priced).
  _nextBand(stage, band, accept = null, only = null) {
    const allowed = this._allowedBands(stage);
    const snap = this._checkedSnapshot();
    for (const next of allowed.filter((b) => BAND_ORDER.indexOf(b) > BAND_ORDER.indexOf(band) && (only === null || b === only))) {
      const route = this._selectLane(stage, snap, null, next, accept ? { accept } : {});
      if (route) return { band: next, route };
    }
    return null;
  }

  // True only when `band` is the subscription (included), escalation.onPaidUnavailable is next_band and the next
  // allowed band (priced) has an admissible route. A free band never qualifies; the caller still passes the result
  // through _requestBand (escalation.mode, paid limits, caps), so this never bypasses a gate.
  _subscriptionFallback(stage, band) {
    if (band !== "included" || effectiveEscalation(this.config).onPaidUnavailable !== "next_band") return false;
    return this._nextBand(stage, band) !== null;
  }

  // Opt-in escalation.onFreeUnavailable = subscription, current band free. `unavailable` maps each free lane that
  // answered "unavailable" to its Retry-After (ms or null). Returns { alt } (another free route is admissible: use
  // it, no subscription), { move: true } (no free route left, not a short Retry-After, and an included route
  // exists: the caller escalates to included through _requestBand) or null (old wait-or-block behaviour).
  // `waited`: free lanes that already had their one short wait; a repeated "unavailable" there is not short any more.
  _freeUnavailablePlan(stage, band, unavailable, canRetry, waited = new Set()) {
    if (band !== "free" || effectiveEscalation(this.config).onFreeUnavailable !== "subscription") return null;
    const alt = canRetry ? this._selectLane(stage, this._checkedSnapshot(), null, "free", { skip: [...unavailable.keys()] }) : null;
    if (alt) return { alt };
    if (unavailable.size && [...unavailable].every(([lane, w]) => Number.isFinite(w) && w < FREE_SHORT_RETRY_AFTER_MS && !waited.has(lane))) return null;
    return this._nextBand(stage, "free", null, "included") ? { move: true } : null;
  }

  _startPause(run) {
    if (!Number.isFinite(run.pausedSince)) run.pausedSince = this.now();
  }

  // Waiting for the user does not count against runTimeoutMs.
  _endPause(run) {
    if (Number.isFinite(run.pausedSince)) {
      run.pausedMs = (Number.isFinite(run.pausedMs) ? run.pausedMs : 0) + Math.max(0, this.now() - run.pausedSince);
      delete run.pausedSince;
    }
  }

  // Why a paid Start has no admissible route right now, naming the real cause (never / limit or cap / no route).
  _paidStartProblem(run, stage, limitProblem) {
    if (!this._paidAllowed()) return "paid models are never allowed (escalation.mode never)";
    if (limitProblem) return limitProblem;
    const paidBands = this._allowedBands(stage).filter(isPaidBand);
    if (!paidBands.length) return `role "${stage.role}" allows no paid band`;
    const snap = this._checkedSnapshot();
    const cards = { ...(snap?.ok ? snap.lanes : {}), ...this.directCapabilities };
    const configured = paidBands.filter((band) => stageCandidates(this.routes, stage, band, cards).length > 0);
    if (!configured.length) return `no route is configured for role "${stage.role}" in band ${paidBands.join("/")}`;
    return `the configured ${configured.join("/")} route(s) are not usable right now (capability card missing or unverified, subscription or model unavailable, or the context/capability floor is not met)`;
  }

  // A stage whose paid Start cannot be honoured runs on its free route instead; the reason is kept for the report.
  _fallBackToFree(run, stage, reason, where = "admission") {
    stage.startFallback = String(reason).slice(0, 300);
    run.diagnostics.push(`stage ${stage.id}: Start is paid but ${stage.startFallback} (${where}); falling back to the free route`.slice(0, 400));
  }

  _admitAll(run) {
    this._syncRestrictive();
    const problems = [];
    const snap = this._checkedSnapshot();
    if (!snap.ok && run.stages.length > 0 && !Object.keys(this.directCapabilities).length) {
      // No verified free capability data: do not dispatch anything managed.
      run.diagnostics.push(`capability snapshot unusable: ${snap.reason}`);
    }
    for (const s of run.stages) {
      const agent = ROLE_AGENTS[s.role];
      s.agent = agent ?? null;
      s.qualityFailures ??= {};
      s.approvedBands ??= [];
      if (!agent) {
        problems.push(`stage ${s.id}: unknown role "${s.role}"`);
        s.status = "skipped";
        continue;
      }
      const start = this._startBand(s);
      if (start.fallback) this._fallBackToFree(run, s, start.fallback);
      if (isPaidBand(start.band)) {
        s.startedPaid = true;
        const limitProblem = this._paidLimitProblem(run, start.band);
        const paid = limitProblem === null ? this._selectPaid(s, snap, this._allowedBands(s)) : null;
        let fallback = null;
        if (paid) {
          s.band = paid.band;
          s.lane = paid.lane;
          s.priceClass = "premium";
          const gate = this._requestBand(run, s, paid.band, null, `Start of role ${s.role} is paid`, paid);
          if (gate !== "blocked") continue;
          // The gate refused (limit or cap reached): undo its block and take the free route.
          fallback = s.errors.pop() ?? "the paid gate refused the stage";
          run.diagnostics.pop();
          s.status = "pending";
          delete s.band;
          s.priceClass = "free";
        } else fallback = this._paidStartProblem(run, s, limitProblem);
        s.startedPaid = false;
        this._fallBackToFree(run, s, fallback);
      }
      // Free is the default for ordinary stages and the fallback of a paid Start.
      const sel = this._selectLane(s, snap, null, "free", s.startFallback ? { search: true } : {}); // a paid Start that fell back may use any admissible free lane
      if (!sel) {
        s.status = "skipped";
        s.lane = null;
        const cards = { ...(snap?.ok ? snap.lanes : {}), ...this.directCapabilities };
        const tried = stageCandidates(this.routes, s, "free", cards).map((c) => `${this._routeName(c.lane)}: ${snap?.ok || Object.hasOwn(this.directCapabilities, c.lane) ? (this._laneProblem(s, snap, c.lane, "free") ?? "not admitted") : `capability snapshot unusable (${snap?.reason ?? "unknown"})`}`);
        const cause = tried.length ? `no free route can run it - ${tried.join("; ")}` : `no free route is configured for the role and the analyzer recommended no lane`;
        problems.push(`stage ${s.id}: role "${s.role}": ${cause} - rejected, not silently substituted${s.startFallback ? `; its paid Start also failed: ${s.startFallback}` : ""}`);
        continue;
      }
      s.lane = sel.lane;
      s.band = "free";
      s.priceClass = "free";
    }
    return { ok: problems.length === 0, problems };
  }

  _checkedSnapshot() {
    return validateCapabilitySnapshot(this.snapshot, {
      gatewayOrigin: this.config?.generation?.capabilityGatewayOrigin,
      maxAgeSec: this.capMaxAgeSec,
      nowMs: this.now(),
    });
  }

  // Admissible route for a stage in one band: free | included | priced (legacy "premium" = any paid band).
  // opts.skip: lane names to pass over; opts.minContext: only lanes with a larger guaranteed context.
  _selectLane(stage, snap, exclude = null, band = "free", opts = {}) {
    const cards = { ...(snap?.ok ? snap.lanes : {}), ...this.directCapabilities };
    const floor = capFloorFor(stage);
    const required = Array.isArray(stage.required_capabilities) ? stage.required_capabilities : [];
    const admit = (name) => {
      const model = Object.hasOwn(this.lanes, name) && this.lanes[name];
      if (!model) return null;
      const cap = laneCapability(Object.hasOwn(this.directCapabilities, name)
        ? { ok: true, lanes: this.directCapabilities } : snap, name, band);
      if (!cap.ok) return null;
      if (floor.toolCall && cap.lane.toolCall !== true) return null;
      if (!Number.isFinite(cap.lane.contextTokens) || cap.lane.contextTokens < floor.contextTokens) return null;
      if (!Number.isFinite(cap.lane.outputTokens) || cap.lane.outputTokens < floor.outputTokens) return null;
      if (opts.minContext !== undefined && !(cap.lane.contextTokens > opts.minContext)) return null;
      const capabilities = Array.isArray(cap.lane.capabilities) ? cap.lane.capabilities : [];
      if (!required.every((need) => capabilities.includes(need))) return null;
      if (opts.accept && !opts.accept({ lane: name, families: this._routeFamilies(name), served: this._routeServed(name) })) return null;
      return { lane: name, model };
    };
    for (const { lane: name } of stageCandidates(this.routes, stage, band, cards)) {
      if (typeof name !== "string" || name === exclude || opts.skip?.includes(name)) continue;
      if (opts.only !== undefined && name !== opts.only) continue; // dry-run probe of one candidate
      const route = admit(name);
      if (route) return route;
    }
    // P2-7: the named candidates did not satisfy the capabilities or the context asked for -> search the cards of
    // the SAME band among lanes the plugin knows (registered/accessible), deterministically.
    if (exclude === null && opts.only === undefined && snap?.ok && (required.length || opts.minContext !== undefined || opts.search === true)) {
      const known = (name) => Object.hasOwn(this.lanes, name) && Boolean(this.lanes[name]);
      for (const name of searchLanes(snap.lanes, known, band)) {
        if (opts.skip?.includes(name)) continue;
        const route = admit(name);
        if (route) return { ...route, source: "capability_search" };
      }
    }
    return null;
  }

  // What a route is called in reports and messages: provider/model for a direct model (never the internal alias such as
  // direct-route-included-planner), the lane name for a gateway lane.
  _routeName(lane) {
    if (typeof lane !== "string" || !lane) return "?";
    if (Object.hasOwn(this.directCapabilities, lane) && this.lanes[lane]) {
      const provider = this.laneProviders[lane];
      return provider ? `${provider}/${this.lanes[lane]}` : String(this.lanes[lane]);
    }
    return lane;
  }

  // Why one candidate lane cannot run a stage in a band, in words; null when it can. Mirrors the checks of _selectLane.
  _laneProblem(stage, snap, name, band) {
    if (!(Object.hasOwn(this.lanes, name) && this.lanes[name])) return "not registered (no model is configured for it)";
    const cap = laneCapability(Object.hasOwn(this.directCapabilities, name) ? { ok: true, lanes: this.directCapabilities } : snap, name, band);
    if (!cap.ok) return String(cap.reason).replace(`lane "${name}"`, "it").slice(0, 160);
    const floor = capFloorFor(stage);
    if (floor.toolCall && cap.lane.toolCall !== true) return "no verified tool support";
    if (!Number.isFinite(cap.lane.contextTokens) || cap.lane.contextTokens < floor.contextTokens) return `context ${cap.lane.contextTokens ?? "unknown"} is below the ${floor.contextTokens} minimum`;
    if (!Number.isFinite(cap.lane.outputTokens) || cap.lane.outputTokens < floor.outputTokens) return `output limit ${cap.lane.outputTokens ?? "unknown"} is below the ${floor.outputTokens} minimum`;
    const have = Array.isArray(cap.lane.capabilities) ? cap.lane.capabilities : [];
    const missing = (Array.isArray(stage.required_capabilities) ? stage.required_capabilities : []).filter((need) => !have.includes(need));
    return missing.length ? `lacks the required capability ${missing.join(", ")}` : null;
  }

  // Identity families of a lane's head-first chain [P2-8]: from the snapshot card, or for a direct OpenCode model
  // the normalized model id. null = unknown (old snapshot without `families`).
  _routeFamilies(lane) {
    const card = this.snapshot?.lanes && Object.hasOwn(this.snapshot.lanes, lane) ? this.snapshot.lanes[lane] : null;
    if (Array.isArray(card?.families) && card.families.length) return card.families.map((f) => String(f).trim().toLowerCase()).filter(Boolean);
    if (Object.hasOwn(this.directCapabilities, lane)) {
      const family = normalizeModelFamily(this.lanes[lane]);
      return family ? [family] : null;
    }
    return null;
  }

  // Concrete served-model key of a DIRECT route [P6-1] (the normalized model id actually sent); null for gateway lanes,
  // where the OpenCode modelID is only the lane alias.
  _routeServed(lane) {
    return Object.hasOwn(this.directCapabilities, lane) ? normalizeModelFamily(this.lanes[lane]) : null;
  }

  // Review independence plan [P2-8] for a reviewer stage after authoring stages, or null when nothing is checked.
  _independencePlan(run, stage) {
    if (stage.role !== "reviewer") return null;
    const esc = effectiveEscalation(this.config);
    if (esc.independence === "context") return null;
    const byId = new Map(run.stages.map((s) => [s.id, s]));
    const ancestors = new Set();
    const walk = (s) => { for (const d of s.depends_on ?? []) if (!ancestors.has(d) && byId.has(d)) { ancestors.add(d); walk(byId.get(d)); } };
    walk(stage);
    const authors = run.stages.filter((s) => ancestors.has(s.id) && WRITE_ROLES.has(s.role) && s.routeFamilies !== undefined);
    if (!authors.length) return null;
    const strict = esc.independence === "strict" && (run.analysis?.risk ?? 0) >= esc.strictRiskAtLeast;
    // [P6-1] an author's served model counts only for a direct route that reported one; else its card families.
    const served = authors.map((s) => (s.routeDirect === true && s.servedModel?.modelID ? normalizeModelFamily(s.servedModel.modelID) : null));
    return { mode: strict ? "strict" : "heads", authors: authors.map((s) => s.routeFamilies), served };
  }

  // "ok" (known and independent) | "conflict" (shared head / family) | "unknown" (a family is not known).
  // With a concrete served model on both sides (direct routes) the served models are compared; otherwise the families.
  _independenceVerdict(plan, families, served = null) {
    const haveFamilies = Array.isArray(families) && families.length;
    let hit = false;
    let unknown = false;
    plan.authors.forEach((a, i) => {
      const sv = plan.served?.[i] ?? null;
      if (served && sv) { if (served === sv) hit = true; return; }
      if (!(Array.isArray(a) && a.length) || !haveFamilies) { unknown = true; return; }
      if (plan.mode === "strict" ? a.some((f) => families.includes(f)) : a[0] === families[0]) hit = true;
    });
    return hit ? "conflict" : unknown ? "unknown" : "ok";
  }

  _independenceAccept(plan) {
    return plan ? (info) => this._independenceVerdict(plan, info.families, info.served) === "ok" : null;
  }

  // Before a reviewer dispatch. Returns { action: "go", laneChoice } or { action: "escalate", reason } (strict:
  // no independent route in this band -> next band through the consent path -> blocked).
  _checkIndependence(run, stage, band, laneChoice) {
    const plan = this._independencePlan(run, stage);
    if (!plan) return { action: "go", laneChoice };
    const record = (outcome, lane, text, unverified = []) => {
      if (stage.independence?.outcome !== outcome || stage.independence?.lane !== lane) run.diagnostics.push(`stage ${stage.id}: review independence (${plan.mode}) - ${text}`.slice(0, 400));
      stage.independence = { mode: plan.mode, outcome, lane, unverified };
    };
    const verdict = this._independenceVerdict(plan, this._routeFamilies(laneChoice.lane), this._routeServed(laneChoice.lane));
    if (verdict === "ok") {
      record("independent", laneChoice.lane, `"${this._routeName(laneChoice.lane)}" shares no model family with the author`);
      return { action: "go", laneChoice };
    }
    if (verdict === "unknown" && plan.mode === "heads") {
      record("unknown_families", laneChoice.lane, "model families unknown, independence not verified", ["review independence not verified: model families unknown"]);
      return { action: "go", laneChoice };
    }
    const alt = this._selectLane(stage, this._checkedSnapshot(), null, band, { skip: [laneChoice.lane], accept: this._independenceAccept(plan) });
    if (alt) {
      stage.lane = alt.lane;
      record("alternate_route", alt.lane, `switched from "${this._routeName(laneChoice.lane)}" to "${this._routeName(alt.lane)}" (different model family, same band)`);
      return { action: "go", laneChoice: { ...alt, selectOpts: { skip: [laneChoice.lane] } } };
    }
    if (plan.mode === "strict") {
      stage.independence = { mode: plan.mode, outcome: "needs_other_band", lane: laneChoice.lane, unverified: [] };
      return { action: "escalate", reason: `strict review independence: no route in band ${band} without a shared model family` };
    }
    record("same_model_fresh_context", laneChoice.lane, "no alternative with a different head family; reviewing in a fresh session", ["same_model_fresh_context"]);
    return { action: "go", laneChoice };
  }

  // Guaranteed context of a lane from the verified snapshot or direct-model cards, or null.
  _laneContext(snap, lane) {
    const card = Object.hasOwn(this.directCapabilities, lane) ? this.directCapabilities[lane] : snap?.ok ? snap.lanes?.[lane] : null;
    return Number.isFinite(card?.contextTokens) ? card.contextTokens : null;
  }

  // Applies ONE consent decision to the open escalation whose nonce matches. The caller has established that the
  // decision is the user's own (the /fl-resume envelope or a GUI click). One approval = one transition: the nonce
  // is consumed here, so a reused or foreign nonce finds nothing and is refused. Everything up to the consumption
  // is synchronous, so two simultaneous decisions cannot both win.
  async _decide(run, { action, nonce, stageId }) {
    const refuse = (note) => ({ ok: false, note });
    if (action !== "approve" && action !== "deny") return refuse("unknown decision; use approve <nonce> or deny <nonce>");
    if (typeof nonce !== "string" || !nonce) return refuse("a nonce is required");
    const find = () => run.stages.find((s) => s.escalation && s.escalation.nonce === nonce && (stageId === undefined || s.id === stageId));
    const NO_MATCH = "no open paid-escalation request matches this nonce (already used, withdrawn, or from another run); nothing was changed";
    if (!find()) return refuse(NO_MATCH);
    if (action === "approve" && this.refreshSnapshot) {
      // NEW-13: the capability cards are re-read before any paid dispatch. Fail closed: the request stays open.
      let fresh = null;
      try { fresh = await this.refreshSnapshot(); } catch { fresh = null; }
      if (!fresh?.snapshot) return refuse("the capability snapshot could not be refreshed; the approval was not applied and the request stays open - retry");
      this.snapshot = fresh.snapshot;
      if (fresh.lanes) this.lanes = { ...this.lanes, ...fresh.lanes };
    }
    const stage = find();
    if (!stage) return refuse(NO_MATCH);
    if (TERMINAL.has(run.state)) return refuse(`run is terminal (${run.state}); nothing was changed`);
    if (run.state === "running" || run.activeChildren.size) return refuse("run is still executing other stages or stopping a child; decide once it pauses");
    const escalation = stage.escalation;
    delete stage.escalation;
    const record = (decision) => (stage.escalationHistory ??= []).push({ ...escalation, decision, decidedAt: this.now() });
    let note;
    if (action === "deny") {
      record("denied");
      this._blockStage(run, stage, "user declined paid escalation");
      note = `declined: stage ${stage.id} is blocked, its dependants will not start; independent stages continue`;
    } else {
      // Re-validate at decision time: settings or the capability snapshot may have changed while waiting.
      const allowed = this._allowedBands(stage).includes(escalation.toBand);
      const plan = this._independencePlan(run, stage);
      let route = allowed ? this._selectLane(stage, this._checkedSnapshot(), null, escalation.toBand, plan ? { accept: this._independenceAccept(plan) } : {}) : null;
      if (!route && allowed && plan && plan.mode !== "strict") route = this._selectLane(stage, this._checkedSnapshot(), null, escalation.toBand);
      if (!route) {
        record("approved_but_unroutable");
        this._blockStage(run, stage, allowed
          ? `approved, but band ${escalation.toBand} has no admissible route in the refreshed capability snapshot` : `approved, but band ${escalation.toBand} is no longer allowed by role bands or Paid models`);
        note = `approved, but stage ${stage.id} is blocked: ${stage.errors.at(-1)}`;
      } else {
        record("approved");
        stage.approvedBands = [...(stage.approvedBands ?? []), escalation.toBand];
        stage.band = escalation.toBand;
        stage.priceClass = "premium";
        stage.lane = route.lane;
        stage.status = "pending";
        run.diagnostics.push(`stage ${stage.id}: paid escalation to ${escalation.toBand} approved by the user`);
        note = `approved: stage ${stage.id} continues in band ${escalation.toBand}`;
      }
    }
    this._endPause(run);
    run.state = "running";
    run.updatedAt = this.now();
    try {
      await this._executePlan(run);
    } catch (e) {
      run.state = "failed";
      run.diagnostics.push(`runner error: ${String(e?.message ?? e).slice(0, 300)}`);
    }
    this._releaseWriter(run);
    return { ok: true, note };
  }

  // -------------------------------------------------------------------------
  // Execution
  // -------------------------------------------------------------------------

  async _executePlan(run) {
    if (this.store && (run.mode === "write" || run.stages.some((s) => EXEC_ROLES.has(s.role)))) {
      if (!this._mutationTokens.has(run.runId)) {
        let token = this.store.acquire("mutation", this.workspace, run.runId);
        const waitingSince = this.now();
        while (!token && !run._cancelRequested && this.now() - waitingSince < this.limits.stageTimeoutMs) {
          if (run.state !== "queued") {
            run.state = "queued";
            run.diagnostics.push("Waiting for another managed write/check run in this workspace; other projects remain independent.");
            this._persist(run);
          }
          await sleep(250);
          token = this.store.acquire("mutation", this.workspace, run.runId);
        }
        if (run._cancelRequested) { if (token) this.store.release(token); return; }
        if (!token) {
          run.state = "blocked";
          run.workspaceBusy = true;
          run.diagnostics.push("Workspace is used by another managed write/check run; recover this pending run after it finishes.");
          return;
        }
        this._mutationTokens.set(run.runId, token);
        run.state = "running";
        if (run.stages.every((stage) => stage.status === "pending")) run.checkpointFingerprint = workspaceFingerprint(this.worktree);
        this._persist(run);
      }
    }
    let byId = new Map(run.stages.map((s) => [s.id, s]));
    let order = run.order.filter((id) => byId.has(id));
    const isReadOnly = (s) => !WRITE_ROLES.has(s.role) && !EXEC_ROLES.has(s.role);
    const depFailed = (s) => (s.depends_on ?? []).find((d) => byId.get(d)?.status !== "passed");
    // A stage waiting for paid-escalation consent holds back its dependants (they are not skipped).
    const waitingOnConsent = (s, seen = new Set()) => (s.depends_on ?? []).some((d) => {
      const dep = byId.get(d);
      if (!dep || seen.has(d)) return false;
      seen.add(d);
      return dep.status === "pending" && (!!dep.escalation || waitingOnConsent(dep, seen));
    });
    let i = 0;
    while (i < order.length || run._rewind) {
      // Time spent waiting for the user (awaiting_escalation / awaiting_answer) does not count.
      if (this.now() - run.startedAt - (Number.isFinite(run.pausedMs) ? run.pausedMs : 0) > this.limits.runTimeoutMs) {
        await this._cancel(run, "run deadline exceeded"); return;
      }
      if (run._cancelRequested || TERMINAL.has(run.state) || run.state === "awaiting_answer") return;
      if (run._rewind) {
        // A reviewer finding sent an author stage (and its checks) back to pending: rescan from the start.
        run._rewind = false;
        byId = new Map(run.stages.map((s) => [s.id, s])); // a recut replaced a stage by smaller ones
        order = run.order.filter((id) => byId.has(id));
        i = 0;
        continue;
      }
      const s = byId.get(order[i]);
      if (!s || s.status !== "pending") {
        i++;
        continue;
      }
      if (s.escalation) {
        // Open consent request: this stage and (below) its dependents wait.
        i++;
        continue;
      }
      if (waitingOnConsent(s)) {
        i++;
        continue;
      }
      // Cascade: a dependency that never passed blocks the stage.
      const failedDep = depFailed(s);
      if (failedDep) {
        s.status = "skipped";
        run.diagnostics.push(`stage ${s.id}: skipped (dependency ${failedDep} did not pass)`);
        i++;
        continue;
      }
      // Batch consecutive ready read-only stages (all dependencies come earlier
      // in topological order, so anything not yet passed here is a skip case).
      const batch = [];
      while (i < order.length && batch.length < this.limits.parallelReadStages) {
        const s2 = byId.get(order[i]);
        if (!s2 || s2.status !== "pending" || s2.escalation || waitingOnConsent(s2)) {
          i++;
          continue;
        }
        if (depFailed(s2)) break; // handled next iteration (cascade)
        if (!isReadOnly(s2)) break;
        batch.push(s2);
        i++;
      }
      if (batch.length) {
        await this._pool(run, batch);
        continue;
      }
      // Write/exec stage: strictly sequential (one managed writer per workspace).
      await this._runStage(run, s);
      i++;
    }
    // Terminal state after the plan.
    if (!TERMINAL.has(run.state) && !run._cancelRequested && run.state !== "awaiting_answer") {
      const failed = run.stages.some((s) => s.status === "failed");
      const consent = run.stages.some((s) => s.escalation && s.status === "pending");
      const incomplete = run.stages.some((s) => s.status !== "passed");
      run.state = failed ? "failed" : consent ? "awaiting_escalation" : incomplete ? "blocked" : "done";
      if (WAITING.has(run.state)) this._startPause(run);
    }
    run.updatedAt = this.now();
  }

  async _pool(run, batch) {
    // At most parallelReadStages concurrent children.
    const active = new Set();
    let idx = 0;
    while (idx < batch.length || active.size) {
      while (idx < batch.length && active.size < this.limits.parallelReadStages) {
        const s = batch[idx++];
        const p = this._runStage(run, s).finally(() => active.delete(p));
        active.add(p);
      }
      if (active.size) await Promise.race([...active]);
      if (run._cancelRequested || TERMINAL.has(run.state) || run.state === "awaiting_answer") break;
    }
  }

  async _runStage(run, stage) {
    try { return await this._runStageInner(run, stage); }
    finally {
      if (this.store) run.checkpointFingerprint = workspaceFingerprint(this.worktree);
      this._persist(run);
    }
  }

  // P8-5: reason text when the model review of a trivial change may be skipped, else null. Conservative: every
  // condition must be proven from native evidence; anything unknown keeps the reviewer.
  _trivialReviewReason(run, stage) {
    if (!stage.requiredReview || run.mode !== "write") return null;
    const cfg = { skip: true, maxChangedFiles: 2, maxChangedLines: 30, ...(this.config?.generation?.trivialReview ?? {}) };
    if (cfg.skip !== true) return null;
    const risk = run.analysis?.risk;
    if (run.strategy !== "direct" || !Number.isFinite(risk) || risk > 2 || run.recuts?.length) return null;
    // The plan's own commands are the proof: none (docs-only / no harness) or no plan verification keeps the reviewer.
    // The commands must come from the PLANNER: the implementer's own commands (self-named verification) never prove a trivial change.
    if (this._planVerification(run)?.source !== "planner") return null;
    const planCommands = this._planCommands(run);
    if (!planCommands.length || run.stages.some((s) => s.role === "tester" && s.verificationSkipped)) return null;
    const writes = run.stages.filter((s) => WRITE_ROLES.has(s.role));
    if (!writes.length || writes.some((s) => s.status !== "passed" || s.difficulty !== "light")) return null;
    const testers = run.stages.filter((s) => s.role === "tester" && s.status === "passed");
    const clean = (s) => (s.errors?.length ?? 0) === 0 && !s.revised && !s.carry && (s.attempt ?? 1) <= 1 &&
      Object.values(s.qualityFailures ?? {}).every((n) => !n) &&
      (s.result?.findings ?? []).every((f) => f?.severity !== "warning" && f?.severity !== "critical") &&
      (s.result?.unverified ?? []).length === 0;
    if (!testers.length || ![...writes, ...testers].every(clean)) return null;
    let files = 0;
    let lines = 0;
    const paths = new Set();
    for (const s of writes) {
      if (!s.diffStats || !Number.isFinite(s.diffStats.lines)) return null;
      lines += s.diffStats.lines;
      for (const p of s.verifiedChangedPaths ?? []) paths.add(p);
    }
    files = paths.size;
    if (!files || files > cfg.maxChangedFiles || lines > cfg.maxChangedLines) return null;
    // every configured test command has native exit-0 evidence, and no logged command failed
    const logs = testers.flatMap((s) => s.testLogs ?? []);
    // The skip needs the exact planned command (commandCovers); pipes, ;, &&, ||, and extra arguments never count.
    const covers = commandCovers;
    if (!logs.length || logs.some((l) => l.exit !== 0) || !planCommands.every((cmd) => logs.some((l) => l.exit === 0 && covers(cmd, String(l.command))))) return null;
    return `review skipped: trivial change (direct strategy, risk ${risk}, light stage, ${files} file${files === 1 ? "" : "s"} <= ${cfg.maxChangedFiles}, ${lines} changed lines <= ${cfg.maxChangedLines}, ${planCommands.length} plan test command${planCommands.length === 1 ? "" : "s"} passed with exit 0)`;
  }

  async _runStageInner(run, stage) {
    stage.updatedAt = this.now();
    const skipReason = this._trivialReviewReason(run, stage);
    if (skipReason) {
      stage.status = "passed";
      stage.reviewSkipped = skipReason;
      stage.result = { stageId: stage.id, status: "pass", summary: skipReason, evidence: [], findings: [], unverified: [] };
      run.diagnostics.push(`stage ${stage.id}: ${skipReason}`);
      this._persist(run);
      return;
    }
    const verificationSkip = this._verificationSkipReason(run, stage);
    if (verificationSkip) {
      stage.status = "passed";
      stage.verificationSkipped = verificationSkip;
      stage.result = { stageId: stage.id, status: "pass", summary: verificationSkip.slice(0, 300), evidence: [], findings: [], unverified: [] };
      run.diagnostics.push(`stage ${stage.id}: ${verificationSkip}`.slice(0, 400));
      this._persist(run);
      return;
    }
    const isWrite = WRITE_ROLES.has(stage.role) && run.mode === "write";
    if (isWrite) {
      const holder = this.writers.get(this.workspace);
      if (holder && holder !== run.runId) {
        stage.status = "failed";
        stage.errors.push(`write slot held by another run (${holder})`);
        run.diagnostics.push(`stage ${stage.id}: workspace write slot busy - no parallel managed writers`);
        return;
      }
      this.writers.set(this.workspace, run.runId);
    }
    stage.status = "running";
    run.updatedAt = this.now();
    this._persist(run);

    // implementer stages without write permission run read-only via fl-planner (spec 11 step 3).
    let effectiveRole = stage.role;
    let effectiveAgent = stage.agent;
    if (stage.role === "implementer" && !isWrite) {
      effectiveRole = "planner";
      effectiveAgent = ROLE_AGENTS.planner;
      stage.readOnlySubstitute = true;
    }

    stage.qualityFailures ??= {};
    stage.approvedBands ??= [];
    const ctx = { role: effectiveRole, agent: effectiveAgent, isWrite };
    // Read-only research scouts (parallel, free, narrow questions) feed the planning stage's handoff.
    if (this._researchApplies(run, stage)) await this._researchFanout(run, stage);
    if (run._cancelRequested) { stage.status = "skipped"; return; }
    // Band cascade (00-architecture 6): work in the current band; two quality failures there move to the next
    // allowed band, and any paid band is entered only through _requestBand (escalation.mode).
    let band = bandOf(stage);
    for (let hops = 0; hops <= BAND_ORDER.length; hops++) {
      const res = await this._runInBand(run, stage, band, ctx);
      if (res.fallbackBand) { band = res.fallbackBand; stage.status = "running"; continue; }
      if (!res.escalate) return;
      if (res.quality) {
        // Two quality failures on one route: the NEXT route of the same band (counter per route) while routes remain and
        // the per-stage cap allows; only then the next band through the normal gate.
        const step = this._nextQualityRoute(run, stage, band, res.reason);
        if (step.alt) { stage.status = "running"; hops--; continue; }
        if (step.note) {
          res.reason = `${res.reason}; ${step.note}`;
          run.diagnostics.push(`stage ${stage.id}: ${step.note}; moving up to the next band through the normal gate`.slice(0, 400));
        }
      }
      const plan = this._independencePlan(run, stage);
      const accept = res.independence || plan?.mode === "strict" ? this._independenceAccept(plan) : null;
      const next = this._nextBand(stage, band, accept, res.onlyBand ?? null);
      if (!next) {
        // P6-5: every allowed band is spent - the planner may recut the stage once into smaller ones (depth 1), else it blocks.
        if (res.quality && await this._recutStage(run, stage, res.reason)) return;
        this._blockStage(run, stage, `${res.reason}; no further allowed band with an admissible route (bands exhausted)`);
        return;
      }
      if (this._requestBand(run, stage, next.band, band, res.reason, next.route) !== "go") return;
      stage.band = next.band;
      stage.priceClass = isPaidBand(next.band) ? "premium" : "free";
      if (next.route) stage.lane = next.route.lane;
      band = next.band;
      stage.status = "running";
    }
    this._blockStage(run, stage, "band cascade did not settle");
  }

  // A route spent its quality budget (maxQualityRevisions + 1 failures). Records which route failed and why, and moves the
  // stage to the next admissible route of the same band when fewer than limits.maxFreeRoutesPerStage routes were tried in
  // it. Returns { alt } (stage.lane switched, the band's failure counter reset for the new route) or { note } (why the
  // band is left: no route left, or the cap reached).
  _nextQualityRoute(run, stage, band, reason) {
    const failed = stage.lane;
    const tried = ((stage.routesTried ??= {})[band] ??= []);
    if (failed && !tried.includes(failed)) tried.push(failed);
    const cap = this.limits.maxFreeRoutesPerStage;
    (stage.routeFailures ??= []).push({ band, route: this._routeName(failed), reason: String(reason ?? "").slice(0, 200) });
    run.diagnostics.push(`stage ${stage.id}: route "${this._routeName(failed)}" failed quality in band ${band}: ${String(reason ?? "").slice(0, 200)}`.slice(0, 400));
    const names = tried.map((lane) => this._routeName(lane)).join(", ");
    if (tried.length >= cap) return { note: `route cap reached (${tried.length} of ${cap} routes tried in band ${band}: ${names})` };
    const alt = this._selectLane(stage, this._checkedSnapshot(), null, band, { skip: tried });
    if (!alt) return { note: `no further route in band ${band} (tried: ${names})` };
    tried.push(alt.lane);
    stage.errors.push(`route "${this._routeName(failed)}" failed quality twice in band ${band}; trying route "${this._routeName(alt.lane)}" (${tried.length} of at most ${cap} in this band)`);
    run.diagnostics.push(`stage ${stage.id}: quality failed on "${this._routeName(failed)}"; next route of band ${band}: "${this._routeName(alt.lane)}"`.slice(0, 400));
    stage.lane = alt.lane;
    stage.qualityFailures[band] = 0;
    return { alt };
  }

  // The paid Start of a stage could not dispatch before any paid session was created: take its free route instead.
  // Returns { fallbackBand: "free" } (stage band and lane already switched) or null (no free route: the stage blocks).
  _dispatchFallback(run, stage, band, reason) {
    if (!stage.startedPaid || !isPaidBand(band) || (stage.paidDispatches ?? 0) > 0) return null;
    const sel = this._selectLane(stage, this._checkedSnapshot(), null, "free", { search: true });
    if (!sel) return null;
    stage.startedPaid = false;
    this._fallBackToFree(run, stage, reason, "dispatch");
    stage.band = "free";
    stage.priceClass = "free";
    stage.lane = sel.lane;
    return { fallbackBand: "free" };
  }

  // One band's worth of work for a stage. Returns { done: true } when the stage reached a final or waiting
  // state, or { escalate: true, reason } when the band's quality budget is spent.
  async _runInBand(run, stage, band, ctx) {
    const { role, agent, isWrite } = ctx;
    const maxQF = this.limits.maxQualityRevisions + 1;
    const qualityFailures = () => stage.qualityFailures[band] ?? 0;
    let laneChoice = { lane: stage.lane, model: this.lanes[stage.lane] };
    // A revision owed on the current tree: a reviewer's critical finding (same band) or a writer escalation.
    if (isWrite && stage.carry?.kind === "revision") return this._reviseLoop(run, stage, band, ctx, laneChoice);
    if (qualityFailures() >= maxQF) return { escalate: true, quality: true, reason: `quality failed ${maxQF} times in band ${band}` };

    let attempt = 0;
    const unavailable = new Map(); // free lanes that answered "unavailable" (onFreeUnavailable = subscription)
    const waited = new Set(); // free lanes that already had their one short Retry-After wait
    attemptLoop: while (attempt < this.limits.maxStageAttempts) {
      attempt++;
      stage.attempt = attempt;
      if (run._cancelRequested) {
        stage.status = "skipped";
        return { done: true };
      }
      const independence = this._checkIndependence(run, stage, band, laneChoice);
      if (independence.action === "escalate") return { escalate: true, reason: independence.reason, independence: true };
      laneChoice = independence.laneChoice;
      const outcome = await this._attemptChild(run, stage, role, agent, laneChoice, isWrite);
      switch (outcome.kind) {
        case "pass":
          for (const note of stage.independence?.unverified ?? []) {
            if (stage.result && !(stage.result.unverified ??= []).includes(note)) stage.result.unverified.push(note);
          }
          if (stage.role === "reviewer" && stage.startFallback && stage.result) {
            const note = `not independently reviewed (paid reviewer unavailable: ${stage.startFallback})`;
            if (!(stage.result.unverified ??= []).includes(note)) stage.result.unverified.push(note);
          }
          stage.status = "passed";
          delete stage.carry;
          if (this._criticApplies(run, stage)) await this._planCritic(run, stage, ctx, laneChoice);
          return { done: true };
        case "cancelled":
          stage.status = "skipped";
          return { done: true };
        case "questions":
          // The run is awaiting_answer; the stage continues in the same child session once answered (stage.dialog).
          stage.status = "pending";
          stage.result = null;
          return { done: true };
        case "dialog_assumed":
          // Mode recommended: the assumptions go into the same session at once; the attempt is not used up.
          stage.result = null;
          attempt--;
          continue attemptLoop;
        case "dialog_blocked":
          stage.result = null;
          this._blockStage(run, stage, outcome.message);
          return { done: true };
        case "budget": {
          // A paid Start that cannot dispatch (limit, cap, Never, no usable lane) falls back to the free route.
          const back = this._dispatchFallback(run, stage, band, outcome.message);
          if (back) return back;
          this._blockStage(run, stage, outcome.message);
          return { done: true };
        }
        case "auth":
          // Rejected credentials never become a reason to try another band, and are not retried.
          this._blockStage(run, stage, `provider rejected the credentials in band ${band} (${outcome.message}); not retried, no other band tried`);
          return { done: true };
        case "unavailable": {
          // 429 / quota / overload is unavailability, not poor quality: wait inside the deadline if the provider
          // said how long, otherwise block. NEVER a dearer band, except the opt-in escalation.onPaidUnavailable
          // = next_band for an unavailable SUBSCRIPTION (included -> priced through the normal gate).
          if (this._subscriptionFallback(stage, band)) {
            const reason = `subscription unavailable → balance (${outcome.message})`.slice(0, 280);
            stage.errors.push(`provider unavailable in band ${band}; moving to the next paid band (escalation.onPaidUnavailable=next_band)`);
            run.diagnostics.push(`stage ${stage.id}: ${reason}`.slice(0, 400));
            return { escalate: true, reason };
          }
          if (band === "free") unavailable.set(laneChoice.lane, outcome.retryAfterMs);
          const freePlan = this._freeUnavailablePlan(stage, band, unavailable, attempt < this.limits.maxStageAttempts, waited);
          if (freePlan?.alt) {
            stage.errors.push(`provider unavailable on free route "${this._routeName(laneChoice.lane)}"; retrying on free route "${this._routeName(freePlan.alt.lane)}" (same band)`);
            laneChoice = { ...freePlan.alt, selectOpts: { skip: [...unavailable.keys()] } };
            continue attemptLoop;
          }
          if (freePlan?.move) {
            const reason = `free lanes unavailable → subscription (${outcome.message})`.slice(0, 280);
            stage.errors.push(`provider unavailable in band free; moving to the subscription (escalation.onFreeUnavailable=subscription)`);
            run.diagnostics.push(`stage ${stage.id}: ${reason}`.slice(0, 400));
            return { escalate: true, reason, onlyBand: "included" };
          }
          unavailable.clear();
          const remaining = this.limits.runTimeoutMs - (this.now() - run.startedAt - (Number.isFinite(run.pausedMs) ? run.pausedMs : 0));
          const wait = outcome.retryAfterMs;
          if (!(Number.isFinite(wait) && wait >= 0 && wait < remaining && attempt < this.limits.maxStageAttempts)) {
            this._blockStage(run, stage, `provider unavailable in band ${band} (${outcome.message}); ${Number.isFinite(wait) ? "Retry-After does not fit the run deadline or no attempt is left" : "no Retry-After given"}; not escalating to a dearer band`);
            return { done: true };
          }
          stage.errors.push(`provider unavailable in band ${band}; waiting ${wait} ms (Retry-After)`);
          if (band === "free") waited.add(laneChoice.lane);
          await sleep(wait);
          continue attemptLoop;
        }
        case "context_overflow": {
          const snap = this._checkedSnapshot();
          const current = this._laneContext(snap, laneChoice.lane);
          const bigger = current === null || attempt >= this.limits.maxStageAttempts ? null
            : this._selectLane(stage, snap, null, band, { skip: [laneChoice.lane], minContext: current });
          if (!bigger && this._compressHandoff(run, stage)) {
            // P6-4: no larger route - one retry on the same route with the compressed handoff before the block.
            attempt--;
            continue attemptLoop;
          }
          if (!bigger) {
            this._blockStage(run, stage, `context overflow in band ${band} and no route in this band with a larger guaranteed context${stage.compressHandoff ? " (also after one retry with a compressed handoff)" : ""}`);
            return { done: true };
          }
          stage.errors.push(`context overflow on "${this._routeName(laneChoice.lane)}"; retrying on "${this._routeName(bigger.lane)}" (larger context, same band)`);
          laneChoice = { ...bigger, selectOpts: { skip: [laneChoice.lane], minContext: current } };
          continue attemptLoop;
        }
        case "invalid": {
          // An invalid StageResult (or StructuredOutputError) is a quality failure, not a technical one.
          stage.errors.push(`invalid StageResult: ${outcome.message}`);
          const r = await this._qualityFailure(run, stage, band, ctx, laneChoice,
            { reason: `invalid StageResult: ${outcome.message}`, problems: [outcome.message], revisable: false, diff: outcome.diff });
          if (r.final) return r.final;
          continue attemptLoop;
        }
        case "gate": {
          stage.errors.push(...outcome.problems);
          const critical = (outcome.result?.findings ?? []).some((f) => f?.severity === "critical");
          if (role === "tester") {
            // A failing pre-check (plan command in testCommands, or a lintCommand) goes back to the implementer, not to the reviewer.
            const back = this._precheckSendBack(run, stage);
            if (back) return back;
            stage.status = "failed";
            return { done: true };
          }
          if (role === "reviewer" || role === "debugger") {
            // A reviewer's critical finding is a quality failure of the AUTHOR stage (00-architecture 6).
            if (critical) return this._failAuthor(run, stage, outcome);
            stage.status = "failed";
            return { done: true };
          }
          if (outcome.result?.status === "blocked") {
            // The stage could not do the task; a dearer model would not change that.
            run.diagnostics.push(`stage ${stage.id}: ${outcome.problems[0] ?? "stage reported blocked"} - blocked by the stage, run blocked`);
            stage.status = "failed";
            run.state = "blocked";
            return { done: true };
          }
          if (outcome.revisable && !isWrite) {
            // Read-only stage reported changes: report findings, no writes.
            stage.status = "passed";
            stage.result = outcome.result;
            run.diagnostics.push(`stage ${stage.id}: gate 'changes' in read-only mode - findings reported, no edits made`);
            return { done: true };
          }
          const r = await this._qualityFailure(run, stage, band, ctx, laneChoice, {
            reason: `quality gate failed: ${outcome.problems.slice(0, 2).join("; ")}`,
            problems: outcome.problems, revisable: outcome.revisable, result: outcome.result, diff: outcome.diff,
          });
          if (r.final) return r.final;
          continue attemptLoop;
        }
        default: {
          // Technical failure: at most one confirmed other route IN THE SAME BAND (the next entry of the band's routes), then stop (spec 8).
          run.diagnostics.push(`stage ${stage.id} attempt ${attempt}: ${outcome.code} ${outcome.message ?? ""}`.slice(0, 400));
          // No-progress detection: if the same failure repeats, stop retrying instead
          // of burning another attempt/lane on an identical error (spec P2.7).
          const techFp = `${outcome.code}:${(outcome.message ?? "").slice(0, 200)}`;
          if (stage._lastTechFailureFp === techFp && attempt > 1) {
            run.diagnostics.push(`stage ${stage.id}: no progress (repeated ${outcome.code}) - stopping retries`);
            stage.errors.push("no progress: repeated failure without new evidence");
            break attemptLoop;
          }
          stage._lastTechFailureFp = techFp;
          if (outcome.kind !== "timeout" && !run.activeChildren.size &&
              !isWrite && !EXEC_ROLES.has(role) && attempt === 1 && attempt < this.limits.maxStageAttempts) {
            const alternate = this._selectLane(stage, this._checkedSnapshot(), stage.lane, band);
            if (alternate) {
              laneChoice = alternate;
              stage.errors.push(`technical fallback to "${this._routeName(alternate.lane)}" (next route of the same band ${band})`);
              continue attemptLoop;
            }
          }
          break attemptLoop;
        }
      }
    }
    stage.status = "failed";
    run.diagnostics.push(`stage ${stage.id}: failed after ${stage.attempt} attempt(s)`);
    return { done: true };
  }

  // Counts one quality failure of `stage` in `band`. Returns { final } when the band loop must stop (a revision
  // finished, or the band escalates) or { retry: true } when the caller attempts the stage again in the band.
  async _qualityFailure(run, stage, band, ctx, laneChoice, { reason, problems, revisable, result, diff }) {
    const maxQF = this.limits.maxQualityRevisions + 1;
    stage.qualityFailures[band] = (stage.qualityFailures[band] ?? 0) + 1;
    const failures = stage.qualityFailures[band];
    if (this._stalled(stage)) {
      // The same outcome twice in a row: not the same way again - next route/band through the cascade, or a block with the report.
      stage.qualityFailures[band] = Math.max(failures, maxQF);
      reason = `${this._stallReason(run, stage, band)}; ${reason}`;
      this._setCarry(stage, ctx.isWrite ? { kind: "revision", escalate: true, problems, result, diff } : { kind: "retry", escalate: false, problems, result });
      return { final: { escalate: true, quality: true, reason } };
    }
    if (ctx.isWrite) {
      this._setCarry(stage, { kind: "revision", escalate: false, problems, result, diff });
      if (failures < maxQF) {
        // First failure in the band: one targeted revision of the current tree. Nothing on the tree yet (the
        // child changed no file): a fresh attempt in the same band, with the rejection reason in the handoff.
        if (stage.carry.kind === "revision") {
          run.diagnostics.push(`stage ${stage.id}: ${revisable ? "quality gate changes" : "result rejected"} -> one targeted revision`);
          return { final: await this._reviseLoop(run, stage, band, ctx, laneChoice) };
        }
        return { retry: true };
      }
      // The band's quality budget is spent: the next band gets the writer escalation (revision on the current tree).
      this._setCarry(stage, { kind: "revision", escalate: true, problems, result, diff });
      return { final: { escalate: true, quality: true, reason } };
    }
    this._setCarry(stage, { kind: "retry", escalate: false, problems, result });
    if (failures >= maxQF) return { final: { escalate: true, quality: true, reason } };
    return { retry: true };
  }

  // What the next child must know: bounded rejection reasons, findings, changed files and the actual diff.
  // Persisted with the stage (so a restart while awaiting_escalation keeps it); never carries secrets.
  _setCarry(stage, { kind, escalate, problems = [], result, diff }) {
    const entries = Array.isArray(diff) ? diff : [];
    const diffFiles = entries.map((entry) => this._worktreePath(entry?.file)).filter((path) => this._projectPath(path));
    const files = [...new Set([...(stage.verifiedChangedPaths ?? []), ...(stage.carry?.files ?? []), ...diffFiles])].slice(0, CARRY_FILES_MAX);
    const patch = entries.map((entry) => [entry?.patch, entry?.diff].find((text) => typeof text === "string") ?? "")
      .filter(Boolean).join("\n").slice(0, CARRY_PATCH_MAX);
    const findings = Array.isArray(result?.findings) ? result.findings : [];
    stage.carry = {
      kind: kind === "revision" && !files.length ? "retry" : kind,
      escalate,
      problems: problems.slice(0, 6).map((problem) => String(problem).slice(0, 300)),
      findings: findings.slice(0, 10).map((f) => `- [${f?.severity}] ${String(f?.message ?? "").slice(0, 300)}${f?.proposedFix ? ` (fix: ${String(f.proposedFix).slice(0, 200)})` : ""}`),
      messages: findings.map((f) => String(f?.message ?? "")).sort(),
      files,
      patch,
    };
  }

  // The targeted revision(s) of a writer on the current tree, within one band. The first failure in a band gets
  // one revision; a revision that fails is the second failure and escalates (0 failures after an escalation
  // allow the same pair again in the new band).
  async _reviseLoop(run, stage, band, ctx, laneChoice) {
    const maxQF = this.limits.maxQualityRevisions + 1;
    let waits = 0;
    const unavailable = new Map();
    const waited = new Set();
    stage.revised = true; // P8-5: a revised stage never qualifies for a skipped review
    for (;;) {
      if ((stage.qualityFailures[band] ?? 0) >= maxQF) {
        // The next band takes over the current tree and may rewrite the changed files.
        if (stage.carry) stage.carry.escalate = true;
        return { escalate: true, quality: true, reason: `quality failed ${maxQF} times in band ${band}` };
      }
      run.qualityRevisions = (run.qualityRevisions ?? 0) + 1;
      stage.status = "pending";
      const carry = stage.carry;
      const rev = await this._revisionChild(run, stage, ctx.agent, laneChoice, carry);
      if (rev.kind === "cancelled") {
        stage.status = "skipped";
        return { done: true };
      }
      if (rev.kind === "budget") {
        this._blockStage(run, stage, rev.message);
        return { done: true };
      }
      if (rev.kind === "pass") {
        stage.status = "passed";
        stage.result = rev.result;
        delete stage.carry;
        return { done: true };
      }
      if (rev.kind === "unavailable") {
        // Unavailability is not a quality failure and never a reason for a dearer band (except included -> priced
        // with escalation.onPaidUnavailable = next_band; the next band takes over the current tree).
        if (this._subscriptionFallback(stage, band)) {
          if (stage.carry) stage.carry.escalate = true;
          stage.errors.push(`provider unavailable in band ${band}; moving to the next paid band (escalation.onPaidUnavailable=next_band)`);
          return { escalate: true, reason: `subscription unavailable → balance (${rev.message})`.slice(0, 280) };
        }
        if (band === "free") unavailable.set(laneChoice.lane, rev.retryAfterMs);
        const freePlan = this._freeUnavailablePlan(stage, band, unavailable, waits < this.limits.maxStageAttempts, waited);
        if (freePlan?.alt) {
          waits++;
          stage.errors.push(`provider unavailable on free route "${this._routeName(laneChoice.lane)}"; retrying on free route "${this._routeName(freePlan.alt.lane)}" (same band)`);
          laneChoice = { ...freePlan.alt, selectOpts: { skip: [...unavailable.keys()] } };
          continue;
        }
        if (freePlan?.move) {
          if (stage.carry) stage.carry.escalate = true;
          const reason = `free lanes unavailable → subscription (${rev.message})`.slice(0, 280);
          stage.errors.push(`provider unavailable in band free; moving to the subscription (escalation.onFreeUnavailable=subscription)`);
          run.diagnostics.push(`stage ${stage.id}: ${reason}`.slice(0, 400));
          return { escalate: true, reason, onlyBand: "included" };
        }
        unavailable.clear();
        const remaining = this.limits.runTimeoutMs - (this.now() - run.startedAt - (Number.isFinite(run.pausedMs) ? run.pausedMs : 0));
        const wait = rev.retryAfterMs;
        if (Number.isFinite(wait) && wait >= 0 && wait < remaining && waits++ < this.limits.maxStageAttempts) {
          stage.errors.push(`provider unavailable in band ${band}; waiting ${wait} ms (Retry-After)`);
          if (band === "free") waited.add(laneChoice.lane);
          await sleep(wait);
          continue;
        }
        this._blockStage(run, stage, `provider unavailable in band ${band} during revision (${rev.message}); not escalating to a dearer band`);
        return { done: true };
      }
      if (rev.kind === "technical" || rev.kind === "timeout" || rev.kind === "error") {
        // Transport/provider fault: like any writer, not retried automatically and not a quality failure.
        stage.status = "failed";
        stage.errors.push(`revision child failed technically: ${rev.message ?? rev.code ?? rev.kind}`);
        run.diagnostics.push(`stage ${stage.id}: revision failed technically (${rev.message ?? rev.kind}); writer not retried`);
        return { done: true };
      }
      // No-progress: if the revision produced the same findings as the original, a dearer band cannot help.
      const origFindings = JSON.stringify(carry?.messages ?? []);
      const revFindings = JSON.stringify((stage.result?.findings ?? []).map((f) => f.message).sort());
      if (origFindings === revFindings && origFindings !== "[]") {
        run.diagnostics.push(`stage ${stage.id}: no progress (revision produced same findings) - stopping`);
        stage.status = "failed";
        stage.errors.push("no progress: revision did not change findings");
        run.state = "blocked";
        return { done: true };
      }
      stage.status = "running";
      stage.errors.push("revision did not clear the gate");
      stage.qualityFailures[band] = (stage.qualityFailures[band] ?? 0) + 1;
      if (this._stalled(stage)) {
        stage.qualityFailures[band] = Math.max(stage.qualityFailures[band], maxQF);
        const reason = this._stallReason(run, stage, band);
        this._setCarry(stage, { kind: "revision", escalate: true, problems: ["the previous revision did not clear the gate"], result: stage.result });
        return { escalate: true, quality: true, reason };
      }
      // An escalated revision keeps its permission to rewrite the changed files on the next try.
      this._setCarry(stage, { kind: "revision", escalate: carry?.escalate === true, problems: ["the previous revision did not clear the gate"], result: stage.result });
    }
  }

  // A reviewer's critical finding fails the AUTHOR stage(s) it reviewed: each is revised in its own band (or
  // escalated once that band's quality budget is spent) and the checks/review then run again on the new diff.
  _failAuthor(run, reviewer, outcome) {
    const byId = new Map(run.stages.map((s) => [s.id, s]));
    const ancestors = new Set();
    const walk = (s) => { for (const d of s.depends_on ?? []) if (!ancestors.has(d) && byId.has(d)) { ancestors.add(d); walk(byId.get(d)); } };
    walk(reviewer);
    const authors = run.stages.filter((s) => ancestors.has(s.id) && WRITE_ROLES.has(s.role) && s.status === "passed" && s.verifiedChangedPaths?.length);
    if (!authors.length || run.mode !== "write") {
      reviewer.status = "failed";
      run.diagnostics.push(`stage ${reviewer.id}: critical review finding, but no managed implementer stage to revise - reported, not retried`);
      return { done: true };
    }
    const authorIds = new Set(authors.map((s) => s.id));
    for (const author of authors) {
      const authorBand = bandOf(author);
      author.qualityFailures ??= {};
      author.qualityFailures[authorBand] = (author.qualityFailures[authorBand] ?? 0) + 1;
      this._setCarry(author, { kind: "revision", escalate: false, problems: outcome.problems, result: outcome.result });
      author.status = "pending";
      run.diagnostics.push(`stage ${author.id}: reviewer ${reviewer.id} found a critical problem -> revision in band ${authorBand}, then re-review`);
    }
    // Everything that verified or reviewed the old diff must run again on the new one.
    const reaches = (s, seen = new Set()) => (s.depends_on ?? []).some((d) => {
      if (authorIds.has(d)) return true;
      if (seen.has(d) || !byId.has(d)) return false;
      seen.add(d);
      return reaches(byId.get(d), seen);
    });
    const redo = (s) => s.id === reviewer.id || (["tester", "reviewer", "debugger"].includes(s.role) && s.status === "passed" && reaches(s));
    for (const s of run.stages.filter(redo)) {
      s.status = "pending";
      s.result = null;
      s.errors = [];
      s.childID = null;
      s.attempt = 0;
    }
    run._rewind = true;
    return { done: true };
  }

  async _childRules(agent, role, mode, paths) {
    try {
      const response = await this.v2.app.agents({ directory: this.directory });
      const agents = response?.data ?? response;
      const permission = Array.isArray(agents) && agents.find((entry) => entry.name === agent)?.permission;
      if (!Array.isArray(permission) || !permission.every((entry) => entry &&
          typeof entry.permission === "string" && typeof entry.pattern === "string" &&
          ["allow", "ask", "deny"].includes(entry.action))) return null;
      return rulesetFor(role, mode, paths, permission, [...new Set([...this.testCommands, ...this.lintCommands])], this._skillsFor(role));
    } catch {
      return null;
    }
  }

  // Reserved only when a child session is about to be created (after consent in mode ask), and for EVERY paid
  // child session: first attempts, retries, revisions. Both limits must hold: per run and per UTC day across all
  // runs of the workspace. Returns null on success, otherwise the reason the dispatch must not start.
  // The lane in `laneChoice` is first checked against the CURRENT cards (it may have changed band since the stage was
  // admitted or approved): see _confirmLaneBand. `laneChoice` is updated in place when another route in the band is used.
  _reservePaidDispatch(run, stage, laneChoice) {
    const capProblem = this._childCapProblem(run);
    if (capProblem) return capProblem;
    this._syncRestrictive();
    const verified = this._confirmLaneBand(run, stage, laneChoice);
    if (verified) return verified;
    if (isPaidBand(bandOf(stage))) {
      if (!this._paidAllowed()) return `${this._paidDenyReason()}: no paid band is dispatched`;
      // Last line of defence behind _requestBand: the band must still be allowed for the role, and (unless the mode
      // is auto) still approved for this stage. Approvals do not outlive a settings change.
      const band = bandOf(stage);
      const mode = effectiveEscalation(this.config).mode;
      if (!this._allowedBands(stage).includes(band)) {
        return `paid band ${band} is no longer allowed for role "${stage.role}" (role bands changed); nothing was dispatched`;
      }
      if (mode !== "auto" && !(stage.approvedBands ?? []).includes(band)) {
        return `paid band ${band} was not approved for this stage (escalation.mode ${mode}); nothing was dispatched`;
      }
      if (!(run.paidDispatches < this.limits.maxPaidDispatches)) {
        return `paid model dispatch limit reached (${this.limits.maxPaidDispatches} child sessions per run)`;
      }
      const costProblem = band === "priced" ? this._costProblem(run) : null;
      if (costProblem) return costProblem;
      const day = this._reserveDaily(band);
      if (!day.ok) {
        return `daily paid dispatch limit reached (${this.limits.maxPaidDispatchesPerDay} child sessions per UTC day across all runs and workspaces)${day.error ? `: ${day.error}` : ""}`;
      }
      stage.pendingReserved = true;
      run.paidDispatches++;
      stage.paidDispatches = (stage.paidDispatches ?? 0) + 1;
    }
    stage.uncertainDispatch = true;
    this._persist(run);
    return null;
  }

  // Band of a lane from the CURRENT verified snapshot (or its direct-route card), null when it cannot be verified.
  _currentLaneBand(snap, lane) {
    const card = Object.hasOwn(this.directCapabilities, lane) ? this.directCapabilities[lane] : snap?.ok ? snap.lanes?.[lane] : null;
    return laneBand(card);
  }

  // A stage's band is fixed at admission/approval, but the cards move (the snapshot is replaced on every tool call, on
  // approval and on recover). Before any child session is created the chosen lane must still be in the stage's band
  // by today's cards; otherwise another route in the SAME band is used, and when there is none the stage is not
  // dispatched. A dearer band is never accepted here: it can only be entered through _requestBand.
  // Returns null when the (possibly re-selected) lane is in the band, else the reason nothing was dispatched.
  // The re-selection keeps what the original selection demanded: the reviewer independence filter, the larger-context
  // floor and the skipped lanes (`laneChoice.selectOpts`, set where those were applied).
  _confirmLaneBand(run, stage, laneChoice) {
    const band = bandOf(stage);
    const snap = this._checkedSnapshot();
    const current = this._currentLaneBand(snap, laneChoice.lane);
    if (current === band) return null;
    const plan = this._independencePlan(run, stage);
    const base = { ...(laneChoice.selectOpts ?? {}) };
    let alt = this._selectLane(stage, snap, null, band, plan ? { ...base, accept: this._independenceAccept(plan) } : base);
    // Same fallback as the escalation path: only a non-strict plan may settle for a same-family reviewer.
    if (!alt && plan && plan.mode !== "strict") alt = this._selectLane(stage, snap, null, band, base);
    if (alt && this._currentLaneBand(snap, alt.lane) === band) {
      stage.errors.push(`"${this._routeName(laneChoice.lane)}" is no longer in band ${band} by the current capability cards; using "${this._routeName(alt.lane)}" (same band)`);
      stage.lane = alt.lane;
      laneChoice.lane = alt.lane;
      laneChoice.model = alt.model;
      // stage.independence described the old lane: recompute it for the new one.
      if (plan) this._checkIndependence(run, stage, band, laneChoice);
      return null;
    }
    return `"${this._routeName(laneChoice.lane)}" is ${current ?? "not verifiable"} by the current capability cards, not band ${band}, and no other route in band ${band} exists; nothing was dispatched (a dearer band needs consent)`;
  }

  // True when the answer to session.create is a definite refusal (an HTTP error status or an SDK error object):
  // the server said no, so no session exists and nothing needs inspecting. Timeouts, aborts and dropped
  // connections carry no status and stay unknown.
  _definiteCreateRefusal(value) {
    if (!value || typeof value !== "object") return false;
    const status = [value.status, value.statusCode, value.response?.status, value.cause?.status, value.data?.status]
      .find((v) => Number.isInteger(v));
    if (status !== undefined) return status >= 400 && status <= 599;
    return value.error !== undefined && value.error !== null && value.error !== false && !(value.data?.id ?? value.id);
  }

  // session.create with the uncertainty flag handled: it was set by _reservePaidDispatch before the call; it is cleared
  // here when the answer is a definite refusal, and kept for a lost/unknown answer (a session may exist).
  async _createSession(run, stage, input) {
    let created;
    // A definite refusal means no session exists: the paid reservation made for it is released (no cost to settle).
    const refused = () => { stage.uncertainDispatch = false; if (isPaidBand(bandOf(stage))) this._addDailyCost(0, false, takeReservation(stage)); this._persist(run); };
    try {
      created = await this.v2.session.create(input);
    } catch (error) {
      if (this._definiteCreateRefusal(error)) refused();
      throw error;
    }
    if (!(created?.data?.id ?? created?.id)) {
      if (this._definiteCreateRefusal(created)) refused();
      throw new Error("session.create returned no id");
    }
    run.childSessions = (run.childSessions ?? 0) + 1;
    return created;
  }

  // Stage journal wrappers [P8-2]: one journal line per finished attempt (and per revision child).
  async _attemptChild(run, stage, role, agent, laneChoice, isWrite) {
    const started = this.now();
    stage._usage = null;
    const outcome = await this._attemptChildInner(run, stage, role, agent, laneChoice, isWrite);
    this._recordAttempt(run, stage, outcome);
    this._journalAttempt(run, stage, laneChoice, outcome, started, false);
    return outcome;
  }

  async _revisionChild(run, stage, agent, laneChoice, carry) {
    const started = this.now();
    stage._usage = null;
    const outcome = await this._revisionChildInner(run, stage, agent, laneChoice, carry);
    this._recordAttempt(run, stage, outcome);
    this._journalAttempt(run, stage, laneChoice, outcome, started, true);
    return outcome;
  }

  // Numbers and lane names only: no task text, paths, findings or outputs. qualityFailures is the band's count
  // before this attempt. Never fails the run; a write problem is logged once.
  _journalAttempt(run, stage, laneChoice, outcome, started, revision) {
    try {
      if (!this.store?.appendJournal) return;
      const usage = stage._usage ?? null;
      if (!usage && (outcome?.kind === "cancelled" || outcome?.kind === "budget")) return; // nothing was dispatched
      const kind = outcome?.kind;
      const result = kind === "pass" || kind === "questions" || kind === "dialog_assumed" ? "pass"
        : kind === "gate" ? (outcome.result?.status === "blocked" ? "blocked" : "changes")
        : kind === "failed" ? "changes"
        : kind === "error" || kind === "timeout" || kind === "technical" ? "technical"
        : String(kind ?? "technical");
      const band = bandOf(stage);
      const a = run.analysis ?? {};
      const num = (v) => (Number.isFinite(v) ? v : null);
      const costUnknown = !usage || usage.costUnknown === true;
      const entry = {
        runId: run.runId,
        stageId: stage.id,
        role: stage.role,
        band,
        lane: String(laneChoice?.lane ?? stage.lane ?? ""),
        attempt: num(stage.attempt) ?? 0,
        revision,
        outcome: result,
        qualityFailures: (stage.qualityFailures?.[band] ?? 0),
        costUsd: costUnknown ? null : usage.costUsd,
        costUnknown,
        tokens: usage?.tokens ? { ...usage.tokens, reasoning: usage.tokens.reasoning ?? null } : { input: null, output: null, reasoning: null, cacheRead: null, cacheWrite: null },
        cache: { share: usage?.cache?.share ?? null, savedUsd: usage?.cache?.savedUsd ?? null },
        durationMs: Math.max(0, this.now() - started),
        assessment: { complexity: num(a.complexity), scope: num(a.scope), risk: num(a.risk), strategy: typeof run.strategy === "string" ? run.strategy : null },
        difficulty: stage.difficulty === "light" || stage.difficulty === "heavy" ? stage.difficulty : "normal",
        variant: typeof stage.variant === "string" ? stage.variant : null,
      };
      this.store.appendJournal(entry, this.now(), (e) => {
        if (!this._journalWarned) { this._journalWarned = true; this.log(`stage journal write failed (further failures not logged): ${String(e?.message ?? e).slice(0, 200)}`); }
      });
    } catch (e) {
      if (!this._journalWarned) { this._journalWarned = true; this.log(`stage journal failed: ${String(e?.message ?? e).slice(0, 200)}`); }
    }
  }

  // Reasoning effort: the variant of the route that produced this lane for the stage's role (route.variant; a heavy
  // stage prefers the heavy tier's). A gateway lane's variant is used only when the host catalog lists it for the
  // lane's model; a direct model's variant was validated when the route was registered. No route variant -> default.
  _variantFor(stage, lane) {
    const entry = this.routes?.[stage?.role];
    if (!entry) return undefined;
    const heavy = tierDifficulty(stage) === "heavy";
    const pool = [...(heavy ? Object.values(entry.tiers ?? {}).map((t) => t?.heavy) : []), ...entry.free, ...entry.included, ...entry.priced,
      ...(heavy ? [] : Object.values(entry.tiers ?? {}).map((t) => t?.heavy))];
    const variant = pool.find((r) => r?.lane === lane)?.variant;
    if (typeof variant !== "string" || !variant) return undefined;
    return Object.hasOwn(this.directCapabilities, lane) || (this.modelVariants[lane] ?? []).includes(variant) ? variant : undefined;
  }

  // Session-creation variant; the choice is recorded on the stage for the journal.
  _applyVariant(stage, lane) {
    const variant = this._variantFor(stage, lane);
    stage.variant = variant ?? null;
    return variant;
  }

  // P4-1: only stages that require `vision` get the run's images. Images lost with a restart are reported, not skipped.
  _imageParts(run, stage) {
    const needs = Array.isArray(stage.required_capabilities) && stage.required_capabilities.includes("vision");
    if (!needs || !(run.imageCount > 0)) return { parts: [] };
    if (!run._images?.length) return { parts: [], error: "images not available after restart" };
    return { parts: run._images.map((p) => ({ ...p })) };
  }

  async _attemptChildInner(run, stage, role, agent, laneChoice, isWrite) {
    if (stage.dialog?.childID && !run._dry) {
      // The stage asked and was answered: the answers go into the SAME child session as the next user message.
      const continued = await this._continueDialog(run, stage, role, agent, laneChoice, isWrite);
      if (continued) return continued;
    }
    stage.childID = null;
    let childID = null;
    try {
      const permission = await this._childRules(agent, role, run.mode, stage.writePaths);
      if (run._cancelRequested) return { kind: "cancelled" };
      if (!permission) return { kind: "error", code: ERR.OUT_OF_SCOPE, message: "native agent permissions unavailable" };
      const imageParts = this._imageParts(run, stage);
      if (imageParts.error) return { kind: "error", code: ERR.OUT_OF_SCOPE, message: imageParts.error };
      const limitReason = this._reservePaidDispatch(run, stage, laneChoice);
      if (limitReason) return { kind: "budget", message: limitReason };
      const created = await this._createSession(run, stage, {
        directory: this.directory,
        parentID: run.parentSessionID,
        title: `fl ${run.runId} ${stage.id}`,
        agent,
        model: { id: laneChoice.model, providerID: this.laneProviders[laneChoice.lane] ?? this.providerId, variant: this._applyVariant(stage, laneChoice.lane) },
        permission,
        metadata: { fl_run: run.runId, fl_stage: stage.id, fl_role: role },
      });
      childID = created?.data?.id ?? created?.id;
      stage.childID = childID;
      stage.messagesSeen = 0;
      stage.routeFamilies = this._routeFamilies(laneChoice.lane);
      stage.routeDirect = Object.hasOwn(this.directCapabilities, laneChoice.lane);
      const paidSession = isPaidBand(bandOf(stage));
      stage.uncertainDispatch = false;
      this._persist(run);
      if (run._cancelRequested) {
        await this._abortChild(childID);
        if (paidSession) this._addDailyCost(0, false, takeReservation(stage)); // nothing was prompted: settle the reservation
        return { kind: "cancelled", code: ERR.OUT_OF_SCOPE, message: "cancelled before prompting child" };
      }

      // Passing prompt.tools would replace the session's rules in OpenCode 1.19.5.
      const handoff = this._handoff(run, stage, role, isWrite);
      const outcome = await this._promptChild(run, {
        sessionID: childID,
        directory: this.directory,
        agent,
        model: { providerID: this.laneProviders[laneChoice.lane] ?? this.providerId, modelID: laneChoice.model },
        variant: this._variantFor(stage, laneChoice.lane),
        parts: [{ type: "text", text: handoff }, ...imageParts.parts],
      }, role);
      return await this._processTurn(run, stage, role, isWrite, childID, outcome, paidSession);
    } catch (e) {
      const msg = String(e?.message ?? e).slice(0, 300);
      if (run._cancelRequested) return { kind: "cancelled", code: ERR.OUT_OF_SCOPE, message: "cancelled" };
      return { kind: "error", code: ERR.CHILD_ERROR, message: msg };
    }
  }

  // True only when the host definitely says the child session no longer exists (404 / not found). A host without
  // session.get, or any other failure, counts as "still there": a failed prompt then ends in the normal retry path.
  async _dialogChildGone(childID) {
    const get = this.v2?.session?.get;
    if (typeof get !== "function") return false;
    try {
      const response = await get.call(this.v2.session, { sessionID: childID, directory: this.directory });
      if (response && typeof response === "object" && "error" in response && response.error) {
        const status = [response.status, response.response?.status, response.error?.status, response.error?.statusCode].find((v) => Number.isInteger(v));
        return status === 404 || /not.?found/i.test(String(response.error?.name ?? response.error?.message ?? ""));
      }
      const data = response?.data ?? response;
      return data === null || data === undefined || data === false;
    } catch (error) {
      const status = [error?.status, error?.statusCode, error?.response?.status].find((v) => Number.isInteger(v));
      return status === 404 || /not.?found/i.test(String(error?.name ?? "") + " " + String(error?.message ?? ""));
    }
  }

  // Continues a dialog stage in its existing child session. Returns the stage outcome, or null when the child session is
  // gone (the stage then re-runs in a new session with the answers in its handoff - the old path).
  async _continueDialog(run, stage, role, agent, laneChoice, isWrite) {
    const childID = stage.dialog.childID;
    if (await this._dialogChildGone(childID)) {
      run.diagnostics.push(`stage ${stage.id}: the dialog child session is gone; the stage re-runs in a new session with the answers in its handoff`);
      stage.dialog = null;
      return null;
    }
    // Cleared now: any failure from here on retries in a fresh session with the full handoff (answers included).
    stage.dialog = null;
    try {
      if (run._cancelRequested) return { kind: "cancelled" };
      // A paid continuation is a model dispatch like any other: reserved, counted and priced; no session is created.
      const limitReason = this._reservePaidDispatch(run, stage, laneChoice);
      if (limitReason) return { kind: "budget", message: limitReason };
      stage.childID = childID;
      const paidSession = isPaidBand(bandOf(stage));
      stage.uncertainDispatch = false;
      this._persist(run);
      const text = this._dialogMessage(run, stage, role);
      stage.dialogAssumed = false;
      const outcome = await this._promptChild(run, {
        sessionID: childID,
        directory: this.directory,
        agent,
        model: { providerID: this.laneProviders[laneChoice.lane] ?? this.providerId, modelID: laneChoice.model },
        variant: this._variantFor(stage, laneChoice.lane),
        parts: [{ type: "text", text }],
      }, role);
      return await this._processTurn(run, stage, role, isWrite, childID, outcome, paidSession, stage.messagesSeen ?? 0);
    } catch (e) {
      const msg = String(e?.message ?? e).slice(0, 300);
      if (run._cancelRequested) return { kind: "cancelled", code: ERR.OUT_OF_SCOPE, message: "cancelled" };
      return { kind: "error", code: ERR.CHILD_ERROR, message: msg };
    }
  }

  // The settled child turn -> the stage outcome (usage, errors, StageResult validation, questions, gate). `skip`: assistant
  // messages of earlier rounds of the same child session that are already counted.
  async _processTurn(run, stage, role, isWrite, childID, outcome, paidSession, skip = 0) {
    await this._recordChildUsage(run, stage, childID, outcome, paidSession, skip);
    if (outcome.kind !== "response") return outcome;
    const res = outcome.response;
    const info = res?.data?.info ?? res?.info;
    const parts = res?.data?.parts ?? res?.parts ?? [];
    if (outcome.kind === "response" && info?.error) {
      const name = String(info.error?.name ?? "Error");
      const detail = `child error: ${name}`;
      // A structured-output failure means the model did not deliver a usable StageResult: quality, not transport.
      if (name === "StructuredOutputError") {
        return { kind: "invalid", code: ERR.INVALID_STAGE_OUTPUT, message: detail, diff: isWrite ? await this._childDiff(childID, info?.parentID) : [] };
      }
      switch (classifyChildError(info.error)) {
        case "aborted":
          return { kind: "timeout", code: ERR.STAGE_TIMEOUT, message: "stage aborted (timeout or cancel)" };
        case "auth":
          return { kind: "auth", code: ERR.CHILD_ERROR, message: detail };
        case "unavailable":
          return { kind: "unavailable", code: ERR.CHILD_ERROR, message: detail, retryAfterMs: retryAfterMs(info.error, this.now()) };
        case "context_overflow":
          return { kind: "context_overflow", code: ERR.CHILD_ERROR, message: detail };
        default:
          // technical (and output_limit): transport/provider fault, one alternate in the same band.
          return { kind: "error", code: ERR.CHILD_ERROR, message: detail };
      }
    }
    const text = parts.filter((p) => p?.type === "text" && typeof p.text === "string").map((p) => p.text).join("\n");
    const json = extractFinalJson(text);
    const bad = json.ok ? validateStageResult(json.value, stage.id, role) : null;
    if (!json.ok || !bad.ok) {
      // Invalid output is a quality failure; a writer's partial changes are carried to the next attempt.
      return { kind: "invalid", code: ERR.INVALID_STAGE_OUTPUT, message: json.ok ? bad.errors.slice(0, 3).join("; ") : json.reason,
        diff: isWrite ? await this._childDiff(childID, info?.parentID) : [] };
    }
    stage.result = json.value;
    // A stage that asks (any role: questions, or status needs_input): the run waits for the answers and the stage
    // continues in the SAME child session (or proceeds on assumptions when questions.mode is recommended).
    const asked = Array.isArray(json.value.questions) ? json.value.questions : [];
    const needsInput = json.value.status === "needs_input";
    if (needsInput && run._dry) return { kind: "invalid", code: ERR.INVALID_STAGE_OUTPUT, message: "needs_input in a dry run: nothing can be asked" };
    if (!run._dry && !stage.side && (asked.length || needsInput)) {
      const verdict = this._stageQuestions(run, stage, role, asked, needsInput);
      if (verdict === "wait") {
        stage.dialog = { childID };
        return { kind: "questions" };
      }
      if (verdict === "exhausted") return { kind: "dialog_blocked", message: `the stage asked for more input after the question rounds were used up (${stage.dialogRounds ?? 0} round(s) for this stage); nothing was assumed - start a new run with a clearer brief or raise limits.maxSkillQuestionRounds` };
      if (needsInput) {
        stage.dialog = { childID };
        stage.dialogAssumed = true;
        return { kind: "dialog_assumed" };
      }
    }
    // Diff evidence for write stages (spec 11 step 5): read the actual diff.
    const diff = isWrite ? await this._childDiff(childID, info?.parentID) : [];
    const nativeParts = role === "tester" || stage.requiredReview ? await this._childToolParts(childID) : [];
    const gate = this._gate(run, stage, role, json.value, diff, isWrite, nativeParts);
    if (gate.ok) return { kind: "pass" };
    return { kind: "gate", problems: gate.problems, revisable: gate.revisable, result: json.value, diff };
  }

  // One revision child on the CURRENT working tree. `carry` holds what the child must know (findings, changed files,
  // the actual diff). With carry.escalate the child is a higher-band model that may rewrite the changed files.
  // Returns { kind: pass | failed | cancelled | budget | unavailable | technical }: only "failed" (no usable or
  // gate-passing result) is a quality failure.
  async _revisionChildInner(run, stage, agent, laneChoice, carry) {
    const revisionPaths = [...new Set([...(stage.verifiedChangedPaths ?? []), ...(carry?.files ?? [])])];
    if (!revisionPaths.length) return { kind: "failed" };
    let childID = null;
    try {
      const permission = await this._childRules(agent, stage.role, run.mode, revisionPaths);
      if (run._cancelRequested) return { kind: "cancelled" };
      if (!permission) return { kind: "technical", message: "native agent permissions unavailable" };
      const limitReason = this._reservePaidDispatch(run, stage, laneChoice);
      if (limitReason) return { kind: "budget", message: limitReason };
      const created = await this._createSession(run, stage, {
        directory: this.directory,
        parentID: run.parentSessionID,
        title: `fl ${run.runId} ${stage.id} (revision)`,
        agent,
        model: { id: laneChoice.model, providerID: this.laneProviders[laneChoice.lane] ?? this.providerId, variant: this._applyVariant(stage, laneChoice.lane) },
        permission,
        metadata: { fl_run: run.runId, fl_stage: stage.id, fl_revision: true },
      });
      childID = created?.data?.id ?? created?.id;
      stage.childID = childID;
      stage.routeFamilies = this._routeFamilies(laneChoice.lane);
      stage.routeDirect = Object.hasOwn(this.directCapabilities, laneChoice.lane);
      const paidSession = isPaidBand(bandOf(stage));
      stage.uncertainDispatch = false;
      this._persist(run);
      if (run._cancelRequested) {
        await this._abortChild(childID);
        if (paidSession) this._addDailyCost(0, false, takeReservation(stage)); // nothing was prompted: settle the reservation
        return { kind: "cancelled", code: ERR.OUT_OF_SCOPE, message: "cancelled before prompting child" };
      }
      const findings = [...(carry?.findings ?? []), ...(carry?.problems ?? []).map((problem) => `- [gate] ${problem}`)].join("\n").slice(0, HANDOFF_MAX_CHARS);
      const escalated = carry?.escalate === true;
      const handoff = [
        `FL MANAGED STAGE REVISION - write mode${escalated ? `, escalated to band ${bandOf(stage)}` : ""}. run ${run.runId} stage ${stage.id}.`,
        this._languageLine(),
        this._skillsFor(stage.role).length ? `Load these skills first, and no others: ${this._skillsFor(stage.role).join(", ")}. ${stageContractRule(true)}` : "",
        this._answersBlock(run, "implementer"),
        escalated
          ? "A previous model left the working tree in the state described below and could not finish. Start from the CURRENT tree (nothing was rolled back). You may rewrite any of the changed files if that is the better fix; do not touch unrelated files or expand scope."
          : "Fix ONLY the findings below in the already-changed files. Do not expand scope.",
        `changed files: ${JSON.stringify(revisionPaths)}`,
        escalated && carry?.patch ? `diff so far (truncated):\n${carry.patch}` : "",
        findings || "(no findings listed)",
        this._testLogBlock(run, false),
        stageRules(stage.role),
        `Return the final StageResult JSON with stageId "${stage.id}". status "pass" = work is complete and self-verified (report pass once the findings above are resolved, or documented as accepted design decisions); "changes" = work is still incomplete; "blocked" = cannot proceed. Include changedPaths and evidence for every change you made. Do not write the StageResult to a file.`,
      ].filter(Boolean).join("\n\n");
      const outcome = await this._promptChild(run, {
        sessionID: childID,
        directory: this.directory,
        agent,
        model: { providerID: this.laneProviders[laneChoice.lane] ?? this.providerId, modelID: laneChoice.model },
        variant: this._variantFor(stage, laneChoice.lane),
        parts: [{ type: "text", text: handoff }],
      }, stage.role);
      await this._recordChildUsage(run, stage, childID, outcome, paidSession);
      if (outcome.kind !== "response") return outcome.kind === "cancelled" ? outcome : { ...outcome, kind: "technical" };
      const res = outcome.response;
      const info = res?.data?.info ?? res?.info;
      const parts = res?.data?.parts ?? res?.parts ?? [];
      if (info?.error) {
        const name = String(info.error?.name ?? "Error");
        if (name === "StructuredOutputError") return { kind: "failed" };
        const cls = classifyChildError(info.error);
        const message = `child error: ${name}`;
        if (cls === "unavailable") return { kind: "unavailable", message, retryAfterMs: retryAfterMs(info.error, this.now()) };
        if (cls === "auth" || cls === "context_overflow") return { kind: "unavailable", message, retryAfterMs: null };
        return { kind: "technical", message };
      }
      const text = parts.filter((p) => p?.type === "text" && typeof p.text === "string").map((p) => p.text).join("\n");
      const json = extractFinalJson(text);
      if (!json.ok) return { kind: "failed" };
      const v = validateStageResult(json.value, stage.id, stage.role);
      if (!v.ok) return { kind: "failed" };
      stage.result = json.value;
      const diff = await this._childDiff(childID, info?.parentID);
      if (!this._gate(run, stage, stage.role, json.value, diff, true).ok) return { kind: "failed" };
      // A higher-band rewrite may touch files the previous child changed without a verified diff: the review
      // must read them too (they come from a native session diff, not from a model claim).
      if (escalated) stage.verifiedChangedPaths = [...new Set([...(stage.verifiedChangedPaths ?? []), ...(carry?.files ?? [])])];
      return { kind: "pass", result: json.value };
    } catch {
      return { kind: "technical", message: "revision session could not be created or completed" };
    }
  }

  // -------------------------------------------------------------------------
  // Quality gates (spec 11.2)
  // -------------------------------------------------------------------------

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
  }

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
  }

  _worktreePath(file) {
    if (typeof file !== "string") return "";
    return (isAbsolute(file) ? relative(this.worktree, file) : file).split(sep).join("/");
  }

  _projectPath(file) {
    if (typeof file !== "string" || !file || file.includes("\0") || isAbsolute(file) || /^[A-Za-z]:|^\\\\/.test(file)) return false;
    const parts = file.replaceAll("\\", "/").split("/");
    return !parts.some((part) => part === ".." || !part);
  }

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
        if (claimed.length === 0 && diff.length === 0) {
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
        if (scope.length && files.size > 0) {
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
    if (role === "reviewer" || role === "debugger") {
      for (const f of result.findings ?? []) {
        if (f.severity === "critical") {
          problems.push(`reviewer critical finding: ${String(f.message).slice(0, 200)}`);
          return { ok: false, problems, revisable: true };
        }
      }
    }
    return { ok: problems.length === 0, problems, revisable: false, unverified };
  }

  // -------------------------------------------------------------------------
  // Handoff (spec 13): stable prefix, bounded dynamic data, no transcript.
  // -------------------------------------------------------------------------

  // -------------------------------------------------------------------------
  // Cancellation / dispose (spec 11 step 6, 12)
  // -------------------------------------------------------------------------

  _planCommands(run) { return (this._planVerification(run)?.commands ?? []).map((c) => c.command); }

  _isConfiguredTest(args) {
    return typeof args?.command === "string" && args.command.trim().length > 0;
  }

  enforceManagedTool({ tool, sessionID }, args) {
    if (tool !== "bash" && tool !== "shell") return;
    for (const run of this.runs.values()) {
      const child = run.activeChildren.get(sessionID);
      if (!child) continue;
      if ((!EXEC_ROLES.has(child.role) && !(run.mode === "write" && WRITE_ROLES.has(child.role))) || child.stopping || run._cancelRequested) {
        throw new Error("Managed shell call is unavailable for this stage or stopped run");
      }
      return;
    }
  }

  observeNativeTool({ sessionID, tool, callID, input, result }) {
    if (typeof sessionID !== "string" || typeof callID !== "string") return;
    for (const run of this.runs.values()) {
      const child = run.activeChildren.get(sessionID);
      if (child?.role !== "tester" || (tool !== "bash" && tool !== "shell") || !this._isConfiguredTest(input)) continue;
      child.nativeToolParts ??= new Map();
      child.nativeToolParts.set(callID, {
        type: "tool",
        sessionID,
        callID,
        tool,
        state: {
          status: result?.status ?? "completed",
          input,
          metadata: result?.metadata ?? result?.state?.metadata ?? {},
          output: typeof result?.output === "string" ? result.output : undefined,
        },
      });
      return;
    }
  }

  async _promptChild(run, input, role) {
    const childID = input.sessionID;
    let interrupt;
    const interrupted = new Promise((resolve) => { interrupt = resolve; });
    const child = {
      role,
      stopping: false,
      stop: (kind) => {
        child.stopping = true;
        interrupt({
          kind,
          code: kind === "timeout" ? ERR.STAGE_TIMEOUT : kind === "error" ? ERR.CHILD_ERROR : ERR.OUT_OF_SCOPE,
          message: kind === "timeout" ? "stage prompt timed out; stop requested" :
            kind === "error" ? "child prompt completion unconfirmed" : "child cancellation requested",
        });
        child.abort ??= this._abortChild(childID).then((acknowledged) => {
          if (acknowledged) this._settleChild(run, childID);
        });
      },
    };
    run.activeChildren.set(childID, child);
    this._persist(run);
    const timer = setTimeout(() => child.stop("timeout"), this.limits.stageTimeoutMs);
    const prompt = Promise.resolve().then(async () => {
      if (run._cancelRequested) {
        this._settleChild(run, childID);
        return null;
      }
      return await this.v2.session.prompt(input);
    }).then((response) => {
      if (response === null && run._cancelRequested) return { kind: "cancelled" };
      if (!(response?.data?.info ?? response?.info)) throw new Error("child prompt completion unconfirmed");
      child.stopping = true;
      this._settleChild(run, childID);
      return { kind: "response", response };
    }).catch(() => {
      child.stop("error");
      return { kind: "error", code: ERR.CHILD_ERROR, message: "child prompt completion unconfirmed" };
    });
    try {
      return await Promise.race([interrupted, prompt]);
    } finally {
      clearTimeout(timer);
    }
  }

  _settleChild(run, childID) {
    run.activeChildren.delete(childID);
    this._persist(run);
    this._releaseWriter(run);
  }

  _releaseWriter(run) {
    if (run.activeChildren.size === 0 && !run._unconfirmed?.length && !run.stages.some((s) => s.uncertainDispatch) && (TERMINAL.has(run.state) || WAITING.has(run.state))) {
      const token = this._mutationTokens.get(run.runId);
      if (token) { this.store?.release(token); this._mutationTokens.delete(run.runId); }
    }
    if (TERMINAL.has(run.state) && run.activeChildren.size === 0 && this.writers.get(this.workspace) === run.runId) {
      this.writers.delete(this.workspace);
    }
  }

  async _cancel(run, reason) {
    if (TERMINAL.has(run.state)) return;
    run._cancelRequested = true;
    run.state = "cancelled";
    run.updatedAt = this.now();
    run.diagnostics.push(`cancelled: ${reason ?? "abort"}`);
    for (const child of run.activeChildren.values()) child.stop("cancelled");
    this._releaseWriter(run);
  }

  async _abortChild(childID) {
    try {
      const response = await this.v2.session.abort({ sessionID: childID, directory: this.directory });
      return (response?.data ?? response) === true;
    } catch {
      return false;
    }
  }

  async dispose() {
    if (this._disposed) return;
    this._disposed = true;
    if (this._sweeper) clearInterval(this._sweeper);
    const activeRuns = [...this.runs.values()].filter((r) => !TERMINAL.has(r.state));
    await Promise.all(
      activeRuns.map((r) => Promise.race([this._cancel(r, "plugin dispose"), sleep(DISPOSE_DEADLINE_MS)])),
    );
    for (const r of activeRuns) if (!TERMINAL.has(r.state)) { r.state = "cancelled"; r.updatedAt = this.now(); }
  }

  // -------------------------------------------------------------------------
  // Reporting
  // -------------------------------------------------------------------------

  _refusal(code, message, extra) {
    return {
      title: "fl_orchestrate",
      output: [
        `FL-ORCHESTRATE ${code}: ${message}`,
        "",
        "Native OpenCode path is unaffected: continue in this session, or use the free agents manually",
        "(explore / fl-planner / fl-implementer / fl-reviewer) with /fl-run once the integration is enabled.",
      ].join("\n"),
      metadata: { code, ...extra },
    };
  }

  // /fl-run --dry [P8-3]: the plan after the single Assessment and admission, with no child session and no dollar
  // estimate. Candidates come from stageCandidates + the same admission check the dispatch uses.
  _dryReport(run, admission) {
    const mode = effectiveEscalation(this.config).mode;
    const snap = this._checkedSnapshot();
    const cards = { ...(snap?.ok ? snap.lanes : {}), ...this.directCapabilities };
    const byId = new Map(run.stages.map((s) => [s.id, s]));
    const ordered = [...new Set([...(run.order ?? []), ...run.stages.map((s) => s.id)])].map((id) => byId.get(id)).filter(Boolean);
    const lines = [`FL-ORCHESTRATE run ${run.runId} - DRY RUN: nothing was dispatched (no child session created, no model called)`];
    lines.push(`mode: ${run.mode} | strategy: ${run.strategy ?? "n/a"} | escalation mode: ${mode}`);
    const a = run.analysis;
    if (a) lines.push(`assessment: complexity ${a.complexity ?? "?"}, scope ${a.scope ?? "?"}, risk ${a.risk ?? "?"}`);
    lines.push("stages (dependency order):");
    for (const s of ordered) {
      lines.push(`  - ${s.id} role=${s.role} depends_on=${JSON.stringify(s.depends_on ?? [])} model_tier=${s.model_tier ?? "free"} start=${s.lane ? `${bandOf(s)}/${this._routeName(s.lane)}` : "none"} => ${s.status}`);
      for (const band of this._allowedBands(s)) {
        const list = stageCandidates(this.routes, s, band, cards);
        if (!list.length) { lines.push(`      band ${band}: no candidates`); continue; }
        for (const c of list) {
          const ok = typeof c.lane === "string" && this._selectLane(s, snap, null, band, { only: c.lane });
          lines.push(`      band ${band}: ${this._routeName(c.lane)} (${c.source}) - ${ok ? "admissible" : "not admissible now (capability, context or registration)"}`);
        }
      }
      for (const e of s.errors ?? []) lines.push(`      ! ${String(e).slice(0, 300)}`);
    }
    lines.push("consent points:");
    const consent = [];
    for (const c of run._dryConsent ?? []) consent.push(`stage ${c.stageId}: paid start ${c.fromBand ?? "start"} -> ${c.toBand}${c.route ? ` (${this._routeName(c.route)})` : ""} - ${c.reason}`);
    for (const s of ordered) {
      const paid = this._allowedBands(s).filter(isPaidBand);
      if (paid.length && this._paidAllowed()) consent.push(`stage ${s.id}: a quality failure in ${bandOf(s)} escalates to ${paid.join("/")}`);
    }
    if (!consent.length) lines.push("  none (Paid models or the role bands allow no paid band)");
    for (const c of consent) lines.push(`  - ${c}`);
    lines.push(mode === "ask" ? "  Each paid band is entered only after your /fl-resume <runId> approve <nonce> (or the Settings button)."
      : "  Escalation mode auto: a paid band starts without asking, within the limits below.");
    lines.push(`limits: stages ${this.limits.maxStages}, attempts per stage ${this.limits.maxStageAttempts}, quality revisions ${this.limits.maxQualityRevisions}, paid sessions per run ${this.limits.maxPaidDispatches}, per UTC day ${this.limits.maxPaidDispatchesPerDay} (today ${this._paidToday()}), cost caps: run ${this.limits.maxRunCostUsd > 0 ? usd(this.limits.maxRunCostUsd) : "off"}, day ${this.limits.maxDailyCostUsd > 0 ? usd(this.limits.maxDailyCostUsd) : "off"}`);
    if (admission?.problems?.length) {
      lines.push("admission problems:");
      for (const p of admission.problems.slice(0, 12)) lines.push(`  - ${p.slice(0, 300)}`);
    }
    lines.push("No dollar estimate is given. Nothing was dispatched; run /fl-run again without --dry to execute.");
    return {
      title: `fl dry run ${run.runId}`,
      output: lines.join("\n"),
      metadata: { runId: run.runId, state: run.state, dry: true, strategy: run.strategy, paidDispatches: 0, costUsd: 0, costUnknown: false },
    };
  }

  _report(run, note) {
    this._persist(run);
    this._releaseWriter(run);
    const lines = [];
    lines.push(`FL-ORCHESTRATE run ${run.runId} - state: ${run.state}${note ? ` (${note})` : ""}`);
    lines.push(`mode: ${run.mode} | strategy: ${run.strategy ?? "n/a"}`);
    if (run.coordinatorWarning) lines.push(run.coordinatorWarning);
    const t = run.taskInfo;
    if (t && (t.kind || t.writes !== null || t.difficulty)) {
      lines.push(`task: kind ${t.kind ?? "?"}, changes files ${t.writes === null ? "?" : t.writes ? "yes" : "no"}, difficulty ${t.difficulty ?? "?"}${t.classifiedBy ? ` (classified by ${t.classifiedBy}${t.confidence !== null && t.confidence !== undefined ? `, confidence ${t.confidence}` : ""})` : ""}`);
    }
    if (run.writeNote) lines.push(run.writeNote);
    const a = run.assessment ?? {};
    lines.push(`assessment: ${a.ok ? `ok (${a.mode}${a.cached ? ", cached" : ""}${a.fallbackUsed ? ", fallback_used" : ""})` : `unavailable (${a.code})`}`);
    if (run.stages.length) {
      lines.push("stages:");
      for (const s of run.stages) {
        const tier = bandOf(s);
        const bits = [`${s.id}`, `role=${s.role}`, s.agent ? `agent=${s.agent}` : "", s.lane ? `lane=${tier}/${Object.hasOwn(this.directCapabilities, s.lane) ? this._routeName(s.lane) : `${this.laneProviders[s.lane] ?? this.providerId}/${s.lane}`}` : "", `attempt=${s.attempt ?? 0}`];
        if (s.childID) bits.push(`child=${s.childID}`);
        lines.push(`  - ${bits.filter(Boolean).join(" ")} => ${s.status}${s.readOnlySubstitute ? " [read-only substitute]" : ""}`);
        if (s.reviewSkipped) lines.push(`      ${s.reviewSkipped}`);
        if (s.verificationSkipped) lines.push(`      ${s.verificationSkipped}`);
        if (s.startFallback) lines.push(`      Start was paid, ran on the free route instead: ${s.startFallback}${s.role === "reviewer" ? " (not independently reviewed by a paid model)" : ""}`);
        if (s.usage || s.childID) lines.push(`      ${cacheLine(s.usage)}`);
        for (const e of s.errors.slice(0, 3)) lines.push(`      ! ${e.slice(0, 300)}`);
      }
    }
    lines.push(`paid model sessions: ${run.paidDispatches ?? 0}/${this.limits.maxPaidDispatches} (session limit)`);
    if (run.stages.some((s) => s.usage)) lines.push(`cache total: ${cacheLine(run.stages.reduce((t, s) => addUsage(t, s.usage), null))}`);
    lines.push(`cost: ${run.costUnknown ? `${usd(run.costUsd)} known, some sessions unknown` : usd(run.costUsd ?? 0)}${this.limits.maxRunCostUsd > 0 ? ` (run cap ${usd(this.limits.maxRunCostUsd)}${this.limits.maxDailyCostUsd > 0 ? `, daily cap ${usd(this.limits.maxDailyCostUsd)}` : ""})` : this.limits.maxDailyCostUsd > 0 ? ` (daily cap ${usd(this.limits.maxDailyCostUsd)})` : " (no USD cap)"}`);
    const requests = run.stages.filter((s) => s.escalation);
    if (requests.length) {
      lines.push("");
      lines.push("## Paid escalation - waiting for YOUR decision (nothing paid has been dispatched for these stages)");
      for (const s of requests) {
        const e = s.escalation;
        lines.push([
          `- stage ${s.id} (role ${s.role}): band ${e.fromBand ?? "start"} -> ${e.toBand} - ${e.reason}`,
          `  route: ${e.route?.providerID ?? "?"}/${e.route?.model ?? "?"}${e.route?.lane && !Object.hasOwn(this.directCapabilities, e.route.lane) ? ` (lane ${e.route.lane})` : ""}${e.route?.variant ? `, variant ${e.route.variant}` : ""}`,
          `  approve: /fl-resume ${run.runId} approve ${e.nonce}`,
          `  deny:    /fl-resume ${run.runId} deny ${e.nonce}`,
          "  Only your own /fl-resume command (or the Approve/Deny buttons in the runs panel) counts; the assistant cannot approve for you.",
        ].join("\n"));
      }
    }
    if (run.state === "awaiting_answer" && run.questions?.length) {
      const asked = run.questions.map((q) => ({
        question: `${q.question} ${roundMarker(run)}`, header: q.header,
        options: [...(q.recommended ? q.options.filter((o) => o.label === q.recommended).map((o) => ({ ...o, label: `${o.label} (Recommended)` })) : []),
          ...q.options.filter((o) => o.label !== q.recommended)],
      }));
      lines.push("");
      lines.push("## AWAITING_ANSWER - waiting for YOUR answer (nothing further runs until then)");
      lines.push(`Call the native question tool ONCE with exactly this JSON as its "questions" argument, then call fl_orchestrate with op="answer" and runId="${run.runId}". Do not answer for the user and do not pass answers as arguments.`);
      lines.push(JSON.stringify(asked));
      lines.push("The user can also answer by typing a plain message here (free text applies to all open questions). An answer never approves or denies anything paid.");
    }
    const assumptions = (run.answers ?? []).filter((a) => a.source === "assumption");
    if (assumptions.length) {
      lines.push("");
      lines.push("## Assumptions taken without you (not confirmed by the user)");
      for (const a of assumptions) lines.push(`- ${String(a.question).slice(0, 200)} -> ${(a.answer ?? []).join("; ").slice(0, 300)} (${a.via === "recommended" ? "recommended option" : "no option given"})`);
    }
    const reviewed = run.stages.filter((s) => s.independence);
    if (reviewed.length) {
      lines.push("");
      lines.push("## Review independence");
      for (const s of reviewed) lines.push(`- stage ${s.id}: ${s.independence.mode} -> ${s.independence.outcome} (${this._routeName(s.independence.lane)})${s.independence.unverified?.length ? ` - unverified: ${s.independence.unverified.join("; ")}` : ""}`);
    }
    if (run.diagnostics.length) {
      lines.push("");
      lines.push("diagnostics:");
      for (const d of run.diagnostics.slice(0, 12)) lines.push(`  - ${d.slice(0, 300)}`);
    }
    if (run.state === "blocked") {
      lines.push("");
      lines.push("Next: native manual path - use the free agents directly (explore, fl-planner, fl-implementer, fl-reviewer) or re-run /fl-run after the assessment endpoint is available.");
    }
    if (run.state === "cancelled") {
      lines.push("");
      lines.push("Cancelled. Stop was requested for active child sessions. An unconfirmed child keeps the workspace write slot held.");
    }
    return {
      title: `fl run ${run.runId} [${run.state}]`,
      output: lines.join("\n"),
      metadata: { runId: run.runId, state: run.state, ...(run.state === "awaiting_answer" ? { questions: run.questions ?? [] } : {}), strategy: run.strategy, paidDispatches: run.paidDispatches ?? 0, costUsd: run.costUsd ?? 0, costUnknown: run.costUnknown === true },
    };
  }
}

// The handoff text, question/answer rounds and verification-by-plan methods live in their own modules and are installed here.
Object.assign(RunManager.prototype, handoffMethods, questionMethods, verificationMethods, guardMethods, researchMethods);

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function note2(args) {
  return String(args ?? "").trim();
}
