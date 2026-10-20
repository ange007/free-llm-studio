---
id: rig-model-2026-09-22-a-fresh-gateway-gets-two-of-the-three-callbacks
project: free-llm
source: measurement
severity: minor
status: proposed
evidence:
  - "Live gateway (LXC 104), read 2026-09-22: `/etc/litellm/config.yaml` `litellm_settings.callbacks` is
    `strip_thinking.handler`, `rpm_gate.handler`, `cooldown_bound.handler`, and `/etc/litellm` holds
    `cooldown_bound.py`, `rpm_gate.py`, `strip_thinking.py`."
  - "A gateway built from nothing the same day with the fixed installer (CT 111 `gateway-next`):
    `callbacks: ['strip_thinking.handler', 'rpm_gate.handler']`. `install.sh` copies
    `strip_thinking.py rpm_gate.py` into /etc/litellm (rpm_gate since 2026-09-22) and `model-bootstrap`
    wires exactly those two. `devtools-stacks/litellm/cooldown_bound.py` arrived in `1b6efc9` (archive: «fix: a provider's cooldown is bounded, seen, and its quota withdrawn…») while that
    run was going on, and neither file knows it."
  - "So a new gateway honours a provider's `retry-after` without the 900 s bound - the 1,714,455 s
    opencode.ai cooldown that `cooldown_bound.py` documents would take a fresh gateway's deployments out
    for 19.8 days."
acceptance:
  - "`bash install.sh --unattended --with-db` on a clean Debian box leaves `cooldown_bound.py` in
    /etc/litellm, and `model-bootstrap` writes it as the third callback, after `rpm_gate` (whatever order
    `cooldown_bound.py`'s own docstring requires)."
  - "The proxy boots with all three and answers `POST /v1/chat/completions` and `POST /v1/messages` 200 -
    installer step 7 prints both."
  - "A second run changes nothing (the same before/after checksum diff as SETUP-CORE.md's 2026-09-22
    section)."
priority: P2
estimate_h: 2
triage: "install.sh:211 copies all *.py, but model-bootstrap:424-437 wires 2 callbacks while config.yaml:945-951 lists six; needs clean-box run (2026-10-13)"
---

# A fresh gateway gets two of the three callbacks

The live gateway wires three LiteLLM callbacks. A gateway built by `install.sh` gets two of them. The
third, `cooldown_bound`, bounds a provider-requested cooldown at 900 s. It went into the repository on
2026-09-22 without the installer and the bootstrap being told about it. The change is the same two-line
kind that `rpm_gate.py` needed that day: one name in `install.sh`'s hook loop, and one tuple in
`model-bootstrap`'s `wired` list. It still needs a clean-box run to prove that the proxy boots with it.
