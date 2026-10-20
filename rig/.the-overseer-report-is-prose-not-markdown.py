#!/usr/bin/env python3
"""`rig-overseer` sends its report as plain text instead of escaping it into unreadability.

The defect being fixed: every daily run, Telegram refused the report's first send with
`400 Bad Request: can't parse entities: Can't find end of the entity starting at byte offset 3623`
(measured on the 2026-09-20 run, and again at offset 1622 for the second chunk), and the run fell back
to plain text. So the report always arrived - unformatted - and an error line was logged every day.

The first attempt at a fix, earlier on 2026-09-21, added `_escape_markdown()` and escaped `_*`[]()`
before sending with `parse_mode="Markdown"`. That does stop the 400, and it is the wrong trade: escaping
every special character means *nothing* renders as Markdown, so the deliberate markup in the report
(`report += "... one bounded call to `%s` ..."`, line ~1101) arrives as `` \`plan\` ``, and every path,
identifier and parenthesis in the digest - which is most of it - arrives with a backslash in front.
That is strictly worse to read than the plain text the fallback had been delivering all along.

What this report actually is: prose for a person reading on a phone, dense with `/var/lib/...` paths,
ids like `rig-overseer-2026-09-20-...`, model names like `gemini-3.6-flash`, and parenthetical asides.
It has no formatting worth the parser. Telegram renders backticks and asterisks as themselves in plain
text, which reads fine.

So: one send, no `parse_mode`, no escaping, no daily error line, and the message a person receives is
the message the pass composed.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/rig-overseer"
REMOTE = "/usr/local/bin/rig-overseer"
BAK = REMOTE + ".bak-prose-not-markdown"
MARKER = "this report is prose, not Markdown"

OLD_SEND = '''    ids = []
    for part in chunk(text):
        sent = False
        for mode in ("Markdown", None):
            escaped_part = _escape_markdown(part) if mode else part
            payload = {"chat_id": chats[0], "text": escaped_part, "disable_web_page_preview": True}
            if mode:
                payload["parse_mode"] = mode
            status, said = http("https://api.telegram.org/bot%s/sendMessage" % token, body=payload,
                                timeout=60)
            if status == 200:
                try:
                    ids.append((json.loads(said).get("result") or {}).get("message_id"))
                except ValueError:
                    ids.append(None)
                log.append("  Telegram accepted a message%s: message_id %s"
                           % ("" if mode else " (plain text, Markdown was refused)", ids[-1]))
                sent = True
                break
            log.append("  [!!] Telegram refused (%s, parse_mode=%s): %s" % (status, mode, said[:200]))
        if not sent:
            log.append("  [!!] a part of the report was not delivered")
    return [i for i in ids if i]
'''

NEW_SEND = '''    ids = []
    for part in chunk(text):
        # Sent without `parse_mode`, deliberately: this report is prose, not Markdown. Telegram refused
        # every first attempt with `400 ... can't parse entities` (measured 2026-09-20, byte offsets
        # 3623 and 1622) because the digest is dense with paths, ids like `rig-overseer-2026-09-20-...`,
        # model names like `gemini-3.6-flash` and parenthetical asides - unmatched `_`, `(` and `` ` ``
        # by the parser's reckoning, ordinary prose by anyone else's.
        #
        # Escaping them to satisfy the parser was tried on 2026-09-21 and reverted the same day: it
        # silences the 400 by making *nothing* render, so `` `plan` `` arrives as `` \\`plan\\` `` and a
        # backslash lands in front of every path in the report. Worse to read than the plain text the
        # fallback had been delivering all along, which is what this now sends on the first and only
        # attempt - one call, and no error line every night.
        payload = {"chat_id": chats[0], "text": part, "disable_web_page_preview": True}
        status, said = http("https://api.telegram.org/bot%s/sendMessage" % token, body=payload,
                            timeout=60)
        if status == 200:
            try:
                ids.append((json.loads(said).get("result") or {}).get("message_id"))
            except ValueError:
                ids.append(None)
            log.append("  Telegram accepted a message: message_id %s" % ids[-1])
            continue
        log.append("  [!!] Telegram refused (%s): %s" % (status, said[:200]))
        log.append("  [!!] a part of the report was not delivered")
    return [i for i in ids if i]
'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        if src.count(OLD_SEND) != 1:
            print("the send loop is not where it was expected (%d matches) - aborting"
                  % src.count(OLD_SEND), file=sys.stderr)
            return 1
        src = src.replace(OLD_SEND, NEW_SEND, 1)
        # `_escape_markdown` now has no caller. Left defined but marked, rather than deleted, so the
        # next reader sees why it is not used instead of reinventing it.
        src = src.replace(
            'def _escape_markdown(text):\n    """Escape Telegram Markdown special characters to render text as literal.',
            'def _escape_markdown(text):\n    """UNUSED since 2026-09-21 - kept as a warning, not as a tool.\n\n'
            '    Escaping every special character silences Telegram\'s parse error by making nothing render:\n'
            '    `` `plan` `` becomes `` \\\\`plan\\\\` `` and a backslash lands in front of every path in the\n'
            '    report. `tell()` sends plain text instead - see the comment there.\n\n'
            '    Escape Telegram Markdown special characters to render text as literal.', 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    live = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if live.isdigit() and int(live) > 0:
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/rig-overseer.prose-not-markdown"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=120)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    after = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip()
    if not after.isdigit() or int(after) < 1:
        print("post-install verify failed", file=sys.stderr)
        return 1
    in_bak = ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip()
    if not in_bak.isdigit() or int(in_bak) != 0:
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    print("installed and verified (timer-driven oneshot - nothing to restart)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
