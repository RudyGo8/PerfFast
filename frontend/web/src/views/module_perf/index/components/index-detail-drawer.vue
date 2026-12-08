<!-- 指标详情抽屉：指标管理 / 指标库 / 待确认指标库共用（含只读版本历史） -->
<template>
  <FaDrawer
    v-model="visible"
    :title="title || t('module_perf.index.common.detail')"
    size="720px"
    form-mode="detail"
    @confirm="visible = false"
  >
    <template v-if="item">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <b class="text-base">{{ item.name || "—" }}</b>
        <ElTag v-if="item.code" size="small" effect="plain">{{ item.code }}</ElTag>
        <ElTag size="small" type="info" effect="plain">{{ item.index_type || "—" }}</ElTag>
        <ElTag :type="item.status === 0 ? 'success' : 'danger'" size="small">
          {{
            item.status === 0
              ? t("module_perf.index.common.enabled")
              : t("module_perf.index.common.disabled")
          }}
        </ElTag>
        <ElTag v-if="item.attribute" size="small" type="warning" effect="plain">
          {{ item.attribute }}
        </ElTag>
        <!-- AI 辅助：复用全局悬浮助手，不另建聊天界面；权限以服务端判定为准 -->
        <span v-if="item.id != null" class="ml-auto flex gap-2">
          <ElButton size="small" plain :icon="MagicStick" @click="ask('health')">
            {{ t("module_perf.index.ai.health") }}
          </ElButton>
          <ElButton size="small" plain :icon="Connection" @click="ask('impact')">
            {{ t("module_perf.index.ai.impact") }}
          </ElButton>
        </span>
      </div>

      <ElDescriptions :column="1" border size="small">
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

      <div class="mt-4 border-t border-(--el-border-color-lighter) pt-3">
        <PerfIndexVersionHistory
          v-if="item.id != null"
          :index-id="Number(item.id)"
          :current-version="item.version"
        />
      </div>
    </template>
    <ElEmpty v-else :image-size="70" :description="t('module_perf.index.common.notSet')" />
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexDetailDrawer" });

import { Connection, MagicStick } from "@element-plus/icons-vue";
import type { PerfIndexItem } from "@/api/module_perf/index";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { ElButton, ElDescriptions, ElDescriptionsItem, ElEmpty, ElTag } from "element-plus";
import { requestAgentOpen } from "@/components/ai-agent/open";
import { useIndexFieldLabels } from "./index-labels";
import PerfIndexVersionHistory from "./index-version-history.vue";

const props = defineProps<{
  item?: PerfIndexItem | null;
  title?: string;
}>();

const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
const labels = useIndexFieldLabels();

/** 打开智标：把指标主键作为业务实体随问题发送，数值与结论仍由后端按真实数据生成。 */
function ask(kind: "health" | "impact") {
  const item = props.item;
  if (!item?.id) return;
  const label = `${item.name}（${item.code || `ID ${item.id}`}）`;
  requestAgentOpen({
    prompt:
      kind === "health"
        ? `诊断指标${label}的健康度，说明评分规则、问题清单和优化建议。`
        : `分析指标${label}变更或废弃会影响哪些战略、经营合约和数据需求，区分已确认影响与潜在风险。`,
    context: {
      page: "ModulePerfIndexLibrary",
      entity: "index",
      filters: { index_id: String(item.id) },
    },
  });
}
</script>
