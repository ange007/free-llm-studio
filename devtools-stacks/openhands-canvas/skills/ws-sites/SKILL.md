---
name: ws-sites
description: How to open dev sites (over http, not https) and what comes of it in the browser.
triggers:
- http
- сайт
- site
- браузер
- browser
- playwright
- dev-сайт
---

# ws-sites

## Open dev sites over http

`http://vicus.$DEV_DOMAIN`, not `https://`. The reason is measured: TLS is terminated by traefik, and the application
behind it returns asset addresses as `http://…`. On a page opened over https the browser blocks them as mixed
content — styles and scripts do not load, and the page looks dead: 11 errors and 2 `<script>` tags against 491.

If you see "the page is empty", "JS does not work", "nothing renders" — open the same address over http
before looking for anything else; mixed content is the usual cause. The browser does execute JS, that is
measured.


## Analysis of an interface without a live run does not count as analysis

Reading code shows the intention, a page shows the consequence. On 2026-08-28 in vicus this cost the most
expensive defect of the day: from the controllers the tariff-change flow read as working (validation,
checkout, protection against a second order), while on the open page it is dead — zero options in the list of
tariffs, the button disabled, zero requests for tariffs. The cause was three lines taking the user's id from a
storage path the application does not have. In a controller review that is invisible; one page load shows it at once.

So when a task is about a page, a tab, a form or anything visible, open it and read it.

### The browser tools you actually have

There are fourteen of them, and no others: `browser_navigate`, `browser_get_state`, `browser_get_content`,
`browser_click`, `browser_type`, `browser_scroll`, `browser_go_back`, `browser_get_storage`,
`browser_set_storage`, `browser_list_tabs`, `browser_switch_tab`, `browser_close_tab`,
`browser_start_recording`, `browser_stop_recording`.

There is **no** console tool, **no** network tool and **no** way to evaluate JavaScript. Calling
`browser_console_messages`, `browser_network_requests` or `browser_evaluate` returns `Tool not found` and ends
the step — that mistake alone stopped nine runs before this was written. Use these instead:

1. **what is on the page** — `browser_get_state`. It returns the content with every interactive element
   numbered, and takes a screenshot when you ask for one. This is what tells you a list has zero options or a
   button is disabled — read the state, do not assume it from the code.
2. **the text a person sees** — `browser_get_content`, which is the main content as clean markdown. Look for
   raw substitutions (`%s`, `%d`), `undefined`, `NaN`, an empty list where rows were expected, an English
   label on a page opened in another language.
3. **acting on it** — `browser_click` and `browser_type` address the elements by the numbers
   `browser_get_state` printed, so re-read the state after anything that re-renders.

### Console errors and failed requests: through a spec, not the browser tool

When the evidence you need is "how many console errors per load" or "was the request sent at all", write a
throwaway Playwright spec and run it — Playwright has the listeners the browser tools do not:

```ts
// tests/e2e/probe.spec.ts — temporary, delete when the finding is written down
import { test } from '@playwright/test';

test('what the page reports', async ({ page }) => {
  const errors: string[] = [];
  const failed: string[] = [];
  page.on('console', m => m.type() === 'error' && errors.push(m.text()));
  page.on('requestfailed', r => failed.push(r.url()));
  page.on('response', r => r.status() >= 400 && failed.push(r.status() + ' ' + r.url()));
  await page.goto('http://vicus.$DEV_DOMAIN/panel/tariffs');
  await page.waitForTimeout(2000);
  console.log('console errors: ' + errors.length, errors.slice(0, 5));
  console.log('failed requests: ' + failed.length, failed.slice(0, 5));
});
```

Run it with `run_e2e` (`sk-run e2e <app> probe.spec.ts`) and quote the printed counts in the task file. A
number from that run is evidence; "it seems fine" is not. Delete the spec afterwards — it is a probe, not a
test the suite should keep.

Authentication for the panel is done exactly as in `tests/e2e/auth.setup.ts`: log in, then put the same
`user` record into local storage. From the browser tools that is `browser_navigate` to the panel origin,
`browser_set_storage` with the `{data, auth, ability}` record, and only then `browser_navigate` to
`/panel/...`; from a spec it is the `POST /api/auth/login` + `localStorage.setItem('user', …)` the setup file
already does.

A finding from a live run is stronger than a finding from code: it has measurable consequences. A finding from
code without a run is a hypothesis, and it goes into the task as a hypothesis, not as a defect.

<!-- trigger check -->

