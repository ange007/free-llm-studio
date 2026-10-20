# -*- coding: utf-8 -*-
"""Send the pie-js phase-3 status to the paired Telegram chats. Token read at call time, never stored."""
import io
import json
import urllib.parse
import urllib.request

TEXT = u"""pie-js: малювання, шари, текст, стікери, фрейми — код є, зелений; лишилось під'єднати три з них до елемента

Перевірив своїми прогонами, не з рапортів:
• npm test — 370 passed (370), EXIT:0 (було 205)
• покриття — All files 94.81 / 86.05 / 96.53 (базові були 90.75 / 80.47)
• test:e2e — 296 passed (1.5m), EXIT:0 (було 256; +40 це рівно два нових файли: draw.spec.ts і layers.spec.ts, по 10 тестів)
• verify:release — EXIT:0: 11 пакетів, 56 бюджетів, 1 066 331 B raw / 312 063 B gzip

Малювання від руки зроблено як ти просив: freehand, лінія, крива, polyline, гумка — і елемент отримав ДРУГИЙ просторовий контракт (потік вказівника з pointer capture і склеюванням подій), а не лише прямокутник. Тобто сторонній інструмент, який просить шлях, отримує той самий оверлей, ту саму клавіатуру й ті самі оголошення. Шари: список операцій і є z-order, перестановка — крок історії, undo її накриває. axe 0 порушень на обох нових поверхнях.

Три обриви мережі поклали чотирьох агентів на середині. Стан на диску я перевірив сам і підняв роботу далі; нічого не зламано.

Що знайшлось при перевірці (три нові файли задач, бо це саме ті дефекти, які набір не бачить):
1. pie-js-08: приховати СЕРЕДНІЙ рядок у шарах і показати назад — він повертається в низ стека. Причина на один рядок глибша: History.rewrite перебудовує через buildCommand(record), який передає record.params, тому BaseCommand видає НОВИЙ id, а памʼять елемента тримає якір саме за id. При тому types.ts:57 обіцяє, що цей id стабільний. Два e2e, які торкаються прихованих рядків, проходять випадково — обидва беруть рядок, у якого якір null або він і так останній.
2. pie-js-09: у цьому репозиторії ЖОДЕН тестовий файл не типізується — у кожному tsconfig стоїть exclude src/**/*.test.ts, а vitest транспілює без перевірки. Два з трьох падінь сьогодні були саме неімпортовані імена, а третє таке ж не проявилось узагалі, бо файл упав рядком вище. tsc ловить це безкоштовно.
3. pie-js-10: шлях експорту не чекає ні ensureFontsLoaded(), ні prepareStickers() — тобто текст експортується запасним шрифтом, а стікер розтягнутим растром з превʼю. Нічого не падає, файл валідний PNG правильного розміру. Обидва плагіни вже мають функції, які про це кажуть (fontMisses, stickerRenderNotes) — їх теж ніхто не кличе.

Зараз працюють два агенти: один під'єднує текст/стікери/фрейми до елемента (панелі зі схеми, обидві розкладки, e2e по експортованих байтах) плюс лагодить 10 і 08; другий ставить типізацію тестів як воротар у verify:release — з обовʼязковим доказом, що воротар СПРАВДІ відмовляє, а не просто зелений.

Оцінка до повного v1 після цього: режими монтування (inline/modal/overlay) і закриття фази 5 — CHANGELOG і licence-заголовки. Оригінальна версія, до речі, тексту й стікерів мала лише 273 рядки разом, а filters.js і shapes.js там були порожні файли."""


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
