import { test, expect, Page } from '@playwright/test';

test('queue keeps its controls and table headings fixed while only rows scroll', async ({
  page,
}, testInfo) => {
  await mockApp(page, true);
  await page.route('**/api/cases?**', (route) =>
    route.fulfill({
      json: Array.from({ length: 50 }, (_, index) => ({
        id: `fixed-${index}`,
        status: 'OPEN',
        kind: 'review',
        reason: 'Human review',
        priority: 2,
        created: 100 + index,
        comment: { ...oldComment, text: `Queue row ${index}` },
      })),
    }),
  );
  await page.goto('/');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  await expect(page.getByText('Queue row 49', { exact: true })).toHaveCount(1);
  const table = page.getByLabel('Danh sách ca kiểm duyệt', { exact: true });
  const refresh = page.getByRole('button', { name: 'Làm mới', exact: true });
  for (const width of [1280, 1920, 950, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await table.evaluate((element) => {
      element.scrollTop = 0;
    });
    const before = await refresh.boundingBox();
    const heading = await page
      .getByRole('columnheader', { name: 'Ưu tiên', exact: true })
      .boundingBox();
    await table.evaluate((element) => {
      element.scrollTop = 600;
    });
    expect(await table.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
    await expect(refresh).toBeInViewport();
    expect((await refresh.boundingBox())!.y).toBeCloseTo(before!.y, 0);
    expect(
      (await page.getByRole('columnheader', { name: 'Ưu tiên', exact: true }).boundingBox())!.y,
    ).toBeCloseTo(heading!.y, 0);
    const first = await page.getByRole('button', { name: 'Đang chờ', exact: true }).boundingBox();
    expect(Math.abs(before!.y + before!.height / 2 - first!.y - first!.height / 2)).toBeLessThan(3);
    expect(
      await page
        .locator('.threads-queue-toolbar')
        .evaluate((element) => element.scrollWidth > element.clientWidth),
    ).toBe(false);
    await page.screenshot({ path: testInfo.outputPath(`queue-fixed-${width}.png`) });
  }
});

test('only one post options menu opens and outside click or Escape closes it', async ({ page }) => {
  await mockApp(page, true);
  await page.route('**/api/comments', (route) =>
    route.fulfill({
      json: [1, 2].map((id) => ({
        ...oldComment,
        id: `menu-${id}`,
        author_id: 'another-user',
        status: 'PUBLISHED',
        text: `Menu post ${id}`,
      })),
    }),
  );
  await page.goto('/');
  const first = page.locator('[data-post-id="menu-1"]');
  const second = page.locator('[data-post-id="menu-2"]');
  await first.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await expect(first.getByRole('button', { name: 'Ẩn nội dung', exact: true })).toBeVisible();
  await second.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await expect(page.locator('.threads-dropdown-box')).toHaveCount(1);
  await expect(first.getByRole('button', { name: 'Tùy chọn', exact: true })).toHaveAttribute(
    'aria-expanded',
    'false',
  );
  await page.keyboard.press('Escape');
  await expect(page.locator('.threads-dropdown-box')).toHaveCount(0);
  await second.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await page.locator('.threads-feed-header').click({ position: { x: 150, y: 10 } });
  await expect(page.locator('.threads-dropdown-box')).toHaveCount(0);
});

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

test('queue keeps the latest search when an older response arrives last', async ({ page }) => {
  await mockApp(page, true);
  let releaseOld!: () => void;
  let oldStarted!: () => void;
  const oldGate = new Promise<void>((resolve) => {
    releaseOld = resolve;
  });
  const oldRequest = new Promise<void>((resolve) => {
    oldStarted = resolve;
  });
  await page.route('**/api/cases?**', async (route) => {
    const query = new URL(route.request().url()).searchParams.get('q');
    if (query === 'older') {
      oldStarted();
      await oldGate;
    }
    await route.fulfill({
      json: query
        ? [
            {
              id: 'case-' + query,
              comment: { ...oldComment, text: 'Search result ' + query },
              status: 'OPEN',
              kind: 'review',
              priority: 2,
              created: 1,
            },
          ]
        : [],
    });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  const search = page.getByLabel('Tìm case');
  await search.fill('older');
  await oldRequest;
  await search.fill('newer');
  await expect(page.getByText('Search result newer', { exact: true })).toBeVisible();
  const oldResponse = page
    .waitForResponse((response) => new URL(response.url()).searchParams.get('q') === 'older')
    .catch(() => null);
  releaseOld();
  // Allow the deliberately delayed response to finish, including ignored/aborted requests.
  await Promise.race([oldResponse, page.waitForTimeout(400)]);
  await expect(search).toHaveValue('newer');
  await expect(page.getByText('Search result newer', { exact: true })).toBeVisible();
  await expect(page.getByText('Search result older', { exact: true })).toHaveCount(0);
});

test('switching back to the feed fetches it once without loading inactive collections', async ({
  page,
}) => {
  await mockApp(page, true);
  await page.goto('/');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  await expect(page.getByLabel('Tìm case')).toBeVisible();
  await page.waitForTimeout(450);
  const paths: string[] = [];
  page.on('request', (request) => paths.push(new URL(request.url()).pathname));
  await page.getByRole('button', { name: 'Dành cho bạn', exact: true }).click();
  await expect
    .poll(() => paths.filter((path) => path === '/api/comments').length)
    .toBeGreaterThan(0);
  await page.waitForTimeout(450);
  expect(paths.filter((path) => path === '/api/comments')).toHaveLength(1);
  expect(
    paths.filter((path) =>
      [
        '/api/cases',
        '/api/comments/mine',
        '/api/comments/saved',
        '/api/comments/favorites',
        '/api/comments/reposts',
      ].includes(path),
    ),
  ).toHaveLength(0);
});

test('compose dialog traps keyboard focus, closes with Escape and returns to its opener', async ({
  page,
}) => {
  await mockApp(page);
  await page.goto('/');
  const opener = page.locator('.threads-nav-compose-trigger');
  await opener.click();
  const dialog = page.getByRole('dialog', { name: 'Bài viết mới', exact: true });
  await expect(dialog.getByLabel('Bình luận mới')).toBeFocused();
  await dialog.getByLabel('Bình luận mới').fill('A thoughtful contribution.');
  await dialog.getByRole('button', { name: 'Đăng', exact: true }).focus();
  await page.keyboard.press('Tab');
  expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBeTruthy();
  await dialog.getByRole('button', { name: 'Hủy', exact: true }).focus();
  await page.keyboard.press('Shift+Tab');
  expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBeTruthy();
  await dialog.focus();
  await page.keyboard.press('Shift+Tab');
  expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBeTruthy();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();
});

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
  await page
    .getByRole('navigation', { name: 'Kiểm duyệt', exact: true })
    .getByRole('button', { name: 'Kiểm duyệt', exact: true })
    .click();
  await page.getByRole('cell', { name: /ML flag/ }).click();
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

for (const error of ['LLM_INPUT_BLOCKED', 'LLM_OUTPUT_REJECTED']) {
  test(`safety-blocked brief ${error} keeps manual decisions available`, async ({ page }) => {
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
      policy: { version: 1, name: 'Policy', clauses: [] },
      brief: { id: 'safe-job', status: 'FAILED', error, result: null },
    };
    await page.route('**/api/cases?**', (route) => route.fulfill({ json: [reviewCase] }));
    await page.route('**/api/cases/case1/open', (route) => route.fulfill({ json: reviewCase }));
    await page.route('**/api/cases/case1', (route) => route.fulfill({ json: reviewCase }));
    await page.goto('/');
    await page.getByRole('button', { name: /^Kiểm duyệt/ }).click();
    await page.getByRole('button', { name: 'Mở case', exact: true }).click();
    const message =
      error === 'LLM_INPUT_BLOCKED'
        ? 'Context không đáp ứng kiểm tra an toàn để gửi AI.'
        : 'Brief không vượt qua kiểm tra an toàn hoặc căn cứ.';
    await expect(page.getByText(message, { exact: false })).toBeVisible();
    await page.getByLabel('Lý do quyết định').fill('Reviewed the original content manually.');
    const decision = page.waitForRequest('**/api/cases/case1/decision');
    await page.getByRole('button', { name: 'Duyệt đăng', exact: true }).click();
    expect((await decision).postDataJSON()).toMatchObject({
      action: 'APPROVE',
      expected_version: 2,
    });
  });
}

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
    await expect(moderation.getByRole('button')).toHaveCount(5);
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

test('feed and search reach results after the first 50 and a new query resets the search page', async ({
  page,
}) => {
  await mockApp(page);
  await page.route('**/api/comments?**', async (route) => {
    const params = new URL(route.request().url()).searchParams;
    const offset = Number(params.get('offset') || 0);
    const kind = params.has('q') ? 'Search' : 'Feed';
    await route.fulfill({
      json: Array.from({ length: offset ? 1 : 50 }, (_, i) => ({
        ...oldComment,
        id: kind + (offset + i),
        feed_key: kind + (offset + i),
        status: 'PUBLISHED',
        text: `${kind} item ${offset + i}`,
      })),
    });
  });
  await page.route('**/api/comments', (route) =>
    route.fulfill({
      json: Array.from({ length: 50 }, (_, i) => ({
        ...oldComment,
        id: 'Feed' + i,
        feed_key: 'Feed' + i,
        status: 'PUBLISHED',
        text: `Feed item ${i}`,
      })),
    }),
  );
  await page.goto('/');
  await expect(page.getByText('Feed item 49', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Trang sau', exact: true }).click();
  await expect(page.getByText('Feed item 50', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Tìm kiếm', exact: true }).click();
  await page.getByLabel('Tìm kiếm bài viết').fill('release');
  await expect(page.getByText('Search item 49', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Trang sau', exact: true }).click();
  await expect(page.getByText('Search item 50', { exact: true })).toBeVisible();
  await page.getByLabel('Tìm kiếm bài viết').fill('another release');
  await expect(page.getByText('Search item 0', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Trang trước', exact: true })).toBeDisabled();
});

test('a delayed private collection cannot appear after logout and another account logs in', async ({
  page,
}) => {
  await mockApp(page);
  let secondUser = false;
  let started!: () => void;
  let release!: () => void;
  const firstRequest = new Promise<void>((resolve) => {
    started = resolve;
  });
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/api/auth/logout', (route) => route.fulfill({ json: { ok: true } }));
  await page.route('**/api/auth/login', (route) => {
    secondUser = true;
    return route.fulfill({ json: { ...author, id: 'author-2', name: 'Second Author' } });
  });
  await page.route('**/api/comments/mine?**', async (route) => {
    const wasSecond = secondUser;
    if (!wasSecond) {
      started();
      await gate;
    }
    await route.fulfill({
      json: [
        {
          ...oldComment,
          id: wasSecond ? 'private-2' : 'private-1',
          author_id: wasSecond ? 'author-2' : author.id,
          text: wasSecond ? 'Second private collection' : 'First private collection',
        },
      ],
    });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
  await firstRequest;
  await page.getByRole('button', { name: 'Đăng xuất', exact: true }).click();
  await page.getByLabel('Email', { exact: true }).fill('second@example.test');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('SecondPassword42!');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await expect(page.getByText('Second private collection', { exact: true })).toBeVisible();
  release();
  await page.waitForTimeout(400);
  await expect(page.getByText('First private collection', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Second private collection', { exact: true })).toBeVisible();
});
