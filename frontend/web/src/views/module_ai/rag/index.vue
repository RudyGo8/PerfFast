<!-- 制度知识库：制度文档入库、条款预览、版本治理与原文检索测试 -->
<template>
  <div class="fa-full-height sop-workspace sop-page knowledge-page">
    <!-- 统计：全部由当前列表计算，不额外发请求 -->
    <FaStatGroup class="shrink-0" theme="ai" :items="statCards" />

    <!-- 检索测试：默认收起 -->
    <FaCard compact>
      <el-collapse v-model="searchCollapse">
        <el-collapse-item title="检索测试" name="search">
          <div class="flex flex-wrap items-center gap-2 mb-3">
            <el-input
              v-model="searchQuery"
              class="search-input"
              placeholder="输入问题，验证制度原文召回与来源引用"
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
              检索
            </el-button>
          </div>

          <el-alert
            v-for="conflict in conflicts"
            :key="conflict.category"
            class="mb-3"
            type="warning"
            show-icon
            :closable="false"
            :title="`「${optionLabel(CATEGORY_OPTIONS, conflict.category)}」存在 ${conflict.documents.length} 份并存版本`"
          >
            <div v-for="doc in conflict.documents" :key="doc.document_id">
              {{ doc.title }}（{{ doc.version_label || "无版本号" }}，{{
                doc.effective_date || "未填生效日期"
              }}，{{ optionLabel(SCOPE_OPTIONS, doc.scope_type) }}）
            </div>
          </el-alert>

          <el-empty v-if="searched && hits.length === 0" description="未检索到相关制度原文" />
          <div v-for="hit in hits" :key="hit.clause_id" class="hit-item">
            <div class="flex flex-wrap items-center gap-2 mb-1">
              <strong>{{ hit.title }}</strong>
              <el-tag v-if="hit.clause_no" size="small">{{ hit.clause_no }}</el-tag>
              <el-tag v-if="hit.section_path" size="small" type="info">{{
                hit.section_path
              }}</el-tag>
              <el-tag v-if="hit.page_number" size="small" type="info">
                第 {{ hit.page_number }} 页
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
    <FaCard
      class="knowledge-library"
      title="制度知识库"
      description="上传后自动解析条款并建立索引，供智能问答引用"
      theme="ai"
    >
      <template #actions>
        <el-button
          v-hasPerm="'module_ai:rag:upload'"
          type="primary"
          :icon="Upload"
          @click="openUpload"
        >
          上传制度
        </el-button>
      </template>

      <div class="flex flex-wrap items-center gap-2 mb-3">
        <el-select
          v-model="filters.category"
          style="width: 150px"
          placeholder="类别"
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
        <el-select
          v-model="filters.status"
          style="width: 130px"
          placeholder="状态"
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
        <el-input
          v-model="filters.keyword"
          style="width: 240px"
          placeholder="制度名称 / 文件名 / 文号"
          clearable
          @keyup.enter="load"
        />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>

      <el-table v-loading="loading" :data="documents" border stripe>
        <el-table-column label="制度名称" min-width="240">
          <template #default="{ row }">
            <div class="doc-title" :title="row.title">{{ row.title || row.filename }}</div>
            <div class="doc-subtitle" :title="row.filename">{{ row.filename }}</div>
          </template>
        </el-table-column>
        <el-table-column label="类别" width="110" align="center">
          <template #default="{ row }">
            {{ optionLabel(CATEGORY_OPTIONS, row.category) }}
          </template>
        </el-table-column>
        <el-table-column label="版本" width="140">
          <template #default="{ row }">
            <div>{{ row.version_label || "—" }}</div>
            <div class="doc-subtitle">{{ row.effective_date || "未填生效日期" }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="STATUS_TAG[row.status as KnowledgeStatus]">
              {{ optionLabel(STATUS_OPTIONS, row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="适用范围" width="120" align="center">
          <template #default="{ row }">
            <span v-if="row.scope_type === 'org'">全员</span>
            <span v-else>
              {{ optionLabel(SCOPE_OPTIONS, row.scope_type) }}（{{ row.scope_ids?.length ?? 0 }}）
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="clause_count" label="条款数" width="90" align="right" />
        <el-table-column label="索引状态" width="110" align="center">
          <template #default="{ row }">
            <el-tooltip
              :disabled="row.parse_status !== 'failed'"
              :content="row.parse_error || '解析失败'"
              placement="top"
            >
              <el-tag size="small" :type="PARSE_TAG[row.parse_status as ParseStatus]">
                {{ PARSE_LABEL[row.parse_status as ParseStatus] }}
              </el-tag>
            </el-tooltip>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="270" align="center" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openClauseDrawer(row as KnowledgeDocument)">
              条款预览
            </el-button>
            <el-button
              v-hasPerm="'module_ai:rag:upload'"
              type="primary"
              link
              :loading="reindexingId === row.document_id"
              @click="handleReindex(row as KnowledgeDocument)"
            >
              重建索引
            </el-button>
            <el-button
              v-hasPerm="'module_ai:rag:upload'"
              type="primary"
              link
              @click="openEdit(row as KnowledgeDocument)"
            >
              编辑信息
            </el-button>
            <el-button
              v-hasPerm="'module_ai:rag:delete'"
              type="danger"
              link
              @click="handleDelete(row as KnowledgeDocument)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无制度文档，上传后自动解析条款并建立索引" />
        </template>
      </el-table>

      <div v-if="loadError" class="mt-3 text-sm text-red-500">{{ loadError }}</div>
    </FaCard>

    <!-- 条款预览 -->
    <el-drawer
      v-model="drawerVisible"
      :title="`条款预览：${drawerDoc?.title || drawerDoc?.filename || ''}`"
      size="50%"
    >
      <div v-loading="drawerLoading">
        <el-empty v-if="!drawerLoading && clauses.length === 0" description="暂无条款数据" />
        <div v-for="clause in clauses" :key="clause.clause_id" class="hit-item">
          <div class="flex flex-wrap items-center gap-2 mb-1">
            <el-tag size="small">{{ clause.clause_no || `#${clause.seq}` }}</el-tag>
            <el-tag v-if="clause.section_path" size="small" type="info">
              {{ clause.section_path }}
            </el-tag>
            <el-tag v-if="clause.page_number" size="small" type="info">
              第 {{ clause.page_number }} 页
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
    </el-drawer>

    <!-- 上传：先填元数据再提交 -->
    <el-dialog
      v-model="uploadVisible"
      title="上传制度文档"
      width="560px"
      :close-on-click-modal="false"
    >
      <el-form :model="form" label-width="90px">
        <el-form-item label="制度文件" required>
          <el-upload
            :show-file-list="false"
            :http-request="handlePickFile"
            accept=".pdf,.docx,.doc,.xlsx,.xls,.md,.markdown,.txt"
          >
            <el-button :icon="Upload">选择文件</el-button>
          </el-upload>
          <span class="doc-subtitle ml-2">{{ uploadFile?.name || "未选择文件" }}</span>
        </el-form-item>
        <el-form-item label="制度名称">
          <el-input v-model="form.title" maxlength="255" clearable placeholder="留空取文件名" />
        </el-form-item>
        <el-form-item label="类别">
          <el-select v-model="form.category">
            <el-option
              v-for="item in CATEGORY_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="版本号">
          <el-input v-model="form.version_label" maxlength="32" clearable placeholder="如 V2.0" />
        </el-form-item>
        <el-form-item label="生效日期">
          <el-date-picker
            v-model="form.effective_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择生效日期"
          />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status">
            <el-option
              v-for="item in STATUS_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="适用范围">
          <el-select v-model="form.scope_type">
            <el-option
              v-for="item in SCOPE_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="敏感级别">
          <el-select v-model="form.sensitivity">
            <el-option
              v-for="item in SENSITIVITY_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="uploadVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="uploading"
          :disabled="!uploadFile"
          @click="submitUpload"
        >
          提交上传
        </el-button>
      </template>
    </el-dialog>

    <!-- 编辑制度信息 -->
    <el-dialog
      v-model="editVisible"
      title="编辑制度信息"
      width="560px"
      :close-on-click-modal="false"
    >
      <el-form :model="form" label-width="90px">
        <el-form-item label="制度名称">
          <el-input v-model="form.title" maxlength="255" clearable placeholder="留空取文件名" />
        </el-form-item>
        <el-form-item label="类别">
          <el-select v-model="form.category">
            <el-option
              v-for="item in CATEGORY_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="版本号">
          <el-input v-model="form.version_label" maxlength="32" clearable placeholder="如 V2.0" />
        </el-form-item>
        <el-form-item label="生效日期">
          <el-date-picker
            v-model="form.effective_date"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="选择生效日期"
          />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status">
            <el-option
              v-for="item in STATUS_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="适用范围">
          <el-select v-model="form.scope_type">
            <el-option
              v-for="item in SCOPE_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="敏感级别">
          <el-select v-model="form.sensitivity">
            <el-option
              v-for="item in SENSITIVITY_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { Refresh, Search, Upload } from "@element-plus/icons-vue";
import type { UploadRequestOptions } from "element-plus";
import { ElMessage, ElMessageBox } from "element-plus";
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";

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

defineOptions({ name: "AiRag" });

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
  { label: "经营合约", value: "contract" },
  { label: "组织绩效", value: "performance" },
  { label: "绩效考核", value: "appraisal" },
  { label: "指标库", value: "index" },
  { label: "审批规范", value: "approval" },
  { label: "其他", value: "other" },
];
const STATUS_OPTIONS: Option[] = [
  { label: "草稿", value: "draft" },
  { label: "现行", value: "effective" },
  { label: "已替代", value: "superseded" },
  { label: "已失效", value: "expired" },
];
const SCOPE_OPTIONS: Option[] = [
  { label: "全员", value: "org" },
  { label: "部门", value: "dept" },
  { label: "个人", value: "personal" },
];
const SENSITIVITY_OPTIONS: Option[] = [
  { label: "公开", value: "public" },
  { label: "内部", value: "internal" },
  { label: "受限", value: "restricted" },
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
const PARSE_LABEL: Record<ParseStatus, string> = {
  pending: "待索引",
  running: "索引中",
  indexed: "已索引",
  failed: "索引失败",
};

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

const clauseCount = computed(() =>
  documents.value.reduce((sum, item) => sum + (item.clause_count || 0), 0)
);
const indexedCount = computed(
  () => documents.value.filter((item) => item.parse_status === "indexed").length
);
const failedCount = computed(
  () => documents.value.filter((item) => item.parse_status === "failed").length
);

async function load() {
  loading.value = true;
  loadError.value = "";
  try {
    const res = await KnowledgeAPI.list({
      category: filters.category || undefined,
      status: filters.status || undefined,
      keyword: filters.keyword.trim() || undefined,
    });
    documents.value = res.data?.data?.documents ?? [];
  } catch (e: unknown) {
    // 具体错误由请求拦截器统一弹出，这里只留行内兜底提示
    loadError.value = e instanceof Error ? e.message : "加载制度清单失败";
  } finally {
    loading.value = false;
  }
}

// ── 条款预览 ────────────────────────────────────────────────────────────────
const drawerVisible = ref(false);
const drawerLoading = ref(false);
const drawerDoc = ref<KnowledgeDocument | null>(null);
const clauses = ref<KnowledgeClause[]>([]);
const clauseTotal = ref(0);
const clausePage = ref(1);

async function loadClauses() {
  const doc = drawerDoc.value;
  if (!doc) return;
  drawerLoading.value = true;
  try {
    const res = await KnowledgeAPI.clauses(doc.document_id, clausePage.value, CLAUSE_PAGE_SIZE);
    clauses.value = res.data?.data?.items ?? [];
    clauseTotal.value = res.data?.data?.total ?? 0;
  } catch {
    // 失败提示由请求拦截器统一弹出
  } finally {
    drawerLoading.value = false;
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
const form = reactive<DocumentForm>({
  title: "",
  category: "other",
  version_label: "",
  effective_date: "",
  status: "effective",
  scope_type: "org",
  sensitivity: "internal",
});
const uploadVisible = ref(false);
const uploadFile = ref<File | null>(null);
const uploading = ref(false);
const editVisible = ref(false);
const editId = ref("");
const saving = ref(false);
const pollTimers = new Set<number>();

function resetForm() {
  form.title = "";
  form.category = "other";
  form.version_label = "";
  form.effective_date = "";
  form.status = "effective";
  form.scope_type = "org";
  form.sensitivity = "internal";
}

function buildMeta(): KnowledgeDocumentMeta {
  return {
    title: form.title.trim(),
    category: form.category,
    version_label: form.version_label.trim(),
    effective_date: form.effective_date || null,
    status: form.status,
    scope_type: form.scope_type,
    sensitivity: form.sensitivity,
  };
}

function openUpload() {
  resetForm();
  uploadFile.value = null;
  uploadVisible.value = true;
}

/** 自定义上传：只接管选中的文件，等元数据填完再提交 */
async function handlePickFile(options: UploadRequestOptions) {
  uploadFile.value = options.file;
}

async function submitUpload() {
  const file = uploadFile.value;
  if (!file) return;
  uploading.value = true;
  try {
    const res = await KnowledgeAPI.upload(file, buildMeta());
    const data = res.data?.data;
    uploadVisible.value = false;
    if (data?.task_id) {
      ElMessage.info("文档已提交后台解析入库");
      pollTask(data.task_id);
    } else {
      ElMessage.success(`入库完成：${data?.clauses ?? 0} 条条款`);
    }
    await load();
  } catch {
    // 失败提示由请求拦截器统一弹出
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
        ElMessage.success("制度文档解析入库完成");
      } else if (task?.status === "failed" || task?.status === "cancelled") {
        finished = true;
        ElMessage.error(task.error || "制度文档解析入库失败");
      }
    } catch {
      // 进度查询失败即停止轮询，错误提示由请求拦截器统一弹出
      finished = true;
    } finally {
      busy = false;
    }
    if (!finished && attempts < POLL_MAX_TIMES) return;
    stopPoll(timer);
    if (!finished) ElMessage.warning("入库任务超时，请稍后刷新列表查看结果");
    await load();
  }, POLL_INTERVAL_MS);
  pollTimers.add(timer);
}

function openEdit(row: KnowledgeDocument) {
  editId.value = row.document_id;
  form.title = row.title;
  form.category = row.category;
  form.version_label = row.version_label;
  form.effective_date = row.effective_date;
  form.status = row.status;
  form.scope_type = row.scope_type;
  form.sensitivity = row.sensitivity;
  editVisible.value = true;
}

async function submitEdit() {
  saving.value = true;
  try {
    await KnowledgeAPI.update(editId.value, buildMeta());
    ElMessage.success("制度信息已更新");
    editVisible.value = false;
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
    ElMessage.success(`索引重建完成：${res.data?.data?.clauses ?? 0} 条条款`);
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
      `删除后「${row.title || row.filename}」及其条款不可恢复，确定？`,
      "删除制度",
      { type: "warning" }
    );
  } catch {
    return; // 用户取消
  }
  try {
    await KnowledgeAPI.remove(row.document_id);
    ElMessage.success("已删除");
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
  { key: "documents", label: "文档数", value: documents.value.length },
  { key: "clauses", label: "条款总数", value: clauseCount.value },
  { key: "indexed", label: "已索引数", value: indexedCount.value },
  { key: "failed", label: "索引失败数", value: failedCount.value, tone: "danger" as const },
]);

onBeforeUnmount(() => {
  pollTimers.forEach((timer) => window.clearInterval(timer));
  pollTimers.clear();
});
</script>

<style scoped>
.knowledge-library {
  flex: 1;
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
