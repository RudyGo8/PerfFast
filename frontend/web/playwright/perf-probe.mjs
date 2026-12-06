/**
 * 页面性能探针：复用 playwright/.auth/<role>.json 登录态，逐页采集
 * 冷启动 / 二次进入 / 菜单切换 的请求数、重复请求、响应体积、
 * 长任务、DOM 节点数与 JS 堆，输出 JSON 供审计报告量化对比。
 *
 * 用法：
 *   node playwright/perf-probe.mjs --role=head --tag=before [--pages=/path/pages.json] [--only=map,target]
 *
 * 只读：不点击删除/提交类按钮，不修改业务数据。
 */
import { chromium } from "@playwright/test";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const authDir = resolve(here, ".auth");
const outDir = resolve(here, ".perf");

const args = Object.fromEntries(
  process.argv.slice(2).map((item) => {
    const [key, ...rest] = item.replace(/^--/, "").split("=");
    return [key, rest.join("=") || true];
  })
);
const BASE = process.env.E2E_BASE_URL ?? "http://127.0.0.1:5180";
const role = args.role ?? "head";
const tag = args.tag ?? "run";
const only = args.only ? String(args.only).split(",") : null;
const repeat = Math.max(1, Number(args.repeat ?? 1));
const pagesFile = args.pages ? String(args.pages) : resolve(here, "perf-pages.json");
const pages = JSON.parse(readFileSync(pagesFile, "utf8")).filter(
  (item) => !only || only.includes(item.name)
);
const storageState = resolve(authDir, `${role}.json`);
mkdirSync(outDir, { recursive: true });

const IDLE_MS = 500; // 连续 500ms 没有新请求视为网络空闲
const MAX_WAIT_MS = 25_000;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 最近秩百分位；样本为空返回 null */
function percentile(values, p) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(p * sorted.length) - 1))];
}

async function snapshot(page) {
  return page.evaluate(() => {
    const nav = performance.getEntriesByType("navigation")[0];
    const paints = Object.fromEntries(
      performance.getEntriesByType("paint").map((entry) => [entry.name, entry.startTime])
    );
    const longTasks = window.__perfLongTasks ?? [];
    return {
      now: performance.now(),
      domContentLoaded: nav?.domContentLoadedEventEnd ?? null,
      loadEvent: nav?.loadEventEnd ?? null,
      responseEnd: nav?.responseEnd ?? null,
      firstPaint: paints["first-paint"] ?? null,
      firstContentfulPaint: paints["first-contentful-paint"] ?? null,
      domNodes: document.getElementsByTagName("*").length,
      heapUsed: performance.memory?.usedJSHeapSize ?? null,
      longTaskCount: longTasks.length,
      longTaskTotal: longTasks.reduce((sum, item) => sum + item.dur, 0),
      longTaskMax: longTasks.reduce((max, item) => Math.max(max, item.dur), 0),
    };
  });
}

function newRecorder() {
  return { inflight: 0, lastEvent: 0, requests: [] };
}

function attachNetwork(cdp, recorder) {
  const pending = new Map();
  cdp.on("Network.requestWillBeSent", (event) => {
    const request = event.request;
    pending.set(event.requestId, {
      url: request.url,
      method: request.method,
      start: event.timestamp * 1000,
      type: event.type,
      status: null,
      ttfb: null,
      duration: null,
      encoded: 0,
    });
    recorder.inflight += 1;
    recorder.lastEvent = Date.now();
  });
  cdp.on("Network.responseReceived", (event) => {
    const entry = pending.get(event.requestId);
    if (!entry) return;
    entry.status = event.response.status;
    entry.type = event.type ?? entry.type;
    entry.ttfb = event.response.timing?.receiveHeadersEnd ?? null;
    recorder.lastEvent = Date.now();
  });
  cdp.on("Network.loadingFinished", (event) => {
    const entry = pending.get(event.requestId);
    if (entry) {
      entry.encoded = event.encodedDataLength ?? 0;
      entry.end = event.timestamp * 1000;
      entry.duration = entry.end - entry.start;
      recorder.requests.push(entry);
      pending.delete(event.requestId);
    }
    recorder.inflight = Math.max(0, recorder.inflight - 1);
    recorder.lastEvent = Date.now();
  });
  cdp.on("Network.loadingFailed", (event) => {
    const entry = pending.get(event.requestId);
    if (entry) {
      entry.failed = event.errorText;
      recorder.requests.push(entry);
      pending.delete(event.requestId);
    }
    recorder.inflight = Math.max(0, recorder.inflight - 1);
    recorder.lastEvent = Date.now();
  });
}

async function waitIdle(recorder, timeout = MAX_WAIT_MS) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (recorder.inflight === 0 && Date.now() - recorder.lastEvent >= IDLE_MS) return true;
    await sleep(100);
  }
  return false;
}

/** 只统计业务 API（/api/v1/），资源请求单独汇总 */
function summarizeRequests(requests) {
  const api = requests.filter((item) => item.url.includes("/api/v1/"));
  const assets = requests.filter((item) => !item.url.includes("/api/v1/"));
  const keyOf = (item) => {
    const url = new URL(item.url);
    return `${item.method} ${url.pathname}${url.search}`;
  };
  const seen = new Map();
  for (const item of api) {
    const key = keyOf(item);
    seen.set(key, (seen.get(key) ?? 0) + 1);
  }
  const duplicates = [...seen.entries()]
    .filter(([, count]) => count > 1)
    .map(([key, count]) => ({ key, count }));
  const slowest = [...api]
    .sort((a, b) => (b.duration ?? 0) - (a.duration ?? 0))
    .slice(0, 5)
    .map((item) => ({
      key: keyOf(item),
      status: item.status,
      ms: Math.round(item.duration ?? 0),
      kb: Math.round((item.encoded ?? 0) / 102.4) / 10,
      ttfb: Math.round(item.ttfb ?? 0),
    }));
  const byEndpoint = {};
  for (const item of api) {
    const url = new URL(item.url);
    const key = `${item.method} ${url.pathname}`;
    const bucket = (byEndpoint[key] ??= { count: 0, totalMs: 0, totalKb: 0 });
    bucket.count += 1;
    bucket.totalMs += item.duration ?? 0;
    bucket.totalKb += (item.encoded ?? 0) / 1024;
  }
  for (const bucket of Object.values(byEndpoint)) {
    bucket.avgMs = Math.round(bucket.totalMs / bucket.count);
    bucket.totalMs = Math.round(bucket.totalMs);
    bucket.totalKb = Math.round(bucket.totalKb * 10) / 10;
  }
  return {
    apiCount: api.length,
    apiTotalMs: Math.round(api.reduce((sum, item) => sum + (item.duration ?? 0), 0)),
    apiBytes: api.reduce((sum, item) => sum + (item.encoded ?? 0), 0),
    apiMaxMs: Math.round(Math.max(0, ...api.map((item) => item.duration ?? 0))),
    assetCount: assets.length,
    assetBytes: assets.reduce((sum, item) => sum + (item.encoded ?? 0), 0),
    duplicates,
    slowest,
    byEndpoint,
  };
}

/** 页面主内容可操作：加载遮罩消失且表格/树/空态已出现 */
async function waitReady(page, timeout = 15_000) {
  await page
    .waitForFunction(
      () => {
        const visible = (el) =>
          el instanceof HTMLElement &&
          el.offsetParent !== null &&
          el.getBoundingClientRect().height > 0;
        const masks = Array.from(document.querySelectorAll(".el-loading-mask")).some(visible);
        if (masks) return false;
        return Boolean(
          document.querySelector(
            ".el-table__row, .vue-flow__node, .workbench-section, .el-descriptions__body, .el-empty, .entry-grid"
          )
        );
      },
      { timeout }
    )
    .catch(() => {});
}

async function measure(page, recorder, label, action, options = {}) {
  recorder.requests = [];
  recorder.inflight = 0;
  recorder.lastEvent = Date.now();
  const started = Date.now();
  if (action) await action();
  // 可操作时间：主内容渲染完成（不等网络空闲）；网络空闲另行统计
  let interactiveMs = null;
  if (options.ready) {
    await waitReady(page);
    interactiveMs = await page.evaluate(() => performance.now());
  }
  const idle = await waitIdle(recorder);
  await page.evaluate(
    () =>
      new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))
  );
  const metrics = await snapshot(page);
  const requests = recorder.requests;
  return {
    label,
    idle,
    wallMs: Date.now() - started,
    interactiveMs: interactiveMs == null ? null : Math.round(interactiveMs),
    ...metrics,
    ...summarizeRequests(requests),
    requests: requests.map((item) => ({
      method: item.method,
      url: item.url.replace(BASE, ""),
      status: item.status,
      ms: Math.round(item.duration ?? 0),
      kb: Math.round((item.encoded ?? 0) / 102.4) / 10,
      ttfb: Math.round(item.ttfb ?? 0),
      type: item.type,
    })),
  };
}

async function main() {
  const browser = await chromium.launch();
  const results = [];
  const context = await browser.newContext({
    storageState,
    baseURL: BASE,
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    serviceWorkers: "block",
  });
  const page = await context.newPage();
  await page.addInitScript(() => {
    window.__perfLongTasks = [];
    try {
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          window.__perfLongTasks.push({ start: entry.startTime, dur: entry.duration });
        }
      }).observe({ type: "longtask", buffered: true });
    } catch {
      /* 浏览器不支持 longtask 时忽略 */
    }
  });
  const cdp = await context.newCDPSession(page);
  await cdp.send("Network.enable");
  const recorder = newRecorder();
  attachNetwork(cdp, recorder);
  const consoleErrors = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text().slice(0, 300));
  });

  // 先打开一次首页，加载应用壳与动态路由，后续按页面测业务数据
  recorder.inflight = 0;
  recorder.lastEvent = Date.now();
  await page.goto(`${BASE}/#/dashboard`, { waitUntil: "domcontentloaded" });
  await waitIdle(recorder);
  console.log(`[warmup] ${role} 应用壳就绪`);

  for (const item of pages) {
    const target = `${BASE}/#${item.path}`;
    const entry = {
      name: item.name,
      path: item.path,
      role,
      startedAt: new Date().toISOString(),
      startedAtMs: Date.now(),
    };
    let coldPage;
    let coldRecorder;
    try {
      // 冷启动：每个 run 新开标签页（全新文档），重复 N 次取 P50/P95。
      // Vite 有时在页面加载后推送一次 full-reload，导致整页请求翻倍；检测到多份
      // Document 请求就重测，保证每次采样都是单次文档加载。
      entry.coldRuns = [];
      for (let run = 0; run < repeat; run += 1) {
        for (let attempt = 1; attempt <= 3; attempt += 1) {
          coldPage = await context.newPage();
          const coldCdp = await context.newCDPSession(coldPage);
          await coldCdp.send("Network.enable");
          coldRecorder = newRecorder();
          attachNetwork(coldCdp, coldRecorder);
          await coldPage.addInitScript(() => {
            window.__perfLongTasks = [];
            try {
              new PerformanceObserver((list) => {
                for (const entry of list.getEntries()) {
                  window.__perfLongTasks.push({ start: entry.startTime, dur: entry.duration });
                }
              }).observe({ type: "longtask", buffered: true });
            } catch {
              /* noop */
            }
          });
          const coldErrors = [];
          coldPage.on("console", (msg) => {
            if (msg.type() === "error") coldErrors.push(msg.text().slice(0, 300));
          });
          const cold = await measure(
            coldPage,
            coldRecorder,
            "cold",
            () => coldPage.goto(target, { waitUntil: "domcontentloaded" }),
            { ready: true }
          );
          cold.consoleErrors = coldErrors;
          const documents = cold.requests.filter((item) => item.type === "Document").length;
          if (documents > 1) {
            await coldPage.close();
            coldPage = undefined;
            await sleep(1000);
            continue;
          }
          entry.attempts = attempt;
          entry.coldRuns.push(cold);
          break;
        }
        if (!coldPage) throw new Error("页面被反复重载，冷启动测量不可用");
        if (run < repeat - 1) {
          await coldPage.close();
          coldPage = undefined;
        }
      }
      if (!coldPage) throw new Error("冷启动采样失败");
      entry.cold = entry.coldRuns[entry.coldRuns.length - 1];
      const values = (key) =>
        entry.coldRuns.map((run) => run[key]).filter((value) => typeof value === "number");
      entry.summary = {
        runs: entry.coldRuns.length,
        interactive: {
          p50: percentile(values("interactiveMs"), 0.5),
          p95: percentile(values("interactiveMs"), 0.95),
        },
        idle: {
          p50: percentile(values("wallMs"), 0.5),
          p95: percentile(values("wallMs"), 0.95),
        },
        apiCount: {
          p50: percentile(values("apiCount"), 0.5),
          p95: percentile(values("apiCount"), 0.95),
        },
      };

      // 二次进入：先切到另一个页面，再切回当前页面，观察 KeepAlive 是否复用数据
      const visit = async (hash) => {
        await coldPage.evaluate((h) => {
          window.location.hash = h;
        }, hash);
        await coldPage
          .waitForFunction((h) => window.location.hash === h, hash, { timeout: 5000 })
          .catch(() => {});
      };
      const away = item.path === "/system/notice" ? "#/system/version/list" : "#/system/notice";
      await visit(away);
      await sleep(600);
      await waitIdle(coldRecorder, 8000);
      entry.reentry = await measure(coldPage, coldRecorder, "reentry", () =>
        visit(`#${item.path}`)
      );

      // 菜单切换：再切走一次后切回，记录重复进入的请求模式
      const awayAgain =
        item.path === "/system/version/list" ? "#/system/notice" : "#/system/version/list";
      await visit(awayAgain);
      await sleep(600);
      await waitIdle(coldRecorder, 8000);
      entry.reenter = await measure(coldPage, coldRecorder, "reenter", () =>
        visit(`#${item.path}`)
      );

      // 交互探针：分页（如存在且可用）
      const next = coldPage.locator(".el-pagination .btn-next:not([disabled])").first();
      if (await next.count()) {
        try {
          entry.pagination = await measure(coldPage, coldRecorder, "pagination", () =>
            next.click()
          );
        } catch (error) {
          entry.pagination = { error: String(error).slice(0, 200) };
        }
      }
      // 详情抽屉：优先点「详情」按钮
      const detail = coldPage.getByRole("button", { name: /^(详情|查看|Detail)$/ }).first();
      if (await detail.count()) {
        try {
          entry.drawer = await measure(coldPage, coldRecorder, "drawer", () => detail.click());
          await coldPage.keyboard.press("Escape");
          await sleep(400);
        } catch (error) {
          entry.drawer = { error: String(error).slice(0, 200) };
        }
      }
      await coldPage.close();
    } catch (error) {
      entry.error = String(error?.stack ?? error).slice(0, 500);
      if (coldPage) await coldPage.close().catch(() => {});
    }
    entry.endedAt = new Date().toISOString();
    entry.endedAtMs = Date.now();
    results.push(entry);
    const cold = entry.cold ?? {};
    const summary = entry.summary ?? {};
    console.log(
      `[${tag}] ${item.name} interactive=${summary.interactive?.p50 ?? "-"}/${summary.interactive?.p95 ?? "-"}ms ` +
        `idle=${summary.idle?.p50 ?? "-"}/${summary.idle?.p95 ?? "-"}ms ` +
        `api=${summary.apiCount?.p50 ?? cold.apiCount ?? "-"} dup=${cold.duplicates?.length ?? "-"} ` +
        `reentry=${entry.reentry?.apiCount ?? "-"} ${entry.error ? "ERROR" : ""}`
    );
  }

  await browser.close();
  const outFile = resolve(outDir, `${tag}-${role}.json`);
  writeFileSync(
    outFile,
    JSON.stringify({ tag, role, base: BASE, at: new Date().toISOString(), results }, null, 2)
  );
  console.log(
    `已写入 ${outFile}；页面 ${results.length} 个，控制台错误 ${consoleErrors.length} 条`
  );
}

await main();
