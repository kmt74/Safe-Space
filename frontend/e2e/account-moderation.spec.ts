import { test, expect, type Page } from '@playwright/test';

async function setup(page: Page) {
  const now = Date.now() / 1000;
  const user = { id: 'target', name: 'Tài khoản thử nghiệm', role: 'author' };
  const restriction = {
    banned: true,
    until: now + 3605,
    reason: 'Lý do cấm đã được xác nhận.',
    action_id: 'ban-current',
    version: 2,
  };
  const state = {
    restriction,
    bans: [
      { user, restriction, created: now - 60, actor: 'Moderator', can_manage: true },
      {
        user: { ...user, id: 'expiring', name: 'Sắp hết hạn' },
        restriction: { ...restriction, until: now + 2, action_id: 'ban-expiring' },
        created: now - 60,
        actor: 'Moderator',
        can_manage: true,
      },
    ],
    sent: [] as any[],
    appeals: [] as any[],
    evidence: [] as any[],
  };
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path === '/api/moderation/users/target/actions') {
      const body = route.request().postDataJSON();
      state.sent.push(body);
      if (body.action === 'LIFT') {
        state.restriction = {
          ...state.restriction,
          banned: false,
          until: 0,
          reason: '',
          action_id: '',
          version: state.restriction.version + 1,
        };
        state.bans = [];
      }
      return route.fulfill({ json: {} });
    }
    if (path.includes('/api/moderation/account-appeals/') && path.endsWith('/resolve')) {
      state.sent.push({ ...route.request().postDataJSON(), appeal: path.split('/')[4] });
      state.appeals = state.appeals.filter((item) => !path.includes('/' + item.appeal.id + '/'));
      return route.fulfill({ json: {} });
    }
    if (path === '/api/moderation/account-appeals') {
      return route.fulfill({
        json: state.appeals.map((item) => ({
          ...item.appeal,
          user_id: user.id,
          user_name: user.name,
          created: now,
          decision: item,
        })),
      });
    }
    const data =
      path === '/api/auth/me'
        ? { id: 'mod', name: 'Moderator', email: 'mod@example.local', role: 'moderator' }
        : path === '/api/health'
          ? { ml_mode: 'baseline', llm_provider: 'demo' }
          : path === '/api/account/moderation'
            ? { restriction: { banned: false }, actions: [] }
            : path === '/api/moderation/spam-summary'
              ? { open_alerts: 1, pending_appeals: 0 }
              : path === '/api/policy'
                ? {
                    version: 17,
                    clauses: [
                      {
                        id: 'CUSTOM17',
                        title: 'Quy tắc hiện hành',
                        text: 'Không đe dọa gây tổn hại người khác.',
                        labels: ['threat'],
                      },
                    ],
                  }
                : path === '/api/moderation/bans'
                  ? { items: state.bans, total: state.bans.length, server_time: now }
                  : path === '/api/moderation/spam-alerts'
                    ? [
                        {
                          id: 'alert',
                          user_id: 'target',
                          user_name: user.name,
                          reason: 'Nghi ngờ gửi lặp',
                          evidence_count: 3,
                          updated: now,
                        },
                      ]
                    : path === '/api/moderation/spam-alerts/alert'
                      ? {
                          id: 'alert',
                          status: 'OPEN',
                          reason: 'Nghi ngờ gửi lặp',
                          evidence: state.evidence,
                          evidence_count: state.evidence.length,
                        }
                      : path === '/api/moderation/users/target'
                        ? {
                            user,
                            restriction: state.restriction,
                            active_alert_id: 'alert',
                            actions: [],
                            pending_appeals: state.appeals,
                            content_decisions: [],
                          }
                        : [];
    await route.fulfill({ json: data });
  });
  await page.goto('/');
  await page.getByRole('button', { name: 'Kiểm duyệt', exact: true }).click();
  await page.getByRole('button', { name: /Tài khoản và spam/ }).click();
  return state;
}

test('current bans count down, expire and can be lifted with an action-specific reason', async ({
  page,
}, testInfo) => {
  await page.clock.install();
  const state = await setup(page);
  await page.getByRole('button', { name: 'Đang bị cấm', exact: true }).click();
  const list = page.getByRole('region', { name: 'Danh sách tài khoản đang bị cấm' });
  await expect(list.getByText('Sắp hết hạn', { exact: true })).toBeVisible();
  await expect(list.getByText(/Còn 1 giờ/)).toBeVisible();
  await page.clock.fastForward(3000);
  await expect(list.getByText('Sắp hết hạn', { exact: true })).toHaveCount(0);
  const details = list.locator('.moderation-reason-details').first();
  await expect(details.getByText(state.restriction.reason, { exact: true })).not.toBeVisible();
  await details.locator('summary').click();
  await expect(details.getByText(state.restriction.reason, { exact: true })).toBeVisible();
  await details.locator('summary').press('Enter');
  await expect(details.getByText(state.restriction.reason, { exact: true })).not.toBeVisible();
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(
      false,
    );
    await page.screenshot({ path: testInfo.outputPath(`bans-${width}.png`), fullPage: true });
  }
  await list.getByRole('button', { name: 'Gỡ cấm', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản' });
  await expect(dialog.getByLabel('Hình thức xử lý')).toHaveValue('LIFT');
  await expect(
    dialog.getByLabel('Mẫu lý do', { exact: true }).locator('option[value="duplicate"]'),
  ).toHaveCount(0);
  await dialog
    .getByLabel('Mẫu lý do', { exact: true })
    .selectOption('restriction_no_longer_needed');
  const reason = dialog.getByLabel('Lý do gửi cho người dùng');
  await expect(reason).toHaveValue(/không hủy kết luận vi phạm trước đó/);
  const edited = 'Đã xem lại hồ sơ cụ thể.\n\n' + (await reason.inputValue());
  await reason.fill(edited);
  await dialog.getByRole('checkbox').check();
  await dialog.getByRole('button', { name: 'Lưu quyết định tài khoản' }).click();
  await expect(dialog.getByText('Hiện được phép đăng nội dung', { exact: true })).toBeVisible();
  expect(state.sent).toEqual([{ action: 'LIFT', reason: edited, expected_version: 2 }]);
  await dialog.getByRole('button', { name: 'Đóng kiểm duyệt tài khoản' }).click();
  await expect(list.getByText('Không có tài khoản đang bị cấm đăng.')).toBeVisible();
});

test('warning, ban and dismissal presets cannot carry a contradictory action or duration', async ({
  page,
}, testInfo) => {
  const state = await setup(page);
  state.restriction = { ...state.restriction, banned: false, until: 0, action_id: '' };
  await page.getByRole('button', { name: 'Xem hồ sơ', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản' });
  await dialog.getByRole('tab', { name: 'Quyết định', exact: true }).click();
  const action = dialog.getByLabel('Hình thức xử lý');
  const preset = dialog.getByLabel('Mẫu lý do', { exact: true });
  const reason = dialog.getByLabel('Lý do gửi cho người dùng');
  await preset.selectOption('violation:CUSTOM17');
  await expect(reason).toHaveValue(/phiên bản 17/);
  await expect(reason).toHaveValue(/Đây là cảnh cáo/);
  await expect(reason).not.toHaveValue(/bị cấm đăng bài và phản hồi mới trong/);
  await dialog.getByRole('checkbox').check();
  await action.selectOption('BAN');
  await expect(reason).toHaveValue('');
  await expect(dialog.getByRole('checkbox')).not.toBeChecked();
  await expect(dialog.getByRole('button', { name: 'Lưu quyết định tài khoản' })).toBeDisabled();
  await preset.selectOption('violation:CUSTOM17');
  await expect(reason).toHaveValue(/trong 1 giờ/);
  await dialog.getByLabel('Thời hạn cấm').selectOption('24');
  await expect(reason).toHaveValue(/trong 24 giờ/);
  await expect(reason).not.toHaveValue(/trong 1 giờ/);
  await action.selectOption('DISMISS');
  await expect(preset.locator('option[value="violation:CUSTOM17"]')).toHaveCount(0);
  await preset.selectOption('insufficient_evidence');
  await expect(reason).toHaveValue(/chưa đủ căn cứ/);
  await expect(reason).toHaveValue(/không áp dụng cảnh cáo hoặc lệnh cấm mới/);
  await expect(reason).not.toHaveValue(/được xác định vi phạm/);
  await action.selectOption('WARN');
  await preset.selectOption('duplicate');
  const edited = 'Đã kiểm tra các lần gửi trùng cụ thể.\n\n' + (await reason.inputValue());
  await reason.fill(edited);
  await dialog.getByRole('checkbox').check();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({
    path: testInfo.outputPath('account-decision-mobile.png'),
    fullPage: true,
  });
  expect(await dialog.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(false);
  await dialog.getByRole('button', { name: 'Lưu quyết định tài khoản' }).click();
  await expect.poll(() => state.sent.length).toBe(1);
  expect(state.sent[0]).toEqual({
    action: 'WARN',
    reason: edited,
    expected_version: 2,
    alert_id: 'alert',
  });
});

test('account appeals keep separate reasons and match the original warning or ban', async ({
  page,
}) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  const state = await setup(page);
  state.appeals = [
    {
      id: 'warning',
      action: 'WARN',
      reason: 'Cảnh cáo về nội dung được xác nhận.',
      appeal: { id: 'warning-appeal', reason: 'Please review the warning.' },
    },
    {
      id: 'old-ban',
      action: 'BAN',
      reason: 'Lệnh cấm cũ đã được áp dụng.',
      appeal: { id: 'ban-appeal', reason: 'Please review the old restriction.' },
    },
  ];
  await page.getByRole('button', { name: 'Yêu cầu xem xét lại', exact: true }).click();
  await page.getByRole('button', { name: 'Xem hồ sơ', exact: true }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản' });
  await expect(dialog.getByRole('tab', { name: 'Xem xét lại', exact: true })).toHaveAttribute(
    'aria-selected',
    'true',
  );
  await expect(dialog.getByLabel('Hình thức xử lý')).toHaveCount(0);
  const appeals = dialog
    .locator('form')
    .filter({ has: page.getByRole('heading', { name: 'Yêu cầu xem xét lại', exact: true }) });
  await expect(appeals).toHaveCount(2);
  await expect(dialog.getByText('đang chọn', { exact: false })).toHaveCount(0);
  const warning = appeals.nth(0);
  const ban = appeals.filter({ hasText: 'Lệnh cấm cũ đã được áp dụng.' });
  await warning.getByLabel('Kết quả', { exact: true }).selectOption('OVERTURNED');
  await warning.getByLabel('Mẫu phản hồi').selectOption('outcome');
  const warningText = await warning.getByLabel('Giải thích gửi cho người dùng').inputValue();
  expect(warningText).toContain('Cảnh cáo này không còn được tính');
  expect(warningText).not.toContain('quyền đăng được khôi phục');
  await ban.getByLabel('Mẫu phản hồi').selectOption('outcome');
  await expect(ban.getByLabel('Giải thích gửi cho người dùng')).toHaveValue(
    /nếu đã hết hạn, kết quả này không cấm lại/,
  );
  await ban.getByLabel('Kết quả', { exact: true }).selectOption('OVERTURNED');
  await expect(ban.getByLabel('Giải thích gửi cho người dùng')).toHaveValue(/một lệnh cấm khác/);
  await expect(warning.getByLabel('Giải thích gửi cho người dùng')).toHaveValue(warningText);
  const edited = 'Đã xét lại bằng chứng của cảnh cáo.\n\n' + warningText;
  await warning.getByLabel('Giải thích gửi cho người dùng').fill(edited);
  await warning.getByRole('button', { name: 'Lưu kết quả xem xét lại' }).click();
  await expect.poll(() => state.sent.length).toBe(1);
  expect(state.sent[0]).toEqual({
    outcome: 'OVERTURNED',
    reason: edited,
    expected_version: 2,
    appeal: 'warning-appeal',
  });
  await expect(appeals).toHaveCount(1);
  await expect(ban.getByLabel('Giải thích gửi cho người dùng')).toHaveValue(/một lệnh cấm khác/);
  await ban.getByRole('button', { name: 'Lưu kết quả xem xét lại' }).click();
  await expect(dialog.getByText('Không có yêu cầu xem xét lại đang chờ xử lý.')).toBeVisible();
  const appealTab = dialog.getByRole('tab', { name: 'Xem xét lại', exact: true });
  await appealTab.focus();
  await page.keyboard.press('End');
  await expect(dialog.getByRole('tab', { name: 'Lịch sử', exact: true })).toBeFocused();
  await page.keyboard.press('ArrowRight');
  await expect(dialog.getByRole('tab', { name: 'Bằng chứng', exact: true })).toBeFocused();
  await dialog.getByRole('button', { name: 'Đóng kiểm duyệt tài khoản' }).click();
  await expect(page.getByText('Không có yêu cầu xem xét lại đang chờ xử lý.')).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('evidence scrolling keeps the dialog header and tabs visible without overlapping comments', async ({
  page,
}, testInfo) => {
  const state = await setup(page);
  state.evidence = Array.from({ length: 24 }, (_, index) => ({
    signals: ['duplicate'],
    comment: {
      id: `evidence-${index}`,
      text: `Evidence comment ${index}. ` + 'A longer discussion contribution. '.repeat(12),
      status: 'PUBLISHED',
      created: Date.now() / 1000,
      parent_id: null,
    },
  }));
  await page.getByRole('button', { name: 'Xem hồ sơ', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Kiểm duyệt tài khoản' });
  await expect(dialog.getByText(/^Evidence comment 23\./)).toHaveCount(1);
  await page
    .locator('.spam-overlay')
    .evaluate((element) =>
      Promise.all(element.getAnimations({ subtree: true }).map((animation) => animation.finished)),
    );
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 700 });
    const scroll = dialog.locator('.spam-dialog-content');
    await scroll.evaluate((element) => {
      element.scrollTop = 0;
    });
    const before = await dialog.locator('.spam-dialog-header').boundingBox();
    await scroll.evaluate((element) => {
      element.scrollTop = 900;
    });
    await page.screenshot({
      path: testInfo.outputPath(`evidence-scroll-${width}.png`),
      fullPage: true,
    });
    expect(await scroll.evaluate((element) => element.scrollTop)).toBeGreaterThan(0);
    const after = await dialog.locator('.spam-dialog-header').boundingBox();
    expect(after!.y).toBeCloseTo(before!.y, 0);
    expect(after!.height).toBeCloseTo(before!.height, 0);
    const tabs = dialog.getByRole('tablist', { name: 'Hồ sơ kiểm duyệt tài khoản' });
    await expect(tabs).toBeInViewport();
    const tabBox = await tabs.boundingBox();
    expect(tabBox!.y).toBeGreaterThanOrEqual(after!.y + after!.height - 1);
    const close = dialog.getByRole('button', { name: 'Đóng kiểm duyệt tài khoản' });
    await expect(close).toBeInViewport();
    await page.screenshot({
      path: testInfo.outputPath(`evidence-scroll-${width}.png`),
      fullPage: true,
    });
    await dialog.getByRole('tab', { name: 'Quyết định', exact: true }).click();
    await expect(
      dialog.getByRole('heading', { name: 'Quyết định về tài khoản', exact: true }),
    ).toBeInViewport();
    await dialog.getByRole('tab', { name: 'Bằng chứng', exact: true }).click();
    expect(await dialog.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(
      false,
    );
  }
});
