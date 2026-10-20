# 1. OBJECTIVE

Implement a complete monetization system for both kontrl and vicus projects, including:
- **Tariff systems**: Adjust kontrl's pricing ($19-$99), implement vicus's tariff system from scratch
- **PSP Integrations**: Build shared payment gateway module in php-foundation supporting WayForPay, LiqPay, NovaPay, Fondy (Phase 1 MVP), PayPal, Wise, Payoneer (Phase 1.5)
- **Model C for vicus**: Budget → Invoice → Act → manual payment flow with Deal, DealEvent, Dispute entities (full scope per MONETIZATION_ESCROW.md)
- **Billing infrastructure**: Complete vicus's billing system, enhance kontrl's with new PSPs

# 2. CONTEXT SUMMARY

## Projects Overview

**kontrl** (Laravel + Vue):
- Mature project with existing tariff system (Tariff, TariffOrders models)
- Basic billing infrastructure: PaymentGateway interface, ManualGateway, StripeGateway
- Admin/Panel controllers for tariff orders, webhook handling
- Current pricing: Free $0, Start $49, Growth $99, Pro $149 (needs adjustment to $19-$99)
- Billing per company (Company model owns tariff_id)

**vicus** (Laravel + Vue):
- Early stage project with basic tariff structure (Tariff, TariffOrder models, migrations)
- Admin controllers for tariffs, public API feed
- NO billing system, NO PSP integrations
- Billing per user (User model, no Company)
- Needs complete tariff pricing and Model C implementation

**php-foundation** (Shared Laravel package):
- Contains shared Tariff module (models, controllers)
- Ideal location for shared PSP payment gateway module
- Both projects depend on it

## Key Documents
- `kontrl/docs/COMPETITIVE_ROADMAP.md` - kontrl roadmap with tariff pricing
- `vicus/docs/MONETIZATION_ESCROW.md` - vicus monetization strategy, Model C/A/B designs
- User requirements: Lower pricing ($19-$99), multiple PSPs, Model C first

## Dependencies & Constraints
- 2 developers (user + agent)
- CI/CD: GitHub Actions
- PSP module must be shared in php-foundation
- kontrl has existing paying customers (revenue protection priority)
- vicus blocks launch without Model C

## Decisions Made (per user: "everything needs doing eventually")

1. **PSP Priority**: Phase 1 = Ukrainian PSPs (WayForPay, LiqPay, NovaPay, Fondy) for MVP launch. Phase 1.5 = International (PayPal, Wise, Payoneer) for Model A/B readiness.
2. **Model C Scope**: Full scope including Deal, DealEvent, Dispute entities — needed for state machine and audit trail anyway.
3. **kontrl Stripe Migration**: Grandfather existing customers on StripeGateway; new orders use new PSP module. Zero revenue risk.
4. **kontrl Tariff Limits**: Based on COMPETITIVE_ROADMAP.md adjusted for $19/$49/$99 pricing (detailed in Step 2.1).
5. **vicus Pricing**: Free (2 active deals), Pro $25/mo unlimited + 5% commission (vs 10% on Free).

# 3. APPROACH OVERVIEW

## Strategy: Phased Implementation with Shared Foundation

**Phase 1: Foundation & Shared PSP Module** (Week 1-2)
- Build shared PSP payment gateway abstraction in php-foundation
- Implement 4 Ukrainian PSP integrations: WayForPay, LiqPay, NovaPay, Fondy
- Create unified interface for checkout, webhooks, refunds, payouts

**Phase 1.5: International PSPs** (Week 2-2.5)
- Add PayPal, Wise, Payoneer gateways for future Model A/B (payouts to executors)

**Phase 2: kontrl Tariff & Billing Enhancement** (Week 2-3)
- Adjust tariff pricing to $19-$99 range with defined limits
- Integrate new PSP module into kontrl (grandfather Stripe)
- Add tariff limit enforcement (active jobs/tasks limits)

**Phase 3: vicus Complete Implementation** (Week 3-5)
- Seed vicus tariff pricing (Free 2 deals, Pro $25/mo + 5% commission)
- Build complete billing system (orders, checkout, webhooks)
- Implement Model C: Budget → Invoice → Act → manual payment
- Create Deal, DealEvent, Dispute entities with full state machine
- Tariff limit enforcement (active works/tasks)

**Phase 4: Integration & Testing** (Week 5-6)
- End-to-end testing of both systems
- Documentation & deployment prep

## Why This Approach
- Shared PSP module eliminates duplication (DRY)
- kontrl revenue protection first (existing customers)
- vicus Model C unblocks launch
- Sequential phases reduce risk
- 2-dev team can parallelize after shared foundation

# 4. IMPLEMENTATION STEPS

## Phase 1: Shared PSP Payment Gateway Module (php-foundation)

### Step 1.1: Create PSP Gateway Abstraction Layer
**Goal**: Define unified interface for all payment gateways
**Method**: 
- Create `Foundation\Billing\Contracts\PaymentGateway` interface
- Define standard methods: `createCheckout()`, `handleWebhook()`, `createPayout()`, `refund()`, `getTransactionStatus()`
- Create `Foundation\Billing\PaymentGatewayManager` for driver resolution
- Support multiple active gateways simultaneously (per-order selection)
**Reference**: `php-foundation/src/Billing/` (new module)

### Step 1.2: Implement Base Gateway Traits & Helpers
**Goal**: Shared functionality for all gateways
**Method**:
- Create `Foundation\Billing\Traits\HandlesWebhooks` - signature verification, idempotency (client_uuid pattern)
- Create `Foundation\Billing\Traits\ManagesCheckouts` - redirect URL generation, callback handling
- Create `Foundation\Billing\Exceptions\GatewayException` hierarchy
- Create config structure for all PSP credentials
**Reference**: `php-foundation/src/Billing/Traits/`, `php-foundation/config/billing.php`

### Step 1.3: Implement Ukrainian PSP Gateways (Phase 1 MVP)
**Goal**: Support WayForPay, LiqPay, NovaPay, Fondy for UA market launch
**Method**: For each gateway create class implementing PaymentGateway:
- **WayForPayGateway**: Invoice API, recurring payments, split payments (marketplace)
- **LiqPayGateway**: Checkout API, tokenization, split payments
- **NovaPayGateway**: Safe Deal API, escrow hold/release (OLX model)
- **FondyGateway**: Marketplace API, delayed payouts, split
- Each: checkout creation, webhook handling (payment success/fail/refund), payout to executor (Model A ready)
- Sandbox/test mode support for all
**Reference**: `php-foundation/src/Billing/Gateways/Ukraine/`

### Step 1.4: Implement International PSP Gateways (Phase 1.5)
**Goal**: Support PayPal, Wise, Payoneer for Model A/B (cross-border payouts)
**Method**: For each gateway create class implementing PaymentGateway:
- **PayPalGateway**: Orders API, marketplace payouts, instant transfers
- **WiseGateway**: Transfers API, batch payouts, multi-currency
- **PayoneerGateway**: Mass payout API, local receiving accounts
- Focus on payout-to-executor flows (Model A/B requirement)
**Reference**: `php-foundation/src/Billing/Gateways/International/`

### Step 1.5: PSP Configuration & Seeding
**Goal**: Easy configuration for both projects
**Method**:
- Add billing config with all PSP credentials (env-based)
- Create seeder for default gateway configs
- Add artisan commands for gateway testing: `billing:test-gateway {gateway} {amount}`
- Document required credentials per PSP
**Reference**: `php-foundation/config/billing.php`, `php-foundation/database/seeders/BillingSeeder.php`

## Phase 2: kontrl Tariff & Billing Enhancement

### Step 2.1: Adjust Tariff Pricing & Structure
**Goal**: Update kontrl pricing to $19-$99 range with concrete limits
**Method**:
- Update tariff seeder with 4 tiers:
  - **Free** ($0): 5 workers, 1 group, 3 objects, 1 photo/upload, 7 days storage, basic verification
  - **Starter** ($19/mo): 15 workers, 3 groups, 10 objects, 100 photos/mo, 30 days storage, chat, checklist, reports, service catalog
  - **Professional** ($49/mo): 40 workers, 10 groups, 30 objects, 500 photos/mo, 90 days storage, messenger integration, callback integration, service catalog, shifts/schedule
  - **Business** ($99/mo): 80 workers, unlimited groups/objects, unlimited photos, 365 days storage, API/webhooks, SLA reports, priority support, white-label portal
- Add `TariffLimitService` with methods: `canCreateWorker()`, `canCreateObject()`, `canUploadPhoto()`, `getUsage()`
- Add middleware/checks in worker/object/photo creation controllers
- Add usage dashboard in panel with upgrade prompts
**Reference**: `kontrl/database/seeders/TariffSeeder.php`, `kontrl/app/Services/TariffLimitService.php`

### Step 2.2: Integrate PSP Module into kontrl
**Goal**: Replace StripeGateway with new shared PSP system (grandfather existing)
**Method**:
- Update `kontrl/config/billing.php` to use php-foundation gateways
- Create kontrl-specific gateway config (per PSP credentials via env)
- Keep StripeGateway for existing customers (check `company.tariff_id` + existing subscription)
- New orders route through `PaymentGatewayManager` with gateway selection
- Add gateway selection per tariff/order in admin panel
**Reference**: `kontrl/config/billing.php`, `kontrl/app/Providers/BillingServiceProvider.php`

### Step 2.3: Tariff Limit Enforcement
**Goal**: Enforce limits on active workers/objects/photos per tariff
**Method**:
- Create `TariffLimitService` with methods: `canCreateWorker()`, `canCreateObject()`, `canUploadPhoto()`, `getUsage()`
- Add middleware/checks in worker/task creation controllers
- Add usage dashboard in panel with visual indicators
- Notify when approaching limits (80%, 95%, 100%)
- Block creation at 100% with upgrade CTA
**Reference**: `kontrl/app/Services/TariffLimitService.php`, `kontrl/app/Http/Controllers/Api/Panel/`

## Phase 3: vicus Complete Implementation

### Step 3.1: Seed vicus Tariff Pricing
**Goal**: Define vicus tariff tiers with pricing per MONETIZATION_ESCROW.md
**Method**:
- **Free**: 2 active deals, 10% commission, basic templates, community support
- **Pro** ($25/mo): Unlimited active deals, 5% commission, unlimited templates, white-label portal, priority support, API access
- Create tariff seeder with features (localized benefits via `features` jsonb)
- Define limits: active deals, templates, white-label, commission rate, API access
**Reference**: `vicus/database/seeders/TariffSeeder.php`

### Step 3.2: Build vicus Billing System
**Goal**: Complete billing flow for tariff subscriptions
**Method**:
- Create `TariffOrdersController` (panel side) - order creation, checkout via PSP
- Create `BillingWebhookController` - handle PSP callbacks (idempotent)
- Create `TariffLimitService` - enforce active deals limit per tier
- Integrate php-foundation PSP module (Ukrainian PSPs for MVP)
- Add admin approval fallback (ManualGateway) for edge cases
**Reference**: `vicus/app/Http/Controllers/Api/`, `vicus/app/Services/BillingService.php`

### Step 3.3: Model C Implementation - Core Entities
**Goal**: Budget → Invoice → Act → manual payment flow with full domain
**Method**:
- Create migrations: `deals`, `deal_events`, `disputes`, `invoices`, `acts`
- Create models: `Deal`, `DealEvent`, `Dispute`, `Invoice`, `Act`
- Implement state machine: `offered → funded → in_progress → submitted → accepted → paid_out`
  - Branches: `cancelled(refund)` from funded/in_progress, `disputed → resolved(split/refund)` from accepted
- Add relations: Deal belongsTo Work, User (customer/executor), hasMany DealEvent, hasOne Invoice, hasOne Act
- DealEvent: immutable audit log (state, payload, PSP webhook data, user_id)
**Reference**: `vicus/database/migrations/*_create_deal_tables.php`, `vicus/app/Models/Deal.php`, etc.

### Step 3.4: Model C - Budget & Invoice Flow
**Goal**: Budget on brief acceptance, invoice/act generation on completion
**Method**:
- Add `budget_amount`, `budget_currency` to Work model
- On Work acceptance (customer confirms): create Deal with budget, status `offered`
- On Work completion (executor submits): generate Invoice + Act (reuse kontrl's document engine from php-foundation)
- Manual payment confirmation: customer clicks "Paid" → Deal status `paid_out`, record paid_at
- Auto-accept timeout: N days (configurable, default 7) after `submitted` → auto-accept → `paid_out`
- Add admin panel for deal management (list, view, force transitions)
**Reference**: `vicus/app/Models/Work.php`, `vicus/app/Services/DocumentGenerator.php`

### Step 3.5: Model C - Dispute & Audit System
**Goal**: Handle disputes and maintain complete audit trail
**Method**:
- Implement Dispute entity: `deal_id`, `initiator_id`, `reason`, `resolution` (full_refund/partial/release), `arbitrator_id` (admin), `auto_escalate_at`
- DealEvent: every state change + PSP webhook payload stored (raw JSON for dispute resolution)
- Commission calculation: 10% (Free) / 5% (Pro) from payout amount, deducted before executor payout
- Dispute resolution workflow: initiator → evidence → arbitrator decision → execute refund/split/release
- Auto-escalation: if no resolution in N days → admin notified
**Reference**: `vicus/app/Models/Dispute.php`, `vicus/app/Services/DisputeService.php`

### Step 3.6: vicus Tariff Limit Enforcement
**Goal**: Enforce active deals limit per tariff
**Method**:
- Add tariff limit checks on Work/Deal creation
- Free tier: max 2 active deals (status in offered/funded/in_progress/submitted)
- Pro tier: unlimited
- Usage tracking in user dashboard with visual indicator
- Block 3rd deal creation on Free with upgrade CTA
**Reference**: `vicus/app/Services/TariffLimitService.php`

## Phase 4: Integration, Testing & Polish

### Step 4.1: End-to-End Testing
**Goal**: Verify complete flows work
**Method**:
- Test kontrl: tariff upgrade/downgrade with each PSP
- Test vicus: Model C flow (budget → invoice → act → paid)
- Test tariff limits enforcement in both projects
- Test webhook idempotency and error handling
- Load test checkout flows

### Step 4.2: Documentation & Deployment Prep
**Goal**: Production-ready documentation
**Method**:
- Document PSP setup for each gateway
- Create deployment checklists
- Add monitoring/alerting for billing events
- Update README with billing architecture

# 5. TESTING AND VALIDATION

## Success Criteria

### kontrl
- [ ] Tariff pricing updated: Free $0, Starter $19, Professional $49, Business $99 with defined limits
- [ ] All 4 Ukrainian PSP gateways configurable and testable (WayForPay, LiqPay, NovaPay, Fondy)
- [ ] International PSPs (PayPal, Wise, Payoneer) ready for Phase 1.5
- [ ] Tariff limits enforced: workers, objects, photos, storage days, integrations per tier
- [ ] Existing Stripe customers continue working (grandfathered)
- [ ] New orders route through new PSP module with gateway selection
- [ ] Admin can approve/reject orders, webhooks process correctly (idempotent)

### vicus
- [ ] Tariff system seeded: Free (2 active deals, 10% commission), Pro ($25/mo unlimited, 5% commission)
- [ ] Complete billing flow: order → checkout (PSP) → webhook → active
- [ ] Model C working: Budget on brief → Invoice+Act on completion → manual paid
- [ ] Deal/DealEvent/Dispute entities functional with full state machine
- [ ] Tariff limits enforced: max 2 active deals on Free tier
- [ ] Commission calculation: 10% (Free) / 5% (Pro) deducted before executor payout
- [ ] Auto-accept timeout (7 days default) after submitted → paid_out
- [ ] Dispute resolution workflow functional

### Shared (php-foundation)
- [ ] All 7 PSP gateways implement PaymentGateway interface
- [ ] Webhook signature verification for each PSP
- [ ] Idempotent webhook processing (prevent double-charge via client_uuid)
- [ ] Payout to executor working (for Model A/B future)
- [ ] Configuration via env vars, no code changes needed
- [ ] Sandbox/test mode for all gateways
- [ ] Artisan test commands working

## Validation Methods

### Unit Tests
- Gateway interface compliance tests (all 7)
- State machine transition tests (Deal, TariffOrder, Dispute)
- Tariff limit calculation tests (kontrl + vicus)
- Webhook payload parsing tests per PSP
- Commission calculation tests

### Integration Tests
- Full checkout flow per PSP (sandbox mode)
- Webhook simulation with test payloads (success/fail/refund)
- Tariff upgrade/downgrade scenarios (kontrl)
- Tariff limit enforcement at boundaries (Free tier blocks)
- Dispute resolution flows (vicus)
- Auto-accept timeout behavior

### Manual QA Checklist
- [ ] kontrl: Create company, select Starter ($19), pay via WayForPay → tariff activates
- [ ] kontrl: Exceed worker limit → blocked with upgrade prompt
- [ ] kontrl: Existing Stripe customer → continues on Stripe, new order → new PSP
- [ ] vicus: Create user, select Free, create 2 deals → 3rd blocked with upgrade CTA
- [ ] vicus: Brief with budget → Work completed → Invoice+Act generated → manual paid
- [ ] vicus: Dispute raised → admin resolves → correct payout/refund
- [ ] vicus: Work submitted → 7 days no action → auto-accept → paid_out
- [ ] Both: Webhook retry handling, idempotency keys work
- [ ] Both: Sandbox mode testing for all 4 UA PSPs

## Deployment Validation
- [ ] GitHub Actions CI passes for both projects + php-foundation
- [ ] Staging deployment with test PSP credentials (sandbox)
- [ ] Production deployment checklist completed
- [ ] Monitoring alerts configured for billing events (failed webhooks, stuck orders)
- [ ] Rollback plan for PSP module (feature flag per gateway)
