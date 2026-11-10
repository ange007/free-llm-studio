---
id: rig-tasks-2026-11-10-the-readiness-check-owns-acceptance-severity-and-length
project: free-llm-studio
status: done
resolved_on: 2026-11-10
outcome: "check_ready answers no_acceptance, bad_severity and too_long (en and uk words); taskready.queue_gaps and taskready.too_long are the one reading judge_task and taskedit use; tasks.max_words is a registered setting (default 6000) and knobs.MAX_WORDS is gone. The dispatcher still counts the whole file's words, the check the body's: the limit is one number. Commit: 0e7590563."
priority: P2
severity: major
source: measurement
estimate_h: 1.5
files: devtools-stacks/rig-core/rigcore/common/taskready.py, devtools-stacks/rig-core/rigcore/dispatcher/eligibility.py, devtools-stacks/rig-core/rigcore/panel/taskedit.py, devtools-stacks/rig-core/rigcore/common/settings.py
check: rig/slot-test <slot> tests/test_taskready_owns_queue_rules_2026_11_10.py
evidence:
  - "taskready.check_ready passed a task with a check: and no acceptance:; judge_task (dispatcher/eligibility.py) and taskedit.apply (panel/taskedit.py) each held their own acceptance, severity and length rules, and MAX_WORDS was an env knob in dispatcher/knobs.py."
acceptance: "A task with a check and no acceptance is refused by check_ready with no_acceptance; an unknown severity with bad_severity; a body over tasks.max_words with too_long."
---

# The readiness check owns acceptance severity and length

check_ready answers no_acceptance, bad_severity and too_long (en and uk words); taskready.queue_gaps and taskready.too_long are the one reading judge_task and taskedit use; tasks.max_words is a registered setting (default 6000) and knobs.MAX_WORDS is gone. The dispatcher still counts the whole file's words, the check the body's: the limit is one number.
