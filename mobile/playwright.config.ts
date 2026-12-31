import { defineConfig, devices } from "@playwright/test";

/** Tests the web version of the phone app against a real API, with a camera made of a canvas. */
export default defineConfig({
  testDir: "e2e",
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    ...devices["Pixel 7"],
    // The phone emulation comes with Chromium. This uses the Chrome that's installed.
    channel: "chrome",
    baseURL: "http://localhost:8090",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "node e2e/serve.mjs",
    url: "http://localhost:8090",
    reuseExistingServer: !process.env.CI,
  },
});
