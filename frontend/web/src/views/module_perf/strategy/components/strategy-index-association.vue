<!--
  战略指标关联弹窗：由季度跟踪行打开，维护该一级策略下所有二级策略与 P3 正式战略指标库的绑定。
  指标库仅加载「战略指标」且处于生效期内的条目；已绑定但失效的指标仍作为额外选项展示。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="title"
    width="960px"
    :form-mode="formMode"
    :confirm-loading="saving"
    :confirm-text="t('module_perf.strategy.tracking.associationSave')"
    @cancel="visible = false"
    @close="visible = false"
    @confirm="save"
  >
    <ElSkeleton v-if="loading" :rows="4" animated />

    <ElResult
      v-else-if="loadError"
      icon="error"
      :title="t('module_perf.strategy.tracking.associationLoadFailed')"
      :sub-title="loadError"
    >
      <template #extra>
        <ElButton type="primary" @click="load">{{ t("common.retry") }}</ElButton>
      </template>
    </ElResult>

    <ElEmpty
      v-else-if="!rows.length"
      :image-size="100"
      :description="t('module_perf.strategy.tracking.associationEmpty')"
    />

    <template v-else>
      <div class="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2">
        <ElInput
          v-model="keyword"
          clearable
          :prefix-icon="Search"
          :placeholder="t('module_perf.strategy.tracking.associationSearch')"
          style="width: 220px"
        />
        <span class="text-sm text-(--el-text-color-secondary)">
          {{
            t("module_perf.strategy.tracking.associationBound", {
              bound: boundCount,
              total: rows.length,
            })
          }}
          · {{ t("module_perf.strategy.tracking.associationTotal", { total: rows.length }) }}
        </span>
        <span v-if="dirtyCount" class="text-sm text-(--el-color-warning)">
          {{ t("module_perf.strategy.tracking.associationDirty", { count: dirtyCount }) }}
        </span>
      </div>

      <ElAlert
        v-if="!canSelect"
        type="info"
        :closable="false"
        show-icon
        :title="t('module_perf.strategy.tracking.associationReadonly')"
        class="mb-3"
      />
      <ElAlert
        v-else-if="!candidates.length"
        type="warning"
        :closable="false"
        show-icon
        :title="t('module_perf.strategy.tracking.associationNoCandidates')"
        class="mb-3"
      />

      <ElTable
        :data="filteredRows"
        row-key="id"
        border
        size="small"
        max-height="56vh"
        :empty-text="t('module_perf.strategy.tracking.associationEmpty')"
      >
        <ElTableColumn
          prop="name"
          :label="t('module_perf.strategy.tracking.associationLevel2')"
          min-width="200"
          show-overflow-tooltip
        />
        <ElTableColumn
          :label="t('module_perf.strategy.tracking.associationDimension')"
          min-width="140"
          show-overflow-tooltip
        >
          <template #default="{ row }">{{ row.measurementDimension || "—" }}</template>
        </ElTableColumn>
        <ElTableColumn
          :label="t('module_perf.strategy.tracking.associationCurrent')"
          min-width="250"
        >
          <template #default="{ row }">
            <div class="flex flex-wrap items-center gap-1">
              <template v-if="currentIndexText(row)">
                <span>{{ currentIndexText(row) }}</span>
                <ElTag v-if="currentIndexUnusable(row)" type="danger" size="small" effect="plain">
                  {{ t("module_perf.strategy.tracking.associationUnusable") }}
                </ElTag>
              </template>
              <span v-else class="text-(--el-text-color-placeholder)">
                {{ t("module_perf.strategy.tracking.associationUnbound") }}
              </span>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="canSelect"
          :label="t('module_perf.strategy.tracking.associationSelect')"
          min-width="280"
        >
          <template #default="{ row }">
            <ElSelect
              :model-value="row.indexId"
              class="w-full"
              clearable
              filterable
              :disabled="saving"
              :placeholder="t('module_perf.strategy.tracking.associationSelect')"
              @update:model-value="(value) => onIndexChange(row, value)"
            >
              <ElOption
                v-for="option in rowOptions(row)"
                :key="option.value"
                :value="option.value"
                :label="option.label"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="truncate">{{ option.label }}</span>
                  <ElTag v-if="option.unusable" type="danger" size="small" effect="plain">
                    {{ t("module_perf.strategy.tracking.associationUnusable") }}
                  </ElTag>
                </div>
              </ElOption>
            </ElSelect>
          </template>
        </ElTableColumn>
      </ElTable>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyIndexAssociation" });

import PerfStrategyAPI, {
  type PerfStrategyIndexRef,
  type PerfStrategyL2,
  type PerfStrategyNode,
  type PerfStrategyTrackingItem,
} from "@/api/module_perf/strategy";
import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { Search } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";

/** 关联表的一行：index 为已保存的绑定，indexId 为弹窗内的草稿值 */
interface AssociationRow {
  id: number;
  name: string;
  measurementDimension: string;
  index: PerfStrategyIndexRef | null;
  indexId: number | null;
  initialIndexId: number | null;
}

interface IndexOption {
  value: number;
  label: string;
  unusable: boolean;
}

const emit = defineEmits<{ saved: [] }>();

const { t } = useI18n();
const { hasAuth } = useAuth();
// 关联维护属于战略维护动作：只读角色即使能看指标库也不能改绑定
const canSelect = hasAuth("module_perf:strategy:maintain") && hasAuth("module_perf:index:query");

const visible = ref(false);
const loading = ref(false);
const saving = ref(false);
const loadError = ref("");
const keyword = ref("");
const title = ref("");
const year = ref("");
const level1Id = ref<number | null>(null);
const rows = ref<AssociationRow[]>([]);
const candidates = ref<PerfIndexItem[]>([]);

/** 按年度缓存战略树，按组件生命周期缓存一次指标候选，避免重复请求 */
const treeCache = new Map<string, Promise<PerfStrategyNode[]>>();
let candidateRequest: Promise<PerfIndexItem[]> | null = null;
let loadToken = 0;

const candidateMap = computed(() => {
  const map = new Map<number, PerfIndexItem>();
  for (const item of candidates.value) {
    if (item.id != null) map.set(item.id, item);
  }
  return map;
});

const dirtyRows = computed(() => rows.value.filter((row) => row.indexId !== row.initialIndexId));
const dirtyCount = computed(() => dirtyRows.value.length);
const boundCount = computed(() => rows.value.filter((row) => row.indexId != null).length);
const filteredRows = computed(() => {
  const text = keyword.value.trim().toLowerCase();
  if (!text) return rows.value;
  return rows.value.filter((row) => row.name.toLowerCase().includes(text));
});

/** 只读、或没有改动时走 detail（仅关闭）；可编辑且有改动时走 update（显示保存） */
const formMode = computed<"update" | "detail">(() =>
  canSelect && dirtyCount.value > 0 ? "update" : "detail"
);

function open(row: PerfStrategyTrackingItem) {
  title.value = row.strategy_l1_name
    ? `${row.strategy_l1_name} · ${t("module_perf.strategy.tracking.associationTitle")}`
    : t("module_perf.strategy.tracking.associationTitle");
  level1Id.value = row.strategy_l1_id;
  year.value = /^(\d{4})/.exec(row.period)?.[1] ?? "";
  keyword.value = "";
  visible.value = true;
  void load();
}

function fetchTree(): Promise<PerfStrategyNode[]> {
  const key = year.value;
  const cached = treeCache.get(key);
  if (cached) return cached;
  const request = PerfStrategyAPI.getTree({
    year: key ? Number(key) : undefined,
    level: "full",
  })
    .then((res) => res.data.data ?? [])
    .catch((err) => {
      treeCache.delete(key);
      throw err;
    });
  treeCache.set(key, request);
  return request;
}

function fetchCandidates(): Promise<PerfIndexItem[]> {
  if (!candidateRequest) {
    candidateRequest = PerfIndexAPI.listIndex({
      index_type: "战略指标",
      usable: true,
      page_no: 1,
      page_size: 100,
    })
      .then((res) => res.data.data?.items ?? [])
      .catch((err) => {
        candidateRequest = null;
        throw err;
      });
  }
  return candidateRequest;
}

async function load() {
  const token = ++loadToken;
  loading.value = true;
  loadError.value = "";
  try {
    const [roots, indexItems] = await Promise.all([
      fetchTree(),
      canSelect ? fetchCandidates() : Promise.resolve<PerfIndexItem[]>([]),
    ]);
    if (token !== loadToken) return;
    candidates.value = indexItems;
    const level1 = roots
      .flatMap((node) => node.children ?? [])
      .find((node) => node.id === level1Id.value);
    rows.value = (level1?.children ?? []).map(toRow);
  } catch (err) {
    if (token !== loadToken) return;
    rows.value = [];
    loadError.value =
      err instanceof Error ? err.message : t("module_perf.strategy.tracking.associationLoadFailed");
  } finally {
    if (token === loadToken) loading.value = false;
  }
}

function toRow(item: PerfStrategyL2): AssociationRow {
  const index = item.index ?? null;
  const indexId = item.index_id ?? index?.id ?? null;
  return {
    id: item.id ?? 0,
    name: item.name,
    measurementDimension: item.measurement_dimension ?? "",
    index,
    indexId,
    initialIndexId: indexId,
  };
}

function indexLabel(index: PerfStrategyIndexRef): string {
  return `${index.code ? `${index.code} ` : ""}${index.name} v${index.version}`;
}

function candidateLabel(item: PerfIndexItem): string {
  return `${item.code ? `${item.code} ` : ""}${item.name} v${item.version ?? 1}`;
}

/** 当前草稿值对应的指标；候选指标按可用处理，失效的已绑定指标回落到原始引用 */
function currentIndex(row: AssociationRow): PerfStrategyIndexRef | null {
  if (row.indexId == null) return null;
  if (row.index && row.index.id === row.indexId) return row.index;
  const item = candidateMap.value.get(row.indexId);
  if (!item) return null;
  return {
    id: row.indexId,
    uuid: item.uuid ?? "",
    version: item.version ?? 1,
    code: item.code ?? null,
    name: item.name,
    usable: true,
  };
}

/** ElTable 插槽的 row 是 Record<PropertyKey, any>，这里统一收敛为关联行 */
function currentIndexText(row: Record<string, any>): string {
  const index = currentIndex(row as AssociationRow);
  return index ? indexLabel(index) : "";
}

function currentIndexUnusable(row: Record<string, any>): boolean {
  return currentIndex(row as AssociationRow)?.usable === false;
}

/** 候选指标 + 不在候选中的已绑定指标（失效/停用），后者标记为不可用 */
function rowOptions(row: Record<string, any>): IndexOption[] {
  const target = row as AssociationRow;
  const options: IndexOption[] = [];
  if (target.index && !candidateMap.value.has(target.index.id)) {
    options.push({
      value: target.index.id,
      label: indexLabel(target.index),
      unusable: true,
    });
  }
  for (const item of candidates.value) {
    if (item.id == null) continue;
    options.push({ value: item.id, label: candidateLabel(item), unusable: false });
  }
  return options;
}

/** 清空选择时 Element Plus 可能给出空字符串，统一归一为 null */
function onIndexChange(row: Record<string, any>, value: number | string | null | undefined) {
  (row as AssociationRow).indexId =
    value === null || value === undefined || value === "" ? null : Number(value);
}

async function save() {
  if (!dirtyRows.value.length) {
    visible.value = false;
    return;
  }
  const savedYear = year.value;
  saving.value = true;
  try {
    for (const row of dirtyRows.value) {
      await PerfStrategyAPI.updateL2(row.id, { index_id: row.indexId });
    }
    ElMessage.success(t("module_perf.strategy.tracking.associationSaved"));
    emit("saved");
    visible.value = false;
  } catch {
    // 错误提示由 http 拦截器统一处理，保留弹窗与本地修改，便于重试
  } finally {
    // 可能已部分保存，下一次打开同年弹窗时重新拉取最新绑定
    treeCache.delete(savedYear);
    saving.value = false;
  }
}

defineExpose({ open });
</script>
