<template>
  <div class="fa-full-height">
    <ElTabs v-model="activeTab" class="fa-tabs-fill">
      <!-- 监控信息 Tab -->
      <ElTabPane :label="t('module_monitor.cache.tabMonitor')" name="0">
        <div class="flex flex-col gap-4 h-full min-h-0">
          <ElRow :gutter="16">
            <ElCol :span="24">
              <FaCard :title="t('module_monitor.cache.redisInfo')">
                <ElDescriptions :column="descColumns" border>
                  <ElDescriptionsItem :label="t('module_monitor.cache.redisVersion')">
                    {{ cache.info?.redis_version || "-" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.runMode')">
                    {{
                      cache.info?.redis_mode === "standalone"
                        ? t("module_monitor.cache.modeStandalone")
                        : t("module_monitor.cache.modeCluster")
                    }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.port')">
                    {{ cache.info?.tcp_port || "-" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.clients')">
                    {{ cache.info?.connected_clients || 0 }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.uptimeDays')">
                    {{ cache.info?.uptime_in_days || 0 }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.usedMemory')">
                    {{ cache.info?.used_memory_human || "-" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.usedCpu')">
                    {{
                      cache.info?.used_cpu_user_children
                        ? parseFloat(cache.info.used_cpu_user_children).toFixed(2)
                        : "-"
                    }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.maxMemory')">
                    {{ cache.info?.maxmemory_human || "-" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem label="AOF">
                    {{
                      cache.info?.aof_enabled === "0"
                        ? t("module_monitor.cache.aofDisabled")
                        : t("module_monitor.cache.aofEnabled")
                    }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.rdbStatus')">
                    {{ cache.info?.rdb_last_bgsave_status || "-" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.keyCount')">
                    {{ cache.db_size || 0 }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_monitor.cache.networkIo')">
                    {{ cache.info?.instantaneous_input_kbps || 0 }}kps/
                    {{ cache.info?.instantaneous_output_kbps || 0 }}kps
                  </ElDescriptionsItem>
                </ElDescriptions>
              </FaCard>
            </ElCol>
          </ElRow>

          <ElRow :gutter="16" class="flex-1 min-h-0">
            <ElCol :xs="24" :sm="12" class="mb-5">
              <FaChartCard
                :title="t('module_monitor.cache.commandStats')"
                :loading="monitorLoading"
                :error="monitorError"
                :empty="!cache.command_stats?.length"
                min-height="300px"
              >
                <FaRingChart :data="commandData" height="300px" />
              </FaChartCard>
            </ElCol>
            <ElCol :xs="24" :sm="12" class="mb-5">
              <FaChartCard
                :title="t('module_monitor.cache.memoryInfo')"
                :loading="monitorLoading"
                :error="monitorError"
                :empty="!cache.info?.used_memory_human"
                min-height="300px"
              >
                <FaEcharts :options="memoryOptions" height="300px" inherit-theme />
              </FaChartCard>
            </ElCol>
          </ElRow>
        </div>
      </ElTabPane>

      <!-- 缓存管理 Tab -->
      <ElTabPane :label="t('module_monitor.cache.tabManage')" name="1">
        <div class="grid grid-cols-3 gap-4 h-150">
          <!-- 缓存列表 -->
          <FaCard
            v-loading="loading"
            class="flex flex-col min-h-0"
            body-class="flex flex-col flex-1 min-h-0 overflow-hidden"
          >
            <template #header>
              <div class="flex items-center justify-between">
                <div class="flex items-center gap-2">
                  <FaSvgIcon icon="ri:list-unordered" class="text-lg" />
                  <h3>{{ t("module_monitor.cache.listTitle") }}</h3>
                </div>
                <ElButton
                  v-hasPerm="['module_monitor:cache:query']"
                  type="primary"
                  link
                  :icon="RefreshRight"
                  @click="getCacheNameList"
                />
              </div>
            </template>
            <ElScrollbar class="flex-1 min-h-0">
              <FaTable
                disable-row-drag
                empty-height="auto"
                height="auto"
                :loading="loading"
                :data="cacheNames"
                row-key="cache_name"
              >
                <template #empty>
                  <ElEmpty :image-size="80" :description="t('cards.empty')" />
                </template>
                <ElTableColumn
                  prop="cache_name"
                  :label="t('module_monitor.cache.name')"
                  show-overflow-tooltip
                >
                  <template #default="{ row }">
                    <ElButton
                      v-hasPerm="['module_monitor:cache:query']"
                      type="primary"
                      link
                      @click="getCacheKeyList(row as CacheInfo)"
                    >
                      {{ row.cache_name }}
                    </ElButton>
                  </template>
                </ElTableColumn>
                <ElTableColumn
                  prop="remark"
                  :label="t('module_monitor.cache.remark')"
                  width="200"
                  show-overflow-tooltip
                />
                <ElTableColumn
                  :label="t('module_monitor.cache.actions')"
                  width="100"
                  align="center"
                  fixed="right"
                >
                  <template #default="{ row }">
                    <ElPopconfirm
                      :title="t('module_monitor.cache.deleteNameConfirm', { name: row.cache_name })"
                      placement="top"
                      @confirm="handleClearCacheName(row as CacheInfo)"
                    >
                      <template #reference>
                        <ElButton
                          v-hasPerm="['module_monitor:cache:delete']"
                          type="danger"
                          size="small"
                          link
                          :icon="Delete"
                        />
                      </template>
                    </ElPopconfirm>
                  </template>
                </ElTableColumn>
              </FaTable>
            </ElScrollbar>
          </FaCard>

          <!-- 键名列表 -->
          <FaCard
            v-loading="loading"
            class="flex flex-col min-h-0"
            body-class="flex flex-col flex-1 min-h-0 overflow-hidden"
          >
            <template #header>
              <div class="flex items-center justify-between">
                <div class="flex items-center gap-2">
                  <FaSvgIcon icon="ri:key-2-line" class="text-lg" />
                  <h3>{{ t("module_monitor.cache.keyListTitle") }}</h3>
                </div>
                <ElButton
                  v-hasPerm="['module_monitor:cache:query']"
                  type="primary"
                  link
                  :icon="RefreshRight"
                  @click="getCacheKeyList()"
                />
              </div>
            </template>
            <ElScrollbar class="flex-1 min-h-0">
              <FaTable
                disable-row-drag
                empty-height="auto"
                height="auto"
                :loading="subLoading"
                :data="cacheKeys.map((key) => ({ cacheKey: key }))"
                row-key="cacheKey"
              >
                <template #empty>
                  <ElEmpty :image-size="80" :description="t('cards.empty')" />
                </template>
                <ElTableColumn
                  prop="cacheKey"
                  :label="t('module_monitor.cache.key')"
                  show-overflow-tooltip
                >
                  <template #default="{ row }">
                    <ElButton
                      v-hasPerm="['module_monitor:cache:detail']"
                      type="primary"
                      link
                      @click="handleCacheValue(row.cacheKey)"
                    >
                      {{ row.cacheKey }}
                    </ElButton>
                  </template>
                </ElTableColumn>
                <ElTableColumn
                  :label="t('module_monitor.cache.actions')"
                  width="100"
                  fixed="right"
                  align="center"
                >
                  <template #default="{ row }">
                    <ElPopconfirm
                      :title="t('module_monitor.cache.deleteKeyConfirm', { name: row.cacheKey })"
                      placement="top"
                      @confirm="handleClearCacheKey(row.cacheKey as string)"
                    >
                      <template #reference>
                        <ElButton
                          v-hasPerm="['module_monitor:cache:delete']"
                          type="danger"
                          size="small"
                          link
                          :icon="Delete"
                        />
                      </template>
                    </ElPopconfirm>
                  </template>
                </ElTableColumn>
              </FaTable>
            </ElScrollbar>
          </FaCard>

          <!-- 缓存内容 -->
          <FaCard
            v-loading="loading"
            class="flex flex-col min-h-0"
            body-class="flex flex-col flex-1 min-h-0 overflow-hidden"
          >
            <template #header>
              <div class="flex items-center justify-between">
                <div class="flex items-center gap-2">
                  <FaSvgIcon icon="ri:file-text-line" class="text-lg" />
                  <h3>{{ t("module_monitor.cache.content") }}</h3>
                </div>
                <ElButton
                  v-hasPerm="['module_monitor:cache:delete']"
                  type="danger"
                  link
                  :icon="Delete"
                  @click="handleClearCacheAll"
                >
                  {{ t("module_monitor.cache.clearAll") }}
                </ElButton>
              </div>
            </template>
            <ElScrollbar class="flex-1 min-h-0">
              <ElForm :model="cacheForm" label-suffix=":" label-position="top">
                <ElFormItem :label="t('module_monitor.cache.name')">
                  <ElInput
                    v-model="cacheForm.cache_name"
                    readonly
                    :placeholder="t('module_monitor.cache.name')"
                  />
                </ElFormItem>
                <ElFormItem :label="t('module_monitor.cache.key')">
                  <ElInput
                    v-model="cacheForm.cache_key"
                    readonly
                    :placeholder="t('module_monitor.cache.key')"
                  />
                </ElFormItem>
                <ElFormItem :label="t('module_monitor.cache.content')" class="cache-value-item">
                  <ElInput
                    v-model="cacheForm.cache_value"
                    type="textarea"
                    readonly
                    :placeholder="t('module_monitor.cache.content')"
                    :rows="10"
                  />
                </ElFormItem>
              </ElForm>
            </ElScrollbar>
          </FaCard>
        </div>
      </ElTabPane>
    </ElTabs>
  </div>
</template>

<script lang="ts" setup>
import { ElMessageBox } from "element-plus";
import { RefreshRight, Delete } from "@element-plus/icons-vue";
import CacheAPI, {
  type CacheInfo,
  type CacheForm,
  type CacheMonitor,
  type RedisInfo,
} from "@/api/module_monitor/cache";
import type { EChartsOption } from "echarts";
import { useWindowSize } from "@vueuse/core";

// 与菜单 route_name 一致：KeepAlive 的 include/exclude 按组件 name 匹配
defineOptions({ name: "MonitorCache" });

const { t } = useI18n();

const activeTab = ref("0");

const { width: winWidth } = useWindowSize();
const descColumns = computed(() => (winWidth.value < 768 ? 2 : 6));

const cacheNames = ref<CacheInfo[]>([]);
const cacheKeys = ref<string[]>([]);
const loading = ref(true);
const subLoading = ref(false);
const nowCacheName = ref("");

const monitorLoading = ref(true);
const monitorError = ref(false);
const cache = ref<CacheMonitor>({
  info: {} as RedisInfo,
  command_stats: [],
  db_size: 0,
});
const cacheForm = ref<CacheForm>({
  cache_name: "",
  cache_key: "",
  cache_value: "",
});

const resetCacheForm = () => {
  cacheKeys.value = [];
  cacheForm.value = { cache_name: "", cache_key: "", cache_value: "" };
};

const getCacheNameList = async () => {
  try {
    loading.value = true;
    const response = await CacheAPI.getCacheNames();
    cacheNames.value = response.data.data;
    resetCacheForm();
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error("获取缓存列表出错:", error);
  } finally {
    loading.value = false;
  }
};

const handleClearCacheName = async (row: CacheInfo) => {
  try {
    await CacheAPI.deleteCacheName(row.cache_name);
    getCacheNameList();
    ElMessage.success(t("module_monitor.cache.cleared"));
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error("清理缓存名称出错:", error);
  }
};

const getCacheKeyList = async (row?: CacheInfo) => {
  try {
    const cacheName = row?.cache_name || nowCacheName.value;
    if (!cacheName) return;
    subLoading.value = true;
    const response = await CacheAPI.getCacheKeys(cacheName);
    cacheKeys.value = response.data.data;
    nowCacheName.value = cacheName;
    cacheForm.value = { cache_name: cacheName, cache_key: "", cache_value: "" };
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error("获取缓存键名列表出错:", error);
  } finally {
    subLoading.value = false;
  }
};

async function handleClearCacheKey(cacheKey: string) {
  try {
    await CacheAPI.deleteCacheKey(cacheKey);
    getCacheKeyList();
    ElMessage.success(t("module_monitor.cache.keyCleared"));
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error("清理缓存键名出错:", error);
    ElMessage.error(t("module_monitor.cache.clearKeyFailed"));
  }
}

async function handleCacheValue(cacheKey: string) {
  try {
    loading.value = true;
    const response = await CacheAPI.getCacheValue(nowCacheName.value, cacheKey);
    const data = response.data.data;
    cacheForm.value = {
      ...data,
      cache_value:
        typeof data.cache_value === "string"
          ? data.cache_value
          : JSON.stringify(data.cache_value, null, 2),
    };
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error("获取缓存内容失败:", error);
    ElMessage.error(t("module_monitor.cache.getValueFailed"));
  } finally {
    loading.value = false;
  }
}

const handleClearCacheAll = async () => {
  try {
    await ElMessageBox.confirm(
      t("module_monitor.cache.clearAllConfirm"),
      t("module_monitor.cache.danger"),
      {
        confirmButtonText: t("common.confirm"),
        cancelButtonText: t("common.cancel"),
        type: "warning",
      }
    );
    await CacheAPI.deleteCacheAll();
    getCacheNameList();
    ElMessage.success(t("module_monitor.cache.allCleared"));
  } catch (error: unknown) {
    if (error !== "cancel") {
      if (import.meta.env.DEV) console.error("清理全部缓存失败:", error);
      ElMessage.error(t("module_monitor.cache.clearAllFailed"));
    }
  }
};

const getInfo = async () => {
  monitorLoading.value = true;
  monitorError.value = false;
  try {
    const response = await CacheAPI.getCacheInfo();
    cache.value = response.data.data || { info: {}, command_stats: [], db_size: 0 };
  } catch (error: unknown) {
    monitorError.value = true;
    if (import.meta.env.DEV) console.error("获取缓存监控数据失败:", error);
    ElMessage.error(t("module_monitor.cache.monitorFailed"));
  } finally {
    monitorLoading.value = false;
  }
};

const commandData = computed(() =>
  cache.value.command_stats.map(({ name, value }) => ({ name, value: Number(value) }))
);

const memoryOptions = computed<EChartsOption>(() => {
  const usedMemory = cache.value.info?.used_memory_human || "0";
  return {
    tooltip: { formatter: `{b} <br/>{a} : ${usedMemory}` },
    series: [
      {
        name: t("module_monitor.cache.chartPeak"),
        type: "gauge",
        min: 0,
        max: 1000,
        radius: "70%",
        detail: { formatter: usedMemory, fontSize: 16 },
        data: [{ value: parseFloat(usedMemory) || 0, name: t("module_monitor.cache.chartMemory") }],
        axisLabel: {
          fontSize: 12,
        },
      },
    ],
  };
});

onMounted(() => {
  void getCacheNameList();
  void getInfo();
});
</script>
