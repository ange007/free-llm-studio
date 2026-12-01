# free-llm (the rig)

This is the private operator repo of the free-llm rig: a LiteLLM gateway with a model planner, an OpenHands
canvas and Telegram bridge that run work "rooms", a review panel, and the host scripts for the Proxmox host
(serv1), CT 109, LXC 104 and VM 105. The publishable gateway half is the separate repo `free-llm`.

Read docs/OPERATOR.md before operating the rig; docs/TASKS holds the task files, docs/research the analyses.
Never run tests or scripts on the local machine, never print or commit secrets, and base rig work on the
branch `installed`: docs/OPERATOR.md explains each of these.

## Shell: a script, not an inline quote

A call is non-trivial if it owes a verdict or contains `|`, `\|`, `&&`, `$(`, backticks, or a
quoted pattern - those are code, not a quote. From the workstation every call crosses a
PowerShell → WSL boundary and, for anything on the rig, an SSH one after that, and that boundary
has already broken inline command text here - an empty grep read as "no matches", a chain that
stopped midway read as "done". Write it to a script file and run it with one fixed, single-quoted
invocation (`wsl.exe -d Ubuntu-24.04 -e bash -lc 'bash /path/to/script.sh'`); no interpolation,
no chained commands.

- Group sequential commands into one script instead of chaining them inline. A script that owes
  a verdict prints each command with its exit code.
- A throwaway script ends with its own deletion on success (`rm -- "$0"` as the last line); on
  failure it stays so the next session can see what ran. Sweep the leftovers of finished work
  in one pass.
- Scratch scripts live in a directory named for the task (`tmp-<task>-<date>`) or in the
  worktree they serve, and get removed with the work.
