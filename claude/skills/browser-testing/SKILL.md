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

For one server per worker, first read `~/.claude/skills/browser-testing/server-fixture.md` (the path from your home folder): it has the `e2e/fixtures.js` to adapt.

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

Local or test data only. Add `e2e/.gitignore` with `.auth/`, `.data/`, `.logs/`, `.results/` and `.report/` (the HTML report, if used).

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

Before writing or changing the workflow, read `~/.claude/skills/browser-testing/ci.md`: actions pinned by SHA, read-only permissions and no uploaded traces unless the user asks.
