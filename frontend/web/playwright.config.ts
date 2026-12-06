import { defineConfig, devices } from "@playwright/test";
import { readAccounts, resolveBaseURL } from "./playwright/accounts";

const baseURL = resolveBaseURL();

export default defineConfig({
  testDir: "./playwright",
  reporter: "line",
  timeout: 60_000,
  // 同一账号的测试上下文复用一个持久化会话；后端把并发使用旧 refresh token 视为重放并撤销会话，
  // 因此默认串行，确需并行时用 E2E_WORKERS 显式放开。
  workers: Number(process.env.E2E_WORKERS ?? 1),
  use: {
    ...devices["Desktop Chrome"],
    // 浏览器通道：默认内置 Chromium；E2E_BROWSER_CHANNEL=msedge 时改用系统 Edge
    channel: process.env.E2E_BROWSER_CHANNEL || undefined,
    baseURL: baseURL.origin,
    serviceWorkers: "block",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  projects: Object.keys(readAccounts()).map((name) => ({ name })),
});
