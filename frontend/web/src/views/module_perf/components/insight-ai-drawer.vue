<!--
  P9 智析 / 智数统一抽屉：概览、趋势、贡献、风险、报告；数据质量、覆盖、需求建议。
  - 默认收起，打开后才请求；不阻塞页面首屏与业务接口；
  - 所有数字来自服务端确定性统计，AI 建议与正式数据分开展示；
  - 报告支持复制/导出 Markdown，不重复建设报告设计器。
-->
<template>
  <ElDrawer
    :model-value="modelValue"
    :title="
      mode === 'data' ? t('module_perf.insightAi.dataTitle') : t('module_perf.insightAi.title')
    "
    size="920px"
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="mb-3 flex flex-wrap items-center gap-2">
      <ElTag v-if="scope" type="info">{{ scope.period_code }}</ElTag>
      <ElTag v-if="scope?.dept_name">{{ scope.dept_name }}</ElTag>
      <ElTag v-if="scope?.field_restricted" type="warning" effect="plain">
        {{ t("module_perf.insightAi.restricted") }}
      </ElTag>
      <span v-if="scope" class="text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.insightAi.dataVersion", { value: scope.data_version }) }} ·
        {{ scope.rule_version }}
      </span>
      <ElButton class="ml-auto" size="small" :loading="loading === 'refresh'" @click="refresh">
        {{ t("module_perf.insightAi.refresh") }}
      </ElButton>
    </div>

    <ElAlert
      v-if="warnings.length"
      class="mb-3"
      type="warning"
      :closable="false"
      show-icon
      :title="warnings.join('；')"
    />
    <ElAlert
      v-if="failed"
      class="mb-3"
      type="error"
      :closable="false"
      show-icon
      :title="t('module_perf.insightAi.failed')"
    />

    <ElTabs v-model="tab" @tab-change="onTabChange">
      <template v-if="mode === 'performance'">
        <ElTabPane :label="t('module_perf.insightAi.tabs.overview')" name="overview">
          <ElEmpty
            v-if="!overview"
            :image-size="60"
            :description="t('module_perf.insightAi.empty')"
          />
          <template v-else>
            <div class="grid grid-cols-2 gap-2 md:grid-cols-4">
              <div class="insight-card">
                <div class="insight-label">{{ t("module_perf.insightAi.overview.effective") }}</div>
                <div class="insight-value">{{ overview.counts.effective }}</div>
              </div>
              <div class="insight-card">
                <div class="insight-label">{{ t("module_perf.insightAi.overview.pending") }}</div>
                <div class="insight-value">{{ overview.counts.pending }}</div>
              </div>
              <div class="insight-card">
                <div class="insight-label">{{ t("module_perf.insightAi.overview.missing") }}</div>
                <div class="insight-value">{{ overview.counts.missing }}</div>
              </div>
              <div class="insight-card">
                <div class="insight-label">
                  {{ t("module_perf.insightAi.overview.avgComprehensive") }}
                </div>
                <div class="insight-value">{{ overview.scores.comprehensive.average ?? "—" }}</div>
              </div>
            </div>

            <div class="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
              <ElCard shadow="never" class="insight-section">
                <template #header>{{
                  t("module_perf.insightAi.overview.scoreDistribution")
                }}</template>
                <div v-for="row in overview.score_distribution" :key="row.name" class="mb-2">
                  <div class="flex items-center justify-between text-xs">
                    <span>{{ row.name }}</span>
                    <span>{{ row.count }}（{{ row.percent }}%）</span>
                  </div>
                  <ElProgress
                    :percentage="barPercent(row.percent)"
                    :show-text="false"
                    :stroke-width="8"
                  />
                </div>
              </ElCard>
              <ElCard shadow="never" class="insight-section">
                <template #header>{{
                  t("module_perf.insightAi.overview.gradeDistribution")
                }}</template>
                <div class="flex flex-wrap gap-2">
                  <ElTag v-for="row in overview.grade_distribution" :key="row.name">
                    {{ row.name }}：{{ row.count }}（{{ row.percent }}%）
                  </ElTag>
                </div>
                <div class="mt-3 text-sm">
                  {{ t("module_perf.insightAi.overview.achievementRate") }}：
                  <b>{{ overview.achievement.achievement_rate ?? "—" }}%</b>
                  <span class="ml-2 text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.insightAi.overview.achievementHint") }}
                  </span>
                </div>
              </ElCard>
            </div>

            <ElCard v-if="overview.gaps.length" shadow="never" class="insight-section mt-3">
              <template #header>{{ t("module_perf.insightAi.overview.gaps") }}</template>
              <div v-for="gap in overview.gaps" :key="gap.code" class="mb-1 text-sm">
                <ElTag size="small" type="warning">{{ gap.count }}</ElTag>
                <b class="ml-1">{{ gap.name }}</b>
                <span class="ml-1 text-xs text-(--el-text-color-secondary)">{{ gap.detail }}</span>
              </div>
            </ElCard>

            <ElCard v-if="overview.strategy" shadow="never" class="insight-section mt-3">
              <template #header>{{ t("module_perf.insightAi.overview.strategy") }}</template>
              <div class="text-sm">
                {{ overview.strategy.period }} {{ overview.strategy.quarter }} ·
                {{
                  t("module_perf.insightAi.overview.strategyReported", {
                    value: overview.strategy.reported,
                  })
                }}
                ·
                {{
                  t("module_perf.insightAi.overview.strategyCompleted", {
                    value: overview.strategy.completed,
                  })
                }}
                ·
                {{
                  t("module_perf.insightAi.overview.strategyRisk", {
                    value: overview.strategy.at_risk,
                  })
                }}
                ·
                {{
                  t("module_perf.insightAi.overview.strategyRate", {
                    value: overview.strategy.completion_rate ?? "—",
                  })
                }}
              </div>
              <div
                v-if="overview.strategy.note"
                class="mt-1 text-xs text-(--el-text-color-secondary)"
              >
                {{ overview.strategy.note }}
              </div>
            </ElCard>

            <ElTable
              v-if="overview.achievement_rows.length"
              class="mt-3"
              :data="overview.achievement_rows.slice(0, 50)"
              size="small"
              border
              max-height="320"
            >
              <ElTableColumn
                prop="dept_name"
                :label="t('module_perf.insightAi.overview.dept')"
                width="110"
              />
              <ElTableColumn
                prop="index_name"
                :label="t('module_perf.insightAi.overview.index')"
                min-width="140"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="target"
                :label="t('module_perf.insightAi.overview.target')"
                width="90"
                align="right"
              />
              <ElTableColumn
                prop="actual"
                :label="t('module_perf.insightAi.overview.actual')"
                width="90"
                align="right"
              />
              <ElTableColumn
                prop="achievement_rate"
                :label="t('module_perf.insightAi.overview.rate')"
                width="90"
                align="right"
              />
              <ElTableColumn :label="t('module_perf.insightAi.overview.statusLabel')" width="90">
                <template #default="{ row }">
                  <ElTag size="small" :type="achievementTagType(row.status)">
                    {{ t(`module_perf.insightAi.achievement.${row.status}`) }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                prop="reason"
                :label="t('module_perf.insightAi.overview.reason')"
                min-width="180"
                show-overflow-tooltip
              />
            </ElTable>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.insightAi.tabs.trend')" name="trend">
          <ElEmpty v-if="!trend" :image-size="60" :description="t('module_perf.insightAi.empty')" />
          <template v-else>
            <div class="mb-2 flex flex-wrap gap-2">
              <ElTag v-if="trend.qoq" :type="trendTagType(trend.qoq.change)">
                {{ t("module_perf.insightAi.trend.qoq") }} {{ trend.qoq.change ?? "—" }}
              </ElTag>
              <ElTag v-if="trend.yoy" :type="trendTagType(trend.yoy.change)">
                {{ t("module_perf.insightAi.trend.yoy") }} {{ trend.yoy.change ?? "—" }} （{{
                  trend.yoy.growth_rate ?? "—"
                }}%）
              </ElTag>
            </div>
            <ElTable :data="trend.series[0]?.points ?? []" size="small" border>
              <ElTableColumn
                prop="period_code"
                :label="t('module_perf.insightAi.trend.period')"
                width="100"
              />
              <ElTableColumn
                prop="comprehensive_score"
                :label="t('module_perf.insightAi.trend.score')"
                width="100"
                align="right"
              />
              <ElTableColumn
                prop="change"
                :label="t('module_perf.insightAi.trend.change')"
                width="90"
                align="right"
              />
              <ElTableColumn
                prop="growth_rate"
                :label="t('module_perf.insightAi.trend.growthRate')"
                width="100"
                align="right"
              />
              <ElTableColumn :label="t('module_perf.insightAi.trend.comparable')" width="90">
                <template #default="{ row }">
                  <ElTag size="small" :type="row.comparable ? 'success' : 'info'">
                    {{
                      row.comparable
                        ? t("module_perf.insightAi.trend.yes")
                        : t("module_perf.insightAi.trend.no")
                    }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                prop="reason"
                :label="t('module_perf.insightAi.overview.reason')"
                min-width="200"
                show-overflow-tooltip
              />
            </ElTable>

            <div v-if="trend.comparability.length" class="mt-3">
              <div class="mb-1 text-sm font-medium">
                {{ t("module_perf.insightAi.trend.comparability") }}
              </div>
              <div v-for="item in trend.comparability" :key="item.check" class="mb-1 text-xs">
                <ElTag
                  size="small"
                  :type="
                    item.status === 'pass' ? 'success' : item.status === 'warn' ? 'warning' : 'info'
                  "
                >
                  {{ item.status }}
                </ElTag>
                <span class="ml-1">{{ item.check }}：{{ item.note }}</span>
              </div>
            </div>

            <ElTable
              v-if="trend.dept_comparison.length"
              class="mt-3"
              :data="trend.dept_comparison"
              size="small"
              border
              max-height="320"
            >
              <ElTableColumn
                prop="rank"
                :label="t('module_perf.insightAi.trend.rank')"
                width="70"
                align="right"
              />
              <ElTableColumn
                prop="dept_name"
                :label="t('module_perf.insightAi.overview.dept')"
                min-width="120"
              />
              <ElTableColumn
                prop="self_weighted_score"
                :label="t('module_perf.insightAi.trend.selfWeighted')"
                width="110"
                align="right"
              />
              <ElTableColumn
                prop="initial_weighted_score"
                :label="t('module_perf.insightAi.trend.initialWeighted')"
                width="110"
                align="right"
              />
              <ElTableColumn
                prop="final_score"
                :label="t('module_perf.insightAi.trend.finalScore')"
                width="100"
                align="right"
              />
              <ElTableColumn
                prop="self_vs_final"
                :label="t('module_perf.insightAi.trend.selfVsFinal')"
                width="110"
                align="right"
              />
            </ElTable>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.insightAi.tabs.contribution')" name="contribution">
          <ElEmpty
            v-if="!contribution"
            :image-size="60"
            :description="t('module_perf.insightAi.empty')"
          />
          <template v-else>
            <div class="mb-2 text-xs text-(--el-text-color-secondary)">
              <div>
                {{ t("module_perf.insightAi.contribution.method") }}：{{ contribution.method }}
              </div>
              <div>
                {{ t("module_perf.insightAi.contribution.denominator") }}：{{
                  contribution.denominator
                }}
              </div>
              <div>
                {{ t("module_perf.insightAi.contribution.benchmark") }}：{{
                  contribution.benchmark
                }}
              </div>
              <div>
                {{ t("module_perf.insightAi.contribution.totalDelta") }}：
                <b>{{ contribution.total_delta ?? "—" }}</b>
              </div>
            </div>
            <ElTable :data="contribution.rows" size="small" border max-height="420">
              <ElTableColumn
                prop="index_name"
                :label="t('module_perf.insightAi.overview.index')"
                min-width="140"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="weight"
                :label="t('module_perf.insightAi.contribution.weight')"
                width="80"
                align="right"
              />
              <ElTableColumn
                prop="delta"
                :label="t('module_perf.insightAi.contribution.delta')"
                width="90"
                align="right"
              />
              <ElTableColumn
                prop="weighted_delta"
                :label="t('module_perf.insightAi.contribution.weightedDelta')"
                width="110"
                align="right"
              />
              <ElTableColumn
                prop="share"
                :label="t('module_perf.insightAi.contribution.share')"
                width="90"
                align="right"
              />
              <ElTableColumn
                :label="t('module_perf.insightAi.contribution.classification')"
                width="110"
              >
                <template #default="{ row }">
                  <ElTag
                    size="small"
                    :type="row.classification === 'decomposition' ? 'success' : 'info'"
                  >
                    {{ t(`module_perf.insightAi.contribution.${row.classification}`) }}
                  </ElTag>
                </template>
              </ElTableColumn>
            </ElTable>
            <p class="mt-2 text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.insightAi.contribution.boundary") }}
            </p>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.insightAi.tabs.risk')" name="risk">
          <ElEmpty v-if="!risk" :image-size="60" :description="t('module_perf.insightAi.empty')" />
          <template v-else>
            <div class="mb-2 flex flex-wrap gap-2">
              <ElTag type="danger"
                >{{ t("module_perf.insightAi.risk.fail") }} {{ risk.summary.fail ?? 0 }}</ElTag
              >
              <ElTag type="warning"
                >{{ t("module_perf.insightAi.risk.warn") }} {{ risk.summary.warn ?? 0 }}</ElTag
              >
              <ElTag type="info"
                >{{ t("module_perf.insightAi.risk.unassessed") }}
                {{ risk.summary.unassessed ?? 0 }}</ElTag
              >
              <ElTag type="success"
                >{{ t("module_perf.insightAi.risk.pass") }} {{ risk.summary.pass ?? 0 }}</ElTag
              >
              <span class="text-xs text-(--el-text-color-secondary)">{{ risk.rule_version }}</span>
            </div>
            <div v-for="item in risk.results" :key="item.code" class="insight-rule">
              <div class="flex flex-wrap items-center gap-2">
                <ElTag size="small" :type="ruleTagType(item.status)">{{ item.status }}</ElTag>
                <b class="text-sm">{{ item.name }}</b>
                <span v-if="item.object" class="text-xs text-(--el-text-color-secondary)">{{
                  item.object
                }}</span>
                <ElTag
                  v-if="item.parameter_source === 'auxiliary'"
                  size="small"
                  type="info"
                  effect="plain"
                >
                  {{ t("module_perf.insightAi.risk.auxiliary") }}
                </ElTag>
                <span class="ml-auto font-mono text-xs text-(--el-text-color-secondary)">{{
                  item.code
                }}</span>
              </div>
              <div class="mt-1 text-xs">{{ item.facts.join("；") }}</div>
              <div v-if="item.suggestion" class="mt-1 text-xs text-(--el-text-color-secondary)">
                {{ item.suggestion }}
              </div>
            </div>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.insightAi.tabs.report')" name="report">
          <div class="mb-3 flex flex-wrap items-center gap-2">
            <ElSelect v-model="reportType" size="small" class="w-40">
              <ElOption
                v-for="item in reportTypes"
                :key="item.value"
                :label="t(`module_perf.insightAi.report.types.${item.value}`)"
                :value="item.value"
              />
            </ElSelect>
            <ElButton
              size="small"
              type="primary"
              :loading="loading === 'report'"
              @click="loadReport(false)"
            >
              {{ t("module_perf.insightAi.report.generate") }}
            </ElButton>
            <ElButton size="small" :disabled="!report" @click="exportMarkdown">
              {{ t("module_perf.insightAi.report.export") }}
            </ElButton>
            <span v-if="report" class="insight-copy" title="复制 Markdown">
              <FaCopyButton :text="reportMarkdown" />
            </span>
            <ElTag v-if="report?.cache === 'hit'" size="small" type="success">
              {{ t("module_perf.insightAi.report.cacheHit") }}
            </ElTag>
          </div>
          <ElEmpty
            v-if="!report"
            :image-size="60"
            :description="t('module_perf.insightAi.report.hint')"
          />
          <template v-else>
            <h3 class="m-0 mb-2 text-base font-semibold">{{ report.title }}</h3>
            <div
              v-for="section in report.sections"
              :key="`${section.code}-${section.title}`"
              class="insight-section mb-3"
            >
              <div class="mb-1 text-sm font-medium">{{ section.title }}</div>
              <div v-if="section.content" class="whitespace-pre-wrap text-sm leading-6">
                {{ section.content }}
              </div>
              <ul v-if="section.items.length" class="mt-1 mb-0 list-disc pl-5 text-xs leading-5">
                <li v-for="(item, index) in section.items" :key="index">
                  {{ item.label }}：{{ item.value }}{{ item.unit ?? "" }}
                </li>
              </ul>
              <div v-if="section.source" class="mt-1 text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.insightAi.report.source") }}：{{ section.source }}
              </div>
            </div>
            <div v-for="table in report.tables" :key="table.code" class="mb-3">
              <div class="mb-1 text-sm font-medium">{{ table.title }}</div>
              <ElTable :data="table.rows" size="small" border max-height="280">
                <ElTableColumn
                  v-for="column in table.columns"
                  :key="column.key"
                  :prop="column.key"
                  :label="column.label"
                  min-width="100"
                  show-overflow-tooltip
                />
              </ElTable>
            </div>
          </template>
        </ElTabPane>
      </template>

      <template v-else>
        <ElTabPane :label="t('module_perf.insightAi.tabs.quality')" name="quality">
          <ElEmpty
            v-if="!quality"
            :image-size="60"
            :description="t('module_perf.insightAi.empty')"
          />
          <template v-else>
            <div class="mb-3 grid grid-cols-2 gap-2 md:grid-cols-3">
              <div v-for="item in quality.dimensions" :key="item.code" class="insight-card">
                <div class="flex items-center justify-between">
                  <span class="insight-label">{{ item.name }}</span>
                  <ElTag size="small" :type="ruleTagType(item.status)">{{ item.status }}</ElTag>
                </div>
                <div class="mt-1 text-xs text-(--el-text-color-secondary)">
                  {{ item.facts.join("；") }}
                </div>
              </div>
            </div>
            <ElTable :data="quality.findings" size="small" border max-height="420">
              <ElTableColumn
                prop="code"
                :label="t('module_perf.insightAi.quality.code')"
                width="190"
                show-overflow-tooltip
              />
              <ElTableColumn :label="t('module_perf.insightAi.quality.severity')" width="90">
                <template #default="{ row }">
                  <ElTag
                    size="small"
                    :type="
                      row.severity === 'high'
                        ? 'danger'
                        : row.severity === 'info'
                          ? 'info'
                          : 'warning'
                    "
                  >
                    {{ row.severity }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                prop="object"
                :label="t('module_perf.insightAi.quality.object')"
                min-width="140"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="detail"
                :label="t('module_perf.insightAi.quality.detail')"
                min-width="200"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="suggestion"
                :label="t('module_perf.insightAi.quality.suggestion')"
                min-width="180"
                show-overflow-tooltip
              />
            </ElTable>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.insightAi.tabs.coverage')" name="coverage">
          <ElEmpty
            v-if="!coverage"
            :image-size="60"
            :description="t('module_perf.insightAi.empty')"
          />
          <template v-else>
            <div class="mb-2 flex flex-wrap gap-2">
              <ElTag
                >{{ t("module_perf.insightAi.coverage.indicators") }}
                {{ coverage.summary.indicators ?? 0 }}</ElTag
              >
              <ElTag type="success"
                >{{ t("module_perf.insightAi.coverage.confirmed") }}
                {{ coverage.summary.confirmed ?? 0 }}</ElTag
              >
              <ElTag type="warning"
                >{{ t("module_perf.insightAi.coverage.pending") }}
                {{ coverage.summary.pending ?? 0 }}</ElTag
              >
              <ElTag type="info"
                >{{ t("module_perf.insightAi.coverage.none") }}
                {{ coverage.summary.none ?? 0 }}</ElTag
              >
              <ElTag type="danger"
                >{{ t("module_perf.insightAi.coverage.overdue") }}
                {{ coverage.summary.demand_overdue ?? 0 }}</ElTag
              >
            </div>
            <ElTable :data="coverage.rows" size="small" border max-height="360">
              <ElTableColumn
                prop="dept_name"
                :label="t('module_perf.insightAi.overview.dept')"
                width="110"
              />
              <ElTableColumn
                prop="index_name"
                :label="t('module_perf.insightAi.overview.index')"
                min-width="150"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="weight"
                :label="t('module_perf.insightAi.contribution.weight')"
                width="80"
                align="right"
              />
              <ElTableColumn :label="t('module_perf.insightAi.coverage.indicators')" width="100">
                <template #default="{ row }">
                  <ElTag size="small" :type="coverageTagType(row.demand_status)">{{
                    row.demand_status
                  }}</ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                prop="match_method"
                :label="t('module_perf.insightAi.coverage.matchMethod')"
                width="110"
              />
              <ElTableColumn :label="t('module_perf.insightAi.coverage.demandIds')" width="110">
                <template #default="{ row }">
                  {{
                    row.demand_ids.length
                      ? row.demand_ids.map((id: number) => `#${id}`).join(" ")
                      : "—"
                  }}
                </template>
              </ElTableColumn>
            </ElTable>
            <div class="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
              <ElCard shadow="never" class="insight-section">
                <template #header>{{ t("module_perf.insightAi.coverage.deptGaps") }}</template>
                <div v-for="item in coverage.dept_gaps" :key="item.dept_id" class="mb-1 text-xs">
                  <b>{{ item.dept_name }}</b
                  >：{{ item.confirmed }}/{{ item.indicators }} （{{ item.coverage_rate ?? "—" }}%）
                </div>
              </ElCard>
              <ElCard shadow="never" class="insight-section">
                <template #header>{{ t("module_perf.insightAi.coverage.duplicates") }}</template>
                <ElEmpty
                  v-if="!coverage.duplicates.length"
                  :image-size="40"
                  :description="t('module_perf.insightAi.coverage.noDuplicate')"
                />
                <div
                  v-for="item in coverage.duplicates"
                  :key="item.index_name"
                  class="mb-1 text-xs"
                >
                  {{ item.index_name }}：#{{ item.demand_ids.join("、#") }}
                </div>
              </ElCard>
            </div>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.insightAi.tabs.demand')" name="demand">
          <ElEmpty
            v-if="!demand"
            :image-size="60"
            :description="t('module_perf.insightAi.empty')"
          />
          <template v-else>
            <div class="mb-2 flex flex-wrap gap-2">
              <ElTag type="info"
                >{{ t("module_perf.insightAi.demand.drafts") }} {{ demand.drafts.length }}</ElTag
              >
              <ElTag type="warning"
                >{{ t("module_perf.insightAi.demand.reminders") }}
                {{ demand.reminders.length }}</ElTag
              >
              <ElTag type="danger"
                >{{ t("module_perf.insightAi.demand.checks") }} {{ demand.checks.length }}</ElTag
              >
            </div>
            <ElAlert
              class="mb-2"
              type="info"
              :closable="false"
              show-icon
              :title="t('module_perf.insightAi.demand.boundary')"
            />
            <div v-for="draft in demand.drafts" :key="draft.index_name" class="insight-rule">
              <div class="flex flex-wrap items-center gap-2">
                <b class="text-sm">{{ draft.index_name }}</b>
                <ElTag size="small" type="info">{{ draft.category || "—" }}</ElTag>
                <ElTag v-if="draft.requires_manual_selection" size="small" type="warning">
                  {{ t("module_perf.insightAi.demand.manualSelection") }}
                </ElTag>
                <span v-else class="text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.insightAi.demand.provider") }}：{{ draft.provider_dept_name }}
                </span>
              </div>
              <div class="mt-1 text-xs">{{ draft.demand_content }}</div>
              <div class="mt-1 text-xs text-(--el-text-color-secondary)">{{ draft.reason }}</div>
              <div
                v-if="draft.similar_demands.length"
                class="mt-1 text-xs text-(--el-color-warning)"
              >
                {{ t("module_perf.insightAi.demand.similar") }}：
                {{
                  draft.similar_demands
                    .map((item) => `#${item.demand_id} ${item.reason}`)
                    .join("；")
                }}
              </div>
            </div>
            <div v-if="demand.reminders.length" class="mt-3">
              <div class="mb-1 text-sm font-medium">
                {{ t("module_perf.insightAi.demand.remindersTitle") }}
              </div>
              <ElTable :data="demand.reminders" size="small" border max-height="240">
                <ElTableColumn
                  prop="demand_id"
                  :label="t('module_perf.insightAi.demand.id')"
                  width="70"
                />
                <ElTableColumn
                  prop="demand_content"
                  :label="t('module_perf.insightAi.demand.content')"
                  min-width="180"
                  show-overflow-tooltip
                />
                <ElTableColumn
                  prop="provider_dept_name"
                  :label="t('module_perf.insightAi.demand.provider')"
                  width="110"
                />
                <ElTableColumn
                  prop="status"
                  :label="t('module_perf.insightAi.coverage.status')"
                  width="100"
                />
                <ElTableColumn
                  prop="deadline"
                  :label="t('module_perf.insightAi.demand.deadline')"
                  width="150"
                />
                <ElTableColumn :label="t('module_perf.insightAi.demand.kind')" width="110">
                  <template #default="{ row }">
                    <ElTag size="small" :type="row.kind === 'overdue' ? 'danger' : 'warning'">
                      {{ t(`module_perf.insightAi.demand.kinds.${row.kind}`) }}
                    </ElTag>
                  </template>
                </ElTableColumn>
              </ElTable>
            </div>
            <div v-if="demand.checks.length" class="mt-3">
              <div class="mb-1 text-sm font-medium">
                {{ t("module_perf.insightAi.demand.checksTitle") }}
              </div>
              <div v-for="item in demand.checks" :key="item.code" class="mb-1 text-xs">
                <ElTag size="small" type="warning">{{ item.object }}</ElTag>
                <b class="ml-1">{{ item.name }}</b>
                <span class="ml-1">{{ item.facts.join("；") }}</span>
              </div>
            </div>
          </template>
        </ElTabPane>
      </template>
    </ElTabs>
  </ElDrawer>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import PerfAnalyticsAiAPI, {
  type AnalyticsAiQuery,
  type AnalyticsContribution,
  type AnalyticsOverview,
  type AnalyticsReport,
  type AnalyticsRisk,
  type AnalyticsScope,
  type AnalyticsTrend,
  type Coverage,
  type DataQuality,
  type DemandSuggestion,
} from "@/api/module_perf/analytics-ai";
import {
  achievementTagType,
  barPercent,
  coverageTagType,
  reportToMarkdown,
  ruleTagType,
  trendTagType,
} from "./insight-ai";

defineOptions({ name: "PerfInsightAiDrawer" });

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    mode?: "performance" | "data";
    periodCode?: string;
    deptId?: number;
    orgType?: string;
  }>(),
  { mode: "performance", periodCode: "", deptId: undefined, orgType: "" }
);

const emit = defineEmits<{ "update:modelValue": [boolean] }>();
const { t } = useI18n();

const mode = computed(() => props.mode);
const tab = ref(mode.value === "data" ? "quality" : "overview");
const loading = ref<"" | "refresh" | "report">("");
const failed = ref(false);

const scope = ref<AnalyticsScope | null>(null);
const overview = ref<AnalyticsOverview | null>(null);
const trend = ref<AnalyticsTrend | null>(null);
const contribution = ref<AnalyticsContribution | null>(null);
const risk = ref<AnalyticsRisk | null>(null);
const report = ref<AnalyticsReport | null>(null);
const quality = ref<DataQuality | null>(null);
const coverage = ref<Coverage | null>(null);
const demand = ref<DemandSuggestion | null>(null);

const reportMarkdown = computed(() =>
  report.value ? reportToMarkdown(report.value, t("module_perf.insightAi.allScope")) : ""
);
const reportType = ref<"dept" | "org" | "quarter" | "risk" | "management">("org");
const reportTypes = [
  { value: "dept" },
  { value: "org" },
  { value: "quarter" },
  { value: "risk" },
  { value: "management" },
] as const;

const warnings = computed(() => {
  const list =
    mode.value === "data"
      ? [quality.value, coverage.value, demand.value]
      : [overview.value, trend.value, contribution.value, risk.value, report.value];
  return [...new Set(list.flatMap((item) => item?.warnings ?? []))];
});

function query(): AnalyticsAiQuery {
  return {
    period_code: props.periodCode || null,
    dept_id: props.deptId ?? null,
    org_type: props.orgType || null,
  };
}

async function loadOverview() {
  const result = (await PerfAnalyticsAiAPI.overview(query())).data.data;
  overview.value = result;
  scope.value = result.scope;
}

async function loadTrend() {
  const result = (await PerfAnalyticsAiAPI.trend(query())).data.data;
  trend.value = result;
  scope.value = result.scope;
}

async function loadContribution() {
  const result = (await PerfAnalyticsAiAPI.contribution(query())).data.data;
  contribution.value = result;
  scope.value = result.scope;
}

async function loadRisk() {
  const result = (await PerfAnalyticsAiAPI.risks(query())).data.data;
  risk.value = result;
  scope.value = result.scope;
}

async function loadReport(force: boolean) {
  loading.value = "report";
  failed.value = false;
  try {
    const result = (
      await PerfAnalyticsAiAPI.report({
        ...query(),
        report_type: reportType.value,
        semantic: false,
        refresh: force,
      })
    ).data.data;
    report.value = result;
    scope.value = result.scope;
  } catch {
    failed.value = true;
  } finally {
    loading.value = "";
  }
}

async function loadQuality() {
  const result = (await PerfAnalyticsAiAPI.quality(query())).data.data;
  quality.value = result;
  scope.value = result.scope;
}

async function loadCoverage() {
  const result = (await PerfAnalyticsAiAPI.coverage(query())).data.data;
  coverage.value = result;
  scope.value = result.scope;
}

async function loadDemand() {
  const result = (await PerfAnalyticsAiAPI.demandSuggestions(query())).data.data;
  demand.value = result;
  scope.value = result.scope;
}

async function loadTab(name: string) {
  if (mode.value === "data") {
    if (name === "quality" && !quality.value) await loadQuality();
    if (name === "coverage" && !coverage.value) await loadCoverage();
    if (name === "demand" && !demand.value) await loadDemand();
    return;
  }
  if (name === "overview" && !overview.value) await loadOverview();
  if (name === "trend" && !trend.value) await loadTrend();
  if (name === "contribution" && !contribution.value) await loadContribution();
  if (name === "risk" && !risk.value) await loadRisk();
  if (name === "report" && !report.value) await loadReport(false);
}

async function onTabChange(name: string | number) {
  failed.value = false;
  try {
    await loadTab(String(name));
  } catch {
    failed.value = true;
  }
}

async function refresh() {
  loading.value = "refresh";
  failed.value = false;
  overview.value = null;
  trend.value = null;
  contribution.value = null;
  risk.value = null;
  report.value = null;
  quality.value = null;
  coverage.value = null;
  demand.value = null;
  try {
    await loadTab(tab.value);
  } catch {
    failed.value = true;
  } finally {
    loading.value = "";
  }
}

async function loadInitial() {
  failed.value = false;
  try {
    await loadTab(tab.value);
  } catch {
    failed.value = true;
  }
}

function exportMarkdown() {
  const current = report.value;
  if (!current) return;
  const markdown = reportToMarkdown(current, t("module_perf.insightAi.allScope"));
  const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${current.title}-${current.scope.period_code}.md`;
  link.click();
  URL.revokeObjectURL(url);
  ElMessage.success(t("module_perf.insightAi.report.exported"));
}

watch(
  () => props.modelValue,
  (visible) => {
    if (!visible) return;
    tab.value = mode.value === "data" ? "quality" : "overview";
    if (!scope.value) void loadInitial();
  }
);

watch([() => props.periodCode, () => props.deptId, () => props.orgType, () => props.mode], () => {
  scope.value = null;
  overview.value = null;
  trend.value = null;
  contribution.value = null;
  risk.value = null;
  report.value = null;
  quality.value = null;
  coverage.value = null;
  demand.value = null;
  tab.value = mode.value === "data" ? "quality" : "overview";
  if (props.modelValue) void loadInitial();
});
</script>

<style scoped>
.insight-card {
  padding: 10px 12px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.insight-label {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.insight-value {
  margin-top: 4px;
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-h1);
}

.insight-section {
  border: 1px solid var(--el-border-color-lighter);
}

.insight-rule {
  padding: 8px 10px;
  margin-bottom: 8px;
  background: var(--el-fill-color-lighter);
  border-radius: 6px;
}
</style>
