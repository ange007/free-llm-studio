"""Send `x-opencode-session` on every OpenCode Go request.

The provider wrote: "У деяких ваших запитах до OpenCode Go відсутній заголовок x-opencode-session."
It groups requests into sessions by that header; without it our calls arrive unattributed. Worth
noting alongside: two of last night's new-model probes to the same endpoint came back
`401 ModelError` and `403 DataPolicyError`, so the header is worth re-measuring against those.

Four call sites, all on this box:

  * `model-plan`    — writes the LiteLLM deployments, so the header must be emitted into
                      `litellm_params.extra_headers`; otherwise the next `--write` drops it again;
  * `model-probe`   — direct latency / tool-call probes;
  * `model-score`   — direct scoring calls;
  * `model-catalog` — fetches the provider's model list.

The id lives in `/etc/litellm/opencode-session` so every caller sends the same one and a restart does
not invent a new session. It is an opaque grouping key, not a credential.

Each step is keyed on its own marker, so re-running this is safe and reports honestly which steps were
already in place.
"""
import pathlib
import uuid

SESSION_FILE = pathlib.Path('/etc/litellm/opencode-session')

if not SESSION_FILE.exists():
    SESSION_FILE.write_text(f'rig-{uuid.uuid4()}\n', encoding='utf-8')
    SESSION_FILE.chmod(0o644)

print('session:', SESSION_FILE.read_text(encoding='utf-8').strip())

READ_SESSION = '''def _opencode_session():
    try:
        return open("/etc/litellm/opencode-session", encoding="utf-8").read().strip()
    except OSError:
        return "rig"
'''

STEPS = [
    {
        'path': '/usr/local/bin/model-plan',
        'label': 'model-plan (header table)',
        'marker': 'EXTRA_HEADERS = {',
        'old': 'API_BASE = {"opencode-go": "https://opencode.ai/zen/go/v1"}',
        'new': 'API_BASE = {"opencode-go": "https://opencode.ai/zen/go/v1"}\n\n'
               '# Headers a deployment must carry. `x-opencode-session` groups our calls on the provider side;\n'
               '# the value is an opaque id shared by every caller on this box.\n'
               + READ_SESSION
               + '\n\nEXTRA_HEADERS = {"opencode-go": {"x-opencode-session": _opencode_session()}}',
    },
    {
        'path': '/usr/local/bin/model-plan',
        'label': 'model-plan (emit)',
        'marker': 'params["extra_headers"]',
        'old': '        params["drop_params"] = True',
        'new': '        params["drop_params"] = True\n'
               '        # The provider complained that some of our calls arrive with no session header.\n'
               '        provider_headers = EXTRA_HEADERS.get(item["provider"])\n'
               '        if provider_headers:\n'
               '            params["extra_headers"] = dict(provider_headers)',
    },
    {
        'path': '/usr/local/bin/model-probe',
        'label': 'model-probe',
        'marker': 'x-opencode-session',
        'old': '    headers = {"Content-Type": "application/json"}',
        'new': '    headers = {"Content-Type": "application/json"}\n'
               '    # OpenCode Go groups requests by session; ours were arriving without one.\n'
               '    if "opencode.ai" in url:\n'
               '        try:\n'
               '            headers["x-opencode-session"] = open("/etc/litellm/opencode-session", encoding="utf-8").read().strip()\n'
               '        except OSError:\n'
               '            pass',
    },
    {
        'path': '/usr/local/bin/model-score',
        'label': 'model-score',
        'marker': 'x-opencode-session',
        'old': '    headers = {"Content-Type": "application/json"}',
        'new': '    headers = {"Content-Type": "application/json"}\n'
               '    # OpenCode Go groups requests by session; ours were arriving without one.\n'
               '    if "opencode.ai" in url:\n'
               '        try:\n'
               '            headers["x-opencode-session"] = open("/etc/litellm/opencode-session", encoding="utf-8").read().strip()\n'
               '        except OSError:\n'
               '            pass',
    },
    {
        'path': '/usr/local/bin/model-catalog',
        'label': 'model-catalog (fetch)',
        'marker': 'x-opencode-session',
        'old': '    d = get("https://opencode.ai/zen/go/v1/models", {"Authorization": "Bearer " + k})',
        'new': '    d = get("https://opencode.ai/zen/go/v1/models", {\n'
               '        "Authorization": "Bearer " + k,\n'
               '        # Session grouping - see /etc/litellm/opencode-session.\n'
               '        "x-opencode-session": _opencode_session(),\n'
               '    })',
    },
]

for step in STEPS:
    path = pathlib.Path(step['path'])
    source = path.read_text(encoding='utf-8')

    if step['marker'] in source:
        print(f"{step['label']}: вже є")
        continue

    if step['old'] not in source:
        print(f"{step['label']}: ЯКОРЯ НЕМА - подивись файл руками")
        continue

    path.write_text(source.replace(step['old'], step['new'], 1), encoding='utf-8')
    print(f"{step['label']}: додано")

# `model-catalog` may already carry the reader from an earlier attempt; add it only if it does not.
catalog = pathlib.Path('/usr/local/bin/model-catalog')
text = catalog.read_text(encoding='utf-8')

if 'def _opencode_session' not in text:
    catalog.write_text(text.replace('def get(url, headers=()):', READ_SESSION + '\n\ndef get(url, headers=()):', 1), encoding='utf-8')
    print('model-catalog (reader): додано')
else:
    print('model-catalog (reader): вже є')

for name in ('model-plan', 'model-probe', 'model-score', 'model-catalog'):
    print(name, 'sessions:', pathlib.Path(f'/usr/local/bin/{name}').read_text(encoding='utf-8').count('_opencode_session') +
          pathlib.Path(f'/usr/local/bin/{name}').read_text(encoding='utf-8').count('x-opencode-session'))
