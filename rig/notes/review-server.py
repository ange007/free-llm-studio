#!/usr/bin/env python3
"""Review an agent's branch while it works: files changed, diff per file, comments on either side, one send into the task.

Runs on the devtools host, where `/mnt/mega` is an NFS mount of the project tree - so git is called directly instead of through the canvas
API, which stalls under load. Comments are written to the bridge's own data directory as a file, the same way the task queue and goal memory
already travel, so nothing new has to listen on a socket and each file keeps a single writer.

Two things the design turns on:

  * a comment anchors to a **side** of the diff, not to a line of a file. `new:<n>` is «this is wrong», `old:<n>` is «why was this removed» -
    without the distinction there is nowhere to attach the second kind, which is exactly the kind that catches deletions.
  * the diff shown includes uncommitted work, because the point is to correct the agent while it is still working rather than to inspect a
    finished branch. Comments therefore go in as instructions, not as questions.

No dependencies: stdlib http.server, one page, no build step. LAN only.
"""
import html
import json
import os
import re
import subprocess
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROJECTS_ROOT = os.environ.get("PROJECTS_ROOT", "/mnt/mega")
SNAP_DIR = os.environ.get("SNAP_DIR", "/opt/stacks/oh-telegram/data/run-snapshots")
REVIEW_DIR = os.environ.get("REVIEW_DIR", "/opt/stacks/oh-telegram/data/reviews")
DRAFT_DIR = os.path.join(REVIEW_DIR, "drafts")
PORT = int(os.environ.get("REVIEW_PORT", "8099"))


def git(project, *args, timeout=60):
    root = os.path.join(PROJECTS_ROOT, project)
    try:
        out = subprocess.run(("git", "-C", root) + args, capture_output=True, text=True, timeout=timeout)
        return out.stdout or ""
    except Exception:                                                  # noqa: BLE001
        return ""


def tasks():
    """Задачі з памʼяті цілей: там уже є гілка, проекти й назва."""
    rows = []
    if not os.path.isdir(SNAP_DIR):
        return rows
    for name in sorted(os.listdir(SNAP_DIR)):
        if not name.endswith(".goal.json"):
            continue
        cid = name[: -len(".goal.json")]
        try:
            with open(os.path.join(SNAP_DIR, name), encoding="utf-8") as fh:
                row = json.load(fh)
        except Exception:                                              # noqa: BLE001
            continue
        rows.append({
            "cid": cid,
            "title": (row.get("title") or " ".join(str(row.get("objective") or "").split())[:80] or cid[:8]),
            "branch": row.get("branch") or "",
            "projects": row.get("projects") or [],
            "left": row.get("last_left"),
        })
    return rows


def task_by_cid(cid):
    for row in tasks():
        if row["cid"].startswith(cid):
            return row
    return None


def changed_files(task):
    """Змінені файли: закомічене в гілці проти master, і незакомічене в дереві."""
    out = []
    for project in task.get("projects") or []:
        branch = task.get("branch")
        if branch:
            for line in git(project, "diff", "--name-status", "master...%s" % branch).splitlines():
                parts = line.split(None, 1)
                if len(parts) == 2:
                    out.append({"project": project, "path": parts[1].strip(),
                                "mark": parts[0].strip(), "state": "у гілці"})
        for line in git(project, "status", "--porcelain").splitlines():
            if len(line) > 3:
                out.append({"project": project, "path": line[3:].strip(),
                            "mark": line[:2].strip() or "M", "state": "не закомічено"})
    seen, unique = set(), []
    for row in out:
        key = (row["project"], row["path"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def diff_rows(project, path, branch):
    """Рядки diff із номерами обох боків: старого й нового."""
    if branch:
        text = git(project, "diff", "%s...%s" % ("master", branch), "--", path)
        if not text.strip():
            text = git(project, "diff", "HEAD", "--", path)
    else:
        text = git(project, "diff", "HEAD", "--", path)
    if not text.strip():
        text = git(project, "diff", "--", path)
    rows, old, new = [], 0, 0
    for line in text.splitlines():
        found = HUNK.match(line)
        if found:
            old, new = int(found.group(1)), int(found.group(2))
            rows.append({"kind": "hunk", "text": line, "old": None, "new": None})
            continue
        if line.startswith(("diff --git", "index ", "--- ", "+++ ", "new file", "deleted file",
                            "similarity", "rename ")):
            rows.append({"kind": "meta", "text": line, "old": None, "new": None})
            continue
        if line.startswith("+"):
            rows.append({"kind": "add", "text": line[1:], "old": None, "new": new})
            new += 1
        elif line.startswith("-"):
            rows.append({"kind": "del", "text": line[1:], "old": old, "new": None})
            old += 1
        else:
            rows.append({"kind": "ctx", "text": line[1:] if line.startswith(" ") else line,
                         "old": old, "new": new})
            old += 1
            new += 1
    return rows


def draft_path(cid):
    os.makedirs(DRAFT_DIR, exist_ok=True)
    return os.path.join(DRAFT_DIR, "%s.json" % cid)


def load_draft(cid):
    try:
        with open(draft_path(cid), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                                  # noqa: BLE001
        return {"comments": [], "note": ""}


def save_draft(cid, draft):
    with open(draft_path(cid), "w", encoding="utf-8") as fh:
        json.dump(draft, fh, ensure_ascii=False, indent=1)


PAGE = r"""<!doctype html>
<html lang="uk"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="color-scheme" content="dark">
<title>рев'ю змін агента</title>
<style>
:root{
  --bg:#0f1115; --panel:#161a21; --line:#242a33; --ink:#e6e8eb; --dim:#8b94a3;
  --accent:#4c8dff; --add-bg:#12291b; --add-ink:#7ee2a8; --del-bg:#2b1618; --del-ink:#ff9aa2;
  --hunk:#1b2430; --note:#2a2413; --note-line:#c9a227; --tap:44px;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);
  font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;
  -webkit-text-size-adjust:100%}
button,textarea,input,select{font:inherit;color:inherit}
#app{display:flex;height:100%;min-height:0}
.pane{display:flex;flex-direction:column;min-height:0;border-right:1px solid var(--line);background:var(--panel)}
#pane-tasks{width:300px} #pane-files{width:340px} #pane-diff{flex:1;background:var(--bg);border-right:0}
.head{padding:12px 14px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;
  position:sticky;top:0;background:inherit;z-index:5}
.head h2{margin:0;font-size:15px;font-weight:600;letter-spacing:.2px}
.head .sub{color:var(--dim);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.grow{flex:1;min-width:0}
.scroll{overflow:auto;-webkit-overflow-scrolling:touch;flex:1;min-height:0}
.row{padding:11px 14px;border-bottom:1px solid var(--line);cursor:pointer;min-height:var(--tap)}
.row:active{background:#1d222b}
.row.on{background:#1a2434;box-shadow:inset 3px 0 0 var(--accent)}
.row b{font-weight:600;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.row .meta{color:var(--dim);font-size:12px;margin-top:3px}
.tag{display:inline-block;padding:1px 7px;border-radius:999px;border:1px solid var(--line);
  font-size:11px;color:var(--dim);margin-right:5px}
.tag.wip{color:#f0c000;border-color:#4a3f12}
.empty{padding:18px 14px;color:var(--dim)}
.lang{background:none;border:1px solid var(--line);border-radius:8px;color:var(--dim);
  min-height:32px;padding:0 8px;cursor:pointer}
table.diff{border-collapse:collapse;width:100%;font:12.5px/1.55 ui-monospace,SFMono-Regular,Menlo,monospace}
table.diff td{padding:1px 8px;vertical-align:top;white-space:pre-wrap;word-break:break-word}
td.num{width:1px;min-width:38px;text-align:right;color:#5c6472;user-select:none;
  border-right:1px solid var(--line);background:#12151b;position:relative}
tr.add{background:var(--add-bg)} tr.add td.body{color:var(--add-ink)}
tr.del{background:var(--del-bg)} tr.del td.body{color:var(--del-ink)}
tr.hunk{background:var(--hunk);color:#93a4bd} tr.meta{color:#606a7a}
tr.tapable td.body{cursor:pointer}
tr.tapable:active td.body{background:#1e2530}
tr.marked td.num:first-child::after{content:"●";position:absolute;left:3px;color:var(--note-line)}
.bar{border-top:1px solid var(--line);background:var(--panel);padding:10px 12px;
  display:flex;gap:8px;flex-wrap:wrap;padding-bottom:calc(10px + env(safe-area-inset-bottom))}
.bar button{flex:1 1 auto;min-height:var(--tap);padding:0 14px;border:1px solid var(--line);
  border-radius:10px;background:#1b2029;cursor:pointer}
.bar button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.cmt{background:var(--note);border-left:3px solid var(--note-line);padding:8px 10px;margin:8px 12px;
  border-radius:0 8px 8px 0;font-size:13px}
.cmt .where{color:var(--note-line);font-family:ui-monospace,monospace;font-size:12px}
.cmt button{float:right;background:none;border:0;color:var(--dim);font-size:18px;
  min-width:var(--tap);min-height:32px;cursor:pointer}
#note{width:calc(100% - 24px);margin:0 12px 10px;background:#12151b;border:1px solid var(--line);
  border-radius:10px;padding:10px;resize:vertical}
#sheet{position:fixed;inset:auto 0 0 0;background:var(--panel);border-top:1px solid var(--line);
  border-radius:16px 16px 0 0;padding:14px 14px calc(14px + env(safe-area-inset-bottom));
  transform:translateY(110%);transition:transform .18s ease;z-index:20;box-shadow:0 -12px 40px #0008}
#sheet.up{transform:translateY(0)}
#sheet .ctx{font:12px/1.5 ui-monospace,monospace;color:var(--dim);background:#12151b;
  border:1px solid var(--line);border-radius:8px;padding:8px;margin-bottom:10px;
  max-height:84px;overflow:auto;white-space:pre-wrap}
#sheet textarea{width:100%;min-height:88px;background:#12151b;border:1px solid var(--line);
  border-radius:10px;padding:10px;resize:vertical}
#sheet .acts{display:flex;gap:8px;margin-top:10px}
#sheet .acts button{flex:1;min-height:var(--tap);border-radius:10px;border:1px solid var(--line);
  background:#1b2029;cursor:pointer}
#sheet .acts button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.back{display:none;background:none;border:0;color:var(--accent);min-width:var(--tap);
  min-height:var(--tap);font-size:22px;cursor:pointer;margin:-8px 0 -8px -6px}
#toast{position:fixed;left:50%;bottom:24px;transform:translate(-50%,20px);opacity:0;
  background:#1b2029;border:1px solid var(--line);border-radius:10px;padding:10px 16px;
  transition:.2s;z-index:30;pointer-events:none;max-width:88vw}
#toast.show{opacity:1;transform:translate(-50%,0)}
#err{display:none;margin:10px 12px;padding:10px;border-radius:8px;background:#2b1618;
  color:#ff9aa2;font:12px/1.5 ui-monospace,monospace;white-space:pre-wrap}
@media (max-width:900px){
  #app{display:block;height:auto;min-height:100%}
  .pane{width:auto!important;border-right:0;min-height:100vh;display:none}
  .pane.show{display:flex}
  .scroll{overflow:visible;flex:none}
  .back{display:block}
  table.diff{font-size:12px}
  td.num{min-width:32px;padding:1px 4px}
}
</style>

<div id=app>
  <section class="pane show" id=pane-tasks>
    <div class=head>
      <div class=grow><h2 data-t=tasks>задачі</h2></div>
      <button class=lang id=lang onclick=toggleLang()>EN</button>
    </div>
    <div id=err></div>
    <div class=scroll id=tasks><div class=empty data-t=loading>читаю…</div></div>
  </section>

  <section class=pane id=pane-files>
    <div class=head><button class=back onclick="go('tasks')">&lsaquo;</button>
      <div class=grow><h2 data-t=files>файли</h2><div class=sub id=files-sub></div></div></div>
    <div class=scroll id=files></div>
    <div id=comments></div>
    <textarea id=note rows=2></textarea>
    <div class=bar>
      <button class=primary id=btn-send onclick=send()></button>
      <button id=btn-merge onclick="decide('merge')"></button>
      <button id=btn-park onclick="decide('park')"></button>
    </div>
  </section>

  <section class=pane id=pane-diff>
    <div class=head><button class=back onclick="go('files')">&lsaquo;</button>
      <div class=grow><h2 id=diff-name>diff</h2><div class=sub id=diff-sub></div></div></div>
    <div class=scroll id=diff><div class=empty data-t=pickfile>виберіть файл</div></div>
  </section>
</div>

<div id=sheet>
  <div class=ctx id=sheet-ctx></div>
  <textarea id=sheet-text></textarea>
  <div class=acts>
    <button onclick=closeSheet() id=sheet-cancel></button>
    <button class=primary onclick=saveComment() id=sheet-add></button>
  </div>
</div>
<div id=toast></div>

<script>
const DICT = {
  uk: {tasks:"задачі", files:"файли", pickfile:"виберіть файл", loading:"читаю…",
       nobranch:"без гілки", notasks:"задач немає", nochanges:"змін немає",
       open:"відкритих", uncommitted:"не закомічено", inbranch:"у гілці",
       send:"надіслати в задачу", sendn:"надіслати ({n})", merge:"злити", park:"лишити гілку",
       notePh:"загальне повідомлення (не обов'язково)", sheetPh:"що тут не так?",
       cancel:"скасувати", add:"додати", added:"коментар додано",
       sent:"передано в задачу", failed:"не вийшло: {e}", decided:"рішення передано містку",
       askMerge:"Злити гілку в master?", askPark:"Лишити гілку й відпустити проект?",
       delLine:"видалений рядок {n}", newLine:"рядок {n}", loadFail:"не завантажилось: {e}"},
  en: {tasks:"tasks", files:"files", pickfile:"pick a file", loading:"loading…",
       nobranch:"no branch", notasks:"no tasks", nochanges:"no changes",
       open:"open", uncommitted:"uncommitted", inbranch:"in branch",
       send:"send to task", sendn:"send ({n})", merge:"merge", park:"keep branch",
       notePh:"general message (optional)", sheetPh:"what is wrong here?",
       cancel:"cancel", add:"add", added:"comment added",
       sent:"sent to the task", failed:"failed: {e}", decided:"decision passed to the bridge",
       askMerge:"Merge the branch into master?", askPark:"Keep the branch and release the project?",
       delLine:"removed line {n}", newLine:"line {n}", loadFail:"failed to load: {e}"}
};
let lang = localStorage.getItem("reviewLang") || "uk";
const t = (key, vars) => {
  let out = (DICT[lang] && DICT[lang][key]) || DICT.uk[key] || key;
  if (vars) for (const k in vars) out = out.split("{" + k + "}").join(vars[k]);
  return out;
};

const mobile = () => window.matchMedia("(max-width:900px)").matches;
const $ = id => document.getElementById(id);
const esc = s => (s || "").replace(/[&<>]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
const NL = String.fromCharCode(10);
let cur=null, curBranch="", curProject="", curFile="", pending=null, marks=new Set();

async function get(url){
  const r = await fetch(url);
  if(!r.ok) throw new Error(r.status + " " + url);
  return r.json();
}
const post = (url, body) => fetch(url, {method:"POST", body: JSON.stringify(body)}).then(r => r.json());

function fail(e){
  const box = $("err");
  box.style.display = "block";
  box.textContent = t("loadFail", {e: (e && e.message) || e});
}

function applyLang(){
  document.documentElement.lang = lang;
  $("lang").textContent = lang === "uk" ? "EN" : "UK";
  document.querySelectorAll("[data-t]").forEach(el => { el.textContent = t(el.dataset.t); });
  $("note").placeholder = t("notePh");
  $("sheet-text").placeholder = t("sheetPh");
  $("sheet-cancel").textContent = t("cancel");
  $("sheet-add").textContent = t("add");
  $("btn-merge").textContent = t("merge");
  $("btn-park").textContent = t("park");
  $("btn-send").textContent = t("send");
}
function toggleLang(){
  lang = lang === "uk" ? "en" : "uk";
  localStorage.setItem("reviewLang", lang);
  applyLang();
  boot().then(() => { if(cur) refreshTask(); });
}

function toast(text){
  const box = $("toast");
  box.textContent = text;
  box.classList.add("show");
  setTimeout(() => box.classList.remove("show"), 2600);
}

function go(pane){
  const panes = ["tasks","files","diff"];
  if(!mobile()){ panes.forEach(p => $("pane-" + p).classList.add("show")); return; }
  panes.forEach(p => $("pane-" + p).classList.toggle("show", p === pane));
  window.scrollTo(0, 0);
}

let TASKS = [];
async function boot(){
  applyLang();
  if(!mobile()) go();
  try {
    TASKS = await get("/api/tasks");
  } catch(e){ fail(e); return; }
  $("err").style.display = "none";
  $("tasks").innerHTML = TASKS.length ? TASKS.map(task => {
    const branch = task.branch ? "<span class=tag>" + esc(task.branch) + "</span>"
                              : "<span class='tag wip'>" + t("nobranch") + "</span>";
    const left = (task.left !== null && task.left !== undefined) ? " · " + task.left + " " + t("open") : "";
    return "<div class=row data-cid='" + task.cid + "'><b>" + esc(task.title) + "</b>" +
           "<div class=meta>" + branch + esc(task.projects.join(", ")) + left + "</div></div>";
  }).join("") : "<div class=empty>" + t("notasks") + "</div>";
  document.querySelectorAll("#tasks .row").forEach(el => {
    el.onclick = () => pickTask(el.dataset.cid, el);
  });
  // Посилання з чату несе задачу: відкриваємо її одразу, інакше кнопка економить дотик і додає інший.
  const want = new URLSearchParams(location.search).get("cid");
  if (want && !cur) {
    const rows = Array.prototype.slice.call(document.querySelectorAll("#tasks .row"));
    const el = rows.filter(x => x.dataset.cid.indexOf(want) === 0)[0];
    if (el) pickTask(el.dataset.cid, el);
  }
}

async function pickTask(cid, el){
  cur = cid; curFile = "";
  document.querySelectorAll("#tasks .row").forEach(x => x.classList.toggle("on", x === el));
  const task = TASKS.find(x => x.cid.indexOf(cid) === 0) || {};
  curBranch = task.branch || "";
  $("files-sub").textContent = curBranch || t("nobranch");
  await refreshTask();
  go("files");
}

async function refreshTask(){
  let files = [];
  try { files = await get("/api/files?cid=" + cur); } catch(e){ fail(e); return; }
  $("files").innerHTML = files.length ? files.map(f => {
    const state = f.state === "не закомічено" ? t("uncommitted") : t("inbranch");
    const wip = f.state === "не закомічено" ? " wip" : "";
    return "<div class=row data-p='" + f.project + "' data-f='" + esc(f.path) + "'>" +
           "<b>" + esc(f.path.split("/").pop()) + "</b><div class=meta>" +
           "<span class='tag" + wip + "'>" + state + "</span>" + esc(f.mark) + " · " + esc(f.path) +
           "</div></div>";
  }).join("") : "<div class=empty>" + t("nochanges") + "</div>";
  document.querySelectorAll("#files .row").forEach(x => {
    x.onclick = () => openFile(x.dataset.p, x.dataset.f, x);
  });
  await loadComments();
}

async function openFile(project, path, el){
  curProject = project; curFile = path;
  document.querySelectorAll("#files .row").forEach(x => x.classList.toggle("on", x === el));
  $("diff-name").textContent = path.split("/").pop();
  $("diff-sub").textContent = path;
  $("diff").innerHTML = "<div class=empty>" + t("loading") + "</div>";
  go("diff");
  let rows = [];
  try {
    rows = await get("/api/diff?cid=" + cur + "&project=" + encodeURIComponent(project) +
                     "&file=" + encodeURIComponent(path));
  } catch(e){ fail(e); return; }
  const body = rows.map(r => {
    const side = r.kind === "del" ? "old" : "new";
    const line = r.kind === "del" ? r.old : r.new;
    const can = ["add","del","ctx"].indexOf(r.kind) >= 0;
    const key = path + "|" + side + "|" + line;
    const attrs = can ? " data-side='" + side + "' data-line='" + line + "'" : "";
    const cls = r.kind + (can ? " tapable" : "") + (marks.has(key) ? " marked" : "");
    return "<tr class='" + cls + "'" + attrs + "><td class=num>" + (r.old === null ? "" : r.old) +
           "</td><td class=num>" + (r.new === null ? "" : r.new) + "</td><td class=body>" +
           esc(r.text) + "</td></tr>";
  }).join("");
  $("diff").innerHTML = "<table class=diff>" + body + "</table>";
  document.querySelectorAll("#diff tr.tapable").forEach(tr => {
    tr.onclick = () => openSheet(tr.dataset.side, Number(tr.dataset.line),
                                 tr.querySelector(".body").textContent);
  });
}

function openSheet(side, line, text){
  pending = {side: side, line: line};
  const where = side === "old" ? t("delLine", {n: line}) : t("newLine", {n: line});
  $("sheet-ctx").textContent = where + " · " + curFile + NL + text;
  $("sheet-text").value = "";
  $("sheet").classList.add("up");
  setTimeout(() => $("sheet-text").focus(), 180);
}
function closeSheet(){ $("sheet").classList.remove("up"); pending = null; }

async function saveComment(){
  const text = $("sheet-text").value.trim();
  if(!text){ closeSheet(); return; }
  await post("/api/comment", {cid: cur, project: curProject, file: curFile,
                              side: pending.side, line: pending.line, text: text});
  marks.add(curFile + "|" + pending.side + "|" + pending.line);
  const rows = Array.prototype.slice.call(document.querySelectorAll("#diff tr.tapable"));
  const tr = rows.filter(x => x.dataset.side === pending.side &&
                              Number(x.dataset.line) === pending.line)[0];
  if(tr) tr.classList.add("marked");
  closeSheet();
  await loadComments();
  toast(t("added"));
}

async function loadComments(){
  let data = {comments: [], note: ""};
  try { data = await get("/api/comments?cid=" + cur); } catch(e){ fail(e); }
  const list = data.comments || [];
  marks = new Set(list.map(c => c.file + "|" + c.side + "|" + c.line));
  $("comments").innerHTML = list.map((c, i) =>
    "<div class=cmt><button onclick='drop(" + i + ")'>&times;</button>" +
    "<div class=where>" + esc(c.file) + ":" + (c.side === "old" ? "&minus;" : "+") + c.line + "</div>" +
    esc(c.text) + "</div>").join("");
  $("note").value = data.note || "";
  $("btn-send").textContent = list.length ? t("sendn", {n: list.length}) : t("send");
}

async function drop(index){ await post("/api/comment/drop", {cid: cur, index: index}); await loadComments(); }

async function send(){
  const r = await post("/api/send", {cid: cur, note: $("note").value});
  toast(r.ok ? t("sent") : t("failed", {e: r.error || "?"}));
  if(r.ok) await loadComments();
}

async function decide(action){
  if(!confirm(action === "merge" ? t("askMerge") : t("askPark"))) return;
  const r = await post("/api/decide", {cid: cur, action: action});
  toast(r.ok ? t("decided") : t("failed", {e: r.error || "?"}));
}

window.addEventListener("resize", () => { if(!mobile()) go(); });
window.addEventListener("error", e => fail(e.error || e.message));
boot();
</script>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):                                     # noqa: A003
        return

    def _json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except Exception:                                              # noqa: BLE001
            return {}

    def do_GET(self):                                                  # noqa: N802
        parts = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parts.query)
        if parts.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parts.path == "/api/tasks":
            return self._json(tasks())
        cid = (query.get("cid") or [""])[0]
        task = task_by_cid(cid) if cid else None
        if parts.path == "/api/files":
            return self._json(changed_files(task) if task else [])
        if parts.path == "/api/diff":
            project = (query.get("project") or [""])[0]
            path = (query.get("file") or [""])[0]
            branch = (task or {}).get("branch") or ""
            return self._json(diff_rows(project, path, branch))
        if parts.path == "/api/comments":
            return self._json(load_draft(task["cid"]) if task else {"comments": [], "note": ""})
        return self._json({"error": "не знаю такого шляху"}, 404)

    def do_POST(self):                                                 # noqa: N802
        parts = urllib.parse.urlparse(self.path)
        data = self._body()
        task = task_by_cid(str(data.get("cid") or ""))
        if not task:
            return self._json({"ok": False, "error": "задачу не знайшов"}, 400)
        cid = task["cid"]
        draft = load_draft(cid)
        if parts.path == "/api/comment":
            draft["comments"].append({
                "project": data.get("project"), "file": data.get("file"),
                "side": data.get("side"), "line": data.get("line"), "text": data.get("text"),
            })
            save_draft(cid, draft)
            return self._json({"ok": True})
        if parts.path == "/api/comment/drop":
            index = int(data.get("index") or -1)
            if 0 <= index < len(draft["comments"]):
                draft["comments"].pop(index)
                save_draft(cid, draft)
            return self._json({"ok": True})
        if parts.path == "/api/send":
            draft["note"] = data.get("note") or ""
            if not draft["comments"] and not draft["note"].strip():
                return self._json({"ok": False, "error": "нема чого надсилати"})
            os.makedirs(REVIEW_DIR, exist_ok=True)
            payload = {"cid": cid, "branch": task.get("branch"), "title": task.get("title"),
                       "comments": draft["comments"], "note": draft["note"]}
            with open(os.path.join(REVIEW_DIR, "%s.json" % cid), "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=1)
            save_draft(cid, {"comments": [], "note": ""})
            return self._json({"ok": True})
        if parts.path == "/api/decide":
            action = str(data.get("action") or "")
            if action not in ("merge", "park"):
                return self._json({"ok": False, "error": "невідома дія"})
            os.makedirs(REVIEW_DIR, exist_ok=True)
            with open(os.path.join(REVIEW_DIR, "%s.decision.json" % cid), "w", encoding="utf-8") as fh:
                json.dump({"cid": cid, "action": action, "branch": task.get("branch")}, fh,
                          ensure_ascii=False)
            return self._json({"ok": True})
        return self._json({"error": "не знаю такого шляху"}, 404)


if __name__ == "__main__":
    os.makedirs(DRAFT_DIR, exist_ok=True)
    print("рев'ю на порту %d, проекти з %s" % (PORT, PROJECTS_ROOT), flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
