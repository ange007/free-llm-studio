## 4а-2. Оновлення або перевстановлення LiteLLM — цілою командою

`uv tool install --force` перебирає venv із нуля й губить те, що доставлялось окремо. Для LiteLLM це
**prisma**: пакет `litellm[proxy]` його не тягне, проксі без нього не стартує, а після встановлення
клієнт треба ще згенерувати під схему. Заміряно 05.09.2026: спроба оновитись по частинах поклала шлюз
на 12 хвилин і обірвала двох працюючих агентів.

```bash
T=/root/.local/share/uv/tools/litellm
pg_dump "$(grep -oE 'DATABASE_URL=.*' /etc/litellm/.env | cut -d= -f2-)" > /root/litellm-before.sql
cp /etc/litellm/config.yaml /root/config.yaml.before
uv tool install "litellm[proxy]==<версія>" --with prisma --with google-cloud-aiplatform --force
export PATH=$T/bin:$PATH        # генератор шукає prisma-client-py у PATH
$T/bin/python -m prisma generate --schema $T/lib/python3.12/site-packages/litellm_proxy_extras/schema.prisma
systemctl restart litellm
llm-verify                      # мусить бути нуль FAIL
```

Дві помилки, які тут легко зробити:

* **відкочувати за припущенням.** Падіння після оновлення виглядає як несумісність версії, а може бути
  втрачена залежність — і тоді відкат падає так само. Спершу читай трасу: `ModuleNotFoundError: prisma`
  і `Unable to find Prisma binaries. Please run 'prisma generate' first.` називають причину прямо;
* **робити це при живих агентах.** Простій шлюзу для агента — не пауза, а обрив: обидві розмови пішли
  в `error` і потребували `POST /conversations/<id>/run`. Робота на диску при цьому ціла.

