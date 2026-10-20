# litellm

**What is here now is the rig's own side of the gateway: the live records (`config.yaml`, `providers.yaml`, `*.json`), the `rig-*` tools
(`rig-notify`, `rig-api`, `rig-health`, `rig-run`, `rig-unit-failed`, `rig-inventory-local`), `oh-model-bench`, `oh-model-audit`, `hooks.env`
and the drop-ins.** The gateway's tools and modules named below (`model-*`, `provider-*`, `quota-*`, `gateway_store.py`, the planner, their
units) are the pinned core at `../../core/` (`core/litellm`, `core/lib`, `core/systemd`): a change to one is made in `free-llm-core` and
arrives by `rig/core-pin` (`docs/OPERATOR.md`, "Changing a gateway file"). Read the text below with that in mind.

The model-routing configuration and the catalogue tools from LXC 104 (192.168.1.162).
Copied here by `litellm-backup` from the hypervisor: 104 has neither MEGA nor a key to 109.

- `config.yaml` — the model_list and the fallback chains; restore into `/etc/litellm/`, then `systemctl restart litellm`
- `providers.yaml` — which services are allowed, the daily capacity, the tiers' requirements
- `model-catalog`, `model-plan` — the model catalogue and the tier generator, in `/usr/local/bin/`
- `gateway_store.py` — the only code that writes `config.yaml` and `providers.yaml` (install next to `provider_map.py`, in
  `/etc/litellm/` and `/usr/local/lib/free-llm/`): one lock, one atomic write, a backup, the planner's validations, the reload.
  A script with a decision about lane membership or order records it as policy and calls `request_plan`; only `model-plan`
  orders lanes. `tests/test_single_writer.py` fails when anything else writes either file.
  The same module is the one entry and exit of every other store under `/etc/litellm` and `/var/lib` (`STORES`: where each
  lives, `read_json` / `write_json` / `update_json` / `append_line`): missing is the default, corrupt is kept aside as
  `<name>.corrupt-<ts>` and said, a read-modify-write runs under `<file>.lock`. `tests/test_one_door_for_json_stores.py` fails
  when a script names a store file or writes a file by its own hand
- `model-repair` — every two hours: if a tier stops answering with tool calls, re-plan it and, if that fails,
  pin a temporary substitute with an expiry date (units in `../systemd/`)
- `quality-index.json` — the indices from artificialanalysis.ai (read by hand, there is no API)
- `bench.json` — our own 0-4 measurements and the latencies, written by `oh-model-bench`
- `rig-api` — the one inbound control surface this host has: three device-code sign-in actions, its own
  token, one route (`rig-api.service` in `../systemd/`). Adding a provider key is deliberately NOT here
  and stays on the encrypted request relay — `rig-panel-79` explains where that line is drawn and why

No provider keys are here: `/etc/litellm/.env` is backed up separately, together with the other secrets.
