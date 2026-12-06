// Throwaway, never lands: the scripted walk of Tell it for the r9 tag and r9.1 (WALK.spec.ts).
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: /WALK\.spec\.ts$/,
  fullyParallel: true,
  retries: 0,
  expect: { timeout: 10_000 },
  outputDir: `../test-results/walk-${process.env.WALK_PART || "x"}`,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://localhost:3000",
    trace: "off",
    timezoneId: "Asia/Kolkata",
    locale: "en-IN",
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
    // Walk 7's recording row (BLD-C284): Chromium's fake microphone; the test grants it per person
    launchOptions: {
      args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
    },
  },
  projects: [{ name: "walk", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
});
