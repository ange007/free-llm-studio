#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Delete the half of `strip_thinking.py` that has had zero live callers since it was orphaned.

`rig-model-25`: an `ast` pass over the live file lists five module-level functions with no reference
anywhere in it - `_reasons`, `_room_to_answer`, `_keeps_reasoning`, `_strip`, `_flatten_foreign_calls` -
plus `_has_signature` and `_as_text`, reachable only from `_flatten_foreign_calls` and therefore dead too.
The constants `NL`, `STRIP_KEYS`, `STRIP_PART_TYPES`, `KEEPERS` and `REASONERS` are referenced only by
those functions.

They were the body of `async_pre_call_deployment_hook` - stripping reasoning-only fields
(`thinking_blocks`, `reasoning_content`) and flattening a foreign tool call into prose so a Gemini
fallback could resume another model's work without a `thought_signature`. That hook stopped firing on the
proxy path under LiteLLM 1.79, which is when this half went dead. On 1.99.0 it fires again (measured
2026-09-12: 13 calls/minute, naming the chosen deployment, from `utils.py::wrapper_async`) - which reopens
the option to restore this code, but does not by itself justify it: the 400 it guarded against
(«Function call is missing a thought_signature in functionCall parts») has not recurred since 2026-08-19
(232 occurrences before that date in the gateway's journal, 0 in the 24+ days since). Decided here, with
that measurement, not restored: deleted. Full record: `docs/TASKS/done/rig-model-25-strip-thinking-half-
is-dead-code.md`.

What survives, byte-for-byte (checked by AST source-segment comparison against the pre-patch file):
`_schema_keys`, `_free_form`, `_clean_markup`, `async_pre_call_hook` (the `max_tokens` floor and the
`reasoning_effort` downgrade, keyed on `AGENT_TIERS`), `async_post_call_success_hook` (markup stripping
and out-of-schema tool-call argument trimming). `MIN_OUT` and `AGENT_TIERS` are not renamed or moved:
`tool_probe.py::_hook_constant` parses this file's raw source text by regex for those exact names and
`eval`s the last assignment found, and the duplicate `MIN_OUT = 16384` lower in the file is the one that
counts.

The removed source is written to `RETIRED_DIR/strip-thinking-gemini-flatten.py`, with a companion
`.why`, before the live file is touched - so the deletion is recoverable even if this script's own copy is
ever lost. Skipped (with a message, not an error) if `RETIRED_DIR` does not exist, which is expected when
this script is run against a plain working-tree copy rather than the live host.

Idempotent: a second run sees the removed names already gone and does nothing. Syntax is checked
(`ast.parse`) before anything is written; the previous file is kept alongside as `.bak-model-25-strip-
thinking-dead-half`; the write itself is tmp-file + `fsync` + `os.replace`. No key value is read or
printed - this script only rearranges source text.
"""
import ast
import io
import os
import shutil
import sys

HOOK = sys.argv[1] if len(sys.argv) > 1 else "/etc/litellm/strip_thinking.py"
BAK = HOOK + ".bak-model-25-strip-thinking-dead-half"
RETIRED_DIR = sys.argv[2] if len(sys.argv) > 2 else "/usr/local/bin/retired"
RETIRED_NAME = "strip-thinking-gemini-flatten.py"

NEW_DOCSTRING = '''"""Guardrails applied to every request and response through the gateway: a floor under truncated
output, and cleanup of leftover tool-call markup.

`async_pre_call_hook` raises `max_tokens` to `MIN_OUT` and downgrades `reasoning_effort` from `high` to
`low`, for the agent-facing tiers named in `AGENT_TIERS`. This has to be code, not `litellm_params`: a
client-supplied value always wins over a deployment's declared default (measured against the live router,
2026-09-12 — a `cheap`-tier request sending `max_tokens: 8` came back `finish_reason=length`,
`completion_tokens=5`, even though `cheap` declares `max_tokens: 4096`; the router builds its kwargs as
`{**litellm_params, ..., **kwargs}`, so the request always overrides the config).

`async_post_call_success_hook` strips leftover tool-call markup (`</function>`, `</tool_call>`, …) that
leaks into `content` when a model half-emits a call as text, and trims each tool call's arguments down to
the keys its own request-supplied JSON schema actually declares.

Fail-safe by construction: an exception in either hook would break every request through the proxy, so
each body is wrapped, and a failure leaves the payload exactly as it arrived.

Removed 2026-09-13 (rig-model-25): a second half of this file used to strip reasoning-only fields
(`thinking_blocks`, `reasoning_content`) from history and flatten a foreign tool call into prose, so a
Gemini fallback could resume another model's work without choking on a missing `thought_signature`. It
went dead when its caller, `async_pre_call_deployment_hook`, stopped firing on the proxy path under
LiteLLM 1.79. It stayed dead through 1.99, where that same callback started firing again (measured
2026-09-12: 13 calls/minute, each naming the chosen deployment, dispatched from
`utils.py::wrapper_async`) — but by a path this half was never re-wired into. Rather than restore it, it
was deleted: the 400-class failure it existed to prevent («Function call is missing a thought_signature in
functionCall parts») has not recurred since 2026-08-19 — 232 occurrences in the gateway's journal before
that date, 0 in the 24+ days since — so nothing measured justified keeping code with no live caller. Full
removed source and the reasoning behind keeping or discarding it: `/usr/local/bin/retired/
strip-thinking-gemini-flatten.py` (+ `.why`) on this host, and
`docs/TASKS/done/rig-model-25-strip-thinking-half-is-dead-code.md` in the `free-llm` repo.
"""'''

OLD_DOCSTRING_START = '"""Drop reasoning-only fields'
OLD_DOCSTRING_END = (
    'failure leaves the payload exactly as it came.\n\n'
    'УВАГА (2026-09-12): половина, описана вище - зняття reasoning-полів і сплощення чужих викликів для\n'
    'Gemini - зараз не виконується: гачок, у якому вона жила, прибрали, а функції лишились без жодного\n'
    'виклику. Живими є тільки підлога виходу й міркування (`async_pre_call_hook`) та прибирання розмітки\n'
    'й полів поза схемою (`async_post_call_success_hook`). Вимір і подробиці - у банері перед `_reasons`.\n'
    '"""'
)

CONST_START_MARKER = 'NL = chr(10)'
CONST_END_MARKER = 'REASONERS = ("ox-alpha", "reasoning", "thinking", "-r1", "qwq", "o1", "o3", "gpt-5")\n'

BANNER_START_MARKER = (
    '# ---------------------------------------------------------------------------------------------------\n'
    '# Усе від цього рядка до'
)
SCHEMA_MARKER = 'def _schema_keys(node, depth=0):'

OLD_CLASS_COMMENT = (
    '    # `async_pre_call_deployment_hook` на 1.99.0 **викликається** - заміряно 2026-09-12 тимчасовою\n'
    '    # пробою, яка лише друкувала: 13 викликів за хвилину, з назвою саме розгортання\n'
    '    # (`gemini/gemini-3.1-flash-lite`, `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`,\n'
    '    # `call_type=CallTypes.acompletion`). На 1.79 він не спрацьовував жодного разу; у 1.99 його кличе\n'
    '    # `utils.py::wrapper_async` для кожного async-виклику після вибору розгортання.\n'
    '    # Тут його все одно немає, і це навмисно: правило записане в аліасах (`AGENT_TIERS`), а до\n'
    '    # дейплойментного гачка аліас уже не доїжджає - він бачить `gemini/gemini-3.1-flash-lite`; до того\n'
    '    # ж запит мусить бути виправлений до перевірок `enable_pre_call_checks`, які дивляться на\n'
    '    # `max_tokens`. Те, заради чого цей гачок існував - сплощення чужих викликів для Gemini - лежить у\n'
    '    # цьому файлі мертвим кодом (банер перед `_reasons`) і чекає окремого заходу.\n'
)
NEW_CLASS_COMMENT = (
    '    # `async_pre_call_deployment_hook` на 1.99.0 **викликається** - заміряно 2026-09-12 тимчасовою\n'
    '    # пробою, яка лише друкувала: 13 викликів за хвилину, з назвою саме розгортання\n'
    '    # (`gemini/gemini-3.1-flash-lite`, `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`,\n'
    '    # `call_type=CallTypes.acompletion`). На 1.79 він не спрацьовував жодного разу; у 1.99 його кличе\n'
    '    # `utils.py::wrapper_async` для кожного async-виклику після вибору розгортання.\n'
    '    # Тут його все одно немає, і це навмисно: правило записане в аліасах (`AGENT_TIERS`), а до\n'
    '    # дейплойментного гачка аліас уже не доїжджає - він бачить `gemini/gemini-3.1-flash-lite`; до того\n'
    '    # ж запит мусить бути виправлений до перевірок `enable_pre_call_checks`, які дивляться на\n'
    '    # `max_tokens`. Те, заради чого цей гачок існував - сплощення чужих викликів для Gemini - видалено\n'
    '    # 2026-09-13 (rig-model-25): 24+ днів без «Function call is missing a thought_signature» не\n'
    '    # виправдали код без жодного живого виклику. Повний текст і причина -\n'
    '    # /usr/local/bin/retired/strip-thinking-gemini-flatten.py(.why) і task-файл rig-model-25.\n'
)

WHY = """Половина файла (зняття reasoning-полів і сплощення чужих викликів для Gemini) видалена
2026-09-13 (rig-model-25): вона не мала жодного живого виклику (перевірено розбором `ast`), а 400
«Function call is missing a thought_signature in functionCall parts», проти якого вона писалась, не
траплявся із 2026-08-19 (232 випадки до, 0 після - 24+ днів). Гачок, у якому вона жила
(`async_pre_call_deployment_hook`), на LiteLLM 1.99.0 знову спрацьовує - тож повернути можна - але без
свіжого виміру рецидиву це рефлекс, а не рішення. Повний текст лежить поруч
(`strip-thinking-gemini-flatten.py`); подробиці й обидва виміри - у
docs/TASKS/done/rig-model-25-strip-thinking-half-is-dead-code.md у репозиторії free-llm.
"""


def _skeleton(text):
    """AST with every docstring blanked out: what should be unchanged by a comment-only edit."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None) or []
        if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body[0].value.value = ""
    return ast.dump(tree)


def _write_retired(removed_src):
    if not os.path.isdir(RETIRED_DIR):
        print("немає %s - копію відкладеного коду не пишу" % RETIRED_DIR)
        return
    path = os.path.join(RETIRED_DIR, RETIRED_NAME)
    why_path = path + ".why"
    if os.path.exists(path):
        print("%s вже є - не переписую" % path)
        return
    header = (
        '"""Retired 2026-09-13 (rig-model-25): the reasoning-strip / Gemini-flatten half of\n'
        '/etc/litellm/strip_thinking.py, kept verbatim in case it is ever wired back in. Was never called\n'
        'from anywhere in the live file when removed. See the .why beside this file.\n'
        '"""\n\n'
    )
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(header + removed_src)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    tmp_why = why_path + ".tmp"
    with io.open(tmp_why, "w", encoding="utf-8") as fh:
        fh.write(WHY)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_why, why_path)
    print("відкладений код записано в %s (+ .why)" % path)


def main():
    src = io.open(HOOK, encoding="utf-8").read()

    if "_flatten_foreign_calls" not in src:
        print("вже застосовано - нічого не роблю")
        return 0

    if src.count(CONST_START_MARKER) != 1 or src.count(CONST_END_MARKER) != 1:
        print("не знайдено рівно один якір для мертвих констант - нічого не міняю")
        return 1
    if src.count(BANNER_START_MARKER) != 1 or src.count(SCHEMA_MARKER) != 1:
        print("не знайдено рівно один якір для банера/`_schema_keys` - нічого не міняю")
        return 1
    if src.count(OLD_CLASS_COMMENT) != 1:
        print("не знайдено рівно один якір для коментаря класу - нічого не міняю")
        return 1
    if src.count(OLD_DOCSTRING_START) != 1 or src.count(OLD_DOCSTRING_END) != 1:
        print("не знайдено рівно один якір для опису файлу - нічого не міняю")
        return 1
    if not src.startswith(OLD_DOCSTRING_START):
        print("опис файлу - не перший рядок; лишаю файл як є")
        return 1

    # capture the exact removed span, for the retired copy, before deleting it
    banner_at = src.index(BANNER_START_MARKER)
    schema_at = src.index(SCHEMA_MARKER)
    removed_src = src[banner_at:schema_at]

    doc_end = src.index(OLD_DOCSTRING_END) + len(OLD_DOCSTRING_END)
    new = NEW_DOCSTRING + src[doc_end:]

    const_start = new.index(CONST_START_MARKER)
    const_end = new.index(CONST_END_MARKER) + len(CONST_END_MARKER)
    new = new[:const_start] + new[const_end:]

    banner_start = new.index(BANNER_START_MARKER)
    schema_marker_at = new.index(SCHEMA_MARKER)
    new = new[:banner_start] + new[schema_marker_at:]

    new = new.replace(OLD_CLASS_COMMENT, NEW_CLASS_COMMENT, 1)

    ast.parse(new)  # syntax checked before anything is written

    still_present = [n for n in ("_reasons", "_room_to_answer", "_keeps_reasoning", "_flatten_foreign_calls",
                                  "_has_signature", "_as_text", "STRIP_KEYS", "STRIP_PART_TYPES", "KEEPERS",
                                  "REASONERS") if n in new]
    if still_present:
        print("правка неповна, лишились: %s - нічого не міняю" % ", ".join(still_present))
        return 1
    if new.count("MIN_OUT = 16384") != 2 or "AGENT_TIERS = (" not in new:
        print("MIN_OUT/AGENT_TIERS зачепило правкою - нічого не міняю")
        return 1
    if _skeleton(new) == _skeleton(src):
        print("дерево не змінилось - правка не спрацювала, нічого не пишу")
        return 1

    _write_retired(removed_src)

    if not os.path.exists(BAK):
        shutil.copy2(HOOK, BAK)
    tmp = HOOK + ".tmp-model-25"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(new)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, HOOK)
    print("записано; попередній файл - %s" % BAK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
