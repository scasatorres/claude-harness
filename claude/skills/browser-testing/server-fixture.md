# One server per worker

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
