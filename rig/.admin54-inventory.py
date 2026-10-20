# -*- coding: utf-8 -*-
"""The inventory `vicus-admin-54` was missing, taken by hand.

A room was dispatched for exactly this and finished without writing a line into the task file, so the
measurement is done here instead. What follows is the honest list of what the application already reads,
where it reads it from, and what an operator therefore cannot change without a deploy - plus a proposal of
sections. The proposal is a question for the owner, not a decision: naming the sections of an admin panel is
a product call, and the task file says so.
"""
import io

PATH = "/opt/data/cloud/mega/Domains/vicus/docs/TASKS/vicus-admin-54-settings-are-two-fields.md"

NOTE = """
## The inventory, measured 2026-09-07 (operator)

### What an operator can change today, in the database

| setting | where | note |
|---|---|---|
| application title | `MainSettingsKeyEnum::TITLE`, `SettingsController::getInputs` | translatable |
| maintenance switch | `MainSettingsKeyEnum::MAINTENANCE` | on/off |

Two keys, one tab. That is the whole of it.

### What the product reads from files, i.e. needs a deploy to change

| what | read from | operator would want it |
|---|---|---|
| payment driver | `config/billing.php` -> `env('BILLING_DRIVER', 'manual')` | yes - it decides how every order is settled |
| gateway credentials | `billing.<gateway>.<key>` for nine gateways (stripe, novapay, fondy, wayforpay, liqpay, paypal, wise, payoneer) | yes, per gateway |
| tariff expiry | `billing.tariff_expiry.{enabled,check_time,notify_before_days,grace_days}` | yes - these are business rules, not plumbing |
| sender of every letter | `config/mail.php` -> `MAIL_FROM_ADDRESS`, `MAIL_FROM_NAME` | yes |
| social sign-in | `config/services.php` -> `GITHUB_/FACEBOOK_/LINKEDIN_/GOOGLE_CLIENT_ID` + secrets | yes, and it is what breaks silently |
| application name and address | `config('app.name')` (6 call sites), `config('app.url')` (2) | the name overlaps with the title setting above - one of the two has to win |

Public page content is **not** in this list on purpose: the landing and the blog come from the page builder,
i.e. from the database, and are already editable.

### Proposed sections - the owner picks, this is not a decision

1. **General** - title (already there), maintenance (already there), contact address and phone, social
   links. New keys, no new behaviour.
2. **Billing** - driver, plus the credential fields of the chosen gateway only. Exists in code; the panel
   would expose what `PaymentGatewayManager` already resolves.
3. **Tariff lifecycle** - the four `tariff_expiry` knobs. Exists in code; they are read on every check.
4. **Mail** - from address, from name, reply-to. Exists in code.
5. **Sign-in** - the four OAuth providers, each with its own on/off. Exists in code; today a missing key
   fails at the redirect with no sign of why.
6. **SEO defaults** - meta title/description and an OG image per locale, for pages the builder does not
   define. New behaviour.

Each section is one declaration in `getInputs()` plus keys in the enum: the shared settings engine already
stores and validates them. The work is in deciding the list, and in the two places where a setting has to
replace a config read rather than sit beside it (`app.name` and the mail sender).

### Not done here

Nothing was implemented. Waiting on the owner's choice of sections; when it comes, the acceptance stays what
the task says - each setting with a line saying what it controls, and `sk-run tests vicus` green (baseline
304 passed).
"""

text = io.open(PATH, encoding="utf-8").read()
if "The inventory, measured 2026-09-07" in text:
    print("  already written")
else:
    io.open(PATH, "w", encoding="utf-8", newline="\n").write(text + NOTE)
    print("  inventory and proposal written into %s" % PATH.rsplit("/", 1)[-1])
