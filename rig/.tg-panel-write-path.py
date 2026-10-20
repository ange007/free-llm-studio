# -*- coding: utf-8 -*-
"""Send the panel write-path status to the paired Telegram chats.

Reads the bot token from the bridge's own `.env` at call time and never writes it anywhere - the same rule
`rig-gateway-watch` follows. The chats come from the bridge's learned pairings, so a new operator does not
have to be listed here.
"""
import io
import json
import subprocess
import urllib.parse
import urllib.request

TEXT = u"""панель: запис без токена закрито

• виключення для 127.0.0.1 прибране. POST без токена → 403 на 8099 і на 8100, GET → 200. Перевірив своїми пробами, не з рапорту.
• canvas-lane-follow і room-outcome-audit носять X-Panel-Token (файл 0600, 43 символи, читають root-юніти). Доказ — справжнє знімання паузи: paused → running на кімнаті bf532be6.
• порти розділено за призначенням: 8099 машинний, 8100 операторський. Лише 4 сторінкові шляхи перекидають на https, /api/* і /static/* не рухаються, ?plain=1 вимикає перекидання. Це не межа прав: токен потрібен на обох.
• /api/tasks віддавав [] на ригу з 6 кімнатами — читав тільки goal-записи місточка, а всі 8 закриті ще 21–27 серпня. Тепер читає й кімнати: 7 карток, 76 змінених файлів на картці 906b2a3f, 99 рядків диффу для base-state/i18n/utils.ts (40 add / 36 del / 17 ctx / 2 hunk).
• контраст диффу в 8 комбінаціях (390×844 і 1440×900, темна і світла, unified і split): мінімум 4.87:1 — маркер додавання у світлій. 0 переповнень, 0 помилок консолі.
• dash_demos: 9 http-запросів → 5, одна сесія з паралельними викликами. /api/dash/demos 0.672 → 0.441 с холодний, 0.682 → 0.001 с після TTL. Вкладка routing у браузері 1061 → 653 мс.
• знайдено при перевірці, окремою задачею rig-panel-11: працююча кімната показується як merged, бо ahead == 0, а агенти не комітять — і типовий фільтр live її ховає. bf532be6: running, 85 неcкомічених файлів, state merged.
• нічого не закомічено і не запушено; .bak лежить біля кожного зміненого файла, дзеркало сходиться md5 по трьох інструментах."""


def main():
    env = io.open("/opt/stacks/oh-telegram/.env", encoding="utf-8").read()
    token = ""
    for line in env.split("\n"):
        if line.startswith("TG_BOT_TOKEN="):
            token = line.split("=", 1)[1].strip().strip('"').strip("'")
    state = json.load(io.open("/opt/stacks/oh-telegram/data/state.json", encoding="utf-8"))
    chats = [str(c) for c in (state.get("paired") or [])]
    if not token or not chats:
        print("nobody to tell: token %s, chats %d" % ("present" if token else "absent", len(chats)))
        return 1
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
            print("refused for chat ending %s: %s" % (chat[-3:], str(error)[:120]))
    print("sent to %d of %d paired chats, %d characters" % (sent, len(chats), len(TEXT)))
    return 0 if sent else 1


if __name__ == "__main__":
    raise SystemExit(main())
