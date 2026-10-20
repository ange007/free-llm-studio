"""Replace one false sentence in the serverkit-testing skill.

It said: "Tests run against sqlite in memory, so the development database is untouched."

Measured 04.09.2026 — both `phpunit.xml` files have exactly those two lines **commented out**:

    <!-- <server name="DB_CONNECTION" value="sqlite"/> -->
    <!-- <server name="DB_DATABASE" value=":memory:"/> -->

So a run goes against the seeded Postgres development database. That wrong fact cost a task: the agent
wrote `Role::create(['name' => 'admin'])`, which on a seeded database either collides on the unique
name or creates a second role with a different `guard_name` that no middleware ever checks.
"""
PATH = '/root/.openhands-canvas/skills/serverkit-testing/SKILL.md'

OLD = 'Tests run against sqlite in memory, so the development database is untouched.'

NEW = """**Tests run against the seeded development Postgres, not sqlite.** Both `phpunit.xml` files carry
the sqlite lines **commented out** — measured 04.09.2026 — so a run sees real data: roles (`admin`,
`root`, `user`), tariffs, companies, users. Two consequences, and both have already cost a task:

- **create nothing that the seeder already made.** `Role::create(['name' => 'admin'])` either collides
  on the unique name or quietly creates a second `admin` with a different `guard_name` that no
  middleware ever checks. Use `firstOrCreate` with the guard the app actually uses (`auth:api` → guard
  `api`);
- **wrap your own rows in `DatabaseTransactions`** so they roll back. `RefreshDatabase` would drop the
  seeded data the rest of the suite relies on.

An isolated database does exist — `sk-run --in=<key>` builds a worktree with its own — and that is the
surface for anything that must not see other rows. Ask for it rather than assuming it."""

source = open(PATH, encoding='utf-8').read()

if OLD not in source:
    raise SystemExit('the sentence is not there any more - read the file before editing')

open(PATH, 'w', encoding='utf-8').write(source.replace(OLD, NEW))
print('patched:', PATH)
