---
id: rig-review-2026-10-04-a-reviewer-room-is-titled-with-a-message-body
project: free-llm
source: measurement
severity: low
evidence:
  - "Reviewer 771df0f5 title: «рев'ю: --- Рев'ю подивилось цю гілку й просить правок. Це не нова задача - те саме, плюс: 🔎 **РЕВ'Ю ГІЛКИ** `task/vicus-...`». Its parent d26bb8f8 has `title: None` in its goal record; its first user message is the fix block (`records.py:739` `FIX_BLOCK_MARKS`)."
  - "`oh-telegram/goal-watch.py:717-718` passes `row.get(\"title\") or title` to `start_reviewer`, where `title` is the canvas conversation title (derived from the first message); `review/reviewer.py:376` builds `\"рев'ю: %s\" % title`."
acceptance: "A reviewer room is titled `рев'ю: <task>` from the goal row's `task`, never from a conversation title or a message. A title that starts with `---` or contains a fix-block mark is rejected and replaced by the task name. Existing reviewer 771df0f5 is retitled or retired."
generated_by: rig-triage
proposed_on: 2026-10-04
---

# A reviewer room is titled with a message body

Cosmetic, but it makes the panel list unreadable and hides which task the reviewer belongs to. Use `row["task"]`
in all `start_reviewer` callers (`bridge.py:5103,5202,5279,8925,9031`, `goal-watch.py:717`).

## Closed 2026-10-11

Fixed by 3690fd84 (archive: «fix: the rig bugs that kept reviews from ever approving a branch») (item 7: the reviewer room is titled from the task id) in rigcore/review/reviewer.py.
