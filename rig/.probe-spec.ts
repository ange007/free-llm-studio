import { test, expect } from '@playwright/test';
import { signIn } from './helpers/session';

/**
 * A measurement, not a check: three complaints from the owner, answered with numbers instead of opinions.
 *
 *   1. assets sometimes do not load (the language icon, occasionally the CSS) — count the requests that
 *      failed and name them, per page;
 *   2. editing a tariff shows the benefit list in English only — look for the language switcher the
 *      `multi_lang` inputs are supposed to render, and print the fields the form actually has;
 *   3. "other small errors" — collect every console error, with its text.
 *
 * Temporary by design: it is deleted once its findings are in task files. It asserts almost nothing, so a
 * red run here would mean the page did not open at all.
 */
type Failure = { url: string; status: number | string };

async function watch(page, failures: Failure[], errors: string[]) {
    page.on('requestfailed', (request) => {
        failures.push({ url: request.url(), status: request.failure()?.errorText ?? 'failed' });
    });
    page.on('response', (response) => {
        if (response.status() >= 400) failures.push({ url: response.url(), status: response.status() });
    });
    page.on('console', (message) => {
        if (message.type() === 'error') errors.push(message.text().slice(0, 200));
    });
    page.on('pageerror', (error) => errors.push('pageerror: ' + String(error).slice(0, 200)));
}

function report(name: string, failures: Failure[], errors: string[]) {
    console.log(`\n=== ${name}`);
    console.log(`   failed requests: ${failures.length}`);
    for (const item of failures.slice(0, 12)) console.log(`     ${item.status}  ${item.url}`);
    console.log(`   console errors: ${errors.length}`);
    for (const text of errors.slice(0, 8)) console.log(`     ${text}`);
}

test.describe('owner report: assets, tariff form, console', () => {
    test('public pages: what fails to load', async ({ page }) => {
        for (const path of ['/', '/uk', '/en/pricing', '/uk/pricing']) {
            const failures: Failure[] = [];
            const errors: string[] = [];
            await watch(page, failures, errors);
            const response = await page.goto(path, { waitUntil: 'networkidle' }).catch(() => null);
            await page.waitForTimeout(1200);
            report(`${path} (http ${response?.status() ?? '—'})`, failures, errors);
        }
    });

    test('admin tariffs: the edit form and its languages', async ({ page, request }) => {
        const failures: Failure[] = [];
        const errors: string[] = [];
        await watch(page, failures, errors);

        await signIn(page, request, 'admin');
        await page.goto('/admin/tariffs', { waitUntil: 'networkidle' });
        // The shell arrives first; wait for the table the page is about rather than for a fixed number.
        await page.locator('table tbody tr, .universal-table').first().waitFor({ timeout: 30000 }).catch(() => null);
        await page.waitForTimeout(1500);

        // What the page actually is, and what the API says — a table with no rows can mean an empty
        // list, a wrong route or a refused request, and those need different fixes.
        const api = await page.evaluate(async () => {
            // The API is Bearer-authenticated: a bare fetch answers 401 for everyone, signed in or not.
            const stored = JSON.parse(localStorage.getItem('user') || '{}');
            const token = stored?.auth?.token || stored?.token || '';
            const r = await fetch('/api/admin/tariffs?perPage=5', { headers: { Accept: 'application/json', Authorization: 'Bearer ' + token } });
            const text = await r.text();
            return { status: r.status, head: text.slice(0, 160) };
        });
        console.log('   api /api/admin/tariffs ->', api.status, api.head);
        const bodyText = (await page.locator('body').innerText().catch(() => '')).replace(/s+/g, ' ').slice(0, 220);
        console.log('   page text:', bodyText);
        const rows = await page.locator('table tbody tr').count();
        console.log(`\n=== /admin/tariffs — rows: ${rows}`);

        const edit = page.locator('table tbody tr').first().locator('button, a').filter({ hasText: /edit|редаг/i }).first();
        if (await edit.count()) {
            await edit.click({ timeout: 15000 }).catch(() => null);
        } else {
            await page.locator('table tbody tr').first().click().catch(() => null);
        }
        await page.waitForTimeout(2000);

        // What the form offers: field labels, and any control that looks like a language switcher.
        const labels = await page.locator('.modal label, .modal .form-label, form label').allInnerTexts().catch(() => []);
        const langButtons = await page
            .locator('.modal button, .modal .nav-link, .modal [role="tab"]')
            .filter({ hasText: /^(en|uk|ua|ру|укр|англ)$/i })
            .allInnerTexts()
            .catch(() => []);
        const anyLangClass = await page.locator('.modal [class*="lang"], .modal [class*="locale"]').count().catch(() => 0);

        console.log(`   fields (${labels.length}): ${labels.slice(0, 25).join(' | ')}`);
        console.log(`   language buttons: ${JSON.stringify(langButtons)}`);
        console.log(`   elements with a lang/locale class: ${anyLangClass}`);
        report('/admin/tariffs', failures, errors);
        expect(rows).toBeGreaterThan(0);
    });
});
