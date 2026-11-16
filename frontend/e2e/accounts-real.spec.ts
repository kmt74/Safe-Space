import { test, expect, APIRequestContext } from '@playwright/test';

test.skip(process.env.ACCOUNTS_REAL_E2E !== '1', 'Use scripts/test_accounts_e2e.py for an isolated API/SMTP inbox');

async function emailToken(request: APIRequestContext, email: string, kind: string) {
    let token = '';
    await expect.poll(async () => {
        const response = await request.get(process.env.ACCOUNT_TEST_INBOX_URL + '/messages');
        const messages = await response.json();
        const body = messages.findLast((m: { to: string; body: string }) => m.to === email && m.body.includes('#' + kind + '='))?.body || '';
        token = body.match(new RegExp('#' + kind + '=([A-Za-z0-9_-]+)'))?.[1] || '';
        return token.length;
    }).toBeGreaterThan(30);
    return token;
}

test('real registration, SMTP verification, recovery, password change and session revocation', async ({ page, request, browser }) => {
    test.setTimeout(120000);
    const email = `account-${Date.now()}@example.test`;
    await page.goto('/');
    await page.getByRole('button', { name: 'Chưa có tài khoản? Đăng ký' }).click();
    await page.getByLabel('Họ và tên', { exact: true }).fill('Account Browser');
    await page.getByLabel('Email', { exact: true }).fill(email);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('OriginalPassword42!');
    await page.getByLabel('Nhập lại mật khẩu', { exact: true }).fill('OriginalPassword42!');
    await page.getByRole('button', { name: 'Tạo tài khoản', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Kiểm tra hộp thư' })).toBeVisible();
    const verification = await emailToken(request, email, 'verify-email');
    await page.goto('/#verify-email=' + verification);
    await expect(page.getByRole('button', { name: 'Xác minh email', exact: true })).toBeVisible();
    expect(page.url()).not.toContain(verification);
    await page.getByRole('button', { name: 'Xác minh email', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Email đã được xác minh');
    await page.getByLabel('Email', { exact: true }).fill(email);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('OriginalPassword42!');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('button', { name: 'Tài khoản và bảo mật', exact: true }).click();
    await expect(page.getByText('Thiết bị hiện tại', { exact: true })).toBeVisible();

    const second = await browser.newContext();
    const other = await second.newPage();
    try {
        await other.goto(process.env.TEST_BASE_URL!);
        await other.getByLabel('Email', { exact: true }).fill(email);
        await other.getByLabel('Mật khẩu', { exact: true }).fill('OriginalPassword42!');
        await other.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
        await expect(other.getByRole('button', { name: 'Tài khoản và bảo mật', exact: true })).toBeVisible();
        await page.getByRole('button', { name: 'Đăng xuất thiết bị khác', exact: true }).click();
        expect((await second.request.get(process.env.TEST_BASE_URL + '/api/auth/me')).status()).toBe(401);
    } finally { await second.close(); }

    await page.getByLabel('Mật khẩu hiện tại', { exact: true }).fill('OriginalPassword42!');
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill('ChangedPassword42!');
    await page.getByLabel('Nhập lại mật khẩu mới', { exact: true }).fill('ChangedPassword42!');
    await page.getByRole('button', { name: 'Đổi mật khẩu', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Đã đổi mật khẩu');
    // Account-wide cooldown is expected. This test advances the wait instead of disabling it.
    await page.getByRole('button', { name: 'Quên mật khẩu?', exact: true }).click();
    await page.getByLabel('Email', { exact: true }).fill(email);
    await page.waitForTimeout(31000);
    await page.getByRole('button', { name: 'Gửi liên kết khôi phục', exact: true }).click();
    const reset = await emailToken(request, email, 'reset-password');
    await page.goto('/#reset-password=' + reset);
    await page.getByLabel('Mật khẩu mới', { exact: true }).fill('RecoveredPassword42!');
    await page.getByLabel('Nhập lại mật khẩu', { exact: true }).fill('RecoveredPassword42!');
    await page.getByRole('button', { name: 'Lưu mật khẩu mới', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Đã đặt lại mật khẩu');
    await page.getByLabel('Email', { exact: true }).fill(email);
    await page.getByLabel('Mật khẩu', { exact: true }).fill('RecoveredPassword42!');
    await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await page.getByRole('button', { name: 'Tài khoản và bảo mật', exact: true }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBeFalsy();
    await page.screenshot({ path: '../logs/evaluation/accounts-e2e/account-mobile.png', fullPage: true });
    await page.getByRole('button', { name: 'Đăng xuất tất cả thiết bị', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Đăng nhập', exact: true })).toBeVisible();
});
