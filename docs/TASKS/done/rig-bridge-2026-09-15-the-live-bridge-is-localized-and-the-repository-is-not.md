---
id: rig-bridge-2026-09-15-the-live-bridge-is-localized-and-the-repository-is-not
project: free-llm
source: measurement
severity: major
evidence:
  - "`devtools-stacks/oh-telegram/compose.yaml` mounts the bridge's own code over what is baked into its
    image - `./bridge.py:/app/bridge.py:ro` - with its own comment explaining why: 'otherwise an edit to
    bridge.py only takes effect after a rebuild, and that is exactly why three patches were inert today.'
    That is a deliberate deploy pattern: the file on disk at `/opt/stacks/oh-telegram/bridge.py` on 109 is
    the thing actually running, and this repository's tracked copy is a mirror of it - the same
    relationship `providers.yaml`/`config.yaml` on the gateway already have to their own repo copies."
  - "Measured 2026-09-15, comparing the live container's `bridge.py` (`docker exec oh-telegram cat
    /app/bridge.py`) against this repo's tracked copy at the same commit: **67 hunks, 182 lines carrying
    Cyrillic text present live and absent from the repo copy, zero the other direction** (counted with a
    Unicode-aware line scan, not `grep`, after an initial `grep`-based count read as zero due to locale
    handling - worth remembering for whoever checks this next). Sample, `say()` text for the auto-handover
    nudge: live reads 'Передай справи: цю розмову зараз закриють...'; the repo copy at the same location
    reads 'Hand over your work: this conversation is about to be closed...' - not a rewrite, a translation
    of the identical instruction."
  - "This is the reverse of what it looks like at first glance. The natural assumption is that someone
    edited the live file out of band and the repository is the source of truth being drifted away from.
    The compose mount says otherwise: this repo's copy is a *mirror*, and roughly 140 operator-facing nudge
    messages were localized to Ukrainian directly in production, at some point before this session, and
    that work was never carried back to git. It survived a container recreate performed in this same
    session (`docker compose up -d` for an unrelated fix), which is only possible because the file lives on
    the host filesystem, not baked into the image - had it been image-only, that recreate would have
    silently reverted the localization."
  - "This session already carried one narrow fix into the repo's copy tonight (`budget_state()`/
    `budget_watch()`, commit `651ec3b` (archive: «carry the budget_state()/budget_watch() fix into the repo's own…»)) - deliberately as a small, isolated patch onto the existing
    (English-language) repo copy, not as a wholesale replacement, specifically so as not to make a
    unilateral 140-hunk language decision while processing an unrelated fix. That patch's own commit
    message states the divergence's direction backwards (says the repo is Ukrainian and live is English) -
    corrected here; the code carried over was verified correct regardless of the prose describing it."
acceptance: "A decision, recorded by the owner: which copy is canonical going forward - pull live's
  Ukrainian text into the repo as the new tracked baseline (the more likely right answer, since it is real
  completed work and the running system), or treat the repo as canonical and decide the live Ukrainian
  text was itself unintended drift to be reverted. Either way, the two copies read identically afterward,
  confirmed by the same line-level Unicode diff this task used to measure the gap, and whichever workflow
  produced the divergence (a direct live edit with no corresponding commit) is either documented as
  intentional practice or closed off so it cannot happen silently again."
generated_by: measurement
proposed_on: 2026-09-15
---

# 140 messages were translated where nobody could see it happen

The bridge's own `compose.yaml` mounts its code from the host filesystem specifically so an edit takes
effect without a rebuild - and something used exactly that door to localize roughly 140 operator-facing
messages into Ukrainian, directly in production, leaving this repository's tracked copy in English at every
one of those sites. Sixty-seven separate hunks, 182 lines, one direction only.

Nothing about this looks like damage. The Ukrainian text reads as careful, deliberate translation, not a
hasty edit - it is more polished than what the repository still carries. But it happened somewhere this
session cannot see: no commit produced it, and by the time it was noticed tonight it was already old enough
to have survived a live container recreate untouched. If anyone had rebuilt from the image rather than the
mounted file, or reset `/opt/stacks/oh-telegram/bridge.py` from an old backup, that translation work would
have vanished with no record it had ever existed.

This session touched exactly one function pair (`budget_state()`/`budget_watch()`), carried across
deliberately in isolation rather than as part of any larger reconciliation - the choice of source of truth
for the other 139 hunks is not this session's to make alone.

## Closed

**Owner's decision, recorded verbatim in the follow-up task brief:** the repo's English stays the base
language ("основа en"), but the live Ukrainian text is real, completed work and becomes the `uk` side of
a real selection mechanism rather than being discarded ("українська якщо така вибрана"). Not a pick-a-side
resolution - both.

**Re-measured before touching anything.** `git log -1 -- devtools-stacks/oh-telegram/bridge.py` showed
`651ec3b` (archive: «carry the budget_state()/budget_watch() fix into the repo's own…») (the `budget_state()`/`budget_watch()` carry-over this task's own evidence describes) as
current `main`, confirming the branch point. A fresh `docker exec oh-telegram cat /app/bridge.py` against
this repo's tracked copy at `651ec3b` found **36 hunks**, not the 67 this task's evidence section
measured - the difference is exactly the one pair already carried over that night, which this diff no
longer shows as diverged. Of the 36, **35 are the same kind of divergence described above** (live
Ukrainian, repo English, one instruction translated into the other); **one, `unbind()`, is not a
translation at all** - live still carries the older bare-`STATE.pop()` version, and this repo's copy
already has commit `651ec3b`'s prerequisite fix (`forget_key()`, closing the rig-bridge-40/64 tombstone
race) that live does not. That single hunk was left untouched by this change and reaches live only as a
side effect of installing this repo's current file - not reconciled as a language question, because it
is not one.

**Mechanism built, following `review-server`'s own uk/en system without touching or duplicating it**
(`devtools-stacks/host-scripts/review-server` - two dictionaries + a `t(key)` lookup + a stored
`appearance.lang` preference, referenced only): `bridge.py` gained its own `MSG_EN`/`MSG_UK` dictionaries
(79 keys - the 35 hunks decompose into more individual message strings than hunks, e.g. `loop_advice()`
alone holds 18) and a `tr(key, *args, **kwargs)` lookup - named `tr()`, not `t()`, because this file
already uses the bare name `t` as an ordinary loop variable in a couple dozen places, and shadowing it
silently was worse than a slightly less on-the-nose name. Every message keeps this file's own existing
`%`-style placeholder convention (`%d`, `%s`) rather than adopting review-server's `{n}`-style tokens;
`tr()` just applies `%` at lookup time, with a tuple or keyword args both supported since Python's `%`
operator already handles both without a second value shape.

**Language selection: one global, not per-chat** - verified against how `bridge.py` actually handles
`chat_id` before committing to that assumption, not just asserted. `TG_ALLOWED_CHATS`/`ALLOWED_USERS`
gate *access*, they do not model separate accounts, and `STATE["bindings"]` keys topics/chats to rooms,
never to a language - so a per-chat language would be a new axis of state nothing else in this file
has, for a bot with one real operator. `STATE["lang"]` (an operator's own `/lang` choice, read fresh on
every call - no caching, so a switch takes effect on the very next message) falls back to `DEFAULT_LANG`.
Because the container has no mount of `/etc/rig.conf` (`rig_host_address()`'s docstring already explains
why for three other variables), `DEFAULT_LANG` reaches it the same indirect way those do:
`rig-stack-env`'s `plan()` gained a `DEFAULT_LANG` row (`rigconf.get("DEFAULT_LANG", "en")` - "en" is
*rig-stack-env's own* fallback, not a value read from this rig), `compose.yaml` gained
`DEFAULT_LANG=${DEFAULT_LANG:-en}`, and `bridge.py` reads `os.environ.get("DEFAULT_LANG", "en")`. One
lookup, no per-rig branch: a fresh rig with nothing in its `rig.conf` gets `en`; this rig, whose
`rig.conf` already carries `DEFAULT_LANG=uk`, gets `uk` - proved live below, not just argued.

**`/lang [uk|en]`** - read `/backend`'s own no-argument-reports/argument-sets shape first and matched it
rather than inventing a new command pattern: no argument reports the current choice against this rig's
default, an argument sets and confirms it, an invalid value is refused with the same two-option message
in whichever language was already active. Added to `HELP` for discoverability; `HELP` itself is untouched
(see below).

**What was deliberately not touched.** `HELP` and the great majority of `say()`/`say2()` calls - the
messages sent to the *Telegram operator* rather than injected into the coding agent's own conversation -
were, with the single exception `651ec3b` (archive: «carry the budget_state()/budget_watch() fix into the repo's own…») already carried (`budget_watch()`'s `say()`), already Ukrainian
literals in this repo's tracked copy before this session and never appeared in the live/repo diff at all;
this file's English-base claim always had that carve-out, and this change does not touch it or attempt to
retrofit those into the new mechanism - out of scope for a mechanical extraction of what had actually
diverged. `REVIEWER_BRIEF` and `CONFLICT_BRIEF`, the two large multi-field templates, stay English-only
(never had a live counterpart); the one-word fallbacks inside them (`"no run recorded"` /
`"(undetermined)"`) that *did* diverge are wired through `tr()` like everything else, which does mean
`/lang uk` flips one phrase inside an otherwise-English template - noted here rather than silently
"fixed," since rewording was explicitly out of scope.

**Deployed as `rig/.bridge-gets-a-real-language-switch.py`** against LXC 109 / 192.168.1.232, three
files: `bridge.py` (expected pre-change md5 `0a2ce9bd9f6bf855f3658daa74d20489`, matching a fresh
`docker exec oh-telegram cat /app/bridge.py` taken immediately before deploy - confirmed content, not
just size, per this task's own discipline), `compose.yaml` (expected md5
`75dd17a4a9896302a4112a3337acb1ac`, confirmed byte-identical to this repo's own HEAD copy before the
change), and a narrow in-place edit to `.env` (appends `DEFAULT_LANG=uk`, derived from this host's own
`/etc/rig.conf` by the same lookup `rig-stack-env` uses, only if no `DEFAULT_LANG` line exists yet - never
touches a value an operator already set). `docker compose up -d oh-telegram` followed, deliberately, not
a bare restart: the bind mount (`./bridge.py:/app/bridge.py:ro`) means the *file* updates without a
rebuild, but `CMD ["python", "-u", "bridge.py"]` has no reload of any kind, so the running process still
needs to be told to reread it - and the new `compose.yaml` environment line needs a recreate to be seen
at all, which a plain restart would not give it either.

**Proved live**, 2026-09-15 ~20:33 UTC:

- `docker compose up -d oh-telegram` recreated the container cleanly (`Recreate` / `Recreated` /
  `Starting` / `Started`, no error); `docker ps` shows it `Up`; `docker logs oh-telegram` after restart
  shows the normal boot lines (webhook listening, bot identity, allowed chats) and ordinary stale-binding
  housekeeping for conversations already gone from Canvas before this restart - no traceback, no
  exception.
- The four live rooms are unchanged: `curl localhost:8099/api/dash/rooms` before and after this whole
  change reports the identical four cids and statuses (`27193055 running`, the other three `error`,
  pre-existing and explicitly not touched by the bridge's own supervisory logic, per its own log line
  - `ed4c12f4 не відповідає, тримає гілку (коміти) - не чіпаю`).
- Repo and live are now **byte-identical**: `md5sum` of the deployed `/opt/stacks/oh-telegram/bridge.py`
  and this repo's tracked copy both read `bb68cee5d95a3912aa02608b8cf6d633` - the acceptance criterion
  below, met literally rather than approximately.
- Inside the running container (`docker exec oh-telegram python3 …`, the real `import bridge`, no
  stubbing): `DEFAULT_LANG` reads `"uk"` from the environment; `lang()` returns `"uk"` with no operator
  choice made yet; `tr("batch_hint", 12, 5)` and `loop_advice()` (the most heavily-decomposed function,
  18 dict keys across head/body/extra/tail) both render correctly and differently in each language with
  their runtime arguments substituted, no exception; `worktree_brief()` (mixes `tr()` output with live
  path values) does the same.
- The `/lang` command itself, exercised through the real `handle()` dispatch with only the one real
  network chokepoint (`tg()`) and `save_state()` intercepted - so this reads the exact text the bot's own
  `sendMessage` call would carry, with nothing sent to a real chat and nothing written to the real
  `/data/state.json`: `/lang` with no argument reported `Мова бота: **uk** (типова для цього рига — uk).
  Змінити: /lang uk або /lang en.`; `/lang uk` confirmed `Мова бота: **uk**.` and `tr("missing_tests", 3)`
  rendered in Ukrainian; `/lang en` confirmed `Bot language: **en**.` and the identical `tr()` call then
  rendered in English with the same `3` substituted correctly; `/lang fr` was refused with `Only these:
  uk, en.` (itself rendered in whichever language was active at the time, correctly).

Acceptance is met: the two copies read identically (byte-for-byte, confirmed by md5, not just the
Unicode-aware line scan this task originally used), and the divergence's cause - a direct live edit with
no corresponding commit - is closed off structurally rather than merely reverted: `bridge.py`'s own text
now lives in this repo's tracked `MSG_EN`/`MSG_UK`, so there is no longer a "live-only" language edit for
anyone to make in the first place; changing which language is *shown* is `/lang`, which writes to
`STATE`, not to the file.

**Left open, on purpose:** the `unbind()` divergence (see above) is a real, separate finding - live is
missing a fix this repo already has - filed narrowly rather than folded into this task, since it is not a
language question and this task's evidence never claimed it was.
