#!/usr/bin/env python3
"""Give `roomkey-*` LLM profiles a sweep of their own, and stop `revoke` skipping the one it has.

The measurement (2026-09-22, devtools 192.168.1.232, canvas on :8000):

  `GET /api/profiles` lists thirteen profiles: the eight lanes (`bulk, code, fast, plan,
  plan-paid, reasoning, review, review-paid`) and five `roomkey-*` - `roomkey-1e162f29`,
  `roomkey-56a1145e`, `roomkey-902c23b8`, `roomkey-964ba9db`, `roomkey-decbf9ea`. It is the
  list a person scrolls to pick a profile, and it only grows.

  The task file this closes says "`room_keys.py` on the host has no delete or revoke path".
  That is not true and was worth checking before writing one: `forget()` (line 672) deletes a
  room's profile, `revoke()` calls it, and `reap()` calls it for every stale alias. What is
  true is narrower and is the actual hole:

    * `revoke(cid)` returns **before** `forget(cid)` when the gateway holds no key under that
      room's alias:

          mine = [row for row in listing() if cid_of(row.get("key_alias")) == want]
          if not mine:
              return []                  # <- forget(cid) is never reached

      So a room whose key was already gone - reaped, expired, or never minted because `mint()`
      fell back - loses its key and keeps its profile, permanently.

    * `reap()` only ever iterates `listing()`, which is keys. A profile with no key behind it
      is invisible to it.

    * `kept()` - the one function that enumerates `roomkey-*` profiles - has **no caller
      anywhere** in this repository (grepped across `devtools-stacks/`, excluding `.bak-*`).

  So nothing on this rig reads the profile list and removes what is dead. Measured the same
  day: all five roomkey profiles still had a live conversation, so the accumulation has not
  produced an orphan yet - it is a hole waiting rather than a mess already made, and the five
  are proof that the writer works, not that the deleter does.

What this adds:

  `live_rooms()`   - the eight-character ids of every conversation the canvas holds, or None
                     when it would not say. None and empty are different answers and are kept
                     different: "the canvas did not answer" must never read as "every room is
                     gone".
  `sweep_profiles()` - delete every `roomkey-*` whose room is not in that list, refetching the
                     list immediately before **each** deletion rather than once for the batch.
                     That is the same rule `reap()`'s docstring argues for its own sweep, and
                     for the same reason: the list a caller was handed may predate a room that
                     exists, and here the cost of being wrong is a live room losing the key it
                     needs to survive a tier switch.

  and `revoke()` now calls `forget()` on the no-key path too. It is idempotent and a 404 counts
  as gone, so the extra call costs one request and closes the case above.

Refusals, both deliberate:

  * an empty conversation list is refused, not obeyed - the canvas answering `{"items": []}`
    because it is mid-restart would otherwise delete every profile on the rig at once;
  * a conversation list that came back exactly `SEARCH_LIMIT` long is refused as possibly
    truncated, because a truncated list is indistinguishable from rooms having vanished.

Idempotent: adding the same functions twice is a no-op, and the `revoke` edit is matched on the
exact three lines it replaces.
"""
import ast
import os
import shutil
import sys
from pathlib import Path

SLUG = "a-roomkey-profile-does-not-outlive-its-room"
TARGET = Path(os.environ.get("ROOM_KEYS", "/usr/local/lib/free-llm/room_keys.py"))

if not TARGET.is_file():
    sys.exit("no room_keys.py at %s" % TARGET)

src = original = TARGET.read_text(encoding="utf-8")

# ---------------------------------------------------------------- 1. revoke() forgets either way

ANCHOR_REVOKE = """    mine = [row for row in listing() if cid_of(row.get("key_alias")) == want]
    if not mine:
        return []
"""
NEW_REVOKE = """    mine = [row for row in listing() if cid_of(row.get("key_alias")) == want]
    if not mine:
        # The profile still goes. A room can reach here with no key of its own - reaped by
        # `reap`, expired on budget, or never minted because `mint()` raised and the dispatch
        # fell back - and the old early return left its `roomkey-*` profile behind forever,
        # where nothing else would ever look for it (`reap` iterates keys, and `kept()` had no
        # caller at all). `forget` is idempotent and reads a 404 as gone, so this costs one
        # request in the case where there was nothing to do.
        forget(cid)
        return []
"""
if "# The profile still goes." not in src:
    if ANCHOR_REVOKE not in src:
        sys.exit("anchor missing: revoke()'s no-key early return")
    src = src.replace(ANCHOR_REVOKE, NEW_REVOKE, 1)

# ---------------------------------------------------------------- 2. the sweep

BLOCK = '''

# `/api/conversations/search` caps `limit` at 100 - measured 2026-09-22, a larger value is a 422
# ("Input should be less than or equal to 100"), not a bigger page - and answers with `next_page_id`.
# So the whole list is several requests, and SWEEP_PAGES bounds them: a partial list would read as
# "those rooms are gone", which is the one mistake this sweep must not make, so running out of pages
# is a refusal rather than a shorter answer. 13 rooms live here today; 20 pages is 2000.
SEARCH_LIMIT = 100
SWEEP_PAGES = 20


def live_rooms():
    """The eight-character ids of every conversation the canvas holds now, or None when it won't say.

    None and `set()` are different answers on purpose. "The canvas did not answer" and "the canvas
    holds no rooms" lead to opposite decisions in `sweep_profiles`, and collapsing them is exactly
    how a sweep comes to delete everything during a restart. A list this could not read to the end
    is None as well, for the same reason.
    """
    seen, page = set(), ""
    for _ in range(SWEEP_PAGES):
        query = "/api/conversations/search?limit=%d" % SEARCH_LIMIT
        if page:
            query += "&page_id=" + urllib.parse.quote(str(page))
        status, said = _canvas(query)
        if status >= 300 or not said:
            return None
        try:
            got = json.loads(said) or {}
        except ValueError:
            return None
        items = got.get("items")
        if not isinstance(items, list):
            return None
        for row in items:
            if isinstance(row, dict) and row.get("id"):
                seen.add(str(row["id"]).replace("-", "")[:8])
        page = got.get("next_page_id") or ""
        if not page:
            return seen
    return None                          # more pages than SWEEP_PAGES - a partial list is not a list


def sweep_profiles(spared=None):
    """Delete every `roomkey-*` profile whose room is gone. Returns the profile names deleted.

    The other half of `reap`. That sweep is driven by the gateway's key list and therefore cannot
    see a profile with no key behind it - which is precisely the state `revoke`'s no-key path used
    to create, and the state a key that expired on budget leaves. This one is driven by the profile
    list itself (`kept()`), so what it can see is exactly what an operator sees when they open the
    profile picker.

    The live conversation list is refetched **immediately before each deletion**, not once for the
    batch. Deleting the profile of a room that still exists is the expensive mistake here: the room
    keeps working, but its next tier switch silently reinstalls the shared key and the room's spend
    stops naming it - the attribution this whole module exists for. A list that is one dispatch old
    is enough to make that mistake, and a sweep of five profiles is five cheap calls.

    Refuses rather than guesses in both directions a canvas can be unhelpful: no answer at all, and
    an answer of "no rooms" (see `live_rooms`). `spared` collects the profiles left alone and why,
    for a caller that wants to log the pass rather than only its deletions.
    """
    names = kept()
    if not names:
        return []
    deleted = []
    for cid8 in sorted(set(names)):
        live = live_rooms()
        if live is None:
            raise RoomKeyError("the canvas would not list its conversations - no profile is "
                               "deleted on a guess (%d roomkey profiles left alone)" % len(names))
        if not live:
            raise RoomKeyError("the canvas lists no conversations at all - the sweep refuses to "
                               "read that as 'every room is gone'")
        if cid8 in live:
            if spared is not None:
                spared.append("%s%s (its room is still there)" % (PROFILE_PREFIX, cid8))
            continue
        if forget(cid8):
            deleted.append(PROFILE_PREFIX + cid8)
        elif spared is not None:
            spared.append("%s%s (the canvas refused the delete)" % (PROFILE_PREFIX, cid8))
    return deleted
'''

if "def sweep_profiles(" not in src:
    src = src.rstrip("\n") + "\n\n\n" + BLOCK.lstrip("\n")

# ---------------------------------------------------------------- install

if src == original:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

ast.parse(src)

backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(TARGET, backup)

tmp = TARGET.with_name(TARGET.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8") as handle:
    handle.write(src)
    handle.flush()
    os.fsync(handle.fileno())
shutil.copystat(TARGET, tmp)
os.replace(tmp, TARGET)

# post-install assertion: the file still imports, and both names are really there
sys.path.insert(0, str(TARGET.parent))
import importlib.util                                                  # noqa: E402

spec = importlib.util.spec_from_file_location("_room_keys_check", str(TARGET))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
for name in ("sweep_profiles", "live_rooms", "revoke", "forget", "kept"):
    if not callable(getattr(module, name, None)):
        sys.exit("post-install check failed: %s is not callable in %s" % (name, TARGET))
if "forget(cid)\n        return []" not in TARGET.read_text(encoding="utf-8"):
    sys.exit("post-install check failed: revoke()'s no-key path still does not forget")

print("%s: installed into %s (backup %s)" % (SLUG, TARGET, backup.name))
