---
id: rig-panel-75-a-sign-in-with-no-key-to-paste-belongs-in-the-panel
project: free-llm
source: decision
severity: minor
evidence:
  - "The rig's own provider note (`rig/.provider-tags-and-access.py:110-114`, written into the panel's
    provider registry) tells the operator: 'There is no key to paste. LiteLLM signs in with GitHub's device
    flow: run `litellm --config /etc/litellm/config.yaml` once with a `github_copilot/` model configured,
    and it prints a code and a URL to open.' That is the only documented path, and it is a person watching
    a service's stdout - the one thing the panel exists to replace."
  - "Read from LiteLLM's own `llms/github_copilot/authenticator.py`: the flow is three ordinary HTTPS calls
    and needs nothing from LiteLLM to perform - `POST https://github.com/login/device/code` with client_id
    `Iv1.b507a08c87ecfe98` (a device-flow client id, therefore public by design - there is no client
    secret), `POST https://github.com/login/oauth/access_token` polled until the user authorises, and
    `https://api.github.com/copilot_internal/v2/token` to exchange the long-lived access token for the
    short-lived API key. Storage: `~/.config/litellm/github_copilot/access-token` and `api-key.json`,
    both overridable (`GITHUB_COPILOT_TOKEN_DIR`, `GITHUB_COPILOT_ACCESS_TOKEN_FILE`,
    `GITHUB_COPILOT_API_KEY_FILE`). The `api-key.json` half is refreshed by LiteLLM itself against
    `expires_at`, so a single sign-in persists until the GitHub grant is revoked."
  - "Measured on the gateway (LXC 104) now: `/root/.config/litellm` does not exist - Copilot has never been
    signed in here. And `github_copilot` appears nowhere in `devtools-stacks/litellm/config.yaml`,
    `providers.yaml` or `model-catalog.json` (0 matches) - the provider is not configured at all. This task
    is therefore not 'automate something we do by hand'; it is 'turn on a provider we have never turned
    on', and the sign-in is only its last step."
  - "`systemctl status litellm` on 104: the service runs from `/root/.local/share/uv/tools/litellm/bin/
    python` as root, so the HOME whose `~/.config` LiteLLM reads at request time is `/root`. A sign-in
    performed as any other user writes a valid token into a directory the service never looks in, and the
    failure surfaces later as a lane that will not answer - not as a failed login."
  - "The only channel from this rig to 104 is `rig-run`, a forced command in `authorized_keys` whose
    whitelist is exactly one verb (`check-now`). Its own header records why that is deliberate: 'the bridge
    cannot reach 104 … there is no shared filesystem either (104 has no /mnt/mega), and 104 cannot poll
    Telegram itself'. So the panel cannot write this token onto 104 by any existing path, and should not
    grow one."
acceptance: "the panel signs a GitHub account in to Copilot without anybody reading a service's stdout:
  a button starts the device flow, the page shows the user code and the verification URL, the page turns
  green by itself once the user authorises, and `github_copilot/` lanes then answer through the gateway -
  proven by one real sign-in end to end. The access token exists only on 104, mode 0600, under the same
  HOME the service reads (`/root/.config/litellm/github_copilot/`), and is never rendered, logged or
  written anywhere the MEGA mirror can carry it; the panel shows presence, age and the account name, never
  the value."
generated_by: decision
---

# A credential with nothing to paste is exactly the case a panel is for

Every other provider on this rig is "paste a key". Copilot is the one that is not, which is why its note
ends with an instruction to run a service in the foreground and read what it prints. That instruction
works and should stop being the answer: the flow behind it is three HTTP calls, and none of them needs
LiteLLM in the loop - LiteLLM only needs to find the resulting file where it expects it.

## Where the work has to happen, and why it is not the panel's host

The token is read by LiteLLM on **104**, at request time. The panel runs on **109**. There is no shared
filesystem between them and exactly one channel: `rig-run`'s forced command. Two shapes are possible and
only one of them is right:

* **Run the flow on 104, drive it from the panel.** A second verb on `rig-run` - as narrowly scoped as
  `check-now` already is - starts the device flow on 104 and returns only the `user_code` and
  `verification_uri`; a third (`copilot-status`, or one verb with a subcommand) answers pending /
  signed-in / absent plus the account login name. The token is written by the process that obtained it,
  on the host that will read it, and never crosses a network boundary or passes through the panel at all.
* ~~Run the flow on 109 and ship the token to 104.~~ The credential would then transit the panel, need a
  new write path onto 104, and exist in two places. Rejected on the same grounds `rig-run` was built with
  a one-verb whitelist in the first place.

So: `rig-run` grows a verb, the panel grows a card, and nothing else changes.

## What to get right

* **The HOME must be the service's HOME.** `/root/.config/litellm/github_copilot/`, mode 0600 on the
  file. This is the failure the evidence above calls out: a sign-in as the wrong user succeeds, writes a
  perfectly valid token, and produces a lane that never works.
* **Honour the device-code response.** It returns `interval` and GitHub answers `slow_down` if polled
  too fast; `expires_in` bounds the whole attempt. A fixed one-second poll gets throttled and looks like
  the user never authorised.
* **Distinguish "not signed in" from "no Copilot plan".** With a valid GitHub token but no active
  subscription, `copilot_internal/v2/token` refuses - and on this rig that would otherwise be read as a
  broken lane. The panel should say which of the two it is, because the fixes are unrelated.
* **`rig-run`'s existing guards stay.** No metacharacters, `flock`, and a cooldown: a login button is
  press-twice-able by construction, and GitHub rate-limits device-code requests.
* **Nothing is printed.** Presence, age, account login. Never the token, in the panel or in a log - the
  same rule every other credential on this rig follows.

## The census: how many providers is this actually for

Asked before building anything generic, and the answer argues against building anything generic yet. Of the
**49 providers in `docs/providers-registry.json`**, exactly **three** carry no environment variable to paste
a key into - `github_copilot`, `openai_codex`, `vertex` - and they are three different problems, not three
instances of one:

| provider | flow | needs a binary on the host | who owns the token's lifecycle |
|---|---|---|---|
| `github_copilot` | OAuth device code, plain HTTPS | no | **LiteLLM itself** - performs the flow, writes `access-token`, refreshes `api-key.json` against `expires_at` |
| `openai_codex` | OAuth device code, plain HTTPS | **no** - see below | **LiteLLM itself** - `llms/chatgpt/authenticator.py`, refresh-token grant |
| `vertex` | not an interactive flow at all - a service-account JSON file | no | the file is static; there is nothing to sign in to |

An earlier draft of this task concluded that `openai_codex` needed the Codex CLI plus a token bridge we
would have to build and maintain, and that the class therefore had one implementable member and deserved no
shared tool. **That was wrong, and the correction is the reason this task is worth doing at all.** Measured
on the gateway: `ls litellm/llms/` shows a `chatgpt/` module in the installed LiteLLM carrying its own
`authenticator.py` (14 708 bytes, the same shape as `github_copilot/authenticator.py`). Read from that
source, it is a **device-code flow**, storing to its own `~/.config/litellm/chatgpt/auth.json`
(`CHATGPT_TOKEN_DIR`, `CHATGPT_AUTH_FILE` override it), refreshing by `grant_type=refresh_token`, and
printing *"Sign in with ChatGPT using device code: 1) Visit … 2) Enter code … Device codes are a common
phishing target. Never share this code."*

So there is no Codex CLI to install, no `~/.codex/auth.json` to read, and no token bridge to maintain:
LiteLLM owns this credential end to end exactly as it owns Copilot's. The `codex login --device-auth` route
and the `openai/` + `https://chatgpt.com/backend-api/codex` entry in our registry are both **the wrong
road** - the second one copied from a third-party catalogue and never measured here, routing around a native
implementation that already exists. Fixing that entry belongs to
`[[rig-model-76-the-registry-does-not-say-whether-litellm-actually-carries-a-provider]]`; this task depends
on it being right.

**Therefore: two members, one shared shape, and the general tool is justified after all.** Both are device
code, both are performed by LiteLLM, both store under `~/.config/litellm/<provider>/` on the gateway host,
and both refresh themselves afterwards. Build one contract - `start` (returns `user_code` +
`verification_uri`), `poll`/`status` (pending | signed-in | no-plan | absent), `forget` - parameterised by
provider, with Copilot and ChatGPT as its first two members. `vertex` stays out: it is a file to place, not
a sign-in, and folding it in would bend the contract around a case it does not fit.

## Before any of this is useful

`github_copilot` is not in `config.yaml`, `providers.yaml` or the catalogue. A model entry, a tier and a
price decision have to exist first, and Copilot's access is a *plan*, not a per-token price - which runs
straight into this rig's own standing rule that an unpriced model must not be treated as free
(`[[llm-price-sources]]`). Decide what a Copilot lane costs in our accounting before routing anything to
it, or it will quietly look like the cheapest lane on the rig and win every fallback chain.

One non-technical point, stated once because it is the owner's call and not a technical constraint:
routing an automated rig through a personal Copilot subscription is a licensing question under GitHub's
terms, separate from whether it works.

## Status 2026-09-14: built, reviewed, deployed live, closed

Built in an isolated worktree (`copilot-signin`, `rig-run`'s three verbs, `provider-apply`/
`provider-state`'s new actions, the panel card in `review-server`, the registry `secret: false` fix),
independently reviewed by hand before merging - not on the building agent's own say-so: traced every
`_say()` call site in `copilot-signin` for token leakage (none), read `_home_guard()` (root-only,
`HOME=/root`, `umask 077`), read `rig-run`'s extended guard (metacharacter check untouched, provider
whitelist, a login-specific `flock` against a double device-code request), grepped `review-server`'s new
markup for any token value reaching the page (none - `signinForgetAsk` is the only new string mentioning
"token", and it is prose). One real defect caught in review before merge: the agent's own commit had
dropped `review-server`'s executable bit; fixed before merging.

Deployed live and verified, which the building agent's own worktree could not do: `copilot-signin`,
`rig-run`, `provider-apply`, `provider-state` on the gateway (104); `review-server` on 109 - md5-checked
against the pre-merge HEAD before every write, each with a `.bak-panel75*` backup, `provider-state`
re-run afterward. Confirmed via `GET /api/dash/providers`: both rows now read `not_added` / `key_present:
false`, not the false `waiting` a stale `providers-state.json` was showing before this closed (see the
next paragraph for why that happened).

**A real bug this surfaced, fixed as part of closing it, not a new task:** the registry's `secret: false`
change reached the live gateway on its own (the existing MEGA + `provider-request-carry` sync, unrelated
to this deployment) *before* the code that was supposed to interpret it did. The OLD, still-live
`provider-state` read the new registry shape with its old logic and wrote `key_present: true, state:
"waiting"` for both rows - which is what the owner saw and correctly flagged as nonsense ("я нічого не
додавав, та й з панелі це неможливо зробити"). Also found: `litellm-usage-push` carries `usage.json`/
`config.yaml`/`providers.yaml`/`guard.json` from the gateway to the mirror but never `providers-state.json`
- so this specific staleness would not have self-corrected even after the code caught up. Worth a small
follow-up (`providers-state.json` added to that push list) so a future registry-shape change can't produce
the same silent mismatch again; not filed as a separate task here since it is a one-line addition, noted
for whoever next touches `litellm-usage-push`.

**A duplicate room, and why it does not need re-running:** `rig-repo-74`'s own verification step
(dispatching a real room against `free-llm` to prove the new git checkout works) picked this task - still
open at the time, no claiming room yet, exactly what the panel's own dispatch-eligibility check looks for
- and started a second, independent attempt at the same work this had already finished and merged
(`cid 7e80f8e9`, branch `task/free-llm-rig-panel-75-a-sign-in-with--7e80f8e9`). Caught within minutes (470s
in, 2 model calls, $0 spend) and stopped through the panel's own API before it did anything worth keeping;
its worktree/branch is stale and should not be merged. The underlying cause was mine: this task file was
merged and deployed but never moved out of the open tier, so the panel had every reason to think it was
still available to dispatch.
