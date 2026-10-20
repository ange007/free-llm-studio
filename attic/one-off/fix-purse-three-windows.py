"""The subscription has three budget windows; the capacity math looked at one.

Live from the provider (`GET /zen/go/v1/usage`, 04.09.2026 22:1x):

    rolling  6%   resets 2026-09-04T23:15   ($12 per 5 hours)
    weekly   3%   resets 2026-09-07T00:00   ($30 per week)
    monthly  58%  resets 2026-09-11T22:24   ($60 per month)

`purse_capacity()` read **monthly only**. Today that happens to be the tightest window, so the answer
was right — glm-5.2 came out at 24 steps/day, and the arithmetic checks out by hand: $60 × 42% = $25.2,
a 100k-token step at $1.4/M costs $0.14, seven days to reset, 25.2 / 0.14 / 7 ≈ 25.

But "right by coincidence" stops being right the day the windows line up differently. Right after a
monthly reset the monthly window is nearly free while the weekly one may be nearly spent, and the
planner would happily promote a model the purse cannot pay for that week.

Each window now contributes a sustainable daily budget and the smallest wins:

  * **weekly / monthly** — what is left, divided by the days until it resets. That is the honest daily
    allowance of a window that does not refill until then.
  * **rolling** — it refills every five hours, so its sustainable daily contribution is the whole
    window budget times 24/5. It is therefore almost never the binding one over a day, which is
    correct: what the rolling window really limits is a *burst*, not a day, and a burst that hits it
    gets a 429 the chain already handles.

What this does NOT model, and should be said plainly: a hundred calls inside one hour can exhaust the
rolling window while every daily number still looks healthy. Guarding that needs a live check before a
burst, not a capacity estimate — noted in the docstring rather than pretended away.
"""
import pathlib

PATH = pathlib.Path('/usr/local/bin/model-plan')
source = PATH.read_text(encoding='utf-8')

if 'WINDOW_HOURS' in source:
    raise SystemExit('already patched')

OLD = """    month = (snap.get("windows") or {}).get("monthly") or {}
    percent = float(month.get("percent") or 0)
    left = monthly * max(0.0, 1.0 - percent / 100.0)
    window = float(pol.get("step_context_tokens") or 100000)
    per_step = price_in * window / 1e6 + float(item.get("purse_out") or 0) * 1500 / 1e6
    if per_step <= 0:
        return None
    days = 1.0
    resets = str(month.get("resets_at") or "")[:10]
    if resets:
        try:
            end = datetime.date.fromisoformat(resets)
            days = max(1.0, float((end - datetime.date.today()).days))
        except Exception:                                    # noqa: BLE001
            days = 1.0
    return int(left / per_step / days)"""

NEW = """    window = float(pol.get("step_context_tokens") or 100000)
    per_step = price_in * window / 1e6 + float(item.get("purse_out") or 0) * 1500 / 1e6
    if per_step <= 0:
        return None

    # All three windows of the plan, not just the month. A window that does not refill until its reset
    # gives (what is left) / (days until then); the rolling one refills every five hours, so its
    # sustainable daily share is the whole budget times 24/5 — which is why it practically never binds
    # over a day. It binds over a burst, and that is a 429 the chain handles, not a capacity number.
    WINDOW_HOURS = {"rolling": 5.0, "weekly": 168.0, "monthly": 720.0}
    windows = snap.get("windows") or {}
    budgets = []

    for name in ("rolling", "weekly", "monthly"):
        budget = float(caps.get(name) or 0)
        if not budget:
            continue
        state = windows.get(name) or {}
        left = budget * max(0.0, 1.0 - float(state.get("percent") or 0) / 100.0)
        hours = WINDOW_HOURS[name]
        if hours <= 24.0:
            budgets.append(budget * 24.0 / hours)
            continue
        days = 1.0
        resets = str(state.get("resets_at") or "")[:10]
        if resets:
            try:
                end = datetime.date.fromisoformat(resets)
                days = max(1.0, float((end - datetime.date.today()).days))
            except Exception:                                # noqa: BLE001
                days = 1.0
        budgets.append(left / days)

    if not budgets:
        return None

    return int(min(budgets) / per_step)"""

if OLD not in source:
    raise SystemExit('anchor not found - read purse_capacity() before editing')

PATH.write_text(source.replace(OLD, NEW, 1), encoding='utf-8')
print('model-plan: purse capacity now takes the tightest of the three windows')
