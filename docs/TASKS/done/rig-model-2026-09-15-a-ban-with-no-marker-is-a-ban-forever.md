---
id: rig-model-2026-09-15-a-ban-with-no-marker-is-a-ban-forever
project: free-llm
source: owner-report
severity: major
depends_on: []
evidence:
  - "`devtools-stacks/litellm/model-daily-cap:118-141` (`current_blocks()`, pre-change): both expressions
    that find a daily-limit deny embed `MARK` (`:47`, the literal `# auto: daily limit`) - `quoted` requires
    it on its own line between the key and `reason:`, `legacy` requires `reason: # auto: daily limit (...)`.
    An entry with a dated daily-limit reason and no such comment matches neither."
  - "`devtools-stacks/litellm/model-daily-cap:144-156` (`drop_block()`, pre-change): `MARK in \"\".join(
    lines[index:index + 6])` - even had the entry been found, removal was refused for the same reason. Seeing
    and removing were two independent marker tests, and the tool's `main()` restore loop (`:640-644`) needs
    both to agree."
  - "Live deny map, `/etc/litellm/providers.yaml` on the gateway (LXC 104, `192.168.1.162`), read
    2026-09-15: three entries carried a dated daily-limit reason and no marker - `moonshotai/kimi-k3`
    (`reason: daily limit (2026-09-08), spent 169 of 16`), `google/gemma-4-26b-a4b-it:free` (`reason: daily
    limit (2026-09-08), spent 879 of 879`) and `gemma-4-26b-a4b-it:free` (`reason: 'the day''s window is
    spent: 879 failures against 0 answers on 2026-09-08, none of them the health checker'`). All three list
    `code` and `review` among their tiers - the two agent lanes that ran out of usable models the evening of
    2026-09-15. Seven days stranded against an allowance that resets nightly."
  - "The two readers, run side by side against the same live policy text before any change: the shipped
    `current_blocks()` returned 3 entries (`gemini-3.5-flash`, `gemini-3.6-flash`, `kimi-k2.7-code`, all
    dated today and all carrying the marker); the rewritten one returned 6 - the same three plus the three
    stranded ones above."
  - "Probe of the ambiguous one, `model-probe --force openrouter-free:google/gemma-4-26b-a4b-it:free`,
    2026-09-15 20:29: `FAIL 416 ms HTTP 429 {\"error\":{\"message\":\"Provider returned error\",\"code\":429}}`.
    It is not our own free-tier allowance - in the same minute `openrouter-free:liquid/lfm-2.5-2.6b:free`
    answered `ok` in 939 ms, and `paused:` holds no `openrouter-free` entry. The model is not dead either -
    `/etc/litellm/probe.json` records `google|gemma-4-26b-a4b-it` (the Google AI Studio route, outside the
    `:free` deny keys) as `ok` in 1343 ms at 02:32 the same day. So this specific free OpenRouter copy is
    throttled at the provider, which is also the honest reading of its 879 failures against 0 answers."
  - "Structural denies that would be swept by any rule matching a bare date: `kimi-k2.6` (\"NIM returns 404
    for this model - checked twice on 2026-08-11\"), `llama-3.3-70b` (\"Groq retires it on 2026-08-16\"),
    `-contributor` (\"the owner's decision of 2026-09-04\"), `nvidia/nemotron-3-ultra-550b-a55b` (\"auto:
    refuses our requests (2026-09-08), 6/7 failed at ~58k tokens\"), `poolside/laguna-xs-2.1` (\"prose at
    agent request size (2026-09-10)\"), `nemotron-3-nano-omni`, `stealth/ox-alpha`,
    `nvidia_nim/moonshotai/kimi-k3`, `minimax-m3` - nine of them, several with the same `(YYYY-MM-DD)`
    parenthesised shape as a real expiry."
acceptance: "`model-daily-cap` lifts a dated daily-limit deny that carries no `# auto: daily limit` comment,
  and lifts nothing whose date is a citation - verified live on the gateway: `model-daily-cap --dry-run`
  printed `restored moonshotai/kimi-k3 (blocked since 2026-09-08)`, which no run in the previous seven days
  had produced; the real run removed that entry (32 deny keys -> 31), re-parked `gemini/gemini-3.5-flash`
  and `gemini/gemini-3.6-flash` for today, rebuilt `config.yaml` and restarted the proxy; the policy still
  parses and all nine structural denies above are byte-identical to before."
generated_by: owner-report
---

# A ban with no marker is a ban forever

## What was happening

`model-daily-cap`'s `deny:` map holds two different kinds of ban. Some are structural - the model is
retired, the route 404s, it collects our data for training - and those are permanent and correct. Others
are temporal: a model burned its daily request allowance, so it is parked until the provider's day rolls
over. The tool removes yesterday's temporal entries at the start of every run, which is the entire reason a
capped model comes back by itself.

Which entries counted as temporal was decided by a comment. `current_blocks()` matched two regexes that
both embed `MARK = "# auto: daily limit"`, and `drop_block()` independently refused to touch an entry
unless that same literal appeared within its first six lines. That is a fragile key: it is not what the
entry *says*, it is a label, and any writer that fails to attach it - an older copy of this tool, a
different guard, a human editing the policy by hand - produces a ban that nothing on this rig can ever
lift. There is no error, no warning, and no run that mentions the entry at all; it simply becomes
permanent.

Three entries were in exactly that state, all dated 2026-09-08 and all still in force on 2026-09-15. The
cost is not tidiness. All three denied `code` and `review`, and those are the two lanes that collapsed with
no usable model on the evening of 2026-09-15 - two candidate models held out of them for a week over a cap
that reset the same night.

## The probe, and why one of the three stayed denied

`moonshotai/kimi-k3`'s stale copy was routing-neutral: the bare `kimi-k3` entry ("16 requests/day on the
subscription - plan-paid only") and `nvidia_nim/moonshotai/kimi-k3` both still match it by substring, so
removing the dated copy changes nothing about where traffic goes. It was left for the fixed tool to lift on
its own next run, which is also the cleanest proof that the fix works.

`gemma-4-26b-a4b-it:free` was the ambiguous one - "879 failures against 0 answers" reads like a model that
was genuinely broken that day, not one that merely ran out of requests. It was probed rather than guessed
at, with the rig's own `model-probe`, the same tool `model-daily-cap` uses for its "cheap request,
answered → the pause lifts" path. It answered HTTP 429 in 416 ms, seven days on and long past any nightly
reset. Two controls separate that from the obvious alternative explanations: a sibling on the same account
(`liquid/lfm-2.5-2.6b:free`) answered `ok` in the same minute, so our shared free-tier allowance is not what
refuses; and the non-free Google route for the same model answered `ok` in 1343 ms earlier that day, so the
model is not dead. It is this particular free OpenRouter copy that the provider throttles for us.

So both of its deny entries keep their ban, and their reason was rewritten to say that, dated today, with
the probe numbers in a comment above it. They no longer masquerade as an expired daily limit, which also
means the newly sharper sweep leaves them alone - the right answer arrived at by the same predicate rather
than by an exception.

## The fix

`current_blocks()` and `drop_block()` now share one `deny_entries()` scan and one `expiry_day()` predicate.
Sharing them is the point: the two disagreeing about what a daily-limit entry looks like was the bug, and a
ban the tool can see but not remove is no better than one it cannot see. `expiry_day()` reads the entry.
The marker is still honoured and the two original marker-anchored expressions still run and are merged in,
so a policy shaped in some way this rewrite has not seen reads exactly as it used to.

The dangerous half of this is deciding which dates are expiries. Almost every reason in the policy carries
a date and almost none of them is a deadline - "checked twice on 2026-08-11", "Groq retires it on
2026-08-16", "the owner's decision of 2026-09-04", "auto: refuses our requests (2026-09-08), 6/7 failed".
Those record when we looked. Sweeping one would put a genuinely dead route back into the chains, which is a
worse failure than the stranded ban being fixed. So a date alone never counts. It counts only inside one of
the two sentences this rig itself writes for an allowance a clock reopens - `daily limit (YYYY-MM-DD)`, what
`add_block()` writes, and `... window is spent ... on YYYY-MM-DD`, the refusal-storm phrasing. Both name a
counter that resets at a known hour; everything else is evidence, and evidence does not expire. That
sentence is in the code, above `EXPIRY_SHAPES`.

Broadening what `drop_block()` will remove needed one more guard. `add_block()` calls it first so that
parking a model twice is idempotent rather than additive, so a key that also carries a permanent decision -
`kimi-k3` again - has to survive being parked and unparked. Because `drop_block()` now uses the same
`expiry_day()` test, a structural entry is never a candidate, and the self-test asserts that specific case.

Patch: `rig/.a-ban-with-no-marker-is-a-ban-forever.py`, idempotent (skips the tool if it already defines
`EXPIRY_SHAPES`, skips a policy entry that already carries the new reason). Before installing anything it
runs the patched classifier over an embedded fixture holding every reason string observed live - four
temporal, nine structural, several of them with a parenthesised date - and refuses to install unless the
four and only the four come back, and unless dropping each of the nine structural ones is a no-op. It
validates with `ast.parse` / `yaml.safe_load`, preserves the mode across `os.replace`, and leaves a
`.bak-a-ban-with-no-marker-is-a-ban-forever` beside both changed files.

## Verified live (gateway, LXC 104)

The live `/usr/local/bin/model-daily-cap` was `md5 af2f5e4a5c6511a5b0de985ceb2d7c53`, byte-identical to this
repo's committed `devtools-stacks/litellm/model-daily-cap` at `32f4ed6` (archive) - no drift, nobody else's edit
underneath.

Rehearsed first on copies in `/tmp/dry` on the gateway: the patch applied, ran clean a second time, and the
resulting policy differed from the live one in exactly two values - the two gemma `reason:` strings. All 32
deny keys and every other field were identical (checked by comparing the parsed mappings key by key).

Then installed for real:

- `model-daily-cap --dry-run`: `restored moonshotai/kimi-k3 (blocked since 2026-09-08)`. The stranded entry
  is visible for the first time in seven days. Neither gemma key appears, because they now state a
  structural finding.
- `model-daily-cap` (real): removed that entry, re-measured tool calling on `nim:moonshotai/kimi-k3`,
  re-parked `gemini/gemini-3.5-flash` (29 of 20) and `gemini/gemini-3.6-flash` (23 of 20) for today, wrote
  `/etc/litellm/config.yaml` and restarted the proxy - `Proxy restart: ok`. The router config was left to
  the tool; nothing was hand-edited.
- Afterwards: the policy parses, 31 deny keys (was 32), exactly one deny entry each for `gemini-3.5-flash`
  and `gemini-3.6-flash` (no shadowing duplicates), both gemma entries hold the probed reason, and `kimi-k3`
  and `nvidia_nim/moonshotai/kimi-k3` are untouched.

`policy-drift` reported 25 divergences after the run, all of the form "`opencode-go` is routed as `<alias>`
but is not in `enabled`". That is pre-existing and unrelated - `opencode-go` is absent from the policy's
`enabled` list and was before this change - and `policy-drift` only reports. Not touched here.
