---
id: rig-model-2026-09-23-two-local-litellm-fixes-block-the-next-upgrade
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Measured 2026-09-23 by `rig-update litellm --dry-run` on the hypervisor (read-only). On LXC 104, two
    files of the installed litellm 1.99.0 differ from the sha256 their wheel's RECORD gives:
    `litellm/proxy/db/prisma_client.py` (rig/.prisma-write-engine-attribute-fix.py, `_write_engine` through the
    public `_engine` setter) and `litellm/types/router.py` (rig/.router-rate-limit-errors-drop-their-own-name.py,
    a `.message` on RouterRateLimitError)."
  - "`uv tool install --force` builds a fresh environment, so any upgrade silently drops both fixes.
    rig-update therefore refuses (`a real run would REFUSE: ... 2 locally patched file(s)`) until it is run
    with `--drop-local-patches`."
  - "The first fix is the one that stopped 8 full restarts in 126 minutes on 2026-09-14
    (`'Prisma' object has no attribute '_Prisma__engine'`). The same line appeared on the throwaway
    gateway built for rig-update's proof, which ran an unpatched 1.99.0: `LiteLLM Prisma Client Exception
    connect(): 'Prisma' object has no attribute '_Prisma__engine'`."
  - "Both bugs are still in 1.102.1. Read from the package installed on that throwaway after its
    upgrade: `litellm/proxy/db/prisma_client.py:244  prisma_client._Prisma__engine = engine`, and
    `class RouterRateLimitError*` in `litellm/types/router.py` still sets no `.message`. So an upgrade to
    1.102.1 has to re-apply both fixes right after the install."
acceptance: "For each of the two files, a written answer, backed by the file itself, to: does litellm 1.102.1
  (or whatever version is next) still contain the bug? Read it from the installed package on a throwaway,
  e.g. `rig-update --gateway-ct <throwaway> litellm <v>`. Each fix that is still needed has a patch script
  that applies cleanly to the new version and is run right after the upgrade. The owner then runs
  `rig-update litellm <v> --drop-local-patches` on 104 when rooms are idle."
generated_by: measurement
proposed_on: 2026-09-23
---

# Two local LiteLLM fixes block the next upgrade

This is the reason `rig-update litellm` on the gateway stops today. The refusal is deliberate: the
alternative is an upgrade that is verified green and then brings the 2026-09-14 crash loop back an hour
later, the first time the Prisma engine dies.

## Result, 2026-09-24: the path is clear

Both fixes are now one post-install script, `devtools-stacks/litellm/litellm-local-fixes`, installed on
the hypervisor as `/usr/local/lib/rig-update/litellm-local-fixes` by `rig/.rig-update.py`. `rig-update`
now accepts `--post-install` as the answer to its local-patch refusal (before, only
`--drop-local-patches` got past it). The two one-off scripts it replaces
(`rig/.prisma-write-engine-attribute-fix.py`, `rig/.router-rate-limit-errors-drop-their-own-name.py`)
stay as the record of the first install.

**What each hand patch is**, diffed against the pristine litellm 1.99.0 wheel from PyPI: 104's
`prisma_client.py` differs in one line (`prisma_client._Prisma__engine = engine` ->
`prisma_client._engine = engine` in `PrismaWrapper._write_engine`), `types/router.py` in seven added lines
(`self.message = _message` plus comments, in both `RouterRateLimitErrorBasic` and `RouterRateLimitError`).
The `.bak-*` files on 104 have the wheel's md5 (80bcc1f0..., ba124fd1...). The new script applied to that
wheel gives 104's live files byte for byte (01905feb..., e8cf6313...).

**Upstream, read 2026-09-23** (the 1.102.1 wheel, and `main` at 5db8543):

* Prisma: still present in both. Reported as BerriAI/litellm#39114 (open), with the same one-line fix in
  PR #39117 (open, not merged; #39116 was closed). The root cause is on litellm's side: it declares
  `prisma>=0.11.0,<1.0` but only tests 0.11.0, and the mangled `__engine` slot is gone from 0.13 on. The
  gateway gets 0.15.0 because the `--with prisma` in uv's receipt is unpinned. 0.11.0's generated client
  has the same public `_engine` setter, so the fix is right for both.
* Router: still present in both. No issue or PR sets `.message` on either class. PR #40958 (open) only
  re-bases both onto a new `RouterNoDeploymentsAvailableError(ValueError)` with `status_code = 429`;
  #40995 (merged on main) rewrote `RouterRateLimitError`'s message as a multi-line `Final`. The script's
  anchor is the `super().__init__(_message)` line, so it still applies to main (checked offline).

**Proven on a throwaway** (CT 191, Debian 13, 2 cores / 2 GB, onboot 0). Setup: install.sh
`--unattended --with-db` over litellm 1.99.0, installed exactly as 104's uv receipt. Its database was
replaced with a schema-only `pg_dump --no-owner --no-privileges` of 104: 80 tables, no ledger, no rows.
The config had mock deployments only and no provider key. The container was destroyed afterwards.
Hypervisor memory `full avg10` stayed between 0.00 and 0.13 throughout.

| step | result |
|---|---|
| 1.99.0 unpatched | `--check` rc 1, both "apply". Boot prints `connect(): 'Prisma' object has no attribute '_Prisma__engine'`; `kill -9` of the query engine gives `Prisma DB reconnect failed ... '_Prisma__engine'`. Router chain ra -> rb (rpm 1 each, pre-call checks on), third call: `RouterRateLimitErrorBasic`, no `.message`, the error does not name the chain |
| apply on 1.99.0 | rc 0; md5 80bcc1f0 -> 01905feb and ba124fd1 -> e8cf6313 (= 104 live); mode 644 kept; `.bak-litellm-local-fixes` written |
| reapply | rc 0, `already` for both, md5 unchanged |
| 1.99.0 patched | no `_Prisma__engine` line at boot; after `kill -9` of the engine the reconnect succeeds; the error now reads `... Received Model Group=ra / Available Model Group Fallbacks=['rb']` |
| `rig-update --gateway-ct 191 litellm 1.102.1 --dry-run` (no `--post-install`) | rc 3, "a real run would REFUSE: ... 2 locally patched file(s)" |
| `rig-update --gateway-ct 191 --no-notify litellm 1.102.1 --idle gateway --post-install litellm-local-fixes` | baselined 152 of 157 (1143 s), backup, installed 1.102.1, **post-install rc 0: prisma_write_engine=applied, router_message=applied**, migrate deploy 19 applied, ready as 1.102.1 after 18 s (db connected), verified (key written and deleted through Prisma, completion on `lane`, no new llm-verify FAIL); 1203 s in all |
| 1.102.1 after | md5 0eeebb20 / 491c61f5, identical to the script applied offline to the 1.102.1 wheel; no `_Prisma__engine` line from the new process; `--check` rc 0 and reapply rc 0, `already` for both; engine `kill -9`: same proxy PID, 0 restarts, readiness + db 30/30 over 90 s, a key written and deleted afterwards; the router chain names its hops; `lane` answers |

The throwaway ran this branch's rig-update with its log, state and lock paths pointed at a scratch
directory, so the hypervisor's own `/var/log/rig-update.log` and `history.tsv` have no throwaway entry.

**Not proven:**

* The live outage itself (8 restarts in 126 minutes on 104) was not reproduced. On an idle throwaway the
  unpatched reconnect error did not take the proxy down within 90 s, so what is shown is only that the
  failing line is there before the fix and gone after it.
* The rollback path with `--post-install` was not run. The only change there is a warning when a
  rollback reinstalls from PyPI and so loses the fixes; see
  `rig-host-2026-09-24-a-rollback-from-pypi-drops-the-local-litellm-fixes.md`.
* llm-verify on the throwaway failed 13 aliases both before and after. The config had only mock
  deployments: `lane`, `ra` and `rb` were the only aliases that existed.

**What the owner runs**, on serv1 as root, when rooms are idle. The hypervisor first needs this branch's
`rig-update` and the script (both are installed by hand today, see `rig-host-2026-09-23-rig-update-
reaches-the-hypervisor-by-hand.md`):

1. Copy `devtools-stacks/host-scripts/{rig-update,rig-update-status.service,rig-update-status.timer}`,
   `devtools-stacks/litellm/litellm-local-fixes` and `rig/.rig-update.py` into one directory.
2. Run `python3 .rig-update.py --src <dir>`. A dry-run on serv1 on 2026-09-24 checked all four files and
   would install `rig-update` and `/usr/local/lib/rig-update/litellm-local-fixes`.
3. Then:

       rig-update litellm 1.102.1 --dry-run --post-install /usr/local/lib/rig-update/litellm-local-fixes
       rig-update litellm 1.102.1 --post-install /usr/local/lib/rig-update/litellm-local-fixes

## Upstream issue text for the router bug (for the owner to file; not filed)

> **[Bug]: `RouterRateLimitError` / `RouterRateLimitErrorBasic` have no `.message`, so fallback context is never attached**
>
> In `litellm/types/router.py`, both classes subclass `ValueError` and call `super().__init__(_message)`,
> but neither sets `self.message`. `Router.async_function_with_fallbacks_common_utils` only appends
> fallback context when `hasattr(original_exception, "message") and litellm.expose_router_debug_in_errors`.
> That covers both of its appends: "No fallback model group found for lookup_groups=..." and ". Received
> Model Group=... Available Model Group Fallbacks=... Error doing the fallback: ...".
>
> So a hop can be rejected by the router's own rpm pre-call check (`_pre_call_checks` ->
> `RouterRateLimitErrorBasic`) or by the cooldown/no-deployment path (`RouterRateLimitError`). When that
> happens, the error that reaches the caller only says "No deployments available for selected model." It
> does not say which model group failed or which fallbacks were tried. Provider errors
> (`litellm.RateLimitError`, `APIError`, ...) set `.message`, so they do get the context.
>
> Reproduce (1.102.1, and main at 5db8543):
> ```python
> import asyncio
> from litellm import Router
> dep = lambda n: {"model_name": n, "litellm_params": {"model": "openai/mock-" + n, "api_key": "x", "mock_response": n, "rpm": 1}}
> r = Router(model_list=[dep("ra"), dep("rb")], fallbacks=[{"ra": ["rb"]}], enable_pre_call_checks=True, num_retries=0)
> async def main():
>     for _ in range(3):
>         try:
>             await r.acompletion(model="ra", messages=[{"role": "user", "content": "x"}])
>         except Exception as e:
>             print(type(e).__name__, hasattr(e, "message"), getattr(e, "message", str(e)))
>         await asyncio.sleep(1.5)
> asyncio.run(main())
> ```
> The third call prints `RouterRateLimitErrorBasic False No deployments available for selected model.`
> With `self.message = _message` before `super().__init__(_message)` in both `__init__`s it prints
> `RouterRateLimitErrorBasic True No deployments available for selected model.. Received Model Group=ra\nAvailable Model Group Fallbacks=['rb']\nError doing the fallback: No deployments available for selected model.`
>
> Fix: set `self.message = _message` in both `__init__`s. `str(e)` does not change. The assignment could
> also live in the new `RouterNoDeploymentsAvailableError` base from #40958.

## Closed 2026-10-13 (triage): done

Evidence: litellm-local-fixes exists; aa381228 (archive: «fix: the two local LiteLLM fixes survive an upgrade»); task Result 2026-09-24
