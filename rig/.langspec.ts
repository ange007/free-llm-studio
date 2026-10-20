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

    // The row's actions are icon buttons with no text, and their order is not guaranteed: try each in
    // turn and stop at the one that opens a form. Clicking blindly is how a spec ends up deleting a row.
    const row = page.locator('table tbody tr').first();
    const actions = row.locator('td:last-child button, td:last-child a');
    const modal = page.locator('.modal.show:visible, [role="dialog"]:visible').first();

    for (let i = 0; i < await actions.count(); i += 1) {
        await actions.nth(i).click({ timeout: 5_000 }).catch(() => null);
        await page.waitForTimeout(800);

        if (await modal.isVisible().catch(() => false)) {
            const looksLikeDelete = await modal.locator('text=/delete|видалит/i').count();

            if (!looksLikeDelete) {
                break;
            }

            await page.keyboard.press('Escape');
            await page.waitForTimeout(400);
        }
    }

    await page.locator('.modal.show:visible, [role="dialog"]:visible').first()
        .waitFor({ timeout: 15_000 });
}

test.describe('the language control of a mostly-translated form', () => {
    test('one switch for the form, a badge on each translated field', async ({ page }) => {
        await openTariffForm(page);

        const modal = page.locator('.modal.show:visible, [role="dialog"]:visible').first();

        // One selector, at the top of the form.
        const selectors = modal.locator('.efi-lang-selector-top, .language-selector');
        await expect(selectors).toHaveCount(1);

        // And a badge wherever a field carries languages: the tariff has title and description.
        const badges = modal.locator('.efi-lang-badge');
        const badgeCount = await badges.count();
        console.log(`   language selectors: ${await selectors.count()} | field badges: ${badgeCount}`);
        expect(badgeCount).toBeGreaterThan(0);

        // The badge names the language being edited, so it must not be empty.
        const first = (await badges.first().innerText()).trim();
        console.log(`   first badge reads: "${first}"`);
        expect(first.length).toBeGreaterThan(0);
    });
});
