# -*- coding: utf-8 -*-
"""The gateway was down for an hour and three quarters and nothing could say so.

Measured: the hypervisor rebooted (`uptime` said 1:43 when the gateway was found stopped) and LXC 104 had
`onboot: 0`, so it never came back. Every lane was unreachable for that time - the rooms, the workstations,
the panel's routing page. `onboot: 1` and `startup: order=2` are now set, which fixes *this* cause.

What has no fix from inside is the reporting: `rig-notify` lives on 104, so a gateway that is down cannot
tell anybody it is down. The watchdog has to sit somewhere that stays up, and the hypervisor is the only
place that can both see the container and start it.

So: a five-minute timer on the hypervisor that

* starts the container if it is not running (and says it did);
* asks `/health/readiness` inside it, and restarts `litellm` once if the container is up but the proxy is
  not answering;
* reports through Telegram - reading the bot token from the bridge's own `.env` on LXC 109, which stays up
  independently of the gateway - and only when the state *changes*, so a healthy fleet is silent.

The state file makes it quiet: a message on the way down and a message on the way back, never once every
five minutes. The token is read at call time and never written anywhere.
"""
import io
import os
import subprocess

WATCH = "/usr/local/bin/rig-gateway-watch"

BODY = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Keep the LLM gateway (LXC 104) up, and say so when it was not.

Runs on the hypervisor because that is the only place that can see the container and start it - and
because `rig-notify`, which lives inside the gateway, cannot report a gateway that is down. Measured cause
for its existence: the host rebooted, 104 had `onboot: 0`, and the fleet had no models for 1 h 43 min
before a human noticed.

Reports only on a change of state, so silence means healthy.
"""
import io
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

GATEWAY = "104"
BRIDGE = "109"                      # keeps running independently: its .env holds the chat and the token
STATE = "/var/lib/rig-gateway-watch/state.json"
READINESS = "http://127.0.0.1:4000/health/readiness"


def run(*command, **kwargs):
    return subprocess.run(command, capture_output=True, text=True,
                          timeout=kwargs.get("timeout", 120), check=False)


def telegram(text):
    """Tell the operator, with the bridge's own token. Never writes the token anywhere."""
    got = run("pct", "exec", BRIDGE, "--", "sh", "-c",
              "grep -m1 '^TG_BOT_TOKEN=' /opt/stacks/oh-telegram/.env | cut -d= -f2-")
    token = (got.stdout or "").strip().strip('"').strip("'")
    chats = run("pct", "exec", BRIDGE, "--", "sh", "-c",
                "docker exec oh-telegram python3 -c \"import io,json;"
                "print(','.join(str(c) for c in (json.load(io.open('/data/state.json')).get('paired') or [])))\"")
    ids = [c.strip() for c in (chats.stdout or "").strip().split(",") if c.strip()]
    if not token or not ids:
        print("nobody to tell: no token or no paired chat on the bridge")
        return False
    sent = 0
    for chat in ids:
        body = urllib.parse.urlencode({"chat_id": chat, "text": text,
                                       "disable_web_page_preview": "true"}).encode()
        try:
            urllib.request.urlopen(
                urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=body),
                timeout=20).read()
            sent += 1
        except Exception as error:                                # noqa: BLE001
            print("Telegram refused for %s: %s" % (chat.split(':')[0], str(error)[:90]))
    return sent > 0


def state():
    try:
        return json.load(io.open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def remember(data):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with io.open(STATE + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(STATE + ".tmp", STATE)


def main():
    was = state()
    healthy_before = bool(was.get("healthy", True))
    notes = []

    status = (run("pct", "status", GATEWAY).stdout or "").strip()
    if "running" not in status:
        notes.append("the container was %s" % (status.replace("status: ", "") or "not running"))
        started = run("pct", "start", GATEWAY, timeout=300)
        if started.returncode:
            healthy = False
            notes.append("`pct start` failed: %s" % (started.stderr or "").strip()[:120])
            if healthy_before:
                telegram("the LLM gateway (CT %s) is down and could not be started: %s"
                         % (GATEWAY, "; ".join(notes)))
            remember({"healthy": False, "when": int(time.time()), "why": "; ".join(notes)})
            return 1
        time.sleep(40)

    ready = run("pct", "exec", GATEWAY, "--", "curl", "-s", "-o", "/dev/null",
                "-w", "%{http_code}", READINESS, timeout=90)
    code = (ready.stdout or "").strip()[-3:]
    if code != "200":
        notes.append("readiness answered %s" % (code or "nothing"))
        run("pct", "exec", GATEWAY, "--", "systemctl", "restart", "litellm", timeout=300)
        time.sleep(45)
        again = run("pct", "exec", GATEWAY, "--", "curl", "-s", "-o", "/dev/null",
                    "-w", "%{http_code}", READINESS, timeout=90)
        code = (again.stdout or "").strip()[-3:]
        notes.append("after a restart of litellm it answered %s" % (code or "nothing"))

    healthy = code == "200"
    if healthy and not healthy_before:
        telegram("the LLM gateway is answering again (%s)" % ("; ".join(notes) or "no detail"))
    elif not healthy and healthy_before:
        telegram("the LLM gateway is not answering: %s" % ("; ".join(notes) or "no detail"))

    remember({"healthy": healthy, "when": int(time.time()), "why": "; ".join(notes)})
    print("gateway %s%s" % ("healthy" if healthy else "DOWN",
                            (" - " + "; ".join(notes)) if notes else ""))
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
'''

io.open(WATCH, "w", encoding="utf-8", newline="\n").write(BODY)
os.chmod(WATCH, 0o755)

UNIT = """[Unit]
Description=Keep the LLM gateway up, and report from outside it

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-gateway-watch
TimeoutStartSec=600
"""
TIMER = """[Unit]
Description=Five-minute check that the LLM gateway is answering

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=30s
Persistent=true

[Install]
WantedBy=timers.target
"""
io.open("/etc/systemd/system/rig-gateway-watch.service", "w", encoding="utf-8", newline="\n").write(UNIT)
io.open("/etc/systemd/system/rig-gateway-watch.timer", "w", encoding="utf-8", newline="\n").write(TIMER)
subprocess.run(["systemctl", "daemon-reload"], check=False)
subprocess.run(["systemctl", "enable", "--now", "rig-gateway-watch.timer"], check=False)
print("  wrote %s and its five-minute timer" % WATCH)
first = subprocess.run([WATCH], capture_output=True, text=True, timeout=600)
print("  first run: %s" % (first.stdout or first.stderr or "").strip()[:200])
