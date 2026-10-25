---
name: task-writing
description: >
  Filing or writing a task file (a proposal, an improvement, a follow-up) for the rig: where the one guide is and how
  to submit, so that a weaker model can carry the task out alone.
triggers: [завдання, задачу, задача, proposal, proposed, task file, docs/TASKS, follow-up, improvement, запропонувати, TASKS]
---

# Writing a task: read the one guide

A task file is carried out by a weaker model in a room that sees one project's tree. Its fields, its body, its id and
how to submit it are written once, for every agent that files a task (the operator, its subagents, the reviewers and you):

```
cat /workspace/free-llm-studio/.claude/skills/rig-task-writing/SKILL.md
```

Read it before you write the first line. Do not write a file under `docs/TASKS/` and commit it by hand: a task enters the
queue only through the readiness check, and the guide says how to submit through it. If you cannot submit, say what you
would file in your final report and the operator files it.
