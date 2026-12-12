<template>
  <ElForm
    ref="formRef"
    class="gen-basic-step w-full min-w-0"
    :model="info"
    :rules="rules"
    label-width="120px"
  >
    <!-- 顶部：生成回显 -->
    <ElRow :gutter="12" class="mb-3">
      <ElCol :span="24">
        <FaCard class="gen-echo-card border-(--el-border-color-lighter)">
          <div
            class="px-2 py-1.5 font-semibold bg-(--el-fill-color-light) border-b border-(--el-border-color-lighter)"
          >
            {{ t("module_generator.gencode.echoTitle") }}
          </div>
          <div class="grid grid-cols-2 gap-x-3s-2 -ygap-x-3 gap-y-2 px-2 py-1.5">
            <div class="flex text-body items-center gap-2.5 min-w-0">
              <div class="flex-none text-(--el-text-color-secondary) whitespace-nowrap">
                {{ t("module_generator.gencode.backendPath") }}
              </div>
              <code
                class="block flex-1 min-w-0 truncate bg-(--el-fill-color) rounded-[3px] px-1.5 py-px"
                >{{ backendModuleDirPreview }}</code
              >
            </div>
            <div class="flex text-body items-center gap-2.5 min-w-0">
              <div class="flex-none text-(--el-text-color-secondary) whitespace-nowrap">
                {{ t("module_generator.gencode.frontendViewPath") }}
              </div>
              <code
                class="block flex-1 min-w-0 truncate bg-(--el-fill-color) rounded-[3px] px-1.5 py-px"
                >{{ frontendViewDirPreview }}</code
              >
            </div>
            <div class="flex text-body items-center gap-2.5 min-w-0">
              <div class="flex-none text-(--el-text-color-secondary) whitespace-nowrap">
                {{ t("module_generator.gencode.frontendApiFile") }}
              </div>
              <code
                class="block flex-1 min-w-0 truncate bg-(--el-fill-color) rounded-[3px] px-1.5 py-px"
                >{{ frontendApiFilePreview }}</code
              >
            </div>
            <div class="flex text-body items-center gap-2.5 min-w-0">
              <div
                class="flex-none text-(--el-text-color-secondary) whitespace-nowrap inline-flex items-center gap-1"
              >
                {{ t("module_generator.gencode.permission") }}
                <FaInfoTip :content="t('module_generator.gencode.permissionTip')" placement="top" />
              </div>
              <code
                class="block flex-1 min-w-0 truncate bg-(--el-fill-color) rounded-[3px] px-1.5 py-px"
                >{{ permissionPreview }}</code
              >
            </div>
          </div>
          <div
            v-if="info.sub_table_name && info.sub_table_fk_name && !info.master_sub_hint"
            class="text-body text-(--el-color-warning) px-2 pb-1.5"
          >
            {{ t("module_generator.gencode.subCodeExtra") }}
          </div>
        </FaCard>
      </ElCol>
    </ElRow>

    <ElRow :gutter="16" class="gen-layout-row">
      <ElCol :span="24" class="gen-layout-left">
        <FaCard class="gen-form-card overflow-x-hidden border-(--el-border-color-lighter)">
          <template #header>
            <div class="flex items-baseline justify-between gap-3">
              <span>{{ t("module_generator.gencode.basicInfo") }}</span>
              <span class="text-caption text-(--el-text-color-secondary) whitespace-nowrap">{{
                t("module_generator.gencode.stepSaveHint")
              }}</span>
            </div>
          </template>
          <ElRow :gutter="16">
            <ElCol :span="12">
              <ElFormItem :label="t('module_generator.gencode.tableName')" prop="table_name">
                <ElInput
                  v-model="info.table_name"
                  :placeholder="t('module_generator.gencode.tableNamePlaceholder')"
                />
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem :label="t('module_generator.gencode.tableDesc')" prop="table_comment">
                <ElInput
                  v-model="info.table_comment"
                  :placeholder="t('module_generator.gencode.tableDescPlaceholder')"
                />
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem :label="t('module_generator.gencode.entityClassName')" prop="class_name">
                <ElInput v-model="info.class_name" :placeholder="t('common.inputText')" />
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem prop="package_name">
                <template #label>
                  {{ t("module_generator.gencode.packageName") }}
                  <FaInfoTip
                    :content="t('module_generator.gencode.packageNameTip')"
                    placement="top"
                  />
                </template>
                <div class="flex items-center gap-2 w-full min-w-0">
                  <ElInput
                    v-model="info.package_name"
                    class="flex-1 min-w-0"
                    :placeholder="t('module_generator.gencode.packageNamePlaceholder')"
                    clearable
                  />
                </div>
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem prop="module_name">
                <template #label>
                  {{ t("module_generator.gencode.moduleName") }}
                  <FaInfoTip
                    :content="t('module_generator.gencode.moduleNameTip')"
                    placement="top"
                  />
                </template>
                <ElInput
                  v-model="info.module_name"
                  :placeholder="t('module_generator.gencode.moduleNamePlaceholder')"
                  clearable
                />
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem prop="business_name">
                <template #label>
                  {{ t("module_generator.gencode.businessName") }}
                  <FaInfoTip
                    :content="t('module_generator.gencode.businessNameTip')"
                    placement="top"
                  />
                </template>
                <ElInput
                  v-model="info.business_name"
                  :placeholder="t('module_generator.gencode.businessNamePlaceholder')"
                  clearable
                />
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem prop="function_name">
                <template #label>
                  {{ t("module_generator.gencode.functionName") }}
                  <FaInfoTip
                    :content="t('module_generator.gencode.functionNameTip')"
                    placement="top"
                  />
                </template>
                <ElInput
                  v-model="info.function_name"
                  :placeholder="t('module_generator.gencode.functionNamePlaceholder')"
                />
              </ElFormItem>
            </ElCol>
            <ElCol :span="12">
              <ElFormItem>
                <template #label>
                  {{ t("module_generator.gencode.parentMenu") }}
                  <FaInfoTip
                    :content="t('module_generator.gencode.parentMenuTip')"
                    placement="top"
                  />
                </template>
                <ElTreeSelect
                  v-model="info.parent_menu_id"
                  :data="menuOptions"
                  :placeholder="t('module_generator.gencode.parentMenuPlaceholder')"
                  check-strictly
                  filterable
                  default-expand-all
                  :render-after-expand="false"
                  clearable
                  :style="'width: 100%'"
                />
              </ElFormItem>
            </ElCol>
            <ElCol :span="24">
              <ElFormItem :label="t('module_generator.gencode.remark')" prop="description">
                <ElInput v-model="info.description" type="textarea" :rows="3"></ElInput>
              </ElFormItem>
            </ElCol>
            <ElCol :span="24">
              <FaCard class="master-sub-card mb-4 border-(--el-border-color-lighter)">
                <ElRow :gutter="16">
                  <ElCol :span="12">
                    <ElFormItem prop="sub_table_name">
                      <template #label>
                        {{ t("module_generator.gencode.subTableName") }}
                        <FaInfoTip
                          :content="t('module_generator.gencode.subTableNameTip')"
                          placement="top"
                        />
                      </template>
                      <ElInput
                        v-model="info.sub_table_name"
                        :placeholder="t('module_generator.gencode.subTableNamePlaceholder')"
                        clearable
                        @blur="emit('master-sub-blur')"
                      />
                    </ElFormItem>
                  </ElCol>
                  <ElCol :span="12">
                    <ElFormItem prop="sub_table_fk_name">
                      <template #label>
                        {{ t("module_generator.gencode.subTableFk") }}
                        <FaInfoTip
                          :content="t('module_generator.gencode.subTableFkTip')"
                          placement="top"
                        />
                      </template>
                      <ElInput
                        v-model="info.sub_table_fk_name"
                        :placeholder="t('module_generator.gencode.subTableFkPlaceholder')"
                        clearable
                        @blur="emit('master-sub-blur')"
                      />
                    </ElFormItem>
                  </ElCol>
                </ElRow>
                <ElAlert
                  v-if="info.master_sub_hint"
                  class="mt-1"
                  type="warning"
                  :closable="false"
                  show-icon
                  :title="info.master_sub_hint"
                />
                <ElAlert
                  v-else-if="info.sub && info.sub_table_name && info.sub_table_fk_name"
                  class="mt-1"
                  type="success"
                  :closable="false"
                  show-icon
                  :title="t('module_generator.gencode.masterSubLoaded')"
                />
              </FaCard>
            </ElCol>
          </ElRow>
        </FaCard>
      </ElCol>
    </ElRow>
  </ElForm>
</template>

<script setup lang="ts">
import type { FormInstance, FormRules } from "element-plus";

import type { GenTableSchema } from "@/api/module_generator/gencode";
import { GENCODE_BASIC_FORM_KEY } from "../gencodeInjectionKeys";

const { t } = useI18n();

defineOptions({ name: "GenBasicStep" });

const info = defineModel<GenTableSchema>("info", { required: true });

const props = defineProps<{
  rules: FormRules;
  menuOptions: OptionType[];
}>();

/** 菜单树选项在通用 OptionType 基础上携带 route_path（见 formatMenuTreeWithMeta） */
type MenuOptionNode = OptionType & { route_path?: string };

function findOptionByValue(
  options: MenuOptionNode[],
  value: number | string
): MenuOptionNode | null {
  for (const opt of options) {
    if (String(opt.value) === String(value)) return opt;
    if (opt.children?.length) {
      const hit = findOptionByValue(opt.children, value);
      if (hit) return hit;
    }
  }
  return null;
}

function inferPackageNameFromParentMenu(): string | null {
  const pid = info.value.parent_menu_id;
  if (pid == null) return null;
  const node = findOptionByValue(props.menuOptions || [], pid);
  const routePath = (node?.route_path ?? "").toString().trim();
  if (!routePath) return null;
  const seg = routePath.replace(/^\/+/, "").split("/", 1)[0]?.trim();
  if (!seg) return null;
  return seg.startsWith("module_") ? seg : `module_${seg}`;
}

const effectivePackageName = computed(() => {
  return inferPackageNameFromParentMenu() || (info.value.package_name || "").trim();
});

const permissionPreview = computed(() => {
  const pkg = effectivePackageName.value;
  const mod = (info.value.module_name || "").trim();
  if (!pkg || !mod) return t("module_generator.gencode.permPlaceholder");
  // 与后端 permission_prefix + 模板一致；第三段为操作类型，示例用 query
  return `${pkg}:${mod}:query`;
});

const backendModuleDirPreview = computed(() => {
  const pkg = effectivePackageName.value;
  const mod = (info.value.module_name || "").trim();
  if (!pkg || !mod) return "backend/app/plugin/<module_xxx>/<module>/";
  return `backend/app/plugin/${pkg}/${mod}/`;
});

const frontendViewDirPreview = computed(() => {
  const pkg = effectivePackageName.value;
  const mod = (info.value.module_name || "").trim();
  if (!pkg || !mod) return "frontend/web/src/views/<module_xxx>/<module>/";
  return `frontend/web/src/views/${pkg}/${mod}/`;
});

const frontendApiFilePreview = computed(() => {
  const pkg = effectivePackageName.value;
  const mod = (info.value.module_name || "").trim();
  if (!pkg || !mod) return "frontend/web/src/api/<module_xxx>/<module>.ts";
  return `frontend/web/src/api/${pkg}/${mod}.ts`;
});

interface Emits {
  "clear-master-sub": [];
  "master-sub-blur": [];
}

const emit = defineEmits<Emits>();

const formRef = ref<FormInstance>();
const injected = inject(GENCODE_BASIC_FORM_KEY, undefined);

/** 表名 → 合法目录片段（小写、下划线），用于无模块名时推导包名 */
function slugFromTableName(table: string): string {
  let s = table.trim().toLowerCase();
  if (!s) return "";
  if (s.startsWith("gen_")) s = s.slice(4);
  else if (s.startsWith("tb_")) s = s.slice(3);
  s = s
    .replace(/[^a-z0-9_]/g, "_")
    .replace(/_+/g, "_")
    .replace(/^_|_$/g, "");
  return s || "table";
}

watch(
  () => [info.value.parent_menu_id, info.value.module_name, info.value.table_name] as const,
  () => {
    if (info.value.parent_menu_id != null) return;
    const current = (info.value.package_name || "").trim();
    if (current && current !== "gencode" && current !== "module_gencode") return;
    const mod = (info.value.module_name || "").trim();
    const tn = (info.value.table_name || "").trim();
    const slug = tn ? slugFromTableName(tn) : "";
    const next = mod
      ? mod.startsWith("module_")
        ? mod
        : `module_${mod}`
      : slug
        ? `module_${slug}`
        : "";
    if (next) info.value.package_name = next;
  },
  { immediate: true }
);

watch(
  formRef,
  (v) => {
    if (injected) injected.value = v;
  },
  { immediate: true }
);

onUnmounted(() => {
  if (injected) injected.value = undefined;
});
</script>

<style scoped lang="scss">
.gen-basic-step :deep(.el-col) {
  min-width: 0;
}

.gen-basic-step :deep(.el-form-item__content) {
  min-width: 0;
}

.gen-basic-step :deep(.el-input-group) {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}
</style>
