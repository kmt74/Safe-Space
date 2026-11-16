import { test, expect, Page } from '@playwright/test';

const author = {
  id: 'author-1',
  name: 'Browser Author',
  email: 'author@example.local',
  role: 'author',
};
const oldComment = {
  id: 'old-hidden',
  text: 'An older hidden comment',
  status: 'HIDDEN',
  author: author.name,
  author_id: author.id,
  created: 1,
  decisions: [],
  likes_count: 0,
};

async function mockApp(page: Page, moderator = false) {
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    const data =
      path === '/api/auth/me'
        ? { ...author, role: moderator ? 'moderator' : 'author' }
        : path === '/api/health'
          ? { ml_mode: 'baseline', llm_provider: 'gemini' }
          : path === '/api/policy'
            ? { version: 1, name: 'Policy', clauses: [] }
            : path === '/api/stats'
              ? { counts: {} }
              : [];
    await route.fulfill({ json: data });
  });
}

test('retry after a lost submit response reuses the same idempotency key', async ({ page }) => {
  await mockApp(page);
  const keys: string[] = [];
  await page.route('**/api/comments', async (route) => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: [] });
    keys.push(route.request().headers()['idempotency-key']);
    if (keys.length === 1) return route.abort('failed');
    await route.fulfill({
      status: 201,
      json: { id: 'saved-on-first-attempt', status: 'PUBLISHED' },
    });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Có gì mới?' }).click();
  await page.getByLabel('Bình luận mới').fill('Thank you for the thoughtful discussion.');
  const submit = page.getByRole('button', { name: 'Đăng', exact: true }).last();
  await submit.click();
  await expect.poll(() => keys.length).toBe(1);
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect.poll(() => keys.length).toBe(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  await expect(page.getByRole('status')).toContainText('đã được đăng');
});

test('owner can paginate and open an older hidden comment directly from a notification', async ({
  page,
}) => {
  await mockApp(page);
  await page.route('**/api/comments/mine?**', (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset'));
    return route.fulfill({
      json:
        offset === 0
          ? Array.from({ length: 50 }, (_, i) => ({
              ...oldComment,
              id: `new-${i}`,
              status: 'PUBLISHED',
              text: `Recent comment ${i}`,
            }))
          : [oldComment],
    });
  });
  await page.route('**/api/notifications?**', (route) =>
    route.fulfill({
      json: [
        {
          id: 'n1',
          comment_id: oldComment.id,
          message: 'Your older comment was hidden.',
          created: 1,
          read: 0,
        },
      ],
    }),
  );
  await page.route('**/api/comments/old-hidden', (route) => route.fulfill({ json: oldComment }));
  await page.goto('/');
  await page.getByRole('button', { name: 'Bình luận của tôi', exact: true }).click();
  await expect(page.getByText('Recent comment 49', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Trang sau', exact: true }).click();
  await expect(page.getByText(oldComment.text, { exact: true })).toBeVisible();
  await page.locator('.threads-bell-btn').click();
  await page.getByRole('button', { name: 'Xem bình luận', exact: true }).click();
  await expect(page.getByText('Đóng chi tiết từ thông báo')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Khiếu nại', exact: true }).first()).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
});

test('missing policy permits manual review and old briefs remain labelled stale', async ({
  page,
}) => {
  await mockApp(page, true);
  const reviewCase = {
    id: 'case1',
    comment: oldComment,
    status: 'UNDER_REVIEW',
    kind: 'review',
    version: 2,
    priority: 2,
    reason: 'ML flag',
    created: 1,
    brief: null,
    policy: null,
    brief_unavailable_reason: 'POLICY_UNAVAILABLE',
  };
  await page.route('**/api/cases?**', (route) => route.fulfill({ json: [reviewCase] }));
  await page.route('**/api/cases/case1/open', (route) => route.fulfill({ json: reviewCase }));
  await page.route('**/api/cases/case1', (route) => route.fulfill({ json: reviewCase }));
  await page.route('**/api/cases/case1/briefs?**', (route) =>
    route.fulfill({
      json: [
        {
          id: 'old',
          is_current: false,
          status: 'STALE',
          provider: 'gemini',
          model: 'pinned-model',
          prompt_version: 'older-prompt',
          created: 1,
          result: { summary: 'Previous brief summary' },
        },
      ],
    }),
  );
  await page.goto('/');
  await page.getByRole('button', { name: /^Kiểm duyệt/ }).click();
  await page.getByRole('button', { name: 'Mở case', exact: true }).click();
  await expect(page.getByText(/Chưa có policy để tạo brief/)).toBeVisible();
  await expect(page.getByText('Đang tạo brief…')).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'Quyết định của moderator' })).toBeVisible();
  await page.getByText(/Hết hiệu lực · STALE/).click();
  await expect(page.getByText('Previous brief summary', { exact: true })).toBeVisible();
});
