---
name: browser-testing
description: How to explore a web app and write Playwright browser tests (functional and regression), with fictitious users and without touching the user's browser. Use before writing or running browser tests.
---

# Browser tests with Playwright

## Limits

- Never the user's browser or profile: no CDP attach, extensions or real profile folders.
- Never real cookies, sessions, credentials or accounts. Never production.
- Publish no traces, reports or screenshots.

## Before anything

Web projects only. If `@playwright/test` is missing, ask permission in each project. Then: `npm install -D @playwright/test` and `npx playwright install chromium`.

## Servers and data

- Tests that create their own data and assert nothing global (totals, counts, empty lists) can share one server: `webServer`.
- Otherwise start one server per worker, never one per test: its own port (base + `parallelIndex`) and its own data, restored before each test. Run the server itself, not through `npm`, so that stopping it leaves nothing behind.
- State in memory needs the app's reset or a restart.
- If the app cannot change port or data location, use `webServer` (`workers: 1` if tests assert global state) and report it.

```js
// e2e/fixtures.js. Adapt the commands and variables to the project.
const { spawn, execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const base = require('@playwright/test');
const cwd = path.join(__dirname, '..');

exports.expect = base.expect;
exports.test = base.test.extend({
  server: [async ({}, use, info) => {
    const port = 3000 + info.parallelIndex;
    const url = `http://localhost:${port}`;
    const data = path.join(cwd, `e2e/.data/${port}.json`);
    const env = { ...process.env, PORT: String(port), DATA_FILE: data };
    fs.mkdirSync(path.dirname(data), { recursive: true });
    const up = () => fetch(url).then(() => true, () => false);
    if (await up()) throw new Error(`port ${port} is in use`);
    execFileSync('npm', ['run', 'seed'], { cwd, env });
    const seeded = fs.readFileSync(data);
    const child = spawn('node', ['server.js'], { cwd, env, stdio: 'ignore' });
    try {
      await base.expect.poll(up).toBe(true);
      await use({ url, reset: () => fs.writeFileSync(data, seeded) });
    } finally {
      if (child.exitCode === null && child.signalCode === null) {
        const exited = new Promise((done) => child.once('exit', done));
        child.kill();
        await exited;
      }
    }
  }, { scope: 'worker' }],
  clean: [async ({ server }, use) => { server.reset(); await use(); }, { auto: true }],
  baseURL: async ({ server }, use) => use(server.url),
});
```

## Configuration

`playwright.config.*` with:

```js
testDir: './e2e', outputDir: './e2e/.results', retries: 0,
fullyParallel: true,
workers: process.env.CI ? 2 : Math.max(1, Math.min(4, Math.floor(require('node:os').cpus().length / 2))),
timeout: 20_000,
use: { actionTimeout: 5_000, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
```

With a shared server, add `use.baseURL` and `webServer: { command, url, reuseExistingServer: false }`. Raise a timeout only if the app is slow by design, never to get green.

Local or test data only. Add `e2e/.gitignore` with `.auth/`, `.data/`, `.logs/`, `.results/`, `.screens/` and `.report/` (the HTML report, if used).

## Screenshots for design review

Only with an approved mockup: from the browser tests, save each of its screens and states that the current slice covers at 375 and 1280 px, with fictitious data. Before a run that will be compared, remove the old ones (`rm -f e2e/.screens/*.png`).

```js
for (const width of [375, 1280]) {
  await page.setViewportSize({ width, height: 800 });
  await page.screenshot({ path: `e2e/.screens/<screen>-<state>-${width}.png`, fullPage: true });
}
```

## Explore

Do not guess selectors. From a temporary `e2e/explore.spec.js` that uses the tests' own server, log `await page.locator('body').ariaSnapshot()`; run it and delete it. No scripts outside the project.

## What deserves a browser test

Main journeys, fixed bugs (a regression test naming each) and what only the browser shows (wiring, visibility, focus). Rules and combinations of input go to faster tests: API tests take `request`, never `page`, so no browser opens.

## Writing tests

- Locate by role and label (`getByRole`, `getByLabel`, `getByText`). A missing label is worth reporting.
- Web-first assertions (`toBeVisible`, `toHaveText`) wait by themselves. No `waitForTimeout`, `networkidle` or fixed sleeps.
- Each test creates its own data and passes alone, in any order and in parallel.

## Fictitious users

- By role (customer, admin), with invented `@example.com` data, from the project's seed or API; if there is none, report it.
- Log in with `page.request` or `request` against the login API, not through the form.
- With a shared server, a setup project may create the users, its `teardown` remove them, and sessions be saved with `storageState` to `e2e/.auth/<role>.json`. Never a real person's session.
- Credentials a test environment requires come from environment variables or GitHub secrets: never in code, output or reports.
- Payments, email and third-party login: simulated or test mode.

## Running

- One test: `npx playwright test <file> -g "<name>"`. Failures again: `--last-failed`.
- Complete suite: `mkdir -p e2e/.logs && npx playwright test --reporter=line > e2e/.logs/suite.log 2>&1`, then read the log.
- Stability: `npx playwright test <files> -g "<names>" --repeat-each=3`.

## Failures and flakiness

Read the log, and the trace if needed:

- The application is wrong: a bug. Keep the test and report expected and observed.
- The test misreads the criteria: fix it and say so.
- It passes and fails without changes: find the cause (shared data, timing, order); fix it or report it.

Never skip, weaken or retry to get green.

## CI

Browser tests also run in GitHub Actions: if no workflow runs them, add one. A test workflow in `.github/workflows/`, with actions pinned by SHA (check for newer releases):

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

Uploading traces (`actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2`) can expose sessions: only if the user asks.
