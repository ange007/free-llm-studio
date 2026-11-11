"""The last "decided in more than one place" rules of the rig (audit 2026-11-11): each question has ONE owner, and a ratchet keeps a copy from coming back.

1. lane roles: `rigcore.common.laneroles` (the core's published `lane_roles` first, the rig's fallback lists after it);
2. lane membership: `gateway.lane_deployments` / `gateway.model_info` (the running gateway; the mirrored config only offline);
3. "costs": a gateway row's flag is `costs` (price class not free), not the core's `paid` (a paid account);
4. the base branch: `rigcore.common.basebranch` (changelog, split, the room preflight, rig_origin);
5. is a project a library: `projectkind.LIBRARY_ROOTS` / `is_library` (the value lives in packspec, which the app host loads too);
6. the learned-limit age the panel reads is the core's;
8. which tests a project runs: the toolchain packs (`packspec.php_runners`, `package`, `runners_of`), asked by the scout and the measurement plan;
9. `canvas-apply --check` compares the suffix and the rendered workspace skill too.
"""
import ast
import json
import os
import re
import subprocess

import conftest

import rigcore.common.basebranch as basebranch
import rigcore.common.checkplan as checkplan
import rigcore.common.laneroles as laneroles
import rigcore.common.measure as measure
import rigcore.common.packspec as packspec
import rigcore.common.projectkind as projectkind
import rigcore.dispatcher.knobs as knobs
import rigcore.dispatcher.laneread as laneread
import rigcore.gateway as gateway
import rigcore.panel.allmodels as allmodels
import rigcore.panel.models as models
import rigcore.panel.providers as providers
import rigcore.panel.provider_state as provider_state
import rigcore.records as records
import rigcore.review.independence as independence
import rigcore.review.static as static
import rigcore.scout as scout

ROOT = conftest.REPO_ROOT
RIGCORE = os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore")
HOST = os.path.join(ROOT, "devtools-stacks", "host-scripts")
APP_HOST = os.path.join(ROOT, "devtools-stacks", "app-host-scripts")
LANES = {"code", "plan", "review", "reasoning", "strong", "plan-paid", "last-chance", "lead", "review-static", "arbiter", "fast", "bulk",
         "condense", "interactive"}


def _python_sources(*tops):
    """(path, tree) of every Python source under `tops` (a script without the .py suffix too, when it parses)."""
    for top in tops:
        for here, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "toolchains") and not d.startswith(".")]
            for name in files:
                path = os.path.join(here, name)
                if name.startswith(".") or (not name.endswith(".py") and "." in name):
                    continue
                try:
                    with open(path, encoding="utf-8") as handle:
                        text = handle.read()
                    if not name.endswith(".py") and not text.startswith("#!/usr/bin/env python"):
                        continue
                    yield path, ast.parse(text)
                except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
                    continue


# ------------------------------------------------------------------------------------------------ 1. lane roles


def test_no_module_but_laneroles_writes_a_list_of_lane_names():
    found = []
    for path, tree in _python_sources(RIGCORE):
        if path.endswith(os.path.join("common", "laneroles.py")):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.Tuple, ast.List, ast.Set)) and len(node.elts) >= 2:
                vals = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                if len(vals) == len(node.elts) and all(v in LANES for v in vals):
                    found.append("%s:%d %s" % (os.path.relpath(path, ROOT), node.lineno, vals))
    assert not found, "a hand-written list of lane names outside rigcore/common/laneroles.py (ask `laneroles.lanes(role)`): %s" % found


def test_a_role_the_core_publishes_is_read_from_the_document_and_the_rest_keep_their_fallback():
    doc = {"lane_roles": {"version": 1, "lanes": {
        "code": {"client": "agent", "shape": "loop", "rooms": True}, "plan": {"client": "no", "shape": "loop", "rooms": True},
        "reasoning": {"client": "think", "shape": "loop"}, "lead": {"client": "no", "shape": "decisive"}, "fast": {"client": "quick", "shape": "single_shot"},
        "interactive": {"client": "agent", "shape": "loop", "rooms": False}}}}
    assert laneroles.lanes("client", doc) == ("code", "reasoning", "fast", "interactive")
    assert laneroles.lanes("panel_main", doc) == ("code", "plan", "reasoning", "fast", "interactive"), "loop lanes and the lanes a client calls"
    assert laneroles.lanes("client", {"lanes": {"plan": {"shape": "loop"}}}) == laneroles.FALLBACK["client"], "nothing said of clients keeps the list"
    assert laneroles.lanes("client", {}) == laneroles.FALLBACK["client"]
    assert laneroles.lanes("peer", doc) == laneroles.FALLBACK["peer"], "a role the core does not publish yet is the fallback"
    assert laneroles.lanes("review_pool", doc)[0] == laneroles.LEAD
    pooled = {"lane_roles": dict(doc["lane_roles"], pools={"work": ["code", "reasoning"], "review": ["review"], "client": ["code"]})}
    assert laneroles.lanes("peer", pooled) == ("code", "reasoning"), "the core's published pool answers first (core lane_roles.POOLS)"
    assert laneroles.lanes("review_pool", pooled) == ("review",) and laneroles.lanes("client", pooled) == ("code",)
    assert laneroles.lanes("review_rotation", pooled) == laneroles.FALLBACK["review_rotation"], "a pool the document lacks keeps the fallback"


def test_every_fallback_is_the_pinned_cores_pool():
    """The fallback lists and the single lanes equal the core's `lane_roles.POOLS` at the pinned copy: a core rename fails here, not on the live rig."""
    tree = ast.parse(open(os.path.join(ROOT, "core", "litellm", "lane_roles.py"), encoding="utf-8").read())
    pools = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "POOLS")
    for role, names in laneroles.POOL_OF.items():
        if all(name in pools for name in names):
            assert laneroles.FALLBACK[role] == tuple(dict.fromkeys(l for name in names for l in pools[name])), role
    for const, name in laneroles.SINGLE_POOL.items():
        assert getattr(laneroles, const) == pools[name][0], const
        assert laneroles.pool_head(name, {}) == pools[name][0]
    assert laneroles.pool_head("escalation", {"lane_roles": {"pools": {"escalation": ["stronger"]}}}) == "stronger"
    doc = {"lane_roles": {"pools": {"loop": ["code", "plan"], "client": ["interactive", "code"]}}}
    assert laneroles.lanes("panel_main", doc) == ("code", "plan", "interactive"), "the panel's main lanes are the core's loop and client pools"


def test_the_panel_shows_the_lead_place_as_written():
    snapshot = {"lead": {"queue": [{"provider": "opencode-go", "order": 3, "place": 1}, {"provider": "groq", "order": 1, "place": None}]}}
    assert providers.lead_place(snapshot, {"id": "opencode", "aliases": ["opencode-go"]}) == 1, "the written place, not the policy's 3"
    assert providers.lead_place(snapshot, {"id": "groq"}) is None and providers.lead_place({}, {"id": "groq"}) is None


def test_the_readers_ask_laneroles(monkeypatch):
    assert allmodels.client_lanes(None) == set(allmodels._laneroles.FALLBACK["client"]), "no data is no file read: the fallback"
    monkeypatch.setitem(independence._laneroles.FALLBACK, "review_pool", ("reasoning", "lead", "review-static"))
    assert independence.review_pool() == ("reasoning", "lead", "review-static")
    assert independence.agent_pool() == ("reasoning",), "lead and the one-shot static reviewer are not agent rooms"
    monkeypatch.setitem(static._laneroles.FALLBACK, "review_rotation", ("review",))
    monkeypatch.setattr(static._gateway, "litellm_tiers", lambda *a, **k: [])
    assert static.next_review_lane({"review_models": []}) == "review"


# ------------------------------------------------------------------------------------------------ 2. lane membership, 3. costs


class _Answer:
    def __init__(self, data):
        self._data = data

    def json(self):
        return {"data": self._data}


DATA = [
    {"model_name": "code", "litellm_params": {"model": "openai/glm-5.3", "api_base": "https://opencode.ai/zen/go/v1"}, "model_info": {"price_class": "free"}},
    {"model_name": "code-fb2", "litellm_params": {"model": "groq/llama"}, "model_info": {"price_class": "priced"}},
    {"model_name": "codex", "litellm_params": {"model": "x/y"}, "model_info": {"price_class": "free"}},
    {"model_name": "review", "litellm_params": {"model": "z/w"}, "model_info": {"price_class": "included"}},
]


def test_the_gateway_is_the_one_reader_of_what_a_lane_reaches(monkeypatch):
    calls = []
    monkeypatch.setattr(gateway.requests, "get", lambda url, headers=None, timeout=None: calls.append(url) or _Answer(DATA))
    monkeypatch.setattr(gateway, "_MODEL_INFO", {})
    links, why = gateway.lane_deployments("code", "http://gw", "k")
    assert [alias for alias, _entry in links] == ["code", "code-fb2"], "the lane and its -fbN links, never a lane that only shares a prefix"
    assert gateway.lane_deployments("code", "http://gw", "k")[0] == links and len(calls) == 1, "a short cache: one /model/info for both"
    assert gateway.lane_deployments("ghost", "http://gw", "k")[0] == []
    assert gateway.lane_deployments("code", "http://gw", "")[0] is None, "no key: the gateway did not answer, the caller decides"
    rows = gateway.litellm_tiers("http://gw", "k")
    assert all("paid" not in row for row in rows), "the rig's flag is `costs`, not the core's paid-account `paid`"
    assert {row["alias"]: row["costs"] for row in rows} == {"code": False, "code-fb2": True, "codex": False, "review": True}


def test_the_dispatcher_reads_the_gateway_and_the_mirror_only_when_it_does_not_answer(monkeypatch, tmp_path):
    monkeypatch.setattr(gateway, "lane_deployments", lambda lane, url=None, key=None, max_age=0: ([("code", DATA[0])], "from the gateway"))
    assert laneread.lane_entries("code") == ([("code", DATA[0])], "from the gateway")
    mirror = tmp_path / "config.yaml"
    mirror.write_text("model_list:\n- model_name: code\n  litellm_params:\n    model: a/b\nrouter_settings:\n  fallbacks: []\n")
    monkeypatch.setattr(knobs, "ROUTER_CONFIG", str(mirror))
    monkeypatch.setattr(gateway, "lane_deployments", lambda lane, url=None, key=None, max_age=0: (None, "the gateway did not answer /model/info"))
    links, why = laneread.lane_entries("code")
    assert [alias for alias, _e in links] == ["code"] and "mirrored router config instead" in why


def test_a_service_is_never_a_routes_first_word():
    text = open(os.path.join(RIGCORE, "dispatcher", "laneread.py"), encoding="utf-8").read()
    assert 'split("/", 1)[0]' not in text, "an unknown service is \"?\", not the protocol word of its route"


def test_the_panel_reads_lane_membership_from_the_gateway_rows_too():
    assert models.heads_of(DATA) == {"code": "openai/glm-5.3", "code-fb2": "groq/llama", "codex": "x/y", "review": "z/w"}
    assert [d["lane"] for d in models.deployments_of(DATA)] == ["code", "code", "codex", "review"]


# ------------------------------------------------------------------------------------------------ 4. the base branch


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "-c", "commit.gpgsign=false"] + list(args),
                          capture_output=True, text=True)
    assert done.returncode == 0, (args, done.stderr)
    return done.stdout


def _future_on_master(where):
    """`.freellm/branch` = future, the tree standing on master, main and master both present."""
    where.mkdir(parents=True)
    _git(where, "init", "-q", "-b", "master")
    (where / "a.txt").write_text("a\n")
    _git(where, "add", "a.txt")
    _git(where, "commit", "-q", "-m", "first")
    _git(where, "branch", "main")
    _git(where, "branch", "future")
    (where / ".freellm").mkdir()
    (where / ".freellm" / "branch").write_text("future\n")
    return where


def _rig_origin():
    """This tree's rig_origin.py by its path (a host's installed copy may stand earlier on sys.path)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("rig_origin_under_test", os.path.join(HOST, "rig_origin.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_declared_base_is_the_base_for_every_reader(tmp_path):
    rig_origin = _rig_origin()
    rs = conftest.load_review_server(tmp_path)
    repo = _future_on_master(tmp_path / "projects" / "proj")
    import rigcore.panel.changelog as changelog
    import rigcore.panel.worktrees as worktrees
    import rigcore.split as split
    assert basebranch.working_base(basebranch.subprocess_runner(str(repo))) == "future"
    assert changelog.changelog_branch(str(repo)) == "future", "the history shown is the base's, not main before master"
    assert rig_origin._local_default_branch(str(repo)) == "future", "origin is compared against the base"
    assert split.working_branch(str(repo)) == "", "master is not the working branch while the base is future"
    _git(repo, "checkout", "-q", "future")
    assert split.working_branch(str(repo)) == "future"
    _blocking, warnings = worktrees.room_preflight("proj")
    assert not any("base branch" in w for w in warnings), warnings
    _git(repo, "checkout", "-q", "--detach")
    assert changelog.changelog_branch(str(repo)) == "HEAD", "a tree on no branch (the rig's own) shows what it stands on"
    assert rs is not None


# ------------------------------------------------------------------------------------------------ 5. is a project a library


def test_only_packspec_writes_the_library_trees():
    found = []
    for path, tree in _python_sources(RIGCORE, HOST, APP_HOST):
        if path.endswith(os.path.join("common", "packspec.py")):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value in ("components/", "libs/"):
                found.append("%s:%d" % (os.path.relpath(path, ROOT), node.lineno))
    assert not found, "a library tree written outside packspec (ask projectkind.in_library_tree / LIBRARY_ROOTS): %s" % found


def test_one_answer_to_is_this_a_library():
    for name, want in (("components/pie-js", True), ("libs/@foundation", True), (" /libs/x/", True), ("kontrl", False), ("componentsx/y", False), ("", False)):
        assert projectkind.in_library_tree(name) is want
        assert records.is_library_project(name) is want and checkplan.is_library(name) is want, name
    assert projectkind.LIBRARY_ROOTS is packspec.LIBRARY_ROOTS


# ------------------------------------------------------------------------------------------------ 6. a clock the panel copies from the core


def test_the_learned_limit_age_is_the_cores():
    text = open(os.path.join(ROOT, "core", "litellm", "lane_policy.py"), encoding="utf-8").read()
    core = int(re.search(r"^LEARNED_DAYS = (\d+)", text, re.M).group(1))
    assert provider_state.LIMIT_AGE_D == core, "the panel believes a learned limit as long as the gateway does (core lane_policy.LEARNED_DAYS)"


# ------------------------------------------------------------------------------------------------ 8. which tests a project runs


def test_the_scout_and_the_measurement_plan_ask_the_packs(tmp_path):
    for rel in ("scout.py", os.path.join("common", "measure.py")):
        tree = ast.parse(open(os.path.join(RIGCORE, rel), encoding="utf-8").read())
        own = []
        for n in ast.walk(tree):                 # a marker file looked for on disk: os.path.join(root, "artisan"), isfile("phpunit.xml"), ...
            if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("join", "isfile", "exists"):
                if any(isinstance(a, ast.Constant) and a.value in ("artisan", "phpunit.xml", "phpunit.xml.dist") for a in n.args):
                    own.append(n.lineno)
        assert not own, "%s looks for a runner's marker file itself (lines %s): ask packspec.php_runners" % (rel, own)
    laravel = tmp_path / "app"
    laravel.mkdir()
    (laravel / "artisan").write_text("")
    (laravel / "composer.json").write_text(json.dumps({"require-dev": {"phpunit/phpunit": "^10"}}))
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "phpunit.xml.dist").write_text("<phpunit/>")
    node = tmp_path / "node"
    node.mkdir()
    (node / "package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1"}}))
    assert packspec.php_runners(str(laravel)) == {"artisan", "phpunit"} and packspec.php_runners(str(lib)) == {"phpunit"}
    assert packspec.php_runners(str(node)) == set() and packspec.package(str(lib)) is None
    assert packspec.runners_of(str(node)) == {"builtin:node"} and packspec.runners_of(str(laravel)) == {"builtin:php"}
    facts = measure.runner_facts(str(laravel))
    assert (facts["artisan"], facts["phpunit"], facts["package"]) == (True, True, False)
    assert measure.runner_facts(str(node))["scripts"] == {"test"} and measure.runner_facts(str(node))["vitest"] is True
    assert scout.project_test_command(str(laravel)).startswith("php artisan test")
    assert scout.project_test_command(str(lib)) == "vendor/bin/phpunit <TestFile.php>"
    assert "npx vitest run" in scout.project_test_command(str(node))
    assert scout.project_kind(str(node)) == "js" and scout.project_kind(str(laravel)) == "php"


# ------------------------------------------------------------------------------------------------ 9. canvas-apply --check


def test_canvas_apply_checks_the_suffix_and_the_rendered_workspace_skill():
    text = open(os.path.join(HOST, "canvas-apply"), encoding="utf-8").read()
    checked = ast.literal_eval(re.search(r"^CHECKED = (\(.*?\))", text, re.M | re.S).group(1))
    assert "oh-suffix-patch.py" in checked and "oh-workspace-skill" in checked
    for name in ("oh-suffix-patch.py", "oh-workspace-skill"):
        assert "--check" in open(os.path.join(HOST, name), encoding="utf-8").read(), name
