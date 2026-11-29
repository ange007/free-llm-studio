# -*- coding: utf-8 -*-
"""rig/rig-ship: the path mapping, the plan builder, the live-md5 classifier and the remote scripts it generates.

Pure functions only - no host, no git, no ssh. The script is loaded by path (it has no .py suffix).
"""
import importlib.machinery
import importlib.util
import os
import types

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "rig", "rig-ship")


def _load():
    loader = importlib.machinery.SourceFileLoader("rig_ship_under_test", PATH)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


rs = _load()
DS = "devtools-stacks/"


def targets(path):
    res = rs.resolve(DS + path)
    assert res.kind == "files", res
    return sorted((t.host, t.live, t.role) for t in res.targets)


# ---- the mapping --------------------------------------------------------------------------------------

def test_a_devtools_script_goes_to_109_bin():
    assert targets("host-scripts/review-server") == [("109", "/usr/local/bin/review-server", "write")]


def test_a_hypervisor_script_goes_to_serv1_and_a_library_to_its_own_directory():
    assert targets("host-scripts/rig-apphost-guard") == [("serv1", "/usr/local/bin/rig-apphost-guard", "write")]
    assert targets("host-scripts/infra_fault.py") == [("109", "/usr/local/lib/free-llm/infra_fault.py", "write")]
    assert targets("host-scripts/overseer_drafts.py") == [("109", "/usr/local/lib/free-llm/overseer_drafts.py", "write")]
    assert targets("host-scripts/overseer_facts.py") == [("109", "/usr/local/lib/free-llm/overseer_facts.py", "write")]


def test_a_shared_library_has_a_directory_per_host():
    assert targets("host-scripts/rigconf.py") == [("104", "/etc/litellm/rigconf.py", "write"),
                                                  ("105", "/usr/local/lib/rigconf.py", "write"),
                                                  ("109", "/usr/local/lib/rigconf.py", "write"),
                                                  ("serv1", "/usr/local/lib/rigconf.py", "write")]      # the hypervisor's root reader (design 2026-10-25 s2)


def test_a_script_installed_on_every_host_goes_to_every_host():
    assert [t[0] for t in targets("host-scripts/rig-backup")] == ["104", "105", "109", "serv1"]
    assert [t[0] for t in targets("host-scripts/rig-backup.timer")] == ["104", "105", "109", "serv1"]
    assert all(t[1] == "/etc/systemd/system/rig-backup.timer" for t in targets("host-scripts/rig-backup.timer"))


def test_gateway_modules_tools_and_units_land_in_their_directories():
    assert targets("litellm/last_chance.py") == [("104", "/etc/litellm/last_chance.py", "write")]
    assert targets("litellm/litellm-reload") == [("104", "/usr/local/bin/litellm-reload", "write")]
    assert targets("litellm/tool_probe.py") == [("104", "/etc/litellm/tool_probe.py", "write")]      # beside the tools since core 2026-11-21
    assert targets("systemd/litellm.service") == [("104", "/etc/systemd/system/litellm.service", "write")]
    assert targets("litellm/model-plan-launcher") == [("104", "/usr/local/bin/model-plan", "write")]


def test_two_repo_files_of_one_name_each_keep_their_own_host():
    assert targets("litellm/oh-model-bench") == [("104", "/usr/local/bin/oh-model-bench", "write")]
    assert targets("canvas-workspace/oh-model-bench") == [("109", "/usr/local/bin/oh-model-bench", "write")]
    assert targets("litellm/rig-notify@.service") == [("104", "/etc/systemd/system/rig-notify@.service", "write")]
    # the same template, byte for byte, on the three hosts that have no gateway copy (test_rig_failed_units holds the two equal)
    assert targets("systemd/rig-notify@.service") == [(h, "/etc/systemd/system/rig-notify@.service", "write")
                                                      for h in ("105", "109", "serv1")]


def test_app_host_files_go_to_105():
    assert targets("app-host-scripts/sk-run") == [("105", "/usr/local/bin/sk-run", "write")]
    assert targets("app-host-scripts/sk-validate.py") == [("105", "/usr/local/lib/sk-validate.py", "write")]
    assert targets("app-host-scripts/slotenv.py") == [("105", "/usr/local/lib/slotenv.py", "write"),
                                                      ("109", "/usr/local/lib/slotenv.py", "write")]


def test_the_project_sync_guard_family_ships_to_105_only():
    # The sync guard's libraries and its projsync units live on the app host alone (design 2026-11-27,
    # "Pause only the affected project"); pin the whole ship row so a name dropped from rig/rig-ship
    # stops shipping loudly instead of silently.
    for name in ("projlib.py", "projaccess.py", "projstore.py", "projjobs.py", "projwebdav.py",
                 "projguard.py", "projautopause.py"):
        assert targets("app-host-scripts/" + name) == [("105", "/usr/local/lib/" + name, "write")], name
    assert targets("app-host-scripts/rig-projsync.service") == [("105", "/etc/systemd/system/rig-projsync.service", "write")]
    assert targets("app-host-scripts/rig-projsync.timer") == [("105", "/etc/systemd/system/rig-projsync.timer", "write")]


def test_every_sk_run_helper_file_is_shipped_beside_sk_validate():
    import glob
    helpers = sorted(os.path.basename(p) for p in glob.glob(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-run-*.sh")))
    assert helpers, "sk-run keeps its code in sk-run-<part>.sh files"
    for name in helpers:
        # sk-run-base.sh is also the base-branch rule of rig-test-env / slotenv on 109 (like slotenv.py itself)
        want = [("105", "/usr/local/lib/" + name, "write")] + ([("109", "/usr/local/lib/" + name, "write")] if name == "sk-run-base.sh" else [])
        assert targets("app-host-scripts/" + name) == want, name


def test_panel_pages_assets_hooks_and_prompts_land_on_109():
    assert targets("review-panel/pages/now.html") == [("109", "/usr/local/share/review-panel/pages/now.html", "write")]
    assert targets("review-panel/panel.js") == [("109", "/usr/local/share/review-panel/panel.js", "write")]
    assert targets("canvas-workspace/deny-git-writes.py") == [("109", "/root/.openhands-canvas/hooks/deny-git-writes.py", "write")]
    assert targets("etc-openhands/worker-suffix.md") == [("109", "/etc/openhands/worker-suffix.md", "write")]
    assert targets("etc-openhands/canvas.json") == [("109", "/etc/openhands/canvas.json", "write")]      # the canvas's one settings file
    assert targets("oh-skills/01-workspace.md.tmpl") == [("109", "/usr/local/share/oh-skills/01-workspace.md.tmpl", "write")]
    assert targets("studio-bridge/conv-retire.py") == [("109", "/opt/stacks/studio-bridge/data/tools/conv-retire.py", "write")]


def test_rigcore_files_go_through_the_installer():
    res = rs.resolve(DS + "rig-core/rigcore/dispatch.py")
    assert (res.kind, res.installers, res.targets) == ("files", ("rigcore",), [])
    bridge = rs.resolve(DS + "studio-bridge/bridge.py")
    assert bridge.installers == ("rigcore",)
    assert [(t.host, t.live, t.role) for t in bridge.targets] == [("109", "/opt/stacks/studio-bridge/bridge.py", "check")]
    goal = rs.resolve(DS + "studio-bridge/goal-watch.py")
    assert [(t.live, t.role) for t in goal.targets] == [("/opt/stacks/studio-bridge/data/tools/goal-watch.py", "check")]


def test_pkginstall_is_the_installer_tree_and_a_file_on_the_gateway():
    res = rs.resolve(DS + "rig-core/pkginstall.py")
    assert res.installers == ("rigcore",)
    assert [(t.host, t.live, t.role) for t in res.targets] == [("104", "/usr/local/lib/free-llm/pkginstall.py", "write")]


def test_the_gateway_helpers_are_beside_the_proxy_modules_and_in_free_llm_lib():
    """Design W9: a gateway tool finds filestore/envfile/pkginstall beside itself or in $FREE_LLM_LIB. The CLI tools are in /usr/local/bin, so
    on 104 each helper is in both /etc/litellm (the proxy's gateway_store) and /usr/local/lib/free-llm; one repo file, every copy shipped."""
    assert targets("host-scripts/envfile.py") == [("104", "/etc/litellm/envfile.py", "write"),
                                                  ("104", "/usr/local/lib/free-llm/envfile.py", "write"),
                                                  ("105", "/usr/local/lib/envfile.py", "write"),
                                                  ("109", "/usr/local/lib/envfile.py", "write"),
                                                  ("serv1", "/usr/local/lib/envfile.py", "write")]
    res = rs.resolve(DS + "rig-core/rigcore/common/filestore.py")
    assert res.installers == ("rigcore",)
    assert targets("rig-core/rigcore/common/filestore.py") == [("104", "/etc/litellm/filestore.py", "write"),
                                                               ("104", "/usr/local/lib/free-llm/filestore.py", "write"),
                                                               ("105", "/usr/local/lib/filestore.py", "write"),
                                                               ("109", "/root/.openhands-canvas/hooks/filestore.py", "write"),
                                                               ("109", "/usr/local/lib/filestore.py", "write"),
                                                               ("serv1", "/usr/local/lib/filestore.py", "write")]
    assert [t[:2] for t in targets("rig-core/pkginstall.py")] == [("104", "/usr/local/lib/free-llm/pkginstall.py")]


def test_modelplan_files_go_through_the_modelplan_installer():
    assert rs.resolve(DS + "litellm/modelplan/chain.py").installers == ("modelplan",)
    entry = rs.resolve(DS + "litellm/model-plan")
    assert entry.installers == ("modelplan",)
    assert [(t.host, t.live, t.role) for t in entry.targets] == [("104", "/usr/local/lib/free-llm/modelplan/_entry.py", "check")]
    assert targets("litellm/modelplan-install") == [("104", "/usr/local/bin/modelplan-install", "write")]


def test_unknown_files_are_refused_not_guessed():
    for path in ("host-scripts/a-brand-new-tool", "litellm/new_module.py", "systemd/new.timer", "nowhere/x.py", "README-x.txt"):
        res = rs.resolve(DS + path)
        assert res.kind == "refuse" and "not in the rig-ship table" in res.reason, (path, res)
    assert rs.resolve("rig/rig-ship").kind == "refuse"


def test_a_canvas_room_skill_goes_where_oh_provision_puts_it_and_its_new_folder_is_made():
    assert targets("openhands-canvas/skills/task-writing/SKILL.md") == [
        ("109", "/root/.openhands-canvas/skills/task-writing/SKILL.md", "write")]
    assert targets("openhands-canvas/skills/ws-plans/SKILL.md") == [("109", "/root/.openhands-canvas/skills/ws-plans/SKILL.md", "write")]
    assert rs.resolve(DS + "openhands-canvas/skills/01-workspace.md").kind == "skip", "the rendered one keeps its own row"
    assert "/root/.openhands-canvas/skills/*|/usr/local/lib/sk-toolchains/*|/usr/local/lib/rig-sync/*|/usr/local/lib/rig-update/pins/*|/usr/local/lib/rig-lint/*|/opt/stacks/opencode/*) mkdir -p" in rs.script_write("0" * 40, [])
    assert targets("app-host-scripts/toolchains/node22/Dockerfile") == [("105", "/usr/local/lib/sk-toolchains/node22/Dockerfile", "write")]


def test_a_toolchain_pack_goes_to_the_app_host_and_its_manifest_is_also_rigcore_package_data():
    """Design 2026-10-25 s1: a pack's files land in /usr/local/lib/sk-toolchains/<pack>/ on 105 (nested folders too: fixtures); its pack.toml
    also runs the rigcore installer, which lays it in the release, so the rig side reads the very manifest the app host runs."""
    res = rs.resolve(DS + "app-host-scripts/toolchains/flutter344/pack.toml")
    assert res.kind == "files" and res.installers == ("rigcore",)
    assert [(t.host, t.live) for t in res.targets] == [("105", "/usr/local/lib/sk-toolchains/flutter344/pack.toml")]
    deep = rs.resolve(DS + "app-host-scripts/toolchains/flutter344/fixture/test/widget_test.dart")
    assert deep.installers == () and deep.targets[0].live == "/usr/local/lib/sk-toolchains/flutter344/fixture/test/widget_test.dart"
    assert rs.resolve(DS + "app-host-scripts/toolchains/flutter344/fixture/pack.toml").installers == (), "only a pack's own manifest"
    assert rs.resolve(DS + "app-host-scripts/toolchains/_templates/blank/pack.toml").installers == (), "a template is not a pack"
    assert [(t.host, t.live) for t in rs.resolve(DS + "rig-core/rigcore/common/packspec.py").targets] == [("105", "/usr/local/lib/packspec.py")]
    assert rs.resolve(DS + "rig-core/rigcore/common/packspec.py").installers == ("rigcore",)
    assert targets("app-host-scripts/rigpacks.py") == [("105", "/usr/local/lib/rigpacks.py", "write")]
    assert targets("app-host-scripts/rig-retired.conf") == [("105", "/usr/local/lib/rig-retired.conf", "write")]
    assert rs.resolve(DS + "app-host-scripts/images/node22/Dockerfile").kind == "refuse", "the old image contexts are no destination now"


def test_a_deleted_file_that_rig_retired_conf_covers_is_a_skip_and_any_other_stays_refused():
    rows = rs.retired_rows("# x\n105 /usr/local/lib/sk-images  moved\n105 /usr/local/bin/gone\n")
    assert rows == [("105", "/usr/local/lib/sk-images"), ("105", "/usr/local/bin/gone")]
    old = {"a": [("105", "/usr/local/lib/sk-images/node22/Dockerfile")], "b": [("105", "/usr/local/bin/gone")],
           "c": [("105", "/usr/local/lib/sk-images-x/Dockerfile")], "d": [("105", "/usr/local/bin/gone"), ("109", "/usr/local/bin/gone")],
           "e": [("105", "/usr/local/lib/sk-images/node22/Dockerfile")]}
    refusals = [(p, "why " + p) for p in "abcde"]
    skips, kept = rs.settle_retired(refusals, {"a": "D", "b": "D", "c": "D", "d": "D", "e": "M"}, lambda p: old[p], rows)
    assert [p for p, _w in skips] == ["a", "b"] and "retired" in skips[0][1]
    assert kept == [("c", "why c"), ("d", "why d"), ("e", "why e")], "a near name, a host the list does not cover, a changed file stay refused"


def test_a_changed_rig_apphost_gc_starts_its_deep_run_detached_after_the_writes():
    changed = [("105", "/usr/local/bin/rig-apphost-gc", False), ("105", "/usr/local/bin/sk-run", False), ("109", "/usr/local/bin/rig-apphost-gc", False)]
    assert rs.post_runs(changed) == [("105", "rig-apphost-gc-deep", "/usr/local/bin/rig-apphost-gc --deep")]
    assert rs.post_actions(changed, set())["runs"] == rs.post_runs(changed)
    assert rs.post_runs([("105", "/usr/local/bin/sk-run", False)]) == []
    script = rs.script_run_detached("rig-apphost-gc-deep", "/usr/local/bin/rig-apphost-gc --deep")
    assert "systemd-run --unit=rig-apphost-gc-deep --no-block --collect" in script and "is-active --quiet rig-apphost-gc-deep.service" in script
    assert "*.toml) python3 -c 'import tomllib" in rs.script_syntax("0" * 40, ["x.toml"])


def test_canvas_rig_tools_go_to_the_bind_mounted_directory_and_hint_the_canvas_restart():
    assert targets("canvas-workspace/rig-tools/canvas_ui_tool.py") == [
        ("109", "/root/canvas-workspace/rig-tools/canvas_ui_tool.py", "write")]
    act = rs.post_actions([("109", "/root/canvas-workspace/rig-tools/canvas_ui_tool.py", False)], set())
    assert act["restart"] == [] and any("agent-canvas" in h for h in act["hints"])

def test_state_baked_and_manual_files_are_refused_with_the_owning_procedure():
    state = rs.resolve(DS + "litellm/config.yaml")
    assert state.kind == "refuse" and "state" in state.reason
    assert rs.resolve(DS + "litellm/health.json").kind == "refuse"
    baked = rs.resolve(DS + "serverkit-mcp/server.py")
    assert baked.kind == "refuse" and "up -d --build" in baked.reason      # left refused only when baked-files does not list it as baked
    assert [(t.host, t.live) for t in rs.resolve(DS + "oh-subagents/planner.md").targets] == [("109", "/root/oh-subagents/planner.md")]   # G3
    assert rs.resolve(DS + "studio-bridge/Dockerfile").kind == "refuse"
    assert rs.resolve(DS + "host-scripts/rig.conf").kind == "refuse"


def test_documents_records_and_retired_files_are_skipped_with_a_reason():
    for path in ("host-scripts/README.md", "AGENTS.md", "litellm/providers.example.yaml", "inventory-docker.json",
                 "host-scripts/code-index", "host-scripts/dash-page.html", "litellm/.rig-model-63-concurrency-flash3.py"):
        res = rs.resolve(DS + path)
        assert res.kind == "skip" and res.reason, (path, res)


def test_no_table_name_is_listed_twice_for_one_host():
    for srcdir, hosts in rs.TARGET_LISTS.items():
        for host, block in hosts.items():
            names = block.split()
            assert len(names) == len(set(names)), (srcdir, host)


def test_every_listed_host_is_a_known_host():
    for hosts in rs.TARGET_LISTS.values():
        assert set(hosts) <= set(rs.HOSTS)


# ---- the plan ----------------------------------------------------------------------------------------

def test_the_plan_lists_each_target_once_and_collects_installers_skips_and_refusals():
    changes = [("M", DS + "host-scripts/review-server"), ("M", DS + "rig-core/rigcore/a.py"), ("M", DS + "rig-core/rigcore/b.py"),
               ("A", DS + "studio-bridge/bridge.py"), ("M", DS + "host-scripts/README.md"), ("A", DS + "host-scripts/mystery")]
    plan = rs.build_plan(changes)
    assert [(i.host, i.live, i.role) for i in plan.items] == [("109", "/usr/local/bin/review-server", "write"),
                                                              ("109", "/opt/stacks/studio-bridge/bridge.py", "check")]
    assert plan.installers == ["rigcore"]
    assert [p for p, _ in plan.skips] == [DS + "host-scripts/README.md"]
    assert [p for p, _ in plan.refusals] == [DS + "host-scripts/mystery"]


def test_a_deleted_file_is_refused():
    plan = rs.build_plan([("D", DS + "host-scripts/review-server")])
    assert plan.items == [] and "never removes a live file" in plan.refusals[0][1]


def test_a_deleted_skip_file_is_only_a_skip():
    plan = rs.build_plan([("D", DS + "host-scripts/README.md")])
    assert plan.refusals == [] and len(plan.skips) == 1


def test_parse_name_status_reads_the_nul_separated_form():
    assert rs.parse_name_status(b"M\0a/b c.py\0A\0d.py\0D\0e\0") == [("M", "a/b c.py"), ("A", "d.py"), ("D", "e")]
    assert rs.parse_name_status(b"") == []


def test_dedupe_keeps_one_write_for_identical_copies_and_conflicts_flags_different_ones():
    # two repo paths that write the same three live files (no such pair is left in the tree: tests/test_no_identical_copies.py)
    items = [rs.Item(DS + path, "M", host, "/usr/local/bin/twin", "write")
             for path in ("host-scripts/twin", "litellm/twin") for host in ("104", "105", "109")]
    p = types.SimpleNamespace(items=items)
    assert len(p.items) == 6 and len(rs.dedupe(p.items)) == 3
    same = rs.conflicts(p.items, lambda path: "x")
    assert same == []
    differ = rs.conflicts(p.items, lambda path: path)
    assert len(differ) == 3 and all(len(paths) == 2 for _h, _l, paths in differ)


def test_classify_live_against_base_and_new():
    it = rs.Item("p", "M", "109", "/x", "write")
    assert rs.classify(it, "b", "b", "n") == "ok"
    assert rs.classify(it, "n", "b", "n") == "already"
    assert rs.classify(it, "z", "b", "n") == "drift"
    assert rs.classify(it, None, "b", "n") == "drift"          # a file that was installed has vanished
    assert rs.classify(it, None, None, "n") == "new"
    assert rs.classify(it, "z", None, "n") == "drift"          # a new file whose live twin is someone else's
    assert rs.classify(it, rs.UNREACHABLE, "b", "n") == "unreachable"    # a dry run that could not ask the host


def test_crlf_on_a_script_is_a_problem_and_on_data_is_not():
    assert rs.crlf_problem(b"#!/bin/bash\r\necho hi\r\n")
    assert rs.crlf_problem(b"#!/bin/bash\necho hi\r\n")
    assert rs.crlf_problem(b"#!/usr/bin/env python3\r\nprint(1)\r\n")
    assert not rs.crlf_problem(b"#!/usr/bin/env python3\nprint(1)\n")
    assert not rs.crlf_problem(b"key: value\r\n")


# ---- what a change restarts ---------------------------------------------------------------------------

CONFIG = """litellm_settings:
  callbacks:
  - strip_thinking.handler
  - lane_wait.handler
"""
SOURCES = {
    "strip_thinking": "import os\n",
    "lane_wait": "import gateway_store\nfrom quota_state import x\n",
    "gateway_store": "import json\n",
    "quota_state": "def f():\n    import lane_policy\n",
    "lane_policy": "",
    "model_cli_only": "import gateway_store\n",
}


def test_proxy_modules_are_the_callbacks_and_what_they_import():
    assert rs.proxy_modules(CONFIG, SOURCES) == {"strip_thinking", "lane_wait", "gateway_store", "quota_state", "lane_policy"}
    assert "model_cli_only" not in rs.proxy_modules(CONFIG, SOURCES)
    assert rs.proxy_modules("", SOURCES) == set()


def test_litellm_reloads_only_for_a_proxy_module():
    mods = rs.proxy_modules(CONFIG, SOURCES)
    assert rs.post_actions([("104", "/etc/litellm/lane_policy.py", False)], mods)["litellm"] is True
    assert rs.post_actions([("104", "/etc/litellm/model_cli_only.py", False)], mods)["litellm"] is False
    assert rs.post_actions([("104", "/usr/local/bin/model-guard", False)], mods)["litellm"] is False


def test_review_server_restarts_once_and_other_109_files_restart_nothing():
    act = rs.post_actions([("109", "/usr/local/bin/review-server", False), ("109", "/usr/local/bin/review-server", False)], set())
    assert act["restart"] == [("109", "review-server")]
    assert rs.post_actions([("109", "/usr/local/bin/rig-autodispatch", False)], set())["restart"] == []


def test_a_unit_is_reloaded_and_never_enabled_but_a_new_one_prints_the_enable_command():
    act = rs.post_actions([("109", "/etc/systemd/system/x.timer", True), ("109", "/etc/systemd/system/y.service", False)], set())
    assert act["reload"] == ["109"]
    assert any("systemctl enable --now x.timer" in h and "NOT enabled" in h for h in act["hints"])
    assert any("y.service changed" in h for h in act["hints"])
    assert not any("enable" in h for h in act["hints"] if "y.service" in h)


# ---- the remote scripts -------------------------------------------------------------------------------

SHA = "0123456789abcdef0123456789abcdef01234567"


def test_the_stage_directory_is_never_removed_from_an_empty_or_odd_variable():
    s = rs.script_stage_reset(SHA)
    assert "S=/root/stage-01234567\n" in s
    assert s.index("case \"$S\" in /root/stage-????????)") < s.index("rm -rf")
    assert "[ -n \"$S\" ] || exit 1" in s and s.index("[ -n \"$S\" ] || exit 1") < s.index("rm -rf")
    assert "rm -rf -- \"$S\"" in s
    assert "rm -rf /" not in s
    # other ships' stages go after a week, only by the stage name pattern, one level under /root
    assert "find /root -mindepth 1 -maxdepth 1 -type d -name 'stage-????????' -mtime +7" in s


def test_every_script_that_changes_a_host_checks_its_stage_variable_first():
    for scr in (rs.script_stage_extract(SHA), rs.script_syntax(SHA, ["devtools-stacks/x"]), rs.script_write(SHA, [("devtools-stacks/x", "/usr/local/bin/x", "755")]),
                rs.script_rigcore(SHA), rs.script_modelplan(SHA)):
        assert "S=/root/stage-01234567" in scr and "[ -n \"$S\" ]" in scr


def test_the_write_script_backs_up_writes_through_a_temp_file_and_keeps_mode():
    s = rs.script_write(SHA, [("devtools-stacks/host-scripts/a b", "/usr/local/bin/a b", "755")])
    assert "$dst.bak-$D-$K" in s and "K=01234567" in s
    assert "mktemp \"$dst.XXXXXX\"" in s and "mv -f -- \"$tmp\" \"$dst\"" in s
    assert "chmod --reference=\"$dst\"" in s and "chown --reference=\"$dst\"" in s
    assert "w 'devtools-stacks/host-scripts/a b' '/usr/local/bin/a b' 755 || exit 1" in s


def test_the_rollback_restores_the_backup_or_removes_a_new_file():
    s = rs.script_rollback(SHA, [("r", "/usr/local/bin/x", "755")], "20261018")
    assert "cp -p -- \"$b\" \"$f\"" in s and "rm -f -- \"$f\"" in s and "bak-$D-$K" in s


def test_the_installers_run_from_the_staged_tree_with_the_full_ref():
    rc = rs.script_rigcore(SHA)
    assert "tar -cf - devtools-stacks | /usr/local/bin/goal-watch-quiesce run -- python3 devtools-stacks/rig-core/install --ref %s --source-tar -" % SHA in rc
    mp = rs.script_modelplan(SHA)
    assert "python3 devtools-stacks/litellm/modelplan-install --ref %s --source-tar -" % SHA in mp


def test_restart_once_skips_a_unit_the_installer_already_restarted():
    s = rs.script_restart_once("review-server", 1700000000)
    assert "T0=1700000000" in s and "already restarted" in s and "systemctl restart \"$U\"" in s


def test_md5_output_parses_present_and_missing():
    text = "d41d8cd98f00b204e9800998ecf8427e  /a/b\nMISSING  /c d\r\n0123456789abcdef0123456789abcdef *star\n"
    assert rs.parse_md5_output(text) == {"/a/b": "d41d8cd98f00b204e9800998ecf8427e", "/c d": None,
                                         "star": "0123456789abcdef0123456789abcdef"}


def test_verify_scripts_never_print_the_panel_token():
    s = rs.script_verify_109(1700000000)
    assert "T=$(cat /var/lib/review-server/panel-token" in s
    assert "echo \"$T\"" not in s and "echo $T" not in s


def _verify_109_with_a_panel_that_answers_at(tmp_path, answer_at):
    """Run the CT 109 verify script with curl answering 000 until call `answer_at` (0 = never) -> (NOW-HTTP, curl calls, sleeps)."""
    stubs = ("docker() { :; }; journalctl() { :; }; sleep() { echo s >> %s/sleeps; }\n"
             "curl() { n=$(( $(cat %s/calls 2>/dev/null || echo 0) + 1 )); echo $n > %s/calls; "
             "if [ %d -gt 0 ] && [ $n -ge %d ]; then printf 200; else printf 000; fi; }\n") % ((tmp_path,) * 3 + (answer_at, answer_at))
    done = subprocess.run(conftest.bash_argv(stubs + rs.script_verify_109(1700000000)), capture_output=True, timeout=60)
    now = [ln.split(" ", 1)[1] for ln in done.stdout.decode().splitlines() if ln.startswith("NOW-HTTP ")]
    count = lambda name: len((tmp_path / name).read_text().split()) if (tmp_path / name).exists() else 0
    return now, int((tmp_path / "calls").read_text()), count("sleeps")


def test_the_panel_probe_waits_for_a_panel_that_is_still_starting(tmp_path):
    assert _verify_109_with_a_panel_that_answers_at(tmp_path, 3) == (["200"], 3, 2)


def test_a_panel_that_stays_down_still_fails_the_probe_within_its_bound(tmp_path):
    now, calls, sleeps = _verify_109_with_a_panel_that_answers_at(tmp_path, 0)
    assert now == ["000"] and calls == rs.PANEL_PROBE_TRIES and sleeps == rs.PANEL_PROBE_TRIES - 1
    assert rs.PANEL_PROBE_TIMEOUT >= 75                                     # a cold /api/now build took 61 s (2026-11-02)
    assert rs.PANEL_PROBE_TRIES * (rs.PANEL_PROBE_TIMEOUT + rs.PANEL_PROBE_PAUSE) <= 300   # inside the verify's 330 s ssh timeout


def test_commands_reach_a_container_through_pct_with_a_full_path_and_the_app_host_directly():
    tr = rs.Transport()
    tr.on_hv = False
    argv = tr.argv("109", "echo hi")
    assert argv[:4] == ["ssh", "-o", "BatchMode=yes", "-o"] and argv[-2] == "root@" + rs.HV_ADDR
    assert argv[-1].startswith("pct exec 109 -- sh -c ") and "/usr/local/bin" in argv[-1]
    assert tr.argv("105", "x")[-2] == "root@" + rs.APP_ADDR and "pct" not in tr.argv("105", "x")[-1]
    assert tr.argv("serv1", "x")[-2] == "root@" + rs.HV_ADDR and "pct" not in tr.argv("serv1", "x")[-1]
    assert tr.env["MSYS_NO_PATHCONV"] == "1"
    tr.on_hv = True
    assert tr.argv("104", "x")[0] == "sh" and tr.argv("105", "x")[0] == "ssh"


# ---- 2026-10-18 gaps: a new row, a record-only batch, data in bin, unit restarts, stdout-only -----------

import itertools  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402

BASE_SHA = "b" * 40
NEW_SHA = "c" * 40
# The table "as it was at the base commit": filestore.py went to 109 only. Same shape as the real one (kind, targets, ...).
BASE_TABLE_SRC = '''
from collections import namedtuple
T = namedtuple("T", "host live role")
R = namedtuple("R", "kind targets installers reason")
def resolve(path):
    return R("files", [T("109", "/usr/local/lib/filestore.py", "write")], ("rigcore",), "")
'''
FILESTORE = DS + "rig-core/rigcore/common/filestore.py"


class FakeGit:
    """Just enough of rs.Git for main(): refs, one change list, blobs, and the ancestry answer."""

    def __init__(self, changes, blobs, ancestor=True, installed=BASE_SHA, trees=None, files=(), rollback=False):
        self.root, self._changes, self._blobs, self._ancestor, self._installed = "/fake", changes, blobs, ancestor, installed
        self._trees, self._files, self._rollback = trees or {}, list(files), rollback

    def same_tree(self, a, b):
        return self._rollback               # is the commit a rollback (its tree installed's)?

    def rev(self, ref):
        return {"installed": self._installed, "NEW": NEW_SHA}.get(ref, ref)

    def changes(self, base, sha):
        return list(self._changes)

    def blob(self, rev, path):
        return self._blobs.get((rev, path))

    def tree_files(self, rev):
        return list(self._files)

    def tree(self, rev, path):
        return self._trees.get((rev, path))

    def run(self, *args, check=True, input=None):
        if args[0] == "ls-tree":
            return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if args[0] == "rev-list":                       # `--merges base..sha`: the merge commits the line adds (none unless a test says so)
            return types.SimpleNamespace(returncode=0, stdout="\n".join(getattr(self, "merges", ())).encode(), stderr=b"")
        if args[0] == "fetch":                          # the branch-model check fetches origin/future first (fetch_rc: a test of an offline origin)
            return types.SimpleNamespace(returncode=getattr(self, "fetch_rc", 0), stdout=b"", stderr=b"ssh: connect to host: timed out")
        assert args[0] == "merge-base", args
        if args[-1] == rs.DEV_REF:                      # `--is-ancestor <sha> origin/future`: on the development line unless a test says not
            return types.SimpleNamespace(returncode=0 if getattr(self, "on_future", True) else 1, stdout=b"", stderr=b"")
        return types.SimpleNamespace(returncode=0 if self._ancestor else 1, stdout=b"", stderr=b"")


_STATE_ROOT = tempfile.mkdtemp(prefix="rig-ship-state-")      # the lock and journal of rig-ship: never the operator's own
_STATE_COUNT = itertools.count()
RECORD_OK = {"installed": "ok", "push": "ok", "main_checkout": "ok", "ct109": "ok"}
_REAL = {"record": rs.record, "record_refusal": rs.record_refusal, "stack_env_step": rs.stack_env_step}


def run_main(monkeypatch, git, argv, live=None, record=None, tty=False, pin_live=None, core_repo=None, baked=None, state_dir=None,
             record_refusal=None, stack_env=None, procedure=None):
    # The core repository the pin is checked against: by default it holds the pinned commit at the pinned tree, on its main.
    monkeypatch.setattr(rs, "core_repo_facts", core_repo or (lambda commit: rs.CoreRepo(True, "/core", CORE_TREE, True)))
    monkeypatch.setattr(rs, "repo_root", lambda: "/fake")
    monkeypatch.setattr(rs, "Git", lambda root: git)
    monkeypatch.setattr(rs, "live_md5s", live or (lambda *a, **k: pytest.fail("a host was asked")))
    monkeypatch.setattr(rs, "live_core_pin", pin_live or (lambda *a, **k: pytest.fail("CORE_PIN was read")))
    monkeypatch.setattr(rs, "live_baked", baked or (lambda *a, **k: pytest.fail("baked-files was asked")))
    monkeypatch.setattr(rs, "live_procedure", procedure or (lambda *a, **k: pytest.fail("a procedure file was read on a host")))
    rec = record or (lambda *a, **k: pytest.fail("record was called"))
    # record() returns its status table; a stand-in that only notes the call is a clean record. record="real": the real record() (a test with a
    # real repository); record_refusal="real": the real look at the main checkout.
    if record != "real":
        monkeypatch.setattr(rs, "record", lambda *a, **k: (lambda got: got if isinstance(got, dict) else dict(RECORD_OK))(rec(*a, **k)))
    else:
        monkeypatch.setattr(rs, "record", _REAL["record"])                  # a stand-in of an earlier call of this test is undone
    if record_refusal != "real":
        monkeypatch.setattr(rs, "record_refusal", record_refusal or (lambda *a, **k: ""))      # the main checkout of a fake repo
    else:
        monkeypatch.setattr(rs, "record_refusal", _REAL["record_refusal"])
    # the stack env step (rig-stack-env on CT 109): a clean no-op unless a test asks for the real one (stack_env="real") or its own stand-in
    monkeypatch.setattr(rs, "stack_env_step", _REAL["stack_env_step"] if stack_env == "real" else stack_env or (lambda *a, **k: "ok"))
    monkeypatch.setattr(rs, "spend_window_step", lambda *a, **k: "ok")      # the spend-window route files (104 -> CT 109): tests/test_rig_spend_readers_narrow_2026_11_04.py
    monkeypatch.setattr(rs.sys.stdin, "isatty", lambda: tty, raising=False)
    monkeypatch.setenv("RIG_SHIP_STATE_DIR", str(state_dir) if state_dir else os.path.join(_STATE_ROOT, str(next(_STATE_COUNT))))
    return rs.main(argv)


# -- 1. a new row for an existing repo file is a create, not drift

def test_a_target_the_base_table_did_not_have_is_judged_with_no_base_md5():
    resolve = rs.base_table_resolver(BASE_TABLE_SRC)
    on_109 = rs.Item(FILESTORE, "M", "109", "/usr/local/lib/filestore.py", "write")
    on_104 = rs.Item(FILESTORE, "M", "104", "/usr/local/lib/free-llm/filestore.py", "write")
    assert rs.effective_base_md5(on_109, "bb", resolve) == "bb"
    assert rs.effective_base_md5(on_104, "bb", resolve) is None
    assert rs.classify(on_104, None, rs.effective_base_md5(on_104, "bb", resolve), "nn") == "new"
    assert rs.classify(on_104, "zz", rs.effective_base_md5(on_104, "bb", resolve), "nn") == "drift"   # someone else's file there
    assert rs.effective_base_md5(on_104, None, resolve) is None


def test_with_no_loadable_base_table_every_target_is_assumed_to_have_existed():
    it = rs.Item(FILESTORE, "M", "104", "/x", "write")
    for bad in (None, b"this is ( not python", b"x = 1\n"):          # no source, a syntax error, no resolve()
        assert rs.effective_base_md5(it, "bb", rs.base_table_resolver(bad)) == "bb"
    assert rs.classify(it, None, "bb", "nn") == "drift"


def test_the_real_table_loaded_as_a_base_resolves_like_itself():
    with open(PATH, "rb") as f:
        resolve = rs.base_table_resolver(f.read())
    for p in ("host-scripts/review-server", "rig-core/rigcore/common/filestore.py"):
        assert [(t.host, t.live) for t in resolve(DS + p).targets] == [(h, l) for h, l, _r in targets(p)]


def test_main_plans_a_newly_shipped_target_as_create_and_the_old_target_as_write(monkeypatch, capsys):
    blobs = {(BASE_SHA, FILESTORE): b"old\n", (NEW_SHA, FILESTORE): b"new\n", (BASE_SHA, "rig/rig-ship"): BASE_TABLE_SRC.encode()}
    old = rs.md5_of(b"old\n")
    live = lambda tr, items, tolerant=False: {(i.host, i.live): (old if i.host == "109" else None) for i in items}   # noqa: E731
    rc = run_main(monkeypatch, FakeGit([("M", FILESTORE)], blobs), ["NEW", "--dry-run"], live=live)
    out = capsys.readouterr().out
    assert rc == 0 and "DRIFT" not in out
    plan = {}
    for line in out.splitlines():
        if " -> " in line:
            host, live_path, what = line.split(" -> ")[1].split()[:3]
            plan[(host, live_path)] = what
    assert plan[("104", "/etc/litellm/filestore.py")] == "create"
    assert plan[("104", "/usr/local/lib/free-llm/filestore.py")] == "create"
    assert plan[("109", "/usr/local/lib/filestore.py")] == "write"


def test_main_keeps_calling_it_drift_when_there_is_no_base_table(monkeypatch, capsys):
    blobs = {(BASE_SHA, FILESTORE): b"old\n", (NEW_SHA, FILESTORE): b"new\n"}            # base has no rig/rig-ship
    live = lambda tr, items, tolerant=False: {(i.host, i.live): None for i in items}      # noqa: E731
    assert run_main(monkeypatch, FakeGit([("M", FILESTORE)], blobs), ["NEW", "--dry-run"], live=live) == 3
    assert "LIVE DRIFT" in capsys.readouterr().out


# -- 2. a batch with nothing to put on a host still records

def skip_only():
    return FakeGit([("M", DS + "host-scripts/README.md")], {})


def test_a_batch_with_nothing_to_ship_still_records_after_the_ancestry_check(monkeypatch, capsys):
    for git in (FakeGit([], {}), skip_only()):                      # no devtools-stacks change at all / only skips
        calls = []
        rc = run_main(monkeypatch, git, ["NEW", "--yes"], record=lambda *a, **k: calls.append(a[1]))
        out = capsys.readouterr().out
        assert rc == 0 and calls == [NEW_SHA] and "RECORD" in out and "nothing to put on a host" in out


def test_a_record_only_batch_is_refused_when_installed_is_not_an_ancestor(monkeypatch, capsys):
    rc = run_main(monkeypatch, FakeGit([], {}, ancestor=False), ["NEW", "--yes"])      # record() would fail the test
    out = capsys.readouterr().out
    assert rc == 2 and "not an ancestor" in out and "git rebase installed" in out and "nothing was touched" in out


def test_a_line_with_a_merge_commit_is_refused_and_the_refusal_says_how_to_squash(monkeypatch, capsys):
    # owner, 2026-10-20: the installed line is one commit per change - a merge commit in base..sha is refused before anything is read.
    git = FakeGit([], {})
    git.merges = ("m" * 40, "n" * 40)
    rc = run_main(monkeypatch, git, ["NEW", "--yes"])                                # record() would fail the test
    out = capsys.readouterr().out
    assert rc == 2 and "2 merge commit(s) (mmmmmmmm, nnnnnnnn)" in out and "git merge --squash" in out and "nothing was touched" in out


def test_the_merge_rule_is_pure_and_quiet_for_a_line_without_merges():
    assert rs.merge_refusal([], "b" * 40, "c" * 40) == ""
    why = rs.merge_refusal(["m" * 40], "b" * 40, "c" * 40)
    assert why.startswith("bbbbbbbb..cccccccc holds 1 merge commit(s) (mmmmmmmm)") and "one commit per change" in why


def test_a_record_only_dry_run_moves_nothing_and_without_yes_off_a_terminal_it_refuses(monkeypatch, capsys):
    assert run_main(monkeypatch, skip_only(), ["NEW", "--dry-run"]) == 0
    assert "dry-run: nothing was moved" in capsys.readouterr().out
    assert run_main(monkeypatch, skip_only(), ["NEW"]) == 4          # no tty, no --yes
    assert "no --yes" in capsys.readouterr().out


def test_a_refusal_still_beats_a_record_only_batch(monkeypatch, capsys):
    git = FakeGit([("A", DS + "host-scripts/a-brand-new-tool")], {})
    assert run_main(monkeypatch, git, ["NEW", "--yes"]) == 2


# -- 3. a data file never goes to /usr/local/bin

def test_data_files_are_recognised_only_directly_in_usr_local_bin():
    assert rs.data_in_bin("/usr/local/bin/providers-registry.json")
    for f in ("a.yaml", "a.yml", "a.env", "a.conf"):
        assert rs.data_in_bin("/usr/local/bin/" + f)
    assert not rs.data_in_bin("/etc/litellm/providers-registry.json")
    assert not rs.data_in_bin("/usr/local/bin/rig-backup") and not rs.data_in_bin("/usr/local/lib/x.json")


def test_a_row_that_maps_a_data_file_into_bin_is_refused_with_a_message(monkeypatch):
    path = DS + "litellm/providers-registry.json"
    monkeypatch.setitem(rs.NAME_INDEX, path, [rs.Target("104", "/usr/local/bin/providers-registry.json", "write")])
    plan = rs.build_plan([("M", path)])
    assert plan.items == [] and len(plan.refusals) == 1
    why = plan.refusals[0][1]
    assert "data file" in why and "104:/usr/local/bin/providers-registry.json" in why


def test_the_registry_is_repo_owned_in_etc_litellm_and_no_table_row_puts_data_in_bin():
    assert targets("litellm/providers-registry.json") == [("104", "/etc/litellm/providers-registry.json", "write")]
    assert rs.build_plan([("M", DS + "litellm/providers-registry.json")]).refusals == []
    every = [t for ts in rs.NAME_INDEX.values() for t in ts] + [t for r in rs.EXACT.values() for t in r.targets]
    assert every and not [t for t in every if rs.data_in_bin(t.live)]


# -- 4. --restart-units

def test_a_changed_service_is_a_restart_candidate_and_its_hint_offers_the_flag():
    act = rs.post_actions([("109", "/etc/systemd/system/y.service", False), ("109", "/etc/systemd/system/x.timer", False),
                           ("109", "/etc/systemd/system/n.service", True), ("109", "/etc/systemd/system/j@.service", False)], set())
    assert act["units"] == [("109", "y.service")]                  # not a timer, not a new unit, not a template
    assert any("y.service changed" in h and "--restart-units" in h for h in act["hints"])
    act = rs.post_actions([("109", "/etc/systemd/system/y.service", False)], set(), restarted={("109", "y.service")})
    assert act["hints"] == [] and act["units"] == [("109", "y.service")]


def test_only_an_active_simple_service_is_restarted_and_litellm_never():
    states = rs.parse_unit_states("UNIT a.service simple active\nUNIT b.service oneshot inactive\nUNIT c.service simple inactive\n"
                                  "UNIT litellm.service simple active\nUNIT d.service simple active\r\nUNIT e.service - -\n")
    restart, skipped = rs.pick_unit_restarts(["a.service", "b.service", "c.service", "litellm.service", "d.service", "e.service", "f.service"],
                                             states, already=("d.service",))
    assert restart == ["a.service"]
    why = dict(skipped)
    assert "Type=oneshot" in why["b.service"] and "not active" in why["c.service"] and "litellm-reload" in why["litellm.service"]
    assert "already" in why["d.service"] and "Type=-" in why["e.service"] and "unknown" in why["f.service"]


def test_the_unit_state_script_is_read_only():
    s = rs.script_unit_states(["a.service", "b c.service"])
    assert "systemctl show" in s and "'b c.service'" in s
    assert not any(w in s for w in ("restart", "stop", "start", "enable", "kill"))


class FakeTr:
    def __init__(self, states):
        self.states, self.restarted = states, []

    def run(self, host, script, stdin=None, timeout=0):
        if "-p Type" in script:                                    # the read-only state query, not the restart script
            return 0, "".join("UNIT %s %s %s\n" % ((u,) + self.states[u]) for u in self.states)
        self.restarted.append((host, script.split("\n", 1)[0]))
        return 0, "active\n"


def test_restart_units_restarts_what_qualifies_and_says_which(capsys):
    tr = FakeTr({"a.service": ("simple", "active"), "b.service": ("oneshot", "inactive"), "litellm.service": ("simple", "active")})
    act = {"restart": [], "units": [("104", "a.service"), ("104", "b.service"), ("104", "litellm.service")]}
    restarted, failed = rs.restart_changed_units(tr, act, 1700000000)
    out = capsys.readouterr().out
    assert restarted == {("104", "a.service")} and not failed
    assert [r[1] for r in tr.restarted] == ["U=a.service"]
    assert "restart-units: restarted 104:a.service" in out and "b.service left alone" in out and "litellm.service left alone" in out


def test_restart_units_is_a_flag_that_defaults_off():
    src = open(PATH, encoding="utf-8").read()
    assert '"--restart-units", action="store_true"' in src and "restart_units=False" in src


# -- 5. stdout only, and no child reads our stdin

def test_say_writes_to_stdout_only(capsys):
    rs.say("hello")
    rs.say("prompt? ", end="")
    cap = capsys.readouterr()
    assert cap.out == "hello\nprompt? " and cap.err == ""


def test_cli_prints_a_failure_to_stdout_and_exits_4(monkeypatch, capsys):
    def boom(argv):
        raise SystemExit("git rev-parse failed: nope")
    monkeypatch.setattr(rs, "main", boom)
    assert rs.cli(["x"]) == 4
    cap = capsys.readouterr()
    assert "git rev-parse failed: nope" in cap.out and cap.err == ""
    monkeypatch.setattr(rs, "main", lambda argv: (_ for _ in ()).throw(SystemExit(2)))
    with pytest.raises(SystemExit):
        rs.cli(["x"])                                              # a numeric exit passes through


def test_a_host_command_and_a_git_call_never_inherit_our_stdin(monkeypatch):
    seen = []

    def fake_run(argv, **kw):
        seen.append(kw)
        return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
    monkeypatch.setattr(rs.subprocess, "run", fake_run)
    tr = rs.Transport()
    tr.run("109", "echo hi")
    tr.run("109", "cat", stdin=b"data")
    rs.Git("/fake").run("status")
    rs.Git("/fake").run("hash-object", "--stdin", input=b"x")
    assert seen[0]["stdin"] == subprocess.DEVNULL and seen[0]["input"] is None
    assert seen[1]["stdin"] is None and seen[1]["input"] == b"data"
    assert seen[2]["stdin"] == subprocess.DEVNULL
    assert seen[3]["stdin"] is None and seen[3]["input"] == b"x"


def test_the_docstring_warns_against_piping_into_ssh_and_covers_the_registry():
    doc = rs.__doc__
    assert "STDOUT" in doc and "ssh" in doc and "providers-registry.json" in doc and "/etc/litellm" in doc


# ---- 2026-10-18 step 1d: a file moved from devtools-stacks/ to the pinned core at core/ --------------------

CORE_COMMIT = "1" * 40
CORE_TREE = "2" * 40
PIN_TEXT = ("commit %s\ntree %s\nsubject core: pin 11111111\n" % (CORE_COMMIT, CORE_TREE)).encode()
OLD_TOOL, CORE_TOOL = DS + "litellm/litellm-reload", "core/litellm/litellm-reload"
TOOL_LIVE = ("104", "/usr/local/bin/litellm-reload")


def _plan_of(out):
    plan = {}
    for line in out.splitlines():
        if " -> " in line:
            host, live_path, what = line.split(" -> ")[1].split()[:3]
            plan[(host, live_path)] = what
    return plan


def _live_is(content):
    return lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(content) for i in items}   # noqa: E731


def test_the_core_layout_maps_onto_the_old_one_through_one_table():
    for core, old in (("core/litellm/model-guard", DS + "litellm/model-guard"),
                      ("core/litellm/budget_gate.py", DS + "litellm/budget_gate.py"),
                      ("core/lib/env.py", DS + "litellm/lib/env.py"),
                      ("core/lib/notify.py", DS + "litellm/lib/notify.py"),
                      ("core/systemd/model-guard.timer", DS + "systemd/model-guard.timer"),
                      ("core/policy/providers.example.yaml", DS + "litellm/providers.example.yaml")):
        assert rs.core_to_old(core) == old and core in rs.old_to_core(old) and rs.counterparts(core) == [old]
    assert rs.core_to_old("core/quickstart/compose.yaml") is None and rs.core_to_old("core/nothing/x") is None
    assert rs.old_to_core(DS + "host-scripts/review-server") == [] and rs.counterparts(DS + "litellm/lib/env.py")[0] == "core/lib/env.py"


def test_every_row_of_the_table_round_trips():
    # The old layout is gone from the checkout (design step 2 deleted the copies); the table is what remembers where each file stood, so it
    # is held to its own round trip and not to the disk.
    assert len({c for c, _o in rs.CORE_TO_OLD}) == len(rs.CORE_TO_OLD)
    for core_side, old_side in rs.CORE_TO_OLD:
        probe = "core/" + core_side + ("x.py" if core_side.endswith("/") else "")
        assert rs.core_to_old(probe) is not None and probe in rs.old_to_core(rs.core_to_old(probe))


def test_a_core_path_has_the_targets_of_its_old_path():
    for core, old in (("core/litellm/litellm-reload", OLD_TOOL), ("core/litellm/budget_gate.py", DS + "litellm/budget_gate.py"),
                      ("core/systemd/litellm.service", DS + "systemd/litellm.service"), ("core/litellm/tool_probe.py", DS + "litellm/tool_probe.py"),
                      ("core/litellm/model-plan", DS + "litellm/model-plan")):
        assert rs.resolve(core) == rs.resolve(old) and rs.resolve(core).kind == "files"
    assert ("104", "/etc/litellm/budget_gate.py", "write") in targets("litellm/budget_gate.py")


def test_core_paths_that_are_never_installed_are_skips_and_unknown_ones_are_refused():
    for p in ("core/README.md", "core/install.sh", "core/docs/x.md", "core/tests/test_x.py", "core/quickstart/compose.yaml",
              "core/litellm/model-watch.bak-spend-read", "core/litellm/__pycache__/x.cpython-314.pyc"):
        assert rs.resolve(p).kind == "skip", p
    assert rs.resolve("core/unknown/thing").kind == "refuse"
    assert rs.resolve("core/litellm/not-a-known-tool").kind == "refuse"        # its old path is unknown to the table too


def test_a_deleted_file_is_a_skip_when_it_moved_and_a_refusal_when_it_did_not():
    changes = [("D", OLD_TOOL)]
    assert rs.build_plan(changes).refusals                                        # no knowledge of moves: as before
    assert rs.build_plan(changes, moved_to=lambda p: None).refusals
    moved = rs.build_plan(changes, moved_to=lambda p: CORE_TOOL)
    assert not moved.refusals and moved.skips == [(OLD_TOOL, "moved to " + CORE_TOOL)]
    back = rs.build_plan([("D", CORE_TOOL)], moved_to=lambda p: OLD_TOOL)         # the other direction
    assert not back.refusals and back.skips == [(CORE_TOOL, "moved to " + OLD_TOOL)]


def test_moved_in_byte_equal_reads_already_and_writes_nothing(monkeypatch, capsys):
    blobs = {(BASE_SHA, OLD_TOOL): b"tool\n", (NEW_SHA, CORE_TOOL): b"tool\n"}
    git = FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs)
    rc = run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n"))
    out = capsys.readouterr().out
    assert rc == 0 and "DRIFT" not in out and "REFUSED" not in out
    assert _plan_of(out) == {TOOL_LIVE: "already"}
    assert "skip %s (moved to %s)" % (OLD_TOOL, CORE_TOOL) in out


def test_moved_with_a_change_is_a_write_judged_against_the_old_path_base(monkeypatch, capsys):
    blobs = {(BASE_SHA, OLD_TOOL): b"old\n", (NEW_SHA, CORE_TOOL): b"new\n"}
    git = FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs)
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"old\n")) == 0
    out = capsys.readouterr().out
    assert _plan_of(out) == {TOOL_LIVE: "write"}
    assert "base %s new %s" % (rs.md5_of(b"old\n")[:8], rs.md5_of(b"new\n")[:8]) in out
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"edited by hand\n")) == 3    # live is neither: drift
    assert "LIVE DRIFT" in capsys.readouterr().out


def test_the_base_table_that_does_not_know_core_paths_still_judges_a_moved_file_as_an_old_one(monkeypatch, capsys):
    """The rig-ship at <base> is the version before this change: it has no core/ rows. The target existed at base under the old path."""
    with open(PATH, encoding="utf-8") as f:
        real = f.read()
    older = real.replace("    if path.startswith(CORE_PREFIX):\n        return resolve_core(path)\n", "")
    assert older != real and rs.base_table_resolver(older)(CORE_TOOL).kind == "refuse"
    blobs = {(BASE_SHA, OLD_TOOL): b"old\n", (NEW_SHA, CORE_TOOL): b"new\n", (BASE_SHA, "rig/rig-ship"): older.encode()}
    git = FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs)
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"old\n")) == 0
    assert _plan_of(capsys.readouterr().out) == {TOOL_LIVE: "write"}          # not "create", not drift


def test_moving_back_to_the_old_layout_is_the_same_in_the_other_direction(monkeypatch, capsys):
    blobs = {(BASE_SHA, CORE_TOOL): b"tool\n", (NEW_SHA, OLD_TOOL): b"tool\n"}
    git = FakeGit([("D", CORE_TOOL), ("A", OLD_TOOL)], blobs)
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n")) == 0
    out = capsys.readouterr().out
    assert _plan_of(out) == {TOOL_LIVE: "already"} and "moved to %s" % OLD_TOOL in out
    blobs[(NEW_SHA, OLD_TOOL)] = b"changed\n"
    assert run_main(monkeypatch, FakeGit([("D", CORE_TOOL), ("A", OLD_TOOL)], blobs), ["NEW", "--dry-run"], live=_live_is(b"tool\n")) == 0
    assert _plan_of(capsys.readouterr().out) == {TOOL_LIVE: "write"}


def test_a_file_deleted_for_good_is_still_refused(monkeypatch, capsys):
    git = FakeGit([("D", OLD_TOOL)], {(BASE_SHA, OLD_TOOL): b"tool\n"})
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"]) == 2
    assert "deleted in the commit" in capsys.readouterr().out


def test_two_copies_with_different_content_for_one_live_file_are_refused(monkeypatch, capsys):
    blobs = {(NEW_SHA, CORE_TOOL): b"a\n", (NEW_SHA, OLD_TOOL): b"b\n"}
    git = FakeGit([("A", CORE_TOOL), ("M", OLD_TOOL)], blobs)
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"]) == 2
    assert "two sources, different content" in capsys.readouterr().out


# -- the pin

def test_the_pin_file_is_read_leniently_and_the_guard_compares_the_tree():
    assert rs.parse_core_pin(PIN_TEXT) == {"commit": CORE_COMMIT, "tree": CORE_TREE}
    assert rs.parse_core_pin("commit: %s\ntree=%s\n" % (CORE_COMMIT, CORE_TREE)) == {"commit": CORE_COMMIT, "tree": CORE_TREE}
    assert rs.parse_core_pin("commit abc\ntree def\n") is None and rs.parse_core_pin("") is None
    assert rs.pin_refusal(None, None) == ""                          # neither core/ nor core.pin (a rollback, or before the switch): a no-op
    assert "no core.pin" in rs.pin_refusal(None, CORE_TREE)          # core/ without its pin: refused (tests/test_core_pin_guards.py)
    assert rs.pin_refusal(PIN_TEXT, CORE_TREE) == ""
    assert "pins %s" % ("3" * 12) in rs.pin_refusal(PIN_TEXT.replace(b"2" * 40, b"3" * 40), CORE_TREE)
    assert "no core/" in rs.pin_refusal(PIN_TEXT, None) and "no `commit`" in rs.pin_refusal(b"garbage", CORE_TREE)


def test_a_core_that_differs_from_the_pinned_tree_is_refused_and_nothing_is_asked(monkeypatch, capsys):
    blobs = {(NEW_SHA, "core.pin"): PIN_TEXT, (NEW_SHA, CORE_TOOL): b"tool\n"}
    git = FakeGit([("A", CORE_TOOL)], blobs, trees={(NEW_SHA, "core"): "9" * 40})
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"]) == 2                  # live_md5s / live_core_pin / record would fail the test
    out = capsys.readouterr().out
    assert "REFUSED" in out and "core.pin pins %s" % CORE_TREE[:12] in out and "core/ is tree %s" % ("9" * 12) in out


def test_a_record_only_batch_is_refused_too_when_the_pin_does_not_match(monkeypatch, capsys):
    git = FakeGit([], {(NEW_SHA, "core.pin"): PIN_TEXT}, trees={})                # core.pin names a tree, the commit has no core/
    assert run_main(monkeypatch, git, ["NEW", "--yes"]) == 2
    assert "no core/" in capsys.readouterr().out


def test_without_a_core_and_without_a_core_pin_the_guard_does_nothing_and_core_pin_is_not_read(monkeypatch, capsys):
    blobs = {(BASE_SHA, OLD_TOOL): b"tool\n", (NEW_SHA, CORE_TOOL): b"tool\n"}
    git = FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs)                                    # a rollback: neither core/ nor core.pin
    assert run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n")) == 0       # live_core_pin would fail the test
    assert "CORE_PIN" not in capsys.readouterr().out


def test_a_matching_pin_with_core_files_plans_the_core_pin_write(monkeypatch, capsys):
    blobs = {(BASE_SHA, OLD_TOOL): b"tool\n", (NEW_SHA, CORE_TOOL): b"tool\n", (NEW_SHA, "core.pin"): PIN_TEXT}
    git = FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs, trees={(NEW_SHA, "core"): CORE_TREE})
    rc = run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n"), pin_live=lambda tr, tolerant=False: "0" * 40)
    out = capsys.readouterr().out
    assert rc == 0 and _plan_of(out)[("104", rs.CORE_PIN_LIVE)] == "write" and "write core commit %s" % CORE_COMMIT[:12] in out
    assert _plan_of(out)[TOOL_LIVE] == "already"
    rc = run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n"), pin_live=lambda tr, tolerant=False: CORE_COMMIT)
    assert rc == 0 and _plan_of(capsys.readouterr().out)[("104", rs.CORE_PIN_LIVE)] == "already"


def test_an_unreachable_104_fails_a_dry_run_of_the_pin_check(monkeypatch, capsys):
    blobs = {(NEW_SHA, "core.pin"): PIN_TEXT, (NEW_SHA, CORE_TOOL): b"tool\n", (BASE_SHA, OLD_TOOL): b"tool\n"}
    git = FakeGit([("A", CORE_TOOL), ("D", OLD_TOOL)], blobs, trees={(NEW_SHA, "core"): CORE_TREE})
    rc = run_main(monkeypatch, git, ["NEW", "--dry-run"], live=_live_is(b"tool\n"), pin_live=lambda tr, tolerant=False: rs.UNREACHABLE)
    assert rc == 4 and "hosts NOT checked" in capsys.readouterr().out


def test_a_pin_only_change_with_nothing_else_to_write_still_ships_the_core_pin(monkeypatch, capsys):
    """Step 1c: every item is `already`, zero writes - the ship's one write is CORE_PIN on 104, then it is verified."""
    blobs = {(NEW_SHA, "core.pin"): PIN_TEXT, (NEW_SHA, "core/README.md"): b"doc\n"}
    git = FakeGit([("A", "core/README.md")], blobs, trees={(NEW_SHA, "core"): CORE_TREE})
    ran, recorded = [], []

    class Tr:
        def run(self, host, script, stdin=None, timeout=0):
            ran.append((host, script))
            if script == "date +%s":
                return 0, "1700000000\n"
            if "mktemp" in script:
                return 0, "WROTE /etc/litellm/CORE_PIN\n"
            if "NOW-HTTP" in script:
                return 0, "TB-oh-telegram 0\nTB-review-server 0\nNOW-HTTP 200\nRIGCORE x\n"
            return 0, "GATEWAY-HTTP 200\nMODELPLAN x\nCORE_PIN %s\n" % CORE_COMMIT

    monkeypatch.setattr(rs, "Transport", Tr)
    rc = run_main(monkeypatch, git, ["NEW", "--yes"], live=lambda *a, **k: {}, pin_live=lambda tr, tolerant=False: None,
                  record=lambda *a, **k: recorded.append(a[1]))
    out = capsys.readouterr().out
    writes = [s for h, s in ran if "mktemp" in s]
    assert rc == 0 and recorded == [NEW_SHA] and len(writes) == 1 and ran[0][0] == "109"
    assert "commit=%s" % CORE_COMMIT in writes[0] and "f=/etc/litellm/CORE_PIN" in writes[0]
    assert "CORE_PIN on 104: %s OK" % CORE_COMMIT[:12] in out


def test_the_core_pin_scripts_write_one_line_atomically_and_refuse_an_odd_commit():
    w = rs.script_core_pin_write(CORE_COMMIT)
    assert "f=/etc/litellm/CORE_PIN" in w and "commit=" + CORE_COMMIT in w
    assert w.index("mktemp") < w.index("mv -f") and "printf '%s\\n' \"$commit\"" in w and "[!0-9a-f]" in w
    assert "MISSING" in rs.script_core_pin_read() and "/etc/litellm/CORE_PIN" in rs.script_verify_104()


def test_the_live_core_pin_reader_tells_a_sha_from_a_missing_file_from_a_dead_host():
    class Tr:
        def __init__(self, rc, out):
            self.rc, self.out = rc, out

        def run(self, host, script, stdin=None, timeout=0):
            assert host == "104"
            return self.rc, self.out

    assert rs.live_core_pin(Tr(0, CORE_COMMIT + "\n")) == CORE_COMMIT
    assert rs.live_core_pin(Tr(0, "MISSING\n")) is None
    assert rs.live_core_pin(Tr(255, "ssh: no route"), tolerant=True) == rs.UNREACHABLE
    with pytest.raises(SystemExit):
        rs.live_core_pin(Tr(255, "ssh: no route"))


def test_the_real_git_diff_and_tree_look_at_core_too(monkeypatch):
    seen = []

    def fake_run(self, *args, check=True, input=None):
        seen.append(args)
        return types.SimpleNamespace(returncode=0, stdout=b"M\0core/x\0" if args[0] == "diff" else b"abc\n", stderr=b"")

    monkeypatch.setattr(rs.Git, "run", fake_run)
    g = rs.Git("/fake")
    assert g.changes("a", "b") == [("M", "core/x")] and seen[0][-4:] == ("--", "devtools-stacks", "core", "release.toml")
    assert g.tree("b", "core") == "abc" and seen[1][:2] == ("rev-parse", "--verify")


def test_a_new_row_whose_live_file_is_already_the_base_blob_is_judged_against_the_base():
    it = rs.Item(DS + "canvas-workspace/rig-tools/x.py", "M", "109", "/root/canvas-workspace/rig-tools/x.py", "write")
    no_row = lambda path: rs.Res("refuse", [], (), "")
    assert rs.effective_base_md5(it, "aa", no_row, "aa") == "aa"
    assert rs.effective_base_md5(it, "aa", no_row, "bb") is None
    assert rs.effective_base_md5(it, "aa", no_row) is None


def test_the_rendered_workspace_skill_is_a_record_of_its_template():
    res = rs.resolve(DS + "openhands-canvas/skills/01-workspace.md")
    assert res.kind == "skip" and "oh-workspace-skill" in res.reason
    assert rs.resolve(DS + "openhands-canvas/skills/other.md").kind == "files"     # any other room skill ships (2026-10-23)


def test_the_move_tool_library_and_the_shared_copy_list_do_not_run_the_rigcore_installer():
    """Neither is in the rigcore release (it holds rigcore/, moves.json, bridge.py and goal-watch.py): changing the list that names a shared
    helper's source (design step 2 points it at core/lib) must not swap a release and restart review-server and studio-bridge."""
    for name in ("_movelib.py", "shared-copies.json"):
        res = rs.resolve(DS + "rig-core/" + name)
        assert res.kind == "skip" and not res.installers and not res.targets, name
    assert rs.resolve(DS + "rig-core/rigcore/common/places.py").installers == ("rigcore",)      # a module of the package still does
    assert rs.resolve(DS + "rig-core/moves.json").installers == ("rigcore",)

# -- 3. a row that gains a target for a file the diff does not list (live 2026-10-19: serv1 filestore.py, ~60 drop-ins)

def _plan_lines(out):
    """{(host, live): the text after the live path} of every PLAN row."""
    rows = {}
    for line in out.splitlines():
        if " -> " in line:
            host, live_path, rest = line.split(" -> ")[1].split(None, 2)
            rows[(host, live_path)] = rest
    return rows


def _base_src_with(path, targets):
    """A base table whose only row is `path` -> `targets` [(host, live)]; everything else refused."""
    rows = ", ".join("T(%r, %r, 'write')" % t for t in targets)
    return BASE_TABLE_SRC.split("def resolve")[0] + (
        "def resolve(path):\n    if path == %r:\n        return R('files', [%s], (), '')\n    return R('refuse', [], (), '')\n" % (path, rows))


def test_an_unchanged_file_whose_row_gained_a_host_is_planned_for_that_host_only(monkeypatch, capsys):
    blobs = {(BASE_SHA, FILESTORE): b"same\n", (NEW_SHA, FILESTORE): b"same\n", (BASE_SHA, "rig/rig-ship"): BASE_TABLE_SRC.encode()}
    live = lambda tr, items, tolerant=False: {(i.host, i.live): None for i in items}   # noqa: E731
    rc = run_main(monkeypatch, FakeGit([], blobs, files=[FILESTORE]), ["NEW", "--dry-run"], live=live)
    out = capsys.readouterr().out
    rows = _plan_lines(out)
    assert rc == 0 and "DRIFT" not in out
    assert rows[("serv1", "/usr/local/lib/filestore.py")].startswith("create - new target of an unchanged file")
    assert ("109", "/usr/local/lib/filestore.py") not in rows                  # the base table had it: not planned
    assert rows[("109", "/root/.openhands-canvas/hooks/filestore.py")].startswith("create - new target of an unchanged file")   # 109's new path
    assert {h for h, _l in rows} == {"104", "105", "109", "serv1"} and "installer:" not in out   # no installer for an unchanged file
    assert "5 new target(s) of unchanged files" in out


def test_an_unchanged_file_whose_new_target_is_already_live_is_reported_already(monkeypatch, capsys):
    blobs = {(BASE_SHA, FILESTORE): b"same\n", (NEW_SHA, FILESTORE): b"same\n", (BASE_SHA, "rig/rig-ship"): BASE_TABLE_SRC.encode()}
    md5 = rs.md5_of(b"same\n")
    live = lambda tr, items, tolerant=False: {(i.host, i.live): md5 for i in items}   # noqa: E731
    assert run_main(monkeypatch, FakeGit([], blobs, files=[FILESTORE]), ["NEW", "--dry-run"], live=live) == 0
    rest = _plan_lines(capsys.readouterr().out)[("serv1", "/usr/local/lib/filestore.py")]
    assert rest.startswith("already live (nothing to do) - new target of an unchanged file")


def test_a_unit_joining_the_shared_dropin_row_gets_its_dropin_though_the_file_is_unchanged(monkeypatch, capsys):
    every = rs.onfailure_targets()
    assert len(every) > 5
    old = [(t.host, t.live) for t in every[:-1]]                                # the table before the last unit was listed
    blobs = {(BASE_SHA, rs.ONFAILURE_SHARED): b"[Unit]\n", (NEW_SHA, rs.ONFAILURE_SHARED): b"[Unit]\n",
             (BASE_SHA, "rig/rig-ship"): _base_src_with(rs.ONFAILURE_SHARED, old).encode()}
    live = lambda tr, items, tolerant=False: {(i.host, i.live): None for i in items}   # noqa: E731
    assert run_main(monkeypatch, FakeGit([], blobs, files=[rs.ONFAILURE_SHARED]), ["NEW", "--dry-run"], live=live) == 0
    rows = _plan_lines(capsys.readouterr().out)
    assert list(rows) == [(every[-1].host, every[-1].live)]
    assert rows[(every[-1].host, every[-1].live)].startswith("create - new target of an unchanged file")


def test_an_unchanged_file_with_unchanged_targets_is_not_planned(monkeypatch, capsys):
    with open(PATH, "rb") as f:
        same_table = f.read()
    blobs = {(BASE_SHA, FILESTORE): b"same\n", (NEW_SHA, FILESTORE): b"same\n", (BASE_SHA, "rig/rig-ship"): same_table}
    files = [FILESTORE, rs.ONFAILURE_SHARED, DS + "host-scripts/review-server"]
    assert rs.new_target_items(files, rs.base_table_resolver(same_table)) == []
    assert run_main(monkeypatch, FakeGit([], blobs, files=files), ["NEW", "--dry-run"]) == 0       # no host is asked
    assert "nothing to put on a host" in capsys.readouterr().out


def test_new_target_items_leave_out_the_diffed_paths_unknown_base_tables_and_installer_checks():
    resolve = rs.base_table_resolver(BASE_TABLE_SRC)
    assert rs.new_target_items([FILESTORE], None) == []                          # no base table: every target is assumed old
    assert rs.new_target_items([FILESTORE], resolve, skip={FILESTORE}) == []     # the diff plans it (effective_base_md5 judges it)

    def raises(path):
        raise RuntimeError("older table")

    assert rs.new_target_items([FILESTORE], raises) == []
    got = rs.new_target_items([FILESTORE, DS + "host-scripts/README.md", DS + "no/such/file"], resolve)
    assert {it.path for it in got} == {FILESTORE} and all(it.status == "U" and it.role == "write" for it in got)
    stub = lambda path: rs.Res("files", [rs.Target("109", "/x", "check"), rs.Target("109", "/y", "write")], (), "")   # noqa: E731
    assert [it.live for it in rs.new_target_items(["p"], lambda path: rs.Res("refuse", [], (), ""), resolve_now=stub)] == ["/y"]


def test_git_tree_files_reads_one_nul_separated_listing(monkeypatch):
    seen = []

    def fake_run(self, *args, check=True, input=None):
        seen.append(args)
        return types.SimpleNamespace(returncode=0, stdout=b"core/a.py\0devtools-stacks/b c.py\0", stderr=b"")

    monkeypatch.setattr(rs.Git, "run", fake_run)
    assert rs.Git("/fake").tree_files("abc") == ["core/a.py", "devtools-stacks/b c.py"]
    assert seen == [("ls-tree", "-r", "--name-only", "-z", "abc", "--", "devtools-stacks", "core", "release.toml")]


# -- 4. the record step removes what the commit deleted (design step 2 deleted 155 files that then stayed on disk as untracked copies)

def _g(cwd, *args, **kw):
    return subprocess.run(("git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd)) + args, check=True, capture_output=True, **kw).stdout


def _two_commits(tmp_path):
    """A repo at its second commit: a.txt changed, d/gone.txt and d/edited.txt deleted, keep.txt as it was. -> (repo, old sha, new sha)."""
    repo = tmp_path / "repo"
    (repo / "d").mkdir(parents=True)
    for name, text in (("a.txt", "1\n"), ("keep.txt", "k\n"), ("d/gone.txt", "gone\n"), ("d/edited.txt", "orig\n")):
        (repo / name).write_text(text)
    _g(repo, "init", "-q")
    _g(repo, "add", "-A")
    _g(repo, "commit", "-qm", "one")
    old = _g(repo, "rev-parse", "HEAD").decode().strip()
    (repo / "a.txt").write_text("2\n")
    _g(repo, "rm", "-q", "d/gone.txt", "d/edited.txt")
    _g(repo, "commit", "-qam", "two")
    new = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "branch", "-f", "installed", new)
    _g(repo, "checkout", "-q", "--detach", old)               # the checkout is still at the old commit and files
    return repo, old, new


def test_a_file_the_commit_deleted_is_removed_from_the_main_checkout_and_an_edited_one_is_kept(tmp_path):
    repo, old, new = _two_commits(tmp_path)
    (repo / "d" / "edited.txt").write_text("my own change\n")
    _g(repo, "reset", "-q", "--mixed", "installed")
    removed, kept = rs.refresh_checkout_files(str(repo), old, new)
    assert removed == ["d/gone.txt"] and kept == ["d/edited.txt"]
    assert not (repo / "d" / "gone.txt").exists() and (repo / "d" / "edited.txt").read_text() == "my own change\n"
    assert (repo / "a.txt").read_text() == "2\n" and (repo / "keep.txt").read_text() == "k\n"       # a changed file takes the new version


def test_a_truncated_file_is_healed_from_the_commit_and_one_empty_in_the_commit_too_is_left(tmp_path):
    repo, old, new = _two_commits(tmp_path)
    (repo / "a.txt").write_bytes(b"")                          # changed by the commit, emptied by a sync: not an edit
    (repo / "empty.txt").write_bytes(b"")                      # untracked: never touched
    _g(repo, "reset", "-q", "--mixed", "installed")
    removed, kept = rs.refresh_checkout_files(str(repo), old, new)
    assert "a.txt" not in kept and (repo / "a.txt").read_text() == "2\n"
    (repo / "keep.txt").write_bytes(b"")                       # outside this ship's diff: the refresh does not see it, the heal does
    assert rs.heal_empty_files(str(repo)) == ["keep.txt"] and (repo / "keep.txt").read_text() == "k\n"
    assert rs.heal_empty_files(str(repo)) == [] and (repo / "empty.txt").read_bytes() == b""


def test_the_directories_a_removal_empties_go_with_it_and_a_crlf_copy_still_counts_as_the_old_one(tmp_path):
    repo, old, new = _two_commits(tmp_path)
    (repo / "d" / "gone.txt").write_bytes(b"gone\r\n")       # MEGA/Windows rewrites line endings
    (repo / "d" / "edited.txt").write_bytes(b"orig\r\n")
    _g(repo, "reset", "-q", "--mixed", "installed")
    removed, kept = rs.refresh_checkout_files(str(repo), old, new)
    assert sorted(removed) == ["d/edited.txt", "d/gone.txt"] and kept == []
    assert not (repo / "d").exists() and (repo / "keep.txt").exists()
    assert rs.refresh_checkout_files(str(repo), old, new)[0] == []      # a second run removes nothing more


def test_a_changed_file_is_written_whole_through_a_rename_with_its_mode_and_no_temp_file_left(tmp_path):
    repo, old, new = _two_commits(tmp_path)
    script = "#!/bin/sh\necho 1\n"
    (repo / "run.sh").write_text(script)
    os.chmod(repo / "run.sh", 0o755)
    _g(repo, "add", "-A")
    _g(repo, "update-index", "--chmod=+x", "run.sh")
    _g(repo, "commit", "-qm", "three")
    newer = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "branch", "-f", "installed", newer)
    _g(repo, "checkout", "-q", "--detach", new)
    _g(repo, "reset", "-q", "--mixed", "installed")
    removed, kept = rs.refresh_checkout_files(str(repo), new, newer)
    assert kept == [] and (repo / "run.sh").read_text() == script
    assert os.stat(repo / "run.sh").st_mode & 0o111
    assert not [p for p in os.listdir(repo) if p.endswith(".rig-ship-tmp")]


def test_a_copy_older_than_the_last_ship_takes_the_new_version_and_a_real_edit_is_still_kept(tmp_path):
    """2026-10-27: the main checkout's OPERATOR.md lagged 557 lines behind; every ship compared it with the previous version only, called
    it "edited" and kept it, and MEGA carried the old text to CT 109. A copy whose every line some committed version had is old text."""
    repo, old, new = _two_commits(tmp_path)
    (repo / "a.txt").write_text("3\nsecond line\n")
    (repo / "keep.txt").write_text("k\nk2\n")
    _g(repo, "commit", "-qam", "three")
    newer = _g(repo, "rev-parse", "HEAD").decode().strip()
    _g(repo, "branch", "-f", "installed", newer)
    _g(repo, "checkout", "-q", "--detach", new)
    (repo / "a.txt").write_text("1\n")                         # two versions old: nothing a person wrote
    (repo / "keep.txt").write_text("k\nmy own line\n")         # a line no commit had: an edit
    _g(repo, "reset", "-q", "--mixed", "installed")
    removed, kept = rs.refresh_checkout_files(str(repo), new, newer)
    assert (repo / "a.txt").read_text() == "3\nsecond line\n" and "a.txt" not in kept
    assert kept == ["keep.txt"] and (repo / "keep.txt").read_text() == "k\nmy own line\n"


def test_the_ct109_record_script_removes_the_deleted_files_the_same_way(tmp_path):
    repo, old, new = _two_commits(tmp_path)
    mega = tmp_path / "mega"
    mega.mkdir()
    _g(mega, "init", "-q")
    _g(mega, "fetch", "-q", str(repo), old)
    _g(mega, "checkout", "-q", "--detach", "FETCH_HEAD")
    (mega / "d" / "edited.txt").write_text("edited on 109\n")
    bundle = subprocess.run(["git", "-C", str(repo), "bundle", "create", "-", "installed", "--not", old], check=True, capture_output=True).stdout
    old_checkout = rs.MEGA_CHECKOUT
    rs.MEGA_CHECKOUT = str(mega)
    try:
        script = rs.script_record_109().replace("/root/inst.bundle", str(tmp_path / "inst.bundle"))
    finally:
        rs.MEGA_CHECKOUT = old_checkout
    done = subprocess.run(conftest.bash_argv(script), input=bundle, capture_output=True, cwd=str(tmp_path), timeout=60)
    lines = done.stdout.decode().strip().splitlines()
    assert done.returncode == 0, done.stderr
    assert "removed, deleted in the commit: d/gone.txt" in lines
    assert [ln for ln in lines if ln.startswith("kept, edited locally: d/edited.txt")]
    assert lines[-1] == new[:len(lines[-1])]                  # the last line is the new HEAD
    assert not (mega / "d" / "gone.txt").exists() and (mega / "d" / "edited.txt").read_text() == "edited on 109\n"
    assert _g(mega, "rev-parse", "installed").decode().strip() == new


def test_the_record_script_removes_before_it_moves_the_branch_and_names_the_old_head_first():
    script = rs.script_record_109()
    assert script.index("OLD=$(git rev-parse HEAD)") < script.index("git fetch") < script.index("reset -q --mixed FETCH_HEAD")
    assert script.index("reset -q --mixed FETCH_HEAD") < script.index("--diff-filter=D") < script.index("update-ref refs/heads/installed")
    assert "--no-renames" in script                       # a rename would hide the deleted half from `--name-only`


def test_a_new_script_or_program_file_is_created_executable_whatever_git_says():
    assert rs.new_file_mode("/usr/local/bin/tool", b"x = 1\n", "644") == "755"
    assert rs.new_file_mode("/usr/local/lib/free-llm/tool.py", b"#!/usr/bin/env python3\n", "644") == "755"
    assert rs.new_file_mode("/etc/systemd/system/x.service", b"[Unit]\n", "644") == "644"
    assert rs.new_file_mode("/usr/local/lib/free-llm/mod.py", b"import os\n", "644") == "644"
    assert rs.new_file_mode("/usr/local/lib/x", None, "755") == "755"


# ---- a file COPY'd into a stack's image: installed by the ship (G1), proved by `baked-files check` ---------------

SK = DS + "serverkit-mcp/server.py"
SCRIPT = DS + "host-scripts/review-server"            # an ordinary 109 write, to show the rest of the commit still ships
NEW_SK = b"server = 2\n"
OLD_SK = b"server = 1\n"


def baked_entry(file="server.py", context=None, container=None, service="serverkit-mcp", path="/app/server.py"):
    return {"stack": "serverkit-mcp", "service": service, "file": file, "container_path": path,
            "context_md5": context, "container_md5": container, "state": "match" if context == container else "differ_in_container"}


def baked_git(changes=None):
    blobs = {(BASE_SHA, SK): OLD_SK, (NEW_SHA, SK): NEW_SK, (BASE_SHA, SCRIPT): b"old\n", (NEW_SHA, SCRIPT): b"new\n"}
    return FakeGit(changes or [("M", SK)], blobs)


def baked_says(entries, asked=None):
    def fn(tr, stacks):
        if asked is not None:
            asked.append(sorted(stacks))
        return {s: entries for s in stacks}
    return fn


def test_the_baked_rows_of_the_table_name_a_stack_and_a_file_and_nothing_else_does():
    assert rs.baked_row(SK) == ("serverkit-mcp", "server.py")
    assert rs.baked_row(DS + "snippet-mcp/write_code.py") == ("snippet-mcp", "write_code.py")
    for path in (DS + "studio-bridge/Dockerfile", DS + "canvas-workspace/ai_command.py", DS + "app-stacks/x/compose.yaml",
                 DS + "serverkit-mcp/", "core/serverkit-mcp/server.py", "serverkit-mcp/server.py"):
        assert rs.baked_row(path) is None, path
    # every baked row is one of the "COPY'd into its image" rows, and no other row is marked
    assert [p for p, _w, *k in rs.MANUAL_PREFIXES if rs.BAKED in k] == ["serverkit-mcp/", "conversation-mcp/", "websearch-mcp/", "snippet-mcp/"]


def test_parse_baked_check_reads_the_list_through_noise_and_none_when_there_is_no_list():
    text = "warning: x\n" + '[\n {"file": "server.py", "context_md5": "a"}\n]\n'
    assert rs.parse_baked_check(text) == [{"file": "server.py", "context_md5": "a"}]
    assert rs.parse_baked_check("sh: 1: baked-files: not found\n") is None
    assert rs.parse_baked_check("[]") == []



def test_settle_baked_installs_every_listed_baked_file_and_verifies_only_when_both_md5s_are_new():
    """G1 (design 2026-10-25): a file `baked-files check` lists as baked is the SHIP's to install - written into the build context, then
    `baked-files sync` - unless the context and the container already hold the new blob (verify only)."""
    new = rs.md5_of(NEW_SK)
    old = rs.md5_of(OLD_SK)
    refusals = [(SK, rs.resolve(SK).reason)]

    def settle(entries):
        return rs.settle_baked(refusals, {SK: "M"}, lambda p: new, {"serverkit-mcp": entries})

    done, kept = settle([baked_entry(context=new, container=new)])
    assert kept == [] and [(d.path, d.stack, d.file, d.container_path, d.md5, d.sync) for d in done] == [
        (SK, "serverkit-mcp", "server.py", "/app/server.py", new, False)]
    for context, container in ((old, old), (new, old), (old, new), (new, None)):
        done, kept = settle([baked_entry(context=context, container=container)])
        assert kept == [] and [d.sync for d in done] == [True], (context, container)


def test_settle_baked_keeps_a_file_baked_files_does_not_list_and_a_check_that_could_not_be_read():
    new = rs.md5_of(NEW_SK)
    why = rs.resolve(SK).reason
    done, kept = rs.settle_baked([(SK, why)], {SK: "M"}, lambda p: new, {"serverkit-mcp": [baked_entry(file="other.py", context=new, container=new)]})
    assert done == [] and why in kept[0][1] and "lists no baked file server.py" in kept[0][1]
    done, kept = rs.settle_baked([(SK, why)], {SK: "M"}, lambda p: new, {"serverkit-mcp": "rc=127: not found"})
    assert done == [] and why in kept[0][1] and "rc=127" in kept[0][1]


def test_settle_baked_never_clears_a_deletion_nor_a_refusal_it_does_not_own():
    new = rs.md5_of(NEW_SK)
    why = rs.resolve(SK).reason
    good = {"serverkit-mcp": [baked_entry(context=new, container=new)]}
    assert rs.settle_baked([(SK, why)], {SK: "D"}, lambda p: new, good) == ([], [(SK, why)])
    other = (DS + "studio-bridge/Dockerfile", rs.resolve(DS + "studio-bridge/Dockerfile").reason)
    assert rs.settle_baked([other, (SK, "some other reason")], {SK: "M"}, lambda p: new, good) == ([], [other, (SK, "some other reason")])


def test_a_changed_baked_file_is_planned_as_a_write_into_the_build_context_then_a_sync(monkeypatch, capsys):
    old = rs.md5_of(OLD_SK)
    asked = []
    live = lambda tr, items, tolerant=False: {(i.host, i.live): old if i.live.startswith("/opt/stacks/") else rs.md5_of(b"old\n") for i in items}   # noqa: E731
    rc = run_main(monkeypatch, baked_git([("M", SK), ("M", SCRIPT)]), ["NEW", "--dry-run"], live=live,
                  baked=baked_says([baked_entry(context=old, container=old)], asked))
    out = capsys.readouterr().out
    assert rc == 0 and "REFUSED" not in out and "DRIFT" not in out and asked == [["serverkit-mcp"]]
    rows = [ln for ln in out.splitlines() if ln.lstrip().startswith("serverkit-mcp/server.py")]
    assert any("/opt/stacks/serverkit-mcp/server.py" in ln and " write " in ln for ln in rows)
    assert any("then baked-files sync --stack serverkit-mcp" in ln for ln in rows)
    assert any("host-scripts/review-server" in ln and "write" in ln for ln in out.splitlines())      # the rest of the commit ships too


def test_a_baked_file_already_in_context_and_container_is_verify_only(monkeypatch, capsys):
    new = rs.md5_of(NEW_SK)
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"old\n") for i in items}   # noqa: E731
    rc = run_main(monkeypatch, baked_git([("M", SK), ("M", SCRIPT)]), ["NEW", "--dry-run"], live=live,
                  baked=baked_says([baked_entry(context=new, container=new)]))
    out = capsys.readouterr().out
    line = next(ln for ln in out.splitlines() if ln.lstrip().startswith("serverkit-mcp/server.py"))
    assert rc == 0 and "already in the context and the container" in line and "verify only" in line


def test_verify_fails_and_nothing_is_recorded_when_the_container_does_not_hold_the_new_file(monkeypatch, capsys):
    new, old = rs.md5_of(NEW_SK), rs.md5_of(OLD_SK)
    answers = iter([[baked_entry(context=new, container=new)], [baked_entry(context=new, container=old)]])

    class Tr:
        def run(self, host, script, stdin=None, timeout=0):
            if script == "date +%s":
                return 0, "1700000000\n"
            if "NOW-HTTP" in script:
                return 0, "TB-oh-telegram 0\nTB-review-server 0\nNOW-HTTP 200\n"
            return 0, "GATEWAY-HTTP 200\n"

    monkeypatch.setattr(rs, "Transport", Tr)
    rc = run_main(monkeypatch, baked_git(), ["NEW", "--yes"], live=lambda *a, **k: {}, baked=lambda tr, stacks: {s: next(answers) for s in stacks})
    out = capsys.readouterr().out
    assert rc == 1 and "MISMATCH" in out and "VERIFY FAILED" in out


def test_the_check_runs_baked_files_read_only_by_its_full_path():
    seen = []

    class Tr:
        def run(self, host, script, stdin=None, timeout=0):
            seen.append((host, script))
            return 1, '[\n {"file": "server.py", "context_md5": "a", "container_md5": "b"}\n]\n'      # exit 1 on a difference still has the list

    got = rs.live_baked(Tr(), ["serverkit-mcp", "serverkit-mcp"])
    assert got == {"serverkit-mcp": [{"file": "server.py", "context_md5": "a", "container_md5": "b"}]}
    assert seen == [("109", "/usr/local/bin/baked-files check --stack serverkit-mcp")]


def test_g2_g3_the_room_profiles_subagents_and_guard_config_are_applied_after_the_ship():
    """Toolchain packs design 2026-10-25, G2/G3: a changed worker-tool-profiles.json is rendered into the canvas's worker profiles, a
    changed sub-agent or hooks.json is written where oh-hooks-apply reads it and applied - by the ship, detached, never by hand."""
    assert targets("canvas-workspace/hooks.json") == [("109", "/root/canvas-workspace/hooks.json", "write")]
    assert targets("oh-subagents/test_runner.md") == [("109", "/root/oh-subagents/test_runner.md", "write")]
    changed = [("109", "/etc/openhands/worker-tool-profiles.json", False), ("109", "/root/oh-subagents/test_runner.md", False),
               ("109", "/root/canvas-workspace/hooks.json", False)]
    assert rs.post_runs(changed) == [("109", "canvas-worker-profiles-apply", "/usr/local/bin/canvas-worker-profiles"),
                                     ("109", "oh-hooks-apply-run", "/usr/local/bin/oh-hooks-apply")]


def test_the_sync_data_and_its_reader_reach_the_app_host_and_the_rigcore_release():
    """design 2026-10-25 project sources and sync, s4: the ignore list and the unit seed beside the app host's projectsource.py (rig-sync/), and
    rigcore package data through the installer (rigcore/sync/); the serv1 mount guard is a shipped file now, not a hand-installed one."""
    for name in ("ignore.default", "units.json"):
        res = rs.resolve(DS + "sync/" + name)
        assert res.kind == "files" and res.installers == ("rigcore",), res
        assert [(t.host, t.live) for t in res.targets] == [("105", "/usr/local/lib/rig-sync/" + name)]
    assert targets("rig-core/rigcore/common/projectsource.py") == [("105", "/usr/local/lib/projectsource.py", "write")]
    assert targets("host-scripts/rig-mega-mount-guard") == [("serv1", "/usr/local/bin/rig-mega-mount-guard", "write")]


# ---- a procedure file whose live copy already holds the change is "already live", not a refusal (task rig-ship-2026-10-26-a-procedure-file-...) ----

COMPOSE = DS + "studio-bridge/compose.yaml"
RIG_CONF = DS + "host-scripts/rig.conf"
OLD_COMPOSE = b"bind: /mnt/mega/old-name/x\n"
NEW_COMPOSE = b"bind: /mnt/mega/free-llm-studio/x\n"
OLD_CONF = b"# per host\nKIT_DIR=old-name\nROOT=/opt/data\n"
NEW_CONF = b"# per host\nKIT_DIR=free-llm-studio\nROOT=/opt/data\n"
COMPOSE_LIVE = ("109", "/opt/stacks/studio-bridge/compose.yaml")


def _reasons(*paths):
    return [(p, rs.resolve(p).reason) for p in paths]


def _blobs(path):
    return {COMPOSE: (OLD_COMPOSE, NEW_COMPOSE), RIG_CONF: (OLD_CONF, NEW_CONF)}[path]


def test_the_procedure_rows_name_where_a_stack_file_lives_and_nothing_else_does():
    assert rs.procedure_row(COMPOSE) == ("stack", "109", "/opt/stacks/studio-bridge/compose.yaml")
    assert rs.procedure_row(DS + "studio-bridge/Dockerfile") == ("stack", "109", "/opt/stacks/studio-bridge/Dockerfile")
    assert rs.procedure_row(DS + "searxng/settings.yml") == ("stack", "109", "/opt/stacks/searxng/settings.yml")
    assert rs.procedure_row(RIG_CONF) == ("conf", None, None)
    for path in (DS + "studio-bridge/data/state.json", DS + "serverkit-mcp/server.py", DS + "app-stacks/x/compose.yaml", DS + "searxng/",   # a directory is no file
                 DS + "studio-bridge/compose.yaml.bak", "studio-bridge/compose.yaml", DS + "host-scripts/rig.confx"):
        assert rs.procedure_row(path) is None, path


def test_changed_conf_lines_are_the_added_and_changed_pairs_only():
    assert rs.changed_conf_lines(OLD_CONF.decode(), NEW_CONF.decode()) == [("KIT_DIR", "free-llm-studio")]
    assert rs.changed_conf_lines(None, "A=1\n# c\nB='two'\n") == [("A", "1"), ("B", "two")]
    assert rs.changed_conf_lines("A=1\nB=2\n", "A=1\n") == [], "a removed key is no line to prove"
    assert rs.changed_conf_lines("A=1\n", "# only a comment\nA=1\n") == []


def test_a_stack_file_whose_live_md5_equals_the_blob_is_settled_already_live_and_named():
    skips, kept = rs.settle_procedure(_reasons(COMPOSE), {COMPOSE: "M"}, _blobs, {COMPOSE_LIVE: rs.md5_of(NEW_COMPOSE)}, {})
    assert kept == [] and [p for p, _w in skips] == [COMPOSE] and "already live" in skips[0][1] and "/opt/stacks/studio-bridge/compose.yaml" in skips[0][1]


def test_a_stack_file_that_is_stale_absent_or_unread_stays_refused_with_the_reason():
    why = rs.resolve(COMPOSE).reason
    for got, word in ((rs.md5_of(OLD_COMPOSE), "differs from the blob"), (None, "is absent"), ("rc=255: no route", "could not be read: rc=255")):
        skips, kept = rs.settle_procedure([(COMPOSE, why)], {COMPOSE: "M"}, _blobs, {COMPOSE_LIVE: got}, {})
        assert skips == [] and kept[0][1].startswith(why) and word in kept[0][1], (got, kept)
    skips, kept = rs.settle_procedure([(COMPOSE, why)], {COMPOSE: "M"}, _blobs, {}, {})
    assert skips == [] and "is absent" in kept[0][1], "a file nobody read is not settled"


def test_rig_conf_is_settled_when_every_changed_line_is_in_every_hosts_etc_rig_conf():
    have = {h: {"KIT_DIR": "free-llm-studio", "ROOT": "/elsewhere"} for h in rs.HOST_ORDER}      # other keys differ per host and are not asked
    skips, kept = rs.settle_procedure(_reasons(RIG_CONF), {RIG_CONF: "M"}, _blobs, {}, have)
    assert kept == [] and "KIT_DIR=free-llm-studio" in skips[0][1] and "already live" in skips[0][1]
    skips, kept = rs.settle_procedure(_reasons(RIG_CONF), {RIG_CONF: "M"}, _blobs, {}, dict(have, **{"104": {"ROOT": "/x"}}))
    assert kept == [] and skips, "a host without the key runs the code's default: nothing there is stale (2026-10-26, 104 has no KIT_DIR)"
    for bad in ({"KIT_DIR": "old-name"}, "rc=1: gone"):                                           # one host stale, unreadable
        skips, kept = rs.settle_procedure(_reasons(RIG_CONF), {RIG_CONF: "M"}, _blobs, {}, dict(have, **{"104": bad}))
        assert skips == [] and "104" in kept[0][1] and kept[0][1].startswith(rs.resolve(RIG_CONF).reason), bad
    skips, kept = rs.settle_procedure(_reasons(RIG_CONF), {RIG_CONF: "M"}, _blobs, {}, {h: have[h] for h in rs.HOST_ORDER[:3]})
    assert skips == [] and rs.HOST_ORDER[3] in kept[0][1], "a host nobody read is not settled"


def test_a_comment_only_change_of_rig_conf_has_nothing_to_prove_and_is_settled():
    blobs = lambda p: (OLD_CONF, OLD_CONF + b"# note\n")   # noqa: E731
    skips, kept = rs.settle_procedure(_reasons(RIG_CONF), {RIG_CONF: "M"}, blobs, {}, {h: {} for h in rs.HOST_ORDER})
    assert kept == [] and "no KEY=value line changed" in skips[0][1]


def test_a_deletion_and_a_refusal_the_settlement_does_not_own_are_never_settled():
    why = rs.resolve(COMPOSE).reason
    live = {COMPOSE_LIVE: rs.md5_of(NEW_COMPOSE)}
    assert rs.settle_procedure([(COMPOSE, why)], {COMPOSE: "D"}, _blobs, live, {}) == ([], [(COMPOSE, why)])
    assert rs.settle_procedure([(COMPOSE, "other")], {COMPOSE: "M"}, _blobs, live, {}) == ([], [(COMPOSE, "other")])
    other = (DS + "studio-bridge/data/state.json", rs.resolve(DS + "studio-bridge/data/state.json").reason)
    assert rs.settle_procedure([other], {other[0]: "M"}, _blobs, live, {}) == ([], [other])
    assert rs.procedure_wants([(COMPOSE, why), other, (RIG_CONF, rs.resolve(RIG_CONF).reason)], {COMPOSE: "M", RIG_CONF: "D"}) == ({COMPOSE_LIVE}, False)


def test_a_backup_definition_is_settled_when_ct_109_holds_the_blob_and_refused_otherwise():
    path = DS + "rig-backup.d/bridge.toml"
    live = ("109", "/etc/rig-backup.d/bridge.toml")
    assert rs.procedure_row(path) == ("stack",) + live and rs.procedure_row(DS + "rig-backup.d/sub/x.toml") is None
    blobs = lambda p: (b"old\n", b"new\n")   # noqa: E731
    skips, kept = rs.settle_procedure(_reasons(path), {path: "M"}, blobs, {live: rs.md5_of(b"new\n")}, {})
    assert kept == [] and "already live" in skips[0][1]
    for got in (rs.md5_of(b"old\n"), None):                  # stale on 109, or a definition that lives on another host
        skips, kept = rs.settle_procedure(_reasons(path), {path: "M"}, blobs, {live: got}, {})
        assert skips == [] and kept[0][0] == path


def test_runtime_state_a_folder_rename_moved_unchanged_is_settled_as_moved():
    old_name, new_name = rs.FOLDER_MOVES[0]
    path = DS + new_name + "/data/state.json"
    assert rs.folder_moved_from(path) == DS + old_name + "/data/state.json" and rs.folder_moved_from(COMPOSE.replace(new_name, "searxng")) is None
    why = rs.resolve(path).reason
    same = lambda p: (b"{}\n", b"{}\n")      # noqa: E731
    skips, kept = rs.settle_procedure([(path, why)], {path: "A"}, same, {}, {})
    assert kept == [] and "moved unchanged" in skips[0][1]
    for status, blobs in (("A", lambda p: (b"{}\n", b"{1}\n")), ("M", same)):              # changed while moved, or not a move at all
        skips, kept = rs.settle_procedure([(path, why)], {path: status}, blobs, {}, {})
        assert skips == [] and kept == [(path, why)], status


def test_the_procedure_reads_are_read_only_one_call_per_host_and_never_raise():
    seen = []

    class Tr:
        def run(self, host, script, stdin=None, timeout=0):
            seen.append((host, script))
            if host == "104":
                raise OSError("no route")
            return (0, "%s  /opt/stacks/studio-bridge/compose.yaml\n" % rs.md5_of(NEW_COMPOSE)) if "md5sum" in script else (0, "KIT_DIR='free-llm-studio'\n")

    md5s, confs = rs.live_procedure(Tr(), {COMPOSE_LIVE}, True)
    assert md5s == {COMPOSE_LIVE: rs.md5_of(NEW_COMPOSE)}
    assert confs["serv1"] == {"KIT_DIR": "free-llm-studio"} and confs["109"] == {"KIT_DIR": "free-llm-studio"} and "OSError" in confs["104"]
    assert [h for h, _s in seen].count("109") == 2 and all("rm " not in s and ">" not in s for _h, s in seen)


def _procedure_git(changes):
    blobs = {(BASE_SHA, COMPOSE): OLD_COMPOSE, (NEW_SHA, COMPOSE): NEW_COMPOSE, (BASE_SHA, RIG_CONF): OLD_CONF, (NEW_SHA, RIG_CONF): NEW_CONF,
             (BASE_SHA, SCRIPT): b"old\n", (NEW_SHA, SCRIPT): b"new\n"}
    return FakeGit(changes, blobs)


def test_a_commit_with_procedure_files_already_live_plans_them_as_skips_and_ships_the_rest(monkeypatch, capsys):
    live = lambda tr, items, tolerant=False: {(i.host, i.live): rs.md5_of(b"old\n") for i in items}   # noqa: E731
    asked = []

    def procedure(tr, stack, conf):
        asked.append((sorted(stack), conf))
        return {COMPOSE_LIVE: rs.md5_of(NEW_COMPOSE)}, {h: {"KIT_DIR": "free-llm-studio"} for h in rs.HOST_ORDER}
    rc = run_main(monkeypatch, _procedure_git([("M", COMPOSE), ("M", RIG_CONF), ("M", SCRIPT)]), ["NEW", "--dry-run"], live=live, procedure=procedure)
    out = capsys.readouterr().out
    assert rc == 0 and "REFUSED" not in out and asked == [([COMPOSE_LIVE], True)]
    assert any(ln.lstrip().startswith("skip " + COMPOSE) and "already live" in ln for ln in out.splitlines())
    assert any(ln.lstrip().startswith("skip " + RIG_CONF) and "already live" in ln for ln in out.splitlines())
    assert any("host-scripts/review-server" in ln and "write" in ln for ln in out.splitlines())


def test_a_commit_with_a_stale_procedure_file_is_still_refused_before_anything_is_touched(monkeypatch, capsys):
    procedure = lambda tr, stack, conf: ({COMPOSE_LIVE: rs.md5_of(OLD_COMPOSE)}, {h: {"KIT_DIR": "old-name"} for h in rs.HOST_ORDER})   # noqa: E731
    rc = run_main(monkeypatch, _procedure_git([("M", COMPOSE), ("M", RIG_CONF)]), ["NEW", "--dry-run"], procedure=procedure)
    out = capsys.readouterr().out
    assert rc != 0 and "REFUSED - nothing was touched" in out and "differs from the blob" in out and "KIT_DIR=free-llm-studio" in out


def test_the_legacy_openhands_skills_are_skips_with_a_live_twin_and_the_unit_has_a_destination():
    res = rs.resolve(DS + "openhands/skills/00-defaults.md")
    assert res.kind == "skip" and "openhands-canvas/skills" in res.reason
    assert rs.resolve(DS + "openhands/skills/project-selection/SKILL.md").kind == "skip"
    assert rs.resolve(DS + "openhands/oh-subagents/x.md").kind == "skip"          # the deleted twin: its removal ships as nothing
    assert targets("systemd/openhands-serve.service") == [("109", "/etc/systemd/system/openhands-serve.service", "write")]
    assert targets("host-scripts/rig-inventory") == [("109", "/usr/local/bin/rig-inventory", "write"), ("serv1", "/usr/local/bin/rig-inventory", "write")]
    assert targets("host-scripts/model-audit-report") == [("serv1", "/usr/local/bin/model-audit-report", "write")]
    assert not any(n == "openhands-serve.service" for hosts in rs.TARGET_LISTS["systemd"].values() for n in hosts.split()), "no failure hook for a retired unit"


def test_every_legacy_skill_has_a_canvas_twin_rig_ship_installs_and_the_two_are_byte_equal():
    """The legacy file is a skip because its twin is the live one: a legacy-only file, or a legacy edit the twin lacks, would reach no host."""
    base = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
    legacy, canvas = os.path.join(base, "openhands", "skills"), os.path.join(base, "openhands-canvas", "skills")
    for here, _dirs, files in os.walk(legacy):
        for name in files:
            mine = os.path.join(here, name)
            rel = os.path.relpath(mine, legacy).replace(os.sep, "/")
            twin = os.path.join(canvas, rel)
            assert os.path.exists(twin), "%s has no twin in openhands-canvas/skills" % mine
            if rs.resolve(DS + "openhands-canvas/skills/" + rel).kind == "skip":
                continue                                       # the rendered 01-workspace.md keeps its own row (its canvas copy is generated)
            assert open(mine, "rb").read() == open(twin, "rb").read(), "%s differs from its canvas twin" % mine
    assert targets("canvas-workspace/canvasroots.py") == [("109", "/root/.openhands-canvas/hooks/canvasroots.py", "write")]


def test_host_addresses_come_from_the_env_then_hosts_toml_and_never_from_the_script(tmp_path, monkeypatch):
    toml = tmp_path / "hosts.toml"
    toml.write_text('[hosts.devtools]\naddress = "10.0.0.9"\n\n[hosts.hypervisor]\nroute = "winssh"\naddress = "10.0.0.1"  # c\n', encoding="utf-8")
    monkeypatch.delenv("RIG_SHIP_HV", raising=False)
    assert rs.host_address("RIG_SHIP_HV", "hypervisor", str(toml)) == "10.0.0.1"
    assert rs.host_address("RIG_SHIP_HV", "devtools", str(toml)) == "10.0.0.9"
    assert rs.host_address("RIG_SHIP_HV", "apphost", str(toml)) == ""             # no section: empty, main refuses with the fix
    assert rs.host_address("RIG_SHIP_HV", "hypervisor", str(tmp_path / "none.toml")) == ""
    monkeypatch.setenv("RIG_SHIP_HV", "10.9.9.9")
    assert rs.host_address("RIG_SHIP_HV", "hypervisor", str(toml)) == "10.9.9.9"
    src = open(PATH, encoding="utf-8").read()
    assert "192.168." not in src.split("HOSTS_TOML =", 1)[1].split("HOST_ORDER", 1)[0]
