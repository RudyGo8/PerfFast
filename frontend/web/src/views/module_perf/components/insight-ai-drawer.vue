<!--
  P9 智析 / 智数统一抽屉：概览、趋势、贡献、风险、报告；数据质量、覆盖、需求建议。
  variant="insight" 时为工作台「智析 · 智能洞察」：智能简报 + 深度分析两级导航，底部固定追问。
  - 默认收起，打开后才请求；不阻塞页面首屏与业务接口；
  - 所有数字来自服务端确定性统计，AI 建议与正式数据分开展示；
  - 报告支持复制/导出 Markdown，不重复建设报告设计器（工作台洞察改为对话中按需生成）。
-->
<template>
  <FaDrawer
    :model-value="modelValue"
    :title="drawerTitle"
    :size="insightMode ? 'min(1000px, 100vw)' : 'min(920px, 100vw)'"
    :header-class="insightMode ? 'insight-drawer-header' : ''"
    :body-class="insightMode || canChat ? 'insight-drawer-body' : ''"
    :show-close="!insightMode"
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <!-- 工作台：自定义头部（精灵头像 + 周期 + 刷新/关闭） -->
    <template v-if="insightMode" #header>
      <header class="insight-head">
        <span class="insight-head__avatar"
          ><AgentAvatar :state="avatarState" scene="workbench"
        /></span>
        <div class="insight-head__copy">
          <h2 class="insight-head__title">{{ t("workbench.insight.title") }}</h2>
          <p class="insight-head__period">{{ headerSubtitle }}</p>
        </div>
        <div class="insight-head__actions">
          <button
            type="button"
            class="insight-head__btn"
            :aria-label="t('module_perf.insightAi.refresh')"
            :title="t('module_perf.insightAi.refresh')"
            :disabled="loading === 'refresh'"
            @click="refresh"
          >
            <FaSvgIcon icon="ri:refresh-line" :class="{ 'is-spinning': loading === 'refresh' }" />
          </button>
          <button
            type="button"
            class="insight-head__btn"
            :aria-label="t('common.close')"
            :title="t('common.close')"
            @click="emit('update:modelValue', false)"
          >
            <FaSvgIcon icon="ri:close-line" />
          </button>
        </div>
      </header>
    </template>
    <template v-else #header="{ titleId, titleClass }">
      <div class="flex items-center gap-2">
        <span class="h-[30px] w-[30px] shrink-0"
          ><AgentAvatar :state="avatarState" :scene="scene"
        /></span>
        <span :id="titleId" :class="titleClass">{{ drawerTitle }}</span>
      </div>
    </template>

    <div class="insight-shell" :class="{ 'is-data': mode === 'data' }">
      <!-- 一级：智能简报 / 深度分析；二级：四项分析能力 -->
      <div v-if="insightMode" class="insight-nav">
        <div class="insight-nav__level" role="tablist">
          <button
            type="button"
            role="tab"
            :aria-selected="tab === 'brief'"
            :class="{ 'is-active': tab === 'brief' }"
            @click="selectTab('brief')"
          >
            {{ t("workbench.insight.tabBrief") }}
          </button>
          <button
            v-if="!briefOnly"
            type="button"
            role="tab"
            :aria-selected="tab !== 'brief'"
            :class="{ 'is-active': tab !== 'brief' }"
            @click="selectTab(lastDeepTab)"
          >
            {{ t("workbench.insight.tabDeep") }}
          </button>
        </div>
        <div v-if="tab !== 'brief'" class="insight-nav__level is-sub" role="tablist">
          <button
            v-for="item in deepTabs"
            :key="item.name"
            type="button"
            role="tab"
            :aria-selected="tab === item.name"
            :class="{ 'is-active': tab === item.name }"
            @click="selectTab(item.name)"
          >
            {{ item.label }}
          </button>
        </div>
      </div>

      <div
        ref="contentRef"
        class="insight-content"
        :class="{ 'is-scroll': insightMode || canChat }"
      >
        <div v-if="!insightMode" class="mb-3 flex flex-wrap items-center gap-2">
          <ElTag v-if="scope" type="info">{{ scope.period_code }}</ElTag>
          <ElTag v-if="scope?.dept_name">{{ scope.dept_name }}</ElTag>
          <ElTag v-if="scope?.field_restricted" type="warning" effect="plain">
            {{ t("module_perf.insightAi.restricted") }}
          </ElTag>
          <span
            v-if="scope"
            class="text-xs text-(--el-text-color-secondary)"
            :title="`${t('module_perf.insightAi.dataVersion', { value: scope.data_version })} · ${scope.rule_version}`"
          >
            {{ t("module_perf.insightAi.snapshotReady") }}
          </span>
          <ElButton class="ml-auto" size="small" :loading="loading === 'refresh'" @click="refresh">
            {{ t("module_perf.insightAi.refresh") }}
          </ElButton>
        </div>

        <!-- 数据快照、规则版本等溯源信息默认折叠，需要核对时再展开 -->
        <details v-if="insightMode && tab !== 'brief' && scope" class="insight-meta">
          <summary>{{ t("workbench.insight.metaSummary") }}</summary>
          <dl>
            <div>
              <dt>{{ t("workbench.insight.metaPeriod") }}</dt>
              <dd>{{ scope.period_code }}</dd>
            </div>
            <div>
              <dt>{{ t("workbench.insight.metaDept") }}</dt>
              <dd>{{ scope.dept_name || t("module_perf.insightAi.allScope") }}</dd>
            </div>
            <div>
              <dt>{{ t("workbench.insight.metaData") }}</dt>
              <dd>{{ scope.data_version }}</dd>
            </div>
            <div>
              <dt>{{ t("workbench.insight.metaRule") }}</dt>
              <dd>{{ scope.rule_version }}</dd>
            </div>
          </dl>
        </details>

        <ElAlert
          v-if="tab !== 'brief' && warnings.length"
          class="mb-3"
          type="warning"
          :closable="false"
          show-icon
          :title="warnings.join('；')"
        />
        <ElAlert
          v-if="tab !== 'brief' && failed"
          class="mb-3"
          type="error"
          :closable="false"
          show-icon
          :title="t('module_perf.insightAi.failed')"
        />

        <ElTabs v-model="tab" :class="{ 'is-headerless': insightMode }" @tab-change="onTabChange">
          <ElTabPane v-if="insightMode" :label="t('workbench.insight.tabBrief')" name="brief">
            <PerfInsightBrief
              :overview="overview"
              :risk="risk"
              :signing-rate="signingRate"
              :period-name="periodName"
              :brief-text="briefText"
              :loading="loading === 'brief'"
              :failed="briefFailed"
              :brief-only="briefOnly"
              @ask="ask"
              @navigate="navigate"
              @retry="loadBriefSection"
            />
          </ElTabPane>
          <template v-if="mode === 'performance' && !briefOnly">
            <ElTabPane :label="t('module_perf.insightAi.tabs.overview')" name="overview">
              <ElEmpty
                v-if="!overview"
                :image-size="60"
                :description="t('module_perf.insightAi.empty')"
              />
              <template v-else>
                <div class="insight-metrics">
                  <FaStatsCard
                    compact
                    :title="t('module_perf.insightAi.overview.effective')"
                    :value="overview.counts.effective"
                  />
                  <FaStatsCard
                    compact
                    :title="t('module_perf.insightAi.overview.pending')"
                    :value="overview.counts.pending"
                    tone="warning"
                  />
                  <FaStatsCard
                    compact
                    :title="t('module_perf.insightAi.overview.missing')"
                    :value="overview.counts.missing"
                    tone="info"
                  />
                  <FaStatsCard
                    compact
                    :title="t('module_perf.insightAi.overview.avgComprehensive')"
                    :value="overview.scores.comprehensive.average ?? '—'"
                    tone="primary"
                  />
                </div>

                <div class="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <FaChartCard
                    compact
                    :title="t('module_perf.insightAi.overview.scoreDistribution')"
                    :empty="!overview.score_distribution.length"
                    min-height="200px"
                  >
                    <FaBarChart
                      :data="overview.score_distribution.map((row) => row.count)"
                      :x-axis-data="overview.score_distribution.map((row) => row.name)"
                      height="200px"
                      bar-width="46%"
                    />
                  </FaChartCard>
                  <FaChartCard
                    compact
                    :title="t('module_perf.insightAi.overview.gradeDistribution')"
                    :empty="!overview.grade_distribution.length"
                    min-height="200px"
                  >
                    <FaRingChart
                      :data="
                        overview.grade_distribution.map((row) => ({
                          name: row.name,
                          value: row.count,
                        }))
                      "
                      height="176px"
                    />
                    <div class="mt-2 text-sm">
                      {{ t("module_perf.insightAi.overview.achievementRate") }}：
                      <b>{{ overview.achievement.achievement_rate ?? "—" }}%</b>
                      <span class="ml-2 text-xs text-(--el-text-color-secondary)">
                        {{ t("module_perf.insightAi.overview.achievementHint") }}
                      </span>
                    </div>
                  </FaChartCard>
                </div>

                <FaCard v-if="overview.gaps.length" class="mt-3">
                  <template #header>{{ t("module_perf.insightAi.overview.gaps") }}</template>
                  <div v-for="gap in overview.gaps" :key="gap.code" class="mb-1 text-sm">
                    <ElTag size="small" type="warning">{{ gap.count }}</ElTag>
                    <b class="ml-1">{{ gap.name }}</b>
                    <span class="ml-1 text-xs text-(--el-text-color-secondary)">{{
                      gap.detail
                    }}</span>
                  </div>
                </FaCard>

                <FaCard v-if="overview.strategy" class="mt-3">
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
                </FaCard>

                <FaTable
                  disable-row-drag
                  empty-height="auto"
                  height="auto"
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
                  <ElTableColumn
                    :label="t('module_perf.insightAi.overview.statusLabel')"
                    width="90"
                  >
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
                </FaTable>
              </template>
            </ElTabPane>

            <ElTabPane :label="t('module_perf.insightAi.tabs.trend')" name="trend">
              <ElEmpty
                v-if="!trend"
                :image-size="60"
                :description="t('module_perf.insightAi.empty')"
              />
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
                <FaChartCard
                  compact
                  :title="t('module_perf.insightAi.trend.score')"
                  :empty="!trendChart.length"
                  min-height="220px"
                >
                  <FaLineChart
                    :data="[
                      {
                        name: t('module_perf.insightAi.trend.score'),
                        data: trendChart.map((point) => point.score),
                        showAreaColor: true,
                        symbol: 'circle',
                        smooth: false,
                      },
                    ]"
                    :x-axis-data="trendChart.map((point) => point.period)"
                    height="220px"
                  />
                </FaChartCard>
                <FaTable
                  disable-row-drag
                  empty-height="auto"
                  height="auto"
                  class="mt-3"
                  :data="trend.series[0]?.points ?? []"
                  size="small"
                  border
                >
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
                </FaTable>

                <div v-if="trend.comparability.length" class="mt-3">
                  <div class="mb-1 text-sm font-medium">
                    {{ t("module_perf.insightAi.trend.comparability") }}
                  </div>
                  <div v-for="item in trend.comparability" :key="item.check" class="mb-1 text-xs">
                    <ElTag
                      size="small"
                      :type="
                        item.status === 'pass'
                          ? 'success'
                          : item.status === 'warn'
                            ? 'warning'
                            : 'info'
                      "
                    >
                      {{ t(`module_perf.insightAi.risk.${item.status}`) }}
                    </ElTag>
                    <span class="ml-1">{{ item.check }}：{{ item.note }}</span>
                  </div>
                </div>

                <FaTable
                  disable-row-drag
                  empty-height="auto"
                  height="auto"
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
                </FaTable>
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
                <FaTable
                  disable-row-drag
                  empty-height="auto"
                  height="auto"
                  :data="contribution.rows"
                  size="small"
                  border
                  max-height="420"
                >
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
                </FaTable>
                <p class="mt-2 text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.insightAi.contribution.boundary") }}
                </p>
              </template>
            </ElTabPane>

            <ElTabPane :label="t('module_perf.insightAi.tabs.risk')" name="risk">
              <ElEmpty
                v-if="!risk"
                :image-size="60"
                :description="t('module_perf.insightAi.empty')"
              />
              <AiRuleList v-else :items="risk.results">
                <template #action="{ item }">
                  <ElButton link type="primary" size="small" @click="askRisk(item)">
                    {{ t("module_perf.insightAi.risk.askAi") }}
                  </ElButton>
                </template>
              </AiRuleList>
            </ElTabPane>

            <!-- 工作台洞察不再单列报告页：报告能力保留，改为在对话中按需生成 -->
            <ElTabPane
              v-if="!insightMode"
              :label="t('module_perf.insightAi.tabs.report')"
              name="report"
            >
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
                <span
                  v-if="report"
                  class="insight-copy"
                  :title="t('module_perf.insightAi.report.copyMarkdown')"
                >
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
                <FaCard
                  compact
                  v-for="section in report.sections"
                  :key="`${section.code}-${section.title}`"
                  class="mb-3"
                >
                  <div class="mb-1 text-sm font-medium">{{ section.title }}</div>
                  <div v-if="section.content" class="whitespace-pre-wrap text-sm leading-6">
                    {{ section.content }}
                  </div>
                  <ul
                    v-if="section.items.length"
                    class="mt-1 mb-0 list-disc pl-5 text-xs leading-5"
                  >
                    <li v-for="(item, index) in section.items" :key="index">
                      {{ item.label }}：{{ item.value }}{{ item.unit ?? "" }}
                    </li>
                  </ul>
                  <div v-if="section.source" class="mt-1 text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.insightAi.report.source") }}：{{ section.source }}
                  </div>
                </FaCard>
                <div v-for="table in report.tables" :key="table.code" class="mb-3">
                  <div class="mb-1 text-sm font-medium">{{ table.title }}</div>
                  <FaTable
                    disable-row-drag
                    empty-height="auto"
                    height="auto"
                    :data="table.rows"
                    size="small"
                    border
                    max-height="280"
                  >
                    <ElTableColumn
                      v-for="column in table.columns"
                      :key="column.key"
                      :prop="column.key"
                      :label="column.label"
                      min-width="100"
                      show-overflow-tooltip
                    />
                  </FaTable>
                </div>
              </template>
            </ElTabPane>
          </template>

          <template v-else-if="mode === 'data'">
            <ElTabPane :label="t('module_perf.insightAi.tabs.quality')" name="quality">
              <ElEmpty
                v-if="!quality"
                :image-size="60"
                :description="t('module_perf.insightAi.empty')"
              />
              <template v-else>
                <div class="quality-dims mb-3 grid grid-cols-2 gap-2 md:grid-cols-3">
                  <FaCard
                    v-for="item in quality.dimensions"
                    :key="item.code"
                    compact
                    class="quality-dim"
                  >
                    <div class="quality-dim__head">
                      <span class="quality-dim__name">{{ item.name }}</span>
                      <ElTag size="small" :type="ruleTagType(item.status)">{{
                        t(`module_perf.insightAi.risk.${item.status}`)
                      }}</ElTag>
                    </div>
                    <div class="quality-dim__count" :class="{ 'is-clear': !item.findings }">
                      {{ t("module_perf.insightAi.quality.count", { count: item.findings }) }}
                    </div>
                    <p class="quality-dim__hint" :title="qualityHint(item)">
                      {{ qualityHint(item) }}
                    </p>
                  </FaCard>
                </div>
                <FaTable
                  disable-row-drag
                  empty-height="auto"
                  height="auto"
                  :data="quality.findings"
                  size="small"
                  border
                  max-height="420"
                >
                  <ElTableColumn
                    :label="t('module_perf.insightAi.quality.finding')"
                    min-width="160"
                  >
                    <template #default="{ row }">
                      <div class="quality-finding">
                        <span>{{ qualityFindingLabel(row as DataQualityFinding) }}</span>
                        <small>{{ qualityDimensionLabel(row.dimension) }}</small>
                      </div>
                    </template>
                  </ElTableColumn>
                  <ElTableColumn :label="t('module_perf.insightAi.quality.severity')" width="80">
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
                        {{ t(`module_perf.insightAi.risk.${row.severity}`) }}
                      </ElTag>
                    </template>
                  </ElTableColumn>
                  <ElTableColumn
                    :label="t('module_perf.insightAi.quality.object')"
                    min-width="150"
                    show-overflow-tooltip
                  >
                    <template #default="{ row }">{{ qualityObjectText(row.object) }}</template>
                  </ElTableColumn>
                  <ElTableColumn
                    :label="t('module_perf.insightAi.quality.detail')"
                    min-width="200"
                    show-overflow-tooltip
                  >
                    <template #default="{ row }">{{ qualityDetailText(row.detail) }}</template>
                  </ElTableColumn>
                  <ElTableColumn
                    prop="suggestion"
                    :label="t('module_perf.insightAi.quality.suggestion')"
                    min-width="180"
                    show-overflow-tooltip
                  />
                  <ElTableColumn
                    :label="t('module_perf.insightAi.quality.action')"
                    width="80"
                    align="center"
                    fixed="right"
                  >
                    <template #default="{ row }">
                      <ElButton
                        link
                        size="small"
                        class="quality-ask"
                        @click="askQuality(row as DataQualityFinding)"
                      >
                        {{ t("module_perf.insightAi.quality.ask") }}
                      </ElButton>
                    </template>
                  </ElTableColumn>
                </FaTable>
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
                <FaTable
                  disable-row-drag
                  empty-height="auto"
                  height="auto"
                  :data="coverage.rows"
                  size="small"
                  border
                  max-height="360"
                >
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
                  <ElTableColumn
                    :label="t('module_perf.insightAi.coverage.indicators')"
                    width="100"
                  >
                    <template #default="{ row }">
                      <ElTag size="small" :type="coverageTagType(row.demand_status)">{{
                        t(
                          `module_perf.evaluationAi.evidenceStatus.${row.demand_status}`,
                          row.demand_status
                        )
                      }}</ElTag>
                    </template>
                  </ElTableColumn>
                  <ElTableColumn
                    :label="t('module_perf.insightAi.coverage.matchMethod')"
                    width="110"
                  >
                    <template #default="{ row }">{{
                      coverageMatchLabel(row.match_method)
                    }}</template>
                  </ElTableColumn>
                  <ElTableColumn :label="t('module_perf.insightAi.coverage.demandIds')" width="110">
                    <template #default="{ row }">
                      {{
                        row.demand_ids.length
                          ? row.demand_ids.map((id: number) => `#${id}`).join(" ")
                          : "—"
                      }}
                    </template>
                  </ElTableColumn>
                </FaTable>
                <div class="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <FaCard>
                    <template #header>{{ t("module_perf.insightAi.coverage.deptGaps") }}</template>
                    <div
                      v-for="item in coverage.dept_gaps"
                      :key="item.dept_id"
                      class="mb-1 text-xs"
                    >
                      <b>{{ item.dept_name }}</b
                      >：{{ item.confirmed }}/{{ item.indicators }} （{{
                        item.coverage_rate ?? "—"
                      }}%）
                    </div>
                  </FaCard>
                  <FaCard>
                    <template #header>{{
                      t("module_perf.insightAi.coverage.duplicates")
                    }}</template>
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
                  </FaCard>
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
                    >{{ t("module_perf.insightAi.demand.drafts") }}
                    {{ demand.drafts.length }}</ElTag
                  >
                  <ElTag type="warning"
                    >{{ t("module_perf.insightAi.demand.reminders") }}
                    {{ demand.reminders.length }}</ElTag
                  >
                  <ElTag type="danger"
                    >{{ t("module_perf.insightAi.demand.checks") }}
                    {{ demand.checks.length }}</ElTag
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
                      {{ t("module_perf.insightAi.demand.provider") }}：{{
                        draft.provider_dept_name
                      }}
                    </span>
                  </div>
                  <div class="mt-1 text-xs">{{ draft.demand_content }}</div>
                  <div class="mt-1 text-xs text-(--el-text-color-secondary)">
                    {{ draft.reason }}
                  </div>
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
                  <FaTable
                    disable-row-drag
                    empty-height="auto"
                    height="auto"
                    :data="demand.reminders"
                    size="small"
                    border
                    max-height="240"
                  >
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
                    <ElTableColumn :label="t('module_perf.insightAi.coverage.status')" width="100">
                      <template #default="{ row }">{{ demandStatusLabel(row.status) }}</template>
                    </ElTableColumn>
                    <ElTableColumn :label="t('module_perf.insightAi.demand.deadline')" width="150">
                      <template #default="{ row }">{{ deadlineText(row.deadline) }}</template>
                    </ElTableColumn>
                    <ElTableColumn :label="t('module_perf.insightAi.demand.kind')" width="110">
                      <template #default="{ row }">
                        <ElTag size="small" :type="row.kind === 'overdue' ? 'danger' : 'warning'">
                          {{ t(`module_perf.insightAi.demand.kinds.${row.kind}`) }}
                        </ElTag>
                      </template>
                    </ElTableColumn>
                  </FaTable>
                </div>
                <div v-if="demand.checks.length" class="mt-3">
                  <div class="mb-1 text-sm font-medium">
                    {{ t("module_perf.insightAi.demand.checksTitle") }}
                  </div>
                  <AiRuleList :items="demand.checks" compact />
                </div>
              </template>
            </ElTabPane>
          </template>
        </ElTabs>
      </div>

      <!-- 底部固定提问区：复用 AgentChatCore 的 SSE / Trace / Artifact / 会话体系。
           深度分析页签把空间让给分析内容，这里只隐藏不卸载：会话、SSE 与滚动位置都保留 -->
      <div v-if="canChat" v-show="!insightMode || tab === 'brief'" class="insight-chat">
        <AgentChatCore
          ref="chatRef"
          compact
          :collapse-details="insightMode"
          :focus-artifacts="insightMode"
          :placeholder="t('workbench.insight.askPlaceholder')"
          :scene="chatScene"
          :context="chatContext"
        />
      </div>
    </div>
  </FaDrawer>
</template>

<script setup lang="ts">
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { useRouter } from "vue-router";
import { useAgentStore } from "@stores";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { isAgentRunning, requestState } from "@/components/ai-agent/state";
import AgentChatCore from "@/components/ai-agent/AgentChatCore.vue";
import { useAuth } from "@/hooks/core/useAuth";
import type { AgentScene } from "@/components/ai-agent/context";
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
  type DataQualityDimension,
  type DataQualityFinding,
  type DemandSuggestion,
} from "@/api/module_perf/analytics-ai";
import {
  achievementTagType,
  coverageTagType,
  reportToMarkdown,
  ruleTagType,
  trendTagType,
} from "./insight-ai";
import PerfInsightBrief from "./insight-brief.vue";

defineOptions({ name: "PerfInsightAiDrawer" });

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    briefOnly?: boolean;
    mode?: "performance" | "data";
    periodCode?: string;
    deptId?: number;
    orgType?: string;
    /** insight：工作台「智析 · 智能洞察」；analytics：业务页通用的智析 / 智数抽屉 */
    variant?: "analytics" | "insight";
    periodName?: string;
    /** 工作台 KPI：合约签约率，缺省时简报指标卡显示占位符 */
    signingRate?: number | null;
    /** 工作台确定性摘要，仅无分析权限时使用 */
    briefText?: string;
    /** 随追问发送的业务上下文（周期、部门、数据范围） */
    agentContext?: Record<string, unknown>;
    /** 抽屉标题与回复使用的头像场景；入口页按业务场景传入（strategy / data / embedded） */
    scene?: AgentScene;
  }>(),
  {
    mode: "performance",
    periodCode: "",
    deptId: undefined,
    orgType: "",
    variant: "analytics",
    periodName: "",
    signingRate: null,
    briefText: "",
    agentContext: undefined,
    scene: "embedded",
  }
);

const emit = defineEmits<{ "update:modelValue": [boolean]; refresh: [] }>();
const { t } = useI18n();
const router = useRouter();

const mode = computed(() => props.mode);
const insightMode = computed(() => props.variant === "insight");
const { hasAuth } = useAuth();
const canChat = computed(() => hasAuth("module_ai:agent:query"));
const chatScene = computed(() => (insightMode.value ? "workbench" : props.scene));
const chatContext = computed(() => ({
  period_code: props.periodCode,
  dept_id: props.deptId,
  org_type: props.orgType,
  ...props.agentContext,
  scene: chatScene.value,
}));
const drawerTitle = computed(() => {
  if (insightMode.value) return t("workbench.insight.title");
  if (mode.value === "data") return t("module_perf.insightAi.dataTitle");
  if (props.scene === "strategy") return t("module_perf.insightAi.strategyTitle");
  return t("module_perf.insightAi.title");
});
const headerSubtitle = computed(
  () => `${props.periodName || t("workbench.noPeriod")} · ${t("workbench.currentPeriod")}`
);
const deepTabs = computed(() => [
  { name: "overview", label: t("workbench.insight.nav.overview") },
  { name: "trend", label: t("workbench.insight.nav.trend") },
  { name: "contribution", label: t("workbench.insight.nav.contribution") },
  { name: "risk", label: t("workbench.insight.nav.risk") },
]);

const initialTab = () =>
  insightMode.value ? "brief" : mode.value === "data" ? "quality" : "overview";
const tab = ref(initialTab());
const lastDeepTab = ref("overview");
const loading = ref<"" | "refresh" | "report" | "brief">("");
const failed = ref(false);
const briefFailed = ref(false);
const chatRef = ref<InstanceType<typeof AgentChatCore> | null>(null);
const contentRef = ref<HTMLElement | null>(null);

const scope = ref<AnalyticsScope | null>(null);
const agent = useAgentStore();
const pendingAnalysis = ref(0);
const avatarState = computed(() => {
  const chat = agent.stateForScene(chatScene.value);
  if (isAgentRunning(chat)) return chat;
  if (loading.value || pendingAnalysis.value) return "thinking";
  if (chat !== "idle") return chat;
  return requestState(
    false,
    tab.value === "brief" ? briefFailed.value : failed.value,
    !!scope.value
  );
});
defineExpose({ avatarState });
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

/** 趋势图只画有生效结果的周期，缺值不补 0，避免造出实际不存在的走势。 */
const trendChart = computed(() =>
  (trend.value?.series[0]?.points ?? [])
    .filter((point) => point.evaluated && point.comprehensive_score != null)
    .map((point) => ({ period: point.period_code, score: Number(point.comprehensive_score) }))
);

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

/** 智能简报只用概览 + 风险两段确定性统计；无分析权限时退回工作台摘要。 */
async function loadBrief() {
  if (props.briefOnly) return;
  if (overview.value && risk.value) return;
  const previous = loading.value;
  if (!previous) loading.value = "brief";
  briefFailed.value = false;
  try {
    await Promise.all([
      overview.value ? Promise.resolve() : loadOverview(),
      risk.value ? Promise.resolve() : loadRisk(),
    ]);
  } catch {
    briefFailed.value = true;
  } finally {
    if (!previous) loading.value = "";
  }
}

/** 重试简报：清零已加载数据后重新取，避免失败缓存挡住重试。 */
function loadBriefSection() {
  overview.value = null;
  risk.value = null;
  void loadBrief();
}

async function loadAnalysis(load: () => Promise<void>) {
  pendingAnalysis.value++;
  try {
    await load();
  } finally {
    pendingAnalysis.value--;
  }
}

async function loadTab(name: string) {
  if (name === "brief") {
    await loadBrief();
    return;
  }
  if (props.briefOnly) return;
  if (mode.value === "data") {
    if (name === "quality" && !quality.value) await loadAnalysis(loadQuality);
    if (name === "coverage" && !coverage.value) await loadAnalysis(loadCoverage);
    if (name === "demand" && !demand.value) await loadAnalysis(loadDemand);
    return;
  }
  if (name === "overview" && !overview.value) await loadAnalysis(loadOverview);
  if (name === "trend" && !trend.value) await loadAnalysis(loadTrend);
  if (name === "contribution" && !contribution.value) await loadAnalysis(loadContribution);
  if (name === "risk" && !risk.value) await loadAnalysis(loadRisk);
  if (name === "report" && !report.value) await loadReport(false);
}

async function onTabChange(name: string | number) {
  const key = String(name);
  failed.value = false;
  if (key !== "brief") lastDeepTab.value = key;
  // 新的分析内容从顶部读起，不沿用上一页签的滚动位置。
  if (contentRef.value) contentRef.value.scrollTop = 0;
  try {
    await loadTab(key);
  } catch {
    failed.value = true;
  }
}

/** 一级 / 二级导航直接切换：ElTabs 程序化切换不会触发 tab-change，这里显式加载。 */
function selectTab(name: string) {
  if (tab.value === name) return;
  tab.value = name;
  void onTabChange(name);
}

async function refresh() {
  // 无分析权限时简报只有工作台摘要，刷新交由页面重新取数。
  if (insightMode.value && props.briefOnly) {
    emit("refresh");
    return;
  }
  loading.value = "refresh";
  failed.value = false;
  briefFailed.value = false;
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
  briefFailed.value = false;
  try {
    await loadTab(tab.value);
  } catch {
    failed.value = true;
  }
}

/** 风险条目一键问 AI：自动带上风险类型、业务对象、周期、数据快照与证据位置。 */
function askRisk(item: {
  code?: string;
  name?: string;
  object?: string;
  facts?: string[];
  location?: string;
  suggestion?: string;
}) {
  const current = risk.value?.scope;
  const period = current?.period_code || props.periodCode || "";
  const parts = [
    `请解释这个风险并给出处置建议：${item.name || item.code || "未命名风险"}`,
    item.code ? `风险类型：${item.code}` : "",
    item.object ? `业务对象：${item.object}` : "",
    period ? `考核周期：${period}` : "",
    current?.dept_name ? `部门：${current.dept_name}` : "",
    item.facts?.length ? `数据快照：${item.facts.slice(0, 3).join("；")}` : "",
    item.location ? `证据位置：${item.location}` : "",
    item.suggestion ? `已有建议：${item.suggestion}` : "",
  ].filter(Boolean);
  ask(parts.join("。") + "。请按当前范围核对后再下结论。", { followup: "risk" });
}

/** 从风险条目或推荐追问直接发起关联追问，复用抽屉内的同一会话。 */
function ask(prompt: string, context?: Record<string, unknown>) {
  if (!prompt) return;
  // 深度分析不展示对话区：先把会话所在的简报页签切回来，避免问题投进看不见的区域。
  if (insightMode.value && tab.value !== "brief") selectTab("brief");
  void chatRef.value?.ask(prompt, context);
}

const QUALITY_DIMENSION_FALLBACK: Record<string, string> = {
  completeness: "完整性",
  uniqueness: "唯一性",
  consistency: "一致性",
  timeliness: "时效性",
  validity: "有效性",
  traceability: "可追溯性",
};

const QUALITY_STATUS_TEXT: Record<string, string> = {
  pending_review: "待初审",
  pending_emt: "待分管EMT审批",
  pending_coo: "待COO审批",
  pending_ceo: "待CEO审批",
  ceo_approved: "已审批通过",
  rejected: "已驳回",
  unsigned: "未签约",
  sign_initiated: "发起签约",
  party_b_signed: "乙方已签",
  both_signed: "双方已签",
  sign_rejected: "签约驳回",
};

const ISO_TIME = /(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?/g;

function qualityDimensionLabel(code: string) {
  return (
    quality.value?.dimensions.find((item) => item.code === code)?.name ||
    QUALITY_DIMENSION_FALLBACK[code] ||
    ""
  );
}

/** 异常编码沿用数据中心的规则文案；未知编码不把内部标识直接展示给用户。 */
function qualityRuleLabel(code: string) {
  const key = `module_perf.dataCenter.rules.${code}`;
  const label = t(key);
  return label === key ? "" : label;
}

function qualityFindingLabel(row: DataQualityFinding) {
  const dimension = qualityDimensionLabel(row.dimension);
  return (
    qualityRuleLabel(row.code) ||
    (row.name && row.name !== row.code ? row.name : "") ||
    (dimension ? `${dimension}异常` : "数据质量问题")
  );
}

function qualityHumanize(text: string) {
  return Object.entries(QUALITY_STATUS_TEXT).reduce(
    (acc, [code, label]) => acc.split(code).join(label),
    text
  );
}

/** 技术对象串 → 业务说法：合约 #271 · 待审批；有名称时不再展示内部数字 ID。 */
function qualityObjectText(raw: string) {
  if (!raw) return "—";
  const text = raw
    .replace(/contract#(\d+)\s+([^·]+?)\s*·\s*/g, (_, id, dept) => {
      const name = String(dept).trim();
      return `合约 #${id}${/^\d+$/.test(name) ? "" : `（${name}）`} · `;
    })
    .replace(/\bdept#(\d+)\s*(.*)$/g, (_, id, name) => `部门 ${String(name).trim() || `#${id}`}`)
    .replace(/\bindex#(\d+)\s*(.*)$/g, (_, id, name) => `指标 ${String(name).trim() || `#${id}`}`)
    .replace(
      /\bperf_summary#(\d+)\s*(.*)$/g,
      (_, id, name) => `绩效汇总 ${String(name).trim() || `#${id}`}`
    )
    .replace(/\bdomain#feishu_org\s*/g, "")
    .replace(/\bbatch#\S+.*$/g, "同步批次");
  return qualityHumanize(text).replace(/\s+/g, " ").trim() || "—";
}

function qualityDateTime(value: string) {
  return value.replace(ISO_TIME, "$1 $2");
}

function qualityDetailText(detail: string) {
  return qualityHumanize(qualityDateTime(detail || "")).replace(/批次\s*sync_\d+/g, "本次同步批次");
}

/** 维度卡片只给一句短说明：优先第一条同类异常，详情统一看下方表格。 */
function qualityHint(item: DataQualityDimension) {
  if (!item.findings) return t("module_perf.insightAi.quality.noFinding");
  const row = quality.value?.findings.find((finding) => finding.dimension === item.code);
  if (!row) return qualityDimensionLabel(item.code);
  const label = qualityFindingLabel(row);
  const object = qualityObjectText(row.object);
  return object && !label.includes(object) ? `${label}：${object}` : label;
}

/** 异常一行问 AI：问题保持简短，诊断结果作为上下文发送，避免重复查数。 */
function askQuality(row: DataQualityFinding) {
  const current = quality.value?.scope;
  const label = qualityFindingLabel(row);
  const note = [
    `数据异常：${label}`,
    qualityDimensionLabel(row.dimension) ? `所属维度：${qualityDimensionLabel(row.dimension)}` : "",
    `异常对象：${qualityObjectText(row.object)}`,
    row.detail ? `异常现象：${qualityDetailText(row.detail)}` : "",
    row.suggestion ? `已有建议：${row.suggestion}` : "",
    current?.period_code ? `考核周期：${current.period_code}` : "",
    current?.dept_name ? `部门范围：${current.dept_name}` : "",
    "回答要求：用 3 条要点分别说明原因、影响范围、处理建议，总共不超过 150 字；不编造未提供的数据。",
  ]
    .filter(Boolean)
    .join("；")
    .slice(0, 900);
  ask(`分析「${label}」异常的原因、影响范围和处理建议。`, {
    followup: "data",
    page_note: note,
    ...(current?.period_code ? { period_code: current.period_code } : {}),
    ...(current?.dept_id ? { dept_id: current.dept_id } : {}),
  });
}

function coverageMatchLabel(value: string) {
  const key = `module_perf.insightAi.coverage.matchMethods.${value}`;
  const label = t(key);
  return label === key ? "—" : label;
}

function demandStatusLabel(value: string) {
  if (!value) return "—";
  const key = `module_perf.demand.status.${value}`;
  const label = t(key);
  return label === key ? value : label;
}

function deadlineText(value: string) {
  return value ? qualityDateTime(value) : "—";
}

function navigate(routeName: string) {
  if (router.hasRoute(routeName)) void router.push({ name: routeName });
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
    tab.value = initialTab();
    // 关闭再打开保留已加载的分析结果，只有首开才取数。
    if (!scope.value || tab.value === "brief") void loadInitial();
  }
);

watch(
  [
    () => props.periodCode,
    () => props.deptId,
    () => props.orgType,
    () => props.mode,
    () => props.variant,
  ],
  () => {
    scope.value = null;
    overview.value = null;
    trend.value = null;
    contribution.value = null;
    risk.value = null;
    report.value = null;
    quality.value = null;
    coverage.value = null;
    demand.value = null;
    briefFailed.value = false;
    lastDeepTab.value = "overview";
    tab.value = initialTab();
    if (props.modelValue) void loadInitial();
  }
);
</script>

<style scoped>
.insight-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

@media (width >= 768px) {
  .insight-metrics {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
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

.insight-rule {
  padding: 8px 10px;
  margin-bottom: 8px;
  background: var(--el-fill-color-lighter);
  border-radius: 6px;
}

/* ==================== 智数 · 数据智能 ==================== */

/* 六维卡片：只留状态、问题数与一句说明，详细依据看下方表格 */
.quality-dim {
  --quality-accent: var(--ai-avatar-data-deep);
}

.quality-dim__head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}

.quality-dim__name {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-primary);
}

.quality-dim__count {
  margin-top: 6px;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--quality-accent);
}

.quality-dim__count.is-clear {
  font-weight: var(--font-weight-regular);
  color: var(--el-text-color-placeholder);
}

.quality-dim__hint {
  display: -webkit-box;
  margin: 4px 0 0;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  -webkit-box-orient: vertical;
}

.quality-finding {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.quality-finding span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.quality-finding small {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

.quality-ask {
  font-weight: var(--font-weight-medium);
  color: var(--ai-avatar-data-deep);
}

.quality-ask:hover {
  color: color-mix(in srgb, var(--ai-avatar-data-deep) 82%, var(--el-text-color-primary));
}

/* 智数与对话使用同一档表格字号 */
.insight-shell.is-data .insight-content :deep(.el-table) {
  font-size: var(--font-size-data);
}

.insight-shell.is-data .insight-content :deep(th.el-table__cell) {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
}

.insight-shell.is-data .insight-content :deep(td.el-table__cell) {
  font-weight: var(--font-weight-regular);
}

/* 智数保持智慧紫：页签、按钮与头像同一色系 */
.insight-shell.is-data :deep(.el-tabs__item.is-active),
.insight-shell.is-data :deep(.el-tabs__item:hover) {
  color: var(--ai-avatar-data-deep);
}

.insight-shell.is-data :deep(.el-tabs__active-bar) {
  background-color: var(--ai-avatar-data-deep);
}

/* 智析抽屉（绩效分析 / 战略分析）沿用科技蓝 */
.insight-shell:not(.is-data) :deep(.el-tabs__item.is-active),
.insight-shell:not(.is-data) :deep(.el-tabs__item:hover) {
  color: var(--ai-avatar-strategy-deep);
}

.insight-shell:not(.is-data) :deep(.el-tabs__active-bar) {
  background-color: var(--ai-avatar-strategy-deep);
}

/* ==================== 工作台「智析 · 智能洞察」 ==================== */

/* 抽屉头部与主体改为自定义布局：头部贴紧内容，主体纵向三段 */
:global(.insight-drawer-header) {
  padding: 14px 20px !important;
  margin-bottom: 0 !important;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.insight-drawer-body) {
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}

.insight-shell {
  /* 智析统一科技蓝；智数在下方 .is-data 覆盖为智慧紫。 */
  --insight-accent: var(--ai-avatar-strategy-deep);

  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.insight-head {
  display: flex;
  gap: 12px;
  align-items: center;
  width: 100%;
  padding-right: 8px;
}

.insight-head__avatar {
  display: block;
  flex: none;
  width: 40px;
  height: 40px;
}

.insight-head__copy {
  flex: 1;
  min-width: 0;
}

.insight-head__title {
  margin: 0;
  font-size: var(--font-size-h2);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.insight-head__period {
  margin: 2px 0 0;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
}

.insight-head__actions {
  display: flex;
  flex: none;
  gap: 4px;
  align-items: center;
}

.insight-head__btn {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  font-size: var(--font-size-h3);
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: 8px;
}

.insight-head__btn:hover:not(:disabled) {
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
}

.insight-head__btn:disabled {
  cursor: default;
  opacity: 0.6;
}

.insight-head__btn .is-spinning {
  animation: insight-spin 0.9s linear infinite;
}

@keyframes insight-spin {
  to {
    transform: rotate(360deg);
  }
}

.insight-nav {
  flex: none;
  padding: 4px 20px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.insight-nav__level {
  display: flex;
  gap: 20px;
  align-items: center;
}

.insight-nav__level button {
  padding: 8px 0;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: none;
  border: 0;
  border-bottom: 2px solid transparent;
  transition: color 0.15s ease;
}

.insight-nav__level button:hover {
  color: var(--el-text-color-primary);
}

.insight-nav__level button.is-active {
  font-weight: var(--font-weight-semibold);
  color: var(--insight-accent);
  border-bottom-color: var(--insight-accent);
}

.insight-nav__level.is-sub {
  gap: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.insight-nav__level.is-sub button {
  padding: 6px 0;
  font-size: var(--font-size-data);
  border-bottom-width: 2px;
}

.insight-content.is-scroll {
  flex: 1;
  /* 对话区最多占 60%，简报仍保留可滚动的最小高度。 */
  min-height: 240px;
  padding: 16px 20px;
  overflow-y: auto;
  scrollbar-gutter: stable;
  overscroll-behavior: contain;
}

/* 一级导航已经承担切换，ElTabs 头部在洞察模式下隐藏 */
:deep(.el-tabs.is-headerless > .el-tabs__header) {
  display: none;
}

:deep(.el-tabs.is-headerless > .el-tabs__content) {
  padding: 0;
  overflow: visible;
}

.insight-meta {
  margin-bottom: 12px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.insight-meta summary {
  cursor: pointer;
}

.insight-meta dl {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 4px 16px;
  margin: 8px 0 0;
}

.insight-meta dl div {
  display: flex;
  gap: 6px;
}

.insight-meta dt {
  color: var(--el-text-color-placeholder);
}

.insight-meta dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.insight-chat {
  display: flex;
  flex: 0 1 auto;
  flex-direction: column;
  min-height: 0;
  /* 长回答获得更多高度；空会话仍按输入框高度收缩。 */
  max-height: 60%;
  overflow: hidden;
  border-top: 1px solid var(--el-border-color-lighter);
}

.insight-chat :deep(.agent-chat) {
  flex: 1 1 auto;
  height: auto;
  min-height: 0;
}

/* 洞察对话的阅读档位：正文 14 / 表格 13 / 辅助信息 12，段落间距统一。 */
.insight-chat :deep(.agent-chat__markdown.markdown-content) {
  font-size: 14px;
  line-height: 1.7;
}

.insight-chat :deep(.agent-chat__markdown :is(p, li)) {
  font-size: 14px;
  line-height: 1.7;
}

.insight-chat :deep(.agent-chat__markdown p) {
  margin: 0 0 8px;
}

.insight-chat :deep(.agent-chat__markdown p:last-child) {
  margin-bottom: 0;
}

.insight-chat :deep(.agent-chat__markdown :is(ul, ol)) {
  /* Tailwind preflight 去掉了列表标记，洞察回答按列表展示时补回来。 */
  padding-left: 18px;
  margin: 0 0 8px;
  list-style: disc;
}

.insight-chat :deep(.agent-chat__markdown ol) {
  list-style: decimal;
}

.insight-chat :deep(.agent-chat__markdown table) {
  font-size: 13px;
}

.insight-chat :deep(.agent-chat__markdown :is(th, td)) {
  padding: 6px 10px;
  font-size: 13px;
}

.insight-chat :deep(.agent-chat__done),
.insight-chat :deep(.agent-chat__message-actions),
.insight-chat :deep(.agent-result__hint),
.insight-chat :deep(.agent-metric__label),
.insight-chat :deep(.agent-metric__meta),
.insight-chat :deep(.agent-trace),
.insight-chat :deep(.agent-trace__meta) {
  font-size: 12px;
}

.insight-chat :deep(.agent-table-scroll .el-table),
.insight-chat :deep(.agent-table-scroll :is(th, td)) {
  font-size: 13px;
}
</style>
