---
id: room-delegation-04-the-subagent-runs-and-gets-the-encrypted-key
project: free-llm
source: measurement
severity: major
status: done
resolved_on: 2026-09-22
outcome: "acceptance met live 2026-09-22T00:31Z (this file's own evidence): disposable conversation
  4c710869 got a non-error TaskObservation from code-explorer restored to model bulk; second run
  e577a709 confirmed the sub-agent runs on its own lane (litellm_proxy/bulk) distinct from the
  parent's (litellm_proxy/review), with no plaintext key persisted on disk. The file already carried
  status: resolved but was left in proposed/; moving to done/ on this triage pass, no further
  verification needed beyond re-reading its own recorded proof."
depends_on: [room-delegation-02-the-bridge-ships-subagent-definitions-that-cannot-run]
evidence:
  - "room-delegation-02 is closed by measurement. A disposable conversation
    `da7bb5ea-8437-433b-9ab8-237cc00797d6` was created inside `agent-canvas` on 2026-09-21T22:30:07Z with
    `agent_settings.tools = [terminal, task_tool_set]`, `workspace {kind: LocalWorkspace, working_dir:
    /workspace}`, `max_iterations: 10`, and an initial message ordering exactly one delegation. The room
    issued it. Checked on the **nested** `action.kind` / `observation.kind`, not on a string match against
    the system prompt, which embeds the schema and gives a false positive."
  - "The `TaskAction` that went out, verbatim:
    `{\"description\": \"list workspace\", \"prompt\": \"Run `ls -1 /workspace` and reply with the top-level
    entry names, one per line. Do not read any file.\", \"subagent_type\": \"code-explorer\", \"kind\":
    \"TaskAction\"}`. The profile error of room `902c23b8` is gone: nothing says
    `Profile litellm_proxy/bulk not found`. The definition resolved, the sub-agent conversation
    `bd6fd2cb-d4cc-475d-9a40-3a326f59f528` was created and run."
  - "It died on authentication instead. The `TaskObservation`, verbatim:
    `is_error: true`, `status: \"error\"`, `task_id: \"task_00000001\"`, `subagent: \"code-explorer\"`,
    content `Conversation run failed for id=bd6fd2cb-d4cc-475d-9a40-3a326f59f528:
    litellm.AuthenticationError: AuthenticationError: Litellm_proxyException - LiteLLM Virtual Key
    expected. Received=gAAA****-Xk=, expected to start with 'sk-'.`"
  - "CAUSE, read from the installed SDK 1.46.0 and then measured. Decryption in this SDK is driven
    entirely by a Pydantic validation context: `sdk/utils/pydantic_secrets.validate_secret` decrypts a
    `gAAAAA…` value only when `info.context[\"cipher\"]` is present, and `LLMProfileStore.load(name,
    cipher=…)` is the only thing that puts it there. There is no environment fallback and no default
    cipher anywhere on that path — so there is **no configuration route**: no `OH_*` setting,
    `profile_store_dir`, provider connection or profile field can make that load decrypt."
  - "Every `LLMProfileStore.load()` call site in the tree passes `cipher=` — `agent_server/settings_
    router.py:254`, `profiles_router.py:186` and `:474`, `openai/service.py:94`,
    `conversation_service.py:2627`, and the room's own launch path `sdk/profiles/resolver.py:339` and
    `:400`, fed by `conversation_service._launch_agent_from_profile(… cipher=config.cipher)`. Exactly
    one does not: `sdk/subagent/registry.py`, in the closure `agent_definition_to_factory` returns,
    which calls `store.load(profile_name)` bare. That one line is the whole defect, and it is why
    `model: inherit` works — it skips the branch and keeps the parent's already-decrypted LLM."
  - "Measured, both paths in one process against the same `/home/openhands/.openhands/profiles/bulk.json`
    (shape only, never a value): `subagent path (no cipher): api_key len=120 prefix='gAA'
    is_ciphertext=True` / `room path (cipher): api_key len=25 prefix='sk-' is_ciphertext=False`.
    `Cipher(OH_SECRET_KEY)` decrypts all eight profiles: 120-char ciphertext -> 25-char `sk-…`, one
    shared key (md5 1523e066002b), so the material on disk was never the problem."
  - "The fix could not go where it looked like it should. `openhands-agent-server` is a 112 MB
    PyInstaller one-file binary; its SDK lives in an embedded archive, not in
    `/usr/local/lib/python3.13/site-packages/openhands` (that copy belongs to the automation service and
    to plain `python3`). Patching `registry.py` on disk there and restarting changed nothing —
    re-measured, the same `Received=gAAA****-Xk=`. The site-packages edit was reverted."
  - "The reachable seam is `OH_EXTRA_PYTHON_PATH`. `agent_server/__main__.py:extend_python_path` inserts
    each entry at `sys.path[0]` and runs before `preload_modules`, and the image entrypoint reads
    `${OH_EXTRA_PYTHON_PATH:-/opt/agent-canvas/tools}` and starts the server with `--import-modules
    canvas_ui_tool`. Mounting `/root/canvas-workspace/rig-tools` at `/opt/rig-tools` and setting
    `OH_EXTRA_PYTHON_PATH=/opt/agent-canvas/tools:/opt/rig-tools` puts our directory first; our
    `canvas_ui_tool.py` replaces `registry._get_profile_store` with one whose store defaults the at-rest
    cipher, then executes the image's real module by absolute path in the same namespace so
    `canvas_ui_tool.<Class>` qualnames and the `canvas_ui` / `FinishTool` registrations are unchanged
    (`/server_info` still lists `canvas_ui`). Startup log, verbatim: `[rig] sub-agent profile cipher:
    patched openhands.sdk.subagent.registry._get_profile_store`."
  - "ACCEPTANCE MET, 2026-09-22T00:31Z, disposable conversation `4c710869-60b1-401c-b89d-ae779bf96081`
    on agent profile `default` (`607ced88-…`), `code-explorer` restored to `model: bulk`. Checked on the
    nested `observation.kind`: `TaskObservation` `is_error: False`, `status: 'completed'`,
    `task_id: 'task_00000001'`, `subagent: 'code-explorer'`, content
    `\"@foundation\\nAGENTS.md\\nPLAN-MASTER.md\\n…\\nvicus\"` — the sub-agent's actual answer. Conversation
    deleted afterwards."
  - "And it runs on its own lane, which was the point. Second run `e577a709-dfef-4a05-9979-e3537c7819ef`,
    `is_error: False`, answer `15`; reading the persisted states: parent
    `model=litellm_proxy/review usage_id=default`, sub-agent
    `model=litellm_proxy/bulk usage_id=default`. Two different gateway deployments, so delegation no
    longer doubles the room's request rate. Nothing on disk gained a plaintext key: the parent's
    persisted `api_key` is still a 120-char `gAA…` ciphertext and the sub-agent's is redacted
    (`**********`). The only key added is `OH_SECRET_KEY`, which the container already had and which
    `agent_server.config.Config.cipher` already uses."
acceptance: "a freshly created room issues a `TaskAction` with `subagent_type: code-explorer` and receives a
  `TaskObservation` with `is_error: false` whose content carries the sub-agent's actual answer; proved on the
  nested `observation.kind`, with the run's `task_id` and `subagent` quoted."
generated_by: measurement
proposed_on: 2026-09-22
---

# The delegation works; the sub-agent is handed a key it cannot use — fixed

Sub-agents execute on this rig, and as of 2026-09-22 they execute on the lane their definition names.

## What was wrong

One line. `agent_definition_to_factory` in `openhands/sdk/subagent/registry.py` builds the sub-agent's
LLM from a named profile with

```python
llm = store.load(profile_name)          # no cipher
```

while every other profile load in the SDK and the agent-server — including the one that builds the
room's own agent — passes `cipher=`. Secret decryption in this SDK happens **only** through a Pydantic
validation context (`validate_secret` reads `info.context["cipher"]`); there is no environment fallback
and no default. So the stored `gAAAAA…` Fernet token was handed to LiteLLM verbatim and every
delegation to a profile-named sub-agent 401'd, while `model: inherit` worked because it never enters
that branch.

## Why there is no configuration fix

`profile_store_dir` only changes which directory is read. A provider connection is decrypted by the
same cipher-in-context rule. No `OH_*` setting, profile field or agent-definition key reaches that
`load()`. The only configuration-shaped answer would have been a plaintext `api_key` on disk, which the
owner declined and which this deliberately does not do.

## Why the fix is not a file edit

`openhands-agent-server` is a PyInstaller one-file binary. Its SDK is inside the executable, not in
`site-packages` — editing `registry.py` there and restarting was measured to change nothing. The only
reach into the frozen code is to patch the loaded module object, from something the server imports.

## What was installed

* `devtools-stacks/canvas-workspace/rig-tools/canvas_ui_tool.py` — replaces
  `registry._get_profile_store` with a store whose `load` defaults the at-rest cipher built from
  `OH_SECRET_KEY` (an explicit `cipher=` still wins, so a future SDK that passes one makes this inert),
  then executes the image's own `/opt/agent-canvas/tools/canvas_ui_tool.py` in the same namespace.
* `devtools-stacks/agent-canvas/compose.yaml` — mounts that directory at `/opt/rig-tools` and sets
  `OH_EXTRA_PYTHON_PATH=/opt/agent-canvas/tools:/opt/rig-tools`.
* The seven sub-agent definitions go back to their profile names (`bulk`, `plan`, `review`), reversing
  the `model: inherit` workaround of 1671d34 (archive: «sub-agents work, and a room is now told it can use them»).
* `review-server`'s dispatch brief no longer tells a room the helper "runs on the same lane you do".

## Surviving an image update

Both halves are compose-level: a bind mount and an environment variable. `docker compose pull && up -d`
re-applies them, so nothing has to be remembered after a canvas image bump — which a `docker cp` patch
into the image would not have given.

Two things to watch, and they fail in opposite directions:

* **If the image stops shipping `/opt/agent-canvas/tools/canvas_ui_tool.py`**, the shim's final `exec`
  raises and `preload_modules` refuses to start the server. Loud, immediate, obvious in
  `docker logs agent-canvas`. Fix by dropping the mount and the env var.
* **If upstream fixes the bug** (threads a cipher into `agent_definition_to_factory`), the shim becomes
  a no-op that still runs: an explicit `cipher=` wins over the default it installs. Safe to leave, but
  it should be removed at that point — the docstring says so.

The patch itself never fails the server: it is wrapped, and a failure logs
`[rig] sub-agent profile cipher patch failed; continuing unpatched` and leaves delegation as it was.

## What upstream would have to change

`LLMProfileStore.load` cannot guess a cipher, and should not. The agent-server already holds one on
`Config.cipher`; the sub-agent path is the only consumer that never receives it. The fix belongs in
`agent_definition_to_factory` — take a cipher (or a `LLMProfileLoader` already bound to one) rather
than constructing a bare `LLMProfileStore` — and in `conversation_service._register_agent_definitions`
and `LocalConversation._register_file_based_agents`, which are the two places that call it and both
have the server's cipher in reach.
