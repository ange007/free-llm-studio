"""The panel's controls (`review-panel/taskctl.js`) run for real, in node, in both languages: the real panel.js and taskctl.js load into one vm
context with a small fake DOM and a fake `fetch`, and every dialog is walked the way a person walks it - Run (a refusal, "start anyway", a plain run),
Edit (a refusal, a save), Pause (hours; "until I resume"), Resume, and a new project (preview, change the name, confirm, an existing name). What is
asserted is what each button POSTs (the endpoint and the body the server's guards take), what the page says in uk and en, and that no raw key
reaches a person. A real browser run is `tests/tier3/test_task_controls_page.py`; this one needs only node.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

import conftest

PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel")
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed here")

HARNESS = r"""
const vm = require("node:vm"), fs = require("node:fs");
const store = {reviewLang: LANG};
const created = [], calls = [], toasts = [], asked = [], reloads = [];
const answers = {};

function Element(tag){ this.tag = tag; this.dataset = {}; this.value = ""; this.checked = false; this.hidden = false; this.className = ""; this._html = ""; this.sel = {}; this.listeners = {}; this.open = false; this.onclick = null; }
Object.defineProperty(Element.prototype, "innerHTML", {get(){ return this._html; }, set(v){ this._html = String(v); this.sel = {}; }});
Element.prototype.querySelector = function(s){ return this.sel[s] || (this.sel[s] = new Element("sel")); };
Element.prototype.querySelectorAll = function(s){
  if(s !== "button") return [];
  const out = [], re = /<button type=button data-i=(\d+)([^>]*)>([^<]*)<\/button>/g;
  let m;
  while((m = re.exec(this._html))){
    const key = "button#" + m[1];
    const b = this.sel[key] || (this.sel[key] = Object.assign(new Element("button"), {dataset: {i: m[1]}}));
    b.cls = (/class=(\w+)/.exec(m[2]) || [])[1] || "";
    b.label = m[3];
    out.push(b);
  }
  return out;
};
Element.prototype.addEventListener = function(name, fn){ (this.listeners[name] = this.listeners[name] || []).push(fn); };
Element.prototype.appendChild = function(){};
Element.prototype.remove = function(){};
Element.prototype.focus = function(){};
Element.prototype.showModal = function(){ this.open = true; };
Element.prototype.close = function(){ this.open = false; (this.listeners.close || []).forEach(fn => fn()); };

const fakeDocument = {getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], activeElement: null, body: new Element("body"),
                      createElement: tag => { const e = new Element(tag); created.push(e); return e; }};
const context = {
  console,
  document: fakeDocument,
  localStorage: {getItem: k => (Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; }},
  location: {hash: "", pathname: "/", search: ""},
  history: {replaceState: () => {}},
  fetch: async (url, init) => {
    const method = (init && init.method) || "GET";
    const body = init && init.body ? JSON.parse(init.body) : null;
    calls.push({method, url, body});
    const key = method + " " + url.split("?")[0];
    const answer = typeof answers[key] === "function" ? answers[key](body) : answers[key];
    return {ok: true, status: 200, json: async () => answer};
  },
};
context.global = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(PANEL, "utf-8"), context, {filename: PANEL});
context.document = fakeDocument;                              // panel.js's own bare-node shim has just replaced it with one that makes nothing
vm.runInContext("lang = " + JSON.stringify(LANG), context);   // ...and read the language from its own empty storage
vm.runInContext(fs.readFileSync(CTL, "utf-8"), context, {filename: CTL});
context.toast = text => { toasts.push(text); };
context.ask = async spec => { asked.push(spec); return true; };
const T = vm.runInContext("TaskCtl", context);
const dict = vm.runInContext("DICT", context);

const last = () => created[created.length - 1];
const buttons = d => d.querySelector("[data-acts]").querySelectorAll("button");
const field = (d, name) => d.querySelector("[data-f=" + name + "]");
const body = d => d.querySelector("[data-body]").innerHTML;
const said = d => d.querySelector("[data-said]").innerHTML;
const pair = d => buttons(d).map(b => [b.cls, b.label]);
const opts = {reload: () => reloads.push(1)};

(async () => {
  const out = {keys: {uk: Object.keys(dict.uk).filter(k => k.startsWith("tc_")), en: Object.keys(dict.en).filter(k => k.startsWith("tc_"))}};
  const held = {who: "owner", why: "by hand", until: 4e9, indefinite: false};
  out.buttons = {
    plain: T.taskButtons("demo", "t1", null, {}),
    held: T.taskButtons("demo", "t1", held, {}),
    open: T.taskButtons("demo", "t1", {who: "owner", why: "", until: 4e9, indefinite: true}, {}),
    wide: T.taskButtons("demo", "t1", {who: "owner", until: 4e9, indefinite: true}, {scope: "project", quiet: true}),
    working: T.taskButtons("demo", "t1", null, {working: true}),
    closed: T.taskButtons("demo", "t1", null, {open: false}),
    project: T.projectButtons("demo", {who: "owner", why: "freeze", until: 4e9, indefinite: true}),
    projectFree: T.projectButtons("demo", null),
  };

  answers["POST /api/dash/task"] = {ok: true};
  answers["POST /api/dash/project"] = {ok: true};
  await T.pause("demo", "t1", opts);
  let d = last();
  field(d, "why").value = "by hand"; field(d, "hours").value = "3"; field(d, "mode").value = "hours";
  await buttons(d)[1].onclick();
  out.pauseTask = {call: calls[calls.length - 1], closed: !d.open, reloads: reloads.length, toast: toasts[toasts.length - 1]};

  await T.pause("demo", "", opts);
  d = last();
  field(d, "mode").value = "open"; field(d, "mode").onchange(); field(d, "rooms").checked = true;
  out.hoursHidden = d.querySelector("[data-hours]").hidden;
  await buttons(d)[1].onclick();
  out.pauseProject = {call: calls[calls.length - 1], toast: toasts[toasts.length - 1]};

  await T.resume("demo", "", opts);
  out.resumeProject = {call: calls[calls.length - 1], asked: asked[asked.length - 1].target};
  await T.resume("demo", "t1", opts);
  out.resumeTask = {call: calls[calls.length - 1], reloads: reloads.length};

  answers["GET /api/dash/run-options"] = {ok: true, gates: [{gate: "paused", ok: true, why: "", override: ""}, {gate: "hold", ok: false, why: "parked for the owner (empty)", override: "clear", kind: "empty"}],
                                        lanes: ["code", "strong"], default_lane: "code", default_why: "the task's own rung"};
  await T.runNow("demo", "t1", opts);
  d = last();
  out.runRefused = {body: body(d), said: said(d), buttons: pair(d)};
  field(d, "lane").value = "strong";
  answers["POST /api/dash/task"] = {ok: false, gate: "preflight", error: "demo is not a git repository", override: ""};
  await buttons(d)[1].onclick();
  out.runAnyway = {call: calls[calls.length - 1], after: body(d), buttons: pair(d), open: d.open};

  answers["GET /api/dash/run-options"] = {ok: true, gates: [{gate: "paused", ok: true, why: "", override: ""}], lanes: ["code"], default_lane: "", default_why: ""};
  await T.runNow("demo", "t2", opts);
  d = last();
  out.runPlain = {buttons: pair(d), gate: /class=gate/.test(body(d)), lanes: (body(d).match(/<option/g) || []).length};
  answers["POST /api/dash/task"] = {ok: true, cid: "abcdef12-0000"};
  await buttons(d)[1].onclick();
  out.runStarted = {call: calls[calls.length - 1], closed: !d.open, toast: toasts[toasts.length - 1], reloads: reloads.length};

  answers["GET /api/dash/task-edit"] = {ok: true, project: "demo", task: "t1", state: "queue", path: "docs/TASKS/t1.md", title: "First", goal: "Do it.\n\n- [ ] one", acceptance: "it works", severity: "minor",
                                      depends_on: ["a"], severities: ["critical", "major", "moderate", "minor"], states: ["queue", "proposed", "done", "rejected"], others: ["a", "b"]};
  await T.edit("demo", "t1", opts);
  d = last();
  out.editForm = body(d);
  field(d, "title").value = "First, renamed"; field(d, "goal").value = "Do it.\n\n- [ ] one"; field(d, "acceptance").value = "it works"; field(d, "severity").value = "minor";
  field(d, "depends_on").value = "a, b"; field(d, "to").value = "rejected"; field(d, "note").value = "";
  field(d, "to").onchange();
  out.noteShown = !d.querySelector("[data-note]").hidden;
  answers["POST /api/dash/task-edit"] = {ok: false, code: "need_reason", values: {}, error: "A rejection needs its reason."};
  await buttons(d)[1].onclick();
  out.editRefused = {said: said(d), open: d.open, call: calls[calls.length - 1]};
  field(d, "note").value = "measured: no";
  answers["POST /api/dash/task-edit"] = {ok: true, commit: "abc123def456", state: "rejected"};
  await buttons(d)[1].onclick();
  out.editSaved = {call: calls[calls.length - 1], closed: !d.open, toast: toasts[toasts.length - 1]};

  answers["POST /api/dash/new-project"] = b => (b.action === "preview"
    ? {ok: true, plan: {name: "shop-api", path: "/p/shop-api", files: [{path: "README.md"}, {path: ".gitignore"}], branch: "main", digest: "abc"}, not_done: ["hooks", "suite", "stack", "automation"], automation: "off"}
    : {ok: true, name: "shop-api", path: "/p/shop-api", commit: "c0ffee"});
  T.newProject(opts);
  d = last();
  field(d, "name").value = "shop-api";
  await buttons(d)[1].onclick();
  out.npPlan = {plan: d.querySelector("[data-plan]").innerHTML, buttons: pair(d), call: calls[calls.length - 1]};
  field(d, "name").oninput();
  out.npReset = {plan: d.querySelector("[data-plan]").innerHTML, buttons: pair(d)};
  await buttons(d)[1].onclick();
  await buttons(d)[1].onclick();
  out.npCreated = {call: calls[calls.length - 1], closed: !d.open, toast: toasts[toasts.length - 1]};
  answers["POST /api/dash/new-project"] = {ok: false, code: "exists", values: {name: "demo"}, error: "demo already exists"};
  T.newProject(opts);
  d = last();
  field(d, "name").value = "demo";
  await buttons(d)[1].onclick();
  out.npExists = {said: said(d), plan: d.querySelector("[data-plan]").innerHTML};
  console.log(JSON.stringify(out));
})().catch(error => { console.error(error && error.stack || String(error)); process.exit(1); });
"""

WORDS = {
    "uk": {"cancel": "скасувати", "run": "запустити", "anyway": "запустити попри це", "preview": "переглянути", "create": "створити", "open": "без строку",
           "need_reason": "Для відхилення потрібна причина.", "exists": "demo уже є", "resume_project": "відновити проєкт"},
    "en": {"cancel": "cancel", "run": "run", "anyway": "start anyway", "preview": "preview", "create": "create", "open": "no end",
           "need_reason": "A rejection needs its reason.", "exists": "demo already exists", "resume_project": "resume the project"},
}


def _walk(lang):
    script = "const PANEL = %s, CTL = %s, LANG = %s;\n%s" % (json.dumps(os.path.join(PANEL, "panel.js")), json.dumps(os.path.join(PANEL, "taskctl.js")), json.dumps(lang), HARNESS)
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, "node failed:\n%s\n%s" % (done.stdout[-1500:], done.stderr[-3000:])
    return json.loads(done.stdout.strip().splitlines()[-1])


@needs_node
def test_taskctl_is_valid_javascript_and_panel_pages_load_it():
    done = subprocess.run(["node", "--check", os.path.join(PANEL, "taskctl.js")], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr


@needs_node
@pytest.mark.parametrize("lang", ["uk", "en"])
def test_every_dialog_posts_what_the_servers_guards_take_and_speaks_the_language(lang):
    out, words = _walk(lang), WORDS[lang]
    assert not re.search(r"\btc_\w+", json.dumps({k: v for k, v in out.items() if k != "keys"}, ensure_ascii=False)), "a raw key reached a person"
    assert sorted(out["keys"]["uk"]) == sorted(out["keys"]["en"]), "one label list in both languages"
    shown = out["buttons"]
    assert [shown["plain"].count("data-tc=" + act) for act in ("run", "edit", "pause", "resume")] == [1, 1, 1, 0] and "data-held" not in shown["plain"]
    assert "data-tc=resume" in shown["held"] and "UTC" in shown["held"] and "by hand" in shown["held"] and "owner" in shown["held"] and words["open"] not in shown["held"]
    assert "data-tc=resume" in shown["open"] and words["open"] in shown["open"] and "UTC" not in shown["open"]
    assert "data-task=''" in shown["wide"][shown["wide"].index("data-tc=resume"):] and words["resume_project"] in shown["wide"] and "data-held" not in shown["wide"], "a project's pause is given back by the project"
    assert shown["working"].count(" disabled") == 2 and "data-tc=pause" in shown["working"] and "disabled" not in shown["working"][shown["working"].index("data-tc=pause"):], "run and edit are off while a room works; the brake is not"
    assert "data-tc=run" not in shown["closed"] and "data-tc=pause" not in shown["closed"] and "data-tc=edit" in shown["closed"]
    assert "class=pctl" in shown["project"] and "data-tc=resume" in shown["project"] and words["open"] in shown["project"] and "freeze" in shown["project"]
    assert "data-tc=pause" in shown["projectFree"] and "data-held" not in shown["projectFree"]

    assert out["pauseTask"]["call"] == {"method": "POST", "url": "/api/dash/task", "body": {"action": "hold", "project": "demo", "who": "owner", "why": "by hand", "hours": "3", "task": "t1"}}
    assert out["pauseTask"]["closed"] and out["pauseTask"]["reloads"] == 1 and "t1" in out["pauseTask"]["toast"]
    assert out["hoursHidden"] is True
    assert out["pauseProject"]["call"] == {"method": "POST", "url": "/api/dash/project", "body": {"action": "hold", "project": "demo", "who": "owner", "why": "", "indefinite": True, "pause_rooms": True}}, \
        "no hours, `indefinite`, and nothing that names the automation level"
    assert out["resumeProject"]["call"] == {"method": "POST", "url": "/api/dash/project", "body": {"action": "release", "project": "demo"}} and out["resumeProject"]["asked"] == "demo"
    assert out["resumeTask"]["call"]["body"] == {"action": "release", "project": "demo", "task": "t1"} and out["resumeTask"]["call"]["url"] == "/api/dash/task" and out["resumeTask"]["reloads"] == 4

    refused = out["runRefused"]
    assert "class=gate" in refused["body"] and "parked for the owner" in refused["body"] and "strong" in refused["body"] and "cleared_on" in refused["said"]
    assert refused["buttons"] == [["", words["cancel"]], ["danger", words["anyway"]]], "start anyway, because the park has the dispatcher's own override"
    assert out["runAnyway"]["call"] == {"method": "POST", "url": "/api/dash/task", "body": {"action": "dispatch", "project": "demo", "task": "t1", "lane": "strong", "override": "clear"}}
    assert "demo is not a git repository" in out["runAnyway"]["after"] and out["runAnyway"]["buttons"] == [["", words["cancel"]]] and out["runAnyway"]["open"] is True, \
        "the next gate refused: it is named, and offers no override"
    assert out["runPlain"] == {"buttons": [["", words["cancel"]], ["go", words["run"]]], "gate": False, "lanes": 2}
    assert out["runStarted"]["call"]["body"] == {"action": "dispatch", "project": "demo", "task": "t2"} and out["runStarted"]["closed"] and "abcdef12" in out["runStarted"]["toast"]

    assert "value='First'" in out["editForm"] and "Do it." in out["editForm"] and "value='a'" in out["editForm"] and "docs/TASKS/t1.md" in out["editForm"] and out["noteShown"] is True
    assert out["editRefused"]["said"] == words["need_reason"] and out["editRefused"]["open"] is True
    assert out["editRefused"]["call"]["body"] == {"project": "demo", "task": "t1", "title": "First, renamed", "goal": "Do it.\n\n- [ ] one", "acceptance": "it works", "severity": "minor",
                                                  "depends_on": "a, b", "to": "rejected", "note": ""}
    assert out["editSaved"]["call"]["body"]["note"] == "measured: no" and out["editSaved"]["closed"] and "t1" in out["editSaved"]["toast"]

    assert out["npPlan"]["call"] == {"method": "POST", "url": "/api/dash/new-project", "body": {"action": "preview", "name": "shop-api"}}
    assert "/p/shop-api" in out["npPlan"]["plan"] and "README.md, .gitignore" in out["npPlan"]["plan"] and "oh-hooks-apply" in out["npPlan"]["plan"]
    assert out["npPlan"]["buttons"] == [["", words["cancel"]], ["go", words["create"]]]
    assert out["npReset"] == {"plan": "", "buttons": [["", words["cancel"]], ["go", words["preview"]]]}, "another name is another plan: previewed again before it can be confirmed"
    assert out["npCreated"]["call"] == {"method": "POST", "url": "/api/dash/new-project", "body": {"action": "create", "name": "shop-api", "confirm": "abc"}} and out["npCreated"]["closed"]
    assert out["npExists"]["said"].startswith(words["exists"]) and out["npExists"]["plan"] == "", "an existing name is said, never planned"
