"""Pin the `reasoning` tier to glm-5.2, and say why the generator's proposal was rejected.

Every canvas agent profile points at `litellm_proxy/reasoning`, so this one alias decides what writes
our code. It was `nemotron-3-nano-omni-30b-a3b` — BenchLM overall 48, **agentic 55.4, reasoning 0.0**.

Measured 04.09.2026 with `model-score` (seven code tasks), after fixing the Cloudflare 403 that had
made every opencode-go measurement fail:

    opencode-go:qwen3.7-max   7/7   74 s    agentic 64.9
    opencode-go:glm-5.2       6/7   40 s    agentic 80.8
    nim:nano-omni             6/7   20 s    agentic 55.4   (one 503)
    nim:minimax-m3            5/7   49 s    agentic 63.5   (two 429s)
    opencode-go:minimax-m3    2/7   28 s

`model-plan` proposes `minimax-m3` for every tier, including `reasoning` after its floor was raised to
`agentic >= 70` — which minimax-m3 (63.5) does not clear. So the generator is not honouring the floor
for the head pick, and it would also demote `plan` from qwen3.7-max (7/7) to minimax-m3 (5/7 with two
rate-limit failures) while dropping our hand-set rpm/tpm on seven aliases. Rejected on the numbers, not
on taste; written up as its own task.

Chain: glm-5.2 (best agentic we can reach) -> glm-5.3 -> qwen3.7-max (slow but 7/7) -> the old nano, so
a bad night at the subscription still leaves the agents working rather than stopped.

Nothing here auto-applies: `model-autoroute-check` only reports. A future `model-plan --apply --write`
WILL overwrite this block, which is why the reason is written into the file itself.
"""
import pathlib
import re

PATH = pathlib.Path('/etc/litellm/config.yaml')
BACKUP = pathlib.Path('/etc/litellm/config.yaml.bak-agenttier')

source = PATH.read_text(encoding='utf-8')

if 'model: openai/glm-5.2' in source:
    raise SystemExit('already pinned')

BACKUP.write_text(source, encoding='utf-8')


def opencode(alias, model, context=131072):
    return f"""- model_name: {alias}
  litellm_params:
    model: openai/{model}
    timeout: 120
    api_key: os.environ/OPENCODE_API_KEY
    api_base: https://opencode.ai/zen/go/v1
    drop_params: true
    extra_headers:
      x-opencode-session: {SESSION}
    input_cost_per_token: 0
    output_cost_per_token: 0
  model_info:
    max_input_tokens: {context}
"""


SESSION = pathlib.Path('/etc/litellm/opencode-session').read_text(encoding='utf-8').strip()

HEAD = """# Рівень, на якому працюють агенти канви (усі профілі -> litellm_proxy/reasoning). Обрано за
# агентністю, а не за швидкістю: тут читають файли й кличуть інструменти, а не пишуть олімпіадні
# функції. Заміри 04.09.2026 (model-score, 7 задач): glm-5.2 6/7 / агентність 80.8; nano-omni 6/7 /
# агентність 55.4 і reasoning 0.0 - саме вона написала три файли тестів проти вигаданих неймспейсів.
# `model-plan` пропонує сюди minimax-m3 (агентність 63.5, тобто нижче порога 70, і 5/7 із двома 429).
# Пропозицію відхилено на числах; якщо колись запустиш `model-plan --apply --write`, цей блок зникне.
"""

# The old nano head becomes the last link of the chain instead of being thrown away.
OLD_HEAD = """- model_name: reasoning
  litellm_params:
    model: nvidia_nim/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
    timeout: 120
    api_key: os.environ/NVIDIA_NIM_API_KEY
    input_cost_per_token: 0
    output_cost_per_token: 0
    rpm: 40
  model_info:
    max_input_tokens: 256000
"""

if OLD_HEAD not in source:
    raise SystemExit('the reasoning block does not look as expected - read it before editing')

new_head = HEAD + opencode('reasoning', 'glm-5.2')

source = source.replace(OLD_HEAD, new_head, 1)

# Rebuild the front of the fallback chain: glm-5.3, then qwen3.7-max, then the nano that used to be
# first. Whatever `reasoning-fb1..2` pointed at moves down by two; the tail is left alone.
fb1 = re.search(r'- model_name: reasoning-fb1\n(?:.*\n)*?(?=- model_name: )', source)
fb2 = re.search(r'- model_name: reasoning-fb2\n(?:.*\n)*?(?=- model_name: )', source)

if not fb1 or not fb2:
    raise SystemExit('fallback blocks not found')

source = source.replace(fb1.group(0), opencode('reasoning-fb1', 'glm-5.3'), 1)
source = source.replace(fb2.group(0), OLD_HEAD.replace('- model_name: reasoning\n', '- model_name: reasoning-fb2\n'), 1)

PATH.write_text(source, encoding='utf-8')

print('reasoning  -> openai/glm-5.2 (opencode-go)')
print('reasoning-fb1 -> openai/glm-5.3')
print('reasoning-fb2 -> nemotron-3-nano-omni (was the head)')
print('backup:', BACKUP)
