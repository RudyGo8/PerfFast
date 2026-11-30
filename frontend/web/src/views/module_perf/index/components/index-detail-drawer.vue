<!-- 指标详情抽屉：指标管理 / 指标库共用 -->
<template>
  <FaDrawer
    v-model="visible"
    :title="title || t('module_perf.index.common.detail')"
    size="620px"
    form-mode="detail"
    @confirm="visible = false"
  >
    <ElDescriptions v-if="item" :column="1" border>
      <ElDescriptionsItem :label="t('module_perf.index.common.name')">
        {{ item.name || "—" }}
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.indexType')">
        {{ item.index_type || "—" }}
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.category')">
        {{ item.category || "—" }}
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.depts')">
        <div class="flex flex-wrap items-center gap-1">
          <span class="whitespace-pre-wrap">{{ item.depts || "—" }}</span>
          <ElTag v-if="item.depts_truncated" size="small" type="warning" effect="plain">
            {{ t("module_perf.index.common.deptsTruncated") }}
          </ElTag>
        </div>
        <div v-if="item.dept_names?.length" class="mt-1 text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.index.common.deptsResolved") }}：{{ item.dept_names.join("、") }}
        </div>
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.definition')">
        <span class="whitespace-pre-wrap">{{ item.definition || "—" }}</span>
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.targetRef')">
        <span class="whitespace-pre-wrap">{{ item.target_ref || "—" }}</span>
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.history')">
        <span class="whitespace-pre-wrap">{{ item.history || "—" }}</span>
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.status')">
        <ElTag :type="item.status === 0 ? 'success' : 'danger'" size="small">
          {{
            item.status === 0
              ? t("module_perf.index.common.enabled")
              : t("module_perf.index.common.disabled")
          }}
        </ElTag>
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.creator')">
        {{ item.creator_name || "—" }}
      </ElDescriptionsItem>
      <ElDescriptionsItem :label="t('module_perf.index.common.updatedTime')">
        {{ item.updated_time || "—" }}
      </ElDescriptionsItem>
    </ElDescriptions>
    <ElEmpty v-else :image-size="70" :description="t('module_perf.index.common.notSet')" />
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexDetailDrawer" });

import type { PerfIndexItem } from "@/api/module_perf/index";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { ElDescriptions, ElDescriptionsItem, ElTag } from "element-plus";

defineProps<{
  item?: PerfIndexItem | null;
  title?: string;
}>();

const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
</script>
