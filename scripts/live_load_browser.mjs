// Real frontend observer for the explicitly requested public 100-user experiment.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "frontend/package.json"));
const { chromium, expect } = require("@playwright/test");
const base = "https://thraeds.vercel.app";
const directory = path.resolve(process.argv[2]);
const seconds = Number(process.argv[3] || 540);
const readOnly = process.env.DEMO_LIVE_READ_ONLY === "1";
if (
    process.env.DEMO_LIVE_LOAD !== "1" ||
    !directory.startsWith(path.join(root, "logs", "evaluation") + path.sep)
) {
    throw new Error(
        "Public browser experiment requires explicit opt-in and local ignored artifacts",
    );
}
const fixture = JSON.parse(
    fs.readFileSync(path.join(directory, "fixtures.json")),
);
if (
    fixture.accounts.length !== 100 ||
    !fixture.marker.startsWith("load-live-")
) {
    throw new Error("Refusing a non-synthetic public fixture");
}
const account = fixture.accounts[99];
const browser = await chromium.launch({ channel: "msedge", headless: true });
const context = await browser.newContext({
    baseURL: base,
    viewport: { width: 1280, height: 844 },
});
await context.addCookies([
    {
        name: "ss_session",
        value: account.token,
        domain: "thraeds.vercel.app",
        path: "/api",
        secure: true,
        httpOnly: true,
        sameSite: "Lax",
    },
]);
const page = await context.newPage();
const errors = [],
    samples = [];
page.on("pageerror", (error) => errors.push(error.message));
const started = Date.now();
const report = path.join(directory, "browser-live.json");
async function saveResponse(response, kind, start) {
    const status = response.status();
    if (status === 201) {
        const item = await response.json();
        fs.appendFileSync(
            path.join(directory, "created.jsonl"),
            JSON.stringify({
                id: item.id,
                author_id: account.id,
                parent_id: item.parent_id,
            }) + "\n",
        );
    }
    samples.push({ time: Date.now(), kind, status, ms: Date.now() - start });
}
try {
    while (Date.now() - started < seconds * 1000) {
        try {
            const cycle = samples.length;
            const feedStart = Date.now();
            await page.goto(base);
            await expect(page.locator("[data-post-id]").first()).toBeVisible({
                timeout: 20000,
            });
            samples.push({
                time: Date.now(),
                kind: "feed",
                status: 200,
                ms: Date.now() - feedStart,
            });
            if (!readOnly) {
                await page.locator(".threads-nav-compose-trigger").click();
                const compose = page.getByRole("dialog", {
                    name: "Bài viết mới",
                    exact: true,
                });
                await compose
                    .getByLabel("Bình luận mới")
                    .fill(
                        `Thank you for sharing these helpful ideas with everyone. Browser synthetic ${fixture.marker} ${cycle}.`,
                    );
                const postStart = Date.now();
                const response = page.waitForResponse(
                    (r) =>
                        r.url().endsWith("/api/comments") &&
                        r.request().method() === "POST",
                );
                await compose
                    .getByRole("button", { name: "Đăng", exact: true })
                    .click();
                await saveResponse(await response, "post", postStart);
                await page.keyboard.press("Escape");
            }
            await page.goto(base + "/?post=" + fixture.roots[0]);
            const conversation = page.getByRole("dialog", {
                name: "Chi tiết bài viết",
                exact: true,
            });
            await expect(conversation.locator("textarea")).toBeVisible({
                timeout: 20000,
            });
            if (!readOnly) {
                await conversation
                    .locator("textarea")
                    .fill(
                        `I appreciate this thoughtful explanation and useful example. Browser reply ${fixture.marker} ${cycle}.`,
                    );
                const replyStart = Date.now();
                const reply = page.waitForResponse(
                    (r) =>
                        r.url().endsWith("/api/comments") &&
                        r.request().method() === "POST",
                );
                await conversation
                    .getByRole("button", { name: "Gửi phản hồi", exact: true })
                    .click();
                await saveResponse(await reply, "reply", replyStart);
            }
            await page.screenshot({
                path: path.join(directory, "browser-live-latest.png"),
            });
            await page.setViewportSize({ width: 390, height: 844 });
            samples.push({
                time: Date.now(),
                kind: "mobile-overflow",
                status: (await page.evaluate(
                    () => document.documentElement.scrollWidth > innerWidth,
                ))
                    ? 500
                    : 200,
            });
            await page.screenshot({
                path: path.join(directory, "browser-live-mobile.png"),
            });
            await page.setViewportSize({ width: 1280, height: 844 });
        } catch (error) {
            samples.push({
                time: Date.now(),
                kind: "observer-error",
                status: 0,
                error: error.message.slice(0, 300),
            });
        }
        fs.writeFileSync(
            report,
            JSON.stringify({ base, readOnly, samples, errors }, null, 2),
        );
        await page.waitForTimeout(60000);
    }
} finally {
    fs.writeFileSync(
        report,
        JSON.stringify({ base, readOnly, samples, errors }, null, 2),
    );
    await browser.close();
}
console.log(JSON.stringify({ samples: samples.length, errors }));
