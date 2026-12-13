<!-- 数据合集：考核阶段数据统一收集与归档台账（需求提报 / 运营直传 / 数仓对接 → 回传 → 核对） -->
<template>
  <div class="fa-full-height ops-page">
    <!-- 筛选：周期 / 来源 / 状态 / 关键词；数仓目录放列表工具条 -->
    <FaSearchBar
      v-show="showSearchBar"
      v-model="filters"
      class="shrink-0"
      :items="searchItems"
      :span="6"
      :is-expand="false"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      @search="handleSearch"
      @reset="handleReset"
    >
      <template #actions>
        <ElButton
          v-if="hasAuth('module_perf:demand:query')"
          plain
          :title="t('module_perf.insightAi.openDataHint')"
          @click="insightVisible = true"
        >
          <span class="mr-1.5 inline-block h-[30px] w-[30px] shrink-0"
            ><AgentAvatar :state="assistantPanel?.avatarState" scene="data"
          /></span>
          <span>{{ t("module_perf.insightAi.openData") }}</span>
        </ElButton>
      </template>
    </FaSearchBar>

    <!-- 统计卡：与列表同一筛选口径 -->
    <div class="ops-stats">
      <FaStatsCard
        compact
        tone="info"
        :title="t('module_perf.demand.statTotal')"
        :tip="t('module_perf.demand.statTotalDesc')"
        :value="progress?.total ?? 0"
      />
      <FaStatsCard
        compact
        tone="success"
        :title="t('module_perf.demand.statDone')"
        :tip="t('module_perf.demand.statDoneDesc')"
        :value="progress?.completed ?? 0"
      />
      <FaStatsCard
        compact
        tone="primary"
        :title="t('module_perf.demand.statUpdating')"
        :tip="t('module_perf.demand.statUpdatingDesc')"
        :value="progress?.updating ?? 0"
      />
      <FaStatsCard
        compact
        tone="danger"
        :title="t('module_perf.demand.statPending')"
        :tip="t('module_perf.demand.statPendingDesc')"
        :value="(progress?.pending_takeover ?? 0) + (progress?.overdue ?? 0)"
      />
    </div>

    <!-- 三大主操作入口（仅运营/管理员） -->
    <div v-if="canCreate" class="grid grid-cols-1 gap-(--fa-card-gap) lg:grid-cols-3">
      <FaCard as="button" type="button" class="action-card is-biz" @click="openBiz">
        <span class="action-card__icon"><FaSvgIcon icon="ri:file-list-3-line" /></span>
        <span class="inline-flex items-center gap-1 fa-card-title">
          {{ t("module_perf.demand.actionBiz") }}
          <FaInfoTip :content="t('module_perf.demand.actionBizDesc')" />
        </span>
      </FaCard>
      <FaCard as="button" type="button" class="action-card is-ops" @click="openOps">
        <span class="action-card__icon"><FaSvgIcon icon="ri:upload-cloud-2-line" /></span>
        <span class="inline-flex items-center gap-1 fa-card-title">
          {{ t("module_perf.demand.actionOps") }}
          <FaInfoTip :content="t('module_perf.demand.actionOpsDesc')" />
        </span>
      </FaCard>
      <FaCard as="button" type="button" class="action-card is-dw" @click="openDw">
        <span class="action-card__icon"><FaSvgIcon icon="ri:flashlight-line" /></span>
        <span class="inline-flex items-center gap-1 fa-card-title">
          {{ t("module_perf.demand.actionDw") }}
          <FaInfoTip :content="t('module_perf.demand.actionDwDesc')" />
        </span>
      </FaCard>
    </div>
    <FaCard class="fa-table-card">
      <FaTableHeader
        v-model:showSearchBar="showSearchBar"
        layout="search,refresh,fullscreen"
        :loading="loading"
        @refresh="refreshAll"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-3">
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.index.library.total", { total: pagination.total }) }}
            </span>

            <ElButton v-if="canOps" :icon="Setting" @click="openCatalog">
              {{ t("module_perf.demand.catalogTitle") }}
            </ElButton>
          </div>
        </template>
      </FaTableHeader>
      <FaTable
        :loading="loading"
        row-key="id"
        :data="data"
        :columns="visibleColumns"
        :pagination="pagination"
        :empty-text="t('module_perf.demand.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <!-- 数据需求提报 -->
    <FaDialog
      v-model="bizDialog.visible"
      :title="bizDialog.title"
      width="620px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="create"
      :confirm-text="t('module_perf.demand.bizSubmit')"
      :confirm-loading="bizSubmitLoading"
      @cancel="bizHandleClose"
      @close="bizHandleClose"
      @confirm="bizHandleSubmit()"
    >
      <ElAlert type="info" :closable="false" class="mb-3" :title="t('module_perf.demand.bizTip')" />
      <FaForm
        :key="bizFormRenderKey"
        ref="bizFormRef"
        v-model="bizForm"
        :items="bizFormItems"
        :rules="bizRules"
        label-position="top"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 上传数据（运营直传） -->
    <FaDialog
      v-model="opsDialog.visible"
      :title="t('module_perf.demand.opsTitle')"
      width="620px"
      form-mode="create"
      :confirm-text="t('module_perf.demand.opsSubmit')"
      :confirm-loading="opsDialog.submitting"
      @cancel="opsDialog.visible = false"
      @close="opsDialog.visible = false"
      @confirm="submitOps"
    >
      <ElAlert
        type="success"
        :closable="false"
        class="mb-3"
        :title="t('module_perf.demand.opsTip')"
      />
      <div class="flex flex-col gap-3">
        <div class="grid grid-cols-2 gap-3">
          <div>
            <div class="mb-1 text-data">{{ t("module_perf.demand.period") }} *</div>
            <ElSelect
              v-model="opsForm.period_id"
              class="w-full"
              :placeholder="t('module_perf.demand.periodPlaceholder')"
            >
              <ElOption
                v-for="item in periodOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </ElSelect>
          </div>
          <div>
            <div class="mb-1 text-data">{{ t("module_perf.demand.demand") }} *</div>
            <ElInput
              v-model="opsForm.demand_content"
              maxlength="2000"
              :placeholder="t('module_perf.demand.opsNamePlaceholder')"
            />
          </div>
        </div>
        <div>
          <div class="mb-1 text-data">{{ t("module_perf.demand.description") }}</div>
          <ElInput
            v-model="opsForm.demand_description"
            type="textarea"
            :rows="2"
            maxlength="5000"
            :placeholder="t('module_perf.demand.opsDescPlaceholder')"
          />
        </div>
        <div>
          <div class="mb-1 text-data">
            {{ t("module_perf.demand.uploadAttachment") }}（{{
              t("module_perf.demand.needFileOrLink")
            }}）
          </div>
          <DeliveryEditor v-model="opsForm" :disabled="opsDialog.submitting" />
        </div>
      </div>
    </FaDialog>

    <!-- 数仓数据对接 -->
    <FaDialog
      v-model="dwDialog.visible"
      :title="t('module_perf.demand.dwTitle')"
      width="620px"
      form-mode="create"
      :confirm-text="t('module_perf.demand.dwSubmit')"
      :confirm-loading="dwDialog.submitting"
      @cancel="dwDialog.visible = false"
      @close="dwDialog.visible = false"
      @confirm="submitDw"
    >
      <ElAlert type="info" :closable="false" class="mb-3" :title="t('module_perf.demand.dwTip')" />
      <div class="flex flex-col gap-3">
        <div class="grid grid-cols-2 gap-3">
          <div>
            <div class="mb-1 text-data">{{ t("module_perf.demand.period") }} *</div>
            <ElSelect
              v-model="dwForm.period_id"
              class="w-full"
              :placeholder="t('module_perf.demand.periodPlaceholder')"
            >
              <ElOption
                v-for="item in periodOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </ElSelect>
          </div>
          <div>
            <div class="mb-1 text-data">{{ t("module_perf.demand.dwOwner") }} *</div>
            <ElSelect
              v-model="dwForm.owner_id"
              class="w-full"
              filterable
              :placeholder="t('module_perf.demand.ownerPlaceholder')"
            >
              <ElOption
                v-for="item in userOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </ElSelect>
          </div>
        </div>
        <div>
          <div class="mb-1 text-data">{{ t("module_perf.demand.dwTables") }} *</div>
          <div class="max-h-56 overflow-y-auto rounded-md border border-(--el-border-color)">
            <ElCheckboxGroup v-model="dwForm.tables" class="!block">
              <label
                v-for="table in dwTables"
                :key="table.id"
                class="flex cursor-pointer items-start gap-2 border-b border-(--el-border-color-lighter) px-3 py-2 last:border-b-0 hover:bg-(--el-fill-color-light)"
              >
                <ElCheckbox :value="table.name" class="mt-0.5" />
                <span>
                  <span class="font-medium">{{ table.name }}</span>
                  <ElTag size="small" type="primary" effect="plain" class="ml-1.5">{{
                    table.domain
                  }}</ElTag>
                  <span class="mt-0.5 block text-xs text-(--el-text-color-secondary)">{{
                    table.description
                  }}</span>
                </span>
              </label>
            </ElCheckboxGroup>
            <label
              class="flex cursor-pointer items-start gap-2 border-t border-dashed border-(--el-border-color) bg-(--el-color-primary-light-9) px-3 py-2"
            >
              <ElCheckbox v-model="dwForm.other" class="mt-0.5" />
              <span>
                <span class="font-semibold text-(--el-color-primary)">{{
                  t("module_perf.demand.dwOther")
                }}</span>
                <span class="mt-0.5 block text-xs text-(--el-text-color-secondary)">{{
                  t("module_perf.demand.dwOtherDesc")
                }}</span>
              </span>
            </label>
          </div>
        </div>
        <div
          v-if="dwForm.other"
          class="rounded-md border border-dashed border-(--el-color-primary-light-5) bg-(--el-color-primary-light-9) p-3"
        >
          <div class="mb-1 text-data">{{ t("module_perf.demand.dwCustomName") }} *</div>
          <ElInput
            v-model="dwForm.custom_name"
            maxlength="2000"
            :placeholder="t('module_perf.demand.dwCustomNamePlaceholder')"
          />
          <div class="mt-3 mb-1 text-data">{{ t("module_perf.demand.dwCustomDesc") }} *</div>
          <ElInput
            v-model="dwForm.custom_desc"
            type="textarea"
            :rows="3"
            maxlength="5000"
            :placeholder="t('module_perf.demand.dwCustomDescPlaceholder')"
          />
        </div>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <div class="mb-1 text-data">{{ t("module_perf.demand.dwDeadline") }}</div>
            <ElDatePicker
              v-model="dwForm.deadline"
              type="date"
              class="w-full"
              value-format="YYYY-MM-DD"
              :placeholder="t('module_perf.demand.deadlinePlaceholder')"
            />
          </div>
          <div>
            <div class="mb-1 text-data">{{ t("module_perf.demand.dwRemark") }}</div>
            <ElInput
              v-model="dwForm.remark"
              maxlength="200"
              :placeholder="t('module_perf.demand.dwRemarkPlaceholder')"
            />
          </div>
        </div>
      </div>
    </FaDialog>

    <!-- 上传回传数据（数据提供人 / 运营） -->
    <FaDialog
      v-model="deliverDialog.visible"
      :title="t('module_perf.demand.deliverTitle')"
      width="620px"
      form-mode="update"
      :confirm-text="t('module_perf.demand.deliverSubmit')"
      :confirm-loading="deliverDialog.submitting"
      @cancel="deliverDialog.visible = false"
      @close="deliverDialog.visible = false"
      @confirm="submitDeliver"
    >
      <ElAlert
        type="info"
        :closable="false"
        class="mb-3"
        :title="t('module_perf.demand.deliverTip')"
      />
      <div class="flex flex-col gap-3">
        <div>
          <div class="mb-1 text-data">{{ t("module_perf.demand.deliverDoc") }}</div>
          <ElInput :model-value="deliverDialog.row?.demand_content" disabled />
        </div>
        <div>
          <div class="mb-1 text-data">{{ t("module_perf.demand.attachmentsLabel") }}</div>
          <DeliveryEditor v-model="deliverForm" :disabled="deliverDialog.submitting" />
        </div>
        <div>
          <div class="mb-1 text-data">{{ t("module_perf.demand.updateNote") }}</div>
          <ElInput
            v-model="deliverForm.update_note"
            type="textarea"
            :rows="2"
            maxlength="5000"
            :placeholder="t('module_perf.demand.updateNotePlaceholder')"
          />
        </div>
        <div>
          <div class="mb-1 text-data">{{ t("module_perf.demand.deptInternalNote") }}</div>
          <ElInput
            v-model="deliverForm.dept_internal_note"
            type="textarea"
            :rows="2"
            maxlength="5000"
            :placeholder="t('module_perf.demand.deptInternalNotePlaceholder')"
          />
        </div>
      </div>
    </FaDialog>

    <!-- 维护数仓表目录 -->
    <FaDialog
      v-model="catalogDialog.visible"
      :title="t('module_perf.demand.catalogTitle')"
      width="620px"
      form-mode="detail"
      @cancel="catalogDialog.visible = false"
      @close="catalogDialog.visible = false"
    >
      <ElAlert
        type="info"
        :closable="false"
        class="mb-3"
        :title="t('module_perf.demand.catalogTip')"
      />
      <div
        v-loading="catalogDialog.loading"
        class="mb-3 max-h-56 overflow-y-auto rounded-md border border-(--el-border-color)"
      >
        <div
          v-for="table in dwTables"
          :key="table.id"
          class="flex items-start justify-between gap-2 border-b border-(--el-border-color-lighter) px-3 py-2 last:border-b-0"
        >
          <div>
            <span class="font-medium">{{ table.name }}</span>
            <ElTag size="small" type="primary" effect="plain" class="ml-1.5">{{
              table.domain
            }}</ElTag>
            <div class="mt-0.5 text-xs text-(--el-text-color-secondary)">
              {{ table.description }}
            </div>
          </div>
          <ElButton link type="danger" size="small" @click="removeCatalog(table)">
            {{ t("module_perf.demand.catalogRemove") }}
          </ElButton>
        </div>
        <ElEmpty
          v-if="!catalogDialog.loading && !dwTables.length"
          :image-size="50"
          :description="t('module_perf.demand.catalogEmpty')"
        />
      </div>
      <div class="grid grid-cols-2 gap-2">
        <ElInput
          v-model="catalogForm.name"
          maxlength="128"
          :placeholder="t('module_perf.demand.catalogName')"
        />
        <ElInput
          v-model="catalogForm.description"
          maxlength="2000"
          :placeholder="t('module_perf.demand.catalogDesc')"
        />
      </div>
      <ElButton class="mt-2" :loading="catalogDialog.adding" @click="addCatalog">
        {{ t("module_perf.demand.catalogAdd") }}
      </ElButton>
    </FaDialog>

    <!-- 编辑单据（基础信息 + 填报段，字段权限由后端与 usePerfFieldPermissions 双重控制） -->
    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="860px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="update"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <FaForm
        :key="formRenderKey"
        ref="dataFormRef"
        v-model="formData"
        :items="formItems"
        :rules="rules"
        label-position="top"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        scrollbar
        max-height="70vh"
        class="crud-dialog-art-form"
      >
        <template #supporting_indexes>
          <ElSelect
            v-model="selectedIndexIds"
            class="w-full"
            multiple
            filterable
            remote
            collapse-tags
            collapse-tags-tooltip
            :remote-method="searchIndexes"
            :loading="indexLoading"
            :disabled="!fieldEditable('supportIndices')"
            :placeholder="t('module_perf.demand.indexPlaceholder')"
          >
            <ElOption
              v-for="option in indexSelectOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </ElSelect>
        </template>
        <template #attachments>
          <DeliveryEditor
            v-model="formData"
            part="attachments"
            :disabled="!fieldEditable('dataAttachments')"
          />
        </template>
        <template #data_links>
          <DeliveryEditor v-model="formData" part="links" :disabled="!fieldEditable('dataLinks')" />
        </template>
      </FaForm>
    </FaDialog>

    <!-- 分配：运营指派承接部门/负责人/截止时间 -->
    <FaDialog
      v-model="assignDialogVisible"
      :title="t('module_perf.demand.assignTitle')"
      width="520px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="update"
      :confirm-loading="assignLoading"
      @cancel="assignDialogVisible = false"
      @close="assignDialogVisible = false"
      @confirm="handleAssignSubmit"
    >
      <FaForm
        v-model="assignForm"
        :items="assignFormItems"
        label-position="top"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 详情：只读展示 + 历史记录 + 业务动作 -->
    <FaDrawer
      v-model="detailVisible"
      :title="t('module_perf.demand.detailTitle')"
      size="66%"
      @close="detailVisible = false"
    >
      <div v-if="detailRow" class="flex flex-col gap-4 pb-4">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-lg font-semibold">{{ detailRow.demand_content }}</span>
          <ElTag :type="statusMeta(detailRow).type" size="small">{{
            statusMeta(detailRow).label
          }}</ElTag>
          <ElTag
            v-if="detailRow.is_overdue && detailRow.status !== 'completed'"
            type="danger"
            size="small"
          >
            {{ t("module_perf.demand.status.overdue") }}
          </ElTag>
        </div>

        <ElDescriptions :column="2" border>
          <ElDescriptionsItem :label="t('module_perf.demand.colSource')">
            {{ sourceLabel(detailRow.source_type) }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.period')">
            {{ detailRow.period_code || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.category')">
            {{ detailRow.category || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.dataSource')">
            {{ detailRow.data_source || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.providerDept')">
            {{ detailRow.provider_dept_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.owner')">
            {{ detailRow.owner_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.deadline')">
            {{ detailRow.deadline || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.appliedDepts')">
            {{ appliedDeptNames(detailRow) || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.supportingIndexes')" :span="2">
            <div class="flex flex-wrap gap-1">
              <ElTag
                v-for="ref in detailRow.supporting_indexes ?? []"
                :key="ref.index_id ?? ref.id"
                size="small"
              >
                {{ ref.index_name || ref.name }}
              </ElTag>
              <span v-if="!detailRow.supporting_indexes?.length">—</span>
            </div>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.description')" :span="2">
            {{ detailRow.demand_description || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.updateNote')" :span="2">
            {{ detailRow.update_note || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.attachmentsLabel')" :span="2">
            <div v-if="detailRow.attachments?.length" class="flex flex-col gap-1">
              <ElLink
                v-for="file in detailRow.attachments"
                :key="file.url"
                type="primary"
                :href="file.url"
                target="_blank"
              >
                {{ file.name }}
              </ElLink>
            </div>
            <span v-else>—</span>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.dataLinks')" :span="2">
            <div v-if="detailRow.data_links?.length" class="flex flex-col gap-1">
              <ElLink
                v-for="link in detailRow.data_links"
                :key="link.url"
                type="primary"
                :href="link.url"
                target="_blank"
              >
                {{ link.label || link.url }}
              </ElLink>
            </div>
            <span v-else>—</span>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.remark')" :span="2">
            {{ detailRow.remark || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.deptInternalNote')" :span="2">
            {{ detailRow.dept_internal_note || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.submittedAt')">
            {{ detailRow.submitted_at || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.updatedAt')">
            {{ detailRow.updated_time || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <ElAlert v-if="detailRow.feedback" type="warning" :closable="false" show-icon>
          <template #title>
            {{ t("module_perf.demand.feedbackFrom", { name: detailRow.feedback_by_name || "—" }) }}
          </template>
          <div>{{ detailRow.feedback }}</div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ detailRow.feedback_at }}
          </div>
        </ElAlert>

        <div>
          <div class="mb-2 font-medium">{{ t("module_perf.demand.historyTitle") }}</div>
          <ElTimeline v-loading="historyLoading">
            <ElTimelineItem
              v-for="entry in detailHistory"
              :key="entry.id"
              :timestamp="entry.operated_at || ''"
              placement="top"
            >
              <div class="text-sm">
                <b>{{ entry.operation_label }}</b>
                <span class="ml-2 text-(--el-text-color-secondary)">{{ entry.operator_name }}</span>
              </div>
              <div v-if="entry.summary" class="text-xs text-(--el-text-color-secondary)">
                {{ entry.summary }}
              </div>
              <div v-if="entry.changes.length" class="mt-1 flex flex-col gap-1 text-xs">
                <div v-for="change in entry.changes" :key="change.field">
                  <span class="text-(--el-text-color-secondary)">{{ change.label }}：</span>
                  <span>{{ formatChange(change.before) }}</span>
                  <span class="mx-1">→</span>
                  <span>{{ formatChange(change.after) }}</span>
                </div>
              </div>
            </ElTimelineItem>
            <ElEmpty v-if="!historyLoading && !detailHistory.length" :image-size="60" />
          </ElTimeline>
        </div>
      </div>
      <template #footer>
        <div class="flex flex-wrap items-center justify-end gap-2">
          <ElButton v-if="detailRow && canEditRow(detailRow)" @click="handleEdit(detailRow)">
            {{ t("module_perf.demand.editAction") }}
          </ElButton>
          <ElButton
            v-if="detailRow && canAssign"
            type="primary"
            plain
            @click="openAssign(detailRow)"
          >
            {{ t("module_perf.demand.assignAction") }}
          </ElButton>
          <ElButton
            v-for="target in detailRow ? transitionTargets(detailRow) : []"
            :key="target"
            type="primary"
            plain
            @click="handleDetailTransition(target)"
          >
            {{ t("module_perf.demand.transitionTo", { status: statusLabel(target) }) }}
          </ElButton>
          <ElButton @click="detailVisible = false">{{ t("module_perf.demand.close") }}</ElButton>
        </div>
      </template>
    </FaDrawer>

    <PerfInsightAiDrawer
      ref="assistantPanel"
      v-model="insightVisible"
      mode="data"
      scene="data"
      :period-code="currentPeriodCode"
    />
  </div>
</template>

<script setup lang="ts">
import FaCard from "@/components/cards/fa-card/index.vue";
import "../operations.scss";
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("data_collection");

defineOptions({
  name: "ModulePerfDataCollection",
  inheritAttrs: false,
});

import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { Document, Link, Setting } from "@element-plus/icons-vue";
import { ElButton, ElLink, ElMessage, ElMessageBox, ElTag } from "element-plus";
import PerfDemandAPI, {
  type DataDemandSource,
  type DataDemandStatus,
  type PerfDemandForm,
  type PerfDemandItem,
  type PerfDemandProgress,
  type PerfDemandQuery,
  type PerfDemandHistory,
  type PerfDwTable,
} from "@/api/module_perf/demand";
import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
import PerfPeriodAPI, { type PerfPeriodItem } from "@/api/module_perf/period";
import PerfDeptAPI from "@/api/module_perf/dept";
import PerfUserAPI from "@/api/module_perf/user";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import DeliveryEditor from "@/views/module_perf/demand/components/delivery-editor.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import { useUserStore } from "@stores";
import { useAgentBusinessContext } from "@/components/ai-agent/context";

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();

/** 四态样式与文案（取值与旧库 data_demands.status 一致） */
const DEMAND_STATUS_META: Record<
  DataDemandStatus,
  { type: "info" | "warning" | "success" | "danger"; labelKey: string }
> = {
  pending_takeover: { type: "info", labelKey: "module_perf.demand.status.pending_takeover" },
  updating: { type: "warning", labelKey: "module_perf.demand.status.updating" },
  completed: { type: "success", labelKey: "module_perf.demand.status.completed" },
  overdue: { type: "danger", labelKey: "module_perf.demand.status.overdue" },
};

/** 三类数据来源 */
const SOURCE_META: Record<
  DataDemandSource,
  { type: "primary" | "success" | "warning"; labelKey: string }
> = {
  biz: { type: "primary", labelKey: "module_perf.demand.source.biz" },
  ops: { type: "success", labelKey: "module_perf.demand.source.ops" },
  dw: { type: "warning", labelKey: "module_perf.demand.source.dw" },
};

/** 状态流转白名单（与后端 DEMAND_STATUS_TRANSITIONS 一致，最终由后端校验） */
const STATUS_TRANSITIONS: Record<DataDemandStatus, DataDemandStatus[]> = {
  pending_takeover: ["updating", "overdue"],
  updating: ["completed", "overdue"],
  overdue: ["updating", "completed"],
  completed: ["updating"],
};

/** 运营动作（发起/直传/数仓对接/打回/删除/目录）只对总裁办运营与管理员展示；后端仍会二次校验 */
const canOps = computed(() =>
  Boolean(
    userStore.info?.admin_privilege ||
    userStore.info?.roles?.some((role) => role.code === "president_office_ops")
  )
);
const canCreate = computed(() => canOps.value && hasAuth("module_perf:demand:add"));
const canDelete = computed(() => canOps.value && hasAuth("module_perf:demand:delete"));
const canAssign = computed(() => canOps.value && hasAuth("module_perf:demand:status"));
/** 编辑/流转按钮与后端 `_assert_can_edit` 同口径：运营、被授权编辑者、承接负责人本人 */
const isEditor = computed(() =>
  Boolean(userStore.info?.roles?.some((role) => role.code === "editor"))
);
const currentUserId = computed(() => Number(userStore.info?.id));

function ownsRow(row: PerfDemandItem) {
  return row.owner_id != null && Number(row.owner_id) === currentUserId.value;
}
// 填报段没有编辑权时（如只读的部门负责人）不显示编辑/流转，避免出现必然 403 的按钮
function canFill() {
  return fieldEditable("updateNotes");
}
function canEditRow(row: PerfDemandItem) {
  return (
    hasAuth("module_perf:demand:edit") &&
    (canOps.value || ((isEditor.value || ownsRow(row)) && canFill()))
  );
}
function canOperateRow(row: PerfDemandItem) {
  return canOps.value || (ownsRow(row) && canFill());
}
/** 可回传/上传交付内容：运营，或承接负责人本人 */
function canDeliverRow(row: PerfDemandItem) {
  return hasAuth("module_perf:demand:edit") && canOperateRow(row) && canFill();
}

const filters = reactive<{
  period_code?: string;
  source_type?: DataDemandSource;
  status?: DataDemandStatus;
  keyword: string;
}>({ keyword: "" });

const showSearchBar = ref(true);
const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.demand.period"),
    key: "period_code",
    type: "select",
    props: {
      placeholder: t("module_perf.demand.periodAll"),
      clearable: true,
      options: periods.value
        .filter((item) => item.period_code)
        .map((item) => ({ value: item.period_code, label: periodLabel(item) })),
    },
    span: 5,
  },
  {
    label: t("module_perf.demand.colSource"),
    key: "source_type",
    type: "select",
    props: {
      placeholder: t("module_perf.demand.filterSource"),
      clearable: true,
      options: sourceOptions.value,
    },
    span: 4,
  },
  {
    label: t("module_perf.demand.statusLabel"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_perf.demand.statusAll"),
      clearable: true,
      options: statusOptions.value,
    },
    span: 4,
  },
  {
    label: t("module_perf.demand.keyword"),
    key: "keyword",
    type: "input",
    props: { placeholder: t("module_perf.demand.searchPlaceholder"), clearable: true },
    span: 11,
  },
]);

const periods = ref<PerfPeriodItem[]>([]);
const deptOptions = ref<OptionType[]>([]);
const userOptions = ref<Array<{ label: string; value: number; dept_id?: number }>>([]);
const dwTables = ref<PerfDwTable[]>([]);
const progress = ref<PerfDemandProgress>();
const assistantPanel = ref<InstanceType<typeof PerfInsightAiDrawer> | null>(null);
const insightVisible = ref(false);
const currentPeriodCode = ref<string>();

useAgentBusinessContext(() => ({
  period_code: currentPeriodCode.value || undefined,
}));

function periodLabel(item: PerfPeriodItem) {
  return `${item.period_code ?? ""} ${item.name ?? ""}`.trim();
}
const periodOptions = computed(() =>
  periods.value
    .filter((item) => item.id != null)
    .map((item) => ({ label: periodLabel(item), value: Number(item.id) }))
);
const sourceOptions = computed(() =>
  (Object.keys(SOURCE_META) as DataDemandSource[]).map((value) => ({
    value,
    label: t(SOURCE_META[value].labelKey),
  }))
);
const statusOptions = computed(() =>
  (Object.keys(DEMAND_STATUS_META) as DataDemandStatus[]).map((value) => ({
    value,
    label: t(DEMAND_STATUS_META[value].labelKey),
  }))
);

function statusMeta(row: PerfDemandItem) {
  const meta = row.status ? DEMAND_STATUS_META[row.status] : undefined;
  const overdue = row.is_overdue && row.status !== "completed";
  return {
    type: overdue ? ("danger" as const) : (meta?.type ?? "info"),
    label: meta ? t(meta.labelKey) : "—",
  };
}

function statusLabel(status: DataDemandStatus): string {
  return t(DEMAND_STATUS_META[status].labelKey);
}

function sourceLabel(source?: DataDemandSource) {
  return t(SOURCE_META[source ?? "biz"].labelKey);
}

function appliedDeptNames(row: PerfDemandItem): string {
  return (row.applied_depts ?? [])
    .map((item) => item.dept_name)
    .filter(Boolean)
    .join("、");
}

function formatChange(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value))
    return value.length ? t("module_perf.demand.indexCount", { count: value.length }) : "—";
  return String(value);
}

/** 清理筛选条件：清空下拉时 Element Plus 会回填空字符串，后端把它们当非法 int/枚举 */
function cleanedFilters(): PerfDemandQuery {
  return Object.fromEntries(
    Object.entries(filters).filter(([, value]) => value !== "" && value != null)
  ) as unknown as PerfDemandQuery;
}

async function loadProgress() {
  try {
    const res = await PerfDemandAPI.getDemandProgress(cleanedFilters());
    progress.value = res.data.data;
    currentPeriodCode.value = res.data.data?.period_code;
  } catch {
    progress.value = undefined;
  }
}

async function refreshAll() {
  await Promise.all([getData(), loadProgress()]);
}

async function changeStatus(row: PerfDemandItem, target: DataDemandStatus) {
  if (!row.id) return;
  try {
    let feedback: string | undefined;
    if (target === "updating" && row.status === "completed" && canOps.value) {
      const result = await ElMessageBox.prompt(
        t("module_perf.demand.feedbackPrompt"),
        t("module_perf.demand.feedbackTitle"),
        {
          inputType: "textarea",
          inputValidator: (value) =>
            value?.trim() ? true : t("module_perf.demand.feedbackRequired"),
        }
      );
      feedback = result.value.trim();
    } else {
      await confirmAction(
        t("module_perf.demand.statusConfirm", {
          name: row.demand_content ?? "",
          from: row.status ? statusLabel(row.status) : "—",
          to: statusLabel(target),
        })
      );
    }
    const res = await PerfDemandAPI.changeDemandStatus(Number(row.id), target, feedback);
    ElMessage.success(t("module_perf.demand.statusSuccess"));
    detailRow.value = res.data.data;
    await refreshAll();
    if (detailVisible.value) await loadHistory(Number(row.id));
  } catch {
    // 用户取消或后端拒绝（错误提示已由请求层给出）
  }
}

const transitionTargets = (row: PerfDemandItem) =>
  row.status && canOperateRow(row) && hasAuth("module_perf:demand:status")
    ? STATUS_TRANSITIONS[row.status]
    : [];

function handleDetailTransition(target: DataDemandStatus) {
  if (detailRow.value) void changeStatus(detailRow.value, target);
}

/** 交付内容：附件 + 在线文档链接 + 更新说明 */
function deliveryCell(row: PerfDemandItem) {
  const files = (row.attachments ?? []).map((file) =>
    h(
      ElLink,
      { key: file.url, type: "primary", href: file.url, target: "_blank", class: "text-xs" },
      () => [h(Document, { class: "mr-1" }), file.name]
    )
  );
  const links = (row.data_links ?? []).map((link) =>
    h(
      ElLink,
      { key: link.url, type: "primary", href: link.url, target: "_blank", class: "text-xs" },
      () => [h(Link, { class: "mr-1" }), link.label || t("module_perf.demand.onlineDoc")]
    )
  );
  const note = row.update_note
    ? h(
        "div",
        { class: "text-xs text-(--el-text-color-secondary)" },
        `${t("module_perf.demand.note")}：${row.update_note}`
      )
    : null;
  return h("div", { class: "flex flex-col gap-1" }, [
    ...(files.length || links.length
      ? [...files, ...links]
      : [
          h(
            "span",
            { class: "text-xs text-(--el-text-color-secondary)" },
            t("module_perf.demand.waitingUpload")
          ),
        ]),
    note,
  ]);
}

function actionButton(label: string, type: "primary" | "warning" | "danger", run: () => void) {
  return h(ElButton, { link: true, type, size: "small", onClick: run }, () => label);
}

function rowActions(row: PerfDemandItem) {
  const actions = [];
  if (canDeliverRow(row)) {
    actions.push(
      actionButton(t("module_perf.demand.uploadEdit"), "primary", () => openDeliver(row))
    );
  }
  if (
    canOps.value &&
    hasAuth("module_perf:demand:status") &&
    row.status === "completed" &&
    row.source_type !== "ops"
  ) {
    actions.push(
      actionButton(t("module_perf.demand.reject"), "warning", () => void handleReject(row))
    );
  }
  if (canDelete.value) {
    actions.push(
      actionButton(t("module_perf.demand.delete"), "danger", () => void handleDelete(row))
    );
  }
  actions.push(
    actionButton(t("module_perf.demand.detailAction"), "primary", () => void openDetail(row))
  );
  if (actions.length === 1) {
    actions.unshift(
      h(
        "span",
        { class: "text-xs text-(--el-text-color-secondary)" },
        t("module_perf.demand.readOnly")
      )
    );
  }
  return h("div", { class: "flex flex-wrap items-center gap-1" }, actions);
}

const {
  columns,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: (params: PerfDemandQuery) => PerfDemandAPI.listDemand(params),
    // 平台默认 order_by=[{"id":"asc"}]，数据合集需要「最近更新在前」
    apiParams: { page_no: 1, page_size: 10, order_by: '[{"updated_time":"desc"}]' },
    columnsFactory: () => [
      {
        prop: "source_type",
        label: t("module_perf.demand.colSource"),
        width: 112,
        formatter: (row: PerfDemandItem) =>
          h(
            ElTag,
            { size: "small", type: SOURCE_META[row.source_type ?? "biz"].type, effect: "plain" },
            () => sourceLabel(row.source_type)
          ),
      },
      {
        prop: "demand_content",
        label: t("module_perf.demand.colName"),
        minWidth: 194,
        formatter: (row: PerfDemandItem) =>
          h("div", [
            h("div", { class: "font-medium" }, row.demand_content || "—"),
            row.demand_description
              ? h(
                  "div",
                  { class: "mt-0.5 text-xs text-(--el-text-color-secondary)" },
                  row.demand_description
                )
              : null,
          ]),
      },
      {
        prop: "period_code",
        label: t("module_perf.demand.period"),
        width: 90,
        formatter: (row: PerfDemandItem) => row.period_code || "—",
      },
      {
        prop: "owner_name",
        label: t("module_perf.demand.colProvider"),
        minWidth: 140,
        formatter: (row: PerfDemandItem) =>
          h("div", [
            h("div", row.owner_name || "—"),
            h(
              "div",
              { class: "text-xs text-(--el-text-color-secondary)" },
              row.provider_dept_name || "—"
            ),
          ]),
      },
      {
        prop: "attachments",
        label: t("module_perf.demand.colDelivery"),
        minWidth: 190,
        formatter: deliveryCell,
      },
      {
        prop: "status",
        label: t("module_perf.demand.statusLabel"),
        width: 84,
        formatter: (row: PerfDemandItem) => {
          const meta = statusMeta(row);
          return h(ElTag, { size: "small", type: meta.type }, () => meta.label);
        },
      },
      {
        prop: "deadline",
        label: t("module_perf.demand.colDeadline"),
        width: 132,
        formatter: (row: PerfDemandItem) =>
          h("div", { class: "text-xs" }, [
            h("div", row.deadline || "—"),
            h(
              "div",
              { class: "text-(--el-text-color-secondary)" },
              row.updated_time ? `${t("module_perf.demand.updatedAt")} ${row.updated_time}` : ""
            ),
          ]),
      },
      {
        prop: "operation",
        label: t("module_perf.demand.operation"),
        width: 172,
        fixed: "right",
        formatter: rowActions,
      },
    ],
  },
});

const demandFieldCodes: Record<string, string> = {
  demand_content: "demandName",
  demand_description: "demandDesc",
  data_source: "dataSource",
  supporting_indexes: "supportIndices",
  provider_dept_id: "provideDept",
  provider_dept_name: "provideDept",
  owner_id: "owner",
  owner_name: "owner",
  status: "status",
  update_note: "updateNotes",
  attachments: "dataAttachments",
  data_links: "dataLinks",
  remark: "remark",
  feedback: "feedback",
  feedback_by_id: "feedback",
  feedback_by_name: "feedback",
  feedback_at: "feedback",
  dept_internal_note: "remark",
};
const visibleColumns = computed(() =>
  columns?.value.filter(
    ({ prop }) => !prop || !demandFieldCodes[prop] || fieldVisible(demandFieldCodes[prop])
  )
);
function writableDemand(form: PerfDemandForm): PerfDemandForm {
  return Object.fromEntries(
    Object.entries(form).filter(
      ([key]) => !demandFieldCodes[key] || fieldEditable(demandFieldCodes[key])
    )
  ) as PerfDemandForm;
}

async function handleSearch() {
  replaceSearchParams(cleanedFilters());
  await refreshAll();
}

function handleReset() {
  filters.period_code = undefined;
  filters.source_type = undefined;
  filters.status = undefined;
  filters.keyword = "";
  void handleSearch();
}

// ── 指标选择（指标库远程搜索，按 ID/UUID 稳定引用） ──
const indexOptions = ref<Array<{ value: number; label: string; item: PerfIndexItem }>>([]);
const indexLoading = ref(false);
const indexCache = ref(new Map<number, { value: number; label: string; item?: PerfIndexItem }>());

function indexLabel(item: PerfIndexItem) {
  return [item.name, item.code ? `（${item.code}）` : ""].join("");
}

async function searchIndexes(keyword: string) {
  indexLoading.value = true;
  try {
    const res = await PerfIndexAPI.listIndex({
      page_no: 1,
      page_size: 20,
      keyword: keyword || undefined,
      usable: true,
    });
    const items = res.data.data?.items ?? [];
    indexOptions.value = items
      .filter((item) => item.id != null)
      .map((item) => ({ value: Number(item.id), label: indexLabel(item), item }));
    indexOptions.value.forEach((option) => indexCache.value.set(option.value, option));
  } catch {
    indexOptions.value = [];
  } finally {
    indexLoading.value = false;
  }
}

const selectedIndexIds = computed<number[]>({
  get: () =>
    (formData.value.supporting_indexes ?? [])
      .map((ref) => Number(ref.index_id ?? ref.id))
      .filter((id) => Number.isFinite(id) && id > 0),
  set: (ids) => {
    formData.value.supporting_indexes = ids.map((id) => {
      const cached = indexCache.value.get(id);
      const existing = (formData.value.supporting_indexes ?? []).find(
        (ref) => Number(ref.index_id ?? ref.id) === id
      );
      return {
        index_id: id,
        index_uuid: existing?.index_uuid ?? cached?.item?.uuid,
        index_name: existing?.index_name ?? cached?.item?.name,
        index_code: existing?.index_code ?? cached?.item?.code ?? undefined,
      };
    });
  },
});

/** 把已有引用放进选项缓存，编辑回填时标签不会退化成数字 ID */
function cacheIndexRefs(refs: PerfDemandForm["supporting_indexes"]) {
  (refs ?? []).forEach((ref) => {
    const id = Number(ref.index_id ?? ref.id);
    if (!Number.isFinite(id) || id <= 0) return;
    const label = `${ref.index_name ?? ref.name ?? id}${ref.index_code ? `（${ref.index_code}）` : ""}`;
    indexCache.value.set(id, { value: id, label });
  });
}

const indexSelectOptions = computed(() => {
  const selected = selectedIndexIds.value
    .map((id) => indexCache.value.get(id))
    .filter((option): option is { value: number; label: string; item?: PerfIndexItem } =>
      Boolean(option)
    );
  const merged = new Map<number, { value: number; label: string }>();
  [...indexOptions.value, ...selected].forEach((option) =>
    merged.set(option.value, { value: option.value, label: option.label })
  );
  return [...merged.values()];
});

// ── 详情与历史 ──
const detailVisible = ref(false);
const detailRow = ref<PerfDemandItem>();
const detailHistory = ref<PerfDemandHistory[]>([]);
const historyLoading = ref(false);

async function openDetail(row: PerfDemandItem) {
  detailRow.value = row;
  detailVisible.value = true;
  await loadHistory(Number(row.id));
}
async function loadHistory(id: number) {
  historyLoading.value = true;
  try {
    const res = await PerfDemandAPI.getDemandHistory(id);
    detailHistory.value = res.data.data ?? [];
  } finally {
    historyLoading.value = false;
  }
}

// ── 数据需求提报 ──
interface BizForm {
  period_id?: number;
  deadline?: string;
  demand_content: string;
  provider_dept_id?: number;
  owner_id?: number;
  demand_description: string;
}
const bizForm = ref<BizForm>({
  period_id: undefined,
  deadline: undefined,
  demand_content: "",
  provider_dept_id: undefined,
  owner_id: undefined,
  demand_description: "",
});
const bizFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const bizFormRenderKey = ref(0);
const { dialogVisible: bizDialog } = useCrudDialog();
const bizRules = reactive({
  period_id: [
    { required: true, message: t("module_perf.demand.periodRequired"), trigger: "change" },
  ],
  deadline: [
    { required: true, message: t("module_perf.demand.deadlineRequired"), trigger: "change" },
  ],
  demand_content: [
    { required: true, message: t("module_perf.demand.contentRequired"), trigger: "blur" },
  ],
  provider_dept_id: [
    { required: true, message: t("module_perf.demand.providerDeptRequired"), trigger: "change" },
  ],
  owner_id: [{ required: true, message: t("module_perf.demand.ownerRequired"), trigger: "change" }],
});

const {
  submitLoading: bizSubmitLoading,
  handleCloseDialog: bizHandleClose,
  handleOpenDialog: bizHandleOpen,
  handleSubmit: bizHandleSubmit,
} = useCrudForm<BizForm>({
  formData: bizForm,
  initialFormData: {
    period_id: undefined,
    deadline: undefined,
    demand_content: "",
    provider_dept_id: undefined,
    owner_id: undefined,
    demand_description: "",
  },
  dialogVisible: bizDialog,
  dataFormRef: bizFormRef,
  formRenderKey: bizFormRenderKey,
  createApi: (form) =>
    PerfDemandAPI.createDemand({
      ...form,
      source_type: "biz",
      // 截止按当天 23:59:59 判定逾期
      deadline: form.deadline ? `${form.deadline} 23:59:59` : null,
    }),
  titles: { create: t("module_perf.demand.bizTitle") },
  onCreateSuccess: async () => {
    ElMessage.success(t("module_perf.demand.bizSuccess"));
    await refreshAll();
  },
});

const bizFormItems = computed<FormItem[]>(() => [
  {
    key: "period_id",
    label: t("module_perf.demand.period"),
    type: "select",
    span: 12,
    props: { placeholder: t("module_perf.demand.periodPlaceholder"), options: periodOptions.value },
  },
  {
    key: "deadline",
    label: t("module_perf.demand.deadline"),
    type: "date",
    span: 12,
    props: { placeholder: t("module_perf.demand.deadlinePlaceholder"), valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "demand_content",
    label: t("module_perf.demand.demand"),
    type: "input",
    span: 24,
    placeholder: t("module_perf.demand.contentPlaceholder"),
    props: { maxlength: 2000, clearable: true },
  },
  {
    key: "provider_dept_id",
    label: t("module_perf.demand.providerDept"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.demand.providerDeptPlaceholder"),
      filterable: true,
      options: deptOptions.value,
    },
  },
  {
    key: "owner_id",
    label: t("module_perf.demand.owner"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.demand.ownerPlaceholder"),
      filterable: true,
      options: userOptions.value,
    },
  },
  {
    key: "demand_description",
    label: t("module_perf.demand.description"),
    type: "input",
    span: 24,
    placeholder: t("module_perf.demand.descriptionPlaceholder"),
    props: { type: "textarea", rows: 3, maxlength: 5000, showWordLimit: true },
  },
]);

function defaultPeriodId() {
  const current = periods.value.find((item) => item.is_current) ?? periods.value[0];
  return current?.id ? Number(current.id) : undefined;
}

async function openBiz() {
  void loadUserOptions();
  await bizHandleOpen("create", undefined, { period_id: defaultPeriodId() });
}

// ── 上传数据（运营直传） ──
const opsDialog = reactive({ visible: false, submitting: false });
const opsForm = ref<PerfDemandForm>({
  period_id: undefined,
  demand_content: "",
  demand_description: "",
  attachments: [],
  data_links: [],
});

function openOps() {
  void loadUserOptions();
  opsForm.value = {
    period_id: defaultPeriodId(),
    demand_content: "",
    demand_description: "",
    attachments: [],
    data_links: [],
  };
  opsDialog.visible = true;
}

async function submitOps() {
  const form = opsForm.value;
  if (!form.period_id) return ElMessage.warning(t("module_perf.demand.periodRequired"));
  if (!form.demand_content?.trim())
    return ElMessage.warning(t("module_perf.demand.contentRequired"));
  if (!form.attachments?.length && !form.data_links?.some((link) => link.url?.trim())) {
    return ElMessage.warning(t("module_perf.demand.needFileOrLink"));
  }
  opsDialog.submitting = true;
  try {
    await PerfDemandAPI.createDemand({
      period_id: form.period_id,
      source_type: "ops",
      demand_content: form.demand_content.trim(),
      demand_description: form.demand_description,
      attachments: form.attachments ?? [],
      data_links: (form.data_links ?? []).filter((link) => link.url?.trim()),
    });
    ElMessage.success(t("module_perf.demand.opsSuccess"));
    opsDialog.visible = false;
    await refreshAll();
  } finally {
    opsDialog.submitting = false;
  }
}

// ── 数仓数据对接 ──
const dwDialog = reactive({ visible: false, submitting: false });
const dwForm = reactive({
  period_id: undefined as number | undefined,
  owner_id: undefined as number | undefined,
  tables: [] as string[],
  other: false,
  custom_name: "",
  custom_desc: "",
  deadline: "" as string | null,
  remark: "",
});

async function openDw() {
  dwForm.period_id = defaultPeriodId();
  dwForm.owner_id = undefined;
  dwForm.tables = [];
  dwForm.other = false;
  dwForm.custom_name = "";
  dwForm.custom_desc = "";
  dwForm.deadline = null;
  dwForm.remark = "";
  dwDialog.visible = true;
  void loadUserOptions();
  if (!dwTables.value.length) await loadDwTables();
}

async function submitDw() {
  const tables = dwForm.tables;
  const customName = dwForm.custom_name.trim();
  const customDesc = dwForm.custom_desc.trim();
  if (!dwForm.period_id) return ElMessage.warning(t("module_perf.demand.periodRequired"));
  if (!dwForm.owner_id) return ElMessage.warning(t("module_perf.demand.ownerRequired"));
  if (!tables.length && !dwForm.other)
    return ElMessage.warning(t("module_perf.demand.dwNeedTable"));
  if (dwForm.other && (!customName || !customDesc)) {
    return ElMessage.warning(t("module_perf.demand.dwNeedCustom"));
  }

  let title: string;
  const parts: string[] = [];
  if (tables.length && dwForm.other) {
    title = `【表清单+自定义】${tables[0]} 等${tables.length}张表 + ${customName}`;
    parts.push(`勾选表：${tables.join(", ")}`, `自定义需求：${customDesc}`);
  } else if (tables.length) {
    title = `【表清单】${tables[0]}${tables.length > 1 ? ` 等${tables.length}张表` : ""}`;
    parts.push(`勾选表：${tables.join(", ")}`);
  } else {
    title = `【自定义】${customName}`;
    parts.push(customDesc);
  }
  if (dwForm.remark.trim()) parts.push(`备注：${dwForm.remark.trim()}`);

  dwDialog.submitting = true;
  try {
    await PerfDemandAPI.createDemand({
      period_id: dwForm.period_id,
      source_type: "dw",
      demand_content: title,
      demand_description: parts.join(" ｜ "),
      owner_id: dwForm.owner_id,
      provider_dept_id: userOptions.value.find((item) => item.value === dwForm.owner_id)?.dept_id,
      deadline: dwForm.deadline ? `${dwForm.deadline} 23:59:59` : null,
    });
    ElMessage.success(t("module_perf.demand.dwSuccess"));
    dwDialog.visible = false;
    await refreshAll();
  } finally {
    dwDialog.submitting = false;
  }
}

// ── 回传 / 上传交付内容 ──
const deliverDialog = reactive({
  visible: false,
  submitting: false,
  row: undefined as PerfDemandItem | undefined,
});
const deliverForm = ref<PerfDemandForm>({
  attachments: [],
  data_links: [],
  update_note: "",
  dept_internal_note: "",
});

function openDeliver(row: PerfDemandItem) {
  deliverDialog.row = row;
  deliverForm.value = {
    attachments: [...(row.attachments ?? [])],
    data_links: (row.data_links ?? []).map((link) => ({
      label: link.label ?? "",
      url: link.url ?? "",
    })),
    update_note: row.update_note ?? "",
    dept_internal_note: row.dept_internal_note ?? "",
  };
  deliverDialog.visible = true;
}

async function submitDeliver() {
  const row = deliverDialog.row;
  if (!row?.id) return;
  const id = Number(row.id);
  deliverDialog.submitting = true;
  try {
    // 待承接的单据先承接（进入更新中），再保存交付内容并标记完成
    if (row.status === "pending_takeover") {
      await PerfDemandAPI.changeDemandStatus(id, "updating");
    }
    await PerfDemandAPI.updateDemand(id, {
      attachments: deliverForm.value.attachments ?? [],
      data_links: (deliverForm.value.data_links ?? []).filter((link) => link.url?.trim()),
      update_note: deliverForm.value.update_note,
      dept_internal_note: deliverForm.value.dept_internal_note,
    });
    if (row.status !== "completed") {
      await PerfDemandAPI.changeDemandStatus(id, "completed");
    }
    ElMessage.success(t("module_perf.demand.deliverSuccess"));
    deliverDialog.visible = false;
    await refreshAll();
  } finally {
    deliverDialog.submitting = false;
  }
}

async function handleReject(row: PerfDemandItem) {
  if (!row.id) return;
  try {
    const result = await ElMessageBox.prompt(
      t("module_perf.demand.rejectPrompt"),
      t("module_perf.demand.reject"),
      {
        inputType: "textarea",
        inputValidator: (value) =>
          value?.trim() ? true : t("module_perf.demand.feedbackRequired"),
      }
    );
    await PerfDemandAPI.changeDemandStatus(Number(row.id), "updating", result.value.trim());
    ElMessage.success(t("module_perf.demand.rejectSuccess"));
    await refreshAll();
  } catch {
    // 用户取消
  }
}

async function handleDelete(row: PerfDemandItem) {
  if (!row.id) return;
  try {
    await confirmDelete(t("module_perf.demand.deleteConfirm", { name: row.demand_content ?? "" }));
    await PerfDemandAPI.deleteDemand(Number(row.id));
    ElMessage.success(t("module_perf.demand.deleteSuccess"));
    await refreshAll();
  } catch {
    // 用户取消
  }
}

// ── 数仓表目录 ──
const catalogDialog = reactive({ visible: false, loading: false, adding: false });
const catalogForm = reactive({ name: "", description: "" });

async function loadDwTables() {
  const res = await PerfDemandAPI.listDwTables();
  dwTables.value = res.data.data ?? [];
}

async function openCatalog() {
  catalogDialog.visible = true;
  catalogDialog.loading = true;
  try {
    await loadDwTables();
  } finally {
    catalogDialog.loading = false;
  }
}

async function addCatalog() {
  if (!catalogForm.name.trim()) return ElMessage.warning(t("module_perf.demand.catalogName"));
  catalogDialog.adding = true;
  try {
    await PerfDemandAPI.createDwTable({
      name: catalogForm.name.trim(),
      description: catalogForm.description.trim(),
    });
    catalogForm.name = "";
    catalogForm.description = "";
    await loadDwTables();
  } finally {
    catalogDialog.adding = false;
  }
}

async function removeCatalog(table: PerfDwTable) {
  if (!table.id) return;
  await PerfDemandAPI.deleteDwTable(Number(table.id));
  await loadDwTables();
}

// ── 编辑单据（基础信息 + 填报段） ──
const initialFormData: PerfDemandForm = {
  id: undefined,
  period_id: undefined,
  demand_content: "",
  demand_description: "",
  category: "",
  data_source: "",
  supporting_indexes: [],
  applied_dept_ids: [],
  provider_dept_id: undefined,
  owner_id: undefined,
  deadline: null,
  remark: "",
  update_note: "",
  attachments: [],
  data_links: [],
  dept_internal_note: "",
};

const formData = ref<PerfDemandForm>({ ...initialFormData });
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  period_id: [
    { required: true, message: t("module_perf.demand.periodRequired"), trigger: "change" },
  ],
  demand_content: [
    { required: true, message: t("module_perf.demand.contentRequired"), trigger: "blur" },
  ],
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<PerfDemandForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey,
    updateApi: (id, form) => PerfDemandAPI.updateDemand(id, writableDemand(form)),
    titles: { update: t("module_perf.demand.editTitle") },
    onUpdateSuccess: async () => {
      ElMessage.success(t("module_perf.demand.updateSuccess"));
      await refreshAll();
      if (detailRow.value?.id === formData.value.id) {
        detailRow.value = data.value.find((row) => row.id === formData.value.id);
      }
    },
  });

const formItems = computed<FormItem[]>(() =>
  (
    [
      {
        key: "period_id",
        label: t("module_perf.demand.period"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.periodPlaceholder"),
          options: periodOptions.value,
        },
      },
      {
        key: "category",
        label: t("module_perf.demand.category"),
        type: "input",
        span: 12,
        placeholder: t("module_perf.demand.categoryPlaceholder"),
        props: { maxlength: 100, clearable: true },
      },
      {
        key: "demand_content",
        label: t("module_perf.demand.demand"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.contentPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
      },
      {
        key: "demand_description",
        label: t("module_perf.demand.description"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.descriptionPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "data_source",
        label: t("module_perf.demand.dataSource"),
        type: "input",
        span: 12,
        placeholder: t("module_perf.demand.dataSourcePlaceholder"),
        props: { maxlength: 200, clearable: true },
      },
      {
        key: "supporting_indexes",
        label: t("module_perf.demand.supportingIndexes"),
        type: "custom",
        span: 12,
      },
      {
        key: "provider_dept_id",
        label: t("module_perf.demand.providerDept"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.providerDeptPlaceholder"),
          filterable: true,
          clearable: true,
          options: deptOptions.value,
        },
      },
      {
        key: "applied_dept_ids",
        label: t("module_perf.demand.appliedDepts"),
        type: "select",
        span: 12,
        props: {
          multiple: true,
          collapseTags: true,
          filterable: true,
          clearable: true,
          options: deptOptions.value,
        },
      },
      {
        key: "owner_id",
        label: t("module_perf.demand.owner"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.ownerPlaceholder"),
          filterable: true,
          clearable: true,
          options: userOptions.value,
        },
      },
      {
        key: "deadline",
        label: t("module_perf.demand.deadline"),
        type: "datetime",
        span: 12,
        props: {
          type: "datetime",
          format: "YYYY-MM-DD HH:mm:ss",
          // 带时区的 ISO 值：后端按 timestamptz 比较，避免「同一时刻不同表示」被判成已修改
          "value-format": "YYYY-MM-DDTHH:mm:ssZ",
          placeholder: t("module_perf.demand.deadlinePlaceholder"),
        },
      },
      {
        key: "update_note",
        label: t("module_perf.demand.updateNote"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.updateNotePlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "attachments",
        label: t("module_perf.demand.attachmentsLabel"),
        type: "custom",
        span: 24,
      },
      {
        key: "data_links",
        label: t("module_perf.demand.dataLinks"),
        type: "custom",
        span: 24,
      },
      {
        key: "dept_internal_note",
        label: t("module_perf.demand.deptInternalNote"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.deptInternalNotePlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "remark",
        label: t("module_perf.demand.remark"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.remarkPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
      },
    ] as FormItem[]
  )
    .filter(({ key }) => !key || !demandFieldCodes[key] || fieldVisible(demandFieldCodes[key]))
    .map((item) => {
      const field = item.key ? demandFieldCodes[item.key] : undefined;
      return field && !fieldEditable(field)
        ? { ...item, props: { ...item.props, disabled: true } }
        : item;
    })
);

async function handleEdit(row: PerfDemandItem) {
  detailVisible.value = false;
  await handleOpenDialog("update", Number(row.id), {
    ...row,
    // 接口存的是 [{dept_id, dept_name}] 快照，表单编辑需要回填部门 ID 列表
    applied_dept_ids: (row.applied_depts ?? [])
      .map((item) => Number(item.dept_id))
      .filter((id) => Number.isFinite(id) && id > 0),
    supporting_indexes: (row.supporting_indexes ?? []).map((ref) => {
      const id = Number(ref.index_id ?? ref.id);
      const cached = indexCache.value.get(id);
      return {
        index_id: id,
        index_uuid: ref.index_uuid ?? cached?.item?.uuid,
        index_name: ref.index_name ?? ref.name ?? cached?.item?.name,
        index_code: ref.index_code ?? cached?.item?.code ?? undefined,
      };
    }),
  });
  cacheIndexRefs(formData.value.supporting_indexes);
  if (!indexOptions.value.length) void searchIndexes("");
}

// ── 分配 ──
const assignDialogVisible = ref(false);
const assignLoading = ref(false);
const assignTarget = ref<PerfDemandItem>();
const assignForm = ref<{
  provider_dept_id?: number;
  owner_id?: number | null;
  deadline?: string | null;
}>({});

const assignFormItems = computed<FormItem[]>(() => [
  {
    key: "provider_dept_id",
    label: t("module_perf.demand.providerDept"),
    type: "select",
    span: 24,
    props: {
      options: deptOptions.value,
      filterable: true,
      placeholder: t("module_perf.demand.providerDeptPlaceholder"),
    },
  },
  {
    key: "owner_id",
    label: t("module_perf.demand.owner"),
    type: "select",
    span: 24,
    props: {
      options: userOptions.value,
      filterable: true,
      clearable: true,
      placeholder: t("module_perf.demand.ownerAutoTip"),
    },
  },
  {
    key: "deadline",
    label: t("module_perf.demand.deadline"),
    type: "datetime",
    span: 24,
    props: {
      type: "datetime",
      format: "YYYY-MM-DD HH:mm:ss",
      "value-format": "YYYY-MM-DDTHH:mm:ssZ",
      placeholder: t("module_perf.demand.deadlinePlaceholder"),
    },
  },
]);

function openAssign(row: PerfDemandItem) {
  void loadUserOptions();
  assignTarget.value = row;
  assignForm.value = {
    provider_dept_id: row.provider_dept_id ?? undefined,
    owner_id: row.owner_id ?? undefined,
    deadline: row.deadline ?? undefined,
  };
  assignDialogVisible.value = true;
}

async function handleAssignSubmit() {
  if (!assignTarget.value?.id || !assignForm.value.provider_dept_id) {
    ElMessage.warning(t("module_perf.demand.providerDeptRequired"));
    return;
  }
  assignLoading.value = true;
  try {
    const res = await PerfDemandAPI.assignDemand(Number(assignTarget.value.id), {
      provider_dept_id: Number(assignForm.value.provider_dept_id),
      owner_id: assignForm.value.owner_id ?? null,
      deadline: assignForm.value.deadline ?? null,
    });
    ElMessage.success(t("module_perf.demand.assignSuccess"));
    assignDialogVisible.value = false;
    if (detailRow.value?.id === res.data.data?.id) detailRow.value = res.data.data;
    await refreshAll();
  } finally {
    assignLoading.value = false;
  }
}

/** 周期/部门下拉：只读角色可能没有部门查询权限，缺失时降级为空列表而不是整页报错 */
async function loadOptions() {
  const [periodRes, deptRes] = await Promise.all([
    PerfPeriodAPI.listPeriod({ page_no: 1, page_size: 100 }),
    hasAuth("module_perf:dept:query")
      ? PerfDeptAPI.listDept({ page_no: 1, page_size: 100 }).catch(() => undefined)
      : Promise.resolve(undefined),
  ]);
  periods.value = periodRes.data.data?.items ?? [];
  deptOptions.value = (deptRes?.data.data?.items ?? [])
    .filter((dept) => dept.id != null)
    .map((dept) => ({ label: dept.name ?? "", value: Number(dept.id) }));
}

/** 负责人下拉：打开弹窗时才取；没有用户查询权限的账号降级为空列表而不是整页报错 */
async function loadUserOptions() {
  if (userOptions.value.length) return;
  try {
    const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100, status: 0 });
    userOptions.value = (res.data.data?.items ?? [])
      .filter((user) => user.id != null)
      .map((user) => ({
        label: user.name
          ? `${user.name}${user.username ? `（${user.username}）` : ""}`
          : (user.username ?? ""),
        value: Number(user.id),
        dept_id: user.dept_id ?? undefined,
      }));
  } catch {
    userOptions.value = [];
  }
}

onMounted(async () => {
  void loadFieldPermissions();
  await loadOptions();
  await Promise.all([loadProgress(), searchIndexes("")]);
});
</script>

<style lang="scss" scoped>
.action-card {
  display: flex;
  gap: var(--fa-card-gap);
  align-items: center;
  text-align: start;
  cursor: pointer;

  &.is-biz {
    --fa-stat-tone: var(--fa-accent-blue);
  }

  &.is-ops {
    --fa-stat-tone: var(--fa-accent-teal);
  }

  &.is-dw {
    --fa-stat-tone: var(--fa-accent-purple);
  }

  &:hover {
    --fa-card-surface-border: var(--fa-stat-tone);
  }

  &__icon {
    display: grid;
    flex: 0 0 42px;
    place-items: center;
    height: 42px;
    font-size: var(--font-size-h1);
    color: var(--fa-stat-tone);
    background: color-mix(in srgb, var(--fa-stat-tone) 10%, transparent);
    border-radius: var(--fa-card-radius);
  }
}
</style>
