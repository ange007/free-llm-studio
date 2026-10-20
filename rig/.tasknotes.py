# -*- coding: utf-8 -*-
"""Append the measured state to the two vicus task files.

Both runs reported in prose and wrote nothing into the files, and one of the two reports is wrong: the tariff
tab does exist in the DOM. What goes in here is what the runs printed, with the run lines, so the next reader
starts from evidence rather than from a claim. Written in the language of each file.
"""
import io
import datetime

ROOT = "/opt/data/cloud/mega/Domains/vicus/docs/TASKS/"
TODAY = datetime.date.today().isoformat()

PERF = """

## Замір 06.09.2026 — половина шляху, задача лишається відкритою

Прогін агента справді зменшив вагу, але не до бюджету, а звіт «within the specified budgets» не підтверджений
жодним числом. Заміряно вручну після його правок:

```
SSH_ORIGINAL_COMMAND='e2e vicus bundle-size' sk-run  ->  2 failed, 1 passed  ---EXIT:1---
  /uk            3 611 238 Б проти бюджету 3 565 158  (було 3 745 КБ -> стало 3527 КБ, лишилось 45 КБ)
  /panel/works     357 662 Б проти бюджету   262 144  (349 КБ, без змін)
```

Правки в `vite.config.ts` (+89/−16) **лишаю**: 218 КБ на публічній сторінці — це реальний виграш, і відкочувати
його немає причини.

Що лишилось:

- [ ] 45 КБ на `/uk` до бюджету;
- [ ] вхідний файл `/panel/works`: 349 КБ проти 256 КБ — його прогін агента не зрушив;
- [ ] **питання, на яке досі немає відповіді**: який саме файл публічного дерева імпортує редактори
      статично (`vendor-editors` 537 КБ на лендінгу). Доки воно без відповіді, поділ частин — це вгадування.
"""

TARIFF = """

## Замір 06.09.2026 — діагноз агента хибний, вкладка існує

Прогін агента завершився висновком «the tab is not rendering ... component is not rendered». Це не так.
Повний прогін сценаріїв дає інше:

```
SSH_ORIGINAL_COMMAND='e2e vicus tariff-change' sk-run  ->  3 failed, 1 passed (4.6m)  ---EXIT:1---

Error: locator.click: Test timeout of 90000ms exceeded.
  - waiting for locator('a.nav-link').filter({ hasText: /Зміна тарифу|Change tariff/i })
    - locator resolved to <a href="#" role="tab" tabindex="-1" class="nav-link"
        aria-setsize="6" aria-posinset="6" aria-selected="false" aria-controls="__BVID__188" ...>
    2 × waiting for element to be visible, enabled and stable
    170 × waiting for element to be visible, enabled and stable
```

Тобто елемент **є в DOM і знаходиться локатором** — `locator resolved to ...`. Він просто ніколи не стає
«visible, enabled and stable»: 170 спроб і таймаут. Це інша поломка, ніж «не рендериться», і шукати її треба
не в умові рендеру вкладки, а в тому, що робить її неактивною для кліку:

- [ ] нескінченна анімація або перехід на вкладці чи її контейнері — елемент ніколи не «стабільний»;
- [ ] нульовий розмір / `overflow: hidden` смуги вкладок (шоста з шести: `aria-posinset="6"`, `aria-setsize="6"`);
- [ ] щось перекриває її (модальне вікно, тост, спінер, який не зник).

Знімок, відео й трасу прогін лишив у `test-results/tariff-change-*/` — трасу видно через
`npx playwright show-trace`, і саме вона відповідає на це питання за один погляд.

Окремо з консолі того ж прогону (звіт агента): 8 помилок, серед них mixed content і `404` на
`/api/admin/tariff-orders`; запит по тарифи не відбувся. Перевірити, чи це наслідок того самого, чи окрема річ.
"""

for name, text in (("vicus-perf-52-bundle-budget-exceeded.md", PERF),
                   ("vicus-tariff-53-change-flow-red.md", TARIFF)):
    path = ROOT + name
    with io.open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("appended to %s (%d chars)" % (name, len(text)))
