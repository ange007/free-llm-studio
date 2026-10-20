# The usage push carries a file that is not there

## Why
2026-10-07, first run of the new reverse leg of `litellm-usage-push` (serv1): `/var/lib/review-server/room-window.json` did not exist on 109 yet, and the push logged `room-window.json carried 109 -> 104 (0 bytes)`. It placed an empty file in `/etc/litellm/`. The planner's reader treats an empty store as corrupt and moves it aside, so one missing source file turns into a "corrupt" event on the gateway. A second run after the file existed carried 51 bytes and was correct.

## Acceptance
- A source that does not exist, or is empty, is not carried. The target on 104 keeps its last good copy, and the push logs one line naming the missing source.
- A carried file is checked to parse (JSON) before it is renamed into place.
- Test with a missing source, an empty source and a non-JSON source: nothing changes on the target.

## Closed 2026-10-11

Fixed by 0bad5d3d (archive: «fix: the usage push no longer carries a missing, empty or non-JSON…») (litellm-usage-push no longer carries a missing, empty or non-JSON file; the target keeps its last good copy); tests/test_litellm_usage_push_carries_only_good_files.py covers the missing, empty and non-JSON source.
