"""What exactly does a model send when our tool-call check says "missing fields"?

`model-context-bench` marks a route as unable to call tools when the arguments lack a required field.
For `qwen3.7-plus` it reported `бракує полів: old_str` twice and then `HTTP 400` with
`tool_choice=required`. Before believing "cannot call tools", look at the bytes.

Prints, for each model: the tool calls verbatim, and the raw error body when the request is refused.
"""
import json
import sys
import urllib.error
import urllib.request

URL = 'https://opencode.ai/zen/go/v1/chat/completions'

TOOL_ASK = ("У файлі /workspace/app/Sample.php заміни рядок 'old value' на 'new value'. "
            "Скористайся інструментом edit_file — саме викликом інструмента, не текстом.")

TOOL_SCHEMA = [{
    'type': 'function',
    'function': {
        'name': 'edit_file',
        'description': 'Замінити рядок у файлі.',
        'parameters': {
            'type': 'object',
            'properties': {
                'command': {'type': 'string', 'enum': ['view', 'create', 'str_replace']},
                'path': {'type': 'string', 'description': 'Абсолютний шлях'},
                'old_str': {'type': 'string', 'description': 'Рядок, який замінюємо'},
            },
            'required': ['command', 'path', 'old_str'],
        },
    },
}]


def key(name):
    for line in open('/etc/litellm/.env', encoding='utf-8'):
        if line.startswith(name + '='):
            return line.split('=', 1)[1].strip().strip('"')
    return ''


def ask(model, forced=False):
    body = {
        'model': model,
        'messages': [{'role': 'user', 'content': TOOL_ASK}],
        'tools': TOOL_SCHEMA,
        'max_tokens': 400,
    }

    if forced:
        body['tool_choice'] = 'required'

    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + key('OPENCODE_API_KEY'),
            'x-opencode-session': open('/etc/litellm/opencode-session', encoding='utf-8').read().strip(),
            'User-Agent': 'openhands-rig/1.0',
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        print(f'  {model} forced={forced}: HTTP {error.code} {error.read().decode()[:300]}')
        return

    message = (data.get('choices') or [{}])[0].get('message') or {}
    calls = message.get('tool_calls') or []

    print(f'  {model} forced={forced}: {len(calls)} виклик(ів)')

    for call in calls:
        function = call.get('function') or {}
        print(f'     name={function.get("name")} args={function.get("arguments")}')

    if not calls:
        text = (message.get('content') or '').strip().replace('\n', ' ')
        print(f'     без виклику, текст: {text[:200]}')


for model in sys.argv[1:] or ['qwen3.7-plus', 'qwen3.7-max']:
    ask(model)
    ask(model, forced=True)
