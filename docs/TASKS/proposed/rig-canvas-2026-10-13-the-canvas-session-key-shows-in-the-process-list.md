---
status: open
project: free-llm-studio
area: agent-canvas
filed: 2026-10-13
priority: P2
estimate_h: 1
triage: "seen in review 2026-10-13: ps inside agent-canvas shows the session API key on a command line"
---

# The canvas session key shows in the process list

The agent-canvas container passes its session API key as a command-line argument, so `ps` inside the container shows it. Any process or tool in that container that lists processes sees the key, and rooms run shell commands there.

Wanted: pass the key through an environment variable or a file that the server reads. Afterwards, `ps` shows no key, and no log line contains it.
