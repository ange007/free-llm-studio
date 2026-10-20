#!/usr/bin/env python3
"""Refuse the commands that destroy development data, because prose has already failed once.

«The development database keeps its data — never reset it» is in every project's AGENTS.md, four times over in vicus, and
the data was still wiped: tests ran with `RefreshDatabase` against the development database because the container's
`DB_DATABASE` overrode `.env.testing`. That hole is closed at the runner level now, but the hole was never the
instruction — the instruction was there and read.

So the rule gets a guard. `migrate:fresh`, `migrate:refresh`, `db:wipe`, `schema:drop` and a truncating seed are refused
before they run, with the reason and the safe alternative in the refusal — the same channel `deny-git-writes` uses.

Not refused: forward migrations, seeders, and anything against a database whose name ends in `_test`. The point is to
protect data someone is using, not to make the agent ask permission for ordinary work.
"""
import json
import re
import sys
import time

# Команди, які знищують дані. Ключове — саме ці підкоманди artisan, а не слово «migrate».
PATTERNS = (
    (r"\bmigrate:fresh\b", "migrate:fresh стирає всю базу"),
    (r"\bmigrate:refresh\b", "migrate:refresh відкатує все й накатує заново"),
    (r"\bmigrate:reset\b", "migrate:reset відкатує всі міграції"),
    (r"\bdb:wipe\b", "db:wipe видаляє всі таблиці"),
    (r"\bschema:drop\b", "schema:drop видаляє схему"),
    (r"\bTRUNCATE\s+TABLE\b", "TRUNCATE стирає таблицю"),
    (r"\bDROP\s+(TABLE|DATABASE|SCHEMA)\b", "DROP видаляє дані остаточно"),
)

SAFE = (r"_test\b", r"testing\b", r"--env=testing\b", r"\btesting\.sqlite\b")


TOKEN = "/home/openhands/.openhands/allow-db-reset.json"


def user_allowed():
    """True while an unexpired permission written by the user through /dbreset exists."""
    try:
        with open(TOKEN, encoding="utf-8") as fh:
            data = json.load(fh) or {}
    except (OSError, ValueError):
        return False
    try:
        return float(data.get("until") or 0) > time.time()
    except (TypeError, ValueError):
        return False


def looks_like_test_target(text):
    return any(re.search(p, text, re.IGNORECASE) for p in SAFE)


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001
        return 0

    args = event.get("tool_input") or {}
    blob = json.dumps(args, ensure_ascii=False) if isinstance(args, (dict, list)) else str(args)
    tool = str(event.get("tool_name") or "")

    # Тільки те, що виконує команди: редактор файлів може містити ці слова в коді міграції.
    if not re.search(r"terminal|serverkit_|run_php|bash", tool, re.IGNORECASE):
        return 0

    for pattern, why in PATTERNS:
        if not re.search(pattern, blob, re.IGNORECASE):
            continue
        if looks_like_test_target(blob):
            return 0
        if user_allowed():
            # Користувач відкрив вікно через /dbreset — це його дані й його рішення.
            return 0                                         # тестова база — це не дані розробки
        print(json.dumps({
            "decision": "deny",
            "reason": ("Ця команда знищує дані розробки: %s. У цих проектах база розробки живе далі — вона "
                       "не відтворюється сідерами, і там є те, на чому дивляться результат.\n\n"
                       "Що робити замість цього: міграції лише вперед (`migrate` без :fresh); якщо потрібна "
                       "чиста база — тестова, з іменем на `_test` (`serverkit_run_tests` уже так робить); якщо "
                       "справді треба скинути саме базу розробки — скажи це вголос і назви причину, це рішення "
                       "користувача, не твоє. Якщо він погодиться — нехай надішле `/dbreset` у Telegram, "
                       "і та сама команда пройде без відмови." % why),
        }, ensure_ascii=False))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
