# The running proxy lost three lanes overnight, and nothing noticed for 12 hours

## Why
Measured on 104, 2026-10-08:
- **03:02:** `model-daily-cap` wrote `/etc/litellm/config.yaml` without `code`, `review` and `reasoning`. The proxy restarted on it at 03:04.
- **04:14:** the planner wrote a config with the three lanes. `litellm-reload` answered "the effective configuration is unchanged - no restart". It compares the file with its own record of what it last applied, not with what the running proxy serves, so the proxy kept serving 6 of 9 lanes.
- **Then:** `model-guard` got `400 Invalid model name passed in model=code` (0.0 s) on code and review, called both dead and paused all work until 10-09 00:00 UTC. A missing lane is a gateway or config fault, not a dead model.
- **During the pause:** the guard checked only one lane (fixed 2026-10-08: it now checks every lane until one answers). Rooms stood still for about 12 hours. The pause was lifted by hand with `litellm-reload --force`.

## Acceptance
- **No writer drops a room lane silently.** Every config write goes through `gateway_store`, whose empty-lane refusal covers every writer, `model-daily-cap` included. A writer that would leave a served lane with no deployment is refused, the previous config stays, and the owner is told.
- **`litellm-reload` decides "unchanged" from the running proxy.** It reads `/v1/models` (or the proxy's own config hash), not its own record of what it applied. A file that differs from what is served is a restart.
- **`model-guard` classifies an "Invalid model name" answer for a lane that is in config.yaml as a gateway fault.** The action is to reload the proxy and re-check, never a pause.
- **A health check compares the lanes in config.yaml with the lanes the proxy serves** and alerts on a difference within one guard pass.
- **No provider or model names in code.**

## Closed 2026-10-11

Fixed by acf02482 (archive) ('the running proxy must serve what the file names'): the store guards every lane the previous config served for every writer, litellm-reload decides 'unchanged' against /v1/models, lane_probe reloads once on 'Invalid model name' for a lane the file names and returns a gateway verdict, model-guard alerts on a file/router difference. Also 4898043e (archive: «fix: four tools rewrote the live config under a reader, and that is…») (four tools rewrote the live config under a reader), 0f47c782 (archive: «fix: a write that needs a restart never reaches the file the running…»), b842e225 (archive: «fix: a lane the guard does not measure is unknown, not dead»). tests/test_the_running_proxy_must_serve_what_the_file_names.py and tests/test_the_running_proxy_never_reconciles_a_write_that_needs_a_restart.py.
