"""Give our HTTP callers a User-Agent, because Cloudflare bans the default one.

Measured 04.09.2026. The same request, same key, same session header:

    User-Agent: Python-urllib/3.13   -> HTTP 403, "error code: 1010"
    User-Agent: curl/8.14.1          -> HTTP 200
    User-Agent: openhands-rig/1.0    -> HTTP 200

Cloudflare error 1010 is a client-signature ban, not an authorisation problem — so every measurement
this rig took against `opencode.ai` through Python failed, while the same call from `curl` worked. The
consequences were not obvious anywhere:

  * `model-score` reported `0/7` for `glm-5.3` and `glm-5.2` with "code: HTTP 403; algo: HTTP 403; …";
  * last night `model-widen` reported 0 of 8 new models passing the tool-call check, several of them
    on this provider;
  * `model-advise` skips any model without a bench number, so all 34 opencode-go models — including
    `qwen3.7-max`, the highest-quality entry we have (overall 76) — were **invisible to the ranker**,
    and the rack kept routing to a 30B nano (overall 48, reasoning 0.0).

The header is deliberately honest: it names this rig rather than pretending to be a browser.
"""
import pathlib

UA = 'openhands-rig/1.0'

TARGETS = [
    {
        'path': '/usr/local/bin/model-score',
        'old': '    headers = {"Content-Type": "application/json"}',
        'new': f'    # Cloudflare bans the default Python-urllib signature with 403 "error code: 1010" —\n'
               f'    # measured against opencode.ai, where the same call from curl returns 200.\n'
               f'    headers = {{"Content-Type": "application/json", "User-Agent": "{UA}"}}',
    },
    {
        'path': '/usr/local/bin/model-probe',
        'old': '    headers = {"Content-Type": "application/json"}',
        'new': f'    # Cloudflare bans the default Python-urllib signature with 403 "error code: 1010" —\n'
               f'    # measured against opencode.ai, where the same call from curl returns 200.\n'
               f'    headers = {{"Content-Type": "application/json", "User-Agent": "{UA}"}}',
    },
]

for target in TARGETS:
    path = pathlib.Path(target['path'])
    source = path.read_text(encoding='utf-8')

    if 'User-Agent' in source:
        print(f"{path.name}: вже є")
        continue

    if target['old'] not in source:
        print(f"{path.name}: ЯКОРЯ НЕМА")
        continue

    path.write_text(source.replace(target['old'], target['new'], 1), encoding='utf-8')
    print(f'{path.name}: додано')

# model-catalog builds its headers in one helper, so the UA goes there once.
catalog = pathlib.Path('/usr/local/bin/model-catalog')
text = catalog.read_text(encoding='utf-8')

if 'User-Agent' in text:
    print('model-catalog: вже є')
else:
    anchor = 'def get(url, headers=()):'
    body = text.split(anchor, 1)

    if len(body) != 2:
        raise SystemExit('model-catalog: get() not found')

    # The first line of the body sets up the header dict; find it and add the UA next to it.
    old_head = '    head.update(dict(headers))'

    if old_head not in text:
        raise SystemExit('model-catalog: header setup not found')

    catalog.write_text(text.replace(
        old_head,
        '    # Cloudflare 403 "error code: 1010" is a client-signature ban: the default urllib\n'
        f'    # User-Agent is refused where curl is served.\n'
        f'    head["User-Agent"] = "{UA}"\n'
        + old_head,
        1,
    ), encoding='utf-8')
    print('model-catalog: додано')
