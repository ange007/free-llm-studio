"""2026-10-13: the SDK's default system prompt carries sections no room here uses (pull requests, a security-risk
assessment with no analyzer, external services, self-documentation). room-system-prompt.j2 is that prompt without them;
a profile named in the setting rooms.lean_prompt_profiles launches its rooms on it (canvas_ui_tool.py; tests/test_lean_prompt_prefix.py)."""
import os
import re

import conftest

DS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
TEMPLATE = os.path.join(DS, "etc-openhands", "room-system-prompt.j2")
TOOL = os.path.join(DS, "canvas-workspace", "rig-tools", "canvas_ui_tool.py")


def _rendered():
    # the template has no variable (pinned below), so rendering is dropping the leading `{#- ... -#}` comment
    text = open(TEMPLATE, encoding="utf-8").read()
    return re.sub(r"\A\{#-.*?-#\}\n", "", text, flags=re.S).rstrip("\n")


def test_the_unused_sections_are_gone_and_the_guard_sections_stay():
    text = _rendered()
    sections = re.findall(r"^<([A-Z_]+)>$", text, re.M)
    for gone in ("PULL_REQUESTS", "SECURITY_RISK_ASSESSMENT", "EXTERNAL_SERVICES", "SELF_DOCUMENTATION"):
        assert gone not in sections
    # the SDK's order, which is also the order the cache sees every turn
    assert sections == ["SOUL", "ROLE", "MEMORY", "EFFICIENCY", "FILE_SYSTEM_GUIDELINES", "CODE_QUALITY", "VERSION_CONTROL",
                        "PROBLEM_SOLVING_WORKFLOW", "SECURITY", "ENVIRONMENT_SETUP", "TROUBLESHOOTING", "PROCESS_MANAGEMENT"]
    assert "Upload API keys or tokens anywhere" in text and "secrets-bearing file" in text      # the secrets rules, verbatim
    assert "Do not run git commands that write" in text and "push" in text                          # git writes stay refused
    assert len(text) < 11000                                                                        # the default is 15.2k


def test_the_template_has_no_variable_so_it_is_the_same_text_every_turn():
    body = re.sub(r"\{#.*?#\}", "", open(TEMPLATE, encoding="utf-8").read(), flags=re.S)
    assert "{{" not in body and "{%" not in body


def test_the_launch_patch_is_per_profile_and_fails_open():
    src = open(TOOL, encoding="utf-8").read()
    assert "_apply_room_system_prompt" in src and "room_prompt_switch.lean_for(name)" in src
    assert "os.path.isfile(path)" in src and "left the SDK prompt" in src
