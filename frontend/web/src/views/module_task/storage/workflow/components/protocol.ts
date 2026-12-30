/**
 * 存储协议展示工具：颜色 / 标签
 * 供画布节点、节点配置面板、节点面板统一使用，避免三处重复定义。
 */
import { $t } from "@/locales";

export const PROTOCOL_COLOR: Record<string, string> = {
  local: "var(--vi-success)",
  ftp: "var(--vi-brand-teal)",
  ftps: "var(--vi-brand-teal)",
  sftp: "var(--vi-brand-teal)",
  s3: "var(--vi-brand-orange)",
  oss: "var(--vi-brand-orange)",
  obs: "var(--vi-brand-orange)",
  cos: "var(--vi-brand-orange)",
};

export const PROTOCOL_LABEL: Record<string, string> = {
  ftp: "FTP",
  ftps: "FTPS",
  sftp: "SFTP",
  s3: "S3",
  oss: "OSS",
  obs: "OBS",
  cos: "COS",
};

/** 协议主题色（未知协议回退灰色） */
export function protocolColor(protocol?: string): string {
  return PROTOCOL_COLOR[(protocol || "").toLowerCase()] || "var(--vi-ink-3)";
}

/** 协议中文标签（未知协议原样返回大写） */
export function protocolLabel(protocol?: string): string {
  const p = (protocol || "").toLowerCase();
  if (p === "local") return $t("module_task.workflow.protocol.local");
  return PROTOCOL_LABEL[p] || p || $t("module_task.workflow.protocol.storage");
}

/** 协议标签 + 主机地址 */
export function protocolText(protocol?: string, host?: string): string {
  const label = protocolLabel(protocol);
  return host ? `${label} · ${host}` : label;
}
