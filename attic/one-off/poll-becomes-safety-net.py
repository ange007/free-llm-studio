"""Polling becomes a safety net, because the webhooks are proven to work.

Measured 04.09.2026: the bridge's listener has taken **176 800 batches**, and both conversations
running right now push their events through it within a second:

    19:58:41 вебхук: партія 176450 (події, розмова b5dd204c)
    20:02:12 вебхук: партія 176800 (події, розмова c9eab434)

Meanwhile the loop still polls a running conversation every **1.5 s** — a leftover from before the
hooks existed. Every one of those is an HTTP call to the canvas for information a hook already
delivered, times two concurrent runs plus reviewers.

A hook makes its conversation due immediately (`hook_touch` clears `_DUE`), so nothing about
responsiveness depends on the interval any more. What the interval still covers is the case where a
hook is lost: the canvas restarts, a batch is dropped, or a conversation is created outside the bridge.
That is a safety net, and a safety net does not need to run every second and a half.

    POLL_RUNNING  1.5 -> 12
    POLL_SECONDS  3   -> 20
    POLL_IDLE     4   -> 30
    POLL_DONE     15  -> 30

The values stay in the compose file, so a hook outage is one edit away from being covered again.
"""
import pathlib
import re

PATH = pathlib.Path('/opt/stacks/oh-telegram/compose.yaml')
BACKUP = pathlib.Path('/opt/stacks/oh-telegram/compose.yaml.bak-pollnet')

source = PATH.read_text(encoding='utf-8')

if 'POLL_RUNNING=12' in source:
    raise SystemExit('already applied')

BACKUP.write_text(source, encoding='utf-8')

NEW = {'POLL_SECONDS': '20', 'POLL_RUNNING': '12', 'POLL_IDLE': '30', 'POLL_DONE': '30'}

for name, value in NEW.items():
    pattern = re.compile(r'(-\s*' + name + r'=)([0-9.]+)')
    match = pattern.search(source)

    if not match:
        print(f'{name}: не знайдено')
        continue

    print(f'{name}: {match.group(2)} -> {value}')
    source = pattern.sub(r'\g<1>' + value, source, count=1)

NOTE = """      # Опитування - сітка, а не спосіб дізнатись новини. Вебхуки заміряні 04.09.2026: слухач узяв
      # 176 800 партій, події доходять за секунду, а `hook_touch` робить розмову вимогою негайно.
      # Тому інтервал накриває лише втрачений хук: перезапуск канви, скинута партія, розмова,
      # створена повз місток. Було 1.5 с на живу розмову - виклик по інформацію, яка вже прийшла.
"""

anchor = '      - POLL_SECONDS=20'

if anchor in source and NOTE not in source:
    source = source.replace(anchor, NOTE + anchor, 1)

PATH.write_text(source, encoding='utf-8')

import yaml

yaml.safe_load(PATH.read_text(encoding='utf-8'))
print('compose.yaml: yaml OK, backup', BACKUP.name)
