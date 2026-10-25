# -*- coding: utf-8 -*-
"""rig-carry-tools must never write a launcher or stub over a source file, and rig-mirror-drift must compare
content, not file mode.

Measured 2026-10-13: the carrier copied the gateway's 7-line `/usr/local/bin/model-plan` launcher over the repo's
230-line `devtools-stacks/litellm/model-plan`; and 109 of 137 differing mirror files differed in mode only
(MEGA lands 0600, the carrier pushes 0644).
"""
import os
import shutil
import stat
import subprocess
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARRIER = ROOT / "devtools-stacks" / "host-scripts" / "rig-carry-tools"
DRIFT = ROOT / "devtools-stacks" / "host-scripts" / "rig-mirror-drift"

FAKE_PCT = textwrap.dedent("""\
    #!/bin/bash
    # pull <ct> <src> <dst> | push <ct> <src> <dst> | exec <ct> -- cmd...   (a gateway tree under $FAKE_GW)
    case "$1" in
        pull) [ -f "$FAKE_GW$3" ] || exit 1; cp "$FAKE_GW$3" "$4";;
        push) mkdir -p "$(dirname "$4")"; cp "$3" "$4";;
        exec) shift 3; "$@";;
    esac
""")


def run_carrier(tmp_path, gateway_files, dest_files, tools=None):
    gw = tmp_path / "gw"
    dest = tmp_path / "dest"
    bindir = tmp_path / "bin"
    for rel, text in gateway_files.items():
        (gw / rel.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        (gw / rel.lstrip("/")).write_text(text)
    dest.mkdir()
    for name, text in dest_files.items():
        (dest / name).write_text(text)
    bindir.mkdir()
    (bindir / "pct").write_text(FAKE_PCT)
    (bindir / "pct").chmod(0o755)
    env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ["PATH"], FAKE_GW=str(gw),
               RIG_CARRY_DEST=str(dest))
    env.pop("RIG_CARRY_TOOLS", None)
    if tools is not None:                                       # the real list is empty (the tools are the pinned core); a test names its own
        env["RIG_CARRY_TOOLS"] = tools
    done = subprocess.run(["bash", str(CARRIER)], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return dest, done


def test_launcher_is_carried_to_its_own_path_not_over_the_source(tmp_path):
    source = "".join("line %d\n" % i for i in range(230))
    launcher = "#!/usr/bin/env python3\n# launcher\nimport sys\n"
    dest, _ = run_carrier(
        tmp_path,
        {"/usr/local/bin/model-plan": launcher, "/usr/local/bin/model-guard": source},
        {"model-plan": source},
        tools="model-plan:model-plan-launcher model-guard",
    )
    assert (dest / "model-plan").read_text() == source          # the source is untouched
    assert (dest / "model-plan-launcher").read_text() == launcher  # the launcher has its own path
    assert (dest / "model-guard").read_text() == source


def test_a_stub_never_replaces_a_long_file(tmp_path):
    source = "".join("line %d\n" % i for i in range(200))
    dest, done = run_carrier(tmp_path, {"/usr/local/bin/model-guard": "#!/bin/sh\nexit 0\n"},
                             {"model-guard": source}, tools="model-guard")
    assert (dest / "model-guard").read_text() == source
    assert "skipping /usr/local/bin/model-guard" in done.stderr


def test_a_short_tool_is_still_carried_when_nothing_long_is_there(tmp_path):
    dest, _ = run_carrier(tmp_path, {"/usr/local/bin/model-guard": "#!/bin/sh\nexit 0\n"}, {}, tools="model-guard")
    assert (dest / "model-guard").exists()


def test_no_tool_is_carried_by_default_the_tools_are_the_pinned_core(tmp_path):
    """Design step 2: the gateway's tools are core/ in the repo, so the carrier must not write a live tool into devtools-stacks/litellm/ (it
    would recreate, every hour, the copies the pin removed, as untracked files in the canonical tree). The records still travel."""
    long_tool = "".join("line %d\n" % i for i in range(80))
    dest, _ = run_carrier(tmp_path, {"/usr/local/bin/model-guard": long_tool, "/usr/local/bin/model-plan": long_tool,
                                     "/usr/local/bin/rig-notify": long_tool, "/etc/litellm/guard.json": "{}\n",
                                     "/etc/litellm/config.yaml": "model_list: []\n"}, {})
    assert sorted(p.name for p in dest.iterdir()) == ["config.yaml", "guard.json"]


def test_the_registry_is_not_a_record_this_carrier_moves(tmp_path):
    """litellm-usage-push carries the gateway's installed registry (tests/test_registry_has_one_installed_copy.py); the file is core/litellm's."""
    dest, _ = run_carrier(tmp_path, {"/etc/litellm/providers-registry.json": "{}\n", "/etc/litellm/health.json": "{}\n"}, {})
    assert sorted(p.name for p in dest.iterdir()) == ["health.json"]


def test_mirror_drift_ignores_mode_and_crlf(tmp_path):
    repo = tmp_path / "mnt" / "free-llm-studio"
    tool = repo / "devtools-stacks" / "host-scripts" / "tool"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\necho hi\n")
    tool.chmod(0o755)
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    g("init", "-q")
    g("-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    tool.chmod(0o600)
    tool.write_bytes(b"#!/bin/sh\r\necho hi\r\n")
    env = dict(os.environ, PROJECTS_ROOT=str(tmp_path / "mnt"), PATH="/usr/bin:/bin")
    done = subprocess.run(["bash", str(DRIFT)], env=env, capture_output=True, text=True, timeout=60)
    assert "uncommitted: 0 tool/config" in done.stdout, done.stdout + done.stderr
    tool.write_text("#!/bin/sh\necho changed\n")
    done = subprocess.run(["bash", str(DRIFT)], env=env, capture_output=True, text=True, timeout=60)
    assert "uncommitted: 1 tool/config" in done.stdout, done.stdout + done.stderr


def test_mirror_drift_counts_rig_written_state_as_rolling(tmp_path):
    repo = tmp_path / "mnt" / "free-llm-studio"
    (repo / "devtools-stacks" / "litellm").mkdir(parents=True)
    (repo / "devtools-stacks" / "host-scripts").mkdir(parents=True)
    (repo / "devtools-stacks" / "host-scripts" / "tool").write_text("#!/bin/sh\n")
    g = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    g("init", "-q")
    g("-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    for name in ("cloudflare-credits.json", "openrouter-credits.json", "model-limits.json", "plan-membership.json",
                 "quota-replan.json", "quota-state.json", "units-gateway.txt"):
        (repo / "devtools-stacks" / "litellm" / name).write_text("{}\n")
    env = dict(os.environ, PROJECTS_ROOT=str(tmp_path / "mnt"), PATH="/usr/bin:/bin")
    done = subprocess.run(["bash", str(DRIFT)], env=env, capture_output=True, text=True, timeout=60)
    assert "uncommitted: 0 tool/config, 7 rolling" in done.stdout, done.stdout + done.stderr
