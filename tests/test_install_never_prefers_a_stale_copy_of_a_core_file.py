"""install.sh, setup.sh and oh-provision lay the gateway from `core/` (design step 2) and never let a file of the rig's `devtools-stacks/` that has a
core file's NAME win over it. The commit that deleted the 155 copies could leave them behind as untracked files in a checkout; each of these
scripts installs the core's files first and the rig's own after, so a stale copy installed last would replace the core's. install.sh also lays
what the tools import by name (core/lib, provider_map, gateway_store) where the live gateway keeps it, and the planner through its installer."""
import os
import subprocess

import conftest

ROOT = conftest.REPO_ROOT


def _text(rel):
    with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def _function(text, name):
    start = text.index(name + "() {")
    return text[start:text.index("\n}\n", start) + 3]


def test_rig_own_lists_a_file_of_the_rigs_directory_only_when_the_core_has_no_file_of_that_name(tmp_path):
    here = tmp_path / "tree"
    for rel in ("core/litellm/model-guard", "core/lib/tool_probe.py", "core/systemd/model-guard.timer",
                "devtools-stacks/litellm/model-guard", "devtools-stacks/litellm/tool_probe.py", "devtools-stacks/litellm/rig-notify",
                "devtools-stacks/systemd/model-guard.timer", "devtools-stacks/systemd/rig-health.timer"):
        (here / rel).parent.mkdir(parents=True, exist_ok=True)
        (here / rel).write_text("x\n")
    script = _function(_text("install.sh"), "rig_own") + '\nrig_own "$HERE"/devtools-stacks/litellm/* "$HERE"/devtools-stacks/systemd/* "$HERE"/devtools-stacks/missing*\n'
    done = subprocess.run(conftest.bash_argv(script), env=dict(os.environ, HERE=str(here)), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    kept = sorted(os.path.relpath(line, str(here)).replace(os.sep, "/") for line in done.stdout.split())
    assert kept == ["devtools-stacks/litellm/rig-notify", "devtools-stacks/systemd/rig-health.timer"]


def test_install_sh_installs_no_rig_file_that_has_a_core_files_name():
    text = _text("install.sh")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert '"$HERE"/devtools-stacks/litellm/*' in code and "rig_own" in code
    assert 'install -m 755 -t "$PREFIX/bin" "$HERE"/core/litellm/* "${RIG_TOOLS[@]}"' in code
    assert "RIG_UNITS" in code and 'rig_own "$HERE"/devtools-stacks/systemd/model-*' in code
    assert '"$HERE"/devtools-stacks/systemd/model-*.service "$HERE"/devtools-stacks/systemd/model-*.timer \\' not in code    # the old unfiltered list


def test_install_sh_lays_what_the_tools_import_by_name_where_the_live_gateway_keeps_it():
    code = _text("install.sh")
    assert 'LIB="$PREFIX/lib/free-llm"' in code
    assert 'install -m 644 -t "$LIB" "$HERE"/core/lib/*.py "$HERE"/core/litellm/provider_map.py "$HERE"/core/litellm/gateway_store.py' in code
    assert "core/litellm/modelplan-install" in code and "--install-launcher" in code and "core.pin" in code
    # the libraries the tools reach for are the ones the install lays: no tool of the core names a helper that this script does not place
    laid = {n for n in os.listdir(conftest.GATEWAY_LIB) if n.endswith(".py")} | {"provider_map.py", "gateway_store.py"}
    for name in ("env.py", "notify.py", "filestore.py", "envfile.py", "pkginstall.py"):
        assert name in laid, name
    # budget_gate, prune_guard, rating_match, tool_probe moved to core/litellm (core 2026-11-21): laid in /etc/litellm with the tools, not in LIB
    for name in ("budget_gate.py", "prune_guard.py", "rating_match.py", "tool_probe.py", "day_calendar.py"):
        assert os.path.exists(os.path.join(conftest.GATEWAY_DIR, name)) and name not in laid, name


def test_setup_sh_and_oh_provision_skip_a_stale_copy_of_a_core_unit():
    setup = _text("setup.sh")
    assert setup.count('"$HERE/core/systemd/$(basename "$unit")"') == 2           # the install loop and the enable loop
    provision = _text("devtools-stacks/host-scripts/oh-provision")
    assert '[ -e "$CORE_DIR/systemd/$base" ]' in provision and "ollama-watchdog" in provision
