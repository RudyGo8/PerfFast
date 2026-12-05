import { defineConfig, devices } from "@playwright/test";
import { readAccounts } from "./playwright/accounts";

const baseURL = new URL(process.env.E2E_BASE_URL ?? "http://127.0.0.1:5180");
if (
  !["http:", "https:"].includes(baseURL.protocol) ||
  !["127.0.0.1", "localhost", "[::1]"].includes(baseURL.hostname) ||
  baseURL.username ||
  baseURL.password ||
  baseURL.href !== `${baseURL.origin}/`
) {
  throw new Error("E2E_BASE_URL 必须是本地回环地址的 origin。");
}

export default defineConfig({
  testDir: "./playwright",
  reporter: "line",
  timeout: 60_000,
  use: {
    ...devices["Desktop Chrome"],
    baseURL: baseURL.origin,
    serviceWorkers: "block",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  projects: Object.keys(readAccounts()).map((name) => ({ name })),
});
