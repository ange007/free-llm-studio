"""Toolchain packs, step s9: the panel's "new pack" form, the owner's card and admit (rigcore.panel.packforms).

The owner's rule (2026-10-25): form -> automatic check -> the owner's "admit". What is pinned, with the app host replaced by a recorder and
the rig repository a throwaway git one: the form is checked against the template the app host describes before anything is asked of it (a
value off the template, a name or a version already there, a pack already in the repository, a check already running: refused); the check
goes to the app host as one token that decodes to the checked values; a green result becomes ONE inbox card (kind pack, group decide) with
the diff, the size and the runs, counted on the badge; admit is one commit of the pack folder through the rig's commit path and nothing
else (no host is asked to install); a red result is no card; discard forgets.
"""
import os
import subprocess

import conftest  # noqa: F401
import pytest

import rigcore._legacy_panel as legacy_panel
import rigcore.common.config as config
import rigcore.panel.inbox as inbox
import rigcore.panel.packforms as packforms
from rigcore.common import packspec, packtemplate

PACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains")
DIGEST = "sha256:" + "e" * 64


def describe(name):
    spec = packtemplate.templates(PACKS)[name]
    return dict(packtemplate.describe(spec), problems=[])


def rendered_files(name="node", **values):
    spec = packtemplate.templates(PACKS)[name]
    clean, _ = packtemplate.check_values(spec, values)
    pins, _ = packtemplate.resolve_pins(spec, clean, fetcher=lambda want: DIGEST if "image" in want else "f" * 40)
    return packtemplate.render_pack(spec, clean, pins)


class Host:
    """The app host's `pack-check`, recorded: `list` answers its templates and installed packs, `start` and `status` what a test sets."""

    def __init__(self):
        self.calls, self.status = [], {"state": "running", "phase": "build", "log": ["== build"]}

    def __call__(self, action, name="", token="", timeout=200):
        self.calls.append((action, name, token))
        if action == "list":
            return {"templates": {t: describe(t) for t in ("node", "go", "flutter")},
                    "installed": {"node22": {"family": "node", "version": "22", "validated": True, "size_mb": 272, "budget_mb": 400,
                                             "runner": "builtin:node", "summary": "Node 22", "why": "", "at": 1}},
                    "allowlist": ["node 22", "flutter 3.44.6"], "candidates": {}}, ""
        if action == "start":
            return {"ok": True, "state": "queued", "phase": "queued"}, ""
        if action == "status":
            return dict(self.status, name=name), ""
        return {"ok": True}, ""


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def panel(tmp_path, monkeypatch):
    projects, state = tmp_path / "projects", tmp_path / "panel-state"
    repo = projects / "free-llm-studio"
    (repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "node22").mkdir(parents=True)
    (repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "node22" / "pack.toml").write_text(
        open(os.path.join(PACKS, "node22", "pack.toml"), encoding="utf-8").read(), encoding="utf-8")
    (repo / ".freellm").mkdir()
    (repo / ".freellm" / "branch").write_text("main\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    app = projects / "shop"                              # a project the node22 pack detects
    app.mkdir()
    (app / "package.json").write_text("{}")
    git(app, "init", "-q", "-b", "main")
    notes = []
    old = legacy_panel._BOUND
    legacy_panel.bind({"PROJECTS_ROOT": str(projects), "STATE_DIR": str(state), "SERVERKIT_MCP": "http://127.0.0.1:1/mcp",
                       "note_action": lambda *a, **k: notes.append(a)})
    monkeypatch.setattr(config, "DIRT_LEDGER_DIR", str(tmp_path / "dirt"))
    monkeypatch.setenv("RIG_TOOLCHAINS", PACKS)
    host = Host()
    monkeypatch.setattr(packforms, "pack_host", host)
    packforms._CACHE.clear()
    yield host, repo, notes
    legacy_panel.bind(old)
    packforms._CACHE.clear()


def test_the_page_lists_installed_and_repository_packs_the_templates_and_who_uses_a_pack(panel):
    host, _repo, _notes = panel
    got = packforms.packs_answer()
    node22 = next(p for p in got["packs"] if p["name"] == "node22")
    assert node22["where"] == "installed" and node22["validated"] is True and node22["size_mb"] == 272 and "shop" in node22["projects"]
    assert [t["name"] for t in got["templates"]] == ["flutter", "go", "node"] and got["host_error"] == ""


@pytest.mark.parametrize("data, code", [
    ({"template": "nope", "values": {"version": "26"}}, "no_template"),
    ({"template": "node", "values": {"version": "26; id"}}, "values"),
    ({"template": "node", "values": {"version": "26", "apt": ["curl"]}}, "values"),
    ({"template": "node", "values": {"version": "26", "dockerfile": "FROM x"}}, "values"),
    ({"template": "node", "values": {"version": "22"}}, "taken"),
    ({"template": "flutter", "values": {"version": "3.44.6"}}, "taken"),
])
def test_the_form_is_refused_before_the_app_host_is_asked_to_build(panel, data, code):
    host, _repo, _notes = panel
    body, status = packforms.packs_post(dict(data, action="check"), by="owner")
    assert body["ok"] is False and body["code"] == code and status >= 400
    assert [c for c in host.calls if c[0] == "start"] == []


def test_a_pack_already_in_the_repository_and_a_check_already_running_are_refused(panel):
    host, repo, _notes = panel
    (repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "go127").mkdir()
    assert packforms.packs_post({"action": "check", "template": "go", "values": {"version": "1.27.3"}})[0]["code"] == "in_repo"
    body, status = packforms.packs_post({"action": "check", "template": "node", "values": {"version": "26"}})
    assert body["ok"] and status == 200
    assert packforms.packs_post({"action": "check", "template": "node", "values": {"version": "26"}})[0]["code"] == "busy"


def test_a_check_travels_as_one_token_of_the_checked_values_and_is_followed_to_its_card(panel):
    host, repo, _notes = panel
    body, _ = packforms.packs_post({"action": "check", "template": "node", "values": {"version": "26", "apt": "make,python3"}}, by="owner")
    assert body["name"] == "node26" and body["state"] == "checking"
    action, name, token = next(c for c in host.calls if c[0] == "start")
    assert (action, name) == ("start", "node26")
    assert packtemplate.decode_form(token) == {"template": "node", "values": {"version": "26", "apt": ["python3", "make"]}}
    assert packforms.pack_inbox_cards() == []                                                     # nothing to decide while it runs
    assert packforms.pack_refresh("node26")["phase"] == "build"
    files = rendered_files("node", version="26", apt=["python3", "make"])
    host.status = {"state": "done", "ok": True, "why": "", "size_mb": 301, "files": files, "pins": {"BASE": DIGEST}, "done_at": 10,
                   "runs": [{"uid": 0, "suite": "unit", "exit": 0, "ok": True, "why": ""}, {"uid": 10001, "suite": "unit (fixture-red)", "exit": 1, "ok": True, "why": ""}]}
    record = packforms.pack_refresh("node26")
    assert record["state"] == "ready" and ("clean", "node26", "") in host.calls       # the app host forgets it once the panel holds it
    [card] = packforms.pack_inbox_cards(now=10 + 600)
    assert (card["kind"], card["group"], card["id"], card["href"]) == ("pack", "decide", "pack:node26", "/toolchains#pack-node26")
    assert card["reason"] == {"code": "pack_ready", "vars": {"name": "node26", "template": "node", "version": "26", "size": 301, "budget": 900}}
    assert [(a["key"], a["on"]) for a in card["actions"]] == [("admit_pack", True), ("discard_pack", True)]
    assert card["pack"]["files"] == len(files) and "b/devtools-stacks/app-host-scripts/toolchains/node26/Dockerfile" in card["pack"]["diff"]
    assert "+FROM node:26-slim@" + DIGEST in card["pack"]["diff"] and card["waiting_min"] == 10
    answer = inbox.inbox_answer({}, extra=[card])
    assert answer["count"] == 1 and answer["groups"]["decide"] == 1 and answer["cards"][0]["id"] == "pack:node26"


def test_admit_is_one_commit_of_the_pack_folder_and_nothing_is_installed(panel):
    host, repo, notes = panel
    packforms.packs_post({"action": "check", "template": "go", "values": {"version": "1.27.3", "target_os": "windows"}})
    files = rendered_files("go", version="1.27.3", target_os="windows")
    host.status = {"state": "done", "ok": True, "size_mb": 280, "files": files, "runs": [], "done_at": 5}
    packforms.pack_refresh("go127")
    head = git(repo, "rev-parse", "HEAD")
    body, status = packforms.packs_post({"action": "admit", "name": "go127"}, by="owner")
    assert status == 200 and body["ok"] and body["path"] == "devtools-stacks/app-host-scripts/toolchains/go127"
    assert git(repo, "rev-parse", "HEAD~1") == head and git(repo, "log", "-1", "--format=%s") == "toolchains: go127 from the go template, admitted in the panel"
    changed = git(repo, "show", "--name-only", "--format=", "HEAD").splitlines()
    assert sorted(changed) == sorted("devtools-stacks/app-host-scripts/toolchains/go127/" + rel for rel in files)
    made = packspec.read_pack(str(repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "go127"))
    assert made["run"]["params"]["target_os"]["default"] == "windows" and git(repo, "status", "--porcelain") == ""
    assert {c[0] for c in host.calls} <= {"list", "start", "status", "clean"}              # the app host was never asked to install
    assert packforms.pack_inbox_cards() == [] and packforms.pack_candidates()["go127"]["state"] == "admitted"
    assert packforms.packs_post({"action": "admit", "name": "go127"})[0]["code"] in ("not_ready", "in_repo")


def test_a_red_check_is_no_card_and_cannot_be_admitted_and_discard_forgets_it(panel):
    host, repo, _notes = panel
    packforms.packs_post({"action": "check", "template": "node", "values": {"version": "26"}})
    host.status = {"state": "done", "ok": False, "why": "fixture-red as uid 10001: exit 0 (the red fixture was green)", "files": rendered_files(), "runs": []}
    assert packforms.pack_refresh("node26")["state"] == "failed"
    assert packforms.pack_inbox_cards() == []
    assert packforms.packs_post({"action": "admit", "name": "node26"})[0]["code"] == "not_ready"
    assert packforms.packs_post({"action": "discard", "name": "node26"})[0]["ok"]
    assert "node26" not in packforms.pack_candidates() and not (repo / "devtools-stacks" / "app-host-scripts" / "toolchains" / "node26").exists()


def test_an_admit_whose_files_do_not_lint_commits_nothing(panel):
    host, repo, _notes = panel
    packforms.packs_post({"action": "check", "template": "node", "values": {"version": "26"}})
    files = dict(rendered_files(), **{"pack.toml": rendered_files()["pack.toml"].replace('budget_mb = 900', 'budget_mb = "lots"')})
    host.status = {"state": "done", "ok": True, "files": files, "runs": []}
    packforms.pack_refresh("node26")
    head = git(repo, "rev-parse", "HEAD")
    body, _ = packforms.packs_post({"action": "admit", "name": "node26"})
    assert body["code"] == "lint" and git(repo, "rev-parse", "HEAD") == head


def test_an_unreachable_app_host_is_said_and_nothing_is_started(panel, monkeypatch):
    monkeypatch.setattr(packforms, "pack_host", lambda *a, **k: (None, "the app host did not answer: refused"))
    packforms._CACHE.clear()
    body, status = packforms.packs_post({"action": "check", "template": "node", "values": {"version": "26"}})
    assert body["code"] == "host" and status == 502
    got = packforms.packs_answer()
    assert got["host_error"].startswith("the app host did not answer") and [p["where"] for p in got["packs"]] == ["in_repo"]


def test_bad_actions_are_refused():
    assert packforms.packs_post({"action": "install", "name": "node26"})[0]["code"] == "bad_action"
    assert packforms.packs_post({"action": "admit", "name": "../x"})[0]["code"] == "bad_action"
