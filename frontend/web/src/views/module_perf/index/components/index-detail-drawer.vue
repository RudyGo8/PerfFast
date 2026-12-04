<!-- 指标详情抽屉：指标管理 / 指标库共用（含版本历史） -->
<template>
  <FaDrawer
    v-model="visible"
    :title="title || t('module_perf.index.common.detail')"
    size="620px"
    form-mode="detail"
    @confirm="visible = false"
  >
    <template v-if="item">
      <ElDescriptions :column="1" border>
        <ElDescriptionsItem :label="t('module_perf.index.common.name')">
          {{ item.name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.code">
          {{ item.code || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.indexType')">
          {{ item.index_type || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.attribute">
          {{ item.attribute || "—" }}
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
        <ElDescriptionsItem :label="labels.sourceDept">
          {{ item.source_dept_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.responsibleDept">
          {{ item.owner_dept_name || "—" }}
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
        <ElDescriptionsItem :label="labels.version"> v{{ item.version ?? 1 }} </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.usageCount">
          {{ item.usage_count ?? 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.effectiveAt">
          {{ item.effective_at || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.expiredAt">
          {{ item.expired_at || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.creator')">
          {{ item.creator_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.updatedTime')">
          {{ item.updated_time || "—" }}
        </ElDescriptionsItem>
      </ElDescriptions>

      <div class="mt-4">
        <div class="mb-2 text-sm font-medium">{{ labels.versionHistory }}</div>
        <ElTimeline v-if="versions.length">
          <ElTimelineItem
            v-for="record in versions"
            :key="record.id ?? record.version"
            :timestamp="record.effective_from || record.created_time || ''"
            :type="record.version === (item.version ?? 1) ? 'primary' : 'info'"
          >
            <div class="text-sm">
              v{{ record.version }} · {{ changeTypeLabel(record.change_type) }}
            </div>
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ record.snapshot?.name || "—" }}
              <span v-if="record.snapshot?.attribute"> · {{ record.snapshot.attribute }}</span>
              <span v-if="record.snapshot?.code"> · {{ record.snapshot.code }}</span>
            </div>
            <div
              v-if="record.operator_name || record.change_reason"
              class="text-xs text-(--el-text-color-secondary)"
            >
              <span v-if="record.operator_name">
                {{ labels.operator }}：{{ record.operator_name }}
              </span>
              <span v-if="record.change_reason"> · {{ record.change_reason }}</span>
            </div>
          </ElTimelineItem>
        </ElTimeline>
        <ElEmpty v-else :image-size="50" :description="labels.noVersion" />
      </div>
    </template>
    <ElEmpty v-else :image-size="70" :description="t('module_perf.index.common.notSet')" />
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexDetailDrawer" });

import PerfIndexAPI, { type PerfIndexItem, type PerfIndexVersion } from "@/api/module_perf/index";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import {
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElTag,
  ElTimeline,
  ElTimelineItem,
} from "element-plus";
import { useIndexFieldLabels } from "./index-labels";

const props = defineProps<{
  item?: PerfIndexItem | null;
  title?: string;
}>();

const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
const labels = useIndexFieldLabels();
const versions = ref<PerfIndexVersion[]>([]);

watch(
  () => [visible.value, props.item?.id] as const,
  async ([open, id]) => {
    if (!open || id == null) return;
    try {
      const res = await PerfIndexAPI.getIndexVersions(Number(id));
      versions.value = res.data.data;
    } catch {
      versions.value = [];
    }
  },
  { immediate: true }
);

function changeTypeLabel(type: PerfIndexVersion["change_type"]) {
  if (type === "create") return t("module_perf.index.change.typeCreate");
  if (type === "update") return t("module_perf.index.change.typeUpdate");
  return t("module_perf.index.change.typeDelete");
}
</script>
