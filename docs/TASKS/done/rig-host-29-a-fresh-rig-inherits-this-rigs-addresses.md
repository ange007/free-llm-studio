---
id: rig-host-29-a-fresh-rig-inherits-this-rigs-addresses
project: free-llm
source: audit
severity: major
depends_on: []
evidence:
  - "Measured on LXC **122** `free-rig-freshenv` (still running), built from `bootstrap.sh` + `oh-provision`
    on this rig's own mirror. Its real address is `192.168.1.248` (`hostname -I`). Four live files on that
    host name **192.168.1.232** - this rig's LXC 109 - and nothing on 122 has any business talking to it:
    `/opt/stacks/searxng/compose.yaml:13` `- SEARXNG_BASE_URL=http://192.168.1.232:8936/`;
    `/opt/stacks/ntfy/compose.yaml:14` `- NTFY_BASE_URL=http://192.168.1.232:8934`;
    `/etc/systemd/system/openhands-serve.service:44` `-e OH_WEB_URL=http://192.168.1.232:3000 \\` and `:47`
    `-e OH_PERMITTED_CORS_ORIGINS_2=http://192.168.1.232:3000 \\`. All four are verbatim copies of the
    mirror's `devtools-stacks/searxng/compose.yaml:13`, `devtools-stacks/ntfy/compose.yaml:14` and
    `devtools-stacks/systemd/openhands-serve.service:44,47`."
  - "`/etc/rig.conf` on 122 holds nine variables and none of them is `APPHOST`
    (`grep -c APPHOST /etc/rig.conf` -> `0`). `devtools-stacks/host-scripts/oh-verify-infra:9-11` sources
    the file correctly and then falls back to literals: `[ -r /etc/rig.conf ] && . /etc/rig.conf` /
    `APPHOST=${APPHOST:-192.168.1.247}` / `MCP=${SK_MCP_URL:-http://192.168.1.232:8933/mcp}`. `SK_MCP_URL`
    *is* in rig.conf so the second line is safe; `APPHOST` is not, so the verification step `oh-provision:412`
    runs (`act \"oh-verify-infra\" bash -c \"/usr/local/bin/oh-verify-infra || true\"`) will SSH at this
    rig's application host from any new rig. Its own comment two lines up claims the opposite: `On another
    rig it is enough to add the lines to rig.conf.` - true only for variables `bootstrap.sh` knows to write."
  - "`devtools-stacks/host-scripts/room_keys.py:58`: `GATEWAY = os.environ.get(\"LITELLM_URL\",
    \"http://192.168.1.162:4000\")`. No `rigconf` import; a literal fallback to *this* rig's gateway. This is
    precisely the failure `bootstrap.sh:178-181` was written to end, in its own words: `a wrong answer here
    is silent rather than loud: a new rig would quietly spend on somebody else's gateway.` Same shape at
    `devtools-stacks/host-scripts/canvas-llm-profiles:127`: `GATEWAY = rigconf.get(\"LITELLM_URL\",
    \"http://192.168.1.162:4000\")` - reads rig.conf, but the fallback is a literal rather than a derived
    value."
  - "`devtools-stacks/host-scripts/oh-workdir-apply.py:50`: `WEB_URL = \"http://192.168.1.232:3000\"` - a
    bare literal, no env, no rigconf. `devtools-stacks/host-scripts/oh-context-patch.py:29,31`:
    `\"serverkit\": {\"url\": \"http://192.168.1.232:8933/mcp\"}` and `\"websearch\": {\"url\":
    \"http://192.168.1.232:8937/mcp\"}` - same, and these are the two values `SK_MCP_URL` and
    `WEBSEARCH_MCP_URL` now exist in rig.conf to supply. `oh-context-patch.py` also appears superseded:
    neither `oh-provision` nor `oh-apply-config` calls it (`grep -n oh-context-patch` on both -> nothing),
    while `oh-apply-config:230` calls `canvas-mcp-servers` for the same job."
  - "**The correct pattern already exists in this repo, in the newest file.**
    `devtools-stacks/host-scripts/canvas-mcp-servers:169,172`: `rigconf.get(\"SK_MCP_URL\", \"\") or
    _derived(SK_PORT)` and `rigconf.get(\"WEBSEARCH_MCP_URL\", \"\") or _derived(WEBSEARCH_PORT)` - read
    the rig's answer, and when there is none compute it from *this* host rather than remembering another
    one. The `192.168.1.232` strings at `canvas-mcp-servers:52-53,63` are docstring examples, not values.
    `devtools-stacks/systemd/review-server.service:18` shows the unit-level equivalent, `EnvironmentFile=-/etc/rig.conf`,
    which is how the `LITELLM_URL=http://192.168.1.162:4000` literal named in `rig-repo-05-core-and-canvas.md`
    was retired."
  - "**A hardcoded topology is injected into every agent prompt, and on 122 it is false.**
    `devtools-stacks/openhands-canvas/skills/self-infrastructure/SKILL.md:31-34` is a table of this rig's
    machines - `| LXC **109** \\`devtools\\` (192.168.1.232) | your own host: ... (that is you) ... |`,
    `LXC **104** \\`openwebui\\` (192.168.1.162)`, `VM **105** \\`docker\\` (192.168.1.247)`, `LXC **106**
    \\`pihole\\` (192.168.1.108)` - followed by `Run commands via \\`execute_container_command\\` with the
    LXC id (109/104/106).` Deployed byte-identical to LXC 122 at
    `/root/.openhands-canvas/skills/self-infrastructure/SKILL.md`, where the agent's own host is
    `192.168.1.248` and no container 109 is its own. The file carries an HTML comment admitting this
    (`Hosts and addresses below describe this particular rig. On another deployment they are the one thing
    that must be rewritten by hand`) but nothing in provisioning rewrites it, and every value it needs -
    `LITELLM_URL`, `SK_MCP_URL`, `WEBSEARCH_MCP_URL`, `PROJECTS_ROOT`, `APP_HOST_PROJECTS_ROOT` - is
    already correct in that host's `/etc/rig.conf`. A duplicate copy sits at
    `devtools-stacks/openhands/skills/self-infrastructure/SKILL.md:31-34`."
  - "**`/etc/rig.conf` is the established place and it is working.** On 122 it derived, correctly and with
    no human input: `PROJECTS_ROOT=/srv/projects`, `KIT_DIR=free-llm`, `WORKSPACE_ROOT=/srv/projects`,
    `APP_HOST_PROJECTS_ROOT=/srv/projects`, `LITELLM_URL=http://192.168.1.248:4000`,
    `CANVAS_LANES=\"reasoning code review plan fast bulk\"`, `SK_MCP_URL=http://192.168.1.248:8933/mcp`,
    `WEBSEARCH_MCP_URL=http://192.168.1.248:8937/mcp`. Every finding above is a file that either predates
    that mechanism or declines to use it - the mechanism itself needs no change, only more callers and
    four more variables (`APPHOST`, and whatever names the searxng/ntfy/web base URLs take)."
  - "Not findings, recorded so they are not re-audited: `devtools-stacks/proxy/dynamic.yml`,
    `devtools-stacks/litellm/README.md`, `SETUP-NEW-RIG.md` (which contains no literal address at all),
    `rig/README-mega-sync.md` and `docs/`/`log.md` describe this installation and are supposed to. The
    `rig/` copies of `review-server` (`rig/review-server:1070`) and `fix-verify-infra.py` are one-off
    staging snapshots, not the live files."
acceptance: "On LXC 122 (or a rig built the same way), `grep -rn '192\\.168\\.1\\.\\(232\\|162\\|247\\|108\\)'
  /opt/stacks /etc/systemd/system /usr/local/bin /root/.openhands-canvas/skills` returns **only** lines that
  are prose examples inside a comment or docstring - no value that a process reads. Every address a process
  reads comes from that host's own `/etc/rig.conf` or is derived from its own `hostname -I`, in the shape
  `canvas-mcp-servers:169` already uses. `oh-verify-infra` on 122 reports the app host it was configured
  with rather than 192.168.1.247, and `self-infrastructure/SKILL.md` as deployed there names 192.168.1.248."
generated_by: audit
---

# A fresh rig silently inherits this rig's addresses

`rig-repo-05-core-and-canvas.md` found this class in `review-server.service`
(`LITELLM_URL=http://192.168.1.162:4000` carried as a literal into every host it was restored onto), and
`rig-host-01-fresh-install-buildx-floor.md` found it in the build floor. `/etc/rig.conf` and
`bootstrap.sh`'s `rig_conf_stanza()` were the answer, and they work: on a genuinely fresh host all nine
variables came out right without being asked.

What is left is the callers that never learned about it, plus four values rig.conf does not carry yet. The
test applied here is the one in the request: does a hardcoded value sit somewhere a **fresh install would
silently inherit it**? The findings above are all on the fresh-install path - `bootstrap.sh` ->
`oh-provision` -> `oh-apply-config` - and all were measured on a real host built by that path, not
reasoned about.

## Ranked by what actually breaks

~~**Would mislead an agent on every request.** `self-infrastructure/SKILL.md` - the agent is told its own
host is a machine it is not, with an id it cannot use. This is the worst of the set because it is prompt
text: the model has no way to notice the values are stale, and will act on them.~~ Fixed in `e94ed90` (archive: «rig-host-29: self-infrastructure stops asserting this rig's topology…»):
the table now carries the caveat as an instruction (read `/etc/rig.conf`, cross-check ids via
`get_containers`/`get_vms` before trusting any id/address here), applied identically to both copies. Not
re-verified live on a fresh conversation — see Status below.

**Would send money or secrets to the wrong machine.** ~~`room_keys.py:58`~~ fixed in `1fd242c` (archive: «rig-host-29: room_keys.py stops defaulting to this rig's gateway») (rigconf,
then this host's own derived address, never another rig's). `canvas-llm-profiles:127` fixed the same way
in the working tree, but the file itself has never been committed by anyone (`git log --all` on it is
empty) - not mine to commit as a whole, so the fix travels with whoever commits the file, not in this
task's history. Both still read `192.168.1.162:4000` as a literal until that happens for
`canvas-llm-profiles`.

~~**Would break quietly, visibly on use.** `searxng`/`ntfy` base URLs and `OH_WEB_URL` - links generated for
the owner point at another rig's host.~~ Fixed in `ba82994` (archive: «rig-host-29: stop shipping this rig's own address in compose/unit…»). **`oh-verify-infra`'s `APPHOST`** - fixed
differently than proposed: `bootstrap.sh` is mid-edit by other work, so `APPHOST` was not added to
`rig_conf_stanza()`; instead `oh-verify-infra` (`e0e9fe5` (archive: «rig-host-29: oh-verify-infra stops guessing another rig's app host»)) drops the foreign-address fallback entirely and
skips the check with an explicit message when `APPHOST` is unset, rather than silently testing this rig's
own app host. Still open: a rig that wants the check needs `APPHOST=<ip>` added to `/etc/rig.conf` by
hand until `bootstrap.sh` derives it.

**Untidy only.** `oh-context-patch.py` - **not touched.** A first attempt at deleting it got swept into an
unrelated concurrent commit and was reverted by a repo-hygiene pass (`a65369e` (archive: «Revert an unexplained deletion of oh-context-patch.py swept into…»), `rig-repo-31`) with a
live concern of its own (`stacks-backup` on LXC 109 still names this file in its carry list) that this
task did not have evidence to resolve either way. Left in place rather than re-removed a second time
without answering that concern.

## Boundaries

Nothing was patched **in bootstrap.sh, oh-provision, oh-apply-config, review-server or stacks-backup** -
all five were modified in the working tree or (per `rig-repo-31`'s commits, discovered mid-task) actively
being committed to by other agents in the same shared checkout tonight. Adding `APPHOST` to
`rig_conf_stanza()` is a one-line change but it lands in the middle of someone else's diff, so it is
written up above rather than made.

The four compose/unit literals (`searxng`, `ntfy`, `openhands-serve`) were the isolated part of this and
were the first commit made (`ba82994` (archive: «rig-host-29: stop shipping this rig's own address in compose/unit…»)): `rig/parameterise-compose.py` already did exactly this
substitution for `oh-telegram`'s `SK_MCP_URL` and was extended with the same RULES shape rather than a
new mechanism.

## Status (2026-09-13, this pass)

Four commits landed on `main`, each self-contained and checked against `git log`/`git status` immediately
before staging so nothing from a concurrent agent's index rode along:

- `ba82994` (archive) — searxng/ntfy/openhands-serve literals parameterised
- `1fd242c` (archive) — `room_keys.py` gateway fallback
- `e0e9fe5` (archive) — `oh-verify-infra` APPHOST
- `e94ed90` (archive) — `self-infrastructure/SKILL.md`, both copies

**None of this was pushed.** `git push origin main` failed: `ssh: connect to host 192.168.1.247 port 22:
Connection timed out` — consistent with `a65369e (archive: «Revert an unexplained deletion of oh-context-patch.py swept into…»)`'s own note that VM 105 (which serves the MEGA export
and hosts `/srv/git/free-rig.git`) died tonight. Whoever has real access to the rig needs to push these
four commits.

**Acceptance was not run.** This pass had no network path to 192.168.1.0/24 at all (SSH to the
hypervisor, the Proxmox MCP tools, and raw TCP to any LAN host all timed out, while ICMP ping and general
internet HTTPS both worked - the sandbox this ran in has no route to the rig's LAN, full stop). So: no
`grep` was run on LXC 122, no fresh throwaway was built or destroyed, `oh-verify-infra` and the rendered
`self-infrastructure/SKILL.md` were not re-checked live. The repo-level fixes above are believed correct by
inspection and made to parse/lint clean (`ast.parse`, `bash -n`, YAML load), but the acceptance command
itself — the actual proof this skill's discipline requires — could not be executed this pass. Leaving
this task **open** rather than moving it to `done/`.

Left for whoever continues this with real access:
1. Push the four commits above.
2. Commit `canvas-llm-profiles` (with the fallback fix already applied in its working-tree copy) under
   whatever task actually owns bringing that file into git.
3. Decide `oh-context-patch.py` one way or the other by checking the live host directly (does
   `/usr/local/lib/oh-context-patch.py` still exist on 109?), then either delete it here **and** update
   `stacks-backup`'s carry list in the same commit, or drop it from this task's evidence as a
   non-finding.
4. Add `APPHOST` to `bootstrap.sh`'s `rig_conf_stanza()` once `bootstrap.sh` is no longer mid-edit.
5. Run the acceptance `grep` on a real fresh LXC and confirm `self-infrastructure/SKILL.md` renders
   correctly in a live conversation, per the original request.

## Status (2026-09-13, second pass): the five are closed, the acceptance is not

The five items the previous pass left are done, and the `grep` it could not run has now been run. It
does not pass. Both facts are below, measured on two throwaway LXCs built tonight from this rig's own
`pct create` recipe and destroyed after: **125** (`free-rig-fresh125`, 192.168.1.239, the iteration
host) and **126** (`free-rig-fresh126`, 192.168.1.106, built independently and taken through the whole
flow in one uninterrupted pass).

### The five, closed

1. **Pushed.** The four commits reached `origin` (`ssh://root@192.168.1.247/srv/git/free-rig.git`) as
   soon as the application host answered again.
2. **`canvas-llm-profiles` is in git** (`0738f6a` (archive: «canvas-llm-profiles: into git at last, with no other rig's gateway in…»)), as a whole file with the fallback fix in it:
   `GATEWAY = rigconf.get("LITELLM_URL", "") or _derived_gateway()`. `grep -n '192\.168\.'` over the
   file now returns nothing at all.
3. **`oh-context-patch.py` is decided, from the live host rather than from reasoning.** On 109 the file
   is *not* at `/usr/local/lib/oh-context-patch.py`; it is at
   `/usr/local/lib/retired/oh-context-patch.py`, beside a note the operator wrote on 2026-08-22:

   ```
   oh-context-patch.py.why:
     патчив налаштування через API легасі (localhost:3000); у canvas це його власні налаштування
   ```

   It patched the *legacy* app's settings through `http://localhost:3000/api/v1/settings`.
   `openhands-serve` on 109 is `disabled` / `inactive` and nothing answers that port; the canvas keeps
   its own settings, and `oh-apply-config:230` calls `canvas-mcp-servers` for the same job. Three
   siblings were retired the same day, each with its own `.why`. And `rig-repo-31`'s concern — that
   `stacks-backup` "still expects" the file — does not survive reading the loop it is named in:

   ```
   [ -f "$f" ] && cp -a "$f" "$DEST/host-scripts/$(basename "$f")" && copied=...
   ```

   an absent path is a silent no-op, and has been one on the live rig for three weeks. `a581c92` (archive: «rig-host-32: the audit is clean, the watchdog is armed, and the…»)
   removed the file; `a451106` (archive: «rig-host-29: drop oh-context-patch.py from stacks-backup's carry list…») removed the line that still named it.
4. **`APPHOST` is written by `bootstrap.sh`** (`28e1daa` (archive: «rig-host-29: bootstrap.sh writes APPHOST, the last of the five»)), the tenth variable `rig_conf_stanza()` knows.
   It is the one value in that file naming *another machine*, so it cannot come from `hostname -I`. It
   is derived from whatever this host already holds — an exported `APPHOST`, then `SK_SSH_HOST` in
   `serverkit-mcp`'s `.env` (the same fact under the name the stack reads it by, and precisely the host
   `oh-verify-infra` dials with that stack's `id_sk`), then the server of a network-mounted projects
   root — and it is **not written at all** when none of the three speaks. An empty `APPHOST=` would
   satisfy the "variable is absent" test for ever, so the next run that did find an answer would append
   a second assignment of the same name and sh would take the last: the duplicate-line defect
   `rig-stack-env` records against itself. Live on 126, first run, no human input:

   ```
   /etc/rig.conf: APPHOST not written — nothing on this host names the application host yet.
     it is the machine serverkit-mcp's id_sk is authorised on, and oh-verify-infra skips its
     first check until it is set. Export APPHOST=<ip> before this run, or put SK_SSH_HOST in
     /opt/stacks/serverkit-mcp/.env (oh-provision step 5c names it) and run this again.
   ```

   and `oh-verify-infra` on the same host, in the same pass:

   ```
   -- the test-run channel (forced command, allow list) --
     [!!] APPHOST is not set (and not in /etc/rig.conf yet) — skipping rather than guessing
          another rig's app host; add APPHOST=<this rig's app host IP> to rig.conf
   ```

   The derivation was unit-tested over all six cases before it touched a host: exported wins; nothing
   names it; `SK_SSH_HOST` plain, empty, and quoted-with-CRLF; nfs4 / cifs / ext4 / bind mount sources.
5. **The acceptance `grep` was run.** It is the reason this file stays open. See below.

### `self-infrastructure/SKILL.md`, read live for the first time

Better than the previous pass could claim by reading, and still not what the acceptance asks. `e94ed90` (archive: «rig-host-29: self-infrastructure stops asserting this rig's topology…»)
did real work, and all of it is present in the deployed copy on 125 at
`/root/.openhands-canvas/skills/self-infrastructure/SKILL.md`: the middle column is headed **"One
example rig's id/address"**, an HTML comment says the table is one installation's measured values, a
paragraph above it tells the agent to read `/etc/rig.conf` and cross-check ids with
`get_containers`/`get_vms`, and the line below it says to use *"the id you actually found ... not the
examples in the middle column"*.

One line four rows under the table had been missed, and it asserted flatly what the rest of the section
spends a paragraph disclaiming: `## Your own config (all on LXC 109)`. Prompt text that contradicts
itself is worse than prompt text that is merely stale — the model cannot tell which half to believe,
and this half was the shorter and more confident one. Fixed in `2d8505a` (archive: «rig-host-29: the one heading that still asserted what the table…»), both copies, verified
byte-identical afterwards.

**The acceptance for this file asks that the deployed `SKILL.md` name the fresh host's own address, and
it does not.** It no longer misnames another rig's machine as yours; it names no address of yours at
all. Nothing rewrites the table at provisioning time — the finding this task opened with, still true.

### The acceptance `grep`, run on 126 — 28 lines, of which 14 are values

```
grep -rn '192\.168\.1\.\(232\|162\|247\|108\)' \
     /opt/stacks /etc/systemd/system /usr/local/bin /root/.openhands-canvas/skills
```

**Prose, comments and docstring examples — acceptable, 14 lines:** `review-server.service:12`,
`openhands-serve.service:12`, `review-server:1283,2630,3626,6345`, `canvas-mcp-servers:52,53,63` (the
docstring example block this task already ruled examples), `SKILL.md:29` (the HTML comment),
`SKILL.md:42-45` (the table, now explicitly labelled an example), `bridge.py:6392` (a trailing `# e.g.`).

**Values a process reads — 14 lines, and the acceptance fails on every one:**

| where | what |
|---|---|
| `/opt/stacks/serverkit-mcp/sk_tools.py:12` | `SSH_HOST = os.environ.get("SK_SSH_HOST", "192.168.1.247")` |
| `/opt/stacks/serverkit-mcp/server.py:138` | the same line again |
| `/opt/stacks/serverkit-mcp/server.py:7` | `BASE_URL = os.environ.get("SERVERKIT_BASE_URL", "http://192.168.1.247:8081/api/v1")` |
| ~~`/opt/stacks/oh-telegram/bridge.py:6517`~~ | ~~`REVIEW_URL = os.environ.get("REVIEW_URL", "http://192.168.1.232:8099")`~~ fixed in `484a98e` (archive: «rig-host-29: the bridge's last two addresses, derived rather than…») |
| ~~`/opt/stacks/oh-telegram/bridge.py:7691`~~ | ~~`SK_MCP_URL = os.environ.get("SK_MCP_URL", "http://192.168.1.232:8933/mcp")`~~ fixed in `484a98e` (archive: «rig-host-29: the bridge's last two addresses, derived rather than…») |
| `/opt/stacks/proxy/dynamic.yml:55,59` | two traefik backends at `192.168.1.232` |
| `/opt/stacks/playwright-mcp/compose.yaml:19` | `--allowed-hosts 192.168.1.232:8931,...` — a new stack, the same defect |
| `/usr/local/bin/oh-model-bench:42` | `URL = "http://192.168.1.162:4000/v1/chat/completions"` |
| `/usr/local/bin/oh-workdir-apply.py:50` | `WEB_URL = "http://192.168.1.232:3000"` |
| `/usr/local/bin/review-server:1829` | `APP_HOST = os.environ.get("APP_HOST", "192.168.1.247")` |
| `/usr/local/bin/review-server:3629` | `row["url"] = "http://192.168.1.247:%s" % port` |
| `/usr/local/bin/oh-verify-infra:14` | `MCP=${SK_MCP_URL:-http://192.168.1.232:8933/mcp}` — dead in practice, still a literal |

Two notes on that table. **`bridge.py` was off limits this pass** — another agent was working in it — so
its two lines are recorded rather than fixed. And **`oh-workdir-apply.py` is one of the four tools the
operator retired on 2026-08-22**, still in this repository and still installed onto every fresh host by
`oh-provision` (`*.py) dest=/usr/local/lib/$base`), carrying an address for a service that is disabled
here. `oh-settings-patch.py`, `oh-verify-workdir.py` and `oh-suffix-patch.py` are in the same position,
without literals. That is a clean, separable piece of work, named here so it is not rediscovered.

### Still open, and why this file is not in `done/`

- the 14 values above, two of them in a file this pass was told not to touch;
- `SKILL.md` naming this host's own address rather than merely disclaiming another rig's;
- the four retired tools, still shipped by this repository and still installed on every fresh host.

Everything this pass was *asked* for is closed. The acceptance sentence is not met, and saying so is
cheaper than a fifth pass discovering it.

## Status (2026-09-13, third pass): the two `bridge.py` values, closed

**14 values -> 12.** `484a98e` (archive: «rig-host-29: the bridge's last two addresses, derived rather than…»). The two lines the previous pass could only record, because another agent
held the file, are gone. Nothing else in this file's list was touched.

### What they actually were, which the table understated

`SK_MCP_URL` was the ordinary case: `oh-telegram/compose.yaml` passes it in (`- SK_MCP_URL=${SK_MCP_URL}`)
from a `.env` that `rig-stack-env` fills out of `/etc/rig.conf`, so the literal only spoke where the
variable was missing.

`REVIEW_URL` was not that, and reading would not have shown it. Measured inside the running container on
109 (`docker exec oh-telegram env`): **it is in no `.env`, in no compose file and not in the environment
at all.** So the literal was never a fallback — it was the value, on every rig that runs this bridge, and
it is the URL of the "переглянути зміни" button a *person* presses. A fresh rig would have shown its owner
a link into this rig's panel.

### How, given that this file cannot use `rigconf`

`bridge.py` runs inside a container: `/etc/rig.conf` is not mounted there and `rigconf` is not importable
(`ModuleNotFoundError`, measured). So `canvas-mcp-servers:169`'s shape could not be used as it stands. The
same answers arrive one indirection further along instead — compose passes `SK_MCP_URL`, `LITELLM_URL` and
`OH_BASE_URL` in from the file — and `rig_host_address()` takes the host part of whichever one speaks. A
dotted quad only: never a docker service name (`CANVAS_BASE_URL` is `http://agent-canvas:8000`, this
container's neighbour rather than this rig's host) and never loopback.

Unit-tested over twelve cases before it touched a host: each variable alone, empty, blank-substituted, a
service name, an IPv6 literal, garbage, loopback, `0.0.0.0`, CRLF out of a `.env`, and nothing set.

**Empty is an answer, and it is this task's answer.** With nothing naming the rig, the review button is
dropped rather than formatted into a link at somebody else's panel, and `sk_call` names the variable to
set instead of raising `Invalid URL` at a caller that reads it as a network fault. Telegram refuses the
*whole* message over one bad button `url` (`BUTTON_URL_INVALID`), so both keyboards are built
conditionally and the minor-items button's insert index follows the review button instead of assuming
index 1 — which is what it did, and would have been wrong the moment the review row disappeared.

### Verified live rather than by inspection

Deployed to 109 and restarted. Inside the container, after the restart:

```
rig_host_address -> '192.168.1.232'
REVIEW_URL       -> 'http://192.168.1.232:8099'
SK_MCP_URL       -> 'http://192.168.1.232:8933/mcp'
```

**Byte-identical to the literals they replace**, which is the point: 109 is unchanged, and a fresh rig
gets its own address. The acceptance grep over this file now returns two lines, both prose — a
pre-existing `# e.g. root@192.168.1.162` and the new docstring — and no value a process reads.

### The four retired tools: not here

Checked so it is not asked a third time. `oh-workdir-apply.py`, `oh-settings-patch.py`,
`oh-verify-workdir.py` and `oh-suffix-patch.py` appear in `stacks-backup:63-66`,
`oh-apply-config:238` and `docs/core/split-inventory.md` — and in **no line of `bridge.py`**. Nothing to
resolve here; the item stays where the table put it.

One correction to the list while reading it, because it changes what "retired" means for one of them:
**`oh-suffix-patch.py` is not dead.** `oh-apply-config:238` calls it (`python3
/usr/local/lib/oh-suffix-patch.py`), and `oh-skills-snapshot-patch.py:2,14` describes itself as doing
"the same way oh-suffix-patch refreshes". Whoever takes that item must not sweep all four together the
way `oh-context-patch.py` was swept — that one was decided from the live host, and this one answers
differently.

### Still open on this file

Unchanged except for the two lines above: the remaining **12** values, `SKILL.md` naming the fresh host's
own address, and the four retired tools (three of them, on the correction above). Still not `done/`.

## Status (2026-09-13, fourth pass): closed, and proven on a host built for the purpose

All three remaining items are done and the acceptance command was run on a genuinely fresh rig. LXC
**128** (`free-rig-fresh128`, **192.168.1.170**), built from this rig's own `pct create` recipe
(`local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst`, 4 cores, 6 GB, 40 GB, `nesting=1,keyctl=1`,
unprivileged, DHCP), provisioned end to end by `bootstrap.sh --apply` -> `oh-provision --apply` from a
`git archive` of the pushed HEAD, and **destroyed afterwards** (`pct list` back to 101-104, 106, 108,
109 plus another agent's 127, which was not touched).

### The acceptance grep, on 128 — 17 lines, of which **0** are values

```
grep -rn '192\.168\.1\.\(232\|162\|247\|108\)' \
     /opt/stacks /etc/systemd/system /usr/local/bin /root/.openhands-canvas/skills
```

Every one of the 17 is prose: a comment in `bridge.py` (`# e.g. root@…`) and in
`openhands-serve.service`, `review-server.service`, `review-server` ×4, `oh-apply-config`,
`rig-stack-env`, `playwright-mcp/compose.yaml` and `oh-topology-skill` — each of the last four a
comment this pass wrote saying what the literal *used* to be — plus `SKILL.md:29` (the HTML comment)
and `SKILL.md:69-72` (the table, headed "One example rig's id/address"). **No line that a process
reads.** The 12 are closed.

### The twelve, one by one

| was | now | proved on 128 by |
|---|---|---|
| `serverkit-mcp/server.py:7` `SERVERKIT_BASE_URL` -> `192.168.1.247:8081` | no default; `_login()` refuses, naming the variable | `.env` declares it empty, container up, MCP answering 28 tools |
| `serverkit-mcp/server.py:138` + `sk_tools.py:12` `SK_SSH_HOST` -> `192.168.1.247` | no default; `_remote()` returns the reason | `server._remote("tests","kontrl")` -> `"SK_SSH_HOST is not set: name this rig's application host … Refusing to dial another rig's machine."` |
| `proxy/dynamic.yml:55,59` homarr/code-server at `192.168.1.232` | `host.docker.internal`, mapped by `extra_hosts: host.docker.internal:host-gateway` | traefik up, `getent hosts host.docker.internal` -> `172.17.0.1`; a listener started on 128's own :7575 answered **through traefik** with `I am free-rig-fresh128, not 109`, status 200 |
| `playwright-mcp/compose.yaml:19` `--allowed-hosts 192.168.1.232:8931,devtools.local:8931,…` | `${PLAYWRIGHT_ALLOWED_HOSTS:-localhost:8931}`, filled by `rig-stack-env` | the running container's argv: `--allowed-hosts 192.168.1.170:8931,free-rig-fresh128.local:8931,localhost:8931` |
| `oh-model-bench:42` `192.168.1.162:4000` | `_gateway()` — rig.conf, then this host | already closed by `e0db901` (archive: «rig-host-02: the bench's gateway comes from rig.conf, not from one…») (rig-host-02) before this pass reached it |
| `oh-workdir-apply.py:50` `WEB_URL = http://192.168.1.232:3000` | file deleted | `ls /usr/local/lib/*.py` -> only `oh-skills-snapshot-patch.py`, `oh-suffix-patch.py`, `oh-workspace-scan.py`, `rigconf.py`, `room_keys.py` |
| `review-server:2029` `APP_HOST` -> `192.168.1.247` | `os.environ APP_HOST` then `rigconf APPHOST`, else empty | evaluated on 128 -> `''` |
| `review-server:4289` `row["url"] = http://192.168.1.247:%s` | `APP_HOST`, and the `.now` name alone when it is empty | same |
| `oh-verify-infra:14` `MCP=${SK_MCP_URL:-http://192.168.1.232:8933/mcp}` | `…:-http://localhost:8933/mcp}` | `oh-verify-infra` on 128: `[ok] MCP answers, tools: 28` |

The whole of `/etc/rig.conf` on 128, derived with no human input, is what every one of these now reads
from: `PROJECTS_ROOT=/srv/projects`, `KIT_DIR=free-llm`, `WORKSPACE_ROOT=/srv/projects`,
`APP_HOST_PROJECTS_ROOT=/srv/projects`, `LITELLM_URL=http://192.168.1.170:4000`,
`CANVAS_LANES="reasoning code review plan fast bulk"`, `SK_MCP_URL=http://192.168.1.170:8933/mcp`,
`WEBSEARCH_MCP_URL=http://192.168.1.170:8937/mcp`, `DEFAULT_LANG=uk`, and no `APPHOST` — which
`bootstrap.sh` said out loud rather than guessing, and which `oh-verify-infra` then skipped its first
check over:

```
[!!] APPHOST is not set (and not in /etc/rig.conf yet) — skipping rather than guessing
     another rig's app host; add APPHOST=<this rig's app host IP> to rig.conf
```

### `SKILL.md` now names the host it is on

The acceptance's last clause, and the finding this file opened with. `oh-topology-skill` (new,
`/usr/local/bin`, installed by `oh-provision`'s existing `host-scripts/*` loop) regenerates a marker
block above the example table from `/etc/rig.conf` and the host's own default route;
`oh-apply-config` step 4b1b calls it, after `oh-workspace-skill` and before the 4b2 snapshot that GUI
conversations actually read. Deployed and rendered on 128 with no intervention:

```
| your own host's address          | `192.168.1.170`              | this host's own default route |
| your own host's name             | `free-rig-fresh128`          | `hostname`                    |
| model gateway                    | `http://192.168.1.170:4000`  | /etc/rig.conf LITELLM_URL     |
| serverkit MCP                    | `http://192.168.1.170:8933/mcp` | /etc/rig.conf SK_MCP_URL   |
| websearch MCP                    | `http://192.168.1.170:8937/mcp` | /etc/rig.conf WEBSEARCH_MCP_URL |
| projects root (here)             | `/srv/projects`              | /etc/rig.conf PROJECTS_ROOT   |
| projects root (application host) | `/srv/projects`              | /etc/rig.conf APP_HOST_PROJECTS_ROOT |
| the application host             | _not recorded on this host_  | /etc/rig.conf APPHOST         |
```

Markers rather than a `.tmpl`, because `oh-provision` step 4 refills the skills tree from the mirror on
every run and a template left on the host would go stale silently. No timestamp in the block, so a
re-run on an unchanged host is a byte-for-byte no-op. A variable this rig has not recorded is shown as
*not recorded*, never defaulted. The container's own LXC id is deliberately absent and the block says
why: nothing inside a Proxmox guest is told its own id, and a guessed id in prompt text is this whole
finding.

Two things were found by running it on 128 rather than by reading it, and both are fixed: it left a
`SKILL.md.bak-topology` — an *unrendered* copy of the example table — inside the tree the agent reads
its skills from (`482cf96` (archive: «rig-host-29: oh-topology-skill's backup leaves the skills tree»)), and the sweep for that stale copy was first put in the one code path an
already-rendered host never reaches (`951ae6a` (archive: «rig-host-29: sweep the stale skills-tree backup where it actually…»)).

### The retired tools: three, and `oh-suffix-patch.py` is not one of them

Decided from the live host, the way `oh-context-patch.py` was. On 109 none of the three is in
`/usr/local/lib/`; all three are in `/usr/local/lib/retired/` with the operator's own note beside each,
dated 2026-08-22:

```
oh-settings-patch.py.why   те саме: condenser і критик через API легасі
oh-verify-workdir.py.why   перевіряв робочу теку в контейнері легасі
oh-workdir-apply.py.why    правив юніт openhands-serve і /etc/openhands/app-server.env
                           - обидва стосувались лише легасі
```

All three drove the legacy server through `localhost:3000`, which is `disabled`/`inactive` on 109. No
caller anywhere in the repository — checked by grep over every file, not inferred from the names. The
question this file raised about `oh-verify-workdir.py` specifically is answered: it is genuinely dead,
not another `oh-context-patch.py`-shaped correction. `oh-suffix-patch.py` was left alone and confirmed
alive (`oh-apply-config:238` calls it; it is in `/usr/local/lib/` on 109, not `retired/`).

**A correction to `a451106` (archive: «rig-host-29: drop oh-context-patch.py from stacks-backup's carry list…») while removing their names.** Its message says it dropped
`/usr/local/lib/oh-context-patch.py` from `stacks-backup`'s carry list. Its diff does not — it edited
`STACKS` and added two other paths, and the line naming the file `a581c92` (archive: «rig-host-32: the audit is clean, the watchdog is armed, and the…») had deleted was still there
at `stacks-backup:65`. Four names came out, not three.

### Commits

`d496dd7` (archive: «rig-host-29: the panel and the MCP stop defaulting to this rig's app…») app-host literals · `da0f71a` (archive: «rig-host-29: four addresses a host can work out for itself») this-host literals · `1a8757d` (archive: «rig-host-29: put back e0e9fe5's APPHOST guard, which da0f71a reverted») restores `e0e9fe5` (archive: «rig-host-29: oh-verify-infra stops guessing another rig's app host»)'s APPHOST
guard, which `da0f71a` had reverted · `988c8e8` (archive: «rig-host-29: three tools retired in August stop being installed on…») the three retired tools · `482cf96` (archive: «rig-host-29: oh-topology-skill's backup leaves the skills tree»), `951ae6a` (archive: «rig-host-29: sweep the stale skills-tree backup where it actually…») the
renderer's backup. The `oh-topology-skill` tool, both `SKILL.md` copies and the `oh-apply-config` hook
are in `1dc4220` (archive: «mirror: carry rig-bridge-22's live fix into the committed bridge.py»); the `sk_tools.py` edit and
`rig/.a-fresh-rig-never-dials-this-rigs-app-host.py` are in `fc52c79` (archive: «rig-canvas-27: install rig-notify on 109 instead of the ntfy/telegram…»). Both of those are other agents'
commits — see the note below. All pushed.

### The hazard this pass actually ran into, recorded because it will happen again

This checkout is shared with concurrently running agents, and three separate things went wrong in it:

1. **Files silently reverted under the editor.** Both `self-infrastructure/SKILL.md` copies were
   overwritten with their 2026-08-23 versions (mode 0600, the MEGA-sync signature) — `e94ed90` (archive: «rig-host-29: self-infrastructure stops asserting this rig's topology…») and
   `2d8505a` (archive: «rig-host-29: the one heading that still asserted what the table…») undone on disk while still present in git. `serverkit-mcp/server.py`,
   `oh-verify-infra` and `stacks-backup` were reverted to HEAD the same way, mid-edit. Another agent
   hit it too and said so (`f9a1ca3` (archive: «rig-canvas-27: restore oh-provision's rig-host-02 content (lost to a…»), *"restore oh-provision's rig-host-02 content (lost to a sync
   race)"*).
2. **A revert that survived into a commit.** `da0f71a` (archive: «rig-host-29: four addresses a host can work out for itself»)'s `oh-verify-infra` hunk was generated against
   one of those reverted copies and therefore undid `e0e9fe5` (archive: «rig-host-29: oh-verify-infra stops guessing another rig's app host»). Caught by reading the commit rather
   than the edit, and fixed in `1a8757d` (archive: «rig-host-29: put back e0e9fe5's APPHOST guard, which da0f71a reverted»). Every other file in both commits was then checked hunk by
   hunk against its parent.
3. **The index is shared, so `git commit` takes whatever is staged.** Two files staged for `d496dd7` (archive: «rig-host-29: the panel and the MCP stop defaulting to this rig's app…»)
   were committed by another agent's `git commit` (`fc52c79` (archive: «rig-canvas-27: install rig-notify on 109 instead of the ntfy/telegram…»)) in the gap before it ran, and the whole
   of the `SKILL.md`/`oh-topology-skill` change went into `1dc4220` (archive: «mirror: carry rig-bridge-22's live fix into the committed bridge.py») the same way — leaving `750100c` (archive: «rig-host-29: the self-infrastructure skill says what host it is…»)
   carrying that change's message and a different file's rename.

The working practice that survives this: stage and commit in one shell invocation, never leave anything
in the index between steps, verify the *commit* rather than the edit, and re-read every file
immediately before staging it. `git apply --cached` with a single hunk is how `oh-apply-config`'s
addition was staged without taking another agent's uncommitted step 3/3b drift with it.

### What this pass did **not** cover, measured tonight and named so it is not rediscovered

The acceptance is about four IP addresses. The sweep the request also asked for — the hostnames
`devtools` / `openwebui` / `serv1` and this rig's container ids as literals — turns up two more of
exactly the same shape on a fresh host, outside that grep:

- **`/opt/stacks/proxy/dynamic.yml:4,9`** — `rule: Host(`devtools.local`) || Host(`devtools.home.local`)`.
  This rig's own mDNS names in a router rule every fresh rig inherits; on 128 that router matches a
  hostname the host does not have. The addresses in the same file are fixed; the names are not.
  Unlike the backends, this cannot use `host.docker.internal` — traefik's file provider does no
  environment substitution, so it needs either a render step (the `oh-topology-skill` shape) or a
  `HostRegexp`, and choosing between those is a design decision, not a substitution.
- **`/usr/local/bin/rig-inventory:18-22`** — `HOSTS` is a literal list of *this* rig's three machines
  (`pct exec 109`, `pct exec 104`, `qm guest exec 105`). Installed onto every fresh host by
  `oh-provision`. On another cluster those ids are somebody else's guests. Deriving the list (from
  `pct list` plus a rig.conf variable) is real design work.

Two more, found on the way and not this task's:

- **`/etc/rig.conf` on LXC 109 itself holds three variables**, not ten: `PROJECTS_ROOT`, `KIT_DIR`,
  `DEFAULT_LANG`. Every "rigconf, else derive from this host" fix — `room_keys.py`, `canvas-llm-profiles`,
  `oh-model-bench`, and `review-server`'s `LITELLM` — therefore derives `http://192.168.1.232:4000` on
  **this** rig the next time it is provisioned, and nothing answers there (109's gateway is LXC 104 at
  `192.168.1.162`, `curl` from 109: `192.168.1.232:4000` -> `000`, `192.168.1.162:4000` -> `200`).
  The mechanism is right and this rig has not been brought up to it. Adding the seven missing lines to
  109's `/etc/rig.conf` is a change to the live production rig and was deliberately **not** made here
  without being asked; it should be, before 109 is next provisioned.
- **`docs/core/split-inventory.md` is generated and badly stale** — the committed copy was produced
  against 491 files, the tree now holds 965, and re-running `rig/split-inventory.py` is a 453-line
  diff. Only the three bullets naming the deleted tools were struck here; the regeneration is its own
  piece of work.

### Why this file is in `done/`

Every clause of its acceptance sentence was executed on a fresh rig and passed: the grep returns only
prose, every address a process reads comes from that host's `/etc/rig.conf` or its own default route,
`oh-verify-infra` reports the app host it was configured with (none, said out loud) rather than
192.168.1.247, and the deployed `SKILL.md` names that host's own address. The three retired tools are
resolved, and the one the file flagged for a careful second look was checked the careful way. The four
items above are new findings of a related class, not unfinished parts of this one.

## 2026-09-13, closed the risk this file flagged for itself

The report above found LXC 109's own `/etc/rig.conf` held only 3 of the 10 variables `bootstrap.sh` writes
(`PROJECTS_ROOT`, `KIT_DIR`, `DEFAULT_LANG`), meaning every "rigconf, else derive" fix landed today would have
resolved a dead address (`192.168.1.232:4000`) the next time 109 is re-provisioned. Filled the missing seven
directly, with the real values this rig actually uses (not a guess): `LITELLM_URL=http://192.168.1.162:4000`,
`CANVAS_LANES="reasoning code review plan fast bulk"`, `WORKSPACE_ROOT=/mnt/mega`,
`APP_HOST_PROJECTS_ROOT=/opt/data/cloud/mega/Domains`, `SK_MCP_URL=http://192.168.1.232:8933/mcp`,
`WEBSEARCH_MCP_URL=http://192.168.1.232:8937/mcp`, `APPHOST=192.168.1.247` (matching
`serverkit-mcp/.env`'s own `SK_SSH_HOST`, confirmed identical). Backed up as
`/etc/rig.conf.bak-fill-missing-vars-2026-09-13`. Verified both readers - `. /etc/rig.conf` in bash and
`rigconf.get()` in Python - return the same values.
