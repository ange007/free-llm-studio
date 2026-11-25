# -*- coding: utf-8 -*-
"""Give the sub-agent profile load the cipher every other profile load already gets.

Mounted at /opt/rig-tools and put ahead of /opt/agent-canvas/tools on the agent-server's
sys.path by OH_EXTRA_PYTHON_PATH (see devtools-stacks/agent-canvas/compose.yaml). The
entrypoint starts the server with `--import-modules canvas_ui_tool`, and that is the only
import of ours the server performs, so this file carries the image's real module and runs
the patch in front of it. Nothing upstream is edited: an image pull replaces neither the
mount nor the environment variable, so the fix survives one without being re-applied.

WHY
---
Measured on 192.168.1.232 / agent-canvas, SDK 1.46.0, 2026-09-22. A room that delegates to a
sub-agent whose definition names an LLM profile gets, verbatim:

    litellm.AuthenticationError: LiteLLM Virtual Key expected. Received=gAAA****-Xk=,
    expected to start with 'sk-'

`gAAAAA...` is a Fernet token. Decryption in this SDK is driven entirely by a Pydantic
validation context: `utils/pydantic_secrets.validate_secret` decrypts only when
`info.context["cipher"]` is set, and `LLMProfileStore.load(name, cipher=...)` is what puts
it there. There is no environment fallback anywhere on that path. The same store, loaded
two ways in one process, on the same `bulk.json`:

    subagent path (no cipher): api_key len=120 prefix='gAA' is_ciphertext=True
    room path    (cipher)    : api_key len=25  prefix='sk-' is_ciphertext=False

Every `LLMProfileStore.load()` call site in the tree passes `cipher=` - settings_router:254,
profiles_router:186 and :474, openai/service:94, conversation_service:2627, and the room's
own launch path sdk/profiles/resolver.py:339 and :400 - with exactly one exception:
`sdk/subagent/registry.py`, inside the closure `agent_definition_to_factory` returns, which
calls `store.load(profile_name)` bare. That single line is the whole defect, which is why
`model: inherit` works (it skips the branch and keeps the parent's decrypted LLM) and any
profile name fails.

The agent-server runs as a PyInstaller one-file binary, so its copy of the SDK lives in an
embedded archive, not in /usr/local/lib/python3.13/site-packages (that copy belongs to the
automation service and to plain `python3` in the container). Editing the file on disk there
changes nothing for rooms - measured. Patching the loaded module object is the only reach
into the frozen code, hence the monkey-patch below rather than a source edit.

No key is written anywhere in clear text. OH_SECRET_KEY is already in the container's
environment and is already what `agent_server.config.Config.cipher` builds the room's own
cipher from; this hands the same cipher to the one call site that was missing it.

Upstream fix, for when it lands: thread a cipher from `Config` into
`agent_definition_to_factory` (or default it there), and this file becomes a pass-through.
"""

import json
import logging
import os
import sys
import time


_logger = logging.getLogger("rig.subagent_cipher")

_REAL_MODULE = "/opt/agent-canvas/tools/canvas_ui_tool.py"

SPEND_HEADER = "x-litellm-spend-logs-metadata"


def _subagent_spend_headers(child_headers, parent_headers):
    """The child LLM's extra_headers with the parent room's spend metadata added; `child_headers` unchanged when the
    parent carries none.

    Measured 2026-10-06: 2,397 `bulk` calls in three days carried no room, because a sub-agent's LLM comes from a named
    profile (shared, with no room in it) and the room's own metadata rides on the ROOM's llm. The result keeps every
    field the parent named (room, task, project) and says who is calling: `caller: subagent`, with the room's own caller
    under `parent_caller`. A name, not a credential.
    """
    out = dict(child_headers or {})
    raw = None
    for name, value in (parent_headers or {}).items():
        if str(name).lower() == SPEND_HEADER:
            raw = value
    if not raw:
        return out
    try:
        said = json.loads(raw)
    except (TypeError, ValueError):
        return out
    if not isinstance(said, dict) or not said.get("room"):
        return out
    merged = dict(said, caller="subagent", via="header")
    if said.get("caller") and said.get("caller") != "subagent":
        merged["parent_caller"] = said["caller"]
    for name in [n for n in out if str(n).lower() == SPEND_HEADER]:
        del out[name]
    out[SPEND_HEADER] = json.dumps(merged, sort_keys=True)
    return out


def _with_parent_spend_header(profile_llm, parent_llm):
    """`profile_llm` as a copy that carries the parent room's spend metadata AND its virtual key; the same object when the
    parent is no room.

    The key is what makes the sub-agent count: the metadata names the room in the spend log, but the gateway's budget,
    rpm limit and per-key tally follow the key, and the shared profile's key is the bridge's (measured 2026-10-13: 967
    calls a day under the bridge's alias, 767 of them on `bulk`). Model, base URL and so lane stay the profile's; only who
    is billed changes. A parent with no key set leaves the profile's own.
    """
    parent_headers = getattr(parent_llm, "extra_headers", None) or {}
    child_headers = getattr(profile_llm, "extra_headers", None) or {}
    merged = _subagent_spend_headers(child_headers, parent_headers)
    if merged == dict(child_headers):
        return profile_llm
    update = {"extra_headers": merged}
    if getattr(parent_llm, "api_key", None):
        update["api_key"] = parent_llm.api_key
    return profile_llm.model_copy(update=update)


def _parent_llm_from_frames(depth=8):
    """The room's LLM, found as the `llm` argument of the sub-agent factory that is loading a profile right now.

    `agent_definition_to_factory`'s `_factory(llm)` calls `store.load(profile_name)` and only afterwards rebinds `llm`, so
    while `load` runs, that frame's `llm` is still the parent's. Walked rather than imported so that nothing here depends
    on how the SDK binds its names; anything unexpected answers None and the profile is used as it was.
    """
    frame = sys._getframe(2)
    for _ in range(depth):
        if frame is None:
            break
        if frame.f_code.co_name == "_factory" and "llm" in frame.f_locals and "profile_name" in frame.f_locals:
            return frame.f_locals["llm"]
        frame = frame.f_back
    return None


def _apply_subagent_profile_cipher() -> str:
    """Make the sub-agent factory's profile store decrypt. Returns a one-line verdict."""
    secret = os.environ.get("OH_SECRET_KEY")
    if not secret:
        return "OH_SECRET_KEY is unset - sub-agent profile loads left as they were"

    from openhands.sdk.llm.llm_profile_store import LLMProfileStore
    from openhands.sdk.subagent import registry
    from openhands.sdk.utils.cipher import Cipher

    if getattr(registry, "_rig_subagent_cipher", False):
        return "already applied"

    cipher = Cipher(secret)

    class _ProfileStoreWithCipher(LLMProfileStore):
        """``LLMProfileStore`` whose ``load`` defaults the at-rest cipher.

        An explicit ``cipher=`` still wins, so a future SDK that starts passing
        one through gets its own value and this becomes inert.
        """

        def load(self, name, *, cipher=None, resolve_provider=True):
            loaded = LLMProfileStore.load(
                self,
                name,
                cipher=cipher if cipher is not None else _cipher,
                resolve_provider=resolve_provider,
            )
            # The sub-agent's calls count against the room that delegated: the profile is shared, the room is not.
            try:
                parent = _parent_llm_from_frames()
                if parent is not None:
                    loaded = _with_parent_spend_header(loaded, parent)
            except Exception:  # noqa: BLE001 - fail open: the profile as stored
                _logger.debug("[rig] sub-agent spend tag: left the profile as stored")
            return loaded

    _cipher = cipher
    stores: dict = {}

    def _get_profile_store(profile_store_dir):
        # Same memoisation as upstream's lru_cache, minus the decorator so the
        # replacement stays a plain module-level name the factory closure resolves.
        if profile_store_dir not in stores:
            stores[profile_store_dir] = _ProfileStoreWithCipher(profile_store_dir)
        return stores[profile_store_dir]

    registry._get_profile_store = _get_profile_store
    registry._rig_subagent_cipher = True
    return "patched openhands.sdk.subagent.registry._get_profile_store"


def _apply_model_info_cipher() -> str:
    """Decrypt a Fernet-at-rest key before it is sent to the proxy's /v1/model/info.

    `_get_model_info_from_litellm_proxy` is handed an already-built key, so the profile-store cipher
    cannot reach it. Measured: 265 of the gateway's 288 daily auth failures are this call arriving with
    `gAAA...` where `sk-...` is wanted.

    Only a value that looks like Fernet ciphertext is touched; everything else passes through, so a
    caller that already holds a usable key is unaffected.
    """
    secret = os.environ.get("OH_SECRET_KEY")
    if not secret:
        return "OH_SECRET_KEY is unset - model-info calls left as they were"

    from openhands.sdk.llm.utils import model_info as _mi
    from openhands.sdk.utils.cipher import Cipher

    if getattr(_mi, "_rig_model_info_cipher", False):
        return "already applied"

    _cipher = Cipher(secret)
    _original = _mi._get_model_info_from_litellm_proxy

    def _looks_encrypted(value) -> bool:
        try:
            return isinstance(value, str) and value.startswith("gAAAAA")
        except Exception:  # noqa: BLE001
            return False

    def _decrypted(secret_api_key, base_url, model, cache_key=None):
        raw = secret_api_key
        if hasattr(raw, "get_secret_value"):
            raw = raw.get_secret_value()
        if not raw:
            # No credential at all, not a wrong one. The proxy raises "No api key passed in."
            # (user_api_key_auth.py:1616) on every such call, never intermittently, so the round
            # trip can never succeed - measured 140-200 a day from `_candidate_vision_profiles()`
            # building an `LLM(...)` with no `api_key` for each saved profile. `model_info.py:144`
            # already turns this into `None` for the caller, so skipping the call changes nothing
            # observable downstream - it only stops asking a question with a known answer.
            _logger.debug("[rig] model-info: no credential to send, skipping the round trip")
            return None
        try:
            if _looks_encrypted(raw):
                # `Cipher.decrypt` answers a SecretStr (or None when the value was written under a
                # different key). It is handed on as a SecretStr deliberately: the callee already does
                # `if isinstance(secret_api_key, SecretStr): ...get_secret_value()`, so the plaintext
                # never exists as a bare string anywhere in this shim.
                plain = _cipher.decrypt(raw)
                if plain is not None:
                    _logger.debug("[rig] model-info: substituted the decrypted key")
                    secret_api_key = plain
        except Exception:  # noqa: BLE001 - never break the call; the old failure is not made worse
            _logger.debug("[rig] model-info: decryption failed, sending the value as given")
        return _original(
            secret_api_key=secret_api_key,
            base_url=base_url,
            model=model,
            cache_key=cache_key,
        )

    _mi._get_model_info_from_litellm_proxy = _decrypted
    _mi._rig_model_info_cipher = True
    _mi.httpx = _RevokedKeyMemory(_mi.httpx)
    return "patched openhands.sdk.llm.utils.model_info._get_model_info_from_litellm_proxy"


# The 401 body the gateway sends for a key it has no record of. Measured 2026-10-13 against the live gateway:
# `{"error":{"message":"... Unable to find token in cache or `LiteLLM_VerificationTokenTable`",
# "type":"token_not_found_in_db",...}}`. The words "not found in db" exist only in the gateway's own journal, which
# is what this class was first written from - so it matched nothing and remembered nothing.
_GATEWAY_KEY_GONE = "token_not_found_in_db"


class _RevokedKeyMemory:
    """`httpx` as `model_info` sees it, minus asking again with a key the gateway said does not exist.

    Measured 2026-10-06 on the gateway journal: 287 of the day's 401s were `GET /v1/model/info` from the canvas,
    each `KeyNotFoundError` for a per-room key that had been revoked when its room finished (22-44 asks a day for
    each of ~10 keys). The SDK asks again for every conversation it loads from disk - the hourly sweeps, a
    restart - and `lru_cache` keeps the answer for one hour only. A revoked key never comes back, so the first
    `401 token_not_found_in_db` is remembered (as a hash, never the key) and the next asks fail locally; the caller
    already turns any exception into "no model info". Only that answer counts: another 401 or a 5xx does not.

    The memory is shared, not per process. Measured 2026-10-10 on the gateway (the 11:11 container start to 00:30):
    still 112 `GET /v1/model/info` 401s, each revoked key asked exactly 26 times - and the agent-server runs 26
    worker processes, each with its own set, so every worker learned every key separately, and a container
    restart forgot them all. The hashes go to one append-only file (`RIG_DEAD_KEYS_FILE`, else
    `~/.openhands/rig-dead-key-hashes` when that directory exists - the persistent volume), which every worker
    and every later container reads when it changes. A hash is not the key.
    """

    def __init__(self, real, path=None):
        self._real = real
        self._dead = set()
        self._stamp = None
        self._path = path or os.environ.get("RIG_DEAD_KEYS_FILE") or ""
        if not self._path:
            home = os.path.expanduser("~/.openhands")
            self._path = os.path.join(home, "rig-dead-key-hashes") if os.path.isdir(home) else ""

    def __getattr__(self, name):
        return getattr(self._real, name)

    def _known(self, mark):
        if mark in self._dead:
            return True
        try:
            stat = os.stat(self._path) if self._path else None
            stamp = (stat.st_mtime_ns, stat.st_size) if stat else None
            if stamp is not None and stamp != self._stamp:
                self._stamp = stamp
                with open(self._path, encoding="ascii") as handle:
                    self._dead.update(line.strip() for line in handle if line.strip())
        except OSError:
            pass
        return mark in self._dead

    def _learn(self, mark):
        self._dead.add(mark)
        try:
            if self._path:
                # One O_APPEND write of one short line: atomic between the 26 workers (rigcore's append_jsonl is
                # not importable inside this container).
                descriptor = os.open(self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
                try:
                    os.write(descriptor, (mark + "\n").encode("ascii"))
                finally:
                    os.close(descriptor)
        except OSError:
            pass

    def get(self, url, *args, **kwargs):
        import hashlib
        auth = str((kwargs.get("headers") or {}).get("Authorization") or "")
        mark = hashlib.sha256(auth.encode()).hexdigest() if auth else ""
        if mark and self._known(mark):
            raise RuntimeError("the gateway already said this key does not exist")
        response = self._real.get(url, *args, **kwargs)
        try:
            if mark and response.status_code == 401 and _GATEWAY_KEY_GONE in response.text.lower():
                self._learn(mark)
        except Exception:  # noqa: BLE001
            pass
        return response


def _coerce_pending_task_status(obj):
    """Return `obj` with any `task_list[i].status == "pending"` rewritten to `"todo"`.

    Anything else - a non-dict, a dict with no `task_list`, a `task_list` entry that is not a dict, a
    status that already validates - passes through byte-for-byte. This never invents a value the model
    did not send; it only renames the one the schema does not have a place for.
    """
    if not isinstance(obj, dict):
        return obj
    task_list = obj.get("task_list")
    if not isinstance(task_list, list):
        return obj
    changed = False
    new_list = []
    for item in task_list:
        if isinstance(item, dict) and item.get("status") == "pending":
            item = {**item, "status": "todo"}
            changed = True
        new_list.append(item)
    if not changed:
        return obj
    return {**obj, "task_list": new_list}


def _apply_task_tracker_pending_status() -> str:
    """Stop `task_tracker` refusing a task whose status the model wrote as `pending`.

    Measured on a live room's event stream, 2026-09-22:

        Error validating tool 'task_tracker': 5 validation errors for TaskTrackerAction
        task_list.1.status  Input should be 'todo', 'in_progress' or 'done'
                            [type=literal_error, input_value='pending', input_type=str]

    `TaskTrackerStatusType` (openhands.tools.task_tracker.definition) is
    `Literal["todo", "in_progress", "done"]` - the model keeps writing `pending`, ordinary English for
    the state it means, and pydantic rejects the whole call over one field in one list item. Every
    refusal is a step spent for nothing, and steps are the scarce resource here.

    `ToolDefinition.action_from_arguments` (openhands/sdk/tool/tool.py) is the one call site that turns
    the model's raw arguments into a `TaskTrackerAction`: `self.action_type.model_validate(action_arguments)`.
    Wrapping `TaskTrackerAction.model_validate` catches every way an action reaches that class - the
    normal tool call and anything else that validates one the same way - without touching any other
    tool's schema.
    """
    try:
        from openhands.tools.task_tracker.definition import TaskTrackerAction
    except Exception as error:  # noqa: BLE001
        return "openhands.tools.task_tracker.definition not importable (%s) - left unpatched" % error

    if getattr(TaskTrackerAction, "_rig_pending_status_coercion", False):
        return "already applied"

    _original_model_validate = TaskTrackerAction.model_validate

    def _model_validate_with_pending_coercion(obj, *args, **kwargs):
        try:
            obj = _coerce_pending_task_status(obj)
        except Exception:  # noqa: BLE001 - fail open: validate exactly what was sent
            _logger.debug("[rig] task_tracker: pending->todo coercion failed, validating as given")
        return _original_model_validate(obj, *args, **kwargs)

    TaskTrackerAction.model_validate = staticmethod(_model_validate_with_pending_coercion)
    TaskTrackerAction._rig_pending_status_coercion = True
    return "patched openhands.tools.task_tracker.definition.TaskTrackerAction.model_validate"


# What a summary must carry besides the SDK's own sections. Measured 2026-10-06 on 48 h of rooms: 26% of actions
# were repeat file views and 10% repeated terminal commands, and a pie-js room condensed every 8-15 actions
# and then read again what it had just read. The SDK's template tracks CODE_STATE/CHANGES/TESTS in prose, with
# no place for "which files I have already looked at and what they said", so the next step re-reads them. The
# earlier summaries are part of the events the condenser is shown, so a line written once is carried forward by
# the instruction to copy it.
CONDENSER_DIGEST = """
ALWAYS also include these three sections, whatever the task type. Put the first one first.

TASK_VERBATIM: copy these lines CHARACTER FOR CHARACTER from the TASK_VERBATIM block of the earlier summary above, or,
when there is none, from the user's first message. Never reword, shorten, translate or merge them: a summary that
restates the task in its own words sends the agent after a different job. A line the source does not have is left out.
  TASK: the whole `TASK <id>: ...` line, the id included
  DONE WHEN: the check as written: the calls or the command, with their arguments
  FILES: the list of files the task names
  BRANCH: the task branch name
  PLAN: the plan file path, and its still unchecked `- [ ]` items or the not-done items of the task tracker, one per line
In USER_CONTEXT do not restate the task: write `see TASK_VERBATIM` and only what the user added after the first message.

FILES_READ: one line per file the agent has looked at, as `path (lines a-b): the facts that decide the next
step - what is defined where, names, line numbers, values`. Copy every FILES_READ line from the earlier
summaries above; drop a file only when the work no longer touches it; mark `edited` on a file changed after
it was read. At most 40 lines of about 25 words. This is the agent's only record of what it has read, so a
line must be enough to avoid opening the file again.
COMMANDS_RUN: one line per test, lint or build command already run: `command -> result` (pass or fail,
counts, the first error). Copy earlier lines the same way.
"""


# The template whose output carries the `<EVENT>` blocks: `summarizing_prompt.j2` up to SDK 1.49 (one user message
# with the instructions and the events), `summarizing_events.j2` since SDK 1.50 (the prompt was split into
# `summarizing_system.j2` for the instructions and this one for the events). Either way the section goes ahead of the
# first `<EVENT>`; `summarizing_system.j2` has none and is left alone.
_SUMMARY_TEMPLATES = ("summarizing_prompt.j2", "summarizing_events.j2")


def _apply_condenser_digest() -> str:
    """Add FILES_READ and COMMANDS_RUN to the prompt the condenser's summariser is given.

    `LLMSummarizingCondenser` renders `summarizing_prompt.j2` (SDK <= 1.49) or `summarizing_events.j2` (SDK >= 1.50)
    through the module-level `render_template`, in both of its summarising paths, and has no setting for the prompt.
    Wrapping that name in the condenser's own module puts the section ahead of the first `<EVENT>`, where the
    instructions end (or, on the split prompt, where the events message starts).
    """
    try:
        from openhands.sdk.context.condenser import llm_summarizing_condenser as mod
    except Exception as error:  # noqa: BLE001
        return "llm_summarizing_condenser not importable (%s) - left unpatched" % error

    if getattr(mod, "_rig_condenser_digest", False):
        return "already applied"

    _original_render = mod.render_template

    def _render_with_digest(*args, **kwargs):
        text = _original_render(*args, **kwargs)
        try:
            if any(name in args for name in _SUMMARY_TEMPLATES) and CONDENSER_DIGEST not in text:
                cut = text.find("<EVENT>")
                text = text + CONDENSER_DIGEST if cut < 0 else text[:cut] + CONDENSER_DIGEST.lstrip("\n") + "\n" + text[cut:]
        except Exception:  # noqa: BLE001 - fail open: the SDK's own prompt
            _logger.debug("[rig] condenser digest: left the prompt as the SDK rendered it")
        return text

    mod.render_template = _render_with_digest
    mod._rig_condenser_digest = True
    return "patched openhands.sdk.context.condenser.llm_summarizing_condenser.render_template"


def _apply_condenser_lane() -> str:
    """Run the condenser's summaries on their own gateway lane instead of the room's own model.

    rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers: `LLMSummarizingCondenserSettings
    .build_condenser(llm)` copies the room's agent LLM into the condenser, so a room on a weak `code` lane has
    its history rewritten by that same weak model (a summary re-framed the task; 1.5-3.5k-token prompts, ~9% of
    room calls). The settings and agent-profile schema carry no `llm` for the condenser, so the only place to
    choose one is here: the copy keeps the room's own key, base_url and headers (so the spend row still names
    the room) and only the lane changes. Because its config now differs from the agent's, the SDK's
    `_condenser_for_switched_llm` also leaves it alone when the room is later switched to another lane.

    The lane is `RIG_CONDENSER_LANE` (compose.yaml); unset or empty leaves the SDK as it was. A model that is not
    a `litellm_proxy/<alias>` is left alone.
    """
    lane = os.environ.get("RIG_CONDENSER_LANE", "").strip()
    if not lane:
        return "RIG_CONDENSER_LANE is unset - the condenser stays on the room's model"
    try:
        from openhands.sdk.settings import model as _settings
    except Exception as error:  # noqa: BLE001
        return "openhands.sdk.settings.model not importable (%s) - left unpatched" % error
    cls = getattr(_settings, "LLMSummarizingCondenserSettings", None)
    if cls is None:
        return "LLMSummarizingCondenserSettings missing - left unpatched"
    if getattr(cls, "_rig_condenser_lane", False):
        return "already applied"
    _original = cls.build_condenser

    def _build_condenser(self, llm):
        condenser = _original(self, llm)
        try:
            model = str(getattr(getattr(condenser, "llm", None), "model", "") or "")
            target = "litellm_proxy/" + lane
            if model.startswith("litellm_proxy/") and model != target:
                moved = condenser.llm.model_copy(update={"model": target})
                condenser = condenser.model_copy(update={"llm": moved})
        except Exception:  # noqa: BLE001 - fail open: the condenser on the room's own model
            _logger.debug("[rig] condenser lane: left the condenser on the room's model")
        return condenser

    cls.build_condenser = _build_condenser
    cls._rig_condenser_lane = True
    return "patched LLMSummarizingCondenserSettings.build_condenser -> %s" % lane


def _follow_switches(target: str) -> str:
    """A condenser moved to its lane still follows the room's key, base_url and headers when the room switches.

    The SDK's `LocalConversation._condenser_for_switched_llm` carries a switch over to the condenser only when
    the condenser's config equals the agent LLM's exactly. The lane move above makes them differ by `model`, so
    every later switch left the condenser behind - and a room that gets its key AFTER it was created (the
    panel's per-room key, installed by `switch_llm`) kept a condenser with no api_key at all. Measured
    2026-10-07: 8 of 10 rooms that errored that day stopped on `NoCondensationAvailableException ... The
    api_key client option must be set`. Equal except for `model` (our lane) is treated as equal: the new LLM is
    copied with the condenser's own lane and usage_id kept.
    """
    try:
        from openhands.sdk.conversation.impl import local_conversation as _lc
        from openhands.sdk.context.condenser import LLMSummarizingCondenser
    except Exception as error:  # noqa: BLE001
        return "switch follow not importable (%s)" % error
    conv = getattr(_lc, "LocalConversation", None)
    original = getattr(conv, "_condenser_for_switched_llm", None)
    if original is None or getattr(original, "_rig_follow", False):
        return "switch follow: nothing to patch"

    def _condenser_for_switched_llm(self, current_llm, new_llm):
        condenser = self.agent.condenser
        try:
            if isinstance(condenser, LLMSummarizingCondenser) and condenser.llm.model == target:
                dump = lambda llm: llm.model_dump(mode="json", context={"expose_secrets": True},
                                                  exclude={"usage_id", "model"})
                if dump(condenser.llm) == dump(current_llm) or not condenser.llm.api_key:
                    moved = new_llm.model_copy(update={"usage_id": condenser.llm.usage_id, "model": condenser.llm.model})
                    moved.reset_metrics()
                    return condenser.model_copy(update={"llm": moved})
        except Exception:  # noqa: BLE001 - fail open to the SDK's own rule
            _logger.debug("[rig] condenser lane: switch follow fell back to the SDK")
        return original(self, current_llm, new_llm)

    _condenser_for_switched_llm._rig_follow = True
    conv._condenser_for_switched_llm = _condenser_for_switched_llm
    return "a switch carries key, base_url and headers to the lane's condenser"


# One try on the lane: the gateway already walks the lane's whole fallback chain inside one request (up to its 240 s
# chain deadline), so the SDK's own retries (5, waits up to 64 s) only repeat that walk.
CONDENSER_LANE_RETRIES = 0


def _apply_condenser_fallback(target: str) -> str:
    """A summary the condenser lane cannot write is written by the room's own model, after one try on the lane.

    Measured 2026-10-11 on 109/104: room 95f97f28 crossed its 45k condenser limit right after a goal POST (10:40:35,
    `total_tokens=47721 events=93`) and then produced no event for 46 minutes. Its summary request was 7.8-11.1k
    tokens; five of the eight `condense` links are 6k-window models (`Max Input Tokens=6000, Got=9699`), the other
    three answered 429 / daily quota. Each summary call ran the SDK's 5 retries over the gateway's 240 s chain, then
    the hard reset ran 5 more of the same (`Hard context reset summarization failed` at 11:07, 11:14, 11:21) - about
    an hour with the agent blocked inside `acondense`. The bridge's stall guard interrupted and re-ran it at 11:26 and
    11:39; each run restarted the same condensation (`events=93` again) and the room was given up at 11:51.

    Here a condenser on `target` tries once; when the call itself fails (not when there is nothing to forget), the
    same summary is asked of the agent LLM - the room's model, key and headers, which by construction holds the room
    window - with the condenser's usage_id and streaming off. The hard reset, which sends every event, goes to the
    room's model directly. A condenser not on the lane, or no agent LLM, is the SDK as it was.
    """
    try:
        from openhands.sdk.context.condenser import LLMSummarizingCondenser as cls
        from openhands.sdk.context.condenser.base import NoCondensationAvailableException
    except Exception as error:  # noqa: BLE001
        return "condenser fallback not importable (%s) - left unpatched" % error
    if getattr(cls, "_rig_lane_fallback", False):
        return "already applied"

    def _on_lane(condenser):
        return str(getattr(getattr(condenser, "llm", None), "model", "") or "") == target

    def _lane_once(condenser):
        try:
            if _on_lane(condenser) and condenser.llm.num_retries > CONDENSER_LANE_RETRIES:
                return condenser.model_copy(
                    update={"llm": condenser.llm.model_copy(update={"num_retries": CONDENSER_LANE_RETRIES})})
        except Exception:  # noqa: BLE001 - fail open: the condenser as configured
            _logger.debug("[rig] condenser fallback: lane retries left as configured")
        return condenser

    def _on_room_model(condenser, agent_llm):
        try:
            if agent_llm is None or not _on_lane(condenser) or str(getattr(agent_llm, "model", "")) == target:
                return None
            update = {"usage_id": condenser.llm.usage_id}
            if getattr(agent_llm, "stream", False) and not getattr(agent_llm, "requires_streaming", False):
                update["stream"] = False
            return condenser.model_copy(update={"llm": agent_llm.model_copy(update=update)})
        except Exception:  # noqa: BLE001 - fail open: no fallback, the SDK's own error
            _logger.debug("[rig] condenser fallback: could not build the room-model condenser")
            return None

    def _fallback_for(self, error, agent_llm):
        # The summary call failed (raised `from` the LLM error); "nothing to forget" has no cause or a ValueError.
        cause = getattr(error, "__cause__", None)
        if cause is None or isinstance(cause, ValueError):
            return None
        fallback = _on_room_model(self, agent_llm)
        if fallback is not None:
            _logger.warning("[rig] condenser fallback: %s could not summarise (%s) - asking the room's model",
                            target, str(cause)[:160])
        return fallback

    get_sync, get_async = cls.get_condensation, cls.aget_condensation
    reset_sync, reset_async = cls.hard_context_reset, cls.ahard_context_reset

    def get_condensation(self, view, agent_llm=None):
        try:
            return get_sync(_lane_once(self), view, agent_llm=agent_llm)
        except NoCondensationAvailableException as error:
            fallback = _fallback_for(self, error, agent_llm)
            if fallback is None:
                raise
            return get_sync(fallback, view, agent_llm=agent_llm)

    async def aget_condensation(self, view, agent_llm=None):
        try:
            return await get_async(_lane_once(self), view, agent_llm=agent_llm)
        except NoCondensationAvailableException as error:
            fallback = _fallback_for(self, error, agent_llm)
            if fallback is None:
                raise
            return await get_async(fallback, view, agent_llm=agent_llm)

    def hard_context_reset(self, view, agent_llm=None):
        return reset_sync(_on_room_model(self, agent_llm) or self, view, agent_llm=agent_llm)

    async def ahard_context_reset(self, view, agent_llm=None):
        return await reset_async(_on_room_model(self, agent_llm) or self, view, agent_llm=agent_llm)

    cls.get_condensation, cls.aget_condensation = get_condensation, aget_condensation
    cls.hard_context_reset, cls.ahard_context_reset = hard_context_reset, ahard_context_reset
    cls._rig_lane_fallback = True
    return "a summary %s cannot write goes to the room's model after one try" % target


# The `/goal` judge (openhands.sdk.conversation.goal.judge) renders EVERY LLM-convertible event of the conversation into one
# prompt and sends it through the room's own LLM, so it bypasses the condenser that keeps the agent's calls at 20-36k tokens.
# The budget is in characters because the judge has no token counter: measured 5.1 characters a token on a pie-js room
# (1.5M characters = 295k tokens), 3 at the worst for code, so 120,000 characters stay under about 40k tokens - the size
# the agent's own calls (condenser max_tokens 45000) already get through every link of the `code` lane. The lane's smallest
# window today is 262,144 (`code`: Qwen3.8-27B); over it the link answers ContextWindowExceeded and the chain walk takes 240 s.
GOAL_JUDGE_CHARS = 120000
GOAL_JUDGE_TURN_CHARS = 4000      # one message or tool output: the head and the tail of a longer one
GOAL_JUDGE_LAST_CHARS = 12000     # the newest turn is the agent's closing report: it gets a longer allowance


def _goal_judge_budget() -> int:
    """The judge prompt's transcript budget in characters: `RIG_GOAL_JUDGE_CHARS` when it is a positive number, else the constant."""
    try:
        value = int(os.environ.get("RIG_GOAL_JUDGE_CHARS", "") or 0)
    except ValueError:
        value = 0
    return value if value > 0 else GOAL_JUDGE_CHARS


def _clip_turn(text, cap):
    """`text` itself when it fits `cap`, else its head and tail (60/40) around a line that says how much was cut."""
    if len(text) <= cap:
        return text
    head = cap * 6 // 10
    return "%s\n[... %d characters cut ...]\n%s" % (text[:head], len(text) - cap, text[len(text) - (cap - head):])


def _bound_turns(turns, budget, turn_cap=GOAL_JUDGE_TURN_CHARS, last_cap=GOAL_JUDGE_LAST_CHARS):
    """The `role: text` transcript of `turns` ([(role, text)], oldest first) in at most `budget` characters.

    Each turn is clipped to `turn_cap` (the newest to `last_cap`); when the whole still exceeds `budget`, the first
    turn (the task) and the newest turns that fit are kept and one line says how many turns in between were left out.
    """
    if not turns:
        return ""
    last = len(turns) - 1
    lines = ["%s: %s" % (role, _clip_turn(text, last_cap if index == last else turn_cap)) for index, (role, text) in enumerate(turns)]
    if sum(len(line) + 2 for line in lines) <= budget:
        return "\n\n".join(lines)
    note = "[... %d earlier turns left out: the first message and the newest turns follow ...]"
    reserve = len(note % len(lines)) + 4
    first = lines[0] if len(lines) > 1 and len(lines[0]) + len(lines[-1]) + reserve + 4 <= budget else None
    used = reserve + (len(first) + 2 if first else 0)
    kept = []
    for line in reversed(lines[1:] if first else lines):
        if used + len(line) + 2 > budget:
            break
        kept.append(line)
        used += len(line) + 2
    if not kept:                                              # the newest turn alone is over: it is the one thing kept
        kept = [_clip_turn(lines[-1], max(budget - reserve - 70, 200))]
    left_out = len(lines) - len(kept) - (1 if first else 0)
    return "\n\n".join(([first] if first else []) + [note % left_out] + kept[::-1])


def _apply_goal_judge_bound() -> str:
    """Keep the `/goal` judge's prompt inside a budget instead of the whole transcript.

    rig-canvas-2026-10-21-the-goal-judge-sends-the-whole-transcript: room e13dab9e's judge prompt was 295,006 tokens
    (about 1.5M characters; file_editor and terminal outputs of up to 50 KB each, 184 actions) against a lane whose links
    hold 262k: 13 tries of 240 s, the goal went `interrupted`, and the room had already said `done`. Seven rooms in 14 days
    had judge calls over 240k tokens (up to 984k).

    `judge_goal` is the one function that builds the prompt, and `GoalController` holds its own reference to it, so both
    names are rebound. A transcript that fits the budget goes through the SDK untouched. A larger one is judged on the
    view the agent itself sees (`View.from_events`: condensed, summaries in place of what was forgotten) with every turn
    clipped and the oldest middle turns left out (`_bound_turns`). The patch fails open at each step except the bound:
    whatever goes wrong while shrinking, the text sent is still cut to the budget.
    """
    try:
        from openhands.sdk.conversation import goal as _goal
        from openhands.sdk.conversation.goal import controller as _controller
        from openhands.sdk.conversation.goal import judge as _judge
    except Exception as error:  # noqa: BLE001
        return "goal judge not importable (%s) - left unpatched" % error
    if getattr(_judge, "_rig_goal_judge_bound", False):
        return "already applied"
    original_render = _judge._render_transcript
    original_judge = _judge.judge_goal

    def _render_transcript(events):
        text = original_render(events)
        budget = _goal_judge_budget()
        if len(text) <= budget:
            return text
        try:
            from openhands.sdk.event import LLMConvertibleEvent
            from openhands.sdk.llm import content_to_str

            turns = [(msg.role, body) for msg in LLMConvertibleEvent.events_to_messages(list(events))
                     if msg.role != "system" and (body := "\n".join(content_to_str(msg.content)).strip())]
            bounded = _bound_turns(turns, budget)
        except Exception:  # noqa: BLE001 - the bound itself stays
            _logger.debug("[rig] goal judge: per-turn bound failed, cutting the rendered text")
            bounded = _clip_turn(text, budget)
        _logger.warning("[rig] goal judge: transcript %d characters sent as %d (budget %d)", len(text), len(bounded), budget)
        return bounded

    def judge_goal(judge_llm, objective, events):
        send = events
        try:
            from openhands.sdk.context.view import View
            from openhands.sdk.event import LLMConvertibleEvent

            convertible = [event for event in events if isinstance(event, LLMConvertibleEvent)]
            if len(original_render(convertible)) > _goal_judge_budget():
                send = View.from_events(events).events        # what the agent itself is shown, summaries included
        except Exception:  # noqa: BLE001 - fail open: the whole list, bounded by the render below
            _logger.debug("[rig] goal judge: no condensed view, bounding the whole transcript")
        return original_judge(judge_llm, objective, send)

    _judge._render_transcript = _render_transcript
    _judge.judge_goal = judge_goal
    _controller.judge_goal = judge_goal
    _goal.judge_goal = judge_goal
    _judge._rig_goal_judge_bound = True
    return "patched goal.judge._render_transcript and judge_goal (budget %d characters)" % _goal_judge_budget()


def _project_root(path):
    """The directory a marked section's file is named from: the nearest ancestor holding `.git`, else the file's own."""
    here = os.path.dirname(os.path.abspath(str(path)))
    probe = here
    for _ in range(8):
        if os.path.exists(os.path.join(probe, ".git")):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    return here


def _apply_on_demand_sections() -> str:
    """Always-on rules files send marked sections as one pointer line each (on_demand_sections.py).

    rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt: `dynamic_context` (AGENTS.md, CLAUDE.md,
    the workspace skill) is about a fifth of every prompt token. `Skill.load` is the one door every rules file
    comes through (third-party AGENTS.md / CLAUDE.md, skills directories), so wrapping it reaches them all. Only
    skills with no trigger are touched (the always-on ones); the project's files on disk are never written.
    """
    try:
        from openhands.sdk.skills.skill import Skill
    except Exception as error:  # noqa: BLE001
        return "Skill not importable (%s) - left unpatched" % error
    if getattr(Skill, "_rig_on_demand", False):
        return "already applied"
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import on_demand_sections
    import room_prompt_switch

    original = Skill.load

    def load(cls, path, *args, **kwargs):
        skill = original(path, *args, **kwargs)
        try:
            if getattr(skill, "trigger", None) is None and "on-demand:" in (skill.content or ""):
                # the owner's switch is read at every load, so a change reaches the next room; off keeps every section inline.
                # `@rig/` sections (the workspace skill's) live in the canvas's prompts directory.
                text = on_demand_sections.apply(skill.content, base_dir=_project_root(path),
                                                rig_dir=room_prompt_switch.prompts_dir(),
                                                inline=not room_prompt_switch.on_demand_enabled())
                if text != skill.content:
                    _logger.warning("[rig] on-demand sections: %s sends %d of %d characters",
                                    path, len(text), len(skill.content))
                    skill = skill.model_copy(update={"content": text})
        except Exception:  # noqa: BLE001 - fail open: the file as the project wrote it
            _logger.debug("[rig] on-demand sections: left %s whole", path)
        return skill

    Skill.load = classmethod(load)
    Skill._rig_on_demand = True
    return "patched Skill.load - marked sections become pointers"


# What serverkit itself gives one run (devtools-stacks/serverkit-mcp/server.py `_remote`): `timeout` 0 is 960 s, anything else is held to 60..1800 s,
# and that budget covers the whole remote command, the wait for a test seat on the application host included. The room waits that long and a margin
# for the ssh round trip and the trim; tests/test_an_mcp_run_waits_its_own_budget_2026_11_22.py keeps these numbers equal to serverkit's.
MCP_RUN_DEFAULT_S = 960
MCP_RUN_FLOOR_S = 60
MCP_RUN_MAX_S = 1800
MCP_RUN_MARGIN_S = 60


def _mcp_run_wait(data, sdk_wait):
    """Seconds a room waits for one call of an MCP tool that takes a `timeout` argument: the budget the server applies to `data["timeout"]` plus
    `MCP_RUN_MARGIN_S`, never less than the SDK's own cut `sdk_wait`. serverkit's reading: an empty value is the default, anything else is
    `int()` held to the floor and the cap ("0" and -5 are the floor); a value `int()` refuses (serverkit answers an error at once) waits the default."""
    raw = data.get("timeout") if isinstance(data, dict) else None
    budget = MCP_RUN_DEFAULT_S
    if raw:
        try:
            budget = min(max(int(raw), MCP_RUN_FLOOR_S), MCP_RUN_MAX_S)
        except (TypeError, ValueError):
            budget = MCP_RUN_DEFAULT_S
    return max(float(sdk_wait), float(budget + MCP_RUN_MARGIN_S))


def _apply_mcp_run_wait() -> str:
    """A room waits for a serverkit run as long as serverkit lets the run go on.

    Measured on 192.168.1.232, 2026-11-08..22: 151 MCP calls in 50 of 196 rooms ended with "MCP tool '<name>' timed out after 300
    seconds" (run_unit_spec 74, run_e2e 25, run_npm_script 23, run_suite 10, install_deps 8), several of them called with
    `timeout: 900`. SDK 1.49.3 cuts every MCP call at `MCP_TOOL_TIMEOUT_SECONDS = 300` (openhands/sdk/mcp/tool.py), and the
    transport's httpx read gives up at the same 300 s (`mcp.shared._httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT`); neither is a
    setting. serverkit runs the call for up to 960 s by default (1800 asked), a test seat on the application host is waited
    for inside that, so the room got a generic timeout, sent the call again, and the first run went on holding a seat.

    A tool whose input schema has a `timeout` property (serverkit's runners; another server's tool of that shape only gets the same longer upper
    bound) gets, per call, `_mcp_run_wait` (a copy of its executor is called, so two
    calls of one tool at once never share a wait); every other MCP tool keeps the SDK's 300 s. The read timeout is raised to the
    longest wait, so it never ends a call first: the per-call cut stays the guard for a server that stops answering."""
    try:
        import copy

        from openhands.sdk.mcp import tool as mcp_tool
        from mcp.shared import _httpx_utils as httpx_utils
    except Exception as error:  # noqa: BLE001
        return "openhands.sdk.mcp.tool not importable (%s) - left unpatched" % error
    executor_cls, definition_cls = getattr(mcp_tool, "MCPToolExecutor", None), getattr(mcp_tool, "MCPToolDefinition", None)
    if executor_cls is None or definition_cls is None or not hasattr(httpx_utils, "MCP_DEFAULT_SSE_READ_TIMEOUT"):
        return "MCPToolExecutor, MCPToolDefinition or MCP_DEFAULT_SSE_READ_TIMEOUT missing - left unpatched"
    if getattr(executor_cls, "_rig_run_wait", False):
        return "already applied"

    create = definition_cls.create.__func__
    call = executor_cls.__call__

    def create_with_run_wait(cls, *args, **kwargs):
        made = create(cls, *args, **kwargs)                       # the SDK calls create(mcp_tool=..., mcp_client=...): every argument goes through as given
        spec = kwargs.get("mcp_tool", args[0] if args else None)
        try:
            schema = getattr(spec, "inputSchema", None) or {}
            if "timeout" in (schema.get("properties") or {}):
                for definition in made:
                    definition.executor._rig_takes_timeout = True
        except Exception:  # noqa: BLE001 - fail open: the SDK's own cut
            _logger.debug("[rig] mcp run wait: %s keeps the SDK cut", getattr(spec, "name", "?"))
        return made

    def call_with_run_wait(self, *args, **kwargs):
        if not getattr(self, "_rig_takes_timeout", False):
            return call(self, *args, **kwargs)
        action = args[0] if args else kwargs.get("action")
        timed = copy.copy(self)
        timed.timeout = _mcp_run_wait(getattr(action, "data", None), self.timeout)
        return call(timed, *args, **kwargs)

    definition_cls.create = classmethod(create_with_run_wait)
    executor_cls.__call__ = call_with_run_wait
    executor_cls._rig_run_wait = True
    httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT = max(float(httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT),
                                                   float(MCP_RUN_MAX_S + MCP_RUN_MARGIN_S))
    return "patched MCPToolExecutor.__call__ - a tool with a timeout argument waits its run budget (read timeout %ds)" \
        % int(httpx_utils.MCP_DEFAULT_SSE_READ_TIMEOUT)


SHIMS_FILE = os.environ.get("RIG_SHIMS_FILE") or os.path.join(os.path.expanduser("~"), ".openhands", "rig-shims.json")
_shims = {}
_shims_started = time.time()


def _shim_state(text):
    """applied / inert / failed from the verdict line a `_apply_*` returns: a target that cannot be imported or found is `failed`
    (the image changed under the shim); a shim with nothing to do here (no key, no lane, nothing to patch) is `inert`."""
    if text.startswith(("patched", "already applied", "a switch", "a summary")):
        return "applied"
    if "not importable" in text or "missing" in text:
        return "failed"
    return "inert"


def _write_shims():
    """Rewrite rig-shims.json whole and atomically: `{started_at, shims: {name: {state, why}}}`. This module is its one writer, once per
    start; a container that restarts writes it again, so a reader compares `started_at` with the container's own start."""
    body = {"started_at": round(_shims_started, 1), "shims": _shims}
    os.makedirs(os.path.dirname(SHIMS_FILE), exist_ok=True)
    temporary = "%s.%d.tmp" % (SHIMS_FILE, os.getpid())
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(body, handle, indent=1, sort_keys=True)
        handle.write("\n")
    os.replace(temporary, SHIMS_FILE)


def _launch_failed(name, error):
    """A shim that patches the launch path fell back to the SDK for one launch. That is visible, not a debug line: a WARNING in the log, and
    a `launch_failures` count (with the last error) on the shim's record in rig-shims.json, so "applied" at import is not the whole
    story when every launch since has failed. `rig-update` verify and status read the count."""
    text = "%s: %s" % (type(error).__name__, error)
    _logger.warning("[rig] %s: a launch fell back to the SDK (%s)", name, text[:160])
    row = _shims.setdefault(name, {"state": "applied", "why": ""})
    row["launch_failures"] = int(row.get("launch_failures") or 0) + 1
    row["last_launch_error"] = text[:200]
    try:
        _write_shims()
    except Exception:  # noqa: BLE001 - the record is evidence, never a reason to fail a launch
        _logger.exception("[rig] rig-shims.json could not be written")


def _run_shim(name, label, apply):
    """Run one shim at import. A failure never stops the server (it continues unpatched), and is recorded in rig-shims.json
    next to the log line, so it is still there when the log has rotated."""
    try:
        text = str(apply())
        _logger.warning("[rig] %s: %s", label, text)
        state = _shim_state(text)
    except Exception as error:  # never let this stop the server from starting
        _logger.exception("[rig] %s patch failed; continuing unpatched", label)
        state, text = "failed", "%s: %s" % (type(error).__name__, error)
    _shims[name] = {"state": state, "why": text[:200]}
    try:
        _write_shims()
    except Exception:  # noqa: BLE001 - the record is evidence, never a reason to stop
        _logger.exception("[rig] rig-shims.json could not be written")


_run_shim("condenser_lane", "condenser lane", _apply_condenser_lane)

_lane = os.environ.get("RIG_CONDENSER_LANE", "").strip()
_condenser_model = ("litellm_proxy/" + _lane) if _lane else ""

_run_shim("condenser_switch_follow", "condenser lane",
          lambda: _follow_switches(_condenser_model) if _condenser_model else "no lane - switches follow the SDK's own rule")
_run_shim("condenser_fallback", "condenser fallback",
          lambda: _apply_condenser_fallback(_condenser_model) if _condenser_model
          else "no lane - the condenser is the room's model already")
_run_shim("goal_judge_bound", "goal judge", _apply_goal_judge_bound)
_run_shim("condenser_digest", "condenser digest", _apply_condenser_digest)
_run_shim("model_info_cipher", "model-info cipher", _apply_model_info_cipher)
_run_shim("subagent_profile_cipher", "sub-agent profile cipher", _apply_subagent_profile_cipher)
_run_shim("task_tracker_pending_status", "task_tracker pending status", _apply_task_tracker_pending_status)
_run_shim("mcp_run_wait", "mcp run wait", _apply_mcp_run_wait)


def _apply_room_system_prompt() -> str:
    """A profile the owner names in `rooms.lean_prompt_profiles` launches its rooms on `<persistence dir>/prompts/room-system-prompt.j2`.

    The SDK builds the default prompt from its section registry (the .j2 files were removed in 1.49) and a profile
    has no field for another one, but `Agent.system_prompt_filename` accepts an absolute path and renders it as a
    template. The launch path returns the agent from `_resolve_agent_from_profile`, so the file is named there, per
    profile: a profile the setting does not name, or no template file, changes nothing. The setting is read on every
    launch (room_prompt_switch.py), so the A/B is a setting, not a file: rooms already running keep the prompt they
    started with, and emptying the setting puts every new room back on the SDK prompt.
    """
    from openhands.agent_server import conversation_service as service

    if getattr(service, "_rig_room_prompt", False):
        return "already applied"
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import room_prompt_switch

    def launch_prompt(name):
        """The template path a profile named `name` launches on, or None (a profile the setting does not name, or no file)."""
        path = os.path.join(room_prompt_switch.prompts_dir(), room_prompt_switch.TEMPLATE)
        if room_prompt_switch.lean_for(name) and os.path.isfile(path):
            _logger.warning("[rig] room prompt: profile %s launches on %s", name, path)
            return path
        return None

    # SDK 1.64 (canvas 1.46): `_resolve_agent_from_profile` and the module-level profile store are gone. A launch is
    # `launch_source(request, stores, cipher)` (profile id -> ResolvedLaunch), then `finalize(source, runtime, ...)`
    # (-> a frozen LaunchedAgent). `launch_source` has the profile stores in reach, so it records the name under the
    # profile id; `finalize` is where the agent exists, so it gets the file. Both are names in the service module,
    # looked up at call time, so replacing them there is enough.
    if hasattr(service, "launch_source") and hasattr(service, "finalize"):
        import dataclasses

        names = {}
        source_of = service.launch_source
        finalize_of = service.finalize

        def launch_source_with_name(request, stores, *args, **kwargs):
            source = source_of(request, stores, *args, **kwargs)
            try:
                profile = getattr(source, "profile", None)
                if profile is not None:
                    names[str(profile.agent_profile_id)] = stores().agent_profiles.name_for_id(profile.agent_profile_id)
            except Exception as error:  # noqa: BLE001 - fail open: the SDK's own prompt
                _launch_failed("room_system_prompt", error)
            return source

        def finalize_with_room_prompt(source, *args, **kwargs):
            launched = finalize_of(source, *args, **kwargs)
            try:
                profile = getattr(source, "profile", None)
                name = names.get(str(profile.agent_profile_id)) if profile is not None else None
                path = launch_prompt(name) if name else None
                if path:
                    agent = launched.agent.model_copy(update={"system_prompt_filename": path})
                    launched = dataclasses.replace(launched, agent=agent)
            except Exception as error:  # noqa: BLE001 - fail open: left the SDK prompt
                _launch_failed("room_system_prompt", error)
            return launched

        service.launch_source = launch_source_with_name
        service.finalize = finalize_with_room_prompt
        service._rig_room_prompt = True
        return "patched openhands.agent_server.conversation_service.launch_source and finalize"

    # SDK 1.49 (canvas 1.21): the launch path returns the agent from `_resolve_agent_from_profile`.
    if not hasattr(service, "_resolve_agent_from_profile"):
        return "conversation_service has neither launch_source/finalize nor _resolve_agent_from_profile - launch target missing, left unpatched"
    resolve = service._resolve_agent_from_profile

    def resolve_with_room_prompt(profile_id, *args, **kwargs):
        agent, launched, allowed = resolve(profile_id, *args, **kwargs)
        try:
            from openhands.agent_server.persistence.store import get_agent_profile_store

            name = get_agent_profile_store().name_for_id(profile_id)
            path = launch_prompt(name)
            if path:
                agent = agent.model_copy(update={"system_prompt_filename": path})
        except Exception as error:  # noqa: BLE001 - fail open: the SDK's own prompt
            _launch_failed("room_system_prompt", error)
        return agent, launched, allowed

    service._resolve_agent_from_profile = resolve_with_room_prompt
    service._rig_room_prompt = True
    return "patched openhands.agent_server.conversation_service._resolve_agent_from_profile"


_run_shim("room_system_prompt", "room prompt", _apply_room_system_prompt)
_run_shim("on_demand_sections", "on-demand sections", _apply_on_demand_sections)


# Hand over to the image's own canvas_ui_tool, executed in this module's namespace so its
# classes keep the qualname `canvas_ui_tool.<Class>` that persisted conversations and the
# automation service reference. Read by absolute path, so an image that changes the module
# is still the module that runs.
with open(_REAL_MODULE, encoding="utf-8") as _fh:
    _source = _fh.read()
exec(compile(_source, _REAL_MODULE, "exec"), globals())  # noqa: S102
