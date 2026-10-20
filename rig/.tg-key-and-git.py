# -*- coding: utf-8 -*-
"""Send the ssh-key rotation and the first commit to the paired Telegram chats.

Reads the bot token from the bridge's `.env` at call time; never writes it anywhere and never prints it.
"""
import io
import json
import urllib.parse
import urllib.request

TEXT = u"""ключ ротовано, і free-llm нарешті має історію

СЕРЙОЗНЕ: у синхронізованому дереві лежав приватний ssh-ключ. devtools-stacks/serverkit-mcp/id_sk, ED25519, з 2026-08-04 до сьогодні — тобто пʼять тижнів у MEGA і в її версійній історії. Він авторизований як root на хості застосунків, але під command="/usr/local/bin/sk-run" і з вимкненими всіма форвардингами, тож досяжне було не root-шелл, а список дозволених дій sk-run: білди, тести, демо, new-app.

Ротація доведена прогонами, не словами:
• новий ключ SHA256:gGzOs4uDOXvb… авторизований з тим самим forced command, контейнер перезапущено;
• шлях панелі через MCP і ssh працює: /api/dash/demos → raised: ['pie-js-demo'], candidates: 3;
• старий рядок прибрано з authorized_keys (лишились copilot-local, ange007-wsl, новий serverkit);
• старий ключ відмовлено: Permission denied (publickey,password);
• відставлена пара лежить у /root/keys-retired на 109, поза всіма дзеркалами.

Причину теж закрито: stacks-backup копіював цей файл, а його власний заголовок стверджує, що .env "included on purpose" — і .env ніколи не копіювались лише тому, що глоб не бере dotfiles. Тепер відмова явна, за іменем і за першим рядком файла: refused: serverkit-mcp/id_sk (key material). Другий паркан — .megaignore.

Знайшов це rig/publish-audit.py — новий сканер, який я написав перед першим комітом і запускаю по staged файлах, бо .gitignore це лише заявка, поки індекс з нею не згоден. Історію не можна розлікувати.

git:
• Domains/free-llm — це репозиторій rig, перший коміт b32c6fb, 841 файл, 155 846 рядків, 0 секретів у staged;
• дзеркало /srv/git/free-rig.git на хості застосунків, main запушено;
• .megaignore додано (MEGA не несе .git — саме тому дзеркала й існують);
• публічне ядро (Domains/free-llm-core → /srv/git/free-llm.git) будує окремий агент з обовʼязковим SAFE to publish перед комітом.

Ще винне рішення власника: ротація мастер-ключа шлюзу і чотирьох ключів провайдерів — старі копії теж у версійній історії MEGA, а ключ у флоту один на всіх (rig-model-13), тому ротація зупиняє все одночасно.

Паралельно: pie-js — два агенти (малювання від руки + панель шарів; текст/стікери/фрейми), панель — rig-panel-11 і решта rig-panel-07, шлюз — rig-model-06."""


def main():
    token = ""
    for line in io.open("/opt/stacks/oh-telegram/.env", encoding="utf-8").read().split("\n"):
        if line.startswith("TG_BOT_TOKEN="):
            token = line.split("=", 1)[1].strip().strip('"').strip("'")
    chats = [str(c) for c in (json.load(io.open("/opt/stacks/oh-telegram/data/state.json",
                                                encoding="utf-8")).get("paired") or [])]
    if not token or not chats:
        print("nobody to tell")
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
            print("refused for a chat: %s" % str(error)[:120])
    print("sent to %d of %d chats, %d characters" % (sent, len(chats), len(TEXT)))
    return 0 if sent else 1


if __name__ == "__main__":
    raise SystemExit(main())
