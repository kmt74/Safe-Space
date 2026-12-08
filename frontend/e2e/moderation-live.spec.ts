import { test, expect } from '@playwright/test';
import { writeFile } from 'node:fs/promises';

test.skip(
  process.env.DEMO_LIVE_E2E !== '1',
  'Run scripts/test_vercel_demo.py --spec moderation-live',
);

test('live moderator hides and bans from a published thread without an ML alert', async ({
  browser,
}, testInfo) => {
  test.setTimeout(180000);
  const authorContext = await browser.newContext({ baseURL: process.env.TEST_BASE_URL });
  const adminContext = await browser.newContext({ baseURL: process.env.TEST_BASE_URL });
  const author = await authorContext.newPage();
  const admin = await adminContext.newPage();
  const marker = `direct-live-${Date.now()}`;
  const ids: string[] = [];
  let userId = '';
  const evidence: Record<string, unknown> = { marker, checks: [] };
  const checks = evidence.checks as string[];
  try {
    const created = await author.request.post('/api/auth/register', {
      data: {
        email: marker + '@example.test',
        name: 'Direct Demo',
        password: process.env.DEMO_LIVE_AUTHOR_PASSWORD,
      },
    });
    expect(created.status()).toBe(201);
    userId = (await created.json()).id;
    const signedIn = await admin.request.post('/api/auth/login', {
      data: {
        email: process.env.DEMO_LIVE_ADMIN_EMAIL,
        password: process.env.DEMO_LIVE_ADMIN_PASSWORD,
      },
    });
    expect(signedIn.status()).toBe(200);
    async function submit(text: string, parent_id?: string) {
      const result = await author.request.post('/api/comments', {
        headers: { 'Idempotency-Key': marker + '-' + ids.length },
        data: { text, parent_id },
      });
      expect(result.status()).toBe(201);
      const item = await result.json();
      ids.push(item.id);
      expect(item.status).toBe('PUBLISHED');
      expect(item.case_id).toBeNull();
      expect(item.prediction.fallback_used).toBe(false);
      return item;
    }
    const root = await submit(
      `Thank you for the thoughtful explanation and helpful ideas. ${marker}`,
    );
    const reply = await submit(
      `I appreciate your kind and thoughtful contribution. ${marker}`,
      root.id,
    );
    const profile = await (await admin.request.get('/api/moderation/users/' + userId)).json();
    expect(profile.active_alert_id).toBeNull();
    await admin.goto('/?post=' + root.id);
    const conversation = admin.getByRole('dialog', { name: 'Chi tiết bài viết', exact: true });
    const card = conversation.locator(`[data-post-id="${reply.id}"]`);
    await card.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
    await card.getByRole('button', { name: 'Ẩn nội dung', exact: true }).click();
    const hide = admin.getByRole('dialog', { name: 'Ẩn nội dung', exact: true });
    const preset = hide.getByLabel('Mẫu lý do ẩn', { exact: true });
    await expect(preset.locator('option')).not.toHaveCount(1);
    await preset.selectOption({ index: 1 });
    const reason = hide.getByLabel('Lý do gửi cho người dùng', { exact: true });
    await expect(reason).toHaveValue(/\S/);
    await reason.fill('Synthetic direct human moderation test. ' + marker);
    await admin.screenshot({ path: testInfo.outputPath('direct-hide-live.png') });
    await hide.getByRole('button', { name: 'Xác nhận ẩn', exact: true }).click();
    await expect(hide).toHaveCount(0);
    const detail = await (await admin.request.get('/api/moderation/comments/' + reply.id)).json();
    expect(detail.status).toBe('HIDDEN');
    const currentCase = await (await admin.request.get('/api/cases/' + detail.case_id)).json();
    expect(currentCase.brief).toBeNull();
    expect(currentCase.reason).toBe('MODERATOR_DIRECT');
    checks.push('primary ML published reply; direct HIDE from reply menu creates no LLM brief');
    await author.goto('/');
    await author.getByRole('button', { name: 'Hoạt động', exact: true }).click();
    await expect(
      author.getByText('HIDE: Synthetic direct human moderation test. ' + marker, { exact: true }),
    ).toBeVisible();
    expect(
      (
        await author.request.post('/api/comments/' + reply.id + '/appeal', {
          data: { reason: 'Synthetic appeal: please reconsider this test.' },
        })
      ).status(),
    ).toBe(200);
    checks.push('author notification and appeal remain available');
    await admin.goto('/');
    const rootCard = admin.locator(`[data-post-id="${root.id}"]`);
    await rootCard.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
    await rootCard.getByRole('button', { name: 'Cấm tài khoản', exact: true }).click();
    const account = admin.getByRole('dialog', { name: 'Kiểm duyệt tài khoản', exact: true });
    await expect(account.getByLabel('Hình thức xử lý')).toHaveValue('BAN');
    await account.getByLabel('Mẫu lý do', { exact: true }).selectOption('violation:P01');
    await account
      .getByLabel('Lý do gửi cho người dùng')
      .fill('Synthetic restriction for direct moderator smoke. ' + marker);
    await account.getByRole('checkbox').check();
    await admin.screenshot({ path: testInfo.outputPath('direct-ban-live.png') });
    await account.getByRole('button', { name: 'Lưu quyết định tài khoản', exact: true }).click();
    await expect(account.getByText(/^Đang cấm đăng đến/)).toBeVisible();
    expect(
      (
        await author.request.post('/api/comments', {
          headers: { 'Idempotency-Key': marker + '-blocked' },
          data: { text: 'A friendly contribution while restricted.' },
        })
      ).status(),
    ).toBe(403);
    checks.push('BAN directly from root menu without a spam alert blocks author submission');
  } finally {
    const cleanup: Record<string, unknown>[] = [];
    if (userId) {
      const profile = await admin.request.get('/api/moderation/users/' + userId).catch(() => null);
      if (profile?.ok()) {
        const value = await profile.json();
        if (value.restriction.banned) {
          const lifted = await admin.request.post('/api/moderation/users/' + userId + '/actions', {
            data: {
              action: 'LIFT',
              expected_version: value.restriction.version,
              reason: 'Synthetic test cleanup: lift the temporary restriction.',
            },
          });
          cleanup.push({ action: 'LIFT', status: lifted.status() });
        }
      }
      const mine = await author.request.get('/api/comments/mine').catch(() => null);
      if (mine?.ok())
        for (const item of await mine.json()) {
          if (item.text.includes(marker) && !ids.includes(item.id)) ids.push(item.id);
        }
    }
    for (const id of ids) {
      const response = await author.request.delete('/api/comments/' + id).catch(() => null);
      cleanup.push({ id, status: response?.status() });
    }
    evidence.cleanup = cleanup;
    await writeFile(
      testInfo.outputPath('direct-moderation-live.json'),
      JSON.stringify(evidence, null, 2),
    );
    await adminContext.close();
    await authorContext.close();
    expect(cleanup.every((item) => item.status === 200 || item.status === 201)).toBe(true);
  }
});
