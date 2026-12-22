---
name: browser-testing
description: How to explore a web app and write Playwright browser tests (functional and regression), with fictitious users and without touching the user's browser. Use before writing or running browser tests.
---

# Browser tests with Playwright

## Limits

- Never the user's browser or profile: no CDP attach, extensions or real profile folders.
- Never real cookies, sessions, credentials or accounts. Never production.
- Publish nothing: no uploading traces, reports or screenshots from this computer.

## Before anything

Only web projects. Look for `@playwright/test` in `package.json`. If it is missing, stop and ask permission: it is asked in each project. Once granted: `npm install -D @playwright/test` and `npx playwright install chromium`.

## Explore

Do not guess selectors. After writing the configuration below, print the page from a temporary `e2e/explore.spec.js`, run `npx playwright test explore` and delete the file. It gets a clean headless context and `webServer` starts the app. Do not write scripts outside the project.

```js
const { test } = require('@playwright/test');
test('explore', async ({ page }) => {
  await page.goto('/');
  console.log(await page.locator('body').ariaSnapshot());
});
```

Stop any server you started yourself, by its process id.

## What deserves a browser test

Main user journeys and bugs already fixed, including what only the browser shows (wiring, visibility, focus, navigation). Rules, edge cases and combinations of input go to faster tests (unit, API).

## Writing tests

- Locate by role and label (`getByRole`, `getByLabel`, `getByText`), as a user would. A test id only when there is no accessible name; a missing label is worth reporting.
- Use web-first assertions: `await expect(locator).toBeVisible()`, `toHaveText`, `toHaveURL`. They wait by themselves.
- No `waitForTimeout`, no `networkidle`, no fixed sleeps.
- Each test creates its own data with unique names and passes alone, in any order and in parallel.
- Each fixed bug gets a regression test that names it and fails without the fix.

## Fictitious users

- The project defines users by role (for example customer, admin, no permissions) with invented data and `@example.com` addresses.
- A setup project creates them in the local or test database before the tests, and its `teardown` project removes them. Use the project's own seed or API; if there is none, report it.
- To avoid logging in every time, the setup may save each fictitious session with `storageState` to `e2e/.auth/<role>.json`, ignored by Git. Never a real person's session.
- Credentials a test environment requires come from environment variables or GitHub secrets: never in code, output or reports.
- Payments, email and third-party login are simulated or use the provider's test mode. Never automate real accounts.

## Configuration

`playwright.config.*` with `testDir: './e2e'`, `outputDir: './e2e/.results'`, `retries: 0`, and:

```js
use: { baseURL: 'http://localhost:3000', trace: 'retain-on-failure', screenshot: 'only-on-failure' },
webServer: { command: 'npm start', url: 'http://localhost:3000', reuseExistingServer: false },
```

The server must use local or test data only. Add `e2e/.gitignore` with `.auth/`, `.results/` and `.report/` (the HTML report, if used, goes there).

## Failures and flakiness

Read the error and the trace first. Then decide what is wrong:

- The application: it is a bug. Keep the test as it is and report expected and observed.
- The test misreads the acceptance criteria: fix it and say so.
- It passes and fails without changes: find the cause (shared data, timing, order). Fix it, or report it as unstable.

Never skip, weaken, add retries or longer timeouts to get green. Check stability with `npx playwright test --repeat-each=5`.

## CI

A test workflow in `.github/workflows/`, with actions pinned by SHA (check for newer releases):

```yaml
on: [pull_request]
permissions:
  contents: read
jobs:
  e2e:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce # v7.2.0
        with:
          node-version: 24
      - run: npm ci
      - run: npx playwright install --with-deps chromium
      - run: npx playwright test
```

Uploading traces as artifacts (`actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2`) can expose test sessions, above all in public repositories: add it only if the user asks.
