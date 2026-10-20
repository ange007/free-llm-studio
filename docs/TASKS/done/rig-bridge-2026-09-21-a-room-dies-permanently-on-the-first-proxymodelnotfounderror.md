---
id: rig-bridge-2026-09-21-a-room-dies-permanently-on-the-first-proxymodelnotfounderror
project: free-llm
source: measurement
severity: major
owner_file: /opt/stacks/oh-telegram/bridge.py
evidence:
  - "two reviewer rooms ended in `ConversationErrorEvent` on 2026-09-21 on the first
    `litellm.BadRequestError: Litellm_proxyException - /chat/completions: Invalid model name passed in
    model=review. Call /v1/models to view available models for your key.` - no retry, no fallback lane,
    the room is gone"
  - "the same key answered `/v1/models` with 100 models including `review` minutes later, and
    `canvas-llm-profiles` reported every lane `[ok] ... key set, validated`. The condition is a window,
    not a break"
  - "the window is bounded by a proxy restart, and `litellm-reload` will defer that restart up to
    `RELOAD_DEFER_MAX_SECONDS` = 3600 s. Measured 2026-09-21: `model-repair` wrote a repaired config at
    19:37:25 EEST and the restart that applied it landed at 20:38:37, 63 minutes later
    (`a room has been working for 63 min and the restart has waited long enough - applying now`). The four
    refused `review` calls in `LiteLLM_SpendLogs` - 16:55:05, 17:05:09, 17:15:26, 17:25:38 UTC, key alias
    `oh-telegram-1785886085` - all fall inside it"
  - "so `ProxyModelNotFoundError` on this rig is a transient class with a measured upper bound of one
    hour, and it is handled as a permanent one. Other transient classes here are retried"
acceptance: "a room that receives `ProxyModelNotFoundError` for its lane retries with backoff rather than
  ending, up to a bound at least as long as the reload deferral, and says in the room what it is waiting
  for. Measured by: point a test room at a lane alias that does not exist, show the room surviving and
  recovering once the alias is restored, and show the room's own message naming the wait."
generated_by: analysis
---
# A room dies permanently on the first `ProxyModelNotFoundError`

`/opt/stacks/oh-telegram/bridge.py` is owned by another agent, so this is filed rather than changed.

`ProxyModelNotFoundError` means the alias is not in the running router *right now*. On this gateway that
is a window, not a fact about the fleet: a config that omits a lane is applied to the live router by the
proxy's own re-read within seconds, while the config that restores the lane is applied only at a restart —
and `litellm-reload` defers that restart while it believes a room is working, measured at 63 minutes on
2026-09-21.

The planner can no longer *create* that window (`model-plan` now refuses to install a config that leaves a
lane with no deployment — `rig/.lane-never-empty.py`), which removes the cause seen on 2026-09-21. It does
not remove every route into the state: an operator edit, a hand-rolled `systemctl restart litellm` during a
write, or a lane that was already empty when the planner first ran all still produce it. A first error on
this class ending the room is a large cost for a condition that clears itself.

Related, and already written up for the gateway side:
`rig-model-2026-09-21-a-dead-lane-stays-dead-for-an-hour-and-nothing-rolls-it-back.md`.

## Done 2026-09-21

Fixed in `bridge.py`, installed by `rig/.a-room-waits-out-a-missing-lane.py`. The retry was added *to*
`recover_conversation()` — the mechanism that was already there for the other transient classes — rather
than beside it: a new `lane_missing()` class, checked **before** `fatal_stop()` and before the
`RECOVERY_LIMIT` budget, hands the room to `wait_for_lane()`.

What retries and with what bound: the room is held open instead of ended; the wait is re-checked on every
poll, backing off 30 s → 60 → 120 → 240 → 480 → 600 s flat, up to `LANE_WAIT_MAX` = 4200 s (70 min). That
outlasts the gateway's own `RELOAD_DEFER_MAX_SECONDS` = 3600 s and the 63-minute deferral measured on
2026-09-21. Before each attempt the proxy's `/model/info` is asked whether the lane is back; while the
answer is a definite `False` no call is spent, and a gateway that will not answer counts as "cannot tell",
never as "absent". Past the bound the wait clears itself and returns False, so the ordinary failure notice
takes over. The bookkeeping lives in `STATE["lane_wait"]` (state.json), not in a module global, so a
bridge restart mid-wait cannot hand the room to the very notice the wait exists to prevent.

Proven live 2026-09-21 21:09 UTC against a disposable room (`d1c30bf7`), created and deleted by the test,
never against a live one:

```
== 3. run it and wait for the refusal
   last_error_detail: litellm.BadRequestError: Litellm_proxyException - /chat/completions: Invalid
     model name passed in model=lane-does-not-exist-rigproof. Call /v1/models to view available
     models for your key.
   lane_missing(detail) = True
   fatal_stop says: LLMBadRequestError: litellm.BadRequestError: ...
== 4. the first error does not end the room
   lane wait: d1c30bf7: лейн lane-does-not-exist-rigproof відсутній у роутері - чекаю до 70 хв
   [room says] У шлюзі зараз немає лейна lane-does-not-exist-rigproof у робочому роутері, тож
     кімната d1c30bf7 не може зробити виклик. Це минає само після перезавантаження проксі — тримаю
     кімнату відкритою і повторюю з відступом до 70 хв, а не закриваю її. Нічого не втрачено.
   recover_conversation -> True
== 5. while the lane is absent, no call is spent
   tries=3 resumes=0
== 6. restore the lane; the next attempt resumes the room
   lane_in_router(lane-does-not-exist-rigproof) now -> True
   lane wait: d1c30bf7: lane-does-not-exist-rigproof знову в роутері (підтверджено) - продовжую, спроба 1
   recover_conversation -> True | resumes = 1
   error event before the resume: 2026-09-21T21:09:17.744698
   error event after the resume:  2026-09-21T21:09:44.482804
== 7. the bound is real: past it, the ordinary failure notice takes over
   lane wait: d1c30bf7: лейн ... не вернувся за 71 хв - віддаю у звичайний звіт про збій
   recover_conversation -> False
== 8. it survives a restart: the wait is on disk, not in memory
   state.json lane_wait keys: [... 'd1c30bf7-3c3d-4ade-b633-4210afe428cb']
ALL CHECKS PASSED
```

Note the third line: `fatal_stop` **does** classify this refusal as non-retryable
(`LLMBadRequestError`), so putting the new class ahead of it is not cosmetic — without that ordering the
room would still be declared dead on the first error, exactly as on 2026-09-21.

**What was simulated and what was not.** Everything above is a real room on the real gateway except one
fact: the lane coming *back*. The gateway is shared and another agent is working on its model tooling, so
the proxy could not be made to gain a lane on demand; step 6 stubs `litellm_tiers()` for one call, to
stand for "the proxy lists it again". Everything downstream of that answer — the resume, the room making a
genuinely new call 27 s later, the message in the room — is real and unstubbed.

**Found on the way, not fixed here** (it belongs to whoever owns the canvas side):
`POST /conversations/<cid>/switch_llm` is accepted with a 200 on a room whose status is `error`, but does
not take — `conversation_model` still reports the old lane afterwards, and still reports it after a
resume. That also makes `recover_conversation`'s existing quota branch (switch tier, then resume) weaker
than it looks for a room that is already in `error`. Measured three times running, on three separate
disposable rooms.
