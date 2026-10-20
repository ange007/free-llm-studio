# The rig, 2026-09-09 → 2026-09-10: what was measured, decided and left open

Written because the conversation this came out of drifted heavily toward `components/pie-js`, and the rig's
nuances are the kind that vanish when a transcript is summarised. Everything below is a number somebody can
re-run, with the command or the file that produced it. Where a subagent reported something, the number here
is the one **I** re-measured afterwards — twice tonight the report and the tree disagreed in detail.

Companion records: `log.md` (the narrative diary), `docs/TASKS/` (the open work),
`docs/TASKS/done/` (closed, with execution logs), `rig/.*.py` (every patch script, each with its
measurement in the docstring).

---

## 1. The gateway (LXC 104, `192.168.1.162`)

### 1.1 What was already fixed before tonight, and stays fixed

* the kontrl room's wedge — a five-part fallback/cooldown fix; `RouterRateLimitError` is a `ValueError`,
  **not** an `openai.APIError`, and `rpm`/`tpm` are enforced by pre-call filtering, so a one-deployment
  group returns a hard 429 instead of walking `fallbacks`;
* a torn read of `config.yaml` that emptied the router → `install_atomically()` (`os.replace` after
  `fsync`);
* 81 restarts a day → only real changes, through `/usr/local/bin/litellm-reload` (hash + 180 s debounce,
  readiness wait, policy-drift check). **It is the only door to a restart**;
* `litellm-snapshot` every 10 minutes: a git commit in `/etc/litellm` **and** YAML validation with an alert;
* `rig-notify` + `OnFailure` drop-ins on 12 units;
* the gateway was down 1 h 43 min after a host reboot because CT 104 had `onboot: 0` → `onboot: 1`,
  `startup: order=2`, and `rig-gateway-watch` on the **hypervisor** (5-minute timer), because a notifier
  living inside the gateway cannot report a gateway that is down.

### 1.2 `tools_ok` was measured on a path no room uses (`rig-model-06`, left **open**)

Both halves of the original disagreement were real.

* **the fixture was ours.** The old probe asked for a replacement and declared only one side of it. Same
  model, same endpoint, same run: `false 0/3: missing fields: old_str` with the old fixture,
  `true 2/3` with the corrected one. The acceptance check now reads its required fields **out of the
  schema**, so "demands an argument its own schema does not declare" is structurally impossible.
* **there is no by-name alias per deployment**, and `model-plan` writes none:
  `model=nvidia_nim/nvidia/nemotron-3-super-120b-a12b` → `400 Invalid model name`. So a proxy-path verdict
  is recorded as `unrouted` rather than silently replaced by the direct call.
* nemotron, the model the task was about: proxy `None (unrouted)`, direct `true 3/3`, stored value had been
  `false`.

My own counts in `/etc/litellm/bench-big.json` (**note the path** — the task file said
`/var/lib/model-plan/`, which does not exist):

```
total 180 | tools_ok {true 60, false 0, none 120} | tools_ok_direct {true 61, false 18, none 101}
tools_path {"direct (legacy, pre-2026-09-09)": 102, "not asked yet (legacy voided)": 19,
            "proxy:code-fb1": 1, "None": 58}
/usr/local/lib/free-llm/tool_probe.py  485 lines; model-context-bench and model-guard both import it,
                                       0 own fixtures left
```

19 `false` verdicts were voided to `null` (a `false` measured on the wrong path is not evidence); no `true`
was changed, so no lane moved. **Only one record has a real proxy verdict** — the timer needs about a week.

Left open for a reason worth keeping: the guard asks at 46 000 tokens and the bench at a few hundred, and
the guard still writes nothing into `bench-big.json`. Two measurements of one fact remain. Closing it costs
either 12×8 requests a night at 46k or a probe that no longer resembles a room's step. **Owner's call.**

### 1.3 The proxy's own health check (`rig-model-12`, left **open**)

Measured over 24 h before the switch: **liveness 2630–3298 rows against 1286–2052 of real work** (the two
ranges are two windows), i.e. **56.3% of the fleet's rows and 0.10% of its prompt tokens**; 37 models
probed, **21 of them did no work at all that day** (54.2% of liveness rows); and `gemini-3.5-flash`, whose
`providers.yaml` `model_capacity` is **20 a day**, received **23** liveness requests with **0** work
behind them.

**The hypothesis in the task's own opening was disproved.** Framed as case-control on `api_base` (the real
rpm boundary — a same-`model` join returns zero for every group because liveness rows carry the bare
upstream id and work rows the LiteLLM id, and `model_id` is empty on all 3099 liveness rows):

| group | rows | within 60 s of a check | within 120 s |
|---|---|---|---|
| success (control) | 1290 | 7.1% | 16.1% |
| 429 (case) | 92 | **3.3%** | **5.4%** |

Exposure baseline 3.8%. A **successful** request was 2.2× more likely than a refused one to sit just after
a check. So the check is **not** why a room gets 429, and `rig-model-04-more-free-capacity` keeps its full
weight and still needs a real cause. 332 of 386 refusals (86%) were on the `plan` lane — which is
`rig-model-14`'s lane.

`background_health_checks` is now **false**. It is justified by the other two findings, not by the 429
story: **nothing reads the result** (every consumer asks `/health/readiness`; the routing page reads
`health.json`, which `model-health` writes) and `model-health` **sends nothing at all** — verified as an
absence of capability, its whole import list is `argparse, io, json, math, os, re, subprocess, sys, time`,
and its SQL explicitly excludes the proxy's own rows. `config.yaml.bak-liveness-one-voice` is one line away
if that reasoning is ever rejected. Last liveness row ever: `2026-09-09 21:49:40`.

Two corrections to that task's own evidence: `model-guard` is `OnUnitActiveSec=45min` (not 15) and
`model-repair` is 2 h (not hourly).

### 1.4 Three deployments asked for a key nobody has (`rig-model-14`, **closed**)

`CLINE_API_KEY` was absent from `.env` and asked for by `plan`, `plan-fb1` and `plan-paid-fb1` — a lane's
head and its first fallback, able only to answer `500 … Missing credentials`.

The fix is the mechanism, not the key: **`model-plan` now refuses to write a deployment whose key name is
not in the environment it will run in, and says which one it skipped.** Three gates, the last of which sees
every route into the file (a chain the planner built, an entry kept from the live config, a head pinned in
`providers.yaml`). Scope is far wider than cline — the same gate refuses **916 catalogue models across 8
baskets** whose key names are in no environment: deepinfra 187, zenmux 185, novita 151, cline 147,
huggingface 139, vercel 62, kilo 27, ollama_cloud 18.

**A real bug was found in `unroute_provider()` before it ran**: it filtered chain links on deployment names
only, but `model_group_alias` maps `plan-fb2…fb8`, `lane` and the `code`/`review`/`reasoning` ladders onto
live heads. As written it would have deleted **14 working `fallbacks` rows including `{"plan": ["plan-fb1"]}`**
and all 4 `content_policy_fallbacks` rows, and it never touched the other two chain lists at all.

After, verified by me on the gateway:

```
deployments 65 | fallbacks 92 | content_policy 4 | context_window 7 | aliases 42 | dangling links 0
os.environ names asked 7, present 7, missing none
model-plan --check  →  keys: 6 asked for, 6 in /etc/litellm/.env, 0 missing   EXIT:0
llm-verify          →  11 aliases, all answered, EXIT 0;  `code` 0.4 s (was 93.4 s)
credential failures →  24 in 26 h, none in the last 3 h
```

### 1.5 Found and **not** fixed on the gateway

* **4 orphaned deployments answer `410 Gone`** — `plan-fb-nim`, `reasoning-fb-nim`, `review-fb-nim`,
  `code-fb-nim` on `nvidia_nim/minimaxai/minimax-m3`, a model `providers.yaml:369` **already denies** for
  NIM. Deny/config drift; nothing routes to them, so no live cost.
* **`rig-carry-tools` does not carry `model-catalog.json`** — the mirror's copy is three days old and has
  no `keyless` field at all, so an agent reasoning about capacity from the mirror reasons from a stale
  catalogue. The 147-row catalogue edit from `rig-model-14` exists **only on the gateway**
  (`model-catalog.json.bak-a-key-nobody-has` beside it).
* **`model-health` has no notification path** — deliberately not added: a 10-minute notifier without a
  threshold is how `model-daily-cap.bak-storm` got its name.
* **`llm-verify` does not cover `plan` / `plan-paid`**, which is part of why 1.4 went unseen for so long.
* `rig-model-12`'s two named remainders: the panel's `dash_routes()` reads only `raw["routes"]` and drops
  the new `purposes` block; and requests-by-purpose is printed by a tool rather than by the routing page.

---

## 2. The panel (LXC 109, `192.168.1.232`)

### 2.1 Provider keys never travel in clear text again

Order mattered and was chosen so no window existed where a key request fails: the **gateway** first
accepted both paddings, then the page moved to encrypting in the browser, then the transitional arm was
removed. Removing it was not cosmetic — with the v1.5 arm present, a blob encrypted to a *different*
3072-bit key returned `returncode 0` with garbage, and only `.decode()` objected. With OAEP alone such
blobs are refused 5 of 5.

Two things found on the way, both worse than the task:

* **no pin existed at all.** `can_write` was only `os.path.exists(provider-request.pub)`, so a substituted
  public key in the MEGA-synced mirror would have had **every** key encrypted to whoever put it there,
  silently. Proven by really substituting one: `/api/dash/provider-key` → **409**, all 43 key boxes
  disabled with the reason and both hashes on the banner and on every card.
* **`crypto.subtle` is undefined at `http://192.168.1.232:8099`** (`isSecureContext: false`), so the origin
  was a second blocker → an HTTPS listener on **8100** from the existing internal CA (traefik's leaf
  already carries `IP:192.168.1.232`).

Proven end to end with a 29-character throwaway: only `secret_enc` in the POST body, 384 bytes of
ciphertext, `padding oaep-sha256`, `would set COHERE_API_KEY (29 characters)`, and **0 occurrences** of the
value across `/var/lib/review-server`, the action journal, both journals, the whole mirror, `/etc/litellm`
and the `.env` backups; `.env` sha256 unchanged.

The limit, written into the code rather than left implied: the pin defends against a substituted key in
the mirror and a rewritten response, **not** against a modified page — and over HTTPS from the panel's own
certificate that means trusting the panel host, which is the trust the token already implies.

### 2.2 The plain-HTTP write path is gone

The loopback exemption is out of `write_refused()`. Both internal callers (`canvas-lane-follow`,
`room-outcome-audit`) read `/var/lib/review-server/panel-token` (`600 root`, 43 characters) and send
`X-Panel-Token`; in `room-outcome-audit` the token goes only to `PANEL` urls, not to the canvas ones that
share the same `call()` helper. Proven not with curl alone but through the callers' own code: a real task
dispatched, paused, and `canvas-lane-follow` as a systemd unit resuming it (`paused → running`).

My own probes: `POST /api/dash/{room,settings}` without a token → **403** on 8099 **and** 8100; with a
one-character-off token → **403**; reads unchanged (`/api/dash/rooms`, `/api/tasks`, `/static/panel.js` all
200).

**Port decision:** 8099 is the machine port, 8100 the operator port. Both serve every read and both demand
the token for every write, so this is not a privilege boundary. Only the four **page** paths hand an
operator over to `https://host:8100<path><query>`; `/api/*` and `/static/*` never move, which is what keeps
the two callers on plain HTTP without needing the internal CA. `?plain=1` opts out, and an interstitial
carries the ten per-origin preference keys through the URL fragment so a session is not lost.

### 2.3 `/api/tasks` answered `[]` on a rig with six rooms

`raw_rows()` read only the Telegram bridge's `*.goal.json` snapshots, and all eight were closed
(21–27 August); the six live rooms had been dispatched by the panel's own `dispatch_task`, which tags the
conversation and writes no goal record. So the review view had no data at all — which is why nobody had
ever seen the diff view. Fixed by reading the rooms too (a room carrying `task` + `project` tags becomes a
goal-record-shaped row, bridge records winning on conflict). Now: **7 cards in 0.27 s**, card `906b2a3f`
with **76 changed files**, and `base-state/i18n/utils.ts` yielding **99 diff rows** (40 add, 36 del, 17 ctx,
2 hunks, 4 meta) — all three re-measured by me.

Diff contrast over eight combinations (390×844 and 1440×900, dark and light, unified and split): worst
**4.87:1** (the added-side mark in the light palette), zero overflow at both widths, zero console errors.

### 2.4 A working room read as `merged` (`rig-panel-11`, **closed**)

Before: `live=4 merged=3 gone=4 all=7` — **eleven over seven**, four rooms in two chips each. `item_of`
decided the chip from `state["ahead"] == 0` alone, and since the agents produce **no commits at all**, that
is the normal state of a room that is working — so the default `live` chip hid exactly the rooms an
operator wants, under the text "nothing live — all merged, or the branches are gone".

After, my own probe: **7 rooms, all `working`, sum of states 7 = all, "merged while dirty" = 0**.
`bf532be6`: `merged_into_base True, ahead 0, dirty 85`. `merged` now requires the tip reachable from the
base (`git merge-base --is-ancestor`) **and** a clean tree. The old code *could not* ask that question,
because `git()` returned stdout and swallowed the exit status.

### 2.5 `rig-panel-07` (settings), left **open** on one clause

Rows two and three of its table are done and rendered from **one schema** — the messenger was a
hand-written `FIELDS = [...]` array in the page's script; `settings.json` held appearance defaults **no
fresh browser ever read** (four literals in `panel.js`); and a `where: browser` save never reached the host
at all. Proofs: **0 hits** for the bot token (and for its secret half alone) in the served `/settings`,
`/api/dash/settings` and `panel.js`; every write in `actions.log`; three Telegram messages actually
delivered around a pin and an unpin with the bridge `.env` intact at 13 keys; a cleared-`localStorage`
browser inheriting `light/compact/en/120/all`.

Unproven, and why it stays open: "`model-watch-notify` sends to what the settings say, and sends nothing
when `platform: none`" — nothing here set `platform: none` and proved a real notice was suppressed.

The provider section was **deliberately not** folded into the schema: 49 repeated records with a
browser-side RSA-OAEP encrypt-before-send against a pinned key, and sharing the schema would mean rewriting
`encryptSecret`'s call sites to satisfy a form generator, in the one place where a mistake ships a key to
somebody's cloud.

### 2.6 `dash_demos`, and one thing not fixed

`9` HTTP requests → `5`, one MCP session with the calls concurrent; `/api/dash/demos` 0.672 s → 0.441 s
cold and 0.682 s → **0.001 s** past the 120 s TTL (what every load used to pay); the routing tab in a
browser 1061 ms → 653 ms. `list_apps` cannot replace it (it lists only the three managed apps, not demo
compose stacks) and `compose_status` with `""`, `{}` or `"all"` is refused.

**Not fixed:** `cached_warm` will serve a stale answer indefinitely if the background refresh keeps
failing, with no staleness signal on the page. Also pre-existing: `/opt/stacks/oh-telegram/.env` has
`WEBHOOK_PORT=8099`, which the bridge cannot bind because the panel holds it.

---

## 3. Security

### 3.1 An ssh private key was in the synced mirror for five weeks

`devtools-stacks/serverkit-mcp/id_sk` — ED25519, `serverkit-mcp@devtools`, in the tree from **2026-08-04
to 2026-09-10**, therefore in the MEGA account and its version history for that whole time. Authorised as
**root on the application host** under `command="/usr/local/bin/sk-run"` with every forwarding off, so the
exposure is the `sk-run` whitelist — builds, tests, demos, `new-app` — not a root shell.

Rotated end to end, each step proven: new key `SHA256:gGzOs4uDOXvb…` authorised with the same forced
command → container restarted → the panel's own MCP path answering (`raised: ['pie-js-demo']`,
`candidates: 3`) → the old entry dropped from `authorized_keys` → the retired key **refused**
(`Permission denied (publickey,password)`) → the retired pair moved to `/root/keys-retired` on LXC 109,
outside every mirror.

**The cause is closed too, and the near miss is the interesting part**: `stacks-backup`'s own header claims
the `.env` files "are included on purpose", and the mirror holds none — because `for f in "$SRC/$name"/*`
does not match dotfiles. An accident of globbing, not a decision. The guard is now explicit, by name and by
first line, and it prints its refusals:

```
refused: serverkit-mcp/id_sk (key material)
refused: serverkit-mcp/id_sk.pub (key material)
files copied: 77
```

`free-llm/.megaignore` fences the same shapes a second time, and kept this tree's own previous rule
(`-dnG:.openhands`) which the copy would otherwise have dropped.

### 3.2 What is still owed, and it is the owner's decision

* **rotate the gateway master key and the four provider keys.** They sat in `keys.md` in clear text from
  2026-08-21 to 2026-09-09; MEGA's version history still holds those copies. Not done autonomously because
  every consumer holds the same key and rotating it stops the rooms mid-run.
* the master key **is** where the rule says: on the gateway, `LITELLM_MASTER_KEY` and its local
  `LITELLM_KEY` are the same 51-character value (`sha256 0880d2cd…`), while the devtools host holds a
  **different** 25-character key (`dfffe4ec…`). No copy of the master on the panel host.
* **one key for the whole fleet** (`rig-model-13`, open): **0 of 64 808** spend rows carry
  `spend_logs_metadata`; all real traffic lands under one alias; no `/key/generate` call exists anywhere in
  `devtools-stacks`. So per-room cost is unknowable, a refusal cannot be attributed, and rotation is
  all-or-nothing.

### 3.3 `rig/publish-audit.py`

Separates a **secret** (a value that grants access — blocks a commit in either repository) from a
**private reference** (true but nobody else's business — expected in the rig, forbidden in the core), and
runs over the **staged** files, because a `.gitignore` is a claim until the index agrees with it. It is what
found the ssh key, before the first `git add`.

---

## 4. Two repositories now exist

| | rig | core |
|---|---|---|
| working copy | `Domains/free-llm` | `Domains/free-llm-core` |
| first commit | `b32c6fb` (archive) — 841 files, 155 846 insertions | `0642c6f` — 101 files |
| bare mirror | `/srv/git/free-rig.git` | `/srv/git/free-llm.git` |
| audit | `secrets: 0` over the staged files | `secrets: 0`, `private references: 0` |

`free-llm` had **no git at all** until tonight — not locally, not as a mirror — which is why no canvas room
could ever be dispatched against it (`repo_can_branch()` needs a repository to branch), and why all rig work
has always gone through me or a local agent rather than a room.

The core carries the 41 gateway tools, `lib/tool_probe.py`, the systemd units,
`policy/providers.example.yaml` in place of the real policy, `docs/{contract,models,policy,providers,tiers,
watchdogs}.md`, and an `install.sh` of 418 lines in fourteen idempotent steps. Independently re-scanned by
me over its 101 files, reading them in Python rather than through a shell: **0** hits for this network's
addresses, `pct` calls, MEGA paths, container ids, the operator's mail,
`agent-canvas`/`oh-telegram`/`review-server`/`openhands`, and room uuids.

`rig-repo-05` stays **open** on three proofs that all need a machine that is not busy: a clean-host
`install.sh` run, `free-rig` installing on top with every rig tool completing a pass, and one task
dispatched from the panel and carried by a room **after** the split. `model-watch`'s restructuring
(measurement in the core, notifier in the rig) is described and not yet done.

---

## 5. Method notes that cost real time tonight

* **`wsl -d Ubuntu-24.04 -- bash -lc 'for p in …; do grep -- "$p"; done'` loses the loop variable.** The
  pattern reaching `grep` is the empty string, which matches every file — two of my own passes over the core
  tree disagreed with each other and with the audit before I noticed. Put loops in a script file.
* `bash -lc '…; echo $?'` reports `0` for a command that exited `1`. Run a file when the exit code matters.
* **a long `printf` payload on an ssh command line gets mangled** — a 7 KB base64 blob produced
  `pc: command not found`. Carry files with `scp`, not with `printf`.
* **three quoting layers** (`ssh` → `pct exec` → `su - postgres -c`) break SQL: `(` becomes a shell syntax
  error and `||` splits into words. Write the SQL to a file and use `psql -f`.
* patch discipline that works on these tools: a Python script with the measurement in its docstring,
  idempotent with its own marker, **line-index edits with assertions** (exact-match across a shell
  continuation line failed three times), `ast.parse` before installing, `os.replace` after `fsync`, and a
  `.bak-<slug>` beside every file.
* **verify what an agent reports.** Tonight: a bench path that did not exist (`/var/lib/model-plan/` for
  `/etc/litellm/bench-big.json`), a "branches slipped" reading taken while the suite was red and which did
  not reproduce, and a "commit appeared that I did not make" which was mine. All three reports were
  otherwise accurate — the discipline is cheap and it keeps them honest.

---

## 6. Open, in the order I would take them

1. **`rig-model-13`** — a key per room at dispatch, `spend_logs_metadata` for the callers that cannot have
   one, budgets and rpm per room. It unlocks per-room cost, attributable refusals, and a rotation that is a
   sequence of small steps instead of one interruption of everything.
2. **`rig-model-04`** — more free capacity, and it now needs a *real* cause: the health check was
   eliminated as the explanation for the lanes' 429s, and 86% of tonight's refusals were on the `plan` lane
   whose head was dead.
3. **`rig-repo-05`**'s three remaining proofs, which also give the core its first clean-host install.
4. **`rig-panel-07`**'s last clause (`platform: none` suppressing a real notice).
5. **`rig-model-12`**'s remainders — the panel dropping the `purposes` block, and a notifier for
   `model-health` **with** a threshold.
6. **`rig-model-06`**'s two-measurements-of-one-fact, once the owner decides what a guard probe should cost.
7. **`rig-model-02`** (agents back on a lane whose head clears the quality floor when the purse resets).
8. the five loose findings in 1.5 and 2.6, each of which is small and none of which has a task file yet.
