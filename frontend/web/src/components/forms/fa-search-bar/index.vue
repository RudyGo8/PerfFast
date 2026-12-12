<!-- 表格搜索组件 -->
<!-- 支持常用表单组件、自定义组件、插槽、校验、隐藏表单项 -->
<!-- 写法同 ElementPlus 官方文档组件，把属性写在 props 里面就可以了 -->
<template>
  <section
    class="fa-search-bar"
    :class="{ 'fa-card-xs': !bare, 'is-bare': bare, 'is-expanded': isExpanded }"
  >
    <ElForm
      ref="formRef"
      :model="modelValue"
      :label-position="labelPosition"
      class="search-form"
      @submit.prevent
      @keyup.enter.exact="handleSearch"
      v-bind="{ ...$attrs, class: undefined, style: undefined }"
    >
      <div class="search-fields">
        <div
          v-for="item in visibleFormItems"
          :key="item.key"
          class="search-field"
          :class="{ 'is-wide': isWideField(item) }"
        >
          <ElFormItem
            :prop="item.key"
            :label-width="
              item.label
                ? item.labelWidth || (labelWidth === 'auto' ? 'max-content' : labelWidth)
                : '0px'
            "
          >
            <template #label v-if="item.label">
              <component v-if="typeof item.label !== 'string'" :is="item.label" />
              <span v-else>{{ item.label }}</span>
            </template>
            <!-- 创建人插槽 -->
            <template v-if="item.key === 'created_id' && !$slots.created_id">
              <div class="w-full min-w-0">
                <FaUserTableSelect
                  :model-value="modelValue?.created_id == null ? undefined : modelValue.created_id"
                  @update:model-value="
                    (v: number | undefined) => {
                      modelValue['created_id'] = v;
                    }
                  "
                  @confirm-click="emitImmediateSearch"
                  @clear-click="emitImmediateSearch"
                />
              </div>
            </template>
            <!-- 更新人插槽 -->
            <template v-else-if="item.key === 'updated_id' && !$slots.updated_id">
              <div class="w-full min-w-0">
                <FaUserTableSelect
                  :model-value="modelValue?.updated_id == null ? undefined : modelValue.updated_id"
                  @update:model-value="
                    (v: number | undefined) => {
                      modelValue['updated_id'] = v;
                    }
                  "
                  @confirm-click="emitImmediateSearch"
                  @clear-click="emitImmediateSearch"
                />
              </div>
            </template>
            <template v-else>
              <slot :name="item.key" :item="item" :modelValue="modelValue">
                <component
                  :is="getComponent(item)"
                  :model-value="getFieldValue(item.key)"
                  @update:model-value="setFieldValue(item.key, $event)"
                  v-bind="getProps(item)"
                >
                  <!-- 下拉选择 -->
                  <template v-if="item.type === 'select' && getProps(item)?.options">
                    <ElOption
                      v-for="option in getProps(item).options"
                      v-bind="option"
                      :key="option.value"
                    />
                  </template>

                  <!-- 复选框组 -->
                  <template v-if="item.type === 'checkboxgroup' && getProps(item)?.options">
                    <ElCheckbox
                      v-for="option in getProps(item).options"
                      v-bind="option"
                      :key="option.value"
                    />
                  </template>

                  <!-- 单选框组 -->
                  <template v-if="item.type === 'radiogroup' && getProps(item)?.options">
                    <ElRadio
                      v-for="option in getProps(item).options"
                      v-bind="option"
                      :key="option.value"
                    />
                  </template>

                  <!-- 动态插槽支持 -->
                  <template
                    v-for="(slotFn, slotName) in getSlots(item)"
                    :key="slotName"
                    #[slotName]
                  >
                    <component :is="slotFn" />
                  </template>
                </component>
              </slot>
            </template>
          </ElFormItem>
        </div>
        <slot name="extra" />
      </div>
      <div
        v-if="showSearch || showReset || shouldShowExpandToggle || $slots.actions"
        class="action-column"
      >
        <div class="action-buttons-wrapper">
          <div class="form-buttons">
            <!-- 页面级操作（刷新、导出等），排在筛选条件右侧 -->
            <slot name="actions" />
            <ElTooltip
              v-if="showReset"
              :content="t('table.searchBar.resetTooltip')"
              placement="top"
            >
              <ElButton class="reset-button" @click="handleReset" v-ripple>
                <template #icon>
                  <Refresh />
                </template>
                {{ t("table.searchBar.reset") }}
              </ElButton>
            </ElTooltip>
            <ElTooltip
              v-if="showSearch"
              :content="t('table.searchBar.searchTooltip')"
              placement="top"
            >
              <ElButton
                type="primary"
                class="search-button"
                @click="handleSearch"
                v-ripple
                :disabled="disabledSearch"
              >
                <template #icon>
                  <Search />
                </template>
                {{ t("table.searchBar.search") }}
              </ElButton>
            </ElTooltip>
          </div>
          <div v-if="shouldShowExpandToggle" class="filter-toggle" @click="toggleExpand">
            <span>{{ expandToggleText }}</span>
            <div class="icon-wrapper">
              <ElIcon>
                <ArrowUpBold v-if="isExpanded" />
                <ArrowDownBold v-else />
              </ElIcon>
            </div>
          </div>
        </div>
      </div>
    </ElForm>
  </section>
</template>

<script setup lang="ts">
import { ArrowUpBold, ArrowDownBold, Refresh, Search } from "@element-plus/icons-vue";
import { useWindowSize, onKeyStroke } from "@vueuse/core";
import { useI18n } from "vue-i18n";
import { type Component } from "vue";
import FaDatePicker from "@/components/forms/fa-search-bar/FaDatePicker.vue";
import FaUserTableSelect from "./FaUserTableSelect.vue";
import {
  getAuditSearchFormItems,
  type GetAuditSearchFormItemsOptions,
} from "./auditSearchFormItems";
import {
  ElCascader,
  ElCheckbox,
  ElCheckboxGroup,
  ElInput,
  ElInputTag,
  ElInputNumber,
  ElRadioGroup,
  ElRate,
  ElSelect,
  ElSlider,
  ElSwitch,
  ElTimePicker,
  ElTimeSelect,
  ElTreeSelect,
  type FormInstance,
} from "element-plus";
import {
  cloneModelValue as cloneModelValueShared,
  sanitizeOutputValue as sanitizeOutputValueShared,
  getProps as getPropsShared,
  getSlots as getSlotsShared,
  useSanitizeOutputOptions,
  type SanitizeOutputOptions,
} from "../composables/useFormBase";

defineOptions({ name: "FaSearchBar" });

// Ctrl+Enter 快捷键触发搜索
onKeyStroke("Enter", (e: KeyboardEvent) => {
  if (props.showSearch && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    handleSearch();
  }
});

const componentMap = {
  input: ElInput, // 输入框
  inputTag: ElInputTag, // 标签输入框
  number: ElInputNumber, // 数字输入框
  select: ElSelect, // 选择器
  switch: ElSwitch, // 开关
  checkbox: ElCheckbox, // 复选框
  checkboxgroup: ElCheckboxGroup, // 复选框组
  radiogroup: ElRadioGroup, // 单选框组
  date: FaDatePicker, // 日期选择器
  daterange: FaDatePicker, // 日期范围选择器
  datetime: FaDatePicker, // 日期时间选择器
  datetimerange: FaDatePicker, // 日期时间范围选择器
  rate: ElRate, // 评分
  slider: ElSlider, // 滑块
  cascader: ElCascader, // 级联选择器
  timepicker: ElTimePicker, // 时间选择器
  timeselect: ElTimeSelect, // 时间选择
  treeselect: ElTreeSelect, // 树选择器
};

const { width } = useWindowSize();
const { t } = useI18n();
/** H5 压缩模式：收起时只显示 1 个搜索项 */
const h5Compact = computed(() => width.value < 768);
const maxItemsPerRow = computed(() => (h5Compact.value ? 1 : Math.floor(24 / props.span) - 1));

const formInstance = useTemplateRef<FormInstance>("formRef");

// 表单项配置
export interface SearchFormItem {
  /** 表单项的唯一标识 */
  key: string;
  /** 表单项的标签文本或自定义渲染函数 */
  label: string | (() => VNode) | Component;
  /** 表单项标签的宽度，会覆盖 Form 的 labelWidth */
  labelWidth?: string | number;
  /** 表单项类型，支持预定义的组件类型 */
  type?: keyof typeof componentMap | string;
  /** 自定义渲染函数或组件，用于渲染自定义组件（优先级高于 type） */
  render?: (() => VNode) | Component;
  /** 是否隐藏该表单项 */
  hidden?: boolean;
  /** 是否仅在展开状态下显示（用于审计字段等次要字段） */
  expandOnly?: boolean;
  /** 表单项占据的列宽，基于24格栅格系统 */
  span?: number;
  /** 宽控件（如日期区间、分段器）：按 --fa-filter-control-width-wide 展示 */
  wide?: boolean;
  /** 选项数据，用于 select、checkbox-group、radio-group 等 */
  options?: Record<string, any>;
  /** 传递给表单项组件的属性 */
  props?: Record<string, any>;
  /** 表单项的插槽配置 */
  slots?: Record<string, (() => any) | undefined>;
  /** 表单项的占位符文本 */
  placeholder?: string;
  /** 更多属性配置请参考 ElementPlus 官方文档 */
}

// 表单配置
interface Props {
  /** 表单数据 */
  items: SearchFormItem[];
  /** 每列的宽度（基于 24 格布局） */
  span?: number;
  /** 无卡片外壳：嵌入已有卡片时使用，只保留筛选栏内部布局 */
  bare?: boolean;
  /** 展开/收起 */
  isExpand?: boolean;
  /** 默认是否展开（仅在 showExpand 为 true 且 isExpand 为 false 时生效） */
  defaultExpanded?: boolean;
  /** 表单域标签的位置 */
  labelPosition?: "left" | "right" | "top";
  /** 文字宽度 */
  labelWidth?: string | number;
  /** 是否需要展示，收起 */
  showExpand?: boolean;
  /** 是否显示重置按钮 */
  showReset?: boolean;
  /** 是否显示搜索按钮 */
  showSearch?: boolean;
  /** 是否禁用搜索按钮 */
  disabledSearch?: boolean;
  /** 搜索时是否清洗空值 */
  sanitizeOutput?: Partial<SanitizeOutputOptions>;
  /** 是否自动追加审计四字段（创建人/更新人/创建时间/更新时间） */
  includeAudit?: boolean;
  /** 传给 getAuditSearchFormItems 的选项 */
  auditItemOptions?: GetAuditSearchFormItemsOptions;
  /** 表单校验规则（通过 $attrs 透传至 ElForm） */
}

const props = withDefaults(defineProps<Props>(), {
  items: () => [],
  span: 6,
  bare: false,
  isExpand: false,
  labelPosition: "right",
  labelWidth: "auto",
  showExpand: true,
  defaultExpanded: false,
  showReset: true,
  showSearch: true,
  disabledSearch: false,
  sanitizeOutput: () => ({}),
  includeAudit: false,
});

interface Emits {
  reset: [];
  search: [Record<string, any>];
}

const emit = defineEmits<Emits>();

const modelValue = defineModel<Record<string, any>>({ default: {} });
const initialModelValue = ref<Record<string, any>>({});

// 审计字段配置
const auditItems = computed(() => getAuditSearchFormItems(props.auditItemOptions));

// 合并业务字段和审计字段
const mergedItems = computed(() => {
  if (!props.includeAudit) return props.items;
  return [...props.items, ...auditItems.value];
});

// 保存组件初始化时的表单快照，用于 reset 时恢复默认筛选条件。
initialModelValue.value = cloneModelValueShared(modelValue.value);

const sanitizeOutputOptions = useSanitizeOutputOptions(props.sanitizeOutput);

// 模板引用的函数（从公共 composable 重新导出，使模板可访问）
const getProps = getPropsShared;
const getSlots = getSlotsShared;

/** 日期区间类控件按宽控件展示，其余按字段类型统一宽度 */
const WIDE_FIELD_TYPES = ["daterange", "datetimerange", "monthrange"];
const isWideField = (item: SearchFormItem) =>
  item.wide === true || WIDE_FIELD_TYPES.includes(item.type ?? "");

/**
 * 是否展开状态
 */
const isExpanded = ref(props.defaultExpanded);

// 当外部控制 isExpand 为 true 时，同步内部展开状态
watch(
  () => props.isExpand,
  (val) => {
    if (val === true) {
      isExpanded.value = true;
    }
  }
);

// 搜索表单清空输入时不保留空字符串，避免后续请求携带空字段。
const normalizeFieldValue = (value: unknown) => {
  return value === "" ? undefined : value;
};

const getFieldValue = (key: string) => modelValue.value[key];

const setFieldValue = (key: string, value: unknown) => {
  const normalizedValue = normalizeFieldValue(value);

  if (normalizedValue === undefined) {
    delete modelValue.value[key];
    return;
  }

  modelValue.value[key] = normalizedValue;
};

const getSanitizedOutput = () => {
  return (sanitizeOutputValueShared(
    cloneModelValueShared(modelValue.value),
    sanitizeOutputOptions.value
  ) || {}) as Record<string, any>;
};

// 组件
const getComponent = (item: SearchFormItem) => {
  // 优先使用 render 函数或组件渲染自定义组件
  if (item.render) {
    return item.render;
  }
  // 使用 type 获取预定义组件
  const { type } = item;
  return componentMap[type as keyof typeof componentMap] || componentMap["input"];
};

const emitImmediateSearch = async () => {
  const valid = (await formInstance.value?.validate?.().catch(() => false)) ?? true;
  if (!valid) return;
  emit("search", getSanitizedOutput());
};

/**
 * 可见的表单项
 */
const visibleFormItems = computed(() => {
  const filteredItems = mergedItems.value.filter((item) => !item.hidden);
  const shouldShowLess = props.showExpand && !props.isExpand && !isExpanded.value;
  if (shouldShowLess) {
    // 收起时：只显示非 expandOnly 的字段，且不超过最大数量
    const nonExpandOnlyItems = filteredItems.filter((item) => !item.expandOnly);
    return nonExpandOnlyItems.slice(0, maxItemsPerRow.value);
  }
  // 展开时：显示所有字段
  return filteredItems;
});

/**
 * 非隐藏表单项总数（包含审计字段）
 */
const visibleItemCount = computed(() => mergedItems.value.filter((item) => !item.hidden).length);

/**
 * 是否应该显示展开/收起按钮
 * 当合并后的总字段数超过一行可展示数量时显示展开按钮
 */
const shouldShowExpandToggle = computed(() => {
  return !props.isExpand && props.showExpand && visibleItemCount.value > maxItemsPerRow.value;
});

/**
 * 展开/收起按钮文本
 */
const expandToggleText = computed(() => {
  return isExpanded.value ? t("table.searchBar.collapse") : t("table.searchBar.expand");
});

/**
 * 切换展开/收起状态
 */
const toggleExpand = () => {
  isExpanded.value = !isExpanded.value;
};

/**
 * 处理重置事件
 */
const handleReset = () => {
  // 重置表单字段（UI 层）
  formInstance.value?.resetFields();

  // 恢复初始表单值，保留默认搜索条件而不是简单清空。
  Object.keys(modelValue.value).forEach((key) => {
    delete modelValue.value[key];
  });
  Object.assign(modelValue.value, cloneModelValueShared(initialModelValue.value));

  // 触发 reset 事件
  emit("reset");
};

/**
 * 处理搜索事件
 */
const handleSearch = async () => {
  if (!props.showSearch || props.disabledSearch) return;
  const valid = (await formInstance.value?.validate?.().catch(() => false)) ?? true;
  if (!valid) return;
  // 对外只抛出清洗后的查询参数，避免接口收到空数组/空字符串。
  emit("search", getSanitizedOutput());
};

defineExpose({
  ref: formInstance,
  validate: (...args: any[]) => formInstance.value?.validate(...args),
  reset: handleReset,
  // 允许外部在手动组装请求前直接读取清洗后的参数。
  getOutput: getSanitizedOutput,
});

// 解构 props 以便在模板中直接使用
const { labelPosition, labelWidth } = toRefs(props);
</script>

<style lang="scss" scoped>
// 筛选栏尺寸全部取自 Design Token（_box-mode.scss 的 --fa-filter-*），
// 业务页面不要再单独写死字号、间距与控件高度。
.fa-search-bar {
  --el-component-custom-height: var(--fa-filter-control-height);
  --el-component-size: var(--fa-filter-control-height);
  --el-component-size-small: var(--fa-filter-control-height);
  --el-form-label-font-size: var(--font-size-body);
  --fa-form-label-height: var(--fa-filter-control-height);

  flex-shrink: 0;
  min-inline-size: 0;
  max-inline-size: 100%;
  padding: var(--fa-filter-padding-y) var(--fa-filter-padding-x);
  font-size: var(--font-size-body);

  // 嵌入已有卡片（tab 栏、统计条等）时去掉卡片外壳，避免卡片套卡片
  &.is-bare {
    padding: 0;
    background: transparent;
    border: 0 !important;
    border-radius: 0 !important;
    box-shadow: none !important;
  }

  .search-form {
    display: flex;
    flex-wrap: wrap;
    gap: var(--fa-filter-row-gap) var(--fa-filter-field-gap);
    align-items: center;
    min-inline-size: 0;
  }

  // 字段与操作共享换行空间，最后一行有余量时操作靠右。
  .search-fields {
    display: contents;
  }

  .search-field {
    --control-width: var(--fa-filter-control-width);

    min-inline-size: 0;
    max-inline-size: 100%;

    &.is-wide {
      --control-width: var(--fa-filter-control-width-wide);
    }
  }

  :deep(.el-form-item) {
    flex-wrap: nowrap;
    margin: 0;
  }

  :deep(.el-form-item__label) {
    flex-shrink: 0;
    padding-inline-end: var(--fa-filter-label-gap);
    font-size: var(--font-size-body);
    font-weight: var(--font-weight-regular);
    color: var(--el-text-color-regular);
    white-space: nowrap;
  }

  :deep(.el-form-item__content) {
    flex: 0 1 auto;
    inline-size: var(--control-width);
    min-inline-size: 0;
    line-height: var(--fa-filter-control-height);
  }

  :deep(.el-form-item__content:has(> .el-checkbox)) {
    inline-size: auto;
  }

  :deep(.custom-date-picker) {
    display: flex;
  }

  :deep(.custom-date-picker),
  :deep(.el-date-editor),
  :deep(.el-input-number),
  .search-field :deep(.el-segmented) {
    inline-size: 100%;
    min-inline-size: 0;
    max-inline-size: 100%;
  }

  :deep(.el-input__wrapper),
  :deep(.el-select__wrapper),
  :deep(.el-checkbox),
  :deep(.el-segmented) {
    min-height: var(--fa-filter-control-height);
  }

  :deep(.el-form-item__content),
  :deep(.el-input__inner),
  :deep(.el-range-input),
  :deep(.el-range-separator),
  :deep(.el-select__wrapper),
  :deep(.el-select__selected-item),
  :deep(.el-select__input),
  :deep(.el-checkbox__label),
  :deep(.el-radio-button__inner),
  :deep(.el-segmented__item),
  :deep(.el-button) {
    font-size: var(--font-size-body);
    font-weight: var(--font-weight-regular);
  }

  .action-column {
    min-inline-size: 0;
    max-inline-size: 100%;
    margin-inline-start: auto;

    .action-buttons-wrapper,
    .form-buttons {
      display: flex;
      flex-wrap: wrap;
      gap: var(--fa-filter-row-gap) var(--fa-filter-action-gap);
      align-items: center;
      justify-content: flex-end;
      min-inline-size: 0;
    }

    :deep(.el-button + .el-button) {
      margin-inline-start: 0;
    }

    :deep(.el-button:not(.is-link)) {
      height: var(--fa-filter-control-height) !important;
    }

    .filter-toggle {
      display: flex;
      align-items: center;
      line-height: var(--fa-filter-control-height);
      color: var(--theme-color);
      cursor: pointer;
      transition: color 0.2s ease;

      &:hover {
        color: var(--el-color-primary);
      }

      span {
        font-size: var(--font-size-body);
        user-select: none;
      }

      .icon-wrapper {
        display: flex;
        align-items: center;
        margin-inline-start: 4px;
        font-size: var(--font-size-body);
        transition: transform 0.2s ease;
      }
    }
  }
}
</style>
