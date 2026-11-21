# -*- coding: utf-8 -*-
"""One notification channel for the gateway's guards, and a self-test that proves it.

Measured before this: `TG_ALLOWED_CHATS` in `/etc/litellm/.env` is empty, `tell()` exists in exactly one
tool (`litellm-unpin`) and returns after printing "(nobody to tell)". So four self-inflicted repair
rollbacks, a "still dead: all five tiers" event, nine silent crashes of `model-daily-cap` and every deny
this fleet has ever added were journal-only - visible only to whoever thought to run `journalctl`.

The chat is not invented: the bridge on LXC 109 has been posting cards to a paired chat all along, and its
own state file holds the ids. They are copied into the gateway's `.env`, which is already 0600.

`rig-notify` is deliberately small and has no dependencies beyond the standard library:

    rig-notify "text"          - send to every allowed chat, exit 1 if nobody could be told
    rig-notify --self-test     - send a marked line and print the status per chat
    rig-notify --quiet "text"  - the same, but a failure is not printed (for a guard's own tail)

An identical message inside 30 minutes is dropped: a guard that runs every 15 minutes and finds the same
thing must not turn the chat into a log. `chat:thread` is accepted, because a forum topic is addressed by
a thread id and the bridge uses one topic per task.
"""
import io
import os
import stat

NOTIFY = "/usr/local/bin/rig-notify"
ENV = "/etc/litellm/.env"
CHAT_FILE = "/tmp/tg-chat"

TOOL = r'''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tell a human. One channel, used by every guard, with a self-test - because a silent guard is no guard.

Reads `TG_BOT_TOKEN` and `TG_ALLOWED_CHATS` from /etc/litellm/.env (0600). A chat may be written as
`<chat_id>` or `<chat_id>:<thread_id>`, the second form for a forum topic.

Exit codes: 0 sent (or deliberately suppressed as a duplicate), 1 nobody could be told. A caller that
cares can print the failure; a caller that does not can pass `--quiet`.
"""
import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ENV = os.environ.get("LITELLM_ENV", "/etc/litellm/.env")
STATE = "/var/lib/rig-notify/sent.json"
REPEAT_AFTER = 1800          # the same text again inside half an hour is a log, not a notification


def env_value(name):
    try:
        for line in io.open(ENV, encoding="utf-8"):
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def recent(text):
    """Was this exact text sent inside the repeat window? Keeps a guard's every-15-minutes quiet."""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    now = time.time()
    try:
        sent = json.load(io.open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        sent = {}
    sent = {key: when for key, when in sent.items()
            if isinstance(when, (int, float)) and now - when < 86400}
    was = sent.get(digest)
    sent[digest] = now
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with io.open(STATE + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(sent, fh)
        os.replace(STATE + ".tmp", STATE)
    except OSError:
        pass
    return bool(was and now - was < REPEAT_AFTER)


def send(token, chat, text):
    """One message. Returns "" on success or the reason it failed."""
    thread = ""
    if ":" in chat:
        chat, thread = chat.split(":", 1)
    fields = {"chat_id": chat, "text": text, "disable_web_page_preview": "true"}
    if thread.strip().isdigit():
        fields["message_thread_id"] = thread.strip()
    body = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=body)
    try:
        answer = json.loads(urllib.request.urlopen(request, timeout=20).read().decode("utf-8"))
        return "" if answer.get("ok") else str(answer.get("description") or "refused")[:120]
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read().decode("utf-8")).get("description") or ""
        except Exception:                                         # noqa: BLE001
            detail = ""
        return ("HTTP %s %s" % (error.code, detail))[:120]
    except Exception as error:                                    # noqa: BLE001
        return str(error)[:120]


def main():
    argv = [a for a in sys.argv[1:]]
    quiet = "--quiet" in argv
    self_test = "--self-test" in argv
    argv = [a for a in argv if not a.startswith("--")]
    text = " ".join(argv).strip()
    if self_test and not text:
        text = ("rig-notify self-test from %s at %s - if you can read this, the guards can reach you"
                % (os.uname().nodename, time.strftime("%H:%M:%S")))
    if not text:
        print("usage: rig-notify [--quiet] \"what happened\"   |   rig-notify --self-test")
        return 2

    token = env_value("TG_BOT_TOKEN")
    chats = [c.strip() for c in env_value("TG_ALLOWED_CHATS").split(",") if c.strip()]
    if not token or not chats:
        if not quiet:
            print("nobody to tell: TG_BOT_TOKEN or TG_ALLOWED_CHATS is empty in %s" % ENV)
        return 1
    if not self_test and recent(text):
        return 0                                                  # said this already, within the window

    sent = 0
    for chat in chats:
        problem = send(token, chat, text)
        if problem:
            if not quiet or self_test:
                print("  %-16s not delivered: %s" % (chat.split(":")[0], problem))
        else:
            sent += 1
            if self_test:
                print("  %-16s delivered" % chat.split(":")[0])
    if not sent and not quiet:
        print("nobody was told (%d chat(s) tried)" % len(chats))
    return 0 if sent else 1


if __name__ == "__main__":
    sys.exit(main())
'''

io.open(NOTIFY, "w", encoding="utf-8", newline="\n").write(TOOL)
os.chmod(NOTIFY, 0o755)
print("  wrote %s" % NOTIFY)

# The chat ids the bridge is already paired with, copied in without ever being printed.
chats = ""
if os.path.exists(CHAT_FILE):
    chats = io.open(CHAT_FILE, encoding="utf-8").read().strip()
if not chats:
    raise SystemExit("  no chat id at %s - the .env is left alone" % CHAT_FILE)

lines = io.open(ENV, encoding="utf-8").read().split("\n")
mode = stat.S_IMODE(os.stat(ENV).st_mode)
out, replaced = [], False
for line in lines:
    if line.startswith("TG_ALLOWED_CHATS="):
        out.append('TG_ALLOWED_CHATS="%s"' % chats)
        replaced = True
    else:
        out.append(line)
if not replaced:
    out.append('TG_ALLOWED_CHATS="%s"' % chats)
io.open(ENV + ".tmp", "w", encoding="utf-8", newline="\n").write("\n".join(out))
os.chmod(ENV + ".tmp", mode)
os.replace(ENV + ".tmp", ENV)
print("  TG_ALLOWED_CHATS set from the bridge's paired chats: %d chat(s), %d characters, file still %o"
      % (len([c for c in chats.split(",") if c.strip()]), len(chats), mode))
