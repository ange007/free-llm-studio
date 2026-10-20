# free-llm (the rig)

This is the private operator repo of the free-llm rig: a LiteLLM gateway with a model planner, an OpenHands
canvas and Telegram bridge that run work "rooms", a review panel, and the host scripts for the Proxmox host
(serv1), CT 109, LXC 104 and VM 105. The publishable gateway half is the separate repo `free-llm-core`.

Read docs/OPERATOR.md before operating the rig; docs/TASKS holds the task files, docs/research the analyses.
Never run tests or scripts on the local machine, never print or commit secrets, and base rig work on the
branch `installed`: docs/OPERATOR.md explains each of these.
