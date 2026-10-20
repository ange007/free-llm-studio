---
id: rig-host-02-a-fresh-host-writes-its-own-env
project: free-llm
source: owner-request
severity: major
depends_on: [rig-host-01-fresh-install-buildx-floor]
evidence:
  - "Five gaps named in `rig-repo-05-core-and-canvas.md` as the reason `free-rig` still does not install on
    top (findings 3, 5, 7, 8 and the 2026-09-11 pass's finding 2) were reproduced on a throwaway LXC built
    the same way `rig-host-01` built 120 and 121 - `pct create` from
    `local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst`, 4 cores, 6 GB, 40 GB, `nesting=1,keyctl=1`,
    unprivileged, DHCP - and fixed in the provisioning scripts rather than on the host."
  - "LXC 122 (`free-rig-freshenv`, 192.168.1.248), the iteration host: core installed from `free-llm-core`
    alone (`install.sh --unattended --with-db`, gateway `/health/readiness 200`), rig on top through
    `bootstrap.sh --apply --root /srv/projects` then `oh-provision --apply`. Afterwards, measured on the
    host: all four stack `.env` files present at mode 600 with every variable the compose files substitute;
    `rg` (ripgrep 14.1.1) and `gen-image` (0755) runnable from *inside* the canvas container and
    `/workspace/.git` a directory rather than an invented one; `/root/.openhands-canvas` `700 10001:10001`
    with the container's own `id` reporting `uid=10001(openhands)`; `review-server.service` carrying no
    gateway literal at all and the panel process's real environment (`/proc/<pid>/environ`) holding
    `LITELLM_URL=http://192.168.1.248:4000`, `PROJECTS_ROOT=/srv/projects`, `KIT_DIR=free-llm` - every one
    of them out of `/etc/rig.conf` through `EnvironmentFile=-/etc/rig.conf`."
  - "The panel's own dispatch route, never once exercised on a fresh host across the 110/111/112/113 passes,
    answers on 122: `POST /api/dash/task {\"action\":\"dispatch\",\"task\":\"rig-smoke-01-say-hello\",\"project\":\"rig-smoke\"}`
    -> `HTTP 200 in 1.75s`, `{\"ok\": true, \"cid\": \"b2165828-...\", \"workdir\":
    \"/workspace/.worktrees/b2165828-.../rig-smoke\", \"worktree\": true}`, the branch renamed to this rig's
    own `task/rig-smoke-rig-smoke-01-say-hello-b2165828`, and the panel's `/api/dash/rooms` reporting the
    room `running` with 66 events and 644 456 prompt tokens. `keyed` is empty and says why - `no management
    key at /var/lib/review-server/room-keys-token` - which is the per-rig key that by design does not travel."
  - "LXC 123 (`free-rig-freshenv2`, 192.168.1.224), built independently of 122 and never hand-fixed: the
    first-ever run of the new steps on a host nobody had touched. Step 4b installed ripgrep and copied it,
    created `/root/oh-workspace/no-git`, created `/srv/projects/.worktrees`, wrote the canvas gitconfig and
    set the state directory's owner; step 5c wrote 20 variables across four `.env` files including
    `LITELLM_KEY written (25 chars)` - minted on that host by the core's own `workstation-key`, never
    printed; step 5d created `rig-smoke` with one commit and one open task."
  - "The same run on 123 exposed one gap this task did not set out to fix and then fixed: four of the eight
    stacks failed on the *first* pass with `network proxy_default declared as external, but could not be
    found` (and `searxng_default` for the fourth). That is finding 6, invisible on a live rig because the
    networks are already there. `ORDER` now leads with `proxy searxng agent-canvas`."
  - "Two further gaps of the same shape as the LLM profiles and the MCP servers were found by following the
    panel dispatch through to a working room, and are now written by `oh-provision`: the canvas's
    `gitconfig` (`GIT_CONFIG_GLOBAL`, `agent-canvas/compose.yaml:32`), which exists on the live rig dated
    2026-08-22 and in no repository, no mirror and no installer - without it a room gets `fatal: detected
    dubious ownership in repository at '/workspace/<project>'` and silently falls back to no worktree; and
    `$WORKSPACE_ROOT/.worktrees`, which the canvas creates a tree per room inside and cannot make itself -
    `PermissionError: [Errno 13] Permission denied: '/workspace/.worktrees'`, reported to the operator as a
    bare `HTTP Error 500`."
  - "Also measured and fixed on the way: nothing ever enabled `review-server.service`, so a freshly
    provisioned host answered `disabled`/`inactive` and `/dash` answered nothing at all - the plainest
    reason four passes proved the canvas end of the dispatch path and never the panel's own route. And the
    mirror's 0600/uid-1000 modes (finding 4) were still killing `searxng` with
    `SearxSettingsException: [Errno 13] Permission denied: '/etc/searxng/settings.yml'` on a host
    provisioned tonight."
acceptance: "a fresh Debian 13 host, given only the two repositories and one provider key, reaches eight of
  eight stacks up and a task dispatched from its own panel in a single `bootstrap.sh --apply` ->
  `oh-provision --apply` -> `oh-apply-config` pass, with no `.env` written by hand, no `chown` by hand, no
  mount source created by hand and no gateway address belonging to another rig anywhere on it - proven on a
  second throwaway built from scratch after the fixes, and with a second `oh-provision --apply` on the same
  host changing nothing."
generated_by: owner-request
---

# A fresh host can write its own `.env`, and the panel can finally dispatch on one

`rig-repo-05-core-and-canvas.md` has recorded the same list four times, once per throwaway (110, 111, 112,
113), each time with the note that these were "eleven mechanical fixes" or "five items, all mechanical,
none needing a decision". They stayed on the list because every pass owed a different proof and fixed them
by hand to get there. This pass does only them.

## The five, and what each one actually was

### 1. The `.env` files no mirror can carry (`rig-stack-env`, `oh-provision` step 5c)

`stacks-backup` refuses `.env|.env.*` by name on purpose - *"key material never leaves the host it belongs
to"* - so the mirror holds zero of them, and `oh-provision`'s own closing note ("it cannot obtain the
Telegram token or an LLM key **if they are not in the mirror's .env**") describes a case that cannot arise.
There was no route at all. The answer is not to carry them; it is to **write them on the host that needs
them**, from `/etc/rig.conf` and from that host's own facts.

`rig-stack-env` (new, `devtools-stacks/host-scripts/`) does that for four stacks and twenty variables, and
its whole correctness is one rule with two shapes:

* **`fill`** - a fact this host can derive (an address, a path, a mirrored key). Written when the name is
  absent **or** its value is empty, because deriving it again gives the same answer.
* **`declare`** - a secret only the owner can supply (a BotFather token, an account password). The name is
  written once with an empty value, so `docker compose` has the variable and stops warning; after that an
  empty value is left alone, because an operator who deliberately blanked one should not be argued with on
  every provision.

**No value is ever printed.** A secret is reported by name and length, everything else by name and origin.

`WORKSPACE_ROOT` and `APP_HOST_PROJECTS_ROOT` are new in `/etc/rig.conf` and `bootstrap.sh` writes both.
The second is deliberately **not** called `PROJECTS_ROOT` even though that is the name that reaches the
container: `/etc/rig.conf` already has a `PROJECTS_ROOT` meaning "where the projects are *here*", and the
canvas mounts this other one *at itself* (`${PROJECTS_ROOT}:${PROJECTS_ROOT}`) because a git worktree stores
absolute paths. One name for two paths is how a mount ends up pointing at the wrong tree. On a single-host
rig there is only one path, so it defaults to `WORKSPACE_ROOT` and nothing has to be decided.

**The gateway key is the one interesting case.** `LITELLM_KEY` is neither derivable from configuration nor
purely the owner's - it is a key *this rig's own gateway* issues, and `canvas-llm-profiles`,
`review-server:1263` and `oh-model-bench:34` all read it from `/opt/stacks/oh-telegram/.env`. Without it no
LLM profile can be created and therefore no room can run. When the gateway is on this host
(`/etc/litellm/.env` present, which is what the core's `install.sh` leaves), `rig-stack-env` mints one by
calling the **core's own `workstation-key`** - so the model list, the rate and the budget stay the core's
decision and are not restated in the rig - captures the secret and writes it straight into a 0600 file.
When the gateway is elsewhere (the live rig: 104 is the gateway and 109 is this host) nothing here can mint
it, and the tool says exactly that rather than pretending:

```
  [->] no /etc/litellm/.env: the gateway is not on this host, so nothing here can issue a key
  [!!] oh-telegram      LITELLM_KEY          NOT set: issued by this rig's own gateway
       issue one on the gateway host and put it in /opt/stacks/oh-telegram/.env:
         workstation-key --name rig-<hostname>
       until then `canvas-llm-profiles` refuses and no room can run
```

Four variables stay blank by design and are named as the owner's: `OPENROUTER_API_KEY` (`gen-image` is its
only user), `TG_BOT_TOKEN` (BotFather, and two bridges must never poll one bot), `TG_ALLOWED_CHATS` (empty
is the *safe* default - the bridge answers no chat until one is named), and the four `SERVERKIT_*`
(an account on the application host, beside the `id_sk` that by design never travels).

`WEBHOOK_TOKEN` is worth one line because the obvious implementation is wrong: generating a fresh random
token would make the canvas's own webhooks the ones rejected, since `agent-canvas/compose.yaml` sends a
fixed `X-Bridge-Token` in `OH_WEBHOOKS` and `bridge.py:12564` accepts anything when `WEBHOOK_TOKEN` is
empty. It is therefore read *out of the compose file that sends it*, so both halves agree by construction.

### 2. The mount sources nothing ever created (`oh-provision` step 4b)

`agent-canvas/compose.yaml` binds three host paths that no installer makes. Docker's answer to a missing
bind source is to invent it as an empty **directory**, so the container gets a directory where it expected a
file: `/usr/local/bin/rg` and `/usr/local/bin/gen-image` become unrunnable, and `/workspace/.git` - whose
entire job is to stop `git` walking up out of a conversation's working directory and answering about the
projects root instead of the project - stops doing it.

`rg` is 6.6 MB of compiled binary and is deliberately **not** put in the mirror: `stacks-backup` collects
text, and a vendored executable is a thing to keep patched for ever. It comes from the distribution
instead, and is *copied* rather than linked, because the bind mount resolves on the host and a symlink into
`/usr/bin` would dangle inside the container. If ripgrep cannot be installed, a shim that reports its own
absence goes there instead - better than leaving docker to invent a directory at the mount point.

`gen-image` was a one-word fix of a different kind: it is in the mirror at 0755 and arrived on the host at
0644 purely because it fell through `oh-provision` step 4's catch-all `install -m 0644`.

### 3. The canvas state directory's owner (`oh-provision` step 4b)

The image runs as uid 10001 (`openhands`) and the directory is created by root three steps earlier, so a
fresh host meets `sqlite3.OperationalError: unable to open database file` before anything else. The live
rig's is `700 10001:10001`.

The part that reading would not have found: **step 4 refills `skills` and `hooks` from the mirror on every
run**, with the mirror's own 0600/uid-1000 modes, so a conditional `chown` that short-circuits on the top
directory being right leaves the canvas unable to read its skills after a *re*-provision:

```
Failed to load user skills from /home/openhands/.openhands/skills: [Errno 13] Permission denied
```

Those two subtrees are therefore chowned every time; the whole tree is walked only when the top directory
itself is wrong, so a rig with thousands of stored conversations is not walked on every provision.

### 4. `review-server.service`'s hardcoded gateway (the unit, and `review-server` itself)

The unit carried `Environment=LITELLM_URL=http://192.168.1.162:4000` and `Environment=PROJECTS_ROOT=/mnt/mega`
as literals, and `oh-provision` step 5 restores it onto every host it touches - so 112 and 113 were each
given *another* rig's gateway after their own `/etc/rig.conf` already held the right answer, silently. Both
literals are gone, replaced by `EnvironmentFile=-/etc/rig.conf`, which is the same file `canvas-mcp-servers`
and `canvas-llm-profiles` read and needs no new mechanism. The leading `-` means a host without the file
still starts.

`review-server` itself now reads `LITELLM_URL` through `rigconf.get` with the same fallback class those two
tools use, so it is correct when run outside systemd too, and derives `LITELLM_MIRROR` from
`PROJECTS_ROOT` + `KIT_DIR` instead of repeating the whole path.

Verified from the panel process's own environment rather than from the unit file:

```
APP_HOST_PROJECTS_ROOT=/srv/projects   KIT_DIR=free-llm        PROJECTS_ROOT=/srv/projects
CANVAS_LANES=reasoning code review plan fast bulk              WORKSPACE_ROOT=/srv/projects
LITELLM_URL=http://192.168.1.248:4000  SK_MCP_URL=http://192.168.1.248:8933/mcp
```

### 5. The panel's dispatch route, which needed four things rather than one

The question was whether `oh-provision` should create a demo project. It should - but a project alone would
not have been enough, and that is the useful part of this item. `POST /api/dash/task` needed **four** things
a fresh host had none of, and each was found by trying the next one:

1. **a project**: a directory under the projects root with `docs/TASKS/<id>.md`, an unticked `- [ ]` box,
   and a git repository with at least one commit to cut a worktree from. Step 5d makes `rig-smoke` - and
   only where there is genuinely nothing else: if any directory under the workspace already carries
   `docs/TASKS`, this rig has real projects and none of this is our business. That makes the step
   self-limiting on a live rig and a no-op on the second run of a fresh one.
2. **a running panel**: nothing has ever enabled `review-server.service`. A freshly provisioned host
   answered `disabled` / `inactive`, and `/dash` answered nothing at all. This is the plainest reason the
   earlier passes proved the canvas end of the path (`POST /api/conversations` with review-server's own
   body) and never the panel's own route.
3. **a gitconfig for the canvas**: `GIT_CONFIG_GLOBAL` points at `/root/.openhands-canvas/gitconfig`, the
   live rig's copy is dated 2026-08-22, and it is in no repository, no mirror and no installer - the exact
   shape the LLM profiles and the MCP servers were in. Without it the room gets `fatal: detected dubious
   ownership in repository at '/workspace/rig-smoke'` and `could not lock config file .../.git/config`, and
   the canvas quietly hands it the project with no worktree and no branch. The file is now generated from
   `/etc/rig.conf` (the two fixed container paths, plus `APP_HOST_PROJECTS_ROOT` for the worktree paths that
   must resolve identically on both sides), and only when absent.
4. **a worktree root**: `OH_CONVERSATION_WORKTREE_ROOT=/workspace/.worktrees`, which the canvas creates a
   tree per room inside, as uid 10001, into a projects root root owns. The live rig only gets away with
   this because its projects root is an NFS export at mode 757 - the application host's choice, not this
   rig's. One directory owned by the canvas is the same permission without opening the whole tree.

With all four, on 122:

```
POST /api/dash/task {"action":"dispatch","task":"rig-smoke-01-say-hello","project":"rig-smoke"}
{"ok": true, "cid": "b2165828-0de2-4325-b627-fc54182e4c39",
 "workdir": "/workspace/.worktrees/b2165828-0de2-4325-b627-fc54182e4c39/rig-smoke",
 "worktree": true,
 "keyed": "", "keyed_why_not": "no management key at /var/lib/review-server/room-keys-token"}
-- HTTP 200 in 1.746583s

branch in that worktree: task/rig-smoke-rig-smoke-01-say-hello-b2165828
/api/dash/rooms:  b2165828 running rig-smoke-01-say-hello rig-smoke  events 66  dur 1337s
                  prompt_tokens 644456  completion_tokens 6593
```

Before the gitconfig existed the same call returned `200` with `"worktree": false` and a workdir of
`/workspace/rig-smoke`; before the worktree root existed it returned `HTTP 502 {"error": "HTTP Error 500"}`.
Both are quoted here because the difference between them is the whole of item 5.

## Two more, outside the five, fixed because they were in the way

**The mirror's file modes (finding 4).** MEGA leaves every file 0600/uid-1000, `copy_dir`'s `tar | tar`
preserves it, and any container reading its own configuration as a non-root uid dies - `searxng` was still
doing exactly that on a host provisioned tonight. `stack_modes` adds a read bit (and traversal on
directories) to what came out of the mirror, *only* read, never write, and passes over `.env` and key
material by name so the 0600 files this rig generates stay 0600. It runs whether the stack was copied now
or was already there, because every host provisioned before this still carries the old modes and adding a
read bit takes nothing away from a rig that is already right. `searxng` came up the moment it ran.

**Stack ordering (finding 6).** `proxy` and `searxng` own the two networks four other stacks declare
`external:`, and they were ordered after them, so a first install lost `agent-canvas`, `oh-telegram`,
`conversation-mcp` and `websearch-mcp` to `network proxy_default declared as external, but could not be
found` and only recovered on a second run. `ORDER` now leads with `proxy searxng agent-canvas`.

## Patch discipline

`rig/.freshenv.py` carries every edit to an existing file: anchored on the exact text it replaces, a guard
string that exists only *after* the patch (three of the edits are insertions that leave their anchor
intact, so without one a second run would apply them twice - `.llmprofiles.py` learned that the hard way),
`bash -n` or `ast.parse` on the patched text *before* it is written, `os.replace` after `fsync`, and
`.bak-freshenv` kept beside each file. A second run:

```
  bootstrap.sh: already patched ('RIG_WORKSPACE_ROOT' present) - skipped
  devtools-stacks/host-scripts/oh-provision: already patched ('step "4b. the mount sources' present) - skipped
  devtools-stacks/host-scripts/review-server: already patched ('rigconf.get("LITELLM_URL"' present) - skipped
  devtools-stacks/systemd/review-server.service: already patched ('EnvironmentFile=' present) - skipped
```

One defect of my own is worth recording because a test caught it and reading would not have. `rig-stack-env`
originally *appended*, and a variable that is present but **empty** is a `fill` case - so an emptied value
got a second line rather than a replaced one, and the file carried the name twice. `docker compose` takes
the last assignment so the container would have been right, which is exactly what makes it the sort of bug
that survives. It is now an in-place rewrite through a temporary file, and three further runs leave
`oh-telegram/.env` at 13 lines.

## What is proven, and what the hypervisor outage left unproven

Proven on two hosts built from the template and never hand-fixed: items 1-5 above, the mirror modes, and
every quotation in this file. **LXC 123 is the second, independent build** - the `[->] written` lines for
all twenty variables, the minted `LITELLM_KEY`, the ripgrep install, the worktree root, the gitconfig and
`rig-smoke` are all from its *first* run, on a host nothing had touched.

**Not proven, and it must not be read as proven:**

* **the stack-ordering fix.** LXC 124 was built from scratch for exactly this - to show eight of eight
  stacks up in one pass with every fix in place. `serv1` became unreachable mid-run (the NFS hard deadlock,
  three other agents hit it the same night). At the point the log stops, `proxy` and `searxng` had both
  reported `[ok]` *first*, which is the new order taking effect and used to be impossible, but "eight of
  eight on the first run" is a claim this pass did not get to make.
* **`rig-stack-env`'s in-place rewrite.** The version that ran on 122, 123 and 124 appended; the corrected
  one has been exercised only against a fake `/opt/stacks` on the workstation - dry run writes nothing,
  apply writes, second apply is a clean no-op, a deliberately blanked `declare` is left alone, a
  deliberately emptied `fill` is repaired, and the line count is stable over five runs. That is a good test
  and it is not a host.
* **a room finishing its task.** On 122 the room ran for 22 minutes and 66 events in its own worktree on its
  own branch without ticking the box. Whether a free lane finishes a task is `model-guard`'s subject rather
  than provisioning's, but this file does not claim it happened.

- [ ] re-run `bootstrap.sh --apply` -> `oh-provision --apply` -> `oh-apply-config` on one fresh throwaway
      once `serv1` is back, and record eight of eight stacks up in a single pass plus a second
      `oh-provision --apply` that changes nothing.

## The containers, which are an outstanding obligation rather than a footnote

**LXC 122, 123 and 124 were still running when the hypervisor stopped answering and could not be
destroyed.** Every earlier pass in `rig-repo-05` ends with `pct stop && pct destroy`; this one cannot. Each
holds a provider key read from 104, a master key its own `install.sh` generated, and a gateway key
`rig-stack-env` minted on it.

- [ ] destroy 122, 123 and 124 as soon as `serv1` answers, and confirm `pct list` is back to 101-104, 106,
      108, 109.
- [ ] push. This pass's four commits are local only: `origin` is
      `ssh://root@192.168.1.247/srv/git/free-rig.git` and the application host is on the other side of the
      same outage — `ssh: connect to host 192.168.1.247 port 22: Connection timed out`. Nothing here has
      left this working copy, which is exactly the condition the first of those four commits exists to
      stop being dangerous.
- [ ] revoke the three keys aliased `rig-free-rig-freshenv*` if any of them was issued against a gateway
      other than the throwaway's own. (They were not - each host installed its own gateway and minted
      against `127.0.0.1:4000` - so this is a check rather than an expected action.)

## One aside that answers finding 1, which nobody had explained

`rig-repo-05` records, as its first finding, that "not one file in the rig repository is executable - all
843 committed `100644`", and reads it as the rig's own commit rather than a platform artefact. It is a
platform artefact, and the mechanism is worth having written down because it will do this again to the next
file anybody adds.

This working copy is `\\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free-llm`. Over that UNC share the
executable bit does not exist: `chmod +x` from Windows is a no-op, git reads every file as `644`, and
`git update-index --chmod=+x` followed by a commit *of that path* is undone, because git re-reads the
working tree and finds `644` again. The same `chmod +x` run **inside the distribution** sticks, and git
inside the distribution then agrees:

```
win32 (Git Bash, over the UNC share):  M devtools-stacks/host-scripts/rig-stack-env   <- a mode change
                                                                                          that is not real
wsl   (inside Ubuntu-24.04):           100755 b624f677... devtools-stacks/host-scripts/rig-stack-env
                                       (working tree clean)
```

So `rig-stack-env` is committed `100755` and the two views disagree about it for ever. Anyone repairing the
other 843 has to do it from inside the distribution, and `git status` run from Windows will keep offering to
take the bit off again.

## What is still open on the same path, and is not this task's

Named here so the next pass does not rediscover them: the panel's static files
(`/usr/local/share/review-panel`, so `/dash` renders unstyled), the `oh-skills` template
(`01-workspace.md.tmpl`), `room_keys.py`'s placement and the mirror's copy being behind the one that runs,
and `canvas-watch` being in no repository at all. All four are `rig-repo-05`'s list, untouched by this pass.

## Execution log, 2026-09-13 (second pass): the single-pass run, and what it found on the way

The three checkboxes this file ended on are answered. Two throwaway LXCs, built tonight from this rig's
own `pct create` recipe (`local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst`, 4 cores, 6 GB, 40 GB,
`nesting=1,keyctl=1`, unprivileged, DHCP, `mp0 /mnt/pve/mega-domains,mp=/mnt/mega`) and **both destroyed
at the end of it**:

* **125** (`free-rig-fresh125`, 192.168.1.239) — the iteration host.
* **126** (`free-rig-fresh126`, 192.168.1.106) — built independently, never hand-fixed, and taken
  through `install.sh` → `bootstrap.sh` (dry run, then `--apply`) → `oh-provision --apply` →
  `oh-apply-config` → `oh-verify-infra` as **one uninterrupted scripted run**, so that "in a single
  pass" is a fact about the run rather than about the reader's patience.

Both started in the state `rig-host-01` describes, reproduced character for character rather than
re-quoted — `docker-buildx-plugin`'s dpkg unpack refused (`trying to overwrite
'/usr/libexec/docker/cli-plugins/docker-buildx', which is also in package docker-buildx (0.13.1+ds1-3)`),
compose v5.5.1 answering, buildx stuck at 0.13.1 — and `bootstrap.sh` step 0b fixed it on both:
`[!!] buildx is 0.13.1, need >= 0.17.0` → `installed: buildx 0.37.1`.

### The defect the single-pass run existed to find

**`oh-provision` was provisioning two fewer stacks than the mirror carries, and saying nothing.** On
125's first pass seven stacks came up, not eight. `conversation-mcp` never reached `/opt/stacks`, never
came up, and there is no error in 2 667 lines of log — `ls /opt/stacks` simply has seven entries.

`oh-provision:26` reads the set of stacks out of `stacks-backup` so the two cannot drift:

```
KNOWN=$(sed -n 's/^STACKS="\(.*\)"$/\1/p' "$BACKUP" 2>/dev/null)
[ -n "$KNOWN" ] || KNOWN="oh-telegram serverkit-mcp websearch-mcp searxng ntfy agent-canvas proxy"
```

That regex needs the closing quote on the same line. `stacks-backup`'s `STACKS=` has since been wrapped
across two lines to add `playwright-mcp`, so the `sed` matched nothing, `KNOWN` came out empty, and the
fallback took over — a list written before `conversation-mcp` existed. The drift the line exists to
prevent is what it produced, silently, because an empty match and a missing file are the same thing to
`[ -n "$KNOWN" ]`. Fixed in `72cf4c8` (archive: «rig-host-02: oh-provision was provisioning two fewer stacks than the…»): the assignment is parsed by `awk` from `STACKS="` to the next
`"` (unit-tested against one-line, two-line, three-line and absent forms), and the fallback now says
when it was used and names `conversation-mcp`.

This is worth noticing as a class. It is the third time on this path that a value read out of another
file degraded to a stale built-in default without saying so — after `oh-verify-infra`'s `APPHOST` and
`canvas-llm-profiles`'s gateway. A silent fallback to a literal is this rig's recurring defect, not a
coincidence.

### The claim this file owed: **nine of nine stacks up, in one pass, on 126**

```
[ok] proxy up -d --build            [ok] serverkit-mcp up -d --build
[ok] searxng up -d --build          [ok] conversation-mcp up -d --build
[ok] agent-canvas up -d --build     [ok] websearch-mcp up -d --build
[ok] oh-telegram up -d --build      [ok] ntfy up -d --build
                                    [ok] playwright-mcp up -d --build
```

`docker ps` afterwards: `agent-canvas conversation-mcp devtools-proxy ntfy oh-telegram playwright-mcp
searxng serverkit-mcp websearch-mcp` — nine. The acceptance says "eight of eight"; the mirror has
carried `playwright-mcp` since, so it is nine now, and the count in the acceptance should be read as
"all of them" rather than as the number 8.

**Zero occurrences of `network ... declared as external, but could not be found` in that first pass.**
That is the stack-ordering fix (`ORDER` leading with `proxy searxng agent-canvas`) proven, which is what
LXC 124 was built for and never got to say. `proxy` and `searxng` are first in the list above because
they came up first.

### `rig-stack-env`'s in-place rewrite, on a real host at last

Every claim the previous pass could only make against a fake `/opt/stacks` was re-made on 125 against
the real one:

* dry run writes nothing — sha256 over all four `.env` files identical before and after;
* `--apply` twice in a row: the second changes nothing, same sha;
* **an emptied `fill` is repaired in place, not appended** — the defect that was actually fixed:
  `LITELLM_URL` blanked by hand, then `[->] oh-telegram LITELLM_URL written http://192.168.1.239:4000
  (rig.conf LITELLM_URL)`, and the file is **14 lines before and 14 lines after, with exactly one
  `LITELLM_URL=` in it**. The appending version would have left 15 lines and two;
* a deliberately blanked `declare` is left alone: `TG_ALLOWED_CHATS` emptied, then `[ok] oh-telegram
  TG_ALLOWED_CHATS already declared`, still one line, still blank, file length unchanged;
* five consecutive `--apply` runs leave `oh-telegram/.env` at 14 lines;
* no name appears twice in any of the four files;
* all four at mode 600 throughout;
* no secret printed: `LITELLM_KEY` is reported as `already set (25 chars)`, and no key-shaped string
  appears anywhere in the tool's output.

### The panel's own dispatch route, on both hosts

It now needs the panel's token, which is new since the last pass and is a good change:

```
{"ok": false, "error": "this write needs the panel's own token. ..."}  -- HTTP 403
```

With `X-Panel-Token`, on **126**, the independent host, in the same pass as everything above:

```
POST /api/dash/task {"action":"dispatch","task":"rig-smoke-01-say-hello","project":"rig-smoke"}
{"ok": true, "cid": "045d3c88-7ac3-47d8-a75e-e514aa7eb824",
 "workdir": "/workspace/.worktrees/045d3c88-.../rig-smoke", "worktree": true,
 "keyed": "", "keyed_why_not": "no management key at /var/lib/review-server/room-keys-token"}
-- HTTP 200 in 2.73s

branch, read from inside agent-canvas as uid 10001:
  task/rig-smoke-rig-smoke-01-say-hello-045d3c88
  .git -> gitdir: ../../../rig-smoke/.git/worktrees/rig-smoke
```

and the same on 125 (`dcf50727`, `84a696d6`). So the previous pass's one success on 122 is not a fluke:
it reproduces on two more hosts, with the token change in place. `review-server` is `enabled`/`active`
and `/dash` answers `200` on both, from provisioning alone.

### "A second `oh-provision --apply` changing nothing" — met, with one line of noise

Measured properly rather than by eye. Over **235 configuration files** (`/opt/stacks`, `/etc/rig.conf`,
`/usr/local/bin`, `/usr/local/lib`, the canvas's `skills`, `hooks` and `gitconfig`,
`/etc/systemd/system`, excluding caches and databases), two consecutive `--apply` runs leave every file
byte-identical **except two `__pycache__/*.pyc`** — compiled bytecode, not configuration.

Each run does print exactly one write, on every run, for ever:

```
[->] project-selection: list updated, 6 triggers
```

It is not a drift. `oh-provision` step 4 refills `skills` from the mirror on every run by design, and
`oh-apply-config` then re-applies the per-rig trigger list to the copy it just restored. The content it
writes is identical each time — the workspace scan is stable (`free-llm,rig-smoke` over five
consecutive runs) and the line it writes equals the line already there. So the host converges; the log
reports one rewrite of identical bytes. Recorded rather than fixed, because "refill from the mirror,
then re-apply what is per-rig" is the design and not an accident.

### A room finishing its task: **still not proven, and now with a measured reason rather than a shrug**

Three separate things were found, and none of them is provisioning.

1. **A one-provider-key rig has no model that can call a tool.** 126's first dispatch failed in three
   seconds:

   ```
   GroqException: `tool calling` is not supported with this model
   Received Model Group=code ... Available Model Group Fallbacks=['code-fb1']
   Error doing the fallback: ... the same error
   No fallback model group found for original model_group=code-fb1
   ```

   With only `GROQ_API_KEY` present, `model-bootstrap` writes 12 deployments, all Groq, and every lane
   and every `-fb1` behind it resolves to the same provider. The fallback chain cannot help, because a
   chain whose links share a provider is not a fallback — which is `SETUP-NEW-RIG.md`'s own definition.

2. **With more providers the room starts properly and then waits on the gateway.** Four more keys were
   added to 125 and `model-bootstrap --force` re-ran: 18 deployments over `nvidia_nim` and `groq`,
   `code` on a model that claims tools. The room then started for real — its own worktree, its own
   branch, 18 tools and 28 MCP tools loaded, 13 skills triggered — and stalled. The gateway itself does
   not answer that lane: `curl .../v1/chat/completions -d '{"model":"code",...}'` → **HTTP 000 after
   90 s**. At 1 066 s the room had 5 events and no recorded tokens. That is `model-guard`'s subject,
   exactly as this file said, and it is now measured instead of assumed.

3. **A fresh rig throttles every room to about one event per twenty seconds, and this explains the
   previous pass's 22 minutes.** `agent-canvas` posts every event to `http://oh-telegram:8099/hook`
   unconditionally (`OH_WEBHOOKS` in its compose file), but the bridge exits at startup without a
   token —

   ```
   TG_BOT_TOKEN не заданий — місток не може працювати.
   ```

   — and listens on nothing (`/proc/net/tcp` inside `oh-telegram` shows only Docker's own DNS resolver
   on 127.0.0.11). So every event costs four failed attempts at five-second intervals:

   ```
   Failed to post events to webhook http://oh-telegram:8099/hook/events/<cid> after 4 attempts
   ```

   **66 events × 20 s ≈ 22 minutes**, which is precisely the "22 minutes and 66 events" this file
   recorded on 122 and could not explain. Proven by absorbing the webhook on the throwaway — a trivial
   200-returning listener in the bridge's container — after which the retry storm stopped immediately.

   `TG_BOT_TOKEN` is one of the four values this file correctly says the owner must supply, so a fresh
   rig *not* having one is the normal case, not an error. The gap is that the canvas is told to post to
   a listener that will never exist until then. Two fixes are plausible — the bridge serving its webhook
   port even while it waits for a token, or `OH_WEBHOOKS` being written only when a token is present —
   and the first is in `bridge.py`, which this pass was told not to touch. ~~**Left as a decision rather
   than guessed at.**~~ **Decided, and done in `331e4e2` (archive: «rig-host-02: the webhook listens before Telegram, and unconditionally»)** — the first of the two, for reasons below,
   together with a second half this measurement could not see. See the third pass at the end of this
   file.

### The checkboxes this file ended on

- [x] re-run the whole flow on one fresh throwaway and record all the stacks up in a single pass plus a
      second `oh-provision --apply` that changes nothing. Done on 126: nine of nine, zero external-network
      failures, and 235 of 235 configuration files identical across consecutive runs.
- [x] destroy the throwaways. 122, 123 and 124 were already destroyed by the coordinator after the
      outage; **125 and 126 were destroyed at the end of this pass** and `pct list` confirmed back to
      101-104, 106, 108, 109.
- [x] push. Everything from this pass and the last is on `origin`.
- [x] revoke/check the `rig-free-rig-freshenv*` keys — each throwaway installed its own gateway and
      minted against its own address; 125 and 126 did the same and went with the containers.

### Small things this pass measured and did not fix

* `goal-watch.timer` does not exist on a fresh host at all, and `oh-verify-infra` reports it as
  `inactive` rather than as never installed.
* `/usr/local/share/oh-skills/01-workspace.md.tmpl` is still missing — `rig-repo-05`'s finding 10,
  untouched, and it is one of the seven `[!!]` lines a clean fresh host still prints.
* `/usr/local/bin` is not on `PATH` for `pct exec`, so every tool has to be called by full path from
  the hypervisor. Not a rig defect, but it costs ten minutes each time somebody rediscovers it.

## Execution log, 2026-09-13 (third pass): the decision, and a room that finished

Two things this file owed: the webhook decision it deliberately did not guess at, and "a room finishing
its task", which three passes had failed to show. Both are below. Everything here was measured on **109**,
the live rig, not on a throwaway.

### The decision: the bridge listens, and only *processing* waits for a token

`331e4e2` (archive: «rig-host-02: the webhook listens before Telegram, and unconditionally»). Of the two plausible fixes, the first — and not because it is the smaller one.

The webhook is a contract between two containers on one docker network. It carries its own credential,
`WEBHOOK_TOKEN`, which this file's own §1 records is read out of the compose file that sends it precisely
so both halves agree by construction. **Telegram is not a party to it.** Refusing to listen because an
unrelated credential is absent is the defect itself, so the other fix would only move it: it makes one
stack's configuration depend on another stack's secret, needs a re-provision *and* a canvas restart on the
day the owner finally pastes a bot token, and until then leaves the canvas silently not reporting instead
of loudly not delivering. It also does nothing about the second half below.

Widening a timeout was not on the table. This file has now recorded the same class three times in one
night — `oh-verify-infra`'s `APPHOST`, `canvas-llm-profiles`'s gateway, `oh-provision`'s `STACKS=` regex —
and its own note calls it "this rig's characteristic defect". A generous timeout over a race is the same
shape again.

### The second half, which only a live measurement showed

**This was never only a fresh-rig fault.** The listener was started at the *end* of `main()`, after
`set_commands()`, `getMe` and `prune_dead_topics()` for every allowed chat — three Telegram round trips.
On 109, which has a token:

```
StartedAt 04:24:56.304  ->  вебхук: слухаю порт 8099  04:24:58.388     2.08 s
```

a window on every restart in which the canvas's posts are refused and cost 20 s each. A *wrong* token
makes the window permanent, because `getMe` raises and `main()` never reaches the listener at all. After
the fix, on the same host:

```
StartedAt 04:59:26.708  ->  вебхук: слухаю порт 8099  04:59:27.237     0.53 s
```

and the listener is now up 0.29 s *before* the Telegram handshake completes. What is left is module
import, not a network call.

Dropping a hook loses nothing, which is what makes "accept and drop" honest rather than lazy: a hook says
only "something happened, go and read it" — the events themselves stay on the canvas, and the first run
with a token reads them from there. `STATE` is built at import (line 331), so nothing an early hook
touches is uninitialised.

Measured before and after, two containers off the same image on one user-defined network, no token in
either, three POSTs each:

```
unpatched   http_code=000 (connection refused)   0.7-1.3 ms
patched     http_code=204                        1.3-2.2 ms
```

and the patched one says so once rather than per event: `вебхук: прийняв і відкинув 1 партій —
TG_BOT_TOKEN не заданий`. `000` is what cost 66 events × 20 s. Both throwaway containers and their
network were destroyed afterwards.

### A room finishing its task, at last

The thing three passes could not show. A throwaway project `rig-hooksmoke` with one task, dispatched from
109's own panel and **let run to completion**:

```
POST /api/dash/task {"action":"dispatch","task":"rig-hooksmoke-01-one-line","project":"rig-hooksmoke"}
{"ok": true, "cid": "35e33232-...", "worktree": true,
 "branch": "task/rig-hooksmoke-rig-hooksmoke-01-one-line-35e33232",
 "keyed": "room-35e33232-rig-hooksmoke-01-one-line", "outcome_tool_drift": ""}
-- HTTP 200 in 4.89s

05:05:50 dispatched
05:07:18 running   events 15  dur  72 s
05:08:03 finished  events 23  dur 113 s   openai/deepseek-v4.1-flash
```

**113 seconds and 23 events, against 22 minutes and 66 events.** And it did the work rather than merely
stopping: `HELLO.txt` in its own worktree, as uid 10001, containing exactly `hello from the room`, on its
own branch.

It called the tool:

```
submit_task_outcome_v1  ActionEvent  {"state": "done",
  "acceptance_quote": "$ cat HELLO.txt\nhello from the room\n$ printf 'hello from the room' | od -c\n..."}
```

**The webhook path carried it, and the timing is the proof.** The bridge's watchdog was woken *by a
webhook event* for this room 2 s after dispatch (`05:05:52 наглядач: прохід за подією (35e33232 idle)`)
and by its finish event at `05:07:44` — 19 s *before* the panel itself reported the room finished. Over
the same window the bridge took **300 webhook batches**, roughly one every three seconds, all answered.

**Zero `Failed to post events to webhook ... after 4 attempts` in the whole retained `agent-canvas` log.**
The one matching line is a `Webhook post attempt 1 failed: Name or service not known` at `04:59:26.882` —
the same second I restarted `oh-telegram`, i.e. docker DNS during my own restart, and it succeeded on the
retry.

The room, its worktree, its gateway key and the throwaway project were all destroyed afterwards; the
gateway holds no key naming `35e33232`, and `/mnt/mega` is back to the fourteen entries it had.

### One defect found on the way, which is `rig-panel-34`'s and not this file's

The room's outcome reached the panel and then **failed at the last hop**, on every panel-dispatched room:

```
/var/lib/review-server/actions.log:
  05:09:39 room outcome NOT written 35e33232 -> HTTP Error 422: Unprocessable Content
  05:09:39 room outcome NOT written b313d698 -> HTTP Error 422: Unprocessable Content
```

Cause, measured against the canvas directly rather than guessed:

```
{"detail":[{"type":"value_error","loc":["body","tags"],
  "msg":"Value error, Tag value for 'probe' exceeds maximum length of 256 characters"}]}
```

`record_outcome` truncates to **400** (`want["outcomenote"] = notes[:400]`, `outcomequote` likewise); the
canvas caps a tag value at **256**. And because `PATCH` replaces the whole tag map, one over-long value
loses *the entire write* — not just the quote, but `outcome` itself. So a room that does everything right
is recorded as having said nothing, and the more evidence it quotes the more certain that is. A 400-char
truncation against a 256-char limit is the whole bug; the probe also found that a non-string tag value
gives `HTTP 500 object of type 'int' has no len()`, which is worth a `str()` on the same line.

Written up here because it was measured here. It belongs to `rig-panel-34`, where it is also recorded.

### Why this file is still not in `done/`

Everything it lists as its own is now closed: the five, the two extras, the stack ordering, the in-place
rewrite, the dispatch route, the second `--apply`, the throwaways, the push, the keys, the deferred
webhook decision, and "a room finishing its task".

One clause of the acceptance sentence is not met, and it is not this file's to meet:

> "...and **no gateway address belonging to another rig** anywhere on it"

`rig-host-29`'s grep on fresh host 126 still finds `/usr/local/bin/oh-model-bench:42`
(`URL = "http://192.168.1.162:4000/v1/chat/completions"`) — literally another rig's gateway, installed by
`oh-provision` onto every fresh host. Eleven more address values sit beside it. That sweep is
`rig-host-29`'s subject and two of its fourteen were closed tonight (`484a98e` (archive: «rig-host-29: the bridge's last two addresses, derived rather than…»)).

**This file closes the moment `rig-host-29`'s acceptance grep passes**, and nothing else is owed. Saying
that is cheaper than moving it to `done/` with a paragraph explaining which part of its acceptance is
untrue — which is the self-contradicting record `rig-host-29` spent a pass removing from `SKILL.md`.

- [x] move to `done/` when `rig-host-29`'s grep returns only prose. Nothing else outstanding.
      Done — see the fourth pass below. `oh-model-bench:42` was fixed (`e0db901` (archive: «rig-host-02: the bench's gateway comes from rig.conf, not from one…»)) and the whole
      acceptance re-measured on a throwaway built for it; `rig-host-29` itself closed the same night.

## Execution log, 2026-09-13 (fourth pass): the last address, and the whole acceptance on one fresh host

Two things this file ended on: `oh-model-bench:42`, and an acceptance that had never been measured end to
end on a host built from the repositories alone. **LXC 127** (`free-rig-fresh127`, 192.168.1.166) was built
for it from this rig's own `pct create` recipe and **destroyed at the end**; `pct list` is back to 101-104,
106, 108, 109.

### The last gateway literal (`e0db901` (archive: «rig-host-02: the bench's gateway comes from rig.conf, not from one…»))

`oh-model-bench:42` carried `http://192.168.1.162:4000` — LXC 104, this rig's gateway — and
`oh-provision:167` installs that file to `/usr/local/bin/oh-model-bench` at 0755 on every host it touches.
Derived now the way the rest of tonight's address fixes were, and with **no literal fallback**:
`LITELLM_URL` from `/etc/rig.conf` through `rigconf`, then this host's own routable address on port 4000 —
the same guess `bootstrap.sh` writes for a rig that names no gateway — then `SystemExit` with a reason.
`room_keys.py:83-107` is the same three lines.

The import block went with it, and that half was not in the brief. `import rigconf` was already at the top
of this file: unguarded, ahead of the standard library, and **never used**. It survives only because
`bootstrap.sh` step 1 copies `rigconf.py` into `/usr/local/bin`, which is `sys.path[0]` for a script run
from there; on a host where only `oh-provision` step 2 has run, the module is at
`/usr/local/lib/rigconf.py` and the bench dies on its first line of code. Replaced with `room_keys.py`'s
guarded form.

Verified on 127 rather than by reading — the file resolving, and then actually benching through what it
resolved to:

```
URL = http://192.168.1.166:4000/v1/chat/completions      # derived
LITELLM_URL=http://192.168.1.166:4000                    # /etc/rig.conf, written by bootstrap.sh

# /usr/local/bin/oh-model-bench review
model          code   bug  json logic  score        ms
review            +     +     +     +      4    166049
```

192.168.1.166 is 127's own address. Before the fix that call would have gone to another rig's gateway,
which is not routable from there at all.

### The acceptance sentence, clause by clause, on 127

Given only the two repositories — the core as a `git bundle` of `main` (101 files, one commit) and the rig
as a `git archive` of `HEAD`, so **what the commit does not carry, the host does not get** — plus provider
keys read read-only off 104. The documented starting state reproduced exactly first: `docker buildx
version` → `0.13.1+ds1`, below the 0.17.0 floor, which `bootstrap.sh` step 0b then fixed
(`[!!] buildx is 0.13.1, need >= 0.17.0` → `installed: buildx 0.37.1`).

| clause | measured on 127 |
|---|---|
| all the stacks up in a single pass | **nine of nine**, and `proxy searxng agent-canvas` first: `[ok] proxy` `[ok] searxng` `[ok] agent-canvas` `[ok] oh-telegram` `[ok] serverkit-mcp` `[ok] conversation-mcp` `[ok] websearch-mcp` `[ok] ntfy` `[ok] playwright-mcp`. **Zero** occurrences of `network ... declared as external, but could not be found` in the whole run. |
| a task dispatched from its own panel | `POST /api/dash/task` → `HTTP 200 in 3.12s`, `"worktree": true`, `"outcome_tool": "submit_task_outcome_v1"`, `"outcome_tool_drift": ""`. Without the header: `HTTP 403`. |
| no `.env`, `chown` or mount source by hand | none. Step 5c wrote every variable across four stacks including `LITELLM_KEY written (25 chars)`, minted on 127 by the core's own `workstation-key` and never printed. |
| no gateway address belonging to another rig | **met.** `grep -rn '192\.168\.1\.162' /opt/stacks /etc/systemd/system /usr/local/bin /root/.openhands-canvas/skills` → **four lines, all prose**: a `# e.g.` comment in `bridge.py:6423`, two comments in `review-server.service:12` and `review-server:1474` describing what the unit *used to* carry, and the example table row in `SKILL.md`. **No value a process reads.** |
| a second `oh-provision --apply` changing nothing | **233 of 233** configuration files byte-identical across consecutive runs — `/opt/stacks`, `/etc/rig.conf`, `/usr/local/bin`, `/usr/local/lib`, `/etc/systemd/system`, the canvas's `skills`, `hooks` and `gitconfig` — `changed/added/removed hash lines: 0`, with all nine stacks reported `[ok]` again in the same run. Not "two `.pyc`": zero. |

`/etc/rig.conf` is nine variables, every one of them this host's: `LITELLM_URL=http://192.168.1.166:4000`,
`SK_MCP_URL`/`WEBSEARCH_MCP_URL` on 192.168.1.166, `PROJECTS_ROOT=/srv/projects`, and **no `APPHOST`** —
`oh-apply-config` said so rather than guessing: *"APPHOST is not set (and not in /etc/rig.conf yet) —
skipping rather than guessing another rig's app host"*. `review-server` is `enabled`/`active`, `/dash`
answers `200` in 79 090 bytes, and the panel process's own environment holds only rig.conf's values.

### The `STACKS=` fix, checked rather than assumed

The brief asked that the stack-ordering regression be verified still in place and still working, not
assumed. **It was not in place in the working copy** — see the sync note below — and the parser was
unit-tested against the real file and all three wrap forms once restored:

```
real stacks-backup -> [oh-telegram serverkit-mcp conversation-mcp websearch-mcp searxng ntfy
                       agent-canvas proxy playwright-mcp]     9 stacks
one line -> [a b c]   two lines -> [a b c]   three lines -> [a b c]   absent -> []
```

`[]` is what makes the fallback loud rather than silent, which was the whole of `72cf4c8` (archive: «rig-host-02: oh-provision was provisioning two fewer stacks than the…»).

### The webhook fix, on a fresh host at last

`331e4e2` (archive: «rig-host-02: the webhook listens before Telegram, and unconditionally») was measured on 109 and on two throwaway containers. On 127, with **no** `TG_BOT_TOKEN` — the
normal state of a fresh rig, and the condition that used to cost four failed attempts per event:

```
10:17:40 TG_BOT_TOKEN не заданий — місток не може працювати.
10:17:40 вебхук: слухаю порт 8099
10:53:12 вебхук: прийняв і відкинув 1 партій — TG_BOT_TOKEN не заданий

agent-canvas log, `Failed to post events to webhook ... after 4 attempts`:  0
```

The rooms below ran at 22.6 s/event, which is this host's free lane measured at 38.7 s a call — model
latency, not the retry storm. That the two look alike in a duration column is exactly why the count above
is the measurement and the duration is not.

### The working copy had silently lost the fixes again — twice, during this pass

Before anything could be built, `oh-provision` in this working copy was **169 lines against HEAD's 600**,
mtime 5 September, with zero occurrences of `STACKS= may span lines`, `4b. the mount sources`,
`rig-stack-env` or `stack_modes`. The MEGA mirror the hypervisor mounts held the same 169-line file. Eleven
more code files were reverted with it — `room_keys.py` back to `GATEWAY = os.environ.get("LITELLM_URL",
"http://192.168.1.162:4000")`, `ntfy`/`searxng` compose back to hardcoded addresses, `SKILL.md` back to
asserting another rig's machines as facts. Every "+" line in that diff was a line one of tonight's commits
had removed; nothing of value was in the working copy.

It then happened **again to this pass's own commit**: `e0db901` (archive: «rig-host-02: the bench's gateway comes from rig.conf, not from one…») was pushed, and minutes later
`oh-model-bench` in the working copy was back to `URL = "http://192.168.1.162:4000/..."` with the
`.bak-benchgw` file deleted, mode `0600`. Restored from `HEAD` both times.

This is not new — `efa8520` (archive: «Put back the six patches this working copy keeps losing to the MEGA…») is literally titled *"Put back the six patches this working copy keeps losing
to the MEGA mirror"* and `f9a1ca3` (archive: «rig-canvas-27: restore oh-provision's rig-host-02 content (lost to a…») is another agent doing the same thing to `oh-provision` the same night.
What this pass adds is the mechanism and the practical rule. Two MEGA clients sync the same cloud folder —
one in the WSL distribution, one on the hypervisor at `/mnt/pve/mega-domains` — and the hypervisor's copy
still holds September-5 files and re-uploads them. **So a fresh-host proof must not be built from the MEGA
mirror.** This one was built from `git archive HEAD`, which is why it measured the committed tree rather
than whatever the mirror happened to hold that minute.

### Why this file is now in `done/`

Every clause of its `acceptance:` is measured above on a host built from the two repositories and
destroyed afterwards. The one clause that was untrue when the third pass ended — *"no gateway address
belonging to another rig anywhere on it"* — was `oh-model-bench:42`, fixed here and re-measured to four
prose lines and no values. The condition the third pass set for closing (*"move to `done/` when
`rig-host-29`'s grep returns only prose"*) is independently satisfied: `rig-host-29` closed the same night
in `4bf0beb` (archive: «rig-host-29: closed, proven on a fresh LXC built and destroyed for it»), and `0606d21` (archive: «rig-host-29: fill the 7 missing rig.conf variables on 109 itself») filled the seven missing `rig.conf` variables on 109 itself.

What this file does **not** claim, and belongs elsewhere: a room's *task* being completed correctly. Two
rooms ran to completion on 127 and both are recorded in `rig-repo-05-core-and-canvas.md`, where the
end-to-end proof lives. Provisioning's half — the panel dispatches, the canvas opens the room, the worktree
and branch exist, the webhook carries the events, the outcome reaches the panel — is proven here.
