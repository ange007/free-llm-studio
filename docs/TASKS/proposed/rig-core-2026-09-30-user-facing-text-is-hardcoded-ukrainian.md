---
id: rig-core-2026-09-30-user-facing-text-is-hardcoded-ukrainian
project: free-llm-studio
source: owner
severity: minor
evidence:
  - "Owner, 2026-09-30: text is hardcoded in Ukrainian in many places (e.g. goal-watch.py); if it goes into the
    repository, that is not good."
  - "Lines with Cyrillic on origin/main 2026-09-30: bridge.py 981, goal-watch.py 211, review-server 150. They are
    notices, card text, merge_why reasons and log lines, mixed into logic; the panel pages and rigcore modules
    moved in steps 00-13 carry more."
acceptance: "(1) one message catalogue (e.g. rigcore/i18n with en.json as the source and uk.json as a
  translation), keyed by stable ids, with named placeholders; (2) the language is one setting in rig.conf
  (default en in the repo, uk on this rig); (3) code and log lines are English; only text shown to a person goes
  through the catalogue; (4) a ratchet test counts Cyrillic outside the catalogue per file and may only go down,
  like the _legacy ratchet; (5) migration goes module by module with the rig-core moves (never a single
  big-bang edit of bridge.py), starting with merge_why / card text, which rooms and tests match on; tests that
  match Ukrainian strings switch to ids; (6) Telegram and panel output on this rig reads the same as before."
generated_by: owner
proposed_on: 2026-09-30
priority: P2
estimate_h: 12
triage: "Cyrillic lines: bridge.py 1146 (was 981 on 09-30), goal-watch.py 197, review-server 119. `rigcore/common/i18n.py` and a model-text ratchet exist; no catalogue or ratchet for user text. Growing. Do it module by module with steps 1... (2026-10-13)"
---

# User-facing text is hardcoded in Ukrainian

The rig speaks to its owner in Ukrainian, which is right. But the words live inside the code, so the
repository cannot be read, tested or reused in another language, and every wording change is a code change.
