// node --test tests/js/panel.test.mjs
//
// panel.js: taskStatus()/reasonBucket() (the status classifier, including "в черзі" for an unstarted
// task), summaryText(), the i18n tables (every bkt_* key used by REASON_KEYS has a uk and en label),
// and the no-dead-ends rule (every needs-owner status resolves to >=1 action or an explicit no-action
// text - NEEDS_OWNER_ACTIONS/statusActions(), rig-panel-2026-09-27-no-dead-ends).
import test from "node:test";
import assert from "node:assert/strict";
import { loadPanel } from "./load_panel.mjs";

const { DICT, summaryText, taskStatus, reasonBucket, REASON_KEYS, NEEDS_OWNER_ACTIONS, statusActions,
       cardActionsFor, hygieneGroups, HYGIENE_KIND_ORDER } = loadPanel();

test("REASON_KEYS and DICT agree on every bkt_ key, in both languages", () => {
  assert.ok(REASON_KEYS.length > 0);
  for (const lang of ["uk", "en"]) {
    for (const key of REASON_KEYS) {
      const dictKey = "bkt_" + key;
      assert.ok(Object.prototype.hasOwnProperty.call(DICT[lang], dictKey),
        `DICT.${lang} is missing ${dictKey}`);
      assert.notEqual(DICT[lang][dictKey], "", `DICT.${lang}.${dictKey} must not be empty`);
    }
  }
});

test("every bkt_ key present in one language is present in the other too", () => {
  const bktKeys = (obj) => Object.keys(obj).filter((k) => k.startsWith("bkt_")).sort();
  assert.deepEqual(bktKeys(DICT.uk), bktKeys(DICT.en));
});

test("reasonBucket: an unstarted task (no room at all) reads queued", () => {
  // unstarted-task-reads-queued: a task row with no execution_status, no verdict, no merge_ok/why -
  // i.e. a task file with no room yet - must read as "queued", not "without a run" (noRun).
  assert.equal(reasonBucket({ task: "some-task", project: "demo" }), "queued");
});

test("taskStatus: the step limit (fail_kind max_steps) outranks everything, needs the owner", () => {
  const status = taskStatus({ fail_code: "MaxIterationsReached", fail_kind: "max_steps", execution_status: "running" });
  assert.equal(status.key, "maxIter");
  assert.equal(status.needsOwner, true);
});

test("taskStatus: a red/stranded verdict always outranks everything else", () => {
  assert.equal(taskStatus({ verdict: "failed", execution_status: "running" }).key, "red");
  assert.equal(taskStatus({ verdict: "stranded" }).key, "red");
});

test("taskStatus: waiting_for_confirmation is its own bucket, needs the owner", () => {
  const status = taskStatus({ execution_status: "waiting_for_confirmation" });
  assert.equal(status.key, "waitConfirm");
  assert.equal(status.needsOwner, true);
});

test("taskStatus: merge_ok true reads mergeOk regardless of status", () => {
  assert.equal(taskStatus({ execution_status: "finished", merge_ok: true }).key, "mergeOk");
});

test("taskStatus: a changes verdict on a still-running room is the fix loop, not the owner's", () => {
  const status = taskStatus({ execution_status: "running", review_verdict: "changes", auto_fix_rounds: 1 });
  assert.equal(status.key, "fixLoop");
  assert.equal(status.needsOwner, false);
});

test("taskStatus: a changes verdict on a stopped room with rounds left needs the owner (changesNoLoop)", () => {
  const status = taskStatus({ execution_status: "finished", review_verdict: "changes", auto_fix_rounds: 0 });
  assert.equal(status.key, "changesNoLoop");
  assert.equal(status.needsOwner, true);
});

test("taskStatus: a changes verdict stopped after 2 rounds is exhausted, needs the owner", () => {
  const status = taskStatus({ execution_status: "finished", review_verdict: "changes", auto_fix_rounds: 2 });
  assert.equal(status.key, "exhausted");
  assert.equal(status.needsOwner, true);
});

test("taskStatus: a no_verdict review with no reader running needs the owner", () => {
  const status = taskStatus({ execution_status: "finished", review_verdict: "no_verdict" });
  assert.equal(status.key, "noVerdict");
  assert.equal(status.needsOwner, true);
});

test("taskStatus: a no_verdict review already re-reading (review_cid set) is ordinary waiting", () => {
  const status = taskStatus({ execution_status: "finished", review_verdict: "no_verdict",
                              review_cid: "reader-room-1" });
  assert.equal(status.key, "reviewPending");
  assert.equal(status.needsOwner, false);
});

test("taskStatus: merged or gone items read as 'other', not needing the owner", () => {
  assert.equal(taskStatus({ state: "merged" }).key, "other");
  assert.equal(taskStatus({ state: "gone" }).key, "other");
});

test("taskStatus: running/idle with no other signal reads as working, not needing the owner", () => {
  assert.equal(taskStatus({ execution_status: "running" }).key, "working");
  assert.equal(taskStatus({ execution_status: "idle" }).key, "working");
});

test("taskStatus: a shut gate's own code decides red/noRun once nothing else applies, never the words of its sentence", () => {
  const stopped = { execution_status: "finished", merge_ok: false };
  assert.equal(taskStatus({ ...stopped, merge_code: "red", reason: "останній прогін червоний: 3 failed" }).key, "red");
  assert.equal(taskStatus({ ...stopped, merge_code: "no_run", reason: "зеленого прогону не зафіксовано" }).key, "noRun");
  // the code is read off the room object too (`item.room`)
  assert.equal(taskStatus({ ...stopped, room: { merge_code: "red" } }).key, "red");
  // the same sentence in English, or worded the other way ("червона"): no code, no bucket - the words decide nothing
  assert.equal(taskStatus({ ...stopped, reason: "the task check is red: 2 failed" }).key, "reviewPending");
  assert.equal(taskStatus({ ...stopped, reason: "перевірка задачі червона: 2 failed" }).key, "reviewPending");
  // A code that is not red or no_run (needs_review, other ...) is ordinary waiting, as no code at all is.
  assert.equal(taskStatus({ ...stopped, merge_code: "needs_review", reason: "" }).key, "reviewPending");
  assert.equal(taskStatus({ ...stopped, reason: "" }).key, "reviewPending");
});

// rig-panel-2026-09-27-tasks-that-need-a-person: a task room-outcome-audit excluded ("told"/"retried"/
// "replaced", left the file untouched) or whose checklist is fully ticked both need the owner, on
// /tasks and in the review list's "потребує тебе" filter alike - measured, neither showed anywhere
// before this (judge_task()'s own refusal existed only in rig-autodispatch's stdout).
test("taskStatus: a parked task needs the owner, ahead of ordinary reviewPending", () => {
  const status = taskStatus({ execution_status: "finished", owner_hold: { kind: "empty", reason: "two rooms left nothing" } });
  assert.equal(status.key, "ownerPark");
  assert.equal(status.needsOwner, true);
});

test("taskStatus: every box ticked and none left to do wants a verdict, not a room", () => {
  assert.equal(taskStatus({ boxes: 3, todo: 0 }).key, "wantsVerdict");
  assert.equal(taskStatus({ boxes: 3, todo: 0 }).needsOwner, true);
  // A checklist with something still unchecked is not this bucket.
  assert.notEqual(taskStatus({ boxes: 3, todo: 1 }).key, "wantsVerdict");
  // No checklist at all (boxes: 0) is not this bucket either - "a file that never had one".
  assert.notEqual(taskStatus({ boxes: 0, todo: 0 }).key, "wantsVerdict");
});

test("taskStatus: a live mergeOk still outranks an audit hold or a ticked checklist", () => {
  const status = taskStatus({ execution_status: "finished", merge_ok: true,
                              owner_hold: { kind: "empty", reason: "stale note" }, boxes: 3, todo: 0 });
  assert.equal(status.key, "mergeOk");
});

test("summaryText: joins only the buckets that have a nonzero count, in the given order", () => {
  const counts = { red: 2, queued: 1, other: 0 };
  const text = summaryText(counts, ["red", "queued", "other"]);
  assert.equal(text, "2 red · 1 queued");
});

test("summaryText: empty counts produce an empty string", () => {
  assert.equal(summaryText({}, ["red", "queued"]), "");
});

// ---------------------------------------------------------------- no dead ends (task item 13)
test("no dead ends: every REASON_KEYS status resolves to >=1 action or an explicit no-action text", () => {
  const failures = [];
  for (const key of REASON_KEYS) {
    const { actions, noAction } = statusActions(key);
    const hasActions = Array.isArray(actions) && actions.length > 0;
    const hasNoActionText = typeof noAction === "string" && noAction.length > 0;
    if (!hasActions && !hasNoActionText) failures.push(key);
    if (hasActions && hasNoActionText) failures.push(key + " (both an action and a no-action text)");
  }
  assert.deepEqual(failures, []);
});

test("no dead ends: NEEDS_OWNER_ACTIONS covers every status this file marks needsOwner: true", () => {
  // Every fixture below is one representative item per REASON_KEYS bucket, built the same way the
  // taskStatus() tests above build one - if a bucket needs the owner, cardActionsFor() must never
  // hand back zero actions and no explanatory text for it (rig-panel-2026-09-27-no-dead-ends).
  const fixtures = {
    mergeOk: { execution_status: "finished", merge_ok: true },
    ownerPark: { execution_status: "finished", owner_hold: { kind: "empty", reason: "two rooms left nothing" } },
    wantsVerdict: { boxes: 3, todo: 0 },
    exhausted: { execution_status: "finished", review_verdict: "changes", auto_fix_rounds: 2 },
    changesNoLoop: { execution_status: "finished", review_verdict: "changes", auto_fix_rounds: 0 },
    red: { verdict: "failed" },
    noRun: { execution_status: "finished", merge_ok: false, merge_code: "no_run", reason: "зеленого прогону не зафіксовано" },
    noVerdict: { execution_status: "finished", review_verdict: "no_verdict" },
    waitConfirm: { execution_status: "waiting_for_confirmation" },
    maxIter: { fail_code: "MaxIterationsReached", fail_kind: "max_steps" },
  };
  for (const [key, item] of Object.entries(fixtures)) {
    const status = taskStatus(item);
    assert.equal(status.key, key, "fixture for " + key + " actually produced " + status.key);
    assert.equal(status.needsOwner, true, key + " was expected to need the owner");
    const acted = cardActionsFor(item);
    const ok = acted.actions.length > 0 || (typeof acted.noAction === "string" && acted.noAction);
    assert.ok(ok, key + " needs the owner but cardActionsFor() offers neither an action nor a reason: "
      + JSON.stringify(acted));
  }
});

test("no dead ends: a failed preview build always adds a buildfix action, even without a review verdict", () => {
  // The measured dead end this rule fixed: pie-js-15 (902c23b8)'s card said "did not build ... send
  // the defects to the task" and ended "so there is no button" - its verdict was not `changes`, so
  // the ordinary `fix` action was never offered for a broken *build*.
  const item = { execution_status: "finished", merge_ok: false, merge_code: "no_run", reason: "зеленого прогону не зафіксовано" };
  const withoutPreview = cardActionsFor(item);
  const withFailedPreview = cardActionsFor(item, "failed");
  assert.ok(withFailedPreview.actions.includes("buildfix"));
  assert.ok(!withoutPreview.actions.includes("buildfix"));
});

// rig-repo-2026-09-27 (card.hygiene): bridge.py's hygiene_card_publish puts card.hygiene =
// {ok, line, items:[{project, path, kind, what}]} on every room's card - hygieneGroups() is the
// grouping the review page's card renderer uses for its "сміття в гілці" section.
test("hygieneGroups: groups items by kind, in the fixed display order, skipping empty kinds", () => {
  const items = [
    { project: "pie-js", path: "packages/", kind: "mass_delete", what: "42 files" },
    { project: "pie-js", path: "a.png", kind: "junk", what: "ignored" },
    { project: "pie-js", path: "b.png", kind: "junk", what: "ignored too" },
    { project: "pie-js", path: "big.bin", kind: "binary", what: "1.4 MB" },
  ];
  // Array.from(): hygieneGroups()/.map() run inside the vm context that loadPanel() gave panel.js its
  // own realm to run in, so the arrays they return are that realm's Array, not this file's - assert's
  // deepEqual (an alias for deepStrictEqual, via node:assert/strict) treats a cross-realm array as
  // "same structure but not reference-equal" and fails even when the contents match. Array.from(), a
  // host-realm call, rebuilds a plain host array from whatever iterable it is handed.
  const groups = hygieneGroups(items);
  assert.deepEqual(Array.from(groups, g => g.kind), ["junk", "binary", "mass_delete"],
    "order must follow HYGIENE_KIND_ORDER, not first-seen order, and drop kinds with no items");
  assert.equal(groups[0].items.length, 2, "both junk items must land in the same group");
});

test("hygieneGroups: an unknown kind (a future bridge addition) still renders, sorted after the known ones", () => {
  const groups = hygieneGroups([
    { project: "p", path: "x", kind: "root_file", what: "?" },
    { project: "p", path: "y", kind: "future_kind", what: "?" },
  ]);
  assert.deepEqual(Array.from(groups, g => g.kind), ["root_file", "future_kind"]);
});

test("hygieneGroups: no items produces no groups", () => {
  assert.deepEqual(Array.from(hygieneGroups([])), []);
  assert.deepEqual(Array.from(hygieneGroups(undefined)), []);
});

test("HYGIENE_KIND_ORDER names exactly the kinds bridge.py's hygiene_scan_project ever emits", () => {
  assert.deepEqual(Array.from(HYGIENE_KIND_ORDER), ["junk", "binary", "mass_delete", "root_file"]);
});

test("taskStatus: a carried stage or an unmerged green branch is not a park", () => {
  for (const kind of ["carried", "ready_unmerged"]) {
    assert.notEqual(taskStatus({ execution_status: "finished", owner_hold: { kind, reason: "waits" } }).key, "ownerPark");
  }
});
