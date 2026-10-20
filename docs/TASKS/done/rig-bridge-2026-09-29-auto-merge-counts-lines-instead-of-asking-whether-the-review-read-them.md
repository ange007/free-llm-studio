---
id: rig-bridge-2026-09-29-auto-merge-counts-lines-instead-of-asking-whether-the-review-read-them
project: free-llm
source: owner
severity: important
evidence:
  - "Owner, 2026-09-29: 'I see 11 tasks that need me on the review page - what about auto-merge?' and 'why
    do we need such a limit at all?'"
  - "automerge_conditions() in bridge.py (~8933) has the check 'розмір і шляхи дифу', a hard cap of 20
    files / 400 lines. Measured on the live bridge the same day: kontrl-tariff-34 (16e641ba) blocked,
    'дифф завеликий для автозлиття: 15 файл(ів), 772 рядків (ліміт 20/400)'; poster-gen-01 (0f9df87c)
    blocked at 5 files / 982 lines. Hardly any real task fits."
  - "What the cap stood in for: a review that did not read the whole diff. The static reviewer's bundle
    is capped and trims large diffs. Mass deletions, binaries and junk are already refused by the
    hygiene gate, secrets by the key scan, and red runs by merge_allowed."
acceptance: "(1) automerge_conditions() replaces the 20/400 cap with 'the review covered the whole diff' (the
  reviewer's bundle or agent review was not truncated, recorded on the room record) plus a runaway cap,
  default 200 files / 5000 lines, settable per project on /tasks next to the policy selector; (2) the card
  names which applies; (3) tests cover a truncated review blocking, a fully read 772-line diff passing,
  and the runaway cap; (4) proven live on the next merge-ready room over 400 lines."
generated_by: owner
proposed_on: 2026-09-29
---

# Auto-merge counts lines instead of asking whether the review read them

Owner decision 2026-09-29: raise the cap to 60/1500 as the interim step. The question 'why a limit at
all' is answered by replacing the line count with the thing it approximated: whether a reviewer
actually saw the whole change.

## Closed 2026-10-11

Fixed by 380e9349 (archive: «fix: auto-merge asks whether the review read the diff, and four…») and 8b0cc148 (archive: «fix: automerge_conditions() asks whether the review read the whole…»): rigcore/merge/policy.py automerge_conditions() no longer caps by 20 files / 400 lines; it checks automerge_diff_check ("рев'ю бачило весь дифф (і межі, і заборонені шляхи)") plus a runaway cap, and the card names which condition failed; tests/test_auto_merge_conditions.py.
