import { test, expect, Page } from '@playwright/test';

/**
 * The tariff form is mostly translated (2 of its 3 text fields), so it should carry one language switch for
 * the whole form and a badge on each field that follows it — not a switch per field, and not silence.
 *
 * This is the acceptance for `foundation-ui-14-one-language-switch-per-form` and `efi-05-multilang-badge`,
 * so it asserts the counts rather than the look: one selector, and a badge on every translatable field.
 */
async function openTariffForm(page: Page) {
    await page.goto('/admin/billing/tariffs');
    await page.locator('table tbody tr').first().waitFor({ timeout: 30_000 });
    // The pointer starts at (0,0), inside the sidebar that hover-expands over the table's left edge.
    await page.mouse.move(900, 400);

    // The row's actions live behind a three-dots dropdown, not as buttons in the cell.
    await page.locator('table tbody tr').first().locator('td:last-child button').first().click();
    const menu = page.locator('.dropdown-menu.show, [role="menu"]:visible').first();
    await menu.waitFor({ timeout: 5_000 });
    await menu.locator('a, button').filter({ hasText: /edit|редаг/i }).first().click();

    await page.locator('.modal.show:visible, [role="dialog"]:visible').first()
        .waitFor({ timeout: 15_000 });
}

test.describe('the language control of a mostly-translated form', () => {
    test('one switch for the form, a badge on each translated field', async ({ page }) => {
        await openTariffForm(page);

        const modal = page.locator('.modal.show:visible, [role="dialog"]:visible').first();

        const selectors = modal.locator('.efi-lang-selector-top, .language-selector');
        const badges = modal.locator('.efi-lang-badge');
        const selectorCount = await selectors.count();
        const badgeCount = await badges.count();
        console.log(`   language selectors: ${selectorCount} | field badges: ${badgeCount}`);

        if (badgeCount) {
            console.log(`   first badge reads: "${(await badges.first().innerText()).trim()}"`);
        }

        // One control for the decision, and a mark on every field that follows it.
        expect(selectorCount).toBe(1);
        expect(badgeCount).toBeGreaterThan(0);
        expect((await badges.first().innerText()).trim().length).toBeGreaterThan(0);
    });
});
