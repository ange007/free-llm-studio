"""Drop reasoning-only fields — but only for providers that refuse them — and let Gemini resume another model's work.

Why this exists at all: several providers answer 400 when a conversation history carries another vendor's reasoning fields
(`thinking_blocks`, `reasoning_content`). A shared history that every tier's fallback chain walks through cannot contain
fields that only one vendor understands, so they were stripped for everyone.

Why that broke once: Gemini requires its own `thought_signature` echoed back inside the `functionCall` part. LiteLLM carries
that signature inside `thinking_blocks`, so stripping it made the second tool call of every Gemini conversation fail. Hence
the deployment-level hook: the provider is known here, and Gemini keeps what it sent us.

Why it broke again, differently: Gemini is no longer the primary anywhere — the per-minute token rule moved it into the
fallbacks — so by the time it is asked to answer, the history is full of tool calls made by NIM or the subscription. Those
have no signature and cannot have one, and Gemini refuses the whole request: «Function call is missing a thought_signature in
functionCall parts, position 32». A fallback that cannot resume another model's work is not a fallback at all; the chain had
six links and died on the second.

So a foreign tool call is flattened into text before it reaches Gemini: the call becomes a line saying what was called with
which arguments, and its result becomes a line with the result. Gemini loses the ability to reference that call by id, which
costs a little fidelity, and gains the ability to continue the task, which is the entire point of a fallback. Native Gemini
signatures are left untouched, so a conversation that stays on Gemini behaves exactly as before.

Fail-safe by construction: an exception here would break every request through the proxy, so the body is wrapped and a
failure leaves the payload exactly as it came.
"""
import json
import re

import litellm                                              # noqa: F401  (потрібен для реєстрації колбека)
from litellm.integrations.custom_logger import CustomLogger

NL = chr(10)
STRIP_KEYS = ("thinking_blocks", "reasoning_content", "thinking")
STRIP_PART_TYPES = ("thinking", "redacted_thinking")

# Кому reasoning-поля потрібні назад: Gemini вимагає власний `thought_signature` у виклику інструмента,
# інакше другий крок розмови на ньому падає з 400. Це не «підтримує», а «без цього не працює».
KEEPERS = ("gemini", "vertex_ai", "google")


# Моделі, що пишуть довго й кладуть висновок у кінець: у них малий `max_tokens` дає порожній
# `content`, бо відповідь просто не влазить. Пізнаємо за назвою - провайдер про це не повідомляє.
REASONERS = ("ox-alpha", "reasoning", "thinking", "-r1", "qwq", "o1", "o3", "gpt-5")
MIN_OUT = 16384


# Рівні, на яких крутиться агент: обрізана відповідь тут спиняє цикл, тому стеля виходу мусить бути
# щедрою. Службові аліаси (`fast`, `bulk`, `cheap`, `transcribe`) сюди свідомо не входять.
AGENT_TIERS = ("code", "review", "plan", "reasoning", "smart", "deep-review", "devstral", "mistral")
MIN_OUT = 16384


def _reasons(model):
    low = str(model or "").lower()
    return any(mark in low for mark in REASONERS)


def _room_to_answer(kwargs, model):
    """Підняти бюджет виходу й прибрати високе міркування там, де воно зʼїдає відповідь."""
    asked = kwargs.get("max_tokens")
    try:
        asked = int(asked) if asked else 0
    except (TypeError, ValueError):
        asked = 0
    if asked and asked < MIN_OUT:
        kwargs["max_tokens"] = MIN_OUT
        print("strip_thinking: %s - бюджет виходу %d -> %d" % (model, asked, MIN_OUT))
    if kwargs.get("reasoning_effort") == "high":
        kwargs["reasoning_effort"] = "low"
        print("strip_thinking: %s - міркування high -> low, інакше відповідь не влазить" % model)


def _keeps_reasoning(model):
    name = str(model or "").lower()
    return any(mark in name for mark in KEEPERS)


def _strip(messages):
    for message in messages:
        if not isinstance(message, dict):
            continue
        for key in STRIP_KEYS:
            message.pop(key, None)
        content = message.get("content")
        if isinstance(content, list):
            message["content"] = [
                part for part in content
                if not (isinstance(part, dict) and part.get("type") in STRIP_PART_TYPES)
            ] or ""


def _has_signature(message):
    """Чи цей виклик інструмента зробила сама Gemini: підпис їде або в блоках думки, або в самому виклику."""
    for block in (message.get("thinking_blocks") or []):
        if isinstance(block, dict) and (block.get("thought_signature") or block.get("signature")):
            return True
    for call in (message.get("tool_calls") or []):
        if not isinstance(call, dict):
            continue
        if call.get("thought_signature"):
            return True
        function = call.get("function") or {}
        if isinstance(function, dict) and function.get("thought_signature"):
            return True
    return False


def _as_text(message):
    """Опис викликів інструментів словами — для моделі, яка не приймає чужі виклики як виклики."""
    lines = []
    existing = message.get("content")
    if isinstance(existing, str) and existing.strip():
        lines.append(existing)
    elif isinstance(existing, list):
        for part in existing:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                lines.append(part["text"])
    for call in (message.get("tool_calls") or []):
        if not isinstance(call, dict):
            continue
        function = call.get("function") or {}
        name = function.get("name") or call.get("name") or "інструмент"
        args = function.get("arguments")
        if isinstance(args, (dict, list)):
            args = json.dumps(args, ensure_ascii=False)
        args = str(args or "")
        if len(args) > 4000:
            args = args[:4000] + " …(обрізано)"
        # Проза, а не формат виклику. Дужковий запис модель приймала за місцеву угоду про дії й починала
        # писати такий самий текст замість справжнього виклику - а хід без виклику завершений.
        lines.append("Раніше я виконав інструмент %s з аргументами %s." % (name, args))
    if not lines:
        return "Раніше я виконав дію інструментом."
    lines.append("(Це запис уже виконаних дій. Щоб зробити нову дію, виклич інструмент, а не описуй його текстом.)")
    return NL.join(lines)


def _flatten_foreign_calls(messages):
    """Новий список повідомлень для Gemini і скільки чужих викликів у ньому переписано текстом.

    Разом із викликом мусить піти і його результат: `role: tool` без свого `tool_calls` — це осиротіле
    повідомлення, і на нього провайдер відповість такою ж помилкою, лише іншими словами.
    """
    flattened = set()
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("role") != "assistant" or not message.get("tool_calls"):
            continue
        if _has_signature(message):
            continue
        for call in message.get("tool_calls") or []:
            if isinstance(call, dict) and call.get("id"):
                flattened.add(call["id"])
    if not flattened:
        return messages, 0
    # Копія, а не правка на місці: цей список належить агентові, і перепис виклику в текст переписав би
    # його память про власні дії. Одна ніч таких правок - і три розмови спинялись після планування, бо
    # їхня історія казала, що вони говорили, а не діяли.
    rebuilt, changed = [], 0
    for message in messages:
        if not isinstance(message, dict):
            rebuilt.append(message)
            continue
        if message.get("role") == "assistant" and message.get("tool_calls") and not _has_signature(message):
            copy = dict(message)
            copy["content"] = _as_text(message)
            copy.pop("tool_calls", None)
            rebuilt.append(copy)
            changed += 1
            continue
        if message.get("role") == "tool" and message.get("tool_call_id") in flattened:
            copy = dict(message)
            body = copy.get("content")
            if isinstance(body, list):
                body = " ".join(part.get("text", "") for part in body if isinstance(part, dict))
            copy["role"] = "user"
            copy["content"] = ("Результат інструмента %s: %s"
                               % (copy.get("name") or "невідомого", str(body or "")))
            copy.pop("tool_call_id", None)
            copy.pop("name", None)
            rebuilt.append(copy)
            continue
        rebuilt.append(message)
    return rebuilt, changed


def _schema_keys(node, depth=0):
    """Усі назви властивостей у схемі, на будь-якій глибині й у будь-якому варіанті.

    Питання не «чи є ця назва у плоскому переліку», а «чи зустрічається вона в схемі взагалі». Перше
    знищило правильний `path` у `file_editor`, бо той живе у варіанті `anyOf`; друге лишає його на місці
    й водночас дозволяє зрізати `security_rank`, якого немає ніде.
    """
    if depth > 8:
        return set()
    keys = set()
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict):
            keys |= set(props)
        for value in node.values():
            keys |= _schema_keys(value, depth + 1)
    elif isinstance(node, list):
        for value in node:
            keys |= _schema_keys(value, depth + 1)
    return keys


def _free_form(node, depth=0):
    """Чи дозволяє схема довільні поля - там зайвих не буває."""
    if depth > 8:
        return False
    if isinstance(node, dict):
        if node.get("additionalProperties") or node.get("patternProperties"):
            return True
        return any(_free_form(value, depth + 1) for value in node.values())
    if isinstance(node, list):
        return any(_free_form(value, depth + 1) for value in node)
    return False


# Розмітка викликів інструментів, яка часом протікає в текст. Коли виклик зроблено як слід, цих тегів
# у `content` не буває; коли модель наполовину його вигадала - вони доїжджають до чату, де нічого не
# означають. Бачено в повідомленнях: `</function>`, `</tool_call>`.
MARKUP = (
    "<tool_call>", "</tool_call>", "<tool_calls>", "</tool_calls>",
    "<function_calls>", "</function_calls>", "<function>", "</function>",
    "<invoke>", "</invoke>", "<parameter>", "</parameter>",
)


def _clean_markup(text):
    """Текст без розмітки викликів. Порожньо краще за рядок теґів."""
    if not text or not isinstance(text, str):
        return text
    out = text
    for tag in MARKUP:
        out = out.replace(tag, "")
    # `<function=ім'я>` і `<invoke name="…">` - варіанти з атрибутами.
    out = re.sub(r"</?function[^>]*>", "", out)
    out = re.sub(r"</?invoke[^>]*>", "", out)
    out = re.sub(r"</?parameter[^>]*>", "", out)
    return out

# Стеля виходу й міркування виправляються на льоту, а не в конфізі, бо значення клієнта
# перебиває будь-яке типове: малий `max_tokens` від того, хто питає, можна виправити лише в
# запиті. Джерело полагоджено окремо - канва надсилає `reasoning_effort: low` і
# `max_output_tokens: 16384` - тож ці рядки лишаються сіткою, яка ще й каже вголос, коли
# спрацювала.
class StripThinking(CustomLogger):
    """Приводить історію до того вигляду, який вибраний маршрут погоджується прийняти."""

    # Тут був `async_pre_call_deployment_hook`: на шляху проксі він не викликається - заміряно
    # на 1.79 і повторно на 1.98, тією ж пробою, у якій `async_pre_call_hook` друкує свої два
    # рядки. Код, який не може виконатись, гірший за відсутній: його читають як місце, де живе
    # поведінка.
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        """Проксі-рівневий гачок: саме він викликається на /chat/completions у 1.79.

        `async_pre_call_deployment_hook` у цій версії не спрацьовує - ні для бюджету, ні для
        переписування чужих викликів, яке в ньому лежить. Тому все, що мусить змінити запит,
        робиться тут, де запит справді проходить.

        Стеля підіймається лише для рівнів, на яких крутиться агент: обрізана відповідь там спиняє
        цикл. Короткі службові виклики (`fast`, `bulk`, `cheap`) лишаються з малою стелею - у них вона
        і є сенсом.
        """
        try:
            alias = str((data or {}).get("model") or "")
            if not any(alias.startswith(t) for t in AGENT_TIERS):
                return data
            asked = data.get("max_tokens")
            try:
                asked = int(asked) if asked else 0
            except (TypeError, ValueError):
                asked = 0
            if asked and asked < MIN_OUT:
                data["max_tokens"] = MIN_OUT
                print("strip_thinking: %s - стеля виходу %d -> %d, інакше відповідь обрізає"
                      % (alias, asked, MIN_OUT))
            if data.get("reasoning_effort") == "high":
                data["reasoning_effort"] = "low"
                print("strip_thinking: %s - міркування high -> low" % alias)
        except Exception:                                    # noqa: BLE001 — запит важливіший за гачок
            return data
        return data

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        # Спершу прибираємо розмітку викликів із тексту: інакше `</function>` доїжджає до чату.
        try:
            for choice in (getattr(response, "choices", None) or []):
                message = getattr(choice, "message", None)
                if message is None:
                    continue
                content = getattr(message, "content", None)
                if isinstance(content, str) and any(tag in content for tag in MARKUP):
                    cleaned = _clean_markup(content).strip()
                    message.content = cleaned
                    print("strip_thinking: прибрано розмітку викликів із тексту (%d символів)"
                          % (len(content) - len(cleaned)))
        except Exception:                                    # noqa: BLE001 — відповідь важливіша
            pass
        """Зрізати з викликів інструментів поля, яких немає в їхній схемі.

        Модель час від часу додає до виклику щось своє - за ніч чотири рази це було `type: ARRAY` у
        `terminal` і `task_tracker`, і pydantic відкидав усю дію: `extra_forbidden`. Команда при цьому була
        правильна. Схеми приходять разом із запитом, тож зайве видно тут і коштує нам нічого.
        """
        try:
            allowed = {}
            for tool in (data.get("tools") or []):
                function = (tool or {}).get("function") or {}
                name = function.get("name")
                params = function.get("parameters") or {}
                # Там, де довільні поля дозволені схемою, вони і є змістом виклику.
                if _free_form(params):
                    continue
                props = _schema_keys(params)
                if name and props:
                    allowed[name] = props
            if not allowed:
                return response
            for choice in (getattr(response, "choices", None) or []):
                message = getattr(choice, "message", None)
                for call in (getattr(message, "tool_calls", None) or []):
                    function = getattr(call, "function", None)
                    name = getattr(function, "name", None)
                    keys = allowed.get(name)
                    raw = getattr(function, "arguments", None)
                    if not keys or not raw:
                        continue
                    try:
                        args = json.loads(raw)
                    except Exception:                            # noqa: BLE001
                        continue
                    if not isinstance(args, dict):
                        continue
                    extra = [k for k in args if k not in keys]
                    if not extra:
                        continue
                    for key in extra:
                        args.pop(key, None)
                    function.arguments = json.dumps(args, ensure_ascii=False)
                    print("strip_thinking: %s - зрізано поля поза схемою: %s"
                          % (name, ", ".join(extra)))
        except Exception:                                        # noqa: BLE001 - відповідь важливіша за прибирання
            return response
        return response


handler = StripThinking()
