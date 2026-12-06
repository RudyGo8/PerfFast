/** 重点接口重复计时（只读 GET）。令牌从 storageState 读取，不输出。 */
import { readFileSync } from "node:fs";

const role = process.argv[2] ?? "super";
const iterations = Number(process.argv[3] ?? 10);
const state = JSON.parse(readFileSync(new URL(`./.auth/${role}.json`, import.meta.url), "utf8"));
const token = state.origins?.[0]?.localStorage?.find((item) => item.name === "access_token")?.value;
const base = process.env.API_BASE ?? "http://127.0.0.1:8001";
const headers = { Authorization: `Bearer ${token}` };

const endpoints = [
  "/api/v1/system/auth/captcha/get",
  "/api/v1/system/user/current/info",
  "/api/v1/perf/user/identity/options",
  "/api/v1/system/notice/available",
  "/api/v1/perf/dashboard",
  "/api/v1/perf/strategy/dashboard?level=full&include_options=true",
  "/api/v1/perf/strategy/tree?level=full&quarter=year",
  "/api/v1/perf/contract/options",
  "/api/v1/perf/review/options?period_code=26H2",
  "/api/v1/perf/review/cross-review/dept?period_code=26H2",
  "/api/v1/perf/summary/list?period_code=26H2&page_no=1&page_size=20",
  "/api/v1/perf/summary/stats?period_code=26H2",
  "/api/v1/perf/data-center/status",
  "/api/v1/perf/data-center/quality/summary",
];

const stats = [];
for (const path of endpoints) {
  const times = [];
  let bytes = 0;
  for (let i = 0; i < iterations; i += 1) {
    const t0 = performance.now();
    try {
      const response = await fetch(`${base}${path}`, { headers });
      bytes = (await response.arrayBuffer()).byteLength;
      times.push(performance.now() - t0);
    } catch {
      times.push(-1);
    }
  }
  const ok = times.filter((value) => value >= 0).sort((a, b) => a - b);
  const pick = (p) => ok[Math.min(ok.length - 1, Math.floor(ok.length * p))] ?? -1;
  stats.push({
    path,
    n: ok.length,
    min: Math.round(ok[0] ?? -1),
    median: Math.round(pick(0.5)),
    p95: Math.round(pick(0.95)),
    max: Math.round(ok[ok.length - 1] ?? -1),
    kb: Math.round(bytes / 102.4) / 10,
  });
  const row = stats[stats.length - 1];
  console.log(
    `${row.median.toString().padStart(4)}ms med ${row.p95.toString().padStart(4)}ms p95 ` +
      `${row.kb.toString().padStart(6)}KB  ${path}`
  );
}
