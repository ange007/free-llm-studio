# -*- coding: utf-8 -*-
"""The two owner switches of the lean room prompt, read by the canvas launch patches (canvas_ui_tool.py).

rig-room-2026-10-13-a-room-system-prompt-without-the-sections-no-room-uses and
rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt.

  rooms.lean_prompt_profiles    which agent profiles launch their rooms on the trimmed system prompt
                                (`prompts/room-system-prompt.j2`): names split by comma or space; `*` is every profile;
                                an empty value or `none` is no profile. The old prompt is whatever is not named.
  rooms.repo_context_on_demand  marked sections of the always-on rules (workspace skill, a project's AGENTS.md) are sent
                                as a pointer line (on_demand_sections.py); off: they stay inline.

Both live in the settings store the canvas has mounted read-only (`/rig/settings.json`, written by rigcore.common.settings,
which owns the registry; a test pins the defaults below to it). Read fresh on every call: a change is seen by the next
room, a running room keeps the prompt it started with. Standard library only, and a missing or broken store means the
defaults. Nothing here names a provider or a model.
"""
import json
import re

STORE = "/rig/settings.json"
LEAN_KEY, LEAN_DEFAULT = "rooms.lean_prompt_profiles", "worker-lib"
ON_DEMAND_KEY, ON_DEMAND_DEFAULT = "rooms.repo_context_on_demand", True
TEMPLATE = "room-system-prompt.j2"             # under <persistence dir>/prompts/


def prompts_dir():
    """The canvas's own `prompts/` directory: the trimmed system prompt template and the files the workspace skill points at."""
    try:
        from openhands.sdk.utils.path import get_user_persistence_dir

        return str(get_user_persistence_dir() / "prompts")
    except Exception:  # noqa: BLE001 - the SDK is not importable outside the canvas
        return "/home/openhands/.openhands/prompts"


def _stored(key, default, path=None):
    try:
        with open(path or STORE, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return default
    value = data.get(key, default) if isinstance(data, dict) else default
    return value if isinstance(value, type(default)) else default


def lean_profiles(path=None):
    """The profile names that get the trimmed prompt, as a set; `*` stands for every profile."""
    value = _stored(LEAN_KEY, LEAN_DEFAULT, path)
    names = {part for part in re.split(r"[\s,]+", value.strip()) if part}
    return set() if names == {"none"} else names


def lean_for(profile_name, path=None):
    names = lean_profiles(path)
    return bool(profile_name) and ("*" in names or profile_name in names)


def on_demand_enabled(path=None):
    return _stored(ON_DEMAND_KEY, ON_DEMAND_DEFAULT, path) is True
