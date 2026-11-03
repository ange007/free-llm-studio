# A room starts on any fit head, not all rooms on one (design, 2026-11-03)

## Problem (measured 2026-11-03 on the gateway, LXC 104)

- Every room of a lane starts on the same deployment: the lane's head group carries `HEAD_WEIGHT = 20` on the head and
  `STANDBY_WEIGHT = 0` on its standby (core `modelplan/settings.py`), and `room_sticky.decide` only pins a room to the group it last
  succeeded on. So the head takes all new rooms of the lane.
- Under daytime load that head goes silent: 01:00-13:45 step-5-preview (head of review/strong/plan/code) had 54 `stream_deadline` cuts in
  305 calls (17.7 %, average call 78 s); after the timeout leg stepped it off review, the next head (openai/Qwen/Qwen3.8-27B) took 10 of
  the 16 cuts of the following hour, and `code` (head openai/Qwen3.8-27B) had 15 of 18 chain-deadline failures. The silence follows the
  head, i.e. the provider behind whatever is head saturates.
- Some providers are quota-limited now (modelscope paced, opencode-go paced, orcarouter 402); concentrating a lane on one provider spends
  its allowance first and then waits.
- The planner's own room outcomes (`outcome rank (shadow)`, code lane) do not favour the head: openai/Qwen3.8-27B 36/64 merged (56 %,
  "clearly worse"), nemotron-3.5-super-vl-120b 20/22 (91 %, "clearly better"), gemini-3.5-flash-lite 10/13, Qwen/Qwen 17/26, step-5 7/12.

## Proposal

One rule in the core, applied where a room request picks its first link (`room_sticky`), owned by a policy setting:

- `room_start.mode`: `equal` (default - the owner's choice), `rating`, `outcome`, `off` (today's behaviour). Optional
  `room_start.lanes` (default: the room loop lanes, `lane_roles.loop_lanes`).
- **Fit set** of a lane = the links of its chain that the planner already allows to lead (the same hard bars the head passes: tools,
  window, capacity, the head latency bound, not marked failing), whose provider the quota gate does not hold (`quota_state` down/paced,
  cooled down by `model-health`). No provider or model name anywhere.
- **Pick** for a new room (no pin yet): deterministic from the room key (hash of alias + lane), so the same room lands on the same link
  across processes; weights by mode - `equal`: 1 each; `rating`: the planner's rating; `outcome`: the shadow outcome share where a route
  has >= OUTCOME_MIN_ROOMS rooms, else its rating - each multiplied by the provider's free capacity share (rpm/tpm headroom the planner
  already measures) so one provider near its limit gets fewer rooms.
- **After the pick** the room is pinned as today (`room_sticky`), so its prompt cache stays on one link; on failure it falls back along
  the chain as today; when the pinned link leaves the fit set (failing mark, quota hold) the next pick uses the current fit set.
- Non-room traffic (clients, single-shot callers) keeps the head group's weights.
- The panel/planner print which links are in each lane's fit set and how many rooms each got (for the A/B by mode).

## Measure (before/after, per mode)

Per lane and route: rooms started, merge share, `stream_deadline` and chain-deadline counts, 429s by provider, prompt-cache share of room
tokens (must not drop: the pin keeps it), median room duration.

## Questions for review

1. Is `room_sticky` the one owner of "a room's first link", or does another rule (lane_wait, quota_gate, last_chance, cooldown_bound) also
   choose it? Where must the fit set come from so it is not a second copy of the head bars?
2. Deterministic hash vs. stored random pick: which survives proxy restarts and multiple workers correctly?
3. Interaction with the failing mark, outcome_rank (shadow), the time-box, prompt-cache stickiness, and `context_window_fallbacks`.
4. Risks: weaker links getting rooms under `equal`; a fit set of one (no change); thrash when quota states flip.

## Review (Opus, 2026-11-03): proceed with these changes

1. The pin pulls a room back to the head in four places (room_sticky: first answer pins the lane head; RETURN_SECONDS 900 back to the
   head; three falls move to the answer nearest the head; a failed start releases through the lane head). Each pin gets a HOME (the picked
   link); all four rules use the home instead of the lane. Tests per rule.
2. The fit set has one owner, the planner (stability.may_lead, ordering.head_blocked, head_order): it writes a per-row
   `model_info.room_start: <weight>` in config.yaml; the proxy only intersects with live holds (cooldowns, quota_gate.keep,
   model_info.adapt.failing). No second copy of the head bars in the proxy.
3. Head-only rules must hold for fit links: time-box every fit link (or keep box-dependent routes out), the head's full tool-call bar,
   expect the failing mark's streak rule to flap more.
4. lane_booking books demand on the head's provider only; with spreading, book each fit link's share (demand x weight share) - the
   "free capacity" factor lives here, not in the proxy.
5. lane_served.serves (one model >= 50 %), demote_non_serving_head and guard.json's degraded flag must judge against the fit set.
6. Spread only the agent class (rooms), not every sticky caller (`client` is sticky too).
7. Measurement: assign the mode per room by hash bucket (concurrent A/B, not sequential); stamp start link + mode in the request metadata
   (spend log); measure first-call cache reads separately; keep `outcome` shadow until `equal` has data.

Pick: weighted rendezvous hash (HRW) of the room key over the fit set (a leaving link moves only its own rooms). Rejected: LiteLLM group
weights (per-request shuffle loses the cache), per-room weights in the planner (keys are minted per room).
