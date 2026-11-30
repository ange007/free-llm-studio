"""The local new project's optional initial branch (2026-11-27).

The local (`preview` / `create`) source of the panel's new-project door takes an optional `branch`: the preview shows the initial branch of
the repository it would make, the confirm digest is that plan's only (a create bound to another branch is stale), and `git init` starts the
repository on it. Omitted, empty or `main` keeps the old default - the panel's old form and the temporary door that sends no branch keep their
shape. A name git may not start a ref with is refused `bad_branch` before anything is written; adopt's plans keep their old digest. Real
scratch git repositories, no host.
"""
import hashlib
import json
import os
import re
import subprocess
import types

import conftest  # noqa: F401
import rigconf
import rigcore.common.newproject as newproject
import rigcore.panel.projectnew as projectnew

HERE = os.path.dirname(os.path.abspath(__file__))
RIGCORE = os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore")


def _git(repo, *args):
    return subprocess.run(["git", "-c", "safe.directory=" + str(repo), "-C", str(repo)] + list(args), capture_output=True, text=True, timeout=30)


def _branch_of(repo):
    return _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def _panel(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    root.mkdir()
    goals = tmp_path / "goals"
    monkeypatch.setattr(projectnew, "_legacy_panel", types.SimpleNamespace(PROJECTS_ROOT=str(root), SNAP_DIR=str(goals), known_projects=lambda: [], _CACHE={}))
    monkeypatch.setattr(projectnew._config, "rig_setting", lambda key, default: default)
    monkeypatch.setattr(projectnew._config, "goal_dir", lambda: str(goals))
    monkeypatch.setattr(projectnew._settings, "get", lambda key: 45)
    conf = tmp_path / "rig.conf"                       # a new project starts on the task store, and the store-projects setting goes through this one
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    for key in ("RIG_TASKS_STORE_PROJECTS", "RIG_TASKS_HISTORY_PROJECTS"):
        monkeypatch.delenv(key, raising=False)
    calls = []
    host = types.SimpleNamespace(record_project=lambda *a: calls.append(a))
    return root, host, calls


# ------------------------------------------------------------------ the common layer: the plan is the choice

def test_omitted_empty_and_main_branches_are_the_same_default(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    plain = newproject.plan(str(root), "shop-api")
    assert plain["branch"] == "main" and plain["refused"] == ""
    for given in (None, "", "   ", "main"):
        same = newproject.plan(str(root), "shop-api", branch=given)
        assert same["branch"] == "main" and same["digest"] == plain["digest"], given
    made, why = newproject.create(str(root), "shop-api", plain["digest"])
    assert why == "" and made["branch"] == "main" and _branch_of(root / "shop-api") == "main"


def test_a_named_branch_is_in_the_plan_and_made_by_git_init(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    shown = newproject.plan(str(root), "shop-api", branch="release/2026")
    assert shown["branch"] == "release/2026" and shown["refused"] == ""
    assert shown["digest"] != newproject.plan(str(root), "shop-api")["digest"], "the preview is the choice: another branch is another plan"
    made, why = newproject.create(str(root), "shop-api", shown["digest"], branch="release/2026")
    assert why == "" and made["branch"] == "release/2026" and made["commit"]
    folder = root / "shop-api"
    assert _branch_of(folder) == "release/2026"
    assert _git(folder, "log", "--format=%an <%ae>|%s").stdout.strip() == "owner <owner@panel>|project: shop-api"
    assert _git(folder, "remote").stdout.strip() == "", "never pushed, nothing to push to"


def test_a_create_is_bound_to_the_previewed_branch(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    with_branch = newproject.plan(str(root), "shop-api", branch="dev-1")
    plain = newproject.plan(str(root), "shop-api")
    assert newproject.create(str(root), "shop-api", with_branch["digest"]) == (None, "stale"), "no branch is not the branch previewed"
    assert newproject.create(str(root), "shop-api", plain["digest"], branch="dev-1") == (None, "stale"), "a branch is not the no-branch previewed"
    assert os.listdir(str(root)) == []
    made, why = newproject.create(str(root), "shop-api", plain["digest"])
    assert why == "" and _branch_of(root / "shop-api") == "main"


def test_a_branch_git_may_not_start_with_is_refused_before_anything_is_written(tmp_path):
    root = tmp_path / "projects"
    root.mkdir()
    for bad in ("bad name", "../escape", "a//b", "dot.", "a.b.", "x.lock", "trail/", "HEAD", "a..b", "-x", "at@{}", "x?y", "a" * 102, "/lead"):
        shown = newproject.plan(str(root), "shop-api", branch=bad)
        assert shown["refused"] == "bad_branch", bad
        assert newproject.create(str(root), "shop-api", shown["digest"], branch=bad) == (None, "bad_branch"), bad
    assert os.listdir(str(root)) == []
    for good in ("a", "2026", "main", "release/2026", "feature.x-y_z", "A1.2/3"):
        assert newproject.plan(str(root), "shop-api", branch=good)["refused"] == "", good
    assert newproject.plan(str(root), "BAD name", branch="dev-1")["refused"] == "invalid", "the name rule still comes first"


def test_the_adopt_plan_digest_keeps_its_old_shape(tmp_path):
    path = tmp_path / "shop-app"
    path.mkdir()
    (path / ".gitignore").write_text("x/\n", encoding="utf-8")
    shown = newproject.adopt_plan(str(tmp_path), "shop-app")
    expected = hashlib.sha1(json.dumps([shown["name"], shown["path"], [shown["git"], sorted(shown["add"].items())]], ensure_ascii=False,
                                       sort_keys=True).encode("utf-8")).hexdigest()[:16]
    assert shown["digest"] == expected, "adopt's confirm digest is the old payload: a preview in flight when the code moves keeps confirming"


# ------------------------------------------------------------------ the panel door

def test_the_panel_door_previews_and_makes_the_named_branch(tmp_path, monkeypatch):
    root, host, calls = _panel(tmp_path, monkeypatch)
    preview, status = projectnew.new_project({"action": "preview", "name": "shop-api", "branch": "dev-1"}, host=host)
    assert status == 200 and preview["plan"]["branch"] == "dev-1"
    made, status = projectnew.new_project({"action": "create", "name": "shop-api", "branch": "dev-1", "confirm": preview["plan"]["digest"]}, host=host)
    assert status == 200 and made["branch"] == "dev-1" and _branch_of(root / "shop-api") == "dev-1"
    assert calls == [("shop-api", {"kind": "upload"})]
    preview_main, status = projectnew.new_project({"action": "preview", "name": "other-api"}, host=host)
    assert status == 200 and preview_main["plan"]["branch"] == "main"
    got, status = projectnew.new_project({"action": "create", "name": "other-api", "branch": "dev-1", "confirm": preview_main["plan"]["digest"]}, host=host)
    assert status == 409 and got["code"] == "stale" and not (root / "other-api").exists()


def test_the_panel_door_refuses_a_bad_branch_with_its_sentence(tmp_path, monkeypatch):
    root, host, calls = _panel(tmp_path, monkeypatch)
    got, status = projectnew.new_project({"action": "preview", "name": "shop-api", "branch": "a..b"}, host=host)
    assert status == 400 and got["code"] == "bad_branch"
    assert got["error"] != "panel.newproject.bad_branch" and "shop-api" in got["error"]
    got, status = projectnew.new_project({"action": "create", "name": "shop-api", "branch": "a..b", "confirm": "whatever"}, host=host)
    assert status == 400 and got["code"] == "bad_branch"
    assert os.listdir(str(root)) == [] and calls == []


def test_the_temporary_door_without_a_branch_keeps_the_default(tmp_path, monkeypatch):
    root, host, calls = _panel(tmp_path, monkeypatch)
    request = dict(name="agent-fixture-12345678", temporary=True)      # the temporary door's shape: no branch of its own
    preview, status = projectnew.new_project(dict(request, action="preview"), host=host)
    assert status == 200 and preview["plan"]["branch"] == "main"
    made, status = projectnew.new_project(dict(request, action="create", confirm=preview["plan"]["digest"]), host=host)
    assert status == 200 and made["temporary"] and made["branch"] == "main"
    assert _branch_of(root / request["name"]) == "main" and calls == []


def test_the_bad_branch_sentence_is_in_both_catalogues():
    en, uk = {}, {}
    for language, catalogue in (("en", en), ("uk", uk)):
        with open(os.path.join(RIGCORE, "i18n", language + ".json"), encoding="utf-8") as handle:
            catalogue.update(json.load(handle))
    key = "panel.newproject.bad_branch"
    assert set(re.findall(r"{(\w+)}", en[key])) == set(re.findall(r"{(\w+)}", uk[key])) == {"name"}, key
    assert en[key] != uk[key] and not re.search(r"[\u0400-\u04FF]", en[key])
    for text in (en[key], uk[key]):
        text.format(name="x")
