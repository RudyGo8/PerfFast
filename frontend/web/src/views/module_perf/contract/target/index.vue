<template>
  <div class="fa-full-height" style="flex: 1 0 auto">
    <!-- 整页按内容撑高、由 #app-content 滚动：底部操作栏才能随滚动固定在视口底部 -->
    <!-- 顶部基础信息条：标签与取值左右排列（1207 原型口径），窄屏自动折行 -->
    <FaSearchBar
      :items="[
        { key: 'period', label: t('module_perf.contractTarget.period') },
        { key: 'dept', label: t('module_perf.contractTarget.dept') },
      ]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #period>
        <ElSelect
          v-model="periodId"
          filterable
          :placeholder="t('module_perf.contractTarget.period')"
        >
          <ElOption
            v-for="item in options.periods"
            :key="item.id"
            :label="`${item.period_code} · ${item.name}`"
            :value="item.id"
          />
        </ElSelect>
      </template>
      <template #dept>
        <ElSelect
          v-model="deptId"
          filterable
          :disabled="options.depts.length <= 1"
          :placeholder="t('module_perf.contractTarget.dept')"
        >
          <ElOption
            v-for="item in options.depts"
            :key="item.dept_id"
            :label="item.dept_name"
            :value="item.dept_id"
          />
        </ElSelect>
      </template>
      <template #extra>
        <div class="flex min-w-0 items-center gap-2">
          <span class="shrink-0 text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.emt") }}
          </span>
          <span class="truncate text-sm">{{ deptInfo?.party_a_name || "—" }}</span>
        </div>
        <div class="flex min-w-0 items-center gap-2">
          <span class="shrink-0 text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.partyB") }}
          </span>
          <span class="truncate text-sm">{{ deptInfo?.party_b_name || "—" }}</span>
        </div>
        <div class="flex min-w-0 items-center gap-2">
          <span class="shrink-0 text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.status") }}
          </span>
          <div class="flex flex-wrap items-center gap-1.5">
            <ElTag size="small" :type="statusMeta.type">{{ t(statusMeta.labelKey) }}</ElTag>
            <ElTag v-if="contract && (contract.submit_count ?? 0) > 0" size="small" type="info">
              {{
                t("module_perf.contractApproval.submitCount", {
                  count: (contract.submit_count ?? 0) + 1,
                })
              }}
            </ElTag>
            <ElTag v-if="!editable" size="small" type="warning" effect="plain">
              {{ t("module_perf.contractTarget.readOnly") }}
            </ElTag>
          </div>
        </div>
      </template>
    </FaSearchBar>
    <ElAlert v-if="rejectNotice" class="mt-3 shrink-0" type="error" :closable="false" show-icon>
      <template #title>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span>
            {{ t("module_perf.contractTarget.rejectNoticeTitle") }}（{{ rejectNotice.role }} ·
            {{ rejectNotice.operator }}）：{{ rejectNotice.comment }}
          </span>
          <ElTag size="small" type="danger" effect="dark">
            {{ t("module_perf.contractTarget.rejectNoticeTag") }}
          </ElTag>
        </div>
      </template>
      <div class="text-sm">{{ t("module_perf.contractTarget.rejectNoticeHint") }}</div>
    </ElAlert>

    <!-- 四方并行编制进度：战略承接 / 财务 / 人力BP / 乙方汇总 -->
    <div class="mt-3 grid shrink-0 grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-4">
      <div
        v-for="step in progressSteps"
        :key="step.key"
        class="rounded-md border border-(--el-border-color-lighter) px-3 py-2"
      >
        <div class="flex items-center justify-between gap-2">
          <b class="truncate text-sm">{{ step.title }}</b>
          <ElTag size="small" :type="step.tagType" effect="plain">{{ step.status }}</ElTag>
        </div>
      </div>
    </div>

    <FaCard class="mt-3 shrink-0">
      <div class="target-toolbar flex flex-wrap items-center justify-between gap-3 px-4 pb-3">
        <div class="flex shrink-0 items-center gap-2">
          <b class="text-sm">{{ t("module_perf.contractTarget.targetsTitle") }}</b>
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.itemCount", { count: rows.length }) }}
          </span>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <template v-if="canSaveDraft">
            <ElButton
              v-hasPerm="'module_perf:contract:edit'"
              type="primary"
              :icon="Plus"
              :disabled="!canAddManual"
              @click="openManual"
            >
              {{ t("module_perf.contractTarget.addTarget") }}
            </ElButton>
            <ElButton
              v-hasPerm="'module_perf:contract:edit'"
              :disabled="!canAddLibrary"
              :icon="Collection"
              @click="openLibrary"
            >
              {{ t("module_perf.contractTarget.fromLibrary") }}
            </ElButton>
            <ElButton
              v-if="!indexWriteTypes && showsType('战略指标')"
              v-hasPerm="'module_perf:contract:edit'"
              :disabled="!canImportStrategy"
              :icon="Share"
              :loading="strategySyncing"
              @click="handleSyncStrategy"
            >
              {{ t("module_perf.contractTarget.fromStrategy") }}
            </ElButton>
          </template>
          <ElButton
            v-if="hasAuth('module_perf:contract:query')"
            :disabled="!sheetKey || loadedKey !== sheetKey || loadError || loading"
            @click="aiPanel.visible = true"
          >
            <AgentAvatar
              class="mr-1.5"
              :size="30"
              :state="assistantPanel?.avatarState"
              scene="contract"
            />
            <span>{{ t("module_perf.contractTarget.aiAssistant") }}</span>
          </ElButton>
        </div>
      </div>
      <ElAlert v-if="loadError" class="mx-4 mb-2 shrink-0" type="error" :closable="false" show-icon>
        <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ t("module_perf.pageState.errorDesc") }}</span>
          <ElButton size="small" type="primary" plain @click="loadSheet">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </div>
      </ElAlert>

      <div
        v-for="group in groups"
        :key="group.key"
        class="mx-4 mb-3 last:mb-0 overflow-hidden rounded-md border border-(--el-border-color-lighter)"
      >
        <div
          class="flex flex-wrap items-center justify-between gap-2 bg-(--el-fill-color-light) px-3 py-2"
        >
          <div class="flex min-w-0 flex-wrap items-center gap-2">
            <ElTag size="small" type="primary" effect="dark">{{ t(group.labelKey) }}</ElTag>
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractTarget.group.itemCount", { count: group.rows.length }) }}
            </span>
            <span class="text-xs text-(--el-text-color-secondary)">{{ t(group.hintKey) }}</span>
          </div>
          <div v-if="fieldVisible('weight')" class="text-xs">
            {{ t("module_perf.contractTarget.group.weightSubtotal") }}
            <b
              :class="
                group.weightSubtotal === 100
                  ? 'text-(--el-color-success)'
                  : 'text-(--el-color-primary)'
              "
            >
              {{ group.weightSubtotal }}%
            </b>
          </div>
        </div>
        <FaTable
          v-if="loading || group.rows.length"
          :loading="loading"
          :data="group.rows"
          row-key="row_key"
          border
          disable-row-drag
          :size="tableStore.tableSize"
          :row-class-name="rowClassName"
        >
          <ElTableColumn
            v-if="fieldVisible('index')"
            :label="t('module_perf.contractTarget.col.index')"
            min-width="220"
            fixed
          >
            <template #default="{ row }">
              <div class="flex min-w-0 items-center gap-1">
                <PerfEditableCell
                  v-model="row.index_name"
                  :editable="canEditCell(row, 'index')"
                  :locked="showLock(row, 'index')"
                  :lock-tip="lockTip"
                  :dirty="isDirty(row, 'index_name')"
                  :placeholder="t('module_perf.contractTarget.col.index')"
                />
                <ElTag v-if="row.source === 'strategy'" size="small" type="info" effect="plain">
                  {{ t("module_perf.contractTarget.nameLocked") }}
                </ElTag>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('type')"
            :label="t('module_perf.contractTarget.col.type')"
            width="150"
          >
            <template #default="{ row }">
              <PerfEditableCell
                v-if="canEditCell(row, 'type')"
                v-model="row.index_type"
                type="select"
                :options="typeSelectOptions"
                :editable="true"
                :dirty="isDirty(row, 'index_type')"
                :placeholder="t('module_perf.contractTarget.col.type')"
              />
              <span v-else class="inline-flex items-center gap-1 text-data">
                {{ row.index_type || "—" }}
                <ElIcon v-if="row.id" class="text-(--el-text-color-secondary)" :size="12">
                  <Lock />
                </ElIcon>
              </span>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('dimension')"
            :label="t('module_perf.contractTarget.col.dimension')"
            min-width="200"
          >
            <template #default="{ row }">
              <PerfEditableCell
                v-model="row.measure_dimension"
                :editable="canEditCell(row, 'dimension')"
                :locked="showLock(row, 'dimension')"
                :lock-tip="lockTip"
                :dirty="isDirty(row, 'measure_dimension')"
                :placeholder="t('module_perf.contractTarget.col.dimension')"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('attribute')"
            :label="t('module_perf.contractTarget.col.attribute')"
            width="150"
          >
            <template #default="{ row }">
              <ElSelect
                v-model="row.attribute"
                size="small"
                class="w-full"
                :disabled="!canEditCell(row, 'attribute')"
                @change="handleAttributeChange(row as TargetRow)"
              >
                <ElOption
                  v-for="item in ATTRIBUTE_OPTIONS"
                  :key="item.value"
                  :label="t(`module_perf.contractTarget.attribute.${item.value}`)"
                  :value="item.value"
                />
              </ElSelect>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('target')"
            :label="t('module_perf.contractTarget.col.target')"
            min-width="150"
          >
            <template #default="{ row }">
              <PerfEditableCell
                v-model="row.annual_target"
                :editable="canEditCell(row, 'target')"
                :locked="showLock(row, 'target')"
                :lock-tip="lockTip"
                :dirty="isDirty(row, 'annual_target')"
                :placeholder="t('module_perf.contractTarget.col.target')"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('weight')"
            :label="t('module_perf.contractTarget.col.weight')"
            width="120"
            align="right"
          >
            <template #default="{ row }">
              <PerfEditableCell
                v-if="attributeOf(row) === '权重指标'"
                v-model="row.weight"
                suffix="%"
                :editable="canEditCell(row, 'weight')"
                :locked="showLock(row, 'weight')"
                :lock-tip="lockTip"
                :dirty="isDirty(row, 'weight')"
                placeholder="—"
              />
              <span v-else class="text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.contractTarget.noWeight") }}
              </span>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('dataSource')"
            :label="t('module_perf.contractTarget.col.dataSource')"
            min-width="160"
          >
            <template #default="{ row }">
              <PerfEditableCell
                v-model="row.data_source_dept"
                :type="sourceDeptOptions.length ? 'select' : 'text'"
                :options="sourceDeptOptions"
                :editable="canEditCell(row, 'dataSource')"
                :dirty="isDirty(row, 'data_source_dept')"
                :placeholder="t('module_perf.contractTarget.dataSourcePlaceholder')"
              />
            </template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.contractTarget.col.source')"
            width="110"
            align="center"
          >
            <template #default="{ row }">
              <ElTag size="small" :type="sourceTag(row).type" effect="plain">
                {{ t(sourceTag(row).labelKey) }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn
            :label="t('module_perf.contractTarget.col.operation')"
            width="72"
            align="center"
            fixed="right"
          >
            <template #default="{ row }">
              <span
                v-if="row.source === 'strategy'"
                class="text-xs text-(--el-text-color-secondary)"
              >
                {{ t("module_perf.contractTarget.notDeletable") }}
              </span>
              <ElButton
                v-else-if="canRemoveRow(row)"
                v-hasPerm="'module_perf:contract:edit'"
                link
                type="danger"
                :icon="Delete"
                @click="removeRow(row)"
              />
              <span v-else class="text-xs text-(--el-text-color-secondary)">—</span>
            </template>
          </ElTableColumn>
        </FaTable>
      </div>
    </FaCard>

    <FaSummaryBar class="mt-3" :sticky="canSaveDraft || canSubmit || canSubmitSection">
      <div v-if="!financeOnly && fieldVisible('weight')">
        <div class="text-xs" :class="weightTotalClass">
          {{
            weightOk
              ? t("module_perf.contractTarget.weightPassed")
              : t("module_perf.contractTarget.footerTotal")
          }}
        </div>
        <strong class="text-lg tabular-nums">{{ weightTotalStr }} / 100%</strong>
      </div>
      <div v-if="!financeOnly && fieldVisible('weight')" class="weight-breakdown">
        <div class="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          <span v-for="group in groups" :key="group.key">
            {{ t(group.labelKey) }} <b>{{ group.weightSubtotal }}%</b>
          </span>
        </div>
        <ElProgress
          class="mt-2"
          :percentage="Math.max(0, Math.min(weightTotal, 100))"
          :show-text="false"
          :stroke-width="6"
          :status="weightOk ? 'success' : undefined"
        />
        <div v-if="canSaveDraft && !weightOk" class="mt-1 text-xs text-(--el-color-danger)">
          {{ footerHint }}
        </div>
      </div>
      <template #actions>
        <ElTag :type="statusMeta.type" effect="light">{{ t(statusMeta.labelKey) }}</ElTag>
        <ElButton v-if="contract?.approval_records?.length" @click="recordsVisible = true">
          {{ t("module_perf.contractTarget.records") }}
        </ElButton>
        <ElButton v-if="canSaveDraft" :loading="saving" :icon="DocumentChecked" @click="handleSave">
          {{ t("module_perf.contractTarget.saveDraft") }}
        </ElButton>
        <!-- 财务/人力BP/战略管理：提交本人负责的部分给乙方，不直接进审批流 -->
        <FaInfoTip
          v-if="canSubmitSection"
          :content="t('module_perf.contractTarget.sectionSubmitTip')"
          placement="top"
        >
          <ElButton
            type="primary"
            :loading="submitting"
            :icon="Promotion"
            @click="handleSectionSubmit"
          >
            {{ t("module_perf.contractTarget.sectionSubmit") }}
          </ElButton>
        </FaInfoTip>
        <ElButton
          v-if="canSubmit"
          type="primary"
          :loading="submitting"
          :icon="Promotion"
          @click="handleSubmit"
        >
          {{
            status === "rejected"
              ? t("module_perf.contractTarget.resubmit")
              : t("module_perf.contractTarget.submit")
          }}
        </ElButton>
        <!-- 辅助编辑者等只能存草稿的身份：说明为什么没有提交按钮 -->
        <ElTag
          v-if="canSaveDraft && !canSubmit && !canSubmitSection"
          size="small"
          type="info"
          effect="plain"
        >
          {{ t("module_perf.contractTarget.draftOnlyHint") }}
        </ElTag>
      </template>
    </FaSummaryBar>
    <FaDrawer
      v-model="recordsVisible"
      :title="t('module_perf.contractTarget.records')"
      size="560px"
    >
      <PerfContractApprovalRecords :records="contract?.approval_records ?? []" />
    </FaDrawer>

    <!-- 指标库选择（右侧抽屉）：本部门推荐应用组织 + 全公司通用，支持类型筛选、关键词检索与分页 -->
    <FaDrawer
      v-model="library.visible"
      :title="t('module_perf.contractTarget.libraryTitle')"
      size="900px"
      append-to-body
      destroy-on-close
    >
      <FaSearchBar
        bare
        class="mb-3"
        :items="[
          { key: 'indexType', label: t('module_perf.contractTarget.libraryType') },
          { key: 'keyword', label: t('table.searchBar.keyword') },
        ]"
        :show-search="false"
        :show-reset="false"
        :show-expand="false"
      >
        <template #indexType>
          <ElSelect
            v-model="library.indexType"
            clearable
            :placeholder="t('module_perf.contractTarget.libraryType')"
          >
            <ElOption v-for="opt in typeOptions" :key="opt" :label="opt" :value="opt" />
          </ElSelect>
        </template>
        <template #keyword>
          <ElInput
            v-model="library.keyword"
            clearable
            :placeholder="t('module_perf.contractTarget.librarySearch')"
            @keyup.enter="loadLibrary"
          />
        </template>
        <template #actions>
          <ElButton type="primary" plain @click="loadLibrary">{{
            t("module_perf.contractTarget.search")
          }}</ElButton>
        </template>
      </FaSearchBar>
      <FaTable
        disable-row-drag
        empty-height="auto"
        ref="libraryTableRef"
        v-loading="library.loading"
        :data="pagedLibraryItems"
        row-key="id"
        border
        height="460"
        @selection-change="onLibrarySelectionChange"
      >
        <ElTableColumn
          type="selection"
          width="48"
          reserve-selection
          :selectable="canSelectLibraryItem"
        />
        <ElTableColumn
          prop="name"
          :label="t('module_perf.contractTarget.col.index')"
          min-width="220"
          show-overflow-tooltip
        />
        <ElTableColumn
          prop="index_type"
          :label="t('module_perf.contractTarget.col.type')"
          width="150"
        />
        <ElTableColumn
          prop="category"
          :label="t('module_perf.contractTarget.libraryCategory')"
          width="140"
        />
        <ElTableColumn
          v-if="fieldVisible('dimension')"
          prop="definition"
          :label="t('module_perf.contractTarget.col.dimension')"
          min-width="260"
          show-overflow-tooltip
        />
        <template #empty>
          <ElEmpty :image-size="60" :description="t('module_perf.contractTarget.libraryEmpty')" />
        </template>
      </FaTable>
      <div class="mt-3 flex flex-wrap items-center justify-between gap-2">
        <span class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.contractTarget.librarySelected", { count: library.selected.length }) }}
        </span>
        <ElPagination
          v-model:current-page="library.page"
          :page-size="LIBRARY_PAGE_SIZE"
          :total="library.items.length"
          layout="prev, pager, next"
          small
          background
        />
      </div>
      <template #footer>
        <div class="flex justify-end gap-2">
          <ElButton @click="library.visible = false">{{
            t("module_perf.contractTarget.cancel")
          }}</ElButton>
          <ElButton type="primary" @click="confirmLibrary">{{
            t("module_perf.contractTarget.confirm")
          }}</ElButton>
        </div>
      </template>
    </FaDrawer>

    <!-- P7.1/P7.2 编制顾问：推荐、检查与文档导入；采纳只写入本地草稿 -->
    <PerfContractAiPanel
      ref="assistantPanel"
      v-model="aiPanel.visible"
      :dept-id="deptId"
      :period-id="periodId"
      :contract-id="contract?.id"
      :targets="rows"
      :key="sheetKey"
      :policy="adoptionPolicy"
      :can-apply="canSaveDraft"
      :weight-total="weightTotal"
      @locate="locateTarget"
      @adopt="handleAiAdopt"
    />
    <!-- P7.3 提交前 RulePack 审查；阻断项与后端提交校验同源 -->
    <PerfContractReviewDialog
      v-model="reviewDialog.visible"
      :review="reviewDialog.review"
      :loading="reviewDialog.loading"
      @proceed="proceedAfterReview"
    />

    <!-- 自主新增非库指标：弹窗录入，保存后来源为「手工新增」并自动沉淀至 P3 待确认指标库 -->
    <FaDialog
      v-model="manual.visible"
      :title="t('module_perf.contractTarget.addTarget')"
      width="560px"
      append-to-body
      destroy-on-close
    >
      <PerfAiDraftAssist
        ref="manualAssistRef"
        scene="contract"
        preview
        :title="t('module_perf.contractTarget.manualAiTitle')"
        :hint="t('module_perf.contractTarget.manualAiHint')"
        :placeholder="t('module_perf.contractTarget.manualAiPlaceholder')"
        :generate-label="t('module_perf.contractTarget.manualAiGenerate')"
        :values="manual.form"
        :initial-values="manualAiInitial"
        :fields="manualAiFields"
        :generate="generateManualDraft"
        @adopt="applyManualAiField"
        @undo="applyManualAiField"
      />
      <ElForm
        ref="manualFormRef"
        :model="manual.form"
        :rules="manualRules"
        label-width="96px"
        @submit.prevent
      >
        <ElFormItem :label="t('module_perf.contractTarget.col.type')" prop="index_type">
          <ElSelect v-model="manual.form.index_type" class="w-full">
            <ElOption v-for="opt in typeOptions" :key="opt" :label="opt" :value="opt" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem :label="t('module_perf.contractTarget.col.index')" prop="index_name">
          <ElInput v-model="manual.form.index_name" maxlength="100" clearable />
        </ElFormItem>
        <ElFormItem :label="t('module_perf.contractTarget.col.dimension')" prop="measure_dimension">
          <ElInput
            v-model="manual.form.measure_dimension"
            type="textarea"
            :rows="2"
            maxlength="500"
          />
        </ElFormItem>
        <ElFormItem :label="t('module_perf.contractTarget.col.attribute')" prop="attribute">
          <ElSelect v-model="manual.form.attribute" class="w-full">
            <ElOption
              v-for="item in ATTRIBUTE_OPTIONS"
              :key="item.value"
              :label="t(`module_perf.contractTarget.attribute.${item.value}`)"
              :value="item.value"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem :label="t('module_perf.contractTarget.col.target')" prop="annual_target">
          <ElInput v-model="manual.form.annual_target" maxlength="200" clearable />
        </ElFormItem>
        <ElFormItem :label="t('module_perf.contractTarget.col.dataSource')" prop="data_source_dept">
          <ElSelect
            v-model="manual.form.data_source_dept"
            class="w-full"
            filterable
            allow-create
            clearable
            :placeholder="t('module_perf.contractTarget.dataSourcePlaceholder')"
          >
            <ElOption
              v-for="item in sourceDeptOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </ElFormItem>
      </ElForm>
      <div class="text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.contractTarget.manualHint") }}
      </div>
      <template #footer>
        <ElButton @click="manual.visible = false">{{
          t("module_perf.contractTarget.cancel")
        }}</ElButton>
        <ElButton type="primary" @click="confirmManual">{{
          t("module_perf.contractTarget.confirm")
        }}</ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import FaSummaryBar from "@/components/actions/fa-summary-bar/index.vue";
defineOptions({
  name: "ModulePerfContractTarget",
  inheritAttrs: false,
});

import { adoptionIssue, manualTypes } from "../components/advisor";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import {
  Collection,
  Delete,
  DocumentChecked,
  Lock,
  Plus,
  Promotion,
  Share,
} from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { FormInstance, FormRules, TableInstance } from "element-plus";
import { nextTick } from "vue";
import { useTableStore } from "@stores";
import { useAgentPageContext } from "@/components/ai-agent/context";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import PerfContractApprovalRecords from "../components/contract-approval-records.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import PerfEditableCell from "@/views/module_perf/components/editable-cell.vue";
import PerfAiDraftAssist from "@/views/module_perf/components/ai-draft-assist.vue";
import type {
  AiDraftAssistField,
  AiDraftAssistResult,
} from "@/views/module_perf/components/ai-draft-assist";
import PerfContractAiPanel from "@/views/module_perf/contract/components/contract-ai-panel.vue";
import PerfContractReviewDialog from "@/views/module_perf/contract/components/contract-review-dialog.vue";
import {
  CONTRACT_TARGET_GROUPS,
  normalizeContractTargetType,
} from "@/views/module_perf/contract/components/contract-meta";
import PerfContractAiAPI, { type ContractAiReview } from "@/api/module_perf/contract-ai";
import PerfContractAPI, {
  PERF_CONTRACT_API_READY,
  type ContractApprovalStatus,
  type ContractTargetAttribute,
  type ContractTargetSource,
  type PerfContractDeptOption,
  type PerfContractDetail,
  type PerfContractLibraryOption,
  type PerfContractOptions,
  type PerfContractStrategyOption,
  type PerfContractTargetFormItem,
  type PerfContractTargetItem,
  type PerfContractTargetSheet,
} from "@/api/module_perf/contract";
import { useAuth } from "@/hooks";
import { useUserStore } from "@stores";

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();
const tableStore = useTableStore();
const route = useRoute();

/** 手工录入可选类型：战略指标只能由部门战略承接带入，不在下拉中提供 */
const TYPE_OPTIONS = manualTypes;
/** 受限角色（财务/人力BP）只能新增本角色指标类型；null 表示不限 */
const indexWriteTypes = ref<string[] | null>(null);
const visibleTypes = ref<string[]>();
const showsType = (type: string) => visibleTypes.value?.includes(type) ?? true;
const financeOnly = computed(() => visibleTypes.value?.length === 1 && showsType("财务指标"));
const typeOptions = computed(() =>
  TYPE_OPTIONS.filter(
    (item) => showsType(item) && (!indexWriteTypes.value || indexWriteTypes.value.includes(item))
  )
);

const STATUS_META: Record<
  ContractApprovalStatus,
  { labelKey: string; type: "info" | "warning" | "success" | "danger" | "primary" }
> = {
  draft: { labelKey: "module_perf.contract.approvalStatus.draft", type: "info" },
  pending_review: {
    labelKey: "module_perf.contract.approvalStatus.pending_review",
    type: "warning",
  },
  pending_emt: { labelKey: "module_perf.contract.approvalStatus.pending_emt", type: "warning" },
  pending_coo: { labelKey: "module_perf.contract.approvalStatus.pending_coo", type: "warning" },
  pending_ceo: { labelKey: "module_perf.contract.approvalStatus.pending_ceo", type: "warning" },
  ceo_approved: { labelKey: "module_perf.contract.approvalStatus.ceo_approved", type: "success" },
  rejected: { labelKey: "module_perf.contract.approvalStatus.rejected", type: "danger" },
};

const SOURCE_TAG: Record<
  ContractTargetSource,
  { labelKey: string; type: "info" | "warning" | "success" | "primary" | "danger" }
> = {
  manual: { labelKey: "module_perf.contractTarget.source.manual", type: "info" },
  library: { labelKey: "module_perf.contractTarget.source.library", type: "primary" },
  ai: { labelKey: "module_perf.contractTarget.source.ai", type: "warning" },
  strategy: { labelKey: "module_perf.contractTarget.source.strategy", type: "danger" },
};

/** 指标属性：只有权重指标参与权重合计 */
const ATTRIBUTE_OPTIONS: Array<{ label: string; value: ContractTargetAttribute }> = [
  { label: "权重指标", value: "权重指标" },
  { label: "底限型指标", value: "底限型指标" },
  { label: "红黑榜", value: "红黑榜" },
];

function normalizeAttribute(value?: string | null): ContractTargetAttribute {
  if (value === "底限型指标" || value === "红黑榜" || value === "红黑榜指标") {
    return value === "红黑榜指标" ? "红黑榜" : value;
  }
  return "权重指标";
}

function attributeOf(row: PerfContractTargetItem): ContractTargetAttribute {
  return normalizeAttribute(row.attribute);
}

/** 受锁定矩阵约束的字段（1207 评审九列口径） */
type MatrixFieldKey =
  | "index"
  | "type"
  | "attribute"
  | "dimension"
  | "target"
  | "weight"
  | "dataSource";

const fieldCodes: Partial<Record<MatrixFieldKey, string>> = {
  index: "indexName",
  type: "indexType",
  attribute: "attribute",
  dimension: "measureDim",
  target: "yearTarget",
  weight: "weight",
  dataSource: "dataSourceDept",
};
const fieldPermissions = ref<Record<string, "hidden" | "read" | "edit">>({});
function fieldLevel(field: MatrixFieldKey) {
  const code = fieldCodes[field];
  return code ? (fieldPermissions.value[code] ?? "hidden") : "edit";
}
function fieldVisible(field: MatrixFieldKey) {
  return fieldLevel(field) !== "hidden";
}
type LockState = "edit" | "locked" | "readonly" | "fixed";

/**
 * 4 来源 × 7 字段锁定矩阵：行内单元格的锁定与可编辑判定逐格取自本表。
 * edit = 可编辑；locked = 系统带入并显示锁图标；readonly = 只读展示；fixed = 固定值展示。
 */
const LOCK_MATRIX: Array<{
  source: ContractTargetSource;
  labelKey: string;
  cells: Record<MatrixFieldKey, LockState>;
}> = [
  {
    source: "manual",
    labelKey: "module_perf.contractTarget.source.manual",
    cells: {
      index: "edit",
      type: "edit",
      attribute: "edit",
      dimension: "edit",
      target: "edit",
      weight: "edit",
      dataSource: "edit",
    },
  },
  {
    source: "library",
    labelKey: "module_perf.contractTarget.source.library",
    cells: {
      index: "locked",
      type: "readonly",
      attribute: "edit",
      dimension: "locked",
      target: "edit",
      weight: "edit",
      dataSource: "edit",
    },
  },
  {
    source: "ai",
    labelKey: "module_perf.contractTarget.source.ai",
    cells: {
      index: "locked",
      type: "readonly",
      attribute: "edit",
      dimension: "locked",
      target: "edit",
      weight: "edit",
      dataSource: "edit",
    },
  },
  {
    source: "strategy",
    labelKey: "module_perf.contractTarget.source.strategy",
    cells: {
      index: "locked",
      type: "fixed",
      attribute: "edit",
      dimension: "readonly",
      target: "locked",
      weight: "edit",
      dataSource: "edit",
    },
  },
];

type TargetRow = PerfContractTargetItem & { row_key: string };

const options = ref<PerfContractOptions>({ periods: [], depts: [] });
const periodId = ref<number>();
const deptId = ref<number>();
const contract = ref<PerfContractDetail | null>(null);
const deptInfo = ref<PerfContractDeptOption | null>(null);
const rows = ref<TargetRow[]>([]);
const loading = ref(false);
const loadError = ref(false);
const saving = ref(false);
const submitting = ref(false);
const assistantPanel = ref<InstanceType<typeof PerfContractAiPanel> | null>(null);
const aiPanel = reactive({ visible: false });
const reviewDialog = reactive<{
  visible: boolean;
  loading: boolean;
  review: ContractAiReview | null;
  contractId: number | null;
}>({ visible: false, loading: false, review: null, contractId: null });
const optionsLoading = ref(true);
const strategyMergedKey = ref("");
let tempSeq = 0;
let loadSeq = 0;
/** 战略承接补齐的序号与在途 Promise：切部门/周期后旧响应不得落到新表上 */
let mergeSeq = 0;
let mergePromise: Promise<void> | null = null;
let savedTargets = "";
/** 已加载 / 加载中的「部门-周期」组合：避免初始化阶段 watch 与 onMounted 重复请求同一张表 */
const loadedKey = ref("");
let loadingKey = "";

/** 指标库抽屉：每页 10 条，跨页勾选由 ElTable reserve-selection 保留 */
const LIBRARY_PAGE_SIZE = 10;
const library = reactive({
  visible: false,
  loading: false,
  indexType: "",
  keyword: "",
  page: 1,
  items: [] as PerfContractLibraryOption[],
  selected: [] as PerfContractLibraryOption[],
});
const libraryTableRef = ref<{ elTableRef: TableInstance | null } | null>(null);
const pagedLibraryItems = computed(() =>
  library.items.slice((library.page - 1) * LIBRARY_PAGE_SIZE, library.page * LIBRARY_PAGE_SIZE)
);
const strategySyncing = ref(false);

/** 自主新增非库指标弹窗：6 项全部必填 */
interface ManualForm {
  index_type: string;
  index_name: string;
  measure_dimension: string;
  attribute: ContractTargetAttribute;
  annual_target: string;
  data_source_dept: string;
}
const emptyManualForm = (): ManualForm => ({
  index_type: "",
  index_name: "",
  measure_dimension: "",
  attribute: "权重指标",
  annual_target: "",
  data_source_dept: "",
});
const manual = reactive({ visible: false, form: emptyManualForm() });
const manualFormRef = ref<FormInstance | null>(null);
const manualRules = computed<FormRules>(() => {
  const required = {
    type: "string" as const,
    required: true,
    whitespace: true,
    message: t("module_perf.contractTarget.fieldRequired"),
    trigger: ["change", "blur"],
  };
  return {
    index_type: [required],
    index_name: [required],
    measure_dimension: [required],
    attribute: [required],
    annual_target: [required],
    data_source_dept: [required],
  };
});

const manualAssistRef = ref<InstanceType<typeof PerfAiDraftAssist> | null>(null);
/** 打开弹窗时的默认值：AI 填充可以覆盖系统预选，但不会覆盖用户手填内容。 */
const manualAiInitial = ref<Record<string, unknown>>({});
const manualAiFields = computed<AiDraftAssistField[]>(() => [
  { key: "index_type", label: t("module_perf.contractTarget.col.type") },
  { key: "index_name", label: t("module_perf.contractTarget.col.index") },
  { key: "measure_dimension", label: t("module_perf.contractTarget.col.dimension") },
  {
    key: "attribute",
    label: t("module_perf.contractTarget.col.attribute"),
    format: (value) => t(`module_perf.contractTarget.attribute.${String(value)}`),
  },
  { key: "annual_target", label: t("module_perf.contractTarget.col.target") },
  { key: "data_source_dept", label: t("module_perf.contractTarget.col.dataSource") },
]);
/** 当前草稿作为智能填充上下文：指标名称去重、分类缺口与权重合计都由服务端计算。 */
const manualAiTargets = computed(() =>
  rows.value.map((row, index) => ({
    seq: index + 1,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: row.index_name ?? "",
    index_type: row.index_type ?? "",
    attribute: row.attribute ?? "",
    measure_dimension: row.measure_dimension ?? "",
    annual_target: row.annual_target ?? "",
    weight: row.weight == null ? "" : String(row.weight),
    cap_score: row.cap_score == null ? "" : String(row.cap_score),
    strategy_level2_id: row.strategy_level2_id ?? "",
    index_library_id: row.index_library_id ?? "",
    index_library_uuid: row.index_library_uuid ?? "",
    index_snapshot: row.index_snapshot ?? {},
  }))
);

const status = computed<ContractApprovalStatus>(() => contract.value?.approval_status ?? "draft");
const statusMeta = computed(() => STATUS_META[status.value] ?? STATUS_META.draft);

/** 驳回通知：取最近一条驳回流水带出驳回节点与操作人（1207 评审：驳回态必须可追溯） */
const REJECT_ROLE_KEYS: Record<string, string> = {
  submit: "module_perf.contractTarget.rejectRole.partyB",
  review: "module_perf.contractTarget.rejectRole.ops",
  emt: "module_perf.contractTarget.rejectRole.emt",
  coo_submit: "module_perf.contractTarget.rejectRole.ops",
  coo: "module_perf.contractTarget.rejectRole.coo",
  ceo: "module_perf.contractTarget.rejectRole.ceo",
  system: "module_perf.contractTarget.rejectRole.system",
};

const rejectNotice = computed(() => {
  if (status.value !== "rejected") return null;
  const records = contract.value?.approval_records ?? [];
  const latest = [...records].reverse().find((record) => record.action === "reject");
  return {
    role: t(REJECT_ROLE_KEYS[latest?.node ?? ""] ?? "module_perf.contractTarget.rejectRole.system"),
    operator: latest?.operator_name || "—",
    comment: contract.value?.reject_reason || latest?.comment || "—",
  };
});
/** 四类分组：未知/历史类型归入业务指标，保证每行都有落点 */
const groups = computed(() =>
  CONTRACT_TARGET_GROUPS.map((group) => {
    const groupRows = rows.value.filter((row) => {
      const type = normalizeContractTargetType(row.index_type);
      return (
        type === group.type ||
        (group.type === "业务指标" && !CONTRACT_TARGET_GROUPS.some((item) => item.type === type))
      );
    });
    const subtotal = groupRows
      .filter((row) => attributeOf(row) === "权重指标")
      .reduce((sum, row) => sum + (weightOf(row) ?? 0), 0);
    return { ...group, rows: groupRows, weightSubtotal: round2(subtotal) };
  })
);

const sourceDeptOptions = computed(() =>
  (options.value.source_depts ?? []).map((item) => ({ label: item, value: item }))
);

/**
 * 四方并行编制进度：战略/财务/团队三段以各角色「提交给乙方」的完成标记为准，
 * 未提交时显示编制中；乙方汇总段仍按权重与目标值推导（他自己就是提交人）。
 */
const progressSteps = computed(() => {
  const strategyRows = rows.value.filter(
    (row) => normalizeContractTargetType(row.index_type) === "战略指标"
  );
  const sectionState = (key: string, doneKey: string) =>
    sectionReady.value[key]
      ? { status: t(`module_perf.contractTarget.progress.${doneKey}`), tagType: "success" as const }
      : {
          status: t("module_perf.contractTarget.progress.compiling"),
          tagType: "warning" as const,
        };
  const allTargetsReady = rows.value.every((row) => (row.annual_target ?? "").trim().length > 0);
  const businessProgress = !editable.value
    ? { label: t(statusMeta.value.labelKey), type: statusMeta.value.type }
    : weightOk.value && allTargetsReady
      ? {
          label: t(
            canSubmit.value
              ? "module_perf.contractTarget.progress.submitReady"
              : "module_perf.contractTarget.progress.readyForPartyB"
          ),
          type: "success" as const,
        }
      : { label: t("module_perf.contractTarget.progress.weightPending"), type: "danger" as const };
  return (
    [
      {
        key: "strategy",
        title: t("module_perf.contractTarget.progress.strategy"),
        status: sectionReady.value.strategy
          ? t("module_perf.contractTarget.progress.strategyDone")
          : strategyRows.length
            ? t("module_perf.contractTarget.progress.autofilled")
            : t("module_perf.contractTarget.progress.pending"),
        tagType: strategyRows.length ? "success" : "info",
      },
      {
        key: "finance",
        title: t("module_perf.contractTarget.progress.finance"),
        ...sectionState("finance", "financeDone"),
      },
      {
        key: "team",
        title: t("module_perf.contractTarget.progress.team"),
        ...sectionState("hrbp", "bpDone"),
      },
      {
        key: "business",
        title: t("module_perf.contractTarget.progress.business"),
        status: businessProgress.label,
        tagType: businessProgress.type,
      },
    ] as const
  ).filter((step) =>
    showsType(
      { strategy: "战略指标", finance: "财务指标", team: "团队管理指标", business: "业务指标" }[
        step.key
      ]
    )
  );
});
/** 意见列已从目标制定九列口径移除，审批意见在审核页/详情时间轴查看 */
const editable = computed(() => status.value === "draft" || status.value === "rejected");
const sheetKey = computed(() =>
  deptId.value && periodId.value ? `${deptId.value}-${periodId.value}` : ""
);
/**
 * 保存/提交能力以服务端 `target/sheet` 返回的 can_edit / can_submit 为准：
 * 身份、部门范围、指标类型收窄都在服务端解析，前端不再读 `basicInfo.roles[].duty_code`
 * （该字段并不存在，曾导致真实被考核人看不到提交按钮）。
 */
const recordsVisible = ref(false);
useAgentPageContext(() => ({
  filters:
    sheetKey.value && loadedKey.value === sheetKey.value && !loadError.value
      ? { dept_id: String(deptId.value), period_id: String(periodId.value) }
      : undefined,
}));
const canEditSheet = ref(false);
const canSubmitSheet = ref(false);
/** 财务/人力BP/战略管理：可把本人负责的部分提交给乙方（不直接进审批流） */
const canSubmitSectionSheet = ref(false);
/** 各段编制完成标记，乙方据此判断「财务已完成 / BP已完成 / 已核验」 */
const sectionReady = ref<Record<string, boolean>>({});
const canWriteSheet = computed(
  () =>
    Boolean(sheetKey.value) &&
    loadedKey.value === sheetKey.value &&
    !loadError.value &&
    editable.value &&
    indexWriteTypes.value?.length !== 0
);
const canSaveDraft = computed(
  () => canWriteSheet.value && canEditSheet.value && hasAuth("module_perf:contract:edit")
);
const canAddManual = computed(
  () => canSaveDraft.value && (indexWriteTypes.value !== null || fieldLevel("index") === "edit")
);
const canAddLibrary = computed(
  () =>
    canSaveDraft.value &&
    (indexWriteTypes.value !== null ||
      (fieldLevel("index") === "edit" && fieldLevel("type") === "edit"))
);
const canImportStrategy = computed(
  () =>
    canSaveDraft.value &&
    indexWriteTypes.value === null &&
    showsType("战略指标") &&
    fieldVisible("index")
);
const canSubmit = computed(
  () => canWriteSheet.value && canSubmitSheet.value && hasAuth("module_perf:contract:submit")
);
const canSubmitSection = computed(
  () => canWriteSheet.value && canSubmitSectionSheet.value && hasAuth("module_perf:contract:edit")
);

function lockOf(row: PerfContractTargetItem, field: MatrixFieldKey): LockState {
  return (
    LOCK_MATRIX.find((item) => item.source === (row.source ?? "manual"))?.cells[field] ?? "edit"
  );
}

/** 系统带入的格子显示锁图标：编辑态不显示，只读/固定都算系统控制 */
function showLock(row: PerfContractTargetItem, field: MatrixFieldKey): boolean {
  const state = lockOf(row, field);
  return state === "locked" || state === "fixed";
}

const lockTip = computed(() => t("module_perf.contractTarget.lockedTip"));

const typeSelectOptions = computed(() =>
  typeOptions.value.map((item) => ({ label: item, value: item }))
);

/** 已保存快照：用于标记「已修改未保存」的单元格 */
const baseline = ref<Record<string, Record<string, unknown>>>({});

function isDirty(row: PerfContractTargetItem & { row_key?: string }, field: string): boolean {
  if (!row.row_key) return false;
  const saved = baseline.value[row.row_key];
  const current = (row as unknown as Record<string, unknown>)[field];
  if (!saved) return Boolean(current);
  return String(current ?? "") !== String(saved[field] ?? "");
}

function rowTypeWritable(row: PerfContractTargetItem): boolean {
  // 新增行允许先选类型；已有行必须是本角色可维护的类型。
  return !indexWriteTypes.value || !row.id || indexWriteTypes.value.includes(row.index_type ?? "");
}

function canEditCell(row: PerfContractTargetItem, field: MatrixFieldKey): boolean {
  if (!canSaveDraft.value || !rowTypeWritable(row) || lockOf(row, field) !== "edit") return false;
  // 指标类型录入后锁定，不允许跨组随意变更（新行仍可选类型）
  if (field === "type" && row.id) return false;
  // 底限型/红黑榜不占权重，权重列不可填
  if (field === "weight" && attributeOf(row) !== "权重指标") return false;
  // 受限角色新增指标时需要填写指标定义字段（名称/类型/属性/衡量维度/取数源），
  // 这是“新增”而非修改既有字段，不受字段权限矩阵的只读限制。
  if (!row.id && indexWriteTypes.value) {
    return (
      field === "index" ||
      field === "type" ||
      field === "attribute" ||
      field === "dimension" ||
      field === "target" ||
      field === "weight" ||
      field === "dataSource"
    );
  }
  return fieldLevel(field) === "edit";
}

function canRemoveRow(row: PerfContractTargetItem): boolean {
  if (!canSaveDraft.value || indexWriteTypes.value !== null || row.source === "strategy")
    return false;
  if (!row.id && !row.uuid) return true;

  // 整表保存会校验被删除行中所有已赋值字段的权限。隐藏字段的值无法从响应判断。
  const fields = {
    index: row.index_name,
    type: row.index_type,
    attribute: row.attribute,
    dimension: row.measure_dimension,
    target: row.annual_target,
    weight: row.weight || null,
    dataSource: row.data_source_dept || null,
  };
  return (Object.keys(fields) as (keyof typeof fields)[]).every(
    (field) =>
      fieldLevel(field) === "edit" || (fieldLevel(field) === "read" && fields[field] == null)
  );
}

const locatedKey = ref("");
async function locateTarget(seq: number) {
  const row = rows.value[seq - 1];
  if (!row) return;
  aiPanel.visible = false;
  locatedKey.value = row.row_key;
  await nextTick();
  document
    .querySelector(".contract-target-located")
    ?.scrollIntoView({ block: "center", behavior: "smooth" });
  window.setTimeout(() => {
    if (locatedKey.value === row.row_key) locatedKey.value = "";
  }, 3500);
}

function rowClassName({ row }: { row: { source?: string; row_key?: string } }): string {
  if (locatedKey.value && row.row_key === locatedKey.value) return "contract-target-located";
  return row.source === "strategy" ? "bg-(--el-color-warning-light-9)" : "";
}

function sourceTag(row: PerfContractTargetItem) {
  return SOURCE_TAG[row.source ?? "manual"] ?? SOURCE_TAG.manual;
}

function weightOf(row: PerfContractTargetItem): number | null {
  const text = row.weight === null || row.weight === undefined ? "" : String(row.weight);
  if (text.trim() === "") return null;
  const value = Number.parseFloat(text);
  return Number.isFinite(value) ? value : null;
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

const weightRows = computed(() => rows.value.filter((row) => attributeOf(row) === "权重指标"));
const weightTotal = computed(() =>
  round2(weightRows.value.reduce((sum, row) => sum + (weightOf(row) ?? 0), 0))
);
const missingWeightRows = computed(() =>
  fieldVisible("weight")
    ? rows.value.flatMap((row, index) =>
        attributeOf(row) === "权重指标" && weightOf(row) === null ? [index + 1] : []
      )
    : []
);
const weightWarning = computed(
  () => fieldVisible("weight") && Math.abs(weightTotal.value - 100) > 0.01
);
const weightTotalStr = computed(() =>
  Number.isInteger(weightTotal.value) ? String(weightTotal.value) : weightTotal.value.toFixed(2)
);

const weightDiffText = computed(() => {
  const diff = round2(100 - weightTotal.value);
  return diff > 0
    ? t("module_perf.contractTarget.weightDiffUnder", { diff: diff.toFixed(2) })
    : t("module_perf.contractTarget.weightDiffOver", { diff: Math.abs(diff).toFixed(2) });
});

/** 底栏：权重是否已满足提交条件，以及对应的提示与配色 */
const weightOk = computed(
  () => fieldVisible("weight") && !weightWarning.value && missingWeightRows.value.length === 0
);
const weightTotalClass = computed(() =>
  weightOk.value ? "text-(--el-color-success)" : "text-(--el-color-danger)"
);
const footerHint = computed(() =>
  missingWeightRows.value.length
    ? t("module_perf.contractTarget.weightMissing", { rows: missingWeightRows.value.join(", ") })
    : weightDiffText.value
);

function newRow(source: ContractTargetSource, extra: Partial<TargetRow> = {}): TargetRow {
  tempSeq += 1;
  return {
    row_key: `tmp-${Date.now()}-${tempSeq}`,
    source,
    strategy_name: "",
    index_name: "",
    // 受限角色默认预选本角色唯一可维护的类型，避免新增空行无法填写；
    // 其他角色默认业务指标，切到其他类型时行会自动归入对应分组。
    index_type: indexWriteTypes.value ? (typeOptions.value[0] ?? "") : "业务指标",
    attribute: "权重指标",
    data_source_dept: "",
    measure_dimension: "",
    annual_target: "",
    weight: "",
    cap_score: "100",
    ...extra,
  };
}

function resetFromSheet(
  detail: PerfContractDetail | null | undefined,
  targets: PerfContractTargetItem[]
): void {
  contract.value = detail ?? null;
  rows.value = targets.map((target, index) => ({
    ...target,
    row_key: target.uuid ? `row-${target.uuid}` : `tmp-${Date.now()}-${index}`,
    attribute: normalizeAttribute(target.attribute),
    data_source_dept: target.data_source_dept ?? "",
    weight: target.weight ?? "",
    cap_score: target.cap_score ?? "",
  }));
  // 载入/保存后的快照：单元格据此判断「已修改未保存」
  baseline.value = Object.fromEntries(
    rows.value.map((row) => [row.row_key, { ...(row as unknown as Record<string, unknown>) }])
  );
  savedTargets = JSON.stringify(buildTargetsPayload());
}

/** 把整表响应（查询 / 段位提交）落到页面状态：权限、指标行与各段完成标记 */
function applySheet(sheet: PerfContractTargetSheet | null): void {
  fieldPermissions.value = sheet?.field_permissions ?? {};
  visibleTypes.value = sheet?.visible_index_types;
  indexWriteTypes.value = sheet?.index_write_types ?? null;
  canEditSheet.value = sheet?.can_edit === true;
  canSubmitSheet.value = sheet?.can_submit === true;
  canSubmitSectionSheet.value = sheet?.can_submit_section === true;
  sectionReady.value = sheet?.section_ready ?? {};
  resetFromSheet(sheet?.contract ?? null, sheet?.targets ?? []);
}

async function loadOptions(): Promise<void> {
  optionsLoading.value = true;
  try {
    const res = await PerfContractAPI.contractOptions();
    options.value = res.data.data ?? { periods: [], depts: [] };
    const current =
      options.value.periods.find((item) => item.is_current) ?? options.value.periods[0];
    periodId.value =
      options.value.periods.find((item) => item.id === Number(route.query.period_id))?.id ??
      current?.id;
    if (periodId.value && periodId.value !== current?.id) {
      options.value = (await PerfContractAPI.contractOptions(periodId.value)).data.data;
    }
    const ownDept = options.value.depts.find(
      (item) => item.dept_id === userStore.basicInfo.dept_id
    );
    deptId.value = ownDept?.dept_id ?? options.value.depts[0]?.dept_id;
    // 「合约签署」页拒签后跳转过来时按该合约的部门/周期定位，避免运营再手工选一遍
    const queryDeptId = Number(route.query.dept_id);
    const queryPeriodId = Number(route.query.period_id);
    if (options.value.depts.some((item) => item.dept_id === queryDeptId)) {
      deptId.value = queryDeptId;
    }
    if (options.value.periods.some((item) => item.id === queryPeriodId)) {
      periodId.value = queryPeriodId;
    }
  } catch {
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    optionsLoading.value = false;
  }
}

async function loadSheet(): Promise<void> {
  if (!PERF_CONTRACT_API_READY || !deptId.value || !periodId.value) return;
  const key = `${deptId.value}-${periodId.value}`;
  if (loading.value && loadingKey === key) return;
  loadingKey = key;
  const seq = ++loadSeq;
  loading.value = true;
  loadError.value = false;
  try {
    const res = await PerfContractAPI.targetSheet({
      dept_id: deptId.value,
      period_id: periodId.value,
    });
    if (seq !== loadSeq) return;
    applySheet(res.data.data);
    deptInfo.value = res.data.data.dept ?? null;
    loadedKey.value = key;
    // 战略承接指标独立补齐：合约表先渲染，不把首屏卡在第二支请求上；
    // 保存/提交会等待该 Promise，避免在承接行尚未落表时生成不完整 payload。
    const mergeVersion = ++mergeSeq;
    mergePromise = mergeStrategyTargets(mergeVersion).finally(() => {
      if (mergeSeq === mergeVersion) mergePromise = null;
    });
  } catch {
    if (seq === loadSeq) {
      loadError.value = true;
      applySheet(null);
    }
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

/** 战略指标按部门承接补齐（后端保存时同样按战略ID去重，前端只负责展示与权重填写）。 */
async function mergeStrategyTargets(version: number): Promise<void> {
  // 受限角色不维护战略指标，战略承接由后端保存时补齐，避免前端插入不可保存的行
  if (!canImportStrategy.value || !deptId.value) return;
  const key = sheetKey.value;
  if (strategyMergedKey.value === key) return;
  strategyMergedKey.value = key;
  try {
    const res = await PerfContractAPI.strategyOptions(deptId.value, periodId.value);
    if (version !== mergeSeq || sheetKey.value !== key || !canImportStrategy.value) return;
    const items = res.data.data ?? [];
    const existing = new Set(
      rows.value
        .filter((row) => row.source === "strategy")
        .map((row) => row.strategy_level2_id)
        .filter(Boolean)
    );
    const missing = items.filter((item) => !existing.has(String(item.id)));
    if (!missing.length) return;
    rows.value = [...missing.map((item) => toStrategyRow(item)), ...rows.value];
  } catch {
    // 战略承接不可用（无权限/模块异常）时不阻断目标编辑，只是不自动带入
    if (version === mergeSeq && strategyMergedKey.value === key) strategyMergedKey.value = "";
  }
}

function toStrategyRow(item: PerfContractStrategyOption): TargetRow {
  return newRow("strategy", {
    strategy_name: item.strategy_name,
    index_name: item.index_name,
    index_type: "战略指标",
    attribute: "权重指标",
    data_source_dept: "",
    measure_dimension: item.measure_dimension ?? "",
    annual_target: item.annual_target ?? "",
    weight: "",
    cap_score: "100",
    strategy_level2_id: String(item.id),
  });
}

async function handleDeptOrPeriodChange(): Promise<void> {
  strategyMergedKey.value = "";
  await loadSheet();
}

function openManual(): void {
  if (!canAddManual.value) return;
  manual.form = emptyManualForm();
  // 受限角色只有一个可维护类型时直接预选；其他角色默认业务指标
  manual.form.index_type =
    typeOptions.value.length === 1 ? (typeOptions.value[0] ?? "") : "业务指标";
  manualAiInitial.value = { ...manual.form };
  manual.visible = true;
  void nextTick(() => manualAssistRef.value?.reset());
}

function applyManualAiField(key: string, value: unknown): void {
  (manual.form as unknown as Record<string, unknown>)[key] = value ?? "";
}

/** 单次模型调用完成结构化生成；复用智标推荐引擎与当前合约上下文。 */
async function generateManualDraft(description: string): Promise<AiDraftAssistResult> {
  if (!canAddManual.value) throw new Error(t("module_perf.contractAi.readOnly"));
  const res = await PerfContractAiAPI.fillDraft({
    description,
    dept_id: deptId.value,
    period_id: periodId.value,
    contract_id: contract.value?.id,
    targets: manualAiTargets.value,
    allowed_types: typeOptions.value,
  });
  return res.data.data;
}

async function confirmManual(): Promise<void> {
  if (!canAddManual.value) return;
  const valid = await Promise.resolve(manualFormRef.value?.validate()).catch(() => false);
  if (!valid) return;
  rows.value = [...rows.value, newRow("manual", { ...manual.form })];
  manual.visible = false;
}

/** 同步战略指标：一键从 P4 战略表带入本部门承接的二级策略，按 strategy_level2_id 幂等去重 */
async function handleSyncStrategy(): Promise<void> {
  if (!canImportStrategy.value || !deptId.value || strategySyncing.value) return;
  strategySyncing.value = true;
  try {
    const res = await PerfContractAPI.strategyOptions(deptId.value, periodId.value);
    const existing = new Set(
      rows.value
        .filter((row) => row.source === "strategy")
        .map((row) => row.strategy_level2_id)
        .filter(Boolean)
    );
    const missing = (res.data.data ?? []).filter((item) => !existing.has(String(item.id)));
    if (missing.length) rows.value = [...missing.map((item) => toStrategyRow(item)), ...rows.value];
    ElMessage.success(
      missing.length
        ? t("module_perf.contractTarget.strategySynced", { count: missing.length })
        : t("module_perf.contractTarget.strategyUpToDate")
    );
  } catch {
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    strategySyncing.value = false;
  }
}

function removeRow(row: PerfContractTargetItem & { row_key?: string }): void {
  if (!canRemoveRow(row)) return;
  rows.value = rows.value.filter((item) => item.row_key !== row.row_key);
}

/** 切到底限型/红黑榜时权重自动归 0；切回权重指标由用户重新填写 */
function handleAttributeChange(row: TargetRow): void {
  if (attributeOf(row) !== "权重指标") row.weight = "0";
}

async function openLibrary(): Promise<void> {
  if (!canAddLibrary.value) return;
  library.visible = true;
  library.indexType = indexWriteTypes.value ? (typeOptions.value[0] ?? "") : "";
  library.keyword = "";
  library.page = 1;
  library.selected = [];
  await loadLibrary();
}

async function loadLibrary(): Promise<void> {
  if (!canAddLibrary.value) return;
  library.loading = true;
  try {
    const res = await PerfContractAPI.libraryOptions({
      dept_id: deptId.value,
      period_id: periodId.value,
      index_type: library.indexType || undefined,
      keyword: library.keyword.trim() || undefined,
    });
    library.items = res.data.data ?? [];
    // 重新检索后旧勾选可能已不在结果里，清掉跨页保留的选择
    library.page = 1;
    library.selected = [];
    libraryTableRef.value?.elTableRef?.clearSelection();
  } catch {
    library.items = [];
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    library.loading = false;
  }
}

function onLibrarySelectionChange(selected: PerfContractLibraryOption[]): void {
  library.selected = selected;
}

function canSelectLibraryItem(item: PerfContractLibraryOption): boolean {
  return (
    canAddLibrary.value &&
    (indexWriteTypes.value !== null
      ? indexWriteTypes.value.includes(item.index_type)
      : item.definition == null || fieldLevel("dimension") === "edit")
  );
}

function confirmLibrary(): void {
  if (!canAddLibrary.value) return;
  const selected = library.selected.filter(canSelectLibraryItem);
  if (!selected.length) {
    ElMessage.warning(t("module_perf.contractTarget.libraryEmpty"));
    return;
  }
  const added = selected.map((item) =>
    newRow("library", {
      index_name: item.name,
      index_type: item.index_type,
      attribute: normalizeAttribute(item.attribute),
      data_source_dept: item.source_dept ?? "",
      measure_dimension: item.definition ?? "",
      annual_target: "",
      weight: "",
      cap_score: "100",
      index_library_id: String(item.id),
    })
  );
  rows.value = [...rows.value, ...added];
  library.visible = false;
}

function buildTargetsPayload(): PerfContractTargetFormItem[] {
  // 受限角色新增行需要提交指标定义字段；既有行仍严格按字段权限矩阵
  const includeField = (row: TargetRow, field: MatrixFieldKey) =>
    rowTypeWritable(row) &&
    (fieldLevel(field) === "edit" || (!row.id && indexWriteTypes.value !== null));
  return rows.value.map((row) => ({
    id: row.id || undefined,
    uuid: row.uuid || undefined,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: includeField(row, "index") ? (row.index_name ?? "") : undefined,
    index_type: includeField(row, "type") ? (row.index_type ?? "") : undefined,
    attribute: includeField(row, "attribute") ? attributeOf(row) : undefined,
    data_source_dept: includeField(row, "dataSource") ? (row.data_source_dept ?? "") : undefined,
    measure_dimension: includeField(row, "dimension") ? (row.measure_dimension ?? "") : undefined,
    annual_target: includeField(row, "target") ? (row.annual_target ?? "") : undefined,
    weight: includeField(row, "weight") ? String(row.weight ?? "") : undefined,
    strategy_level2_id: row.strategy_level2_id ?? undefined,
    index_library_id: row.index_library_id ?? undefined,
  }));
}

function validateBeforeSave(): boolean {
  if (!deptId.value || !periodId.value) {
    ElMessage.error(t("module_perf.contractTarget.selectDeptPeriod"));
    return false;
  }
  if (!rows.value.length) {
    ElMessage.warning(t("module_perf.contractTarget.emptyTargets"));
    return false;
  }
  const missing = fieldVisible("index") && rows.value.some((row) => !(row.index_name ?? "").trim());
  if (missing) {
    ElMessage.error(t("module_perf.contractTarget.indexNameRequired"));
    return false;
  }
  return true;
}

async function handleSave(): Promise<void> {
  if (!canSaveDraft.value) return;
  // 等战略承接行补齐后再生成 payload，避免保存快照缺少自动带入的行
  if (mergePromise) await mergePromise;
  if (!canSaveDraft.value || !validateBeforeSave()) return;
  saving.value = true;
  try {
    const res = await PerfContractAPI.saveTarget({
      contract_id: contract.value?.id,
      dept_id: deptId.value!,
      period_id: periodId.value!,
      targets: buildTargetsPayload(),
    });
    resetFromSheet(res.data.data, res.data.data?.targets ?? []);
    strategyMergedKey.value = `${deptId.value}-${periodId.value}`;
    // 段位负责人保存草稿会撤回自己的「已提交」标记，刷新进度卡（保存响应不带段位状态）
    if (canSubmitSectionSheet.value) await loadSheet();
    ElMessage.success(t("module_perf.contractTarget.saveSuccess"));
  } catch (error: unknown) {
    ElMessage.error(resolveError(error, t("module_perf.contractTarget.saveFailed")));
  } finally {
    saving.value = false;
  }
}

/**
 * 财务/人力BP/战略管理：提交本人负责的部分给乙方部门负责人。
 * 服务端先按整表保存再打完成标记，所以这里不做权重 = 100 的校验（权重由乙方统筹）。
 */
async function handleSectionSubmit(): Promise<void> {
  if (!canSubmitSection.value) return;
  if (mergePromise) await mergePromise;
  if (!canSubmitSection.value || !validateBeforeSave()) return;
  submitting.value = true;
  try {
    const res = await PerfContractAPI.submitTargetSection({
      contract_id: contract.value?.id,
      dept_id: deptId.value!,
      period_id: periodId.value!,
      targets: buildTargetsPayload(),
    });
    applySheet(res.data.data);
    strategyMergedKey.value = `${deptId.value}-${periodId.value}`;
    ElMessage.success(t("module_perf.contractTarget.sectionSubmitSuccess"));
  } catch (error: unknown) {
    ElMessage.error(resolveError(error, t("module_perf.contractTarget.saveFailed")));
  } finally {
    submitting.value = false;
  }
}

async function handleSubmit(): Promise<void> {
  if (!canSubmit.value) return;
  // 承接行的补齐会改变权重校验与 payload，先等它完成
  if (mergePromise) await mergePromise;
  if (!canSubmit.value) return;
  const contractId = contract.value?.id;
  if (!contractId) {
    ElMessage.warning(t("module_perf.contractTarget.saveFirst"));
    return;
  }
  if (missingWeightRows.value.length) {
    ElMessage.error(
      t("module_perf.contractTarget.weightMissing", { rows: missingWeightRows.value.join(", ") })
    );
    return;
  }
  if (weightWarning.value) {
    ElMessage.error(t("module_perf.contractTarget.weightMust100", { total: weightTotalStr.value }));
    return;
  }
  if (JSON.stringify(buildTargetsPayload()) !== savedTargets) {
    ElMessage.warning(t("module_perf.contractTarget.saveFirst"));
    return;
  }

  // P7.3：先跑确定性 RulePack 审查（无模型调用）；审查失败只提示，不阻断现有提交规则。
  reviewDialog.contractId = contractId;
  reviewDialog.review = null;
  reviewDialog.visible = true;
  const review = await loadContractReview(contractId);
  if (review === null) {
    reviewDialog.visible = false;
    try {
      await ElMessageBox.confirm(
        t("module_perf.contractTarget.submitConfirm", { dept: deptInfo.value?.dept_name ?? "" }),
        t("module_perf.contractTarget.submit"),
        {
          type: "warning",
          confirmButtonText: t("module_perf.contractTarget.confirm"),
          cancelButtonText: t("module_perf.contractTarget.cancel"),
        }
      );
    } catch {
      return;
    }
    await doSubmit(contractId);
  }
}

async function loadContractReview(contractId: number): Promise<ContractAiReview | null> {
  reviewDialog.loading = true;
  try {
    const res = await PerfContractAiAPI.review({ contract_id: contractId });
    reviewDialog.review = res.data.data;
    return res.data.data;
  } catch {
    ElMessage.warning(t("module_perf.contractAi.reviewFailed"));
    return null;
  } finally {
    reviewDialog.loading = false;
  }
}

async function proceedAfterReview(): Promise<void> {
  const contractId = reviewDialog.contractId;
  reviewDialog.visible = false;
  if (contractId) await doSubmit(contractId);
}

async function doSubmit(contractId: number): Promise<void> {
  if (!canSubmit.value || contract.value?.id !== contractId) return;
  submitting.value = true;
  try {
    const res = await PerfContractAPI.submitTarget({ contract_id: contractId });
    resetFromSheet(res.data.data, res.data.data?.targets ?? []);
    ElMessage.success(t("module_perf.contractTarget.submitSuccess"));
  } catch {
    // 请求拦截器会显示服务端给出的提交失败原因。
  } finally {
    submitting.value = false;
  }
}

const adoptionPolicy = computed(() => ({
  types: typeOptions.value,
  library: canAddLibrary.value,
  manual: canAddManual.value,
  dimension: indexWriteTypes.value !== null || fieldLevel("dimension") === "edit",
}));

function handleAiAdopt(items: Partial<PerfContractTargetItem>[]): void {
  if (!canSaveDraft.value || !items.length) return;
  const issue = adoptionIssue(rows.value, items, adoptionPolicy.value);
  if (issue) {
    ElMessage.warning(t("module_perf.contractAi." + issue));
    return;
  }
  const added = items.map((item) => newRow(item.source!, item));
  rows.value = [...rows.value, ...added];
  ElMessage.success(t("module_perf.contractAi.adoptedCount", { count: added.length }));
}

function resolveError(error: unknown, fallback: string): string {
  const response = (error as { response?: { data?: { msg?: string } } })?.response;
  return response?.data?.msg || fallback;
}

watch([deptId, periodId], async ([, period], [, previous]) => {
  if (!optionsLoading.value && period && period !== previous) {
    optionsLoading.value = true;
    ++loadSeq;
    ++mergeSeq;
    loading.value = false;
    loadedKey.value = "";
    applySheet(null);
    try {
      options.value = (await PerfContractAPI.contractOptions(period)).data.data;
      if (!options.value.depts.some((item) => item.dept_id === deptId.value)) {
        deptId.value = options.value.depts[0]?.dept_id;
      }
    } catch {
      options.value.depts = [];
      deptId.value = undefined;
      loadError.value = true;
      return;
    } finally {
      optionsLoading.value = false;
    }
  }
  if (optionsLoading.value || !deptId.value || !periodId.value) return;
  const key = `${deptId.value}-${periodId.value}`;
  if (key === loadedKey.value || (loading.value && key === loadingKey)) return;
  void handleDeptOrPeriodChange();
});

onMounted(async () => {
  await loadOptions();
  await loadSheet();
});
</script>

<style scoped>
:deep(.contract-target-located > td.el-table__cell) {
  background: var(--el-color-primary-light-9);
  box-shadow: inset 0 -2px var(--el-color-primary);
}

.target-toolbar .el-button {
  --el-component-custom-height: 32px;

  height: var(--el-component-custom-height);
  padding-inline: 12px;
  margin-left: 0;
  font-size: var(--font-size-data);
}

.weight-breakdown {
  flex: 1 1 380px;
  min-width: 0;
  max-width: 560px;
}
</style>
