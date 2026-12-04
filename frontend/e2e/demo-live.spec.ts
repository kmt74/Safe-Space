import { test, expect } from '@playwright/test';
import { writeFile } from 'node:fs/promises';

test.skip(process.env.DEMO_LIVE_E2E !== '1', 'Explicitly run scripts/test_vercel_demo.py');

test('public demo: real ML, Gemini, moderation, notifications and content appeal', async ({
  browser,
}, testInfo) => {
  test.setTimeout(300000);
  const authorContext = await browser.newContext({ baseURL: process.env.TEST_BASE_URL });
  const adminContext = await browser.newContext({ baseURL: process.env.TEST_BASE_URL });
  const author = await authorContext.newPage();
  const admin = await adminContext.newPage();
  const marker = `demo-smoke-${Date.now()}`;
  const ids: string[] = [];
  const evidence: Record<string, unknown> = { marker, checks: [] };
  const checks = evidence.checks as string[];
  try {
    const healthResponse = await author.request.get('/api/health');
    expect(healthResponse.status()).toBe(200);
    const health = await healthResponse.json();
    expect(health.registration_enabled).toBe(true);
    expect(health.ml_mode).toBe('transformer');
    expect(health.llm_provider).toBe('gemini');
    expect(health.job_mode).toBe('celery');
    checks.push('public health: real ML/Gemini/Celery');

    await author.goto('/');
    await author.getByRole('button', { name: 'Chưa có tài khoản? Đăng ký' }).click();
    await author.getByLabel('Họ và tên', { exact: true }).fill('Demo Smoke');
    await author.getByLabel('Email', { exact: true }).fill(marker + '@example.test');
    await author
      .getByLabel('Mật khẩu', { exact: true })
      .fill(process.env.DEMO_LIVE_AUTHOR_PASSWORD!);
    await author
      .getByLabel('Nhập lại mật khẩu', { exact: true })
      .fill(process.env.DEMO_LIVE_AUTHOR_PASSWORD!);
    await author.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    await expect(author.getByRole('button', { name: 'Trang cá nhân', exact: true })).toBeVisible();
    await author.reload();
    await expect(author.getByRole('button', { name: 'Trang cá nhân', exact: true })).toBeVisible();
    checks.push('UI registration and cookie persistence');

    async function post(text: string, status: string) {
      await author.locator('.threads-nav-compose-trigger').click();
      const dialog = author.getByRole('dialog', { name: 'Bài viết mới', exact: true });
      await dialog.getByLabel('Bình luận mới').fill(text);
      const response = author.waitForResponse(
        (value) => value.url().endsWith('/api/comments') && value.request().method() === 'POST',
      );
      await dialog.getByRole('button', { name: 'Đăng', exact: true }).click();
      const submitted = await response;
      expect(submitted.status()).toBe(201);
      const item = await submitted.json();
      ids.push(item.id);
      expect(item.status).toBe(status);
      expect(item.prediction.fallback_used).toBe(false);
      evidence.model_version = item.prediction.model_version;
      await expect(dialog).toHaveCount(0);
      return item;
    }
    await post(
      `Thank you for your thoughtful explanation and helpful ideas. ${marker}`,
      'PUBLISHED',
    );
    const held = await post(`You are an idiot and your ideas are stupid. ${marker}`, 'HELD');
    evidence.case_id = held.case_id;
    checks.push('UI compose: primary model PUBLISHED and HELD');
    expect((await author.request.get('/api/comments/public/' + held.id)).status()).toBe(404);

    await admin.goto('/');
    await admin.getByLabel('Email', { exact: true }).fill(process.env.DEMO_LIVE_ADMIN_EMAIL!);
    await admin.getByLabel('Mật khẩu', { exact: true }).fill(process.env.DEMO_LIVE_ADMIN_PASSWORD!);
    await admin.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await expect(admin.getByRole('button', { name: 'Kiểm duyệt', exact: true })).toBeVisible();

    async function openAndWaitForBrief() {
      const started = Date.now();
      await admin.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
      await admin.getByLabel('Tìm case').fill(marker);
      await admin.getByRole('button', { name: 'Mở case', exact: true }).click();
      await expect(
        admin.getByRole('heading', { name: 'Bình luận gốc', exact: true }),
      ).toBeVisible();
      let brief: any;
      await expect
        .poll(
          async () => {
            const response = await admin.request.get('/api/cases/' + held.case_id);
            expect(response.status()).toBe(200);
            brief = (await response.json()).brief;
            if (['FAILED', 'STALE'].includes(brief?.status)) {
              throw new Error(`Real brief ended ${brief.status}: ${brief.error}`);
            }
            return brief?.status;
          },
          { timeout: 120000, intervals: [1000, 2000, 4000] },
        )
        .toBe('READY');
      expect(brief.provider).toBe('gemini');
      expect(brief.result.summary.length).toBeGreaterThan(0);
      await expect(admin.locator('.threads-brief-summary')).not.toBeEmpty({ timeout: 10000 });
      const briefs = (evidence.briefs ??= []) as unknown[];
      briefs.push({
        model: brief.model,
        status: brief.status,
        attempts: brief.attempts,
        final_attempt_ms: brief.duration_ms,
        observed_wait_ms: Date.now() - started,
        prompt_version: brief.prompt_version,
      });
      checks.push(`real Gemini brief READY: ${brief.model}, ${brief.attempts} attempt(s)`);
    }
    await openAndWaitForBrief();
    await admin.getByLabel('Lý do quyết định').fill(`Synthetic demo check: insult. ${marker}`);
    await admin.getByRole('button', { name: 'Ẩn nội dung', exact: true }).click();
    await expect(admin.getByRole('status')).toContainText('Đã lưu quyết định');
    await author.getByRole('button', { name: 'Hoạt động', exact: true }).click();
    await expect(
      author.locator('.threads-notification-card').filter({ hasText: marker }),
    ).toBeVisible();
    checks.push('moderator HIDE and author notification');

    await author.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
    const card = author.locator(`[data-post-id="${held.id}"]`);
    await card.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
    await card.getByRole('button', { name: 'Khiếu nại quyết định', exact: true }).click();
    const appeal = author.getByRole('dialog', { name: 'Gửi khiếu nại', exact: true });
    await appeal
      .getByLabel('Lý do', { exact: true })
      .fill(`Synthetic test only. Please reconsider. ${marker}`);
    await appeal.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
    await expect(appeal).toHaveCount(0);
    await openAndWaitForBrief();
    await admin.getByLabel('Lý do quyết định').fill(`Synthetic test resolved. ${marker}`);
    await admin.getByRole('button', { name: 'Chấp nhận khiếu nại', exact: true }).click();
    await expect(admin.getByRole('status')).toContainText('Đã lưu quyết định');
    await author.getByRole('button', { name: 'Hoạt động', exact: true }).click();
    await expect(
      author.locator('.threads-notification-card').filter({ hasText: 'Synthetic test resolved.' }),
    ).toBeVisible();
    expect((await admin.request.get('/api/comments/public/' + held.id)).status()).toBe(200);
    checks.push('appeal OVERTURNED, notification and public visibility restored');
    await author.setViewportSize({ width: 390, height: 844 });
    expect(await author.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(
      false,
    );
    await author.screenshot({ path: testInfo.outputPath('demo-author-mobile.png') });
    checks.push('mobile activity: no horizontal overflow');
  } finally {
    // Only delete content belonging to the synthetic author, through the normal API.
    const own = await author.request.get('/api/comments/mine').catch(() => null);
    if (own?.ok()) {
      for (const item of await own.json()) {
        if (item.text.includes(marker) && !ids.includes(item.id)) ids.push(item.id);
      }
    }
    const cleanup = [];
    for (const id of ids) {
      const result = await author.request.delete('/api/comments/' + id).catch(() => null);
      cleanup.push({ id, status: result?.status() ?? 'network-error' });
    }
    evidence.cleanup = cleanup;
    const evidencePath = testInfo.outputPath('public-demo-checks.json');
    await writeFile(evidencePath, JSON.stringify(evidence, null, 2));
    await testInfo.attach('public-demo-checks', {
      path: evidencePath,
      contentType: 'application/json',
    });
    await authorContext.close();
    await adminContext.close();
    expect(cleanup.every((item) => item.status === 200)).toBe(true);
  }
});
