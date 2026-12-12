<template>
  <div class="fa-full-height sop-workspace sop-page knowledge-page">
    <!-- 顶部筛选与批量上传 -->
    <FaSearchBar class="shrink-0" :items="searchItems" :show-reset="false" @search="load">
      <template #category>
        <el-select
          v-model="filters.category"
          :placeholder="t('module_ai.knowledge.category')"
          clearable
          @change="load"
        >
          <el-option
            v-for="item in CATEGORY_OPTIONS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </template>
      <template #status>
        <el-select
          v-model="filters.status"
          :placeholder="t('module_ai.knowledge.status')"
          clearable
          @change="load"
        >
          <el-option
            v-for="item in STATUS_OPTIONS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </template>
      <template #keyword>
        <el-input
          v-model="filters.keyword"
          :placeholder="t('knowledgeManagement.searchFilename')"
          clearable
          @clear="load"
        />
      </template>
      <template #actions>
        <el-button :icon="Refresh" :loading="loading" @click="load">
          {{ t("knowledgeManagement.refresh") }}
        </el-button>
        <el-button
          v-hasPerm="'module_ai:rag:upload'"
          type="primary"
          :icon="Upload"
          :loading="uploading"
          @click="fileInput?.click()"
        >
          {{ t("knowledgeManagement.batchUpload") }}
        </el-button>
      </template>
    </FaSearchBar>
    <input
      ref="fileInput"
      type="file"
      accept=".pdf,.docx,.xlsx,.md,.markdown,.txt"
      multiple
      hidden
      @change="handleBatchUpload"
    />

    <!-- 统计：全部由当前列表计算，不额外发请求 -->
    <FaStatGroup class="shrink-0" :items="statCards" />

    <!-- 检索测试：默认收起 -->
    <FaCard compact>
      <el-collapse v-model="searchCollapse">
        <el-collapse-item :title="t('module_ai.knowledge.retrievalTest')" name="search">
          <div class="flex flex-wrap items-center gap-2 mb-3">
            <el-input
              v-model="searchQuery"
              class="search-input"
              :placeholder="t('module_ai.knowledge.searchPlaceholder')"
              clearable
              @keyup.enter="handleSearch"
            />
            <span class="text-xs text-(--el-text-color-secondary)">top_k</span>
            <el-input-number v-model="topK" :min="1" :max="20" />
            <el-button
              type="primary"
              :icon="Search"
              :loading="searching"
              :disabled="!searchQuery.trim()"
              @click="handleSearch"
            >
              {{ t("module_ai.knowledge.search") }}
            </el-button>
          </div>

          <el-alert
            v-for="conflict in conflicts"
            :key="conflict.category"
            class="mb-3"
            type="warning"
            show-icon
            :closable="false"
            :title="
              t('module_ai.knowledge.conflictTitle', {
                category: optionLabel(CATEGORY_OPTIONS, conflict.category),
                count: conflict.documents.length,
              })
            "
          >
            <div v-for="doc in conflict.documents" :key="doc.document_id">
              {{ doc.title }}（{{ doc.version_label || t("module_ai.knowledge.noVersion") }}，{{
                doc.effective_date || t("module_ai.knowledge.noEffectiveDate")
              }}，{{ optionLabel(SCOPE_OPTIONS, doc.scope_type) }}）
            </div>
          </el-alert>

          <el-empty
            v-if="searched && hits.length === 0"
            :description="t('module_ai.knowledge.noHits')"
          />
          <div v-for="hit in hits" :key="hit.clause_id" class="hit-item">
            <div class="flex flex-wrap items-center gap-2 mb-1">
              <strong>{{ hit.title }}</strong>
              <el-tag v-if="hit.clause_no" size="small">{{ hit.clause_no }}</el-tag>
              <el-tag v-if="hit.section_path" size="small" type="info">{{
                hit.section_path
              }}</el-tag>
              <el-tag v-if="hit.page_number" size="small" type="info">
                {{ t("module_ai.knowledge.pageNumber", { page: hit.page_number }) }}
              </el-tag>
              <el-tag v-if="hit.version_label" size="small" type="warning">
                {{ hit.version_label }}
              </el-tag>
              <el-tag size="small" type="success">score {{ hit.score.toFixed(4) }}</el-tag>
            </div>
            <p class="hit-text">{{ clip(hit.text) }}</p>
          </div>
        </el-collapse-item>
      </el-collapse>
    </FaCard>

    <!-- 制度清单 -->
    <FaCard class="knowledge-library">
      <FaTable
        :loading="loading"
        :data="documents"
        :columns="columns"
        :empty-text="loadError || t('knowledgeManagement.empty')"
        row-key="document_id"
      >
        <template #filename="{ row }">
          <div class="doc-title" :title="row.title">{{ row.title || row.filename }}</div>
          <div v-if="row.title && row.title !== row.filename" class="doc-subtitle">
            {{ row.filename }}
          </div>
        </template>
        <template #file_type="{ row }">
          <el-tag size="small" effect="plain">{{ row.file_type.toUpperCase() }}</el-tag>
        </template>
        <template #status="{ row }">
          <el-tag size="small" :type="STATUS_TAG[row.status as KnowledgeStatus]">
            {{ optionLabel(STATUS_OPTIONS, row.status) }}
          </el-tag>
        </template>
        <template #parse_status="{ row }">
          <FaInfoTip
            :disabled="row.parse_status !== 'failed' && !row.parse_warnings?.length"
            :content="row.parse_error || row.parse_warnings?.join('；')"
            placement="top"
          >
            <el-tag size="small" :type="PARSE_TAG[row.parse_status as ParseStatus]">
              {{
                row.parse_status === "indexed" && !row.vector_indexed
                  ? t("knowledgeManagement.keywordIndexed")
                  : t(`knowledgeManagement.parseStatus.${row.parse_status}`)
              }}
            </el-tag>
          </FaInfoTip>
        </template>
        <template #operation="{ row }">
          <el-button type="primary" link @click="openClauseDrawer(row)">
            {{ t("knowledgeManagement.preview") }}
          </el-button>
          <el-button
            v-hasPerm="'module_ai:rag:upload'"
            type="primary"
            link
            :loading="reindexingId === row.document_id"
            @click="handleReindex(row)"
          >
            {{ t("module_ai.knowledge.reindex") }}
          </el-button>
          <el-button v-hasPerm="'module_ai:rag:upload'" type="primary" link @click="openEdit(row)">
            {{ t("module_ai.knowledge.editInfo") }}
          </el-button>
          <el-button
            v-hasPerm="'module_ai:rag:delete'"
            type="danger"
            link
            @click="handleDelete(row)"
          >
            {{ t("common.delete") }}
          </el-button>
        </template>
      </FaTable>
    </FaCard>

    <FaDrawer
      v-model="drawerVisible"
      :title="
        t('knowledgeManagement.previewTitle', {
          filename: drawerDoc?.title || drawerDoc?.filename || '',
        })
      "
      size="50%"
    >
      <div v-loading="drawerLoading">
        <el-empty
          v-if="!drawerLoading && clauses.length === 0"
          :description="t('module_ai.knowledge.noClauses')"
        />
        <div v-for="clause in clauses" :key="clause.clause_id" class="hit-item">
          <div class="flex flex-wrap items-center gap-2 mb-1">
            <el-tag size="small">{{ clause.clause_no || `#${clause.seq}` }}</el-tag>
            <el-tag v-if="clause.section_path" size="small" type="info">
              {{ clause.section_path }}
            </el-tag>
            <el-tag v-if="clause.page_number" size="small" type="info">
              {{ t("module_ai.knowledge.pageNumber", { page: clause.page_number }) }}
            </el-tag>
          </div>
          <p class="hit-text">{{ clause.text }}</p>
        </div>
      </div>
      <template #footer>
        <el-pagination
          v-if="clauseTotal > 0"
          layout="total, prev, next"
          :current-page="clausePage"
          :page-size="CLAUSE_PAGE_SIZE"
          :total="clauseTotal"
          @current-change="changeClausePage"
        />
      </template>
    </FaDrawer>

    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      :form-mode="dialogVisible.type"
      :confirm-loading="saving"
      width="560px"
      :close-on-click-modal="false"
      @cancel="closeDialog"
      @confirm="submitEdit"
    >
      <FaForm
        v-model="form"
        :items="formItems"
        label-width="90"
        :span="24"
        :show-reset="false"
        :show-submit="false"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import { Refresh, Search, Upload } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";

import FaCard from "@/components/cards/fa-card/index.vue";
import FaStatGroup from "@/components/cards/fa-stat-group/index.vue";
import FaForm, { type FormItem } from "@/components/forms/fa-form/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import { useCrudDialog } from "@/hooks/core/useCrudDialog";
import type { ColumnOption } from "@/types/component";

import type {
  KnowledgeClause,
  KnowledgeDocument,
  KnowledgeDocumentMeta,
  KnowledgeHit,
  KnowledgeScope,
  KnowledgeSensitivity,
  KnowledgeStatus,
} from "@/api/module_ai/knowledge";
import { KnowledgeAPI } from "@/api/module_ai/knowledge";

defineOptions({ name: "AiKnowledge" });

const { t } = useI18n();
const { dialogVisible, openDialog, closeDialog } = useCrudDialog();

type Option = { label: string; value: string };
type ParseStatus = KnowledgeDocument["parse_status"];
/** 并存版本提示里后端只回传这几个字段 */
type ConflictDocument = {
  document_id: string;
  title: string;
  version_label: string;
  effective_date: string;
  scope_type: string;
};
type KnowledgeConflict = { category: string; documents: ConflictDocument[] };
/** 上传与编辑共用的元数据表单 */
type DocumentForm = {
  title: string;
  category: string;
  version_label: string;
  effective_date: string;
  status: KnowledgeStatus;
  scope_type: KnowledgeScope;
  sensitivity: KnowledgeSensitivity;
};

const CATEGORY_OPTIONS: Option[] = [
  { label: t("module_ai.knowledge.categoryOption.contract"), value: "contract" },
  { label: t("module_ai.knowledge.categoryOption.performance"), value: "performance" },
  { label: t("module_ai.knowledge.categoryOption.appraisal"), value: "appraisal" },
  { label: t("module_ai.knowledge.categoryOption.index"), value: "index" },
  { label: t("module_ai.knowledge.categoryOption.approval"), value: "approval" },
  { label: t("module_ai.knowledge.categoryOption.other"), value: "other" },
];
const STATUS_OPTIONS: Option[] = [
  { label: t("module_ai.knowledge.statusOption.draft"), value: "draft" },
  { label: t("module_ai.knowledge.statusOption.effective"), value: "effective" },
  { label: t("module_ai.knowledge.statusOption.superseded"), value: "superseded" },
  { label: t("module_ai.knowledge.statusOption.expired"), value: "expired" },
];
const SCOPE_OPTIONS: Option[] = [
  { label: t("module_ai.knowledge.scopeOption.org"), value: "org" },
  { label: t("module_ai.knowledge.scopeOption.dept"), value: "dept" },
  { label: t("module_ai.knowledge.scopeOption.personal"), value: "personal" },
];
const SENSITIVITY_OPTIONS: Option[] = [
  { label: t("module_ai.knowledge.sensitivityOption.public"), value: "public" },
  { label: t("module_ai.knowledge.sensitivityOption.internal"), value: "internal" },
  { label: t("module_ai.knowledge.sensitivityOption.restricted"), value: "restricted" },
];

const STATUS_TAG: Record<KnowledgeStatus, "success" | "info" | "warning" | "danger"> = {
  draft: "info",
  effective: "success",
  superseded: "warning",
  expired: "danger",
};
const PARSE_TAG: Record<ParseStatus, "success" | "info" | "danger"> = {
  pending: "info",
  running: "info",
  indexed: "success",
  failed: "danger",
};
const columns = computed<ColumnOption<KnowledgeDocument>[]>(() => [
  { prop: "filename", label: t("knowledgeManagement.filename"), minWidth: 250, useSlot: true },
  { prop: "file_type", label: t("knowledgeManagement.type"), width: 100, useSlot: true },
  { prop: "clause_count", label: t("knowledgeManagement.chunkCount"), width: 100 },
  { prop: "status", label: t("module_ai.knowledge.status"), width: 100, useSlot: true },
  { prop: "parse_status", label: t("knowledgeManagement.indexStatus"), width: 125, useSlot: true },
  {
    prop: "operation",
    label: t("module_ai.knowledge.actions"),
    minWidth: 285,
    align: "right",
    useSlot: true,
  },
]);

const CLAUSE_PAGE_SIZE = 20;
const POLL_INTERVAL_MS = 2000;
const POLL_MAX_TIMES = 60;
const HIT_TEXT_LIMIT = 200;

// ── 列表与筛选 ──────────────────────────────────────────────────────────────
const documents = ref<KnowledgeDocument[]>([]);
const loading = ref(false);
const loadError = ref("");
const reindexingId = ref("");
const filters = reactive({ category: "", status: "", keyword: "" });
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "category", label: t("module_ai.knowledge.category") },
  { key: "status", label: t("module_ai.knowledge.status") },
  { key: "keyword", label: t("module_ai.knowledge.documentName") },
]);

const clauseCount = computed(() =>
  documents.value.reduce((sum, item) => sum + (item.clause_count || 0), 0)
);
const indexedCount = computed(
  () => documents.value.filter((item) => item.parse_status === "indexed").length
);
const failedCount = computed(
  () => documents.value.filter((item) => item.parse_status === "failed").length
);

let listRequest = 0;

async function load() {
  const requestId = ++listRequest;
  loading.value = true;
  loadError.value = "";
  try {
    const res = await KnowledgeAPI.list({
      category: filters.category || undefined,
      status: filters.status || undefined,
      keyword: filters.keyword.trim() || undefined,
    });
    if (requestId === listRequest) documents.value = res.data?.data?.documents ?? [];
  } catch (e: unknown) {
    // 具体错误由请求拦截器统一弹出，这里只留行内兜底提示
    if (requestId === listRequest) {
      loadError.value = e instanceof Error ? e.message : t("knowledgeManagement.loadFailed");
    }
  } finally {
    if (requestId === listRequest) loading.value = false;
  }
}

// ── 条款预览 ────────────────────────────────────────────────────────────────
const drawerVisible = ref(false);
const drawerLoading = ref(false);
const drawerDoc = ref<KnowledgeDocument | null>(null);
const clauses = ref<KnowledgeClause[]>([]);
const clauseTotal = ref(0);
const clausePage = ref(1);

let clauseRequest = 0;

async function loadClauses() {
  const doc = drawerDoc.value;
  if (!doc) return;
  const requestId = ++clauseRequest;
  drawerLoading.value = true;
  try {
    const res = await KnowledgeAPI.clauses(doc.document_id, clausePage.value, CLAUSE_PAGE_SIZE);
    if (requestId !== clauseRequest) return;
    clauses.value = res.data?.data?.items ?? [];
    clauseTotal.value = res.data?.data?.total ?? 0;
  } catch {
    // 失败提示由请求拦截器统一弹出
  } finally {
    if (requestId === clauseRequest) drawerLoading.value = false;
  }
}

function openClauseDrawer(row: KnowledgeDocument) {
  drawerDoc.value = row;
  clausePage.value = 1;
  clauses.value = [];
  clauseTotal.value = 0;
  drawerVisible.value = true;
  void loadClauses();
}

function changeClausePage(page: number) {
  clausePage.value = page;
  void loadClauses();
}

// ── 上传 / 编辑 ─────────────────────────────────────────────────────────────
const form = ref<DocumentForm>({
  title: "",
  category: "other",
  version_label: "",
  effective_date: "",
  status: "effective",
  scope_type: "org",
  sensitivity: "internal",
});
const formItems: FormItem[] = [
  {
    label: t("module_ai.knowledge.documentName"),
    key: "title",
    type: "input",
    props: { maxlength: 255 },
  },
  {
    label: t("module_ai.knowledge.category"),
    key: "category",
    type: "select",
    props: { options: CATEGORY_OPTIONS },
  },
  {
    label: t("module_ai.knowledge.version"),
    key: "version_label",
    type: "input",
    props: { maxlength: 32 },
  },
  {
    label: t("module_ai.knowledge.effectiveDate"),
    key: "effective_date",
    type: "date",
    props: { valueFormat: "YYYY-MM-DD" },
  },
  {
    label: t("module_ai.knowledge.status"),
    key: "status",
    type: "select",
    props: { options: STATUS_OPTIONS },
  },
  {
    label: t("module_ai.knowledge.scope"),
    key: "scope_type",
    type: "select",
    props: { options: SCOPE_OPTIONS },
  },
  {
    label: t("module_ai.knowledge.sensitivity"),
    key: "sensitivity",
    type: "select",
    props: { options: SENSITIVITY_OPTIONS },
  },
];
const fileInput = ref<HTMLInputElement | null>(null);
const uploading = ref(false);
const editId = ref("");
const saving = ref(false);
const pollTimers = new Set<number>();

async function handleBatchUpload(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = "";
  if (!files.length || uploading.value) return;

  uploading.value = true;
  let indexed = 0;
  let queued = 0;
  let failed = 0;
  try {
    for (const file of files) {
      try {
        const { data } = await KnowledgeAPI.upload(file, {}, { publishNew: true });
        if (data.data.task_id) {
          queued += 1;
          pollTask(data.data.task_id);
        } else {
          indexed += 1;
        }
      } catch {
        failed += 1;
      }
    }
    const summary = t("knowledgeManagement.uploadSummary", { indexed, queued, failed });
    if (failed) ElMessage.warning(summary);
    else ElMessage.success(summary);
    await load();
  } finally {
    uploading.value = false;
  }
}

function stopPoll(timer: number) {
  window.clearInterval(timer);
  pollTimers.delete(timer);
}

/** 异步入库任务：每 2 秒轮询一次，最多 60 次；完成、失败或超时都提示并刷新列表 */
function pollTask(taskId: string) {
  let attempts = 0;
  let busy = false;
  const timer = window.setInterval(async () => {
    if (busy) return;
    busy = true;
    attempts += 1;
    let finished = false;
    try {
      const res = await KnowledgeAPI.task(taskId);
      const task = res.data?.data;
      if (task?.status === "completed") {
        finished = true;
        ElMessage.success(t("module_ai.knowledge.parseDone"));
      } else if (task?.status === "failed" || task?.status === "cancelled") {
        finished = true;
        ElMessage.error(task.error || t("module_ai.knowledge.parseFailed"));
      }
    } catch {
      // 进度查询失败即停止轮询，错误提示由请求拦截器统一弹出
      finished = true;
    } finally {
      busy = false;
    }
    if (!finished && attempts < POLL_MAX_TIMES) return;
    stopPoll(timer);
    if (!finished) ElMessage.warning(t("module_ai.knowledge.parseTimeout"));
    await load();
  }, POLL_INTERVAL_MS);
  pollTimers.add(timer);
}

function openEdit(row: KnowledgeDocument) {
  editId.value = row.document_id;
  form.value = {
    title: row.title,
    category: row.category,
    version_label: row.version_label,
    effective_date: row.effective_date,
    status: row.status,
    scope_type: row.scope_type,
    sensitivity: row.sensitivity,
  };
  openDialog("update", t("module_ai.knowledge.editDocument"));
}

async function submitEdit() {
  saving.value = true;
  const meta: KnowledgeDocumentMeta = {
    ...form.value,
    title: form.value.title.trim(),
    version_label: form.value.version_label.trim(),
    effective_date: form.value.effective_date || null,
  };
  try {
    await KnowledgeAPI.update(editId.value, meta);
    ElMessage.success(t("module_ai.knowledge.updateSuccess"));
    closeDialog();
    await load();
  } catch {
    // 失败提示由请求拦截器统一弹出
  } finally {
    saving.value = false;
  }
}

async function handleReindex(row: KnowledgeDocument) {
  reindexingId.value = row.document_id;
  try {
    const res = await KnowledgeAPI.reindex(row.document_id);
    ElMessage.success(
      t("module_ai.knowledge.reindexDone", { count: res.data?.data?.clauses ?? 0 })
    );
    await load();
  } catch {
    // 失败提示由请求拦截器统一弹出
  } finally {
    reindexingId.value = "";
  }
}

async function handleDelete(row: KnowledgeDocument) {
  try {
    await ElMessageBox.confirm(
      t("module_ai.knowledge.deleteConfirm", { name: row.title || row.filename }),
      t("module_ai.knowledge.deleteTitle"),
      { type: "warning" }
    );
  } catch {
    return; // 用户取消
  }
  try {
    await KnowledgeAPI.remove(row.document_id);
    ElMessage.success(t("module_ai.knowledge.deleted"));
    await load();
  } catch {
    // 失败提示由请求拦截器统一弹出
  }
}

// ── 检索测试 ────────────────────────────────────────────────────────────────
const searchCollapse = ref<string[]>([]);
const searchQuery = ref("");
const topK = ref(5);
const searching = ref(false);
const searched = ref(false);
const hits = ref<KnowledgeHit[]>([]);
const conflicts = ref<KnowledgeConflict[]>([]);

async function handleSearch() {
  const query = searchQuery.value.trim();
  if (!query) return;
  searching.value = true;
  try {
    const res = await KnowledgeAPI.search({ query, top_k: topK.value });
    hits.value = res.data?.data?.hits ?? [];
    conflicts.value = (res.data?.data?.conflicts ?? []) as KnowledgeConflict[];
    searched.value = true;
  } catch {
    // 失败提示由请求拦截器统一弹出
  } finally {
    searching.value = false;
  }
}

// ── 展示辅助 ────────────────────────────────────────────────────────────────
function optionLabel(options: Option[], value: string): string {
  return options.find((item) => item.value === value)?.label ?? value;
}

function clip(text: string): string {
  return text.length > HIT_TEXT_LIMIT ? `${text.slice(0, HIT_TEXT_LIMIT)}…` : text;
}

onMounted(load);

const statCards = computed(() => [
  {
    key: "documents",
    label: t("knowledgeManagement.documentCount"),
    value: documents.value.length,
  },
  { key: "clauses", label: t("knowledgeManagement.totalChunks"), value: clauseCount.value },
  { key: "indexed", label: t("module_ai.knowledge.indexedCount"), value: indexedCount.value },
  {
    key: "failed",
    label: t("module_ai.knowledge.failedCount"),
    value: failedCount.value,
    tone: "danger" as const,
  },
]);

onBeforeUnmount(() => {
  pollTimers.forEach((timer) => window.clearInterval(timer));
  pollTimers.clear();
});
</script>

<style scoped>
.knowledge-library {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: var(--fa-list-min-height);
}

.search-input {
  width: 360px;
}

.doc-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-subtitle {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.hit-item {
  padding: 10px 12px;
  margin-bottom: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.hit-text {
  margin: 0;
  font-size: var(--font-size-data);
  line-height: 1.6;
  overflow-wrap: break-word;
  white-space: pre-wrap;
}
</style>
