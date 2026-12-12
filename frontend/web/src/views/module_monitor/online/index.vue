<!-- 在线用户：Art + useTable -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="onlineSearchItems"
      :rules="searchBarRules"
      :is-expand="false"
      :show-expand="true"
      :show-reset="true"
      :show-search="true"
      :disabled-search="false"
      :default-expanded="false"
      @search="handleSearchBarSearch"
      @reset="onResetSearch"
    />

    <FaCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <ElButton
            v-hasPerm="['module_monitor:online:delete']"
            type="danger"
            plain
            :loading="clearAllLoading"
            @click="handleClearAll"
          >
            {{ t("module_monitor.online.kickAll") }}
          </ElButton>
        </template>
      </FaTableHeader>

      <FaTable
        row-key="session_id"
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  // 与菜单 route_name 一致：KeepAlive 的 include/exclude 按组件 name 匹配
  name: "MonitorOnline",
  inheritAttrs: false,
});

import OnlineAPI, { type OnlineUserTable } from "@/api/module_monitor/online";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import type FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import type { ColumnOption } from "@/types/component";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";

const { t } = useI18n();

type OnlineSearchForm = {
  ipaddr?: string;
  name?: string;
  login_location?: string;
};

function buildOnlineReplaceParams(u: OnlineSearchForm): Record<string, unknown> {
  return {
    ipaddr: u.ipaddr,
    name: u.name,
    login_location: u.login_location,
  };
}

const searchForm = ref<OnlineSearchForm>({
  ipaddr: undefined,
  name: undefined,
  login_location: undefined,
});

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const onlineSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_monitor.online.ip"),
    key: "ipaddr",
    type: "input",
    placeholder: t("module_monitor.online.ipPlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_monitor.online.username"),
    key: "name",
    type: "input",
    placeholder: t("module_monitor.online.usernamePlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_monitor.online.loginLocation"),
    key: "login_location",
    type: "input",
    placeholder: t("module_monitor.online.loginLocationPlaceholder"),
    clearable: true,
    span: 6,
  },
]);

const clearAllLoading = ref(false);

async function kickSession(sessionId: string) {
  try {
    await confirmDelete(t("module_monitor.online.kickSessionConfirm", { sessionId }));
    await OnlineAPI.deleteOnline(sessionId);
    // 成功 / 失败提示由 axios 拦截器统一处理
    await refreshData();
  } catch {
    // 用户取消或操作失败
  }
}

function buildOnlineRowActions(row: OnlineUserTable): TableOperationAction[] {
  const all: TableOperationAction[] = [
    {
      key: "kick",
      label: t("module_monitor.online.kick"),
      artType: "delete",
      perm: "module_monitor:online:delete",
      run: () => kickSession(row.session_id),
    },
  ];
  return all;
}

function formatOnlineOperationCell(row: OnlineUserTable) {
  return renderTableOperationCell(buildOnlineRowActions(row));
}

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
} = useTable({
  core: {
    apiFn: OnlineAPI.listOnline,
    apiParams: {
      page_no: 1,
      page_size: 10,
    },
    columnsFactory: (): ColumnOption<OnlineUserTable>[] => [
      { type: "globalIndex", width: 56, label: t("module_monitor.online.index") },
      {
        prop: "session_id",
        label: t("module_monitor.online.sessionId"),
        minWidth: 250,
        showOverflowTooltip: true,
      },
      {
        prop: "login_type",
        label: t("module_monitor.online.loginType"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "ipaddr",
        label: t("module_monitor.online.ip"),
        minWidth: 150,
        formatter: (row: OnlineUserTable) =>
          h("span", { class: "inline-flex items-center gap-0.5 whitespace-nowrap" }, [
            row.ipaddr ?? "",
            row.ipaddr
              ? h(FaCopyButton, {
                  text: row.ipaddr,
                  style: { marginLeft: "2px" },
                })
              : null,
          ]),
      },
      {
        prop: "name",
        label: t("module_monitor.online.username"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "user_name",
        label: t("module_monitor.online.account"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "login_location",
        label: t("module_monitor.online.loginLocation"),
        minWidth: 220,
        showOverflowTooltip: true,
      },
      {
        prop: "os",
        label: t("module_monitor.online.os"),
        minWidth: 120,
        showOverflowTooltip: true,
      },
      {
        prop: "login_time",
        label: t("module_monitor.online.loginTime"),
        width: 180,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_monitor.online.actions"),
        width: 88,
        fixed: "right",
        align: "center",
        formatter: (row: OnlineUserTable) => formatOnlineOperationCell(row),
      },
    ],
  },
});

async function handleSearchBarSearch(params: OnlineSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams(buildOnlineReplaceParams(params));
  getData();
}

async function onResetSearch() {
  searchForm.value = {
    ipaddr: undefined,
    name: undefined,
    login_location: undefined,
  };
  await resetSearchParams();
}

async function handleClearAll() {
  try {
    await confirmDelete(t("module_monitor.online.kickAllConfirm"));
    clearAllLoading.value = true;
    await OnlineAPI.clearOnline();
    // 成功 / 失败提示由 axios 拦截器统一处理
    await refreshData();
  } catch {
    // 用户取消
  } finally {
    clearAllLoading.value = false;
  }
}
</script>

<style lang="scss" scoped></style>
