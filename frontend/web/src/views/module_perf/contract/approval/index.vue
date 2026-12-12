<!--
  合约审核（P5.3）：左右分栏审批工作台。

  1209 评审重构：
  - 顶部 5 态统计卡（待我审批 / 待分管 EMT / 待运营初审 / 已初审待提交 COO / 待 COO 终审）；
  - 四维 Tab（待我审批 / 已初审待提交 COO / 全部审核单 / 已驳回）+ 周期/关键字筛选；
  - 左侧合约卡片（部门、乙方、EMT、指标数、权重合计、提交时间），默认选中第一条；
  - 右侧五段进度 + 上一节点变更摘要 + AI 质量初审辅助 + 四类指标分组表 + 逐条意见/权重调整；
  - 审批动作仍以服务端 `can_approve` 为准，前端不推断角色。

  `已初审待提交 COO` 复用流程的 `coo_submit` 节点：运营初审通过后停在缓冲池，
  勾选后一键批量提交 COO；审核期可在线编辑五个业务字段、删除非战略指标，
  变更留痕随审批流水返回并在下一节点以红绿 Diff 展示。
-->
<template>
  <div class="fa-full-height">
    <!-- 四维 Tab + 周期/关键字筛选 -->
    <FaCard v-if="!taskId" class="mt-0 shrink-0">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="approval-tabs flex flex-wrap items-center gap-1.5">
          <ElButton
            v-for="tab in tabs"
            :key="tab.key"
            size="small"
            :type="activeTab === tab.key ? 'primary' : 'default'"
            :plain="activeTab !== tab.key"
            :disabled="tab.disabled"
            @click="handleTabClick(tab)"
          >
            {{ t(tab.labelKey) }}
            <ElTag size="small" :type="activeTab === tab.key ? 'primary' : 'info'" class="ml-1">
              {{ tab.count }}
            </ElTag>
          </ElButton>
        </div>
        <FaSearchBar
          bare
          class="min-w-0"
          :items="searchItems"
          :show-reset="false"
          :disabled-search="listLoading"
          @search="handleFilter"
        >
          <template #period_id>
            <ElSelect
              v-model="searchForm.period_id"
              clearable
              :placeholder="t('module_perf.contractApproval.filterPeriod')"
              @change="handleFilter"
            >
              <ElOption
                v-for="item in periodOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </ElSelect>
          </template>
          <template #keyword>
            <ElInput
              v-model="searchForm.keyword"
              clearable
              :placeholder="t('module_perf.contractApproval.filterKeyword')"
              @clear="handleFilter"
            />
          </template>
        </FaSearchBar>
      </div>
    </FaCard>

    <FaStatGroup
      v-if="!taskId"
      class="mt-3 shrink-0"
      :items="approvalStats"
      @select="handleStatClick"
    />

    <!-- 已初审待提交 COO：多选后一键批量提交 -->
    <div
      v-if="!taskId && activeTab === 'ready_coo'"
      class="mt-3 flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-md border border-(--el-color-primary-light-7) bg-(--el-color-primary-light-9) px-3 py-2"
    >
      <span class="text-sm text-(--el-color-primary)">
        {{ t("module_perf.contractApproval.batch.selected", { count: selectedIds.length }) }}
      </span>
      <ElButton
        size="small"
        type="primary"
        :disabled="!selectedIds.length"
        :loading="batchSubmitting"
        @click="handleBatchSubmit"
      >
        {{ t("module_perf.contractApproval.batch.submit") }}
      </ElButton>
    </div>

    <ElRow :gutter="12" class="approval-panes mt-3 flex-1">
      <ElCol v-if="!taskId" :xs="24" :lg="7" class="h-full min-h-0">
        <FaCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{ t("module_perf.contractApproval.listTitle") }}</b>
              <span class="text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.contract.total", { count: total }) }}
              </span>
            </div>
          </template>

          <ElScrollbar v-loading="listLoading" class="min-h-0 flex-1 px-3 pb-3">
            <ElAlert v-if="listError" type="error" :closable="false" show-icon>
              <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
              <div class="flex flex-wrap items-center gap-2">
                <span>{{ t("module_perf.pageState.errorDesc") }}</span>
                <ElButton size="small" type="primary" plain @click="loadList()">
                  {{ t("module_perf.pageState.retry") }}
                </ElButton>
              </div>
            </ElAlert>
            <ElEmpty
              v-else-if="!listLoading && !contracts.length"
              :image-size="70"
              :description="emptyListText"
            />
            <div v-else class="flex flex-col gap-2">
              <div
                v-for="row in contracts"
                :key="row.id"
                class="flex cursor-pointer items-start gap-1 rounded-md border p-2.5 transition-colors hover:bg-(--el-fill-color-light)"
                :class="
                  row.id === activeId
                    ? 'border-(--el-color-primary) bg-(--el-color-primary-light-9)'
                    : 'border-(--el-border-color-lighter)'
                "
                @click="selectContract(row)"
              >
                <ElCheckbox
                  v-if="activeTab === 'ready_coo'"
                  class="mr-1"
                  :model-value="row.id ? selectedIds.includes(row.id) : false"
                  @click.stop
                  @change="row.id && toggleSelection(row.id)"
                />
                <div class="min-w-0 flex-1">
                  <div class="flex items-center justify-between gap-2">
                    <span class="truncate text-sm font-medium">{{ row.dept_name ?? "—" }}</span>
                    <ElTag size="small" :type="statusMeta(row.approval_status).type">
                      {{ t(statusMeta(row.approval_status).labelKey) }}
                    </ElTag>
                  </div>
                  <div
                    class="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-(--el-text-color-secondary)"
                  >
                    <span class="truncate">
                      {{ t("module_perf.contractApproval.detailPartyB") }}：{{
                        row.party_b_name || "—"
                      }}
                      ｜ {{ t("module_perf.contractApproval.detailEmt") }}：{{
                        row.emt_name || "—"
                      }}
                    </span>
                    <span
                      class="font-semibold"
                      :class="
                        row.weight_total === '100'
                          ? 'text-(--el-color-success)'
                          : 'text-(--el-color-danger)'
                      "
                    >
                      {{ t("module_perf.contractApproval.detailWeight") }}
                      {{ row.weight_total ?? "—" }}%
                    </span>
                  </div>
                  <div
                    class="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-(--el-text-color-secondary)"
                  >
                    <span>
                      {{
                        t("module_perf.contractApproval.targetCount", {
                          count: row.target_count ?? 0,
                        })
                      }}
                      <template v-if="row.legacy_in_flight">
                        ·
                        <ElTag size="small" type="danger" effect="plain">
                          {{ t("module_perf.contractVersion.legacyTag") }}
                        </ElTag>
                      </template>
                    </span>
                    <span>{{ formatTime(row.submitted_time) }}</span>
                  </div>
                </div>
              </div>
            </div>
          </ElScrollbar>
          <div class="flex shrink-0 justify-end px-3">
            <ElPagination
              v-model:current-page="pageNo"
              v-model:page-size="pageSize"
              size="small"
              background
              layout="prev, pager, next"
              :total="total"
              @current-change="loadList()"
            />
          </div>
        </FaCard>
      </ElCol>

      <ElCol :xs="24" :lg="taskId ? 24 : 17" class="h-full min-h-0">
        <FaCard v-loading="detailLoading" class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>
                {{ detail ? `${detail.dept_name} · ${detail.period_code ?? "—"}` : "" }}
                {{ t("module_perf.contractApproval.detailTitle") }}
              </b>
              <div class="flex items-center gap-2">
                <ElButton
                  v-if="detail"
                  size="small"
                  plain
                  :loading="reviewPanel.loading"
                  @click="openContractReview"
                >
                  {{ t("module_perf.contractAi.viewReview") }}
                </ElButton>
                <ElTag v-if="detail" size="small" :type="statusMeta(detail.approval_status).type">
                  {{ t(statusMeta(detail.approval_status).labelKey) }}
                </ElTag>
              </div>
            </div>
          </template>

          <ElEmpty
            v-if="!detail"
            :image-size="80"
            :description="t('module_perf.contractApproval.emptyDetail')"
          />
          <ElScrollbar v-else class="min-h-0 flex-1">
            <div class="px-1">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div class="min-w-0">
                  <div class="text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.contractApproval.detailPartyB") }}：{{
                      detail.party_b_name || "—"
                    }}
                    ｜ {{ t("module_perf.contractApproval.detailEmt") }}：{{
                      detail.emt_name || "—"
                    }}
                    ｜ {{ t("module_perf.contractApproval.detailSubmittedAt") }}：{{
                      formatTime(detail.submitted_time)
                    }}
                  </div>
                  <div class="mt-1 text-xs">
                    <span v-if="canApprove" class="text-(--el-color-primary)">
                      {{ t("module_perf.contractApproval.editableHint") }}
                    </span>
                    <span v-else class="text-(--el-text-color-secondary)">
                      {{ t("module_perf.contractApproval.readonlyHint") }}
                    </span>
                  </div>
                </div>
              </div>

              <!-- 五段进度条 -->
              <div class="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1">
                <template v-for="(step, index) in STEPS" :key="step.key">
                  <div class="flex items-center gap-1.5">
                    <span
                      class="flex h-6 w-6 items-center justify-center rounded-full text-xs font-medium"
                      :class="stepClass(index)"
                    >
                      <ElIcon v-if="index < currentStep"><Check /></ElIcon>
                      <span v-else>{{ index + 1 }}</span>
                    </span>
                    <span
                      class="text-xs"
                      :class="
                        index <= currentStep
                          ? 'text-(--el-text-color-primary)'
                          : 'text-(--el-text-color-secondary)'
                      "
                    >
                      {{ t(step.labelKey) }}
                    </span>
                  </div>
                  <ElIcon
                    v-if="index < STEPS.length - 1"
                    class="text-(--el-text-color-secondary)"
                    :size="12"
                  >
                    <ArrowRight />
                  </ElIcon>
                </template>
              </div>

              <!-- 上一节点变更摘要 + AI 质量初审辅助 -->
              <div class="mt-3 grid gap-3 lg:grid-cols-2">
                <FaCard class="mt-0">
                  <div class="mb-1 flex items-center justify-between gap-2 text-sm font-medium">
                    <span>{{ t("module_perf.contractApproval.diffTitle") }}</span>
                    <span class="text-xs text-(--el-text-color-secondary)">
                      {{ formatTime(lastNodeRecord?.operated_time) }}
                    </span>
                  </div>
                  <template v-if="lastNodeRecord">
                    <div class="text-sm">
                      <b>{{ nodeLabel(lastNodeRecord.node) }}</b>
                      {{ t("module_perf.contractApproval.diffAction") }}：{{
                        lastNodeRecord.comment || "—"
                      }}
                    </div>
                    <ul
                      v-if="lastAdjustments.length"
                      class="mt-1 space-y-1 text-xs text-(--el-text-color-regular)"
                    >
                      <li v-for="(item, index) in lastAdjustments" :key="index">
                        •
                        {{
                          t("module_perf.contractApproval.diffAdjust", { item: String(index + 1) })
                        }}
                        {{ adjustmentText(item) }}
                      </li>
                    </ul>
                    <ul
                      v-if="lastTargetDiffs.length"
                      class="mt-1 space-y-1 text-xs text-(--el-text-color-regular)"
                    >
                      <li v-for="(diff, index) in lastTargetDiffs" :key="index">
                        • {{ targetDiffText(diff) }}：
                        <span class="text-(--el-color-danger) line-through">{{ diff.old }}</span>
                        →
                        <span class="text-(--el-color-success)">{{ diff.new }}</span>
                      </li>
                    </ul>
                    <div
                      v-if="!lastAdjustments.length && !lastTargetDiffs.length"
                      class="mt-1 text-xs text-(--el-text-color-secondary)"
                    >
                      {{ t("module_perf.contractApproval.diffEmpty") }}
                    </div>
                    <div
                      v-if="localDiffs.length"
                      class="mt-2 border-t border-(--el-border-color-lighter) pt-2"
                    >
                      <div class="text-xs font-medium">
                        {{
                          t("module_perf.contractApproval.localDiffTitle", {
                            count: localDiffs.length,
                          })
                        }}
                      </div>
                      <ul class="mt-1 space-y-1 text-xs text-(--el-text-color-regular)">
                        <li v-for="(item, index) in localDiffs" :key="index">
                          • {{ item.target.index_name }} · {{ diffFieldLabel(item.field) }}：
                          <span class="text-(--el-color-danger) line-through">{{
                            item.oldValue
                          }}</span>
                          →
                          <span class="text-(--el-color-success)">{{ item.newValue }}</span>
                        </li>
                      </ul>
                    </div>
                  </template>
                  <div v-else class="text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.contractApproval.diffNoRecord") }}
                  </div>
                </FaCard>

                <FaCard class="mt-0">
                  <div class="mb-1 flex items-center justify-between gap-2 text-sm font-medium">
                    <span>{{ t("module_perf.contractApproval.aiTitle") }}</span>
                    <span
                      :class="weightOk ? 'text-(--el-color-success)' : 'text-(--el-color-danger)'"
                    >
                      {{
                        weightOk
                          ? t("module_perf.contractApproval.aiWeightOk")
                          : t("module_perf.contractApproval.aiWeightBad")
                      }}
                    </span>
                  </div>
                  <div class="text-xs text-(--el-text-color-regular)">
                    •
                    {{
                      t("module_perf.contractApproval.aiStructure", {
                        weight: String(currentWeightTotal),
                      })
                    }}
                  </div>
                  <div class="mt-1 text-xs text-(--el-text-color-regular)">
                    •
                    <span :class="manualCount ? 'text-(--el-color-warning)' : ''">
                      {{
                        manualCount
                          ? t("module_perf.contractApproval.aiManual", { count: manualCount })
                          : t("module_perf.contractApproval.aiLibrary")
                      }}
                    </span>
                  </div>
                  <PerfContractAiBrief
                    class="mt-2"
                    :contract-id="detail.id"
                    @use-as-opinion="applyBriefOpinion"
                  />
                </FaCard>
              </div>

              <!-- 四类指标分组表 -->
              <div class="mt-4 space-y-3">
                <div
                  v-for="group in groupedTargets"
                  :key="group.key"
                  class="overflow-hidden rounded-md border border-(--el-border-color-lighter)"
                >
                  <div
                    class="flex flex-wrap items-center justify-between gap-2 bg-(--el-fill-color-light) px-3 py-2"
                  >
                    <div class="flex min-w-0 flex-wrap items-center gap-2">
                      <ElTag size="small" type="primary" effect="dark">
                        {{ t(group.labelKey) }}
                      </ElTag>
                      <span class="text-xs text-(--el-text-color-secondary)">
                        {{
                          t("module_perf.contractTarget.group.itemCount", {
                            count: group.rows.length,
                          })
                        }}
                      </span>
                      <span class="text-xs text-(--el-text-color-secondary)">
                        {{ t(group.hintKey) }}
                      </span>
                    </div>
                    <span class="text-xs text-(--el-text-color-regular)">
                      {{ t("module_perf.contractTarget.group.weightSubtotal") }}：
                      <b>{{ group.weightSubtotal }}%</b>
                    </span>
                  </div>
                  <FaTable
                    v-if="group.rows.length"
                    :data="group.rows"
                    :columns="groupColumns"
                    row-key="uuid"
                    border
                    size="small"
                    :show-table-header="true"
                    disable-row-drag
                  >
                    <template #index_name="{ row }">
                      <div class="flex min-w-0 items-center gap-1">
                        <span class="truncate">{{ row.index_name || "—" }}</span>
                        <ElTag size="small" type="info" effect="plain">
                          {{ t("module_perf.contractTarget.nameLocked") }}
                        </ElTag>
                      </div>
                      <div class="mt-0.5">
                        <ElTag size="small" type="info" effect="plain">
                          {{ t(sourceLabelKey(row)) }}
                        </ElTag>
                      </div>
                    </template>
                    <template #measure_dimension="{ row }">
                      <PerfEditableCell
                        v-model="row.measure_dimension"
                        :editable="canEditTargets"
                        :dirty="isTargetChanged(row as EditTargetRow, 'measure_dimension')"
                        :placeholder="t('module_perf.contractTarget.col.dimension')"
                      />
                    </template>
                    <template #attribute="{ row }">
                      <ElSelect
                        v-if="canEditTargets"
                        v-model="row.attribute"
                        size="small"
                        class="w-full"
                        @change="handleEditAttribute(row as EditTargetRow)"
                      >
                        <ElOption
                          v-for="item in ATTRIBUTE_OPTIONS"
                          :key="item.value"
                          :label="t(`module_perf.contractTarget.attribute.${item.value}`)"
                          :value="item.value"
                        />
                      </ElSelect>
                      <span v-else>{{ attributeLabel(row) }}</span>
                    </template>
                    <template #annual_target="{ row }">
                      <PerfEditableCell
                        v-model="row.annual_target"
                        :editable="canEditTargets"
                        :dirty="isTargetChanged(row as EditTargetRow, 'annual_target')"
                        :placeholder="t('module_perf.contractTarget.col.target')"
                      />
                    </template>
                    <template #weight="{ row }">
                      <PerfEditableCell
                        v-if="attributeOf(row) === '权重指标'"
                        v-model="row.weight"
                        suffix="%"
                        :editable="canEditTargets"
                        :dirty="isTargetChanged(row as EditTargetRow, 'weight')"
                        placeholder="—"
                      />
                      <span v-else class="text-xs text-(--el-text-color-secondary)">
                        {{ t("module_perf.contractTarget.noWeight") }}
                      </span>
                    </template>
                    <template #data_source_dept="{ row }">
                      <PerfEditableCell
                        v-model="row.data_source_dept"
                        :type="sourceDeptOptions.length ? 'select' : 'text'"
                        :options="sourceDeptOptions.map((item) => ({ label: item, value: item }))"
                        :editable="canEditTargets"
                        :dirty="isTargetChanged(row as EditTargetRow, 'data_source_dept')"
                        :placeholder="t('module_perf.contractTarget.dataSourcePlaceholder')"
                      />
                    </template>
                    <template #operation="{ row }">
                      <span
                        v-if="row.source === 'strategy'"
                        class="text-xs text-(--el-text-color-secondary)"
                      >
                        {{ t("module_perf.contractTarget.notDeletable") }}
                      </span>
                      <ElButton
                        v-else-if="canEditTargets"
                        link
                        type="danger"
                        :icon="Delete"
                        @click="deleteEditTarget(row as EditTargetRow)"
                      />
                      <span v-else class="text-xs text-(--el-text-color-secondary)">—</span>
                    </template>
                  </FaTable>
                </div>
              </div>

              <div class="mt-4">
                <b class="text-sm">{{ t("module_perf.contractApproval.timelineTitle") }}</b>
                <PerfContractApprovalRecords class="mt-2" :records="records" />
              </div>

              <!-- 逐条意见与权重调整（当前后端可写能力） -->
              <div
                v-if="isPending && canApprove"
                class="mt-4 rounded-md border border-(--el-border-color-lighter) p-3"
              >
                <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <b class="text-sm">{{ t("module_perf.contractApproval.actionTitle") }}</b>
                  <ElTag size="small" type="warning" effect="plain">
                    {{
                      t("module_perf.contractApproval.currentNode", { node: nodeLabel(statusNode) })
                    }}
                  </ElTag>
                </div>

                <ElAlert
                  v-if="detail.approval_status === 'pending_review'"
                  class="mb-2"
                  type="info"
                  :closable="false"
                  show-icon
                  :title="t('module_perf.contractApproval.adjustmentHint')"
                />
                <ElAlert
                  class="mb-2"
                  type="info"
                  :closable="false"
                  show-icon
                  :title="t('module_perf.contractApproval.opinionHint')"
                />
                <FaTable
                  :data="targets"
                  :columns="actionColumns"
                  row-key="id"
                  border
                  size="small"
                  :show-table-header="false"
                  max-height="320"
                  disable-row-drag
                >
                  <template #weight="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
                  <template #cap_score="{ row }">
                    {{
                      row.cap_score
                        ? t("module_perf.contractTarget.scoreValue", { score: row.cap_score })
                        : t("module_perf.contractApproval.capScoreDefault")
                    }}
                  </template>
                  <template #weight_delta="{ row }">
                    <ElInput
                      v-model="adjustmentOf(row).weight_delta"
                      size="small"
                      placeholder="0"
                    />
                  </template>
                  <template #cap_score_delta="{ row }">
                    <ElInput
                      v-model="adjustmentOf(row).cap_score_delta"
                      size="small"
                      placeholder="0"
                    />
                  </template>
                  <template
                    v-for="opinion in OPINION_COLUMNS"
                    :key="opinion.field"
                    #[opinion.field]="{ row }"
                  >
                    <ElInput
                      v-if="statusNode === opinion.node"
                      v-model="opinionOf(row)[opinion.field]"
                      size="small"
                      maxlength="1000"
                      :placeholder="
                        t('module_perf.contractApproval.opinionPlaceholder', {
                          node: nodeLabel(statusNode),
                        })
                      "
                    />
                    <span v-else class="text-xs whitespace-normal text-(--el-text-color-secondary)">
                      {{ row[opinion.field] || "—" }}
                    </span>
                  </template>
                </FaTable>
                <div
                  v-if="detail.approval_status === 'pending_review'"
                  class="mt-2 flex items-center justify-end gap-2 text-xs"
                >
                  <span>{{ t("module_perf.contractApproval.adjustedTotal") }}</span>
                  <span
                    class="text-sm font-semibold"
                    :class="
                      adjustedTotalValid ? 'text-(--el-color-success)' : 'text-(--el-color-danger)'
                    "
                  >
                    {{ adjustedTotalStr }}%
                  </span>
                  <span v-if="!adjustedTotalValid" class="text-(--el-color-danger)">
                    {{ t("module_perf.contractApproval.adjustInvalid") }}
                  </span>
                </div>
              </div>

              <!-- 底部审批决策区 -->
              <FaSummaryBar v-if="isPending && canApprove" sticky class="mt-3">
                <div class="flex w-full flex-wrap items-center justify-between gap-2">
                  <div class="flex flex-wrap items-center gap-3">
                    <span
                      class="text-sm font-semibold"
                      :class="weightOk ? 'text-(--el-color-success)' : 'text-(--el-color-danger)'"
                    >
                      {{ t("module_perf.contractApproval.decisionWeight") }}：{{
                        currentWeightTotal
                      }}
                      / 100%
                    </span>
                    <span class="text-xs text-(--el-text-color-secondary)">
                      {{
                        t("module_perf.contractApproval.decisionModified", { count: modifiedCount })
                      }}
                    </span>
                  </div>
                  <span class="text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.contractApproval.noAddHint") }}
                  </span>
                </div>
                <ElInput
                  v-model="comment"
                  class="mt-2"
                  type="textarea"
                  :rows="2"
                  maxlength="1000"
                  show-word-limit
                  :placeholder="t('module_perf.contractApproval.commentPlaceholder')"
                />
                <template #actions>
                  <ElButton
                    type="danger"
                    plain
                    :loading="acting === 'reject'"
                    @click="handleReject"
                  >
                    {{ rejectLabel }}
                  </ElButton>
                  <ElButton type="primary" :loading="acting === 'approve'" @click="handleApprove">
                    {{ approveLabel }}
                  </ElButton>
                </template>
              </FaSummaryBar>
              <FaSummaryBar v-else class="mt-3">
                <strong
                  >{{ t("module_perf.contractApproval.decisionWeight") }}
                  {{ currentWeightTotal }}%</strong
                >
                <template #actions>
                  <ElTag :type="statusMeta(detail.approval_status).type">{{
                    t(statusMeta(detail.approval_status).labelKey)
                  }}</ElTag>
                </template>
              </FaSummaryBar>
              <ElAlert
                v-if="!(isPending && canApprove) && detail.legacy_in_flight"
                class="mt-3"
                type="warning"
                :closable="false"
                show-icon
                :title="t('module_perf.contractVersion.legacyHint')"
              />
              <ElAlert
                v-else-if="isPending && !canApprove"
                class="mt-3"
                type="info"
                :closable="false"
                show-icon
                :title="
                  t('module_perf.contractApproval.notAssignee', { node: nodeLabel(statusNode) })
                "
              />
            </div>
          </ElScrollbar>
        </FaCard>
      </ElCol>
    </ElRow>

    <PerfContractReviewDialog
      v-model="reviewPanel.visible"
      :review="reviewPanel.review"
      :loading="reviewPanel.loading"
      :allow-proceed="false"
    />
  </div>
</template>

<script setup lang="ts">
import FaSummaryBar from "@/components/actions/fa-summary-bar/index.vue";
import type { CardTone } from "@/components/cards/card.types";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
defineOptions({
  name: "ModulePerfContractApproval",
  inheritAttrs: false,
});

import { ArrowRight, Check, Delete } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { formatToDateTime } from "@utils";
import { useAuth } from "@/hooks/core/useAuth";
import { useUserStore } from "@stores";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type PerfContractDetail,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractTargetAdjustment,
  type PerfContractTargetItem,
  type PerfContractTargetOpinion,
  type PerfContractApprovalTargetEdit,
} from "@/api/module_perf/contract";
import type { ColumnOption } from "@/types/component";
import FaTable from "@/components/tables/fa-table/index.vue";
import PerfEditableCell from "@/views/module_perf/components/editable-cell.vue";
import PerfContractApprovalRecords from "../components/contract-approval-records.vue";
import PerfContractAiBrief from "../components/contract-ai-brief.vue";
import PerfContractReviewDialog from "../components/contract-review-dialog.vue";
import PerfContractAiAPI, { type ContractAiReview } from "@/api/module_perf/contract-ai";
import {
  APPROVAL_NODE_LABEL_KEYS,
  CONTRACT_STATUS_META,
  CONTRACT_STATUS_NODE,
  CONTRACT_TARGET_GROUPS,
  OPINION_COLUMNS,
  normalizeContractTargetType,
  periodSelectOptions,
  resolveApiError,
} from "../components/contract-meta";

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();
const props = defineProps<{ taskId?: number; taskContractId?: number }>();
const emit = defineEmits<{ taskComplete: [] }>();

/** 「全部审核单」：进入过审批的合约（排除草稿） */
const REVIEWED_STATUSES =
  "pending_review,pending_emt,pending_coo,pending_ceo,ceo_approved,rejected";

type ApprovalTab = "todo" | "ready_coo" | "all" | "rejected";

const STEPS = [
  { key: "submit", labelKey: "module_perf.contractApproval.stepper.submit" },
  { key: "emt", labelKey: "module_perf.contractApproval.stepper.emt" },
  { key: "ops", labelKey: "module_perf.contractApproval.stepper.ops" },
  { key: "ready", labelKey: "module_perf.contractApproval.stepper.ready" },
  { key: "coo", labelKey: "module_perf.contractApproval.stepper.coo" },
] as const;

interface StatCard {
  key: string;
  labelKey: string;
  hintKey: string;
  value: number;
  tone: CardTone;
  tab: ApprovalTab;
  status?: ContractApprovalStatus;
  disabled?: boolean;
}

interface TabItem {
  key: ApprovalTab;
  labelKey: string;
  count: number;
  disabled?: boolean;
}

interface ApprovalSearchForm {
  period_id?: number;
  approval_status?: ContractApprovalStatus;
  keyword?: string;
}

const periods = ref<PerfContractPeriodOption[]>([]);
const activeTab = ref<ApprovalTab>("todo");
const searchForm = ref<ApprovalSearchForm>({});
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period_id", label: t("module_perf.contractApproval.filterPeriod") },
  { key: "keyword", label: t("module_perf.contractApproval.filterKeywordLabel") },
]);
const contracts = ref<PerfContractItem[]>([]);
const total = ref(0);
const pageNo = ref(1);
const pageSize = ref(10);
const listLoading = ref(false);
const listError = ref(false);
const activeId = ref<number>();
const detail = ref<PerfContractDetail | null>(null);
const detailLoading = ref(false);
const comment = ref("");
const acting = ref<"approve" | "reject" | "">("");
const stats = reactive({ todo: 0, emt: 0, ops: 0, ready: 0, coo: 0, all: 0, rejected: 0 });
const selectedIds = ref<number[]>([]);
const batchSubmitting = ref(false);
const reviewPanel = reactive<{
  visible: boolean;
  loading: boolean;
  review: ContractAiReview | null;
}>({
  visible: false,
  loading: false,
  review: null,
});
const adjustments = reactive<Record<number, { weight_delta: string; cap_score_delta: string }>>({});
const opinions = reactive<Record<number, Record<OpinionField, string>>>({});
const editRows = ref<EditTargetRow[]>([]);

type OpinionField = "review_opinion" | "emt_opinion" | "coo_opinion" | "ceo_opinion";
type EditableTargetField =
  | "measure_dimension"
  | "attribute"
  | "annual_target"
  | "weight"
  | "data_source_dept";

interface EditTargetRow extends PerfContractTargetItem {
  row_key: string;
  _deleted: boolean;
  _old: PerfContractTargetItem;
}

const periodOptions = computed(() => periodSelectOptions(periods.value));
const sourceDeptOptions = ref<string[]>([]);
const ATTRIBUTE_OPTIONS = [
  { label: "权重指标", value: "权重指标" },
  { label: "底限型指标", value: "底限型指标" },
  { label: "红黑榜指标", value: "红黑榜" },
];
const targets = computed(() => detail.value?.targets ?? []);
const records = computed(() => detail.value?.approval_records ?? []);
const isPending = computed(() =>
  Boolean(CONTRACT_STATUS_NODE[detail.value?.approval_status ?? ""])
);
const statusNode = computed(() => CONTRACT_STATUS_NODE[detail.value?.approval_status ?? ""] ?? "");
const canApprove = computed(
  () =>
    Boolean(detail.value?.can_approve) &&
    Boolean(props.taskId || hasAuth("module_perf:contract:approve"))
);
const canUseCooBuffer = computed(() => {
  const roles = (userStore.info?.roles ?? []).map((role: { code?: string }) => role.code ?? "");
  return roles.includes("president_office_ops") || Boolean(userStore.basicInfo.admin_privilege);
});
const canEditTargets = computed(() => canApprove.value && isPending.value);
const currentWeightTotal = computed(() => {
  if (!canEditTargets.value) {
    return Number.parseFloat(detail.value?.weight_total ?? "0") || 0;
  }
  return round2(
    editRows.value
      .filter((row) => !row._deleted && attributeOf(row) === "权重指标")
      .reduce((sum, row) => sum + (parseWeight(row.weight) ?? 0), 0)
  );
});
const weightOk = computed(() => Math.abs(currentWeightTotal.value - 100) <= 0.01);
const manualCount = computed(() => targets.value.filter((row) => row.source === "manual").length);
const localDiffs = computed(() => {
  const diffs: Array<{
    target: EditTargetRow;
    field: EditableTargetField;
    oldValue: string;
    newValue: string;
  }> = [];
  for (const row of editRows.value) {
    if (row._deleted) continue;
    for (const field of EDITABLE_TARGET_FIELDS) {
      if (!isTargetChanged(row, field)) continue;
      diffs.push({
        target: row,
        field,
        oldValue: fieldDisplayValue(field, row._old[field]),
        newValue: fieldDisplayValue(field, row[field]),
      });
    }
  }
  return diffs;
});
const modifiedCount = computed(
  () =>
    Object.values(adjustments).filter((item) => item.weight_delta || item.cap_score_delta).length +
    localDiffs.value.length
);

const emptyListText = computed(() => {
  if (activeTab.value === "rejected") return t("module_perf.contractApproval.emptyRejected");
  if (activeTab.value === "ready_coo") return t("module_perf.contractApproval.emptyReady");
  if (activeTab.value === "todo") return t("module_perf.contractApproval.emptyTodo");
  return t("module_perf.contractApproval.emptyList");
});

const statCards = computed<StatCard[]>(() => [
  {
    key: "todo",
    labelKey: "module_perf.contractApproval.stats.todo",
    hintKey: "module_perf.contractApproval.stats.todoHint",
    value: stats.todo,
    tone: "primary",
    tab: "todo",
  },
  {
    key: "emt",
    labelKey: "module_perf.contractApproval.stats.emt",
    hintKey: "module_perf.contractApproval.stats.emtHint",
    value: stats.emt,
    tone: "warning",
    tab: "all",
    status: "pending_emt",
  },
  {
    key: "ops",
    labelKey: "module_perf.contractApproval.stats.ops",
    hintKey: "module_perf.contractApproval.stats.opsHint",
    value: stats.ops,
    tone: "primary",
    tab: "all",
    status: "pending_review",
  },
  {
    key: "ready",
    labelKey: "module_perf.contractApproval.stats.ready",
    hintKey: "module_perf.contractApproval.stats.readyHint",
    value: stats.ready,
    tone: "info",
    tab: "ready_coo",
    disabled: !canUseCooBuffer.value,
  },
  {
    key: "coo",
    labelKey: "module_perf.contractApproval.stats.coo",
    hintKey: "module_perf.contractApproval.stats.cooHint",
    value: stats.coo,
    tone: "success",
    tab: "all",
    status: "pending_coo",
  },
]);

const approvalStats = computed(() =>
  statCards.value.map((card) => ({
    key: card.key,
    label: t(card.labelKey),
    value: card.value,
    description: card.disabled
      ? `${t(card.hintKey)} · ${t("module_perf.contractApproval.stats.pendingBackend")}`
      : t(card.hintKey),
    tone: card.tone,
    disabled: card.disabled,
    active: activeTab.value === card.tab && searchForm.value.approval_status === card.status,
  }))
);

const tabs = computed<TabItem[]>(() => [
  {
    key: "todo",
    labelKey: "module_perf.contractApproval.tabs.todo",
    count: stats.todo,
  },
  {
    key: "ready_coo",
    labelKey: "module_perf.contractApproval.tabs.ready",
    count: stats.ready,
    disabled: !canUseCooBuffer.value,
  },
  {
    key: "all",
    labelKey: "module_perf.contractApproval.tabs.all",
    count: stats.all,
  },
  {
    key: "rejected",
    labelKey: "module_perf.contractApproval.tabs.rejected",
    count: stats.rejected,
  },
]);

const currentStep = computed(() => {
  switch (detail.value?.approval_status) {
    case "pending_emt":
      return 1;
    case "pending_review":
      return 2;
    case "pending_coo":
      return 4;
    case "ceo_approved":
      return STEPS.length;
    default:
      return 0;
  }
});

const lastNodeRecord = computed(() => {
  const list = records.value.filter((record) =>
    ["submit", "resubmit", "approve", "reject"].includes(record.action ?? "")
  );
  return list[list.length - 1] ?? null;
});
const lastAdjustments = computed(() => lastNodeRecord.value?.adjustments ?? []);
const lastTargetDiffs = computed<Record<string, unknown>[]>(
  () => lastNodeRecord.value?.target_diffs ?? []
);

const groupedTargets = computed(() =>
  CONTRACT_TARGET_GROUPS.map((group) => {
    const rows = editRows.value.filter((row) => {
      if (row._deleted) return false;
      const type = normalizeContractTargetType(row.index_type);
      return (
        type === group.type ||
        (group.type === "业务指标" && !CONTRACT_TARGET_GROUPS.some((item) => item.type === type))
      );
    });
    const subtotal = rows
      .filter((row) => attributeOf(row) === "权重指标")
      .reduce((sum, row) => sum + weightOf(row), 0);
    return { ...group, rows, weightSubtotal: round2(subtotal) };
  })
);

const groupColumns = computed<ColumnOption[]>(() => [
  {
    prop: "index_name",
    label: t("module_perf.contractTarget.col.index"),
    minWidth: 190,
    useSlot: true,
  },
  {
    prop: "measure_dimension",
    label: t("module_perf.contractTarget.col.dimension"),
    minWidth: 200,
    useSlot: true,
  },
  {
    prop: "attribute",
    label: t("module_perf.contractTarget.col.attribute"),
    width: 110,
    useSlot: true,
  },
  {
    prop: "annual_target",
    label: t("module_perf.contractTarget.col.target"),
    minWidth: 140,
    useSlot: true,
  },
  {
    prop: "weight",
    label: t("module_perf.contractTarget.col.weight"),
    width: 100,
    useSlot: true,
  },
  {
    prop: "data_source_dept",
    label: t("module_perf.contractTarget.col.dataSource"),
    minWidth: 150,
    useSlot: true,
  },
  {
    prop: "operation",
    label: t("module_perf.contractTarget.col.operation"),
    width: 80,
    useSlot: true,
  },
]);

const adjustedTotal = computed(() => {
  const base = Number.parseFloat(detail.value?.weight_total ?? "0");
  let totalValue = Number.isFinite(base) ? base : 0;
  for (const item of Object.values(adjustments)) {
    const delta = Number.parseFloat(item.weight_delta || "0");
    if (Number.isFinite(delta)) totalValue += delta;
  }
  return Math.round(totalValue * 100) / 100;
});
const adjustedTotalStr = computed(() =>
  Number.isInteger(adjustedTotal.value)
    ? String(adjustedTotal.value)
    : adjustedTotal.value.toFixed(2)
);
const adjustedTotalValid = computed(() => Math.abs(adjustedTotal.value - 100) <= 0.01);

const approveLabel = computed(() => {
  if (detail.value?.approval_status === "pending_review") {
    return t("module_perf.contractApproval.passOps");
  }
  if (detail.value?.approval_status === "pending_coo") {
    return t("module_perf.contractApproval.passCoo");
  }
  return t("module_perf.contractApproval.passEmt");
});
const rejectLabel = computed(() =>
  detail.value?.approval_status === "pending_coo"
    ? t("module_perf.contractApproval.rejectToOps")
    : t("module_perf.contractApproval.rejectToB")
);

const actionColumns = computed<ColumnOption[]>(() => {
  const columns: ColumnOption[] = [
    {
      prop: "index_name",
      label: t("module_perf.contractTarget.col.index"),
      minWidth: 160,
      showOverflowTooltip: true,
    },
    { prop: "weight", label: t("module_perf.contractTarget.col.weight"), width: 90, useSlot: true },
    {
      prop: "cap_score",
      label: t("module_perf.contractTarget.col.capScore"),
      width: 90,
      useSlot: true,
    },
  ];
  if (detail.value?.approval_status === "pending_review") {
    columns.push(
      {
        prop: "weight_delta",
        label: t("module_perf.contractApproval.adjustWeight"),
        width: 110,
        useSlot: true,
      },
      {
        prop: "cap_score_delta",
        label: t("module_perf.contractApproval.adjustCap"),
        width: 110,
        useSlot: true,
      }
    );
  }
  columns.push(
    ...OPINION_COLUMNS.map((opinion) => ({
      prop: opinion.field,
      label: t(opinion.labelKey),
      minWidth: 150,
      useSlot: true,
    }))
  );
  return columns;
});

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

function attributeOf(row: PerfContractTargetItem): string {
  return row.attribute === "底限型指标" || row.attribute === "红黑榜" ? row.attribute : "权重指标";
}

function attributeLabel(row: PerfContractTargetItem): string {
  return t(`module_perf.contractTarget.attribute.${attributeOf(row)}`);
}

const SOURCE_LABEL_KEYS: Record<string, string> = {
  manual: "module_perf.contractTarget.source.manual",
  library: "module_perf.contractTarget.source.library",
  strategy: "module_perf.contractTarget.source.strategy",
  ai: "module_perf.contractTarget.source.ai",
};

function sourceLabelKey(row: PerfContractTargetItem): string {
  return SOURCE_LABEL_KEYS[row.source ?? "manual"] ?? "module_perf.contractTarget.source.manual";
}

function weightOf(row: PerfContractTargetItem): number {
  const value = Number.parseFloat(row.weight ?? "");
  return Number.isFinite(value) ? value : 0;
}

const EDITABLE_TARGET_FIELDS: EditableTargetField[] = [
  "measure_dimension",
  "attribute",
  "annual_target",
  "weight",
  "data_source_dept",
];

function cloneEditRow(target: PerfContractTargetItem): EditTargetRow {
  return {
    ...target,
    row_key: target.uuid || String(target.id ?? ""),
    _deleted: false,
    _old: { ...target },
  };
}

function resetTargetEdits(): void {
  editRows.value = targets.value.map(cloneEditRow);
}

function normalizeAttributeValue(value?: string | null): string {
  if (value === "底限型指标" || value === "红黑榜" || value === "红黑榜指标") {
    return value === "红黑榜指标" ? "红黑榜" : value;
  }
  return "权重指标";
}

function parseWeight(value?: string | null): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function isTargetChanged(row: EditTargetRow, field: EditableTargetField): boolean {
  if (field === "attribute") {
    return normalizeAttributeValue(row.attribute) !== normalizeAttributeValue(row._old.attribute);
  }
  if (field === "weight") {
    return parseWeight(row.weight) !== parseWeight(row._old.weight);
  }
  return String(row[field] ?? "").trim() !== String(row._old[field] ?? "").trim();
}

function fieldDisplayValue(field: EditableTargetField, value: unknown): string {
  if (value === null || value === undefined || value === "") {
    return t("module_perf.myContract.amendOldEmpty");
  }
  if (field === "attribute") {
    return t(`module_perf.contractTarget.attribute.${normalizeAttributeValue(String(value))}`);
  }
  if (field === "weight") return `${value}%`;
  return String(value);
}

const DIFF_FIELD_LABEL_KEYS: Record<string, string> = {
  measure_dimension: "module_perf.contractTarget.col.dimension",
  attribute: "module_perf.contractTarget.col.attribute",
  annual_target: "module_perf.contractTarget.col.target",
  weight: "module_perf.contractTarget.col.weight",
  data_source_dept: "module_perf.contractTarget.col.dataSource",
};

function diffFieldLabel(field?: string): string {
  const key = field ? DIFF_FIELD_LABEL_KEYS[field] : undefined;
  return key ? t(key) : (field ?? "");
}

function targetDiffText(diff: Record<string, unknown>): string {
  const name = String(diff.item_name ?? "");
  if (diff.action === "delete_item") {
    return t("module_perf.contractApproval.diffDeleted", { name });
  }
  return `${name} · ${diffFieldLabel(String(diff.field ?? ""))}`;
}

function handleEditAttribute(row: EditTargetRow): void {
  if (row.attribute !== "权重指标") row.weight = "0";
}

function deleteEditTarget(row: EditTargetRow): void {
  if (row.source === "strategy") {
    ElMessage.error(t("module_perf.contractApproval.strategyNotDeletable"));
    return;
  }
  row._deleted = true;
}

function buildTargetEdits(): PerfContractApprovalTargetEdit[] {
  const edits: PerfContractApprovalTargetEdit[] = [];
  for (const row of editRows.value) {
    if (!row.id || row._deleted) continue;
    const changed = EDITABLE_TARGET_FIELDS.filter((field) => isTargetChanged(row, field));
    if (!changed.length) continue;
    const payload: PerfContractApprovalTargetEdit = { id: row.id };
    for (const field of changed) {
      if (field === "attribute") {
        payload.attribute = normalizeAttributeValue(
          row.attribute
        ) as PerfContractApprovalTargetEdit["attribute"];
      } else if (field === "weight") {
        payload.weight = row.weight ?? null;
      } else if (field === "measure_dimension") {
        payload.measure_dimension = row.measure_dimension ?? null;
      } else if (field === "annual_target") {
        payload.annual_target = row.annual_target ?? null;
      } else if (field === "data_source_dept") {
        payload.data_source_dept = row.data_source_dept ?? null;
      }
    }
    edits.push(payload);
  }
  return edits;
}

function buildTargetDeletes(): number[] {
  return editRows.value.filter((row) => row._deleted && row.id).map((row) => row.id as number);
}

function formatTime(value?: string | null): string {
  return value ? formatToDateTime(value) : "—";
}

function adjustmentText(item: Record<string, unknown>): string {
  const parts: string[] = [];
  if (item.weight_delta) {
    parts.push(t("module_perf.contractApproval.diffWeight", { value: String(item.weight_delta) }));
  }
  if (item.cap_score_delta) {
    parts.push(t("module_perf.contractApproval.diffCap", { value: String(item.cap_score_delta) }));
  }
  return parts.join("，") || "—";
}

function statusMeta(status?: string) {
  return CONTRACT_STATUS_META[(status as keyof typeof CONTRACT_STATUS_META) ?? "draft"];
}

function nodeLabel(node?: string): string {
  const key = node ? APPROVAL_NODE_LABEL_KEYS[node] : undefined;
  return key ? t(key) : (node ?? "—");
}

function stepClass(index: number): string {
  if (index < currentStep.value) return "bg-(--el-color-success) text-white";
  if (index === currentStep.value) return "bg-(--el-color-primary) text-white";
  return "bg-(--el-fill-color) text-(--el-text-color-secondary)";
}

function adjustmentOf(row: { id?: number }): { weight_delta: string; cap_score_delta: string } {
  const key = row.id ?? 0;
  if (!adjustments[key]) adjustments[key] = { weight_delta: "", cap_score_delta: "" };
  return adjustments[key];
}

function resetAdjustments(): void {
  for (const key of Object.keys(adjustments)) delete adjustments[Number(key)];
  for (const target of targets.value) {
    if (!target.id) continue;
    adjustments[target.id] = { weight_delta: "", cap_score_delta: "" };
  }
}

function opinionOf(row: { id?: number }): Record<OpinionField, string> {
  const key = row.id ?? 0;
  if (!opinions[key]) {
    opinions[key] = { review_opinion: "", emt_opinion: "", coo_opinion: "", ceo_opinion: "" };
  }
  return opinions[key];
}

function resetOpinions(): void {
  for (const key of Object.keys(opinions)) delete opinions[Number(key)];
}

/** 简报只生成审核意见草稿；审批人可编辑，最终仍由原审批按钮提交。 */
function applyBriefOpinion(text: string): void {
  const draft = text.trim();
  if (!draft) return;
  comment.value = comment.value.trim() ? `${comment.value.trim()}\n${draft}` : draft;
  ElMessage.success(t("module_perf.contractAi.opinionFilled"));
}

/** 审批查看确定性 RulePack 结果；只读，不提供提交动作。 */
async function openContractReview(): Promise<void> {
  const contractId = detail.value?.id;
  if (!contractId) return;
  reviewPanel.visible = true;
  reviewPanel.loading = true;
  reviewPanel.review = null;
  try {
    const res = await PerfContractAiAPI.review({ contract_id: contractId });
    reviewPanel.review = res.data.data;
  } catch {
    ElMessage.warning(t("module_perf.contractAi.reviewFailed"));
  } finally {
    reviewPanel.loading = false;
  }
}

async function loadOptions(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
    sourceDeptOptions.value = res.data.data?.source_depts ?? [];
  } catch {
    periods.value = [];
    sourceDeptOptions.value = [];
  }
}

function listQuery() {
  return {
    period_id: searchForm.value.period_id,
    keyword: searchForm.value.keyword?.trim() || undefined,
  };
}

/** 顶部统计：后端一次聚合查询返回各状态数量，与各列表接口同口径 */
async function loadStats(): Promise<void> {
  try {
    const res = await PerfContractAPI.approvalStats(listQuery());
    const data = res.data.data;
    stats.todo = data?.todo ?? 0;
    stats.emt = data?.pending_emt ?? 0;
    stats.ops = data?.pending_review ?? 0;
    stats.coo = data?.pending_coo ?? 0;
    stats.all = data?.reviewed ?? 0;
    stats.rejected = data?.rejected ?? 0;
    stats.ready = data?.coo_buffer ?? 0;
  } catch {
    // 统计失败不阻塞列表，保留上一次数值
  }
}

async function loadList(keepSelection = false): Promise<void> {
  listLoading.value = true;
  listError.value = false;
  try {
    const base = {
      ...listQuery(),
      page_no: pageNo.value,
      page_size: pageSize.value,
    };
    const res =
      activeTab.value === "todo"
        ? await PerfContractAPI.pendingApproval({ ...base, todo: true })
        : activeTab.value === "ready_coo"
          ? await PerfContractAPI.cooBuffer(base)
          : activeTab.value === "rejected"
            ? await PerfContractAPI.listContract({ ...base, approval_status: "rejected" })
            : await PerfContractAPI.listContract({
                ...base,
                approval_status: searchForm.value.approval_status || REVIEWED_STATUSES,
              });
    contracts.value = res.data.data?.items ?? [];
    total.value = res.data.data?.total ?? 0;
    const stillThere = contracts.value.some((row) => row.id === activeId.value);
    if (!keepSelection || !stillThere) {
      const first = contracts.value[0];
      if (first) await selectContract(first);
      else {
        activeId.value = undefined;
        detail.value = null;
      }
    }
  } catch {
    listError.value = true;
    contracts.value = [];
    total.value = 0;
  } finally {
    listLoading.value = false;
  }
}

async function selectContract(row: PerfContractItem): Promise<void> {
  if (!row.id) return;
  activeId.value = row.id;
  detailLoading.value = true;
  comment.value = "";
  try {
    const res = await PerfContractAPI.detailContract(
      row.id,
      props.taskId ? { id: props.taskId } : undefined
    );
    detail.value = res.data.data ?? null;
    resetAdjustments();
    resetOpinions();
    resetTargetEdits();
  } catch {
    detail.value = null;
  } finally {
    detailLoading.value = false;
  }
}

function buildAdjustments(): PerfContractTargetAdjustment[] {
  const result: PerfContractTargetAdjustment[] = [];
  for (const target of targets.value) {
    if (!target.id) continue;
    const item = adjustments[target.id];
    if (!item) continue;
    const hasDelta =
      (item.weight_delta ?? "").trim() !== "" || (item.cap_score_delta ?? "").trim() !== "";
    if (!hasDelta) continue;
    result.push({
      target_id: target.id,
      weight_delta: item.weight_delta.trim() || undefined,
      cap_score_delta: item.cap_score_delta.trim() || undefined,
    });
  }
  return result;
}

/** 只提交当前节点这一列的意见；空输入不提交（避免清空历史意见） */
function buildOpinions(): PerfContractTargetOpinion[] {
  const column = OPINION_COLUMNS.find((item) => item.node === statusNode.value);
  if (!column) return [];
  const result: PerfContractTargetOpinion[] = [];
  for (const target of targets.value) {
    if (!target.id) continue;
    const text = (opinionOf(target)[column.field] ?? "").trim();
    if (!text) continue;
    const item: PerfContractTargetOpinion = { target_id: target.id };
    item[column.field] = text;
    result.push(item);
  }
  return result;
}

async function handleApprove(): Promise<void> {
  if (!detail.value?.id || !isPending.value || !detail.value.can_approve) return;
  if (detail.value.approval_status === "pending_review" && !adjustedTotalValid.value) {
    ElMessage.error(t("module_perf.contractApproval.adjustInvalid"));
    return;
  }
  if (!weightOk.value) {
    ElMessage.error(
      t("module_perf.contractApproval.weightMust100", { total: String(currentWeightTotal.value) })
    );
    return;
  }
  try {
    await ElMessageBox.confirm(
      t("module_perf.contractApproval.approveConfirm", { node: nodeLabel(statusNode.value) }),
      t("module_perf.contractApproval.approve"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.contractTarget.confirm"),
        cancelButtonText: t("module_perf.contractTarget.cancel"),
      }
    );
  } catch {
    return;
  }
  acting.value = "approve";
  try {
    const targetEdits = buildTargetEdits();
    const targetDeletes = buildTargetDeletes();
    const res = await PerfContractAPI.approveContract(
      {
        contract_id: detail.value.id,
        comment: comment.value.trim() || undefined,
        adjustments:
          detail.value.approval_status === "pending_review" ? buildAdjustments() : undefined,
        opinions: buildOpinions(),
        target_edits: targetEdits.length ? targetEdits : undefined,
        target_deletes: targetDeletes.length ? targetDeletes : undefined,
      },
      props.taskId
    );
    detail.value = res.data.data;
    resetTargetEdits();
    ElMessage.success(t("module_perf.contractApproval.approveSuccess"));
    if (props.taskId) {
      emit("taskComplete");
      return;
    }
    await Promise.all([loadList(true), loadStats()]);
    if (detail.value) {
      resetAdjustments();
      resetOpinions();
    }
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    acting.value = "";
  }
}

async function handleReject(): Promise<void> {
  if (!detail.value?.id || !isPending.value || !detail.value.can_approve) return;
  if (!comment.value.trim()) {
    ElMessage.error(t("module_perf.contractApproval.rejectCommentRequired"));
    return;
  }
  acting.value = "reject";
  try {
    const res = await PerfContractAPI.rejectContract(
      {
        contract_id: detail.value.id,
        comment: comment.value.trim(),
      },
      props.taskId
    );
    detail.value = res.data.data;
    resetTargetEdits();
    ElMessage.success(t("module_perf.contractApproval.rejectSuccess"));
    if (props.taskId) {
      emit("taskComplete");
      return;
    }
    await Promise.all([loadList(true), loadStats()]);
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    acting.value = "";
  }
}

function toggleSelection(id: number): void {
  const index = selectedIds.value.indexOf(id);
  if (index >= 0) selectedIds.value.splice(index, 1);
  else selectedIds.value.push(id);
}

async function handleBatchSubmit(): Promise<void> {
  if (!selectedIds.value.length || batchSubmitting.value) return;
  batchSubmitting.value = true;
  try {
    const res = await PerfContractAPI.batchSubmitCoo({ contract_ids: [...selectedIds.value] });
    const result = res.data.data;
    if (result?.failed?.length) {
      ElMessage.warning(
        t("module_perf.contractApproval.batch.partial", {
          ok: result.submitted.length,
          failed: result.failed.length,
        })
      );
    } else {
      ElMessage.success(
        t("module_perf.contractApproval.batch.success", { count: result?.submitted.length ?? 0 })
      );
    }
    selectedIds.value = [];
    await Promise.all([loadList(true), loadStats()]);
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    batchSubmitting.value = false;
  }
}

function handleTabClick(tab: { key: ApprovalTab; disabled?: boolean }): void {
  if (tab.disabled) return;
  activeTab.value = tab.key;
  searchForm.value.approval_status = undefined;
  selectedIds.value = [];
  pageNo.value = 1;
  void Promise.all([loadList(), loadStats()]);
}

function handleStatClick(key: string): void {
  const card = statCards.value.find((item) => item.key === key);
  if (!card || card.disabled) return;
  activeTab.value = card.tab;
  searchForm.value.approval_status = card.status;
  selectedIds.value = [];
  pageNo.value = 1;
  void Promise.all([loadList(), loadStats()]);
}

function handleFilter(): void {
  pageNo.value = 1;
  void Promise.all([loadList(), loadStats()]);
}

onMounted(async () => {
  if (props.taskContractId && props.taskId) {
    await selectContract({ id: props.taskContractId });
    return;
  }
  await loadOptions();
  await Promise.all([loadList(), loadStats()]);
});
</script>

<style scoped>
/* Tab 按钮在深浅主题都要有明确边界：未选中用浅填充底 + 主文本色，避免深色下与卡片底色融在一起；
   选中态固定白字，不依赖 EP 的 --el-color-white（深色主题下可能被换色）。 */
.approval-tabs :deep(.el-button--default) {
  --el-button-bg-color: var(--el-fill-color-light);
  --el-button-border-color: var(--el-border-color);
  --el-button-text-color: var(--el-text-color-primary);
}

.approval-tabs :deep(.el-button--primary) {
  --el-button-text-color: #fff;
}

.approval-panes {
  min-height: var(--fa-list-min-height);
}

.approval-panes .fa-table-card {
  margin-top: 0;
}

@media (width < 1200px) {
  .approval-panes {
    flex: none;
    row-gap: var(--fa-card-gap);
  }

  .approval-panes > .el-col:not(:only-child) {
    height: max(var(--fa-list-min-height), 45vh);
  }
}
</style>
