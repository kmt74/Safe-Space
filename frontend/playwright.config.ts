import { defineConfig } from '@playwright/test';
export default defineConfig({
  webServer:
    process.env.PLAYWRIGHT_START_SERVER === '1'
      ? {
          command: 'npm run dev -- --port 15173 --strictPort',
          url: 'http://127.0.0.1:15173',
          reuseExistingServer: !process.env.CI,
        }
      : undefined,
  testDir: './e2e',
  workers: 1,
  use: {
    baseURL: process.env.TEST_BASE_URL || 'http://127.0.0.1:5173',
    headless: true,
    channel: process.env.PLAYWRIGHT_CHANNEL,
  },
  timeout: 45000,
});
