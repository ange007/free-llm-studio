"""Set the agent tier to what the purse can actually sustain, with the strong model behind it.

My earlier pin was wrong on arithmetic. `reasoning` was set to `glm-5.2` through the subscription —
best agentic rating we can reach (80.8), measured 6/7 — but the purse gives it about **24 requests a
day** at the current burn (58% of the $60 month spent, resets 11.09), while this tier's measured peak
is **353 calls a day** (`/etc/litellm/usage.json`). Today's single task took 12 calls. So the pin would
have bought two good tasks and then degraded silently to whatever came next in the chain.

The volume model leads, the strong ones stand right behind it:

    reasoning      minimax-m3 (nim)   free, no daily cap, bench 5/7, tools measured
    reasoning-fb1  glm-5.2            subscription, agentic 80.8, ~24/day
    reasoning-fb2  glm-5.3            subscription, agentic 76.7
    reasoning-fb3  nemotron-3-nano    the old head, last resort

That is not a compromise on quality; it is where quality belongs. The scarce strong models are worth
their quota on the few calls that decide a lot — the brief, the review — which is exactly the two-phase
pattern that worked on `kontrl-cmd-32` today: the plan written once by a strong model, the hundred
mechanical steps executed by the volume one. `plan` stays on `qwen3.7-max` (7/7 on our own tasks) for
that first call.
"""
import pathlib
import re

PATH = pathlib.Path('/etc/litellm/config.yaml')
BACKUP = pathlib.Path('/etc/litellm/config.yaml.bak-volumetier')
SESSION = pathlib.Path('/etc/litellm/opencode-session').read_text(encoding='utf-8').strip()

source = PATH.read_text(encoding='utf-8')
BACKUP.write_text(source, encoding='utf-8')


def block(alias, body, context):
    return f"- model_name: {alias}\n  litellm_params:\n{body}  model_info:\n    max_input_tokens: {context}\n"


def opencode_body(model):
    return (f"    model: openai/{model}\n"
            "    timeout: 120\n"
            "    api_key: os.environ/OPENCODE_API_KEY\n"
            "    api_base: https://opencode.ai/zen/go/v1\n"
            "    drop_params: true\n"
            "    extra_headers:\n"
            f"      x-opencode-session: {SESSION}\n"
            "    input_cost_per_token: 0\n"
            "    output_cost_per_token: 0\n")


NIM_MINIMAX = ("    model: nvidia_nim/minimaxai/minimax-m3\n"
               "    timeout: 120\n"
               "    api_key: os.environ/NVIDIA_NIM_API_KEY\n"
               "    input_cost_per_token: 0\n"
               "    output_cost_per_token: 0\n"
               "    rpm: 40\n")

NIM_NANO = ("    model: nvidia_nim/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning\n"
            "    timeout: 120\n"
            "    api_key: os.environ/NVIDIA_NIM_API_KEY\n"
            "    input_cost_per_token: 0\n"
            "    output_cost_per_token: 0\n"
            "    rpm: 40\n")

HEAD_NOTE = """# Рівень, на якому працюють агенти канви (усі профілі -> litellm_proxy/reasoning).
# Основна - за обсягом, а не за розумом: заміряний пік цього рівня 353 запити/добу
# (/etc/litellm/usage.json), а сильні моделі підписки дають ~24/добу при поточному спалюванні гаманця.
# Сильні стоять одразу за нею. Розум ідеться купувати там, де кілька викликів вирішують багато:
# брифінг і рецензія - рівень `plan` (qwen3.7-max, 7/7 на наших задачах).
"""

REPLACEMENTS = [
    ('reasoning', HEAD_NOTE + block('reasoning', NIM_MINIMAX, 256000)),
    ('reasoning-fb1', block('reasoning-fb1', opencode_body('glm-5.2'), 131072)),
    ('reasoning-fb2', block('reasoning-fb2', opencode_body('glm-5.3'), 131072)),
    ('reasoning-fb3', block('reasoning-fb3', NIM_NANO, 256000)),
]

for alias, replacement in REPLACEMENTS:
    pattern = re.compile(r'(?:^#[^\n]*\n)*^- model_name: ' + re.escape(alias) + r'\n(?:(?!- model_name:).*\n)*', re.M)
    match = pattern.search(source)

    if not match:
        raise SystemExit(f'{alias}: block not found')

    source = source[:match.start()] + replacement + source[match.end():]

PATH.write_text(source, encoding='utf-8')

import yaml

config = yaml.safe_load(PATH.read_text(encoding='utf-8'))
served = {d['model_name']: d['litellm_params']['model'] for d in config['model_list']}

for alias in ('reasoning', 'reasoning-fb1', 'reasoning-fb2', 'reasoning-fb3', 'plan'):
    print(alias.ljust(14), served.get(alias))
