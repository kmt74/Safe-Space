// One real browser alongside HTTP virtual users; credentials stay in ignored fixtures.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(root, 'frontend/package.json'));
const { chromium, expect } = require('@playwright/test');
const directory = path.resolve(process.argv[2]);
const seconds = Number(process.argv[3] || 600);
const meta = JSON.parse(fs.readFileSync(path.join(directory, 'metadata.json')));
if (!meta.project.startsWith('safespace-load-') || meta.base !== 'http://127.0.0.1:19030') {
    throw new Error('Browser refuses a non-isolated target');
}
const fixture = JSON.parse(fs.readFileSync(path.join(directory, 'fixtures.json')));
const account = fixture.accounts.find((item) => item.role === 'moderator');
const browserBase = process.env.LOAD_BROWSER_BASE || meta.base;
const label = process.env.LOAD_BROWSER_LABEL || 'browser';
if (!/^[a-z0-9-]+$/.test(label)) throw new Error('Invalid browser evidence label');
const report = path.join(directory, label + '.json');
if (![meta.base, 'http://127.0.0.1:19031'].includes(browserBase)) {
    throw new Error('Browser frontend must be the isolated origin or its local Vite frontend');
}
const browser = await chromium.launch({ channel: 'msedge', headless: true });
const context = await browser.newContext({
    baseURL: browserBase,
    extraHTTPHeaders: { 'X-Load-Client-IP': '198.19.0.1' },
    viewport: { width: 1280, height: 844 },
});
await context.addCookies([
    {
        name: 'ss_session',
        value: account.token,
        domain: '127.0.0.1',
        path: '/api',
        httpOnly: true,
        secure: false,
        sameSite: 'Lax',
    },
]);
const page = await context.newPage();
const errors = [];
page.on('pageerror', (error) => errors.push(error.message));
const samples = [];
const started = Date.now();
try {
    await page.goto(browserBase);
    while (Date.now() - started < seconds * 1000) {
        const time = Date.now();
        try {
            await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
            await expect(page.getByLabel('Danh sách ca kiểm duyệt', { exact: true })).toBeVisible();
            await expect(
                page.getByRole('button', { name: 'Mở case', exact: true }).first(),
            ).toBeVisible();
            const queueMs = Date.now() - time;
            const feedStart = Date.now();
            await page.getByRole('button', { name: 'Dành cho bạn', exact: true }).click();
            await expect(page.locator('[data-post-id]').first()).toBeVisible();
            samples.push({ time: Date.now(), queueMs, feedMs: Date.now() - feedStart, ok: true });
            if (samples.length % 5 === 1) {
                await page.screenshot({
                    path: path.join(directory, `${label}-${samples.length}.png`),
                });
            }
        } catch (error) {
            samples.push({ time: Date.now(), ok: false, error: error.message.slice(0, 300) });
            await page.screenshot({ path: path.join(directory, `${label}-failure.png`) });
            await page.goto(browserBase);
        }
        fs.writeFileSync(
            report,
            JSON.stringify({ frontend: browserBase, samples, errors }, null, 2),
        );
        await page.waitForTimeout(30000);
    }
} finally {
    fs.writeFileSync(report, JSON.stringify({ frontend: browserBase, samples, errors }, null, 2));
    await browser.close();
}
console.log(
    JSON.stringify({
        cycles: samples.length,
        failures: samples.filter((s) => !s.ok).length,
        errors,
    }),
);
