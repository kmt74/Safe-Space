import { test, expect } from '@playwright/test';

test.beforeEach(async ({ request }) => {
  expect((await request.post('/api/__test__/reset-rate-limits')).status()).toBe(200);
});

test('moderator hides a published reply and bans its author directly without an ML alert', async ({
  page,
}) => {
  test.setTimeout(90000);
  const marker = `direct-${Date.now()}`;
  const email = marker + '@example.test';
  const password = 'DirectModeration42!';
  const registered = await page.request.post('/api/auth/register', {
    data: { email, password, name: 'Direct Browser' },
  });
  expect(registered.status()).toBe(201);
  const author = await registered.json();
  const rootResponse = await page.request.post('/api/comments', {
    headers: { 'Idempotency-Key': marker + '-root' },
    data: { text: `Thank you for this helpful explanation. ${marker}` },
  });
  expect(rootResponse.status()).toBe(201);
  const root = await rootResponse.json();
  const replyResponse = await page.request.post('/api/comments', {
    headers: { 'Idempotency-Key': marker + '-reply' },
    data: { text: `I appreciate your thoughtful contribution. ${marker}`, parent_id: root.id },
  });
  expect(replyResponse.status()).toBe(201);
  const reply = await replyResponse.json();
  expect(reply.status).toBe('PUBLISHED');
  expect(reply.case_id).toBeNull();
  async function loginAs(email: string, password: string) {
    await page.request.post('/api/auth/logout');
    expect(
      (await page.request.post('/api/auth/login', { data: { email, password } })).status(),
    ).toBe(200);
    await page.goto('/');
  }
  await loginAs('moderation-fixture@example.test', 'FixtureModerator42!');
  await page.goto('/?post=' + root.id);
  const conversation = page.getByRole('dialog', { name: 'Chi tiết bài viết' });
  const replyCard = conversation.locator(`[data-post-id="${reply.id}"]`);
  await replyCard.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await replyCard.getByRole('button', { name: 'Ẩn nội dung', exact: true }).click();
  const hide = page.getByRole('dialog', { name: 'Ẩn nội dung', exact: true });
  const preset = hide.getByLabel('Mẫu lý do ẩn', { exact: true });
  await expect(preset.locator('option')).not.toHaveCount(1);
  await preset.selectOption({ index: 1 });
  const reason = hide.getByLabel('Lý do gửi cho người dùng', { exact: true });
  await expect(reason).toHaveValue(/\S/);
  await reason.fill('Direct human review: edited reason for ' + marker);
  await hide.getByRole('button', { name: 'Xác nhận ẩn', exact: true }).click();
  await expect(hide).toHaveCount(0);
  const detail = await (await page.request.get('/api/moderation/comments/' + reply.id)).json();
  expect(detail.status).toBe('HIDDEN');
  const caseDetail = await (await page.request.get('/api/cases/' + detail.case_id)).json();
  expect(caseDetail.brief).toBeNull();
  expect(caseDetail.reason).toBe('MODERATOR_DIRECT');
  await loginAs(email, password);
  await page.getByRole('button', { name: 'Hoạt động', exact: true }).click();
  await expect(
    page.getByText('HIDE: Direct human review: edited reason for ' + marker, { exact: true }),
  ).toBeVisible();
  await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
  const own = page.locator(`[data-post-id="${reply.id}"]`);
  await own.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await expect(own.getByRole('button', { name: 'Cấm tài khoản', exact: true })).toHaveCount(0);
  await own.getByRole('button', { name: 'Khiếu nại quyết định', exact: true }).click();
  const appeal = page.getByRole('dialog', { name: 'Gửi khiếu nại', exact: true });
  await appeal
    .getByLabel('Lý do', { exact: true })
    .fill('Please review the context of this synthetic test.');
  await appeal.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
  await expect(appeal).toHaveCount(0);
  await loginAs('moderation-fixture@example.test', 'FixtureModerator42!');
  expect(
    (await (await page.request.get('/api/moderation/users/' + author.id)).json()).active_alert_id,
  ).toBeNull();
  const card = page.locator(`[data-post-id="${root.id}"]`);
  await card.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await card.getByRole('button', { name: 'Cấm tài khoản', exact: true }).click();
  const account = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản', exact: true });
  await expect(account.getByLabel('Hình thức xử lý')).toHaveValue('BAN');
  await account.getByLabel('Mẫu lý do', { exact: true }).selectOption('violation:P01');
  await account
    .getByLabel('Lý do gửi cho người dùng')
    .fill('Synthetic direct account restriction. ' + marker);
  await account.getByRole('checkbox').check();
  await account.getByRole('button', { name: 'Lưu quyết định tài khoản', exact: true }).click();
  await expect(account.getByText(/^Đang cấm đăng đến/)).toBeVisible();
  await loginAs(email, password);
  await expect(page.getByText(/^Tạm ngưng đăng bài và phản hồi đến/)).toBeVisible();
  expect(
    (
      await page.request.post('/api/comments', {
        headers: { 'Idempotency-Key': marker + '-banned' },
        data: { text: 'Another helpful contribution.' },
      })
    ).status(),
  ).toBe(403);
});

test('spam popup preserves model routing until a moderator bans the account', async ({
  page,
}, testInfo) => {
  const email = `spam-${Date.now()}@example.test`;
  const name = `Spam Browser ${Date.now()}`;
  const password = 'SpamBrowserTest42!';
  const created = await page.request.post('/api/auth/register', {
    data: { email, name, password },
  });
  expect(created.status()).toBe(201);
  const author = await created.json();
  const text = 'Thank you for sharing this helpful explanation with everyone.';
  for (let i = 0; i < 3; i++) {
    const sent = await page.request.post('/api/comments', {
      data: { text },
      headers: { 'Idempotency-Key': `spam-browser-${author.id}-${i}` },
    });
    expect(sent.status()).toBe(201);
    const item = await sent.json();
    expect(item.status).toBe('PUBLISHED');
    expect(item.prediction).not.toBeNull();
  }
  const toxic = await page.request.post('/api/comments', {
    data: { text: 'You are an idiot. Another message after the spam alert.' },
    headers: { 'Idempotency-Key': `spam-browser-toxic-${author.id}` },
  });
  expect(toxic.status()).toBe(201);
  expect((await toxic.json()).status).toBe('HELD');
  async function loginAs(email: string, password: string) {
    await page.request.post('/api/auth/logout');
    const response = await page.request.post('/api/auth/login', { data: { email, password } });
    expect(response.status()).toBe(200);
    await page.goto('/');
  }
  await loginAs('moderation-fixture@example.test', 'FixtureModerator42!');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  const shortcut = page.getByRole('button', { name: 'Nghi spam · Xem hồ sơ', exact: true });
  await shortcut.click();
  const dialog = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản', exact: true });
  await expect(dialog.getByRole('heading', { name: 'Hồ sơ: ' + name })).toBeVisible();
  await expect(dialog.getByText(text, { exact: true })).toHaveCount(3);
  await expect(dialog.getByLabel('Hình thức xử lý')).toHaveCount(0);
  await dialog.getByRole('tab', { name: 'Bằng chứng', exact: true }).focus();
  await page.keyboard.press('ArrowRight');
  await expect(dialog.getByRole('tab', { name: 'Quyết định', exact: true })).toHaveAttribute(
    'aria-selected',
    'true',
  );
  await page.keyboard.press('ArrowLeft');
  await expect(dialog.getByRole('tab', { name: 'Bằng chứng', exact: true })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(shortcut).toBeFocused();
  await page
    .getByRole('row')
    .filter({ hasText: 'You are an idiot. Another message after the spam alert.' })
    .getByRole('button', { name: 'Mở case', exact: true })
    .click();
  await shortcut.click();
  await expect(dialog.getByRole('heading', { name: 'Hồ sơ: ' + name })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('spam-evidence-desktop.png') });
  await dialog.getByRole('tab', { name: 'Lịch sử', exact: true }).click();
  await expect(dialog.getByText('Chưa có quyết định xử lý tài khoản.')).toBeVisible();
  await dialog.getByRole('tab', { name: 'Quyết định', exact: true }).click();
  await dialog.getByLabel('Hình thức xử lý').selectOption('BAN');
  await dialog.getByLabel('Thời hạn cấm').selectOption('3');
  await dialog.getByLabel('Mẫu lý do', { exact: true }).selectOption('duplicate');
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Lưu quyết định tài khoản' }).click();
  await expect(dialog.getByText(/^Đang cấm đăng đến/)).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: testInfo.outputPath('spam-decision-mobile.png') });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
  expect(await dialog.evaluate((element) => element.scrollWidth > element.clientWidth)).toBeFalsy();
  await dialog.getByRole('button', { name: 'Đóng kiểm duyệt tài khoản' }).click();
  await expect(page.getByRole('heading', { name: 'Xem xét bình luận', exact: true })).toBeVisible();
  await loginAs(email, password);
  await expect(page.getByText(/^Tạm ngưng đăng bài và phản hồi đến/)).toBeVisible();
  const rejected = await page.request.post('/api/comments', {
    data: { text: 'A new contribution.' },
    headers: { 'Idempotency-Key': 'spam-browser-during-ban' },
  });
  expect(rejected.status()).toBe(403);
  await page.getByRole('button', { name: 'Menu', exact: true }).click();
  await page.getByRole('button', { name: 'Hoạt động', exact: true }).click();
  await page.getByRole('button', { name: 'Yêu cầu xem xét lại', exact: true }).click();
  await page
    .getByLabel('Lý do đề nghị xem xét lại', { exact: true })
    .fill('I repeated this by mistake. Please reconsider the duration.');
  await page.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
  await expect(
    page.getByText('Yêu cầu xem xét lại: Đang chờ xử lý', { exact: true }),
  ).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 900 });
  await loginAs('moderation-fixture@example.test', 'FixtureModerator42!');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  await page.getByRole('button', { name: /^Tài khoản và spam/ }).click();
  await page.getByRole('button', { name: 'Yêu cầu xem xét lại', exact: true }).click();
  await page
    .locator('.spam-alert-row')
    .filter({ has: page.getByRole('heading', { name, exact: true }) })
    .getByRole('button', { name: 'Xem hồ sơ', exact: true })
    .click();
  await page.getByLabel('Kết quả', { exact: true }).selectOption('OVERTURNED');
  await page
    .getByLabel('Giải thích gửi cho người dùng')
    .fill('The repeated submission was accidental. This ban is overturned.');
  await page.getByRole('button', { name: 'Lưu kết quả xem xét lại' }).click();
  await expect(page.getByText('Hiện được phép đăng nội dung', { exact: true })).toBeVisible();
  await loginAs(email, password);
  const allowed = await page.request.post('/api/comments', {
    data: { text: 'A new contribution after the appeal.' },
    headers: { 'Idempotency-Key': 'spam-browser-after-appeal' },
  });
  expect(allowed.status()).toBe(201);
  expect((await allowed.json()).status).toBe('PUBLISHED');
});

test('manage an active ban from the searchable list and restore posting after lifting it', async ({
  page,
}) => {
  const marker = Date.now();
  const email = `ban-list-${marker}@example.test`;
  const name = `Ban List ${marker}`;
  const password = 'BanListBrowser42!';
  const registered = await page.request.post('/api/auth/register', {
    data: { email, name, password },
  });
  expect(registered.status()).toBe(201);
  const user = await registered.json();
  await page.request.post('/api/auth/logout');
  expect(
    (
      await page.request.post('/api/auth/login', {
        data: { email: 'moderation-fixture@example.test', password: 'FixtureModerator42!' },
      })
    ).status(),
  ).toBe(200);
  const profile = await (await page.request.get('/api/moderation/users/' + user.id)).json();
  const ban = await page.request.post('/api/moderation/users/' + user.id + '/actions', {
    data: {
      action: 'BAN',
      hours: 1,
      reason: 'Confirmed synthetic behavior for the ban-management test.',
      expected_version: profile.restriction.version,
    },
  });
  expect(ban.status()).toBe(201);
  await page.goto('/');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  await page.getByRole('button', { name: /^Tài khoản và spam/ }).click();
  await page.getByRole('button', { name: 'Đang bị cấm', exact: true }).click();
  const list = page.getByRole('region', { name: 'Danh sách tài khoản đang bị cấm' });
  await list.getByLabel('Tìm tài khoản bị cấm').fill(name);
  await list.getByRole('button', { name: 'Tìm', exact: true }).click();
  await expect(list.getByText('1 tài khoản', { exact: true })).toBeVisible();
  await expect(list.getByRole('heading', { name, exact: true })).toBeVisible();
  await expect(list.getByText(/^Còn /)).toBeVisible();
  await list.getByRole('button', { name: 'Gỡ cấm', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản', exact: true });
  await expect(dialog.getByLabel('Hình thức xử lý')).toHaveValue('LIFT');
  await dialog
    .getByLabel('Mẫu lý do', { exact: true })
    .selectOption('restriction_no_longer_needed');
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Lưu quyết định tài khoản', exact: true }).click();
  await expect(dialog.getByText('Hiện được phép đăng nội dung', { exact: true })).toBeVisible();
  await dialog.getByRole('button', { name: 'Đóng kiểm duyệt tài khoản' }).click();
  await expect(list.getByRole('heading', { name, exact: true })).toHaveCount(0);
  const current = await (await page.request.get('/api/moderation/users/' + user.id)).json();
  expect(current.restriction.banned).toBe(false);
  expect(current.actions[0].action).toBe('LIFT');
  expect(current.actions[1].ended_at).toBeGreaterThan(0);
  await page.request.post('/api/auth/logout');
  expect((await page.request.post('/api/auth/login', { data: { email, password } })).status()).toBe(
    200,
  );
  const sent = await page.request.post('/api/comments', {
    headers: { 'Idempotency-Key': `after-list-lift-${marker}` },
    data: { text: 'Thank you for reviewing the situation thoughtfully.' },
  });
  expect(sent.status()).toBe(201);
  expect((await sent.json()).status).toBe('PUBLISHED');
});

test.skip(
  process.env.ACCOUNTS_REAL_E2E !== '1',
  'Use scripts/test_accounts_e2e.py for an isolated API and DB',
);

for (const outcome of ['UPHELD', 'OVERTURNED']) {
  test(`content moderation, brief and author notification complete the ${outcome} appeal`, async ({
    page,
  }) => {
    test.setTimeout(90000);
    const marker = `content-${outcome.toLowerCase()}-${Date.now()}`;
    const email = marker + '@example.test';
    const password = 'ContentWorkflow42!';
    const text = `You are an idiot. Browser workflow ${marker}.`;
    expect(
      (
        await page.request.post('/api/auth/register', {
          data: { email, name: 'Content Browser', password },
        })
      ).status(),
    ).toBe(201);
    await page.goto('/');
    await page.locator('.threads-nav-compose-trigger').click();
    const compose = page.getByRole('dialog', { name: 'Bài viết mới', exact: true });
    await compose.getByLabel('Bình luận mới').fill(text);
    await compose.getByRole('button', { name: 'Đăng', exact: true }).click();
    await expect(compose).toHaveCount(0);
    const items = await (await page.request.get('/api/comments/mine')).json();
    const item = items.find((value: { text: string }) => value.text === text);
    expect(item.status).toBe('HELD');
    async function loginAs(email: string, password: string) {
      await page.request.post('/api/auth/logout');
      expect(
        (await page.request.post('/api/auth/login', { data: { email, password } })).status(),
      ).toBe(200);
      await page.goto('/');
    }
    async function openInQueue() {
      await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
      await page.getByLabel('Tìm case').fill(marker);
      await page.getByRole('button', { name: 'Mở case', exact: true }).click();
      await expect(page.getByRole('heading', { name: 'Bình luận gốc', exact: true })).toBeVisible();
      await expect(page.locator('.threads-brief-summary')).toContainText(
        'Bản minh họa: đọc bình luận gốc và kiểm tra các điểm được gắn cờ.',
        { timeout: 20000 },
      );
    }
    await loginAs('moderation-fixture@example.test', 'FixtureModerator42!');
    await openInQueue();
    await page.getByLabel('Lý do quyết định').fill(`Confirmed insult for ${marker}.`);
    await page.getByRole('button', { name: 'Ẩn nội dung', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Đã lưu quyết định');
    await loginAs(email, password);
    await page.getByRole('button', { name: 'Hoạt động', exact: true }).click();
    await expect(
      page.locator('.threads-notification-card').filter({ hasText: marker }),
    ).toBeVisible();
    await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
    const card = page.locator(`[data-post-id="${item.id}"]`);
    await card.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
    await card.getByRole('button', { name: 'Khiếu nại quyết định', exact: true }).click();
    const appeal = page.getByRole('dialog', { name: 'Gửi khiếu nại', exact: true });
    await appeal
      .getByLabel('Lý do', { exact: true })
      .fill('Please review the context of this synthetic browser test.');
    await appeal.getByRole('button', { name: 'Gửi yêu cầu', exact: true }).click();
    await expect(appeal).toHaveCount(0);
    await loginAs('moderation-fixture@example.test', 'FixtureModerator42!');
    await openInQueue();
    await page.getByLabel('Lý do quyết định').fill(`Appeal ${outcome} for ${marker}.`);
    await page
      .getByRole('button', {
        name: outcome === 'UPHELD' ? 'Giữ quyết định ẩn' : 'Chấp nhận khiếu nại',
        exact: true,
      })
      .click();
    await expect(page.getByRole('status')).toContainText('Đã lưu quyết định');
    await loginAs(email, password);
    const detail = await (await page.request.get('/api/comments/' + item.id)).json();
    expect(detail.status).toBe(outcome === 'UPHELD' ? 'HIDDEN' : 'PUBLISHED');
    expect(
      detail.decisions.some((decision: { action: string }) => decision.action === outcome),
    ).toBeTruthy();
    await page.getByRole('button', { name: 'Hoạt động', exact: true }).click();
    await expect(
      page.locator('.threads-notification-card').filter({ hasText: `Appeal ${outcome}` }),
    ).toBeVisible();
    const visible = await page.request.get('/api/comments/public/' + item.id);
    expect(visible.status()).toBe(outcome === 'UPHELD' ? 404 : 200);
  });
}

test('register immediately, preserve login after reload, reject wrong password and log in again', async ({
  page,
}) => {
  const email = `account-${Date.now()}@example.test`;
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Quên mật khẩu?', exact: true })).toHaveCount(0);
  await expect(
    page.getByRole('button', { name: 'Gửi lại email xác minh', exact: true }),
  ).toHaveCount(0);
  await page.getByRole('button', { name: 'Chưa có tài khoản? Đăng ký' }).click();
  await page.getByLabel('Họ và tên', { exact: true }).fill('Account Browser');
  await page.getByLabel('Email', { exact: true }).fill(email);
  await page.getByLabel('Mật khẩu', { exact: true }).fill('OriginalPassword42!');
  await page.getByLabel('Nhập lại mật khẩu', { exact: true }).fill('OriginalPassword42!');
  await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Trang cá nhân', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Kiểm tra hộp thư' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Tài khoản và bảo mật', exact: true })).toHaveCount(
    0,
  );
  await page.reload();
  await expect(page.getByRole('button', { name: 'Trang cá nhân', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Đăng xuất', exact: true }).first().click();
  await page.getByLabel('Email', { exact: true }).fill(email);
  await page.getByLabel('Mật khẩu', { exact: true }).fill('WrongPassword42!');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('Email hoặc mật khẩu không đúng');
  await page.getByLabel('Mật khẩu', { exact: true }).fill('OriginalPassword42!');
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Trang cá nhân', exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
  await page.screenshot({
    path: '../logs/evaluation/accounts-e2e/account-mobile.png',
    fullPage: true,
  });
});

test('like, save and repost persist after reload and collections stay independent', async ({
  page,
}) => {
  await page.goto('/');
  const email = `social-${Date.now()}@example.test`;
  const register = await page.request.post('/api/auth/register', {
    data: { email, name: 'Social Browser', password: 'SocialPassword42!' },
  });
  expect(register.status()).toBe(201);
  await page.reload();
  const text = 'A thoughtful conversation starts with listening to each other.';
  const post = () => page.locator('article').filter({ hasText: text }).first();
  await expect(post()).toBeVisible();
  await post().getByRole('button', { name: 'Thích', exact: true }).click();
  await expect(page.getByRole('dialog', { name: 'Chi tiết bài viết' })).toHaveCount(0);
  await expect(post().getByRole('button', { name: 'Bỏ thích', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await post().getByRole('button', { name: 'Lưu bài viết', exact: true }).click();
  await expect(
    post().getByRole('button', { name: 'Bỏ lưu bài viết', exact: true }),
  ).toHaveAttribute('aria-pressed', 'true');
  await post().getByRole('button', { name: 'Đăng lại', exact: true }).click();
  await expect(post().getByRole('button', { name: 'Hủy đăng lại', exact: true })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await page.reload();
  await expect(post().getByRole('button', { name: 'Bỏ lưu bài viết', exact: true })).toBeVisible();
  await expect(page.locator('article').filter({ hasText: text })).toHaveCount(1);
  await expect(post().locator('.threads-repost-banner')).toContainText(
    'Social Browser đã đăng lại',
  );
  const layout = await post().evaluate((card) => {
    const banner = card.querySelector('.threads-repost-banner')!.getBoundingClientRect();
    const avatar = card.querySelector('.threads-post-aside')!.getBoundingClientRect();
    const body = card.querySelector('.threads-post-body')!.getBoundingClientRect();
    return banner.bottom <= avatar.top && Math.abs(avatar.top - body.top) < 2;
  });
  expect(layout).toBeTruthy();
  const saveGap = await post().evaluate((card) => {
    const share = card.querySelector('[aria-label="Chia sẻ"]')!.getBoundingClientRect();
    const save = card.querySelector('.threads-save-action')!.getBoundingClientRect();
    return save.left - share.right;
  });
  expect(saveGap).toBeLessThan(35);
  await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
  await expect(post().locator('.threads-repost-banner')).toContainText(
    'Social Browser đã đăng lại',
  );
  await post().getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await expect(post().getByRole('button', { name: 'Xóa bài viết', exact: true })).toHaveCount(0);
  await post().getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await expect(post().getByRole('button', { name: 'Bỏ thích', exact: true })).toBeVisible();
  await expect(post().getByRole('button', { name: 'Hủy đăng lại', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Đã thích', exact: true }).click();
  await post().getByRole('button', { name: 'Bỏ thích', exact: true }).click();
  await expect(page.getByText('Chưa có bài viết đã thích', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Đã lưu', exact: true }).click();
  await expect(post()).toBeVisible();
  await post().getByRole('button', { name: 'Bỏ lưu bài viết', exact: true }).click();
  await expect(page.getByText('Chưa có bài viết đã lưu', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Đã đăng lại', exact: true }).click();
  await post().getByRole('button', { name: 'Hủy đăng lại', exact: true }).click();
  await expect(page.getByText('Chưa có bài viết đăng lại', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Tìm kiếm', exact: true }).click();
  await page.getByLabel('Tìm kiếm bài viết').fill('listening');
  await expect(post()).toBeVisible();
  await post().locator('.threads-post-content').click();
  const conversation = page.getByRole('dialog', { name: 'Chi tiết bài viết' });
  await expect(conversation).toBeVisible();
  await expect(page.locator('.conversation-overlay')).toBeVisible();
  await expect(page.locator('.threads-reply-preview, .conversation-reply-link')).toHaveCount(0);
  await expect(conversation.locator('.conversation-heading')).toBeVisible();
  await expect(post()).toBeVisible();
  await page.getByRole('button', { name: 'Đóng bài viết' }).click();
  await expect(conversation).toHaveCount(0);
  await expect(page.getByLabel('Tìm kiếm bài viết')).toHaveValue('listening');
  await post().locator('.threads-post-content').hover();
  await expect(conversation).toHaveCount(0);
  await post().locator('.threads-post-content').click();
  await expect(conversation).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(conversation).toHaveCount(0);
  await post().locator('.threads-post-content').click();
  await expect(conversation).toBeVisible();
  await page.locator('.conversation-overlay').click({ position: { x: 3, y: 3 } });
  await expect(conversation).toHaveCount(0);
  await post().locator('.threads-post-content').click();
  await expect(conversation).toBeVisible();
  await page.goBack();
  await expect(conversation).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
});

test('owner deletes replies and posts with confirmation and restores parent context', async ({
  page,
}) => {
  await page.goto('/');
  await page.request.post('/api/auth/register', {
    data: {
      email: `delete-${Date.now()}@example.test`,
      name: 'Delete Browser',
      password: 'DeletePassword42!',
    },
  });
  const response = await page.request.post('/api/comments', {
    headers: { 'Idempotency-Key': `delete-root-${Date.now()}` },
    data: { text: 'A friendly conversation about building our community.' },
  });
  const root = await response.json();
  expect(root.status).toBe('PUBLISHED');
  await page.goto('/?post=' + root.id);
  const dialog = page.getByRole('dialog', { name: 'Chi tiết bài viết' });
  await dialog
    .getByLabel('Trả lời Delete Browser', { exact: true })
    .fill('Thank you for starting this helpful discussion.');
  await dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  const reply = dialog.locator('.conversation-reply');
  await reply.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await reply.getByRole('button', { name: 'Xóa bình luận', exact: true }).click();
  await reply.getByRole('button', { name: 'Xác nhận xóa', exact: true }).click();
  await expect(dialog.locator('.conversation-heading')).toContainText('Phản hồi · 0');
  await dialog
    .getByLabel('Trả lời Delete Browser', { exact: true })
    .fill('A second reply to this thoughtful discussion.');
  await dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  await reply.getByRole('button', { name: 'Xem bài viết', exact: true }).click();
  const focused = dialog.locator('.conversation-original article');
  await expect(focused).toContainText('A second reply');
  await focused.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await focused.getByRole('button', { name: 'Xóa bình luận', exact: true }).click();
  await focused.getByRole('button', { name: 'Xác nhận xóa', exact: true }).click();
  await expect(dialog.locator('article').first()).toContainText(root.text);
  await expect(dialog.locator('.conversation-heading')).toContainText('Phản hồi · 0');
  await dialog.getByRole('button', { name: 'Đóng bài viết', exact: true }).click();
  await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
  const post = page.locator('article').filter({ hasText: root.text });
  await post.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await post.getByRole('button', { name: 'Xóa bài viết', exact: true }).click();
  await post.getByRole('button', { name: 'Hủy', exact: true }).click();
  await expect(post).toBeVisible();
  await post.getByRole('button', { name: 'Tùy chọn', exact: true }).click();
  await post.getByRole('button', { name: 'Xóa bài viết', exact: true }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
  await page.screenshot({ path: '../logs/evaluation/accounts-e2e/delete-confirm-mobile.png' });
  await post.getByRole('button', { name: 'Xác nhận xóa', exact: true }).click();
  await expect(post).toHaveCount(0);
  await page.reload();
  await page.getByRole('button', { name: 'Menu', exact: true }).click();
  await page.getByRole('button', { name: 'Trang cá nhân', exact: true }).click();
  await expect(post).toHaveCount(0);
  expect((await page.request.get('/api/comments/public/' + root.id)).status()).toBe(404);
});

test('reply to posts and replies, restore nested context after reload, and hold toxic replies', async ({
  page,
}) => {
  await page.goto('/');
  await page.request.post('/api/auth/register', {
    data: {
      email: `reply-${Date.now()}@example.test`,
      name: 'Reply Browser',
      password: 'ReplyPassword42!',
    },
  });
  const response = await page.request.post('/api/comments', {
    headers: { 'Idempotency-Key': `root-${Date.now()}` },
    data: { text: 'Let us discuss how to build a friendly community together.' },
  });
  expect(response.status()).toBe(201);
  const root = await response.json();
  const replyKeys: string[] = [];
  await page.route('**/api/comments', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    replyKeys.push(route.request().headers()['idempotency-key']);
    if (replyKeys.length === 1) {
      // Server saved it, but the browser never received the successful response.
      await route.fetch();
      return route.abort('failed');
    }
    return route.continue();
  });
  await page.goto('/?post=' + root.id);
  const dialog = page.getByRole('dialog', { name: 'Chi tiết bài viết' });
  await dialog
    .getByLabel('Trả lời Reply Browser', { exact: true })
    .fill('Thank you for starting this thoughtful conversation.');
  await dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  await expect(dialog.getByRole('alert')).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true })).toBeEnabled();
  await dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  expect(replyKeys[0]).toBe(replyKeys[1]);
  const first = dialog.locator('.conversation-reply').filter({ hasText: 'Thank you for starting' });
  await expect(first).toBeVisible();
  await expect(dialog.locator('.conversation-heading')).toContainText('Phản hồi · 1');
  await first.locator('.threads-post-content').click();
  await expect(dialog.locator('.conversation-original')).toContainText('Thank you for starting');
  await dialog
    .getByLabel('Trả lời Reply Browser', { exact: true })
    .fill('I agree and appreciate your helpful response.');
  await dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  await expect(dialog.locator('.conversation-reply')).toContainText('I agree and appreciate');
  await page.reload();
  await expect(dialog.locator('.conversation-reply')).toContainText('I agree and appreciate');
  await dialog.getByRole('button', { name: 'Quay lại', exact: true }).click();
  await expect(dialog.locator('.conversation-heading')).toContainText('Phản hồi · 1');
  await expect(
    dialog
      .locator('.conversation-reply')
      .getByRole('button', { name: 'Xem bài viết', exact: true }),
  ).toContainText('1');
  await expect(dialog.locator('.conversation-reply-link')).toHaveCount(0);
  await dialog.getByLabel('Trả lời Reply Browser', { exact: true }).fill('You are an idiot.');
  await dialog.getByRole('button', { name: 'Gửi phản hồi', exact: true }).click();
  await expect(
    page.getByText('Phản hồi đang chờ kiểm duyệt. Bạn có thể theo dõi tại Trang cá nhân.', {
      exact: true,
    }),
  ).toBeVisible();
  await expect(dialog.locator('.conversation-heading')).toContainText('Phản hồi · 1');
  await expect(dialog.getByText('You are an idiot.', { exact: true })).toHaveCount(0);
  await page.screenshot({ path: '../logs/evaluation/accounts-e2e/replies-desktop.png' });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
  expect(await dialog.evaluate((el) => el.scrollWidth > el.clientWidth)).toBeFalsy();
  await page.screenshot({ path: '../logs/evaluation/accounts-e2e/replies-mobile.png' });
});
