# PLAN: Billing & Tariff Completion — kontrl + vicus

Загальний план для завершення billing/tariff системи в обох проектах. Базується на PLAN-billing-tariff-completion.md, PLAN-comprehensive.md та PLAN-tariff-billing-psp.md.

---

## kontrl — завершення billing (P0/P1)

### 1. Stripe webhook signature verification (shared)
- [ ] **Файл**: `libs/php-foundation/src/Billing/Gateways/StripeGateway.php`
- **Дія**: Додати перевірку підпису через `STRIPE_WEBHOOK_SECRET`, безпечний парсинг події після верифікації (`Stripe\Webhook::constructEvent` або ручний HMAC)

### 2. TariffOrderObserver для kontrl
- [ ] **Файл**: `kontrl/app/Observers/TariffOrderObserver.php` (новий)
- **Дія**: При `updated`, якщо `status === 'active'` і раніше не було → `Company::whereId($order->company_id)->update(['tariff_id' => $order->tariff_id])`

### 3. Реєстрація Observer в kontrl
- [ ] **Файл**: `kontrl/app/Providers/AppServiceProvider.php`
- **Дія**: `TariffOrder::observe(TariffOrderObserver::class)`

### 4. Webhook idempotency
- [ ] **Файл**: `libs/php-foundation/src/Billing/Gateways/StripeGateway.php`
- **Дія**: Перевірка `$order->status !== 'active'` перед обробкою, використання `client_reference_id` з Stripe session

### 5. Перевірка Panel CompaniesController endpoints
- [ ] **Файл**: `kontrl/app/Http/Controllers/Api/Panel/CompaniesController.php`
- **Дія**: Перевірити наявність `tariff()`, `tariffOrders()`, `changeTariff()` — повертають правильний shape (tariffs, current, pending_order, checkout)

### 6. Tariff expiry command (якщо ще не зроблено)
- [ ] **Файл**: `kontrl/app/Console/Commands/CheckTariffExpiry.php`
- **Дія**: Щодня знаходить закінчені замовлення, надсилає сповіщення `notify_before_days` до закінчення, grace period `grace_days` перед пониженням до Free. Планувальник в `Kernel.php`.

---

## vicus — повне billing (P0 — launch blockers)

### 7. BillingWebhookController + route
- [ ] **Файли**: `vicus/app/Http/Controllers/Api/Site/BillingWebhookController.php` (новий), `vicus/routes/api.php`
- **Дія**: Скопіювати/адаптувати з kontrl, використовує shared gateway. Route: `POST /api/billing/webhook`

### 8. Додати tariff_id до users таблиці (міграція)
- [ ] **Файл**: `vicus/database/migrations/xxxx_add_tariff_id_to_users.php` (нова)
- **Дія**: `tariff_id` unsignedBigInteger, nullable, foreign key до tariffs. Оновити `User::tariffAllows()` читати з `$this->tariff` relation.

### 9. Реєстрація Pennant feature flags з Tariff
- [ ] **Файл**: `vicus/app/Providers/PennantServiceProvider.php` (новий або оновити)
- **Дія**: Визначити прапорці: `photo_upload_access`, `messenger_integration_access`, `callback_integration_access`, `service_catalog_access`, `checklist_access`, `report_access`, `chat_access`. Scope by User.

### 10. TariffOrderObserver для vicus
- [ ] **Файл**: `vicus/app/Observers/TariffOrderObserver.php` (новий)
- **Дія**: При `active` статус → `$order->user->update(['tariff_id' => $order->tariff_id])`

### 11. Реєстрація Observer в vicus
- [ ] **Файл**: `vicus/app/Providers/AppServiceProvider.php`
- **Дія**: `TariffOrder::observe(...)`

### 12. Admin approve/reject → apply to User
- [ ] **Файл**: `vicus/app/Http/Controllers/Api/Admin/Tariffs/TariffOrdersController.php`
- **Дія**: Override `applyTariffToOwner()` — записати `tariff_id` на User. Override `onApproved()` / `onRejected()` для сповіщень.

### 13. TariffOrderStatus notification
- [ ] **Файл**: `vicus/app/Notifications/TariffOrderStatus.php` (новий)
- **Дія**: Скопіювати з kontrl — email/in-app notification до user.

### 14. Panel TariffController
- [ ] **Файл**: `vicus/app/Http/Controllers/Api/Panel/User/TariffController.php` (новий)
- **Дія**: Ендпоїнти: `tariff()` → {tariffs, current_tariff, pending_order}, `tariffOrders()` → history, `changeTariff()` → створює order, повертає gateway checkout.

### 15. Panel useChangeTariff composable
- [ ] **Файл**: `vicus/resources/js/src/views/panel/tariff/useChangeTariff.ts` (новий)
- **Дія**: Адаптувати з kontrl — завантажує тарифи, показує current/pending, відправляє зміну.

### 16. Panel tariff UI компоненти
- [ ] **Файли**: `vicus/resources/js/src/views/panel/tariff/*.vue` (нові)
- **Дія**: Modal/page для вибору тарифу.

### 17. Tariff expiry command для vicus
- [ ] **Файл**: `vicus/app/Console/Commands/CheckTariffExpiry.php` (новий)
- **Дія**: Те саме що kontrl, але scope by User. Планувальник в `Kernel.php`.

### 18. TariffsSeeder з MVP цінами
- [ ] **Файл**: `vicus/database/seeders/TariffsSeeder.php` (новий)
- **Дія**: 
  - Free → $0 → 2 active works, basic elements
  - Start → $19/mo → 10 active works, templates, export
  - Growth → $49/mo → 50 active works, white-label, API
  - Pro → $99/mo → Unlimited, priority support, 5% commission (vs 10%)

---

## vicus — Model C Monetization (P0 — launch blocker)

### 19. Model C — budget fields в works
- [ ] **Файл**: `vicus/database/migrations/xxxx_add_budget_to_works.php` (нова)
- **Дія**: `budget_amount`, `budget_currency`, `budget_accepted_at`

### 20. Model C — invoices таблиця
- [ ] **Файл**: `vicus/database/migrations/xxxx_create_invoices_table.php` (нова)
- **Дія**: `work_id`, `number`, `status`, `pdf_path`, `signed_url`

### 21. Model C — acts таблиця
- [ ] **Файл**: `vicus/database/migrations/xxxx_create_acts_table.php` (нова)
- **Дія**: `work_id`, `number`, `status`, `pdf_path`, `signed_at`

### 22. Model C — Work model: budget + state machine
- [ ] **Файл**: `vicus/app/Models/Work.php`
- **Дія**: Додати budget поля, розширити state machine: `draft → process → checking → done → invoiced → paid`

### 23. Model C — Invoice model
- [ ] **Файл**: `vicus/app/Models/Invoice.php` (новий)
- **Дія**: Розширити foundation invoice engine

### 24. Model C — Act model
- [ ] **Файл**: `vicus/app/Models/Act.php` (новий)
- **Дія**: Розширити foundation act engine

### 25. Model C — InvoiceController
- [ ] **Файл**: `vicus/app/Http/Controllers/Api/InvoiceController.php` (новий)
- **Дія**: Генерація invoice/act при завершенні work

### 26. Model C — Work UI для budget/invoice/act
- [ ] **Файли**: `vicus/resources/js/src/views/Work/` (нові)
- **Дія**: UI компоненти для budget input, invoice/act display

---

## Both Apps — CI/CD (P1)

### 27. GitHub Actions workflows
- [ ] **Файли**: `.github/workflows/php-tests.yml`, `frontend-build.yml`, `e2e.yml`, `lint.yml` (в обох проектах)
- **Дія**: 
  - PHP: composer install, phpstan, phpunit, migration check
  - Frontend: npm ci --legacy-peer-deps, npm run build, npm run typecheck
  - E2E: playwright (опціонально, потребує services)
  - Lint: PHPStan, ESLint, Stylelint

---

## Порядок реалізації (пріоритети)

| Пріор | Завдання | Примітки |
|-------|----------|----------|
| P0 | vicus: BillingWebhookController + Stripe wiring | Блокує платежі |
| P0 | vicus: tariff_id migration + Pennant flags | Блокує tariffAllows() |
| P0 | Shared: Stripe webhook signature | Потрібно для обох |
| P0 | vicus: TariffsSeeder | Потрібно для тарифів |
| P0 | vicus: Model C (budget → invoice → act) | Core monetization MVP |
| P0 | vicus: Panel TariffController + UI | Користувачі мусять купувати |
| P0 | kontrl: TariffOrderObserver + webhook idempotency | Завершення Stripe flow |
| P1 | vicus: Tariff expiry command | Revenue protection |
| P1 | Both: CI/CD workflows | Quality gate |

---

## Критичні правила (з AGENTS.md / CLAUDE.md)

- **Ніколи не комітити без явного схвалення**
- **Завжди тестувати ОБА аппси після змін у shared коді**:
  ```bash
  cd /workspace/kontrl && php artisan test
  cd /workspace/vicus && php artisan test
  cd /workspace/kontrl && npm run build
  cd /workspace/vicus && npm run build
  ```
- **Використовувати `serverkit run_tests app=kontrl/vicus` для запуску тестів**
- **8 pre-existing kontrl test failures — baseline** (MailTest, SelfieTest, imagejpeg missing) — не трети як регресію
- **Vicus біллить по USER**, kontrl по COMPANY — різна тарифна логіка
- **Postgres не авто-індексує FK колонки** — додавати індекси явно в міграціях
- **Testing DB окрема** — нові міграції потребують `--env=testing --path=database/migrations`