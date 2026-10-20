# -*- coding: utf-8 -*-
"""Send the tools_ok and panel statuses to the paired Telegram chats. Token read at call time, never stored."""
import io
import json
import urllib.parse
import urllib.request

TEXT = u"""дві задачі закрито, одна лишилась відкритою свідомо

tools_ok мірявся не тим шляхом (rig-model-06) — перевірив числа сам на шлюзі:
• спільний зонд /usr/local/lib/free-llm/tool_probe.py, 485 рядків; model-context-bench і model-guard його імпортують, власних фікстур у них 0 — тобто розбіжність між двома інструментами тепер неможлива за конструкцією;
• фікстура була винна по-справжньому: стара просила заміну, а схема оголошувала лише один її бік — та сама модель дала false 0/3 "missing fields: old_str" і true 2/3 після виправлення. Перевірка тепер читає обовʼязкові поля з самої схеми;
• by-name alias на деплоймент не існує взагалі, тому шлях через проксі записується як unrouted, а не підмінюється прямим викликом. nemotron: через проксі None (unrouted), напряму true 3/3 — а збережене значення було false. Обидві половини розбіжності були справжні;
• bench-big.json: 180 записів, tools_ok 60 true / 0 false / 120 none, tools_ok_direct 61/18/101, tools_path — 102 legacy direct, 19 "not asked yet (legacy voided)", 1 proxy:code-fb1. Жодне true не змінене, жодна лінія не переїхала;
• llm-verify після всього: 11 аліасів, усі відповіли, EXIT 0;
• файл лишив ВІДКРИТИМ: розмір промпта в guard 46k проти кількох сотень у bench, і guard досі не пише в bench-big.json. Дві мірки одного факту — це вже не конструкція, а рішення про ціну (12×8 запитів на 46k щоночі). Твій вибір.

панель: працююча кімната читалась як merged (rig-panel-11) — ЗАКРИТО:
• до: чіпи давали live=4 merged=3 gone=4 all=7 — одинадцять на сім, чотири кімнати у двох чіпах одночасно;
• після (мої проби): 7 кімнат, усі working, сума станів 7 = all, "merged при брудному дереві" = 0. bf532be6: merged_into_base True, ahead 0, dirty 85 — за старим правилом "злито", за новим "у роботі";
• merged тепер вимагає merge-base --is-ancestor І чисте дерево; старий код цього питати не міг, бо git() віддавав stdout і глитав код виходу.

rig-panel-07 (налаштування) — лишився відкритим: месенджер і вигляд зроблені однією схемою, але один пункт приймання не доведений (platform: none мусить глушити сповіщення — цього ніхто не міряв). Токен: 0 влучень у /settings, /api/dash/settings і panel.js; запис без токена і з підробленим — 403 на 8099 і 8100. Секцію ключів провайдерів у схему не складали свідомо: там RSA-OAEP шифрування в браузері під пінований ключ, і переписувати його під генератор форм — це рівно те місце, де помилка відправляє ключ у чужу хмару.

нове, знайдене при перевірці (rig-model-14): CLINE_API_KEY немає в .env, але config.yaml просить його для трьох деплойментів — plan, plan-fb1 і plan-paid-fb1, тобто голова лінії та її перший фолбек. Вони можуть лише віддати 500 Missing credentials, і кожен вибір такого деплойменту коштує ретраю. Агент уже робить: model-plan мусить відмовлятись писати деплоймент, чийого ключа немає в середовищі, і казати, який пропустив.

Паралельно: pie-js — малювання від руки + шари, і текст/стікери/фрейми; публічне ядро free-llm-core; шлюз — health-checks (2630 запитів проти 1286 справжніх)."""


def main():
    token = ""
    for line in io.open("/opt/stacks/oh-telegram/.env", encoding="utf-8").read().split("\n"):
        if line.startswith("TG_BOT_TOKEN="):
            token = line.split("=", 1)[1].strip().strip('"').strip("'")
    chats = [str(c) for c in (json.load(io.open("/opt/stacks/oh-telegram/data/state.json",
                                                encoding="utf-8")).get("paired") or [])]
    sent = 0
    for chat in chats:
        body = urllib.parse.urlencode({"chat_id": chat, "text": TEXT,
                                       "disable_web_page_preview": "true"}).encode()
        try:
            urllib.request.urlopen(
                urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=body),
                timeout=25).read()
            sent += 1
        except Exception as error:                                     # noqa: BLE001
            print("refused for a chat: %s" % str(error)[:140])
    print("sent to %d of %d chats, %d characters" % (sent, len(chats), len(TEXT)))
    return 0 if sent else 1


if __name__ == "__main__":
    raise SystemExit(main())
