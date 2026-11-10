/* One script for the four panel pages: the dictionary mechanism, the escapes, the top bar, the theme, the
 * tables, and the two dialogs the browser used to draw.
 *
 * Every page had its own copy of all of this and they had drifted: `esc` escaped quotes on two pages and
 * not on the other two, `num` grouped digits with a space on two and with the locale's separator on the
 * others, and `t()` took substitution variables everywhere except on /providers - where a string with a
 * `{name}` in it would have been printed with the braces.
 *
 * These are deliberately globals, not a namespace: the pages are classic scripts sharing one global scope,
 * so a page must not re-declare any name defined here.
 */

// rig-panel-2026-09-27-no-dead-ends: a Node test importing the pure functions this file exports at
// the bottom (`taskStatus`, `statusActions`, `cardActionsFor`, ...) has to execute the whole file
// top to bottom first, same as a browser would - `require()` does not stop halfway. A handful of
// statements below touch the DOM/storage/URL at load time (a browser always has them; this is not a
// namespace it can opt out of). This is the bare minimum for those to have something to touch, and
// it only exists when there is no `window` at all - never true in an actual browser, so this never
// runs there and changes nothing about how the four pages behave.
if(typeof window === "undefined"){
  const memory = {};
  global.localStorage = {
    getItem: k => (Object.prototype.hasOwnProperty.call(memory, k) ? memory[k] : null),
    setItem: (k, v) => { memory[k] = String(v); },
    removeItem: k => { delete memory[k]; },
  };
  global.location = {hash: "", pathname: "", search: ""};
  global.history = {replaceState(){}};
  global.document = {
    querySelector: () => null, getElementById: () => null, querySelectorAll: () => [],
    documentElement: {}, addEventListener(){}, createElement: () => ({}),
  };
}

const $ = id => document.getElementById(id);

// ---------------------------------------------------------------- settings carried across a hand-over
//
// The plain port (8099) hands a person over to the TLS port (8100) because only a secure origin has
// `crypto.subtle`, and that is a different origin - so a different localStorage. The hand-over page
// collects what it found and puts it in the fragment; this adopts it once.
//
// Absent keys only. A second hand-over must not undo a choice made on this origin, and the fragment is
// cleared whether anything was adopted or not, so a reload is not a second adoption. The fragment never
// reaches the server, so none of this appears in a log.
(function adoptCarriedSettings(){
  const mark = "#carry=";
  if(location.hash.indexOf(mark) !== 0) return;
  let carried = null;
  try { carried = JSON.parse(decodeURIComponent(location.hash.slice(mark.length))); }
  catch(error){ carried = null; }
  if(carried && typeof carried === "object"){
    for(const key in carried){
      try {
        if(localStorage.getItem(key) === null) localStorage.setItem(key, String(carried[key]));
      } catch(error){ /* a full or blocked store is not worth failing the page over */ }
    }
  }
  history.replaceState(null, "", location.pathname + location.search);
})();

// Both kinds of quote: this is interpolated into attributes as often as into text, and the pages write
// attributes with either. The apostrophe is not optional - a registry note reading "somebody else's
// routing" closed a single-quoted `title` early and swallowed the pill after it.
const esc = value => String(value === undefined || value === null ? "" : value)
  .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

// ---------------------------------------------------------------- language
//
// The base dictionary holds only what this file uses. Each page adds its own with addDict() and wins on a
// shared key, so no page's wording changed when its dictionary stopped being its own mechanism.
const DICT = {
  uk: {
    navInbox: "потребує мене", navProjects: "проєкти", navProposed: "пропозиції", navDash: "стенд", navProviders: "провайдери",
    navSettings: "налаштування", navCanvas: "канва", navCode: "код", navLitellm: "шлюз",
    filter: "фільтр", nothingMatched: "нічого не підійшло",
    emptyNothing: "нічого немає — джерело відповіло, але порожнім",
    emptyUnmeasured: "ще не заміряно — інструмент тут ще нічого не писав",
    emptyStale: "джерело застаріле", staleAge: "оновлено {n} тому",
    chipMore: "ще {n}",
    // The gateway measures four states and writes them to providers-state.json. Both pages that show a
    // provider's status read them from here, because they used to disagree: /dash called `cerebras` and
    // `llm7` "працює" while /providers called them "помилка", and `lmstudio` "не додано" against
    // "чекає" - four of the forty-nine on the morning this was measured.
    state_working: "працює", state_failing: "помилка", state_waiting: "чекає",
    state_not_added: "не додано", state_needs: "потребує тебе", state_gaveup: "не працює",
    state_added_off: "додано, вимкнено", state_unused: "не використовується",
    tags: "мітки", access: "доступ", clearChips: "зняти",
    cancel: "скасувати", ok: "далі", confirmTitle: "Підтвердь",
    none: "—", noData: "даних немає",
    uSec: " с", uMin: " хв", uHour: " год", uDay: " дн",
    // rig-panel-2026-09-27 follow-up: the states `reasonBucket()` sorts every card, task row
    // and room row into - short on purpose, this is a collapsed group's own one-line summary.
    bkt_noRun: "без прогону", bkt_queued: "в черзі", bkt_other: "інше",
    // rig-panel-confirm: an eighth bucket - a room paused on a decision was Telegram-only before this
    // and did not even have a place in a collapsed group's own summary (measured on 61d5eee1,
    // components/pie-js, 2026-09-27). Shared here, not per-page, because the review list's item, its
    // card and the /dash room row all offer the same two buttons and must ask the same way.
    bkt_waitConfirm: "чекає дозволу",
    roomConfirmYes: "дозволити", roomConfirmNo: "відхилити",
    roomAskConfirmYes: "Дозволити кімнаті {cid} виконати цю дію?",
    roomAskConfirmReject: "Відхилити цю дію в кімнаті {cid}?",
    roomAskConfirmNo: "Причина відмови (не обов'язково):",
    roomConfirmRisk: "ризик",
    // rig-panel-2026-09-27-each-task-says-who-acts-next: "живе" told the owner only that a branch
    // existed, not who had to act - "pie-js shows 'живе', but when you open it there are 'дефекти'".
    // One primary status per task now, always one of these twelve, in the same words everywhere a
    // task is listed (the review list's card, the tasks tree's row, /dash's room row, and every
    // collapsed group's own summary) - `taskStatus()` below is the one place that decides which.
    // Four read as ordinary progress, nobody has to act:
    bkt_working: "працює", bkt_reviewPending: "чекає рев'ю", bkt_fixLoop: "правки повернуто в кімнату",
    roundOf: "коло {n}/2",
    // Eight put the ball back in the owner's court - sorted to the top, drawn in the accent colour:
    bkt_mergeOk: "можна зливати", bkt_exhausted: "рев'ю не прийняло після 2 кіл",
    bkt_changesNoLoop: "рев'ю просить правки", bkt_red: "червоний прогін",
    bkt_noVerdict: "рев'ю без вердикту", bkt_maxIter: "вичерпані кроки",
    // rig-panel-2026-09-27-tasks-that-need-a-person: two more that put the ball in the owner's court -
    // room-outcome-audit's own two refusals (rig-autodispatch's judge_task()), read the same way here.
    bkt_ownerPark: "задача чекає тебе: rig зупинився і сказав чому",
    bkt_wantsVerdict: "усі пункти позначені - чекає вердикту",
    // The review list's own filter chips. Whose move it is lives on /inbox, not here.
    filt_open: "відкриті", filt_noBranch: "без гілки",
    filt_merged: "злито", filt_all: "усі",
  },
  en: {
    navInbox: "needs me", navProjects: "projects", navProposed: "proposals", navDash: "dashboard", navProviders: "providers",
    navSettings: "settings", navCanvas: "canvas", navCode: "code", navLitellm: "gateway",
    filter: "filter", nothingMatched: "nothing matched",
    emptyNothing: "nothing to show - the source answered, with nothing in it",
    emptyUnmeasured: "not measured yet - nothing has been written here",
    emptyStale: "the source is stale", staleAge: "read {n} ago",
    chipMore: "{n} more",
    state_working: "in use", state_failing: "failing", state_waiting: "waiting",
    state_not_added: "not added", state_needs: "needs you", state_gaveup: "not working",
    state_added_off: "added, switched off", state_unused: "not in use",
    tags: "tags", access: "access", clearChips: "clear",
    cancel: "cancel", ok: "go ahead", confirmTitle: "Confirm",
    none: "—", noData: "no data",
    uSec: " s", uMin: " min", uHour: " h", uDay: " d",
    bkt_noRun: "no run", bkt_queued: "queued", bkt_other: "other",
    bkt_waitConfirm: "needs a decision",
    roomConfirmYes: "allow", roomConfirmNo: "refuse",
    roomAskConfirmYes: "Allow room {cid} to do this?",
    roomAskConfirmReject: "Refuse this action in room {cid}?",
    roomAskConfirmNo: "Reason for refusing (optional):",
    roomConfirmRisk: "risk",
    bkt_working: "running", bkt_reviewPending: "waiting on review", bkt_fixLoop: "findings sent back to the room",
    roundOf: "round {n}/2",
    bkt_mergeOk: "ready to merge", bkt_exhausted: "review did not accept after 2 rounds",
    bkt_changesNoLoop: "review asked for changes", bkt_red: "red run",
    bkt_noVerdict: "review gave no verdict", bkt_maxIter: "ran out of steps",
    bkt_ownerPark: "the task waits for you: the rig stopped and said why",
    bkt_wantsVerdict: "every box is ticked - it wants a verdict",
    filt_open: "open", filt_noBranch: "no branch",
    filt_merged: "merged", filt_all: "all",
  },
};

// ---------------------------------------------------------------- project/task grouping
//
// rig-panel-2026-09-27: one grouping and tree helper, used everywhere this panel lists tasks or rooms
// (the review list, the tasks tree page, the /dash rooms table and its cost-per-task) so they read the
// same relation the same way and cannot drift apart the way three separate hand-rolled groupings did.
// Every row needs only `project`, and - when it names a real task file - `task`/`parent_task`; a task
// with a stated or an id-suffix-inferred `parent_task` nests under that task instead of sitting loose
// under the project.
// `opts.isCurrent(row)` - when the caller has a notion of "the item open right now" (the review
// list's picked card, say) - marks the group holding it, so a collapsed-by-default group never hides
// the very thing a person just clicked into.
function groupByProject(rows, opts){
  opts = opts || {};
  const byTask = {};
  rows.forEach(r => { if(r.task) byTask[r.task] = r; });
  const projects = {};
  rows.forEach(r => { const p = r.project || (r.projects || [])[0] || "?"; (projects[p] = projects[p] || []).push(r); });
  const names = Object.keys(projects).sort();
  return names.map(proj => {
    const items = projects[proj];
    const nested = r => !!(r.task && r.parent_task && byTask[r.parent_task] && byTask[r.parent_task] !== r);
    // rig-panel-2026-09-27 follow-up: two rows can name the *same* task - a retry after an abandon, a
    // re-drive - and used to sit as unrelated top-level rows wherever this function's caller had no
    // room-level nesting of its own (measured on /dash: pie-js-15's two rooms, 902c23b8 and 0c6429f5,
    // as flat siblings in a 13-row table). The first such row in this project's own order (already
    // newest-first wherever recency matters) stays the task's row; the rest fold under it as
    // `siblings`, the same way a stated `parent_task` folds a subtask - a caller that does not render
    // `siblings` loses nothing it rendered before (subtasks and top-level rows are unaffected), a
    // caller that does (the /dash rooms table) stops hiding them.
    const primary = {};
    items.forEach(r => { if(r.task && !primary[r.task]) primary[r.task] = r; });
    const isPrimary = r => !r.task || primary[r.task] === r;
    const top = items.filter(r => !nested(r) && isPrimary(r));
    return {project: proj, onlyGroup: names.length <= 1,
      hasCurrent: opts.isCurrent ? items.some(opts.isCurrent) : false,
      items: top.map(r => ({item: r,
        subtasks: items.filter(x => nested(x) && x.parent_task === r.task),
        siblings: r.task ? items.filter(x => x !== r && x.task === r.task && !nested(x)) : []}))};
  });
}

// ---------------------------------------------------------------- group open/closed, remembered per page
//
// Owner feedback, 2026-09-27: every list built on groupByProject() opened every project at once - a
// fleet of a dozen projects put a dozen open folds between a person and the one they came for. One
// rule now, for all of them: closed by default; a group still opens itself when it is the only one
// (nothing to collapse against) or when it holds the item this page currently has open (a collapsed
// default must never hide the thing just clicked); otherwise a page remembers, per project and per
// page (the review list and /tasks group the same projects but a person may want them open on one
// and not the other), whatever was last chosen.
function groupOpen(page, g){
  if(g.onlyGroup || g.hasCurrent) return true;
  return localStorage.getItem("grpOpen:" + page + ":" + g.project) === "1";
}
function groupToggled(page, project, open){
  localStorage.setItem("grpOpen:" + page + ":" + project, open ? "1" : "0");
}

// ---------------------------------------------------------------- room card: branch hygiene
//
// rig-bridge-2026-09-27 ("a-branch-carries-junk-and-nobody-checks"): bridge.py's hygiene_card_publish
// puts `card.hygiene = {ok, line, items:[{project, path, kind, what}]}` on every room's card
// (`/api/card`). The review page's card renderer (review-server's own inline script) groups those
// items by kind for its "сміття в гілці" section - the grouping and the fixed display order live here,
// shared, rather than duplicated inline, so a node test can prove the order and the counts without a
// browser. Kinds not in the fixed order (none exist today; a future bridge kind falls back here rather
// than vanishing) sort after it, alphabetically.
const HYGIENE_KIND_ORDER = ["secret", "junk", "binary", "mass_delete", "root_file"];
function hygieneGroups(items){
  const byKind = {};
  (items || []).forEach(it => {
    const k = (it && it.kind) || "?";
    (byKind[k] = byKind[k] || []).push(it);
  });
  const rest = Object.keys(byKind).filter(k => HYGIENE_KIND_ORDER.indexOf(k) < 0).sort();
  return HYGIENE_KIND_ORDER.concat(rest)
    .filter(k => byKind[k] && byKind[k].length)
    .map(k => ({kind: k, items: byKind[k]}));
}
// A collapsed group still has to say why it might be worth opening. `bucketOf(item)` sorts one item
// into a bucket name (or "" to leave it uncounted); `order` is the display order and doubles as the
// set of bucket names `summaryText` will ever print, in the caller's own words - this file has no
// vocabulary of its own for "red" or "waiting", only the counting and the joining.
function bucketCounts(items, bucketOf){
  const counts = {};
  items.forEach(item => { const b = bucketOf(item); if(b) counts[b] = (counts[b] || 0) + 1; });
  return counts;
}
function summaryText(counts, order){
  return order.filter(name => counts[name]).map(name => counts[name] + " " + name).join(" · ");
}
// rig-panel-2026-09-27-each-task-says-who-acts-next: the owner's complaint measured against the review
// list, 2026-09-27 - "pie-js shows 'живе', but when you open it there are 'дефекти'... can this be
// merged, or is it still working?". "живе" said only that a branch existed and was not merged; nothing
// on the list said *who acts next*, so every card had to be opened to find out. `taskStatus(item)`
// reads the same merge_allowed()/room_verdict() taxonomy already behind every card's, task row's and
// room row's own reason line (`reason_of()`/`taskReason()`/`verdict_why` server-side), plus the fields
// the review-to-fix loop added (`auto_fix_rounds`, `review_verdict`, `review_cid`, `fail_code`), and
// sorts a task into exactly one of twelve statuses - the same twelve everywhere a task is listed, never
// a second, page-local vocabulary. `needsOwner` is what separates "just watch" from "the owner has to
// press something" - the review list's filter chips, the sort within a group, and the accent colour on
// the card all read this one flag, never their own guess at it.
//
// Priority, high to low: a room out of steps, or one the canvas gave up on outright, outranks
// everything - `fail_code`/the lifecycle verdict are read first, the same way /dash's own BROKEN check
// goes first. `waiting_for_confirmation` is checked next - nothing moves on that room until the owner
// answers. Then the two green facts (`merge_ok`, a `changes` verdict already back in the room's hands)
// - a room that is actively working (running/idle) never reads as needing the owner, whatever its last
// verdict was, because the fix loop already put the ball back in the room's court; only once a
// `changes` verdict sits on a room that has *stopped* moving does it become the owner's again, and
// `auto_fix_rounds` says whether that is because the loop never got to it (still bounded rounds left)
// or because it tried twice and gave up (`exhausted`). Only once none of that applies does a shut
// gate's own `merge_code` decide red-run/no-run, and a room the loop cannot see (no verdict at
// all yet, or one that answered nothing) reads as ordinary waiting rather than a demand.
function taskStatus(item){
  const room = item.room || {};
  // `fail_kind` is `scrub.fail_kind` of the room's end, the one code table (`max_steps`: its own step limit, whatever the canvas named it)
  if((item.fail_kind || room.fail_kind || "") === "max_steps") return {key: "maxIter", needsOwner: true, rounds: 0};
  const verdict = item.verdict_enum || room.verdict || item.verdict || "";
  if(verdict === "failed" || verdict === "stranded") return {key: "red", needsOwner: true, rounds: 0};
  const status = String(item.execution_status || room.status || "").toLowerCase();
  // rig-panel-confirm: a room paused on a decision is neither "running" (nothing progresses until
  // answered) nor any of the states below it - it needs its own bucket, checked ahead of everything
  // else that follows so `waiting_for_confirmation` never reads as ordinary activity.
  if(verdict === "confirm" || status === "waiting_for_confirmation")
    return {key: "waitConfirm", needsOwner: true, rounds: 0};
  const mergeOk = item.merge_ok !== undefined ? item.merge_ok : room.merge_ok;
  if(mergeOk) return {key: "mergeOk", needsOwner: true, rounds: 0};
  // rig-panel-2026-09-27-tasks-that-need-a-person: two of judge_task()'s own refusals (rig-
  // autodispatch) held a task out of the dispatch pool forever and showed nowhere a person would see
  // it needed one - room-outcome-audit already marked it `told`/`retried`/`replaced` and nobody has
  // cleared the park (`item.owner_hold`: `{kind, reason}` of `parked.owner_hold_detail`, set server-side), or every box in its
  // own checklist is ticked (`item.boxes`/`item.todo`, the plain counts both `/api/dash/tasks` rows and
  // `/api/tasks` cards now carry). Checked ahead of the ordinary "running"/"queued"/"reviewPending"
  // reads below, the same priority level as `mergeOk`, so a task room-outcome-audit gave up on reads
  // as needing the owner wherever this classifier is used, not only in the scheduler's own stdout.
  if(item.owner_hold && item.owner_hold.kind && !["carried", "ready_unmerged", "held"].includes(item.owner_hold.kind)) return {key: "ownerPark", needsOwner: true, rounds: 0};
  if(item.boxes && !item.todo) return {key: "wantsVerdict", needsOwner: true, rounds: 0};
  const running = status === "running" || status === "idle" || verdict === "alive" || verdict === "retrying";
  const reviewVerdict = item.review_verdict || room.review_verdict || "";
  const rounds = Number(item.auto_fix_rounds || room.auto_fix_rounds || 0) || 0;
  // the-review-to-fix-loop-runs-by-itself: a `changes` verdict on a room that is still (or again)
  // running is the loop's own doing, manual or automatic alike (c19f5a55/pie-js-12: the operator sent
  // the findings back by hand, no round counted, and the room reads exactly the way an automatic round
  // does) - "правки повернуто в кімнату" names that, with "· коло N/2" only once a round is on record.
  if(reviewVerdict === "changes"){
    if(running) return {key: "fixLoop", needsOwner: false, rounds: rounds};
    if(rounds >= 2) return {key: "exhausted", needsOwner: true, rounds: rounds};
    return {key: "changesNoLoop", needsOwner: true, rounds: rounds};
  }
  if(reviewVerdict === "no_verdict"){
    const reviewCid = item.review_cid || room.review_cid || "";
    // a-no-verdict-review-sends-no-card: a reviewer that said nothing is followed by one more on the
    // same head before this becomes the owner's problem - `review_cid` set means that reader is
    // already running, same as "чекає рев'ю" below.
    if(!reviewCid && !running) return {key: "noVerdict", needsOwner: true, rounds: rounds};
    return {key: "reviewPending", needsOwner: false, rounds: rounds};
  }
  if(item.state === "merged" || item.state === "gone" || verdict === "merged")
    return {key: "other", needsOwner: false, rounds: 0};
  if(running) return {key: "working", needsOwner: false, rounds: rounds};
  const started = item.state !== undefined || !!verdict || !!room.status || !!room.merge_ok ||
    !!room.merge_why || item.merge_ok !== undefined || !!item.execution_status;
  // unstarted-task-reads-queued: a task with no room yet is waiting in the queue, not "without a run".
  if(!started) return {key: "queued", needsOwner: false, rounds: 0};
  // The gate's own code (`rigcore.common.mergecode`, published beside `merge_why`), never a word of its sentence: the sentence is in
  // the language in effect and was worded two ways for one fact ("червоний" / "червона"), so a red check read as waiting for a review.
  const gateCode = String(item.merge_code || room.merge_code || "");
  if(gateCode === "red") return {key: "red", needsOwner: true, rounds: rounds};
  if(gateCode === "no_run") return {key: "noRun", needsOwner: true, rounds: rounds};
  // Stopped, with no verdict of any kind on record yet: a reviewer is either already reading it or has
  // not started - either way this is ordinary waiting, not a demand ("чекає рев'ю").
  return {key: "reviewPending", needsOwner: false, rounds: rounds};
}
// Backward-compatible bucket-name reader: everything that only needs the key (the group summaries
// below) can keep calling this; `taskStatus(item)` above is the one place that decides it, and
// anything that also needs `needsOwner` (the review list's filter chips and its own sort) calls that
// directly instead of re-deriving the flag from the key.
function reasonBucket(item){
  return taskStatus(item).key;
}
// Needs-owner statuses first (so a collapsed group's own summary reads the same "who acts next" order
// the review list's cards are sorted in), then the four ordinary-progress ones, then the catch-all.
const REASON_KEYS = ["mergeOk", "ownerPark", "wantsVerdict", "exhausted", "changesNoLoop", "red", "noRun",
                     "noVerdict", "waitConfirm", "maxIter", "working", "reviewPending", "fixLoop",
                     "queued", "other"];
function reasonSummary(items){
  return summaryText(bucketCounts(items, it => t("bkt_" + reasonBucket(it))),
    REASON_KEYS.map(k => t("bkt_" + k)));
}

// rig-panel-2026-09-27-no-dead-ends (owner rule, same day as the classifier above): a card must
// never explain a problem with no button beside it, or say plainly that nothing is needed - never
// neither. Measured: pie-js-15 (902c23b8)'s card read "did not build ... send the defects to the
// task" and ended "so there is no button" - the room's verdict was not `changes`, so the ordinary
// `fix` action was never offered for a broken *build*, only for a review's own findings.
//
// `NEEDS_OWNER_ACTIONS` is the single source of truth for what a needs-the-owner status offers; a
// status not listed here (the four ordinary-progress ones, plus `other`) needs none - its own bkt_*
// text, shown in the neutral colour, already says so in the panel's own words, the same way the
// owner's example ("працює само") does. `statusActions(key)` reads this table; a test can walk
// `REASON_KEYS` and assert every one of them resolves to a non-empty `actions` array or a `noAction`
// string, never neither - that is the whole of the rule, checkable without a DOM.
const NEEDS_OWNER_ACTIONS = {
  mergeOk: ["merge"],
  // rig-panel-2026-09-27-tasks-that-need-a-person: "скинути позначку, спробувати ще раз" is the same
  // thing a room's own "run"/"continue" action already does (clear_audit_mark(), review-server) -
  // offered here too because an audit-held task's own room may already be gone; "закрити як зроблене"
  // and "відкрити файл задачі" apply to both new statuses alike.
  ownerPark: ["clear_retry", "close_done", "open_file"],
  wantsVerdict: ["close_done", "open_file"],
  exhausted: ["fix", "overrule", "park"],
  changesNoLoop: ["fix"],
  red: ["fix", "overrule"],
  noRun: ["overrule", "park"],
  noVerdict: ["reviewer", "overrule"],
  waitConfirm: ["confirm_yes", "confirm_no"],
  maxIter: ["continue", "requeue", "abandon"],
};
function statusActions(key){
  const acts = NEEDS_OWNER_ACTIONS[key];
  return acts ? {actions: acts.slice(), noAction: null} : {actions: [], noAction: "bkt_" + key};
}
// The one overlay `taskStatus()`'s own bucket cannot see: a preview can fail independently of
// whatever the review verdict is (pie-js-15 above was "чекає рев'ю" - an otherwise ordinary-progress
// status - with a broken build sitting right underneath it). `previewState` is `item.preview &&
// item.preview.state`, wherever a caller has that field; passing nothing is exactly the "no preview
// tracked" case and changes nothing. This is what a card, a list item or a room row calls - never
// `statusActions()` alone - so the "no dead end" guarantee holds for what is actually shown, not
// only for the classifier's own bucket.
function cardActionsFor(item, previewState){
  const status = taskStatus(item);
  const base = statusActions(status.key);
  const actions = base.actions.slice();
  if(previewState === "failed" && actions.indexOf("buildfix") < 0) actions.push("buildfix");
  return {key: status.key, needsOwner: status.needsOwner, actions: actions,
         noAction: actions.length ? null : base.noAction};
}
// Wires every rendered `<details class=grp data-proj=...>` under `root` to remember its own open/
// closed state the moment a person toggles it by hand - for `page`, unless the element itself carries
// a `data-page` (one root can hold two different groupings that must not share one memory, like
// /dash's rooms-by-project and cost-per-task, both `.grp` under the same `#rooms`).
function wireGroupToggles(root, page){
  root.querySelectorAll("details.grp[data-proj]").forEach(el => {
    el.addEventListener("toggle", () => groupToggled(el.dataset.page || page, el.dataset.proj, el.open));
  });
}

function addDict(extra){
  for(const code in extra){
    DICT[code] = DICT[code] || {};
    for(const key in extra[code]) DICT[code][key] = extra[code][key];
  }
}

// The words of the shared redesign: the nine states (rigcore.panel.states), the theme switch, the phone bar.
addDict({
  uk: {
    st_queued: "в черзі", st_waiting: "чекає", st_working: "працює", st_reviewing: "на рев'ю",
    st_mergeable: "можна зливати", st_merged: "злито", st_needs: "потребує мене", st_gaveup: "rig здався",
    st_paused: "пауза", st_deciding: "виконую рішення",
    navNow: "зараз", barNow: "Зараз", barInbox: "Потребує мене", barProjects: "Проєкти", barMore: "ще",
    undoSent: "Надіслано", undo: "скасувати ({n} с)", undone: "Скасовано: нічого не надіслано.",
    off_later: "з'явиться в наступному етапі", off_no_room: "кімнати немає", off_room_busy: "кімната зараз працює",
    off_no_task: "немає файлу задачі", off_no_tree: "робочої теки кімнати вже немає", off_room_over: "картку кімнати закрито",
    off_held: "задачу тримають", off_working: "над задачею зараз працює кімната",
    err_auth: "Ключ не прийнято (помилка автентифікації).", err_quota: "Квоту провайдера вичерпано.",
    err_rate_limit: "Провайдер обмежив частоту запитів.", err_timeout: "Провайдер не відповів вчасно.",
    err_bad_request: "Провайдер відхилив запит як некоректний.", err_provider_down: "Провайдер недоступний.",
    err_max_steps: "Кімната вичерпала свій ліміт кроків.",
    err_model: "Шлюз не знає моделі, яку просила кімната: це збій rig, не задачі.",
    err_other: "Кімната завершилась помилкою.", err_raw: "текст помилки",
    themeSystem: "як у системі", themeLight: "світла", themeDark: "темна", themeLabel: "тема",
  },
  en: {
    st_queued: "queued", st_waiting: "waiting", st_working: "working", st_reviewing: "in review",
    st_mergeable: "can merge", st_merged: "merged", st_needs: "needs me", st_gaveup: "rig gave up",
    st_paused: "paused", st_deciding: "carrying out your decision",
    navNow: "now", barNow: "Now", barInbox: "Needs me", barProjects: "Projects", barMore: "more",
    undoSent: "Sent", undo: "undo ({n} s)", undone: "Undone: nothing was sent.",
    off_later: "arrives in a later step", off_no_room: "there is no room", off_room_busy: "the room is working now",
    off_no_task: "there is no task file", off_no_tree: "the room's working directory is gone", off_room_over: "the room's card is closed",
    off_held: "the task is held", off_working: "a room is working on this task",
    err_auth: "The key was not accepted (authentication error).", err_quota: "The provider's quota is spent.",
    err_rate_limit: "The provider limited the request rate.", err_timeout: "The provider did not answer in time.",
    err_bad_request: "The provider rejected the request as malformed.", err_provider_down: "The provider is down.",
    err_max_steps: "The room used up its step limit.",
    err_model: "The gateway does not know the model the room asked for: a rig fault, not the task's.",
    err_other: "The room ended in an error.", err_raw: "the error text",
    themeSystem: "follow the system", themeLight: "light", themeDark: "dark", themeLabel: "theme",
  },
});

// ---------------------------------------------------------------- where a default comes from
//
// Three terms, in order: this browser's own choice, then the host's default, then the factory
// setting. The middle one was missing - `applyAppearance()` read localStorage and fell back to the
// literals `dark`, `comfortable` and 60, and `lang` fell back to `uk`, so
// /var/lib/review-server/settings.json held an appearance default that no fresh browser ever read.
// The defaults arrive in the document (`page_body` writes them in), not from a fetch, so the first
// paint is already right.
const LOCAL_PREFIX = "dash.";
const FACTORY = {theme: "system", density: "comfortable", refresh: 60, lang: "uk"};
const PANEL_DEFAULTS = (() => {
  const meta = document.querySelector("meta[name=panel-defaults]");
  try {
    return JSON.parse((meta && meta.content) || "{}") || {};
  } catch(error){
    return {};                                       // a broken default is not worth a broken page
  }
})();

// Not called `mine`: two functions on the providers page declare a local `const mine`, and a helper
// this file's own functions rely on must not be shadowable by a page that never calls it.
function setting(key){
  const stored = localStorage.getItem(LOCAL_PREFIX + key);
  if(stored !== null && stored !== "") return stored;
  const said = PANEL_DEFAULTS[key];
  return (said === undefined || said === null || said === "") ? FACTORY[key] : said;
}

// The language switch keeps its own key, which predates the prefix and is carried across the
// hand-over to the https origin under that name.
let lang = localStorage.getItem("reviewLang") || PANEL_DEFAULTS.lang || FACTORY.lang;

const t = (key, vars) => {
  let out = (DICT[lang] && DICT[lang][key] !== undefined) ? DICT[lang][key] : DICT.uk[key];
  if(out === undefined) return key;
  if(vars) for(const name in vars) out = String(out).split("{" + name + "}").join(vars[name]);
  // `{n|one|few|many}`: the Ukrainian form for the number n (1, 21 | 2-4, 22-24 | 0, 5-20, 25-30 ...). English words carry no such mark.
  return vars ? String(out).replace(/\{(\w+)\|([^|}]*)\|([^|}]*)\|([^}]*)\}/g, (all, name, one, few, many) => {
    const n = Math.abs(Number(vars[name])), m10 = n % 10, m100 = n % 100;
    return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14) ? few : many;
  }) : out;
};

const locale = () => (lang === "uk" ? "uk-UA" : "en-GB");

// The owner's time zone: an IANA name the server resolved once (`RIG_TZ`, else the host's own, `panel_defaults()["tz"]`), written into
// the document with the other defaults. Every clock time and every calendar day on a page is read in it - not in the browser's own zone
// (a laptop abroad would show another clock than the Telegram messages) and never in a fixed offset (Kyiv's moves on 2026-10-25).
// A name this browser does not know is dropped, which leaves the browser's own zone rather than a broken page.
const TZ = (() => {
  const name = PANEL_DEFAULTS.tz || "";
  try {
    return name && new Intl.DateTimeFormat("en", {timeZone: name}) ? name : undefined;
  } catch(error){
    return undefined;
  }
})();
// A moment (a Date, epoch milliseconds or an ISO string) formatted by `opts` in the owner's zone, in the page's language.
// "" for a value that is not a moment (Intl throws on one, where `toLocaleString` printed "Invalid Date").
const fmtAt = (when, opts) => {
  const moment = new Date(when);
  return isNaN(moment) ? "" : new Intl.DateTimeFormat(locale(), Object.assign({timeZone: TZ}, opts)).format(moment);
};
// The owner's calendar day of a moment, `YYYY-MM-DD` (en-CA writes dates that way): what "today" and "yesterday" mean to him.
const ownerDay = when => {
  const moment = new Date(when);
  return isNaN(moment) ? "" : new Intl.DateTimeFormat("en-CA", {timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit"}).format(moment);
};
const TIME_HM = {hour: "2-digit", minute: "2-digit", hourCycle: "h23"};
const TIME_HMS = {hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"};
const DATE_TIME = {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23"};
const DATE_TIME_FULL = {year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"};

// A number, or the thing that was passed if it is not one: the two pages that used a regex on the string
// printed "NaN" for anything unparseable, and the one that used toLocaleString printed it too.
const num = value => {
  if(value === undefined || value === null) return "—";
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed.toLocaleString(locale()) : String(value);
};
// Epoch seconds as "dd.mm HH:MM UTC" (the time only when it is under a day away): every reset and release on a page is in UTC.
const utcWhen = epoch => {
  const d = new Date(epoch * 1000), p = n => String(n).padStart(2, "0");
  const time = p(d.getUTCHours()) + ":" + p(d.getUTCMinutes()) + " UTC";
  return epoch * 1000 - Date.now() < 86400000 && epoch * 1000 > Date.now() - 1000
    ? time : p(d.getUTCDate()) + "." + p(d.getUTCMonth() + 1) + " " + time;
};
const mtok = value => (value ? (value / 1e6).toFixed(1) + "M" : "—");
const at = stamp => (stamp && fmtAt(stamp, TIME_HM)) || "—";
// The one duration format of the panel (ages, waits, returns): seconds while short, minutes, hours, and from a day on
// days and hours - "589.8 h" said nothing until it was divided by 24 (owner, 2026-10-07).
const span = seconds => {
  if(seconds === undefined || seconds === null || !Number.isFinite(Number(seconds))) return "—";
  seconds = Math.max(0, Math.round(Number(seconds)));
  if(seconds < 90) return seconds + t("uSec");
  if(seconds < 5400) return Math.round(seconds / 60) + t("uMin");
  if(seconds < 86400) return (seconds / 3600).toFixed(1) + t("uHour");
  const total = Math.round(seconds / 3600), days = Math.floor(total / 24), hours = total % 24;
  return days + t("uDay") + (hours ? " " + hours + t("uHour") : "");
};

// A sign-in that ended while the page was open (a device signed out, a password set elsewhere): the server answers 401 with code
// "login" and the page goes to /login, coming back here afterwards. A 401 with another code (a wrong password) is an answer.
async function signedOut(answer){
  if(answer.status !== 401) return false;
  const said = await answer.clone().json().catch(() => ({}));
  if(said.code !== "login") return false;
  location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search);
  return true;
}
// A failed answer's body is read and thrown away before the page gives up on it. Every API answer is `Cache-Control: no-store` now, and
// Chromium holds a no-store response open until somebody reads its body: a `get()` that threw on a 500 without reading it left that request
// "in flight" for good, so a page whose one call failed (the models table with no gateway) never reached network idle - and a test, a
// monitor or a browser's own "page loaded" signal waits for it.
const drain = answer => (typeof answer.text === "function" ? answer.text().catch(() => "") : Promise.resolve(""));
async function get(url){
  const answer = await fetch(url);
  if(!answer.ok){
    await signedOut(answer);
    await drain(answer);
    throw new Error(answer.status + " " + url);
  }
  return answer.json();
}
// The token the page was served with. An audit measured what its absence cost: every write was a CORS
// simple request, so any page the operator visited could drive `remove` for all 49 providers. The header
// is the other half - a cross-origin page cannot set one without a preflight this server never answers.
const PANEL_TOKEN = (document.querySelector("meta[name=panel-token]") || {content: ""}).content;
const post = (url, body) => fetch(url, {
  method: "POST",
  headers: {"Content-Type": "application/json", "X-Panel-Token": PANEL_TOKEN},
  body: JSON.stringify(body),
  keepalive: true,                  // a write begun as the page goes away still arrives
}).then(async answer => { await signedOut(answer); return answer.json(); });

// ---------------------------------------------------------------- appearance
//
// The keys are the ones the settings page writes: `dash.theme` and `dash.density` in localStorage. Three
// pages carried a copy of this function and the fourth had none, which is how the review page stayed dark
// after the theme setting shipped.
// LOCAL_PREFIX, FACTORY, PANEL_DEFAULTS and setting() are defined above, because `lang`
// needs them at the top of this file.

function applyAppearance(){
  const theme = setting("theme");
  const dark = theme === "dark" || (theme === "system" && window.matchMedia &&
    window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.dataset.themePref = theme;
  document.documentElement.dataset.density = setting("density");
}

// The theme switch. The first tap pins the look already on screen (a dark room never flashes light), the second
// flips it, the third gives the choice back to the system. `setting("theme")` is the stored choice.
const systemDark = () => !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
function nextTheme(pref, dark){
  const pinned = dark ? "dark" : "light", other = dark ? "light" : "dark";
  if(pref === pinned) return other;
  if(pref === other) return "system";
  return pinned;
}
function cycleTheme(){
  localStorage.setItem(LOCAL_PREFIX + "theme", nextTheme(setting("theme"), systemDark()));
  applyAppearance();
  drawTopbar();
}
const themeWord = () => t("theme" + setting("theme").replace(/^./, c => c.toUpperCase()));
let watchingSystem = false;
function watchSystemTheme(){
  if(watchingSystem || !window.matchMedia) return;
  watchingSystem = true;
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if(setting("theme") === "system") applyAppearance();
  });
}

function refreshSeconds(){
  const value = Number(setting("refresh"));
  return Number.isFinite(value) ? value : FACTORY.refresh;
}

// ---------------------------------------------------------------- folds that survive a redraw
//
// Now, inbox, projects and task rebuild their lists with innerHTML every 15-20 s, and a rebuilt <details> is
// closed again. Measured on / at 390 wide: 18 details opened by hand, 3 still there 25 s later - to the owner
// the fold "cannot be opened", because whatever was read in it vanished while reading. `keepFolds(draw)` notes
// which folds are open, runs the page's draw, and opens the same ones again. A fold is told apart by the card or
// section holding it, its class and its summary's words with the digits blanked (a count changes between draws),
// plus its place among folds of the same name. It only ever opens, never closes: what a page opens by default
// stays its own business.
function keepFolds(draw){
  const keyOf = (d, seen) => {
    const host = d.parentElement && d.parentElement.closest("[data-id],[data-o],[id]");
    const sum = d.querySelector(":scope>summary");
    const key = (host ? host.dataset.id || host.dataset.o || host.id : "") + "|" + d.className + "|" +
      (sum ? sum.textContent.replace(/\d+/g, "#").trim().slice(0, 60) : "");
    seen[key] = (seen[key] || 0) + 1;
    return key + "#" + seen[key];
  };
  const opened = new Set(), before = {};
  document.querySelectorAll("details").forEach(d => { const k = keyOf(d, before); if(d.open) opened.add(k); });
  const result = draw();
  const after = {};
  document.querySelectorAll("details").forEach(d => { if(opened.has(keyOf(d, after))) d.open = true; });
  return result;
}

// ---------------------------------------------------------------- the top bar
//
// Rendered rather than written out four times: the settings and providers pages were missing the two
// outside links, and every page had its own copy of which tab was current.
// rig-panel-70: the one gate, read out of the `panel-defaults` meta this document already carries.
// An absent field means "on", so a page served by a server that predates the gate is unchanged.
const ROOMS_ON = PANEL_DEFAULTS.rooms !== false;

// What the top bar drops when the rooms half is not configured here: the review page, which is one
// room's diff and nothing else, and the link out to the canvas's own UI. The three gateway-facing
// entries and the link to the code host do not move.
const NAV = [["/", "navNow"], ["/inbox", "navInbox"], ["/projects", "navProjects"], ["/proposed", "navProposed"],
             ["/dash", "navDash"],
             ["/providers", "navProviders"], ["/settings", "navSettings"]]
  .filter(item => ROOMS_ON || !["/", "/inbox", "/projects", "/proposed"].includes(item[0]));
// Every address comes from the rig's configuration, written into the page's `panel-defaults` meta by
// panel_defaults() (rig.conf: CANVAS_UI_URL, CODE_URL, GATEWAY_UI_URL); a link whose address is not configured is
// not drawn. No host name lives in this file.
const OUT = [[PANEL_DEFAULTS.canvas_ui || "", "navCanvas"], [PANEL_DEFAULTS.code_ui || "", "navCode"],
             [PANEL_DEFAULTS.gateway_ui || "", "navLitellm"]]
  .filter(item => ROOMS_ON || item[1] !== "navCanvas")
  .filter(item => item[0]);

// The section a page's own <title> and tab underline both name - the same lookup both use, so a
// path that gets one right gets the other right too.
// A task page (`/task`) belongs to the projects section, and so do the toolchain packs (`/toolchains`): what a project runs on.
function pathHere(){
  const here = location.pathname.replace(/\/+$/, "") || "/";
  return here === "/task" || here === "/changelog" || here === "/toolchains" || here === "/sync" || here === "/storages" ? "/projects" : here;
}
function navHere(){
  const here = pathHere();
  return NAV.find(item => item[0] === here);
}

// <title>"<section> · FreeLLM"</title>, with an optional "(N) " count in front for a page that has
// one (rooms or tasks waiting) - called bare from drawTopbar() below so every page gets the brand and
// the section name for free, and again with a number once a page's own data has loaded.
function applyTitle(count){
  const here = navHere();
  const label = here ? t(here[1]) : document.title.split(" · ")[0];
  document.title = (count ? "(" + count + ") " : "") + label + " · FreeLLM";
}

// The numbers on "Зараз" (live rooms) and "Потребує мене" (items the owner has to act on), from `/api/now`.
// Remembered, so a redraw of the bar (the language switch) keeps them; a page that already has the answer
// calls setBadges() itself, the others ask once after they paint.
let BADGES = {};
const BADGE_OF = {"/": "live", "/inbox": "inbox", "/proposed": "proposed"};
function setBadges(counts){
  BADGES = counts || {};
  document.querySelectorAll("[data-badge]").forEach(node => {
    const n = BADGES[node.dataset.badge];
    node.textContent = n ? String(n) : "";
    node.hidden = !n;
  });
}
let badgesAsked = false;
function loadBadges(){
  if(!ROOMS_ON || !window.fetch) return;
  get("/api/now").then(data => setBadges({live: (data.weather || {}).live || 0, inbox: data.inbox || 0, proposed: data.proposed || 0})).catch(() => {});
}

// The sticky bar of the phone (panel.css `.tabbar`, shown under 720 px): the three main pages and "ще", which
// holds the rest of the top bar. Rendered with the top bar so every page has it.
function drawTabbar(here){
  let bar = $("tabbar");
  if(!bar){
    bar = document.createElement("nav");
    bar.id = "tabbar";
    bar.className = "tabbar";
    document.body.appendChild(bar);
  }
  const item = (path, glyph, label, badge, cls) => (!ROOMS_ON && path !== "/dash") ? "" :
    "<a href=\"" + path + "\"" + (path === here ? " aria-current=page" : "") + "><span class=ti aria-hidden=true>" +
    glyph + "</span>" + esc(label) + (badge ? "<span class='cnt " + (cls || "") + "' data-badge=" + badge + " hidden></span>" : "") + "</a>";
  // the page is inside «ще» when it is none of the three tabs: the tab says so, and so does its row in the sheet
  const inMore = !["/", "/inbox", "/projects"].includes(here) && NAV.some(entry => entry[0] === here);
  const more = NAV.filter(entry => !["/", "/inbox", "/projects"].includes(entry[0]))
    .map(entry => "<a href=\"" + entry[0] + "\"" + (entry[0] === here ? " aria-current=page" : "") + ">" + esc(t(entry[1])) +
      (BADGE_OF[entry[0]] ? "<span class=cnt data-badge=" + BADGE_OF[entry[0]] + " hidden></span>" : "") + "</a>").join("") +
    OUT.map(entry => "<a href=\"" + esc(entry[0]) + "\" target=_blank>" + esc(t(entry[1])) + "</a>").join("");
  bar.setAttribute("aria-label", "nav");
  bar.innerHTML = item("/", "\u25c9", t("barNow"), "live", "live") + item("/inbox", "\u25c6", t("barInbox"), "inbox") +
    item("/projects", "\u2630", t("barProjects")) +
    "<details" + (inMore ? " class=on" : "") + "><summary><span class=ti aria-hidden=true>\u22ef</span>" + esc(t("barMore")) + "</summary><div class=sheet>" +
    more + "<button type=button id=theme-m>" + esc(t("themeLabel")) + ": " + esc(themeWord()) + "</button>" +
    "<button type=button id=lang-m>" + esc(lang === "uk" ? "EN" : "UK") + "</button></div></details>";
  $("theme-m").onclick = cycleTheme;
  $("lang-m").onclick = toggleLang;
}

function drawTopbar(){
  const bar = $("topbar");
  if(!bar) return;
  const here = pathHere();
  bar.innerHTML =
    // rig-panel-2026-09-27: a brand mark, quiet but visually its own thing (no underline, no tab
    // colour) - the one clue that every one of these pages is part of the same product, which
    // neither the bare tab titles nor the top bar had before.
    "<a class=brand href=/>FreeLLM</a>" +
    // a phone shows no links up here (the bottom bar has them): the name of this page and the one count that asks something of the owner
    "<span class=here>" + esc(navHere() ? t(navHere()[1]) : "") + "</span>" +
    (ROOMS_ON && here !== "/inbox" ? "<a class=need href=/inbox>" + esc(t("navInbox")) + "<span class=cnt data-badge=inbox hidden></span></a>" : "") +
    NAV.map(item => "<a href=\"" + item[0] + "\"" + (item[0] === here ? " class=on" : "") + ">" +
      esc(t(item[1])) + (BADGE_OF[item[0]] ? "<span class=cnt data-badge=" + BADGE_OF[item[0]] + " hidden></span>" : "") +
      "</a>").join("") +
    "<span class=gap></span>" +
    OUT.map(item => "<a class=out href=\"" + esc(item[0]) + "\" target=_blank>" + esc(t(item[1])) +
      "</a>").join("") +
    "<button id=theme type=button title=\"" + esc(t("themeLabel") + ": " + themeWord()) + "\">\u25d0 " +
      esc(themeWord()) + "</button>" +
    "<button id=lang type=button title=\"uk / en\">" + (lang === "uk" ? "EN" : "UK") + "</button>";
  $("lang").onclick = toggleLang;
  $("theme").onclick = cycleTheme;
  watchSystemTheme();
  drawTabbar(here);
  setBadges(BADGES);
  if(!badgesAsked && !document.body.dataset.ownBadges){ badgesAsked = true; setTimeout(loadBadges, 400); }
  applyTitle();
  // rig-panel-2026-09-27-tasks-settings-readable-on-mobile: the bar scrolls sideways now (panel.css,
  // 390px) instead of wrapping to a second/third row - "nearest" is a no-op whenever the active tab is
  // already visible (every desktop width, and most of the mobile ones), so this costs nothing on the
  // common path and only moves the bar when the current tab would otherwise be scrolled off-screen.
  const active = bar.querySelector("a.on");
  if(active) active.scrollIntoView({inline: "nearest", block: "nearest"});
}

// A page that has more to redraw than its top bar declares onLang().
function toggleLang(){
  lang = lang === "uk" ? "en" : "uk";
  localStorage.setItem("reviewLang", lang);
  document.documentElement.lang = lang;
  drawTopbar();
  if(typeof onLang === "function") onLang();
}

// ---------------------------------------------------------------- toast and confirm
//
// What replaced alert(): the server's own message, on screen, selectable, and for a failure it stays
// twelve seconds rather than two - an error nobody can quote is an error nobody can act on.
function toast(text, kind){
  let box = $("toast");
  if(!box){
    box = document.createElement("div");
    box.id = "toast";
    document.body.appendChild(box);
  }
  box.className = kind ? kind : "";
  box.textContent = String(text === undefined || text === null ? "" : text);
  box.classList.add("show");
  clearTimeout(box.hideTimer);
  box.hideTimer = setTimeout(() => box.classList.remove("show"), kind === "bad" ? 12000 : 2600);
  box.onclick = () => box.classList.remove("show");
}

// A button drawn from the server's own answer `{key, style, on, off}` (rigcore.panel.inbox): a real <button>,
// `disabled` when the action cannot be used, with the reason as its title and its description - a disabled button
// sends nothing, and the page never has to guess why. `style` is the server's word for how loud it is.
const BTN_CLASS = {go: "ok", pri: "ok", warn: "warn"};
// A button that is not built yet is not drawn; one that cannot be used now is `disabled` and `aria-disabled`, and its reason is its `title`.
// The buttons of a card stay in ONE row: a reason is never printed beside its own button (`actionsHtml` prints it once, under the row, when
// every action of the card is off for the same reason).
const offReason = action => t("off_" + action.off) + (action.why ? ": " + action.why : "");
const actionBtn = (action, label) => action.off === "later" ? "" :
  "<button type=button class='btn " + (BTN_CLASS[action.style] || "") + "' data-a='" +
  esc(action.key) + "'" + (action.on ? "" : " disabled aria-disabled=true title='" + esc(offReason(action)) + "'") + ">" +
  esc(label) + "</button>";
// The one line under the row of buttons: only when EVERY drawn action is off and all of them for the same reason (a phone has no hover for a `title`).
const sharedOffLine = actions => {
  const drawn = (actions || []).filter(x => x.off !== "later");
  if(!drawn.length || drawn.some(x => x.on) || drawn.some(x => offReason(x) !== offReason(drawn[0]))) return "";
  return "<small class=woff>" + esc(t("off_" + drawn[0].off)) + (drawn[0].why ? ": " + foreign(drawn[0].why) : "") + "</small>";
};
const actionsHtml = (actions, labelOf) => (actions || []).map(x => actionBtn(x, labelOf(x))).join("") + sharedOffLine(actions);

// A changing button on a task a room is working on (rigcore.panel.working): off, with the reason as its title. The server says `working`; the page never works it out.
const offWorking = working => working ? " disabled title='" + esc(t("off_working")) + "'" : "";

// A room's failure as the server sends it, `{kind, raw}`: a short sentence, and the scrubbed raw text only folded.
// Raw provider text is never drawn outside this fold (rigcore.common.scrub makes it safe before it gets here).
const failHtml = error => !error ? "" : "<div class=ferr>" + esc(t("err_" + error.kind)) + "</div>" +
  (error.raw ? "<details class=raw><summary>" + esc(t("err_raw")) + "</summary><code>" + esc(error.raw) + "</code></details>" : "");

// An answer that can still be taken back. It reads "Надіслано … скасувати (10 с)" at once and is handed over when
// the window ends, so "скасувати" really cancels it. Leaving the page, or hiding the tab, hands it over at once:
// an answer is never lost to the window. `spec`: `label` (what was sent), `send()` -> the server's answer,
// `done(answer)` once delivered, `undo()` when taken back or refused. Returns the hold; `hold.flush()` delivers now.
const UNDO_SECONDS = 10;
const HELD = new Set();
function holdAnswer(line, spec){
  const hold = {done: false};
  let left = spec.seconds || UNDO_SECONDS, timer = null;
  const end = () => { hold.done = true; clearInterval(timer); HELD.delete(hold); };
  hold.cancel = () => { if(hold.done) return; end(); line.innerHTML = ""; spec.undo(); };
  hold.flush = async () => {
    if(hold.done) return;
    end();
    let answer;
    try { answer = await spec.send(); } catch(error){ answer = {ok: false, error: String(error)}; }
    if(answer && answer.ok){ spec.done(answer); return; }
    line.innerHTML = "";
    toast((answer && answer.error) || "?", "bad");
    spec.undo();
  };
  line.innerHTML = "<span class=sent>" + esc(t("undoSent")) + ": " + esc(spec.label) + "</span>" +
    (spec.note ? "<small>" + esc(spec.note) + "</small>" : "") +
    "<button type=button class='btn quiet' data-undo>" + esc(t("undo", {n: "@"})).replace("@", "<b data-left>" + left + "</b>") + "</button>";
  line.querySelector("[data-undo]").onclick = hold.cancel;
  timer = setInterval(() => {
    left -= 1;
    if(left <= 0) return hold.flush();
    const slot = line.querySelector("[data-left]");
    if(slot) slot.textContent = left;
  }, 1000);
  HELD.add(hold);
  return hold;
}
if(typeof window !== "undefined" && window.addEventListener){     // not under the Node tests, which load this file bare
  document.addEventListener("visibilitychange", () => { if(document.hidden) HELD.forEach(hold => hold.flush()); });
  window.addEventListener("pagehide", () => HELD.forEach(hold => hold.flush()));
}

// A text opened in its own tab (a task file's raw text): the one place that does it.
function openRaw(text){
  window.open(URL.createObjectURL(new Blob([text || ""], {type: "text/markdown"})), "_blank");
}

// What replaced confirm(): the action as the button's own label and the thing it will happen to, quoted.
// `confirm("Delete room 8f21ac3b? ...")` said all of it in one line of prose with an OK button.
// `spec.input` ({placeholder, value}) adds a text box: the answer is then the trimmed text, or "" when cancelled or empty.
function ask(spec){
  return new Promise(resolve => {
    const box = document.createElement("dialog");
    box.className = "ask";
    box.innerHTML = "<form class=in method=dialog>" +
      "<h3>" + esc(spec.action || t("confirmTitle")) + "</h3>" +
      "<p class=what>" +
        (spec.target ? "<span class=target>" + esc(spec.target) + "</span> " : "") +
        esc(spec.what || "") + "</p>" +
      (spec.input ? "<textarea data-input rows=4 maxlength=4000 placeholder='" + esc(spec.input.placeholder || "") + "' aria-label='" +
        esc(spec.what || spec.action || "") + "'>" + esc(spec.input.value || "") + "</textarea>" : "") +
      "<div class=acts>" +
        "<button type=submit value=no>" + esc(t("cancel")) + "</button>" +
        "<button type=submit value=yes class=" + (spec.danger ? "danger" : "go") + ">" +
          esc(spec.action || t("ok")) + "</button>" +
      "</div></form>";
    box.addEventListener("close", () => {
      const said = box.returnValue;
      const typed = spec.input ? box.querySelector("[data-input]").value.trim() : "";
      box.remove();
      resolve(spec.input ? (said === "yes" ? typed : "") : said === "yes");
    }, {once: true});
    document.body.appendChild(box);
    box.showModal();
    // A destructive action does not get the focused button: Enter on a dialog you did not read should
    // not delete a room.
    const first = box.querySelector(spec.input ? "[data-input]" : spec.danger ? "button[value=no]" : "button.go");
    if(first) first.focus();
  });
}

// ---------------------------------------------------------------- tables
//
// `keys` names the two columns worth reading on a phone; every other cell is labelled with its header so
// it can fold onto a second line. `name` is what the sort and the filter are called in the URL.
function table(head, rows, opts){
  const spec = opts || {};
  const keys = spec.keys || [0, 1];
  const label = text => String(text === undefined || text === null ? "" : text)
    .replace(/<[^>]*>/g, "").trim();
  const cells = row => row.map((cell, index) => {
    const extra = keys.indexOf(index) >= 0
      ? " data-k=1"
      : " data-h=\"" + esc(label(head[index])) + "\"";
    return String(cell).replace(/^<td/, "<td" + extra);
  }).join("");
  return "<table class=rt" + (spec.name ? " data-name=\"" + esc(spec.name) + "\"" : "") + ">" +
    // a column of numbers has a heading over the digits, not over the empty left side of the cell
    "<thead><tr>" + head.map((cell, index) => "<th" + (rows.some(row => /^<td[^>]*\bclass=["']?[^"'>]*\bnum\b/.test(String(row[index]))) ? " class=num" : "") + ">" + cell + "</th>").join("") + "</tr></thead>" +
    "<tbody>" + rows.map(row => "<tr>" + cells(row) + "</tr>").join("") + "</tbody></table>";
}

// Ten rows fit on a screen; a filter box over fewer is furniture. Above that it is the only way to find
// the one row you came for - which is why twenty open tasks were being read line by line.
const MIN_FILTER_ROWS = 11;

const urlNow = () => new URLSearchParams(location.search);

// The state a view is made of goes in the URL so the view can be sent to somebody: nothing on the panel
// was linkable, and "the rooms table, sorted by what is broken" had to be described in words.
function urlPut(name, value){
  const params = urlNow();
  if(value === null || value === "") params.delete(name); else params.set(name, value);
  const query = params.toString();
  history.replaceState(null, "", location.pathname + (query ? "?" + query : "") + location.hash);
}

// An empty block used to say "даних немає" whichever of three different things had happened, and they
// want different actions: nothing happened, nobody has measured yet, or what we are reading is old. The
// lanes block was the first to distinguish them ("not measured yet") and it is the only one that did.
function emptyNote(kind, detail){
  const words = {nothing: t("emptyNothing"), unmeasured: t("emptyUnmeasured"),
                 stale: t("emptyStale")};
  return "<div class=sub>" + esc(words[kind] || words.nothing) +
         (detail ? " \u2014 " + esc(detail) : "") + "</div>";
}

// How old is too old, taken from the judgement this page already makes elsewhere: the health block
// calls the usage snapshot old past 45 minutes and the config mirror old past 60.
const STALE_SNAPSHOT_MINUTES = 45;
const STALE_MIRROR_MINUTES = 60;
// The words for an age, so a stale note says how stale.
const agedFor = minutes => minutes == null ? "" : span(minutes * 60);

// A model name without its provider is half the fact, and the half that is missing is the one that
// decides what to do about it: `nemotron-3-super-120b-a12b` is served by three of the providers we
// route to, with different allowances, different rates and different reliability. Measured on the lanes
// block - the row was handed `nvidia_nim/nvidia/nemotron-3-super-120b-a12b` and printed the last path
// element on its own, so the screen could not say which of the three had answered.
//
// Which account pays is a lookup, not a guess. `/api/dash/accounts` carries three maps built from the
// registry, the measured `served_as`, health.json and the catalogue; see `dash_accounts` for how each is
// derived. Loaded once per page and cached, because `splitRoute` below is synchronous.
let ACCOUNTS = null;
async function loadAccounts(){
  if(ACCOUNTS !== null) return ACCOUNTS;
  try { ACCOUNTS = await get("/api/dash/accounts"); }
  // A missing map must not cost the page a table: without it every route simply names no provider,
  // which is the same honest blank the unresolvable ones get.
  catch(error){ ACCOUNTS = {prefixes: {}, models: {}, shared: {}, baskets: []}; }
  ACCOUNTS.isBasket = {};
  (ACCOUNTS.baskets || []).forEach(name => { ACCOUNTS.isBasket[name] = true; });
  return ACCOUNTS;
}

const splitRoute = route => {
  const said = String(route === undefined || route === null ? "" : route).trim();
  if(!said || said === "\u2014") return {provider: "", model: ""};
  const cut = said.indexOf("/");
  if(cut < 0) return {provider: "", model: said};
  const map = ACCOUNTS || {};
  const head = said.slice(0, cut), tail = said.slice(cut + 1);

  // 1. The whole string is a model id, and exactly one basket serves it. This is the case that used to
  //    print a vendor namespace: `nvidia/nemotron-3-super-120b-a12b` carries no account prefix at all,
  //    and the catalogue attributes it to `nim`. It is tried first on purpose - `openai/gpt-oss-120b` is
  //    a model id served by `groq`, and reading `openai` as the prefix would have named the wrong purse.
  const whole = (map.models || {})[said];
  if(whole) return {provider: whole, model: said};

  // 2. The leading segment is a LiteLLM prefix that belongs to one account. Name the account, not the
  //    prefix: `gemini/` bills `google`, `nvidia_nim/` bills `nim`, `ollama_chat/` bills `ollama`.
  const account = (map.prefixes || {})[head];
  const shared = (map.shared || {})[head];
  if(account && !shared) return {provider: account, model: tail};

  // 3. A prefix twenty registry entries share - `openai/` - names no account by itself. The catalogue is
  //    the only thing that can, so ask it about the model on its own before giving up.
  if(account || shared){
    const byModel = (map.models || {})[tail];
    if(byModel) return {provider: byModel, model: tail};
    return {provider: "", model: said};
  }

  // 4. Already an account name, which is what the routes table hands over (`basket + "/" + model`).
  if((map.isBasket || {})[head]) return {provider: head, model: tail};

  // 5. Nothing here identifies who pays. Print the whole id and claim nothing - naming the model's own
  //    vendor namespace as the provider is the bug this replaces, and a blank cannot mislead.
  return {provider: "", model: said};
};

// The provider as its own element rather than a prefix inside the name: a route can be long, and the
// answer to truncating the middle is to let the name wrap under a pill that never does. The whole route
// is on the title of both, because the pill is short on purpose.
function modelCell(route){
  const part = splitRoute(route);
  if(!part.model) return "<span class=sub>\u2014</span>";
  const whole = esc(route);
  return (part.provider
      ? "<span class='pill route' title=\"" + whole + "\">" + esc(part.provider) + "</span> "
      : "") +
    "<code title=\"" + whole + "\">" + esc(part.model) + "</code>";
}

// Just the provider, for a place where the model is already named by something else - a chain step is
// its alias, and what a reader wants beside it is who serves it.
function routeProvider(route){
  const part = splitRoute(route);
  return part.provider
    ? "<span class='pill route' title=\"" + esc(route) + "\">" + esc(part.provider) + "</span>"
    : "<span class=sub>?</span>";
}

// One filter for the whole panel. There were two: this one for a table's rows and a second copy on
// /providers for its cards, with the same debounce, the same count and the same empty state written
// twice. `rows()` says what can be hidden, `text()` says what a query is matched against, and `also()`
// lets a caller add a condition of its own - which is how the tag chips and the text box end up being
// one filter rather than two that fight over `style.display`.
function makeFilter(bar, key, rows, text, opts){
  const spec = opts || {};
  const extra = spec.also || (() => true);
  bar.className = "tbar";
  bar.innerHTML = "<input type=search spellcheck=false aria-label=\"" + esc(t("filter")) +
    "\" placeholder=\"" + esc(t("filter")) + "\"><span class=count></span><span class=none></span>";
  const input = bar.querySelector("input");
  if(spec.id) input.id = spec.id;
  input.value = urlNow().get(key) || "";

  const apply = () => {
    const wanted = String(input.value).trim().toLowerCase();
    const all = rows();
    let shown = 0;
    all.forEach(row => {
      const hit = extra(row) && (!wanted || text(row).indexOf(wanted) >= 0);
      row.style.display = hit ? "" : "none";
      if(hit) shown += 1;
    });
    bar.querySelector(".count").textContent = (wanted || shown !== all.length)
      ? shown + " / " + all.length : String(all.length);
    bar.querySelector(".none").textContent = shown ? "" : t("nothingMatched");
    if(spec.after) spec.after(shown, all.length, wanted);
    return shown;
  };

  let timer = null;
  // Filtering happens on the keystroke; the URL is rewritten once the typing stops, so a search leaves
  // one entry in the address bar rather than one per letter.
  input.oninput = () => {
    apply();
    clearTimeout(timer);
    timer = setTimeout(() => urlPut(key, input.value.trim()), 400);
  };
  return apply;
}

// A provider's status, from the gateway's own measurement. `seen` means "the snapshot has an allowance
// row for it today", which is traffic and not health: it read as "працює" for a provider whose last call
// was a refusal.
//
// The chip is the server's answer (`rigcore.panel.provider_state`, one rule for every page): a lane the
// gateway calls "working" whose calls mostly fail is not green. The gateway's own four words are the
// fallback for a server that predates the rule.
const providerState = row => row.state || (row.seen ? "working" : "not_added");
const CHIP_WORD = {working: "state_working", waiting: "state_waiting", needs: "state_needs",
                   gaveup: "state_gaveup", queued: "state_not_added"};
const CHIP_FALLBACK = {working: "working", failing: "gaveup", waiting: "waiting", not_added: "queued"};
const providerChip = row => row.chip || CHIP_FALLBACK[providerState(row)] || "queued";
// The shared state chip (panel.css `.st`): an icon and a word, the colour and the shape both say it.
const stateChip = (chip, title, word) => "<span class='st chip " + chip + "'" +
  (title ? " title='" + esc(title) + "'" : "") + "><span>" + esc(word || t(CHIP_WORD[chip])) + "</span></span>";
// `row.note` (provider-state, review-server) says which of the two waits this is, so a reader does not
// have to open the card to learn that the chip is not stuck.
// "Not added" is only the reason `not_added`: a queued provider that has a key and is switched off says so.
// A provider left out of every lane with no failure measured (reason `unused`) is neither: it is not in use, and nothing is broken.
const providerPill = row => stateChip(providerChip(row), row.note,
  providerChip(row) !== "queued" || !row.reason || row.reason.code === "not_added" ? ""
  : t(row.reason.code === "unused" ? "state_unused" : "state_added_off"));

// ---------------------------------------------------------------- keeping the reader's place
//
// A page that redraws by `innerHTML` throws away what the reader did: the cards they opened, the number
// they typed. These three are the shared answer, used by /providers and /settings.

// Text that is not ours - the registry's prose, a gateway's error - marked as the language it is in, so a
// Ukrainian page does not pass it off as Ukrainian (rig-panel-2026-09-29-small-polish...).
const foreign = text => (lang === "uk" ? "<span lang=en>" + esc(text) + "</span>" : esc(text));

// The unsaved-change mechanism: a control marked `data-f` has a baseline (`data-was`); it is changed when
// its value differs. One definition of "changed" for a card, a page and a test.
const fieldValue = node => (node.type === "checkbox" ? (node.checked ? "1" : "0") : String(node.value));
const markWas = root => root.querySelectorAll("[data-f]").forEach(node => { node.dataset.was = fieldValue(node); });
const changedFields = root => Array.prototype.filter.call(root.querySelectorAll("[data-f]"),
  node => node.dataset.was !== fieldValue(node));
function revertFields(root){
  root.querySelectorAll("[data-f]").forEach(node => {
    if(node.type === "checkbox") node.checked = node.dataset.was === "1"; else node.value = node.dataset.was;
  });
}
// A page with something typed and not saved asks before it is left.
function guardUnsaved(isDirty){
  window.addEventListener("beforeunload", event => {
    if(isDirty()){ event.preventDefault(); event.returnValue = ""; }
  });
}

// Redraw by patching: `items` become keyed children of `spec.parentOf(item)`. A new one is built, a known
// one whose markup changed is replaced - unless `spec.keep(el)` (it is open, edited or waiting on an answer),
// and then only its `[data-live]` slots are refreshed, so nothing the reader is in the middle of is
// rebuilt. An element that still exists keeps its place and its state when it moves between parents. When a
// kept one has to be rebuilt anyway (the language changed), `spec.carry(old, next)` moves its state across.
function patchKeyed(items, spec){
  const have = new Map(), used = new Set(), last = new Map();
  spec.parents.forEach(parent => Array.prototype.forEach.call(parent.children,
    el => { if(el.dataset.k) have.set(el.dataset.k, el); }));
  const build = (html, key) => {
    const box = document.createElement("template");
    box.innerHTML = html.trim();
    const el = box.content.firstElementChild;
    el.dataset.k = key; el._sig = html;
    return el;
  };
  items.forEach(item => {
    const key = String(spec.key(item)), html = spec.html(item), parent = spec.parentOf(item);
    let el = have.get(key);
    used.add(key);
    if(!el) el = build(html, key);
    else if(el._sig !== html){
      if(spec.keep(el)){
        build(html, key).querySelectorAll("[data-live]").forEach(slot => {
          const mine = el.querySelector("[data-live='" + slot.dataset.live + "']");
          if(mine && mine.innerHTML !== slot.innerHTML) mine.innerHTML = slot.innerHTML;
        });
      } else {
        const next = build(html, key);
        if(spec.carry) spec.carry(el, next);
        el.replaceWith(next);
        el = next;
      }
    }
    const ref = last.has(parent) ? last.get(parent).nextElementSibling : parent.firstElementChild;
    if(ref !== el) parent.insertBefore(el, ref);
    last.set(parent, el);
  });
  have.forEach((el, key) => { if(!used.has(key) && !spec.keep(el)) el.remove(); });
}

// What a provider costs, which is a different question from what it speaks. `free` was one boolean for
// five different answers and wrong on two providers; `access` comes from the registry. Until the registry
// carries it, the boolean is still what there is.
// The registry says which of its values is green and which is amber; the panel only translates that
// into the pill it already has. There were six values against a specification of five, which is reason
// enough not to keep a second list of them here.
const COLOUR_PILL = {good: "run", warn: "wait", bad: "err"};
const accessLook = (map, value) => COLOUR_PILL[(((map || {})[value] || {}).colour)] || "";
// Measured: 49 of 49 registry entries carry `access`. A row without it is not free, it is unmeasured -
// and `unknown` is the registry's own word for that, so the `free` boolean is not consulted at all.
const accessOf = row => row.access || "unknown";

// The registry's own wording for a slug, in the reader's language. The last resort is the slug itself:
// a tag the registry has not described yet should appear as it is rather than as a blank chip.
function registryLabel(map, key, fallback){
  const spec = (map || {})[key] || {};
  const said = lang === "uk" ? spec.uk : spec.en;
  return said || fallback || key;
}
const accessLabel = (map, value) => registryLabel(map, value, t("access_" + value));
// The registry's one-line explanation of a slug, for a title attribute. Reading the label here instead
// is what put "безкоштовний тариф" in the tooltip of a chip already labelled "безкоштовний тариф".
const registryNote = (map, key) => String(((map || {})[key] || {}).note || "");

// A row of chips that filters something. Multi-select, remembered in the URL beside the group state and
// the text query, and every chip carries the count it would leave behind - a chip that would leave
// nothing is dimmed rather than hidden, because a filter that silently drops its own options cannot be
// told apart from one that is broken.
function chipRow(bar, key, chips, opts){
  const spec = opts || {};
  const chosen = () => new Set(String(urlNow().get(key) || "").split(",").filter(Boolean));
  // Thirteen tags is eight lines and 250px on a 390px screen - measured. Past the limit the rest fold
  // behind a count, and anything selected stays visible however far down the list it is, because a
  // filter that hides its own selection cannot be read at all.
  //
  // The limit is smaller where there is less room: eight of these labels still wrapped to five lines
  // and 154px on a phone, because a tag reads "треба увімкнути оплату" rather than "billing".
  const CHIP_LIMIT = (window.matchMedia && window.matchMedia("(max-width:640px)").matches) ? 5 : 8;
  const draw = () => {
    const on = chosen();
    const all = bar.dataset.all === "1" || chips.length <= CHIP_LIMIT;
    const visible = all ? chips
      : chips.filter((chip, index) => index < CHIP_LIMIT || on.has(chip.value));
    const folded = chips.length - visible.length;
    bar.innerHTML = (spec.lead ? "<span class=lead>" + esc(spec.lead) + "</span>" : "") +
      visible.map(chip => {
      const left = spec.count ? spec.count(chip.value, on) : null;
      return "<button type=button class='fchip" + (on.has(chip.value) ? " on" : "") +
        (left === 0 ? " none" : "") + "' data-chip=\"" + esc(chip.value) + "\"" +
        " aria-pressed=" + (on.has(chip.value) ? "true" : "false") +
        (chip.note ? " title=\"" + esc(chip.note) + "\"" : "") + ">" + esc(chip.label) +
        (left === null ? "" : " <i>" + left + "</i>") + "</button>";
      }).join("") +
      (folded > 0 ? "<button type=button class=fchip data-chip-more=1>" +
        esc(t("chipMore", {n: folded})) + "</button>" : "") +
      // A way back out that does not need the reader to remember which chips they pressed.
      (on.size ? "<button type=button class=fchip data-chip-clear=1>" + esc(t("clearChips")) +
        "</button>" : "");
    const more = bar.querySelector("[data-chip-more]");
    if(more) more.onclick = () => { bar.dataset.all = "1"; draw(); };
    const off = bar.querySelector("[data-chip-clear]");
    if(off) off.onclick = () => {
      urlPut(key, "");
      draw();
      if(spec.onChange) spec.onChange();
    };
    bar.querySelectorAll("[data-chip]").forEach(button => {
      button.onclick = () => {
        const now = chosen();
        const value = button.dataset.chip;
        if(now.has(value)) now.delete(value); else now.add(value);
        urlPut(key, Array.from(now).join(","));
        draw();
        if(spec.onChange) spec.onChange();
      };
    });
  };
  draw();
  return {chosen: chosen, draw: draw};
}

// "1 234", "12%", "$0.0031", "3.4M" and "12 s" all read as numbers, so they have to sort as numbers.
function asNumber(text){
  const cleaned = String(text).replace(/[\s,]/g, "").replace(/[%$]/g, "");
  const scale = /m$/i.test(cleaned) ? 1e6 : (/k$/i.test(cleaned) ? 1e3 : 1);
  const value = parseFloat(cleaned);
  return Number.isFinite(value) ? value * scale : null;
}

const cellText = (row, index) => (row.cells[index] ? row.cells[index].textContent : "").trim();

function sortable(node, name){
  if(!node || node.dataset.wired || !node.tBodies[0]) return;
  node.dataset.wired = "1";
  const body = node.tBodies[0];
  const rows = Array.prototype.slice.call(body.rows);
  const heads = Array.prototype.slice.call(node.tHead ? node.tHead.rows[0].cells : []);
  const sortKey = "s." + name;
  const filterKey = "q." + name;
  let runFilter = null;

  const sort = () => {
    const want = String(urlNow().get(sortKey) || "").split(":");
    const column = want[0] === "" ? -1 : Number(want[0]);
    const dir = want[1] === "desc" ? -1 : 1;
    heads.forEach((head, index) => {
      if(!head.classList.contains("so")) return;
      if(index === column) head.setAttribute("aria-sort", dir < 0 ? "descending" : "ascending");
      else head.removeAttribute("aria-sort");
    });
    if(column >= 0 && heads[column]){
      const values = rows.map(row => cellText(row, column));
      const said = values.filter(value => value !== "" && value !== "—");
      const numeric = said.length > 0 &&
        said.filter(value => asNumber(value) !== null).length >= said.length * 0.6;
      // A cell with nothing measured in it sorts last whichever way the arrow points: "no answer yet" is
      // not a small number and it is not a big one either.
      body.append.apply(body, rows.slice().sort((left, right) => {
        const a = cellText(left, column), b = cellText(right, column);
        const empty = value => value === "" || value === "—";
        if(empty(a) && empty(b)) return 0;
        if(empty(a)) return 1;
        if(empty(b)) return -1;
        if(numeric){
          const na = asNumber(a), nb = asNumber(b);
          if(na === null && nb === null) return 0;
          if(na === null) return 1;
          if(nb === null) return -1;
          return (na - nb) * dir;
        }
        return a.localeCompare(b, locale()) * dir;
      }));
    }
    // Sorting moves rows; the filter decides which of them are shown. Re-running it after a sort keeps
    // the count honest.
    if(runFilter) runFilter();
  };

  heads.forEach((head, index) => {
    if(!(head.textContent || "").trim()) return;    // an unlabelled column of buttons sorts by nothing
    head.classList.add("so");
    head.tabIndex = 0;
    head.setAttribute("role", "button");
    const hit = () => {
      // `Number("")` is 0, so an unsorted table read as "already sorted by column 0" and the first
      // click on the first header came out descending. Measured on the deny table: 25 rows, reversed.
      const said = String(urlNow().get(sortKey) || "");
      const want = said.split(":");
      const same = said !== "" && Number(want[0]) === index;
      urlPut(sortKey, index + ":" + (same && want[1] !== "desc" ? "desc" : "asc"));
      sort();
    };
    head.onclick = hit;
    head.onkeydown = event => {
      if(event.key === "Enter" || event.key === " "){ event.preventDefault(); hit(); }
    };
  });

  if(rows.length >= MIN_FILTER_ROWS || urlNow().get(filterKey)){
    const bar = document.createElement("div");
    node.parentNode.insertBefore(bar, node);
    runFilter = makeFilter(bar, filterKey, () => rows,
                           row => (row.textContent || "").toLowerCase());
  }

  sort();
}

// Called after a block writes its innerHTML: the dashboard redraws itself on a timer, and the sort a
// reader chose has to survive the redraw. It does, because it lives in the URL.
function wireTables(root){
  (root || document).querySelectorAll("table.rt[data-name]").forEach(node => {
    sortable(node, node.dataset.name);
  });
}

// A page opened with `?plain=1` (the plain port, which skips the TLS hand-over) keeps it on every link into the panel: a link
// without it would hand the person over to the TLS port in the middle of a walk through the pages. One handler for every link,
// whatever page or card drew it: the href is completed when the link is used (a tap, a keyboard activation, a middle click).
if(/[?&]plain=1(&|$)/.test(location.search)){
  const keepPlain = event => {
    const link = event.target.closest && event.target.closest("a[href^='/']");
    if(!link || /^\/(api|static)\//.test(link.getAttribute("href"))) return;
    const url = new URL(link.getAttribute("href"), location.origin);
    if(!url.searchParams.has("plain")){
      url.searchParams.set("plain", "1");
      link.setAttribute("href", url.pathname + url.search + url.hash);
    }
  };
  ["click", "auxclick"].forEach(name => document.addEventListener(name, keepPlain, true));
}

// This file is loaded as a classic script by the four panel pages, deliberately (the header comment
// says why: shared globals, not a module). A Node test importing the pure classifier/no-dead-ends
// functions above is the one exception - guarded so it changes nothing for the browser, which never
// defines `module`. `taskStatus`/`reasonBucket` decide a task's one primary status;
// `NEEDS_OWNER_ACTIONS`/`statusActions`/`cardActionsFor` are rig-panel-2026-09-27-no-dead-ends' own
// table and readers, for a test asserting every status resolves to a real action or an explicit
// no-action text.
if(typeof module !== "undefined" && module.exports){
  module.exports = {
    taskStatus, reasonBucket, reasonSummary, REASON_KEYS,
    NEEDS_OWNER_ACTIONS, statusActions, cardActionsFor,
  };
}
