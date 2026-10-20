# Install plan - flows wave 3, 2026-10-07 (NOT executed)

Branch `integ-w3b` (= `integ-w3` at `fa98192b` (archive: «panel: one duration format; a day or more reads as days and hours…»), plus the pre-install review's fixes, plus the `code-lane-v1` commits); code commit `7111e414` (archive: «fix: the review-server route deadline avoids a second literal of the…») (every file below is identical at any later commit
of the branch that only touches `docs/`). The delta is `git diff --name-only 77441a97 7111e414 -- devtools-stacks` (archive: «docs: install plan rev 2 - staging from the commit, one logged…») minus what is already live. Nothing in this plan has been run.

What the independent pre-install review (NO-GO on `integ-w3`) changed, so that this plan installs the corrected code: the panel's process (review-server) never binds `rigcore._legacy`, so
state and tables the shared code reads now live in the rigcore module that uses them (`canvas`, `records`, `room`, `git`, `gateway`, `dispatch`) - every panel dispatch used to fail in
`body_unknown_keys` and no panel room got a goal record; `next_rung`/`next_lane`/`escalation_lane` never return the pay-as-you-go rung; an heir does not inherit a paid or unlisted lane; a native-tree
create retry uses a new conversation id; the bridge waits 20 s (not 240 s) for the panel's room-key route and the panel's mint is bounded under that; rig-autodispatch tries the next candidate when the
top one's lane fails the gate; a room key's rpm limit is 120 (was 60; busiest measured minutes were 52-58). The review-server unit swap and the `LITELLM_MIRROR` line of the first draft are DROPPED.

Already live, NOT in this plan: the four commits on top of origin/main (`97301244` (archive: «fix: when no head clears both the quality floor and the latency…»), `f579eb2a` (archive: «fix: install pins follow model-plan's speed-before-quality change»), `6e619e09` (archive: «fix: model-plan reads the probe store through tool_probe, and no…») and the md5-pin edits) - `litellm/model-plan` is on 104 with
md5 `20074fd224e966731a854cd57ab69a05` (= the branch's file at `6e619e09`). The `code-lane-v1` commits change it again: section 8 installs it.

Every live md5 below was read read-only on 2026-10-07 (`ssh root@192.168.1.152 "pct exec 109|104 -- md5sum ..."`, `ssh root@192.168.1.247 md5sum ...`). For every file the live
md5 is exactly origin/main's file (the stores plan is installed), so the one rule of `inst` holds: live md5 must equal the table, else STOP.

Stay in the repository only: `tests/**`, `docs/**`, `rig/*.py` (one-off scripts; the pins in them follow the files), `devtools-stacks/rig-core/shared-copies.json`, `setup.md`.
Not changed by this wave, so not installed: every `litellm/*` other than `model-score`, `oh-model-bench`, `rig-api` and the code-lane files of section 8 (`model-plan`, `gateway_store.py`, `model-guard`;
`providers.yaml` / `providers.example.yaml` are repo copies, NOT installed - section 8 lists the live keys to remove by hand); every `app-host-scripts/*` (105 gets only `rigconf.py`).

## What the wave does on a host (why the order matters)

- One `create_room`/`room_spec` (`rigcore/dispatch.py`) now builds every room, for the bridge and for `review-server`; it asks the PANEL for a room's own gateway key, so the
  bridge and `conversation-mcp` need `PANEL_BASE_URL`/`PANEL_URL` (filled by `rig-stack-env`), the panel's write token mounted read-only (`/var/lib/review-server/panel-token`)
  and `worker-tool-profiles.json` mounted. The compose files therefore change, and the containers must be RECREATED, not restarted.
- One config name per setting: `CANVAS_BASE_URL` becomes `CANVAS_URL` (compose of `oh-telegram`, `conversation-mcp`, `snippet-mcp`); `rigconf.canvas_session_key()` and
  `rig_setting` replace the private `/etc/rig.conf` parsers. The 104 scripts `model-score`, `oh-model-bench`, `rig-api` lose their guarded fallback and now `import rigconf`
  from `/etc/litellm` - **`/etc/litellm/rigconf.py` does not exist on 104 today**, so it goes in BEFORE them (without it all three die on import; `rig-api` is a running daemon).
- `review-server` reads `RUN_SNAP_DIR` through `rigconf` (one line in `/etc/rig.conf`). Its unit is NOT changed: swapping in the repo's unit (`EnvironmentFile=-/etc/rig.conf`) would let `/etc/rig.conf` override the
  literal `Environment=` lines, which today equal the rig.conf values, and would freeze `DEFAULT_LANG` through the EnvironmentFile - no gain, one more thing to roll back.

## Order

0. Staging, installer function, pre-flight (section 0, P).
1. **109** `/etc/rig.conf` line, shared lib `rigconf.py` (section 1).
2. **109** `rig-stack-env` (dry run, then `--apply`: it fills the `.env` files the new compose lines read) - FIRST of everything that reads those variables (section 2).
3. **109** host scripts and the panel's static files (section 3), rigcore release with `--no-restart`, the pre-restart check, the panel restart and ONE manual panel dispatch before `rig-autodispatch.timer` starts (section 4).
4. **109** stacks: `conversation-mcp`, `snippet-mcp` recreate; **`oh-telegram` recreate is OWNER-TIMED** (section 5).
5. **105** `rigconf.py` (section 6). 6. **104** `rigconf.py` first, then the three scripts (section 7).
7. The code lane (section 8): **104** `gateway_store.py`, `model-plan`, `model-guard` and the live policy edit; **serv1** `litellm-usage-push`; **109** `model-outcomes` and `canvas-agent-profiles` (run once).

Rollback per host: section R.

## 0. Staging and the installer (same as INSTALL-stores-2026-10-07.md, new suffix)

```
SHA=7111e414                      # (archive: «fix: the review-server route deadline avoids a second literal of the…») the commit that passed tier 1 + 2 (full SHA from `git rev-parse 7111e414`)
STAGE=/root/rig-stage-flows-20261007
git archive --format=tar $SHA devtools-stacks | ssh root@192.168.1.152 "pct exec 109 -- bash -c 'mkdir -p $STAGE && tar -x -C $STAGE'"
git archive --format=tar $SHA devtools-stacks | ssh root@192.168.1.152 "pct exec 104 -- bash -c 'mkdir -p $STAGE && tar -x -C $STAGE'"
git archive --format=tar $SHA devtools-stacks | ssh root@192.168.1.247 "mkdir -p $STAGE && tar -x -C $STAGE"
```

Then, on each host, `$STAGE/inst.sh` (the same text everywhere):

```
SUF=.bak-flows-20261007; STAGE=/root/rig-stage-flows-20261007; LOG=/root/rig-bak/flows-20261007.log
mkdir -p /root/rig-bak
# inst <repo path under $STAGE/devtools-stacks> <host path> <mode> <live md5 | absent> <new md5>
inst() {
  src=$STAGE/devtools-stacks/$1; dst=$2; mode=$3; live=$4; new=$5
  got=$(md5sum < "$src" | cut -d' ' -f1)
  [ "$got" = "$new" ] || { echo "STOP $1: the staged file is $got, the table says $new"; return 1; }
  if [ -e "$dst" ]; then have=$(md5sum < "$dst" | cut -d' ' -f1); else have=absent; fi
  [ "$have" = "$new" ] && { echo "current  $dst"; return 0; }
  [ "$have" = "$live" ] || { echo "STOP $dst is $have, the table says $live (someone else owns the difference)"; return 1; }
  if [ "$have" = absent ]; then echo "created  $dst" >> $LOG
  else [ -e "$dst$SUF" ] || cp -p "$dst" "$dst$SUF"; echo "replaced $dst" >> $LOG; fi       # first backup is kept, never overwritten
  mkdir -p "$(dirname "$dst")"; tmp=$(mktemp "$dst.XXXXXX") && install -m "$mode" "$src" "$tmp" && mv -f "$tmp" "$dst" && echo "installed $dst"
}
# undo every file `inst` touched, newest first: a replaced file comes back from its backup, a created one is removed
undo_all() {
  tac $LOG | while read -r what path; do
    case $what in replaced) cp -p "$path$SUF" "$path" && echo "restored $path";; created) rm -f "$path" && echo "removed  $path";; esac
  done
}
```

`/etc/rig.conf` and the compose files are edited/copied outside `inst` only where stated (they keep a `.bak-flows-20261007` copy too).

## P. Pre-flight, read-only

- P1. On 109: `md5sum /etc/rig.conf` (read 2026-10-07: `ecb4ff4115e0ab786230d9a455c7892d`, 0 lines of `RUN_SNAP_DIR`); `ls -l /var/lib/review-server/panel-token /etc/openhands/worker-tool-profiles.json` (both exist; the compose mounts need both, a missing source makes docker create a DIRECTORY there).
- P2. `docker ps` on 109 and the list of running conversations (the owner decides the recreate window of `oh-telegram`, section 5).
- P3. Timers on 109 that touch the files below: `systemctl is-active rig-autodispatch.service canvas-lane-follow.service canvas-watch.service room-outcome-audit.service site-watch.service rig-worktree-gc.service` - all were `inactive` on 2026-10-07; `goal-watch.service` was `activating`.
- P4. On 104: `systemctl is-active rig-api`, and `python3 -c 'import sys; sys.path.insert(0,"/etc/litellm"); import envfile, filestore'` (both libs are there, md5 `eca97798...`, `d730ed19...`).

## 1. 109: `/etc/rig.conf` and the shared lib

`/etc/rig.conf` gets one line (idempotent; backup first):

```
cp -p /etc/rig.conf /etc/rig.conf.bak-flows-20261007
grep -q '^RUN_SNAP_DIR=' /etc/rig.conf || printf '%s\n' '# Where the bridge keeps its goal records (one file per room), seen from this host: the bridge container holds them at /data/run-snapshots.' 'RUN_SNAP_DIR=/opt/stacks/oh-telegram/data/run-snapshots' >> /etc/rig.conf
```

(the repo's `host-scripts/rig.conf` carries the same line; `/etc/rig.conf` is not a copy of it - the host's own values stay.) Check `ls /opt/stacks/oh-telegram/data/run-snapshots | head -2` shows the goal records.

| repo path (`devtools-stacks/`) | host path | live md5 | new md5 |
|---|---|---|---|
| `host-scripts/rigconf.py` | `/usr/local/lib/rigconf.py` | e6d9db71bf9f8a33551a8bded24756df | 77a7f18bdfb2d37cd12304113e86aab0 |

`inst host-scripts/rigconf.py /usr/local/lib/rigconf.py 0644 e6d9db71bf9f8a33551a8bded24756df 77a7f18bdfb2d37cd12304113e86aab0`, then
`cd / && python3 -c 'import rigconf; print(rigconf.__file__, rigconf.get("PROJECTS_ROOT"), bool(rigconf.get("RUN_SNAP_DIR")))'` (prints the path, a value, True; never print `canvas_session_key()`).

## 2. 109: `rig-stack-env` (run from the stage; it is NOT installed into `/usr/local/bin`, as today)

New md5 of the staged file: `ebd3c8c4cb043788c6d56c4287817b9e` (`host-scripts/rig-stack-env`; absent from `/usr/local/bin` on 109, run from the stage or the mirror by `oh-provision`).

```
python3 $STAGE/devtools-stacks/host-scripts/rig-stack-env            # dry run: read it. Wants: oh-telegram PANEL_BASE_URL + CANVAS_URL, conversation-mcp PANEL_URL + CANVAS_SESSION_KEY, snippet-mcp CANVAS_SESSION_KEY
python3 $STAGE/devtools-stacks/host-scripts/rig-stack-env --apply
```

It only fills names that are missing or empty and never prints a value. Before `--apply`, `cp -p` the three `.env` files to `.env.bak-flows-20261007` (0600, they hold keys: do not `cat` them).
`PANEL_URL` is derived as `http://<this host's address>:8099`: confirm `ss -ltn | grep 8099` shows `review-server` listening on an address the containers can reach (a container reaches the host by its LAN address, not by `localhost`).

## 3. 109: host scripts, one unit

Stop first, wait until the SERVICES (not only the timers) are inactive, start again at the end of section 4:
`systemctl stop rig-autodispatch.timer canvas-lane-follow.timer canvas-watch.timer room-outcome-audit.timer site-watch.timer rig-worktree-gc.timer`, then
`while systemctl is-active rig-autodispatch.service canvas-lane-follow.service canvas-watch.service room-outcome-audit.service site-watch.service rig-worktree-gc.service | grep -qE 'active|activating'; do sleep 5; done`.
(`goal-watch.timer` is cycled by the rigcore installer, section 4.)

| repo path (`devtools-stacks/`) | host path | mode | live md5 | new md5 |
|---|---|---|---|---|
| `host-scripts/review-server` | `/usr/local/bin/review-server` | 0755 | bf80c38d3020417eda5e3b62571fcba3 | 11e4b6bf23d249e6b228309c4f2ef5da |
| `host-scripts/rig-autodispatch` | `/usr/local/bin/rig-autodispatch` | 0755 | eb55a14ca8339dd5cd66f097bc9e90fe | dcb237409754737a6f8f171a9a57cf30 |
| `host-scripts/ai` | `/usr/local/bin/ai` | 0755 | 85fa276a7a946a1d9d02a79bb1f39c0d | d10a6830c897f2a1da6432b90d355646 |
| `host-scripts/canvas-lane-follow` | `/usr/local/bin/canvas-lane-follow` | 0755 | b7d29a270712e7d8877153471972a6b0 | acbc5cef1a5d3d39215865151ac7ef76 |
| `host-scripts/canvas-llm-profiles` | `/usr/local/bin/canvas-llm-profiles` | 0755 | 3472fabaaa58993bb49819d715538618 | d5b4eab934bfb4a4eb22f6991cd98e8f |
| `host-scripts/canvas-mcp-servers` | `/usr/local/bin/canvas-mcp-servers` | 0755 | 5d18bd75f20650cdaa00a8b15ed8fcf9 | 6063c01aafe459c5e2323538ebe288b6 |
| `host-scripts/canvas-verify` | `/usr/local/bin/canvas-verify` | 0755 | dc2e646b46acd1d41304bd9a089f5781 | 1038c1b3e3f324c3228815b4ebd7aa79 |
| `host-scripts/canvas-watch` | `/usr/local/bin/canvas-watch` | 0755 | 7655d938e1f43ab6d82a024a110b5074 | 6271ea493d4753a5b692c8b491c083e6 |
| `host-scripts/canvas-worker-profiles` | `/usr/local/bin/canvas-worker-profiles` | 0755 | e637bc06b1de2950e29f0914e0a0ca50 | 5935cb3c3e1a82619589fcf02db0d187 |
| `host-scripts/project-shapes` | `/usr/local/bin/project-shapes` | 0755 | b72f86ccd37f9b8cb0621983402e58e0 | cb593c0c825576553c785b8251f811d6 |
| `host-scripts/rig-worktree-gc` | `/usr/local/bin/rig-worktree-gc` | 0755 | 31fcf681bd76e3ac04a6c0b61c225d6c | 197a7d87a31e576552717c46b95acfa0 |
| `host-scripts/room-outcome-audit` | `/usr/local/bin/room-outcome-audit` | 0755 | 29695607ad9d1b1953ff6f813df836c5 | 80f9cb1175f9d240dfedf4bca570f449 |
| `host-scripts/site-watch` | `/usr/local/bin/site-watch` | 0755 | d26991626fb216c25382195d669f0348 | c767da3158842ef075b8dd037eee7bf5 |
| `host-scripts/room_keys.py` | `/usr/local/lib/free-llm/room_keys.py` | 0644 | c2faa914e47e29db90287525d193b8c8 | 80467e5004523b4c2c73c9d27fb424fe |
| `host-scripts/oh-suffix-patch.py` | `/usr/local/lib/oh-suffix-patch.py` | 0644 | a7f1145dbb96af3d2962577075712eae | c2c09912561ed0d63714599888227cc3 |
| `canvas-workspace/oh-model-bench` | `/usr/local/bin/oh-model-bench` | 0755 | bc4759d4c4714e0b541ee0dddc9edb81 | ecb92dd9fa202f25b517c72b43d961e8 |
| `canvas-workspace/oh-model-bench` | `/root/canvas-workspace/oh-model-bench` | 0755 | bc4759d4c4714e0b541ee0dddc9edb81 | ecb92dd9fa202f25b517c72b43d961e8 |
| `review-panel/panel.js` | `/usr/local/share/review-panel/panel.js` | 0644 | 311561fc3b0f7cde94a27948c700c5de | ede635374638d5b7abe7769740209ea2 |
| `review-panel/pages/dash.html` | `/usr/local/share/review-panel/pages/dash.html` | 0644 | 926e37081eb3736a9f983b8ea6de8ca1 | aa2dabc87591583292c19bde82a535d4 |
| `review-panel/pages/now.html` | `/usr/local/share/review-panel/pages/now.html` | 0644 | b952f09b1cc94673a83e62348af71118 | d36e1995d895c9ecbda0bacc52e0416c |
| `review-panel/pages/providers.html` | `/usr/local/share/review-panel/pages/providers.html` | 0644 | 265c3e4b8ebf769faa86f78d38780668 | 20e1de809001199b4d707ce3a18da359 |

(the 109 `oh-model-bench` is the canvas-workspace copy, not the `litellm/` one; the two host paths hold the same file today. The four `review-panel` rows are the panel's one duration format, the last commit before the review's fixes;
the live md5s of the four were read on 109 on 2026-10-07 and equal origin/main's files. The pages are read per request; the restart below is for `review-server` itself.)

`room_keys.py` mints new room keys with `rpm_limit` 120 (was 60; the busiest minutes measured per key were 52-58 rpm, and reviewers are keyed now), the `$2`/24h budget unchanged (peak measured $0.47/day). Keys already minted keep 60 until
their room ends.

Run one `inst` line per row (`inst host-scripts/review-server /usr/local/bin/review-server 0755 <live> <new>` ...). The files are not loaded by any running process except `review-server` (a daemon; restarted below).

**The `review-server` unit is NOT reinstalled** (dropped from the first draft): the live unit's literal `Environment=` lines equal the values in `/etc/rig.conf`, and the repo's `EnvironmentFile=-/etc/rig.conf` would add
nothing but a freeze of `DEFAULT_LANG`. No `daemon-reload`, no `LITELLM_MIRROR` line in `/etc/rig.conf`. Do NOT restart `review-server` yet: it runs the new code only together with the rigcore release (section 4).

## 4. 109: rigcore release (no restart by the installer) and the panel restart

The release files of the delta (live = the current release `77441a97ccc7` (archive: «docs: install plan rev 2 - staging from the commit, one logged…»), via the `rigcore` symlink in `/usr/local/lib/free-llm`; the installer's own precheck compares them with its MANIFEST):

| repo path (`devtools-stacks/`) | live path (release `77441a97ccc7` (archive: «docs: install plan rev 2 - staging from the commit, one logged…»)) | live md5 | new md5 |
|---|---|---|---|
| `rig-core/moves.json` | `/usr/local/lib/free-llm/.rigcore-releases/77441a97ccc7/moves.json` (archive: «docs: install plan rev 2 - staging from the commit, one logged…») | 219a749083a68879708126f60b9bfb00 | 6f1c0c092f18eab3bf4abc4832ac06fa |
| `rig-core/rigcore/canvas.py` | `.../rigcore/canvas.py` | 1420619b7da891660884aba04fafb16e | 70229c0cb1987d557d72e6de2fa88659 |
| `rig-core/rigcore/git.py` | `.../rigcore/git.py` | c4d1754a7ffec5e6845a28b6c624168c | 5997b38530ff754d732066cfd6d6516b |
| `rig-core/rigcore/records.py` | `.../rigcore/records.py` | 3fc74ee5be4c2f884b5ffa77b288a89e | fc9c2992dc9a2367f6a554f90d517cc6 |
| `rig-core/rigcore/room.py` | `.../rigcore/room.py` | b9bd66569139fa897a1916ebaac11255 | b49d578e9fe99bff1ca04305fc7d8c3e |
| `rig-core/rigcore/scout.py` | `.../rigcore/scout.py` | a8c59fd6cca94385a6ac8a56e870f486 | 8bef98afef257ce07cef1eb0ff19fbf0 |
| `rig-core/rigcore/common/config.py` | `.../rigcore/common/config.py` | 3c5f58f364ebf2d3bdc481579254b759 | cf8c8399c4928af33422d8e8932d5914 |
| `rig-core/rigcore/common/ladder.py` | `.../rigcore/common/ladder.py` | 09be34869e1f06beb4c6dca977268f0a | 698c69a33427fbb2f9a71746db471300 |
| `rig-core/rigcore/dispatch.py` | `.../rigcore/dispatch.py` | ba256ff83a317ae4aaad147e7f151de9 | df08258686e90de455c4e2970e20c1b3 |
| `rig-core/rigcore/gateway.py` | `.../rigcore/gateway.py` | c834c7f3dfbd9fac84db890628511d71 | f004e7f4b2ea9d78048a005cd2602598 |
| `rig-core/rigcore/handover.py` | `.../rigcore/handover.py` | a1c002fcaa9569ca785b42125f54560e | 9098c2cb7dad28137eab2d1e31954db5 |
| `rig-core/rigcore/lanes.py` | `.../rigcore/lanes.py` | 1a124a13a139495fb5ff46e417ba23b0 | 0b8a7f8d9c822b506abc8a026708276c |
| `rig-core/rigcore/merge/conflicts.py` | `.../rigcore/merge/conflicts.py` | 07e4193e6bc3a446cc1204ea8c0fc683 | 814435afcb4ca464d3e66c0327511064 |
| `rig-core/rigcore/review/reviewer.py` | `.../rigcore/review/reviewer.py` | 1b2233deb795c1e2d2a34e0b3b74fa76 | 37cb699457864528b4c9a6afafe62030 |
| `oh-telegram/bridge.py` | `/opt/stacks/oh-telegram/bridge.py` (bind mount, `/app/bridge.py`) | 5a996dcd8ec556b1eab34e379aff16c6 | 0b3c6d26d6357e993ec4fda12baa6fcb |

(`moves.json` in the release directory is beside the package, not inside it, as in the stores plan.) Do not use `inst` for these: the installer does it, with its own backup `bridge.py.bak-<sha12>`:

```
# block A (on 109): no process of the old release may run while the symlink swaps
systemctl stop goal-watch.timer rig-autodispatch.timer   # (already stopped in section 3 for the latter)
while systemctl is-active goal-watch.service rig-autodispatch.service | grep -qE 'active|activating'; do sleep 5; done
# block B (from WSL)
git archive --format=tar $SHA devtools-stacks/rig-core devtools-stacks/oh-telegram/bridge.py devtools-stacks/oh-telegram/goal-watch.py \
  | ssh root@192.168.1.152 "pct exec 109 -- python3 $STAGE/devtools-stacks/rig-core/install --ref $SHA --source-tar - --no-restart"
```

`--no-restart` is deliberate: without it the installer restarts the `oh-telegram` container, and that ends running conversations (OWNER-TIMED, section 5). With it the symlink, release directory and
`bridge.py` are written and nothing else is touched; `goal-watch.timer` is NOT restarted by `--no-restart` either, so start it by hand (block C).

**Pre-restart check (on 109, after block B and BEFORE `systemctl restart review-server`).** The first draft of this wave passed tier 1+2 and still failed in the panel's own process: review-server never binds
`rigcore._legacy` (only `_legacy_panel`), and in-process tests always have a bridge loaded somewhere. This runs the installed release the way the panel will run it - `create_body` and `body_unknown_keys` in a process where
the bridge never ran - and prints no key, token or chat id:

```
python3 - <<'EOF'
import sys
sys.path.insert(0, "/usr/local/lib/free-llm")
import rigcore, rigcore._legacy as legacy, rigcore.dispatch as D, rigcore.canvas as C, rigcore.records as R
print("release:", rigcore.__file__)                                   # want .rigcore-releases/<the new sha12>/rigcore/__init__.py
assert legacy._BOUND is None, "something bound the bridge's globals: this is not the panel's situation"
C.requests.get = lambda *a, **k: (_ for _ in ()).throw(OSError("offline"))      # the schema fetch is not what is checked
spec = D.room_spec("task", "x", ["p"], agent_profile="default", profile_id="p1", native_tree=True,
                   hook_config={"pre_tool_use": [{"hooks": [{"command": "guard"}]}]}, room_cid="11111111-2222-3333-4444-555555555555", lane="")
body = D.create_body(spec, "p1", spec.hook_config)
print("create_body keys:", len(body), "| body_unknown_keys:", C.body_unknown_keys(body))   # want a number, and []
print("state the shared code reads lives in the module that uses it:", type(R._TAGS_TRIED).__name__, type(C._SCHEMA_TOLD).__name__)   # dict list; writes nothing
EOF
```

Want: `release:` names the new release, no traceback (`AttributeError ... bind() has not run yet` is the failure this checks for), `body_unknown_keys: []`. If it fails: STOP, do not restart the panel; rollback is section R.

```
# block C (on 109)
systemctl restart review-server && sleep 3 && systemctl is-active review-server && journalctl -u review-server --since '1 min ago' --no-pager | grep -ciE 'traceback|/etc/rig.conf not read'    # want 0
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8099/        # panel answers
# every timer EXCEPT rig-autodispatch.timer: the dispatcher opens rooms with no one watching, so it waits for the smoke below
systemctl start goal-watch.timer canvas-lane-follow.timer canvas-watch.timer room-outcome-audit.timer site-watch.timer rig-worktree-gc.timer
```

**C-smoke: one manual panel dispatch, BEFORE `rig-autodispatch.timer` starts.** The one path the unit tests cannot reach on the real host is the panel creating a room through the installed release. Pick ONE small open task
(`python3 /usr/local/bin/rig-autodispatch --dry-run | sed -n '/^eligible/,+6p'` lists the candidates and writes nothing; the owner names the one to spend a room on), then:

```
P=<project>; T=<task id>                                              # the owner's pick
TOKEN=$(cat /var/lib/review-server/panel-token)                      # never printed
curl -s -X POST -H "X-Panel-Token: $TOKEN" -H 'Content-Type: application/json' -d "{\"action\":\"dispatch\",\"project\":\"$P\",\"task\":\"$T\"}" \
  http://127.0.0.1:8099/api/dash/task | tee /root/rig-bak/c-smoke.json | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k: d.get(k) for k in ("ok","cid","keyed","keyed_why_not","branch","error")})'
CID=$(python3 -c 'import json; print(json.load(open("/root/rig-bak/c-smoke.json")).get("cid",""))'); C8=${CID:0:8}
# 1. the room was created and keyed:      "ok": true, a cid, "keyed": room-<c8>-...  (not empty)
# 2. it is on its lane:                    grep "$C8" /var/lib/review-server/actions.log | grep -E 'room lane|room key minted'      (two lines; the lane is the task's first rung or the profile's)
# 3. its goal record was written:          ls -l /opt/stacks/oh-telegram/data/run-snapshots/${CID}.goal.json                          (exists, non-empty)
# 4. nothing failed quietly:               grep "$C8" /var/lib/review-server/actions.log | grep -ciE 'goal NOT recorded|key NOT minted|REFUSED'     (want 0)
#                                          journalctl -u review-server --since '5 min ago' --no-pager | grep -ciE "bind\(\) has not run|traceback"       (want 0)
python3 -c 'import sys; sys.path.insert(0,"/usr/local/lib/free-llm"); import room_keys; print("room key present:", "'"$C8"'" in room_keys.by_room())'   # True
```

All four hold: `systemctl start rig-autodispatch.timer`. Any of them fails: leave `rig-autodispatch.timer` stopped, stop the smoke room from the panel, and roll back (section R); the failure is the same one the pre-restart check is for.

Until section 5 the running `oh-telegram` container keeps the OLD bridge in memory (it reads `bridge.py` only at start) on the NEW `rigcore` symlink target: it does not re-import, so it keeps working;
a restart for any other reason before section 5 would start the new bridge without the new mounts - do not.

## 5. 109: stacks

`conversation-mcp` and `snippet-mcp` hold no conversation state of their own: recreate any time after section 4. `oh-telegram` is OWNER-TIMED.

| repo path (`devtools-stacks/`) | host path | live md5 | new md5 |
|---|---|---|---|
| `conversation-mcp/compose.yaml` | `/opt/stacks/conversation-mcp/compose.yaml` | 5ff0e1246c425dfe69c2a1a89b016489 | 53b7d6be66d9f2840da8799128a62cf1 |
| `conversation-mcp/server.py` | `/opt/stacks/conversation-mcp/server.py` | 652398cc0d5b0ad2807120c5a79ffa57 | 0661ad7ae7774b43f3a6f80227afcb56 |
| `snippet-mcp/compose.yaml` | `/opt/stacks/snippet-mcp/compose.yaml` | 4d364d93d11ff46a9b9512d8e9135e36 | 3b2f2c64bfdb39fa85275ae5bd795402 |
| `snippet-mcp/server.py` | `/opt/stacks/snippet-mcp/server.py` | 6245c5a7a3d54147de169a48aafdc129 | a8fe1fc914a71aecf8c259dbff06b7d1 |
| `oh-telegram/compose.yaml` | `/opt/stacks/oh-telegram/compose.yaml` | 8082930fdd14d2fbae9854a5a5225535 | 5007d7997d1fb00964a711045ad1698f |

```
inst conversation-mcp/compose.yaml /opt/stacks/conversation-mcp/compose.yaml 0644 5ff0e1246c425dfe69c2a1a89b016489 53b7d6be66d9f2840da8799128a62cf1   # modes: keep the live file's (stat -c %a) if it is not 0644
inst conversation-mcp/server.py    /opt/stacks/conversation-mcp/server.py    0644 652398cc0d5b0ad2807120c5a79ffa57 0661ad7ae7774b43f3a6f80227afcb56
inst snippet-mcp/compose.yaml      /opt/stacks/snippet-mcp/compose.yaml      0644 4d364d93d11ff46a9b9512d8e9135e36 3b2f2c64bfdb39fa85275ae5bd795402
inst snippet-mcp/server.py         /opt/stacks/snippet-mcp/server.py         0644 6245c5a7a3d54147de169a48aafdc129 a8fe1fc914a71aecf8c259dbff06b7d1
inst oh-telegram/compose.yaml      /opt/stacks/oh-telegram/compose.yaml      0644 8082930fdd14d2fbae9854a5a5225535 5007d7997d1fb00964a711045ad1698f
( cd /opt/stacks/conversation-mcp && docker compose up -d --build )
( cd /opt/stacks/snippet-mcp      && docker compose up -d --build )
docker ps --format '{{.Names}} {{.Status}}' | grep -E 'conversation-mcp|snippet-mcp'
docker logs --since 2m conversation-mcp 2>&1 | grep -c Traceback ; docker logs --since 2m snippet-mcp 2>&1 | grep -c Traceback        # want 0 and 0
```

Check the modes before `inst` (`stat -c %a`), and that `docker compose config -q` passes in each directory after the compose copy and BEFORE `up`.

**`oh-telegram` recreate - owner-timed (ends running conversations; it is the one step that does).** Install its compose (above) any time, but `up` only in the window the owner names:
`( cd /opt/stacks/oh-telegram && docker compose config -q && docker compose up -d )` (the new bind mounts `/panel-token` and `worker-tool-profiles.json` and the `CANVAS_URL` rename need a recreate, a restart is not enough;
`bridge.py` was already written in section 4). Until that recreate the OLD bridge stays in memory: its heirs and reviewers keep running on the shared gateway key (the new 20 s room-key route and the keyed reviewers start with the recreate). Afterwards: `docker logs --since 2m oh-telegram 2>&1 | grep -c Traceback` is 0, `docker exec oh-telegram sh -c 'ls -l /panel-token /etc/openhands/worker-tool-profiles.json'` shows two FILES, and a new room opened from the panel and one from Telegram both start (the first proves the panel key route).

## 6. 105 (`192.168.1.247`)

| repo path (`devtools-stacks/`) | host path | live md5 | new md5 |
|---|---|---|---|
| `host-scripts/rigconf.py` | `/usr/local/lib/rigconf.py` | e6d9db71bf9f8a33551a8bded24756df | 77a7f18bdfb2d37cd12304113e86aab0 |

`inst host-scripts/rigconf.py /usr/local/lib/rigconf.py 0644 e6d9db71bf9f8a33551a8bded24756df 77a7f18bdfb2d37cd12304113e86aab0`, then, ON 105, from `/`:
`python3 -c 'import sys; sys.path.insert(0,"/usr/local/lib"); import rigconf; print(rigconf.__file__)'`. `sk-traefik-route.py` and `sk-run` are unchanged and keep working (the new `rigconf` only adds `canvas_session_key`); the copy keeps the one source file identical on every host (`shared-copies.json`).

## 7. 104 (`pct exec 104`)

`/etc/litellm/rigconf.py` is NEW on 104 and must exist before the three scripts below. Timers do not matter here (none of the three is a timer script; `rig-api` is a daemon - restart it last).

| repo path (`devtools-stacks/`) | host path | mode | live md5 | new md5 |
|---|---|---|---|---|
| `host-scripts/rigconf.py` | `/etc/litellm/rigconf.py` | 0644 | (absent) | 77a7f18bdfb2d37cd12304113e86aab0 |
| `litellm/model-score` | `/usr/local/bin/model-score` | 0755 | 0ce23337b1c143841327aea0f497e564 | d4b80e18709f8721bf315ef66bba1ef2 |
| `litellm/oh-model-bench` | `/usr/local/bin/oh-model-bench` | 0755 | c3507a700cadccfeefa671c889853912 | 8ed9dcfdc3cd8f1453c855130567e809 |
| `litellm/rig-api` | `/usr/local/bin/rig-api` | 0755 | 45a7f6b13d34ecf040ab847930839fd4 | 7c415629ec00d7406ae52c157bfcf8ed |

```
inst host-scripts/rigconf.py /etc/litellm/rigconf.py 0644 absent 77a7f18bdfb2d37cd12304113e86aab0
cd / && python3 -c 'import sys; sys.path.insert(0,"/etc/litellm"); import rigconf; print(rigconf.__file__, bool(rigconf.get("LITELLM_URL")))'    # imports envfile -> filestore from /etc/litellm
inst litellm/model-score    /usr/local/bin/model-score    0755 0ce23337b1c143841327aea0f497e564 d4b80e18709f8721bf315ef66bba1ef2
inst litellm/oh-model-bench /usr/local/bin/oh-model-bench 0755 c3507a700cadccfeefa671c889853912 8ed9dcfdc3cd8f1453c855130567e809
inst litellm/rig-api        /usr/local/bin/rig-api        0755 45a7f6b13d34ecf040ab847930839fd4 7c415629ec00d7406ae52c157bfcf8ed
python3 -c 'import ast,sys; [ast.parse(open(p).read()) for p in sys.argv[1:]]' /usr/local/bin/model-score /usr/local/bin/oh-model-bench /usr/local/bin/rig-api
model-score --help >/dev/null 2>&1; echo $?          # import smoke test: 0 (or the script's own usage code), not a traceback about rigconf
systemctl restart rig-api && sleep 2 && systemctl is-active rig-api && journalctl -u rig-api --since '1 min ago' --no-pager | grep -ci traceback     # want active, 0
```

`model-plan` is NOT touched (live md5 `20074fd224e966731a854cd57ab69a05`, equal to the branch).

## 8. The code lane (`code-lane-v1`, docs/plans/PLAN-code-lane-by-coding-evidence.md)

The code lane is judged on the coding rating; floor, window and evidence are resolved once per planner run; `model-outcomes` credits per lane and route; the outcomes and the room window ride from 109 to the gateway.
Live md5s read read-only on 2026-10-07 (`ssh root@192.168.1.152 "pct exec 104|109 -- md5sum ..."`, and `md5sum` on the host itself for serv1). Same `inst` rule: live must equal the table, else STOP.
Order: 109 first (the two files the planner reads must exist before it looks), then serv1, then 104 (library, planner, guard, policy), then the checks.

**109** (`$STAGE` staged as in section 0; `inst` as above):

| repo path (`devtools-stacks/`) | host path | mode | live md5 | new md5 |
|---|---|---|---|---|
| `host-scripts/model-outcomes` | `/usr/local/bin/model-outcomes` | 0755 | 6e3fb6092bcfd9cee57c1786d2bc9d08 | d222cd19d3fcb7f47e5a58e448e00be9 |
| `host-scripts/canvas-agent-profiles` | `/usr/local/bin/canvas-agent-profiles` | 0755 | 9ea3a91622b5e0af5cd2d1b30a46288e | a19b66d12a58e05e0205a0a44040dd76 |

```
inst host-scripts/model-outcomes          /usr/local/bin/model-outcomes          0755 6e3fb6092bcfd9cee57c1786d2bc9d08 d222cd19d3fcb7f47e5a58e448e00be9
inst host-scripts/canvas-agent-profiles   /usr/local/bin/canvas-agent-profiles   0755 9ea3a91622b5e0af5cd2d1b30a46288e a19b66d12a58e05e0205a0a44040dd76
# run it once: it re-applies the agent profiles (idempotent) and PUBLISHES the condenser ceiling
canvas-agent-profiles | tail -8
cat /var/lib/review-server/room-window.json ; echo                                       # {"condenser_ceiling": <tokens>, "written": <epoch>}  (a number, not a key)
model-outcomes >/dev/null 2>&1; python3 -c 'import json,time; d=json.load(open("/var/lib/review-server/model-outcomes.json")); print(sorted(d)[:6], int(time.time()-d.get("written",0)),"s old")'
```

`canvas-agent-profiles` talks to the canvas at `http://localhost:8000/api` (its own `BASE`) and re-applies the profiles idempotently; its output ends with `[ok] room window <N> tokens -> /var/lib/review-server/room-window.json`
(a `[!!] room window not published` line means the rigcore release is not in `/usr/local/lib/free-llm` - run it after section 4). `model-outcomes` runs from its own timer (`model-outcomes.timer`; its unit files are not changed by this wave);
the last line above only checks the file it writes.

**serv1** (the Proxmox host, `192.168.1.152`, not a container):

| repo path (`devtools-stacks/`) | host path | mode | live md5 | new md5 |
|---|---|---|---|---|
| `host-scripts/litellm-usage-push` | `/usr/local/bin/litellm-usage-push` | 0755 (keep the live file's: `stat -c %a`) | 6806aa291e41b557c59081426f634a11 | c29de61e937a36ff9b4d0e5e2691790b |

`inst host-scripts/litellm-usage-push /usr/local/bin/litellm-usage-push <mode> 6806aa291e41b557c59081426f634a11 c29de61e937a36ff9b4d0e5e2691790b`. The new leg pulls `model-outcomes.json` and `room-window.json` from 109 and places them in
`/etc/litellm/` on 104 (renamed in, so the planner never reads half a file). Run the unit once by hand (`systemctl start litellm-usage-push.service` - it is the existing 15-minute unit) and read `journalctl -u litellm-usage-push -n 20`:
want `room-window.json carried ... (<n> bytes)` and `model-outcomes.json carried ...`, no `[!!]`.

**104**:

| repo path (`devtools-stacks/`) | host path | mode | live md5 | new md5 |
|---|---|---|---|---|
| `litellm/gateway_store.py` | `/etc/litellm/gateway_store.py` | 0644 | 61370351e2b8df103c8c3b26ed093884 | fa2affb088f41ddab696adcc5718fd3c |
| `litellm/model-plan` | `/usr/local/bin/model-plan` | 0755 | 20074fd224e966731a854cd57ab69a05 | d90a9d89cbc03a96550f4467f3efa774 |
| `litellm/model-guard` | `/usr/local/bin/model-guard` | 0755 | 1ac97ef0e830147e6c320d3a87a921d1 | 62486e7afae7f8192aa4cf1700f10895 |

`providers.yaml` and `providers.example.yaml` in the repo are NOT installed (the live registry `/etc/litellm/providers.yaml`, md5 `4cb74c58eb899286ed311230269e0297` on 2026-10-07, carries values `model-guard` wrote today).

```
exec 9>/run/model-plan.lock; flock -w 1700 9                      # a model-plan run takes up to 1500 s; the installer scripts of this repo take the same lock
inst litellm/gateway_store.py /etc/litellm/gateway_store.py 0644 61370351e2b8df103c8c3b26ed093884 fa2affb088f41ddab696adcc5718fd3c      # first: model-plan imports it and reads the new `room-window` store
inst litellm/model-plan       /usr/local/bin/model-plan     0755 20074fd224e966731a854cd57ab69a05 d90a9d89cbc03a96550f4467f3efa774
inst litellm/model-guard      /usr/local/bin/model-guard    0755 1ac97ef0e830147e6c320d3a87a921d1 62486e7afae7f8192aa4cf1700f10895
python3 -c 'import ast,sys; [ast.parse(open(p).read()) for p in sys.argv[1:]]' /etc/litellm/gateway_store.py /usr/local/bin/model-plan /usr/local/bin/model-guard
```

**The live policy: remove these keys by hand** (the repo's `providers.yaml` no longer carries them, but the live file is not the repo's). On the three room lanes `code`, `review`, `reasoning`, and ONLY there
(read 2026-10-07: lines 145-219 of the live file):

- `rating_category: agentic` (live lines 158, 183, 208) - `code` is judged on the coding rating now, `review` and `reasoning` on the general one;
- `min_quality: 55` (live lines 169, 194, 219) together with the `# auto: model-guard on 2026-10-07: nothing above 60 answered a full-size request; restore 60 when it does` comment line directly above each (168, 193, 218): the floor
  is a quantile of the pool that passes the hard checks now (`floor_quantile`, 0.25 for `code`, 0.5 for the others); a `min_quality:` here would pin it by hand and `model-guard` would go on rewriting it.

Keep: `plan`'s `min_quality: 55` and its comment, `fast`, `bulk`, `plan-paid`, `strong`, `last-chance` and every other key. `request_tokens: 70000` on the lanes may stay - the planner takes the larger of it and the room window - or be dropped by hand
on the same lanes; either is fine. One idempotent edit (backup first, YAML validated, nothing written if it does not parse):

```
cp -p /etc/litellm/providers.yaml /etc/litellm/providers.yaml.bak-codelane-20261007
python3 - <<'EOF'
import re, yaml
path = "/etc/litellm/providers.yaml"
lines = open(path, encoding="utf-8").read().split("\n")
out, tier = [], None
for line in lines:
    top = re.match(r"^  ([a-z][a-z-]*):\s*$", line)
    if top:
        tier = top.group(1)
    elif re.match(r"^\S", line):
        tier = None                                                # the next top-level key ends the tiers block
    if tier in ("code", "review", "reasoning") and (re.match(r"^    rating_category: agentic\s*$", line)
                                                    or re.match(r"^    min_quality: \d+\s*$", line)
                                                    or re.match(r"^    # auto: model-guard on ", line)):
        continue
    out.append(line)
text = "\n".join(out)
yaml.safe_load(text)                                               # raises, and nothing is written, if the edit broke the file
open(path, "w", encoding="utf-8").write(text)
tiers = yaml.safe_load(text)["tiers"]
print({n: sorted(k for k in tiers[n] if k in ("rating_category", "min_quality")) for n in ("plan", "code", "review", "reasoning")})   # plan: ['min_quality']; the three: []
EOF
flock -u 9
```

Then, read-only first (nothing is written by `--check`):

```
cat /etc/litellm/room-window.json; echo                                         # carried by serv1's litellm-usage-push: {"condenser_ceiling": N, "written": ...}
model-plan --check --no-verify | grep -E '^  (floor|evidence) |\[!!\]|Traceback' | head -20
```

Want: three lines `floor code|review|reasoning: derived <x>: the <q> quantile of <coding|overall...> on <n> routes that pass the hard checks (window <N>)` with `N` = the `condenser_ceiling` above (0.25 for `code`, 0.5 for the others), an
`evidence code:` line when `model-outcomes.json` names merged rooms, no `Traceback`. Then the usual `model-plan --apply` (preview) and, when its diff is wanted, `model-plan --apply --write`.
`model-guard` is run by its own timer and has no `--check`: after its next run, `grep -c 'auto: model-guard' /etc/litellm/providers.yaml` must not have grown, and none of `code`/`review`/`reasoning` has a `min_quality` again.

## Verification after everything (read-only)

- The `deploy_parity` of the rig-ops MCP, or `md5sum` of every row against the "new md5" column: all equal.
- `journalctl -u review-server --since '10 min ago' | grep -c 'not read'` is 0 (the unit is unchanged, so `DEFAULT_LANG` is still the live literal, equal to `/etc/rig.conf`).
- `ls /opt/stacks/oh-telegram/data/run-snapshots | wc -l` is the number `review-server` sees: a room dispatched from the panel leaves a `*.goal.json` there (C-smoke proved it once; every later panel room does it again).
- **Until the owner-timed `oh-telegram` recreate (section 5) the OLD bridge is still in memory**: the heirs and reviewers it opens keep running on the shared gateway key (no key of their own, attributed only by the
  spend header) and still ask the 240 s route - they get their own keys, and the 20 s wait, only after the recreate. Nothing is broken by that; it is the state `oh-telegram` has today.
- The tier 1+2 numbers for `7111e414` (archive: «fix: the review-server route deadline avoids a second literal of the…»): 4050 passed, 35 skipped, 0 failed (final HEAD `f1fa327a` (archive: «docs: install plan for the corrected wave 3 and the code lane (no…»), which differs from `7111e414` only in docs/) (`tests --ignore=tests/tier3`, 109 slot `w3b`, 2026-10-07).

## R. Rollback (per host; every file is backed up as `<file>.bak-flows-20261007`, the log is `/root/rig-bak/flows-20261007.log`)

- **109**: `. $STAGE/inst.sh; undo_all` restores every `inst` file (scripts, `rigconf.py`, the panel's static files, the three compose files, the two `server.py`, and section 8's `model-outcomes`/`canvas-agent-profiles`), then
  `systemctl restart review-server` (no unit was installed, so no `daemon-reload`);
  rigcore: `python3 $STAGE/devtools-stacks/rig-core/install --rollback --no-restart` (re-points `rigcore` at the previous release and restores `bridge.py`/`goal-watch.py` from their `.bak-<sha12>`), then restart `review-server`;
  `/etc/rig.conf`: `cp -p /etc/rig.conf.bak-flows-20261007 /etc/rig.conf`; the `.env` files: `cp -p` each `.env.bak-flows-20261007` back (the new names `PANEL_*` are harmless to the old stacks, so this is optional).
  Stacks: `docker compose up -d --build` in `conversation-mcp` and `snippet-mcp` after `undo_all`; `oh-telegram` recreates only in the owner's window (the old compose has no `/panel-token` mount).
  Start the timers stopped in section 3 (`rig-autodispatch.timer` only if C-smoke had passed or the old release is back).
  **Rooms created in the new-code window keep their own gateway keys and their goal records** (the C-smoke room, and any a person dispatched meanwhile): harmless to the old code, which ignores both, and the keys are
  still reaped with their rooms (`room_keys` sweep) - nothing to undo by hand.
- **104 code lane (section 8)**: `undo_all` on 104 restores `gateway_store.py`, `model-plan`, `model-guard`; the live `providers.yaml` keeps its `.bak-codelane-20261007` copy (`cp -p` it back); the files `room-window.json` and
  `model-outcomes.json` in `/etc/litellm` are ignored by the old planner. **serv1**: `undo_all` restores `litellm-usage-push`.
- **105**: `. $STAGE/inst.sh; undo_all` (the old `rigconf.py` comes back; nothing to restart).
- **104**: `. $STAGE/inst.sh; undo_all` (the three scripts come back, `/etc/litellm/rigconf.py` is removed - that order is what `tac` gives, so the scripts are restored before their lib goes), then `systemctl restart rig-api`.
