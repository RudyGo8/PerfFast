import { $t } from "@/locales";

/**
 * 表单类型枚举
 */
export const FormTypeEnum: Record<string, OptionType> = {
  INPUT: { value: 1, label: $t("shared.enums.formType.input") },
  SELECT: { value: 2, label: $t("shared.enums.formType.select") },
  RADIO: { value: 3, label: $t("shared.enums.formType.radio") },
  CHECK_BOX: { value: 4, label: $t("shared.enums.formType.checkbox") },
  INPUT_NUMBER: { value: 5, label: $t("shared.enums.formType.inputNumber") },
  SWITCH: { value: 6, label: $t("shared.enums.formType.switch") },
  TEXT_AREA: { value: 7, label: $t("shared.enums.formType.textarea") },
  DATE: { value: 8, label: $t("shared.enums.formType.date") },
  DATE_TIME: { value: 9, label: $t("shared.enums.formType.dateTime") },
  HIDDEN: { value: 10, label: $t("shared.enums.formType.hidden") },
};
