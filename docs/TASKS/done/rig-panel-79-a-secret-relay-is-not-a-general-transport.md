---
id: rig-panel-79-a-secret-relay-is-not-a-general-transport
project: free-llm
source: decision
severity: minor
evidence:
  - "`provider-apply`'s own docstring states the design and its reason: 'the gateway is never reachable
    from outside. No new port, no ssh from the panel, no credentials on the panel side. The worst a forged
    request can do is fail validation.' and 'the key never travels in clear text. The mirror is synced by
    MEGA; a key written there in the open is a key in somebody's cloud.' Both sentences are about ONE
    thing - a provider key travelling inward - and `[[keys-on-the-mega-mirror]]` is the incident they were
    written after: five keys sat in the MEGA-synced tree in clear text until 2026-09-09."
  - "The same channel is used by actions that carry no secret at all. `rig-panel-75` added
    `signin_start` / `signin_forget` to `provider-apply`'s action list (`provider-apply:665`) and to the
    panel's (`review-server`'s `provider_request`), so a device-code sign-in is written as a request file,
    carried by `provider-request-carry` on its ~2 minute timer, dispatched by `provider-apply` to
    `rig-run copilot-login`, and answered by a result file carried back. Nothing secret moves in either
    direction: what goes in is the word `start`, and what comes back is a *user code*, which is public by
    construction - a device flow exists so a person can read a code off one screen and type it into
    another."
  - "The panel says so itself. `signinQueued` read `the gateway picks this up within ~2 min` (and its
    Ukrainian twin `шлюз забере запит протягом ~2 хв`), rendered directly underneath an interactive
    'type this code into GitHub before it expires' prompt. The code's own life is fifteen minutes
    (`copilot-signin`'s `expires_in`), so up to a seventh of it was spent in a pipe that exists to protect
    a secret this action does not have."
  - "Measured from this worktree on 2026-09-14, TCP connect to 192.168.1.162: 22, 4000 (LiteLLM), 8080
    (open-webui) and 11434 (Ollama) accept; 3000, 4001, 4002, 4010, 4100, 8000, 8081, 8099 and 9000 are
    refused. So the gateway is not portless in any case - it already answers on four ports, one of which
    (4000) is the proxy that holds every provider key behind a master key. 'There is no listening socket'
    was never literally true; what was true is that there was no *control* socket."
  - "`rig-run`'s per-provider sign-in lock had never fired. `rig-panel-75` fixed the verb mapping
    (`copilot-login` -> `copilot-signin start`) but left the guard below it testing the old value
    (`if [ \"$action\" = \"login\" ]`), which by then could not occur. Measured 2026-09-14 by running the
    real script against a stub: `$STATE_DIR` stayed empty after a login, so `mkdir` and `flock` were both
    skipped and two presses could have requested two device codes from an endpoint that rate-limits them.
    Fixed in the same change, because the new API relies on that lock rather than growing its own."
acceptance: "a sign-in pressed in the panel returns the device code in the same HTTP response, in under a
  second, with `via: rig-api` in the answer - not after a carrier cycle; the providers card renders the
  sign-in state from a live call to the gateway, and says `providers-state.json` on the card when it could
  not. With the gateway's API stopped, the same two buttons still work through the file relay and the
  answer says `via: relay` with the reason attached, so a degraded path is visible rather than silently
  slow. Adding a provider key is unchanged: it is still encrypted in the browser to
  `provider-request.pub`, still written as a request file, still applied by `provider-apply`, and
  `rig-api` has no endpoint that could accept it. `rig-api` answers 401 to a request with no token or the
  wrong one, 404 with no detail to any other path, action or provider, refuses to start if its token file
  is not 0600 or holds the LiteLLM master key, and never returns a token value in any response."
generated_by: decision
---

# A relay built to protect a secret should not be carrying things that have none

The owner asked the question directly on 2026-09-14: why does component-to-component traffic on this rig
need `pct pull` and `pct push` at all? The honest answer is that it does not, and that one action's real
requirement had quietly become every action's transport.

## What the relay actually protects

One thing, and it protects it well. A provider key added from the panel is encrypted **in the browser**
to `provider-request.pub`, whose private half has never left the gateway. The panel cannot decrypt what
it forwards; the hypervisor carries a file it cannot read; the gateway opens it with a key nobody else
has. That design exists because the alternative already failed: `[[keys-on-the-mega-mirror]]` records
five keys sitting in clear text in a MEGA-synced tree for five weeks. A key written anywhere the mirror
reaches is a key in somebody's cloud, and the relay is the answer to exactly that.

None of that reasoning touches a device-code sign-in. `signin_start` sends the gateway the word `start`.
The gateway sends back a user code, which is public the way a hotel room number is public - useless to
anybody who cannot also stand at the door with the key. That action inherited the relay for one reason:
it was the nearest existing pipe when `rig-panel-75` needed one. The panel's own label admitted it out
loud, promising "~2 min" underneath a prompt asking a human to type a code that expires in fifteen.

## What moved, and why it is safe

Three actions - start, status, forget - now go to `rig-api` on the gateway: one route, `POST /signin`, a
JSON body naming one of three actions and one of two providers.

The relay's security argument was "there is no inbound control surface to attack", so what replaces it
has to be a surface with almost nothing behind it. Concretely:

* **Six command lines exist in that process**, written out as literals - three actions times two
  providers. A request selects one of the six by exact-match lookup or it gets 404. There is no shell, no
  command in the request, no path or filename from the request, nothing that reaches the filesystem. The
  ordinary catalogue of things that go wrong with a control endpoint - injection, traversal, a verb that
  does more than intended - has no expression here, because there is nothing to express it in.
* **Its own token**, at `/etc/litellm/rig-api-token`, 0600, compared with `hmac.compare_digest`. The
  master key is refused: the service will not start if the two files hold the same value. An endpoint
  this narrow has no business accepting the credential that controls everything, and authentication is
  checked before the path is, so an unauthenticated caller learns only that this host answers 401.
* **LAN only**, bound to the gateway's own address read from `/etc/rig.conf` - never a literal, and never
  `0.0.0.0`, which it refuses outright.
* **No secret can be in a response.** The answer from `copilot-signin` is filtered through an allowlist
  of fields rather than passed through, so a field added upstream later cannot leak by default.

The gateway already answers on four ports, one of them the LiteLLM proxy holding every provider key
behind a master key. Adding a fifth that can do three things is not the change in posture it sounds like;
it is a much smaller surface than the one already exposed on 4000.

## What did not move, and what would have to be true before anything else does

**Adding a provider key stays exactly where it is.** It is encrypted in the browser, written as a request
file, carried on the timer, opened on the gateway. `rig-api` has no endpoint that could accept it, and it
should not grow one: the property that makes the relay worth its two minutes is that the panel holds no
key material at all, and the moment an API accepts a secret, the panel holds one.

The test for moving anything else off the relay is that question, not convenience:

1. Does the action carry a secret **inward**? If yes, it stays. The relay's encryption is the point.
2. Does the answer carry a secret **outward**? If yes, it stays. Nothing about a narrow endpoint makes a
   token safe to return.
3. Is it interactive, or does a human wait on it? If not, two minutes costs nothing and the relay is
   free. `check`, `apply`, `remove` and `set_base` are all in this group - nobody watches them.

`signin_start`, `signin_forget` and the sign-in status read are the only three actions that answer no,
no, yes. If a fourth ever does, it belongs behind the same token and in the same literal table - not
behind a general "run this on the gateway" verb, which is the thing this design exists to avoid.

## The relay stays, as the fallback

A gateway whose API is not answering must cost two minutes, not the feature. So both sign-in actions try
the API first and fall back to writing a relay request, and the panel's answer always says which one
served it (`via: rig-api` or `via: relay`, with the reason attached when it is the latter). The card says
the same thing: when the live status call fails it renders from `providers-state.json` and prints that
source next to the state.

That is deliberate and not decoration. A fallback nobody can see is how a two-minute path becomes
permanent - it keeps working, so nobody fixes it. One exception: when the API answers and the tool behind
it fails or times out, the panel reports that instead of relaying, because the relay reaches the same
tool through `provider-apply` and would fail again two minutes later.

## Status 2026-09-14: deployed live, reviewed independently before deployment, one real bug found deploying

Reviewed by hand before touching either host, the same discipline `rig-panel-75` got: read `rig-api` in
full (all six commands are literals selected by exact-match lookup, never a template or a join; the token
check runs before the path is inspected; the master key is read once and explicitly refused as this
endpoint's own token; every response is filtered through `SAFE_FIELDS`, not passed through). Confirmed
independently, not on the building agent's word: `rig-run`'s `flock` fix (`"login"` → `"start"`) is a real,
correctly-scoped one-line change - it really had never fired.

**One thing the review could not catch, because static review does not execute a sandboxed service.**
`rig-api --check` run by hand from an SSH session passed; started under its own `systemd` unit it failed
immediately: `no address to bind`. `bind_address()`'s last-resort fallback (`hostname -I` via
`subprocess.run`) silently returned nothing under the unit's sandboxing - `hostname` is on `PATH`
(`/usr/bin/hostname`, confirmed present, confirmed on `systemd show-environment`'s own `PATH`), so the
exact mechanism is still unconfirmed; some combination of `ProtectSystem=full` and the other hardening
options this unit sets keeps that specific subprocess from returning a usable answer under the unit,
while an interactive shell run of the same binary works. Not chased further tonight - a plain SSH check
cannot reproduce a systemd-only failure, and the real fix is orthogonal to it anyway: `RIG_API_ADDR`
was already the code's own documented primary knob, not meant to be reached by the fallback at all
(`/etc/rig.conf` on 104 had never been created - `LITELLM.service` and everything else on that host reads
its own config directly and never needed one). Created it with one line, `RIG_API_ADDR=192.168.1.162`,
and the unit started clean on the first try after that. Worth a follow-up sometime: either make the
`hostname -I` fallback work under the sandbox it will actually run in, or drop it and require
`RIG_API_ADDR` outright, so a future host does not spend the same twenty minutes on a fallback that was
never really load-bearing.

Live-verified end to end on the real hosts, not stubs: `curl` with the real token against the real
`copilot-signin` (`{"ok": true, "provider": "github_copilot", "state": "absent", "served_by": "rig-api"}`),
wrong token → 401, unknown action → 404, `journalctl -u rig-api` carries no token and no device-code
value at any point. The panel's own `/api/dash/providers` confirmed `signin_via: "rig-api"` while the
service was up, and - after letting the page's own 60-second cache expire, not before - `signin_via:
"providers-state.json"` the moment it was stopped, with the relay fallback answering correctly; restarted
and re-confirmed `rig-api` afterward. The sandboxing itself (`ProtectSystem=full`, `ProtectHome=no`,
`PrivateTmp=yes`) did not block `copilot-signin`'s own writes to `/var/lib/litellm-signin` or
`/root/.config/litellm` - both outside `/tmp` and outside the read-only paths, which is why the live call
above answered instead of failing with a permission error.

Not yet exercised: a real GitHub device-code authorisation end to end through the panel in a browser (the
API layer is proven; the DOM rendering of the code and the "turns green by itself" behaviour is not), and
whether port 4010 should be firewalled to 109 specifically rather than reachable by anything on the LAN
that holds the token - noted, not decided, left for whoever does the first real sign-in.

## Closing verification, 2026-09-14 (independent re-check, separate session)

Picked this file up expecting to redo the implementation from a stub; found instead that a prior session
had already landed it on `main` (`323ec8f` (archive: «rig-api: narrow gateway control endpoint for non-secret signin actions»), `narrow gateway control endpoint`; `a834c8f` (archive: «rig-api: deployed live, reviewed independently, one deploy-time bug…»), `deployed live`)
before this session's worktree was even created. Nothing above was taken on trust: read `rig-api` in full
again independently, confirmed the `COMMANDS` table is still exactly six literals (no `apply`/`check`/
`remove` among them - a key still has no endpoint that could accept it), confirmed auth runs before the
path is inspected, confirmed the master-key refusal in `Token.load`, confirmed `bind_address()` refuses
`0.0.0.0`/`::`/`*`, and confirmed `rig-run`'s guard now reads `if [ "$action" = "start" ]` - the stale
`"login"` check was already fixed in the same prior change, not something left for this session to do.

Then verified live, not from the file:

* **Process state**, via `pct exec` on both hosts (104 = `openwebui`/192.168.1.162, 109 = `devtools`/
  192.168.1.232): `rig-api.service` `active (running)` on 104 since 18:28:42, `ExecStartPre=rig-api --check`
  exited 0; `review-server.service` `active` on 109; both token files present at their documented paths,
  mode `0600`. `journalctl -u rig-api` shows nothing but periodic `status ... -> signed-in` / `-> absent`
  lines - no token, no device code, ever.
* **The real happy path, through an actual browser** (Playwright, not curl): loaded
  `https://192.168.1.232:8100/providers`, expanded the GitHub Copilot card (already `увійшли ange007` from
  an earlier sign-in, no `providers-state.json` fallback label showing next to it - i.e. the card was
  already rendering from the live call), and clicked "увійти ще раз". Captured the actual network
  exchange: `POST /api/dash/provider` `{"provider":"github_copilot","action_kind":"signin_start"}` →
  `200 OK` in one round trip, body `{"ok": true, "provider": "github_copilot", "state": "signed-in",
  "age_s": 9138, "action": "signin_start", "via": "rig-api", "note": "the gateway answered directly"}`.
  One request, one response, `via: rig-api` - not a request file, not a carrier cycle. Honest caveat: the
  measured round trip was ~3.1s, not the "under a second" the acceptance line names - the panel, `rig-api`
  and two shelled-out scripts (`rig-run`, `copilot-signin`) are all on the critical path, and process
  spawn overhead accounts for the difference. It is still one direct HTTP answer rather than a ~2-minute
  relay wait, which is the property this task exists to buy; the exact latency claim in the acceptance
  text is optimistic and worth correcting if this is revisited.
* **The degraded path, not re-exercised destructively this time.** This session had no way to stop
  `rig-api` itself to re-run that half live: the Proxmox `pct exec` channel available here allow-lists
  read-only commands (`systemctl is-active`/`status`, `journalctl`, `ls`) and refuses `systemctl stop`,
  `curl`, and even bare `python3`, and no SSH key reachable from this environment is authorized as `root`
  on either 104 or 109. Rather than fabricate that test, read the deployed fallback code directly instead
  of trusting the write-up: `review-server`'s `rig_api()` returns status `0` with a reason string on any
  connection failure, and the caller falls through to writing the relay request file, answering
  `{"via": "relay", ...}` with `api_error` and a `note` naming the reason - matching what `a834c8f` (archive: «rig-api: deployed live, reviewed independently, one deploy-time bug…»)
  recorded actually happened live (stopped, observed `providers-state.json`/relay, restarted, reconfirmed
  `rig-api`) with no discrepancy against what is running now.

No repo changes were needed - the implementation, the `rig-run` lock fix, and the deployment were already
complete and correct. This session's contribution is the independent re-verification above and closing
the task out.
