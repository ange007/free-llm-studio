#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Записати в `/etc/litellm/strip_thinking.py` те, що виміряно на LiteLLM 1.99.0, і прибрати з нього неправду.

Файл нічого не міняє в поведінці шлюзу: правляться лише коментарі й опис. Але коментарі там були
хибні, а хибний коментар читають як поведінку.

Що саме виміряно 2026-09-12 на живому 104 (LiteLLM 1.99.0), і що через це переписано:

1. `async_pre_call_deployment_hook` **викликається**. Тимчасова проба, яка лише друкувала рядок,
   дала 13 викликів за хвилину з назвою саме розгортання (`gemini/gemini-3.1-flash-lite`,
   `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`, `call_type=CallTypes.acompletion`). У файлі було
   написано протилежне - «на шляху проксі він не викликається, заміряно на 1.79 і повторно на 1.98».
   У 1.99 його кличе `utils.py::wrapper_async` після вибору розгортання (`utils.py:1681`).

2. Підлогу `max_tokens` і зниження `reasoning_effort: high -> low` **не можна** перенести в
   `litellm_params` конкретних моделей. `cheap` має в конфізі `max_tokens: 4096`, а запит із
   `max_tokens: 8` повернувся `finish_reason=length`, `completion_tokens=5`: виграє значення клієнта.
   У роутері це один рядок - `input_kwargs = {**litellm_params, ..., **kwargs}`
   (`router.py::_acompletion`), а типові значення доливаються через `kwargs.setdefault`
   (`router.py::_update_kwargs_with_default_litellm_params`). Декларативно записується стеля за
   замовчуванням, а не підлога поверх сказаного клієнтом - тож ці рядки лишаються кодом.

3. Половина файлу не виконується. Розбір власного дерева (`ast`) показав, що `_reasons`,
   `_room_to_answer`, `_keeps_reasoning`, `_strip`, `_flatten_foreign_calls` не мають жодного
   посилання, а `_has_signature` і `_as_text` кличе лише `_flatten_foreign_calls`. Саме її описує
   верхній опис файлу. Це записано банером, а не видаленням: на 1.99 гачок, у якому вона жила, ожив,
   тож повернення можливе - але помилка «Function call is missing a thought_signature» не траплялась
   із 19 серпня 2026 (232 випадки до того, жодного після), тож рішення - окремим заходом із власним
   виміром, а не наосліп.

Скрипт ідемпотентний: повторний запуск бачить свої мітки й нічого не робить. Новий вміст проходить
`ast.parse` до встановлення, запис іде через тимчасовий файл із `fsync` і `os.replace`, попередній
файл лишається поруч як `.bak-deployment-hook-fires-on-199`.
"""
import ast
import io
import os
import shutil
import sys

HOOK = "/etc/litellm/strip_thinking.py"
BAK = HOOK + ".bak-deployment-hook-fires-on-199"
MARK = "2026-09-12"

DOC_ANCHOR = '''failure leaves the payload exactly as it came.
"""'''
DOC_NEW = '''failure leaves the payload exactly as it came.

УВАГА (2026-09-12): половина, описана вище - зняття reasoning-полів і сплощення чужих викликів для
Gemini - зараз не виконується: гачок, у якому вона жила, прибрали, а функції лишились без жодного
виклику. Живими є тільки підлога виходу й міркування (`async_pre_call_hook`) та прибирання розмітки
й полів поза схемою (`async_post_call_success_hook`). Вимір і подробиці - у банері перед `_reasons`.
"""'''

BANNER_ANCHOR = "def _reasons(model):"
BANNER_NEW = '''# ---------------------------------------------------------------------------------------------------
# Усе від цього рядка до `_schema_keys` наразі НЕ ВИКОНУЄТЬСЯ. Перевірено розбором власного дерева
# (`ast`) 2026-09-12: `_reasons`, `_room_to_answer`, `_keeps_reasoning`, `_strip` і
# `_flatten_foreign_calls` не мають у файлі жодного посилання, а `_has_signature` та `_as_text` кличе
# лише `_flatten_foreign_calls`. Вони жили в `async_pre_call_deployment_hook`, який прибрали як мертвий
# на 1.79. На 1.99 той гачок ожив (див. коментар біля класу), тож повернути їх тепер можна - але 400
# «Function call is missing a thought_signature» не траплялось із 19 серпня 2026 (232 випадки до того,
# жодного після), тож це окремий захід із власним виміром, а не рефлекс.
# ---------------------------------------------------------------------------------------------------
def _reasons(model):'''

PRECLASS_ANCHOR = """# Стеля виходу й міркування виправляються на льоту, а не в конфізі, бо значення клієнта
# перебиває будь-яке типове: малий `max_tokens` від того, хто питає, можна виправити лише в
# запиті. Джерело полагоджено окремо - канва надсилає `reasoning_effort: low` і
# `max_output_tokens: 16384` - тож ці рядки лишаються сіткою, яка ще й каже вголос, коли
# спрацювала."""
PRECLASS_NEW = """# Стеля виходу й міркування виправляються на льоту, а не в конфізі, бо значення клієнта перебиває
# будь-яке типове - і це виміряно, а не припущено (2026-09-12, 1.99.0): `cheap` несе в `litellm_params`
# `max_tokens: 4096`, а запит із `max_tokens: 8` повернувся з `finish_reason=length` і
# `completion_tokens=5`. У роутері це один рядок - `input_kwargs = {**litellm_params, ..., **kwargs}`
# (`router.py::_acompletion`), а типові значення доливаються через `kwargs.setdefault`. Тобто
# `litellm_params` задає стелю доти, доки клієнт мовчить; підлогу, яка мусить перебити сказане
# клієнтом, декларативно не записати - тому ці рядки лишаються кодом. Джерело полагоджено окремо -
# канва надсилає `reasoning_effort: low` і `max_output_tokens: 16384` - тож вони працюють як сітка,
# яка ще й каже вголос, коли спрацювала."""

CLASSCOMMENT_ANCHOR = """    # Тут був `async_pre_call_deployment_hook`: на шляху проксі він не викликається - заміряно
    # на 1.79 і повторно на 1.98, тією ж пробою, у якій `async_pre_call_hook` друкує свої два
    # рядки. Код, який не може виконатись, гірший за відсутній: його читають як місце, де живе
    # поведінка."""
CLASSCOMMENT_NEW = """    # `async_pre_call_deployment_hook` на 1.99.0 **викликається** - заміряно 2026-09-12 тимчасовою
    # пробою, яка лише друкувала: 13 викликів за хвилину, з назвою саме розгортання
    # (`gemini/gemini-3.1-flash-lite`, `nvidia_nim/nvidia/nemotron-3-super-120b-a12b`,
    # `call_type=CallTypes.acompletion`). На 1.79 він не спрацьовував жодного разу; у 1.99 його кличе
    # `utils.py::wrapper_async` для кожного async-виклику після вибору розгортання.
    # Тут його все одно немає, і це навмисно: правило записане в аліасах (`AGENT_TIERS`), а до
    # дейплойментного гачка аліас уже не доїжджає - він бачить `gemini/gemini-3.1-flash-lite`; до того
    # ж запит мусить бути виправлений до перевірок `enable_pre_call_checks`, які дивляться на
    # `max_tokens`. Те, заради чого цей гачок існував - сплощення чужих викликів для Gemini - лежить у
    # цьому файлі мертвим кодом (банер перед `_reasons`) і чекає окремого заходу."""

DOCSTRING_ANCHOR = '''        """Проксі-рівневий гачок: саме він викликається на /chat/completions у 1.79.

        `async_pre_call_deployment_hook` у цій версії не спрацьовує - ні для бюджету, ні для
        переписування чужих викликів, яке в ньому лежить. Тому все, що мусить змінити запит,
        робиться тут, де запит справді проходить.'''
DOCSTRING_NEW = '''        """Проксі-рівневий гачок: саме він викликається на /chat/completions.

        На 1.99.0 `async_pre_call_deployment_hook` теж викликається (заміряно 2026-09-12), але правити
        запит треба тут: там уже обрано розгортання, а правило записане в аліасах, і перевірки
        `enable_pre_call_checks` дивляться на `max_tokens` ще до вибору.'''

EDITS = (
    ("опис файлу", DOC_ANCHOR, DOC_NEW),
    ("банер мертвої половини", BANNER_ANCHOR, BANNER_NEW),
    ("коментар перед класом", PRECLASS_ANCHOR, PRECLASS_NEW),
    ("коментар біля класу", CLASSCOMMENT_ANCHOR, CLASSCOMMENT_NEW),
    ("опис async_pre_call_hook", DOCSTRING_ANCHOR, DOCSTRING_NEW),
)


def _skeleton(text):
    """Дерево без жодного опису: те, що лишається однаковим, якщо правлено тільки коментарі й описи."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", None) or []
        if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            body[0].value.value = ""
    return ast.dump(tree)


def main():
    src = io.open(HOOK, encoding="utf-8").read()
    if MARK in src:
        print("вже записано - нічого не роблю")
        return 0

    new = src
    for name, anchor, replacement in EDITS:
        if new.count(anchor) != 1:
            print("не знайдено рівно один якір для «%s» (%d) - нічого не міняю"
                  % (name, new.count(anchor)))
            return 1
        new = new.replace(anchor, replacement, 1)

    ast.parse(new)                                   # синтаксис перевіряємо до встановлення, не після

    if _skeleton(src) != _skeleton(new):
        print("дерево змінилось не лише описом - це мала бути правка коментарів; нічого не міняю")
        return 1

    if not os.path.exists(BAK):
        shutil.copy2(HOOK, BAK)
    tmp = HOOK + ".tmp-hook-facts"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(new)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, HOOK)
    print("записано; попередній файл - %s" % BAK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
