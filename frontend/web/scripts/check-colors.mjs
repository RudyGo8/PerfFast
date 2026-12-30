// 迈金 VI 色值门禁：页面与组件只允许消费语义 Token（var(--vi-*) 等），不得写原始色值。
// 用法：pnpm lint:color
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const ROOT = process.cwd();
const SCAN_DIRS = ["src/views", "src/components", "src/layouts"];
const EXTENSIONS = [".vue", ".ts", ".scss", ".css"];

// 例外文件：需要保留具体颜色值才能工作的场景（原始 SVG 素材色键、头像玻璃高光、画布水印、飞书品牌图标、节日礼花）。
const ALLOWED_FILES = new Set([
  "src/components/base/fa-theme-svg/index.vue",
  "src/components/ai-agent/AgentAvatar.vue",
  "src/components/media/fa-cutter-img/index.vue",
  "src/views/module_system/auth/login/components/forms/FaLoginAccountForm.vue",
  "src/layouts/fa-fireworks-effect/index.vue",
]);

const HEX_PATTERN = /#[0-9a-fA-F]{3,8}(?![0-9a-zA-Z_-])/g;
const RGB_PATTERN = /(?:rgba?|hsla?)\(([^)]*)\)/g;

function stripComments(source) {
  return source
    .replace(/<!--[\s\S]*?-->/g, (m) => m.replace(/[^\n]/g, " "))
    .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, " "))
    .replace(/(^|[^:])\/\/[^\n]*/g, (m, p) => p + " ".repeat(m.length - p.length));
}

/** 中性色（黑/白/灰与等通道 rgba）允许用于阴影、遮罩与叠层。 */
function isNeutralColor(inner) {
  if (inner.includes("var(")) return true;
  const numbers = (inner.match(/\d*\.?\d+/g) ?? []).slice(0, 3).map(Number);
  if (numbers.length < 3) return true;
  return numbers[1] === numbers[0] && numbers[2] === numbers[0];
}

function walk(dir, files = []) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (entry === "__tests__" || entry === "node_modules") continue;
      walk(full, files);
    } else {
      files.push(full);
    }
  }
  return files;
}

const violations = [];

for (const dir of SCAN_DIRS) {
  for (const file of walk(join(ROOT, dir))) {
    if (file.endsWith(".spec.ts")) continue;
    if (!EXTENSIONS.some((ext) => file.endsWith(ext))) continue;
    const rel = relative(ROOT, file).replace(/\\/g, "/");
    if (ALLOWED_FILES.has(rel)) continue;

    const lines = stripComments(readFileSync(file, "utf8")).split("\n");
    lines.forEach((line, index) => {
      for (const match of line.matchAll(HEX_PATTERN)) {
        violations.push(`${rel}:${index + 1}  ${match[0]}`);
      }
      for (const match of line.matchAll(RGB_PATTERN)) {
        if (!isNeutralColor(match[1])) {
          violations.push(`${rel}:${index + 1}  ${match[0]}`);
        }
      }
    });
  }
}

if (violations.length > 0) {
  console.error(
    `发现 ${violations.length} 处原始色值，请改用 styles/_magene-vi-theme.scss 中的语义 Token：`
  );
  for (const item of violations) console.error(`  ${item}`);
  process.exit(1);
}

console.log("✓ 页面与组件未发现原始色值（全部使用 VI 语义 Token）");
