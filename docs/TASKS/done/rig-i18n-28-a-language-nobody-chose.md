---
id: rig-i18n-28-a-language-nobody-chose
project: free-llm
source: owner-request
severity: major
depends_on: []
evidence:
  - "`DEFAULT_LANG` is the one value in `/etc/rig.conf` that is not derived from the host. `bootstrap.sh`
    gives every other variable an env override and a computed default (`RIG_LITELLM_URL=${LITELLM_URL:-http://$(hostname -I ...):4000}`,
    `RIG_SK_MCP_URL=${SK_MCP_URL:-http://$RIG_HOST_ADDR:8933/mcp}`, and so on). `DEFAULT_LANG` alone is a
    literal with no override path - `bootstrap.sh:238`: `echo \"DEFAULT_LANG=uk\" ;;` inside
    `rig_conf_stanza()`. There is no `RIG_DEFAULT_LANG`."
  - "Measured on LXC **122** `free-rig-freshenv` (still running, hypervisor 192.168.1.152), a genuinely
    fresh rig built by `bootstrap.sh` on a different network address and a different projects root. Its
    `/etc/rig.conf` derived everything correctly - `PROJECTS_ROOT=/srv/projects`,
    `LITELLM_URL=http://192.168.1.248:4000`, `SK_MCP_URL=http://192.168.1.248:8933/mcp` - and then:
    `DEFAULT_LANG=uk`. The install log kept in the repo records the same moment,
    `.scratch/freshenv/rig122.log:74`: `[->] /etc/rig.conf: DEFAULT_LANG=uk`. Nobody chose Ukrainian on
    that machine; it was inherited."
  - "**`DEFAULT_LANG` has no reader.** `grep -rn DEFAULT_LANG` over the whole repo returns `bootstrap.sh`
    (writer), `devtools-stacks/host-scripts/rig.conf` (a committed snapshot of this rig's file),
    `TROUBLESHOOTING.md`/`agent-rules.md`/`SETUP-NEW-RIG.md` (prose), `rig/language-rule-neutral.py` (a
    one-off, run once, called by nothing - `grep -rn language-rule-neutral` finds only
    `docs/core/split-inventory.md:344`), and `devtools-stacks/etc-openhands/system-suffix.md:4`. The last
    of these is not a read: it is the *rendered output* of that one-off script, with the value baked in -
    `**uk** (\\`DEFAULT_LANG\\` in \\`/etc/rig.conf\\`; leave it empty to mirror only).` `oh-provision:92`
    installs that file byte-for-byte (`act \"$f\" install -m 0644 \"$MIRROR/etc-openhands/$f\"
    \"/etc/openhands/$f\"`). So editing `DEFAULT_LANG` changes nothing anywhere, and LXC 122's
    `/etc/openhands/system-suffix.md` tells its agent `this deployment's default is **uk**` - verified by
    reading the live file on 122."
  - "**Class (b), the dangerous class - an instruction injected into a running LLM prompt naming a
    language.** `devtools-stacks/oh-telegram/bridge.py:4781-4787`, `nudge_language()` calls `inject()`
    with: `\"Далі пиши їх українською: короткий рядок, що робиш і чому.\"` (\"From now on write them in
    Ukrainian\"), and, when the last summary was English, `\"перекажи його українською одним
    повідомленням\"`. This is sent mid-conversation and overrides the neutral system suffix, which is the
    higher authority the suffix was rewritten to be. Present on LXC 122 as well:
    `grep -n \"Далі пиши їх українською\" /opt/stacks/oh-telegram/bridge.py` -> `4784`."
  - "The detector behind that nudge cannot work for a non-Cyrillic user at all.
    `bridge.py:4697-4706` `prose_language()` counts exactly two things: `cyr = sum(1 for ch in prose if
    \"\\u0400\" <= ch <= \"\\u04ff\")` and `lat = ...a-zA-Z...`; `bridge.py:4742-4745`
    `latin_heavy(text, floor=40)` returns `lat >= floor and lat > cyr * 2`. For an owner writing German,
    French, Spanish or English, *every* agent utterance is `latin_heavy` by construction, so the trigger
    at `bridge.py:4775` (`if not finished and thoughts < 3 and answers < 1`) fires on correct behaviour and
    the rig instructs the model to switch to Ukrainian. `answer_in_english()` at 4737-4740 has the same
    shape."
  - "**Class (b), second site.** `devtools-stacks/openhands-canvas/skills/language-consistency/SKILL.md:8`:
    `The app interface language is configured in settings (currently Ukrainian).` This is a skill body -
    it reaches the model as prompt text. It states a fact about the deployment that no deployment
    supplied, contradicts `00-defaults.md:11` (`## Answer in the language you were addressed in`, which
    names no language) and contradicts the suffix's own mechanism. Deployed unchanged on the fresh rig:
    `/root/.openhands-canvas/skills/language-consistency/SKILL.md:8` on LXC 122, same line."
  - "**The fresh-install guide's fix instructions are stale and incomplete.** `SETUP-NEW-RIG.md:486-488`:
    `- **Language.** This rig is set to Ukrainian: the rule lives in \\`/etc/openhands/system-suffix.md\\`
    and is distributed to both backends by \\`oh-suffix-patch.py\\`. Change the language there - and in
    \\`00-defaults.md\\`.` `00-defaults.md` no longer names a language, so that half is a no-op; and the
    two files that *do* hardcode one - `language-consistency/SKILL.md` and `bridge.py`'s nudge - are not
    mentioned. `/etc/rig.conf`'s `DEFAULT_LANG`, the setting that already exists, is not mentioned either."
  - "**The publication guard has no rule for this class.** `rig/publish-audit.py:26-58` screens `SECRET`
    (8 key shapes) and `PRIVATE` (addresses, container ids, hypervisor paths, chat ids, room uuids,
    operator mail, mdns names). There is no pattern for a natural-language default, so none of the above
    would ever be caught by the tool written to keep this exact boundary."
  - "**Class (c), the core half, is clean - no action needed there.** `python3 rig/publish-audit.py
    <core-git-tree> --side core` aside, a direct sweep of `free-llm-core` for
    `українськ|ukrainian|мовою|language|locale` finds only: `litellm/model-advise:135` `Answer in the
    language of this prompt, briefly:` (correct, neutral - mirrors the caller), `CONTRIBUTING.md:23-26`
    (a policy statement about the repo's own docs, not a model instruction), and Google API hostnames
    matching on the substring `generativelanguage`. The core carries no personal language default."
  - "**Class (a), owner-facing strings, is large but is not the bug.** Lines carrying Cyrillic:
    `devtools-stacks/oh-telegram/bridge.py` 1224 of 13019, `devtools-stacks/host-scripts/review-server`
    207, `devtools-stacks/review-panel/panel.js` 19. These are the rig talking to its owner and are fine
    in the owner's language. The panel already has the right shape for them -
    `review-server:2426-2431`, a `lang` setting with `\"default\": \"uk\"` and `uk`/`en` choices - but it
    is a second, unrelated language setting that neither reads nor writes `DEFAULT_LANG`."
  - "**Fixed 2026-09-12, class (b) in `bridge.py`.** `nudge_language` no longer injects any language name.
    `prose_language`, `latin_heavy` and `answer_in_english` (the Cyrillic-against-Latin ratio) are gone,
    replaced by `script_profile`/`prose_script`/`foreign_to`, which compare the agent's own prose against
    the script of *the person's own messages in that topic*. Those messages are kept on the binding by
    `remember_user_prose`, hooked where a Telegram message and a `/task` arrive - deliberately not read
    back out of the conversation's events, because everything the bridge sends on the person's behalf
    (`inject`) lands there as a `user` message too, so a language learned from that stream would be the
    bridge's own. `grep -c 'українською' /opt/stacks/oh-telegram/bridge.py` -> 0 on the live file."
  - "**Fixed 2026-09-12, class (b) second site.** `openhands-canvas/skills/language-consistency/SKILL.md`
    no longer asserts a deployment fact: the opening paragraph states the mechanism (answer in the language
    the person writes in) and names no language, the stale reference to an 'interface setting' that has no
    reader is gone with it, and the `ukrainian` trigger keyword with it. `grep -ci ukrainian` -> 0 both in
    the repo and on the deployed copy (`/root/.openhands-canvas/skills/language-consistency/SKILL.md`,
    installed 0644, visible to the agent container as
    `/home/openhands/.openhands/skills/language-consistency/SKILL.md`)."
  - "verified live on the restarted container, by exercising the real patched `nudge_language` rather than
    reading it (`docker exec oh-telegram python3 ...`, `inject`/`say`/`save_state` stubbed in that process
    only so nothing was sent and nothing written). Person writing Cyrillic + agent thinking in Latin ->
    fires. Person writing Latin (English) + agent thinking in Latin -> does **not** fire; same for a person
    writing German - this is the case where every correct reply used to be told to switch to Ukrainian.
    Person writing Cyrillic + agent in Cyrillic -> does not fire. Person writing Latin + agent in Cyrillic
    -> fires, so the rule is symmetric and no script is privileged. Nothing known about the person yet ->
    does not fire. `finish` summaries and chat answers behave the same as thoughts."
  - "the same exercise on real agent prose rather than constructed text: conversation
    `c55b54bc` on this rig, 152 real ActionEvents, 18 carrying a thought, all of them Latin-script. Against
    a Cyrillic-writing person the nudge fires (the drift the original measurement was about is still
    caught); against a Latin-writing person it stays silent (the spurious case is gone)."
  - "the injected text now names no language and carries one instead: an instruction to write in the
    language of the message quoted below it, followed by the person's own most recent message verbatim.
    The English wrapper is scaffolding - the bridge cannot write the instruction in a language it does not
    know, so the sample is what carries the language. The owner-facing chat line stays in the owner's
    language (class (a)), with `🇺🇦 ... українською` replaced by `🗣 ... моєю мовою`."
acceptance: "No component tells a model which language to answer in unless the rig's operator set that value.
  Proven on LXC 122 by setting `DEFAULT_LANG=` (empty) in `/etc/rig.conf`, re-running `oh-apply-config`, and
  then: (1) `grep -c 'uk\\|Ukrainian\\|українськ' /etc/openhands/system-suffix.md` returns 0 - the suffix is
  rendered from `DEFAULT_LANG` at install time rather than carrying a baked literal, and with the value empty
  it states only the mirror rule; (2) `grep -ci ukrainian /root/.openhands-canvas/skills/language-consistency/SKILL.md`
  returns 0; (3) `grep -c 'українською' /opt/stacks/oh-telegram/bridge.py` returns 0, and `nudge_language`
  decides 'wrong language' by comparing the agent's prose against the user's own messages in that
  conversation rather than against the Cyrillic/Latin ratio - demonstrated by a conversation opened in
  English in which the nudge does not fire."
generated_by: audit
---

# A language nobody chose

The owner's framing: the rig should be universal, not wired to one person's language. The specific string
they flagged - a pre-written "answer in Ukrainian" - is real, is injected into live LLM prompts, and
overrides the rule that was already fixed to be neutral.

## What is actually wrong, in order

**1. The one rule that was fixed is the one the runtime overrides.** `rig/language-rule-neutral.py`
rewrote `system-suffix.md` so it states a *mechanism* ("mirror the language the person writes in") rather
than naming a language. Its own docstring gets the reasoning exactly right:

> The suffix opened with "Everything the user reads is Ukrainian - your thoughts included". That is right
> for this rig and wrong for anyone else's: whoever installs this speaks their own language, and a rule
> that names ours makes the agent answer them in a language they may not read.

That fix holds only until `nudge_language()` fires, at which point `bridge.py:4784` injects "Далі пиши їх
українською" into the same conversation. The suffix is the higher authority *in the system message*; an
injected user-turn message is newer and, in practice, wins. Two texts disagreeing is the failure shape the
same docstring names ("the agent picks one version or the other and it looks like model instability").

**2. The setting exists, is documented in three places, and is wired to nothing.** `DEFAULT_LANG` is
written by `bootstrap.sh`, described in `TROUBLESHOOTING.md`, `agent-rules.md` and the suffix itself - and
read by no code that runs. The suffix's `**uk**` is a literal that a one-off script rendered once, in
August, and `oh-provision` has been copying that rendered output onto every host since. This is worse than
having no setting: `TROUBLESHOOTING.md:23` tells the owner to change a value that cannot change anything.

**3. The detector is script-based, so the nudge is not merely wrong for other users - it is guaranteed to
misfire.** A rig owned by someone writing any Latin-script language sees `latin_heavy()` return true for
every correct utterance the agent makes, and gets told to write Ukrainian.

## What the fix should be

Concretely, and this is the main recommendation: **for the prompt-facing class, remove the language
instruction rather than making it configurable.** "Mirror the language of the request" is the correct
behaviour, it needs no setting, and every current model does it well when nothing contradicts it. The
`00-defaults.md` wording is already right and should be the only statement of the rule.

That means:

* `language-consistency/SKILL.md` - delete the sentence naming Ukrainian. The rest of the skill (keep the
  language for the whole conversation, quote code and errors verbatim, don't drift mid-conversation) is
  genuinely useful and entirely language-neutral. Consider deleting the skill outright as a duplicate of
  `00-defaults.md`'s section; a third copy of one rule is how these drift apart.
* `nudge_language()` - keep the nudge, change what it compares against. The measurement behind it is real
  and worth keeping (18 of 300 thoughts in the wrong language; the `thought` channel is the one that
  fails). But "wrong language" means *different from the language the user wrote in*, which the bridge
  already has in the conversation's own user messages. Comparing agent prose to user prose is both
  correct and free of any language list. The injected text then says "write these in the language I am
  writing to you in", naming nothing.
* `system-suffix.md` - stop shipping a rendered literal. Either drop the deployment-default sentence
  entirely, or have `oh-suffix-patch.py` substitute `DEFAULT_LANG` at install time, with **empty as the
  default** so a fresh rig gets the mirror-only rule.
* `bootstrap.sh` - `DEFAULT_LANG` should be `${DEFAULT_LANG:-}`, written empty, like every other variable
  in that function takes an override. A rig that wants a default sets one; a rig that says nothing gets
  mirroring.

For the owner-facing class (a) nothing needs to change now. Those strings are the rig speaking to its
owner in its owner's language, which is correct. If they are ever made configurable, the panel's existing
`lang` setting (`review-server:2426-2431`) is the place, and it should take its default from
`DEFAULT_LANG` instead of the literal `"uk"` so there is one answer to "what language is this rig" rather
than two.

## Boundaries

`bridge.py` is being edited concurrently (per-room API keys) and was **not** touched by this audit - the
`nudge_language` change is written up here and left for whoever holds that file. `SETUP-NEW-RIG.md:486-488`
should be corrected in the same change that fixes the mechanism, not before it, or it will describe a
second thing that is not true.

## 2026-09-12: the prompt-facing half is done; the setting half is not

### What was changed

* ~~`nudge_language()` injects "Далі пиши їх українською" into a live conversation and overrides the
  neutral suffix.~~ **Closed 2026-09-12.** The nudge is kept - its measurement is real, 18 of 300 thoughts
  drifted off the language they were asked in - and now compares the agent's prose against *the person's
  own messages in that topic*, script against script. Nothing in `bridge.py` names a language to a model
  any more, and the instruction carries the person's own latest message as the sample instead of a name.
* ~~The detector is a Cyrillic-against-Latin ratio, so for an owner writing a Latin-script language every
  correct utterance trips it.~~ **Closed 2026-09-12.** `prose_language`, `latin_heavy` and
  `answer_in_english` are gone. `own_prose`'s machine-line filter, which also keyed on "a line without
  Cyrillic", is now a rule about punctuation density and holds in any script. Proven live in both
  directions and on a real conversation's real thoughts - see evidence above.
* ~~`language-consistency/SKILL.md:8` states "currently Ukrainian" as a deployment fact.~~
  **Closed 2026-09-12.** The sentence, the dead reference to an "interface setting", and the `ukrainian`
  trigger are gone; the skill states the mechanism and names no language. Deployed on LXC 109.

### What is still owed

* `bootstrap.sh:238` still writes `DEFAULT_LANG=uk` with no override path and no reader. It should be
  `${DEFAULT_LANG:-}`. **Not touched here on purpose:** `bootstrap.sh` was held by another agent while this
  was being fixed, and two agents writing one file is how this rig has already lost work tonight.
* `system-suffix.md` still ships the rendered literal `**uk**`, and `oh-provision:92` installs it
  byte-for-byte. The fix belongs with `oh-suffix-patch.py` substituting `DEFAULT_LANG` at install time,
  empty by default - and `oh-provision` was held by the same agent, so it was not touched either.
* `SETUP-NEW-RIG.md:486-488` still describes the old, now doubly stale, procedure. It should be rewritten
  in the change that finishes the mechanism, not before it.
* `rig/publish-audit.py` still has no rule for this class, so nothing would catch a new hardcoded language
  the way it catches a key or an address.
* The frontmatter acceptance is proven on **LXC 109** for its third clause (`grep -c 'українською'` -> 0,
  and the nudge decided by comparison rather than by an alphabet ratio, demonstrated in an English
  conversation where it does not fire) and for its second (`grep -ci ukrainian` -> 0 on the deployed
  skill). Its first clause - the suffix rendered from `DEFAULT_LANG` rather than carrying a baked literal -
  is untouched, so the LXC 122 re-run with `DEFAULT_LANG=` empty is still owed and this task stays open.

## 2026-09-13: the setting half is done; two items are still someone else's

### What was changed

* ~~`system-suffix.md` still ships the rendered literal `**uk**`, and `oh-provision:92` installs it
  byte-for-byte.~~ **Closed 2026-09-13.** `rig/the-suffix-stops-baking-a-language.py` (idempotent,
  anchored, `.bak-suffix-no-baked-lang` beside each changed file) replaced the sentence with a
  placeholder, `{{DEFAULT_LANG_CLAUSE}}`, that names no language on disk - the tracked template in
  `devtools-stacks/etc-openhands/system-suffix.md` is now identical for every rig regardless of that
  rig's own `DEFAULT_LANG`, so a fresh install never bakes anything in, on LXC 122 or anywhere else,
  without needing a per-host re-run to prove it. `oh-suffix-patch.py` gained `default_lang()` /
  `render()`, the same shape as `brief_language()` in `review-server` (`rig-panel-35`): read
  `DEFAULT_LANG` from `/etc/rig.conf` (environment first, same precedence used everywhere else),
  fill the placeholder with one sentence framed as "when the request itself gives no language to go
  on" when it is set, and erase the placeholder to nothing when it is empty. The substitution happens
  on every push, not once at provisioning time.
* ~~The frontmatter acceptance's first clause was untouched.~~ **Verified live on LXC 109** (the
  production rig, not 122 - see below): `grep -c 'uk\|Ukrainian\|українськ' /etc/openhands/system-suffix.md`
  returns 0 both before and after any push, because the disk file never carries the rendered value at
  all. What does change with `DEFAULT_LANG` is the text pushed into the backend's
  `system_message_suffix` (`curl localhost:8000/api/settings`), which is what the model actually reads
  and is the more meaningful place to check: with the rig's real `DEFAULT_LANG=uk`, the pushed text
  reads "...this rig's configured default is **uk** (...)"; overridden to `en` via the environment (no
  file edit) the very next push read `**en**` instead; and with `/etc/rig.conf`'s `DEFAULT_LANG` set to
  empty and `oh-suffix-patch.py` re-run, the pushed text dropped the clause entirely and stated only the
  mirror rule. All three pushes were read back from the live GET endpoint, not inferred. `/etc/rig.conf`
  was restored to its original `DEFAULT_LANG=uk` and the suffix re-pushed to match before finishing, so
  production is unchanged in substance from before this check.
* ~~`SETUP-NEW-RIG.md:486-488` still describes the old, now doubly stale, procedure.~~ **Closed
  2026-09-13.** It now tells the operator to set `DEFAULT_LANG` from the panel's settings page
  (`rig-panel-35`) rather than hand-editing a prompt file, and says `00-defaults.md` needs no per-rig
  edit at all. `SETUP-NEW-RIG.uk.md` (the Ukrainian mirror of the same section, not named in the
  original evidence but carrying the identical stale text) and `quickstart/README.md`'s troubleshooting
  entry ("To pin a default, add the language to the system suffix") were updated the same way, and
  `agent-rules.md`'s "restore verbatim" quote of the suffix was updated to the placeholder form so
  restoring it can never reintroduce the baked literal.

### What is still owed

* `bootstrap.sh:238` still writes `DEFAULT_LANG=uk` with no override path and no reader for the write
  itself (`DEFAULT_LANG` now has readers downstream, but the write is still unconditional). Still not
  touched here on purpose - the same file-contention reason as 2026-09-12 was given, and this pass did
  not re-check whether that reason still holds.
* `rig/publish-audit.py` still has no rule for this class, so nothing would catch a new hardcoded
  language the way it catches a key or an address. Out of reach of this pass - it is a guard-authoring
  task on its own, not a follow-on edit to the two files this pass touched.

This task stays **open** for those two items.

## 2026-09-13, later the same day: both remaining items closed

### `bootstrap.sh`'s unconditional write

`bootstrap.sh` was confirmed free (no uncommitted changes, most recent history
`28e1daa rig-host-29: bootstrap.sh writes APPHOST, the last of the five` (archive) - the file-contention reason
given in the two previous passes no longer holds). `rig_conf_stanza()`'s `DEFAULT_LANG` case
(`bootstrap.sh:248-251`) was the one variable in the function with no override path - every sibling case
reads an already-computed `RIG_*` value that itself honours an environment override
(`RIG_LITELLM_URL="${LITELLM_URL:-...}"` and so on), while this one was a bare `echo "DEFAULT_LANG=uk"`.

`rig/bootstrap-default-lang-empty.py` (idempotent, anchored, `bash -n`-validated, `.bak-*` beside the
changed file) added `RIG_DEFAULT_LANG="${DEFAULT_LANG:-}"` next to the other `RIG_*` derivations and
changed the stanza to `echo "DEFAULT_LANG=$RIG_DEFAULT_LANG"` - same shape as every other variable in
that function now, environment override first, empty fallback.

**Verified live**, not assumed: a disposable LXC (128, `free-rig-lang-verify`, built with `pct create`
from the same template/recipe `rig-host-01-fresh-install-buildx-floor.md` used, `docker.io`/`curl`
installed only to clear `bootstrap.sh`'s own prerequisite check - no docker stack was needed since the
`/etc/rig.conf` step runs before `oh-provision` is ever reached). `bootstrap.sh --apply` with no
`DEFAULT_LANG` exported wrote `DEFAULT_LANG=` (empty) to `/etc/rig.conf`, both in the dry-run preview and
in the file itself (`grep -n DEFAULT_LANG /etc/rig.conf` -> `DEFAULT_LANG=`). The override path was
proven too: with the existing empty line removed and `DEFAULT_LANG=fr` exported, the next `--apply` wrote
`DEFAULT_LANG=fr`. LXC 128 stopped and destroyed afterward; `pct list` on the hypervisor confirmed back to
its state before this check (127, a different agent's in-progress work, was left untouched throughout).

### `publish-audit.py`'s missing rule for this class

Added a third finding class, `LANGDIR`, next to `SECRET` and `PRIVATE` in `rig/publish-audit.py`
(`rig/publish-audit-language-directive-rule.py`, same anchored/idempotent/`.bak-*` discipline, `ast.parse`
in place of `bash -n` since the target is Python). It matches an instruction verb ("answer in",
"respond in", "пиши", "відповідай", and a short list of synonyms) followed, within a word or two - to
allow for a pronoun the way `bridge.py`'s old text had one ("пиши **їх** українською") - by a specific
language name. Counted like `SECRET` rather than `PRIVATE`: it blocks a commit on either `--side`,
because a hardcoded language default is exactly as wrong on the rig side as on the core side - that is
the whole finding this task was filed over.

**Verified against a reconstructed fixture**, not by reverting the real files: a `.scratch/` copy of
`bridge.py`'s old `nudge_language()` injection ("Далі пиши їх українською: ...", "перекажи його
українською ...") fired two hits under `LANGDIR`; the current, fixed injection text (`bridge.py:5000-5002`,
"arriving in a different language from the one I write to you in") produced zero; and the core's own
neutral line (`litellm/model-advise`'s "Answer in the language of this prompt, briefly:") also produced
zero, because the token after "in" is "the", not a language name. A full-repo run (`--side rig
--all-files`) found 27 hits, all of them either this task's own historical documentation quoting the old
bug (`docs/TASKS/rig-i18n-28-...md`, `log.md`, `setup.md`, and their `attic/bak` copies, plus this rule's
own docstring and comment) or one real chat transcript in `plans/` where a person, once, asked the agent
to switch - never a live, unconditional prompt-facing default. No sentence that merely mentions a
language name elsewhere in the tree tripped it.

Both items closed. This task is done.
