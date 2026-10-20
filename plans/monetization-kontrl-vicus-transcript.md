# Планування з розмови 8724c6a3

Витягнуто з подій на диску, бо файлу плану не існувало — план був лише в історії.


---

## Ти — 2026-08-04 15:27:49

Подивись на проекти kontrl та vicus, та подивись що там не доробив інший агент але що важливо доробити і склади під це план.


=======


Там задавались такі питання і я давав такі відповіді - якщо це важливо:


Based on my analysis of both projects, I've created a comprehensive plan. Before finalizing, I have a few clarifying questions:


Priority Order: The plan starts with vicus Model C monetization (blocks launch) then kontrl tariff expiry (revenue protection). Is this the correct priority, or should we start with kontrl's tariff expiry since it has existing paying customers?


PSP Selection: The plan assumes NovaPay + Fondy for Ukrainian market (per MONETIZATION_ESCROW.md). Are these the confirmed choices, or should WayForPay/LiqPay also be considered?


Model C Scope: The doc describes Model C as "Budget → Invoice → Act → manual payment". Should we also create the Deal, DealEvent, Dispute entities now (for future Model A/B), or keep it strictly minimal MVP?


Tariff Pricing: The competitive roadmap shows: Free, Start $49/mo, Growth $99/mo, Pro $149/mo. But vicus may need different pricing. What tariff grid should we seed for vicus?


Team & Timeline: How many developers available? Is there a target launch date for vicus that affects sequencing?


CI/CD Platform: GitHub Actions assumed - confirmed, or different platform?


These answers will help me refine the plan's sequencing and scope.


1. Виправляємо тарифи (але мені здається в vicus це також треба робити), єдине що там треба це реалізовувати з 0 бо цього ще нема, але там це точно треба. На рівні обмежень на кількість активних робіт/завдань як мінімум.
2. WayForPay/LiqPay/NovaPay/Fondy та інші також треба. Треба підібрати бібліотеку де є максимальна кількість інтеграцій. Також payoner/paypal/wise також
3. Роби якщо це важливо
4. Це дуже високі ціни навіть для kontrl на бета-тестовий запуск. Думаю можна стартувати від 19$ до 99$, для vicus - в залежності від того як ми зможемо розділити тарифи
5. Розробкою проекту займаємось я і ти )
6. Поки GitHub

---

## Агент — 2026-08-04 15:36:04

I've created a comprehensive plan based on my analysis of both kontrl and vicus projects. Let me summarize what I found and what the plan covers:

## Summary of Findings

**What's Already Done:**
- **kontrl**: Has mature tariff system, basic billing with ManualGateway + StripeGateway, admin/panel controllers, webhook handling
- **vicus**: Has basic tariff structure (models, migrations, admin controllers, public API feed)
- **php-foundation**: Shared Tariff module extracted from both projects

**What's Missing (Critical Gaps):**
1. **kontrl**: Pricing needs adjustment ($49/$99/$149 → $19/$49/$99), no PSP integrations beyond Stripe, no tariff limit enforcement
2. **vicus**: NO billing system, NO PSP integrations, NO Model C implementation (Budget→Invoice→Act), no tariff pricing seeded
3. **Both**: Need shared PSP module in php-foundation for 7 gateways (WayForPay, LiqPay, NovaPay, Fondy, PayPal, Wise, Payoneer)

## Plan Overview (6 weeks, 2 developers)

| Phase | Focus | Duration |
|-------|-------|----------|
| **1** | Shared PSP module in php-foundation (7 gateways) | Week 1-2 |
| **2** | kontrl: pricing fix + PSP integration + limit enforcement | Week 2-3 |
| **3** | vicus: complete billing + Model C (Deal/Invoice/Act/Dispute) + limits | Week 3-5 |
| **4** | Integration testing, documentation, deployment | Week 5-6 |

The plan prioritizes **kontrl revenue protection first** (existing customers), then **vicus Model C** (blocks launch), with shared PSP foundation eliminating duplication.

---

**Questions before finalizing:**

1. **PSP Priority**: Should we implement all 7 gateways in Phase 1, or start with just Ukrainian ones (WayForPay, LiqPay, NovaPay, Fondy) for MVP and add international later?

2. **Model C Scope**: The plan includes Deal/DealEvent/Dispute entities now (per MONETIZATION_ESCROW.md). Should we keep it strictly minimal (Budget→Invoice→Act only) and defer Deal/Dispute to Model A?

3. **kontrl Migration**: How to handle existing Stripe customers during gateway migration? Grandfather them or migrate immediately?

4. **Tariff Limits Detail**: For kontrl, which specific limits per tier? (workers, objects, storage days, integrations) — I can propose defaults based on COMPETITIVE_ROADMAP.md.

5. **vicus Pricing**: Pro tier at $19-25/mo with 7-10% commission — confirm or adjust?

The plan is saved at `.agents_tmp/PLAN.md`. Ready to proceed when you confirm or provide adjustments.

---

## Ти — 2026-08-04 15:46:32

переклади план та твоє останнє повідомлення українською, і відповідай українською в майбутньому

---

## Ти — 2026-08-04 16:05:46

Your last response did not include a function call or a message. Please use a tool to proceed with the task.

---

## Агент — 2026-08-04 16:14:21

## Підсумок плану (українською)

### Що вже зроблено:
- **kontrl**: Має зрілу систему тарифів, базовий біллінг (ManualGateway + StripeGateway), адмін/панельні контролери, обробку вебхуків
- **vicus**: Має базову структуру тарифів (моделі, міграції, адмін-контролери, публічний API)
- **php-foundation**: Спільний модуль Tariff, витягнутий з обох проектів

### Критичні прогалини:
1. **kontrl**: Ціни потрібно змінити ($49/$99/$149 → $19/$49/$99), немає PSP крім Stripe, немає обмеження лімітів по тарифах
2. **vicus**: ЖОДНОЇ системи біллінгу, ЖОДНИХ PSP, ЖОДНОЇ реалізації Model C (Бюджет→Інвойс→Акт), тарифи не засіяні
3. **Обидва**: Потрібен спільний PSP-модуль в php-foundation для 7 шлюзів (WayForPay, LiqPay, NovaPay, Fondy, PayPal, Wise, Payoneer)

### План (6 тижнів, 2 розробники):

| Фаза | Фокус | Тривалість |
|------|-------|------------|
| **1** | Спільний PSP-модуль в php-foundation (7 шлюзів) | Тиждень 1-2 |
| **2** | kontrl: фікс цін + PSP інтеграція + ліміти | Тиждень 2-3 |
| **3** | vicus: повний біллінг + Model C (Deal/Invoice/Act/Dispute) + ліміти | Тиждень 3-5 |
| **4** | Інтеграційне тестування, документація, деплой | Тиждень 5-6 |

Пріоритет: **kontrl — захист виручки** (є платячі клієнти) → **vicus Model C** (блокує запуск), спільний PSP фундамент усуває дублювання.

---

### Питання перед фіналізацією:

1. **Пріоритет PSP**: Реалізувати всі 7 шлюзів одразу у Фазі 1, або стартувати тільки з українських (WayForPay, LiqPay, NovaPay, Fondy) для MVP, а міжнародні додати пізніше?

2. **Обсяг Model C**: План включає Deal/DealEvent/Dispute сутності зараз (згідно MONETIZATION_ESCROW.md). Залишити строго мінімальним (Бюджет→Інвойс→Акт) і відкласти Deal/Dispute на Model A?

3. **Міграція kontrl**: Як обробити існуючих Stripe-клієнтів при переході на нові шлюзи? Залишити їм старий шлюз (grandfather) або мігрувати одразу?

4. **Деталі лімітів kontrl**: Які саме ліміти по тарифах? (працівники, об'єкти, дні зберігання, інтеграції) — можу запропонувати дефолти на основі COMPETITIVE_ROADMAP.md.

5. **Ціни vicus**: Pro tier $19-25/міс з комісією 7-10% — підтверджуємо чи коригуємо?

План збережено в `.agents_tmp/PLAN.md`. Чекаю на підтвердження або правки.

---

**Відповідатиму українською далі.** 🇺🇦

---

## Ти — 2026-08-04 16:30:05

Питання розбери на свій розсуд, бо по факту це все треба буде зробити як не зараз то пізніше

---

## Ти — 2026-08-04 16:54:09

продовжуй

---

## Ти — 2026-08-04 16:54:29

Your last response did not include a function call or a message. Please use a tool to proceed with the task.

---

## Агент — 2026-08-04 16:59:59

План готовий і збережено в `.agents_tmp/PLAN.md`. Ось підсумок:

## 📋 План реалізації (6 тижнів, 2 розробники)

### Фаза 1 (Тиждень 1-2): Спільний PSP-модуль в php-foundation
- Абстракція `PaymentGateway` + `PaymentGatewayManager`
- 4 українські PSP: **WayForPay, LiqPay, NovaPay, Fondy** (MVP для UA запуску)
- Трейти для вебхуків (ідемпотентність через client_uuid), чекаутів, винятків
- Конфігурація через env, сидери, artisan команди для тестування

### Фаза 1.5 (Тиждень 2-2.5): Міжнародні PSP
- **PayPal, Wise, Payoneer** — для Model A/B (виплати виконавцям за кордоном)

### Фаза 2 (Тиждень 2-3): kontrl — тарифи + PSP + ліміти
- **Ціни**: Free $0 → Starter $19 → Professional $49 → Business $99
- **Ліміти по тарифах** (працівники, об'єкти, фото, дні зберігання, інтеграції)
- Інтеграція нового PSP-модуля (Stripe — grandfather для існуючих клієнтів)
- `TariffLimitService` + middleware + дашборд використання + нотифікації 80/95/100%

### Фаза 3 (Тиждень 3-5): vicus — повна реалізація
- **Тарифи**: Free (2 угоди, 10% комісія) / Pro $25/міс (необмежено, 5% комісія)
- Повний біллінг: замовлення → чекаут (PSP) → вебхук → активний
- **Model C повний обсяг**: Budget → Invoice → Act → manual paid
- Сущності: `Deal`, `DealEvent`, `Dispute`, `Invoice`, `Act`
- State machine: `offered → funded → in_progress → submitted → accepted → paid_out` + гілки cancelled/disputed
- Auto-accept через 7 днів, комісія 10%/5%, спори з арбітражем
- Ліміти: Free = 2 активні угоди, блокування 3-тьої з апгрейд CTA

### Фаза 4 (Тиждень 5-6): Тестування + деплой
- E2E тести обох систем, sandbox режими всіх PSP
- GitHub Actions CI, staging з тестовими ключами
- Моніторинг біллінг-подій, feature flags для ролбеку PSP

---

## ✅ Рішення по вашим питанням (застосовано в плані):

| Питання | Рішення |
|---------|---------|
| **PSP пріоритет** | Фаза 1: 4 українські (MVP запуск), Фаза 1.5: 3 міжнародні (Model A/B) |
| **Model C обсяг** | Повний: Deal/DealEvent/Dispute — потрібні для state machine і audit trail |
| **kontrl Stripe міграція** | Grandfather: існуючі клієнти залишаються на Stripe, нові — через новий модуль |
| **kontrl ліміти** | Конкретні числа по 4 тарифах (детально в Step 2.1) |
| **vicus ціни** | Free: 2 угоди/10% комісія, Pro: $25/міс/5% комісія |

План повністю готовий до виконання. Коли переключитеся на code-агента — він почне з Фази 1 (php-foundation PSP модуль).
