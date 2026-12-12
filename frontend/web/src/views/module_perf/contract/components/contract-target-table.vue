<!--
  合约指标明细（只读）：审批详情、签署抽屉、我的合约 / 合约总表共用。
  指标名称、类型、衡量维度、年度目标值、权重、赋分上限与四列审批意见同源展示；
  四列意见只由审批页对应节点写入，这里始终只读。
-->
<template>
  <FaTable
    :data="targets"
    :columns="columns"
    row-key="uuid"
    border
    size="small"
    :show-table-header="false"
    :empty-text="emptyText || t('module_perf.myContract.noTargets')"
    max-height="420"
    disable-row-drag
  >
    <template #weight="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
    <template #cap_score="{ row }">
      {{
        row.cap_score ? t("module_perf.contractTarget.scoreValue", { score: row.cap_score }) : "—"
      }}
    </template>
    <template #excess_score="{ row }">
      {{
        row.excess_score
          ? t("module_perf.contractTarget.scoreValue", { score: row.excess_score })
          : "—"
      }}
    </template>
    <template v-for="opinion in opinionColumns" :key="opinion.field" #[opinion.field]="{ row }">
      <span class="text-xs whitespace-normal">{{ row[opinion.field] || "—" }}</span>
    </template>
  </FaTable>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfContractTargetTable" });

import type { ColumnOption } from "@/types/component";
import type { PerfContractTargetItem } from "@/api/module_perf/contract";
import FaTable from "@/components/tables/fa-table/index.vue";
import { OPINION_COLUMNS } from "./contract-meta";

const props = withDefaults(
  defineProps<{
    targets: PerfContractTargetItem[];
    emptyText?: string;
    /** 是否展示四列审批意见（默认展示） */
    showOpinions?: boolean;
    /** 是否展示二级策略列（默认展示） */
    showStrategy?: boolean;
  }>(),
  { emptyText: "", showOpinions: true, showStrategy: true }
);

const { t } = useI18n();

const opinionColumns = computed(() =>
  props.showOpinions
    ? OPINION_COLUMNS.map((item) => ({ field: item.field, labelKey: item.labelKey }))
    : []
);

const columns = computed<ColumnOption[]>(() => [
  { type: "index", width: 48, label: t("module_perf.contractTarget.col.seq") },
  ...(props.showStrategy
    ? [
        {
          prop: "strategy_name",
          label: t("module_perf.contractTarget.col.strategy"),
          minWidth: 120,
          showOverflowTooltip: true,
        },
      ]
    : []),
  {
    prop: "index_name",
    label: t("module_perf.contractTarget.col.index"),
    minWidth: 180,
    showOverflowTooltip: true,
  },
  {
    prop: "index_type",
    label: t("module_perf.contractTarget.col.type"),
    width: 120,
    showOverflowTooltip: true,
  },
  {
    prop: "measure_dimension",
    label: t("module_perf.contractTarget.col.dimension"),
    minWidth: 160,
    showOverflowTooltip: true,
  },
  {
    prop: "annual_target",
    label: t("module_perf.contractTarget.col.target"),
    minWidth: 110,
    showOverflowTooltip: true,
  },
  { prop: "weight", label: t("module_perf.contractTarget.col.weight"), width: 90, useSlot: true },
  {
    prop: "cap_score",
    label: t("module_perf.contractTarget.col.capScore"),
    width: 100,
    useSlot: true,
  },
  {
    prop: "excess_score",
    label: t("module_perf.contractTarget.col.excessScore"),
    width: 110,
    useSlot: true,
  },
  ...opinionColumns.value.map((item) => ({
    prop: item.field,
    label: t(item.labelKey),
    minWidth: 150,
    useSlot: true,
  })),
]);
</script>
