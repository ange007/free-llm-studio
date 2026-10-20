/**
 * Throwaway probe: does the pie-js core demo actually do the work in a browser?
 *
 * A 200 from the server proves nothing here - the page is a module that imports a 383 KB bundle and drives
 * the document model. So: open it, press the button, and read what the page itself reports. Every claim in
 * the table has to come out of the library, and the exported blob has to start with a PNG signature.
 *
 * Deleted right after the run.
 */
import { test, expect } from '@playwright/test';

const DEMO = 'http://192.168.1.247:8400/examples/';

test.use({ storageState: { cookies: [], origins: [] } });

test('the pie-js core demo loads, runs the pipeline and exports a PNG', async ({ page }) => {
  const errors: string[] = [];
  const failed: string[] = [];
  page.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  page.on('requestfailed', request => failed.push(request.url() + ' ' + request.failure()?.errorText));

  await page.goto(DEMO, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);

  // the module loaded at all: the page prints what it found
  const exportsLine = (await page.locator('#log').innerText()).trim();
  console.log(`[core] ${exportsLine.slice(0, 240)}`);
  expect(exportsLine, 'the bundle did not load').toContain('exports found');
  for (const name of ['Document', 'exportDocument', 'loadSourceImage', 'ToolRegistry', 'builtInTools']) {
    expect(exportsLine, `${name} is not exported`).toContain(name);
  }

  await page.locator('#run').click();
  // the pipeline decodes, edits and encodes a 640x480 image; give it room
  await page.waitForFunction(
    () => document.querySelectorAll('#steps tr').length > 6, null, { timeout: 45000 });
  await page.waitForTimeout(1200);

  const table = await page.locator('#steps tr').evaluateAll(
    rows => rows.slice(1).map(row => Array.from(row.querySelectorAll('td')).map(
      cell => (cell as HTMLElement).innerText.trim()).join(' | ')));
  table.forEach(line => console.log(`[step] ${line}`));

  const joined = table.join('\n');
  expect(joined, 'the loader did not report a size').toMatch(/loadSourceImage \| 640×480/);
  expect(joined, 'the document was not built').toContain('new Document + setSourceImage');
  expect(joined, 'no operation ran').toMatch(/operation: crop/);
  expect(joined, 'the export did not produce a PNG').toContain('PNG signature present');
  expect(joined, 'a step failed').not.toContain('not exported by this build');

  // the after canvas must actually contain pixels, not an empty frame
  const painted = await page.evaluate(() => {
    const canvas = document.getElementById('after') as HTMLCanvasElement;
    const data = canvas.getContext('2d')!.getImageData(0, 0, canvas.width, canvas.height).data;
    let opaque = 0;
    for (let index = 3; index < data.length; index += 4) if (data[index] > 8) opaque++;
    return opaque;
  });
  console.log(`[after] opaque pixels: ${painted}`);
  expect(painted, 'the exported image was not drawn').toBeGreaterThan(5000);

  // undo has to change the operation count and re-export
  await page.locator('#undo').click();
  await page.waitForTimeout(2500);
  const afterUndo = (await page.locator('#steps').innerText());
  console.log(`[undo] ${afterUndo.split('\n').slice(-2).join(' / ')}`);
  expect(afterUndo).toContain('undo');

  console.log(`[demo] console-errors=${errors.length} failed-requests=${failed.length}`);
  if (errors.length) console.log(errors.slice(0, 5).join('\n'));
  if (failed.length) console.log(failed.slice(0, 3).join('\n'));
  expect(errors, errors.join('\n')).toHaveLength(0);
});
