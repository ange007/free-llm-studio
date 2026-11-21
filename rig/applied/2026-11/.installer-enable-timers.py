# -*- coding: utf-8 -*-
"""The timers were installed and never started, so on a fresh host nothing ever measured anything.

`systemctl list-timers 'model-*'` on the finished install: **0 timers listed**. The unit files were copied
and `daemon-reload` was run, and that is where it stopped - so `model-guard` would never measure a lane,
`model-refusals` would never deny a route, and the whole point of the thing would sit there as a proxy.

Enabling them is the last step of the install and belongs after the gateway has answered: a timer that fires
into a dead proxy writes a scary journal entry for no reason. The sweep and the autoroute timers are
`Persistent=true`, so a host that was off at 04:55 catches up rather than skipping a day.
"""
import io

INSTALL = "/mnt/mega/free-llm/install.sh"
text = io.open(INSTALL, encoding="utf-8").read()

if "the watchdogs" in text and "systemctl enable --now" in text.split("the watchdogs")[1][:400]:
    print("  the timers are already enabled by the installer")
    raise SystemExit(0)

anchor = 'step "a key for your agents"'
NEW = '''step "the watchdogs"
# Installed above, started here: a timer that fires into a proxy which is not up yet writes an alarming
# journal entry for nothing. The gateway answered a moment ago, so now they can run.
started=0
for timer in /etc/systemd/system/model-*.timer /etc/systemd/system/litellm-unpin.timer \\
             /etc/systemd/system/openrouter-watch.timer /etc/systemd/system/opencode-usage.timer; do
    [ -f "$timer" ] || continue
    name="$(basename "$timer")"
    systemctl enable --now "$name" >/dev/null 2>&1 && started=$((started + 1))
done
note "$started timers enabled"
systemctl list-timers 'model-*' --no-pager 2>/dev/null | sed -n '2,4p' | sed 's/^/   /'

'''
io.open(INSTALL, "w", encoding="utf-8", newline="\n").write(text.replace(anchor, NEW + anchor, 1))
print("  the installer enables the timers after the gateway answers")
