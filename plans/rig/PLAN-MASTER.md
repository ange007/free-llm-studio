# MASTER PLAN — kontrl + vicus + php-foundation

Cross-project implementation plan with dependencies and sequencing.

---

## Dependency Graph

```
php-foundation (shared billing)
    │
    ├── kontrl: Tariff expiry + PSP drivers
    │
    └── vicus: Seed tariffs + Model C + PSP drivers
```

---

## Phase 1: Foundation (Week 1-2) — P0 Blockers

### 1.1 Extract Billing to php-foundation
- [ ] Move `PaymentGateway` interface to `libs/php-foundation/src/Billing/Contracts/`
- [ ] Create `PaymentGatewayManager` in foundation
- [ ] Move `ManualGateway` + `StripeGateway` to foundation
- [ ] Update both apps to use foundation billing

**Verification:** `serverkit run_tests app=kontrl` && `serverkit run_tests app=vicus`

### 1.2 Implement Ukrainian PSP Drivers (NovaPay, Fondy)
- [ ] `NovaPayGateway` — primary UA, marketplace split
- [ ] `FondyGateway` — marketplace split, deferred payout
- [ ] Config examples for both apps
- [ ] Webhook routes + signature verification

**Verification:** Test webhook handling with mocked payloads

### 1.3 kontrl: Tariff Expiry Enforcement
- [ ] Create `tariff:check-expiry` command
- [ ] Schedule daily in `Kernel.php`
- [ ] Notify company owners on downgrade
- [ ] Test with expired tariff_orders

### 1.4 vicus: Seed Tariffs
- [ ] Create `TariffsSeeder` (Free + Pro)
- [ ] Add to `DatabaseSeeder`
- [ ] Run seeder, verify in DB

---

## Phase 2: vicus Model C Monetization (Week 2-3) — P0 Launch Blocker

### 2.1 Budget Fields
- [ ] Migration: add `budget_amount`, `budget_currency` to `tasks` and `works`
- [ ] Update `Task` and `Work` models

### 2.2 Invoice + Act Engine (Move from kontrl → php-foundation)
- [ ] Extract `Invoice` model to foundation
- [ ] Extract `Act` model to foundation
- [ ] PDF generation service to foundation
- [ ] Both apps extend foundation models

### 2.3 Work State Machine Extension
- [ ] Add `accepted` and `paid` states
- [ ] Transitions: `done → accepted → paid`
- [ ] Auto-accept timeout (N days)

### 2.4 UI: Budget Input + Invoice/Act Display
- [ ] Budget field in Task creation
- [ ] Invoice/Act view in Work detail
- [ ] Manual "Mark as Paid" toggle

---

## Phase 3: Additional PSP Drivers (Week 3-4) — P1

### 3.1 Ukrainian
- [ ] `WayForPayGateway` (Flitch marketplace)
- [ ] `LiqPayGateway` (PrivatBank)

### 3.2 International
- [ ] `PayPalGateway`
- [ ] `WiseGateway` (cross-border payouts)
- [ ] `PayoneerGateway` (freelancer payouts)

---

## Phase 4: Tariff Pricing & Limits (Week 4)

### 4.1 kontrl: Adjust Pricing
- [ ] Update `TariffsSeeder` prices: Free / $19 / $49 / $99
- [ ] Adjust limits proportionally

### 4.2 vicus: Tariff Limits Enforcement
- [ ] Add `canAddDeals()` to User model
- [ ] Pennant feature flags for Pro features
- [ ] Check limits on Work creation

---

## Phase 5: CI/CD (Week 4-5) — P1 Quality

### 5.1 GitHub Actions Workflows (Both Apps)

| Workflow | Triggers | Steps |
|----------|----------|-------|
| `php-tests.yml` | push, PR | `composer install` → `php artisan test --env=testing` |
| `frontend-build.yml` | push, PR | `npm ci --legacy-peer-deps` → `npm run build` |
| `e2e.yml` | push (main), manual | Build → Start app → `npx playwright test` |
| `lint.yml` | push, PR | PHPStan, ESLint, Stylelint |

### 5.2 Shared Package Testing
- Test php-foundation in isolation
- Test both apps after foundation changes

---

## Phase 6: Polish & Launch Prep (Week 5+)

- Landing page real logos (replace placeholders)
- Compliance/security page
- Documentation
- Beta onboarding flow

---

## Critical Path (Must Complete in Order)

```
1. php-foundation billing extraction
       │
       ├── 2. kontrl tariff expiry ──────► Revenue protection
       │
       ├── 3. vicus tariff seeding ──────► Unblocks Model C
       │
       └── 4. NovaPay + Fondy drivers ───► Enables paid subscriptions
                   │
                   ├── 5. vicus Model C (Budget→Invoice→Act)
                   │
                   └── 6. kontrl PSP integration
```

---

## Team Allocation (2 Developers)

| Developer | Focus |
|-----------|-------|
| Dev 1 | php-foundation billing, PSP drivers, kontrl tariff expiry |
| Dev 2 | vicus tariff seeding, Model C monetization, UI |

**Pair on:** CI/CD setup, cross-app verification after shared changes

---

## Test Commands Reference

```bash
# kontrl
cd /workspace/kontrl
php artisan test --env=testing --path=database/migrations
npm run build
npx playwright test --project=chromium

# vicus
cd /workspace/vicus
php artisan test --env=testing --path=database/migrations
npm run build
npx playwright test --project=chromium

# php-foundation
cd /workspace/libs/php-foundation
./vendor/bin/phpunit
```

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| PSP credentials not available | Start with ManualGateway, swap when creds ready |
| Shared code breaks other app | Always run both test suites after foundation changes |
| Tariff expiry logic edge cases | Comprehensive tests for grace periods, notifications |
| Model C scope creep | Strict MVP: budget + invoice + act + manual payment ONLY |

---

## Definition of Done per Phase

### Phase 1 Done When:
- [ ] Both apps use foundation billing
- [ ] NovaPay + Fondy drivers work (mocked)
- [ ] kontrl tariff expiry command runs and downgrades correctly
- [ ] vicus has Free + Pro tariffs seeded

### Phase 2 Done When:
- [ ] vicus Work has budget field
- [ ] Invoice + Act generated on Work completion
- [ ] Manual payment status toggle works
- [ ] PDF download works

### Phase 3 Done When:
- [ ] All 7 PSP drivers implemented
- [ ] Each has webhook signature verification
- [ ] Config documented for both apps

### Phase 4 Done When:
- [ ] kontrl pricing updated
- [ ] vicus enforces deal limits per tariff

### Phase 5 Done When:
- [ ] All 4 workflows pass on main branch
- [ ] PR checks block merge on failure

---

## Notes

- **Never commit without explicit approval**
- **Always verify both apps after shared code changes**
- **Use `serverkit run_tests` for test runs**
- **8 kontrl test failures + 1 vicus test failure are baseline**