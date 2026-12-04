import type { PerfIndexVersion } from "@/api/module_perf/index";

/**
 * 版本差异（OpenMetadata 风格 fieldsAdded / fieldsUpdated / fieldsDeleted）。
 *
 * 后端 P3.2 起在版本行写入 diff；存量版本没有 diff 时，退化为按
 * `before_snapshot` / `snapshot` 逐字段比对，保证历史版本同样可读。
 */
export type VersionFieldChange = "added" | "updated" | "deleted";

export interface VersionDiffItem {
  key: string;
  change: VersionFieldChange;
  before: unknown;
  after: unknown;
}

/** 每次快照都会变化的采集时间与版本号，不进入字段差异 */
const IGNORED_KEYS = new Set(["capturedAt", "version"]);

type VersionLike = Pick<PerfIndexVersion, "diff" | "before_snapshot" | "snapshot">;

interface RawDiffField {
  name?: unknown;
  oldValue?: unknown;
  newValue?: unknown;
}

function asFieldList(value: unknown): RawDiffField[] {
  return Array.isArray(value) ? (value as RawDiffField[]) : [];
}

function hasDiffPayload(diff: Record<string, unknown>): boolean {
  return ["fieldsAdded", "fieldsUpdated", "fieldsDeleted"].some((key) => key in diff);
}

function sameValue(left: unknown, right: unknown): boolean {
  if (left === right) return true;
  if (
    Array.isArray(left) ||
    Array.isArray(right) ||
    (left && right && typeof left === "object" && typeof right === "object")
  ) {
    return JSON.stringify(left) === JSON.stringify(right);
  }
  return false;
}

export function buildVersionDiff(version: VersionLike): VersionDiffItem[] {
  const diff = version.diff as Record<string, unknown> | null | undefined;
  if (diff && typeof diff === "object" && hasDiffPayload(diff)) {
    const items: VersionDiffItem[] = [];
    const isValidField = (field: RawDiffField): field is RawDiffField & { name: string } =>
      typeof field.name === "string" && !!field.name && !IGNORED_KEYS.has(field.name);
    for (const field of asFieldList(diff.fieldsAdded)) {
      if (isValidField(field)) {
        items.push({ key: field.name, change: "added", before: undefined, after: field.newValue });
      }
    }
    for (const field of asFieldList(diff.fieldsUpdated)) {
      if (isValidField(field)) {
        items.push({
          key: field.name,
          change: "updated",
          before: field.oldValue,
          after: field.newValue,
        });
      }
    }
    for (const field of asFieldList(diff.fieldsDeleted)) {
      if (isValidField(field)) {
        items.push({
          key: field.name,
          change: "deleted",
          before: field.oldValue,
          after: undefined,
        });
      }
    }
    return items;
  }

  const before = version.before_snapshot;
  if (!before) return [];
  const after = version.snapshot ?? {};
  const keys = [...new Set([...Object.keys(before), ...Object.keys(after)])]
    .filter((key) => !IGNORED_KEYS.has(key))
    .sort();
  const items: VersionDiffItem[] = [];
  for (const key of keys) {
    const inBefore = key in before;
    const inAfter = key in after;
    if (!inBefore) {
      items.push({ key, change: "added", before: undefined, after: after[key] });
    } else if (!inAfter) {
      items.push({ key, change: "deleted", before: before[key], after: undefined });
    } else if (!sameValue(before[key], after[key])) {
      items.push({ key, change: "updated", before: before[key], after: after[key] });
    }
  }
  return items;
}

/** 快照展示值：空值统一为 —，数组按顿号拼接，对象序列化 */
export function formatVersionValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) {
    return value.length ? value.map((item) => String(item)).join("、") : "—";
  }
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
