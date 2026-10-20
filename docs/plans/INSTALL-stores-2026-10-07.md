# Install plan - stores waves 1-3, 2026-10-07 (NOT executed)

Branch `integ-final`; the diff is `git diff --name-only origin/main HEAD` (164 files). Nothing in this plan has been run.
Every live md5 below was read read-only on 2026-10-07 (`ssh root@192.168.1.152 "pct exec 109|104 -- md5sum ..."`, `ssh root@192.168.1.247 md5sum ...`);
new md5s are computed from the checkout at the plan's commit. A live md5 of `(absent)` means the file is not on that path yet.

Stay in the repository only (no host path): `tests/**`, `docs/**`, `rig/*.py` one-off patch scripts, `rig/mcp/rig_ops.py` (runs from the checkout),
`devtools-stacks/rig-core/shared-copies.json`, `devtools-stacks/litellm/README.md`.

Revision 2 (after the independent pre-install review): the md5 columns below are the files of branch `integ-fixes` (the fixes of that review are in them); every
`new md5` must be re-read from the commit that is actually installed (`git show <sha>:<path> | md5sum`) - the staging step in section 0 refuses a file whose md5 is not the one
in the table.

## Order and why

0. **Pre-flight (read-only, the lead reviews the output)**: section P.
1. **109 shared libs** first: the new `rigconf.py` imports `envfile`, which imports `filestore`; most host scripts import `rigconf`.
2. **109 rigcore release** (the installer swaps the `rigcore` symlink, restarts `oh-telegram` and `review-server`, cycles the goal-watch timer). Needs the new `moves.json`.
3. **109 host scripts**, then their units.
4. **canvas hooks** (taken up by the next conversation; no restart).
5. **105** (section 6; small, and its script would fail on import without the libs): the trio `rigconf.py`, `envfile.py`, `filestore.py` into `/usr/local/lib` with an import smoke test run ON 105, then `sk-run`, `sk-traefik-route.py`.
6. **104** (section 5): timers stopped and idle, libs (`filestore.py` + `gateway_store.py` + `envfile.py` in one step), then the other libs, then bin scripts, import test with the proxy's own
   interpreter, `litellm-reload --now`, timers started.

Rollback for every host: section R (each host has its own).

## 0. Staging and the one installer function (all hosts)

Code comes from the COMMIT, never from the MEGA mirror (the owner's working tree). `SHA` is the commit that passed tier 1 + 2.
From WSL, one tar per host, extracted into a stage directory that nothing reads:

```
SHA=<the installed commit>
STAGE=/root/rig-stage-stores-20261007
git archive --format=tar $SHA devtools-stacks docs/core | ssh root@192.168.1.152 "pct exec 109 -- bash -c 'mkdir -p $STAGE && tar -x -C $STAGE'"
git archive --format=tar $SHA devtools-stacks docs/core | ssh root@192.168.1.152 "pct exec 104 -- bash -c 'mkdir -p $STAGE && tar -x -C $STAGE'"
git archive --format=tar $SHA devtools-stacks docs/core | ssh root@192.168.1.247 "mkdir -p $STAGE && tar -x -C $STAGE"
```

(`docs/core` is not needed by every host; the repo paths in the tables are relative to `$STAGE/devtools-stacks/`.) Then put the installer function on each host
(`$STAGE/inst.sh`, the same text on all three):

```
SUF=.bak-stores-20261007; STAGE=/root/rig-stage-stores-20261007; LOG=/root/rig-bak/stores-20261007.log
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

Every file an install replaces is copied first to `<file>.bak-stores-20261007` (the first copy is never overwritten, so a second run cannot lose the original), and
`/root/rig-bak/stores-20261007.log` lists what was replaced or created, which is exactly what `undo_all` reads. `bridge.py` is a single-file bind mount: the rigcore installer
(section 2) writes it in place and keeps its own `bridge.py.bak-<sha12>` / `goal-watch.py.bak-<sha12>`. The rule for every file stays: the live md5 must equal the "live md5" below,
else stop. Tier 1 + tier 2 must be green on the exact commit in a 109 slot before any of this.

## P. Pre-flight, read-only (the lead reads the output before anything is installed)

**P1. Goal records that would re-enter auto-handover.** The new code reads "ready to merge" from the gate's own answer (`merge_ok`); a record that has `merge_asked`, a green test and
an approved review but `merge_ok: false`, and is neither merged nor handed over, no longer counts as waiting for a person. Listing them (one line each: cid prefix, branch, task):

```
ssh root@192.168.1.152 'pct exec 109 -- python3 -' <<'PY'
import glob, json
for p in sorted(glob.glob("/opt/stacks/oh-telegram/data/run-snapshots/*.goal.json")):
    try:
        r = json.load(open(p))
    except Exception:
        continue
    if r.get("merge_asked") and r.get("test_green") and r.get("review_ok") and r.get("merge_ok") is False \
            and not (r.get("merged") or r.get("handed_over") or r.get("review_of")):
        print(p.rsplit("/", 1)[1][:8], r.get("branch"), r.get("task"), sep="\t")
PY
```

Run on 2026-10-07 it listed five records (`46776e81`, `4845b05b`, `55e3c847`, `7d08653d`, `9a484c74`). The lead decides for each: merge it, park it, or accept that it re-enters auto-handover.

**P2. The head diff the `paid_to_the_tail` floor would cause on 104.** The installed `model-plan` does not have that floor, so run the NEW one from the stage directory (after the
104 staging step above; nothing is installed). `--apply` without `--write` builds `/etc/litellm/config.yaml.proposed`, prints the lines
`<lane>: N paid deployment(s) moved behind free that may lead it; the lane is led by X (it was Y)` and the first 40 diff lines; the live config and the proxy are untouched.
`--no-verify` skips the live probe calls (no model is called); the plan lock is taken for the run, so do it when `systemctl is-active quota-replan model-guard` are `inactive`.

```
ssh root@192.168.1.152 "pct exec 104 -- bash -c 'cd $STAGE/devtools-stacks/litellm && cp ../host-scripts/envfile.py ../rig-core/rigcore/common/filestore.py . && PYTHONPATH=/etc/litellm python3 ./model-plan --apply --no-verify 2>&1 | tail -80'"
ssh root@192.168.1.152 "pct exec 104 -- bash -c 'rm -f $STAGE/devtools-stacks/litellm/{envfile.py,filestore.py}'"
```

(The script puts its own directory first on `sys.path` when `provider_map.py` is beside it - the staged `litellm/` directory has one - so the staged libs win over `/etc/litellm`;
the staged copies of `envfile.py` and `filestore.py` are removed again. `/etc/litellm/config.yaml.proposed` already exists on 104 - it is the planner's own scratch file and is overwritten.) The lead reviews every `(it was ...)` line before section 5 starts.

**P3. 104 state.** `systemctl is-active litellm`, `model-plan --verify` (installed version), `systemctl list-timers --all` saved to `/root/rig-bak/timers-before-stores-20261007.txt`.

## 1. 109 shared libs (`/usr/local/lib`)

109 holds an OLD `rigconf.py` in `/usr/local/lib/python3.13/dist-packages/` (md5 918d9bdf..., identical to origin/main's). Scripts that do a bare
`import rigconf` with no `sys.path.insert` (`oh-hooks-apply`, `oh-skills-lint`, `room_keys.py`, `shared-map-gen`, `shared-checkout-write-watch`) find it
there; scripts that insert `/usr/local/lib` first would find `/usr/local/lib/rigconf.py` (not on 109 yet). The new `rigconf.py` imports `envfile` from ITS OWN
directory, so a copy left in dist-packages would also need `envfile.py` + `filestore.py` beside it, and two copies drift. One location instead:

1. install the trio to `/usr/local/lib/` with `inst` (rows below, `. $STAGE/inst.sh` first):
   `inst rig-core/rigcore/common/filestore.py /usr/local/lib/filestore.py 0644 absent d730ed1948c2b182eb2a66c85bae64d0`,
   `inst host-scripts/envfile.py /usr/local/lib/envfile.py 0644 absent eca977980c7bcc21566c13f919002cce`,
   `inst host-scripts/rigconf.py /usr/local/lib/rigconf.py 0644 absent e6d9db71bf9f8a33551a8bded24756df`;
2. move the old copy away, and log it so `undo_all` brings it back (a stale copy in dist-packages would shadow the new one: `.pth` paths come after it):
   `D=/usr/local/lib/python3.13/dist-packages; mv $D/rigconf.py $D/rigconf.py$SUF && echo "replaced $D/rigconf.py" >> $LOG`;
3. `echo /usr/local/lib > $D/rig-lib.pth && echo "created $D/rig-lib.pth" >> $LOG` so the bare imports find `/usr/local/lib/rigconf.py`;
4. verify from `/`: `python3 -c 'import rigconf; print(rigconf.__file__, rigconf.get("PROJECTS_ROOT"))'`, and `python3 /usr/local/lib/envfile.py get /etc/rig.conf PROJECTS_ROOT`
   (`oh-provision` already calls `python3 /usr/local/lib/envfile.py set ...`; that file does not exist on 109 today).

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `rig-core/rigcore/common/filestore.py` | `/usr/local/lib/filestore.py` | (absent) | d730ed1948c2b182eb2a66c85bae64d0 |
| `host-scripts/envfile.py` | `/usr/local/lib/envfile.py` | (absent) | eca977980c7bcc21566c13f919002cce |
| `host-scripts/rigconf.py` | `/usr/local/lib/rigconf.py` | (absent) | e6d9db71bf9f8a33551a8bded24756df |
| `host-scripts/rigconf.py` | `/usr/local/lib/python3.13/dist-packages/rigconf.py` | 918d9bdfbe04e114250fbbb03b5bdc10 | e6d9db71bf9f8a33551a8bded24756df |

(last row: the OLD file, moved away in step 2 once the new copy is in place; the "new md5" shown there is the new file`s md5, which `/usr/local/lib/rigconf.py` must have.)

Other libs on 109:

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `host-scripts/room_keys.py` | `/usr/local/lib/free-llm/room_keys.py` | 7a521a0fa15ca4dbd2f72389cfc482f3 | c2faa914e47e29db90287525d193b8c8 |
| `host-scripts/oh-suffix-patch.py` | `/usr/local/lib/oh-suffix-patch.py` | 68bbebf0d3fa3075ba5d3c25d370ff28 | a7f1145dbb96af3d2962577075712eae |

## 2. 109 rigcore release + bridge / goal-watch

Use the idempotent installer, not hand copies: `devtools-stacks/rig-core/install --ref <sha> --source-tar -`, fed over ssh with
`git archive --format=tar <sha> devtools-stacks/rig-core devtools-stacks/oh-telegram/bridge.py devtools-stacks/oh-telegram/goal-watch.py` (its docstring).
The installer itself is the staged copy (section 0): `python3 $STAGE/devtools-stacks/rig-core/install --ref $SHA --source-tar -`. It backs up `bridge.py` and `goal-watch.py` as
`<file>.bak-<sha12 of the outgoing release>` (here `...bak-3f214537d3c5` (archive: «actions: one reader of a run's answer (rigcore/actions/result.py)…»)) when it replaces them, and `--rollback` restores both (section R).

**Lock names change in this release** (`.task-topics.lock` becomes `task-topics.json.lock`, `.task-parks.json.lock` becomes `task-parks.json.lock`): a process of the old release
and one of the new would lock two different files for one record and lose each other's write. So no process of the old release may be running when the symlink swaps. The installer
stops `goal-watch.timer` only; also stop `rig-autodispatch.timer`, and wait until both SERVICES are inactive (a timer being stopped does not stop a run in flight - on 2026-10-07
`rig-autodispatch.service` was `activating`). Exact sequence, block A on 109 (inside `pct exec 109 -- bash`), block B from WSL, block C on 109:

```
systemctl stop goal-watch.timer rig-autodispatch.timer
for i in $(seq 1 120); do
  busy=$(systemctl is-active goal-watch.service rig-autodispatch.service | grep -cE '^(active|activating|deactivating|reloading)$')
  [ "$busy" = 0 ] && break; sleep 5
done
[ "$busy" = 0 ] || { echo "STOP: a run is still in flight after 10 minutes"; systemctl status goal-watch.service rig-autodispatch.service --no-pager | head -20; exit 1; }
pgrep -af 'goal-watch|rig-autodispatch' | grep -v pgrep || echo "no process of the old release is running"
```

Block B, from WSL (the installer cycles `goal-watch.timer` itself and restarts the container and `review-server`):

```
git archive --format=tar $SHA devtools-stacks/rig-core devtools-stacks/oh-telegram/bridge.py devtools-stacks/oh-telegram/goal-watch.py \
  | ssh root@192.168.1.152 "pct exec 109 -- python3 $STAGE/devtools-stacks/rig-core/install --ref $SHA --source-tar -"
```

Block C, on 109:

```
systemctl start rig-autodispatch.timer goal-watch.timer
```

(The bridge is a container the installer restarts after the swap, so it is not part of the wait.) If block A stops the install, nothing was changed and the timers are started
again with `systemctl start goal-watch.timer rig-autodispatch.timer`.

Live release: `/usr/local/lib/free-llm/.rigcore-releases/3f214537d3c5` (archive: «actions: one reader of a run's answer (rigcore/actions/result.py)…») (symlink `rigcore`). Its precheck compares each live module with that release's MANIFEST;
the "live md5" column below is the MANIFEST value. `common/filestore.py`, `common/counters.py`, `common/lanepause.py`, `common/mailbox.py`, `common/taskfile.py`,
`panel/stores.py` are NEW modules (no live md5). The installer stops `goal-watch.timer`, writes `bridge.py` in place, re-points the symlink, restarts `oh-telegram`
and `review-server` (panel.* changed), starts the timer and checks `docker logs --since 2m oh-telegram` for a Traceback. `bridge.py` and `rigcore` must come from the
SAME ref: a bridge from this branch on the old release (or the reverse) fails on the renamed `taskfile` / `state` names.

| rigcore module | live md5 (release 3f214537d3c5 (archive: «actions: one reader of a run's answer (rigcore/actions/result.py)…»)) | new md5 |
|---|---|---|
| `common/checkplan.py` | f2f86ef4aebe3bc9f391dcd8436d7995 | b1aa4634619d3cf990b69c9eef12293d |
| `common/config.py` | 793a8cda9754b953b959ef2bf9d007f5 | 3c5f58f364ebf2d3bdc481579254b759 |
| `common/counters.py` | (absent) | 56064b4c47f634c3d9b95c70788d2ff8 |
| `common/filestore.py` | (absent) | d730ed1948c2b182eb2a66c85bae64d0 |
| `common/ladder.py` | 9f921bb599eb0d6a460185f0cd428f91 | 09be34869e1f06beb4c6dca977268f0a |
| `common/lanepause.py` | (absent) | cf0abb1616ae986704c6b97d66e39fc4 |
| `common/mailbox.py` | (absent) | 37cfbdafaf76ccb8a7e3fe4aee71602e |
| `common/parked.py` | c5b04f9f2eb8350f0633cc3e0ff3bbfa | ddb4b8b9501497005bcf9238422f6d31 |
| `common/roomburn.py` | 012777cf0250603fe7ebad80f4a5043a | 00dfb15d66642ac8346086de0988d6b6 |
| `common/settings.py` | ed0d212be6fdff6f982b0cdd5449c74d | c4cf0ac8b1c47a7585cb055df6d8d206 |
| `common/state.py` | 25bfa1b86dceeb7dedc71d89c96b3e13 | 214472b82774c90937171a0c165a28bc |
| `common/taskfile.py` | (absent) | 5d9a6852bb397e589cb8332be0d57bf1 |
| `common/text.py` | cbde3df35f4afbc09758be2342a9686a | 37f58e6ef014e44ce4aeeff90de87a6d |
| `dispatch.py` | e76cb4e41803f5f69c04f8ceaba7ae5c | ba256ff83a317ae4aaad147e7f151de9 |
| `git.py` | 56f86517bbe76a99589619543b83367e | c4d1754a7ffec5e6845a28b6c624168c |
| `handover.py` | cf8bf20e06a76de8d3c7d614728f20b9 | a1c002fcaa9569ca785b42125f54560e |
| `merge/conflicts.py` | 051b534bc106cf8dc0c8f46ef2892b91 | 07e4193e6bc3a446cc1204ea8c0fc683 |
| `merge/finish.py` | 4cd05d9105baa14e5379eca74c348964 | d7cee5a4512b4bc518099c7e41bbb592 |
| `merge/policy.py` | 7bdc957b4430f0d560e80e978b88d36e | 99d543652ccfb98a832e578ee553caa5 |
| `notify.py` | bca1c4dd19058e3739405d49b9e7a352 | f002afcaa9d8da723ea6dcee69d34c87 |
| `panel/decisions.py` | e1d99a785f6e63770763de9b80c957fa | 830ad5007b1f13b68d4022c7424a1354 |
| `panel/mcp_demos.py` | 26082b9fe8a50385ba31ad948f86d48b | e982a3a9a9e383d63dbcb29c63a970d3 |
| `panel/models.py` | e2b730d48c923db9b2a1fbb743405da7 | 160c101fdfa391ef916c53b109a9d08c |
| `panel/notices.py` | 72c579f15f2464ff17a16fda40037188 | 6d86b304ee0f1b0ca6b047fca800d026 |
| `panel/now.py` | a7ba97cc5d052b06c29f69253b5e4f16 | 4d7cea1caa2c85051151e62f81018a01 |
| `panel/providers.py` | 26b0650dc72d49e19b69804421bc1326 | 6cb979453d89d1b6be4459a00dce58e8 |
| `panel/settings.py` | 5a59470a3b01447e3eee1550c3547757 | f3a3651bb1a09fac2b475c293ad976f9 |
| `panel/states.py` | 01f395e727a47239422491467a4c8751 | 7ac9299fdbf248314577f8f4dab9a7bc |
| `panel/stores.py` | (absent) | 8eebb5bd72d36359f6906d86b707f899 |
| `panel/taskfile.py` | c4377f09da0b2524c472144b263a76e5 | c0f93e2d31d0ddf13659ac65f3c3aa6b |
| `panel/taskpage.py` | 20176b8a974fbc5d1551c17dfb020c61 | b4e280f40752f24b6becae0c6bb485ce |
| `records.py` | f4ecda24aa17ef88c8d9d7816833fa37 | 3fc74ee5be4c2f884b5ffa77b288a89e |
| `review/anchors.py` | 40dcd62a8324574ee54f07abac66ffbc | dfea43795b9cbf2b7a2a8fa936d61617 |
| `review/arbiter.py` | 57471d7e4bafbbdcc6c439176c7ad582 | e7fdff899bdeec0339da845b4503d4c6 |
| `review/brief.py` | d870676699bc4b4fd1d222c09cee4d0d | 36828674fbc7b0e6935a9595c3ca7444 |
| `review/reviewer.py` | 5f060d6dd196930b09875fc2240ac0ec | 1b2233deb795c1e2d2a34e0b3b74fa76 |
| `review/sweeps.py` | e4f4030a1dcb56659881e417bfa81ed9 | 51f205bd816c4ad633cd661722b71b33 |
| `room.py` | a5bb1d5f0ffbd0d26a25c2f2c90d92ad | b9bd66569139fa897a1916ebaac11255 |
| `scout.py` | e4b9702d8f5f42fe393407f8f0aa08ed | a8c59fd6cca94385a6ac8a56e870f486 |
| `split.py` | 9d2eea44ab1c51d7e7965b29f6da62ee | 29a01bdabfc8cbd9be23c1ec94348fb7 |
| `topics.py` | abf89282930acdbd9abdaecc6d705e69 | c3542b1a677ea55533440b9a5182cf57 |

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `rig-core/moves.json` | `/usr/local/lib/free-llm/.rigcore-releases/3f214537d3c5/moves.json` (archive: «actions: one reader of a run's answer (rigcore/actions/result.py)…») (the installer stages a new release beside it) | 48edda03be3319403dad28a27191f4b2 | 219a749083a68879708126f60b9bfb00 |
| `oh-telegram/bridge.py` | `/opt/stacks/oh-telegram/bridge.py` (bind mount, `/app/bridge.py`) | aef7a58aac8e9d27aa1f0a7608e935bf | 5a996dcd8ec556b1eab34e379aff16c6 |
| `oh-telegram/goal-watch.py` | `/data/tools/goal-watch.py` in container `oh-telegram` | b7a23781d21cbf286fd019711226c0ec | d4d8d5d7ec82bdb7ddd1228a5dac81f9 |

## 3. 109 host scripts and units

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `host-scripts/review-server` | `/usr/local/bin/review-server` | 9ef4e6b295b9e0d6f8f4c75ba09fe8a6 | bf80c38d3020417eda5e3b62571fcba3 |
| `host-scripts/rig-autodispatch` | `/usr/local/bin/rig-autodispatch` | 6d805b79bf264539fd5516b2fa26daf5 | eb55a14ca8339dd5cd66f097bc9e90fe |
| `host-scripts/rig-overseer` | `/usr/local/bin/rig-overseer` | b165ba282f1e10ec07dba33f8c304565 | 82d371b91bb4aefe14f4de350a168a9d |
| `host-scripts/rig-stale-holds` | `/usr/local/bin/rig-stale-holds` | e2d3666fbdf94c6bac985a4e5f76c4a7 | 8de87b49e7995b771277928909bca368 |
| `host-scripts/room-failures` | `/usr/local/bin/room-failures` | a7b79acec1bf415dade9a0fcafda364f | 7ea9492aa9319e0470455651dff702d0 |
| `host-scripts/room-outcome-audit` | `/usr/local/bin/room-outcome-audit` | 8420ccc683d39f00c0721db61d68227f | 29695607ad9d1b1953ff6f813df836c5 |
| `host-scripts/task-forge` | `/usr/local/bin/task-forge` | cdf0aba64a5896be7ac198e202dade75 | ae4d9c0ad4983eed21407f24b5ef78c6 |
| `host-scripts/model-outcomes` | `/usr/local/bin/model-outcomes` | 5516e9419592f25f036a2f517c0201b6 | 6e3fb6092bcfd9cee57c1786d2bc9d08 |
| `host-scripts/canvas-lane-follow` | `/usr/local/bin/canvas-lane-follow` | 2409db9373e7109e9197e72c8c8da1a3 | b7d29a270712e7d8877153471972a6b0 |
| `host-scripts/canvas-llm-profiles` | `/usr/local/bin/canvas-llm-profiles` | d2f7f64a9901f350731f6eed884f67c8 | 3472fabaaa58993bb49819d715538618 |
| `host-scripts/canvas-mcp-servers` | `/usr/local/bin/canvas-mcp-servers` | e21b279b22bc5f1c80a112c26307118a | 5d18bd75f20650cdaa00a8b15ed8fcf9 |
| `host-scripts/project-map` | `/usr/local/bin/project-map` | aac84edc69fdcc121fae57dc24c68526 | 8ff470647dec38e29cf437847e53381b |
| `host-scripts/project-notes-publish` | `/usr/local/bin/project-notes-publish` | 96a67e3d6de49b5fc236925171015e2c | 959b5c0d9a7dc331ab6394912d12aaea |
| `host-scripts/oh-provision` | `/usr/local/bin/oh-provision` | 18b42457dcf2ad8fea76a2e2aecc851c | 8a730bf872fd7550b70d736ca3e4ff8d |
| `host-scripts/sk-worktree-rooms` | `/usr/local/bin/sk-worktree-rooms` | a5d48e2ef8935be8cc0d27f7108febc9 | db5ab2650829dda18366ef7f35657cb4 |
| `host-scripts/rig-stack-env` | `/usr/local/bin/rig-stack-env` | (absent) | defb634c0e69091824c32b6b90bb60b2 |
| `host-scripts/oh-topology-skill` | `/usr/local/bin/oh-topology-skill` | (absent) | bff5ccf912619865b00dfea7897e27be |
| `review-panel/pages/projects.html` | `/usr/local/share/review-panel/pages/projects.html` | 212bd0eb4b51d681458ee5ecafd1bf78 | 9f87f5dc486168975ffccefffb9a7b32 |

`rig-stack-env` and `oh-topology-skill` are absent from `/usr/local/bin` on 109 (run from the mirror by `oh-provision`): leave them in the mirror unless that is changed on purpose.
`sk-worktree-rooms` has no unit in this branch (its `.service`/`.timer` deletions are uncommitted changes of the main checkout, not part of this diff): it is called by other scripts, nothing to restart.

Units: `review-server` is restarted by the rigcore installer (restart it again if the script copy comes after). `rig-autodispatch`, `rig-overseer`, `rig-stale-holds`,
`room-outcome-audit`, `canvas-lane-follow` are timer-driven one-shots: no restart, the next tick runs the new file. Do not replace `rig-autodispatch` while its service is
`activating` (a run in flight; it was at the time of this reading) - wait for `inactive`. `rig-autodispatch` and `review-server` import `rigcore` and `rigconf`: steps 1 and 2 first.
Install each row with `inst` (section 0), e.g. `inst host-scripts/review-server /usr/local/bin/review-server 0755 9ef4e6b295b9e0d6f8f4c75ba09fe8a6 bf80c38d3020417eda5e3b62571fcba3`.
Afterwards `rig/panel-smoke` against the live panel. Do NOT run `oh-provision` as a "dry run" to place anything: it installs from the MEGA mirror, which is the owner's working tree and not
this commit, and a dry run installs nothing at all. The canvas-hooks `filestore.py` is installed by hand from the commit in section 4.

## 4. Canvas hooks mount (`/root/.openhands-canvas/hooks`)

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `rig-core/rigcore/common/filestore.py` | `/root/.openhands-canvas/hooks/filestore.py` | (absent) | d730ed1948c2b182eb2a66c85bae64d0 |
| `canvas-workspace/skill-on-tool.py` | `/root/.openhands-canvas/hooks/skill-on-tool.py` | 5b819bc27b5477789856e93d85cad5d2 | 6996f31b19ef1664619d26a21033878e |
| `canvas-workspace/obs_trim.py` | `/root/.openhands-canvas/hooks/obs_trim.py` | 44794c47f011e629202ca772909559cb | ec6e7c39f2ca752fb8e10d88610fca44 |

`skill-on-tool.py` loads `filestore.py` by path from its own directory and degrades when it is missing, so install `filestore.py` first.

Install these by hand from the commit with `inst` (section 0, on 109), md5-checked, NOT through `oh-provision`: it installs from the MEGA mirror (the owner's working tree, which is not this commit)
and a dry run installs nothing, so "run `oh-provision` as a dry run" never places `hooks/filestore.py`. Use `inst rig-core/rigcore/common/filestore.py /root/.openhands-canvas/hooks/filestore.py 0644 absent d730ed1948c2b182eb2a66c85bae64d0`,
then the two hook rows the same way. `oh-hooks-apply` (which registers hooks, not their bytes) is not needed. A running conversation keeps the old hook until it is re-opened.
The next real `oh-provision` run (by the owner, from the mirror) will copy the mirror's `filestore.py` over this one; the md5 check in section "Verification" catches a mirror that has drifted from the commit.

## 5. LXC 104 (gateway)

Libs go to `/etc/litellm/` (the proxy's import path; the scripts look for `gateway_store.py` beside themselves, then `/usr/local/lib/free-llm`, then `/etc/litellm`). New on 104:
`filestore.py`, `gateway_store.py`, `envfile.py` (`model-setup` and `provider-apply` search `/usr/local/lib`, then `/etc/litellm`). Nothing on 104 references `gateway_store` today: the libs and
scripts that import it are the ones in the table below, and they all arrive in this one step, so no live file expects it before it is installed. Install `filestore.py` +
`gateway_store.py` + `envfile.py` FIRST and together (`gateway_store` imports `filestore` by bare name from its own directory); then the libs that import `gateway_store` (`quota_state`,
`quota_gate`, `plan_limits`, `strip_thinking`, `cooldown_bound`, `copilot_quota`, `capability_carry`, `last_chance_gate`, `lead_gate`), then `/usr/local/lib/free-llm/{rating_match,tool_probe}.py`,
then `/usr/local/bin/*`. Every row is installed with `inst` (section 0; libs mode 0644, `/usr/local/bin` mode 0755), on 104, in table order; a `STOP` at the first row changes nothing, a `STOP` later
means run section R (104) before anything else. The proxy runs on `/root/.local/share/uv/tools/litellm/bin/python` (Python 3.12.12; `/root/.local/bin/litellm` is the uv tool's entry
point, there is no pipx venv) with `PYTHONPATH=/etc/litellm` and imports the libs only at start, so replacing files under it is safe until the reload; the reload is the last step.

**5.1 Stop the timers and wait for their services (the rig's timers run the scripts being replaced).** The set is read from the live host, not typed: every active timer except the
operating system's own. On 2026-10-07 that was 22: `litellm-snapshot model-refusals last-chance-scrub model-health quota-replan rig-health quota-watch model-repair model-guard
model-daily-cap rig-stale-holds model-watch model-prune rig-backup model-widen model-deny-recheck litellm-unpin model-autoroute-check model-bench-refresh model-guard-sweep
model-autoroute-apply rig-backup-verify` (the repo's own units are `last-chance-scrub` and `quota-replan`; the rest are live-only units).

```
mkdir -p /root/rig-bak
systemctl list-timers --no-legend | grep -o '[A-Za-z0-9@._-]*\.timer' | sort -u \
  | grep -Ev '^(apt-daily|apt-daily-upgrade|dpkg-db-backup|logrotate|systemd-tmpfiles-clean|man-db|e2scrub_all|fstrim|wtmpdb-rotate)\.timer$' > /root/rig-bak/stopped-timers-stores-20261007.txt
wc -l /root/rig-bak/stopped-timers-stores-20261007.txt; systemctl list-timers --all --no-pager > /root/rig-bak/timers-before-stores-20261007.txt
xargs -a /root/rig-bak/stopped-timers-stores-20261007.txt systemctl stop
for i in $(seq 1 180); do
  busy=0
  for t in $(cat /root/rig-bak/stopped-timers-stores-20261007.txt); do
    case $(systemctl is-active "${t%.timer}.service") in active|activating|deactivating|reloading) busy=$((busy+1)); echo "still running: ${t%.timer}.service";; esac
  done
  [ "$busy" = 0 ] && break; sleep 5
done
if [ "$busy" != 0 ]; then echo "STOP: a service is still running after 15 minutes - nothing was changed"; xargs -a /root/rig-bak/stopped-timers-stores-20261007.txt systemctl start; exit 1; fi
pgrep -af 'model-|quota-|provider-|last-chance|rig-health|litellm-(snapshot|unpin)|oh-model' | grep -v pgrep || echo "no rig script is running (a hand-run one would show here)"
```

(`quota-watch.service` was `activating` on 2026-10-07 - it is a minutes-long one-shot; the loop waits for it. Daemons that are not in the table - `rig-api`, `litellm-memory-watch`, `litellm-engine-watch` - are not touched.)

**5.2 Install** every row below with `inst`, libs first (table order).

**5.3 Import every proxy callback module with the proxy's own interpreter, BEFORE the reload.** The callbacks are read from the live `config.yaml` (`litellm_settings.callbacks`; on 2026-10-07:
`lead_gate, last_chance_gate, strip_thinking, lane_wait, cooldown_bound, local_window, stream_deadline, chain_deadline, quota_gate`, each `.handler`) plus the stores libs the bin scripts load.
A failure here means the reload must NOT happen: run section R (104).

```
PY=/root/.local/share/uv/tools/litellm/bin/python
cd /etc/litellm && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/etc/litellm $PY - <<'PYEOF'
import importlib, sys, yaml
callbacks = yaml.safe_load(open("/etc/litellm/config.yaml"))["litellm_settings"]["callbacks"]
bad = []
for dotted in callbacks:
    module, attr = dotted.rsplit(".", 1)
    try:
        getattr(importlib.import_module(module), attr)
    except Exception as exc:                                  # noqa: BLE001
        bad.append("%s: %s: %s" % (dotted, type(exc).__name__, exc))
for module in ("gateway_store", "quota_state", "plan_limits", "copilot_quota", "capability_carry", "envfile", "filestore"):
    try:
        importlib.import_module(module)
    except Exception as exc:                                  # noqa: BLE001
        bad.append("%s: %s: %s" % (module, type(exc).__name__, exc))
print("\n".join(bad) or "OK: %d callbacks and the stores libs import" % len(callbacks))
sys.exit(1 if bad else 0)
PYEOF
echo "import test exit: $?"
for f in $(awk '{print $2}' /root/rig-bak/stores-20261007.log | grep '^/usr/local/bin/'); do head -1 "$f" | grep -q python && { python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read())' "$f" || echo "SYNTAX $f"; }; done
```

**5.4 Reload and verify**, only when 5.3 printed `OK` and no `SYNTAX`: `litellm-reload --now`; then `systemctl is-active litellm`, the query-engine RSS, `/v1/models` lane membership against
the P3 reading, `model-plan --verify` (clean), no `gateway_store:` line on stderr in `journalctl -u litellm --since -10min`.

**5.5 Start the timers**: `xargs -a /root/rig-bak/stopped-timers-stores-20261007.txt systemctl start`, then `systemctl list-timers --all --no-pager` lists the same timers as `/root/rig-bak/timers-before-stores-20261007.txt` (only the times differ). Timers are started also after a rollback (section R).

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `rig-core/rigcore/common/filestore.py` | `/etc/litellm/filestore.py` | (absent) | d730ed1948c2b182eb2a66c85bae64d0 |
| `litellm/gateway_store.py` | `/etc/litellm/gateway_store.py` | (absent) | 61370351e2b8df103c8c3b26ed093884 |
| `host-scripts/envfile.py` | `/etc/litellm/envfile.py` | (absent) | eca977980c7bcc21566c13f919002cce |
| `litellm/capability_carry.py` | `/etc/litellm/capability_carry.py` | df0ff3a063f16a0f0f0b0e070b61bab7 | 8d91532490781b0cd8705fa602627311 |
| `litellm/cooldown_bound.py` | `/etc/litellm/cooldown_bound.py` | be549ea8665472a5b0bf3243aa24d0e4 | 146a00160dd0bced820e970bf8b38c61 |
| `litellm/copilot_quota.py` | `/etc/litellm/copilot_quota.py` | f39efc4f307b39665f1ecf05ec311690 | 4dee80cd499cfbe3ae012eddb014a3d4 |
| `litellm/last_chance_gate.py` | `/etc/litellm/last_chance_gate.py` | 4b60d7cfd894202cdd125a2192031049 | a82af89250157d4edb8efd71a5f13699 |
| `litellm/lead_gate.py` | `/etc/litellm/lead_gate.py` | 67eb4de490cae206155685baca24d01d | c0ebfe9009b1ca62747c62e88cf701dc |
| `litellm/plan_limits.py` | `/etc/litellm/plan_limits.py` | 2522115435a16dfb6ae2c77f0fc433b6 | 74a22937874c4be55c89acf7ca822a35 |
| `litellm/quota_gate.py` | `/etc/litellm/quota_gate.py` | 10509ad5dad171b30739a24bc3808f51 | 4b1f4770fb6b9520238d0624f916015b |
| `litellm/quota_state.py` | `/etc/litellm/quota_state.py` | bfdbd227f1481354737e90cd992d4c3a | 609028444d8a675ae8bc7cee2a8f6629 |
| `litellm/strip_thinking.py` | `/etc/litellm/strip_thinking.py` | 5b03a115a96934cf4b28595a4212a6b4 | ceb93df76bd6bbdb2a806fa3951f058c |
| `litellm/rating_match.py` | `/usr/local/lib/free-llm/rating_match.py` | f3ee16c1c30808530ec0326d352ab6a7 | 5694daf521420119fedf11818e29565a |
| `litellm/tool_probe.py` | `/usr/local/lib/free-llm/tool_probe.py` | d90c2a8687f71e621516faa3e8830687 | 36edadf8066ea8ec7faca7857ce5ba26 |
| `litellm/chain-audit` | `/usr/local/bin/chain-audit` | e582d6409cdd3185608d0f3171dc7ef2 | 0a2bf967663c5d71f8fa46b750a951e1 |
| `litellm/last-chance-scrub` | `/usr/local/bin/last-chance-scrub` | d53322bf9cb8d4555a58c7d39b79b9a5 | 185ed62920b70a5731710ded42d837a2 |
| `litellm/litellm-reload` | `/usr/local/bin/litellm-reload` | e1fce66999e86e538c735f06dddc3b43 | edc0ad34dd5697a4985fc8770b71e811 |
| `litellm/litellm-unpin` | `/usr/local/bin/litellm-unpin` | adcac910ec18778dfef150abbc19ec6e | 4d21e02354a9b366f4396f5ae68e17ac |
| `litellm/model-advise` | `/usr/local/bin/model-advise` | d0ee805581f44f64e0ddaa2df58eaada | c43b1ad23237a2a577ec419135278eb8 |
| `litellm/model-autoroute` | `/usr/local/bin/model-autoroute` | 7b5ac5d5c6fe1b6235901a0739cff54a | 0fef952ddf0e20bf624f4225a0d02d44 |
| `litellm/model-bootstrap` | `/usr/local/bin/model-bootstrap` | (absent) | faae803b7dd176ea1bcfe377a022f60a |
| `litellm/model-budget` | `/usr/local/bin/model-budget` | 1a5922018ec4ca3206ca3597da04bd8c | ff8b5a925c4bda6b9e870199ef86f4a7 |
| `litellm/model-catalog` | `/usr/local/bin/model-catalog` | 25090c46894e88cf580df12dc0ab5ad3 | c343b3983555aae34f64bc5dc17513d7 |
| `litellm/model-context-bench` | `/usr/local/bin/model-context-bench` | d473026360c643b908b754ba87564245 | 5ce6f5c2db07f00a7d34d392a1cd691f |
| `litellm/model-cooldowns` | `/usr/local/bin/model-cooldowns` | 68e80687833f872aca69bf44d706e51b | 7efd803aee223f98e642eadca58e2b6a |
| `litellm/model-daily-cap` | `/usr/local/bin/model-daily-cap` | 58c5e5d8d9f3f37dddd2aac883e7f6b1 | 83a06aaca6dd4a98eee4f3098f541301 |
| `litellm/model-guard` | `/usr/local/bin/model-guard` | e5e11623982eff826bf79f7fa038f304 | 1ac97ef0e830147e6c320d3a87a921d1 |
| `litellm/model-health` | `/usr/local/bin/model-health` | 611d5662a0bee64feb2e9fa21209bc74 | 60e13526f6a084c4ba43326657bfbdc0 |
| `litellm/model-plan` | `/usr/local/bin/model-plan` | c1d74ef7fd8a6e0215ac79663799360c | d90a9d89cbc03a96550f4467f3efa774 |
| `litellm/model-probe` | `/usr/local/bin/model-probe` | 097a9d0ab26e80271e1b54bfd7724efc | 3b0e50511cd23c2603dba7ea114d1261 |
| `litellm/model-prune` | `/usr/local/bin/model-prune` | 25dad63b7444b36d5300d5c17313a3e1 | f15a43594d684636dceb86ede9614794 |
| `litellm/model-refusals` | `/usr/local/bin/model-refusals` | 912af225ffde5e63cf1a273951568724 | 6caaff4bc289e1b36c3028a943e082f4 |
| `litellm/model-reliability` | `/usr/local/bin/model-reliability` | 1226c344b449cc36083b4e0a80eafc9a | c8bda7b8b5abadd851b624e46f36733e |
| `litellm/model-repair` | `/usr/local/bin/model-repair` | d6e9d9b762dc0f975e56c5aebf5a6566 | 42d5caac39298866dea4c03b6dda48b9 |
| `litellm/model-score` | `/usr/local/bin/model-score` | f37d58ba45cd9f61c32e45c2d774469d | 0ce23337b1c143841327aea0f497e564 |
| `litellm/model-setup` | `/usr/local/bin/model-setup` | 25a2a4bccda104894adc5344a7b41597 | 09dfd1aa5615ef1ef80ede5aa4e53ffe |
| `litellm/model-usage-json` | `/usr/local/bin/model-usage-json` | ade45a752c7f715793c1da1d1c617692 | 620a70d3b45b5ca0a777583bec6f6fcb |
| `litellm/model-value` | `/usr/local/bin/model-value` | 6f7e60c6cc1c4d6c4d8863924013f312 | 3054d3b0bd0578d3a8ec0ca3f0003ef7 |
| `litellm/model-watch` | `/usr/local/bin/model-watch` | 607a14dffbd5be72132b2e699270b259 | 1f4ef7c17ea7d53399e3f384dda70f69 |
| `litellm/model-widen` | `/usr/local/bin/model-widen` | 34c057dcabdd98e6a171853d1e3e5873 | adafd067631a9f396d625ec05fa537bc |
| `litellm/nim-triage` | `/usr/local/bin/nim-triage` | 62a79a084619d643bd78ac06fff1b617 | 15251b209f6b729e08d688c85c6c4548 |
| `litellm/oh-model-audit` | `/usr/local/bin/oh-model-audit` | 0d9535676aacc00fbc723a45a6948360 | 4bfd5e99d2c4e9c0d5d56bcd569bf4bb |
| `litellm/oh-model-bench` | `/usr/local/bin/oh-model-bench` | 81f651668c376ddff21e28701b703e8b | c3507a700cadccfeefa671c889853912 |
| `litellm/openrouter-tools-declared` | `/usr/local/bin/openrouter-tools-declared` | 37bf7d3e21369442f5ab1c108c8eba8d | f134c4e4aa3f0644516b5fd535e11a80 |
| `litellm/provider-apply` | `/usr/local/bin/provider-apply` | b301d7855cbd73810010e3c9f7870d45 | 35ddc21ea4582dc7466110ef6d1a5d18 |
| `litellm/provider-discover` | `/usr/local/bin/provider-discover` | 0b22d56736afe4a2ccc49eef7398ab80 | 2a78b0758f91b202a8907b7f401ef669 |
| `litellm/provider-state` | `/usr/local/bin/provider-state` | 5d3552a20e11d9c1f6fd1a4715285eed | 7840e3f878c297411c529da393136387 |
| `litellm/provider-upstream` | `/usr/local/bin/provider-upstream` | (absent) | f4d9a17f2425ee5ac8c7081129368c2c |
| `litellm/quality-index-build` | `/usr/local/bin/quality-index-build` | db97e68dba0a75bed457556e64d83818 | 3bc639a7a9160b3c53646728075e8bfd |
| `litellm/quota-replan` | `/usr/local/bin/quota-replan` | 35d5ed642ff1311e1c53fe7544ad72b2 | dcf6a468e5f74ec08fda411884c44ae7 |
| `litellm/quota-watch` | `/usr/local/bin/quota-watch` | 956ad43d89a4c7b4f255e39c8fb511c3 | 5b5c1b1a3f4108baac7c6c031b3659bc |
| `litellm/rig-health` | `/usr/local/bin/rig-health` | da524def91d99bd215f57964ad346d39 | ebdb57141ea6c6d1607af3074e8455ca |
| `litellm/rig-run` | `/usr/local/bin/rig-run` | 60331aea6454d95417f92b023a281100 | 17d4e747ae8fbe867d2c82dd2c525f64 |

Rows with `(absent)` for a bin script (`model-bootstrap`, `provider-upstream`, ...) are not installed on 104 today; install them only if the gateway is meant to carry them
(compare `docs/core/manifest.json`), otherwise leave them in the mirror.

## 6. VM 105 (app host, `ssh root@192.168.1.247`)

| repo path | host path | live md5 | new md5 |
|---|---|---|---|
| `app-host-scripts/sk-run` | `/usr/local/bin/sk-run` | 62c2f357e044b762745fed106921b6d7 | f3ec5f0cc464f9323ed6ec1d649d0c0a |
| `app-host-scripts/sk-traefik-route.py` | `/usr/local/lib/sk-traefik-route.py` | 240a6d6c013087d71f0ecb069142a7ab | 595103840211bfb30dd08ac112c6da02 |

Both live files equal origin/main's (parity holds). No restart: `sk-run` is run per call, `sk-traefik-route.py` per demo.

**The new `sk-traefik-route.py` does a bare `import rigconf` (line 25), and 105 has no `rigconf.py`, `envfile.py` or `filestore.py` anywhere** (checked 2026-10-07: `/usr/local/lib` holds `sk-demo.py`, `sk-validate.py`,
`slotenv.py`, `sk-traefik-route.py` and their backups only). Without them every `sk-run new-app` / `remove-app`, `sk-backup-copies` and `sk-demo.py` route edit would fail with an ImportError. So the install on 105 is,
in this order (`shared-copies.json` lists all three for host `105`, and `tests/test_one_filestore_copy.py` fails when a host script imports a shared module that is not listed for its host):

1. stage (section 0, 105 variant: `ssh root@192.168.1.247`, no `pct exec`), write `$STAGE/inst.sh`, `. $STAGE/inst.sh`;
2. the trio, into `/usr/local/lib`:
   `inst rig-core/rigcore/common/filestore.py /usr/local/lib/filestore.py 0644 absent d730ed1948c2b182eb2a66c85bae64d0`,
   `inst host-scripts/envfile.py /usr/local/lib/envfile.py 0644 absent eca977980c7bcc21566c13f919002cce`,
   `inst host-scripts/rigconf.py /usr/local/lib/rigconf.py 0644 absent e6d9db71bf9f8a33551a8bded24756df`;
3. **the import smoke test, run ON 105 by the installer (a non-zero exit means STOP and `undo_all`, nothing else is installed yet):**
   `python3 -c 'import sys; sys.path.insert(0,"/usr/local/lib"); import rigconf, envfile, filestore; import yaml; print(rigconf.__file__, envfile._fs.__file__)'`
   (the second path must be `/usr/local/lib/filestore.py`: `envfile` takes the copy beside it);
4. then `inst app-host-scripts/sk-run /usr/local/bin/sk-run 0755 62c2f357e044b762745fed106921b6d7 f3ec5f0cc464f9323ed6ec1d649d0c0a` and
   `inst app-host-scripts/sk-traefik-route.py /usr/local/lib/sk-traefik-route.py 0755 240a6d6c013087d71f0ecb069142a7ab 595103840211bfb30dd08ac112c6da02`;
5. smoke of the script itself: `python3 /usr/local/lib/sk-traefik-route.py bogus; echo exit=$?` prints its usage line (no `Traceback`, no `ImportError`).

Ask the owner before touching a running app on 105; none of these steps restarts one.

## R. Rollback, per host

Every `inst` call logged what it replaced or created in `/root/rig-bak/stores-20261007.log` on that host and kept `<file>.bak-stores-20261007`; `undo_all` (section 0) puts every replaced file
back from its backup and removes every created one, newest first. Nothing here needs the commit or the mirror.

**R109** (rigcore release, bridge, goal-watch, host scripts, libs, hooks). Live before the install: `rigcore -> .rigcore-releases/3f214537d3c5/rigcore` (archive: «actions: one reader of a run's answer (rigcore/actions/result.py)…»), `bridge.py` md5 `aef7a58aac8e9d27aa1f0a7608e935bf`,
`goal-watch.py` md5 `b7a23781d21cbf286fd019711226c0ec`. On 109, `. $STAGE/inst.sh` first:

```
# 1. no process of the new release may run while the files go back (same block A as section 2)
systemctl stop goal-watch.timer rig-autodispatch.timer
for i in $(seq 1 120); do busy=$(systemctl is-active goal-watch.service rig-autodispatch.service | grep -cE '^(active|activating|deactivating|reloading)$'); [ "$busy" = 0 ] && break; sleep 5; done
# 2. the old bridge must not run while its files change, and it must not see the new claim files
docker stop oh-telegram
# 3. the symlink back to the previous release, bridge.py and goal-watch.py from their .bak-<sha12> (the installer's own rollback; it prints "rolling back <new> -> 3f214537d3c5 (archive: «actions: one reader of a run's answer (rigcore/actions/result.py)…»)")
python3 $STAGE/devtools-stacks/rig-core/install --rollback --no-restart
readlink /usr/local/lib/free-llm/rigcore        # want: .rigcore-releases/3f214537d3c5/rigcore
md5sum /opt/stacks/oh-telegram/bridge.py /opt/stacks/oh-telegram/data/tools/goal-watch.py     # want: aef7a58a... and b7a23781...
# 4. the review mailbox: the new bridge claims a note by renaming <name>.json to <name>.json.taking; the old bridge reads only *.json
cd /opt/stacks/oh-telegram/data/reviews
for f in *.json.taking; do [ -e "$f" ] || continue; mv -n "$f" "${f%.taking}"; done      # -n: a newer file of the same name is not overwritten
ls *.json.taking 2>/dev/null && echo "LEFT: a note of the same name was posted meanwhile - merge the two by hand (comments of both)"
cd /
# 5. libs, host scripts, canvas hooks, the dist-packages rigconf and rig-lib.pth: back from their backups
undo_all
python3 -c 'import rigconf; print(rigconf.__file__)'      # want: /usr/local/lib/python3.13/dist-packages/rigconf.py
# 6. start the old release
docker start oh-telegram; systemctl restart review-server; systemctl start rig-autodispatch.timer goal-watch.timer
sleep 20; docker logs --since 1m oh-telegram 2>&1 | grep -c Traceback; systemctl is-active review-server oh-telegram
```

The lock-name change needs nothing on the way back: the old release uses the old names, and block 1 made sure no process of either release held the other's lock. State files written by the new
release stay (the install changed code and file names of locks, not record formats; a file the old code does not know is ignored). Then `rig/panel-smoke`.

**R104** (libs, bin scripts, proxy). On 104, `. $STAGE/inst.sh`:

```
undo_all                                         # every lib and bin script back from .bak-stores-20261007; the created ones (filestore, gateway_store, envfile, ...) are removed
PY=/root/.local/share/uv/tools/litellm/bin/python
cd /etc/litellm && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/etc/litellm $PY -c 'import yaml,importlib; [getattr(importlib.import_module(d.rsplit(".",1)[0]), d.rsplit(".",1)[1]) for d in yaml.safe_load(open("/etc/litellm/config.yaml"))["litellm_settings"]["callbacks"]]; print("OK old callbacks import")'
litellm-reload --now        # only if the new libs were already loaded (the reload had run) or the proxy is unhealthy; a failed 5.3 never reloaded, so the proxy still runs the old modules from memory
xargs -a /root/rig-bak/stopped-timers-stores-20261007.txt systemctl start
```

then `systemctl is-active litellm`, `model-plan --verify`. The restored `litellm-reload` is the old one (md5 `e1fce66999e86e538c735f06dddc3b43`).
If the planner already wrote a config with the new code (a `config.yaml.bak-plan` newer than the install), restore the config separately from that backup; the install itself does not touch `config.yaml`.

**R105** (`sk-run`, `sk-traefik-route.py`, the trio). On 105, `. $STAGE/inst.sh; undo_all`: the two scripts come back from their backups (old md5s `62c2f357...` / `240a6d6c...`) and the created trio is removed
(the old `sk-traefik-route.py` carries its own fallback and does not import it). Check `python3 /usr/local/lib/sk-traefik-route.py bogus` prints usage. Nothing was restarted, so nothing is restarted now.

## Verification after the whole plan

- `md5sum` every file above against the "new md5" column; the rig-ops `deploy_parity` tool.
- 109: `docker logs --since 5m oh-telegram` has no Traceback, `systemctl is-active review-server`, `rig/panel-smoke` passes, one `rig-autodispatch` tick logs normally.
- 109, a behaviour change to expect: before this release `review-server` imported `rigconf` before `rigcore`, the import cycle swallowed the error and it never read `/etc/rig.conf` (its `DEFAULT_LANG` was `en`, `rig-autodispatch`'s `uk`).
  Now it reads the file like every other process; the journal of `review-server` has no `/etc/rig.conf not read` line (the message `rigcore.common.config` prints once on stderr when it cannot read the file), and the panel's default language is the one in `/etc/rig.conf`.
- 104: `litellm-reload --now` finished, `systemctl is-active litellm`, `model-plan --verify` clean, no `gateway_store:` line on stderr in `journalctl -u litellm --since -10min`.
- Nothing on any host still calls a removed name: `grep -rnE "taskfile\.(read|write|render)\(" /usr/local/bin /usr/local/lib` is empty.
