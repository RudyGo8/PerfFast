/**
 * AI 智能填充的纯逻辑：把模型草稿转成可采纳字段，并判断哪些字段属于人工内容。
 * 指标新增弹窗与合约自主新增共用，避免两套采纳规则漂移。
 */

export interface AiDraftAssistField {
  key: string;
  label: string;
  /** 展示格式化；只影响「当前/建议」的展示，不改变真正写入表单的值 */
  format?: (value: unknown) => string;
}

export interface AiDraftAssistResult {
  draft: object;
  basis_name?: string;
  reason?: string;
  warnings?: string[];
  model?: string;
}

export interface AiDraftFieldRow {
  key: string;
  label: string;
  current: string;
  suggested: string;
  suggestedRaw: unknown;
  edited: boolean;
  adopted: boolean;
}

export function hasAiValue(value: unknown): boolean {
  return value !== null && value !== undefined && String(value).trim() !== "";
}

export function formatAiValue(field: AiDraftAssistField, value: unknown): string {
  if (!hasAiValue(value)) return "";
  return field.format ? field.format(value) : String(value);
}

/**
 * 生成待采纳字段。
 * `edited` 只标记真正的人工内容：当前值非空、与建议不同，且不等于打开弹窗时的默认值。
 * 这样系统预选的默认类型/属性不会拦住 AI 建议，但用户亲手填写的内容不会被覆盖。
 */
export function buildAiDraftRows(
  result: AiDraftAssistResult | null,
  values: object,
  initialValues: object | undefined,
  fields: AiDraftAssistField[],
  adopted: Record<string, unknown>
): AiDraftFieldRow[] {
  if (!result) return [];
  const draft = result.draft as Record<string, unknown>;
  const currentRecord = values as Record<string, unknown>;
  const initialRecord = (initialValues ?? {}) as Record<string, unknown>;
  return fields.flatMap((field) => {
    const suggestedRaw = draft[field.key];
    if (!hasAiValue(suggestedRaw)) return [];
    const suggested = formatAiValue(field, suggestedRaw);
    if (!suggested) return [];
    const currentRaw = currentRecord[field.key];
    const current = formatAiValue(field, currentRaw);
    const initialRaw = initialRecord[field.key];
    const userFilled =
      hasAiValue(currentRaw) &&
      String(currentRaw) !== String(suggestedRaw) &&
      (!initialValues || String(currentRaw) !== String(initialRaw));
    return [
      {
        key: field.key,
        label: field.label,
        current,
        suggested,
        suggestedRaw,
        edited: userFilled,
        adopted: field.key in adopted,
      },
    ];
  });
}

/** 自动填充只处理未被人工改写的字段；人工内容留给用户逐项确认。 */
export function autoAdoptAiKeys(rows: AiDraftFieldRow[]): string[] {
  return rows.filter((row) => !row.adopted && !row.edited).map((row) => row.key);
}
