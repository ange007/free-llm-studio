/**
 * Throwaway probe for the six faults reported:
 *
 *   1. the providers tab exists on every page;
 *   2. /providers opens (it was answering nothing because one result file was empty);
 *   3. keys: LLM7 present, Cerebras absent - reported, not asserted, because that is a fact about the host;
 *   4. disabled providers are not shown in the services and limits blocks;
 *   5. the subscription is labelled paid-and-off, not free;
 *   6. a denied model shows which provider it belongs to.
 *
 * Deleted right after the run.
 */
import { test, expect } from '@playwright/test';

const BASE = 'http://192.168.1.232:8099';

test.use({ storageState: { cookies: [], origins: [] } });

test('the six reported faults', async ({ page }) => {
  const errors: string[] = [];
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });

  // ---- 1. the tab, everywhere
  for (const path of ['/', '/dash', '/providers', '/settings']) {
    await page.goto(BASE + path, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(600);
    const tabs = await page.locator('nav.topbar a').evaluateAll(
      nodes => nodes.map(node => (node as HTMLAnchorElement).getAttribute('href')));
    console.log(`[tabs] ${path} -> ${tabs.join(' ')}`);
    expect(tabs, `${path} has no providers tab`).toContain('/providers');
    expect(tabs, `${path} has no settings tab`).toContain('/settings');
  }

  // ---- 2. the providers page renders its cards
  await page.goto(BASE + '/providers', { waitUntil: 'networkidle' });
  await page.waitForTimeout(2500);
  const cards = await page.locator('.prov').count();
  const anyError = await page.locator('.err').count();
  console.log(`[providers] cards=${cards} error-boxes=${anyError}`);
  expect(cards).toBeGreaterThan(15);

  // ---- 3. which keys the gateway actually has, as the page sees it
  const keyed = await page.locator('.prov').evaluateAll(nodes => nodes
    .filter(node => node.querySelector('.pill.run'))
    .map(node => (node as HTMLElement).dataset.id));
  console.log(`[keys] providers reported as in use: ${keyed.join(', ')}`);

  // ---- 4, 5, 6 on the dashboard
  await page.goto(BASE + '/dash', { waitUntil: 'networkidle' });
  await page.waitForTimeout(3500);

  const services = (await page.locator('#services').innerText()).replace(/\n+/g, ' | ');
  const serviceRows = await page.locator('#services table tr').count();
  console.log(`[services] rows=${serviceRows} :: ${services.slice(0, 220)}`);
  expect(serviceRows, 'the services block still lists everything').toBeLessThan(12);

  // 5. the subscription must not read as free
  expect(services, 'opencode still reads as a free tier').not.toMatch(/opencode-go[^|]*безкоштов/i);
  expect(services).toMatch(/платний|paid/i);

  const limits = (await page.locator('#limits').innerText()).replace(/\n+/g, ' | ');
  console.log(`[limits] ${limits.slice(0, 200)}`);

  // 6. a denied model names its provider
  const policy = (await page.locator('#policy').innerText()).replace(/\n+/g, ' | ');
  console.log(`[policy] ${policy.slice(0, 260)}`);
  expect(policy, 'no provider shown next to a denied model').toMatch(
    /nim|openrouter-free|google|mistral|groq|llm7/);

  console.log(`[six] console-errors=${errors.length}`);
  if (errors.length) console.log(errors.slice(0, 5).join('\n'));
  expect(errors, errors.join('\n')).toHaveLength(0);
});
