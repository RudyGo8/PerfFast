import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export interface Account {
  username: string;
  password: string;
  identityKey: string;
}

export const authDirectory = fileURLToPath(new URL("./.auth/", import.meta.url));

export function readAccounts(): Record<string, Account> {
  const path =
    process.env.E2E_ACCOUNTS_FILE ??
    fileURLToPath(new URL("./.auth/accounts.json", import.meta.url));
  let data: unknown;
  try {
    data = JSON.parse(readFileSync(path, "utf8"));
  } catch {
    // 某些 Node 版本的 JSON 解析错误包含原文，避免把凭证带进错误信息。
    throw new Error(
      "无法读取 E2E 账号配置。请设置 E2E_ACCOUNTS_FILE 或创建 playwright/.auth/accounts.json。"
    );
  }
  if (!data || typeof data !== "object" || Array.isArray(data) || !Object.keys(data).length) {
    throw new Error("E2E 账号配置必须包含至少一个角色。");
  }

  for (const [name, account] of Object.entries(data)) {
    if (
      !/^[a-z][a-z0-9_-]*$/.test(name) ||
      !account ||
      ![account.username, account.password, account.identityKey].every(
        (value) => typeof value === "string" && value.trim()
      )
    ) {
      throw new Error(
        "E2E 角色名仅使用小写字母、数字、连字符或下划线，且需要用户名、密码和身份键。"
      );
    }
  }
  return data as Record<string, Account>;
}
