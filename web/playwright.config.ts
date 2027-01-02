import { defineConfig, devices } from '@playwright/test'

const PORT = 4532
const PAGE = process.env.PAGE // a live page to test, for example after a release

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000, // the 3D drawing is slow on a computer without a graphics card
  expect: { timeout: 20_000 },
  workers: 1, // one 3D page at a time
  forbidOnly: !!process.env.CI,
  reporter: process.env.CI ? [['list'], ['github']] : 'list',
  use: { baseURL: PAGE ?? `http://localhost:${PORT}/`, screenshot: 'only-on-failure' },
  webServer: PAGE ? undefined : { command: `npx vite preview --port ${PORT} --strictPort`, port: PORT },
  projects: [
    { name: 'chromium', use: devices['Desktop Chrome'] },
    { name: 'firefox', use: devices['Desktop Firefox'] },
    { name: 'webkit', use: devices['Desktop Safari'] },
    { name: 'phone', use: devices['iPhone 15'] },
  ],
})
