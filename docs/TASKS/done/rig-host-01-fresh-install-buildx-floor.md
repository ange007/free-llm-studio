---
id: rig-host-01-fresh-install-buildx-floor
project: free-llm
source: owner-request
severity: major
depends_on: []
evidence:
  - "Reproduced on a throwaway LXC (120, `free-rig-proof-buildx`, destroyed after this was proven), built
    the same way the fresh-host passes recorded in `docs/TASKS/rig-repo-05-core-and-canvas.md` built 110
    and 113 - `pct create` from `local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst`, 4 cores, 4-6 GB,
    40 GB, `nesting=1,keyctl=1`, unprivileged, DHCP, `mp0 /mnt/pve/mega-domains,mp=/mnt/mega`: `apt-get
    install docker.io docker-buildx docker-compose` (the OS's own trio) gives `docker buildx version` ->
    `github.com/docker/buildx 0.13.1+ds1 0.13.1+ds1-3`."
  - "Adding Docker's official apt repo alongside that and installing `docker-ce docker-ce-cli containerd.io
    docker-compose-plugin` (the path this rig's other hosts were actually built by - `log.md` records
    `docker-ce`/`containerd.io` upgrades on the live hosts, not `docker.io`) does not upgrade the plugin. It
    fails at the dpkg layer, quoted verbatim from the run: `dpkg: error processing archive
    .../docker-buildx-plugin_0.37.1....deb (--unpack): trying to overwrite
    '/usr/libexec/docker/cli-plugins/docker-buildx', which is also in package docker-buildx
    (0.13.1+ds1-3)`. Neither package declares `Conflicts:`/`Replaces:` against the other's name
    (`apt-cache show` on both, checked directly), so whichever file got there first wins and the other
    package's unpack is simply refused - `apt-get install -f` leaves the engine upgraded (docker-ce,
    containerd.io) but the plugin exactly where it was."
  - "The failure this task was filed against reproduces verbatim once any current `docker compose` is the
    one actually answering. On a **second**, independently-built throwaway LXC (121,
    `free-rig-proof-buildx2`), following the realistic path where `docker-compose` (the OS package) was
    never installed to begin with - only `docker.io docker-buildx` - `docker-compose-plugin` installs
    cleanly (nothing of its name was already on disk) while `docker-buildx-plugin` still fails the same
    dpkg conflict, leaving new compose + old buildx active with no manual forcing needed. `cd
    /opt/stacks/serverkit-mcp && docker compose build --no-cache` on that host, unedited: `Image
    serverkit-mcp-serverkit-mcp Building` / `compose build requires buildx 0.17.0 or later`. Four of this
    rig's eight stacks build from a `Dockerfile` (`oh-telegram`, `serverkit-mcp`, `websearch-mcp`,
    `conversation-mcp` - one more than the three the initial finding counted, `conversation-mcp` having
    been added since) and none of the four come up on a fresh host until this is fixed."
  - "The fix's placement was checked, not assumed: a fake `docker-buildx` plugin dropped in
    `/usr/local/lib/docker/cli-plugins/` was the one `docker buildx version` reported over the real one
    Debian's package put in `/usr/libexec/docker/cli-plugins/` - proving the CLI's own search order ranks
    the former ahead of the latter, so a fix placed there does not need the OS package purged, held, or
    otherwise fought with apt over."
  - "Fix verified on LXC 121, same host as the repro above, no destroy/rebuild between: patched
    `bootstrap.sh --apply` reported `[!!] buildx is 0.13.1, need >= 0.17.0` then `installed: buildx 0.37.1
    at /usr/local/lib/docker/cli-plugins/docker-buildx`; `docker buildx version` afterwards ->
    `github.com/docker/buildx v0.37.1 ...`; `docker compose build` (no `--no-cache`, no edits) then
    succeeded on all four Dockerfile stacks: `Image oh-telegram-oh-telegram Built`, `Image
    serverkit-mcp-serverkit-mcp Built`, `Image websearch-mcp-websearch-mcp Built`, `Image
    conversation-mcp-conversation-mcp Built`. `serverkit-mcp` additionally reached `Container serverkit-mcp
    Started` under `oh-provision --apply`'s own `up -d --build`, the strongest form of the proof available
    without also fixing the three separate, already-documented, pre-existing gaps
    (`rig-repo-05-core-and-canvas.md`'s findings 1/3/5: the `.env` files a fresh host has none of, and
    `websearch-mcp`'s `searxng_default` network not existing yet at the point `oh-provision` brings it up)
    that stop `oh-telegram`, `conversation-mcp` and `websearch-mcp` from also reaching `up`, and are out of
    this task's boundary."
  - "Idempotency verified on the same host, same patched `bootstrap.sh --apply`, run a second time with no
    other change: `buildx 0.37.1 >= 0.17.0 -- fine as is` - no network call, no file touched, no error. The
    patch script itself (`rig/.buildx-floor.py`) is likewise idempotent against a second run: `bootstrap.sh:
    already patched ('BUILDX_MIN=' present) -- skipped`."
  - "Both throwaway LXCs (120, 121) destroyed after use; hypervisor's container list confirmed back to
    exactly what it held before this task (101-104, 106, 108, 109)."
acceptance: "a fresh Debian 13 host, provisioned by whichever of the two real docker-install paths this
  rig's operators actually use (Debian's own `docker.io`/`docker-buildx`/`docker-compose` trio, or Docker's
  official apt repo added on top of it), gets a `docker buildx` that clears the floor `docker compose`
  itself enforces (0.17.0) as part of `bootstrap.sh --apply`, before `oh-provision` ever tries to build a
  stack - without purging, holding, or otherwise fighting the OS package that caused the shadowing, and
  without erroring or re-fetching anything on a second run once the floor is already met."
generated_by: owner-request
---

# A fresh Debian 13 host cannot build three (now four) of this rig's stacks, and `bootstrap.sh` did not know to check

`docs/TASKS/rig-repo-05-core-and-canvas.md`'s 2026-09-10 pass recorded, as a side finding rather than
this pass's main subject: "A fresh Debian 13 cannot build a stack with the distribution's own buildx,"
with the exact failure quoted (`compose build requires buildx 0.17.0 or later`) and the exact packages
named (`docker-buildx` 0.13.1, shadowed after installing Docker's repository alongside it). It was filed
as "not a rig defect... but `SETUP-NEW-RIG.md` names 'one machine with Docker' and that is not a
sufficient instruction." Tonight's task was to stop treating it as a footnote: reproduce it for real,
find where in the docker CLI's own resolution order the fix belongs, and land it in the provisioning
scripts rather than by hand on one host.

## Root cause, confirmed by direct reproduction rather than by re-reading the earlier note

Two throwaway LXCs, built and destroyed for this (`120`, `121`), each from this rig's own template and
`pct create` invocation (`local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst`, `nesting=1,keyctl=1`,
unprivileged, DHCP - the same recipe `rig-repo-05-core-and-canvas.md` used for 110 and 113).

1. Debian trixie ships its own `docker-buildx` (0.13.1) and `docker-compose` (2.26.1) packages, both
   installing their plugin binary into `/usr/libexec/docker/cli-plugins/` - checked directly against
   `docker`'s own plugin search order (a marker plugin dropped in each candidate directory in turn showed
   `/usr/local/lib/docker/cli-plugins/` outranks `/usr/local/libexec/`, `/usr/lib/docker/cli-plugins/` and
   `/usr/libexec/docker/cli-plugins/`, in that order) - so it is the *last* place the CLI looks.
2. Docker's own apt repo ships `docker-buildx-plugin` and `docker-compose-plugin` at the same file paths,
   with no `Conflicts:`/`Replaces:` declared against the Debian package names either way (`apt-cache show`
   on both, checked, not assumed). Whichever one is on disk first stops the other's `dpkg` unpack cold:
   `trying to overwrite '/usr/libexec/docker/cli-plugins/docker-buildx', which is also in package
   docker-buildx (0.13.1+ds1-3)`.
3. This bites regardless of which of the two real install paths a host took: `apt-get install docker.io
   docker-buildx docker-compose` first (the OS's own, "obvious" trio for anyone reading `apt-cache search
   docker` on a fresh Debian) then adding Docker's repo on top for a genuine `docker compose` - or the
   route this rig's live hosts actually took, `docker-ce`/`containerd.io` from Docker's own repo per
   `log.md`. Either way, once *any* current `docker compose` (the version check is in compose, not buildx)
   ends up the one actually resolved - which happens the moment `docker-compose-plugin` installs cleanly
   while `docker-buildx-plugin` does not, because the OS package only occupied one of the two file paths -
   it enforces its own floor against whatever `buildx` the CLI still resolves to, and refuses:
   `compose build requires buildx 0.17.0 or later`.
4. Four stacks build from a `Dockerfile` today (`oh-telegram`, `serverkit-mcp`, `websearch-mcp`,
   `conversation-mcp` - the original finding said three; `conversation-mcp` was added to the mirror since).
   None of them come up on a fresh host until this is fixed, by hand or otherwise.

## The fix (`bootstrap.sh`, step "0b", `rig/.buildx-floor.py`)

Placed right after step 0's own prerequisite check (docker/python3/curl already confirmed present by that
point) and before anything else runs. It does not touch apt or dpkg at all, on purpose: there is nothing
here for a future run to conflict with a second time, and nothing that needs the OS package removed or
held. Instead it drops a pinned, checksummed static `docker/buildx` binary (0.37.1, comfortably above the
0.17.0 floor `docker compose` enforces) into `/usr/local/lib/docker/cli-plugins/docker-buildx` - the
directory confirmed above to win the CLI's own search, ahead of wherever any OS or vendor package puts its
copy. The SHA-256 for each supported architecture (amd64, arm64) is pinned from `buildx`'s own published
`checksums.txt`, fetched and verified before the binary is installed; a mismatch or an unsupported
architecture leaves the host untouched and says why rather than guessing.

Idempotent by construction: the step first asks `docker buildx version` what is already active and only
acts if that is absent or below 0.17.0, so a host that already clears the floor - including a future
Debian point release, or one where the official `docker-buildx-plugin` happened to install cleanly because
the OS package was never on it - costs this step nothing on every run after the first. Verified directly:
a second `bootstrap.sh --apply` against an already-fixed host printed `buildx 0.37.1 >= 0.17.0 -- fine as
is` with no network call and no file touched. The patch script that installs the step into `bootstrap.sh`
(`rig/.buildx-floor.py`) carries the same discipline the rig's other `rig/.*.py` scripts do: a guard
checked before the anchor (`BUILDX_MIN=`), `bash -n` run against the patched file before it is ever
written (the bash equivalent of this rig's `ast.parse` check, since the target is a shell script and not
python), and `bootstrap.sh.bak-buildxfloor` kept beside the file it changed.

## What this does not fix, and is not meant to

`websearch-mcp`, `oh-telegram` and `conversation-mcp` still do not reach a running container on a
completely untouched fresh host - but for reasons this task did not touch and `rig-repo-05-core-and-canvas.md`
already named: no `.env` file reaches a fresh host by any script (finding 1: `agent-canvas`, `oh-telegram`
and `serverkit-mcp` each need one nothing writes), and `websearch-mcp`'s compose file declares
`searxng_default` as an external network that does not exist yet at the point in `oh-provision`'s own stack
order that `websearch-mcp` comes up (a sequencing gap, not a buildx one). Both are visible in this task's
own full `oh-provision --apply` run and are unrelated to what was fixed here: `serverkit-mcp`, whose stack
needs no `.env` to start, went all the way to `Container serverkit-mcp Started` in that same run - the
strongest proof available that the *build* step, which is what buildx gates, is what got fixed.

## Verification, end to end

- LXC 120: the OS-package trio installed, `docker buildx version` and `docker compose build` both run
  before any fix existed, to confirm the reported failure was real rather than re-quoted.
- A marker plugin in each of the CLI's candidate directories, to confirm the search order the fix relies on
  rather than assume it from documentation.
- LXC 121, built independently of 120: the realistic no-OS-compose path reproduced the exact reported error
  with no forcing. The patched `bootstrap.sh --apply` (read from the live mirror mount, `MIRROR` pointed at
  the repository's own `devtools-stacks` since the host's `stacks-backup` snapshot at
  `/mnt/mega/.stacks-devtools` was not itself populated on this throwaway - a separate, pre-existing gap,
  not this task's subject) then fixed `buildx` in place, and `oh-provision --apply` on the same host was run
  to completion. `docker compose build` afterwards succeeded, unedited, on all four Dockerfile stacks.
  Re-running `bootstrap.sh --apply` a second time proved the fix idempotent.
- Both throwaway LXCs stopped and destroyed; `pct list` on the hypervisor confirmed back to its pre-task
  state.
