/**
 * 用一次性访问令牌生成 Playwright storageState，供 perf-probe 复用。
 *
 * 令牌只从 600 权限文件读取，脚本不打印令牌内容。
 *   node playwright/perf-auth.mjs --name=manual
 */
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const args = Object.fromEntries(
  process.argv.slice(2).map((item) => {
    const [key, ...rest] = item.replace(/^--/, "").split("=");
    return [key, rest.join("=") || true];
  })
);
const name = args.name ?? "manual";
const tokenFile = args.token ?? "/tmp/pf-access-token";
const token = readFileSync(tokenFile, "utf8").trim();
if (!token || token.split(".").length !== 3) {
  console.error("令牌文件为空或格式不正确。");
  process.exit(1);
}
const base = process.env.E2E_BASE_URL ?? "http://127.0.0.1:5180";
const state = {
  cookies: [],
  origins: [
    {
      origin: new URL(base).origin,
      localStorage: [
        { name: "access_token", value: token },
        { name: "remember_me", value: "true" },
      ],
    },
  ],
};
const outDir = resolve(here, ".auth");
mkdirSync(outDir, { recursive: true });
const outFile = resolve(outDir, `${name}.json`);
writeFileSync(outFile, JSON.stringify(state), { mode: 0o600 });
console.log(`已写入 ${outFile}`);
