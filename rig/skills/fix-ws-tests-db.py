"""Align ws-tests with what a run actually does.

The skill said proof counts only on "a test database built from migrations from scratch". True for a
migration change, and it was written after a real half-hour loss on 21.08. But taken literally it
describes a surface that a normal run does not use: `sk-run tests <app>` and `serverkit_run_tests` go
against the seeded development Postgres. An agent that believes it is on a fresh database writes
`Role::create` and `RefreshDatabase`, and both are wrong there.

So the rule keeps its teeth for migrations and gains the missing sentence about everything else.
"""
PATH = '/root/.openhands-canvas/skills/ws-tests/SKILL.md'

ANCHOR = 'Правило: **dev не є доказовою поверхнею.**'

ADDITION = """## Чим саме ти зараз користуєшся

Звичайний прогін (`sk-run tests <app>`, `serverkit_run_tests`) іде **по засіяній dev-базі Postgres** -
рядки sqlite у `phpunit.xml` закомментовані (заміряно 04.09.2026). Тому:

* свої дані створюй фабриками під `DatabaseTransactions` - вони відкотяться;
* **не** `RefreshDatabase`: він знесе засіяне, на яке спирається решта набору;
* нічого не створюй заново з того, що вже засіяне (ролі, тарифи, компанії) - `firstOrCreate` із тим
  самим guard, яким користується застосунок.

Ізольована база існує окремо: `sk-run --in=<ключ>` збирає дерево з власною. Це саме та поверхня, якої
вимагає правило нижче - і вона потрібна тоді, коли задача чіпає **міграції**. Попроси її, а не вважай,
що ти вже на ній.

"""

source = open(PATH, encoding='utf-8').read()

if ANCHOR not in source:
    raise SystemExit('anchor moved - read the file before editing')

open(PATH, 'w', encoding='utf-8').write(source.replace(ANCHOR, ADDITION + ANCHOR))
print('patched:', PATH)
