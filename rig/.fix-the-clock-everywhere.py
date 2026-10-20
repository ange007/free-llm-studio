# -*- coding: utf-8 -*-
"""One timezone bug, five tools. `startTime` is naive UTC; the database session is Europe/Kyiv.

Measured on the live database:

    db now                       tz             newest row               gap
    2026-09-08 22:24:06+03       Europe/Kyiv    2026-09-08 19:23:58      03:00:08

    rows in the last 30 minutes:   by now() -> 0        by UTC -> 300
    rows in the last 24 hours:     by now() -> 13,383   by UTC -> 14,777

LiteLLM writes `startTime` as a naive UTC timestamp. Postgres compares it against `now()`, which is +03
here, so every window is shifted three hours into the past:

* `model-health`'s 30-minute window selected **zero rows, always** - which is why its rest rule had never
  fired and why nobody noticed for as long as it existed;
* `model-daily-cap`'s `date_trunc('day', now())` means "today" starts at 21:00 UTC the previous day: between
  midnight and 03:00 local its daily counters read near zero, and at every other hour they include three
  hours of the previous UTC day. That is the tool that decides when an allowance is spent;
* `provider-state`'s per-provider counters for "today" are shifted the same way, which is what the panel
  shows;
* `model-reliability` and `model-usage` are off by three hours at the edge of their window - least harmful,
  same cause.

The fix is one expression: `(now() at time zone 'UTC')`. Applied to every place that compares `startTime`
with a clock, and nowhere else - a query about our own state (a room's age, a pause's date) is correctly in
local time.

`model-refusals`, `model-guard` and `model-usage-json` already use a UTC-aware predicate; they are left
alone, and this script says so rather than touching them.
"""
import io
import re

TOOLS = ("/usr/local/bin/model-daily-cap", "/usr/local/bin/model-health",
         "/usr/local/bin/model-reliability", "/usr/local/bin/model-usage",
         "/usr/local/bin/provider-state")

PATTERNS = (
    # `now() - interval '...'` and `now() > ...` in a predicate over startTime
    (re.compile(r"now\(\) - interval"), "(now() at time zone 'UTC') - interval"),
    (re.compile(r"date_trunc\('day', now\(\)\)"), "date_trunc('day', (now() at time zone 'UTC'))"),
)

for path in TOOLS:
    try:
        text = io.open(path, encoding="utf-8").read().replace("\r\n", "\n")
    except OSError as error:
        print("  %-28s %s" % (path.split("/")[-1], str(error)[:60]))
        continue
    if "at time zone 'UTC'" in text and "now() - interval" not in text \
            and "date_trunc('day', now())" not in text:
        print("  %-28s already UTC-aware" % path.split("/")[-1])
        continue
    before = text
    changed = 0
    for pattern, replacement in PATTERNS:
        text, count = pattern.subn(replacement, text)
        changed += count
    if not changed:
        print("  %-28s nothing to change" % path.split("/")[-1])
        continue
    # A note at the top of the file, once, so the next reader does not "simplify" it back.
    marker = "# The spend log's `startTime` is naive UTC while this database's session is local time"
    if marker not in text:
        lines = text.split("\n")
        for index, line in enumerate(lines[:40]):
            if line.startswith("import ") or line.startswith("from "):
                lines.insert(index, marker + " (+03).\n"
                             "# Every window over that column therefore uses `(now() at time zone 'UTC')`:\n"
                             "# with a bare `now()` the last 30 minutes selected 0 rows while 300 requests\n"
                             "# were in it, and \"today\" began at 21:00 the previous day.")
                break
        text = "\n".join(lines)
    io.open(path + ".bak-utc", "w", encoding="utf-8").write(before)
    io.open(path, "w", encoding="utf-8", newline="\n").write(text)
    print("  %-28s %d window(s) moved to UTC" % (path.split("/")[-1], changed))
