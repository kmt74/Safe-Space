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

async function mockApp(page: Page, moderator: boolean | 'admin' = false) {
  await page.route('**/api/**', async (route) => {
    const path = new URL(route.request().url()).pathname;
    const data =
      path === '/api/auth/me'
        ? { ...author, role: moderator === 'admin' ? 'admin' : moderator ? 'moderator' : 'author' }
        : path === '/api/health'
          ? { ml_mode: 'baseline', llm_provider: 'gemini' }
          : path === '/api/policy'
            ? { version: 1, name: 'Policy', clauses: [] }
            : path === '/api/account/moderation'
              ? { restriction: { banned: false }, actions: [] }
              : path === '/api/moderation/spam-summary'
                ? { open_alerts: 0, pending_appeals: 0 }
                : path === '/api/stats'
                  ? { counts: {} }
                  : [];
    await route.fulfill({ json: data });
  });
}

test('shows the endpoint and HTTP status for a plain-text gateway error', async ({ page }) => {
  await mockApp(page);
  await page.route('**/api/account/moderation', (route) =>
    route.fulfill({ status: 502, contentType: 'text/plain', body: 'An error occurred' }),
  );
  await page.goto('/');
  await expect(page.getByText('API /api/account/moderation trả về HTTP 502.')).toBeVisible();
});

test('account history refreshes when a new moderation decision arrives while Activity stays open', async ({
  page,
}) => {
  await mockApp(page);
  let history = {
    restriction: { banned: false, version: 0 },
    actions: [] as Record<string, unknown>[],
  };
  await page.route('**/api/account/moderation**', (route) => route.fulfill({ json: history }));
  await page.goto('/');
  await page.getByRole('button', { name: 'Hoạt động', exact: true }).click();
  await expect(
    page.getByText('Chưa có quyết định xử lý tài khoản.', { exact: true }),
  ).toBeVisible();
  history = {
    restriction: { banned: false, version: 1 },
    actions: [
      {
        id: 'new-warning',
        action: 'WARN',
        reason: 'Please stop submitting repeated messages.',
        actor: 'Moderator',
        created: Date.now() / 1000,
        overturned: false,
        appeal: null,
      },
    ],
  };
  await page.getByRole('button', { name: 'Hoạt động', exact: true }).click();
  await expect(
    page.getByRole('button', { name: 'Khiếu nại quyết định', exact: true }),
  ).toBeVisible();
});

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
  await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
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
  await page.getByLabel('Lý do quyết định').fill('Reviewed manually without a policy.');
  const decision = page.waitForRequest('**/api/cases/case1/decision');
  await page.getByRole('button', { name: 'Duyệt đăng', exact: true }).click();
  expect((await decision).postDataJSON().reason).toBe('Reviewed manually without a policy.');
});

for (const kind of ['review', 'appeal']) {
  test(`moderation ${kind} decisions enforce preset actions and send detailed reasons`, async ({
    page,
  }) => {
    await mockApp(page, 'admin');
    const reviewCase = {
      id: 'case1',
      comment: oldComment,
      status: 'UNDER_REVIEW',
      kind,
      version: 2,
      priority: 2,
      reason: 'ML flag',
      created: 1,
      brief: null,
      policy_version: 1,
      policy: {
        clauses: [
          { id: 'P02', title: 'Không đe dọa', text: 'Do not threaten others.', labels: ['threat'] },
        ],
      },
      brief_unavailable_reason: 'POLICY_UNAVAILABLE',
    };
    await page.route('**/api/cases?**', (route) => route.fulfill({ json: [reviewCase] }));
    await page.route('**/api/cases/case1/open', (route) => route.fulfill({ json: reviewCase }));
    await page.route('**/api/cases/case1', (route) => route.fulfill({ json: reviewCase }));
    await page.route('**/api/cases/case1/decision', (route) =>
      route.fulfill({ json: { ...reviewCase, status: 'CLOSED' } }),
    );
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto('/');
    const moderation = page.getByRole('navigation', { name: 'Kiểm duyệt', exact: true });
    await expect(moderation.getByRole('button')).toHaveCount(4);
    await expect(moderation.getByRole('heading', { name: 'Kiểm duyệt' })).toBeVisible();
    const library = await page.getByRole('navigation', { name: 'Thư viện' }).boundingBox();
    const group = await moderation.boundingBox();
    expect(group!.y).toBeGreaterThan(library!.y + library!.height);
    await moderation.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
    for (const entry of [
      {
        preset: 'violation:P02',
        note: '',
        action: kind === 'appeal' ? 'Giữ quyết định ẩn' : 'Ẩn nội dung',
        value: kind === 'appeal' ? 'UPHELD' : 'HIDE',
      },
      {
        preset: 'no_violation',
        note: 'Đã kiểm tra ngữ cảnh.',
        action: kind === 'appeal' ? 'Chấp nhận khiếu nại' : 'Duyệt đăng',
        value: kind === 'appeal' ? 'OVERTURNED' : 'APPROVE',
      },
      {
        preset: 'more_context',
        note: '',
        action: 'Yêu cầu xem xét thêm',
        value: 'REQUEST_MORE_REVIEW',
      },
      {
        preset: '',
        note: 'Cần kiểm tra thêm thông tin từ tác giả.',
        action: 'Yêu cầu xem xét thêm',
        value: 'REQUEST_MORE_REVIEW',
      },
    ]) {
      await page.getByRole('button', { name: 'Mở case', exact: true }).click();
      const preset = page.getByLabel('Lý do có sẵn');
      const note = page.getByLabel('Lý do quyết định');
      await expect(preset).toHaveValue('');
      await expect(note).toHaveValue('');
      await expect(page.getByRole('button', { name: entry.action, exact: true })).toBeDisabled();
      await preset.selectOption(entry.preset);
      const draft = [await note.inputValue(), entry.note].filter(Boolean).join('\n\n');
      await note.fill(draft);
      const buttons = page.locator('.threads-decision-btn-row button');
      if (entry.preset) {
        for (const button of await buttons.all()) {
          if (
            (await button.getAttribute('aria-label')) === entry.action ||
            (await button.innerText()) === entry.action
          ) {
            await expect(button).toBeEnabled();
          } else {
            await expect(button).toBeDisabled();
          }
        }
        // Removing a template's text must not allow sending an empty reason.
        await note.fill('');
        await expect(page.locator('.threads-decision-btn-row button:enabled')).toHaveCount(0);
        await note.fill(draft);
      } else {
        await expect(page.locator('.threads-decision-btn-row button:enabled')).toHaveCount(3);
      }
      const preview = await note.inputValue();
      if (entry.preset) {
        expect(preview.length).toBeGreaterThan(300);
        expect(preview).toContain(oldComment.text);
        expect(preview).toContain('phiên bản 1');
      }
      if (entry.preset === 'violation:P02') {
        expect(preview).toContain('Do not threaten others.');
        expect(preview).toContain('đe dọa gây tổn hại');
      }
      if (entry.note) expect(preview).toContain(entry.note);
      // Editing the actual message must keep the action restriction and be sent verbatim.
      const edited = `Đã đối chiếu ngữ cảnh cụ thể của bình luận.\n\n${preview}`;
      await note.fill(edited);
      await expect(page.locator('.threads-decision-btn-row button:enabled')).toHaveCount(
        entry.preset ? 1 : 3,
      );
      if (entry.preset === 'violation:P02' && kind === 'review') {
        await page.screenshot({
          path: '../logs/moderation-desktop.png',
          fullPage: true,
          animations: 'disabled',
        });
        await page.setViewportSize({ width: 390, height: 844 });
        await expect(preset).toBeVisible();
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth > innerWidth),
        ).toBeFalsy();
        await page.screenshot({
          path: '../logs/moderation-mobile.png',
          fullPage: true,
          animations: 'disabled',
        });
        await page.setViewportSize({ width: 1440, height: 1000 });
      }
      const decision = page.waitForRequest('**/api/cases/case1/decision');
      await page.getByRole('button', { name: entry.action, exact: true }).click();
      expect((await decision).postDataJSON()).toEqual({
        action: entry.value,
        reason: edited,
        expected_version: 2,
      });
      await expect(page.getByRole('status')).toContainText('Đã lưu quyết định');
    }
  });
}

test('queue search sits above filters and time sorting preserves filters and resets pagination', async ({
  page,
}) => {
  await mockApp(page, true);
  await page.route('**/api/cases?**', (route) =>
    route.fulfill({
      json: Array.from({ length: 50 }, (_, i) => ({
        id: `case-${i}`,
        comment: { ...oldComment, text: `Queue comment ${i}` },
        status: 'OPEN',
        kind: 'review',
        priority: 2,
        created: i,
      })),
    }),
  );
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  const search = page.getByLabel('Tìm case');
  const time = page.getByLabel('Sắp xếp theo thời gian');
  const searchBox = await search.boundingBox();
  const timeBox = await time.boundingBox();
  expect(searchBox!.y).toBeLessThan(timeBox!.y);
  const heading = await page.getByRole('heading', { name: 'Hàng đợi kiểm duyệt' }).boundingBox();
  expect(searchBox!.x).toBeGreaterThan(heading!.x);
  await page.getByLabel('Lọc ưu tiên').selectOption('2');
  await search.fill('Queue');
  await expect(page.getByRole('button', { name: 'Trang sau', exact: true })).toBeEnabled();
  const next = page.waitForRequest(
    (req) =>
      req.url().includes('/api/cases?') && new URL(req.url()).searchParams.get('offset') === '50',
  );
  await page.getByRole('button', { name: 'Trang sau', exact: true }).click();
  await next;
  for (const sort of ['newest', 'oldest', 'priority']) {
    const request = page.waitForRequest(
      (req) =>
        req.url().includes('/api/cases?') && new URL(req.url()).searchParams.get('sort') === sort,
    );
    await time.selectOption(sort);
    const params = new URL((await request).url()).searchParams;
    expect(params.get('offset')).toBe('0');
    expect(params.get('q')).toBe('Queue');
    expect(params.get('priority')).toBe('2');
  }
  await page.locator('.threads-queue-header').scrollIntoViewIfNeeded();
  await page.screenshot({ path: '../logs/queue-desktop.png', animations: 'disabled' });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
  await expect(search).toBeVisible();
  await expect(time).toBeVisible();
  await page.locator('.threads-queue-header').scrollIntoViewIfNeeded();
  await page.screenshot({ path: '../logs/queue-mobile.png', animations: 'disabled' });
});
