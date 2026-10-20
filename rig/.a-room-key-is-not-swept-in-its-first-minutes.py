# -*- coding: utf-8 -*-
"""Stop the room-key sweep revoking a key that was minted seconds ago, and notice when one is gone.

Deploy: LXC 109 / 192.168.1.232 (devtools), where both files actually run -
`/usr/local/lib/free-llm/room_keys.py` and `/usr/local/bin/room-outcome-audit`. Stage both beside
this script (`/root/room_keys.py.a-room-key-is-not-swept-in-its-first-minutes` and
`/root/room-outcome-audit.a-room-key-is-not-swept-in-its-first-minutes`) and run it there with
python3. `room_keys` is imported fresh per process by `room-outcome-audit` and by `review-server`'s
dispatch, so nothing needs restarting; the next timer tick picks it up.

The measurement that justifies it (LXC 104, `LiteLLM_SpendLogs`, 24 h to 2026-09-15 19:13:58 UTC)
-------------------------------------------------------------------------------------------------
46 calls were refused `KeyNotFoundError: Authentication Error, Invalid proxy server token passed`.
Joining each failing key hash back to its own *earlier* rows resolves every one of them to a
`room-<cid8>-<task>` alias, and the shape is identical each time - the key authenticates the room's
first calls, then disappears, and the room keeps using it:

    key (8)    room                                 worked             then refused
    8b84808c   7e5d05e0 / vicus-e2e-60              2 × 03:28:51-55    27, 03:29:43 → 18:00:19
    a4fa69e6   94243826 / vicus-e2e-60              2 × 22:01:00        4, 22:01:22 → 22:46:27
    cf5e1722   cc238574 / pie-js-15                 1 × 22:00:44        4, 22:02:36 → 22:46:27

14 h 31 m of silent failure in the worst case. `journalctl -u room-outcome-audit` on 109 names the
deleter in its own words, at 22:01:00 on 2026-09-14, one second after minting:

    replaced: 94243826 on plan
    swept 4 key(s) whose room is gone: room-94243826-…, room-dcefba98-…, room-22668c6c-…,
                                       room-cc238574-…

i.e. the audit replaced two stranded rooms, then reaped against the room list it had fetched at the
top of the same run - a list from before those rooms existed. `room-outcome-audit` was fixed earlier
today (2026-09-15 15:40 UTC, `.bak-key-sweep-refetch`) to refetch the list immediately before the
sweep, and no pair has appeared since. This is the other half of that: the caller's list can be stale
for reasons a future caller will invent, so the key itself refuses to be swept while it is young.

The same rows also close `rig-overseer-2026-09-14-a-room-key-mint-can-answer-success-and-never-land`
as a duplicate of this: that task read the 22:0x pair as a mint that answered 200 from inside
litellm.service's restart window and never reached the DB. It cannot be - a key that never landed
cannot authenticate two chat completions, and these did, at 22:00:44 and 22:01:00. The restart on
that host was at 22:01:27, *after* the sweep at 22:01:00.

What changes
------------
`room_keys.py`
  * `REAP_MIN_AGE = 600` and `_minted_at(row)`. `mint()` already writes `metadata.minted_at` on every
    key (confirmed live on all four current room keys), and `listing()` already asks for
    `return_full_object=true`, so this needs no new request and no new state.
  * `reap(live_cids, spared=None)` skips any key younger than that, whatever the room list says, and
    appends what it spared to `spared` when a caller passes a list. A row with no `minted_at` reads
    as old: the grace guards against a race with a key's own creation, and a key of unknowable age is
    not one created in this run. Every existing refusal (`None`, empty list) is unchanged.
  * `keyless(live_cids)` - of the rooms the canvas still holds, the ones `/key/list` has no key for.
    This is the question a refused row cannot answer: the proxy resolves `user_api_key_alias` by
    looking the token up, so all 46 rows above name nobody. Asked from the live side it is one
    request and it is exact.

`room-outcome-audit`
  * passes `spared=` and says what was spared - a spared key means the list handed in this run did
    not contain a room that exists, which is worth a line even though it is now harmless;
  * calls `room_keys.keyless()` after the sweep and says `[!!] room <cid8> is running without a key
    of its own`, plus one `tell()` per room (deduped in `known["told_keyless"]`, pruned when the room
    recovers or goes away, so a legitimate shared-key fallback does not repeat every 15 minutes).
    The timer runs every 15 minutes, so the 14 h 31 m becomes at most one cycle.

Verified before deploy by `.scratch/test_reap_grace.py` (throwaway, per the scratch convention):
a 5-second-old key is spared and no `/key/delete` is issued; an hour-old one and an undated one are
swept; a live room's key is untouched either way; `reap(None)` and `reap([])` still refuse; `keyless`
names the room with no key and answers `[]` - not "everything" - for an empty list. All passed, and
`ast.parse` passes on both files.

Safety
------
Pre-change live md5s confirmed equal to this repo's committed HEAD versions before this was written:
`room_keys.py` d1b210130df61596e696344c00592974, `room-outcome-audit`
352abed9215ed5ca7b834b8fab937ab6. Following `rig/.deploy-refuses-a-no-op.py`, each file must carry
its own content markers or this refuses to install it, and a staged file byte-identical to what is
live is reported as already-installed rather than deployed - a deploy today reported success while
installing a byte-identical file from the wrong ref, and the usual md5 check passed precisely because
the replacement was also the old content.
"""
import ast
import hashlib
import io
import os
import shutil

SLUG = "a-room-key-is-not-swept-in-its-first-minutes"

# (live path, staged path, expected pre-change md5, markers that prove the staged file is this change)
TARGETS = (
    ("/usr/local/lib/free-llm/room_keys.py",
     "/root/room_keys.py." + SLUG,
     "d1b210130df61596e696344c00592974",
     ("REAP_MIN_AGE = 600",
      "def _minted_at(row):",
      "def reap(live_cids, spared=None):",
      "spared.append(",
      "def keyless(live_cids):")),
    ("/usr/local/bin/room-outcome-audit",
     "/root/room-outcome-audit." + SLUG,
     "352abed9215ed5ca7b834b8fab937ab6",
     ("room_keys.reap(cids_now, spared=spared)",
      "spared %d key(s) too young to be stale",
      "room_keys.keyless(cids_now)",
      "told_keyless")),
)


def install(path, staged, expected_md5, markers):
    text = io.open(staged, encoding="utf-8").read()
    ast.parse(text)                                # both are Python; refuse before touching anything

    missing = [m for m in markers if m not in text]
    if missing:
        raise SystemExit("REFUSING: staged %s is missing %r - wrong source" % (staged, missing))

    current = io.open(path, "rb").read()
    live_md5 = hashlib.md5(current).hexdigest()
    fresh = text.encode("utf-8")

    # "Live already equals staged" can only mean this change is already installed - the marker check
    # above has already proved the staged file carries it - so that is success, not a refusal. Any
    # other mismatch with the recorded pre-change md5 means somebody else edited the file since it
    # was measured, and this script has no business overwriting that blind.
    if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
        print("already installed: %s is byte-identical to the staged file (md5 %s)"
              % (path, live_md5))
        return
    if live_md5 != expected_md5:
        raise SystemExit("REFUSING: live md5 of %s is %s, expected %s, and it is not the staged "
                         "content either - something else changed this file first"
                         % (path, live_md5, expected_md5))

    mode = os.stat(path).st_mode
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        shutil.copyfile(path, bak)

    tmp = path + ".tmp-" + SLUG
    with io.open(tmp, "wb") as fh:
        fh.write(fresh)
    os.chmod(tmp, mode)
    os.replace(tmp, path)

    installed = io.open(path, "rb").read()
    if hashlib.sha256(installed).digest() != hashlib.sha256(fresh).digest():
        raise SystemExit("REFUSING to claim success: what is on disk is not what was staged")
    for marker in markers:
        if marker not in installed.decode("utf-8", "replace"):
            raise SystemExit("REFUSING to claim success: %r is not in the installed %s"
                             % (marker, path))
    print("deployed %s (%d -> %d bytes), md5 %s -> %s, backup %s"
          % (path, len(current), len(installed), live_md5,
             hashlib.md5(installed).hexdigest(), bak))


for target in TARGETS:
    install(*target)
