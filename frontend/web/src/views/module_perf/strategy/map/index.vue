<!-- 战略地图：战略 → 一级策略 → 二级策略的层级画布（纯 CSS + SVG 贝塞尔连线，不引入额外图形依赖） -->
<template>
  <div class="fa-full-height flex flex-col">
    <!-- 请求失败 -->
    <ElCard v-if="error" class="fa-card-xs mt-0" shadow="hover">
      <ElResult icon="error" :title="t('module_perf.common.errorTitle')" :sub-title="error">
        <template #extra>
          <ElButton type="primary" @click="loadData">{{ t("module_perf.common.retry") }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <!-- 真实空数据 -->
    <ElCard v-else-if="!loading && !tree.length" class="fa-card-xs mt-0" shadow="hover">
      <ElEmpty :image-size="120" :description="t('module_perf.strategy.map.empty')" />
    </ElCard>

    <template v-else>
      <!-- 工具栏 -->
      <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-3">
          <ElInput
            v-model="keyword"
            :placeholder="t('module_perf.strategy.map.searchPlaceholder')"
            clearable
            class="max-w-xs shrink-0"
          >
            <template #prefix
              ><ElIcon><Search /></ElIcon
            ></template>
          </ElInput>
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">{{
              t("module_perf.strategy.map.riskFilter")
            }}</span>
            <ElSelect v-model="riskFilter" class="w-32 shrink-0">
              <ElOption :value="'all'" :label="t('module_perf.strategy.map.all')" />
              <ElOption
                v-for="risk in RISK_STATUSES"
                :key="risk"
                :value="risk"
                :label="t(`module_perf.strategy.risk.${risk}`)"
              />
            </ElSelect>
          </div>
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">{{
              t("module_perf.strategy.map.progressFilter")
            }}</span>
            <ElSelect v-model="progressFilter" class="w-32 shrink-0">
              <ElOption :value="'all'" :label="t('module_perf.strategy.map.all')" />
              <ElOption
                v-for="grade in PROGRESS_GRADES"
                :key="grade"
                :value="grade"
                :label="t(`module_perf.strategy.status.${grade}`)"
              />
            </ElSelect>
          </div>
          <div class="ml-auto flex items-center gap-1">
            <ElButton
              :icon="ZoomOut"
              circle
              :title="t('module_perf.strategy.map.zoomOut')"
              @click="zoomBy(0.9)"
            />
            <span class="w-12 text-center text-sm text-(--el-text-color-secondary)"
              >{{ Math.round(scale * 100) }}%</span
            >
            <ElButton
              :icon="ZoomIn"
              circle
              :title="t('module_perf.strategy.map.zoomIn')"
              @click="zoomBy(1.1)"
            />
            <ElButton
              :icon="FullScreen"
              circle
              :title="t('module_perf.strategy.map.reset')"
              @click="resetView"
            />
            <ElButton
              :icon="Refresh"
              circle
              :loading="loading"
              :title="t('module_perf.strategy.map.refresh')"
              @click="loadData"
            />
          </div>
        </div>
        <div class="mt-2 text-xs text-(--el-text-color-placeholder)">
          {{ t("module_perf.strategy.map.hint") }}
          <span v-if="isFiltering" class="ml-2 text-(--el-color-primary)">
            {{ t("module_perf.strategy.map.matched", { count: highlightIds.size }) }}
          </span>
        </div>
      </ElCard>

      <!-- 画布 -->
      <ElCard
        v-loading="loading"
        class="fa-card-xs mt-3 min-h-0 flex-1"
        shadow="hover"
        body-class="strategy-canvas-body"
      >
        <div
          ref="canvasRef"
          class="strategy-canvas"
          :class="{ 'is-panning': panning }"
          @pointerdown="startPan"
          @pointermove="movePan"
          @pointerup="endPan"
          @pointerleave="endPan"
          @wheel.prevent="onWheel"
        >
          <div
            class="strategy-canvas__inner"
            :style="{ transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})` }"
          >
            <svg
              class="strategy-canvas__edges"
              :width="totalSize.width"
              :height="totalSize.height"
              :viewBox="`0 0 ${totalSize.width} ${totalSize.height}`"
            >
              <path
                v-for="edge in edges"
                :key="edge.key"
                :d="edge.path"
                fill="none"
                :stroke="edge.color"
                stroke-width="1.5"
                :opacity="edge.dimmed ? 0.15 : 0.55"
              />
            </svg>

            <div
              v-for="node in visibleNodes"
              :key="node.id"
              class="strategy-node"
              :class="[
                `is-${node.level}`,
                { 'is-dimmed': node.dimmed, 'is-selected': selected?.id === node.id },
              ]"
              :style="{
                left: `${node.x}px`,
                top: `${node.y}px`,
                width: `${node.width}px`,
                height: `${node.height}px`,
              }"
              @click.stop="selectNode(node)"
            >
              <div
                class="strategy-node__title"
                :style="{
                  fontSize: `${node.fontSize}px`,
                  lineHeight: `${node.lineHeight}px`,
                  WebkitLineClamp: node.lines,
                }"
              >
                {{ node.name }}
              </div>
              <div class="strategy-node__meta">
                <template v-if="node.level === 'company'">
                  {{ t("module_perf.strategy.map.strategyCount", { count: node.childrenCount }) }}
                </template>
                <template v-else-if="node.level === 'strategy'">
                  <span>{{ node.ownerName || "—" }}</span>
                  <span class="strategy-node__percent">{{ node.progressPercent }}%</span>
                  <span
                    class="strategy-node__dot"
                    :style="{ backgroundColor: riskColor(node.riskStatus) }"
                  />
                </template>
                <template v-else-if="node.level === 'level1'">
                  <span>{{ node.ownerName || "—" }}</span>
                  <span class="strategy-node__percent">{{ node.progressPercent }}%</span>
                  <span
                    class="strategy-node__dot"
                    :style="{ backgroundColor: riskColor(node.riskStatus) }"
                  />
                </template>
                <template v-else>
                  <span class="strategy-node__dept">{{ node.deptName || "—" }}</span>
                  <span class="strategy-node__untracked">{{
                    t("module_perf.strategy.map.untracked")
                  }}</span>
                </template>
              </div>
              <div
                v-if="node.progressPercent !== null && node.level !== 'company'"
                class="strategy-node__bar"
              >
                <span
                  :style="{
                    width: `${Math.min(100, node.progressPercent)}%`,
                    backgroundColor: progressColor(node.progressGrade),
                  }"
                />
              </div>
              <button
                v-if="node.childrenCount && node.level !== 'company'"
                type="button"
                class="strategy-node__toggle"
                :title="
                  node.collapsed
                    ? t('module_perf.strategy.map.expand')
                    : t('module_perf.strategy.map.collapse')
                "
                @click.stop="toggleExpand(node.id)"
              >
                <ElIcon :size="12">
                  <ArrowDown v-if="!node.collapsed" />
                  <ArrowRight v-else />
                </ElIcon>
              </button>
            </div>
          </div>
        </div>
      </ElCard>
    </template>

    <!-- 节点详情 -->
    <ElDrawer v-model="drawerVisible" :size="440" :title="selected?.name" append-to-body>
      <template v-if="selected">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <ElTag size="small" type="primary" effect="plain">{{ levelLabel(selected.level) }}</ElTag>
          <ElTag
            v-if="selected.riskStatus"
            :type="riskTagType(selected.riskStatus)"
            effect="light"
            size="small"
          >
            {{ t(`module_perf.strategy.risk.${selected.riskStatus}`) }}
          </ElTag>
          <ElTag v-if="selected.progressGrade" type="info" effect="plain" size="small">
            {{ t(`module_perf.strategy.status.${selected.progressGrade}`) }}
          </ElTag>
        </div>

        <template v-if="selected.level === 'company'">
          <ElDescriptions :column="1" border>
            <ElDescriptionsItem :label="t('module_perf.strategy.map.strategyCountLabel')">
              {{ selected.childrenCount }}
            </ElDescriptionsItem>
          </ElDescriptions>
        </template>

        <template v-else>
          <ElDescriptions :column="1" border>
            <ElDescriptionsItem
              v-if="selected.ownerName"
              :label="t('module_perf.strategy.map.owner')"
            >
              {{ selected.ownerName }}
            </ElDescriptionsItem>
            <ElDescriptionsItem
              v-if="selected.deptName"
              :label="t('module_perf.strategy.map.dept')"
            >
              {{ selected.deptName }}
            </ElDescriptionsItem>
            <ElDescriptionsItem
              v-if="selected.progressPercent !== null"
              :label="t('module_perf.strategy.map.progress')"
            >
              {{ selected.progressPercent }}%
            </ElDescriptionsItem>
            <ElDescriptionsItem
              v-if="selected.latestTracking"
              :label="t('module_perf.strategy.map.latestTracking')"
            >
              {{ quarterLabel(selected.latestTracking.quarter) }} ·
              {{ t(`module_perf.strategy.status.${selected.latestTracking.progress_grade}`) }} ·
              {{ selected.latestTracking.progress_percent }}%
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.strategy.map.childrenCount')">
              {{ selected.childrenCount }}
            </ElDescriptionsItem>
          </ElDescriptions>

          <template v-if="selected.level === 'strategy'">
            <div v-if="selected.overview" class="mt-4">
              <div class="mb-1 text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.strategy.map.overview") }}
              </div>
              <div
                class="whitespace-pre-wrap rounded-md bg-(--el-fill-color-light) p-3 text-sm leading-relaxed"
              >
                {{ selected.overview }}
              </div>
            </div>
          </template>

          <template v-else>
            <div class="mt-4">
              <div class="mb-1 text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.strategy.map.annualTarget") }}
              </div>
              <div
                class="whitespace-pre-wrap rounded-md bg-(--el-fill-color-light) p-3 text-sm leading-relaxed"
              >
                {{ selected.annualTarget || "—" }}
              </div>
            </div>
            <div class="mt-4 grid grid-cols-2 gap-2">
              <div v-for="quarter in QUARTERS" :key="quarter">
                <div class="mb-1 text-xs text-(--el-text-color-secondary)">
                  {{
                    t("module_perf.strategy.map.quarterTarget", { quarter: quarterLabel(quarter) })
                  }}
                </div>
                <div
                  class="min-h-16 whitespace-pre-wrap rounded-md bg-(--el-fill-color-light) p-2 text-xs leading-relaxed"
                >
                  {{ selected.quarterTargets?.[quarter] || "—" }}
                </div>
              </div>
            </div>
            <div v-if="selected.level === 'level1'" class="mt-4 flex flex-col gap-2">
              <div v-for="quarter in QUARTERS" :key="`desc-${quarter}`">
                <div class="mb-1 text-xs text-(--el-text-color-secondary)">
                  {{
                    t("module_perf.strategy.map.quarterProgress", {
                      quarter: quarterLabel(quarter),
                    })
                  }}
                </div>
                <div
                  class="whitespace-pre-wrap rounded-md bg-(--el-fill-color-light) p-2 text-xs leading-relaxed"
                >
                  {{ selected.progressDescs?.[quarter] || "—" }}
                </div>
              </div>
            </div>
          </template>

          <div v-if="canEdit" class="mt-5 flex flex-wrap items-center gap-2">
            <ElButton type="primary" :icon="Edit" @click="openEditNode">
              {{ t("common.edit") }}
            </ElButton>
            <ElButton v-if="selected.level !== 'level2'" :icon="Plus" @click="openCreateChild">
              {{ labels.createChild }}
            </ElButton>
            <ElButton type="danger" plain :icon="Delete" @click="handleDeleteNode">
              {{ t("common.delete") }}
            </ElButton>
          </div>
        </template>
      </template>
    </ElDrawer>

    <PerfStrategyNodeEditor ref="editorRef" :dept-options="deptOptions" @saved="handleNodeSaved" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfStrategyMap",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyL1,
  type PerfStrategyL2,
  type PerfStrategyNode,
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfTrackingBrief,
} from "@/api/module_perf/strategy";
import {
  ArrowDown,
  ArrowRight,
  Delete,
  Edit,
  FullScreen,
  Plus,
  Refresh,
  Search,
  ZoomIn,
  ZoomOut,
} from "@element-plus/icons-vue";
import { ElMessage, ElResult } from "element-plus";
import { useAuth } from "@/hooks/core/useAuth";
import PerfStrategyNodeEditor from "../components/strategy-node-editor.vue";
import { useStrategyFieldLabels } from "../components/strategy-labels";

const { t } = useI18n();
const labels = useStrategyFieldLabels();
const { hasAuth } = useAuth();
const canEdit = computed(() => hasAuth("module_perf:strategy:maintain"));

type NodeLevel = "company" | "strategy" | "level1" | "level2";
type RecordNode = PerfStrategyNode | PerfStrategyL1 | PerfStrategyL2;
type QuarterKey = "q1" | "q2" | "q3" | "q4";

interface LayoutNode {
  id: string;
  nodeId: number;
  name: string;
  level: NodeLevel;
  record: RecordNode;
  ownerName: string;
  deptName: string;
  progressGrade: PerfStrategyProgressGrade | null;
  progressPercent: number | null;
  riskStatus: PerfStrategyRiskStatus | null;
  latestTracking?: PerfTrackingBrief | null;
  annualTarget?: string | null;
  quarterTargets?: Record<QuarterKey, string | null | undefined>;
  progressDescs?: Record<QuarterKey, string | null | undefined>;
  overview?: string | null;
  childrenCount: number;
  collapsed: boolean;
  children: LayoutNode[];
  dimmed: boolean;
  x: number;
  y: number;
  width: number;
  height: number;
  fontSize: number;
  lineHeight: number;
  lines: number;
}

interface Edge {
  key: string;
  path: string;
  color: string;
  dimmed: boolean;
}

const RISK_STATUSES: PerfStrategyRiskStatus[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
];
const PROGRESS_GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];
const QUARTERS: QuarterKey[] = ["q1", "q2", "q3", "q4"];

const COMPANY_NAME = "青岛迈金智能科技股份有限公司";
const NODE_WIDTH = 240;
const ROOT_WIDTH = 280;
const LAYER_GAP = 130;
const NODE_GAP = 22;
const PADDING = 24;

const tree = ref<PerfStrategyNode[]>([]);
const loading = ref(false);
const error = ref<string>();
const keyword = ref("");
const riskFilter = ref<PerfStrategyRiskStatus | "all">("all");
const progressFilter = ref<PerfStrategyProgressGrade | "all">("all");
const expanded = ref(new Set<string>());
const selected = ref<LayoutNode>();
const drawerVisible = ref(false);
const editorRef = ref<InstanceType<typeof PerfStrategyNodeEditor> | null>(null);
const deptOptions = ref<PerfStrategyDeptOption[]>([]);

const scale = ref(1);
const offset = ref({ x: 24, y: 24 });
const panning = ref(false);
const canvasRef = ref<HTMLElement>();
let panStart = { x: 0, y: 0 };
let panOrigin = { x: 0, y: 0 };

async function ensureDeptOptions() {
  if (deptOptions.value.length) return;
  const res = await PerfStrategyAPI.getDeptOptions();
  deptOptions.value = res.data.data;
}

async function openEditNode() {
  const node = selected.value;
  if (!node || node.level === "company") return;
  if (node.level === "level2") await ensureDeptOptions();
  editorRef.value?.open({ level: node.level, mode: "edit", record: node.record });
}

async function openCreateChild() {
  const node = selected.value;
  if (!node || node.level === "company" || node.level === "level2") return;
  if (node.level === "level1") await ensureDeptOptions();
  editorRef.value?.open({
    level: node.level === "strategy" ? "level1" : "level2",
    mode: "create",
    parentId: node.nodeId,
  });
}

async function handleNodeSaved() {
  drawerVisible.value = false;
  await loadData();
}

async function handleDeleteNode() {
  const node = selected.value;
  if (!node || node.level === "company") return;
  try {
    await confirmAction(labels.value.deleteConfirm.replace("{name}", node.name));
    if (node.level === "strategy") await PerfStrategyAPI.deleteStrategy(node.nodeId);
    else if (node.level === "level1") await PerfStrategyAPI.deleteL1(node.nodeId);
    else await PerfStrategyAPI.deleteL2(node.nodeId);
    ElMessage.success(labels.value.deleteSuccess);
    drawerVisible.value = false;
    await loadData();
  } catch {
    // 用户取消或接口失败（拦截器已提示）
  }
}

function quarterLabel(quarter: string) {
  return t(`module_perf.strategy.tracking.${quarter}`);
}

function progressColor(grade: PerfStrategyProgressGrade | null) {
  if (grade === "completed" || grade === "exceeded") return "#10b981";
  if (grade === "steady_progress" || grade === "final_stage") return "#2e5763";
  if (grade === "planning" || grade === "mid_execution") return "#f59e0b";
  return "#9ca3af";
}

function riskColor(risk: PerfStrategyRiskStatus | null) {
  const map: Record<PerfStrategyRiskStatus, string> = {
    normal: "#10b981",
    attention: "#3b82f6",
    warning: "#f59e0b",
    risk: "#f97316",
    severe: "#ef4444",
    closed: "#2e5763",
  };
  return risk ? map[risk] : "transparent";
}

function riskTagType(risk: PerfStrategyRiskStatus): "success" | "info" | "warning" | "danger" {
  if (risk === "normal" || risk === "closed") return "success";
  if (risk === "attention") return "info";
  if (risk === "warning") return "warning";
  return "danger";
}

function levelLabel(level: NodeLevel) {
  return t(`module_perf.strategy.level.${level}`);
}

/** 按字符宽度估算行数（CJK 按 1 个字号宽，拉丁按 0.55），限制最大行数避免节点无限高。 */
function measureLines(text: string, fontSize: number, maxWidth: number, maxLines: number) {
  let lines = 1;
  let width = 0;
  for (const char of text) {
    const charWidth = /[一-龥]/.test(char) ? fontSize : fontSize * 0.55;
    if (width + charWidth > maxWidth) {
      lines += 1;
      width = charWidth;
      if (lines >= maxLines) return maxLines;
    } else {
      width += charWidth;
    }
  }
  return lines;
}

function buildLayoutNode(
  level: NodeLevel,
  nodeId: number,
  name: string,
  record: RecordNode,
  extra: Partial<LayoutNode> = {}
): LayoutNode {
  const width = level === "company" ? ROOT_WIDTH : NODE_WIDTH;
  const fontSize =
    level === "company" ? 14 : level === "strategy" ? 12 : level === "level1" ? 12 : 11;
  const lineHeight =
    level === "company" ? 20 : level === "strategy" ? 18 : level === "level1" ? 18 : 16;
  const maxLines = level === "company" ? 2 : level === "strategy" ? 3 : 5;
  const lines = measureLines(name, fontSize, width - PADDING, maxLines);
  const height = PADDING + lines * lineHeight + 22 + (level === "level2" ? 0 : 10);
  return {
    id: `${level}-${nodeId}`,
    nodeId,
    name,
    level,
    record,
    ownerName: "",
    deptName: "",
    progressGrade: null,
    progressPercent: null,
    riskStatus: null,
    childrenCount: 0,
    collapsed: false,
    children: [],
    dimmed: false,
    x: 0,
    y: 0,
    width,
    height,
    fontSize,
    lineHeight,
    lines,
    ...extra,
  };
}

function recordToLayout(level: NodeLevel, record: RecordNode): LayoutNode {
  if (level === "strategy") {
    const strategy = record as PerfStrategyNode;
    return buildLayoutNode(level, strategy.id ?? 0, strategy.name, record, {
      ownerName: strategy.leader_name || "",
      progressGrade: strategy.progress_grade,
      progressPercent: strategy.progress_percent,
      riskStatus: strategy.risk_status,
      overview: strategy.overview,
      childrenCount: strategy.children.length,
      collapsed: !expanded.value.has(`strategy-${strategy.id}`),
    });
  }
  if (level === "level1") {
    const l1 = record as PerfStrategyL1;
    return buildLayoutNode(level, l1.id ?? 0, l1.name, record, {
      ownerName: l1.owner_name || "",
      progressGrade: l1.progress_grade,
      progressPercent: l1.progress_percent,
      riskStatus: l1.risk_status,
      latestTracking: l1.latest_tracking,
      annualTarget: l1.annual_target,
      quarterTargets: { q1: l1.q1_target, q2: l1.q2_target, q3: l1.q3_target, q4: l1.q4_target },
      progressDescs: {
        q1: l1.q1_progress_desc,
        q2: l1.q2_progress_desc,
        q3: l1.q3_progress_desc,
        q4: l1.q4_progress_desc,
      },
      childrenCount: l1.children.length,
      collapsed: !expanded.value.has(`level1-${l1.id}`),
    });
  }
  const l2 = record as PerfStrategyL2;
  return buildLayoutNode(level, l2.id ?? 0, l2.name, record, {
    deptName: l2.dept_name || "",
    annualTarget: l2.annual_target,
    quarterTargets: { q1: l2.q1_target, q2: l2.q2_target, q3: l2.q3_target, q4: l2.q4_target },
    collapsed: true,
  });
}

const isFiltering = computed(
  () => !!keyword.value.trim() || riskFilter.value !== "all" || progressFilter.value !== "all"
);

/** 根公司节点 → 战略 → 一级策略 → 二级策略；展开状态在 computed 里一次性构建。 */
const layoutRoots = computed<LayoutNode[]>(() => {
  const strategies = tree.value.map((strategy) => {
    const strategyNode = recordToLayout("strategy", strategy);
    strategyNode.children = strategyNode.collapsed
      ? []
      : (strategy.children ?? []).map((l1) => {
          const l1Node = recordToLayout("level1", l1);
          l1Node.children = l1Node.collapsed
            ? []
            : (l1.children ?? []).map((l2) => recordToLayout("level2", l2));
          return l1Node;
        });
    return strategyNode;
  });
  const root = buildLayoutNode(
    "company",
    0,
    COMPANY_NAME,
    { id: 0, name: COMPANY_NAME, children: [] } as unknown as PerfStrategyNode,
    {
      childrenCount: strategies.length,
      collapsed: false,
      progressPercent: null,
    }
  );
  root.children = strategies;
  return [root];
});

const highlightIds = computed(() => {
  const result = new Set<string>();
  if (!isFiltering.value) return result;
  const kw = keyword.value.trim().toLowerCase();
  const matches = (node: LayoutNode) => {
    if (kw) {
      const haystack = `${node.name} ${node.ownerName} ${node.deptName}`.toLowerCase();
      if (!haystack.includes(kw)) return false;
    }
    if (riskFilter.value !== "all" && node.riskStatus !== riskFilter.value) return false;
    if (progressFilter.value !== "all" && node.progressGrade !== progressFilter.value) return false;
    return true;
  };
  const walk = (node: LayoutNode): boolean => {
    let childMatched = false;
    node.children.forEach((child) => {
      if (walk(child)) childMatched = true;
    });
    const selfMatched = matches(node);
    if (selfMatched || childMatched) {
      result.add(node.id);
      return true;
    }
    return false;
  };
  layoutRoots.value.forEach(walk);
  return result;
});

function applyDimmed(node: LayoutNode) {
  node.dimmed = isFiltering.value && !highlightIds.value.has(node.id);
  node.children.forEach(applyDimmed);
}

function subtreeHeight(node: LayoutNode): number {
  if (!node.children.length) return node.height;
  const total = node.children.reduce(
    (sum, child, index) => sum + subtreeHeight(child) + (index ? NODE_GAP : 0),
    0
  );
  return Math.max(node.height, total);
}

function layout(
  node: LayoutNode,
  startX: number,
  startY: number
): { width: number; height: number } {
  const height = subtreeHeight(node);
  node.x = startX;
  // 公司根节点顶部对齐，打开地图即可看到「公司 → 战略 → 策略」的起点；子节点仍在父节点子树内垂直居中
  node.y = node.level === "company" ? startY : startY + height / 2 - node.height / 2;
  let maxX = startX + node.width;
  if (node.children.length && !node.collapsed) {
    let currentY = startY;
    node.children.forEach((child) => {
      const childSize = layout(child, startX + node.width + LAYER_GAP, currentY);
      maxX = Math.max(maxX, childSize.width);
      currentY += subtreeHeight(child) + NODE_GAP;
    });
  }
  return { width: maxX, height };
}

const layoutResult = computed(() => {
  const roots = layoutRoots.value;
  const root = roots[0];
  if (!root) return { nodes: [] as LayoutNode[], edges: [] as Edge[], width: 0, height: 0 };
  const size = layout(root, 20, 20);

  const nodes: LayoutNode[] = [];
  const walkAll = (node: LayoutNode) => {
    nodes.push(node);
    if (!node.collapsed) node.children.forEach(walkAll);
  };
  roots.forEach(walkAll);
  nodes.forEach(applyDimmed);

  const edges: Edge[] = [];
  nodes.forEach((parent) => {
    if (parent.collapsed) return;
    parent.children.forEach((child) => {
      const x1 = parent.x + parent.width;
      const y1 = parent.y + parent.height / 2;
      const x2 = child.x;
      const y2 = child.y + child.height / 2;
      const mid = (x1 + x2) / 2;
      edges.push({
        key: `${parent.id}->${child.id}`,
        path: `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`,
        color:
          child.level === "level1" ? "#2e5763" : child.level === "level2" ? "#c0c4cc" : "#df603b",
        dimmed: parent.dimmed || child.dimmed,
      });
    });
  });
  return { nodes, edges, width: size.width + 40, height: size.height + 40 };
});

const visibleNodes = computed(() => layoutResult.value.nodes);
const edges = computed(() => layoutResult.value.edges);
const totalSize = computed(() => ({
  width: layoutResult.value.width,
  height: layoutResult.value.height,
}));

function selectNode(node: LayoutNode) {
  selected.value = node;
  drawerVisible.value = true;
}

function toggleExpand(id: string) {
  const next = new Set(expanded.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expanded.value = next;
}

function zoomBy(factor: number) {
  scale.value = Math.min(1.6, Math.max(0.4, Number((scale.value * factor).toFixed(2))));
}

function resetView() {
  scale.value = 1;
  offset.value = { x: 24, y: 24 };
}

function onWheel(event: WheelEvent) {
  if (!canvasRef.value) return;
  const rect = canvasRef.value.getBoundingClientRect();
  const pointerX = event.clientX - rect.left;
  const pointerY = event.clientY - rect.top;
  const factor = event.deltaY > 0 ? 0.9 : 1.1;
  const next = Math.min(1.6, Math.max(0.4, scale.value * factor));
  const ratio = next / scale.value;
  offset.value = {
    x: pointerX - (pointerX - offset.value.x) * ratio,
    y: pointerY - (pointerY - offset.value.y) * ratio,
  };
  scale.value = next;
}

function startPan(event: PointerEvent) {
  if ((event.target as HTMLElement).closest(".strategy-node")) return;
  panning.value = true;
  panStart = { x: event.clientX, y: event.clientY };
  panOrigin = { ...offset.value };
}

function movePan(event: PointerEvent) {
  if (!panning.value) return;
  offset.value = {
    x: panOrigin.x + event.clientX - panStart.x,
    y: panOrigin.y + event.clientY - panStart.y,
  };
}

function endPan() {
  panning.value = false;
}

/** 打开时按视口自适应缩放并居中，保证公司根节点与首个战略的层级关系一眼可见。 */
async function focusView() {
  await nextTick();
  const el = canvasRef.value;
  if (!el) return;
  const rect = el.getBoundingClientRect();
  const result = layoutResult.value;
  if (!result.nodes.length) {
    resetView();
    return;
  }
  const fit = Math.min(1, Math.max(0.6, (rect.width - 100) / Math.max(1, result.width)));
  scale.value = Number(fit.toFixed(2));
  offset.value = { x: 24, y: 24 };
}

async function loadData() {
  loading.value = true;
  error.value = undefined;
  try {
    const res = await PerfStrategyAPI.getTree({ level: "full" });
    tree.value = res.data.data ?? [];
    const next = new Set<string>();
    const first = tree.value[0];
    if (first?.id != null) next.add(`strategy-${first.id}`);
    expanded.value = next;
    await focusView();
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void loadData();
});
</script>

<style scoped>
.strategy-canvas-body {
  height: 100%;
  min-height: 0;
}

.strategy-canvas {
  position: relative;
  height: calc(100vh - 280px);
  min-height: 480px;
  overflow: hidden;
  cursor: grab;
  background-image: radial-gradient(circle, var(--el-border-color-lighter) 1px, transparent 1px);
  background-size: 18px 18px;
  border-radius: 6px;
}

.strategy-canvas.is-panning {
  cursor: grabbing;
}

.strategy-canvas__inner {
  position: absolute;
  top: 0;
  left: 0;
  transform-origin: 0 0;
}

.strategy-canvas__edges {
  position: absolute;
  top: 0;
  left: 0;
  pointer-events: none;
}

.strategy-node {
  position: absolute;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  padding: 12px;
  cursor: pointer;
  user-select: none;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  box-shadow: 0 1px 4px rgb(0 0 0 / 6%);
  transition:
    opacity 0.2s,
    box-shadow 0.2s;
}

.strategy-node:hover {
  box-shadow: 0 4px 14px rgb(0 0 0 / 12%);
}

.strategy-node.is-selected {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 1px;
}

.strategy-node.is-dimmed {
  opacity: 0.25;
}

.strategy-node.is-company {
  color: #fff;
  background: #df603b;
  border-color: #df603b;
}

.strategy-node.is-strategy {
  color: #fff;
  background: #2e5763;
  border-color: #2e5763;
}

.strategy-node.is-level1 {
  border-left: 3px solid #2e5763;
}

.strategy-node.is-level2 {
  background: var(--el-fill-color-lighter);
}

.strategy-node__title {
  display: -webkit-box;
  overflow: hidden;
  font-weight: 600;
  -webkit-box-orient: vertical;
}

.strategy-node.is-level2 .strategy-node__title,
.strategy-node.is-level1 .strategy-node__title {
  font-weight: 500;
}

.strategy-node__meta {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-top: 6px;
  overflow: hidden;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.is-company .strategy-node__meta,
.is-strategy .strategy-node__meta {
  color: rgb(255 255 255 / 85%);
}

.strategy-node__percent {
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.is-strategy .strategy-node__percent {
  color: #fff;
}

.strategy-node__dot {
  flex-shrink: 0;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.strategy-node__dept {
  overflow: hidden;
  text-overflow: ellipsis;
}

.strategy-node__untracked {
  flex-shrink: 0;
  margin-left: auto;
  color: var(--el-text-color-placeholder);
}

.strategy-node__bar {
  height: 4px;
  margin-top: 8px;
  overflow: hidden;
  background: rgb(0 0 0 / 8%);
  border-radius: 2px;
}

.strategy-node__bar > span {
  display: block;
  height: 100%;
  border-radius: 2px;
}

.strategy-node__toggle {
  position: absolute;
  top: 50%;
  right: -10px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  margin-top: -10px;
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 50%;
}

.strategy-node__toggle:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}
</style>
