"""Raise the floor on the `reasoning` tier, and judge it on the axis it is actually used for.

The canvas agents all run on `reasoning` (`litellm_proxy/reasoning` in every agent profile). Its
requirement said:

    reasoning:
      want: balance
      min_quality: 45

45 is low enough to admit `nemotron-3-nano-omni-30b-a3b` — BenchLM overall 48, **agentic 55.4,
reasoning 0.0** — and `want: balance` then prefers it for being fast. That is what wrote three test
files against invented namespaces on 04.09.2026: ten failures out of twenty-two, none of them a
disagreement about behaviour, all of them misnamed things.

`code` and `review` already carry the right idea, with the reason spelled out in this same file: "цей
рівень править файли й кличе інструменти, а не пише олімпіадні функції", so they rank on `agentic`.
The agent tier does exactly that work and was ranking on `overall`.

Measured after the Cloudflare fix (`model-score`, seven code tasks):

    opencode-go:qwen3.7-max   7/7   74 s     agentic 64.9   overall 76
    opencode-go:glm-5.2       6/7   40 s     agentic 80.8   overall 68
    nim:nano-omni             6/7   20 s     agentic 55.4   overall 48

Note honestly what this does NOT show: on seven self-contained tasks the nano model is fine. The work
it failed at is grounding inside a large existing codebase, which no bench here measures. `agentic`
from BenchLM is the closest signal we have, so the floor is set on that.
"""
import pathlib

PATH = pathlib.Path('/etc/litellm/providers.yaml')

OLD = """  reasoning:
    want: balance     # щоденна робота: багато кроків, тому і якість, і швидкість
    min_quality: 45"""

NEW = """  reasoning:
    want: balance     # щоденна робота: багато кроків, тому і якість, і швидкість
    # Категорія — агентність, як у `code` і `review`, і з тієї самої причини: на цьому рівні працюють
    # агенти канви (усі профілі вказують на `litellm_proxy/reasoning`), тобто читають файли й кличуть
    # інструменти. За `overall` тут вигравала nano-omni: 48 загальних, агентність 55.4, reasoning 0.0 -
    # і `balance` добирав її за швидкість. 04.09.2026 вона написала три файли тестів проти вигаданих
    # неймспейсів (10 провалів із 22), і жоден із них не був незгодою про поведінку.
    # Поріг 70 лишає glm-5.2 (80.8), glm-5.3 (76.7) і glm-5.3-flash (70.3) - усі безкоштовні через
    # підписку, усі проходять виклик інструментів після виправлення 403 Cloudflare.
    rating_category: agentic
    min_quality: 70"""

source = PATH.read_text(encoding='utf-8')

if 'rating_category: agentic\n    min_quality: 70' in source:
    raise SystemExit('already raised')

if OLD not in source:
    raise SystemExit('anchor not found - read providers.yaml before editing')

PATH.write_text(source.replace(OLD, NEW, 1), encoding='utf-8')
print('reasoning tier: floor 45 -> 70, rating on agentic')
