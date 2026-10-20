# "Квоти й запас" shows a percentage as a count, and hides the providers that are spent

Owner screenshot, 2026-10-06, the "Квоти й запас" block. Compared with `/etc/litellm/quota-state.json` (read at 13:54 UTC):

| Window | Card | Truth |
|---|---|---|
| cloudflare day | «лишилось 88,91 з 100» | 8 891 of 10 000 neurons |
| github_copilot monthly | «100 з 100» | 200 of 200 requests |
| openrouter-free free band | «100 з 100» | 1 000 of 1 000 requests |
| openrouter-free credit (usd) | not shown at all | 102 % used, left -$0.20 |
| opencode-go rolling / weekly | «100 з 100», green | the monthly window has been at 0 until 10-11 22:23 UTC ("rate-limited"); the green bars read as a big reserve |
| mistral, modelscope | missing | `quota_gate` holds both out of every candidate list: Mistral with a 402 until 11-01; ModelScope with `insufficient balance`, and `/magicubes/balance` answers 0 |

## Acceptance
- **Real units.** A window shows `left / limit` in its own unit (neurons, requests, USD, %). A percent-only window says «%».
- **No window is hidden.** The credit/balance windows are shown. A negative balance reads «баланс вичерпано (-$0.20)».
- **The binding window leads.** A provider whose binding window is spent shows «вичерпано до {date}» first. Its other windows are dimmed under it, never green.
- **Spent providers are listed.** Every provider that `quota_gate.spent_now` (or a learned balance refusal) holds out is listed in the block with its reason and return time, even with no window of its own. The data comes from the same carried files the /providers card uses; one `rigcore/panel` function serves both.
- **Tier 3.** At 1440 and 390, light and dark.

## Closed 2026-10-11

Built by a6b8b937 (archive: «panel: the lane setting per price class, real-unit quotas, spent/held…»): rigcore/panel/allowance.py reads each window in its own unit; now.html words o_spent 'вичерпано до {at}', o_out 'баланс вичерпано ({v})' and o_pct 'лишилось {l} % з 100 %'; tests/test_panel_allowance.py.
