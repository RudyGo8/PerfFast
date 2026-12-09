<!--
  组织绩效汇总（P8）：完整汇总表 + 结果校验 + 部门详情 + 并行核定 + 冻结/归档 + 历史版本。
  两套尺度并存：0-100 分列保留 2 位小数，1.0~1.15 系数列保留 4 位小数；
  计算链 ①~⑤ 由后端重算，前端只读；人工口径通过校准提交「值 + 原因」。
-->
<template>
  <div class="fa-full-height flex flex-col">
    <FaSearchBar
      :items="searchItems"
      :span="4"
      :show-search="false"
      :show-reset="false"
      class="shrink-0"
    >
      <template #period>
        <ElSelect
          v-model="periodCode"
          class="w-full"
          :placeholder="t('module_perf.perfSummary.filterPeriod')"
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in periods"
            :key="item.period_code"
            :label="item.name || item.period_code"
            :value="item.period_code"
          />
        </ElSelect>
      </template>
      <template #orgType>
        <ElSelect
          v-model="orgType"
          class="w-full"
          :placeholder="t('module_perf.perfSummary.filterDeptType')"
        >
          <ElOption
            v-for="item in ORG_TYPE_OPTIONS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </template>
      <template #status>
        <ElSelect
          v-model="statusFilter"
          class="w-full"
          :placeholder="t('module_perf.perfSummary.filterStatus')"
        >
          <ElOption
            v-for="item in statusOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </template>
      <template #pbc>
        <ElSelect
          v-model="pbcFilter"
          class="w-full"
          :placeholder="t('module_perf.perfSummary.filterPbc')"
        >
          <ElOption
            v-for="item in pbcOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </template>
      <template #keyword>
        <ElInput
          v-model="keyword"
          class="w-full"
          clearable
          :placeholder="t('module_perf.perfSummary.searchPlaceholder')"
          @keyup.enter="loadAll"
          @clear="loadAll"
        >
          <template #prefix
            ><ElIcon><Search /></ElIcon
          ></template>
        </ElInput>
      </template>
      <template #actions>
        <ElTooltip :content="t('module_perf.perfSummary.desc')" placement="top">
          <ElButton link :icon="QuestionFilled" :aria-label="t('module_perf.perfSummary.title')" />
        </ElTooltip>
        <ElButton
          v-if="checkPerm('module_perf:review:query')"
          plain
          :icon="DataAnalysis"
          @click="insightVisible = true"
        >
          {{ t("module_perf.insightAi.open") }}
        </ElButton>
        <ElButton :icon="Refresh" :loading="loading" @click="loadAll">{{
          t("module_perf.pageState.refresh")
        }}</ElButton>
      </template>
    </FaSearchBar>

    <div class="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
      <ElCard class="fa-card-xs mt-0" shadow="never">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.total") }}
        </div>
        <div class="mt-1 text-2xl font-bold">{{ totalCount }}</div>
      </ElCard>
      <ElCard class="fa-card-xs mt-0" shadow="never">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.evaluated") }}
        </div>
        <div class="mt-1 text-2xl font-bold text-[var(--el-color-success)]">
          {{ evaluatedCount }}
        </div>
      </ElCard>
      <ElCard class="fa-card-xs mt-0" shadow="never">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.pending") }}
        </div>
        <div class="mt-1 text-2xl font-bold text-[var(--el-color-warning)]">{{ pendingCount }}</div>
      </ElCard>
      <ElCard class="fa-card-xs mt-0" shadow="never">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.archivedCard") }}
        </div>
        <div class="mt-1 text-2xl font-bold text-[var(--el-color-primary)]">
          {{ archivedCount }}
        </div>
      </ElCard>
      <ElCard
        v-for="item in pbcCards.slice(0, 3)"
        :key="item.grade"
        class="fa-card-xs mt-0"
        shadow="never"
      >
        <div class="flex items-center justify-between">
          <ElTag :type="pbcTagType(item.grade)" effect="dark" size="small">{{ item.grade }}</ElTag>
          <span class="text-xs text-(--el-text-color-secondary)"
            >{{ formatNumber(item.percent) }}%</span
          >
        </div>
        <div class="mt-1 text-2xl font-bold">{{ item.count }}</div>
      </ElCard>
      <ElCard class="fa-card-xs mt-0" shadow="never">
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.anomalies") }}
        </div>
        <div class="mt-1 flex items-baseline gap-1">
          <span class="text-2xl font-bold text-[var(--el-color-danger)]">{{
            validation?.error_count ?? 0
          }}</span>
          <span class="text-xs text-(--el-text-color-secondary)"
            >/ {{ validation?.warning_count ?? 0 }}</span
          >
        </div>
      </ElCard>
    </div>

    <ElAlert
      v-if="validation && validation.error_count + validation.warning_count > 0"
      class="mt-3 shrink-0"
      type="warning"
      :closable="false"
      show-icon
    >
      <template #title>
        {{
          t("module_perf.perfSummary.validationSummary", {
            error: validation.error_count,
            warning: validation.warning_count,
          })
        }}
        <ElButton link type="primary" size="small" class="ml-2" @click="openValidation">
          {{ t("module_perf.perfSummary.viewIssues") }}
        </ElButton>
      </template>
    </ElAlert>

    <ElCard class="fa-table-card mt-3 min-h-0 flex-1">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <b>{{ t("module_perf.perfSummary.tableTitle") }}</b>
            <span class="text-xs text-(--el-text-color-secondary)">{{
              t("module_perf.perfSummary.tableHint")
            }}</span>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <ElButton plain :icon="CircleCheck" :loading="validating" @click="openValidation">{{
              t("module_perf.perfSummary.validate")
            }}</ElButton>
            <ElButton
              v-hasPerm="'module_perf:review:calibrate'"
              plain
              type="primary"
              :loading="recalculating"
              @click="handleRecalculate"
            >
              {{ t("module_perf.perfSummary.recalculate") }}
            </ElButton>
            <ElButton
              v-hasPerm="'module_perf:review:calibrate'"
              type="primary"
              plain
              :loading="confirming"
              @click="openConfirm('coo')"
            >
              {{ t("module_perf.perfSummary.cooReview") }}
            </ElButton>
            <ElButton
              v-hasPerm="'module_perf:review:archive'"
              type="primary"
              :loading="confirming"
              @click="openConfirm('ceo')"
            >
              {{ t("module_perf.perfSummary.ceoReview") }}
            </ElButton>
            <ElButton
              v-hasPerm="'module_perf:review:archive'"
              type="danger"
              plain
              :loading="archiving"
              @click="openConfirm('archive')"
            >
              {{ t("module_perf.perfSummary.archive") }}
            </ElButton>
            <ElButton plain :icon="Clock" @click="openHistory">{{
              t("module_perf.perfSummary.history")
            }}</ElButton>
          </div>
        </div>
      </template>
      <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
        <ElAlert v-if="error" type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">{{
            t("module_perf.pageState.retry")
          }}</ElButton>
        </ElAlert>
        <ElEmpty
          v-else-if="!loading && list.length === 0"
          :image-size="80"
          :description="t('module_perf.perfSummary.empty')"
        />
        <ElTable v-else :data="list" class="w-full" @row-dblclick="openDetail">
          <ElTableColumn :label="t('module_perf.perfSummary.groupBase')" align="center">
            <ElTableColumn
              prop="dept_name"
              v-if="fieldVisible('deptName')"
              :label="t('module_perf.perfSummary.col.dept')"
              min-width="150"
              fixed="left"
            />
            <ElTableColumn
              prop="head_name"
              v-if="fieldVisible('deptHead')"
              :label="t('module_perf.perfSummary.col.assessee')"
              width="96"
            />
            <ElTableColumn
              prop="org_type"
              :label="t('module_perf.perfSummary.col.deptType')"
              width="112"
            />
            <ElTableColumn
              prop="org_score_range"
              :label="t('module_perf.perfSummary.col.range')"
              width="96"
            />
          </ElTableColumn>

          <ElTableColumn :label="t('module_perf.perfSummary.groupScore')" align="center">
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.contractScore')"
              width="112"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.contract_final_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.initialRank')"
              width="80"
              align="center"
            >
              <template #default="{ row }">{{ row.initial_rank ?? "—" }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.noTeamScore')"
              width="118"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.no_team_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.noTeamRank')"
              width="86"
              align="center"
            >
              <template #default="{ row }">{{ row.no_team_rank ?? "—" }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.goalScore')"
              width="104"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.goal_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.teamScore')"
              width="104"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.team_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.aiScore')"
              width="96"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.ai_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.overallAvg')"
              width="112"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.overall_avg_score) }}</template>
            </ElTableColumn>
          </ElTableColumn>

          <ElTableColumn :label="t('module_perf.perfSummary.groupChain')" align="center">
            <ElTableColumn
              v-if="fieldVisible('compositeScore')"
              :label="t('module_perf.perfSummary.col.comprehensive')"
              width="104"
              align="right"
            >
              <template #default="{ row }"
                ><b>{{ scoreCell(row, row.comprehensive_score) }}</b></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.leveling')"
              width="100"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.performance_leveling) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.accelerated')"
              width="104"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.accelerated_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.emtAdjust')"
              width="96"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.emt_adjust)">{{
                  signedCell(row, row.emt_adjust)
                }}</span></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.teamAdjust')"
              width="96"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.team_adjust)">{{
                  signedCell(row, row.team_adjust)
                }}</span></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.aiAdjust')"
              width="92"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.ai_adjust)">{{
                  signedCell(row, row.ai_adjust)
                }}</span></template
              >
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.cooTotal')"
              width="112"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.coo_total_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.cooFinalScore')"
              width="122"
              align="right"
            >
              <template #default="{ row }">{{ scoreCell(row, row.coo_final_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.cooFinalAdjusted')"
              width="120"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.coo_final_adjusted) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.cooCapped')"
              width="112"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.coo_capped_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.orgDirect')"
              width="112"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.org_direct_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.orgCalibrated')"
              width="120"
              align="right"
            >
              <template #default="{ row }">{{ coefCell(row, row.org_calibrated_score) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.ceoAdjust')"
              width="96"
              align="right"
            >
              <template #default="{ row }"
                ><span :class="signedClass(row.ceo_adjust)">{{
                  signedCell(row, row.ceo_adjust)
                }}</span></template
              >
            </ElTableColumn>
          </ElTableColumn>

          <ElTableColumn :label="t('module_perf.perfSummary.groupGrade')" align="center">
            <ElTableColumn
              v-if="fieldVisible('finalScore')"
              :label="t('module_perf.perfSummary.col.final')"
              width="112"
              align="right"
            >
              <template #default="{ row }"
                ><b class="text-(--el-color-primary)">{{
                  coefCell(row, row.final_score)
                }}</b></template
              >
            </ElTableColumn>
            <ElTableColumn
              v-if="fieldVisible('finalScore')"
              :label="t('module_perf.perfSummary.col.pbc')"
              width="86"
              align="center"
            >
              <template #default="{ row }">
                <ElTag
                  v-if="row.pbc_grade"
                  :type="pbcTagType(row.pbc_grade)"
                  size="small"
                  effect="dark"
                  >{{ row.pbc_grade }}</ElTag
                >
                <span v-else>—</span>
              </template>
            </ElTableColumn>
            <ElTableColumn
              v-if="fieldVisible('ranking')"
              :label="t('module_perf.perfSummary.col.rank')"
              width="70"
              align="center"
            >
              <template #default="{ row }">{{ row.rank ?? "—" }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.snapshotVersion')"
              width="86"
              align="center"
            >
              <template #default="{ row }">
                <ElTag v-if="row.snapshot_version" size="small" effect="plain"
                  >V{{ row.snapshot_version }}</ElTag
                >
                <span v-else>—</span>
              </template>
            </ElTableColumn>
          </ElTableColumn>

          <ElTableColumn
            :label="t('module_perf.perfSummary.col.confirm')"
            width="150"
            align="center"
          >
            <template #default="{ row }">
              <div class="flex flex-col items-center gap-1">
                <ElTag :type="row.coo_confirmed ? 'success' : 'info'" size="small" effect="plain">
                  COO
                  {{
                    row.coo_confirmed
                      ? t("module_perf.perfSummary.confirmed")
                      : t("module_perf.perfSummary.unconfirmed")
                  }}
                </ElTag>
                <ElTag :type="row.ceo_confirmed ? 'success' : 'info'" size="small" effect="plain">
                  CEO
                  {{
                    row.ceo_confirmed
                      ? t("module_perf.perfSummary.confirmed")
                      : t("module_perf.perfSummary.unconfirmed")
                  }}
                </ElTag>
              </div>
            </template>
          </ElTableColumn>

          <ElTableColumn
            :label="t('module_perf.perfSummary.col.status')"
            width="104"
            align="center"
          >
            <template #default="{ row }">
              <ElTag :type="statusTagType(row.status)" size="small" effect="plain">{{
                t(STATUS_KEYS[row.status as string] ?? "module_perf.perfSummary.status.calculating")
              }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn
            v-if="fieldVisible('specialNote')"
            :label="t('module_perf.perfSummary.col.note')"
            min-width="160"
            show-overflow-tooltip
          >
            <template #default="{ row }">{{ row.special_note || "—" }}</template>
          </ElTableColumn>

          <ElTableColumn
            :label="t('module_perf.perfSummary.col.action')"
            width="210"
            fixed="right"
            align="center"
          >
            <template #default="{ row }">
              <ElButton link type="primary" size="small" @click="openDetail(row)">
                {{ t("module_perf.perfSummary.detailAction") }}
              </ElButton>
              <ElButton
                v-hasPerm="'module_perf:review:calibrate'"
                link
                type="primary"
                size="small"
                :disabled="
                  row.archived ||
                  row.evaluated === false ||
                  !fieldEditable('finalScore') ||
                  !fieldEditable('specialNote')
                "
                @click="openCalibrate(row)"
              >
                {{ t("module_perf.perfSummary.calibrate") }}
              </ElButton>
              <ElButton
                v-hasPerm="'module_perf:review:calibrate'"
                link
                type="warning"
                size="small"
                :disabled="row.archived || row.evaluated === false"
                @click="openFreeze(row)"
              >
                {{ t("module_perf.perfSummary.freeze") }}
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </ElScrollbar>
    </ElCard>

    <!-- 部门绩效详情 -->
    <FaDrawer
      v-model="detailVisible"
      :title="`${t('module_perf.perfSummary.detailTitle')} — ${detail?.summary.dept_name ?? ''}`"
      size="min(880px, 100vw)"
    >
      <div v-loading="detailLoading" class="space-y-4">
        <template v-if="detail">
          <div class="flex flex-wrap items-center gap-2">
            <ElTag :type="statusTagType(detail.summary.status)" effect="dark" size="small">
              {{
                t(
                  STATUS_KEYS[detail.summary.status as string] ??
                    "module_perf.perfSummary.status.calculating"
                )
              }}
            </ElTag>
            <ElTag
              v-if="detail.summary.pbc_grade"
              :type="pbcTagType(detail.summary.pbc_grade)"
              effect="dark"
              size="small"
            >
              PBC {{ detail.summary.pbc_grade }}
            </ElTag>
            <ElTag
              :type="detail.summary.coo_confirmed ? 'success' : 'info'"
              size="small"
              effect="plain"
            >
              COO
              {{
                detail.summary.coo_confirmed
                  ? t("module_perf.perfSummary.confirmed")
                  : t("module_perf.perfSummary.unconfirmed")
              }}
            </ElTag>
            <ElTag
              :type="detail.summary.ceo_confirmed ? 'success' : 'info'"
              size="small"
              effect="plain"
            >
              CEO
              {{
                detail.summary.ceo_confirmed
                  ? t("module_perf.perfSummary.confirmed")
                  : t("module_perf.perfSummary.unconfirmed")
              }}
            </ElTag>
            <ElTag v-if="detail.summary.snapshot_version" size="small" effect="plain">
              V{{ detail.summary.snapshot_version }}
            </ElTag>
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.perfSummary.ruleState") }}:
              {{
                detail.rule_configured
                  ? t("module_perf.perfSummary.ruleReady")
                  : t("module_perf.perfSummary.ruleMissing")
              }}
            </span>
          </div>

          <ElDescriptions :column="3" border size="small">
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.dept')">{{
              detail.summary.dept_name
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.assessee')">{{
              detail.summary.head_name || "—"
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.deptType')">{{
              detail.summary.org_type || "—"
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.contractScore')">{{
              formatScore(detail.summary.contract_final_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.noTeamScore')">{{
              formatScore(detail.summary.no_team_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.comprehensive')">{{
              formatScore(detail.summary.comprehensive_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.leveling')">{{
              formatCoefficient(detail.summary.performance_leveling)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.accelerated')">{{
              formatCoefficient(detail.summary.accelerated_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.cooTotal')">{{
              formatCoefficient(detail.summary.coo_total_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.cooFinalScore')">{{
              formatScore(detail.summary.coo_final_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.orgDirect')">{{
              formatCoefficient(detail.summary.org_direct_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.final')">{{
              formatCoefficient(detail.summary.final_score)
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.rank')">{{
              detail.summary.rank ?? "—"
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.pbc')">{{
              detail.summary.pbc_grade ?? "—"
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.range')">{{
              detail.summary.org_score_range || "—"
            }}</ElDescriptionsItem>
          </ElDescriptions>
          <div
            v-if="detail.summary.special_note"
            class="rounded-md bg-(--el-fill-color-lighter) p-3 text-xs"
          >
            {{ t("module_perf.perfSummary.specialNote") }}: {{ detail.summary.special_note }}
          </div>

          <ElCard shadow="never" class="fa-card-xs">
            <template #header
              ><b>{{ t("module_perf.perfSummary.contractLink") }}</b></template
            >
            <ElDescriptions v-if="detail.contract" :column="3" size="small" border>
              <ElDescriptionsItem :label="t('module_perf.perfSummary.contractNo')"
                >#{{ detail.contract.id }}</ElDescriptionsItem
              >
              <ElDescriptionsItem :label="t('module_perf.perfSummary.contractVersion')"
                >V{{ detail.contract.version_no }}</ElDescriptionsItem
              >
              <ElDescriptionsItem :label="t('module_perf.perfSummary.contractStatus')"
                >{{ detail.contract.approval_status }} /
                {{ detail.contract.sign_status }}</ElDescriptionsItem
              >
              <ElDescriptionsItem :label="t('module_perf.perfSummary.contractOwner')">{{
                detail.contract.owner_name || "—"
              }}</ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.perfSummary.contractEmt')">{{
                detail.contract.emt_name || "—"
              }}</ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.perfSummary.contractWeight')"
                >{{ formatScore(detail.contract.total_weight) }}%</ElDescriptionsItem
              >
            </ElDescriptions>
            <ElEmpty
              v-else
              :image-size="60"
              :description="t('module_perf.perfSummary.noContract')"
            />
          </ElCard>

          <ElCard shadow="never" class="fa-card-xs">
            <template #header
              ><b>{{ t("module_perf.perfSummary.evaluationLink") }}</b></template
            >
            <ElAlert
              v-if="detail.restricted"
              type="info"
              :closable="false"
              :title="t('module_perf.perfSummary.restricted')"
            />
            <template v-else-if="detail.evaluation">
              <div class="mb-3 grid grid-cols-1 gap-2 md:grid-cols-2">
                <div class="rounded-md bg-(--el-fill-color-lighter) p-3 text-xs">
                  <div class="mb-1 font-bold">{{ t("module_perf.perfSummary.scoreReview") }}</div>
                  <div v-if="detail.evaluation.score_review">
                    {{ t("module_perf.perfSummary.scoreReviewState") }}:
                    {{ detail.evaluation.score_review.status }} ·
                    {{ t("module_perf.perfSummary.col.contractScore") }}:
                    {{ formatScore(detail.evaluation.score_review.final_score) }}
                  </div>
                  <div v-else>—</div>
                </div>
                <div class="rounded-md bg-(--el-fill-color-lighter) p-3 text-xs">
                  <div class="mb-1 font-bold">{{ t("module_perf.perfSummary.presentation") }}</div>
                  <div v-if="detail.evaluation.presentation">
                    {{ t("module_perf.perfSummary.col.goalScore") }}:
                    {{ formatScore(detail.evaluation.presentation.goal_trimmed_score) }} ·
                    {{ t("module_perf.perfSummary.col.teamScore") }}:
                    {{ formatScore(detail.evaluation.presentation.team_trimmed_score) }} ·
                    {{ t("module_perf.perfSummary.col.aiScore") }}:
                    {{ formatScore(detail.evaluation.presentation.ai_trimmed_score) }}
                  </div>
                  <div v-else>—</div>
                </div>
              </div>
              <ElTable :data="detail.evaluation.items">
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.perfSummary.indicator.name')"
                  min-width="160"
                  show-overflow-tooltip
                />
                <ElTableColumn
                  prop="index_type"
                  :label="t('module_perf.perfSummary.indicator.type')"
                  width="110"
                />
                <ElTableColumn
                  :label="t('module_perf.perfSummary.indicator.weight')"
                  width="90"
                  align="right"
                >
                  <template #default="{ row }">{{ formatScore(row.weight) }}</template>
                </ElTableColumn>
                <ElTableColumn
                  :label="t('module_perf.perfSummary.indicator.cap')"
                  width="90"
                  align="right"
                >
                  <template #default="{ row }">{{
                    row.cap_score == null ? "—" : formatScore(row.cap_score)
                  }}</template>
                </ElTableColumn>
                <ElTableColumn
                  :label="t('module_perf.perfSummary.indicator.base')"
                  width="90"
                  align="right"
                >
                  <template #default="{ row }">{{
                    row.review_score == null ? "—" : formatScore(row.review_score)
                  }}</template>
                </ElTableColumn>
                <ElTableColumn
                  :label="t('module_perf.perfSummary.indicator.adjust')"
                  width="90"
                  align="right"
                >
                  <template #default="{ row }">{{ signed(row.review_adjust_score) }}</template>
                </ElTableColumn>
                <ElTableColumn
                  :label="t('module_perf.perfSummary.indicator.final')"
                  width="90"
                  align="right"
                >
                  <template #default="{ row }">
                    <b>{{
                      row.review_final_score == null ? "—" : formatScore(row.review_final_score)
                    }}</b>
                  </template>
                </ElTableColumn>
                <ElTableColumn
                  prop="review_comment"
                  :label="t('module_perf.perfSummary.indicator.reason')"
                  min-width="140"
                  show-overflow-tooltip
                />
              </ElTable>
            </template>
            <ElEmpty
              v-else
              :image-size="60"
              :description="t('module_perf.perfSummary.noEvaluation')"
            />
          </ElCard>

          <ElCard shadow="never" class="fa-card-xs">
            <template #header>
              <div class="flex items-center justify-between">
                <b>{{ t("module_perf.perfSummary.validationTitle") }}</b>
                <ElTag
                  :type="detail.anomalies.length ? 'warning' : 'success'"
                  size="small"
                  effect="plain"
                >
                  {{ detail.anomalies.length }}
                </ElTag>
              </div>
            </template>
            <ElEmpty
              v-if="!detail.anomalies.length"
              :image-size="60"
              :description="t('module_perf.perfSummary.noIssues')"
            />
            <div v-else class="space-y-2">
              <div
                v-for="item in detail.anomalies"
                :key="item.code + (item.field ?? '')"
                class="flex items-start gap-2 text-xs"
              >
                <ElTag
                  :type="item.severity === 'error' ? 'danger' : 'warning'"
                  size="small"
                  effect="dark"
                >
                  {{
                    item.severity === "error"
                      ? t("module_perf.perfSummary.severityError")
                      : t("module_perf.perfSummary.severityWarning")
                  }}
                </ElTag>
                <span>{{ item.message }}</span>
              </div>
            </div>
          </ElCard>

          <ElCard shadow="never" class="fa-card-xs">
            <template #header
              ><b>{{ t("module_perf.perfSummary.versions") }}</b></template
            >
            <ElEmpty
              v-if="!detail.versions.length"
              :image-size="60"
              :description="t('module_perf.perfSummary.noVersions')"
            />
            <ElTable v-else :data="detail.versions">
              <ElTableColumn
                :label="t('module_perf.perfSummary.version')"
                width="80"
                align="center"
              >
                <template #default="{ row }">V{{ row.version }}</template>
              </ElTableColumn>
              <ElTableColumn :label="t('module_perf.perfSummary.kind')" width="110">
                <template #default="{ row }">{{ kindLabel(row.kind) }}</template>
              </ElTableColumn>
              <ElTableColumn
                prop="operator_name"
                :label="t('module_perf.perfSummary.operator')"
                width="110"
              />
              <ElTableColumn :label="t('module_perf.perfSummary.frozenAt')" min-width="150">
                <template #default="{ row }">{{ row.frozen_at ?? "—" }}</template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.perfSummary.col.action')"
                width="90"
                align="center"
              >
                <template #default="{ row }">
                  <ElButton link type="primary" size="small" @click="viewSnapshot(row.id)">{{
                    t("module_perf.perfSummary.viewSnapshot")
                  }}</ElButton>
                </template>
              </ElTableColumn>
            </ElTable>
          </ElCard>
        </template>
      </div>
    </FaDrawer>

    <!-- 校验明细 -->
    <FaDrawer
      v-model="validationVisible"
      :title="t('module_perf.perfSummary.validationTitle')"
      size="min(720px, 100vw)"
    >
      <div class="mb-3 flex items-center gap-2 text-sm">
        <ElTag type="danger" effect="dark"
          >{{ validation?.error_count ?? 0 }}
          {{ t("module_perf.perfSummary.severityError") }}</ElTag
        >
        <ElTag type="warning" effect="dark"
          >{{ validation?.warning_count ?? 0 }}
          {{ t("module_perf.perfSummary.severityWarning") }}</ElTag
        >
        <span class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.perfSummary.checkedCount", { count: validation?.checked_count ?? 0 }) }}
        </span>
      </div>
      <ElEmpty
        v-if="!validation || validation.items.length === 0"
        :image-size="60"
        :description="t('module_perf.perfSummary.noIssues')"
      />
      <ElTable v-else :data="validation.items" max-height="70vh">
        <ElTableColumn :label="t('module_perf.perfSummary.severity')" width="90" align="center">
          <template #default="{ row }">
            <ElTag
              :type="row.severity === 'error' ? 'danger' : 'warning'"
              size="small"
              effect="dark"
            >
              {{
                row.severity === "error"
                  ? t("module_perf.perfSummary.severityError")
                  : t("module_perf.perfSummary.severityWarning")
              }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn
          prop="dept_name"
          :label="t('module_perf.perfSummary.col.dept')"
          width="130"
        />
        <ElTableColumn
          prop="message"
          :label="t('module_perf.perfSummary.issueMessage')"
          min-width="240"
        />
        <ElTableColumn prop="code" :label="t('module_perf.perfSummary.issueCode')" width="190" />
      </ElTable>
    </FaDrawer>

    <!-- 历史周期与版本 -->
    <FaDrawer
      v-model="historyVisible"
      :title="t('module_perf.perfSummary.history')"
      size="min(860px, 100vw)"
    >
      <div v-loading="historyLoading" class="space-y-4">
        <ElCard shadow="never" class="fa-card-xs">
          <template #header
            ><b>{{ t("module_perf.perfSummary.periodOverview") }}</b></template
          >
          <ElTable :data="periodOverview" max-height="320">
            <ElTableColumn
              prop="period_code"
              :label="t('module_perf.perfSummary.period')"
              width="90"
            />
            <ElTableColumn
              prop="period_name"
              :label="t('module_perf.perfSummary.periodName')"
              min-width="130"
            />
            <ElTableColumn :label="t('module_perf.perfSummary.total')" width="70" align="right">
              <template #default="{ row }">{{ row.total_count }}</template>
            </ElTableColumn>
            <ElTableColumn :label="t('module_perf.perfSummary.evaluated')" width="80" align="right">
              <template #default="{ row }">{{ row.evaluated_count }}</template>
            </ElTableColumn>
            <ElTableColumn :label="t('module_perf.perfSummary.pending')" width="80" align="right">
              <template #default="{ row }">{{ row.pending_count }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.archivedCard')"
              width="80"
              align="right"
            >
              <template #default="{ row }">{{ row.archived_count }}</template>
            </ElTableColumn>
            <ElTableColumn :label="t('module_perf.perfSummary.version')" width="80" align="center">
              <template #default="{ row }">{{
                row.latest_version ? `V${row.latest_version}` : "—"
              }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.action')"
              width="110"
              align="center"
            >
              <template #default="{ row }">
                <ElButton
                  link
                  type="primary"
                  size="small"
                  :disabled="row.period_code === periodCode"
                  @click="switchPeriod(row.period_code)"
                >
                  {{ t("module_perf.perfSummary.switchPeriod") }}
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </ElCard>

        <ElCard shadow="never" class="fa-card-xs">
          <template #header
            ><b>{{ t("module_perf.perfSummary.versions") }} · {{ periodCode }}</b></template
          >
          <ElEmpty
            v-if="!historyVersions.length"
            :image-size="60"
            :description="t('module_perf.perfSummary.noVersions')"
          />
          <ElTable v-else :data="historyVersions">
            <ElTableColumn :label="t('module_perf.perfSummary.version')" width="80" align="center">
              <template #default="{ row }">V{{ row.version }}</template>
            </ElTableColumn>
            <ElTableColumn :label="t('module_perf.perfSummary.kind')" width="110">
              <template #default="{ row }">{{ kindLabel(row.kind) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.frozenRows')"
              width="80"
              align="right"
            >
              <template #default="{ row }">{{ row.row_count }}</template>
            </ElTableColumn>
            <ElTableColumn
              prop="operator_name"
              :label="t('module_perf.perfSummary.operator')"
              width="110"
            />
            <ElTableColumn :label="t('module_perf.perfSummary.frozenAt')" min-width="150">
              <template #default="{ row }">{{ row.frozen_at ?? "—" }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.col.action')"
              width="90"
              align="center"
            >
              <template #default="{ row }">
                <ElButton link type="primary" size="small" @click="viewSnapshot(row.id)">{{
                  t("module_perf.perfSummary.viewSnapshot")
                }}</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </ElCard>
      </div>
    </FaDrawer>

    <!-- 冻结快照 -->
    <ElDialog
      v-model="snapshotVisible"
      :title="t('module_perf.perfSummary.snapshotTitle')"
      width="860px"
    >
      <div v-loading="snapshotLoading" class="max-h-[70vh] space-y-3 overflow-y-auto pr-1">
        <template v-if="snapshot">
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <ElTag effect="dark" size="small">V{{ snapshot.version }}</ElTag>
            <ElTag size="small" effect="plain">{{ kindLabel(snapshot.kind) }}</ElTag>
            <span
              >{{ t("module_perf.perfSummary.operator") }}:
              {{ snapshot.operator_name || "—" }}</span
            >
            <span
              >{{ t("module_perf.perfSummary.frozenAt") }}: {{ snapshot.frozen_at ?? "—" }}</span
            >
          </div>
          <div v-if="snapshot.note" class="rounded-md bg-(--el-fill-color-lighter) p-2 text-xs">
            {{ snapshot.note }}
          </div>
          <ElDescriptions :column="3" border size="small">
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.dept')">{{
              snap("dept_name")
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.assessee')">{{
              snap("head_name")
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.deptType')">{{
              snap("org_type")
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.contractScore')">{{
              formatScore(snap("contract_final_score"))
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.comprehensive')">{{
              formatScore(snap("comprehensive_score"))
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.final')">{{
              formatCoefficient(snap("final_score"))
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.pbc')">{{
              snap("pbc_grade") ?? "—"
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.rank')">{{
              snap("rank") ?? "—"
            }}</ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.perfSummary.col.status')">{{
              snapshot.status
            }}</ElDescriptionsItem>
          </ElDescriptions>
          <ElTable v-if="snapshotIndicators.length" :data="snapshotIndicators">
            <ElTableColumn
              prop="index_name"
              :label="t('module_perf.perfSummary.indicator.name')"
              min-width="150"
            />
            <ElTableColumn
              :label="t('module_perf.perfSummary.indicator.weight')"
              width="80"
              align="right"
            >
              <template #default="{ row }">{{ formatScore(row.weight) }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.indicator.base')"
              width="80"
              align="right"
            >
              <template #default="{ row }">{{
                row.review_score == null ? "—" : formatScore(row.review_score)
              }}</template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.perfSummary.indicator.final')"
              width="80"
              align="right"
            >
              <template #default="{ row }">
                {{ row.review_final_score == null ? "—" : formatScore(row.review_final_score) }}
              </template>
            </ElTableColumn>
          </ElTable>
          <div v-if="snapshot.anomalies.length" class="space-y-1">
            <div v-for="item in snapshot.anomalies" :key="item.code" class="text-xs">
              <ElTag
                :type="item.severity === 'error' ? 'danger' : 'warning'"
                size="small"
                effect="plain"
                >{{ item.code }}</ElTag
              >
              <span class="ml-2">{{ item.message }}</span>
            </div>
          </div>
        </template>
      </div>
    </ElDialog>

    <!-- 校准 -->
    <ElDialog
      v-model="calibrateVisible"
      :title="`${t('module_perf.perfSummary.calibrate')} — ${calibrateItem?.dept_name ?? ''}`"
      width="760px"
    >
      <div class="max-h-[65vh] space-y-3 overflow-y-auto pr-1">
        <div
          v-for="field in CALIBRATE_FIELDS"
          :key="field.key"
          class="grid grid-cols-1 items-center gap-2 md:grid-cols-[150px_140px_1fr]"
        >
          <span class="text-sm">{{ t(field.labelKey) }}</span>
          <ElInputNumber
            v-model="calibrateForm[field.key]"
            :step="0.01"
            :precision="field.precision ?? 2"
            size="small"
            controls-position="right"
            class="w-full"
          />
          <ElInput
            v-model="calibrateForm[field.reasonKey]"
            size="small"
            :placeholder="t('module_perf.perfSummary.reasonPlaceholder')"
          />
        </div>
        <div>
          <div class="mb-1 text-sm">{{ t("module_perf.perfSummary.specialNote") }}</div>
          <ElInput v-model="calibrateForm.special_note" type="textarea" :rows="3" />
        </div>
        <div
          class="rounded-md bg-(--el-fill-color-lighter) p-3 text-xs text-(--el-text-color-secondary)"
        >
          {{ t("module_perf.perfSummary.calibrateHint") }}
        </div>
      </div>
      <template #footer>
        <ElButton @click="calibrateVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="calibrating" @click="handleCalibrate">{{
          t("module_perf.perfSummary.saveCalibrate")
        }}</ElButton>
      </template>
    </ElDialog>

    <!-- 冻结 -->
    <ElDialog v-model="freezeVisible" :title="t('module_perf.perfSummary.freeze')" width="460px">
      <p class="mb-2 text-sm">
        {{ t("module_perf.perfSummary.freezeHint", { dept: freezeItem?.dept_name ?? "" }) }}
      </p>
      <ElInput
        v-model="freezeNote"
        type="textarea"
        :rows="3"
        :placeholder="t('module_perf.perfSummary.freezeNote')"
      />
      <template #footer>
        <ElButton @click="freezeVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="warning" :loading="freezing" @click="handleFreeze">{{
          t("module_perf.perfSummary.confirmFreeze")
        }}</ElButton>
      </template>
    </ElDialog>

    <!-- COO / CEO 核定 / 归档 -->
    <ElDialog v-model="confirmVisible" :title="confirmTitle" width="520px">
      <ElAlert
        v-if="confirmType === 'archive'"
        type="error"
        :closable="false"
        show-icon
        class="mb-3"
        :title="t('module_perf.perfSummary.archiveWarning')"
      />
      <p class="mb-2 text-sm text-(--el-text-color-secondary)">{{ confirmHint }}</p>
      <ElInput
        v-if="confirmType !== 'archive'"
        v-model="confirmRemark"
        type="textarea"
        :rows="3"
        :placeholder="t('module_perf.perfSummary.remarkPlaceholder')"
      />
      <template #footer>
        <ElButton @click="confirmVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          :type="confirmType === 'archive' ? 'danger' : 'primary'"
          :loading="confirming || archiving"
          @click="handleConfirm"
        >
          {{ t("module_perf.perfSummary.confirmAction") }}
        </ElButton>
      </template>
    </ElDialog>

    <PerfInsightAiDrawer v-model="insightVisible" :period-code="periodCode" />
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
import { checkPerm } from "@/utils/checkPerm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("perf_summary");

defineOptions({
  name: "ModulePerfPerfSummary",
  inheritAttrs: false,
});

import {
  CircleCheck,
  Clock,
  DataAnalysis,
  QuestionFilled,
  Refresh,
  Search,
} from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import PerfPerformanceAPI, {
  type PerfPerformanceDetail,
  type PerfPerformancePeriodOverview,
  type PerfSnapshotDetail,
  type PerfSummarySnapshotBrief,
  type PerfValidationReport,
} from "@/api/module_perf/performance";
import PerfReviewAPI, {
  type PbcGrade,
  type PerfSummaryItem,
  type PerfSummaryStats,
} from "@/api/module_perf/review";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const { periods, loading: optionsLoading, loadOptions, defaultPeriodCode } = useReviewOptions();
/** 筛选项只提供栅格所占宽度，控件本体由具名插槽渲染，沿用页面既有筛选状态。 */
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: "" },
  { key: "orgType", label: "" },
  { key: "status", label: "" },
  { key: "pbc", label: "" },
  { key: "keyword", label: "" },
]);

// 组织类型以真实汇总数据为准（dev 为「有战略指标-非经营体」等），固定三项只负责常见名称翻译
const ORG_TYPE_LABELS: Record<string, string> = {
  经营体: "module_perf.crossReview.tab.business",
  一级部门: "module_perf.crossReview.tab.firstLevel",
  特殊二级部门: "module_perf.crossReview.tab.specialSecond",
};
const ORG_TYPE_OPTIONS = computed(() => {
  const known = Object.keys(ORG_TYPE_LABELS);
  // 选项来自已见过的组织类型：列表被筛选后不能只剩当前类型，否则无法再切到别的类型
  const extra = seenOrgTypes.value.filter((value) => !known.includes(value));
  return [
    { value: "all", label: t("module_perf.perfSummary.filterAllOrg") },
    ...[...known, ...extra].map((value) => ({
      value,
      label: ORG_TYPE_LABELS[value] ? t(ORG_TYPE_LABELS[value]) : value,
    })),
  ];
});

const STATUS_KEYS: Record<string, string> = {
  rule_missing: "module_perf.perfSummary.status.ruleMissing",
  calculating: "module_perf.perfSummary.status.calculating",
  coo_reviewed: "module_perf.perfSummary.status.cooReviewed",
  ceo_reviewed: "module_perf.perfSummary.status.ceoReviewed",
  calibrated: "module_perf.perfSummary.status.calibrated",
  archived: "module_perf.perfSummary.status.archived",
  pending_evaluation: "module_perf.perfSummary.status.pendingEvaluation",
  not_evaluated: "module_perf.perfSummary.status.notEvaluated",
};

const CALIBRATE_FIELDS = [
  {
    key: "emt_adjust" as const,
    reasonKey: "emt_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.emtAdjust",
  },
  {
    key: "team_adjust" as const,
    reasonKey: "team_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.teamAdjust",
  },
  {
    key: "ai_adjust" as const,
    reasonKey: "ai_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.aiAdjust",
  },
  {
    key: "ceo_adjust" as const,
    reasonKey: "ceo_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.ceoAdjust",
  },
  {
    key: "coo_final_adjusted" as const,
    reasonKey: "coo_final_adjust_reason" as const,
    labelKey: "module_perf.perfSummary.col.cooFinalAdjusted",
    precision: 4,
  },
  {
    key: "org_calibrated_score" as const,
    reasonKey: "org_calibrated_reason" as const,
    labelKey: "module_perf.perfSummary.col.orgCalibrated",
    precision: 4,
  },
];

const periodCode = ref("");
const insightVisible = ref(false);
const orgType = ref("all");
const statusFilter = ref("all");
const pbcFilter = ref("all");
const keyword = ref("");
const list = ref<PerfSummaryItem[]>([]);
// 总数取列表接口的 total（未筛选时的部门数），不能用「已评价」统计口径，也不能被 100 条分页截断
const totalCount = ref(0);
const seenOrgTypes = ref<string[]>([]);
const stats = ref<PerfSummaryStats>();
const validation = ref<PerfValidationReport>();
const loading = ref(false);
const validating = ref(false);
const error = ref(false);
const recalculating = ref(false);
const archiving = ref(false);
const confirming = ref(false);
/** 初始化期间 periodCode 的赋值不应触发重复加载 */
let initialized = false;

function statusLabel(code: string) {
  return t(STATUS_KEYS[code] ?? "module_perf.perfSummary.status.calculating");
}

const statusOptions = computed(() => [
  { value: "all", label: t("module_perf.perfSummary.filterStatusAll") },
  { value: "not_evaluated", label: statusLabel("not_evaluated") },
  { value: "pending_evaluation", label: statusLabel("pending_evaluation") },
  { value: "rule_missing", label: statusLabel("rule_missing") },
  { value: "calculating", label: statusLabel("calculating") },
  { value: "coo_reviewed", label: statusLabel("coo_reviewed") },
  { value: "ceo_reviewed", label: statusLabel("ceo_reviewed") },
  { value: "calibrated", label: statusLabel("calibrated") },
  { value: "archived", label: statusLabel("archived") },
]);
const pbcOptions = computed(() => [
  { value: "all", label: t("module_perf.perfSummary.filterPbcAll") },
  ...(["A", "B+", "B", "C"] as const).map((grade) => ({ value: grade, label: grade })),
]);

const pbcCards = computed(() => stats.value?.pbc_distribution ?? []);
const evaluatedCount = computed(() => list.value.filter((item) => item.evaluated).length);
const pendingCount = computed(
  () =>
    list.value.filter(
      (item) => item.status === "not_evaluated" || item.status === "pending_evaluation"
    ).length
);
const archivedCount = computed(() => list.value.filter((item) => item.archived).length);

const detailVisible = ref(false);
const detailLoading = ref(false);
const detail = ref<PerfPerformanceDetail>();

const validationVisible = ref(false);

const historyVisible = ref(false);
const historyLoading = ref(false);
const periodOverview = ref<PerfPerformancePeriodOverview[]>([]);
const historyVersions = ref<PerfSummarySnapshotBrief[]>([]);

const snapshotVisible = ref(false);
const snapshotLoading = ref(false);
const snapshot = ref<PerfSnapshotDetail>();
const snapshotIndicators = computed<Record<string, unknown>[]>(() => {
  const evaluation = snapshot.value?.evaluation as
    | { items?: Record<string, unknown>[] }
    | undefined;
  return evaluation?.items ?? [];
});

const calibrateVisible = ref(false);
const calibrateItem = ref<PerfSummaryItem>();
const calibrating = ref(false);
const calibrateForm = reactive({
  emt_adjust: 0,
  emt_adjust_reason: "",
  team_adjust: 0,
  team_adjust_reason: "",
  ai_adjust: 0,
  ai_adjust_reason: "",
  ceo_adjust: 0,
  ceo_adjust_reason: "",
  coo_final_adjusted: undefined as number | undefined,
  coo_final_adjust_reason: "",
  org_calibrated_score: undefined as number | undefined,
  org_calibrated_reason: "",
  special_note: "",
});

const freezeVisible = ref(false);
const freezeItem = ref<PerfSummaryItem>();
const freezeNote = ref("");
const freezing = ref(false);

const confirmVisible = ref(false);
const confirmType = ref<"coo" | "ceo" | "archive">("coo");
const confirmRemark = ref("");
const confirmTitle = computed(() =>
  confirmType.value === "coo"
    ? t("module_perf.perfSummary.confirmCooTitle")
    : confirmType.value === "ceo"
      ? t("module_perf.perfSummary.confirmCeoTitle")
      : t("module_perf.perfSummary.confirmArchiveTitle")
);
const confirmHint = computed(() =>
  confirmType.value === "archive"
    ? t("module_perf.perfSummary.archiveHint")
    : confirmType.value === "coo"
      ? t("module_perf.perfSummary.cooHint")
      : t("module_perf.perfSummary.ceoHint")
);

function pbcTagType(grade?: PbcGrade | string | null) {
  return grade === "A"
    ? "success"
    : grade === "B+"
      ? "primary"
      : grade === "B"
        ? "warning"
        : "info";
}

function statusTagType(status?: string) {
  if (status === "archived") return "success";
  if (status === "calibrated") return "primary";
  if (status === "ceo_reviewed") return "success";
  if (status === "coo_reviewed") return "primary";
  if (status === "pending_evaluation" || status === "rule_missing") return "warning";
  return "info";
}

function kindLabel(kind?: string) {
  return t(`module_perf.perfSummary.snapshotKind.${kind ?? "manual"}`);
}

function snap(key: string): unknown {
  return snapshot.value?.summary?.[key];
}

function formatScore(value: unknown) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function formatCoefficient(value: unknown) {
  if (value === null || value === undefined) return "—";
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(4) : "—";
}

function formatNumber(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? String(Number(num.toFixed(2))) : "0";
}

function signed(value?: number | string | null) {
  const num = Number(value ?? 0);
  return `${num >= 0 ? "+" : ""}${num.toFixed(2)}`;
}

function scoreCell(row: PerfSummaryItem, value?: number | string | null) {
  return row.evaluated === false ? "—" : formatScore(value);
}

function coefCell(row: PerfSummaryItem, value?: number | string | null) {
  return row.evaluated === false ? "—" : formatCoefficient(value);
}

function signedCell(row: PerfSummaryItem, value?: number | string | null) {
  return row.evaluated === false ? "—" : signed(value);
}

function signedClass(value?: number | string | null) {
  const num = Number(value ?? 0);
  return num > 0
    ? "text-[var(--el-color-success)]"
    : num < 0
      ? "text-[var(--el-color-danger)]"
      : "";
}

function query() {
  return {
    period_code: periodCode.value,
    dept_type: orgType.value === "all" ? undefined : orgType.value,
    keyword: keyword.value.trim() || undefined,
    status: statusFilter.value === "all" ? undefined : statusFilter.value,
    pbc_grade: pbcFilter.value === "all" ? undefined : pbcFilter.value,
    sort_by: "final_score" as const,
  };
}

/** 请求序号：快速切换周期/筛选时，只允许最新一轮响应落到页面 */
let loadSeq = 0;
let validationSeq = 0;

async function loadAll() {
  if (!periodCode.value) return;
  const seq = ++loadSeq;
  loading.value = true;
  error.value = false;
  try {
    const [listRes, statsRes] = await Promise.all([
      PerfReviewAPI.listSummary({ ...query(), page_no: 1, page_size: 100 }),
      PerfReviewAPI.statsSummary(query()),
    ]);
    if (seq !== loadSeq) return;
    list.value = listRes.data.data?.items ?? [];
    totalCount.value = listRes.data.data?.total ?? list.value.length;
    seenOrgTypes.value = Array.from(
      new Set([
        ...seenOrgTypes.value,
        ...list.value.map((item) => item.org_type).filter((value): value is string => !!value),
      ])
    ).sort();
    stats.value = statsRes.data.data;
  } catch {
    if (seq === loadSeq) error.value = true;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function loadValidation() {
  if (!periodCode.value) return;
  const seq = ++validationSeq;
  try {
    const res = await PerfPerformanceAPI.validate(periodCode.value);
    if (seq === validationSeq) validation.value = res.data.data;
  } catch {
    if (seq === validationSeq) validation.value = undefined;
  }
}

async function openValidation() {
  validationVisible.value = true;
  validating.value = true;
  try {
    await loadValidation();
  } finally {
    validating.value = false;
  }
}

async function handleRecalculate() {
  if (recalculating.value) return;
  try {
    await confirmAction(
      t("module_perf.perfSummary.recalculateConfirm", { period: periodCode.value })
    );
  } catch {
    return;
  }
  recalculating.value = true;
  try {
    const res = await PerfReviewAPI.recalculateSummary(periodCode.value);
    ElMessage.success(
      t("module_perf.perfSummary.recalculateSuccess", { count: res.data.data?.dept_count ?? 0 })
    );
    await loadAll();
  } finally {
    recalculating.value = false;
  }
}

async function openDetail(row: PerfSummaryItem) {
  if (!row.id) return;
  detailVisible.value = true;
  detailLoading.value = true;
  detail.value = undefined;
  try {
    const res = await PerfPerformanceAPI.detail(row.id);
    detail.value = res.data.data;
  } finally {
    detailLoading.value = false;
  }
}

function openCalibrate(row: PerfSummaryItem) {
  calibrateItem.value = row;
  calibrateForm.emt_adjust = Number(row.emt_adjust ?? 0);
  calibrateForm.emt_adjust_reason = row.adjustment_records?.emtAdjust?.reason ?? "";
  calibrateForm.team_adjust = Number(row.team_adjust ?? 0);
  calibrateForm.team_adjust_reason = row.adjustment_records?.teamAdjust?.reason ?? "";
  calibrateForm.ai_adjust = Number(row.ai_adjust ?? 0);
  calibrateForm.ai_adjust_reason = row.adjustment_records?.aiAdjust?.reason ?? "";
  calibrateForm.ceo_adjust = Number(row.ceo_adjust ?? 0);
  calibrateForm.ceo_adjust_reason = row.adjustment_records?.ceoAdjust?.reason ?? "";
  calibrateForm.coo_final_adjusted =
    row.coo_final_adjusted == null ? undefined : Number(row.coo_final_adjusted);
  calibrateForm.coo_final_adjust_reason =
    (row.adjustment_records as Record<string, { reason?: string }> | null)?.cooFinalAdjust
      ?.reason ?? "";
  calibrateForm.org_calibrated_score =
    row.org_calibrated_score == null ? undefined : Number(row.org_calibrated_score);
  calibrateForm.org_calibrated_reason =
    (row.adjustment_records as Record<string, { reason?: string }> | null)?.orgCalibrated?.reason ??
    "";
  calibrateForm.special_note = row.special_note ?? "";
  calibrateVisible.value = true;
}

async function handleCalibrate() {
  if (!calibrateItem.value?.id || calibrating.value) return;
  calibrating.value = true;
  try {
    await PerfReviewAPI.calibrateSummary(calibrateItem.value.id, {
      ...calibrateForm,
      coo_final_adjusted: calibrateForm.coo_final_adjusted ?? null,
      org_calibrated_score: calibrateForm.org_calibrated_score ?? null,
    });
    ElMessage.success(t("module_perf.perfSummary.calibrateSuccess"));
    calibrateVisible.value = false;
    await loadAll();
  } finally {
    calibrating.value = false;
  }
}

function openFreeze(row: PerfSummaryItem) {
  freezeItem.value = row;
  freezeNote.value = "";
  freezeVisible.value = true;
}

async function handleFreeze() {
  if (!freezeItem.value?.id || freezing.value) return;
  freezing.value = true;
  try {
    const res = await PerfPerformanceAPI.freeze(freezeItem.value.id, freezeNote.value);
    ElMessage.success(
      t("module_perf.perfSummary.freezeSuccess", { version: res.data.data?.version ?? "—" })
    );
    freezeVisible.value = false;
    await loadAll();
  } finally {
    freezing.value = false;
  }
}

function openConfirm(type: "coo" | "ceo" | "archive") {
  confirmType.value = type;
  confirmRemark.value = "";
  confirmVisible.value = true;
}

async function handleConfirm() {
  if (confirming.value || archiving.value) return;
  if (confirmType.value === "archive") archiving.value = true;
  else confirming.value = true;
  try {
    const res =
      confirmType.value === "coo"
        ? await PerfPerformanceAPI.cooReview(periodCode.value, confirmRemark.value)
        : confirmType.value === "ceo"
          ? await PerfPerformanceAPI.ceoReview(periodCode.value, [], confirmRemark.value)
          : await PerfPerformanceAPI.archive(periodCode.value);
    ElMessage.success(
      t("module_perf.perfSummary.confirmSuccess", {
        count: res.data.data?.count ?? 0,
        version: res.data.data?.version ?? "—",
      })
    );
    confirmVisible.value = false;
    await loadAll();
  } finally {
    confirming.value = false;
    archiving.value = false;
  }
}

async function openHistory() {
  historyVisible.value = true;
  historyLoading.value = true;
  try {
    const [periodRes, historyRes] = await Promise.all([
      PerfPerformanceAPI.periods(),
      PerfPerformanceAPI.history(periodCode.value),
    ]);
    periodOverview.value = periodRes.data.data ?? [];
    historyVersions.value = historyRes.data.data?.versions ?? [];
  } finally {
    historyLoading.value = false;
  }
}

async function switchPeriod(code: string) {
  periodCode.value = code;
  historyVisible.value = false;
}

async function viewSnapshot(id?: number | null) {
  if (!id) return;
  snapshotVisible.value = true;
  snapshotLoading.value = true;
  snapshot.value = undefined;
  try {
    const res = await PerfPerformanceAPI.snapshotDetail(id);
    snapshot.value = res.data.data;
  } finally {
    snapshotLoading.value = false;
  }
}

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  // 初始化赋值触发的 watcher 在微任务里执行，先让它跑完（此时守卫仍关闭）
  await nextTick();
  initialized = true;
  await Promise.all([loadAll(), loadValidation()]);
});

watch([periodCode, orgType, statusFilter, pbcFilter], () => {
  if (initialized) void loadAll();
});
// 期次变化才需要重算校验结果，组织/状态/PBC 过滤不触发
watch(periodCode, () => {
  if (initialized) void loadValidation();
});
</script>
