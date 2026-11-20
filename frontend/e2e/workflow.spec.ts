import { test, expect } from '@playwright/test';
test('moderator reviews a real saved case, brief loads, and UI adapts to mobile', async ({
  page,
  request,
}) => {
  const id = Date.now();
  const register = await request.post('/api/auth/register', {
    data: {
      name: 'Browser Test',
      email: `browser-${id}@example.local`,
      password: 'BrowserTest42!',
    },
  });
  expect(register.ok()).toBeTruthy();
  const submit = await request.post('/api/comments', {
    data: { text: `You are an idiot. Test case ${id}.` },
    headers: { 'Idempotency-Key': `browser-${id}` },
  });
  expect(submit.ok()).toBeTruthy();
  const comment = await submit.json();
  expect(comment.status).toBe('HELD');
  await page.goto('/');
  await page.getByLabel('Email', { exact: true }).fill('moderator@safespace.local');
  await page
    .getByLabel('Mật khẩu', { exact: true })
    .fill(process.env.DEMO_PASSWORD || 'LocalDemo-ChangeMe42!');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await expect(
    page.getByRole('button', { name: 'Tổng quan kiểm duyệt', exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Tổng quan kiểm duyệt', exact: true }).click();
  await page.screenshot({ path: '../logs/ui-dashboard.png', fullPage: true });
  await page.getByRole('button', { name: /^Kiểm duyệt/ }).click();
  await page.getByLabel('Tìm case').fill(String(id));
  await page.getByRole('button', { name: 'Mở case' }).click();
  await expect(page.getByRole('heading', { name: 'Bình luận gốc' })).toBeVisible();
  await expect(
    page.getByText('Bản minh họa: đọc bình luận gốc và kiểm tra các điểm được gắn cờ.'),
  ).toBeVisible({ timeout: 20000 });
  await page.screenshot({ path: '../logs/ui-review.png', fullPage: true });
  await page
    .getByLabel('Lý do quyết định')
    .fill('Browser test: reviewed P01, hide direct personal insult.');
  await page.getByRole('button', { name: 'Ẩn nội dung', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Đã lưu quyết định');
  await page.getByRole('button', { name: 'Cộng đồng', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: '../logs/ui-mobile.png', fullPage: true });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflow).toBeFalsy();
  const mine = await request.get('/api/comments/mine');
  expect((await mine.json())[0].status).toBe('HIDDEN');
  const appeal = await request.post(`/api/comments/${comment.id}/appeal`, {
    data: { reason: 'This was quoted, please review the decision.' },
  });
  expect(appeal.ok()).toBeTruthy();
});
