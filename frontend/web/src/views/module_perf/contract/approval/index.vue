<!--
  合约审核（P5.3 · 1217 空间优化版）：左侧可收缩待审列表 + 右侧全宽详情工作台。

  - 顶部紧凑 Tab 与筛选条、5 态紧凑统计条（支持点击联动 Tab）；
  - 左侧列表可在 280px 与 42px 竖条间一键收缩/展开，运营缓冲池支持全选与批量提交 COO；
  - 右侧紧凑头部 + 5 步审批进度条；上一节点变更摘要与智约质量初审整合为可折叠摘要条；
  - 四类指标分组在线审核主表（10 列）：当前节点审批人可在线改非锁定字段、写逐条意见、删除非战略指标；
    总裁办运营初审节点可新增指标库指标/非库指标，并编辑赋分上限与超额赋分值；
  - 底部吸底决策栏：实时权重合计校验 + 本节点修改计数 + 审批意见 + 驳回/通过。
-->
<template>
  <div class="contract-approval">
    <!-- 顶部紧凑 Tab 与筛选条 -->
    <div v-if="!taskId" class="top-bar">
      <div class="tabs">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          class="tab-btn"
          :class="{ active: activeTab === tab.key }"
          @click="handleTabClick(tab.key)"
        >
          <span>{{ t(tab.labelKey) }}</span>
          <span class="tab-cnt">{{ tab.count }}</span>
        </button>
      </div>
      <div class="search-group">
        <select v-model="periodValue" :aria-label="t('module_perf.contractApproval.filterPeriod')">
          <option value="">{{ t("module_perf.contractApproval.page.periodAll") }}</option>
          <option v-for="item in periodOptions" :key="item.value" :value="String(item.value)">
            {{ item.label }}
          </option>
        </select>
        <input
          v-model.trim="searchForm.keyword"
          type="text"
          :placeholder="`${t('module_perf.contractApproval.filterKeyword')}...`"
          @input="handleKeywordInput"
          @keyup.enter="handleFilter"
        />
        <button type="button" class="btn btn-primary" :disabled="listLoading" @click="handleFilter">
          {{ t("module_perf.contractApproval.tabs.search") }}
        </button>
      </div>
    </div>

    <!-- 5 态紧凑统计条 -->
    <div v-if="!taskId" class="stats-strip">
      <div
        v-for="card in approvalStats"
        :key="card.key"
        class="stat-mini"
        :class="{ active: card.active }"
        @click="handleStatClick(card.key)"
      >
        <div class="s-left">
          <div class="s-lbl">{{ t(card.labelKey) }}</div>
          <div class="s-sub">{{ t(card.hintKey) }}</div>
        </div>
        <div class="s-num" :style="{ color: card.color }">{{ card.value }}</div>
      </div>
    </div>

    <!-- 左右分栏工作台 -->
    <div class="workspace">
      <!-- 左侧待审批合同列表（可收缩为 42px 竖条） -->
      <aside v-if="!taskId" class="left-pane" :class="{ collapsed: leftCollapsed }">
        <template v-if="!leftCollapsed">
          <div class="left-header">
            <strong class="left-title">{{ t("module_perf.contractApproval.listTitle") }}</strong>
            <div class="left-header__right">
              <span class="left-count">{{
                t("module_perf.contractApproval.page.total", { count: contracts.length })
              }}</span>
              <button
                type="button"
                class="collapse-icon-btn"
                :title="t('module_perf.contractApproval.page.collapseList')"
                @click="leftCollapsed = true"
              >
                « {{ t("module_perf.contractApproval.page.collapse") }}
              </button>
            </div>
          </div>

          <div
            v-if="activeTab === 'ready_coo' && canUseCooBuffer && contracts.length"
            class="left-batch-bar"
          >
            <label class="left-check-all">
              <input type="checkbox" :checked="allSelected" @change="onCheckAllChange" />
              {{ t("module_perf.contractApproval.page.selectAll") }}
            </label>
            <button
              type="button"
              class="btn btn-primary btn-sm"
              :disabled="cooSubmitting"
              @click="submitToCoo('batch')"
            >
              {{
                t("module_perf.contractApproval.page.batchSubmit", { count: selectedIds.length })
              }}
            </button>
          </div>

          <div class="left-list">
            <div v-if="listError" class="left-state">
              <p>{{ t("module_perf.pageState.errorTitle") }}</p>
              <button type="button" class="btn btn-sm" @click="loadList()">
                {{ t("module_perf.pageState.retry") }}
              </button>
            </div>
            <div v-else-if="listLoading && !contracts.length" class="left-state">
              {{ t("common.loading") }}
            </div>
            <div v-else-if="!contracts.length" class="left-state">{{ emptyListText }}</div>
            <template v-else>
              <div
                v-for="row in contracts"
                :key="row.id"
                class="contract-item"
                :class="{ active: row.id === activeId }"
                @click="selectContract(row)"
              >
                <div class="ci-top">
                  <div class="ci-dept">
                    <input
                      v-if="activeTab === 'ready_coo'"
                      type="checkbox"
                      :checked="row.id ? selectedIds.includes(row.id) : false"
                      @click.stop
                      @change="onRowCheckChange(row, $event)"
                    />
                    <span>{{ row.dept_name || "—" }}</span>
                  </div>
                  <span class="tag" :class="statusMeta(row).tagClass">
                    {{ t(statusMeta(row).labelKey) }}
                  </span>
                </div>
                <div class="ci-meta">
                  {{ t("module_perf.contractApproval.detailPartyB") }}：{{
                    row.party_b_name || "—"
                  }}
                  ｜ {{ t("module_perf.contractApproval.detailEmt") }}：{{ row.emt_name || "—" }}
                </div>
                <div
                  v-if="row.current_node === 'coo_submit' && row.reject_reason"
                  class="ci-meta text-danger"
                >
                  {{ t("module_perf.contractApproval.cooReturned") }}
                </div>
                <div class="ci-foot">
                  <span
                    class="ci-weight"
                    :class="weightTotalOk(row.weight_total) ? 'is-ok' : 'is-bad'"
                  >
                    {{ t("module_perf.contractApproval.detailWeight") }}
                    {{ formatWeightText(row.weight_total) }}% ·
                    {{
                      t("module_perf.contractApproval.page.countShort", {
                        count: row.target_count ?? 0,
                      })
                    }}
                  </span>
                  <span>{{ shortTime(row.submitted_time) }}</span>
                </div>
              </div>
            </template>
          </div>
        </template>
        <div
          v-else
          class="left-collapsed-strip"
          :title="t('module_perf.contractApproval.page.expandList')"
          @click="leftCollapsed = false"
        >
          <span class="left-collapsed__icon">»</span>
          <span class="vertical-text">
            {{ t("module_perf.contractApproval.listTitle") }} ({{ contracts.length }})
          </span>
        </div>
      </aside>

      <!-- 右侧全宽合约详情与在线审核主舞台 -->
      <main class="right-pane">
        <div v-if="!detail && !detailLoading" class="right-empty">
          {{ t("module_perf.contractApproval.emptyDetail") }}
        </div>
        <template v-else-if="detail">
          <div class="detail-header">
            <div class="dh-row1">
              <div class="dh-title">
                <span>
                  {{ detail.dept_name }} · {{ detail.period_code || "—" }}
                  {{ t("module_perf.contractApproval.detailTitle") }}
                </span>
                <span class="tag" :class="detailStatus.tagClass">
                  {{ t(detailStatus.labelKey) }}
                </span>
              </div>
              <div class="dh-actions">
                <button
                  v-if="!taskId"
                  type="button"
                  class="btn btn-sm"
                  @click="leftCollapsed = !leftCollapsed"
                >
                  {{
                    leftCollapsed
                      ? `» ${t("module_perf.contractApproval.page.expandList")}`
                      : `« ${t("module_perf.contractApproval.page.collapseList")}`
                  }}
                </button>
                <button type="button" class="btn btn-sm" @click="ruleModalVisible = true">
                  {{ t("module_perf.contractAi.viewReview") }}
                </button>
              </div>
            </div>
            <div class="dh-row2">
              <span>
                {{ t("module_perf.contractApproval.detailPartyB") }}：<strong>{{
                  detail.party_b_name || "—"
                }}</strong>
              </span>
              <span>
                {{ t("module_perf.contractApproval.detailEmt") }}：<strong>{{
                  detail.emt_name || "—"
                }}</strong>
              </span>
              <span>
                {{ t("module_perf.contractApproval.detailSubmittedAt") }}：{{
                  fullTime(detail.submitted_time)
                }}
              </span>
              <span v-if="canEditTargets" class="dh-tip">
                {{ t("module_perf.contractApproval.editableHint") }}
              </span>
              <span v-else-if="detailStatusKind === 'ready_coo'" class="dh-muted">
                {{ t("module_perf.contractApproval.bufferHint") }}
              </span>
              <span v-else class="dh-muted">
                {{ t("module_perf.contractApproval.readonlyHint") }}
              </span>
            </div>
            <el-alert
              v-if="detailStatusKind === 'ready_coo' && detail.reject_reason"
              class="mt-2"
              type="warning"
              show-icon
              :closable="false"
              :title="t('module_perf.contractApproval.cooReturned')"
              :description="detail.reject_reason"
            />
            <div class="stepper">
              <template v-for="(step, index) in STEPS" :key="step.key">
                <span
                  class="step-item"
                  :class="{
                    done: currentStep > index + 1,
                    current: currentStep === index + 1,
                  }"
                >
                  <span class="step-dot">{{ currentStep > index + 1 ? "✓" : index + 1 }}</span>
                  {{ t(step.labelKey) }}
                </span>
                <span v-if="index < STEPS.length - 1" class="step-sep">›</span>
              </template>
            </div>
          </div>

          <div class="detail-body">
            <!-- 可折叠紧凑辅助信息摘要条 -->
            <div class="assist-bar">
              <div class="assist-summary" @click="assistExpanded = !assistExpanded">
                <div class="assist-pills">
                  <span class="assist-item">
                    <strong>{{ t("module_perf.contractApproval.assist.prevChange") }}</strong>
                    <span>{{
                      prevDiffCount
                        ? t("module_perf.contractApproval.assist.prevHas", {
                            count: prevDiffCount,
                          })
                        : t("module_perf.contractApproval.assist.prevNone")
                    }}</span>
                  </span>
                  <span class="assist-sep">|</span>
                  <span class="assist-item">
                    <strong>{{ t("module_perf.contractApproval.assist.precheck") }}</strong>
                    <span class="tag" :class="weightOk ? 'tag-green' : 'tag-red'">
                      {{
                        weightOk
                          ? t("module_perf.contractApproval.aiWeightOk")
                          : t("module_perf.contractApproval.aiWeightBad")
                      }}
                    </span>
                    <span v-if="nonLibCount" class="assist-warn">
                      {{
                        t("module_perf.contractApproval.assist.manualCount", {
                          count: nonLibCount,
                        })
                      }}
                    </span>
                    <span v-else class="assist-ok">
                      {{ t("module_perf.contractApproval.assist.libraryOnly") }}
                    </span>
                  </span>
                </div>
                <span class="toggle-link">
                  {{
                    assistExpanded
                      ? t("module_perf.contractApproval.assist.collapse")
                      : t("module_perf.contractApproval.assist.expand")
                  }}
                </span>
              </div>
              <div class="assist-detail" :class="{ open: assistExpanded }">
                <div class="assist-box">
                  <div class="assist-box-head">
                    <span>{{ t("module_perf.contractApproval.diffTitle") }}</span>
                    <span class="assist-box-time">{{
                      fullTime(lastNodeRecord?.operated_time ?? detail.submitted_time)
                    }}</span>
                  </div>
                  <template v-if="lastNodeRecord">
                    <div class="assist-summary-text">
                      <template v-if="lastNodeRecord.operator_name">
                        <b>{{ lastNodeRecord.operator_name }}</b> ·
                      </template>
                      <b>{{ nodeLabel(lastNodeRecord.node) }}</b>
                      <template v-if="lastNodeRecord.comment">
                        ：{{ lastNodeRecord.comment }}
                      </template>
                    </div>
                    <div
                      v-for="(item, index) in lastAdjustments"
                      :key="`adj-${index}`"
                      class="diff-line"
                    >
                      {{ adjustmentText(item) }}
                    </div>
                    <div
                      v-for="(diff, index) in lastTargetDiffs"
                      :key="`diff-${index}`"
                      class="diff-line"
                    >
                      <template v-if="diff.action === 'add_item'">
                        {{ targetDiffAddText(diff) }}
                      </template>
                      <template v-else-if="diff.action === 'delete_item'">
                        {{ targetDiffDeleteText(diff) }}
                      </template>
                      <template v-else>
                        「{{ diff.item_name }}」{{ diffFieldLabel(String(diff.field ?? "")) }}：{{
                          diff.old ?? "—"
                        }}
                        → {{ diff.new ?? "—" }}
                      </template>
                    </div>
                    <div
                      v-if="!lastAdjustments.length && !lastTargetDiffs.length"
                      class="assist-muted"
                    >
                      {{ t("module_perf.contractApproval.diffEmpty") }}
                    </div>
                  </template>
                  <div v-else class="assist-muted">
                    {{ t("module_perf.contractApproval.diffNoRecord") }}
                  </div>
                </div>
                <div class="assist-box">
                  <PerfContractAiBrief compact :contract-id="detail.id" :checks="assistChecks" />
                </div>
              </div>
            </div>

            <!-- 四类指标分组在线审核主表 -->
            <div class="indicators-stage">
              <div
                v-if="canAddTargets || (canApprove && !canAddTargets)"
                class="indicators-toolbar"
              >
                <template v-if="canAddTargets">
                  <button
                    type="button"
                    class="btn btn-primary btn-sm"
                    @click="manualVisible = true"
                  >
                    {{ t("module_perf.contractApproval.addManual") }}
                  </button>
                  <button type="button" class="btn btn-sm" @click="libraryVisible = true">
                    {{ t("module_perf.contractApproval.addLibrary") }}
                  </button>
                </template>
                <span v-else class="indicators-hint">
                  {{ t("module_perf.contractApproval.noAddHint") }}
                </span>
              </div>
              <div v-for="group in groupedTargets" :key="group.key" class="group-card">
                <div class="group-header">
                  <div class="group-title">
                    <span class="tag" :class="groupStyle(group.key).tagClass">
                      {{ t(group.labelKey) }}
                    </span>
                    <span>{{
                      t("module_perf.contractTarget.group.itemCount", { count: group.rows.length })
                    }}</span>
                    <span class="group-hint">{{ t(groupStyle(group.key).hintKey) }}</span>
                  </div>
                  <div class="group-weight">
                    {{ t("module_perf.contractTarget.group.weightSubtotal") }}：{{
                      formatNumber(group.weightSubtotal)
                    }}%
                  </div>
                </div>
                <div class="table-wrap">
                  <FaTable
                    v-if="group.rows.length"
                    class="approval-group-table"
                    :data="group.rows"
                    :columns="groupColumns"
                    row-key="row_key"
                    size="small"
                    :show-table-header="true"
                    :row-class-name="groupRowClass"
                    disable-row-drag
                  >
                    <template #index_name="{ row }">
                      <div class="locked-text">
                        {{ row.index_name || "—" }}
                        <span v-if="group.key === 'strategy'" class="lock-badge">
                          {{ t("module_perf.contractApproval.row.nameLocked") }}
                        </span>
                      </div>
                      <div v-if="isRowEdited(row)" class="edited-badge">
                        {{
                          row._new
                            ? t("module_perf.contractApproval.row.added")
                            : t("module_perf.contractApproval.row.edited")
                        }}
                      </div>
                      <div v-if="rowNote(row)" class="item-note">
                        {{ t("module_perf.contractApproval.row.notePrefix") }}{{ rowNote(row) }}
                      </div>
                    </template>
                    <template #measure_dimension="{ row }">
                      <textarea
                        v-if="canEditTargets"
                        class="inline-textarea"
                        :value="row.measure_dimension ?? ''"
                        @input="onFieldInput(row, 'measure_dimension', $event)"
                      ></textarea>
                      <div v-else class="cell-plain">{{ row.measure_dimension || "—" }}</div>
                    </template>
                    <template #source="{ row }">
                      <span class="tag" :class="sourceMeta(row).tagClass">
                        {{ t(sourceMeta(row).labelKey) }}
                      </span>
                    </template>
                    <template #attribute="{ row }">
                      <select
                        v-if="canEditTargets"
                        class="inline-select"
                        :value="attributeOf(row)"
                        @change="onAttributeChange(row, $event)"
                      >
                        <option
                          v-for="option in ATTRIBUTE_OPTIONS"
                          :key="option.value"
                          :value="option.value"
                        >
                          {{ attributeLabel(option.value) }}
                        </option>
                      </select>
                      <span v-else>{{ attributeLabel(attributeOf(row)) }}</span>
                    </template>
                    <template #annual_target="{ row }">
                      <input
                        v-if="canEditTargets"
                        class="inline-input"
                        :value="row.annual_target ?? ''"
                        @input="onFieldInput(row, 'annual_target', $event)"
                      />
                      <strong v-else class="cell-strong">{{ row.annual_target || "—" }}</strong>
                    </template>
                    <template #weight="{ row }">
                      <input
                        v-if="canEditTargets"
                        type="number"
                        min="0"
                        max="100"
                        class="inline-input weight-input"
                        :value="row.weight ?? ''"
                        @input="onWeightInput(row, $event)"
                      />
                      <strong v-else>{{ formatNumber(weightOf(row)) }}%</strong>
                    </template>
                    <template #cap_score="{ row }">
                      <input
                        v-if="canEditOpsFields"
                        type="number"
                        min="0"
                        max="150"
                        step="0.01"
                        class="inline-input weight-input"
                        :value="row.cap_score ?? ''"
                        @input="onCapScoreInput(row, $event)"
                      />
                      <strong v-else>{{ capScoreText(row) }}</strong>
                    </template>
                    <template #excess_score="{ row }">
                      <input
                        v-if="canEditOpsFields && weightOf(row) > 0"
                        type="number"
                        step="0.01"
                        class="inline-input weight-input"
                        :value="excessScoreInput(row)"
                        @input="onExcessScoreInput(row, $event)"
                      />
                      <strong v-else>{{ excessScoreText(row) }}</strong>
                    </template>
                    <template #data_source_dept="{ row }">
                      <input
                        v-if="canEditTargets"
                        class="inline-input"
                        :value="row.data_source_dept ?? ''"
                        @input="onFieldInput(row, 'data_source_dept', $event)"
                      />
                      <span v-else>{{ row.data_source_dept || "—" }}</span>
                    </template>
                    <template #operation="{ row }">
                      <template v-if="canEditTargets">
                        <button
                          v-if="row.id"
                          type="button"
                          class="btn-link"
                          @click="openItemNote(row)"
                        >
                          {{ t("module_perf.contractApproval.row.opinion") }}
                        </button>
                        <template v-if="row.source !== 'strategy'">
                          <button
                            type="button"
                            class="btn-link danger"
                            @click="deleteEditTarget(row)"
                          >
                            {{ t("module_perf.contractApproval.row.delete") }}
                          </button>
                        </template>
                        <span v-else class="op-muted">
                          {{ t("module_perf.contractApproval.row.notDeletable") }}
                        </span>
                      </template>
                      <span v-else class="op-muted">
                        {{ t("module_perf.contractApproval.row.readonly") }}
                      </span>
                    </template>
                  </FaTable>
                  <div v-else class="group-empty">
                    {{ t("module_perf.contractTarget.group.empty") }}
                  </div>
                </div>
              </div>

              <div v-if="detail.legacy_in_flight" class="legacy-alert">
                {{ t("module_perf.contractVersion.legacyHint") }}
              </div>
            </div>
          </div>
        </template>
      </main>
    </div>

    <!-- 底部吸底紧凑审批决策栏 -->
    <footer v-if="showDecisionBar" class="sticky-decision-bar">
      <div class="sticky-inner">
        <div class="weight-indicator">
          <span>{{ t("module_perf.contractApproval.decision.weightLabel") }}</span>
          <span class="weight-value" :class="weightOk ? 'is-ok' : 'is-bad'">
            {{ formatNumber(currentWeightTotal) }}%
          </span>
          <span v-if="!weightOk" class="tag tag-red">
            {{ t("module_perf.contractApproval.decision.weightMust") }}
          </span>
          <span v-if="modifiedCount" class="tag tag-orange">
            {{ t("module_perf.contractApproval.decision.editedCount", { count: modifiedCount }) }}
          </span>
        </div>
        <div class="opinion-wrap">
          <textarea
            v-model="comment"
            class="opinion-input"
            maxlength="1000"
            :placeholder="t('module_perf.contractApproval.commentPlaceholder')"
          ></textarea>
        </div>
        <div class="decision-actions">
          <button
            type="button"
            class="btn btn-danger-outline"
            :disabled="acting === 'reject'"
            @click="handleReject"
          >
            {{ rejectLabel }}
          </button>
          <button
            type="button"
            class="btn btn-primary"
            :disabled="!weightOk || acting === 'approve'"
            @click="handleApprove"
          >
            {{ approveLabel }}
          </button>
        </div>
      </div>
    </footer>
    <footer v-else-if="canSubmitCurrent" class="sticky-decision-bar coo-actions">
      <button
        type="button"
        class="btn btn-primary"
        :disabled="cooSubmitting || listLoading || detailLoading"
        @click="submitToCoo('single')"
      >
        {{ t("module_perf.contractApproval.page.submitCurrent") }}
      </button>
    </footer>

    <!-- 合约规则审查报告 -->
    <FaDialog
      v-model="ruleModalVisible"
      :title="t('module_perf.contractApproval.rule.title')"
      width="560px"
      dialog-class="approval-rule-dialog"
    >
      <div class="rule-modal-body">
        <div class="rule-row" :class="weightOk ? 'is-ok' : 'is-bad'">
          {{
            weightOk
              ? t("module_perf.contractApproval.rule.weightOk")
              : t("module_perf.contractApproval.rule.weightBad", {
                  total: formatNumber(currentWeightTotal),
                })
          }}
        </div>
        <div class="rule-row" :class="hasStrategyTarget ? 'is-ok' : 'is-bad'">
          {{
            hasStrategyTarget
              ? t("module_perf.contractApproval.rule.strategyOk")
              : t("module_perf.contractApproval.rule.strategyBad")
          }}
        </div>
        <div class="rule-row is-warn">
          {{ t("module_perf.contractApproval.rule.nonLibHint", { count: nonLibCount }) }}
        </div>
      </div>
      <template #footer>
        <div class="modal-footer-inner">
          <button type="button" class="btn btn-primary btn-sm" @click="ruleModalVisible = false">
            {{ t("module_perf.contractApproval.rule.ok") }}
          </button>
        </div>
      </template>
    </FaDialog>

    <!-- 逐条意见 -->
    <FaDialog
      v-model="noteDialog.visible"
      :title="noteDialogTitle"
      width="560px"
      dialog-class="approval-note-dialog"
    >
      <textarea
        v-model="noteDialog.text"
        class="inline-textarea note-textarea"
        rows="4"
        maxlength="1000"
        :placeholder="t('module_perf.contractApproval.itemNote.placeholder')"
      ></textarea>
      <template #footer>
        <div class="modal-footer-inner">
          <button type="button" class="btn btn-sm" @click="noteDialog.visible = false">
            {{ t("common.cancel") }}
          </button>
          <button type="button" class="btn btn-primary btn-sm" @click="saveItemNote">
            {{ t("module_perf.contractApproval.itemNote.save") }}
          </button>
        </div>
      </template>
    </FaDialog>

    <ContractTargetLibraryDrawer
      v-model="libraryVisible"
      :dept-id="detail?.dept_id"
      :period-id="detail?.period_id"
      :type-options="manualTypeOptions"
      :write-types="null"
      :dimension-visible="true"
      :dimension-editable="true"
      @confirm="handleLibraryConfirm"
    />
    <ContractTargetManualDialog
      v-model="manualVisible"
      :type-options="manualTypeOptions"
      :source-dept-options="sourceDeptOptions"
      :contract-id="detail?.id"
      :dept-id="detail?.dept_id"
      :period-id="detail?.period_id"
      :targets="editRows"
      @confirm="handleManualConfirm"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElMessage } from "element-plus";
import { formatToDateTime } from "@utils";
import { useAuth } from "@/hooks/core/useAuth";
import { useUserStore } from "@stores";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type PerfContractApprovalTargetAdd,
  type PerfContractApprovalTargetEdit,
  type PerfContractDetail,
  type PerfContractItem,
  type PerfContractLibraryOption,
  type PerfContractPeriodOption,
  type PerfContractTargetItem,
  type PerfContractTargetOpinion,
} from "@/api/module_perf/contract";
import type { ColumnOption } from "@/types/component";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import PerfContractAiBrief from "../components/contract-ai-brief.vue";
import ContractTargetLibraryDrawer from "../components/contract-target-library-drawer.vue";
import ContractTargetManualDialog from "../components/contract-target-manual-dialog.vue";
import { manualTypes, type ManualTargetForm } from "../components/advisor";
import {
  APPROVAL_NODE_LABEL_KEYS,
  CONTRACT_TARGET_GROUPS,
  OPINION_COLUMNS,
  normalizeContractTargetType,
  periodSelectOptions,
  resolveApiError,
} from "../components/contract-meta";

defineOptions({
  name: "ModulePerfContractApproval",
  inheritAttrs: false,
});

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();
const props = defineProps<{ taskId?: number; taskContractId?: number }>();
const emit = defineEmits<{ taskComplete: [] }>();

/** 「全部审核单」：进入过审批的合约（排除草稿） */
const REVIEWED_STATUSES =
  "pending_review,pending_emt,pending_coo,pending_ceo,ceo_approved,rejected";

type ApprovalTab = "todo" | "ready_coo" | "all" | "rejected";
type ApprovalStatusKind =
  | "pending_emt"
  | "pending_ops"
  | "ready_coo"
  | "pending_coo"
  | "approved"
  | "rejected"
  | "other";

const STEPS = [
  { key: "submit", labelKey: "module_perf.contractApproval.stepper.submit" },
  { key: "emt", labelKey: "module_perf.contractApproval.stepper.emt" },
  { key: "ops", labelKey: "module_perf.contractApproval.stepper.ops" },
  { key: "ready", labelKey: "module_perf.contractApproval.stepper.ready" },
  { key: "coo", labelKey: "module_perf.contractApproval.stepper.coo" },
] as const;

const STATUS_META: Record<ApprovalStatusKind, { labelKey: string; tagClass: string }> = {
  pending_emt: {
    labelKey: "module_perf.contractApproval.status.pending_emt",
    tagClass: "tag-orange",
  },
  pending_ops: {
    labelKey: "module_perf.contractApproval.status.pending_ops",
    tagClass: "tag-blue",
  },
  ready_coo: {
    labelKey: "module_perf.contractApproval.status.ready_coo",
    tagClass: "tag-purple",
  },
  pending_coo: {
    labelKey: "module_perf.contractApproval.status.pending_coo",
    tagClass: "tag-teal",
  },
  approved: {
    labelKey: "module_perf.contractApproval.status.approved",
    tagClass: "tag-green",
  },
  rejected: {
    labelKey: "module_perf.contractApproval.status.rejected",
    tagClass: "tag-red",
  },
  other: {
    labelKey: "module_perf.contractApproval.status.pending_ops",
    tagClass: "tag-gray",
  },
};

const GROUP_STYLES: Record<string, { tagClass: string; hintKey: string }> = {
  strategy: {
    tagClass: "tag-purple",
    hintKey: "module_perf.contractApproval.groupHints.strategy",
  },
  finance: {
    tagClass: "tag-orange",
    hintKey: "module_perf.contractApproval.groupHints.finance",
  },
  business: {
    tagClass: "tag-blue",
    hintKey: "module_perf.contractApproval.groupHints.business",
  },
  team: {
    tagClass: "tag-teal",
    hintKey: "module_perf.contractApproval.groupHints.team",
  },
};

const SOURCE_META: Record<string, { labelKey: string; tagClass: string }> = {
  strategy: {
    labelKey: "module_perf.contractApproval.sources.strategy",
    tagClass: "tag-gray",
  },
  library: {
    labelKey: "module_perf.contractApproval.sources.library",
    tagClass: "tag-gray",
  },
  manual: {
    labelKey: "module_perf.contractApproval.sources.manual",
    tagClass: "tag-orange",
  },
  ai: {
    labelKey: "module_perf.contractApproval.sources.ai",
    tagClass: "tag-orange",
  },
};

const ATTRIBUTE_OPTIONS = [
  { value: "权重指标" },
  { value: "底限型指标" },
  { value: "红黑榜" },
] as const;

type OpinionField = "review_opinion" | "emt_opinion" | "coo_opinion" | "ceo_opinion";
type EditableTargetField =
  | "measure_dimension"
  | "attribute"
  | "annual_target"
  | "weight"
  | "cap_score"
  | "data_source_dept";

const EDITABLE_TARGET_FIELDS: EditableTargetField[] = [
  "measure_dimension",
  "attribute",
  "annual_target",
  "weight",
  "cap_score",
  "data_source_dept",
];

interface EditTargetRow extends PerfContractTargetItem {
  row_key: string;
  _deleted: boolean;
  /** 本节点新增、尚未入库的指标行 */
  _new: boolean;
  _old: PerfContractTargetItem;
  _note: string;
  _oldNote: string;
}

interface TabItem {
  key: ApprovalTab;
  labelKey: string;
  count: number;
}

interface StatCard {
  key: "todo" | "emt" | "ops" | "ready" | "coo";
  labelKey: string;
  hintKey: string;
  value: number;
  color: string;
  active: boolean;
}

const periods = ref<PerfContractPeriodOption[]>([]);
const activeTab = ref<ApprovalTab>("todo");
const searchForm = ref<{
  period_id?: number;
  approval_status?: ContractApprovalStatus;
  /** 当前待办节点：区分共用 pending_review 的运营初审与缓冲池 */
  current_node?: string;
  keyword?: string;
}>({});
const contracts = ref<PerfContractItem[]>([]);
const total = ref(0);
const listLoading = ref(false);
const listError = ref(false);
const activeId = ref<number>();
const detail = ref<PerfContractDetail | null>(null);
const detailLoading = ref(false);
const comment = ref("");
const acting = ref<"approve" | "reject" | "">("");
const stats = reactive({ todo: 0, emt: 0, ops: 0, ready: 0, coo: 0, all: 0, rejected: 0 });
const selectedIds = ref<number[]>([]);
const cooSubmitting = ref(false);
const editRows = ref<EditTargetRow[]>([]);
const leftCollapsed = ref(false);
const assistExpanded = ref(false);
const ruleModalVisible = ref(false);
const manualVisible = ref(false);
const libraryVisible = ref(false);
const sourceDepts = ref<string[]>([]);
let newRowSeq = 0;
const noteDialog = reactive<{ visible: boolean; row: EditTargetRow | null; text: string }>({
  visible: false,
  row: null,
  text: "",
});
let filterTimer: ReturnType<typeof setTimeout> | null = null;

const periodOptions = computed(() => periodSelectOptions(periods.value));
const periodValue = computed({
  get: () => (searchForm.value.period_id ? String(searchForm.value.period_id) : ""),
  set: (value: string) => {
    searchForm.value.period_id = value ? Number(value) : undefined;
    handleFilter();
  },
});

const activeRow = computed(() => contracts.value.find((row) => row.id === activeId.value));
const detailStatusKind = computed<ApprovalStatusKind>(() =>
  statusKindOf({
    approval_status: detail.value?.approval_status,
    current_node: detail.value?.current_node ?? activeRow.value?.current_node,
  })
);
const detailStatus = computed(() => STATUS_META[detailStatusKind.value]);
const isPending = computed(() =>
  ["pending_emt", "pending_ops", "ready_coo", "pending_coo"].includes(detailStatusKind.value)
);
const canApprove = computed(
  () =>
    Boolean(detail.value?.can_approve) &&
    Boolean(props.taskId || hasAuth("module_perf:contract:approve")) &&
    isPending.value &&
    detailStatusKind.value !== "ready_coo"
);
const canEditTargets = computed(() => canApprove.value);
/** 新增指标与赋分上限/超额赋分值仅总裁办运营初审节点可编辑 */
const canEditOpsFields = computed(
  () => canApprove.value && detailStatusKind.value === "pending_ops"
);
const canAddTargets = computed(() => canEditOpsFields.value);
const showDecisionBar = computed(() => canApprove.value);
const manualTypeOptions = computed(() =>
  ["有战略指标-非经营体", "无战略指标-非经营体"].includes(detail.value?.dept_type ?? "")
    ? manualTypes.filter((item) => item !== "财务指标")
    : [...manualTypes]
);
const sourceDeptOptions = computed(() =>
  sourceDepts.value.map((item) => ({ label: item, value: item }))
);
const canUseCooBuffer = computed(() => {
  const roles = (userStore.info?.roles ?? []).map((role: { code?: string }) => role.code ?? "");
  return roles.includes("president_office_ops") || Boolean(userStore.basicInfo.admin_privilege);
});

const canSubmitCurrent = computed(
  () =>
    activeTab.value === "ready_coo" &&
    canUseCooBuffer.value &&
    hasAuth("module_perf:contract:approve") &&
    detailStatusKind.value === "ready_coo" &&
    Boolean(activeRow.value && detail.value?.id === activeRow.value.id)
);

const currentStep = computed(() => {
  switch (detailStatusKind.value) {
    case "pending_emt":
      return 2;
    case "pending_ops":
      return 3;
    case "ready_coo":
      return 4;
    case "pending_coo":
      return 5;
    case "approved":
      return 6;
    case "rejected":
      return 1;
    default:
      return 1;
  }
});

const tabs = computed<TabItem[]>(() => {
  const list: TabItem[] = [
    { key: "todo", labelKey: "module_perf.contractApproval.tabs.todo", count: stats.todo },
  ];
  if (canUseCooBuffer.value) {
    list.push({
      key: "ready_coo",
      labelKey: "module_perf.contractApproval.tabs.ready",
      count: stats.ready,
    });
  }
  list.push(
    { key: "all", labelKey: "module_perf.contractApproval.tabs.all", count: stats.all },
    {
      key: "rejected",
      labelKey: "module_perf.contractApproval.tabs.rejected",
      count: stats.rejected,
    }
  );
  return list;
});

const approvalStats = computed<StatCard[]>(() => [
  {
    key: "todo",
    labelKey: "module_perf.contractApproval.stats.todo",
    hintKey: "module_perf.contractApproval.stats.todoHint",
    value: stats.todo,
    color: "var(--ca-blue)",
    active: activeTab.value === "todo",
  },
  {
    key: "emt",
    labelKey: "module_perf.contractApproval.stats.emt",
    hintKey: "module_perf.contractApproval.stats.emtHint",
    value: stats.emt,
    color: "var(--ca-warning)",
    active: activeTab.value === "all" && searchForm.value.approval_status === "pending_emt",
  },
  {
    key: "ops",
    labelKey: "module_perf.contractApproval.stats.ops",
    hintKey: "module_perf.contractApproval.stats.opsHint",
    value: stats.ops,
    color: "var(--ca-teal)",
    active: activeTab.value === "all" && searchForm.value.approval_status === "pending_review",
  },
  {
    key: "ready",
    labelKey: "module_perf.contractApproval.stats.ready",
    hintKey: "module_perf.contractApproval.stats.readyHint",
    value: stats.ready,
    color: "var(--ca-purple)",
    active: activeTab.value === "ready_coo",
  },
  {
    key: "coo",
    labelKey: "module_perf.contractApproval.stats.coo",
    hintKey: "module_perf.contractApproval.stats.cooHint",
    value: stats.coo,
    color: "var(--ca-success)",
    active: activeTab.value === "all" && searchForm.value.approval_status === "pending_coo",
  },
]);

const emptyListText = computed(() => {
  if (activeTab.value === "rejected") return t("module_perf.contractApproval.emptyRejected");
  if (activeTab.value === "ready_coo") return t("module_perf.contractApproval.emptyReady");
  if (activeTab.value === "todo") return t("module_perf.contractApproval.emptyTodo");
  return t("module_perf.contractApproval.emptyList");
});

const statusNode = computed(() => {
  if (detail.value?.current_node) return detail.value.current_node;
  switch (detail.value?.approval_status) {
    case "pending_emt":
      return "emt";
    case "pending_review":
      return "review";
    case "pending_coo":
      return "coo";
    case "pending_ceo":
      return "ceo";
    default:
      return "";
  }
});

const records = computed(() => detail.value?.approval_records ?? []);
const lastNodeRecord = computed(() => {
  const list = records.value.filter((record) =>
    ["submit", "resubmit", "approve", "reject"].includes(record.action ?? "")
  );
  return list[list.length - 1] ?? null;
});
const lastAdjustments = computed(() => lastNodeRecord.value?.adjustments ?? []);
const lastTargetDiffs = computed<Array<Record<string, unknown>>>(
  () => (lastNodeRecord.value?.target_diffs ?? []) as Array<Record<string, unknown>>
);
const prevDiffCount = computed(() => lastAdjustments.value.length + lastTargetDiffs.value.length);

const currentWeightTotal = computed(() =>
  round2(
    editRows.value
      .filter((row) => !row._deleted && attributeOf(row) === "权重指标")
      .reduce((sum, row) => sum + (parseWeight(row.weight) ?? 0), 0)
  )
);
const missingWeightRows = computed(() =>
  editRows.value.filter(
    (row) => !row._deleted && attributeOf(row) === "权重指标" && parseWeight(row.weight) === null
  )
);
const weightOk = computed(
  () => missingWeightRows.value.length === 0 && Math.abs(currentWeightTotal.value - 100) <= 0.01
);
const nonLibCount = computed(
  () =>
    editRows.value.filter(
      (row) => !row._deleted && !["library", "strategy"].includes(row.source ?? "")
    ).length
);
const hasStrategyTarget = computed(() =>
  editRows.value.some(
    (row) => !row._deleted && normalizeContractTargetType(row.index_type) === "战略指标"
  )
);

const modifiedCount = computed(() => {
  let count = 0;
  for (const row of editRows.value) {
    if (row._deleted) count += 1;
    else if (isRowEdited(row)) count += 1;
  }
  return count;
});

const assistChecks = computed(() => {
  const weight = formatNumber(currentWeightTotal.value);
  return [
    weightOk.value
      ? t("module_perf.contractApproval.aiStructure", { weight })
      : t("module_perf.contractApproval.assist.checkStructureBad", { weight }),
    nonLibCount.value
      ? t("module_perf.contractApproval.aiManual", { count: nonLibCount.value })
      : t("module_perf.contractApproval.aiLibrary"),
  ];
});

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
    label: t("module_perf.contractApproval.cols.name"),
    minWidth: 150,
    useSlot: true,
  },
  {
    prop: "measure_dimension",
    label: t("module_perf.contractApproval.cols.formula"),
    minWidth: 190,
    useSlot: true,
  },
  {
    prop: "source",
    label: t("module_perf.contractApproval.cols.source"),
    width: 102,
    useSlot: true,
  },
  {
    prop: "attribute",
    label: t("module_perf.contractApproval.cols.attribute"),
    width: 118,
    useSlot: true,
  },
  {
    prop: "annual_target",
    label: t("module_perf.contractApproval.cols.target"),
    minWidth: 100,
    useSlot: true,
  },
  {
    prop: "weight",
    label: t("module_perf.contractApproval.cols.weight"),
    width: 78,
    useSlot: true,
  },
  {
    prop: "cap_score",
    label: t("module_perf.contractApproval.cols.capScore"),
    width: 92,
    useSlot: true,
  },
  {
    prop: "excess_score",
    label: t("module_perf.contractApproval.cols.excessScore"),
    width: 96,
    useSlot: true,
  },
  {
    prop: "data_source_dept",
    label: t("module_perf.contractApproval.cols.dataSource"),
    minWidth: 100,
    useSlot: true,
  },
  {
    prop: "operation",
    label: t("module_perf.contractApproval.cols.operation"),
    width: 100,
    useSlot: true,
  },
]);

const approveLabel = computed(() => {
  switch (detailStatusKind.value) {
    case "pending_emt":
      return t("module_perf.contractApproval.passEmt");
    case "pending_ops":
      return t("module_perf.contractApproval.passOps");
    case "pending_coo":
      return t("module_perf.contractApproval.passCoo");
    default:
      return t("module_perf.contractApproval.passEmt");
  }
});
const rejectLabel = computed(() =>
  detailStatusKind.value === "pending_coo"
    ? t("module_perf.contractApproval.rejectToOps")
    : t("module_perf.contractApproval.rejectToB")
);

const allSelected = computed(
  () =>
    contracts.value.length > 0 &&
    contracts.value.every((row) => row.id !== undefined && selectedIds.value.includes(row.id))
);
const noteDialogTitle = computed(() =>
  noteDialog.row
    ? t("module_perf.contractApproval.itemNote.title", {
        name: noteDialog.row.index_name || "—",
      })
    : ""
);

function statusKindOf(row?: {
  approval_status?: string | null;
  current_node?: string | null;
}): ApprovalStatusKind {
  if (!row) return "other";
  if (row.approval_status === "pending_review") {
    return row.current_node === "coo_submit" ? "ready_coo" : "pending_ops";
  }
  if (row.approval_status === "pending_emt") return "pending_emt";
  if (row.approval_status === "pending_coo") return "pending_coo";
  if (row.approval_status === "ceo_approved") return "approved";
  if (row.approval_status === "rejected") return "rejected";
  return "other";
}

function statusMeta(row: PerfContractItem) {
  return STATUS_META[statusKindOf(row)];
}

function groupStyle(key: string) {
  return GROUP_STYLES[key] ?? GROUP_STYLES.team!;
}

function sourceMeta(row: PerfContractTargetItem) {
  return SOURCE_META[row.source ?? "manual"] ?? SOURCE_META.manual!;
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

function formatNumber(value: number | string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "0";
  const number = Number(value);
  if (!Number.isFinite(number)) return String(value);
  return Number.isInteger(number) ? String(number) : number.toFixed(2);
}

function formatWeightText(value?: string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  return formatNumber(value);
}

function weightTotalOk(value?: string | null): boolean {
  const number = Number(value);
  return Number.isFinite(number) && Math.abs(number - 100) <= 0.01;
}

function parseWeight(value?: string | null): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function weightOf(row: PerfContractTargetItem): number {
  return parseWeight(row.weight) ?? 0;
}

function capScoreText(row: PerfContractTargetItem): string {
  const cap = parseWeight(row.cap_score);
  return cap === null ? "—" : `${formatNumber(cap)}分`;
}

function excessScoreValue(row: PerfContractTargetItem): number | null {
  const weight = parseWeight(row.weight);
  const cap = parseWeight(row.cap_score);
  if (weight === null || cap === null) return null;
  return round2((weight * (cap - 100)) / 100);
}

function excessScoreInput(row: PerfContractTargetItem): string {
  const value = excessScoreValue(row);
  return value === null ? "" : formatNumber(value);
}

function excessScoreText(row: PerfContractTargetItem): string {
  const value = excessScoreValue(row);
  return value === null ? "—" : `${formatNumber(value)}分`;
}

function attributeOf(row: PerfContractTargetItem): string {
  const value = String(row.attribute ?? "");
  if (value === "底限型指标" || value === "红黑榜" || value === "红黑榜指标") {
    return value === "红黑榜指标" ? "红黑榜" : value;
  }
  return "权重指标";
}

function normalizeAttributeValue(value?: string | null): string {
  if (value === "底限型指标" || value === "红黑榜" || value === "红黑榜指标") {
    return value === "红黑榜指标" ? "红黑榜" : value;
  }
  return "权重指标";
}

function attributeLabel(value: string): string {
  return t(`module_perf.contractTarget.attribute.${value}`);
}

function shortTime(value?: string | null): string {
  return value ? formatToDateTime(value).slice(5, 16) : "—";
}

function fullTime(value?: string | null): string {
  return value ? formatToDateTime(value) : "—";
}

function nodeLabel(node?: string): string {
  const key = node ? APPROVAL_NODE_LABEL_KEYS[node] : undefined;
  return key ? t(key) : (node ?? "—");
}

const DIFF_FIELD_LABEL_KEYS: Record<string, string> = {
  measure_dimension: "module_perf.contractApproval.cols.formula",
  attribute: "module_perf.contractApproval.cols.attribute",
  annual_target: "module_perf.contractApproval.cols.target",
  weight: "module_perf.contractApproval.cols.weight",
  cap_score: "module_perf.contractApproval.cols.capScore",
  data_source_dept: "module_perf.contractApproval.cols.dataSource",
};

function targetDiffAddText(diff: Record<string, unknown>): string {
  return t("module_perf.contractApproval.diffAdded", { name: String(diff.item_name ?? "") });
}

function diffFieldLabel(field?: string): string {
  const key = field ? DIFF_FIELD_LABEL_KEYS[field] : undefined;
  return key ? t(key) : (field ?? "");
}

function targetDiffDeleteText(diff: Record<string, unknown>): string {
  return t("module_perf.contractApproval.diffDeleted", { name: String(diff.item_name ?? "") });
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

function opinionFieldForNode(node: string): OpinionField | null {
  return OPINION_COLUMNS.find((column) => column.node === node)?.field ?? null;
}

function previousOpinion(row: PerfContractTargetItem): string {
  const node = statusNode.value;
  const field =
    node === "review"
      ? "emt_opinion"
      : node === "coo"
        ? "review_opinion"
        : node === "ceo"
          ? "coo_opinion"
          : null;
  if (field && row[field]) return String(row[field]);
  if (field) return "";
  for (const key of ["coo_opinion", "review_opinion", "emt_opinion", "ceo_opinion"] as const) {
    if (row[key]) return String(row[key]);
  }
  return "";
}

function rowNote(row: EditTargetRow): string {
  const current = row._note.trim();
  if (current) return current;
  return previousOpinion(row._old).trim();
}

function cloneEditRow(target: PerfContractTargetItem): EditTargetRow {
  const field = opinionFieldForNode(statusNode.value);
  const note = field ? String(target[field] ?? "") : "";
  const normalized = { ...target, cap_score: target.cap_score ?? "" };
  return {
    ...normalized,
    row_key: target.uuid || String(target.id ?? ""),
    _deleted: false,
    _new: false,
    _old: { ...normalized },
    _note: note,
    _oldNote: note,
  };
}

function newEditRow(
  source: "manual" | "library",
  extra: Partial<PerfContractTargetItem>
): EditTargetRow {
  newRowSeq += 1;
  const base: PerfContractTargetItem = {
    source,
    strategy_name: "",
    index_name: "",
    index_type: "",
    attribute: "权重指标",
    data_source_dept: "",
    measure_dimension: "",
    annual_target: "",
    weight: "",
    cap_score: "100",
    excess_score: "",
    ...extra,
  };
  return {
    ...base,
    row_key: `new-${Date.now()}-${newRowSeq}`,
    _deleted: false,
    _new: true,
    _old: { ...base },
    _note: "",
    _oldNote: "",
  };
}

function resetTargetEdits(): void {
  manualVisible.value = false;
  libraryVisible.value = false;
  editRows.value = (detail.value?.targets ?? []).map(cloneEditRow);
}

function isTargetChanged(row: EditTargetRow, field: EditableTargetField): boolean {
  if (field === "attribute") {
    return normalizeAttributeValue(row.attribute) !== normalizeAttributeValue(row._old.attribute);
  }
  if (field === "weight" || field === "cap_score") {
    return parseWeight(row[field]) !== parseWeight(row._old[field]);
  }
  return String(row[field] ?? "").trim() !== String(row._old[field] ?? "").trim();
}

function isRowEdited(row: EditTargetRow): boolean {
  if (row._deleted) return false;
  if (row._new) return true;
  if (row._note.trim() !== row._oldNote.trim()) return true;
  return EDITABLE_TARGET_FIELDS.some((field) => isTargetChanged(row, field));
}

function groupRowClass({ row }: { row: Record<string, any> }): string {
  return isRowEdited(row as EditTargetRow) ? "row-edited" : "";
}

function onFieldInput(row: EditTargetRow, field: EditableTargetField, event: Event): void {
  const value = (event.target as HTMLInputElement | HTMLTextAreaElement).value;
  if (field === "measure_dimension") row.measure_dimension = value;
  else if (field === "annual_target") row.annual_target = value;
  else if (field === "data_source_dept") row.data_source_dept = value;
}

function onWeightInput(row: EditTargetRow, event: Event): void {
  row.weight = (event.target as HTMLInputElement).value;
}

function onCapScoreInput(row: EditTargetRow, event: Event): void {
  row.cap_score = (event.target as HTMLInputElement).value;
}

/** 赋分上限与超额赋分值联动：公式来自后端 excess = 权重 ×（赋分上限 − 100）/ 100 */
function onExcessScoreInput(row: EditTargetRow, event: Event): void {
  const excess = parseWeight((event.target as HTMLInputElement).value);
  const weight = parseWeight(row.weight);
  if (excess === null || weight === null || weight <= 0) return;
  row.cap_score = formatNumber(round2(100 + (excess * 100) / weight));
}

function onAttributeChange(row: EditTargetRow, event: Event): void {
  const value = normalizeAttributeValue((event.target as HTMLSelectElement).value);
  row.attribute = value as PerfContractTargetItem["attribute"];
  if (value !== "权重指标") row.weight = "0";
}

function deleteEditTarget(row: EditTargetRow): void {
  if (row.source === "strategy") {
    ElMessage.error(t("module_perf.contractApproval.strategyNotDeletable"));
    return;
  }
  if (row._new) {
    editRows.value = editRows.value.filter((item) => item.row_key !== row.row_key);
    return;
  }
  row._deleted = true;
}

function handleManualConfirm(form: ManualTargetForm): void {
  if (!canAddTargets.value) return;
  editRows.value = [...editRows.value, newEditRow("manual", { ...form })];
}

function handleLibraryConfirm(selected: PerfContractLibraryOption[]): void {
  if (!canAddTargets.value) return;
  const added = selected.map((item) =>
    newEditRow("library", {
      index_name: item.name,
      index_type: item.index_type,
      attribute: normalizeAttributeValue(item.attribute) as PerfContractTargetItem["attribute"],
      data_source_dept: item.source_dept ?? "",
      measure_dimension: item.definition ?? "",
      annual_target: "",
      weight: "",
      cap_score: "100",
      index_library_id: String(item.id),
    })
  );
  editRows.value = [...editRows.value, ...added];
}

function openItemNote(row: EditTargetRow): void {
  noteDialog.row = row;
  noteDialog.text = row._note;
  noteDialog.visible = true;
}

function saveItemNote(): void {
  if (noteDialog.row) {
    noteDialog.row._note = noteDialog.text.trim();
  }
  noteDialog.visible = false;
  ElMessage.success(t("module_perf.contractApproval.itemNote.saved"));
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
      } else if (field === "cap_score") {
        payload.cap_score = row.cap_score ?? null;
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

function buildTargetAdds(): PerfContractApprovalTargetAdd[] {
  return editRows.value
    .filter((row) => row._new && !row._deleted)
    .map((row) => {
      const payload: PerfContractApprovalTargetAdd = {
        source: row.source === "library" ? "library" : "manual",
        index_name: row.index_name ?? "",
        index_type: row.index_type ?? "",
        attribute: normalizeAttributeValue(
          row.attribute
        ) as PerfContractApprovalTargetAdd["attribute"],
        data_source_dept: row.data_source_dept ?? "",
        measure_dimension: row.measure_dimension ?? "",
        annual_target: row.annual_target ?? "",
        weight: row.weight ?? "",
        cap_score: row.cap_score ?? "",
      };
      if (payload.source === "library") {
        payload.index_library_id = row.index_library_id ? String(row.index_library_id) : undefined;
      }
      return payload;
    });
}

function buildTargetDeletes(): number[] {
  return editRows.value.filter((row) => row._deleted && row.id).map((row) => row.id as number);
}

function buildOpinions(): PerfContractTargetOpinion[] {
  const field = opinionFieldForNode(statusNode.value);
  if (!field) return [];
  const result: PerfContractTargetOpinion[] = [];
  for (const row of editRows.value) {
    if (!row.id || row._deleted) continue;
    const next = row._note.trim();
    if (next === row._oldNote.trim()) continue;
    const item: PerfContractTargetOpinion = { target_id: row.id };
    item[field] = next;
    result.push(item);
  }
  return result;
}

async function loadOptions(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
    sourceDepts.value = res.data.data?.source_depts ?? [];
  } catch {
    periods.value = [];
    sourceDepts.value = [];
  }
}

function listQuery() {
  return {
    period_id: searchForm.value.period_id,
    keyword: searchForm.value.keyword?.trim() || undefined,
  };
}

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
    const base = { ...listQuery(), page_no: 1, page_size: 100 };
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
                current_node: searchForm.value.current_node,
              });
    contracts.value = res.data.data?.items ?? [];
    total.value = res.data.data?.total ?? 0;
    selectedIds.value = selectedIds.value.filter((id) =>
      contracts.value.some((row) => row.id === id)
    );
    const stillThere = contracts.value.some((row) => row.id === activeId.value);
    if (!keepSelection || !stillThere) {
      const first = contracts.value[0];
      if (first) await selectContract(first);
      else {
        activeId.value = undefined;
        detail.value = null;
        resetTargetEdits();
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
    resetTargetEdits();
  } catch {
    detail.value = null;
  } finally {
    detailLoading.value = false;
  }
}

function toastForApproved(kind: ApprovalStatusKind, dept: string): void {
  if (kind === "pending_emt") {
    ElMessage.success(t("module_perf.contractApproval.toasts.approvedEmt", { dept }));
  } else if (kind === "pending_ops") {
    ElMessage.success(t("module_perf.contractApproval.toasts.approvedOps", { dept }));
  } else if (kind === "pending_coo") {
    ElMessage.success(t("module_perf.contractApproval.toasts.approvedCoo", { dept }));
  } else {
    ElMessage.success(t("module_perf.contractApproval.approveSuccess"));
  }
}

async function handleApprove(): Promise<void> {
  if (!detail.value?.id || !canApprove.value) return;
  if (missingWeightRows.value.length) {
    ElMessage.error(t("module_perf.contractApproval.weightIncomplete"));
    return;
  }
  if (!weightOk.value) {
    ElMessage.error(t("module_perf.contractApproval.weightMust100"));
    return;
  }
  const invalidCap = editRows.value.some((row) => {
    if (row._deleted) return false;
    if (!row._new && !isTargetChanged(row, "cap_score")) return false;
    const cap = parseWeight(row.cap_score);
    return cap === null || cap < 0 || cap > 150;
  });
  if (invalidCap) {
    ElMessage.error(t("module_perf.contractApproval.capInvalid"));
    return;
  }
  const dept = detail.value.dept_name || "";
  const beforeKind = detailStatusKind.value;
  acting.value = "approve";
  try {
    const targetEdits = buildTargetEdits();
    const targetDeletes = buildTargetDeletes();
    const targetAdds = buildTargetAdds();
    const opinions = buildOpinions();
    const res = await PerfContractAPI.approveContract(
      {
        contract_id: detail.value.id,
        comment: comment.value.trim() || undefined,
        opinions: opinions.length ? opinions : undefined,
        target_edits: targetEdits.length ? targetEdits : undefined,
        target_deletes: targetDeletes.length ? targetDeletes : undefined,
        target_adds: targetAdds.length ? targetAdds : undefined,
      },
      props.taskId
    );
    detail.value = res.data.data;
    resetTargetEdits();
    comment.value = "";
    toastForApproved(beforeKind, dept);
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

async function handleReject(): Promise<void> {
  if (!detail.value?.id || !canApprove.value) return;
  if (!comment.value.trim()) {
    ElMessage.error(t("module_perf.contractApproval.rejectCommentRequired"));
    return;
  }
  const dept = detail.value.dept_name || "";
  const beforeKind = detailStatusKind.value;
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
    comment.value = "";
    if (beforeKind === "pending_coo") {
      ElMessage.success(t("module_perf.contractApproval.toasts.rejectedToOps", { dept }));
    } else {
      ElMessage.success(t("module_perf.contractApproval.toasts.rejectedToB", { dept }));
    }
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

function toggleSelection(id: number, checked?: boolean): void {
  const index = selectedIds.value.indexOf(id);
  if (checked === undefined ? index < 0 : checked) {
    if (index < 0) selectedIds.value.push(id);
  } else if (index >= 0) {
    selectedIds.value.splice(index, 1);
  }
}

function onRowCheckChange(row: PerfContractItem, event: Event): void {
  if (!row.id) return;
  toggleSelection(row.id, (event.target as HTMLInputElement).checked);
}

function onCheckAllChange(event: Event): void {
  const checked = (event.target as HTMLInputElement).checked;
  selectedIds.value = checked
    ? contracts.value.map((row) => row.id).filter((id): id is number => id !== undefined)
    : [];
}

async function submitToCoo(mode: "single" | "batch"): Promise<void> {
  if (cooSubmitting.value) return;
  const single = mode === "single";
  let ids: number[];
  if (single) {
    if (!canSubmitCurrent.value || listLoading.value || detailLoading.value || !detail.value?.id)
      return;
    ids = [detail.value.id];
  } else {
    ids = [...selectedIds.value];
  }
  if (!ids.length) {
    ElMessage.warning(t("module_perf.contractApproval.page.batchEmpty"));
    return;
  }
  cooSubmitting.value = true;
  try {
    const res = await PerfContractAPI.batchSubmitCoo({ contract_ids: ids });
    const result = res.data.data;
    if (single) {
      if (result?.submitted.length === 1 && result.submitted[0] === ids[0]) {
        ElMessage.success(t("module_perf.contractApproval.page.submitCurrentSuccess"));
      } else {
        ElMessage.error(result?.failed[0]?.msg || t("module_perf.contractApproval.actionFailed"));
      }
    } else if (result?.failed?.length) {
      ElMessage.warning(
        t("module_perf.contractApproval.batch.partial", {
          ok: result.submitted.length,
          failed: result.failed.length,
        })
      );
    } else {
      ElMessage.success(
        t("module_perf.contractApproval.batch.success", {
          count: result?.submitted.length ?? 0,
        })
      );
    }
    if (!single) selectedIds.value = [];
    await Promise.all([loadList(true), loadStats()]);
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    cooSubmitting.value = false;
  }
}

function handleTabClick(key: ApprovalTab): void {
  activeTab.value = key;
  searchForm.value.approval_status = undefined;
  searchForm.value.current_node = undefined;
  selectedIds.value = [];
  void Promise.all([loadList(), loadStats()]);
}

function handleStatClick(key: StatCard["key"]): void {
  if (key === "todo") {
    handleTabClick("todo");
    return;
  }
  if (key === "ready") {
    if (canUseCooBuffer.value) handleTabClick("ready_coo");
    else {
      activeTab.value = "all";
      searchForm.value.approval_status = undefined;
      searchForm.value.current_node = undefined;
      selectedIds.value = [];
      void Promise.all([loadList(), loadStats()]);
    }
    return;
  }
  activeTab.value = "all";
  searchForm.value.approval_status =
    key === "emt" ? "pending_emt" : key === "ops" ? "pending_review" : "pending_coo";
  // 待运营初审只取运营初审节点，排除已初审待提交 COO 缓冲池
  searchForm.value.current_node = key === "ops" ? "review" : undefined;
  selectedIds.value = [];
  void Promise.all([loadList(), loadStats()]);
}

function handleFilter(): void {
  void Promise.all([loadList(), loadStats()]);
}

function handleKeywordInput(): void {
  if (filterTimer) clearTimeout(filterTimer);
  filterTimer = setTimeout(() => {
    filterTimer = null;
    handleFilter();
  }, 300);
}

onMounted(async () => {
  if (props.taskContractId && props.taskId) {
    await Promise.all([loadOptions(), selectContract({ id: props.taskContractId })]);
    return;
  }
  await loadOptions();
  await Promise.all([loadList(), loadStats()]);
});
</script>

<style scoped>
.contract-approval {
  --ca-primary: var(--vi-brand-orange);
  --ca-primary-hover: var(--vi-primary-hover);
  --ca-primary-soft: var(--vi-primary-soft);
  --ca-teal: var(--brand-blue-ink);
  --ca-teal-soft: var(--brand-blue-soft);
  --ca-blue: var(--vi-kpi3-icon-fg);
  --ca-blue-soft: var(--vi-kpi3-icon-bg);
  --ca-success: var(--brand-green-ink);
  --ca-success-soft: var(--brand-green-soft);
  --ca-warning: var(--brand-orange-ink);
  --ca-warning-soft: var(--brand-orange-soft);
  --ca-danger: var(--el-color-danger);
  --ca-danger-soft: var(--el-color-danger-light-9);
  --ca-purple: var(--vi-ink-3);
  --ca-purple-soft: var(--vi-kpi2-icon-bg);
  --ca-card: var(--el-bg-color);
  --ca-border: var(--vi-border);
  --ca-text: var(--vi-ink-1);
  --ca-text-sub: var(--vi-ink-2);
  --ca-text-muted: var(--vi-ink-3);

  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 10px;
  width: 100%;
  height: 100%;
  min-height: 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--ca-text);
}

.contract-approval * {
  box-sizing: border-box;
}

.btn {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  height: 32px;
  padding: 0 12px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--ca-text);
  white-space: nowrap;
  cursor: pointer;
  background: var(--ca-card);
  border: 1px solid var(--vi-border);
  border-radius: 6px;
  transition: all 0.15s;
}

.btn:hover {
  background: var(--el-fill-color-light);
  border-color: var(--vi-ink-3);
}

.btn:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.btn-primary {
  color: var(--vi-white);
  background: var(--ca-primary);
  border-color: var(--ca-primary);
}

.btn-primary:hover {
  background: var(--ca-primary-hover);
  border-color: var(--ca-primary-hover);
}

.btn-danger-outline {
  color: var(--ca-danger);
  background: var(--ca-card);
  border-color: var(--el-color-danger-light-5);
}

.btn-danger-outline:hover {
  background: var(--ca-danger-soft);
}

.btn-sm {
  height: 27px;
  padding: 0 9px;
  font-size: 12px;
}

.btn-link {
  padding: 2px 4px;
  font-size: 12px;
  font-weight: 500;
  color: var(--ca-blue);
  cursor: pointer;
  background: transparent;
  border: none;
}

.btn-link:hover {
  text-decoration: underline;
}

.btn-link.danger {
  color: var(--ca-danger);
}

/* 顶部紧凑工具条 */
.top-bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 9px 14px;
  background: var(--ca-card);
  border: 1px solid var(--ca-border);
  border-radius: 8px;
}

.tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.tab-btn {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  height: 30px;
  padding: 0 11px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--ca-text-sub);
  cursor: pointer;
  background: var(--el-fill-color-light);
  border: 1px solid var(--vi-border);
  border-radius: 6px;
  transition: all 0.15s;
}

.tab-btn:hover {
  background: var(--el-fill-color);
  border-color: var(--vi-border);
}

.tab-btn.active {
  color: var(--vi-white);
  background: var(--ca-primary);
  border-color: var(--ca-primary);
}

.tab-cnt {
  padding: 0 6px;
  font-size: 11px;
  font-weight: 700;
  background: rgb(0 0 0 / 8%);
  border-radius: 999px;
}

.tab-btn.active .tab-cnt {
  color: var(--vi-white);
  background: rgb(255 255 255 / 25%);
}

.search-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.search-group select,
.search-group input {
  height: 30px;
  padding: 0 10px;
  font-size: 12.5px;
  color: var(--ca-text);
  outline: none;
  background: var(--ca-card);
  border: 1px solid var(--vi-border);
  border-radius: 6px;
}

.search-group input {
  width: 190px;
}

/* 超紧凑 5 态统计横条 */
.stats-strip {
  display: grid;
  flex: none;
  grid-template-columns: repeat(5, 1fr);
  gap: 10px;
}

.stat-mini {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 13px;
  cursor: pointer;
  background: var(--ca-card);
  border: 1px solid var(--ca-border);
  border-radius: 8px;
  transition: all 0.15s;
}

.stat-mini:hover {
  background: var(--el-fill-color-light);
  border-color: var(--vi-border);
}

.stat-mini.active {
  background: var(--ca-blue-soft);
  border-color: var(--ca-blue);
}

.s-lbl {
  font-size: 12px;
  font-weight: 600;
  color: var(--vi-ink-2);
}

.s-sub {
  margin-top: 1px;
  font-size: 11px;
  color: var(--ca-text-muted);
}

.s-num {
  font-size: 20px;
  font-weight: 700;
  color: var(--vi-ink-1);
}

/* 左右分栏工作台 */
.workspace {
  display: flex;
  flex: 1;
  gap: 12px;
  align-items: stretch;
  min-height: 0;
}

.left-pane {
  display: flex;
  flex: none;
  flex-direction: column;
  width: 280px;
  overflow: hidden;
  background: var(--ca-card);
  border: 1px solid var(--ca-border);
  border-radius: 8px;
  transition: width 0.22s ease;
}

.left-pane.collapsed {
  width: 42px;
  cursor: pointer;
}

.left-header {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--ca-border);
}

.left-title {
  font-size: 13px;
  color: var(--vi-ink-1);
}

.left-header__right {
  display: flex;
  gap: 6px;
  align-items: center;
}

.left-count {
  font-size: 11.5px;
  color: var(--vi-ink-3);
}

.collapse-icon-btn {
  padding: 2px 7px;
  font-size: 11.5px;
  color: var(--vi-ink-2);
  cursor: pointer;
  background: var(--ca-card);
  border: 1px solid var(--vi-border);
  border-radius: 5px;
}

.collapse-icon-btn:hover {
  color: var(--ca-primary);
  background: var(--ca-primary-soft);
  border-color: var(--ca-primary);
}

.left-batch-bar {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  font-size: 12px;
  background: var(--vi-primary-soft);
  border-bottom: 1px solid var(--brand-orange-soft);
}

.left-check-all {
  display: flex;
  gap: 5px;
  align-items: center;
  font-weight: 600;
  color: var(--brand-orange-ink);
  cursor: pointer;
}

.left-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  padding: 8px;
  overflow-y: auto;
}

.left-state {
  padding: 30px 10px;
  font-size: 12.5px;
  color: var(--ca-text-muted);
  text-align: center;
}

.contract-item {
  padding: 10px 11px;
  cursor: pointer;
  background: var(--ca-card);
  border: 1px solid var(--vi-border);
  border-radius: 7px;
  transition: all 0.14s;
}

.contract-item:hover {
  background: var(--el-fill-color-light);
  border-color: var(--vi-border);
}

.contract-item.active {
  background: var(--ca-primary-soft);
  border-color: var(--ca-primary);
  box-shadow: 0 2px 6px color-mix(in srgb, var(--vi-brand-orange) 12%, transparent);
}

.ci-top {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}

.ci-dept {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 13.5px;
  font-weight: 700;
  color: var(--vi-ink-1);
}

.ci-meta {
  margin-bottom: 5px;
  font-size: 11.5px;
  color: var(--ca-text-sub);
}

.ci-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--ca-text-muted);
}

.ci-weight {
  font-weight: 600;
}

.ci-weight.is-ok {
  color: var(--ca-success);
}

.ci-weight.is-bad {
  color: var(--ca-danger);
}

.left-collapsed-strip {
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: center;
  justify-content: flex-start;
  width: 100%;
  height: 100%;
  min-height: 360px;
  padding: 14px 4px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ca-teal);
  user-select: none;
  background: var(--el-fill-color-light);
}

.left-collapsed-strip:hover {
  color: var(--ca-primary);
  background: var(--ca-primary-soft);
}

.left-collapsed__icon {
  font-size: 15px;
}

.vertical-text {
  flex: 1;
  height: 100%;
  min-height: 0;
  font-size: 12px;
  line-height: 1.2;
  letter-spacing: 2px;
  white-space: nowrap;
  writing-mode: vertical-rl;
}

/* 右侧 */
.right-pane {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  overflow-y: auto;
  background: var(--ca-card);
  border: 1px solid var(--ca-border);
  border-radius: 8px;
}

.right-empty {
  padding: 70px 20px;
  color: var(--ca-text-muted);
  text-align: center;
}

.detail-header {
  padding: 13px 18px 11px;
  border-bottom: 1px solid var(--ca-border);
  border-radius: 8px 8px 0 0;
}

.dh-row1 {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.dh-title {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 16.5px;
  font-weight: 700;
  color: var(--vi-ink-1);
}

.dh-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.dh-row2 {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--ca-text-sub);
}

.dh-tip {
  font-weight: 500;
  color: var(--ca-primary);
}

.dh-muted {
  color: var(--vi-ink-3);
}

/* 5 步进度条 */
.stepper {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: 12px;
}

.step-item {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  font-weight: 500;
  color: var(--vi-ink-3);
}

.step-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  font-size: 11px;
  font-weight: 700;
  color: var(--vi-ink-3);
  background: var(--vi-border);
  border-radius: 50%;
}

.step-item.done {
  color: var(--ca-success);
}

.step-item.done .step-dot {
  color: var(--default-box-color);
  background: var(--ca-success);
}

.step-item.current {
  font-weight: 700;
  color: var(--ca-primary);
}

.step-item.current .step-dot {
  color: var(--vi-white);
  background: var(--ca-primary);
}

.step-sep {
  font-size: 11px;
  color: var(--vi-border);
}

.detail-body {
  padding-bottom: 8px;
}

/* 可折叠辅助信息摘要条 */
.assist-bar {
  margin: 12px 18px 0;
  overflow: hidden;
  background: var(--el-fill-color-light);
  border: 1px solid var(--vi-border);
  border-radius: 7px;
}

.assist-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 14px;
  cursor: pointer;
}

.assist-summary:hover {
  background: var(--el-fill-color);
}

.assist-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
  font-size: 12.5px;
}

.assist-item {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  color: var(--vi-ink-2);
}

.assist-sep {
  color: var(--vi-border);
}

.assist-warn {
  color: var(--ca-warning);
}

.assist-ok {
  color: var(--ca-success);
}

.toggle-link {
  font-size: 12px;
  font-weight: 500;
  color: var(--ca-blue);
  cursor: pointer;
}

.assist-detail {
  display: none;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
  padding: 12px 14px;
  background: var(--ca-card);
  border-top: 1px solid var(--vi-border);
}

.assist-detail.open {
  display: grid;
}

.assist-box {
  min-width: 0;
  padding: 10px 12px;
  font-size: 12px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--vi-border);
  border-radius: 6px;
}

.assist-box-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  font-weight: 600;
  color: var(--vi-ink-1);
}

.assist-box-time {
  font-size: 11px;
  font-weight: 400;
  color: var(--ca-text-muted);
}

.assist-summary-text {
  color: var(--vi-ink-2);
}

.assist-muted {
  margin-top: 4px;
  color: var(--ca-text-muted);
}

.diff-line {
  padding: 4px 7px;
  margin-top: 5px;
  font-size: 12px;
  color: var(--brand-orange-ink);
  background: var(--vi-primary-soft);
  border-left: 3px solid var(--vi-brand-orange);
  border-radius: 3px;
}

/* 四类指标分组主表 */
.indicators-stage {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 14px 18px 20px;
}

.indicators-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
}

.indicators-hint {
  font-size: 12px;
  color: var(--ca-text-muted);
}

.group-card {
  overflow: hidden;
  background: var(--ca-card);
  border: 1px solid var(--ca-border);
  border-radius: 8px;
}

.group-header {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 14px;
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--ca-border);
}

.group-title {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  font-size: 13px;
  font-weight: 600;
  color: var(--vi-ink-1);
}

.group-hint {
  font-size: 11.5px;
  font-weight: 400;
  color: var(--vi-ink-3);
}

.group-weight {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--ca-teal);
}

.table-wrap {
  overflow-x: auto;
}

.group-empty {
  padding: 16px;
  font-size: 12px;
  color: var(--ca-text-muted);
  text-align: center;
}

.approval-group-table :deep(.el-table) {
  --el-table-border-color: transparent;
  --el-table-row-hover-bg-color: var(--el-fill-color-light);

  font-size: 12.5px;
  color: var(--vi-ink-1);
  background: transparent;
}

.approval-group-table :deep(.el-table__inner-wrapper::before) {
  display: none;
}

.approval-group-table :deep(.cell) {
  padding: 0;
}

.approval-group-table :deep(th.el-table__cell) {
  padding: 9px 10px;
  font-size: 12px;
  font-weight: 600;
  color: var(--vi-ink-2);
  white-space: nowrap;
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--ca-border);
}

.approval-group-table :deep(td.el-table__cell) {
  padding: 10px;
  vertical-align: top;
  background: var(--ca-card);
  border-bottom: 1px solid var(--el-fill-color);
}

.approval-group-table :deep(.el-table__row.row-edited td.el-table__cell) {
  background: var(--vi-primary-soft);
}

.approval-group-table :deep(.el-table__row:hover td.el-table__cell) {
  background: var(--el-fill-color-light);
}

.approval-group-table :deep(.el-table__row.row-edited:hover td.el-table__cell) {
  background: var(--brand-orange-soft);
}

.inline-input,
.inline-select,
.inline-textarea {
  width: 100%;
  padding: 5px 7px;
  font-family: inherit;
  font-size: 12.5px;
  color: var(--vi-ink-1);
  outline: none;
  background: var(--ca-card);
  border: 1px solid var(--vi-border);
  border-radius: 5px;
}

.inline-input:focus,
.inline-select:focus,
.inline-textarea:focus {
  border-color: var(--ca-primary);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--vi-brand-orange) 12%, transparent);
}

.inline-textarea {
  min-height: 46px;
  resize: vertical;
}

.inline-select {
  height: 29px;
  padding: 4px;
}

.weight-input {
  font-weight: 600;
  text-align: right;
}

.locked-text {
  font-weight: 600;
  color: var(--vi-ink-1);
}

.cell-plain {
  color: var(--vi-ink-2);
}

.cell-strong {
  color: var(--vi-ink-1);
}

.op-muted {
  margin-left: 4px;
  font-size: 11px;
  color: var(--ca-text-muted);
}

.lock-badge {
  display: inline-block;
  padding: 1px 6px;
  margin-left: 4px;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--ca-purple);
  background: var(--ca-purple-soft);
  border-radius: 4px;
}

.edited-badge {
  display: inline-block;
  padding: 1px 6px;
  margin-top: 4px;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--ca-warning);
  background: var(--ca-warning-soft);
  border-radius: 4px;
}

.item-note {
  padding: 3px 6px;
  margin-top: 4px;
  font-size: 11.5px;
  color: var(--ca-warning);
  background: var(--vi-primary-soft);
  border-radius: 4px;
}

.tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
  border-radius: 4px;
}

.tag-purple {
  color: var(--ca-purple);
  background: var(--ca-purple-soft);
}

.tag-orange {
  color: var(--brand-orange-ink);
  background: var(--vi-primary-soft);
}

.tag-blue {
  color: var(--ca-blue);
  background: var(--ca-blue-soft);
}

.tag-teal {
  color: var(--ca-teal);
  background: var(--ca-teal-soft);
}

.tag-green {
  color: var(--ca-success);
  background: var(--ca-success-soft);
}

.tag-red {
  color: var(--ca-danger);
  background: var(--ca-danger-soft);
}

.tag-gray {
  color: var(--vi-ink-2);
  background: var(--el-fill-color);
}

.legacy-alert {
  padding: 8px 12px;
  font-size: 12px;
  color: var(--ca-warning);
  background: var(--ca-warning-soft);
  border: 1px solid var(--brand-orange-soft);
  border-radius: 6px;
}

/* 吸底紧凑审批决策栏 */
.sticky-decision-bar {
  flex: none;
  padding: 10px 22px;
  background: var(--ca-card);
  border-top: 1px solid var(--vi-border);
  box-shadow: 0 -4px 16px rgb(0 0 0 / 8%);
}

.coo-actions {
  display: flex;
  justify-content: flex-end;
}

.sticky-inner {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: center;
}

.weight-indicator {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 13px;
  font-weight: 700;
  white-space: nowrap;
}

.weight-value {
  font-size: 16px;
}

.weight-value.is-ok {
  color: var(--ca-success);
}

.weight-value.is-bad {
  color: var(--ca-danger);
}

.opinion-wrap {
  display: flex;
  flex: 1;
  gap: 8px;
  align-items: center;
  min-width: 260px;
}

.opinion-input {
  flex: 1;
  height: 36px;
  padding: 7px 11px;
  font-family: inherit;
  font-size: 13px;
  color: var(--ca-text);
  resize: none;
  outline: none;
  background: var(--ca-card);
  border: 1px solid var(--vi-border);
  border-radius: 6px;
  transition: height 0.15s;
}

.opinion-input:focus {
  height: 68px;
  border-color: var(--ca-primary);
}

.decision-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  white-space: nowrap;
}

/* 弹窗内容 */
.rule-modal-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.rule-row {
  padding: 10px 12px;
  font-size: 13px;
  font-weight: 600;
  border-radius: 6px;
}

.rule-row.is-ok {
  color: var(--ca-success);
  background: var(--ca-success-soft);
}

.rule-row.is-bad {
  color: var(--ca-danger);
  background: var(--ca-danger-soft);
}

.rule-row.is-warn {
  font-weight: 400;
  color: var(--brand-orange-ink);
  background: var(--vi-primary-soft);
}

.note-textarea {
  width: 100%;
  min-height: 90px;
  resize: vertical;
}

.modal-footer-inner {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

/* 弹窗通过 Teleport 挂到 body：用全局选择器贴近 1217 原型样式 */
:global(.approval-rule-dialog),
:global(.approval-note-dialog) {
  overflow: hidden;
  border-radius: 10px;
}

:global(.approval-rule-dialog .core-overlay-dialog__actions .core-overlay-icon-btn:first-child),
:global(.approval-note-dialog .core-overlay-dialog__actions .core-overlay-icon-btn:first-child) {
  display: none;
}

:global(.approval-rule-dialog .el-dialog__header),
:global(.approval-note-dialog .el-dialog__header) {
  padding: 14px 18px;
  margin-right: 0;
  border-bottom: 1px solid var(--vi-border);
}

:global(.approval-rule-dialog .el-dialog__body),
:global(.approval-note-dialog .el-dialog__body) {
  padding: 16px 18px;
}

:global(.approval-rule-dialog .el-dialog__footer),
:global(.approval-note-dialog .el-dialog__footer) {
  padding: 11px 18px;
  background: var(--el-fill-color-light);
  border-top: 1px solid var(--vi-border);
}

@media (width <= 1080px) {
  .stats-strip {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (width <= 900px) {
  .assist-detail.open {
    grid-template-columns: 1fr;
  }
}
</style>
