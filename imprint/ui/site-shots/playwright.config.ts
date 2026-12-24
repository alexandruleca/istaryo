import { defineConfig } from '@playwright/test';

// The website's screenshots, taken by scripts/site-shots.py, which serves the
// demo workspace and names its address here. Not part of the test suite.
export default defineConfig({
  testDir: '.',
  outputDir: '../test-results/site-shots',
  fullyParallel: true,
  workers: 3,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: 'list',
  use: { baseURL: process.env.SITE_SHOTS_URL, headless: true, locale: 'en-US', timezoneId: 'UTC', trace: 'retain-on-failure' },
});
